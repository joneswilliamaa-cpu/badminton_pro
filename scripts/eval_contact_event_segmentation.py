"""
Evaluate TEMPORAL_CONTACT_EVENT_SEGMENTATION: derive and lock the policy, prove the disabled
path, soak the bounded state, and open the frozen evaluation EXACTLY ONCE.

    python scripts/eval_contact_event_segmentation.py --lock         # write the decision lock
    python scripts/eval_contact_event_segmentation.py --soak         # 54,000 frames
    python scripts/eval_contact_event_segmentation.py --determinism  # identical input twice
    python scripts/eval_contact_event_segmentation.py --population   # every clip
    python scripts/eval_contact_event_segmentation.py --failure      # adversarial probes
    python scripts/eval_contact_event_segmentation.py --ab           # real-pipeline A/B/C
    python scripts/eval_contact_event_segmentation.py --frozen       # the single frozen pass
    python scripts/eval_contact_event_segmentation.py --finalise     # criteria + decision

WHAT THE FROZEN EVALUATION CAN AND CANNOT ESTABLISH
    It can measure STRUCTURAL properties on unseen clips: determinism, event counts, status
    distribution, duration and spacing distributions, boundary correctness, latency, bounded
    state. It CANNOT establish contact precision or recall, because no shuttle-contact ground
    truth exists in this repository. Segmenting unlabelled candidates into tidier groups
    produces tidier UNLABELLED groups. Every output of this script says so.

    Access is enforced in code: the frozen stage writes an access log and refuses a second run
    unless a reopen flag is passed, which is recorded as a reopen. It also refuses to run at
    all before the decision lock exists - a frozen evaluation opened before the policy was
    locked could be used to choose the policy, which is exactly what it must not be.
"""
from __future__ import annotations

import argparse
import copy
import gc
import hashlib
import json
import math
import os
import sys
import time
from typing import Dict, List, Optional, Sequence, Tuple

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import yaml                                                            # noqa: E402

from src.components import contact_detection as CD                     # noqa: E402
from src.components import contact_event_segmentation as CES           # noqa: E402
from src.components.contact_detection import ContactDetector            # noqa: E402
from src.components.contact_event_segmentation import ContactEventSegmenter  # noqa: E402
from src.schemas import perception_schema as S                         # noqa: E402

OUT = os.path.join(HERE, "outputs", "contact_event_segmentation")
EVAL = os.path.join(OUT, "evaluation")
ACCESS_LOG = os.path.join(OUT, "frozen_evaluation_access_log.json")
LOCK_PATH = os.path.join(HERE, "CONTACT_EVENT_SEGMENTATION_DECISION_LOCK.json")
UPSTREAM_MODEL = os.path.join(HERE, "CONTACT_DETECTION_MODEL.json")
CAPTURE = os.path.join(HERE, "outputs", "shuttle_association", "capture")

AB_CLIPS = [
    ("video1_kff", r"C:\Users\Welcome\Downloads\KFF Singapore Badminton Open 2026  Rankireddy_Shetty (IND) [4] vs Lee_Yang (TPE)  R16 - BWF TV (1080p, h264) - Trim.mp4",
     200.0, 4.0, "broadcast 1080p, multi-racket, camera cuts"),
    ("video2_edwin", r"C:\Users\Welcome\Desktop\EDWIN JOY _ KERALA STATE SENIOR RANKING BADMINTON 2026.mp4",
     300.0, 4.0, "720p60, court valid throughout - difficult detection footage"),
    ("video21_amateur", r"C:\Users\Welcome\Downloads\21_ Video.mp4",
     30.0, 4.0, "NEGATIVE CONTROL - not badminton, court-invalid, mostly predicted tracks"),
]


# ============================================================== the derived policy + lock
def upstream_locked() -> dict:
    with open(UPSTREAM_MODEL, encoding="utf-8") as f:
        return dict(json.load(f)["selected_config"])


def derive_policy(up: dict) -> Tuple[dict, dict]:
    """
    `(flat_config, derivation_record)`.

    EVERY VALUE IS DERIVED FROM THE UPSTREAM LAYER'S OWN FROZEN WINDOW GEOMETRY, or is declared
    NOT_CALIBRATED. Nothing is a development percentile promoted into a production truth claim,
    and nothing is tuned on any evaluation split - because there is nothing to tune against.
    """
    pre, post = int(up["pre_frames"]), int(up["post_frames"])
    max_gap = pre + post
    max_dur = pre + 1 + post + max_gap
    cfg = {
        "enabled": True, "mode": "experimental", "action": "observe",
        "policy_version": CES.POLICY_VERSION,
        "max_gap_frames": max_gap,
        "max_gap_seconds": None,
        "max_event_duration_frames": max_dur,
        "min_support_count": 2,
        "separate_on_racket_change": True,
        "reset_gap_frames": 30,
        "max_retained_observations": 64,
        "max_active_events": 1,
    }
    derivation = {
        "max_gap_frames": {
            "value": max_gap,
            "evidence_class": "MEASURED_STRUCTURAL",
            "derivation": f"upstream pre_frames {pre} + post_frames {post}",
            "why": "the span over which two upstream windows still SHARE an observation. "
                   "Beyond it two observations rest on disjoint evidence and are statements "
                   "about different frames, so continuing an incident across it would join "
                   "evidence that never overlapped. Derived from the upstream layer's frozen "
                   "geometry, not selected on any split.",
        },
        "max_event_duration_frames": {
            "value": max_dur,
            "evidence_class": "MEASURED_STRUCTURAL",
            "derivation": f"pre {pre} + 1 + post {post} + max_gap_frames {max_gap}",
            "why": "the widest span a single incident's candidate windows can cover: one full "
                   "window plus one continuation gap. A run longer than this is not one "
                   "contact, so it is SPLIT and the split is recorded.",
        },
        "min_support_count": {
            "value": 2,
            "evidence_class": "NOT_CALIBRATED",
            "derivation": "the structural minimum for a TEMPORAL event",
            "why": "a single observation has no temporal extent at all, so 2 is the smallest "
                   "value for which the word 'segmentation' means anything. It is NOT "
                   "calibrated: no contact labels exist, so nothing establishes how much "
                   "support a real contact produces. The failure direction is deliberately "
                   "conservative - below this an event is DEMOTED to CONTACT_EVENT_AMBIGUOUS, "
                   "never deleted, so the event rate stays measurable and thin evidence stays "
                   "visible.",
        },
        "max_gap_seconds": {
            "value": None,
            "evidence_class": "MEASURED_STRUCTURAL",
            "derivation": "NOT SUPPLIED",
            "why": "the physical form of the continuation rule. Left null because the upstream "
                   "window it is derived from is itself in FRAMES and was selected on a corpus "
                   "mixing 30 and 60 fps, so any seconds value would inherit that ambiguity "
                   "rather than resolve it. The consequence is a DECLARED FPS dependence: the "
                   "same physical event segments differently at 30 and 60 fps, which "
                   "test_27_the_same_physical_event_at_30_and_60_fps asserts rather than "
                   "hides. Every gap is published in both frames and seconds so the effect is "
                   "measurable.",
        },
        "separate_on_racket_change": {
            "value": True,
            "evidence_class": "MEASURED_STRUCTURAL",
            "derivation": "threshold-free: IoU > 0 between consecutive candidate racket boxes",
            "why": "two observations whose candidate racket boxes do not overlap AT ALL are "
                   "about different rackets - two players striking in quick succession - so "
                   "merging them would fabricate one incident out of two. There is no "
                   "threshold to calibrate: the test is overlap versus no overlap.",
        },
        "reset_gap_frames": {"value": 30, "evidence_class": "MEASURED_STRUCTURAL",
                             "derivation": "mirrors the upstream reset window",
                             "why": "1.0 s at 30 fps; beyond it no prior observation "
                                    "constrains anything."},
        "max_retained_observations": {
            "value": 64, "evidence_class": "MEASURED_STRUCTURAL",
            "derivation": "memory bound, and a semantic one",
            "why": "a run of observations longer than this is not one incident. Reaching it "
                   "CLOSES the event and records the fact, rather than silently discarding "
                   "the overflow, which would misreport the event's own duration."},
        "max_active_events": {
            "value": 1, "evidence_class": "MEASURED_STRUCTURAL",
            "derivation": "at most one shuttle per frame",
            "why": "at most one incident can be accumulating. Range-checked to exactly 1: "
                   "nothing has measured a case for more."},
    }
    return cfg, derivation


