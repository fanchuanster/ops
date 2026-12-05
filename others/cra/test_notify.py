import notify


def capture(monkeypatch):
    sent = []
    monkeypatch.setattr(notify, "notify", lambda message, urgent=False: sent.append((message, urgent)))
    return sent


def test_quiet_day_raises_no_notification(monkeypatch):
    sent = capture(monkeypatch)
    assert notify.notify_results([], [], None, None) == [] and sent == []


def test_new_action_letter_names_its_type_and_deadline(monkeypatch):
    capture(monkeypatch)
    letter = {"type": "Notice of reassessment", "action": "pay", "deadline": "2027-01-15"}
    assert notify.notify_results([letter], [], None, None) == ["Notice of reassessment: pay by 2027-01-15"]


def test_payment_and_renewal_each_notify(monkeypatch):
    capture(monkeypatch)
    payment = {"program": "Ontario trillium benefit", "amount": "$100.00", "date": "2026-12-10"}
    messages = notify.notify_results([], [payment], "2028-10-20", None)
    assert messages == ["Ontario trillium benefit $100.00 on 2026-12-10", "Passcode grid renewed, new one expires 2028-10-20"]


def test_failure_is_urgent(monkeypatch):
    sent = capture(monkeypatch)
    notify.notify_results([], [], None, "CRA rejected the passcode grid answer")
    assert sent == [("Sync failed: CRA rejected the passcode grid answer", True)]
