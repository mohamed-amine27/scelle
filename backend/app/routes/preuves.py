import io
import shutil
import tempfile
from pathlib import PurePath
from typing import IO, Annotated
from urllib.parse import quote
from uuid import UUID, uuid4

from cryptography.exceptions import InvalidTag
from fastapi import APIRouter, Form, HTTPException, Response, UploadFile
from pydantic import AwareDatetime, ValidationError
from sqlalchemy import delete

from app import contenus, pdf, schemas
from app.avis import prevenir
from app.base import Db
from app.coffre import cle_publique, dechiffrer_capture
from app.essai import PREUVES_MAX
from app.contenus import BLOC, effacer, ranger
from app.horodatage import ancre_de
from app.images import origine
from app.registre import en_document, inscrire
from app.service import (
    PlaceLue, PlaceVerrouillee, element, exiger, limite_taille, sceller, vue_dossier, vue_preuve)
from app.tables import Constat, Entree, Preuve, Scelle
from app.temps_reel import signaler

routeur = APIRouter(tags=["Preuves"])
# Seuls ces types s'affichent dans la page. Les autres se téléchargent.
AFFICHABLES = {"image/jpeg", "image/png", "image/webp", "image/gif", "video/mp4", "video/webm",
               "video/quicktime", "audio/mpeg", "audio/mp4", "audio/ogg", "audio/webm", "audio/wav",
               "application/pdf", "text/plain"}
IMAGE_MAX = 40 * 1024 * 1024  # au-delà, les informations de la photo ne sont pas lues


def telecharger(fichier: IO[bytes], nom: str, type_mime: str) -> Response:
    return contenus.en_reponse(fichier, type_mime, {
        "Content-Disposition": f"attachment; filename*=UTF-8''{quote(nom)}"})


def annuler_preparation(db: Db, constat: Constat) -> None:
    """Un brouillon modifié n'est plus le PDF préparé pour la signature : celui-ci est effacé."""
    ancien, constat.a_signer_id, constat.code_prevu = constat.a_signer_id, None, None
    db.flush()
    contenus.effacer(db, [ancien])


def _enregistrer(place: PlaceVerrouillee, db: Db, fichier: IO[bytes], infos: schemas.InfosCapture,
                 cle_envoi: UUID, fait_id: UUID | None = None) -> dict:
    """L'appareil a calculé l'empreinte avant l'envoi. Le serveur la recalcule, puis scelle."""
    exiger(place.moi.essai_id is None or len(place.dossier.preuves) < PREUVES_MAX,
           f"L'essai est limité à {PREUVES_MAX} preuves.", 403)
    contenu, calculee, taille = ranger(db, fichier, limite_taille(place.moi))
    exiger(calculee == infos.sha256, "Le fichier a été altéré pendant l'envoi. Réessayez.", 422)
    if fait_id:
        element(place.dossier.faits, str(fait_id), "Fait")
    type_mime = infos.type if infos.type in AFFICHABLES else "application/octet-stream"
    details = [f"position de l'appareil {infos.position}"] if infos.position else []
    if type_mime.startswith("image/") and taille <= IMAGE_MAX:
        fichier.seek(0)
        details += filter(None, [origine(fichier.read())])
    preuve = Preuve(
        id=uuid4(), auteur=place.moi, fait_id=fait_id, cle_envoi=cle_envoi,
        nom=PurePath(infos.nom or "preuve").name.replace("\x00", "")[:200] or "preuve",
        description=infos.description.strip().replace("\x00", ""), type_mime=type_mime,
        capturee_le=infos.capturee_le, origine=", ".join(details) or None, directe=infos.directe,
        contenu_id=contenu)
    preuve.scelle = sceller(db, "preuve", calculee, taille, place, preuve.id)
    place.dossier.preuves.append(preuve)
    prevenir(db, place.equipe, "preuve", place.dossier, sauf=place.moi)
    db.commit()
    signaler(u.id for u in place.equipe)
    return vue_preuve(preuve)


def _deja_recue(place: PlaceVerrouillee, cle_envoi: UUID) -> dict | None:
    """Même envoi, répété après une coupure."""
    return next((vue_preuve(p) for p in place.dossier.preuves if p.cle_envoi == cle_envoi), None)


@routeur.post("/dossiers/{dossier_id}/preuves", status_code=201)
def deposer(
    place: PlaceVerrouillee,
    db: Db,
    fichier: UploadFile,
    sha256: Annotated[schemas.Empreinte, Form()],
    cle_envoi: Annotated[UUID, Form()],
    capturee_le: Annotated[AwareDatetime | None, Form()] = None,
    description: Annotated[str, Form(max_length=2000)] = "",
    fait_id: Annotated[UUID | None, Form()] = None,
    directe: Annotated[bool, Form()] = False,
    position: Annotated[schemas.Position, Form()] = "",
) -> dict:
    if existante := _deja_recue(place, cle_envoi):
        return existante
    infos = schemas.InfosCapture.model_construct(
        nom=fichier.filename, type=fichier.content_type, sha256=sha256, capturee_le=capturee_le,
        description=description, position=position, directe=directe)
    return _enregistrer(place, db, fichier.file, infos, cle_envoi, fait_id)


