import calendar
from dataclasses import dataclass
from datetime import date
from enum import Enum

RENEWAL_WINDOW_DAYS = 90
MAX_SIGN_INS_PER_DAY = 5
DEFAULT_LOOKBACK_MONTHS = 3
ALERT_MATCH_DAYS = 2


class Gate(Enum):
    RUN = "run"
    OFFLINE = "offline"
    LOCKED = "another run holds the lock"
    SYNCED_TODAY = "already synced today"
    FAILED_TODAY = "a sign-in failed today"
    ASK_OWNER = "a sign-in failed today; ask the owner before trying"
    DAILY_CAP = "already signed in the maximum number of times today"


@dataclass(frozen=True)
class GateInput:
    today: date
    online: bool
    lock_held: bool
    manual: bool
    last_sync_ok: date | None
    last_failure: date | None
    sign_ins_today: int = 0


def gate(state: GateInput) -> Gate:
    if state.lock_held:
        return Gate.LOCKED
    if not state.online:
        return Gate.OFFLINE
    if state.sign_ins_today >= MAX_SIGN_INS_PER_DAY:
        return Gate.DAILY_CAP
    failed_today = state.last_failure == state.today
    if state.manual:
        return Gate.ASK_OWNER if failed_today else Gate.RUN
    if failed_today:
        return Gate.FAILED_TODAY
    if state.last_sync_ok == state.today:
        return Gate.SYNCED_TODAY
    return Gate.RUN


def renewal_due(expires: date, today: date) -> bool:
    return (expires - today).days <= RENEWAL_WINDOW_DAYS


def months_before(day: date, months: int) -> date:
    month_index = day.year * 12 + day.month - 1 - months
    year, month = divmod(month_index, 12)
    last_day = calendar.monthrange(year, month + 1)[1]
    return date(year, month + 1, min(day.day, last_day))


def cutoff(today: date, since: date | None = None) -> date:
    return since or months_before(today, DEFAULT_LOOKBACK_MONTHS)


def eligible(letter_date: date, limit: date) -> bool:
    return letter_date >= limit


@dataclass(frozen=True)
class AlertMatch:
    matched: list[str]
    unmatched: list[str]


def match_alerts(alerts: dict[str, date], letter_dates: list[date]) -> AlertMatch:
    matched, unmatched = [], []
    for alert_id, received in sorted(alerts.items(), key=lambda item: item[1]):
        near = any(abs((received - letter).days) <= ALERT_MATCH_DAYS for letter in letter_dates)
        (matched if near else unmatched).append(alert_id)
    return AlertMatch(matched, unmatched)


def use_headless(forced: bool | None, rejected_on: date | None) -> bool:
    if forced is not None:
        return forced
    return rejected_on is None
