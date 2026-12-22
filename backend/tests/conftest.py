import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.base import creer_moteur, migrer
from app.config import config
from app.main import app

# Base dédiée aux tests : elle est entièrement effacée.
URL = os.getenv("TEST_DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/scelle_tests")


@pytest.fixture(scope="session")
def moteur():
    moteur = creer_moteur(URL)
    if "test" not in (moteur.url.database or ""):
        pytest.exit("Le nom de la base de tests doit contenir « test », car elle est effacée.")
    with moteur.begin() as connexion:
        connexion.execute(text("DROP SCHEMA public CASCADE"))
        connexion.execute(text("CREATE SCHEMA public"))
    migrer(moteur)
    yield moteur
    moteur.dispose()


@pytest.fixture(autouse=True)
def configuration(monkeypatch):
    for cle, valeur in {"database_url": URL, "secret_key": "s" * 32, "cle_chiffrement": "essai",
                        "cle_signature": "42" * 32, "adresse_site": "https://scelle.test",
                        "taches_de_fond": False, "tsa_url": "", "smtp_hote": "",
                        "courriels_console": False, "double_facteur_obligatoire": False, "s3_seau": "",
                        "signature_racines": "", "plusieurs_serveurs": False, "proxys_de_confiance": 0,
                        "code_installation": "code-installation-test", "brevo_cle": "",
                        "expediteur_email": "", "expediteur_nom": "Votre espace", "tsa_certificats": "",
                        "signature_certificats": "", "essai_actif": True, "derniere_sauvegarde": "",
                        "tsa_racine": "", "editeur": ""}.items():
        monkeypatch.setattr(config, cle, valeur)


@pytest.fixture
def base(moteur):
    """Exécute du SQL directement, comme une personne qui aurait accès à la base."""
    with moteur.begin() as connexion:
        connexion.execute(text("ALTER TABLE registre DISABLE TRIGGER registre_protege"))
        for table in ("utilisateurs", "contenus", "scelles", "registre", "tentatives", "ancres",
                      "courriels", "compteurs", "a_effacer", "reglages"):
            connexion.execute(text(f"DELETE FROM {table}"))
        connexion.execute(text("ALTER TABLE registre ENABLE TRIGGER registre_protege"))

    def sql(requete: str, sans_protection: bool = False):
        with moteur.begin() as connexion:
            if sans_protection:
                connexion.execute(text("SET LOCAL session_replication_role = replica"))
            resultat = connexion.execute(text(requete))
            return resultat.scalars().all() if resultat.returns_rows else None

    return sql


@pytest.fixture
def client(base):
    with TestClient(app) as client:
        yield client
