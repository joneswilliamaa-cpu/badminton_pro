"""
The serve collection and integration gates.

THE FAILURE THIS SUITE EXISTS TO CATCH
    A pipeline that looks like it works because it refuses everything. Both gates here are
    currently refusing 100% of input, which is the correct behaviour and also the state in
    which a broken gate is invisible. So every refusal test has a matching test that feeds
    the gate something that OUGHT to pass, and asserts it passes.

    The synthetic declarations and decisions below are constructed in memory and never
    written to config/ or data/. A test that wrote a declaration would be fabricating exactly
    the human judgement the gate exists to require.
"""
import copy
import hashlib
import io
import json
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import scripts.collect_serve_candidates as CC     # noqa: E402
import scripts.integrate_serve_annotations as SI  # noqa: E402

# The REAL split folder (data/production/manifest/), captured before any test can patch it.
REAL_SPLIT_DIR = SI.OUT_DIR
_ORIGINAL_READ = SI.read_jsonl


def _folder_state(path, deep=False):
    """file name -> (size, sha256) when deep, else (size, mtime_ns), for every file in `path`.
    Used to prove a test left the real production manifest folder exactly as it found it."""
    out = {}
    if os.path.isdir(path):
        for name in sorted(os.listdir(path)):
            full = os.path.join(path, name)
            if not os.path.isfile(full):
                continue
            if deep:
                h = hashlib.sha256()
                with open(full, "rb") as fh:
                    for chunk in iter(lambda: fh.read(1 << 20), b""):
                        h.update(chunk)
                out[name] = (os.path.getsize(full), h.hexdigest())
            else:
                st = os.stat(full)
                out[name] = (st.st_size, st.st_mtime_ns)
    return out

_PASSED = []
_FAILED = []


def check(name):
    def wrap(fn):
        try:
            fn()
            _PASSED.append(name)
        except AssertionError as exc:
            _FAILED.append(f"  FAIL  {name}: {exc}")
        except Exception as exc:                                  # noqa: BLE001
            _FAILED.append(f"  FAIL  {name}: {type(exc).__name__}: {exc}")
        return fn
    return wrap


def load(path):
    with io.open(path, encoding="utf-8") as fh:
        return json.load(fh)


RIGHTS = load(CC.RIGHTS_PATH)
PROTOCOL = load(CC.PROTOCOL_PATH)
TAXONOMY = SI.TAXONOMY


def a_clearing_declaration():
    """A declaration that SHOULD clear the rights gate. Never written to disk."""
    return {
        "video_path": "synthetic_cleared.mp4",
        "video_sha256": "a" * 64,
        "declared_by": "A Real Person",
        "declared_at": "2026-09-24T00:00:00+00:00",
        "rights_basis": "SELF_RECORDED_OWN_EQUIPMENT",
        "rights_evidence": "recorded by the declarant on their own camera at their own club",
        "commercial_training_permitted": True,
        "deployment_permitted": True,
        "derived_clip_redistribution_permitted": True,
        "third_party_upload_permitted": True,
        "player_consent_obtained": True,
        "player_consent_evidence": "signed consent forms, ref CONSENT-2026-001",
        "match_id": "SYN_MATCH_01",
        "session_id": "SYN_SESSION_01",
        "camera_id": "cam_baseline",
        "match_format": "singles",
    }


def gate_with(declarations):
    """Run the rights gate against an in-memory declaration list."""
    doc = copy.deepcopy(RIGHTS)
    doc["declarations"] = declarations
    original = CC.load

    def fake_load(path):
        if os.path.abspath(path) == os.path.abspath(CC.RIGHTS_PATH):
            return doc
        return original(path)

    CC.load = fake_load
    try:
        return CC.eligible_videos()
    finally:
        CC.load = original


