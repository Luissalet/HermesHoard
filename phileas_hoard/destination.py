"""An explicit public place lookup. Travel dates are filtered locally."""

from datetime import date, timedelta
from unicodedata import category
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .errors import PhileasError
from .hoard_link import family


class DestinationArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    query: str | None = Field(None, min_length=2, max_length=90,
                       description="Public town name only. Never send private addresses, travel records or references.")
    country: str | None = Field(None, pattern=r"^[A-Za-z]{2}$", description="ISO country code")
    place_language: str | None = Field(None, pattern=r"^[A-Za-z]{2}$",
        description="Two-letter name language. Omit for automatic lookup. Reuse the returned language for the selected place.")
    place_id: int | None = Field(None, strict=True, gt=0, le=2147483647, description="Choose a returned place identifier.")
    start_date: str | None = Field(None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    end_date: str | None = Field(None, pattern=r"^\d{4}-\d{2}-\d{2}$")

    @field_validator("query")
    @classmethod
    def public_name(cls, value):
        if value is not None and (not value[0].isalpha() or any(
                category(c)[0] not in "LM" and c not in " .’'(),-" for c in value)):
            raise ValueError("Provide only a public place name.")
        return value


def lookup(params):
    response = family.call("magellan", "magellan_places", params, timeout=22)
    result = response.get("result")
    if not response.get("ok") or not isinstance(result, dict):
        raise PhileasError("unavailable", "Destination search unavailable.", "Check Magellan and the place selection.", status=503)
    return result


def source(raw, prefix):
    value = raw or ""
    if isinstance(value, str) and value.startswith(prefix + "?") and not urlsplit(value).fragment:
        return value
    raise PhileasError("unavailable", "Missing public destination source.", status=502)


def destination(svc, a):
    if bool(a.query) == bool(a.place_id):
        raise PhileasError("invalid", "Use a public town name or choose one place_id.")
    params = {"country": a.country.upper()} if a.country else {}
    if a.place_language:
        params["place_language"] = a.place_language.lower()
    if a.query:
        if a.start_date or a.end_date:
            raise PhileasError("invalid", "Choose the destination before providing travel dates.")
        result = lookup(dict(params, query=a.query))
        if not isinstance(result.get("places"), list):
            raise PhileasError("unavailable", "No destination search result.", status=502)
        if a.country and any(not isinstance(p, dict) or p.get("country_code") != a.country.upper()
                             for p in result["places"]):
            raise PhileasError("unavailable", "Unexpected destination country.", status=502)
        return dict(state="select" if result["places"] else "empty", places=result["places"],
                    attempts=result.get("attempts", []), place_language=result.get("place_language"),
                    attribution=result.get("attribution"), checked_at=result.get("checked_at"),
                    lookup_url=source(result.get("lookup_url"), "https://geocoding-api.open-meteo.com/v1/search"))

    try:
        start = date.fromisoformat(a.start_date) if a.start_date else None
        end = date.fromisoformat(a.end_date) if a.end_date else start
    except ValueError as exc:
        raise PhileasError("invalid", "Use calendar dates in YYYY-MM-DD.") from exc
    if end and (not start or end < start):
        raise PhileasError("invalid", "Supply the first day and an optional last day in order.")
    horizon = 16 if start else 7
    result = lookup(dict(params, place_id=a.place_id, forecast_days=horizon))
    place = result.get("place") or {}
    invalid = PhileasError("unavailable", "Incomplete destination forecast.", status=502)
    if place.get("id") != a.place_id or (a.country and place.get("country_code") != a.country.upper()):
        raise invalid
    try:
        today = date.fromisoformat(result["local_time"][:10])
        days = result["daily"]
        if len(days) != horizon or any(d["date"] != (today + timedelta(days=i)).isoformat() for i, d in enumerate(days)):
            raise invalid
    except (ValueError, KeyError, TypeError, OverflowError) as exc:
        raise invalid from exc
    through = today + timedelta(days=horizon-1)
    start, end = start or today, end or through
    selected = [d for d in days if start.isoformat() <= d["date"] <= end.isoformat()]
    requested = (end - start).days + 1
    state = "complete" if len(selected) == requested else "partial" if selected else "outside"
    return dict(state=state, place=place, place_language=result.get("place_language"),
                local_time=result["local_time"], checked_at=result.get("checked_at"),
                available_from=today.isoformat(), available_to=through.isoformat(),
                start_date=start.isoformat(), end_date=end.isoformat(), requested_days=requested, covered_days=len(selected),
                daily=selected, basis=result.get("basis"), attribution=result.get("attribution"),
                lookup_url=source(result.get("lookup_url"), "https://geocoding-api.open-meteo.com/v1/get"),
                forecast_url=source(result.get("forecast_url"), "https://api.open-meteo.com/v1/forecast"))
