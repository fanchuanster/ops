from datetime import date

from account import parse_accounts, parse_payments, parse_savings

SAVINGS = """Registered Retirement Savings Plan (RRSP)
Deduction limit
RRSP deduction limit for 2026:$21,000.00
RRSP contribution room for 2026:$20,250.00 Warning
Unused RRSP contributions available to deduct for 2026: $777.00
Tax Free Savings Account (TFSA)
2026 TFSA contribution room: $9,876.54 Warning
As of January 1, 2026
View TFSA details
First Home Savings Account (FHSA)
2026 FHSA participation room: not available
Warning Tag
As of January 1st, 2026"""

ACCOUNTS = """Account balance and statement of account
Income tax balance: $0.00
Statement of account
Available payment(s)
Balance: $42.10 Credit
Transfer payments in real time"""

PAYMENTS = """July 2026 - June 2027
Date\t$ Amount\tStatus
April 5, 2027\t250.00\tExpected
January 5, 2027\t250.00\tExpected
October 5, 2026\t250.00\tIssued
September 4, 2026\t250.00\tIssued
July 2025 - June 2026
June 5, 2026\t533.00\tIssued
October 3, 2025\t266.50\tIssued
July 4, 2025\t266.50\tIssued"""


def test_savings_page_gives_rrsp_tfsa_and_fhsa():
    figures = parse_savings(SAVINGS)
    assert figures["rrsp_deduction_limit"] == "$21,000.00"
    assert figures["rrsp_contribution_room"] == "$20,250.00"
    assert figures["tfsa_room"] == "$9,876.54"
    assert figures["tfsa_as_of"] == "January 1, 2026"


def test_figure_not_shown_is_none_rather_than_zero():
    assert parse_savings(SAVINGS)["fhsa_room"] is None


def test_accounts_page_gives_balance_and_available_credit():
    assert parse_accounts(ACCOUNTS) == {"balance": "$0.00", "available_credit": "$42.10"}


def test_only_issued_payments_from_the_last_year_are_kept():
    payments = parse_payments(PAYMENTS, "Canada Groceries and Essentials Benefit", date(2026, 12, 4))
    assert [payment["date"] for payment in payments] == ["2026-10-05", "2026-09-04", "2026-06-05"]
    assert payments[0] == {"date": "2026-10-05", "program": "Canada Groceries and Essentials Benefit", "amount": "$250.00"}
