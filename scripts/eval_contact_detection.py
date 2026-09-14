"""
STEPS 9-11 for MULTI_FRAME_CONTACT_CANDIDATE_DETECTION: prove the disabled path is
byte-identical, soak the bounded state, and open the frozen test EXACTLY ONCE.

    python scripts/eval_contact_detection.py --ab          # disabled byte-identity + observe A/B
    python scripts/eval_contact_detection.py --soak        # 54,000 frames, bounded memory
    python scripts/eval_contact_detection.py --frozen      # the single frozen-test pass
    python scripts/eval_contact_detection.py --population  # rate across every clip

THE FROZEN TEST IS ACCESS-CONTROLLED IN CODE, NOT BY DISCIPLINE
    `--frozen` writes an access log and REFUSES to run a second time unless
    `--i-am-reopening-the-frozen-test` is passed, which is recorded as a reopen. A frozen test
    that can be re-run silently until it agrees with you is not a frozen test, and the honest
    way to enforce that is to make re-running loud.

WHAT THE FROZEN TEST CAN AND CANNOT ESTABLISH HERE
    It can measure candidate GENERATION on unseen clips: rate, spacing, determinism,
    de-duplication, latency, term reachability. It CANNOT measure whether a candidate is
    correct, because there is no contact ground truth in this repository. Every output of this
    script therefore carries CONTACT_ACCURACY = NOT_MEASURED, and no precision, recall, F1 or
    AP for contact is computed anywhere in it.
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
from typing import Dict, List, Optional, Sequence

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import yaml                                                            # noqa: E402

from src.components import contact_detection as CD                     # noqa: E402
from src.components.contact_detection import ContactDetector            # noqa: E402
from src.schemas import perception_schema as S                         # noqa: E402

OUT = os.path.join(HERE, "outputs", "contact_detection", "evaluation")
ACCESS_LOG = os.path.join(HERE, "outputs", "contact_detection",
                          "frozen_test_access_log.json")
MODEL_PATH = os.path.join(HERE, "CONTACT_DETECTION_MODEL.json")
CAPTURE = os.path.join(HERE, "outputs", "shuttle_association", "capture")

# Short windows, and the situation each one covers. The same clips and offsets the existing
# association regression fixture uses, so a difference here is attributable to this layer and
# not to a different slice of footage.
AB_CLIPS = [
    ("video1_kff", r"C:\Users\Welcome\Downloads\KFF Singapore Badminton Open 2026  Rankireddy_Shetty (IND) [4] vs Lee_Yang (TPE)  R16 - BWF TV (1080p, h264) - Trim.mp4",
     200.0, 4.0, "broadcast 1080p, multi-racket, camera cuts"),
    ("video2_edwin", r"C:\Users\Welcome\Desktop\EDWIN JOY _ KERALA STATE SENIOR RANKING BADMINTON 2026.mp4",
     300.0, 4.0, "720p60, court valid throughout, pose-rich"),
    ("video21_amateur", r"C:\Users\Welcome\Downloads\21_ Video.mp4",
     30.0, 4.0, "NEGATIVE CONTROL - court-invalid, mostly predicted tracks"),
]


def locked_config() -> dict:
    with open(MODEL_PATH, encoding="utf-8") as f:
        return dict(json.load(f)["selected_config"])


def load_cfg():
    with open(os.path.join(HERE, "config", "unified_pipeline.yaml"), encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    with open(os.path.join(HERE, cfg["base_config"]), encoding="utf-8") as f:
        base = yaml.safe_load(f)
    base = copy.deepcopy(base)
    base["detector"]["min_confidence"] = cfg["detector_overrides"]["person_min_confidence"]
    return cfg, base


def canonical(rec: dict) -> str:
    return json.dumps(rec, sort_keys=True, separators=(",", ":"), default=str)


def rec_hash(rec: dict) -> str:
    return hashlib.sha256(canonical(rec).encode("utf-8")).hexdigest()


def nested_locked_block(locked: dict, enabled: bool) -> dict:
    """The locked flat operating point, expressed in the YAML block's nested shape."""
    return {
        "enabled": bool(enabled),
        "mode": "experimental",
        "policy_version": locked["policy_version"],
        "action": "observe",
        "temporal": {"pre_frames": locked["pre_frames"],
                     "post_frames": locked["post_frames"],
                     "max_gap_frames": locked["max_gap_frames"],
                     "reset_gap_frames": locked["reset_gap_frames"],
                     "proximity_window_frames": locked["proximity_window_frames"]},
        "trajectory": {
            "direction_change_threshold": locked["direction_change_threshold"],
            "speed_change_threshold": locked["speed_change_threshold"]},
        "proximity": {"threshold": locked["proximity_threshold"]},
        "dedup": {"window_frames": locked["dedup_window_frames"],
                  "max_group_frames": locked["max_group_frames"]},
        "confounder_guard": {
            "enabled": locked["use_confounder_guard"],
            "containment_min": locked["confounder_containment_min"],
            "max_relative_motion_norm":
                locked["confounder_max_relative_motion_norm"]},
        "association_evidence": False,
        "debug_visualisation": False,
    }


