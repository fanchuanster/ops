from dataclasses import dataclass, field

FIGURES = ("tfsa_room", "rrsp_deduction_limit", "rrsp_contribution_room", "fhsa_room", "balance", "available_credit")
TFSA_NOTE = "CRA's TFSA room is as of January 1 and excludes contributions made this year; subtract those."


@dataclass
class SummaryDiff:
    changed: list[tuple[str, str | None, str | None]] = field(default_factory=list)
    new_payments: list[dict] = field(default_factory=list)

    @property
    def unchanged(self) -> bool:
        return not self.changed and not self.new_payments


def payment_key(payment: dict) -> tuple:
    return payment["date"], payment["program"], payment["amount"]


def diff(previous: dict | None, current: dict) -> SummaryDiff:
    if previous is None:
        return SummaryDiff()
    result = SummaryDiff()
    for name in FIGURES:
        before, after = previous["figures"].get(name), current["figures"].get(name)
        if before != after:
            result.changed.append((name, before, after))
    seen = {payment_key(payment) for payment in previous.get("payments", [])}
    result.new_payments = [payment for payment in current.get("payments", []) if payment_key(payment) not in seen]
    return result


def describe_figure(name: str, value: str | None) -> str:
    return "not available" if value is None else value
