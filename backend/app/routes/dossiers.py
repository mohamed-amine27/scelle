import json
import re
import shutil
import tempfile
import zipfile
from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, Response
from sqlalchemy import or_, select

from app import pdf, schemas
from app.avis import prevenir
from app.base import Db
from app.coffre import cle_publique
from app.contenus import BLOC, en_reponse, ouvrir
from app.delais import REGLES
from app.horloge import maintenant
from app.horodatage import vue_ancre
from app.registre import en_document, entree_valide, inscrire
from app.securite import Connecte
from app.service import (
    PlaceLue, PlaceVerrouillee, effacer_dossier, element, exiger, exiger_email_confirme, identifiant,
    vue_dossier, vue_entree, vue_personne, vue_resume)
from app.tables import Acces, Ancre, Dossier, Echeance, Entree, Fait, Utilisateur
from app.temps_reel import signaler

routeur = APIRouter(tags=["Dossiers"])
VERIFICATEUR = Path(__file__).resolve().parents[1] / "verificateur.py"


@routeur.get("/dossiers")
def lister(moi: Connecte, db: Db) -> list[dict]:
    actifs = select(Acces.dossier_id).where(Acces.utilisateur_id == moi.id, Acces.statut == "actif")
    dossiers = db.scalars(
        select(Dossier).where(or_(Dossier.declarant_id == moi.id, Dossier.id.in_(actifs)))
        .order_by(Dossier.cree_le.desc()))
    return [vue_resume(d) for d in dossiers]


@routeur.post("/dossiers", status_code=201)
def creer(donnees: schemas.DossierEntree, moi: Connecte, db: Db) -> dict:
    exiger(moi.role == "declarant", "Seul un déclarant ouvre un dossier.", 403)
    dossier = Dossier(declarant=moi, **donnees.model_dump())
    db.add(dossier)
    db.flush()
    inscrire(db, "dossier_cree", dossier=dossier.id, acteur=moi.id)
    db.commit()
    return vue_resume(dossier)


@routeur.get("/dossiers/{dossier_id}")
def lire(place: PlaceLue) -> dict:
    return vue_dossier(place)


@routeur.put("/dossiers/{dossier_id}")
def corriger(donnees: schemas.DossierEntree, place: PlaceVerrouillee, db: Db) -> dict:
    place.reserver("declarant")
    for champ, valeur in donnees.model_dump().items():
        setattr(place.dossier, champ, valeur)
    db.commit()
    signaler(u.id for u in place.equipe)
    return vue_dossier(place)


@routeur.delete("/dossiers/{dossier_id}", status_code=204)
def supprimer(place: PlaceVerrouillee, db: Db) -> None:
    place.reserver("declarant")
    equipe = [u.id for u in place.equipe]
    effacer_dossier(db, place.dossier, place.moi.id)
    db.commit()
    signaler(equipe)


# --- Faits -------------------------------------------------------------------

@routeur.post("/dossiers/{dossier_id}/faits", status_code=201)
def ajouter_fait(donnees: schemas.FaitEntree, place: PlaceVerrouillee, db: Db) -> dict:
    place.reserver("declarant", "association", "avocat")
    fait = Fait(id=uuid4(), auteur_id=place.moi.id, **donnees.model_dump())
    place.dossier.faits.append(fait)
    inscrire(db, "fait_ajoute", dossier=place.dossier.id, objet=fait.id, acteur=place.moi.id)
    db.commit()
    db.refresh(place.dossier)
    signaler(u.id for u in place.equipe)
    return vue_dossier(place)


