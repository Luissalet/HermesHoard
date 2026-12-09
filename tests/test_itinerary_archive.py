from fastapi.testclient import TestClient

from hermes_hoard.app import create_app


def test_itinerary_archives_current_segments_and_retains_the_document_address(tmp_path, monkeypatch):
    monkeypatch.setenv("PHILEAS_OFFLINE", "1")
    monkeypatch.setenv("HOARD_EVENTS", "0")
    app = create_app(tmp_path, port=5221)
    documents = {}

    def archive(app, tool, args):
        assert (app, tool) == ("kafka", "doc_add_text")
        text = args["text"]
        created = text not in documents
        ident = documents.setdefault(text, str(len(documents) + 1))
        return {"ok": True, "result": {"documents": [{"id": ident}], "created": created}}

    with TestClient(app, base_url="http://localhost:5221") as client:
        client.put("/api/modules/shipments", json={"enabled": True}).raise_for_status()
        svc = app.state.modules["shipments"].app.state.services
        monkeypatch.setattr(svc, "_hub_call", archive)
        trip = svc.tstore.create_trip(title="QA island trip", notes="Private note")["id"]
        segment = svc.tstore.create_segment(trip_id=trip, kind="train", from_name="Sample East", to_name="Sample West",
                                            number="QA5", start_date="2099-12-01", booking_ref="QA-REFERENCE")["id"]
        payload = {"trip": trip}
        endpoint = "/api/trip-itinerary-archive"
        first = client.post(endpoint, json=payload).json()
        retry = client.post(endpoint, json=payload).json()
        assert first["uri"] == retry["uri"] and not retry["created"]
        [text] = documents
        assert first["source"] in text and "Sample West" in text
        assert "Private note" not in text and "QA-REFERENCE" not in text
        svc.tstore.update_segment(segment, start_date="2099-12-02")
        updated = client.post("/api/agent/call", headers={"Authorization": "Bearer " + app.state.token},
                              json={"name": "trip_itinerary_archive", "arguments": payload}).json()
        assert updated["uri"] != first["uri"] and updated["created"]
        assert svc.travel.trip_detail(trip)["trip"]["itinerary_document"]["uri"] == updated["uri"]
