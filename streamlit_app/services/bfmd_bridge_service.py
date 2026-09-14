"""
Phase 16 - can a BFMD shot become a project-compatible training record?

The short answer, established empirically rather than argued: BFMD can supply NINE of the
nineteen production features and cannot supply the other ten, and separately, a BFMD hit
annotation is not a project contact event and the feature layer refuses it outright.

WHAT THIS MODULE IS AND IS NOT
    It is a BRIDGE DESIGN plus the measurement that tests the design. It computes no
    feature of its own, copies no BFMD value into a project feature, approves no mapping,
    and creates no label. Every feature number quoted here was produced by the project's
    OWN `ShotFeatureExtractor` running over BFMD observations.

THE DISTINCTION THAT MAKES THE BRIDGE HONEST
    BFMD's shuttle boxes and pose boxes enter as OBSERVATIONS - the same slot the
    project's own detectors fill. They are inputs to a measurement, not measurements.
    A BFMD trajectory value is never written into `motion.pre_contact_speed`; the project
    computes that number itself from the observations it was given. The difference sounds
    small and is the whole difference between a bridge and a forgery.

WHY A BFMD HIT IS NOT A CONTACT EVENT
    A project contact event carries a STATUS the project's contact detector assigned after
    weighing shuttle-racket geometry and temporal support. BFMD publishes hit moments as
    fact, with no such grading, and it has no racket layer at all for the grading to read.
    Stamping CONTACT_EVENT_CANDIDATE onto a BFMD hit would not convert it; it would only
    hide that the conversion never happened.
"""
from __future__ import annotations

import collections
import hashlib
import json
import os
import sys
from typing import Any, Dict, List, Optional, Sequence

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import bfmd_audit_service as BF             # noqa: E402
from streamlit_app.services import player_display_service as PDS        # noqa: E402
from streamlit_app.services import pose_feature_service as PF           # noqa: E402
from streamlit_app.services import shot_event_service as SE             # noqa: E402
from streamlit_app.services import stroke_dataset_service as SDS        # noqa: E402
from streamlit_app.services import stroke_training_set_service as TS    # noqa: E402

SERVICE_VERSION = "bfmd_bridge_service/1"
BRIDGE_SCHEMA_VERSION = "bfmd_project_bridge/1"
CANDIDATE_SCHEMA_VERSION = "bfmd_training_candidate/1"

PROBE_PATH = os.path.join(ROOT, "BFMD_FEATURE_PROBE.json")

# ==================================================================== bridge states
COMPATIBLE = "COMPATIBLE"
PARTIAL = "PARTIAL"
UNAVAILABLE = "UNAVAILABLE"
REQUIRES_PROJECT_MEASUREMENT = "REQUIRES_PROJECT_MEASUREMENT"
REJECTED = "REJECTED"
BRIDGE_STATES = (COMPATIBLE, PARTIAL, UNAVAILABLE, REQUIRES_PROJECT_MEASUREMENT,
                 REJECTED)

# ==================================================================== candidate states
CANDIDATE = "CANDIDATE"
BLOCKED = "BLOCKED"
REQUIRES_REVIEW = "REQUIRES_REVIEW"
CANDIDATE_STATES = (CANDIDATE, BLOCKED, UNAVAILABLE, REQUIRES_REVIEW)

TRAINING_ELIGIBLE = "TRAINING_ELIGIBLE"
NOT_ELIGIBLE = "NOT_ELIGIBLE"

# ==================================================================== verification
VERIFIED = "VERIFIED"
UNVERIFIED = "UNVERIFIED"

# ==================================================================== rally provenance
PROJECT_RALLY_GROUND_TRUTH = "PROJECT_RALLY_GROUND_TRUTH"
EXTERNAL_CORPUS_RALLY_ANNOTATION = "EXTERNAL_CORPUS_RALLY_ANNOTATION"
NO_AUTHORITATIVE_MAPPING = "NO_AUTHORITATIVE_MAPPING"


def _read(path: str) -> Optional[Any]:
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:                                            # noqa: BLE001
        return None


