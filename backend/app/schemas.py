from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, Field, StringConstraints, field_validator

from app.delais import REGLES


def _texte(maximum: int, minimum: int = 1):
    return Annotated[str, StringConstraints(
        strip_whitespace=True, min_length=minimum, max_length=maximum)]


Email = Annotated[str, StringConstraints(
    strip_whitespace=True, to_lower=True, max_length=255, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")]
Empreinte = Annotated[str, StringConstraints(to_lower=True, pattern=r"^[0-9a-fA-F]{64}$")]
Position = Annotated[str, StringConstraints(
    pattern=r"^(-?\d{1,2}\.\d{1,6}, -?\d{1,3}\.\d{1,6})?$")]
Nature = Literal["harcelement", "violences", "logement", "travail", "voisinage", "arnaque", "autre"]


class MotDePasse(BaseModel):
    mot_de_passe: str = Field(min_length=10)

    @field_validator("mot_de_passe")
    @classmethod
    def limite_bcrypt(cls, valeur: str) -> str:
        if len(valeur.encode()) > 72:
            raise ValueError("72 octets maximum")
        return valeur


class Inscription(MotDePasse):
    nom: _texte(120)
    email: Email


class NouveauMotDePasse(MotDePasse):
    jeton: str = Field(max_length=100)


class ChangementMotDePasse(MotDePasse):
    actuel: str


class Confirmation(BaseModel):
    mot_de_passe: str


class CodeTotp(BaseModel):
    code: _texte(20)


class Oubli(BaseModel):
    email: Email


class ChangementEmail(BaseModel):
    email: Email
    mot_de_passe: str


class Jeton(BaseModel):
    jeton: str = Field(max_length=100)


class InfosCapture(BaseModel):
    """Description chiffrée avec le fichier, sur l'appareil."""

    nom: str = Field(max_length=300)
    type: str = Field(max_length=100)
    sha256: Empreinte
    capturee_le: AwareDatetime
    description: str = Field("", max_length=2000)
    position: Position = ""
    directe: bool = False


class Reglages(BaseModel):
    courriels_actifs: bool


class Lecture(BaseModel):
    dossier_id: UUID | None = None


class Invite(BaseModel):
    """Compte ouvert par quelqu'un d'autre : la personne choisit son mot de passe depuis l'e-mail."""

    nom: _texte(120)
    email: Email


class Professionnel(Invite):
    role: Literal["association", "avocat", "commissaire"]
    organisation: _texte(160)
    ville: _texte(120)


class NouvelAdmin(Invite):
    mot_de_passe: str = Field(max_length=200)  # celui de l'administrateur qui invite


class ConfirmationAdresse(Jeton):
    mot_de_passe: str = Field(max_length=200)


class Renvoi(BaseModel):
    email: Email
    mot_de_passe: str = Field(max_length=200)


class ActivationEntree(BaseModel):
    actif: bool


class DossierEntree(BaseModel):
    titre: _texte(160)
    nature: Nature
    description: _texte(5000, 0) = ""


class FaitEntree(BaseModel):
    date: date
    texte: _texte(3000)


class PreuveModif(BaseModel):
    description: _texte(2000, 0)
    fait_id: UUID | None = None


class AccesEntree(BaseModel):
    utilisateur_id: UUID


class AccesDecision(BaseModel):
    decision: Literal["accepter", "refuser", "revoquer"]


class MessageEntree(BaseModel):
    canal: UUID | None = None
    texte: _texte(4000)


class DelaiEntree(BaseModel):
    regle: str
    depart: date = Field(ge=date(1950, 1, 1), le=date(2100, 1, 1))

    @field_validator("regle")
    @classmethod
    def connue(cls, valeur: str) -> str:
        if valeur not in REGLES:
            raise ValueError("règle inconnue")
        return valeur


class EcheanceEntree(BaseModel):
    libelle: _texte(200)
    date: date


class EcheanceModif(BaseModel):
    faite: bool


class ConstatEntree(BaseModel):
    titre: _texte(200)
    observations: _texte(20000)
    preuves: list[UUID] = Field(min_length=1, max_length=60)


class PointDeControle(BaseModel):
    numero: int = Field(ge=1)
    empreinte: Empreinte


# --- Installation et réglages ----------------------------------------------------

AdresseWeb = Annotated[str, StringConstraints(
    strip_whitespace=True, max_length=300, pattern=r"^(https?://[^\s/]+[^\s]*)?$")]
Court = _texte(300, 0)
Origine = Annotated[str, StringConstraints(max_length=200, pattern=r"^https?://[^\s/]+$")]


class Installation(Invite):
    code: str = Field(max_length=200)
    adresse_site: Origine
    brevo_cle: str = Field("", max_length=200)
    expediteur_email: Email | Literal[""] = ""
    expediteur_nom: str = Field("Votre espace", min_length=1, max_length=120)


class Recuperation(MotDePasse):
    code: str = Field(max_length=200)
    email: Email


class ReglagesSite(BaseModel):
    """Tous facultatifs : seuls les champs présents sont modifiés."""

    adresse_site: Origine = ""
    brevo_cle: Court = ""
    expediteur_email: Email | Literal[""] = ""
    expediteur_nom: _texte(70) = ""
    tsa_url: AdresseWeb = ""
    tsa_certificats: _texte(60_000, 0) = ""
    signature_certificats: _texte(200_000, 0) = ""
    s3_seau: Court = ""
    s3_adresse: AdresseWeb = ""
    s3_region: Court = ""
    s3_identifiant: Court = ""
    s3_secret: Court = ""
    editeur: Court = ""
    editeur_adresse: Court = ""
    editeur_contact: Court = ""
    directeur_publication: Court = ""
    hebergeur: Court = ""
    proxys_de_confiance: int = Field(0, ge=0, le=5)
    double_facteur_obligatoire: bool = True
    essai_actif: bool = True
