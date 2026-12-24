"""A trip made by hand keeps the days it was given while its bookings do not tell the whole of it."""
from datetime import date, timedelta

from test_hermes_family import call, client  # noqa: F401 - the fixture


def day(n):
    return (date.today() + timedelta(days=n)).isoformat()


def dates(c, trip):
    got = call(c, "trip_get", trip=trip)["trip"]
    return got["start_date"], got["end_date"], got["status"]


def make(c, **over):
    trip = call(c, "trip_create", title="Oporto", start_date=day(-1), end_date=day(4))["trip"]["id"]
    call(c, "segment_add", trip=trip, kind="flight", number="VY8468", from_code="VLC", to_code="OPO", dep_local=f"{over.get('out', day(-1))}T13:25")
    return trip


def test_with_only_the_way_out_the_trip_is_still_on_the_next_day(client):  # noqa: F811
    trip = make(client)
    assert dates(client, trip) == (day(-1), day(4), "ongoing")
    agenda = client.get("/shipments/api/family/agenda", params={"from": day(-3), "to": day(7)}).text
    assert "VY8468" in agenda and "Oporto" in agenda


def test_the_way_back_decides_the_last_day(client):  # noqa: F811
    trip = make(client)
    call(client, "segment_add", trip=trip, kind="flight", number="VY8469", from_code="OPO", to_code="VLC", dep_local=f"{day(3)}T18:00")
    assert dates(client, trip)[:2] == (day(-1), day(3))


def test_bookings_for_other_days_altogether_win(client):  # noqa: F811
    trip = make(client, out=day(20))
    assert dates(client, trip)[:2] == (day(20), day(20))


def test_an_empty_trip_keeps_its_days_when_another_trip_gets_a_booking(client):  # noqa: F811
    empty = call(client, "trip_create", title="Sin reservas", start_date=day(40), end_date=day(44))["trip"]["id"]
    make(client)
    assert dates(client, empty) == (day(40), day(44), "upcoming")