def an_approved_serve(label="high_serve", frame=500):
    """A serve decision that SHOULD survive integration."""
    return {
        "sample_id": "sv_synthetic_%s_%d" % (label, frame),
        "event_key": "ev_synthetic_%s_%d" % (label, frame),
        "video_id": "synthetic_cleared",
        "video_sha256": "a" * 64,
        "match_id": "SYN_MATCH_01",
        "session_id": "SYN_SESSION_01",
        "camera_id": "cam_baseline",
        "match_format": "singles",
        "player_id": "SYN_PLAYER_01",
        "contact_frame": frame,
        "fps": 30.0,
        "timestamp": round(frame / 30.0, 3),
        "window_start": frame - 15,
        "window_end": frame + 15,
        "window_frames": 31,
        "temporal_window_constructible": True,
        "video_frame_count": 10000,
        "stroke_label": label,
        "source": "SELF_RECORDED_OWN_EQUIPMENT",
        "source_license": "SELF_RECORDED_OWN_EQUIPMENT",
        "provenance_status": "VERIFIED",
        "annotation_status": "APPROVED",
        "reviewer_id": "a-real-reviewer",
        "taxonomy_version": SI.TAXONOMY_VERSION,
    }


def integrate_with(decisions, base=None):
    """Run integration against in-memory decisions and an optional in-memory base.

    Split files go to a temporary folder. Until 2026-10-12 they went to the real
    data/production/manifest/, so every regression run left two SYNTHETIC serves in a real
    train.jsonl (test_20) - a synthetic label in a real dataset path."""
    import tempfile
    original, out_dir = SI.read_jsonl, SI.OUT_DIR

    def fake(path):
        if os.path.abspath(path) == os.path.abspath(SI.SERVE_DECISIONS):
            return decisions
        if base is not None and os.path.abspath(path) == os.path.abspath(SI.BASE_MANIFEST):
            return base
        return original(path)

    # sha256, not (size, mtime): a same-size rewrite inside one filesystem timestamp tick leaves
    # size and mtime unchanged (measured 2026-10-12: 343 of 500 such rewrites were invisible to
    # the fast state on this machine). See test_23.
    before = _folder_state(REAL_SPLIT_DIR, deep=True)
    SI.read_jsonl = fake
    try:
        with tempfile.TemporaryDirectory(prefix="serve_splits_") as tmp:
            SI.OUT_DIR = tmp
            result = SI.integrate(verbose=False)
    finally:
        SI.read_jsonl, SI.OUT_DIR = original, out_dir
    assert _folder_state(REAL_SPLIT_DIR, deep=True) == before, (
        "the real data/production/manifest/ folder changed while a test ran")
    return result


# ------------------------------------------------------------------- taxonomy
@check("test_01_taxonomy_is_frozen_at_nine_and_unchanged")
def _t01():
    assert TAXONOMY == ["smash", "drop", "clear", "drive", "lift", "net_shot",
                        "high_serve", "flick_serve", "low_serve"], TAXONOMY
    assert len(set(TAXONOMY)) == 9
    prod = load(os.path.join(HERE, "config", "stroke_taxonomy.dataset.json"))
    assert prod["classes"] == TAXONOMY, "the dataset taxonomy drifted from the integrator's"
    banned = set(prod["forbidden_production_classes"]["labels"])
    assert not (set(TAXONOMY) & banned), sorted(set(TAXONOMY) & banned)
    for forbidden in ("serve", "generic_serve", "long_serve", "short_serve",
                      "block", "push", "press", "net_kill"):
        assert forbidden not in TAXONOMY, forbidden


@check("test_02_collection_targets_only_the_two_missing_classes")
def _t02():
    assert PROTOCOL["classes_being_collected"] == ["high_serve", "low_serve"]
    assert SI.SERVE_TARGETS == ("high_serve", "low_serve")
    # flick_serve must stay separate and must not be a collection target
    assert "flick_serve" not in SI.SERVE_TARGETS
    assert "flick_serve" in PROTOCOL["classes_explicitly_not_collected"]


# --------------------------------------------------------------- rights gate
@check("test_03_an_empty_declaration_blocks_all_collection")
def _t03():
    gate = gate_with([])
    assert gate["declaration_state"] == "EMPTY", gate["declaration_state"]
    assert gate["eligible"] == []
    # and the real file on disk is in that state, with nothing invented into it
    assert (RIGHTS.get("declarations") or []) == [], (
        "a declaration appeared in the real rights file; the agent must not write one")


@check("test_04_the_rights_gate_ADMITS_a_clearing_declaration")
def _t04():
    gate = gate_with([a_clearing_declaration()])
    assert len(gate["eligible"]) == 1, gate["refused"]
    assert gate["declaration_state"] == "ELIGIBLE", gate["declaration_state"]
    assert not gate["refused"], gate["refused"]


