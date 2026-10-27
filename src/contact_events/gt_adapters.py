"""
Read-only adapters from the repository's contact-label sources into `contact_ground_truth/1`.

Every adapter returns (records, meta). `meta` says what the source is, who labelled it, how it
was reviewed, what it was already used for, and what was excluded and why. Nothing is written
back to any source, and no source contract is changed.

SOURCES, AS MEASURED (2026-10-09)
    BFMD singles   human frame marks ("hit", 0-length Label Studio ranges), ONE annotation per
                   task, no independent review. `hit_inferred` adds the side and player, which
                   are INFERRED from positions, not marked. Used to TRAIN, calibrate and test
                   the deployed learned detector (src/contact), so it is not independent of it.
    BFMD doubles   the same kind of human frame marks for 7 doubles matches (hit / bounce /
                   net_hit), one annotation per task. Never used to fit any contact detector.
    high serve     this project's own human contact marks (`high_serve_contact/1`), one
                   registered reviewer, on FineBadminton-20K / Fine-Badminton broadcasts. Never
                   used to fit any contact detector. Positives only: the serve contact.
    external val.  `external_validation_ground_truth/1`, a handful of rows.
    contact corpus `outputs/contact_ground_truth` packets: 0 settled labels.
"""
from __future__ import annotations

import collections
import glob
import hashlib
import json
import os
from typing import Any, Dict, List, Optional, Sequence, Tuple

from src.contact_events import gt_schema as G

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
BFMD = os.path.join(ROOT, "dataset", "BFMD_data")
BFMD_FPS = 30.0                       # README: "1280x720, 30 fps, one mp4 per match"
HIGH_SERVE_STORE = os.path.join(ROOT, "data", "annotations", "high_serve_contact",
                                "annotations.jsonl")
VIDEO_IDENTITY = os.path.join(ROOT, "reports", "phase5c", "video_identity.json")
EXTERNAL_GT = os.path.join(ROOT, "validation_external", "annotations", "ground_truth.jsonl")
CONTACT_GT_FINAL = os.path.join(ROOT, "CONTACT_GROUND_TRUTH_FINAL.json")

RIGHTS_BFMD = {"status": "LICENSE_BLOCKED", "usage": "RESEARCH_ONLY_EVALUATION",
               "basis": ("BFMD terms: non-commercial academic research only, no "
                         "redistribution; video copyright BWF TV "
                         "(reports/bfmd_rights_assessment.md)")}
RIGHTS_FB = {"status": "LICENSE_BLOCKED", "usage": "RESEARCH_ONLY_EVALUATION",
             "basis": ("FineBadminton-20K / Fine-Badminton broadcast footage; the store "
                       "records rights_status LICENSE_BLOCKED on every row")}
SERVE_LABELS = ("serve", "flick_serve")


def _pseudonym(raw: str) -> str:
    return "annotator_" + hashlib.sha256(str(raw).encode()).hexdigest()[:8]


def _label_studio(path: str) -> Tuple[Dict[str, List[Tuple[int, int]]], Dict[str, Any]]:
    d = json.load(open(path, encoding="utf-8"))
    d = d[0] if isinstance(d, list) else d
    anns = d.get("annotations") or []
    by: Dict[str, List[Tuple[int, int]]] = collections.defaultdict(list)
    for r in (anns[0].get("result") or []) if anns else []:
        v = r.get("value") or {}
        labs = v.get("timelinelabels") or []
        for rg in v.get("ranges") or []:
            if labs:
                by[labs[0]].append((int(rg["start"]), int(rg["end"])))
    who = (anns[0].get("completed_by") or {}) if anns else {}
    return by, {"annotations_per_task": len(anns),
                "annotator_ref": _pseudonym(who.get("id", "unknown")) if who else None}


