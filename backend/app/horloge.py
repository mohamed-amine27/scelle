from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo


def maintenant() -> datetime:
    return datetime.now(timezone.utc)


def aujourd_hui() -> date:
    """Date du jour à Paris : les délais suivent l'heure française, pas celle du serveur."""
    return datetime.now(ZoneInfo("Europe/Paris")).date()
