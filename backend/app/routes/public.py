import re

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import distinct, func, select, text

from app import schemas, stockage
from app.base import Db
from app.coffre import cle_publique, cle_publique_capture
from app.horloge import aujourd_hui
from app.limites import Limite, adresse, relais
from app.registre import controler, entree_valide, point_de_controle, toutes
from app.avis import ESSAIS_MAX, ecrire_courriel
from app.config import config
from app.delais import REGLES
from app.horodatage import ancre_de, anomalies as anomalies_horodatage, vue_ancre
from app.routes.installation import a_installer, sans_editeur
from app.routes.comptes import envoyer_invitation, exiger_courriels, inviter
from app.securite import Admin
from app.service import exiger, identifiant, noter, vue_personne
from app.tables import Ancre, Courriel, Dossier, Entree, Preuve, Scelle, Utilisateur

routeur = APIRouter()
LIMITE_PUBLIQUE = [Depends(Limite("public", 60, 60))]


@routeur.get("/sante", tags=["Public"])
def sante(db: Db) -> dict:
    db.execute(text("SELECT 1"))
    return {"statut": "ok"}


@routeur.get("/public/cle", tags=["Public"])
def cle() -> dict:
    return {"algorithme": "Ed25519", "cle_publique": cle_publique()}


@routeur.get("/public/options", tags=["Public"])
def options(db: Db) -> dict:
    """Services réellement branchés sur ce serveur."""
    return {
        "installation": a_installer(db), "compte_editeur": not sans_editeur(db), "essai": config.essai_actif,
        "courriels": config.courriels_actifs, "horodatage": bool(config.tsa_url),
        "taille_max_mo": config.taille_max_mo, "cle_capture": cle_publique_capture(),
        "fichiers_externes": stockage.actif(),
        "editeur": {"nom": config.editeur, "adresse": config.editeur_adresse,
                    "contact": config.editeur_contact, "directeur": config.directeur_publication,
                    "hebergeur": config.hebergeur}}


@routeur.get("/public/delais", tags=["Public"])
def regles() -> list[dict]:
    return [{"code": r.code, "libelle": r.libelle, "article": r.article, "depart": r.depart}
            for r in REGLES.values()]


@routeur.post("/public/delais", tags=["Public"], dependencies=LIMITE_PUBLIQUE)
def calculer(donnees: schemas.DelaiEntree) -> dict:
    """Calcul anonyme : rien n'est enregistré."""
    resultat = REGLES[donnees.regle].calculer(donnees.depart)
    return {"date": resultat.date_limite, "jours": (resultat.date_limite - aujourd_hui()).days,
            "etapes": resultat.etapes_json()}


def _attestation(db: Db, scelle: Scelle) -> dict:
    """Ce qu'un tiers peut savoir : ni nom, ni contenu, ni dossier."""
    entree = db.get(Entree, scelle.entree)
    fiable = entree is not None and entree_valide(entree) and entree.sha256 == scelle.sha256
    return {"code": scelle.code, "type": scelle.type, "sha256": scelle.sha256,
            "taille": scelle.taille, "date": entree.date if entree else scelle.date,
            "numero": scelle.entree, "registre_fiable": fiable,
            "horodatage": vue_ancre(ancre_de(db, scelle.entree)) if fiable else None}


@routeur.get("/public/scelles/{code}", tags=["Public"], dependencies=LIMITE_PUBLIQUE)
def par_code(code: str, db: Db) -> dict:
    compact = re.sub(r"[^0-9A-Z]", "", code.upper())
    scelle = db.scalar(select(Scelle).where(
        Scelle.code == f"{compact[:4]}-{compact[4:8]}-{compact[8:]}"))
    if scelle is None:
        raise HTTPException(404, "Aucun scellé ne porte ce code.")
    return _attestation(db, scelle)


@routeur.get("/public/empreintes/{sha256}", tags=["Public"], dependencies=LIMITE_PUBLIQUE)
def par_empreinte(sha256: schemas.Empreinte, db: Db) -> dict:
    scelle = db.scalar(select(Scelle).where(Scelle.sha256 == sha256).order_by(Scelle.entree).limit(1))
    if scelle is None:
        raise HTTPException(404, "Aucun scellé ne correspond à ce fichier.")
    return _attestation(db, scelle)


# --- Administration : jamais d'accès au contenu des dossiers ------------------

@routeur.get("/admin/professionnels", tags=["Administration"])
def lister(_: Admin, db: Db) -> list[dict]:
    comptes = db.scalars(select(Utilisateur).where(
        Utilisateur.role.in_(("association", "avocat", "commissaire")),
        Utilisateur.essai_id.is_(None)).order_by(Utilisateur.nom))
    return [{**vue_personne(u), "email": u.email, "actif": u.actif, "valide": u.valide,
             "invitation": not u.email_confirme, "double_facteur": u.totp_actif} for u in comptes]


