"""faustus-plugin.json, the README and the docs stay in sync with the code."""

import json
import re
from pathlib import Path

from tantalus_hoard import SERVICE
from tantalus_hoard.agent_tools import TOOLS
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[2]
BANNED = ("chatgpt", "claude", "openai", "anthropic", "lm studio", "odysseus", "gemini", "github copilot", "keepa", "camelcamelcamel", "distill.io", "visualping", "changedetection")
FINAL_TOOLS = {
    "fleet_status",
    "tantalus_overview", "tantalus_status", "watcher_list", "watcher_get", "watcher_create", "watcher_update", "watcher_delete",
    "watcher_run", "watcher_rescore", "target_add", "target_list", "target_get", "target_update", "target_delete", "target_check", "target_resolve",
    "inspect_url", "events_list", "events_mark_seen", "event_dismiss", "event_notify", "listings_list", "listing_set",
    "info_items_list", "info_item_set", "candidates_list", "candidate_accept", "candidate_reject", "discovery_run", "web_search",
    "secondhand_search", "secondhand_facebook_login", "packs_list", "presets_list", "presets_install", "notify_status", "notify_test",
    "telegram_find_chat_id", "settings_set", "secret_set", "scheduler_status", "runs_list", "config_export", "config_import",
    "mail_deals", "mail_deals_scan", "mail_noise_report", "mail_deal_set", "stock_notices", "stock_notices_scan", "stock_notice_set",
    "radar_status", "radar_run", "releases_list", "radar_offers", "radar_setup",
    "watchers_match_purchase", "watcher_mark_bought", "watcher_add",
}


def test_manifest_matches_code():
    manifest = json.loads((ROOT / "compatibility/tantalus/faustus-plugin.json").read_text(encoding="utf-8"))
    owner = json.loads((ROOT / "faustus-plugin.json").read_text(encoding="utf-8"))
    assert manifest["id"] == "tantalus"
    assert manifest["app"]["health"]["expect"]["service"] == SERVICE
    assert manifest["x-family"]["absorbed_by"]["id"] == owner["id"]
    assert urlsplit(manifest["app"]["url_default"]).path == "/products"


def test_manifest_has_only_allowed_top_level_keys():
    manifest = json.loads((ROOT / "faustus-plugin.json").read_text(encoding="utf-8"))
    assert set(manifest) <= {"schema", "id", "name", "purpose", "capabilities", "placeholders", "defaults",
                            "app", "mcp", "notes", "x-family", "skills", "x-knowledge"}
    assert manifest["mcp"]["env"].keys() >= {"HERMES_URL", "HERMES_TOKEN_FILE"}


def test_tool_names_are_the_contract():
    from tantalus_hoard.agent_tools import tool_catalog
    catalog = json.loads((ROOT / "hermes_hoard/catalog.json").read_text(encoding="utf-8"))
    shipped = {entry.get("native_name", entry["name"]): entry for entry in catalog if entry["module"] == "products"}
    assert FINAL_TOOLS <= set(shipped)
    assert set(shipped) == {tool.name for tool in TOOLS}
    for native in tool_catalog():
        entry = shipped[native["name"]]
        assert entry["inputSchema"] == native["inputSchema"]
        assert entry["description"] == native["description"]


def test_no_other_products_in_docs_manifest_or_code():
    files = [ROOT / "faustus-plugin.json", ROOT / "README.md", ROOT / "README.es.md", ROOT / "pyproject.toml"]
    files += [p for p in (ROOT / "tantalus_hoard").rglob("*.py") if "hoard_link" not in p.parts]
    files += [p for p in (ROOT / "ui/tantalus_hoard/client/src").rglob("*") if p.is_file()]
    files += [ROOT / "mcp_server.py", *(ROOT / "scripts").glob("*.py")]
    for path in files:
        text = path.read_text(encoding="utf-8").lower().replace('x-odysseus-run-id', 'x-native-run-id')
        for word in BANNED:
            assert not re.search(rf"\b{re.escape(word)}\b", text), (path, word)


def test_license_readme_and_first_lines():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "Luis María Salete Cuartero" in (ROOT / "LICENSE").read_text(encoding="utf-8")
    assert "**Products: watching shops**" in readme
    for tool in TOOLS:  # the first line is what tool retrieval indexes: short, with EN + ES keywords
        assert len(tool.description.split("\n", 1)[0]) <= 110, tool.name  # the family audit and tool-RAG cut there
