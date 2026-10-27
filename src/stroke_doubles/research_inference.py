"""
Four-player stroke research inference (`four_player_stroke_research/1`): pose + racket + shuttle
-> contact, hitter and stroke as THREE SEPARATE research predictions. RESEARCH ONLY and
DISABLED by its own switch (config/four_player_stroke_research.json). Nothing in production
imports it; it changes no routing, flag, record or file.

    FourPlayerStrokeResearch.run(frames, contacts, video)
        frames    the perception records already produced. No video path is taken, so no
                  video is opened or decoded (the timeline is built from record timestamps)
        contacts  the existing contact events, never re-detected
        video     {fps, width, height, match_format}
    reused     DoublesStrokePipeline.build_context / detect_candidate_hit / attribute_hitter:
               the contact page's court plan, timeline and observed trajectory, and the
               unchanged doubles_attribution rule
    features   research_features.extract
    decisions  research_rules.predict_contact / predict_hitter / classify_stroke

FRAME INDICES
    The input is audited before use: a non-integer or negative frame index, a duplicated frame
    index, or a timestamp that does not increase is reported. A contact whose evidence window
    touches such a frame keeps its contact and hitter predictions, flagged, and its stroke
    ABSTAINS (FRAME_INDEX_ERROR_IN_WINDOW). Nothing is renumbered or repaired.

EVERY OUTPUT IS UNVERIFIED_RESEARCH_OUTPUT
    `validated` is always false. `evaluate` reports NOT_EVALUATED unless eligible ground truth
    is supplied with a rights check that passes, and none exists today: no rights-cleared
    four-player footage, no adjudicated labels, no approved taxonomy. Reference datasets and
    AI- or reference-suggested labels are refused as ground truth.
"""
from __future__ import annotations

import json
import os
import re
from typing import Any, Callable, Dict, List, Optional, Sequence

from src.stroke_doubles import pipeline as P
from src.stroke_doubles import research_features as RF
from src.stroke_doubles import research_rules as RR

VERSION = "four_player_stroke_research/1"
RESULT_SCHEMA = "four_player_stroke_research_result/1"
EVENT_SCHEMA = "four_player_stroke_research_event/1"
CONFIG_SCHEMA = "four_player_stroke_research_config/1"
GROUND_TRUTH_SCHEMA = "four_player_stroke_ground_truth/1"
OUTPUT_LABEL = "UNVERIFIED_RESEARCH_OUTPUT"
CONFIG_PATH = os.path.join(P.ROOT, "config", "four_player_stroke_research.json")

DISABLED, OK, INSUFFICIENT_INPUT, ERROR = "DISABLED", "OK", "INSUFFICIENT_INPUT", "ERROR"
NOT_EVALUATED, EVALUATED = "NOT_EVALUATED", "EVALUATED"
FORMATS = (P.SINGLES, P.DOUBLES)
DEFAULTS: Dict[str, Any] = {"enabled": False, "features": {}, "rules": {},
                            "labels": list(RR.DRAFT_LABELS), "include_features": True,
                            "include_tensor": False}
DOC_KEYS = ("schema", "status", "production_routing", "taxonomy_source", "taxonomy_status")

RALLY_STATUSES = ("RALLY_CANDIDATE", "RALLY_OBSERVATION")
ELIGIBLE_ADJUDICATION = ("CONFIRMED_AGREEMENT", "RESOLVED")
REFERENCE_SOURCE_MARKERS = ("BFMD", "SHUTTLESET", "S2", "FINEBADMINTON", "FB20K",
                            "VIDEOBADMINTON", "DRONE_BD", "KWYOKE", "TRACKNET", "REFERENCE",
                            "AI_PROPOSED", "SYNTHETIC", "RESEARCH_OUTPUT")


# ------------------------------------------------------------------ configuration
def load_config(path: str = CONFIG_PATH) -> Dict[str, Any]:
    """Fail CLOSED: an unreadable or inconsistent file means disabled, with the reasons."""
    try:
        with open(path, encoding="utf-8") as fh:
            raw = json.load(fh)
        if not isinstance(raw, dict):
            raise ValueError("not an object")
    except (OSError, ValueError) as exc:
        return {**DEFAULTS, "enabled": False,
                "config_problems": ["CONFIG_UNREADABLE:%s" % type(exc).__name__]}
    return check_config(raw)


