import io
import json
import subprocess
import sys
import zipfile
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from PIL import Image
from pypdf import PdfReader
from sqlalchemy.exc import DBAPIError
from starlette.websockets import WebSocketDisconnect

from app.config import config
from app.images import origine, vignette
from app.tables import Table
from tests.outils import acteurs, dossier_avec_equipe, empreinte, photo


@pytest.fixture
def a(client, moteur):
    return acteurs(client, moteur)


def controle(a, attendu=None):
    return a["admin"]("POST", "/admin/registre/controle", json=attendu).json()


# --- Scellement et vérification ----------------------------------------------

def test_un_seul_pixel_modifie_est_detecte(client, a):
    dossier, original = dossier_avec_equipe(a), photo()
    preuve = a["declarant"].deposer(dossier, original).json()
    faux = photo(pixel=(121, 130, 110))
    assert len(original) and empreinte(faux) != empreinte(original)

    trouve = client.get(f"/api/public/empreintes/{empreinte(original)}").json()
    assert trouve["code"] == preuve["scelle"]["code"] and trouve["registre_fiable"]
    assert client.get(f"/api/public/empreintes/{empreinte(faux)}").status_code == 404
    code = preuve["scelle"]["code"].lower().replace("-", " ")
    attestation = client.get(f"/api/public/scelles/{code}").json()
    assert attestation["sha256"] == empreinte(original)
    assert set(attestation) == {"code", "type", "sha256", "taille", "date", "numero", "registre_fiable",
                                "horodatage"}


def test_fichier_altere_pendant_lenvoi(a):
    dossier = dossier_avec_equipe(a)
    assert a["declarant"].deposer(dossier, photo(), sha256="0" * 64).status_code == 422
    assert a["declarant"].deposer(dossier, b"").status_code == 422


def test_envoi_repete_sans_doublon(a):
    dossier, cle = dossier_avec_equipe(a), str(uuid4())
    codes = {a["declarant"].deposer(dossier, photo(), cle_envoi=cle).json()["scelle"]["code"]
             for _ in range(3)}
    assert len(codes) == 1
    assert len(a["declarant"]("GET", f"/dossiers/{dossier}").json()["preuves"]) == 1


def test_fichier_rendu_a_lidentique_et_lecture_tracee(a):
    dossier, donnees = dossier_avec_equipe(a, "avocat"), photo()
    preuve = a["declarant"].deposer(dossier, donnees, nom="été & mur.png").json()
    reponse = a["avocat"]("GET", f"/dossiers/{dossier}/preuves/{preuve['id']}/fichier")
    assert reponse.content == donnees and "attachment" in reponse.headers["content-disposition"]
    derniere = a["declarant"]("GET", f"/dossiers/{dossier}/registre").json()["entrees"][0]
    assert (derniere["action"], derniere["acteur"]) == ("Preuve consultée", "Avocat")


def test_type_dangereux_jamais_affiche(a):
    dossier = dossier_avec_equipe(a)
    reponse = a["declarant"]("POST", f"/dossiers/{dossier}/preuves", files={
        "fichier": ("x.html", b"<script>", "text/html")},
        data={"sha256": empreinte(b"<script>"), "cle_envoi": str(uuid4())})
    assert reponse.json()["type_mime"] == "application/octet-stream"


# --- Registre ----------------------------------------------------------------

def test_postgresql_refuse_de_modifier_le_registre(a, base):
    dossier_avec_equipe(a)
    for requete in ("UPDATE registre SET action = 'x'", "DELETE FROM registre", "TRUNCATE registre"):
        with pytest.raises(DBAPIError, match="ne se modifie pas"):
            base(requete)


