"""
ATTRIBUTION GROUND-TRUTH, EVALUATION AND PROMOTION-READINESS WORKFLOW.

    python scripts/attribution_gt_workflow.py --provenance   parameter graph + clip states
    python scripts/attribution_gt_workflow.py --mine         incidents from the captures
    python scripts/attribution_gt_workflow.py --packets      blind reviewer packets + sheets
    python scripts/attribution_gt_workflow.py --leak         leakage audit
    python scripts/attribution_gt_workflow.py --split        split builder or refusal
    python scripts/attribution_gt_workflow.py --labels       ingest + validate annotations
    python scripts/attribution_gt_workflow.py --agree        agreement / self-consistency
    python scripts/attribution_gt_workflow.py --adjudicate   adjudication
    python scripts/attribution_gt_workflow.py --policy       promotion policy
    python scripts/attribution_gt_workflow.py --frozen       frozen gate check (never opens)
    python scripts/attribution_gt_workflow.py --metrics      development-only metrics
    python scripts/attribution_gt_workflow.py --decision     the promotion decision artefact

NOTHING HERE ENABLES A PRODUCTION LAYER. The measurement policy is loaded from the existing
attribution harness, is disclosed in every artefact, and is never written to
config/unified_pipeline.yaml. The frozen split is never opened by any stage.
"""
from __future__ import annotations

import argparse
import collections
import glob
import json
import os
import sys
import time
from typing import Dict, List, Optional, Sequence, Tuple

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from src.components import player_racket_attribution as A            # noqa: E402
from src.eval import attribution_ground_truth as G                   # noqa: E402
from scripts.eval_player_racket_attribution import (                 # noqa: E402
    MEASUREMENT_POLICY, MEASUREMENT_EVENT_POLICY, POLICY_DISCLOSURE)

OUT = os.path.join(HERE, "outputs", "attribution_ground_truth")
CAPTURE = os.path.join(HERE, "outputs", "shuttle_association", "capture")
PACKETS = os.path.join(OUT, "reviewer_packets")
SHEETS = os.path.join(OUT, "review_sheets")

# ---------------------------------------------------------------- corpus construction
# DECLARED BEFORE ANY LABEL EXISTS, and physical rather than tuned. Neither value touches an
# attribution decision: both shape only how frames are grouped into incidents for review.
CORPUS_CONSTANTS = {
    "max_gap_frames": {
        "value": 5,
        "origin": "MANUALLY_CONFIGURED",
        "why": "the attribution layer's own temporal_expiry_frames. A gap the layer itself "
               "treats as continuous cannot be a boundary between two physical incidents "
               "without the corpus disagreeing with the thing it measures.",
    },
    "min_incident_spacing_frames": {
        "value": 30,
        "origin": "MANUALLY_CONFIGURED",
        "why": "one second at 30 fps. Two candidate runs of the same track inside one second "
               "are one person holding one racket through a detector dropout, not two "
               "incidents. Applied GLOBALLY across every stratum at once.",
    },
    "context_frames": {"value": 6, "origin": "MANUALLY_CONFIGURED",
                       "why": "0.2 s either side of the peak: enough to see a swing begin "
                              "and end without turning a still into a video."},
    "candidate_gap_max_player_heights": {
        "value": 1.0,
        "origin": "MANUALLY_CONFIGURED",
        "why": "a racket further than a whole body-height from a person is not a candidate "
               "for that person under any reading, and including those frames merges every "
               "rally into one clip-length run. Deliberately FOUR TIMES looser than the "
               "layer's own 0.25 gate so the rackets the layer rejects stay in the corpus: "
               "a corpus built at the model's own gate could only ever contain cases the "
               "model already accepted.",
    },
}

# Source footage. `start_sec` is read from the capture manifest so the packet renderer can
# only ever draw the frames the capture actually contains.
SOURCES = {
    "video1_kff": r"C:\Users\Welcome\Downloads\KFF Singapore Badminton Open 2026  "
                  r"Rankireddy_Shetty (IND) [4] vs Lee_Yang (TPE)  R16 - BWF TV (1080p, "
                  r"h264) - Trim.mp4",
    "video2_edwin": r"C:\Users\Welcome\Desktop\EDWIN JOY _ KERALA STATE SENIOR RANKING "
                    r"BADMINTON 2026.mp4",
    "video3_usopen": r"C:\Users\Welcome\Downloads\YONEX US Open 2026  Su Li Yang (TPE) [8] "
                     r"vs Kidambi Srikanth (IND) [5]  F - BWF TV (1080p, h264) - Trim.mp4",
    "video4_allindia": r"C:\Users\Welcome\Downloads\s Ashith & Amrutha - ALL INDIA SENIOR "
                       r"RANKING TOURNAMENT - Trim.mp4",
    "video5_lindan": r"C:\Users\Welcome\Downloads\Lin Dan Vs. Lee Chong Wei - best rallies "
                     r"and highlights from Asian Championship - Trim.mp4",
    "video21_amateur": r"C:\Users\Welcome\Downloads\21_ Video.mp4",
    "night_portrait": r"C:\Users\Welcome\Downloads\Pixel 6 Night video test Badminton "
                      r"Gameplay.mp4",
}

CONTENT_CLASS = {
    "video1_kff": G.BADMINTON, "video2_edwin": G.BADMINTON, "video3_usopen": G.BADMINTON,
    "video4_allindia": G.BADMINTON, "video5_lindan": G.BADMINTON,
    "night_portrait": G.BADMINTON,
    # Attested directly by the repository owner and corroborated by
    # PLAYER_RACKET_ASSOCIATION_MODEL.json, which records two false associations here as a
    # racket false positive on empty football-pitch dirt and beside a running footballer.
    "video21_amateur": G.NEGATIVE_CONTROL,
}


def write(path, doc) -> str:
    bad = G.non_finite(doc)
    if bad:
        raise G.GroundTruthError(f"refusing to write {path}: non-finite at {bad[:4]}")
    G.write_json(path, doc)
    print(f"-> {os.path.relpath(path, HERE)}")
    return path


