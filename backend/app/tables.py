"""Imports every table once. SQLAlchemy and Alembic know only the tables that were imported."""

from app.core.db import Base
from app.modules.assistant.models import AssistantLog
from app.modules.auth.models import LoginSession, User
from app.modules.devices.models import Device
from app.modules.feedback.models import Feedback, ObservationRow, TranscriptRow
from app.modules.reports.models import Report
from app.modules.restaurants.models import Restaurant
from app.modules.search.models import Embedding
from app.modules.usage.models import AiUsage

__all__ = [
    "AiUsage",
    "AssistantLog",
    "Base",
    "Device",
    "Embedding",
    "Feedback",
    "LoginSession",
    "ObservationRow",
    "Report",
    "Restaurant",
    "TranscriptRow",
    "User",
]
