"""
Two-player stroke path: the served classifier is invoked on every eligible contact, and the
report says what it did - or why it could not - for every contact.

    python tests/test_stroke_report_diagnostics.py      (or pytest)

Covers streamlit_app/services/stroke_report_diagnostics.py and the match report it feeds
(match_report_service.py, dashboard/views/reports.py).

SYNTHETIC ONLY. Two-player rallies are built in memory: invented players, poses, shuttle and
court homographies. No stored analysis, dataset or video is read. The contact detector is a
stub that fixes the contact frames and sides, so the tests isolate the stroke stage. The stroke
model IS the served checkpoint, loaded through the dashboard's own loader
(contact_stroke_service.load_models) with weights-only loading forced; nothing is trained.
Passing tests prove the wiring and the reporting, never that any stroke label is right.
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import sys

os.environ.setdefault("TORCH_FORCE_WEIGHTS_ONLY_LOAD", "1")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import numpy as np                                                         # noqa: E402

from src.components.player_performance import COURT_LENGTH_M, COURT_WIDTH_M  # noqa: E402
from src.contact import detect as CDET                                      # noqa: E402
from src.contact_events import court_policy as CP                           # noqa: E402
from src.stroke import feature_builder as FB                                # noqa: E402
from src.stroke import stroke_inference as SI                               # noqa: E402
from streamlit_app.services import contact_stroke_service as CSS            # noqa: E402
from streamlit_app.services import match_report_service as MR               # noqa: E402
from streamlit_app.services import stroke_display_taxonomy as TAX           # noqa: E402
from streamlit_app.services import stroke_report_diagnostics as SRD         # noqa: E402

_PASSED, _FAILED = [], []
FPS = 30.0
N_FRAMES = 101
CONTACTS = ((35, "top"), (70, "bottom"))
# Far baseline at the top of a 1280x720 image: a court any reader would draw.
SOUND_QUAD = [[440.0, 200.0], [840.0, 200.0], [1040.0, 650.0], [240.0, 650.0]]
# The geometry of the court the 2026-10-27 two-player analysis actually used (its first frame
# flagged court-valid): two corners 2 px apart and one above the top of the image.
COLLAPSED_QUAD = [[1420.0, 1058.0], [1420.0, 1056.0], [834.0, -215.0], [1435.0, 1167.0]]
FAR_FEET, NEAR_FEET = (640.0, 300.0), (640.0, 580.0)
GOVERNANCE_WORDS = ("do_not_ship", "research_only", "production_ready", "approved_mapping",
                    "awaiting_review", "shippability", "taxonomy activation", "governance")


# ==================================================================== fixtures
def homography_image_to_court(quad):
    """The image->court homography whose court corners land on `quad` (DLT, 4 points)."""
    court = [(0.0, 0.0), (COURT_WIDTH_M, 0.0), (COURT_WIDTH_M, COURT_LENGTH_M),
             (0.0, COURT_LENGTH_M)]
    rows, rhs = [], []
    for (x, y), (u, v) in zip(court, quad):
        rows.append([x, y, 1, 0, 0, 0, -u * x, -u * y])
        rhs.append(u)
        rows.append([0, 0, 0, x, y, 1, -v * x, -v * y])
        rhs.append(v)
    h = np.linalg.solve(np.asarray(rows, float), np.asarray(rhs, float))
    c2i = np.append(h, 1.0).reshape(3, 3)
    i2c = np.linalg.inv(c2i)
    return (i2c / i2c[2, 2]).tolist()


def keypoints(feet, t, swing):
    """17 COCO points of a standing player whose feet are at `feet`; the arm moves with t."""
    fx, fy = feet
    arm = 18.0 * np.sin(t / 3.0) * (1.0 + 2.0 * swing)
    pts = [(fx, fy - 160), (fx - 4, fy - 164), (fx + 4, fy - 164), (fx - 9, fy - 160),
           (fx + 9, fy - 160), (fx - 20, fy - 130), (fx + 20, fy - 130),
           (fx - 28, fy - 100), (fx + 28, fy - 100 - arm), (fx - 32, fy - 75),
           (fx + 34, fy - 80 - 2 * arm), (fx - 15, fy - 80), (fx + 15, fy - 80),
           (fx - 15, fy - 40), (fx + 15, fy - 40), (fx - 12, fy), (fx + 12, fy)]
    return [{"x": float(x), "y": float(y), "confidence": 0.9} for x, y in pts]


def records(quad):
    """A two-player rally: far player (track 1), near player (track 2), shuttle between."""
    h = homography_image_to_court(quad)
    out = []
    for t in range(N_FRAMES):
        near_contact = min(abs(t - c) for c, _ in CONTACTS)
        swing = 1.0 if near_contact <= 3 else 0.0
        players = []
        for track, feet in ((1, FAR_FEET), (2, NEAR_FEET)):
            fx, fy = feet
            players.append({"local_track_id": track,
                            "bbox": [fx - 30, fy - 170, fx + 30, fy],
                            "confidence": 0.95,
                            "pose": {"keypoints": keypoints(feet, t, swing)}})
        phase = (t % 35) / 35.0
        sy = FAR_FEET[1] - 90 + phase * (NEAR_FEET[1] - FAR_FEET[1])
        out.append({"frame_index": t, "timestamp_seconds": t / FPS,
                    "players": players,
                    "shuttle": {"bbox": [660.0, sy - 3, 666.0, sy + 3], "confidence": 0.8},
                    "court": {"valid": True, "homography_image_to_court": h}})
    return out


class StubContactDetector:
    """Fixes the contact frames and sides, so a test isolates the stroke stage."""

    def __init__(self, contacts=CONTACTS):
        self.contacts = contacts

    def detect_video(self, video_id, court, poses, shuttle, court_valid, fps, frame_range):
        return {"events": [{"frame": f, "side": s, "probability": 0.9,
                            "player_confidence": 0.8,
                            "association_method": "chain_viterbi_gap_transition"}
                           for f, s in self.contacts],
                "threshold": 0.5, "threshold_level": "event",
                "association_outcomes": {"ASSOCIATED": len(self.contacts)}}

    def describe(self):
        return {"model_version": "stub_contact_detector/1"}


_BUNDLE = None


def bundle():
    """The served stroke model through the dashboard's own loader; the contact model stubbed."""
    global _BUNDLE
    if _BUNDLE is None:
        b = CSS.load_models()
        assert b.stroke is not None, b.stroke_error
        _BUNDLE = b
    b = copy.copy(_BUNDLE)
    b.contact = StubContactDetector()
    b.contact_describe = {"model_version": "stub_contact_detector/1"}
    return b