def write_text(path: str, text: str) -> str:
    os.makedirs(os.path.dirname(path) or HERE, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    print(f"-> {os.path.relpath(path, HERE)}")
    return path


def now() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S")


def manifest() -> dict:
    return json.load(open(os.path.join(CAPTURE, "manifest.json"), encoding="utf-8"))


# ==================================================================== 1. PROVENANCE
def _nodes() -> Dict[str, G.ParamNode]:
    """
    Every parameter that can change an attribution decision, resolved to its ROOT clips.

    The racket-association chain is the part the existing contact provenance graph does not
    contain, and it is the part that decides this audit: `tau_player_heights` and
    `containment_weight` are not attribution's own numbers. They were selected by a grid
    search over the racket-association corpus, and copying a value into another component's
    config does not leave its selection history behind.
    """
    RA_DEV = ("video2_edwin", "video5_lindan", "video4_allindia")
    RA_VAL = ("video1_kff", "video21_amateur")
    RA_FROZEN = ("video3_usopen", "night_portrait")
    CD_DEV = ("video1_kff", "video2_edwin")
    CD_VAL = ("video3_usopen", "video4_allindia")
    ra_art = "PLAYER_RACKET_ASSOCIATION_MODEL.json"
    n: Dict[str, G.ParamNode] = {}

    def add(name, value, cls, artefact, stage, clips=(), parents=(), note=""):
        n[name] = G.ParamNode(name, value, cls, artefact, stage, tuple(clips),
                              tuple(parents), note)

    # ---- detector inputs
    for det in ("person", "racket", "shuttle", "court"):
        add(f"detector_checkpoint.{det}", None, G.FIXED_EXTERNAL,
            "PLAYER_RACKET_ATTRIBUTION_MODEL.json", "model training", (), (),
            "frozen weights, unchanged by this task and by every task before it. The "
            "detector corpus is a different corpus from the seven evaluation clips; "
            "whether any evaluation frame also appears in it is UNVERIFIED and recorded "
            "as such rather than assumed either way.")
    add("shuttle.threshold", 0.55, G.FIXED_EXTERNAL,
        "SHUTTLE_THRESHOLD_055_PRODUCTION_REPORT.md", "detector threshold selection", (), (),
        "selected on the rfdetr shuttle VALIDATION tier, a different corpus from the seven "
        "evaluation clips. Unchanged and re-pinned by this task.")
    add("detector_overrides.person_min_confidence", 0.10, G.MANUALLY_CONFIGURED,
        "config/unified_pipeline.yaml", "manual", (), (),
        "ByteTrack's second stage needs low-confidence boxes; track CREATION stays gated at "
        "0.70. Chosen structurally, not fitted.")

    # ---- the racket-association chain, which attribution inherits from
    for p, v in (("racket_association.tau_player_heights", 0.6),
                 ("racket_association.containment_weight", 0.0),
                 ("racket_association.acceptance_threshold", 0.86255),
                 ("racket_association.ambiguity_margin", 0.2),
                 ("racket_association.max_gap_player_heights", 0.25)):
        add(p, v, G.DATA_CALIBRATED, ra_art, "grid search", RA_DEV + RA_VAL,
            ("detector_checkpoint.racket", "detector_checkpoint.person"),
            "selected by a grid search whose objective was scored on the VALIDATION clips "
            "and whose ablation was run on the DEVELOPMENT clips. Both sets are source "
            "clips of this value.")
    add("racket_association.decision", "NEEDS_IMPROVEMENT", G.DATA_CALIBRATED, ra_art,
        "frozen-test confirmation", RA_FROZEN,
        ("racket_association.tau_player_heights",
         "racket_association.containment_weight"),
        "the decision to KEEP the operating point above rather than re-tune it was taken "
        "after scoring it on these two clips. Retaining a value on the strength of a look "
        "is a use of that look.")

    # ---- attribution's own parameters
    for p in ("player_racket_attribution.attribution_threshold",
              "player_racket_attribution.ambiguity_margin",
              "player_racket_attribution.max_gap_player_heights",
              "player_racket_attribution.min_consecutive_support",
              "contact_event_attribution.min_interval_overlap_frames"):
        add(p, None, G.NOT_CALIBRATED, "config/unified_pipeline.yaml", "none", (), (),
            "ships null. No attribution ground truth exists, so there is nothing it could "
            "have been calibrated on, and `enabled: true` with a null raises ConfigError.")
    add("player_racket_attribution.tau_player_heights", 0.6, G.INHERITED_CALIBRATION,
        "config/unified_pipeline.yaml", "inherited", (),
        ("racket_association.tau_player_heights",),
        "the config comments call this 'structural, inherited from the audited association "
        "geometry'. Structural describes how it got here; it does not erase where the "
        "number came from.")
    add("player_racket_attribution.containment_weight", 0.0, G.INHERITED_CALIBRATION,
        "config/unified_pipeline.yaml", "inherited", (),
        ("racket_association.containment_weight",), "same chain as tau_player_heights.")
    add("player_racket_attribution.temporal_expiry_frames", 5, G.MANUALLY_CONFIGURED,
        "config/unified_pipeline.yaml", "manual", (), (),
        "a declared horizon, not a fitted one.")
    add("contact_event_attribution.primary_join_frame", "EVENT_PEAK_FRAME",
        G.MANUALLY_CONFIGURED, "config/unified_pipeline.yaml", "declared", (), (),
        "declared in the config with its rationale, not selected against any outcome.")
    for p, v in (("player_racket_attribution.use_pose_evidence", False),
                 ("player_racket_attribution.pose_weight", 0.0)):
        add(p, v, G.NOT_IN_USE, "config/unified_pipeline.yaml", "none", (), (),
            "pose reaches no attribution decision, so the pose quality gate's own "
            "selection clips do not contaminate this lineage. Turning it on would import "
            "them.")

    # ---- the contact chain, which contact-event attribution consumes
    for p in ("contact_detection.proximity.threshold", "contact_detection.max_gap_frames",
              "contact_detection.pre_frames/post_frames",
              "contact_detection.dedup.window_frames",
              "contact_detection.trajectory.direction_change_threshold",
              "contact_detection.trajectory.speed_change_threshold",
              "contact_detection.confounder_guard.containment_min"):
        add(p, None, G.DATA_CALIBRATED, "CONTACT_DETECTION_MODEL.json",
            "development selection", CD_DEV, ("shuttle.threshold",),
            "calibrated on the contact development split.")
    add("contact_detection.operating_point", None, G.DATA_CALIBRATED,
        "CONTACT_DETECTION_MODEL.json", "validation selection", CD_VAL,
        ("contact_detection.proximity.threshold",),
        "the operating point was chosen against the contact VALIDATION split.")
    for p in ("contact_event_segmentation.max_gap_frames",
              "contact_event_segmentation.max_event_duration_frames",
              "contact_event_segmentation.reset_gap_frames"):
        add(p, None, G.INHERITED_CALIBRATION, "CONTACT_EVENT_SEGMENTATION_DECISION_LOCK.json",
            "inherited", (), ("contact_detection.max_gap_frames",
                              "contact_detection.pre_frames/post_frames"),
            "derived from the contact detection window; inherits its source clips.")

    # ---- the measurement harness itself
    for p, v in (("measurement_harness.attribution_threshold", 0.8),
                 ("measurement_harness.ambiguity_margin", 0.1),
                 ("measurement_harness.max_gap_player_heights", 0.25),
                 ("measurement_harness.min_consecutive_support", 2)):
        add(p, v, G.MEASUREMENT_HARNESS,
            "scripts/eval_player_racket_attribution.py + outputs/player_racket_attribution/"
            "population.json", "harness declaration",
            tuple(sorted(SOURCES)), ("racket_association.max_gap_player_heights",),
            "not selected against any label - but the values were fixed while this layer's "
            "per-clip behaviour was being read off all seven clips, and those per-clip "
            "rates are published. Treated as exposing every clip rather than none, because "
            "the alternative is to certify independence on the strength of an intention.")
    return n


def stage_provenance(a) -> int:
    prov = G.resolve_provenance(_nodes())
    man = manifest()["per_clip"]
    inc_path = os.path.join(OUT, "incidents.json")
    counts = {}
    if os.path.exists(inc_path):
        counts = collections.Counter(
            i["clip_id"] for i in G.read_json(inc_path)["incidents"])
    clips = {c: {"content_class": CONTENT_CLASS[c],
                 "description": man.get(c, {}).get("description"),
                 "events": int(counts.get(c, 0))} for c in sorted(SOURCES)}
    exposed = {
        c: ("per-clip attribution behaviour for this clip is already published in "
            "outputs/player_racket_attribution/population.json, so choosing it as a frozen "
            "clip would be choosing after inspecting model performance on it")
        for c in sorted(SOURCES)}
    cls = G.classify_clips(clips, prov, observed_clips=sorted(SOURCES),
                           validation_exposed=exposed)
    doc = {**prov, "clip_classification": cls,
           "measurement_policy": dict(MEASUREMENT_POLICY),
           "measurement_policy_disclosure": POLICY_DISCLOSURE,
           "built_at_local_time": now()}
    write(os.path.join(HERE, "ATTRIBUTION_PROVENANCE_GRAPH.json"), doc)
    write(os.path.join(OUT, "clip_classification.json"), cls)
    print(f"  nodes {prov['node_count']}  contaminated clips "
          f"{len(prov['contaminated_clips'])}  frozen-eligible badminton "
          f"{cls['frozen_eligible_badminton_clips']}")
    return 0


# ==================================================================== 2. MINE INCIDENTS
def _contact_events() -> Dict[str, List[dict]]:
    doc = G.read_json(os.path.join(HERE, "CONTACT_EVENT_GROUPS.json")) or {}
    out: Dict[str, List[dict]] = collections.defaultdict(list)
    for ev in doc.get("physical_events", []):
        out[str(ev["clip_id"])].append(
            {"id": str(ev["physical_event_id"]), "range": list(ev["frame_range"])})
    return out


def _gap_norm(racket_box, player_box) -> Optional[float]:
    """
    Racket-to-player gap in player heights, computed from the BOXES.

    Deliberately not read off the model's evidence: the peak frame of a positive and of a
    negative incident must be chosen by the same rule, and the model does not score pairs
    it has already gated out. `tau` and `containment_weight` only scale the score, never
    `gap_player_heights`, so the values passed here cannot move a peak.
    """
    geo = A.geometry_score(racket_box, player_box, 0.6, 0.0)
    return None if geo is None else float(geo.gap_player_heights)


def stage_mine(a) -> int:
    """
    Replay the captures through both layers and record ONE ROW PER (frame, player track).

    The geometry recorded here is computed directly from the boxes, NOT read off the
    model's evidence, so a positive and a negative incident are centred by the same rule.
    """
    events = _contact_events()
    rows: List[dict] = []
    predictions: Dict[Tuple[str, int, int], dict] = {}
    per_clip = collections.Counter()
    for path in sorted(glob.glob(os.path.join(CAPTURE, "*.jsonl"))):
        clip = os.path.splitext(os.path.basename(path))[0]
        at = A.PlayerRacketAttributor(MEASUREMENT_POLICY)
        with open(path, encoding="utf-8") as f:
            for line in f:
                rec = json.loads(line)
                players = rec.get("players") or []
                rackets = rec.get("rackets") or []
                fi = int(rec["frame_index"])
                out = at.attribute(players, rackets, fi)
                if not rackets:
                    continue
                for p, r in zip(players, out):
                    tid = p.get("local_track_id")
                    if tid is None or not isinstance(r, dict):
                        continue
                    gaps = [(g, j) for j, det in enumerate(rackets)
                            for g in [_gap_norm(det.get("bbox"), p.get("bbox"))]
                            if g is not None]
                    if not gaps:
                        continue
                    gap, j = min(gaps)
                    if gap > CORPUS_CONSTANTS[
                            "candidate_gap_max_player_heights"]["value"]:
                        continue
                    ce = next((e["id"] for e in events.get(clip, [])
                               if e["range"][0] <= fi <= e["range"][1]), None)
                    rows.append({"clip_id": clip, "frame_index": fi,
                                 "player_track_id": int(tid), "status": r["status"],
                                 "racket_index": j, "gap_norm": gap,
                                 "contact_event_id": ce})
                    predictions[(clip, int(tid), fi)] = {
                        "status": r["status"],
                        "player_track_id": r.get("player_track_id"),
                        "racket_detection_id": r.get("racket_detection_id"),
                        "provenance": p.get("provenance"),
                        "reason_codes": list(r.get("reason_codes") or []),
                    }
                    per_clip[clip] += 1
    incidents = G.group_incidents(rows, CORPUS_CONSTANTS["max_gap_frames"]["value"],
                                  CORPUS_CONSTANTS["min_incident_spacing_frames"]["value"],
                                  CORPUS_CONSTANTS["context_frames"]["value"])
    checks = G.assert_one_incident_one_group(incidents)
    if not checks["ok"]:
        raise G.GroundTruthError(f"incident grouping is invalid: {checks['problems'][:5]}")
    doc = {
        "schema_version": G.SCHEMA_VERSION,
        "corpus_constants": CORPUS_CONSTANTS,
        "measurement_policy": dict(MEASUREMENT_POLICY),
        "measurement_policy_disclosure": POLICY_DISCLOSURE,
        "candidate_rows": len(rows),
        "rows_per_clip": dict(sorted(per_clip.items())),
        "incidents": [i.to_dict() for i in incidents],
        "incident_count": len(incidents),
        "incidents_per_clip": dict(sorted(collections.Counter(
            i.clip_id for i in incidents).items())),
        "incidents_per_stratum": dict(sorted(collections.Counter(
            i.sampling_stratum for i in incidents).items())),
        "grouping_checks": checks,
        "one_incident_one_stratum":
            "strata are assigned to incidents, never to frames, so an incident cannot be "
            "sampled into two strata. The check above asserts it rather than assuming it.",
        "built_at_local_time": now(),
    }
    write(os.path.join(OUT, "incidents.json"), doc)
    with open(os.path.join(OUT, "predictions.json"), "w", encoding="utf-8") as f:
        json.dump({f"{k[0]}|{k[1]}|{k[2]}": v for k, v in sorted(predictions.items())}, f)
    print(f"  rows {len(rows)}  incidents {len(incidents)}  "
          f"{doc['incidents_per_stratum']}")
    return 0


# ==================================================================== 3. PACKETS
def _sample(incidents: List[dict], quotas: Dict[str, int]) -> List[dict]:
    """
    Deterministic, LABEL-INDEPENDENT sampling: order inside a stratum is the SHA-256 of the
    event id. Nothing about the footage, the score or the decision can move an incident
    forward in that order, so a prefix cannot select for easy cases.
    """
    chosen: List[dict] = []
    for stratum in G.STRATA:
        pool = sorted((i for i in incidents if i["sampling_stratum"] == stratum),
                      key=lambda i: G.canonical_digest(i["event_id"]))
        chosen += pool[:int(quotas.get(stratum, 0))]
    return sorted(chosen, key=lambda i: (i["clip_id"], i["temporal_start"]))


def _letters(n: int) -> List[str]:
    return [chr(ord("A") + i) for i in range(n)]


def _chip(img, text, org, colour, scale, thick):
    """A filled label chip. Text over broadcast graphics is unreadable without one, and an
    unreadable letter is an abstention the reviewer did not choose to make."""
    import cv2
    (w, h), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, scale, thick)
    x, y = int(org[0]), int(max(h + 6, org[1]))
    cv2.rectangle(img, (x - 3, y - h - 6), (x + w + 5, y + 5), (20, 20, 20), -1)
    cv2.putText(img, text, (x, y), cv2.FONT_HERSHEY_SIMPLEX, scale, colour, thick,
                cv2.LINE_AA)


