"""
MATCH_ANALYTICS measurement harness.

    python scripts/eval_match_analytics.py --ab
    python scripts/eval_match_analytics.py --ab-summarise
    python scripts/eval_match_analytics.py --determinism
    python scripts/eval_match_analytics.py --failure-injection
    python scripts/eval_match_analytics.py --soak
    python scripts/eval_match_analytics.py --benchmark
    python scripts/eval_match_analytics.py --control
    python scripts/eval_match_analytics.py --evidence-complete

WHAT THIS MEASURES, AND WHAT IT CANNOT
    Layer BEHAVIOUR: production safety, determinism, boundedness, cost, and how the layer
    degrades. MATCH_ANALYTICS_ACCURACY is NOT_MEASURED throughout and no stage produces a
    number that could be quoted as one - there is no independently annotated match-level
    ground truth anywhere in this repository.

NO UPSTREAM LAYER IS ENABLED IN THE ARM
    Every arm runs the shipped production configuration for everything except the one block
    under test. Rally segmentation and player performance analytics are DISABLED there, so
    ARM C legitimately produces a record whose rally, movement, contact, attribution and
    shot sections are all UNAVAILABLE. That is the honest state of the pipeline, not a gap
    to be filled by switching something on.

    `--evidence-complete` is a SEPARATE, clearly-labelled diagnostic that enables rally and
    player analytics to exercise the aggregation paths the ARM cannot reach. It changes no
    shipped configuration, and its results are NEVER part of the ARM verdict.
"""
from __future__ import annotations

import argparse
import gc
import json
import os
import subprocess
import sys
import time
from typing import Dict, List, Optional

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

from src.components import match_analytics as MA                         # noqa: E402
from src.components import player_performance as PPA                     # noqa: E402
from src.schemas import perception_schema as S                           # noqa: E402

OUT = os.path.join(HERE, "outputs", "match_analytics")

# DECLARED FOR MEASUREMENT. `enabled` and the two domain keys are the only values that
# differ from the shipped configuration; every structural bound is the shipped one, and
# every NOT_CALIBRATED value stays null exactly as it ships.
MEASUREMENT_POLICY = {
    "enabled": True, "mode": "experimental", "action": "observe",
    "domain_sport": "badminton", "domain_declared": True,
}
POLICY_DISCLOSURE = (
    "minimum_observation_frames, minimum_rally_candidates and stale_track_seconds stay NULL "
    "in every stage below, exactly as they ship. No number in this harness calibrated them, "
    "and supplying one to make a gate fire would be measuring the threshold rather than the "
    "match.")

CLIPS = {
    "video2_edwin": (r"C:\Users\Welcome\Desktop\EDWIN JOY _ KERALA STATE SENIOR RANKING "
                     r"BADMINTON 2026.mp4", 300.0, "720p60 badminton", "badminton"),
    "video1_kff": (r"C:\Users\Welcome\Downloads\KFF Singapore Badminton Open 2026  "
                   r"Rankireddy_Shetty (IND) [4] vs Lee_Yang (TPE)  R16 - BWF TV (1080p, "
                   r"h264) - Trim.mp4", 200.0, "1080p broadcast badminton", "badminton"),
    "video4_allindia": (r"C:\Users\Welcome\Downloads\s Ashith & Amrutha - ALL INDIA SENIOR "
                        r"RANKING TOURNAMENT - Trim.mp4", 40.0,
                        "720p multi-player badminton", "badminton"),
    "video21_amateur": (r"C:\Users\Welcome\Downloads\21_ Video.mp4", 30.0,
                        "NEGATIVE CONTROL - football, not badminton", "football"),
}
ALLOWED_SYSTEM_KEY = "match_analytics"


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
def player(tid=0, i=0, prov="detected", pose=False, scale=1.0, bbox=None):
    p = {"local_track_id": tid,
         "bbox": bbox if bbox is not None else
                 [10.0 * scale + i, 20.0 * scale, 50.0 * scale + i, 120.0 * scale],
         "provenance": prov, "confirmed": True, "is_player": True,
         "foot_image_xy": [(30.0 + i * 2.0) * scale, 120.0 * scale]}
    if pose:
        p["pose"] = {"status": "HIGH",
                     "keypoints": [{"x": 1.0, "y": 2.0, "confidence": 0.9}
                                   for _ in range(17)]}
    return p


def frame(i, court=True, players_=None, rally=None, shuttle=True, ts=None, video="v1",
          n=2, pose=False, scale=1.0):
    ps = players_ if players_ is not None else [
        player(k, i, pose=pose, scale=scale) for k in range(n)]
    rec = {"video_id": video, "frame_index": i,
           "timestamp_seconds": (i / 30.0) if ts is None else ts,
           "court": {"valid": court,
                     "homography_image_to_court":
                         [[1.0, 0, 0], [0, 1.0, 0], [0, 0, 1.0]] if court else None},
           "shot": {"shot_id": 0, "is_boundary": False, "is_dissolve": False},
           "shuttle": {"bbox": [1.0, 2.0, 3.0, 4.0]} if shuttle else None,
           "players": ps, "system": {}}
    if rally is not None:
        rec["system"]["rally"] = rally
    return rec


def rally_node(rid):
    return {"rally_id": rid, "status": "RALLY_CANDIDATE", "lifecycle_state": "RALLY_ACTIVE",
            "validation_status": "NOT_VALIDATED"}


UPSTREAM_OFF = {"rally_segmentation": False, "player_performance_analytics": False}
UPSTREAM_RALLY = {"rally_segmentation": True, "player_performance_analytics": False}


def analytics(**over):
    cfg = {k: v for k, v in MEASUREMENT_POLICY.items() if k not in ("mode", "action")}
    cfg.update(over)
    return MA.MatchAnalytics(cfg, video_id="v1", fps=30.0, resolved_config=cfg)


def _rally_run(n=300, period=100, on=70):
    lay = analytics()
    for i in range(n):
        r = rally_node(f"r{i // period}") if (i % period) < on else None
        lay.observe(frame(i, rally=r), UPSTREAM_RALLY)
    return lay


