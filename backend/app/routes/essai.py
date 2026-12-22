from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import distinct, func, select

from app.base import Db
from app.config import config
from app.essai import ESPACES_MAX, fermer_espace, ouvrir_espace
from app.limites import Limite
from app.securite import ConnecteSansControle, creer_session
from app.service import exiger, vue_personne
from app.simulation import simuler
from app.tables import Utilisateur
from app.temps_reel import signaler

routeur = APIRouter(tags=["Essai"])


@routeur.post("/essai", status_code=201, dependencies=[Depends(Limite("essai", 5, 3600))])
def commencer(db: Db) -> list[dict]:
    """Ouvre un espace fictif et une session pour chacun de ses quatre rôles."""
    exiger(config.essai_actif, "L'essai est fermé sur ce site.", 403)
    ouverts = db.scalar(select(func.count(distinct(Utilisateur.essai_id))))
    exiger(ouverts < ESPACES_MAX, "Trop d'essais en cours. Réessayez plus tard.", 503)
    comptes = ouvrir_espace(db)
    db.commit()
    return [{**vue_personne(u), "jeton": creer_session(u)} for u in comptes.values()]


@routeur.post("/essai/terminer", status_code=204)
def terminer(moi: ConnecteSansControle, db: Db) -> None:
    exiger(moi.essai_id, "Ce compte n'est pas un essai.", 403)
    membres = db.scalars(select(Utilisateur.id).where(Utilisateur.essai_id == moi.essai_id)).all()
    fermer_espace(db, moi.essai_id)
    db.commit()
    signaler(membres)


@routeur.post("/public/simulation", dependencies=[Depends(Limite("simulation", 20, 60))])
def simuler_fraude(db: Db, fraude: Literal["modifier", "recalculer", "supprimer", "proprietaire"]) -> dict:
    """Sur une copie en mémoire : le vrai registre n'est jamais touché."""
    if (resultat := simuler(db, fraude)) is None:
        raise HTTPException(409, "Scellez d'abord une preuve.")
    return resultat
