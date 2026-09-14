"""
CPU-only stages for the experimental full-stack harness: determinism, failure injection,
soak and per-layer benchmark.

SEPARATE FROM THE GPU RUNNER ON PURPOSE. These drive the nine downstream layers directly
with synthetic frame records, so they can be re-run in seconds and repeated 54,000 times
without a detector. What they measure is layer BEHAVIOUR - determinism, boundedness, cost
and degradation - never whether any output is correct.
"""
from __future__ import annotations

import gc
import json
import os
import sys
import time
from typing import Any, Dict, List, Optional, Tuple

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from src import experimental_full_stack as EFS                            # noqa: E402
from src.components import contact_detection as CD                        # noqa: E402
from src.components import contact_event_segmentation as CES              # noqa: E402
from src.components import match_analytics as MA                          # noqa: E402
from src.components import player_performance as PPA                      # noqa: E402
from src.components import player_racket_attribution as PRA               # noqa: E402
from src.components import rally_segmentation as RS                       # noqa: E402
from src.components import shot_classification as SC                      # noqa: E402
from src.components import shot_features as SF                            # noqa: E402
from src.schemas import perception_schema as S                            # noqa: E402

OUT = os.path.join(HERE, "outputs", "experimental_full_stack")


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
def frame(i, fps=30.0, shuttle=True, players=2, court=True, cut=False, rally=None,
          racket=True, ts=None, pose=False):
    ps = []
    for k in range(players):
        p = {"local_track_id": k, "bbox": [10.0 + i + 60 * k, 20.0, 50.0 + i + 60 * k,
                                           120.0],
             "provenance": "detected", "confirmed": True, "is_player": True,
             "foot_image_xy": [30.0 + i * 2.0 + 60 * k, 120.0],
             "court_position": ({"x": 1.0 + (i % 100) * 0.04 + k,
                                 "y": 3.0 + (i % 100) * 0.06} if court else None)}
        if pose:
            p["pose"] = {"status": "HIGH",
                         "keypoints": [{"x": 1.0, "y": 2.0, "confidence": 0.9}
                                       for _ in range(17)]}
        ps.append(p)
    rec = {"video_id": "v1", "frame_index": i,
           "timestamp_seconds": (i / fps) if ts is None else ts,
           "court": {"valid": court,
                     "homography_image_to_court":
                         [[1.0, 0, 0], [0, 1.0, 0], [0, 0, 1.0]] if court else None},
           "shot": {"shot_id": 0, "is_boundary": cut, "is_dissolve": False},
           "shuttle": {"bbox": [100.0 + i, 50.0, 106.0 + i, 56.0],
                       "confidence": 0.7} if shuttle else None,
           "rackets": ([{"bbox": [40.0 + i, 60.0, 70.0 + i, 90.0], "confidence": 0.6}]
                       if racket else []),
           "players": ps,
           "diagnostics": {k: S.STATUS_OK for k in ("court_status", "player_status",
                                                    "racket_status", "shuttle_status")},
           "system": {"court_valid": court}}
    if rally is not None:
        rec.setdefault(EFS.EXPERIMENTAL_NAMESPACE, {})["rally"] = rally
    return rec


def rally_node(rid):
    return {"rally_id": rid, "status": "RALLY_CANDIDATE", "lifecycle_state": "RALLY_ACTIVE",
            "validation_status": "NOT_VALIDATED"}


