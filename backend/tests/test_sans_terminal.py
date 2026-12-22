"""Tout ce qui se faisait au terminal : installation, réglages, sauvegarde, essai et simulation."""

import time

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app import double_facteur, main, reglages, stockage
from app.base import creer_moteur, creer_sessions, lire_adresse
from app.coffre import _cle_privee, cle_publique
from app.config import config
from tests.brevo import demarrer_brevo
from tests.conftest import URL
from tests.outils import dossier_avec_equipe, photo
from tests.test_infrastructure import objets, seau, serveur_s3  # noqa: F401 - fixtures partagées
from tests.test_scelle import controle
from tests.test_services import MDP, a, autorite, entrer, taches, tsa  # noqa: F401

CODE = "code-installation-test"
ADMIN = {"code": CODE, "nom": "Amine", "email": "amine@test.fr", "adresse_site": "https://scelle.onrender.com",
         "brevo_cle": "bonne-cle", "expediteur_email": "moi@test.fr"}


def lien(courriel: dict) -> str:
    return courriel["textContent"].split("#")[1].split()[0]


@pytest.fixture
def brevo(monkeypatch):
    recus = []
    serveur = demarrer_brevo(recus.append)
    monkeypatch.setattr(config, "brevo_adresse", f"http://127.0.0.1:{serveur.server_port}")
    yield recus
    serveur.shutdown()


# --- Installation ----------------------------------------------------------------

def test_installation_une_seule_fois(client, monkeypatch, brevo):
    assert client.get("/api/public/options").json()["installation"]
    assert client.post("/api/installation", json=ADMIN | {"code": "faux"}).status_code == 403
    monkeypatch.setattr(config, "code_installation", "")
    assert client.post("/api/installation", json=ADMIN | {"code": ""}).status_code == 403
    monkeypatch.setattr(config, "code_installation", CODE)
    sans_cle = {k: v for k, v in ADMIN.items() if k not in ("brevo_cle", "expediteur_email")}
    assert "clé API Brevo" in client.post("/api/installation", json=sans_cle).json()["detail"]
    refus = client.post("/api/installation", json=ADMIN | {"brevo_cle": "fausse"})
    assert refus.status_code == 502 and "rien n'a été créé" in refus.json()["detail"]
    assert client.get("/api/public/options").json()["installation"]

    assert client.post("/api/installation", json=ADMIN).json() == {"email": "amine@test.fr"}
    assert "compte d'éditeur" in brevo[0]["textContent"]
    assert brevo[0]["to"] == [{"email": "amine@test.fr"}]
    assert "https://scelle.onrender.com/bienvenue#" in brevo[0]["textContent"]
    assert entrer(client, "amine@test.fr").status_code == 401  # aucun mot de passe avant l'e-mail
    invitation = {"jeton": lien(brevo[0])}
    assert client.post("/api/auth/invitation", json=invitation).json()["role"] == "editeur"
    jeton = client.post("/api/auth/invitation/accepter", json=invitation | {"mot_de_passe": MDP}).json()["access_token"]
    moi = client.get("/api/moi", headers={"Authorization": f"Bearer {jeton}"}).json()
    assert (moi["role"], config.adresse_site) == ("editeur", "https://scelle.onrender.com")
    assert client.post("/api/auth/invitation", json=invitation).status_code == 410
    options = client.get("/api/public/options").json()
    assert not options["installation"] and options["compte_editeur"]
    # Une fois l'éditeur créé, le code d'installation ne crée plus aucun compte.
    assert "ne sert plus" in client.post("/api/installation", json=ADMIN | {"email": "x@test.fr"}).json()["detail"]


def test_site_ancien_recoit_son_editeur(client, a, base, brevo):
    """Un site installé avant la version 4.2 n'a que des administrateurs : l'éditeur s'ajoute une fois."""
    base("DELETE FROM utilisateurs WHERE role = 'editeur'")
    options = client.get("/api/public/options").json()
    assert not options["installation"] and not options["compte_editeur"]
    assert client.post("/api/installation", json=ADMIN).status_code == 201
    assert client.post("/api/installation", json=ADMIN | {"email": "y@test.fr"}).status_code == 409


