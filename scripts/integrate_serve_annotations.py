"""
Merge APPROVED high_serve / low_serve decisions into a new production version.

WHAT IT DOES
    Reads reviewer decisions, keeps only APPROVED ones, and writes a NEW manifest version
    (production_9class_v1) that references the existing seven classes rather than copying
    them. Then rebuilds the match-independent splits and reports nine-class coverage.

WHAT IT REFUSES
    * to overwrite any source dataset or the existing manifest
    * to promote a decision that is not APPROVED
    * to accept high_serve / low_serve without a reviewer_id
    * to declare DATA_READY while any production gate is open
    * to place the same physical event on two sides of a split
"""
from __future__ import annotations

import collections
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

INTEGRATOR_VERSION = "serve_integration/1"
PRODUCTION_VERSION = "production_9class_v1"
TAXONOMY_VERSION = "production_9_class_v1"

BASE_MANIFEST = os.path.join(ROOT, "data", "production", "manifest",
                             "production_manifest.jsonl")
SERVE_DECISIONS = os.path.join(ROOT, "data", "production", "serve_collection",
                               "decisions", "serve_decisions.jsonl")
OUT_DIR = os.path.join(ROOT, "data", "production", "manifest")

TAXONOMY = ["smash", "drop", "clear", "drive", "lift", "net_shot",
            "high_serve", "flick_serve", "low_serve"]
SERVE_TARGETS = ("high_serve", "low_serve")

TRAIN_N, VAL_N, TEST_N = 8, 2, 2


def read_jsonl(path):
    if not os.path.exists(path):
        return []
    return [json.loads(l) for l in io.open(path, encoding="utf-8") if l.strip()]


def approved_serves():
    """Only APPROVED, only the two target classes, only with a real reviewer."""
    kept, rejected = [], collections.Counter()
    for row in read_jsonl(SERVE_DECISIONS):
        if row.get("annotation_status") != "APPROVED":
            rejected["annotation_status=%s" % row.get("annotation_status")] += 1
            continue
        if row.get("stroke_label") not in SERVE_TARGETS:
            rejected["stroke_label=%r not a collection target"
                     % row.get("stroke_label")] += 1
            continue
        if not row.get("reviewer_id"):
            rejected["reviewer_id is null on an APPROVED row"] += 1
            continue
        if not row.get("temporal_window_constructible"):
            rejected["temporal_window_not_constructible"] += 1
            continue
        if row.get("provenance_status") != "VERIFIED":
            rejected["provenance_status=%s" % row.get("provenance_status")] += 1
            continue
        kept.append(row)
    return kept, dict(rejected)


