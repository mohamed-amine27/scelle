"""Registre infalsifiable : une chaîne d'entrées signées.

Chaque entrée contient l'empreinte de la précédente, et sa propre empreinte est signée.
- Modifier une ligne change son empreinte : la signature ne correspond plus.
- Supprimer ou insérer une ligne casse la chaîne.
- Recalculer toute la chaîne est inutile sans la clé de signature, absente de la base.
Reste un cas : effacer les toutes dernières lignes. Le point de contrôle signé, à conserver
hors de la base, permet de le détecter.
"""

import hashlib
import json
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.coffre import cle_publique, signature_valide, signer
from app.horloge import maintenant
from app.tables import Entree

ORIGINE = "0" * 64
VERROU = 7_310_442  # numéro arbitraire du verrou PostgreSQL réservé au registre
ACTIONS = {
    "dossier_cree": "Dossier créé",
    "dossier_supprime": "Dossier supprimé",
    "preuve_scellee": "Preuve scellée",
    "preuve_decrite": "Description de preuve corrigée",
    "preuve_consultee": "Preuve consultée",
    "preuve_supprimee": "Preuve supprimée",
    "fait_ajoute": "Fait ajouté",
    "fait_modifie": "Fait modifié",
    "fait_retire": "Fait retiré",
    "echeance_ajoutee": "Échéance ajoutée",
    "echeance_modifiee": "Échéance terminée ou rouverte",
    "acces_ouvert": "Accès ouvert",
    "acces_retire": "Accès retiré",
    "constat_signe": "Constat signé",
    "constat_consulte": "Constat consulté",
    "dossier_exporte": "Dossier exporté",
}


def date_iso(date: datetime) -> str:
    return date.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def contenu(entree: Entree) -> dict:
    """Les champs protégés, dans une forme unique pour pouvoir recalculer l'empreinte."""
    def texte(valeur: UUID | None) -> str | None:
        return str(valeur) if valeur else None

    return {
        "numero": entree.numero, "date": date_iso(entree.date), "action": entree.action,
        "dossier": texte(entree.dossier), "objet": texte(entree.objet),
        "acteur": texte(entree.acteur), "sha256": entree.sha256, "precedent": entree.precedent,
    }


def calculer_empreinte(champs: dict) -> str:
    canonique = json.dumps(champs, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonique.encode()).hexdigest()


def inscrire(db: Session, action: str, *, dossier: UUID | None = None, objet: UUID | None = None,
             acteur: UUID | None = None, sha256: str | None = None) -> Entree:
    """Ajoute une entrée. À appeler en dernier : le registre reste verrouillé jusqu'au commit."""
    if action not in ACTIONS:
        raise ValueError(f"Action inconnue : {action}")
    db.execute(select(func.pg_advisory_xact_lock(VERROU)))
    derniere = db.scalar(select(Entree).order_by(Entree.numero.desc()).limit(1))
    entree = Entree(
        numero=derniere.numero + 1 if derniere else 1, date=maintenant(), action=action,
        dossier=dossier, objet=objet, acteur=acteur, sha256=sha256,
        precedent=derniere.empreinte if derniere else ORIGINE,
    )
    entree.empreinte = calculer_empreinte(contenu(entree))
    entree.signature = signer(bytes.fromhex(entree.empreinte))
    db.add(entree)
    db.flush()
    return entree


def en_document(entree: Entree) -> dict:
    return {**contenu(entree), "empreinte": entree.empreinte, "signature": entree.signature}


def entree_valide(entree: Entree) -> bool:
    return (calculer_empreinte(contenu(entree)) == entree.empreinte
            and signature_valide(bytes.fromhex(entree.empreinte), entree.signature, cle_publique()))


@dataclass
class Controle:
    total: int = 0
    anomalies: list[dict] = field(default_factory=list)

    @property
    def intact(self) -> bool:
        return not self.anomalies


def controler(entrees: Iterable[Entree], attendu: dict | None = None,
              depuis: Entree | None = None) -> Controle:
    """Relit toute la chaîne, ou la suite de `depuis`.

    `attendu` est un point de contrôle conservé hors de la base."""
    controle = Controle()
    precedent, numero = (depuis.empreinte, depuis.numero) if depuis else (ORIGINE, 0)
    empreintes: dict[int, str] = {}

    def signaler(n: int, motif: str) -> None:
        if len(controle.anomalies) < 20:
            controle.anomalies.append({"numero": n, "motif": motif})

    for entree in entrees:
        controle.total += 1
        if entree.numero != numero + 1:
            premiere, derniere = numero + 1, entree.numero - 1
            signaler(entree.numero, f"Entrée {premiere} supprimée" if premiere == derniere
                     else f"Entrées {premiere} à {derniere} supprimées")
        elif entree.precedent != precedent:
            signaler(entree.numero, "Le lien avec l'entrée précédente est rompu")
        if not entree_valide(entree):
            signaler(entree.numero, "Le contenu a été modifié après sa signature")
        precedent, numero = entree.empreinte, entree.numero
        if attendu and entree.numero == attendu["numero"]:
            empreintes[entree.numero] = entree.empreinte

    if attendu and empreintes.get(attendu["numero"]) != attendu["empreinte"]:
        signaler(attendu["numero"], "Le registre ne contient plus l'entrée du point de contrôle")
    return controle


def toutes(db: Session) -> Iterable[Entree]:
    return db.scalars(select(Entree).order_by(Entree.numero).execution_options(yield_per=1000))


def point_de_controle(db: Session) -> dict | None:
    derniere = db.scalar(select(Entree).order_by(Entree.numero.desc()).limit(1))
    return {**en_document(derniere), "cle_publique": cle_publique()} if derniere else None
