from pathlib import PurePath
from typing import Annotated
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, Form, Response, UploadFile
from sqlalchemy import select

from app import schemas
from app.avis import prevenir
from app.base import Db
from app.contenus import en_reponse, ouvrir, ranger
from app.service import PlaceLue, exiger, identifiant, limite_taille
from app.tables import Message
from app.temps_reel import signaler

routeur = APIRouter(tags=["Messages"])


def _canal(place: PlaceLue, canal: str | UUID | None, lecture: bool = False) -> UUID | None:
    """Le déclarant parle en privé avec chaque membre ; un membre, avec le déclarant seul.

    Après le retrait d'un accès, le déclarant garde la lecture de ses anciens échanges."""
    if not canal:
        return None
    cible = identifiant(str(canal))
    ouverts = ("actif", "revoque") if lecture else ("actif",)
    autorises = ({a.utilisateur_id for a in place.dossier.acces if a.statut in ouverts}
                 if place.declarant else {place.moi.id})
    exiger(cible in autorises, "Cette conversation ne vous est pas ouverte.", 403)
    return cible


def _message(m: Message, place: PlaceLue) -> dict:
    return {"id": m.id, "auteur": m.auteur.nom, "role": m.auteur.role, "texte": m.texte,
            "date": m.date, "moi": m.auteur_id == place.moi.id,
            "piece": {"nom": m.piece_nom, "taille": m.piece_taille} if m.piece_id else None}


@routeur.get("/dossiers/{dossier_id}/messages")
def lire(place: PlaceLue, db: Db, canal: str | None = None) -> list[dict]:
    cible = _canal(place, canal, lecture=True)
    recents = db.scalars(
        select(Message).where(Message.dossier_id == place.dossier.id,
                              Message.canal.is_not_distinct_from(cible))
        .order_by(Message.id.desc()).limit(200)).all()
    return [_message(m, place) for m in reversed(recents)]


def _envoyer(place: PlaceLue, db: Db, message: Message) -> dict:
    db.add(message)
    lecteurs = [u for u in place.equipe
                if not message.canal or u.id in (place.dossier.declarant_id, message.canal)]
    prevenir(db, lecteurs, "message", place.dossier, sauf=place.moi)
    db.commit()
    signaler(u.id for u in lecteurs)
    return _message(message, place)


@routeur.post("/dossiers/{dossier_id}/messages", status_code=201)
def ecrire(donnees: schemas.MessageEntree, place: PlaceLue, db: Db) -> dict:
    return _envoyer(place, db, Message(
        dossier_id=place.dossier.id, canal=_canal(place, donnees.canal), auteur=place.moi,
        texte=donnees.texte))


@routeur.post("/dossiers/{dossier_id}/messages/piece", status_code=201)
def joindre(place: PlaceLue, db: Db, fichier: UploadFile,
            canal: Annotated[UUID | None, Form()] = None,
            texte: Annotated[str, Form(max_length=4000)] = "") -> dict:
    """Un document de travail, chiffré mais non scellé : une preuve se dépose dans « Preuves »."""
    cible = _canal(place, canal)
    contenu, _, taille = ranger(db, fichier.file, limite_taille(place.moi))
    nom = PurePath(fichier.filename or "document").name.replace("\x00", "")[:200] or "document"
    return _envoyer(place, db, Message(
        dossier_id=place.dossier.id, canal=cible, auteur=place.moi,
        texte=texte.strip().replace("\x00", ""), piece_id=contenu, piece_nom=nom, piece_taille=taille))


@routeur.get("/dossiers/{dossier_id}/messages/{message_id}/piece")
def lire_piece(message_id: int, place: PlaceLue, db: Db) -> Response:
    message = db.get(Message, message_id)
    exiger(message and message.dossier_id == place.dossier.id and message.piece_id,
           "Document introuvable.", 404)
    _canal(place, message.canal, lecture=True)
    return en_reponse(ouvrir(db, message.piece_id), "application/octet-stream", {
        "Content-Disposition": f"attachment; filename*=UTF-8''{quote(message.piece_nom)}"})