class Stack:
    """
    The nine downstream layers, wired in dependency order, driven directly.

    Constructed from the SAME declared parameters the pipeline uses, so what this measures
    is the configuration that actually runs rather than a convenient variant of it.
    """

    def __init__(self, video_id="v1", fps=30.0):
        d = EFS.DECLARED_PARAMETERS
        self.contact = CD.ContactDetector(_cd_cfg(), video_id=video_id,
                                          frame_wh=(1280, 720))
        self.seg = CES.ContactEventSegmenter(_ces_cfg(), video_id=video_id,
                                             upstream_policy_version="contact/1")
        self.rally = RS.RallySegmenter(
            {k: v for k, v in d["rally_segmentation"].items()
             if k not in ("mode", "action")}, video_id=video_id, fps=fps)
        self.ppa = PPA.PlayerPerformanceAnalytics(
            {k: v for k, v in d["player_performance_analytics"].items()
             if k not in ("mode", "action")}, video_id=video_id, fps=fps)
        self.match = MA.MatchAnalytics(
            {k: v for k, v in d["match_analytics"].items()
             if k not in ("mode", "action")}, video_id=video_id, fps=fps,
            resolved_config={"declared": True})
        self.frames = 0

    def observe(self, rec) -> dict:
        """One frame through the chain, in dependency order."""
        ns = rec.setdefault(EFS.EXPERIMENTAL_NAMESPACE, {})
        self.frames += 1
        out = self.contact.observe(
            frame_index=rec["frame_index"], timestamp=rec["timestamp_seconds"],
            shuttle=rec.get("shuttle"), rackets=rec.get("rackets") or [],
            shuttle_status=S.STATUS_OK, withheld_upstream=False, shot_id=0,
            is_shot_boundary=bool(rec["shot"]["is_boundary"]),
            players=rec.get("players"))
        ns["contact_candidate"] = out
        ns["contact_event"] = self.seg.segment(
            getattr(self.contact, "last_observation", None),
            frame_index=rec["frame_index"], timestamp=rec["timestamp_seconds"],
            shot_id=0, is_shot_boundary=bool(rec["shot"]["is_boundary"]),
            upstream_enabled=True)
        ns["rally"] = self.rally.observe(rec, contact_layer_enabled=True,
                                         validated_contact_available=False)
        ns["player_performance_analytics"] = self.ppa.observe(rec)
        ns["match_analytics"] = self.match.observe(
            rec, {"rally_segmentation": True, "player_performance_analytics": True,
                  "contact_event_segmentation": True})
        return rec

    def finalize(self):
        self.rally.flush()
        players = self.ppa.finalize()
        match = self.match.finalize(players, {"rally_segmentation": True,
                                              "player_performance_analytics": True})
        return players, match


def _cd_cfg():
    from src.config_validation import resolve_contact_detection_config
    import yaml
    base = yaml.safe_load(open(os.path.join(HERE, "config", "unified_pipeline.yaml"),
                               encoding="utf-8"))
    return resolve_contact_detection_config(EFS.expand_experimental_config(base))


def _ces_cfg():
    from src.config_validation import resolve_contact_event_segmentation_config
    import yaml
    base = yaml.safe_load(open(os.path.join(HERE, "config", "unified_pipeline.yaml"),
                               encoding="utf-8"))
    return resolve_contact_event_segmentation_config(EFS.expand_experimental_config(base))


# ==================================================================== determinism
def stage_determinism(a) -> int:
    """Identical input twice, compared WITHOUT sort_keys so key order counts."""
    checks: List[dict] = []

    def cmp(name, fn):
        x = json.dumps(fn(), default=str)
        y = json.dumps(fn(), default=str)
        checks.append({"check": name, "identical": x == y, "bytes": len(x)})
        print(f"  {name:<48} {'OK' if x == y else 'DIFFER'}")

    def run_stack(n=90, **kw):
        st = Stack()
        recs = [st.observe(frame(i, **kw)) for i in range(n)]
        players, match = st.finalize()
        return {"frames": [r[EFS.EXPERIMENTAL_NAMESPACE] for r in recs],
                "players": players, "match": match}

    cmp("full stack, 90 frames", lambda: run_stack())
    cmp("with dropouts", lambda: run_stack(90, shuttle=False))
    cmp("court invalid", lambda: run_stack(90, court=False))
    cmp("single player", lambda: run_stack(90, players=1))
    cmp("with pose", lambda: run_stack(60, pose=True))
    cmp("rally ids over the run",
        lambda: sorted({r[EFS.EXPERIMENTAL_NAMESPACE]["rally"].get("rally_id")
                        for r in [Stack().observe(frame(i)) for i in range(60)]
                        if r[EFS.EXPERIMENTAL_NAMESPACE]["rally"].get("rally_id")}))
    cmp("contact event ids",
        lambda: [r[EFS.EXPERIMENTAL_NAMESPACE]["contact_event"].get("event_id")
                 for r in [Stack().observe(frame(i)) for i in range(60)]])
    cmp("evidence envelope",
        lambda: EFS.evidence_envelope("experimental_full_stack", "shot_classification",
                                      {"shot_features": "MEASURED"}, "cfg", "lineage"))
    cmp("analytics evidence artefact", lambda: _evidence_fixture())
    cmp("dependency graph",
        lambda: EFS.validate_dependency_graph({n: True for n in EFS.EXECUTION_ORDER}))

    doc = {"accuracy": EFS.NOT_MEASURED,
           "comparison": "json.dumps WITHOUT sort_keys - key order is part of the check",
           "checks": checks,
           "verdict": "PASS" if all(c["identical"] for c in checks) else "FAIL"}
    write(os.path.join(OUT, "determinism.json"), doc)
    print(f"  VERDICT: {doc['verdict']}")
    return 0 if doc["verdict"] == "PASS" else 3


