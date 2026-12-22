import hashlib
import secrets
from datetime import timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError

from app import double_facteur, schemas
from app.avis import EnvoiImpossible, ecrire_courriel, expedier
from app.base import Db
from app.config import config
from app.horloge import maintenant
from app.limites import Limite
from app.securite import (
    HACHE_FACTICE, ConnecteSansControle, creer_session, double_facteur_manquant, hacher,
    mot_de_passe_valide)
from app.service import effacer_dossier, exiger, vue_personne
from app.tables import Dossier, LienMotDePasse, Tentative, Utilisateur
from app.temps_reel import signaler

routeur = APIRouter(tags=["Comptes"])
ECHECS_MAX = 5
BLOCAGE = timedelta(minutes=15)
DUREE_LIEN = timedelta(minutes=30)


DUREE_INVITATION = timedelta(days=7)
ROLES = {"editeur": "d'éditeur", "admin": "d'administrateur", "association": "d'association", "avocat": "d'avocat",
         "commissaire": "de commissaire de justice"}


def exiger_courriels() -> None:
    """Aucun compte ne s'ouvre sans adresse confirmée : sans e-mails, personne ne peut entrer."""
    exiger(config.courriels_actifs, "Les e-mails du site ne sont pas encore réglés. "
           "L'administrateur doit d'abord les activer dans Réglages.", 503)


def inviter(db: Db, nom: str, email: str, role: str, **champs) -> Utilisateur:
    """Ouvre un compte sans mot de passe et envoie le lien pour le choisir.

    L'envoi se fait tout de suite : si Brevo refuse, rien n'est créé et la raison s'affiche."""
    exiger_courriels()
    compte = Utilisateur(nom=nom, email=email, role=role, email_confirme=False,
                         mot_de_passe=hacher(secrets.token_urlsafe(32)), **champs)
    db.add(compte)
    _inscrire_email(db)
    envoyer_invitation(db, compte)
    return compte


def envoyer_invitation(db: Db, compte: Utilisateur) -> None:
    jeton = creer_lien(db, compte, "invitation", DUREE_INVITATION)
    exiger(jeton, "Trois invitations viennent d'être envoyées. Attendez 10 minutes.", 429)
    try:
        expedier(compte.email, "Votre compte est ouvert",
                 f"Bonjour {compte.nom},\n\nUn compte {ROLES[compte.role]} vient d'être ouvert pour vous. "
                 "Pour choisir votre mot de passe, ouvrez ce lien dans les 7 jours :\n\n"
                 f"{config.adresse_site}/bienvenue#{jeton}\n\n"
                 "Si vous ne vous attendiez pas à ce message, ignorez-le.")
    except EnvoiImpossible as erreur:
        raise HTTPException(502, f"L'e-mail n'est pas parti, rien n'a été créé. {erreur}") from erreur


def _inscrire_email(db: Db) -> None:
    try:
        db.flush()
    except IntegrityError as erreur:
        raise HTTPException(409, "Un compte existe déjà avec cet e-mail.") from erreur


def creer_lien(db: Db, compte: Utilisateur, usage: str, duree: timedelta) -> str | None:
    """Retourne un jeton à usage unique, ou rien après trois demandes en dix minutes."""
    en_attente = db.scalar(select(func.count()).select_from(LienMotDePasse).where(
        LienMotDePasse.utilisateur_id == compte.id, LienMotDePasse.usage == usage,
        LienMotDePasse.expire_le > maintenant() + duree - timedelta(minutes=10)))
    if en_attente >= 3:
        return None
    jeton = secrets.token_urlsafe(32)
    db.add(LienMotDePasse(empreinte=_empreinte(jeton), utilisateur_id=compte.id, usage=usage,
                          expire_le=maintenant() + duree))
    return jeton


def _empreinte(jeton: str) -> str:
    return hashlib.sha256(jeton.encode()).hexdigest()


