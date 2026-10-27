"""
Upstream evidence audit - scripts/upstream_evidence_audit.py, plus the racket-association
recall denominator fix (scripts/eval_racket_association.py) and the measured-provenance rule
the audit shares with src/stroke_doubles/research_features.py.

    python tests/test_upstream_evidence_audit.py      (or pytest)

Synthetic only: invented four-player rallies built in memory and written to temporary
folders. No dataset, label file or video is read, and no model is loaded. These tests prove
the audit counts, decomposes and refuses correctly - never that any evidence is accurate.
"""
from __future__ import annotations

import gzip
import importlib.util
import json
import os
import re
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in (ROOT, os.path.join(ROOT, "tests")):
    if p not in sys.path:
        sys.path.insert(0, p)

import test_four_player_stroke_research as F                               # noqa: E402
from src.contact_events import data_usage as DU                            # noqa: E402
from src.stroke_doubles import research_features as RF                     # noqa: E402

_PASSED, _FAILED = [], []
C, FPS = F.C, F.FPS
FAR_OVERLAP = (450, 250, 510, 400)      # a far-half player whose box touches the hitter's
NEAR_OVERLAP = (470, 330, 550, 520)     # the near partner, overlapping the hitter
UNIT = {"unit_id": "dvd_aaaa0001_100", "match_ref": "aaaa0001", "registered_as":
        ["DEVELOPMENT"], "width": 1280, "height": 720}


def _load(name, rel):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, rel))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


A = _load("upstream_evidence_audit", "scripts/upstream_evidence_audit.py")
EV = _load("eval_racket_association", "scripts/eval_racket_association.py")


def unit_of(frames, unit=UNIT):
    return A.audit_unit(unit, frames, FPS)


def _write_world(d, frames, unit_id="dvd_aaaa0001_100", match="match_a", span=(0, 89),
                 geometry=True, video_path=None):
    perc = os.path.join(d, "perception")
    os.makedirs(perc, exist_ok=True)
    with gzip.open(os.path.join(perc, unit_id + ".json.gz"), "wt", encoding="utf-8") as fh:
        json.dump({"unit_id": unit_id, "span": list(span), "fps": FPS, "seconds": 3.0,
                   "video": video_path or os.path.join(d, "never_opened.mp4"),
                   "records": frames}, fh)
    plan = os.path.join(d, "plan.json")
    json.dump({"units": [{"unit_id": unit_id, "match": match, "interval": list(span),
                          "span": list(span)}]}, open(plan, "w", encoding="utf-8"))
    dry = os.path.join(d, "dry_run.json")
    geo = {"status": "VALID", "width": 1280, "height": 720} if geometry else {}
    json.dump({"development_doubles": {unit_id: {"frame_geometry": geo}}},
              open(dry, "w", encoding="utf-8"))
    return plan, dry, perc


# ==================================================================== 1. racket recall
def test_01_racket_recall_counts_a_wrong_player_answer_as_a_positive():
    answers = {"e1": 1, "e2": None, "e3": 7, "e4": 5, "e5": None, "e6": 3, "e7": 6}
    rows = [{"episode_id": "e1", "clip": "c", "final_label": "SAME_PLAYER_ASSOCIATION",
             "correct_local_track_id": 1, "n_candidates": 2},          # correct
            {"episode_id": "e2", "clip": "c", "final_label": "SAME_PLAYER_ASSOCIATION",
             "correct_local_track_id": 2, "n_candidates": 2},          # miss
            {"episode_id": "e3", "clip": "c", "final_label": "SAME_PLAYER_ASSOCIATION",
             "correct_local_track_id": 9, "n_candidates": 2},          # WRONG player
            {"episode_id": "e4", "clip": "c", "final_label": "NO_VALID_PLAYER",
             "correct_local_track_id": None, "n_candidates": 1},       # false, no player
            {"episode_id": "e5", "clip": "c", "final_label": "NO_VALID_PLAYER",
             "correct_local_track_id": None, "n_candidates": 1},       # correct rejection
            {"episode_id": "e6", "clip": "c", "final_label": "AMBIGUOUS",
             "correct_local_track_id": None, "n_candidates": 2},       # excluded
            {"episode_id": "e7", "clip": "c", "final_label": "NO_VALID_PLAYER",
             "correct_local_track_id": None, "n_candidates": 1}]       # false, no player
    real = EV.run_one
    EV.run_one = lambda ep, cfg: (answers[ep["episode_id"]], None)
    try:
        out = EV.score_set(rows, {r["episode_id"]: {"episode_id": r["episode_id"]}
                                  for r in rows}, {})
    finally:
        EV.run_one = real
    assert (out["correct"], out["miss"], out["false_association"], out["correct_rejection"],
            out["gt_ambiguous_excluded"]) == (1, 1, 3, 1, 1)
    assert out["wrong_player_association"] == 1                    # of 3 false associations
    assert out["n_positive"] == 3 and out["n_negative"] == 3, (out["n_positive"],
                                                               out["n_negative"])
    assert out["association_recall"] == round(1 / 3, 4)            # was 1/2 before the fix
    assert out["association_precision"] == round(1 / 4, 4)
    assert out["correct_rejection_rate"] == round(1 / 3, 4)
    assert EV.denominators([{"truth": 1}, {"truth": None}, {"truth": 4}]) == (2, 1)
    # the broader revalidation's own counts: 11 correct, 8 missed, 1 wrong player, 3 false
    # on no player, 9 correct rejections -> recall 11/20, not 11/19
    detail = ([{"truth": 1}] * 11 + [{"truth": 2}] * 8 + [{"truth": 9}] +
              [{"truth": None}] * 12)
    pos, neg = EV.denominators(detail)
    assert (pos, neg) == (20, 12) and round(11 / pos, 4) == 0.55


