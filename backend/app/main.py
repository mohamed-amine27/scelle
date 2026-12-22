import asyncio
import html
import logging
import re
import secrets
from contextlib import asynccontextmanager
from pathlib import Path

from botocore.exceptions import BotoCoreError, ClientError
from cryptography.exceptions import InvalidTag
from fastapi import APIRouter, FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select
from sqlalchemy.exc import ArgumentError, OperationalError

from app import reglages, temps_reel
from app.base import creer_moteur, creer_sessions, migrer
from app.config import config
from app.production import alerter
from app.routes import (
    administrateurs, avis, comptes, constats, dossiers, essai, installation, messages, preuves, public,
    reglages as reglages_admin)
from app.tables import Utilisateur
from app.taches import boucle

INTERFACE = Path(__file__).resolve().parents[2] / "frontend" / "dist"
POLITIQUE = ("default-src 'self'; img-src 'self' data: blob:; media-src blob:; frame-src blob:; "
             "style-src 'self' 'unsafe-inline'; font-src 'self' data:; connect-src 'self' ws: wss:; frame-ancestors 'none'")
PANNE = """<!doctype html><html lang="fr"><meta charset="utf-8"><meta http-equiv="refresh" content="15">
<meta name="viewport" content="width=device-width"><title>Scellé : installation</title>
<body style="font:1.1rem/1.6 system-ui;max-width:38rem;margin:12vh auto;padding:0 1.2rem;color:#10231d">
<h1>Presque prêt</h1><p>{motif}</p><p>Cette page se recharge seule toutes les 15 secondes.</p>"""
trace = logging.getLogger("uvicorn.error")


@asynccontextmanager
async def cycle_de_vie(app: FastAPI):
    app.state.panne = await asyncio.to_thread(preparer, app)
    if app.state.panne:
        # Le site s'ouvre quand même, pour expliquer ce qui manque dans le navigateur.
        attente = asyncio.create_task(attendre_la_base(app))
        yield
        attente.cancel()
        return
    async with services(app):
        yield


def preparer(app: FastAPI) -> str:
    """Ouvre la base et charge les réglages. Retourne l'explication d'un échec, sinon rien."""
    try:
        config.verifier()
        moteur = creer_moteur(config.database_url)
        migrer(moteur)
    except RuntimeError as erreur:
        return str(erreur)
    except (ArgumentError, ValueError):
        return "DATABASE_URL est incomplète. Copiez l'adresse entière, à partir de postgresql://"
    except OperationalError as erreur:
        trace.error("Base injoignable : %s", erreur.orig)
        return "La base de données ne répond pas. Vérifiez DATABASE_URL et l'état de la base."
    app.state.sessions = creer_sessions(moteur)
    try:
        with app.state.sessions() as db:
            # Une valeur chiffrée relue prouve que CLE_CHIFFREMENT est celle qui a rempli cette base.
            db.scalar(select(Utilisateur).where(Utilisateur.totp_secret.is_not(None)).limit(1))
            reglages.charger(db)
    except InvalidTag:
        moteur.dispose()
        return ("Cette base a été remplie avec une autre CLE_CHIFFREMENT. Remettez la clé d'origine "
                "(ancien fichier .env, ou onglet Environment de Render). Ne créez pas de nouvelle clé.")
    temps_reel.diffuseur.moteur = moteur
    return ""


async def attendre_la_base(app: FastAPI) -> None:
    """Une base peut être en retard au démarrage : nouvel essai toutes les 15 secondes."""
    while app.state.panne:
        await asyncio.sleep(15)
        app.state.panne = await asyncio.to_thread(preparer, app)
    async with services(app):
        await asyncio.Event().wait()


@asynccontextmanager
async def services(app: FastAPI):
    moteur = temps_reel.diffuseur.moteur
    ecouteur = None
    if config.plusieurs_serveurs:
        ecouteur = temps_reel.Ecouteur(asyncio.get_running_loop())
        ecouteur.start()
    taches = asyncio.create_task(boucle(app.state.sessions)) if config.taches_de_fond else None
    try:
        yield
    finally:
        if taches:
            taches.cancel()
        if ecouteur:
            ecouteur.fini.set()
            await asyncio.to_thread(ecouteur.join, 5)
        temps_reel.diffuseur.moteur = None
        moteur.dispose()


app = FastAPI(
    title="Scellé", version="4.3.0", lifespan=cycle_de_vie,
    description="Preuves numériques scellées, partagées avec les bons professionnels.")


