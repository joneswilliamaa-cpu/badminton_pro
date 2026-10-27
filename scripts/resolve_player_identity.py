"""
Apply the persistent player identity layer to an EXISTING analysis (no perception re-run).

    python scripts/resolve_player_identity.py upload_85833c4c32
    python scripts/resolve_player_identity.py --all

Writes `outputs/analysis/<session>.json` with persistent players, after copying the previous
document to `outputs/analysis_pre_identity/<session>.json` (once; never overwritten - and kept
OUT of outputs/analysis/, where the dashboards list every JSON as a run). The
frame records (.jsonl) are not modified: per-frame player ids are derived from the stored
resolution when the records are read.
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import shutil
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

ANALYSIS_DIR = os.path.join(ROOT, "outputs", "analysis")
BACKUP_DIR = os.path.join(ROOT, "outputs", "analysis_pre_identity")


def production_config(sport: str = "badminton", declared: bool = True) -> dict:
    import yaml
    from src import experimental_full_stack as EFS
    from src.config_validation import apply_validated_thresholds
    with open(os.path.join(ROOT, "config", "unified_pipeline.yaml"), encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    cfg = EFS.build_production_config(cfg, domain_sport=(sport if declared else None),
                                      domain_declared=declared, enable_llm=False)
    apply_validated_thresholds(cfg)
    return cfg


def resolve_one(session_id: str, cfg: dict, match_mode=None) -> dict:
    from src.components import player_identity as CPI
    path = os.path.join(ANALYSIS_DIR, f"{session_id}.json")
    analysis = json.load(open(path, encoding="utf-8"))
    os.makedirs(BACKUP_DIR, exist_ok=True)
    backup = os.path.join(BACKUP_DIR, f"{session_id}.json")
    if not os.path.exists(backup):
        shutil.copyfile(path, backup)
    base = json.load(open(backup, encoding="utf-8"))   # always resolve from the original
    t0 = time.perf_counter()
    out = CPI.resolve_analysis(base, cfg, match_mode=match_mode)
    tmp = path + ".part"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2, default=str)
    os.replace(tmp, path)
    s = out.get("player_identity_summary") or {}
    return {"session": session_id, "seconds": round(time.perf_counter() - t0, 2),
            "raw_tracks": s.get("raw_tracks"), "participants": s.get("participants"),
            "count_status": s.get("player_count_status"), "match_mode": s.get("match_mode"),
            "identity_version": s.get("identity_version")}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("sessions", nargs="*")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--match-mode", choices=("singles", "doubles"), default=None)
    # legacy (the shipped default), candidate (V4) or v5; omitted = config/player_identity.yaml
    ap.add_argument("--identity-mode", choices=("legacy", "candidate", "v5", "v5_1", "v6",
                                                "v6_production", "persistent"),
                    default=None)
    a = ap.parse_args()
    ids = a.sessions
    if a.all:
        ids = sorted(os.path.basename(p)[:-5] for p in glob.glob(os.path.join(ANALYSIS_DIR,
                                                                               "upload_*.json")))
    from src.components import player_identity as CPI
    cfg = CPI.with_identity_mode(production_config(), a.identity_mode)
    for sid in ids:
        try:
            print(json.dumps(resolve_one(sid, cfg, a.match_mode)))
        except FileNotFoundError as exc:
            print(json.dumps({"session": sid, "skipped": str(exc)}))


if __name__ == "__main__":
    main()
