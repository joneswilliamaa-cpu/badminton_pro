"""
PLAYER_PERFORMANCE_ANALYTICS measurement harness.

    python scripts/eval_player_performance.py --ab
    python scripts/eval_player_performance.py --ab-summarise
    python scripts/eval_player_performance.py --determinism
    python scripts/eval_player_performance.py --failure-injection
    python scripts/eval_player_performance.py --soak
    python scripts/eval_player_performance.py --benchmark
    python scripts/eval_player_performance.py --control

WHAT THIS MEASURES, AND WHAT IT CANNOT
    Layer BEHAVIOUR: production safety, determinism, boundedness, cost, and how the layer
    degrades. It does NOT measure whether a single distance, speed or court position is
    CORRECT, and no stage produces a number that could be quoted as one. There is no
    annotated distance, no annotated speed and no annotated court position anywhere in this
    repository, so METRIC_CORRECTNESS is NOT_MEASURED throughout.

    That distinction is easy to lose here, because unlike the shot layers this one emits
    real numbers on real footage. A cumulative distance of 412.7 px is a true statement
    about what the tracker's boxes did and says nothing about how far the player ran.

NO UPSTREAM LAYER IS ENABLED
    Every arm runs the shipped production configuration for everything except the one block
    under test. The experimental evidence cells are therefore UNAVAILABLE throughout, which
    is the honest state, not a gap to be filled by switching something on.

THE DOMAIN IS DECLARED PER CLIP, AND THE NEGATIVE CONTROL IS DECLARED NON_BADMINTON
    Not because the layer detected football - it cannot - but because a human knows which
    file is which. The control stage exists to prove that the declaration is load-bearing:
    with NON_BADMINTON declared, every court metric must be UNAVAILABLE while person
    movement stays MEASURED.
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

from src.components import player_performance as PPA                     # noqa: E402
from src.schemas import perception_schema as S                           # noqa: E402

OUT = os.path.join(HERE, "outputs", "player_performance_analytics")

# DECLARED FOR MEASUREMENT. `enabled` and `domain_declaration` are the only two values that
# differ from the shipped configuration; every structural bound is the shipped one. The
# intensity thresholds stay NULL here as they do in production - supplying them would mean
# inventing what "stationary" and "a burst" are, which is the one thing this harness must
# not do in order to make its own output look fuller.
MEASUREMENT_POLICY = {
    "enabled": True, "mode": "experimental", "action": "observe",
    "domain_declaration": "BADMINTON",
}
POLICY_DISCLOSURE = (
    "the intensity thresholds are NULL in every stage below, exactly as they ship. No "
    "number in this harness calibrated them, and supplying a value to make the intensity "
    "block report something would be measuring the threshold rather than the player.")

CLIPS = {
    "video2_edwin": (r"C:\Users\Welcome\Desktop\EDWIN JOY _ KERALA STATE SENIOR RANKING "
                     r"BADMINTON 2026.mp4", 300.0, "720p60 badminton", "BADMINTON"),
    "video1_kff": (r"C:\Users\Welcome\Downloads\KFF Singapore Badminton Open 2026  "
                   r"Rankireddy_Shetty (IND) [4] vs Lee_Yang (TPE)  R16 - BWF TV (1080p, "
                   r"h264) - Trim.mp4", 200.0, "1080p broadcast badminton", "BADMINTON"),
    "video4_allindia": (r"C:\Users\Welcome\Downloads\s Ashith & Amrutha - ALL INDIA SENIOR "
                        r"RANKING TOURNAMENT - Trim.mp4", 40.0,
                        "720p multi-player badminton", "BADMINTON"),
    "video21_amateur": (r"C:\Users\Welcome\Downloads\21_ Video.mp4", 30.0,
                        "NEGATIVE CONTROL - football, not badminton", "NON_BADMINTON"),
}
ALLOWED_SYSTEM_KEY = "player_performance_analytics"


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
def player(tid=0, i=0, prov="detected", court=True, pose=False, step=2.0, scale=1.0):
    p = {"local_track_id": tid,
         "bbox": [10.0 * scale + i, 20.0 * scale, 50.0 * scale + i, 120.0 * scale],
         "provenance": prov, "confirmed": True, "is_player": True,
         "foot_image_xy": [(30.0 + i * step) * scale, 120.0 * scale],
         "court_position": ({"x": 1.0 + (i % 100) * 0.04,
                             "y": 3.0 + (i % 100) * 0.06} if court else None)}
    if pose:
        p["pose"] = {"status": "HIGH",
                     "keypoints": [{"x": 1.0, "y": 2.0, "confidence": 0.9}
                                   for _ in range(17)]}
    return p


def frame(i, n=2, court=True, shot_id=0, ts=None, video="v1", pose=False, scale=1.0,
          players_=None):
    ps = players_ if players_ is not None else [
        player(k, i, court=court, pose=pose, scale=scale) for k in range(n)]
    return {"video_id": video, "frame_index": i,
            "timestamp_seconds": (i / 30.0) if ts is None else ts,
            "court": {"valid": court},
            "shot": {"shot_id": shot_id, "is_boundary": False, "is_dissolve": False},
            "players": ps}


def analytics(**over):
    cfg = {k: v for k, v in MEASUREMENT_POLICY.items() if k not in ("mode", "action")}
    cfg.update(over)
    return PPA.PlayerPerformanceAnalytics(cfg, video_id="v1", fps=30.0)


# ==================================================================== determinism
def stage_determinism(a) -> int:
    """Identical input twice, compared WITHOUT sort_keys so key order counts."""
    checks: List[dict] = []

    def cmp(name, fn):
        x = json.dumps(fn(), default=str)
        y = json.dumps(fn(), default=str)
        checks.append({"check": name, "identical": x == y, "bytes": len(x)})
        print(f"  {name:<46} {'OK' if x == y else 'DIFFER'}")

    cmp("disabled node", lambda: PPA.empty_record())
    cmp("frame nodes, 60 frames",
        lambda: [analytics().observe(frame(i)) for i in range(60)])
    cmp("finalized records", lambda: _run(60).finalize())
    cmp("records with pose", lambda: _run(60, pose=True).finalize())
    cmp("records across a camera cut", lambda: _cut_seq())
    cmp("records with gaps and churn", lambda: _churn_seq())
    cmp("court-invalid records", lambda: _run(60, court=False).finalize())
    cmp("non-badminton declaration",
        lambda: _run(60, domain_declaration="NON_BADMINTON").finalize())
    cmp("comparison", lambda: _cmp_seq())
    cmp("stats block", lambda: _run(120).stats())
    cmp("finalize called twice", lambda: _twice())
    cmp("record ordering under shuffled ids", lambda: _order_seq())

    doc = {"metric_correctness": "NOT_MEASURED",
           "comparison": "json.dumps WITHOUT sort_keys - key order is part of the check",
           "checks": checks,
           "verdict": "PASS" if all(c["identical"] for c in checks) else "FAIL"}
    write(os.path.join(OUT, "determinism.json"), doc)
    print(f"  VERDICT: {doc['verdict']}")
    return 0 if doc["verdict"] == "PASS" else 3


def _run(n, start=0, **over):
    over_layer = {k: v for k, v in over.items() if k in ("domain_declaration",)}
    fkw = {k: v for k, v in over.items() if k not in ("domain_declaration",)}
    lay = analytics(**over_layer)
    for i in range(start, start + n):
        lay.observe(frame(i, **fkw))
    return lay


def _cut_seq():
    lay = analytics()
    for i in range(40):
        lay.observe(frame(i, shot_id=0))
    for i in range(40, 80):
        lay.observe(frame(i, shot_id=1))
    return lay.finalize()


def _churn_seq():
    lay = analytics()
    for i in range(200):
        ps = [player(0, i)]
        if i % 5 == 0:
            ps.append(player(100 + i // 5, i))
        if i % 40 == 0:
            ps = []
        lay.observe(frame(i, players_=ps))
    return lay.finalize()


def _cmp_seq():
    recs = _run(60).finalize()
    return PPA.compare_records(recs[0], recs[1])


def _twice():
    lay = _run(60)
    return [lay.finalize(), lay.finalize()]


def _order_seq():
    lay = analytics()
    for i in range(40):
        lay.observe(frame(i, players_=[player(k, i) for k in (7, 2, 11, 3)]))
    return [r["analytics_player_id"] for r in lay.finalize()]


# ==================================================================== failure injection
def stage_failure_injection(a) -> int:
    """Unsafe inputs. Each must degrade safely and claim nothing."""
    probes: List[dict] = []

    def probe(name, fn, expect_reason=None, expect_records=None):
        try:
            r = fn()
            crashed = False
        except PPA.AnalyticsScopeError as exc:
            # A REFUSAL, not a crash. This is the one input the layer is required to reject
            # loudly rather than absorb, so a raise here is the safe outcome.
            r, crashed = {"refused": type(exc).__name__}, False
        except Exception as exc:                                        # noqa: BLE001
            r, crashed = None, f"{type(exc).__name__}: {exc}"
        row = {"probe": name, "crashed": crashed}
        if r is not None:
            blob = json.dumps(r, default=str)
            hits = [k for k in PPA.FORBIDDEN_RECORD_KEYS
                    if f'"{k}"' in blob and k != "technique_quality"]
            row["forbidden_keys"] = sorted(set(hits))
            ok = not crashed and not hits
            if isinstance(r, dict) and "reason_codes" in r:
                row["reason_codes"] = [c for c in r["reason_codes"]
                                       if c not in (PPA.R_NOT_VALIDATED,
                                                    PPA.R_NOT_A_PERFORMANCE_CLAIM,
                                                    PPA.R_IDENTITY_LOCAL_ONLY)]
                row["status"] = r.get("status")
                ok = ok and r.get("validation_status") == PPA.NOT_VALIDATED
                if expect_reason:
                    ok = ok and expect_reason in r["reason_codes"]
            if isinstance(r, list):
                row["records"] = len(r)
                for rec in r:
                    try:
                        S.validate_player_performance_record(rec)
                    except S.SchemaError as exc:
                        ok = False
                        row["schema_error"] = str(exc)
                if expect_records is not None:
                    ok = ok and len(r) == expect_records
            if isinstance(r, dict) and "refused" in r:
                row["refused"] = r["refused"]
            row["safe"] = bool(ok)
        else:
            row["safe"] = False
        probes.append(row)
        print(f"  {name:<46} {'safe' if row['safe'] else 'UNSAFE'}"
              f"{'' if not crashed else '  ' + str(crashed)[:60]}")

    probe("missing player detections",
          lambda: _lay_records(lambda l: [l.observe(frame(i, players_=[]))
                                          for i in range(40)]), expect_records=0)
    probe("duplicate detections in one frame",
          lambda: analytics().observe(frame(0, players_=[player(0, 0), player(0, 0)])),
          expect_reason=PPA.R_DUPLICATE_TRACK)
    probe("invalid bounding box", lambda: analytics().observe(
        frame(0, players_=[dict(player(0, 0), bbox=[5.0, 5.0, 5.0, 5.0])])),
        expect_reason=PPA.R_DEGENERATE_BOX)
    probe("bbox of the wrong shape", lambda: analytics().observe(
        frame(0, players_=[dict(player(0, 0), bbox=[1.0, 2.0])])),
        expect_reason=PPA.R_DEGENERATE_BOX)
    probe("NaN coordinates", lambda: _nan_probe("foot_image_xy"))
    probe("Infinity coordinates", lambda: _nan_probe("court_position"))
    probe("NaN timestamp", lambda: analytics().observe(frame(0, ts=float("nan"))),
          expect_reason=PPA.R_NO_TIMESTAMPS)
    probe("Infinity timestamp", lambda: analytics().observe(frame(0, ts=float("inf"))),
          expect_reason=PPA.R_NO_TIMESTAMPS)
    probe("missing timestamp", lambda: _no_key_probe("timestamp_seconds"),
          expect_reason=PPA.R_NO_TIMESTAMPS)
    probe("negative frame index", lambda: analytics().observe(frame(-3)),
          expect_reason=PPA.R_NON_FINITE)
    probe("invalid fps", lambda: _fps_probe(float("nan")))
    probe("zero fps", lambda: _fps_probe(0.0))
    probe("out-of-order frames", lambda: _ooo_probe(), expect_reason=PPA.R_OUT_OF_ORDER)
    probe("duplicate frame index", lambda: _dup_probe(),
          expect_reason=PPA.R_DUPLICATE_FRAME)
    probe("court invalid throughout", lambda: _lay_records(
        lambda l: [l.observe(frame(i, court=False)) for i in range(40)]))
    probe("court key missing", lambda: _no_key_probe("court"))
    probe("player track disappears", lambda: _disappear_probe())
    probe("player track reappears after a long gap", lambda: _reappear_probe())
    probe("predicted-only player", lambda: _predicted_probe())
    probe("pose missing", lambda: _lay_records(
        lambda l: [l.observe(frame(i, pose=False)) for i in range(30)]))
    probe("shuttle and racket absent", lambda: _lay_records(
        lambda l: [l.observe(frame(i)) for i in range(30)]))
    probe("experimental layers unavailable", lambda: _lay_records(
        lambda l: [l.observe(frame(i)) for i in range(30)]))
    probe("conflicting identity scopes", lambda: _scope_probe())
    probe("cross-video player merge attempt", lambda: _merge_probe())
    probe("non-badminton input", lambda: _control_probe())
    probe("empty record", lambda: analytics().observe({}),
          expect_reason=PPA.R_NON_FINITE)
    probe("component raises", lambda: _boom_probe(),
          expect_reason=PPA.R_COMPONENT_FAILED)
    probe("disabled layer", lambda: PPA.empty_record(), expect_reason=PPA.R_DISABLED)

    # configuration boundary
    from src.config_validation import (resolve_player_performance_analytics_config as R,
                                       ConfigError)
    attempts = []
    for name, block in (
            ("mode: production", {"mode": "production"}),
            ("action: emit", {"action": "emit"}),
            ("emit + production", {"action": "emit", "mode": "production"}),
            ("NaN threshold", {"burst_speed_px_per_s": float("nan")}),
            ("Infinity threshold", {"burst_speed_px_per_s": float("inf")}),
            ("bool as number", {"burst_speed_px_per_s": True}),
            ("negative threshold", {"burst_speed_px_per_s": -1.0}),
            ("invalid schema version", {"schema_version": "player/9"}),
            ("unknown evidence status", {"evidence_status": "PROBABLY"}),
            ("global identity aggregation", {"aggregate_global": True}),
            ("cross-video merge", {"cross_video_merge": True}),
            ("override flag", {"override": True}),
            ("assume badminton", {"assume_badminton": True}),
            ("partial intensity thresholds",
             {"enabled": True, "stationary_speed_px_per_s": 10.0}),
            ("zero player cap", {"enabled": True, "max_tracked_players": 0}),
            ("unknown key", {"promote_anyway": True})):
        try:
            R({"player_performance_analytics": block})
            attempts.append({"attempt": name, "refused": False})
        except ConfigError:
            attempts.append({"attempt": name, "refused": True})
        print(f"  {('config: ' + name):<46} "
              f"{'REFUSED' if attempts[-1]['refused'] else 'ACCEPTED'}")

    doc = {"metric_correctness": "NOT_MEASURED",
           "probes": probes, "probe_count": len(probes),
           "unsafe": [p["probe"] for p in probes if not p["safe"]],
           "config_attempts": attempts,
           "config_all_refused": all(x["refused"] for x in attempts),
           "verdict": ("PASS" if all(p["safe"] for p in probes)
                       and all(x["refused"] for x in attempts) else "FAIL")}
    write(os.path.join(OUT, "failure_injection.json"), doc)
    print(f"  VERDICT: {doc['verdict']}")
    return 0 if doc["verdict"] == "PASS" else 3


def _lay_records(fn, **over):
    lay = analytics(**over)
    fn(lay)
    return lay.finalize()


def _nan_probe(field):
    lay = analytics()
    for i in range(10):
        lay.observe(frame(i, players_=[player(0, i)]))
    p = player(0, 10)
    if field == "foot_image_xy":
        p["foot_image_xy"] = [float("nan"), float("nan")]
    else:
        p["court_position"] = {"x": float("inf"), "y": float("-inf")}
    lay.observe(frame(10, players_=[p]))
    for i in range(11, 20):
        lay.observe(frame(i, players_=[player(0, i)]))
    return lay.finalize()


def _no_key_probe(key):
    lay = analytics()
    f = frame(0)
    f.pop(key)
    return lay.observe(f)


def _fps_probe(fps):
    lay = PPA.PlayerPerformanceAnalytics(
        {k: v for k, v in MEASUREMENT_POLICY.items() if k not in ("mode", "action")},
        video_id="v1", fps=fps)
    for i in range(30):
        lay.observe(frame(i))
    return lay.finalize()


def _ooo_probe():
    lay = analytics()
    for i in range(20):
        lay.observe(frame(i))
    return lay.observe(frame(5))


def _dup_probe():
    lay = analytics()
    for i in range(20):
        lay.observe(frame(i))
    return lay.observe(frame(19))


def _disappear_probe():
    lay = analytics()
    for i in range(20):
        lay.observe(frame(i, players_=[player(0, i)]))
    for i in range(20, 60):
        lay.observe(frame(i, players_=[]))
    return lay.finalize()


def _reappear_probe():
    lay = analytics()
    for i in range(20):
        lay.observe(frame(i, players_=[player(0, i)]))
    for i in range(20, 100):
        lay.observe(frame(i, players_=[]))
    for i in range(100, 120):
        lay.observe(frame(i, players_=[player(0, i)]))
    return lay.finalize()


def _predicted_probe():
    lay = analytics()
    for i in range(30):
        lay.observe(frame(i, players_=[player(0, i, prov="predicted")]))
    return lay.finalize()


def _scope_probe():
    """A record whose identity scope conflicts with the instance's. Must REFUSE."""
    lay = analytics()
    lay.observe(frame(0))
    return lay.observe(frame(1, video="a_different_video"))


