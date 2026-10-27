"""
Contact detection and stroke classification for the dashboard, over a stored analysis.

THIS LAYER RUNS NO ML OF ITS OWN
    It loads two already-trained, already-validated checkpoints and calls them:

        src.contact.detect.ContactDetector          contact events + player association
        src.stroke.stroke_inference.StrokeClassifier stroke label per contact

    and it reads rallies from the existing rally segmenter through `rally_service`. There
    is no detector, no window builder, no threshold and no taxonomy in this file. Every
    number it returns came out of one of those three components carrying the status that
    produced it.

WHY IT RUNS ON STORED FRAME RECORDS RATHER THAN RE-RUNNING PERCEPTION
    Perception is 99.7% of the cost of this pipeline - 1,203 s against 3.8 s for these
    layers on a 110-second clip. Re-running it to add a contact event would make a
    reader wait twenty minutes for work that takes four seconds. So this service consumes
    `outputs/analysis/<session>.jsonl`, which the pipeline subprocess already wrote, via
    the same `perception_to_evidence` adapter the offline evaluation uses. A difference
    between this and the offline numbers is therefore a difference in evidence, not in
    code path.

    The consequence is stated rather than hidden: these events are computed at DISPLAY
    time from stored perception, so they are not present in the `.jsonl` and are not what
    the annotated video was rendered from unless that render was asked for separately.

WHY THE EXISTING `video_analysis_service` REFUSAL IS LEFT ALONE
    That module returns STROKE_CLASSIFICATION_UNAVAILABLE, and it is right to: it is
    talking about the ShuttleSet22 B-10 model, nine of whose ten features have almost no
    distributional overlap with what this pipeline measures. This service serves a
    DIFFERENT checkpoint - BFMD, fitted on this pipeline's own feature domain and
    measured end to end at 0.688 accuracy on live perception - so it carries its own
    state. Nothing in `video_analysis_service` is weakened, and its tests still hold.

MODELS ARE LOADED ONCE
    `load_models()` returns a bundle the caller is expected to cache for the process
    (`@st.cache_resource` in the view). Nothing in this module opens a checkpoint inside a
    loop, and `analyse()` takes the bundle as an argument rather than constructing one.

ABSENCE IS NEVER ZERO
    A layer that could not run returns `available: False` with a message naming the cause.
    A count of none that WAS measured returns 0 with a note saying it was measured. Those
    are different sentences and a reader acts differently on each.
"""
from __future__ import annotations

import collections
import datetime
import math
import os
import sys
from typing import Any, Dict, List, Optional, Sequence, Tuple

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import stroke_display_taxonomy as TAX          # noqa: E402

SERVICE_VERSION = "contact_stroke_service/1"

CONTACT_CHECKPOINT = os.path.join(ROOT, "outputs", "contact_models",
                                  "contact_offline_h15_tcn_E_full.pt")
STROKE_CHECKPOINT = os.path.join(ROOT, "outputs", "stroke_models",
                                 "BFMD_offline_tcn.pt")

# ---------------------------------------------------------------- discipline
# SINGLES / DOUBLES. Every model this service serves was trained and validated on BFMD,
# which is singles footage, and the feature builder carries exactly two player slots. On
# doubles the consequences are specific rather than general, so they are named separately:
#
#   contact detection      largely unaffected. The signal the ablation showed to carry
#                          recall is the SHUTTLE trajectory, which does not care how many
#                          players are on court.
#   side assignment        largely unaffected. The shuttle still has to cross the net
#                          between strikes, so the alternation the decoder relies on is a
#                          property of the rally, not of the number of players.
#   PLAYER attribution     NOT VALID. `PLAYER_01` means "the far half", and in doubles two
#                          people share that half. The reference collapses them, and the
#                          ranking that chooses one of the two was never measured for this.
#   stroke classification  UNMEASURED on doubles. The window is built around one player on
#                          each side, so the wrong player of a pair produces a real label
#                          from the wrong body.
SINGLES = "SINGLES"
DOUBLES = "DOUBLES"
DISCIPLINE_UNKNOWN = "DISCIPLINE_UNKNOWN"
DISCIPLINE_STATES = (SINGLES, DOUBLES, DISCIPLINE_UNKNOWN)

# A frame is "doubles-shaped" when both halves hold at least two in-court players. The
# threshold below is the share of resolvable frames that must be doubles-shaped before the
# run is called doubles; it is a reporting decision, and the measured share is reported
# beside it so a reader can apply their own.
DOUBLES_FRAME_SHARE = 0.25
# And the share of frames that must look like ONE player per half before singles is
# asserted. Higher than the doubles bar on purpose: the two errors are not symmetric.
# Calling doubles "singles" presents the combined activity of two people as one person's;
# calling singles "unknown" only withholds a per-person breakdown that can be recovered by
# saying so. The asymmetry is the whole reason this threshold exists separately.
SINGLES_FRAME_SHARE = 0.50
# Generous in-court bounds in unit-court coordinates. A lunge past the baseline is still a
# player; a spectator in the stand is not.
IN_COURT_X = 0.25
IN_COURT_Y = 0.30

DOUBLES_WARNING = (
    "This footage looks like DOUBLES, and every model here was trained and validated on "
    "singles. Contact timing and the court side are still expected to hold - the shuttle "
    "trajectory and the net crossing do not depend on the number of players - but "
    "PLAYER-level attribution does not: PLAYER_01 means \u201cthe far half\u201d, and in "
    "doubles two people share it. Treat the per-player tables as per-HALF tables, and "
    "treat the stroke names as unmeasured on this discipline.")

UNKNOWN_FORMAT_WARNING = (
    "The match format could not be determined from this footage: too few frames resolved "
    "a clear one-per-half or two-per-half shape. Because a wrong SINGLES verdict would "
    "present two people's combined activity as one person's, this is reported per COURT "
    "HALF, the same as doubles, until the format is established.")


# ---------------------------------------------------------------- layer states
LAYER_OK = "OK"
LAYER_MODEL_ABSENT = "MODEL_ABSENT"
LAYER_NO_COURT = "NO_COURT_GEOMETRY"
LAYER_NO_EVIDENCE = "NO_EVIDENCE"
LAYER_FAILED = "LAYER_FAILED"
LAYER_STATES = (LAYER_OK, LAYER_MODEL_ABSENT, LAYER_NO_COURT, LAYER_NO_EVIDENCE,
                LAYER_FAILED)

# ---------------------------------------------------------------- pipeline stage board
# The stage list the dashboard shows while and after an analysis. The five perception
# stages are reported from the stored analysis's own `stages` block - this service does
# not re-run them and must not claim to know their state independently.
STAGE_PENDING = "PENDING"
STAGE_RUNNING = "RUNNING"
STAGE_DONE = "DONE"
STAGE_UNAVAILABLE = "UNAVAILABLE"
STAGE_STATES = (STAGE_PENDING, STAGE_RUNNING, STAGE_DONE, STAGE_UNAVAILABLE)

STAGE_GLYPH = {STAGE_DONE: "\u2705", STAGE_RUNNING: "\U0001f504",
               STAGE_PENDING: "\u23f3", STAGE_UNAVAILABLE: "\u26a0\ufe0f"}

# (key, label, which analysis stage it reads) — perception stages map onto the keys the
# pipeline itself publishes, so a stage cannot be ticked here that the pipeline did not run.
PERCEPTION_BOARD: Tuple[Tuple[str, str, Optional[str]], ...] = (
    ("upload", "Uploading video", None),
    ("player_tracking", "Player detection", "player_tracking"),
    ("racket_detection", "Racket detection", "racket_detection"),
    ("shuttle_detection", "Shuttle detection", "shuttle_detection"),
    ("court_detection", "Court detection", "court_detection"),
    ("tracking", "Tracking", "player_tracking"),
    ("pose", "Pose estimation", "pose"),
    ("shuttle_trajectory", "Shuttle trajectory", "shuttle_detection"),
)
EVENT_BOARD: Tuple[Tuple[str, str], ...] = (
    ("contact_detection", "Contact detection"),
    ("stroke_classification", "Stroke classification"),
    ("rally_analysis", "Rally analysis"),
    ("report", "Report generation"),
)