def analyse(quad, b=None):
    frames = records(quad)
    return CSS.analyse(b or bundle(), frames, {"fps": FPS}, {}), frames


def synthetic_result(rows, stroke_available=True, stroke_error=None):
    """A canonical result as the service builds it: versions nested under models.*_model."""
    events = []
    for i, (status, label, score, player) in enumerate(rows):
        frame = 30 * (i + 1)
        events.append({
            "frame_id": frame, "clock": "00:%02d.000" % i, "timestamp_seconds": frame / FPS,
            "player_id": player, "side": "top" if i % 2 == 0 else "bottom",
            "contact": True, "contact_confidence": 0.8, "rally_id": "RALLY_01",
            "stroke_label": label, "stroke": TAX.display_for(label),
            "stroke_confidence": score, "stroke_status": status,
            "classification": TAX.classification(
                {"status": status, "stroke_label": label, "confidence": score,
                 "top_k": [{"stroke_label": label or "drop", "confidence": score or 0.3}]},
                0.5, "outputs/stroke_models/BFMD_offline_tcn.pt")})
    return {
        "video_id": "synthetic", "events": events,
        "contact": {"state": "OK", "events": [{"frame": e["frame_id"], "side": e["side"]}
                                              for e in events]},
        "stroke": {"state": "OK" if stroke_available else "MODEL_ABSENT"},
        "rally": {"rallies": []},
        "models": {"stroke_available": stroke_available, "stroke_error": stroke_error,
                   "stroke_model": ({"model_version": "stroke_temporal_model/1:tcn:BFMD:offline",
                                     "architecture": "tcn", "source_dataset": "BFMD",
                                     "window_mode": "offline", "confidence_threshold": 0.5}
                                    if stroke_available else {}),
                   "contact_model": {"model_version": "contact/1"},
                   "stroke_labels": ["clear", "drop", "smash"] if stroke_available else []},
    }


