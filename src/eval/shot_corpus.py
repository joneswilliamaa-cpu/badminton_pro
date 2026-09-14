"""
SHOT CORPUS AUDIT, SPLIT FEASIBILITY, EVALUATION METRICS AND THE PROMOTION GATE.

WHAT THIS MODULE IS FOR
    Deciding whether a shot-classification claim is possible, and refusing in writing when
    it is not. Every function here is allowed to return "no". None of them is allowed to
    manufacture a split, a threshold, a label or an accuracy.

THE FOUR REFUSALS IT IMPLEMENTS
    1. A label that exists is not a label that is usable. `audit_labels` reports what was
       found; `label_usability` reports what may be acted on, and they are different
       numbers on purpose.
    2. A split that is possible is not a split that is adequate. `split_feasibility`
       computes both and reports them separately.
    3. A metric that is computable is not a metric that is honest. Every interval here
       resamples CLIPS or SESSIONS, never events and never frames, because events inside
       one clip are not independent observations.
    4. A gate that passes on 17 of 18 requirements has not passed. `promotion_gate`
       returns REFUSED with the specific missing requirement, never a score.

WHY THE SEARCH IS NOT A NAIVE SUBSTRING SCAN
    This repository now CONTAINS the shot vocabulary - in the taxonomy that declares which
    labels are inactive, in the layer that refuses to emit them, and in the schema that
    rejects them. A grep for "SMASH" finds the machinery built to refuse SMASH. The scan
    below excludes the declaring files by path and records that it did, so a self-reference
    cannot be reported as a corpus.
"""
from __future__ import annotations

import collections
import hashlib
import json
import math
import os
import random
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

AUDIT_VERSION = "shot_corpus_audit/1"
METRICS_VERSION = "shot_metrics/1"
GATE_VERSION = "shot_promotion_gate/1"

NOT_MEASURED = "NOT_MEASURED"
NOT_APPROVED = "NOT_APPROVED"
REFUSED = "REFUSED"
PROMOTED = "PROMOTED"
NOT_PROMOTED = "NOT_PROMOTED"

# The vocabulary a shot corpus would use. Searched for, never emitted.
#
# `hit` is deliberately ABSENT as a bare term. It appears inside ordinary English words
# ("white", "hits", "architecture") and inside unrelated identifiers, so searching for it
# would return noise indistinguishable from evidence. The specific compound forms that
# would actually name a label are listed instead.
SHOT_VOCABULARY = ("smash", "clear", "drop", "drive", "lift", "net_shot", "netshot",
                   "net shot", "serve", "defence", "defense", "forehand", "backhand",
                   "stroke", "shot_type", "shot type", "shot_label", "shot label",
                   "hit_label", "hit label", "rally", "rally_annotation")

# Files that declare the vocabulary in order to refuse it. Excluded from the corpus scan;
# a hit inside one of these is the guard, not a dataset.
#
# THE DELIVERABLES OF THIS VERY AUDIT ARE ON THIS LIST. `SHOT_LABEL_TAXONOMY.json` names
# every shot type so it can mark them INACTIVE; the error taxonomy names them to classify
# failures; the model and schema artefacts name them to record what is refused. Without
# this exclusion the audit reports its own output as a newly discovered shot corpus, and
# the candidate count grows every time it runs. That was observed, not hypothesised: the
# count moved from 91 to 92 the moment the error taxonomy was written.
SELF_REFERENCE_PATHS = (
    "SHOT_LABEL_TAXONOMY.json",
    "SHOT_CLASSIFICATION_ERROR_TAXONOMY.json",
    "SHOT_CLASSIFICATION_MODEL.json",
    "SHOT_CLASSIFICATION_SCHEMA.json",
    "SHOT_CLASSIFICATION_DECISION_LOCK.json",
    "SHOT_CLASSIFICATION_TEST_SUMMARY.json",
    "SHOT_EVALUATION_SPLIT_REFUSAL.json",
    "SHOT_FEATURE_MODEL.json",
    "SHOT_FEATURE_SCHEMA.json",
    "SHOT_FEATURE_BENCHMARK.json",
    "SHOT_FEATURE_TEST_SUMMARY.json",
    os.path.join("src", "components", "shot_classification.py"),
    os.path.join("src", "components", "shot_features.py"),
    os.path.join("src", "eval", "shot_corpus.py"),
    os.path.join("src", "schemas", "perception_schema.py"),
    os.path.join("src", "config_validation.py"),
    os.path.join("src", "tests", "test_shot_classification.py"),
    os.path.join("src", "tests", "test_shot_features.py"),
)