@check("test_05_every_rights_clause_is_independently_load_bearing")
def _t05():
    for field, bad in (("commercial_training_permitted", False),
                       ("commercial_training_permitted", "UNKNOWN"),
                       ("deployment_permitted", False),
                       ("player_consent_obtained", False),
                       ("player_consent_obtained", "UNKNOWN"),
                       ("rights_evidence", ""),
                       ("declared_by", ""),
                       ("video_sha256", None)):
        d = a_clearing_declaration()
        d[field] = bad
        gate = gate_with([d])
        assert not gate["eligible"], "clause %s=%r did not block" % (field, bad)


@check("test_06_availability_is_not_permission")
def _t06():
    for basis in RIGHTS["rights_basis_values_explicitly_not_accepted"]:
        d = a_clearing_declaration()
        d["rights_basis"] = basis
        gate = gate_with([d])
        assert not gate["eligible"], "%s was accepted as a rights basis" % basis
        reasons = " ".join(gate["refused"][0]["refusal_reasons"])
        assert basis in reasons, reasons
    # the refused list must actually contain the things it claims to refuse
    for name in ("DOWNLOADED_FROM_YOUTUBE", "BROADCAST_RECORDING", "PUBLICLY_AVAILABLE"):
        assert name in RIGHTS["rights_basis_values_explicitly_not_accepted"], name


@check("test_07_collection_refuses_to_run_with_no_cleared_video")
def _t07():
    report = CC.collect(verbose=False)
    assert report["status"] == "RIGHTS_GATE_BLOCKED", report["status"]
    assert report["candidates_collected"] == 0
    assert not report["candidates"]


# ------------------------------------------------------------ temporal window
@check("test_08_the_window_is_31_frames_centred_on_contact")
def _t08():
    assert CC.WINDOW == 31, CC.WINDOW
    assert (CC.PRE, CC.POST) == (15, 15)
    row = CC.candidate_row(
        video_id="v", video_path="v.mp4", video_sha256="a" * 64, match_id="m",
        session_id="s", player_id="p", contact_frame=500, fps=30.0,
        total_frames=10000, source="SELF_RECORDED_OWN_EQUIPMENT",
        source_license="SELF_RECORDED_OWN_EQUIPMENT", camera_id="c",
        match_format="singles", contact_confidence=0.9, contact_status="DETECTED")
    assert row["window_start"] == 485 and row["window_end"] == 515
    assert row["window_end"] - row["window_start"] == 30
    assert row["temporal_window_constructible"] is True
    assert not row["blocking_reasons"], row["blocking_reasons"]


@check("test_09_a_window_that_cannot_be_cut_is_refused")
def _t09():
    common = dict(video_id="v", video_path="v.mp4", video_sha256="a" * 64, match_id="m",
                  session_id="s", player_id="p", fps=30.0,
                  source="SELF_RECORDED_OWN_EQUIPMENT",
                  source_license="SELF_RECORDED_OWN_EQUIPMENT", camera_id="c",
                  match_format="singles", contact_confidence=0.9,
                  contact_status="DETECTED")
    near_start = CC.candidate_row(contact_frame=5, total_frames=10000, **common)
    assert not near_start["temporal_window_constructible"]
    near_end = CC.candidate_row(contact_frame=9995, total_frames=10000, **common)
    assert not near_end["temporal_window_constructible"]
    no_total = CC.candidate_row(contact_frame=500, total_frames=None, **common)
    assert not no_total["temporal_window_constructible"]


@check("test_10_wrong_frame_rate_is_flagged_not_silently_accepted")
def _t10():
    row = CC.candidate_row(
        video_id="v", video_path="v.mp4", video_sha256="a" * 64, match_id="m",
        session_id="s", player_id="p", contact_frame=500, fps=59.94,
        total_frames=10000, source="SELF_RECORDED_OWN_EQUIPMENT",
        source_license="SELF_RECORDED_OWN_EQUIPMENT", camera_id="c",
        match_format="singles", contact_confidence=0.9, contact_status="DETECTED")
    assert any("fps" in r for r in row["blocking_reasons"]), row["blocking_reasons"]
    assert PROTOCOL["recording_specification"]["fps_required"] == 30