def check_config(raw: Dict[str, Any]) -> Dict[str, Any]:
    cfg = {**DEFAULTS, **{k: v for k, v in raw.items() if k in DEFAULTS}}
    # `config_problems` is derived (a loaded config passed back in), never a setting
    problems = ["UNKNOWN_SETTING:%s" % k for k in raw
                if k not in DEFAULTS and k not in DOC_KEYS and not k.endswith("_note")
                and k != "config_problems"]
    if raw.get("schema", CONFIG_SCHEMA) != CONFIG_SCHEMA:
        problems.append("CONFIG_SCHEMA_MISMATCH")
    if not isinstance(cfg["enabled"], bool):
        problems.append("ENABLED_NOT_A_BOOLEAN")
    for k in ("include_features", "include_tensor"):
        if not isinstance(cfg[k], bool):
            problems.append("SETTING_NOT_A_BOOLEAN:%s" % k)
    for k, check in (("features", RF.config_problems), ("rules", RR.config_problems)):
        if not isinstance(cfg[k], dict):
            problems.append("SETTINGS_NOT_AN_OBJECT:%s" % k)
        else:
            problems += check(cfg[k])
    labels = cfg["labels"]
    if not (isinstance(labels, list) and labels and len(set(labels)) == len(labels)
            and all(l in RR.RULES for l in labels)):
        problems.append("LABELS_NOT_A_SUBSET_OF_THE_DRAFT_TAXONOMY")
    if problems:
        cfg["enabled"] = False
    cfg["config_problems"] = problems
    return cfg


def _rule_cfg(cfg):
    return {**RR.DEFAULT_CONFIG, **(cfg.get("rules") or {})}


def _feature_cfg(cfg):
    return {**RF.DEFAULT_CONFIG, **(cfg.get("features") or {})}


# ------------------------------------------------------------------ input audit
def frame_audit(frames: Sequence[Any]) -> Dict[str, Any]:
    """Frame-index and timestamp problems of the input records, reported, never repaired."""
    seen, dup, neg, non_int, ts_bad = set(), set(), [], 0, []
    last_t = None
    for r in frames:
        f = r.get("frame_index") if isinstance(r, dict) else None
        if not RF._int(f):
            non_int += 1
            continue
        if f < 0:
            neg.append(f)
            continue
        if f in seen:
            dup.add(f)
        seen.add(f)
    timed = sorted((r["frame_index"], r.get("timestamp_seconds")) for r in frames
                   if isinstance(r, dict) and RF._int(r.get("frame_index"))
                   and r["frame_index"] >= 0 and r["frame_index"] not in dup
                   and RF._num(r.get("timestamp_seconds")))
    for f, t in timed:
        if last_t is not None and t <= last_t:
            ts_bad.append(f)
        last_t = t
    bad = sorted(dup | set(ts_bad))
    return {"records": len(frames), "non_integer_frame_index": non_int,
            "negative_frame_index": sorted(neg), "duplicate_frame_index": sorted(dup),
            "non_increasing_timestamp_frames": ts_bad, "bad_frames": bad,
            "clean": not (non_int or neg or dup or ts_bad)}