# ==================================================================== determinism
def stage_determinism(a) -> int:
    """Identical input twice, compared WITHOUT sort_keys so key order counts."""
    checks: List[dict] = []

    def cmp(name, fn):
        x = json.dumps(fn(), default=str)
        y = json.dumps(fn(), default=str)
        checks.append({"check": name, "identical": x == y, "bytes": len(x)})
        print(f"  {name:<46} {'OK' if x == y else 'DIFFER'}")

    cmp("disabled node", lambda: MA.empty_record())
    cmp("frame nodes, 60 frames",
        lambda: [analytics().observe(frame(i), UPSTREAM_OFF) for i in range(60)])
    cmp("match record, no upstream", lambda: _plain().finalize())
    cmp("match record with rally candidates", lambda: _rally_run().finalize())
    cmp("match record with movement",
        lambda: _plain().finalize(_ppa(), {"player_performance_analytics": True}))
    cmp("court-invalid record", lambda: _plain(court=False).finalize())
    cmp("non-badminton declaration",
        lambda: _plain(domain_sport="football").finalize())
    cmp("analysis id over four ranges",
        lambda: [MA.analysis_id_for("v", i, i + 50) for i in range(4)])
    cmp("finalize called twice", lambda: [_rally_run().finalize(),
                                          _rally_run().finalize()])
    cmp("stats block", lambda: _rally_run().stats())
    cmp("rally ordering ties", lambda: _tie_seq())
    cmp("cross-video query", lambda: analytics().compare_across_videos("a:track_1",
                                                                       "b:track_1"))

    doc = {"MATCH_ANALYTICS_ACCURACY": "NOT_MEASURED",
           "comparison": "json.dumps WITHOUT sort_keys - key order is part of the check",
           "checks": checks,
           "verdict": "PASS" if all(c["identical"] for c in checks) else "FAIL"}
    write(os.path.join(OUT, "determinism.json"), doc)
    print(f"  VERDICT: {doc['verdict']}")
    return 0 if doc["verdict"] == "PASS" else 3


def _plain(n=90, **over):
    lay = analytics(**{k: v for k, v in over.items() if k in ("domain_sport",)})
    court = over.get("court", True)
    for i in range(n):
        lay.observe(frame(i, court=court), UPSTREAM_OFF)
    return lay


def _ppa(video="v1"):
    lay = PPA.PlayerPerformanceAnalytics(
        {"enabled": True, "domain_declaration": "BADMINTON"}, video_id=video, fps=30.0)
    for i in range(60):
        lay.observe({
            "video_id": video, "frame_index": i, "timestamp_seconds": i / 30.0,
            "court": {"valid": True},
            "shot": {"shot_id": 0, "is_boundary": False, "is_dissolve": False},
            "players": [{"local_track_id": k, "bbox": [10.0 + i, 20.0, 50.0 + i, 120.0],
                         "provenance": "detected", "confirmed": True, "is_player": True,
                         "foot_image_xy": [30.0 + i * 2.0, 120.0],
                         "court_position": {"x": 1.0 + i * 0.02, "y": 3.0 + i * 0.03}}
                        for k in range(2)]})
    return lay.finalize()


def _tie_seq():
    """Two identical-length candidates in both orders: the summary must not depend on it."""
    out = []
    for order in (["a", "b"], ["b", "a"]):
        lay = analytics()
        f = 0
        for rid in order:
            for _ in range(20):
                lay.observe(frame(f, rally=rally_node(rid)), UPSTREAM_RALLY)
                f += 1
        out.append(lay.finalize()["rally_summary"]["rally_duration_distribution"]["value"])
    return out


