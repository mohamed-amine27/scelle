from datetime import timedelta
from typing import Annotated
from uuid import UUID

import bcrypt
import jwt
from fastapi import Depends, HTTPException
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from app.base import Db
from app.config import config
from app.horloge import maintenant
from app.tables import Utilisateur

ALGORITHME = "HS256"
schema_oauth2 = OAuth2PasswordBearer(tokenUrl="/api/auth/connexion")


def hacher(mot_de_passe: str) -> str:
    return bcrypt.hashpw(mot_de_passe.encode(), bcrypt.gensalt()).decode()


# Vérifié quand l'e-mail est inconnu : le temps de réponse ne révèle pas les comptes.
HACHE_FACTICE = hacher("compte-inexistant")


def mot_de_passe_valide(mot_de_passe: str, hache: str) -> bool:
    octets = mot_de_passe.encode()
    return len(octets) <= 72 and bcrypt.checkpw(octets, hache.encode())


def creer_session(utilisateur: Utilisateur) -> str:
    expiration = maintenant() + timedelta(minutes=config.duree_session_minutes)
    return jwt.encode(
        {"sub": str(utilisateur.id), "exp": expiration, "v": utilisateur.version_session},
        config.secret_key, ALGORITHME)


def lire_session(jeton: str, db: Session) -> Utilisateur:
    try:
        lu = jwt.decode(jeton, config.secret_key, [ALGORITHME])
        utilisateur = db.get(Utilisateur, UUID(lu["sub"]))
        if (utilisateur and utilisateur.actif and utilisateur.valide
                and lu.get("v", 0) == utilisateur.version_session):
            return utilisateur
    except (jwt.InvalidTokenError, KeyError, ValueError, TypeError, AttributeError):
        pass
    raise HTTPException(401, "Session expirée, reconnectez-vous.",
                        headers={"WWW-Authenticate": "Bearer"})


def double_facteur_manquant(compte: Utilisateur) -> bool:
    """Un professionnel voit des dossiers sensibles : un mot de passe volé ne doit pas suffire."""
    return (config.double_facteur_obligatoire and compte.role != "declarant"
            and not compte.totp_actif and compte.essai_id is None)


def compte_courant(jeton: Annotated[str, Depends(schema_oauth2)], db: Db) -> Utilisateur:
    return lire_session(jeton, db)


# Pour la page « Mon compte » seulement : c'est là que l'on active la double authentification.
ConnecteSansControle = Annotated[Utilisateur, Depends(compte_courant)]


def utilisateur_courant(compte: ConnecteSansControle) -> Utilisateur:
    if double_facteur_manquant(compte):
        raise HTTPException(403, "Activez d'abord la double authentification dans « Mon compte ».")
    return compte


Connecte = Annotated[Utilisateur, Depends(utilisateur_courant)]


def _administrateur(utilisateur: Connecte) -> Utilisateur:
    if utilisateur.role != "admin":
        raise HTTPException(403, "Réservé à l'administrateur.")
    return utilisateur


Admin = Annotated[Utilisateur, Depends(_administrateur)]


def _editeur(utilisateur: Connecte) -> Utilisateur:
    if utilisateur.role != "editeur":
        raise HTTPException(403, "Réservé à l'éditeur du service.")
    return utilisateur


# L'éditeur gère les administrateurs de ses clients. Comme eux, il ne voit aucun dossier.
Editeur = Annotated[Utilisateur, Depends(_editeur)]