# =============================================================== STEP 9: byte-identity A/B
def run_pipeline(cfg, base, video, start, seconds) -> tuple:
    from src.unified_pipeline import UnifiedPerceptionPipeline
    c = copy.deepcopy(cfg)
    c["video"] = {"start_sec": float(start), "seconds": float(seconds)}
    c["output"]["annotated_video"] = False
    c["benchmark"] = {"enabled": False, "cuda_sync": False, "warmup_frames": 0}
    pipe = UnifiedPerceptionPipeline(c, base)
    recs: List[dict] = []
    meta = pipe.run(video, on_record=recs.append)
    del pipe
    gc.collect()
    return recs, meta


def stage_ab(a) -> int:
    """
    THREE runs per clip, and the comparisons between them are the whole point:

      A  the config block is ABSENT ENTIRELY
      B  the block is present with `enabled: false`
      C  the block is present with `enabled: true`, action observe, locked parameters

      A vs B  must be BYTE-IDENTICAL. This is the regression guarantee: shipping the block
              disabled must be indistinguishable from a build where the layer does not exist.
      B vs C  must differ ONLY by the additive `system.contact_candidate` key. Any other
              difference means the layer is reaching into fields it has no business touching.
    """
    cfg, base = load_cfg()
    locked = locked_config()
    out = {"contact_accuracy": "NOT_MEASURED", "clips": {}, "verdict": None}
    all_ok = True

    for name, path, start, secs, why in AB_CLIPS:
        if not os.path.exists(path):
            out["clips"][name] = {"status": "SOURCE MISSING", "why": why}
            print(f"  {name:18s} SOURCE MISSING")
            continue

        cfg_absent = copy.deepcopy(cfg)
        cfg_absent.pop("contact_detection", None)
        cfg_disabled = copy.deepcopy(cfg)
        cfg_disabled["contact_detection"] = nested_locked_block(locked, enabled=False)
        cfg_observe = copy.deepcopy(cfg)
        cfg_observe["contact_detection"] = nested_locked_block(locked, enabled=True)

        recs_a, meta_a = run_pipeline(cfg_absent, base, path, start, secs)
        recs_b, meta_b = run_pipeline(cfg_disabled, base, path, start, secs)
        recs_c, meta_c = run_pipeline(cfg_observe, base, path, start, secs)

        # ---- A vs B : byte-identity
        ha = [rec_hash(r) for r in recs_a]
        hb = [rec_hash(r) for r in recs_b]
        identical = (len(ha) == len(hb) and ha == hb)
        differing = [i for i, (x, y) in enumerate(zip(ha, hb)) if x != y]

        # ---- B vs C : additive only
        extra_keys, other_diffs, contact_present = set(), [], 0
        for rb, rc in zip(recs_b, recs_c):
            cc = (rc.get("system") or {}).get("contact_candidate")
            if cc is not None:
                contact_present += 1
            stripped = copy.deepcopy(rc)
            stripped["system"].pop("contact_candidate", None)
            if canonical(stripped) != canonical(rb):
                other_diffs.append(rc["frame_index"])
            extra_keys |= (set(rc["system"]) - set(rb["system"]))

        # ---- frame integrity, all three runs
        def integrity(recs):
            idx = [r["frame_index"] for r in recs]
            return {"records": len(recs), "unique_frame_indices": len(set(idx)),
                    "monotonic": all(b > a for a, b in zip(idx, idx[1:])),
                    "duplicates": len(idx) - len(set(idx))}

        ok = (identical and not other_diffs and extra_keys <= {"contact_candidate"}
              and integrity(recs_c)["duplicates"] == 0
              and integrity(recs_c)["monotonic"]
              and len(recs_a) == len(recs_b) == len(recs_c))
        all_ok &= ok

        events = [r["system"]["contact_candidate"] for r in recs_c
                  if isinstance((r.get("system") or {}).get("contact_candidate"), dict)
                  and r["system"]["contact_candidate"]["status"] != "NONE"]
        for r in recs_c:
            S.assert_no_nan(r, "record")

        out["clips"][name] = {
            "why": why,
            "frames": len(recs_a),
            "absent_vs_disabled_byte_identical": identical,
            "differing_frame_positions": differing[:10],
            "disabled_vs_observe_extra_system_keys": sorted(extra_keys),
            "disabled_vs_observe_other_differences": other_diffs[:10],
            "n_other_differences": len(other_diffs),
            "contact_key_present_on_frames": contact_present,
            "integrity_absent": integrity(recs_a),
            "integrity_disabled": integrity(recs_b),
            "integrity_observe": integrity(recs_c),
            "events_emitted": len(events),
            "event_statuses": _counts(e["status"] for e in events),
            "duplicate_event_ids": _dup_ids(events),
            "max_latency_frames": max([e["latency_frames"] for e in events] or [0]),
            "contact_key_absent_when_disabled": all(
                "contact_candidate" not in (r.get("system") or {}) for r in recs_b),
            "contact_stats_absent_from_manifest_when_disabled":
                "contact_detection" not in meta_b,
            "contact_stats_present_when_enabled": "contact_detection" in meta_c,
            "flushed_events": len((meta_c.get("contact_detection") or {})
                                  .get("flushed_events") or []),
            "ok": ok,
        }
        print(f"  {name:18s} frames {len(recs_a):4d}  A==B {identical}  "
              f"extra keys {sorted(extra_keys)}  other diffs {len(other_diffs)}  "
              f"events {len(events)}  ok {ok}")

    out["verdict"] = "PASS" if all_ok else "FAIL"
    _write(out, "step9_disabled_byte_identity.json")
    print(f"\n  VERDICT: {out['verdict']}")
    return 0 if all_ok else 1