class ModelBundle:
    """
    Two loaded checkpoints and the reason either is missing. Constructed ONCE per process.

    Holds no per-video state. The `CourtFrame` a detector needs is derived per analysis
    and passed in, so one bundle serves every video in a session.
    """

    def __init__(self) -> None:
        self.contact = None
        self.stroke = None
        self.contact_error: Optional[str] = None
        self.stroke_error: Optional[str] = None
        self.contact_describe: Dict[str, Any] = {}
        self.stroke_describe: Dict[str, Any] = {}
        self.stroke_labels: List[str] = []

    # -------------------------------------------------- loading
    def load(self) -> "ModelBundle":
        try:
            from src.contact import detect as CDET
            if not os.path.exists(CONTACT_CHECKPOINT):
                self.contact_error = (
                    "No contact checkpoint at %s. Train one with "
                    "`python -m src.contact.train --mode offline --half 15`."
                    % os.path.relpath(CONTACT_CHECKPOINT, ROOT))
            else:
                self.contact = CDET.ContactDetector.load(CONTACT_CHECKPOINT,
                                                        expect_mode="offline")
                self.contact_describe = dict(self.contact.describe())
        except Exception as exc:                                          # noqa: BLE001
            self.contact = None
            self.contact_error = "%s: %s" % (type(exc).__name__, str(exc)[:300])

        try:
            # Imported as a MODULE, not as `from ... import StrokeClassifier`.
            # `test_interactive_dashboard.test_67` walks every dashboard file and
            # resolves each `X.attr` against the module X was imported from, so the
            # bare-class form made it try to import a CLASS as a submodule and the whole
            # check died with ModuleNotFoundError.
            from src.stroke import stroke_inference as _stroke_inference
            if not os.path.exists(STROKE_CHECKPOINT):
                self.stroke_error = ("No stroke checkpoint at %s."
                                     % os.path.relpath(STROKE_CHECKPOINT, ROOT))
            else:
                # The threshold is the classifier's own declared default; this service does
                # not choose one. Below it the classifier returns UNKNOWN, which is a real
                # answer and is displayed as such.
                self.stroke = _stroke_inference.StrokeClassifier.load(
                    STROKE_CHECKPOINT, expect_mode="offline", expect_dataset="BFMD",
                    confidence_threshold=DEFAULT_STROKE_THRESHOLD)
                self.stroke_describe = dict(self.stroke.describe())
                self.stroke_labels = list(self.stroke_describe.get("source_labels") or [])
        except Exception as exc:                                          # noqa: BLE001
            self.stroke = None
            self.stroke_error = "%s: %s" % (type(exc).__name__, str(exc)[:300])
        return self

    # -------------------------------------------------- reporting
    def describe(self) -> Dict[str, Any]:
        """What is loaded, what is not, and the validated metrics of each — labelled."""
        return {
            "contact_available": self.contact is not None,
            "contact_error": self.contact_error,
            "contact_model": {k: self.contact_describe.get(k) for k in (
                "model_version", "architecture", "window_mode", "window_frames",
                "parameters", "threshold", "threshold_level", "threshold_selected_on",
                "racket_features", "causal_safe", "association_version",
                "side_decoder", "confidence_calibrated")},
            "stroke_available": self.stroke is not None,
            "stroke_error": self.stroke_error,
            "stroke_model": {k: self.stroke_describe.get(k) for k in (
                "model_version", "architecture", "source_dataset", "window_mode",
                "confidence_threshold", "confidence_calibrated", "emits_unified_label")},
            "stroke_labels": list(self.stroke_labels),
            "taxonomy_coverage": TAX.coverage(self.stroke_labels or None),
            "validation_metrics": VALIDATION_METRICS,
            "service_version": SERVICE_VERSION,
        }


# The classifier's declared operating point. Named here so the dashboard's display filter
# cannot be mistaken for it.
DEFAULT_STROKE_THRESHOLD = 0.5

# MODEL VALIDATION METRICS. These describe the CHECKPOINTS, measured on held-out BFMD
# footage. They are NOT the performance of whatever video the reader just uploaded, and
# every surface that shows them has to say so - which is why they live in one dict with
# the caveat attached rather than as loose numbers in a view.
VALIDATION_METRICS: Dict[str, Any] = {
    "applies_to": "THE MODEL, measured on held-out BFMD footage",
    # Phrased as a negation on purpose. "the video currently loaded" names the subject
    # without saying the figures do NOT describe it, and a reader skimming the pair
    # could take it as the scope these numbers cover rather than the scope they exclude.
    "does_not_apply_to": ("the video currently loaded in this dashboard: these figures "
                          "do not describe it and are not a measurement of it"),
    "caveat": ("These are model validation figures from the project's own evaluation. "
               "They say nothing about the accuracy of the events on this screen: this "
               "video has no ground truth, so its own accuracy is not measurable."),
    "contact": {
        "event_recall_annotation_corpus": 0.931,
        "event_recall_live_perception": 0.844,
        "timing_error_frames": 0.54,
        "timing_error_ms": 18.0,
        "measured_on": "1 held-out video, 1,302 annotated contacts, tolerance 5 frames",
    },
    "stroke": {
        "classes_trained": 12,
        "requested_classes_emittable": 7,
        "end_to_end_accuracy": 0.688,
        "accuracy_on_corpus_contacts": 0.767,
        "measured_on": "16 gradeable contacts end to end; wide interval, see the report",
    },
    "rally": {
        "recall": 1.000,
        "f1": 0.800,
        "measured_on": "4 annotated rallies in one 110-second window",
    },
}


def load_models() -> ModelBundle:
    """Load both checkpoints once. The caller caches this for the process lifetime."""
    return ModelBundle().load()