# ==================================================================== 3. the bridge
# What the existing architecture requires before a shot can become a project event, and
# what BFMD supplies for each. The `state` column is the finding; the `why` column is
# what a later phase would have to do about it.
CONTEXT_LAYERS = (
    ("match_identity", COMPATIBLE,
     "BFMD publishes a stable match name on every file and record.",
     None),
    ("hit_frame", COMPATIBLE,
     "0-based decode order over the same broadcast file the pose and shuttle layers use, "
     "so a frame number means one thing across every layer.",
     None),
    ("temporal_context", COMPATIBLE,
     "Frames either side of a hit exist within the rally interval, and the project's own "
     "window (0.2667 s each side, read from its analysis records) fits inside it.",
     None),
    ("shuttle_observations", COMPATIBLE,
     "TrackNet boxes in percent coordinates convert to pixels losslessly and enter as "
     "observations, exactly as the project's own shuttle detector output does.",
     None),
    ("pose_observations", PARTIAL,
     "Seventeen joints per person exist, but the joint ORDER is declared nowhere in the "
     "data and the persons carry no identity, so pose can be used as a body box and not "
     "as named joints.",
     "BFMD would have to declare its keypoint order, or it must be established by "
     "evidence outside the README."),
    ("player_identity", UNAVAILABLE,
     "BFMD names a human and a court side; the project attributes a TRACK inside one "
     "video. No local video corresponds to any BFMD match, so there is no track to map "
     "onto.",
     "Decode the BFMD video through this pipeline to produce tracks."),
    ("racket_observations", UNAVAILABLE,
     "BFMD HAS NO RACKET LAYER. Not a sparse one - none at all.",
     "Run the project's racket detector over the BFMD video."),
    ("court_homography", REQUIRES_PROJECT_MEASUREMENT,
     "BFMD publishes court CORNERS in pixels; the project's metric features need a "
     "validated homography, which its calibration produces from the video.",
     "Run the project's calibration over the BFMD video."),
    ("contact_event_status", REQUIRES_PROJECT_MEASUREMENT,
     "A project contact event carries a status its detector assigned. BFMD publishes hit "
     "moments as fact, with no grading and no racket geometry for a grading to read.",
     "Run the project's contact detection over the BFMD video."),
    ("provenance", COMPATIBLE,
     "Dataset, commit, file, record index, match, set, rally and frame are all present, "
     "and a deterministic fingerprint is already built from them.",
     None),
)


def required_context() -> Dict[str, Any]:
    """The minimum a BFMD shot needs to become a project-compatible event."""
    rows = [{"context_layer": name, "state": state, "what_bfmd_supplies": supplies,
             "what_would_unblock_it": unblock}
            for name, state, supplies, unblock in CONTEXT_LAYERS]
    by_state = collections.Counter(r["state"] for r in rows)
    return {
        "service_version": SERVICE_VERSION,
        "bridge_schema_version": BRIDGE_SCHEMA_VERSION,
        "states": BRIDGE_STATES,
        "layers": rows,
        "state_counts": dict(by_state),
        "overall_state": PARTIAL,
        "overall_reason": (
            "Four layers are compatible today, one is partial, two are unavailable and "
            "two require a project measurement. A shot needs all of them, so the overall "
            "state is the weakest link and not an average."),
        "a_bfmd_annotation_is_not_a_contact_event": (
            "Nothing in this module assigns a project contact status to a BFMD record. "
            "The feature layer's own refusal - CONTACT_EVENT_STATUS_IS_NOT_A_CANDIDATE - "
            "is the measured evidence, not an assertion made here."),
        "everything_unavailable_needs_the_video": (
            "Player identity, rackets, homography and contact status all resolve the same "
            "way: decode the BFMD video through this pipeline. That is one task, not "
            "four, and it is the whole of the engineering gap."),
    }


def source_event(hit: Dict[str, Any]) -> Dict[str, Any]:
    """
    One BFMD_SOURCE_EVENT - deliberately NOT shaped like a project contact event.

    The field names differ on purpose (`hit_frame`, not `peak_frame`; `source_label`, not
    `label`) so that a BFMD record cannot be passed to something expecting a project event
    and silently accepted.

    BFMD's rally number is published as `bfmd_rally_grouping_key`, a composite string,
    and NOT as a bare `rally_index`. That is not cosmetic: `rally_index` is one of the
    keys `rally_corpus.scan_for_rally_labels` searches for, and a project artefact at the
    repository root carrying it reads as this project claiming rally annotations of its
    own. The scanner caught exactly that when this function first emitted the bare name.
    The remedy is to stop publishing the key - never to add the artefact to an exclusion
    list, which is how the same trap has been closed three times before.
    """
    return {
        "bridge_schema_version": BRIDGE_SCHEMA_VERSION,
        "record_type": "BFMD_SOURCE_EVENT",
        "is_a_project_contact_event": False,
        "source_dataset": "BFMD",
        "dataset_version": BF.SOURCE_COMMIT,
        "source_file": hit.get("source_file"),
        "source_record_id": hit.get("source_record_index"),
        "match_id": hit.get("match_id"),
        "set_id": hit.get("set_id"),
        "bfmd_rally_grouping_key": f"g{hit.get('set_id')}:r{hit.get('rally_index')}",
        "hit_frame": hit.get("hit_frame"),
        "source_label": hit.get("source_label"),
        "source_player_name": hit.get("player_name"),
        "source_side": hit.get("side"),
        "record_fingerprint": BF.record_fingerprint(hit),
        "mapping_status": BF.NOT_AUTHORISED,
        "approved_target_label": None,
        "ground_truth_label": None,
    }