# ==================================================================== failure injection
def stage_failure_injection(a) -> int:
    """At least 25 probes. Each must degrade safely or raise ConfigError."""
    probes: List[dict] = []

    def probe(name, fn, expect_reason=None):
        try:
            r = fn()
            crashed = False
        except MA.MatchScopeError as exc:
            # A REFUSAL, not a crash. This is the one input the layer must reject loudly.
            r, crashed = {"refused": type(exc).__name__}, False
        except Exception as exc:                                        # noqa: BLE001
            r, crashed = None, f"{type(exc).__name__}: {exc}"
        row = {"probe": name, "crashed": crashed}
        if r is not None:
            blob = json.dumps(r, default=str)
            hits = [k for k in MA.FORBIDDEN_RECORD_KEYS if f'"{k}"' in blob]
            row["forbidden_keys"] = sorted(set(hits))
            ok = not crashed and not hits
            if isinstance(r, dict) and "reason_codes" in r:
                row["reason_codes"] = [c for c in r["reason_codes"]
                                       if c not in (MA.R_ACCURACY_NOT_MEASURED,
                                                    MA.R_NOT_A_MATCH_FACT)][:4]
                row["status"] = r.get("status")
                ok = ok and r.get("validation_status") == MA.NOT_VALIDATED
                if expect_reason:
                    ok = ok and expect_reason in r["reason_codes"]
            if isinstance(r, dict) and "MATCH_ANALYTICS_ACCURACY" in r:
                try:
                    S.validate_match_analytics_record(r)
                except S.SchemaError as exc:
                    ok = False
                    row["schema_error"] = str(exc)
            if isinstance(r, dict) and "refused" in r:
                row["refused"] = r["refused"]
            row["safe"] = bool(ok)
        else:
            row["safe"] = False
        probes.append(row)
        print(f"  {name:<48} {'safe' if row['safe'] else 'UNSAFE'}"
              f"{'' if not crashed else '  ' + str(crashed)[:50]}")

    probe("missing player tracks", lambda: _final(lambda l: [
        l.observe(frame(i, players_=[]), UPSTREAM_OFF) for i in range(40)]))
    probe("duplicate player IDs in one frame",
          lambda: analytics().observe(frame(0, players_=[player(0, 0), player(0, 0)]),
                                      UPSTREAM_OFF),
          expect_reason=MA.R_DUPLICATE_TRACK)
    probe("foreign video ID", lambda: _foreign_probe())
    probe("cross-video player aggregation attempt", lambda: _cross_ppa_probe())
    probe("invalid FPS", lambda: _fps_probe(float("nan")))
    probe("zero FPS", lambda: _fps_probe(0.0))
    probe("timestamp regression", lambda: _ts_probe(),
          expect_reason=MA.R_TIMESTAMP_REGRESSION)
    probe("frame gaps", lambda: _gap_probe())
    probe("invalid court", lambda: _final(lambda l: [
        l.observe(frame(i, court=False), UPSTREAM_OFF) for i in range(40)]))
    probe("invalid homography with a valid court", lambda: _homography_probe())
    probe("NaN coordinates",
          lambda: analytics().observe(
              frame(0, players_=[player(0, 0, bbox=[float("nan"), 0.0, 9.0, 9.0])]),
              UPSTREAM_OFF), expect_reason=MA.R_DEGENERATE_BOX)
    probe("Infinity timestamp", lambda: analytics().observe(frame(0, ts=float("inf")),
                                                            UPSTREAM_OFF),
          expect_reason=MA.R_NO_TIMESTAMPS)
    probe("NaN timestamp", lambda: analytics().observe(frame(0, ts=float("nan")),
                                                       UPSTREAM_OFF),
          expect_reason=MA.R_NO_TIMESTAMPS)
    probe("missing timestamp", lambda: _nokey_probe("timestamp_seconds"),
          expect_reason=MA.R_NO_TIMESTAMPS)
    probe("missing rally records", lambda: _final(lambda l: [
        l.observe(frame(i), {"rally_segmentation": True}) for i in range(40)]))
    probe("duplicate rally IDs", lambda: _dup_rally_probe(),
          expect_reason=MA.R_DUPLICATE_RALLY)
    probe("overlapping rally candidates", lambda: _overlap_probe())
    probe("disabled upstream layer", lambda: _final(lambda l: [
        l.observe(frame(i), UPSTREAM_OFF) for i in range(30)]))
    probe("malformed upstream status",
          lambda: analytics().observe(frame(0, rally={"rally_id": "r", "status": 17}),
                                      UPSTREAM_RALLY),
          expect_reason=MA.R_MALFORMED_STATUS)
    probe("stale track", lambda: _stale_probe())
    probe("non-badminton declaration",
          lambda: _plain(60, domain_sport="football").finalize())
    probe("undeclared domain", lambda: _undeclared_probe())
    probe("missing provenance inputs", lambda: _noprov_probe())
    probe("duplicate frame index", lambda: _dupframe_probe(),
          expect_reason=MA.R_DUPLICATE_FRAME)
    probe("out-of-order frame", lambda: _ooo_probe(), expect_reason=MA.R_OUT_OF_ORDER)
    probe("empty record", lambda: analytics().observe({}, UPSTREAM_OFF),
          expect_reason=MA.R_NON_FINITE)
    probe("component raises", lambda: _boom_probe(),
          expect_reason=MA.R_COMPONENT_FAILED)
    probe("disabled layer", lambda: MA.empty_record(), expect_reason=MA.R_DISABLED)
    probe("numeric value under UNAVAILABLE", lambda: _forge_probe())
    probe("track map overflow", lambda: _overflow_probe())

    # configuration boundary
    from src.config_validation import (resolve_match_analytics_config as R, ConfigError)
    attempts = []
    blocks = [
        ("mode: production", {"mode": "production"}),
        ("action: emit", {"action": "emit"}),
        ("action: promote", {"action": "promote"}),
        ("action: score_match", {"action": "score_match"}),
        ("action: declare_winner", {"action": "declare_winner"}),
        ("assume_badminton", {"assume_badminton": True}),
        ("infer_domain", {"infer_domain": True}),
        ("override flag", {"override": True}),
        ("cross_video_merge", {"cross_video_merge": True}),
        ("sport without declared", {"enabled": True, "domain_sport": "badminton"}),
        ("declared without sport", {"enabled": True, "domain_declared": True}),
        ("NaN cap", {"max_tracked_players": float("nan")}),
        ("Infinity cap", {"max_tracked_players": float("inf")}),
        ("bool as number", {"max_tracked_players": True}),
        ("negative cap", {"max_tracked_players": -1}),
        ("zero cap", {"enabled": True, "max_tracked_rallies": 0}),
        ("invalid schema version", {"schema_version": "match/9"}),
        ("invalid policy version", {"policy_version": "match_analytics/9"}),
        ("unknown key", {"promote_anyway": True}),
        ("mismatched config digest", {"configuration_digest": "deadbeef"}),
        ("checkpoint mismatch", {"model_digests": {"person": "x"}}),
    ]
    for name, block in blocks:
        try:
            R({"match_analytics": block})
            attempts.append({"attempt": name, "refused": False})
        except ConfigError:
            attempts.append({"attempt": name, "refused": True})
        print(f"  {('config: ' + name):<48} "
              f"{'REFUSED' if attempts[-1]['refused'] else 'ACCEPTED'}")

    doc = {"MATCH_ANALYTICS_ACCURACY": "NOT_MEASURED",
           "probes": probes, "probe_count": len(probes),
           "unsafe": [p["probe"] for p in probes if not p["safe"]],
           "config_attempts": attempts, "config_attempt_count": len(attempts),
           "config_all_refused": all(x["refused"] for x in attempts),
           "verdict": ("PASS" if len(probes) >= 25 and all(p["safe"] for p in probes)
                       and all(x["refused"] for x in attempts) else "FAIL")}
    write(os.path.join(OUT, "failure_injection.json"), doc)
    print(f"  probes {len(probes)}  config attempts {len(attempts)}  "
          f"VERDICT: {doc['verdict']}")
    return 0 if doc["verdict"] == "PASS" else 3


def _final(fn, **over):
    lay = analytics(**over)
    fn(lay)
    return lay.finalize()


def _foreign_probe():
    lay = analytics()
    lay.observe(frame(0), UPSTREAM_OFF)
    return lay.observe(frame(1, video="another_video"), UPSTREAM_OFF)


def _cross_ppa_probe():
    lay = _plain(30)
    return lay.finalize(_ppa(video="v2"), {"player_performance_analytics": True})


def _fps_probe(fps):
    cfg = {k: v for k, v in MEASUREMENT_POLICY.items() if k not in ("mode", "action")}
    lay = MA.MatchAnalytics(cfg, video_id="v1", fps=fps, resolved_config=cfg)
    for i in range(30):
        lay.observe(frame(i), UPSTREAM_OFF)
    return lay.finalize()


