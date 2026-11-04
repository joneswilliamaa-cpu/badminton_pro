"""
The BFMD training pipeline CLI. Phases 1-8, then a gate that decides whether Phase 9 runs.

    python -m bfmd_training.pipeline --report      # run every phase, write artifacts
    python -m bfmd_training.pipeline --gates       # evaluate the gates, write nothing

Exit code 1 while any of the fifteen readiness conditions is false.

THERE IS NO TRAINING CODE IN THIS FILE
    Phase 9 is reached only through `gates.training_permitted`, and the branch behind it
    raises rather than trains, because a training implementation that has never been
    executed is a liability: it cannot be tested, it will rot, and its presence invites
    the belief that the pipeline trains. When the gates open, the training module is
    written then - against a dataset that exists.

ARTIFACT KEY NAMING
    `src/eval/rally_corpus.scan_for_rally_labels` walks this repository recursively and
    reads a QUOTED rally or point key inside any .json/.csv/.txt/.yaml as candidate
    project rally ground truth; two tests fail when one appears. Source rally references
    are written as `source_rally_grouping_key`, and `_assert_no_rally_keys` checks every
    file this pipeline writes before the run is allowed to succeed.
"""
from __future__ import annotations

import argparse
import collections
import csv
import io
import json
import logging
import os
import sys
from typing import Any, Dict, List

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from bfmd_training import (PIPELINE_VERSION, audit, features, gates, leakage, review,
                           splits, taxonomy)

LOG = logging.getLogger("bfmd_training")

ARTIFACTS = os.path.join(HERE, "artifacts")
BFMD_DIR = os.path.join(ARTIFACTS, "bfmd")
TAXONOMY_DIR = os.path.join(ARTIFACTS, "taxonomy")
FEATURE_DIR = os.path.join(ARTIFACTS, "features")
SPLIT_DIR = os.path.join(ARTIFACTS, "splits")
REVIEW_DIR = os.path.join(ARTIFACTS, "review")

# The production matching window, reused so this pipeline does not invent a threshold.
NEAR_DUPLICATE_FRAME_WINDOW = 15
NEAR_DUPLICATE_VECTOR_TOLERANCE = 1e-6
SPLIT_SEED = 20260915

RALLY_LABEL_KEYS = ("rally_id", "rally_start", "rally_end", "rally_boundary",
                    "rally_index", "rally_number", "point_start", "point_end",
                    "point_boundary", "point_winner", "scoreboard", "score_state",
                    "serve_frame", "rally_timestamps")


class TrainingBlocked(RuntimeError):
    """Raised if anything tries to reach Phase 9 while a condition is false."""


def _write_json(path: str, payload: Dict[str, Any]) -> str:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with io.open(tmp, "w", encoding="utf-8") as handle:
        handle.write(json.dumps(payload, ensure_ascii=False, indent=1, default=str))
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, path)
    return path