# ==================================================================== 2. anchors
def test_02_anchors_are_observed_sharp_turns_one_per_tolerance():
    def pt(f, status, deg):
        return {"frame": f, "status": status, "direction_change_deg": deg}
    traj = {"points": [pt(10, "OBSERVED", 170.0), pt(12, "OBSERVED", 90.0),
                       pt(14, "OBSERVED", 30.0), pt(30, "INTERPOLATED", 179.0),
                       pt(31, "PREDICTED", 179.0), pt(40, "OBSERVED", None),
                       pt(50, "OBSERVED", 45.0), pt(56, "OBSERVED", 60.0)]}
    got = A.anchors(traj, 5)
    assert [a["frame"] for a in got] == [10, 50, 56], got        # 12 is within 5 of 10
    assert got[0]["turn_deg"] == 170.0
    assert [a["frame"] for a in A.anchors(traj, 5, min_turn=100)] == [10]
    # on a synthetic rally the contact's own turn is an anchor, and only observed points
    u = unit_of(F.scene(box=F.MID, height="OVERHEAD", post=(0.0, -20.0)))
    assert [a["frame"] for a in u["anchors"]] == [C]


# ==================================================================== 3. overlap halves
def test_03_overlap_is_decomposed_by_half_and_counterfactuals_are_never_applied():
    far = unit_of(F.scene(others={**F.OTHERS, 1: FAR_OVERLAP}))
    a = far["anchors"][0]
    assert a["attribution"] == "UNKNOWN" and a["reasons"] == [
        "OCCLUSION_OR_OVERLAP_AT_CONTACT"], a["reasons"]
    assert [p["half"] for p in a["overlap"]["partners"]] == ["OPPOSITE"]
    assert a["overlap"]["partners"][0]["track_id"] == 1
    assert a["counterfactual_opposite_half_overlap_ignored"] is True
    assert a["counterfactual_predicted_overlap_ignored"] is False
    pooled = A.pool([far])["attribution"]
    assert pooled["coverage_on_anchors"]["k"] == 0                   # never applied
    cf = pooled["counterfactual_opposite_half_overlap_ignored"]
    assert cf["k"] == 1 and cf["added"] == 1 and cf["applied"] is False
    assert cf["accuracy"] == "NOT_EVALUATED" and pooled["identity_accuracy"] == "NOT_EVALUATED"
    # the same-half partner overlapping is not covered by that counterfactual
    same = unit_of(F.scene(others={**F.OTHERS, 4: NEAR_OVERLAP}))
    b = same["anchors"][0]
    assert b["attribution"] == "UNKNOWN"
    assert "SAME" in [p["half"] for p in b["overlap"]["partners"]]
    assert b["counterfactual_opposite_half_overlap_ignored"] is False
    # a Kalman-predicted partner box: its own counterfactual, also never applied
    pred = unit_of(F.scene(others={**F.OTHERS, 1: FAR_OVERLAP},
                           prov=lambda tid, f: "predicted" if tid == 1 else "detected"))
    c = pred["anchors"][0]
    assert c["overlap"]["partners"][0]["provenances"] == ["predicted"]
    assert c["counterfactual_predicted_overlap_ignored"] is True
    # a partner seen both as predicted and as detected in the window is not "predicted only"
    mixed = unit_of(F.scene(others={**F.OTHERS, 1: FAR_OVERLAP},
                            prov=lambda tid, f: "predicted" if tid == 1 and f <= C
                            else "detected"))["anchors"][0]
    assert mixed["overlap"]["partners"][0]["provenances"] == ["detected", "predicted"]
    assert mixed["counterfactual_predicted_overlap_ignored"] is False
    # a counterfactual only ever lifts an anchor whose SOLE refusal is the overlap: here the
    # tracker is also cold (the run starts after a frame gap), so neither applies
    gap = [r for r in F.scene(others={**F.OTHERS, 1: FAR_OVERLAP}, contact=20)
           if r["frame_index"] != 9]
    cold = unit_of(gap)["anchors"][0]
    assert set(cold["reasons"]) == {"OCCLUSION_OR_OVERLAP_AT_CONTACT", "TRACKER_COLD"}, \
        cold["reasons"]
    assert [p["half"] for p in cold["overlap"]["partners"]] == ["OPPOSITE"]
    assert cold["counterfactual_opposite_half_overlap_ignored"] is False
    # a clean four-player hit is attributed, and the reach of the nearest wrist is kept
    clean = unit_of(F.scene())["anchors"][0]
    assert clean["attribution"] == "TRACK" and clean["overlap"] is None
    assert clean["nearest_reach_ratio"] is not None and clean["nearest_reach_ratio"] < 0.6


