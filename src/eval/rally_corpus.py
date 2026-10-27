"""
RALLY CORPUS AUDIT, BOUNDARY METRICS, FROZEN EVALUATION LOCK AND THE PROMOTION GATE.

WHAT THIS MODULE IS FOR
    Deciding whether a rally-boundary accuracy claim is possible, and refusing in writing
    when it is not. Every function here is allowed to return "no". None may manufacture a
    label, a split, a tolerance, a threshold or an accuracy.

THE REFUSAL THAT MATTERS MOST HERE
    Rally boundaries look measurable without ground truth. You can count segments, measure
    their durations, and compute how often the segmenter hesitated - and none of that says
    whether a single boundary is in the right place. `boundary_metrics` therefore requires
    (truth, prediction) interval pairs and returns NOT_MEASURED when given none. There is
    no code path that derives a proxy accuracy from shuttle visibility, and the temptation
    to build one is exactly why this is written down.

THE MATCHING TOLERANCE IS AN INPUT, NOT A CHOICE
    Whether a predicted start 12 frames from the true start counts as correct is the single
    most outcome-determining parameter in rally evaluation. It is required as an explicit
    argument, must be locked before the frozen set is opened, and is recorded in the lock.
    No default is supplied anywhere.

THE FROZEN BUDGET IS ONE, AND A FAILED CHECK COSTS NOTHING
    `open_frozen_once` refuses unless the integrity audit passes AND the access count is 0.
    A refused attempt records a refusal and leaves the budget intact, so a broken lock
    cannot burn the single evaluation this lineage gets.
"""
from __future__ import annotations

import collections
import hashlib
import json
import math
import os
import random
from typing import Any, Dict, List, Optional, Sequence, Tuple

AUDIT_VERSION = "rally_corpus_audit/1"
METRICS_VERSION = "rally_boundary_metrics/1"
LOCK_VERSION = "rally_evaluation_lock/1"
GATE_VERSION = "rally_promotion_gate/1"

NOT_MEASURED = "NOT_MEASURED"
NOT_APPROVED = "NOT_APPROVED"
REFUSED_NOT_LOCKED = "REFUSED_NOT_LOCKED"
REFUSED = "REFUSED"
PROMOTED = "PROMOTED"
NOT_PROMOTED = "NOT_PROMOTED"

# What a rally annotation would look like. Searched for, never emitted.
RALLY_LABEL_KEYS = ("rally_id", "rally_start", "rally_end", "rally_boundary",
                    "rally_index", "rally_number", "point_start", "point_end",
                    "point_boundary", "point_winner", "scoreboard", "score_state",
                    "serve_frame", "rally_timestamps")

# Files that carry the vocabulary because they DECLARE it in order to refuse it. A hit
# inside one of these is the guard, not a corpus - the same self-reference trap that has
# now recurred nine times in this project.
SELF_REFERENCE_PATHS = (
    os.path.join("src", "components", "rally_segmentation.py"),
    os.path.join("src", "eval", "rally_corpus.py"),
    os.path.join("src", "schemas", "perception_schema.py"),
    os.path.join("src", "config_validation.py"),
    os.path.join("src", "tests", "test_rally_segmentation.py"),
    "RALLY_SEGMENTATION_MODEL.json",
    "RALLY_SEGMENTATION_SCHEMA.json",
    "RALLY_SEGMENTATION_DECISION_LOCK.json",
    "RALLY_SEGMENTATION_TEST_SUMMARY.json",
    "RALLY_SEGMENTATION_EVALUATION_REFUSAL.json",
    "RALLY_EVALUATION_LOCK.json",
    # ELEVENTH SELF-REFERENCE, and the first from a DIFFERENT layer. The match analytics
    # deliverables publish the list of match-fact keys that layer forbids itself from
    # emitting - `point_winner` among them. Those are prohibitions, not annotations, and a
    # scan that counted them would report a rally corpus made entirely of refusals to
    # produce one.
    "MATCH_ANALYTICS_SCHEMA.json",
    "MATCH_ANALYTICS_MODEL.json",
    "MATCH_ANALYTICS_EVIDENCE_AUDIT.json",
    "MATCH_ANALYTICS_REPORT.md",
    "MATCH_ANALYTICS_FAILURE_ANALYSIS.md",
    "MATCH_ANALYTICS_PROMOTION_DECISION.json",
    # PIPELINE OUTPUT, not annotation. `analytics_evidence.json` carries the rally
    # CANDIDATE ids a run produced; treating a system's own predictions as ground truth is
    # the most circular failure available, so it is excluded explicitly rather than by
    # skipping `outputs/` wholesale.
    "analytics_evidence.json",
    "EXPERIMENTAL_FULL_STACK_SCHEMA.json",
    "EXPERIMENTAL_FULL_STACK_DEPENDENCY_GRAPH.json",
    "EXPERIMENTAL_FULL_STACK_PROVENANCE.json",
    "EXPERIMENTAL_FULL_STACK_DECISION.json",
    "EXPERIMENTAL_FULL_STACK_ENABLEMENT_REPORT.md",
    "EXPERIMENTAL_FULL_STACK_ARM_COMPARISON.json",
    "ANALYTICS_EVIDENCE_SCHEMA.json",
)

AUTH_HUMAN_INDEPENDENT = "INDEPENDENT_HUMAN"
AUTH_BROADCAST_METADATA = "BROADCAST_METADATA"
AUTH_MODEL_ASSISTED = "MODEL_ASSISTED"
AUTH_HEURISTIC = "GENERATED_HEURISTIC"
AUTH_NONE = "NONE"


class RallyCorpusError(ValueError):
    """A corpus or lock precondition is violated. Always raised, never warned."""


class FrozenAccessViolation(RallyCorpusError):
    """Something tried to open the frozen evaluation when it must not be opened."""


def canonical_digest(obj) -> str:
    return hashlib.sha256(
        json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str)
        .encode("utf-8")).hexdigest()


