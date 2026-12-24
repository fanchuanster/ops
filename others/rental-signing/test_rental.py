import copy
import json
from argparse import Namespace
from datetime import date

import pymupdf
import pytest

import docuseal
import forms
import rental
import rules

TERMS = (forms.TEMPLATES / "room-additional-terms.md").read_text(encoding="utf-8")

needs_application = pytest.mark.skipif(not forms.APPLICATION.exists(), reason="the application form is not in the repository")


@pytest.fixture
def details():
    value = json.loads((forms.TEMPLATES / "details.json").read_text(encoding="utf-8"))
    value["landlords"] = [{"name": "Lee Example", "email": "lee@example.com", "phone": None}]
    value["tenants"] = [{"first_name": None, "last_name": None, "email": "toni@example.com", "phone": None}]
    value["property"].update(unit="Room 2", street_number="12", street_name="Sample Street", city="Oakville", postal_code="A1A 1A1")
    value.update(start="2027-01-01", end="2027-06-30", rent_deposit=500)
    value["rent"].update(amount=1000, method="E-transfer")
    value["services"].update(gas=True, laundry="free", others=["Internet"])
    value["utilities"].update(electricity="landlord", heat="landlord", water="landlord")
    return value


def text_of(doc):
    return " ".join(" ".join(page.get_text() for page in doc).split())


def roles(boxes, name):
    return {box.role for box in boxes if box.name == name}


def folder_with(tmp_path, details):
    (tmp_path / "details.json").write_text(json.dumps(details), encoding="utf-8")
    return tmp_path


def options(folder, kind="lease", **extra):
    return Namespace(**{"kind": kind, "folder": str(folder), "tenant": 1, "no_email": False, **extra})


def test_complete_details_have_no_problems(details):
    assert rules.problems(details) == []


def test_blank_details_name_what_is_missing():
    blank = json.loads((forms.TEMPLATES / "details.json").read_text(encoding="utf-8"))
    found = " ".join(rules.problems(blank))
    for word in ("email", "legal name", "street_number", "postal_code", "amount", "start"):
        assert word in found


def test_room_shared_with_the_owner_is_refused(details):
    details["type"] = "room-with-owner"
    assert "outside the Act" in rules.problems(details)[0]


@pytest.mark.parametrize("change, message", [
    ({"rent_deposit": 1000.01}, "one month's rent"),
    ({"end": "2026-12-31"}, "end must be after start"),
    ({"start": "January"}, "start must be a date"),
    ({"key_deposit": {"amount": 40, "description": None}}, "describe the keys"),
])
def test_details_against_the_rules_are_refused(details, change, message):
    details.update(change)
    assert any(message in problem for problem in rules.problems(details))


def test_same_email_for_both_sides_is_refused(details):
    details["tenants"][0]["email"] = "lee@example.com"
    assert "a landlord and a tenant have the same email" in rules.problems(details)


def test_room_terms_need_to_know_who_pays_utilities(details):
    details["utilities"]["heat"] = None
    assert any("say who pays" in problem for problem in rules.problems(details))


def test_questionable_terms_are_named(details):
    found = " ".join(rules.warnings(details, "No pets. A damage deposit of $200 is due.", date(2026, 12, 1)))
    assert "a pet ban" in found and "a deposit the Act does not allow" in found


def test_own_room_terms_raise_no_doubt(details):
    assert not any("additional terms" in note for note in rules.warnings(details, TERMS, date(2026, 12, 1)))


def test_a_start_in_the_past_is_noted(details):
    assert any("in the past" in note for note in rules.warnings(details, "", date(2027, 2, 1)))


def test_unknown_tenant_name_is_left_to_the_tenant(details):
    doc, boxes = forms.build_lease(details, TERMS)
    assert roles(boxes, "Tenant: last name") == {"Tenant"}
    assert len([box for box in boxes if box.name == "Tenant: full legal name"]) == 2
    assert len(doc) == 16


def test_known_tenant_name_is_printed_and_not_asked(details):
    details["tenants"][0].update(first_name="Toni", last_name="Sample")
    doc, boxes = forms.build_lease(details, TERMS)
    assert not any("name" in box.name for box in boxes)
    assert "Tenant’s Full Legal Name: Toni Sample" in text_of(doc)


