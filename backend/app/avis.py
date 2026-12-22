"""Notifications dans l'application et e-mails.

Un e-mail ne cite jamais le dossier, les personnes ni le sujet : il peut être lu par quelqu'un
d'autre. Chacun choisit d'en recevoir ou non, et le réglage de départ est « non ».
"""

import logging
import smtplib
from collections.abc import Iterable
from datetime import timedelta
from email.message import EmailMessage
from uuid import UUID

import httpx
from sqlalchemy import delete, event, select
from sqlalchemy.orm import Session

from app.config import config
from app.horloge import aujourd_hui, maintenant
from app.reveil import reveil
from app.tables import (
    Compteur, Courriel, Dossier, Echeance, LienMotDePasse, Notification, Rappel, Tentative, Utilisateur)

TYPES = {
    "demande": "Un déclarant vous demande de l'aide",
    "proposition": "Une association vous propose un professionnel",
    "acceptee": "Un professionnel a accepté votre dossier",
    "refusee": "Un professionnel n'est pas disponible",
    "acces_ferme": "Un accès à un dossier a été fermé",
    "preuve": "Une nouvelle preuve est scellée",
    "message": "Vous avez un nouveau message",
    "constat": "Un constat est signé",
    "echeance": "Une échéance approche",
    "compte": "Une demande de compte professionnel attend votre accord",
}
PALIERS = (7, 3, 1, 0)
ESSAIS_MAX = 6
trace = logging.getLogger("uvicorn.error")


def ecrire_courriel(db: Session, destinataire: str, sujet: str, corps: str) -> None:
    if destinataire.endswith(".invalid"):  # personne fictive d'un espace d'essai
        return
    db.add(Courriel(destinataire=destinataire, sujet=sujet, corps=corps))
    event.listen(db, "after_commit", reveil.sonner, once=True)


def prevenir(db: Session, destinataires: Iterable[Utilisateur], type_: str,
             dossier: Dossier | None = None, sauf: Utilisateur | None = None) -> None:
    for personne in destinataires:
        if sauf is not None and personne.id == sauf.id:
            continue
        existante = db.scalar(select(Notification).where(
            Notification.utilisateur_id == personne.id, Notification.type == type_, ~Notification.lue,
            Notification.dossier_id.is_not_distinct_from(dossier.id if dossier else None)))
        if existante:  # pas de second avis, ni de second e-mail, tant que le premier n'est pas lu
            existante.date = maintenant()
            continue
        db.add(Notification(utilisateur_id=personne.id, type=type_,
                            dossier_id=dossier.id if dossier else None, lue=False))
        if personne.courriels_actifs and personne.email_confirme:
            ecrire_courriel(db, personne.email, "Nouvelle activité dans votre espace",
                            "Bonjour,\n\nUne nouveauté vous attend dans votre espace personnel.\n\n"
                            f"{config.adresse_site}\n\nVous pouvez arrêter ces e-mails dans « Mon compte ».")


def nettoyer(db: Session) -> None:
    """Efface ce qui n'a plus d'utilité. Ces durées sont annoncées dans la page Confidentialité."""
    jour = timedelta(days=1)
    db.execute(delete(Compteur).where(Compteur.cree_le < maintenant() - jour))
    db.execute(delete(Tentative).where(Tentative.date < maintenant() - jour))
    db.execute(delete(LienMotDePasse).where(LienMotDePasse.expire_le < maintenant()))
    db.execute(delete(Courriel).where(Courriel.prochain_essai < maintenant() - 30 * jour))
    db.execute(delete(Notification).where(
        Notification.lue, Notification.date < maintenant() - 180 * jour))
    # Une adresse jamais confirmée n'est pas bloquée pour son vrai propriétaire.
    db.execute(delete(Utilisateur).where(
        ~Utilisateur.email_confirme, Utilisateur.role == "declarant",
        Utilisateur.cree_le < maintenant() - 7 * jour,
        ~select(Dossier.id).where(Dossier.declarant_id == Utilisateur.id).exists()))
    db.commit()