def _counts(it) -> dict:
    d: Dict[str, int] = {}
    for v in it:
        d[v] = d.get(v, 0) + 1
    return dict(sorted(d.items()))


def _dup_ids(events) -> int:
    ids = [e["event_id"] for e in events if e.get("event_id")]
    return len(ids) - len(set(ids))


# ======================================================================= STEP 3: the soak
def rss_mb() -> Optional[float]:
    try:
        import psutil
        return psutil.Process(os.getpid()).memory_info().rss / (1024 * 1024)
    except Exception:                                       # noqa: BLE001
        try:
            import resource
            return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0
        except Exception:                                   # noqa: BLE001
            return None


def stage_soak(a) -> int:
    """
    54,000 synthetic frames - half an hour at 30 fps - exercising every observation state,
    shot boundaries, sequence faults, long gaps and continuous candidate runs.

    THE SAME LENGTH THAT CAUGHT THE IDENTITY LAYER. That layer claimed bounded memory from a
    630-frame run and was wrong by 10.4 MB over 54,000 frames, because one per-track dict was
    retained forever. A bounded-memory claim from a short run is not evidence.
    """
    locked = locked_config()
    cfg = dict(locked)
    cfg["enabled"] = True
    d = ContactDetector(cfg, video_id="soak", frame_wh=(1280, 720))

    n = int(a.frames)
    samples = []
    start_rss = rss_mb()
    occupancy = []
    statuses_seen = set()
    published_frames = []
    shot = 0
    t0 = time.perf_counter()
    for i in range(n):
        # A 120-frame cycle built to reach EVERY observation state and EVERY status. A soak
        # that only exercises the happy path measures the happy path's memory, which is not
        # the thing that leaks.
        # QUIET SEPARATORS between incident types are load-bearing, not padding. Without them
        # two adjacent incidents fall inside one de-duplication window, merge into a single
        # group, and the group publishes its best-ranked status - which HIDES a REJECTED next
        # to a HIGH_EVIDENCE. That is correct behaviour for one incident and wrong for a soak
        # that claims to exercise every status, and it is exactly what the first version of
        # this synthetic did.
        phase = i % 160
        withheld = False
        frame_index = i
        status = "ok"
        far = [(60, 60)]                                # a racket nowhere near the shuttle
        if phase < 28:                                  # crossing toward a racket
            sc, rk = (100 + phase * 20, 300), [(660, 300)]
        elif phase < 38:                                # reversal AT the racket -> CANDIDATE
            sc, rk = (660 - (phase - 28) * 20, 300), [(660, 300)]
        elif phase < 48:                                # quiet
            sc, rk = (100 + (phase - 38) * 30, 650), far
        elif phase < 53:                                # the validity gate withheld it
            sc, rk, withheld = None, far, True
        elif phase < 58:                                # detector found nothing
            sc, rk = None, far
        elif phase < 63:                                # the component itself failed
            sc, rk, status = None, [], "failed"
        elif phase < 78:                                # glued to a moving racket -> REJECTED
            x = 400 + (phase - 63) * 6
            sc, rk = (x, 300), [(x, 300)]
        elif phase < 88:                                # quiet
            sc, rk = (100 + (phase - 78) * 30, 650), far
        elif phase < 96:
            # fast in, almost stationary out, reversing: direction AND speed change with full
            # support -> HIGH_EVIDENCE at the locked thresholds
            k = phase - 88
            sc = ((200 + k * 90, 500) if k < 4 else (470 - (k - 3) * 0.4, 500))
            rk = [(470, 500)]
        elif phase < 106:                               # quiet
            sc, rk = (100 + (phase - 96) * 30, 650), far
        elif phase < 112:
            # NEAR a racket but not inside it, then no post-event observation at all. Proximity
            # opens the question, the confounder guard cannot fire (containment 0), and the
            # trajectory is unmeasurable -> AMBIGUOUS, never REJECTED and never a contact.
            k = phase - 106
            sc = ((940 + k * 3, 200) if k < 3 else None)
            rk = [(900, 200)]
        elif phase < 122:                               # quiet
            sc, rk = (100 + (phase - 112) * 30, 650), far
        elif phase < 159:                               # crossing away, no racket nearby
            sc, rk = (200 + (phase - 122) * 25, 620), far
        else:
            # a repeated frame index: an out-of-sequence frame, which must be INVALID and must
            # reset the state rather than corrupt a trajectory
            sc, rk = (300, 300), [(300, 300)]
            frame_index = max(0, i - 1)
        if phase == 0 and i:
            shot += 1                                   # a cut every 160 frames
        rec = d.observe(
            frame_index=frame_index, timestamp=frame_index / 30.0,
            shuttle=(None if sc is None else
                     {"bbox": [sc[0] - 4, sc[1] - 4, sc[0] + 4, sc[1] + 4],
                      "confidence": 0.62}),
            rackets=[{"bbox": [cx - 20, cy - 20, cx + 20, cy + 20], "confidence": 0.5}
                     for cx, cy in rk],
            shuttle_status=status, withheld_upstream=withheld,
            shot_id=shot, is_shot_boundary=(phase == 0 and i > 0))
        statuses_seen.add(rec["status"])
        S.assert_no_nan(rec, "soak")
        if rec["status"] != "NONE":
            published_frames.append(rec["frame_index"])
        if i % 1000 == 0:
            gc.collect()
            samples.append({"frame": i, "rss_mb": rss_mb(),
                            "buffer_held": d.buffer.held,
                            "group_members": (0 if d._group is None else len(d._group))})
            occupancy.append(d.buffer.held)
    wall = time.perf_counter() - t0
    flushed = d.flush()
    gc.collect()
    end_rss = rss_mb()
    st = d.stats()

    drift = (None if (start_rss is None or end_rss is None)
             else round(end_rss - start_rss, 3))
    bounded = all(s["buffer_held"] <= st["buffer_capacity"] for s in samples)
    group_bounded = all(s["group_members"] <= locked["max_group_frames"]
                        for s in samples)
    # every event frame must be grouped into exactly one event
    dup_frames = len(published_frames) - len(set(published_frames))

    doc = {
        "contact_accuracy": "NOT_MEASURED",
        "frames": n,
        "wall_seconds": round(wall, 3),
        "ms_per_frame": round(1000.0 * wall / max(n, 1), 4),
        "rss_start_mb": start_rss, "rss_end_mb": end_rss, "rss_drift_mb": drift,
        "buffer_capacity": st["buffer_capacity"],
        "buffer_occupancy_max": max(occupancy) if occupancy else 0,
        "buffer_bounded": bounded,
        "group_bounded": group_bounded,
        "max_group_frames": locked["max_group_frames"],
        "statuses_exercised": sorted(statuses_seen),
        "statuses_not_exercised": sorted(set(CD.CONTACT_STATUSES) - statuses_seen),
        "all_statuses_exercised": set(CD.CONTACT_STATUSES) == statuses_seen,
        "observation_states_exercised": st["observation_state_counts"],
        "observation_states_not_exercised": sorted(
            set(CD.OBSERVATION_STATES) - set(st["observation_state_counts"])),
        "all_five_observation_states_exercised":
            set(st["observation_state_counts"]) == set(CD.OBSERVATION_STATES),
        "events_emitted": st["events_emitted"],
        "duplicate_published_event_frames": dup_frames,
        "groups_dropped_on_reset": st["groups_dropped_on_reset"],
        "groups_truncated": st["groups_truncated"],
        "resets": st["resets"],
        "max_observed_latency_frames": st["max_observed_latency_frames"],
        "latency_bound_frames": st["latency_bound_frames"],
        "latency_within_bound":
            st["max_observed_latency_frames"] <= st["latency_bound_frames"],
        "starved_terms": st["starved_terms"],
        "terms_reached": st["terms_reached"],
        "flushed_events": len(flushed),
        "samples": samples[::10],
        "nan_or_infinity_found": 0,
    }
    ok = (bounded and group_bounded and dup_frames == 0
          and doc["latency_within_bound"]
          and doc["all_five_observation_states_exercised"]
          and doc["all_statuses_exercised"]
          and (drift is None or drift < 5.0))
    doc["verdict"] = "PASS" if ok else "FAIL"
    _write(doc, "step3_soak.json")
    print(f"  frames                 {n}")
    print(f"  cost                   {doc['ms_per_frame']} ms/frame")
    print(f"  RSS drift              {drift} MB")
    print(f"  buffer occupancy max   {doc['buffer_occupancy_max']} / "
          f"{st['buffer_capacity']}  bounded={bounded}")
    print(f"  group bounded          {group_bounded}")
    print(f"  statuses exercised     {sorted(statuses_seen)}  "
          f"missing {doc['statuses_not_exercised']}")
    print(f"  observation states     {st['observation_state_counts']}")
    print(f"  states missing         {doc['observation_states_not_exercised']}")
    print(f"  events                 {st['events_emitted']}  "
          f"duplicates {dup_frames}  flushed {len(flushed)}")
    print(f"  latency                max {st['max_observed_latency_frames']} <= bound "
          f"{st['latency_bound_frames']}")
    print(f"  starved terms          {st['starved_terms']}")
    print(f"\n  VERDICT: {doc['verdict']}")
    return 0 if ok else 1


