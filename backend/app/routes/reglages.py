import shutil
import tempfile
from pathlib import Path
from uuid import uuid4

import httpx
from botocore.exceptions import BotoCoreError, ClientError
from fastapi import APIRouter, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import func, select, update
from starlette.background import BackgroundTask

from app import avis, horodatage, reglages, sauvegarde, schemas, stockage
from app.base import Db
from app.config import config
from app.horloge import maintenant
from app.limites import adresse, relais
from app.reveil import reveil
from app.routes.comptes import confirmer
from app.securite import Admin
from app.service import exiger
from app.tables import Contenu, Courriel

routeur = APIRouter(prefix="/admin", tags=["Réglages"])


def _externes(db: Db) -> int:
    return db.scalar(select(func.count()).select_from(Contenu).where(Contenu.externe))


@routeur.get("/reglages")
def lire(request: Request, _: Admin, db: Db) -> dict:
    return {**reglages.vue(), "adresse_vue": adresse(request), "relais": relais(request),
            "fichiers_s3": _externes(db),
            "fichiers_base": db.scalar(select(func.count()).select_from(Contenu).where(~Contenu.externe))}


@routeur.put("/reglages")
def modifier(donnees: schemas.ReglagesSite, request: Request, _: Admin, db: Db) -> dict:
    """Seuls les champs envoyés changent. Un secret laissé vide à l'écran n'est pas envoyé."""
    valeurs = donnees.model_dump(exclude_unset=True)
    deplace = any(valeurs.get(c, getattr(config, c)) != getattr(config, c) for c in ("s3_seau", "s3_adresse"))
    exiger(not deplace or _externes(db) == 0,
           "Des fichiers se trouvent dans ce stockage S3 : le changer les rendrait illisibles.")
    for champ in ("tsa_certificats", "signature_certificats"):
        if valeurs.get(champ):
            try:
                horodatage.lire_certificats(valeurs[champ])
            except ValueError as erreur:
                raise HTTPException(422, "Ce certificat n'est pas au format PEM.") from erreur
    reglages.enregistrer(db, valeurs)
    return lire(request, _, db)


@routeur.post("/reglages/tester/{service}")
def tester(service: str, moi: Admin, db: Db) -> dict:
    """Utilise vraiment le service, et traduit son refus en conseil."""
    try:
        if service == "courriels":
            exiger(config.courriels_actifs, "Enregistrez d'abord la clé et l'adresse d'expéditeur.")
            avis.expedier(moi.email, "Essai des e-mails", "Bonjour,\n\nLes e-mails de votre site fonctionnent.")
            # L'envoi remarche : les e-mails restés bloqués repartent tout de suite.
            db.execute(update(Courriel).where(Courriel.envoye_le.is_(None)).values(essais=0, prochain_essai=maintenant()))
            db.commit()
            reveil.sonner()
            return {"message": f"E-mail envoyé à {moi.email}. Vérifiez aussi les indésirables."}
        if service == "horodatage":
            exiger(config.tsa_url, "Enregistrez d'abord l'adresse de l'autorité.")
            _, reponse = horodatage.demander(uuid4().bytes)
            return {"message": f"Date certifiée par « {horodatage.autorite(reponse)} »."}
        if service == "stockage":
            exiger(stockage.actif(), "Enregistrez d'abord le nom du seau.")
            cle, donnees = uuid4(), uuid4().bytes
            stockage.ecrire(cle, 0, donnees)
            relu = stockage.lire(cle, 0)
            stockage.effacer(cle)
            exiger(relu == donnees, "Le fichier relu est différent.", 502)
            return {"message": "Un fichier a été écrit, relu puis effacé."}
    except avis.EnvoiImpossible as erreur:
        raise HTTPException(502, str(erreur)) from erreur
    except horodatage.HorodatageImpossible as erreur:
        raise HTTPException(502, f"{erreur}. Choisissez une autre autorité, ou ajoutez son certificat.") from erreur
    except (ClientError, BotoCoreError, ValueError, httpx.HTTPError) as erreur:
        raise HTTPException(502, f"Le stockage refuse : {erreur}") from erreur
    raise HTTPException(404, "Service inconnu.")


# --- Sauvegarde ----------------------------------------------------------------

@routeur.post("/sauvegarde")
def sauvegarder(donnees: schemas.Confirmation, moi: Admin, db: Db) -> FileResponse:
    """Fichier chiffré, à garder hors du serveur. Le mot de passe est redemandé."""
    confirmer(db, moi, donnees.mot_de_passe)
    db.commit()
    dossier = Path(tempfile.mkdtemp())
    try:
        chemin = dossier / f"scelle_{maintenant():%Y-%m-%d_%H%M}.sauvegarde"
        sauvegarde.creer(db.get_bind(), chemin)
        reglages.enregistrer(db, {"derniere_sauvegarde": maintenant().isoformat()})
    except BaseException:
        shutil.rmtree(dossier, ignore_errors=True)
        raise
    return FileResponse(chemin, filename=chemin.name, media_type="application/octet-stream",
                        background=BackgroundTask(shutil.rmtree, dossier, ignore_errors=True))


@routeur.post("/sauvegarde/controle")
def controler_sauvegarde(fichier: UploadFile, _: Admin) -> dict:
    """Déchiffre tout et relit le registre de la sauvegarde, sans toucher à la base."""
    with tempfile.TemporaryDirectory() as dossier:
        chemin = Path(dossier) / "recue"
        with chemin.open("wb") as cible:
            shutil.copyfileobj(fichier.file, cible)
        try:
            return sauvegarde.inspecter(chemin)
        except sauvegarde.SauvegardeInvalide as erreur:
            raise HTTPException(422, str(erreur)) from erreur