def _ts_probe():
    lay = analytics()
    for i in range(20):
        lay.observe(frame(i), UPSTREAM_OFF)
    return lay.observe(frame(20, ts=0.0), UPSTREAM_OFF)


def _gap_probe():
    lay = analytics()
    for i in (0, 1, 2, 40, 41, 200):
        lay.observe(frame(i), UPSTREAM_OFF)
    return lay.finalize()


def _homography_probe():
    lay = analytics()
    for i in range(20):
        f = frame(i, court=True)
        f["court"]["homography_image_to_court"] = None
        lay.observe(f, UPSTREAM_OFF)
    return lay.finalize()


def _nokey_probe(key):
    f = frame(0)
    f.pop(key)
    return analytics().observe(f, UPSTREAM_OFF)


def _dup_rally_probe():
    lay = analytics()
    for i in range(20):
        lay.observe(frame(i, rally=rally_node("r1")), UPSTREAM_RALLY)
    for i in range(20, 30):
        lay.observe(frame(i, rally=rally_node("r2")), UPSTREAM_RALLY)
    return lay.observe(frame(30, rally=rally_node("r1")), UPSTREAM_RALLY)


def _overlap_probe():
    lay = analytics()
    for i in range(20):
        lay.observe(frame(i, rally=rally_node("r1")), UPSTREAM_RALLY)
    for i in range(20, 30):
        lay.observe(frame(i, rally=rally_node("r2"), ts=(i - 19) / 30.0), UPSTREAM_RALLY)
    return lay.finalize()


def _stale_probe():
    lay = analytics()
    for i in range(10):
        lay.observe(frame(i, players_=[player(0, i)]), UPSTREAM_OFF)
    for i in range(10, 600):
        lay.observe(frame(i, players_=[player(1, i)]), UPSTREAM_OFF)
    return lay.finalize()


def _undeclared_probe():
    cfg = {"enabled": True}
    lay = MA.MatchAnalytics(cfg, video_id="v1", fps=30.0, resolved_config=cfg)
    for i in range(30):
        lay.observe(frame(i), UPSTREAM_OFF)
    return lay.finalize()


def _noprov_probe():
    cfg = {k: v for k, v in MEASUREMENT_POLICY.items() if k not in ("mode", "action")}
    lay = MA.MatchAnalytics(cfg, video_id="v1", fps=30.0)   # no config/model/video given
    for i in range(20):
        lay.observe(frame(i), UPSTREAM_OFF)
    return lay.finalize()


def _dupframe_probe():
    lay = analytics()
    for i in range(20):
        lay.observe(frame(i), UPSTREAM_OFF)
    return lay.observe(frame(19), UPSTREAM_OFF)


def _ooo_probe():
    lay = analytics()
    for i in range(20):
        lay.observe(frame(i), UPSTREAM_OFF)
    return lay.observe(frame(5), UPSTREAM_OFF)


def _boom_probe():
    class Boom(dict):
        def get(self, *a, **k):
            raise RuntimeError("injected")
    return analytics().observe(Boom(), UPSTREAM_OFF)


def _forge_probe():
    """A record forged to carry a number under UNAVAILABLE must be refused by the schema."""
    rec = _plain(30).finalize()
    rec["contact_summary"]["validated_contact_count"]["value"] = 0
    try:
        S.validate_match_analytics_record(rec)
    except S.SchemaError as exc:
        return {"refused": "SchemaError", "detail": str(exc)[:120]}
    raise AssertionError("a forged numeric value under UNAVAILABLE was accepted")


def _overflow_probe():
    lay = analytics(max_tracked_players=8)
    for i in range(300):
        lay.observe(frame(i, players_=[player(i, i)]), UPSTREAM_OFF)
    return lay.finalize()


