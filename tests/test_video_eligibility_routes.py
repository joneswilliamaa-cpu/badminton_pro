"""
Every route that can decode, hash or fingerprint a video asks the rights gate first.

Live records clear nothing, so against them every real route must refuse before touching the file.
The inventory test fails on any decode call in the product code that nobody has classified.
"""
from __future__ import annotations

import builtins
import json
import os
import re
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import pipeline_service as PS                  # noqa: E402
from streamlit_app.services import video_eligibility_service as VE         # noqa: E402

# These tests exercise the rights-records gate itself; the owner's video analysis policy
# (config/video_analysis_policy.json, UNRESTRICTED since 2026-11-03) is pinned to RECORDS here
# and tested on its own in tests/test_video_eligibility.py.
VE.override_policy_for_tests(VE.POLICY_RECORDS)

DIGEST = "ab" * 16
FAKE = os.path.join(tempfile.gettempdir(), "not_on_record", DIGEST + ".mp4")
DECODE = re.compile(r"cv2\.VideoCapture\(|\bav\.open\(|st\.video\(|imageio\.[a-z_]*read")

# every file in the product code with a decode call, and what stands in front of it
GATED = {
    "src/components/video_reader.py",
    "player_tracking/perception_pipeline.py", "player_tracking/shot_boundary.py",
    "player_tracking/evaluate_detection.py",
    "streamlit_app/services/pipeline_service.py", "streamlit_app/services/event_overlay_service.py",
    "streamlit_app/services/hybrid_identity_service.py",
    "streamlit_app/services/identity_review_service.py",
    "streamlit_app/services/bfmd_audit_service.py",
    "streamlit_app/services/contact_analysis_router.py",
    "streamlit_app/services/courtside_overlay_service.py",
    "streamlit_app/serve_review_app.py", "streamlit_app/manual_stroke_annotation_app.py",
    "streamlit_app/external_validation_annotation_app.py",
    "streamlit_app/high_serve_contact_app.py", "streamlit_app/ui/video_viewer.py",
    "streamlit_app/dashboard/views/shots.py", "courtside_viz/app.py",
    # the Film Room (2026-11-04) plays a video only after VE.check clears it
    "streamlit_app/dashboard/views/film_room.py",
    "streamlit_app/pages/02_\U0001f3a5_Video_Analysis.py"}
# their source is a variable the gate has already checked, one layer up
GATED_UPSTREAM = {
    # a library. Its production caller is the frozen timeline.py, which the router gives no file
    # unless the records clear it (test 16); the annotation app calls it after its own rights gate,
    # and the trial tool is unreachable from production
    "src/contact_events/timebase.py": "streamlit_app/services/contact_analysis_router.py",
    # protected: reads analysis["annotated_video"], which app.py clears, or an upload the panel gated
    "streamlit_app/dashboard/views/contact_stroke.py":
        "VE.without_uncleared_media in streamlit_app/dashboard/app.py",
    # writes its own generated clip
    "courtside_viz/demo.py": "SYNTHETIC_OUTPUT",
    # runs after its own rights gate has passed and the bytes have matched
    "courtside_viz/orchestrator.py": "ITS_OWN_GATE",
}
SCANNED = ("streamlit_app", "courtside_viz", "player_tracking", "trial_apps", "src/components",
           "src/contact_events")
# outside the service paths: the experiment's reader, wrapped by the trial tool; retired pages
NOT_A_PRODUCT_ROUTE = {"src/contact_events/trial_reader.py",
                       "streamlit_app/_retired_pages/01_Video_Analysis.py"}


def _relative_decoders(tops):
    found = set()
    for top in tops:
        for dp, dn, fn in os.walk(os.path.join(ROOT, top)):
            dn[:] = [d for d in dn if d not in ("__pycache__", "tests")]
            for f in fn:
                if f.endswith(".py"):
                    path = os.path.join(dp, f)
                    if DECODE.search(open(path, encoding="utf-8", errors="ignore").read()):
                        found.add(os.path.relpath(path, ROOT).replace(os.sep, "/"))
    return found


def test_01_every_decode_call_in_the_product_code_is_classified():
    found = _relative_decoders(SCANNED)
    unknown = found - GATED - set(GATED_UPSTREAM) - NOT_A_PRODUCT_ROUTE
    assert not unknown, "a decode call nobody has classified: %s" % sorted(unknown)


def test_02_each_gated_file_really_asks_the_gate():
    for rel in GATED:
        text = open(os.path.join(ROOT, rel), encoding="utf-8").read()
        assert re.search(r"VE\.(require|check|check_path)\(|_require_eligible\(", text), rel


