"""
Offline evaluation of doubles_stroke_event/1 (`doubles_stroke_offline_evaluation/1`), SINGLES and
DOUBLES reported SEPARATELY. Independent of the production path: it never writes a config,
never enables anything, and runs only on an authorised, labelled, frozen dataset.

PREREQUISITES (all missing today, so the status is BLOCKED and the exit code 3)
    dataset     a frozen contact evaluation manifest (config/contact_evaluation_manifest.json,
                validated by src/contact_events/evaluation_manifest) with the readiness record
                (outputs/contact_stroke/next_eval/readiness.json) fully met
    hitters     blind hitter-box labels (`contact_hitter_label/1`, protocol v3) on every doubles
                video - the only way to score attribution among FOUR players
    strokes     stroke labels in the evaluated classifier's OWN taxonomy
    classifier  SINGLES: a verified checkpoint behind the configured backend;
                DOUBLES: a validated four-player classifier - none exists
    criteria    acceptance thresholds for hitter attribution and stroke accuracy, set by the
                owner BEFORE results are seen. The project's contact bar (precision lower bound
                >= 0.80, recall lower bound >= 0.70, CONTACT_GROUND_TRUTH_FINAL.json, PROPOSED)
                covers hit timing only

BASELINES (explicit, compared on the same events)
    hit detection        the frozen production contact detector (arm A of contact plan v1)
    hitter attribution   NEAREST WRIST: the player whose visible wrist is closest to an observed
                         shuttle, with no court side, margin, overlap or motion check
                         (`nearest_wrist_baseline`) - the rule doubles_attribution must beat
    stroke               none can be run until a classifier exists

    python scripts/doubles_stroke_offline_evaluation.py --check            print, exit 3 if BLOCKED
    python scripts/doubles_stroke_offline_evaluation.py --check --write    ... also
                        outputs/stroke_classification/doubles/evaluation_status.json
"""
from __future__ import annotations

import datetime
import json
import os
import sys
from typing import Any, Dict, List, Optional, Sequence

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.stroke_doubles import metrics as MX                            # noqa: E402
from src.stroke_doubles import pipeline as P                            # noqa: E402

VERSION = "doubles_stroke_offline_evaluation/1"
MANIFEST = os.path.join(ROOT, "config", "contact_evaluation_manifest.json")
READINESS = os.path.join(ROOT, "outputs", "contact_stroke", "next_eval", "readiness.json")
CRITERIA = os.path.join(ROOT, "config", "doubles_stroke_acceptance_criteria.json")
STROKE_MANIFEST = os.path.join(ROOT, "config", "doubles_stroke_evaluation_manifest.json")
TEMPLATE = os.path.join(ROOT, "config", "doubles_stroke_evaluation_manifest.template.json")
OUT = os.path.join(ROOT, "outputs", "stroke_classification", "doubles", "evaluation_status.json")


def prerequisites() -> Dict[str, Any]:
    common: List[str] = []
    hitter: List[str] = []          # doubles only: in singles the court side names the hitter
    if not os.path.isfile(MANIFEST):
        common.append("NO_FROZEN_EVALUATION_MANIFEST")
        hitter.append("NO_HITTER_IDENTITY_LABELS")
    if os.path.isfile(READINESS):
        r = json.load(open(READINESS, encoding="utf-8"))
        common += ["READINESS_UNMET:%s" % (p.get("name") or p.get("prerequisite"))
                   for p in r.get("prerequisites") or [] if not p.get("met")]
    else:
        common.append("NO_READINESS_RECORD")
    from src.stroke_doubles import acceptance as ACC
    criteria = ACC.load(CRITERIA)
    criteria_state = ACC.state(criteria) if criteria is not None else "ABSENT"
    if criteria is None:
        common.append("NO_ACCEPTANCE_THRESHOLDS_FOR_ATTRIBUTION_OR_STROKE")
    elif criteria_state == "PROPOSED":
        common.append("ACCEPTANCE_VALUES_NOT_SET_BY_OWNER")
    elif criteria_state != "VALID":
        common.append("ACCEPTANCE_CRITERIA_INVALID")
    from src.stroke_doubles import evaluation_manifest as DEM
    manifest_errors: List[str] = []
    if not os.path.isfile(STROKE_MANIFEST):
        common.append("NO_DOUBLES_STROKE_EVALUATION_MANIFEST")
    else:
        manifest = json.load(open(STROKE_MANIFEST, encoding="utf-8"))
        manifest_errors = DEM.validate(manifest)
        if manifest_errors:
            common.append("DOUBLES_STROKE_EVALUATION_MANIFEST_INVALID")
        from src.stroke_temporal import rights_review as RR
        rights = DEM.rights_check(manifest, RR.RightsReviews())
        if rights:
            common.append("SESSION_RIGHTS_NOT_CLEARED_FOR_EVALUATION")
            manifest_errors += rights
    pipe = P.DoublesStrokePipeline()
    singles = list(common)
    v = pipe.validate_checkpoint()
    if not v.get("ok"):
        singles.append("NO_VERIFIED_SINGLES_CLASSIFIER:%s" % ",".join(v.get("reasons") or []))
    singles.append("NO_STROKE_LABELS_IN_A_CLASSIFIER_TAXONOMY")
    doubles = list(common) + hitter + ["NO_VALIDATED_FOUR_PLAYER_STROKE_CLASSIFIER",
                                       "NO_STROKE_LABELS_IN_A_CLASSIFIER_TAXONOMY"]
    return {"version": VERSION, "status": "BLOCKED" if (singles or doubles) else "READY",
            "blockers": common,
            "singles": {"status": "BLOCKED" if singles else "READY", "blockers": singles},
            "doubles": {"status": "BLOCKED" if doubles else "READY", "blockers": doubles,
                        "hitter_attribution": "BLOCKED" if (common or hitter) else "READY"},
            "manifest_errors": manifest_errors[:50],
            "acceptance_criteria_state": criteria_state,
            "acceptance_values_missing": len(ACC.missing_owner_values(criteria))
            if criteria_state == "PROPOSED" else None,
            "template_is_refused": "TEMPLATE_IS_NOT_A_DATASET" in DEM.validate(
                json.load(open(TEMPLATE, encoding="utf-8"))) if os.path.isfile(TEMPLATE)
            else None,
            "pipeline_enabled_in_production": bool(P.load_config().get("enabled"))}


