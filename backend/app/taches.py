"""Travaux réguliers : e-mails, rappels d'échéances, horodatage du registre et sauvegarde du jour."""

import logging
from uuid import UUID

from fastapi.concurrency import run_in_threadpool
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from app.avis import envoyer_courriels, nettoyer, rappeler
from app.config import config
from app.contenus import deplacer_restants, vider_corbeille
from app.essai import fermer_espaces_expires
from app.horodatage import HorodatageImpossible, ancrer
from app.production import sauvegarder_chaque_jour
from app.reglages import charger
from app.reveil import reveil
from app.temps_reel import diffuseur

VERROU = 7_310_443
trace = logging.getLogger("uvicorn.error")


def executer(sessions: sessionmaker[Session]) -> set[UUID]:
    """Retourne les personnes à prévenir en direct."""
    prevenus: set[UUID] = set()
    with sessions() as db:
        charger(db)
    # Le verrou appartient à sa propre transaction : avec plusieurs serveurs, un seul travaille.
    with sessions() as garde:
        if not garde.scalar(select(func.pg_try_advisory_xact_lock(VERROU))):
            return prevenus
        for tache in (rappeler, envoyer_courriels, ancrer, deplacer_restants,
                      vider_corbeille, fermer_espaces_expires, nettoyer, sauvegarder_chaque_jour):
            with sessions() as db:
                try:
                    resultat = tache(db)
                    if tache is rappeler:
                        prevenus = resultat
                except HorodatageImpossible as erreur:
                    trace.warning("Horodatage reporté. %s", erreur)
                except Exception:  # noqa: BLE001 - une tâche en échec n'arrête pas les autres
                    trace.exception("Tâche %s en échec", tache.__name__)
    return prevenus


async def boucle(sessions: sessionmaker[Session]) -> None:
    reveil.preparer()
    while True:
        try:
            prevenus = await run_in_threadpool(executer, sessions)
            await diffuseur.signaler(prevenus)
            await run_in_threadpool(diffuseur.propager, prevenus)
        except SQLAlchemyError:  # base endormie ou redémarrée : nouvel essai dans une minute
            trace.warning("Tâches reportées : la base ne répond pas.")
        await reveil.attendre(config.periode_taches)
