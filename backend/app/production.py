"""Ce qui tourne seul en production : sauvegarde de chaque jour et alertes à l'éditeur."""

import logging
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import reglages, sauvegarde, stockage
from app.avis import ecrire_courriel
from app.config import config
from app.tables import Utilisateur, maintenant

trace = logging.getLogger("uvicorn.error")
GARDEES = 30  # une sauvegarde par jour, un mois d'historique
_alertes: dict[str, datetime] = {}  # sujet -> dernier envoi, pour ne pas inonder la boîte


def alerter(db: Session, sujet: str, texte: str, roles: tuple[str, ...] = ("editeur",)) -> bool:
    """Prévient par e-mail, au plus une fois par heure et par sujet. La route appelante valide."""
    if not config.courriels_actifs or maintenant() - _alertes.get(sujet, datetime.min.replace(
            tzinfo=maintenant().tzinfo)) < timedelta(hours=1):
        return False
    _alertes[sujet] = maintenant()
    for compte in db.scalars(select(Utilisateur).where(
            Utilisateur.role.in_(roles), Utilisateur.actif, Utilisateur.email_confirme)):
        ecrire_courriel(db, compte.email, f"Alerte : {sujet}", f"Bonjour,\n\n{texte}\n\nSite : {config.adresse_site}")
    return True


def a_sauvegarder() -> bool:
    if not stockage.actif():
        return False
    if not config.derniere_sauvegarde:
        return True
    return maintenant() - datetime.fromisoformat(config.derniere_sauvegarde) > timedelta(hours=23)


def sauvegarder_chaque_jour(db: Session) -> None:
    """Avec un espace S3, une sauvegarde chiffrée part chaque jour ; les 30 dernières sont gardées."""
    if not a_sauvegarder():
        return
    try:
        with tempfile.TemporaryDirectory() as dossier:
            chemin = Path(dossier) / "s.sauvegarde"
            sauvegarde.creer(db.get_bind(), chemin)
            stockage.deposer_sauvegarde(f"scelle_{maintenant():%Y-%m-%d_%H%M}.sauvegarde", chemin)
        for ancienne in stockage.sauvegardes()[:-GARDEES]:
            stockage.effacer_sauvegarde(ancienne)
        reglages.enregistrer(db, {"derniere_sauvegarde": maintenant().isoformat()})
    except Exception as erreur:  # noqa: BLE001 - on prévient, puis on réessaie au prochain tour
        trace.exception("Sauvegarde automatique en échec")
        db.rollback()
        alerter(db, "sauvegarde automatique en échec",
                f"La sauvegarde de ce jour n'a pas pu être déposée dans l'espace S3 ({type(erreur).__name__}). "
                "Vérifiez la section Stockage dans Réglages, puis téléchargez une sauvegarde à la main.",
                ("admin", "editeur"))
        db.commit()


# --- Prêt pour la production ? ------------------------------------------------------

HEBERGEURS = (".onrender.com", ".herokuapp.com", ".fly.dev", ".railway.app", ".vercel.app", ".netlify.app")
GRATUITES = ("gmail.", "yahoo.", "hotmail.", "outlook.", "live.", "icloud.", "aol.", "gmx.", "laposte.net")
LIMITE_BASE = 500 * 1024 * 1024  # la moitié du stockage gratuit de Neon (1 Go)


def _ok(titre: str, ok: bool, conseil: str) -> dict:
    return {"titre": titre, "ok": ok, "conseil": "" if ok else conseil}


def controles(db: Session) -> list[dict]:
    """Ce que l'application peut vérifier seule. Le reste (contrats, audit) est dans le guide."""
    adresse = config.adresse_site
    domaine_expediteur = config.expediteur_email.rpartition("@")[2].lower()
    taille = db.scalar(select(func.pg_database_size(func.current_database())))
    admins = db.scalar(select(func.count()).select_from(Utilisateur).where(
        Utilisateur.role == "admin", Utilisateur.actif, Utilisateur.email_confirme))
    sauvegarde_recente = bool(config.derniere_sauvegarde) and maintenant() - datetime.fromisoformat(
        config.derniere_sauvegarde) < timedelta(days=7)
    return [
        _ok("Adresse du site en https", adresse.startswith("https://"),
            "Réglages > Site et sécurité : choisissez l'adresse publique du site."),
        _ok("Nom de domaine à vous", adresse.startswith("https://") and not adresse.endswith(HEBERGEURS),
            "Achetez un domaine, puis reliez-le dans Render > Settings > Custom Domains. "
            "Une adresse fournie par l'hébergeur inspire moins confiance."),
        _ok("E-mails réglés", config.courriels_actifs, "Réglages > E-mails : clé API Brevo et expéditeur."),
        _ok("Expéditeur sur votre domaine", bool(domaine_expediteur) and not domaine_expediteur.startswith(GRATUITES),
            "Une adresse @gmail.com part souvent dans les indésirables. Authentifiez votre domaine chez Brevo "
            "(Senders, Domains), puis utilisez une adresse de ce domaine."),
        _ok("Date certifiée par un tiers", bool(config.tsa_url),
            "Réglages > Date certifiée par un tiers. Sans elle, le propriétaire du serveur pourrait tout réécrire."),
        _ok("Double authentification obligatoire", config.double_facteur_obligatoire,
            "Réglages > Site et sécurité : imposez-la aux professionnels et aux administrateurs."),
        _ok("Mentions légales remplies", all((config.editeur, config.editeur_adresse, config.editeur_contact,
                                              config.directeur_publication, config.hebergeur)),
            "Réglages > Mentions légales."),
        _ok("Fichiers hors de la base", stockage.actif() or taille < LIMITE_BASE,
            f"La base pèse {taille // (1024 * 1024)} Mo. Réglez un espace S3 dans Réglages > Stockage, "
            "ou passez Neon au plan Launch."),
        _ok("Sauvegarde automatique chaque jour", stockage.actif(),
            "Elle demande un espace S3 (Réglages > Stockage). En attendant, téléchargez une sauvegarde chaque semaine."),
        _ok("Sauvegarde de moins de 7 jours", sauvegarde_recente,
            "Administration > Sauvegarder maintenant, ou réglez la sauvegarde automatique."),
        _ok("Au moins deux administrateurs", admins >= 2,
            "Console éditeur > Inviter un administrateur : un seul administrateur absent bloquerait le client."),
    ]
