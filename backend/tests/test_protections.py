"""Limites de requêtes, e-mail confirmé, double authentification imposée et captures chiffrées."""

import io
import json
import os
import re
import time
from uuid import uuid4

import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from starlette.websockets import WebSocketDisconnect

from app import double_facteur
from app.config import config
from tests.outils import dossier_avec_equipe, empreinte, photo
from tests.test_services import MDP, a, boite, entrer, taches  # noqa: F401 - fixtures partagées

SARAH = {"nom": "Sarah", "email": "sarah@test.fr", "mot_de_passe": MDP}


def jeton_recu(courriel) -> str:
    return re.search(r"#([\w-]+)", courriel.get_content())[1]


# --- Limites -------------------------------------------------------------------

def test_limite_par_adresse(client, base, monkeypatch):
    def consulter(**entetes):
        return client.get("/api/public/empreintes/" + "0" * 64, headers=entetes).status_code

    assert [consulter() for _ in range(61)] == [404] * 60 + [429]
    # Sans proxy déclaré, un visiteur ne change pas d'adresse en écrivant lui-même l'en-tête.
    assert consulter(**{"X-Forwarded-For": "9.9.9.9"}) == 429
    monkeypatch.setattr(config, "proxys_de_confiance", 1)
    assert consulter(**{"X-Forwarded-For": "1.2.3.4, 9.9.9.9"}) == 404
    assert all("9.9.9.9" not in cle for cle in base("SELECT cle FROM compteurs"))


def test_limite_ipv6_compte_le_bloc(client, base, monkeypatch):
    monkeypatch.setattr(config, "proxys_de_confiance", 1)
    for i in range(3):
        client.get("/api/public/scelles/x", headers={"X-Forwarded-For": f"2001:db8:1:2::{i}"})
    assert base("SELECT nombre FROM compteurs") == [3]


# --- E-mail confirmé -------------------------------------------------------------

def test_confirmation_de_lemail(client, a, boite, taches):
    """Aucun compte ne s'ouvre avant que son adresse soit confirmée."""
    assert client.post("/api/auth/inscription", json=SARAH).json() == {"email": "sarah@test.fr"}
    taches()
    refus = entrer(client, "sarah@test.fr")
    assert refus.status_code == 403 and "Confirmez" in refus.json()["detail"]
    # Un inconnu qui reçoit le message par erreur ne peut ni confirmer, ni prendre le compte.
    lien = {"jeton": jeton_recu(boite[0])}
    assert client.post("/api/auth/confirmer", json=lien | {"mot_de_passe": "devine-pas"}).status_code == 401
    client.post("/api/auth/oubli", json={"email": "sarah@test.fr"})
    taches()
    assert len(boite) == 1
    demande = lien | {"mot_de_passe": "nouveau-secret"}
    assert client.post("/api/auth/nouveau-mot-de-passe", json=demande).status_code == 410

    jeton = client.post("/api/auth/confirmer", json=lien | {"mot_de_passe": MDP}).json()["access_token"]
    entetes = {"Authorization": f"Bearer {jeton}"}
    assert client.get("/api/moi", headers=entetes).json()["email_confirme"]
    dossier = client.post("/api/dossiers", headers=entetes, json={"titre": "x", "nature": "autre"}).json()["id"]
    invitation = {"utilisateur_id": a["avocat"].id}
    assert client.post(f"/api/dossiers/{dossier}/acces", headers=entetes, json=invitation).status_code == 201
    assert client.post("/api/auth/confirmer", json=lien | {"mot_de_passe": MDP}).status_code == 410
    assert entrer(client, "sarah@test.fr").status_code == 200


def test_redemander_un_lien(client, boite, base, taches):
    """Trois liens perdus ne bloquent plus les suivants pendant 24 heures."""
    client.post("/api/auth/inscription", json=SARAH)
    redemander = lambda: client.post("/api/auth/renvoyer", json={"email": "sarah@test.fr", "mot_de_passe": MDP})  # noqa: E731
    assert client.post("/api/auth/renvoyer", json={"email": "sarah@test.fr", "mot_de_passe": "faux"}).status_code == 401
    assert [redemander().status_code for _ in range(3)] == [202, 202, 429]  # l'inscription a envoyé le 1er
    base("UPDATE liens_mot_de_passe SET expire_le = expire_le - interval '11 minutes'")
    assert redemander().status_code == 202
    taches()
    assert len(boite) == 4


