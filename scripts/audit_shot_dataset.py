"""
SHOT DATASET AUDIT - what shot labels actually exist in and around this repository.

Answers, for every candidate label source, the nine questions the brief asks: source,
annotation authority, label definitions, clip/session identity, number of independent
physical events, leakage risk, relationship to existing splits, human-vs-heuristic, and
whether the labels were visible during prior model selection.

Writes JSON artefacts. Every number quoted in the reports is read back from these files
rather than remembered.

    python scripts/audit_shot_dataset.py
"""
from __future__ import annotations

import argparse
import collections
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.eval import shot_corpus as SCORP           # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "outputs", "shot_classification")

# The published corpus the attribution footage registry points at. Located from the
# registry rather than hardcoded, so a moved dataset is reported instead of silently
# treated as absent.
REGISTRY = os.path.join(ROOT, "ATTRIBUTION_FOOTAGE_REGISTRY.json")


def _load(path, default=None):
    if not os.path.exists(path):
        return default
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def _write(name, obj):
    os.makedirs(OUT, exist_ok=True)
    p = os.path.join(OUT, name)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=2, sort_keys=False, default=str)
    print(f"  -> {os.path.relpath(p, ROOT)}")
    return p


# ------------------------------------------------------------------ registry corpus
def registry_corpus() -> dict:
    """
    The 848 clips registered for the attribution lineage, and the label their source
    directory carries.

    THE LABEL WAS ALWAYS VISIBLE. `nf_backhand_clear_0001` encodes its class in the clip
    id, and the registry stores the full source path. Nobody had to open a video to learn
    the label, which is why these clips cannot later be called label-blind.
    """
    reg = _load(REGISTRY)
    if not reg:
        return {"present": False, "why": "attribution footage registry not found"}
    vids = reg.get("videos") or {}
    rows = {}
    for vid, v in vids.items():
        path = v.get("path") or ""
        rows[vid] = {
            "label_directory": os.path.basename(os.path.dirname(path)),
            "source_id": v.get("source_id"),
            "source_type": v.get("source_type"),
            "content_role": v.get("content_role"),
            "resolution": v.get("resolution"),
            "fps": v.get("fps"),
            "duration": v.get("duration"),
            "sha256": v.get("sha256"),
            "registered_before_inspection": v.get("registered_before_inspection"),
            "selection_history_status": v.get("selection_history_status"),
            "frozen_history_status": v.get("frozen_history_status"),
            "previously_observed": v.get("previously_observed"),
            "path": path,
        }
    labels = collections.Counter(r["label_directory"] for r in rows.values())
    src_root = ""
    if rows:
        any_path = next(iter(rows.values()))["path"]
        src_root = os.path.dirname(os.path.dirname(any_path))
    return {"present": True, "clips": rows, "clip_count": len(rows),
            "label_counts": dict(sorted(labels.items())),
            "source_root": src_root,
            "source_id": next(iter({r["source_id"] for r in rows.values()}), None)}


# ------------------------------------------------------------------ prior observation
def prior_observation() -> dict:
    """
    Which registered clips a model has already looked at.

    A clip whose frames a detector has processed is no longer unseen for ANY lineage. This
    does not automatically contaminate a shot split - the attribution mining never read a
    shot label - but it is a fact a frozen split has to account for, so it is measured
    rather than assumed either way.
    """
    manifest = _load(os.path.join(ROOT, "outputs", "attribution_independent",
                                  "capture_manifest.json"), {}) or {}
    clips = manifest.get("clips") or []
    if isinstance(clips, dict):
        clips = sorted(clips)
    packets = os.path.join(ROOT, "outputs", "attribution_independent", "reviewer_packets")
    packet_dirs = sorted(os.listdir(packets)) if os.path.isdir(packets) else []
    packet_clips = sorted({d.rsplit("_", 2)[0] for d in packet_dirs})
    return {"model_observed_clips": sorted(clips),
            "model_observed_count": len(clips),
            "reviewer_packets": len(packet_dirs),
            "clips_with_packets": packet_clips,
            "clips_with_packets_count": len(packet_clips),
            "what_was_done":
                "the attribution workflow ran detectors, tracking, pose and the "
                "attribution layers over these clips and rendered blind review packets "
                "from them. No shot label was read, produced or shown at any point.",
            "consequence":
                "these clips are PREVIOUSLY_OBSERVED for any new lineage. They are not "
                "thereby shot-label-contaminated, but they are no longer unseen footage."}


