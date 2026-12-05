from datetime import date

from rules import Gate, GateInput, cutoff, eligible, gate, match_alerts, months_before, renewal_due, use_headless

TODAY = date(2026, 12, 4)
YESTERDAY = date(2026, 12, 3)


def gate_for(**changes) -> Gate:
    values = {"today": TODAY, "online": True, "lock_held": False, "manual": False, "last_sync_ok": YESTERDAY, "last_failure": None}
    return gate(GateInput(**{**values, **changes}))


def test_mac_on_in_the_morning_runs_the_daily_sync():
    assert gate_for() is Gate.RUN


def test_first_run_ever_runs():
    assert gate_for(last_sync_ok=None) is Gate.RUN


def test_already_synced_today_does_not_sign_in_again():
    assert gate_for(last_sync_ok=TODAY) is Gate.SYNCED_TODAY


def test_manual_run_after_the_daily_sync_runs():
    assert gate_for(last_sync_ok=TODAY, manual=True) is Gate.RUN


def test_next_trigger_on_a_failed_day_does_not_sign_in():
    assert gate_for(last_failure=TODAY) is Gate.FAILED_TODAY


def test_failure_yesterday_does_not_block_today():
    assert gate_for(last_failure=YESTERDAY) is Gate.RUN


def test_owner_running_by_hand_on_a_failed_day_is_asked_first():
    assert gate_for(last_failure=TODAY, manual=True) is Gate.ASK_OWNER


def test_overlapping_start_exits_without_signing_in():
    assert gate_for(lock_held=True, manual=True) is Gate.LOCKED


def test_offline_does_not_sign_in():
    assert gate_for(online=False) is Gate.OFFLINE


def test_grid_outside_the_window_is_not_touched():
    assert not renewal_due(date(2027, 7, 14), date(2027, 4, 14))


def test_grid_inside_the_window_is_renewed():
    assert renewal_due(date(2027, 7, 14), date(2027, 4, 15))
    assert renewal_due(date(2027, 7, 14), date(2027, 7, 20))


def test_default_cut_off_is_three_months_back():
    assert cutoff(TODAY) == date(2026, 9, 4)


def test_cut_off_clamps_to_the_end_of_a_short_month():
    assert months_before(date(2026, 5, 31), 3) == date(2026, 2, 28)
    assert months_before(date(2026, 2, 15), 3) == date(2025, 11, 15)


def test_owner_sets_a_cut_off():
    assert cutoff(TODAY, date(2026, 6, 1)) == date(2026, 6, 1)


def test_default_cut_off_fetches_only_the_recent_letter():
    limit = cutoff(TODAY)
    assert not eligible(date(2026, 8, 4), limit)
    assert eligible(date(2026, 11, 4), limit)
    assert eligible(limit, limit)


def test_alert_matched_by_a_letter_within_two_days():
    result = match_alerts({"a1": date(2026, 11, 5)}, [date(2026, 11, 3)])
    assert result.matched == ["a1"] and result.unmatched == []


def test_alert_with_no_letter_is_unmatched():
    result = match_alerts({"a1": date(2026, 11, 5)}, [date(2026, 10, 20)])
    assert result.unmatched == ["a1"]


def test_sixth_sign_in_of_the_day_is_refused_even_by_hand():
    assert gate_for(manual=True, sign_ins_today=5) is Gate.DAILY_CAP


def test_fifth_sign_in_of_the_day_is_allowed_by_hand():
    assert gate_for(manual=True, last_sync_ok=TODAY, sign_ins_today=4) is Gate.RUN


def test_headless_is_the_default_until_cra_rejects_it():
    assert use_headless(None, None) is True


def test_a_headless_rejection_switches_to_the_window():
    assert use_headless(None, date(2026, 12, 5)) is False


def test_owner_choice_overrides_the_recorded_rejection():
    assert use_headless(True, date(2026, 12, 5)) is True and use_headless(False, None) is False
