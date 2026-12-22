"""Démonstration : un administrateur malhonnête modifie la base à la main.

    python -m app.falsifier            modifie une ligne du registre
    python -m app.falsifier --annuler  remet la valeur d'origine

À utiliser seulement sur une base de démonstration.
"""

import sys

from sqlalchemy import text

from app.base import creer_moteur
from app.config import config

MARQUE = "f" * 8


def principal(annuler: bool) -> None:
    config.verifier()
    moteur = creer_moteur(config.database_url)
    with moteur.connect() as connexion:
        numero = connexion.scalar(text(
            "SELECT numero FROM registre WHERE sha256 LIKE :marque ORDER BY numero LIMIT 1"
            if annuler else
            "SELECT numero FROM registre WHERE action = 'preuve_scellee' ORDER BY numero LIMIT 1"),
            {"marque": f"{MARQUE}%"} if annuler else {})
        if numero is None:
            print("Rien à annuler." if annuler else "Scellez d'abord une preuve.")
            return
        connexion.rollback()
        changement = text("""
            UPDATE registre SET sha256 = CASE WHEN :annuler
                THEN (SELECT s.sha256 FROM scelles s WHERE s.entree = registre.numero)
                ELSE :marque || substr(sha256, 9) END
            WHERE numero = :numero""")
        valeurs = {"numero": numero, "marque": MARQUE, "annuler": annuler}
        if not annuler:
            try:
                with connexion.begin():
                    connexion.execute(changement, valeurs)
            except Exception as erreur:  # noqa: BLE001 - c'est le refus que l'on montre
                print(f"1. Essai direct : refusé par la base ({str(erreur.orig).splitlines()[0]}).")
        with connexion.begin():
            connexion.execute(text("ALTER TABLE registre DISABLE TRIGGER registre_protege"))
            connexion.execute(changement, valeurs)
            connexion.execute(text("ALTER TABLE registre ENABLE TRIGGER registre_protege"))
        if annuler:
            print(f"Entrée n° {numero} remise à sa valeur d'origine.")
        else:
            print(f"2. Protection désactivée, entrée n° {numero} falsifiée.")
            print("3. Ouvrez Administration > Contrôler le registre : la fraude est détectée.")
    moteur.dispose()


if __name__ == "__main__":
    principal("--annuler" in sys.argv[1:])
