import hashlib
import io
import re
from dataclasses import dataclass, field
from pathlib import Path

import pymupdf
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate
from xml.sax.saxutils import escape

from docuseal import download
from rules import RentalError, address, money, tenant_name, total_rent

TEMPLATES = Path(__file__).resolve().parent / "templates"
LEASE = TEMPLATES / "ontario-standard-lease-2229e.pdf"
LEASE_PAGE = "https://forms.mgcs.gov.on.ca/en/dataset/047-2229"
LEASE_SOURCE = (
    "https://forms.mgcs.gov.on.ca/dataset/edff7620-980b-455f-9666-643196d8312f"
    "/resource/05677ea2-3173-4c0e-9a14-7a06cbcb41b9/download/2229e_standard-lease_static.pdf"
)
LEASE_SHA256 = "bb5df10cd31bd614329a3f4c18b1129191a7f7e85ec0390f529f4bbb4cf74f90"
APPLICATION = TEMPLATES / "rental-application-form-ontario.pdf"
APPLICATION_SOURCE = "https://thegreatrenter.com/forms/rental-application-form-ontario"
DETAILS_ROLE = "Landlord details"
BLANK = "_" * 26
SECTION = "form1[0].page1[0].body[0].section{}[0]."
NEVER_ASKED = {
    "sin", "id_number", "bank", "consent_credit", "dob",
    "ref1_name", "ref1_relationship", "ref1_contact", "ref2_name", "ref2_relationship", "ref2_contact",
}
LANDLORD_ONLY = {
    "rental_address", "rental_unit", "rent", "available_from", "lease_term", "deposit", "parking_fee",
    "landlord_name", "landlord_contact", "retention_days", "screening_service",
}
APPLICATION_REQUIRED = {"applicant_name", "applicant_phone", "applicant_email", "income", "consent_true", "signature", "signature_date"}
APPLICATION_TITLES = {
    "applicant_name": "Full legal name", "move_in": "Preferred move-in date", "parking": "Parking spaces needed", "smoking": "Smoke or vape?",
    "insurance": "Tenant insurance?", "current_tenure": "Current home: rent, own or other", "income": "Total monthly income before deductions",
    "proof_paystub": "Proof: pay stub", "proof_letter": "Proof: letter", "proof_benefits": "Proof: benefit statement",
    "proof_bank": "Proof: bank statements", "proof_other": "Proof: other", "consent_true": "I confirm this application is true",
    "consent_references": "I consent to reference checks", "signature_name": "Printed name",
}
UPLOADS_PAGE = 2
UPLOADS_TOP = 330
UPLOADS_NOTE = "You can cover these first: SIN, bank account number, ID number, and any spending on your bank statements."
UPLOADS = (
    ("Proof of income", "1. Recent pay (required): 2 or 3 pay stubs, or bank statements showing your pay. New job: a job letter", True),
    ("Photo ID", "2. Photo ID (optional to upload): or show it to the landlord in person or on a video call", False),
)
APPLICATION_KINDS = {"signature": "signature", "signature_date": "date"}
ROLE_COLOURS = {"Landlord details": (0.85, 0.45, 0), "Landlord": (0, 0.35, 0.8), "Tenant": (0, 0.55, 0.25)}


@dataclass
class Box:
    name: str
    kind: str
    role: str
    page: int
    rect: tuple
    option: str | None = None
    required: bool = True


