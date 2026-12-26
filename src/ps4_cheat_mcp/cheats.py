"""Cheat files in the open GoldHEN-style JSON format (offsets relative to the game's base)."""
from __future__ import annotations

import json
import os
import re
from pathlib import Path


def folder() -> Path:
    return Path(os.environ.get("PS4_MCP_CHEATS", "cheats")).resolve()


def path_for(title_id: str, version: str) -> Path:
    if not re.fullmatch(r"[A-Z]{4}\d{5}", title_id):
        raise ValueError("title_id must look like CUSA12345")
    if not re.fullmatch(r"\d\d\.\d\d", version):
        raise ValueError("version must look like 01.00 (shown in the game's information screen)")
    return folder() / f"{title_id}_{version}.json"


def load(title_id: str, version: str) -> dict:
    path = path_for(title_id, version)
    if not path.exists():
        raise ValueError(f"no cheat file at {path}")
    return json.loads(path.read_text("utf-8-sig"))


def save_mod(title_id: str, version: str, game: str, name: str, description: str,
             memory: list[dict]) -> Path:
    path = path_for(title_id, version)
    data = load(title_id, version) if path.exists() else {
        "name": game, "id": title_id, "version": version, "process": "eboot.bin", "mods": []}
    mod = {"name": name, "description": description, "type": "checkbox", "memory": memory}
    data["mods"] = [m for m in data["mods"] if m["name"] != name] + [mod]
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), "utf-8")
    tmp.replace(path)
    return path