@pytest.mark.parametrize(("fraude", "motif"), [
    ("UPDATE registre SET sha256 = repeat('f', 64) WHERE numero = 2", "modifié"),
    ("UPDATE registre SET date = date - interval '1 day' WHERE numero = 2", "modifié"),
    ("UPDATE registre SET acteur = NULL WHERE numero = 1", "modifié"),
    ("DELETE FROM registre WHERE numero = 2", "supprimée"),
    ("UPDATE scelles SET sha256 = repeat('a', 64) WHERE entree = 2", "ne correspond pas"),
])
def test_fraude_dans_la_base_detectee(a, base, fraude, motif):
    dossier = dossier_avec_equipe(a)
    for couleur in (10, 20):
        a["declarant"].deposer(dossier, photo((couleur, 0, 0)))
    assert controle(a) == {"total": 3, "intact": True, "horodatages": 0, "anomalies": []}
    base(fraude, sans_protection=True)
    resultat = controle(a)
    assert not resultat["intact"] and any(motif in x["motif"] for x in resultat["anomalies"])


def test_recalculer_lempreinte_sans_la_cle_ne_suffit_pas(a, base):
    """Le fraudeur connaît l'algorithme et refait l'empreinte, mais ne peut pas la signer."""
    dossier = dossier_avec_equipe(a)
    a["declarant"].deposer(dossier, photo())
    from app.registre import calculer_empreinte
    [ligne] = base("SELECT json_build_object('numero', numero, 'date', to_char(date AT TIME ZONE 'UTC',"
                   " 'YYYY-MM-DD\"T\"HH24:MI:SS.US\"Z\"'), 'action', action, 'dossier', dossier, 'objet',"
                   " objet, 'acteur', acteur, 'sha256', sha256, 'precedent', precedent) FROM registre"
                   " WHERE numero = 2")
    [vraie] = base("SELECT empreinte FROM registre WHERE numero = 2")
    assert calculer_empreinte(ligne) == vraie  # la formule publique redonne bien l'empreinte
    fausse = calculer_empreinte(ligne | {"sha256": "f" * 64})
    base(f"UPDATE registre SET sha256 = '{'f' * 64}', empreinte = '{fausse}' WHERE numero = 2",
         sans_protection=True)
    assert "modifié" in controle(a)["anomalies"][0]["motif"]


def test_fin_du_registre_effacee(a, base):
    """Seul le point de contrôle gardé hors de la base révèle cette fraude."""
    dossier = dossier_avec_equipe(a)
    a["declarant"].deposer(dossier, photo())
    point = a["admin"]("GET", "/admin/registre").json()["point_de_controle"]
    point = {"numero": point["numero"], "empreinte": point["empreinte"]}
    assert controle(a, point)["intact"]
    base("DELETE FROM preuves; DELETE FROM scelles; DELETE FROM registre WHERE numero = 2",
         sans_protection=True)
    assert controle(a)["intact"]
    assert "point de contrôle" in controle(a, point)["anomalies"][0]["motif"]


def test_depots_simultanes_gardent_une_chaine_continue(a, base):
    dossiers = [dossier_avec_equipe(a) for _ in range(4)]
    with ThreadPoolExecutor(8) as groupe:
        codes = list(groupe.map(lambda i: a["declarant"].deposer(
            dossiers[i % 4], photo((i, 0, 0))).status_code, range(24)))
    assert codes == [201] * 24
    assert controle(a) == {"total": 28, "intact": True, "horodatages": 0, "anomalies": []}


def test_contenus_et_textes_chiffres_dans_la_base(a, base):
    dossier = dossier_avec_equipe(a)
    a["declarant"].deposer(dossier, photo(), description="Confidentiel")
    a["declarant"]("POST", f"/dossiers/{dossier}/messages", json={"texte": "Confidentiel"})
    for requete in ("SELECT description FROM dossiers", "SELECT description FROM preuves",
                    "SELECT texte FROM messages", "SELECT donnees FROM morceaux"):
        for valeur in base(requete):
            assert b"Secret" not in valeur and b"Confidentiel" not in valeur and b"PNG" not in valeur


