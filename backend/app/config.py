from pydantic_settings import BaseSettings, SettingsConfigDict


class Config(BaseSettings):
    """Valeurs de départ, lues dans l'environnement ou dans .env.

    Celles de app/reglages.py se changent ensuite depuis l'application."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = ""
    secret_key: str = ""        # signe les sessions
    cle_chiffrement: str = ""   # chiffre les fichiers, les messages et les textes
    cle_signature: str = ""     # signe le registre
    code_installation: str = ""  # demandé pour créer ou récupérer le compte administrateur
    duree_session_minutes: int = 480
    taille_max_mo: int = 200
    taches_de_fond: bool = True  # e-mails, rappels, horodatage et nettoyage
    periode_taches: int = 60  # secondes
    adresse_site: str = ""  # liens des e-mails et QR codes ; réglée à l'installation, sinon apprise du navigateur

    # « Essayer sans compte » : un espace fictif, effacé après 24 heures.
    essai_actif: bool = True
    derniere_sauvegarde: str = ""  # date, écrite par l'application

    # Professionnels et administrateur : pas d'accès aux dossiers sans double authentification.
    double_facteur_obligatoire: bool = True
    # Nombre de proxys placés devant l'application. Trop élevé, la limite par adresse se contourne.
    proxys_de_confiance: int = 0
    # Vrai si plusieurs serveurs partagent la base : ils se préviennent par PostgreSQL.
    plusieurs_serveurs: bool = False

    # Stockage S3 des fichiers chiffrés. Vide : ils restent dans la base.
    s3_seau: str = ""
    s3_adresse: str = ""
    s3_region: str = "eu-west-3"
    s3_identifiant: str = ""
    s3_secret: str = ""

    # Autorités acceptées pour la signature d'un constat (fichier PEM). Vide : non contrôlées.
    signature_racines: str = ""
    signature_certificats: str = ""  # même chose, collé dans Réglages

    # Pages légales. Vide : la page signale l'information manquante.
    editeur: str = ""
    editeur_adresse: str = ""
    editeur_contact: str = ""
    directeur_publication: str = ""
    hebergeur: str = ""

    # Horodatage par un tiers (norme RFC 3161). Seule une empreinte lui est envoyée.
    tsa_url: str = ""
    tsa_racine: str = ""  # certificat PEM de l'autorité, si elle n'est pas connue des navigateurs
    tsa_certificats: str = ""  # même chose, collé dans Réglages

    # E-mails par l'API web de Brevo : elle marche là où l'hébergeur bloque les ports SMTP.
    brevo_cle: str = ""
    brevo_adresse: str = "https://api.brevo.com/v3/smtp/email"
    expediteur_email: str = ""
    expediteur_nom: str = "Votre espace"

    # Sans serveur SMTP, les e-mails attendent dans la base et ne partent pas.
    smtp_hote: str = ""
    courriels_console: bool = False  # en développement : affiche les e-mails dans le terminal
    smtp_port: int = 587
    smtp_utilisateur: str = ""
    smtp_mot_de_passe: str = ""
    smtp_expediteur: str = ""

    @property
    def courriels_actifs(self) -> bool:
        return bool((self.brevo_cle and self.expediteur_email) or self.smtp_hote or self.courriels_console)

    def verifier(self) -> None:
        manquantes = [nom.upper() for nom, presente in (
            ("database_url", self.database_url), ("secret_key", len(self.secret_key) >= 32),
            ("cle_chiffrement", self.cle_chiffrement), ("cle_signature", len(self.cle_signature) >= 32),
        ) if not presente]
        if manquantes:
            raise RuntimeError(f"Valeurs absentes ou trop courtes : {', '.join(manquantes)}. "
                               "Remplissez-les chez l'hébergeur, onglet Environment.")


config = Config()