# ==================================================================== 1-3 the classifier runs
def test_01_the_served_classifier_runs_on_every_eligible_two_player_contact():
    b = bundle()
    calls = []
    real = b.stroke.classify_contact

    def counting(*args, **kwargs):
        calls.append(args[1])
        return real(*args, **kwargs)

    b.stroke = copy.copy(b.stroke)
    b.stroke.classify_contact = counting
    result, _frames = analyse(SOUND_QUAD, b)
    assert sorted(calls) == [f for f, _ in CONTACTS], calls
    statuses = [e["stroke_status"] for e in result["events"]]
    assert all(s in SRD.RAN for s in statuses), statuses       # the forward pass ran on each
    assert result["stroke"]["state"] == CSS.LAYER_OK
    status = SRD.model_status(result)
    assert status["classifier_ran_on"] == len(CONTACTS)
    assert status["status"] in (SRD.PREDICTED, SRD.ABSTAINED)


def test_02_the_feature_window_has_the_shape_the_checkpoint_expects():
    b = bundle()
    frames = records(SOUND_QUAD)
    poses, shuttle, valid = CDET.perception_to_evidence(frames)
    court = CSS.court_frame_for("synthetic", frames)
    builder = FB.WindowBuilder(court, fps=FPS, mode=b.stroke.window_mode, pre=b.stroke.pre,
                               post=b.stroke.post, online_pre=b.stroke.pre)
    built = builder.build(CONTACTS[0][0], CONTACTS[0][1], poses, shuttle, valid)
    assert built["association"] == "ASSOCIATED", built["association"]
    assert built["features"].shape == (b.stroke.pre + b.stroke.post + 1,
                                       len(FB.FEATURE_NAMES)), built["features"].shape
    assert bool(np.all(np.isfinite(built["features"])))
    assert built["pose_frames"] > 0


def test_03_class_indices_statuses_and_outcomes_map_without_a_gap():
    b = bundle()
    labels = list(b.stroke.taxonomy.labels)
    assert labels == list(b.stroke_labels) and len(labels) == 12, labels
    for index, label in enumerate(labels):
        assert b.stroke.taxonomy.label(index) == label
        assert TAX.display_for(label) not in (TAX.UNKNOWN_DISPLAY, ""), label
    # every status the classifier can record has exactly one outcome, and only CLASSIFIED
    # is a prediction
    assert set(SRD.STATUS_OUTCOME) == set(SI.STATUSES), (set(SI.STATUSES),
                                                          set(SRD.STATUS_OUTCOME))
    assert [s for s, o in SRD.STATUS_OUTCOME.items() if o == SRD.PREDICTED] == ["CLASSIFIED"]
    assert set(SRD.OUTCOMES) == {"PREDICTED", "ABSTAINED", "ATTRIBUTION_UNRESOLVED",
                                 "INVALID_FEATURES", "MODEL_UNAVAILABLE", "NOT_INVOKED"}


