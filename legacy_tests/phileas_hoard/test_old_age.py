"""Old parcels: late is said once, silence closes them without a word, and a mail brings them back."""

from __future__ import annotations

import pytest

import mails as M
from conftest import tool

T0, D = M.T0, M.D


def parcel(svc, label="Slow", status="in_transit", idle=0, **fields):
    s = svc.store.create_shipment(label=label, merchant=label, source=fields.pop("source", "mail"), carrier="seur", status=status, status_ts=T0 - idle * D, shipped_ts=T0 - idle * D,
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
    ({"status": "in_transit"}, 29, False),
    ({"status": "in_transit"}, 31, True),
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