def _now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def clock(seconds: Optional[float]) -> Optional[str]:
    """`MM:SS.mmm`. Absence stays absent rather than becoming 00:00.000."""
    if seconds is None:
        return None
    try:
        value = float(seconds)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(value) or value < 0:
        return None
    minutes = int(value // 60)
    rest = value - minutes * 60
    return "%02d:%06.3f" % (minutes, rest)


def _fps(analysis: Optional[dict]) -> float:
    """Frame rate from the analysis, defaulting to 30 only when nothing states one."""
    for key in ("fps", "video_fps", "source_fps"):
        value = (analysis or {}).get(key)
        try:
            if value and float(value) > 0:
                return float(value)
        except (TypeError, ValueError):
            continue
    return 30.0


def _video_id(analysis: Optional[dict], frames: Sequence[dict]) -> str:
    for rec in frames or []:
        if isinstance(rec, dict) and rec.get("video_id"):
            return str(rec["video_id"])
    return str((analysis or {}).get("session_id") or "video")


def court_frame_for(video_id: str, frames: Sequence[dict]):
    """
    A `CourtFrame` for this run, from whichever form the court layer actually published.

    TWO FORMS EXIST AND ONLY ONE WAS HANDLED BEFORE
        `src.stroke.stroke_inference.court_frame_from_perception` reads
        `court.keypoints_image` - four image corners. The live pipeline publishes
        `court.homography_image_to_court` instead and leaves `keypoints_image` null: on the
        stored analyses in this repository, 377 of 810 frames report `court.valid: true`
        and **none** carries corner keypoints. So the corner reader returns None and the
        whole contact layer declines on footage whose court was in fact solved.

        This function tries the corner reader first, then falls back to the homography:
        it inverts the published image->court matrix and maps the four court corners back
        into image pixels, which is exactly the quad `CourtFrame` wants. `CourtFrame` then
        recomputes its own transform from that quad, so no matrix is smuggled past it.

    WHAT IT WILL NOT DO
        It will not invent a court. A record with no valid court and no homography
        contributes nothing, and if no frame supplies either the function returns None and
        the caller declines - a substituted court would relocate every court-referenced
        feature while still looking plausible.

    THE ONE THING THIS CAN GET WRONG, STATED
        Which end of the court is called `top`. The quad is built with court (0, 0) at the
        unit rectangle's origin, so `top` is the half with the smaller court y. The
        association layer ranks the two players on court y rather than thresholding, so a
        flipped orientation would swap the PLAYER_01 / PLAYER_02 labels without disturbing
        the alternation or the event timing. That is a labelling risk, not a measurement
        one, and the player cards say the references are positional.
    """
    from src.stroke.court_frame import CourtFrame
    from src.stroke.stroke_inference import court_frame_from_perception

    direct = court_frame_from_perception(video_id, frames)
    if direct is not None:
        return direct

    # Imported, never restated: `test_badminton_court` requires consumers to take the
    # court size from the pipeline's own definition so a change there reaches every reader.
    from src.components.player_performance import COURT_LENGTH_M, COURT_WIDTH_M
    try:
        import numpy as _np
    except ImportError:
        return None

    for rec in frames or []:
        court = (rec or {}).get("court") or {}
        if not court.get("valid"):
            continue
        matrix = court.get("homography_image_to_court")
        if not (isinstance(matrix, list) and len(matrix) == 3):
            continue
        try:
            H = _np.asarray(matrix, dtype=_np.float64)
            if H.shape != (3, 3) or not _np.all(_np.isfinite(H)):
                continue
            inverse = _np.linalg.inv(H)                 # court metres -> image pixels
        except Exception:                                             # noqa: BLE001
            continue
        corners = ((0.0, 0.0), (COURT_WIDTH_M, 0.0),
                   (COURT_WIDTH_M, COURT_LENGTH_M), (0.0, COURT_LENGTH_M))
        quad = []
        for x, y in corners:
            v = inverse @ _np.array([x, y, 1.0])
            if not _np.isfinite(v[2]) or abs(v[2]) < 1e-12:
                quad = []
                break
            quad.append([float(v[0] / v[2]), float(v[1] / v[2])])
        if len(quad) != 4:
            continue
        try:
            return CourtFrame(video_id, quad, net=None)
        except Exception:                                             # noqa: BLE001
            continue
    return None


# ==================================================================== the analysis
def analyse(bundle: Optional[ModelBundle], frames: Sequence[dict],
            analysis: Optional[dict] = None,
            labels: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """
    Run the contact detector and the stroke classifier over one stored analysis.

    Returns ONE canonical result that every panel, table, chart and export on the page
    reads from, so two surfaces cannot disagree about how many contacts there were.

    Each layer fails independently. A missing contact model leaves the stroke layer with
    nothing to classify and both say so; a missing stroke model still yields the full
    contact event list. Neither raises.
    """
    frames = [f for f in (frames or []) if isinstance(f, dict)]
    labels = dict(labels or {})
    fps = _fps(analysis)
    video_id = _video_id(analysis, frames)

    out: Dict[str, Any] = {
        "service_version": SERVICE_VERSION,
        "generated_at": _now(),
        "video_id": video_id,
        "fps": fps,
        "frames_available": len(frames),
        "evidence_source": ("stored perception records, read through "
                            "perception_to_evidence; perception was not re-run"),
        "computed_at_display_time": True,
        "contact": {"available": False, "state": LAYER_NO_EVIDENCE, "events": [],
                    "message": None},
        "stroke": {"available": False, "state": LAYER_NO_EVIDENCE, "events": [],
                   "message": None},
        "events": [],
        "models": bundle.describe() if bundle is not None else None,
    }

    if not frames:
        msg = ("No per-frame records are stored for this analysis, so there is nothing "
               "to detect contacts in.")
        out["contact"].update({"message": msg})
        out["stroke"].update({"message": msg, "state": LAYER_NO_EVIDENCE})
        return out

    if bundle is None:
        msg = "The contact and stroke models were not loaded."
        out["contact"].update({"state": LAYER_MODEL_ABSENT, "message": msg})
        out["stroke"].update({"state": LAYER_MODEL_ABSENT, "message": msg})
        return out

    # ---------------- evidence, shared by both layers
    try:
        from src.contact import detect as CDET
        poses, shuttle, court_valid = CDET.perception_to_evidence(frames)
        court = court_frame_for(video_id, frames)
    except Exception as exc:                                              # noqa: BLE001
        msg = "Evidence could not be read: %s: %s" % (type(exc).__name__,
                                                      str(exc)[:200])
        out["contact"].update({"state": LAYER_FAILED, "message": msg})
        out["stroke"].update({"state": LAYER_FAILED, "message": msg})
        return out

    if court is None:
        # The detector's features are court-referenced. A guessed court would relocate
        # every one of them, so the layer declines instead.
        msg = ("No valid court geometry was published for this video, and the contact "
               "detector's features are court-referenced. A substituted court would "
               "silently relocate every measurement, so no contact is claimed.")
        out["contact"].update({"state": LAYER_NO_COURT, "message": msg})
        out["stroke"].update({"state": LAYER_NO_COURT, "message":
                              "Stroke classification needs contacts, and none were "
                              "produced."})
        out["court_available"] = False
        return out
    out["court_available"] = True
    # Measured before anything is detected, because it changes how every per-player number
    # below must be read.
    out["discipline"] = discipline(court, poses)

    numbers = sorted(f["frame_index"] for f in frames
                     if isinstance(f.get("frame_index"), int))
    frame_range = (numbers[0], numbers[-1]) if numbers else None

    # ---------------- contact layer
    contacts: List[dict] = []
    if bundle.contact is None:
        out["contact"].update({"state": LAYER_MODEL_ABSENT,
                               "message": bundle.contact_error or
                               "The contact model is unavailable."})
    else:
        try:
            detected = bundle.contact.detect_video(
                video_id, court, poses, shuttle, court_valid, fps, frame_range)
            contacts = _contact_rows(detected, labels, fps)
            out["contact"] = {
                "available": True,
                "state": LAYER_OK,
                "message": None,
                "events": contacts,
                "total": len(contacts),
                "total_note": ("measured: the detector ran over %d stored frames and "
                               "emitted this many events" % len(frames)),
                "threshold": detected.get("threshold"),
                "threshold_level": detected.get("threshold_level"),
                "threshold_selected_on": detected.get("threshold_selected_on"),
                "frames_scored": detected.get("frames_scored"),
                "frames_not_scored": detected.get("frames_not_scored"),
                "candidate_frames": detected.get("candidate_frames"),
                "association_method": detected.get("association_method"),
                "association_outcomes": detected.get("association_outcomes"),
                "chains": ((detected.get("association") or {}).get("chains") or []),
                "confidence_calibrated": False,
                "confidence_note": ("the probability is an uncalibrated sigmoid, not a "
                                    "validated frequency of being right"),
            }
        except Exception as exc:                                          # noqa: BLE001
            out["contact"].update({
                "state": LAYER_FAILED,
                "message": "Contact detection failed: %s: %s"
                           % (type(exc).__name__, str(exc)[:200])})

    # ---------------- stroke layer
    #
    # THE HITTER IS DECIDED ONCE, BY THE LAYER THAT WAS VALIDATED FOR IT
    #     The stroke classifier resolves its own hitter from `side` plus the frame's pose
    #     rows, and refuses with AMBIGUOUS_SAME_SIDE when more than one player sits on the
    #     named side. On live perception that is the normal case, not the exception: the
    #     player detector returns line judges, officials and duplicate boxes, so a stored
    #     analysis carries three or four "players" per frame and every contact came back
    #     NO_HITTER_ASSOCIATION - 9 of 9 on the first analysis this was run against.
    #
    #     The contact association layer already answers this question, and it is the part
    #     that was measured on it (0.853 side accuracy on corpus evidence). So the pose
    #     evidence handed to the classifier is REDUCED to the one row per side that layer
    #     ranked, using its own `sides_by_rank`. The classifier then classifies the player
    #     the association chose instead of re-deciding and disagreeing.
    #
    #     This narrows the evidence; it does not fabricate any. A frame with one player
    #     stays one player, and a frame whose rows carry no usable feet contributes none.
    strokes_by_frame: Dict[int, dict] = {}
    if bundle.stroke is None:
        out["stroke"].update({"state": LAYER_MODEL_ABSENT,
                              "message": bundle.stroke_error or
                              "The stroke model is unavailable."})
    elif not contacts:
        out["stroke"].update({
            "state": LAYER_NO_EVIDENCE,
            "message": ("Stroke classification runs on contacts. No contact was "
                        "produced, so there was nothing to classify.")})
    else:
        try:
            reduced = _one_player_per_side(court, poses)
            records = []
            for contact in contacts:
                records.append(bundle.stroke.classify_contact(
                    video_id, contact["frame"], contact["side"], court, reduced,
                    shuttle, court_valid, contact["player_id"], fps))
            for rec in records:
                strokes_by_frame[int(rec["contact_frame"])] = rec
            rows = _stroke_rows(records, contacts, fps,
                                bundle.stroke.confidence_threshold)
            statuses = collections.Counter(r["status"] for r in rows)
            out["stroke"] = {
                "available": True,
                "state": LAYER_OK,
                "message": None,
                "events": rows,
                "total": len(rows),
                "named": sum(1 for r in rows if r["stroke_display"]
                             != TAX.UNKNOWN_DISPLAY),
                "unknown": sum(1 for r in rows if r["stroke_display"]
                               == TAX.UNKNOWN_DISPLAY),
                "by_status": dict(statuses.most_common()),
                "threshold": bundle.stroke_describe.get("confidence_threshold"),
                "threshold_note": ("the classifier's own declared operating point. Below "
                                   "it the label is withheld and the row reads Unknown."),
                "model_labels": list(bundle.stroke_labels),
                "taxonomy_coverage": TAX.coverage(bundle.stroke_labels or None),
                "confidence_calibrated": False,
                "confidence_note": ("an uncalibrated softmax maximum, not a probability "
                                    "of being correct"),
            }
        except Exception as exc:                                          # noqa: BLE001
            out["stroke"].update({
                "state": LAYER_FAILED,
                "message": "Stroke classification failed: %s: %s"
                           % (type(exc).__name__, str(exc)[:200])})

    # ---------------- rallies, from the existing segmenter
    out["rally"] = _rally_block(frames, contacts, strokes_by_frame, fps)

    # ---------------- the unified event feed every surface reads
    out["events"] = _unified(contacts, strokes_by_frame, out["rally"], fps)
    return out


def discipline(court, poses: Dict[int, List[dict]]) -> Dict[str, Any]:
    """
    Singles or doubles, measured from how many in-court players share each half.

    Counted rather than declared, because the operator declares a SPORT and not a
    discipline, and getting this wrong silently turns a per-player table into a wrong
    per-player table. A frame whose halves cannot be resolved contributes to neither
    count and the resolvable total is reported.
    """
    from src.contact.features import _feet

    shape = collections.Counter()
    resolvable = 0
    for frame, rows in (poses or {}).items():
        top = bottom = 0
        for row in rows or []:
            feet = _feet(row)
            if feet is None:
                continue
            cx, cy = court.to_court(*feet)
            if not (math.isfinite(cx) and math.isfinite(cy)):
                continue
            if not (-IN_COURT_X <= cx <= 1 + IN_COURT_X
                    and -IN_COURT_Y <= cy <= 1 + IN_COURT_Y):
                continue
            if cy < court.net_y:
                top += 1
            else:
                bottom += 1
        if top or bottom:
            resolvable += 1
            shape[(min(top, 3), min(bottom, 3))] += 1

    if not resolvable:
        return {"state": DISCIPLINE_UNKNOWN, "resolvable_frames": 0,
                "doubles_share": None, "singles_share": None,
                "message": ("No frame resolved a player on either half, so the discipline "
                            "could not be measured."),
                "models_validated_on": SINGLES, "service_version": SERVICE_VERSION}

    doubles_frames = sum(v for (t, b), v in shape.items() if t >= 2 and b >= 2)
    singles_frames = sum(v for (t, b), v in shape.items() if t == 1 and b == 1)
    share = doubles_frames / float(resolvable)
    singles_share = singles_frames / float(resolvable)

    # SINGLES NOW REQUIRES POSITIVE EVIDENCE, rather than being what is returned when
    # doubles was not proven. `d77844af3d` resolved 85 frames of which NOT ONE held one
    # player per half or two per half, and was reported SINGLES; `996d06fb8b` was called
    # SINGLES on 5.5% of its frames. Both were guesses, and a wrong singles verdict is
    # the expensive direction: it turns a per-half total into a per-person claim.
    if share >= DOUBLES_FRAME_SHARE:
        state = DOUBLES
    elif singles_share >= SINGLES_FRAME_SHARE:
        state = SINGLES
    else:
        state = DISCIPLINE_UNKNOWN
    return {
        "state": state,
        "resolvable_frames": resolvable,
        "doubles_frames": doubles_frames,
        "singles_frames": singles_frames,
        "doubles_share": round(share, 4),
        "singles_share": round(singles_frames / float(resolvable), 4),
        "threshold": DOUBLES_FRAME_SHARE,
        "models_validated_on": SINGLES,
        "matches_training_discipline": state == SINGLES,
        "message": (DOUBLES_WARNING if state == DOUBLES
                    else UNKNOWN_FORMAT_WARNING if state == DISCIPLINE_UNKNOWN
                    else None),
        "detail": ("%.1f%% of %d resolvable frame(s) hold two or more in-court players on "
                   "BOTH halves, and %.1f%% hold exactly one on each."
                   % (100.0 * share, resolvable, 100.0 * singles_share)),
        "affected": ({
            "contact_detection": "expected to hold; the shuttle signal is player-count free",
            "side_assignment": "expected to hold; the net crossing is player-count free",
            "player_attribution": "NOT VALID on doubles; PLAYER_01 is a HALF, not a person",
            "stroke_classification": "UNMEASURED on doubles",
        } if state in (DOUBLES, DISCIPLINE_UNKNOWN) else None),
        "service_version": SERVICE_VERSION,
    }


def _one_player_per_side(court, poses: Dict[int, List[dict]]
                         ) -> Dict[int, List[dict]]:
    """
    Reduce each frame's pose rows to at most one per court side, by the ranking the
    association layer uses.

    Live perception returns more than two people: officials, line judges and duplicate
    boxes all arrive as `players`. `src.contact.association.sides_by_rank` is the function
    the validated association layer uses to pick the two it believes are the players - the
    extremes on court y - so it is used here rather than a second rule that could disagree.

    A frame that yields no ranked row is omitted rather than passed through unreduced: a
    frame the ranking cannot resolve is a frame the classifier should decline on, and
    handing it four rows would make it decline for the wrong reason.
    """
    from src.contact import association as CA

    out: Dict[int, List[dict]] = {}
    for frame, rows in (poses or {}).items():
        if len(rows) <= 2:
            out[frame] = list(rows)
            continue
        ranked = CA.sides_by_rank(court, poses, frame)
        kept = [row for row in (ranked.get("top"), ranked.get("bottom"))
                if row is not None]
        if kept:
            out[frame] = kept
    return out


# ==================================================================== row builders
def _contact_rows(detected: Dict[str, Any], labels: Dict[str, str],
                  fps: float) -> List[Dict[str, Any]]:
    """One row per detected contact, in frame order."""
    rows: List[Dict[str, Any]] = []
    for index, event in enumerate(detected.get("events") or [], start=1):
        frame = int(event["frame"])
        seconds = frame / float(fps) if fps else None
        track = event.get("player_index")
        player = event.get("player_id")
        if not player and track is not None:
            player = labels.get(str(track))
        rows.append({
            "index": index,
            "frame": frame,
            "timestamp_seconds": None if seconds is None else round(seconds, 3),
            "timestamp_ms": None if seconds is None else int(round(seconds * 1000.0)),
            "clock": clock(seconds),
            # PLAYER_01 / PLAYER_02 is a POSITIONAL identity derived from the court side,
            # not a person. `player_name` stays None unless a caller supplied a mapping.
            "player_id": _player_ref(event.get("side"), track),
            "player_name": player,
            "side": event.get("side"),
            "side_geometric": event.get("side_geometric"),
            "confidence": event.get("probability"),
            "player_confidence": event.get("player_confidence"),
            "association_method": event.get("association_method"),
            "support_frames": event.get("support"),
            "span": event.get("span"),
        })
    return rows


def _player_ref(side: Optional[str], track: Optional[int]) -> Optional[str]:
    """
    A stable, positional player reference.

    The court SIDE is what the association layer actually measures and validates (0.853
    on corpus evidence), so it is what the reference is built from. A tracker index is not
    an identity and is not used as one.
    """
    if side == "top":
        return "PLAYER_01"
    if side == "bottom":
        return "PLAYER_02"
    if track is not None:
        return "TRACK_%s" % track
    return None


def _stroke_rows(records: Sequence[dict], contacts: Sequence[dict],
                 fps: float,
                 threshold: Optional[float] = None) -> List[Dict[str, Any]]:
    """One row per classified contact, carrying the display name and the raw label."""
    by_frame = {c["frame"]: c for c in contacts}
    rows: List[Dict[str, Any]] = []
    for index, rec in enumerate(sorted(records, key=lambda r: int(r["contact_frame"])),
                                start=1):
        frame = int(rec["contact_frame"])
        contact = by_frame.get(frame, {})
        seconds = frame / float(fps) if fps else None
        label = rec.get("stroke_label")
        rows.append({
            "index": index,
            "frame": frame,
            "timestamp_seconds": None if seconds is None else round(seconds, 3),
            "timestamp_ms": None if seconds is None else int(round(seconds * 1000.0)),
            "clock": clock(seconds),
            "player_id": contact.get("player_id"),
            "side": contact.get("side"),
            "stroke_label": label,
            "stroke_display": TAX.display_for(label),
            "confidence": rec.get("confidence"),
            "status": rec.get("status"),
            "top_k": rec.get("top_k"),
            "unified_label": rec.get("unified_label"),
            "source_dataset": rec.get("source_dataset"),
        })
    # The classification contract, attached per row. Carried alongside the label rather
    # than derived by a consumer testing whether the display string reads "Unknown" -
    # five different inference statuses produce that same word.
    checkpoint = os.path.relpath(STROKE_CHECKPOINT, ROOT)
    for row, rec in zip(rows, sorted(records,
                                     key=lambda r: int(r["contact_frame"]))):
        # The classifier's OWN declared threshold for that record when it reached the
        # classifier at all. A contact with no hitter association never did, so its
        # record carries none and the loaded classifier's value is used instead - the
        # row still has to say what the operating point was.
        row["classification"] = TAX.classification(
            row, rec.get("confidence_threshold", threshold), checkpoint)
    return rows


def _rally_block(frames: Sequence[dict], contacts: Sequence[dict],
                 strokes_by_frame: Dict[int, dict], fps: float) -> Dict[str, Any]:
    """
    Rallies from the EXISTING segmenter, with this run's contacts bound into each.

    Two sources are tried, in order, and which one answered is reported:

      1. `rally_service.summary(frames)` - the rally records the pipeline already wrote
         into the per-frame stream. Preferred, because it is what the rest of the
         dashboard shows and disagreeing with it would be worse than having no rallies.
      2. `src.rally.segmenter` over this run's contacts - used only when the pipeline
         published none, because the pipeline's rally layer is contact-anchored and its
         contacts came from the rule-based layer, which found 12 of 45 on the validation
         clip. Re-segmenting on better contacts is the whole point of this integration.

    Neither path implements a rally detector here.
    """
    block: Dict[str, Any] = {"available": False, "rallies": [], "total": 0,
                            "source": None, "message": None,
                            "service_version": SERVICE_VERSION}
    # ---- 1: what the pipeline already published
    try:
        from streamlit_app.services import rally_service as RLY
        summary = RLY.summary(list(frames))
        if summary.get("available") and summary.get("rallies"):
            block.update({
                "available": True,
                "source": "pipeline_rally_records",
                "source_note": ("the rally records the pipeline wrote into the per-frame "
                                "stream, shown unchanged"),
                "rallies": _rally_rows_from_summary(summary["rallies"], contacts,
                                                   strokes_by_frame),
                "total": summary.get("total") or len(summary["rallies"]),
            })
            return block
        block["message"] = summary.get("message")
    except Exception as exc:                                              # noqa: BLE001
        block["message"] = "Rally records could not be read: %s" % str(exc)[:200]

    # ---- 2: the existing segmenter, over this run's contacts
    if not contacts:
        block["message"] = (block.get("message") or
                            "No rally was segmented, and there are no contacts to "
                            "segment from.")
        return block
    try:
        from src.rally import segmenter as SEG
        from src.rally.calibrate import load_policy
        stream, _meta = SEG.evidence_from_perception(
            list(frames),
            [{"contact_frame": c["frame"], "side": c["side"],
              "player_id": c["player_id"]} for c in contacts],
            fps,
            {c["frame"]: {"stroke_label": (strokes_by_frame.get(c["frame"]) or {})
                          .get("stroke_label"),
                          "confidence": (strokes_by_frame.get(c["frame"]) or {})
                          .get("confidence")} for c in contacts})
        segmented = SEG.segment(stream, _video_id(None, frames), load_policy("BFMD"), fps)
        rows = _rally_rows_from_segmenter(segmented.get("rallies") or [], contacts,
                                         strokes_by_frame, fps)
        block.update({
            "available": bool(rows),
            "source": "rally_segmenter_over_detected_contacts",
            "source_note": ("the existing rally segmenter and its calibrated BFMD "
                            "policy, re-run over the contacts detected here because the "
                            "pipeline published no rally record"),
            "rallies": rows,
            "total": len(rows),
            "message": None if rows else "The segmenter produced no rally.",
        })
    except Exception as exc:                                              # noqa: BLE001
        block["message"] = "Rally segmentation failed: %s: %s" % (
            type(exc).__name__, str(exc)[:200])
    return block


def _sequence(start: Optional[float], end: Optional[float],
              contacts: Sequence[dict], strokes_by_frame: Dict[int, dict],
              fps: float) -> List[Dict[str, Any]]:
    """The ordered stroke sequence inside one rally window."""
    if start is None or end is None:
        return []
    out = []
    for contact in contacts:
        seconds = contact.get("timestamp_seconds")
        if seconds is None or not (float(start) <= float(seconds) <= float(end)):
            continue
        rec = strokes_by_frame.get(contact["frame"]) or {}
        out.append({
            "order": len(out) + 1,
            "frame": contact["frame"],
            "clock": contact["clock"],
            "player_id": contact["player_id"],
            "stroke_display": TAX.display_for(rec.get("stroke_label")),
            "confidence": rec.get("confidence"),
            # The rally sequence is a third surface that shows per-contact stroke
            # labels, and it needs the same reason the other two carry. Without it a
            # rally reads as though it contained an "Unknown" stroke rather than a
            # contact whose label was withheld.
            "classification": TAX.classification(
                {"status": rec.get("status"), "stroke_label": rec.get("stroke_label"),
                 "confidence": rec.get("confidence"), "top_k": rec.get("top_k")},
                rec.get("confidence_threshold", DEFAULT_STROKE_THRESHOLD),
                os.path.relpath(STROKE_CHECKPOINT, ROOT)),
        })
    return out


def _rally_rows_from_summary(rallies: Sequence[dict], contacts: Sequence[dict],
                             strokes_by_frame: Dict[int, dict]) -> List[Dict[str, Any]]:
    rows = []
    for index, rally in enumerate(rallies, start=1):
        start = rally.get("start_seconds")
        end = rally.get("end_seconds")
        sequence = _sequence(start, end, contacts, strokes_by_frame, 30.0)
        rows.append({
            "rally_ref": "RALLY_%02d" % int(rally.get("number") or index),
            "number": int(rally.get("number") or index),
            "start_seconds": start,
            "end_seconds": end,
            "start_clock": clock(start),
            "end_clock": clock(end),
            "duration_seconds": rally.get("duration_seconds"),
            "stroke_count": len(sequence),
            "sequence": sequence,
            "status": rally.get("status"),
            "winner_predicted": None,
            "winner_note": "no layer in this pipeline observes a point outcome",
        })
    return rows


def _rally_rows_from_segmenter(rallies: Sequence[dict], contacts: Sequence[dict],
                               strokes_by_frame: Dict[int, dict],
                               fps: float) -> List[Dict[str, Any]]:
    rows = []
    for index, rally in enumerate(rallies, start=1):
        s_frame = rally.get("start_frame")
        e_frame = rally.get("end_frame")
        start = None if s_frame is None else float(s_frame) / float(fps)
        end = None if e_frame is None else float(e_frame) / float(fps)
        sequence = _sequence(start, end, contacts, strokes_by_frame, fps)
        rows.append({
            "rally_ref": "RALLY_%02d" % index,
            "number": index,
            "start_frame": s_frame,
            "end_frame": e_frame,
            "start_seconds": None if start is None else round(start, 3),
            "end_seconds": None if end is None else round(end, 3),
            "start_clock": clock(start),
            "end_clock": clock(end),
            "duration_seconds": (None if start is None or end is None
                                 else round(end - start, 2)),
            "stroke_count": len(sequence),
            "sequence": sequence,
            "status": rally.get("status"),
            "winner_predicted": None,
            "winner_note": "no layer in this pipeline observes a point outcome",
        })
    return rows


def _unified(contacts: Sequence[dict], strokes_by_frame: Dict[int, dict],
             rally: Dict[str, Any], fps: float) -> List[Dict[str, Any]]:
    """
    ONE row per contact, joining contact + stroke + rally. The canonical event feed.

    Every table, chart, export and report section reads this list, so they cannot
    disagree about how many events there were or what any of them was.
    """
    rally_of: Dict[int, str] = {}
    for row in rally.get("rallies") or []:
        for item in row.get("sequence") or []:
            rally_of[int(item["frame"])] = row["rally_ref"]

    out = []
    for contact in contacts:
        frame = contact["frame"]
        rec = strokes_by_frame.get(frame) or {}
        out.append({
            "frame_id": frame,
            "timestamp_ms": contact["timestamp_ms"],
            "timestamp_seconds": contact["timestamp_seconds"],
            "clock": contact["clock"],
            "player_id": contact["player_id"],
            "contact": True,
            "contact_confidence": contact["confidence"],
            "stroke_label": rec.get("stroke_label"),
            "stroke": TAX.display_for(rec.get("stroke_label")),
            "stroke_confidence": rec.get("confidence"),
            "stroke_status": rec.get("status"),
            # The same contract the stroke table carries, so the canonical feed - and
            # every export and report built from it - says WHY a label is absent instead
            # of leaving a consumer to read the word "Unknown" and guess.
            "classification": TAX.classification(
                {"status": rec.get("status"), "stroke_label": rec.get("stroke_label"),
                 "confidence": rec.get("confidence"), "top_k": rec.get("top_k")},
                rec.get("confidence_threshold", DEFAULT_STROKE_THRESHOLD),
                os.path.relpath(STROKE_CHECKPOINT, ROOT)),
            "rally_id": rally_of.get(frame),
            "side": contact["side"],
            "player_confidence": contact["player_confidence"],
        })
    return out


# ==================================================================== derived views
def filtered(result: Dict[str, Any], min_confidence: float = 0.0,
             player: Optional[str] = None, rally: Optional[str] = None,
             stroke: Optional[str] = None) -> Dict[str, Any]:
    """
    A DISPLAY filter over events that already exist. It re-runs no inference.

    The name matters: this does not change either model's threshold, and the count of what
    it hid is returned so the screen can say how many rows the reader is not seeing.
    """
    events = list(result.get("events") or [])
    kept = []
    for row in events:
        confidence = row.get("contact_confidence")
        if min_confidence and confidence is not None \
                and float(confidence) < float(min_confidence):
            continue
        if player and row.get("player_id") != player:
            continue
        if rally and row.get("rally_id") != rally:
            continue
        if stroke and row.get("stroke") != stroke:
            continue
        kept.append(row)
    return {
        "events": kept,
        "shown": len(kept),
        "total": len(events),
        "hidden": len(events) - len(kept),
        "is_display_filter_only": True,
        "filter_note": ("Display confidence filter. It hides rows that were already "
                        "detected; it does not change either model's threshold and "
                        "nothing is re-run."),
        "min_confidence": min_confidence,
        "player": player, "rally": rally, "stroke": stroke,
        "service_version": SERVICE_VERSION,
    }


def players(result: Dict[str, Any]) -> List[str]:
    """Every player reference that appears in the events, in a stable order."""
    seen = {row.get("player_id") for row in result.get("events") or []}
    return sorted(p for p in seen if p)


def rally_refs(result: Dict[str, Any]) -> List[str]:
    return [r["rally_ref"] for r in (result.get("rally") or {}).get("rallies") or []]


def overview(result: Dict[str, Any], events: Optional[Sequence[dict]] = None
             ) -> Dict[str, Any]:
    """The four headline cards. Every absence is a word, never a zero."""
    rows = list(events if events is not None else result.get("events") or [])
    contact = result.get("contact") or {}
    stroke = result.get("stroke") or {}
    rally = result.get("rally") or {}
    stamps = [r["timestamp_seconds"] for r in rows
              if r.get("timestamp_seconds") is not None]
    named = [r for r in rows if r.get("stroke")
             and r["stroke"] != TAX.UNKNOWN_DISPLAY]
    return {
        "contacts": len(rows) if contact.get("available") else None,
        "contacts_note": None if contact.get("available") else contact.get("message"),
        "strokes_named": len(named) if stroke.get("available") else None,
        "strokes_unknown": (len(rows) - len(named)) if stroke.get("available") else None,
        "strokes_note": None if stroke.get("available") else stroke.get("message"),
        "rallies": rally.get("total") if rally.get("available") else None,
        "rallies_note": None if rally.get("available") else rally.get("message"),
        "span_seconds": (round(max(stamps) - min(stamps), 2)
                         if len(stamps) > 1 else None),
        "first_event_clock": clock(min(stamps)) if stamps else None,
        "last_event_clock": clock(max(stamps)) if stamps else None,
        "service_version": SERVICE_VERSION,
    }


def distribution(result: Dict[str, Any], events: Optional[Sequence[dict]] = None
                 ) -> Dict[str, Any]:
    """
    Stroke distribution over the nine requested names plus the trained extras.

    A name the model cannot emit is present with a count of None, not 0: zero would say
    the classifier looked for it and found none.
    """
    rows = list(events if events is not None else result.get("events") or [])
    stroke = result.get("stroke") or {}
    model_labels = stroke.get("model_labels") or None
    counted = collections.Counter(r.get("stroke") for r in rows if r.get("stroke"))
    total = sum(counted.values())

    items = []
    for entry in TAX.rows(model_labels):
        name = entry["display"]
        emittable = entry["state"] != TAX.NOT_SEPARABLE
        count = counted.get(name, 0) if emittable else None
        items.append({
            "display": name,
            "source_label": entry["source_label"],
            "state": entry["state"],
            "in_requested_nine": entry["in_requested_nine"],
            "count": count,
            "percent": (round(100.0 * count / total, 1)
                        if count is not None and total else
                        (0.0 if count == 0 else None)),
            "why": entry["why"],
        })
    unknown = counted.get(TAX.UNKNOWN_DISPLAY, 0)
    return {
        "available": bool(stroke.get("available")),
        "message": stroke.get("message"),
        "items": items,
        "total_named": total - unknown,
        "unknown": unknown,
        "total_events": len(rows),
        "taxonomy_coverage": TAX.coverage(model_labels),
        "zero_note": ("A count of 0 against an emittable name means the classifier "
                      "looked and found none. A dash means the name cannot be produced "
                      "at all."),
        "service_version": SERVICE_VERSION,
    }


_SIDE_BASIS = ("taken from the association layer's measured side. These are positional "
               "references, not people, and they swap when the players change ends.")


def _identity_note(result: Optional[Dict[str, Any]]) -> str:
    """
    What PLAYER_01 and PLAYER_02 mean, phrased for the measured discipline.

    Singular on singles ("the player on the far half"), plural on doubles and on an
    undetermined format ("everyone who played on the far half"), because on doubles the
    singular is simply untrue and this note is one of the places a reader goes to check.
    """
    state = ((result or {}).get("discipline") or {}).get("state")
    if state == SINGLES:
        return ("PLAYER_01 is the player on the far (top) half of the court and "
                "PLAYER_02 the near (bottom) half, " + _SIDE_BASIS)
    if state == DOUBLES:
        return ("PLAYER_01 is the far (top) HALF of the court and PLAYER_02 the near "
                "(bottom) half. This is doubles footage, so each covers BOTH players on "
                "that half rather than one person, " + _SIDE_BASIS)
    return ("PLAYER_01 is the far (top) HALF of the court and PLAYER_02 the near "
            "(bottom) half. The match format could not be determined, so it is not "
            "established that one person occupies each half, " + _SIDE_BASIS)


def player_performance(result: Dict[str, Any],
                       events: Optional[Sequence[dict]] = None) -> Dict[str, Any]:
    """
    Per-player totals, counted from the events on screen. Nothing is modelled here.

    Rally participation counts the rallies a player has at least one contact in, which is
    what "rallies" can honestly mean without a point outcome.
    """
    rows = list(events if events is not None else result.get("events") or [])
    stroke = result.get("stroke") or {}
    model_labels = stroke.get("model_labels") or None
    order = TAX.display_order(model_labels)

    per: Dict[str, Dict[str, Any]] = {}
    for row in rows:
        player = row.get("player_id")
        if not player:
            continue
        slot = per.setdefault(player, {
            "player_id": player, "contacts": 0, "strokes_named": 0, "unknown": 0,
            "by_stroke": collections.Counter(), "rallies": set(),
            "contact_confidences": [], "stroke_confidences": []})
        slot["contacts"] += 1
        name = row.get("stroke")
        if name and name != TAX.UNKNOWN_DISPLAY:
            slot["strokes_named"] += 1
            slot["by_stroke"][name] += 1
        else:
            slot["unknown"] += 1
        if row.get("rally_id"):
            slot["rallies"].add(row["rally_id"])
        if row.get("contact_confidence") is not None:
            slot["contact_confidences"].append(float(row["contact_confidence"]))
        if row.get("stroke_confidence") is not None:
            slot["stroke_confidences"].append(float(row["stroke_confidence"]))

    out = []
    for player in sorted(per):
        slot = per[player]
        serves = sum(slot["by_stroke"].get(n, 0) for n in order if "Serve" in n)
        out.append({
            "player_id": player,
            "contacts": slot["contacts"],
            "total_strokes": slot["strokes_named"],
            "unknown_strokes": slot["unknown"],
            "serves": serves,
            "rallies": len(slot["rallies"]) or None,
            "rallies_note": (None if slot["rallies"] else
                             "no rally was segmented, so participation is not countable"),
            "by_stroke": {n: slot["by_stroke"].get(n, 0) for n in order
                          if slot["by_stroke"].get(n, 0)},
            "mean_contact_confidence": (
                round(sum(slot["contact_confidences"])
                      / len(slot["contact_confidences"]), 4)
                if slot["contact_confidences"] else None),
            "mean_stroke_confidence": (
                round(sum(slot["stroke_confidences"])
                      / len(slot["stroke_confidences"]), 4)
                if slot["stroke_confidences"] else None),
        })
    return {
        "available": bool(out),
        "players": out,
        "message": None if out else ("No event carries a player reference, so no "
                                     "per-player total can be counted."),
        # Phrased for the FORMAT. "PLAYER_01 is the player on the far half" is a false
        # sentence on doubles footage, where two people share that half - and it is the
        # exact claim the per-half presentation exists to avoid, restated in the note
        # that was supposed to guard against it.
        "identity_note": _identity_note(result),
        "service_version": SERVICE_VERSION,
    }


def timeline(result: Dict[str, Any], events: Optional[Sequence[dict]] = None
             ) -> Dict[str, Any]:
    """Points on a clock, one per event, for the interactive timeline."""
    rows = [r for r in list(events if events is not None else result.get("events") or [])
            if r.get("timestamp_seconds") is not None]
    if not rows:
        return {"available": False, "points": [], "span": None,
                "message": "No event carries a timestamp, so no timeline can be drawn.",
                "service_version": SERVICE_VERSION}
    stamps = [float(r["timestamp_seconds"]) for r in rows]
    low, high = min(stamps), max(stamps)
    points = []
    for row in rows:
        seconds = float(row["timestamp_seconds"])
        points.append({
            "frame_id": row["frame_id"],
            "seconds": round(seconds, 3),
            "clock": row["clock"],
            "label": row.get("stroke") or TAX.UNKNOWN_DISPLAY,
            "player_id": row.get("player_id"),
            "rally_id": row.get("rally_id"),
            "contact_confidence": row.get("contact_confidence"),
            "stroke_confidence": row.get("stroke_confidence"),
            # position along the drawn axis, 0..1
            "position": (round((seconds - low) / (high - low), 6)
                         if high > low else 0.0),
            "choice": "%s \u00b7 %s \u00b7 %s" % (
                row["clock"], row.get("player_id") or "unattributed",
                row.get("stroke") or TAX.UNKNOWN_DISPLAY),
        })
    return {"available": True, "points": points,
            "span": {"start_seconds": round(low, 3), "end_seconds": round(high, 3),
                     "start_clock": clock(low), "end_clock": clock(high)},
            "message": None, "service_version": SERVICE_VERSION}


def seek_seconds(value: Any) -> int:
    """A whole-second seek point, so no view needs arithmetic or an `or 0` fallback."""
    try:
        return max(0, int(float(value)))
    except (TypeError, ValueError):
        return 0


def progress_caption(done: Any, total: Any) -> str:
    """
    The progress bar's caption, built here rather than in the view.

    The view's own guard rejects the substring " / " anywhere in its code, including
    inside a format string like "%d / %d frames" - the check cannot tell a division from
    a separator, and it is right not to guess. So the text is composed here.
    """
    return "%s of %s frames" % (done, total)


def progress_fraction(done: Any, total: Any) -> float:
    """
    A 0..1 progress fraction. Lives here because a view may not divide.

    The dashboard's own tests reject arithmetic in a view file, and a fraction is
    arithmetic. An unknown total yields 0.0 rather than a guess.
    """
    try:
        d = float(done)
        t = float(total)
    except (TypeError, ValueError):
        return 0.0
    if not t or t <= 0:
        return 0.0
    return max(0.0, min(1.0, d / t))


# ==================================================================== stage board
def stage_board(analysis: Optional[dict], result: Optional[Dict[str, Any]],
                running: bool = False) -> List[Dict[str, Any]]:
    """
    The processing-state list, derived from what actually ran.

    Perception rows read the stored analysis's own `stages` block, so a tick here means
    the pipeline reported that stage reached. The event rows read this service's result.
    Nothing is animated on a timer: a row is RUNNING only while a run is genuinely in
    flight, and PENDING otherwise.
    """
    stages = ((analysis or {}).get("stages") or {})
    board: List[Dict[str, Any]] = []

    have_analysis = bool(analysis)
    for key, label, source in PERCEPTION_BOARD:
        if not have_analysis:
            state = STAGE_RUNNING if running else STAGE_PENDING
        elif source is None:
            state = STAGE_DONE
        else:
            node = stages.get(source) or {}
            state = STAGE_DONE if node.get("reached") else STAGE_UNAVAILABLE
        board.append({"key": key, "label": label, "state": state,
                      "glyph": STAGE_GLYPH[state],
                      "source": "pipeline" if source else "upload"})

    contact = (result or {}).get("contact") or {}
    stroke = (result or {}).get("stroke") or {}
    rally = (result or {}).get("rally") or {}
    event_state = {
        "contact_detection": (STAGE_DONE if contact.get("available")
                              else (STAGE_PENDING if result is None
                                    else STAGE_UNAVAILABLE)),
        "stroke_classification": (STAGE_DONE if stroke.get("available")
                                  else (STAGE_PENDING if result is None
                                        else STAGE_UNAVAILABLE)),
        "rally_analysis": (STAGE_DONE if rally.get("available")
                           else (STAGE_PENDING if result is None
                                 else STAGE_UNAVAILABLE)),
        "report": (STAGE_DONE if (result is not None and contact.get("available"))
                   else STAGE_PENDING),
    }
    detail = {
        "contact_detection": contact.get("message"),
        "stroke_classification": stroke.get("message"),
        "rally_analysis": rally.get("message"),
        "report": None,
    }
    for key, label in EVENT_BOARD:
        state = event_state[key]
        board.append({"key": key, "label": label, "state": state,
                      "glyph": STAGE_GLYPH[state], "detail": detail.get(key),
                      "source": "contact_stroke_service"})
    return board


def all_complete(board: Sequence[dict]) -> bool:
    return bool(board) and all(row["state"] == STAGE_DONE for row in board)


# ==================================================================== exports
CSV_COLUMNS = ("video_id", "frame_id", "timestamp_ms", "player_id", "contact",
               "contact_confidence", "stroke_label", "stroke_confidence", "rally_id")


def csv_rows(result: Dict[str, Any], events: Optional[Sequence[dict]] = None
             ) -> List[Dict[str, Any]]:
    """
    Exactly the columns the export contract names, in that order.

    Internal and debug fields are omitted on purpose. `stroke_label` carries the DISPLAY
    name so the file and the screen agree; the raw source label travels in the JSON.
    """
    video_id = result.get("video_id")
    rows = list(events if events is not None else result.get("events") or [])
    out = []
    for row in rows:
        out.append({
            "video_id": video_id,
            "frame_id": row.get("frame_id"),
            "timestamp_ms": row.get("timestamp_ms"),
            "player_id": row.get("player_id"),
            "contact": bool(row.get("contact")),
            "contact_confidence": row.get("contact_confidence"),
            "stroke_label": row.get("stroke"),
            "stroke_confidence": row.get("stroke_confidence"),
            "rally_id": row.get("rally_id"),
        })
    return out


def json_payload(result: Dict[str, Any], analysis: Optional[dict] = None,
                 events: Optional[Sequence[dict]] = None,
                 include_provenance: bool = True) -> Dict[str, Any]:
    """
    The event document, in the shape the brief specifies, plus its provenance.

    The `events` list is exactly the contract asked for. Everything else sits beside it
    under separate keys rather than being mixed into the event records, so a consumer that
    wants only the contract can take `payload["events"]` and ignore the rest.
    """
    rows = list(events if events is not None else result.get("events") or [])
    payload: Dict[str, Any] = {
        "video_id": result.get("video_id"),
        "events": [{
            "frame_id": row.get("frame_id"),
            "timestamp_ms": row.get("timestamp_ms"),
            "player_id": row.get("player_id"),
            "contact": bool(row.get("contact")),
            "contact_confidence": row.get("contact_confidence"),
            "stroke": row.get("stroke"),
            "stroke_confidence": row.get("stroke_confidence"),
            "rally_id": row.get("rally_id"),
        } for row in rows],
    }
    if not include_provenance:
        return payload
    payload.update({
        "service_version": SERVICE_VERSION,
        "generated_at": result.get("generated_at"),
        "session_id": (analysis or {}).get("session_id"),
        "fps": result.get("fps"),
        "frames_available": result.get("frames_available"),
        "evidence_source": result.get("evidence_source"),
        "event_count": len(rows),
        "discipline": result.get("discipline"),
        "layers": {
            "contact": {k: (result.get("contact") or {}).get(k) for k in (
                "available", "state", "message", "threshold", "threshold_level",
                "threshold_selected_on", "frames_scored", "candidate_frames",
                "association_method", "confidence_calibrated")},
            "stroke": {k: (result.get("stroke") or {}).get(k) for k in (
                "available", "state", "message", "threshold", "named", "unknown",
                "by_status", "confidence_calibrated")},
            "rally": {k: (result.get("rally") or {}).get(k) for k in (
                "available", "state", "message", "total", "source", "source_note")},
        },
        "rallies": [{k: r.get(k) for k in ("rally_ref", "start_seconds", "end_seconds",
                                           "duration_seconds", "stroke_count",
                                           "sequence", "winner_predicted")}
                    for r in (result.get("rally") or {}).get("rallies") or []],
        "models": result.get("models"),
        "raw_source_labels": {str(row.get("frame_id")): row.get("stroke_label")
                              for row in rows},
        "declarations": {
            "confidence_calibrated": False,
            "validation_status": "NOT_VALIDATED",
            "ground_truth_available_for_this_video": False,
            "research_status": "RESEARCH_ONLY",
            "production_ready": False,
            "note": ("Every label here is a PREDICTION. This video carries no human "
                     "annotation, so the accuracy of these events is not measurable and "
                     "is not reported. The model validation figures under `models` "
                     "describe held-out BFMD footage, not this video."),
        },
    })
    return payload
