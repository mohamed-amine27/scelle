"""Tables PostgreSQL.

utilisateurs 1─n dossiers 1─n acces (association, avocat, commissaire)
                          1─n faits, preuves, messages, echeances, constats
preuves, constats 1─1 scelles : empreinte et code de vérification
registre : chaîne signée, sans lien vers les autres tables, que rien ne peut effacer
Les textes sensibles et les fichiers sont chiffrés (TexteChiffre, contenus).
"""

from datetime import date, datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger, CheckConstraint, DateTime, ForeignKey, Index, LargeBinary, MetaData, Text,
    UniqueConstraint)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from app.coffre import TexteChiffre
from app.horloge import maintenant


class Table(DeclarativeBase):
    metadata = MetaData(naming_convention={
        "ix": "ix_%(table_name)s_%(column_0_N_name)s",
        "uq": "uq_%(table_name)s_%(column_0_N_name)s",
        "ck": "ck_%(table_name)s_%(constraint_name)s",
        "fk": "fk_%(table_name)s_%(column_0_name)s",
        "pk": "pk_%(table_name)s",
    })
    type_annotation_map = {str: Text, datetime: DateTime(timezone=True), dict: JSONB, list: JSONB}


def _vers(cible: str, suppression: str = "CASCADE", **options) -> Mapped:
    options.setdefault("index", not options.get("primary_key"))
    return mapped_column(ForeignKey(cible, ondelete=suppression), **options)


def _enfants(ordre: str, **options) -> Mapped:
    return relationship(order_by=ordre, lazy="selectin", cascade="all, delete-orphan",
                        passive_deletes=True, **options)


def _liste(nom: str, *valeurs: str) -> CheckConstraint:
    return CheckConstraint(f"{nom} IN ({', '.join(repr(v) for v in valeurs)})", name=nom)


class Utilisateur(Table):
    __tablename__ = "utilisateurs"
    __table_args__ = (_liste("role", "declarant", "association", "avocat", "commissaire", "admin", "editeur"),)

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    nom: Mapped[str]
    email: Mapped[str] = mapped_column(unique=True)
    mot_de_passe: Mapped[str]
    role: Mapped[str]
    organisation: Mapped[str] = mapped_column(default="")
    ville: Mapped[str] = mapped_column(default="")
    actif: Mapped[bool] = mapped_column(default=True)
    # Faux pour un professionnel qui a demandé un compte, jusqu'à l'accord de l'administrateur.
    valide: Mapped[bool] = mapped_column(default=True, server_default="true")
    numero_pro: Mapped[str] = mapped_column(default="", server_default="")
    # Augmente quand le mot de passe change : toutes les sessions ouvertes se ferment.
    version_session: Mapped[int] = mapped_column(default=0, server_default="0")
    totp_secret: Mapped[str | None] = mapped_column(TexteChiffre)
    totp_actif: Mapped[bool] = mapped_column(default=False, server_default="false")
    totp_dernier: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")
    codes_secours: Mapped[list] = mapped_column(default=list, server_default="[]")  # hachés
    # Désactivé par défaut : un e-mail peut mettre une victime en danger.
    courriels_actifs: Mapped[bool] = mapped_column(default=False, server_default="false")
    # Vrai quand la personne a ouvert le lien reçu à cette adresse, en étant connectée.
    email_confirme: Mapped[bool] = mapped_column(default=True, server_default="true")
    # Espace d'essai : ses membres ne voient et n'invitent qu'entre eux. Voir app/essai.py.
    essai_id: Mapped[UUID | None] = mapped_column(index=True)
    essai_expire: Mapped[datetime | None]
    cree_le: Mapped[datetime] = mapped_column(default=maintenant)