# Annotation authority kinds. The distinction that matters is not "who wrote it" but
# "what would have to be true for it to be right".
AUTH_HUMAN_INDEPENDENT = "INDEPENDENT_HUMAN"
AUTH_PUBLISHED_DATASET = "PUBLISHED_DATASET_AUTHOR"
AUTH_MODEL_ASSISTED = "MODEL_ASSISTED"
AUTH_HEURISTIC = "GENERATED_HEURISTIC"
AUTH_UNKNOWN = "UNKNOWN"


class ShotCorpusError(ValueError):
    """A corpus precondition is violated. Always raised, never warned."""


def canonical_digest(obj) -> str:
    return hashlib.sha256(
        json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str)
        .encode("utf-8")).hexdigest()


def _finite(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


# ============================================================ 1. repository scan
def scan_repository(root: str,
                    extensions: Sequence[str] = (".json", ".csv", ".txt", ".yaml",
                                                 ".yml")) -> dict:
    """
    Find every file that carries shot vocabulary, minus the files that declare it to
    refuse it.

    Returns candidates, not datasets. A file mentioning "smash" may be a corpus, a report
    about the absence of a corpus, or a guard. Classifying which is a human judgement and
    is recorded per candidate rather than guessed.
    """
    hits: List[dict] = []
    excluded: List[str] = []
    skip_dirs = {".git", ".venv", ".venv313", "node_modules", "__pycache__", "runs",
                 "outputs"}
    pattern = re.compile("|".join(re.escape(v) for v in SHOT_VOCABULARY), re.I)
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in skip_dirs]
        for fn in sorted(filenames):
            if os.path.splitext(fn)[1].lower() not in extensions:
                continue
            full = os.path.join(dirpath, fn)
            rel = os.path.relpath(full, root)
            if any(rel.replace("/", os.sep).endswith(p) for p in SELF_REFERENCE_PATHS):
                excluded.append(rel)
                continue
            try:
                with open(full, "r", encoding="utf-8", errors="ignore") as f:
                    text = f.read(2_000_000)
            except OSError:
                continue
            found = sorted({m.group(0).lower() for m in pattern.finditer(text)})
            if found:
                hits.append({"path": rel, "terms": found, "bytes": os.path.getsize(full)})
    return {"audit_version": AUDIT_VERSION, "root": os.path.abspath(root),
            "candidates": sorted(hits, key=lambda h: h["path"]),
            "candidate_count": len(hits),
            "excluded_self_reference": sorted(excluded),
            "excluded_note":
                "these files carry the shot vocabulary because they DECLARE it in order to "
                "refuse it. Counting them as label sources would report the guard as a "
                "corpus."}


# ============================================================ 2. directory-label corpus
def audit_directory_labels(root: str, video_exts: Sequence[str] = (".mp4",)) -> dict:
    """
    Audit a corpus whose labels are its directory names.

    Counts EVERY file, then separately counts the ones a `*.mp4` glob would have matched.
    The gap is the point: a filename defect silently removes clips, and a corpus audit that
    only looks at what was ingested cannot see what was missed.
    """
    if not os.path.isdir(root):
        return {"present": False, "root": root, "classes": {}, "total_files": 0,
                "ingestible": 0, "malformed": 0}
    classes: Dict[str, dict] = {}
    for d in sorted(os.listdir(root)):
        p = os.path.join(root, d)
        if not os.path.isdir(p):
            continue
        files = sorted(os.listdir(p))
        good = [f for f in files
                if os.path.splitext(f)[1].lower() in tuple(video_exts)]
        bad = [f for f in files if f not in set(good)]
        classes[d] = {"total": len(files), "ingestible": len(good),
                      "malformed": len(bad), "malformed_examples": bad[:3]}
    return {"present": True, "root": os.path.abspath(root), "classes": classes,
            "class_count": len(classes),
            "total_files": sum(c["total"] for c in classes.values()),
            "ingestible": sum(c["ingestible"] for c in classes.values()),
            "malformed": sum(c["malformed"] for c in classes.values())}


