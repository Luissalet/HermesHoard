"""Old parcels: late is said once, silence closes them without a word, and a mail brings them back."""

from __future__ import annotations

import pytest

import mails as M
from .conftest import tool
from phileas_hoard import eta as eta_mod

T0, D = M.T0, M.D


def parcel(svc, label="Slow", status="in_transit", idle=0, **fields):
    s = svc.store.create_shipment(label=label, merchant=fields.pop("merchant", label), source=fields.pop("source", "mail"), carrier="seur", status=status, status_ts=T0 - idle * D, shipped_ts=T0 - idle * D,
                                  created_ts=T0 - idle * D, **fields)
    svc.store.update_shipment(s["id"], last_change_ts=T0 - idle * D)
    svc.engine.recompute_eta(s["id"], quiet=True)
    return s["id"]


def nights(svc, clock, n):
    for _ in range(n):
        clock.advance(D)
        svc.engine.housekeeping()


def test_a_late_parcel_is_announced_once_and_not_every_night(svc, clock):
    ids = [parcel(svc, f"Shop {i}") for i in range(5)]
    svc.engine.housekeeping()
    svc.notifier.sent.clear()
    nights(svc, clock, 25)
    by_parcel = {i: [e["type"] for e, _ in svc.notifier.sent if e["shipment_id"] == i] for i in ids}
    assert all(kinds.count("eta_change") <= 1 and kinds.count("stale") <= 1 for kinds in by_parcel.values()), by_parcel


def test_a_new_date_from_somebody_is_still_news(svc, clock):
    sid = parcel(svc)
    svc.engine.housekeeping()
    nights(svc, clock, 12)
    svc.notifier.sent.clear()
    svc.store.update_shipment(sid, merchant_eta_from="2030-01-10", merchant_eta_to="2030-01-10")
    svc.engine.recompute_eta(sid)
    assert svc.notifier.types() == ["eta_change"]


@pytest.mark.parametrize("fields, days, closes", [
    ({"status": "in_transit"}, 9, False),
    ({"status": "in_transit"}, 20, True),
    ({"status": "in_transit", "tracking_number": "LX000000005JP"}, 29, False),
    ({"status": "ordered", "merchant": "Instant Gaming"}, 3, True),
    ({"status": "ordered"}, 31, True),
    ({"status": "in_transit", "origin_country": "CN"}, 45, False),
    ({"status": "in_transit", "origin_country": "CN"}, 61, True),
    ({"status": "customs"}, 45, False),
    ({"status": "out_for_delivery", "tracking_number": "X1", "out_for_delivery_ts": T0 - 3 * D}, 3, False),
    ({"status": "out_for_delivery", "tracking_number": "X2", "out_for_delivery_ts": T0 - 5 * D}, 5, True),
    ({"status": "in_transit", "source": "manual"}, 200, False),
])
def test_when_silence_closes_a_parcel(svc, fields, days, closes):
    sid = parcel(svc, idle=days, **fields)
    out = svc.engine.housekeeping()
    row = svc.store.shipment(sid)
    assert out["closed"] == int(closes) and bool(row["history_only"]) is closes


def test_a_parcel_expected_later_waits_for_its_day(svc):
    from datetime import date, timedelta
    ahead = (date.fromtimestamp(T0) + timedelta(days=20)).isoformat()
    sid = parcel(svc, status="ordered", idle=50, merchant_eta_from=ahead, merchant_eta_to=ahead)
    svc.engine.housekeeping()
    assert not svc.store.shipment(sid)["history_only"]


def test_closing_is_silent_and_leaves_nothing_active(svc):
    for i in range(25):
        parcel(svc, f"Shop {i}", idle=40 + i)
    svc.notifier.sent.clear()
    assert svc.engine.housekeeping()["closed"] == 25
    assert svc.notifier.sent == [] and svc.store.shipments(archived=False, history_only=False, active=True) == []


def test_a_mail_brings_a_closed_parcel_back_as_it_was(svc, clock):
    svc.engine.ingest([M.PCS_SHIPPED])
    sid = svc.store.by_number(M.UPS)["id"]
    clock.advance(45 * D)
    svc.engine.housekeeping()
    assert svc.store.shipment(sid)["archived"]
    svc.engine.ingest([{**M.PCS_SHIPPED, "message_id": "<again@x>", "ts": clock(), "subject": "Tu pedido está en reparto"}])
    row = svc.store.shipment(sid)
    assert not row["archived"] and not row["history_only"] and row["status"] == "out_for_delivery"


