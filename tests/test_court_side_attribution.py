"""
Court-side-aware hitter attribution - the research CANDIDATE rule
(src/stroke_doubles/research_court_side_attribution.py) and its diagnostic experiment
(scripts/court_side_attribution_experiment.py). DIAGNOSTIC_ONLY.

    python tests/test_court_side_attribution.py      (or pytest)

Synthetic only: invented four-player rallies built in memory and written to temporary
folders. No dataset, label file or video is read, and no model is loaded. These tests prove the
candidate changes ONLY what it declares, keeps every safeguard, and never touches the original
attribution - never that any hitter is right. Higher coverage is not accuracy.
"""
from __future__ import annotations

import copy
import hashlib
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
import test_upstream_evidence_audit as TU                                  # noqa: E402
from src.contact_events import doubles_attribution as DA                   # noqa: E402
from src.stroke_doubles import pipeline as P                               # noqa: E402
from src.stroke_doubles import research_court_side_attribution as CS       # noqa: E402

_PASSED, _FAILED = [], []
C = F.C
FAR_OVERLAP = TU.FAR_OVERLAP            # a far-half player whose box touches the hitter's
NEAR_OVERLAP = TU.NEAR_OVERLAP          # the near partner, overlapping the hitter
NEAR_NET = (310, 300, 401, 445)         # a far-half player whose feet are near the net line
SLOW = (0.0, -6.0)                      # (its wrist stays out of reach of a slow shuttle)
SAME_SIDE = (310, 420, 402, 610)        # the near partner touching the hitter, wrists far away
EMPTY = (600, 450, 680, 640)
DA_FILE = os.path.join(ROOT, "src", "contact_events", "doubles_attribution.py")


def _load(name, rel):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, rel))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


X = _load("court_side_attribution_experiment", "scripts/court_side_attribution_experiment.py")


