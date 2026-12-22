"""Connexion à PostgreSQL, en local ou dans le cloud, et application des migrations."""

from collections.abc import Iterator
from pathlib import Path
from typing import Annotated

from alembic import command
from alembic.config import Config as ConfigAlembic
from fastapi import Depends, Request
from sqlalchemy import Engine, create_engine, func, select
from sqlalchemy.engine import URL, make_url
from sqlalchemy.orm import Session, sessionmaker

MIGRATIONS = Path(__file__).resolve().parents[1] / "migrations"
VERROU_MIGRATION = 7_310_444


def lire_adresse(texte: str) -> URL:
    """Accepte l'adresse telle que la donnent les hébergeurs, même précédée de « psql »."""
    adresse = texte.strip().removeprefix("psql ").strip().strip("'\"")
    url = make_url(adresse)
    if url.get_backend_name() not in ("postgresql", "postgres"):
        raise ValueError("L'adresse doit commencer par postgresql://")
    return url.set(drivername="postgresql+psycopg")


def creer_moteur(adresse: str | URL) -> Engine:
    url = lire_adresse(adresse) if isinstance(adresse, str) else adresse
    return create_engine(
        url,
        pool_pre_ping=True,  # une base cloud gratuite s'endort : on vérifie avant d'utiliser
        pool_recycle=300,
        connect_args={
            "connect_timeout": 15,
            # Les connexions mutualisées du cloud n'acceptent pas toutes les requêtes préparées.
            "prepare_threshold": None,
        },
    )


def configuration_alembic() -> ConfigAlembic:
    configuration = ConfigAlembic()
    configuration.set_main_option("script_location", str(MIGRATIONS))
    return configuration


def migrer(moteur: Engine) -> None:
    """Met les tables à jour. Sans effet si elles le sont déjà."""
    configuration = configuration_alembic()
    with moteur.begin() as connexion:
        # Deux serveurs démarrés ensemble ne doivent pas créer les tables en même temps.
        connexion.execute(select(func.pg_advisory_xact_lock(VERROU_MIGRATION)))
        configuration.attributes["connexion"] = connexion
        command.upgrade(configuration, "head")


def creer_sessions(moteur: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=moteur, expire_on_commit=False)


def get_db(request: Request) -> Iterator[Session]:
    # Sans commit explicite, la fermeture annule tout : jamais d'écriture à moitié faite.
    with request.app.state.sessions() as db:
        yield db


Db = Annotated[Session, Depends(get_db)]