@routeur.put("/dossiers/{dossier_id}/faits/{fait_id}")
def modifier_fait(fait_id: str, donnees: schemas.FaitEntree, place: PlaceVerrouillee, db: Db) -> dict:
    """Le registre garde la date et l'auteur de la modification, sans le texte."""
    fait = element(place.dossier.faits, fait_id, "Fait")
    exiger(place.declarant or fait.auteur_id == place.moi.id, "Ce fait n'est pas le vôtre.", 403)
    fait.date, fait.texte = donnees.date, donnees.texte
    inscrire(db, "fait_modifie", dossier=place.dossier.id, objet=fait.id, acteur=place.moi.id)
    db.commit()
    db.refresh(place.dossier)
    signaler(u.id for u in place.equipe)
    return vue_dossier(place)


@routeur.delete("/dossiers/{dossier_id}/faits/{fait_id}")
def retirer_fait(fait_id: str, place: PlaceVerrouillee, db: Db) -> dict:
    fait = element(place.dossier.faits, fait_id, "Fait")
    exiger(place.declarant or fait.auteur_id == place.moi.id, "Ce fait n'est pas le vôtre.", 403)
    db.delete(fait)
    inscrire(db, "fait_retire", dossier=place.dossier.id, objet=fait.id, acteur=place.moi.id)
    db.commit()
    db.expire_all()  # les preuves liées perdent leur lien dans la base
    signaler(u.id for u in place.equipe)
    return vue_dossier(place)


# --- Équipe ------------------------------------------------------------------

@routeur.get("/professionnels")
def annuaire(moi: Connecte, db: Db) -> list[dict]:
    professionnels = db.scalars(
        select(Utilisateur).where(Utilisateur.role.in_(("association", "avocat", "commissaire")),
                                  Utilisateur.actif, Utilisateur.valide,
                                  Utilisateur.essai_id.is_not_distinct_from(moi.essai_id)).order_by(Utilisateur.ville, Utilisateur.nom))
    return [vue_personne(u) for u in professionnels]


@routeur.get("/invitations")
def invitations(moi: Connecte, db: Db) -> list[dict]:
    """Avant d'accepter, un professionnel voit seulement qui demande et pour quel sujet."""
    recues = db.scalars(select(Acces).where(Acces.utilisateur_id == moi.id, Acces.statut == "invite")
                        .order_by(Acces.cree_le))
    return [{"dossier_id": str(a.dossier_id), "declarant": a.dossier.declarant.nom,
             "nature": a.dossier.nature, "date": a.cree_le} for a in recues]


@routeur.post("/invitations/{dossier_id}")
def repondre(dossier_id: str, donnees: schemas.AccesDecision, moi: Connecte, db: Db) -> dict:
    exiger(donnees.decision != "revoquer", "Réponse impossible.", 422)
    acces = db.scalar(select(Acces).where(
        Acces.dossier_id == identifiant(dossier_id), Acces.utilisateur_id == moi.id,
        Acces.statut == "invite").with_for_update(of=Acces))
    exiger(acces, "Cette invitation n'existe plus.", 404)
    accepte = donnees.decision == "accepter"
    if accepte:
        exiger_email_confirme(moi)
    acces.statut = "actif" if accepte else "refuse"
    if accepte:
        inscrire(db, "acces_ouvert", dossier=acces.dossier_id, objet=moi.id, acteur=moi.id)
    prevenir(db, [acces.dossier.declarant], "acceptee" if accepte else "refusee", acces.dossier)
    db.commit()
    signaler([acces.dossier.declarant_id, moi.id])
    return {"statut": acces.statut}


