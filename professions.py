"""The profession colour list for Python callers (static/professions.json is the one list; the browser reads the same file).

load_professions() returns the parsed list; colours_by_id() maps a profession id to its colour. Nothing here writes or calls a service.
"""
import json
from pathlib import Path

PALETTE_PATH = Path(__file__).resolve().parent / "static" / "professions.json"


def load_professions(path=None) -> dict:
    return json.loads(Path(path or PALETTE_PATH).read_text(encoding="utf-8"))


def colours_by_id(data=None) -> dict:
    data = data if data is not None else load_professions()
    return {p["id"]: p["colour"] for p in data["professions"]}


def reserved_colours(data=None) -> dict:
    data = data if data is not None else load_professions()
    return {r["id"]: r["colour"] for r in data["reserved"]}