def test_fichiers_echanges_dans_la_base(a, base):
    dossier = dossier_avec_equipe(a)
    p1 = a["declarant"].deposer(dossier, photo((1, 0, 0))).json()
    p2 = a["declarant"].deposer(dossier, photo((2, 0, 0))).json()
    chemin = f"/dossiers/{dossier}/preuves/{p1['id']}/fichier"
    base(f"UPDATE preuves SET contenu_id = (SELECT contenu_id FROM preuves WHERE id = '{p2['id']}')"
         f" WHERE id = '{p1['id']}'")
    assert "scellé" in a["declarant"]("GET", chemin).json()["detail"]
    base("UPDATE morceaux SET donnees = (SELECT donnees FROM morceaux LIMIT 1)")
    assert 409 in {a["declarant"]("GET", f"/dossiers/{dossier}/preuves/{p['id']}/fichier").status_code
                   for p in (p1, p2)}


# --- Droits ------------------------------------------------------------------

def test_cloisonnement(a):
    dossier = dossier_avec_equipe(a)
    preuve = a["declarant"].deposer(dossier, photo()).json()["id"]
    for qui in ("intrus", "admin", "avocat"):
        for methode, suite in [("GET", ""), ("DELETE", ""), ("GET", "/messages"), ("GET", "/registre"),
                               ("GET", "/export"), ("GET", f"/preuves/{preuve}/fichier")]:
            assert a[qui](methode, f"/dossiers/{dossier}{suite}").status_code == 404
    assert a["avocat"]("GET", "/admin/registre").status_code == 403
    assert a["avocat"]("POST", "/dossiers", json={"titre": "x", "nature": "autre"}).status_code == 403
    assert a["declarant"].client.get("/api/dossiers").status_code == 401


def test_invitation_acceptation_et_retrait(a):
    d, avocat = a["declarant"], a["avocat"]
    dossier = dossier_avec_equipe(a)
    d("POST", f"/dossiers/{dossier}/acces", json={"utilisateur_id": avocat.id})
    [invitation] = avocat("GET", "/invitations").json()
    assert set(invitation) == {"dossier_id", "declarant", "nature", "date"}
    assert avocat("GET", f"/dossiers/{dossier}").status_code == 404
    avocat("POST", f"/invitations/{dossier}", json={"decision": "accepter"})
    assert avocat("GET", f"/dossiers/{dossier}").status_code == 200
    d("PATCH", f"/dossiers/{dossier}/acces/{avocat.id}", json={"decision": "revoquer"})
    assert avocat("GET", f"/dossiers/{dossier}").status_code == 404
    actions = [e["action"] for e in d("GET", f"/dossiers/{dossier}/registre").json()["entrees"]]
    assert actions == ["Accès retiré", "Accès ouvert", "Dossier créé"]


def test_lassociation_propose_mais_le_declarant_decide(a):
    dossier = dossier_avec_equipe(a, "association")
    chemin = f"/dossiers/{dossier}/acces"
    a["association"]("POST", chemin, json={"utilisateur_id": a["avocat"].id})
    assert a["avocat"]("GET", "/invitations").json() == []
    assert a["association"]("PATCH", f"{chemin}/{a['avocat'].id}",
                            json={"decision": "accepter"}).status_code == 403
    a["declarant"]("PATCH", f"{chemin}/{a['avocat'].id}", json={"decision": "accepter"})
    assert len(a["avocat"]("GET", "/invitations").json()) == 1