# ==================================================================== 4. refusals
def test_04_registry_and_frame_size_refusals():
    with tempfile.TemporaryDirectory() as d:
        plan, dry, perc = _write_world(d, F.scene())
        key = DU.unit_key("BFMD_DOUBLES", "match_a", [40, 60])
        for usage in ("CONSUMED_FINAL_TEST", "DETECTOR_TRAINING"):
            sel = A.load_units(plan, dry, {key: {usage}})
            assert sel["units"] == [] and sel["refused"][0]["reason"] == "REGISTRY:" + usage
        ok = A.load_units(plan, dry, {key: {"DEVELOPMENT"}})
        assert len(ok["units"]) == 1 and ok["units"][0]["registered_as"] == ["DEVELOPMENT"]
        assert ok["units"][0]["width"] == 1280 and ok["units"][0]["height"] == 720
        assert A.load_units(plan, dry, {})["units"][0]["registered_as"] == []
        plan2, dry2, _ = _write_world(os.path.join(d, "b"), F.scene(), geometry=False)
        sel = A.load_units(plan2, dry2, {})
        assert sel["units"] == [] and sel["refused"][0]["reason"] == "NO_STORED_FRAME_SIZE"


# ==================================================================== 5. nothing else read
def test_05_no_video_label_or_model_is_read_and_only_the_output_is_written():
    root = os.path.normcase(os.path.abspath(ROOT))
    seen_open, seen_write, armed = [], [], [True]

    def hook(event, args):
        if not armed[0]:
            return
        if event == "open" and args and isinstance(args[0], (str, bytes, os.PathLike)):
            path = os.fsdecode(args[0]) if isinstance(args[0], bytes) else os.fspath(args[0])
            full = os.path.normcase(os.path.abspath(path))
            mode, flags = (args[1] if len(args) > 1 else None), (args[2] if len(args) > 2
                                                                  else 0)
            if full.endswith((".mp4", ".mov", ".avi", ".mkv", ".pt", ".pth", ".ckpt",
                              ".onnx")) or "annotations" in full or "dataset" in full:
                seen_open.append(full)
            writing = (isinstance(mode, str) and any(c in mode for c in "wax+")) or \
                bool(isinstance(flags, int) and flags & (os.O_WRONLY | os.O_RDWR |
                                                         os.O_APPEND | os.O_CREAT))
            if writing and full.startswith(root):
                seen_write.append(full)
        elif event == "socket.connect":
            seen_write.append("network")
    before = set(sys.modules)
    with tempfile.TemporaryDirectory() as d:
        plan, dry, perc = _write_world(d, F.scene(box=F.MID, height="OVERHEAD",
                                                  post=(0.0, -20.0)))
        out = os.path.join(d, "out", "audit.json")
        sys.addaudithook(hook)
        try:
            doc = A.run(out, plan, dry, perc, used={}, stored=False)
        finally:
            armed[0] = False                 # an audit hook cannot be removed; it is disarmed
        assert os.path.isfile(out) and json.load(open(out, encoding="utf-8")) == doc
    assert seen_open == [], seen_open[:5]
    assert seen_write == [], seen_write[:5]
    assert doc["labels_used"] is False and doc["models_loaded"] is False
    assert doc["videos_opened"] is False and doc["anchor_rule"]["are_contacts"] is False
    new = set(sys.modules) - before
    for m in ("src.contact_events.gt_adapters", "torch", "cv2", "av"):
        assert m not in new, m
    assert doc["pooled"]["units"] == 1 and doc["pooled"]["anchors"] == 1
    assert "never_opened.mp4" not in json.dumps(doc)