@routeur.post("/dossiers/{dossier_id}/acces", status_code=201)
def inviter(donnees: schemas.AccesEntree, place: PlaceVerrouillee, db: Db) -> dict:
    """Le déclarant invite. Une association propose seulement : le déclarant devra approuver."""
    place.reserver("declarant", "association")
    exiger_email_confirme(place.moi)
    cible = db.get(Utilisateur, donnees.utilisateur_id)
    exiger(cible and cible.actif and cible.valide and cible.essai_id == place.moi.essai_id and cible.role in ("association", "avocat", "commissaire"),
           "Professionnel introuvable.", 404)
    existant = next((a for a in place.dossier.acces if a.utilisateur_id == cible.id), None)
    exiger(existant is None or existant.statut in ("refuse", "revoque"),
           "Cette personne fait déjà partie de l'équipe ou a déjà été invitée.")
    statut = "invite" if place.declarant else "propose"
    if existant:
        exiger(place.declarant or existant.statut != "revoque",
               "Le déclarant a retiré cet accès : lui seul peut le rouvrir.")
        existant.statut, existant.propose_par = statut, place.moi.id
    else:
        place.dossier.acces.append(Acces(
            utilisateur=cible, statut=statut, propose_par=place.moi.id))
    if place.declarant:
        prevenir(db, [cible], "demande", place.dossier)
    else:
        prevenir(db, [place.dossier.declarant], "proposition", place.dossier)
    db.commit()
    signaler([*(u.id for u in place.equipe), cible.id])
    return vue_dossier(place)


@routeur.patch("/dossiers/{dossier_id}/acces/{utilisateur_id}")
def decider_acces(utilisateur_id: str, donnees: schemas.AccesDecision, place: PlaceVerrouillee,
                  db: Db) -> dict:
    place.reserver("declarant")
    acces = next((a for a in place.dossier.acces if str(a.utilisateur_id) == utilisateur_id), None)
    exiger(acces, "Accès introuvable.", 404)
    if donnees.decision == "revoquer":
        exiger(acces.statut in ("invite", "actif"), "Cet accès est déjà fermé.")
        ouvert = acces.statut == "actif"
        acces.statut = "revoque"
        if ouvert:
            prevenir(db, [acces.utilisateur], "acces_ferme", place.dossier)
            inscrire(db, "acces_retire", dossier=place.dossier.id, objet=acces.utilisateur_id,
                     acteur=place.moi.id)
    else:
        exiger(acces.statut == "propose", "Aucune proposition n'attend votre accord.")
        acces.statut = "invite" if donnees.decision == "accepter" else "refuse"
        if acces.statut == "invite":
            prevenir(db, [acces.utilisateur], "demande", place.dossier)
    db.commit()
    signaler([*(u.id for u in place.equipe), acces.utilisateur_id])
    return vue_dossier(place)


# --- Délais ------------------------------------------------------------------

def _ajouter_echeance(place: PlaceVerrouillee, db: Db, **champs) -> dict:
    echeance = Echeance(id=uuid4(), auteur_id=place.moi.id, faite=False, **champs)
    place.dossier.echeances.append(echeance)
    inscrire(db, "echeance_ajoutee", dossier=place.dossier.id, objet=echeance.id, acteur=place.moi.id)
    db.commit()
    db.refresh(place.dossier)
    signaler(u.id for u in place.equipe)
    return vue_dossier(place)


@routeur.post("/dossiers/{dossier_id}/delais", status_code=201)
def calculer_delai(donnees: schemas.DelaiEntree, place: PlaceVerrouillee, db: Db) -> dict:
    place.reserver("avocat", "association")
    regle = REGLES[donnees.regle]
    resultat = regle.calculer(donnees.depart)
    return _ajouter_echeance(place, db, libelle=regle.libelle, date=resultat.date_limite,
                             etapes=resultat.etapes_json())


@routeur.post("/dossiers/{dossier_id}/echeances", status_code=201)
def ajouter_echeance(donnees: schemas.EcheanceEntree, place: PlaceVerrouillee, db: Db) -> dict:
    place.reserver("avocat", "association")
    return _ajouter_echeance(place, db, etapes=[], **donnees.model_dump())


@routeur.patch("/dossiers/{dossier_id}/echeances/{echeance_id}")
def terminer_echeance(echeance_id: str, donnees: schemas.EcheanceModif, place: PlaceVerrouillee,
                      db: Db) -> dict:
    place.reserver("avocat", "association")
    echeance = element(place.dossier.echeances, echeance_id, "Échéance")
    echeance.faite = donnees.faite
    inscrire(db, "echeance_modifiee", dossier=place.dossier.id, objet=echeance.id, acteur=place.moi.id)
    db.commit()
    signaler(u.id for u in place.equipe)
    return vue_dossier(place)