def digest_file(path: str) -> Optional[str]:
    if not os.path.exists(path):
        return None
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def _finite(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


# ============================================================ 1. label audit
def scan_for_rally_labels(root: str,
                          extensions: Sequence[str] = (".json", ".jsonl", ".csv", ".txt",
                                                       ".yaml", ".yml", ".srt",
                                                       ".vtt")) -> dict:
    """
    Find every file carrying a rally/point/scoreboard annotation KEY.

    Searches for KEYS, not prose. "rally" appears in dozens of comments in this repository
    describing why events inside one rally are correlated; none of those is a label. A
    substring scan would return every one of them and bury a real corpus if one existed.

    `.jsonl` WAS MISSING FROM THIS LIST, AND THAT WAS THE BUG.
        The entire unified annotation corpus is JSON Lines. With the old list this function
        returned 12 candidates; with `.jsonl` it returns over a thousand, among them
        `badminton_dataset/unified/annotations/rallies/rally_annotations.jsonl` - 6,209
        rally intervals, 1,265 of them with source-provided frame boundaries. Every
        downstream refusal that said "no rally ground truth exists anywhere in this
        repository" inherited that miss. The gate was working; its input was wrong.

    CSV COLUMN HEADERS ARE NOW MATCHED TOO.
        The quoted-key regex cannot see `Score,UpCourt,DownCourt,Start,End,Comment`, which
        is how S2 publishes real rally boundaries in `RallySeg.csv`. A tabular corpus is
        still a corpus, so a header row is checked separately - and only on the FIRST line,
        so a data row that happens to contain the word `rally` is not counted as a schema.

    WHAT DID NOT CHANGE
        Nothing about whether a found label may be USED. `label_usability`,
        `build_split_or_refuse`, `FrozenAccessLedger` and `promotion_decision` are
        untouched, so the AUTHORITY blocker and the undeclared matching tolerance still
        refuse promotion exactly as before. This function's job is detection, and it was
        under-detecting.
    """
    hits: List[dict] = []
    excluded: List[str] = []
    skip = {".git", ".venv", ".venv313", ".venv-gui", ".venv-bench", "node_modules",
            "__pycache__", "runs"}
    import re
    pattern = re.compile(
        r'"(' + "|".join(re.escape(k) for k in RALLY_LABEL_KEYS) + r')"', re.I)
    # Tabular equivalents of the same vocabulary. Matched against a CSV HEADER ROW only.
    csv_columns = {"rally", "rally_id", "rally_index", "rally_number", "start", "end",
                   "start_frame", "end_frame", "score", "getpoint_player", "win_reason",
                   "lose_reason"}
    # THIS AUDIT'S OWN OUTPUT DIRECTORY. The scan artefact records the keys it searched
    # for, so a second run finds its own search list and reports it as a corpus. Observed,
    # not hypothesised - and the tenth time this shape of self-reference has appeared in
    # this project. `outputs/` as a whole is NOT skipped: a real rally annotation could
    # legitimately be written there, and excluding it wholesale would hide one.
    # A PIPELINE RUN'S OWN OUTPUT. Widening the extension list to `.jsonl` made the
    # analysis upload artefacts visible, and those carry the rally CANDIDATE ids a run
    # produced. Treating a system's own predictions as ground truth is the most circular
    # failure available, so these are excluded by directory - the twelfth occurrence of
    # this shape in the project, and the first caused by fixing a different bug.
    #
    # Every directory below holds what a RUN produced - rally candidate ids, per-rally
    # analysis files, diagnostic tables. Counting them would report the system's own output
    # as ground truth, which is the most circular failure available and the reason
    # `outputs/rally_segmentation` was already excluded before `.jsonl` was added.
    # `outputs/` as a whole is still NOT skipped: a real annotation could legitimately be
    # written there, and excluding it wholesale would hide one.
    prediction_dirs = tuple(
        os.path.join("outputs", d) + os.sep for d in (
            "rally_segmentation", "match_analytics", "experimental_full_stack",
            "analysis", "stroke_inference", "bfmd_analysis", "production_full_stack",
            "racket_shuttle_validation", "shuttle_improvement", "integration",
            "stroke_windows", "stroke_models", "stroke_eval", "rally"))
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in skip]
        for fn in sorted(filenames):
            if os.path.splitext(fn)[1].lower() not in extensions:
                continue
            full = os.path.join(dirpath, fn)
            rel = os.path.relpath(full, root)
            norm = rel.replace("/", os.sep)
            if any(norm.startswith(p) for p in prediction_dirs) \
                    or any(norm.endswith(p) for p in SELF_REFERENCE_PATHS):
                excluded.append(rel)
                continue
            try:
                with open(full, "r", encoding="utf-8", errors="ignore") as f:
                    text = f.read(2_000_000)
            except OSError:
                continue
            found = sorted({m.group(1).lower() for m in pattern.finditer(text)})
            # A tabular corpus declares its schema in the header row, not in quoted keys.
            # Only the first line is considered, so a data row containing the word `rally`
            # cannot be mistaken for a column declaration.
            csv_found: List[str] = []
            if os.path.splitext(fn)[1].lower() == ".csv" and text:
                header = text.split("\n", 1)[0].lstrip("\ufeff")
                cols = {c.strip().strip('"').lower() for c in header.split(",")}
                csv_found = sorted(cols & csv_columns)
            if found or csv_found:
                hits.append({"path": rel, "keys": found,
                             "csv_columns": csv_found,
                             "match_kind": ("json_key" if found and not csv_found
                                            else "csv_column" if csv_found and not found
                                            else "json_key+csv_column"),
                             "bytes": os.path.getsize(full)})
    return {"audit_version": AUDIT_VERSION, "root": os.path.abspath(root),
            "searched_keys": list(RALLY_LABEL_KEYS),
            "searched_csv_columns": sorted(csv_columns),
            "searched_extensions": list(extensions),
            "candidates": sorted(hits, key=lambda h: h["path"]),
            "candidate_count": len(hits),
            "excluded_self_reference": sorted(excluded),
            "search_note":
                "KEYS are searched, not prose. The word 'rally' appears throughout this "
                "repository in comments explaining why frames within one rally are "
                "correlated; none of those is an annotation, and a substring scan would "
                "bury a real corpus under them. CSV header COLUMNS are matched separately, "
                "because a tabular corpus declares its schema in a header row rather than "
                "in quoted keys.",
            "jsonl_note":
                ".jsonl is in the extension list. It was absent, which is why every "
                "earlier scan reported 12 candidates and missed the 6,209-interval "
                "rally corpus stored as JSON Lines."}