# ============================================================ 3. side collapse
SIDE_PREFIXES = ("forehand_", "backhand_")


def collapse_side(label: str) -> dict:
    """
    Strip a side prefix and record that doing so is a RE-DEFINITION.

    The source authority labelled `Forehand_clear` and `Backhand_clear` as different
    classes. Merging them asserts they are the same class, which the authority did not say.
    That may well be the right call - the side axis is blocked in this build, so the labels
    are unusable unmerged - but it is a decision that needs an owner, and this function
    returns the decision rather than performing it silently.
    """
    low = label.lower()
    for pre in SIDE_PREFIXES:
        if low.startswith(pre):
            return {"original": label, "collapsed": low[len(pre):].upper(),
                    "side_removed": pre.rstrip("_").upper(),
                    "is_redefinition": True,
                    "requires_approval": True,
                    "why": "the source corpus treats the two sides as distinct classes; "
                           "merging them is a change to the label definition, not a "
                           "reformatting of it"}
    return {"original": label, "collapsed": low.upper(), "side_removed": None,
            "is_redefinition": False, "requires_approval": False, "why": ""}


# ============================================================ 4. label usability
def label_usability(classes: Dict[str, int], authority: str,
                    independent_reviewers: int,
                    granularity: str, classifier_granularity: str,
                    side_axis_blocked: bool = True) -> dict:
    """
    Separate "labels exist" from "labels may be used", and say which blocker applies.

    Four blockers, checked independently so a corpus that fixes one can see what remains:
      * AUTHORITY        - a single source is not inter-reviewer agreement
      * GRANULARITY      - a clip label is not an event label
      * SIDE_AXIS        - side-prefixed labels need a blocked axis
      * SAMPLE_ADEQUACY  - a class with one example cannot be evaluated
    """
    blockers: List[dict] = []
    if authority != AUTH_HUMAN_INDEPENDENT or independent_reviewers < 2:
        blockers.append({
            "blocker": "AUTHORITY",
            "detail": f"annotation authority is {authority} with "
                      f"{independent_reviewers} independent human reviewer(s); at least 2 "
                      f"are required before agreement can be measured",
            "resolvable_by": "an independent annotation pass by two reviewers who have not "
                             "seen model output"})
    if granularity != classifier_granularity:
        blockers.append({
            "blocker": "GRANULARITY",
            "detail": f"labels are at {granularity} granularity but the classifier "
                      f"operates on {classifier_granularity}. Attaching a clip label to an "
                      f"event requires trusting an unvalidated contact layer to have found "
                      f"the right event",
            "resolvable_by": "event-level annotation, or a validated contact event layer"})
    side_labels = sorted(k for k in classes
                         if k.lower().startswith(SIDE_PREFIXES))
    if side_axis_blocked and side_labels:
        blockers.append({
            "blocker": "SIDE_AXIS",
            "detail": f"{len(side_labels)} of {len(classes)} classes carry a side prefix, "
                      f"and the FOREHAND/BACKHAND axis is BLOCKED - not merely inactive",
            "resolvable_by": "an approved side-collapse re-definition, or evidence that "
                             "removes the side block"})
    return {"labels_found": sum(classes.values()), "classes_found": len(classes),
            "blockers": blockers, "blocker_count": len(blockers),
            "usable": not blockers,
            "usable_note": "labels_found counts what exists. usable says whether any of it "
                           "may be acted on. They are different numbers on purpose."}


# ============================================================ 5. sample adequacy
def class_adequacy(counts: Dict[str, int], minimum_per_class: Optional[int]) -> dict:
    """
    Per-class adequacy against a DECLARED minimum.

    `minimum_per_class` is null unless an authority set it. With null the function reports
    the counts and refuses to judge them, rather than inventing a number that would decide
    a promotion.
    """
    ordered = {k: int(v) for k, v in sorted(counts.items())}
    if minimum_per_class is None:
        return {"counts": ordered, "minimum_per_class": None,
                "adequacy": NOT_APPROVED,
                "adequate_classes": None, "inadequate_classes": None,
                "why": "no authority has declared a minimum sample size per class, so "
                       "adequacy cannot be evaluated. Choosing one here would be inventing "
                       "the criterion that decides the outcome."}
    ok = sorted(k for k, v in ordered.items() if v >= int(minimum_per_class))
    bad = sorted(k for k, v in ordered.items() if v < int(minimum_per_class))
    return {"counts": ordered, "minimum_per_class": int(minimum_per_class),
            "adequacy": "PASS" if not bad else "FAIL",
            "adequate_classes": ok, "inadequate_classes": bad}


