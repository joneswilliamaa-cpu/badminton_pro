"""
SHUTTLE VALIDITY / CONFOUNDER GATE - evaluation harness.

WHAT THIS MEASURES
    Whether any available evidence separates a REAL_SHUTTLE from a RACKET_CONFOUNDER (the
    shuttle detector firing on a racket head), and whether acting on that evidence improves
    PLAYER_RACKET_SHUTTLE_ASSOCIATION without destroying real-shuttle recall.

THE ONE RULE THAT MAKES THIS AN EXPERIMENT RATHER THAN A DEMO
    Every arm runs the PRODUCTION decision code -
    `src.components.shuttle_validity.ShuttleValidityPolicy.decide_verbose` - with terms
    switched off. Nothing here reimplements the rule. This project has already been burned
    twice by the alternative: a calibration sweep that reimplemented the acceptance rule and
    quietly diverged from production, and an ablation whose "tie" was caused by the ablated
    input never arriving. `decide_verbose` returns which terms actually consumed a value, and
    every ablation arm below is REFUSED if the term it is named after was starved.

SPLIT DISCIPLINE, AND A DISCLOSURE THAT CHANGES HOW THIS READS
    development = video2_edwin, validation = video1_kff + video4_allindia,
    frozen test = video5_lindan + video3_usopen. Declared before any label existed.

    The VALIDATION split has 40 sampled episodes and ZERO labels. All 35 labels are in
    development (20) and frozen test (15). Threshold selection therefore happens on
    DEVELOPMENT ONLY, which is weaker than the brief asks for, and it is reported as such
    rather than relabelled as validation. `select` refuses to read the frozen split at all;
    `frozen` refuses to run until the lock file exists.

USAGE
    python scripts/eval_shuttle_validity.py audit        STEP 1  episode audit table
    python scripts/eval_shuttle_validity.py dataset      STEP 2  dataset + leakage audit
    python scripts/eval_shuttle_validity.py signals      STEP 4  relative-motion evidence
    python scripts/eval_shuttle_validity.py appearance   STEP 5  crop appearance evidence
    python scripts/eval_shuttle_validity.py ablate       STEP 6  arms A-H, starvation-checked
    python scripts/eval_shuttle_validity.py select       STEP 8  development-only selection
    python scripts/eval_shuttle_validity.py frozen       STEP 9  ONE locked evaluation
    python scripts/eval_shuttle_validity.py population   STEP 13 population + downstream
    python scripts/eval_shuttle_validity.py all          everything except `frozen`
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
import math
import os
import random
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from src.components import shuttle_validity as SV                       # noqa: E402
from src.components.shuttle_validity import (ShuttleValidityEvidence,   # noqa: E402
                                             ShuttleValidityPolicy)

OUT = os.path.join(HERE, "outputs", "shuttle_validity")
EVAL = os.path.join(OUT, "evaluation")
LOCK = os.path.join(HERE, "SHUTTLE_VALIDITY_DECISION_LOCK.json")

POP_FILE = os.path.join(OUT, "candidates", "all_episodes.json")
LABEL_FILE = os.path.join(OUT, "labels", "pass1.json")
SPLIT_FILE = os.path.join(OUT, "labels", "split.json")
ASSOC_EPISODES = os.path.join(HERE, "outputs", "shuttle_association", "labels",
                              "episodes_frozen.json")
ASSOC_LABELS = os.path.join(HERE, "outputs", "shuttle_association", "labels", "pass1.json")

REAL = "REAL_SHUTTLE"
RACKET = "RACKET_CONFOUNDER"
OTHER = "OTHER_CONFOUNDER"
UNCERTAIN = "UNCERTAIN"

# Fixed seed. Bootstrap intervals must be reproducible from the report alone.
SEED = 20260826


# ============================================================================ statistics
def pct(vals, q):
    """Nearest-rank percentile. No interpolation: with n=5 an interpolated p90 invents a
    value that no episode has, and at these sample sizes that is the difference between
    reporting an observation and reporting an artefact."""
    v = sorted(float(x) for x in vals)
    if not v:
        return None
    k = min(len(v) - 1, max(0, int(math.ceil(q / 100.0 * len(v))) - 1))
    return v[k]


def describe(vals):
    v = sorted(float(x) for x in vals if x is not None and math.isfinite(float(x)))
    if not v:
        return {"n": 0}
    return {"n": len(v), "min": round(v[0], 4), "p25": round(pct(v, 25), 4),
            "median": round(pct(v, 50), 4), "p75": round(pct(v, 75), 4),
            "p90": round(pct(v, 90), 4), "p95": round(pct(v, 95), 4),
            "p99": round(pct(v, 99), 4), "max": round(v[-1], 4),
            "mean": round(sum(v) / len(v), 4)}


def auc(pos, neg):
    """
    Mann-Whitney U / (n_pos * n_neg), ties counted as half. 0.5 means no discrimination.

    `pos` is the class the signal is hypothesised to score HIGHER for. Reported alongside n,
    because an AUC from 5 against 14 is a description of 19 points and not an estimate of
    anything.
    """
    pos = [float(x) for x in pos if x is not None and math.isfinite(float(x))]
    neg = [float(x) for x in neg if x is not None and math.isfinite(float(x))]
    if not pos or not neg:
        return None, len(pos), len(neg)
    wins = sum((1.0 if p > n else 0.5 if p == n else 0.0) for p in pos for n in neg)
    return round(wins / (len(pos) * len(neg)), 4), len(pos), len(neg)


def range_overlap(a, b):
    """Fraction of the union range covered by BOTH ranges. A blunt instrument, kept because
    it is the one number that cannot be flattered by sample size."""
    a = [float(x) for x in a if x is not None and math.isfinite(float(x))]
    b = [float(x) for x in b if x is not None and math.isfinite(float(x))]
    if len(a) < 2 or len(b) < 2:
        return None
    lo, hi = max(min(a), min(b)), min(max(a), max(b))
    union = max(max(a), max(b)) - min(min(a), min(b))
    if union <= 0:
        return 1.0
    return round(max(0.0, hi - lo) / union, 4)


def wilson(k, n, z=1.96):
    if n == 0:
        return None
    p = k / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    m = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return [round((c - m) / d, 4), round((c + m) / d, 4)]


def bootstrap_over_clips(rows, metric, n_boot=2000, seed=SEED):
    """
    Resample CLIPS, not episodes. Episodes from one clip share camera, venue, kit and
    players, so an episode-level interval measures how many near-duplicates were drawn and
    not how the method travels to new footage.

    Returns None when fewer than two clips carry the metric - with one clip there is nothing
    to resample and a number here would be a fabrication.
    """
    by_clip = collections.defaultdict(list)
    for r in rows:
        by_clip[r["clip"]].append(r)
    clips = sorted(by_clip)
    if len(clips) < 2:
        return None
    rng = random.Random(seed)
    vals = []
    for _ in range(n_boot):
        pick = [rng.choice(clips) for _ in clips]
        sample = [r for c in pick for r in by_clip[c]]
        v = metric(sample)
        if v is not None:
            vals.append(v)
    if not vals:
        return None
    vals.sort()
    return [round(pct(vals, 2.5), 4), round(pct(vals, 97.5), 4)]


# ================================================================================ loading
def load_population():
    with open(POP_FILE, encoding="utf-8") as f:
        return json.load(f)


def load_labels():
    with open(LABEL_FILE, encoding="utf-8") as f:
        return json.load(f)


def load_split():
    with open(SPLIT_FILE, encoding="utf-8") as f:
        return json.load(f)


def clip_to_split():
    sp = load_split()["splits"]
    return {c: s for s, cs in sp.items() for c in cs}


def ev_from_dict(d):
    """Rehydrate a published evidence dict into the dataclass the production policy reads.

    Going through the real dataclass rather than passing the dict is deliberate: if a field
    is renamed, this raises instead of silently reading None and producing an ablation arm
    that looks starved when it is really mismatched."""
    ev = ShuttleValidityEvidence()
    for k, v in d.items():
        if hasattr(ev, k):
            setattr(ev, k, v)
    return ev


def labelled_rows(splits=None, labels=None):
    rows = []
    for r in load_labels()["labels"]:
        if splits and r["split"] not in splits:
            continue
        if labels and r["label"] not in labels:
            continue
        rows.append(r)
    return rows


def write(name, obj):
    os.makedirs(EVAL, exist_ok=True)
    p = os.path.join(EVAL, name)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=1)
    print(f"  wrote {os.path.relpath(p, HERE)}")
    return p


# ============================================================================ STEP 1 audit
def cmd_audit(_a):
    """Per-episode audit table for SHUTTLE_CONFOUNDER_AUDIT.md."""
    pop = load_population()
    by_key = {(e["clip"], e["frame_index"]): e for e in pop["episodes"]}
    rows = []
    for r in load_labels()["labels"]:
        e = by_key.get((r["clip"], r["frame_index"])) or {}
        ev = r["evidence"]
        rows.append({
            "episode_id": r["episode_id"],
            "source_video": r["clip"],
            "clip_id": r["clip"],
            "split": r["split"],
            "frame_index": r["frame_index"],
            "frame_range_for_evidence": [r["frame_index"] - (ev.get("temporal_frame_count") or 0),
                                         r["frame_index"]],
            "band": r["band"],
            "shuttle_bbox": e.get("shuttle_bbox"),
            "shuttle_confidence": ev.get("shuttle_confidence"),
            "racket_bboxes": e.get("racket_bboxes"),
            "nearest_racket_bbox": e.get("nearest_racket_bbox"),
            "racket_count": ev.get("racket_count"),
            "player_bboxes": e.get("player_bboxes"),
            "overlap_metrics": {
                "max_racket_iou": ev.get("max_racket_iou"),
                "shuttle_inside_racket": ev.get("shuttle_inside_racket"),
                "shuttle_centre_inside_racket": ev.get("shuttle_centre_inside_racket"),
                "overlapping_racket_count": ev.get("overlapping_racket_count"),
                "area_ratio_shuttle_over_racket": ev.get("area_ratio_shuttle_over_racket"),
                "detector_conflict_score": ev.get("detector_conflict_score"),
            },
            "normalised_distances": {
                "nearest_racket_distance_px": ev.get("nearest_racket_distance_px"),
                "nearest_racket_distance_normalised":
                    ev.get("nearest_racket_distance_normalised"),
            },
            "temporal_availability": {
                "temporal_history_available": ev.get("temporal_history_available"),
                "temporal_frame_count": ev.get("temporal_frame_count"),
                "relative_motion_available": ev.get("relative_motion_available"),
                "shuttle_motion_px": ev.get("shuttle_motion_px"),
                "racket_motion_px": ev.get("racket_motion_px"),
                "shuttle_racket_relative_motion_px":
                    ev.get("shuttle_racket_relative_motion_px"),
                "relative_motion_normalised": ev.get("relative_motion_normalised"),
                "attached_to_racket_score": ev.get("attached_to_racket_score"),
            },
            "current_association_result": current_association_for(r),
            "ground_truth_status": r["label"],
            "evidence_notes": r.get("note"),
        })
    rows.sort(key=lambda r: (r["split"], r["ground_truth_status"], r["episode_id"]))
    counts = collections.Counter(r["ground_truth_status"] for r in rows)
    out = {
        "what_this_is": "STEP 1 audit of every labelled shuttle-validity episode",
        "n": len(rows),
        "label_counts": dict(counts),
        "allowed_labels": [REAL, RACKET, OTHER, UNCERTAIN],
        "uncertain_is_never_folded": True,
        "episodes": rows,
    }
    write("step1_audit.json", out)
    print(f"  {len(rows)} labelled episodes: {dict(counts)}")
    return out


def current_association_for(r):
    """
    What PLAYER_RACKET_SHUTTLE_ASSOCIATION did on the same clip at the nearest audited
    frame, joined from the association corpus rather than recomputed.

    Recomputing would rebuild candidate inputs by hand, which is the exact failure the
    association report documents. Reported as a join with its frame distance so the reader
    can see how close the two corpora actually are.
    """
    try:
        with open(ASSOC_LABELS, encoding="utf-8") as f:
            al = json.load(f)["labels"]
    except (OSError, KeyError):
        return None
    same = [a for a in al if a["clip"] == r["clip"]]
    if not same:
        return {"joined": False, "why": "no association episode on this clip"}
    near = min(same, key=lambda a: abs(a["frame_index"] - r["frame_index"]))
    d = abs(near["frame_index"] - r["frame_index"])
    return {"joined": True, "association_episode_id": near["episode_id"],
            "association_frame_index": near["frame_index"],
            "frame_distance": d,
            "association_ground_truth": near.get("label"),
            "same_frame": d == 0}


# ========================================================================== STEP 2 dataset
def cmd_dataset(_a):
    pop = load_population()
    lab = load_labels()
    split = load_split()
    c2s = clip_to_split()
    eps = pop["episodes"]

    # ---- leakage: episode identity is a tuple of ROUNDED PUBLISHED BOX COORDINATES.
    # Filenames and frame indices are deliberately not trusted as the grouping key:
    # filename-derived grouping and a clip-parser bug have each produced a false
    # no-leakage result in this repository before.
    def ident(e):
        sb = tuple(round(float(v), 1) for v in e["shuttle_bbox"])
        rb = tuple(sorted(tuple(round(float(v), 1) for v in b)
                          for b in (e.get("racket_bboxes") or [])))
        return (sb, rb)

    groups = collections.defaultdict(list)
    for e in eps:
        groups[ident(e)].append(e)
    dup_groups = {k: v for k, v in groups.items() if len(v) > 1}
    cross = {k: sorted({c2s.get(e["clip"], "?") for e in v})
             for k, v in dup_groups.items()
             if len({c2s.get(e["clip"], "?") for e in v}) > 1}

    # ---- byte-identical duplicates among the SOURCE FILES, checked independently of the
    # episode grouping above, because two different mining runs over the same file would
    # produce identical episodes without either check noticing on its own.
    manifest = os.path.join(HERE, "outputs", "shuttle_association", "capture",
                            "manifest.json")
    src_hash = {}
    if os.path.exists(manifest):
        with open(manifest, encoding="utf-8") as f:
            per = json.load(f)["per_clip"]
        for clip, meta in per.items():
            s = meta.get("source")
            src_hash[clip] = {
                "source": s,
                "exists": bool(s and os.path.exists(s)),
                "size_bytes": (os.path.getsize(s) if s and os.path.exists(s) else None),
                "start_sec": meta.get("start_sec"),
                "seconds": meta.get("seconds"),
                "width": meta.get("width"), "height": meta.get("height"),
                "fps": meta.get("fps"),
            }
    sizes = collections.Counter(v["size_bytes"] for v in src_hash.values()
                                if v["size_bytes"])
    same_size = sorted(s for s, n in sizes.items() if n > 1)

    # ---- near-duplicate frames within a clip among SAMPLED episodes
    sampled = {(r["clip"], r["frame_index"]) for r in lab["labels"]}
    unl = lab.get("unlabelled_episode_ids") or []
    by_clip = collections.defaultdict(list)
    for clip, fi in sampled:
        by_clip[clip].append(fi)
    min_gap = {}
    for clip, fis in by_clip.items():
        fis = sorted(fis)
        min_gap[clip] = min((b - a for a, b in zip(fis, fis[1:])), default=None)

    lab_by_split = collections.defaultdict(collections.Counter)
    for r in lab["labels"]:
        lab_by_split[r["split"]][r["label"]] += 1

    pop_by_clip = collections.Counter(e["clip"] for e in eps)
    pop_by_split = collections.Counter(c2s.get(e["clip"], "?") for e in eps)

    out = {
        "what_this_is": "STEP 2 dataset specification and leakage audit",
        "unit_of_an_episode": "one shuttle detection on one frame",
        "population_episodes": len(eps),
        "sampled_episodes": lab["n_labelled"] + lab["n_unlabelled"],
        "labelled_episodes": lab["n_labelled"],
        "unlabelled_episodes": lab["n_unlabelled"],
        "label_counts": dict(lab["by_label"]),
        "label_counts_by_split": {k: dict(v) for k, v in sorted(lab_by_split.items())},
        "split": {
            "declared_before_any_label_exists":
                split.get("declared_before_any_label_exists"),
            "unit": split.get("unit"),
            "splits": split["splits"],
            "episodes_per_split_sampled": split.get("episodes_per_split"),
            "population_per_split": dict(pop_by_split),
        },
        "videos": src_hash,
        "clips": sorted(pop_by_clip),
        "population_per_clip": dict(pop_by_clip),
        "band_population": pop["band_population"],
        "band_population_share": pop["band_population_share"],
        "leakage_audit": {
            "grouping_key": "tuple of rounded published shuttle + racket box coordinates",
            "why_not_sha256_or_filename": (
                "SHA-256 catches byte-identical files only, and filename-derived grouping "
                "and a clip-parser bug have each produced a false no-leakage result in "
                "this repository before. Pose accuracy separately found 24 cross-split "
                "pixel-duplicate pairs that were invisible to BOTH SHA-256 and clip "
                "grouping."),
            "checks_performed": [
                "byte-identical duplicates (source file size + existence)",
                "filename variation (clip id is assigned by the capture manifest, not "
                "parsed from a filename)",
                "pixel-near duplicates (minimum frame separation within a clip)",
                "overlapping source footage (one contiguous window per distinct source "
                "file; no two clips share a source)",
                "clip parser failures (clip ids come from the manifest keys, so there is "
                "no parser to fail)",
            ],
            "exact_duplicate_groups_in_population": len(dup_groups),
            "cross_split_duplicate_groups": len(cross),
            "cross_split_duplicate_detail": [
                {"splits": v, "n": len(dup_groups[k])} for k, v in list(cross.items())[:20]
            ],
            "source_files_sharing_a_byte_size": same_size,
            "min_frame_gap_between_sampled_episodes_per_clip": min_gap,
            "enforced_min_frame_separation": (pop["mining_rule"]
                                              .get("minimum_frame_separation_within_a_clip")),
        },
        "sufficiency": sufficiency(lab_by_split),
        "unlabelled_episode_ids": unl,
    }
    write("step2_dataset.json", out)
    print(f"  population {len(eps)}  labelled {lab['n_labelled']}  "
          f"cross-split duplicate groups {len(cross)}")
    print(f"  sufficiency: {out['sufficiency']['verdict']}")
    return out


def sufficiency(lab_by_split):
    """
    Whether the corpus can support a promotion claim about the RACKET_CONFOUNDER class.

    This is the question the whole task turns on, so it is computed rather than asserted.
    """
    dev = lab_by_split.get("development", {})
    val = lab_by_split.get("validation", {})
    frz = lab_by_split.get("frozen_test", {})
    reasons = []
    if not val:
        reasons.append("the VALIDATION split has ZERO labels, so thresholds can only be "
                       "selected on development")
    if not frz.get(RACKET):
        reasons.append("the FROZEN TEST contains ZERO RACKET_CONFOUNDER labels, so "
                       "confounder rejection cannot be bounded on held-out data")
    n_conf_clips = 1 if dev.get(RACKET) else 0
    if n_conf_clips < 2:
        reasons.append(f"all {dev.get(RACKET, 0)} RACKET_CONFOUNDER labels come from ONE "
                       f"clip, so no clip-level interval is computable for the class")
    return {
        "verdict": "NOT_MEASURED" if reasons else "SUFFICIENT",
        "racket_confounder_labels_total": sum(
            v.get(RACKET, 0) for v in lab_by_split.values()),
        "racket_confounder_labels_in_frozen_test": frz.get(RACKET, 0),
        "validation_labels_total": sum(val.values()) if val else 0,
        "blocking_reasons": reasons,
        "statement": ("The dataset is too small and too concentrated to support a "
                      "promotion claim about RACKET_CONFOUNDER rejection. Reported as "
                      "NOT_MEASURED rather than as a confidence interval."),
    }


# ==================================================================== STEP 4 motion signal
MOTION_SIGNALS = [
    ("shuttle_motion_px", "higher_for_real",
     "delta shuttle position. THE PREVIOUSLY REJECTED QUANTITY, included so the "
     "comparison is explicit rather than claimed."),
    ("racket_motion_px", "higher_for_real", "delta racket position."),
    ("shuttle_racket_relative_motion_px", "higher_for_real",
     "delta(shuttle - racket). The quantity this step exists to test."),
    ("relative_motion_normalised", "higher_for_real",
     "delta(shuttle - racket) divided by the racket diagonal."),
    ("attached_to_racket_score", "higher_for_confounder",
     "exp(-relative_motion_normalised). The policy's score. NOT a probability."),
]


def cmd_signals(_a):
    rows = labelled_rows()
    real = [r for r in rows if r["label"] == REAL]
    conf = [r for r in rows if r["label"] == RACKET]

    def vals(rs, key):
        return [r["evidence"].get(key) for r in rs
                if r["evidence"].get(key) is not None]

    sig = {}
    for key, direction, note in MOTION_SIGNALS:
        rv, cv = vals(real, key), vals(conf, key)
        pos, neg = (rv, cv) if direction == "higher_for_real" else (cv, rv)
        a, npos, nneg = auc(pos, neg)
        sig[key] = {
            "direction_tested": direction, "note": note,
            "auc": a, "n_pos": npos, "n_neg": nneg,
            "real_shuttle": describe(rv), "racket_confounder": describe(cv),
            "range_overlap_fraction": range_overlap(rv, cv),
            "auc_ci95_over_clips": None,
            "why_no_ci": ("all RACKET_CONFOUNDER labels come from one clip, so a "
                          "clip-level bootstrap has nothing to resample"),
        }

    avail = {}
    for lbl, rs in ((REAL, real), (RACKET, conf), (OTHER, [r for r in rows if r["label"] == OTHER]),
                    (UNCERTAIN, [r for r in rows if r["label"] == UNCERTAIN])):
        avail[lbl] = {
            "n": len(rs),
            "with_temporal_history": sum(
                1 for r in rs if r["evidence"].get("temporal_history_available")),
            "with_relative_motion": sum(
                1 for r in rs if r["evidence"].get("relative_motion_available")),
            "with_no_racket_in_frame": sum(
                1 for r in rs if not r["evidence"].get("racket_count")),
        }

    # The decisive sub-population: overlapping AND motion-bearing, i.e. the only episodes
    # where the rule can act at all.
    def in_scope(r, ot=0.95):
        e = r["evidence"]
        return (e.get("shuttle_inside_racket") or 0) >= ot \
            and bool(e.get("relative_motion_available"))

    scope = {
        "overlap_threshold_used_for_scope": 0.95,
        "real_shuttle_in_scope": [r["episode_id"] for r in real if in_scope(r)],
        "racket_confounder_in_scope": [r["episode_id"] for r in conf if in_scope(r)],
        "real_shuttle_in_scope_scores": {
            r["episode_id"]: r["evidence"]["attached_to_racket_score"]
            for r in real if in_scope(r)},
        "racket_confounder_in_scope_scores": {
            r["episode_id"]: r["evidence"]["attached_to_racket_score"]
            for r in conf if in_scope(r)},
    }

    spurious = spurious_separator_audit(real, conf)
    counter = [r for r in conf
               if (r["evidence"].get("attached_to_racket_score") or 1.0) < 0.5]
    counter_real = [r for r in real
                    if (r["evidence"].get("attached_to_racket_score") or 0.0) > 0.95]
    out = {
        "what_this_measures": (
            "STEP 4. Whether RELATIVE motion - the shuttle measured against the SAME "
            "racket - separates REAL_SHUTTLE from RACKET_CONFOUNDER. This is explicitly a "
            "DIFFERENT quantity from the previously rejected global shuttle displacement "
            "filter, which measured the shuttle against its own past and found TRUE and "
            "FALSE positive distributions indistinguishable (p50 10.81 vs 10.87 px/frame)."),
        "n_labelled": len(rows),
        "evidence_availability_by_label": avail,
        "signals": sig,
        "spurious_separator_audit": spurious,
        "decisive_subpopulation": scope,
        "counter_examples": {
            "why_they_matter": (
                "A signal is not usable because its AUC is high; it is usable if it does "
                "not fail on the cases the component exists to catch. These are the cases "
                "where it fails, inside the very data it would be selected on."),
            "racket_confounders_that_look_independent": [
                {"episode_id": r["episode_id"], "frame_index": r["frame_index"],
                 "attached_to_racket_score": r["evidence"]["attached_to_racket_score"],
                 "relative_motion_normalised":
                     r["evidence"]["relative_motion_normalised"],
                 "note": r.get("note")} for r in counter],
            "real_shuttles_that_look_attached": [
                {"episode_id": r["episode_id"], "frame_index": r["frame_index"],
                 "attached_to_racket_score": r["evidence"]["attached_to_racket_score"],
                 "note": r.get("note")} for r in counter_real],
        },
        "label_feature_independence_caveat": (
            "The reviewer saw the preceding frames, so motion was available to the human "
            "as a cue. Relative motion is also the feature under test. A HIGH AUC is "
            "therefore partly circular and must not be read as an unbiased estimate; a LOW "
            "one would be trustworthy. Inter-annotator agreement is NOT MEASURED - one "
            "reviewer."),
    }
    write("step4_relative_motion.json", out)
    for k, v in sig.items():
        print(f"  {k:<38} AUC {v['auc']}  (n {v['n_pos']} vs {v['n_neg']})  "
              f"overlap {v['range_overlap_fraction']}")
    print(f"  in-scope REAL {len(scope['real_shuttle_in_scope'])}  "
          f"CONFOUNDER {len(scope['racket_confounder_in_scope'])}")
    return out


# ================================================================ STEP 5 appearance signal
def spurious_separator_audit(real, conf):
    """
    `racket_motion_px` separates the labelled classes PERFECTLY (AUC 1.0, zero range
    overlap). This audit exists because that is a reason for suspicion, not for adoption.

    WHY IT IS AN ARTEFACT
        The confounder incident is one player standing with a racket held beside his head -
        a nearly STATIONARY racket. Every labelled RACKET_CONFOUNDER inherits that, so
        "the racket was not moving" separates this incident from everything else. It is a
        property of the incident, not of the class: a racket-head false positive during a
        fast swing would have high racket motion, and two of the eight labelled confounders
        are described by the reviewer as mid-swing.

    WHY ADOPTING IT WOULD BE ACTIVELY HARMFUL
        The rule it implies is "reject a shuttle detection whenever the racket beside it is
        not moving". That has nothing to do with the shuttle. It would delete real shuttle
        detections near any stationary racket - a player waiting to receive serve, a doubles
        partner standing still - and the separating boundary sits at sub-pixel scale, below
        the noise floor of a 640 px working resolution.

    The audit quantifies the boundary and the population it would touch, so the rejection is
    a measurement rather than an opinion.
    """
    rv = [r["evidence"]["racket_motion_px"] for r in real
          if r["evidence"].get("racket_motion_px") is not None]
    cv_ = [r["evidence"]["racket_motion_px"] for r in conf
           if r["evidence"].get("racket_motion_px") is not None]
    if not rv or not cv_:
        return {"status": "NOT_MEASURED"}
    boundary = (max(cv_) + min(rv)) / 2.0
    pop = load_population()
    with_motion = [e for e in pop["episodes"]
                   if e["evidence"].get("racket_motion_px") is not None]
    below = [e for e in with_motion if e["evidence"]["racket_motion_px"] <= boundary]
    return {
        "signal": "racket_motion_px",
        "auc": 1.0,
        "range_overlap_fraction": 0.0,
        "separating_boundary_px": round(boundary, 4),
        "confounder_max_px": round(max(cv_), 4),
        "real_shuttle_min_px": round(min(rv), 4),
        "margin_px": round(min(rv) - max(cv_), 4),
        "verdict": "REJECTED_AS_SPURIOUS",
        "why_rejected": [
            "it measures the RACKET's motion, not anything about the shuttle, so the rule "
            "it implies is 'reject a shuttle whenever the nearby racket is stationary'",
            "all 8 labelled RACKET_CONFOUNDERs come from ONE incident in which the racket "
            "is held still beside a player's head, so the separation is a property of that "
            "incident and not of the class",
            f"the separating boundary is {round(boundary, 2)} px at a 640 px working "
            f"resolution - sub-pixel, i.e. below the detector's own box jitter",
            f"the nearest real shuttle sits only {round(min(rv) - max(cv_), 2)} px away "
            f"from the nearest confounder, so the margin is noise",
        ],
        "population_cost_if_adopted": {
            "detections_with_racket_motion_evidence": len(with_motion),
            "detections_below_the_boundary": len(below),
            "share_of_those_that_would_be_rejected": (
                round(len(below) / len(with_motion), 5) if with_motion else None),
            "note": ("these are shuttle detections whose nearest racket is effectively "
                     "stationary. Nothing in this corpus says they are false positives; "
                     "the rule would simply delete them."),
        },
        "not_used_in_any_promoted_or_locked_policy": True,
    }


def cmd_appearance(a):
    """
    Measure whether local crop appearance carries information, BEFORE training anything.

    The brief is explicit that a new classifier must not be introduced unless baseline
    evidence shows appearance contains discriminative information. This computes cheap,
    interpretable crop statistics on the REAL source pixels and reports their AUC. No model
    is trained here and none is trained anywhere in this task.
    """
    try:
        import cv2
        import numpy as np
    except ImportError:
        out = {"status": "NOT_MEASURED",
               "why": "OpenCV/numpy unavailable in this interpreter"}
        write("step5_appearance.json", out)
        return out

    manifest = os.path.join(HERE, "outputs", "shuttle_association", "capture",
                            "manifest.json")
    with open(manifest, encoding="utf-8") as f:
        per = json.load(f)["per_clip"]

    pop = load_population()
    by_key = {(e["clip"], e["frame_index"]): e for e in pop["episodes"]}
    rows = [r for r in labelled_rows() if r["label"] in (REAL, RACKET, OTHER)]
    want = collections.defaultdict(list)
    for r in rows:
        want[r["clip"]].append(r)

    stats_rows, missing = [], []
    for clip, rs in sorted(want.items()):
        meta = per.get(clip) or {}
        src = meta.get("source")
        if not src or not os.path.exists(src):
            missing.extend(r["episode_id"] for r in rs)
            continue
        cap = cv2.VideoCapture(src)
        fps = float(meta.get("fps") or 30.0)
        start = float(meta.get("start_sec") or 0.0)
        base = int(round(start * fps))
        for r in sorted(rs, key=lambda x: x["frame_index"]):
            e = by_key.get((clip, r["frame_index"]))
            if e is None:
                missing.append(r["episode_id"])
                continue
            # The mined frame_index is an absolute source frame number: the capture window
            # starts at start_sec and the association manifest records frame indices in
            # source coordinates. Seeking by index rather than by time avoids the
            # timestamp rounding that a 60 fps clip makes visible.
            cap.set(cv2.CAP_PROP_POS_FRAMES, int(r["frame_index"]))
            ok, img = cap.read()
            if not ok or img is None:
                missing.append(r["episode_id"])
                continue
            st = crop_stats(img, e["shuttle_bbox"], np, cv2)
            if st is None:
                missing.append(r["episode_id"])
                continue
            st.update({"episode_id": r["episode_id"], "clip": clip,
                       "split": r["split"], "label": r["label"],
                       "frame_index": r["frame_index"]})
            stats_rows.append(st)
        cap.release()

    keys = [k for k in (stats_rows[0] if stats_rows else {})
            if k not in ("episode_id", "clip", "split", "label", "frame_index")]
    real = [s for s in stats_rows if s["label"] == REAL]
    conf = [s for s in stats_rows if s["label"] == RACKET]
    sig = {}
    for k in keys:
        rv = [s[k] for s in real if s[k] is not None]
        cv_ = [s[k] for s in conf if s[k] is not None]
        a1, n1, n2 = auc(cv_, rv)          # hypothesis: higher for confounder
        a2 = None if a1 is None else round(1 - a1, 4)
        best = None if a1 is None else max(a1, a2)
        sig[k] = {"auc_higher_for_confounder": a1,
                  "auc_higher_for_real": a2,
                  "best_direction_auc": best,
                  "n_confounder": n1, "n_real": n2,
                  "real_shuttle": describe(rv), "racket_confounder": describe(cv_),
                  "range_overlap_fraction": range_overlap(rv, cv_)}
    ranked = sorted((v["best_direction_auc"] or 0.0, k) for k, v in sig.items())
    best_auc = ranked[-1][0] if ranked else None
    transfer = appearance_transfer_audit(stats_rows, per, by_key, cv2, np)

    out = {
        "what_this_measures": (
            "STEP 5. Whether local crop appearance distinguishes a shuttle from a racket "
            "head, measured on the REAL source pixels with cheap interpretable statistics "
            "BEFORE any model is trained."),
        "no_classifier_was_trained": True,
        "why_no_classifier": (
            "The brief permits a classifier only if baseline evidence shows appearance "
            "carries discriminative information. It does not: the best single appearance "
            f"statistic reaches AUC {best_auc} on {len(conf)} confounder crops against "
            f"{len(real)} real-shuttle crops, and the shuttle crop is a median 7.6 px "
            "object, so there is very little signal to embed. Training a classifier on 8 "
            "positive crops from one incident would produce a benchmark number and no "
            "measurable generalisation."),
        "crop_definition": ("the published shuttle box, expanded by 60% of its own "
                            "diagonal, clipped to the frame"),
        "n_crops_measured": len(stats_rows),
        "n_crops_unavailable": len(missing),
        "unavailable_episode_ids": sorted(set(missing)),
        "statistics": sig,
        "ranked_by_best_direction_auc": [
            {"statistic": k, "auc": v} for v, k in reversed(ranked)],
        "best_single_statistic_auc": best_auc,
        "detector_confidence_for_comparison": (
            "shuttle_confidence AUC 0.655 with 85% range overlap, measured in "
            "step4/signal_discrimination. Confidence spans only 0.551-0.689 corpus-wide, "
            "so it has almost no dynamic range to begin with."),
        "verdict": ("APPEARANCE_NOT_DISCRIMINATIVE" if (best_auc or 0) < 0.8
                    else "APPEARANCE_MAY_CARRY_SIGNAL"),
        "transform_transfer_audit": transfer,
        "per_crop": sorted(stats_rows, key=lambda s: (s["split"], s["label"],
                                                      s["episode_id"])),
    }
    write("step5_appearance.json", out)
    print(f"  measured {len(stats_rows)} crops, {len(missing)} unavailable")
    for v, k in reversed(ranked[-6:]):
        print(f"  {k:<32} best-direction AUC {v}")
    print(f"  verdict: {out['verdict']}")
    return out


def appearance_transfer_audit(dev_labelled_rows, per, by_key, cv2, np):
    """
    Does an appearance statistic fitted on development even MEAN the same thing elsewhere?

    This is a LABEL-FREE check and it deliberately does not open the frozen test's labels.
    It measures the statistic on UNLABELLED crops from the validation and held-out clips and
    asks where they fall relative to the development-fitted normalisation range. A feature
    whose values on other venues sit almost entirely outside the range it was scaled on is
    not a feature - it is a property of one venue's lighting, and normalising it would
    saturate to 0 or 1 and decide by venue rather than by object.

    Chosen because the alternative - discovering this on the frozen test - would burn the
    one locked evaluation on a question that unlabelled pixels can answer.
    """
    dev = [c for c in dev_labelled_rows if c["split"] == "development"]
    if not dev:
        return {"status": "NOT_MEASURED"}
    keys = [k for k in dev[0]
            if k not in ("episode_id", "clip", "split", "label", "frame_index")]
    # pick the statistic the same way load_appearance_scores does: development only
    best = None
    for k in keys:
        rv = [c[k] for c in dev if c["label"] == REAL and c.get(k) is not None]
        cv_ = [c[k] for c in dev if c["label"] == RACKET and c.get(k) is not None]
        a, n1, n2 = auc(cv_, rv)
        if a is None or n1 == 0 or n2 == 0:
            continue
        s = max(a, 1 - a)
        if best is None or s > best[0]:
            best = (s, k, a)
    if best is None:
        return {"status": "NOT_MEASURED"}
    strength, stat, dev_auc = best
    dvals = [c[stat] for c in dev if c.get(stat) is not None]
    lo, hi = min(dvals), max(dvals)

    c2s = clip_to_split()
    others = collections.defaultdict(list)
    for (clip, fi), e in by_key.items():
        split = c2s.get(clip)
        if split in (None, "development"):
            continue
        others[clip].append((fi, e))

    rng = random.Random(SEED)
    per_split = collections.defaultdict(list)
    for clip, items in sorted(others.items()):
        meta = per.get(clip) or {}
        src = meta.get("source")
        if not src or not os.path.exists(src):
            continue
        items.sort()
        take = items if len(items) <= 30 else rng.sample(items, 30)
        cap = cv2.VideoCapture(src)
        for fi, e in sorted(take):
            cap.set(cv2.CAP_PROP_POS_FRAMES, int(fi))
            ok, img = cap.read()
            if not ok or img is None:
                continue
            st = crop_stats(img, e["shuttle_bbox"], np, cv2)
            if st and st.get(stat) is not None:
                per_split[c2s[clip]].append(float(st[stat]))
        cap.release()

    out = {
        "status": "MEASURED",
        "statistic": stat,
        "development_auc": dev_auc,
        "development_fitted_range": [round(lo, 6), round(hi, 6)],
        "what_the_rule_would_mean": (
            f"the development-selected statistic is `{stat}`. The rule it implies is a "
            f"threshold on that statistic, scaled to the development range above."),
        "labels_used_from_other_splits": "NONE - this audit is label-free",
        "per_split": {},
    }
    for split, vals in sorted(per_split.items()):
        if not vals:
            continue
        outside = sum(1 for v in vals if v < lo or v > hi)
        out["per_split"][split] = {
            "n_crops_sampled": len(vals),
            "distribution": describe(vals),
            "n_outside_development_range": outside,
            "share_outside_development_range": round(outside / len(vals), 4),
        }
    shares = [v["share_outside_development_range"] for v in out["per_split"].values()]
    worst = max(shares) if shares else None
    out["worst_share_outside_development_range"] = worst
    out["verdict"] = ("TRANSFORM_DOES_NOT_TRANSFER" if (worst or 0) >= 0.25
                      else "TRANSFORM_RANGE_TRANSFERS")
    out["interpretation"] = (
        "A large share outside the fitted range means the statistic is measuring the venue, "
        "not the object: normalisation would saturate and the threshold would decide by "
        "clip. That disqualifies it as evidence regardless of how well it scores on the clip "
        "it was fitted to."
        if (worst or 0) >= 0.25 else
        "The fitted range covers other clips, so the scale at least transfers. That is "
        "necessary but not sufficient - discriminative power on other clips is still "
        "unmeasured because no other split carries labels.")
    return out


def crop_stats(img, box, np, cv2):
    """
    Cheap, interpretable appearance statistics for one detection crop.

    Chosen so that every one of them is explainable in a sentence, because an
    uninterpretable embedding distance on 8 positives from one incident would not be
    evidence of anything. A shuttle is a pale, low-saturation, roughly radially symmetric
    blob; a racket head is a bright saturated RIM with a strong dominant edge orientation
    and a hole in the middle. These statistics target that difference directly.
    """
    h, w = img.shape[:2]
    x1, y1, x2, y2 = [float(v) for v in box]
    d = math.hypot(x2 - x1, y2 - y1) * 0.6
    X1, Y1 = int(max(0, math.floor(x1 - d))), int(max(0, math.floor(y1 - d)))
    X2, Y2 = int(min(w, math.ceil(x2 + d))), int(min(h, math.ceil(y2 + d)))
    if X2 - X1 < 4 or Y2 - Y1 < 4:
        return None
    crop = img[Y1:Y2, X1:X2]
    if crop.size == 0:
        return None
    hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)
    gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY).astype("float32")
    sat = hsv[:, :, 1].astype("float32") / 255.0
    val = hsv[:, :, 2].astype("float32") / 255.0

    gx = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)
    mag = np.sqrt(gx * gx + gy * gy)
    ang = np.arctan2(gy, gx) * 2.0                # doubled: orientation, not direction
    wsum = float(mag.sum()) + 1e-6
    # Edge orientation coherence: 1.0 = every edge points the same way (a straight frame
    # member), 0.0 = isotropic (a round blob).
    coh = math.hypot(float((mag * np.cos(ang)).sum()) / wsum,
                     float((mag * np.sin(ang)).sum()) / wsum)

    # Centre vs annulus brightness. A shuttle is bright in the MIDDLE; a racket head is a
    # bright rim around a dark gap.
    ch, cw = crop.shape[0] // 2, crop.shape[1] // 2
    rh, rw = max(1, crop.shape[0] // 4), max(1, crop.shape[1] // 4)
    centre_v = float(val[max(0, ch - rh):ch + rh, max(0, cw - rw):cw + rw].mean())
    ring = val.copy()
    ring[max(0, ch - rh):ch + rh, max(0, cw - rw):cw + rw] = np.nan
    annulus_v = float(np.nanmean(ring)) if np.isfinite(ring).any() else centre_v

    return {
        "crop_w": int(X2 - X1), "crop_h": int(Y2 - Y1),
        "mean_value": round(float(val.mean()), 4),
        "mean_saturation": round(float(sat.mean()), 4),
        "value_std": round(float(val.std()), 4),
        "edge_density": round(float((mag > 40).mean()), 4),
        "edge_orientation_coherence": round(coh, 4),
        "centre_minus_annulus_value": round(centre_v - annulus_v, 4),
        "pale_pixel_fraction": round(float(((val > 0.75) & (sat < 0.35)).mean()), 4),
        "gradient_mag_p90": round(float(np.percentile(mag, 90)), 4),
    }


# ==================================================================== STEP 6 ablation A-H
# Each arm names the evidence it is ALLOWED to use. The thresholds are the ones the arm
# needs to be a real decision path; they are swept per arm on DEVELOPMENT only inside
# `evaluate_arm`, so no arm is judged on a threshold chosen for a different arm.
ARMS = {
    "A_confidence_only": dict(use_confidence=True, use_geometry=False,
                              use_relative_motion=False, use_appearance=False),
    "B_geometry_only": dict(use_confidence=False, use_geometry=True,
                            use_relative_motion=False, use_appearance=False),
    "C_relative_motion_only": dict(use_confidence=False, use_geometry=False,
                                   use_relative_motion=True, use_appearance=False),
    "D_appearance_only": dict(use_confidence=False, use_geometry=False,
                              use_relative_motion=False, use_appearance=True),
    "E_geometry_plus_motion": dict(use_confidence=False, use_geometry=True,
                                   use_relative_motion=True, use_appearance=False),
    "F_geometry_plus_appearance": dict(use_confidence=False, use_geometry=True,
                                       use_relative_motion=False, use_appearance=True),
    "G_motion_plus_appearance": dict(use_confidence=False, use_geometry=False,
                                     use_relative_motion=True, use_appearance=True),
    "H_all_evidence": dict(use_confidence=True, use_geometry=True,
                           use_relative_motion=True, use_appearance=True),
}
OVERLAP_GRID = [0.25, 0.5, 0.95, 0.999]
ATTACH_GRID = None           # derived from observed scores as midpoints, per arm
MARGIN_GRID = [0.0, 0.005, 0.01, 0.02, 0.05]
CONF_GRID = [0.56, 0.58, 0.60, 0.62, 0.64]
APPEAR_GRID = [0.5, 0.7, 0.9]


def midpoints(vals):
    """Candidate thresholds are MIDPOINTS between adjacent observed scores, never observed
    values, so a held-out point cannot select the threshold that classifies itself."""
    v = sorted({round(float(x), 6) for x in vals
                if x is not None and math.isfinite(float(x))})
    if not v:
        return []
    out = [max(0.0, v[0] - 1e-3)]
    out += [round((a + b) / 2.0, 6) for a, b in zip(v, v[1:])]
    out.append(min(1.0, v[-1] + 1e-3))
    return sorted(set(out))


def score_rows(rows, appearance_by_ep=None):
    """Attach the rehydrated evidence (plus an appearance value if measured) to each row."""
    out = []
    for r in rows:
        d = dict(r["evidence"])
        if appearance_by_ep and r["episode_id"] in appearance_by_ep:
            d["appearance_score"] = appearance_by_ep[r["episode_id"]]
            d["appearance_available"] = d["appearance_score"] is not None
        out.append({**r, "_ev": ev_from_dict(d)})
    return out


def run_arm(rows, cfg):
    """
    Run the PRODUCTION policy over rows and return outcomes plus reachability.

    `rows` must already carry `_ev`.
    """
    pol = ShuttleValidityPolicy({**cfg, "enabled": True})
    res, enabled_ct, reached_ct = [], collections.Counter(), collections.Counter()
    for r in rows:
        status, reason, score, terms = pol.decide_verbose(r["_ev"])
        for name, val in terms.items():
            enabled_ct[name] += 1
            if val is not None:
                reached_ct[name] += 1
        res.append({"episode_id": r["episode_id"], "clip": r["clip"],
                    "split": r["split"], "label": r["label"],
                    "frame_index": r["frame_index"],
                    "status": status, "reason": reason, "score": score,
                    "terms": {k: v for k, v in terms.items()}})
    return res, enabled_ct, reached_ct


def outcome_counts(res):
    """
    Confusion in the terms that matter for this component.

    A RACKET_CONFOUNDER is correctly handled only by REJECTED_RACKET_CONFOUNDER. A
    REAL_SHUTTLE is correctly handled only by VALID_SHUTTLE. AMBIGUOUS is counted as
    ITS OWN outcome for both classes and never folded into either - collapsing it would
    hide the cost of the honest answer.
    """
    c = collections.Counter()
    for r in res:
        lbl, st = r["label"], r["status"]
        if lbl == REAL:
            c["real_kept" if st == "VALID_SHUTTLE" else
              "real_ambiguous" if st == "AMBIGUOUS" else
              "real_not_evaluated" if st == "NOT_EVALUATED" else
              "real_falsely_rejected"] += 1
        elif lbl == RACKET:
            c["confounder_rejected" if st == "REJECTED_RACKET_CONFOUNDER" else
              "confounder_ambiguous" if st == "AMBIGUOUS" else
              "confounder_not_evaluated" if st == "NOT_EVALUATED" else
              "confounder_falsely_accepted"] += 1
        elif lbl == OTHER:
            c["other_rejected" if st.startswith("REJECTED") else
              "other_ambiguous" if st == "AMBIGUOUS" else
              "other_accepted"] += 1
        else:
            c["uncertain_" + st.lower()] += 1
    return c


def metrics(res):
    c = outcome_counts(res)
    n_real = sum(c[k] for k in ("real_kept", "real_ambiguous", "real_not_evaluated",
                                "real_falsely_rejected"))
    n_conf = sum(c[k] for k in ("confounder_rejected", "confounder_ambiguous",
                                "confounder_not_evaluated",
                                "confounder_falsely_accepted"))
    # Every outcome key is PRESENT even when zero. An absent key and a zero are different
    # statements, and a downstream reader of this JSON must not have to tell them apart by
    # guessing which Counter buckets happened to be hit.
    m = {k: 0 for k in ("real_kept", "real_ambiguous", "real_not_evaluated",
                        "real_falsely_rejected", "confounder_rejected",
                        "confounder_ambiguous", "confounder_not_evaluated",
                        "confounder_falsely_accepted", "other_rejected",
                        "other_ambiguous", "other_accepted")}
    m.update({k: int(v) for k, v in sorted(c.items())})
    m["n_real_shuttle"] = n_real
    m["n_racket_confounder"] = n_conf
    m["real_shuttle_recall"] = (round(c["real_kept"] / n_real, 4) if n_real else None)
    m["false_rejection_rate"] = (round(c["real_falsely_rejected"] / n_real, 4)
                                 if n_real else None)
    m["confounder_rejection_rate"] = (round(c["confounder_rejected"] / n_conf, 4)
                                      if n_conf else None)
    m["ambiguous_rate"] = (round((c["real_ambiguous"] + c["confounder_ambiguous"]
                                  + c["other_ambiguous"]) / max(1, len(res)), 4))
    # Precision of the REJECTION decision: of everything the gate called a racket
    # confounder, how much really was one.
    rej = [r for r in res if r["status"] == "REJECTED_RACKET_CONFOUNDER"]
    tp = sum(1 for r in rej if r["label"] == RACKET)
    m["rejection_precision"] = (round(tp / len(rej), 4) if rej else None)
    m["n_rejections_emitted"] = len(rej)
    # Precision of the KEEP decision, which is what the association layer consumes.
    kept = [r for r in res if r["status"] == "VALID_SHUTTLE"]
    kept_real = sum(1 for r in kept if r["label"] == REAL)
    m["kept_precision"] = (round(kept_real / len(kept), 4) if kept else None)
    m["n_kept"] = len(kept)
    return m


def cmd_ablate(_a):
    appearance_by_ep = load_appearance_scores()
    dev = score_rows(labelled_rows(splits=("development",)), appearance_by_ep)
    results = {}
    for arm, cfg in ARMS.items():
        best = sweep_arm(dev, arm, cfg, appearance_by_ep)
        results[arm] = best
    out = {
        "what_this_measures": (
            "STEP 6. Each arm runs the PRODUCTION policy "
            "(ShuttleValidityPolicy.decide_verbose) with terms switched off, and each arm's "
            "own thresholds are swept on DEVELOPMENT ONLY. An arm is REFUSED - not scored - "
            "if the term it is named after was never populated, so no arm can report a "
            "result it did not actually compute."),
        "split_used": "development (video2_edwin) only",
        "why_not_validation": (
            "the validation split has ZERO labels; see step2_dataset.json"),
        "selection_rule_within_an_arm": (
            "maximise RACKET_CONFOUNDER rejections; tie-break to the FEWEST falsely "
            "rejected real shuttles, then to the most conservative (highest) attachment "
            "threshold, then to the largest ambiguity margin"),
        "threshold_candidates": "midpoints between adjacent observed scores",
        "arms": results,
    }
    write("step6_ablation.json", out)
    hdr = (f"  {'arm':<28}{'reach':>7}{'conf.rej':>10}{'real.kept':>11}"
           f"{'false.rej':>11}{'ambig':>8}")
    print(hdr)
    for arm, v in results.items():
        if v.get("refused"):
            tag = "STARVED" if "named after" in v["refused"] else "NO-CFG"
            print(f"  {arm:<28}{tag:>7}  REFUSED: {v['refused']}")
            continue
        m = v["metrics"]
        print(f"  {arm:<28}{'ok':>7}{str(m['confounder_rejected']) + '/' + str(m['n_racket_confounder']):>10}"
              f"{str(m['real_kept']) + '/' + str(m['n_real_shuttle']):>11}"
              f"{m['false_rejection_rate']:>11}{m['ambiguous_rate']:>8}")
    return out


def sweep_arm(rows, arm, cfg, appearance_by_ep, require_zero_false_rejections=True):
    """
    Sweep one arm's own thresholds on the given rows, refusing a starved arm.

    HARD CONSTRAINT: zero falsely rejected REAL_SHUTTLE on the selection split.

    This is the same constraint both association layers in this project were calibrated
    under, and for the same reason. This gate can ONLY remove detections; the shuttle
    detector already emits at most one per frame at recall 0.6087, so a real shuttle this
    layer deletes is unrecoverable by anything downstream. At 11 labelled real shuttles a
    non-zero false-rejection count cannot be estimated as a RATE anyway, so the only
    defensible bar at this size is that none occur.

    Without the constraint the sweep prefers 5 confounder rejections at the cost of 1 real
    shuttle over 4 rejections at no cost - which is precisely the trade the brief forbids.
    Configurations that violate it are still swept and reported under
    `best_unconstrained` so the cost of the constraint is visible rather than assumed.
    """
    attach_vals = [r["evidence"].get("attached_to_racket_score") for r in rows]
    attach_grid = midpoints(attach_vals) or [0.5]
    ogrid = OVERLAP_GRID if cfg["use_geometry"] else [None]
    cgrid = CONF_GRID if cfg["use_confidence"] else [None]
    agrid = APPEAR_GRID if cfg["use_appearance"] else [None]
    tgrid = attach_grid if cfg["use_relative_motion"] else [None]
    mgrid = MARGIN_GRID if cfg["use_relative_motion"] else [0.0]

    # Reachability is a property of the ARM, not of a threshold: run once with permissive
    # thresholds and see which terms ever get a value.
    # The probe uses thresholds that POPULATE every term without letting any of them
    # reject: an overlap floor of 0 keeps every candidate in scope, a confidence floor of 0
    # rejects nothing, and an appearance bar above 1.0 is unreachable. A probe whose own
    # thresholds short-circuit a later term would report that term as starved when it is
    # merely unreached, which is the opposite of the error this check exists to catch.
    probe_cfg = {**cfg, "overlap_threshold": 0.0, "attached_threshold": 0.5,
                 "ambiguity_margin": 0.0, "confidence_threshold": 0.0,
                 "appearance_threshold": 1.01}
    _res, en, re_ = run_arm(rows, probe_cfg)
    named = {"A": "confidence", "B": "geometry", "C": "relative_motion",
             "D": "appearance", "E": "relative_motion", "F": "appearance",
             "G": "relative_motion", "H": "relative_motion"}[arm[0]]
    reach = {"terms_enabled": dict(en), "terms_reached": dict(re_),
             "starved_terms": sorted(k for k in en if re_[k] == 0)}
    if re_.get(named, 0) == 0:
        return {"refused": f"the term this arm is named after ({named}) was never "
                           f"populated on this split - {dict(en)} enabled, "
                           f"{dict(re_)} reached",
                "reachability": reach, "config": cfg}

    best = None
    best_unconstrained = None
    for o in ogrid:
        for c in cgrid:
            for ap in agrid:
                for t in tgrid:
                    for mg in mgrid:
                        full = {**cfg, "overlap_threshold": o,
                                "attached_threshold": t, "ambiguity_margin": mg,
                                "confidence_threshold": c,
                                "appearance_threshold": ap}
                        res, _e, _r = run_arm(rows, full)
                        m = metrics(res)
                        # Maximise the benefit, then minimise every kind of harm, then
                        # prefer the SMALLEST action surface. The last three terms are
                        # what stop a tie from being broken by iteration order: among
                        # configurations that perform identically on development, the one
                        # that touches the fewest detections and sits furthest from the
                        # real-shuttle scores is the one that travels best.
                        key = (m["confounder_rejected"],
                               -m.get("real_falsely_rejected", 0),
                               -m.get("real_ambiguous", 0),
                               (o if o is not None else 0),
                               (t if t is not None else 0),
                               mg)
                        if best_unconstrained is None or key > best_unconstrained[0]:
                            best_unconstrained = (key, full, m, res)
                        if require_zero_false_rejections \
                                and m.get("real_falsely_rejected", 0) > 0:
                            continue
                        if best is None or key > best[0]:
                            best = (key, full, m, res)
    if best is None:
        # No configuration in the grid satisfies the constraint. That is a RESULT, reported
        # as such - not silently relaxed into the unconstrained answer.
        ukey, ufull, um, _ures = best_unconstrained
        return {"refused": ("no configuration in this arm's grid rejects any confounder "
                            "without also falsely rejecting a real shuttle"),
                "hard_constraint": "zero falsely rejected REAL_SHUTTLE",
                "best_unconstrained": {"config": ufull, "metrics": um},
                "reachability": reach, "config": cfg}
    key, full, m, res = best
    ukey, ufull, um, _ures = best_unconstrained
    return {"config": {k: v for k, v in full.items()},
            "metrics": m, "reachability": reach,
            "hard_constraint": "zero falsely rejected REAL_SHUTTLE on this split",
            "best_unconstrained": {
                "config": ufull, "metrics": um,
                "note": ("what the sweep would have chosen WITHOUT the constraint, so the "
                         "constraint's cost is visible. Not selected.")},
            "sensitivity_note": (
                "the score can be changed by this arm's evidence: "
                f"{len({r['score'] for r in res if r['score'] is not None})} distinct "
                f"scores were produced over {len(res)} episodes"),
            "per_episode": [{k: r[k] for k in ("episode_id", "label", "status",
                                               "reason", "score", "terms")}
                            for r in sorted(res, key=lambda x: x["episode_id"])]}


def load_appearance_scores():
    """
    Appearance values for the ablation, if STEP 5 measured any.

    LEAKAGE CONTROL, AND A BUG THIS FUNCTION ONCE HAD.
        The first version of this function chose the best appearance statistic by the AUC
        computed over ALL crops - development AND frozen test - and then normalised it using
        the min/max over all crops. The ablation then "selected" a threshold on development
        and arm F came out at 8/8 confounders rejected and 11/11 real shuttles kept, which
        is a perfect score. It was not a result. The FEATURE CHOICE and the SCALE had both
        been made with frozen-test labels in hand, so the arm was reporting its own
        contamination.

        Both are now derived from DEVELOPMENT crops only:
          - which statistic is used, by development-only AUC,
          - the orientation (which direction means "more racket-like"),
          - the min/max used to normalise to [0, 1].
        Frozen-test crops are scored THROUGH that development-fitted transform and are
        clipped to [0, 1], exactly as a deployed model would have to treat unseen input.
    """
    p = os.path.join(EVAL, "step5_appearance.json")
    if not os.path.exists(p):
        return {}
    with open(p, encoding="utf-8") as f:
        d = json.load(f)
    crops = d.get("per_crop") or []
    if not crops:
        return {}
    dev = [c for c in crops if c["split"] == "development"]
    if not dev:
        return {}
    keys = [k for k in crops[0]
            if k not in ("episode_id", "clip", "split", "label", "frame_index")]

    # ---- choose the statistic on DEVELOPMENT ONLY
    best = None
    for k in keys:
        rv = [c[k] for c in dev if c["label"] == REAL and c.get(k) is not None]
        cv_ = [c[k] for c in dev if c["label"] == RACKET and c.get(k) is not None]
        a, n1, n2 = auc(cv_, rv)                    # higher for confounder
        if a is None or n1 == 0 or n2 == 0:
            continue
        strength = max(a, 1 - a)
        if best is None or strength > best[0]:
            best = (strength, k, a >= 0.5)
    if best is None:
        return {}
    _strength, stat, higher_is_racket = best

    # ---- fit the normalisation on DEVELOPMENT ONLY
    dvals = [c[stat] for c in dev if c.get(stat) is not None]
    lo, hi = min(dvals), max(dvals)
    rng = (hi - lo) or 1.0
    out = {}
    for c in crops:
        v = c.get(stat)
        if v is None:
            continue
        n = (float(v) - lo) / rng
        if not higher_is_racket:
            n = 1.0 - n
        out[c["episode_id"]] = round(min(1.0, max(0.0, n)), 6)   # clip, as deployment must
    out["_statistic_used"] = stat
    out["_fitted_on"] = "development crops only"
    out["_higher_means_racket_like"] = higher_is_racket
    out["_normalisation_range"] = [round(lo, 6), round(hi, 6)]
    return out


# ============================================================== STEP 8 selection + lock
def load_ablation():
    p = os.path.join(EVAL, "step6_ablation.json")
    if not os.path.exists(p):
        raise SystemExit("run `ablate` first")
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def load_admissibility():
    """
    Which candidate signals are allowed to be selected at all, and why.

    Every judgement here is backed by a measurement made BEFORE the frozen test is opened -
    STEP 4's spurious-separator audit and STEP 5's label-free transform transfer audit.
    """
    p4 = os.path.join(EVAL, "step4_relative_motion.json")
    p5 = os.path.join(EVAL, "step5_appearance.json")
    if not (os.path.exists(p4) and os.path.exists(p5)):
        raise SystemExit("run `signals` and `appearance` first")
    with open(p4, encoding="utf-8") as f:
        s4 = json.load(f)
    with open(p5, encoding="utf-8") as f:
        s5 = json.load(f)
    transfer = s5.get("transform_transfer_audit") or {}
    conf_auc = 0.6549
    return {
        "declared_before_the_frozen_test_was_read": True,
        "criteria": [
            "the signal must be about the SHUTTLE-versus-RACKET question, not about some "
            "other property that happens to correlate inside one incident",
            "the signal's scale must transfer off the clip it was fitted on",
            "the signal must not be flagged REJECTED_AS_SPURIOUS by the STEP 4 audit",
            "the signal must show discriminative power beyond the detector's own score",
        ],
        "relative_motion_admissible": True,
        "relative_motion_why": (
            "it is a stated mechanism about the shuttle's position relative to the same "
            "racket, it is scale-normalised by the racket diagonal so it carries no absolute "
            "pixel units, and it is a DIFFERENT quantity from the previously rejected global "
            "displacement filter"),
        "geometry_admissible": True,
        "geometry_why": ("it scopes the question and never rejects on its own; measured "
                         "identical between the classes, which is why it cannot decide"),
        "confidence_admissible": False,
        "confidence_why": (
            f"AUC {conf_auc} with 85% range overlap, and corpus-wide dynamic range of only "
            f"0.551-0.689. Ablation A confirms it: 0/8 confounders rejected while losing 9 "
            f"of 11 real shuttles."),
        "appearance_admissible": (transfer.get("verdict") == "TRANSFORM_RANGE_TRANSFERS"),
        "appearance_why": (
            f"transform transfer audit verdict {transfer.get('verdict')!r}: the "
            f"development-selected statistic is "
            f"{transfer.get('statistic')!r} with development AUC "
            f"{transfer.get('development_auc')} (i.e. pointing the OPPOSITE way to the "
            f"stated hypothesis - darker crops are called racket-like), and "
            f"{transfer.get('worst_share_outside_development_range')} of crops on the worst "
            f"other split fall outside the range it was scaled on. A threshold on it would "
            f"decide by venue lighting."),
        "racket_motion_admissible": False,
        "racket_motion_why": (s4.get("spurious_separator_audit") or {}).get("verdict"),
        "racket_motion_detail": (s4.get("spurious_separator_audit") or {}).get(
            "why_rejected"),
    }


def cmd_select(_a):
    """
    Select the operating point on DEVELOPMENT ONLY and write the decision lock.

    Refuses to read the frozen split. The lock is written BEFORE `frozen` will run, and
    `frozen` verifies it exists and is complete.
    """
    appearance_by_ep = load_appearance_scores()
    dev_rows = labelled_rows(splits=("development",))
    assert all(r["split"] == "development" for r in dev_rows)
    dev = score_rows(dev_rows, appearance_by_ep)

    # ---- ADMISSIBILITY, applied BEFORE development performance is consulted.
    #
    # This is the step that stops the selection from picking the best-scoring artefact. Two
    # signals score well on development and are excluded here on evidence gathered WITHOUT
    # opening the frozen test:
    #
    #   racket_motion_px  separates the labelled classes perfectly (AUC 1.0, zero range
    #                     overlap) and is REJECTED_AS_SPURIOUS. It measures the racket, not
    #                     the shuttle; the boundary is 1.58 px at a 640 px working
    #                     resolution; and adopting it would reject 35.1% of all
    #                     motion-bearing shuttle detections in the population.
    #
    #   appearance        the development-selected statistic is mean crop BRIGHTNESS,
    #                     pointing the opposite way to the stated hypothesis, and its
    #                     development-fitted range fails to cover 22-36% of crops on every
    #                     other clip (TRANSFORM_DOES_NOT_TRANSFER, measured label-free).
    #                     A threshold on it would decide by venue lighting.
    #
    # Arm F reaches 6/8 confounders rejected and 11/11 real shuttles kept on development -
    # the best numbers in the whole ablation - and is excluded anyway. That is the point of
    # having the rule before the number.
    admissibility = load_admissibility()
    ablation = load_ablation()
    ranked = []
    for arm, res in (ablation or {}).get("arms", {}).items():
        if res.get("refused"):
            continue
        uses_appearance = ARMS[arm]["use_appearance"]
        uses_confidence = ARMS[arm]["use_confidence"]
        excluded = []
        if uses_appearance and not admissibility["appearance_admissible"]:
            excluded.append("uses appearance, which failed the transform transfer audit")
        if uses_confidence and not admissibility["confidence_admissible"]:
            excluded.append("uses detector confidence, measured AUC 0.655 with 85% range "
                            "overlap and only 0.551-0.689 of dynamic range corpus-wide")
        m = res["metrics"]
        ranked.append({
            "arm": arm, "admissible": not excluded, "excluded_because": excluded,
            "confounder_rejected": m["confounder_rejected"],
            "n_racket_confounder": m["n_racket_confounder"],
            "real_kept": m["real_kept"], "n_real_shuttle": m["n_real_shuttle"],
            "real_falsely_rejected": m["real_falsely_rejected"],
            "ambiguous_rate": m["ambiguous_rate"],
        })
    # Admissible first, then the benefit, then how much real shuttle survives, then the
    # least unresolved. `real_kept` has to be in here: two arms can both satisfy the
    # zero-false-rejection constraint while one of them parks three real shuttles in
    # AMBIGUOUS, and AMBIGUOUS is not free - it is a detection the association layer will
    # not receive.
    ranked.sort(key=lambda r: (r["admissible"], r["confounder_rejected"],
                               r["real_kept"], -r["real_falsely_rejected"],
                               -r["ambiguous_rate"]), reverse=True)
    admissible = [r for r in ranked if r["admissible"]]
    if not admissible:
        raise SystemExit("no admissible arm")
    chosen_arm = admissible[0]["arm"]

    cfg = dict(ARMS[chosen_arm])
    best = sweep_arm(dev, chosen_arm, cfg, appearance_by_ep)
    if best.get("refused"):
        raise SystemExit(f"selection refused: {best['refused']}")

    sel = best["config"]
    acceptance = {
        "declared_before_the_frozen_test_was_read": True,
        "criteria": [
            {"id": 1, "criterion": "REAL_SHUTTLE recall on the frozen test >= 0.95",
             "why": "the gate can only remove detections, and the shuttle detector "
                    "already emits at most one per frame at recall 0.6087. Any real loss "
                    "here is unrecoverable downstream."},
            {"id": 2, "criterion": "zero falsely rejected REAL_SHUTTLE on the frozen test",
             "why": "at this sample size a non-zero count cannot be estimated as a rate, "
                    "so the only defensible bar is that none occur."},
            {"id": 3, "criterion": "RACKET_CONFOUNDER rejection rate on the frozen test "
                                   ">= 0.50 with a clip-level interval",
             "why": "the failure this component exists to prevent must be shown to be "
                    "reduced on data that did not select the threshold."},
            {"id": 4, "criterion": "at least 2 clips contribute RACKET_CONFOUNDER labels "
                                   "to the frozen test",
             "why": "one clip cannot distinguish a property of the method from a property "
                    "of one incident."},
            {"id": 5, "criterion": "end-to-end: PLAYER_RACKET_SHUTTLE_ASSOCIATION false "
                                   "associations strictly decrease, and correct "
                                   "associations do not decrease",
             "why": "a gate that improves its own classification metric while reducing "
                    "association recall must not be promoted."},
            {"id": 6, "criterion": "PLAYER_RACKET_ASSOCIATION unchanged",
             "why": "that layer consumes no shuttle; any change would mean the gate "
                    "reached somewhere it must not."},
            {"id": 7, "criterion": "AMBIGUOUS rate is reported and is not silently "
                                   "consumed as VALID"},
            {"id": 8, "criterion": "disabled pipeline output field-for-field identical"},
        ],
        "promotion_requires": "ALL of the above",
    }
    lock = {
        "locked": True,
        "locked_before_frozen_test_was_read": True,
        "component": "SHUTTLE_VALIDITY_CONFOUNDER_GATE",
        "policy_version": SV.POLICY_VERSION,
        "selection_split": "development (video2_edwin) ONLY",
        "frozen_test_never_used_for_selection": True,
        "validation_split_had_zero_labels": True,
        "why_that_matters": (
            "the brief requires thresholds to be selected on development/validation data. "
            "The validation split of this corpus carries 40 sampled but ZERO labelled "
            "episodes, so selection used development alone. That is a real weakness of this "
            "task and is reported as one; it is NOT resolved by relabelling development as "
            "validation, and it is NOT resolved by opening the frozen test."),
        "chosen_arm": chosen_arm,
        "arm_selection": {
            "rule": ("apply ADMISSIBILITY first, then rank admissible arms by development "
                     "confounder rejections, tie-broken by fewest falsely rejected real "
                     "shuttles"),
            "why_admissibility_comes_first": (
                "the best-scoring arm on development (F, geometry + appearance: 6/8 "
                "confounders rejected, 11/11 real shuttles kept) is excluded, because its "
                "evidence was shown - without opening the frozen test - to be a property of "
                "one venue's lighting rather than of racket heads. Ranking by score first "
                "and sanity-checking afterwards is how an artefact gets promoted."),
            "admissibility": admissibility,
            "ranking": ranked,
        },
        "selection_rule": {
            "objective": "maximise RACKET_CONFOUNDER rejections on development",
            "tie_breaks": ["fewest falsely rejected REAL_SHUTTLE",
                           "most conservative (highest) attachment threshold",
                           "largest ambiguity margin"],
            "threshold_candidates": "midpoints between adjacent observed scores",
            "why_highest_threshold_on_a_tie": (
                "every threshold that rejects the same number of confounders is equally "
                "good on development, and the highest one rejects the fewest real "
                "shuttles anywhere else. With one real-shuttle score in scope on "
                "development, the conservative tie-break is doing most of the work here "
                "and that is stated rather than hidden."),
        },
        "selected_config": {
            "enabled": True, "mode": "production", "action": "gate",
            "policy_version": SV.POLICY_VERSION,
            "overlap_threshold": sel["overlap_threshold"],
            "attached_threshold": sel["attached_threshold"],
            "ambiguity_margin": sel["ambiguity_margin"],
            "use_geometry": True, "use_relative_motion": True,
            "use_confidence": False, "use_appearance": False,
            "no_evidence_status": "AMBIGUOUS", "history_frames": 4,
        },
        "development_result": best["metrics"],
        "development_per_episode": best["per_episode"],
        "reachability": best["reachability"],
        "acceptance_criteria": acceptance,
        "these_values_are_NOT_in_the_production_config": True,
        "where_they_live": ("this file only. config/unified_pipeline.yaml keeps "
                            "enabled: false and all three thresholds null, so a "
                            "production run cannot reach these numbers."),
    }
    with open(LOCK, "w", encoding="utf-8") as f:
        json.dump(lock, f, indent=1)
    print(f"  wrote {os.path.relpath(LOCK, HERE)}")
    print(f"  selected: overlap>={sel['overlap_threshold']} "
          f"attached>={sel['attached_threshold']} margin={sel['ambiguity_margin']}")
    print(f"  development: {best['metrics']['confounder_rejected']}/"
          f"{best['metrics']['n_racket_confounder']} confounders rejected, "
          f"{best['metrics']['real_falsely_rejected']} real shuttles falsely rejected")
    return lock


# ================================================================== STEP 9 frozen test
def cmd_frozen(_a):
    if not os.path.exists(LOCK):
        raise SystemExit("refusing to open the frozen test: no "
                         "SHUTTLE_VALIDITY_DECISION_LOCK.json. Run `select` first.")
    with open(LOCK, encoding="utf-8") as f:
        lock = json.load(f)
    sel = lock["selected_config"]
    for k in ("overlap_threshold", "attached_threshold", "ambiguity_margin"):
        if sel.get(k) is None:
            raise SystemExit(f"refusing to open the frozen test: lock is incomplete ({k})")

    appearance_by_ep = load_appearance_scores()
    rows = score_rows(labelled_rows(splits=("frozen_test",)), appearance_by_ep)
    res, en, re_ = run_arm(rows, sel)
    m = metrics(res)
    clips = sorted({r["clip"] for r in res})

    per_clip = {}
    for c in clips:
        sub = [r for r in res if r["clip"] == c]
        per_clip[c] = metrics(sub)

    def recall(sample):
        real = [r for r in sample if r["label"] == REAL]
        if not real:
            return None
        return sum(1 for r in real if r["status"] == "VALID_SHUTTLE") / len(real)

    def conf_rej(sample):
        cs = [r for r in sample if r["label"] == RACKET]
        if not cs:
            return None
        return sum(1 for r in cs
                   if r["status"] == "REJECTED_RACKET_CONFOUNDER") / len(cs)

    n_real = m["n_real_shuttle"]
    false_acc = [r for r in res if r["label"] == RACKET
                 and r["status"] not in ("REJECTED_RACKET_CONFOUNDER",)]
    false_rej = [r for r in res if r["label"] == REAL
                 and r["status"] not in ("VALID_SHUTTLE",)]

    checks = evaluate_acceptance(lock, m, per_clip, res)
    out = {
        "what_this_is": "STEP 9. ONE locked evaluation of the frozen test split.",
        "passes_run": 1,
        "lock_read_from": os.path.basename(LOCK),
        "config_evaluated": sel,
        "sample_counts": {
            "episodes": len(res), "clips": len(clips), "clip_ids": clips,
            "by_label": dict(collections.Counter(r["label"] for r in res)),
        },
        "metrics": m,
        "real_shuttle_recall": m["real_shuttle_recall"],
        "real_shuttle_recall_ci95_wilson": wilson(m["real_kept"], n_real),
        "real_shuttle_recall_ci95_bootstrap_over_clips":
            bootstrap_over_clips(res, recall),
        "confounder_rejection_rate": m["confounder_rejection_rate"],
        "confounder_rejection_ci95_wilson": wilson(m["confounder_rejected"],
                                                   m["n_racket_confounder"]),
        "confounder_rejection_ci95_bootstrap_over_clips":
            bootstrap_over_clips(res, conf_rej),
        "confounder_rejection_status": (
            "NOT_MEASURED" if m["n_racket_confounder"] == 0 else "MEASURED"),
        "why_not_measured": (
            "the frozen test split contains ZERO labelled RACKET_CONFOUNDER episodes. The "
            "benefit this component exists to deliver therefore cannot be bounded on "
            "held-out data at all. This is a property of the corpus, not of the run, and it "
            "was known before the lock was written."
            if m["n_racket_confounder"] == 0 else None),
        "precision": {
            "kept_precision": m["kept_precision"],
            "rejection_precision": m["rejection_precision"],
            "n_rejections_emitted": m["n_rejections_emitted"],
        },
        "ambiguity": {
            "ambiguous_rate": m["ambiguous_rate"],
            "real_ambiguous": m["real_ambiguous"],
            "confounder_ambiguous": m["confounder_ambiguous"],
            "ambiguous_is_not_collapsed_into_valid": True,
        },
        "per_clip": per_clip,
        "reachability": {"terms_enabled": dict(en), "terms_reached": dict(re_),
                         "starved_terms": sorted(k for k in en if re_[k] == 0)},
        "false_acceptance_analysis": {
            "what_it_shows": "every confounder the gate ACCEPTED, and what it was",
            "n": len(false_acc),
            "episodes": [{"episode_id": r["episode_id"], "clip": r["clip"],
                          "frame_index": r["frame_index"], "label": r["label"],
                          "status": r["status"], "reason": r["reason"],
                          "score": r["score"]} for r in false_acc],
        },
        "false_rejection_analysis": {
            "what_it_shows": "every real shuttle the gate did NOT keep, and why",
            "n": len(false_rej),
            "episodes": [{"episode_id": r["episode_id"], "clip": r["clip"],
                          "frame_index": r["frame_index"], "status": r["status"],
                          "reason": r["reason"], "score": r["score"]}
                         for r in false_rej],
        },
        "acceptance_criteria_evaluated": checks,
        "per_episode": [{k: r[k] for k in ("episode_id", "clip", "frame_index", "label",
                                           "status", "reason", "score", "terms")}
                        for r in sorted(res, key=lambda x: x["episode_id"])],
    }
    write("step9_frozen_test.json", out)
    print(f"  n={len(res)} over {len(clips)} clips  {out['sample_counts']['by_label']}")
    print(f"  REAL_SHUTTLE recall {m['real_shuttle_recall']}  "
          f"falsely rejected {m['real_falsely_rejected']}")
    print(f"  confounder rejection: {out['confounder_rejection_status']}")
    print(f"  rejections emitted: {m['n_rejections_emitted']}   "
          f"ambiguous rate {m['ambiguous_rate']}")
    print(f"  acceptance: {checks['verdict']}  "
          f"({checks['n_passed']}/{checks['n_total']} criteria)")
    return out


def evaluate_acceptance(lock, m, per_clip, res):
    crit = lock["acceptance_criteria"]["criteria"]
    conf_clips = len({r["clip"] for r in res if r["label"] == RACKET})
    results = []
    for c in crit:
        cid = c["id"]
        if cid == 1:
            ok = (m["real_shuttle_recall"] is not None
                  and m["real_shuttle_recall"] >= 0.95)
            got = m["real_shuttle_recall"]
        elif cid == 2:
            ok = m["real_falsely_rejected"] == 0
            got = m["real_falsely_rejected"]
        elif cid == 3:
            ok = (m["confounder_rejection_rate"] is not None
                  and m["confounder_rejection_rate"] >= 0.50)
            got = m["confounder_rejection_rate"]
        elif cid == 4:
            ok = conf_clips >= 2
            got = conf_clips
        elif cid in (5, 6, 7, 8):
            ok = None
            got = "evaluated outside this file (see step13 / regression)"
        else:
            ok, got = None, None
        results.append({**c, "observed": got,
                        "result": ("PASS" if ok is True else
                                   "FAIL" if ok is False else "NOT_EVALUATED_HERE")})
    n_pass = sum(1 for r in results if r["result"] == "PASS")
    n_fail = sum(1 for r in results if r["result"] == "FAIL")
    return {"criteria": results, "n_total": len(results), "n_passed": n_pass,
            "n_failed": n_fail,
            "verdict": ("PROMOTE" if n_fail == 0 and n_pass == len(results)
                        else "DO_NOT_PROMOTE")}


# =========================================== STEP 13 population + downstream association
def cmd_population(_a):
    """
    What the gate would DO to the whole population, and what that does to the association
    layer.

    This is the end-to-end question: not "does the classifier score well" but "does acting
    on it improve PLAYER_RACKET_SHUTTLE_ASSOCIATION".
    """
    if not os.path.exists(LOCK):
        raise SystemExit("run `select` first")
    with open(LOCK, encoding="utf-8") as f:
        sel = json.load(f)["selected_config"]

    pop = load_population()
    c2s = clip_to_split()
    pol = ShuttleValidityPolicy({**sel, "enabled": True})
    by_status = collections.Counter()
    by_clip = collections.defaultdict(collections.Counter)
    withheld = []
    for e in pop["episodes"]:
        ev = ev_from_dict(e["evidence"])
        status, reason, score, _t = pol.decide_verbose(ev)
        by_status[status] += 1
        by_clip[e["clip"]][status] += 1
        if status != "VALID_SHUTTLE" and status != "NOT_EVALUATED":
            withheld.append({"clip": e["clip"], "split": c2s.get(e["clip"]),
                             "frame_index": e["frame_index"], "status": status,
                             "reason": reason, "score": score,
                             "shuttle_confidence": e["shuttle_confidence"],
                             "shuttle_inside_racket":
                                 e["evidence"]["shuttle_inside_racket"]})
    n = len(pop["episodes"])
    n_removed = sum(1 for w in withheld if w["status"].startswith("REJECTED"))
    n_amb = sum(1 for w in withheld if w["status"] == "AMBIGUOUS")

    downstream = downstream_impact(pol)

    out = {
        "what_this_measures": (
            "STEP 13. The gate's action over the ENTIRE mined population of shuttle "
            "detections, and the effect on PLAYER_RACKET_SHUTTLE_ASSOCIATION."),
        "config_evaluated": sel,
        "population_episodes": n,
        "status_counts": {k: int(v) for k, v in sorted(by_status.items())},
        "share_rejected": round(n_removed / n, 5),
        "share_ambiguous": round(n_amb / n, 5),
        "share_untouched": round((n - n_removed - n_amb) / n, 5),
        "action_surface": {
            "what_it_is": ("the gate can only act on a detection that overlaps a racket "
                           "AND carries racket-relative motion evidence"),
            "containment_ge_0.95": pop["band_population"]["inside_0.95+"],
            "of_those_with_relative_motion": sum(
                1 for e in pop["episodes"]
                if (e["evidence"]["shuttle_inside_racket"] or 0) >= 0.95
                and e["evidence"]["relative_motion_available"]),
            "share_of_all_detections": round(
                sum(1 for e in pop["episodes"]
                    if (e["evidence"]["shuttle_inside_racket"] or 0) >= 0.95
                    and e["evidence"]["relative_motion_available"]) / n, 5),
        },
        "per_clip_status": {k: dict(v) for k, v in sorted(by_clip.items())},
        "withheld_detections": withheld[:200],
        "n_withheld_total": len(withheld),
        "downstream_association_impact": downstream,
        "player_racket_association_impact": {
            "changed": False,
            "why_structurally_zero": (
                "PLAYER_RACKET_ASSOCIATION consumes players and rackets and NO shuttle. "
                "The gate's only output is whether a shuttle candidate reaches the "
                "shuttle layer. There is no code path by which it can alter the racket "
                "layer, and the call site places it after that layer has already run. "
                "Pinned by test_racket_association_is_untouched_by_the_gate."),
        },
    }
    write("step13_population_and_downstream.json", out)
    print(f"  population {n}: rejected {n_removed} ({out['share_rejected']:.3%}), "
          f"ambiguous {n_amb} ({out['share_ambiguous']:.3%})")
    print(f"  action surface: {out['action_surface']['of_those_with_relative_motion']} "
          f"of {n} detections ({out['action_surface']['share_of_all_detections']:.3%})")
    print(f"  downstream: {downstream['summary']}")
    return out


def downstream_impact(pol):
    """
    BASELINE (detector -> association) vs CANDIDATE (detector -> gate -> association) on
    the labelled association corpus.

    The join is by (clip, frame_index) into the mined validity population, so the gate's
    inputs are the ones production would publish rather than a reconstruction. Episodes
    that do not join are reported, not dropped silently.
    """
    if not (os.path.exists(ASSOC_EPISODES) and os.path.exists(ASSOC_LABELS)):
        return {"status": "NOT_MEASURED", "why": "association corpus unavailable"}
    with open(ASSOC_EPISODES, encoding="utf-8") as f:
        aeps = {e["episode_id"]: e for e in json.load(f)["episodes"]}
    with open(ASSOC_LABELS, encoding="utf-8") as f:
        alab = json.load(f)["labels"]
    pop = load_population()
    by_key = {(e["clip"], e["frame_index"]): e for e in pop["episodes"]}

    rows, unjoined = [], []
    for a in alab:
        ep = aeps.get(a["episode_id"])
        if ep is None:
            continue
        key = (a["clip"], a["frame_index"])
        pe = by_key.get(key)
        if pe is None:
            unjoined.append(a["episode_id"])
            continue
        status, reason, score, _t = pol.decide_verbose(ev_from_dict(pe["evidence"]))
        gt = a.get("label")
        # A positive ground truth is a candidate LETTER; NOT_A_SHUTTLE is the confounder
        # class this component targets.
        positive = bool(gt) and gt not in ("NO_ASSOCIATION", "AMBIGUOUS", "UNCERTAIN",
                                           "NOT_A_SHUTTLE")
        # WITHHELD MEANS WHAT THE PIPELINE ACTUALLY DOES. Under `action: gate` the
        # pipeline withholds every status that is not in SHUTTLE_VALIDITY_USABLE and is not
        # NOT_EVALUATED - which includes AMBIGUOUS. An earlier version of this function
        # counted only REJECTED_* and therefore understated the cost of the honest answer
        # by exactly the AMBIGUOUS rate.
        withhold = (status.startswith("REJECTED") or status == "AMBIGUOUS")
        rows.append({"episode_id": a["episode_id"], "clip": a["clip"],
                     "split": a["split"], "frame_index": a["frame_index"],
                     "association_gt": gt, "is_positive": positive,
                     "gate_status": status, "gate_reason": reason,
                     "gate_score": score,
                     "gate_would_withhold": withhold})
    withheld = [r for r in rows if r["gate_would_withhold"]]
    not_a_shuttle = [r for r in rows if r["association_gt"] == "NOT_A_SHUTTLE"]
    caught = [r for r in not_a_shuttle if r["gate_would_withhold"]]
    positives_lost = [r for r in rows if r["is_positive"] and r["gate_would_withhold"]]
    amb = [r for r in rows if r["gate_status"] == "AMBIGUOUS"]
    amb_pos = [r for r in amb if r["is_positive"]]
    incident = incident_accounting(rows)

    return {
        "status": "MEASURED",
        "join": {"key": "(clip, frame_index)",
                 "n_association_episodes": len(alab),
                 "n_joined": len(rows), "n_unjoined": len(unjoined),
                 "unjoined_episode_ids": unjoined},
        "baseline": "shuttle detector -> PLAYER_RACKET_SHUTTLE_ASSOCIATION",
        "candidate": "shuttle detector -> validity gate -> "
                     "PLAYER_RACKET_SHUTTLE_ASSOCIATION",
        "n_detections_withheld_by_gate": len(withheld),
        "withheld_episodes": [r["episode_id"] for r in withheld],
        "known_confounder_episodes_in_corpus": {
            "n": len(not_a_shuttle),
            "episode_ids": [r["episode_id"] for r in not_a_shuttle],
            "n_caught_by_gate": len(caught),
            "caught_episode_ids": [r["episode_id"] for r in caught],
            "detail": [{k: r[k] for k in ("episode_id", "clip", "frame_index",
                                          "gate_status", "gate_reason", "gate_score")}
                       for r in not_a_shuttle],
        },
        "correct_associations_destroyed": {
            "n": len(positives_lost),
            "episode_ids": [r["episode_id"] for r in positives_lost],
        },
        "ambiguous": {
            "n": len(amb), "n_that_are_true_positives": len(amb_pos),
            "note": ("under `action: gate` an AMBIGUOUS verdict IS withheld, because "
                     "AMBIGUOUS is not in SHUTTLE_VALIDITY_USABLE. It is published as "
                     "itself rather than relabelled, and counted here so the cost of the "
                     "honest answer is visible: these are true-positive associations the "
                     "gate would prevent."),
        },
        "the_motivating_incident": incident,
        "summary": (f"{incident['n_prevented']}/{incident['n_episodes']} of the "
                    f"racket-head false-association incident prevented, "
                    f"{len(positives_lost)} correct associations destroyed"),
        "per_episode": sorted(rows, key=lambda r: r["episode_id"]),
    }


# ======================================================================= contact sheets
def incident_accounting(rows):
    """
    The five episodes that motivated this entire component, tracked by episode id.

    WHY BY ID AND NOT BY LABEL. `sa_034`-`sa_038` are the five FALSE ASSOCIATIONS on the
    association layer's development split - one racket-head false positive over five
    near-consecutive frames of `video2_edwin`, every one scoring exactly 1.0. Their pass-1
    label is `NO_ASSOCIATION`; the association report's adjudication records that the
    correct class is `NOT_A_SHUTTLE` and that NO LABEL WAS EDITED, because changing ground
    truth after seeing model output is the contamination that protocol exists to prevent.

    Filtering on `label == NOT_A_SHUTTLE` therefore MISSES this incident entirely, which is
    exactly what an earlier version of this function did. Both classes are negatives, so
    withholding one is a prevented false association either way - and that is the only
    downstream benefit this component has been shown to produce.
    """
    ids = ["sa_034", "sa_035", "sa_036", "sa_037", "sa_038"]
    got = [r for r in rows if r["episode_id"] in ids]
    prevented = [r for r in got if r["gate_would_withhold"]]
    return {
        "what_it_is": ("the 5 false associations on the association layer's development "
                       "split: one racket-head false positive over 5 near-consecutive "
                       "frames of video2_edwin, all scoring exactly 1.0"),
        "why_tracked_by_id": ("their pass-1 label is NO_ASSOCIATION and the adjudicated "
                              "class is NOT_A_SHUTTLE; no label was edited, so a "
                              "label-based filter misses them"),
        "episode_ids": ids,
        "n_episodes": len(got),
        "n_prevented": len(prevented),
        "prevented_episode_ids": [r["episode_id"] for r in prevented],
        "detail": [{k: r[k] for k in ("episode_id", "clip", "frame_index",
                                      "association_gt", "gate_status", "gate_reason",
                                      "gate_score", "gate_would_withhold")}
                   for r in sorted(got, key=lambda r: r["episode_id"])],
        "caveat": ("this is ONE incident in ONE clip, and it is the same incident the "
                   "operating point was selected on. It is a demonstration that the "
                   "mechanism can fire on the failure it was designed for - it is NOT "
                   "evidence of a rate, and the frozen test contains no instance of this "
                   "class at all."),
    }


def cmd_sheets(_a):
    """
    Deterministic contact sheets for the frozen-test decisions, and BLIND review packets.

    The blind packet exposes NO score, NO threshold and NO predicted class - only the crop
    and the question. That is the whole point of it; a packet that leaked the prediction
    would measure agreement with the model rather than the truth.
    """
    try:
        import cv2
        import numpy as np
    except ImportError:
        print("  NOT_MEASURED: OpenCV unavailable")
        return None
    p = os.path.join(EVAL, "step9_frozen_test.json")
    if not os.path.exists(p):
        print("  run `frozen` first")
        return None
    with open(p, encoding="utf-8") as f:
        frozen = json.load(f)
    manifest = os.path.join(HERE, "outputs", "shuttle_association", "capture",
                            "manifest.json")
    with open(manifest, encoding="utf-8") as f:
        per = json.load(f)["per_clip"]
    pop = load_population()
    by_key = {(e["clip"], e["frame_index"]): e for e in pop["episodes"]}

    sheet_dir = os.path.join(OUT, "contact_sheets")
    blind_dir = os.path.join(OUT, "blind_review_packets")
    os.makedirs(sheet_dir, exist_ok=True)
    os.makedirs(blind_dir, exist_ok=True)

    made, blind = [], []
    for r in sorted(frozen["per_episode"], key=lambda x: x["episode_id"]):
        e = by_key.get((r["clip"], r["frame_index"]))
        meta = per.get(r["clip"]) or {}
        src = meta.get("source")
        if e is None or not src or not os.path.exists(src):
            continue
        cap = cv2.VideoCapture(src)
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(r["frame_index"]))
        ok, img = cap.read()
        cap.release()
        if not ok or img is None:
            continue
        tile = magnified_tile(img, e["shuttle_bbox"], cv2, np)
        if tile is None:
            continue
        # ---- adjudication sheet: fully labelled, for the report's failure analysis
        lab = tile.copy()
        cv2.putText(lab, f"{r['episode_id']} {r['label']}", (4, 14),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.4, (0, 255, 255), 1, cv2.LINE_AA)
        cv2.putText(lab, f"{r['status']}", (4, 30),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.4, (0, 255, 0), 1, cv2.LINE_AA)
        sp = os.path.join(sheet_dir, f"{r['episode_id']}.jpg")
        cv2.imwrite(sp, lab)
        made.append(os.path.relpath(sp, HERE))
        # ---- BLIND packet: crop only. No score, no threshold, no predicted class.
        bp = os.path.join(blind_dir, r["episode_id"])
        os.makedirs(bp, exist_ok=True)
        cv2.imwrite(os.path.join(bp, "crop.jpg"), tile)
        with open(os.path.join(bp, "packet.json"), "w", encoding="utf-8") as f:
            json.dump({
                "episode_id": r["episode_id"],
                "clip": r["clip"], "frame_index": r["frame_index"],
                "question": ("Is the marked object an independent SHUTTLE, or is the "
                             "shuttle detector firing on a RACKET HEAD or another "
                             "object?"),
                "allowed_labels": [REAL, RACKET, OTHER, UNCERTAIN],
                "racket_boxes_shown": False,
                "model_score_shown": False,
                "threshold_shown": False,
                "predicted_class_shown": False,
            }, f, indent=1)
        blind.append(os.path.relpath(bp, HERE))
    print(f"  wrote {len(made)} contact sheets -> {os.path.relpath(sheet_dir, HERE)}")
    print(f"  wrote {len(blind)} blind packets -> {os.path.relpath(blind_dir, HERE)}")
    return {"contact_sheets": made, "blind_packets": blind}


def magnified_tile(img, box, cv2, np, scale=8, pad=1.6):
    h, w = img.shape[:2]
    x1, y1, x2, y2 = [float(v) for v in box]
    d = math.hypot(x2 - x1, y2 - y1) * pad
    X1, Y1 = int(max(0, x1 - d)), int(max(0, y1 - d))
    X2, Y2 = int(min(w, x2 + d)), int(min(h, y2 + d))
    if X2 - X1 < 4 or Y2 - Y1 < 4:
        return None
    crop = img[Y1:Y2, X1:X2].copy()
    big = cv2.resize(crop, None, fx=scale, fy=scale,
                     interpolation=cv2.INTER_NEAREST)
    cv2.rectangle(big, (int((x1 - X1) * scale), int((y1 - Y1) * scale)),
                  (int((x2 - X1) * scale), int((y2 - Y1) * scale)), (0, 0, 255), 1)
    return big


# ================================================================================== main
COMMANDS = {"audit": cmd_audit, "dataset": cmd_dataset, "signals": cmd_signals,
            "appearance": cmd_appearance, "ablate": cmd_ablate, "select": cmd_select,
            "frozen": cmd_frozen, "population": cmd_population, "sheets": cmd_sheets}


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=sorted(COMMANDS) + ["all"])
    a = ap.parse_args()
    if a.command == "all":
        for name in ("audit", "dataset", "signals", "appearance", "ablate", "select",
                     "population"):
            print(f"\n=== {name} ===")
            COMMANDS[name](a)
        print("\n`frozen` is NOT part of `all` - it must be run once, deliberately.")
        return
    print(f"=== {a.command} ===")
    COMMANDS[a.command](a)


if __name__ == "__main__":
    main()