# ============================================ 1b. whose rally annotation is it?
#
# ADDED IN PHASE 16, AND DELIBERATELY NOT AN EXCLUSION.
#
# Acquiring BFMD put real rally annotations into this repository for the first time, and
# `scan_for_rally_labels` correctly found them. The temptation was to add them to
# SELF_REFERENCE_PATHS so the count returned to zero. That would have been a lie of
# omission: those files DO carry rally_start and rally_end, and a future reader deserves
# to see them counted.
#
# So detection is untouched and classification is added beside it. Every candidate the
# scanner finds is still reported; this function only says WHOSE footage it annotates.
# The distinction is not invented here - the project's training-set contract already
# separates PUBLIC_ANNOTATION from PROJECT_EVENT, on the grounds that an external
# annotation "has no project video and therefore no project feature vector".
#
# The classification rule is EVIDENCE, not a path allowlist: a corpus counts as external
# only when it is declared with a reason AND nothing in it annotates footage this project
# has analysed. `external_roots` is injectable so the rule can be exercised both ways.
PROJECT_RALLY_GROUND_TRUTH = "PROJECT_RALLY_GROUND_TRUTH"
EXTERNAL_CORPUS_RALLY_ANNOTATION = "EXTERNAL_CORPUS_RALLY_ANNOTATION"
UNCLASSIFIED_RALLY_ANNOTATION = "UNCLASSIFIED_RALLY_ANNOTATION"

DECLARED_EXTERNAL_CORPORA = (
    {
        "corpus": "BFMD",
        "root": os.path.join("dataset", "BFMD_data"),
        "annotates": "19 BWF broadcast matches published by the corpus authors",
        "overlaps_project_footage": False,
        "overlap_evidence": ("Phase 15 compared all 19 BFMD matches against every local "
                             "video by duration: 0 exact and 0 possible matches, and the "
                             "longest local video is shorter than the shortest BFMD "
                             "match."),
        "approved_as_project_ground_truth": False,
    },
    # ---- DECLARED WHEN `.jsonl` WAS ADDED TO THE SCAN.
    #
    # Widening the extension list made three corpora visible that were always on disk. They
    # are declared here rather than hidden in SELF_REFERENCE_PATHS, so the scan still counts
    # every one of them and this list says whose footage each annotates. None annotates the
    # project's own clips, which is the fact the promotion gate rests on.
    {
        "corpus": "ShuttleSet22",
        "root": os.path.join("badminton_dataset", "raw", "shuttleset"),
        "annotates": "58 BWF matches published as stroke tables by the corpus authors",
        "overlaps_project_footage": False,
        "overlap_evidence": ("the corpus ships NO video at all - it is 52,356 stroke rows "
                             "over 58 matches - so it cannot annotate any footage this "
                             "project has analysed."),
        "approved_as_project_ground_truth": False,
    },
    {
        "corpus": "ShuttleSet22_fetched",
        "root": os.path.join("data", "shuttleset22"),
        "annotates": "the same 58 published matches, fetched by scripts/fetch_shuttleset.py",
        "overlaps_project_footage": False,
        "overlap_evidence": "same corpus as ShuttleSet22; no video ships with it.",
        "approved_as_project_ground_truth": False,
    },
    {
        "corpus": "S2_doubles",
        "root": os.path.join("badminton_dataset", "raw", "s2_doubles"),
        "annotates": "3 doubles matches published by the corpus authors",
        "overlaps_project_footage": False,
        "overlap_evidence": ("the corpus ships NO video - 1,907 stroke rows and per-rally "
                             "TrackNet tables over 3 matches - so it cannot annotate any "
                             "footage this project has analysed."),
        "approved_as_project_ground_truth": False,
    },
    # ---- PROJECT-GENERATED DERIVATIONS OVER AN EXTERNAL CORPUS.
    #
    # These were written by this project, so the temptation is to call them project ground
    # truth. They are not: each row names an EXTERNAL corpus row, and the claim was verified
    # row by row rather than assumed. They carry a `rally_id` because they copied one, and a
    # copied id is not an annotation of this project's footage.
    #
    # Declared as files rather than directories because they sit at the repository root. The
    # prefix match in `classify_rally_candidates` handles a filename as readily as a
    # directory, and listing them individually keeps each one's evidence attached to it.
    {
        "corpus": "ShuttleSet_review_queues",
        "root": "DEFENCE_CANDIDATES.jsonl",
        "annotates": "ShuttleSet / ShuttleSet22 stroke rows awaiting domain review",
        "overlaps_project_footage": False,
        "overlap_evidence": ("verified row by row: all 1,678 data rows carry "
                             "source_dataset in {ShuttleSet, ShuttleSet22} and none names "
                             "a project video."),
        "approved_as_project_ground_truth": False,
    },
    {
        "corpus": "ShuttleSet_review_queues",
        "root": "EXTERNAL_DATA_MANIFEST.jsonl",
        "annotates": "ShuttleSet / ShuttleSet22 stroke rows awaiting domain review",
        "overlaps_project_footage": False,
        "overlap_evidence": ("verified row by row: all 23,610 data rows carry "
                             "source_dataset in {ShuttleSet, ShuttleSet22}."),
        "approved_as_project_ground_truth": False,
    },
    {
        "corpus": "ShuttleSet_review_queues",
        "root": "NEEDS_REVIEW.jsonl",
        "annotates": "ShuttleSet / ShuttleSet22 stroke rows awaiting domain review",
        "overlaps_project_footage": False,
        "overlap_evidence": ("verified row by row: all 15,851 data rows carry "
                             "source_dataset in {ShuttleSet, ShuttleSet22}."),
        "approved_as_project_ground_truth": False,
    },
    {
        "corpus": "ShuttleSet_review_queues",
        "root": "RELATED_DEFENCE_REVIEW.jsonl",
        "annotates": "ShuttleSet / ShuttleSet22 stroke rows awaiting domain review",
        "overlaps_project_footage": False,
        "overlap_evidence": ("verified row by row: all 15,851 data rows carry "
                             "source_dataset in {ShuttleSet, ShuttleSet22}."),
        "approved_as_project_ground_truth": False,
    },
    {
        "corpus": "ShuttleSet_review_queues",
        "root": "SERVE_CANDIDATES.jsonl",
        "annotates": "ShuttleSet / ShuttleSet22 stroke rows awaiting domain review",
        "overlaps_project_footage": False,
        "overlap_evidence": ("verified row by row: all 6,081 data rows carry "
                             "source_dataset in {ShuttleSet, ShuttleSet22}."),
        "approved_as_project_ground_truth": False,
    },
    {
        "corpus": "ShuttleSet_review_queues",
        "root": "SERVE_DEFENCE_REVIEW_QUEUE.jsonl",
        "annotates": "ShuttleSet / ShuttleSet22 stroke rows awaiting domain review",
        "overlaps_project_footage": False,
        "overlap_evidence": ("verified row by row: all 23,610 data rows carry "
                             "source_dataset in {ShuttleSet, ShuttleSet22}."),
        "approved_as_project_ground_truth": False,
    },
    {
        "corpus": "BFMD_pipeline_diagnostics",
        "root": "CONTACT_DETECTOR_DIAGNOSTIC_SET.csv",
        "annotates": ("contact-detector diagnostics over BFMD footage. Its rally_id column "
                      "is a DERIVED id embedding the frame range, and its label columns are "
                      "named bfmd_source_label_UNAPPROVED."),
        "overlaps_project_footage": False,
        "overlap_evidence": ("verified row by row: all 79 rows name one of the 12 BFMD "
                             "videos and none names a project clip."),
        "approved_as_project_ground_truth": False,
    },
    {
        "corpus": "BFMD_pipeline_diagnostics",
        "root": "COURT_VALIDITY_INVARIANT_FAILURES.csv",
        "annotates": "court-validity failures recorded while processing BFMD footage",
        "overlaps_project_footage": False,
        "overlap_evidence": ("verified row by row: all 12 rows name one of the 12 BFMD "
                             "videos."),
        "approved_as_project_ground_truth": False,
    },
    {
        "corpus": "unified_conversion_of_the_three_external_corpora",
        "root": os.path.join("badminton_dataset", "unified", "annotations"),
        "annotates": ("a re-serialisation of BFMD + ShuttleSet22 + S2. Every row carries a "
                      "`dataset` field naming which of the three it came from, and a "
                      "`source` field naming the file inside that corpus."),
        "overlaps_project_footage": False,
        "overlap_evidence": ("measured: the `dataset` field takes exactly three values - "
                             "BFMD, ShuttleSet22, S2 - and no row names a project clip. "
                             "Converting an external annotation does not make it an "
                             "annotation of this project's footage."),
        "approved_as_project_ground_truth": False,
    },
)


