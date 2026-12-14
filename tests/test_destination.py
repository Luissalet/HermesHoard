from datetime import date, timedelta
import pytest
from pydantic import ValidationError

from phileas_hoard import destination as module
from phileas_hoard.destination import DestinationArgs, destination
from phileas_hoard.errors import PhileasError


@pytest.mark.parametrize("value", [
    {"place_language": "en-US"}, {"place_language": "日文"},
    {"query": "person@example.org"}, {"country": "USA"}, {"query": "ID 12345"},
    {"query": "Example", "trip": "private"}, {"place_id": True}, {"query": "https://example.org"},
])
def test_local_input(value):
    with pytest.raises(ValidationError):
        DestinationArgs(**value)


def test_lookup(monkeypatch):
    def call(app, tool, args, timeout):
        assert (app, tool) == ("magellan", "magellan_places")
        assert args == {"query": "Springfield", "country": "US"}
        return dict(ok=True, result=dict(places=[dict(id=20, country_code="US"), dict(id=30, country_code="US")],
                    lookup_url="https://geocoding-api.open-meteo.com/v1/search?name=Springfield"))
    monkeypatch.setattr(module.family, "call", call)
    result = destination(None, DestinationArgs(query="Springfield", country="us"))
    assert result["state"] == "select" and len(result["places"]) == 2


@pytest.mark.parametrize("args", [
    {}, {"place_id": 1, "query": "Madrid"}, {"place_id": 1, "end_date": "2026-03-01"},
    {"place_id": 1, "start_date": "2026-02-29"},
    {"place_id": 1, "start_date": "2026-03-12", "end_date": "2026-03-11"},
    {"query": "Springfield", "start_date": "2026-03-12"},
])
def test_no_lookup_for_ambiguous_request(monkeypatch, args):
    monkeypatch.setattr(module, "lookup", lambda p: pytest.fail("unexpected request"))
    with pytest.raises(PhileasError):
        destination(None, DestinationArgs(**args))


@pytest.mark.parametrize("start,end,state,count", [
    (None, None, "complete", 7), ("2026-03-02", None, "complete", 1),
    ("2026-02-28", "2026-03-02", "partial", 2), ("2026-03-16", "2026-03-20", "partial", 1),
    ("2026-03-17", "2026-03-18", "outside", 0), ("2026-02-28", None, "outside", 0),
])
def test_local_dates(monkeypatch, start, end, state, count):
    def lookup(params):
        assert params == {"place_id": 1, "country": "JP", "forecast_days": 16 if start else 7}
        return dict(place={"id": 1, "country_code": "JP"}, local_time="2026-03-01T01:10:00+09:00",
                    lookup_url="https://geocoding-api.open-meteo.com/v1/get?id=1",
                    forecast_url="https://api.open-meteo.com/v1/forecast?timezone=Asia%2FTokyo",
                    daily=[dict(date=(date(2026, 3, 1)+timedelta(days=i)).isoformat()) for i in range(params["forecast_days"])])
    monkeypatch.setattr(module, "lookup", lookup)
    result = destination(None, DestinationArgs(place_id=1, country="jp", start_date=start, end_date=end))
    assert result["state"] == state and result["covered_days"] == len(result["daily"]) == count
    with pytest.raises(PhileasError):
        module.source("https://api.open-meteo.com.evil.example/v1/forecast?a", "https://api.open-meteo.com/v1/forecast")


def test_mcp_schema_accepts_unicode_names():
    from jsonschema import Draft202012Validator
    schema = DestinationArgs.model_json_schema()
    Draft202012Validator.check_schema(schema)
    Draft202012Validator(schema).validate({"query": "Tromsø"})
    assert DestinationArgs(query="東京都").query == "東京都"


def test_language_and_lookup_trace(monkeypatch):
    attempted = [dict(name="京都", language="ja"), dict(name="京都市", language="ja")]
    def request(params):
        assert params == dict(query="京都", country="JP", place_language="ja")
        return dict(places=[dict(id=1, country_code="JP")], attempts=attempted,
                    place_language="ja", lookup_url="https://geocoding-api.open-meteo.com/v1/search?language=ja")
    monkeypatch.setattr(module, "lookup", request)
    result = destination(None, DestinationArgs(query="京都", country="jp", place_language="JA"))
    assert result["attempts"] == attempted and result["place_language"] == "ja"
    monkeypatch.setattr(module, "lookup", lambda p: dict(places=[dict(id=1, country_code="CN")],
        lookup_url="https://geocoding-api.open-meteo.com/v1/search?language=ja"))
    with pytest.raises(PhileasError, match="country"):
        destination(None, DestinationArgs(query="京都", country="JP"))
