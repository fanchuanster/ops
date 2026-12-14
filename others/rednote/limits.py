from dataclasses import dataclass
from datetime import timedelta


@dataclass(frozen=True)
class Limits:
    title: int
    body: int
    topics: int
    images: int
    video_seconds: int
    schedule_lead: timedelta
    schedule_ahead: timedelta


LIMITS = Limits(
    title=20,
    body=1000,
    topics=10,
    images=18,
    video_seconds=4 * 3600,
    schedule_lead=timedelta(hours=1),
    schedule_ahead=timedelta(days=14),
)