def classify_rally_candidates(scan: dict,
                              external: Sequence[dict] = DECLARED_EXTERNAL_CORPORA
                              ) -> dict:
    """
    Partition the scanner's candidates by whose footage they annotate.

    NOTHING IS REMOVED FROM THE SCAN. `scan["candidate_count"]` is unchanged and every
    candidate appears in exactly one bucket here. A file under a declared external corpus
    root whose corpus does not overlap project footage is an EXTERNAL_CORPUS_RALLY_
    ANNOTATION; anything else is PROJECT_RALLY_GROUND_TRUTH and would be a genuine
    change to what this repository claims.
    """
    roots = {c["root"].replace("\\", "/"): c for c in external
             if not c.get("overlaps_project_footage")
             and not c.get("approved_as_project_ground_truth")}
    buckets = {PROJECT_RALLY_GROUND_TRUTH: [], EXTERNAL_CORPUS_RALLY_ANNOTATION: []}
    attribution: Dict[str, str] = {}
    for hit in scan.get("candidates") or []:
        rel = str(hit.get("path", "")).replace("\\", "/")
        owner = next((c for root, c in roots.items() if rel.startswith(root)), None)
        if owner is None:
            buckets[PROJECT_RALLY_GROUND_TRUTH].append(hit)
        else:
            buckets[EXTERNAL_CORPUS_RALLY_ANNOTATION].append(hit)
            attribution[rel] = owner["corpus"]

    project = buckets[PROJECT_RALLY_GROUND_TRUTH]
    return {
        "audit_version": AUDIT_VERSION,
        "candidates_classified": sum(len(v) for v in buckets.values()),
        "candidates_in_scan": scan.get("candidate_count"),
        "every_candidate_is_classified":
            sum(len(v) for v in buckets.values()) == scan.get("candidate_count"),
        "project_rally_ground_truth": project,
        "project_rally_ground_truth_count": len(project),
        "external_corpus_rally_annotation":
            buckets[EXTERNAL_CORPUS_RALLY_ANNOTATION],
        "external_corpus_rally_annotation_count":
            len(buckets[EXTERNAL_CORPUS_RALLY_ANNOTATION]),
        "attributed_to": attribution,
        "declared_external_corpora": list(external),
        "nothing_was_excluded_from_detection": (
            "This function reads the scan; it cannot change it. No path was added to "
            "SELF_REFERENCE_PATHS and no file was hidden."),
        "why_external_is_not_ground_truth": (
            "An external corpus annotates its own footage. This project's rally layer is "
            "evaluated against ITS footage, so an annotation of someone else's match "
            "cannot place one of its boundaries right or wrong. The project's "
            "training-set contract already draws this line between PUBLIC_ANNOTATION and "
            "PROJECT_EVENT."),
        "external_is_still_not_usable_anyway": (
            "Even for its own footage, `label_usability` refuses it: the AUTHORITY "
            "blocker requires two independent human reviewers before agreement can be "
            "measured, and a corpus annotated once by its own authors supplies one."),
    }