# ------------------------------------------------------------------ serve context
def serve_context(ctx, hit: Dict[str, Any], earlier: Sequence[Dict[str, Any]],
                  rules: Dict[str, Any]) -> Dict[str, Any]:
    """TRUE / FALSE / UNKNOWN for "is this contact a serve", from rally-segmentation
    candidates (NOT_VALIDATED) and this video's earlier contacts. Symmetric: FALSE needs as
    much evidence as TRUE."""
    f = hit["frame_index"]
    rally = ((ctx.by_frame.get(f) or {}).get("experimental_analytics") or {}).get("rally")
    base = {"source": "rally_segmentation", "validated": False}
    if not isinstance(rally, dict) or rally.get("rally_id") is None or \
            rally.get("status") not in RALLY_STATUSES:
        return {**base, "value": RR.SERVE_UNKNOWN, "rally_id": None,
                "reasons": ["NO_RALLY_CANDIDATE_AT_CONTACT"]}
    rid = rally["rally_id"]
    out = {**base, "rally_id": rid}
    times = getattr(ctx, "times", None) or {}

    def t(frame):
        v = times.get(frame)
        return float(v) if RF._num(v) else (frame / float(ctx.fps) if ctx.fps else None)

    t_hit = t(f)
    mine = [e for e in earlier if e.get("rally_id") == rid and e["frame"] < f]
    window = rules["serve_excluded_if_previous_contact_within_s"]
    close = [e for e in mine if e["trajectory_support"] == RR.SUPPORTED and t_hit is not None
             and t(e["frame"]) is not None and 0 < t_hit - t(e["frame"]) <= window]
    if close:
        return {**out, "value": RR.SERVE_FALSE,
                "reasons": ["SUPPORTED_CONTACT_%d_FRAMES_EARLIER_IN_THE_RALLY"
                            % (f - close[-1]["frame"])]}
    if mine:
        return {**out, "value": RR.SERVE_UNKNOWN,
                "reasons": ["EARLIER_CONTACTS_IN_THE_RALLY_NOT_SUPPORTED_OR_FAR"]}
    start = rally.get("start") if isinstance(rally.get("start"), dict) else {}
    sf = start.get("frame")
    if start.get("status") != "START_OBSERVED" or not RF._int(sf):
        return {**out, "value": RR.SERVE_UNKNOWN, "reasons": ["RALLY_START_NOT_OBSERVED"]}
    run = ctx.run_for(sf)
    if run is None or run["first_frame"] == sf:
        # a rally "starting" where the records start (video start, camera cut, frame gap)
        # may have begun before them: its first visible contact is not shown to be the serve
        return {**out, "value": RR.SERVE_UNKNOWN, "reasons": [
            "RALLY_START_OUTSIDE_A_RUN" if run is None
            else "RALLY_STARTS_AT_A_RUN_START:%s" % run.get("starts_because")]}
    ts = t(sf)
    if ts is None or t_hit is None or t_hit < ts:
        return {**out, "value": RR.SERVE_UNKNOWN, "reasons": ["NO_TIME_FROM_RALLY_START"]}
    if t_hit - ts > rules["serve_max_delay_from_rally_start_s"]:
        return {**out, "value": RR.SERVE_UNKNOWN,
                "reasons": ["FIRST_DETECTED_CONTACT_%.2fS_AFTER_RALLY_START" % (t_hit - ts)]}
    return {**out, "value": RR.SERVE_TRUE,
            "reasons": ["FIRST_CONTACT_%.2fS_AFTER_AN_OBSERVED_RALLY_START" % (t_hit - ts)]}


