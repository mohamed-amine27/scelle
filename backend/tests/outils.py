import hashlib
import io
from uuid import uuid4

from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy.orm import Session

from app.securite import creer_session, hacher
from app.tables import Utilisateur

HACHE = hacher("motdepasse1")


def photo(couleur=(120, 130, 110), pixel=None) -> bytes:
    image = Image.new("RGB", (40, 30), couleur)
    if pixel:
        image.putpixel((3, 3), pixel)
    sortie = io.BytesIO()
    image.save(sortie, "PNG")
    return sortie.getvalue()


def empreinte(donnees: bytes) -> str:
    return hashlib.sha256(donnees).hexdigest()


class Acteur:
    def __init__(self, client: TestClient, utilisateur: Utilisateur):
        self.client, self.jeton, self.id = client, creer_session(utilisateur), str(utilisateur.id)

    def __call__(self, methode: str, chemin: str, **options):
        return self.client.request(
            methode, f"/api{chemin}", headers={"Authorization": f"Bearer {self.jeton}"}, **options)

    def deposer(self, dossier: str, donnees: bytes, nom="photo.png", **champs):
        formulaire = {"sha256": empreinte(donnees), "cle_envoi": str(uuid4())} | champs
        return self("POST", f"/dossiers/{dossier}/preuves", data=formulaire,
                    files={"fichier": (nom, donnees, "image/png")})


def acteurs(client: TestClient, moteur) -> dict[str, Acteur]:
    roles = ("declarant", "association", "avocat", "commissaire", "admin", "editeur")
    with Session(moteur, expire_on_commit=False) as db:
        comptes = {
            role: Utilisateur(nom=role.title(), email=f"{role}@test.fr", mot_de_passe=HACHE,
                              role="avocat" if role == "intrus" else role,
                              organisation="Étude & Cie", ville="Lyon")
            for role in (*roles, "intrus")}
        db.add_all(comptes.values())
        db.commit()
    return {role: Acteur(client, compte) for role, compte in comptes.items()}


def dossier_avec_equipe(a: dict[str, Acteur], *membres: str) -> str:
    dossier = a["declarant"]("POST", "/dossiers", json={
        "titre": "Humidité", "nature": "logement", "description": "Secret"}).json()["id"]
    for role in membres:
        reponse = a["declarant"]("POST", f"/dossiers/{dossier}/acces", json={"utilisateur_id": a[role].id})
        assert reponse.status_code == 201, reponse.text
        assert a[role]("POST", f"/invitations/{dossier}", json={"decision": "accepter"}).status_code == 200
    return dossier