@dataclass
class Form:
    doc: pymupdf.Document
    prefix: str = ""
    boxes: list = field(default_factory=list)

    def __post_init__(self):
        self.places = {w.field_name: (page.number, pymupdf.Rect(w.rect)) for page in self.doc for w in page.widgets() or []}
        for page in self.doc:
            for widget in list(page.widgets() or []):
                page.delete_widget(widget)

    def place(self, name):
        if name not in self.places:
            raise RentalError(f"the form has no field {name}")
        return self.places[name]

    def write(self, name, value):
        if value in (None, ""):
            return
        number, rect = self.place(name)
        page = self.doc[number]
        text = str(value)
        if rect.height > 50:
            if page.insert_textbox(rect + (3, 3, -3, -3), text, fontsize=10, fontname="helv") < 0:
                raise RentalError(f"too long for the form: {text[:60]}")
            return
        size = min(10, (rect.width - 4) / pymupdf.get_text_length(text, "helv", 1))
        if size < 6:
            raise RentalError(f"too long for the form: {text[:60]}")
        baseline = rect.y1 - 3 if rect.height < 18 else (rect.y0 + rect.y1) / 2 + size * 0.35
        page.insert_text((rect.x0 + 2, baseline), text, fontsize=size, fontname="helv")

    def tick(self, name):
        number, rect = self.place(name)
        page = self.doc[number]
        inner = rect + (2, 2, -2, -2)
        page.draw_line(inner.tl, inner.br, width=1.4)
        page.draw_line(inner.tr, inner.bl, width=1.4)

    def ask(self, name, title, kind, role, option=None, required=True):
        number, rect = self.place(name)
        self.boxes.append(Box(title, kind, role, number, tuple(rect), option, required))

    def choose(self, title, options, value, role=DETAILS_ROLE):
        if value is None:
            for label, name in options.items():
                self.ask(name, title, "radio", role, option=label)
            return
        self.tick(options[value])


def numbered(role, index):
    return role if index == 0 else f"{role} {index + 1}"


def yes_no(value):
    return None if value is None else "Yes" if value else "No"


def slashes(day):
    return day.replace("-", "/") if day else None


def dollars(value):
    return f"{money(value):,.2f}"


def write_parties(form, details):
    one, seventeen = SECTION.format(1), SECTION.format(17)
    form.write(one + "landlord[0].instructorInfo[0].instructorName[0].instrName[0]", " and ".join(p["name"] for p in details["landlords"]))
    for index, tenant in enumerate(details["tenants"]):
        role = numbered("Tenant", index)
        row = one + f"tenantsnames[0].tenant[{index}].instructorInfo[0].instructorName[0]."
        signature = seventeen + f"tenants[0].signature{index + 1}[0]."
        name = tenant_name(tenant)
        if name:
            form.write(row + "instrName[0]", tenant["last_name"])
            form.write(row + "evalName[0]", tenant["first_name"])
            form.write(signature + "name[0]", name)
        else:
            form.ask(row + "instrName[0]", f"{role}: last name", "text", role)
            form.ask(row + "evalName[0]", f"{role}: first name", "text", role)
            form.ask(signature + "name[0]", f"{role}: full legal name", "text", role)
        form.ask(signature + "signature[0]", f"{role}: signature", "signature", role)
        form.ask(signature + "date[0]", f"{role}: date signed", "date", role)
    for index, landlord in enumerate(details["landlords"]):
        role = numbered("Landlord", index)
        signature = seventeen + f"landlords[0].signature{index + 1}[0]."
        form.write(signature + "name[0]", landlord["name"])
        form.ask(signature + "signature[0]", f"{role}: signature", "signature", role)
        form.ask(signature + "date[0]", f"{role}: date signed", "date", role)


