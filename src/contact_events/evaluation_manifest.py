"""
The evaluation dataset manifest, the hitter-label schema, and the metrics an independent evaluation
must report - machine-checkable, so readiness is a check and not a claim.

    contact_evaluation_manifest/1   one frozen manifest per evaluation dataset
    contact_hitter_label/1          who made a contact, drawn by the annotator, blind to the model

NOTHING HERE CREATES A DATASET. `validate` refuses a manifest that is incomplete, and the
readiness check (scripts/contact_evaluation_dataset_check.py) reports BLOCKED while none exists.

WHAT A MANIFEST MUST RECORD, PER VIDEO
    content sha256; a pseudonymous source / match group; the partition (TRAIN / DEV / HELDOUT)
    fixed by GROUP, never by clip; the rights declaration and the participants' consent records,
    and the permitted use; the decoder, its version, the timebase convention and timing class,
    nominal fps and frame count; the camera cuts and the cut detector's version; the annotation
    protocol version, two distinct registered annotators, a third distinct registered adjudicator,
    and the sha256 of every pass file and the adjudicated file; the scored intervals; for doubles,
    hitter labels on every reference contact (or the video is excluded from attribution).

THE RULES `validate` ENFORCES
    rights + consent + EVALUATION in the permitted use; two distinct annotators with scope
    contact_annotation and a distinct adjudicator with contact_adjudication, all ACTIVE in
    config/reviewer_registry.json; no group in two partitions; no video twice; no HELDOUT video
    with ANY prior use in the data-usage registry (consumed final test, detector training,
    development); a VFR / gapped video must be annotated on presentation timestamps; a doubles
    video in the attribution evaluation needs hitter labels; a TEMPLATE is never a dataset.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Sequence

MANIFEST_SCHEMA = "contact_evaluation_manifest/1"
HITTER_SCHEMA = "contact_hitter_label/1"
PARTITIONS = ("TRAIN", "DEV", "HELDOUT")
TIMEBASES = ("PTS", "INDEX_OVER_FPS")
HITTER_KINDS = ("PERSON_BOX", "UNSURE", "NOT_VISIBLE")
HITTER_MATCH_IOU = 0.5           # declared: an annotator's box names a track at IoU >= 0.5,
                                 # and two tracks >= 0.5 make the reference AMBIGUOUS (excluded)
_HEX64 = re.compile(r"^[0-9a-f]{64}$")


def _registry_scopes(registry: Optional[Dict[str, Any]]) -> Dict[str, set]:
    out = {}
    for r in (registry or {}).get("reviewers") or []:
        if isinstance(r, dict) and r.get("status") == "ACTIVE" and r.get("reviewer_id"):
            out[r["reviewer_id"]] = set(r.get("scope") or [])
    return out


def validate(manifest: Dict[str, Any], registry: Optional[Dict[str, Any]] = None,
             usage_of=None) -> List[str]:
    """Every problem, as a stable code with a location. Empty list = the manifest is complete.

    `usage_of(video_sha256) -> set of usages` (the data-usage registry); None = not checked,
    which itself is reported, because a held-out set must be checked against it."""
    errors: List[str] = []
    if not isinstance(manifest, dict):
        return ["NOT_AN_OBJECT"]
    if manifest.get("template"):
        errors.append("TEMPLATE_IS_NOT_A_DATASET")
    if manifest.get("schema") != MANIFEST_SCHEMA:
        errors.append("SCHEMA")
    for k in ("dataset_id", "frozen_at", "protocol", "matching_rules"):
        if not manifest.get(k):
            errors.append(f"MISSING:{k}")
    rules = manifest.get("matching_rules") or {}
    if rules and not (isinstance(rules.get("tolerance_ms"), (int, float))
                      and rules.get("one_to_one") is True):
        errors.append("MATCHING_RULES_INCOMPLETE")
    videos = manifest.get("videos") or []
    if not videos:
        errors.append("NO_VIDEOS")
    scopes = _registry_scopes(registry)
    if registry is None:
        errors.append("REVIEWER_REGISTRY_NOT_CHECKED")
    if usage_of is None:
        errors.append("USAGE_REGISTRY_NOT_CHECKED")
    group_part: Dict[str, set] = {}
    seen = set()
    for i, v in enumerate(videos):
        at = f"videos[{i}]"
        sha = v.get("video_sha256")
        if not (isinstance(sha, str) and _HEX64.match(sha)):
            errors.append(f"{at}:VIDEO_SHA256")
        elif sha in seen:
            errors.append(f"{at}:DUPLICATE_VIDEO")
        else:
            seen.add(sha)
        part = v.get("partition")
        if part not in PARTITIONS:
            errors.append(f"{at}:PARTITION")
        group = v.get("group_id")
        if not group:
            errors.append(f"{at}:GROUP_ID")
        else:
            group_part.setdefault(group, set()).add(part)
        rights = v.get("rights") or {}
        for k in ("declaration_ref", "basis", "consent_ref", "declared_by"):
            if not rights.get(k):
                errors.append(f"{at}:RIGHTS_MISSING:{k}")
        if "EVALUATION" not in (rights.get("permitted_use") or []):
            errors.append(f"{at}:RIGHTS_NOT_PERMITTED_FOR_EVALUATION")
        dec = v.get("decode") or {}
        for k in ("decoder", "decoder_version", "timebase", "timing_class"):
            if not dec.get(k):
                errors.append(f"{at}:DECODE_MISSING:{k}")
        if dec.get("timebase") and dec.get("timebase") not in TIMEBASES:
            errors.append(f"{at}:TIMEBASE")
        if not (isinstance(dec.get("nominal_fps"), (int, float)) and dec["nominal_fps"] > 0):
            errors.append(f"{at}:FPS")
        if not (isinstance(dec.get("frame_count"), int) and dec["frame_count"] > 0):
            errors.append(f"{at}:FRAME_COUNT")
        if dec.get("timing_class") == "VFR_OR_GAPS" and dec.get("timebase") != "PTS":
            errors.append(f"{at}:VFR_REQUIRES_PTS")
        cuts = v.get("camera_cuts") or {}
        if not cuts.get("detector") or not isinstance(cuts.get("cut_frames"), list):
            errors.append(f"{at}:CAMERA_CUTS")
        ann = v.get("annotation") or {}
        if not ann.get("protocol_version"):
            errors.append(f"{at}:ANNOTATION_PROTOCOL")
        annotators = list(ann.get("annotators") or [])
        adj = ann.get("adjudicator")
        if len(annotators) != 2 or len(set(annotators)) != 2:
            errors.append(f"{at}:TWO_DISTINCT_ANNOTATORS_REQUIRED")
        if not adj or adj in annotators:
            errors.append(f"{at}:DISTINCT_ADJUDICATOR_REQUIRED")
        if registry is not None:
            for a in annotators:
                if "contact_annotation" not in scopes.get(a, set()):
                    errors.append(f"{at}:ANNOTATOR_NOT_REGISTERED_FOR_contact_annotation")
            if adj and "contact_adjudication" not in scopes.get(adj, set()):
                errors.append(f"{at}:ADJUDICATOR_NOT_REGISTERED_FOR_contact_adjudication")
        files = ann.get("pass_files_sha256") or {}
        if len(files) < 2 or not ann.get("adjudicated_sha256"):
            errors.append(f"{at}:ANNOTATION_FILES_NOT_HASHED")
        if not v.get("scored_intervals"):
            errors.append(f"{at}:SCORED_INTERVALS")
        if v.get("discipline") not in ("SINGLES", "DOUBLES"):
            errors.append(f"{at}:DISCIPLINE")
        if v.get("discipline") == "DOUBLES" and v.get("in_attribution_evaluation", True):
            hl = v.get("hitter_labels") or {}
            if hl.get("schema") != HITTER_SCHEMA or not hl.get("present"):
                errors.append(f"{at}:DOUBLES_ATTRIBUTION_NEEDS_HITTER_LABELS")
        if part == "HELDOUT" and usage_of is not None and isinstance(sha, str):
            prior = set(usage_of(sha) or ())
            if prior:
                errors.append(f"{at}:HELDOUT_PREVIOUSLY_USED:{','.join(sorted(prior))}")
    for g, parts in sorted(group_part.items()):
        if len(parts) > 1:
            errors.append(f"group:{g}:IN_MORE_THAN_ONE_PARTITION")
    return errors


def validate_hitter_label(label: Dict[str, Any]) -> List[str]:
    errors = []
    if label.get("schema") != HITTER_SCHEMA:
        errors.append("SCHEMA")
    for k in ("contact_ref", "video_sha256", "frame", "annotator", "pass"):
        if label.get(k) in (None, ""):
            errors.append(f"MISSING:{k}")
    h = label.get("hitter") or {}
    if h.get("kind") not in HITTER_KINDS:
        errors.append("HITTER_KIND")
    if h.get("kind") == "PERSON_BOX":
        bb = h.get("box")
        if not (isinstance(bb, list) and len(bb) == 4 and all(isinstance(x, (int, float))
                                                              for x in bb)
                and bb[2] > bb[0] and bb[3] > bb[1]):
            errors.append("HITTER_BOX")
    if label.get("pass") not in (1, 2, "ADJUDICATED"):
        errors.append("PASS")
    return errors


def _iou(a, b) -> float:
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    ua = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / ua if ua > 0 else 0.0


def hitter_track_from_box(box: Sequence[float], players: Sequence[Dict[str, Any]]
                          ) -> Dict[str, Any]:
    """Map an annotator's hitter box to a predicted track at that frame - at evaluation time only.
    None when no track overlaps enough, AMBIGUOUS when two do (that reference is excluded)."""
    hits = [p for p in players if isinstance(p.get("bbox"), (list, tuple))
            and _iou(box, p["bbox"]) >= HITTER_MATCH_IOU]
    if len(hits) == 1:
        return {"track_id": hits[0].get("local_track_id"), "status": "MATCHED"}
    if not hits:
        return {"track_id": None, "status": "NO_TRACK_MATCHES_THE_HITTER_BOX"}
    return {"track_id": None, "status": "AMBIGUOUS"}


def metrics_with_ci(per_match: Dict[str, Dict[str, float]], b: int = 10000,
                    seed: int = 20261010) -> Dict[str, Any]:
    """
    The report an evaluation must produce, every interval resampled by MATCH (whole cluster):
    `per_match[m]` = {tp, fp, fn, minutes, abstained, candidates, timing_abs_frames_sum,
    timing_n, attr_with_ref, attr_attributed, attr_correct}.
    """
    from src.contact_events import eval_plan as EP

    def ci(num, den):
        return EP.cluster_bootstrap(per_match, num, den, b=b, seed=seed)
    rows = {m: dict(v) for m, v in per_match.items()}
    for v in rows.values():
        v.setdefault("tp_fp", v.get("tp", 0) + v.get("fp", 0))
        v.setdefault("tp_fn", v.get("tp", 0) + v.get("fn", 0))
    per_match = rows
    tot = {k: sum(v.get(k, 0) for v in rows.values()) for k in (
        "tp", "fp", "fn", "minutes", "abstained", "candidates", "timing_abs_frames_sum",
        "timing_n", "attr_with_ref", "attr_attributed", "attr_correct")}
    p = tot["tp"] / (tot["tp"] + tot["fp"]) if tot["tp"] + tot["fp"] else None
    r = tot["tp"] / (tot["tp"] + tot["fn"]) if tot["tp"] + tot["fn"] else None
    return {
        "matches": len(rows),
        "precision": ci("tp", "tp_fp"), "recall": ci("tp", "tp_fn"),
        "f1": (round(2 * p * r / (p + r), 4) if p and r else None),
        "false_contacts_per_minute": ci("fp", "minutes"),
        "timing_mae_frames": ci("timing_abs_frames_sum", "timing_n"),
        "abstention_rate": ci("abstained", "candidates"),
        "attribution_accuracy_on_attributed": ci("attr_correct", "attr_attributed"),
        "attribution_accuracy_unknown_counted_wrong": ci("attr_correct", "attr_with_ref"),
        "known_player_coverage": ci("attr_attributed", "attr_with_ref"),
        "resampling_unit": "MATCH",
        "note": "coverage and accuracy are reported apart; neither is a blend of the other",
    }
