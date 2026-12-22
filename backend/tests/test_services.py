"""Comptes, e-mails, notifications, horodatage, signature externe et grands fichiers."""

import io
import re
import subprocess
import time
import zipfile
from datetime import timedelta
from email import message_from_string, policy
from uuid import UUID, uuid4

import pytest
from sqlalchemy import text

from app import contenus, double_facteur, horodatage
from app.base import creer_moteur, creer_sessions, migrer
from app.coffre import chiffrer
from app.config import config
from app.horloge import aujourd_hui
from app.taches import executer
from tests.autorite import Autorite
from tests.conftest import URL
from tests.facteur import demarrer_facteur
from tests.outils import acteurs, dossier_avec_equipe, empreinte, photo

MDP = "motdepasse1"


@pytest.fixture
def a(client, moteur):
    return acteurs(client, moteur)


@pytest.fixture
def taches(moteur):
    return lambda: executer(creer_sessions(moteur))


@pytest.fixture(scope="session")
def autorite(tmp_path_factory):
    return Autorite(tmp_path_factory.mktemp("tsa"))


@pytest.fixture
def tsa(autorite, monkeypatch):
    monkeypatch.setattr(config, "tsa_url", autorite.demarrer())
    monkeypatch.setattr(config, "tsa_racine", str(autorite.racine))
    yield autorite
    autorite.serveur.shutdown()


@pytest.fixture
def boite(monkeypatch):
    recus = []
    serveur = demarrer_facteur(lambda brut: recus.append(message_from_string(brut, policy=policy.default)))
    monkeypatch.setattr(config, "smtp_hote", "127.0.0.1")
    monkeypatch.setattr(config, "smtp_port", serveur.server_address[1])
    monkeypatch.setattr(config, "smtp_expediteur", "ne-pas-repondre@scelle.test")
    yield recus
    serveur.shutdown()
    serveur.server_close()


def entrer(client, email="declarant@test.fr", mot_de_passe=MDP, **champs):
    return client.post("/api/auth/connexion", data={"username": email, "password": mot_de_passe} | champs)


# --- Comptes -----------------------------------------------------------------

def test_mot_de_passe_oublie(client, a, boite, taches):
    for email in ("declarant@test.fr", "inconnu@test.fr"):
        assert client.post("/api/auth/oubli", json={"email": email}).status_code == 202
    taches()
    [courriel] = boite
    assert "Scellé" not in courriel["Subject"]
    jeton = re.search(r"#([\w-]+)", courriel.get_content())[1]
    demande = {"jeton": jeton, "mot_de_passe": "nouveau-secret"}
    assert client.post("/api/auth/nouveau-mot-de-passe", json=demande).status_code == 200
    assert client.post("/api/auth/nouveau-mot-de-passe", json=demande).status_code == 410
    assert entrer(client).status_code == 401
    assert entrer(client, mot_de_passe="nouveau-secret").status_code == 200
    assert a["declarant"]("GET", "/moi").status_code == 401  # ancienne session fermée


def test_lien_expire(client, a, base, boite, taches):
    client.post("/api/auth/oubli", json={"email": "declarant@test.fr"})
    taches()
    jeton = re.search(r"#([\w-]+)", boite[0].get_content())[1]
    base("UPDATE liens_mot_de_passe SET expire_le = now() - interval '1 second'")
    demande = {"jeton": jeton, "mot_de_passe": "nouveau-secret"}
    assert client.post("/api/auth/nouveau-mot-de-passe", json=demande).status_code == 410


def test_changer_son_mot_de_passe(client, a):
    d, corps = a["declarant"], {"actuel": "faux", "mot_de_passe": "nouveau-secret"}
    assert d("POST", "/moi/mot-de-passe", json=corps).status_code == 403
    jeton = d("POST", "/moi/mot-de-passe", json=corps | {"actuel": MDP}).json()["access_token"]
    assert d("GET", "/moi").status_code == 401
    d.jeton = jeton
    assert d("GET", "/moi").status_code == 200


