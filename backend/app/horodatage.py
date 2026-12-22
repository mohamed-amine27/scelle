"""Horodatage du registre par une autorité extérieure (RFC 3161).

Le serveur envoie seulement l'empreinte de la dernière entrée. L'autorité la signe avec sa
propre horloge : le jeton prouve que cette entrée, et toutes celles qu'elle suit, existaient
à cette date. Il se contrôle sans Scellé, par exemple avec openssl.
"""

import hashlib
import logging
from datetime import timedelta, timezone
from functools import lru_cache
from pathlib import Path

import certifi
import httpx
from cryptography.x509 import Certificate, load_der_x509_certificate, load_pem_x509_certificates
from cryptography.x509.oid import NameOID
from rfc3161_client import (
    HashAlgorithm, TimeStampResponse, TimestampRequestBuilder, VerificationError, VerifierBuilder,
    decode_timestamp_response)
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import config
from app.horloge import maintenant
from app.registre import calculer_empreinte, contenu
from app.tables import Ancre, Entree

trace = logging.getLogger("uvicorn.error")


class HorodatageImpossible(RuntimeError):
    pass


@lru_cache
def lire_certificats(texte: str) -> list[Certificate]:
    return load_pem_x509_certificates(texte.encode())


@lru_cache
def _racines(fichier: str) -> list[Certificate]:
    chemin = Path(fichier or certifi.where())
    return load_pem_x509_certificates(chemin.read_bytes())


def autorite(reponse: TimeStampResponse) -> str:
    numero = next(iter(reponse.signed_data.signer_infos)).serial_number
    for brut in reponse.signed_data.certificates:
        certificat = load_der_x509_certificate(brut)
        if certificat.serial_number == numero:
            noms = certificat.subject.get_attributes_for_oid(NameOID.COMMON_NAME)
            return str(noms[0].value) if noms else certificat.subject.rfc4514_string()
    return "Autorité inconnue"


def controler(jeton: bytes, donnees: bytes) -> TimeStampResponse:
    """Vérifie que le jeton porte bien sur ces données et qu'une autorité reconnue l'a signé."""
    try:
        reponse = decode_timestamp_response(jeton)
        constructeur = VerifierBuilder()
        ajoutes = lire_certificats(config.tsa_certificats) if config.tsa_certificats else []
        for racine in _racines(config.tsa_racine) + ajoutes:
            constructeur = constructeur.add_root_certificate(racine)
        constructeur.build().verify(reponse, hashlib.sha256(donnees).digest())
        return reponse
    except (VerificationError, ValueError, OSError) as erreur:
        raise HorodatageImpossible(f"Jeton refusé : {erreur}") from erreur


def demander(donnees: bytes) -> tuple[bytes, TimeStampResponse]:
    demande = (TimestampRequestBuilder().data(donnees).hash_algorithm(HashAlgorithm.SHA256)
               .nonce(nonce=True).cert_request(cert_request=True).build())
    try:
        reponse = httpx.post(config.tsa_url, content=demande.as_bytes(), timeout=10,
                             headers={"Content-Type": "application/timestamp-query"})
        reponse.raise_for_status()
    except httpx.HTTPError as erreur:
        raise HorodatageImpossible(f"Autorité injoignable : {erreur}") from erreur
    jeton = controler(reponse.content, donnees)
    if jeton.tst_info.nonce != demande.nonce:
        raise HorodatageImpossible("La réponse ne correspond pas à la demande")
    return reponse.content, jeton


def ancrer(db: Session) -> Ancre | None:
    """Horodate la dernière entrée du registre, si elle ne l'est pas déjà."""
    if not config.tsa_url:
        return None
    derniere = db.scalar(select(Entree).order_by(Entree.numero.desc()).limit(1))
    if derniere is None or db.get(Ancre, derniere.numero):
        return None
    precedente = db.scalar(select(Ancre).order_by(Ancre.numero.desc()).limit(1))
    if precedente and maintenant() - precedente.date < timedelta(hours=1) and not db.scalar(
            select(Entree.numero).where(Entree.numero > precedente.numero, Entree.action.in_(
                ("preuve_scellee", "constat_signe"))).limit(1)):
        return None  # seulement des consultations : une fois par heure suffit
    numero, empreinte = derniere.numero, derniere.empreinte
    db.rollback()  # aucune transaction ouverte pendant l'appel au tiers
    jeton, reponse = demander(bytes.fromhex(empreinte))
    ancre = Ancre(numero=numero, empreinte=empreinte, jeton=jeton, autorite=autorite(reponse),
                  date=reponse.tst_info.gen_time.astimezone(timezone.utc))
    db.add(ancre)
    db.commit()
    return ancre


def ancre_de(db: Session, numero: int) -> Ancre | None:
    """Premier horodatage qui couvre cette entrée, si la chaîne qui les relie est intacte."""
    ancre = db.scalar(select(Ancre).where(Ancre.numero >= numero).order_by(Ancre.numero).limit(1))
    if ancre is None:
        return None
    precedent, attendu = None, numero
    for entree in db.scalars(select(Entree).where(Entree.numero.between(numero, ancre.numero))
                             .order_by(Entree.numero)):
        if (entree.numero != attendu or precedent not in (None, entree.precedent)
                or calculer_empreinte(contenu(entree)) != entree.empreinte):
            return None
        precedent, attendu = entree.empreinte, attendu + 1
    if precedent != ancre.empreinte:
        return None
    try:
        controler(ancre.jeton, bytes.fromhex(ancre.empreinte))
    except HorodatageImpossible:
        return None
    return ancre


def vue_ancre(ancre: Ancre | None) -> dict | None:
    return {"numero": ancre.numero, "date": ancre.date, "autorite": ancre.autorite} if ancre else None


def anomalies(db: Session) -> list[dict]:
    trouvees = []
    for ancre, empreinte in db.execute(
            select(Ancre, Entree.empreinte).outerjoin(Entree, Entree.numero == Ancre.numero)):
        motif = None
        if empreinte != ancre.empreinte:
            motif = "L'entrée horodatée par le tiers a été modifiée ou supprimée"
        else:
            try:
                controler(ancre.jeton, bytes.fromhex(ancre.empreinte))
            except HorodatageImpossible:
                motif = "Le jeton d'horodatage n'est pas valable"
        if motif:
            trouvees.append({"numero": ancre.numero, "motif": motif})
    return trouvees[:20]