# ---------------------------------------------------------------- BFMD doubles
def bfmd_doubles(root: str = BFMD) -> Tuple[List[dict], Dict[str, Any]]:
    recs: List[dict] = []
    meta = {"source": "BFMD_DOUBLES_HITS", "labeller_type": "HUMAN",
            "review_level": "SINGLE_ANNOTATOR", "matches": 0,
            "annotations_per_task": collections.Counter(),
            "used_to_fit_a_contact_detector": False, "rights": RIGHTS_BFMD,
            "rallies": 0, "hits_outside_any_rally": 0, "events": collections.Counter()}
    for path in sorted(glob.glob(os.path.join(root, "annotations", "hits_doubles", "*.json"))):
        match = os.path.splitext(os.path.basename(path))[0]
        by, info = _label_studio(path)
        meta["matches"] += 1
        meta["annotations_per_task"][info["annotations_per_task"]] += 1
        rallies = sorted(by.get("Rally") or [])
        meta["rallies"] += len(rallies)
        hits = sorted(a for a, b in by.get("hit") or [])
        first_in_rally = set()
        for a, b in rallies:
            inside = [h for h in hits if a <= h <= b]
            if inside:
                first_in_rally.add(inside[0])
        for etype, label in (("CONTACT", "hit"), ("BOUNCE", "bounce"),
                             ("NET_HIT", "net_hit")):
            for a, b in sorted(by.get(label) or []):
                iv = next(((ra, rb) for ra, rb in rallies if ra <= a <= rb), None)
                if etype == "CONTACT" and iv is None:
                    meta["hits_outside_any_rally"] += 1
                role = "UNKNOWN"
                if etype == "CONTACT" and iv is not None:
                    role = "SERVE" if a in first_in_rally else "RALLY"
                meta["events"][etype] += 1
                recs.append(G.make(
                    source="BFMD_DOUBLES_HITS",
                    source_ref={"file": os.path.relpath(path, ROOT).replace("\\", "/"),
                                "label": label, "range": [a, b]},
                    video_key=match, fps=BFMD_FPS, frame=a,
                    timestamp_ms=round(a * 1000.0 / BFMD_FPS, 3), event_type=etype,
                    contact_role=role, observability="OBSERVED", labeller_type="HUMAN",
                    review_level="SINGLE_ANNOTATOR", annotator_ref=info["annotator_ref"],
                    temporal_precision_frames=1,
                    coverage_kind="EXHAUSTIVE_IN_INTERVAL" if iv else "POSITIVES_ONLY",
                    coverage_interval=list(iv) if iv else None, rights=RIGHTS_BFMD,
                    notes=("contact_role is DERIVED from order (first hit in a Rally "
                           "interval = SERVE), not marked" if etype == "CONTACT" else None)))
    meta["annotations_per_task"] = dict(meta["annotations_per_task"])
    meta["events"] = dict(meta["events"])
    return recs, meta


def bfmd_doubles_rallies(root: str = BFMD) -> Dict[str, List[Tuple[int, int]]]:
    """Rally intervals plus the other structural intervals, per doubles match."""
    out = {}
    for path in sorted(glob.glob(os.path.join(root, "annotations", "hits_doubles", "*.json"))):
        by, _ = _label_studio(path)
        out[os.path.splitext(os.path.basename(path))[0]] = {
            k: sorted(v) for k, v in by.items() if k not in ("hit", "bounce", "net_hit")}
    return out


