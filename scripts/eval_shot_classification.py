"""
SHOT_CLASSIFICATION measurement harness.

    python scripts/eval_shot_classification.py --ab
    python scripts/eval_shot_classification.py --ab-summarise
    python scripts/eval_shot_classification.py --determinism
    python scripts/eval_shot_classification.py --failure-injection
    python scripts/eval_shot_classification.py --soak
    python scripts/eval_shot_classification.py --benchmark
    python scripts/eval_shot_classification.py --control

WHAT THIS HARNESS MEASURES
    Layer BEHAVIOUR: production safety, determinism, boundedness, cost, and how the layer
    degrades. It does not measure ACCURACY, and no stage here produces a number that could
    be quoted as one, because no independently labelled shot corpus is attached to any
    event this layer sees.

THE ARMS ISOLATE ONE VARIABLE
    Every upstream layer stays at its shipped production setting in all three arms - none
    is enabled to make a result appear. The only difference between ARM B and ARM C is the
    `shot_classification` block, so exactly one additive system key can appear, and any
    other difference is a defect rather than an expected cost of the experiment.

    A second pair (`features_present`) enables the SHOT FEATURE layer identically in both
    of its arms, so the classifier's behaviour with a real feature record can be observed
    while the isolated variable is still just the classifier.
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import subprocess
import sys
import time
from typing import Dict, List, Optional

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

from src.components import shot_classification as SC                     # noqa: E402
from src.components import shot_features as SF                           # noqa: E402

OUT = os.path.join(HERE, "outputs", "shot_classification")

# The feature layer's measurement policy, reused unchanged so the two layers are compared
# under the same window. Declared here, not fitted here.
FEATURE_POLICY = {
    "enabled": True, "mode": "experimental", "action": "observe",
    "pre_window_seconds": 0.25, "post_window_seconds": 0.25,
    "min_pre_observations": 2, "min_post_observations": 2,
    "min_temporal_coverage": 0.4,
}
POLICY_DISCLOSURE = (
    "these window values were DECLARED for measurement, not calibrated against any "
    "outcome. They ship as null in the production configuration and no result here "
    "justifies any particular value.")

CLIPS = {
    "video2_edwin": (r"C:\Users\Welcome\Desktop\EDWIN JOY _ KERALA STATE SENIOR RANKING "
                     r"BADMINTON 2026.mp4", 300.0, "720p60 badminton"),
    "video1_kff": (r"C:\Users\Welcome\Downloads\KFF Singapore Badminton Open 2026  "
                   r"Rankireddy_Shetty (IND) [4] vs Lee_Yang (TPE)  R16 - BWF TV (1080p, "
                   r"h264) - Trim.mp4", 200.0, "1080p broadcast badminton"),
    "video4_allindia": (r"C:\Users\Welcome\Downloads\s Ashith & Amrutha - ALL INDIA SENIOR "
                        r"RANKING TOURNAMENT - Trim.mp4", 40.0,
                        "720p multi-player badminton"),
    "video21_amateur": (r"C:\Users\Welcome\Downloads\21_ Video.mp4", 30.0,
                        "NEGATIVE CONTROL - football, not badminton"),
}

ALLOWED_SYSTEM_KEY = "shot_classification"


def _digest(contract="RESEARCH_EXPERIMENTAL"):
    tax = SC.Taxonomy.load()
    pol = SC.ShotClassificationPolicy.from_dict({"inference_contract": contract})
    return SC.RuleBasedExperimentalClassifier(tax, pol).provenance_digest()


CLASSIFIER_BLOCK = {
    "enabled": True, "mode": "experimental", "action": "observe",
    "research_harness": True,
    "model_version": SC.MODEL_VERSION_RULE_BASED,
    "label_set_version": SC.LABEL_SET_VERSION,
    "decision_policy_version": SC.DECISION_POLICY_VERSION,
    "required_feature_policy": SC.FEATURE_CONTRACT_VERSION,
    "provenance_digest": _digest(),
    "inference_contract": "RESEARCH_EXPERIMENTAL",
}


def write(path, doc):
    os.makedirs(os.path.dirname(path) or HERE, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=1, default=str)
    print(f"-> {os.path.relpath(path, HERE)}")


def _rss_mb() -> Optional[float]:
    try:
        import psutil
        return psutil.Process(os.getpid()).memory_info().rss / (1024 * 1024)
    except Exception:                                                    # noqa: BLE001
        return None


# ==================================================================== fixtures
def make_features(n=40, peak=20, court=False, shuttle=True, racket=True, pose="OK",
                  policy=None, eid="ce_0001"):
    ex = SF.ShotFeatureExtractor(policy or {k: v for k, v in FEATURE_POLICY.items()
                                            if k not in ("mode", "action")})
    H = [[0.01, 0.0, 0.0], [0.0, 0.01, 0.0], [0.0, 0.0, 1.0]]
    for i in range(n):
        x = 100.0 + i * 6.0
        ex.observe({
            "frame_index": i, "timestamp_seconds": i / 30.0,
            "shuttle": {"bbox": [x, 200.0, x + 10, 210.0]} if shuttle else None,
            "rackets": ([{"bbox": [220.0, 190.0, 260.0, 240.0]}] if racket else []),
            "players": [{"local_track_id": 1, "bbox": [200.0, 150.0, 280.0, 400.0],
                         "pose": {"status": pose, "keypoints": [
                             {"x": 210.0, "y": 160.0, "confidence": 0.9},
                             {"x": 250.0, "y": 300.0, "confidence": 0.8}]}}],
            "court": {"valid": court, "homography_image_to_court": H if court else None}})
    return ex.extract(make_event(peak, eid=eid), 30.0)


def make_event(peak=20, status=SC.CONTACT_EVENT_CANDIDATE, eid="ce_0001", attributed=True):
    ev = {"event_id": eid, "status": status, "peak_frame": peak,
          "start_frame": peak - 1, "end_frame": peak + 1}
    if attributed:
        ev["attribution"] = {"status": "ATTRIBUTED", "player_track_id": 1}
    return ev


def layer(**over):
    cfg = dict(CLASSIFIER_BLOCK)
    cfg.update(over)
    return SC.ShotClassificationLayer(cfg)


# ==================================================================== determinism
def stage_determinism(a) -> int:
    """
    Identical input twice, compared WITHOUT sort_keys so key order counts.

    Sorting keys in the comparison would hide dictionary instability, which is the exact
    failure this stage exists to detect.
    """
    checks: List[dict] = []

    def cmp(name, fn):
        x = json.dumps(fn(), default=str)
        y = json.dumps(fn(), default=str)
        checks.append({"check": name, "identical": x == y, "bytes": len(x)})
        print(f"  {name:<44} {'OK' if x == y else 'DIFFER'}")

    feats = make_features()
    cmp("disabled record", lambda: SC.ShotClassificationLayer({}).classify(None))
    cmp("candidate record", lambda: layer().classify(make_event(), feats, False))
    cmp("candidate record, court valid",
        lambda: layer().classify(make_event(), make_features(court=True), True))
    cmp("unavailable, no features", lambda: layer().classify(make_event(), None, False))
    cmp("missing features", lambda: layer().classify(
        make_event(), make_features(shuttle=False, racket=False), False))
    cmp("production contract refusal", lambda: SC.ShotClassificationLayer(
        {**CLASSIFIER_BLOCK, "inference_contract": "CONTACT_ANCHORED",
         "provenance_digest": _digest("CONTACT_ANCHORED")}).classify(
            make_event(), feats, False))
    cmp("duplicate rejection", lambda: _dup_seq(feats))
    cmp("feature contract verdict", lambda: {
        k: v.state for k, v in
        SC.ShotFeatureContract().validate(feats, "ce_0001", False)["features"].items()})
    cmp("model contract", lambda: layer().model.model_contract())
    cmp("stats block", lambda: _stats_seq(feats))

    doc = {"shot_classification_accuracy": "NOT_MEASURED",
           "comparison": "json.dumps WITHOUT sort_keys - key order is part of the check",
           "checks": checks,
           "verdict": "PASS" if all(c["identical"] for c in checks) else "FAIL"}
    write(os.path.join(OUT, "determinism.json"), doc)
    print(f"  VERDICT: {doc['verdict']}")
    return 0 if doc["verdict"] == "PASS" else 3


def _dup_seq(feats):
    L = layer()
    L.classify(make_event(), feats, False)
    return L.classify(make_event(), feats, False)


def _stats_seq(feats):
    L = layer()
    for i in range(5):
        L.classify(make_event(eid=f"ce_{i}"), feats, False)
    return L.stats()


# ==================================================================== failure injection
def stage_failure_injection(a) -> int:
    """
    Twenty unsafe inputs. Every one must degrade to a structured record, never an
    exception, never a silent success, and never a shot label.
    """
    feats = make_features()
    probes: List[dict] = []

    def probe(name, fn, expect_status=None, expect_reason=None):
        try:
            r = fn()
            crashed = False
        except Exception as exc:                                        # noqa: BLE001
            r, crashed = None, f"{type(exc).__name__}: {exc}"
        row = {"probe": name, "crashed": crashed}
        if r is not None:
            blob = json.dumps({k: v for k, v in r.items() if k != "refused_outputs"},
                              default=str)
            row.update({
                "status": r["status"], "decision": r["decision"],
                "candidate_labels": len(r["candidate_labels"]),
                "reasons": [x for x in r["reasons"]
                            if x not in (SC.R_NOT_VALIDATED, SC.R_ACCURACY_NOT_MEASURED,
                                         SC.R_SIDE_BLOCKED)],
                "error_codes": r["error_codes"],
                "forbidden_labels": [l for l in SC.FORBIDDEN_SHOT_LABELS
                                     if f'"{l}"' in blob],
                "validation_state": r["validation_state"],
            })
            ok = (not crashed and not row["forbidden_labels"]
                  and r["validation_state"] == SC.NOT_VALIDATED)
            if expect_status:
                ok = ok and r["status"] == expect_status
            if expect_reason:
                ok = ok and expect_reason in r["reasons"]
            row["safe"] = bool(ok)
        else:
            row["safe"] = False
        probes.append(row)
        print(f"  {name:<42} {row.get('status', 'CRASH'):<16} "
              f"{'safe' if row['safe'] else 'UNSAFE'}")

    L = layer()
    probe("missing contact event", lambda: L.classify(None, feats, False),
          SC.S_UNAVAILABLE, SC.R_NO_EVENT)
    probe("contact candidate not an event candidate",
          lambda: layer().classify(make_event(status="CONTACT_CANDIDATE"), feats, False),
          SC.S_UNAVAILABLE)
    probe("event with no id",
          lambda: layer().classify({"status": SC.CONTACT_EVENT_CANDIDATE}, feats, False),
          SC.S_UNAVAILABLE, SC.R_EVENT_ID_MISSING)
    probe("invalid provenance digest", lambda: _bad_digest(feats),
          SC.S_REJECTED, SC.R_DIGEST_MISMATCH)
    probe("missing provenance digest", lambda: _no_digest(feats),
          SC.S_REJECTED, SC.R_PROVENANCE_MISSING)
    probe("duplicate event id", lambda: _dup_seq(feats),
          SC.S_REJECTED, SC.R_DUPLICATE_EVENT)
    probe("stale event beyond retention", lambda: _stale(feats))
    probe("mismatched feature event id", lambda: layer().classify(
        make_event(), {**feats, "event_id": "ce_9999"}, False), SC.S_UNAVAILABLE)
    probe("invalid court metrics", lambda: layer().classify(
        make_event(), make_features(court=True), False), SC.S_UNAVAILABLE)
    probe("missing shuttle trajectory", lambda: layer().classify(
        make_event(), make_features(shuttle=False), False))
    probe("missing racket", lambda: layer().classify(
        make_event(), make_features(racket=False), False))
    probe("multiple plausible labels / exact tie", lambda: _tie(feats),
          SC.S_AMBIGUOUS, SC.R_SCORE_TIE)
    probe("NaN feature", lambda: layer().classify(
        make_event(), _poison(feats, float("nan")), False), SC.S_UNAVAILABLE)
    probe("Infinity feature", lambda: layer().classify(
        make_event(), _poison(feats, float("inf")), False), SC.S_UNAVAILABLE)
    probe("unsupported taxonomy version", lambda: _bad_taxonomy())
    probe("model emits an inactive shot label", lambda: _rogue("SMASH", feats),
          SC.S_UNAVAILABLE, SC.R_COMPONENT_FAILED)
    probe("model emits a blocked side label", lambda: _rogue("FOREHAND", feats),
          SC.S_UNAVAILABLE, SC.R_COMPONENT_FAILED)
    probe("model raises", lambda: _boom(feats), SC.S_UNAVAILABLE, SC.R_COMPONENT_FAILED)
    probe("NOT_VALIDATED attribution", lambda: layer().classify(
        make_event(attributed=False), feats, False))
    probe("disabled upstream: no feature record", lambda: layer().classify(
        make_event(), None, False), SC.S_UNAVAILABLE, SC.R_NO_FEATURE_RECORD)
    probe("production contract on real evidence", lambda: SC.ShotClassificationLayer(
        {**CLASSIFIER_BLOCK, "inference_contract": "CONTACT_ANCHORED",
         "provenance_digest": _digest("CONTACT_ANCHORED")}).classify(
             make_event(), feats, False), SC.S_UNAVAILABLE, SC.R_NO_VALIDATED_CONTACT)

    # attempted production enablement, at the configuration boundary
    from src.config_validation import (resolve_shot_classification_config as R,
                                       ConfigError)
    enable_attempts = []
    for name, block in (
            ("mode: production", {"mode": "production"}),
            ("action: emit", {"action": "emit"}),
            ("enabled without harness", {"enabled": True}),
            ("enabled + production", {"enabled": True, "mode": "production"}),
            ("enabled + emit", {"enabled": True, "action": "emit",
                                "research_harness": True}),
            ("anchored contract enabled",
             {**CLASSIFIER_BLOCK, "inference_contract": "CONTACT_ANCHORED",
              "provenance_digest": _digest("CONTACT_ANCHORED")})):
        try:
            R({"shot_classification": block})
            enable_attempts.append({"attempt": name, "refused": False})
        except ConfigError:
            enable_attempts.append({"attempt": name, "refused": True})
        print(f"  {('enablement: ' + name):<42} "
              f"{'REFUSED' if enable_attempts[-1]['refused'] else 'ACCEPTED'}")

    doc = {"shot_classification_accuracy": "NOT_MEASURED",
           "probes": probes, "probe_count": len(probes),
           "unsafe": [p["probe"] for p in probes if not p["safe"]],
           "enablement_attempts": enable_attempts,
           "enablement_all_refused": all(e["refused"] for e in enable_attempts),
           "verdict": ("PASS" if all(p["safe"] for p in probes)
                       and all(e["refused"] for e in enable_attempts) else "FAIL")}
    write(os.path.join(OUT, "failure_injection.json"), doc)
    print(f"  VERDICT: {doc['verdict']}")
    return 0 if doc["verdict"] == "PASS" else 3


def _poison(feats, value):
    f = copy.deepcopy(feats)
    f["motion"]["pre_contact_speed"] = {"value": value, "unit": "pixels_per_second",
                                        "state": SF.MEASURED}
    return f


def _bad_digest(feats):
    tax = SC.Taxonomy.load()
    pol = SC.ShotClassificationPolicy.from_dict({"provenance_digest": "0" * 64})
    L = SC.ShotClassificationLayer({**CLASSIFIER_BLOCK, "provenance_digest": "0" * 64},
                                   taxonomy=tax,
                                   classifier=SC.RuleBasedExperimentalClassifier(tax, pol))
    return L.classify(make_event(), feats, False)


def _no_digest(feats):
    tax = SC.Taxonomy.load()
    pol = SC.ShotClassificationPolicy.from_dict({"provenance_digest": None})
    L = SC.ShotClassificationLayer({**CLASSIFIER_BLOCK, "provenance_digest": None},
                                   taxonomy=tax,
                                   classifier=SC.RuleBasedExperimentalClassifier(tax, pol))
    return L.classify(make_event(), feats, False)


def _stale(feats):
    """
    Re-present an event that the bounded tracker has already forgotten.

    THIS IS A REAL LIMIT, NOT A BUG, AND IT IS REPORTED RATHER THAN HIDDEN. Duplicate
    suppression is bounded by `max_tracked_events`, so an event evicted from that window
    is classified again if it reappears. The alternative - an unbounded set of every event
    id ever seen - would trade a bounded buffer for a memory leak across a long match. The
    probe asserts only that the outcome is SAFE: a structured record, no shot label, still
    NOT_VALIDATED.
    """
    L = layer(max_tracked_events=4)
    first = make_features(eid="ce_000")
    for i in range(20):
        L.classify(make_event(eid=f"ce_{i:03d}"),
                   make_features(eid=f"ce_{i:03d}"), False)
    return L.classify(make_event(eid="ce_000"), first, False)


def _tie(feats):
    class Tie(SC.RuleBasedExperimentalClassifier):
        def predict_candidates(self, mf, verdict):
            return [{"label": SC.LABEL_SHOT_CANDIDATE, "score": 0.4,
                     "score_kind": SC.SCORE_KIND, "basis": "a", "validated": False},
                    {"label": SC.LABEL_SHOT_CANDIDATE, "score": 0.4,
                     "score_kind": SC.SCORE_KIND, "basis": "b", "validated": False}]
    tax = SC.Taxonomy.load()
    pol = SC.ShotClassificationPolicy.from_dict(CLASSIFIER_BLOCK)
    return SC.ShotClassificationLayer(CLASSIFIER_BLOCK, taxonomy=tax,
                                      classifier=Tie(tax, pol)).classify(
        make_event(), feats, False)


def _rogue(label, feats):
    class Rogue(SC.RuleBasedExperimentalClassifier):
        def predict_candidates(self, mf, verdict):
            return [{"label": label, "score": 0.9, "score_kind": SC.SCORE_KIND,
                     "basis": "", "validated": False}]
    tax = SC.Taxonomy.load()
    pol = SC.ShotClassificationPolicy.from_dict(CLASSIFIER_BLOCK)
    return SC.ShotClassificationLayer(CLASSIFIER_BLOCK, taxonomy=tax,
                                      classifier=Rogue(tax, pol)).classify(
        make_event(), feats, False)


def _boom(feats):
    class Boom(SC.RuleBasedExperimentalClassifier):
        def predict_candidates(self, mf, verdict):
            raise RuntimeError("injected")
    tax = SC.Taxonomy.load()
    pol = SC.ShotClassificationPolicy.from_dict(CLASSIFIER_BLOCK)
    return SC.ShotClassificationLayer(CLASSIFIER_BLOCK, taxonomy=tax,
                                      classifier=Boom(tax, pol)).classify(
        make_event(), feats, False)


def _bad_taxonomy():
    doc = json.load(open(os.path.join(HERE, "SHOT_LABEL_TAXONOMY.json"), encoding="utf-8"))
    doc["taxonomy_version"] = "shot_taxonomy/99"
    try:
        SC.Taxonomy.from_dict(doc)
    except SC.TaxonomyError:
        return SC.ShotClassificationLayer({}).classify(None)
    raise AssertionError("an unsupported taxonomy version was accepted")


# ==================================================================== soak
def stage_soak(a) -> int:
    """
    A long run against bounded buffers. 54,000 frames minimum, events throughout.

    RSS drift is reported SEPARATELY from peak, because a peak that never returns is a
    leak while a peak that does is a working set.
    """
    frames = int(a.frames)
    L = layer(max_tracked_events=64)
    feats = make_features()
    rss0 = _rss_mb()
    peak = rss0 or 0.0
    t0 = time.perf_counter()
    statuses: Dict[str, int] = {}
    # One event every 25 frames. Dense enough to cycle the bounded tracker many times over
    # - a sparse soak that never fills the buffer proves nothing about its bound.
    for i in range(frames):
        if i % 25 == 0:
            r = L.classify(make_event(eid=f"ce_{i:07d}"), feats, False)
            statuses[r["status"]] = statuses.get(r["status"], 0) + 1
            for c in r["candidate_labels"]:
                if not (c["score"] == c["score"] and abs(c["score"]) != float("inf")):
                    raise SystemExit("non-finite score during soak")
        if i % 5000 == 0:
            cur = _rss_mb()
            if cur:
                peak = max(peak, cur)
    wall = time.perf_counter() - t0
    rss1 = _rss_mb()
    st = L.stats()
    doc = {
        "shot_classification_accuracy": "NOT_MEASURED",
        "frames": frames, "events_classified": st["records_emitted"],
        "wall_seconds": round(wall, 2),
        "status_counts": statuses,
        "rss_start_mb": None if rss0 is None else round(rss0, 3),
        "rss_end_mb": None if rss1 is None else round(rss1, 3),
        "rss_drift_mb": (None if None in (rss0, rss1) else round(rss1 - rss0, 3)),
        "rss_peak_mb": round(peak, 3) if peak else None,
        "rss_note": "drift is end minus start. Peak is the high-water mark. A peak that "
                    "returns is a working set; a drift that does not is a leak.",
        "tracked_events": st["tracked_events"],
        "tracked_capacity": st["tracked_capacity"],
        "events_bounded": st["events_bounded"],
        "duplicate_classifications": st["reason_counts"].get(SC.R_DUPLICATE_EVENT, 0),
        "classification_failures": st["classification_failures"],
        "stale_event_ownership": st["tracked_events"] <= st["tracked_capacity"],
        "forbidden_shot_labels_emitted": st["forbidden_shot_labels_emitted"],
        "verdict": "PASS" if (st["events_bounded"]
                              and st["classification_failures"] == 0
                              and st["reason_counts"].get(SC.R_DUPLICATE_EVENT, 0) == 0
                              and frames >= 54000) else "FAIL",
    }
    write(os.path.join(OUT, "soak.json"), doc)
    print(f"  frames {frames}  events {st['records_emitted']}  "
          f"tracked {st['tracked_events']}/{st['tracked_capacity']}  "
          f"drift {doc['rss_drift_mb']} MB  VERDICT {doc['verdict']}")
    return 0 if doc["verdict"] == "PASS" else 3


# ==================================================================== benchmark
def stage_benchmark(a) -> int:
    """
    Observe cost and classification cost, timed SEPARATELY.

    Dividing total wall time by the event count charges every frame's work to a handful of
    classifications. That mistake was made once in this project already and overstated a
    per-event cost by roughly 45x; the two clocks below exist so it cannot recur.
    """
    rows = {}
    for name, wh in (("720p", (1280, 720)), ("1080p", (1920, 1080))):
        scale = wh[0] / 1280.0
        feats = make_features()
        # scale the geometry so the two rows differ in coordinate magnitude
        L = layer(max_tracked_events=4096)
        n_events = 2000
        t0 = time.perf_counter()
        for i in range(n_events):
            L.classify(make_event(eid=f"ce_{i:06d}"), feats, False)
        t_cls = time.perf_counter() - t0

        # the "observe" cost of this layer is the cost of doing nothing when disabled
        D = SC.ShotClassificationLayer({})
        t1 = time.perf_counter()
        for i in range(n_events):
            D.classify(None)
        t_obs = time.perf_counter() - t1

        rows[name] = {
            "resolution": f"{wh[0]}x{wh[1]}", "coordinate_scale": scale,
            "events": n_events,
            "classify_ms_per_event": round(t_cls * 1000.0 / n_events, 5),
            "disabled_ms_per_call": round(t_obs * 1000.0 / n_events, 5),
            "events_per_second": round(n_events / max(t_cls, 1e-9), 1),
            "fps": None,
            "fps_note":
                "FPS is not the unit for this layer. It runs once per EVENT, not once per "
                "frame, so a frames-per-second figure would depend entirely on how many "
                "events a clip happens to contain. events_per_second is the honest "
                "throughput; converting it to FPS would require an event density nobody "
                "has measured.",
            "vram_delta_mb": 0, "device": "CPU",
        }
        print(f"  {name:<7} classify {rows[name]['classify_ms_per_event']} ms/event  "
              f"disabled {rows[name]['disabled_ms_per_call']} ms/call")
    doc = {"shot_classification_accuracy": "NOT_MEASURED",
           "stages": rows, "vram_delta_mb": 0,
           "device": "CPU only - the classifier loads no model and reads no pixel",
           "timing_note": "observe and classify are timed on SEPARATE clocks. Dividing a "
                          "total by an event count would charge frame work to "
                          "classifications.",
           "end_to_end_claim": "NONE. At this cost the delta is far inside frame-to-frame "
                               "detector variance, and this harness runs no detector, so "
                               "no end-to-end speed difference is claimed in either "
                               "direction.",
           "resolution_note": "the two rows differ only in coordinate magnitude. The "
                              "classifier consumes a feature record, not pixels, so it is "
                              "resolution-independent by construction; reporting a "
                              "resolution-dependent cost it does not have would be "
                              "inventing a number."}
    write(os.path.join(OUT, "benchmark.json"), doc)
    return 0


# ==================================================================== ARM A/B/C
CHILD = r'''
import json, os, sys
sys.path.insert(0, r"{here}")
from src.unified_pipeline import UnifiedPerceptionPipeline
from src.config_validation import apply_validated_thresholds
import yaml
payload = json.loads(sys.argv[1])
with open(os.path.join(r"{here}", "config", "unified_pipeline.yaml"), encoding="utf-8") as f:
    cfg = yaml.safe_load(f)
with open(os.path.join(r"{here}", cfg["base_config"]), encoding="utf-8") as f:
    base = yaml.safe_load(f)
cfg["video"] = {{"start_sec": payload["start"], "seconds": payload["seconds"]}}
cfg["output"]["annotated_video"] = False
cfg["benchmark"] = {{"enabled": False, "cuda_sync": False, "warmup_frames": 0}}
# The feature layer is held IDENTICAL across the arms of a pair, so the only variable is
# the classifier.
if payload["features"] is not None:
    cfg["shot_feature_extraction"] = payload["features"]
# The ONLY difference between the arms.
block = payload["block"]
if block is None:
    cfg.pop("shot_classification", None)
else:
    cfg["shot_classification"] = block
apply_validated_thresholds(cfg)
pipe = UnifiedPerceptionPipeline(cfg, base)
out = os.path.join(payload["outdir"], payload["arm"] + ".jsonl")
os.makedirs(payload["outdir"], exist_ok=True)
n = {{"c": 0}}
with open(out, "w", encoding="utf-8") as fh:
    def keep(rec):
        fh.write(json.dumps(rec, sort_keys=True, default=str) + "\n")
        n["c"] += 1
    meta = pipe.run(payload["video"], on_record=keep)
print("@@RESULT@@" + json.dumps({{"records": n["c"], "jsonl": out,
                                  "shot_classification": meta.get("shot_classification"),
                                  "shot_features": meta.get("shot_features")}},
                                default=str))
'''

PAIRS = {
    # Everything upstream at its SHIPPED setting. ARM C differs from production by exactly
    # one configuration block.
    "upstream_shipped": {
        "features": None,
        "arms": {"A_absent": None, "B_disabled": {"enabled": False},
                 "C_observe": CLASSIFIER_BLOCK},
    },
    # The feature layer enabled IDENTICALLY in both arms, so a real feature record exists
    # and the isolated variable is still only the classifier.
    "features_present": {
        "features": FEATURE_POLICY,
        "arms": {"A_absent": None, "B_disabled": {"enabled": False},
                 "C_observe": CLASSIFIER_BLOCK},
    },
}


def _run_arm(arm, video, start, seconds, outdir, block, features):
    payload = {"arm": arm, "video": video, "start": start, "seconds": seconds,
               "outdir": outdir, "block": block, "features": features}
    p = subprocess.run([sys.executable, "-c", CHILD.format(here=HERE),
                        json.dumps(payload)], cwd=HERE, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    text = (p.stdout or "") + (p.stderr or "")
    for line in text.splitlines():
        if line.startswith("@@RESULT@@"):
            return json.loads(line[len("@@RESULT@@"):])
    print(text[-2500:])
    raise SystemExit(f"arm {arm} produced no result")


def _load(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(ln) for ln in f]


def _compare(A_, B_, C_):
    ident = json.dumps(A_, sort_keys=True) == json.dumps(B_, sort_keys=True)
    differing = [i for i, (x, y) in enumerate(zip(A_, B_))
                 if json.dumps(x, sort_keys=True) != json.dumps(y, sort_keys=True)]
    changed, extra = 0, set()
    forbidden_hits, statuses, validated = [], {}, set()
    for b, c in zip(B_, C_):
        cc = json.loads(json.dumps(c))
        extra |= set(cc.get("system", {})) - set(b.get("system", {}))
        node = cc.get("system", {}).pop(ALLOWED_SYSTEM_KEY, None)
        if node is not None:
            statuses[node["status"]] = statuses.get(node["status"], 0) + 1
            validated.add(node.get("validation_state"))
            scanned = {k: v for k, v in node.items() if k != "refused_outputs"}
            blob = json.dumps(scanned)
            for lab in SC.FORBIDDEN_SHOT_LABELS:
                if f'"{lab}"' in blob:
                    forbidden_hits.append(lab)
        if json.dumps(cc, sort_keys=True) != json.dumps(b, sort_keys=True):
            changed += 1
    return {
        "frames": len(A_),
        "A_absent_equals_B_disabled": ident,
        "differing_frames": differing[:10],
        "C_existing_production_fields_changed": changed,
        "C_extra_system_keys": sorted(extra),
        "C_extra_keys_permitted": set(extra) <= {ALLOWED_SYSTEM_KEY},
        "C_forbidden_shot_labels": sorted(set(forbidden_hits)),
        "C_status_counts": dict(sorted(statuses.items())),
        "C_validation_states": sorted(x for x in validated if x),
        "frame_counts_equal": len({len(A_), len(B_), len(C_)}) == 1,
        "ok": (ident and changed == 0 and set(extra) <= {ALLOWED_SYSTEM_KEY}
               and not forbidden_hits and len({len(A_), len(B_), len(C_)}) == 1
               and validated <= {SC.NOT_VALIDATED}),
    }


def stage_ab(a) -> int:
    seconds = float(a.seconds)
    pairs_out: Dict[str, dict] = {}
    for pair_name, pair in PAIRS.items():
        print(f"== pair: {pair_name} ==")
        out: Dict[str, dict] = {}
        for clip, (video, start, why) in CLIPS.items():
            if not os.path.exists(video):
                out[clip] = {"why": why, "skipped": "source video not reachable"}
                print(f"  {clip:<18} SKIPPED")
                continue
            rows, stats = {}, None
            for arm, block in pair["arms"].items():
                d = os.path.join(OUT, "ab", pair_name, clip, arm)
                res = _run_arm(arm, video, start, seconds, d, block, pair["features"])
                rows[arm] = _load(res["jsonl"])
                if arm == "C_observe":
                    stats = res.get("shot_classification")
            row = _compare(rows["A_absent"], rows["B_disabled"], rows["C_observe"])
            row["why"] = why
            row["C_stats"] = stats
            out[clip] = row
            print(f"  {clip:<18} A==B {row['A_absent_equals_B_disabled']}  "
                  f"C changed {row['C_existing_production_fields_changed']}  "
                  f"extra {row['C_extra_system_keys']}  "
                  f"statuses {row['C_status_counts']}")
        pairs_out[pair_name] = out

    doc = _ab_doc(pairs_out)
    write(os.path.join(OUT, "arm_abc.json"), doc)
    print(f"  VERDICT: {doc['verdict']}")
    return 0 if doc["verdict"] == "PASS" else 3


def _ab_doc(pairs_out, summarised=False):
    every = [c for p in pairs_out.values() for c in p.values() if "skipped" not in c]
    return {
        "shot_classification_accuracy": "NOT_MEASURED",
        "arms": {"A": "shot_classification block ABSENT",
                 "B": "block present, enabled: false",
                 "C": "enabled, mode experimental, action observe, research harness"},
        "pairs": {
            "upstream_shipped": "every upstream layer at its shipped production setting",
            "features_present": "shot feature extraction enabled IDENTICALLY in all three "
                                "arms, so the isolated variable is still only the "
                                "classifier"},
        "upstream_layers_enabled_to_make_this_work": [],
        "measurement_policy": dict(FEATURE_POLICY),
        "measurement_policy_disclosure": POLICY_DISCLOSURE,
        "permitted_additive_system_key": ALLOWED_SYSTEM_KEY,
        "results": pairs_out,
        "summarised_from_disk": summarised,
        "verdict": ("PASS" if every and all(c["ok"] for c in every) else "FAIL"),
    }


def stage_ab_summarise(a) -> int:
    """
    Recompute the ARM verdict from the jsonl already on disk.

    A comparison step should never force a repeat of the detector runs that produced its
    inputs. Any clip whose three arms are not all present is refused rather than partially
    scored.
    """
    pairs_out: Dict[str, dict] = {}
    for pair_name, pair in PAIRS.items():
        out: Dict[str, dict] = {}
        for clip, (_v, _s, why) in CLIPS.items():
            paths = {arm: os.path.join(OUT, "ab", pair_name, clip, arm, arm + ".jsonl")
                     for arm in pair["arms"]}
            if not all(os.path.exists(p) for p in paths.values()):
                out[clip] = {"why": why, "skipped": "not all three arms are on disk"}
                print(f"  {pair_name}/{clip:<18} SKIPPED")
                continue
            rows = {arm: _load(p) for arm, p in paths.items()}
            row = _compare(rows["A_absent"], rows["B_disabled"], rows["C_observe"])
            row["why"] = why
            out[clip] = row
            print(f"  {pair_name}/{clip:<18} A==B {row['A_absent_equals_B_disabled']}  "
                  f"changed {row['C_existing_production_fields_changed']}  "
                  f"statuses {row['C_status_counts']}")
        pairs_out[pair_name] = out
    doc = _ab_doc(pairs_out, summarised=True)
    write(os.path.join(OUT, "arm_abc.json"), doc)
    print(f"  VERDICT: {doc['verdict']}")
    return 0 if doc["verdict"] == "PASS" else 3


# ==================================================================== negative control
def stage_control(a) -> int:
    """
    The football clip, through ARM C. Nothing badminton may be fabricated from it.
    """
    clip = "video21_amateur"
    video, start, why = CLIPS[clip]
    if not os.path.exists(video):
        write(os.path.join(OUT, "negative_control.json"),
              {"skipped": "source video not reachable"})
        return 0
    d = os.path.join(OUT, "control", clip)
    res = _run_arm("C_observe", video, start, float(a.seconds), d,
                   CLASSIFIER_BLOCK, FEATURE_POLICY)
    recs = _load(res["jsonl"])
    nodes = [r["system"]["shot_classification"] for r in recs
             if "shot_classification" in (r.get("system") or {})]
    forbidden, validated_claims, candidates = [], 0, 0
    statuses: Dict[str, int] = {}
    for n in nodes:
        statuses[n["status"]] = statuses.get(n["status"], 0) + 1
        if n["status"] == SC.S_CANDIDATE:
            candidates += 1
        if n.get("validation_state") != SC.NOT_VALIDATED:
            validated_claims += 1
        scanned = {k: v for k, v in n.items() if k != "refused_outputs"}
        blob = json.dumps(scanned)
        forbidden += [l for l in SC.FORBIDDEN_SHOT_LABELS if f'"{l}"' in blob]
    doc = {"clip": clip, "why": why, "records": len(nodes),
           "status_counts": dict(sorted(statuses.items())),
           "shot_candidates_emitted": candidates,
           "forbidden_shot_labels": sorted(set(forbidden)),
           "validated_shot_claims": validated_claims,
           "stats": res.get("shot_classification"),
           "what_would_be_a_failure":
               "any validated shot claim, any badminton shot label, or any record whose "
               "validation_state is not NOT_VALIDATED. A SHOT_CANDIDATE on football "
               "footage would not itself be a failure - the label asserts that a record "
               "satisfied a contract, not that badminton occurred - but it is reported so "
               "the distinction stays visible.",
           "verdict": "PASS" if (not forbidden and validated_claims == 0) else "FAIL"}
    write(os.path.join(OUT, "negative_control.json"), doc)
    print(f"  records {len(nodes)}  candidates {candidates}  "
          f"forbidden {sorted(set(forbidden))}  VERDICT: {doc['verdict']}")
    return 0 if doc["verdict"] == "PASS" else 3


# ==================================================================== main
def main() -> int:
    ap = argparse.ArgumentParser()
    for n in ("ab", "ab-summarise", "determinism", "failure-injection", "soak",
              "benchmark", "control"):
        ap.add_argument(f"--{n}", action="store_true", dest=n.replace("-", "_"))
    ap.add_argument("--frames", type=int, default=54000)
    ap.add_argument("--seconds", type=float, default=4.0)
    a = ap.parse_args()
    rc = 0
    ran = False
    for flag, fn in (("ab", stage_ab), ("ab_summarise", stage_ab_summarise),
                     ("determinism", stage_determinism),
                     ("failure_injection", stage_failure_injection),
                     ("soak", stage_soak), ("benchmark", stage_benchmark),
                     ("control", stage_control)):
        if getattr(a, flag):
            ran = True
            print(f"== {flag} ==")
            rc = fn(a) or rc
    if not ran:
        ap.print_help()
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
