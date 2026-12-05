from datetime import date

from mail import Row, pdf_name, to_rows, wanted

RAW = [
    {"title": "Available Payments Summary", "date": "2026-10-22", "reference": "", "unread": True},
    {"title": "Notice of assessment (HTML version)", "date": "2026-08-20", "reference": "0212026858", "unread": False},
    {"title": "Notice of assessment", "date": "2026-08-20", "reference": "041655353", "unread": False},
    {"title": "PAD agreement letter", "date": "2026-01-14", "reference": "", "unread": True},
    {"title": "", "date": "", "reference": "", "unread": False},
]
LIMIT = date(2026, 8, 1)


def test_rows_without_a_date_are_dropped():
    assert len(to_rows(RAW)) == 4


def test_only_letters_after_the_cut_off_and_not_html_copies_are_wanted():
    titles = [row.title for row in wanted(to_rows(RAW), LIMIT, lambda key: False)]
    assert titles == ["Available Payments Summary", "Notice of assessment"]


def test_a_letter_already_in_the_ledger_is_not_wanted():
    rows = to_rows(RAW)
    known = {rows[0].key}
    assert [row.title for row in wanted(rows, LIMIT, known.__contains__)] == ["Notice of assessment"]


def test_key_includes_the_reference_number():
    assert Row("Notice of assessment", date(2026, 8, 20), "041655353", False).key == "2026-08-20|Notice of assessment|041655353"


def test_pdf_is_named_by_date_and_type():
    assert pdf_name(Row("Notice of reassessment", date(2026, 8, 17), "", False)) == "2026-08-17_notice-of-reassessment.pdf"


def test_at_most_n_newest_letters_are_wanted():
    rows = [Row(f"Letter {n}", date(2026, 10, n), str(n), False) for n in range(1, 6)]
    chosen = wanted(rows, date(2026, 1, 1), lambda key: False, most=2)
    assert [row.day.day for row in chosen] == [5, 4]
