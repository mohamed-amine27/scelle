from fastapi import APIRouter
from sqlalchemy import func, select, update

from app import schemas
from app.avis import TYPES
from app.base import Db
from app.securite import Connecte
from app.service import Place
from app.tables import Dossier, Notification

routeur = APIRouter(tags=["Notifications"])


@routeur.get("/notifications")
def lister(moi: Connecte, db: Db) -> dict:
    recentes = db.scalars(select(Notification).where(Notification.utilisateur_id == moi.id)
                          .order_by(Notification.date.desc()).limit(40)).all()
    identifiants = {n.dossier_id for n in recentes if n.dossier_id}
    dossiers = db.scalars(select(Dossier).where(Dossier.id.in_(identifiants)))
    # Le titre d'un dossier n'est donné qu'à une personne qui y a encore accès.
    titres = {d.id: d.titre for d in dossiers if moi.id in {u.id for u in Place(d, moi).equipe}}
    return {
        "non_lues": db.scalar(select(func.count()).select_from(Notification).where(
            Notification.utilisateur_id == moi.id, ~Notification.lue)),
        "notifications": [
            {"id": n.id, "type": n.type, "texte": TYPES[n.type], "date": n.date, "lue": n.lue,
             "dossier_id": str(n.dossier_id) if n.dossier_id in titres else None,
             "dossier": titres.get(n.dossier_id)} for n in recentes]}


@routeur.post("/notifications/lues", status_code=204)
def marquer(donnees: schemas.Lecture, moi: Connecte, db: Db) -> None:
    """Toutes, ou seulement celles d'un dossier que l'on vient d'ouvrir."""
    requete = update(Notification).where(Notification.utilisateur_id == moi.id, ~Notification.lue)
    if donnees.dossier_id:
        requete = requete.where(Notification.dossier_id == donnees.dossier_id)
    db.execute(requete.values(lue=True))
    db.commit()