def test_03_analyse_video_asks_before_the_session_registers_a_digest():
    text = open(os.path.join(ROOT, "scripts", "analyse_video.py"), encoding="utf-8").read()
    assert text.index("VE.check_path(a.video)") < text.index("import yaml"), "gate comes first"
    assert text.index("VE.check_path(a.video)") < text.index("session_registry as SR")


def test_04_the_live_records_clear_no_video_and_shut_the_upload_box():
    status = VE.processing_status()
    assert status["state"] == VE.BLOCKED and status["cleared"] == 0
    assert VE.R_NO_CLEARED in status["reasons"]
    assert "rights declaration" in VE.blocked_text(status)


def _no_touch(fn, *a, **kw):
    """Run fn and fail if it opened a video file. Recorded, not only raised: the gate turns any
    exception into a refusal, which would hide the open from a test that only watched for a raise."""
    real = builtins.open
    touched = []

    def refuse(file, *x, **y):
        if isinstance(file, str) and file.lower().endswith(".mp4"):
            touched.append(file)
            raise AssertionError("the file was opened")
        return real(file, *x, **y)

    builtins.open = refuse
    try:
        try:
            return fn(*a, **kw)
        finally:
            assert not touched, "opened before the answer: %s" % touched
    finally:
        builtins.open = real


def test_05_an_uncleared_video_stops_at_each_service_route():
    import cv2
    real = cv2.VideoCapture

    def refuse(*a, **k):
        raise AssertionError("a blocked video reached the decoder")

    cv2.VideoCapture = refuse
    d = tempfile.mkdtemp()
    try:
        path = os.path.join(d, DIGEST + ".mp4")
        open(path, "wb").write(b"x" * 64)
        v = _no_touch(PS.validate_video, path)
        assert v["valid"] is False and v["error_code"] == "VIDEO_NOT_ELIGIBLE"
        try:
            _no_touch(PS.adopt_local_path, path)
            raise AssertionError("adopt_local_path hashed an uncleared file")
        except PS.PipelineError as exc:
            assert exc.code == "VIDEO_NOT_ELIGIBLE"
        from streamlit_app.services import event_overlay_service as EOS
        out = EOS.render(path, [{"frame_index": 0}], [])
        assert not out.get("ok") and "rights records" in out["message"]
        from streamlit_app.services import hybrid_identity_service as HIS, identity_review_service as IRS
        assert IRS.crops(path, [{"frame": 0, "bbox": [0, 0, 1, 1]}]) == [None]
        from streamlit_app.services import contact_analysis_router as CAR
        g = CAR.decoded_frame_geometry({"video": path})
        assert g["status"] != "VALID" and "VIDEO_NOT_ELIGIBLE" in g["reasons"]
    finally:
        cv2.VideoCapture = real


def test_06_the_run_itself_refuses_so_no_subprocess_starts():
    started = []
    real = PS.subprocess.Popen

    def fake(*a, **k):
        started.append(a)
        raise AssertionError("a process started for a blocked video")

    PS.subprocess.Popen = fake
    try:
        run = PS.start_analysis("route_test", FAKE, 1.0, 0.0, "badminton", True)
        out = run.run()
    finally:
        PS.subprocess.Popen = real
    assert not started and out["ok"] is False and out["error"]["code"] == "VIDEO_NOT_ELIGIBLE"
    assert PS.running_for("route_test") is None, "a refusal must not hold the running slot"


def test_07_the_shared_reader_refuses_before_the_models():
    from src.components.video_reader import VideoReader
    try:
        VideoReader(FAKE)
        raise AssertionError("the pipeline reader opened an uncleared video")
    except VE.VideoNotEligible as exc:
        assert VE.R_NO_RECORD in exc.answer["reasons"] or exc.answer["reasons"]


def test_08_a_flag_or_an_environment_variable_cannot_open_the_gate():
    os.environ[VE.ENV_USE] = "product"
    try:
        assert VE.check_path(FAKE)["state"] == VE.REFUSED
    finally:
        os.environ.pop(VE.ENV_USE, None)
    os.environ[VE.ENV_USE] = "anything"
    try:
        assert VE.check_path(FAKE)["state"] == VE.CHECK_FAILED
    finally:
        os.environ.pop(VE.ENV_USE, None)
    # a stored path, a folder name or the temp folder is no clearance
    assert VE.check_path(os.path.join(tempfile.gettempdir(), "clip.mp4"))["state"] == VE.REFUSED
    assert VE.check_path("")["state"] == VE.REFUSED and VE.check_path(None)["state"] == VE.REFUSED


