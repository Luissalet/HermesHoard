"""faustus-plugin.json, the README and the docs stay in sync with the code."""

import json
import re
from pathlib import Path

from phileas_hoard import SERVICE
from phileas_hoard.agent_tools import TOOLS
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[2]
BANNED = ("chatgpt", "claude", "openai", "anthropic", "lm studio", "odysseus", "gemini", "14track", "aftership app", "parcel app")


def test_manifest_matches_code():
    manifest = json.loads((ROOT / "compatibility/phileas/faustus-plugin.json").read_text(encoding="utf-8"))
    owner = json.loads((ROOT / "faustus-plugin.json").read_text(encoding="utf-8"))
    assert manifest["id"] == "phileas"
    assert manifest["app"]["health"]["expect"]["service"] == SERVICE
    assert manifest["x-family"]["absorbed_by"]["id"] == owner["id"]
    assert urlsplit(manifest["app"]["url_default"]).path == "/shipments"


def test_every_tool_is_in_the_shipped_catalogue():
    from phileas_hoard.agent_tools import tool_catalog
    catalog = json.loads((ROOT / "hermes_hoard/catalog.json").read_text(encoding="utf-8"))
    shipped = {entry.get("native_name", entry["name"]): entry for entry in catalog if entry["module"] == "shipments"}
    for native in tool_catalog():
        entry = shipped[native["name"]]
        assert entry["inputSchema"] == native["inputSchema"]
        assert entry["description"] == native["description"]
    assert set(shipped) == {tool.name for tool in TOOLS}


def test_first_lines_are_short():
    for tool in TOOLS:
        assert len(tool.description.splitlines()[0]) <= 110, tool.name


def test_no_other_products_or_slogans_in_docs():
    for path in [ROOT / "README.md", ROOT / "README.es.md", *sorted((ROOT / "docs").glob("*.md"))]:
        text = path.read_text(encoding="utf-8").lower()
        # names fixed by the family's generic assistant-panel contract (window event, global and file names), not a product mention
        text = re.sub(r"hoard:copilot-turn-end|window\.hoardcopilot\.onturnend|copilot-context(\.test)?\.m?js", "", text)
        for word in BANNED:
            assert word not in text, f"{word} in {path.name}"


def test_module_ui_version_matches():
    from phileas_hoard import __version__
    package = json.loads((ROOT / "ui/phileas_hoard/package.json").read_text(encoding="utf-8"))
    assert package["version"] == __version__