def _sha(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def judge(frames, side=None, cfg=None, mutate_ctx=None):
    """(original record, candidate record) at the contact frame. The original comes from the
    unchanged production rule; it must be identical before and after the candidate runs."""
    pipe = P.DoublesStrokePipeline(config=dict(P.DEFAULTS), backend=None)
    ctx = pipe.build_context(frames, F.DOUBLES)
    if mutate_ctx:
        mutate_ctx(ctx)
    hit = {"event_id": "a%d" % C, "frame_index": C, "contact_status": "TURN_ANCHOR",
           "side": side, "contact_time_s": None}
    orig = pipe.attribute_hitter(hit, ctx)
    snap = copy.deepcopy(orig)
    rec = CS.evaluate(ctx, hit, orig, cfg)
    assert orig == snap, "the original record was modified"
    assert rec["label"] == "DIAGNOSTIC_ONLY" and rec["accuracy"] == "NOT_EVALUATED"
    for k in ("attribution", "track_id", "unknown_reasons", "uncertainty_status"):
        assert rec["original"][k] == orig[k], k
    return orig, rec


def unchanged(orig, rec, outcome=None, category=None):
    assert rec["changed"] is False and rec["difference_reason"] is None
    assert rec["candidate"]["attribution"] == orig["attribution"]
    assert rec["candidate"]["track_id"] == orig["track_id"]
    assert rec["candidate"]["unknown_reasons"] == orig["unknown_reasons"]
    if outcome:
        assert rec["outcome"] == outcome, (rec["outcome"], rec["provenance"])
    if category:
        assert rec["category"] == category, rec["category"]
    return rec


# ==================================================================== 1. the one change
def test_01_far_side_overlap_on_a_validated_court_is_a_candidate_only_change():
    for side in (None, "bottom"):
        orig, rec = judge(F.scene(others={**F.OTHERS, 1: FAR_OVERLAP}), side=side)
        assert orig["attribution"] == "UNKNOWN" and orig["unknown_reasons"] == [DA.U_OVERLAP]
        assert rec["changed"] is True and rec["outcome"] == CS.O_APPLIED
        assert rec["category"] == CS.CAT_FAR
        assert rec["candidate"]["attribution"] == "TRACK" and rec["candidate"]["track_id"] == 3
        assert rec["candidate"]["unknown_reasons"] == [] and rec["candidate"]["confidence"] is None
        assert "opposite half of a validated court" in rec["difference_reason"]
        pv = rec["provenance"]
        assert pv["court"]["status"] == "COURT_AVAILABLE" and pv["court"]["net_y"] == 0.5
        assert pv["court"]["net_y_source"] == "UNIT_COURT_MIDLINE"
        assert pv["hitter"]["track_id"] == 3 and pv["hitter"]["side"] == "NEAR"
        assert [(p["track_id"], p["side"], p["relation"]) for p in pv["partners"]] == [
            (1, "FAR", "OPPOSITE")]
        assert pv["partners"][0]["overlap_frames"] and pv["track_breaks_near_contact"] == []
        assert all(q["provenance"] in ("detected", "recovered")
                   for q in pv["partners"][0]["positions"])
    # the summary counts it as a candidate-only gain and never as accuracy
    s = CS.summarise([rec])
    assert s["original_coverage"]["k"] == 0 and s["candidate_coverage"]["k"] == 1
    assert s["gained"] == 1 and s["lost"] == 0 and s["accuracy"] == "NOT_EVALUATED"
    assert s["coverage_is_not_accuracy"] is True and s["label"] == "DIAGNOSTIC_ONLY"
    # an attribution the original already made is left exactly as it was
    orig, rec2 = judge(F.scene())
    unchanged(orig, rec2, CS.O_ALREADY, CS.CAT_ATTRIBUTED)
    assert orig["attribution"] == "TRACK"
    _, rec3 = judge(F.scene(others={**F.OTHERS, 4: SAME_SIDE}))
    s = CS.summarise([rec, rec2, rec3])
    assert (s["original_coverage"]["k"], s["candidate_coverage"]["k"], s["n"]) == (1, 2, 3)
    assert s["gained"] == 1 and s["lost"] == 0
    assert s["categories"] == {CS.CAT_FAR: 1, CS.CAT_ATTRIBUTED: 1, CS.CAT_SAME: 1}
    assert s["original_reasons"] == {DA.U_OVERLAP: 2} and s["candidate_reasons"] == {
        DA.U_OVERLAP: 1}


# ==================================================================== 2. court required
def test_02_invalid_or_absent_court_never_bypasses_the_overlap_safeguard():
    frames = F.scene(others={**F.OTHERS, 1: FAR_OVERLAP}, valid=False)
    orig, rec = judge(frames)
    assert orig["unknown_reasons"] == [DA.U_OVERLAP]
    unchanged(orig, rec, CS.O_NO_COURT, CS.CAT_UNCERTAIN)
    # a court the plan rejected (here: flipped, near baseline above far baseline)
    flipped = [[210.0, 680.0], [1070.0, 680.0], [900.0, 320.0], [380.0, 320.0]]
    frames = F.scene(others={**F.OTHERS, 1: FAR_OVERLAP})
    for r in frames:
        r["court"]["homography_image_to_court"] = F._hom(flipped)
    orig, rec = judge(frames)
    unchanged(orig, rec, CS.O_NO_COURT)
    # the court removed from the context after the plan accepted it
    orig, rec = judge(F.scene(others={**F.OTHERS, 1: FAR_OVERLAP}),
                      mutate_ctx=lambda ctx: ctx.courts.clear())
    unchanged(orig, rec, CS.O_NO_COURT)

    # the plan says the shot has no court although a court object is present: no bypass
    def unavailable(ctx):
        for s in ctx.plan["shots"]:
            s["status"] = "COURT_UNAVAILABLE"
    orig, rec = judge(F.scene(others={**F.OTHERS, 1: FAR_OVERLAP}), mutate_ctx=unavailable)
    unchanged(orig, rec, CS.O_NO_COURT)

    # a plan court carrying a quality flag: refused by default, allowed only when asked
    def flag(ctx):
        for s in ctx.plan["shots"]:
            s["quality_flags"] = ["MINORITY_OF_VALID_FRAMES_ACCEPTED"]
    orig, rec = judge(F.scene(others={**F.OTHERS, 1: FAR_OVERLAP}), mutate_ctx=flag)
    unchanged(orig, rec, CS.O_QUALITY, CS.CAT_FAR)
    orig, rec = judge(F.scene(others={**F.OTHERS, 1: FAR_OVERLAP}), mutate_ctx=flag,
                      cfg={"reject_court_quality_flags": False})
    assert rec["changed"] is True


# ==================================================================== 3. same side
def test_03_same_side_overlap_behaviour_is_unchanged():
    orig, rec = judge(F.scene(others={**F.OTHERS, 4: SAME_SIDE}))
    assert orig["unknown_reasons"] == [DA.U_OVERLAP]
    unchanged(orig, rec, CS.O_SAME, CS.CAT_SAME)
    assert [p["relation"] for p in rec["provenance"]["partners"]] == ["SAME"]
    # a same-side AND a far-side overlapping player: the same-side one keeps the refusal
    orig, rec = judge(F.scene(others={**F.OTHERS, 1: FAR_OVERLAP, 4: SAME_SIDE}))
    assert orig["unknown_reasons"] == [DA.U_OVERLAP]
    unchanged(orig, rec, CS.O_SAME, CS.CAT_SAME)
    rel = sorted(p["relation"] for p in rec["provenance"]["partners"])
    assert rel == ["OPPOSITE", "SAME"]


# ==================================================================== 4. uncertain sides
def test_04_uncertain_positions_keep_the_refusal():
    # the overlapping far player is a Kalman-predicted box: not a measured position
    orig, rec = judge(F.scene(others={**F.OTHERS, 1: FAR_OVERLAP},
                              prov=lambda tid, f: "predicted" if tid == 1 else "detected"))
    unchanged(orig, rec, CS.O_UNCERTAIN, CS.CAT_UNCERTAIN)
    probs = rec["provenance"]["partners"][0]["problems"]
    assert probs and all(p.startswith(CS.P_PREDICTED) for p in probs)
    # the overlapping player stands near the net line: side uncertain at the default margin...
    orig, rec = judge(F.scene(others={**F.OTHERS, 1: NEAR_NET}, post=SLOW))
    assert orig["unknown_reasons"] == [DA.U_OVERLAP]
    unchanged(orig, rec, CS.O_UNCERTAIN, CS.CAT_UNCERTAIN)
    assert any(p.startswith(CS.P_NEAR_NET) for p in rec["provenance"]["partners"][0]["problems"])
    # ...and decidable only when the margin is removed (the experiment's sensitivity sweep)
    _, rec0 = judge(F.scene(others={**F.OTHERS, 1: NEAR_NET}, post=SLOW),
                    cfg={"side_margin": 0.0})
    assert rec0["changed"] is True
    # a margin wider than the HITTER's distance from the net makes the hitter uncertain
    _, wide = judge(F.scene(others={**F.OTHERS, 1: FAR_OVERLAP}), cfg={"side_margin": 0.2})
    unchanged(_, wide, CS.O_UNCERTAIN)
    assert wide["provenance"]["hitter"]["side"] is None
    # side_of: absent frames, positions off the court, a side change
    court = type("Court", (), {"net_y": 0.5})()
    s = CS.side_of([{"frame": 1, "provenance": "detected", "court_xy": [0.5, 0.2]},
                    {"frame": 2, "provenance": "detected", "court_xy": [0.5, 0.8]},
                    {"frame": 3, "provenance": "detected", "court_xy": [3.0, 0.8]},
                    {"frame": 4, "provenance": "detected", "court_xy": None}],
                   [1, 2, 3, 4, 5], court, CS.DEFAULT_CONFIG)
    kinds = {p.split("@")[0] for p in s["problems"]}
    assert s["side"] is None and kinds == {CS.P_SIDE_CHANGES, CS.P_OUTSIDE, CS.P_NO_COURT_XY,
                                           CS.P_ABSENT}, kinds
    ok = CS.side_of([{"frame": 1, "provenance": "recovered", "court_xy": [0.5, 0.2]}], [1],
                    court, CS.DEFAULT_CONFIG)
    assert ok["side"] == CS.FAR and ok["problems"] == []


# ==================================================================== 5. other reasons
def test_05_other_refusal_reasons_are_never_overridden():
    # overlap AND a cold tracker (the run starts after a frame gap)
    gap = [r for r in F.scene(others={**F.OTHERS, 1: FAR_OVERLAP}, contact=20)
           if r["frame_index"] != 9]
    pipe = P.DoublesStrokePipeline(config=dict(P.DEFAULTS), backend=None)
    ctx = pipe.build_context(gap, F.DOUBLES)
    hit = {"event_id": "g", "frame_index": 20, "contact_status": "TURN_ANCHOR", "side": None,
           "contact_time_s": None}
    orig = pipe.attribute_hitter(hit, ctx)
    rec = CS.evaluate(ctx, hit, orig)
    assert set(orig["unknown_reasons"]) == {DA.U_OVERLAP, DA.U_COLD}
    unchanged(orig, rec, CS.O_OTHER, CS.CAT_OTHER)
    assert rec["provenance"]["overlap_among_reasons"] is True
    # the TRUE hitter's wrists hidden: the original's nearest visible wrist is now the far
    # player's, and its only refusal is the overlap. The candidate must NOT name the far
    # player: the occluded near player (no wrist evidence) cannot be ruled out
    orig, rec = judge(F.scene(others={**F.OTHERS, 1: FAR_OVERLAP},
                              conf=lambda tid, f: {9: 0.1, 10: 0.1} if tid == 3 else None))
    assert orig["unknown_reasons"] == [DA.U_OVERLAP]
    row = [r for r in orig["evidence_refs"]["players_considered"] if r["track_id"] == 3][0]
    assert row["why_not"] == "NO_WRIST_AT_SHUTTLE_FRAMES"
    unchanged(orig, rec, CS.O_PARTNER_WRIST, CS.CAT_FAR)
    assert rec["provenance"]["overlapping_players_without_wrist_evidence"] == [3]
    assert rec["provenance"]["hitter"]["track_id"] == 1      # what it would have named
    # no shuttle near the contact: no reach evidence at all
    orig, rec = judge(F.scene(others={**F.OTHERS, 1: FAR_OVERLAP}, shuttle=lambda f: False))
    unchanged(orig, rec, CS.O_OTHER)
    # synthetic originals: any reason set other than the overlap alone is repeated verbatim
    for reasons in ([DA.U_OVERLAP, DA.U_AMBIGUOUS], [DA.U_OVERLAP, DA.U_MOTION_CONFLICT],
                    [DA.U_NO_REACH], [DA.U_OVERLAP, DA.U_NO_WRIST], [DA.U_SIDE]):
        fake = {"attribution": "UNKNOWN", "track_id": None, "unknown_reasons": reasons,
                "evidence_refs": {"players_considered": []}}
        r = CS.evaluate(None, {"frame_index": C, "event_id": "x"}, fake)
        assert r["changed"] is False and r["candidate"]["unknown_reasons"] == reasons
        assert r["outcome"] == CS.O_OTHER


# ==================================================================== 6. track switches
def test_06_a_track_switch_near_the_contact_keeps_the_refusal():
    orig, rec = judge(F.scene(others={**F.OTHERS, 1: FAR_OVERLAP},
                              box_of=lambda tid, f: EMPTY if tid == 3 and f > C else None))
    assert orig["unknown_reasons"] == [DA.U_OVERLAP]
    unchanged(orig, rec, CS.O_TRACK, CS.CAT_FAR)
    assert rec["provenance"]["track_breaks_near_contact"] == [3]
    # a duplicated id on the overlapping player at the contact: the same refusal
    orig, rec = judge(F.scene(others={**F.OTHERS, 1: FAR_OVERLAP},
                              extra=lambda f: [F._player(1, (1100, 250, 1160, 400))]
                              if f == C else []))
    assert rec["changed"] is False
    assert rec["outcome"] in (CS.O_TRACK, CS.O_UNCERTAIN, CS.O_OTHER), rec["outcome"]


# ==================================================================== 7. reproducible
def _world(d, frames):
    plan, dry, perc = TU._write_world(d, frames)
    stored = os.path.join(d, "stored_audit.json")
    TU.A.run(stored, plan, dry, perc, used={}, stored=False)
    return plan, dry, perc, stored


def test_07_original_outputs_are_reproducible_and_unmodified():
    da_before = _sha(DA_FILE)
    cfg_before = copy.deepcopy(DA.DEFAULT_CONFIG)
    frames = F.scene(others={**F.OTHERS, 1: FAR_OVERLAP})
    with tempfile.TemporaryDirectory() as d:
        plan, dry, perc, stored = _world(d, frames)
        stored_sha = _sha(stored)
        kw = dict(seeds=2, plan_path=plan, dry_run_path=dry, perc=perc, used={},
                  stored_audit=stored, sigmas=(0.5,), margins=(0.05,))
        a = X.run(os.path.join(d, "a.json"), **kw)
        b = X.run(os.path.join(d, "b.json"), **kw)
        assert a == b and open(os.path.join(d, "a.json"), "rb").read() == \
            open(os.path.join(d, "b.json"), "rb").read()
        assert a["reproduction"]["status"] == "ORIGINAL_REPRODUCED"
        assert a["reproduction"]["compared"] == 1 and a["reproduction"]["mismatches"] == 0
        assert _sha(stored) == stored_sha                       # the stored audit untouched
        assert a["summary"]["gained"] == 1 and a["gained_cases"][0]["candidate_track"] == 3
        assert len(a["gained_cases"]) == 1 and a["gained_cases"][0]["hitter_side"] == "NEAR"
        (m, row), = a["by_match"].items()
        assert row["original"]["k"] == 0 and row["candidate"]["k"] == 1 and row["anchors"] == 1
        assert a["label"] == "DIAGNOSTIC_ONLY" and a["accuracy"] == "NOT_EVALUATED"
        assert "not evidence of higher accuracy" in a["statement"]
        assert a["anchors_are_contacts"] is False
        # a stored audit that disagrees is reported, never silently accepted
        doc = json.load(open(stored, encoding="utf-8"))
        doc["per_unit"][0]["anchors"][0]["attribution"] = "TRACK"
        json.dump(doc, open(stored, "w", encoding="utf-8"))
        bad = X.run(None, **{**kw, "stored_audit": stored})
        assert bad["reproduction"]["status"] == "MISMATCH"
        assert X.run(None, **{**kw, "stored_audit": os.path.join(d, "absent.json")})[
            "reproduction"]["status"] == "NO_STORED_AUDIT"
    # the gained-case list holds candidate-only changes and nothing else
    o1, r1 = judge(F.scene(others={**F.OTHERS, 1: FAR_OVERLAP}))
    o2, r2 = judge(F.scene(others={**F.OTHERS, 4: SAME_SIDE}))
    unit = type("U", (), {"unit": {"unit_id": "u1", "match_ref": "m1"}})()
    cases = X.gained_cases([unit], {"u1": [{"original_record": o1, "candidate": r1},
                                           {"original_record": o2, "candidate": r2}]})
    assert len(cases) == 1 and cases[0]["frame"] == C and cases[0]["candidate_track"] == 3
    assert cases[0]["partners"][0]["side"] == "FAR" and cases[0]["match_ref"] == "m1"
    assert _sha(DA_FILE) == da_before and DA.DEFAULT_CONFIG == cfg_before
    src = open(os.path.join(ROOT, "src", "stroke_doubles",
                            "research_court_side_attribution.py"), encoding="utf-8").read()
    assert not re.search(r"\bDA\.[A-Za-z_]+\s*=[^=]", src), "the candidate assigns into DA"
    assert "def attribute(" not in src


# ==================================================================== 8. nothing else read
def test_08_no_video_label_or_model_is_read_and_only_the_output_is_written():
    root = os.path.normcase(os.path.abspath(ROOT))
    seen, armed = [], [True]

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
                seen.append(("read", full))
            writing = (isinstance(mode, str) and any(c in mode for c in "wax+")) or \
                bool(isinstance(flags, int) and flags & (os.O_WRONLY | os.O_RDWR |
                                                         os.O_APPEND | os.O_CREAT))
            if writing and full.startswith(root):
                seen.append(("write", full))
        elif event == "socket.connect":
            seen.append(("network", ""))
    before = set(sys.modules)
    with tempfile.TemporaryDirectory() as d:
        plan, dry, perc, stored = _world(d, F.scene(others={**F.OTHERS, 1: FAR_OVERLAP}))
        out = os.path.join(d, "out", "experiment.json")
        sys.addaudithook(hook)
        try:
            doc = X.run(out, seeds=1, plan_path=plan, dry_run_path=dry, perc=perc, used={},
                        stored_audit=stored, sigmas=(0.5,), margins=(0.05,))
        finally:
            armed[0] = False                 # an audit hook cannot be removed; it is disarmed
        assert os.path.isfile(out)
    assert seen == [], seen[:5]
    for m in ("src.contact_events.gt_adapters", "torch", "cv2", "av"):
        assert m not in set(sys.modules) - before, m
    assert doc["labels_used"] is False and doc["models_loaded"] is False
    assert doc["videos_opened"] is False and "never_opened.mp4" not in json.dumps(doc)


# ==================================================================== 9. sensitivity
def test_09_sensitivity_to_missing_and_noisy_court_geometry():
    with tempfile.TemporaryDirectory() as d:
        plan, dry, perc, stored = _world(d, F.scene(others={**F.OTHERS, 1: FAR_OVERLAP}))
        doc = X.run(None, seeds=3, plan_path=plan, dry_run_path=dry, perc=perc, used={},
                    stored_audit=stored, sigmas=(0.5, 5000.0), margins=(0.0, 0.05, 0.2))
    s = doc["sensitivity"]
    assert s["base_gained"] == 1
    assert s["no_court"]["gained"] == 0                       # no court -> nothing bypassed
    small, huge = s["court_jitter_px"]["0.5"], s["court_jitter_px"]["5000.0"]
    assert small["gained_min"] == 1 and small["courts_rejected_after_jitter"] == 0
    assert huge["courts_rejected_after_jitter"] == 3 and huge["gained_max"] == 0
    assert small["original_answers_unchanged"] is True
    assert s["side_margin"]["0.0"]["gained"] == 1 and s["side_margin"]["0.2"]["gained"] == 0
    assert s["court_quality_flags_allowed"]["gained"] == 1


# ==================================================================== 10. isolation
def test_10_isolated_no_training_and_no_gate_change():
    from src.contact_events import release_gates as RG
    from src.contact_events import rollout as RO
    assert RO.state()["state"] == "LEGACY_ALL_OFF"
    assert RG.evaluate()["release_state"] == "INTEGRATED_DISABLED"
    for name in ("four_player_stroke_research.json", "doubles_stroke_classification.json",
                 "stroke_classification.json"):
        assert json.load(open(os.path.join(ROOT, "config", name), encoding="utf-8"))[
            "enabled"] is False, name
    uses = re.compile(r"\bresearch_court_side_attribution\b|"
                      r"\bcourt_side_attribution_experiment\b")
    own = {os.path.normpath(p) for p in ("scripts/court_side_attribution_experiment.py",
                                         "tests/test_court_side_attribution.py",
                                         "src/stroke_doubles/research_court_side_attribution.py",
                                         # 2026-10-23: the frozen validation protocol runs the
                                         # candidate beside the original (never in production)
                                         "src/stroke_doubles/court_side_validation.py")}
    hits = []
    # every code path that could reach production; test files name it only in allow-lists.
    # The folders are DISCOVERED (tests/repo_layout.py): every top-level code folder, named
    # by none, so a folder added later is scanned too
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import repo_layout as RL
    tops = RL.code_tops()
    RL.check_coverage(tops)
    for top in tops:
        for dp, dn, fn in os.walk(os.path.join(ROOT, top)):
            dn[:] = [x for x in dn if x != "__pycache__"]
            for f in fn:
                rel = os.path.normpath(os.path.relpath(os.path.join(dp, f), ROOT))
                if f.endswith((".py", ".yaml", ".yml", ".json")) and rel not in own and \
                        uses.search(open(os.path.join(dp, f), encoding="utf-8",
                                         errors="ignore").read()):
                    hits.append(rel)
    assert hits == [], hits
    banned = re.compile(r"\b(tensorflow|keras|torch|requests|urllib|http\.client|socket|gdown|"
                        r"download|subprocess|cv2|import av|gt_adapters|\.backward\(|optim\.|"
                        r"\.fit\(|\.train\(\)|state_dict)")
    for rel in sorted(own - {os.path.normpath("tests/test_court_side_attribution.py")}):
        m = banned.search(open(os.path.join(ROOT, rel), encoding="utf-8").read())
        assert m is None, (rel, m.group(0))
    runner = open(os.path.join(ROOT, "scripts", "contact_stroke_tests.py"),
                  encoding="utf-8").read()
    assert '"tests/test_court_side_attribution.py"' in runner
    assert CS.config_problems({"side_margin": -1, "nope": 1,
                               "reject_court_quality_flags": "yes"}) == [
        "SETTING_NOT_A_NON_NEGATIVE_NUMBER:side_margin", "UNKNOWN_SETTING:nope",
        "SETTING_NOT_A_BOOLEAN:reject_court_quality_flags"]
    assert CS.config_problems(dict(CS.DEFAULT_CONFIG)) == []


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