# ---------------------------------------------------------------- BFMD singles
def bfmd_singles(root: str = BFMD) -> Tuple[List[dict], Dict[str, Any]]:
    recs: List[dict] = []
    meta = {"source": "BFMD_SINGLES_HITS", "labeller_type": "HUMAN",
            "review_level": "SINGLE_ANNOTATOR", "matches": 0,
            "annotations_per_task": collections.Counter(),
            "used_to_fit_a_contact_detector": True,
            "used_for": ("training, threshold calibration and testing of the deployed "
                         "learned detector src/contact (contact_offline_h15_tcn_E_full.pt)"),
            "side_origin": "INFERRED (hit_inferred: 'inferred from the above + player "
                           "positions')", "rights": RIGHTS_BFMD,
            "events": collections.Counter()}
    for path in sorted(glob.glob(os.path.join(root, "annotations", "hit_inferred", "*.json"))):
        match = os.path.splitext(os.path.basename(path))[0]
        st_path = os.path.join(root, "annotations", "shot_type", match + ".json")
        by, info = _label_studio(st_path) if os.path.exists(st_path) else ({}, {
            "annotations_per_task": 0, "annotator_ref": None})
        meta["matches"] += 1
        meta["annotations_per_task"][info["annotations_per_task"]] += 1
        md_path = os.path.join(root, "annotations", "metadata", match + ".json")
        rallies: List[Tuple[int, int]] = []
        if os.path.exists(md_path):
            md = json.load(open(md_path, encoding="utf-8"))
            md = md[0] if isinstance(md, list) else md
            for g in (md.get("games") or {}).values():
                rallies += [(int(r["start"]), int(r["end"])) for r in g.get("rallies") or []]
        rallies.sort()
        hits = json.load(open(path, encoding="utf-8")).get("hits") or []
        for h in hits:
            f = int(h["frame"])
            iv = next(((a, b) for a, b in rallies if a <= f <= b), None)
            meta["events"]["CONTACT"] += 1
            recs.append(G.make(
                source="BFMD_SINGLES_HITS",
                source_ref={"file": os.path.relpath(path, ROOT).replace("\\", "/"),
                            "game": h.get("game"), "rally": h.get("rally")},
                video_key=match, fps=BFMD_FPS, frame=f,
                timestamp_ms=round(f * 1000.0 / BFMD_FPS, 3), event_type="CONTACT",
                contact_role="SERVE" if h.get("shot_type") in SERVE_LABELS else "RALLY",
                source_stroke_label=h.get("shot_type"), observability="OBSERVED",
                labeller_type="HUMAN", review_level="SINGLE_ANNOTATOR",
                annotator_ref=info["annotator_ref"], temporal_precision_frames=1,
                side=h.get("side"), side_origin="INFERRED" if h.get("side") else None,
                coverage_kind="EXHAUSTIVE_IN_INTERVAL" if iv else "POSITIVES_ONLY",
                coverage_interval=list(iv) if iv else None, rights=RIGHTS_BFMD))
        for etype, label in (("BOUNCE", "bounce"), ("NET_HIT", "net_hit")):
            for a, b in sorted(by.get(label) or []):
                iv = next(((ra, rb) for ra, rb in rallies if ra <= a <= rb), None)
                meta["events"][etype] += 1
                recs.append(G.make(
                    source="BFMD_SINGLES_HITS",
                    source_ref={"file": os.path.relpath(st_path, ROOT).replace("\\", "/"),
                                "label": label},
                    video_key=match, fps=BFMD_FPS, frame=a,
                    timestamp_ms=round(a * 1000.0 / BFMD_FPS, 3), event_type=etype,
                    observability="OBSERVED", labeller_type="HUMAN",
                    review_level="SINGLE_ANNOTATOR", annotator_ref=info["annotator_ref"],
                    temporal_precision_frames=1,
                    coverage_kind="EXHAUSTIVE_IN_INTERVAL" if iv else "POSITIVES_ONLY",
                    coverage_interval=list(iv) if iv else None, rights=RIGHTS_BFMD))
    meta["annotations_per_task"] = dict(meta["annotations_per_task"])
    meta["events"] = dict(meta["events"])
    return recs, meta


# ---------------------------------------------------------------- high-serve contacts
_UNCERTAIN_TO_OBS = {"CONTACT_OCCLUDED": "OCCLUDED", "CONTACT_NOT_VISIBLE": "UNOBSERVABLE",
                     "CAMERA_CUT_AT_SERVE": "UNOBSERVABLE", "OTHER": "UNCERTAIN"}


def _fps_by_sha() -> Dict[str, float]:
    if not os.path.exists(VIDEO_IDENTITY):
        return {}
    d = json.load(open(VIDEO_IDENTITY, encoding="utf-8"))
    out = {}
    vids = d.get("videos") or []
    for v in (vids.values() if isinstance(vids, dict) else vids):   # keyed by path
        if isinstance(v, dict) and v.get("sha256") and v.get("fps"):
            out[v["sha256"]] = float(v["fps"])
    return out


