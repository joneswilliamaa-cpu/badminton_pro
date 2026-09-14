"""
MATCH_ANALYTICS validation audits: lifecycle, evidence, semantics, isolation.

    python scripts/audit_match_analytics.py --lifecycle
    python scripts/audit_match_analytics.py --evidence
    python scripts/audit_match_analytics.py --semantics
    python scripts/audit_match_analytics.py --isolation

SEPARATE FROM THE ARM HARNESS ON PURPOSE. These audits are CPU-only and reason about the
layer's contract rather than about a pipeline run, so they can be re-run in seconds without
touching a GPU or a detector.

WHAT THESE CANNOT DO. None of them measures match-level accuracy. They measure STRUCTURAL
correctness - that a closed candidate cannot reopen, that an unavailable metric carries no
number, that no measured observation is described as validated truth. Structural correctness
is not analytical correctness, and this file never reports a number that could be read as
one.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

from src.components import match_analytics as MA                         # noqa: E402
from src.components import player_performance as PPA                     # noqa: E402
from src.schemas import perception_schema as S                           # noqa: E402

OUT = os.path.join(HERE, "outputs", "match_analytics")


def write(name, doc):
    os.makedirs(OUT, exist_ok=True)
    p = os.path.join(OUT, name)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=1, default=str)
    print(f"-> {os.path.relpath(p, HERE)}")


# ==================================================================== fixtures
def player(tid=0, i=0, prov="detected"):
    return {"local_track_id": tid, "bbox": [10.0 + i, 20.0, 50.0 + i, 120.0],
            "provenance": prov, "confirmed": True, "is_player": True,
            "foot_image_xy": [30.0 + i * 2.0, 120.0]}


def frame(i, court=True, players_=None, rally=None, ts=None, video="v1", shuttle=True):
    ps = players_ if players_ is not None else [player(k, i) for k in range(2)]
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


UP = {"rally_segmentation": True, "player_performance_analytics": False}
POLICY = {"enabled": True, "domain_sport": "badminton", "domain_declared": True}


def lay(**over):
    cfg = dict(POLICY)
    cfg.update(over)
    return MA.MatchAnalytics(cfg, video_id="v1", fps=30.0, resolved_config=cfg)


# ==================================================================== PART 5 lifecycle
def stage_lifecycle(a) -> int:
    """
    The ten required closed-rally / lifecycle scenarios.

    THE BUG THIS EXISTS FOR. Closing a rally candidate marked it closed but left it
    addressable in the active map, so a later frame carrying the same id appended to it and
    silently merged two separated intervals into one. Every scenario below is checked at the
    unit level AND through a full record path, because the bug lived in the lookup rather
    than in the state machine and a state-machine-only test would have missed it.
    """
    checks = []

    def check(name, fn, required=True):
        try:
            ok, detail = fn()
            err = None
        except Exception as exc:                                        # noqa: BLE001
            ok, detail, err = False, {}, f"{type(exc).__name__}: {exc}"
        checks.append({"scenario": name, "pass": bool(ok), "required": required,
                       "detail": detail, "error": err})
        print(f"  {name:<52} {'PASS' if ok else 'FAIL'}")

    # ---- 1. rally closes normally
    def s1():
        m = lay()
        for i in range(20):
            m.observe(frame(i, rally=rally_node("r1")), UP)
        for i in range(20, 30):
            m.observe(frame(i, rally=rally_node("r2")), UP)
        st = m.stats()
        rec = m.finalize(None, UP)
        n = rec["rally_summary"]["rally_candidate_count"]["value"]
        return (n == 2 and st["closed_rally_candidates"] >= 1,
                {"candidates": n, "closed": st["closed_rally_candidates"]})
    check("1. rally candidate closes normally", s1)

    # ---- 2. same rally id appears again after closing
    def s2():
        m = lay()
        for i in range(20):
            m.observe(frame(i, rally=rally_node("r1")), UP)
        for i in range(20, 30):
            m.observe(frame(i, rally=rally_node("r2")), UP)
        node = m.observe(frame(30, rally=rally_node("r1")), UP)
        st = m.stats()
        rec = m.finalize(None, UP)
        # the reuse must be REFUSED and COUNTED, and must not extend r1
        return (MA.R_DUPLICATE_RALLY in node["reason_codes"]
                and st["duplicate_rally_ids"] == 1
                and rec["rally_summary"]["rally_candidate_count"]["value"] == 2,
                {"duplicate_rally_ids": st["duplicate_rally_ids"],
                 "candidates": rec["rally_summary"]["rally_candidate_count"]["value"]})
    check("2. reused rally id after close is refused", s2)

    # ---- 3. a LATE frame arrives for a closed rally, and must not extend it
    def s3():
        m = lay()
        for i in range(20):
            m.observe(frame(i, rally=rally_node("r1")), UP)
        for i in range(20, 30):
            m.observe(frame(i, rally=rally_node("r2")), UP)
        before = m.finalize(None, UP)["rally_summary"][
            "rally_duration_distribution"]["value"]
        for i in range(30, 40):
            m.observe(frame(i, rally=rally_node("r1")), UP)
        after = m.finalize(None, UP)["rally_summary"][
            "rally_duration_distribution"]["value"]
        # THE MERGE TEST: r1's duration must not have grown
        return (before["max"] == after["max"] and before["count"] == after["count"],
                {"before": before, "after": after})
    check("3. late frame cannot extend a closed rally", s3)

    # ---- 4. duplicate event (frame) id
    def s4():
        m = lay()
        for i in range(20):
            m.observe(frame(i, rally=rally_node("r1")), UP)
        node = m.observe(frame(19, rally=rally_node("r1")), UP)
        return (MA.R_DUPLICATE_FRAME in node["reason_codes"]
                and m.stats()["duplicate_frames"] == 1
                and node["frame_accumulated"] is False,
                {"duplicate_frames": m.stats()["duplicate_frames"]})
    check("4. duplicate frame id refused, not accumulated", s4)

    # ---- 5. out-of-order event
    def s5():
        m = lay()
        for i in range(20):
            m.observe(frame(i, rally=rally_node("r1")), UP)
        node = m.observe(frame(5, rally=rally_node("r1")), UP)
        return (MA.R_OUT_OF_ORDER in node["reason_codes"]
                and node["frame_accumulated"] is False,
                {"out_of_order": m.stats()["out_of_order_frames"]})
    check("5. out-of-order frame refused", s5)

    # ---- 6. finalization twice
    def s6():
        m = lay()
        for i in range(40):
            m.observe(frame(i, rally=rally_node("r1")), UP)
        a1 = json.dumps(m.finalize(None, UP), default=str)
        a2 = json.dumps(m.finalize(None, UP), default=str)
        return (a1 == a2, {"identical_bytes": a1 == a2, "calls": m.stats()["finalize_calls"]})
    check("6. finalize twice is byte-identical", s6)

    # ---- 7. finalize with an ACTIVE candidate still open
    def s7():
        m = lay()
        for i in range(40):
            m.observe(frame(i, rally=rally_node("r_open")), UP)
        st_open = len([r for r in m.rallies.values() if not r.closed])
        rec = m.finalize(None, UP)
        n = rec["rally_summary"]["rally_candidate_count"]["value"]
        d = rec["rally_summary"]["rally_duration_distribution"]["value"]
        # the open candidate is closed at finalize so its duration reaches the summary
        return (st_open == 1 and n == 1 and d["count"] == 1,
                {"open_before_finalize": st_open, "candidates": n, "durations": d})
    check("7. finalize closes an active candidate", s7)

    # ---- 8. two matches cannot share mutable state
    def s8():
        a = lay()
        b = MA.MatchAnalytics(dict(POLICY), video_id="v2", fps=30.0)
        for i in range(30):
            a.observe(frame(i, rally=rally_node("r1")), UP)
        for i in range(10):
            b.observe(frame(i, video="v2", rally=rally_node("r1")), UP)
        ra, rb = a.finalize(None, UP), b.finalize(None, UP)
        shared = (a.rallies is b.rallies) or (a.tracks is b.tracks)
        return (not shared and ra["analysis_id"] != rb["analysis_id"]
                and ra["video_id"] != rb["video_id"]
                and a.stats()["frames_accumulated"] != b.stats()["frames_accumulated"],
                {"analysis_a": ra["analysis_id"], "analysis_b": rb["analysis_id"],
                 "shared_containers": shared})
    check("8. two matches share no mutable state", s8)

    # ---- 9. a stale id cannot merge separated intervals (the original defect)
    def s9():
        m = lay()
        for i in range(20):                       # interval one
            m.observe(frame(i, rally=rally_node("r1")), UP)
        for i in range(20, 60):                   # a long silence
            m.observe(frame(i), UP)
        for i in range(60, 80):                   # interval two, SAME id
            m.observe(frame(i, rally=rally_node("r1")), UP)
        rec = m.finalize(None, UP)
        d = rec["rally_summary"]["rally_duration_distribution"]["value"]
        # r1's first interval is 19/30 s. A merge would produce ~79/30 s.
        merged = d["max"] > 1.5
        return (not merged and m.stats()["duplicate_rally_ids"] >= 1,
                {"max_duration": d["max"], "merged": merged,
                 "duplicate_rally_ids": m.stats()["duplicate_rally_ids"]})
    check("9. stale id cannot merge separated intervals", s9)

    # ---- 10. closed state cannot transition back to active
    def s10():
        m = lay()
        for i in range(20):
            m.observe(frame(i, rally=rally_node("r1")), UP)
        for i in range(20, 30):
            m.observe(frame(i, rally=rally_node("r2")), UP)
        st = m.rallies.get("r1")
        was_closed = bool(st and st.closed)
        frames_before = st.frames if st else None
        m.observe(frame(30, rally=rally_node("r1")), UP)
        frames_after = st.frames if st else None
        return (was_closed and frames_before == frames_after,
                {"closed": was_closed, "frames_before": frames_before,
                 "frames_after": frames_after})
    check("10. closed candidate accepts no new observation", s10)

    # ---- integration: the same reuse through the FULL record path
    def s11():
        m = lay()
        recs = []
        for i in range(20):
            r = frame(i, rally=rally_node("r1"))
            r["system"]["match_analytics"] = m.observe(r, UP)
            recs.append(r)
        for i in range(20, 30):
            r = frame(i, rally=rally_node("r2"))
            r["system"]["match_analytics"] = m.observe(r, UP)
            recs.append(r)
        r = frame(30, rally=rally_node("r1"))
        r["system"]["match_analytics"] = m.observe(r, UP)
        recs.append(r)
        # every published node must validate through the record schema
        for rec in recs:
            full = S.make_frame_record(
                video_id="v1", frame_index=rec["frame_index"],
                timestamp_seconds=rec["timestamp_seconds"],
                court=S.make_court(False, reason_invalid="audit"), players=[], rackets=[],
                shuttle=None,
                diagnostics={k: S.STATUS_OK for k in
                             ("court_status", "player_status", "racket_status",
                              "shuttle_status")})
            full["system"]["match_analytics"] = rec["system"]["match_analytics"]
            S.validate(full)
        node = recs[-1]["system"]["match_analytics"]
        return (MA.R_DUPLICATE_RALLY in node["reason_codes"],
                {"frames": len(recs), "final_reasons": node["reason_codes"][:4]})
    check("11. integration: reuse refused through the record path", s11)

    st = lay()
    doc = {
        "MATCH_ANALYTICS_ACCURACY": "NOT_MEASURED",
        "what_this_measures": "structural lifecycle correctness only. It says nothing about "
                             "whether a rally boundary is in the right place.",
        "scenarios": checks,
        "closed_rally_reuse_attempts": sum(
            1 for c in checks if "reuse" in c["scenario"] or "stale" in c["scenario"]
            or "late frame" in c["scenario"] or "closed candidate" in c["scenario"]),
        "rejected_reuse_attempts": sum(
            1 for c in checks if c["pass"] and ("reuse" in c["scenario"]
                                                or "stale" in c["scenario"]
                                                or "late frame" in c["scenario"]
                                                or "closed candidate" in c["scenario"])),
        "accidental_merges": sum(
            1 for c in checks if c["scenario"].startswith(("3.", "9.")) and not c["pass"]),
        "duplicate_ids": "COUNTED_NEVER_ABSORBED",
        "id_reuse_violations": sum(1 for c in checks
                                   if c["scenario"].startswith(("2.", "10."))
                                   and not c["pass"]),
        "regression_test_present": _has_regression_test(),
        "verdict": "PASS" if all(c["pass"] for c in checks) else "FAIL",
    }
    write("lifecycle_audit.json", doc)
    print(f"  accidental_merges={doc['accidental_merges']}  "
          f"id_reuse_violations={doc['id_reuse_violations']}  "
          f"VERDICT {doc['verdict']}")
    return 0 if doc["verdict"] == "PASS" else 3


def _has_regression_test() -> dict:
    """The regression test for the closed-rally bug must remain in the suite."""
    p = os.path.join(HERE, "src", "tests", "test_match_analytics.py")
    src = open(p, encoding="utf-8").read()
    name = "test_40_a_reused_rally_id_is_refused_not_merged"
    return {"file": "src/tests/test_match_analytics.py", "test": name,
            "present": name in src,
            "also_covered_by": ["test_39_overlapping_rally_candidates_are_counted"]}


# ==================================================================== PART 4 evidence
FORBIDDEN_UPGRADES = {
    "MEASURED -> VALIDATED": "no cell may carry status VALIDATED; the vocabulary has no "
                             "such value at all",
    "UNAVAILABLE -> ZERO": "a non-MEASURED cell may not carry a number; metric() raises "
                           "and the schema re-checks",
    "AMBIGUOUS -> CERTAIN": "AMBIGUOUS carries no value, so nothing can be read as resolved",
    "TRACK -> PERSON IDENTITY": "identity_status is LOCAL_TRACK_ONLY and "
                                "global_player_identity is UNAVAILABLE",
    "RALLY CANDIDATE -> CONFIRMED RALLY": "the field is rally_candidate_count; there is no "
                                          "rally_count, and the note says so",
    "CONTACT CANDIDATE -> CONFIRMED CONTACT": "observed_contact_candidates and "
                                              "validated_contact_count are separate cells, "
                                              "both UNAVAILABLE",
    "SHOT CANDIDATE -> SHOT TRUTH": "measured_feature_events and validated_shot_events are "
                                    "separate cells, both UNAVAILABLE",
}


def _record(rally=True, movement=False, sport="badminton"):
    m = MA.MatchAnalytics({"enabled": True, "domain_sport": sport, "domain_declared": True},
                          video_id="v1", fps=30.0, resolved_config={"enabled": True})
    up = {"rally_segmentation": rally, "player_performance_analytics": movement}
    for i in range(90):
        r = rally_node("r1") if (rally and 10 <= i < 50) else None
        m.observe(frame(i, rally=r), up)
    ppa = None
    if movement:
        p = PPA.PlayerPerformanceAnalytics(
            {"enabled": True, "domain_declaration": "BADMINTON"}, video_id="v1", fps=30.0)
        for i in range(60):
            p.observe({"video_id": "v1", "frame_index": i, "timestamp_seconds": i / 30.0,
                       "court": {"valid": True},
                       "shot": {"shot_id": 0, "is_boundary": False, "is_dissolve": False},
                       "players": [{"local_track_id": k,
                                    "bbox": [10.0 + i, 20.0, 50.0 + i, 120.0],
                                    "provenance": "detected", "confirmed": True,
                                    "is_player": True,
                                    "foot_image_xy": [30.0 + i * 2.0, 120.0],
                                    "court_position": {"x": 1.0 + i * 0.02,
                                                       "y": 3.0 + i * 0.03}}
                                   for k in range(2)]})
        ppa = p.finalize()
    return m.finalize(ppa, up)


def stage_evidence(a) -> int:
    """Every published field, its evidence state, and the upgrades that cannot happen."""
    shipped = _record(rally=False, movement=False)
    complete = _record(rally=True, movement=True)
    control = _record(rally=False, movement=True, sport="football")

    fields = []
    for sec in MA.SECTIONS:
        for name, cell in shipped[sec].items():
            comp = complete[sec].get(name, {})
            fields.append({
                "section": sec, "field": name, "unit": cell["unit"],
                "status_shipped_config": cell["measurement_status"],
                "status_evidence_complete": comp.get("measurement_status"),
                "value_is_null_shipped": cell["value"] is None,
                "reason": cell.get("reason"),
                "provenance_source": (cell.get("provenance") or {}).get("source"),
                "upstream_status": (cell.get("provenance") or {}).get("upstream_status"),
            })

    # the schema invariant, exercised rather than asserted
    violations = []
    for sec in MA.SECTIONS:
        for name, cell in complete[sec].items():
            if cell["measurement_status"] != MA.MEASURED and cell["value"] is not None:
                violations.append(f"{sec}.{name}")

    # forged-record probes: each forbidden upgrade must be refused
    upgrade_probes = []
    for label, how in FORBIDDEN_UPGRADES.items():
        probe = {"upgrade": label, "prevented_by": how}
        forged = json.loads(json.dumps(complete))
        if label == "UNAVAILABLE -> ZERO":
            forged["contact_summary"]["validated_contact_count"]["value"] = 0
        elif label == "MEASURED -> VALIDATED":
            forged["observation_summary"]["frames_observed"][
                "measurement_status"] = "VALIDATED"
        elif label == "RALLY CANDIDATE -> CONFIRMED RALLY":
            forged["rally_summary"]["rally_winner"] = {
                "value": "a", "unit": "none", "measurement_status": "MEASURED",
                "provenance": {"source": "x"}}
        elif label == "CONTACT CANDIDATE -> CONFIRMED CONTACT":
            forged["contact_summary"]["player_contact_count"] = {
                "value": 12, "unit": "count", "measurement_status": "MEASURED",
                "provenance": {"source": "x"}}
        elif label == "SHOT CANDIDATE -> SHOT TRUTH":
            forged["shot_summary"]["validated_shot_events"]["value"] = 7
        elif label == "TRACK -> PERSON IDENTITY":
            forged["player_track_summary"]["global_player_identity"]["value"] = 2
        else:                                     # AMBIGUOUS -> CERTAIN
            forged["match_interpretation"]["tactical_status"]["value"] = "attacking"
        try:
            S.validate_match_analytics_record(forged)
            probe["refused"] = False
        except S.SchemaError as exc:
            probe["refused"] = True
            probe["refusal"] = str(exc)[:140]
        upgrade_probes.append(probe)
        print(f"  {label:<44} {'REFUSED' if probe['refused'] else 'ACCEPTED'}")

    counts = {}
    for f in fields:
        counts[f["status_shipped_config"]] = counts.get(f["status_shipped_config"], 0) + 1

    doc = {
        "MATCH_ANALYTICS_ACCURACY": "NOT_MEASURED",
        "fields_audited": len(fields),
        "status_counts_shipped_config": counts,
        "status_counts_evidence_complete":
            complete["measurement_status_summary"],
        "fields": fields,
        "numeric_value_under_non_measured_status": violations,
        "schema_invariant": "a numeric value may coexist ONLY with MEASURED. Enforced at "
                            "construction in metric() and again in "
                            "validate_match_analytics_record.",
        "forbidden_semantic_upgrades": upgrade_probes,
        "all_upgrades_refused": all(p["refused"] for p in upgrade_probes),
        "negative_control_court_metrics": [
            f"{sec}.{n}" for sec in MA.SECTIONS
            for n, c in control[sec].items()
            if c["unit"] in ("meters", "meters_per_second") and c["value"] is not None],
        "verdict": "PASS" if (not violations and all(p["refused"] for p in upgrade_probes))
                   else "FAIL",
    }
    write("evidence_audit.json", doc)
    print(f"  fields {len(fields)}  violations {len(violations)}  "
          f"VERDICT {doc['verdict']}")
    return 0 if doc["verdict"] == "PASS" else 3


# ==================================================================== PART 9 semantics
# What each metric ACTUALLY measures. The status, unit and provenance are read from the
# record; the numerator, denominator and misinterpretation risk are DECLARED here because
# they are documentation, not measurement - and they are the part a downstream consumer
# gets wrong.
SEMANTICS = {
    "observation_summary.frames_observed": {
        "measures": "frames this layer accumulated, after refusals",
        "numerator": "frames accepted", "denominator": "n/a",
        "misread_as": "video length. It is not - refused frames are excluded and reported "
                      "separately in frames_refused."},
    "observation_summary.duration_seconds": {
        "measures": "last timestamp minus first timestamp of accepted frames",
        "numerator": "t_last - t_first", "denominator": "n/a",
        "misread_as": "match duration. It is the span of the ANALYSED SEGMENT, which for "
                      "these runs is an 8-second window, not a match."},
    "rally_summary.rally_candidate_count": {
        "measures": "distinct rally CANDIDATE ids observed",
        "numerator": "distinct candidate ids", "denominator": "n/a",
        "misread_as": "number of rallies played. Rally boundary accuracy is NOT_MEASURED "
                      "and a temporally coherent segment is not a rally."},
    "rally_summary.rally_duration_distribution": {
        "measures": "wall-clock extent of each candidate interval",
        "numerator": "t_last - t_first per candidate", "denominator": "candidate count",
        "misread_as": "rally length statistics. These are measured candidate intervals."},
    "rally_summary.rally_gap_distribution": {
        "measures": "time between one candidate ending and the next beginning",
        "numerator": "t_start(n+1) - t_end(n)", "denominator": "candidate count - 1",
        "misread_as": "time between rallies, i.e. rest time. Neither boundary is validated."},
    "rally_summary.rally_observation_coverage": {
        "measures": "share of accepted frames on which a candidate was open",
        "numerator": "frames with an open candidate", "denominator": "frames accepted",
        "misread_as": "share of the match spent in play."},
    "player_track_summary.player_track_count": {
        "measures": "distinct local tracker ids retained",
        "numerator": "distinct track ids", "denominator": "n/a",
        "misread_as": "number of players. A player may fragment into several tracks and a "
                      "track may cover two people; neither is measured."},
    "player_track_summary.fragmented_track_count": {
        "measures": "tracks observed with at least one frame gap",
        "numerator": "tracks with gaps", "denominator": "n/a",
        "misread_as": "a tracking quality score. It is a count, and it describes the "
                      "tracker, not the players."},
    "player_track_summary.track_visibility_distribution": {
        "measures": "observed frames divided by each track's OWN first-to-last span",
        "numerator": "frames observed for the track",
        "denominator": "track span in frames",
        "misread_as": "share of the match a player was visible. The denominator is the "
                      "track's own span, not the video."},
    "court_observation_summary.valid_court_frame_fraction": {
        "measures": "frames on which the court model's validity criterion passed",
        "numerator": "court-valid frames", "denominator": "frames accepted",
        "misread_as": "court detection accuracy, or evidence that the sport is badminton. "
                      "It was measured as a domain discriminator and FAILED."},
    "player_movement_summary.pixel_distance_summary": {
        "measures": "summed frame-to-frame movement of a tracker-derived ground point, in "
                    "IMAGE PIXELS",
        "numerator": "sum of euclidean pixel steps", "denominator": "players",
        "misread_as": "distance run. It is pixel displacement of a bounding-box anchor: "
                      "not metres, not validated, and inflated by box jitter."},
    "player_movement_summary.court_distance_summary": {
        "measures": "the same path projected through a validated homography, in METRES",
        "numerator": "sum of euclidean metre steps", "denominator": "players",
        "misread_as": "validated physical distance covered. The homography's metric "
                      "correctness has never been checked against surveyed points."},
    "match_observability.player_visibility_fraction": {
        "measures": "frames carrying at least one usable player box",
        "numerator": "frames with >= 1 player", "denominator": "frames accepted",
        "misread_as": "a quality score. Observability is not quality and is never combined "
                      "into one."},
    "observation_summary.frames_offered": {
        "measures": "frames handed to this layer, including any it refused",
        "numerator": "frames offered", "denominator": "n/a",
        "misread_as": "frames analysed. The difference from frames_observed is the refusal "
                      "count, reported separately in frames_refused."},
    "observation_summary.source_frame_rate": {
        "measures": "the decoded source frame rate reported by the reader",
        "numerator": "n/a", "denominator": "n/a",
        "misread_as": "the rate this layer sampled at. It is the SOURCE rate; a strided run "
                      "analyses fewer frames at the same source rate."},
    "observation_summary.frame_gaps": {
        "measures": "occasions where the accepted frame index jumped by more than one",
        "numerator": "gap events", "denominator": "n/a",
        "misread_as": "dropped frames. A gap can also be a strided run or a refused frame."},
    "observation_summary.maximum_frame_gap": {
        "measures": "largest run of consecutive source frames missing between two accepted "
                    "frames",
        "numerator": "max(frame_index delta - 1)", "denominator": "n/a",
        "misread_as": "the longest occlusion."},
    "observation_summary.timestamp_regressions": {
        "measures": "frames whose timestamp went backwards and were refused",
        "numerator": "regression events", "denominator": "n/a",
        "misread_as": "a decode error count. It counts refusals made by this layer."},
    "observation_summary.frames_refused": {
        "measures": "per-cause breakdown of frames this layer declined to accumulate",
        "numerator": "refusals per cause", "denominator": "n/a",
        "misread_as": "pipeline errors. Most are ordinary contract violations the layer "
                      "declines rather than absorbs."},
    "rally_summary.rally_status_distribution": {
        "measures": "count of each status the rally layer itself published",
        "numerator": "frames per upstream status", "denominator": "n/a",
        "misread_as": "a rally-outcome distribution. These are the upstream layer's own "
                      "lifecycle statuses, carried through unchanged."},
    "rally_summary.rally_candidates_evicted": {
        "measures": "candidates dropped because the retention cap was reached",
        "numerator": "evictions", "denominator": "n/a",
        "misread_as": "rejected rallies. It is a memory bound, not a judgement."},
    "rally_summary.duplicate_rally_ids": {
        "measures": "occasions a rally id was re-observed after its candidate closed",
        "numerator": "refused reuse events", "denominator": "n/a",
        "misread_as": "an upstream error rate. It counts this layer refusing; a non-zero "
                      "value means the upstream id contract was violated."},
    "rally_summary.overlapping_rally_candidates": {
        "measures": "candidates whose start preceded the previous candidate ending",
        "numerator": "overlap events", "denominator": "n/a",
        "misread_as": "simultaneous rallies. One timeline cannot have two; a non-zero value "
                      "means timestamps disagree with ordering."},
    "player_track_summary.observed_track_count": {
        "measures": "retained tracks with at least one accepted observation",
        "numerator": "tracks with frames > 0", "denominator": "n/a",
        "misread_as": "players on court."},
    "player_track_summary.track_gap_statistics": {
        "measures": "distribution of each track's largest observation gap",
        "numerator": "max gap per track", "denominator": "observed tracks",
        "misread_as": "occlusion duration. A gap can be a lost track, an occlusion or a "
                      "filter rejection, and these are not separated."},
    "player_track_summary.track_frame_coverage": {
        "measures": "distribution of frames observed per track",
        "numerator": "frames per track", "denominator": "observed tracks",
        "misread_as": "time on court per player."},
    "player_track_summary.tracks_evicted": {
        "measures": "tracks dropped because the retention cap was reached",
        "numerator": "evictions", "denominator": "n/a",
        "misread_as": "filtered-out people. It is a memory bound, and a non-zero value "
                      "means the summary no longer covers the whole video."},
    "player_track_summary.duplicate_track_ids_refused": {
        "measures": "frames carrying the same track id twice, refused",
        "numerator": "refusal events", "denominator": "n/a",
        "misread_as": "an identity-switch count. It is a within-frame contract violation."},
    "court_observation_summary.valid_court_frames": {
        "measures": "count of frames whose court validity criterion passed",
        "numerator": "court-valid frames", "denominator": "n/a",
        "misread_as": "frames with correct court geometry. Validity is the model's own "
                      "criterion, not metric correctness."},
    "court_observation_summary.valid_homography_fraction": {
        "measures": "frames publishing a homography matrix",
        "numerator": "frames with a homography", "denominator": "frames accepted",
        "misread_as": "a duplicate of court validity. It is measured separately precisely "
                      "so a divergence between the two would be visible."},
    "player_movement_summary.measured_player_count": {
        "measures": "player performance records supplied for this video",
        "numerator": "player records", "denominator": "n/a",
        "misread_as": "players in the match. It counts analytics records, one per local "
                      "track, and one person may hold several."},
    "player_movement_summary.pixel_speed_summary": {
        "measures": "distribution of per-player MEAN pixel speed",
        "numerator": "sum of pixel steps / elapsed seconds, per player",
        "denominator": "players",
        "misread_as": "how fast players moved. It is a bounding-box anchor's image-space "
                      "rate, inflated by jitter and unrelated to metres."},
    "player_movement_summary.court_speed_summary": {
        "measures": "distribution of per-player MEAN court speed, in metres per second",
        "numerator": "sum of metre steps / elapsed seconds, per player",
        "denominator": "players",
        "misread_as": "validated athlete speed. Peak court speeds in this pipeline have "
                      "been measured at about 3.7x the fastest human ever recorded, which "
                      "is tracker artifact, not athletics."},
    "match_observability.court_valid_fraction": {
        "measures": "frames on which the court validity criterion passed",
        "numerator": "court-valid frames", "denominator": "frames accepted",
        "misread_as": "evidence of badminton. It was measured as a domain discriminator "
                      "and FAILED: football 1 percent, real broadcast badminton 2 percent."},
    "match_observability.rally_candidate_coverage": {
        "measures": "share of accepted frames with an open rally candidate",
        "numerator": "frames with an open candidate", "denominator": "frames accepted",
        "misread_as": "share of the match spent in play."},
    "match_observability.shuttle_detection_fraction": {
        "measures": "frames on which the shuttle detector emitted a box at threshold 0.55",
        "numerator": "frames with a shuttle box", "denominator": "frames accepted",
        "misread_as": "shuttle detection accuracy. Recall plateaus near 0.68 and false "
                      "positives fire on non-badminton footage."},
}


def stage_semantics(a) -> int:
    """For every published metric: what it is, and how it will be misread."""
    complete = _record(rally=True, movement=True)
    upstream_validated = {
        "unified_pipeline": True, "player_tracking": True, "court_geometry": True,
        "shuttle_detection": True, "pose_estimation": True,
        "rally_segmentation": False, "player_performance_analytics": False,
        "contact_event_segmentation": False, "contact_event_attribution": False,
        "shot_classification": False, "validated_rally_outcome": False,
        "cross_shot_identity": False,
    }
    rows = []
    for sec in MA.SECTIONS:
        for name, cell in complete[sec].items():
            key = f"{sec}.{name}"
            sem = SEMANTICS.get(key)
            src = (cell.get("provenance") or {}).get("source")
            rows.append({
                "metric": key,
                "measures": sem["measures"] if sem else
                            "declared status / note field, not a numeric measurement",
                "unit": cell["unit"],
                "numerator": sem["numerator"] if sem else "n/a",
                "denominator": sem["denominator"] if sem else "n/a",
                "upstream_layer": src,
                "upstream_validated": upstream_validated.get(src, False),
                "measurement_status": cell["measurement_status"],
                "misinterpretation_risk": sem["misread_as"] if sem else
                                          "low - this cell carries a status, not a number",
                "documented": bool(sem),
            })
    numeric = [r for r in rows if r["measurement_status"] == MA.MEASURED
               and r["unit"] not in (MA.U_NONE,)]
    undocumented = [r["metric"] for r in numeric if not r["documented"]]
    from_unvalidated = [r["metric"] for r in numeric if not r["upstream_validated"]]
    doc = {
        "MATCH_ANALYTICS_ACCURACY": "NOT_MEASURED",
        "metrics_audited": len(rows),
        "numeric_metrics": len(numeric),
        "numeric_metrics_from_unvalidated_upstream": from_unvalidated,
        "undocumented_numeric_metrics": undocumented,
        "language_rule": {
            "use": ["measured candidate intervals", "rally candidate count",
                    "pixel displacement of a tracker anchor",
                    "court-coordinate displacement through a validated homography"],
            "never": ["confirmed rallies", "number of rallies played", "distance run",
                      "validated physical distance", "match quality"],
        },
        "rows": rows,
        "verdict": "PASS" if not undocumented else "FAIL",
    }
    write("semantics_audit.json", doc)
    print(f"  metrics {len(rows)}  numeric {len(numeric)}  "
          f"from unvalidated upstream {len(from_unvalidated)}  VERDICT {doc['verdict']}")
    return 0 if doc["verdict"] == "PASS" else 3


# ==================================================================== PART 2 isolation
def stage_isolation(a) -> int:
    """Re-hash checkpoints and re-resolve the runtime config AFTER the pipeline runs."""
    import yaml
    from src.config_validation import (resolve_match_analytics_config,
                                       resolve_rally_segmentation_config,
                                       resolve_player_performance_analytics_config,
                                       resolve_contact_detection_config,
                                       resolve_contact_event_segmentation_config,
                                       resolve_player_racket_attribution_config,
                                       resolve_contact_event_attribution_config,
                                       resolve_shot_feature_extraction_config,
                                       resolve_shot_classification_config,
                                       resolve_racket_association_config,
                                       resolve_shuttle_association_config,
                                       resolve_shuttle_validity_config, resolve_all)
    cfg = yaml.safe_load(open(os.path.join(HERE, "config", "unified_pipeline.yaml"),
                              encoding="utf-8"))
    base = yaml.safe_load(open(os.path.join(HERE, cfg["base_config"]), encoding="utf-8"))

    def sha(p):
        h = hashlib.sha256()
        with open(p, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        return h.hexdigest()[:32]

    ckpts = {}

    def walk(d, path=""):
        if isinstance(d, dict):
            for k, v in d.items():
                walk(v, f"{path}.{k}" if path else k)
        elif isinstance(d, str) and d.lower().endswith((".pth", ".pt", ".ckpt",
                                                        ".safetensors")):
            p = d if os.path.isabs(d) else os.path.join(HERE, d)
            ckpts[path] = {"path": d, "exists": os.path.exists(p),
                           "sha256_32": sha(p) if os.path.exists(p) else None,
                           "size": os.path.getsize(p) if os.path.exists(p) else None}
    walk(cfg)
    walk(base)

    resolvers = {
        "match_analytics": resolve_match_analytics_config,
        "rally_segmentation": resolve_rally_segmentation_config,
        "player_performance_analytics": resolve_player_performance_analytics_config,
        "contact_detection": resolve_contact_detection_config,
        "contact_event_segmentation": resolve_contact_event_segmentation_config,
        "player_racket_attribution": resolve_player_racket_attribution_config,
        "contact_event_attribution": resolve_contact_event_attribution_config,
        "shot_feature_extraction": resolve_shot_feature_extraction_config,
        "shot_classification": resolve_shot_classification_config,
        "racket_association": resolve_racket_association_config,
        "player_racket_shuttle_association": resolve_shuttle_association_config,
        "shuttle_validity": resolve_shuttle_validity_config,
    }
    resolved = {}
    for name, fn in resolvers.items():
        r = fn(cfg)
        resolved[name] = {"enabled": r.get("enabled"), "mode": r.get("mode"),
                          "action": r.get("action")}
    after = {
        "resolved_config_digest": hashlib.sha256(
            json.dumps(resolved, sort_keys=True).encode()).hexdigest()[:32],
        "full_config_digest": hashlib.sha256(
            json.dumps(cfg, sort_keys=True, default=str).encode()).hexdigest()[:32],
        "base_config_digest": hashlib.sha256(
            json.dumps(base, sort_keys=True, default=str).encode()).hexdigest()[:32],
        "resolved_layer_states": resolved,
        "detector_thresholds": resolve_all(cfg),
        "checkpoints": ckpts,
    }
    before_path = os.path.join(OUT, "isolation_before.json")
    before = json.load(open(before_path, encoding="utf-8")) \
        if os.path.exists(before_path) else {}

    same_cfg = before.get("resolved_config_digest") == after["resolved_config_digest"]
    same_full = before.get("full_config_digest") == after["full_config_digest"]
    same_ck = {k: (before.get("checkpoints", {}).get(k, {}).get("sha256_32")
                   == v["sha256_32"]) for k, v in ckpts.items()}
    enabled = [k for k, v in resolved.items() if v.get("enabled")]
    thr = after["detector_thresholds"]["shuttle"]["threshold"]

    doc = {
        "captured": "AFTER the pipeline runs",
        "resolved_config_digest_before": before.get("resolved_config_digest"),
        "resolved_config_digest_after": after["resolved_config_digest"],
        "resolved_config_unchanged": same_cfg,
        "full_config_digest_before": before.get("full_config_digest"),
        "full_config_digest_after": after["full_config_digest"],
        "full_config_unchanged": same_full,
        "checkpoints_before": before.get("checkpoints"),
        "checkpoints_after": ckpts,
        "checkpoints_unchanged": same_ck,
        "all_checkpoints_unchanged": all(same_ck.values()) if same_ck else False,
        "shuttle_threshold": thr,
        "shuttle_threshold_unchanged": thr == 0.55,
        "resolved_layer_states": resolved,
        "upstream_layers_enabled": enabled,
        "zero_upstream_layers_enabled": enabled == [],
        "method": "the RESOLVED runtime configuration is re-derived through every resolver, "
                  "not read from YAML. A YAML inspection would miss a layer enabled in "
                  "code, which is the failure mode this check exists for.",
        "verdict": "PASS" if (same_cfg and same_full and all(same_ck.values())
                              and thr == 0.55 and enabled == []) else "FAIL",
    }
    write("isolation_after.json", doc)
    print(f"  config unchanged {same_cfg}  checkpoints unchanged "
          f"{all(same_ck.values()) if same_ck else 'n/a'}  threshold {thr}  "
          f"enabled {enabled}  VERDICT {doc['verdict']}")
    return 0 if doc["verdict"] == "PASS" else 3


def main() -> int:
    ap = argparse.ArgumentParser()
    for n in ("lifecycle", "evidence", "semantics", "isolation"):
        ap.add_argument(f"--{n}", action="store_true")
    a = ap.parse_args()
    rc, ran = 0, False
    for flag, fn in (("lifecycle", stage_lifecycle), ("evidence", stage_evidence),
                     ("semantics", stage_semantics), ("isolation", stage_isolation)):
        if getattr(a, flag):
            ran = True
            print(f"== {flag} ==")
            rc = fn(a) or rc
    if not ran:
        ap.print_help()
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