# ==================================================================== 6. shuttle
def test_06_shuttle_predictions_are_never_counted_as_observed():
    frames = F.scene(box=F.MID, height="OVERHEAD", post=(0.0, -20.0),
                     shuttle=lambda f: abs(f - C) <= 8 and (f - C) % 3 != 1)
    s = unit_of(frames)["shuttle"]
    detections = sum(1 for r in frames if r["shuttle"])
    assert s["status_counts"]["OBSERVED"] == detections
    assert s["status_counts"].get("INTERPOLATED", 0) > 0
    assert s["status_counts"].get("PREDICTED", 0) > 0
    assert s["non_observed_points_marked_evidence"] == 0
    assert s["observed"]["k"] == detections and s["observed"]["n"] == len(frames)
    assert s["missing_runs_by_length"]["1-2"] >= 5 and s["missing_runs_by_length"]["31+"] == 2
    # the synthetic 6x6 px box at 1280x720 is 4.0 px in the detector's 640x640 frame
    assert s["detected_diameter_640px"]["p50"] == 4.0
    assert s["detected_below_collapse_point"]["value"] == 1.0
    assert s["detected_in_steep_band"]["value"] == 1.0
    assert s["detection_recall"] == "NOT_EVALUATED"


# ==================================================================== 7. racket
def test_07_racket_links_stability_and_no_orientation():
    r = unit_of(F.scene(racket=(0.0, -30.0)))["racket"]
    assert r["orientation"].startswith("UNAVAILABLE")
    assert r["association_accuracy"] == "NOT_EVALUATED" and r["confidence_calibrated"] is False
    assert r["link_states"]["LINKED"] == 90                         # the hitter, every frame
    assert r["player_frames"] == 360
    assert r["not_linked_reasons"]["RACKETS_NEARER_TO_ANOTHER_PLAYER"] > 0
    assert r["steps_above_half_box_height"]["k"] == 0
    assert r["racket_index_changes_same_count"]["k"] == 0
    none = unit_of(F.scene(racket=None))["racket"]
    assert none.get("link_states", {}).get("LINKED", 0) == 0
    assert none["not_linked_reasons"] == {"NO_RACKET_DETECTION": 360}
    assert none["frames_by_racket_count"] == {"0": 90}


# ==================================================================== 8. tracks, provenance
def test_08_track_continuity_and_measured_provenance():
    t = unit_of(F.scene(box_of=lambda tid, f: (600, 450, 680, 640) if tid == 3 and f > C
                        else None))["tracks"]
    assert t["tracks"] == 4 and t["box_jumps_above_half_box_height"] == 1
    assert t["duplicate_id_frames"] == 0
    dup = unit_of(F.scene(extra=lambda f: [F._player(3, (600, 450, 680, 640))]
                          if f == C else []))["tracks"]
    assert dup["duplicate_id_frames"] == 1
    # `recovered` rows are measured (racket links run on them), `predicted` rows are not
    rec = unit_of(F.scene(racket=(0.0, -30.0),
                          prov=lambda tid, f: "recovered" if tid == 3 else "detected"))
    assert rec["tracks"]["row_provenance"] == {"detected": 270, "recovered": 90}
    assert rec["racket"]["link_states"]["LINKED"] == 90
    pred = unit_of(F.scene(racket=(0.0, -30.0),
                           prov=lambda tid, f: "predicted" if tid == 3 else "detected"))
    assert pred["racket"]["player_frames"] == 270
    assert RF.MEASURED_PROVENANCE == ("detected", "recovered")


