"""Chiffrement des contenus et signature du registre.

Deux clés séparées : la première protège la confidentialité, la seconde l'authenticité.
Une personne qui n'a accès qu'à la base ne peut ni lire les preuves, ni fabriquer une
entrée valable du registre.
"""

import os
import re
from functools import lru_cache
from typing import IO

from cryptography.exceptions import InvalidSignature, InvalidTag
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from sqlalchemy import LargeBinary
from sqlalchemy.types import TypeDecorator

from app.config import config


@lru_cache
def _aes(secret: str) -> AESGCM:
    return AESGCM(HKDF(hashes.SHA256(), 32, None, b"scelle/contenus").derive(secret.encode()))


def chiffrer(clair: bytes, contexte: bytes) -> bytes:
    """`contexte` lie le contenu à son emplacement : l'échanger avec un autre le rend illisible."""
    sel = os.urandom(12)
    return sel + _aes(config.cle_chiffrement).encrypt(sel, clair, contexte)


def dechiffrer(chiffre: bytes, contexte: bytes) -> bytes:
    return _aes(config.cle_chiffrement).decrypt(chiffre[:12], chiffre[12:], contexte)


# --- Captures hors ligne -------------------------------------------------------
# L'appareil chiffre avec une clé publique : une fois la capture faite, même une personne qui
# tient le téléphone déverrouillé ne peut plus la relire. Seul ce serveur le peut.

@lru_cache
def _cle_capture(secret: str) -> ec.EllipticCurvePrivateKey:
    graine = HKDF(hashes.SHA256(), 48, None, b"scelle/captures").derive(secret.encode())
    ordre = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551  # courbe P-256
    return ec.derive_private_key(int.from_bytes(graine) % (ordre - 1) + 1, ec.SECP256R1())


def cle_publique_capture() -> str:
    return _cle_capture(config.cle_chiffrement).public_key().public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint).hex()


def dechiffrer_capture(source: IO[bytes], contexte: bytes, cible: IO[bytes]) -> None:
    """Format : clé éphémère (65 octets), sel (12), contenu AES-GCM, sceau (16).

    Lève InvalidTag si un octet a changé : `cible` ne doit être lue qu'après le retour."""
    fin = source.seek(0, 2) - 16
    if fin < 77:
        raise InvalidTag
    source.seek(fin)
    sceau = source.read(16)
    source.seek(0)
    try:
        ephemere = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), source.read(65))
    except ValueError as erreur:
        raise InvalidTag from erreur
    partage = _cle_capture(config.cle_chiffrement).exchange(ec.ECDH(), ephemere)
    cle = HKDF(hashes.SHA256(), 32, None, b"scelle/capture").derive(partage)
    lecteur = Cipher(algorithms.AES(cle), modes.GCM(source.read(12), sceau)).decryptor()
    lecteur.authenticate_additional_data(contexte)
    while (reste := fin - source.tell()) > 0:
        cible.write(lecteur.update(source.read(min(reste, 1024 * 1024))))
    lecteur.finalize()


class TexteChiffre(TypeDecorator):
    """Colonne de texte chiffrée automatiquement à l'écriture et déchiffrée à la lecture."""

    impl = LargeBinary
    cache_ok = True

    def process_bind_param(self, value, dialect):
        return None if value is None else chiffrer(value.encode(), b"texte")

    def process_result_value(self, value, dialect):
        return None if value is None else dechiffrer(bytes(value), b"texte").decode()


@lru_cache
def _cle_privee(secret: str) -> Ed25519PrivateKey:
    """64 caractères hexadécimaux, ou un secret au format libre généré par l'hébergeur."""
    if re.fullmatch(r"[0-9a-fA-F]{64}", secret):
        return Ed25519PrivateKey.from_private_bytes(bytes.fromhex(secret))
    return Ed25519PrivateKey.from_private_bytes(
        HKDF(hashes.SHA256(), 32, None, b"scelle/registre").derive(secret.encode()))


def signer(donnees: bytes) -> str:
    return _cle_privee(config.cle_signature).sign(donnees).hex()


def cle_publique() -> str:
    return _cle_privee(config.cle_signature).public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw).hex()


def signature_valide(donnees: bytes, signature: str, publique: str) -> bool:
    try:
        Ed25519PublicKey.from_public_bytes(bytes.fromhex(publique)).verify(
            bytes.fromhex(signature), donnees)
        return True
    except (InvalidSignature, ValueError):
        return False