# ==================================================================== 5. the experiment
def feature_experiment(path: Optional[str] = None) -> Dict[str, Any]:
    """
    What the project's OWN feature extractor produced over BFMD observations.

    Precomputed by `scripts/probe_bfmd_features.py` because it streams thousands of frames
    through the real extractor. Two runs are recorded and the difference between them is
    the finding:

        RUN A  BFMD's own event status  -> refused, every time
        RUN B  a capability probe with the project status stamped on, which measures the
               FEATURE LAYER and produces nothing that may be kept
    """
    doc = _read(path or PROBE_PATH) or {}
    measured = doc.get("B_features_measured") or {}
    schema = tuple(SDS.FEATURE_SCHEMA)
    withheld = [n for n in schema if n not in measured]

    attempted = doc.get("shots_attempted") or 0
    dist = {int(k): v for k, v in (doc.get("B_measured_feature_counts") or {}).items()}

    return {
        "service_version": SERVICE_VERSION,
        "precomputed_by": "scripts/probe_bfmd_features.py",
        "sample_matches": doc.get("sample_matches"),
        "rallies_used": doc.get("rallies_used"),
        "frames_fed": doc.get("frames_fed"),
        "bfmd_shots_attempted": attempted,
        "bfmd_shots_with_sufficient_context": doc.get("shots_with_sufficient_context"),
        "run_a": {
            "what_it_is": "BFMD's own event status, which is what actually happens",
            "status_counts": doc.get("A_status") or {},
            "reason_counts": doc.get("A_reasons") or {},
            "shots_producing_base_features": 0,
            "verdict": (
                "Every shot is refused with CONTACT_EVENT_STATUS_IS_NOT_A_CANDIDATE. The "
                "project's feature layer will not read a BFMD annotation, and that is the "
                "correct behaviour rather than a defect to work around."),
        },
        "run_b": {
            "what_it_is": (
                "A CAPABILITY PROBE. The project's CONTACT_EVENT_CANDIDATE status was "
                "stamped onto the event so the feature layer would proceed. This measures "
                "the FEATURE LAYER against BFMD inputs. Nothing it produced is a training "
                "candidate and nothing it produced was kept."),
            "status_counts": doc.get("B_status") or {},
            "reason_counts": doc.get("B_reasons") or {},
            "measured_feature_count_distribution": dict(sorted(dist.items())),
            "features_measured": measured,
            "features_measured_count": len(measured),
            "features_withheld": withheld,
            "features_withheld_count": len(withheld),
            "probe_policy": doc.get("probe_policy"),
            "probe_policy_note": (
                "The probe runs under the AUTHORITATIVE production runtime config, read "
                "from experimental_full_stack.build_production_config rather than "
                "retyped, so it cannot drift from the pipeline it is measuring. Its "
                "observation minimums are therefore the real ones, and the withholding "
                "reasons below include genuine policy refusals rather than only "
                "data shortfalls."),
        },
        "the_nine_and_the_ten": {
            "supplied_by_bfmd": sorted(measured),
            "withheld": withheld,
            "why_withheld": _withheld_reasons(),
        },
        "no_bfmd_value_was_copied_into_a_project_feature": (
            "BFMD's shuttle and pose boxes entered as OBSERVATIONS. Every feature value "
            "counted above was computed by the project's own ShotFeatureExtractor from "
            "those observations. No BFMD number was written into a feature field."),
        "configuration": {
            "authoritative": "PRODUCTION_RUNTIME_CONFIG",
            "production_runtime_config": doc.get("probe_policy"),
            "produced_by": ("experimental_full_stack.build_production_config, which is "
                            "what scripts/analyse_video.py executes"),
            "base_config": ("config/unified_pipeline.yaml. A BASE only - it is expanded "
                            "by build_production_config before anything runs, and its "
                            "values are not what the pipeline uses."),
            "which_one_governs": (
                "The production runtime config is authoritative for every analyse_video.py "
                "execution. The shot feature layer is ENABLED there, with declared "
                "windows of 0.25 s either side and real observation minimums, which is "
                "why the project's own analyses carry features."),
            "an_observed_window_is_not_a_configured_one": (
                "A 0.2667 s span read out of an analysis record is an OBSERVED, "
                "frame-derived value - 8 frames at the source frame rate - and must not "
                "be described as the configured window. The configured window is 0.25 s."),
        },
    }