def high_serve(store: str = HIGH_SERVE_STORE) -> Tuple[List[dict], Dict[str, Any]]:
    rows = [json.loads(l) for l in open(store, encoding="utf-8") if l.strip()] \
        if os.path.exists(store) else []
    latest: Dict[str, dict] = {}
    revisions = collections.Counter()
    for r in rows:                       # append-only; the service's `latest()` rule
        latest[r["event_id"]] = r
        revisions[r["event_id"]] += 1
    fps_of = _fps_by_sha()
    recs: List[dict] = []
    meta = {"source": "HIGH_SERVE_CONTACT", "labeller_type": "HUMAN",
            "review_level": "SINGLE_ANNOTATOR", "rows": len(rows), "events": len(latest),
            "annotators": len({r.get("annotator_id") for r in latest.values()}),
            "events_with_revisions": sum(1 for v in revisions.values() if v > 1),
            "used_to_fit_a_contact_detector": False,
            "used_for": ("the Phase 5G evaluation of the flight-onset rule (a different "
                         "detector); the source of High Serve contact frames for features"),
            "suggestion_shown_to_annotator": ("flight-onset estimate, labelled as having "
                                              "FAILED validation, stored for audit only"),
            "rights": RIGHTS_FB, "statuses": collections.Counter(),
            "excluded": collections.Counter(), "fps_missing": 0}
    for eid, r in sorted(latest.items()):
        status = r.get("contact_annotation_status")
        meta["statuses"][status] += 1
        if status == "REJECTED":
            meta["excluded"]["REJECTED_CANDIDATE_NOT_A_CONTACT_LABEL"] += 1
            continue
        if r.get("contact_frame_source") != "HUMAN":
            meta["excluded"]["CONTACT_FRAME_NOT_HUMAN"] += 1
            continue
        if status in ("CONTACT_CONFIRMED", "CONFIRMED"):
            obs = "OBSERVED"
        elif status == "CONTACT_UNCERTAIN":
            obs = _UNCERTAIN_TO_OBS.get(r.get("rejection_reason"), "UNCERTAIN")
        else:
            meta["excluded"][f"UNKNOWN_STATUS_{status}"] += 1
            continue
        fps = fps_of.get(r.get("video_sha256"))
        if fps is None:
            meta["fps_missing"] += 1
        f = r.get("contact_frame")
        recs.append(G.make(
            record_id=G.record_id("HIGH_SERVE_CONTACT", eid, f, "CONTACT"),
            source="HIGH_SERVE_CONTACT",
            source_ref={"event_id": eid, "store": os.path.relpath(store, ROOT).replace(
                "\\", "/"), "revisions": revisions[eid],
                "video_path": (r.get("provenance") or {}).get("video_path"),
                "source_interval": [r.get("source_interval_start"),
                                    r.get("source_interval_end")],
                "annotator_confidence": r.get("confidence")},
            video_key=(r.get("video_sha256") or "")[:16], video_sha256=r.get("video_sha256"),
            fps=fps, frame=f if isinstance(f, int) else None,
            timestamp_ms=(round(f * 1000.0 / fps, 3) if isinstance(f, int) and fps else None),
            event_type="CONTACT", contact_role="SERVE",
            source_stroke_label=r.get("stroke_class"), observability=obs,
            labeller_type="HUMAN", review_level="SINGLE_ANNOTATOR",
            annotator_ref=_pseudonym(r.get("annotator_id")), temporal_precision_frames=1,
            coverage_kind="POSITIVES_ONLY", rights=RIGHTS_FB,
            revision={"rows_for_event": revisions[eid],
                      "annotation_timestamp": r.get("annotation_timestamp")}))
    meta["statuses"] = dict(meta["statuses"])
    meta["excluded"] = dict(meta["excluded"])
    return recs, meta


# ---------------------------------------------------------------- the rest
def external_validation(path: str = EXTERNAL_GT) -> Tuple[List[dict], Dict[str, Any]]:
    rows = [json.loads(l) for l in open(path, encoding="utf-8") if l.strip()] \
        if os.path.exists(path) else []
    distinct = {r.get("event_id") for r in rows}
    return [], {"source": "EXTERNAL_VALIDATION", "rows": len(rows),
                "distinct_events": len(distinct), "labeller_type": "HUMAN",
                "review_level": "SINGLE_ANNOTATOR",
                "not_adapted_because": ("too few to evaluate anything "
                                        f"({len(distinct)} distinct events); kept in their own "
                                        "frozen store for external stroke validation")}


def contact_gt_corpus(path: str = CONTACT_GT_FINAL) -> Tuple[List[dict], Dict[str, Any]]:
    d = json.load(open(path, encoding="utf-8")) if os.path.exists(path) else {}
    return [], {"source": "CONTACT_GT_CORPUS", "packets": d.get("dataset_size_packets"),
                "physical_events": d.get("unique_physical_contact_events"),
                "labels_settled": d.get("labels_settled"),
                "reviewers_registered": d.get("reviewers_registered"),
                "not_adapted_because": "0 settled labels"}


def all_sources() -> Dict[str, Tuple[List[dict], Dict[str, Any]]]:
    return {"BFMD_SINGLES_HITS": bfmd_singles(), "BFMD_DOUBLES_HITS": bfmd_doubles(),
            "HIGH_SERVE_CONTACT": high_serve(), "EXTERNAL_VALIDATION": external_validation(),
            "CONTACT_GT_CORPUS": contact_gt_corpus()}