def nearest_wrist_baseline(attribution: Dict[str, Any]) -> Optional[int]:
    """The naive rule: the smallest wrist-to-shuttle distance wins, nothing else is checked."""
    rows = [r for r in ((attribution.get("evidence_refs") or {}).get("players_considered")
                        or []) if r.get("distance_px") is not None]
    return min(rows, key=lambda r: (r["distance_px"], r["track_id"]))["track_id"] if rows \
        else None


def run(videos: Sequence[Dict[str, Any]], pipe: "P.DoublesStrokePipeline",
        labels: Sequence[str], tol_frames: int, min_support: int = 20) -> Dict[str, Any]:
    """`videos`: [{"frames", "contacts", "video" (context incl. match_format), "reference"}].
    Singles and doubles are scored separately; the nearest-wrist baseline on the same hits."""
    out: Dict[str, Any] = {}
    for fmt in (P.SINGLES, P.DOUBLES):
        events, refs, base_events = [], [], []
        for v in videos:
            if v["video"]["match_format"] != fmt:
                continue
            res = pipe.predict_events(v["frames"], v["contacts"], v["video"])
            events += res["events"]
            refs += v["reference"]
            ctx = pipe.build_context(v["frames"], v["video"])
            for h in pipe.detect_candidate_hit(v["contacts"], ctx.video_id)["hits"]:
                tid = nearest_wrist_baseline(pipe.attribute_hitter(h, ctx))
                base_events.append({"frame_index": h["frame_index"], "track_id": tid,
                                    "hitter_attribution_status": "candidate" if tid is not None
                                    else "unknown_hitter", "classification_status": None})
        if not refs:
            out[fmt.lower()] = {"status": "NO_DATA"}
            continue
        out[fmt.lower()] = {
            "reference_hits": len(refs), "events": len(events),
            "metrics": MX.event_metrics(events, refs, tol_frames, labels),
            "baseline_nearest_wrist": MX.event_metrics(base_events, refs, tol_frames,
                                                       labels)["hitter_attribution"],
            "by_condition": MX.stratified(events, refs, tol_frames, labels,
                                          lambda r: r.get("conditions") or ["none"],
                                          min_support),
            "by_hitter_track": MX.stratified(events, refs, tol_frames, labels,
                                             lambda r: [r.get("track_id")], min_support),
            "by_side": MX.stratified(events, refs, tol_frames, labels,
                                     lambda r: [r.get("side") or "unknown"], min_support),
            "by_class": MX.stratified(events, refs, tol_frames, labels,
                                      lambda r: [r.get("stroke") or "unlabelled"], min_support),
            "by_match": MX.stratified(events, refs, tol_frames, labels,
                                      lambda r: [r.get("match") or "unknown"], min_support),
            "by_camera": MX.stratified(events, refs, tol_frames, labels,
                                       lambda r: [r.get("camera") or "unknown"], min_support)}
    out["versions"] = versions()
    return out


def versions() -> Dict[str, Any]:
    """What produced a result: code versions and config fingerprints (read-only)."""
    import hashlib
    import subprocess
    from src.contact_events import doubles_attribution as DA
    from src.stroke_doubles import contract as K
    from src.stroke_doubles import evaluation_manifest as DEM
    try:
        head = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True,
                              cwd=ROOT, timeout=20).stdout.strip() or None
    except (OSError, subprocess.SubprocessError):
        head = None
    cfg = os.path.join(ROOT, "config", "doubles_stroke_classification.json")
    return {"pipeline": P.VERSION, "event_schema": K.EVENT_SCHEMA, "metrics": MX.VERSION,
            "manifest_schema": DEM.SCHEMA, "evaluator": VERSION,
            "attribution_config": DA.config_fingerprint(DA.DEFAULT_CONFIG),
            "pipeline_config_sha256": hashlib.sha256(open(cfg, "rb").read()).hexdigest()
            if os.path.isfile(cfg) else None,
            "git_head": head, "working_tree_note": "uncommitted changes may exist; the "
            "pipeline_config hash and versions identify the evaluated code path"}


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    pre = prerequisites()
    doc = {**pre, "checked_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
           "metrics": None}
    if "--write" in argv:
        os.makedirs(os.path.dirname(OUT), exist_ok=True)
        with open(OUT, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(doc, fh, indent=1)
    print(json.dumps(doc, indent=1))
    if pre["status"] != "READY":
        return 3
    raise SystemExit("prerequisites met: load the frozen manifest's videos and labels and call "
                     "run() under the owner's evaluation authorisation")


if __name__ == "__main__":
    raise SystemExit(main())