def test_messages_prives(a):
    dossier = dossier_avec_equipe(a, "association", "avocat")
    chemin = f"/dossiers/{dossier}/messages"
    avocat = a["avocat"]
    a["declarant"]("POST", chemin, json={"texte": "Pour vous seul", "canal": avocat.id})
    a["declarant"]("POST", chemin, json={"texte": "Pour tous"})
    assert [m["texte"] for m in avocat("GET", f"{chemin}?canal={avocat.id}").json()] == ["Pour vous seul"]
    assert a["association"]("GET", f"{chemin}?canal={avocat.id}").status_code == 403
    assert [m["texte"] for m in a["association"]("GET", chemin).json()] == ["Pour tous"]
    a["declarant"]("PATCH", f"/dossiers/{dossier}/acces/{avocat.id}", json={"decision": "revoquer"})
    assert len(a["declarant"]("GET", f"{chemin}?canal={avocat.id}").json()) == 1
    assert a["declarant"]("POST", chemin, json={"texte": "x", "canal": avocat.id}).status_code == 403


def test_inscription_connexion_et_blocage(client, base, monkeypatch):
    compte = {"nom": "Sarah", "email": "Sarah@test.fr", "mot_de_passe": "motdepasse1"}
    assert client.post("/api/auth/inscription", json=compte).status_code == 503  # sans e-mails
    monkeypatch.setattr(config, "courriels_console", True)
    assert client.post("/api/auth/inscription", json=compte).status_code == 201
    assert client.post("/api/auth/inscription", json=compte).status_code == 409

    def essayer(mot_de_passe):
        donnees = {"username": "sarah@test.fr", "password": mot_de_passe}
        return client.post("/api/auth/connexion", data=donnees).status_code

    assert essayer("motdepasse1") == 403  # adresse pas encore confirmée
    base("UPDATE utilisateurs SET email_confirme = true")
    assert essayer("motdepasse1") == 200
    assert [essayer("faux") for _ in range(5)] == [401] * 5 and essayer("motdepasse1") == 429


def test_compte_desactive(a):
    a["admin"]("PATCH", f"/admin/professionnels/{a['avocat'].id}", json={"actif": False})
    assert a["avocat"]("GET", "/moi").status_code == 401
    assert a["avocat"].id not in [p["id"] for p in a["declarant"]("GET", "/professionnels").json()]


# --- Services reliés ---------------------------------------------------------

def test_delai_dappel(a):
    dossier = dossier_avec_equipe(a, "avocat")
    demande = {"regle": "appel_contentieux", "depart": "2026-11-19"}
    vue = a["avocat"]("POST", f"/dossiers/{dossier}/delais", json=demande).json()
    assert vue["echeances"][0]["date"] == "2026-12-21" and len(vue["echeances"][0]["etapes"]) == 5
    assert a["declarant"]("POST", f"/dossiers/{dossier}/delais", json=demande).status_code == 403


def test_constat_signe_verifiable_et_definitif(client, a):
    dossier = dossier_avec_equipe(a, "commissaire")
    preuve = a["declarant"].deposer(dossier, photo(), description="Mur <b>taché</b> & humide").json()
    commissaire, chemin = a["commissaire"], f"/dossiers/{dossier}/constats"
    corps = {"titre": "Constat d'humidité", "observations": "Je constate…", "preuves": [preuve["id"]]}
    [brouillon] = commissaire("POST", chemin, json=corps).json()["constats"]
    assert a["declarant"]("GET", f"/dossiers/{dossier}").json()["constats"] == []
    [signe] = commissaire("POST", f"{chemin}/{brouillon['id']}/signer").json()["constats"]

    document = a["declarant"]("GET", f"{chemin}/{signe['id']}/pdf").content
    texte = "".join(page.extract_text() for page in PdfReader(io.BytesIO(document)).pages)
    assert "Mur <b>taché</b> & humide" in texte and signe["scelle"]["code"] in texte
    assert client.get(f"/api/public/empreintes/{empreinte(document)}").json()["type"] == "constat"
    assert commissaire("PUT", f"{chemin}/{signe['id']}", json=corps).status_code == 409
    supprimer = f"/dossiers/{dossier}/preuves/{preuve['id']}"
    assert a["declarant"]("DELETE", supprimer).status_code == 409