@check("test_11_a_detector_miss_becomes_CONTACT_REVIEW_REQUIRED_not_a_guess")
def _t11():
    row = CC.candidate_row(
        video_id="v", video_path="v.mp4", video_sha256="a" * 64, match_id="m",
        session_id="s", player_id=None, contact_frame=None, fps=30.0,
        total_frames=10000, source="SELF_RECORDED_OWN_EQUIPMENT",
        source_license="SELF_RECORDED_OWN_EQUIPMENT", camera_id="c",
        match_format="singles", contact_confidence=None,
        contact_status="CONTACT_REVIEW_REQUIRED")
    assert row["contact_frame"] is None, "a contact frame was invented"
    assert not row["temporal_window_constructible"]
    assert "CONTACT_REVIEW_REQUIRED" in " ".join(row["blocking_reasons"])
    assert row["timestamp"] is None


# ---------------------------------------------------------------- no labelling
@check("test_12_collection_never_assigns_a_serve_subtype")
def _t12():
    for status in ("DETECTED", "CONTACT_REVIEW_REQUIRED", "PERCEPTION_NOT_RUN"):
        row = CC.candidate_row(
            video_id="v", video_path="v.mp4", video_sha256="a" * 64, match_id="m",
            session_id="s", player_id="p", contact_frame=500, fps=30.0,
            total_frames=10000, source="SELF_RECORDED_OWN_EQUIPMENT",
            source_license="SELF_RECORDED_OWN_EQUIPMENT", camera_id="c",
            match_format="singles", contact_confidence=0.9, contact_status=status)
        assert row["stroke_label"] is None, (status, row["stroke_label"])
        assert row["annotation_status"] == "PENDING"
        assert row["reviewer_id"] is None
    # the prohibited inferences must be recorded as prohibited
    banned = PROTOCOL["labelling_rule"]["prohibited_inferences"]
    joined = " ".join(banned)
    for fragment in ("filename", "player identity", "single frame"):
        assert fragment in joined, fragment


@check("test_13_every_required_metadata_field_is_present")
def _t13():
    required = ["sample_id", "video_id", "video_sha256", "match_id", "player_id",
                "contact_frame", "fps", "timestamp", "stroke_label", "source",
                "source_license", "provenance_status", "annotation_status",
                "reviewer_id", "taxonomy_version"]
    row = CC.candidate_row(
        video_id="v", video_path="v.mp4", video_sha256="a" * 64, match_id="m",
        session_id="s", player_id="p", contact_frame=500, fps=30.0,
        total_frames=10000, source="SELF_RECORDED_OWN_EQUIPMENT",
        source_license="SELF_RECORDED_OWN_EQUIPMENT", camera_id="c",
        match_format="singles", contact_confidence=0.9, contact_status="DETECTED")
    missing = [k for k in required if k not in row]
    assert not missing, missing
    assert row["taxonomy_version"] == "production_9_class_v1"


# ------------------------------------------------------------------ duplicates
@check("test_14_the_same_physical_serve_yields_one_identity")
def _t14():
    args = dict(video_sha256="a" * 64, match_id="m", player_id="p", contact_frame=500)
    assert CC.event_key(**args) == CC.event_key(**args)
    other = dict(args); other["contact_frame"] = 501
    assert CC.event_key(**args) != CC.event_key(**other)
    other = dict(args); other["video_sha256"] = "b" * 64
    assert CC.event_key(**args) != CC.event_key(**other), (
        "a different video produced the same event key")


@check("test_15_a_duplicate_physical_event_FAILS_the_gate_rather_than_being_dropped")
def _t15():
    """
    Two approved decisions for the same physical serve must FAIL the duplicate gate.

    Silently de-duplicating would be worse: a reviewer having decided the same event twice
    is a defect in the review feed, and quietly keeping one of the two hides it. So the
    integrator detects and refuses instead of choosing.
    """
    one = an_approved_serve()
    res = integrate_with([one, copy.deepcopy(one)], base=[])
    assert res["gates"]["duplicate_gate"] == "FAIL", res["gates"]
    assert res["all_gates_pass"] is False
    assert res["status"] == "DATA_BLOCKED"
    # driven the other way: two DIFFERENT serves must not trip it
    ok = integrate_with([an_approved_serve("high_serve", 500),
                         an_approved_serve("low_serve", 900)], base=[])
    assert ok["gates"]["duplicate_gate"] == "PASS", ok["gates"]


