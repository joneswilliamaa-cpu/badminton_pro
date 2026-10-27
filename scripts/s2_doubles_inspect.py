"""
Inspect and validate a local S² Doubles Dataset clone (`s2_doubles_inspection/1`). Reads only.

    git clone https://github.com/HuangYuHsien/S2DoublesDataset.git "%LOCALAPPDATA%/badminton_pro/external_datasets/S2DoublesDataset"
    git -C "%LOCALAPPDATA%/badminton_pro/external_datasets/S2DoublesDataset" checkout c9168210e13f4869cbc8ebf47f9bc671b056cbab

    python scripts/s2_doubles_inspect.py [--source PATH]            print the report
    python scripts/s2_doubles_inspect.py [--source PATH] --write    ... also save AGGREGATE statistics
                                     to outputs/stroke_classification/s2_doubles/inspection.json
    python scripts/s2_doubles_inspect.py [--source PATH] --prepare  ... also write the adapted events
                                     (s2_doubles_event/1) NEXT TO THE CLONE, outside the repository:
                                     non-distributable local preparation only
    python scripts/s2_doubles_inspect.py [--source PATH] --eligibility  ... also write the
                                     eligibility manifest and match-level split plans
                                     (s2_eligibility/1) to outputs/stroke_classification/
                                     s2_eligibility/manifest_<content hash>.json, never overwritten

Exit codes: 0 report produced; 2 source not verified (not the pinned commit, inside the repository,
modified, or missing). The repository never receives a source row, a player name or a video.
"""
from __future__ import annotations

import datetime
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.stroke_doubles import s2_dataset as S2                          # noqa: E402

OUT = os.path.join(ROOT, "outputs", "stroke_classification", "s2_doubles", "inspection.json")


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    src = argv[argv.index("--source") + 1] if "--source" in argv else S2.default_path()
    S2.require_use("inspect")
    ver = S2.verify_source(src)
    doc = {"version": "s2_doubles_inspection/1",
           "checked_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
           "source_verified": ver, "source": dict(S2.SOURCE),
           "uses": {"allowed": list(S2.ALLOWED_USES), "blocked": list(S2.BLOCKED_USES)}}
    if not ver["ok"]:
        print(json.dumps(doc, indent=1, ensure_ascii=False))
        return 2
    ds = S2.load(src)
    rep = S2.validate(ds)
    events = S2.to_events(ds)
    doc.update({"validation": rep,
                "events": {"count": len(events),
                           "with_side": sum(1 for e in events if e["side"]),
                           "track_mapping_status": sorted({e["track_mapping_status"]
                                                           for e in events})},
                "bst_label_compatibility": S2.bst_label_compatibility(
                    e["stroke_source_label"] for e in events if e["stroke_source_label"]),
                "videos_present": False})
    if "--write" in argv:
        os.makedirs(os.path.dirname(OUT), exist_ok=True)
        with open(OUT, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(doc, fh, indent=1, ensure_ascii=False)
    if "--prepare" in argv:
        S2.require_use("local_prepare")
        dest = os.path.join(os.path.dirname(os.path.abspath(src)), "prepared",
                            S2.SOURCE["commit"][:12])
        os.makedirs(dest, exist_ok=True)
        with open(os.path.join(dest, "s2_doubles_events.jsonl"), "w", encoding="utf-8",
                  newline="\n") as fh:
            for e in events:
                fh.write(json.dumps(e, ensure_ascii=False) + "\n")
        with open(os.path.join(dest, "NOT_FOR_DISTRIBUTION.txt"), "w", encoding="utf-8") as fh:
            fh.write("Derived from the S2 Doubles Dataset (no licence declared; BWF broadcast "
                     "source video). Local preparation only: do not redistribute, train, "
                     "evaluate or ship. See reports/S2_DOUBLES_DATASET_AUDIT.md.\n")
        doc["prepared"] = {"events": len(events), "location": "outside the repository, beside "
                                                               "the clone"}
    if "--eligibility" in argv:
        # (2026-10-26) the eligibility manifest. Rights and video states are the project's
        # records, never decided here: no rights record exists for S2 (no licence declared;
        # BWF broadcast video) and no S2 video is held, so every record stays ineligible.
        from src.stroke_doubles import s2_eligibility as EL
        with open(os.path.join(ROOT, "config", "s2_label_mapping.proposed.json"),
                  encoding="utf-8") as fh:
            mapping = json.load(fh)
        rights = {"annotations": "UNRESOLVED_NO_LICENCE_DECLARED_NO_RIGHTS_RECORD",
                  "video": "UNRESOLVED_BWF_BROADCAST_NOT_HELD_NO_RIGHTS_RECORD"}
        video_held = {m["match_ref"]: False for m in ds["matches"]}
        man = EL.build_manifest(events, mapping, rights, video_held,
                                {"dataset": "S2", "commit": S2.SOURCE["commit"]})
        groups = S2.player_groups(ds)["groups"]
        valid = [s for s in EL.STATUSES if s not in ("EXCLUDED", "INVALID_ANNOTATION")]
        man["split_plan_eligible_only"] = EL.split_plan(man, groups)
        man["split_plan_descriptive_all_valid_records"] = EL.split_plan(
            man, groups, count_statuses=valid)
        path = os.path.join(ROOT, "outputs", "stroke_classification", "s2_eligibility",
                            "manifest_%s.json" % man["content_sha256"][:12])
        if os.path.exists(path):
            doc["eligibility"] = {"manifest": os.path.relpath(path, ROOT),
                                  "note": "unchanged content; existing manifest kept"}
        else:
            EL.write_manifest(man, path)
            doc["eligibility"] = {"manifest": os.path.relpath(path, ROOT)}
        doc["eligibility"].update({"counts": man["counts"],
                                   "split_status": man["split_plan_eligible_only"]["status"]})
    print(json.dumps({k: v for k, v in doc.items() if k != "validation"} |
                     {"validation_totals": rep["totals"]}, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