# ==================================================================== soak
def stage_soak(a) -> int:
    """
    A long run with a long-lived track, rapid churn, empty frames, rally candidates opening
    and closing, and predicted-only intervals.
    """
    frames = int(a.frames)
    lay = analytics(max_tracked_players=64, max_tracked_rallies=128,
                    max_retained_rally_durations=256)
    rss0 = _rss_mb()
    peak = rss0 or 0.0
    t0 = time.perf_counter()
    for i in range(frames):
        lay.observe(*_soak_frame(i))
        if i % 5000 == 0:
            cur = _rss_mb()
            if cur:
                peak = max(peak, cur)
    wall = time.perf_counter() - t0
    t1 = time.perf_counter()
    rec = lay.finalize(None, UPSTREAM_RALLY)
    finalize_wall = time.perf_counter() - t1
    rss1 = _rss_mb()
    st = lay.stats()
    S.validate_match_analytics_record(rec)
    S.assert_no_nan(rec)

    scaling: List[dict] = []
    for mult in (1, 2, 4):
        n = frames * mult
        gc.collect()
        s2 = analytics(max_tracked_players=64, max_tracked_rallies=128,
                       max_retained_rally_durations=256)
        a0 = _rss_mb()
        for i in range(n):
            s2.observe(*_soak_frame(i))
        a1 = _rss_mb()
        s2st = s2.stats()
        scaling.append({"frames": n,
                        "drift_mb": (None if None in (a0, a1) else round(a1 - a0, 3)),
                        "tracked_players": s2st["tracked_players"],
                        "tracked_rally_candidates": s2st["tracked_rally_candidates"],
                        "evicted_tracks": s2st["evicted_tracks"],
                        "evicted_rallies": s2st["evicted_rallies"]})
        del s2
    drifts = [r["drift_mb"] for r in scaling if r["drift_mb"] is not None]
    bounded = (len(drifts) < 2) or (max(drifts) <= max(drifts[0], 1.0) * 1.5)

    doc = {
        "MATCH_ANALYTICS_ACCURACY": "NOT_MEASURED",
        "frames": frames, "wall_seconds": round(wall, 2),
        "finalize_seconds": round(finalize_wall, 5),
        "retained_rally_references": st["tracked_rally_candidates"],
        "retained_rally_capacity": st["tracked_rally_capacity"],
        "retained_rally_durations": st["retained_rally_durations"],
        "rally_durations_dropped": st["rally_durations_dropped"],
        "retained_player_records": st["tracked_players"],
        "retained_player_capacity": st["tracked_player_capacity"],
        "players_bounded": st["players_bounded"],
        "rallies_bounded": st["rallies_bounded"],
        "evicted_tracks": st["evicted_tracks"],
        "evicted_rallies": st["evicted_rallies"],
        "closed_rally_candidates": st["closed_rally_candidates"],
        "duplicate_rally_ids": st["duplicate_rally_ids"],
        "active_aggregation_state": {
            "per_track_slots": len(MA._TrackState.__slots__),
            "per_rally_slots": len(MA._RallyState.__slots__),
            "per_frame_history_retained": 0,
            "note": "per-track and per-rally state is fixed-width; there is no sample list "
                    "to grow. The only bounded collections are the two maps and the two "
                    "duration deques, and every eviction is counted.",
        },
        "finalized_match_state": {
            "sections": len(MA.SECTIONS),
            "metrics": rec["measurement_status_summary"]["total_metrics"],
            "analysis_id": rec["analysis_id"],
        },
        "no_nan_or_infinity": True,
        "analytics_failures": st["analytics_failures"],
        "scope_violations": st["scope_violations"],
        "rss_start_mb": None if rss0 is None else round(rss0, 3),
        "rss_end_mb": None if rss1 is None else round(rss1, 3),
        "rss_drift_mb": (None if None in (rss0, rss1) else round(rss1 - rss0, 3)),
        "rss_peak_mb": round(peak, 3) if peak else None,
        "rss_note": "drift is end minus start. Peak is the high-water mark. A peak that "
                    "returns is a working set; a drift that does not is a leak.",
        "memory_scaling": scaling,
        "memory_scaling_bounded": bounded,
        "memory_scaling_note":
            "the same workload at 1x, 2x and 4x the frame count. A bounded working set "
            "reaches its caps and stays there, so drift must NOT scale with run length.",
        "workload":
            "one long-lived track for the whole run, a fresh short-lived track every 7 "
            "frames, empty frames every 300, predicted-only intervals, and a rally "
            "candidate open for 250 of every 400 frames.",
        "verdict": "PASS" if (st["players_bounded"] and st["rallies_bounded"]
                              and st["analytics_failures"] == 0
                              and st["scope_violations"] == 0 and bounded
                              and frames >= 54000) else "FAIL",
    }
    write(os.path.join(OUT, "soak.json"), doc)
    print(f"  frames {frames}  tracks {st['tracked_players']}/"
          f"{st['tracked_player_capacity']}  rallies "
          f"{st['tracked_rally_candidates']}/{st['tracked_rally_capacity']}  "
          f"evicted {st['evicted_tracks']}/{st['evicted_rallies']}  "
          f"drift {doc['rss_drift_mb']} MB")
    for r in scaling:
        print(f"    scaling {r['frames']:>7} frames -> drift {r['drift_mb']} MB, "
              f"{r['tracked_players']} tracks, {r['tracked_rally_candidates']} rallies")
    print(f"  memory bounded: {bounded}   VERDICT {doc['verdict']}")
    return 0 if doc["verdict"] == "PASS" else 3