# ------------------------------------------------------------ integration gate
@check("test_16_integration_ADMITS_approved_serves_and_counts_them")
def _t16():
    decisions = [an_approved_serve("high_serve", 500),
                 an_approved_serve("low_serve", 900)]
    res = integrate_with(decisions, base=[])
    assert res["approved_serves_merged"] == 2, res
    assert res["equation"]["new_high_serve_data"] == 1, res["equation"]
    assert res["equation"]["new_low_serve_data"] == 1, res["equation"]
    assert res["nine_class_coverage"]["high_serve"] == 1
    assert res["nine_class_coverage"]["low_serve"] == 1
    # the other seven remain empty, so coverage must still fail
    assert res["gates"]["nine_class_coverage_gate"] == "FAIL"
    assert res["status"] == "DATA_BLOCKED"


@check("test_17_only_APPROVED_decisions_are_merged")
def _t17():
    for status in ("PENDING", "REJECTED", "UNCERTAIN", "REVIEW_REQUIRED"):
        d = an_approved_serve()
        d["annotation_status"] = status
        res = integrate_with([d], base=[])
        assert res["approved_serves_merged"] == 0, status
    # a reviewer id is mandatory on an approved row
    d = an_approved_serve()
    d["reviewer_id"] = None
    res = integrate_with([d], base=[])
    assert res["approved_serves_merged"] == 0, "an APPROVED row with no reviewer was merged"


@check("test_18_a_non_target_label_cannot_enter_through_the_serve_path")
def _t18():
    for label in ("serve", "generic_serve", "long_serve", "short_serve",
                  "flick_serve", "block", "smash"):
        d = an_approved_serve()
        d["stroke_label"] = label
        res = integrate_with([d], base=[])
        assert res["approved_serves_merged"] == 0, (
            "%r entered production through the serve collection path" % label)


@check("test_19_gates_over_an_empty_set_report_NOT_MEASURED_not_PASS")
def _t19():
    res = integrate_with([], base=[])
    assert res["eligible_rows"] == 0
    assert res["gates_not_measured"], "an empty dataset reported measurable gates"
    for g in ("rights_gate", "provenance_gate", "annotation_gate", "taxonomy_gate",
              "duplicate_gate", "temporal_window_gate", "split_leakage_gate"):
        assert res["gates"][g] == "NOT_MEASURED", (g, res["gates"][g])
    assert res["all_gates_pass"] is False
    assert res["status"] == "DATA_BLOCKED"
    assert res["splits_written"] is False, "empty split files were written"


@check("test_20_DATA_READY_is_unreachable_while_any_class_is_empty")
def _t20():
    # even a fully clean pair of serves cannot reach DATA_READY, because seven classes
    # have no approved sample
    res = integrate_with([an_approved_serve("high_serve", 500),
                          an_approved_serve("low_serve", 900)], base=[])
    assert res["status"] != "DATA_READY", res["status"]
    assert res["classes_with_zero_approved"], res
    assert "smash" in res["classes_with_zero_approved"]
    # and the real run must not claim readiness either
    real = SI.integrate(verbose=False)
    assert real["status"] == "DATA_BLOCKED", real["status"]
    for name in ("train", "val", "test"):
        assert not os.path.exists(os.path.join(SI.OUT_DIR, "%s.jsonl" % name)), (
            "a split file exists in the real data/production/manifest/ while no row is "
            "eligible: test output leaked into a real dataset path")
    assert real["player_independent_split_supported"] is False


@check("test_21_the_success_path_writes_only_into_its_own_temporary_folder")
def _t21():
    """The path that DOES write splits: everything lands in the test's temporary folder, the
    folder is removed afterwards, nothing else is removed, and the real production manifest
    folder is byte-identical (sha256) before and after."""
    assert os.path.normcase(os.path.abspath(REAL_SPLIT_DIR)).endswith(
        os.path.normcase(os.path.join("data", "production", "manifest")))
    real_before = _folder_state(REAL_SPLIT_DIR, deep=True)
    sentinel_dir = tempfile.mkdtemp(prefix="serve_sentinel_")
    sentinel = os.path.join(sentinel_dir, "not_created_by_the_test.txt")
    with open(sentinel, "w", encoding="utf-8") as fh:
        fh.write("must survive the test's cleanup")
    seen, real_integrate = {}, SI.integrate

    def observed(verbose=False):
        res = real_integrate(verbose=verbose)
        seen["dir"], seen["files"] = SI.OUT_DIR, sorted(os.listdir(SI.OUT_DIR))
        return res
    SI.integrate = observed
    try:
        res = integrate_with([an_approved_serve("high_serve", 500),
                              an_approved_serve("low_serve", 900)], base=[])
    finally:
        SI.integrate = real_integrate
    try:
        assert res["splits_written"] is True, "the success path must exercise the split write"
        assert os.path.abspath(seen["dir"]) != os.path.abspath(REAL_SPLIT_DIR)
        assert seen["files"] == ["test.jsonl", "train.jsonl", "val.jsonl"], seen["files"]
        assert not os.path.exists(seen["dir"]), "the test's temporary folder was not removed"
        assert os.path.exists(sentinel), "cleanup removed a file the test did not create"
        assert SI.OUT_DIR == REAL_SPLIT_DIR and SI.read_jsonl is _ORIGINAL_READ
        assert _folder_state(REAL_SPLIT_DIR, deep=True) == real_before, (
            "the real production manifest folder changed")
    finally:
        shutil.rmtree(sentinel_dir, ignore_errors=True)


