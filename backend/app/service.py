"""Droits d'accès, scellement et vues. Toutes les routes passent par ces fonctions."""

import secrets
from dataclasses import dataclass
from typing import Annotated
from uuid import UUID

from fastapi import Depends, HTTPException
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.base import Db
from app.config import config
from app.contenus import effacer
from app.horloge import aujourd_hui
from app.registre import ACTIONS, inscrire
from app.securite import Connecte
from app.tables import Constat, Dossier, Entree, Journal, Message, Preuve, Scelle, Utilisateur

ROLES = {"declarant": "Déclarant", "association": "Association", "avocat": "Avocat",
         "commissaire": "Commissaire de justice", "admin": "Administrateur", "editeur": "Éditeur"}
# Sans 0, O, 1, I et L : le code se recopie à la main sans erreur.
ALPHABET = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"


def identifiant(valeur: str) -> UUID:
    try:
        return UUID(valeur)
    except ValueError as erreur:
        raise HTTPException(404, "Élément introuvable.") from erreur


def exiger(condition: object, refus: str, code: int = 409) -> None:
    if not condition:
        raise HTTPException(code, refus)


# --- Droits ------------------------------------------------------------------

@dataclass(frozen=True)
class Place:
    """La place d'un utilisateur dans un dossier."""

    dossier: Dossier
    moi: Utilisateur

    @property
    def declarant(self) -> bool:
        return self.dossier.declarant_id == self.moi.id

    def reserver(self, *roles: str) -> None:
        role = "declarant" if self.declarant else self.moi.role
        exiger(role in roles, "Votre rôle ne permet pas cette action.", 403)

    @property
    def equipe(self) -> list[Utilisateur]:
        return [self.dossier.declarant] + [
            a.utilisateur for a in self.dossier.acces if a.statut == "actif"]


def _place(verrouiller: bool):
    def trouver(dossier_id: str, moi: Connecte, db: Db) -> Place:
        requete = select(Dossier).where(Dossier.id == identifiant(dossier_id))
        dossier = db.scalar(requete.with_for_update(of=Dossier) if verrouiller else requete)
        # 404 aussi sans droit d'accès : l'existence d'un dossier n'est jamais révélée.
        if dossier is None or moi.id not in {u.id for u in Place(dossier, moi).equipe}:
            raise HTTPException(404, "Dossier introuvable.")
        return Place(dossier, moi)

    return trouver


PlaceLue = Annotated[Place, Depends(_place(False))]
PlaceVerrouillee = Annotated[Place, Depends(_place(True))]


def limite_taille(compte: Utilisateur) -> int:
    """En octets. Un essai sans compte ne doit pas remplir le stockage."""
    return (10 if compte.essai_id else config.taille_max_mo) * 1024 * 1024


def exiger_email_confirme(compte: Utilisateur) -> None:
    """Avant tout échange avec autrui. Sceller une preuve reste possible sans attendre."""
    exiger(compte.email_confirme or not config.courriels_actifs,
           "Confirmez d'abord votre adresse e-mail dans « Mon compte ».", 403)


def element(liste: list, cible: str, nom: str = "Élément"):
    trouve = next((e for e in liste if e.id == identifiant(cible)), None)
    if trouve is None:
        raise HTTPException(404, f"{nom} introuvable.")
    return trouve


# --- Scellés et suppression --------------------------------------------------

def nouveau_code() -> str:
    code = "".join(secrets.choice(ALPHABET) for _ in range(12))
    return f"{code[:4]}-{code[4:8]}-{code[8:]}"


def sceller(db: Session, type_: str, sha256: str, taille: int, place: Place, objet: UUID,
            code: str | None = None) -> Scelle:
    """Inscrit l'empreinte au registre, puis crée le scellé qui porte le code public."""
    action = "preuve_scellee" if type_ == "preuve" else "constat_signe"
    entree = inscrire(db, action, dossier=place.dossier.id, objet=objet, acteur=place.moi.id,
                      sha256=sha256)
    scelle = Scelle(code=code or nouveau_code(), type=type_, sha256=sha256, taille=taille,
                    entree=entree.numero, date=entree.date)
    db.add(scelle)
    db.flush()
    return scelle


