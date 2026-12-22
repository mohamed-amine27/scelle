"""Stockage S3, plusieurs serveurs et sauvegardes."""

import asyncio
import json
from datetime import datetime

import boto3
import psycopg
import pytest
from botocore.exceptions import ClientError
from moto.server import ThreadedMotoServer
from sqlalchemy import text

from app import contenus, production, sauvegarde, stockage
from app.base import creer_moteur, creer_sessions, lire_adresse
from app.config import config
from app.temps_reel import CANAL, Ecouteur, adresse_directe
from tests.conftest import URL
from tests.outils import dossier_avec_equipe, photo
from tests.test_scelle import controle
from tests.test_services import a, autorite, boite, taches, tsa  # noqa: F401 - fixtures partagées


# --- Stockage S3 -----------------------------------------------------------------

@pytest.fixture(scope="session")
def serveur_s3():
    serveur = ThreadedMotoServer(port=0, verbose=False)
    serveur.start()
    yield "http://{}:{}".format(*serveur.get_host_and_port())
    serveur.stop()


@pytest.fixture
def seau(serveur_s3, monkeypatch):
    s3 = boto3.resource("s3", endpoint_url=serveur_s3, region_name="eu-west-3",
                        aws_access_key_id="x", aws_secret_access_key="y")
    seau = s3.Bucket("scelle")
    if not seau.creation_date:
        seau.create(CreateBucketConfiguration={"LocationConstraint": "eu-west-3"})
    seau.objects.all().delete()
    for cle, valeur in {"s3_adresse": serveur_s3, "s3_identifiant": "x", "s3_secret": "y"}.items():
        monkeypatch.setattr(config, cle, valeur)
    stockage._client.cache_clear()

    def activer():
        monkeypatch.setattr(config, "s3_seau", "scelle")
        return seau

    return activer


def objets(seau) -> list:
    """Les fichiers chiffrés, sans les sauvegardes automatiques du jour."""
    return [o for o in seau.objects.all() if not o.key.startswith(stockage.DOSSIER_SAUVEGARDES)]


def sauvegardes_deposees(seau) -> list:
    return list(seau.objects.filter(Prefix=stockage.DOSSIER_SAUVEGARDES))


def test_fichiers_dans_s3(a, base, seau, taches, monkeypatch):
    seau, donnees = seau(), photo()
    monkeypatch.setattr(contenus, "BLOC", 50)
    dossier = dossier_avec_equipe(a)
    preuve = a["declarant"].deposer(dossier, donnees).json()
    chemin = f"/dossiers/{dossier}/preuves/{preuve['id']}"
    assert len(objets(seau)) > 1 and base("SELECT count(*) FROM morceaux") == [0]
    assert all(b"PNG" not in o.get()["Body"].read() for o in objets(seau))
    assert a["declarant"]("GET", f"{chemin}/fichier").content == donnees

    # Un bloc échangé, puis un bloc manquant
    premier, second = objets(seau)[:2]
    premier.put(Body=second.get()["Body"].read())
    assert a["declarant"]("GET", f"{chemin}/fichier").status_code == 409
    second.delete()
    assert a["declarant"]("GET", f"{chemin}/fichier").status_code == 409

    a["declarant"]("DELETE", chemin)
    taches()
    assert objets(seau) == [] and base("SELECT count(*) FROM a_effacer") == [0]


def test_envoi_s3_interrompu_sans_orphelin(a, base, seau, taches):
    seau, dossier = seau(), dossier_avec_equipe(a)
    assert a["declarant"].deposer(dossier, photo(), sha256="0" * 64).status_code == 422
    assert len(objets(seau)) == 1 and base("SELECT count(*) FROM contenus") == [0]
    taches()
    assert len(objets(seau)) == 1  # un envoi en cours n'est jamais effacé
    base("UPDATE a_effacer SET apres = now()")
    taches()
    assert objets(seau) == []


def test_s3_en_panne(a, seau, monkeypatch):
    seau()
    dossier = dossier_avec_equipe(a)
    monkeypatch.setattr(config, "s3_adresse", "http://127.0.0.1:1")
    assert a["declarant"].deposer(dossier, photo()).status_code == 503
    assert a["declarant"]("GET", f"/dossiers/{dossier}").json()["preuves"] == []


def test_deplacer_les_fichiers_existants(a, base, seau, moteur, monkeypatch):
    dossier = dossier_avec_equipe(a)
    preuve = a["declarant"].deposer(dossier, photo()).json()
    assert base("SELECT count(*) FROM morceaux") == [1]
    seau, [contenu] = seau(), base("SELECT id FROM contenus")
    with monkeypatch.context() as panne, creer_sessions(moteur)() as db:
        panne.setattr(config, "s3_seau", "absent")
        with pytest.raises(ClientError):
            contenus.deplacer_vers_s3(db, contenu)
    assert base("SELECT count(*) FROM morceaux") == [1]  # rien n'est perdu
    with creer_sessions(moteur)() as db:
        contenus.deplacer_vers_s3(db, contenu)
    assert base("SELECT count(*) FROM morceaux") == [0] and len(objets(seau)) == 1
    assert base("SELECT count(*) FROM a_effacer") == [0]
    assert a["declarant"]("GET", f"/dossiers/{dossier}/preuves/{preuve['id']}/fichier").content == photo()