def _soak_frame(i: int):
    if i % 300 == 0:
        ps = []
    else:
        prov = "predicted" if 100 <= (i % 500) < 130 else "detected"
        ps = [player(0, i, prov=prov)]
        if i % 7 == 0:
            ps.append(player(1000 + i // 7, i))
    r = rally_node(f"r{i // 400}") if (i % 400) < 250 else None
    return frame(i, players_=ps, rally=r), UPSTREAM_RALLY


# ==================================================================== benchmark
def stage_benchmark(a) -> int:
    """
    Observe cost per frame and finalization cost per MATCH, on SEPARATE clocks.

    The brief's warning is explicit and this project has made the mistake before: dividing
    total wall time by the number of matches would charge a whole video's per-frame work to
    a single finalization.
    """
    rows = {}
    for name, wh in (("720p", (1280, 720)), ("1080p", (1920, 1080))):
        scale = wh[0] / 1280.0
        n = 20000
        frames = [_bench_frame(i, scale) for i in range(n)]

        lay = analytics()
        t0 = time.perf_counter()
        for f, up in frames:
            lay.observe(f, up)
        t_obs = time.perf_counter() - t0

        reps = 200
        t1 = time.perf_counter()
        for _ in range(reps):
            rec = lay.finalize(None, UPSTREAM_RALLY)
        t_fin = (time.perf_counter() - t1) / reps

        disabled = MA.MatchAnalytics({}, video_id="v1", fps=30.0)
        t2 = time.perf_counter()
        for f, up in frames:
            disabled.observe(f, up)
        t_dis = time.perf_counter() - t2

        rows[name] = {
            "resolution": f"{wh[0]}x{wh[1]}", "coordinate_scale": scale, "frames": n,
            "observe_ms_per_frame": round(t_obs * 1000.0 / n, 5),
            "disabled_ms_per_frame": round(t_dis * 1000.0 / n, 5),
            "overhead_ms_per_frame": round((t_obs - t_dis) * 1000.0 / n, 5),
            "finalize_ms_per_match": round(t_fin * 1000.0, 5),
            "finalize_repetitions": reps,
            "observe_throughput_fps": round(n / max(t_obs, 1e-9), 1),
            "metrics_in_record": rec["measurement_status_summary"]["total_metrics"],
            "vram_delta_mb": 0,
            "device": "CPU",
        }
        print(f"  {name:<7} observe {rows[name]['observe_ms_per_frame']} ms/frame  "
              f"disabled {rows[name]['disabled_ms_per_frame']} ms/frame  "
              f"finalize {rows[name]['finalize_ms_per_match']} ms/match")
    doc = {"MATCH_ANALYTICS_ACCURACY": "NOT_MEASURED",
           "measurement_policy": dict(MEASUREMENT_POLICY),
           "measurement_policy_disclosure": POLICY_DISCLOSURE,
           "stages": rows, "vram_delta_mb": 0,
           "device": "CPU only - the layer loads no model and reads no pixel",
           "timing_note": "observe, finalize and the disabled path are timed on THREE "
                          "separate clocks over the same frames. finalize is repeated 200 "
                          "times because one call is too short to time reliably, and it is "
                          "NEVER derived by dividing total wall time by a match count.",
           "end_to_end_claim": "NONE. The overhead is far inside frame-to-frame detector "
                               "variance and this harness runs no detector, so no "
                               "end-to-end speed difference is claimed in either "
                               "direction.",
           "resolution_note": "the two rows differ only in coordinate magnitude. The layer "
                              "consumes counts and statuses, not pixels, so it is "
                              "resolution-independent by construction; reporting a "
                              "resolution-dependent cost it does not have would be "
                              "inventing a number."}
    write(os.path.join(OUT, "benchmark.json"), doc)
    return 0


def _bench_frame(i, scale):
    r = rally_node(f"r{i // 400}") if (i % 400) < 250 else None
    return frame(i, scale=scale, court=(i % 10 != 0), rally=r), UPSTREAM_RALLY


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
# The ONLY difference between the arms. Everything upstream stays shipped.
block = payload["block"]
if block is None:
    cfg.pop("match_analytics", None)
else:
    cfg["match_analytics"] = block
for extra, val in (payload.get("extra_blocks") or {{}}).items():
    cfg[extra] = val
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
res = {{"records": n["c"], "jsonl": out,
        "match_analytics": meta.get("match_analytics"),
        "upstream_enabled": {{
            "rally_segmentation": bool(cfg.get("rally_segmentation", {{}}).get("enabled")),
            "player_performance_analytics": bool(
                cfg.get("player_performance_analytics", {{}}).get("enabled")),
            "contact_event_segmentation": bool(
                cfg.get("contact_event_segmentation", {{}}).get("enabled")),
            "shot_classification": bool(cfg.get("shot_classification", {{}}).get("enabled")),
        }}}}
print("@@RESULT@@" + json.dumps(res, default=str))
'''

ARMS = {"A_absent": None, "B_disabled": {"enabled": False}, "C_observe": MEASUREMENT_POLICY}


def _arm_env() -> dict:
    """
    Run the detectors from the LOCAL model cache.

    Each arm is a fresh subprocess re-resolving pose weights against the HuggingFace hub;
    a dozen unauthenticated launches in a row have failed mid-experiment before, which is a
    measurement hazard rather than an inconvenience - an experiment that dies after arm four
    leaves a partial result that looks like a finding.
    """
    env = dict(os.environ)
    env["HF_HUB_OFFLINE"] = "1"
    env["TRANSFORMERS_OFFLINE"] = "1"
    return env


def _run_arm(arm, video, start, seconds, outdir, sport="badminton", extra=None):
    block = ARMS[arm]
    if block is not None and arm == "C_observe":
        block = dict(block)
        block["domain_sport"] = sport
        block["domain_declared"] = True
    payload = {"arm": arm, "video": video, "start": start, "seconds": seconds,
               "outdir": outdir, "block": block, "extra_blocks": extra or {}}
    p = subprocess.run([sys.executable, "-c", CHILD.format(here=HERE),
                        json.dumps(payload)], cwd=HERE, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", env=_arm_env())
    text = (p.stdout or "") + (p.stderr or "")
    for line in text.splitlines():
        if line.startswith("@@RESULT@@"):
            return json.loads(line[len("@@RESULT@@"):])
    tail = text.strip().splitlines()[-6:]
    print(f"    ARM {arm} FAILED: {tail[-1][:120] if tail else 'no output'}")
    return {"failed": True, "arm": arm, "stderr_tail": tail}


def _load(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(ln) for ln in f]


def _compare(A_, B_, C_):
    ident = json.dumps(A_, sort_keys=True) == json.dumps(B_, sort_keys=True)
    differing = [i for i, (x, y) in enumerate(zip(A_, B_))
                 if json.dumps(x, sort_keys=True) != json.dumps(y, sort_keys=True)]
    changed, extra = 0, set()
    forbidden, statuses, validated, domains = [], {}, set(), set()
    ids_changed = 0
    detector_changed = 0
    for b, c in zip(B_, C_):
        cc = json.loads(json.dumps(c))
        extra |= set(cc.get("system", {})) - set(b.get("system", {}))
        node = cc.get("system", {}).pop(ALLOWED_SYSTEM_KEY, None)
        if node is not None:
            statuses[node["status"]] = statuses.get(node["status"], 0) + 1
            validated.add(node.get("validation_status"))
            domains.add(node.get("domain_status"))
            forbidden += [k for k in MA.FORBIDDEN_RECORD_KEYS
                          if f'"{k}"' in json.dumps(node)]
        if json.dumps(cc, sort_keys=True) != json.dumps(b, sort_keys=True):
            changed += 1
        # PLAYER AND TRACKING IDS, compared explicitly rather than trusted to the byte diff
        if [p["local_track_id"] for p in (b.get("players") or [])] != \
                [p["local_track_id"] for p in (c.get("players") or [])]:
            ids_changed += 1
        # DETECTOR OUTPUTS: shuttle, rackets and court, compared field for field
        if json.dumps([b.get("shuttle"), b.get("rackets"), b.get("court")],
                      sort_keys=True) != \
                json.dumps([c.get("shuttle"), c.get("rackets"), c.get("court")],
                           sort_keys=True):
            detector_changed += 1
    return {
        "frames": len(A_),
        "A_absent_equals_B_disabled": ident,
        "differing_frames": differing[:10],
        "C_existing_production_fields_changed": changed,
        "C_player_id_sequences_changed": ids_changed,
        "C_detector_outputs_changed": detector_changed,
        "C_extra_system_keys": sorted(extra),
        "C_extra_keys_permitted": set(extra) <= {ALLOWED_SYSTEM_KEY},
        "C_forbidden_keys": sorted(set(forbidden)),
        "C_frame_node_statuses": dict(sorted(statuses.items())),
        "C_domain_statuses": sorted(x for x in domains if x),
        "C_validation_statuses": sorted(x for x in validated if x),
        "frame_counts_equal": len({len(A_), len(B_), len(C_)}) == 1,
        "ok": (ident and changed == 0 and ids_changed == 0 and detector_changed == 0
               and set(extra) <= {ALLOWED_SYSTEM_KEY} and not forbidden
               and len({len(A_), len(B_), len(C_)}) == 1
               and validated <= {MA.NOT_VALIDATED}),
    }


def _doc(out, summarised=False):
    every = [c for c in out.values() if "skipped" not in c]
    failed = [k for k, c in out.items() if c.get("failed")]
    return {
        "failed_clips": failed,
        "MATCH_ANALYTICS_ACCURACY": "NOT_MEASURED",
        "arms": {"A": "match_analytics block ABSENT",
                 "B": "block present, enabled: false",
                 "C": "enabled, mode experimental, action observe"},
        "upstream_layers_enabled_to_make_this_work": [],
        "measurement_policy": dict(MEASUREMENT_POLICY),
        "measurement_policy_disclosure": POLICY_DISCLOSURE,
        "permitted_additive_system_key": ALLOWED_SYSTEM_KEY,
        "clips": out,
        "summarised_from_disk": summarised,
        "verdict": ("PASS" if every and not failed and all(c["ok"] for c in every)
                    else "FAIL"),
    }


def stage_ab(a) -> int:
    seconds = float(a.seconds)
    out: Dict[str, dict] = {}
    for clip, (video, start, why, sport) in CLIPS.items():
        if not os.path.exists(video):
            out[clip] = {"why": why, "skipped": "source video not reachable"}
            print(f"  {clip:<18} SKIPPED")
            continue
        rows, stats, upstream, failures = {}, None, None, []
        for arm in ARMS:
            d = os.path.join(OUT, "ab", clip, arm)
            res = _run_arm(arm, video, start, seconds, d, sport)
            if res.get("failed"):
                failures.append(res)
                continue
            rows[arm] = _load(res["jsonl"])
            if arm == "C_observe":
                stats = res.get("match_analytics")
                upstream = res.get("upstream_enabled")
        if failures:
            out[clip] = {"why": why, "failed": True, "ok": False,
                         "failed_arms": [f["arm"] for f in failures],
                         "stderr_tail": failures[0]["stderr_tail"]}
            print(f"  {clip:<18} FAILED on {[f['arm'] for f in failures]}")
            continue
        row = _compare(rows["A_absent"], rows["B_disabled"], rows["C_observe"])
        row["why"] = why
        row["domain_declared"] = sport
        row["upstream_enabled_in_arm_c"] = upstream
        row["C_stats"] = stats
        out[clip] = row
        print(f"  {clip:<18} A==B {row['A_absent_equals_B_disabled']}  "
              f"changed {row['C_existing_production_fields_changed']}  "
              f"ids {row['C_player_id_sequences_changed']}  "
              f"detectors {row['C_detector_outputs_changed']}  "
              f"extra {row['C_extra_system_keys']}")
    doc = _doc(out)
    write(os.path.join(OUT, "arm_abc.json"), doc)
    print(f"  VERDICT: {doc['verdict']}")
    return 0 if doc["verdict"] == "PASS" else 3


def stage_ab_summarise(a) -> int:
    out: Dict[str, dict] = {}
    for clip, (_v, _s, why, sport) in CLIPS.items():
        paths = {arm: os.path.join(OUT, "ab", clip, arm, arm + ".jsonl") for arm in ARMS}
        if not all(os.path.exists(p) for p in paths.values()):
            out[clip] = {"why": why, "skipped": "not all three arms are on disk"}
            print(f"  {clip:<18} SKIPPED")
            continue
        rows = {arm: _load(p) for arm, p in paths.items()}
        row = _compare(rows["A_absent"], rows["B_disabled"], rows["C_observe"])
        row["why"] = why
        row["domain_declared"] = sport
        out[clip] = row
        print(f"  {clip:<18} A==B {row['A_absent_equals_B_disabled']}  "
              f"changed {row['C_existing_production_fields_changed']}")
    doc = _doc(out, summarised=True)
    write(os.path.join(OUT, "arm_abc.json"), doc)
    print(f"  VERDICT: {doc['verdict']}")
    return 0 if doc["verdict"] == "PASS" else 3


# ==================================================================== negative control
def stage_control(a) -> int:
    """The football clip, ARM C, declared football. Zero badminton-specific metrics."""
    clip = "video21_amateur"
    video, start, why, sport = CLIPS[clip]
    if not os.path.exists(video):
        write(os.path.join(OUT, "negative_control.json"),
              {"skipped": "source video not reachable"})
        return 0
    d = os.path.join(OUT, "control", clip)
    res = _run_arm("C_observe", video, start, float(a.seconds), d, sport)
    if res.get("failed"):
        write(os.path.join(OUT, "negative_control.json"),
              {"failed": True, "verdict": "FAIL", "stderr_tail": res["stderr_tail"]})
        return 3
    recs = _load(res["jsonl"])
    nodes = [r["system"][ALLOWED_SYSTEM_KEY] for r in recs
             if ALLOWED_SYSTEM_KEY in (r.get("system") or {})]
    stats = res.get("match_analytics") or {}
    record = stats.get("record") or {}

    badminton_valued, forbidden = [], []
    if isinstance(record, dict) and "player_movement_summary" in record:
        for sec, name in MA.MA_COURT_CHECK if hasattr(MA, "MA_COURT_CHECK") else (
                ("player_movement_summary", "court_distance_summary"),
                ("player_movement_summary", "court_speed_summary")):
            cell = (record.get(sec) or {}).get(name) or {}
            if cell.get("value") is not None:
                badminton_valued.append(f"{sec}.{name}")
        for sec in MA.SECTIONS:
            for name, cell in (record.get(sec) or {}).items():
                if cell.get("unit") in ("meters", "meters_per_second") \
                        and cell.get("value") is not None:
                    badminton_valued.append(f"{sec}.{name}")
        forbidden = [k for k in MA.FORBIDDEN_RECORD_KEYS
                     if f'"{k}"' in json.dumps(record, default=str)]
        interp = record.get("match_interpretation") or {}
        validated_claims = sum(
            1 for k in ("score_status", "winner_status", "tactical_status")
            if (interp.get(k) or {}).get("value") is not None)
    else:
        validated_claims = 0

    doc = {"clip": clip, "why": why, "domain_declared": sport,
           "frame_nodes": len(nodes),
           "domain_statuses": sorted({n.get("domain_status") for n in nodes if n}),
           "badminton_metrics_carrying_a_value": sorted(set(badminton_valued)),
           "forbidden_keys": sorted(set(forbidden)),
           "validated_match_claims": validated_claims,
           "observation_frames": (record.get("observation_summary", {})
                                  .get("frames_observed", {}).get("value")),
           "court_valid_fraction": (record.get("court_observation_summary", {})
                                    .get("valid_court_frame_fraction", {}).get("value")),
           "shuttle_detection_fraction": (record.get("match_observability", {})
                                          .get("shuttle_detection_fraction", {})
                                          .get("value")),
           "player_visibility_fraction": (record.get("match_observability", {})
                                          .get("player_visibility_fraction", {})
                                          .get("value")),
           "measurement_status_summary": record.get("measurement_status_summary"),
           "stats": {k: v for k, v in stats.items() if k != "record"},
           "what_would_be_a_failure":
               "any badminton court distance or speed carrying a value; any score, winner "
               "or tactical claim; any forbidden match-fact key. Generic observation "
               "statistics - frame counts, track counts, visibility - are PERMITTED on "
               "non-badminton input and are reported above.",
           "the_perception_stack_still_fires":
               "the shuttle, racket and court detectors produce false positives on this "
               "clip. The layer stays safe not by disbelieving them but by never turning "
               "any detection into a match fact in the first place.",
           "verdict": "PASS" if (not forbidden and validated_claims == 0
                                 and not badminton_valued) else "FAIL"}
    write(os.path.join(OUT, "negative_control.json"), doc)
    print(f"  frame nodes {len(nodes)}  domains {doc['domain_statuses']}  "
          f"badminton-valued {doc['badminton_metrics_carrying_a_value']}  "
          f"court {doc['court_valid_fraction']}  shuttle "
          f"{doc['shuttle_detection_fraction']}  VERDICT: {doc['verdict']}")
    return 0 if doc["verdict"] == "PASS" else 3


# ==================================================================== evidence complete
def stage_evidence_complete(a) -> int:
    """
    A SEPARATE DIAGNOSTIC, NOT PART OF THE ARM VERDICT.

    The ARM runs the shipped configuration, where rally segmentation and player performance
    analytics are DISABLED - so ARM C legitimately produces a record whose rally and movement
    sections are UNAVAILABLE, and the aggregation paths for those sections are never
    exercised on real footage.

    This stage enables both, on one clip, purely to demonstrate that those paths work and to
    show what the layer WOULD report. It changes no shipped configuration file, its result is
    excluded from every verdict, and nothing it produces may be quoted as a property of the
    shipped pipeline.
    """
    clip = "video2_edwin"
    video, start, why, sport = CLIPS[clip]
    if not os.path.exists(video):
        write(os.path.join(OUT, "evidence_complete.json"),
              {"skipped": "source video not reachable"})
        return 0
    extra = {
        "rally_segmentation": {
            "enabled": True, "mode": "experimental", "action": "observe",
            "evidence_mode": "OBSERVATIONAL", "start_threshold": 0.6,
            "end_gap_seconds": 1.0, "minimum_duration_seconds": 0.5,
            "minimum_evidence_frames": 8, "ambiguity_margin": 0.0},
        "player_performance_analytics": {
            "enabled": True, "mode": "experimental", "action": "observe",
            "domain_declaration": "BADMINTON"},
    }
    d = os.path.join(OUT, "evidence_complete", clip)
    res = _run_arm("C_observe", video, start, float(a.seconds), d, sport, extra)
    if res.get("failed"):
        write(os.path.join(OUT, "evidence_complete.json"),
              {"failed": True, "stderr_tail": res["stderr_tail"]})
        return 3
    record = (res.get("match_analytics") or {}).get("record") or {}
    doc = {
        "THIS_IS_NOT_THE_SHIPPED_CONFIGURATION": True,
        "excluded_from_every_verdict": True,
        "why": "the ARM runs the shipped configuration, where rally segmentation and player "
               "performance analytics are disabled. This stage enables both on ONE clip so "
               "the aggregation paths for the rally and movement sections are exercised on "
               "real footage. Nothing here describes the shipped pipeline.",
        "clip": clip, "content": why,
        "upstream_enabled": res.get("upstream_enabled"),
        "MATCH_ANALYTICS_ACCURACY": "NOT_MEASURED",
        "rally_summary": record.get("rally_summary"),
        "player_movement_summary": record.get("player_movement_summary"),
        "player_track_summary": record.get("player_track_summary"),
        "match_observability": record.get("match_observability"),
        "match_interpretation": record.get("match_interpretation"),
        "upstream_status_propagation": record.get("upstream_status_propagation"),
        "measurement_status_summary": record.get("measurement_status_summary"),
    }
    write(os.path.join(OUT, "evidence_complete.json"), doc)
    rs = record.get("rally_summary", {}).get("rally_candidate_count", {})
    ms = record.get("player_movement_summary", {}).get("measured_player_count", {})
    print(f"  rally candidates: {rs.get('value')} ({rs.get('measurement_status')})  "
          f"players with movement: {ms.get('value')} ({ms.get('measurement_status')})")
    print("  NOTE: diagnostic only - not the shipped configuration, excluded from verdicts")
    return 0


# ==================================================================== main
def main() -> int:
    ap = argparse.ArgumentParser()
    for n in ("ab", "ab-summarise", "determinism", "failure-injection", "soak",
              "benchmark", "control", "evidence-complete"):
        ap.add_argument(f"--{n}", action="store_true", dest=n.replace("-", "_"))
    ap.add_argument("--frames", type=int, default=54000)
    ap.add_argument("--seconds", type=float, default=8.0)
    a = ap.parse_args()
    rc, ran = 0, False
    for flag, fn in (("ab", stage_ab), ("ab_summarise", stage_ab_summarise),
                     ("determinism", stage_determinism),
                     ("failure_injection", stage_failure_injection),
                     ("soak", stage_soak), ("benchmark", stage_benchmark),
                     ("control", stage_control),
                     ("evidence_complete", stage_evidence_complete)):
        if getattr(a, flag):
            ran = True
            print(f"== {flag} ==")
            rc = fn(a) or rc
    if not ran:
        ap.print_help()
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
