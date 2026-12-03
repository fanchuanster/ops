from datetime import date

from payslips import dates_in, latest, pay_date, payslip_name


def test_dates_in_reads_the_common_layouts():
    text = "2026-11-28 | 28 Nov 2026 | 28 November 2026 | Nov 28, 2026 | November 28, 2026 | 28/11/2026"
    assert set(dates_in(text)) == {date(2026, 11, 28)}
    assert len(dates_in(text)) == 6


def test_pay_date_is_the_latest_date_in_a_row():
    assert pay_date("Period 01 Nov 2026 - 15 Nov 2026\nPaid 20 Nov 2026\nDownload") == date(2026, 11, 20)


def test_pay_date_is_none_without_a_date():
    assert pay_date("Download PDF") is None


def test_impossible_slash_date_is_ignored():
    assert dates_in("31/02/2026") == []


def test_latest_picks_newest_first_and_skips_undated_rows():
    rows = [(date(2026, 10, 30), 0), (None, 1), (date(2026, 11, 27), 2), (date(2026, 11, 13), 3)]
    assert latest(rows, 2) == [(date(2026, 11, 27), 2), (date(2026, 11, 13), 3)]


def test_latest_keeps_the_first_row_of_a_repeated_date():
    assert latest([(date(2026, 11, 27), 4), (date(2026, 11, 27), 1)], 1) == [(date(2026, 11, 27), 1)]


def test_payslip_name_sorts_by_date():
    assert payslip_name(date(2026, 11, 27)) == "payslip_20261127.pdf"
