"""The build mark of the host's pages, and the end of the worker that once kept them.

Shipments and Products register a worker of their own, each on its own path. The host's page needs none: a browser that still
has the one it had gets this script in its place, which empties what it kept and removes itself."""
import hashlib
from pathlib import Path


def build_mark(*folders):
    digest = hashlib.sha256()
    for folder in folders:
        for path in sorted(Path(folder).rglob("*")):
            if path.is_file() and path.suffix in (".js", ".css", ".html"):
                digest.update(path.name.encode() + path.read_bytes())
    return digest.hexdigest()[:12]


FAREWELL = """self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (event) => event.waitUntil((async () => {
  for (const name of await caches.keys()) if (name.startsWith("hermes-")) await caches.delete(name);
  await self.registration.unregister();
})()));
"""
