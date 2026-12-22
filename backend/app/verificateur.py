"""Contrôle un dossier exporté, sans le site ni sa base : python verifier.py

Prérequis : pip install cryptography
"""

import hashlib
import json
import sys
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

ICI = Path(__file__).resolve().parent


def empreinte_entree(entree: dict) -> str:
    champs = {c: v for c, v in entree.items() if c not in ("empreinte", "signature")}
    texte = json.dumps(champs, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(texte.encode()).hexdigest()


def controler(racine: Path, cle_attendue: str | None = None) -> list[str]:
    manifeste = json.loads((racine / "manifeste.json").read_text(encoding="utf-8"))
    erreurs = []
    if cle_attendue and manifeste["cle_publique"] != cle_attendue:
        erreurs.append("La clé publique n'est pas celle qui est attendue")
    cle = Ed25519PublicKey.from_public_bytes(bytes.fromhex(manifeste["cle_publique"]))

    registre = {}
    for entree in manifeste["registre"]:
        try:
            cle.verify(bytes.fromhex(entree["signature"]), bytes.fromhex(entree["empreinte"]))
            valide = empreinte_entree(entree) == entree["empreinte"]
        except (InvalidSignature, ValueError):
            valide = False
        if valide:
            registre[entree["numero"]] = entree
        else:
            erreurs.append(f"Entrée {entree['numero']} du registre : MODIFIÉE")

    for fichier in manifeste["fichiers"]:
        chemin = racine / fichier["chemin"]
        entree = registre.get(fichier["entree"])
        if not chemin.is_file():
            erreurs.append(f"{fichier['chemin']} : ABSENT")
        elif entree is None or entree["sha256"] != hashlib.sha256(chemin.read_bytes()).hexdigest():
            erreurs.append(f"{fichier['chemin']} : MODIFIÉ")
        else:
            print(f"{fichier['chemin']} : intact, scellé le {entree['date']}")

    for jeton in manifeste.get("horodatages", []):
        numero, nom = jeton["numero"], f"horodatages/entree_{jeton['numero']}"
        entree = registre.get(numero)
        if entree is None or (racine / f"{nom}.bin").read_bytes().hex() != entree["empreinte"]:
            erreurs.append(f"Horodatage de l'entrée {numero} : MODIFIÉ")
        else:
            print(f"Entrée {numero} : datée par {jeton['autorite']} le {jeton['date']}. À confirmer avec")
            print(f"  openssl ts -verify -in {nom}.tsr -data {nom}.bin -CAfile certificat_de_l_autorite.pem")
    return erreurs


if __name__ == "__main__":
    # Comparez la clé avec celle publiée sur le site : elle prouve l'origine du registre.
    problemes = controler(ICI, sys.argv[1] if len(sys.argv) > 1 else None)
    print("\n".join(problemes) if problemes else "\nTous les fichiers sont intacts.")
    sys.exit(1 if problemes else 0)