# ------------------------------------------------------------------ main
def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--min-per-class", type=int, default=None,
                    help="declared minimum examples per class; omitted means NOT_APPROVED")
    args = ap.parse_args()

    print("== 1. repository scan for shot vocabulary ==")
    scan = SCORP.scan_repository(ROOT)
    print(f"  {scan['candidate_count']} candidate file(s); "
          f"{len(scan['excluded_self_reference'])} self-reference file(s) excluded")
    _write("shot_vocabulary_scan.json", scan)

    print("== 2. registered corpus ==")
    reg = registry_corpus()
    if not reg.get("present"):
        print("  registry absent")
    else:
        print(f"  {reg['clip_count']} registered clips, "
              f"{len(reg['label_counts'])} label directories")

    print("== 3. source corpus on disk ==")
    disk = SCORP.audit_directory_labels(reg.get("source_root", ""))
    if disk.get("present"):
        print(f"  {disk['total_files']} files on disk, {disk['ingestible']} ingestible, "
              f"{disk['malformed']} malformed")
    _write("shot_source_corpus.json", {"registered": reg, "on_disk": disk})

    print("== 4. side-collapse decision ==")
    collapse = {lab: SCORP.collapse_side(lab)
                for lab in sorted(disk.get("classes") or reg.get("label_counts") or {})}
    collapsed_counts: collections.Counter = collections.Counter()
    for lab, meta in collapse.items():
        n = (disk.get("classes", {}).get(lab, {}) or {}).get("total",
                                                             reg["label_counts"].get(lab, 0))
        collapsed_counts[meta["collapsed"]] += n
    needs_approval = sorted(k for k, v in collapse.items() if v["requires_approval"])
    print(f"  {len(needs_approval)} of {len(collapse)} classes carry a side prefix; "
          f"collapsing yields {len(collapsed_counts)} classes")
    _write("shot_side_collapse.json",
           {"per_label": collapse,
            "collapsed_counts": dict(sorted(collapsed_counts.items())),
            "classes_requiring_approval": needs_approval,
            "approval_status": SCORP.NOT_APPROVED,
            "note": "the collapsed counts are shown so an owner can see what the decision "
                    "would buy. They are NOT used anywhere in this build."})

    print("== 5. prior observation ==")
    obs = prior_observation()
    print(f"  {obs['model_observed_count']} clip(s) already processed by a model; "
          f"{obs['reviewer_packets']} packets rendered")
    _write("shot_prior_observation.json", obs)

    print("== 6. label usability ==")
    usab = SCORP.label_usability(
        classes={k: v.get("total", 0) for k, v in (disk.get("classes") or {}).items()}
        or reg.get("label_counts", {}),
        authority=SCORP.AUTH_PUBLISHED_DATASET,
        independent_reviewers=0,
        granularity="clip",
        classifier_granularity="contact_event",
        side_axis_blocked=True)
    for b in usab["blockers"]:
        print(f"  BLOCKER {b['blocker']}: {b['detail'][:96]}")
    _write("shot_label_usability.json", usab)

    print("== 7. session-disjoint split feasibility ==")
    sess = _load(os.path.join(ROOT, "outputs", "attribution_footage", "sessions.json"), {})
    c2s = (sess or {}).get("clip_to_session") or {}
    c2l = {vid: r["label_directory"] for vid, r in (reg.get("clips") or {}).items()}
    feas = SCORP.split_feasibility(
        {k: v for k, v in c2s.items() if k in c2l}, c2l,
        minimum_per_class=args.min_per_class)
    print(f"  sessions={feas['sessions']} clips={feas['clips']} "
          f"largest_share={feas['largest_session_share']:.1%} "
          f"feasible={feas['feasible']}")
    for b in feas["blockers"]:
        print(f"  BLOCKER {b['blocker']}: {b['detail'][:96]}")
    _write("shot_split_feasibility.json", feas)

    print("== 8. split construction ==")
    refusal = SCORP.build_split_or_refuse(feas, usab)
    print(f"  {refusal['status']} with {refusal['blocker_count']} blocker(s)")
    _write("shot_split_refusal.json", refusal)

    print("== 9. adequacy ==")
    adeq = SCORP.class_adequacy(
        {k: v.get("total", 0) for k, v in (disk.get("classes") or {}).items()},
        args.min_per_class)
    print(f"  adequacy={adeq['adequacy']}")
    _write("shot_class_adequacy.json", adeq)

    print("\nAUDIT COMPLETE - no split written, no label activated.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
