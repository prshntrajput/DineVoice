"""Imports every table once. SQLAlchemy and Alembic know only the tables that were imported."""

from app.core.db import Base
from app.modules.auth.models import LoginSession, User
from app.modules.devices.models import Device
from app.modules.feedback.models import Feedback, ObservationRow, TranscriptRow
from app.modules.reports.models import Report
from app.modules.restaurants.models import Restaurant
from app.modules.usage.models import AiUsage

__all__ = [
    "AiUsage",
    "Base",
    "Device",
    "Feedback",
    "LoginSession",
    "ObservationRow",
    "Report",
    "Restaurant",
    "TranscriptRow",
    "User",
]
