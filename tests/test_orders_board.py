from datetime import datetime, timezone

from legacy_tests.phileas_hoard.conftest import clock, config, fake_mail, no_family_hub, svc, tool
from phileas_hoard.carriers.tz import madrid


def test_order_categories_search_priority_and_privacy(svc):
    add = svc.store.create_shipment
    day = datetime.fromtimestamp(svc.clock(), madrid()).date().isoformat()
    add(label="En camino", status="in_transit", eta_likely=day)
    add(label="Recibido", status="delivered", eta_likely=day)
    add(label="Devuelto", status="returned", eta_likely=day)
    add(label="Archivado", status="unknown", archived=True)
    add(label="En reparto", status="out_for_delivery")
    add(label="Sin respuesta", status="unknown", fail_count=4)
    add(label="Retenido", status="available_for_pickup", merchant="Almacén Sur", pickup_code="secret-code",
        tracking_number="private-tracking", order_ref="private-order", pickup_deadline=day, eta_likely=day)
    data = tool(svc, "orders_board")
    assert data["counts"] == {"active": 4, "past": 3, "today": 2, "attention": 2, "all": 7}
    assert data["items"][0]["action"]["days_left"] == 0
    assert "private-" not in str(data) and "secret-code" not in str(data)
    for query in ("almacen sur", "private-order", "private-tracking"):
        assert tool(svc, "orders_board", query=query)["total"] == 1
    assert not any(i["eta"] for i in tool(svc, "orders_board", section="past")["items"])
    assert tool(svc, "orders_board", section="attention", limit=1, offset=1)["items"][0]["stalled"]


def test_selected_route_has_only_recorded_stops_and_belongs_to_page(svc):
    sid = svc.store.create_shipment(status="in_transit", last_location="Norte")["id"]
    other = svc.store.create_shipment(status="ordered")["id"]
    for i in range(10):
        svc.store.add_event(sid, ts=svc.clock() - 10 + i, status="in_transit", description="private", location=str(i))
    route = tool(svc, "orders_board", shipment_id=sid)["route"]
    assert route["more"] and len(route["stops"]) == 8
    assert route["stops"][0]["location"] == "9" and "private" not in str(route)
    assert not tool(svc, "orders_board", shipment_id=other)["route"]["stops"]
    assert not tool(svc, "orders_board", shipment_id=sid, section="past")["route"]


def test_today_does_not_repeat_yesterdays_dispatch(svc, clock):
    clock.t = datetime(2026, 6, 4, 21, 58, tzinfo=timezone.utc).timestamp()
    svc.store.create_shipment(status="out_for_delivery", status_ts=svc.clock())
    assert tool(svc, "orders_board", section="today")["total"] == 1
    clock.advance(180)
    data = tool(svc, "orders_board", section="today")
    assert data["today"] == "2026-06-05" and not data["total"] and data["counts"]["active"] == 1


def test_generated_label_remains_searchable_but_omits_reference(svc):
    number = "X0077506289A"
    sid = svc.add_manual(number)["shipment"]["id"]
    result = tool(svc, "orders_board", query=number)
    assert result["total"] == 1 and number not in str(result) and result["items"][0]["title"]
    svc.store.update_shipment(sid, label="Tienda · Pedido #AB 456123", order_ref="AB-456123",
                              item="X0077 506289A", merchant="Almacén")
    result = tool(svc, "orders_board", query="AB-456123")
    assert result["items"][0]["title"] == "Almacén"
    assert "456123" not in str(result) and "506289A" not in str(result)
