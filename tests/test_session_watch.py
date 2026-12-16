"""A saved login is announced before it expires and once when it is lost."""

from types import SimpleNamespace

from tantalus_hoard.session_watch import DAY, SessionWatch, read_session

NOW = 1_800_000_000.0


def watch(settings, events, now, lang="es"):
    store = SimpleNamespace(recent_event=lambda key, since: next((e for e in events if e["dedupe_key"] == key and e["detected_at"] >= since), None),
                            add_event=lambda event: events.append(event) or event)
    return SessionWatch(store, lambda event: None, lambda key, default=None: settings.get(key, default), settings.__setitem__,
                        lang=lambda: lang, clock=lambda: now[0])


def test_the_session_is_read_from_its_cookies_without_the_value():
    assert read_session("x", [{"name": "auth_token", "expires": NOW, "value": "secret"}]) == (True, NOW)
    assert read_session("x", [{"name": "ct0", "expires": NOW}]) == (False, None)
    assert read_session("facebook", [{"name": "c_user", "expires": NOW + 9}, {"name": "xs", "expires": NOW + 5}]) == (True, NOW + 5)
    assert read_session("x", [{"name": "auth_token", "expires": -1}]) == (True, None)


def test_it_warns_a_week_and_a_day_before_and_when_it_is_gone():
    settings, events, now = {}, [], [NOW]
    sessions = watch(settings, events, now)
    ends = NOW + 20 * DAY
    sessions.observe("x", True, ends)
    assert not events and sessions.status("x")["session_days_left"] == 20
    now[0] = NOW + 14 * DAY
    sessions.observe("x", True, ends)
    sessions.observe("x", True, ends)
    assert [e["severity"] for e in events] == ["medium"] and "caduca el" in events[0]["title"] and "6 días" in events[0]["summary"]
    now[0] = NOW + 19.5 * DAY
    sessions.observe("x", True, ends)
    assert [e["severity"] for e in events] == ["medium", "high"]
    now[0] = ends + DAY
    sessions.observe("x", False)
    sessions.observe("x", False)
    assert len(events) == 3 and "cerrado" in events[2]["title"]
    sessions.observe("facebook", False)
    assert len(events) == 3