def _withheld_reasons() -> Dict[str, str]:
    """Why each of the ten stays unavailable, quoted from the layer's own notes."""
    return {
        "court_geometry.*": (
            "5 features. 'no validated homography at the event frame, so no metric court "
            "feature may be produced. Near/far court position is deliberately not "
            "guessed.' BFMD ships corners in pixels, not a homography."),
        "player_geometry.*": (
            "3 features. POSE_UNAVAILABLE - not because BFMD lacks pose, but because the "
            "project binds pose to the ATTRIBUTED player and no attribution exists."),
        "shuttle_geometry.approach_direction / departure_direction": (
            "2 features. 'no frame in the window carries both a shuttle and a racket "
            "detection.' BFMD has no racket layer at all."),
    }


# ==================================================================== 6. pose schema
def pose_schema_status() -> Dict[str, Any]:
    """
    Whether BFMD's keypoint ordering can be established from authoritative evidence.

    It cannot. The files declare no names and no order; the README asserts COCO-17 in
    prose. A permutation is therefore undetectable by reading the data, and guessing one
    is the specific thing this function exists to refuse.
    """
    pose = BF.pose_audit()
    ours = PF.keypoint_schema()
    return {
        "service_version": SERVICE_VERSION,
        "POSE_SCHEMA_STATUS": UNVERIFIED,
        "bfmd_declares_names": False,
        "bfmd_declares_order": False,
        "bfmd_order_source": pose["keypoint_order"],
        "project_order_source": ours["detected_not_assumed"],
        "counts_agree": pose["compatible_with_project_schema"]["counts_agree"],
        "explicit_mapping_established": False,
        "mapping_version": None,
        "mapping_rows": [],
        "why_no_mapping": (
            "An explicit mapping needs two declared orders to map BETWEEN. BFMD declares "
            "none, so any mapping written now would encode this author's guess and would "
            "look identical to a verified one once written down."),
        "consequence": (
            "Pose values must not be used in any way that depends on JOINT IDENTITY - no "
            "elbow angle, no wrist path, no shoulder-hip rotation. The person's bounding "
            "box and the overall keypoint extent do not depend on which joint is which, "
            "and those remain usable."),
        "what_would_verify_it": [
            "BFMD publishing a keypoint_names / skeleton block in the data",
            "an upstream statement of the exact pose model and its output order",
            "a controlled comparison against an independently posed frame of the same "
            "footage, which requires the video",
        ],
        "no_permutation_was_guessed": True,
    }


# ==================================================================== 7. trajectory
def trajectory_status() -> Dict[str, Any]:
    """
    Whether BFMD's shuttle semantics are provably compatible with project features.

    The UNITS are provable and the PROVENANCE is not. Percent-of-frame converts to pixels
    exactly, and the frame numbering is shared - so a coordinate can be placed. What
    cannot be established is that a TrackNet box means the same thing as this project's
    shuttle detection: no confidence, no human verification, and no measured agreement
    between the two detectors on any shared footage, because there is no shared footage.
    """
    traj = BF.trajectory_audit()
    return {
        "service_version": SERVICE_VERSION,
        "TRAJECTORY_COMPATIBILITY": UNVERIFIED,
        "coordinate_system": traj["coordinate_system"],
        "coordinate_conversion": traj["coordinate_conversion"],
        "conversion_is_lossless": True,
        "frame_reference": ("0-based decode order, shared with the pose and hit layers; "
                            f"the dataset records the shift that produced it"),
        "court_reference": "NONE - shuttle coordinates are image-relative, never metric",
        "units": "percent of frame width/height",
        "normalisation": "percent 0-100; multiply by W/100 and H/100 for pixels",
        "player_relationship": "NONE - the shuttle layer names no player",
        "producer": traj["producer"],
        "what_is_provable": [
            "the unit conversion, exactly",
            "the frame correspondence, because the numbering is shared",
        ],
        "what_is_not_provable": [
            "that a TrackNet box and this project's shuttle detection mean the same thing",
            "a miss rate, because absent frames are absent rather than marked missing",
            "any confidence, because the layer publishes none",
        ],
        "why_unverified_still_allowed_as_an_observation": (
            "In the experiment these boxes entered the OBSERVATION slot, which is where "
            "a detector's output belongs, and the project computed its own features from "
            "them. That is different from copying a BFMD value into a feature field, "
            "which nothing here does. UNVERIFIED governs whether the resulting numbers "
            "may be TRUSTED, and the answer is not yet."),
        "canonical_implementation_unchanged": True,
    }


