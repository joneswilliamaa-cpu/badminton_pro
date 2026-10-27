"""
The pipeline entry point. Exits non-zero while any required gate is false.

USAGE
    python -m stroke_governance.pipeline --report      # evaluate and write artifacts
    python -m stroke_governance.pipeline --gates       # gate state only, no writes

It reads the live governance state, runs the computations this package owns, writes the
artifacts, and refuses to generate a training dataset while a gate is closed. The refusal
is the product: an exit code a CI job can act on.
"""
from __future__ import annotations

import argparse
import collections
import io
import json
import logging
import os
import sys
from typing import Any, Dict, List

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from stroke_governance import PIPELINE_VERSION, artifacts, duplicates, features, gates
from stroke_governance import leakage as leak

LOG = logging.getLogger("stroke_governance")

EXTERNAL_MANIFEST = os.path.join(HERE, "EXTERNAL_DATA_MANIFEST.jsonl")
CANDIDATES = os.path.join(HERE, "TRAINING_CANDIDATES.jsonl")
SPLIT = os.path.join(HERE, "TRAINING_DATASET_SPLIT.json")
TRAINING_DATASET = os.path.join(HERE, "TRAINING_DATASET.jsonl")

EXPECTED = {"SERVE": 6081, "DEFENCE": 1678, "NEEDS_REVIEW": 15851, "TOTAL": 23610,
            "duplicate_strokes": 2122, "shared_match_folders": 8,
            "existing_players": 9, "overlapping_players": 5,
            "external_rows_with_overlapping_players": 7814,
            "defensive": {"防守回挑": 871, "防守回抽": 807}}


def _read_jsonl(path: str) -> List[dict]:
    rows = []
    if not os.path.exists(path):
        return rows
    with io.open(path, encoding="utf-8") as handle:
        for line in handle:
            record = json.loads(line)
            if not record.get("_header"):
                rows.append(record)
    return rows


def _json(path: str, default=None):
    if not os.path.exists(path):
        return default
    with io.open(path, encoding="utf-8") as handle:
        return json.load(handle)


def live_state() -> Dict[str, Any]:
    """
    Read the governance state that actually exists. Assumes nothing.

    Every approval field defaults to false/None. Nothing here can approve anything; it
    reports what a human has recorded.
    """
    from streamlit_app.services import domain_review_service as DR
    from streamlit_app.services import stroke_training_set_service as TS

    taxonomy = _json(os.path.join(HERE, "TAXONOMY_APPROVAL_RECORD.json"), {}) or {}
    split_record = _json(os.path.join(HERE, "SPLIT_APPROVAL_RECORD.json"), {}) or {}
    mapping = _json(os.path.join(HERE, "PROPOSED_LABEL_MAPPING.json"), {}) or {}
    video = _json(os.path.join(HERE, "VIDEO_REFERENCE_LIMITATION_REPORT.json"), {}) or {}

    decisions = (taxonomy.get("decisions_required") or {})
    defensive = {row.get("source_label"): row.get("reviewer_decision")
                 for row in (decisions.get("C_DEFENSIVE_LABELS") or [])}
    related = {row.get("label"): row.get("reviewer_decision")
               for row in (decisions.get("D_RELATED_LABELS") or [])}
    video_decision = (video.get("reviewer_decision_required") or {})

    return {
        "registered_domain_reviewers": len(DR.domain_reviewers()),
        "serve_taxonomy_expansion_approved": bool(
            (decisions.get("A_SERVE") or {}).get("decision")),
        "serve_mapping_approved": any(
            m.get("mapping_status") == "APPROVED"
            and m.get("proposed_project_label") == "SERVE"
            for m in (mapping.get("mappings") or [])),
        "defence_axis": (decisions.get("B_DEFENCE") or {}).get("decision"),
        "defence_definition_approved": bool(
            (decisions.get("B_DEFENCE") or {}).get("decision")),
        "defensive_label_decisions": defensive,
        "related_label_decisions": related,
        "missing_video_policy_verified": all(
            v is not None for v in video_decision.values()) if video_decision else False,
        "split_approval": {"approved": bool(split_record.get("SPLIT_APPROVED")),
                           "selected_option": split_record.get("selected_option")},
        "feature_schema": list(TS.feature_schema()["feature_names"]),
        "_taxonomy_record": taxonomy,
    }