# ==================================================================== 4-7 the report
def test_04_a_prediction_reaches_every_report_format():
    result = synthetic_result([("CLASSIFIED", "drop", 0.91, "PLAYER_01"),
                               ("UNKNOWN_LOW_CONFIDENCE", None, 0.41, "PLAYER_02")])
    report = MR.build(result)
    assert report["strokes"]["named"] == 1 and report["strokes"]["unknown"] == 1
    # the field that printed blank: the version is nested under models.stroke_model
    assert report["analysis_metadata"]["stroke_model"] == \
        "stroke_temporal_model/1:tcn:BFMD:offline"
    assert report["analysis_metadata"]["contact_detector"] == "contact/1"
    status = report["stroke_model_status"]
    assert status["status"] == SRD.PREDICTED and report["overview"]["stroke_model_status"] \
        == SRD.PREDICTED
    assert status["by_outcome"]["PREDICTED"] == 1 and status["by_outcome"]["ABSTAINED"] == 1
    first, second = report["events_trace"]
    assert (first["outcome"], first["label"], first["score"], first["classifier"]) == \
        (SRD.PREDICTED, "Drop", 0.91, "INVOKED")
    assert (second["outcome"], second["label"], second["classifier"]) == \
        (SRD.ABSTAINED, None, "INVOKED")
    assert "not a probability" in first["score_meaning"]
    assert first["model_version"] and first["checkpoint"]
    lines = MR.csv_text(result).strip().splitlines()
    header = lines[0].split(",")
    assert header[:9] == ["rally", "time", "frame", "player", "match_format",
                          "aggregation_level", "contact", "stroke", "confidence"], header
    assert header[9:] == ["stroke_outcome", "stroke_outcome_reason"], header
    row = dict(zip(header, lines[1].split(",")))
    assert (row["stroke"], row["stroke_outcome"], row["stroke_outcome_reason"]) == \
        ("Drop", "PREDICTED", "CLASSIFIED")
    blob = json.dumps(report).lower()
    assert not [w for w in GOVERNANCE_WORDS if w in blob]
    if MR.pdf_available():
        assert MR.pdf_bytes(report)[:4] == b"%PDF"
    # one named stroke among more withheld ones is still a video where the model PREDICTED
    mostly_withheld = synthetic_result([("UNKNOWN_LOW_CONFIDENCE", None, 0.3, "PLAYER_01"),
                                        ("UNKNOWN_LOW_CONFIDENCE", None, 0.2, "PLAYER_02"),
                                        ("CLASSIFIED", "smash", 0.7, "PLAYER_01")])
    assert SRD.model_status(mostly_withheld)["status"] == SRD.PREDICTED


def test_05_missing_or_invalid_features_are_an_explicit_abstention():
    result = synthetic_result([("WINDOW_UNAVAILABLE", None, None, "PLAYER_01"),
                               ("NO_POSE_EVIDENCE", None, None, "PLAYER_02"),
                               ("UNKNOWN_LOW_CONFIDENCE", None, 0.33, "PLAYER_01")])
    report = MR.build(result)
    outcomes = [r["outcome"] for r in report["events_trace"]]
    assert outcomes == [SRD.INVALID_FEATURES, SRD.INVALID_FEATURES, SRD.ABSTAINED], outcomes
    assert [r["features"] for r in report["events_trace"][:2]] == ["NOT_BUILT", "NOT_BUILT"]
    assert all(r["label"] is None for r in report["events_trace"])
    assert report["strokes"]["named"] == 0
    assert report["stroke_model_status"]["status"] == SRD.INVALID_FEATURES
    for line in MR.csv_text(result).strip().splitlines()[1:]:
        assert ",Unknown," in line, line                # no default label was substituted
    # a status the classifier never emits is NOT treated as a prediction
    weird = synthetic_result([("SOMETHING_NEW", "smash", 0.99, "PLAYER_01")])
    assert SRD.event_trace(weird)[0]["outcome"] == SRD.NOT_INVOKED
    assert SRD.event_trace(weird)[0]["label"] is None


