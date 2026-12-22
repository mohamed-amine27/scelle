import io

from fastapi import APIRouter, Response, UploadFile

from app import contenus, pdf, schemas
from app.avis import prevenir
from app.base import Db
from app.horloge import maintenant
from app.registre import inscrire
from app.routes.preuves import IMAGE_MAX, annuler_preparation, telecharger
from app.service import (
    PlaceLue, PlaceVerrouillee, element, exiger, nouveau_code, sceller, vue_dossier)
from app.signature import SignatureRefusee, lire_signataire
from app.tables import Constat
from app.temps_reel import signaler

routeur = APIRouter(tags=["Constats"], prefix="/dossiers/{dossier_id}/constats")
PDF_MAX = 50 * 1024 * 1024


def _controler_pieces(place: PlaceVerrouillee, donnees: schemas.ConstatEntree) -> list[str]:
    identifiants = list(dict.fromkeys(str(p) for p in donnees.preuves))
    for preuve_id in identifiants:
        element(place.dossier.preuves, preuve_id, "Preuve")
    return identifiants


def _brouillon(place: PlaceLue, constat_id: str) -> Constat:
    place.reserver("commissaire")
    constat = element(place.dossier.constats, constat_id, "Constat")
    exiger(constat.auteur_id == place.moi.id, "Constat introuvable.", 404)
    exiger(constat.scelle_id is None, "Ce constat est signé : il ne peut plus être modifié.")
    return constat


@routeur.post("", status_code=201)
def rediger(donnees: schemas.ConstatEntree, place: PlaceVerrouillee, db: Db) -> dict:
    place.reserver("commissaire")
    place.dossier.constats.append(Constat(
        auteur=place.moi, titre=donnees.titre, observations=donnees.observations,
        preuves=_controler_pieces(place, donnees)))
    db.commit()
    return vue_dossier(place)


@routeur.put("/{constat_id}")
def corriger(constat_id: str, donnees: schemas.ConstatEntree, place: PlaceVerrouillee, db: Db) -> dict:
    constat = _brouillon(place, constat_id)
    constat.titre, constat.observations = donnees.titre, donnees.observations
    constat.preuves = _controler_pieces(place, donnees)
    annuler_preparation(db, constat)
    db.commit()
    return vue_dossier(place)


@routeur.delete("/{constat_id}")
def abandonner(constat_id: str, place: PlaceVerrouillee, db: Db) -> dict:
    constat = _brouillon(place, constat_id)
    annuler_preparation(db, constat)
    place.dossier.constats.remove(constat)
    db.commit()
    return vue_dossier(place)


def _composer(place: PlaceVerrouillee, db: Db, constat: Constat, externe: bool) -> tuple[bytes, str]:
    """Contrôle chaque pièce, puis produit le PDF et le code imprimé dessus."""
    exiger(constat.preuves, "Ajoutez au moins une preuve avant de signer.")
    pieces = []
    for preuve_id in constat.preuves:
        preuve = element(place.dossier.preuves, preuve_id, "Preuve")
        with contenus.ouvrir(db, preuve.contenu_id, preuve.scelle.sha256) as fichier:
            image = preuve.type_mime.startswith("image/") and preuve.scelle.taille <= IMAGE_MAX
            pieces.append((preuve, fichier.read() if image else b""))
    code = nouveau_code()  # imprimé dans le PDF, donc choisi avant de calculer son empreinte
    return pdf.constat(constat, place.moi, pieces, code, maintenant(), externe), code


def _finaliser(place: PlaceVerrouillee, db: Db, constat: Constat, document: bytes, code: str) -> dict:
    annuler_preparation(db, constat)
    constat.contenu_id, sha256, taille = contenus.ranger(db, io.BytesIO(document), PDF_MAX)
    constat.scelle = sceller(db, "constat", sha256, taille, place, constat.id, code)
    prevenir(db, place.equipe, "constat", place.dossier, sauf=place.moi)
    db.commit()
    signaler(u.id for u in place.equipe)
    return vue_dossier(place)


@routeur.post("/{constat_id}/signer")
def signer(constat_id: str, place: PlaceVerrouillee, db: Db) -> dict:
    """Signature simple, par la plateforme, au nom du compte connecté."""
    constat = _brouillon(place, constat_id)
    return _finaliser(place, db, constat, *_composer(place, db, constat, externe=False))


# --- Signature avec le certificat personnel du commissaire de justice ----------

@routeur.post("/{constat_id}/preparer")
def preparer(constat_id: str, place: PlaceVerrouillee, db: Db) -> dict:
    """Fige le PDF à signer dans un logiciel de signature."""
    constat = _brouillon(place, constat_id)
    annuler_preparation(db, constat)
    document, constat.code_prevu = _composer(place, db, constat, externe=True)
    constat.a_signer_id = contenus.ranger(db, io.BytesIO(document), PDF_MAX)[0]
    db.commit()
    return vue_dossier(place)


@routeur.get("/{constat_id}/a-signer")
def lire_a_signer(constat_id: str, place: PlaceLue, db: Db) -> Response:
    constat = _brouillon(place, constat_id)
    exiger(constat.a_signer_id, "Préparez d'abord le PDF.")
    return telecharger(contenus.ouvrir(db, constat.a_signer_id), f"a_signer_{constat.code_prevu}.pdf",
                       "application/pdf")


@routeur.post("/{constat_id}/importer")
def importer(constat_id: str, fichier: UploadFile, place: PlaceVerrouillee, db: Db) -> dict:
    """Reçoit le PDF signé, contrôle la signature, puis scelle le document."""
    constat = _brouillon(place, constat_id)
    exiger(constat.a_signer_id, "Préparez d'abord le PDF.")
    signe = fichier.file.read(PDF_MAX + 1)
    exiger(len(signe) <= PDF_MAX, "Ce PDF dépasse 50 Mo.", 413)
    with contenus.ouvrir(db, constat.a_signer_id) as prepare:
        try:
            signataire = lire_signataire(signe, prepare.read(), place.moi.nom)
        except SignatureRefusee as erreur:
            exiger(False, str(erreur), 422)
    constat.signataire, constat.signature_autorite = signataire.nom, signataire.autorite
    constat.signature_reconnue = signataire.reconnue
    return _finaliser(place, db, constat, signe, constat.code_prevu)


@routeur.get("/{constat_id}/pdf")
def lire(constat_id: str, place: PlaceLue, db: Db) -> Response:
    constat = element(place.dossier.constats, constat_id, "Constat")
    exiger(constat.scelle, "Ce constat n'est pas encore signé.", 404)
    document = contenus.ouvrir(db, constat.contenu_id, constat.scelle.sha256)
    inscrire(db, "constat_consulte", dossier=place.dossier.id, objet=constat.id,
             acteur=place.moi.id, sha256=constat.scelle.sha256)
    db.commit()
    return telecharger(document, f"constat_{constat.scelle.code}.pdf", "application/pdf")
