from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo


def start_of(day: date, zone: ZoneInfo, days_later: int = 0) -> datetime:
    """Midnight in the restaurant, not in UTC. In India a day starts 5.5 hours earlier."""
    return datetime.combine(day + timedelta(days=days_later), time.min, tzinfo=zone)