def label_usability(found_keys: Dict[str, int], authority: str,
                    independent_reviewers: int, annotation_unit: str,
                    required_unit: str = "rally_interval") -> dict:
    """Separate "labels exist" from "labels may be used", and name each blocker."""
    blockers: List[dict] = []
    total = sum(found_keys.values())
    if total == 0:
        blockers.append({
            "blocker": "NO_LABELS",
            "detail": "no rally, point or scoreboard annotation exists in this repository",
            "resolvable_by": "an annotation pass, or broadcast metadata with rally "
                             "timestamps"})
    if authority != AUTH_HUMAN_INDEPENDENT or independent_reviewers < 2:
        blockers.append({
            "blocker": "AUTHORITY",
            "detail": f"annotation authority is {authority} with {independent_reviewers} "
                      f"independent human reviewer(s); at least 2 are required before "
                      f"agreement can be measured",
            "resolvable_by": "two independent reviewers marking rally intervals blind"})
    if annotation_unit != required_unit:
        blockers.append({
            "blocker": "GRANULARITY",
            "detail": f"annotations are at {annotation_unit} granularity but rally "
                      f"evaluation needs {required_unit} intervals with start and end",
            "resolvable_by": "interval-level annotation"})
    return {"labels_found": total, "blockers": blockers, "blocker_count": len(blockers),
            "usable": not blockers,
            "usable_note": "labels_found counts what exists. usable says whether any of it "
                           "may be acted on. They are different numbers on purpose."}


# ============================================================ 2. boundary matching
def match_boundaries(truth: Sequence[float], predicted: Sequence[float],
                     tolerance: Optional[float]) -> dict:
    """
    Greedy nearest matching of boundary times within a DECLARED tolerance.

    `tolerance` has no default. Whether a predicted start 0.4 s from the true start counts
    as correct is the single most outcome-determining parameter in rally evaluation, and
    supplying a default here would be choosing the number that decides the verdict.
    """
    if tolerance is None:
        raise RallyCorpusError(
            "match_boundaries requires an explicit tolerance. No default exists because "
            "the tolerance decides the result, and it must be locked before the frozen "
            "evaluation rather than discovered during it.")
    if not _finite(tolerance) or tolerance < 0:
        raise RallyCorpusError(f"tolerance {tolerance!r} must be a finite, non-negative "
                               f"number of seconds")
    t = sorted(float(x) for x in truth)
    p = sorted(float(x) for x in predicted)
    used = set()
    pairs: List[Tuple[float, float, float]] = []
    for tv in t:
        best, best_i = None, None
        for i, pv in enumerate(p):
            if i in used:
                continue
            d = abs(pv - tv)
            if d <= tolerance and (best is None or d < best):
                best, best_i = d, i
        if best_i is not None:
            used.add(best_i)
            pairs.append((tv, p[best_i], best))
    tp = len(pairs)
    fp = len(p) - tp
    fn = len(t) - tp
    prec = tp / (tp + fp) if (tp + fp) else None
    rec = tp / (tp + fn) if (tp + fn) else None
    errs = [d for _, _, d in pairs]
    return {"tolerance_seconds": float(tolerance), "true_count": len(t),
            "predicted_count": len(p), "matched": tp, "false_positive": fp,
            "false_negative": fn,
            "precision": None if prec is None else round(prec, 6),
            "recall": None if rec is None else round(rec, 6),
            "mean_absolute_error_seconds": round(sum(errs) / len(errs), 6) if errs else None,
            "max_absolute_error_seconds": round(max(errs), 6) if errs else None}


def interval_iou(a: Tuple[float, float], b: Tuple[float, float]) -> float:
    lo = max(a[0], b[0])
    hi = min(a[1], b[1])
    inter = max(0.0, hi - lo)
    union = (a[1] - a[0]) + (b[1] - b[0]) - inter
    return inter / union if union > 0 else 0.0


def boundary_metrics(truth_intervals: Sequence[Tuple[float, float]],
                     predicted_intervals: Sequence[Tuple[float, float]],
                     tolerance_seconds: Optional[float],
                     statuses: Optional[Sequence[str]] = None) -> dict:
    """
    The ten rally metrics, computed only when real intervals are supplied.

    With no ground truth every one is NOT_MEASURED. There is deliberately no fallback that
    derives a proxy from shuttle visibility: counting how coherently the segmenter behaved
    measures the segmenter, not the boundaries.
    """
    rates = _rates(statuses)
    if not truth_intervals:
        return {"metrics_version": METRICS_VERSION, "truth_intervals": 0,
                "predicted_intervals": len(predicted_intervals),
                "rally_start_precision": NOT_MEASURED,
                "rally_start_recall": NOT_MEASURED,
                "rally_end_precision": NOT_MEASURED,
                "rally_end_recall": NOT_MEASURED,
                "boundary_timing_error_seconds": NOT_MEASURED,
                "rally_interval_iou": NOT_MEASURED,
                "over_segmentation_rate": NOT_MEASURED,
                "under_segmentation_rate": NOT_MEASURED,
                "ambiguous_boundary_rate": rates.get("ambiguous_boundary_rate",
                                                     NOT_MEASURED),
                "clip_level_generalization": NOT_MEASURED,
                "why": "no rally ground truth interval was supplied, so no boundary can be "
                       "compared to anything. A proxy derived from shuttle visibility "
                       "would measure the segmenter against itself."}
    starts = match_boundaries([a for a, _ in truth_intervals],
                              [a for a, _ in predicted_intervals], tolerance_seconds)
    ends = match_boundaries([b for _, b in truth_intervals],
                            [b for _, b in predicted_intervals], tolerance_seconds)
    ious: List[float] = []
    over = under = 0
    for ti in truth_intervals:
        overlapping = [pi for pi in predicted_intervals if interval_iou(ti, pi) > 0]
        if len(overlapping) > 1:
            over += 1
        if not overlapping:
            under += 1
        if overlapping:
            ious.append(max(interval_iou(ti, pi) for pi in overlapping))
    n = len(truth_intervals)
    out = {"metrics_version": METRICS_VERSION, "truth_intervals": n,
           "predicted_intervals": len(predicted_intervals),
           "tolerance_seconds": tolerance_seconds,
           "rally_start_precision": starts["precision"],
           "rally_start_recall": starts["recall"],
           "rally_end_precision": ends["precision"],
           "rally_end_recall": ends["recall"],
           "boundary_timing_error_seconds": {
               "start_mean_abs": starts["mean_absolute_error_seconds"],
               "start_max_abs": starts["max_absolute_error_seconds"],
               "end_mean_abs": ends["mean_absolute_error_seconds"],
               "end_max_abs": ends["max_absolute_error_seconds"]},
           "rally_interval_iou": round(sum(ious) / len(ious), 6) if ious else None,
           "over_segmentation_rate": round(over / n, 6),
           "under_segmentation_rate": round(under / n, 6),
           "clip_level_generalization": NOT_MEASURED}
    out.update(rates)
    return out