def demander_confirmation(db: Db, compte: Utilisateur) -> bool:
    """Envoie le lien de confirmation. Le compte reste fermé tant qu'il n'a pas servi."""
    compte.email_confirme = False
    if jeton := creer_lien(db, compte, "email", timedelta(days=1)):
        ecrire_courriel(db, compte.email, "Confirmez votre adresse",
                        "Bonjour,\n\nPour confirmer cette adresse et ouvrir votre compte, ouvrez ce lien "
                        f"dans les 24 heures :\n\n{config.adresse_site}/confirmer#{jeton}\n\n"
                        "Si vous n'avez rien demandé, ignorez ce message.")
    return jeton is not None


def _session(utilisateur: Utilisateur) -> dict:
    return {"access_token": creer_session(utilisateur), "token_type": "bearer"}


# --- Contrôle du mot de passe ------------------------------------------------

def _verrouiller(db: Db, email: str) -> Utilisateur | None:
    """Lit le compte et refuse après cinq échecs. Le verrou empêche d'essayer en parallèle."""
    utilisateur = db.scalar(select(Utilisateur).where(Utilisateur.email == email)
                            .with_for_update(key_share=True).execution_options(populate_existing=True))
    echecs = db.scalar(select(func.count()).select_from(Tentative).where(
        Tentative.email == email, Tentative.date >= maintenant() - BLOCAGE))
    if echecs >= ECHECS_MAX:
        raise HTTPException(429, "Trop d'essais. Réessayez dans 15 minutes.")
    return utilisateur


def _echec(db: Db, email: str, refus: str, code: int = 401) -> HTTPException:
    db.execute(delete(Tentative).where(Tentative.date < maintenant() - BLOCAGE))
    db.add(Tentative(email=email))
    db.commit()
    return HTTPException(code, refus)


def confirmer(db: Db, moi: Utilisateur, mot_de_passe: str) -> Utilisateur:
    """Redemande le mot de passe avant une action sensible."""
    exiger(moi.essai_id is None, "Indisponible pendant l'essai : ouvrez un vrai compte.", 403)
    compte = _verrouiller(db, moi.email)
    if not mot_de_passe_valide(mot_de_passe, compte.mot_de_passe):
        raise _echec(db, moi.email, "Mot de passe incorrect.", 403)
    return compte


def _second_facteur(compte: Utilisateur, saisie: str) -> bool:
    if pas := double_facteur.verifier(compte.totp_secret, saisie, compte.totp_dernier):
        compte.totp_dernier = pas
        return True
    hache = double_facteur.hacher(saisie)
    if hache in compte.codes_secours:
        compte.codes_secours = [c for c in compte.codes_secours if c != hache]
        return True
    return False


# --- Entrée ------------------------------------------------------------------

@routeur.post("/auth/inscription", status_code=201, dependencies=[Depends(Limite("inscription", 10, 3600))])
def inscrire(donnees: schemas.Inscription, db: Db) -> dict:
    """Seuls les déclarants s'inscrivent seuls. Les autres comptes sont ouverts par invitation."""
    exiger_courriels()
    compte = Utilisateur(nom=donnees.nom, email=donnees.email, role="declarant",
                         mot_de_passe=hacher(donnees.mot_de_passe))
    db.add(compte)
    _inscrire_email(db)
    demander_confirmation(db, compte)
    db.commit()
    return {"email": compte.email}


@routeur.post("/auth/confirmer")
def confirmer_inscription(donnees: schemas.ConfirmationAdresse, db: Db) -> dict:
    """Le lien ET le mot de passe : une personne qui reçoit l'e-mail par erreur ne peut rien ouvrir."""
    lien = _lire_lien(db, donnees.jeton, "email")
    compte = db.get_one(Utilisateur, lien.utilisateur_id)
    if not mot_de_passe_valide(donnees.mot_de_passe, compte.mot_de_passe):
        raise _echec(db, compte.email, "Mot de passe incorrect.")
    compte.email_confirme = True
    db.delete(lien)
    db.commit()
    # Avec la double authentification, la personne passe ensuite par la connexion normale.
    return {"double_facteur": True} if compte.totp_actif else _session(compte)


