"""Mise en service depuis le navigateur : créer le compte de l'éditeur, restaurer, ou retrouver son accès.

Le code d'installation est choisi par l'hébergeur (variable CODE_INSTALLATION) : seul l'éditeur du
service le connaît. Il ne sert plus à rien d'autre une fois le compte éditeur créé, sauf si l'éditeur
perd lui-même son accès. Les clients ne le voient jamais : leurs administrateurs sont invités par
l'éditeur ou entre eux (voir routes/administrateurs.py).
"""

import hmac
import shutil
import tempfile
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, Request, UploadFile
from sqlalchemy import func, select

from app import reglages, schemas
from app.base import VERROU_MIGRATION, Db
from app.config import config
from app.limites import Limite
from app.sauvegarde import SauvegardeInvalide, controler_base, restaurer
from app.routes.comptes import inviter
from app.securite import creer_session, hacher
from app.service import exiger, noter
from app.tables import Utilisateur

routeur = APIRouter(prefix="/installation", tags=["Installation"],
                    dependencies=[Depends(Limite("installation", 10, 3600))])


def a_installer(db: Db) -> bool:
    """Site neuf : ni éditeur, ni administrateur."""
    return db.scalar(select(Utilisateur.id).where(Utilisateur.role.in_(("admin", "editeur"))).limit(1)) is None


def sans_editeur(db: Db) -> bool:
    """Vrai aussi pour un site installé avant la version 4.2, qui n'avait que des administrateurs."""
    return db.scalar(select(Utilisateur.id).where(Utilisateur.role == "editeur").limit(1)) is None


def _verifier_code(code: str) -> None:
    attendu = config.code_installation.strip()
    exiger(len(attendu) >= 16, "Ce serveur n'a pas de CODE_INSTALLATION (16 caractères au minimum).", 403)
    exiger(hmac.compare_digest(attendu.encode(), code.strip().encode()), "Code d'installation incorrect.", 403)


@routeur.post("", status_code=201)
def installer(donnees: schemas.Installation, db: Db) -> dict:
    """Règle les e-mails, puis envoie à l'éditeur le lien pour choisir son mot de passe."""
    _verifier_code(donnees.code)
    exiger(sans_editeur(db), "Le compte éditeur existe déjà : le code d'installation ne sert plus.")
    valeurs = {"adresse_site": donnees.adresse_site}
    if donnees.brevo_cle:  # sinon, on garde les e-mails déjà réglés
        valeurs |= {"brevo_cle": donnees.brevo_cle.strip(), "expediteur_email": donnees.expediteur_email,
                    "expediteur_nom": donnees.expediteur_nom}
    reglages.enregistrer(db, valeurs)  # gardés même si l'envoi échoue : inutile de tout retaper
    exiger(config.courriels_actifs, "Indiquez la clé API Brevo et l'adresse d'expéditeur : "
           "votre lien de connexion arrive par e-mail.", 422)
    db.execute(select(func.pg_advisory_xact_lock(VERROU_MIGRATION)))  # un seul éditeur
    exiger(sans_editeur(db), "Le compte éditeur existe déjà : le code d'installation ne sert plus.")
    inviter(db, donnees.nom, donnees.email, "editeur")
    noter(db, "Code d'installation", f"a ouvert le compte éditeur de {donnees.nom} ({donnees.email})")
    db.commit()
    return {"email": donnees.email}


@routeur.post("/recuperer")
def recuperer(donnees: schemas.Recuperation, db: Db) -> dict:
    """Mot de passe ou téléphone perdu par l'éditeur. Un administrateur, lui, s'adresse à l'éditeur."""
    _verifier_code(donnees.code)
    admin = db.scalar(select(Utilisateur).where(
        Utilisateur.email == donnees.email, Utilisateur.role == "editeur").with_for_update())
    exiger(admin, "Aucun compte éditeur n'a cet e-mail. Administrateur ? Demandez à l'éditeur du service.", 404)
    admin.mot_de_passe = hacher(donnees.mot_de_passe)
    admin.email_confirme = True  # le code d'installation prouve qui agit
    admin.totp_actif, admin.totp_secret, admin.codes_secours = False, None, []
    admin.version_session += 1
    noter(db, "Code d'installation", f"a rendu l'accès éditeur à {admin.nom}")
    db.commit()
    return {"access_token": creer_session(admin), "token_type": "bearer"}


@routeur.post("/restaurer")
def restaurer_sauvegarde(request: Request, fichier: UploadFile,
                         code: Annotated[str, Form(max_length=200)],
                         adresse_site: Annotated[schemas.Origine, Form()]) -> dict:
    """Seulement sur une installation neuve : aucune donnée existante ne peut être écrasée."""
    _verifier_code(code)
    sessions = request.app.state.sessions
    with sessions() as db:  # refermée avant la restauration, qui remplace les tables
        exiger(a_installer(db), "L'application est déjà installée : rien n'a été modifié.")
        moteur = db.get_bind()
    with tempfile.TemporaryDirectory() as dossier:
        chemin = Path(dossier) / "recue"
        with chemin.open("wb") as cible:
            shutil.copyfileobj(fichier.file, cible)
        try:
            restaurer(chemin, moteur, remplacer=True)
            entrees, fichiers = controler_base(moteur)
        except SauvegardeInvalide as erreur:
            raise HTTPException(422, str(erreur)) from erreur
    with sessions() as db:
        reglages.charger(db)
        reglages.enregistrer(db, {"adresse_site": adresse_site})  # le site a pu déménager
    return {"entrees": entrees, "fichiers": fichiers}
