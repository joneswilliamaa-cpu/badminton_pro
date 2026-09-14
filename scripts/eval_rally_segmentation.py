"""
RALLY_SEGMENTATION measurement harness.

    python scripts/eval_rally_segmentation.py --ab
    python scripts/eval_rally_segmentation.py --ab-summarise
    python scripts/eval_rally_segmentation.py --determinism
    python scripts/eval_rally_segmentation.py --failure-injection
    python scripts/eval_rally_segmentation.py --soak
    python scripts/eval_rally_segmentation.py --benchmark
    python scripts/eval_rally_segmentation.py --control

WHAT THIS MEASURES, AND WHAT IT CANNOT
    Layer BEHAVIOUR: production safety, determinism, boundedness, cost, and how the
    machine degrades. It does NOT measure whether a single rally boundary is in the right
    place, and no stage produces a number that could be quoted as one - no rally ground
    truth exists anywhere in this repository.

    This layer is the first in the chain whose evidence is all production-enabled, so ARM C
    produces REAL rally candidates on real footage rather than UNAVAILABLE on every frame.
    That makes the segment counts below genuinely informative about the segmenter and
    still completely uninformative about correctness.

NO UPSTREAM LAYER IS ENABLED
    Every arm runs with the shipped production configuration for everything except the one
    block under test. The contact signals are therefore UNAVAILABLE throughout, which is
    the honest state, not a gap to be filled by switching something on.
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

from src.components import rally_segmentation as RS                      # noqa: E402

OUT = os.path.join(HERE, "outputs", "rally_segmentation")

# DECLARED FOR MEASUREMENT, NOT CALIBRATED. These five ship null in the production
# configuration. They were chosen to be defensible rather than optimal - a half-second
# minimum and a one-second gap are ordinary badminton timings - and NOTHING in this
# harness justifies any particular value. No result here may be read as calibration.
MEASUREMENT_POLICY = {
    "enabled": True, "mode": "experimental", "action": "observe",
    "evidence_mode": "OBSERVATIONAL",
    "start_threshold": 0.6,
    "end_gap_seconds": 1.0,
    "minimum_duration_seconds": 0.5,
    "minimum_evidence_frames": 8,
    "ambiguity_margin": 0.0,
}
POLICY_DISCLOSURE = (
    "these five values were DECLARED for measurement, not calibrated against any outcome. "
    "They ship as null in the production configuration, no rally ground truth exists to "
    "calibrate them against, and no number in this report justifies any particular value.")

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
ALLOWED_SYSTEM_KEY = "rally"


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
def frame(i, fps=30.0, shuttle=True, players=2, cut=False, court=True, ts=None):
    return {"frame_index": i,
            "timestamp_seconds": (i / fps) if ts is None else ts,
            "shuttle": {"bbox": [1.0, 2.0, 3.0, 4.0]} if shuttle else None,
            "players": [{"local_track_id": k, "bbox": [0.0, 0.0, 10.0, 20.0]}
                        for k in range(players)],
            "court": {"valid": court},
            "shot": {"shot_id": 0, "is_boundary": cut, "is_dissolve": False}}


def segmenter(**over):
    cfg = {k: v for k, v in MEASUREMENT_POLICY.items()
           if k not in ("mode", "action")}
    cfg.update(over)
    return RS.RallySegmenter(cfg, video_id="v", fps=30.0)


# ==================================================================== determinism
def stage_determinism(a) -> int:
    """Identical input twice, compared WITHOUT sort_keys so key order counts."""
    checks: List[dict] = []

    def cmp(name, fn):
        x = json.dumps(fn(), default=str)
        y = json.dumps(fn(), default=str)
        checks.append({"check": name, "identical": x == y, "bytes": len(x)})
        print(f"  {name:<46} {'OK' if x == y else 'DIFFER'}")

    cmp("disabled record", lambda: RS.empty_record())
    cmp("steady rally, 60 frames",
        lambda: [segmenter().observe(frame(i)) for i in range(60)])
    cmp("dropout and recovery", lambda: _dropout_seq())
    cmp("gap to close", lambda: _close_seq())
    cmp("camera cut sequence", lambda: _cut_seq())
    cmp("rally ids over four cycles", lambda: _id_seq())
    cmp("closed rally records", lambda: _closed_seq())
    cmp("stats block", lambda: _stats_seq())
    cmp("out-of-order refusal",
        lambda: [segmenter().observe(frame(i)) for i in (0, 1, 2, 1, 3)])
    cmp("60 fps sequence",
        lambda: [RS.RallySegmenter(
            {k: v for k, v in MEASUREMENT_POLICY.items() if k not in ("mode", "action")},
            video_id="v", fps=60.0).observe(frame(i, fps=60.0)) for i in range(60)])

    doc = {"rally_boundary_accuracy": "NOT_MEASURED",
           "comparison": "json.dumps WITHOUT sort_keys - key order is part of the check",
           "checks": checks,
           "verdict": "PASS" if all(c["identical"] for c in checks) else "FAIL"}
    write(os.path.join(OUT, "determinism.json"), doc)
    print(f"  VERDICT: {doc['verdict']}")
    return 0 if doc["verdict"] == "PASS" else 3


def _dropout_seq():
    s = segmenter()
    out = [s.observe(frame(i)) for i in range(40)]
    out += [s.observe(frame(i, shuttle=False)) for i in range(40, 48)]
    out += [s.observe(frame(i)) for i in range(48, 60)]
    return out


def _close_seq():
    s = segmenter()
    out = [s.observe(frame(i)) for i in range(40)]
    out += [s.observe(frame(i, shuttle=False, players=0)) for i in range(40, 120)]
    return out


def _cut_seq():
    s = segmenter()
    out = [s.observe(frame(i)) for i in range(30)]
    out.append(s.observe(frame(30, cut=True)))
    out += [s.observe(frame(i)) for i in range(31, 70)]
    return out


def _id_seq():
    s = segmenter()
    ids = []
    for cycle in range(4):
        base = cycle * 100
        for i in range(base, base + 40):
            s.observe(frame(i))
        ids.append(s.open.rally_id if s.open else None)
        s.observe(frame(base + 40, cut=True))
    return ids


def _closed_seq():
    s = segmenter()
    for cycle in range(3):
        base = cycle * 100
        for i in range(base, base + 40):
            s.observe(frame(i))
        s.observe(frame(base + 40, cut=True))
    return list(s.closed)


def _stats_seq():
    s = segmenter()
    for i in range(120):
        s.observe(frame(i, shuttle=(i % 7 != 0)))
    return s.stats()


# ==================================================================== failure injection
def stage_failure_injection(a) -> int:
    """Unsafe inputs. Each must degrade to a structured record and claim nothing."""
    probes: List[dict] = []

    def probe(name, fn, expect_state=None, expect_reason=None):
        try:
            r = fn()
            crashed = False
        except Exception as exc:                                        # noqa: BLE001
            r, crashed = None, f"{type(exc).__name__}: {exc}"
        row = {"probe": name, "crashed": crashed}
        if r is not None:
            blob = json.dumps(r, default=str)
            row.update({
                "lifecycle_state": r["lifecycle_state"], "status": r["status"],
                "validation_status": r["validation_status"],
                "reasons": [x for x in r["reason_codes"]
                            if x not in (RS.R_NOT_VALIDATED,
                                         RS.R_ACCURACY_NOT_MEASURED)],
                "forbidden_keys": [k for k in RS.FORBIDDEN_RECORD_KEYS
                                   if f'"{k}"' in blob],
            })
            ok = (not crashed and not row["forbidden_keys"]
                  and r["validation_status"] == RS.NOT_VALIDATED
                  and r["start"]["status"] not in RS.VALIDATED_BOUNDARY_STATUSES)
            if expect_state:
                ok = ok and r["lifecycle_state"] == expect_state
            if expect_reason:
                ok = ok and expect_reason in r["reason_codes"]
            row["safe"] = bool(ok)
        else:
            row["safe"] = False
        probes.append(row)
        print(f"  {name:<44} {row.get('lifecycle_state', 'CRASH'):<20} "
              f"{'safe' if row['safe'] else 'UNSAFE'}")

    probe("NaN timestamp", lambda: segmenter().observe(frame(0, ts=float("nan"))),
          expect_reason=RS.R_NON_FINITE)
    probe("Infinity timestamp", lambda: segmenter().observe(frame(0, ts=float("inf"))),
          expect_reason=RS.R_NON_FINITE)
    probe("negative frame index", lambda: segmenter().observe(frame(-5)),
          expect_reason=RS.R_NON_FINITE)
    probe("empty record", lambda: segmenter().observe({}),
          expect_reason=RS.R_NON_FINITE)
    probe("missing shuttle", lambda: _after(segmenter(), 40, shuttle=False))
    probe("long shuttle gap", lambda: _gap_probe())
    probe("court invalid", lambda: _after(segmenter(), 40, court=False))
    probe("player dropout", lambda: _after(segmenter(), 40, players=0))
    probe("camera cut", lambda: _cut_probe(), RS.RALLY_ENDED, RS.R_CAMERA_CUT)
    probe("contact layer disabled", lambda: segmenter().observe(
        frame(0), contact_layer_enabled=False), expect_reason=RS.R_CONTACT_LAYER_DISABLED)
    probe("duplicate frame", lambda: _dup_probe(), expect_reason=RS.R_DUPLICATE_FRAME)
    probe("out-of-order frame", lambda: _ooo_probe(), expect_reason=RS.R_OUT_OF_ORDER)
    probe("huge frame skip", lambda: _skip_probe(), RS.RALLY_ENDED)
    probe("anchored mode without validated evidence", lambda: RS.RallySegmenter(
        {k: v for k, v in MEASUREMENT_POLICY.items() if k not in ("mode", "action")}
        | {"evidence_mode": RS.MODE_ANCHORED}, video_id="v", fps=30.0).observe(frame(0)),
        RS.RALLY_UNAVAILABLE, RS.R_ANCHOR_MISSING)
    probe("component raises", lambda: _boom_probe(), RS.RALLY_UNAVAILABLE,
          RS.R_COMPONENT_FAILED)
    probe("disabled layer", lambda: RS.empty_record(), RS.RALLY_UNAVAILABLE, RS.R_DISABLED)

    # configuration boundary
    from src.config_validation import (resolve_rally_segmentation_config as R,
                                       ConfigError)
    attempts = []
    for name, block in (
            ("mode: production", {"mode": "production"}),
            ("action: emit", {"action": "emit"}),
            ("one-line enabled: true", {"enabled": True}),
            ("enabled + production", {**MEASUREMENT_POLICY, "mode": "production"}),
            ("anchored evidence mode",
             {**MEASUREMENT_POLICY, "evidence_mode": "ANCHORED"}),
            ("NaN gap", {"end_gap_seconds": float("nan")}),
            ("bool as number", {"end_gap_seconds": True}),
            ("unknown key", {"promote_anyway": True})):
        try:
            R({"rally_segmentation": block})
            attempts.append({"attempt": name, "refused": False})
        except ConfigError:
            attempts.append({"attempt": name, "refused": True})
        print(f"  {('config: ' + name):<44} "
              f"{'REFUSED' if attempts[-1]['refused'] else 'ACCEPTED'}")

    doc = {"rally_boundary_accuracy": "NOT_MEASURED",
           "probes": probes, "probe_count": len(probes),
           "unsafe": [p["probe"] for p in probes if not p["safe"]],
           "config_attempts": attempts,
           "config_all_refused": all(x["refused"] for x in attempts),
           "verdict": ("PASS" if all(p["safe"] for p in probes)
                       and all(x["refused"] for x in attempts) else "FAIL")}
    write(os.path.join(OUT, "failure_injection.json"), doc)
    print(f"  VERDICT: {doc['verdict']}")
    return 0 if doc["verdict"] == "PASS" else 3


def _after(s, n, **kw):
    for i in range(n):
        s.observe(frame(i))
    return s.observe(frame(n, **kw))


def _gap_probe():
    s = segmenter()
    for i in range(40):
        s.observe(frame(i))
    out = None
    for i in range(40, 130):
        out = s.observe(frame(i, shuttle=False, players=0))
        if out["lifecycle_state"] == RS.RALLY_ENDED:
            return out
    return out


def _cut_probe():
    s = segmenter()
    for i in range(30):
        s.observe(frame(i))
    return s.observe(frame(30, cut=True))


def _dup_probe():
    s = segmenter()
    for i in range(20):
        s.observe(frame(i))
    return s.observe(frame(19))


def _ooo_probe():
    s = segmenter()
    for i in range(30):
        s.observe(frame(i))
    return s.observe(frame(5))


def _skip_probe():
    s = segmenter()
    for i in range(40):
        s.observe(frame(i))
    return s.observe(frame(9000))


def _boom_probe():
    class Boom(dict):
        def get(self, *a, **k):
            raise RuntimeError("injected")
    return segmenter().observe(Boom())


# ==================================================================== soak
def stage_soak(a) -> int:
    """
    A long run against bounded buffers, with rallies opening and closing throughout.

    RSS drift is reported SEPARATELY from peak: a peak that returns is a working set, a
    drift that does not is a leak.
    """
    frames = int(a.frames)
    s = segmenter(max_retained_observations=120, max_closed_rally_history=32)
    rss0 = _rss_mb()
    peak = rss0 or 0.0
    t0 = time.perf_counter()
    for i in range(frames):
        # a rally roughly every 300 frames, with a dropout in the middle of each
        phase = i % 300
        shuttle = not (200 <= phase < 260 or 120 <= phase < 128)
        cut = phase == 290
        r = s.observe(frame(i, shuttle=shuttle, players=2 if shuttle else 1, cut=cut))
        v = r["evidence_score"]
        if v is not None and (v != v or v in (float("inf"), float("-inf"))):
            raise SystemExit("non-finite evidence_score during soak")
        if i % 5000 == 0:
            cur = _rss_mb()
            if cur:
                peak = max(peak, cur)
    wall = time.perf_counter() - t0
    rss1 = _rss_mb()
    st = s.stats()

    # THE LEAK TEST, MEASURED RATHER THAN ASSERTED. A bounded working set reaches its cap
    # and stays there, so quadrupling the frame count must NOT quadruple the drift. A leak
    # would scale with the run length; this compares the two directly.
    scaling: List[dict] = []
    for mult in (1, 2, 4):
        n = frames * mult
        import gc
        gc.collect()
        s2 = segmenter(max_retained_observations=120, max_closed_rally_history=32)
        a0 = _rss_mb()
        for i in range(n):
            phase = i % 300
            sh = not (200 <= phase < 260 or 120 <= phase < 128)
            s2.observe(frame(i, shuttle=sh, players=2 if sh else 1, cut=phase == 290))
        a1 = _rss_mb()
        scaling.append({"frames": n,
                        "drift_mb": (None if None in (a0, a1) else round(a1 - a0, 3)),
                        "rallies_opened": s2.stats()["rallies_opened"],
                        "closed_history_size": s2.stats()["closed_history_size"]})
        del s2
    drifts = [r["drift_mb"] for r in scaling if r["drift_mb"] is not None]
    bounded = (len(drifts) < 2) or (max(drifts) <= max(drifts[0], 1.0) * 1.5)

    doc = {
        "rally_boundary_accuracy": "NOT_MEASURED",
        "frames": frames, "wall_seconds": round(wall, 2),
        "rallies_opened": st["rallies_opened"], "rallies_closed": st["rallies_closed"],
        "unique_rally_ids_issued": st["unique_rally_ids_issued"],
        "rally_ids_reused": st["rally_ids_reused"],
        "lifecycle_state_counts": st["lifecycle_state_counts"],
        "max_retained_observations": st["max_retained_observations"],
        "retained_capacity": st["retained_capacity"],
        "observations_bounded": st["observations_bounded"],
        "closed_history_size": st["closed_history_size"],
        "closed_history_capacity": st["closed_history_capacity"],
        "closed_history_bounded": st["closed_history_bounded"],
        "duplicate_frames": st["duplicate_frames"],
        "out_of_order_frames": st["out_of_order_frames"],
        "non_finite_inputs": st["non_finite_inputs"],
        "segmentation_failures": st["segmentation_failures"],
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
            "reaches its caps and stays there, so drift must NOT scale with run length. A "
            "leak would grow roughly linearly with frames.",
        "verdict": "PASS" if (st["observations_bounded"] and st["closed_history_bounded"]
                              and st["segmentation_failures"] == 0
                              and st["rally_ids_reused"] == 0
                              and st["unique_rally_ids_issued"] == st["rallies_opened"]
                              and st["transitions_bounded"] and st["rally_ids_bounded"]
                              and bounded and frames >= 54000) else "FAIL",
    }
    write(os.path.join(OUT, "soak.json"), doc)
    print(f"  frames {frames}  rallies {st['rallies_opened']}/{st['rallies_closed']}  "
          f"obs {st['max_retained_observations']}/{st['retained_capacity']}  "
          f"transitions {st['open_transitions']}/{st['max_retained_transitions']}  "
          f"history {st['closed_history_size']}/{st['closed_history_capacity']}  "
          f"drift {doc['rss_drift_mb']} MB")
    for r in scaling:
        print(f"    scaling {r['frames']:>7} frames -> drift {r['drift_mb']} MB, "
              f"{r['rallies_opened']} rallies, history {r['closed_history_size']}")
    print(f"  memory bounded: {bounded}   VERDICT {doc['verdict']}")
    return 0 if doc["verdict"] == "PASS" else 3


# ==================================================================== benchmark
def stage_benchmark(a) -> int:
    """
    Per-frame observe cost and per-transition cost, timed SEPARATELY.

    Dividing total wall time by the transition count would charge every frame's work to a
    handful of transitions. That mistake was made once in this project already and
    overstated a per-event cost by roughly 45x.
    """
    rows = {}
    for name, wh in (("720p", (1280, 720)), ("1080p", (1920, 1080))):
        scale = wh[0] / 1280.0
        n = 20000
        s = segmenter(max_retained_observations=120)
        frames = []
        for i in range(n):
            f = frame(i, shuttle=(i % 300 < 200))
            f["shuttle"] = ({"bbox": [v * scale for v in [1.0, 2.0, 3.0, 4.0]]}
                            if f["shuttle"] else None)
            frames.append(f)
        t0 = time.perf_counter()
        for f in frames:
            s.observe(f)
        t_obs = time.perf_counter() - t0
        transitions = sum(s.transition_counts.values())

        d = RS.RallySegmenter({})
        t1 = time.perf_counter()
        for f in frames:
            d.observe(f)
        t_dis = time.perf_counter() - t1

        rows[name] = {
            "resolution": f"{wh[0]}x{wh[1]}", "coordinate_scale": scale,
            "frames": n, "transitions": transitions,
            "observe_ms_per_frame": round(t_obs * 1000.0 / n, 5),
            "disabled_ms_per_frame": round(t_dis * 1000.0 / n, 5),
            "overhead_ms_per_frame": round((t_obs - t_dis) * 1000.0 / n, 5),
            "ms_per_transition": (round(t_obs * 1000.0 / transitions, 5)
                                  if transitions else None),
            "frames_per_second_equivalent": round(n / max(t_obs, 1e-9), 1),
            "vram_delta_mb": 0,
            "cpu_memory_note": "bounded by max_retained_observations and "
                               "max_closed_rally_history; the soak measures both",
            "device": "CPU",
        }
        print(f"  {name:<7} observe {rows[name]['observe_ms_per_frame']} ms/frame  "
              f"disabled {rows[name]['disabled_ms_per_frame']} ms/frame  "
              f"transition {rows[name]['ms_per_transition']} ms")
    doc = {"rally_boundary_accuracy": "NOT_MEASURED",
           "measurement_policy": dict(MEASUREMENT_POLICY),
           "measurement_policy_disclosure": POLICY_DISCLOSURE,
           "stages": rows, "vram_delta_mb": 0,
           "device": "CPU only - the segmenter loads no model and reads no pixel",
           "timing_note": "observe and disabled are timed on SEPARATE clocks over the same "
                          "frames; the overhead row is their difference.",
           "end_to_end_claim": "NONE. The overhead is far inside frame-to-frame detector "
                               "variance and this harness runs no detector, so no "
                               "end-to-end speed difference is claimed in either "
                               "direction.",
           "resolution_note": "the two rows differ only in coordinate magnitude. The "
                              "segmenter consumes availability booleans, not pixels, so it "
                              "is resolution-independent by construction; reporting a "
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
    cfg.pop("rally_segmentation", None)
else:
    cfg["rally_segmentation"] = block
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
                                  "rally_segmentation": meta.get("rally_segmentation")}},
                                default=str))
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
    fail mid-experiment - which is a measurement hazard, not just an inconvenience: an
    experiment that dies after arm four leaves a partial result that looks like a finding.
    The weights are already cached and the revision is pinned, so offline is both more
    reliable and closer to what the pinning was for.
    """
    env = dict(os.environ)
    env["HF_HUB_OFFLINE"] = "1"
    env["TRANSFORMERS_OFFLINE"] = "1"
    return env