def test_06_an_unattributed_contact_is_never_given_to_a_player():
    result = synthetic_result([("NO_HITTER_ASSOCIATION", None, None, None),
                               ("CLASSIFIED", "clear", 0.8, None)])
    report = MR.build(result)
    trace = report["events_trace"]
    assert [t["hitter"]["attribution"] for t in trace] == ["UNATTRIBUTED", "UNATTRIBUTED"]
    assert [t["hitter"]["player"] for t in trace] == [None, None]
    assert trace[0]["outcome"] == SRD.ATTRIBUTION_UNRESOLVED and trace[0]["label"] is None
    assert trace[0]["classifier"] == "NOT_INVOKED"
    assert [p["player"] for p in report["players"]] == ["Unattributed"]
    assert report["players"][0]["contacts"] == 2


def test_07_a_model_that_did_not_load_is_reported_as_unavailable():
    result = synthetic_result([(None, None, None, "PLAYER_01")], stroke_available=False,
                              stroke_error="FileNotFoundError: no checkpoint")
    report = MR.build(result)
    status = report["stroke_model_status"]
    assert status["status"] == SRD.MODEL_UNAVAILABLE
    assert "did not load" in status["explanation"] and "FileNotFoundError" in \
        status["explanation"]
    assert report["events_trace"][0]["outcome"] == SRD.MODEL_UNAVAILABLE
    assert report["analysis_metadata"]["stroke_model"] is None
    # and through the real service: no stroke model in the bundle
    b = bundle()
    b.stroke, b.stroke_error = None, "RuntimeError: refused to load"
    live, _frames = analyse(SOUND_QUAD, b)
    assert live["stroke"]["state"] == CSS.LAYER_MODEL_ABSENT
    assert SRD.model_status(live)["status"] == SRD.MODEL_UNAVAILABLE
    assert all(r["outcome"] == SRD.MODEL_UNAVAILABLE for r in SRD.event_trace(live))


# ==================================================================== 8-10 the root cause
def test_08_a_court_that_fails_the_check_is_named_and_no_label_is_forced():
    result, frames = analyse(COLLAPSED_QUAD)
    statuses = {e["stroke_status"] for e in result["events"]}
    assert statuses == {"NO_HITTER_ASSOCIATION"}, statuses     # the classifier never ran
    diag = SRD.diagnose(result, frames, {"fps": FPS})
    assert diag["court"]["state"] == SRD.COURT_UNSOUND, diag["court"]
    assert {"FLIPPED", "MIRRORED"} <= set(diag["court"]["reasons"]), diag["court"]
    assoc = diag["hitter_association"]
    assert assoc["consistent"] is True, assoc
    assert all(v != "ASSOCIATED" for v in assoc["by_frame"].values()), assoc
    report = MR.build(result, {"fps": FPS}, diagnostics=diag)
    status = report["stroke_model_status"]
    assert status["status"] == SRD.ATTRIBUTION_UNRESOLVED
    assert "court check" in status["explanation"]
    assert report["strokes"]["named"] == 0
    for row in report["events_trace"]:
        assert row["label"] is None and row["classifier"] == "NOT_INVOKED"
        assert row["hitter"]["stroke_layer_association"] in ("NO_CANDIDATE_ON_SIDE",
                                                             "AMBIGUOUS_SAME_SIDE")
        assert "At this contact" in row["reason_detail"]
    stages = {s["stage"]: s for s in report["pipeline_stages"]}
    assert stages["court geometry"]["out"] == SRD.COURT_UNSOUND
    assert stages["stroke classifier"]["in"] == 0


def test_09_the_same_rally_on_a_sound_court_passes_and_classifies():
    result, frames = analyse(SOUND_QUAD)
    diag = SRD.diagnose(result, frames, {"fps": FPS})
    assert diag["court"]["state"] == SRD.COURT_SOUND and diag["court"]["reasons"] == []
    assert diag["hitter_association"]["consistent"] is True
    assert set(diag["hitter_association"]["by_frame"].values()) == {"ASSOCIATED"}
    stages = {s["stage"]: s for s in SRD.stage_table(result, frames, diag)}
    assert stages["stroke classifier"]["in"] == len(CONTACTS)
    # the project's own rule agrees with the diagnostic on both quads
    assert CP.check_quad(SOUND_QUAD, (0.0, 0.0)) == []
    assert {"FLIPPED", "MIRRORED"} <= set(CP.check_quad(COLLAPSED_QUAD, (0.0, 0.0)))


