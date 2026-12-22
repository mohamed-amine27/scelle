"""Prépare le fichier .env et la base de données : python -m app.configurer"""

import secrets
import sys
from getpass import getpass
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.engine import URL
from sqlalchemy.exc import ArgumentError, OperationalError

from app.base import creer_moteur, lire_adresse, migrer

FICHIER = Path(".env")
NOM_BASE = "scelle"


def lire_env() -> dict[str, str]:
    if not FICHIER.exists():
        return {}
    lignes = FICHIER.read_text(encoding="utf-8").splitlines()
    return dict(l.split("=", 1) for l in lignes if "=" in l and not l.lstrip().startswith("#"))


def conseil(erreur: Exception, url: URL) -> str:
    detail = str(erreur).lower()
    local = url.host in ("localhost", "127.0.0.1")
    if "authentication failed" in detail or "no password" in detail:
        return "Identifiant ou mot de passe refusé."
    if "translate host" in detail or "getaddrinfo" in detail or "resolve" in detail:
        return "Serveur introuvable. Recopiez l'adresse en entier."
    if local:
        return "PostgreSQL ne répond pas. Vérifiez qu'il est installé et démarré."
    return "Serveur injoignable. Vérifiez votre connexion et l'état du projet chez l'hébergeur."


def creer_base_locale(url: URL) -> None:
    """Crée la base si elle n'existe pas encore (PostgreSQL installé sur l'ordinateur)."""
    moteur = creer_moteur(url.set(database="postgres"))
    with moteur.connect().execution_options(isolation_level="AUTOCOMMIT") as connexion:
        existe = connexion.scalar(
            text("SELECT 1 FROM pg_database WHERE datname = :nom"), {"nom": url.database})
        if not existe:
            nom = moteur.dialect.identifier_preparer.quote(url.database)
            connexion.execute(text(f"CREATE DATABASE {nom}"))
    moteur.dispose()


def demander(actuelle: str | None) -> URL:
    print("Où se trouve votre base PostgreSQL ?")
    print("  1. Dans le cloud (Neon, Supabase, Render...)")
    print("  2. Sur cet ordinateur")
    if actuelle:
        print("  Entrée : garder la configuration actuelle")
    choix = input("Votre choix : ").strip()
    if not choix and actuelle:
        return lire_adresse(actuelle)
    if choix == "2":
        port = input("Port [5432] : ").strip() or "5432"
        utilisateur = input("Utilisateur [postgres] : ").strip() or "postgres"
        mot_de_passe = getpass("Mot de passe (invisible) : ")
        # URL.create encode lui-même les caractères spéciaux du mot de passe.
        return URL.create("postgresql+psycopg", utilisateur, mot_de_passe or None,
                          "localhost", int(port), NOM_BASE)
    if choix == "1":
        return lire_adresse(input("Collez l'adresse postgresql://... : "))
    raise ValueError("répondez 1 ou 2")


def principal() -> int:
    valeurs = lire_env()
    try:
        url = demander(valeurs.get("DATABASE_URL"))
    except (ValueError, ArgumentError) as erreur:
        print(f"\nRéponse non comprise : {erreur}.")
        return 1

    try:
        if url.host in ("localhost", "127.0.0.1"):
            creer_base_locale(url)
        moteur = creer_moteur(url)
        migrer(moteur)
        moteur.dispose()
    except OperationalError as erreur:
        print(f"\nConnexion impossible. {conseil(erreur, url)}\nDétail : {erreur.orig}")
        return 1

    valeurs["DATABASE_URL"] = url.render_as_string(hide_password=False)
    # Les clés existantes sont conservées : les changer rendrait les preuves
    # illisibles et le registre invérifiable.
    for cle in ("SECRET_KEY", "CLE_CHIFFREMENT", "CLE_SIGNATURE", "CODE_INSTALLATION"):
        valeurs[cle] = valeurs.get(cle) or secrets.token_hex(32)
    # Sans serveur de messagerie, les e-mails s'affichent dans le terminal.
    valeurs.setdefault("COURRIELS_CONSOLE", "true")
    # Sur votre ordinateur, les comptes de démonstration s'ouvrent sans téléphone. En ligne,
    # retirez cette ligne : la double authentification redevient obligatoire.
    valeurs.setdefault("DOUBLE_FACTEUR_OBLIGATOIRE", "false")
    FICHIER.write_text("".join(f"{c}={v}\n" for c, v in valeurs.items()), encoding="utf-8")
    print("\nConnexion réussie, tables créées. Le fichier .env est prêt.")
    print("Sauvegardez ce fichier en lieu sûr : sans lui, les preuves sont définitivement perdues.")
    return 0


if __name__ == "__main__":
    sys.exit(principal())