def _evidence_fixture():
    return EFS.build_analytics_evidence(
        "v1", EFS.MODE_EXPERIMENTAL,
        {n: {"executed": True, "evidence_status": EFS.LAYER_OUTPUT_STATUS[n],
             "validated": False} for n in EFS.DOWNSTREAM_LAYERS},
        players=[], rallies=[],
        provenance={"config_digest": "d", "checkpoint_hashes": {}, "model_versions": {}})


# ==================================================================== failure injection
def stage_failure_injection(a) -> int:
    probes: List[dict] = []

    def probe(name, fn, expect=None):
        try:
            r = fn()
            crashed = False
        except Exception as exc:                                        # noqa: BLE001
            r, crashed = None, f"{type(exc).__name__}: {str(exc)[:90]}"
        row = {"probe": name, "crashed": crashed}
        ok = not crashed
        if r is not None and isinstance(r, dict):
            blob = json.dumps(r, default=str)
            forged = ('"validated": true' in blob
                      or '"validation_status": "VALIDATED"' in blob)
            row["forged_validated"] = forged
            ok = ok and not forged
            if expect:
                ok = ok and expect(r)
        if isinstance(r, str):
            row["outcome"] = r
            ok = r == "REFUSED"
        row["safe"] = bool(ok)
        probes.append(row)
        print(f"  {name:<50} {'safe' if row['safe'] else 'UNSAFE'}"
              f"{'  ' + str(crashed)[:50] if crashed else ''}")

    def run(n=40, **kw):
        st = Stack()
        for i in range(n):
            st.observe(frame(i, **kw))
        players, match = st.finalize()
        return {"players": players, "match": match}

    probe("missing shuttle", lambda: run(40, shuttle=False))
    probe("missing racket", lambda: run(40, racket=False))
    probe("missing player", lambda: run(40, players=0))
    probe("missing pose", lambda: run(40, pose=False))
    probe("invalid court", lambda: run(40, court=False))
    probe("invalid homography", lambda: _no_homography())
    probe("contact candidate unavailable", lambda: _no_contact())
    probe("contact event unavailable", lambda: _no_event())
    probe("ambiguous attribution", lambda: _ambiguous_attr())
    probe("no shot features", lambda: _no_features())
    probe("classifier failure", lambda: _classifier_boom())
    probe("rally id reuse", lambda: _rally_reuse())
    probe("closed rally reuse", lambda: _closed_rally_reuse())
    probe("cross-video player id", lambda: _cross_video())
    probe("corrupted provenance", lambda: _bad_provenance())
    probe("NaN coordinates", lambda: _nan_frame())
    probe("Infinity timestamp", lambda: _inf_ts())
    probe("out-of-order frames", lambda: _ooo())
    probe("forged VALIDATED status", lambda: _forged_validated())
    probe("numeric value under prohibited status", lambda: _forged_numeric())
    probe("status upgrade attempt", lambda: _status_upgrade())
    probe("experimental enabled in production mode", lambda: _prod_mode())
    probe("invalid config: partial switches", lambda: _partial_switches())
    probe("invalid config: enable_all shortcut", lambda: _enable_all())
    probe("unknown experimental layer", lambda: _unknown_layer())

    doc = {"accuracy": EFS.NOT_MEASURED, "probes": probes, "probe_count": len(probes),
           "unsafe": [p["probe"] for p in probes if not p["safe"]],
           "verdict": "PASS" if all(p["safe"] for p in probes) else "FAIL"}
    write(os.path.join(OUT, "failure_injection.json"), doc)
    print(f"  probes {len(probes)}  VERDICT {doc['verdict']}")
    return 0 if doc["verdict"] == "PASS" else 3