def effacer_dossier(db: Session, dossier: Dossier, acteur: UUID) -> None:
    """Efface les contenus. Le registre garde seulement des empreintes, sans nom ni texte."""
    pieces = [*dossier.preuves, *dossier.constats]
    contenus = [p.contenu_id for p in pieces] + [c.a_signer_id for c in dossier.constats]
    contenus += db.scalars(select(Message.piece_id).where(Message.dossier_id == dossier.id))
    scelles = [p.scelle_id for p in pieces if p.scelle_id]
    db.execute(delete(Dossier).where(Dossier.id == dossier.id))
    effacer(db, contenus)
    db.execute(delete(Scelle).where(Scelle.id.in_(scelles)))
    inscrire(db, "dossier_supprime", dossier=dossier.id, acteur=acteur)


# --- Vues --------------------------------------------------------------------

def noter(db: Session, auteur: Utilisateur | str, action: str) -> None:
    """Ajoute une ligne au journal. La route appelante valide la transaction."""
    db.add(Journal(auteur=auteur if isinstance(auteur, str) else f"{auteur.nom} ({auteur.email})", action=action))


def journal(db: Session, nombre: int = 50) -> list[dict]:
    return [{"date": j.date, "auteur": j.auteur, "action": j.action}
            for j in db.scalars(select(Journal).order_by(Journal.id.desc()).limit(nombre))]


def vue_personne(u: Utilisateur) -> dict:
    return {"id": str(u.id), "nom": u.nom, "role": u.role, "organisation": u.organisation,
            "ville": u.ville}


def vue_scelle(s: Scelle) -> dict:
    return {"code": s.code, "sha256": s.sha256, "taille": s.taille, "numero": s.entree,
            "date": s.date}


def vue_preuve(p: Preuve) -> dict:
    return {
        "id": str(p.id), "nom": p.nom, "description": p.description, "type_mime": p.type_mime,
        "capturee_le": p.capturee_le, "directe": p.directe, "origine": p.origine, "auteur": vue_personne(p.auteur),
        "fait_id": str(p.fait_id) if p.fait_id else None, "scelle": vue_scelle(p.scelle),
    }


def vue_constat(c: Constat) -> dict:
    return {
        "id": str(c.id), "titre": c.titre, "observations": c.observations, "preuves": c.preuves,
        "auteur": vue_personne(c.auteur), "cree_le": c.cree_le,
        "scelle": vue_scelle(c.scelle) if c.scelle else None,
        "a_signer": c.a_signer_id is not None, "signataire": c.signataire,
        "signature_autorite": c.signature_autorite, "signature_reconnue": c.signature_reconnue,
    }


def vue_resume(dossier: Dossier) -> dict:
    ouvertes = [e.date for e in dossier.echeances if not e.faite]
    return {
        "id": str(dossier.id), "titre": dossier.titre, "nature": dossier.nature,
        "declarant": dossier.declarant.nom, "cree_le": dossier.cree_le,
        "preuves": len(dossier.preuves), "prochaine_echeance": min(ouvertes, default=None),
    }


def vue_dossier(place: Place) -> dict:
    dossier, moi = place.dossier, place.moi
    # Un brouillon de constat reste privé jusqu'à sa signature.
    constats = [c for c in dossier.constats if c.scelle or c.auteur_id == moi.id]
    # Seul le déclarant voit les demandes en attente et les refus.
    acces = [a for a in dossier.acces if place.declarant or a.statut == "actif"
             or a.propose_par == moi.id]
    return {
        **vue_resume(dossier), "description": dossier.description,
        "mon_role": "declarant" if place.declarant else moi.role, "moi": str(moi.id),
        "declarant_id": str(dossier.declarant_id),
        "equipe": [{**vue_personne(a.utilisateur), "statut": a.statut} for a in acces],
        "faits": [{"id": str(f.id), "date": f.date, "texte": f.texte,
                   "modifiable": f.auteur_id == moi.id or place.declarant} for f in dossier.faits],
        "preuves": [vue_preuve(p) for p in dossier.preuves],
        "echeances": [{"id": str(e.id), "libelle": e.libelle, "date": e.date, "etapes": e.etapes,
                       "faite": e.faite, "jours": (e.date - aujourd_hui()).days}
                      for e in dossier.echeances],
        "constats": [vue_constat(c) for c in constats],
    }


def vue_entree(entree: Entree, noms: dict[UUID, str]) -> dict:
    return {"numero": entree.numero, "date": entree.date, "action": ACTIONS[entree.action],
            "acteur": noms.get(entree.acteur, "Compte supprimé"),
            "objet": str(entree.objet) if entree.objet else None,
            "sha256": entree.sha256, "empreinte": entree.empreinte}
