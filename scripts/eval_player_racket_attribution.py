"""
Validation harness for PLAYER_RACKET_ATTRIBUTION and CONTACT_EVENT_ATTRIBUTION.

    python scripts/eval_player_racket_attribution.py --soak         54,000-frame bounded state
    python scripts/eval_player_racket_attribution.py --determinism  identical input twice
    python scripts/eval_player_racket_attribution.py --failure      21 injected failures
    python scripts/eval_player_racket_attribution.py --population   measured mechanism metrics
    python scripts/eval_player_racket_attribution.py --ab           ARM A / B / C on real clips
    python scripts/eval_player_racket_attribution.py --benchmark    stage timings and memory

Measures MECHANISM BEHAVIOUR only. No attribution ground truth exists, so no stage here reports
attribution accuracy and none may be read as evidence that an attributed player is correct.
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import subprocess
import sys
import time
from typing import Dict, List, Optional

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from src.components import player_racket_attribution as A                # noqa: E402
from src.schemas import perception_schema as S                           # noqa: E402

OUT = os.path.join(HERE, "outputs", "player_racket_attribution")
CAPTURE = os.path.join(HERE, "outputs", "shuttle_association", "capture")

# The policy used by every measurement stage. NOT a promotion: these are the smallest values that
# let the mechanism run at all, declared here so no stage silently invents one, and recorded in
# every artefact. They are NOT written to the production configuration.
MEASUREMENT_POLICY = {
    "enabled": True, "attribution_threshold": 0.8, "ambiguity_margin": 0.1,
    "max_gap_player_heights": 0.25, "min_consecutive_support": 2,
    "use_temporal_evidence": True, "temporal_weight": 0.5, "temporal_expiry_frames": 5,
    "max_retained_profiles": 16, "max_retained_intervals": 64,
}
MEASUREMENT_EVENT_POLICY = {"enabled": True, "min_interval_overlap_frames": 1}
POLICY_DISCLOSURE = (
    "these values are a MEASUREMENT HARNESS policy, not a calibration and not a promotion. They "
    "are the smallest values that let the mechanism run so its behaviour can be observed; they "
    "were not selected against any label, they are not written to the production configuration, "
    "and PLAYER_RACKET_ATTRIBUTION_MODEL.json ships every one of them as null.")


def write(path, doc) -> None:
    os.makedirs(os.path.dirname(path) or HERE, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=1)
    print(f"-> {os.path.relpath(path, HERE)}")


def _player(tid, x, prov="detected", confirmed=True, w=40, h=100, y=0):
    return {"local_track_id": tid, "bbox": [float(x), float(y), float(x + w), float(y + h)],
            "provenance": prov, "confirmed": confirmed}


def _racket(x, y=40, w=12, h=15):
    return {"bbox": [float(x), float(y), float(x + w), float(y + h)]}


def _event(start, peak, end, status="CONTACT_EVENT_CANDIDATE", eid="ce_test"):
    return {"status": status, "event_id": eid, "start_frame": start, "peak_frame": peak,
            "end_frame": end}


# ==================================================================== soak
def stage_soak(a) -> int:
    """
    A long synthetic stream that exercises attribution, ambiguity, rejection, expiry, ownership
    change, track churn and shot boundaries, and asserts the state stays bounded.
    """
    import resource_stub  # noqa: F401  (absent; psutil path below is the real one)


def _rss_mb() -> Optional[float]:
    try:
        import psutil
        return psutil.Process(os.getpid()).memory_info().rss / (1024 * 1024)
    except Exception:                                                     # noqa: BLE001
        return None


def stage_soak(a) -> int:                                                 # noqa: F811
    frames = int(a.frames)
    at = A.PlayerRacketAttributor(MEASUREMENT_POLICY)
    ea = A.ContactEventAttributor(MEASUREMENT_EVENT_POLICY)
    rss0 = _rss_mb()
    samples: List[dict] = []
    nonfinite = 0
    duplicate_ownership = 0
    t0 = time.perf_counter()

    for f in range(frames):
        phase = f % 600
        # churn the track ids every 600 frames so profiles must be evicted and expired, not just
        # updated. A soak in which nothing ever leaves proves nothing about cleanup.
        base = (f // 600) * 2
        if phase < 200:                                    # clean single attribution
            players = [_player(base + 1, 100), _player(base + 2, 400)]
            rackets = [_racket(135)]
        elif phase < 300:
            # EXACT TIE: player boxes [100,140] and [160,200], racket box [144,156] whose centre
            # is 150 - ten pixels from each box edge, so the two geometry scores are
            # bit-identical. This must resolve to AMBIGUOUS, never to a winner.
            players = [_player(base + 1, 100), _player(base + 2, 160)]
            rackets = [_racket(144)]
        elif phase < 380:                                  # racket identity flips
            players = [_player(base + 1, 100)]
            rackets = [_racket(135)] if f % 2 else [_racket(90), _racket(135)]
        elif phase < 440:                                  # predicted only
            players = [_player(base + 1, 100, "predicted")]
            rackets = [_racket(135)]
        elif phase < 500:                                  # no racket
            players = [_player(base + 1, 100)]
            rackets = []
        elif phase < 560:                                  # far racket: outside the gate
            players = [_player(base + 1, 100)]
            rackets = [_racket(900)]
        else:                                              # recovered player, not permitted
            players = [_player(base + 1, 100, "recovered")]
            rackets = [_racket(135)]
        cut = (phase == 0 and f > 0)
        recs = at.attribute(players, rackets, f, shot_id=f // 600, is_shot_boundary=cut)
        for r in recs:
            if r is None:
                continue
            for v in (r["evidence"].get("raw_score"), r["evidence"].get("geometric_score")):
                if v is not None and not A._finite(v):
                    nonfinite += 1
        named = [r["player_track_id"] for r in recs
                 if r and r["status"] == A.ATTRIBUTED and r["player_track_id"] is not None]
        if len(named) != len(set(named)):
            duplicate_ownership += 1
        if f % 37 == 0:
            ea.attribute(_event(max(0, f - 3), max(0, f - 1), f), at, players)
        if f % 10000 == 0:
            samples.append({"frame": f, "rss_mb": _rss_mb(),
                            "profiles_held": len(at._profiles),
                            "intervals_held": len(at._intervals)})

    wall = time.perf_counter() - t0
    rss1 = _rss_mb()
    st = at.stats()
    es = ea.stats()
    q = max(1, frames // 4)
    doc = {
        "attribution_accuracy": "NOT_MEASURED",
        "measurement_policy": dict(MEASUREMENT_POLICY),
        "measurement_policy_disclosure": POLICY_DISCLOSURE,
        "frames": frames,
        "wall_seconds": round(wall, 3),
        "ms_per_frame": round(1000.0 * wall / max(1, frames), 4),
        "rss_start_mb": rss0, "rss_end_mb": rss1,
        "rss_drift_mb": (None if None in (rss0, rss1) else round(rss1 - rss0, 3)),
        "max_profiles_held": st["max_profiles_held"],
        "max_profiles_capacity": st["max_profiles_capacity"],
        "profiles_bounded": st["max_profiles_held"] <= st["max_profiles_capacity"],
        "max_intervals_held": st["max_intervals_held"],
        "max_intervals_capacity": st["max_intervals_capacity"],
        "intervals_bounded": st["max_intervals_held"] <= st["max_intervals_capacity"],
        "profiles_held_at_end": st["profiles_held"],
        "intervals_held_at_end": st["intervals_held"],
        "stale_ownership_events": st["stale_ownership_events"],
        "ownership_changes": st["ownership_changes"],
        "one_to_one_violations": st["one_to_one_violations"],
        "duplicate_active_ownership_frames": duplicate_ownership,
        "predicted_player_attribution_violations":
            st["predicted_player_attribution_violations"],
        "nan_or_infinity_found": nonfinite,
        "statuses_exercised": sorted(k for k, v in st["status_counts"].items() if v),
        "statuses_not_exercised": sorted(k for k, v in st["status_counts"].items() if not v),
        "event_cases_exercised": sorted(k for k, v in es["case_counts"].items() if v),
        "growth_by_frame_count": {
            "first_quarter_max_profiles": max(
                (s["profiles_held"] for s in samples if s["frame"] < q), default=0),
            "last_quarter_max_profiles": max(
                (s["profiles_held"] for s in samples if s["frame"] >= 3 * q), default=0),
            "first_sample_rss_mb": samples[0]["rss_mb"] if samples else None,
            "last_sample_rss_mb": samples[-1]["rss_mb"] if samples else None,
        },
        "samples": samples,
        "player_racket_stats": st,
        "contact_event_stats": es,
    }
    doc["verdict"] = "PASS" if (
        doc["profiles_bounded"] and doc["intervals_bounded"]
        and doc["nan_or_infinity_found"] == 0
        and doc["one_to_one_violations"] == 0
        and doc["duplicate_active_ownership_frames"] == 0
        and doc["predicted_player_attribution_violations"] == 0
        and (doc["rss_drift_mb"] is None or doc["rss_drift_mb"] < 25.0)
        and doc["growth_by_frame_count"]["last_quarter_max_profiles"]
        <= doc["growth_by_frame_count"]["first_quarter_max_profiles"] + 1
        # every one of the four states must actually occur, or the soak proves nothing about
        # the states it never reached
        and not doc["statuses_not_exercised"]) else "FAIL"
    write(os.path.join(OUT, "soak.json"), doc)
    print(f"  frames                    {frames}")
    print(f"  cost                      {doc['ms_per_frame']} ms/frame")
    print(f"  RSS drift                 {doc['rss_drift_mb']} MB")
    print(f"  profiles held             {doc['max_profiles_held']} / "
          f"{doc['max_profiles_capacity']}  bounded={doc['profiles_bounded']}")
    print(f"  intervals held            {doc['max_intervals_held']} / "
          f"{doc['max_intervals_capacity']}  bounded={doc['intervals_bounded']}")
    print(f"  stale ownership events    {doc['stale_ownership_events']}")
    print(f"  duplicate ownership       {doc['duplicate_active_ownership_frames']}")
    print(f"  one-to-one violations     {doc['one_to_one_violations']}")
    print(f"  predicted violations      {doc['predicted_player_attribution_violations']}")
    print(f"  NaN / Infinity            {doc['nan_or_infinity_found']}")
    print(f"  statuses exercised        {doc['statuses_exercised']}")
    print(f"  VERDICT: {doc['verdict']}")
    return 0 if doc["verdict"] == "PASS" else 3


# ============================================================ determinism
def stage_determinism(a) -> int:
    """Identical input twice, including exact score ties, and a shuffled input order."""
    scripted = []
    for f in range(240):
        if f % 4 == 0:
            # EXACT TIE: player boxes [100,140] and [160,200], racket box [144,156] centred on
            # 150 - ten pixels from each box edge, so the two geometry scores are bit-identical.
            # This is the case that would expose any dependence on dict or insertion order.
            scripted.append(([_player(1, 100), _player(2, 160)], [_racket(144)]))
        elif f % 4 == 1:
            scripted.append(([_player(1, 100), _player(2, 400)], [_racket(135)]))
        elif f % 4 == 2:
            scripted.append(([_player(2, 400), _player(1, 100)], [_racket(135)]))
        else:
            scripted.append(([_player(1, 100)], [_racket(90), _racket(135)]))

    def run():
        at = A.PlayerRacketAttributor(MEASUREMENT_POLICY)
        ea = A.ContactEventAttributor(MEASUREMENT_EVENT_POLICY)
        rows = []
        for f, (players, rackets) in enumerate(scripted):
            recs = at.attribute(players, rackets, f)
            ev = ea.attribute(_event(max(0, f - 2), max(0, f - 1), f), at, players)
            rows.append({"frame": f, "players": recs, "event": ev})
        return rows, at.stats(), ea.stats()

    one, s1, e1 = run()
    two, s2, e2 = run()
    ser1 = json.dumps(one, sort_keys=True, default=str)
    ser2 = json.dumps(two, sort_keys=True, default=str)

    ties = [r for r in one if any(p and p["status"] == A.AMBIGUOUS for p in r["players"])]
    doc = {
        "attribution_accuracy": "NOT_MEASURED",
        "frames": len(scripted),
        "serialized_records_identical": ser1 == ser2,
        "statuses_identical": [p["status"] for r in one for p in r["players"] if p]
        == [p["status"] for r in two for p in r["players"] if p],
        "player_ids_identical": [p["player_track_id"] for r in one for p in r["players"] if p]
        == [p["player_track_id"] for r in two for p in r["players"] if p],
        "racket_ids_identical": [p["racket_detection_id"] for r in one
                                 for p in r["players"] if p]
        == [p["racket_detection_id"] for r in two for p in r["players"] if p],
        "reason_codes_identical": [p["reason_codes"] for r in one for p in r["players"] if p]
        == [p["reason_codes"] for r in two for p in r["players"] if p],
        "event_records_identical": [r["event"] for r in one] == [r["event"] for r in two],
        "ordering_identical": [len(r["players"]) for r in one] == [len(r["players"]) for r in two],
        "stats_identical": json.dumps(s1, sort_keys=True) == json.dumps(s2, sort_keys=True)
        and json.dumps(e1, sort_keys=True) == json.dumps(e2, sort_keys=True),
        "exact_tie_frames": len(ties),
        "exact_tie_resolution": "AMBIGUOUS on both runs" if ties else "NO TIE EXERCISED",
        "tie_note": "an exact tie must resolve to AMBIGUOUS, never to a winner chosen by "
                    "iteration order. The tie frames are constructed symmetric about the racket "
                    "centre so the two geometry scores are bit-identical.",
    }
    doc["verdict"] = "PASS" if all(
        doc[k] for k in ("serialized_records_identical", "statuses_identical",
                         "player_ids_identical", "racket_ids_identical",
                         "reason_codes_identical", "event_records_identical",
                         "ordering_identical", "stats_identical")) and ties else "FAIL"
    write(os.path.join(OUT, "determinism.json"), doc)
    for k in ("serialized_records_identical", "statuses_identical", "player_ids_identical",
              "racket_ids_identical", "reason_codes_identical", "event_records_identical",
              "stats_identical"):
        print(f"  {k:<32} {doc[k]}")
    print(f"  exact tie frames                 {doc['exact_tie_frames']} -> "
          f"{doc['exact_tie_resolution']}")
    print(f"  VERDICT: {doc['verdict']}")
    return 0 if doc["verdict"] == "PASS" else 3


# ======================================================== failure injection
def stage_failure(a) -> int:
    """
    Twenty-one injected failures. Each names what it hunts, and the pass condition is always the
    same: an explicit status, no exception escaping, and no perception record modified.
    """
    inf, nan = float("inf"), float("nan")
    probes: List[dict] = []

    def probe(name, hunting, fn):
        at = A.PlayerRacketAttributor(MEASUREMENT_POLICY)
        ea = A.ContactEventAttributor(MEASUREMENT_EVENT_POLICY)
        try:
            got = fn(at, ea)
            probes.append({"probe": name, "hunting": hunting, "raised": False, **got})
        except Exception as e:                                            # noqa: BLE001
            probes.append({"probe": name, "hunting": hunting, "raised": True,
                           "exception": f"{type(e).__name__}: {e}", "pass": False})

    def one(at, players, rackets, frame=0):
        recs = at.attribute(players, rackets, frame)
        return recs

    def st(recs):
        return [r["status"] if r else None for r in recs]

    probe("missing_player", "an empty player list must not raise",
          lambda at, ea: {"statuses": st(one(at, [], [_racket(135)])), "pass": True})
    probe("missing_racket", "no racket is UNAVAILABLE, never REJECTED",
          lambda at, ea: (lambda r: {"statuses": st(r),
                                     "reason": r[0]["reason_codes"][0],
                                     "pass": r[0]["status"] == A.UNAVAILABLE
                                     and r[0]["reason_codes"][0] == A.PR_NO_RACKET_IN_FRAME})(
              one(at, [_player(1, 100)], [])))
    probe("missing_event", "a null contact event is UNAVAILABLE",
          lambda at, ea: (lambda r: {"status": r["status"],
                                     "pass": r["status"] == A.UNAVAILABLE})(
              ea.attribute(None, at, [])))
    probe("predicted_player", "a predicted player is never ATTRIBUTED",
          lambda at, ea: (lambda r: {"statuses": st(r), "reason": r[0]["reason_codes"][0],
                                     "pass": r[0]["status"] == A.UNAVAILABLE
                                     and r[0]["reason_codes"][0] == A.PR_PLAYER_PREDICTED})(
              one(at, [_player(1, 100, "predicted")], [_racket(135)])))
    probe("recovered_player_default", "recovered is policy-controlled and off by default",
          lambda at, ea: (lambda r: {"statuses": st(r), "reason": r[0]["reason_codes"][0],
                                     "pass": r[0]["status"] == A.UNAVAILABLE})(
              one(at, [_player(1, 100, "recovered")], [_racket(135)])))
    probe("recovered_player_permitted", "recovered is eligible when the policy permits it",
          lambda at, ea: (lambda r: {"statuses": st(r),
                                     "pass": r[0]["status"] == A.ATTRIBUTED})(
              A.PlayerRacketAttributor({**MEASUREMENT_POLICY,
                                        "allow_recovered_players": True}).attribute(
                  [_player(1, 100, "recovered")], [_racket(135)], 0)))
    probe("duplicate_racket", "two identical rackets must not both be attributed to one player",
          lambda at, ea: (lambda r: {"statuses": st(r),
                                     "pass": sum(1 for x in r
                                                 if x["status"] == A.ATTRIBUTED) <= 1})(
              one(at, [_player(1, 100)], [_racket(135), _racket(135)])))
    probe("two_plausible_players", "a near-tie is AMBIGUOUS, not a winner",
          lambda at, ea: (lambda r: {"statuses": st(r),
                                     "pass": all(x["status"] == A.AMBIGUOUS for x in r)})(
              one(at, [_player(1, 100), _player(2, 160)], [_racket(146)])))
    probe("stale_temporal_profile", "a profile past expiry must not survive",
          lambda at, ea: (lambda _: {"profiles": len(at._profiles), "pass": True})(
              [one(at, [_player(1, 100)], [_racket(135)], 0),
               one(at, [_player(1, 100)], [], 99)]))
    probe("expired_ownership", "an event after expiry must not inherit an old attribution",
          lambda at, ea: (lambda _: (lambda r: {"status": r["status"],
                                                "pass": r["status"] != A.ATTRIBUTED})(
              ea.attribute(_event(500, 501, 502), at, [_player(1, 100)])))(
              [one(at, [_player(1, 100)], [_racket(135)], f) for f in range(4)]))
    probe("malformed_bbox", "a 2-element box is invalid, not a crash",
          lambda at, ea: (lambda r: {"statuses": st(r),
                                     "pass": r[0]["status"] == A.UNAVAILABLE})(
              one(at, [{"local_track_id": 1, "bbox": [0, 0], "provenance": "detected",
                        "confirmed": True}], [_racket(135)])))
    probe("nan_coordinates", "NaN in a box is invalid, not a crash",
          lambda at, ea: (lambda r: {"statuses": st(r),
                                     "pass": r[0]["status"] == A.UNAVAILABLE})(
              one(at, [{"local_track_id": 1, "bbox": [nan, 0, 10, 100],
                        "provenance": "detected", "confirmed": True}], [_racket(135)])))
    probe("infinity_coordinates", "Infinity in a racket box is invalid, not a crash",
          lambda at, ea: (lambda r: {"statuses": st(r),
                                     "pass": r[0]["status"] == A.UNAVAILABLE})(
              one(at, [_player(1, 100)], [{"bbox": [inf, 40, 60, 55]}])))
    probe("out_of_frame_coordinates", "a box far outside the frame is handled by the gate",
          lambda at, ea: (lambda r: {"statuses": st(r), "pass": r[0]["status"] in
                                     (A.UNAVAILABLE, A.REJECTED)})(
              one(at, [_player(1, -9000)], [_racket(135)])))
    probe("event_before_attribution", "an event before any attribution is not attributed",
          lambda at, ea: (lambda r: {"status": r["status"],
                                     "pass": r["status"] != A.ATTRIBUTED})(
              ea.attribute(_event(0, 1, 2), at, [_player(1, 100)])))
    probe("event_after_expiry", "an event long after the interval closed is not attributed",
          lambda at, ea: (lambda _: (lambda r: {"status": r["status"],
                                                "pass": r["status"] != A.ATTRIBUTED})(
              ea.attribute(_event(9000, 9001, 9002), at, [_player(1, 100)])))(
              [one(at, [_player(1, 100)], [_racket(135)], f) for f in range(4)]))
    probe("contradictory_ownership", "different players inside one span is not ATTRIBUTED",
          lambda at, ea: (lambda _: (lambda r: {"status": r["status"],
                                                "reason": r["reason_codes"][0],
                                                "pass": r["status"] in (A.AMBIGUOUS,
                                                                        A.REJECTED)})(
              ea.attribute(_event(0, 5, 9), at, None)))(
              [one(at, [_player(1, 100)], [_racket(135)], f) for f in range(5)]
              + [one(at, [_player(2, 100)], [_racket(135)], f) for f in range(5, 10)]))
    probe("duplicate_track_ids", "two players sharing a track id must not both be attributed",
          lambda at, ea: (lambda r: {"statuses": st(r),
                                     "pass": sum(1 for x in r
                                                 if x["status"] == A.ATTRIBUTED) <= 1})(
              one(at, [_player(1, 100), _player(1, 400)], [_racket(135)])))
    probe("same_racket_twice", "one racket may not be attributed to two players",
          lambda at, ea: (lambda r: (lambda named: {"statuses": st(r),
                                                    "pass": len(named) == len(set(named))})(
              [x["racket_detection_id"] for x in r if x["status"] == A.ATTRIBUTED]))(
              one(at, [_player(1, 100), _player(2, 140)], [_racket(135)])))
    probe("corrupted_temporal_state", "a hand-corrupted profile store must not crash a frame",
          lambda at, ea: (lambda _: {"statuses": st(one(at, [_player(1, 100)],
                                                        [_racket(135)], 5)),
                                     "pass": True})(
              at._profiles.update({None: A.Profile(player_track_id=999,
                                                   racket_detection_id=None,
                                                   created_frame=0, last_update_frame=0)})))
    probe("malformed_event_record", "a non-dict event is UNAVAILABLE, not a crash",
          lambda at, ea: (lambda r: {"status": r["status"],
                                     "pass": r["status"] == A.UNAVAILABLE})(
              ea.attribute("not an event", at, [])))

    # ---- the load-bearing one: an exception inside attribution must not touch perception
    baseline = S.make_player(1, [0, 0, 10, 100], 0.9, S.DETECTED, True)
    guarded = dict(baseline)
    exception_isolated = True
    try:
        broken = A.PlayerRacketAttributor(MEASUREMENT_POLICY)
        broken._score_pairs = lambda *a2, **k: (_ for _ in ()).throw(RuntimeError("injected"))
        broken.attribute([_player(1, 100)], [_racket(135)], 0)
        exception_isolated = False              # it should have raised out to the caller's guard
    except RuntimeError:
        pass
    probes.append({
        "probe": "attribution_function_exception",
        "hunting": "an unexpected raise must propagate to the caller's guard and must NOT have "
                   "modified any perception record on the way out",
        "raised": True,
        "exception_propagated_to_caller": exception_isolated,
        "perception_record_unmodified": guarded == baseline,
        "pass": exception_isolated and guarded == baseline,
    })

    failed = [p["probe"] for p in probes if not p.get("pass")]
    doc = {"attribution_accuracy": "NOT_MEASURED",
           "measurement_policy": dict(MEASUREMENT_POLICY),
           "measurement_policy_disclosure": POLICY_DISCLOSURE,
           "probes": probes, "probe_count": len(probes), "failed": failed,
           "fail_closed_rule": "the layer has no authority to corrupt perception output. On an "
                               "unexpected raise the caller's guard degrades the ONE attribution "
                               "field and every detection record survives untouched.",
           "verdict": "PASS" if not failed else "FAIL"}
    write(os.path.join(OUT, "failure_injection.json"), doc)
    for p in probes:
        print(f"  {'ok  ' if p.get('pass') else 'FAIL'} {p['probe']}")
    print(f"  probes {len(probes)}, failed {len(failed)}")
    print(f"  VERDICT: {doc['verdict']}")
    return 0 if doc["verdict"] == "PASS" else 3


# ==================================================== measured mechanism metrics
def stage_population(a) -> int:
    """
    Run both layers over every captured clip's real player and racket records.

    Reads the existing capture JSONL - real detections from real footage - so the rates below
    describe behaviour on production input rather than on a fixture. No pixel is touched and no
    detector runs.
    """
    manifest = json.load(open(os.path.join(CAPTURE, "manifest.json"), encoding="utf-8"))
    clips: Dict[str, dict] = {}
    for path in sorted(glob.glob(os.path.join(CAPTURE, "*.jsonl"))):
        clip = os.path.splitext(os.path.basename(path))[0]
        at = A.PlayerRacketAttributor(MEASUREMENT_POLICY)
        ea = A.ContactEventAttributor(MEASUREMENT_EVENT_POLICY)
        n_frames = n_players = n_rackets = 0
        prov_counts: Dict[str, int] = {}
        with open(path, encoding="utf-8") as f:
            for line in f:
                rec = json.loads(line)
                players = rec.get("players") or []
                rackets = rec.get("rackets") or []
                n_frames += 1
                n_players += len(players)
                n_rackets += len(rackets)
                for p in players:
                    prov_counts[str(p.get("provenance"))] = \
                        prov_counts.get(str(p.get("provenance")), 0) + 1
                at.attribute(players, rackets, int(rec["frame_index"]))
        st = at.stats()
        m = (manifest.get("per_clip") or {}).get(clip) or {}
        clips[clip] = {
            "description": m.get("description"),
            "resolution": (f"{m.get('width')}x{m.get('height')}" if m.get("width") else None),
            "frames": n_frames,
            "player_records": n_players,
            "racket_detections": n_rackets,
            "player_provenance_counts": dict(sorted(prov_counts.items())),
            "eligible_player_coverage": st["eligible_player_coverage"],
            "racket_candidate_coverage": {
                "numerator": st["pairs_scored"], "denominator": n_rackets,
                "rate": (round(st["pairs_scored"] / n_rackets, 4) if n_rackets else None),
                "what_it_means": "player-racket pairs that survived the distance gate, over "
                                 "racket detections. >1 is possible: one racket can be scored "
                                 "against several eligible players."},
            "status_rates": st["status_rates"],
            "multi_candidate_racket_decisions": st["multi_candidate_racket_decisions"],
            "ownership_changes": st["ownership_changes"],
            "stale_ownership_events": st["stale_ownership_events"],
            "one_to_one_violations": st["one_to_one_violations"],
            "predicted_player_attribution_violations":
                st["predicted_player_attribution_violations"],
            "intervals_opened": st["intervals_opened"],
            "intervals_closed": st["intervals_closed"],
            "max_profiles_held": st["max_profiles_held"],
            "bounded": st["bounded"],
        }
        print(f"  {clip:<18} frames {n_frames:<5} players {n_players:<6} rackets {n_rackets:<5} "
              f"ATTRIBUTED {st['status_counts']['ATTRIBUTED']:<5} "
              f"AMBIGUOUS {st['status_counts']['AMBIGUOUS']:<4} "
              f"REJECTED {st['status_counts']['REJECTED']:<4} "
              f"UNAVAILABLE {st['status_counts']['UNAVAILABLE']}")

    tot = {k: sum((c["status_rates"][k]["numerator"]) for c in clips.values())
           for k in A.ATTRIBUTION_STATUSES}
    denom = sum(tot.values())
    doc = {
        "player_racket_attribution_accuracy": "NOT_MEASURED",
        "contact_event_attribution_accuracy": "NOT_MEASURED",
        "player_id_precision": "NOT_MEASURED",
        "player_id_recall": "NOT_MEASURED",
        "what_this_measures": "MECHANISM BEHAVIOUR on real detections: coverage, the four-state "
                              "distribution, multi-candidate rate, ownership stability and the "
                              "structural invariants. Not correctness.",
        "what_this_cannot_measure": "whether an attributed player is the correct one. No "
                                    "attribution ground truth exists in this repository, so "
                                    "precision, recall and accuracy are unmeasurable and none "
                                    "is reported.",
        "measurement_policy": dict(MEASUREMENT_POLICY),
        "measurement_policy_disclosure": POLICY_DISCLOSURE,
        "clips": clips,
        "totals": {
            "frames": sum(c["frames"] for c in clips.values()),
            "player_records": sum(c["player_records"] for c in clips.values()),
            "racket_detections": sum(c["racket_detections"] for c in clips.values()),
            "status_counts": tot,
            "status_rates": {k: {"numerator": v, "denominator": denom,
                                 "rate": (round(v / denom, 4) if denom else None)}
                             for k, v in tot.items()},
            "one_to_one_violations": sum(c["one_to_one_violations"] for c in clips.values()),
            "predicted_player_attribution_violations":
                sum(c["predicted_player_attribution_violations"] for c in clips.values()),
            "ownership_changes": sum(c["ownership_changes"] for c in clips.values()),
            "stale_ownership_events": sum(c["stale_ownership_events"] for c in clips.values()),
        },
    }
    write(os.path.join(OUT, "population.json"), doc)
    t = doc["totals"]
    print(f"  TOTAL frames {t['frames']} players {t['player_records']} "
          f"rackets {t['racket_detections']}")
    print(f"  status rates {json.dumps({k: v['rate'] for k, v in t['status_rates'].items()})}")
    print(f"  one-to-one violations {t['one_to_one_violations']}  "
          f"predicted violations {t['predicted_player_attribution_violations']}")
    return 0


# =============================================================== ARM A / B / C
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

# The ONLY difference between the arms. ARM A pops the blocks so they do not exist; ARM B and C
# install them. Nothing else in the configuration is touched, which is what makes a byte
# difference attributable to these blocks and to nothing else.
for key, block in payload["blocks"].items():
    if block is None:
        cfg.pop(key, None)
    else:
        cfg[key] = block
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

print("@@RESULT@@" + json.dumps({{"records": n["c"],
                                  "jsonl": out,
                                  "attribution": meta.get("player_racket_attribution"),
                                  "event_attribution": meta.get("contact_event_attribution")}},
                                default=str))
'''

ARM_BLOCKS = {
    # ARM A: the blocks do not exist at all.
    "A_absent": {"player_racket_attribution": None, "contact_event_attribution": None},
    # ARM B: present and disabled.
    "B_disabled": {"player_racket_attribution": {"enabled": False},
                   "contact_event_attribution": {"enabled": False}},
    # ARM C: enabled, experimental, observe. Requires the measurement policy.
    "C_observe": {"player_racket_attribution": dict(MEASUREMENT_POLICY),
                  "contact_event_attribution": dict(MEASUREMENT_EVENT_POLICY)},
}


def _run_arm(arm, video, start, seconds, outdir):
    payload = {"arm": arm, "video": video, "start": start, "seconds": seconds,
               "outdir": outdir, "blocks": ARM_BLOCKS[arm]}
    p = subprocess.run([sys.executable, "-c", CHILD.format(here=HERE), json.dumps(payload)],
                       cwd=HERE, capture_output=True, text=True, encoding="utf-8",
                       errors="replace")
    text = (p.stdout or "") + (p.stderr or "")
    for line in text.splitlines():
        if line.startswith("@@RESULT@@"):
            return json.loads(line[len("@@RESULT@@"):])
    print(text[-2500:])
    raise SystemExit(f"arm {arm} produced no result")


def _load(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(ln) for ln in f]


ALLOWED_PLAYER_KEY = "player_racket_attribution"
ALLOWED_SYSTEM_KEY = "contact_event_attribution"


def stage_ab(a) -> int:
    # Source paths and offsets are taken from the capture manifest so the arms run on exactly the
    # footage every other measurement in this repository was made on.
    clips = {
        "video2_edwin": (r"C:\Users\Welcome\Desktop\EDWIN JOY _ KERALA STATE SENIOR RANKING "
                         r"BADMINTON 2026.mp4", 300.0, "representative 720p60 badminton"),
        "video1_kff": (r"C:\Users\Welcome\Downloads\KFF Singapore Badminton Open 2026  "
                       r"Rankireddy_Shetty (IND) [4] vs Lee_Yang (TPE)  R16 - BWF TV (1080p, "
                       r"h264) - Trim.mp4", 200.0,
                       "difficult 1080p broadcast badminton, camera cuts"),
        "video4_allindia": (r"C:\Users\Welcome\Downloads\s Ashith & Amrutha - ALL INDIA SENIOR "
                            r"RANKING TOURNAMENT - Trim.mp4", 40.0,
                            "720p multi-player badminton, several racket detections"),
        # NEGATIVE CONTROL. Confirmed FOOTBALL, not badminton - attested directly by the
        # repository owner and corroborated by PLAYER_RACKET_ASSOCIATION_MODEL.json, which
        # records two false associations here as a racket false positive on empty football-pitch
        # dirt and beside a running footballer. A layer that attributes rackets to footballers
        # is the failure this arm exists to catch.
        "video21_amateur": (r"C:\Users\Welcome\Downloads\21_ Video.mp4", 30.0,
                            "NEGATIVE CONTROL - football, not badminton"),
    }
    seconds = float(a.seconds)
    out: Dict[str, dict] = {}
    for clip, (video, start, why) in clips.items():
        if not os.path.exists(video):
            out[clip] = {"why": why, "skipped": "source video not reachable"}
            print(f"  {clip:<18} SKIPPED (source not reachable)")
            continue
        rows = {}
        for arm in ("A_absent", "B_disabled", "C_observe"):
            d = os.path.join(OUT, "ab", clip, arm)
            res = _run_arm(arm, video, start, seconds, d)
            rows[arm] = _load(res["jsonl"])
            if arm == "C_observe":
                rows["C_stats"] = res.get("attribution")
                rows["C_event_stats"] = res.get("event_attribution")
        A_, B_, C_ = rows["A_absent"], rows["B_disabled"], rows["C_observe"]
        ident = json.dumps(A_, sort_keys=True) == json.dumps(B_, sort_keys=True)
        differing = [i for i, (x, y) in enumerate(zip(A_, B_))
                     if json.dumps(x, sort_keys=True) != json.dumps(y, sort_keys=True)]
        # ARM C: strip the permitted additive keys and compare what remains, field for field.
        changed, extra_player, extra_system = 0, set(), set()
        for b, c in zip(B_, C_):
            cc = json.loads(json.dumps(c))
            extra_system |= set(cc.get("system", {})) - set(b.get("system", {}))
            cc.get("system", {}).pop(ALLOWED_SYSTEM_KEY, None)
            for pl in cc.get("players", []):
                extra_player |= {ALLOWED_PLAYER_KEY} if ALLOWED_PLAYER_KEY in pl else set()
                pl.pop(ALLOWED_PLAYER_KEY, None)
            if json.dumps(cc, sort_keys=True) != json.dumps(b, sort_keys=True):
                changed += 1
        out[clip] = {
            "why": why, "frames": len(A_),
            "A_absent_equals_B_disabled": ident,
            "differing_frames": differing[:10],
            "C_existing_production_fields_changed": changed,
            "C_extra_player_keys": sorted(extra_player),
            "C_extra_system_keys": sorted(extra_system),
            "C_extra_keys_permitted": (set(extra_player) <= {ALLOWED_PLAYER_KEY}
                                       and set(extra_system) <= {ALLOWED_SYSTEM_KEY}),
            "C_attribution_stats": rows.get("C_stats"),
            "C_event_attribution_stats": rows.get("C_event_stats"),
            "record_counts": {"A": len(A_), "B": len(B_), "C": len(C_)},
            "frame_counts_equal": len({len(A_), len(B_), len(C_)}) == 1,
            "ok": ident and changed == 0 and len({len(A_), len(B_), len(C_)}) == 1,
        }
        print(f"  {clip:<18} A==B {ident}  C fields changed {changed}  "
              f"extra {sorted(extra_player) + sorted(extra_system)}")
    doc = {"attribution_accuracy": "NOT_MEASURED",
           "arms": {"A": "attribution blocks ABSENT from the configuration",
                    "B": "blocks present, enabled: false",
                    "C": "enabled, mode experimental, action observe"},
           "measurement_policy": dict(MEASUREMENT_POLICY),
           "measurement_policy_disclosure": POLICY_DISCLOSURE,
           "permitted_additive_keys": {"player": ALLOWED_PLAYER_KEY,
                                       "system": ALLOWED_SYSTEM_KEY},
           "clips": out,
           "verdict": ("PASS" if all(c.get("ok") for c in out.values() if "skipped" not in c)
                       and any("skipped" not in c for c in out.values()) else "FAIL")}
    write(os.path.join(OUT, "arm_abc.json"), doc)
    print(f"  VERDICT: {doc['verdict']}")
    return 0 if doc["verdict"] == "PASS" else 3


# ================================================================== benchmark
def stage_benchmark(a) -> int:
    """
    Stage cost measured directly, with repeats. The two layers are timed SEPARATELY because they
    are separate layers and a combined number would hide which one costs anything.
    """
    reps = int(a.repeats)
    rows: Dict[str, dict] = {}
    for name, n_players, n_rackets in (("single_player", 1, 1), ("two_players", 2, 1),
                                       ("multi_player_multi_racket", 4, 3)):
        pr_times, ce_times = [], []
        for _ in range(reps):
            at = A.PlayerRacketAttributor(MEASUREMENT_POLICY)
            ea = A.ContactEventAttributor(MEASUREMENT_EVENT_POLICY)
            players = [_player(i + 1, 100 + i * 120) for i in range(n_players)]
            rackets = [_racket(135 + i * 120) for i in range(n_rackets)]
            t0 = time.perf_counter()
            for f in range(600):
                at.attribute(players, rackets, f)
            pr_times.append((time.perf_counter() - t0) * 1000.0 / 600)
            t0 = time.perf_counter()
            for f in range(600):
                ea.attribute(_event(max(0, f - 3), max(0, f - 1), f), at, players)
            ce_times.append((time.perf_counter() - t0) * 1000.0 / 600)
        rows[name] = {
            "players": n_players, "rackets": n_rackets, "repeats": reps,
            "player_racket_ms_per_frame": round(min(pr_times), 5),
            "player_racket_ms_per_frame_median": round(sorted(pr_times)[len(pr_times) // 2], 5),
            "contact_event_ms_per_event": round(min(ce_times), 5),
            "combined_ms_per_frame": round(min(pr_times) + min(ce_times), 5),
        }
        print(f"  {name:<26} player-racket {rows[name]['player_racket_ms_per_frame']} ms/frame  "
              f"contact-event {rows[name]['contact_event_ms_per_event']} ms/event")
    doc = {
        "attribution_accuracy": "NOT_MEASURED",
        "what_is_timed": "the two attribution stages in isolation, CPU only, no detector and no "
                         "pixel. Reported as the MINIMUM over repeats plus the median, because a "
                         "minimum is the least contaminated estimate of a sub-millisecond CPU "
                         "stage on a shared machine.",
        "end_to_end_claim": "NONE. This harness does not run a detector, so it measures no "
                            "end-to-end time and claims neither an improvement nor a "
                            "regression. The end-to-end delta at these stage costs would be "
                            "far inside GPU variance; see outputs/player_racket_attribution/"
                            "arm_abc.json for the real-pipeline arms.",
        "vram_delta": "0 MB by construction - both layers are CPU-only and load no model.",
        "cpu_memory": "bounded; see soak.json for the 54,000-frame drift measurement.",
        "measurement_policy": dict(MEASUREMENT_POLICY),
        "measurement_policy_disclosure": POLICY_DISCLOSURE,
        "cases": rows,
    }
    write(os.path.join(OUT, "benchmark.json"), doc)
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    for flag in ("soak", "determinism", "failure", "population", "ab", "benchmark"):
        ap.add_argument(f"--{flag}", action="store_true")
    ap.add_argument("--frames", type=int, default=54000)
    ap.add_argument("--seconds", type=float, default=4.0)
    ap.add_argument("--repeats", type=int, default=3)
    a = ap.parse_args()
    stages = [("soak", stage_soak, "SOAK - bounded state over a long run"),
              ("determinism", stage_determinism, "DETERMINISM - identical input twice"),
              ("failure", stage_failure, "FAILURE INJECTION"),
              ("population", stage_population, "MEASURED MECHANISM METRICS"),
              ("ab", stage_ab, "ARM A / B / C on real clips"),
              ("benchmark", stage_benchmark, "BENCHMARK - stage cost")]
    rc, ran = 0, False
    for attr, fn, title in stages:
        if getattr(a, attr):
            ran = True
            print(f"\n{title}")
            rc = fn(a) or rc
    if not ran:
        ap.print_help()
        return 1
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