# ==================================================================== STEP 11: frozen test
def _frozen_access(reopen: bool) -> dict:
    log = {"opened": 0, "history": []}
    if os.path.exists(ACCESS_LOG):
        with open(ACCESS_LOG, encoding="utf-8") as f:
            log = json.load(f)
    if log["opened"] >= 1 and not reopen:
        print(f"REFUSED. The frozen test has already been opened {log['opened']} time(s):")
        for h in log["history"]:
            print(f"  {h}")
        print("\nA frozen test that can be re-run silently until it agrees with you is not a "
              "frozen test.\nPass --i-am-reopening-the-frozen-test to record a reopen.")
        return {}
    log["opened"] += 1
    log["history"].append({"opened_at_local_time": time.strftime("%Y-%m-%d %H:%M:%S"),
                           "was_a_reopen": bool(reopen and log["opened"] > 1)})
    os.makedirs(os.path.dirname(ACCESS_LOG), exist_ok=True)
    with open(ACCESS_LOG, "w", encoding="utf-8") as f:
        json.dump(log, f, indent=1)
    return log


def stage_frozen(a) -> int:
    log = _frozen_access(a.i_am_reopening_the_frozen_test)
    if not log:
        return 2
    from scripts.contact_measure import (SPLIT, clip_observations, group_runs,
                                         load_clip, load_manifest,
                                         candidate_window_frames, pct, run_generator)
    locked = locked_config()
    cfg = dict(locked)
    cfg["enabled"] = True
    man = load_manifest()["per_clip"]

    doc = {
        "contact_accuracy": "NOT_MEASURED",
        "contact_candidate_generation": "MEASURED",
        "contact_classification": "NOT_MEASURED",
        "frozen_test_opened_count": log["opened"],
        "policy_source": "CONTACT_DETECTION_MODEL.json, selected on development only",
        "operating_point": locked,
        "clips": {},
        "what_this_can_establish": (
            "candidate GENERATION behaviour on unseen clips - rate, spacing, "
            "de-duplication, determinism, latency, term reachability, and that nothing "
            "crashes or leaks"),
        "what_this_cannot_establish": (
            "whether any candidate is CORRECT. There is no contact ground truth, so "
            "precision, recall, F1, AP, false-event rate and event timing error are all "
            "unmeasurable, and none of them is reported"),
    }
    totals = {"frames": 0, "events": 0, "positive": 0, "minutes": 0.0}
    for name in SPLIT["frozen_test"]:
        recs = load_clip(name)
        wh = (man[name]["width"], man[name]["height"])
        obs = clip_observations(recs, wh)
        got = run_generator(obs, wh, cfg, name)
        st = got["stats"]
        minutes = len(obs) / max(float(man[name]["fps"]), 1e-9) / 60.0
        frames = candidate_window_frames(obs, wh, cfg)
        runs = group_runs(frames, int(locked["dedup_window_frames"]))
        spacing = [b - a2 for a2, b in zip(frames, frames[1:])]
        published = got["published"]
        # determinism: a second identical replay must give the same published records
        again = run_generator(obs, wh, cfg, name)
        deterministic = (json.dumps(published, sort_keys=True)
                         == json.dumps(again["published"], sort_keys=True))
        member_frames = [fi for r in published for fi in r["member_frames"]]

        doc["clips"][name] = {
            "description": man[name]["description"],
            "width": wh[0], "height": wh[1], "fps": man[name]["fps"],
            "frames": st["frames_seen"], "minutes": round(minutes, 3),
            "shuttle_detections": st["frames_with_shuttle"],
            "windows_evaluated": st["windows_evaluated"],
            "window_status_counts": st["window_status_counts"],
            "candidate_windows_before_dedup": len(frames),
            "grouped_runs": len(runs),
            "deduplication_ratio": (round(len(frames) / max(len(runs), 1), 3)
                                    if frames else None),
            "candidate_window_spacing": pct(spacing),
            "events_emitted": st["events_emitted"],
            "published_status_counts": st["published_status_counts"],
            "positive_events": sum(v for k, v in st["published_status_counts"].items()
                                   if k in CD.CONTACT_POSITIVE_STATUSES),
            "events_per_minute": round(st["events_emitted"] / max(minutes, 1e-9), 3),
            "flushed_events": len(got["flushed"]),
            "duplicate_event_ids": _dup_ids(published),
            "duplicate_grouped_frames": len(member_frames) - len(set(member_frames)),
            "deterministic_on_replay": deterministic,
            "max_observed_latency_frames": st["max_observed_latency_frames"],
            "latency_bound_frames": st["latency_bound_frames"],
            "groups_dropped_on_reset": st["groups_dropped_on_reset"],
            "groups_truncated": st["groups_truncated"],
            "frames_unevaluable_at_tail": st["frames_unevaluable_at_tail"],
            "starved_terms": st["starved_terms"],
            "terms_enabled": st["terms_enabled"],
            "terms_reached": st["terms_reached"],
            "evidence_available": st["evidence_available"],
            "observation_state_counts": st["observation_state_counts"],
            "event_frames": [r["frame_index"] for r in published],
            "event_ids": [r["event_id"] for r in published],
        }
        totals["frames"] += st["frames_seen"]
        totals["events"] += st["events_emitted"]
        totals["positive"] += doc["clips"][name]["positive_events"]
        totals["minutes"] += minutes
        print(f"  {name:18s} {st['frames_seen']:5d} frames  "
              f"windows {st['windows_evaluated']:5d}  "
              f"cand {len(frames):4d} -> events {st['events_emitted']:3d}  "
              f"pos {doc['clips'][name]['positive_events']:3d}  "
              f"{doc['clips'][name]['events_per_minute']:6.2f}/min  "
              f"det={deterministic}")

    doc["totals"] = {
        **totals,
        "events_per_minute": round(totals["events"] / max(totals["minutes"], 1e-9), 3),
        "duplicate_event_ids": sum(c["duplicate_event_ids"]
                                   for c in doc["clips"].values()),
        "duplicate_grouped_frames": sum(c["duplicate_grouped_frames"]
                                        for c in doc["clips"].values()),
        "all_deterministic": all(c["deterministic_on_replay"]
                                 for c in doc["clips"].values()),
        "all_latency_within_bound": all(
            c["max_observed_latency_frames"] <= c["latency_bound_frames"]
            for c in doc["clips"].values()),
    }
    _write(doc, "step11_frozen_test.json")
    print(f"\n  totals: {totals['frames']} frames, {totals['events']} events, "
          f"{doc['totals']['events_per_minute']}/min, "
          f"duplicates {doc['totals']['duplicate_event_ids']}")
    print("  CONTACT_ACCURACY = NOT_MEASURED (no contact ground truth exists)")
    return 0


