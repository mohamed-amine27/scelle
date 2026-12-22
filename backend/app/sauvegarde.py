"""Sauvegarde chiffrée de la base, et restauration.

    python -m app.sauvegarde creer DOSSIER [--garder 14]
    python -m app.sauvegarde tester FICHIER
    python -m app.sauvegarde restaurer FICHIER ADRESSE_D_UNE_BASE_VIDE

Le fichier est chiffré avec CLE_CHIFFREMENT : sans le .env, une sauvegarde est illisible.
Les fichiers rangés dans S3 n'y figurent pas : activez les versions chez leur hébergeur.
"""

import argparse
import json
import sys
import tempfile
import zipfile
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import IO
from uuid import uuid4

from alembic import command
from cryptography.exceptions import InvalidTag
from sqlalchemy import Connection, Engine, func, select, text
from sqlalchemy.engine import URL

from app.base import configuration_alembic, creer_moteur, creer_sessions, lire_adresse, migrer
from app.coffre import chiffrer, dechiffrer
from app.config import config
from app.contenus import ouvrir
from app.horloge import maintenant
from app.horodatage import anomalies
from app.registre import controler, toutes
from app.tables import Constat, Contenu, Preuve, Scelle, Table

ENTETE = b"SCELLE-SAUVEGARDE-1\n"
BLOC = 4 * 1024 * 1024
EXCLUES = {"compteurs"}


class SauvegardeInvalide(RuntimeError):
    pass


# --- Enveloppe chiffrée --------------------------------------------------------

def _contexte(identifiant: bytes, rang: int, dernier: bool) -> bytes:
    return b"sauvegarde" + identifiant + rang.to_bytes(4) + (b"fin" if dernier else b"...")


def _sceller(source: IO[bytes], cible: IO[bytes]) -> None:
    identifiant, rang, bloc = uuid4().bytes, 0, source.read(BLOC)
    cible.write(ENTETE + identifiant)
    while bloc:
        suivant = source.read(BLOC)
        chiffre = chiffrer(bloc, _contexte(identifiant, rang, not suivant))
        cible.write(len(chiffre).to_bytes(4) + chiffre)
        bloc, rang = suivant, rang + 1


def _ouvrir(chemin: Path) -> IO[bytes]:
    sortie = tempfile.TemporaryFile()
    with chemin.open("rb") as source:
        if source.read(len(ENTETE)) != ENTETE:
            raise SauvegardeInvalide("Ce fichier n'est pas une sauvegarde de Scellé.")
        identifiant, rang, taille = source.read(16), 0, source.read(4)
        while taille:
            chiffre, suivante = source.read(int.from_bytes(taille)), source.read(4)
            try:
                sortie.write(dechiffrer(chiffre, _contexte(identifiant, rang, not suivante)))
            except (InvalidTag, ValueError) as erreur:
                raise SauvegardeInvalide(
                    "Sauvegarde abîmée, ou créée avec une autre CLE_CHIFFREMENT.") from erreur
            taille, rang = suivante, rang + 1
    sortie.seek(0)
    return sortie


# --- Création ------------------------------------------------------------------

def creer(moteur: Engine, chemin: Path) -> dict:
    """Copie toutes les tables dans un même instantané, sans bloquer l'application."""
    with tempfile.TemporaryFile() as clair:
        with moteur.connect().execution_options(isolation_level="REPEATABLE READ") as connexion, \
                zipfile.ZipFile(clair, "w", zipfile.ZIP_DEFLATED) as archive:
            manifeste = {
                "date": maintenant().isoformat(), "tables": [],
                "version": connexion.scalar(text("SELECT version_num FROM alembic_version"))}
            curseur = connexion.connection.cursor()
            for table in Table.metadata.sorted_tables:
                if table.name in EXCLUES:
                    continue
                colonnes = [c.name for c in table.columns]
                liste = ", ".join(f'"{c}"' for c in colonnes)
                with archive.open(table.name, "w", force_zip64=True) as sortie, \
                        curseur.copy(f'COPY "{table.name}" ({liste}) TO STDOUT') as copie:
                    for morceau in copie:
                        sortie.write(morceau)
                manifeste["tables"].append({"nom": table.name, "colonnes": colonnes,
                                            "lignes": curseur.rowcount})
            archive.writestr("manifeste.json", json.dumps(manifeste))
        clair.seek(0)
        provisoire = chemin.with_suffix(".partiel")  # jamais de sauvegarde à moitié écrite
        with provisoire.open("wb") as cible:
            _sceller(clair, cible)
        provisoire.replace(chemin)
    return manifeste


