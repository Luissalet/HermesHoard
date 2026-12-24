"""The service worker and the build mark: the pages open at once, and open too with no network.

One worker script serves the host and both native interfaces (each registers it on its own path). It keeps the shell and
the last answer of every read the pages make, so a trip, a booking reference or a boarding pass opens on a plane.
"""
import hashlib
import json
from pathlib import Path


def build_mark(*folders):
    digest = hashlib.sha256()
    for folder in folders:
        for path in sorted(Path(folder).rglob("*")):
            if path.is_file() and path.suffix in (".js", ".css", ".html"):
                digest.update(path.name.encode() + path.read_bytes())
    return digest.hexdigest()[:12]


def reads(catalog):
    """The tools the native pages read with (a POST each): only these answers are kept."""
    return sorted({t.get("native_name") or t["name"] for t in catalog
                   if (t.get("annotations") or {}).get("readOnlyHint") and not (t.get("annotations") or {}).get("openWorldHint")})


def worker(template, mark, catalog):
    return template.replace("__MARK__", json.dumps(mark)).replace("__READS__", json.dumps(reads(catalog)))