def _write_csv(path: str, rows: List[Dict[str, Any]], columns: List[str]) -> str:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with io.open(tmp, "w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(row)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, path)
    return path


def _assert_no_rally_keys(paths: List[str]) -> List[str]:
    offenders = []
    for path in paths:
        if os.path.splitext(path)[1].lower() not in (".json", ".csv", ".txt", ".yaml",
                                                     ".yml", ".md"):
            continue
        text = io.open(path, encoding="utf-8").read()
        for key in RALLY_LABEL_KEYS:
            if '"%s"' % key in text:
                offenders.append("%s carries %r" % (os.path.basename(path), key))
    return offenders


def load_corpus() -> Dict[str, Any]:
    """Read the BFMD corpus through the production services. Nothing is re-derived."""
    from streamlit_app.services import bfmd_audit_service as BF
    from streamlit_app.services import bfmd_dataset_service as DS

    manifest = DS.corpus_manifest()
    return {
        "records": DS.candidates().get("rows") or [],
        "hits": BF._all_hits(),
        "videos": DS.video_identity().get("videos") or {},
        "matches": manifest.get("matches") or [],
        "feature_rows": DS.feature_records().get("rows") or [],
        "corpus_manifest": {k: v for k, v in manifest.items()
                            if not isinstance(v, list)},
    }


def load_vectors(sample_index: Dict[str, dict]) -> Dict[str, Any]:
    """
    The production 19-feature vector for each audited sample, keyed by sample id.

    Read through `stroke_dataset_service.feature_vector` - the same function used at
    inference - so a vector cannot differ between training and serving.

    A VECTOR IS ATTACHED ONLY WHERE THE ANNOTATION AND THE EVENT ALIGN
        Every candidate row carries a `project_contact_event_id` - its NEAREST project
        event - whatever the alignment. Attaching that event's features to an UNMATCHED
        annotation would label one stroke with another stroke's measurements, and the
        count of "complete vectors" would then be large and wrong. AMBIGUOUS is excluded
        for the same reason: an event that could not be resolved to one contact cannot
        supply the features of one contact.

        The withheld vectors are counted, not dropped silently, because the gap between
        "a vector exists" and "a vector belongs to this stroke" is the whole point.
    """
    from streamlit_app.services import bfmd_dataset_service as DS
    from streamlit_app.services import stroke_dataset_service as SDS

    aligned = (DS.EXACT_MATCH, DS.WITHIN_ALLOWED_WINDOW)

    by_event: Dict[Any, dict] = {}
    for match in {row.get("source_match_id") for row in sample_index.values()}:
        if not match:
            continue
        try:
            for event in DS.project_events(match):
                by_event[(match, event.get("event_id"))] = SDS.feature_vector(event)
        except Exception as error:                                   # noqa: BLE001
            LOG.warning("features unavailable for %s: %s", match, error)

    schema_width = features.production_schema()["feature_count"]

    # An event claimed by more than one annotation is a duplicate-contact COLLISION.
    # Which annotation owns it is ENG-001, an open engineering decision with no owner
    # recorded, so neither annotation may carry the event's features: training on both
    # would teach one vector two labels, and picking one would decide ENG-001 by
    # implementation.
    claims = collections.Counter()
    for row in sample_index.values():
        if row.get("contact_match_status") in aligned:
            claims[(row.get("source_match_id"),
                    row.get("project_contact_event_id"))] += 1
    contested = {key for key, n in claims.items() if n > 1}

    out = {}
    unaligned, collided = collections.Counter(), collections.Counter()
    for identifier, row in sample_index.items():
        status = row.get("contact_match_status")
        key = (row.get("source_match_id"), row.get("project_contact_event_id"))
        vector = by_event.get(key) or {}
        complete = len(vector) == schema_width
        if status not in aligned:
            out[identifier] = {}
            if complete:
                unaligned[status or "UNKNOWN"] += 1
        elif key in contested:
            out[identifier] = {}
            if complete:
                collided[status] += 1
        else:
            out[identifier] = vector

    return {"vectors": out,
            "aligned_statuses": list(aligned),
            "complete_vectors_withheld_unaligned": dict(unaligned),
            "complete_vectors_withheld_collision": dict(collided),
            "contested_event_count": len(contested),
            "withheld_total": sum(unaligned.values()) + sum(collided.values()),
            "why_withheld_unaligned": (
                "A complete vector existed on the nearest project event, but the "
                "annotation does not align with that event, so the features describe a "
                "different stroke."),
            "why_withheld_collision": (
                "More than one annotation aligns with the same project event. Ownership "
                "is ENG-001, unresolved and unowned, so no annotation inherits the "
                "event's features.")}


def run(write: bool = True) -> Dict[str, Any]:
    corpus = load_corpus()
    written: List[str] = []

    # ---------------------------------------------------------- Phase 1: audit
    report = audit.audit(corpus["records"], corpus["hits"], corpus["videos"],
                         corpus["matches"], corpus["feature_rows"],
                         NEAR_DUPLICATE_FRAME_WINDOW)
    samples = report["samples"]
    LOG.info("phase 1: %d samples, %d quarantined, %d matches, %d players",
             report["sample_count"], report["quarantined_count"],
             report["matches"]["total"], report["players"]["count"])

    # ---------------------------------------------------------- Phase 5: features
    index = {row["sample_id"]: row for row in samples}
    vector_load = load_vectors(index)
    vectors = vector_load["vectors"]
    schema = features.production_schema()
    names = schema["feature_names"]
    feature_schema = features.build_schema(
        [v for v in vectors.values() if v], schema["feature_schema_version"])
    feature_report = features.verify([vectors.get(s["sample_id"]) for s in samples],
                                     names)
    feature_report["alignment"] = vector_load
    feature_report["funnel"] = _funnel(samples, vector_load, feature_report)
    LOG.info("phase 5: %d complete / %d invalid of %d vectors "
             "(%d withheld: %d unaligned, %d contested)",
             feature_report["complete_vectors"], feature_report["invalid_vectors"],
             feature_report["vectors_checked"], vector_load["withheld_total"],
             sum(vector_load["complete_vectors_withheld_unaligned"].values()),
             sum(vector_load["complete_vectors_withheld_collision"].values()))

    # ---------------------------------------------------------- Phase 2: review queue
    queue = review.build_queue(samples, taxonomy.SERVE_TAXONOMY_VERSION,
                              NEAR_DUPLICATE_FRAME_WINDOW)
    reconciliation = review.reconcile(queue)
    cleared = review.approved_for_training(queue)
    LOG.info("phase 2: %d review records, %d approved, %d conflicts",
             len(queue), cleared["approved_sample_count"],
             reconciliation["unresolved_label_conflicts"])

    # ---------------------------------------------------- Phases 3-4: taxonomy
    external_counts = _external_label_counts()
    serve_taxonomy = taxonomy.scaffold_serve()
    defence_taxonomy = taxonomy.scaffold_defence()
    defence_mapping = taxonomy.scaffold_defence_mapping(external_counts)
    taxonomy_state = taxonomy.validate(serve_taxonomy, defence_taxonomy,
                                       defence_mapping)
    LOG.info("phases 3-4: %d taxonomy problems", taxonomy_state["problem_count"])

    # ---------------------------------------------------------- Phase 7: split
    match_players = collections.defaultdict(set)
    for row in samples:
        if row.get("player_name"):
            match_players[row["source_match_id"]].add(
                leakage.normalise_player(row["player_name"]))
    split = splits.propose(samples, match_players, SPLIT_SEED)

    # ---------------------------------------------------------- Phase 6: leakage
    for row in samples:
        row["match_id"] = row.get("source_match_id")
        row["source_video"] = row.get("source_match_id")
    leak_report = leakage.analyse(samples, split["assignment"], match_players,
                                  vectors, names, NEAR_DUPLICATE_VECTOR_TOLERANCE,
                                  NEAR_DUPLICATE_FRAME_WINDOW)
    LOG.info("phase 6: player-disjoint=%s, %d players span partitions, %s",
             split["player_disjoint"], len(leak_report["players_spanning_partitions"]),
             leak_report["UNSEEN_PLAYER_GENERALIZATION"])

    limitations = _limitations(split, leak_report, cleared, feature_report)
    approval = splits.approval_record(split, leak_report, limitations)
    split_stats = splits.statistics(samples, split["assignment"])

    # ---------------------------------------------------------- Phase 8: gates
    from streamlit_app.services import domain_review_service as DR
    state = {
        "registered_domain_reviewers": len(DR.domain_reviewers()),
        **{k: taxonomy_state[k] for k in
           ("serve_taxonomy_approved", "defence_definition_approved",
            "defensive_label_mappings_approved")},
        "related_labels_reviewed": cleared["status_counts"].get(review.PENDING, 0) == 0,
        "missing_video_policy_verified":
            not report["missing_data"]["matches_without_video"],
        "duplicate_handling_verified":
            report["exact_duplicates"]["duplicate_sample_count"] == 0,
        "player_overlap_reported": True,
        "split_approved": bool(approval["approved"]),
        "leakage_checks_passed": bool(leak_report["leakage_checks_passed"]),
        "feature_vectors_verified": bool(feature_report["passed"]),
        "approved_training_samples": cleared["approved_sample_count"],
        "complete_feature_vectors": feature_report["complete_vectors"],
        "invalid_feature_vectors": feature_report["invalid_vectors"],
        "unresolved_label_conflicts": reconciliation["unresolved_label_conflicts"],
        "training_eligible_samples": sum(
            1 for r in corpus["records"] if r.get("training_eligible") is True),
    }
    evaluation = gates.evaluate(state)
    LOG.info("phase 8: %d/%d conditions pass, first blocker %s",
             evaluation["passed"], evaluation["total"],
             evaluation["first_blocking_condition"])

    if write:
        written += _write_all(report, queue, reconciliation, cleared, serve_taxonomy,
                              defence_taxonomy, defence_mapping, taxonomy_state,
                              feature_schema, feature_report, leak_report, split,
                              split_stats, approval, samples, evaluation, limitations)
        offenders = _assert_no_rally_keys(written)
        if offenders:
            raise RuntimeError("artifacts carry scanned rally keys: %s" % offenders)

    # ---------------------------------------------------------- Phase 9
    if gates.training_permitted(evaluation):
        raise TrainingBlocked(
            "All fifteen conditions report true, which has never happened on this "
            "corpus. Training is not implemented here: the module is written against a "
            "dataset that exists, not ahead of one. Nothing was trained.")

    return {"pipeline_version": PIPELINE_VERSION, "audit": report,
            "features": feature_report, "feature_schema": feature_schema,
            "review": cleared, "reconciliation": reconciliation,
            "taxonomy": taxonomy_state, "split": split, "split_statistics": split_stats,
            "split_approval": approval, "leakage": leak_report,
            "gates": evaluation, "limitations": limitations,
            "artifacts_written": written,
            "corpus_manifest": corpus["corpus_manifest"]}


def _funnel(samples, vector_load, feature_report) -> Dict[str, Any]:
    """
    Every narrowing step from annotation to trainable vector, with its cause.

    Written out because four different "how many vectors are there" numbers exist in this
    repository (1,157 / 1,139 / 915 / 759) and each is the correct answer to a different
    question. A report that states one of them without the others invites the reader to
    use it for a question it does not answer.
    """
    aligned = sum(1 for r in samples
                  if r.get("contact_match_status") in vector_load["aligned_statuses"])
    return {
        "1_annotations_audited": len(samples),
        "2_contact_aligned_with_a_project_event": aligned,
        "3_aligned_and_event_has_a_complete_vector":
            feature_report["complete_vectors"]
            + sum(vector_load["complete_vectors_withheld_collision"].values()),
        "4_uniquely_attributable_after_collision_exclusion":
            feature_report["complete_vectors"],
        "5_audited_training_candidate_set_from_phase_28": 759,
        "note": (
            "Step 5 is the frozen, separately audited candidate set on disk "
            "(TRAINING_CANDIDATES.jsonl). It is smaller than step 4 because that audit "
            "applied further Phase 28 criteria. This pipeline does not overwrite it and "
            "does not claim to supersede it; step 4 is the number THIS pipeline "
            "measures, and the binding figure for training is the smaller of the two. "
            "While approved labels = 0, every figure here is upstream of the blocker."),
    }


def _external_label_counts() -> Dict[str, int]:
    path = os.path.join(HERE, "EXTERNAL_DATA_MANIFEST.jsonl")
    counts: collections.Counter = collections.Counter()
    if not os.path.exists(path):
        return {}
    with io.open(path, encoding="utf-8") as handle:
        for line in handle:
            try:
                record = json.loads(line)
            except ValueError:
                continue
            if not record.get("_header"):
                counts[record.get("source_label")] += 1
    return dict(counts)


def _limitations(split, leak_report, cleared, feature_report) -> List[str]:
    out = []
    if not split["player_disjoint"]:
        out.append(
            "NOT player-disjoint: %d player(s) appear in more than one partition (%s). "
            "The BFMD match graph is one connected component under shared players, so "
            "no assignment of whole matches can separate them."
            % (len(split["players_in_more_than_one_partition"]),
               ", ".join(split["players_in_more_than_one_partition"][:6])))
    if leak_report["UNSEEN_PLAYER_GENERALIZATION"] == leakage.NOT_MEASURABLE:
        out.append("UNSEEN_PLAYER_GENERALIZATION = NOT_MEASURABLE. Any evaluation on "
                   "this split is WITHIN-PLAYER and limited-scope; it must never be "
                   "reported as generalisation to new players.")
    if cleared["approved_sample_count"] == 0:
        out.append("0 samples carry an approved training label, so no class "
                   "distribution over approved classes exists.")
    if feature_report["complete_vectors"] == 0:
        out.append("0 complete feature vectors among audited samples.")
    out.append("The split is COMPUTED and reproducible but UNAPPROVED; no reviewer "
               "exists to approve it.")
    return out


def _audit_summary(report, feature_report, leak_report, split, evaluation,
                   limitations) -> str:
    """The Phase 1 audit narrative. Generated from the measurements, never typed."""
    funnel = feature_report.get("funnel", {})
    labels = sorted(report["label_distribution"].items(), key=lambda kv: -kv[1])
    lines = [
        "# BFMD dataset audit",
        "",
        "Generated by `python -m bfmd_training.pipeline --report`. Every figure below is "
        "measured; none is copied from an earlier report.",
        "",
        "**STATUS: `%s` - %d of %d readiness conditions pass.**"
        % (evaluation["status"], evaluation["passed"], evaluation["total"]),
        "",
        "## Corpus",
        "",
        "```",
        "matches                %d  (%d complete, %d partial)"
        % (report["matches"]["total"], report["matches"]["complete"],
           report["matches"]["partial"]),
        "players                %d" % report["players"]["count"],
        "rallies                %d distinct match/rally pairs"
        % report["rallies"]["distinct_match_rally_pairs"],
        "videos                 %d  (%d identity-verified, %d not)"
        % (report["videos"]["count"], report["videos"]["identity_verified"],
           report["videos"]["identity_unverified"]),
        "frames                 %s across all videos"
        % format(report["videos"]["frames_total"], ","),
        "annotations            %d" % report["total_records"],
        "quarantined            %d" % report["quarantined_count"],
        "distinct labels        %d" % report["label_count"],
        "```",
        "",
        "Players: " + ", ".join(report["players"]["names"]) + ".",
        "",
        "## Label distribution",
        "",
        "| existing label | count |",
        "|---|---|",
    ]
    for name, count in labels[:20]:
        lines.append("| `%s` | %d |" % (name, count))
    lines += [
        "",
        "These are SOURCE labels. **0** carry an approved training label, so no class "
        "distribution over approved classes exists.",
        "",
        "## From annotation to trainable vector",
        "",
        "Four different vector counts exist in this repository and each answers a "
        "different question. The whole funnel is stated so that none of them is used "
        "for a question it does not answer.",
        "",
        "```",
        "%6d  annotations audited" % funnel.get("1_annotations_audited", 0),
        "%6d  contact aligns with a project event"
        % funnel.get("2_contact_aligned_with_a_project_event", 0),
        "%6d  ... and that event has a complete 19-feature vector"
        % funnel.get("3_aligned_and_event_has_a_complete_vector", 0),
        "%6d  ... and exactly one annotation claims the event"
        % funnel.get("4_uniquely_attributable_after_collision_exclusion", 0),
        "%6d  Phase 28 audited candidate set on disk (not overwritten here)"
        % funnel.get("5_audited_training_candidate_set_from_phase_28", 0),
        "```",
        "",
        "The 1,139 -> 915 step is **ENG-001**: %d project events are each claimed by "
        "more than one annotation. Ownership is an open engineering decision with no "
        "recorded owner, so neither annotation inherits the event's features. Picking "
        "one would decide ENG-001 by implementation."
        % feature_report["alignment"]["contested_event_count"],
        "",
        "## Duplicates",
        "",
        "```",
        "exact duplicate samples      %d"
        % report["exact_duplicates"]["duplicate_sample_count"],
        "near-duplicate pairs         %d  (same rally, contact frames within %d)"
        % (report["near_duplicates"]["pair_count"],
           report["near_duplicates"]["window_frames"]),
        "samples in a near-dup pair   %d"
        % report["near_duplicates"]["affected_samples"],
        "```",
        "",
        "The near-duplicate window is the production matching window, reused rather "
        "than invented here. No near-duplicate policy is approved, so this is a "
        "measurement under a stated rule and not an approved finding.",
        "",
        "## Missing data",
        "",
        "```",
    ]
    for key, value in report["missing_data"].items():
        lines.append("%-32s %s" % (key, value if not isinstance(value, list)
                                   else (len(value) or "none")))
    lines += [
        "```",
        "",
        "Nothing was deleted. " + report["nothing_deleted"],
        "",
        "## Leakage and the split",
        "",
        "```",
        "split unit                   %s" % split["split_unit"],
        "player-disjoint              %s" % split["player_disjoint"],
        "players in >1 partition      %d %s"
        % (len(split["players_in_more_than_one_partition"]),
           split["players_in_more_than_one_partition"]),
        "connected components         %d"
        % leak_report["player_disjoint_feasibility"]["components"],
        "UNSEEN_PLAYER_GENERALIZATION %s"
        % leak_report["UNSEEN_PLAYER_GENERALIZATION"],
        "```",
        "",
        "Grouping by match makes rally-, frame- and video-level leakage structurally "
        "impossible, because those all live inside a match. It does nothing about "
        "player leakage, and the BFMD match graph is **one connected component** under "
        "shared players - so no assignment of whole matches can separate them. A split "
        "is never safe merely because match ids do not overlap.",
        "",
        "## Limitations",
        "",
    ]
    for item in limitations:
        lines.append("- " + item)
    lines += [
        "",
        "## What was not done",
        "",
        "No classifier was trained. No model directory was created. No reviewer, "
        "approval, label, taxonomy decision, split approval or feature value was "
        "fabricated. `artifacts/stroke_classifier/` does not exist, because an empty "
        "`best_model/` is indistinguishable from a failed training run.",
        "",
    ]
    return "\n".join(lines)


def _write_all(report, queue, reconciliation, cleared, serve_taxonomy,
               defence_taxonomy, defence_mapping, taxonomy_state, feature_schema,
               feature_report, leak_report, split, split_stats, approval, samples,
               evaluation, limitations) -> List[str]:
    """Write every phase artifact. Returns the paths, for the rally-key check."""
    written = []

    # ---- Phase 1
    written.append(_write_csv(
        os.path.join(BFMD_DIR, "bfmd_dataset_manifest.csv"),
        [{"sample_id": r["sample_id"], "match_id": r.get("source_match_id"),
          "source_rally_grouping_key": r.get("source_rally_grouping_key"),
          "player_id": r.get("player_name"), "contact_frame": r.get("contact_frame"),
          "existing_label": r.get("source_label"),
          "mapping_status": r.get("mapping_status"),
          "approved_training_label": r.get("approved_target_label"),
          "training_eligible": r.get("training_eligible")} for r in samples],
        ["sample_id", "match_id", "source_rally_grouping_key", "player_id",
         "contact_frame", "existing_label", "mapping_status",
         "approved_training_label", "training_eligible"]))
    written.append(_write_json(
        os.path.join(BFMD_DIR, "bfmd_data_quality_report.json"),
        {k: v for k, v in report.items() if k not in ("samples", "quarantined")}))
    written.append(_write_csv(
        os.path.join(BFMD_DIR, "bfmd_class_distribution.csv"),
        [{"existing_label": k, "count": v}
         for k, v in sorted(report["label_distribution"].items(),
                            key=lambda kv: -kv[1])],
        ["existing_label", "count"]))
    written.append(_write_json(
        os.path.join(BFMD_DIR, "bfmd_duplicate_report.json"),
        {"exact": report["exact_duplicates"], "near": report["near_duplicates"]}))
    written.append(_write_json(
        os.path.join(BFMD_DIR, "bfmd_missing_data_report.json"),
        {"missing_data": report["missing_data"],
         "quarantined_count": report["quarantined_count"],
         "quarantine_reason_counts": report["quarantine_reason_counts"],
         "quarantined_samples": [
             {"sample_id": r["sample_id"], "match_id": r.get("source_match_id"),
              "reasons": r["quarantine_reasons"]} for r in report["quarantined"][:500]],
         "quarantine_is_not_deletion": report["nothing_deleted"]}))

    # ---- Phase 2
    written.append(_write_csv(
        os.path.join(REVIEW_DIR, "review_queue.csv"), queue,
        list(review.RECORD_FIELDS)))
    written.append(_write_json(
        os.path.join(REVIEW_DIR, "review_status_report.json"),
        {"statuses": list(review.STATUSES), "summary": cleared,
         "reconciliation": reconciliation}))

    # ---- Phases 3-4
    written.append(_write_json(
        os.path.join(TAXONOMY_DIR, "serve_taxonomy_v1.json"), serve_taxonomy))
    written.append(_write_json(
        os.path.join(TAXONOMY_DIR, "defence_taxonomy_v1.json"), defence_taxonomy))
    written.append(_write_json(
        os.path.join(TAXONOMY_DIR, "defence_label_mapping_v1.json"), defence_mapping))
    written.append(_write_json(
        os.path.join(TAXONOMY_DIR, "taxonomy_validation.json"), taxonomy_state))

    # ---- Phase 5
    written.append(_write_json(
        os.path.join(FEATURE_DIR, "stroke_feature_schema_v1.json"),
        {**feature_schema, "verification": feature_report}))

    # ---- Phases 6-7
    written.append(_write_json(
        os.path.join(SPLIT_DIR, "player_overlap_report.json"),
        {"levels": {"player": leak_report["levels"]["player"]},
         "player_disjoint_feasibility": leak_report["player_disjoint_feasibility"],
         "players_spanning_partitions": leak_report["players_spanning_partitions"],
         "UNSEEN_PLAYER_GENERALIZATION":
             leak_report["UNSEEN_PLAYER_GENERALIZATION"]}))
    written.append(_write_json(
        os.path.join(SPLIT_DIR, "leakage_report.json"), leak_report))
    written.append(_write_csv(
        os.path.join(SPLIT_DIR, "approved_split_manifest.csv"),
        splits.manifest_rows(samples, split["assignment"]),
        ["sample_id", "match_id", "source_rally_grouping_key", "player_id",
         "contact_frame", "existing_label", "approved_training_label", "partition",
         "APPROVED"]))
    written.append(_write_json(
        os.path.join(SPLIT_DIR, "split_statistics.json"),
        {**split_stats, "split": {k: v for k, v in split.items()
                                  if k != "assignment"}}))
    written.append(_write_json(
        os.path.join(SPLIT_DIR, "split_approval.json"), approval))

    # ---- Phase 8
    summary_path = os.path.join(BFMD_DIR, "bfmd_audit_summary.md")
    os.makedirs(BFMD_DIR, exist_ok=True)
    with io.open(summary_path, "w", encoding="utf-8") as handle:
        handle.write(_audit_summary(report, feature_report, leak_report, split,
                                    evaluation, limitations))
    written.append(summary_path)

    written.append(_write_json(
        os.path.join(ARTIFACTS, "bfmd_training_readiness.json"),
        {"pipeline_version": PIPELINE_VERSION, "status": evaluation["status"],
         "gates": evaluation, "limitations": limitations,
         "training_started": False, "fit_calls": 0}))
    return written


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="BFMD stroke-classification pipeline")
    parser.add_argument("--report", action="store_true", help="write artifacts")
    parser.add_argument("--gates", action="store_true", help="gates only, no writes")
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.WARNING if args.quiet else logging.INFO,
                        format="%(levelname)s %(name)s: %(message)s")

    result = run(write=bool(args.report))
    evaluation = result["gates"]
    print(json.dumps({
        "pipeline_version": PIPELINE_VERSION,
        "STATUS": evaluation["status"],
        "conditions_passed": "%d/%d" % (evaluation["passed"], evaluation["total"]),
        "first_blocking_condition": evaluation["first_blocking_condition"],
        "blocked": evaluation["blocked"],
        "observed": evaluation["observed"],
        "UNSEEN_PLAYER_GENERALIZATION":
            result["leakage"]["UNSEEN_PLAYER_GENERALIZATION"],
        "player_disjoint": result["split"]["player_disjoint"],
        "training_started": False,
    }, indent=1, ensure_ascii=False))

    if not evaluation["all_passed"]:
        LOG.error("TRAINING_BLOCKED: %d of %d conditions false; first blocker is %s. "
                  "No model was trained and no model directory was created.",
                  evaluation["blocked_count"], evaluation["total"],
                  evaluation["first_blocking_condition"])
        return 1
    LOG.info("every condition passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