def _merge_probe():
    """Two clips, two instances, then a comparison across them. Must REFUSE."""
    a = _run(20).finalize()[0]
    lay = PPA.PlayerPerformanceAnalytics(
        {k: v for k, v in MEASUREMENT_POLICY.items() if k not in ("mode", "action")},
        video_id="v2", fps=30.0)
    for i in range(20):
        lay.observe(frame(i, video="v2"))
    b = lay.finalize()[0]
    return PPA.compare_records(a, b)


def _control_probe():
    lay = analytics(domain_declaration="NON_BADMINTON")
    for i in range(40):
        lay.observe(frame(i))
    return lay.finalize()


def _boom_probe():
    class Boom(dict):
        def get(self, *a, **k):
            raise RuntimeError("injected")
    return analytics().observe(Boom())


# ==================================================================== soak
def stage_soak(a) -> int:
    """
    A long run with a long-lived track, rapid churn, disappearance, reappearance,
    predicted-only intervals and empty frames.

    RSS drift is reported SEPARATELY from peak: a peak that returns is a working set, a
    drift that does not is a leak.
    """
    frames = int(a.frames)
    lay = analytics(max_tracked_players=64)
    rss0 = _rss_mb()
    peak = rss0 or 0.0
    t0 = time.perf_counter()
    for i in range(frames):
        lay.observe(frame(i, players_=_soak_players(i)))
        if i % 5000 == 0:
            cur = _rss_mb()
            if cur:
                peak = max(peak, cur)
    wall = time.perf_counter() - t0
    t1 = time.perf_counter()
    recs = lay.finalize()
    finalize_wall = time.perf_counter() - t1
    rss1 = _rss_mb()
    st = lay.stats()
    for r in recs:
        S.validate_player_performance_record(r)

    # THE LEAK TEST, MEASURED RATHER THAN ASSERTED. A bounded working set reaches its caps
    # and stays there, so quadrupling the frame count must NOT quadruple the drift.
    scaling: List[dict] = []
    for mult in (1, 2, 4):
        n = frames * mult
        gc.collect()
        s2 = analytics(max_tracked_players=64)
        a0 = _rss_mb()
        for i in range(n):
            s2.observe(frame(i, players_=_soak_players(i)))
        a1 = _rss_mb()
        scaling.append({"frames": n,
                        "drift_mb": (None if None in (a0, a1) else round(a1 - a0, 3)),
                        "tracked_players": s2.stats()["tracked_players"],
                        "evicted_players": s2.stats()["evicted_players"]})
        del s2
    drifts = [r["drift_mb"] for r in scaling if r["drift_mb"] is not None]
    bounded = (len(drifts) < 2) or (max(drifts) <= max(drifts[0], 1.0) * 1.5)

    doc = {
        "metric_correctness": "NOT_MEASURED",
        "frames": frames, "wall_seconds": round(wall, 2),
        "finalize_seconds": round(finalize_wall, 4),
        "records_finalized": len(recs),
        "player_observations": st["player_observations"],
        "tracked_players": st["tracked_players"],
        "tracked_player_capacity": st["tracked_player_capacity"],
        "players_bounded": st["players_bounded"],
        "evicted_players": st["evicted_players"],
        "retained_history_per_player": 0,
        "retained_history_note":
            "zero by construction. Per-player state is running sums, a fixed occupancy "
            "grid and a fixed-width histogram; no sample list exists to grow.",
        "active_metric_buffers": _buffer_sizes(lay),
        "closed_track_cleanup": {
            "evicted": st["evicted_players"],
            "policy": "oldest-first, and COUNTED - a truncated analytics set must never "
                      "claim to cover the whole video"},
        "duplicate_frames": st["duplicate_frames"],
        "out_of_order_frames": st["out_of_order_frames"],
        "degenerate_boxes": st["degenerate_boxes"],
        "non_finite_inputs": st["non_finite_inputs"],
        "analytics_failures": st["analytics_failures"],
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
            "one long-lived track for the whole run, a fresh short-lived track every 5 "
            "frames (rapid churn), a 40-frame disappearance every 900 frames followed by "
            "reappearance, predicted-only intervals, and empty frames every 300.",
        "verdict": "PASS" if (st["players_bounded"] and st["analytics_failures"] == 0
                              and st["scope_violations"] == 0 and bounded
                              and len(recs) > 0 and frames >= 54000) else "FAIL",
    }
    write(os.path.join(OUT, "soak.json"), doc)
    print(f"  frames {frames}  observations {st['player_observations']}  "
          f"tracked {st['tracked_players']}/{st['tracked_player_capacity']}  "
          f"evicted {st['evicted_players']}  records {len(recs)}  "
          f"drift {doc['rss_drift_mb']} MB")
    for r in scaling:
        print(f"    scaling {r['frames']:>7} frames -> drift {r['drift_mb']} MB, "
              f"{r['tracked_players']} tracked, {r['evicted_players']} evicted")
    print(f"  memory bounded: {bounded}   VERDICT {doc['verdict']}")
    return 0 if doc["verdict"] == "PASS" else 3