def test_changement_demail(client, a, boite, taches):
    d, corps = a["declarant"], {"email": "nouvelle@test.fr", "mot_de_passe": MDP}
    assert d("POST", "/moi/email", json=corps | {"email": "avocat@test.fr"}).status_code == 409
    assert d("POST", "/moi/email", json=corps).status_code == 200
    taches()
    assert {(c["To"], c["Subject"]) for c in boite} == {
        ("declarant@test.fr", "Votre adresse a changé"), ("nouvelle@test.fr", "Confirmez votre adresse")}
    assert entrer(client, "nouvelle@test.fr").status_code == 403  # la nouvelle adresse doit servir
    lien = {"jeton": jeton_recu(boite[1] if boite[1]["To"] == "nouvelle@test.fr" else boite[0])}
    assert d("POST", "/moi/confirmer", json=lien).status_code == 200
    assert entrer(client, "nouvelle@test.fr").status_code == 200


def test_compte_jamais_confirme_efface(client, base, boite, taches):
    client.post("/api/auth/inscription", json=SARAH)
    base("UPDATE utilisateurs SET cree_le = now() - interval '8 days'")
    taches()
    assert base("SELECT count(*) FROM utilisateurs") == [0]


# --- Double authentification imposée ---------------------------------------------

def test_double_authentification_obligatoire(client, a, monkeypatch):
    dossier = dossier_avec_equipe(a, "avocat")
    monkeypatch.setattr(config, "double_facteur_obligatoire", True)
    avocat = a["avocat"]
    for qui, chemin in ((avocat, f"/dossiers/{dossier}"), (avocat, "/invitations"), (a["admin"], "/admin/registre")):
        assert qui("GET", chemin).status_code == 403
    with client.websocket_connect("/api/temps-reel") as canal, pytest.raises(WebSocketDisconnect):
        canal.send_json({"jeton": avocat.jeton})
        canal.receive_json()
    assert a["declarant"]("GET", f"/dossiers/{dossier}").status_code == 200
    assert avocat("GET", "/moi").json()["double_facteur_requis"]

    secret = avocat("POST", "/moi/double-facteur", json={"mot_de_passe": MDP}).json()["secret"]
    code = double_facteur.code(secret, int(time.time()) // 30)
    avocat("POST", "/moi/double-facteur/activer", json={"code": code})
    assert avocat("GET", f"/dossiers/{dossier}").status_code == 200
    assert avocat("POST", "/moi/double-facteur/retirer", json={"mot_de_passe": MDP}).status_code == 403

    monkeypatch.setattr(config, "double_facteur_obligatoire", False)
    chemin = f"/admin/professionnels/{avocat.id}/telephone-perdu"
    assert avocat("POST", chemin).status_code == 403
    assert a["admin"]("POST", chemin).status_code == 204
    assert avocat("GET", "/moi").status_code == 401 and "access_token" in entrer(client, "avocat@test.fr").json()


# --- Faits -----------------------------------------------------------------------

def test_modifier_un_fait(a):
    dossier = dossier_avec_equipe(a, "avocat", "commissaire")
    fait = a["declarant"]("POST", f"/dossiers/{dossier}/faits",
                          json={"date": "2026-11-02", "texte": "Fuite"}).json()["faits"][0]["id"]
    chemin, corps = f"/dossiers/{dossier}/faits/{fait}", {"date": "2026-11-03", "texte": "Fuite d'eau"}
    assert a["avocat"]("PUT", chemin, json=corps).status_code == 403
    [vu] = a["declarant"]("PUT", chemin, json=corps).json()["faits"]
    assert (vu["date"], vu["texte"]) == ("2026-11-03", "Fuite d'eau")
    derniere = a["declarant"]("GET", f"/dossiers/{dossier}/registre").json()["entrees"][0]
    assert derniere["action"] == "Fait modifié" and "Fuite" not in json.dumps(derniere)


# --- Captures chiffrées sur l'appareil ---------------------------------------------

def chiffrer_comme_lappareil(publique: str, contexte: str, donnees: bytes, **infos) -> bytes:
    cle = ec.generate_private_key(ec.SECP256R1())
    serveur = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), bytes.fromhex(publique))
    partage = cle.exchange(ec.ECDH(), serveur)
    aes = AESGCM(HKDF(hashes.SHA256(), 32, None, b"scelle/capture").derive(partage))
    entete = json.dumps({"nom": "cave.png", "type": "image/png", "sha256": empreinte(donnees),
                         "capturee_le": "2026-12-01T10:00:00Z"} | infos).encode()
    sel = os.urandom(12)
    publique_ephemere = cle.public_key().public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    return publique_ephemere + sel + aes.encrypt(
        sel, len(entete).to_bytes(4) + entete + donnees, contexte.encode())