# --- Plusieurs serveurs ------------------------------------------------------------

def test_signal_entre_serveurs(client, a, base, monkeypatch):
    monkeypatch.setattr(config, "plusieurs_serveurs", True)
    dossier = dossier_avec_equipe(a, "avocat")
    ecouteur = Ecouteur(client.portal.call(asyncio.get_running_loop))
    ecouteur.start()
    assert ecouteur.pret.wait(10)
    try:
        with psycopg.connect(adresse_directe(), autocommit=True) as autre_serveur, \
                client.websocket_connect("/api/temps-reel") as canal:
            canal.send_json({"jeton": a["avocat"].jeton})
            assert canal.receive_json() == {"type": "pret"}
            # Reçu d'un autre serveur : l'écran connecté ici est prévenu.
            autre_serveur.execute("SELECT pg_notify(%s, %s)", (
                CANAL, json.dumps({"de": "autre", "a": [a["avocat"].id]})))
            assert canal.receive_json() == {"type": "maj"}
            # Action faite ici : les autres serveurs reçoivent les identifiants, sans contenu.
            autre_serveur.execute(f"LISTEN {CANAL}")
            a["declarant"].deposer(dossier, photo())
            [avis] = autre_serveur.notifies(timeout=5, stop_after=1)
            message = json.loads(avis.payload)
            assert set(message) == {"de", "a"}
            assert set(message["a"]) == {a["avocat"].id, a["declarant"].id}
    finally:
        ecouteur.fini.set()
        ecouteur.join(5)


def test_adresse_directe_chez_neon(monkeypatch):
    monkeypatch.setattr(config, "database_url",
                        "postgresql://u:p%40@ep-x-123-pooler.eu-central-1.aws.neon.tech/b?sslmode=require")
    assert adresse_directe() == "postgresql://u:p%40@ep-x-123.eu-central-1.aws.neon.tech/b?sslmode=require"


# --- Sauvegardes -------------------------------------------------------------------