@routeur.post("/admin/professionnels", status_code=201, tags=["Administration"])
def ajouter(donnees: schemas.Professionnel, moi: Admin, db: Db) -> dict:
    """Le professionnel reçoit son compte par e-mail et choisit lui-même son mot de passe."""
    compte = inviter(db, donnees.nom, donnees.email, donnees.role,
                     organisation=donnees.organisation, ville=donnees.ville)
    noter(db, moi, f"a invité {compte.nom} ({compte.email}), {donnees.role}")
    db.commit()
    return vue_personne(compte)


@routeur.post("/admin/professionnels/{utilisateur_id}/invitation", status_code=202, tags=["Administration"])
def reinviter(utilisateur_id: str, _: Admin, db: Db) -> dict:
    compte = db.get(Utilisateur, identifiant(utilisateur_id))
    exiger(compte is not None and compte.role in ("association", "avocat", "commissaire"),
           "Professionnel introuvable.", 404)
    exiger(not compte.email_confirme, "Ce compte est déjà ouvert.")
    exiger_courriels()
    envoyer_invitation(db, compte)
    db.commit()
    return {"statut": "envoyé"}


@routeur.post("/admin/professionnels/{utilisateur_id}/telephone-perdu", tags=["Administration"],
              status_code=204)
def retirer_double_facteur(utilisateur_id: str, _: Admin, db: Db) -> None:
    """Après avoir vérifié l'identité de la personne. Son mot de passe reste nécessaire."""
    compte = db.get(Utilisateur, identifiant(utilisateur_id))
    if compte is None or compte.role not in ("association", "avocat", "commissaire"):
        raise HTTPException(404, "Professionnel introuvable.")
    compte.totp_actif, compte.totp_secret, compte.codes_secours = False, None, []
    compte.version_session += 1
    if compte.email_confirme:
        ecrire_courriel(db, compte.email, "Double authentification retirée",
                        "Bonjour,\n\nL'administrateur a retiré la double authentification de votre compte. "
                        "Si vous ne l'avez pas demandé, contactez-le tout de suite.")
    db.commit()


@routeur.patch("/admin/professionnels/{utilisateur_id}", tags=["Administration"])
def activer(utilisateur_id: str, donnees: schemas.ActivationEntree, _: Admin, db: Db) -> dict:
    compte = db.get(Utilisateur, identifiant(utilisateur_id))
    if compte is None or compte.role not in ("association", "avocat", "commissaire"):
        raise HTTPException(404, "Professionnel introuvable.")
    compte.actif = donnees.actif
    db.commit()
    return {**vue_personne(compte), "actif": compte.actif}


@routeur.get("/admin/registre", tags=["Administration"])
def etat_registre(_: Admin, db: Db, request: Request) -> dict:
    return {
        "adresse_vue": adresse(request), "stockage_externe": stockage.actif(),
        # Des proxys sont présents, mais tous les visiteurs semblent avoir la même adresse.
        "proxy_a_regler": len(relais(request)) > 1 and config.proxys_de_confiance == 0,
        "point_de_controle": point_de_controle(db),
        "dossiers": db.scalar(select(func.count()).select_from(Dossier).join(Dossier.declarant)
                              .where(Utilisateur.essai_id.is_(None))),
        "preuves": db.scalar(select(func.count()).select_from(Preuve).join(Preuve.auteur)
                             .where(Utilisateur.essai_id.is_(None))),
        "essais": db.scalar(select(func.count(distinct(Utilisateur.essai_id)))),
        "derniere_sauvegarde": config.derniere_sauvegarde,
        "horodatage": {
            "actif": bool(config.tsa_url),
            "dernier": vue_ancre(db.scalar(select(Ancre).order_by(Ancre.numero.desc()).limit(1)))},
        "courriels": {
            "actifs": config.courriels_actifs,
            "en_attente": db.scalar(select(func.count()).select_from(Courriel).where(
                Courriel.envoye_le.is_(None), Courriel.essais < ESSAIS_MAX)),
            "en_echec": db.scalar(select(func.count()).select_from(Courriel).where(
                Courriel.envoye_le.is_(None), Courriel.essais > 0))},
    }


@routeur.post("/admin/registre/controle", tags=["Administration"])
def controler_registre(_: Admin, db: Db, attendu: schemas.PointDeControle | None = None) -> dict:
    resultat = controler(toutes(db), attendu.model_dump() if attendu else None)
    # Un scellé sans entrée correspondante trahit une modification hors de l'application.
    orphelins = db.scalars(
        select(Scelle.code).outerjoin(Entree, Entree.numero == Scelle.entree)
        .where(Entree.sha256.is_distinct_from(Scelle.sha256)).limit(20))
    anomalies = resultat.anomalies + anomalies_horodatage(db) + [
        {"numero": None, "motif": f"Le scellé {code} ne correspond pas au registre"}
        for code in orphelins]
    return {"total": resultat.total, "intact": not anomalies,
            "horodatages": db.scalar(select(func.count()).select_from(Ancre)), "anomalies": anomalies}
