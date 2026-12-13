"""Source restrictions shared by one-off discovery and selected page reading."""

import re
from urllib.parse import urlsplit

from pydantic import BaseModel, Field, field_validator

from .errors import TantalusError


def normalize(host):
    host = host.strip().lower().removesuffix(".").removeprefix("www.")
    labels = host.split(".")
    if (len(host) > 200 or len(labels) < 2 or not re.search("[a-z]", labels[-1])
            or labels[-1] in {"lan", "local", "internal", "localhost"}
            or not all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", s) for s in labels)):
        raise ValueError("Use public ASCII host names such as example.org without paths or wildcards.")
    return host


class SourceRules(BaseModel):
    # Omission permits ordinary search. An explicitly empty allow-list is invalid.
    include_domains: list[str] = Field(default_factory=list, exclude_if=lambda value: not value, min_length=1, max_length=6,
        description="Only these public ASCII domains and subdomains. Omit for unrestricted sources.")
    exclude_domains: list[str] = Field(default_factory=list, max_length=32,
        description="Omit these domains and subdomains even if included.")

    @field_validator("include_domains", "exclude_domains")
    @classmethod
    def validate_domains(cls, values):
        domains = list(dict.fromkeys(normalize(value) for value in values))
        if any(domain.startswith("www.") for domain in domains):
            raise ValueError("Use at most one leading www. in a source filter.")
        return domains

    def filters(self):
        return {k: getattr(self, k) for k in ("include_domains", "exclude_domains") if getattr(self, k)}

    def accepts(self, url):
        if not self.include_domains and not self.exclude_domains:
            return True
        if not isinstance(url, str):
            return False
        try:
            parts = urlsplit(url)
            if parts.scheme != "https" or parts.username is not None or parts.port not in (443, None):
                return False
            host = normalize(parts.hostname or "")
        except ValueError:
            return False

        def matches(domains):
            return any(host == d or host.endswith("." + d) for d in domains)
        return (not self.include_domains or matches(self.include_domains)) and not matches(self.exclude_domains)

    def verify_sources(self, urls):
        if not all(self.accepts(u) for u in urls):
            raise TantalusError("invalid", "Select links within the requested source domains.")
