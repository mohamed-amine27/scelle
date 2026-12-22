"""Déplace vers S3 les fichiers encore dans la base : python -m app.deplacer"""

from botocore.exceptions import BotoCoreError, ClientError
from sqlalchemy import select

from app import stockage
from app.base import creer_moteur, creer_sessions
from app.config import config
from app.contenus import deplacer_vers_s3
from app.tables import Contenu


def principal() -> None:
    config.verifier()
    if not stockage.actif():
        raise SystemExit("Renseignez d'abord les lignes S3_ du fichier .env.")
    moteur = creer_moteur(config.database_url)
    with creer_sessions(moteur)() as db:
        restants = db.scalars(select(Contenu.id).where(~Contenu.externe)).all()
        for rang, contenu_id in enumerate(restants, 1):
            try:
                deplacer_vers_s3(db, contenu_id)
            except (BotoCoreError, ClientError) as erreur:
                raise SystemExit(f"Arrêt, sans perte : {erreur}. Corrigez les lignes S3_, puis relancez.") from None
            print(f"{rang}/{len(restants)} déplacé et relu")
    moteur.dispose()
    print("Tous les fichiers sont dans le stockage S3.")


if __name__ == "__main__":
    principal()