def run(write: bool = True) -> Dict[str, Any]:
    external = _read_jsonl(EXTERNAL_MANIFEST)
    state = live_state()
    schema = state.pop("feature_schema")
    LOG.info("external rows=%d  registered domain reviewers=%d",
             len(external), state["registered_domain_reviewers"])

    # ---- duplicates
    dup = duplicates.build_groups(external) if external else {
        "group_count": 0, "duplicate_stroke_count": 0, "groups": [],
        "representatives": [], "duplicate_occurrences": [],
        "groups_spanning_datasets": 0, "shared_match_folders": []}
    dup_validation = duplicates.validate_partitions(external)
    LOG.info("duplicate groups=%d  spanning partitions=%d",
             dup["group_count"], dup_validation["violation_count"])

    # ---- leakage
    ext_match_players, bucket_counts = {}, collections.Counter()
    overlap_rows = 0
    for row in external:
        bucket_counts[row.get("bucket")] += 1
        key = (row.get("source_dataset"), row.get("match_id"))
        players = [p for p in (row.get("match_players") or []) if p]
        if players:
            ext_match_players[key] = {leak.normalise_player(p) for p in players}
        if row.get("player_overlap_with_existing_corpus"):
            overlap_rows += 1

    existing_match_players: Dict[Any, set] = collections.defaultdict(set)
    try:
        from streamlit_app.services import bfmd_audit_service as BF
        for hit in BF._all_hits():
            if hit.get("player_name"):
                existing_match_players[("BFMD", hit["match_id"])].add(
                    leak.normalise_player(hit["player_name"]))
    except Exception as error:                                   # noqa: BLE001
        LOG.warning("existing-corpus players unavailable: %s", error)

    overlap = leak.corpus_overlap(existing_match_players, ext_match_players)
    feasible_existing = leak.player_disjoint_possible(existing_match_players)
    combined = {**ext_match_players, **existing_match_players}
    feasible_combined = leak.player_disjoint_possible(combined)

    split_assign = (_json(SPLIT, {}) or {}).get("assignment") or {}
    existing_by_match = {m[1]: p for m, p in
                         ((k, v) for k, v in existing_match_players.items())}
    spanning = leak.spanning_players(
        {m: part for m, part in split_assign.items()},
        {m: existing_by_match.get(m, set()) for m in split_assign})
    generalization = leak.generalization_claim(spanning)
    LOG.info("player overlap with existing corpus=%d  spanning current split=%d  "
             "generalization=%s", overlap["overlap_count"], len(spanning),
             generalization)

    # ---- feature vectors
    feature_report = features.verify(external, schema) if external else {
        "records": 0, "training_eligible": 0, "passed": False, "schema_size": len(schema)}
    LOG.info("feature vectors complete=%d of %d",
             feature_report.get("with_complete_feature_vector", 0),
             feature_report.get("records", 0))

    # ---- validation of the expected totals (expectations, not the source of truth)
    observed = {"SERVE": bucket_counts.get("SERVE", 0),
                "DEFENCE": bucket_counts.get("DEFENCE", 0),
                "NEEDS_REVIEW": bucket_counts.get("RELATED", 0)
                or bucket_counts.get("NEEDS_REVIEW", 0),
                "TOTAL": len(external)}
    defensive_observed = collections.Counter(
        r.get("source_label") for r in external
        if r.get("source_label") in EXPECTED["defensive"])
    reconciliation = {
        "observed": observed, "expected": {k: EXPECTED[k] for k in observed},
        "reconciles": all(observed[k] == EXPECTED[k] for k in observed),
        "buckets_sum_to_total": (observed["SERVE"] + observed["DEFENCE"]
                                 + observed["NEEDS_REVIEW"]) == observed["TOTAL"],
        "defensive_labels": {"observed": dict(defensive_observed),
                             "expected": EXPECTED["defensive"],
                             "reconciles": dict(defensive_observed)
                             == EXPECTED["defensive"]},
        "duplicates": {"observed": dup["duplicate_stroke_count"],
                       "expected": EXPECTED["duplicate_strokes"]},
        "player_overlap": {"observed": overlap["overlap_count"],
                           "expected": EXPECTED["overlapping_players"]},
        "external_rows_with_overlapping_players": {
            "observed": overlap_rows,
            "expected": EXPECTED["external_rows_with_overlapping_players"]},
        "note": ("Expected values validate the CURRENT dataset. The source records are "
                 "the source of truth; a mismatch is reported, never corrected."),
    }

    gate_state = {**state,
                  "duplicate_validation": dup_validation,
                  "player_overlap_reported": True,
                  "feature_verification": feature_report}
    evaluation = gates.evaluate(gate_state)
    flags = gates.training_flags(evaluation)
    LOG.info("gates passed=%d/%d  first blocker=%s", evaluation["passed"],
             evaluation["total"], evaluation["first_blocking_condition"])

    prov = artifacts.provenance(
        ["EXTERNAL_DATA_MANIFEST.jsonl", "TRAINING_CANDIDATES.jsonl",
         "TRAINING_DATASET_SPLIT.json", "PROPOSED_LABEL_MAPPING.json"], HERE)

    result = {
        **prov,
        "external_rows": len(external),
        "bucket_counts": dict(bucket_counts),
        "reconciliation": reconciliation,
        "duplicates": {k: v for k, v in dup.items()
                       if k not in ("representatives", "duplicate_occurrences",
                                    "groups")},
        "duplicate_partition_validation": dup_validation,
        "player_overlap": overlap,
        "players_spanning_current_split": spanning,
        "player_disjoint_existing": feasible_existing,
        "player_disjoint_combined": feasible_combined,
        "UNSEEN_PLAYER_GENERALIZATION": generalization,
        "feature_verification": feature_report,
        "gates": evaluation,
        "flags": flags,
        "training_dataset_rows": len(_read_jsonl(TRAINING_DATASET)),
        "unresolved_blockers": evaluation["blocked"],
    }

    if write:
        out = artifacts.write_json(
            os.path.join(HERE, "EXTERNAL_DATA_INTEGRATION_GATES.json"), result)
        LOG.info("wrote %s (%d bytes)", out["path"], out["bytes"])
        result["artifact"] = out
    return result


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", action="store_true", help="write artifacts")
    parser.add_argument("--gates", action="store_true", help="gate state only")
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.WARNING if args.quiet else logging.INFO,
                        format="%(levelname)s %(name)s: %(message)s")

    result = run(write=bool(args.report))
    summary = {"pipeline_version": PIPELINE_VERSION,
               "gates": result["gates"]["gates"],
               "passed": result["gates"]["passed"],
               "failed_or_blocked": result["gates"]["failed_or_blocked"],
               "first_blocking_condition":
                   result["gates"]["first_blocking_condition"],
               "flags": result["flags"],
               "training_dataset_rows": result["training_dataset_rows"],
               "UNSEEN_PLAYER_GENERALIZATION":
                   result["UNSEEN_PLAYER_GENERALIZATION"]}
    print(json.dumps(summary, indent=1, ensure_ascii=False))

    if not result["gates"]["all_passed"]:
        LOG.error("BLOCKED: %d of %d gates are false; first blocker is %s. "
                  "No training dataset was generated and no classifier was trained.",
                  result["gates"]["failed_or_blocked"], result["gates"]["total"],
                  result["gates"]["first_blocking_condition"])
        return 1
    LOG.info("every gate passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