class Dossier(Table):
    __tablename__ = "dossiers"
    __table_args__ = (_liste("nature", "harcelement", "violences", "logement", "travail",
                             "voisinage", "arnaque", "autre"),)

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    declarant_id: Mapped[UUID] = _vers("utilisateurs.id")
    titre: Mapped[str] = mapped_column(TexteChiffre)
    nature: Mapped[str]
    description: Mapped[str] = mapped_column(TexteChiffre)
    cree_le: Mapped[datetime] = mapped_column(default=maintenant)

    declarant: Mapped[Utilisateur] = relationship(lazy="joined")
    acces: Mapped[list["Acces"]] = _enfants("Acces.cree_le", back_populates="dossier")
    faits: Mapped[list["Fait"]] = _enfants("Fait.date, Fait.cree_le")
    preuves: Mapped[list["Preuve"]] = _enfants("Preuve.cree_le", back_populates="dossier")
    echeances: Mapped[list["Echeance"]] = _enfants("Echeance.date")
    constats: Mapped[list["Constat"]] = _enfants("Constat.cree_le", back_populates="dossier")


class Acces(Table):
    """propose (par une association) → invite (accord du déclarant) → actif (accord du
    professionnel). Puis refuse ou revoque."""

    __tablename__ = "acces"
    __table_args__ = (_liste("statut", "propose", "invite", "actif", "refuse", "revoque"),)

    dossier_id: Mapped[UUID] = _vers("dossiers.id", primary_key=True)
    utilisateur_id: Mapped[UUID] = _vers("utilisateurs.id", primary_key=True, index=True)
    statut: Mapped[str]
    propose_par: Mapped[UUID | None] = _vers("utilisateurs.id", "SET NULL", index=False)
    cree_le: Mapped[datetime] = mapped_column(default=maintenant)

    dossier: Mapped[Dossier] = relationship(back_populates="acces")
    utilisateur: Mapped[Utilisateur] = relationship(foreign_keys=[utilisateur_id], lazy="joined")


class Contenu(Table):
    """Fichier chiffré, dans sa propre table pour ne le lire qu'en cas de besoin."""

    __tablename__ = "contenus"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    donnees: Mapped[bytes | None] = mapped_column(LargeBinary)  # fichiers de la version 1
    externe: Mapped[bool] = mapped_column(default=False, server_default="false")  # blocs dans S3
    blocs: Mapped[int] = mapped_column(default=0, server_default="0")


class Morceau(Table):
    """Les fichiers sont chiffrés par blocs : un grand fichier n'occupe jamais toute la mémoire."""

    __tablename__ = "morceaux"

    contenu_id: Mapped[UUID] = _vers("contenus.id", primary_key=True)
    rang: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    donnees: Mapped[bytes] = mapped_column(LargeBinary)


class Scelle(Table):
    __tablename__ = "scelles"
    __table_args__ = (_liste("type", "preuve", "constat"),)

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    code: Mapped[str] = mapped_column(unique=True)  # imprimé sur les documents et le QR code
    type: Mapped[str]
    sha256: Mapped[str] = mapped_column(index=True)
    taille: Mapped[int] = mapped_column(BigInteger)
    entree: Mapped[int] = mapped_column(BigInteger, unique=True)  # numéro dans le registre
    date: Mapped[datetime]


class Fait(Table):
    __tablename__ = "faits"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    dossier_id: Mapped[UUID] = _vers("dossiers.id")
    auteur_id: Mapped[UUID] = _vers("utilisateurs.id", index=False)
    date: Mapped[date]
    texte: Mapped[str] = mapped_column(TexteChiffre)
    cree_le: Mapped[datetime] = mapped_column(default=maintenant)