def test_double_authentification(client, a):
    d = a["declarant"]
    assert d("POST", "/moi/double-facteur", json={"mot_de_passe": "faux"}).status_code == 403
    secret = d("POST", "/moi/double-facteur", json={"mot_de_passe": MDP}).json()["secret"]
    assert "access_token" in entrer(client).json()  # pas encore activée
    pas = int(time.time()) // 30
    code = double_facteur.code(secret, pas)
    secours = d("POST", "/moi/double-facteur/activer", json={"code": code}).json()["codes_secours"]
    assert len(secours) == 8

    assert entrer(client).json() == {"double_facteur": True}
    assert entrer(client, code=code).status_code == 401  # déjà utilisé
    assert entrer(client, code=double_facteur.code(secret, pas + 1)).status_code == 200
    assert entrer(client, code=secours[0]).status_code == 200
    assert entrer(client, code=secours[0]).status_code == 401
    assert d("GET", "/moi").json()["codes_restants"] == 7
    assert d("POST", "/moi/double-facteur/retirer", json={"mot_de_passe": MDP}).status_code == 204
    assert "access_token" in entrer(client).json()


def test_code_a_six_chiffres_bloque_apres_cinq_essais(client, a, base):
    d = a["declarant"]
    secret = d("POST", "/moi/double-facteur", json={"mot_de_passe": MDP}).json()["secret"]
    d("POST", "/moi/double-facteur/activer", json={"code": double_facteur.code(secret, int(time.time()) // 30)})
    assert [entrer(client, code="abcdef").status_code for _ in range(6)] == [401] * 5 + [429]


def test_professionnel_invite_par_ladministrateur(client, a, boite):
    """Seul l'administrateur ouvre un compte professionnel ; la personne choisit son mot de passe."""
    lea = {"nom": "Léa Roy", "email": "lea@test.fr", "role": "avocat", "organisation": "Cabinet Roy", "ville": "Lille"}
    assert client.post("/api/auth/demande-professionnelle", json=lea).status_code in (404, 405)
    assert a["avocat"]("POST", "/admin/professionnels", json=lea).status_code == 403
    assert a["admin"]("POST", "/admin/professionnels", json=lea).status_code == 201
    assert boite[0]["To"] == "lea@test.fr" and "compte d'avocat" in boite[0].get_content()
    [fiche] = [p for p in a["admin"]("GET", "/admin/professionnels").json() if p["nom"] == "Léa Roy"]
    assert fiche["invitation"]
    assert a["admin"]("POST", f"/admin/professionnels/{fiche['id']}/invitation").status_code == 202
    assert len(boite) == 2

    jeton = re.search(r"#([\w-]+)", boite[1].get_content())[1]
    assert client.post("/api/auth/invitation/accepter", json={"jeton": jeton, "mot_de_passe": MDP}).status_code == 200
    assert entrer(client, "lea@test.fr").status_code == 200
    assert a["admin"]("POST", f"/admin/professionnels/{fiche['id']}/invitation").status_code == 409


def test_suppression_du_compte(a, base):
    dossier = dossier_avec_equipe(a, "avocat", "commissaire")
    d = a["declarant"]
    preuve = d.deposer(dossier, photo()).json()["id"]
    d("POST", f"/dossiers/{dossier}/messages/piece", files={"fichier": ("bail.pdf", b"%PDF", "x/y")})
    corps = {"titre": "C", "observations": "O", "preuves": [preuve]}
    [c] = a["commissaire"]("POST", f"/dossiers/{dossier}/constats", json=corps).json()["constats"]
    a["commissaire"]("POST", f"/dossiers/{dossier}/constats/{c['id']}/preparer")
    assert a["avocat"]("POST", "/moi/supprimer", json={"mot_de_passe": MDP}).status_code == 403
    assert d("POST", "/moi/supprimer", json={"mot_de_passe": MDP}).status_code == 204
    for table in ("dossiers", "contenus", "morceaux", "scelles", "messages", "notifications"):
        assert base(f"SELECT count(*) FROM {table}") == [0], table
    assert d("GET", "/moi").status_code == 401
    assert a["admin"]("POST", "/admin/registre/controle").json()["intact"]


# --- Notifications et e-mails ------------------------------------------------

def test_notifications_et_courriel_discret(a, boite, taches):
    a["avocat"]("PATCH", "/moi", json={"courriels_actifs": True})
    dossier = dossier_avec_equipe(a)
    a["declarant"]("POST", f"/dossiers/{dossier}/acces", json={"utilisateur_id": a["avocat"].id})
    vue = a["avocat"]("GET", "/notifications").json()
    # Invité mais pas encore membre : le titre du dossier ne doit pas apparaître.
    assert vue["non_lues"] == 1 and vue["notifications"][0]["dossier"] is None
    a["avocat"]("POST", f"/invitations/{dossier}", json={"decision": "accepter"})
    a["avocat"]("POST", "/notifications/lues", json={})
    for _ in range(3):
        a["declarant"].deposer(dossier, photo())
    vue = a["avocat"]("GET", "/notifications").json()
    assert vue["non_lues"] == 1 and vue["notifications"][0]["dossier"] == "Humidité"
    taches()
    assert len(boite) == 2  # la demande, puis un seul avis pour trois preuves
    for courriel in boite:
        contenu = courriel["Subject"] + courriel.get_content()
        assert not re.search("Humidité|Declarant|preuve|avocat", contenu)


def test_message_prive_notifie_seulement_son_destinataire(a):
    dossier = dossier_avec_equipe(a, "avocat", "association")
    for qui in ("avocat", "association"):
        a[qui]("POST", "/notifications/lues", json={"dossier_id": dossier})
    a["declarant"]("POST", f"/dossiers/{dossier}/messages", json={"texte": "x", "canal": a["avocat"].id})
    assert a["avocat"]("GET", "/notifications").json()["non_lues"] == 1
    assert a["association"]("GET", "/notifications").json()["non_lues"] == 0


def test_rappels_sans_doublon(a, base, taches):
    dossier = dossier_avec_equipe(a, "association")
    date = (aujourd_hui() + timedelta(days=6)).isoformat()
    a["association"]("POST", f"/dossiers/{dossier}/echeances", json={"libelle": "Plainte", "date": date})

    def rappels():
        return [n for n in a["declarant"]("GET", "/notifications").json()["notifications"]
                if n["type"] == "echeance"]

    taches(), taches()
    assert len(rappels()) == 1
    a["declarant"]("POST", "/notifications/lues", json={})
    taches()
    assert len(rappels()) == 1
    base(f"UPDATE echeances SET date = '{aujourd_hui() + timedelta(days=3)}'")
    taches()
    assert len(rappels()) == 2


def test_courriel_garde_si_la_messagerie_est_en_panne(client, a, base, monkeypatch, taches):
    monkeypatch.setattr(config, "smtp_hote", "127.0.0.1")
    monkeypatch.setattr(config, "smtp_port", 1)
    client.post("/api/auth/oubli", json={"email": "declarant@test.fr"})
    taches()
    assert base("SELECT essais FROM courriels WHERE envoye_le IS NULL") == [1]


# --- Grands fichiers et pièces jointes ---------------------------------------

def test_grand_fichier_chiffre_par_blocs(a, base, monkeypatch):
    monkeypatch.setattr(contenus, "BLOC", 1000)
    dossier, donnees = dossier_avec_equipe(a), bytes(range(256)) * 20
    preuve = a["declarant"].deposer(dossier, donnees).json()
    chemin = f"/dossiers/{dossier}/preuves/{preuve['id']}/fichier"
    assert base("SELECT count(*) FROM morceaux") == [6]
    reponse = a["declarant"]("GET", chemin)
    assert reponse.content == donnees and reponse.headers["content-length"] == str(len(donnees))
    for fraude in ("UPDATE morceaux SET rang = CASE rang WHEN 1 THEN 102 WHEN 2 THEN 1 END WHERE rang IN (1, 2);"
                   "UPDATE morceaux SET rang = 2 WHERE rang = 102",
                   "DELETE FROM morceaux WHERE rang = 5"):
        base(fraude)
        assert a["declarant"]("GET", chemin).status_code == 409


def test_fichier_trop_grand(a, monkeypatch):
    monkeypatch.setattr(config, "taille_max_mo", 0)
    assert a["declarant"].deposer(dossier_avec_equipe(a), photo()).status_code == 413


def test_piece_jointe_privee(a):
    dossier = dossier_avec_equipe(a, "avocat", "association")
    chemin = f"/dossiers/{dossier}/messages"
    envoye = a["declarant"]("POST", f"{chemin}/piece", data={"canal": a["avocat"].id, "texte": "Le bail"},
                            files={"fichier": ("bail été.pdf", b"%PDF-1.4", "application/pdf")}).json()
    assert envoye["piece"] == {"nom": "bail été.pdf", "taille": 8}
    piece = f"{chemin}/{envoye['id']}/piece"
    assert a["avocat"]("GET", piece).content == b"%PDF-1.4"
    assert a["association"]("GET", piece).status_code == 403
    assert a["intrus"]("GET", piece).status_code == 404


# --- Horodatage --------------------------------------------------------------

def test_horodatage_par_un_tiers(client, a, tsa, taches, tmp_path):
    dossier = dossier_avec_equipe(a)
    preuve = a["declarant"].deposer(dossier, photo()).json()
    public = f"/api/public/scelles/{preuve['scelle']['code']}"
    assert client.get(public).json()["horodatage"] is None
    taches(), taches()
    assert client.get(public).json()["horodatage"]["autorite"] == "Autorite de test"
    avant = tsa.demandes
    a["declarant"]("GET", f"/dossiers/{dossier}/preuves/{preuve['id']}/fichier")
    taches()
    assert tsa.demandes == avant  # une simple consultation n'appelle pas le tiers
    a["declarant"].deposer(dossier, photo((9, 9, 9)))
    taches()
    assert tsa.demandes == avant + 1
    assert a["admin"]("POST", "/admin/registre/controle").json()["horodatages"] == 2

    archive = zipfile.ZipFile(io.BytesIO(a["declarant"]("GET", f"/dossiers/{dossier}/export").content))
    archive.extractall(tmp_path)
    for jeton in (tmp_path / "horodatages").glob("*.tsr"):  # contrôle indépendant, avec openssl
        resultat = subprocess.run(["openssl", "ts", "-verify", "-in", jeton, "-data",
                                   jeton.with_suffix(".bin"), "-CAfile", tsa.racine],
                                  capture_output=True, text=True)
        assert "Verification: OK" in resultat.stdout + resultat.stderr


def test_registre_entierement_refait_avec_la_cle(client, a, base, tsa, taches):
    """Le propriétaire du serveur a toutes les clés. Seul le tiers révèle la réécriture."""
    dossier = dossier_avec_equipe(a)
    preuve = a["declarant"].deposer(dossier, photo()).json()
    taches()
    from app.coffre import signer
    from app.registre import calculer_empreinte
    [ligne] = base("SELECT json_build_object('numero', numero, 'date', '2020-01-01T00:00:00.000000Z', 'action',"
                   " action, 'dossier', dossier, 'objet', objet, 'acteur', acteur, 'sha256', sha256,"
                   " 'precedent', precedent) FROM registre WHERE numero = 2")
    fausse = calculer_empreinte(ligne)
    base(f"UPDATE registre SET date = '2020-01-01T00:00:00Z', empreinte = '{fausse}',"
         f" signature = '{signer(bytes.fromhex(fausse))}' WHERE numero = 2", sans_protection=True)
    resultat = a["admin"]("POST", "/admin/registre/controle").json()
    assert [x["motif"] for x in resultat["anomalies"]] == [
        "L'entrée horodatée par le tiers a été modifiée ou supprimée"]
    attestation = client.get(f"/api/public/scelles/{preuve['scelle']['code']}").json()
    assert attestation["registre_fiable"] and attestation["horodatage"] is None


def test_jeton_dune_autre_autorite_refuse(tsa, tmp_path, monkeypatch):
    jeton, _ = horodatage.demander(b"donnees")
    with pytest.raises(horodatage.HorodatageImpossible):
        horodatage.controler(jeton, b"autres donnees")
    monkeypatch.setattr(config, "tsa_racine", str(Autorite(tmp_path).racine))
    with pytest.raises(horodatage.HorodatageImpossible):
        horodatage.controler(jeton, b"donnees")


# --- Signature externe -------------------------------------------------------

def signer_pdf(autorite: Autorite, document: bytes, nom: str = "Me Commissaire Dupré") -> bytes:
    from pyhanko.pdf_utils.incremental_writer import IncrementalPdfFileWriter
    from pyhanko.sign import signers
    certificat = signers.SimpleSigner.load(*autorite.certificat(nom))
    return signers.sign_pdf(IncrementalPdfFileWriter(io.BytesIO(document)),
                            signers.PdfSignatureMetadata(field_name="Signature1"), signer=certificat).getvalue()


def ajouter_apres_signature(document: bytes) -> bytes:
    from pyhanko.pdf_utils import generic
    from pyhanko.pdf_utils.incremental_writer import IncrementalPdfFileWriter
    redacteur = IncrementalPdfFileWriter(io.BytesIO(document))
    page = redacteur.root["/Pages"]["/Kids"][0]
    page["/Rotate"] = generic.NumberObject(90)
    redacteur.mark_update(redacteur.root["/Pages"]["/Kids"].raw_get(0))
    sortie = io.BytesIO()
    redacteur.write(sortie)
    return sortie.getvalue()


def test_constat_signe_avec_son_propre_certificat(client, a, base, autorite, monkeypatch, tmp_path):
    dossier = dossier_avec_equipe(a, "commissaire")
    preuve = a["declarant"].deposer(dossier, photo()).json()["id"]
    c, corps = a["commissaire"], {"titre": "C", "observations": "O", "preuves": [preuve]}
    identifiant = c("POST", f"/dossiers/{dossier}/constats", json=corps).json()["constats"][0]["id"]
    chemin = f"/dossiers/{dossier}/constats/{identifiant}"

    def importer(document):
        return c("POST", f"{chemin}/importer", files={"fichier": ("signe.pdf", document, "application/pdf")})

    assert importer(b"%PDF").status_code == 409
    assert c("POST", f"{chemin}/preparer").json()["constats"][0]["a_signer"]
    ancien = c("GET", f"{chemin}/a-signer").content
    c("PUT", chemin, json=corps | {"observations": "Corrigé"})  # annule la préparation
    assert c("GET", f"{chemin}/a-signer").status_code == 409
    c("POST", f"{chemin}/preparer")
    prepare = c("GET", f"{chemin}/a-signer").content
    signe = signer_pdf(autorite, prepare)

    assert "aucune signature" in importer(prepare).json()["detail"]
    assert "pas celui préparé" in importer(signer_pdf(autorite, ancien)).json()["detail"]
    altere = bytearray(signe)
    altere[-400] ^= 1
    assert importer(bytes(altere)).status_code == 422
    assert "modifié après" in importer(ajouter_apres_signature(signe)).json()["detail"]
    assert "au nom de « Jean Martin »" in importer(signer_pdf(autorite, prepare, "Jean Martin")).json()["detail"]
    monkeypatch.setattr(config, "signature_racines", str(Autorite(tmp_path).racine))
    assert "pas reconnue" in importer(signe).json()["detail"]
    monkeypatch.setattr(config, "signature_racines", str(autorite.racine))
    [final] = importer(signe).json()["constats"]
    assert (final["signature_reconnue"], final["signature_autorite"]) == (True, "Racine de test")
    assert final["signataire"] == "Me Commissaire Dupré" and final["scelle"]["code"]
    assert a["declarant"]("GET", f"{chemin}/pdf").content == signe
    assert client.get(f"/api/public/empreintes/{empreinte(signe)}").json()["type"] == "constat"
    assert base("SELECT count(*) FROM contenus") == [2]  # la preuve et le PDF signé


# --- Délais, synthèse et corrections -----------------------------------------

@pytest.mark.parametrize(("regle", "depart", "attendue"), [
    ("appel_contentieux", "2026-11-19", "2026-12-21"),
    ("pourvoi", "2026-11-25", "2027-01-25"),
    ("opposition", "2026-01-31", "2026-03-02"),
    ("plainte_delit", "2020-05-06", "2026-05-05"),
    ("injure_diffamation", "2026-11-30", "2027-02-27"),
    ("prudhommes_rupture", "2024-02-29", "2025-02-27"),
])
def test_delais_publics(client, regle, depart, attendue):
    reponse = client.post("/api/public/delais", json={"regle": regle, "depart": depart}).json()
    assert reponse["date"] == attendue
    assert client.post("/api/public/delais", json={"regle": "x", "depart": depart}).status_code == 422


def test_synthese_et_registre_complet(a):
    from pypdf import PdfReader
    dossier = dossier_avec_equipe(a, "avocat")
    d = a["declarant"]
    fait = d("POST", f"/dossiers/{dossier}/faits", json={"date": "2026-11-02", "texte": "Fuite <i>d'eau</i>"}).json()
    preuve = d.deposer(dossier, photo(), fait_id=fait["faits"][0]["id"], position="45.75, 4.85",
                       directe="true").json()
    assert preuve["directe"] and preuve["origine"] == "position de l'appareil 45.75, 4.85"
    d("PUT", f"/dossiers/{dossier}/preuves/{preuve['id']}", json={"description": "Sol"})
    d("PUT", f"/dossiers/{dossier}", json={"titre": "Nouveau titre", "nature": "logement"})
    pdf = PdfReader(io.BytesIO(a["avocat"]("GET", f"/dossiers/{dossier}/synthese").content))
    texte = "".join(page.extract_text() for page in pdf.pages)
    for attendu in ("Nouveau titre", "Fuite <i>d'eau</i>", "Pièce 1", preuve["scelle"]["code"]):
        assert attendu in texte
    assert a["avocat"]("PUT", f"/dossiers/{dossier}", json={"titre": "x", "nature": "autre"}).status_code == 403
    actions = {e["action"] for e in d("GET", f"/dossiers/{dossier}/registre").json()["entrees"]}
    assert {"Fait ajouté", "Description de preuve corrigée"} <= actions


# --- Passage de la version 1 à la version 2 ----------------------------------

def test_base_de_la_version_1_conservee():
    """Crée une base v1 remplie, la met à jour, puis relit son fichier."""
    from alembic import command
    from alembic.config import Config
    from app.base import MIGRATIONS, lire_adresse
    url = lire_adresse(URL)
    admin = creer_moteur(url)
    nom = "scelle_tests_v1"
    with admin.connect().execution_options(isolation_level="AUTOCOMMIT") as connexion:
        connexion.execute(text(f"DROP DATABASE IF EXISTS {nom} WITH (FORCE)"))
        connexion.execute(text(f"CREATE DATABASE {nom}"))
    moteur = creer_moteur(url.set(database=nom))
    configuration = Config()
    configuration.set_main_option("script_location", str(MIGRATIONS))
    cle: UUID = uuid4()
    with moteur.begin() as connexion:
        configuration.attributes["connexion"] = connexion
        command.upgrade(configuration, "0001")
        connexion.execute(text("INSERT INTO contenus VALUES (:id, :d)"),
                          {"id": cle, "d": chiffrer(b"preuve v1", cle.bytes)})
    migrer(moteur)
    with creer_sessions(moteur)() as db:
        assert contenus.ouvrir(db, cle, empreinte(b"preuve v1")).read() == b"preuve v1"
    moteur.dispose()
    with admin.connect().execution_options(isolation_level="AUTOCOMMIT") as connexion:
        connexion.execute(text(f"DROP DATABASE {nom}"))
    admin.dispose()