# ============================================================ 6. split feasibility
def split_feasibility(clip_to_session: Dict[str, str], clip_to_label: Dict[str, str],
                      required_splits: Sequence[str] = ("development", "validation",
                                                        "frozen"),
                      minimum_per_class: Optional[int] = None) -> dict:
    """
    Can a SESSION-disjoint split exist that gives every class enough examples everywhere?

    The unit is the session, never the clip and never the frame. Two clips recorded in the
    same session share a venue, a lighting rig, a camera pose and usually the same players;
    splitting between them measures memorisation of a backdrop.

    Returns the concentration facts and a verdict. It never returns a split - building one
    is `build_split_or_refuse`, which can refuse.
    """
    sessions = collections.defaultdict(list)
    for clip, sess in sorted(clip_to_session.items()):
        sessions[sess].append(clip)
    sizes = {s: len(c) for s, c in sessions.items()}
    total = sum(sizes.values()) or 1
    largest = max(sizes.values()) if sizes else 0
    by_session_labels = {s: collections.Counter(clip_to_label.get(c, "?") for c in clips)
                         for s, clips in sessions.items()}
    labels = collections.Counter(clip_to_label.values())
    # A class confined to one session cannot appear in two splits, ever.
    class_sessions = collections.defaultdict(set)
    for clip, lab in clip_to_label.items():
        class_sessions[lab].add(clip_to_session.get(clip))
    single_session_classes = sorted(k for k, v in class_sessions.items() if len(v) <= 1)

    n_splits = len(required_splits)
    blockers: List[dict] = []
    if len(sizes) < n_splits:
        blockers.append({"blocker": "TOO_FEW_SESSIONS",
                         "detail": f"{len(sizes)} session(s) cannot fill {n_splits} "
                                   f"disjoint splits"})
    if largest / total > 0.5:
        blockers.append({
            "blocker": "SESSION_CONCENTRATION",
            "detail": f"the largest session holds {largest} of {total} clips "
                      f"({largest / total:.1%}). It can sit in exactly one split, so every "
                      f"other split is drawn from the remaining {total - largest}."})
    if single_session_classes:
        blockers.append({
            "blocker": "SINGLE_SESSION_CLASSES",
            "detail": f"{len(single_session_classes)} class(es) occur in only one session "
                      f"and therefore cannot appear in more than one split: "
                      f"{single_session_classes}"})
    if minimum_per_class is not None:
        thin = sorted(k for k, v in labels.items()
                      if v < int(minimum_per_class) * n_splits)
        if thin:
            blockers.append({
                "blocker": "INSUFFICIENT_PER_CLASS",
                "detail": f"{len(thin)} class(es) have fewer than "
                          f"{minimum_per_class} x {n_splits} examples: {thin}"})
    return {"audit_version": AUDIT_VERSION,
            "unit": "session", "sessions": len(sizes), "clips": total,
            "session_sizes": dict(sorted(sizes.items(), key=lambda kv: (-kv[1], kv[0]))),
            "largest_session_clips": largest,
            "largest_session_share": round(largest / total, 4),
            "labels": dict(sorted(labels.items())),
            "classes_per_session": {s: dict(sorted(c.items()))
                                    for s, c in sorted(by_session_labels.items())},
            "single_session_classes": single_session_classes,
            "required_splits": list(required_splits),
            "minimum_per_class": minimum_per_class,
            "blockers": blockers, "blocker_count": len(blockers),
            "feasible": not blockers}


