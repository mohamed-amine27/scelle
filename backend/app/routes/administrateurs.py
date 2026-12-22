"""Qui gère les administrateurs, sans code d'installation ni accès au code source.

- L'éditeur du service (vous) invite le premier administrateur d'un client et le débloque s'il
  perd son accès : c'est le support client.
- Un administrateur invite ou retire un collègue, après avoir redonné son mot de passe. Les autres
  administrateurs sont prévenus et tout est noté dans le journal.
Ni l'un ni l'autre ne voit le contenu des dossiers.
"""

from datetime import timedelta

from fastapi import APIRouter, HTTPException
from sqlalchemy import distinct, func, select

from app import schemas
from app.avis import EnvoiImpossible, ecrire_courriel, expedier
from app.base import Db
from app.config import config
from app.production import controles
from app.routes.comptes import confirmer, creer_lien, envoyer_invitation, exiger_courriels, inviter
from app.securite import Admin, Editeur
from app.service import exiger, identifiant, journal, noter
from app.tables import Dossier, Utilisateur

routeur = APIRouter()


def _admins(db: Db) -> list[Utilisateur]:
    return list(db.scalars(select(Utilisateur).where(Utilisateur.role == "admin").order_by(Utilisateur.nom)))


def _vue(u: Utilisateur) -> dict:
    return {"id": str(u.id), "nom": u.nom, "email": u.email, "actif": u.actif,
            "invitation": not u.email_confirme, "double_facteur": u.totp_actif}


def _admin(db: Db, utilisateur_id: str) -> Utilisateur:
    compte = db.get(Utilisateur, identifiant(utilisateur_id), with_for_update=True)
    if compte is None or compte.role != "admin":
        raise HTTPException(404, "Administrateur introuvable.")
    return compte


def _prevenir(db: Db, sauf: list[Utilisateur], texte: str) -> None:
    """Un administrateur ajouté en cachette serait vu tout de suite par les autres."""
    for autre in _admins(db):
        if autre.actif and autre.email_confirme and autre not in sauf:
            ecrire_courriel(db, autre.email, "Changement parmi les administrateurs",
                            f"Bonjour,\n\n{texte}\n\nSi ce changement vous surprend, contactez l'éditeur du service.")


def _ajouter(db: Db, auteur: Utilisateur, donnees: schemas.Invite) -> dict:
    compte = inviter(db, donnees.nom, donnees.email, "admin")
    noter(db, auteur, f"a invité {compte.nom} ({compte.email}) comme administrateur")
    _prevenir(db, [auteur, compte], f"{auteur.nom} a invité {compte.nom} ({compte.email}) comme administrateur.")
    db.commit()
    return _vue(compte)


def _reinviter(db: Db, auteur: Utilisateur, utilisateur_id: str) -> dict:
    compte = _admin(db, utilisateur_id)
    exiger(not compte.email_confirme, "Ce compte est déjà ouvert.")
    exiger_courriels()
    envoyer_invitation(db, compte)
    noter(db, auteur, f"a renvoyé l'invitation de {compte.nom}")
    db.commit()
    return {"statut": "envoyé"}


# --- Les administrateurs entre eux --------------------------------------------

@routeur.get("/admin/administrateurs", tags=["Administrateurs"])
def lister(_: Admin, db: Db) -> dict:
    return {"administrateurs": [_vue(u) for u in _admins(db)], "journal": journal(db)}


@routeur.post("/admin/administrateurs", status_code=201, tags=["Administrateurs"])
def ajouter(donnees: schemas.NouvelAdmin, moi: Admin, db: Db) -> dict:
    confirmer(db, moi, donnees.mot_de_passe)
    return _ajouter(db, moi, donnees)


@routeur.post("/admin/administrateurs/{utilisateur_id}/invitation", status_code=202, tags=["Administrateurs"])
def reinviter(utilisateur_id: str, moi: Admin, db: Db) -> dict:
    return _reinviter(db, moi, utilisateur_id)


