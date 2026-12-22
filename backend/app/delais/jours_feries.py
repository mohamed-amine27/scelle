from datetime import date, timedelta
from functools import lru_cache


def dimanche_de_paques(annee: int) -> date:
    """Algorithme de Meeus (calendrier grégorien)."""
    a = annee % 19
    b, c = divmod(annee, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    m = (32 + 2 * e + 2 * i - h - k) % 7
    n = (a + 11 * h + 22 * m) // 451
    mois, jour = divmod(h + m - 7 * n + 114, 31)
    return date(annee, mois, jour + 1)


@lru_cache
def jours_feries(annee: int) -> dict[date, str]:
    """Jours fériés nationaux (hors régimes locaux : Alsace-Moselle, outre-mer)."""
    paques = dimanche_de_paques(annee)
    return {
        date(annee, 1, 1): "Jour de l'an",
        paques + timedelta(days=1): "Lundi de Pâques",
        date(annee, 5, 1): "Fête du Travail",
        date(annee, 5, 8): "Victoire 1945",
        paques + timedelta(days=39): "Ascension",
        paques + timedelta(days=50): "Lundi de Pentecôte",
        date(annee, 7, 14): "Fête nationale",
        date(annee, 8, 15): "Assomption",
        date(annee, 11, 1): "Toussaint",
        date(annee, 11, 11): "Armistice 1918",
        date(annee, 12, 25): "Noël",
    }


def motif_non_ouvrable(jour: date) -> str | None:
    """Raison pour laquelle un délai ne peut pas expirer ce jour-là (art. 642 CPC)."""
    ferie = jours_feries(jour.year).get(jour)
    if ferie:
        return f"jour férié ({ferie})"
    if jour.weekday() == 5:
        return "samedi"
    if jour.weekday() == 6:
        return "dimanche"
    return None