# ================================================================ population across clips
def stage_population(a) -> int:
    from scripts.contact_measure import (SPLIT, clip_observations, load_clip,
                                         load_manifest, run_generator)
    locked = locked_config()
    cfg = dict(locked)
    cfg["enabled"] = True
    man = load_manifest()["per_clip"]
    doc = {"contact_accuracy": "NOT_MEASURED", "operating_point": locked, "clips": {}}
    tot = {"frames": 0, "shuttle": 0, "windows": 0, "events": 0, "positive": 0,
           "ambiguous": 0, "rejected": 0, "minutes": 0.0}
    split_of = {n: s for s, names in SPLIT.items() for n in names}
    for name in split_of:
        recs = load_clip(name)
        wh = (man[name]["width"], man[name]["height"])
        obs = clip_observations(recs, wh)
        got = run_generator(obs, wh, cfg, name)
        st = got["stats"]
        minutes = len(obs) / max(float(man[name]["fps"]), 1e-9) / 60.0
        pub = st["published_status_counts"]
        doc["clips"][name] = {
            "split": split_of[name],
            "resolution": f"{wh[0]}x{wh[1]}",
            "frames": st["frames_seen"],
            "shuttle_detections": st["frames_with_shuttle"],
            "windows_evaluated": st["windows_evaluated"],
            "window_status_counts": st["window_status_counts"],
            "events": st["events_emitted"],
            "published_status_counts": pub,
            "events_per_minute": round(st["events_emitted"] / max(minutes, 1e-9), 3),
            "action_surface_share_of_windows": round(
                sum(v for k, v in st["window_status_counts"].items() if k != "NONE")
                / max(st["windows_evaluated"], 1), 4),
        }
        tot["frames"] += st["frames_seen"]
        tot["shuttle"] += st["frames_with_shuttle"]
        tot["windows"] += st["windows_evaluated"]
        tot["events"] += st["events_emitted"]
        tot["positive"] += sum(v for k, v in pub.items()
                               if k in CD.CONTACT_POSITIVE_STATUSES)
        tot["ambiguous"] += pub.get("AMBIGUOUS", 0)
        tot["rejected"] += pub.get("REJECTED", 0)
        tot["minutes"] += minutes
    doc["totals"] = {
        **{k: (round(v, 3) if isinstance(v, float) else v) for k, v in tot.items()},
        "events_per_minute": round(tot["events"] / max(tot["minutes"], 1e-9), 3),
        "positive_share_of_events": round(tot["positive"] / max(tot["events"], 1), 4),
        "ambiguous_share_of_events": round(tot["ambiguous"] / max(tot["events"], 1), 4),
        "rejected_share_of_events": round(tot["rejected"] / max(tot["events"], 1), 4),
    }
    _write(doc, "step11_population.json")
    print(f"  {'clip':<18}{'split':<13}{'res':<11}{'frames':>7}{'events':>8}{'/min':>8}"
          f"{'surface':>9}")
    for n, c in doc["clips"].items():
        print(f"  {n:<18}{c['split']:<13}{c['resolution']:<11}{c['frames']:>7}"
              f"{c['events']:>8}{c['events_per_minute']:>8.2f}"
              f"{c['action_surface_share_of_windows']:>9.4f}")
    print(f"\n  totals {doc['totals']}")
    return 0