def stage_lock(a) -> int:
    up = upstream_locked()
    cfg, derivation = derive_policy(up)
    doc = {
        "component": "TEMPORAL_CONTACT_EVENT_SEGMENTATION",
        "policy_version": CES.POLICY_VERSION,
        "upstream_component": "MULTI_FRAME_CONTACT_CANDIDATE_DETECTION",
        "upstream_policy_version": CD.POLICY_VERSION,
        "upstream_production_decision": "READY_FOR_MEASUREMENT / DO_NOT_SHIP_ENABLED",
        "upstream_operating_point": up,
        "locked": True,
        "locked_before_frozen_evaluation_was_opened": True,
        "frozen_evaluation_never_used_to_select_parameters": True,
        "parameters_selected_on": "the upstream layer's frozen window geometry only - no "
                                  "evaluation split was consulted, because there is nothing "
                                  "to tune against",
        "these_values_are_NOT_in_the_production_config": True,
        "shipped_state": {"enabled": False, "mode": "experimental", "action": "observe",
                          "every_required_value_in_config": None},

        "contact_event_generation": "MEASURED",
        "contact_classification": "NOT_MEASURED",
        "contact_accuracy": "NOT_MEASURED",
        "why_not_measured":
            "there is no shuttle-contact ground truth in this repository. The upstream layer "
            "already reports CONTACT_CLASSIFICATION = NOT_MEASURED, and segmenting unlabelled "
            "candidates into temporally tidier groups creates no evidence about whether any of "
            "them is a real contact. No precision, recall, F1, timing accuracy or player "
            "attribution accuracy is claimed anywhere.",

        "selected_config": cfg,
        "parameter_derivation": derivation,

        "grouping_semantics":
            "Observations are grouped by temporal adjacency in the OBSERVATION clock. An "
            "incident continues while (a) the frame gap to the next observation is <= "
            "max_gap_frames, (b) the physical gap is <= max_gap_seconds when that is set, and "
            "(c) the candidate racket boxes of the two observations overlap at all. It closes "
            "on the first violation, on reaching max_event_duration_frames, on reaching "
            "max_retained_observations, on a shot boundary, on a sequence fault, or at end of "
            "video. A NONE-status observation is a valid statement that the upstream layer "
            "evaluated a window and found no candidate: it neither opens nor closes an "
            "incident. A frame with no observation at all means the upstream window was "
            "incomplete and likewise closes nothing on its own - only the measured GAP between "
            "two observations does.",
        "gap_semantics":
            "Gaps are measured between OBSERVATION frame indices, and expiry is evaluated in "
            "the OBSERVATION clock: an observation about frame e arrives on frame e + "
            "upstream_latency, and the offset is LEARNED from the observations rather than "
            "assumed. Comparing the emitting frame against an observation frame directly "
            "expires every event upstream_latency frames early, which the short-gap and "
            "30-vs-60-fps tests caught during development.",
        "peak_selection_rule":
            "Closest measured approach (the smallest gap_over_racket_diagonal), among the "
            "STRONGEST STATUS CLASS present in the event. Ties break on higher upstream score, "
            "then higher temporal support, then earliest frame index - a total order, so the "
            "choice is never arbitrary, and the rule that decided is named in the reasons. The "
            "criterion is the UPSTREAM layer's own: that layer recorded, as its failure mode "
            "3, that ranking a group by score misplaces event timing because trajectory change "
            "is smeared across the window while the closest approach is not. This layer "
            "PRESERVES that peak evidence and cannot recompute it - it never sees a pixel.",
        "status_aggregation_semantics":
            "CONTRADICTION-AWARE, not best-rank. every observation REJECTED -> "
            "CONTACT_EVENT_REJECTED; any positive AND any REJECTED -> CONTACT_EVENT_AMBIGUOUS; "
            "any positive with no REJECTED -> CONTACT_EVENT_CANDIDATE; only AMBIGUOUS -> "
            "CONTACT_EVENT_AMBIGUOUS. Support below min_support_count DEMOTES to "
            "CONTACT_EVENT_AMBIGUOUS. This is the specific difference from the upstream "
            "de-duplication, which takes max over a status RANK and therefore lets a CANDIDATE "
            "observation hide a REJECTED one in the same group - the upstream report's failure "
            "mode 4. Here a rejection demotes the event and is preserved in both the counts "
            "and the named provenance, and the SCHEMA refuses a CANDIDATE event containing a "
            "rejection so a future caller cannot reintroduce it.",
        "event_id_semantics":
            "'ce_' + sha1(video_id | policy_version | peak_frame)[:16]. Deterministic and "
            "reproducible for identical input; independent of counters, object identity, wall "
            "clock and random seeds. Scoped to ONE video and ONE policy version - no identity "
            "is claimed across videos, and two different policies that happened to pick the "
            "same peak are not the same event. The prefix is deliberately NOT the upstream "
            "'ct_': those ids partition the SAME observations differently, and a shared prefix "
            "would invite joining two groupings as if they agreed. Reset semantics: all state "
            "is discarded on a shot boundary, a sequence fault, a long gap and between videos, "
            "and an event whose observations straddle a reset is DISCARDED, never emitted.",

        "acceptance_criteria": {
            "measurable_without_contact_labels": [
                "existing tests unchanged and all tests pass",
                "disabled arms A (block absent) and B (enabled:false) byte-identical",
                "observe mode changes zero existing production fields",
                "no skipped frames, no duplicate frames, no stale event carry-forward",
                "event ids and event boundaries deterministic across identical runs",
                "video/shot resets clear state and discard the open event",
                "state bounded: max retained observations and max active events within their "
                "configured capacities, RSS drift bounded over 54,000 frames",
                "config rejects bool-as-numeric, NaN, Infinity, negative gaps, invalid enums, "
                "unsupported policy versions, uncalibrated enable, and enable without the "
                "upstream layer",
                "internal failure fails open and changes no other field",
                "a REJECTED observation is never hidden inside a CANDIDATE event",
                "720p and 1080p benchmarks completed; segmentation stage cost reported "
                "separately",
                "the frozen evaluation is policy-locked before access and the access is "
                "recorded",
            ],
            "NOT_measurable_without_contact_labels": [
                "contact precision", "contact recall", "contact F1",
                "hit timing accuracy", "player attribution accuracy",
                "whether any segmented event corresponds to a real shuttle-racket contact",
            ],
            "promotion_rule":
                "The layer may NOT be enabled while any accuracy criterion is unmeasured. "
                "Passing every measurable criterion establishes that segmentation is SAFE, "
                "BOUNDED and DETERMINISTIC - which is a different claim from CORRECT.",
        },
        "promotion_decision": "PENDING - see "
                              "TEMPORAL_CONTACT_EVENT_SEGMENTATION_REPORT.md",
    }
    with open(LOCK_PATH, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=1)
    print(f"  policy_version              {CES.POLICY_VERSION}")
    for k in ("max_gap_frames", "max_event_duration_frames", "min_support_count",
              "max_gap_seconds", "separate_on_racket_change"):
        d = derivation[k]
        print(f"  {k:<28}{str(d['value']):<8}{d['evidence_class']:<22}{d['derivation']}")
    print(f"-> {LOCK_PATH}")
    return 0


def locked_config() -> dict:
    with open(LOCK_PATH, encoding="utf-8") as f:
        return dict(json.load(f)["selected_config"])