def _rates(statuses: Optional[Sequence[str]]) -> dict:
    if not statuses:
        return {"ambiguous_boundary_rate": NOT_MEASURED}
    n = len(statuses)
    c = collections.Counter(statuses)
    return {"ambiguous_boundary_rate": round(c.get("RALLY_AMBIGUOUS", 0) / n, 6),
            "status_counts": dict(sorted(c.items()))}


def clip_bootstrap(units: Sequence[Tuple[str, int, int]], iterations: int = 2000,
                   seed: int = 20260828, alpha: float = 0.05) -> dict:
    """
    Resample CLIPS or SESSIONS, never boundaries and never frames.

    Rally boundaries within one clip share a camera, a venue and a pair of players.
    Bootstrapping them as independent draws narrows the interval by roughly the square root
    of the rallies per clip, which is fabricated precision.
    """
    units = [(str(u), int(s), int(n)) for u, s, n in units if int(n) > 0]
    if not units:
        return {"point_estimate": None, "ci_low": None, "ci_high": None, "units": 0,
                "unit_kind": "clip_or_session", "why": "no units with any trials"}
    point = sum(s for _, s, _ in units) / sum(n for _, _, n in units)
    rng = random.Random(seed)
    k = len(units)
    draws: List[float] = []
    for _ in range(int(iterations)):
        s = n = 0
        for _ in range(k):
            _, us, un = units[rng.randrange(k)]
            s += us
            n += un
        if n:
            draws.append(s / n)
    draws.sort()
    lo = draws[int((alpha / 2) * len(draws))]
    hi = draws[min(len(draws) - 1, int((1 - alpha / 2) * len(draws)))]
    return {"point_estimate": round(point, 6), "ci_low": round(lo, 6),
            "ci_high": round(hi, 6), "ci_width": round(hi - lo, 6),
            "units": k, "unit_kind": "clip_or_session", "seed": int(seed),
            "iterations": int(iterations),
            "precision_warning": ("fewer than 10 independent units; the interval is wide "
                                  "and any narrow reading of it is unsupported"
                                  if k < 10 else None)}


# ============================================================ 3. provenance
def resolve_parameter_provenance(parameters: Dict[str, dict],
                                 inheritance: Dict[str, str]) -> dict:
    """
    Resolve every parameter's contaminating clip set TRANSITIVELY.

    A parameter inherited from another layer carries every clip used to select that
    ancestor. Stopping at the first configuration node is exactly how a "clean" frozen set
    turns out to have decided a threshold two layers up - a failure this repository has
    already recorded once, in the attribution lineage.
    """
    resolved: Dict[str, dict] = {}
    for name in sorted(parameters):
        seen: List[str] = []
        clips: set = set()
        cur: Optional[str] = name
        depth = 0
        while cur is not None:
            if cur in seen:
                raise RallyCorpusError(
                    f"parameter provenance for {name!r} is cyclic at {cur!r}")
            seen.append(cur)
            node = parameters.get(cur, {})
            clips |= set(node.get("selection_clips") or [])
            cur = inheritance.get(cur)
            depth += 1
            if depth > 64:
                raise RallyCorpusError(f"provenance chain for {name!r} exceeded 64 hops")
        resolved[name] = {
            "chain": seen,
            "chain_depth": len(seen),
            "contaminating_clips": sorted(clips),
            "contaminating_clip_count": len(clips),
            "evidence_class": parameters.get(name, {}).get("evidence_class", "UNKNOWN"),
        }
    all_clips = sorted({c for r in resolved.values() for c in r["contaminating_clips"]})
    return {"audit_version": AUDIT_VERSION, "parameters": resolved,
            "all_contaminating_clips": all_clips,
            "all_contaminating_clip_count": len(all_clips),
            "transitive_note":
                "a parameter inherited from another layer remains contaminated by every "
                "clip used to select that ancestor. Resolution does not stop at the first "
                "configuration node."}