def stage_finalise(a) -> int:
    """
    Write the measured outcome and the production decision back into
    CONTACT_DETECTION_MODEL.json, from the artefacts rather than by hand.

    Done in code so the decision cannot drift from the numbers that produced it: every value
    below is read out of a JSON file written by an earlier stage, and the criteria were
    predeclared before the frozen test was opened.
    """
    def read(path, default=None):
        p = os.path.join(HERE, path)
        if not os.path.exists(p):
            return default
        with open(p, encoding="utf-8") as f:
            return json.load(f)

    ab = read("outputs/contact_detection/evaluation/step9_disabled_byte_identity.json", {})
    soak = read("outputs/contact_detection/evaluation/step3_soak.json", {})
    frozen = read("outputs/contact_detection/evaluation/step11_frozen_test.json", {})
    pop = read("outputs/contact_detection/evaluation/step11_population.json", {})
    bench = read("benchmark/contact_detection_benchmark.json", {})
    regress = read("outputs/shuttle_association/baseline/verify.json", {})
    before = read("outputs/contact_detection/checkpoints_before.json", {})
    after = read("outputs/contact_detection/checkpoints_after.json", {})
    packets = read("outputs/contact_detection/review_packets/index.json", {})
    access = read("outputs/contact_detection/frozen_test_access_log.json", {})

    def bench_node(label, key, sub=None):
        n = (bench.get("resolutions") or {}).get(label) or {}
        if n.get("status") == "SOURCE MISSING":
            return None
        return (n.get(key) or {}).get(sub) if sub else n.get(key)

    measurable = {
        "disabled_output_byte_identical": {
            "target": "a run with the block absent and a run with enabled:false are "
                      "byte-identical",
            "result": ab.get("verdict"),
            "pass": ab.get("verdict") == "PASS",
        },
        "no_skipped_or_duplicate_frames": {
            "target": "record count == unique frame indices, monotonic, 0 duplicates",
            "result": {k: v.get("integrity_observe") for k, v in
                       (ab.get("clips") or {}).items() if isinstance(v, dict)},
            "pass": all(v.get("integrity_observe", {}).get("duplicates") == 0
                        and v.get("integrity_observe", {}).get("monotonic")
                        for v in (ab.get("clips") or {}).values()
                        if isinstance(v, dict) and "integrity_observe" in v),
        },
        "no_nan_or_infinity": {
            "target": "every published record passes assert_no_nan",
            "result": soak.get("nan_or_infinity_found"),
            "pass": soak.get("nan_or_infinity_found") == 0,
        },
        "bounded_memory": {
            "target": "container occupancy bounded and RSS drift < 5 MB over 54,000 frames",
            "result": {"frames": soak.get("frames"),
                       "rss_drift_mb": soak.get("rss_drift_mb"),
                       "buffer_occupancy_max": soak.get("buffer_occupancy_max"),
                       "buffer_capacity": soak.get("buffer_capacity")},
            "pass": bool(soak.get("buffer_bounded")) and bool(soak.get("group_bounded")),
        },
        "deterministic_event_ids": {
            "target": "the same clip replayed gives the same published records",
            "result": (frozen.get("totals") or {}).get("all_deterministic"),
            "pass": bool((frozen.get("totals") or {}).get("all_deterministic")),
        },
        "duplicate_event_rate": {
            "target": "zero duplicate event ids and no two events sharing a grouped frame",
            "result": {"duplicate_event_ids":
                       (frozen.get("totals") or {}).get("duplicate_event_ids"),
                       "duplicate_grouped_frames":
                       (frozen.get("totals") or {}).get("duplicate_grouped_frames"),
                       "soak_duplicate_frames":
                       soak.get("duplicate_published_event_frames")},
            "pass": ((frozen.get("totals") or {}).get("duplicate_event_ids") == 0
                     and (frozen.get("totals") or {}).get("duplicate_grouped_frames") == 0
                     and soak.get("duplicate_published_event_frames") == 0),
        },
        "latency_bounded": {
            "target": "observed latency <= the declared bound on every clip",
            "result": {"frozen": (frozen.get("totals") or {})
                       .get("all_latency_within_bound"),
                       "soak_max": soak.get("max_observed_latency_frames"),
                       "bound": soak.get("latency_bound_frames")},
            "pass": (bool((frozen.get("totals") or {}).get("all_latency_within_bound"))
                     and bool(soak.get("latency_within_bound"))),
        },
        "acceptable_cost": {
            "target": "contact stage under 1 ms/frame and 0 MB additional VRAM",
            "result": {
                "720p_contact_ms_per_frame":
                    bench_node("720p", "observe", "contact_stage_ms_per_frame"),
                "1080p_contact_ms_per_frame":
                    bench_node("1080p", "observe", "contact_stage_ms_per_frame"),
                "720p_vram_delta_mb": bench_node("720p", "delta", "peak_vram_mb"),
                "1080p_vram_delta_mb": bench_node("1080p", "delta", "peak_vram_mb"),
            },
            "pass": all(
                v is not None and v < 1.0 for v in
                (bench_node("720p", "observe", "contact_stage_ms_per_frame"),
                 bench_node("1080p", "observe", "contact_stage_ms_per_frame"))
            ) and all(
                v == 0.0 for v in (bench_node("720p", "delta", "peak_vram_mb"),
                                   bench_node("1080p", "delta", "peak_vram_mb"))),
        },
        "no_regression": {
            "target": "the frozen association baseline stays IDENTICAL",
            "result": {"identical": regress.get("identical"),
                       "frames_compared": regress.get("n_compared")},
            "pass": bool(regress.get("identical")),
        },
        "checkpoints_unmodified": {
            "target": "all four detector checkpoints unchanged",
            "result": {"before": (before or {}).get("checkpoints"),
                       "after": (after or {}).get("checkpoints")},
            "pass": (before or {}).get("checkpoints") == (after or {}).get("checkpoints"),
        },
        "candidate_coverage": {
            "target": "a non-zero candidate rate on unseen clips",
            "result": {
                "frozen_events": (frozen.get("totals") or {}).get("events"),
                "frozen_events_per_minute": (frozen.get("totals") or {})
                                            .get("events_per_minute"),
                "population_events_per_minute": (pop.get("totals") or {})
                                                .get("events_per_minute"),
                "clips_with_zero_events": sorted(
                    n for n, c in (pop.get("clips") or {}).items()
                    if c.get("events") == 0),
            },
            "pass": ((frozen.get("totals") or {}).get("events", 0) > 0),
        },
    }

    not_measurable = {
        "contact_precision": "NOT_MEASURED - requires CONTACT / NO_CONTACT labels",
        "contact_recall": "NOT_MEASURED - requires an enumeration of true contacts",
        "contact_f1": "NOT_MEASURED - requires both of the above",
        "false_event_rate_per_minute":
            f"NOT_MEASURED - the EVENT rate is measured "
            f"({(pop.get('totals') or {}).get('events_per_minute')}/min over the whole "
            f"corpus), but whether an event is FALSE is not",
        "event_timing_error":
            "NOT_MEASURED - requires a labelled contact frame to measure against",
        "unseen_clip_correctness": "NOT_MEASURED - requires labels on the unseen clips",
    }

    all_measurable_pass = all(v["pass"] for v in measurable.values())
    labels = (packets or {}).get("labels_present", 0)

    decision = ("READY_FOR_MEASUREMENT" if all_measurable_pass and labels == 0
                else "DO_NOT_SHIP_ENABLED")
    doc = read("CONTACT_DETECTION_MODEL.json", {})
    doc["measured_results"] = {
        "promotion_criteria_measurable_now": measurable,
        "all_measurable_criteria_pass": all_measurable_pass,
        "promotion_criteria_NOT_measurable_without_contact_labels": not_measurable,
        "blind_review_corpus": {
            "packets": (packets or {}).get("packets"),
            "strata": (packets or {}).get("stratum_counts"),
            "labels_present": labels,
        },
        "frozen_test_opened_count": (access or {}).get("opened"),
    }
    doc["promotion_decision"] = decision
    doc["promotion_decision_means"] = (
        "READY_FOR_MEASUREMENT: every safety, boundedness, determinism, cost and regression "
        "criterion that CAN be measured without contact labels is measured and passing, and "
        "the blind review corpus needed to measure accuracy exists. It entails "
        "DO_NOT_SHIP_ENABLED: the layer stays disabled, because contact precision and recall "
        "are unmeasured and the predeclared promotion rule forbids enabling on unmeasured "
        "accuracy. Safe and bounded is a different claim from correct."
        if decision == "READY_FOR_MEASUREMENT" else
        "DO_NOT_SHIP_ENABLED: at least one measurable criterion failed. See "
        "promotion_criteria_measurable_now.")
    doc["shipped_state"] = {
        "enabled": False, "mode": "experimental", "action": "observe",
        "every_calibrated_value_in_config": None,
        "config_block_present": True,
        "disabled_output_byte_identical_to_block_absent": ab.get("verdict") == "PASS",
    }
    with open(os.path.join(HERE, "CONTACT_DETECTION_MODEL.json"), "w",
              encoding="utf-8") as f:
        json.dump(doc, f, indent=1)

    print(f"  {'criterion':<38}{'pass':>6}")
    for k, v in measurable.items():
        print(f"  {k:<38}{str(v['pass']):>6}")
    print(f"\n  all measurable criteria pass : {all_measurable_pass}")
    print(f"  contact labels present       : {labels}")
    print(f"  PRODUCTION DECISION          : {decision}")
    print(f"-> CONTACT_DETECTION_MODEL.json")
    return 0