@routeur.post("/auth/renvoyer", status_code=202, dependencies=[Depends(Limite("renvoi", 5, 3600))])
def renvoyer_lien(donnees: schemas.Renvoi, db: Db) -> dict:
    compte = _verrouiller(db, donnees.email)
    if not compte or not mot_de_passe_valide(donnees.mot_de_passe, compte.mot_de_passe):
        raise _echec(db, donnees.email, "E-mail ou mot de passe incorrect.")
    exiger(not compte.email_confirme, "Cette adresse est déjà confirmée. Connectez-vous.")
    exiger(demander_confirmation(db, compte), "Trois liens viennent d'être envoyés. Attendez 10 minutes.", 429)
    db.commit()
    return {"statut": "envoyé"}


@routeur.post("/auth/invitation")
def lire_invitation(donnees: schemas.Jeton, db: Db) -> dict:
    """Montre à qui le compte est destiné, sans consommer le lien."""
    compte = db.get_one(Utilisateur, _lire_lien(db, donnees.jeton, "invitation").utilisateur_id)
    return {"nom": compte.nom, "email": compte.email, "role": compte.role}


@routeur.post("/auth/invitation/accepter")
def accepter_invitation(donnees: schemas.NouveauMotDePasse, db: Db) -> dict:
    lien = _lire_lien(db, donnees.jeton, "invitation")
    compte = db.get_one(Utilisateur, lien.utilisateur_id)
    compte.email_confirme = True
    db.execute(delete(LienMotDePasse).where(LienMotDePasse.utilisateur_id == compte.id,
                                            LienMotDePasse.usage == "invitation"))
    _changer(db, compte, donnees.mot_de_passe)
    db.commit()
    return _session(compte)


@routeur.post("/auth/connexion", dependencies=[Depends(Limite("connexion", 60, 900))])
def connecter(formulaire: Annotated[OAuth2PasswordRequestForm, Depends()], db: Db,
              code: Annotated[str, Form(max_length=20)] = "") -> dict:
    email = formulaire.username.strip().lower()[:255]
    compte = _verrouiller(db, email)
    hache = compte.mot_de_passe if compte else HACHE_FACTICE
    if not mot_de_passe_valide(formulaire.password, hache) or not compte or not compte.actif:
        raise _echec(db, email, "E-mail ou mot de passe incorrect.")
    exiger(compte.valide, "Votre demande de compte attend l'accord de l'administrateur.", 403)
    exiger(compte.email_confirme, "Confirmez d'abord votre adresse avec le lien reçu par e-mail.", 403)
    if compte.totp_actif:
        if not code:
            return {"double_facteur": True}
        if not _second_facteur(compte, code):
            raise _echec(db, email, "Code incorrect ou déjà utilisé.")
    db.execute(delete(Tentative).where(Tentative.email == email))
    db.commit()
    return _session(compte)


@routeur.post("/auth/oubli", status_code=202, dependencies=[Depends(Limite("oubli", 10, 3600))])
def oublier(donnees: schemas.Oubli, db: Db) -> dict:
    """Même réponse si le compte n'existe pas : on ne révèle jamais qui est inscrit.

    Rien n'est envoyé à une adresse non confirmée : en cas de faute de frappe, un inconnu
    pourrait sinon prendre le compte."""
    compte = db.scalar(select(Utilisateur).where(
        Utilisateur.email == donnees.email, Utilisateur.actif, Utilisateur.email_confirme))
    if compte and (jeton := creer_lien(db, compte, "passe", DUREE_LIEN)):
        # Après « # », le jeton n'est jamais transmis au serveur, donc absent de ses journaux.
        ecrire_courriel(db, compte.email, "Votre demande de nouveau mot de passe",
                        "Bonjour,\n\nPour choisir un nouveau mot de passe, ouvrez ce lien dans les "
                        f"30 minutes :\n\n{config.adresse_site}/nouveau-mot-de-passe#{jeton}\n\n"
                        "Si vous n'avez rien demandé, ignorez ce message.")
    db.commit()
    return {"statut": "pris en compte"}


