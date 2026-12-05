from datetime import date

import pytest

from ledger import Ledger, LedgerError, holds_identifier

TODAY = date(2026, 12, 4)
ANALYSIS = {"type": "Notice of assessment", "summary": "Refund of $412.00 issued.", "action": "none", "deadline": None, "amount": "$412.00"}


def pdf(tmp_path, name, body=b"%PDF-1.7 letter"):
    path = tmp_path / name
    path.write_bytes(body)
    return path


def test_new_letter_gets_one_entry_keyed_by_hash(tmp_path):
    ledger = Ledger(tmp_path / "index.json")
    digest, new = ledger.add_pdf(pdf(tmp_path, "2026-11-03_noa.pdf"), "2026-11-03|NOA", date(2026, 11, 3), "NOA")
    assert new and len(digest) == 64
    assert ledger.pending() == {digest: ledger.letters[digest]}


def test_same_letter_saved_twice_keeps_one_entry_and_removes_the_duplicate(tmp_path):
    ledger = Ledger(tmp_path / "index.json")
    ledger.add_pdf(pdf(tmp_path, "a.pdf"), "k", date(2026, 11, 3), "NOA")
    duplicate = pdf(tmp_path, "b.pdf")
    _, new = ledger.add_pdf(duplicate, "k2", date(2026, 11, 3), "NOA")
    assert not new and not duplicate.exists() and len(ledger.letters) == 1


def test_letter_already_in_the_ledger_is_known_before_opening(tmp_path):
    ledger = Ledger(tmp_path / "index.json")
    ledger.add_pdf(pdf(tmp_path, "a.pdf"), "2026-11-03|NOA", date(2026, 11, 3), "NOA")
    assert ledger.knows("2026-11-03|NOA") and not ledger.knows("2026-11-04|CCB")


def test_informational_letter_is_done(tmp_path):
    ledger = Ledger(tmp_path / "index.json")
    digest, _ = ledger.add_pdf(pdf(tmp_path, "a.pdf"), "k", date(2026, 11, 3), "NOA")
    ledger.record_analysis(digest, ANALYSIS, TODAY)
    assert ledger.letters[digest]["status"] == "done" and ledger.pending() == {}


def test_new_letter_needing_payment_is_open_with_its_deadline(tmp_path):
    ledger = Ledger(tmp_path / "index.json")
    digest, _ = ledger.add_pdf(pdf(tmp_path, "a.pdf"), "k", date(2026, 11, 3), "Balance")
    ledger.record_analysis(digest, {**ANALYSIS, "action": "pay", "deadline": "2027-01-15", "amount": "$300.00"}, TODAY)
    assert ledger.open_actions() == [(digest, ledger.letters[digest])]
    assert ledger.letters[digest]["deadline"] == "2027-01-15"


def test_later_runs_reuse_the_analysis(tmp_path):
    ledger = Ledger(tmp_path / "index.json")
    digest, _ = ledger.add_pdf(pdf(tmp_path, "a.pdf"), "k", date(2026, 11, 3), "NOA")
    ledger.record_analysis(digest, ANALYSIS, TODAY)
    with pytest.raises(LedgerError):
        ledger.record_analysis(digest, ANALYSIS, TODAY)


def test_letter_showing_a_sin_is_not_stored(tmp_path):
    ledger = Ledger(tmp_path / "index.json")
    digest, _ = ledger.add_pdf(pdf(tmp_path, "a.pdf"), "k", date(2026, 11, 3), "NOA")
    with pytest.raises(LedgerError):
        ledger.record_analysis(digest, {**ANALYSIS, "summary": "SIN 123 456 789 assessed"}, TODAY)


def test_amounts_and_dates_are_not_mistaken_for_a_sin():
    assert not holds_identifier("Refund $1,234.56 on 2026-11-03, reference 12345678")
    assert holds_identifier("123-456-789")


def test_unseparated_reference_numbers_are_allowed():
    assert not holds_identifier("Reference number: 041655353")


def test_mark_done_removes_it_from_open_actions(tmp_path):
    ledger = Ledger(tmp_path / "index.json")
    digest, _ = ledger.add_pdf(pdf(tmp_path, "2026-11-03_balance.pdf"), "k", date(2026, 11, 3), "Balance")
    ledger.record_analysis(digest, {**ANALYSIS, "action": "pay", "deadline": "2027-01-15"}, TODAY)
    ledger.mark_done("2026-11-03_bal")
    assert ledger.open_actions() == []


def test_open_actions_are_sorted_by_deadline(tmp_path):
    ledger = Ledger(tmp_path / "index.json")
    late, _ = ledger.add_pdf(pdf(tmp_path, "a.pdf", b"late"), "a", date(2026, 11, 1), "A")
    soon, _ = ledger.add_pdf(pdf(tmp_path, "b.pdf", b"soon"), "b", date(2026, 11, 2), "B")
    ledger.record_analysis(late, {**ANALYSIS, "action": "respond", "deadline": "2027-03-01"}, TODAY)
    ledger.record_analysis(soon, {**ANALYSIS, "action": "pay", "deadline": "2027-01-01"}, TODAY)
    assert [digest for digest, _ in ledger.open_actions()] == [soon, late]


def test_ledger_survives_a_save_and_reload(tmp_path):
    ledger = Ledger(tmp_path / "index.json")
    digest, _ = ledger.add_pdf(pdf(tmp_path, "a.pdf"), "k", date(2026, 11, 3), "NOA")
    ledger.save()
    assert Ledger(tmp_path / "index.json").letters[digest]["cra_key"] == "k"