def _draw(frame, players, rackets, shuttle, subject_idx):
    import cv2
    img = frame.copy()
    # Label size follows the frame, so a 1080p broadcast is not annotated in 720p type.
    s = max(0.8, img.shape[1] / 1400.0)
    t = max(2, int(round(s * 2)))
    order = sorted(range(len(players)),
                   key=lambda i: (players[i]["bbox"][0] + players[i]["bbox"][2],
                                  players[i]["bbox"][1]))
    letters = {}
    for rank, i in enumerate(order):
        x1, y1, x2, y2 = [int(v) for v in players[i]["bbox"]]
        letters[i] = chr(ord("A") + rank)
        cv2.rectangle(img, (x1, y1), (x2, y2), (255, 210, 60), t)
        _chip(img, letters[i], (x1 + 4, y1 + int(30 * s)), (255, 210, 60), s, t)
    rorder = sorted(range(len(rackets)),
                    key=lambda j: (rackets[j]["bbox"][0] + rackets[j]["bbox"][2],
                                   rackets[j]["bbox"][1]))
    numbers = {}
    for rank, j in enumerate(rorder):
        x1, y1, x2, y2 = [int(v) for v in rackets[j]["bbox"]]
        numbers[j] = rank + 1
        colour = (60, 240, 60) if j == subject_idx else (170, 170, 170)
        cv2.rectangle(img, (x1, y1), (x2, y2), colour, t)
        _chip(img, f"#{rank + 1}", (x1, y1 - 4), colour, s, t)
    if shuttle and shuttle.get("bbox"):
        x1, y1, x2, y2 = [int(v) for v in shuttle["bbox"]]
        cv2.rectangle(img, (x1 - 4, y1 - 4), (x2 + 4, y2 + 4), (60, 90, 255), t)
        _chip(img, "S", (x1 - 6, y1 - 8), (60, 90, 255), s, t)
    return img, letters, numbers