# ==================================================================== 8. players
def player_alignment() -> Dict[str, Any]:
    """Delegates to the Phase 15 finding; this phase adds no second resolver."""
    base = BF.player_alignment()
    return {
        "service_version": SERVICE_VERSION,
        "PLAYER_ALIGNMENT": UNAVAILABLE,
        "central_resolver": PDS.SERVICE_VERSION,
        "this_module_defines_no_resolver": True,
        "bfmd_identifies_the_hitter_by": base["bfmd_identifies_the_hitter_by"],
        "blocked_by": base["mapping_blocked_by"],
        "player_numbering_is_not_assumed": base["player_1_is_not_Player_1"],
        "what_would_make_it_verified": (
            "Decode a BFMD video through this pipeline to produce tracks, then use "
            "`side` together with metadata.gameN_top_player to bind a track to a BFMD "
            "name. Both halves are available; neither has been done."),
    }


# ==================================================================== 9. temporal
def temporal_alignment(sample: Optional[int] = None) -> Dict[str, Any]:
    """
    The Phase 15 alignment, re-verified from the records rather than quoted.

    The 96.2% figure is recomputed here from the per-shot rows, because a number carried
    forward between phases is a number nobody is checking any more.
    """
    audit = BF.alignment_audit()
    counts = audit["status_counts"]
    total = audit["shots_checked"] or 0
    exact = counts.get(BF.EXACT, 0)

    rows = []
    for row in (audit.get("rows_sample") or [])[:sample or 200]:
        rows.append({
            "shot_id": f"{row['match_id']}:{row['game']}:{row['rally']}:"
                       f"{row['shot_index']}",
            "match_id": row["match_id"],
            "hit_frame": row["hit_frame"],
            "pose_frame": row["hit_frame"] + (row["alignment_offset"] or 0)
                          if row["alignment_offset"] is not None else None,
            "alignment_offset": row["alignment_offset"],
            "alignment_status": row["alignment_status"],
        })

    return {
        "service_version": SERVICE_VERSION,
        "shots_checked": total,
        "status_counts": counts,
        "exact_share": round(100.0 * exact / total, 4) if total else None,
        "recomputed_here": True,
        "recomputation_note": (
            "The share is computed from the status counts at call time, not copied from "
            "the Phase 15 report."),
        "no_frames_were_shifted": audit["no_frames_were_shifted"],
        "rows": rows,
        "rows_total": audit.get("rows_total"),
        "pose_frame_is_null_when_unaligned": (
            "An UNALIGNED shot has no pose frame, so the field is null. Writing the hit "
            "frame there would silently claim an alignment that does not exist."),
    }


# ==================================================================== 10. grouping
def grouping_proposal() -> Dict[str, Any]:
    """
    The grouping key a later split should use. No split is created here.

    The recommendation is the interesting part: match_id alone is NOT sufficient, because
    nine players produce twelve matches and one appears in seven of them.
    """
    split = BF.split_audit()
    rec = split["player_recurrence"]
    return {
        "service_version": SERVICE_VERSION,
        "SPLIT_STATUS": split["SPLIT_STATUS"],
        "no_split_was_created": True,
        "candidate_keys": {
            "match_id": {"present": True, "distinct": 12,
                         "sufficient_alone": False,
                         "why": "players recur across matches"},
            "source_video_id": {"present": True, "distinct": 12,
                                "note": "identical to match_id - one mp4 per match"},
            "player": {"present": True, "distinct": rec["distinct_players"],
                       "note": "a real name, shared across matches"},
            "rally_grouping": {"present": True,
                               "note": "restarts each game; only unique with match+game",
                               "sufficient_alone": False},
        },
        "proposed_grouping_key": "match_id",
        "proposed_grouping_key_caveat": (
            "match_id is the correct UNIT of grouping, and grouping by it alone does not "
            "give player-disjoint partitions. A split built on match_id must additionally "
            "be checked for player overlap, or a classifier can learn a person and have "
            "it scored as stroke recognition."),
        "player_overlap": rec,
        "player_disjoint_split_cost": (
            "Shi Yu Qi appears in 7 of 12 matches. A player-disjoint split would put all "
            "seven on one side, so the partition would be badly unbalanced or would "
            "discard most of the corpus. That trade-off is a decision for a later phase, "
            "and it is stated here rather than made."),
    }