@routeur.post("/admin/administrateurs/{utilisateur_id}/retirer", tags=["Administrateurs"])
def retirer(utilisateur_id: str, donnees: schemas.Confirmation, moi: Admin, db: Db) -> dict:
    confirmer(db, moi, donnees.mot_de_passe)
    compte = _admin(db, utilisateur_id)
    # Personne ne se retire soi-même : il reste donc toujours au moins un administrateur.
    exiger(compte.id != moi.id, "Un autre administrateur doit retirer votre accès.")
    exiger(compte.actif, "Cet administrateur est déjà retiré.")
    compte.actif, compte.version_session = False, compte.version_session + 1  # sessions fermées
    noter(db, moi, f"a retiré l'accès de {compte.nom} ({compte.email})")
    _prevenir(db, [moi], f"{moi.nom} a retiré l'accès administrateur de {compte.nom} ({compte.email}).")
    db.commit()
    return _vue(compte)


# --- Console de l'éditeur --------------------------------------------------------

@routeur.get("/editeur", tags=["Éditeur"])
def etat(_: Editeur, db: Db) -> dict:
    """Des chiffres et des comptes administrateurs, jamais le contenu d'un dossier."""
    roles = dict(db.execute(select(Utilisateur.role, func.count()).where(
        Utilisateur.essai_id.is_(None), Utilisateur.actif).group_by(Utilisateur.role)).all())
    return {"administrateurs": [_vue(u) for u in _admins(db)], "journal": journal(db),
            "comptes": roles, "courriels": config.courriels_actifs, "production": controles(db),
            "dossiers": db.scalar(select(func.count()).select_from(Dossier).join(Dossier.declarant)
                                  .where(Utilisateur.essai_id.is_(None))),
            "essais": db.scalar(select(func.count(distinct(Utilisateur.essai_id))))}


@routeur.post("/editeur/administrateurs", status_code=201, tags=["Éditeur"])
def inviter_admin(donnees: schemas.Invite, moi: Editeur, db: Db) -> dict:
    return _ajouter(db, moi, donnees)


@routeur.post("/editeur/administrateurs/{utilisateur_id}/invitation", status_code=202, tags=["Éditeur"])
def reinviter_admin(utilisateur_id: str, moi: Editeur, db: Db) -> dict:
    return _reinviter(db, moi, utilisateur_id)


@routeur.post("/editeur/administrateurs/{utilisateur_id}/debloquer", tags=["Éditeur"])
def debloquer(utilisateur_id: str, moi: Editeur, db: Db) -> dict:
    """Mot de passe ou téléphone perdu : retire la double authentification et envoie un lien.

    À faire seulement après avoir vérifié l'identité de la personne, par téléphone par exemple."""
    compte = _admin(db, utilisateur_id)
    exiger(compte.email_confirme, "Ce compte n'est pas encore ouvert : renvoyez plutôt l'invitation.")
    exiger_courriels()
    compte.totp_actif, compte.totp_secret, compte.codes_secours = False, None, []
    compte.version_session += 1
    jeton = creer_lien(db, compte, "passe", timedelta(hours=24))
    exiger(jeton, "Trois liens viennent d'être envoyés. Attendez 10 minutes.", 429)
    try:
        expedier(compte.email, "Votre accès administrateur",
                 "Bonjour,\n\nL'éditeur du service a débloqué votre compte à votre demande. Pour choisir un "
                 f"nouveau mot de passe, ouvrez ce lien dans les 24 heures :\n\n{config.adresse_site}/nouveau-mot-de-passe#"
                 f"{jeton}\n\nVous activerez ensuite de nouveau la double authentification. Si vous n'avez rien "
                 "demandé, contactez l'éditeur tout de suite.")
    except EnvoiImpossible as erreur:
        raise HTTPException(502, f"L'e-mail n'est pas parti, rien n'a été modifié. {erreur}") from erreur
    noter(db, moi, f"a débloqué l'accès de {compte.nom} ({compte.email})")
    db.commit()
    return _vue(compte)


@routeur.patch("/editeur/administrateurs/{utilisateur_id}", tags=["Éditeur"])
def suspendre(utilisateur_id: str, donnees: schemas.ActivationEntree, moi: Editeur, db: Db) -> dict:
    """Par exemple un abonnement impayé. Les données du client restent intactes."""
    compte = _admin(db, utilisateur_id)
    compte.actif = donnees.actif
    compte.version_session += 1
    noter(db, moi, f"a {'réactivé' if donnees.actif else 'suspendu'} {compte.nom} ({compte.email})")
    db.commit()
    return _vue(compte)