def build_split_or_refuse(feasibility: dict, label_usability_report: dict,
                          reason_prefix: str = "") -> dict:
    """
    Build a frozen split manifest, or write the refusal that says why not.

    THERE IS NO THIRD OUTCOME. A partial split, a best-effort split, or a split with a
    warning attached would all be treated downstream as a split, and a frozen evaluation
    run against one would consume the single access this lineage gets.
    """
    blockers = list(feasibility.get("blockers") or [])
    blockers += [{"blocker": b["blocker"], "detail": b["detail"]}
                 for b in (label_usability_report.get("blockers") or [])]
    if blockers:
        return {
            "split_manifest_written": False,
            "status": "REFUSED_INSUFFICIENT_INDEPENDENT_EVIDENCE",
            "refusal_version": AUDIT_VERSION,
            "blockers": blockers,
            "blocker_count": len(blockers),
            "what_would_be_wrong_with_writing_one":
                "a manifest is a promise that the frozen set is independent and adequate. "
                "Writing one over this evidence would make the promise false, and the "
                "first frozen evaluation would spend the only access this lineage has on a "
                "measurement that could not support a promotion either way.",
            "reason": (reason_prefix or "") +
                      "no clip- and session-disjoint split with adequate per-class "
                      "coverage can be constructed from the available evidence",
            "repartitioning_note":
                "moving existing clips between splits does not create new evidence. The "
                "blockers above are properties of the corpus, not of its partition.",
        }
    raise ShotCorpusError(
        "build_split_or_refuse was called with no blockers, but this build has no approved "
        "split construction policy. A split must be constructed by an owner under a "
        "declared policy, not synthesised here because nothing objected.")


# ============================================================ 7. resampling
def session_bootstrap(units: Sequence[Tuple[str, int, int]], iterations: int = 2000,
                      seed: int = 12345, alpha: float = 0.05) -> dict:
    """
    Resample SESSIONS (or clips), never events and never frames.

    Each unit is (unit_id, successes, trials). Events inside one clip share a rally, a
    player and a camera; treating them as independent draws narrows the interval by roughly
    the square root of the number of events per clip, which is a fabricated precision.
    """
    units = [(str(u), int(s), int(n)) for u, s, n in units if int(n) > 0]
    if not units:
        return {"point_estimate": None, "ci_low": None, "ci_high": None,
                "iterations": 0, "units": 0, "unit_kind": "session_or_clip",
                "why": "no units with any trials"}
    tot_s = sum(s for _, s, _ in units)
    tot_n = sum(n for _, _, n in units)
    point = tot_s / tot_n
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
    lo = draws[int((alpha / 2) * len(draws))] if draws else None
    hi = draws[min(len(draws) - 1, int((1 - alpha / 2) * len(draws)))] if draws else None
    width = None if lo is None else hi - lo
    return {"point_estimate": round(point, 6),
            "ci_low": None if lo is None else round(lo, 6),
            "ci_high": None if hi is None else round(hi, 6),
            "ci_width": None if width is None else round(width, 6),
            "iterations": int(iterations), "units": k, "unit_kind": "session_or_clip",
            "seed": int(seed), "alpha": alpha,
            "precision_warning": (
                "fewer than 10 independent units; the interval is wide and any narrow "
                "reading of it is unsupported" if k < 10 else None)}


