"""A proposal over a field Hermes does not write fails and says why, instead of being shown as kept."""
from test_hermes_family import call, client, trip  # noqa: F401 - the fixtures


def propose(c, uri, changes):
    pid = call(c, "proposal_open", uri=uri, request="Cambia el viaje", extra={"agent": "faustus", "session": "s9"})["id"]
    call(c, "proposal_add", proposal=pid, changes=changes)
    got = c.get(f"/api/family/proposals/{pid}").json()
    got = got.get("proposal", got)
    return c.post(f"/api/family/proposals/{pid}/decide", json={"keep": [x["n"] for x in got["changes"]]}).json()


def test_a_field_that_does_not_exist_is_not_kept(client, trip):  # noqa: F811
    ident = trip if isinstance(trip, str) else trip[0]
    done = propose(client, f"hoard://hermes/trip/{ident}", [{"path": "end_date", "after": "2027-01-09"}, {"path": "notes", "after": "Llave en recepción."}])
    assert len(done["kept"]) == 1 and len(done["failed"]) == 1
    assert "reservas" in done["failed"][0]["error"]
    now = call(client, "trip_get", trip=ident)["trip"]
    assert now["notes"] == "Llave en recepción." and now["end_date"] != "2027-01-09"