def write_property(form, details):
    two, three = SECTION.format(2), SECTION.format(3)
    place = details["property"]
    for name, value in {
        "busUnitNo[0]": place["unit"], "busStreetNo[0]": place["street_number"], "busStreetName[0]": place["street_name"],
        "busCity[0]": place["city"], "province[0]": "Ontario", "busPostalCode[0]": place["postal_code"],
        "vehicle[0]": place["parking"] or "0 (parking is not included)",
    }.items():
        form.write(two + name, value)
    form.choose("Is it a condominium unit?", {"Yes": two + "#subform[0].yes[0]", "No": two + "#subform[0].no[0]"}, yes_no(place["condo"]))
    notices = details["notice_address"] or {**place, "unit": None, "province": "Ontario"}
    for name, key in {
        "unitNo[0]": "unit", "streetNo[0]": "street_number", "streetName[0]": "street_name", "unitNo[1]": "po_box",
        "city[0]": "city", "province[0]": "province", "postalCode[0]": "postal_code",
    }.items():
        form.write(three + name, notices.get(key))
    by_email = {"Yes": three + "question1[0].yes[0]", "No": three + "question1[0].no[0]"}
    form.choose("Send notices by email?", by_email, yes_no(details["notices_by_email"]))
    if details["notices_by_email"] is not False:
        emails = [f"{role}: {', '.join(p['email'] for p in details[group])}" for role, group in (("Landlord", "landlords"), ("Tenant", "tenants"))]
        form.write(three + "question1[0].email[0]", "     ".join(emails))
    form.tick(three + "question2[0].yes[0]")
    contacts = [part for p in details["landlords"] for part in (p["email"], p.get("phone")) if part]
    form.write(three + "question2[0].comment[0]", ", ".join(contacts))


def write_rent(form, details):
    four, five = SECTION.format(4), SECTION.format(5)
    rent = details["rent"]
    form.write(four + "question1[0].date[0]", slashes(details["start"]))
    form.tick(four + ("question2[0].choice1[0]" if details["end"] else "question2[0].choice2[0]"))
    form.write(four + "question2[0].date[0]", slashes(details["end"]))
    form.write(five + "text[0]", rent["due_day"])
    form.tick(five + "month[0]")
    form.write(five + "Table1[0].Row1[0].cost[0]", dollars(rent["amount"]))
    form.write(five + "Table1[0].Row2[0].cost[0]", dollars(rent["parking"]))
    for index, extra in enumerate(rent["extras"]):
        form.write(five + f"Table1[0].Row4[{index}].specify[0]", extra["name"])
        form.write(five + f"Table1[0].Row4[{index}].cost[0]", dollars(extra["amount"]))
    form.write(five + "Table1[0].Row6[0].totalcost[0]", dollars(total_rent(details)))
    form.write(five + "#subform[2].questionc[0]", rent["payable_to"] or " and ".join(p["name"] for p in details["landlords"]))
    form.write(five + "#subform[3].questiond[0]", rent["method"])
    form.write(five + "questione[0].day[0]", "N/A")
    form.write(five + "questionf[0].day[0]", "N/A")


def write_services(form, details):
    six = SECTION.format(6)
    row = six + "suggestions[0].service[0]."
    services, utilities = details["services"], details["utilities"]
    for index, (title, value) in enumerate([
        ("Gas included?", services["gas"]), ("Air conditioning included?", services["air_conditioning"]),
        ("Extra storage included?", services["storage"]),
        ("On-site laundry?", None if services["laundry"] is None else bool(services["laundry"])),
        ("Guest parking?", services["guest_parking"]),
    ]):
        form.choose(title, {"Yes": f"{row}yes[{index}]", "No": f"{row}no[{index}]"}, yes_no(value))
    if services["laundry"]:
        form.tick(row + ("charge1[0]" if services["laundry"] == "free" else "payperuse1[0]"))
    for index, name in enumerate(services["others"]):
        form.write(f"{row}other[{index}].specify[0]", name)
        form.tick(f"{row}other[{index}].yes[0]")
    form.write(six + "comment[0]", services["details"])
    for index, name in enumerate(("electricity", "heat", "water")):
        options = {"Landlord": f"{six}utilities[0].Landlord[{index}]", "Tenant": f"{six}utilities[0].tenant[{index}]"}
        form.choose(f"Who pays for {name}?", options, utilities[name] and utilities[name].title())
    form.write(six + "comment2[0]", utilities["details"])