# ------------------------------------------------------------------ the component
class FourPlayerStrokeResearch:
    def __init__(self, config: Optional[Dict[str, Any]] = None,
                 config_path: str = CONFIG_PATH, pipeline=None):
        self.cfg = check_config(config) if config is not None else load_config(config_path)
        self._pipe = pipeline

    def pipeline(self):
        if self._pipe is None:
            self._pipe = P.DoublesStrokePipeline(config=dict(P.DEFAULTS), backend=None)
        return self._pipe

    def health_check(self) -> Dict[str, Any]:
        return {"version": VERSION, "enabled": bool(self.cfg.get("enabled")),
                "config_problems": list(self.cfg.get("config_problems") or []),
                "status": "RESEARCH_ONLY" if self.cfg.get("enabled") else "NOT_OPERATIONAL",
                "production_routing": "NONE",
                "temporal_model": RF.ResearchTemporalModel().training_status(),
                "accuracy": NOT_EVALUATED, "label": OUTPUT_LABEL}

    def _result(self, status, reasons=(), **kw):
        return {"schema": RESULT_SCHEMA, "version": VERSION, "status": status,
                "label": OUTPUT_LABEL, "research_only": True, "validated": False,
                "events": [], "skipped": [], "reasons": list(reasons), **kw}

    def run(self, frames: Sequence[dict], contacts: Sequence[Dict[str, Any]],
            video: Dict[str, Any], ground_truth: Optional[Dict[str, Any]] = None,
            rights_check: Optional[Callable[[str], bool]] = None) -> Dict[str, Any]:
        """Every anchor contact of one video, each once. Disabled: nothing is read."""
        if not self.cfg.get("enabled"):
            return self._result(DISABLED, self.cfg.get("config_problems") or [])
        bad = P.validate_video(video)
        if not bad and video.get("match_format") not in FORMATS:
            bad.append("MATCH_FORMAT_NOT_ESTABLISHED_FAIL_CLOSED")
        if bad:
            return self._result(INSUFFICIENT_INPUT, bad)
        frames = list(frames)
        audit = frame_audit(frames)
        usable = [r for r in frames if isinstance(r, dict) and RF._int(r.get("frame_index"))
                  and r["frame_index"] >= 0]
        pipe = self.pipeline()
        ctx = pipe.build_context(usable, video)
        found = pipe.detect_candidate_hit(contacts, ctx.video_id, fps=video["fps"])
        events, earlier = [], []
        for hit in found["hits"]:
            events.append(self.event(hit, ctx, video, audit, earlier))
        counts: Dict[str, int] = {}
        for e in events:
            k = "%s:%s" % (e["stroke"]["status"], e["stroke"].get("label") or
                           ",".join(e["stroke"].get("abstain_reasons") or []))
            counts[k] = counts.get(k, 0) + 1
        from src.contact_events import doubles_attribution as DA
        return self._result(
            OK, [], events=events, skipped=found["skipped"], match_format=video["match_format"],
            match_ref=DA.video_ref(ctx.video_id), frame_audit=audit, counts=counts,
            court_plan={"shots_with_court": ctx.plan["shots_with_court"],
                        "shots_without_court": ctx.plan["shots_without_court"]},
            config={"features": _feature_cfg(self.cfg), "rules": _rule_cfg(self.cfg),
                    "labels": list(self.cfg["labels"]),
                    "feature_fingerprint": RF.fingerprint(_feature_cfg(self.cfg)),
                    "rule_fingerprint": RF.fingerprint(_rule_cfg(self.cfg))},
            evaluation=evaluate(events, ground_truth, fps=video["fps"],
                                rights_check=rights_check))

    def event(self, hit: Dict[str, Any], ctx, video: Dict[str, Any], audit: Dict[str, Any],
              earlier: List[Dict[str, Any]]) -> Dict[str, Any]:
        from src.contact_events import doubles_attribution as DA
        rules, labels = _rule_cfg(self.cfg), tuple(self.cfg["labels"])
        try:
            att = self.pipeline().attribute_hitter(hit, ctx)
        except Exception as exc:                                       # noqa: BLE001
            att = {"attribution": "UNKNOWN", "track_id": None, "versions": {},
                   "unknown_reasons": ["ATTRIBUTION_FAILED:%s" % type(exc).__name__]}
        feats = RF.extract(ctx, hit, att, _feature_cfg(self.cfg), bad_frames=audit["bad_frames"],
                           frame_height=video.get("height"),
                           with_tensor=self.cfg["include_tensor"])
        contact = RR.predict_contact(feats, rules)
        hitter = RR.predict_hitter(att, feats)
        serve = serve_context(ctx, hit, earlier, rules)
        stroke = RR.classify_stroke(feats, hitter, contact, serve["value"], rules, labels)
        earlier.append({"frame": hit["frame_index"], "rally_id": serve.get("rally_id"),
                        "trajectory_support": contact["trajectory_support"]})
        sig = feats["signals"]
        used = [{"signal": c["signal"], "band": c["observed"],
                 "value": sig[c["signal"]]["value"] if c["signal"] in sig else serve["value"]}
                for c in ((stroke.get("rules") or {}).get(stroke.get("label") or "", {})
                          .get("conditions") or []) if c["state"] != "NOT_EVALUABLE"]
        hitter_used = ["doubles_attribution.reach_ratio", "shuttle_trajectory.OBSERVED"] \
            if hitter["status"] != RR.H_UNKNOWN else []
        rec = {
            "schema": EVENT_SCHEMA, "label": OUTPUT_LABEL, "research_only": True,
            "validated": False, "event_id": hit["event_id"],
            "match_ref": DA.video_ref(ctx.video_id), "frame_index": hit["frame_index"],
            "timestamp_s": contact["timestamp_s"],
            "provenance": {"contact_event_id": hit.get("source_event_id"),
                           "contact_source_status": hit.get("contact_status"),
                           "contact_time_s_from_event": hit.get("contact_time_s"),
                           "frame_index": "RECORD_FRAME_INDEX_0_BASED_PRESENTATION_ORDER",
                           "timebase": getattr(getattr(ctx, "timeline", None), "source", None),
                           "track_ids": "LOCAL_TRACKER_IDS_NOT_PERSONS",
                           "rally_id": serve.get("rally_id")},
            "contact": contact, "hitter": hitter, "stroke": stroke, "serve_context": serve,
            "supporting_signals": {"contact": contact["supporting_signals"],
                                   "hitter": hitter_used, "stroke": used},
            "missing_signals": [{"signal": n, "state": s["state"], "reason": s.get("reason")}
                                for n, s in sorted(sig.items()) if s["state"] != RF.MEASURED],
            "uncertainty": RR.uncertainty(feats, contact, hitter, stroke, serve),
            "versions": {"research": VERSION, "features": RF.VERSION, "rules": RR.VERSION,
                         "pipeline": P.VERSION, **(att.get("versions") or {}),
                         "feature_config": RF.fingerprint(_feature_cfg(self.cfg)),
                         "rule_config": RF.fingerprint(rules)},
        }
        if self.cfg["include_features"]:
            rec["features"] = feats
        return rec