# ============================================================ 4. splits
def split_feasibility(clip_to_session: Dict[str, str],
                      contaminated_clips: Sequence[str] = (),
                      required_splits: Sequence[str] = ("development", "validation",
                                                        "frozen"),
                      minimum_rallies_per_split: Optional[int] = None,
                      rallies_per_clip: Optional[Dict[str, int]] = None) -> dict:
    """Can a session-disjoint, selection-history-independent split exist?"""
    sessions = collections.defaultdict(list)
    for clip, sess in sorted(clip_to_session.items()):
        sessions[sess].append(clip)
    sizes = {s: len(c) for s, c in sessions.items()}
    total = sum(sizes.values()) or 1
    largest = max(sizes.values()) if sizes else 0
    contaminated = set(contaminated_clips)
    clean = sorted(set(clip_to_session) - contaminated)
    clean_sessions = {clip_to_session[c] for c in clean}

    blockers: List[dict] = []
    if len(sizes) < len(required_splits):
        blockers.append({"blocker": "TOO_FEW_SESSIONS",
                         "detail": f"{len(sizes)} session(s) cannot fill "
                                   f"{len(required_splits)} disjoint splits"})
    if largest / total > 0.5:
        blockers.append({
            "blocker": "SESSION_CONCENTRATION",
            "detail": f"the largest session holds {largest} of {total} clips "
                      f"({largest / total:.1%}) and can sit in exactly one split"})
    if not clean:
        blockers.append({
            "blocker": "ALL_CLIPS_CONTAMINATED",
            "detail": f"all {len(clip_to_session)} clip(s) appear in the transitive "
                      f"selection provenance of at least one parameter"})
    elif len(clean_sessions) < len(required_splits):
        blockers.append({
            "blocker": "TOO_FEW_CLEAN_SESSIONS",
            "detail": f"only {len(clean_sessions)} session(s) are free of selection "
                      f"history; {len(required_splits)} disjoint splits are required"})
    if minimum_rallies_per_split is not None and rallies_per_clip:
        avail = sum(rallies_per_clip.get(c, 0) for c in clean)
        need = int(minimum_rallies_per_split) * len(required_splits)
        if avail < need:
            blockers.append({
                "blocker": "INSUFFICIENT_RALLIES",
                "detail": f"{avail} annotated rallies on clean clips, {need} required"})
    return {"audit_version": AUDIT_VERSION, "unit": "session",
            "clips": total, "sessions": len(sizes),
            "session_sizes": dict(sorted(sizes.items(), key=lambda kv: (-kv[1], kv[0]))),
            "largest_session_share": round(largest / total, 4),
            "contaminated_clips": sorted(contaminated),
            "clean_clips": clean, "clean_sessions": sorted(clean_sessions),
            "required_splits": list(required_splits),
            "blockers": blockers, "blocker_count": len(blockers),
            "feasible": not blockers}


def build_split_or_refuse(feasibility: dict, usability: dict) -> dict:
    """
    Write a split manifest, or the refusal that says why not. THERE IS NO THIRD OUTCOME.

    A partial or best-effort split would be treated downstream as a split, and a frozen
    evaluation over one would consume the single access this lineage gets.
    """
    blockers = list(feasibility.get("blockers") or [])
    blockers += [{"blocker": b["blocker"], "detail": b["detail"]}
                 for b in (usability.get("blockers") or [])]
    if blockers:
        return {
            "split_manifest_written": False,
            "status": "REFUSED_INSUFFICIENT_GROUND_TRUTH",
            "refusal_version": AUDIT_VERSION,
            "blockers": blockers, "blocker_count": len(blockers),
            "what_would_be_wrong_with_writing_one":
                "a manifest is a promise that the frozen set is independent, adequate and "
                "labelled. Writing one over this evidence would make the promise false, "
                "and the first frozen evaluation would spend the only access this lineage "
                "has on a measurement that could not support a promotion either way.",
            "repartitioning_note":
                "moving clips between splits does not create labels. The blockers above "
                "are properties of the corpus, not of its partition.",
        }
    raise RallyCorpusError(
        "build_split_or_refuse was called with no blockers, but this build has no approved "
        "split-construction policy. A split must be constructed by an owner under a "
        "declared policy, not synthesised here because nothing objected.")


# ============================================================ 5. evaluation lock
REQUIRED_LOCK_FIELDS = (
    "model_version", "source_code_digest", "config_digest", "upstream_dependency_digests",
    "dataset_digest", "split_manifest", "metric_definitions", "matching_tolerance_seconds",
    "acceptance_criteria", "selection_provenance", "frozen_access_budget",
)


def build_evaluation_lock(fields: Dict[str, Any]) -> dict:
    """
    Assemble RALLY_EVALUATION_LOCK.json. A missing or null required field leaves the lock
    INCOMPLETE, and an incomplete lock cannot open the frozen set.

    `matching_tolerance_seconds` is required for the same reason it has no default: it
    decides the verdict, so it must be fixed before the measurement rather than chosen
    after seeing one.
    """
    unknown = sorted(set(fields) - set(REQUIRED_LOCK_FIELDS))
    if unknown:
        raise RallyCorpusError(f"unknown lock field(s): {unknown}")
    missing = [k for k in REQUIRED_LOCK_FIELDS if fields.get(k) in (None, "", [], {})]
    lock = {"lock_version": LOCK_VERSION,
            "state": "INCOMPLETE" if missing else "LOCKED",
            "missing_fields": missing,
            "missing_count": len(missing)}
    lock.update({k: fields.get(k) for k in REQUIRED_LOCK_FIELDS})
    lock["lock_digest"] = canonical_digest(
        {k: lock.get(k) for k in REQUIRED_LOCK_FIELDS}) if not missing else None
    return lock


def verify_lock(lock: dict, current: Dict[str, Any]) -> dict:
    """Has anything the lock describes moved since it was written?"""
    if lock.get("state") != "LOCKED":
        return {"lock_state": "NO_LOCK_TO_VERIFY", "intact": False,
                "changed": [], "why": "the lock was never completed, so there is nothing "
                                      "to verify against"}
    changed = [k for k in REQUIRED_LOCK_FIELDS
               if k in current and current[k] != lock.get(k)]
    return {"lock_state": "INTACT" if not changed else "INPUTS_MOVED",
            "intact": not changed, "changed": sorted(changed)}


