"""Signale en direct qu'un dossier a changé.

Le message ne contient aucune donnée : chaque écran recharge ensuite sa propre vue par
l'API, avec ses propres droits. Avec plusieurs serveurs, chacun prévient ses propres écrans,
puis les autres serveurs par PostgreSQL (NOTIFY et LISTEN).
"""

import asyncio
import json
import logging
from collections import defaultdict
from collections.abc import Iterable
from threading import Event, Thread
from uuid import UUID, uuid4

import psycopg
from anyio import from_thread
from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session, sessionmaker

from app.base import lire_adresse
from app.config import config
from app.securite import double_facteur_manquant, lire_session

routeur = APIRouter()
trace = logging.getLogger("uvicorn.error")
CANAL = "scelle_maj"
PAQUET = 150  # identifiants par message : PostgreSQL limite un message à 8 000 octets


class Diffuseur:
    def __init__(self) -> None:
        self.abonnes: dict[UUID, set[WebSocket]] = defaultdict(set)
        self.serveur = str(uuid4())
        self.moteur: Engine | None = None

    def retirer(self, utilisateur: UUID, client: WebSocket) -> None:
        self.abonnes[utilisateur].discard(client)
        if not self.abonnes[utilisateur]:
            del self.abonnes[utilisateur]

    async def signaler(self, utilisateurs: set[UUID]) -> None:
        clients = [c for u in utilisateurs for c in self.abonnes.get(u, ())]
        await asyncio.gather(
            *(client.send_json({"type": "maj"}) for client in clients), return_exceptions=True)

    def propager(self, utilisateurs: set[UUID]) -> None:
        if not config.plusieurs_serveurs or self.moteur is None or not utilisateurs:
            return
        tous = [str(u) for u in utilisateurs]
        with self.moteur.begin() as connexion:
            for debut in range(0, len(tous), PAQUET):
                connexion.execute(select(func.pg_notify(CANAL, json.dumps(
                    {"de": self.serveur, "a": tous[debut:debut + PAQUET]}))))


diffuseur = Diffuseur()


def signaler(utilisateurs: Iterable[UUID]) -> None:
    """À appeler depuis une route, une fois la transaction validée."""
    cibles = set(utilisateurs)
    from_thread.run(diffuseur.signaler, cibles)
    try:
        diffuseur.propager(cibles)
    except Exception:  # noqa: BLE001 - l'action est déjà enregistrée : elle ne doit pas échouer ici
        trace.exception("Les autres serveurs n'ont pas été prévenus")


def adresse_directe() -> str:
    """LISTEN exige une vraie connexion : on évite la connexion mutualisée de Neon (« -pooler »)."""
    url = lire_adresse(config.database_url)
    if url.host and url.host.endswith(".neon.tech"):
        url = url.set(host=url.host.replace("-pooler.", ".", 1))
    return url.set(drivername="postgresql").render_as_string(hide_password=False)


class Ecouteur(Thread):
    """Reçoit les signaux des autres serveurs, et se reconnecte après une coupure."""

    def __init__(self, boucle: asyncio.AbstractEventLoop) -> None:
        super().__init__(daemon=True, name="ecouteur")
        self.boucle, self.fini, self.pret = boucle, Event(), Event()

    def run(self) -> None:
        while not self.fini.is_set():
            try:
                with psycopg.connect(adresse_directe(), autocommit=True, connect_timeout=15) as connexion:
                    connexion.execute(f"LISTEN {CANAL}")
                    self.pret.set()
                    while not self.fini.is_set():
                        for avis in connexion.notifies(timeout=1):
                            self._recevoir(avis.payload)
            except psycopg.Error as erreur:
                trace.warning("Écoute des autres serveurs interrompue : %s", type(erreur).__name__)
                self.fini.wait(5)

    def _recevoir(self, texte: str) -> None:
        message = json.loads(texte)
        if message["de"] != diffuseur.serveur:
            asyncio.run_coroutine_threadsafe(
                diffuseur.signaler({UUID(u) for u in message["a"]}), self.boucle)


def _qui(sessions: sessionmaker[Session], jeton: str) -> UUID:
    with sessions() as db:
        compte = lire_session(jeton, db)
        if double_facteur_manquant(compte):
            raise HTTPException(403)
        return compte.id


@routeur.websocket("/temps-reel")
async def ecouter(client: WebSocket) -> None:
    """Premier message attendu : {"jeton": "..."}."""
    await client.accept()
    try:
        demande = await asyncio.wait_for(client.receive_json(), timeout=10)
        qui = await run_in_threadpool(_qui, client.app.state.sessions, str(demande["jeton"]))
    except WebSocketDisconnect:
        return
    except (HTTPException, TimeoutError, KeyError, TypeError, ValueError):
        await client.close(code=4401)
        return
    diffuseur.abonnes[qui].add(client)
    try:
        await client.send_json({"type": "pret"})
        while True:
            await client.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        diffuseur.retirer(qui, client)