# ------------------------------------------------------------------ evaluation interface
def _not_evaluated(reasons: Sequence[str]) -> Dict[str, Any]:
    return {"status": NOT_EVALUATED, "reasons": list(reasons), "value": None}


def item_problems(item: Any) -> List[str]:
    """Why one ground-truth item may not count. Reference and suggested labels never do."""
    if not isinstance(item, dict):
        return ["ITEM_NOT_AN_OBJECT"]
    out = []
    if not RF._int(item.get("frame")) or item["frame"] < 0:
        out.append("NO_VALID_FRAME")
    if item.get("origin") != "MANUAL":
        out.append("ORIGIN_NOT_MANUAL:%s" % item.get("origin"))
    if item.get("adjudication") not in ELIGIBLE_ADJUDICATION:
        out.append("NOT_ADJUDICATED:%s" % item.get("adjudication"))
    if item.get("ai_suggestions_shown") is not False:
        out.append("SUGGESTIONS_WERE_VISIBLE_OR_UNRECORDED")
    # values only (never key names), matched as whole tokens
    text = json.dumps([item.get(k) for k in ("source", "origin", "source_refs",
                                             "reference_refs")], default=str).upper()
    hits = [m for m in REFERENCE_SOURCE_MARKERS
            if re.search(r"(?<![A-Z0-9])%s(?![A-Z0-9])" % m, text)]
    if hits or item.get("reference_refs"):
        out.append("REFERENCE_LABELS_ARE_NOT_GROUND_TRUTH:%s" % ",".join(hits or ["refs"]))
    return out


def ground_truth_problems(gt: Any, events: Sequence[Dict[str, Any]],
                          rights_check: Optional[Callable[[str], bool]]) -> List[str]:
    if gt is None:
        return ["NO_ELIGIBLE_GROUND_TRUTH"]
    if not isinstance(gt, dict) or gt.get("schema") != GROUND_TRUTH_SCHEMA:
        return ["GROUND_TRUTH_SCHEMA_MISMATCH"]
    out = []
    if gt.get("labelling") != "BLIND_TWO_PASS_ADJUDICATED":
        out.append("NOT_BLIND_TWO_PASS_ADJUDICATED")
    if gt.get("independent_of_this_baseline") is not True:
        out.append("INDEPENDENCE_FROM_THIS_BASELINE_NOT_DECLARED")
    sha = gt.get("video_sha256")
    if not (isinstance(sha, str) and len(sha) == 64):
        out.append("NO_VIDEO_SHA256")
    elif rights_check is None:
        out.append("RIGHTS_NOT_VERIFIED:NO_RIGHTS_CHECK_SUPPLIED")
    else:
        try:
            if rights_check(sha) is not True:
                out.append("RIGHTS_CHECK_DID_NOT_PASS")
        except Exception as exc:                                       # noqa: BLE001
            out.append("RIGHTS_CHECK_FAILED:%s" % type(exc).__name__)
    refs = {e.get("match_ref") for e in events}
    if events and refs != {gt.get("match_ref")}:
        out.append("GROUND_TRUTH_IS_FOR_ANOTHER_VIDEO")
    if not isinstance(gt.get("items"), list):
        out.append("NO_ITEMS")
    return out


