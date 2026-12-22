"""Fichiers chiffrés par blocs de 4 Mo, dans la base ou dans un stockage S3.

Chaque bloc est lié à son fichier, à son rang et à sa position de dernier bloc : en
échanger, en retirer ou en ajouter un rend le fichier illisible.

PostgreSQL et S3 ne partagent pas de transaction. La table « a_effacer » évite les fichiers
orphelins : un fichier y est inscrit avant son envoi et en sort quand la base est validée ; un
fichier supprimé y entre dans la même transaction, et une tâche l'efface ensuite de S3.
"""

import hashlib
import tempfile
from collections.abc import Callable, Iterator
from datetime import timedelta
from typing import IO
from uuid import UUID, uuid4

from cryptography.exceptions import InvalidTag
from fastapi import HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy import delete, insert, select, update
from sqlalchemy.orm import Session

from app import stockage
from app.coffre import chiffrer, dechiffrer
from app.horloge import maintenant
from app.tables import AEffacer, Contenu, Morceau

BLOC = 4 * 1024 * 1024
ALTERE = HTTPException(409, "Ce fichier a été altéré : il n'est plus lisible.")


def _contexte(contenu_id: UUID, rang: int, dernier: bool) -> bytes:
    return contenu_id.bytes + rang.to_bytes(4) + (b"fin" if dernier else b"...")


def _ecrire(cle: UUID, source: IO[bytes], limite: int | None,
            poser: Callable[[int, bytes], object]) -> tuple[str, int, int]:
    """Chiffre et pose chaque bloc. Retourne l'empreinte, la taille et le nombre de blocs."""
    empreinte, taille, rang = hashlib.sha256(), 0, 0
    bloc = source.read(BLOC)
    if not bloc:
        raise HTTPException(422, "Le fichier est vide.")
    while bloc:
        suivant = source.read(BLOC)
        taille += len(bloc)
        if limite is not None and taille > limite:
            raise HTTPException(413, f"Le fichier dépasse {limite // 1024 // 1024} Mo.")
        empreinte.update(bloc)
        poser(rang, chiffrer(bloc, _contexte(cle, rang, not suivant)))
        bloc, rang = suivant, rang + 1
    return empreinte.hexdigest(), taille, rang


def _reserver(db: Session, cle: UUID) -> None:
    """Validé tout de suite, à part (merge : un déplacement interrompu se relance) : si la suite échoue, le fichier sera effacé de S3 demain."""
    with Session(db.get_bind()) as autre:
        autre.merge(AEffacer(contenu_id=cle, apres=maintenant() + timedelta(days=1)))
        autre.commit()


def ranger(db: Session, source: IO[bytes], limite: int) -> tuple[UUID, str, int]:
    """Enregistre le fichier et retourne son identifiant, son empreinte et sa taille."""
    cle, externe = uuid4(), stockage.actif()
    db.execute(insert(Contenu).values(id=cle, externe=externe))
    if externe:
        _reserver(db, cle)
        empreinte, taille, blocs = _ecrire(
            cle, source, limite, lambda rang, donnees: stockage.ecrire(cle, rang, donnees))
        db.execute(delete(AEffacer).where(AEffacer.contenu_id == cle))
    else:
        empreinte, taille, blocs = _ecrire(cle, source, limite, lambda rang, donnees: db.execute(
            insert(Morceau).values(contenu_id=cle, rang=rang, donnees=donnees)))
    db.execute(update(Contenu).where(Contenu.id == cle).values(blocs=blocs))
    return cle, empreinte, taille


def lire_blocs(db: Session, contenu_id: UUID) -> Iterator[bytes]:
    try:
        ancien, externe, blocs = db.execute(select(
            Contenu.donnees, Contenu.externe, Contenu.blocs).where(Contenu.id == contenu_id)).one()
        if ancien is not None:
            yield dechiffrer(ancien, contenu_id.bytes)
            return
        rangs = list(range(blocs)) if externe else db.scalars(select(Morceau.rang).where(
            Morceau.contenu_id == contenu_id).order_by(Morceau.rang)).all()
        if not rangs or rangs != list(range(len(rangs))):
            raise ALTERE
        for rang in rangs:
            donnees = stockage.lire(contenu_id, rang) if externe else db.scalar(select(
                Morceau.donnees).where(Morceau.contenu_id == contenu_id, Morceau.rang == rang))
            if donnees is None:
                raise ALTERE
            yield dechiffrer(donnees, _contexte(contenu_id, rang, rang == rangs[-1]))
    except InvalidTag as erreur:
        raise ALTERE from erreur


def ouvrir(db: Session, contenu_id: UUID, sha256: str | None = None) -> IO[bytes]:
    """Reconstitue le fichier et contrôle son empreinte avant d'en donner le premier octet."""
    sortie, empreinte = tempfile.TemporaryFile(), hashlib.sha256()
    try:
        for bloc in lire_blocs(db, contenu_id):
            sortie.write(bloc)
            empreinte.update(bloc)
        if sha256 and empreinte.hexdigest() != sha256:
            raise HTTPException(409, "Ce fichier ne correspond plus à son scellé.")
    except BaseException:
        sortie.close()
        raise
    sortie.seek(0)
    return sortie


def en_reponse(fichier: IO[bytes], type_mime: str, entetes: dict[str, str]) -> StreamingResponse:
    def blocs() -> Iterator[bytes]:
        with fichier:
            while bloc := fichier.read(BLOC):
                yield bloc

    taille = fichier.seek(0, 2)
    fichier.seek(0)
    return StreamingResponse(blocs(), media_type=type_mime,
                             headers={**entetes, "Content-Length": str(taille)})


def effacer(db: Session, identifiants: list[UUID | None]) -> None:
    cibles = Contenu.id.in_([i for i in identifiants if i])
    for externe in db.scalars(select(Contenu.id).where(cibles, Contenu.externe)).all():
        db.add(AEffacer(contenu_id=externe, apres=maintenant()))
    db.flush()
    db.execute(delete(Contenu).where(cibles))


def vider_corbeille(db: Session) -> None:
    """Efface de S3 les fichiers supprimés de la base, et ceux d'un envoi interrompu."""
    if not stockage.actif():
        return
    for ligne in db.scalars(select(AEffacer).where(AEffacer.apres <= maintenant()).limit(50)).all():
        stockage.effacer(ligne.contenu_id)
        db.delete(ligne)
        db.commit()


def deplacer_restants(db: Session) -> None:
    """Dès qu'un stockage S3 est réglé, y déplace peu à peu les fichiers encore dans la base."""
    if not stockage.actif():
        return
    for contenu_id in db.scalars(select(Contenu.id).where(~Contenu.externe).limit(5)).all():
        deplacer_vers_s3(db, contenu_id)


def deplacer_vers_s3(db: Session, contenu_id: UUID) -> None:
    """Copie, relit depuis S3, compare, et seulement ensuite efface la copie de la base."""
    with ouvrir(db, contenu_id) as fichier:
        _reserver(db, contenu_id)
        empreinte, _, blocs = _ecrire(contenu_id, fichier, None,
                                      lambda rang, donnees: stockage.ecrire(contenu_id, rang, donnees))
    db.execute(update(Contenu).where(Contenu.id == contenu_id).values(
        donnees=None, externe=True, blocs=blocs))
    ouvrir(db, contenu_id, empreinte).close()
    db.execute(delete(Morceau).where(Morceau.contenu_id == contenu_id))
    db.execute(delete(AEffacer).where(AEffacer.contenu_id == contenu_id))
    db.commit()
