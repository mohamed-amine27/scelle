"""Contrôle d'un PDF signé hors de l'application, avec le certificat du commissaire de justice."""

import io
import logging
import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from asn1crypto import pem, x509
from pyhanko.pdf_utils.reader import PdfFileReader
from pyhanko.sign.diff_analysis import ModificationLevel
from pyhanko.sign.validation import validate_pdf_signature
from pyhanko.sign.validation.status import SignatureCoverageLevel
from pyhanko_certvalidator import ValidationContext

from app.config import config

# Le résultat est traité plus bas : les messages internes de la bibliothèque sont inutiles.
logging.getLogger("pyhanko.sign.validation").setLevel(logging.CRITICAL)


class SignatureRefusee(ValueError):
    pass


@dataclass(frozen=True)
class Signataire:
    nom: str
    autorite: str
    reconnue: bool | None  # None : aucune liste d'autorités n'est configurée sur ce serveur


@lru_cache
def _certificats(fichier: str, texte: str) -> list[x509.Certificate]:
    lots = [Path(fichier).read_bytes()] if fichier else []
    lots += [texte.encode()] if texte else []
    return [x509.Certificate.load(donnees) for lot in lots
            for _, _, donnees in pem.unarmor(lot, multiple=True)]


def _contexte() -> ValidationContext:
    """Le réseau n'est jamais utilisé : l'adresse à contacter viendrait du fichier d'un tiers."""
    connus = _certificats(config.signature_racines, config.signature_certificats)
    return ValidationContext(
        trust_roots=[c for c in connus if c.self_issued], allow_fetching=False,
        other_certs=[c for c in connus if not c.self_issued])


def _mots(nom: str) -> set[str]:
    sans_accent = unicodedata.normalize("NFD", nom).encode("ascii", "ignore").decode().lower()
    return set(re.findall(r"[a-z]+", sans_accent))


def _nom(sujet: x509.Name) -> str:
    champs = sujet.native
    complet = " ".join(str(champs[c]) for c in ("given_name", "surname") if champs.get(c))
    return (complet or str(champs.get("common_name") or sujet.human_friendly))[:300]


def lire_signataire(signe: bytes, prepare: bytes, titulaire: str) -> Signataire:
    """Vérifie que le PDF préparé ici a été signé, en dernier, par le titulaire du compte.

    Une signature PDF s'ajoute à la fin du fichier : le début doit rester identique, octet par
    octet. La révocation du certificat n'est pas contrôlée.
    """
    if not signe.startswith(prepare):
        raise SignatureRefusee("Ce PDF n'est pas celui préparé par Scellé, ou il a été réenregistré.")
    try:
        signatures = PdfFileReader(io.BytesIO(signe)).embedded_regular_signatures
        if not signatures:
            raise SignatureRefusee("Ce PDF ne contient aucune signature électronique.")
        etat = validate_pdf_signature(signatures[-1], _contexte())
        if not (etat.intact and etat.valid):
            raise SignatureRefusee("La signature de ce PDF n'est pas valable.")
        # Seules des données de validation de la signature peuvent suivre celle-ci.
        if (etat.coverage != SignatureCoverageLevel.ENTIRE_FILE and etat.modification_level
                not in (ModificationLevel.NONE, ModificationLevel.LTA_UPDATES)):
            raise SignatureRefusee("Le PDF a été modifié après sa signature.")
        certificat = etat.signing_cert
        nom = _nom(certificat.subject)
        if not _mots(titulaire) or not _mots(titulaire) <= _mots(nom):
            raise SignatureRefusee(
                f"Le certificat est au nom de « {nom} », pas de « {titulaire} ».")
        controlee = bool(config.signature_racines or config.signature_certificats)
        if controlee and not etat.trusted:
            raise SignatureRefusee("L'autorité qui a délivré ce certificat n'est pas reconnue ici, "
                                   "ou le certificat a expiré.")
        return Signataire(nom, _nom(certificat.issuer), True if controlee else None)
    except SignatureRefusee:
        raise
    except Exception as erreur:  # noqa: BLE001 - fichier fourni par un tiers
        raise SignatureRefusee("La signature de ce PDF est illisible.") from erreur
