"""Stockage facultatif des fichiers dans un espace compatible S3, hors de la base.

Il ne reçoit que des blocs déjà chiffrés : l'hébergeur ne peut pas les lire.
"""

from functools import lru_cache

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

from app.config import config


def actif() -> bool:
    return bool(config.s3_seau)


@lru_cache
def _client(adresse: str, region: str, identifiant: str, secret: str):
    return boto3.client("s3", endpoint_url=adresse or None, region_name=region,
                        aws_access_key_id=identifiant or None, aws_secret_access_key=secret or None,
                        config=Config(connect_timeout=10, read_timeout=60, retries={"max_attempts": 3}))


def _s3():
    return _client(config.s3_adresse, config.s3_region, config.s3_identifiant, config.s3_secret)


def _nom(contenu_id, rang: int) -> str:
    return f"{contenu_id}/{rang:06}"


def ecrire(contenu_id, rang: int, donnees: bytes) -> None:
    _s3().put_object(Bucket=config.s3_seau, Key=_nom(contenu_id, rang), Body=donnees)


def lire(contenu_id, rang: int) -> bytes | None:
    try:
        return _s3().get_object(Bucket=config.s3_seau, Key=_nom(contenu_id, rang))["Body"].read()
    except ClientError as erreur:
        if erreur.response["Error"]["Code"] in ("NoSuchKey", "404"):
            return None
        raise


def effacer(contenu_id) -> None:
    for page in _s3().get_paginator("list_objects_v2").paginate(
            Bucket=config.s3_seau, Prefix=f"{contenu_id}/"):
        for objet in page.get("Contents", []):
            _s3().delete_object(Bucket=config.s3_seau, Key=objet["Key"])


# --- Sauvegardes automatiques ----------------------------------------------------
# Elles sont chiffrées avant l'envoi, comme les fichiers : l'hébergeur S3 ne peut pas les lire.

DOSSIER_SAUVEGARDES = "sauvegardes/"


def deposer_sauvegarde(nom: str, chemin) -> None:
    _s3().upload_file(str(chemin), config.s3_seau, DOSSIER_SAUVEGARDES + nom)


def sauvegardes() -> list[str]:
    """Noms des sauvegardes déposées, de la plus ancienne à la plus récente."""
    noms = [objet["Key"].removeprefix(DOSSIER_SAUVEGARDES)
            for page in _s3().get_paginator("list_objects_v2").paginate(
                Bucket=config.s3_seau, Prefix=DOSSIER_SAUVEGARDES)
            for objet in page.get("Contents", [])]
    return sorted(noms)


def effacer_sauvegarde(nom: str) -> None:
    _s3().delete_object(Bucket=config.s3_seau, Key=DOSSIER_SAUVEGARDES + nom)
