"""Limite le nombre de requêtes par adresse IP.

Les compteurs sont dans PostgreSQL : ils restent justes avec plusieurs serveurs. L'adresse n'y
figure pas en clair, seulement une empreinte calculée avec la clé secrète.
"""

import hmac
import ipaddress
import time

from fastapi import HTTPException, Request
from sqlalchemy.dialects.postgresql import insert

from app.config import config
from app.tables import Compteur


def relais(request: Request) -> list[str]:
    """Adresses candidates : l'administrateur reconnaît la sienne pour régler les proxys."""
    entete = [a.strip()[:60] for a in request.headers.get("x-forwarded-for", "").split(",") if a.strip()]
    return [request.client.host if request.client else "inconnue", *entete[:-6:-1]]


def adresse(request: Request) -> str:
    """Derrière n proxys de confiance, le visiteur est le n-ième en partant de la fin.

    Ce qui précède est écrit par le visiteur lui-même : on ne s'y fie jamais."""
    directe = request.client.host if request.client else "inconnue"
    relais = [a.strip() for a in request.headers.get("x-forwarded-for", "").split(",") if a.strip()]
    n = config.proxys_de_confiance
    ip = relais[-n] if 0 < n <= len(relais) else directe
    try:
        lue = ipaddress.ip_address(ip)
    except ValueError:
        return ip[:60]
    # Un abonné dispose d'un bloc /64 entier en IPv6 : on compte le bloc.
    return str(ipaddress.ip_network(f"{ip}/64", strict=False)) if lue.version == 6 else str(lue)


class Limite:
    """S'ajoute à une route : dependencies=[Depends(Limite("inscription", 10, 3600))]."""

    def __init__(self, nom: str, maximum: int, secondes: int) -> None:
        self.nom, self.maximum, self.secondes = nom, maximum, secondes

    def __call__(self, request: Request) -> None:
        periode = int(time.time()) // self.secondes
        cle = hmac.new(config.secret_key.encode(), f"{self.nom}|{adresse(request)}|{periode}".encode(),
                       "sha256").hexdigest()
        ajout = insert(Compteur).values(cle=cle, nombre=1)
        with request.app.state.sessions() as db:
            nombre = db.scalar(ajout.on_conflict_do_update(
                index_elements=[Compteur.cle], set_={"nombre": Compteur.nombre + 1}
            ).returning(Compteur.nombre))
            db.commit()
        if nombre > self.maximum:
            attente = self.secondes - int(time.time()) % self.secondes
            raise HTTPException(429, f"Trop de demandes. Réessayez dans {attente // 60 + 1} min.",
                                headers={"Retry-After": str(attente)})