# --- Restauration --------------------------------------------------------------

def _remettre_les_compteurs(connexion: Connection) -> None:
    """Les identifiants automatiques reprennent après le dernier utilisé."""
    for table in Table.metadata.sorted_tables:
        for colonne in table.primary_key.columns:
            sequence = connexion.scalar(select(func.pg_get_serial_sequence(table.name, colonne.name)))
            if sequence:
                maximum = connexion.scalar(select(func.max(colonne)))
                connexion.execute(select(func.setval(sequence, maximum or 1, maximum is not None)))


def _retirer_tables_vides(connexion: Connection) -> None:
    """Sur une installation neuve, les tables existent déjà. On refuse s'il y a la moindre donnée."""
    if connexion.scalar(text("SELECT EXISTS (SELECT 1 FROM utilisateurs) OR EXISTS (SELECT 1 FROM registre)")):
        raise SauvegardeInvalide("Cette installation contient déjà des données : rien n'a été modifié.")
    for nom in connexion.scalars(text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")).all():
        connexion.execute(text(f'DROP TABLE "{nom}" CASCADE'))
    connexion.execute(text("DROP FUNCTION IF EXISTS refuser_modification()"))


def restaurer(chemin: Path, moteur: Engine, remplacer: bool = False) -> dict:
    with moteur.connect() as connexion:
        if not remplacer and connexion.scalar(
                text("SELECT count(*) FROM pg_tables WHERE schemaname = 'public'")):
            raise SauvegardeInvalide("La base de destination doit être vide.")
    with _ouvrir(chemin) as clair, zipfile.ZipFile(clair) as archive:
        manifeste = json.loads(archive.read("manifeste.json"))
        configuration = configuration_alembic()
        with moteur.begin() as connexion:  # tout ou rien
            if remplacer:
                _retirer_tables_vides(connexion)
            configuration.attributes["connexion"] = connexion
            command.upgrade(configuration, manifeste["version"])
            curseur = connexion.connection.cursor()
            for table in manifeste["tables"]:
                liste = ", ".join(f'"{c}"' for c in table["colonnes"])
                with archive.open(table["nom"]) as source, \
                        curseur.copy(f'COPY "{table["nom"]}" ({liste}) FROM STDIN') as copie:
                    while morceau := source.read(BLOC):
                        copie.write(morceau)
                if curseur.rowcount != table["lignes"]:
                    raise SauvegardeInvalide(f"Table {table['nom']} incomplète.")
            command.upgrade(configuration, "head")
            _remettre_les_compteurs(connexion)
    return manifeste


def controler_base(moteur: Engine) -> tuple[int, int]:
    """Relit le registre et déchiffre chaque fichier scellé. Retourne ce qui a été contrôlé."""
    with creer_sessions(moteur)() as db:
        resultat = controler(toutes(db))
        if not resultat.intact or anomalies(db):
            raise SauvegardeInvalide("Le registre restauré n'est pas intact.")
        fichiers = [*db.execute(select(Preuve.contenu_id, Scelle.sha256).join(Preuve.scelle)),
                    *db.execute(select(Constat.contenu_id, Scelle.sha256).join(Constat.scelle))]
        for contenu_id, sha256 in fichiers:
            ouvrir(db, contenu_id, sha256).close()
        return resultat.total, len(fichiers)


def _entrees(source: IO[bytes], colonnes: list[str]) -> Iterator[SimpleNamespace]:
    """Relit les lignes du registre telles que PostgreSQL les a écrites."""
    for ligne in source:
        brut = dict(zip(colonnes, ligne.decode().rstrip("\n").split("\t"), strict=True))
        champs = {c: None if v == "\\N" else v for c, v in brut.items()}
        yield SimpleNamespace(**champs | {
            "numero": int(champs["numero"]), "date": datetime.fromisoformat(champs["date"])})


def inspecter(chemin: Path) -> dict:
    """Déchiffre toute la sauvegarde, compte ses lignes et relit son registre, sans base."""
    with _ouvrir(chemin) as clair, zipfile.ZipFile(clair) as archive:
        manifeste = json.loads(archive.read("manifeste.json"))
        lignes = {}
        for table in manifeste["tables"]:
            with archive.open(table["nom"]) as source:
                lignes[table["nom"]] = sum(1 for _ in source)
            if lignes[table["nom"]] != table["lignes"]:
                raise SauvegardeInvalide(f"Table {table['nom']} incomplète.")
        registre = next(t for t in manifeste["tables"] if t["nom"] == "registre")
        with archive.open("registre") as source:
            resultat = controler(_entrees(source, registre["colonnes"]))
    if not resultat.intact:
        raise SauvegardeInvalide("Le registre de cette sauvegarde n'est pas intact.")
    return {"date": manifeste["date"], "entrees": resultat.total, "dossiers": lignes["dossiers"],
            "preuves": lignes["preuves"], "comptes": lignes["utilisateurs"]}


def tester(chemin: Path, adresse: URL) -> tuple[int, int]:
    """Restaure dans une base provisoire, contrôle tout, puis efface cette base."""
    nom = f"scelle_essai_{uuid4().hex[:8]}"
    service = creer_moteur(adresse).execution_options(isolation_level="AUTOCOMMIT")
    with service.connect() as connexion:
        connexion.execute(text(f"CREATE DATABASE {nom}"))
    essai = creer_moteur(adresse.set(database=nom))
    try:
        restaurer(chemin, essai)
        return controler_base(essai)
    finally:
        essai.dispose()
        with service.connect() as connexion:
            connexion.execute(text(f"DROP DATABASE {nom}"))
        service.dispose()


def principal(arguments: list[str]) -> int:
    lecteur = argparse.ArgumentParser(prog="python -m app.sauvegarde")
    actions = lecteur.add_subparsers(dest="action", required=True)
    action = actions.add_parser("creer")
    action.add_argument("dossier", type=Path)
    action.add_argument("--garder", type=int, default=14, help="nombre de sauvegardes à garder")
    actions.add_parser("tester").add_argument("fichier", type=Path)
    action = actions.add_parser("restaurer")
    action.add_argument("fichier", type=Path)
    action.add_argument("adresse")
    choix = lecteur.parse_args(arguments)
    config.verifier()
    adresse = lire_adresse(config.database_url)
    try:
        if choix.action == "creer":
            choix.dossier.mkdir(parents=True, exist_ok=True)
            chemin = choix.dossier / f"scelle_{maintenant():%Y-%m-%d_%H%M%S}.sauvegarde"
            moteur = creer_moteur(adresse)
            migrer(moteur)
            creer(moteur, chemin)
            with creer_sessions(moteur)() as db:
                externes = db.scalar(select(func.count()).select_from(Contenu).where(Contenu.externe))
            moteur.dispose()
            print(f"{chemin} : {chemin.stat().st_size // 1024} Ko")
            if externes:
                print(f"{externes} fichier(s) dans S3, non inclus.")
            anciennes = sorted(choix.dossier.glob("scelle_*.sauvegarde"))
            for ancienne in anciennes[:-max(1, choix.garder)]:
                ancienne.unlink()
        elif choix.action == "tester":
            entrees, fichiers = tester(choix.fichier, adresse)
            print(f"Sauvegarde valable : {entrees} entrées du registre et {fichiers} fichiers relus.")
        else:
            moteur = creer_moteur(choix.adresse)
            restaurer(choix.fichier, moteur)
            entrees, fichiers = controler_base(moteur)
            moteur.dispose()
            print(f"Base restaurée : {entrees} entrées du registre et {fichiers} fichiers relus.")
    except SauvegardeInvalide as erreur:
        print(erreur)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(principal(sys.argv[1:]))