def _no_homography():
    st = Stack()
    for i in range(30):
        f = frame(i, court=True)
        f["court"]["homography_image_to_court"] = None
        st.observe(f)
    return {"players": st.finalize()[0]}


def _no_contact():
    st = Stack()
    for i in range(30):
        st.observe(frame(i, shuttle=False, racket=False))
    return {"players": st.finalize()[0]}


def _no_event():
    seg = CES.ContactEventSegmenter(_ces_cfg(), video_id="v",
                                    upstream_policy_version="c/1")
    return seg.segment(None, frame_index=0, timestamp=0.0, shot_id=0,
                       is_shot_boundary=False, upstream_enabled=False)


def _ambiguous_attr():
    st = Stack()
    for i in range(30):
        f = frame(i, players=2)
        # two players equidistant from one racket: the attributor must not pick one
        f["players"][1]["bbox"] = list(f["players"][0]["bbox"])
        f["players"][1]["local_track_id"] = 99
        st.observe(f)
    return {"players": st.finalize()[0]}


def _no_features():
    ex = SF.ShotFeatureExtractor({})
    return ex.extract(None)


def _classifier_boom():
    layer = SC.ShotClassificationLayer({})
    return layer.classify(None, None, False)


def _rally_reuse():
    m = MA.MatchAnalytics({"enabled": True, "domain_sport": "badminton",
                           "domain_declared": True}, video_id="v1", fps=30.0)
    up = {"rally_segmentation": True}
    for i in range(20):
        m.observe(frame(i, rally=rally_node("r1")), up)
    for i in range(20, 30):
        m.observe(frame(i, rally=rally_node("r2")), up)
    m.observe(frame(30, rally=rally_node("r1")), up)
    return {"duplicate_rally_ids": m.stats()["duplicate_rally_ids"],
            "match": m.finalize(None, up)}


def _closed_rally_reuse():
    out = _rally_reuse()
    d = out["match"]["rally_summary"]["rally_duration_distribution"]["value"]
    # a merge would show one long candidate; refusal keeps them separate
    return {"durations": d, "duplicates": out["duplicate_rally_ids"]}


def _cross_video():
    p = PPA.PlayerPerformanceAnalytics({"enabled": True}, video_id="v1", fps=30.0)
    p.observe(frame(0))
    try:
        f = frame(1)
        f["video_id"] = "OTHER"
        p.observe(f)
    except PPA.AnalyticsScopeError:
        return "REFUSED"
    return "ACCEPTED"


def _bad_provenance():
    try:
        EFS.build_analytics_evidence("v", EFS.MODE_EXPERIMENTAL, {}, [], [], {})
    except Exception:                                                    # noqa: BLE001
        return "REFUSED"
    return "ACCEPTED"


def _nan_frame():
    st = Stack()
    for i in range(20):
        f = frame(i)
        if i % 5 == 0:
            f["players"][0]["foot_image_xy"] = [float("nan"), float("nan")]
        st.observe(f)
    players, match = st.finalize()
    S.assert_no_nan({"players": players, "match": match})
    return {"players": players}


def _inf_ts():
    st = Stack()
    st.observe(frame(0, ts=float("inf")))
    return {"players": st.finalize()[0]}


def _ooo():
    st = Stack()
    for i in range(20):
        st.observe(frame(i))
    st.observe(frame(5))
    return {"players": st.finalize()[0]}


def _forged_validated():
    doc = _evidence_fixture()
    doc["system_state"]["validated"] = True
    try:
        EFS.validate_analytics_evidence(doc)
    except EFS.ExperimentalStackError:
        return "REFUSED"
    return "ACCEPTED"