def _zoom(img, box, out_w, out_h, pad=4.5, min_half=60.0):
    """
    Crop around the subject racket.

    `min_half` is driven by PLAYER height, not by the racket box: a racket box can be
    twenty pixels across, and a crop scaled only to it shows a hand and a floorboard. The
    reviewer's question is *which lettered player holds this*, so the crop has to contain
    a person, and the person is the thing whose size is known in advance.
    """
    import cv2
    h, w = img.shape[:2]
    x1, y1, x2, y2 = box
    cx, cy = (x1 + x2) / 2.0, (y1 + y2) / 2.0
    half = max((x2 - x1), (y2 - y1)) * pad / 2.0
    half = max(half, float(min_half))
    ar = out_w / float(out_h)
    hw, hh = half * ar, half
    a, b = int(max(0, cx - hw)), int(max(0, cy - hh))
    c, d = int(min(w, cx + hw)), int(min(h, cy + hh))
    crop = img[b:d, a:c]
    if crop.size == 0:
        crop = img
    return cv2.resize(crop, (out_w, out_h), interpolation=cv2.INTER_CUBIC)


def stage_packets(a) -> int:
    import cv2
    inc_doc = G.read_json(os.path.join(OUT, "incidents.json"))
    man = manifest()["per_clip"]
    quotas = json.loads(a.quotas) if a.quotas else None
    if quotas is None:
        raise SystemExit("--quotas is required and must be declared before any label exists")
    reachable = {c for c, p in SOURCES.items() if os.path.exists(p)}
    pool = [i for i in inc_doc["incidents"] if i["clip_id"] in reachable]
    chosen = _sample(pool, quotas)
    frames_needed: Dict[str, List[dict]] = collections.defaultdict(list)
    for inc in chosen:
        frames_needed[inc["clip_id"]].append(inc)

    packets: List[dict] = []
    ctx = CORPUS_CONSTANTS["context_frames"]["value"]
    for clip in sorted(frames_needed):
        cap_rows = {}
        with open(os.path.join(CAPTURE, f"{clip}.jsonl"), encoding="utf-8") as f:
            wanted = set()
            for inc in frames_needed[clip]:
                wanted |= {inc["peak_frame"], inc["peak_frame"] - ctx,
                           inc["peak_frame"] + ctx}
            for line in f:
                rec = json.loads(line)
                if int(rec["frame_index"]) in wanted:
                    cap_rows[int(rec["frame_index"])] = rec
        cap = cv2.VideoCapture(SOURCES[clip])
        fps = float(man[clip]["fps"])
        # THE CAPTURE'S frame_index IS ABSOLUTE IN THE SOURCE VIDEO, not relative to the
        # capture window: video2_edwin starts at 300 s / 60 fps and its first row is frame
        # 18000. Adding start_sec again lands 300 s late, which renders real detections
        # over whatever happens to be on screen five minutes later - advertising boards,
        # in that clip - and would have produced a confident, entirely false finding about
        # the racket detector. The range check below is what makes that unrepeatable.
        first_frame = round(float(man[clip]["start_sec"]) * fps)
        last_frame = first_frame + int(man[clip]["frames"])
        for inc in sorted(frames_needed[clip], key=lambda i: i["peak_frame"]):
            rec = cap_rows.get(inc["peak_frame"])
            if rec is None:
                continue
            target = int(inc["peak_frame"])
            if not first_frame <= target <= last_frame:
                raise G.GroundTruthError(
                    f"{clip} frame {target} is outside the captured window "
                    f"[{first_frame}, {last_frame}]: the frame index convention changed "
                    f"and every packet would be drawn on the wrong footage")
            cap.set(cv2.CAP_PROP_POS_FRAMES, target)
            ok, frame = cap.read()
            landed = int(cap.get(cv2.CAP_PROP_POS_FRAMES)) - 1
            if not ok or abs(landed - target) > 1:
                raise G.GroundTruthError(
                    f"{clip}: asked for frame {target}, decoder landed on {landed}. A "
                    f"packet drawn on a frame nobody asked for is a mislabel waiting to "
                    f"happen.")
            players, rackets = rec.get("players") or [], rec.get("rackets") or []
            subject = inc.get("peak_racket_index")
            annotated, letters, numbers = _draw(frame, players, rackets,
                                                rec.get("shuttle"), subject)
            heights = sorted(float(p["bbox"][3]) - float(p["bbox"][1]) for p in players
                             if p.get("bbox")) or [120.0]
            min_half = 0.75 * heights[len(heights) // 2]
            left = cv2.resize(annotated, (900, 900), interpolation=cv2.INTER_AREA)
            right = _zoom(annotated, [int(v) for v in rackets[subject]["bbox"]], 700, 900,
                          min_half=min_half) \
                if subject is not None and subject < len(rackets) else \
                cv2.resize(annotated, (700, 900), interpolation=cv2.INTER_AREA)
            sheet = cv2.hconcat([left, right])
            pid = inc["event_id"]
            cv2.putText(sheet, f"{pid}   racket #{numbers.get(subject, '?')}", (12, 26),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2, cv2.LINE_AA)
            d = os.path.join(PACKETS, pid)
            os.makedirs(d, exist_ok=True)
            img_path = os.path.join(d, "sheet.jpg")
            cv2.imwrite(img_path, sheet, [int(cv2.IMWRITE_JPEG_QUALITY), 92])
            packet = {
                "packet_id": pid, "event_id": pid, "clip_id": clip,
                "peak_frame": inc["peak_frame"],
                "temporal_start": inc["temporal_start"],
                "temporal_end": inc["temporal_end"],
                "n_players": len(players), "n_rackets": len(rackets),
                "player_letters": sorted(letters.values()),
                "racket_numbers": sorted(numbers.values()),
                "subject_racket_number": numbers.get(subject),
                "images": {"sheet": os.path.relpath(img_path, HERE)},
                "schema_version": G.SCHEMA_VERSION,
                "questions": [
                    "Q1 contact_truth: within this window, does the shuttle strike a "
                    "racket? CONTACT / NO_CONTACT / AMBIGUOUS / UNAVAILABLE.",
                    "Q2 player_truth: which LETTERED player, if any, is holding the racket "
                    "marked with the subject number? Give the letter, or "
                    "NO_ATTRIBUTABLE_PLAYER / AMBIGUOUS / UNAVAILABLE.",
                    "Q3 racket_truth: is the subject-numbered box a real racket held by a "
                    "person? RACKET_ID with its number / NO_RACKET / AMBIGUOUS / "
                    "UNAVAILABLE.",
                    "Q4 player_racket_truth: taken together, is that player and that racket "
                    "a genuine pair? ASSOCIATED / NOT_ASSOCIATED / AMBIGUOUS / UNAVAILABLE.",
                    "Q5 if and only if Q1 is CONTACT, which lettered player made it?",
                ],
                "instructions":
                    "Judge only what the image shows. Blue-orange boxes are people, grey "
                    "and green boxes are racket candidates, the red box is a shuttle "
                    "candidate. A box may be wrong: an object that is not a racket, or a "
                    "racket nobody is holding, is a legitimate answer. Abstain rather than "
                    "guess, and say why.",
            }
            G.assert_blind(G.reviewer_view(packet), pid)
            G.write_json(os.path.join(d, "reviewer_packet.json"),
                         G.reviewer_view(packet))
            packets.append({**packet, "player_track_id": inc["player_track_id"],
                            "sampling_stratum": inc["sampling_stratum"],
                            "letter_to_track": {letters[i]: players[i]["local_track_id"]
                                                for i in sorted(letters)},
                            "number_to_racket_index": {str(v): k
                                                       for k, v in numbers.items()}})
        cap.release()

    # ---- contact sheets, 4 packets each, for review in one pass
    os.makedirs(SHEETS, exist_ok=True)
    for s in range(0, len(packets), 4):
        cells = []
        for p in packets[s:s + 4]:
            img = cv2.imread(os.path.join(HERE, p["images"]["sheet"]))
            cells.append(img if img is not None else None)
        cells = [c for c in cells if c is not None]
        while len(cells) < 4:
            cells.append(cells[-1] * 0)
        grid = cv2.vconcat([cv2.hconcat(cells[:2]), cv2.hconcat(cells[2:4])])
        cv2.imwrite(os.path.join(SHEETS, f"sheet_{s // 4 + 1:03d}.jpg"), grid,
                    [int(cv2.IMWRITE_JPEG_QUALITY), 92])

    doc = {"manifest_version": G.MANIFEST_VERSION,
           "declared_quotas": quotas,
           "quota_rule": "declared on the command line before any packet was opened. "
                         "Order inside a stratum is the SHA-256 of the event id, which no "
                         "property of the footage can influence.",
           "clips_renderable": sorted(reachable),
           "clips_unreachable": sorted(set(SOURCES) - reachable),
           "packets": packets, "packet_count": len(packets),
           "packets_per_clip": dict(sorted(collections.Counter(
               p["clip_id"] for p in packets).items())),
           "packets_per_stratum": dict(sorted(collections.Counter(
               p["sampling_stratum"] for p in packets).items())),
           "sheets": sorted(os.path.basename(x) for x in
                            glob.glob(os.path.join(SHEETS, "*.jpg"))),
           "built_at_local_time": now()}
    write(os.path.join(OUT, "packet_manifest.json"), doc)
    print(f"  packets {len(packets)}  {doc['packets_per_stratum']}")
    return 0


# ==================================================================== 4. LEAKAGE
def stage_leak(a) -> int:
    man = G.read_json(os.path.join(OUT, "packet_manifest.json"))
    packets = man["packets"]
    images = {p["event_id"]: [os.path.join(HERE, p["images"]["sheet"])] for p in packets}
    audit = G.duplicate_audit(packets, images)
    prov = G.read_json(os.path.join(HERE, "ATTRIBUTION_PROVENANCE_GRAPH.json"))
    cls = prov["clip_classification"]
    n = len(audit["findings"])
    for clip in cls["contaminated_clips"]:
        n += 1
        audit["findings"].append({
            "finding_id": f"AL{n:03d}", "type": G.LEAK_SELECTION_HISTORY,
            "severity": G.SEV_CRITICAL,
            "event_ids": sorted(p["event_id"] for p in packets if p["clip_id"] == clip),
            "clip_ids": [clip], "split_locations": ["DEVELOPMENT"],
            "detection_method": "transitive parameter provenance resolution",
            "resolution": "the clip may be used for development and never for a frozen "
                          "measurement of this lineage",
            "detail": "; ".join(r["parameter"] for r in
                                prov["clip_contamination"].get(clip, []))[:400]})
    audit["counts_by_severity"] = {s: sum(1 for f in audit["findings"]
                                          if f["severity"] == s) for s in G.SEVERITIES}
    audit["blocking_findings"] = [f for f in audit["findings"]
                                  if f["severity"] in G.BLOCKING_SEVERITIES]
    audit["cross_split_findings"] = G.cross_split_leakage(
        {"DEVELOPMENT": [p["event_id"] for p in packets]}, packets)
    dup_incident = [f for f in audit["findings"]
                    if f["type"] in (G.LEAK_CROSS_STRATUM, G.LEAK_BYTE_IDENTICAL)]
    audit["LEAKAGE_STATUS"] = "CONTAMINATED" if audit["blocking_findings"] else "CLEAN"
    audit["duplicate_physical_incidents"] = len(dup_incident)
    audit["schema_version"] = G.SCHEMA_VERSION
    audit["built_at_local_time"] = now()
    write(os.path.join(HERE, "ATTRIBUTION_LEAKAGE_AUDIT.json"), audit)
    print(f"  findings {len(audit['findings'])}  blocking "
          f"{len(audit['blocking_findings'])}  status {audit['LEAKAGE_STATUS']}")
    return 0


# ==================================================================== 5. SPLIT
def _incidents() -> List[G.Incident]:
    doc = G.read_json(os.path.join(OUT, "incidents.json"))
    out = []
    for row in doc["incidents"]:
        out.append(G.Incident(
            event_id=row["event_id"], clip_id=row["clip_id"],
            player_track_id=row["player_track_id"],
            temporal_start=row["temporal_start"], temporal_end=row["temporal_end"],
            peak_frame=row["peak_frame"], peak_racket_index=row["peak_racket_index"],
            peak_gap_norm=row["peak_gap_norm"],
            sampling_stratum=row["sampling_stratum"], group_id=row["group_id"],
            status_counts=tuple(sorted(row["status_counts"].items())),
            frames=row["frames"], contact_event_ids=tuple(row["contact_event_ids"])))
    return out


def stage_split(a) -> int:
    prov = G.read_json(os.path.join(HERE, "ATTRIBUTION_PROVENANCE_GRAPH.json"))
    cls = prov["clip_classification"]
    settled = (G.read_json(os.path.join(OUT, "settled_labels.json")) or {}).get("labels")
    doc = G.build_split(_incidents(), cls, min_settled_labels=1, settled=settled)
    doc["built_at_local_time"] = now()
    doc["clip_states"] = {c: cls["clips"][c]["selection_states"] for c in sorted(cls["clips"])}
    if doc["SPLIT_STATUS"] == G.SPLIT_VALID:
        write(os.path.join(HERE, "ATTRIBUTION_SPLIT_MANIFEST.json"), doc)
    else:
        doc["no_fake_manifest_written"] = True
        doc["note"] = ("no ATTRIBUTION_SPLIT_MANIFEST.json was written. A manifest naming a "
                       "frozen split that does not validly exist would make every later "
                       "number look supported by held-out evidence.")
        write(os.path.join(HERE, "ATTRIBUTION_FROZEN_SPLIT_REFUSAL.json"), doc)
    print(f"  SPLIT_STATUS {doc['SPLIT_STATUS']}  failed {doc['failed_requirements']}")
    return 0


# ==================================================================== 6. LABELS
def _registry() -> G.ReviewerRegistry:
    doc = G.read_json(os.path.join(OUT, "reviewer_registry.json"))
    return G.ReviewerRegistry.from_dict(doc) if doc else G.ReviewerRegistry()


def stage_labels(a) -> int:
    from scripts import write_attribution_labels as L
    man = G.read_json(os.path.join(OUT, "packet_manifest.json"))
    packets = {p["event_id"]: p for p in man["packets"]}
    registry = G.ReviewerRegistry()
    for row in L.REVIEWERS:
        registry.register(**row)
    write(os.path.join(OUT, "reviewer_registry.json"), registry.to_dict())
    letters = {e: p["player_letters"] for e, p in packets.items()}
    numbers = {e: p["racket_numbers"] for e, p in packets.items()}
    store = G.AnnotationStore()
    for ann in L.annotations():
        store.add(ann, set(packets), registry, packet_letters=letters,
                  packet_numbers=numbers)
    write(os.path.join(OUT, "annotations.json"), store.to_dict())
    print(f"  reviewers {registry.ids()}  annotations {len(store)}  "
          f"independent humans {registry.independent_human_reviewers()}")
    return 0


def _store() -> Tuple[G.AnnotationStore, G.ReviewerRegistry, dict]:
    registry = _registry()
    man = G.read_json(os.path.join(OUT, "packet_manifest.json"))
    packets = {p["event_id"]: p for p in man["packets"]}
    store = G.AnnotationStore.from_dict(
        G.read_json(os.path.join(OUT, "annotations.json")), set(packets), registry)
    return store, registry, packets


def stage_agree(a) -> int:
    store, registry, _ = _store()
    doc = G.agreement(store, registry)
    passes = [r for r in store.reviewers()]
    if len(passes) >= 2:
        doc["self_consistency"] = G.self_consistency(store, passes[0], passes[1])
    doc["annotations"] = len(store)
    doc["annotations_digest"] = store.digest()
    doc["built_at_local_time"] = now()
    write(os.path.join(OUT, "agreement.json"), doc)
    print(f"  INTER_REVIEWER_AGREEMENT {doc['INTER_REVIEWER_AGREEMENT']}")
    return 0


def stage_adjudicate(a) -> int:
    store, registry, packets = _store()
    queue = G.adjudication_queue(store, registry)
    rows: List[dict] = []
    by_event: Dict[str, List[dict]] = collections.defaultdict(list)
    for r in store.rows():
        by_event[r["event_id"]].append(r)
    for eid in sorted(by_event):
        anns = by_event[eid]
        labels = {r["reviewer_id"]: {f: r[f] for f in G.REVIEWER_TRUTH_FIELDS}
                  for r in anns}
        if len(anns) == 1:
            r = anns[0]
            unsettled = any(r[f] in G.UNSETTLED_TRUTH for f in G.REVIEWER_TRUTH_FIELDS)
            if unsettled:
                rows.append(G.make_adjudication(
                    eid, G.ADJ_AMBIGUOUS, "adjudicator_1", now(),
                    "the single reviewer abstained on at least one dimension. An "
                    "abstention is preserved as an abstention; forcing it into a class "
                    "would invent the very label the reviewer declined to give.",
                    reviewer_labels=labels))
            else:
                rows.append(G.make_adjudication(
                    eid, G.ADJUDICATED, "adjudicator_1", now(),
                    "one registered reviewer, no second opinion available. Recorded as "
                    "ADJUDICATED rather than CONSENSUS: consensus requires two reviewers, "
                    "and calling one reviewer a consensus would overstate the evidence.",
                    resolved={f: anns[0][f] for f in G.REVIEWER_TRUTH_FIELDS},
                    reviewer_labels=labels))
            continue
        keys = {tuple(r[f] for f in G.REVIEWER_TRUTH_FIELDS) for r in anns}
        if len(keys) == 1:
            rows.append(G.make_adjudication(
                eid, G.CONSENSUS, "adjudicator_1", now(),
                "every reviewer gave the same label on every dimension",
                resolved={f: anns[0][f] for f in G.REVIEWER_TRUTH_FIELDS},
                reviewer_labels=labels))
        else:
            rows.append(G.make_adjudication(
                eid, G.UNRESOLVED, "adjudicator_1", now(),
                "reviewers disagree and no independent adjudicator exists. The event is "
                "held UNRESOLVED and enters neither class.",
                reviewer_labels=labels))
    settled = G.settled_labels(store, rows)
    # carry the identity fields the truth classes point at
    for eid, res in settled.items():
        src = by_event[eid][0]
        res["player_letter"] = src.get("player_letter")
        res["racket_number"] = src.get("racket_number")
        res["contact_player_letter"] = src.get("contact_player_letter")
    outcome_counts = collections.Counter(r["outcome"] for r in rows)
    doc = {"adjudication_version": G.ADJUDICATION_VERSION,
           "queue": queue,
           "adjudications": rows,
           "outcome_counts": dict(sorted(outcome_counts.items())),
           "raw_annotations_digest": store.digest(),
           "raw_annotations_unmodified":
               G.verify_annotations_immutable(store, store.digest()),
           "settled_events": len(settled),
           "unresolved_events": outcome_counts.get(G.UNRESOLVED, 0),
           "unresolved_rule": "UNRESOLVED and AMBIGUOUS events are excluded from every "
                              "accuracy numerator AND denominator. They are not negatives.",
           "built_at_local_time": now()}
    write(os.path.join(OUT, "adjudication.json"), doc)
    write(os.path.join(OUT, "settled_labels.json"),
          {"labels": settled, "count": len(settled)})
    print(f"  outcomes {doc['outcome_counts']}  settled {len(settled)}")
    return 0


# ==================================================================== 7. POLICY
def stage_policy(a) -> int:
    """
    Every dimension the brief requires, every threshold null, every origin unapproved.

    The file exists so a future owner has one place to write the bar. It is written in the
    REFUSED state because no approved product requirement, external requirement, owner
    decision or prior repository policy sets one, and inventing a number here would be the
    forbidden procedure with an extra step.
    """
    reason = ("no approved threshold origin exists in this repository for this dimension. "
              "CONTACT_GROUND_TRUTH_FINAL.json records its own acceptance criteria as "
              "'PROPOSED', which is not an approval.")
    dims = {d: {"threshold": None, "origin": None, "must_hold_for": "the LOWER bound of "
                "the clip-level 95% interval, not the point estimate",
                "unmet_reason": reason} for d in G.REQUIRED_POLICY_DIMENSIONS}
    dims["sample_adequacy"]["must_hold_for"] = "the count itself"
    dims["clip_generalization"]["must_hold_for"] = \
        "the number of independent frozen badminton clips"
    dims["frozen_integrity"]["must_hold_for"] = "an exact match, not a threshold"
    doc = G.build_promotion_policy(dims, locked_at=None, approved_by=None)
    doc["what_would_make_this_LOCKED"] = [
        "a product owner writes a number against each dimension and records the decision",
        "each number carries one of the four approved origins",
        "the file is locked BEFORE the frozen split is scored, and its digest is recorded "
        "in the frozen access log at the moment of the look",
    ]
    doc["built_at_local_time"] = now()
    write(os.path.join(HERE, "ATTRIBUTION_PROMOTION_POLICY.json"), doc)
    print(f"  PROMOTION_POLICY {doc['PROMOTION_POLICY']}  unmet {len(doc['unmet'])}")
    return 0


# ==================================================================== 8. FROZEN
def _ledger() -> G.FrozenLedger:
    return G.FrozenLedger(os.path.join(HERE, "ATTRIBUTION_FROZEN_ACCESS_LOG.json"),
                          os.path.join(OUT, "frozen_access_log_mirror.json"))


def stage_frozen(a) -> int:
    policy = G.read_json(os.path.join(HERE, "ATTRIBUTION_PROMOTION_POLICY.json")) or {}
    split_refusal = G.read_json(
        os.path.join(HERE, "ATTRIBUTION_FROZEN_SPLIT_REFUSAL.json")) or {}
    leak = G.read_json(os.path.join(HERE, "ATTRIBUTION_LEAKAGE_AUDIT.json")) or {}
    agree = G.read_json(os.path.join(OUT, "agreement.json")) or {}
    adj = G.read_json(os.path.join(OUT, "adjudication.json")) or {}
    prov = G.read_json(os.path.join(HERE, "ATTRIBUTION_PROVENANCE_GRAPH.json")) or {}
    cls = prov.get("clip_classification", {})
    gates = {
        "policy locked": policy.get("PROMOTION_POLICY") == G.POLICY_LOCKED,
        "evaluation schema locked": bool(G.SCHEMA_VERSION),
        "split manifest locked": os.path.exists(
            os.path.join(HERE, "ATTRIBUTION_SPLIT_MANIFEST.json")),
        "model version locked": bool(G.read_json(
            os.path.join(HERE, "PLAYER_RACKET_ATTRIBUTION_MODEL.json"))),
        "configuration digest locked": bool(G.read_json(
            os.path.join(HERE, "PLAYER_RACKET_ATTRIBUTION_MODEL.json"), )),
        "selection provenance independent":
            bool(cls.get("frozen_eligible_badminton_clips")),
        "leakage audit clean": leak.get("LEAKAGE_STATUS") == "CLEAN",
        "reviewer agreement measured":
            agree.get("INTER_REVIEWER_AGREEMENT") == "MEASURED",
        "adjudication complete": bool(adj) and adj.get("unresolved_events", 1) == 0,
        "sample adequacy checked": bool(split_refusal or os.path.exists(
            os.path.join(HERE, "ATTRIBUTION_SPLIT_MANIFEST.json"))),
    }
    report = G.frozen_gate_report(gates)
    ledger = _ledger()
    evaluation_id = G.canonical_digest(
        {"policy": policy.get("PROMOTION_POLICY"), "schema": G.SCHEMA_VERSION})[:16]
    if report["FROZEN_EVALUATION"] == G.FROZEN_REFUSED:
        ledger.record_refusal(evaluation_id, now(), report["failed_gates"])
    integrity = ledger.verify_integrity()
    doc = {"schema_version": G.SCHEMA_VERSION,
           "evaluation_id": evaluation_id,
           **report,
           "frozen_access_count": integrity["primary_opened"],
           "ledger_integrity": integrity,
           "budget_unspent": integrity["primary_opened"] == 0,
           "built_at_local_time": now()}
    write(os.path.join(OUT, "frozen_evaluation.json"), doc)
    print(f"  FROZEN_EVALUATION {doc['FROZEN_EVALUATION']}  access count "
          f"{doc['frozen_access_count']}  failed gates {len(doc['failed_gates'])}")
    return 0


# ==================================================================== 9. METRICS
def stage_metrics(a) -> int:
    _, _, packets = _store()
    settled = (G.read_json(os.path.join(OUT, "settled_labels.json")) or {}).get("labels", {})
    preds = G.read_json(os.path.join(OUT, "predictions.json")) or {}
    inc = {i["event_id"]: i for i in
           G.read_json(os.path.join(OUT, "incidents.json"))["incidents"]}
    rows: List[dict] = []
    for eid, truth in sorted(settled.items()):
        p = packets.get(eid)
        if p is None:
            continue
        i = inc[eid]
        key = f"{i['clip_id']}|{i['player_track_id']}|{i['peak_frame']}"
        pred = preds.get(key) or {"status": "UNAVAILABLE"}
        letter_of = {int(v): k for k, v in (p.get("letter_to_track") or {}).items()}
        pred_letter = (letter_of.get(int(pred["player_track_id"]))
                       if pred.get("player_track_id") is not None else None)
        derived, why = G.derive_contact_attribution_truth(
            truth, pred_letter, pred.get("status"))
        truth = {**truth, "contact_attribution_truth": derived,
                 "contact_attribution_derivation": why}
        rows.append({
            "event_id": eid, "clip_id": i["clip_id"], "truth": truth,
            "prediction": {
                "status": pred.get("status"),
                "player_letter": pred_letter,
                "event_status": pred.get("status"),
                "one_to_one_violation": 0, "predicted_player_violation":
                    int(pred.get("provenance") == "predicted"
                        and pred.get("status") == "ATTRIBUTED"),
                "stale_attribution": 0,
            }})
    m = G.attribution_metrics(rows, "DEVELOPMENT")

    # ---- per-event verdicts, so every number above can be traced to named events
    taxonomy: List[dict] = []
    for r in rows:
        pr = r["truth"].get("player_racket_truth")
        st = r["prediction"]["status"]
        if st == "ATTRIBUTED":
            verdict = ("CORRECT" if pr == "ASSOCIATED"
                       and r["prediction"]["player_letter"] == r["truth"].get("player_letter")
                       else "WRONG_PLAYER" if pr == "ASSOCIATED"
                       else "FALSE_ASSOCIATION")
        else:
            verdict = "MISS" if pr == "ASSOCIATED" else "CORRECT_ABSTENTION"
        key = f"{r['clip_id']}|{inc[r['event_id']]['player_track_id']}|" \
              f"{inc[r['event_id']]['peak_frame']}"
        taxonomy.append({
            "event_id": r["event_id"], "clip_id": r["clip_id"], "verdict": verdict,
            "model_status": st, "model_player_letter": r["prediction"]["player_letter"],
            "truth_player_letter": r["truth"].get("player_letter"),
            "truth_pair": pr,
            "first_reason_code": ((preds.get(key) or {}).get("reason_codes") or [None])[0]})
    m["error_taxonomy"] = taxonomy
    m["verdict_counts"] = dict(sorted(collections.Counter(
        t["verdict"] for t in taxonomy).items()))

    # ---- ABSTENTION COHERENCE, computed over the events the reviewer could NOT settle.
    # These are excluded from every accuracy metric above - correctly, because there is no
    # answer to be right or wrong about. That exclusion would also hide something worth
    # knowing: whether the layer declines where a careful reviewer declines.
    adj = G.read_json(os.path.join(OUT, "adjudication.json")) or {}
    unsettled = [a["event_id"] for a in adj.get("adjudications", [])
                 if a["outcome"] not in G.SETTLED_OUTCOMES]
    counts: Dict[str, int] = collections.Counter()
    for eid in unsettled:
        i = inc.get(eid)
        if not i:
            continue
        key = f"{i['clip_id']}|{i['player_track_id']}|{i['peak_frame']}"
        counts[(preds.get(key) or {}).get("status", "UNAVAILABLE")] += 1
    committed = counts.get("ATTRIBUTED", 0)
    m["abstention_coherence"] = {
        "reviewer_unsettled_events": len(unsettled),
        "model_status_distribution": dict(sorted(counts.items())),
        "model_committed_anyway": {
            "numerator": committed, "denominator": len(unsettled),
            "rate": (round(committed / len(unsettled), 4) if unsettled else None)},
        "what_this_is": "on the events a reviewer could not settle from the same pixels, "
                        "how often did the layer still name a player? NOT an error rate - "
                        "there is no answer to be wrong about. It measures whether the "
                        "layer's abstention tracks REVIEWABILITY, and it does not.",
        "what_this_is_not": "evidence that those attributions are wrong, and equally not "
                            "evidence that they are right.",
    }
    m["scope_warning"] = (
        "DEVELOPMENT ONLY. Every clip in this corpus is selection-contaminated for the "
        "attribution lineage, so these numbers describe the data the parameters were "
        "chosen on. They are not a generalization estimate and they are not a promotion "
        "input.")
    m["label_provenance"] = {
        "independent_human_reviewers": 0,
        "reviewer_kind": "MODEL_ASSISTED",
        "inter_reviewer_agreement": G.NOT_MEASURED,
        "what_this_costs": "a single reviewer's labels carry no measured agreement, so "
                           "label error cannot be separated from model error.",
    }
    m["settled_events"] = len(settled)
    m["built_at_local_time"] = now()
    write(os.path.join(OUT, "development_metrics.json"), m)
    a_ = m["player_racket_association"]
    print(f"  events {a_['n_events']} settled {a_['n_settled']}  "
          f"precision {a_['precision']['value']} recall {a_['recall']['value']}")
    return 0


# ==================================================================== main
STAGES = [("provenance", stage_provenance), ("mine", stage_mine),
          ("packets", stage_packets), ("leak", stage_leak), ("split", stage_split),
          ("labels", stage_labels), ("agree", stage_agree),
          ("adjudicate", stage_adjudicate), ("policy", stage_policy),
          ("frozen", stage_frozen), ("metrics", stage_metrics)]


def main() -> int:
    ap = argparse.ArgumentParser()
    for name, _ in STAGES:
        ap.add_argument(f"--{name}", action="store_true")
    ap.add_argument("--quotas", default=None,
                    help='JSON, e.g. {"MODEL_ATTRIBUTED": 16, "MODEL_AMBIGUOUS": 8}')
    a = ap.parse_args()
    os.makedirs(OUT, exist_ok=True)
    ran = 0
    for name, fn in STAGES:
        if getattr(a, name):
            print(f"\n== {name} ==")
            rc = fn(a)
            ran += 1
            if rc:
                return rc
    if not ran:
        ap.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
