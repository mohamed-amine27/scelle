from alembic import context

from app.base import creer_moteur
from app.config import config
from app.coffre import TexteChiffre
from app.tables import Table


def ecrire_type(genre, objet, _):
    """Une colonne chiffrée est une simple suite d'octets pour PostgreSQL."""
    return "sa.LargeBinary()" if genre == "type" and isinstance(objet, TexteChiffre) else False


def executer(connexion) -> None:
    context.configure(connection=connexion, target_metadata=Table.metadata,
                      render_item=ecrire_type)
    with context.begin_transaction():
        context.run_migrations()


# L'application fournit sa connexion ; la commande « alembic » ouvre la sienne.
if connexion := context.config.attributes.get("connexion"):
    executer(connexion)
else:
    with creer_moteur(config.database_url).begin() as connexion:
        executer(connexion)