def test_09_only_tests_and_the_synthetic_demo_may_name_a_synthetic_video():
    pattern = re.compile(r"register_synthetic")
    allowed = {"streamlit_app/services/video_eligibility_service.py", "courtside_viz/demo.py"}
    # every top-level folder that holds code, so a new app folder is scanned without being listed
    code = sorted(t for t in os.listdir(ROOT) if t != "tests" and os.path.isdir(os.path.join(ROOT, t))
                  and any(n.endswith(".py") for n in os.listdir(os.path.join(ROOT, t))))
    assert {"src", "streamlit_app", "scripts", "courtside_viz"} <= set(code) and len(code) >= 10
    for top in code + ["config"]:
        for dp, dn, fn in os.walk(os.path.join(ROOT, top)):
            dn[:] = [d for d in dn if d not in ("__pycache__", "tests")]
            for f in fn:
                if f.endswith((".py", ".json", ".yaml")):
                    path = os.path.join(dp, f)
                    rel = os.path.relpath(path, ROOT).replace(os.sep, "/")
                    if rel not in allowed:
                        text = open(path, encoding="utf-8", errors="ignore").read()
                        assert not pattern.search(text), rel


def test_10_a_synthetic_name_is_exact_and_held_in_this_process_only():
    d = tempfile.mkdtemp()
    a, b = os.path.join(d, "a.mp4"), os.path.join(d, "b.mp4")
    assert VE.check_path(a)["state"] == VE.REFUSED
    with VE.register_synthetic_scoped(a):
        assert VE.check_path(a)["state"] == VE.CLEARED and VE.check_path(a)["synthetic"] is True
        assert VE.check_path(b)["state"] == VE.REFUSED
    assert VE.check_path(a)["state"] == VE.REFUSED


def test_11_a_declared_path_gives_identity_without_hashing_and_still_needs_the_gate():
    d = tempfile.mkdtemp()
    video = os.path.join(d, "club_match.mp4")
    open(video, "wb").write(b"x" * 16)
    sha = "cd" * 32
    rights = os.path.join(d, "rights.json")
    decl = {"video_path": video, "video_sha256": sha, "declared_by": "someone"}
    json.dump({"declarations": [decl]}, open(rights, "w"))
    answer = _no_touch(VE.check_path, video, None, {"rights": rights})
    assert answer["state"] == VE.REFUSED and answer["sha256_prefix"] == sha[:12]
    assert answer["reasons"], "an incomplete declaration names what is missing"


def test_12_an_upload_that_clears_nothing_does_not_stay_on_disk():
    d = tempfile.mkdtemp()
    keep = PS.UPLOAD_DIR
    PS.UPLOAD_DIR = d
    try:
        path = os.path.join(d, DIGEST + ".mp4")
        open(path, "wb").write(b"x")
        try:
            PS.require_eligible_upload({"path": path})
            raise AssertionError("an uncleared upload was accepted")
        except PS.PipelineError as exc:
            assert exc.code == "VIDEO_NOT_ELIGIBLE"
        assert not os.path.exists(path)
    finally:
        PS.UPLOAD_DIR = keep


def test_13_the_panels_shut_the_box_while_nothing_is_cleared():
    panels = [os.path.join(ROOT, "streamlit_app", "dashboard", "views", "overview.py"),
              os.path.join(ROOT, "streamlit_app", "dashboard", "views", "shots.py"),
              os.path.join(ROOT, "streamlit_app", "pages", "02_\U0001f3a5_Video_Analysis.py")]
    for p in panels:
        text = open(p, encoding="utf-8").read()
        assert "VE.processing_status()" in text, p
        i = text.index("VE.processing_status()")
        assert i < text.index(".file_uploader("), p
        assert "require_eligible_upload" in text, p
        if p.endswith("02_\U0001f3a5_Video_Analysis.py"):        # product only: records decide
            assert len(re.findall(r"disabled=_?blocked", text)) == 2, p
            continue
        # the coach panels (owner decision, 2026-11-03): shut unless records clear a video, or,
        # for evaluation use only, until the owner has given the per-video statement
        assert 'attesting = eligibility["state"] != VE.OPEN and VE.attestation_allowed()' in text, p
        assert "inputs_off = blocked or (attesting and not authorised_by)" in text, p
        assert len(re.findall(r"disabled=inputs_off", text)) == 2, p