def rappeler(db: Session) -> set[UUID]:
    """Prévient l'équipe 7, 3 et 1 jours avant une échéance, puis le jour même."""
    jour, prevenus = aujourd_hui(), set()
    prochaines = db.scalars(select(Echeance).where(
        ~Echeance.faite, Echeance.date.between(jour, jour + timedelta(days=PALIERS[0])))).all()
    for echeance in prochaines:
        palier = min(p for p in PALIERS if (echeance.date - jour).days <= p)
        if db.get(Rappel, (echeance.id, palier)):
            continue
        db.add(Rappel(echeance_id=echeance.id, palier=palier))
        dossier = db.get_one(Dossier, echeance.dossier_id)
        equipe = [dossier.declarant] + [a.utilisateur for a in dossier.acces if a.statut == "actif"]
        prevenir(db, equipe, "echeance", dossier)
        prevenus |= {u.id for u in equipe}
    db.commit()
    return prevenus


class EnvoiImpossible(RuntimeError):
    pass


CONSEILS = {
    401: "La clé Brevo est refusée. Copiez la clé API, qui commence par xkeysib-, pas la clé SMTP.",
    402: "Le compte Brevo n'a plus de crédit d'envoi.",
    403: "Brevo n'a pas encore autorisé ce compte à envoyer. Terminez sa validation.",
    429: "Brevo reçoit trop de demandes. Réessayez dans un moment.",
}


def _par_brevo(destinataire: str, sujet: str, corps: str) -> None:
    """Texte seul : sans HTML, aucun lien n'est remplacé par un lien de suivi."""
    try:
        reponse = httpx.post(config.brevo_adresse, timeout=15, headers={"api-key": config.brevo_cle}, json={
            "sender": {"name": config.expediteur_nom, "email": config.expediteur_email},
            "to": [{"email": destinataire}], "subject": sujet, "textContent": corps})
    except httpx.HTTPError as erreur:
        raise EnvoiImpossible("Brevo ne répond pas. Réessayez.") from erreur
    if reponse.is_error:
        detail = reponse.json().get("message", "") if "json" in reponse.headers.get("content-type", "") else ""
        if reponse.status_code == 401 and "IP" in detail:
            raise EnvoiImpossible("Brevo bloque l'adresse IP de ce serveur. Chez Brevo : Settings, Security, "
                                  f"Authorized IPs, puis autorisez-la. Réponse de Brevo : {detail[:200]}")
        conseil = CONSEILS.get(reponse.status_code, "Brevo refuse l'envoi.")
        raise EnvoiImpossible(f"{conseil} Réponse de Brevo : {detail[:200] or reponse.status_code}")


def _par_smtp(destinataire: str, sujet: str, corps: str) -> None:
    ouvrir = smtplib.SMTP_SSL if config.smtp_port == 465 else smtplib.SMTP
    try:
        with ouvrir(config.smtp_hote, config.smtp_port, timeout=15) as serveur:
            if config.smtp_port != 465 and serveur.ehlo() and serveur.has_extn("starttls"):
                serveur.starttls()
                serveur.ehlo()
            if config.smtp_utilisateur:
                serveur.login(config.smtp_utilisateur, config.smtp_mot_de_passe)
            message = EmailMessage()
            message["From"] = config.smtp_expediteur or config.smtp_utilisateur
            message["To"], message["Subject"] = destinataire, sujet
            message.set_content(corps)
            serveur.send_message(message)
    except (OSError, smtplib.SMTPException, ValueError) as erreur:
        raise EnvoiImpossible(f"Le serveur SMTP refuse l'envoi ({type(erreur).__name__}).") from erreur


def expedier(destinataire: str, sujet: str, corps: str) -> None:
    if config.brevo_cle and config.expediteur_email:
        _par_brevo(destinataire, sujet, corps)
    elif config.smtp_hote:
        _par_smtp(destinataire, sujet, corps)
    else:
        trace.info("E-mail pour %s : %s\n%s", destinataire, sujet, corps)


def envoyer_courriels(db: Session) -> None:
    if not config.courriels_actifs:
        return
    attente = db.scalars(
        select(Courriel).where(Courriel.envoye_le.is_(None), Courriel.essais < ESSAIS_MAX,
                               Courriel.prochain_essai <= maintenant())
        .order_by(Courriel.id).limit(20).with_for_update(skip_locked=True)).all()
    for courriel in attente:
        try:
            expedier(courriel.destinataire, courriel.sujet, courriel.corps or "")
            courriel.envoye_le, courriel.corps = maintenant(), None
        except EnvoiImpossible as erreur:
            trace.warning("E-mail reporté. %s", erreur)
            courriel.essais += 1
            courriel.prochain_essai = maintenant() + timedelta(minutes=2 ** courriel.essais)
    db.commit()