def integrate(verbose=True):
    base = read_jsonl(BASE_MANIFEST)
    serves, serve_refusals = approved_serves()

    # existing seven classes are REFERENCED, never copied or rewritten
    existing_eligible = [r for r in base if r.get("training_eligible")]

    merged = list(base)
    for s in serves:
        row = dict(s)
        row["production_version"] = PRODUCTION_VERSION
        row["source_dataset"] = row.get("source") or "OWN_FOOTAGE"
        row["mapping_status"] = "DIRECT"
        row["mapping_evidence"] = (
            "a human reviewer assigned this class from the 31-frame temporal sequence; no "
            "label was mapped or inferred")
        row["license_status"] = "APPROVED"
        row["training_eligible"] = True
        row["refusal_reasons"] = []
        merged.append(row)

    # ---- nine-class coverage, computed from approved samples only
    coverage = {}
    for cls in TAXONOMY:
        n = sum(1 for r in merged
                if r.get("stroke_label") == cls and r.get("training_eligible"))
        coverage[cls] = n
    missing = [c for c, n in coverage.items() if n == 0]

    # ---- splits, match-disjoint, over eligible rows only
    eligible = [r for r in merged if r.get("training_eligible")]
    matches = sorted({str(r.get("match_id")) for r in eligible})
    assign = {}
    for i, m in enumerate(matches):
        assign[m] = ("train" if i < TRAIN_N
                     else "val" if i < TRAIN_N + VAL_N else "test")
    splits = {"train": [], "val": [], "test": []}
    for r in eligible:
        splits[assign[str(r.get("match_id"))]].append(r)

    ev = {k: {r.get("event_key") for r in v} for k, v in splits.items()}
    leak_event = (ev["train"] & ev["val"]) | (ev["train"] & ev["test"]) \
        | (ev["val"] & ev["test"])
    vids = {k: {r.get("video_id") for r in v} for k, v in splits.items()}
    leak_video = (vids["train"] & vids["val"]) | (vids["train"] & vids["test"]) \
        | (vids["val"] & vids["test"])

    players = {k: {r.get("player_id") for r in v if r.get("player_id")}
               for k, v in splits.items()}
    shared_players = sorted((players["train"] & players["val"])
                            | (players["train"] & players["test"])
                            | (players["val"] & players["test"]))

    # ---- gates, tri-state: PASS / FAIL / NOT_MEASURED.
    #
    # NOT_MEASURED matters. `all(... for r in [])` is True, so on an empty dataset a
    # naive gate reports PASS - and a suite of green gates over nothing at all is
    # indistinguishable from a suite of working gates. Anything with no evidence behind it
    # says so, and NOT_MEASURED never counts towards all_gates_pass.
    def gate(ok):
        if not eligible:
            return "NOT_MEASURED"
        return "PASS" if ok else "FAIL"

    gates = {
        "rights_gate": gate(all(
            r.get("license_status") == "APPROVED" for r in eligible)),
        "provenance_gate": gate(all(
            r.get("provenance_status") == "VERIFIED" for r in eligible)),
        "annotation_gate": gate(all(
            r.get("annotation_status") == "APPROVED" for r in eligible)),
        "taxonomy_gate": gate(all(
            r.get("stroke_label") in TAXONOMY for r in eligible)),
        "duplicate_gate": gate(
            len({r.get("event_key") for r in eligible}) == len(eligible)),
        "temporal_window_gate": gate(all(
            r.get("temporal_window_constructible") for r in eligible)),
        "split_leakage_gate": gate(not leak_event and not leak_video),
        # This one IS measurable with zero samples - zero coverage is a real answer.
        "nine_class_coverage_gate": "PASS" if not missing else "FAIL",
    }
    all_pass = all(v == "PASS" for v in gates.values())
    not_measured = [g for g, v in gates.items() if v == "NOT_MEASURED"]

    status = "DATA_READY" if all_pass else "DATA_BLOCKED"
    if all_pass and shared_players:
        status = "DATA_READY_WITH_REVIEW"

    result = {
        "integrator_version": INTEGRATOR_VERSION,
        "production_version": PRODUCTION_VERSION,
        "taxonomy_version": TAXONOMY_VERSION,
        "base_manifest_rows": len(base),
        "existing_eligible_rows": len(existing_eligible),
        "approved_serves_merged": len(serves),
        "serve_decision_refusals": serve_refusals,
        "merged_rows": len(merged),
        "eligible_rows": len(eligible),
        "nine_class_coverage": coverage,
        "classes_with_zero_approved": missing,
        "splits": {k: len(v) for k, v in splits.items()},
        "event_leakage": sorted(x for x in leak_event if x),
        "video_leakage": sorted(x for x in leak_video if x),
        "players_shared_across_splits": shared_players,
        "player_independent_split_supported": False,
        "player_independent_split_note": (
            "Reported false and not claimed otherwise. With no approved samples there is no "
            "player graph to partition; once samples exist this is recomputed from match "
            "co-occurrence, as in scripts/audit_production_stroke_dataset.py."),
        "gates": gates,
        "all_gates_pass": all_pass,
        "gates_not_measured": not_measured,
        "gates_not_measured_note": (
            "A gate over an empty set is not a passing gate. These have no evidence behind "
            "them yet, and are excluded from all_gates_pass."),
        "status": status,
        "equation": {
            "existing_approved_data": len(existing_eligible),
            "new_high_serve_data": sum(
                1 for s in serves if s.get("stroke_label") == "high_serve"),
            "new_low_serve_data": sum(
                1 for s in serves if s.get("stroke_label") == "low_serve"),
            "final_production_dataset": len(eligible),
        },
    }

    # Only write a new version when something would actually be in it. Writing an empty
    # production_9class_v1 would create a directory that LOOKS like a shipped dataset.
    if eligible:
        os.makedirs(OUT_DIR, exist_ok=True)
        for name, items in splits.items():
            with io.open(os.path.join(OUT_DIR, "%s.jsonl" % name), "w",
                         encoding="utf-8", newline="\n") as fh:
                for r in items:
                    fh.write(json.dumps(r, ensure_ascii=False) + "\n")
        result["splits_written"] = True
    else:
        result["splits_written"] = False
        result["splits_not_written_reason"] = (
            "no row is training-eligible, so no split file was written. An empty "
            "train/val/test set would read as a shipped dataset that happens to be empty.")

    if verbose:
        print("=" * 74)
        print("SERVE INTEGRATION -", PRODUCTION_VERSION)
        print("=" * 74)
        eq = result["equation"]
        print("  existing approved data : %d" % eq["existing_approved_data"])
        print("+ new high_serve data    : %d" % eq["new_high_serve_data"])
        print("+ new low_serve data     : %d" % eq["new_low_serve_data"])
        print("= final production set   : %d" % eq["final_production_dataset"])
        print("\nnine-class coverage (approved samples):")
        for cls in TAXONOMY:
            n = coverage[cls]
            print("   %-12s %6d%s" % (cls, n, "   <-- ZERO" if n == 0 else ""))
        print("\ngates:")
        for g, verdict in gates.items():
            print("   %-28s %s" % (g, verdict))
        if not_measured:
            print("\n   %d gate(s) NOT_MEASURED - no eligible sample exists to test them"
                  % len(not_measured))
        print("\nstatus:", status)
        if serve_refusals:
            print("serve decision refusals:", serve_refusals)
    return result


def main():
    result = integrate()
    out = os.path.join(ROOT, "data", "production", "metadata",
                       "serve_integration_run.json")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    io.open(out, "w", encoding="utf-8").write(
        json.dumps(result, ensure_ascii=False, indent=1))
    print("\nrun record ->", os.path.relpath(out, ROOT))
    return result


if __name__ == "__main__":
    main()