# ==================================================================== 11. coverage
def label_coverage() -> Dict[str, Any]:
    """Exact measured counts for the six, with DEFENCE left unestablished."""
    counts = BF.class_counts()
    rows = []
    for target, m in counts["per_target_class"].items():
        rows.append({
            "target_class": target,
            "bfmd_source_label": m.get("bfmd_label"),
            "count": m.get("raw_count"),
            "unique_matches": m.get("unique_matches"),
            "unique_rallies": m.get("unique_rallies"),
            "mapping_status": BF.NOT_AUTHORISED,
            "approved_target_label": None,
        })
    rows.append({
        "target_class": "DEFENCE",
        "bfmd_source_label": None,
        "count": BF.DEFENCE_STATE,
        "unique_matches": None,
        "unique_rallies": None,
        "mapping_status": NO_AUTHORITATIVE_MAPPING,
        "approved_target_label": None,
    })
    return {
        "service_version": SERVICE_VERSION,
        "rows": rows,
        "block_count": counts["block"]["raw_count"],
        "block_is_not_defence": BF.WHY_BLOCK_IS_NOT_DEFENCE,
        "defence_sources_refused": ("block", "push", "press", "net_kill", "hit"),
        "defence_state": NO_AUTHORITATIVE_MAPPING,
        "total_in_six": counts["totals"]["in_six_direct_classes"],
    }


# ==================================================================== 12/13. candidates
CANDIDATE_FIELDS = (
    "dataset", "dataset_version", "source_file", "source_record_id", "match_id",
    "rally_grouping_key", "shot_id", "hit_frame", "source_label", "mapping_status",
    "approved_target_label", "ground_truth_label", "feature_schema_version",
    "pose_feature_schema_version", "record_fingerprint",
)


def candidate_schema() -> Dict[str, Any]:
    """
    The training-candidate record shape. Designed, declared, and populated by nobody.

    `shot_id` is CONSTRUCTED here because BFMD publishes none; it is derived from the
    source coordinates so two runs produce the same id, and it is marked as derived so it
    is never mistaken for something the dataset supplied.
    """
    base = TS.feature_schema()
    return {
        "service_version": SERVICE_VERSION,
        "schema_version": CANDIDATE_SCHEMA_VERSION,
        "required_fields": list(CANDIDATE_FIELDS),
        "field_meaning": {
            "dataset": "always the literal BFMD",
            "dataset_version": "the source commit; BFMD publishes no tag",
            "source_file": "path relative to the package root",
            "source_record_id": "index within that file's hits array",
            "match_id": "the BFMD match name",
            "rally_grouping_key": ("(set_id, rally_index) - BFMD's rally numbering "
                                   "restarts each game, so the pair is the identity"),
            "shot_id": "DERIVED here; BFMD publishes no shot identifier",
            "hit_frame": "0-based decode order",
            "source_label": "BFMD's word, verbatim, never rewritten",
            "mapping_status": f"one of NOT_AUTHORISED / an approved state; today always "
                              f"{BF.NOT_AUTHORISED}",
            "approved_target_label": "null until governance authorises a mapping",
            "ground_truth_label": ("null. Project ground truth comes from a registered "
                                   "reviewer looking at PROJECT footage, which this is "
                                   "not"),
            "feature_schema_version": base["feature_schema_version"],
            "pose_feature_schema_version": PF.POSE_FEATURE_SCHEMA_VERSION,
            "record_fingerprint": "deterministic over source coordinates only",
        },
        "populated_rows": 0,
        "populated_rows_note": (
            "The schema is a design. No row is written as an approved candidate, because "
            "no gate currently permits one."),
        "four_states_never_collapsed": (
            "source annotation -> domain mapping -> approved target label -> project "
            "ground truth. Each arrow is a decision somebody has to make, and none of "
            "them is made by this module."),
    }


