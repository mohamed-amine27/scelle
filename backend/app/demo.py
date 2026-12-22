"""Pour les développeurs : remplit une base locale avec des comptes fictifs (python -m app.demo).

Sur un site en ligne, utilisez plutôt « Essayer sans compte » : rien n'est mélangé aux vrais comptes.
"""

from sqlalchemy import select

from app.base import creer_moteur, creer_sessions, migrer
from app.config import config
from app.essai import PERSONNES, ecrire_histoire
from app.securite import hacher
from app.tables import Utilisateur

MOT_DE_PASSE = "demo123456"


def remplir() -> None:
    config.verifier()
    moteur = creer_moteur(config.database_url)
    migrer(moteur)
    with creer_sessions(moteur)() as db:
        if db.scalar(select(Utilisateur).where(Utilisateur.email == "sarah@demo.fr")):
            print("La démonstration existe déjà : rien n'a été ajouté.")
            return
        hache = hacher(MOT_DE_PASSE)
        personnes = [*PERSONNES, ("admin", "Administrateur", "admin", "", ""), ("editeur", "Éditeur du service", "editeur", "", "")]
        comptes = {role: Utilisateur(role=role, nom=nom, email=f"{base}@demo.fr", ville=ville,
                                     organisation=organisation, mot_de_passe=hache)
                   for role, nom, base, organisation, ville in personnes}
        db.add_all(comptes.values())
        ecrire_histoire(db, comptes)
        db.commit()
    moteur.dispose()
    print(f"Comptes créés, mot de passe commun : {MOT_DE_PASSE}")
    print("\n".join(f"  {u.email:24} {role}" for role, u in comptes.items()))


if __name__ == "__main__":
    remplir()
