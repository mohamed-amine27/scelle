"""Lance tout ce qu'il faut aux tests de l'interface : python -m tests.serveurs_interface

Base remplie par la démonstration, autorité d'horodatage et messagerie locales, et deux serveurs
sur la même base. Le second impose la double authentification, comme en production. Deux autres
sites sont vides, pour l'installation et la restauration.
"""

import os
import signal
import subprocess
import sys
import tempfile
from pathlib import Path

from sqlalchemy import text

from app.base import creer_moteur, lire_adresse
from tests.autorite import Autorite
from tests.brevo import demarrer_brevo
from tests.facteur import demarrer_facteur

URL = os.getenv("E2E_DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/scelle_interface_tests")
CERTIFICAT = Path(tempfile.gettempdir()) / "scelle_autorite.pem"
COURRIELS = Path(tempfile.gettempdir()) / "scelle_courriels.txt"


def principal() -> None:
    adresse = lire_adresse(URL)
    if "test" not in (adresse.database or ""):
        sys.exit("Le nom de la base doit contenir « test », car elle est effacée.")
    neuves = [adresse.set(database=f"{adresse.database}_neuf{i}") for i in (1, 2)]
    service = creer_moteur(adresse.set(database="postgres")).execution_options(isolation_level="AUTOCOMMIT")
    with service.connect() as connexion:
        for base in (adresse, *neuves):
            connexion.execute(text(f'DROP DATABASE IF EXISTS "{base.database}" WITH (FORCE)'))
            connexion.execute(text(f'CREATE DATABASE "{base.database}"'))
    service.dispose()

    COURRIELS.write_text("", encoding="utf-8")

    def noter(message: str) -> None:
        with COURRIELS.open("a", encoding="utf-8") as fichier:
            fichier.write(message + "\n=====\n")

    facteur = demarrer_facteur(noter)
    brevo = demarrer_brevo(lambda c: noter(f"To: {c['to'][0]['email']}\n\n{c['textContent']}"))
    with tempfile.TemporaryDirectory() as dossier:
        autorite = Autorite(Path(dossier))
        CERTIFICAT.write_bytes(autorite.racine.read_bytes())
        commun = os.environ | {
            "DATABASE_URL": URL, "SECRET_KEY": "e" * 40, "CLE_CHIFFREMENT": "interface",
            "CLE_SIGNATURE": "42" * 32, "ADRESSE_SITE": "http://localhost:8100", "PERIODE_TACHES": "2",
            "PLUSIEURS_SERVEURS": "true", "TSA_URL": autorite.demarrer(), "TSA_RACINE": str(autorite.racine),
            "SMTP_HOTE": "127.0.0.1", "SMTP_PORT": str(facteur.server_address[1]),
            "SMTP_EXPEDITEUR": "ne-pas-repondre@scelle.test"}
        subprocess.run([sys.executable, "-m", "app.demo"], env=commun, check=True)
        serveurs = [subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "app.main:app", "--port", port],
            env=commun | {"DOUBLE_FACTEUR_OBLIGATOIRE": impose})
            for port, impose in (("8100", "false"), ("8101", "true"))]
        signal.signal(signal.SIGTERM, lambda *_: sys.exit())  # passe alors par « finally »
        # Deux sites neufs : le premier s'installe dans le navigateur, le second reçoit sa sauvegarde.
        neuf = {c: v for c, v in commun.items() if not c.startswith(("SMTP_", "TSA_"))} | {
            "CODE_INSTALLATION": "code-installation-test", "ADRESSE_SITE": "", "PLUSIEURS_SERVEURS": "false",
            "BREVO_ADRESSE": f"http://127.0.0.1:{brevo.server_port}"}
        serveurs += [subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "app.main:app", "--port", port],
            env=neuf | {"DATABASE_URL": base.render_as_string(hide_password=False)})
            for port, base in zip(("8102", "8103"), neuves, strict=True)]
        autorite_adresse = commun["TSA_URL"]
        CERTIFICAT.with_suffix(".url").write_text(autorite_adresse)
        try:
            serveurs[0].wait()
        finally:
            for serveur in serveurs:
                serveur.terminate()


if __name__ == "__main__":
    principal()