def test_capture_chiffree(client, a):
    dossier, autre = dossier_avec_equipe(a), dossier_avec_equipe(a)
    publique, cle, d = client.get("/api/public/options").json()["cle_capture"], str(uuid4()), a["declarant"]
    contenu = photo() + os.urandom(3_000_000)  # plus grand qu'un bloc de lecture
    chiffree = chiffrer_comme_lappareil(publique, f"{dossier}/{cle}", contenu, description="Dans la cave",
                                        directe=True)

    def envoyer(donnees, vers=dossier, cle_envoi=cle):
        return d("POST", f"/dossiers/{vers}/captures", data={"cle_envoi": cle_envoi},
                 files={"fichier": ("capture", io.BytesIO(donnees), "application/octet-stream")})

    for rang in (3, 70, 5000, -1):  # clé, sel, contenu, sceau
        altere = bytearray(chiffree)
        altere[rang] ^= 1
        assert envoyer(bytes(altere)).status_code == 422
    assert envoyer(chiffree, vers=autre).status_code == 422  # liée à son dossier
    assert envoyer(b"court").status_code == 422
    preuve = envoyer(chiffree).json()
    assert (preuve["nom"], preuve["description"], preuve["directe"]) == ("cave.png", "Dans la cave", True)
    assert preuve["scelle"]["sha256"] == empreinte(contenu)
    assert envoyer(chiffree).json()["id"] == preuve["id"]
    assert d("GET", f"/dossiers/{dossier}/preuves/{preuve['id']}/fichier").content == contenu


def test_administrateurs_sans_code_dinstallation(client, a, boite, taches):
    """L'éditeur ouvre le premier accès ; ensuite les administrateurs s'invitent et se retirent entre eux."""
    editeur, admin = a["editeur"], a["admin"]
    assert admin("GET", "/editeur").status_code == 403
    assert editeur("GET", "/admin/registre").status_code == 403  # l'éditeur ne voit aucun dossier
    assert editeur("POST", "/dossiers", json={"titre": "x", "nature": "autre"}).status_code == 403

    sonia = editeur("POST", "/editeur/administrateurs", json={"nom": "Sonia", "email": "sonia@test.fr"}).json()
    taches()
    assert {c["To"] for c in boite} == {"sonia@test.fr", "admin@test.fr"}  # les autres sont prévenus
    vue = admin("GET", "/admin/administrateurs").json()
    assert [u["invitation"] for u in vue["administrateurs"] if u["nom"] == "Sonia"] == [True]
    assert "a invité Sonia (sonia@test.fr)" in vue["journal"][0]["action"]

    karim = {"nom": "Karim", "email": "karim@test.fr"}
    assert admin("POST", "/admin/administrateurs", json=karim | {"mot_de_passe": "faux"}).status_code == 403
    assert admin("POST", "/admin/administrateurs", json=karim | {"mot_de_passe": MDP}).status_code == 201
    moi = next(u for u in vue["administrateurs"] if u["email"] == "admin@test.fr")
    retrait = {"mot_de_passe": MDP}
    assert admin("POST", f"/admin/administrateurs/{moi['id']}/retirer", json=retrait).status_code == 409
    assert admin("POST", f"/admin/administrateurs/{sonia['id']}/retirer", json=retrait).json()["actif"] is False

    # Support : l'administrateur a perdu son téléphone.
    secret = admin("POST", "/moi/double-facteur", json={"mot_de_passe": MDP}).json()["secret"]
    admin("POST", "/moi/double-facteur/activer", json={"code": double_facteur.code(secret, int(time.time()) // 30)})
    debloque = editeur("POST", f"/editeur/administrateurs/{moi['id']}/debloquer").json()
    assert debloque["double_facteur"] is False and admin("GET", "/moi").status_code == 401
    assert "/nouveau-mot-de-passe#" in boite[-1].get_content() and boite[-1]["To"] == "admin@test.fr"

    assert editeur("PATCH", f"/editeur/administrateurs/{moi['id']}", json={"actif": False}).json()["actif"] is False
    assert entrer(client, "admin@test.fr").status_code == 401
    etat = editeur("GET", "/editeur").json()
    assert etat["comptes"]["declarant"] == 1 and "suspendu Admin" in etat["journal"][0]["action"]