def test_10_the_live_report_never_leaves_the_model_field_blank():
    result, frames = analyse(SOUND_QUAD)
    assert "model" not in result and "models" in result          # the shape that hid it
    report = MR.build(result, {"fps": FPS}, diagnostics=SRD.diagnose(result, frames,
                                                                     {"fps": FPS}))
    version = report["analysis_metadata"]["stroke_model"]
    assert version == bundle().stroke_describe["model_version"], version
    assert report["analysis_metadata"]["contact_detector"] == "stub_contact_detector/1"
    assert report["analysis_metadata"]["stroke_model_status"] in SRD.OUTCOMES
    assert len(report["events_trace"]) == len(result["events"]) == \
        len(MR.csv_text(result).strip().splitlines()) - 1


# ==================================================================== 11-13 safety
def test_11_the_diagnostics_change_nothing_and_load_no_model():
    result, frames = analyse(COLLAPSED_QUAD)
    before_result, before_frames = copy.deepcopy(result), copy.deepcopy(frames)
    real = CSS.load_models

    def refuse():
        raise AssertionError("the diagnostics loaded a model")

    CSS.load_models = refuse
    try:
        diag = SRD.diagnose(result, frames, {"fps": FPS})
        MR.build(result, {"fps": FPS}, diagnostics=diag)
        MR.csv_text(result, diag)
    finally:
        CSS.load_models = real
    assert result == before_result and frames == before_frames


def test_12_the_new_code_is_isolated_from_models_and_frozen_files():
    src = open(os.path.join(ROOT, "streamlit_app", "services",
                            "stroke_report_diagnostics.py"), encoding="utf-8").read()
    for banned in ("import torch", "load_models(", "StrokeClassifier", ".analyse(",
                   "classify_contact(", "cv2", "import av", "VideoCapture"):
        assert banned not in src, banned
    view = open(os.path.join(ROOT, "streamlit_app", "dashboard", "views", "reports.py"),
                encoding="utf-8").read()
    assert "result_for" in view and "CSS.analyse" not in view and "load_models" not in view
    # the page hands the diagnostics to every format it offers
    assert "MR.build(result, analysis, diagnostics=diagnostics)" in view
    assert "MR.csv_text(result, diagnostics)" in view
    # the pinned analysis service is byte-identical (its sha prefix is pinned elsewhere too)
    sha = hashlib.sha256(open(os.path.join(ROOT, "streamlit_app", "services",
                                           "contact_stroke_service.py"), "rb").read())
    assert sha.hexdigest().startswith("6aa2a68c0745b745"), sha.hexdigest()


def test_14_an_inconsistent_cross_check_shows_no_per_contact_verdict():
    """The recomputed hitter verdicts are shown only when they agree with what the classifier
    recorded; a disagreement withholds them rather than presenting an unverified reason."""
    result, frames = analyse(COLLAPSED_QUAD)
    forged = copy.deepcopy(result)
    for event in forged["events"]:              # the record now claims the model ran
        event["stroke_status"] = "CLASSIFIED"
    diag = SRD.diagnose(forged, frames, {"fps": FPS})
    assert diag["hitter_association"]["consistent"] is False
    trace = SRD.event_trace(forged, diag)
    assert all(r["hitter"]["stroke_layer_association"] is None for r in trace)
    stages = {s["stage"]: s for s in SRD.stage_table(forged, frames, diag)}
    assert stages["hitter association (stroke layer)"]["note"] == {"NO_HITTER_ASSOCIATION": 0}


def test_13_the_regression_runner_lists_this_module():
    runner = open(os.path.join(ROOT, "scripts", "contact_stroke_tests.py"),
                  encoding="utf-8").read()
    assert '"tests/test_stroke_report_diagnostics.py"' in runner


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