class FrozenAccessLedger:
    """
    A durable, append-only record of frozen evaluation accesses. Budget is ONE.

    A REFUSED attempt is recorded and costs nothing: a broken lock must not be able to burn
    the single evaluation this lineage gets. There is no reset, no force and no override.
    """

    def __init__(self, path: str):
        self.path = path
        self.doc = self._load()

    def _load(self) -> dict:
        if os.path.exists(self.path):
            with open(self.path, "r", encoding="utf-8") as f:
                return json.load(f)
        return {"log_version": "rally_frozen_access_log/1", "lineage_id": "rally_v1",
                "budget": 1, "opened": 0, "append_only": True, "entries": []}

    def save(self) -> str:
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump(self.doc, f, indent=2, default=str)
        return self.path

    def access_count(self) -> int:
        return int(self.doc.get("opened", 0))

    def record_refusal(self, evaluation_id: str, failed: Sequence[str]) -> dict:
        entry = {"action": "REFUSED", "evaluation_id": evaluation_id,
                 "failed_preconditions": sorted(failed),
                 "budget_spent": 0}
        self.doc["entries"].append(entry)
        self.save()
        return entry

    def open_frozen_once(self, evaluation_id: str, lock: dict,
                         integrity: dict) -> dict:
        """
        Open the frozen evaluation. Refuses unless the lock is LOCKED, the integrity audit
        passes, AND the budget is unspent. Takes no bypass parameter.
        """
        failed: List[str] = []
        if lock.get("state") != "LOCKED":
            failed.append("LOCK_NOT_COMPLETE")
        if not integrity.get("intact"):
            failed.append("INTEGRITY_CHECK_FAILED")
        if self.access_count() >= int(self.doc.get("budget", 1)):
            failed.append("FROZEN_BUDGET_ALREADY_SPENT")
        if failed:
            self.record_refusal(evaluation_id, failed)
            raise FrozenAccessViolation(
                f"frozen evaluation refused: {sorted(failed)}. The budget is unchanged at "
                f"{self.access_count()}; a failed precondition must never cost the single "
                f"evaluation this lineage gets.")
        self.doc["opened"] = self.access_count() + 1
        self.doc["entries"].append({"action": "OPENED", "evaluation_id": evaluation_id,
                                    "lock_digest": lock.get("lock_digest"),
                                    "budget_spent": 1})
        self.save()
        return {"opened": True, "access_count": self.access_count()}


# ============================================================ 6. promotion
PROMOTION_REQUIREMENTS = (
    "rally_ground_truth_exists",
    "independent_reviewer_agreement",
    "annotation_unit_is_rally_interval",
    "matching_tolerance_declared",
    "authoritative_acceptance_criteria",
    "leakage_clean_dataset",
    "transitive_selection_provenance_audit",
    "session_disjoint_development_split",
    "independent_validation_split",
    "frozen_split_independent_of_selection_history",
    "evaluation_lock_complete",
    "frozen_access_count_exactly_one",
    "negative_control_behaviour",
    "upstream_dependency_requirements",
)


def promotion_decision(state: Dict[str, bool],
                       measured: Optional[dict] = None) -> dict:
    """
    REFUSED_NOT_LOCKED, NOT_PROMOTED or PROMOTED - and the difference is not cosmetic.

    REFUSED_NOT_LOCKED  a prerequisite is missing, so no valid promotion decision was
                        ATTEMPTED. Nothing was measured; nothing failed.
    NOT_PROMOTED        everything was in place, a valid frozen evaluation ran once, and
                        the measured system missed a criterion declared beforehand.
    PROMOTED            everything was in place and every predeclared criterion was met.

    Reporting NOT_PROMOTED today would be a claim about the segmenter's performance. No
    performance was measured.
    """
    unknown = sorted(set(state) - set(PROMOTION_REQUIREMENTS))
    if unknown:
        raise RallyCorpusError(f"unknown promotion requirement(s): {unknown}")
    missing = sorted(r for r in PROMOTION_REQUIREMENTS if not state.get(r))
    satisfied = sorted(r for r in PROMOTION_REQUIREMENTS if state.get(r))
    if missing:
        return {"gate_version": GATE_VERSION, "decision": REFUSED_NOT_LOCKED,
                "satisfied": satisfied, "satisfied_count": len(satisfied),
                "missing": missing, "missing_count": len(missing),
                "total_requirements": len(PROMOTION_REQUIREMENTS),
                "measured_metrics": None,
                "why_not_NOT_PROMOTED":
                    "NOT_PROMOTED would mean a valid frozen evaluation ran and the "
                    "segmenter missed a predeclared criterion. No valid promotion decision "
                    "was attempted, so there is no measured failure to report.",
                "next_required_action": _next_action(missing)}
    if not measured:
        return {"gate_version": GATE_VERSION, "decision": REFUSED_NOT_LOCKED,
                "satisfied": satisfied, "satisfied_count": len(satisfied),
                "missing": [], "missing_count": 0,
                "total_requirements": len(PROMOTION_REQUIREMENTS),
                "measured_metrics": None,
                "why": "every requirement is in place but no frozen measurement was "
                       "supplied; readiness alone is not a decision",
                "next_required_action": "open the frozen evaluation exactly once"}
    failed = sorted(k for k, v in (measured.get("criteria") or {}).items() if not v)
    return {"gate_version": GATE_VERSION,
            "decision": NOT_PROMOTED if failed else PROMOTED,
            "satisfied": satisfied, "satisfied_count": len(satisfied),
            "missing": [], "missing_count": 0,
            "total_requirements": len(PROMOTION_REQUIREMENTS),
            "measured_metrics": measured, "failed_criteria": failed,
            "next_required_action": ("error analysis against the failed criteria"
                                     if failed else "apply the production config patch")}


def _next_action(missing: Sequence[str]) -> str:
    order = ("rally_ground_truth_exists", "annotation_unit_is_rally_interval",
             "independent_reviewer_agreement", "matching_tolerance_declared",
             "authoritative_acceptance_criteria")
    for r in order:
        if r in missing:
            return {
                "rally_ground_truth_exists":
                    "annotate rally intervals - no rally ground truth exists anywhere in "
                    "this repository",
                "annotation_unit_is_rally_interval":
                    "annotate at rally-interval granularity, with a start and an end",
                "independent_reviewer_agreement":
                    "have two independent reviewers annotate, and measure their agreement",
                "matching_tolerance_declared":
                    "have an authority declare the boundary matching tolerance",
                "authoritative_acceptance_criteria":
                    "have an authority set the acceptance criteria",
            }[r]
    return f"resolve: {missing[0]}"