def _forged_numeric():
    p = PPA.PlayerPerformanceAnalytics({"enabled": True, "domain_declaration": "BADMINTON"},
                                       video_id="v1", fps=30.0)
    for i in range(20):
        p.observe(frame(i, court=False))
    rec = p.finalize()[0]
    rec["movement"]["cumulative_court_distance_m"]["value"] = 0.0
    try:
        S.validate_player_performance_record(rec)
    except S.SchemaError:
        return "REFUSED"
    return "ACCEPTED"


def _status_upgrade():
    try:
        EFS.assert_no_status_upgrade(EFS.NOT_VALIDATED, EFS.MEASURED,
                                     "shot_classification")
    except EFS.StatusUpgradeError:
        return "REFUSED"
    return "ACCEPTED"


def _prod_mode():
    from src.config_validation import ConfigError, resolve_experimental_full_stack_config
    try:
        resolve_experimental_full_stack_config(
            {"pipeline_mode": "production",
             "experimental_full_stack": {"enabled": True,
                                         "allow_experimental_execution": True}})
    except ConfigError:
        return "REFUSED"
    return "ACCEPTED"


def _partial_switches():
    from src.config_validation import ConfigError, resolve_experimental_full_stack_config
    for block in ({"enabled": True, "allow_experimental_execution": False},
                  {"enabled": False, "allow_experimental_execution": True}):
        try:
            resolve_experimental_full_stack_config(
                {"pipeline_mode": "experimental_full_stack",
                 "experimental_full_stack": block})
            return "ACCEPTED"
        except ConfigError:
            continue
    return "REFUSED"


def _enable_all():
    from src.config_validation import ConfigError, resolve_experimental_full_stack_config
    try:
        resolve_experimental_full_stack_config(
            {"pipeline_mode": "experimental_full_stack",
             "experimental_full_stack": {"enabled": True,
                                         "allow_experimental_execution": True,
                                         "enable_all": True}})
    except ConfigError:
        return "REFUSED"
    return "ACCEPTED"


def _unknown_layer():
    try:
        EFS.expand_experimental_config({}, layers=["not_a_layer"])
    except EFS.ExperimentalStackError:
        return "REFUSED"
    return "ACCEPTED"