class Preuve(Table):
    __tablename__ = "preuves"
    __table_args__ = (UniqueConstraint("dossier_id", "cle_envoi"),)

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    dossier_id: Mapped[UUID] = _vers("dossiers.id")
    auteur_id: Mapped[UUID] = _vers("utilisateurs.id", index=False)
    fait_id: Mapped[UUID | None] = _vers("faits.id", "SET NULL")
    # Identifiant choisi par l'appareil : un envoi répété après une coupure ne crée pas de doublon.
    cle_envoi: Mapped[UUID]
    nom: Mapped[str] = mapped_column(TexteChiffre)
    description: Mapped[str] = mapped_column(TexteChiffre)
    type_mime: Mapped[str]
    capturee_le: Mapped[datetime | None]  # heure de l'appareil, déclarative
    # Informations lues dans la photo (date, appareil, position), elles aussi déclaratives.
    origine: Mapped[str | None] = mapped_column(TexteChiffre)
    directe: Mapped[bool] = mapped_column(default=False, server_default="false")  # caméra de Scellé
    contenu_id: Mapped[UUID] = _vers("contenus.id", "RESTRICT", index=False)
    scelle_id: Mapped[UUID] = _vers("scelles.id", "RESTRICT", index=False)
    cree_le: Mapped[datetime] = mapped_column(default=maintenant)

    dossier: Mapped[Dossier] = relationship(back_populates="preuves")
    auteur: Mapped[Utilisateur] = relationship(lazy="joined")
    scelle: Mapped[Scelle] = relationship(lazy="joined")


