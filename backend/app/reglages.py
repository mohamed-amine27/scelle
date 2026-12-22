"""Réglages modifiables depuis l'application, chiffrés dans la base.

Ils remplacent les valeurs de départ lues dans l'environnement. L'adresse de la base et les clés
de chiffrement n'en font pas partie : rangées dans la base, elles ne protégeraient plus rien.
"""

import json

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.config import config
from app.tables import Reglage

SECRETS = {"brevo_cle", "s3_secret"}
MODIFIABLES = SECRETS | {
    "adresse_site", "expediteur_email", "expediteur_nom", "tsa_url", "tsa_certificats",
    "signature_certificats", "s3_seau", "s3_adresse", "s3_region", "s3_identifiant",
    "editeur", "editeur_adresse", "editeur_contact", "directeur_publication", "hebergeur",
    "proxys_de_confiance", "double_facteur_obligatoire", "essai_actif", "derniere_sauvegarde"}


def charger(db: Session) -> None:
    """Au démarrage, puis à chaque tour des tâches : un autre serveur a pu changer un réglage."""
    for cle, valeur in db.execute(select(Reglage.cle, Reglage.valeur)):
        if cle in MODIFIABLES:
            setattr(config, cle, json.loads(valeur))


def enregistrer(db: Session, valeurs: dict) -> None:
    for cle, valeur in valeurs.items():
        if cle not in MODIFIABLES:
            raise ValueError(f"Réglage inconnu : {cle}")
        ajout = insert(Reglage).values(cle=cle, valeur=json.dumps(valeur))
        db.execute(ajout.on_conflict_do_update(
            index_elements=[Reglage.cle], set_={"valeur": ajout.excluded.valeur}))
    db.commit()
    for cle, valeur in valeurs.items():
        setattr(config, cle, valeur)


def vue() -> dict:
    """Un secret n'est jamais renvoyé : l'écran sait seulement s'il est rempli."""
    return {cle: bool(getattr(config, cle)) if cle in SECRETS else getattr(config, cle)
            for cle in sorted(MODIFIABLES)}