def write_conditions(form, details):
    eight, nine, ten, eleven = (SECTION.format(number) for number in (8, 9, 10, 11))
    form.tick(SECTION.format(7) + "question2[0].yes[0]")
    for section, amount in ((eight, details["rent_deposit"]), (nine, details["key_deposit"]["amount"])):
        required = money(amount) > 0
        form.tick(section + ("question2[0].c[0]" if required else "question2[0].yes[0]"))
        form.write(section + "question2[0].deposit[0]", dollars(amount) if required else None)
    form.write(nine + "comment[0]", details["key_deposit"]["description"])
    smoking = details["smoking"]
    options = {"None": ten + "question2[0].None[0]", "Smoking rules": ten + "question2[0].Smokingrules[0]"}
    form.choose("Smoking rules", options, None if smoking is None else "None" if smoking == "none" else "Smoking rules")
    if smoking is None:
        form.ask(ten + "comment[0]", "Smoking rules, if any", "text", DETAILS_ROLE, required=False)
    elif smoking != "none":
        form.write(ten + "comment[0]", smoking)
    insurance = {"No": eleven + "question2[0].choice1[0]", "Yes": eleven + "question2[0].choice2[0]"}
    form.choose("Must the tenant have liability insurance?", insurance, yes_no(details["insurance_required"]))
    form.tick(SECTION.format(15) + ("choice1[1]" if details["terms"] else "choice1[0]"))


def people_lines(details, label, values):
    group = "landlords" if label.startswith("Landlord") else "tenants"
    who, _, what = label.partition("’s ")
    return [f"{numbered(who, index)}’s {what}: {values[index] or BLANK}" for index in range(len(details[group]))]


def internet_line(details):
    if any(name.lower() == "internet" for name in details["services"]["others"]):
        return "Internet service is included in the rent."
    charge = next((extra["amount"] for extra in details["rent"]["extras"] if extra["name"].lower() == "internet"), None)
    if charge:
        return f"Internet service is provided for CAD ${dollars(charge)} per month, paid with the rent."
    return "Internet service is not included in the rent."


def signature_lines(details, who):
    group = "landlords" if who == "Landlord" else "tenants"
    return [line for index in range(len(details[group])) for line in (f"{numbered(who, index)}’s Signature: {BLANK}", f"Date: {BLANK}")]


def fill_terms(text, details):
    place, rent = details["property"], details["rent"]
    deposit = money(details["rent_deposit"])
    rent_lines = [f"Monthly rent: CAD ${dollars(total_rent(details))}"]
    if deposit > 0:
        rent_lines.append(f"Rent deposit: CAD ${dollars(deposit)}, applied to the last month’s rent, as set out in section 8 of the Standard Lease.")
    swaps = {
        "City: _": [f"{place['city']}, Ontario, Canada"],
        "Landlord’s Full Legal Name: _": people_lines(details, "Landlord’s Full Legal Name", [p["name"] for p in details["landlords"]]),
        "Tenant’s Full Legal Name: _": people_lines(details, "Tenant’s Full Legal Name", [tenant_name(p) for p in details["tenants"]]),
        "Landlord’s Email: _": people_lines(details, "Landlord’s Email", [p["email"] for p in details["landlords"]]),
        "Tenant’s Email: _": people_lines(details, "Tenant’s Email", [p["email"] for p in details["tenants"]]),
        "Rental Property Address: _": [f"Rental Property Address: {address(details)}"],
        "Room Number: _": [f"Room Number: {place['unit'] or 'Whole unit'}"],
        "Monthly rent: CAD $_": rent_lines,
        "Rent is payable on the _": [f"Rent is payable on the {rent['due_day'].lower()} day of each month."],
        "Payment method: _": [f"Payment method: {rent['method']}"],
        "Internet service is not included": [internet_line(details)],
        "Landlord’s Signature: _": signature_lines(details, "Landlord"),
        "Tenant’s Signature: _": signature_lines(details, "Tenant"),
        "Date: _": [],
    }
    unpaid = {
        "* Water": details["utilities"]["water"] == "tenant", "* Electricity": details["utilities"]["electricity"] == "tenant",
        "* Heating": details["utilities"]["heat"] == "tenant", "* Natural gas": details["services"]["gas"] is False,
    }
    lines = []
    for line in (raw.strip() for raw in text.splitlines()):
        if not line or unpaid.get(line):
            continue
        lines += next((new for start, new in swaps.items() if line.startswith(start)), [line])
    return lines