@routeur.post("/dossiers/{dossier_id}/captures", status_code=201)
def recevoir_capture(place: PlaceVerrouillee, db: Db, fichier: UploadFile,
                     cle_envoi: Annotated[UUID, Form()]) -> dict:
    """Reçoit une capture chiffrée sur l'appareil avec la clé publique du serveur."""
    if existante := _deja_recue(place, cle_envoi):
        return existante
    with tempfile.TemporaryFile() as clair, tempfile.TemporaryFile() as photo:
        try:
            dechiffrer_capture(fichier.file, f"{place.dossier.id}/{cle_envoi}".encode(), clair)
            clair.seek(0)
            infos = schemas.InfosCapture.model_validate_json(clair.read(int.from_bytes(clair.read(4))))
        except (InvalidTag, ValidationError) as erreur:
            raise HTTPException(422, "Cette capture a été altérée sur l'appareil.") from erreur
        shutil.copyfileobj(clair, photo, BLOC)
        photo.seek(0)
        return _enregistrer(place, db, photo, infos, cle_envoi)


@routeur.put("/dossiers/{dossier_id}/preuves/{preuve_id}")
def decrire(preuve_id: str, donnees: schemas.PreuveModif, place: PlaceVerrouillee, db: Db) -> dict:
    """La description se corrige ; le fichier et son scellé, jamais."""
    preuve = element(place.dossier.preuves, preuve_id, "Preuve")
    exiger(place.declarant or preuve.auteur_id == place.moi.id, "Cette preuve n'est pas la vôtre.", 403)
    if donnees.fait_id:
        element(place.dossier.faits, str(donnees.fait_id), "Fait")
    preuve.description, preuve.fait_id = donnees.description, donnees.fait_id
    inscrire(db, "preuve_decrite", dossier=place.dossier.id, objet=preuve.id, acteur=place.moi.id)
    db.commit()
    signaler(u.id for u in place.equipe)
    return vue_dossier(place)


@routeur.delete("/dossiers/{dossier_id}/preuves/{preuve_id}")
def supprimer(preuve_id: str, place: PlaceVerrouillee, db: Db) -> dict:
    place.reserver("declarant")
    preuve = element(place.dossier.preuves, preuve_id, "Preuve")
    exiger(not any(c.scelle_id and preuve_id in c.preuves for c in place.dossier.constats),
           "Cette preuve figure dans un constat signé : elle ne peut plus être supprimée.")
    for constat in place.dossier.constats:
        if preuve_id in constat.preuves:
            constat.preuves = [p for p in constat.preuves if p != preuve_id]
            annuler_preparation(db, constat)
    contenu, scelle = preuve.contenu_id, preuve.scelle
    db.execute(delete(Preuve).where(Preuve.id == preuve.id))
    effacer(db, [contenu])
    db.execute(delete(Scelle).where(Scelle.id == scelle.id))
    inscrire(db, "preuve_supprimee", dossier=place.dossier.id, objet=preuve.id,
             acteur=place.moi.id, sha256=scelle.sha256)
    db.commit()
    db.expire_all()
    signaler(u.id for u in place.equipe)
    return vue_dossier(place)


@routeur.get("/dossiers/{dossier_id}/preuves/{preuve_id}/fichier")
def ouvrir(preuve_id: str, place: PlaceLue, db: Db) -> Response:
    """Chaque ouverture est inscrite au registre : on sait qui a vu la preuve, et quand."""
    preuve = element(place.dossier.preuves, preuve_id, "Preuve")
    fichier = contenus.ouvrir(db, preuve.contenu_id, preuve.scelle.sha256)
    inscrire(db, "preuve_consultee", dossier=place.dossier.id, objet=preuve.id,
             acteur=place.moi.id, sha256=preuve.scelle.sha256)
    db.commit()
    return telecharger(fichier, preuve.nom, preuve.type_mime)


@routeur.get("/dossiers/{dossier_id}/preuves/{preuve_id}/certificat")
def certificat(preuve_id: str, place: PlaceLue, db: Db) -> Response:
    preuve = element(place.dossier.preuves, preuve_id, "Preuve")
    entree = {**en_document(db.get_one(Entree, preuve.scelle.entree)), "cle_publique": cle_publique()}
    document = pdf.certificat(preuve, entree, ancre_de(db, preuve.scelle.entree))
    return telecharger(io.BytesIO(document), f"certificat_{preuve.scelle.code}.pdf", "application/pdf")