def test_owner_defaults_are_filled_in(details):
    _, boxes = forms.build_lease(details, TERMS)
    asked = {box.name for box in boxes}
    assert not asked & {"Air conditioning included?", "Extra storage included?", "Must the tenant have liability insurance?"}
    assert details["services"]["air_conditioning"] is True


def test_open_choices_go_to_the_landlord_first(details):
    details["services"]["air_conditioning"] = None
    _, boxes = forms.build_lease(details, TERMS)
    assert roles(boxes, "Air conditioning included?") == {forms.DETAILS_ROLE}
    order = [signer["role"] for signer in rental.signers(details, "lease", boxes)]
    assert order == [forms.DETAILS_ROLE, "Tenant", "Landlord"]


def test_landlord_with_nothing_open_signs_only_once(details):
    details.update(notices_by_email=True, smoking="none", insurance_required=False)
    details["services"].update(air_conditioning=False, storage=False, guest_parking=False)
    _, boxes = forms.build_lease(details, TERMS)
    assert [signer["role"] for signer in rental.signers(details, "lease", boxes)] == ["Tenant", "Landlord"]


def test_everyone_signs_the_lease_and_the_attachment(details):
    details["landlords"].append({"name": "Sam Example", "email": "sam@example.com", "phone": None})
    details["tenants"].append({"first_name": "Kai", "last_name": "Sample", "email": "kai@example.com", "phone": None})
    _, boxes = forms.build_lease(details, TERMS)
    for role in ("Landlord", "Landlord 2", "Tenant", "Tenant 2"):
        signed = [box.page for box in boxes if box.role == role and box.kind == "signature"]
        assert signed[0] == 6 and signed[1] >= 14


def test_whole_unit_needs_no_attachment(details):
    details.update(type="unit", terms=None)
    doc, _ = forms.build_lease(details, "")
    assert len(doc) == 14


def test_attachment_lists_both_emails(details):
    lines = forms.fill_terms(TERMS, details)
    assert "Landlord’s Email: lee@example.com" in lines and "Tenant’s Email: toni@example.com" in lines


def test_room_terms_need_email_notices(details):
    details["notices_by_email"] = None
    assert any("agree on email" in problem for problem in rules.problems(details))


def test_attachment_follows_the_details(details):
    details["services"]["others"] = []
    details["utilities"]["water"] = "tenant"
    lines = forms.fill_terms(TERMS, details)
    assert "Internet service is not included in the rent." in lines
    assert "* Water" not in lines and "* Electricity" in lines
    assert any(line.startswith("Rent deposit: CAD $500.00") for line in lines)


def test_a_blank_nobody_fills_is_refused(details):
    with pytest.raises(rules.RentalError, match="Favourite colour"):
        forms.build_lease(details, TERMS.replace("5. LAUNDRY", "Favourite colour: ____________\n\n5. LAUNDRY"))


def test_too_long_text_is_refused(details):
    details["rent"]["method"] = "x" * 400
    with pytest.raises(rules.RentalError, match="too long"):
        forms.build_lease(details, TERMS)


@needs_application
def test_application_never_asks_for_identity_or_bank_numbers(details):
    _, boxes = forms.build_application(details, details["tenants"][0])
    names = {box.name.lower() for box in boxes}
    assert not names & {"sin", "id number", "bank"}
    assert not any(name.startswith("ll ") for name in names)
    assert {box.role for box in boxes} == {"Tenant"}


@needs_application
def test_application_needs_income_proof_and_asks_nothing_about_credit(details):
    _, boxes = forms.build_application(details, details["tenants"][0])
    assert {box.name: box.required for box in boxes if box.kind == "file"} == {"Proof of income": True, "Photo ID": False}
    assert not any(word in box.name.lower() for box in boxes for word in ("credit", "birth", "ref1", "ref2"))


def test_missing_lease_is_downloaded_once(monkeypatch, tmp_path):
    content = forms.standard_lease().read_bytes()
    calls = []
    monkeypatch.setattr(forms, "LEASE", tmp_path / "lease.pdf")
    monkeypatch.setattr(forms, "download", lambda url: calls.append(url) or content)
    assert forms.standard_lease().read_bytes() == content
    forms.standard_lease()
    assert calls == [forms.LEASE_SOURCE]


