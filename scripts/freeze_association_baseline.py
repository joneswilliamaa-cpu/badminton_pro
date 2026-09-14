"""
STEP 0 - freeze the pre-change baseline, so that "nothing silently changed" is a
comparison against a recorded artefact rather than a recollection.

    python scripts/freeze_association_baseline.py            # write the baseline
    python scripts/freeze_association_baseline.py --verify   # compare against it

WHAT IS FROZEN, AND WHY EACH ITEM IS HERE
    checkpoint SHA-256      the three detectors and the court model. A silently swapped
                            checkpoint reproduces none of the measurements below it, and
                            this project has already been bitten once by a checkpoint that
                            was not the one a report described.
    configuration           the full resolved unified-pipeline config plus its base. The
                            association layer is additive, so every one of these values
                            must survive the change untouched.
    schema version          "1.0". Additive schema work must not move it.
    test count              502 at the time of writing. New tests may only ADD.
    regression fixture      the actual emitted frame records for a set of deliberately
                            chosen situations (multi-player, multi-racket, court-invalid,
                            predicted tracks, recovered tracks, no-shuttle, non-badminton
                            negative control), stored as a content HASH per frame plus the
                            raw records. `--verify` re-runs and diffs.

WHY A HASH PER FRAME AND NOT ONE HASH FOR THE FILE
    A single file hash says "something changed" and nothing else. Per-frame hashes say
    WHICH frame changed, and the stored records let the diff be read field by field. The
    whole point of the fixture is to make an accidental change legible, not merely
    detectable.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import yaml                                                          # noqa: E402

from src.schemas import perception_schema as S                       # noqa: E402

OUT = os.path.join(HERE, "outputs", "shuttle_association")
BASELINE = os.path.join(OUT, "baseline", "baseline.json")
FIXTURE = os.path.join(OUT, "baseline", "regression_fixture.jsonl")

# The fixture windows. Each is chosen for a SITUATION the brief names, and the situation
# it covers is recorded next to it so a later reader can tell what a diff would mean.
# Short windows on purpose: the fixture exists to detect change, and a 60-frame window
# detects a change in the association code exactly as well as a 900-frame one.
FIXTURE_CLIPS = [
    ("video1_kff", r"C:\Users\Welcome\Downloads\KFF Singapore Badminton Open 2026  Rankireddy_Shetty (IND) [4] vs Lee_Yang (TPE)  R16 - BWF TV (1080p, h264) - Trim.mp4",
     200.0, 2.0, "normal broadcast badminton, multi-player, multi-racket, camera cuts"),
    ("video2_edwin", r"C:\Users\Welcome\Desktop\EDWIN JOY _ KERALA STATE SENIOR RANKING BADMINTON 2026.mp4",
     300.0, 2.0, "court-valid throughout, four players, pose-rich"),
    ("video21_amateur", r"C:\Users\Welcome\Downloads\21_ Video.mp4",
     30.0, 2.0, "NEGATIVE CONTROL - not badminton at all; court-invalid"),
    ("night_portrait", r"C:\Users\Welcome\Downloads\Pixel 6 Night video test Badminton Gameplay.mp4",
     0.0, 2.0, "portrait 720x1280, predicted and recovered tracks, few shuttles"),
]

CHECKPOINTS = [
    ("person", "runs/person_medium_768/checkpoint_best_total.pth"),
    ("racket", "runs/racket_medium_1152/checkpoint_best_total.pth"),
    ("shuttle", "runs/shuttle_medium_1024/checkpoint_best_total.pth"),
    ("court", "outputs/court_full/production_all_clips/model/best.pt"),
]

# Values that MUST NOT move. Recorded explicitly rather than left implicit in the config
# dump, because these are the ones the brief names as untouchable.
PINNED = {
    "shuttle.threshold": ["shuttle", "threshold"],
    "racket.threshold": ["racket", "threshold"],
    "detector_overrides.person_min_confidence": ["detector_overrides",
                                                 "person_min_confidence"],
    "pose.enabled": ["pose", "enabled"],
    "pose.quality_gate.enabled": ["pose", "quality_gate", "enabled"],
    "identity.enabled": ["identity", "enabled"],
    "identity.cross_shot.enabled": ["identity", "cross_shot", "enabled"],
    "identity.global_identity.enabled": ["identity", "global_identity", "enabled"],
    "racket_association.enabled": ["racket_association", "enabled"],
    "racket_association.acceptance_threshold": ["racket_association",
                                                "acceptance_threshold"],
    "racket_association.allow_predicted_players": ["racket_association",
                                                   "allow_predicted_players"],
}


def sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def dig(d, path):
    for k in path:
        if not isinstance(d, dict) or k not in d:
            return "<ABSENT>"
        d = d[k]
    return d


def load_cfg():
    with open(os.path.join(HERE, "config", "unified_pipeline.yaml"),
              encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    with open(os.path.join(HERE, cfg["base_config"]), encoding="utf-8") as f:
        base = yaml.safe_load(f)
    return cfg, base


def frame_hash(rec: dict) -> str:
    return hashlib.sha256(
        json.dumps(rec, sort_keys=True, default=str).encode("utf-8")).hexdigest()


def build_fixture(cfg, base):
    """Run the CURRENT production configuration over each fixture window."""
    from src.unified_pipeline import UnifiedPerceptionPipeline
    b = copy.deepcopy(base)
    b["detector"]["min_confidence"] = cfg["detector_overrides"]["person_min_confidence"]
    rows, summary = [], {}
    for name, path, start, secs, why in FIXTURE_CLIPS:
        if not os.path.exists(path):
            summary[name] = {"status": "SOURCE MISSING", "why": why}
            print(f"  {name:18s} SOURCE MISSING")
            continue
        c = copy.deepcopy(cfg)
        c["video"] = {"start_sec": float(start), "seconds": float(secs)}
        c["output"]["annotated_video"] = False
        c["benchmark"] = {"enabled": False, "cuda_sync": False, "warmup_frames": 0}
        pipe = UnifiedPerceptionPipeline(c, b)
        recs = []
        pipe.run(path, on_record=recs.append)
        del pipe
        prov = {}
        n_shuttle = n_multi_racket = n_multi_player = n_court_invalid = 0
        for r in recs:
            rows.append({"clip": name, "frame_index": r["frame_index"],
                         "hash": frame_hash(r), "record": r})
            n_shuttle += int(r["shuttle"] is not None)
            n_multi_racket += int(len(r["rackets"] or []) > 1)
            n_multi_player += int(len(r["players"] or []) > 1)
            n_court_invalid += int(not r["court"]["valid"])
            for p in r["players"]:
                prov[p["provenance"]] = prov.get(p["provenance"], 0) + 1
        summary[name] = {
            "why": why, "frames": len(recs),
            "frames_with_shuttle": n_shuttle,
            "frames_without_shuttle": len(recs) - n_shuttle,
            "multi_racket_frames": n_multi_racket,
            "multi_player_frames": n_multi_player,
            "court_invalid_frames": n_court_invalid,
            "player_provenance": prov,
            "association_key_present": any(
                "racket_association" in p for r in recs for p in r["players"]),
        }
        print(f"  {name:18s} {len(recs):4d} frames  shuttle {n_shuttle:4d}  "
              f"multi-racket {n_multi_racket:4d}  court-invalid {n_court_invalid:4d}  "
              f"prov {prov}")
    return rows, summary


def coverage_gaps(summary) -> list:
    """Which of the brief's required fixture situations this corpus does NOT contain.

    Reported rather than papered over: a fixture that silently lacks a case gives false
    confidence that the case is protected."""
    have = {k: False for k in
            ("normal_badminton", "multi_player", "multi_racket", "invalid_court",
             "predicted_tracks", "recovered_tracks", "negative_control", "no_shuttle")}
    for name, s in summary.items():
        if s.get("status") == "SOURCE MISSING":
            continue
        have["normal_badminton"] |= name in ("video1_kff", "video2_edwin")
        have["multi_player"] |= s["multi_player_frames"] > 0
        have["multi_racket"] |= s["multi_racket_frames"] > 0
        have["invalid_court"] |= s["court_invalid_frames"] > 0
        have["predicted_tracks"] |= s["player_provenance"].get("predicted", 0) > 0
        have["recovered_tracks"] |= s["player_provenance"].get("recovered", 0) > 0
        have["negative_control"] |= name == "video21_amateur"
        have["no_shuttle"] |= s["frames_without_shuttle"] > 0
    return sorted(k for k, v in have.items() if not v)


TEST_DIRS = (os.path.join("src", "tests"), "tests")


def test_modules() -> list:
    """BOTH test directories. `tests/` holds the tracker-era suite and `src/tests/` the
    unified-pipeline one; counting only the second reports 431 where the suite is 502."""
    return [os.path.join(d, f) for d in TEST_DIRS
            for f in sorted(os.listdir(os.path.join(HERE, d)))
            if f.startswith("test_") and f.endswith(".py")]


def run_tests() -> dict:
    """Total the existing suite. The count is a BASELINE, not a target."""
    py = sys.executable
    total_p = total_f = 0
    per = {}
    import re
    for m in test_modules():
        p = subprocess.run([py, m], cwd=HERE,
                           capture_output=True, text=True, encoding="utf-8",
                           errors="replace")
        out = (p.stdout or "") + (p.stderr or "")
        found = re.findall(r"(\d+) passed, (\d+) failed", out)
        a, b = (int(found[-1][0]), int(found[-1][1])) if found else (0, 1)
        per[m] = {"passed": a, "failed": b}
        total_p += a
        total_f += b
        print(f"  {m:46s} {a:4d} passed  {b:2d} failed")
    return {"modules": per, "passed": total_p, "failed": total_f}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--verify", action="store_true",
                    help="re-run and compare against the stored baseline")
    ap.add_argument("--skip-tests", action="store_true")
    a = ap.parse_args()
    os.makedirs(os.path.dirname(BASELINE), exist_ok=True)
    cfg, base = load_cfg()

    if a.verify:
        with open(BASELINE, encoding="utf-8") as f:
            old = json.load(f)
        print("\nRE-RUNNING THE FIXTURE")
        rows, summary = build_fixture(cfg, base)
        new = {f"{r['clip']}#{r['frame_index']}": r["hash"] for r in rows}
        oldh = old["fixture_hashes"]
        changed = sorted(k for k in set(oldh) & set(new) if oldh[k] != new[k])
        added = sorted(set(new) - set(oldh))
        removed = sorted(set(oldh) - set(new))
        print(f"\n  frames compared : {len(set(oldh) & set(new))}")
        print(f"  CHANGED         : {len(changed)}  {changed[:6]}")
        print(f"  added / removed : {len(added)} / {len(removed)}")
        pinned_now = {k: dig(cfg, p) for k, p in PINNED.items()}
        moved = {k: (old["pinned_config"][k], v) for k, v in pinned_now.items()
                 if old["pinned_config"].get(k) != v}
        print(f"  PINNED VALUES MOVED : {moved if moved else 'none'}")
        ck = {n: sha256(os.path.join(HERE, p)) for n, p in CHECKPOINTS
              if os.path.exists(os.path.join(HERE, p))}
        ck_moved = {k: v for k, v in ck.items() if old["checkpoints"].get(k) != v}
        print(f"  CHECKPOINTS MOVED   : {ck_moved if ck_moved else 'none'}")
        ok = not changed and not removed and not moved and not ck_moved
        print(f"\n  VERDICT: {'IDENTICAL' if ok else 'DIFFERENT'}")
        with open(os.path.join(OUT, "baseline", "verify.json"), "w",
                  encoding="utf-8") as f:
            json.dump({"identical": ok, "changed_frames": changed,
                       "added": added, "removed": removed,
                       "pinned_moved": moved, "checkpoints_moved": ck_moved,
                       "n_compared": len(set(oldh) & set(new))}, f, indent=1)
        return 0 if ok else 1

    print("CHECKPOINT HASHES")
    ck = {}
    for n, p in CHECKPOINTS:
        full = os.path.join(HERE, p)
        if not os.path.exists(full):
            print(f"  {n:9s} MISSING {p}")
            continue
        ck[n] = sha256(full)
        print(f"  {n:9s} {ck[n]}  {p}")

    print("\nFIXTURE")
    rows, summary = build_fixture(cfg, base)
    with open(FIXTURE, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, default=str) + "\n")

    tests = {"skipped": True} if a.skip_tests else run_tests()

    gaps = coverage_gaps(summary)
    doc = {
        "frozen_at": "STEP 0, before any player-racket-shuttle association code existed",
        "schema_version": S.SCHEMA_VERSION,
        "git": "NOT A GIT REPOSITORY - there is no commit to record. The checkpoint "
               "hashes and the configuration dump below are what identifies this state.",
        "checkpoints": ck,
        "pinned_config": {k: dig(cfg, p) for k, p in PINNED.items()},
        "unified_pipeline_config": cfg,
        "base_config": base,
        "tests": tests,
        "fixture_clips": [{"clip": c[0], "start_sec": c[2], "seconds": c[3],
                           "situation": c[4]} for c in FIXTURE_CLIPS],
        "fixture_summary": summary,
        "fixture_situation_gaps": gaps,
        "fixture_frames": len(rows),
        "fixture_hashes": {f"{r['clip']}#{r['frame_index']}": r["hash"] for r in rows},
    }
    with open(BASELINE, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=1)
    print(f"\n  schema_version   : {S.SCHEMA_VERSION}")
    print(f"  tests            : {tests}")
    print(f"  fixture frames   : {len(rows)}")
    print(f"  situation gaps   : {gaps if gaps else 'none - every required situation is '
                                                    'represented'}")
    print(f"  wrote {BASELINE}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