class Message(Table):
    """canal vide : toute l'équipe. Sinon : échange privé entre le déclarant et ce membre."""

    __tablename__ = "messages"
    __table_args__ = (Index(None, "dossier_id", "canal", "id"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    dossier_id: Mapped[UUID] = _vers("dossiers.id", index=False)
    canal: Mapped[UUID | None] = _vers("utilisateurs.id", index=False)
    auteur_id: Mapped[UUID] = _vers("utilisateurs.id", index=False)
    texte: Mapped[str] = mapped_column(TexteChiffre)
    date: Mapped[datetime] = mapped_column(default=maintenant)
    piece_id: Mapped[UUID | None] = _vers("contenus.id", "RESTRICT", index=False)
    piece_nom: Mapped[str | None] = mapped_column(TexteChiffre)
    piece_taille: Mapped[int | None] = mapped_column(BigInteger)

    auteur: Mapped[Utilisateur] = relationship(foreign_keys=[auteur_id], lazy="joined")


class Echeance(Table):
    __tablename__ = "echeances"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    dossier_id: Mapped[UUID] = _vers("dossiers.id")
    auteur_id: Mapped[UUID] = _vers("utilisateurs.id", index=False)
    libelle: Mapped[str] = mapped_column(TexteChiffre)
    date: Mapped[date]
    etapes: Mapped[list]  # vide pour une date saisie à la main
    faite: Mapped[bool] = mapped_column(default=False)


class Constat(Table):
    __tablename__ = "constats"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    dossier_id: Mapped[UUID] = _vers("dossiers.id")
    auteur_id: Mapped[UUID] = _vers("utilisateurs.id", index=False)
    titre: Mapped[str] = mapped_column(TexteChiffre)
    observations: Mapped[str] = mapped_column(TexteChiffre)
    preuves: Mapped[list]  # identifiants, dans l'ordre choisi
    # Vides tant que le constat est un brouillon ; ensuite, il ne change plus.
    contenu_id: Mapped[UUID | None] = _vers("contenus.id", "RESTRICT", index=False)
    scelle_id: Mapped[UUID | None] = _vers("scelles.id", "RESTRICT", index=False)
    # PDF préparé pour une signature extérieure, et code déjà imprimé dessus.
    a_signer_id: Mapped[UUID | None] = _vers("contenus.id", "RESTRICT", index=False)
    code_prevu: Mapped[str | None]
    signataire: Mapped[str | None]  # nom lu dans le certificat de signature
    signature_autorite: Mapped[str | None]
    signature_reconnue: Mapped[bool | None]
    cree_le: Mapped[datetime] = mapped_column(default=maintenant)

    dossier: Mapped[Dossier] = relationship(back_populates="constats")
    auteur: Mapped[Utilisateur] = relationship(lazy="joined")
    scelle: Mapped[Scelle | None] = relationship(lazy="joined")


class Entree(Table):
    """Une ligne du registre. Voir app/registre.py. Aucun nom ni texte n'y figure."""

    __tablename__ = "registre"
    __table_args__ = (Index(None, "dossier", "numero"),)

    numero: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    date: Mapped[datetime]
    action: Mapped[str]
    dossier: Mapped[UUID | None]
    objet: Mapped[UUID | None]
    acteur: Mapped[UUID | None]
    sha256: Mapped[str | None]
    precedent: Mapped[str]
    empreinte: Mapped[str]
    signature: Mapped[str]


class Ancre(Table):
    """Horodatage d'une entrée du registre par un tiers. La chaîne protège ainsi toutes les
    entrées précédentes : même le propriétaire du serveur ne peut plus les antidater."""

    __tablename__ = "ancres"

    numero: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    empreinte: Mapped[str]
    date: Mapped[datetime]
    autorite: Mapped[str]
    jeton: Mapped[bytes] = mapped_column(LargeBinary)


class Notification(Table):
    __tablename__ = "notifications"
    __table_args__ = (Index(None, "utilisateur_id", "lue"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    utilisateur_id: Mapped[UUID] = _vers("utilisateurs.id", index=False)
    dossier_id: Mapped[UUID | None] = _vers("dossiers.id")
    type: Mapped[str]
    date: Mapped[datetime] = mapped_column(default=maintenant)
    lue: Mapped[bool] = mapped_column(default=False)


class Courriel(Table):
    """File d'envoi : un e-mail n'est pas perdu si le serveur de messagerie est en panne."""

    __tablename__ = "courriels"
    __table_args__ = (Index(None, "envoye_le", "prochain_essai"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    destinataire: Mapped[str]
    sujet: Mapped[str]
    corps: Mapped[str | None] = mapped_column(TexteChiffre)  # effacé après l'envoi
    essais: Mapped[int] = mapped_column(default=0)
    prochain_essai: Mapped[datetime] = mapped_column(default=maintenant)
    envoye_le: Mapped[datetime | None]


class Rappel(Table):
    """Rappels déjà faits, pour ne pas prévenir deux fois."""

    __tablename__ = "rappels"

    echeance_id: Mapped[UUID] = _vers("echeances.id", primary_key=True)
    palier: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)


class Reglage(Table):
    """Voir app/reglages.py. Chiffré, car il contient des clés de services extérieurs."""

    __tablename__ = "reglages"

    cle: Mapped[str] = mapped_column(primary_key=True)
    valeur: Mapped[str] = mapped_column(TexteChiffre)


class AEffacer(Table):
    """Fichiers à effacer de S3. Voir app/contenus.py."""

    __tablename__ = "a_effacer"

    contenu_id: Mapped[UUID] = mapped_column(primary_key=True)
    apres: Mapped[datetime] = mapped_column(index=True)


class Compteur(Table):
    """Requêtes reçues par adresse et par période. Voir app/limites.py."""

    __tablename__ = "compteurs"

    cle: Mapped[str] = mapped_column(primary_key=True)
    nombre: Mapped[int]
    cree_le: Mapped[datetime] = mapped_column(default=maintenant)


class LienMotDePasse(Table):
    __tablename__ = "liens_mot_de_passe"

    empreinte: Mapped[str] = mapped_column(primary_key=True)
    utilisateur_id: Mapped[UUID] = _vers("utilisateurs.id")
    usage: Mapped[str] = mapped_column(default="passe", server_default="passe")  # ou « email »
    expire_le: Mapped[datetime]


class Journal(Table):
    """Qui a ajouté, retiré ou débloqué un administrateur. Rien sur le contenu des dossiers."""

    __tablename__ = "journal"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    date: Mapped[datetime] = mapped_column(default=maintenant, index=True)
    auteur: Mapped[str]
    action: Mapped[str]


class Tentative(Table):
    __tablename__ = "tentatives"
    __table_args__ = (Index(None, "email", "date"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    email: Mapped[str]
    date: Mapped[datetime] = mapped_column(default=maintenant)