# ==================================================================== 9. court
def test_09_court_counts_shots_frames_and_anchors_separately():
    # a camera cut 40 frames in; the second shot has no valid court
    frames = F.scene(shot=lambda f: 0 if f < 40 else 1)
    for r in frames[40:]:
        r["court"] = {"valid": False, "homography_image_to_court": None}
    v = unit_of(frames)
    assert v["court"]["shots"] == 2 and v["court"]["shots_with_court"] == 1
    assert v["court"]["frames_in_court_shots"] == 40
    assert v["court"]["anchors_with_court"] == 0                   # the contact is at 48
    p = A.pool([v])["court"]
    assert p["shots_with_court"]["value"] == 0.5 and p["frames_in_court_shots"]["k"] == 40


# ==================================================================== 10. isolation
def test_10_read_only_and_isolated():
    src = open(os.path.join(ROOT, "scripts", "upstream_evidence_audit.py"),
               encoding="utf-8").read()
    banned = re.compile(r"\b(tensorflow|keras|torch|requests|urllib|http\.client|socket|gdown|"
                        r"download|subprocess|cv2|import av|gt_adapters|bfmd_doubles|"
                        r"\.backward\(|optim\.|\.fit\(|\.train\(\)|state_dict)")
    m = banned.search(src)
    assert m is None, m.group(0)
    assert '"video"' not in src and "['video']" not in src           # never reads the path
    uses = re.compile(r"\bupstream_evidence_audit\b")
    own = {os.path.normpath(p) for p in ("scripts/upstream_evidence_audit.py",
                                         "tests/test_upstream_evidence_audit.py",
                                         # 2026-10-23: reuses the audit's loader and anchors
                                         "scripts/court_side_attribution_experiment.py")}
    hits = []
    for top in ("src", "streamlit_app", "player_tracking", "config", "scripts"):
        for dp, dn, fn in os.walk(os.path.join(ROOT, top)):
            dn[:] = [x for x in dn if x != "__pycache__"]
            for f in fn:
                rel = os.path.normpath(os.path.relpath(os.path.join(dp, f), ROOT))
                if f.endswith((".py", ".yaml", ".yml", ".json")) and rel not in own and \
                        uses.search(open(os.path.join(dp, f), encoding="utf-8",
                                         errors="ignore").read()):
                    hits.append(rel)
    assert hits == [], hits
    runner = open(os.path.join(ROOT, "scripts", "contact_stroke_tests.py"),
                  encoding="utf-8").read()
    assert '"tests/test_upstream_evidence_audit.py"' in runner
    from src.contact_events import release_gates as RG
    from src.contact_events import rollout as RO
    assert RO.state()["state"] == "LEGACY_ALL_OFF"
    assert RG.evaluate()["release_state"] == "INTEGRATED_DISABLED"
    cfg = json.load(open(os.path.join(ROOT, "config", "four_player_stroke_research.json"),
                         encoding="utf-8"))
    assert cfg["enabled"] is False


