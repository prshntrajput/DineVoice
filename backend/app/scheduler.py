"""Starts the timed jobs. It only puts them in the queue, and the worker does them.

uv run taskiq scheduler app.scheduler:scheduler

Run exactly one of these. If it is off for a while, nothing is lost, it is only later.
"""

from taskiq import TaskiqScheduler
from taskiq.schedule_sources import LabelScheduleSource

from app.worker import broker

scheduler = TaskiqScheduler(broker, sources=[LabelScheduleSource(broker)])
