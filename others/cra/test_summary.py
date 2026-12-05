from summary import describe_figure, diff

PAYMENT = {"date": "2026-11-20", "program": "Canada child benefit", "amount": "$412.00"}


def summary(**figures):
    base = {"tfsa_room": "$7,000.00", "rrsp_deduction_limit": "$20,000.00", "fhsa_room": None, "balance": "$0.00"}
    return {"read_at": "2026-12-04", "figures": {**base, **figures}, "payments": []}


def test_no_change_is_reported_as_unchanged():
    assert diff(summary(), summary()).unchanged


def test_new_benefit_payment_is_reported():
    current = {**summary(), "payments": [PAYMENT]}
    assert diff(summary(), current).new_payments == [PAYMENT]


def test_known_payment_is_not_reported_again():
    previous = {**summary(), "payments": [PAYMENT]}
    assert diff(previous, previous).unchanged


def test_changed_figure_is_reported_with_old_and_new_values():
    assert diff(summary(), summary(balance="$120.00")).changed == [("balance", "$0.00", "$120.00")]


def test_figure_not_shown_is_not_available_rather_than_zero():
    assert describe_figure("fhsa_room", None) == "not available"
    assert diff(summary(fhsa_room=None), summary(fhsa_room="$0.00")).changed == [("fhsa_room", None, "$0.00")]


def test_first_summary_is_a_baseline_and_reports_nothing():
    assert diff(None, {**summary(), "payments": [PAYMENT]}).unchanged