def test_the_person_keeps_one_waiting(svc):
    sid = parcel(svc, idle=45)
    svc.engine.housekeeping()
    tool(svc, "shipment_update", shipment=sid, archived=False)
    assert svc.engine.housekeeping()["closed"] == 0
    row = svc.store.shipment(sid)
    assert row["status"] == "in_transit" and not row["history_only"] and not row["archived"]


def test_a_late_parcel_says_the_day_it_was_due_and_asks_once(svc, clock):
    sid = parcel(svc, idle=11)
    svc.engine.housekeeping()
    card = svc.card(svc.store.shipment(sid))
    due, days = card["due"], card["overdue_days"]
    assert card["late"] and days >= 3 and card["asks"]
    clock.advance(D)
    svc.engine.housekeeping()
    later = svc.card(svc.store.shipment(sid))
    assert later["due"] == due and later["overdue_days"] == days + 1            # its estimate moves with the days, the day it was due does not
    assert not tool(svc, "shipment_waiting", shipment=sid)["shipment"]["asks"]
    nights(svc, clock, 9)
    assert not svc.store.shipment(sid)["history_only"] and not svc.card(svc.store.shipment(sid))["asks"]
    nights(svc, clock, 4)
    assert svc.store.shipment(sid)["history_only"]


def test_doubtful_mails_nobody_decided_about_leave_the_queue(svc, clock):
    for i, days in enumerate((2, 40)):
        svc.store.save_mail({"message_id": f"<m{i}@x>", "ts": T0 - days * D, "from_address": "a@example.com", "subject": "Pedido"}, kind="maybe", score=2, facts={}, shipment_id=None, state="new")
    assert svc.engine.housekeeping()["mails_put_away"] == 1
    assert [m["message_id"] for m in svc.store.mails(kind=["maybe"], state=["new"], limit=9)] == ["<m0@x>"]


def test_the_estimate_never_writes_back_an_older_purchase(svc, monkeypatch):
    """The purchase and its receipts live beside the estimate: recorded while the estimate is being worked out, they stay."""
    store, engine = svc.store, svc.engine
    sid = store.create_shipment(label="Cable", status="in_transit", extra={"note": "kept"})["id"]
    real = eta_mod.estimate

    def slow(*args, **kwargs):
        store.update_shipment(sid, touch=False, note={"purchase_order": {"receipts": [{"id": "first"}]}})
        return real(*args, **kwargs)

    monkeypatch.setattr(eta_mod, "estimate", slow)
    revision = store.shipment(sid)["updated_ts"]
    engine.recompute_eta(sid, quiet=True)
    assert store.shipment(sid)["updated_ts"] == revision, "an estimate is not an edit"
    extra = store.shipment(sid)["extra"]
    assert extra["purchase_order"] == {"receipts": [{"id": "first"}]} and extra["note"] == "kept" and "due" in extra
    engine.still_waiting(sid)
    store.update_shipment(sid, forget=("note",))
    extra = store.shipment(sid)["extra"]
    assert extra["kept_ts"] and "note" not in extra and extra["purchase_order"]["receipts"]


def test_the_list_calls_today_only_what_is_expected_today(svc):
    """The estimate of a late parcel is always «today», and a window of weeks says nothing of today; an unknown carrier has no name."""
    day = svc.engine.today().isoformat()
    far = parcel(svc, "Far")
    now = parcel(svc, "Now", carrier_eta_from=day, carrier_eta_to=day)
    late = parcel(svc, "Late", idle=9, carrier_eta_from="2020-01-01", carrier_eta_to="2020-01-01")
    svc.store.update_shipment(far, eta_likely=day, eta_from=day, eta_to="2999-01-01", carrier="other")
    dash = svc.dashboard()
    assert [c["id"] for c in dash["today_list"]] == [now]
    assert {late, far} <= {c["id"] for c in dash["active"]}
    assert svc.card(svc.store.shipment(far))["carrier_name"] == ""