@routeur.post("/auth/nouveau-mot-de-passe")
def reinitialiser(donnees: schemas.NouveauMotDePasse, db: Db) -> dict:
    lien = _lire_lien(db, donnees.jeton, "passe")
    compte = db.get_one(Utilisateur, lien.utilisateur_id)
    _changer(db, compte, donnees.mot_de_passe)
    db.commit()
    return {"statut": "modifié"}


def _lire_lien(db: Db, jeton: str, usage: str) -> LienMotDePasse:
    lien = db.scalar(select(LienMotDePasse).where(
        LienMotDePasse.empreinte == _empreinte(jeton), LienMotDePasse.usage == usage).with_for_update())
    exiger(lien and lien.expire_le > maintenant(), "Ce lien a expiré ou a déjà servi.", 410)
    return lien


def _changer(db: Db, compte: Utilisateur, mot_de_passe: str) -> None:
    compte.mot_de_passe = hacher(mot_de_passe)
    compte.version_session += 1
    db.execute(delete(LienMotDePasse).where(
        LienMotDePasse.utilisateur_id == compte.id, LienMotDePasse.usage == "passe"))
    db.execute(delete(Tentative).where(Tentative.email == compte.email))


# --- Mon compte --------------------------------------------------------------

@routeur.get("/moi")
def moi(utilisateur: ConnecteSansControle) -> dict:
    return {**vue_personne(utilisateur), "email": utilisateur.email,
            "double_facteur": utilisateur.totp_actif, "codes_restants": len(utilisateur.codes_secours),
            "courriels_actifs": utilisateur.courriels_actifs, "essai": utilisateur.essai_id is not None,
            "double_facteur_impose": config.double_facteur_obligatoire and utilisateur.role != "declarant",
            "double_facteur_requis": double_facteur_manquant(utilisateur),
            "email_confirme": utilisateur.email_confirme or not config.courriels_actifs}


@routeur.post("/moi/confirmation", status_code=202,
              dependencies=[Depends(Limite("confirmation", 5, 3600))])
def renvoyer_confirmation(moi: ConnecteSansControle, db: Db) -> dict:
    exiger(not moi.email_confirme, "Cette adresse est déjà confirmée.")
    exiger(demander_confirmation(db, moi), "Trois liens viennent d'être envoyés. Attendez 10 minutes.", 429)
    db.commit()
    return {"statut": "envoyé"}


@routeur.post("/moi/confirmer")
def confirmer_email(donnees: schemas.Jeton, moi: ConnecteSansControle, db: Db) -> dict:
    """Exige le lien ET la session : recevoir le message ne suffit pas pour prendre le compte."""
    lien = _lire_lien(db, donnees.jeton, "email")
    exiger(lien.utilisateur_id == moi.id, "Ce lien concerne un autre compte.", 403)
    moi.email_confirme = True
    db.delete(lien)
    db.commit()
    return {"email": moi.email}


@routeur.post("/moi/email")
def changer_email(donnees: schemas.ChangementEmail, moi: ConnecteSansControle, db: Db) -> dict:
    compte = confirmer(db, moi, donnees.mot_de_passe)
    exiger(donnees.email != compte.email, "C'est déjà votre adresse.")
    if compte.email_confirme:
        ecrire_courriel(db, compte.email, "Votre adresse a changé",
                        "Bonjour,\n\nCette adresse n'est plus celle de votre compte. Si ce changement "
                        "ne vient pas de vous, contactez l'administrateur du site.")
    db.execute(delete(LienMotDePasse).where(LienMotDePasse.utilisateur_id == compte.id))
    compte.email = donnees.email
    _inscrire_email(db)
    demander_confirmation(db, compte)
    db.commit()
    return {"email": compte.email}