def test_certificat(a):
    dossier = dossier_avec_equipe(a)
    preuve = a["declarant"].deposer(dossier, photo()).json()
    pdf = a["declarant"]("GET", f"/dossiers/{dossier}/preuves/{preuve['id']}/certificat").content
    texte = PdfReader(io.BytesIO(pdf)).pages[0].extract_text()
    assert f"https://scelle.test/verifier/{preuve['scelle']['code']}" in texte


def test_export_verifiable_sans_le_site(a, tmp_path):
    dossier = dossier_avec_equipe(a, "commissaire")
    preuve = a["declarant"].deposer(dossier, photo(), nom="../../piège.png").json()
    constat = {"titre": "C", "observations": "O", "preuves": [preuve["id"]]}
    [c] = a["commissaire"]("POST", f"/dossiers/{dossier}/constats", json=constat).json()["constats"]
    a["commissaire"]("POST", f"/dossiers/{dossier}/constats/{c['id']}/signer")
    archive = zipfile.ZipFile(io.BytesIO(a["declarant"]("GET", f"/dossiers/{dossier}/export").content))
    assert not any(".." in nom for nom in archive.namelist())
    archive.extractall(tmp_path)

    def lancer():
        return subprocess.run([sys.executable, tmp_path / "verifier.py"], capture_output=True, text=True,
                              encoding="utf-8", env={"PYTHONIOENCODING": "utf-8"})

    assert "Tous les fichiers sont intacts" in lancer().stdout
    fichier = next((tmp_path / "preuves").iterdir())
    fichier.write_bytes(photo(pixel=(0, 0, 0)))
    resultat = lancer()
    assert resultat.returncode == 1 and "MODIFIÉ" in resultat.stdout
    manifeste = tmp_path / "manifeste.json"
    donnees = json.loads(manifeste.read_text(encoding="utf-8"))
    donnees["registre"][1]["date"] = "2020-01-01T00:00:00.000000Z"
    manifeste.write_text(json.dumps(donnees), encoding="utf-8")
    assert "du registre : MODIFIÉE" in lancer().stdout


def test_suppression_efface_les_contenus_mais_pas_le_registre(a, base):
    dossier = dossier_avec_equipe(a, "avocat")
    a["declarant"].deposer(dossier, photo())
    assert a["avocat"]("DELETE", f"/dossiers/{dossier}").status_code == 403
    assert a["declarant"]("DELETE", f"/dossiers/{dossier}").status_code == 204
    for table in ("dossiers", "preuves", "contenus", "scelles", "messages"):
        assert base(f"SELECT count(*) FROM {table}") == [0]
    assert base("SELECT action FROM registre ORDER BY numero DESC LIMIT 1") == ["dossier_supprime"]
    assert controle(a)["intact"]


def test_temps_reel(client, a):
    dossier = dossier_avec_equipe(a, "avocat")
    with client.websocket_connect("/api/temps-reel") as canal:
        canal.send_json({"jeton": a["avocat"].jeton})
        assert canal.receive_json() == {"type": "pret"}
        a["declarant"].deposer(dossier, photo())
        assert canal.receive_json() == {"type": "maj"}
    with client.websocket_connect("/api/temps-reel") as canal, pytest.raises(WebSocketDisconnect):
        canal.send_json({"jeton": "faux"})
        canal.receive_json()


def test_images():
    exif = Image.Exif()
    exif[0x0110] = "Téléphone"
    exif.get_ifd(0x8825).update({1: "N", 2: (45.0, 30.0, 0.0), 3: "W", 4: (4.0, 15.0, 0.0)})
    sortie = io.BytesIO()
    Image.new("RGB", (10, 10)).save(sortie, "JPEG", exif=exif)
    assert "position 45.5, -4.25" in origine(sortie.getvalue())
    assert origine(b"rien") is None and vignette(b"%PDF-1.4") is None


def test_les_migrations_correspondent_aux_tables(moteur):
    with moteur.connect() as connexion:
        assert compare_metadata(MigrationContext.configure(connexion), Table.metadata) == []