def test_code_installation_non_devinable(client):
    essais = [client.post("/api/installation", json=ADMIN | {"code": str(i)}).status_code for i in range(11)]
    assert essais == [403] * 10 + [429]


def test_recuperer_lacces_editeur(client, a):
    """Le code d'installation ne débloque que l'éditeur. Un administrateur passe par l'éditeur."""
    admin, corps = a["editeur"], {"code": CODE, "email": "editeur@test.fr", "mot_de_passe": "nouveau-secret"}
    secret = admin("POST", "/moi/double-facteur", json={"mot_de_passe": MDP}).json()["secret"]
    admin("POST", "/moi/double-facteur/activer", json={"code": double_facteur.code(secret, int(time.time()) // 30)})
    assert client.post("/api/installation/recuperer", json=corps | {"code": "faux"}).status_code == 403
    assert client.post("/api/installation/recuperer", json=corps | {"email": "admin@test.fr"}).status_code == 404
    assert client.post("/api/installation/recuperer", json=corps).status_code == 200
    assert admin("GET", "/moi").status_code == 401
    assert "access_token" in entrer(client, "editeur@test.fr", "nouveau-secret").json()


def test_cle_de_signature_generee_par_lhebergeur(monkeypatch):
    assert _cle_privee("42" * 32).private_bytes_raw() == bytes.fromhex("42" * 32)  # anciennes clés
    monkeypatch.setattr(config, "cle_signature", "q8Zf+Render/genere/ce/type/de/valeur/en/base64=")
    assert len(cle_publique()) == 64


def test_configuration_incomplete_expliquee_dans_le_navigateur(base, monkeypatch):
    monkeypatch.setattr(config, "database_url", "")
    with TestClient(main.app) as client:
        page = client.get("/")
        assert page.status_code == 503 and "DATABASE_URL" in page.text
        assert client.get("/api/sante").json() == {"statut": "en attente"}
        assert client.get("/api/moi").status_code == 503
    monkeypatch.setattr(config, "database_url", "postgresql://x:secret@127.0.0.1:1/x")
    with TestClient(main.app) as client:
        page = client.get("/")
        assert "ne répond pas" in page.text and "secret" not in page.text


def test_autre_cle_de_chiffrement_expliquee(a, monkeypatch):
    """Un nouveau .env sur une ancienne base : une explication, pas « Server Error »."""
    a["admin"]("PUT", "/admin/reglages", json={"editeur": "Amine"})
    monkeypatch.setattr(config, "cle_chiffrement", "une-autre-cle")
    with TestClient(main.app) as client:
        page = client.get("/")
        assert page.status_code == 503 and "autre CLE_CHIFFREMENT" in page.text


# --- Réglages --------------------------------------------------------------------

def test_reglages_reserves_chiffres_et_gardes(client, a, base, moteur):
    assert a["avocat"]("GET", "/admin/reglages").status_code == 403
    vue = a["admin"]("PUT", "/admin/reglages", json={"brevo_cle": "bonne-cle", "editeur": "Amine"}).json()
    assert (vue["brevo_cle"], vue["editeur"]) == (True, "Amine")
    assert "bonne-cle" not in a["admin"]("GET", "/admin/reglages").text
    assert all(b"bonne-cle" not in v for v in base("SELECT valeur FROM reglages"))
    a["admin"]("PUT", "/admin/reglages", json={"editeur": "Autre"})
    config.brevo_cle = config.editeur = ""  # redémarrage du serveur
    with creer_sessions(moteur)() as db:
        reglages.charger(db)
    assert (config.brevo_cle, config.editeur) == ("bonne-cle", "Autre")
    assert client.get("/api/public/options").json()["editeur"]["nom"] == "Autre"


@pytest.mark.parametrize("faux", [
    {"tsa_url": "ftp://x"}, {"adresse_site": "scelle.fr"}, {"proxys_de_confiance": 9},
    {"tsa_certificats": "pas un certificat"}, {"expediteur_email": "x"}])
def test_reglage_refuse(a, faux):
    assert a["admin"]("PUT", "/admin/reglages", json=faux).status_code == 422


def test_courriels_par_brevo(client, a, brevo, taches, base):
    admin = a["admin"]
    essayer = lambda: admin("POST", "/admin/reglages/tester/courriels")  # noqa: E731
    assert essayer().status_code == 409
    admin("PUT", "/admin/reglages", json={"brevo_cle": "fausse", "expediteur_email": "moi@test.fr"})
    assert "clé Brevo est refusée" in essayer().json()["detail"]
    admin("PUT", "/admin/reglages", json={"brevo_cle": "bonne-cle", "expediteur_email": "autre@test.fr"})
    assert "sender not valid" in essayer().json()["detail"]
    admin("PUT", "/admin/reglages", json={"expediteur_email": "ip@test.fr"})
    assert "Authorized IPs" in essayer().json()["detail"] and "1.2.3.4" in essayer().json()["detail"]
    client.post("/api/auth/oubli", json={"email": "avocat@test.fr"})
    taches()
    assert admin("GET", "/admin/registre").json()["courriels"]["en_echec"] == 1
    admin("PUT", "/admin/reglages", json={"expediteur_email": "moi@test.fr"})
    assert essayer().status_code == 200 and brevo[0]["to"] == [{"email": "admin@test.fr"}]

    taches()
    assert brevo[1]["to"] == [{"email": "avocat@test.fr"}]  # parti dès que l'envoi remarche

    client.post("/api/auth/oubli", json={"email": "declarant@test.fr"})
    taches()
    assert "https://scelle.test/nouveau-mot-de-passe#" in brevo[2]["textContent"]
    assert base("SELECT count(*) FROM courriels WHERE envoye_le IS NULL") == [0]


def test_courriel_envoye_sans_attendre_la_minute(base, monkeypatch, brevo):
    for cle, valeur in {"taches_de_fond": True, "brevo_cle": "bonne-cle", "expediteur_email": "moi@test.fr"}.items():
        monkeypatch.setattr(config, cle, valeur)
    with TestClient(main.app) as client:
        time.sleep(1)  # premier tour terminé
        client.post("/api/auth/inscription", json={"nom": "L", "email": "l@test.fr", "mot_de_passe": MDP})
        limite = time.time() + 5
        while not brevo and time.time() < limite:
            time.sleep(0.1)
    assert brevo[0]["to"] == [{"email": "l@test.fr"}]


def test_horodatage_regle_dans_lapplication(a, autorite, tsa, monkeypatch):
    adresse = config.tsa_url
    monkeypatch.setattr(config, "tsa_racine", "")
    monkeypatch.setattr(config, "tsa_url", "")
    essayer = lambda: a["admin"]("POST", "/admin/reglages/tester/horodatage")  # noqa: E731
    assert essayer().status_code == 409
    a["admin"]("PUT", "/admin/reglages", json={"tsa_url": adresse})
    assert "ajoutez son certificat" in essayer().json()["detail"]  # autorité inconnue
    a["admin"]("PUT", "/admin/reglages", json={"tsa_certificats": autorite.racine.read_text()})
    assert "Autorite de test" in essayer().json()["message"]


def test_stockage_s3_regle_dans_lapplication(a, base, seau, taches, monkeypatch):
    monkeypatch.setattr(config, "s3_seau", "")
    dossier = dossier_avec_equipe(a)
    preuve = a["declarant"].deposer(dossier, photo()).json()["id"]
    contenu, admin = seau(), a["admin"]
    monkeypatch.setattr(config, "s3_seau", "")
    admin("PUT", "/admin/reglages", json={"s3_seau": "absent"})
    assert admin("POST", "/admin/reglages/tester/stockage").status_code == 502
    admin("PUT", "/admin/reglages", json={"s3_seau": "scelle"})
    assert admin("POST", "/admin/reglages/tester/stockage").status_code == 200
    assert objets(contenu) == []
    taches()  # les fichiers de la base sont déplacés sans commande
    assert len(objets(contenu)) == 1 and base("SELECT count(*) FROM morceaux") == [0]
    assert admin("PUT", "/admin/reglages", json={"s3_seau": ""}).status_code == 409
    assert a["declarant"]("GET", f"/dossiers/{dossier}/preuves/{preuve}/fichier").content == photo()
    assert stockage.actif()


def test_proxy_reconnaissable(a):
    vue = a["admin"].client.get("/api/admin/reglages", headers={
        "Authorization": f"Bearer {a['admin'].jeton}", "X-Forwarded-For": "1.1.1.1, 2.2.2.2"}).json()
    assert vue["relais"][1:] == ["2.2.2.2", "1.1.1.1"]


# --- Sauvegarde --------------------------------------------------------------------

def test_sauvegarder_controler_restaurer(a, tmp_path, monkeypatch):
    dossier = dossier_avec_equipe(a, "avocat")
    preuve = a["declarant"].deposer(dossier, photo(), description="a\tb\nc\\").json()
    admin = a["admin"]
    assert admin("POST", "/admin/sauvegarde", json={"mot_de_passe": "faux"}).status_code == 403
    reponse = admin("POST", "/admin/sauvegarde", json={"mot_de_passe": MDP})
    assert ".sauvegarde" in reponse.headers["content-disposition"]
    assert admin("GET", "/admin/registre").json()["derniere_sauvegarde"]

    def envoyer(donnees, chemin="/admin/sauvegarde/controle", **options):
        return admin("POST", chemin, files={"fichier": ("s", donnees)}, **options)

    vu = envoyer(reponse.content).json()
    assert (vu["dossiers"], vu["preuves"], vu["comptes"]) == (1, 1, 7)
    assert vu["entrees"] == controle(a)["total"]
    assert envoyer(reponse.content[:-5]).status_code == 422
    formulaire = {"code": CODE, "adresse_site": "https://nouveau.test"}
    assert envoyer(reponse.content, "/installation/restaurer", data=formulaire).status_code == 409

    # Sur un autre site, tout neuf
    nom, adresse = "scelle_tests_neuf", lire_adresse(URL)
    service = creer_moteur(adresse).execution_options(isolation_level="AUTOCOMMIT")
    with service.connect() as connexion:
        connexion.execute(text(f"DROP DATABASE IF EXISTS {nom} WITH (FORCE)"))
        connexion.execute(text(f"CREATE DATABASE {nom}"))
    monkeypatch.setattr(config, "database_url", adresse.set(database=nom).render_as_string(hide_password=False))
    with TestClient(main.app) as neuf:
        def restaurer(code):
            return neuf.post("/api/installation/restaurer", data=formulaire | {"code": code},
                             files={"fichier": ("s", reponse.content)})
        assert restaurer("faux").status_code == 403
        assert restaurer(CODE).json() == {"entrees": vu["entrees"], "fichiers": 1}
        assert restaurer(CODE).status_code == 409
        entetes = {"Authorization": f"Bearer {a['declarant'].jeton}"}
        relue = neuf.get(f"/api/dossiers/{dossier}/preuves/{preuve['id']}/fichier", headers=entetes)
        assert relue.content == photo() and config.adresse_site == "https://nouveau.test"
    with service.connect() as connexion:
        connexion.execute(text(f"DROP DATABASE {nom} WITH (FORCE)"))
    service.dispose()


# --- Essai sans compte ---------------------------------------------------------------

def essayer(client) -> dict:
    espace = client.post("/api/essai").json()

    def agir(role):
        entetes = {"Authorization": f"Bearer {next(p['jeton'] for p in espace if p['role'] == role)}"}
        return lambda methode, chemin, **o: client.request(methode, f"/api{chemin}", headers=entetes, **o)

    return {p["role"]: agir(p["role"]) for p in espace}


def test_essai_isole_des_vrais_comptes(client, a, base, monkeypatch):
    monkeypatch.setattr(config, "double_facteur_obligatoire", True)
    e, autre = essayer(client), essayer(client)
    [dossier] = e["declarant"]("GET", "/dossiers").json()
    assert dossier["preuves"] == 2 and len(e["avocat"]("GET", "/invitations").json()) == 1
    annuaire = e["declarant"]("GET", "/professionnels").json()
    assert sorted(p["role"] for p in annuaire) == ["association", "avocat", "commissaire"]
    chemin = f"/dossiers/{dossier['id']}"
    for etranger in (a["avocat"].id, autre["avocat"]("GET", "/moi").json()["id"]):
        assert e["declarant"]("POST", f"{chemin}/acces", json={"utilisateur_id": etranger}).status_code == 404
    monkeypatch.setattr(config, "double_facteur_obligatoire", False)
    assert "Sarah Morel" not in a["declarant"]("GET", "/professionnels").text
    assert len(a["admin"]("GET", "/admin/professionnels").json()) == 4
    etat = a["admin"]("GET", "/admin/registre").json()
    assert (etat["dossiers"], etat["essais"]) == (0, 2)
    assert autre["declarant"]("GET", chemin).status_code == 404
    for chemin_compte, corps in (("/moi/supprimer", {"mot_de_passe": "x"}), ("/moi/double-facteur", {"mot_de_passe": "x"})):
        assert e["declarant"]("POST", chemin_compte, json=corps).status_code == 403
    assert e["declarant"]("PATCH", "/moi", json={"courriels_actifs": True}).status_code == 403


def test_essai_limite_et_efface(client, a, base, taches, monkeypatch):
    from tests.outils import empreinte
    e = essayer(client)
    dossier = e["declarant"]("GET", "/dossiers").json()[0]["id"]
    gros = b"x" * (10 * 1024 * 1024 + 1)
    envoi = {"sha256": empreinte(gros), "cle_envoi": "00000000-0000-4000-8000-000000000001"}
    assert e["declarant"]("POST", f"/dossiers/{dossier}/preuves", data=envoi,
                          files={"fichier": ("g", gros)}).status_code == 413
    essayer(client)
    base("UPDATE utilisateurs SET essai_expire = now() - interval '1 minute' WHERE essai_id = "
         "(SELECT essai_id FROM utilisateurs WHERE essai_id IS NOT NULL LIMIT 1)")
    taches()
    assert base("SELECT count(DISTINCT essai_id) FROM utilisateurs") == [1]
    assert base("SELECT count(*) FROM dossiers") == [1] and base("SELECT count(*) FROM contenus") == [2]
    dernier = essayer(client)
    assert a["declarant"]("POST", "/essai/terminer").status_code == 403
    assert dernier["avocat"]("POST", "/essai/terminer").status_code == 204
    assert dernier["declarant"]("GET", "/moi").status_code == 401
    assert controle(a)["intact"]
    monkeypatch.setattr(config, "essai_actif", False)
    assert client.post("/api/essai").status_code == 403


# --- Simulation de fraude ---------------------------------------------------------------

def test_simulation_sans_toucher_au_registre(client, a, taches, tsa):
    simuler = lambda fraude: client.post(f"/api/public/simulation?fraude={fraude}")  # noqa: E731
    assert simuler("modifier").status_code == 409
    dossier = dossier_avec_equipe(a, "avocat")
    for _ in range(3):
        a["declarant"].deposer(dossier, photo())
    for fraude, motif in (("modifier", "modifié après sa signature"), ("recalculer", "lien avec l'entrée précédente"),
                          ("supprimer", "supprimée")):
        resultat = simuler(fraude).json()
        assert resultat["detectee"] and motif in str(resultat["anomalies"]), fraude
    # Sans témoin extérieur, le propriétaire du serveur peut tout refaire : on le dit.
    assert not simuler("proprietaire").json()["detectee"]
    taches()
    resultat = simuler("proprietaire").json()
    assert resultat["detectee"] and "Autorite de test" in str(resultat["anomalies"])
    assert controle(a)["intact"]


def test_adresse_apprise_du_navigateur(client, monkeypatch):
    """Sans adresse réglée, aucun lien ne pointe vers une adresse de développement."""
    monkeypatch.setattr(config, "adresse_site", "")
    client.get("/api/sante")  # une sonde de l'hébergeur n'envoie pas d'Origin
    assert config.adresse_site == ""
    client.get("/api/public/options", headers={"Origin": "javascript:alert(1)"})
    assert config.adresse_site == ""
    client.get("/api/public/options", headers={"Origin": "https://scelle.tn"})
    assert config.adresse_site == "https://scelle.tn"