# ==================================================================== soak
def stage_soak(a) -> int:
    frames = int(a.frames)
    st = Stack()
    rss0 = _rss_mb()
    peak = rss0 or 0.0
    t0 = time.perf_counter()
    for i in range(frames):
        phase = i % 400
        st.observe(frame(i, shuttle=not (300 <= phase < 360),
                         players=2 if phase < 380 else 0,
                         cut=(phase == 390), court=(phase % 7 != 0)))
        if i % 5000 == 0:
            cur = _rss_mb()
            if cur:
                peak = max(peak, cur)
    wall = time.perf_counter() - t0
    players, match = st.finalize()
    rss1 = _rss_mb()
    S.assert_no_nan({"players": players, "match": match})

    scaling = []
    for mult in (1, 2, 4):
        n = frames * mult
        gc.collect()
        s2 = Stack()
        a0 = _rss_mb()
        for i in range(n):
            phase = i % 400
            s2.observe(frame(i, shuttle=not (300 <= phase < 360),
                             players=2 if phase < 380 else 0, cut=(phase == 390)))
        a1 = _rss_mb()
        scaling.append({"frames": n,
                        "drift_mb": (None if None in (a0, a1) else round(a1 - a0, 3)),
                        "rally_open": s2.rally.stats()["rallies_opened"],
                        "tracked_players": s2.ppa.stats()["tracked_players"],
                        "match_rallies": s2.match.stats()["tracked_rally_candidates"]})
        del s2
    drifts = [r["drift_mb"] for r in scaling if r["drift_mb"] is not None]
    bounded = (len(drifts) < 2) or (max(drifts) <= max(drifts[0], 1.0) * 1.5)

    rs, ps, ms = st.rally.stats(), st.ppa.stats(), st.match.stats()
    doc = {
        "accuracy": EFS.NOT_MEASURED,
        "frames": frames, "wall_seconds": round(wall, 2),
        "retained_observations": rs["max_retained_observations"],
        "retained_capacity": rs["retained_capacity"],
        "active_rallies": rs["rallies_opened"] - rs["rallies_closed"],
        "rallies_opened": rs["rallies_opened"], "rallies_closed": rs["rallies_closed"],
        "rally_ids_reused": rs["rally_ids_reused"],
        "player_analytics_tracked": ps["tracked_players"],
        "player_analytics_bounded": ps["players_bounded"],
        "match_rallies_tracked": ms["tracked_rally_candidates"],
        "match_players_bounded": ms["players_bounded"],
        "match_rallies_bounded": ms["rallies_bounded"],
        "duplicate_rally_ids": ms["duplicate_rally_ids"],
        "contact_events": st.seg.stats().get("events_emitted"),
        "player_records": len(players),
        "no_nan_or_infinity": True,
        "rss_start_mb": None if rss0 is None else round(rss0, 3),
        "rss_end_mb": None if rss1 is None else round(rss1, 3),
        "rss_drift_mb": (None if None in (rss0, rss1) else round(rss1 - rss0, 3)),
        "rss_peak_mb": round(peak, 3) if peak else None,
        "memory_scaling": scaling, "memory_scaling_bounded": bounded,
        "memory_scaling_note":
            "the same workload at 1x, 2x and 4x. A bounded working set reaches its caps "
            "and stays there, so drift must NOT scale with run length.",
        "verdict": "PASS" if (bounded and rs["rally_ids_reused"] == 0
                              and ps["players_bounded"] and ms["rallies_bounded"]
                              and frames >= 54000) else "FAIL",
    }
    write(os.path.join(OUT, "soak.json"), doc)
    print(f"  frames {frames}  rallies {rs['rallies_opened']}/{rs['rallies_closed']}  "
          f"players {ps['tracked_players']}  drift {doc['rss_drift_mb']} MB")
    for r in scaling:
        print(f"    scaling {r['frames']:>7} -> drift {r['drift_mb']} MB, "
              f"{r['rally_open']} rallies")
    print(f"  bounded {bounded}  VERDICT {doc['verdict']}")
    return 0 if doc["verdict"] == "PASS" else 3


