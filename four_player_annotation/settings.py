"""The app's own configuration (`config/app_config.json`), with paths resolved against the
repository root. Read-only."""
from __future__ import annotations

import json
import os
from typing import Any, Dict, Optional

APP_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(APP_DIR)
CONFIG_PATH = os.path.join(APP_DIR, "config", "app_config.json")
CONFIG_SCHEMA = "four_player_annotation_config/1"
# Tests point this at a temporary copy so they never create a store or an export in the repo.
CONFIG_ENV = "FOUR_PLAYER_ANNOTATION_CONFIG"


def _abs(p: Optional[str]) -> Optional[str]:
    if not p:
        return None
    return p if os.path.isabs(p) else os.path.normpath(os.path.join(ROOT, p))


def load(path: Optional[str] = None) -> Dict[str, Any]:
    path = path or os.environ.get(CONFIG_ENV) or CONFIG_PATH
    # utf-8-sig: a file saved by Windows tools (PowerShell 5.1, Notepad) starts with a BOM
    with open(path, encoding="utf-8-sig") as fh:
        raw = json.load(fh)
    if raw.get("schema") != CONFIG_SCHEMA:
        raise ValueError("not a %s file: %s" % (CONFIG_SCHEMA, path))
    tax = raw.get("taxonomy") or {}
    return {
        "port": int(raw.get("port") or 8535),
        "store_path": _abs(raw["store_path"]),
        "export_root": _abs(raw["export_root"]),
        "analysis_dir": _abs(raw["analysis_dir"]),
        "uploads_dir": _abs(raw["uploads_dir"]),
        "draft_taxonomy_path": _abs(tax["draft_path"]),
        "owner_taxonomy_path": _abs(tax["owner_taxonomy_path"]),
        "owner_candidates_path": _abs(raw.get("owner_candidates_path")),
        "frame_cache_size": int(raw.get("frame_cache_size") or 48),
        "duplicate_tolerance_frames_at_30fps": int(
            raw.get("duplicate_tolerance_frames_at_30fps") or 5),
    }
