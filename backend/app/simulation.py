"""Simule une fraude dans le registre, sur une copie en mémoire. La base n'est jamais modifiée."""

from types import SimpleNamespace

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.coffre import signer
from app.registre import calculer_empreinte, contenu, controler
from app.tables import Ancre, Entree

COPIE = 300  # dernières entrées relues : assez pour la démonstration
FRAUDES = {
    "modifier": "Une personne change une ligne du registre, directement dans la base.",
    "recalculer": "Elle recalcule aussi l'empreinte de la ligne, pour cacher son changement.",
    "supprimer": "Elle supprime la ligne.",
    "proprietaire": "Le propriétaire du serveur possède la clé de signature : il réécrit et signe de "
                    "nouveau toute la suite du registre.",
}
CHAMPS = ("numero", "date", "action", "dossier", "objet", "acteur", "sha256", "precedent",
          "empreinte", "signature")


def _sceller_de_nouveau(entree: SimpleNamespace) -> None:
    entree.empreinte = calculer_empreinte(contenu(entree))
    entree.signature = signer(bytes.fromhex(entree.empreinte))


def simuler(db: Session, fraude: str) -> dict | None:
    recentes = db.scalars(select(Entree).order_by(Entree.numero.desc()).limit(COPIE)).all()[::-1]
    copie = [SimpleNamespace(**{c: getattr(e, c) for c in CHAMPS}) for e in recentes]
    depart = copie[0] if copie else None
    cible = next((e for e in reversed(copie[1:-1]) if e.action == "preuve_scellee"), None)
    if cible is None:
        return None
    if fraude == "supprimer":
        copie.remove(cible)
    else:
        cible.sha256 = "0" * 8 + cible.sha256[8:]
    if fraude == "recalculer":
        cible.empreinte = calculer_empreinte(contenu(cible))
    if fraude == "proprietaire":
        precedent = None
        for entree in copie[copie.index(cible):]:
            entree.precedent = precedent or entree.precedent
            _sceller_de_nouveau(entree)
            precedent = entree.empreinte
    anomalies = controler(copie[1:], depuis=depart).anomalies
    temoins = {e.numero: e.empreinte for e in copie}
    ancres = db.scalars(select(Ancre).where(Ancre.numero >= cible.numero).order_by(Ancre.numero)).all()
    for ancre in ancres:
        if temoins.get(ancre.numero) not in (None, ancre.empreinte):
            anomalies.append({"numero": ancre.numero, "motif":
                              f"L'empreinte datée par {ancre.autorite} ne correspond plus"})
    return {"fraude": FRAUDES[fraude], "numero": cible.numero, "detectee": bool(anomalies),
            "anomalies": anomalies[:5], "horodatee": bool(ancres)}