def to_metric_rows(events: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The research events in the form src/stroke_doubles/metrics.event_metrics reads."""
    return [{"frame_index": e["frame_index"],
             "hitter_attribution_status": "candidate"
             if e["hitter"]["status"] == RR.H_CANDIDATE else "unknown",
             "track_id": e["hitter"]["track_id"],
             "classification_status": "classified"
             if e["stroke"]["status"] == RR.CLASSIFIED else "abstained",
             "stroke_label": e["stroke"]["label"]} for e in events
            if e.get("schema") == EVENT_SCHEMA]


def evaluate(events: Sequence[Dict[str, Any]], ground_truth: Optional[Dict[str, Any]] = None,
             fps: Optional[float] = None,
             rights_check: Optional[Callable[[str], bool]] = None) -> Dict[str, Any]:
    """Contact accuracy, four-player hitter attribution and stroke classification, each kept
    apart. NOT_EVALUATED with the reasons unless the ground truth is eligible; never a number
    otherwise. Hitter items carry the track id resolved from a drawn person box
    (evaluation_manifest.hitter_track_from_box); dataset letters A-D are never compared."""
    base = {"label": "NO PERFORMANCE IS CLAIMED WITHOUT ELIGIBLE GROUND TRUTH",
            "ground_truth_schema": GROUND_TRUTH_SCHEMA}
    problems = ground_truth_problems(ground_truth, events, rights_check)
    if not problems and not RF._num(fps):
        problems = ["NO_FPS_FOR_THE_MATCHING_TOLERANCE"]
    if problems:
        nr = _not_evaluated(problems)
        return {**base, "contact_accuracy": nr, "hitter_attribution": nr,
                "stroke_classification": nr, "excluded_items": None}
    items = ground_truth["items"]
    excluded = [{"index": i, "problems": item_problems(it)} for i, it in enumerate(items)
                if item_problems(it)]
    keep = [it for i, it in enumerate(items) if not item_problems(it)]
    if not keep:
        nr = _not_evaluated(["EMPTY_DENOMINATOR_AFTER_ELIGIBILITY"])
        return {**base, "contact_accuracy": nr, "hitter_attribution": nr,
                "stroke_classification": nr, "excluded_items": excluded}
    from src.contact_events.evaluation import tolerance_frames
    from src.stroke_doubles import metrics as M
    tax = ground_truth.get("taxonomy") if isinstance(ground_truth.get("taxonomy"), dict) else {}
    approved = tax.get("status") == "APPROVED" and isinstance(tax.get("labels"), list)
    labels = list(tax["labels"]) if approved else list(RR.DRAFT_LABELS)
    reference = [{"frame": it["frame"], "track_id": it.get("track_id")
                  if RF._int(it.get("track_id")) else None,
                  "stroke": it.get("stroke") if approved and it.get("stroke") in labels
                  else None} for it in keep]
    m = M.event_metrics(to_metric_rows(events), reference, tolerance_frames(float(fps)), labels)
    out = {**base, "excluded_items": excluded, "tolerance_frames": tolerance_frames(float(fps)),
           "contact_accuracy": {"status": EVALUATED, "hit_detection": m["hit_detection"],
                                "timing": m["timing"]}}
    if any(r["track_id"] is not None for r in reference):
        out["hitter_attribution"] = {"status": EVALUATED, **m["hitter_attribution"]}
    else:
        out["hitter_attribution"] = _not_evaluated(["NO_HITTER_GROUND_TRUTH"])
    if not approved:
        out["stroke_classification"] = _not_evaluated(["TAXONOMY_NOT_APPROVED"])
    elif not any(r["stroke"] is not None for r in reference):
        out["stroke_classification"] = _not_evaluated(["NO_STROKE_GROUND_TRUTH"])
    else:
        out["stroke_classification"] = {"status": EVALUATED,
                                        "classification": m["classification"],
                                        "stroke_given_hitter": m["stroke_given_hitter"],
                                        "abstention": m["abstention"]}
    return out
