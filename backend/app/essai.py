"""Espace d'essai : quatre personnes fictives et un dossier, isolés des vrais comptes.

Un visiteur l'ouvre sans s'inscrire et peut passer d'un rôle à l'autre. Tout est effacé après
24 heures. Le registre garde seulement les empreintes, comme pour tout dossier supprimé.
"""

import io
import secrets
from datetime import timedelta
from uuid import UUID, uuid4

from PIL import Image, ImageDraw
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.avis import prevenir
from app.contenus import ranger
from app.delais import REGLES
from app.horloge import aujourd_hui, maintenant
from app.registre import inscrire
from app.securite import hacher
from app.service import Place, effacer_dossier, sceller
from app.tables import Acces, Dossier, Echeance, Fait, Message, Preuve, Utilisateur

DUREE = timedelta(hours=24)
ESPACES_MAX = 40
PREUVES_MAX = 30
PERSONNES = [
    ("declarant", "Sarah Morel", "sarah", "", "Lyon"),
    ("association", "Inès Caron", "association", "Association Écoute et Droits (fictive)", "Lyon"),
    ("avocat", "Hugo Lemaire", "avocat", "Cabinet Lemaire (fictif)", "Lyon"),
    ("commissaire", "Nadia Ferrand", "commissaire", "Étude Ferrand (fictive)", "Lyon"),
]


def mur_humide(etape: int) -> bytes:
    """Dessin d'un mur taché, marqué comme fictif."""
    image = Image.new("RGB", (900, 600), "#dfe3dc")
    dessin = ImageDraw.Draw(image)
    dessin.rectangle((0, 470, 900, 600), fill="#9a8468")
    dessin.rectangle((610, 90, 820, 330), fill="#b9d3df", outline="#6f7d78", width=8)
    for i in range(5 + 4 * etape):
        x, y, r = 90 + (i * 83) % 430, 90 + (i * 59) % 300, 26 + (i * 17) % 38 + 8 * etape
        dessin.ellipse((x - r, y - r, x + r, y + r), fill=("#8f9a86", "#75816d", "#5d6a57")[i % 3])
    dessin.text((20, 570), "IMAGE FICTIVE - DEMONSTRATION", fill="#10231d")
    sortie = io.BytesIO()
    image.save(sortie, "PNG")
    return sortie.getvalue()


def ecrire_histoire(db: Session, comptes: dict[str, Utilisateur]) -> Dossier:
    """Le dossier de Sarah : deux faits, deux preuves scellées, une équipe et des échéances."""
    sarah, association, avocat = (comptes[r] for r in ("declarant", "association", "avocat"))
    dossier = Dossier(
        declarant=sarah, titre="Humidité dans mon logement", nature="logement",
        description="Le propriétaire ne répond plus depuis trois mois.",
        faits=[], preuves=[], echeances=[], constats=[],
        acces=[Acces(utilisateur=association, statut="actif"),
               Acces(utilisateur=avocat, statut="invite")])
    db.add(dossier)
    db.flush()
    inscrire(db, "dossier_cree", dossier=dossier.id, acteur=sarah.id)
    inscrire(db, "acces_ouvert", dossier=dossier.id, objet=association.id, acteur=association.id)
    place, jour = Place(dossier, sarah), aujourd_hui()
    for etape, (delai, texte) in enumerate((
            (40, "Premières taches sur le mur du salon. J'ai prévenu le propriétaire."),
            (12, "Les taches ont doublé de taille. Aucune réponse du propriétaire."))):
        fait = Fait(id=uuid4(), auteur_id=sarah.id, date=jour - timedelta(days=delai), texte=texte)
        dossier.faits.append(fait)
        donnees = mur_humide(etape)
        contenu, sha256, taille = ranger(db, io.BytesIO(donnees), len(donnees))
        preuve = Preuve(
            id=uuid4(), auteur=sarah, fait_id=fait.id, cle_envoi=uuid4(),
            nom=f"mur_salon_{etape + 1}.png", description="Mur du salon, côté fenêtre",
            type_mime="image/png", capturee_le=maintenant(), contenu_id=contenu)
        preuve.scelle = sceller(db, "preuve", sha256, taille, place, preuve.id)
        dossier.preuves.append(preuve)
        db.flush()
    limite = REGLES["plainte_delit"].calculer(jour - timedelta(days=40))
    dossier.echeances += [
        Echeance(auteur_id=association.id, libelle="Répondre au courrier du propriétaire",
                 date=jour + timedelta(days=3), etapes=[], faite=False),
        Echeance(auteur_id=association.id, libelle=REGLES["plainte_delit"].libelle,
                 date=limite.date_limite, etapes=limite.etapes_json(), faite=False)]
    prevenir(db, [avocat], "demande", dossier)
    db.add(Message(dossier_id=dossier.id, canal=None, auteur=association,
                   texte="Bonjour Sarah, votre dossier est clair. Un avocat peut vous aider."))
    db.flush()
    return dossier


def ouvrir_espace(db: Session) -> dict[str, Utilisateur]:
    """Comptes sans mot de passe utilisable ni vraie adresse. La route valide la transaction."""
    espace, expire = uuid4(), maintenant() + DUREE
    hache = hacher(secrets.token_urlsafe(32))
    comptes = {
        role: Utilisateur(role=role, nom=nom, email=f"{base}.{espace.hex}@essai.invalid",
                          organisation=organisation, ville=ville, mot_de_passe=hache,
                          essai_id=espace, essai_expire=expire)
        for role, nom, base, organisation, ville in PERSONNES}
    db.add_all(comptes.values())
    ecrire_histoire(db, comptes)
    return comptes


def fermer_espace(db: Session, espace: UUID) -> None:
    membres = select(Utilisateur.id).where(Utilisateur.essai_id == espace)
    for dossier in db.scalars(select(Dossier).where(Dossier.declarant_id.in_(membres))
                              .with_for_update(of=Dossier)).all():
        effacer_dossier(db, dossier, dossier.declarant_id)
    db.execute(delete(Utilisateur).where(Utilisateur.essai_id == espace))


def fermer_espaces_expires(db: Session) -> None:
    for espace in db.scalars(select(Utilisateur.essai_id).where(
            Utilisateur.essai_expire < maintenant()).distinct()).all():
        fermer_espace(db, espace)
        db.commit()