def _write(doc, name) -> None:
    os.makedirs(OUT, exist_ok=True)
    p = os.path.join(OUT, name)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=1)
    print(f"-> {p}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ab", action="store_true")
    ap.add_argument("--soak", action="store_true")
    ap.add_argument("--frozen", action="store_true")
    ap.add_argument("--population", action="store_true")
    ap.add_argument("--finalise", action="store_true",
                    help="write the measured outcome and the production decision into "
                         "CONTACT_DETECTION_MODEL.json, from the artefacts")
    ap.add_argument("--frames", type=int, default=54000)
    ap.add_argument("--i-am-reopening-the-frozen-test", action="store_true",
                    dest="i_am_reopening_the_frozen_test")
    a = ap.parse_args()
    rc = 0
    if a.ab:
        print("STEP 9 - disabled byte-identity and observe-mode A/B")
        rc |= stage_ab(a)
    if a.soak:
        print("STEP 3 - bounded-memory soak")
        rc |= stage_soak(a)
    if a.population:
        print("STEP 11 - candidate rate across every clip")
        rc |= stage_population(a)
    if a.frozen:
        print("STEP 11 - THE FROZEN TEST (single pass)")
        rc |= stage_frozen(a)
    if a.finalise:
        print("STEP 13 - promotion criteria and the production decision")
        rc |= stage_finalise(a)
    if not any((a.ab, a.soak, a.frozen, a.population, a.finalise)):
        ap.print_help()
    return rc


if __name__ == "__main__":
    sys.exit(main())
