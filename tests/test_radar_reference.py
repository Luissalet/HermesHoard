"""The price a radar offer is compared with: a chain's outside seller or a misfiled pack must not set it."""

import time

from tantalus_hoard.db import Database
from tantalus_hoard.radar import stocktcg as st
from tantalus_hoard.radar.core import Radar

NOW = 1_800_000_000.0


def radar_with(tmp_path, rows):
    db = Database(tmp_path / "radar.db")
    for index, (slug, chain, price, age_days) in enumerate(rows):
        seen = NOW - age_days * 86400
        db.execute("INSERT INTO radar_offers(watcher_id, okey, store, store_slug, chain, product_key, price, first_seen_ts, last_seen_ts, last_change_ts) "
                   "VALUES ('w', ?, ?, ?, ?, 'box', ?, ?, ?, ?)", (f"{slug}|{index}", slug, slug, chain, price, seen, seen, seen))
    return Radar(db, None, None, None, lambda key, default=None: default, lambda key, value: None, clock=lambda: NOW)


def offer(slug="small", fmt="", price=60.0):
    return st.RadarOffer(source="test", store=slug, store_slug=slug, title="Example box", url="", state="IN_STOCK", price=price, product_key="box", fmt=fmt)


def test_a_chain_never_vouches_for_its_own_price(tmp_path):
    radar = radar_with(tmp_path, [("carrefour", 1, 189.0, 0)])
    assert radar.reference({"id": "w", "config": {}}, offer("carrefour", price=189.0)) == (None, "")


def test_outside_sellers_and_misfiled_packs_are_left_out(tmp_path):
    radar = radar_with(tmp_path, [("carrefour", 1, 189.0, 0), ("game", 1, 59.99, 0), ("fnac", 1, 6.99, 0), ("eci", 1, 64.99, 0)])
    assert radar.reference({"id": "w", "config": {}}, offer(fmt="ETB")) == (59.99, "chain")


def test_a_lone_chain_price_far_above_the_shops_is_not_the_reference(tmp_path):
    shops = [("one", 0, 60.0, 0), ("two", 0, 64.0, 0), ("three", 0, 70.0, 0)]
    radar = radar_with(tmp_path, [("carrefour", 1, 139.0, 0), *shops])
    assert radar.reference({"id": "w", "config": {}}, offer("other")) == (64.0, "shops")


def test_old_prices_count_only_without_newer_ones_and_the_msrp_is_the_fallback(tmp_path):
    radar = radar_with(tmp_path, [("game", 1, 30.0, 400), ("eci", 1, 45.0, 1)])
    assert radar.reference({"id": "w", "config": {}}, offer()) == (45.0, "chain")
    empty = radar_with(tmp_path / "other", [])
    assert empty.reference({"id": "w", "config": {"policies": {"msrp": 54.99}}}, offer()) == (54.99, "msrp")