def test_14_a_page_is_not_handed_a_render_of_an_uncleared_video():
    analysis = {"video": FAKE, "annotated_video": "render.mp4", "session_id": "s"}
    out = VE.without_uncleared_media(analysis)
    assert out["annotated_video"] is None and analysis["annotated_video"] == "render.mp4"
    assert out["session_id"] == "s", "the records stay readable"
    plain = {"video": FAKE}
    assert VE.without_uncleared_media(plain) is plain
    app = open(os.path.join(ROOT, "streamlit_app", "dashboard", "app.py"), encoding="utf-8").read()
    assert "ST.context(VE.without_uncleared_media(analysis))" in app


def test_15_the_synthetic_demo_still_clears_through_its_own_gate():
    from courtside_viz import demo as DM
    d = tempfile.mkdtemp()
    world = DM.world(d, fresh=True)
    try:
        answer = VE.check_path(world["video_path"])
        assert answer["state"] == VE.CLEARED and answer.get("synthetic") is True
        verdict = world["gate"].check(world["sha256"], world["video_path"], ("product",))
        assert verdict["verdict"] == "PASS", "the demo's own gate, unchanged"
    finally:
        VE.unregister_synthetic(world["video_path"])


def test_18_a_file_of_another_type_is_invalid_and_never_reaches_the_decoder():
    import cv2
    real = cv2.VideoCapture
    d = tempfile.mkdtemp()
    path = os.path.join(d, "notes.yaml")
    open(path, "w").write("x")
    opened = []
    cv2.VideoCapture = lambda *a, **k: opened.append(a) or real(*a, **k)
    try:
        v = PS.validate_video(path)
    finally:
        cv2.VideoCapture = real
    assert v["valid"] is False and v["error_code"] == "VIDEO_INVALID" and not opened


def test_19_an_error_in_the_records_check_clears_nothing():
    from src.stroke_temporal import data_readiness as DR
    real = DR.load_context

    def boom(*a, **k):
        raise OSError("disk")

    DR.load_context = boom
    try:
        assert VE.records_clear("ab" * 32, "evaluation") is False
        status = VE.processing_status()
        assert status["state"] == VE.BLOCKED and status["reasons"] == ["%s:OSError" % VE.R_ERROR]
        assert VE.check_path(FAKE)["state"] == VE.CHECK_FAILED
    finally:
        DR.load_context = real


def test_20_only_a_new_folder_holds_generated_clips_and_a_scope_leaves_others_alone():
    """The temp folder itself holds other programs' and sessions' files, real footage among them."""
    temp = tempfile.gettempdir()
    full = tempfile.mkdtemp()
    open(os.path.join(full, "already_here.mp4"), "wb").write(b"x")
    deep = os.path.join(tempfile.mkdtemp(), "inner")
    os.makedirs(deep)
    for bad in (temp, os.path.dirname(temp), os.path.join(temp, "never_made"), full, deep):
        try:
            VE.register_synthetic_dir(bad)
            raise AssertionError("named as a folder of generated clips: %s" % bad)
        except ValueError:
            pass
    assert VE.check_path(os.path.join(full, "already_here.mp4"))["state"] == VE.REFUSED
    fresh = tempfile.mkdtemp()
    VE.register_synthetic_dir(fresh)
    other = tempfile.mkdtemp()
    a, b = os.path.join(other, "a.mp4"), os.path.join(other, "b.mp4")
    inside = os.path.join(fresh, "made_here.mp4")
    VE.register_synthetic(a)
    try:
        assert VE.check_path(inside)["state"] == VE.CLEARED
        assert VE.check_path(os.path.join(temp, "elsewhere.mp4"))["state"] == VE.REFUSED
        with VE.register_synthetic_scoped(b):
            assert VE.check_path(b)["state"] == VE.CLEARED
        assert VE.check_path(b)["state"] == VE.REFUSED, "the scope ended"
        assert VE.check_path(a)["state"] == VE.CLEARED, "a scope forgets only its own file"
        assert VE.check_path(inside)["state"] == VE.CLEARED
        with VE.register_synthetic_scoped(a):
            pass
        assert VE.check_path(a)["state"] == VE.CLEARED, "a file named before the scope stays named"
    finally:
        VE.unregister_synthetic(a)
        VE.unregister_synthetic(fresh)
    assert VE.check_path(a)["state"] == VE.REFUSED and VE.check_path(inside)["state"] == VE.REFUSED