# ============================================================ 8. metrics
def classification_metrics(pairs: Sequence[Tuple[str, str]],
                           classes: Sequence[str],
                           statuses: Optional[Sequence[str]] = None) -> dict:
    """
    Top-1, macro and per-class metrics plus a confusion matrix, over (truth, prediction).

    Every rate here is NOT_MEASURED until real pairs arrive; the function computes what it
    is given and never invents a pair. Coverage, ambiguity and unavailable rates come from
    `statuses`, because a classifier that refuses 90% of events and is right about the
    remaining 10% has a top-1 of 1.0 and is useless.
    """
    classes = list(dict.fromkeys(classes))
    if not pairs:
        return {"metrics_version": METRICS_VERSION, "n": 0, "top_1_accuracy": NOT_MEASURED,
                "macro_precision": NOT_MEASURED, "macro_recall": NOT_MEASURED,
                "macro_f1": NOT_MEASURED, "per_class": {}, "confusion": {},
                "coverage": _rates(statuses).get("coverage", NOT_MEASURED),
                "ambiguity_rate": _rates(statuses).get("ambiguity_rate", NOT_MEASURED),
                "unavailable_rate": _rates(statuses).get("unavailable_rate", NOT_MEASURED),
                "why": "no (truth, prediction) pair exists; accuracy is not measured"}
    conf = {t: {p: 0 for p in classes} for t in classes}
    correct = 0
    for t, p in pairs:
        if t in conf and p in conf[t]:
            conf[t][p] += 1
        if t == p:
            correct += 1
    per: Dict[str, dict] = {}
    for c in classes:
        tp = conf.get(c, {}).get(c, 0)
        fp = sum(conf[t][c] for t in classes if t != c)
        fn = sum(conf[c][p] for p in classes if p != c)
        prec = tp / (tp + fp) if (tp + fp) else None
        rec = tp / (tp + fn) if (tp + fn) else None
        f1 = (2 * prec * rec / (prec + rec)) if prec and rec else None
        per[c] = {"support": tp + fn, "precision": _r(prec), "recall": _r(rec),
                  "f1": _r(f1)}
    macro = {k: [v[k] for v in per.values() if v[k] is not None]
             for k in ("precision", "recall", "f1")}
    out = {"metrics_version": METRICS_VERSION, "n": len(pairs),
           "top_1_accuracy": round(correct / len(pairs), 6),
           "macro_precision": _mean(macro["precision"]),
           "macro_recall": _mean(macro["recall"]),
           "macro_f1": _mean(macro["f1"]),
           "per_class": per, "confusion": conf}
    out.update(_rates(statuses))
    return out


def _rates(statuses: Optional[Sequence[str]]) -> dict:
    if not statuses:
        return {"coverage": NOT_MEASURED, "ambiguity_rate": NOT_MEASURED,
                "unavailable_rate": NOT_MEASURED}
    n = len(statuses)
    c = collections.Counter(statuses)
    return {"coverage": round(c.get("CANDIDATE", 0) / n, 6),
            "ambiguity_rate": round(c.get("AMBIGUOUS", 0) / n, 6),
            "unavailable_rate": round((c.get("UNAVAILABLE", 0)
                                       + c.get("MISSING_FEATURES", 0)) / n, 6),
            "status_counts": dict(sorted(c.items()))}


def _r(v):
    return None if v is None else round(float(v), 6)


def _mean(vals):
    return round(sum(vals) / len(vals), 6) if vals else None


def calibration_metrics(scores: Sequence[float], correct: Sequence[bool],
                        calibrated: bool, bins: int = 10) -> dict:
    """
    Brier and ECE, ONLY when the score is declared calibrated as a probability.

    An uncalibrated score is a ranking device. Running it through a Brier score produces a
    number with the units of a probability and none of the meaning, and that number would
    be quoted.
    """
    if not calibrated:
        return {"calibration_status": NOT_MEASURED, "brier": None, "ece": None,
                "score_kind": "MODEL_SCORE_UNCALIBRATED",
                "why": "the model score is not calibrated as a probability. Brier and ECE "
                       "are defined over probabilities; computing them here would attach "
                       "probability units to a ranking device."}
    if len(scores) != len(correct):
        raise ShotCorpusError("scores and correctness must be the same length")
    if not scores:
        return {"calibration_status": NOT_MEASURED, "brier": None, "ece": None}
    for s in scores:
        if not _finite(s) or not 0.0 <= float(s) <= 1.0:
            raise ShotCorpusError(f"calibrated score {s!r} is not a probability")
    brier = sum((float(s) - (1.0 if c else 0.0)) ** 2 for s, c in zip(scores, correct))
    brier /= len(scores)
    buckets: Dict[int, List[Tuple[float, bool]]] = collections.defaultdict(list)
    for s, c in zip(scores, correct):
        buckets[min(bins - 1, int(float(s) * bins))].append((float(s), bool(c)))
    ece = 0.0
    for items in buckets.values():
        avg_s = sum(s for s, _ in items) / len(items)
        acc = sum(1 for _, c in items if c) / len(items)
        ece += (len(items) / len(scores)) * abs(avg_s - acc)
    return {"calibration_status": "MEASURED", "brier": round(brier, 6),
            "ece": round(ece, 6), "bins": bins, "n": len(scores),
            "score_kind": "CALIBRATED_PROBABILITY"}


