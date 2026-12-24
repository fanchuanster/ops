import re
from datetime import date
from decimal import Decimal, InvalidOperation

TYPES = ("unit", "room", "room-with-owner")
EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")
POSTAL_CODE = re.compile(r"[A-Z]\d[A-Z] \d[A-Z]\d")
MOST_PEOPLE = 4
MOST_EXTRAS = 3
LAUNDRY = ("free", "pay", False, None)
PAYERS = ("landlord", "tenant", None)
QUESTIONABLE_TERMS = {
    "a pet ban": r"\bno pets\b|\bpets? (?:are|is) (?:not|never) (?:allowed|permitted)|\bnot (?:keep|have) (?:any )?pets",
    "a guest ban": r"\bno (?:overnight )?guests\b|\bguests? (?:are|is) not (?:allowed|permitted)",
    "a deposit the Act does not allow": r"\b(?:damage|security|pet|cleaning) deposit",
    "a late fee": r"\blate (?:fee|charge|penalty)",
    "an automatic move-out": r"\bmust (?:move out|vacate)",
}


class RentalError(Exception):
    pass


def money(value):
    try:
        return Decimal(str(value or 0)).quantize(Decimal("0.01"))
    except InvalidOperation:
        raise RentalError(f"not an amount: {value}")


def total_rent(details):
    rent = details["rent"]
    return money(rent["amount"]) + money(rent["parking"]) + sum((money(extra["amount"]) for extra in rent["extras"]), Decimal(0))


def tenant_name(tenant):
    if not (tenant.get("first_name") and tenant.get("last_name")):
        return None
    return f"{tenant['first_name']} {tenant['last_name']}"


def address(details):
    place = details["property"]
    return f"{place['street_number']} {place['street_name']}, {place['city']}, ON {place['postal_code']}"


def parse_day(text, label, problems):
    try:
        return date.fromisoformat(text or "")
    except ValueError:
        problems.append(f"{label} must be a date like 2027-01-31")
        return None


def people_problems(details):
    problems = []
    for group in ("landlords", "tenants"):
        people = details[group]
        if not 1 <= len(people) <= MOST_PEOPLE:
            problems.append(f"{group}: the form holds 1 to {MOST_PEOPLE}")
        problems += [
            f"{group}: {person.get('email') or 'a missing address'} is not an email address"
            for person in people if not EMAIL.fullmatch(person.get("email") or "")
        ]
    if any(not landlord.get("name") for landlord in details["landlords"]):
        problems.append("landlords: the full legal name is required")
    shared = {p.get("email") for p in details["landlords"]} & {p.get("email") for p in details["tenants"]} - {"", None}
    if shared:
        problems.append("a landlord and a tenant have the same email")
    return problems


def place_problems(details):
    place = details["property"]
    problems = [f"property: {name} is required" for name in ("street_number", "street_name", "city") if not place.get(name)]
    if not POSTAL_CODE.fullmatch(place.get("postal_code") or ""):
        problems.append("property: postal_code must look like A1A 1A1")
    return problems


def money_problems(details):
    problems = []
    rent = details["rent"]
    if money(rent["amount"]) <= 0:
        problems.append("rent: amount is required")
    if not rent.get("method"):
        problems.append("rent: method is required")
    if len(rent["extras"]) > MOST_EXTRAS:
        problems.append(f"rent: the form holds {MOST_EXTRAS} extras")
    if money(details["rent_deposit"]) > total_rent(details):
        problems.append("rent_deposit can't be more than one month's rent")
    key = details["key_deposit"]
    if money(key["amount"]) > 0 and not key.get("description"):
        problems.append("key_deposit: describe the keys it covers")
    return problems


def term_problems(details):
    problems = []
    start = parse_day(details["start"], "start", problems)
    end = parse_day(details["end"], "end", problems) if details["end"] else None
    if start and end and end <= start:
        problems.append("end must be after start")
    return problems


def service_problems(details):
    problems = []
    if details["services"]["laundry"] not in LAUNDRY:
        problems.append("services: laundry is free, pay, false or null")
    if len(details["services"]["others"]) > MOST_EXTRAS:
        problems.append(f"services: the form holds {MOST_EXTRAS} others")
    problems += [
        f"utilities: {name} is landlord, tenant or null"
        for name in ("electricity", "heat", "water") if details["utilities"][name] not in PAYERS
    ]
    return problems


def attachment_problems(details):
    if details["terms"] != "room-additional-terms.md":
        return []
    problems = []
    if details["services"]["laundry"] != "free":
        problems.append("the room terms say laundry is free: set laundry to free or use other terms")
    if details["services"]["gas"] is None or None in [details["utilities"][name] for name in ("electricity", "heat", "water")]:
        problems.append("the room terms list the included utilities: say who pays for gas, electricity, heat and water")
    if details["notices_by_email"] is not True:
        problems.append("the room terms agree on email: set notices_by_email to true or use other terms")
    if money(details["rent"]["parking"]) > 0:
        problems.append("the room terms say parking is not included: use other terms")
    return problems


def problems(details):
    if details["type"] not in TYPES:
        return [f"type is one of {', '.join(TYPES)}"]
    if details["type"] == "room-with-owner":
        return ["a room sharing a kitchen or bathroom with the owner or their close family is outside the Act: there is no contract template for it yet"]
    found = people_problems(details) + place_problems(details) + money_problems(details)
    return found + term_problems(details) + service_problems(details) + attachment_problems(details)


def warnings(details, terms_text, today):
    found = []
    if date.fromisoformat(details["start"]) < today:
        found.append(f"the lease starts in the past: {details['start']}")
    if details["end"]:
        found.append("the tenant can stay after the end date: a fixed term continues month to month")
    if not details["notice_address"]:
        found.append("notices to the landlord go to the rental address: someone must check its mail")
    found += [f"the additional terms may contain {name}" for name, pattern in QUESTIONABLE_TERMS.items() if re.search(pattern, terms_text, re.I)]
    return found
