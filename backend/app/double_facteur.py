"""Code à six chiffres d'une application d'authentification (TOTP, RFC 6238)."""

import base64
import hashlib
import hmac
import secrets
import time
from urllib.parse import quote

import segno

PERIODE = 30


def nouveau_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode()


def code(secret: str, pas: int) -> str:
    empreinte = hmac.digest(base64.b32decode(secret), pas.to_bytes(8), hashlib.sha1)
    debut = empreinte[-1] & 15
    return f"{(int.from_bytes(empreinte[debut:debut + 4]) & 0x7FFFFFFF) % 1_000_000:06}"


def verifier(secret: str, saisie: str, dernier: int) -> int | None:
    """Retourne le pas de temps accepté. `dernier` empêche d'utiliser deux fois le même code."""
    maintenant = int(time.time()) // PERIODE
    saisie = saisie.replace(" ", "")
    for pas in (maintenant - 1, maintenant, maintenant + 1):
        if pas > dernier and hmac.compare_digest(code(secret, pas), saisie):
            return pas
    return None


def qr_svg(secret: str, email: str) -> str:
    adresse = f"otpauth://totp/{quote('Scellé:' + email)}?secret={secret}&issuer={quote('Scellé')}"
    return segno.make(adresse, error="m").svg_data_uri(scale=5, border=2)


def codes_secours() -> list[str]:
    return [f"{secrets.token_hex(3)}-{secrets.token_hex(3)}" for _ in range(8)]


def hacher(code_secours: str) -> str:
    # Codes longs et aléatoires : un hachage simple suffit, contrairement aux mots de passe.
    return hashlib.sha256(code_secours.strip().lower().encode()).hexdigest()
