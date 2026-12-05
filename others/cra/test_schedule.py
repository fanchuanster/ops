from datetime import date

from schedule import DAILY, WATCHER, daily_plist, watcher_plist, window_start

EXPIRES = date(2027, 7, 14)


def test_window_opens_90_days_before_expiry():
    assert window_start(EXPIRES) == date(2027, 4, 15)


def test_watcher_fires_on_the_window_start_date():
    plist = watcher_plist(EXPIRES)
    assert plist["Label"] == WATCHER
    assert plist["StartCalendarInterval"] == {"Month": 4, "Day": 15, "Hour": 10, "Minute": 0}
    assert plist["ProgramArguments"][-1] == "renew"


def test_daily_agent_runs_every_day():
    plist = daily_plist()
    assert plist["Label"] == DAILY
    assert plist["StartCalendarInterval"] == {"Hour": 10, "Minute": 0}


def test_new_expiry_moves_the_watcher():
    assert watcher_plist(date(2028, 10, 20))["StartCalendarInterval"]["Month"] == 7