def test_16_the_flagged_route_gives_the_chain_no_file_it_may_not_read():
    from src.contact_events import flagged_analysis as FA
    from src.contact_events import production_flags as PF
    from streamlit_app.services import contact_analysis_router as CAR
    seen = {}
    real = FA.analyse

    def capture(bundle, frames, analysis, labels, **kw):
        seen["analysis"] = analysis
        seen["geometry"] = kw.get("frame_geometry")
        return {"contact": {"events": []}}

    FA.analyse = capture
    d = tempfile.mkdtemp()
    path = os.path.join(d, DIGEST + ".mp4")
    open(path, "wb").write(b"x")
    analysis = {"video": path, "annotated_video": path, "session_id": "s"}
    flags = PF.Flags({**PF.DEFAULTS, "court_policy": "shot_consensus"}, "<t>", PF.STATUS_LOADED)
    try:
        CAR.run(None, [], analysis, None, {"route": CAR.FLAGGED, "flags": flags})
    finally:
        FA.analyse = real
    assert seen["analysis"]["video"] is None and seen["analysis"]["annotated_video"] is None
    assert seen["analysis"]["session_id"] == "s", "the records stay readable"
    assert "VIDEO_NOT_ELIGIBLE" in seen["geometry"]["reasons"]
    assert analysis["video"] == path, "the caller's analysis is not changed"


def test_17_nothing_frozen_was_edited_to_add_the_gate():
    import hashlib
    manifest = os.path.join(ROOT, "outputs", "court_side_attribution", "validation",
                            "freeze_manifest.json")
    doc = json.load(open(manifest, encoding="utf-8"))
    for group in doc["files"].values():
        for rel, sha in group.items():
            with open(os.path.join(ROOT, rel), "rb") as fh:
                assert hashlib.sha256(fh.read()).hexdigest() == sha, rel


def _run_fake_script(source: str, use=None):
    """AnalysisRun.run on a generated, registered file, with the analysis script replaced by
    `source` (a stand-in that prints what the real script prints). No real video, no model."""
    d = tempfile.mkdtemp()
    clip = os.path.join(d, "generated.mp4")
    open(clip, "wb").write(b"generated")
    script = os.path.join(d, "fake_analyse.py")
    with open(script, "w", encoding="utf-8") as fh:
        fh.write(source)
    VE.set_process_use(use)
    try:
        with VE.register_synthetic_scoped(clip):
            run = PS.start_analysis("contract_test", clip, 1.0, 0.0, "badminton", True)
            run.command = lambda: [sys.executable, script]
            return run.run()
    finally:
        VE.set_process_use(None)


def test_21_the_run_reports_the_scripts_refusal_failure_and_rights_use():
    """2026-11-03: the dashboard read only PROGRESS and RESULT from the analysis script, so the
    script's own rights refusal surfaced as `PIPELINE_FAILED: exit 3`, a crash showed no cause,
    and the script asked about `product` even in an evaluation process."""
    refused = _run_fake_script(
        "import sys\nprint('@@REFUSED@@{\"code\": \"VIDEO_NOT_ELIGIBLE\", \"reasons\": "
        "[\"NO_RIGHTS_RECORD_FOR_THIS_VIDEO\"]}')\nsys.exit(3)\n")
    assert refused["ok"] is False and refused["error"] == {
        "code": "VIDEO_NOT_ELIGIBLE", "detail": "NO_RIGHTS_RECORD_FOR_THIS_VIDEO"}, refused
    crashed = _run_fake_script("raise ValueError('decoder said no')\n")
    assert crashed["error"]["code"] == "PIPELINE_FAILED", crashed
    assert "exit 1" in crashed["error"]["detail"], crashed
    assert "ValueError: decoder said no" in crashed["error"]["detail"], crashed
    assert any("decoder said no" in ln for ln in crashed["log_tail"])
    echo = ("import json, os\nprint('@@RESULT@@' + json.dumps("
            "{'use': os.environ.get('%s')}))\n" % VE.ENV_USE)
    assert os.environ.get(VE.ENV_USE) is None
    assert _run_fake_script(echo, "evaluation")["result"] == {"use": "evaluation"}
    assert _run_fake_script(echo)["result"] == {"use": None}, "product asks product, unset"
    assert PS.running_for("contract_test") is None


TESTS = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]


def main() -> int:
    failed = 0
    for t in TESTS:
        try:
            t()
            print("  PASS", t.__name__)
        except Exception as exc:                                          # noqa: BLE001
            failed += 1
            print("  FAIL %s: %s: %s" % (t.__name__, type(exc).__name__, str(exc)[:300]))
    print("\n%d passed, %d failed" % (len(TESTS) - failed, failed))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
