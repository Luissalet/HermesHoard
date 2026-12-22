import argparse
import json
import os
import sys
from pathlib import Path

import uvicorn
from .app import create_app

# Written by the Hoard Hub while Hermes runs on a Spark (so the PC can be switched off): a second Hermes here would watch
# the same products from a stale copy of the data and send every alert twice. An instance with its own data folder is
# a separate Hermes and starts normally.
MARKER = "placement-elsewhere.json"


def placed_elsewhere():
    data_dir = Path(os.environ.get("HERMES_DATA_DIR") or Path(__file__).resolve().parent.parent / "data")
    try:
        where = json.loads((data_dir / MARKER).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return where if isinstance(where, dict) and where.get("location") not in (None, "", "pc") else None


def main():
    parser = argparse.ArgumentParser(description="Hermes's Hoard")
    parser.add_argument("--port", type=int, default=int(os.environ.get("HERMES_PORT", "5221")))
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    where = placed_elsewhere()
    if where:
        print(f"Hermes is running on {where.get('node') or 'a Spark'}; bring it back from the Hoard Hub (Run on: PC) first.",
              file=sys.stderr)
        raise SystemExit(3)
    # An agent's connection stays open for hours: without a limit, stopping waited for it until the system killed the app.
    uvicorn.run(create_app(port=args.port), host="127.0.0.1", port=args.port, access_log=False, timeout_graceful_shutdown=5)


if __name__ == "__main__":
    main()