def shot_id(hit: Dict[str, Any]) -> str:
    """A derived, stable shot identifier. BFMD publishes none."""
    parts = (hit.get("match_id"), str(hit.get("set_id")), str(hit.get("rally_index")),
             str(hit.get("hit_frame")))
    digest = hashlib.sha256("|".join(str(p) for p in parts).encode("utf-8")).hexdigest()
    return f"bfmd_{digest[:16]}"


def candidate_audit(limit: Optional[int] = None,
                    gate: Optional[Dict[str, Any]] = None,
                    mapping_authorised: bool = False,
                    project_events_available: bool = False) -> Dict[str, Any]:
    """
    Every BFMD record's eligibility state, decided by the gates that actually govern.

    `gate`, `mapping_authorised` and `project_events_available` default to live state and
    exist so the OPEN direction is testable. A state machine that only ever emits BLOCKED
    has not been shown to have other states.
    """
    hits = BF._all_hits()
    if limit:
        hits = hits[:limit]

    gates = PF._governance_gates(gate)
    governance_ok = _governance_ok(gates)

    counts = collections.Counter()
    reasons = collections.Counter()
    rows = []
    six = {r["bfmd_source_label"] for r in label_coverage()["rows"]
           if r["bfmd_source_label"]}

    for hit in hits:
        blockers = []
        label = hit["source_label"]
        if label not in six:
            blockers.append("SOURCE_LABEL_HAS_NO_TARGET_COUNTERPART")
        if not mapping_authorised:
            blockers.append("NO_APPROVED_LABEL_MAPPING")
        if not project_events_available:
            blockers.append("NO_PROJECT_CONTACT_EVENT_ON_BFMD_FOOTAGE")
        if not governance_ok:
            blockers.append("PROJECT_GOVERNANCE_GATES_BLOCKED")

        if not blockers:
            state = CANDIDATE
        elif blockers == ["SOURCE_LABEL_HAS_NO_TARGET_COUNTERPART"]:
            state = REQUIRES_REVIEW
        elif "SOURCE_LABEL_HAS_NO_TARGET_COUNTERPART" in blockers:
            state = REQUIRES_REVIEW
        else:
            state = BLOCKED
        counts[state] += 1
        for b in blockers:
            reasons[b] += 1
        rows.append({
            "shot_id": shot_id(hit),
            "record_fingerprint": BF.record_fingerprint(hit),
            "match_id": hit["match_id"],
            "hit_frame": hit["hit_frame"],
            "source_label": label,
            "candidate_state": state,
            "blockers": blockers,
            "approved_target_label": None,
            "ground_truth_label": None,
            "training_eligible": False,
        })

    return {
        "service_version": SERVICE_VERSION,
        "states": CANDIDATE_STATES,
        "records": len(rows),
        "state_counts": dict(counts),
        "blocker_counts": dict(reasons),
        "training_eligible": 0,
        "training_eligible_note": (
            "TRAINING_ELIGIBLE is not a state any record can reach today. It requires "
            "every authoritative gate to permit it, and four of them refuse."),
        "governance_gates": gates,
        "rows_sample": rows[:200],
        "requires_review_means": (
            "The record has a real label that no target class spells. It is not rejected "
            "and not eligible - a domain reviewer has to decide whether a correspondence "
            "exists."),
    }


def _governance_ok(gates: Dict[str, str]) -> bool:
    from streamlit_app.services import final_dataset_freeze as FF
    return all(gates.get(g) == "PASS" for g in
               (FF.G_HUMAN, FF.G_DEFINITIONS, FF.G_GROUND_TRUTH, FF.G_EVALUATION))


# ==================================================================== 15. ground truth
GROUND_TRUTH_SEPARATION = (
    "Four states, three arrows, and each arrow is a decision a person makes:\n"
    "  SOURCE ANNOTATION   what BFMD's annotators wrote about BFMD's footage\n"
    "  DOMAIN MAPPING      a reviewer's ruling that a BFMD word means a project class\n"
    "  APPROVED TARGET     the project class that ruling assigns\n"
    "  PROJECT GROUND TRUTH  what a registered reviewer recorded about PROJECT footage\n"
    "The last is not downstream of the first three. It is about different footage, and no "
    "quantity of external annotation produces one row of it.")


