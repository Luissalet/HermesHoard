"""``python -m hermes_hoard.journal check``: is everything here, and whole?

For after a power cut, before and after an update, and for a copy of the data. It only reads. Hermes may be running.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import sqlite3
import sys
from pathlib import Path


def sound(path):
    """What SQLite says of a database: ``ok`` or its first complaints."""
    try:
        db = sqlite3.connect(f"{Path(path).resolve().as_uri()}?mode=ro", uri=True, timeout=10)
        try:
            return "; ".join(str(r[0]) for r in db.execute("PRAGMA quick_check(5)"))
        finally:
            db.close()
    except sqlite3.Error as exc:
        return f"{type(exc).__name__}: {exc}"


def files(folder, sums=False):
    """``(things, whole files, [what is wrong])`` of the notebook in ``folder``."""
    db = sqlite3.connect(f"{(folder / 'journal.db').resolve().as_uri()}?mode=ro", uri=True, timeout=10)
    try:
        rows = db.execute("SELECT id, kind, day, media, sha256, suffix, bytes FROM entries WHERE deleted_ts IS NULL ORDER BY ts").fetchall()
    finally:
        db.close()
    whole, wrong = 0, []
    for ident, kind, day, media, sha, suffix, size in rows:
        if kind == "text":
            continue
        path = folder / "media" / (sha + suffix)
        if not sha or media not in ("ready", "reduced"):
            wrong.append(f"{day} {kind} {ident}: still on its way")
        elif not path.is_file() or path.stat().st_size != size:
            wrong.append(f"{day} {kind} {ident}: {'missing' if not path.is_file() else 'cut short'}")
        elif sums and hashlib.sha256(path.read_bytes()).hexdigest() != sha:
            wrong.append(f"{day} {kind} {ident}: damaged")
        else:
            whole += 1
    return len(rows), whole, wrong


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m hermes_hoard.journal")
    parser.add_argument("do", choices=["check"])
    parser.add_argument("--data", default=os.environ.get("HERMES_DATA_DIR") or Path(__file__).resolve().parents[2] / "data", type=Path, help="Hermes' data folder")
    parser.add_argument("--sums", action="store_true", help="read every file and compare its sum")
    args = parser.parse_args(argv)
    bad = 0
    for path in sorted(Path(args.data).rglob("*.db")):
        said = sound(path)
        bad += said != "ok"
        print(f"{path.relative_to(args.data)}: {said}")
    folder = Path(args.data) / "journal"
    if (folder / "journal.db").exists() and sound(folder / "journal.db") == "ok":
        things, whole, wrong = files(folder, args.sums)
        print(f"notebook: {things} things, {whole} files whole")
        for line in wrong:
            print("  " + line)
        bad += any("way" not in line for line in wrong)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