@check("test_22_the_failure_path_restores_everything_and_leaks_nothing")
def _t22():
    """Integration that writes a split file and then FAILS: the error propagates, the patched
    paths are restored, the temporary folder is removed, and the real folder is unchanged."""
    real_before = _folder_state(REAL_SPLIT_DIR, deep=True)
    seen, real_integrate = {}, SI.integrate

    def broken(verbose=False):
        seen["dir"] = SI.OUT_DIR
        with open(os.path.join(SI.OUT_DIR, "train.jsonl"), "w", encoding="utf-8") as fh:
            fh.write('{"synthetic": true}\n')
        raise RuntimeError("simulated failure after a partial write")
    SI.integrate = broken
    try:
        raised = False
        try:
            integrate_with([an_approved_serve()], base=[])
        except RuntimeError:
            raised = True
    finally:
        SI.integrate = real_integrate
    assert raised, "the simulated failure must propagate, not be swallowed"
    assert os.path.abspath(seen["dir"]) != os.path.abspath(REAL_SPLIT_DIR)
    assert not os.path.exists(seen["dir"]), "the partial write was not cleaned up"
    assert SI.OUT_DIR == REAL_SPLIT_DIR and SI.read_jsonl is _ORIGINAL_READ
    assert _folder_state(REAL_SPLIT_DIR, deep=True) == real_before


@check("test_23_the_folder_guard_detects_a_changed_byte")
def _t23():
    """The guard is not vacuous: a same-size edit made inside the same filesystem timestamp
    tick is caught - by the sha256 state, which is the one integrate_with uses.

    (Until 2026-10-12 this test also asserted that the fast (size, mtime) state catches "any
    write", and integrate_with used that fast state. Both were wrong: a same-size rewrite within
    one timestamp tick keeps size and mtime, 343 of 500 times in a measured loop, and the claim
    held in earlier runs only by timing luck. The guard is now sha256; the false assertion is
    gone, replaced by the end-to-end check below on a stand-in folder.)"""
    global REAL_SPLIT_DIR
    d = tempfile.mkdtemp(prefix="serve_guard_")
    try:
        path = os.path.join(d, "train.jsonl")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("aaaa\n")
        deep = _folder_state(d, deep=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("aaab\n")                                     # same size, same tick
        assert _folder_state(d, deep=True) != deep
        # end to end: integrate_with must refuse when the folder it guards changes this way
        real_dir, real_integrate = REAL_SPLIT_DIR, SI.integrate

        def tamper(verbose=False):
            st = os.stat(path)
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("aaac\n")                                 # same size ...
            os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns))   # ... and the same mtime:
            return {"status": "DATA_BLOCKED"}                      # only content differs
        REAL_SPLIT_DIR, SI.integrate = d, tamper
        try:
            caught = False
            try:
                integrate_with([], base=[])
            except AssertionError as exc:
                caught = "folder changed" in str(exc)
        finally:
            REAL_SPLIT_DIR, SI.integrate = real_dir, real_integrate
        assert caught, "integrate_with did not notice a same-size edit of the guarded folder"
    finally:
        shutil.rmtree(d, ignore_errors=True)


if __name__ == "__main__":
    for line in _FAILED:
        print(line)
    print(f"\n{len(_PASSED)} passed, {len(_FAILED)} failed")
    print("NOTE: this runner has no skip state; a skipped count cannot be measured.")