def _soak_players(i: int) -> list:
    """Long-lived track + churn + disappearance + predicted-only + empty frames."""
    if i % 300 == 0:
        return []                                        # empty frame
    if 900 <= (i % 3600) < 940:
        return []                                        # disappearance / reappearance
    prov = "predicted" if 100 <= (i % 500) < 130 else "detected"
    ps = [player(0, i, prov=prov)]
    if i % 5 == 0:
        ps.append(player(1000 + i // 5, i))              # rapid churn
    return ps


def _buffer_sizes(lay) -> dict:
    sizes = {}
    for pid, acc in lay.players.items():
        sizes[pid] = {"grid_cells": len(acc.grid),
                      "region_bins": len(acc.region_frames),
                      "pixel_hist_bins": len(acc.pixel_hist.counts),
                      "court_hist_bins": len(acc.court_hist.counts),
                      "camera_shots": len(acc.camera_shots)}
        break
    return sizes


# ==================================================================== benchmark
def stage_benchmark(a) -> int:
    """
    Observe cost per frame and finalize cost per player, timed on SEPARATE clocks.

    Dividing one total by the other count would charge a whole video's per-frame work to a
    handful of players. That mistake was made once in this project already and overstated a
    per-event cost by roughly 45x.
    """
    rows = {}
    for name, wh in (("720p", (1280, 720)), ("1080p", (1920, 1080))):
        scale = wh[0] / 1280.0
        n = 20000
        frames = [frame(i, n=2, scale=scale, court=(i % 10 != 0)) for i in range(n)]

        lay = analytics()
        t0 = time.perf_counter()
        for f in frames:
            lay.observe(f)
        t_obs = time.perf_counter() - t0

        # finalize timed on its own clock, repeated so a single call's noise does not
        # become the published per-player cost
        reps = 200
        t1 = time.perf_counter()
        for _ in range(reps):
            recs = lay.finalize()
        t_fin = (time.perf_counter() - t1) / reps
        n_players = max(1, len(recs))

        disabled = PPA.PlayerPerformanceAnalytics({}, video_id="v1", fps=30.0)
        t2 = time.perf_counter()
        for f in frames:
            disabled.observe(f)
        t_dis = time.perf_counter() - t2

        rows[name] = {
            "resolution": f"{wh[0]}x{wh[1]}", "coordinate_scale": scale,
            "frames": n, "players": n_players,
            "observe_ms_per_frame": round(t_obs * 1000.0 / n, 5),
            "disabled_ms_per_frame": round(t_dis * 1000.0 / n, 5),
            "overhead_ms_per_frame": round((t_obs - t_dis) * 1000.0 / n, 5),
            "finalize_ms_total": round(t_fin * 1000.0, 5),
            "finalize_ms_per_player": round(t_fin * 1000.0 / n_players, 5),
            "observe_throughput_fps": round(n / max(t_obs, 1e-9), 1),
            "vram_delta_mb": 0,
            "device": "CPU",
            "cpu_memory_note": "bounded by max_tracked_players and the fixed grid and "
                               "histogram sizes; the soak measures all three",
        }
        print(f"  {name:<7} observe {rows[name]['observe_ms_per_frame']} ms/frame  "
              f"disabled {rows[name]['disabled_ms_per_frame']} ms/frame  "
              f"finalize {rows[name]['finalize_ms_per_player']} ms/player")
    doc = {"metric_correctness": "NOT_MEASURED",
           "measurement_policy": dict(MEASUREMENT_POLICY),
           "measurement_policy_disclosure": POLICY_DISCLOSURE,
           "stages": rows, "vram_delta_mb": 0,
           "device": "CPU only - the analytics layer loads no model and reads no pixel",
           "timing_note": "observe, finalize and the disabled path are timed on THREE "
                          "separate clocks over the same frames. finalize is repeated 200 "
                          "times because one call is too short to time reliably.",
           "end_to_end_claim": "NONE. The overhead is far inside frame-to-frame detector "
                               "variance and this harness runs no detector, so no "
                               "end-to-end speed difference is claimed in either "
                               "direction.",
           "resolution_note": "the two rows differ only in coordinate magnitude. The layer "
                              "consumes boxes and court coordinates, not pixels, so it is "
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
# The ONLY difference between the arms. Everything upstream stays shipped.
block = payload["block"]
if block is None:
    cfg.pop("player_performance_analytics", None)
else:
    cfg["player_performance_analytics"] = block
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
        "player_performance_analytics": meta.get("player_performance_analytics")}}
print("@@RESULT@@" + json.dumps(res, default=str))
'''

ARMS = {
    "A_absent": None,
    "B_disabled": {"enabled": False},
    "C_observe": MEASUREMENT_POLICY,
}


def _arm_env() -> dict:
    """
    Run the detectors from the LOCAL model cache.

    Every arm is a fresh subprocess, and each one re-resolves the pose weights against the
    HuggingFace hub. Thirteen unauthenticated launches in a row hit the hub hard enough to
    fail mid-experiment, which is a measurement hazard rather than an inconvenience: an
    experiment that dies after arm four leaves a partial result that looks like a finding.
    """
    env = dict(os.environ)
    env["HF_HUB_OFFLINE"] = "1"
    env["TRANSFORMERS_OFFLINE"] = "1"
    return env


def _run_arm(arm, video, start, seconds, outdir, domain="BADMINTON"):
    block = ARMS[arm]
    if block is not None and arm == "C_observe":
        block = dict(block)
        block["domain_declaration"] = domain
    payload = {"arm": arm, "video": video, "start": start, "seconds": seconds,
               "outdir": outdir, "block": block}
    p = subprocess.run([sys.executable, "-c", CHILD.format(here=HERE),
                        json.dumps(payload)], cwd=HERE, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", env=_arm_env())
    text = (p.stdout or "") + (p.stderr or "")
    for line in text.splitlines():
        if line.startswith("@@RESULT@@"):
            return json.loads(line[len("@@RESULT@@"):])
    # A FAILED ARM IS RECORDED, NOT SILENTLY SKIPPED. Returning a failure row lets the clip
    # be marked FAILED with its stderr tail preserved; the verdict then cannot be PASS.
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
    forbidden, statuses, validated, ids = [], {}, set(), set()
    domains = set()
    for b, c in zip(B_, C_):
        cc = json.loads(json.dumps(c))
        extra |= set(cc.get("system", {})) - set(b.get("system", {}))
        node = cc.get("system", {}).pop(ALLOWED_SYSTEM_KEY, None)
        if node is not None:
            statuses[node["status"]] = statuses.get(node["status"], 0) + 1
            validated.add(node.get("validation_status"))
            domains.add(node.get("domain_status"))
            ids |= set(node.get("observed_analytics_player_ids") or [])
            blob = json.dumps(node)
            forbidden += [k for k in PPA.FORBIDDEN_RECORD_KEYS if f'"{k}"' in blob]
        if json.dumps(cc, sort_keys=True) != json.dumps(b, sort_keys=True):
            changed += 1
    # PLAYER IDS MUST BE UNCHANGED. The analytics layer is downstream and read-only, so
    # every local_track_id in arm C must be exactly the one arm B produced.
    ids_changed = 0
    for b, c in zip(B_, C_):
        tb = [p["local_track_id"] for p in (b.get("players") or [])]
        tc = [p["local_track_id"] for p in (c.get("players") or [])]
        if tb != tc:
            ids_changed += 1
    return {
        "frames": len(A_),
        "A_absent_equals_B_disabled": ident,
        "differing_frames": differing[:10],
        "C_existing_production_fields_changed": changed,
        "C_player_id_sequences_changed": ids_changed,
        "C_extra_system_keys": sorted(extra),
        "C_extra_keys_permitted": set(extra) <= {ALLOWED_SYSTEM_KEY},
        "C_forbidden_keys": sorted(set(forbidden)),
        "C_frame_node_statuses": dict(sorted(statuses.items())),
        "C_distinct_analytics_player_ids": len(ids),
        "C_analytics_player_ids": sorted(ids)[:12],
        "C_domain_statuses": sorted(x for x in domains if x),
        "C_validation_statuses": sorted(x for x in validated if x),
        "frame_counts_equal": len({len(A_), len(B_), len(C_)}) == 1,
        "ok": (ident and changed == 0 and ids_changed == 0
               and set(extra) <= {ALLOWED_SYSTEM_KEY}
               and not forbidden and len({len(A_), len(B_), len(C_)}) == 1
               and validated <= {PPA.NOT_VALIDATED}),
    }


def _doc(out, summarised=False):
    every = [c for c in out.values() if "skipped" not in c]
    failed = [k for k, c in out.items() if c.get("failed")]
    return {
        "failed_clips": failed,
        "metric_correctness": "NOT_MEASURED",
        "arms": {"A": "player_performance_analytics block ABSENT",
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
    for clip, (video, start, why, domain) in CLIPS.items():
        if not os.path.exists(video):
            out[clip] = {"why": why, "skipped": "source video not reachable"}
            print(f"  {clip:<18} SKIPPED")
            continue
        rows, stats, failures = {}, None, []
        for arm in ARMS:
            d = os.path.join(OUT, "ab", clip, arm)
            res = _run_arm(arm, video, start, seconds, d, domain)
            if res.get("failed"):
                failures.append(res)
                continue
            rows[arm] = _load(res["jsonl"])
            if arm == "C_observe":
                stats = res.get("player_performance_analytics")
        if failures:
            out[clip] = {"why": why, "failed": True, "ok": False,
                         "failed_arms": [f["arm"] for f in failures],
                         "stderr_tail": failures[0]["stderr_tail"]}
            print(f"  {clip:<18} FAILED on {[f['arm'] for f in failures]}")
            continue
        row = _compare(rows["A_absent"], rows["B_disabled"], rows["C_observe"])
        row["why"] = why
        row["domain_declared"] = domain
        row["C_stats"] = stats
        out[clip] = row
        print(f"  {clip:<18} A==B {row['A_absent_equals_B_disabled']}  "
              f"changed {row['C_existing_production_fields_changed']}  "
              f"ids-changed {row['C_player_id_sequences_changed']}  "
              f"extra {row['C_extra_system_keys']}  "
              f"players {row['C_distinct_analytics_player_ids']}")
    doc = _doc(out)
    write(os.path.join(OUT, "arm_abc.json"), doc)
    print(f"  VERDICT: {doc['verdict']}")
    return 0 if doc["verdict"] == "PASS" else 3


def stage_ab_summarise(a) -> int:
    """Recompute the verdict from the jsonl already on disk, without re-running detectors."""
    out: Dict[str, dict] = {}
    for clip, (_v, _s, why, domain) in CLIPS.items():
        paths = {arm: os.path.join(OUT, "ab", clip, arm, arm + ".jsonl") for arm in ARMS}
        if not all(os.path.exists(p) for p in paths.values()):
            out[clip] = {"why": why, "skipped": "not all three arms are on disk"}
            print(f"  {clip:<18} SKIPPED")
            continue
        rows = {arm: _load(p) for arm, p in paths.items()}
        row = _compare(rows["A_absent"], rows["B_disabled"], rows["C_observe"])
        row["why"] = why
        row["domain_declared"] = domain
        out[clip] = row
        print(f"  {clip:<18} A==B {row['A_absent_equals_B_disabled']}  "
              f"changed {row['C_existing_production_fields_changed']}  "
              f"players {row['C_distinct_analytics_player_ids']}")
    doc = _doc(out, summarised=True)
    write(os.path.join(OUT, "arm_abc.json"), doc)
    print(f"  VERDICT: {doc['verdict']}")
    return 0 if doc["verdict"] == "PASS" else 3


# ==================================================================== negative control
def stage_control(a) -> int:
    """
    The football clip, through ARM C with NON_BADMINTON declared.

    WHAT WOULD BE A FAILURE: any court coverage, any court distance, any badminton-semantic
    metric carrying a value, any validated claim. Person movement staying MEASURED is the
    intended behaviour, not a leak - the brief permits measuring person movement on
    non-badminton input and forbids calling it badminton performance.
    """
    clip = "video21_amateur"
    video, start, why, domain = CLIPS[clip]
    if not os.path.exists(video):
        write(os.path.join(OUT, "negative_control.json"),
              {"skipped": "source video not reachable"})
        return 0
    d = os.path.join(OUT, "control", clip)
    res = _run_arm("C_observe", video, start, float(a.seconds), d, domain)
    if res.get("failed"):
        write(os.path.join(OUT, "negative_control.json"),
              {"failed": True, "verdict": "FAIL", "stderr_tail": res["stderr_tail"]})
        return 3
    recs = _load(res["jsonl"])
    nodes = [r["system"][ALLOWED_SYSTEM_KEY] for r in recs
             if ALLOWED_SYSTEM_KEY in (r.get("system") or {})]
    court_valid_frames = sum(1 for r in recs if (r.get("court") or {}).get("valid"))
    stats = res.get("player_performance_analytics") or {}
    players = stats.get("records") or []

    court_values, forbidden, validated_claims = [], [], 0
    movement_measured = 0
    for p in players:
        if not isinstance(p, dict) or "movement" not in p:
            continue
        for group in ("movement", "court_coverage"):
            for name, cell in (p.get(group) or {}).items():
                if cell.get("unit") in ("meters", "meters_per_second", "meters_squared") \
                        and cell.get("value") is not None:
                    court_values.append(f"{group}.{name}")
        if (p.get("court_coverage") or {}).get("coverage_fraction", {}).get("value") \
                is not None:
            court_values.append("court_coverage.coverage_fraction")
        if p.get("validation_status") != PPA.NOT_VALIDATED:
            validated_claims += 1
        if p["metric_summary"]["validated_count"]:
            validated_claims += 1
        if (p["movement"].get("cumulative_pixel_distance") or {}).get("status") \
                == PPA.MEASURED:
            movement_measured += 1
        blob = json.dumps(p, default=str)
        forbidden += [k for k in PPA.FORBIDDEN_RECORD_KEYS
                      if f'"{k}"' in blob and k != "technique_quality"]

    counterfactual = _declaration_counterfactual(recs)

    doc = {"clip": clip, "why": why, "domain_declared": domain,
           "declaration_counterfactual": counterfactual,
           "frame_nodes": len(nodes),
           "player_records": len(players),
           "court_valid_frames": court_valid_frames,
           "court_valid_fraction": (round(court_valid_frames / len(recs), 4)
                                    if recs else None),
           "badminton_metrics_carrying_a_value": sorted(set(court_values)),
           "players_with_measured_pixel_movement": movement_measured,
           "forbidden_keys": sorted(set(forbidden)),
           "validated_claims": validated_claims,
           "domain_statuses": sorted({n.get("domain_status") for n in nodes if n}),
           "stats": {k: v for k, v in stats.items() if k != "records"},
           "what_would_be_a_failure":
               "any court coverage, court distance or court speed carrying a value; any "
               "validated claim; any shot, hit, point or winner. Person movement staying "
               "MEASURED is INTENDED - the brief permits measuring person movement on "
               "non-badminton input and forbids calling it badminton performance.",
           "what_this_does_not_prove":
               "that the layer detected football. It did not and cannot: the domain was "
               "DECLARED in configuration. This stage proves the declaration is "
               "load-bearing, not that the layer can tell the two apart.",
           "verdict": "PASS" if (not forbidden and validated_claims == 0
                                 and not court_values) else "FAIL"}
    write(os.path.join(OUT, "negative_control.json"), doc)
    print(f"  frame nodes {len(nodes)}  players {len(players)}  "
          f"court-valued {sorted(set(court_values))}  "
          f"movement-measured {movement_measured}  VERDICT: {doc['verdict']}")
    print(f"  counterfactual: NON_BADMINTON publishes "
          f"{counterfactual['NON_BADMINTON']['court_measurements']} court measurements, "
          f"BADMINTON would publish {counterfactual['BADMINTON']['court_measurements']}")
    return 0 if doc["verdict"] == "PASS" else 3


# `grid_cells` is a declared configuration constant echoed back, not a measurement about a
# player. Counting it would overstate what the ungated path publishes.
_CONFIG_CONSTANT_CELLS = {"grid_cells", "court_valid_frames"}
_COURT_METRIC_NAMES = ("coverage_fraction", "mean_court_position", "position_density",
                       "court_position_variance", "occupied_cells",
                       "frames_by_court_region", "time_by_court_region")


def _declaration_counterfactual(recs: List[dict]) -> dict:
    """
    What the SAME frames publish under each domain declaration.

    This is what makes the domain gate load-bearing rather than decorative. Re-running the
    already-saved records under `BADMINTON` shows exactly what would reach a consumer if a
    football clip were declared badminton - no detector is re-run, so the only variable is
    the declaration.
    """
    vid = recs[0].get("video_id") if recs else ""
    out = {}
    for decl in ("NON_BADMINTON", "BADMINTON"):
        lay = PPA.PlayerPerformanceAnalytics(
            {"enabled": True, "domain_declaration": decl}, video_id=vid, fps=30.0)
        for r in recs:
            lay.observe(r)
        found = []
        for p in lay.finalize():
            pid = p["analytics_player_id"].rpartition(":")[2]
            for grp in ("movement", "court_coverage"):
                for name, cell in (p.get(grp) or {}).items():
                    if name in _CONFIG_CONSTANT_CELLS or cell.get("value") is None:
                        continue
                    if cell.get("unit") in ("meters", "meters_per_second",
                                            "meters_squared")                             or name in _COURT_METRIC_NAMES:
                        found.append({"player": pid, "metric": f"{grp}.{name}",
                                      "value": cell["value"]})
        out[decl] = {"court_measurements": len(found), "examples": found[:6]}
    out["note"] = (
        "the same frames under each declaration. NON_BADMINTON publishes "
        f"{out['NON_BADMINTON']['court_measurements']} player-level court measurements; "
        f"BADMINTON would publish {out['BADMINTON']['court_measurements']} - badminton "
        "court positions for footballers, computed from the handful of frames where the "
        "court model happened to fit. That difference is the whole value of the gate.")
    return out


# ==================================================================== main
def main() -> int:
    ap = argparse.ArgumentParser()
    for n in ("ab", "ab-summarise", "determinism", "failure-injection", "soak",
              "benchmark", "control"):
        ap.add_argument(f"--{n}", action="store_true", dest=n.replace("-", "_"))
    ap.add_argument("--frames", type=int, default=54000)
    ap.add_argument("--seconds", type=float, default=8.0)
    a = ap.parse_args()
    rc, ran = 0, False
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