def page_de_panne(request: Request) -> Response:
    # La sonde de l'hébergeur doit réussir, sinon il n'afficherait pas cette page.
    if request.url.path == "/api/sante":
        return JSONResponse({"statut": "en attente"})
    if request.url.path.startswith("/api/"):
        return JSONResponse({"detail": app.state.panne}, 503)
    return HTMLResponse(PANNE.format(motif=html.escape(app.state.panne)), 503)


ORIGINE = re.compile(r"^https?://[^\s/]+$")


@app.middleware("http")
async def entetes_de_securite(request: Request, suivant):
    # Adresse pas encore réglée : celle que le navigateur annonce sert aux liens des e-mails. Les sondes de
    # l'hébergeur, qui arrivent par une adresse interne, n'envoient pas d'en-tête Origin.
    if not config.adresse_site and ORIGINE.match(origine := request.headers.get("origin", "")):
        config.adresse_site = origine
    if app.state.panne:
        return page_de_panne(request)
    annoncee = request.headers.get("content-length", "0")
    # Une sauvegarde contient tous les fichiers : elle peut dépasser la limite d'une preuve.
    limite = 2049 if "sauvegarde" in request.url.path or "restaurer" in request.url.path else config.taille_max_mo + 1
    if annoncee.isdigit() and int(annoncee) > limite * 1024 * 1024:
        return JSONResponse({"detail": f"Le fichier dépasse {limite - 1} Mo."}, 413)
    reponse = await suivant(request)
    reponse.headers["Permissions-Policy"] = "camera=(self), microphone=(self), geolocation=(self)"
    reponse.headers["Referrer-Policy"] = "no-referrer"
    reponse.headers["X-Content-Type-Options"] = "nosniff"
    if request.url.path.startswith("/api/"):
        reponse.headers["Cache-Control"] = "no-store"
    return reponse


@app.exception_handler(OperationalError)
async def base_indisponible(_: Request, erreur: OperationalError) -> JSONResponse:
    trace.error("Erreur PostgreSQL : %s", erreur)
    return JSONResponse({"detail": "La base de données ne répond pas. Réessayez."}, 503)


@app.exception_handler(BotoCoreError)
@app.exception_handler(ClientError)
async def stockage_indisponible(_: Request, erreur: Exception) -> JSONResponse:
    trace.error("Erreur du stockage S3 : %s", type(erreur).__name__)
    return JSONResponse({"detail": "Le stockage des fichiers ne répond pas. Réessayez."}, 503)


@app.exception_handler(Exception)
async def erreur_inattendue(request: Request, erreur: Exception) -> JSONResponse:
    """Une panne ne passe pas inaperçue : l'éditeur reçoit un e-mail, au plus un par heure.

    Rien du contenu de la demande n'est envoyé : seulement l'adresse appelée et le type d'erreur."""
    reference = secrets.token_hex(4)
    trace.error("Erreur %s sur %s %s", reference, request.method, request.url.path, exc_info=erreur)

    def prevenir() -> None:
        with app.state.sessions() as db:
            if alerter(db, "erreur sur le serveur", f"Erreur {type(erreur).__name__} sur {request.method} "
                       f"{request.url.path}, référence {reference}. Le détail est dans les journaux de Render."):
                db.commit()

    try:
        await run_in_threadpool(prevenir)
    except Exception:  # noqa: BLE001 - l'alerte ne doit pas masquer la réponse
        trace.exception("Alerte impossible")
    return JSONResponse({"detail": f"Erreur inattendue. Réessayez ; si elle revient, donnez la référence {reference}."}, 500)


api = APIRouter(prefix="/api")
for module in (public, installation, administrateurs, essai, reglages_admin, comptes, avis, dossiers, messages, preuves, constats, temps_reel):
    api.include_router(module.routeur)
app.include_router(api)

# En production, FastAPI sert aussi l'interface compilée (npm run build).
if INTERFACE.is_dir():
    app.mount("/assets", StaticFiles(directory=INTERFACE / "assets"), name="assets")
    FICHIERS = {f.name for f in INTERFACE.iterdir() if f.is_file()} - {"index.html"}

    @app.get("/{chemin:path}", include_in_schema=False)
    async def interface(chemin: str) -> FileResponse:
        if chemin.startswith("api/"):
            raise HTTPException(404, "Route inconnue.")
        if chemin in FICHIERS:  # sw.js, manifeste et icône
            return FileResponse(INTERFACE / chemin, headers={"Cache-Control": "no-cache"})
        return FileResponse(INTERFACE / "index.html", headers={
            "Content-Security-Policy": POLITIQUE, "Cache-Control": "no-cache"})