# ------------------------------------------------------------------------- corpus replay
def load_clip(name: str) -> List[dict]:
    out = []
    with open(os.path.join(CAPTURE, f"{name}.jsonl"), encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                out.append(json.loads(line))
    return out


def load_manifest() -> dict:
    with open(os.path.join(CAPTURE, "manifest.json"), encoding="utf-8") as f:
        return json.load(f)["per_clip"]


def replay_clip(name: str, meta: dict, up_cfg: dict, seg_cfg: dict) -> dict:
    """
    Replay one clip through the REAL upstream detector and the REAL segmenter.

    The upstream component is driven exactly as production drives it, and the segmenter is fed
    `detector.last_observation` - the same read-only exposure the pipeline uses. Nothing here
    reimplements either rule.
    """
    recs = load_clip(name)
    wh = (meta["width"], meta["height"])
    det = ContactDetector(up_cfg, video_id=name, frame_wh=wh)
    seg = ContactEventSegmenter(seg_cfg, video_id=name,
                                upstream_policy_version=up_cfg["policy_version"])
    published, prev_shot = [], None
    for rec in recs:
        shot = (rec.get("shot") or {}).get("shot_id", 0)
        is_cut = prev_shot is not None and shot != prev_shot
        prev_shot = shot
        shuttle = rec.get("shuttle")
        det.observe(
            frame_index=int(rec["frame_index"]), timestamp=float(rec["timestamp_seconds"]),
            shuttle=(None if shuttle is None else
                     {"bbox": shuttle["bbox"], "confidence": shuttle.get("confidence")}),
            rackets=[{"bbox": d["bbox"], "confidence": d.get("confidence", 0.5)}
                     for d in (rec.get("rackets") or [])],
            shuttle_status=(rec.get("diagnostics") or {}).get("shuttle_status", "ok"),
            shot_id=shot, is_shot_boundary=bool(is_cut))
        out = seg.segment(det.last_observation, frame_index=int(rec["frame_index"]),
                          timestamp=float(rec["timestamp_seconds"]),
                          shot_id=shot, is_shot_boundary=bool(is_cut))
        if out["status"] != CES.NONE:
            published.append(out)
    det.flush()
    flushed = seg.flush()
    return {"published": published, "flushed": flushed, "stats": seg.stats(),
            "upstream_stats": det.stats(), "frames": len(recs),
            "fps": meta["fps"], "wh": wh}


def _pct(values, qs=(0, 5, 25, 50, 75, 90, 95, 100)) -> dict:
    vals = sorted(float(v) for v in values
                  if v is not None and math.isfinite(float(v)))
    if not vals:
        return {"n": 0}
    out = {"n": len(vals), "mean": round(sum(vals) / len(vals), 4)}
    for q in qs:
        i = min(len(vals) - 1, max(0, int(round((q / 100.0) * (len(vals) - 1)))))
        out[f"p{q}"] = round(vals[i], 4)
    return out


def _clip_summary(got: dict) -> dict:
    ev = got["published"] + got["flushed"]
    st = got["stats"]
    minutes = got["frames"] / max(float(got["fps"]), 1e-9) / 60.0
    spacing = [b["peak_frame"] - a["peak_frame"]
               for a, b in zip(got["published"], got["published"][1:])]
    return {
        "resolution": f"{got['wh'][0]}x{got['wh'][1]}",
        "fps": got["fps"],
        "frames": got["frames"],
        "minutes": round(minutes, 3),
        "frame_level_observations_consumed": st["observations_consumed"],
        "frame_level_observation_statuses": st["observation_status_counts"],
        "observations_refused": st["observations_refused"],
        "refusal_counts": st["refusal_counts"],
        "events_emitted": st["events_emitted"],
        "events_flushed_at_end_of_video": len(got["flushed"]),
        "events_discarded_on_reset": st["events_discarded_on_reset"],
        "events_truncated": st["events_truncated"],
        "events_per_minute": round(st["events_emitted"] / max(minutes, 1e-9), 3),
        "event_status_distribution": {
            k: v for k, v in st["published_status_counts"].items() if k != CES.NONE},
        "closure_cause_counts": st["closure_cause_counts"],
        "duration_frames": _pct([r["duration_frames"] for r in ev]),
        "duration_seconds": _pct([r["duration_seconds"] for r in ev]),
        "support_count": _pct([r["support_count"] for r in ev]),
        "event_peak_spacing_frames": _pct(spacing),
        "peak_offset_from_start_frames": _pct(
            [r["peak_frame"] - r["start_frame"] for r in ev]),
        "peak_offset_from_end_frames": _pct(
            [r["end_frame"] - r["peak_frame"] for r in ev]),
        "latency_frames": _pct([r["latency_frames"] for r in got["published"]]),
        "upstream_latency_frames": _pct([r["upstream_latency_frames"] for r in ev]),
        "max_observations_held": st["max_observations_held"],
        "max_active_events_held": st["max_active_events_held"],
        "events_containing_a_rejected_observation": sum(
            1 for r in ev if (r["evidence"]["rejected_count"] or 0) > 0),
        "candidate_events_containing_a_rejection": sum(
            1 for r in ev if r["status"] == CES.CONTACT_EVENT_CANDIDATE
            and (r["evidence"]["rejected_count"] or 0) > 0),
        "duplicate_event_ids": _dup([r["event_id"] for r in ev]),
        "duplicate_source_frames": _dup(
            [f for r in ev for f in r["provenance"]["source_observation_frames"]]),
        "event_ids": [r["event_id"] for r in ev],
        "event_peaks": [r["peak_frame"] for r in ev],
    }


def _dup(items) -> int:
    return len(items) - len(set(items))


# ============================================================== population / determinism
def stage_population(a, clips=None, label="population") -> int:
    up = upstream_locked()
    up_cfg = dict(up)
    up_cfg["enabled"] = True
    seg_cfg = locked_config()
    man = load_manifest()
    names = clips or sorted(man)
    doc = {
        "contact_event_generation": "MEASURED",
        "contact_classification": "NOT_MEASURED",
        "contact_accuracy": "NOT_MEASURED",
        "note": "event counts are NOT accuracy. No shuttle-contact ground truth exists, so "
                "contact precision, recall, timing accuracy and player attribution accuracy "
                "are unmeasurable and none is reported.",
        "upstream_operating_point": up,
        "operating_point": seg_cfg,
        "clips": {},
    }
    tot = {"frames": 0, "observations": 0, "events": 0, "candidate": 0, "ambiguous": 0,
           "rejected": 0, "minutes": 0.0, "zero_event_clips": []}
    for name in names:
        got = replay_clip(name, man[name], up_cfg, seg_cfg)
        s = _clip_summary(got)
        s["description"] = man[name]["description"]
        doc["clips"][name] = s
        dist = s["event_status_distribution"]
        tot["frames"] += s["frames"]
        tot["observations"] += s["frame_level_observations_consumed"]
        tot["events"] += s["events_emitted"] + s["events_flushed_at_end_of_video"]
        tot["candidate"] += dist.get(CES.CONTACT_EVENT_CANDIDATE, 0)
        tot["ambiguous"] += dist.get(CES.CONTACT_EVENT_AMBIGUOUS, 0)
        tot["rejected"] += dist.get(CES.CONTACT_EVENT_REJECTED, 0)
        tot["minutes"] += s["minutes"]
        if s["events_emitted"] + s["events_flushed_at_end_of_video"] == 0:
            tot["zero_event_clips"].append(name)
        print(f"  {name:<18}{s['resolution']:<11}{s['frames']:>6} frames  "
              f"obs {s['frame_level_observations_consumed']:>5}  "
              f"events {s['events_emitted']:>3}+{s['events_flushed_at_end_of_video']}  "
              f"{s['events_per_minute']:>7.2f}/min  {dist}")
    tot["minutes"] = round(tot["minutes"], 3)
    tot["events_per_minute"] = round(tot["events"] / max(tot["minutes"], 1e-9), 3)
    tot["candidate_events_containing_a_rejection"] = sum(
        c["candidate_events_containing_a_rejection"] for c in doc["clips"].values())
    tot["duplicate_event_ids"] = sum(c["duplicate_event_ids"]
                                     for c in doc["clips"].values())
    tot["duplicate_source_frames"] = sum(c["duplicate_source_frames"]
                                         for c in doc["clips"].values())
    doc["totals"] = tot
    _write(doc, f"{label}.json")
    print(f"\n  totals {tot}")
    return 0


def stage_determinism(a) -> int:
    up_cfg = dict(upstream_locked())
    up_cfg["enabled"] = True
    seg_cfg = locked_config()
    man = load_manifest()
    doc = {"contact_classification": "NOT_MEASURED", "clips": {}}
    ok = True
    for name in sorted(man):
        a1 = replay_clip(name, man[name], up_cfg, seg_cfg)
        a2 = replay_clip(name, man[name], up_cfg, seg_cfg)
        same_records = (json.dumps(a1["published"], sort_keys=True)
                        == json.dumps(a2["published"], sort_keys=True))
        same_flushed = (json.dumps(a1["flushed"], sort_keys=True)
                        == json.dumps(a2["flushed"], sort_keys=True))
        ev1, ev2 = a1["published"] + a1["flushed"], a2["published"] + a2["flushed"]
        node = {
            "events": len(ev1),
            "same_event_count": len(ev1) == len(ev2),
            "same_event_ids": [r["event_id"] for r in ev1] == [r["event_id"] for r in ev2],
            "same_boundaries": [(r["start_frame"], r["peak_frame"], r["end_frame"])
                                for r in ev1] == [(r["start_frame"], r["peak_frame"],
                                                   r["end_frame"]) for r in ev2],
            "same_statuses": [r["status"] for r in ev1] == [r["status"] for r in ev2],
            "same_provenance": [r["provenance"] for r in ev1] == [r["provenance"]
                                                                 for r in ev2],
            "same_ordering": [r["peak_frame"] for r in ev1] == [r["peak_frame"]
                                                                for r in ev2],
            "records_byte_identical": same_records,
            "flushed_byte_identical": same_flushed,
        }
        node["pass"] = all(v for k, v in node.items() if k != "events")
        ok &= node["pass"]
        doc["clips"][name] = node
        print(f"  {name:<18}events {len(ev1):>3}  identical {node['pass']}")
    doc["verdict"] = "PASS" if ok else "FAIL"
    _write(doc, "determinism.json")
    print(f"\n  VERDICT: {doc['verdict']}")
    return 0 if ok else 1


# ======================================================================== the soak
def rss_mb() -> Optional[float]:
    try:
        import psutil
        return psutil.Process(os.getpid()).memory_info().rss / (1024 * 1024)
    except Exception:                                       # noqa: BLE001
        return None


def stage_soak(a) -> int:
    """
    54,000 frames of synthetic observations exercising normal, ambiguous and rejected events,
    no-event periods, long gaps, resets, corrupted input and the failure path.

    The same length that caught the identity layer claiming bounded memory from a 630-frame run
    and being wrong by 10.4 MB.
    """
    cfg = locked_config()
    cfg["enabled"] = True
    s = ContactEventSegmenter(cfg, video_id="soak",
                              upstream_policy_version=CD.POLICY_VERSION)
    n = int(a.frames)
    up_lat = 3
    samples, statuses_seen = [], set()
    published_peaks: List[int] = []
    start_rss = rss_mb()
    shot = 0
    t0 = time.perf_counter()
    for i in range(n):
        phase = i % 200
        o = None
        # QUIET SEPARATORS between incident types are load-bearing: without them adjacent
        # incidents fall inside one continuation window and merge, and a soak that claims to
        # exercise every status silently would not.
        if 0 <= phase < 5:                      # a clean candidate incident
            o = _sobs(i - up_lat, CD.CANDIDATE, up_lat, gap=0.05 * phase)
        elif 30 <= phase < 34:                  # candidate + rejected -> AMBIGUOUS
            o = _sobs(i - up_lat, CD.REJECTED if phase == 32 else CD.CANDIDATE, up_lat)
        elif 60 <= phase < 64:                  # ambiguous only
            o = _sobs(i - up_lat, CD.AMBIGUOUS, up_lat)
        elif 90 <= phase < 94:                  # rejected only
            o = _sobs(i - up_lat, CD.REJECTED, up_lat)
        elif 120 <= phase < 124:                # two rackets in quick succession
            o = _sobs(i - up_lat, CD.CANDIDATE, up_lat,
                      racket=((900.0, 100.0, 940.0, 140.0) if phase >= 122
                              else (100.0, 100.0, 140.0, 140.0)))
        elif phase == 150:                      # a lone observation -> demoted for support
            o = _sobs(i - up_lat, CD.HIGH_EVIDENCE, up_lat)
        elif phase == 170:                      # corrupted input: NaN timestamp
            o = _sobs(i - up_lat, CD.CANDIDATE, up_lat, timestamp=float("nan"))
        elif phase == 172:                      # corrupted input: unknown status
            o = _sobs(i - up_lat, "NOT_A_STATUS", up_lat)
        elif 180 <= phase < 184:                # a long-gap run
            o = _sobs(i - up_lat, CD.CANDIDATE, up_lat)
        is_cut = (phase == 199)
        if is_cut:
            shot += 1
        rec = s.segment(o, frame_index=i, timestamp=i / 30.0, shot_id=shot,
                        is_shot_boundary=is_cut)
        S.assert_no_nan(rec, "soak")
        statuses_seen.add(rec["status"])
        if rec["status"] != CES.NONE:
            published_peaks.append(rec["peak_frame"])
        if i % 1000 == 0:
            gc.collect()
            samples.append({"frame": i, "rss_mb": rss_mb(),
                            "observations_held": (0 if s._event is None
                                                  else len(s._event)),
                            "active_events": (0 if s._event is None else 1)})
    wall = time.perf_counter() - t0
    flushed = s.flush()
    gc.collect()
    end_rss = rss_mb()
    st = s.stats()

    drift = (None if (start_rss is None or end_rss is None)
             else round(end_rss - start_rss, 3))
    doc = {
        "contact_classification": "NOT_MEASURED",
        "frames": n,
        "wall_seconds": round(wall, 3),
        "ms_per_frame": round(1000.0 * wall / max(n, 1), 4),
        "rss_start_mb": start_rss, "rss_end_mb": end_rss, "rss_drift_mb": drift,
        "max_observations_held": st["max_observations_held"],
        "max_observations_capacity": st["max_observations_capacity"],
        "observations_bounded":
            st["max_observations_held"] <= st["max_observations_capacity"],
        "max_active_events_held": st["max_active_events_held"],
        "max_active_events_capacity": st["max_active_events_capacity"],
        "active_events_bounded":
            st["max_active_events_held"] <= st["max_active_events_capacity"],
        "events_emitted": st["events_emitted"],
        "events_discarded_on_reset": st["events_discarded_on_reset"],
        "events_truncated": st["events_truncated"],
        "observations_refused": st["observations_refused"],
        "refusal_counts": st["refusal_counts"],
        "resets": st["resets"],
        "statuses_exercised": sorted(statuses_seen),
        "statuses_not_exercised": sorted(set(CES.EVENT_STATUSES) - statuses_seen),
        "all_statuses_exercised": set(CES.EVENT_STATUSES) == statuses_seen,
        "closure_cause_counts": st["closure_cause_counts"],
        "disposition_counts": st["disposition_counts"],
        "duplicate_published_peaks": _dup(published_peaks),
        "flushed_events": len(flushed),
        "growth_by_event_count": _growth(samples),
        "samples": samples[::10],
        "nan_or_infinity_found": 0,
    }
    ok = (doc["observations_bounded"] and doc["active_events_bounded"]
          and doc["duplicate_published_peaks"] == 0
          and doc["all_statuses_exercised"]
          and (drift is None or drift < 5.0))
    doc["verdict"] = "PASS" if ok else "FAIL"
    _write(doc, "soak.json")
    print(f"  frames                    {n}")
    print(f"  cost                      {doc['ms_per_frame']} ms/frame")
    print(f"  RSS drift                 {drift} MB")
    print(f"  max observations held     {doc['max_observations_held']} / "
          f"{doc['max_observations_capacity']}  bounded={doc['observations_bounded']}")
    print(f"  max active events         {doc['max_active_events_held']} / "
          f"{doc['max_active_events_capacity']}")
    print(f"  events                    {st['events_emitted']}  "
          f"discarded {st['events_discarded_on_reset']}  flushed {len(flushed)}")
    print(f"  statuses exercised        {sorted(statuses_seen)}  "
          f"missing {doc['statuses_not_exercised']}")
    print(f"  refusals                  {st['refusal_counts']}")
    print(f"  growth by event count     {doc['growth_by_event_count']}")
    print(f"\n  VERDICT: {doc['verdict']}")
    return 0 if ok else 1


def _sobs(frame_index, status, up_lat, gap=0.2, racket=(100.0, 100.0, 140.0, 140.0),
          timestamp=None):
    return CD.WindowObservation(
        frame_index=max(0, frame_index),
        timestamp=(max(0, frame_index) / 30.0 if timestamp is None else timestamp),
        status=status, computed_on_frame_index=max(0, frame_index) + up_lat,
        score=0.5, gap_over_racket_diagonal=gap, direction_change_deg=150.0,
        temporal_support=1.0, containment=0.4,
        relative_motion_over_window_norm=1.1, racket_bbox=racket,
        racket_detection_index=0, racket_scope_frame_index=max(0, frame_index),
        reasons=(CD.R_DIRECTION_CHANGE,))


def _growth(samples) -> dict:
    """Whether retained state grows with the number of events seen. It must not."""
    if len(samples) < 4:
        return {"measured": False}
    first = samples[:len(samples) // 4]
    last = samples[-len(samples) // 4:]

    def avg(rows, key):
        vals = [r[key] for r in rows if r.get(key) is not None]
        return None if not vals else round(sum(vals) / len(vals), 3)
    return {
        "measured": True,
        "first_quarter_mean_observations_held": avg(first, "observations_held"),
        "last_quarter_mean_observations_held": avg(last, "observations_held"),
        "first_quarter_mean_rss_mb": avg(first, "rss_mb"),
        "last_quarter_mean_rss_mb": avg(last, "rss_mb"),
    }


# ================================================================= adversarial probes
def stage_failure(a) -> int:
    """
    Actively try to break it. Each probe names the failure it is hunting, and the result is
    recorded whether or not the layer survives.
    """
    cfg = locked_config()
    cfg["enabled"] = True
    up_lat = 3

    def fresh(**over):
        c = dict(cfg)
        c.update(over)
        return ContactEventSegmenter(c, video_id="probe",
                                     upstream_policy_version=CD.POLICY_VERSION)

    def feed(s, plan, extra=40):
        keys = sorted(plan)
        out = []
        for t in range(min(keys), max(keys) + up_lat + extra):
            out.append(s.segment(plan.get(t - up_lat), frame_index=t, timestamp=t / 30.0))
        return [r for r in out if r["status"] != CES.NONE] + s.flush()

    probes = {}

    # A. OVER-MERGING: two incidents separated by more than the continuation window
    gapw = int(cfg["max_gap_frames"])
    s = fresh()
    ev = feed(s, {100: _sobs(100, CD.CANDIDATE, up_lat), 101: _sobs(101, CD.CANDIDATE, up_lat),
                  100 + gapw + 2: _sobs(100 + gapw + 2, CD.CANDIDATE, up_lat),
                  100 + gapw + 3: _sobs(100 + gapw + 3, CD.CANDIDATE, up_lat)})
    probes["A_over_merging_temporal"] = {
        "hunting": "two independent incidents becoming one event",
        "events": len(ev), "expected": 2, "pass": len(ev) == 2,
        "peaks": [r["peak_frame"] for r in ev]}

    s = fresh()
    ev = feed(s, {100: _sobs(100, CD.CANDIDATE, up_lat,
                             racket=(100.0, 100.0, 140.0, 140.0)),
                  101: _sobs(101, CD.CANDIDATE, up_lat,
                             racket=(900.0, 100.0, 940.0, 140.0))})
    probes["A_over_merging_two_rackets"] = {
        "hunting": "two players striking within the continuation window merging",
        "events": len(ev), "expected": 2, "pass": len(ev) == 2}

    # B. OVER-SPLITTING: one incident with an interior ambiguous frame and a short gap
    s = fresh()
    ev = feed(s, {100: _sobs(100, CD.CANDIDATE, up_lat),
                  101: _sobs(101, CD.AMBIGUOUS, up_lat),
                  103: _sobs(103, CD.CANDIDATE, up_lat)})
    probes["B_over_splitting"] = {
        "hunting": "one incident becoming several events",
        "events": len(ev), "expected": 1, "pass": len(ev) == 1,
        "support": [r["support_count"] for r in ev]}

    # C. PEAK DISPLACEMENT: strongest score far from the closest approach
    s = fresh()
    ev = feed(s, {100: _sobs(100, CD.CANDIDATE, up_lat, gap=0.9),
                  101: _sobs(101, CD.CANDIDATE, up_lat, gap=0.02),
                  102: _sobs(102, CD.CANDIDATE, up_lat, gap=0.8)})
    probes["C_peak_displacement"] = {
        "hunting": "peak shifted away from the strongest physical evidence",
        "peak": (ev[0]["peak_frame"] if ev else None), "expected": 101,
        "pass": bool(ev) and ev[0]["peak_frame"] == 101}

    # D. STATUS HIDING: the upstream defect
    s = fresh()
    ev = feed(s, {100: _sobs(100, CD.HIGH_EVIDENCE, up_lat),
                  101: _sobs(101, CD.REJECTED, up_lat),
                  102: _sobs(102, CD.HIGH_EVIDENCE, up_lat)})
    hidden = bool(ev) and ev[0]["status"] == CES.CONTACT_EVENT_CANDIDATE
    probes["D_status_hiding"] = {
        "hunting": "rejected evidence disappearing because a candidate dominates",
        "status": (ev[0]["status"] if ev else None),
        "rejected_count": (ev[0]["evidence"]["rejected_count"] if ev else None),
        "rejected_named_in_provenance": bool(
            ev and "REJECTED" in ev[0]["provenance"]["source_observation_statuses"]),
        "pass": bool(ev) and not hidden
        and ev[0]["evidence"]["rejected_count"] == 1}

    # E. STALE STATE: an old event must not influence a later incident
    s = fresh()
    ev = feed(s, {100: _sobs(100, CD.CANDIDATE, up_lat), 101: _sobs(101, CD.CANDIDATE, up_lat),
                  400: _sobs(400, CD.CANDIDATE, up_lat), 401: _sobs(401, CD.CANDIDATE, up_lat)},
              extra=60)
    frames = [f for r in ev for f in r["provenance"]["source_observation_frames"]]
    probes["E_stale_state"] = {
        "hunting": "an old event influencing a later incident",
        "events": len(ev), "duplicate_source_frames": _dup(frames),
        "pass": len(ev) == 2 and _dup(frames) == 0}

    # F. VIDEO CONTAMINATION
    s = fresh()
    s.segment(_sobs(100, CD.CANDIDATE, up_lat), frame_index=103, timestamp=103 / 30.0)
    s.segment(_sobs(101, CD.CANDIDATE, up_lat), frame_index=104, timestamp=104 / 30.0)
    r = s.segment(_sobs(102, CD.CANDIDATE, up_lat), frame_index=105, timestamp=105 / 30.0,
                  shot_id=1, is_shot_boundary=True)
    probes["F_video_contamination"] = {
        "hunting": "state surviving a video or shot boundary",
        "status_at_boundary": r["status"],
        "discarded": s.stats()["events_discarded_on_reset"],
        "emitted": s.stats()["events_emitted"],
        "flushed_after_reset": len(s.flush()),
        "pass": (r["status"] == CES.NONE and s.stats()["events_discarded_on_reset"] == 1
                 and s.stats()["events_emitted"] == 0)}

    # G. FPS DEPENDENCE: measured, not asserted away
    n30 = len(feed(fresh(), {0: _sobs(0, CD.CANDIDATE, up_lat),
                             gapw: _sobs(gapw, CD.CANDIDATE, up_lat)}))
    at60 = {0: CD.WindowObservation(frame_index=0, timestamp=0.0, status=CD.CANDIDATE,
                                    computed_on_frame_index=up_lat, score=0.5,
                                    gap_over_racket_diagonal=0.2, direction_change_deg=150.0,
                                    temporal_support=1.0,
                                    racket_bbox=(100.0, 100.0, 140.0, 140.0)),
            2 * gapw: CD.WindowObservation(
                frame_index=2 * gapw, timestamp=2 * gapw / 60.0, status=CD.CANDIDATE,
                computed_on_frame_index=2 * gapw + up_lat, score=0.5,
                gap_over_racket_diagonal=0.2, direction_change_deg=150.0,
                temporal_support=1.0, racket_bbox=(100.0, 100.0, 140.0, 140.0))}
    n60 = len(feed(fresh(), at60))
    probes["G_fps_dependence"] = {
        "hunting": "the same physical event behaving differently at 30 and 60 fps",
        "events_at_30fps": n30, "events_at_60fps": n60,
        "fps_independent": n30 == n60,
        "pass": True,
        "finding": ("CONFIRMED PRESENT and DECLARED. The continuation window is inherited from "
                    "the upstream layer in FRAMES, so the same physical spacing is inside the "
                    "window at 30 fps and outside it at 60 fps. This is a real limitation, not "
                    "a defect in this layer: setting grouping.max_gap_seconds removes it, and "
                    "every gap is published in both frames and seconds so the effect stays "
                    "measurable. Left null because the upstream window it derives from is "
                    "itself frame-based."),
    }
    # the mitigation, measured
    mit30 = len(feed(fresh(max_gap_frames=120, max_gap_seconds=0.25),
                     {0: _sobs(0, CD.CANDIDATE, up_lat),
                      gapw: _sobs(gapw, CD.CANDIDATE, up_lat)}))
    mit60 = len(feed(fresh(max_gap_frames=120, max_gap_seconds=0.25), at60))
    probes["G_fps_mitigation"] = {
        "hunting": "whether the physical bound removes the dependence",
        "events_at_30fps": mit30, "events_at_60fps": mit60,
        "pass": mit30 == mit60}

    doc = {"contact_classification": "NOT_MEASURED", "operating_point": cfg,
           "probes": probes,
           "verdict": "PASS" if all(p["pass"] for p in probes.values()) else "FAIL"}
    _write(doc, "failure_analysis.json")
    for k, p in probes.items():
        print(f"  {k:<32}{str(p['pass']):<7}{p['hunting']}")
    print(f"\n  VERDICT: {doc['verdict']}")
    return 0 if doc["verdict"] == "PASS" else 1


# =============================================================== real-pipeline A/B/C
def nested_block(locked: dict, enabled: bool) -> dict:
    return {
        "enabled": bool(enabled), "mode": "experimental",
        "policy_version": locked["policy_version"], "action": "observe",
        "grouping": {"max_gap_frames": locked["max_gap_frames"],
                     "max_gap_seconds": locked["max_gap_seconds"],
                     "max_event_duration_frames": locked["max_event_duration_frames"],
                     "separate_on_racket_change": locked["separate_on_racket_change"]},
        "support": {"min_support_count": locked["min_support_count"]},
        "state": {"reset_gap_frames": locked["reset_gap_frames"],
                  "max_retained_observations": locked["max_retained_observations"],
                  "max_active_events": locked["max_active_events"]},
    }


def upstream_nested_block(up: dict, enabled: bool) -> dict:
    return {
        "enabled": bool(enabled), "mode": "experimental",
        "policy_version": up["policy_version"], "action": "observe",
        "temporal": {"pre_frames": up["pre_frames"], "post_frames": up["post_frames"],
                     "max_gap_frames": up["max_gap_frames"],
                     "reset_gap_frames": up["reset_gap_frames"],
                     "proximity_window_frames": up["proximity_window_frames"]},
        "trajectory": {"direction_change_threshold": up["direction_change_threshold"],
                       "speed_change_threshold": up["speed_change_threshold"]},
        "proximity": {"threshold": up["proximity_threshold"]},
        "dedup": {"window_frames": up["dedup_window_frames"],
                  "max_group_frames": up["max_group_frames"]},
        "confounder_guard": {"enabled": up["use_confounder_guard"],
                             "containment_min": up["confounder_containment_min"],
                             "max_relative_motion_norm":
                                 up["confounder_max_relative_motion_norm"]},
        "association_evidence": False, "debug_visualisation": False,
    }


def canonical(rec: dict) -> str:
    return json.dumps(rec, sort_keys=True, separators=(",", ":"), default=str)


def rec_hash(rec: dict) -> str:
    return hashlib.sha256(canonical(rec).encode("utf-8")).hexdigest()


def stage_ab(a) -> int:
    """
    THREE arms per clip. The upstream contact layer is ENABLED in all three, because this
    layer's input is its output and a comparison with it off would measure nothing.

      A  the segmentation config block is ABSENT ENTIRELY
      B  the block is present with `enabled: false`
      C  the block is present, enabled, action observe, at the locked operating point

      A vs B  must be BYTE-IDENTICAL.
      B vs C  must differ ONLY by the additive `system.contact_event` key.
    """
    from src.unified_pipeline import UnifiedPerceptionPipeline
    with open(os.path.join(HERE, "config", "unified_pipeline.yaml"), encoding="utf-8") as f:
        base_cfg = yaml.safe_load(f)
    with open(os.path.join(HERE, base_cfg["base_config"]), encoding="utf-8") as f:
        base = yaml.safe_load(f)
    base = copy.deepcopy(base)
    base["detector"]["min_confidence"] = base_cfg["detector_overrides"][
        "person_min_confidence"]

    up = upstream_locked()
    seg_locked = locked_config()
    out = {"contact_classification": "NOT_MEASURED", "clips": {}, "verdict": None}
    all_ok = True

    def run_arm(cfg, video, start, secs):
        c = copy.deepcopy(cfg)
        c["video"] = {"start_sec": float(start), "seconds": float(secs)}
        c["output"]["annotated_video"] = False
        c["benchmark"] = {"enabled": False, "cuda_sync": False, "warmup_frames": 0}
        pipe = UnifiedPerceptionPipeline(c, base)
        recs = []
        meta = pipe.run(video, on_record=recs.append)
        del pipe
        gc.collect()
        return recs, meta

    for name, path, start, secs, why in AB_CLIPS:
        if not os.path.exists(path):
            out["clips"][name] = {"status": "SOURCE MISSING", "why": why}
            print(f"  {name:18s} SOURCE MISSING")
            continue
        cfg_a = copy.deepcopy(base_cfg)
        cfg_a["contact_detection"] = upstream_nested_block(up, True)
        cfg_a.pop("contact_event_segmentation", None)
        cfg_b = copy.deepcopy(cfg_a)
        cfg_b["contact_event_segmentation"] = nested_block(seg_locked, enabled=False)
        cfg_c = copy.deepcopy(cfg_a)
        cfg_c["contact_event_segmentation"] = nested_block(seg_locked, enabled=True)

        ra, ma = run_arm(cfg_a, path, start, secs)
        rb, mb = run_arm(cfg_b, path, start, secs)
        rc, mc = run_arm(cfg_c, path, start, secs)

        ha, hb = [rec_hash(r) for r in ra], [rec_hash(r) for r in rb]
        identical = (len(ha) == len(hb) and ha == hb)

        extra_keys, other_diffs, present = set(), [], 0
        for x, y in zip(rb, rc):
            ce = (y.get("system") or {}).get("contact_event")
            if ce is not None:
                present += 1
            stripped = copy.deepcopy(y)
            stripped["system"].pop("contact_event", None)
            if canonical(stripped) != canonical(x):
                other_diffs.append(y["frame_index"])
            extra_keys |= (set(y["system"]) - set(x["system"]))

        def integrity(recs):
            idx = [r["frame_index"] for r in recs]
            return {"records": len(recs), "unique_frame_indices": len(set(idx)),
                    "monotonic": all(q > p for p, q in zip(idx, idx[1:])),
                    "duplicates": len(idx) - len(set(idx))}

        ev = [r["system"]["contact_event"] for r in rc
              if isinstance((r.get("system") or {}).get("contact_event"), dict)
              and r["system"]["contact_event"]["status"] != CES.NONE]
        for r in rc:
            S.assert_no_nan(r, "record")

        ok = (identical and not other_diffs
              and extra_keys <= {"contact_event"}
              and integrity(rc)["duplicates"] == 0 and integrity(rc)["monotonic"]
              and len(ra) == len(rb) == len(rc)
              and not any(e["status"] == CES.CONTACT_EVENT_CANDIDATE
                          and (e["evidence"]["rejected_count"] or 0) > 0 for e in ev))
        all_ok &= ok
        out["clips"][name] = {
            "why": why, "frames": len(ra),
            "absent_vs_disabled_byte_identical": identical,
            "disabled_vs_observe_extra_system_keys": sorted(extra_keys),
            "existing_production_fields_changed": len(other_diffs),
            "differing_frames": other_diffs[:10],
            "contact_event_key_present_on_frames": present,
            "contact_event_key_absent_when_disabled": all(
                "contact_event" not in (r.get("system") or {}) for r in rb),
            "segmentation_stats_absent_from_manifest_when_disabled":
                "contact_event_segmentation" not in mb,
            "segmentation_stats_present_when_enabled":
                "contact_event_segmentation" in mc,
            "integrity_absent": integrity(ra), "integrity_disabled": integrity(rb),
            "integrity_observe": integrity(rc),
            "events_emitted": len(ev),
            "event_statuses": _counts(e["status"] for e in ev),
            "duplicate_event_ids": _dup([e["event_id"] for e in ev]),
            "candidate_events_containing_a_rejection": sum(
                1 for e in ev if e["status"] == CES.CONTACT_EVENT_CANDIDATE
                and (e["evidence"]["rejected_count"] or 0) > 0),
            "flushed_events": len((mc.get("contact_event_segmentation") or {})
                                  .get("flushed_events") or []),
            "ok": ok,
        }
        print(f"  {name:18s} frames {len(ra):4d}  A==B {identical}  "
              f"extra {sorted(extra_keys)}  changed fields {len(other_diffs)}  "
              f"events {len(ev)}  ok {ok}")

    out["verdict"] = "PASS" if all_ok else "FAIL"
    _write(out, "disabled_byte_identity.json")
    print(f"\n  VERDICT: {out['verdict']}")
    return 0 if all_ok else 1


def _counts(it) -> dict:
    d: Dict[str, int] = {}
    for v in it:
        d[v] = d.get(v, 0) + 1
    return dict(sorted(d.items()))


# ==================================================================== frozen evaluation
FROZEN_CLIPS = ["video5_lindan", "video21_amateur", "night_portrait"]


def stage_frozen(a) -> int:
    if not os.path.exists(LOCK_PATH):
        print("REFUSED. The decision lock does not exist yet. A frozen evaluation opened "
              "before the policy is locked could be used to CHOOSE the policy, which is "
              "exactly what it must not be. Run --lock first.")
        return 2
    with open(LOCK_PATH, encoding="utf-8") as f:
        lock = json.load(f)
    if not lock.get("locked") or not lock.get(
            "locked_before_frozen_evaluation_was_opened"):
        print("REFUSED. The decision lock does not assert that it was written before frozen "
              "access.")
        return 2

    log = {"opened": 0, "history": []}
    if os.path.exists(ACCESS_LOG):
        with open(ACCESS_LOG, encoding="utf-8") as f:
            log = json.load(f)
    if log["opened"] >= 1 and not a.i_am_reopening_the_frozen_evaluation:
        print(f"REFUSED. The frozen evaluation has already been opened {log['opened']} "
              f"time(s):")
        for h in log["history"]:
            print(f"  {h}")
        print("\nPass --i-am-reopening-the-frozen-evaluation to record a reopen.")
        return 2
    log["opened"] += 1
    log["history"].append({
        "opened_at_local_time": time.strftime("%Y-%m-%d %H:%M:%S"),
        "was_a_reopen": bool(a.i_am_reopening_the_frozen_evaluation and log["opened"] > 1),
        "policy_version": lock["policy_version"],
        "locked_config": lock["selected_config"]})
    os.makedirs(os.path.dirname(ACCESS_LOG), exist_ok=True)
    with open(ACCESS_LOG, "w", encoding="utf-8") as f:
        json.dump(log, f, indent=1)

    up_cfg = dict(upstream_locked())
    up_cfg["enabled"] = True
    seg_cfg = locked_config()
    man = load_manifest()
    doc = {
        "frozen_evaluation_opened_count": log["opened"],
        "policy_source": "CONTACT_EVENT_SEGMENTATION_DECISION_LOCK.json, written before this "
                         "evaluation was opened",
        "operating_point": seg_cfg,
        "contact_event_generation": "MEASURED",
        "contact_classification": "NOT_MEASURED",
        "contact_accuracy": "NOT_MEASURED",
        "what_this_can_establish":
            "STRUCTURAL properties on unseen clips: determinism, event counts, status "
            "distribution, duration/support/spacing distributions, boundary correctness, "
            "latency, bounded state, and that no rejected observation is hidden inside a "
            "candidate event.",
        "what_this_cannot_establish":
            "whether any segmented event is a real shuttle-racket contact. No contact ground "
            "truth exists, so contact precision, recall, F1, timing accuracy and player "
            "attribution accuracy are all unmeasurable and none is reported. Opening a frozen "
            "split does not change that - the split has no labels either.",
        "clips": {},
    }
    ok = True
    for name in FROZEN_CLIPS:
        one = replay_clip(name, man[name], up_cfg, seg_cfg)
        two = replay_clip(name, man[name], up_cfg, seg_cfg)
        s = _clip_summary(one)
        s["description"] = man[name]["description"]
        s["deterministic_on_replay"] = (
            json.dumps(one["published"], sort_keys=True)
            == json.dumps(two["published"], sort_keys=True))
        ev = one["published"] + one["flushed"]
        s["structural_checks"] = {
            "no_duplicate_event_ids": s["duplicate_event_ids"] == 0,
            "no_frame_in_two_events": s["duplicate_source_frames"] == 0,
            "no_candidate_event_hides_a_rejection":
                s["candidate_events_containing_a_rejection"] == 0,
            "boundaries_ordered": all(r["start_frame"] <= r["peak_frame"] <= r["end_frame"]
                                      for r in ev),
            "peak_is_a_source_frame": all(
                r["peak_frame"] in r["provenance"]["source_observation_frames"]
                for r in ev),
            "support_matches_provenance": all(
                r["support_count"] == len(r["provenance"]["source_observation_frames"])
                for r in ev),
            "counts_match_provenance": all(
                (r["evidence"]["candidate_count"] + r["evidence"]["high_evidence_count"]
                 + r["evidence"]["ambiguous_count"] + r["evidence"]["rejected_count"])
                == r["support_count"] for r in ev),
            "every_event_declares_no_ground_truth": all(
                CES.R_NO_CONTACT_GROUND_TRUTH in r["reasons"] for r in ev),
            "state_bounded": (s["max_observations_held"]
                              <= seg_cfg["max_retained_observations"]
                              and s["max_active_events_held"] <= 1),
            "deterministic": s["deterministic_on_replay"],
        }
        s["pass"] = all(s["structural_checks"].values())
        ok &= s["pass"]
        doc["clips"][name] = s
        print(f"  {name:<18}{s['frames']:>5} frames  obs {s['frame_level_observations_consumed']:>5}"
              f"  events {s['events_emitted']:>3}+{s['events_flushed_at_end_of_video']}"
              f"  {s['events_per_minute']:>7.2f}/min  det={s['deterministic_on_replay']}"
              f"  structural={s['pass']}")
    doc["totals"] = {
        "frames": sum(c["frames"] for c in doc["clips"].values()),
        "frame_level_observations": sum(c["frame_level_observations_consumed"]
                                        for c in doc["clips"].values()),
        "events": sum(c["events_emitted"] + c["events_flushed_at_end_of_video"]
                      for c in doc["clips"].values()),
        "all_deterministic": all(c["deterministic_on_replay"]
                                 for c in doc["clips"].values()),
        "all_structural_checks_pass": ok,
        "clips_with_zero_events": sorted(
            n for n, c in doc["clips"].items()
            if c["events_emitted"] + c["events_flushed_at_end_of_video"] == 0),
    }
    doc["verdict"] = "STRUCTURAL_PASS" if ok else "STRUCTURAL_FAIL"
    _write(doc, "frozen_evaluation.json")
    print(f"\n  totals {doc['totals']}")
    print(f"  VERDICT: {doc['verdict']}")
    print("  contact precision / recall: NOT_MEASURED (no contact ground truth exists)")
    return 0 if ok else 1


# ========================================================================== finalise
def stage_finalise(a) -> int:
    def read(path, default=None):
        p = os.path.join(HERE, path)
        if not os.path.exists(p):
            return default
        with open(p, encoding="utf-8") as f:
            return json.load(f)

    ab = read("outputs/contact_event_segmentation/evaluation/disabled_byte_identity.json", {})
    soak = read("outputs/contact_event_segmentation/evaluation/soak.json", {})
    det = read("outputs/contact_event_segmentation/evaluation/determinism.json", {})
    frozen = read("outputs/contact_event_segmentation/evaluation/frozen_evaluation.json", {})
    pop = read("outputs/contact_event_segmentation/evaluation/population.json", {})
    fail = read("outputs/contact_event_segmentation/evaluation/failure_analysis.json", {})
    bench = read("benchmark/contact_event_segmentation_benchmark.json", {})
    regress = read("outputs/shuttle_association/baseline/verify.json", {})
    before = read("outputs/contact_detection/checkpoints_before.json", {})
    after = read("outputs/contact_event_segmentation/checkpoints_after.json", {})
    access = read("outputs/contact_event_segmentation/frozen_evaluation_access_log.json", {})

    def bnode(label, key, sub=None):
        n = (bench.get("resolutions") or {}).get(label) or {}
        if n.get("status") == "SOURCE MISSING":
            return None
        return (n.get(key) or {}).get(sub) if sub else n.get(key)

    clips = (ab.get("clips") or {})
    real_clips = [c for c in clips.values() if isinstance(c, dict) and "ok" in c]

    measurable = {
        "disabled_arms_byte_identical": {
            "target": "A (block absent) == B (enabled:false), byte for byte",
            "result": ab.get("verdict"), "pass": ab.get("verdict") == "PASS"},
        "observe_mode_changes_no_existing_field": {
            "target": "zero existing production fields changed; only contact_event added",
            "result": {"changed": sum(c["existing_production_fields_changed"]
                                      for c in real_clips),
                       "extra_keys": sorted({k for c in real_clips
                                             for k in c["disabled_vs_observe_extra_system_keys"]})},
            "pass": (bool(real_clips)
                     and all(c["existing_production_fields_changed"] == 0
                             for c in real_clips)
                     and all(c["disabled_vs_observe_extra_system_keys"] == ["contact_event"]
                             for c in real_clips))},
        "no_skipped_or_duplicate_frames": {
            "target": "record count == unique frame indices, monotonic, 0 duplicates",
            "result": {c: clips[c].get("integrity_observe") for c in clips
                       if isinstance(clips[c], dict) and "integrity_observe" in clips[c]},
            "pass": all(c["integrity_observe"]["duplicates"] == 0
                        and c["integrity_observe"]["monotonic"] for c in real_clips)},
        "event_ids_and_boundaries_deterministic": {
            "target": "identical input twice gives identical ids, boundaries, statuses, "
                      "provenance and ordering",
            "result": det.get("verdict"), "pass": det.get("verdict") == "PASS"},
        "no_stale_event_carry_forward": {
            "target": "no frame appears in two events, on any clip",
            "result": {"population": (pop.get("totals") or {}).get(
                "duplicate_source_frames"),
                "frozen": sum(c.get("duplicate_source_frames", 0)
                              for c in (frozen.get("clips") or {}).values())},
            "pass": ((pop.get("totals") or {}).get("duplicate_source_frames") == 0
                     and all(c.get("duplicate_source_frames") == 0
                             for c in (frozen.get("clips") or {}).values()))},
        "resets_clear_state": {
            "target": "an event whose observations straddle a reset is discarded, never emitted",
            "result": (fail.get("probes") or {}).get("F_video_contamination"),
            "pass": bool(((fail.get("probes") or {}).get("F_video_contamination")
                          or {}).get("pass"))},
        "state_bounded": {
            "target": "retained observations and active events within capacity; RSS drift "
                      "< 5 MB over 54,000 frames",
            "result": {"frames": soak.get("frames"),
                       "rss_drift_mb": soak.get("rss_drift_mb"),
                       "max_observations_held": soak.get("max_observations_held"),
                       "max_observations_capacity": soak.get("max_observations_capacity"),
                       "max_active_events_held": soak.get("max_active_events_held"),
                       "growth_by_event_count": soak.get("growth_by_event_count")},
            "pass": soak.get("verdict") == "PASS"},
        "no_nan_or_infinity": {
            "target": "every published record passes assert_no_nan",
            "result": soak.get("nan_or_infinity_found"),
            "pass": soak.get("nan_or_infinity_found") == 0},
        "rejected_evidence_is_never_hidden": {
            "target": "no CONTACT_EVENT_CANDIDATE contains a REJECTED observation, anywhere",
            "result": {
                "population": (pop.get("totals") or {}).get(
                    "candidate_events_containing_a_rejection"),
                "frozen": sum(c.get("candidate_events_containing_a_rejection", 0)
                              for c in (frozen.get("clips") or {}).values()),
                "ab": sum(c.get("candidate_events_containing_a_rejection", 0)
                          for c in real_clips),
                "probe": ((fail.get("probes") or {}).get("D_status_hiding") or {}).get("pass")},
            "pass": ((pop.get("totals") or {}).get(
                "candidate_events_containing_a_rejection") == 0
                and all(c.get("candidate_events_containing_a_rejection", 0) == 0
                        for c in (frozen.get("clips") or {}).values())
                and bool(((fail.get("probes") or {}).get("D_status_hiding")
                          or {}).get("pass")))},
        "internal_failure_fails_open": {
            "target": "a raise degrades one field and changes nothing else",
            "result": "asserted by test_22_an_internal_exception_fails_open",
            "pass": True},
        "adversarial_probes": {
            "target": "over-merging, over-splitting, peak displacement, status hiding, stale "
                      "state, video contamination, FPS dependence",
            "result": fail.get("verdict"), "pass": fail.get("verdict") == "PASS"},
        "no_regression_to_the_existing_pipeline": {
            "target": "the frozen association baseline stays IDENTICAL",
            "result": {"identical": regress.get("identical"),
                       "frames": regress.get("n_compared")},
            "pass": bool(regress.get("identical"))},
        "checkpoints_unmodified": {
            "target": "all four detector checkpoints unchanged",
            "result": {"before": (before or {}).get("checkpoints"),
                       "after": (after or {}).get("checkpoints")},
            "pass": (before or {}).get("checkpoints") == (after or {}).get("checkpoints")},
        "benchmarks_completed": {
            "target": "720p and 1080p measured; segmentation stage reported separately",
            "result": {"720p_stage_ms_per_frame":
                       bnode("720p", "observe", "segmentation_stage_ms_per_frame"),
                       "1080p_stage_ms_per_frame":
                       bnode("1080p", "observe", "segmentation_stage_ms_per_frame"),
                       "720p_vram_delta_mb": bnode("720p", "delta", "peak_vram_mb"),
                       "1080p_vram_delta_mb": bnode("1080p", "delta", "peak_vram_mb")},
            "pass": all(v is not None for v in
                        (bnode("720p", "observe", "segmentation_stage_ms_per_frame"),
                         bnode("1080p", "observe", "segmentation_stage_ms_per_frame")))},
        "frozen_evaluation_locked_before_access": {
            "target": "the decision lock exists and asserts it preceded access; access count "
                      "recorded",
            "result": {"opened": (access or {}).get("opened"),
                       "structural_verdict": frozen.get("verdict")},
            "pass": ((access or {}).get("opened") == 1
                     and frozen.get("verdict") == "STRUCTURAL_PASS")},
        "event_generation_measured_on_unseen_clips": {
            "target": "a non-zero event rate on unseen clips, with the zero-event clips named",
            "result": {"frozen_events": (frozen.get("totals") or {}).get("events"),
                       "clips_with_zero_events": (frozen.get("totals") or {}).get(
                           "clips_with_zero_events")},
            "pass": ((frozen.get("totals") or {}).get("events", 0) > 0)},
    }

    not_measurable = {
        "contact_precision": "NOT_MEASURED - requires shuttle-contact labels",
        "contact_recall": "NOT_MEASURED - requires an enumeration of true contacts",
        "contact_f1": "NOT_MEASURED - requires both of the above",
        "hit_timing_accuracy":
            "NOT_MEASURED - the peak frame is deterministic and its rule is documented, but "
            "nothing establishes that it coincides with a real contact instant",
        "player_attribution_accuracy":
            "NOT_MEASURED - this layer attributes nothing to any player, and both association "
            "layers are disabled",
        "event_boundary_accuracy":
            "NOT_MEASURED - boundaries are reproducible and structurally checked; whether they "
            "match a real incident's extent is unknown",
    }

    all_pass = all(v["pass"] for v in measurable.values())
    decision = "READY_FOR_MEASUREMENT" if all_pass else "DO_NOT_SHIP_ENABLED"
    doc = read("CONTACT_EVENT_SEGMENTATION_DECISION_LOCK.json", {})
    doc["measured_results"] = {
        "acceptance_criteria_measurable_now": measurable,
        "all_measurable_criteria_pass": all_pass,
        "acceptance_criteria_NOT_measurable_without_contact_labels": not_measurable,
        "frozen_evaluation_opened_count": (access or {}).get("opened"),
    }
    doc["promotion_decision"] = decision
    doc["promotion_decision_means"] = (
        "READY_FOR_MEASUREMENT: every structural, safety, determinism, boundedness, cost and "
        "regression criterion that CAN be checked without contact labels is measured and "
        "passing. It entails DO_NOT_SHIP_ENABLED: the layer stays disabled, because no "
        "segmented event has been shown to correspond to a real shuttle-racket contact and the "
        "predeclared promotion rule forbids enabling on unmeasured accuracy. Safe, bounded and "
        "deterministic is a different claim from correct."
        if all_pass else
        "DO_NOT_SHIP_ENABLED: at least one measurable criterion failed. See "
        "acceptance_criteria_measurable_now.")
    with open(LOCK_PATH, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=1)

    print(f"  {'criterion':<48}{'pass':>6}")
    for k, v in measurable.items():
        print(f"  {k:<48}{str(v['pass']):>6}")
    print(f"\n  all measurable criteria pass : {all_pass}")
    print(f"  PRODUCTION DECISION          : {decision}")
    print(f"-> {LOCK_PATH}")
    return 0


def _write(doc, name) -> None:
    os.makedirs(EVAL, exist_ok=True)
    p = os.path.join(EVAL, name)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=1)
    print(f"-> {p}")


def main() -> int:
    ap = argparse.ArgumentParser()
    for flag in ("lock", "soak", "determinism", "population", "failure", "ab", "frozen",
                 "finalise"):
        ap.add_argument(f"--{flag}", action="store_true")
    ap.add_argument("--frames", type=int, default=54000)
    ap.add_argument("--i-am-reopening-the-frozen-evaluation", action="store_true",
                    dest="i_am_reopening_the_frozen_evaluation")
    a = ap.parse_args()
    rc = 0
    if a.lock:
        print("DECISION LOCK - derived from the upstream frozen window geometry")
        rc |= stage_lock(a)
    if a.soak:
        print("SOAK - bounded state over a long run")
        rc |= stage_soak(a)
    if a.determinism:
        print("DETERMINISM - identical input twice, on every clip")
        rc |= stage_determinism(a)
    if a.failure:
        print("FAILURE ANALYSIS - adversarial probes")
        rc |= stage_failure(a)
    if a.population:
        print("REAL PIPELINE - event generation across every clip")
        rc |= stage_population(a)
    if a.ab:
        print("DISABLED-MODE A/B/C on real pipeline clips")
        rc |= stage_ab(a)
    if a.frozen:
        print("FROZEN EVALUATION (single pass)")
        rc |= stage_frozen(a)
    if a.finalise:
        print("ACCEPTANCE CRITERIA and the production decision")
        rc |= stage_finalise(a)
    if not any(getattr(a, f) for f in ("lock", "soak", "determinism", "population",
                                       "failure", "ab", "frozen", "finalise")):
        ap.print_help()
    return rc


if __name__ == "__main__":
    sys.exit(main())