# ============================================================ 9. promotion gate
PROMOTION_REQUIREMENTS = (
    "approved_shot_taxonomy",
    "approved_promotion_policy",
    "authoritative_thresholds",
    "independent_human_ground_truth",
    "inter_reviewer_agreement",
    "adjudication",
    "leakage_clean_dataset",
    "selection_provenance_audit",
    "clip_session_disjoint_development_split",
    "independent_validation_split",
    "frozen_split_independent_of_selection_history",
    "frozen_access_count_exactly_one",
    "adequate_sample_size_per_class",
    "acceptable_ambiguity_rate",
    "acceptable_unavailable_rate",
    "per_class_accuracy_requirements",
    "negative_control_behaviour",
    "upstream_dependency_requirements",
)


def promotion_gate(state: Dict[str, bool], measured: Optional[dict] = None) -> dict:
    """
    The eighteen requirements, and the difference between REFUSED and NOT_PROMOTED.

    REFUSED       - a requirement is missing. Nothing was measured, so nothing failed.
    NOT_PROMOTED  - everything was in place, a valid frozen evaluation ran, and the model
                    missed a criterion that was declared before the evaluation.
    PROMOTED      - everything was in place and every predeclared criterion was met.

    Collapsing REFUSED into NOT_PROMOTED would report an unbuilt evaluation as a failed
    model, which is a claim about the model that nobody is entitled to make.
    """
    unknown = sorted(set(state) - set(PROMOTION_REQUIREMENTS))
    if unknown:
        raise ShotCorpusError(f"unknown promotion requirement(s): {unknown}")
    missing = sorted(r for r in PROMOTION_REQUIREMENTS if not state.get(r))
    satisfied = sorted(r for r in PROMOTION_REQUIREMENTS if state.get(r))
    if missing:
        return {"gate_version": GATE_VERSION, "decision": REFUSED,
                "satisfied": satisfied, "satisfied_count": len(satisfied),
                "missing": missing, "missing_count": len(missing),
                "total_requirements": len(PROMOTION_REQUIREMENTS),
                "measured_metrics": None,
                "why_not_NOT_PROMOTED":
                    "NOT_PROMOTED would mean a valid frozen evaluation ran and the model "
                    "missed a predeclared criterion. No valid frozen evaluation ran, so "
                    "there is no measured failure to report - only an unbuilt evaluation.",
                "next_required_action": _next_action(missing)}
    if not measured:
        return {"gate_version": GATE_VERSION, "decision": REFUSED,
                "satisfied": satisfied, "satisfied_count": len(satisfied),
                "missing": [], "missing_count": 0,
                "total_requirements": len(PROMOTION_REQUIREMENTS),
                "measured_metrics": None,
                "why": "every requirement is in place but no frozen measurement was "
                       "supplied; a decision cannot be made from readiness alone",
                "next_required_action": "open the frozen evaluation exactly once"}
    failed = sorted(k for k, v in (measured.get("criteria") or {}).items() if not v)
    return {"gate_version": GATE_VERSION,
            "decision": NOT_PROMOTED if failed else PROMOTED,
            "satisfied": satisfied, "satisfied_count": len(satisfied),
            "missing": [], "missing_count": 0,
            "total_requirements": len(PROMOTION_REQUIREMENTS),
            "measured_metrics": measured,
            "failed_criteria": failed,
            "next_required_action": ("error analysis against the failed criteria"
                                     if failed else "apply the production config patch")}


def _next_action(missing: Sequence[str]) -> str:
    order = ("independent_human_ground_truth", "inter_reviewer_agreement", "adjudication",
             "approved_shot_taxonomy", "authoritative_thresholds",
             "approved_promotion_policy")
    for r in order:
        if r in missing:
            return {
                "independent_human_ground_truth":
                    "annotate shot events with two independent human reviewers who have "
                    "not seen classifier output",
                "inter_reviewer_agreement":
                    "measure agreement between the independent reviewers",
                "adjudication": "adjudicate the disagreements without overwriting them",
                "approved_shot_taxonomy":
                    "have an authority approve which labels become active",
                "authoritative_thresholds":
                    "have an authority set the promotion thresholds",
                "approved_promotion_policy": "have an authority approve the policy",
            }[r]
    return f"resolve: {missing[0]}"