@routeur.patch("/moi")
def regler(donnees: schemas.Reglages, moi: ConnecteSansControle, db: Db) -> dict:
    exiger(moi.essai_id is None, "Indisponible pendant l'essai : ouvrez un vrai compte.", 403)
    moi.courriels_actifs = donnees.courriels_actifs
    db.commit()
    return {"courriels_actifs": moi.courriels_actifs}


@routeur.post("/moi/mot-de-passe")
def changer_mot_de_passe(donnees: schemas.ChangementMotDePasse, moi: ConnecteSansControle, db: Db) -> dict:
    """Ferme toutes les autres sessions, puis en ouvre une nouvelle ici."""
    compte = confirmer(db, moi, donnees.actuel)
    _changer(db, compte, donnees.mot_de_passe)
    db.commit()
    return _session(compte)


@routeur.post("/moi/double-facteur")
def preparer_double_facteur(donnees: schemas.Confirmation, moi: ConnecteSansControle, db: Db) -> dict:
    compte = confirmer(db, moi, donnees.mot_de_passe)
    exiger(not compte.totp_actif, "La double authentification est déjà active.")
    compte.totp_secret, compte.totp_dernier = double_facteur.nouveau_secret(), 0
    db.commit()
    return {"secret": compte.totp_secret, "qr": double_facteur.qr_svg(compte.totp_secret, compte.email)}


@routeur.post("/moi/double-facteur/activer")
def activer_double_facteur(donnees: schemas.CodeTotp, moi: ConnecteSansControle, db: Db) -> dict:
    compte = _verrouiller(db, moi.email)
    exiger(compte.totp_secret and not compte.totp_actif, "Préparez d'abord la double authentification.")
    pas = double_facteur.verifier(compte.totp_secret, donnees.code, 0)
    exiger(pas, "Code incorrect. Vérifiez l'heure de votre téléphone.", 422)
    codes = double_facteur.codes_secours()
    compte.totp_actif, compte.totp_dernier = True, pas
    compte.codes_secours = [double_facteur.hacher(c) for c in codes]
    db.commit()
    return {"codes_secours": codes}  # montrés une seule fois


@routeur.post("/moi/double-facteur/retirer", status_code=204)
def retirer_double_facteur(donnees: schemas.Confirmation, moi: ConnecteSansControle, db: Db) -> None:
    compte = confirmer(db, moi, donnees.mot_de_passe)
    exiger(compte.role == "declarant" or not config.double_facteur_obligatoire,
           "La double authentification est obligatoire pour les professionnels.", 403)
    compte.totp_actif, compte.totp_secret, compte.codes_secours = False, None, []
    db.commit()


@routeur.post("/moi/supprimer", status_code=204)
def supprimer_compte(donnees: schemas.Confirmation, moi: ConnecteSansControle, db: Db) -> None:
    """Efface le compte et tous ses dossiers. Le registre ne contient aucun nom : il reste entier."""
    compte = confirmer(db, moi, donnees.mot_de_passe)
    exiger(compte.role == "declarant", "Vos constats et messages appartiennent aux dossiers des "
           "déclarants. Demandez à l'administrateur de désactiver votre compte.", 403)
    touches = set()
    for dossier in db.scalars(select(Dossier).where(Dossier.declarant_id == compte.id).with_for_update(
            of=Dossier)).all():
        touches |= {a.utilisateur_id for a in dossier.acces}
        effacer_dossier(db, dossier, compte.id)
    db.execute(delete(Utilisateur).where(Utilisateur.id == compte.id))
    db.execute(delete(Tentative).where(Tentative.email == compte.email))
    db.commit()
    signaler(touches)