def ground_truth_status() -> Dict[str, Any]:
    """Project ground truth, and why BFMD does not add to it."""
    corpus = SDS.ground_truth_corpus()
    return {
        "service_version": SERVICE_VERSION,
        "project_ground_truth_records": 0,
        "project_ground_truth_state": corpus.get("state"),
        "bfmd_contributed": 0,
        "separation": GROUND_TRUTH_SEPARATION,
        "bfmd_is_a_source_annotation": True,
        "bfmd_is_project_ground_truth": False,
        "why": (
            "Project ground truth is a statement about footage this project analysed, "
            "made by a reviewer this project registered. BFMD is neither. Importing it "
            "would not be a shortcut to ground truth; it would be a different claim "
            "wearing the same field name."),
    }


# ==================================================================== 16. rally
def rally_provenance() -> Dict[str, Any]:
    """
    BFMD's rally intervals: what they are, and what they are not.

    They are real rally annotations and the project's scanner correctly finds them. They
    are NOT project rally ground truth, and the distinction is one the project's own
    contract already draws between PUBLIC_ANNOTATION and PROJECT_EVENT.
    """
    from src.eval import rally_corpus as RC

    scan = RC.scan_for_rally_labels(ROOT)
    classified = RC.classify_rally_candidates(scan) if hasattr(
        RC, "classify_rally_candidates") else None
    local = BF.local_video_matching()

    return {
        "service_version": SERVICE_VERSION,
        "BFMD_RALLY_PROVENANCE_STATUS": EXTERNAL_CORPUS_RALLY_ANNOTATION,
        "scanner_finds_them": scan["candidate_count"] > 0,
        "scanner_candidate_count": scan["candidate_count"],
        "detection_was_not_suppressed": (
            "BFMD was not added to SELF_REFERENCE_PATHS, not excluded from the scan, and "
            "no rally file was deleted. The scanner still reports every one of them."),
        "classification": classified,
        "annotates_project_footage": False,
        "annotates_project_footage_evidence": (
            f"Phase 15 matched {local['BFMD_MATCHES']} BFMD matches against "
            f"{local['LOCAL_VIDEOS']} local videos on duration and found "
            f"{local['EXACT_MATCHES']} exact and {local['POSSIBLE_MATCHES']} possible "
            f"matches. {local['decisive_fact']}"),
        "promoted_to_project_rally_ground_truth": False,
        "project_rally_layer_unchanged": True,
        "usability": (
            "Even setting footage aside, rally_corpus.label_usability would refuse these: "
            "its AUTHORITY blocker requires at least two independent human reviewers "
            "before agreement can be measured, and BFMD supplies one annotation pass by "
            "its own authors."),
    }


# ==================================================================== readiness
def bridge_readiness(gate: Optional[Dict[str, Any]] = None,
                     mapping_authorised: bool = False,
                     project_events_available: bool = False,
                     pose_order_verified: bool = False,
                     trajectory_verified: bool = False,
                     experiment: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """
    The bridge's own answers, each on its own evidence.

    `experiment` is injectable for the same reason the other parameters are: feature
    compatibility reads a precomputed probe, and a flag whose evidence is a static file
    could never flip in a test. A flag that cannot flip is not a flag.
    """
    ctx = required_context()
    exp = experiment if experiment is not None else feature_experiment()
    answers = {
        "BFMD_CONTACT_COMPATIBILITY": project_events_available,
        "BFMD_POSE_COMPATIBILITY": pose_order_verified,
        "BFMD_TRAJECTORY_COMPATIBILITY": trajectory_verified,
        "BFMD_PLAYER_ALIGNMENT": project_events_available,
        "BFMD_FEATURE_COMPATIBILITY": (project_events_available
                                       and exp["run_b"]["features_withheld_count"] == 0),
        "BFMD_LABEL_MAPPING": mapping_authorised,
    }
    answers["BFMD_BRIDGE_READY"] = all(answers.values())
    return {
        "service_version": SERVICE_VERSION,
        "answers": answers,
        "overall_bridge_state": ctx["overall_state"],
        "features_supplied_by_bfmd": exp["run_b"]["features_measured_count"],
        "features_withheld": exp["run_b"]["features_withheld_count"],
        "STROKE_CLASSIFIER_TRAINING_READY": False,
        "why_not": (
            "Nine of nineteen features, no approved mapping, no project contact event and "
            "no project ground truth. The nine are real and they are not a classifier."),
        "governance_untouched": True,
    }