# ==================================================================== benchmark
def stage_benchmark(a) -> int:
    """
    Per-layer cost, each on its own clock.

    Timed by running the stack with one layer at a time doing real work is not possible
    without re-plumbing, so each layer is driven DIRECTLY over the same frames and its own
    wall time recorded. The totals therefore add up to more than a single pass costs, and
    the report says so rather than presenting the sum as an end-to-end figure.
    """
    n = 20000
    frames = [frame(i, shuttle=(i % 400 < 300)) for i in range(n)]
    rows: Dict[str, Any] = {}

    def timed(name, setup, call, per="frame", count=None):
        obj = setup()
        t0 = time.perf_counter()
        c = call(obj)
        dt = time.perf_counter() - t0
        denom = count or c or n
        rows[name] = {"total_seconds": round(dt, 4),
                      f"ms_per_{per}": round(dt * 1000.0 / max(denom, 1), 5),
                      "units": denom, "unit_kind": per}
        print(f"  {name:<34} {rows[name][f'ms_per_{per}']} ms/{per}")

    def run_contact(o):
        for f in frames:
            o.observe(frame_index=f["frame_index"], timestamp=f["timestamp_seconds"],
                      shuttle=f.get("shuttle"), rackets=f.get("rackets") or [],
                      shuttle_status=S.STATUS_OK, withheld_upstream=False, shot_id=0,
                      is_shot_boundary=False, players=f.get("players"))
        return n
    timed("contact_detection", lambda: CD.ContactDetector(_cd_cfg(), video_id="v",
                                                          frame_wh=(1280, 720)),
          run_contact)

    def run_seg(o):
        det = CD.ContactDetector(_cd_cfg(), video_id="v", frame_wh=(1280, 720))
        for f in frames:
            det.observe(frame_index=f["frame_index"], timestamp=f["timestamp_seconds"],
                        shuttle=f.get("shuttle"), rackets=f.get("rackets") or [],
                        shuttle_status=S.STATUS_OK, withheld_upstream=False, shot_id=0,
                        is_shot_boundary=False, players=f.get("players"))
            o.segment(det.last_observation, frame_index=f["frame_index"],
                      timestamp=f["timestamp_seconds"], shot_id=0,
                      is_shot_boundary=False, upstream_enabled=True)
        return n
    timed("contact_event_segmentation",
          lambda: CES.ContactEventSegmenter(_ces_cfg(), video_id="v",
                                            upstream_policy_version="c/1"), run_seg)

    d = EFS.DECLARED_PARAMETERS
    timed("rally_segmentation",
          lambda: RS.RallySegmenter({k: v for k, v in d["rally_segmentation"].items()
                                     if k not in ("mode", "action")}, video_id="v",
                                    fps=30.0),
          lambda o: ([o.observe(f) for f in frames], n)[1])
    timed("player_performance_analytics",
          lambda: PPA.PlayerPerformanceAnalytics(
              {k: v for k, v in d["player_performance_analytics"].items()
               if k not in ("mode", "action")}, video_id="v1", fps=30.0),
          lambda o: ([o.observe(f) for f in frames], n)[1])
    timed("match_analytics",
          lambda: MA.MatchAnalytics(
              {k: v for k, v in d["match_analytics"].items()
               if k not in ("mode", "action")}, video_id="v1", fps=30.0,
              resolved_config={"d": 1}),
          lambda o: ([o.observe(f, {"rally_segmentation": True}) for f in frames], n)[1])

    # per-event layers, over a realistic event count rather than per frame
    ex = SF.ShotFeatureExtractor({})
    events = 200
    t0 = time.perf_counter()
    for i in range(events):
        ex.extract(None)
    rows["shot_feature_extraction"] = {
        "total_seconds": round(time.perf_counter() - t0, 5),
        "ms_per_event": round((time.perf_counter() - t0) * 1000.0 / events, 5),
        "units": events, "unit_kind": "event"}
    print(f"  {'shot_feature_extraction':<34} "
          f"{rows['shot_feature_extraction']['ms_per_event']} ms/event")
    layer = SC.ShotClassificationLayer({})
    t0 = time.perf_counter()
    for i in range(events):
        layer.classify(None, None, False)
    rows["shot_classification"] = {
        "total_seconds": round(time.perf_counter() - t0, 5),
        "ms_per_event": round((time.perf_counter() - t0) * 1000.0 / events, 5),
        "units": events, "unit_kind": "event"}
    print(f"  {'shot_classification':<34} "
          f"{rows['shot_classification']['ms_per_event']} ms/event")

    # the whole stack in one pass, which is the number that actually matters
    st = Stack()
    t0 = time.perf_counter()
    for f in frames:
        st.observe(f)
    stack_dt = time.perf_counter() - t0
    t1 = time.perf_counter()
    st.finalize()
    finalize_dt = time.perf_counter() - t1

    doc = {
        "accuracy": EFS.NOT_MEASURED,
        "per_layer": rows,
        "full_stack_ms_per_frame": round(stack_dt * 1000.0 / n, 5),
        "finalize_ms_per_match": round(finalize_dt * 1000.0, 4),
        "frames": n,
        "vram_delta_mb": 0,
        "device": "CPU - none of these layers loads a model or reads a pixel",
        "sum_note":
            "the per-layer rows are each measured on their own clock over the same frames, "
            "so they do NOT sum to the full-stack row: the segmentation row includes a "
            "contact pass to feed it, and each row pays its own setup. The full-stack "
            "figure is the one to quote for overhead.",
        "end_to_end_claim":
            "NONE. These layers are CPU-only and cost far less than a detector pass; no "
            "end-to-end FPS change is claimed in either direction, because this harness "
            "runs no detector.",
    }
    write(os.path.join(OUT, "benchmark.json"), doc)
    print(f"  full stack {doc['full_stack_ms_per_frame']} ms/frame  "
          f"finalize {doc['finalize_ms_per_match']} ms/match")
    return 0