def terms_pdf(lines):
    body = ParagraphStyle("body", fontName="Helvetica", fontSize=10, leading=13, spaceAfter=5)
    heading = ParagraphStyle("heading", parent=body, fontName="Helvetica-Bold", fontSize=11.5, spaceBefore=7, keepWithNext=1)
    title = ParagraphStyle("title", parent=heading, fontSize=14, leading=18)
    bullet = ParagraphStyle("bullet", parent=body, leftIndent=22, bulletIndent=10, spaceAfter=1)
    signing = ParagraphStyle("signing", parent=body, spaceBefore=14, spaceAfter=8)

    def paragraph(index, line):
        if line.startswith("* "):
            return Paragraph(escape(line[2:]), bullet, bulletText="•")
        if index == 0:
            return Paragraph(escape(line), title)
        if re.fullmatch(r"\d+\. [A-Z ]+", line):
            return Paragraph(escape(line), heading)
        return Paragraph(escape(line), signing if line.startswith("Date: _") or "Signature: _" in line else body)

    story = [paragraph(index, line) for index, line in enumerate(lines)]
    start = next((index for index, line in enumerate(lines) if re.fullmatch(r"\d+\. SIGNATURES", line)), len(lines))
    target = io.BytesIO()
    pages = SimpleDocTemplate(target, pagesize=letter, leftMargin=60, rightMargin=60, topMargin=44, bottomMargin=44, title="Additional Terms")
    pages.build(story[:start] + ([KeepTogether(story[start:])] if story[start:] else []))
    return pymupdf.open("pdf", target.getvalue())


def terms_boxes(doc, first_page):
    boxes, signer = [], None
    for page in doc:
        words = page.get_text("words", sort=True)
        for word in (w for w in words if re.fullmatch(r"_{10,}", w[4])):
            label = " ".join(w[4] for w in words if w[5:7] == word[5:7] and w[0] < word[0]).rstrip(":")
            person = re.fullmatch(r"((?:Landlord|Tenant)(?: \d)?)’s (Full Legal Name|Signature)", label)
            if person:
                signer, kind = person.group(1), "text" if person.group(2) != "Signature" else "signature"
                title = f"{signer}: {'full legal name' if kind == 'text' else 'signature'}"
            elif label == "Date" and signer:
                kind, title = "date", f"{signer}: date signed"
            else:
                raise RentalError(f"the additional terms have a blank nobody fills: {label}")
            height = 24 if kind == "signature" else 15
            boxes.append(Box(title, kind, signer, first_page + page.number, (word[0], word[3] - height, word[2] + 40, word[3])))
    return boxes


def terms_text(details, folder):
    if not details["terms"]:
        return ""
    own = Path(folder) / details["terms"]
    path = own if own.exists() else TEMPLATES / details["terms"]
    if not path.exists():
        raise RentalError(f"no additional terms file {details['terms']}")
    return path.read_text(encoding="utf-8")


def standard_lease():
    if LEASE.exists():
        return LEASE
    try:
        content = download(LEASE_SOURCE)
    except OSError as error:
        raise RentalError(f"the standard lease is missing and {LEASE_PAGE} did not answer: {error}")
    if hashlib.sha256(content).hexdigest() != LEASE_SHA256:
        raise RentalError(f"Ontario's form has changed: see {LEASE_PAGE}, and check the field names before using the new version")
    LEASE.write_bytes(content)
    return LEASE