# --- Registre et export ------------------------------------------------------

@routeur.get("/dossiers/{dossier_id}/registre")
def historique(place: PlaceLue, db: Db) -> dict:
    entrees = db.scalars(select(Entree).where(Entree.dossier == place.dossier.id)
                         .order_by(Entree.numero.desc()).limit(500)).all()
    noms = dict(db.execute(select(Utilisateur.id, Utilisateur.nom).where(
        Utilisateur.id.in_({e.acteur for e in entrees}))).all())
    return {"entrees": [{**vue_entree(e, noms), "valide": entree_valide(e)} for e in entrees]}


def nom_sur(nom: str) -> str:
    return re.sub(r"[^\w. -]", "_", nom).strip(". ")[:100] or "fichier"


@routeur.get("/dossiers/{dossier_id}/synthese")
def synthese(place: PlaceLue) -> Response:
    """Récit daté, pièces numérotées et échéances : à remettre à un avocat ou à un service de police."""
    return Response(pdf.synthese(place.dossier), media_type="application/pdf", headers={
        "Content-Disposition": 'attachment; filename="synthese_du_dossier.pdf"'})


@routeur.get("/dossiers/{dossier_id}/export")
def exporter(place: PlaceVerrouillee, db: Db) -> Response:
    """Archive vérifiable sans le site : fichiers d'origine, registre et programme de contrôle."""
    place.reserver("declarant", "avocat", "commissaire")
    dossier = place.dossier
    pieces = [(f"preuves/{i:03}_{nom_sur(p.nom)}", p) for i, p in enumerate(dossier.preuves, 1)]
    pieces += [(f"constats/{i:03}_constat.pdf", c)
               for i, c in enumerate((c for c in dossier.constats if c.scelle), 1)]
    sortie = tempfile.TemporaryFile()
    with zipfile.ZipFile(sortie, "w", zipfile.ZIP_DEFLATED) as archive:
        for chemin, piece in pieces:
            with ouvrir(db, piece.contenu_id) as source, archive.open(chemin, "w", force_zip64=True) as cible:
                shutil.copyfileobj(source, cible, BLOC)
        # Après les fichiers, car le registre reste verrouillé jusqu'au commit.
        inscrire(db, "dossier_exporte", dossier=dossier.id, acteur=place.moi.id)
        entrees = db.scalars(
            select(Entree).where(Entree.dossier == dossier.id).order_by(Entree.numero)).all()
        ancres = db.scalars(select(Ancre).where(Ancre.numero.in_([e.numero for e in entrees]))).all()
        manifeste = {
            "dossier": str(dossier.id), "exporte_le": maintenant().isoformat(),
            "cle_publique": cle_publique(),
            "fichiers": [{"chemin": chemin, "sha256": x.scelle.sha256, "entree": x.scelle.entree,
                          "code": x.scelle.code} for chemin, x in pieces],
            "registre": [en_document(e) for e in entrees],
            "horodatages": [{**vue_ancre(a), "date": a.date.isoformat()} for a in ancres],
        }
        for ancre in ancres:
            archive.writestr(f"horodatages/entree_{ancre.numero}.tsr", ancre.jeton)
            archive.writestr(f"horodatages/entree_{ancre.numero}.bin", bytes.fromhex(ancre.empreinte))
        archive.writestr("manifeste.json", json.dumps(manifeste, ensure_ascii=False, indent=2))
        archive.writestr("synthese.pdf", pdf.synthese(dossier))
        archive.write(VERIFICATEUR, "verifier.py")
    db.commit()
    return en_reponse(sortie, "application/zip", {
        "Content-Disposition": 'attachment; filename="dossier_scelle.zip"'})