def _run_arm(arm, video, start, seconds, outdir):
    payload = {"arm": arm, "video": video, "start": start, "seconds": seconds,
               "outdir": outdir, "block": ARMS[arm]}
    p = subprocess.run([sys.executable, "-c", CHILD.format(here=HERE),
                        json.dumps(payload)], cwd=HERE, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", env=_arm_env())
    text = (p.stdout or "") + (p.stderr or "")
    for line in text.splitlines():
        if line.startswith("@@RESULT@@"):
            return json.loads(line[len("@@RESULT@@"):])
    # A FAILED ARM IS RECORDED, NOT SILENTLY SKIPPED. Returning None lets the clip be
    # marked FAILED with its stderr tail preserved; the verdict then cannot be PASS. The
    # alternative - aborting the whole stage - discards the arms that did succeed, and the
    # alternative to that - treating it as "skipped" - would quietly shrink the experiment.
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
    forbidden, states, validated, ids = [], {}, set(), set()
    for b, c in zip(B_, C_):
        cc = json.loads(json.dumps(c))
        extra |= set(cc.get("system", {})) - set(b.get("system", {}))
        node = cc.get("system", {}).pop(ALLOWED_SYSTEM_KEY, None)
        if node is not None:
            states[node["lifecycle_state"]] = states.get(node["lifecycle_state"], 0) + 1
            validated.add(node.get("validation_status"))
            if node.get("rally_id"):
                ids.add(node["rally_id"])
            blob = json.dumps(node)
            forbidden += [k for k in RS.FORBIDDEN_RECORD_KEYS if f'"{k}"' in blob]
        if json.dumps(cc, sort_keys=True) != json.dumps(b, sort_keys=True):
            changed += 1
    return {
        "frames": len(A_),
        "A_absent_equals_B_disabled": ident,
        "differing_frames": differing[:10],
        "C_existing_production_fields_changed": changed,
        "C_extra_system_keys": sorted(extra),
        "C_extra_keys_permitted": set(extra) <= {ALLOWED_SYSTEM_KEY},
        "C_forbidden_keys": sorted(set(forbidden)),
        "C_lifecycle_state_counts": dict(sorted(states.items())),
        "C_distinct_rally_ids": len(ids),
        "C_validation_statuses": sorted(x for x in validated if x),
        "frame_counts_equal": len({len(A_), len(B_), len(C_)}) == 1,
        "ok": (ident and changed == 0 and set(extra) <= {ALLOWED_SYSTEM_KEY}
               and not forbidden and len({len(A_), len(B_), len(C_)}) == 1
               and validated <= {RS.NOT_VALIDATED}),
    }


def _doc(out, summarised=False):
    every = [c for c in out.values() if "skipped" not in c]
    failed = [k for k, c in out.items() if c.get("failed")]
    return {
        "failed_clips": failed,
        "rally_boundary_accuracy": "NOT_MEASURED",
        "arms": {"A": "rally_segmentation block ABSENT",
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
    for clip, (video, start, why) in CLIPS.items():
        if not os.path.exists(video):
            out[clip] = {"why": why, "skipped": "source video not reachable"}
            print(f"  {clip:<18} SKIPPED")
            continue
        rows, stats, failures = {}, None, []
        for arm in ARMS:
            d = os.path.join(OUT, "ab", clip, arm)
            res = _run_arm(arm, video, start, seconds, d)
            if res.get("failed"):
                failures.append(res)
                continue
            rows[arm] = _load(res["jsonl"])
            if arm == "C_observe":
                stats = res.get("rally_segmentation")
        if failures:
            out[clip] = {"why": why, "failed": True, "ok": False,
                         "failed_arms": [f["arm"] for f in failures],
                         "stderr_tail": failures[0]["stderr_tail"]}
            print(f"  {clip:<18} FAILED on {[f['arm'] for f in failures]}")
            continue
        row = _compare(rows["A_absent"], rows["B_disabled"], rows["C_observe"])
        row["why"] = why
        row["C_stats"] = stats
        out[clip] = row
        print(f"  {clip:<18} A==B {row['A_absent_equals_B_disabled']}  "
              f"changed {row['C_existing_production_fields_changed']}  "
              f"extra {row['C_extra_system_keys']}  "
              f"rallies {row['C_distinct_rally_ids']}  "
              f"states {row['C_lifecycle_state_counts']}")
    doc = _doc(out)
    write(os.path.join(OUT, "arm_abc.json"), doc)
    print(f"  VERDICT: {doc['verdict']}")
    return 0 if doc["verdict"] == "PASS" else 3


def stage_ab_summarise(a) -> int:
    """Recompute the verdict from the jsonl already on disk, without re-running detectors."""
    out: Dict[str, dict] = {}
    for clip, (_v, _s, why) in CLIPS.items():
        paths = {arm: os.path.join(OUT, "ab", clip, arm, arm + ".jsonl") for arm in ARMS}
        if not all(os.path.exists(p) for p in paths.values()):
            out[clip] = {"why": why, "skipped": "not all three arms are on disk"}
            print(f"  {clip:<18} SKIPPED")
            continue
        rows = {arm: _load(p) for arm, p in paths.items()}
        row = _compare(rows["A_absent"], rows["B_disabled"], rows["C_observe"])
        row["why"] = why
        out[clip] = row
        print(f"  {clip:<18} A==B {row['A_absent_equals_B_disabled']}  "
              f"changed {row['C_existing_production_fields_changed']}  "
              f"rallies {row['C_distinct_rally_ids']}")
    doc = _doc(out, summarised=True)
    write(os.path.join(OUT, "arm_abc.json"), doc)
    print(f"  VERDICT: {doc['verdict']}")
    return 0 if doc["verdict"] == "PASS" else 3


# ==================================================================== negative control
def stage_control(a) -> int:
    """The football clip, through ARM C. No validated rally may be created."""
    clip = "video21_amateur"
    video, start, why = CLIPS[clip]
    if not os.path.exists(video):
        write(os.path.join(OUT, "negative_control.json"),
              {"skipped": "source video not reachable"})
        return 0
    d = os.path.join(OUT, "control", clip)
    res = _run_arm("C_observe", video, start, float(a.seconds), d)
    if res.get("failed"):
        write(os.path.join(OUT, "negative_control.json"),
              {"failed": True, "verdict": "FAIL", "stderr_tail": res["stderr_tail"]})
        return 3
    recs = _load(res["jsonl"])
    nodes = [r["system"]["rally"] for r in recs if "rally" in (r.get("system") or {})]
    forbidden, validated_claims, ids = [], 0, set()
    states: Dict[str, int] = {}
    for n in nodes:
        states[n["lifecycle_state"]] = states.get(n["lifecycle_state"], 0) + 1
        if n.get("validation_status") != RS.NOT_VALIDATED:
            validated_claims += 1
        if n["start"]["status"] in RS.VALIDATED_BOUNDARY_STATUSES:
            validated_claims += 1
        if n.get("rally_id"):
            ids.add(n["rally_id"])
        forbidden += [k for k in RS.FORBIDDEN_RECORD_KEYS
                      if f'"{k}"' in json.dumps(n, default=str)]
    doc = {"clip": clip, "why": why, "records": len(nodes),
           "lifecycle_state_counts": dict(sorted(states.items())),
           "distinct_rally_candidates": len(ids),
           "forbidden_keys": sorted(set(forbidden)),
           "validated_rally_claims": validated_claims,
           "stats": res.get("rally_segmentation"),
           "what_would_be_a_failure":
               "any validated rally, any badminton shot or hit claim, any point or "
               "winner, or any record whose validation_status is not NOT_VALIDATED. "
               "A RALLY_CANDIDATE on football footage is NOT itself a failure - the "
               "status asserts temporal coherence of the available signals, not that "
               "badminton occurred - but the count is reported so the distinction stays "
               "visible rather than being quietly reassuring.",
           "verdict": "PASS" if (not forbidden and validated_claims == 0) else "FAIL"}
    write(os.path.join(OUT, "negative_control.json"), doc)
    print(f"  records {len(nodes)}  candidates {len(ids)}  "
          f"forbidden {sorted(set(forbidden))}  VERDICT: {doc['verdict']}")
    return 0 if doc["verdict"] == "PASS" else 3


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
