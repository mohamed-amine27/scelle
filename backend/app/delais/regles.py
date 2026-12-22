"""Moteur de calcul des délais d'appel en matière civile.

Le calcul est déterministe : aucun LLM n'intervient ici. Pour ajouter un délai,
il suffit de créer une classe et de l'ajouter à REGLES.
"""

from abc import ABC, abstractmethod
from calendar import monthrange
from dataclasses import asdict, dataclass
from datetime import date, timedelta

from app.delais.jours_feries import motif_non_ouvrable

JOURS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août",
        "septembre", "octobre", "novembre", "décembre"]


def en_francais(jour: date) -> str:
    numero = "1er" if jour.day == 1 else str(jour.day)
    return f"{JOURS[jour.weekday()]} {numero} {MOIS[jour.month - 1]} {jour.year}"


@dataclass(frozen=True)
class Etape:
    texte: str
    article: str
    date: str  # ISO, pour rester sérialisable en JSON


@dataclass(frozen=True)
class Resultat:
    date_limite: date
    etapes: list[Etape]

    def etapes_json(self) -> list[dict]:
        return [asdict(etape) for etape in self.etapes]


class RegleDelai(ABC):
    code: str
    libelle: str
    article: str
    depart: str = "Date de signification"

    @abstractmethod
    def terme(self, depart: date) -> tuple[date, str]:
        """Terme brut du délai, avant report, et son explication."""

    def calculer(self, signification: date) -> Resultat:
        etapes = [Etape(
            f"Signification le {en_francais(signification)} : point de départ.",
            "art. 528 CPC", signification.isoformat(),
        )]
        limite, explication = self.terme(signification)
        etapes.append(Etape(explication, f"{self.article} et art. 641 CPC", limite.isoformat()))

        while motif := motif_non_ouvrable(limite):
            suivant = limite + timedelta(days=1)
            etapes.append(Etape(
                f"Le {limite.day} {MOIS[limite.month - 1]} est un {motif} : report au lendemain.",
                "art. 642 CPC", suivant.isoformat(),
            ))
            limite = suivant

        etapes.append(Etape(
            f"Date limite : {en_francais(limite)} à minuit (24 h).",
            "art. 642 CPC", limite.isoformat(),
        ))
        return Resultat(limite, etapes)


class DelaiEnMois(RegleDelai):
    nombre: int

    def terme(self, depart: date) -> tuple[date, str]:
        index = depart.month - 1 + self.nombre
        annee, mois = depart.year + index // 12, index % 12 + 1
        dernier_jour = monthrange(annee, mois)[1]
        limite = date(annee, mois, min(depart.day, dernier_jour))
        texte = f"Délai de {self.nombre} mois : terme le {en_francais(limite)}"
        if depart.day > dernier_jour:
            return limite, f"{texte}, dernier jour du mois (pas de {depart.day} {MOIS[mois - 1]})."
        return limite, f"{texte} (même quantième)."


class DelaiEnJours(RegleDelai):
    nombre: int

    def terme(self, depart: date) -> tuple[date, str]:
        limite = depart + timedelta(days=self.nombre)
        return limite, (
            f"Délai de {self.nombre} jours, sans compter le jour de la signification : "
            f"terme le {en_francais(limite)}."
        )


class AppelContentieux(DelaiEnMois):
    code = "appel_contentieux"
    libelle = "Appel d'un jugement contentieux"
    article = "art. 538 CPC"
    nombre = 1


class AppelGracieux(DelaiEnJours):
    code = "appel_gracieux"
    libelle = "Appel en matière gracieuse"
    article = "art. 538 CPC"
    nombre = 15


class AppelRefere(DelaiEnJours):
    code = "appel_refere"
    libelle = "Appel d'une ordonnance de référé"
    article = "art. 490 CPC"
    nombre = 15


class Opposition(DelaiEnMois):
    code = "opposition"
    libelle = "Opposition à un jugement rendu par défaut"
    article = "art. 538 CPC"
    nombre = 1


class PourvoiCassation(DelaiEnMois):
    code = "pourvoi"
    libelle = "Pourvoi en cassation, en matière civile"
    article = "art. 612 CPC"
    nombre = 2


class Prescription(RegleDelai):
    """Délai pour agir, compté depuis un événement.

    Par prudence, il n'est jamais prolongé au jour ouvrable, et le dernier jour retenu est
    la veille du jour anniversaire.
    """

    mois: int
    depart = "Date de l'événement"
    duree: str

    def terme(self, depart: date) -> tuple[date, str]:
        index = depart.month - 1 + self.mois
        annee, mois = depart.year + index // 12, index % 12 + 1
        anniversaire = date(annee, mois, min(depart.day, monthrange(annee, mois)[1]))
        limite = anniversaire - timedelta(days=1)
        return limite, f"Délai de {self.duree} : par prudence, agir au plus tard le {en_francais(limite)}."

    def calculer(self, signification: date) -> Resultat:
        limite, explication = self.terme(signification)
        return Resultat(limite, [
            Etape(f"{self.depart} : {en_francais(signification)}.", self.article,
                  signification.isoformat()),
            Etape(explication, self.article, limite.isoformat()),
            Etape("Des exceptions peuvent allonger ou raccourcir ce délai : à confirmer.", "",
                  limite.isoformat())])


class PlainteDelit(Prescription):
    code = "plainte_delit"
    libelle = "Porter plainte pour un délit (cas général)"
    article = "art. 8 CPP"
    mois, duree = 72, "6 ans"
    depart = "Date des faits, ou du dernier fait en cas de harcèlement"


class InjureDiffamation(Prescription):
    code = "injure_diffamation"
    libelle = "Agir pour injure ou diffamation (cas général)"
    article = "art. 65, loi du 29 juillet 1881"
    mois, duree = 3, "3 mois"
    depart = "Date de publication ou des propos"


class PrudhommesRupture(Prescription):
    code = "prudhommes_rupture"
    libelle = "Contester un licenciement aux prud'hommes"
    article = "art. L. 1471-1 code du travail"
    mois, duree = 12, "12 mois"
    depart = "Date de notification de la rupture"


class PrudhommesHarcelement(Prescription):
    code = "prudhommes_harcelement"
    libelle = "Agir aux prud'hommes pour harcèlement ou discrimination"
    article = "art. 2224 code civil et L. 1134-5 code du travail"
    mois, duree = 60, "5 ans"
    depart = "Date du dernier fait, ou de sa révélation"


REGLES: dict[str, RegleDelai] = {
    regle.code: regle for regle in (
        AppelContentieux(), AppelRefere(), AppelGracieux(), Opposition(), PourvoiCassation(),
        PlainteDelit(), InjureDiffamation(), PrudhommesRupture(), PrudhommesHarcelement())
}