# ==================================================================== 11. reproduction
def _stored_world(d, wrong_player=True, results_tamper=False, stale=True):
    import csv
    import hashlib
    unit = {"SHOT_CONSENSUS": {"attribution": {"attributed": 1, "contacts": 4}, "tp": 3,
                               "fp": 1, "court_plan": {"shots": 3, "with_court": 1}}}
    dry = {"generated_at": "2026-10-10T17:47:05" if stale else "2026-10-12T00:00:00",
           "development_doubles": {"dvd_aaaa0001_1": unit, "dvd_bbbb0002_2": unit},
           "totals": {"SHOT_CONSENSUS": {"attr_known": 2, "attr_contacts": 8, "shots": 6,
                                         "shots_without_court": 4}}}
    p = {k: os.path.join(d, k) for k in A.STORED}
    json.dump(dry, open(p["dry_run"], "w", encoding="utf-8"))
    json.dump({"frames": 4, "detector_candidate_recall": 0.75,
               "production_emitted_recall": 0.5}, open(p["shuttle_audit"], "w",
                                                      encoding="utf-8"))
    with open(p["shuttle_per_gt"], "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["detected", "emitted_by_production"])
        w.writerows([["True", "True"], ["True", "True"], ["True", "False"], ["False", "False"]])
    with open(p["shuttle_per_clip"], "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["clip", "gt", "recall"])
        w.writerows([["a", "2", "1.0"], ["b", "2", "0.5"]])
    detail = ([{"kind": "correct", "truth": 1}] * 3 + [{"kind": "miss", "truth": 2}] +
              ([{"kind": "false_association", "truth": 9}] if wrong_player else []) +
              [{"kind": "false_association", "truth": None},
               {"kind": "correct_rejection", "truth": None},
               {"kind": "gt_excluded", "truth": None}])
    json.dump({"detail": detail}, open(p["racket_revalidation"], "w", encoding="utf-8"))
    res = {"results": {"DOUBLES": {"PRODUCTION": {"precision": {"k": 3, "n": 4},
                                                  "recall": {"k": 3, "n": 5}}}}}
    raw = json.dumps(res).encode()
    open(p["contact_final"], "wb").write(raw)
    sha = hashlib.sha256(raw + (b" " if results_tamper else b"")).hexdigest()
    open(p["contact_final_runs"], "w", encoding="utf-8").write(
        json.dumps({"results_sha256": sha}) + "\n")
    return p


def test_11_baseline_reproduction_from_stored_artifacts():
    with tempfile.TemporaryDirectory() as d:
        r = A.reproduce(_stored_world(d))
        a = r["attribution_coverage"]
        assert a["status"] == "REPRODUCED" and (a["k"], a["n"]) == (2, 8)
        assert a["denominator_includes_false_contacts"] is True
        assert a["rule_changed_since"] is True and "require_motion_agreement" in a["rule_change"]
        assert set(a["by_match"]) == {"aaaa0001", "bbbb0002"}
        assert a["accuracy"] == "NOT_EVALUATED"
        c = r["court_coverage"]
        assert c["status"] == "REPRODUCED" and c["rallies_with_exactly_one_court_shot"] == 2
        assert c["contact_level"].startswith("UNVERIFIED")
        s = r["shuttle_recall"]
        assert s["status"] == "REPRODUCED" and s["detector_candidate"]["k"] == 3
        assert s["production_emitted"]["k"] == 2 and s["per_clip_table_gt"] == 4
        k = r["racket_association"]
        assert k["recall_as_stored"]["value"] == 0.75 and k["recall_corrected"]["value"] == 0.6
        assert k["precision"]["value"] == 0.6 and k["wrong_player_associations"] == 1
        assert r["contact_detection"]["status"] == "VERIFIED_STORED_ONLY"
        assert r["contact_detection"]["recall"] == [3, 5]
    with tempfile.TemporaryDirectory() as d:
        p = _stored_world(d, wrong_player=False, results_tamper=True, stale=False)
        r = A.reproduce(p)
        assert r["racket_association"]["recall_corrected"]["value"] == \
            r["racket_association"]["recall_as_stored"]["value"]
        assert r["contact_detection"]["status"] == "UNVERIFIED"
        assert r["attribution_coverage"]["rule_changed_since"] is False
        dry = json.load(open(p["dry_run"], encoding="utf-8"))
        dry["totals"]["SHOT_CONSENSUS"]["attr_known"] = 3
        json.dump(dry, open(p["dry_run"], "w", encoding="utf-8"))
        assert A.reproduce(p)["attribution_coverage"]["status"] == "MISMATCH"
    # the project's own stored artifacts reproduce the reported figures
    if all(os.path.isfile(v) for v in A.STORED.values()):
        real = A.reproduce()
        a = real["attribution_coverage"]
        assert a["status"] == "REPRODUCED" and (a["k"], a["n"]) == (10, 139)
        assert real["court_coverage"]["shots"] == 43
        assert real["court_coverage"]["shots_without_court"] == 22
        assert real["shuttle_recall"]["detector_candidate"]["k"] == 1254
        assert real["shuttle_recall"]["detector_candidate"]["n"] == 1853
        assert real["racket_association"]["recall_corrected"]["value"] == 0.55
        assert real["contact_detection"]["status"] == "VERIFIED_STORED_ONLY"


# ==================================================================== runner
def _all():
    return sorted((k, v) for k, v in globals().items()
                  if k.startswith("test_") and callable(v))


if __name__ == "__main__":
    for name, fn in _all():
        try:
            fn()
            _PASSED.append(name)
            print(f"  PASS {name}")
        except Exception as exc:                                          # noqa: BLE001
            _FAILED.append(name)
            print(f"  FAIL {name}: {type(exc).__name__}: {exc}")
    print(f"\n{len(_PASSED)} passed, {len(_FAILED)} failed")
    raise SystemExit(1 if _FAILED else 0)
