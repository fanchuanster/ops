import re
from datetime import date, datetime

DATE_FORMATS = [
    (re.compile(r"\b\d{4}-\d{2}-\d{2}\b"), "%Y-%m-%d"),
    (re.compile(r"\b\d{1,2} [A-Z][a-z]{2,8} \d{4}\b"), "%d %B %Y"),
    (re.compile(r"\b\d{1,2} [A-Z][a-z]{2} \d{4}\b"), "%d %b %Y"),
    (re.compile(r"\b[A-Z][a-z]{2,8} \d{1,2}, \d{4}\b"), "%B %d, %Y"),
    (re.compile(r"\b[A-Z][a-z]{2} \d{1,2}, \d{4}\b"), "%b %d, %Y"),
    (re.compile(r"\b\d{2}/\d{2}/\d{4}\b"), "%d/%m/%Y"),
]


class NotFetched(Exception):
    pass


def dates_in(text: str) -> list[date]:
    found = []
    for pattern, layout in DATE_FORMATS:
        for match in pattern.findall(text):
            try:
                found.append(datetime.strptime(match, layout).date())
            except ValueError:
                continue
    return found


def pay_date(text: str) -> date | None:
    return max(dates_in(text), default=None)


def latest(rows: list[tuple[date | None, int]], count: int) -> list[tuple[date, int]]:
    dated = [(day, index) for day, index in rows if day is not None]
    unique = {day: index for day, index in sorted(dated, reverse=True)}
    return sorted(unique.items(), reverse=True)[:count]


def payslip_name(day: date) -> str:
    return f"payslip_{day:%Y%m%d}.pdf"