def test_sauvegarde_et_restauration(a, base, moteur, tmp_path, monkeypatch, tsa, taches):
    dossier = dossier_avec_equipe(a, "commissaire")
    preuve = a["declarant"].deposer(dossier, photo(), description="Accentué\t« oui »\n\\N").json()
    corps = {"titre": "C", "observations": "O", "preuves": [preuve["id"]]}
    [c] = a["commissaire"]("POST", f"/dossiers/{dossier}/constats", json=corps).json()["constats"]
    a["commissaire"]("POST", f"/dossiers/{dossier}/constats/{c['id']}/signer")
    a["declarant"]("POST", f"/dossiers/{dossier}/messages", json={"texte": "Bonjour"})
    taches()
    fichier = tmp_path / "s.sauvegarde"
    sauvegarde.creer(moteur, fichier)
    assert b"declarant@test.fr" not in fichier.read_bytes()
    total = controle(a)["total"]
    assert sauvegarde.tester(fichier, lire_adresse(URL)) == (total, 2)
    assert base("SELECT count(*) FROM pg_database WHERE datname LIKE 'scelle_essai_%'") == [0]
    with pytest.raises(sauvegarde.SauvegardeInvalide, match="vide"):
        sauvegarde.restaurer(fichier, moteur)

    octets = bytearray(fichier.read_bytes())
    octets[len(octets) // 2] ^= 1
    (tmp_path / "abimee").write_bytes(octets)
    (tmp_path / "coupee").write_bytes(fichier.read_bytes()[:-9])
    for nom in ("abimee", "coupee"):
        with pytest.raises(sauvegarde.SauvegardeInvalide):
            sauvegarde.tester(tmp_path / nom, lire_adresse(URL))
    monkeypatch.setattr(config, "cle_chiffrement", "autre")
    with pytest.raises(sauvegarde.SauvegardeInvalide, match="autre CLE_CHIFFREMENT"):
        sauvegarde.tester(fichier, lire_adresse(URL))


def test_base_restauree_utilisable(a, moteur, tmp_path):
    """Après restauration, les nouveaux messages ne réutilisent pas d'anciens identifiants."""
    dossier = dossier_avec_equipe(a)
    for _ in range(3):
        a["declarant"]("POST", f"/dossiers/{dossier}/messages", json={"texte": "x"})
    sauvegarde.creer(moteur, tmp_path / "s")
    adresse = lire_adresse(URL).set(database="scelle_tests_restauree")
    service = creer_moteur(URL).execution_options(isolation_level="AUTOCOMMIT")
    with service.connect() as connexion:
        connexion.execute(text("DROP DATABASE IF EXISTS scelle_tests_restauree WITH (FORCE)"))
        connexion.execute(text("CREATE DATABASE scelle_tests_restauree"))
    nouvelle = creer_moteur(adresse)
    sauvegarde.restaurer(tmp_path / "s", nouvelle)
    with nouvelle.begin() as connexion:
        connexion.execute(text("INSERT INTO messages (dossier_id, auteur_id, texte, date) "
                               "SELECT dossier_id, auteur_id, texte, date FROM messages LIMIT 1"))
        assert connexion.scalar(text("SELECT count(*) FROM messages")) == 4
        with pytest.raises(Exception, match="ne se modifie pas"):
            connexion.execute(text("DELETE FROM registre"))
    nouvelle.dispose()
    with service.connect() as connexion:
        connexion.execute(text("DROP DATABASE scelle_tests_restauree"))
    service.dispose()


def test_commandes_de_sauvegarde(base, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(config, "database_url", URL)
    for jour in range(1, 5):
        monkeypatch.setattr(sauvegarde, "maintenant", lambda jour=jour: datetime(2026, 12, jour))
        assert sauvegarde.principal(["creer", str(tmp_path), "--garder", "2"]) == 0
    restantes = sorted(tmp_path.iterdir())
    assert [f.name[7:17] for f in restantes] == ["2026-12-03", "2026-12-04"]
    assert sauvegarde.principal(["tester", str(restantes[-1])]) == 0
    assert "Sauvegarde valable" in capsys.readouterr().out
    (tmp_path / "x").write_bytes(b"rien")
    assert sauvegarde.principal(["tester", str(tmp_path / "x")]) == 1


# --- Production ------------------------------------------------------------------

def test_sauvegarde_automatique_chaque_jour(a, seau, taches, boite, monkeypatch, tmp_path):
    """Avec un espace S3, une sauvegarde chiffrée part chaque jour, sans que personne n'y pense."""
    monkeypatch.setattr(config, "derniere_sauvegarde", "")
    taches()
    assert config.derniere_sauvegarde == ""  # sans S3, rien ne part
    seau = seau()
    taches()
    [objet] = sauvegardes_deposees(seau)
    chemin = tmp_path / "s.sauvegarde"
    seau.download_file(objet.key, str(chemin))
    assert sauvegarde.inspecter(chemin)["comptes"] == 7  # lisible avec les clés du site
    taches()
    assert len(sauvegardes_deposees(seau)) == 1  # une par jour

    # Échec : les administrateurs et l'éditeur sont prévenus, une seule fois par heure.
    production._alertes.clear()
    monkeypatch.setattr(production, "a_sauvegarder", lambda: True)
    monkeypatch.setattr(stockage, "deposer_sauvegarde", lambda *_: (_ for _ in ()).throw(ClientError({}, "put")))
    taches()
    taches()
    taches()
    assert sorted(c["To"] for c in boite) == ["admin@test.fr", "editeur@test.fr"]
    assert "sauvegarde automatique en échec" in boite[0]["Subject"]


def test_erreur_inattendue_previent_lediteur(a, boite, taches, monkeypatch):
    from fastapi.testclient import TestClient

    from app import main
    from app.routes import public
    production._alertes.clear()
    monkeypatch.setattr(public, "a_installer", lambda _: 1 / 0)
    with TestClient(main.app, raise_server_exceptions=False) as client:
        reponses = [client.get("/api/public/options") for _ in range(3)]
    assert {r.status_code for r in reponses} == {500}
    assert "référence" in reponses[0].json()["detail"]
    taches()
    assert [c["To"] for c in boite] == ["editeur@test.fr"]  # un seul e-mail pour trois erreurs
    assert "ZeroDivisionError" in boite[0].get_content() and "/api/public/options" in boite[0].get_content()


def test_pret_pour_la_production(a, seau, monkeypatch):
    def verifier() -> dict:
        return {c["titre"]: c["ok"] for c in a["editeur"]("GET", "/editeur").json()["production"]}

    monkeypatch.setattr(config, "adresse_site", "")
    avant = verifier()
    assert not avant["Adresse du site en https"] and not avant["Sauvegarde automatique chaque jour"]
    seau()
    for cle, valeur in {"adresse_site": "https://scelle.tn", "expediteur_email": "contact@scelle.tn",
                        "smtp_hote": "smtp.test"}.items():
        monkeypatch.setattr(config, cle, valeur)
    apres = verifier()
    assert apres["Adresse du site en https"] and apres["Nom de domaine à vous"]
    assert apres["Expéditeur sur votre domaine"] and apres["Sauvegarde automatique chaque jour"]
    monkeypatch.setattr(config, "expediteur_email", "moi@gmail.com")
    assert not verifier()["Expéditeur sur votre domaine"]