def test_changed_official_lease_is_refused(monkeypatch, tmp_path):
    monkeypatch.setattr(forms, "LEASE", tmp_path / "lease.pdf")
    monkeypatch.setattr(forms, "download", lambda url: b"another version")
    with pytest.raises(rules.RentalError, match="form has changed"):
        forms.standard_lease()
    assert not (tmp_path / "lease.pdf").exists()


def test_missing_application_form_says_where_to_get_it(details, monkeypatch, tmp_path):
    monkeypatch.setattr(forms, "APPLICATION", tmp_path / "none.pdf")
    with pytest.raises(rules.RentalError, match="thegreatrenter.com"):
        forms.build_application(details, details["tenants"][0])


def test_uploaded_documents_are_fetched():
    values = [
        {"field": "Proof of income", "value": ["https://example.com/a/one.PDF", "https://example.com/b/two.jpg"]},
        {"field": "Full legal name", "value": "Toni Sample"},
    ]
    found = rental.uploads({"submitters": [{"values": values}]})
    assert found == {"proof-of-income-1.pdf": "https://example.com/a/one.PDF", "proof-of-income-2.jpg": "https://example.com/b/two.jpg"}


def test_radio_areas_are_grouped_and_scaled():
    boxes = [{"name": "Q", "kind": "radio", "role": "Tenant", "page": 0, "rect": [61.2, 79.2, 122.4, 158.4], "option": o, "required": True} for o in ("Yes", "No")]
    found = docuseal.fields(boxes, [(612, 792)])
    assert len(found) == 1 and [area["option"] for area in found[0]["areas"]] == ["Yes", "No"]
    assert found[0]["areas"][0] == pytest.approx({"x": 0.1, "y": 0.1, "w": 0.1, "h": 0.1, "page": 1, "option": "Yes"})
    assert "options" not in found[0]


def test_send_needs_the_code_of_the_reviewed_build(tmp_path, details, monkeypatch):
    folder = folder_with(tmp_path, details)
    calls = []
    monkeypatch.setattr(docuseal, "is_sandbox", lambda: False)
    monkeypatch.setattr(docuseal, "send", lambda *a: calls.append(a) or {"id": 7, "submitters": []})
    rental.build(options(folder))
    with pytest.raises(rules.RentalError, match="approval code"):
        rental.send(options(folder, approved="00000000"))
    rental.send(options(folder, approved=rental.approval_code(folder, "lease")))
    assert len(calls) == 1 and json.loads((folder / "sent.json").read_text()) == {"lease": 7}
    with pytest.raises(rules.RentalError, match="already sent"):
        rental.send(options(folder, approved=rental.approval_code(folder, "lease")))


def test_sandbox_key_never_emails_people(tmp_path, details, monkeypatch):
    folder = folder_with(tmp_path, details)
    monkeypatch.setattr(docuseal, "is_sandbox", lambda: True)
    monkeypatch.setattr(docuseal, "send", lambda *a: pytest.fail("sent"))
    rental.build(options(folder))
    with pytest.raises(rules.RentalError, match="sandbox key"):
        rental.send(options(folder, approved=rental.approval_code(folder, "lease")))
    assert not (folder / "sent.json").exists()


def test_changed_details_need_a_new_build(tmp_path, details, monkeypatch):
    folder = folder_with(tmp_path, details)
    monkeypatch.setattr(docuseal, "send", lambda *a: pytest.fail("sent"))
    rental.build(options(folder))
    code = rental.approval_code(folder, "lease")
    changed = copy.deepcopy(details)
    changed["rent"]["amount"] = 1200
    folder_with(tmp_path, changed)
    with pytest.raises(rules.RentalError, match="details changed"):
        rental.send(options(folder, approved=code))


def test_unsigned_lease_is_not_fetched(tmp_path, monkeypatch):
    (tmp_path / "sent.json").write_text('{"lease": 7}')
    monkeypatch.setattr(docuseal, "submission", lambda _: {"status": "pending"})
    with pytest.raises(rules.RentalError, match="not everyone has signed"):
        rental.fetch(options(tmp_path))


def test_rentals_stay_out_of_git(tmp_path):
    (tmp_path / ".git").mkdir()
    with pytest.raises(rules.RentalError, match="inside a git repository"):
        rental.new(Namespace(folder=str(tmp_path / "home")))


def test_built_pdf_has_no_leftover_form_fields(details):
    doc, _ = forms.build_lease(details, TERMS)
    assert not any(list(page.widgets() or []) for page in pymupdf.open("pdf", doc.tobytes()))