def build_lease(details, terms):
    doc = pymupdf.open(standard_lease())
    doc.authenticate("")
    form = Form(doc)
    for write in (write_parties, write_property, write_rent, write_services, write_conditions):
        write(form, details)
    if terms:
        attachment = terms_pdf(fill_terms(terms, details))
        form.boxes += terms_boxes(attachment, len(doc))
        doc.insert_pdf(attachment)
    doc.xref_set_key(doc.pdf_catalog(), "AcroForm", "null")
    return doc, form.boxes


def add_uploads(form):
    page = form.doc[UPLOADS_PAGE]
    page.insert_text((48, UPLOADS_TOP), "DOCUMENTS TO PROVIDE", fontsize=10, fontname="hebo")
    page.insert_text((48, UPLOADS_TOP + 16), UPLOADS_NOTE, fontsize=9, fontname="helv")
    for index, (title, label, required) in enumerate(UPLOADS):
        top = UPLOADS_TOP + 38 + index * 50
        page.insert_text((48, top), label, fontsize=9, fontname="helv")
        rect = (48, top + 6, 564, top + 30)
        page.draw_rect(pymupdf.Rect(rect), color=(0.7, 0.7, 0.7), width=0.6)
        form.boxes.append(Box(title, "file", "Tenant", UPLOADS_PAGE, rect, None, required))


def build_application(details, tenant):
    if not APPLICATION.exists():
        raise RentalError(f"the application form is not in the repository: download it from {APPLICATION_SOURCE} to {APPLICATION}")
    form = Form(pymupdf.open(APPLICATION))
    place, rent, landlord = details["property"], details["rent"], details["landlords"][0]
    services = {name.lower() for name in details["services"]["others"]}
    values = {
        "rental_address": address(details), "rental_unit": place["unit"], "rent": dollars(total_rent(details)),
        "available_from": details["start"], "lease_term": f"Fixed until {details['end']}" if details["end"] else "Month to month",
        "deposit": dollars(details["rent_deposit"]) if money(details["rent_deposit"]) else None,
        "landlord_name": landlord["name"], "landlord_contact": landlord["email"], "retention_days": details["application_retention_days"],
    }
    for name, value in values.items():
        form.write(name, value)
    included = {
        "incl_heat": details["utilities"]["heat"] == "landlord", "incl_electricity": details["utilities"]["electricity"] == "landlord",
        "incl_water": details["utilities"]["water"] == "landlord", "incl_internet": "internet" in services,
        "incl_laundry": details["services"]["laundry"] == "free",
    }
    for name in (name for name, yes in included.items() if yes):
        form.tick(name)
    known = {"applicant_name": tenant_name(tenant), "applicant_phone": tenant.get("phone"), "applicant_email": tenant["email"]}
    for name, (number, rect) in form.places.items():
        if name in NEVER_ASKED | LANDLORD_ONLY or name.startswith(("ll_", "incl_")):
            continue
        if known.get(name):
            form.write(name, known[name])
            continue
        kind = APPLICATION_KINDS.get(name) or ("checkbox" if rect.width < 15 else "text")
        form.ask(name, APPLICATION_TITLES.get(name) or name.replace("_", " ").capitalize(), kind, "Tenant", required=name in APPLICATION_REQUIRED)
    add_uploads(form)
    form.doc.xref_set_key(form.doc.pdf_catalog(), "AcroForm", "null")
    return form.doc, form.boxes


def preview(pdf, boxes):
    doc = pymupdf.open("pdf", pdf)
    for box in boxes:
        colour = ROLE_COLOURS.get(box.role) or ROLE_COLOURS[box.role.split()[0]]
        page, rect = doc[box.page], pymupdf.Rect(box.rect)
        page.draw_rect(rect, color=colour, fill=colour, fill_opacity=0.15, width=0.8)
        if rect.width > 60:
            page.insert_text((rect.x0 + 3, rect.y1 - 3), f"{box.role} fills: {box.kind}", fontsize=7, color=colour)
    return doc.tobytes(garbage=4, deflate=True)
