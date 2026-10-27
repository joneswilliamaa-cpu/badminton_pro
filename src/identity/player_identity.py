"""
PERSISTENT PLAYER IDENTITY - raw tracklets to physical match participants.

THREE IDS, NEVER CONFUSED
    detection   one detector box on one frame (no id survives the frame)
    track_id    a temporary ByteTrack/Kalman trajectory (`players[].local_track_id`)
    player_id   a physical participant inside ONE video ("P1", "P2", ...)

    `track_id == player_id` is never assumed. A player is a set of tracklet SEGMENTS,
    and the mapping is `(track_id, start_frame, end_frame) -> player_id`, because a raw
    track can be IMPURE: the reproduction run (upload_85833c4c32) carried T8, T10 and T16
    across undetected cross-dissolves onto different people (PLAYER_IDENTITY_DATA_FLOW_AUDIT
    section 4). Stitching alone cannot repair that, so this layer SPLITS before it JOINS.

WHERE IT SITS
    Strictly after the tracker and the online `StableIdentityManager`, and strictly before
    analytics. It reads finished frame records and writes its own resolution; it never
    touches the tracker, a detector, a threshold of another layer, or an existing record
    field. It runs at `finalize()` over the whole video because analytics are produced at
    finalize anyway - and because the expensive perception pass must not be repeated to
    re-resolve identity (a 120 s clip costs ~44 min of perception).

THE PIPELINE INSIDE
    1. ingest       per-frame observations: foot point (pose ankles when reliable, else
                    bbox bottom-centre), court coordinate through the record's OWN
                    homography (never a second calibration), shot / dissolve flags, pose
                    geometry, `is_player`, provenance.
    2. purity       split raw tracks at a shot change, a flagged dissolve, a physically
                    impossible jump, and (when appearance is enabled) a sustained
                    appearance change point.
    3. candidates   classify every tracklet TRACK_CANDIDATE / PLAYER_CANDIDATE /
                    CONFIRMED_PLAYER / OFF_COURT_PERSON / UNCERTAIN. A short tracklet is not
                    deleted: it can still be stitched to a player it is a fragment of.
    4. association  chronological; per new tracklet, score every compatible identity on
                    court / motion / temporal / pose / appearance / history (+ OCR slot),
                    with configurable weights renormalised over AVAILABLE components.
    5. decision     CONFIRMED stitch only with score >= threshold AND a margin over the
                    runner-up AND no conflicting component; otherwise IDENTITY_UNCERTAIN,
                    IDENTITY_CONFLICT, IDENTITY_REVIEW_REQUIRED or NEW_TRACK_CANDIDATE.
                    WHEN IN DOUBT, DO NOT MERGE: a false merge credits one player's
                    movement and strokes to another, a false split only fragments them.
    6. participants match mode declared or inferred from concurrent court occupancy;
                    expected count (2 / 4) is a CONSTRAINT that is checked and reported
                    (PLAYER_IDENTITY_ANOMALY / PLAYER_COUNT_UNCERTAIN), never enforced by
                    deleting or force-merging identities.

NOTHING HERE IS INVENTED
    A component that could not be measured is null, not zero, and carries no weight. Court
    coordinates exist only where the record's court validated. Pose exists only where the
    pose layer graded it. Appearance exists only when an encoder ran on real crops.
"""
from __future__ import annotations

import bisect
import copy
import hashlib
import itertools
import json
import math
import time
from collections import Counter, defaultdict
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np

PLAYER_IDENTITY_SCHEMA_VERSION = 1
SCHEMA = "player_identity/1"

# ---------------------------------------------------------------- tracklet classes
TRACK_CANDIDATE = "TRACK_CANDIDATE"
PLAYER_CANDIDATE = "PLAYER_CANDIDATE"
CONFIRMED_PLAYER = "CONFIRMED_PLAYER"
OFF_COURT_PERSON = "OFF_COURT_PERSON"
UNCERTAIN = "UNCERTAIN"
TRACKLET_CLASSES = (TRACK_CANDIDATE, PLAYER_CANDIDATE, CONFIRMED_PLAYER, OFF_COURT_PERSON,
                    UNCERTAIN)

# ---------------------------------------------------------------- identity / association
CONFIRMED = "CONFIRMED"
CANDIDATE = "CANDIDATE"
IDENTITY_UNCERTAIN = "IDENTITY_UNCERTAIN"
NEW_TRACK_CANDIDATE = "NEW_TRACK_CANDIDATE"
IDENTITY_CONFLICT = "IDENTITY_CONFLICT"
IDENTITY_REVIEW_REQUIRED = "IDENTITY_REVIEW_REQUIRED"
OFF_COURT = "OFF_COURT"
IDENTITY_STATES = (CONFIRMED, CANDIDATE, IDENTITY_UNCERTAIN, NEW_TRACK_CANDIDATE,
                   IDENTITY_CONFLICT, IDENTITY_REVIEW_REQUIRED, OFF_COURT)

# The production vocabulary every track_map entry and event also carries as `canonical_state`
# (the association states above stay, for the existing consumers).
RECOVERY_PENDING = "RECOVERY_PENDING"
UNASSIGNED = "UNASSIGNED"
CANONICAL_STATES = (NEW_TRACK_CANDIDATE, TRACK_CANDIDATE, PLAYER_CANDIDATE, CONFIRMED_PLAYER,
                    IDENTITY_UNCERTAIN, IDENTITY_CONFLICT, RECOVERY_PENDING, OFF_COURT_PERSON,
                    UNASSIGNED)

# ---------------------------------------------------------------- modes
# legacy     the identity layer exactly as frozen in BASELINE v1 (no kinematic split, no
#            encounter hypotheses, no lower-body evidence, no temporal history)
# candidate  the hardened layer, published with an explicit "not production-validated" status
# production the hardened layer as a validated system: refused by config validation unless the
#            readiness record says READY with every acceptance gate passing
MODE_LEGACY, MODE_CANDIDATE, MODE_PRODUCTION = "legacy", "candidate", "production"
# v3_rejected  the V3 hardening exactly as benchmarked (failed its final test; kept only so
#              its published numbers stay reproducible). `candidate` is V4 from here on.
MODE_V3 = "v3_rejected"
# v5  V4 inside every shot + persistent-player re-identification ACROSS camera cuts
#     (src/identity/player_identity_v5.py). Opt-in only, like candidate.
MODE_V5 = "v5"
# v5_1  V5 hardened against same-kit teammate swaps across cuts (F-V5-1): identity inertia,
#       same-kit conflict protection, temporal confirmation, gallery protection
#       (src/identity/player_identity_v5_1.py). Opt-in only.
MODE_V51 = "v5_1"
# v6  V5.1 + genuinely new identity evidence across cuts: jersey text (name / number) and a
#     person identity embedding, each from a registry-approved provider
#     (src/identity/player_identity_v6.py). Opt-in only.
MODE_V6 = "v6"
# v6_production  V6 + TRACK PURITY as a first-class component: a tracking unit whose purity is
#                not positively established may not name a player or anchor an exclusion by
#                elimination, and one with adverse purity evidence may not write a gallery
#                (src/identity/player_identity_production.py, src/identity/track_purity.py).
#                This is the production CANDIDATE. Opt-in only; production stays legacy.
MODE_V6P = "v6_production"
# persistent  the persistent identity MANAGER: V6-P's automatic stages + user-confirmed
#             anchors, per-decision provenance, HIGH / MEDIUM / LOW / UNCERTAIN categories and a
#             review queue for a person (src/identity/persistent_identity_manager.py). Opt-in
#             only; production stays legacy.
MODE_PERSISTENT = "persistent"
MODES = (MODE_LEGACY, MODE_CANDIDATE, MODE_V3, MODE_V5, MODE_V51, MODE_V6, MODE_V6P,
         MODE_PERSISTENT, MODE_PRODUCTION)

# ---------------------------------------------------------------- V4 tracker consistency
TRACKER_CONSISTENT = "TRACKER_CONSISTENT"      # the tracker's identity is still plausible
TRACKER_CONFLICT = "TRACKER_CONFLICT"          # strong evidence the tracker identity is wrong
V4_PRESERVED = "PRESERVED"                     # crossing kept, evidence agrees
V4_PRESERVED_UNCERTAIN = "PRESERVED_UNCERTAIN"  # crossing kept, evidence weak / unmeasurable
V4_REASSOCIATED_SWAP = "REASSOCIATED_SWAP"     # two tracks exchanged people; ids follow them
V4_REASSOCIATED_TAKEOVER = "REASSOCIATED_TAKEOVER"  # a survivor took over a lost track's person
V4_CONFLICT_UNRESOLVED = "CONFLICT_UNRESOLVED"  # tracker wrong, target not identifiable
EXISTING_PLAYER_TRACKLET = "EXISTING_PLAYER_TRACKLET"
NEW_PLAYER_CANDIDATE = "NEW_PLAYER_CANDIDATE"

# ---------------------------------------------------------------- encounter decisions
ENC_CONTINUE = "CONTINUE"
ENC_SWAP = "SWAP"
ENC_RECOVERED_CONTINUE = "RECOVERED_CONTINUE"
ENC_RECOVERED_SWAP = "RECOVERED_SWAP"
ENC_UNRESOLVED = "UNRESOLVED"
ENC_NO_PRIOR_IDENTITY = "NO_PRIOR_IDENTITY"

M_INITIALISED = "INITIALISED"          # the tracklet founded the identity
M_STITCHED = "STITCHED"                # the tracklet joined an existing identity
M_PROVISIONAL = "PROVISIONAL"          # founded a separate identity because a join was unsafe
M_UNASSIGNED = "UNASSIGNED"            # no player id (background, too little evidence)
ASSOCIATION_METHODS = (M_INITIALISED, M_STITCHED, M_PROVISIONAL, M_UNASSIGNED)

# An ANCHOR is founded when nothing fits; only anchors can become match participants and
# only anchors may be targeted by a re-identification. A PROVISIONAL identity is founded when
# a join was unsafe: it keeps its scene's chain together geometrically, carries the players it
# could be, and is never re-identified INTO - so ambiguity cannot breed duplicates that then
# make every later decision ambiguous too.
ANCHOR = "ANCHOR"
PROVISIONAL_KIND = "PROVISIONAL"

# ---------------------------------------------------------------- player count
PLAYER_COUNT_CONSISTENT = "PLAYER_COUNT_CONSISTENT"
PLAYER_COUNT_UNCERTAIN = "PLAYER_COUNT_UNCERTAIN"
PLAYER_IDENTITY_ANOMALY = "PLAYER_IDENTITY_ANOMALY"
COUNT_STATES = (PLAYER_COUNT_CONSISTENT, PLAYER_COUNT_UNCERTAIN, PLAYER_IDENTITY_ANOMALY)

SINGLES, DOUBLES, AUTO, UNKNOWN = "singles", "doubles", "auto", "unknown"
EXPECTED_PLAYERS = {SINGLES: 2, DOUBLES: 4}

POSITION_COURT = "COURT"
POSITION_IMAGE = "IMAGE"

COMPONENTS = ("court", "motion", "temporal", "pose", "appearance", "history", "ocr",
              "lower_body", "tracklet", "reid")
LOWER_CHANNELS = ("shorts", "shins", "shoes")
UNAVAILABLE = "UNAVAILABLE"

# Badminton court, metres, in the frame the court layer publishes (x across, y along,
# net at y = 6.70). Used for containment and side only; never to fabricate a position.
COURT_W = 6.10
COURT_L = 13.40
NET_Y = 6.70

# COCO-17 indices (ViTPose output order)
_LS, _RS, _LE, _RE, _LH, _RH, _LK, _RK, _LA, _RA = 5, 6, 7, 8, 11, 12, 13, 14, 15, 16


class PlayerIdentityError(ValueError):
    pass


# ======================================================================= configuration
# Every number below is a DEFAULT that `config/player_identity.yaml`
# overrides. The association/decision values are the configuration D point selected on the
# DEVELOPMENT videos only (video1 + video2 of the frozen identity corpus) by the rule in
# scripts/player_identity_calibrate.py: zero false merges on the dev DIFFERENT_PLAYER
# episodes, then maximum SAME_PLAYER recall (outputs/player_identity_benchmark/
# dev_selection.json). Appearance thresholds come from the dev within-track null and the
# dev episode similarities (dev_appearance_null.json). Pose weight is a PRE-DECLARED prior:
# the development corpus carries no pose, so it could not be selected.
#
# HARDENING (v2) keys - lower_body, reid, purity.kinematic_*, swap, temporal, the new gallery
# keys - are documented where they are used and in config/player_identity.yaml; their values
# were selected on the DEVELOPMENT clip only (outputs/player_identity_benchmark/
# hardening_dev_selection.json). `mode: legacy` switches every one of them off.
DEFAULTS: Dict[str, Any] = {
    "enabled": True,
    # the SHIPPED default (config/player_identity.yaml agrees): v3 lost on the final test and
    # in regression; candidate stays available as an explicit opt-in
    "mode": MODE_LEGACY,
    "match_mode": AUTO,
    "court_geometry": True,
    "motion": True,
    "pose": True,
    "appearance": True,
    "lower_body": True,
    "reid": False,
    "reid_provider": "none",
    "ocr": False,
    "association": {
        "court_weight": 1.0, "motion_weight": 1.0, "temporal_weight": 0.0,
        "pose_weight": 0.5, "appearance_weight": 1.0, "history_weight": 0.5,
        "ocr_weight": 0.0, "lower_body_weight": 0.0, "tracklet_weight": 0.0,
        "reid_weight": 1.0,
    },
    "decision": {
        "min_identity_confidence": 0.55,
        "ambiguity_margin": 0.20,
        "conflict_floor": 0.15,
        "long_gap_seconds": 3.0,
        "long_gap_extra_confidence": 0.10,
        "cross_scene_requires_appearance": True,
        "min_cross_scene_appearance": 0.80,
    },
    "stitching": {
        "max_gap_seconds": 10.0,
        "max_reid_gap_seconds": 60.0,
        "max_speed_mps": 8.0,
        "position_slack_m": 1.5,
        "image_slack_heights": 0.75,
        "court_sigma_m": 1.0,
        "court_sigma_per_second": 1.0,
        "motion_sigma_m": 0.75,
        "motion_sigma_per_second": 1.0,
        "motion_horizon_seconds": 1.0,
        "image_sigma_heights": 0.5,
        "image_sigma_heights_per_second": 0.5,
        "endpoint_window_seconds": 0.5,
        "motion_space": "auto",
        "birth_window_frames": 5,
        "max_overlap_frames": 2,
        "change_of_ends_min_seconds": 30.0,
    },
    "candidate": {
        "min_duration_seconds": 0.5,
        "min_valid_observations": 10,
        "confirm_duration_seconds": 2.0,
        "confirm_valid_observations": 45,
        "court_margin_m": 1.0,
        "min_in_court_fraction": 0.6,
        "off_court_is_player_false_fraction": 0.5,
    },
    "purity": {
        "split_on_shot_change": True,
        "split_on_dissolve": True,
        "detect_scene_cuts_in_pixels": True,
        "occlusion_iou": 0.50,
        "teleport_box_heights": 1.0,
        "teleport_court_m": 3.0,
        "appearance_split_similarity": 0.60,
        "appearance_window_seconds": 1.2,
        "min_segment_seconds": 1.0,
        # A box that moves more than this many box heights between two real detections at
        # most `kinematic_max_gap_frames` apart has jumped onto someone else (a person cannot
        # cover a body height in 1/15 s). Image space on purpose: the court plane is the
        # dominant noise source (per-frame homography jumps of hundreds of metres on frames
        # where the box did not move - PLAYER_IDENTITY_FAILURE_ANALYSIS, speed diagnosis).
        "kinematic_split": True,
        "kinematic_jump_box_heights": 0.9,
        "kinematic_max_gap_frames": 2,
    },
    "footpoint": {"prefer_pose_ankles": True, "min_ankle_confidence": 0.5},
    "pose_evidence": {"min_quality": 0.6, "min_keypoint_confidence": 0.5, "tau": 0.12,
             "min_frames": 3},
    "appearance_encoder": {
        "backend": "hsv_histogram", "crop": "core", "stride_seconds": 0.2,
        "min_box_height_px": 40.0,
        "max_occlusion_iou": 0.25, "similarity_low": 0.60, "similarity_high": 0.95,
    },
    # Lower-body crops (shorts, shins/socks, shoes) from the pose hips/knees/ankles. A crop is
    # UNAVAILABLE - never a zero - when the box is too small, a keypoint is unreliable, the
    # patch is tiny or the patch is blurred.
    "lower_body_encoder": {"min_box_height_px": 80.0, "min_keypoint_confidence": 0.5,
                           "min_patch_px": 6, "min_sharpness": 152.0},
    "gallery": {"max_embeddings": 8, "min_update_similarity": 0.80,
                "drift_similarity": 0.70,
                # flag: join and mark IDENTITY_REVIEW_REQUIRED (v1); refuse: a join the
                # appearance contradicts is not made - the tracklet founds a flagged
                # provisional identity instead (uncertainty over a possibly false identity)
                "drift_action": "refuse",
                # only TRUSTED samples enter a gallery: a confident association, not an
                # encounter frame, and not more like another live identity than like its own
                "trusted_min_confidence": 0.70,
                "contamination_margin": 0.02,
                "max_history": 32},
    # TEAMMATE-SWAP HYPOTHESES. Where two real boxes overlap inside a track's life (a
    # crossing), the tracker's choice is a hypothesis, not a fact: both tracks are split at
    # the encounter and the after-pieces are assigned JOINTLY (continue vs swap) from the
    # evidence on both sides. Swaps are only accepted on strong, sustained evidence; anything
    # in between is left uncertain.
    "swap": {"enabled": True,
             "encounter_coverage": 0.25,
             "encounter_join_frames": 8,
             "context_seconds": 1.5,
             "min_samples": 3,
             "continue_threshold": -0.203,
             "swap_threshold": -0.232,
             "court_side_min_distance_m": 1.0,
             # evidence channels of the continue-vs-swap test (a channel with no samples on
             # the four sides is UNAVAILABLE and carries no weight). Image motion is measured
             # but carries NO weight: ByteTrack's own association is motion-based, so motion
             # agrees with the tracker exactly when the tracker is wrong (dev review: E3 swap
             # at motion +0.89, E14 swap at +0.95).
             "appearance_weight": 1.0, "lower_body_weight": 1.0, "pose_weight": 0.5,
             "motion_weight": 0.0, "reid_weight": 1.0,
             # pose geometry alone decided three real dev swaps the wrong way (E14, E15, E17):
             # without a shirt / lower-body / ReID channel the pair is UNMEASURABLE
             "require_appearance_channel": True,
             # what an encounter with no measurable evidence becomes: uncertain (default) or
             # trust_tracker (the v1 behaviour, for the ablation only)
             "unverifiable": "uncertain"},
    # TEMPORAL IDENTITY MEMORY. The five keys the hardening brief names. `ambiguity_margin`
    # here is the margin between competing JOINT hypotheses (recovery); the per-tracklet
    # association margin stays `decision.ambiguity_margin`.
    "temporal": {"enabled": True,
                 "identity_switch_confirmation_frames": 15,
                 "identity_recovery_window": 10.0,
                 "identity_history_decay": 0.0,
                 "ambiguity_margin": 0.30,
                 "minimum_confirmation_frames": 15},
    # V4 (mode: candidate) - TRACKER-PRESERVING crossing evaluation. A crossing triggers a
    # hypothesis test, never a split: the tracker's continuation is kept unless several
    # independent evidence channels contradict it strongly and for long enough. Weak or
    # unmeasurable evidence keeps the identity and marks the interval IDENTITY_UNCERTAIN.
    # Evidence channels and their weights are the `swap.*_weight` ones (shared with V3).
    # (Named `v4`, not `candidate`: `candidate` is the tracklet-classification section.)
    "v4": {
        "tracker_consistency": True,          # evaluate crossings at all
        "temporal_reassociation": False,       # investigate contradictions over a long window
        "preserve_tracker_on_ambiguity": True,
        "tracker_continuity_weight": 1.0,     # the tracker prior, reported in every total
        # Delta = continue - swap evidence (V3 scale). >= -contradiction: no contradiction;
        # <= -strong: strong contradiction; between: investigate over the long window.
        "contradiction_threshold": 0.10,
        "strong_contradiction_threshold": 0.234,
        "ambiguity_margin": 0.10,             # preserved but |Delta| below: IDENTITY_UNCERTAIN
        "min_contradicting_channels": 2,      # independent channels that must each disagree
        "channel_contradiction_floor": 0.05,
        "context_frames": 45,                 # before / after windows of the short test
        "reassociation_window_frames": 300,   # A-X-C window of the temporal investigation
        "identity_switch_confirmation_frames": 15,  # real frames of sustained evidence
        "short_track_existing_player_attach": True,
        "drift_action": "flag",               # one contradicting channel never refuses a join
    },
    # V5 (mode: v5) - CROSS-CUT persistent-player re-identification. Inside a shot V5 is V4;
    # across a camera cut the within-shot chains are assigned JOINTLY to persistent players
    # (src/identity/player_identity_v5.py, reports/PLAYER_IDENTITY_V5_ARCHITECTURE.md).
    # Two-level section: validated key by key in merge_config.
    "v5": {
        "enabled": True,                      # within mode v5; off = V4 + camera-cut events
        "camera_cut": {
            "enabled": True,
            # events below it are reported LOW_CONFIDENCE_BOUNDARY; every boundary still
            # separates scenes (continuity is never assumed across a possible cut)
            "confidence_threshold": 0.5,
        },
        "cross_cut_reid": {
            "enabled": False,                 # no approved person-ReID model exists
            "provider": "none",               # a name in config/reid_models.json
        },
        "recovery": {
            "window_frames": 30,              # first evidence window after a cut (doubling)
            "confirmation_frames": 15,        # fewer real frames: RECOVERY_PENDING
            # JOINT assignment margin: dev rule (v5_dev_selection.json) - the largest joint
            # margin of a wrong dev decision (0.080) + 0.05
            "ambiguity_margin": 0.13,
            # = v1 decision.min_identity_confidence 0.55 + long_gap_extra_confidence 0.10:
            # every cross-cut link is a long-gap re-identification in v1's own terms
            "min_identity_score": 0.65,
            "new_player_max_score": 0.35,     # best existing score below it: a new person
            "max_gap_seconds": 600.0,         # persistent gallery horizon
            "history_tau_seconds": 120.0,     # recency term of player history
            "temporal_recovery": True,        # retry ambiguous chains on the final galleries
        },
        "gallery": {
            "max_samples_per_player": 16,     # confirmed chains kept per player
            "min_quality": 60.0,              # minimum crop (box) height in px for evidence
            "update_confidence": 0.70,        # = v1 gallery.trusted_min_confidence
            "contamination_margin": 0.02,     # = v1 gallery.contamination_margin
            "temporal_decay_per_minute": 0.0,  # = v1 temporal.identity_history_decay
        },
        "assignment": {
            "method": "global",               # linear assignment per batch (Hungarian)
            "max_candidates": 4,              # candidates recorded per chain
            "batch_window_frames": 30,        # chains of a scene born this close: one batch
            "handover_overlap_frames": 8,     # overlap tolerated at a tracker hand-over
        },
        "weights": {                          # MEASURED components only carry weight
            "reid": 1.0, "appearance": 1.0, "lower_body": 1.0, "pose": 0.5,
            "body_shape": 0.0, "gallery": 0.5, "court_context": 0.5, "history": 0.25,
        },
        "constraints": {
            "min_cross_cut_appearance": 0.80,  # = v1 decision.min_cross_scene_appearance
            "change_of_ends_min_seconds": 30.0,  # = v1 stitching.change_of_ends_min_seconds
        },
    },
    # V5.1 (mode: v5_1) - V5 hardened against F-V5-1 (same-kit teammates swapped across a cut).
    # V5.1 scores evidence exactly as V5 (the `v5` section: weights, constraints, gallery,
    # assignment) and changes HOW a cross-cut decision is accepted
    # (src/identity/player_identity_v5_1.py, reports/PLAYER_IDENTITY_V5_1_ARCHITECTURE.md).
    # Values marked "dev rule" are set by scripts/player_identity_v5_1_calibrate.py from
    # development data only; it refuses if the configuration disagrees with its rule.
    "v5_1": {
        "enabled": True,                      # within mode v5_1; off = V5 exactly
        "identity_inertia": {
            # a chain whose raw tracker id continues across the cut has a CURRENT identity
            # (the player that track carried); switching away from it needs more evidence
            "enabled": True,
            "max_gap_frames": 450,            # continuity older than 15 s is not continuity
            # dev rule (v5_1_dev_selection.json): largest own margin of a WRONG switch on
            # development data (C15.P62, 0.0141) + 0.05
            "switch_margin": 0.0641,
            # dev rule: the grid value {0, .05, .10, .15, .20} with the fewest WRONG links
            "switch_cost": 0.05,
        },
        "temporal_confirmation": {
            "enabled": True,
            "window_frames": 30,              # = v5.recovery.window_frames
            "min_window_frames": 10,          # real frames for a window to count
            "min_windows": 2,                 # fewer evidence windows: not checked
            "min_support": 0.75,              # share of windows that must favour the decision
        },
        "same_kit": {
            "conflict_detection": True,
            # two players are SAME_KIT when the cross-team guard cannot separate their shirts:
            # = v5.constraints.min_cross_cut_appearance (inherited, not fitted)
            "kit_similarity": 0.80,
            # dev rule: the chain's OWN appearance-type margin over every unexcluded teammate
            # a same-kit decision needs (pose, history, court and the new-player column cannot
            # create it)
            # (the rule, iterated: the largest decisive margin of a WRONG link, 0.3046,
            # + 0.05)
            "appearance_dominance_limit": 0.3546,
            "exclusion": True,                # the other teammate of a decisive chain born in
                                              # the SAME post-cut batch follows by exclusion
            "guard_competitor": True,         # a teammate removed only by the cross-team guard
                                              # still competes
        },
        "recovery": {
            "window_frames": 30,              # = v5.recovery (V5.1 changes acceptance, not
            "confirmation_frames": 15,        #   these)
            "ambiguity_margin": 0.13,
        },
        "assignment": {
            "method": "global",
            "one_to_one_active_players": True,
            # an unmatched chain that still resembles a known player (raw shirt similarity >=
            # appearance_encoder.similarity_low) does not found a new player while the declared
            # format's roster is full: RECOVERY_PENDING instead
            "unmatched_policy": "PENDING_IF_RESEMBLES_KNOWN",
        },
        "gallery": {
            "update_only_confirmed": True,    # never from pending / uncertain / conflict
            "no_update_from_exclusion": True,  # an exclusion is not the chain's own evidence
            "post_cut_update_delay": 15,      # first frames after a cut never enter a gallery
            "min_quality": 60.0,              # = v5.gallery.min_quality
        },
        "body_crops": {
            # best_visible_body_crop(): partially occluded players still give the regions that
            # are visible (player_identity_io). Off: V5's crops only
            "adaptive_selection": False,
            "upper_body": True,
            "lower_body": True,
            "shoes": True,
            "min_visibility": 0.80,           # share of a region not covered by another box
        },
        "reid": {"enabled": False},           # no approved person-ReID model exists
    },
    # V6 (mode: v6) - V5.1 (the `v5_1` section applies unchanged) + new identity evidence:
    # jersey text read from keyframe crops and an identity embedding. A provider must be in
    # config/player_identity_jersey.yaml / player_identity_reid.yaml, and is used for identity
    # only when the owner APPROVED it there; `evaluation_only: true` (benchmark scripts only -
    # refused by config validation) also admits LICENCE_VERIFIED_NOT_APPROVED providers.
    # Shipped with both sources OFF: nothing is approved yet (reports/PLAYER_IDENTITY_V6_*.md).
    "v6": {
        "enabled": True,                      # within mode v6; false = V5.1 exactly
        "evaluation_only": False,
        "crops": {                            # keyframes (brief section 10): never every frame
            "stride_frames": 10,
            "min_height_px": 150.0,           # smaller players carry no readable text
            "max_occlusion": 0.10,
            "min_sharpness": 60.0,            # Laplacian variance of the shirt region
            "jpeg_quality": 92,
        },
        "jersey": {
            "enabled": False,
            "provider": "none",
            "max_reads_per_chain": 4,         # best keyframes per chain (BACK-facing first)
            "founding_max_reads": 12,         # a founding / new-player chain anchors the
                                              # player's name for every later decision: 3x
            "consensus": {                    # one read is never identity (brief section 11)
                "cluster_similarity": 0.70,
                "min_reads": 2,
                "min_agreement": 0.66,          # 2 of 3 agree; 1 of 2 does not
            },
            "match_similarity": 0.70,         # chain name vs player name: MEASURED match
            "mismatch_similarity": 0.45,      # below: MEASURED mismatch; between: AMBIGUOUS
            "name_weight": 2.0,               # in the dynamic weighted score (MEASURED only);
                                              # numbers are read and reported, never scored:
                                              # badminton kit is mostly unnumbered
        },
        "reid": {
            "enabled": False,
            "provider": "none",
            "weight": 1.0,                    # one weighted component; never decides alone
        },
    },
    # V6-P (mode: v6_production) - the PRODUCTION CANDIDATE. V6 exactly (the `v6` section
    # applies unchanged) plus track purity as a first-class component. See
    # reports/PLAYER_IDENTITY_PRODUCTION_ARCHITECTURE.md; thresholds are declared there with
    # the measurement behind each one (outputs/player_identity_benchmark/purity_probe*.json).
    "v6_production": {
        "enabled": True,                      # within mode v6_production; false = V6 exactly
        # src/identity/track_purity.py owns these; the defaults live there so the analyzer is
        # usable (and testable) without this configuration tree.
        "purity": {
            "enabled": True,
            "window_frames": 45,              # a window is a time span, not an obs count
            "min_samples_per_side": 2,
            "stride": 3,
            "suspect_similarity": 0.80,       # best-recall point with acceptable marking cost
            "impure_similarity": 0.70,        # best-precision point on BOTH dev clips
            "min_votes": 2,                   # corroboration across channels
            "min_measured_channels": 2,       # below: TRACK_UNCERTAIN, not TRACK_PURE
            "persistence": 2,                 # never act on one boundary (brief section 7)
            "split": False,                   # measured: splitting fragments (section 8)
            "min_segment_observations": 6,
        },
        # Each privilege can be returned to V6's behaviour independently, so the benchmark can
        # attribute an effect to the mechanism that caused it rather than to "purity".
        # production_attribution.json settled which does what, on all three labelled clips:
        #   gallery   the ONLY source of every regression round 1 measured. Withholding
        #             writes changes which samples reach a gallery, which made the resolver
        #             LESS conservative: on heldout_compilation_560 it turned V5.1's 0 links
        #             into 14 (3 right, 10 WRONG, 1 unverifiable) with 2 same-team merges,
        #             cost an extra participant on upload_85833c4c32 AND on the validation
        #             clip, and dropped that clip's IDF1 0.4089 -> 0.3968. Shipped OFF.
        #   naming    } no measured effect on any metric, and together they are what contains
        #   exclusion } F-V6-1 (gate PG1). Shipped ON.
        # Turning the harmful mechanism off is a mechanism decision backed by an attribution
        # experiment - not a threshold fitted to a gate. `may_write_gallery` stays implemented
        # and switchable because the rule is sound in principle; the evidence says this
        # purity signal is not yet good enough to drive it.
        "privileges": {
            "purity_gates_gallery": False,    # measured harmful (see above); switchable
            "purity_gates_naming": True,      # purity not established: no name for a player
            "purity_gates_exclusion": True,   # purity not established: no exclusion anchor
        },
        "jersey": {
            # brief sections 19-21. The read budget itself stays in `v6.jersey`.
            "stratify_keyframes": True,       # read across the chain's span, not one end
            "strata": 3,
            "conflict_stop": True,            # stop on persistent disagreement (section 20)
            "conflict_min_reads": 3,          # ... after this many reads
            "skip_when_resolved": True,       # no read when cheaper evidence already decided
        },
    },
    # persistent (mode: persistent) - the persistent identity manager. A mechanism switch
    # below is a KILL switch for the V5 / V5.1 / V6-P keys it governs (false forces them off;
    # true leaves their own sections in force); the two model switches are authoritative
    # (`_derive_persistent`). A model's licence and approval are read from its registry.
    "persistent": {
        "automatic_assignment": True,     # false: automatic cross-cut decisions are suggestions
        "user_confirmation": True,        # a person's answers are applied as anchors
        "confirmations_dir": "outputs/identity_confirmations",
        "registry_path": "outputs/identity_registry/user_players.json",
        "camera_cut_recovery": {"enabled": True},
        "tracklet_stitching": {"enabled": True},      # false: no gap is bridged within a shot
        "same_kit_protection": {"enabled": True},     # V5.1 same-kit checks
        "false_merge_protection": {"enabled": True},  # V5.1 inertia/confirmation + purity
        "jersey_ocr": {"enabled": False, "provider": "none"},
        "reid": {"enabled": False, "provider": "none"},
        # identity_score bands (declared, not calibrated - it is not a probability)
        "confidence": {"high": 0.85, "medium": 0.70},
        "review": {"max_items": 12, "max_frames": 8, "min_frame_separation_s": 0.5,
                   "min_segment_observations": 15},
        "propagation": {"user_anchors_seed_exclusion": True},
        "cross_video": {"proposal_min_similarity": 0.90},
    },
}

# What `mode: legacy` forces, whatever else the configuration says: BASELINE v1 exactly.
LEGACY_FORCED: Dict[str, Any] = {
    "lower_body": False, "reid": False,
    "purity": {"kinematic_split": False},
    "swap": {"enabled": False},
    "temporal": {"enabled": False},
    "gallery": {"drift_action": "flag", "trusted_min_confidence": 0.0,
                "contamination_margin": None},
}


def merge_config(cfg: Optional[dict]) -> Dict[str, Any]:
    """DEFAULTS overlaid with `cfg`. Unknown keys raise - a typo must not become a no-op."""
    out = copy.deepcopy(DEFAULTS)
    for k, v in (cfg or {}).items():
        if k not in DEFAULTS:
            raise PlayerIdentityError(f"unknown player_identity key {k!r}")
        if k == "v5":
            out["v5"] = _merge_v5(v)
            continue
        if k in ("v5_1", "v6", "v6_production", "persistent"):
            out[k] = _merge_two_level(k, v)
            continue
        if isinstance(DEFAULTS[k], dict):
            if not isinstance(v, dict):
                raise PlayerIdentityError(f"player_identity.{k} must be a mapping")
            bad = set(v) - set(DEFAULTS[k])
            if bad:
                raise PlayerIdentityError(f"unknown player_identity.{k} key(s) {sorted(bad)}")
            out[k].update(v)
        else:
            out[k] = v
    if out["match_mode"] not in (SINGLES, DOUBLES, AUTO):
        raise PlayerIdentityError(f"match_mode must be singles, doubles or auto, "
                                  f"got {out['match_mode']!r}")
    if out["mode"] not in MODES:
        raise PlayerIdentityError(f"mode must be one of {MODES}, got {out['mode']!r}")
    if out["swap"]["unverifiable"] not in ("uncertain", "trust_tracker"):
        raise PlayerIdentityError("swap.unverifiable must be uncertain or trust_tracker")
    if out["gallery"]["drift_action"] not in ("flag", "refuse"):
        raise PlayerIdentityError("gallery.drift_action must be flag or refuse")
    if out["v4"]["drift_action"] not in ("flag", "refuse"):
        raise PlayerIdentityError("v4.drift_action must be flag or refuse")
    _check_v5(out["v5"])
    _check_v51(out["v5_1"])
    _check_v6(out["v6"])
    _check_v6_production(out["v6_production"])
    _check_persistent(out["persistent"])
    if out["mode"] == MODE_PERSISTENT:
        _derive_persistent(out)
    c4 = out["v4"]
    if c4["strong_contradiction_threshold"] < c4["contradiction_threshold"]:
        raise PlayerIdentityError("v4.strong_contradiction_threshold must be >= "
                                  "v4.contradiction_threshold")
    if out["mode"] == MODE_LEGACY:
        for k, v in LEGACY_FORCED.items():
            if isinstance(v, dict):
                out[k].update(v)
            else:
                out[k] = v
    return out


def _merge_v5(v) -> Dict[str, Any]:
    """The two-level v5 section: every key must exist in DEFAULTS["v5"]."""
    if not isinstance(v, dict):
        raise PlayerIdentityError("player_identity.v5 must be a mapping")
    out = copy.deepcopy(DEFAULTS["v5"])
    for k, x in v.items():
        if k not in out:
            raise PlayerIdentityError(f"unknown player_identity.v5 key {k!r}")
        if isinstance(out[k], dict):
            if not isinstance(x, dict):
                raise PlayerIdentityError(f"player_identity.v5.{k} must be a mapping")
            bad = set(x) - set(out[k])
            if bad:
                raise PlayerIdentityError(f"unknown player_identity.v5.{k} key(s) "
                                          f"{sorted(bad)}")
            out[k].update(x)
        else:
            out[k] = x
    return out


def _merge_two_level(name: str, v) -> Dict[str, Any]:
    """A two-level section (v5_1): every key must exist in DEFAULTS[name]."""
    if not isinstance(v, dict):
        raise PlayerIdentityError(f"player_identity.{name} must be a mapping")
    out = copy.deepcopy(DEFAULTS[name])
    for k, x in v.items():
        if k not in out:
            raise PlayerIdentityError(f"unknown player_identity.{name} key {k!r}")
        if isinstance(out[k], dict):
            if not isinstance(x, dict):
                raise PlayerIdentityError(f"player_identity.{name}.{k} must be a mapping")
            bad = set(x) - set(out[k])
            if bad:
                raise PlayerIdentityError(f"unknown player_identity.{name}.{k} key(s) "
                                          f"{sorted(bad)}")
            for kk, xx in x.items():               # a third level is merged, not replaced
                if isinstance(out[k][kk], dict):
                    if not isinstance(xx, dict):
                        raise PlayerIdentityError(f"player_identity.{name}.{k}.{kk} must be "
                                                  f"a mapping")
                    bad = set(xx) - set(out[k][kk])
                    if bad:
                        raise PlayerIdentityError(f"unknown player_identity.{name}.{k}.{kk} "
                                                  f"key(s) {sorted(bad)}")
                    out[k][kk].update(xx)
                else:
                    out[k][kk] = xx
        else:
            out[k] = x
    return out


def _check_v5(c5: Dict[str, Any]) -> None:
    r = c5["recovery"]
    if not 0.0 <= r["new_player_max_score"] <= r["min_identity_score"] <= 1.0:
        raise PlayerIdentityError("v5.recovery: need 0 <= new_player_max_score <= "
                                  "min_identity_score <= 1")
    if r["ambiguity_margin"] < 0 or r["window_frames"] < 1 or r["confirmation_frames"] < 1:
        raise PlayerIdentityError("v5.recovery: margin >= 0 and windows >= 1")
    if c5["assignment"]["method"] != "global":
        raise PlayerIdentityError("v5.assignment.method: only `global` is implemented "
                                  "(independent nearest-neighbour decisions are refused)")
    if not isinstance(c5["cross_cut_reid"]["provider"], str):
        raise PlayerIdentityError("v5.cross_cut_reid.provider must be a string")


def _check_v51(c: Dict[str, Any]) -> None:
    ii, tc, sk = c["identity_inertia"], c["temporal_confirmation"], c["same_kit"]
    for k in ("switch_margin", "switch_cost"):
        if not isinstance(ii[k], (int, float)) or ii[k] < 0:
            raise PlayerIdentityError(f"v5_1.identity_inertia.{k} must be a number >= 0")
    if ii["max_gap_frames"] < 0:
        raise PlayerIdentityError("v5_1.identity_inertia.max_gap_frames must be >= 0")
    if not 0.0 <= tc["min_support"] <= 1.0 or tc["window_frames"] < 1 or \
            tc["min_windows"] < 1 or tc["min_window_frames"] < 1:
        raise PlayerIdentityError("v5_1.temporal_confirmation: 0 <= min_support <= 1, "
                                  "windows >= 1")
    if not 0.0 <= sk["kit_similarity"] <= 1.0 or sk["appearance_dominance_limit"] < 0:
        raise PlayerIdentityError("v5_1.same_kit: 0 <= kit_similarity <= 1, "
                                  "appearance_dominance_limit >= 0")
    r = c["recovery"]
    if r["ambiguity_margin"] < 0 or r["window_frames"] < 1 or r["confirmation_frames"] < 1:
        raise PlayerIdentityError("v5_1.recovery: margin >= 0 and windows >= 1")
    a = c["assignment"]
    if a["method"] != "global":
        raise PlayerIdentityError("v5_1.assignment.method: only `global` is implemented")
    if a["one_to_one_active_players"] is not True:
        raise PlayerIdentityError("v5_1.assignment.one_to_one_active_players must be true: two "
                                  "people on screen at once are never one player")
    if a["unmatched_policy"] not in ("PENDING_IF_RESEMBLES_KNOWN", "FOUND_NEW_PLAYER"):
        raise PlayerIdentityError("v5_1.assignment.unmatched_policy must be "
                                  "PENDING_IF_RESEMBLES_KNOWN or FOUND_NEW_PLAYER")
    g = c["gallery"]
    if g["update_only_confirmed"] is not True:
        raise PlayerIdentityError("v5_1.gallery.update_only_confirmed must be true: an "
                                  "uncertain identity never enters a gallery")
    if g["post_cut_update_delay"] < 0:
        raise PlayerIdentityError("v5_1.gallery.post_cut_update_delay must be >= 0")
    if not 0.0 <= c["body_crops"]["min_visibility"] <= 1.0:
        raise PlayerIdentityError("v5_1.body_crops.min_visibility must be in [0, 1]")
    if c["reid"]["enabled"]:
        raise PlayerIdentityError("v5_1.reid.enabled: no approved person-ReID model exists "
                                  "(config/reid_models.json); enable it only with one")


def _check_v6(c: Dict[str, Any]) -> None:
    j, r, cr = c["jersey"], c["reid"], c["crops"]
    if not isinstance(c["evaluation_only"], bool):
        raise PlayerIdentityError("v6.evaluation_only must be a boolean")
    for k in ("provider",):
        if not isinstance(j[k], str) or not isinstance(r[k], str):
            raise PlayerIdentityError("v6.jersey.provider / v6.reid.provider must be strings")
    if j["enabled"] and j["provider"] == "none":
        raise PlayerIdentityError("v6.jersey.enabled needs a provider from "
                                  "config/player_identity_jersey.yaml")
    if r["enabled"] and r["provider"] == "none":
        raise PlayerIdentityError("v6.reid.enabled needs a provider from "
                                  "config/player_identity_reid.yaml")
    cs = j["consensus"]
    if not (0 < cs["cluster_similarity"] <= 1 and 0 < cs["min_agreement"] <= 1 and
            int(cs["min_reads"]) >= 1):
        raise PlayerIdentityError("v6.jersey.consensus: similarities / agreement in (0, 1], "
                                  "min_reads >= 1")
    if not 0 <= j["mismatch_similarity"] < j["match_similarity"] <= 1:
        raise PlayerIdentityError("v6.jersey: need 0 <= mismatch_similarity < "
                                  "match_similarity <= 1")
    if min(j["name_weight"], r["weight"]) < 0 or j["max_reads_per_chain"] < 1 or \
            j["founding_max_reads"] < j["max_reads_per_chain"]:
        raise PlayerIdentityError("v6: weights >= 0, max_reads_per_chain >= 1, "
                                  "founding_max_reads >= max_reads_per_chain")
    if cr["stride_frames"] < 1 or cr["min_height_px"] <= 0 or not 0 <= cr["max_occlusion"] <= 1:
        raise PlayerIdentityError("v6.crops: stride >= 1, min_height_px > 0, "
                                  "0 <= max_occlusion <= 1")


def _check_v6_production(p: Dict[str, Any]) -> None:
    """The production candidate's own section. A misconfiguration raises; it never degrades
    silently into V6, because "purity was on" is exactly the kind of claim a reader of a
    readiness record has to be able to trust."""
    from src.identity import track_purity as TP
    TP.validate(p["purity"])                       # raises PlayerIdentityError on its own
    for k, v in p["privileges"].items():
        if not isinstance(v, bool):
            raise PlayerIdentityError(f"v6_production.privileges.{k} must be a boolean")
    j = p["jersey"]
    if int(j["strata"]) < 1 or int(j["conflict_min_reads"]) < 1:
        raise PlayerIdentityError("v6_production.jersey: strata >= 1, conflict_min_reads >= 1")
    for k in ("stratify_keyframes", "conflict_stop", "skip_when_resolved"):
        if not isinstance(j[k], bool):
            raise PlayerIdentityError(f"v6_production.jersey.{k} must be a boolean")


def _check_persistent(p: Dict[str, Any]) -> None:
    for k in ("automatic_assignment", "user_confirmation"):
        if not isinstance(p[k], bool):
            raise PlayerIdentityError(f"persistent.{k} must be a boolean")
    for k in ("camera_cut_recovery", "tracklet_stitching", "same_kit_protection",
              "false_merge_protection", "jersey_ocr", "reid"):
        if not isinstance(p[k]["enabled"], bool):
            raise PlayerIdentityError(f"persistent.{k}.enabled must be a boolean")
    for k in ("jersey_ocr", "reid"):
        if not isinstance(p[k]["provider"], str):
            raise PlayerIdentityError(f"persistent.{k}.provider must be a string")
        if p[k]["enabled"] and p[k]["provider"] == "none":
            raise PlayerIdentityError(f"persistent.{k}.enabled needs a provider from its "
                                      f"model registry")
    c = p["confidence"]
    if not 0.0 < float(c["medium"]) <= float(c["high"]) <= 1.0:
        raise PlayerIdentityError("persistent.confidence: need 0 < medium <= high <= 1")
    r = p["review"]
    if int(r["max_items"]) < 1 or int(r["max_frames"]) < 1 or \
            float(r["min_frame_separation_s"]) < 0 or int(r["min_segment_observations"]) < 1:
        raise PlayerIdentityError("persistent.review: max_items, max_frames, "
                                  "min_segment_observations >= 1; separation >= 0")
    if not 0.0 < float(p["cross_video"]["proposal_min_similarity"]) <= 1.0:
        raise PlayerIdentityError("persistent.cross_video.proposal_min_similarity in (0, 1]")


def _derive_persistent(out: Dict[str, Any]) -> None:
    """Mode persistent: always the full automatic stack (V5.1 inside V6 inside V6-P).

    A mechanism switch is a KILL switch: `false` forces the mechanism off whatever its own
    section says; `true` leaves that section in force (so a detailed setting is never silently
    overridden). The model switches are authoritative both ways - a model is used exactly when
    its persistent switch says so, and config validation still requires its approval."""
    p = out["persistent"]
    for sec in ("v5_1", "v6", "v6_production"):
        out[sec]["enabled"] = True
    if not p["tracklet_stitching"]["enabled"]:
        out["stitching"]["max_gap_seconds"] = 0.0
        out["stitching"]["max_reid_gap_seconds"] = 0.0
    if not p["same_kit_protection"]["enabled"]:
        out["v5_1"]["same_kit"]["conflict_detection"] = False
        out["v5_1"]["same_kit"]["exclusion"] = False
    if not p["false_merge_protection"]["enabled"]:
        out["v5_1"]["identity_inertia"]["enabled"] = False
        out["v5_1"]["temporal_confirmation"]["enabled"] = False
        out["v6_production"]["purity"]["enabled"] = False
        out["v6_production"]["privileges"]["purity_gates_naming"] = False
        out["v6_production"]["privileges"]["purity_gates_exclusion"] = False
    out["v6"]["jersey"]["enabled"] = bool(p["jersey_ocr"]["enabled"])
    out["v6"]["jersey"]["provider"] = p["jersey_ocr"]["provider"]
    out["v6"]["reid"]["enabled"] = bool(p["reid"]["enabled"])
    out["v6"]["reid"]["provider"] = p["reid"]["provider"]


def config_digest(cfg: Dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(cfg, sort_keys=True).encode()).hexdigest()[:16]


# ======================================================================= observations
class Obs:
    """One track on one frame. `court` is None unless the court validated on that frame."""
    __slots__ = ("frame", "t", "bbox", "h", "conf", "real", "foot_img", "court",
                 "is_player", "shot", "pose_q", "pose_vec", "app", "foot_source", "torso",
                 "legs", "low", "reid", "partial", "facing", "v6_reid")

    def __init__(self, frame, t, bbox, conf, real, foot_img, court, is_player, shot,
                 pose_q=None, pose_vec=None, foot_source="BBOX", torso=None, legs=None):
        self.frame = int(frame)
        self.t = float(t)
        self.bbox = tuple(float(v) for v in bbox)
        self.h = max(1.0, self.bbox[3] - self.bbox[1])
        self.conf = conf
        self.real = bool(real)
        self.foot_img = foot_img
        self.court = court
        self.is_player = is_player
        self.shot = shot
        self.pose_q = pose_q
        self.pose_vec = pose_vec
        self.app = None
        self.foot_source = foot_source
        self.torso = torso          # shoulder-hip rectangle from pose, or None
        self.legs = legs            # (LH, RH, LK, RK, LA, RA) reliable keypoints or None each
        self.low = None             # {"shorts"|"shins"|"shoes": embedding} - measured only
        self.reid = None            # a learned ReID embedding (no provider is approved)
        # V5.1 adaptive crops of a partly occluded box (best_visible_body_crop): {"appearance":
        # emb, "shorts"|"shins"|"shoes": emb, "visibility": {...}} for the visible regions only.
        # Kept apart from app / low: observations are shared between forks, and only a v5_1
        # resolution with body_crops.adaptive_selection reads it
        self.partial = None
        # V6: BACK / FRONT / None from the shoulder keypoints (a printed name is on the back);
        # and a V6 identity embedding (approved or benchmark-only provider), apart from `reid`
        self.facing = None
        self.v6_reid = None


def leg_keypoints(pose: Optional[dict], min_conf: float):
    """Hips, knees and ankles (COCO order) for the lower-body crops; None where unreliable."""
    if not isinstance(pose, dict):
        return None
    kps = pose.get("keypoints")
    pts = tuple(_kp(kps, i, min_conf) for i in (_LH, _RH, _LK, _RK, _LA, _RA))
    return pts if any(p is not None for p in pts) else None


def facing_from_pose(pose: Optional[dict], min_conf: float) -> Optional[str]:
    """BACK when the person's LEFT shoulder is on the image's left (they face away from the
    camera), FRONT when it is on the right; None when the shoulders are unreliable or nearly
    level in x (side-on)."""
    if not isinstance(pose, dict):
        return None
    kps = pose.get("keypoints")
    ls, rs = _kp(kps, _LS, min_conf), _kp(kps, _RS, min_conf)
    if ls is None or rs is None:
        return None
    dx = ls[0] - rs[0]
    if abs(dx) < 0.25 * max(1.0, math.hypot(ls[0] - rs[0], ls[1] - rs[1])) or abs(dx) < 4.0:
        return None
    return "BACK" if dx < 0 else "FRONT"


def project(H, pt) -> Optional[Tuple[float, float]]:
    """Image point -> court metres through the record's own homography."""
    if H is None or pt is None:
        return None
    try:
        v = np.asarray(H, np.float64) @ np.array([pt[0], pt[1], 1.0])
    except Exception:                                                     # noqa: BLE001
        return None
    if not np.isfinite(v).all() or abs(v[2]) < 1e-9:
        return None
    return (float(v[0] / v[2]), float(v[1] / v[2]))


def _kp(kps, i, min_conf):
    if not isinstance(kps, list) or len(kps) <= i:
        return None
    k = kps[i]
    if isinstance(k, dict):
        x, y, c = k.get("x"), k.get("y"), k.get("confidence")
    elif isinstance(k, (list, tuple)) and len(k) >= 3:
        x, y, c = k[0], k[1], k[2]
    else:
        return None
    try:
        x, y, c = float(x), float(y), float(c)
    except (TypeError, ValueError):
        return None
    if not (math.isfinite(x) and math.isfinite(y) and math.isfinite(c)) or c < min_conf:
        return None
    return (x, y)


def ankle_footpoint(pose: Optional[dict], min_conf: float):
    """(x, y) between the ankles at the lower ankle, only when BOTH ankles are reliable."""
    if not isinstance(pose, dict):
        return None
    kps = pose.get("keypoints")
    la, ra = _kp(kps, _LA, min_conf), _kp(kps, _RA, min_conf)
    if la is None or ra is None:
        return None
    return ((la[0] + ra[0]) / 2.0, max(la[1], ra[1]))


def torso_rect(pose: Optional[dict], min_conf: float):
    """
    The shoulder-to-hip rectangle from pose: the pixels that are SHIRT, not court.

    v1 of this layer embedded the full-width torso band of the box, and on a green court a
    wide-stanced player's band is mostly floor and skin: pink, light-blue and navy kits
    scored 0.84-0.87 against each other on the dashboard reproduction video, above the
    same-player bar. Cropping to the shirt is what makes kit colour mean kit colour.
    """
    if not isinstance(pose, dict):
        return None
    kps = pose.get("keypoints")
    pts = [_kp(kps, i, min_conf) for i in (_LS, _RS, _LH, _RH)]
    if any(p is None for p in pts):
        return None
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    x1, x2, y1, y2 = min(xs), max(xs), min(ys), max(ys)
    if x2 - x1 < 4 or y2 - y1 < 6:
        return None
    return (x1, y1, x2, y2)


def pose_geometry(pose: Optional[dict], min_conf: float):
    """
    Scale-free body proportions, or None.

    Limb lengths divided by torso length, so the vector does not change with distance to
    the camera. Only computed when every keypoint it needs clears `min_conf`: a guessed
    limb is not a measurement of a body.
    """
    if not isinstance(pose, dict):
        return None
    kps = pose.get("keypoints")
    pts = {i: _kp(kps, i, min_conf) for i in (_LS, _RS, _LE, _RE, _LH, _RH, _LK, _RK, _LA, _RA)}
    if any(v is None for v in pts.values()):
        return None

    def d(a, b):
        return math.hypot(pts[a][0] - pts[b][0], pts[a][1] - pts[b][1])
    ms = ((pts[_LS][0] + pts[_RS][0]) / 2, (pts[_LS][1] + pts[_RS][1]) / 2)
    mh = ((pts[_LH][0] + pts[_RH][0]) / 2, (pts[_LH][1] + pts[_RH][1]) / 2)
    torso = math.hypot(ms[0] - mh[0], ms[1] - mh[1])
    if torso < 5.0:
        return None
    v = np.array([d(_LS, _RS), d(_LH, _RH), (d(_LH, _LK) + d(_RH, _RK)) / 2,
                  (d(_LK, _LA) + d(_RK, _RA)) / 2, (d(_LS, _LE) + d(_RS, _RE)) / 2],
                 np.float64) / torso
    return v if np.isfinite(v).all() else None


# ======================================================================= tracklets
class Tracklet:
    """A PURE segment of one raw track (after the purity split)."""

    def __init__(self, track_id: int, seg: int, obs: List[Obs], split_reason: str):
        self.track_id = int(track_id)
        self.seg = int(seg)
        self.obs = obs
        self.split_reason = split_reason
        self.id = f"T{track_id}.{seg}"
        self.start = obs[0].frame
        self.end = obs[-1].frame
        real = [o for o in obs if o.real]
        self.first_real = real[0].frame if real else self.start
        self.last_real = real[-1].frame if real else self.end
        self.cls = TRACK_CANDIDATE
        self.features: Dict[str, Any] = {}
        self.player_id: Optional[str] = None
        self.state = NEW_TRACK_CANDIDATE
        self.method = M_UNASSIGNED
        self.confidence: Optional[float] = None
        self.reason = ""
        self.components: Dict[str, Optional[float]] = {}
        self.candidates: List[dict] = []
        self.app_agg = None
        self.app_start = None
        self.app_end = None
        self.possible_players: List[str] = []
        self.occluded_edge = False
        self.pose_agg = None
        self.pose_q = None
        self.kin_epoch = 0                       # kinematic jumps before it in its raw track
        self.encounter: Optional[Tuple[str, str]] = None    # (group id, before|during|after)
        self.encounter_decision: Optional[dict] = None
        self.recovery: Optional[dict] = None
        self.trusted = None                      # did it feed its identity's gallery
        self.intervals: List[dict] = []          # V4: preserved-but-uncertain frame ranges

    @property
    def real_obs(self) -> List[Obs]:
        return [o for o in self.obs if o.real]


class Identity:
    def __init__(self, player_id: str, founder: Tracklet, kind: str = ANCHOR):
        self.player_id = player_id
        self.kind = kind
        self.tracklets: List[Tracklet] = [founder]
        self.gallery: List[np.ndarray] = []
        self.pose_vecs: List[Tuple[np.ndarray, float]] = []
        self.reassociations = 0
        self.uncertain = 0
        self.state = CANDIDATE
        self.participant = False
        self.possibly_same_as: List[str] = []
        self.review_reasons: List[str] = []
        # temporal identity memory: trusted samples only (see _absorb)
        self.history: List[dict] = []
        self.gallery_rejected = Counter()
        self.lower_gallery: Dict[str, List[np.ndarray]] = {}
        self.reid_gallery: List[np.ndarray] = []

    @property
    def last(self) -> Tracklet:
        return self.tracklets[-1]

    @property
    def first_frame(self) -> int:
        return self.tracklets[0].start

    @property
    def last_frame(self) -> int:
        return max(t.end for t in self.tracklets)


# ======================================================================= the manager
class PlayerIdentityManager:
    """
    initialize -> update (per frame) -> finalize (purity, candidates, associate, stitch).

    `associate` and `stitch` are public so a test can drive one decision at a time, but
    `finalize` is the only call production needs.
    """

    def __init__(self, cfg: Optional[dict] = None, video_id: str = "", fps: float = 30.0,
                 match_mode: Optional[str] = None, appearance_encoder=None):
        self.cfg = merge_config(cfg)
        self.encoder = appearance_encoder
        self.initialize(video_id, fps, match_mode)

    # ------------------------------------------------------------------ lifecycle
    @property
    def version(self) -> str:
        """v1 (legacy), v3 (v3_rejected), v5 (v5), v5_1 (v5_1) or v4 (candidate /
        production)."""
        m = self.cfg["mode"]
        return ("v1" if m == MODE_LEGACY else "v3" if m == MODE_V3 else
                "v5" if m == MODE_V5 else "v5_1" if m == MODE_V51 else
                "v6" if m == MODE_V6 else "v6_production" if m == MODE_V6P else
                "persistent" if m == MODE_PERSISTENT else "v4")

    @property
    def _v4_logic(self) -> bool:
        """V4's within-shot behaviour: V4 itself, and V5 / V5.1 / V6 (V4 inside every shot)."""
        return self.version in ("v4", "v5", "v5_1", "v6", "v6_production", "persistent")

    @property
    def _cross_cut(self) -> bool:
        """The V5 family: persistent-player re-identification across camera cuts."""
        return self.version in ("v5", "v5_1", "v6", "v6_production", "persistent")

    def initialize(self, video_id: str = "", fps: float = 30.0,
                   match_mode: Optional[str] = None) -> None:
        if not fps or not math.isfinite(float(fps)) or fps <= 0:
            raise PlayerIdentityError(f"fps must be positive, got {fps!r}")
        self.video_id = str(video_id)
        self.fps = float(fps)
        self.declared_mode = match_mode or self.cfg["match_mode"]
        if self.declared_mode not in (SINGLES, DOUBLES, AUTO):
            raise PlayerIdentityError(f"match_mode {self.declared_mode!r}")
        self.tracks: Dict[int, List[Obs]] = defaultdict(list)
        self.frame_info: Dict[int, dict] = {}
        self.boundaries: List[int] = []           # frames that start a new shot
        self.pixel_cuts: List[int] = []           # the subset found in the pixels
        self.dissolves: List[int] = []
        self._sorted_bounds = None
        self.frames_ingested = 0
        self.last_frame: Optional[int] = None
        self.identities: List[Identity] = []
        self.tracklets: List[Tracklet] = []
        self.encounters: List[dict] = []
        self.kinematic_jumps: List[Tuple[int, int]] = []
        self._busy: set = set()
        self._finalized: Optional[dict] = None
        self.timing = {"ingest_s": 0.0, "purity_s": 0.0, "associate_s": 0.0,
                       "finalize_s": 0.0}

    def fork(self, cfg: Optional[dict]) -> "PlayerIdentityManager":
        """
        A fresh manager over the SAME ingested observations under another configuration.

        Observations are read-only during `finalize`, so they are shared, not copied. This is
        what lets the ablation resolve one video under A/B/C/D without re-reading records or
        re-cropping appearance. Ingest-time choices (court projection, foot point) are
        inherited from this manager; only association-time behaviour changes.
        """
        m = PlayerIdentityManager(cfg, video_id=self.video_id, fps=self.fps,
                                  match_mode=self.declared_mode)
        m.tracks = self.tracks
        m.frame_info = self.frame_info
        m.boundaries = list(self.boundaries)
        m.pixel_cuts = list(self.pixel_cuts)
        m.dissolves = list(self.dissolves)
        m.scene_cut_signal = list(getattr(self, "scene_cut_signal", None) or [])
        m.identity_crops = getattr(self, "identity_crops", None)   # V6 keyframes, read-only
        # persistent: a person's answers travel with the observations they refer to
        m.identity_confirmations = getattr(self, "identity_confirmations", None)
        m.frames_ingested = self.frames_ingested
        m.last_frame = self.last_frame
        m.timing["ingest_s"] = self.timing["ingest_s"]
        return m

    # ------------------------------------------------------------------ ingest
    def update(self, record: dict) -> None:
        """Ingest one unified-pipeline frame record. Never mutates it."""
        t0 = time.perf_counter()
        if not isinstance(record, dict):
            return
        fi = record.get("frame_index")
        if not isinstance(fi, int) or isinstance(fi, bool):
            return
        ts = record.get("timestamp_seconds")
        ts = float(ts) if isinstance(ts, (int, float)) and math.isfinite(ts) else fi / self.fps
        court = record.get("court") or {}
        valid = bool(court.get("valid"))
        H = court.get("homography_image_to_court") if valid else None
        shot = record.get("shot") or {}
        players = []
        for p in record.get("players") or []:
            if not isinstance(p, dict) or not isinstance(p.get("local_track_id"), int):
                continue
            cp = p.get("court_position")
            players.append({
                "track_id": p["local_track_id"], "bbox": p.get("bbox"),
                "confidence": p.get("confidence"),
                "real": p.get("provenance") in ("detected", "recovered"),
                "is_player": p.get("is_player"), "pose": p.get("pose"),
                "court_position": ((cp.get("x"), cp.get("y")) if isinstance(cp, dict)
                                   else None)})
        self.ingest_frame(fi, ts, players, valid, H, shot.get("shot_id"),
                          bool(shot.get("is_boundary")), bool(shot.get("is_dissolve")))
        self.timing["ingest_s"] += time.perf_counter() - t0

    def ingest_frame(self, frame_index: int, timestamp: float, players: Sequence[dict],
                     court_valid: bool, homography=None, shot_id=None,
                     is_boundary: bool = False, is_dissolve: bool = False) -> None:
        """
        Format-neutral ingest. `players[i]` needs track_id and bbox; optional confidence,
        real, is_player, pose, court_position (only used when no homography is given).
        """
        if self._finalized is not None:
            raise PlayerIdentityError("update after finalize")
        if self.last_frame is not None and frame_index <= self.last_frame:
            return                      # duplicate / out of order: refused, not merged
        self.last_frame = frame_index
        self.frames_ingested += 1
        if is_boundary and frame_index not in self.boundaries:
            self.boundaries.append(frame_index)
        if is_dissolve and frame_index not in self.dissolves:
            self.dissolves.append(frame_index)
        self.frame_info[frame_index] = {"t": timestamp, "court_valid": bool(court_valid),
                                        "shot": shot_id}
        fp = self.cfg["footpoint"]
        pq = self.cfg["pose_evidence"]
        seen = set()
        for p in players:
            tid = p.get("track_id")
            bb = p.get("bbox")
            if tid in seen or not isinstance(bb, (list, tuple)) or len(bb) != 4:
                continue
            try:
                bb = [float(v) for v in bb]
            except (TypeError, ValueError):
                continue
            if not all(math.isfinite(v) for v in bb) or bb[2] <= bb[0] or bb[3] <= bb[1]:
                continue
            seen.add(tid)
            pose = p.get("pose")
            foot, src = None, "BBOX"
            if fp["prefer_pose_ankles"]:
                foot = ankle_footpoint(pose, fp["min_ankle_confidence"])
                src = "POSE_ANKLES" if foot is not None else "BBOX"
            if foot is None:
                foot = ((bb[0] + bb[2]) / 2.0, bb[3])
            court = None
            if court_valid and self.cfg["court_geometry"]:
                if homography is not None:
                    court = project(homography, foot)
                else:
                    cp = p.get("court_position")
                    if cp is not None and cp[0] is not None and cp[1] is not None:
                        court = (float(cp[0]), float(cp[1]))
                if court is not None and not all(math.isfinite(c) for c in court):
                    court = None
            # Pose geometry is MEASURED whenever the pose layer graded the player; whether it
            # may INFLUENCE identity is decided at scoring time by `cfg["pose"]`, so one
            # ingest can be resolved under several configurations (the ablation).
            pose_q, pose_vec = None, None
            if isinstance(pose, dict):
                q = (pose.get("quality") or {}).get("overall_score")
                if isinstance(q, (int, float)) and math.isfinite(q):
                    pose_q = float(q)
                    if pose_q >= pq["min_quality"]:
                        pose_vec = pose_geometry(pose, pq["min_keypoint_confidence"])
            conf = p.get("confidence")
            conf = float(conf) if isinstance(conf, (int, float)) and math.isfinite(conf) else None
            torso = torso_rect(pose, pq["min_keypoint_confidence"]) if isinstance(pose, dict) \
                else None
            legs = leg_keypoints(pose, self.cfg["lower_body_encoder"]["min_keypoint_confidence"])
            ob = Obs(frame_index, timestamp, bb, conf, p.get("real", True), foot, court,
                     p.get("is_player"), shot_id, pose_q, pose_vec, src, torso, legs)
            ob.facing = facing_from_pose(pose, pq["min_keypoint_confidence"])
            self.tracks[int(tid)].append(ob)

    # ------------------------------------------------------------------ appearance hook
    def appearance_requests(self) -> Dict[int, List[Tuple[int, Tuple[float, ...], Any]]]:
        """
        frame -> [(track_id, bbox)] for the crops the encoder should embed.

        Sampled every `stride_seconds` per track; only REAL detections, tall enough, and
        not overlapped by another box beyond `max_occlusion_iou` (a crop half-filled by a
        crossing player would describe two people).
        """
        if not self.cfg["appearance"]:
            return {}
        ac = self.cfg["appearance_encoder"]
        stride = max(1, int(round(ac["stride_seconds"] * self.fps)))
        by_frame: Dict[int, List[Tuple[int, Obs]]] = defaultdict(list)
        for tid, obs in self.tracks.items():
            for o in obs:
                by_frame[o.frame].append((tid, o))
        req: Dict[int, List[Tuple[int, Tuple[float, ...]]]] = defaultdict(list)
        for tid, obs in self.tracks.items():
            last = None
            for o in obs:
                if not o.real or o.h < ac["min_box_height_px"]:
                    continue
                if last is not None and o.frame - last < stride:
                    continue
                if any(t2 != tid and _coverage(o.bbox, o2.bbox) > ac["max_occlusion_iou"]
                       for t2, o2 in by_frame[o.frame]):
                    continue
                req[o.frame].append((tid, o.bbox, o.torso, o.legs))
                last = o.frame
        return dict(req)

    def appearance_requests_partial(self) -> Dict[int, List[tuple]]:
        """
        V5.1 adaptive crops: frame -> [(track_id, bbox, torso, legs, other_boxes)] for the REAL
        detections `appearance_requests` skips because another box covers them beyond
        `max_occlusion_iou`. best_visible_body_crop() then embeds only the regions the other
        boxes leave visible. Same stride per track; never a predicted box as the subject.
        """
        if not self.cfg["appearance"]:
            return {}
        ac = self.cfg["appearance_encoder"]
        stride = max(1, int(round(ac["stride_seconds"] * self.fps)))
        by_frame: Dict[int, List[Tuple[int, Obs]]] = defaultdict(list)
        for tid, obs in self.tracks.items():
            for o in obs:
                by_frame[o.frame].append((tid, o))
        req: Dict[int, list] = defaultdict(list)
        for tid, obs in self.tracks.items():
            last = None
            for o in obs:
                if not o.real or o.h < ac["min_box_height_px"]:
                    continue
                if last is not None and o.frame - last < stride:
                    continue
                others = [o2.bbox for t2, o2 in by_frame[o.frame] if t2 != tid]
                if not any(_coverage(o.bbox, b) > ac["max_occlusion_iou"] for b in others):
                    continue                     # unoccluded: V5's own crop covers it
                req[o.frame].append((tid, o.bbox, o.torso, o.legs, others))
                last = o.frame
        return dict(req)

    def attach_partial(self, partial: Dict[Tuple[int, int], dict]) -> int:
        """(frame, track_id) -> best_visible_body_crop() result, on `obs.partial` only."""
        n = 0
        for tid, obs in self.tracks.items():
            for o in obs:
                v = partial.get((o.frame, tid))
                if v:
                    o.partial = {k: (np.asarray(x, np.float64) if k in ("appearance",) +
                                     LOWER_CHANNELS else x) for k, x in v.items()}
                    n += 1
        return n

    def add_scene_cuts(self, frames: Iterable[int]) -> int:
        """Scene boundaries found in the pixels (edit cuts the shot detector did not flag)."""
        added = 0
        for f in frames:
            f = int(f)
            if f not in self.boundaries:
                self.boundaries.append(f)
                self.pixel_cuts.append(f)
                added += 1
        self._sorted_bounds = None
        return added

    def attach_appearance(self, embeddings: Dict[Tuple[int, int], np.ndarray],
                          lower: Optional[Dict[Tuple[int, int], dict]] = None,
                          reid: Optional[Dict[Tuple[int, int], np.ndarray]] = None) -> int:
        """(frame, track_id) -> embedding. Returns how many observations received one.

        `lower` carries {"shorts"|"shins"|"shoes": embedding} per crop (a missing channel is
        UNAVAILABLE, never zero); `reid` a learned ReID embedding when a provider ran."""
        n = 0
        for tid, obs in self.tracks.items():
            for o in obs:
                e = embeddings.get((o.frame, tid))
                if e is not None:
                    o.app = np.asarray(e, np.float64)
                    n += 1
                if lower:
                    lo = lower.get((o.frame, tid))
                    if lo:
                        o.low = {k: np.asarray(v, np.float64) for k, v in lo.items()
                                 if v is not None}
                if reid:
                    r = reid.get((o.frame, tid))
                    if r is not None:
                        o.reid = np.asarray(r, np.float64)
        return n

    # ------------------------------------------------------------------ purity
    def _shot_of(self, frame: int) -> int:
        """Shot index from the boundary list - the same for every format we ingest."""
        if getattr(self, "_sorted_bounds", None) is None or \
                len(self._sorted_bounds) != len(self.boundaries):
            self._sorted_bounds = sorted(self.boundaries)
        return bisect.bisect_right(self._sorted_bounds, frame)

    # ------------------------------------------------------------------ encounters
    def _encounter_groups(self) -> List[dict]:
        """
        Interior encounters: frames where two REAL boxes overlap (coverage either way above
        `swap.encounter_coverage`) while BOTH tracks have real detections before and after in
        the same scene. That is exactly where ByteTrack can hand one person's id to the other
        (all 5 residual false merges of BASELINE v1 were such hand-overs or a hijack), so the
        tracker's choice there is a hypothesis to test, not a fact. Overlapping encounters that
        share a track form one group with one decision.
        """
        sw = self.cfg["swap"]
        by_frame: Dict[int, List[Tuple[int, Obs]]] = defaultdict(list)
        for tid, obs in self.tracks.items():
            for o in obs:
                if o.real:
                    by_frame[o.frame].append((tid, o))
        hits: Dict[Tuple[int, int], List[int]] = defaultdict(list)
        thr = sw["encounter_coverage"]
        for f, items in by_frame.items():
            for i in range(len(items)):
                ta, oa = items[i]
                for j in range(i + 1, len(items)):
                    tb, ob = items[j]
                    if max(_coverage(oa.bbox, ob.bbox), _coverage(ob.bbox, oa.bbox)) > thr:
                        hits[(min(ta, tb), max(ta, tb))].append(f)
        join = int(sw["encounter_join_frames"])
        raw: List[Tuple[int, int, int, int]] = []
        for (ta, tb), fs in hits.items():
            fs.sort()
            run = [fs[0]]
            for f in fs[1:]:
                if f - run[-1] <= join:
                    run.append(f)
                else:
                    raw.append((ta, tb, run[0], run[-1]))
                    run = [f]
            raw.append((ta, tb, run[0], run[-1]))
        # union encounters that share a track and overlap in time
        parent = list(range(len(raw)))

        def find(i):
            while parent[i] != i:
                parent[i] = parent[parent[i]]
                i = parent[i]
            return i
        for i in range(len(raw)):
            for j in range(i + 1, len(raw)):
                a, b = raw[i], raw[j]
                if {a[0], a[1]} & {b[0], b[1]} and a[2] <= b[3] + join and b[2] <= a[3] + join:
                    parent[find(i)] = find(j)
        comps: Dict[int, List[Tuple[int, int, int, int]]] = defaultdict(list)
        for i, r in enumerate(raw):
            comps[find(i)].append(r)
        diss = sorted(self.dissolves)
        groups = []
        for members in comps.values():
            f0 = min(r[2] for r in members)
            f1 = max(r[3] for r in members)
            if self._shot_of(f0) != self._shot_of(f1) or any(f0 <= d <= f1 for d in diss):
                continue                      # a cut inside the overlap: the shot split owns it
            shot = self._shot_of(f0)
            tids = sorted({t for r in members for t in r[:2]})
            with_before, with_after = [], []
            for tid in tids:
                obs = self.tracks[tid]
                if any(o.real and o.frame < f0 and self._shot_of(o.frame) == shot for o in obs):
                    with_before.append(tid)
                    if any(o.real and o.frame > f1 and self._shot_of(o.frame) == shot
                           for o in obs):
                        with_after.append(tid)
            # Two people went in; at least one track came out. A track that DIED inside the
            # overlap still matters: the survivor may have taken over its person.
            if len(with_before) < 2 or not with_after:
                continue
            groups.append({"id": "", "tracks": with_before, "survivors": with_after,
                           "f0": f0, "f1": f1, "pairs": sorted({(r[0], r[1]) for r in members})})
        groups.sort(key=lambda g: g["f0"])
        for k, g in enumerate(groups):
            g["id"] = f"E{k + 1}"
        return groups

    def _tag_encounters(self, tracklets: List[Tracklet]) -> None:
        """before / during / after pieces of every encounter group, by frame."""
        by_track: Dict[int, List[Tracklet]] = defaultdict(list)
        for t in tracklets:
            by_track[t.track_id].append(t)
        # overlap pieces first: a piece inside ANY group's overlap is never another group's
        # before/after piece (back-to-back encounters would otherwise steal each other's tags
        # and leave a group undecided)
        for g in self.encounters:
            g["before"], g["after"], g["during"] = {}, {}, {}
            shot = self._shot_of(g["f0"])
            for tid in g["tracks"]:
                mid = [t for t in by_track[tid] if t.start >= g["f0"]
                       and self._shot_of(t.start) == shot
                       and (t.end <= g["f1"] or tid not in g["survivors"])]
                g["during"][tid] = mid
                for t in mid:
                    t.encounter = (g["id"], "during")
        for g in self.encounters:
            shot = self._shot_of(g["f0"])
            for tid in g["tracks"]:
                ts = sorted((t for t in by_track[tid]
                             if not (t.encounter and t.encounter[1] == "during")),
                            key=lambda t: t.start)
                pre = [t for t in ts if t.end < g["f0"] and not t.occluded_edge
                       and self._shot_of(t.end) == shot]
                post = [t for t in ts if t.start > g["f1"] and not t.occluded_edge
                        and self._shot_of(t.start) == shot]
                if pre:
                    g["before"][tid] = pre[-1]
                    pre[-1].encounter = pre[-1].encounter or (g["id"], "before")
                if post and tid in g["survivors"]:
                    nxt = post[0]
                    # the next piece belongs to THIS group only if no other group of the
                    # track sits between them
                    if not any(g2 is not g and tid in g2["tracks"] and
                               g["f1"] < g2["f0"] <= nxt.start for g2 in self.encounters):
                        g["after"][tid] = nxt
                        nxt.encounter = (g["id"], "after")
            g["resolve_by"] = min((t.start for t in g["after"].values()), default=None)
            if not g["after"] or len(g["before"]) < 2:
                g["resolved"], g["decision"] = True, ENC_NO_PRIOR_IDENTITY

    # ------------------------------------------------------------------ V4 crossings
    def _kinematic_jump_frames(self) -> Dict[int, List[int]]:
        """Per raw track, the frames that start a kinematic jump (pre-pass; V4 bounds its
        evidence windows by them - the person on either side may differ)."""
        pc = self.cfg["purity"]
        out: Dict[int, List[int]] = defaultdict(list)
        if not pc["kinematic_split"]:
            return out
        for tid, obs in self.tracks.items():
            for a, b in zip(obs, obs[1:]):
                if a.real and b.real and b.frame - a.frame <= pc["kinematic_max_gap_frames"]:
                    j = math.hypot(b.foot_img[0] - a.foot_img[0],
                                   b.foot_img[1] - a.foot_img[1]) / ((a.h + b.h) / 2.0)
                    if j > pc["kinematic_jump_box_heights"]:
                        out[tid].append(b.frame)
        return out

    def _v4_evaluate_crossings(self, groups: List[dict]) -> None:
        """
        THE TRACKER-PRESERVATION RULE, per member pair of every encounter group:

          court side  players on opposite halves before and after cannot cross the net:
                      sides consistent -> TRACKER_CONSISTENT; sides exchanged -> strong
          no evidence (no shirt / lower-body / ReID channel on all four sides)
                      -> PRESERVE the tracker, IDENTITY_UNCERTAIN (cannot prove != wrong)
          Delta >= -contradiction            -> PRESERVE (uncertain if Delta < margin)
          -strong < Delta < -contradiction   -> INVESTIGATE over the A-X-C window
          Delta <= -strong, >= N channels disagreeing, sustained N frames -> TRACKER_CONFLICT
          INVESTIGATE succeeds only on the same strong criterion over the long window;
          otherwise PRESERVE with IDENTITY_UNCERTAIN.

        A group with a TRACKER_CONFLICT pair is reassociated (2 members: SWAP if both
        survived, TAKEOVER if one did); with more members the target is not identifiable and
        the conflicting tracks become IDENTITY_CONFLICT. Every other group is preserved: no
        cut, the tracks keep their identity, and an uncertainty interval is recorded.
        """
        c4, sw = self.cfg["v4"], self.cfg["swap"]
        jumps = self._kinematic_jump_frames()
        side_on = self.cfg["court_geometry"] and self.cfg["association"]["court_weight"] > 0
        w_t = float(c4["tracker_continuity_weight"])
        weights = {"appearance": sw["appearance_weight"], "lower_body": sw["lower_body_weight"],
                   "pose": sw["pose_weight"], "motion": sw["motion_weight"],
                   "reid": sw["reid_weight"]}

        def bounds(g, tid):
            prev = max([h["f1"] for h in groups if h is not g and tid in h["tracks"]
                        and h["f1"] < g["f0"]] + [f - 1 for f in jumps.get(tid, ())
                                                  if f <= g["f0"]] or [-10 ** 9])
            nxt = min([h["f0"] for h in groups if h is not g and tid in h["tracks"]
                       and h["f0"] > g["f1"]] + [f for f in jumps.get(tid, ())
                                                 if f > g["f1"]] or [10 ** 9])
            return prev, nxt

        def windows(g, tid, span):
            prev, nxt = bounds(g, tid)
            shot = self._shot_of(g["f0"])
            b = [o for o in self.tracks[tid] if o.real and max(prev + 1, g["f0"] - span)
                 <= o.frame < g["f0"] and self._shot_of(o.frame) == shot]
            a = [o for o in self.tracks[tid] if o.real and g["f1"] < o.frame
                 <= min(nxt - 1, g["f1"] + span) and self._shot_of(o.frame) == shot]
            return b, a

        def hypothesis_scores(i, j, pb, pa):
            """component scores of CONTINUE and SWAP (the brief's per-candidate record)"""
            rows = {"continue": {"tracker_continuity": 1.0},
                    "swap": {"tracker_continuity": 0.0}}
            for ch in ("appearance", "pose", "reid") + LOWER_CHANNELS:
                own, cross = [], []
                for x, y in ((i, j), (j, i)):
                    if x not in pa:
                        continue
                    s1 = self._sim(ch, pb.get(x, {}).get(ch), pa[x].get(ch))
                    s2 = self._sim(ch, pb.get(y, {}).get(ch), pa[x].get(ch))
                    if s1 is not None and s2 is not None:
                        own.append(s1)
                        cross.append(s2)
                key = "lower_body" if ch in LOWER_CHANNELS else ch
                if own:
                    rows["continue"].setdefault(key, []).append(float(np.mean(own)))
                    rows["swap"].setdefault(key, []).append(float(np.mean(cross)))
            for h in rows.values():
                for k in list(h):
                    if isinstance(h[k], list):
                        h[k] = round(float(np.mean(h[k])), 4)
                num = w_t * h["tracker_continuity"] + sum(
                    weights.get(k, 0.0) * v for k, v in h.items() if k != "tracker_continuity")
                den = w_t + sum(weights.get(k, 0.0) for k in h if k != "tracker_continuity")
                h["total"] = round(num / den, 4) if den > 0 else None
            return rows

        def strong(per, a_obs, members):
            disagree = [c for c, v in per.items() if weights.get(c, 0) > 0 and
                        c != "motion" and v <= -c4["channel_contradiction_floor"]]
            sustained = all(len(a_obs[m]) >= c4["identity_switch_confirmation_frames"]
                            for m in members if m in a_obs)
            return len(disagree) >= c4["min_contradicting_channels"] and sustained, disagree

        self.v4_crossings = []
        for g in groups:
            B, A = list(g["tracks"]), [t for t in g["survivors"]]
            sh_b, sh_a, lg_b, lg_a = {}, {}, {}, {}
            for tid in B:
                sh_b[tid], a = windows(g, tid, c4["context_frames"])
                if tid in A:
                    sh_a[tid] = a
                lg_b[tid], a = windows(g, tid, c4["reassociation_window_frames"])
                if tid in A:
                    lg_a[tid] = a
            pb = {k: self._profile(v) for k, v in sh_b.items()}
            pa = {k: self._profile(v) for k, v in sh_a.items()}
            pairs = {}
            for i, j in itertools.combinations(B, 2):
                if i not in A and j not in A:
                    continue
                rec = {"pair": f"{i}-{j}", "evidence_frames": {
                    str(k): len(sh_a.get(k, [])) for k in (i, j)}}
                side_b = {k: self._court_side(sh_b[k]) for k in (i, j)}
                side_a = {k: self._court_side(sh_a[k]) for k in (i, j) if k in A}
                verdict = None
                if side_on and None not in side_b.values() and side_b[i] != side_b[j] \
                        and side_a and None not in side_a.values():
                    if all(side_a[k] == side_b[k] for k in side_a):
                        verdict, why = TRACKER_CONSISTENT, "COURT_SIDE_CONSISTENT"
                    elif all(side_a[k] == side_b[j if k == i else i] for k in side_a):
                        verdict, why = TRACKER_CONFLICT, "COURT_SIDE_EXCHANGED"
                delta, per = self._pair_delta(i, j, pb, pa, {})
                rec.update(delta=None if delta is None else round(delta, 4), channels=per,
                           hypotheses=hypothesis_scores(i, j, pb, pa))
                if verdict is None:
                    if delta is None:
                        verdict, why = TRACKER_CONSISTENT, "NO_MEASURABLE_EVIDENCE"
                        rec["uncertain"] = True
                    elif delta >= -c4["contradiction_threshold"]:
                        verdict, why = TRACKER_CONSISTENT, "EVIDENCE_AGREES"
                        rec["uncertain"] = delta < c4["ambiguity_margin"]
                    else:
                        ok, disagree = strong(per, sh_a, (i, j))
                        if delta <= -c4["strong_contradiction_threshold"] and ok:
                            verdict, why = TRACKER_CONFLICT, "STRONG_CONTRADICTION"
                            rec["disagreeing_channels"] = disagree
                        elif c4["temporal_reassociation"]:
                            # INVESTIGATE: the same test over the A-X-C window
                            lpb = {k: self._profile(v) for k, v in lg_b.items()}
                            lpa = {k: self._profile(v) for k, v in lg_a.items()}
                            ld, lper = self._pair_delta(i, j, lpb, lpa, {})
                            ok2, dis2 = strong(lper, lg_a, (i, j))
                            rec["investigation"] = {
                                "window_frames": c4["reassociation_window_frames"],
                                "delta": None if ld is None else round(ld, 4),
                                "channels": lper, "disagreeing_channels": dis2}
                            if ld is not None and ld <= -c4["strong_contradiction_threshold"] \
                                    and ok2:
                                verdict, why = TRACKER_CONFLICT, "CONTRADICTION_CONFIRMED_OVER_WINDOW"
                            else:
                                verdict, why = TRACKER_CONSISTENT, "CONTRADICTION_NOT_CONFIRMED"
                                rec["uncertain"] = True
                        else:
                            verdict, why = TRACKER_CONSISTENT, "CONTRADICTION_NOT_STRONG"
                            rec["uncertain"] = True
                rec.update(verdict=verdict, why=why)
                pairs[(i, j)] = rec
            conflict = [p for p, r in pairs.items() if r["verdict"] == TRACKER_CONFLICT]
            g["v4_pairs"] = {r["pair"]: r for r in pairs.values()}
            if not conflict:
                g["v4_decision"] = (V4_PRESERVED_UNCERTAIN
                                    if any(r.get("uncertain") for r in pairs.values())
                                    else V4_PRESERVED)
                g["cut_tracks"] = []
            elif len(B) == 2:
                g["v4_decision"] = (V4_REASSOCIATED_SWAP if len(A) == 2
                                    else V4_REASSOCIATED_TAKEOVER)
                g["cut_tracks"] = list(B)
            elif len(conflict) == 1 and all(
                    r["verdict"] == TRACKER_CONSISTENT for p, r in pairs.items()
                    if p != conflict[0] and set(p) & set(conflict[0])):
                # ONE conflicting pair whose members are each consistent with every other
                # member (typically teammates swapping beside an opponent across the net):
                # the exchange is confined to that pair, so its target is identifiable
                i, j = conflict[0]
                g["v4_decision"] = (V4_REASSOCIATED_SWAP if i in A and j in A
                                    else V4_REASSOCIATED_TAKEOVER)
                g["cut_tracks"] = [i, j]
            else:
                g["v4_decision"] = V4_CONFLICT_UNRESOLVED
                g["cut_tracks"] = sorted({k for p in conflict for k in p})
            # the uncertainty interval of a preserved crossing: the overlap plus the short
            # after-window, on every member whose pair stayed uncertain
            g["uncertain_tracks"] = sorted({k for p, r in pairs.items() if r.get("uncertain")
                                            for k in p} - set(g["cut_tracks"]))
            self.v4_crossings.append(g)

    def build_tracklets(self) -> List[Tracklet]:
        t0 = time.perf_counter()
        pc = self.cfg["purity"]
        out: List[Tracklet] = []
        dissolves = set(self.dissolves)
        self.v4_intervals: Dict[int, List[dict]] = defaultdict(list)
        if self._v4_logic:
            self.encounters = []
            if self.cfg["v4"]["tracker_consistency"]:
                groups = self._encounter_groups()
                self._v4_evaluate_crossings(groups)
                # ONLY reassociated / conflicting groups cut tracks; preserved ones annotate
                for g in groups:
                    if g["cut_tracks"]:
                        g["tracks"] = [t for t in g["tracks"] if t in g["cut_tracks"]]
                        g["survivors"] = [t for t in g["survivors"] if t in g["cut_tracks"]]
                        self.encounters.append(g)
                    for tid in g["uncertain_tracks"]:
                        self.v4_intervals[tid].append({
                            "start_frame": g["f0"],
                            "end_frame": g["f1"] + int(self.cfg["v4"]["context_frames"]),
                            "state": IDENTITY_UNCERTAIN, "group": g["id"],
                            "reason": "|".join(sorted({r["why"] for r in g["v4_pairs"].values()
                                                       if str(tid) in r["pair"].split("-")}))})
            else:
                self.v4_crossings = []
        else:
            self.encounters = (self._encounter_groups()
                               if self.version == "v3" and self.cfg["swap"]["enabled"] else [])
        enc_by_track: Dict[int, List[Tuple[int, int]]] = defaultdict(list)
        for g in self.encounters:
            for tid in g["tracks"]:
                # a track that died inside the overlap is cut at the overlap only; its last
                # frames there are not evidence (OCCLUDED-like), the rest is its own
                enc_by_track[tid].append((g["f0"], g["f1"] if tid in g["survivors"]
                                          else 10 ** 12))
        self.kinematic_jumps: List[Tuple[int, int]] = []
        # (frame, track) -> largest overlap with any other box on that frame
        by_frame: Dict[int, List[Tuple[int, tuple]]] = defaultdict(list)
        for tid, obs in self.tracks.items():
            for o in obs:
                by_frame[o.frame].append((tid, o.bbox))
        overlaps: Dict[Tuple[int, int], float] = {}
        for f, items in by_frame.items():
            for i, (ta, ba) in enumerate(items):
                overlaps[(f, ta)] = max([_coverage(ba, bb) for j, (_, bb) in enumerate(items)
                                         if j != i] or [0.0])
        for tid in sorted(self.tracks):
            obs = self.tracks[tid]
            cuts: List[Tuple[int, str]] = []          # (index where a new segment starts, why)
            for i in range(1, len(obs)):
                a, b = obs[i - 1], obs[i]
                if pc["split_on_shot_change"] and self._shot_of(a.frame) != self._shot_of(b.frame):
                    cuts.append((i, "SHOT_CHANGE"))
                    continue
                if pc["split_on_dissolve"] and any(a.frame < d <= b.frame for d in dissolves):
                    cuts.append((i, "DISSOLVE"))
                    continue
                if a.real and b.real and b.frame - a.frame <= 2:
                    jump_h = math.hypot(b.foot_img[0] - a.foot_img[0],
                                        b.foot_img[1] - a.foot_img[1]) / ((a.h + b.h) / 2.0)
                    court_jump = (math.hypot(b.court[0] - a.court[0], b.court[1] - a.court[1])
                                  if a.court is not None and b.court is not None else None)
                    if jump_h > pc["teleport_box_heights"] and (
                            court_jump is None or court_jump > pc["teleport_court_m"]):
                        cuts.append((i, "TELEPORT"))
                        continue
                if pc["kinematic_split"] and a.real and b.real and \
                        b.frame - a.frame <= pc["kinematic_max_gap_frames"]:
                    jump_h = math.hypot(b.foot_img[0] - a.foot_img[0],
                                        b.foot_img[1] - a.foot_img[1]) / ((a.h + b.h) / 2.0)
                    if jump_h > pc["kinematic_jump_box_heights"]:
                        cuts.append((i, "KINEMATIC_JUMP"))
                        self.kinematic_jumps.append((tid, b.frame))
            for f0, f1 in enc_by_track.get(tid, ()):
                i0 = next((i for i, o in enumerate(obs) if o.frame >= f0), None)
                i1 = next((i for i, o in enumerate(obs) if o.frame > f1), None)
                if i0 is not None and i0 > 0:
                    cuts.append((i0, "ENCOUNTER_OVERLAP"))
                if i1 is not None:
                    cuts.append((i1, "ENCOUNTER"))
            kin_frames = sorted(obs[i].frame for i, r in cuts if r == "KINEMATIC_JUMP")
            pieces = _cut(obs, cuts)
            if self.cfg["appearance"]:
                refined = []
                for seg, why in pieces:
                    for sub, why2 in self._appearance_split(seg):
                        refined.append((sub, why2 if why2 else why))
                pieces = refined
            if pc["occlusion_iou"] > 0:
                trimmed = []
                for seg, why in pieces:
                    trimmed.extend(self._trim_occluded(tid, seg, why, overlaps))
                pieces = trimmed
            for k, (seg, why) in enumerate(pieces):
                tr = Tracklet(tid, k, seg, why)
                tr.occluded_edge = why in ("OCCLUDED_HEAD", "OCCLUDED_TAIL")
                # positional continuity never crosses a kinematic jump inside one raw track
                tr.kin_epoch = bisect.bisect_right(kin_frames, tr.start)
                out.append(tr)
        out.sort(key=lambda t: (t.start, t.track_id, t.seg))
        self.tracklets = out
        for t in out:
            t.intervals = [iv for iv in self.v4_intervals.get(t.track_id, [])
                           if iv["start_frame"] <= t.end and iv["end_frame"] >= t.start]
        if self.encounters:
            self._tag_encounters(out)
        self.timing["purity_s"] += time.perf_counter() - t0
        return out

    def _trim_occluded(self, tid: int, seg: List[Obs], why: str, overlaps) -> list:
        """
        Split off the frames at the START and END of a segment where its box is buried in
        another person's box. A track that is born or dies inside an occlusion is exactly
        where a box drifts from one person onto another (episode_018: T3's last boxes sat on
        the near yellow player while it had followed a far red one), and those frames are
        not evidence for anybody. The core keeps its reason; the edges stay unassigned.
        """
        thr = self.cfg["purity"]["occlusion_iou"]
        n = len(seg)
        h = 0
        while h < n and overlaps.get((seg[h].frame, tid), 0.0) > thr:
            h += 1
        e = n
        while e > h and overlaps.get((seg[e - 1].frame, tid), 0.0) > thr:
            e -= 1
        if h == 0 and e == n:
            return [(seg, why)]
        out = []
        if h > 0:
            out.append((seg[:h], "OCCLUDED_HEAD"))
        if e > h:
            out.append((seg[h:e], why))
        if e < n:
            out.append((seg[e:], "OCCLUDED_TAIL"))
        return out

    def _appearance_split(self, obs: List[Obs], depth: int = 0):
        """Recursive change-point split on windowed mean embeddings."""
        pc = self.cfg["purity"]
        samples = [(i, o.app) for i, o in enumerate(obs) if o.app is not None]
        stride = max(1, int(round(self.cfg["appearance_encoder"]["stride_seconds"] * self.fps)))
        m = max(2, int(round(pc["appearance_window_seconds"] * self.fps / stride)))
        min_len = pc["min_segment_seconds"] * self.fps
        if len(samples) < 2 * m or depth > 6:
            return [(obs, None)]
        best, best_k = None, None
        for k in range(m, len(samples) - m + 1):
            a = _mean_unit([e for _, e in samples[k - m:k]])
            b = _mean_unit([e for _, e in samples[k:k + m]])
            s = _cos01(a, b)
            if s is not None and (best is None or s < best):
                best, best_k = s, k
        if best is None or best >= pc["appearance_split_similarity"]:
            return [(obs, None)]
        cut_at = samples[best_k][0]
        left, right = obs[:cut_at], obs[cut_at:]
        if (left[-1].frame - left[0].frame) < min_len or \
                (right[-1].frame - right[0].frame) < min_len:
            return [(obs, None)]
        # the first piece of the right half starts AT this change point; deeper pieces
        # already carry their own reason from the recursion
        right_parts = self._appearance_split(right, depth + 1)
        right_parts = [(seg, why if why else "APPEARANCE_CHANGE") if j == 0 else (seg, why)
                       for j, (seg, why) in enumerate(right_parts)]
        return self._appearance_split(left, depth + 1) + right_parts

    # ------------------------------------------------------------------ candidates
    def classify(self, t: Tracklet) -> str:
        cc = self.cfg["candidate"]
        real = t.real_obs
        dur = (t.end - t.start + 1) / self.fps
        court_obs = [o for o in real if o.court is not None]
        m = cc["court_margin_m"]
        inside = [o for o in court_obs if -m <= o.court[0] <= COURT_W + m
                  and -m <= o.court[1] <= COURT_L + m]
        votes = Counter(o.is_player for o in t.obs)
        decided = votes[True] + votes[False]
        false_frac = votes[False] / decided if decided else 0.0
        in_frac = len(inside) / len(court_obs) if court_obs else None
        confs = [o.conf for o in real if o.conf is not None]
        poses = [o.pose_q for o in t.obs if o.pose_q is not None]
        speeds = []
        for a, b in zip(court_obs, court_obs[1:]):
            dt = b.t - a.t
            if 0 < dt <= 0.2:
                speeds.append(math.hypot(b.court[0] - a.court[0], b.court[1] - a.court[1]) / dt)
        t.features = {
            "duration_seconds": round(dur, 3), "observations": len(t.obs),
            "valid_observations": len(real), "court_observations": len(court_obs),
            "in_court_fraction": None if in_frac is None else round(in_frac, 3),
            "mean_detection_confidence": round(float(np.mean(confs)), 4) if confs else None,
            "is_player_votes": {"true": votes[True], "false": votes[False],
                                "unknown": votes[None]},
            "foot_from_pose_fraction": round(sum(o.foot_source == "POSE_ANKLES"
                                                 for o in t.obs) / len(t.obs), 3),
            "pose_available_fraction": round(len(poses) / len(t.obs), 3),
            "mean_pose_quality": round(float(np.mean(poses)), 4) if poses else None,
            "implausible_speed_fraction": (round(sum(s > self.cfg["stitching"]["max_speed_mps"]
                                                     for s in speeds) / len(speeds), 3)
                                           if speeds else None),
            "court_position_std_m": (round(float(np.mean(np.std(
                np.array([o.court for o in court_obs]), axis=0))), 3)
                if len(court_obs) >= 2 else None),
            "track_stability": round(len(real) / len(t.obs), 3),
            "split_reason": t.split_reason,
        }
        if decided and false_frac >= cc["off_court_is_player_false_fraction"]:
            return OFF_COURT_PERSON
        if in_frac is not None and len(court_obs) >= cc["min_valid_observations"] \
                and in_frac < cc["min_in_court_fraction"]:
            return OFF_COURT_PERSON
        if not self.cfg["court_geometry"]:
            in_frac = 1.0 if in_frac is None else in_frac
        elif not court_obs and votes[True] == 0:
            return UNCERTAIN
        enough = len(real) >= cc["confirm_valid_observations"] and \
            dur >= cc["confirm_duration_seconds"]
        if enough and (in_frac is None or in_frac >= cc["min_in_court_fraction"]):
            return CONFIRMED_PLAYER
        if len(real) >= cc["min_valid_observations"] and dur >= cc["min_duration_seconds"]:
            return PLAYER_CANDIDATE
        return TRACK_CANDIDATE

    # ------------------------------------------------------------------ endpoints
    def _window(self, t: Tracklet, at_end: bool) -> List[Obs]:
        w = self.cfg["stitching"]["endpoint_window_seconds"] * self.fps
        real = t.real_obs or t.obs
        if at_end:
            edge = real[-1].frame
            return [o for o in real if edge - o.frame <= w]
        edge = real[0].frame
        return [o for o in real if o.frame - edge <= w]

    def _endpoint(self, t: Tracklet, at_end: bool) -> dict:
        win = self._window(t, at_end)
        court = [o.court for o in win if o.court is not None]
        img = [(o.foot_img[0], o.foot_img[1]) for o in win]
        hs = [o.h for o in win]
        out = {"frame": (win[-1] if at_end else win[0]).frame,
               "t": (win[-1] if at_end else win[0]).t,
               "shot": self._shot_of((win[-1] if at_end else win[0]).frame),
               "court": tuple(np.median(np.array(court), axis=0)) if court else None,
               "img": tuple(np.median(np.array(img), axis=0)),
               "h": float(np.median(hs)), "v_court": None, "v_img": None}
        cw = [o for o in win if o.court is not None]
        if len(cw) >= 2 and cw[-1].t > cw[0].t:
            v = (np.array(cw[-1].court) - np.array(cw[0].court)) / (cw[-1].t - cw[0].t)
            sp = float(np.linalg.norm(v))
            vmax = self.cfg["stitching"]["max_speed_mps"]
            out["v_court"] = tuple(v * (vmax / sp)) if sp > vmax else tuple(v)
        if len(win) >= 2 and win[-1].t > win[0].t:
            v = (np.array(img[-1]) - np.array(img[0])) / (win[-1].t - win[0].t)
            out["v_img"] = tuple(v / out["h"])
        return out

    # ------------------------------------------------------------------ scoring
    def associate(self, t: Tracklet, identities: Sequence[Identity]) -> List[dict]:
        """Score `t` against every COMPATIBLE identity. One dict per candidate."""
        sc = self.cfg["stitching"]
        out = []
        start = self._endpoint(t, at_end=False)
        for ident in identities:
            last = ident.last
            if ident.player_id in self._busy:
                # its track is inside an encounter whose continue/swap decision is still open:
                # nobody else may take the identity before that is decided
                out.append({"player_id": ident.player_id, "feasible": False,
                            "reason": "IDENTITY_IN_OPEN_ENCOUNTER", "gap_seconds": None})
                continue
            # Alive at the same time means two people. An identity's tracklets are disjoint
            # in time by construction, so its LAST one is the only one that can overlap a
            # tracklet starting now; a few frames of handover are tolerated because the
            # tracker births a new id while the old one is still coasting.
            if last.last_real - t.first_real >= sc["max_overlap_frames"]:
                continue
            if _overlap(last, t) > sc["max_overlap_frames"]:
                continue
            end = self._endpoint(last, at_end=True)
            gap_s = max(0.0, (start["frame"] - end["frame"]) / self.fps)
            # Positional continuity is meaningful for `max_gap_seconds`. Beyond it only an
            # appearance re-identification may link, for at most `max_reid_gap_seconds` and
            # at the long-gap confidence: never indefinitely.
            limit = (sc["max_reid_gap_seconds"] if self.cfg["appearance"]
                     else sc["max_gap_seconds"])
            if gap_s > limit:
                continue
            comp, why = self._components(ident, last, end, t, start, gap_s)
            # A provisional identity may never be RE-IDENTIFIED INTO (that is how duplicates
            # breed) - but it still COMPETES: if the new tracklet looks as much like a
            # provisional teammate as like the anchor, the margin must see that. Excluding it
            # outright left the anchor unopposed and merged two teammates in one kit
            # (P7 on the reproduction video: the light-blue partner + SHETTY).
            target_allowed = not (comp is not None and comp.get("_regime") == "REID"
                                  and ident.kind != ANCHOR)
            if not target_allowed:
                why = "PROVISIONAL_COMPETITOR_ONLY"
            if comp is None:
                out.append({"player_id": ident.player_id, "feasible": False,
                            "reason": why, "gap_seconds": round(gap_s, 3)})
                continue
            score, used = self._combine(comp, t, last)
            out.append({"player_id": ident.player_id, "feasible": True, "score": score,
                        "components": comp, "weights_used": used,
                        "gap_seconds": round(gap_s, 3), "reason": why,
                        "regime": comp.get("_regime"), "target_allowed": target_allowed,
                        "cross_scene": end["shot"] != start["shot"] or
                        any(end["frame"] < d <= start["frame"] for d in self.dissolves)})
        out.sort(key=lambda c: -(c.get("score") or -1.0))
        return out

    def _components(self, ident, last, end, t, start, gap_s):
        sc = self.cfg["stitching"]
        comp: Dict[str, Optional[float]] = {c: None for c in COMPONENTS}
        # A kinematic jump inside one raw track means the box landed on somebody else: the
        # position on either side of it is not continuity evidence (T35 on the reproduction
        # video oscillated between two players and v1 joined both halves geometrically).
        kin_break = last.track_id == t.track_id and last.kin_epoch != t.kin_epoch
        same_scene = end["shot"] == start["shot"] and not any(
            end["frame"] < d <= start["frame"] for d in self.dissolves) and \
            gap_s <= sc["max_gap_seconds"] and not kin_break
        # `motion_space: image` keeps court geometry out of association entirely (the
        # motion-only ablation); `auto` uses the court plane wherever both ends have it.
        # ACROSS A SCENE CHANGE (camera cut, dissolve, or an edit cut found in the pixels)
        # position is NOT continuity evidence: footage resumes at the start of the next rally
        # with every player repositioned, so "near where P1 was" means nothing. Only
        # appearance and pose may link across one, under the same ambiguity margin.
        court_assoc = (same_scene and self.cfg["court_geometry"]
                       and sc["motion_space"] != "image"
                       and end["court"] is not None and start["court"] is not None)
        # ---- court (+ physical feasibility gate)
        if court_assoc:
            d = math.dist(end["court"], start["court"])
            if d > sc["max_speed_mps"] * gap_s + sc["position_slack_m"]:
                return None, "PHYSICALLY_INFEASIBLE_COURT_DISTANCE"
            comp["court"] = math.exp(-d / (sc["court_sigma_m"] + sc["court_sigma_per_second"]
                                          * gap_s))
            side_end = end["court"][1] >= NET_Y
            side_start = start["court"][1] >= NET_Y
            if side_end == side_start:
                comp["history"] = 1.0
            else:
                comp["history"] = 0.5 if gap_s >= sc["change_of_ends_min_seconds"] else 0.0
        # ---- motion
        if self.cfg["motion"]:
            horizon = min(gap_s, sc["motion_horizon_seconds"])
            if court_assoc:
                v = end["v_court"] or (0.0, 0.0)
                pred = (end["court"][0] + v[0] * horizon, end["court"][1] + v[1] * horizon)
                d = math.dist(pred, start["court"])
                comp["motion"] = math.exp(-d / (sc["motion_sigma_m"] +
                                                sc["motion_sigma_per_second"] * gap_s))
            elif same_scene:
                h = (end["h"] + start["h"]) / 2.0
                v = end["v_img"] or (0.0, 0.0)
                pred = (end["img"][0] / h + v[0] * horizon, end["img"][1] / h + v[1] * horizon)
                d = math.dist(pred, (start["img"][0] / h, start["img"][1] / h))
                if d > sc["image_slack_heights"] + 3.0 * gap_s:
                    return None, "PHYSICALLY_INFEASIBLE_IMAGE_DISTANCE"
                scale = math.exp(-abs(math.log(max(start["h"], 1) / max(end["h"], 1))) / 0.3)
                comp["motion"] = scale * math.exp(
                    -d / (sc["image_sigma_heights"] + sc["image_sigma_heights_per_second"]
                          * gap_s))
        # ---- temporal: a feasibility window with a flat interior (the frozen corpus showed
        # gap length is anti-predictive of identity, AUC 0.244 - see identity-layer notes).
        comp["temporal"] = 1.0 if gap_s <= sc["max_reid_gap_seconds"] else 0.0
        # ---- pose
        if self.cfg["pose"]:
            a, qa = self._pose_profile(ident)
            b, qb = self._tracklet_pose(t)
            if a is not None and b is not None:
                d = float(np.mean(np.abs(a - b)))
                comp["pose"] = math.exp(-d / self.cfg["pose_evidence"]["tau"])
                comp["_pose_quality"] = min(qa, qb)
        # ---- appearance
        if self.cfg["appearance"]:
            s = self._appearance_similarity(ident, t)
            if s is not None:
                ac = self.cfg["appearance_encoder"]
                comp["_appearance_raw"] = s
                comp["appearance"] = float(np.clip((s - ac["similarity_low"]) /
                                                   (ac["similarity_high"] - ac["similarity_low"]),
                                                   0.0, 1.0))
        comp["ocr"] = None      # no jersey OCR wired: badminton kit is mostly unnumbered
        # ---- lower body (shorts / shins+socks / shoes): measured; its weight is configured
        if self.cfg["lower_body"]:
            s = self._lower_similarity(ident, t)
            if s is not None:
                ac = self.cfg["appearance_encoder"]
                comp["_lower_raw"] = s
                comp["lower_body"] = float(np.clip((s - ac["similarity_low"]) /
                                                   (ac["similarity_high"] - ac["similarity_low"]),
                                                   0.0, 1.0))
        # ---- tracklet continuity: the tracker's own link, where one exists
        if last.track_id == t.track_id:
            comp["tracklet"] = 0.0 if kin_break else 1.0
        # ---- learned ReID: only when a provider produced embeddings (none is approved)
        if self.cfg["reid"]:
            s = self._reid_similarity(ident, t)
            if s is not None:
                comp["reid"] = s
        if not same_scene and self.cfg["decision"]["cross_scene_requires_appearance"]:
            if comp["appearance"] is None:
                return None, "CROSS_SCENE_WITHOUT_APPEARANCE"
            if comp.get("_appearance_raw", 0.0) < self.cfg["decision"]["min_cross_scene_appearance"]:
                return None, "CROSS_SCENE_APPEARANCE_MISMATCH"
        if all(comp[c] is None for c in ("court", "motion", "pose", "appearance", "lower_body",
                                         "reid")):
            return None, "NO_IDENTITY_EVIDENCE"
        # THE EVIDENCE HIERARCHY. Where position is continuous (same scene, short gap) the
        # decision is GEOMETRIC and appearance only vetoes (conflict / drift): teammates in one
        # kit score alike on appearance, and averaging that in only compresses the geometric
        # margin that actually separates them. Where position is not continuous the decision
        # is a RE-IDENTIFICATION on appearance (+ pose), under the same margin.
        comp["_regime"] = ("GEOMETRIC" if comp["court"] is not None or comp["motion"] is not None
                           else "REID")
        return comp, "SCORED"

    def _combine(self, comp, t, last):
        a = self.cfg["association"]
        weights = {"court": a["court_weight"], "motion": a["motion_weight"],
                   "temporal": a["temporal_weight"], "pose": a["pose_weight"],
                   "appearance": a["appearance_weight"], "history": a["history_weight"],
                   "ocr": a["ocr_weight"], "lower_body": a["lower_body_weight"],
                   "tracklet": a["tracklet_weight"], "reid": a["reid_weight"]}
        if comp.get("_pose_quality") is not None:
            weights["pose"] *= comp["_pose_quality"]
        if comp.get("_regime") == "GEOMETRIC":
            weights["appearance"] = 0.0         # veto-only here; see _components
            weights["lower_body"] = 0.0
            weights["reid"] = 0.0
        num = den = 0.0
        used = {}
        for c in COMPONENTS:
            v = comp.get(c)
            w = weights[c]
            if v is None or w <= 0:
                continue
            num += w * v
            den += w
            used[c] = round(w, 4)
        return (round(num / den, 4) if den > 0 else None), used

    def _pose_profile(self, ident: Identity):
        if not ident.pose_vecs:
            return None, None
        vs = np.stack([v for v, _ in ident.pose_vecs])
        return np.median(vs, axis=0), float(np.mean([q for _, q in ident.pose_vecs]))

    def _tracklet_pose(self, t: Tracklet):
        if t.pose_agg is None:
            vs = [(o.pose_vec, o.pose_q) for o in t.obs if o.pose_vec is not None]
            if len(vs) >= self.cfg["pose_evidence"]["min_frames"]:
                t.pose_agg = np.median(np.stack([v for v, _ in vs]), axis=0)
                t.pose_q = float(np.mean([q for _, q in vs]))
        return t.pose_agg, t.pose_q

    def _tracklet_app(self, t: Tracklet, at: str = "all"):
        es = [o.app for o in t.obs if o.app is not None]
        if not es:
            return None
        k = 8
        if at == "start":
            es = es[:k]
        elif at == "end":
            es = es[-k:]
        return _mean_unit(es)

    def _appearance_similarity(self, ident: Identity, t: Tracklet) -> Optional[float]:
        e = self._tracklet_app(t, "start")
        if e is None:
            return None
        refs = list(ident.gallery)
        last = self._tracklet_app(ident.last, "end")
        if last is not None:
            refs.append(last)
        sims = [_cos01(e, g) for g in refs]
        sims = [s for s in sims if s is not None]
        return max(sims) if sims else None

    def _tracklet_low(self, t: Tracklet, at: str = "all", obs: Optional[List[Obs]] = None
                      ) -> Dict[str, np.ndarray]:
        """Per lower-body channel, the mean unit embedding; a channel with fewer than
        `swap.min_samples` crops is UNAVAILABLE (absent), never zero."""
        need = int(self.cfg["swap"]["min_samples"])
        src = obs if obs is not None else t.obs
        out = {}
        for ch in LOWER_CHANNELS:
            es = [o.low[ch] for o in src if o.low and o.low.get(ch) is not None]
            if at == "start":
                es = es[:8]
            elif at == "end":
                es = es[-8:]
            if len(es) >= need:
                out[ch] = _mean_unit(es)
        return out

    def _lower_similarity(self, ident: Identity, t: Tracklet) -> Optional[float]:
        e = self._tracklet_low(t, "start")
        if not e:
            return None
        refs = {ch: list(ident.lower_gallery.get(ch, [])) for ch in LOWER_CHANNELS}
        last = self._tracklet_low(ident.last, "end")
        for ch, v in last.items():
            refs[ch].append(v)
        sims = []
        for ch, v in e.items():
            s = [_cos01(v, g) for g in refs.get(ch, [])]
            s = [x for x in s if x is not None]
            if s:
                sims.append(max(s))
        return float(np.mean(sims)) if sims else None

    def _reid_similarity(self, ident: Identity, t: Tracklet) -> Optional[float]:
        es = [o.reid for o in t.obs if o.reid is not None][:8]
        if not es or not ident.reid_gallery:
            return None
        e = _mean_unit(es)
        s = [_cos01(e, g) for g in ident.reid_gallery]
        s = [x for x in s if x is not None]
        return max(s) if s else None

    # ------------------------------------------------------------------ stitching
    def stitch(self) -> None:
        t0 = time.perf_counter()
        sc, dc = self.cfg["stitching"], self.cfg["decision"]
        for t in self.tracklets:
            t.cls = self.classify(t)
        # A birth batch holds tracklets that are born together AND alive together - they
        # compete for identities one-to-one. Two pieces of ONE track split at a cut are born
        # a few frames apart but never coexist; batching them made the 2-frame piece win the
        # identity and pushed the 13-second piece after it into a provisional one (video5).
        batches: List[List[Tracklet]] = []
        for t in self.tracklets:
            if batches and t.start - batches[-1][0].start <= sc["birth_window_frames"] \
                    and t.first_real <= min(x.last_real for x in batches[-1]):
                batches[-1].append(t)
            else:
                batches.append([t])
        groups = {g["id"]: g for g in self.encounters}
        for batch in batches:
            def during(t):
                return t.encounter is not None and t.encounter[1] == "during"
            live = [t for t in batch if t.cls != OFF_COURT_PERSON and not t.occluded_edge
                    and not during(t)]
            for t in batch:
                if t.cls == OFF_COURT_PERSON:
                    t.state, t.method, t.reason = OFF_COURT, M_UNASSIGNED, "OFF_COURT_PERSON"
                elif t.occluded_edge:
                    t.state, t.method = IDENTITY_UNCERTAIN, M_UNASSIGNED
                    t.reason = "OCCLUDED_EDGE_NOT_EVIDENCE"
                elif during(t):
                    # overlapping boxes are not evidence of who is who; a CONTINUE decision
                    # hands these frames to the continuing identity afterwards
                    t.state, t.method = IDENTITY_UNCERTAIN, M_UNASSIGNED
                    t.reason = "ENCOUNTER_OVERLAP_NOT_EVIDENCE"
            # encounter after-pieces are decided JOINTLY, before anything else in the batch
            for t in batch:
                if t.encounter is not None and t.encounter[1] == "after":
                    g = groups[t.encounter[0]]
                    if not g.get("resolved"):
                        self._resolve_encounter(g)
            live = [t for t in live if not t.encounter_decision or
                    not t.encounter_decision.get("handled")]
            self._busy = {g["before"][tid].player_id for g in self.encounters
                          if not g.get("resolved") and g["f0"] <= batch[0].start
                          and g.get("resolve_by") is not None
                          and batch[0].start <= g["resolve_by"]
                          for tid in g.get("before", {})
                          if g["before"][tid].player_id is not None}
            if not live:
                continue
            cands = {t.id: self.associate(t, self.identities) for t in live}
            for t in live:
                t.candidates = [_public_candidate(c) for c in cands[t.id][:4]]
            # one-to-one inside the birth batch: best total score among confident pairs
            pairs = self._assign_batch(live, cands)
            for t in live:
                feas = _decision_pool(cands[t.id])          # every competitor
                targets = [c for c in feas if c.get("target_allowed", True)]
                best = targets[0] if targets else None
                gap = best["gap_seconds"] if best else 0.0
                thr = dc["min_identity_confidence"] + (
                    dc["long_gap_extra_confidence"] if gap > dc["long_gap_seconds"] else 0.0)
                chosen = pairs.get(t.id)
                if chosen is not None:
                    c = next(x for x in feas if x["player_id"] == chosen)
                    conflict = self._conflict(c)
                    margin_ok = (c["score"] - max([x["score"] for x in feas
                                                   if x["player_id"] != chosen] or [0.0])
                                 >= dc["ambiguity_margin"])
                    # ...and from the identity's side: two tracklets born together (teammates
                    # reappearing after a cut in one kit) that fit the SAME identity about
                    # equally. The one-to-one solver must pick one; the evidence does not.
                    rivals = [x["score"] for t2 in live if t2 is not t
                              for x in _decision_pool(cands[t2.id])
                              if x["player_id"] == chosen and x.get("target_allowed", True)]
                    if rivals and c["score"] - max(rivals) < dc["ambiguity_margin"]:
                        margin_ok = False
                    if conflict:
                        # the geometry says "P_k" and another channel says "not P_k": most
                        # likely a different person, so a long tracklet founds its own
                        # identity (flagged), a short one stays unassigned
                        self._unsafe(t, IDENTITY_CONFLICT, f"CONFLICT:{conflict}", feas)
                    elif not margin_ok:
                        # two existing players fit about equally (typically teammates in one
                        # kit after an edit cut). Founding a THIRD identity would only add a
                        # duplicate that competes at every later decision, so: unassigned,
                        # with the players it could be.
                        self._unsafe(t, IDENTITY_UNCERTAIN, "AMBIGUOUS_MARGIN", feas)
                    elif self._v4_logic and t.cls == TRACK_CANDIDATE and \
                            not self.cfg["v4"]["short_track_existing_player_attach"]:
                        t.state, t.method = NEW_TRACK_CANDIDATE, M_UNASSIGNED
                        t.reason = "SHORT_TRACKLET_ATTACHMENT_DISABLED"
                    else:
                        self._join(t, chosen, c)
                    continue
                if best is not None and best["score"] >= thr:
                    # confident, but the one-to-one assignment gave the identity to a
                    # sibling in the same birth batch: never two live tracks on one player
                    self._unsafe(t, IDENTITY_UNCERTAIN, "LOST_ONE_TO_ONE_ASSIGNMENT", feas)
                    continue
                if best is not None and best["score"] >= thr - dc["ambiguity_margin"]:
                    self._unsafe(t, IDENTITY_UNCERTAIN, "BELOW_THRESHOLD_NEAR_MISS", feas)
                    continue
                if feas and feas[0]["score"] >= thr - dc["ambiguity_margin"]:
                    # it looks like a provisional (unconfirmed) identity: not a new person,
                    # and not safely anyone in particular
                    self._unsafe(t, IDENTITY_UNCERTAIN, "RESEMBLES_PROVISIONAL_IDENTITY", feas)
                    continue
                if t.cls in (CONFIRMED_PLAYER, PLAYER_CANDIDATE):
                    self._found(t, "NO_COMPATIBLE_IDENTITY" if not feas else "NO_CANDIDATE_ABOVE_THRESHOLD")
                else:
                    t.state, t.method = NEW_TRACK_CANDIDATE, M_UNASSIGNED
                    t.reason = ("UNCERTAIN_NO_COURT_EVIDENCE" if t.cls == UNCERTAIN
                                else "INSUFFICIENT_EVIDENCE_FOR_A_NEW_PLAYER")
        for g in self.encounters:
            if not g.get("resolved"):          # defensive: never leave a group open
                g["resolved"], g["decision"] = True, "AFTER_PIECE_NOT_REACHED"
        self._busy = set()
        self.timing["associate_s"] += time.perf_counter() - t0

    # ------------------------------------------------------------------ encounter decisions
    def _window_obs(self, t: Tracklet, at_end: bool, seconds: float) -> List[Obs]:
        real = t.real_obs
        if not real:
            return []
        w = seconds * self.fps
        if at_end:
            edge = real[-1].frame
            return [o for o in real if edge - o.frame <= w]
        edge = real[0].frame
        return [o for o in real if o.frame - edge <= w]

    def _profile(self, obs: List[Obs]) -> Dict[str, Any]:
        """Per-channel aggregate of a window; a channel without enough samples is absent."""
        need = int(self.cfg["swap"]["min_samples"])
        out: Dict[str, Any] = {}
        if self.cfg["appearance"]:
            es = [o.app for o in obs if o.app is not None]
            if len(es) >= need:
                out["appearance"] = _mean_unit(es)
        if self.cfg["lower_body"]:
            for ch in LOWER_CHANNELS:
                es = [o.low[ch] for o in obs if o.low and o.low.get(ch) is not None]
                if len(es) >= need:
                    out[ch] = _mean_unit(es)
        if self.cfg["pose"]:
            vs = [o.pose_vec for o in obs if o.pose_vec is not None]
            if len(vs) >= self.cfg["pose_evidence"]["min_frames"]:
                out["pose"] = np.median(np.stack(vs), axis=0)
        if self.cfg["reid"]:
            es = [o.reid for o in obs if o.reid is not None]
            if len(es) >= need:
                out["reid"] = _mean_unit(es)
        return out

    def _history_profile(self, ident: Identity, t_query: float) -> Dict[str, Any]:
        """The identity's trusted history, each sample weighted by its association confidence
        and `exp(-identity_history_decay * |age|)` - recent, confident evidence counts most."""
        dec = float(self.cfg["temporal"]["identity_history_decay"])
        acc: Dict[str, List[Tuple[float, np.ndarray]]] = defaultdict(list)
        for h in ident.history:
            w = float(h["conf"]) * math.exp(-dec * abs(t_query - h["t"]))
            for ch, v in h["emb"].items():
                acc[ch].append((w, v))
        out = {}
        for ch, items in acc.items():
            W = sum(w for w, _ in items)
            if W <= 0:
                continue
            m = sum(w * v for w, v in items) / W
            if ch == "pose":
                out[ch] = m
            else:
                n = float(np.linalg.norm(m))
                out[ch] = m / n if n > 1e-9 else m
        return out

    def _sim(self, ch: str, a, b) -> Optional[float]:
        if a is None or b is None:
            return None
        if ch == "pose":
            return math.exp(-float(np.mean(np.abs(a - b))) / self.cfg["pose_evidence"]["tau"])
        return _cos01(a, b)

    def _image_motion(self, b_obs: List[Obs], a_obs: List[Obs]) -> Optional[float]:
        """How well the before-window's image trajectory predicts where the after-window
        starts (box heights; the court plane is not used - see purity.kinematic_split)."""
        if len(b_obs) < 2 or not a_obs:
            return None
        sc = self.cfg["stitching"]
        tail, head = b_obs[-3:], a_obs[:3]
        h = float(np.median([o.h for o in tail + head]))
        p_end = np.median(np.array([o.foot_img for o in tail]), axis=0) / h
        dt = b_obs[-1].t - b_obs[0].t
        v = ((np.array(b_obs[-1].foot_img) - np.array(b_obs[0].foot_img)) / h / dt
             if dt > 0 else np.zeros(2))
        gap = max(0.0, a_obs[0].t - b_obs[-1].t)
        pred = p_end + v * min(gap, sc["motion_horizon_seconds"])
        p_start = np.median(np.array([o.foot_img for o in head]), axis=0) / h
        d = float(np.linalg.norm(pred - p_start))
        return math.exp(-d / (sc["image_sigma_heights"] + sc["image_sigma_heights_per_second"]
                              * gap))

    def _court_side(self, obs: List[Obs]) -> Optional[str]:
        ys = [o.court[1] for o in obs if o.court is not None]
        if len(ys) < 3:
            return None
        y = float(np.median(ys))
        if abs(y - NET_Y) < self.cfg["swap"]["court_side_min_distance_m"]:
            return None
        return "near" if y >= NET_Y else "far"

    def _pair_delta(self, i, j, prof_b, prof_a, mot) -> Tuple[Optional[float], dict]:
        """
        Continue-minus-swap evidence for the pair {i, j}, per channel and combined.

        Single-sided term for a survivor i: s(before_i, after_i) - s(before_j, after_i). When
        both survived the two terms are summed (the full 2x2 joint hypothesis test); when only
        one did, its term is doubled so both cases share one scale and one threshold.
        """
        sw = self.cfg["swap"]
        weights = {"appearance": sw["appearance_weight"], "lower_body": sw["lower_body_weight"],
                   "pose": sw["pose_weight"], "motion": sw["motion_weight"],
                   "reid": sw["reid_weight"]}
        per: Dict[str, float] = {}

        def terms(ch):
            out = []
            for x, y in ((i, j), (j, i)):
                if x not in prof_a:
                    continue
                if ch == "motion":
                    s_own, s_other = mot.get((x, x)), mot.get((y, x))
                else:
                    s_own = self._sim(ch, prof_b.get(x, {}).get(ch), prof_a[x].get(ch))
                    s_other = self._sim(ch, prof_b.get(y, {}).get(ch), prof_a[x].get(ch))
                if s_own is not None and s_other is not None:
                    out.append(s_own - s_other)
            return out
        for ch in ("appearance", "pose", "motion", "reid"):
            if ch == "motion" and not self.cfg["motion"]:
                continue
            ts = terms(ch)
            if ts:
                per[ch] = 2.0 * float(np.mean(ts))
        lows = [2.0 * float(np.mean(terms(ch))) for ch in LOWER_CHANNELS if terms(ch)]
        if lows:
            per["lower_body"] = float(np.mean(lows))
        rounded = {k: round(v, 4) for k, v in per.items()}
        if sw["require_appearance_channel"] and not any(
                c in per and weights[c] > 0 for c in ("appearance", "lower_body", "reid")):
            return None, rounded
        num = sum(weights[c] * v for c, v in per.items() if weights[c] > 0)
        den = sum(weights[c] for c in per if weights[c] > 0)
        return (num / den if den > 0 else None), rounded

    def _resolve_encounter(self, g: dict) -> None:
        """
        THE TEAMMATE-SWAP HYPOTHESIS TEST. The before-chains of an encounter carry identities;
        the after-pieces must be assigned to them jointly. Per pair of members:

          side       players on opposite halves before and after cannot cross the net, so the
                     court side decides when all four windows sit clearly on a side
          evidence   Delta = continue - swap over appearance, lower body, pose, image motion
          CONTINUE   Delta >= swap.continue_threshold
          SWAP       Delta <= swap.swap_threshold with identity_switch_confirmation_frames of
                     sustained evidence after the encounter (one noisy frame never switches)
          otherwise  RECOVERY: the same test over identity_recovery_window seconds after the
                     encounter against each identity's trusted HISTORY, accepted only beyond
                     temporal.ambiguity_margin; else UNRESOLVED - the after-pieces get no
                     player id (IDENTITY_UNCERTAIN with the players they could be)
        """
        if self._v4_logic:
            return self._apply_v4_reassociation(g)
        g["resolved"] = True
        sw, tc = self.cfg["swap"], self.cfg["temporal"]
        B = [tid for tid in g["tracks"] if tid in g.get("before", {})]
        A = [tid for tid in g.get("survivors", []) if tid in g.get("after", {}) and tid in B]
        ids = {tid: g["before"][tid].player_id for tid in B}
        g["identities_before"] = {str(k): v for k, v in ids.items()}
        if not A or len(B) < 2 or not any(ids.values()):
            g["decision"] = ENC_NO_PRIOR_IDENTITY
            return
        ctx = sw["context_seconds"]
        b_obs = {tid: [o for o in self._window_obs(g["before"][tid], True, ctx)
                       if o.frame < g["f0"]] for tid in B}
        a_obs = {tid: self._window_obs(g["after"][tid], False, ctx) for tid in A}
        prof_b = {tid: self._profile(v) for tid, v in b_obs.items()}
        prof_a = {tid: self._profile(v) for tid, v in a_obs.items()}
        # A SCENE TRANSITION, not a crossing: every survivor's own shirt changed across the
        # overlap (an undetected cross-dissolve between two matches - E11 on the dev clip,
        # pink kits to light-blue kits). Tracker continuity says nothing there; the
        # after-pieces are new tracklets for ordinary association.
        own = [self._sim("appearance", prof_b[k].get("appearance"), prof_a[k].get("appearance"))
               for k in A]
        own = [s for s in own if s is not None]
        if own and len(own) == len(A) and \
                max(own) < self.cfg["purity"]["appearance_split_similarity"]:
            g["decision"] = "SCENE_TRANSITION"
            g["own_appearance"] = [round(s, 4) for s in own]
            return
        mot = {}
        if self.cfg["motion"]:
            for x in A:
                for y in B:
                    mot[(y, x)] = self._image_motion(b_obs[y], a_obs[x])
        results = {}
        failing = []
        for i, j in itertools.combinations(B, 2):
            if i not in A and j not in A:
                continue
            side_b = {k: self._court_side(b_obs[k]) for k in (i, j)}
            side_a = {k: self._court_side(a_obs[k]) for k in (i, j) if k in A}
            verdict, why = None, None
            if self.cfg["court_geometry"] and None not in side_b.values() and \
                    side_b[i] != side_b[j] and side_a and None not in side_a.values():
                cont = all(side_a[k] == side_b[k] for k in side_a)
                swap = all(side_a[k] == side_b[j if k == i else i] for k in side_a)
                if cont:
                    verdict, why = ENC_CONTINUE, "COURT_SIDE"
                elif swap:
                    verdict, why = ENC_SWAP, "COURT_SIDE"
            delta, per = self._pair_delta(i, j, prof_b, prof_a, mot)
            if verdict is None:
                if delta is None:
                    verdict = ENC_CONTINUE if sw["unverifiable"] == "trust_tracker" else None
                    why = "NO_MEASURABLE_EVIDENCE"
                elif delta >= sw["continue_threshold"]:
                    verdict, why = ENC_CONTINUE, "EVIDENCE"
                elif delta <= sw["swap_threshold"] and \
                        all(len(a_obs[k]) >= tc["identity_switch_confirmation_frames"]
                            for k in (i, j) if k in A):
                    verdict, why = ENC_SWAP, "EVIDENCE"
            results[(i, j)] = {"verdict": verdict, "why": why, "delta": delta,
                               "channels": per}
            if verdict != ENC_CONTINUE:
                failing.append((i, j))
        # recovery over the temporal window, for failing pairs that are a clean 2-member case
        if failing and tc["enabled"]:
            for (i, j) in failing:
                r = results[(i, j)]
                if r["verdict"] == ENC_SWAP or len(B) != 2:
                    continue
                r.update(self._recover(g, i, j, A, ids))
        # ---- apply
        failing_members = {k for (i, j) in failing for k in (i, j)
                           if results[(i, j)]["verdict"] not in (ENC_CONTINUE,
                                                                 ENC_RECOVERED_CONTINUE)}
        g["pairs_tested"] = {f"{i}-{j}": {k: (round(v, 4) if isinstance(v, float) else v)
                                          for k, v in r.items()}
                             for (i, j), r in results.items()}
        decided: Dict[int, Tuple[Optional[str], str, Optional[float], dict]] = {}
        for k in A:
            if k not in failing_members:
                rs = [r for (i, j), r in results.items() if k in (i, j)]
                dl = [r["delta"] for r in rs if r.get("delta") is not None]
                verdict = (ENC_RECOVERED_CONTINUE
                           if any(r["verdict"] == ENC_RECOVERED_CONTINUE for r in rs)
                           else ENC_CONTINUE)
                decided[k] = (ids.get(k), verdict, min(dl) if dl else None,
                              rs[0]["channels"] if rs else {})
        if len(B) == 2 and failing:
            i, j = B
            r = results[(i, j)]
            if r["verdict"] in (ENC_SWAP, ENC_RECOVERED_SWAP):
                for k, other in ((i, j), (j, i)):
                    if k in A:
                        decided[k] = (ids.get(other), r["verdict"], r.get("delta"),
                                      r["channels"])
        decisions = []
        for k in A:
            t = g["after"][k]
            if t.cls == OFF_COURT_PERSON:
                continue
            if k in decided:
                pid, verdict, delta, per = decided[k]
                t.encounter_decision = {"group": g["id"], "decision": verdict,
                                        "delta": None if delta is None else round(delta, 4),
                                        "channels": per,
                                        "handled": pid is not None}
                decisions.append(verdict)
                if pid is None:
                    continue                      # its chain had no identity: normal association
                conf = 0.9 if any(results[p]["why"] == "COURT_SIDE" for p in results
                                  if k in p) else \
                    round(float(min(1.0, 0.55 + max(0.0, (delta or 0.0)
                                                        - sw["continue_threshold"]))), 4)
                reason = {ENC_CONTINUE: "ENCOUNTER_CONTINUE", ENC_SWAP: "ENCOUNTER_SWAP",
                          ENC_RECOVERED_CONTINUE: "RECOVERED_CONTINUE",
                          ENC_RECOVERED_SWAP: "RECOVERED_SWAP"}[verdict]
                self._join_encounter(t, pid, conf, reason, per)
                if verdict in (ENC_CONTINUE, ENC_RECOVERED_CONTINUE):
                    for d in g["during"].get(k, []):
                        if d.cls != OFF_COURT_PERSON and not d.occluded_edge:
                            self._join_encounter(d, pid, conf, reason, per, gallery=False)
            else:
                others = [p for p in {ids.get(x) for x in B} if p]
                rs = [r for (i2, j2), r in results.items() if k in (i2, j2)]
                rec = next((r.get("recovery") for r in rs if r.get("recovery")), None)
                t.encounter_decision = {"group": g["id"], "decision": ENC_UNRESOLVED,
                                        "delta": next((round(r["delta"], 4) for r in rs
                                                       if r.get("delta") is not None), None),
                                        "channels": rs[0]["channels"] if rs else {},
                                        "handled": True}
                t.recovery = rec
                decisions.append(ENC_UNRESOLVED)
                self._unsafe(t, IDENTITY_UNCERTAIN, "TEAMMATE_SWAP_UNRESOLVED",
                             [{"player_id": p} for p in sorted(others)])
        g["decision"] = (ENC_UNRESOLVED if ENC_UNRESOLVED in decisions else
                         ENC_SWAP if ENC_SWAP in decisions else
                         ENC_RECOVERED_SWAP if ENC_RECOVERED_SWAP in decisions else
                         ENC_RECOVERED_CONTINUE if ENC_RECOVERED_CONTINUE in decisions else
                         ENC_CONTINUE)

    def _apply_v4_reassociation(self, g: dict) -> None:
        """
        A group V4 decided to cut (TRACKER_CONFLICT). SWAP: each after-piece continues the
        OTHER member's identity. TAKEOVER: the survivor's after-piece continues the lost
        track's identity. CONFLICT_UNRESOLVED: the tracker is wrong but the target is not
        identifiable - the after-pieces are IDENTITY_CONFLICT (no public id). A side whose
        before-piece has no identity yet goes through ordinary association.
        """
        g["resolved"] = True
        B = [tid for tid in g["tracks"] if tid in g.get("before", {})]
        A = [tid for tid in g.get("survivors", []) if tid in g.get("after", {})]
        ids = {tid: g["before"][tid].player_id for tid in B}
        g["identities_before"] = {str(k): v for k, v in ids.items()}
        g["decision"] = g["v4_decision"]
        conf_rec = next((r for r in g["v4_pairs"].values()
                         if r["verdict"] == TRACKER_CONFLICT), {})
        per = conf_rec.get("channels") or {}
        for k in A:
            t = g["after"][k]
            if t.cls == OFF_COURT_PERSON:
                continue
            target = None
            if g["v4_decision"] == V4_REASSOCIATED_SWAP and len(B) == 2:
                target = ids.get(B[1] if k == B[0] else B[0])
            elif g["v4_decision"] == V4_REASSOCIATED_TAKEOVER and len(B) == 2:
                target = ids.get(B[1] if k == B[0] else B[0])
            t.encounter_decision = {"group": g["id"], "decision": g["v4_decision"],
                                    "delta": conf_rec.get("delta"), "channels": per,
                                    "tracker_state": TRACKER_CONFLICT,
                                    "handled": (g["v4_decision"] == V4_CONFLICT_UNRESOLVED
                                                or target is not None)}
            if g["v4_decision"] == V4_CONFLICT_UNRESOLVED:
                self._unsafe(t, IDENTITY_CONFLICT, "TRACKER_CONFLICT_TARGET_UNRESOLVED",
                             [{"player_id": p} for p in sorted(v for v in ids.values() if v)])
            elif target is not None:
                self._join_encounter(t, target, 0.9 if conf_rec.get("why", "").startswith(
                    "COURT_SIDE") else 0.75, "TRACKER_CONFLICT_REASSOCIATED", per)

    def _recover(self, g, i, j, A, ids) -> dict:
        """The recovery window: the after-pieces' evidence over `identity_recovery_window`
        seconds against each before-identity's trusted history (or, without one, the
        before-piece over the same window). Motion is not used: over seconds it says nothing
        about who is who."""
        tc = self.cfg["temporal"]
        win = tc["identity_recovery_window"]
        a_obs = {k: self._window_obs(g["after"][k], False, win) for k in (i, j) if k in A}
        truncated = any(g["after"][k].end - g["after"][k].start + 1 < win * self.fps
                        and g["after"][k].end >= (self.last_frame or 0) - 1 for k in a_obs)
        prof_a = {k: self._profile(v) for k, v in a_obs.items()}
        prof_b = {}
        for k in (i, j):
            ident = self._ident(ids.get(k)) if ids.get(k) else None
            hist = self._history_profile(ident, g["after"][next(iter(a_obs))].obs[0].t) \
                if ident is not None and ident.history else {}
            prof_b[k] = hist or self._profile(
                [o for o in self._window_obs(g["before"][k], True, win) if o.frame < g["f0"]])
        delta, per = self._pair_delta(i, j, prof_b, prof_a, {})
        frames = min(len(v) for v in a_obs.values()) if a_obs else 0
        out = {"recovery": {"window_seconds": win, "delta": None if delta is None
                            else round(delta, 4), "channels": per, "evidence_frames": frames,
                            "status": "UNRESOLVED"}}
        m = tc["ambiguity_margin"]
        if delta is not None and frames >= tc["minimum_confirmation_frames"]:
            if delta >= m:
                out["verdict"], out["why"] = ENC_RECOVERED_CONTINUE, "RECOVERY_WINDOW"
                out["recovery"]["status"] = "RESOLVED"
            elif delta <= -m and frames >= tc["identity_switch_confirmation_frames"]:
                out["verdict"], out["why"] = ENC_RECOVERED_SWAP, "RECOVERY_WINDOW"
                out["recovery"]["status"] = "RESOLVED"
        if out["recovery"]["status"] == "UNRESOLVED" and truncated:
            out["recovery"]["status"] = RECOVERY_PENDING      # the video ended first
        return out

    def _reanchor(self) -> int:
        """
        LONGEST-CHAIN NAMING after unresolved teammate crossings.

        An unresolved encounter between P1 and P3 founds provisional chains X, Y that are
        "P1 or P3". Which of the two equally-uncertain sides of that crossing carries the
        persistent ids is arbitrary - chronology alone made the (often short) chains BEFORE
        the crossing the anchors. Within one lineage (identities linked by unresolved
        encounters) the ids are given to the interval with the most real observations; the
        rest of the lineage stays uncertain, pointing at the ids it could be. No link is
        added, no participant is created that the lineage did not already have, and every
        named chain is internally consistent - only the choice of which chain is named moves.
        """
        if self.version != "v3" or not self.cfg["temporal"]["enabled"]:
            return 0
        parent: Dict[str, str] = {}

        def find(x):
            parent.setdefault(x, x)
            while parent[x] != x:
                parent[x] = parent[parent[x]]
                x = parent[x]
            return x
        intervals: Dict[str, set] = defaultdict(set)     # encounter group -> founded ids
        for t in self.tracklets:
            d = t.encounter_decision
            if not d or d.get("decision") != ENC_UNRESOLVED or t.player_id is None:
                continue
            intervals[d["group"]].add(t.player_id)
            for p in t.possible_players or []:
                parent[find(t.player_id)] = find(p)
        if not intervals:
            return 0
        by_id = {i.player_id: i for i in self.identities}
        comps: Dict[str, set] = defaultdict(set)
        for pid in list(parent):
            comps[find(pid)].add(pid)

        def size(ids):
            return sum(len(t.real_obs) for p in ids for t in by_id[p].tracklets)
        moved = 0
        for members in comps.values():
            anchors = {p for p in members if by_id[p].kind == ANCHOR}
            if not anchors:
                continue          # a lineage that was never named: nothing to re-name
            cands = [ids & members for ids in intervals.values() if ids & members]
            cands = [c for c in cands if len(c) <= len(anchors) and
                     all(by_id[p].kind == PROVISIONAL_KIND for p in c)]
            if not cands:
                continue
            best = max(cands, key=size)
            if size(best) <= size(anchors):
                continue
            for p in anchors:
                i = by_id[p]
                i.kind, i.state = PROVISIONAL_KIND, IDENTITY_UNCERTAIN
                i.possibly_same_as = sorted(best)
                i.review_reasons.append("REANCHORED_AWAY_TO_LONGER_CHAIN")
            for p in best:
                i = by_id[p]
                i.kind, i.state = ANCHOR, CANDIDATE
                i.possibly_same_as = []
                i.review_reasons.append("REANCHORED_LONGEST_CHAIN")
                founder = i.tracklets[0]
                founder.state = CONFIRMED if founder.cls == CONFIRMED_PLAYER else CANDIDATE
                founder.method, founder.reason = M_INITIALISED, "REANCHORED_LONGEST_CHAIN"
            moved += 1
        return moved

    def _ident(self, pid: Optional[str]) -> Optional[Identity]:
        return next((i for i in self.identities if i.player_id == pid), None)

    def _join_encounter(self, t: Tracklet, pid: str, conf: float, reason: str, per: dict,
                        gallery: bool = True) -> None:
        ident = self._ident(pid)
        t.player_id, t.method, t.reason = pid, M_STITCHED, reason
        t.confidence = conf
        t.components = {"encounter_" + k: v for k, v in (per or {}).items()}
        t.state = CONFIRMED
        ident.tracklets.append(t)
        ident.tracklets.sort(key=lambda x: x.start)
        ident.reassociations += 1
        self._absorb(ident, t, update_gallery=gallery)

    def _assign_batch(self, live, cands) -> Dict[str, str]:
        dc = self.cfg["decision"]
        rows = [t for t in live]
        ids = sorted({c["player_id"] for t in rows for c in cands[t.id]
                      if c.get("feasible") and c.get("score") is not None})
        if not ids:
            return {}
        BIG = 1e6
        cost = np.full((len(rows), len(ids)), BIG)
        for i, t in enumerate(rows):
            feas = [c for c in _decision_pool(cands[t.id]) if c.get("target_allowed", True)]
            for c in feas:
                gap = c["gap_seconds"]
                thr = dc["min_identity_confidence"] + (
                    dc["long_gap_extra_confidence"] if gap > dc["long_gap_seconds"] else 0.0)
                if c["score"] >= thr:
                    cost[i, ids.index(c["player_id"])] = 1.0 - c["score"]
        from scipy.optimize import linear_sum_assignment
        r, c = linear_sum_assignment(cost)
        return {rows[i].id: ids[j] for i, j in zip(r, c) if cost[i, j] < BIG}

    def _conflict(self, c) -> Optional[str]:
        comp = c["components"]
        floor = self.cfg["decision"]["conflict_floor"]
        for k in ("court", "appearance", "history"):
            v = comp.get(k)
            if v is not None and self._weight(k) > 0 and v < floor:
                return k.upper() + "_CONTRADICTS"
        return None

    def _weight(self, k):
        return self.cfg["association"][f"{k}_weight"]

    def _next_id(self) -> str:
        return f"P{len(self.identities) + 1}"

    def _found(self, t: Tracklet, reason: str) -> Identity:
        ident = Identity(self._next_id(), t)
        self.identities.append(ident)
        t.player_id, t.method, t.reason = ident.player_id, M_INITIALISED, reason
        t.state = CONFIRMED if t.cls == CONFIRMED_PLAYER else CANDIDATE
        t.confidence = self._founding_confidence(t)
        self._absorb(ident, t, update_gallery=True)
        return ident

    def _unsafe(self, t: Tracklet, state: str, reason: str, feas) -> None:
        """
        A join that is not safe. Nothing is merged. A substantial tracklet founds a PROVISIONAL
        identity flagged with `state` and the players it could be; a short one stays
        unassigned. Provisional identities never become participants (see ANCHOR).
        """
        others = [c["player_id"] for c in feas[:3]]
        t.possible_players = others
        if t.cls in (CONFIRMED_PLAYER, PLAYER_CANDIDATE):
            ident = Identity(self._next_id(), t, kind=PROVISIONAL_KIND)
            ident.state = state
            ident.possibly_same_as = others
            ident.uncertain += 1
            self.identities.append(ident)
            t.player_id, t.method = ident.player_id, M_PROVISIONAL
            t.confidence = self._founding_confidence(t)
            self._absorb(ident, t, update_gallery=True)
        else:
            t.player_id, t.method = None, M_UNASSIGNED
        for pid in others:
            for ident in self.identities:
                if ident.player_id == pid:
                    ident.uncertain += 1
        t.state, t.reason = state, reason

    def _join(self, t: Tracklet, player_id: str, c: dict) -> None:
        ident = next(i for i in self.identities if i.player_id == player_id)
        raw0 = c["components"].get("_appearance_raw")
        drift_action = (self.cfg["v4"]["drift_action"] if self._v4_logic
                        else self.cfg["gallery"]["drift_action"])
        if raw0 is not None and raw0 < self.cfg["gallery"]["drift_similarity"] and \
                drift_action == "refuse":
            # geometry says P_k, the kit says not P_k: do not make the join (v1 made it and
            # flagged it); the tracklet is a conflict with the player it could have been
            ident.review_reasons.append(f"{t.id}:APPEARANCE_DRIFT_REFUSED")
            self._unsafe(t, IDENTITY_CONFLICT, "CONFLICT:APPEARANCE_DRIFT", [c])
            return
        t.player_id, t.method, t.reason = player_id, M_STITCHED, "STITCHED"
        t.confidence = c["score"]
        t.components = {k: (None if v is None else round(float(v), 4))
                        for k, v in c["components"].items() if not k.startswith("_")}
        t.state = CONFIRMED
        ident.tracklets.append(t)
        ident.reassociations += 1
        # ---- drift protection: a geometric join that the appearance contradicts is kept
        # (geometry is the primary evidence) but flagged, and it never feeds the gallery.
        raw = c["components"].get("_appearance_raw")
        drift = raw is not None and raw < self.cfg["gallery"]["drift_similarity"]
        if drift:
            t.state = IDENTITY_REVIEW_REQUIRED
            t.reason = "APPEARANCE_DRIFT"
            ident.review_reasons.append(f"{t.id}:APPEARANCE_DRIFT")
        self._absorb(ident, t, update_gallery=(not drift and
                                               (raw is None or raw >= self.cfg["gallery"]
                                                ["min_update_similarity"])))

    def _absorb(self, ident: Identity, t: Tracklet, update_gallery: bool) -> None:
        """
        Gallery update with DRIFT PROTECTION: only a trusted sample enters - a confident
        association (>= gallery.trusted_min_confidence), never an overlap frame, and never a
        tracklet that looks more like ANOTHER identity alive at the same time than like its
        own (by more than gallery.contamination_margin): that is how P1's gallery would
        turn into P2. Every rejection is counted on the identity.
        """
        gc = self.cfg["gallery"]
        if not (update_gallery and t.state in (CONFIRMED, CANDIDATE) and
                t.cls != OFF_COURT_PERSON):
            t.trusted = False
            return
        # V4: frames inside a preserved-but-UNCERTAIN crossing interval never feed a gallery
        gobs = self._gallery_obs(t)
        e = None
        if self.cfg["appearance"]:
            es = [o.app for o in gobs if o.app is not None]
            e = _mean_unit(es) if es else None
        if (t.confidence if t.confidence is not None else 1.0) < gc["trusted_min_confidence"]:
            t.trusted = False
            ident.gallery_rejected["LOW_CONFIDENCE"] += 1
            return
        if gc["contamination_margin"] is not None and e is not None and ident.gallery:
            own = max((_cos01(e, g) or 0.0) for g in ident.gallery)
            rivals = [o for o in self.identities if o is not ident and o.gallery and
                      any(_overlap(x, t) > 0 for x in o.tracklets[-3:])]
            other = max([(_cos01(e, g) or 0.0) for o in rivals for g in o.gallery] or [0.0])
            if other - own > gc["contamination_margin"]:
                t.trusted = False
                ident.gallery_rejected["CLOSER_TO_ANOTHER_LIVE_IDENTITY"] += 1
                return
        t.trusted = True
        if e is not None:
            ident.gallery.append(e)
            ident.gallery = ident.gallery[-int(gc["max_embeddings"]):]
        pv, pq = self._tracklet_pose(t) if self.cfg["pose"] else (None, None)
        if pv is not None:
            ident.pose_vecs.append((pv, pq))
            ident.pose_vecs = ident.pose_vecs[-16:]
        if self.cfg["lower_body"]:
            for ch, v in self._tracklet_low(t, "all", obs=gobs).items():
                ident.lower_gallery.setdefault(ch, []).append(v)
                ident.lower_gallery[ch] = ident.lower_gallery[ch][-int(gc["max_embeddings"]):]
        if self.cfg["reid"]:
            rs = [o.reid for o in t.obs if o.reid is not None]
            if rs:
                ident.reid_gallery.append(_mean_unit(rs))
                ident.reid_gallery = ident.reid_gallery[-int(gc["max_embeddings"]):]
        if self.cfg["temporal"]["enabled"]:
            emb = self._profile([o for o in gobs if o.real])
            if emb:
                real = t.real_obs or t.obs
                ident.history.append({"t": (real[0].t + real[-1].t) / 2.0, "emb": emb,
                                      "conf": float(t.confidence if t.confidence is not None
                                                    else 1.0),
                                      "segment": t.id})
                ident.history = ident.history[-int(gc["max_history"]):]

    def _gallery_obs(self, t: Tracklet) -> List[Obs]:
        if not t.intervals:
            return t.obs
        return [o for o in t.obs if not any(iv["start_frame"] <= o.frame <= iv["end_frame"]
                                            for iv in t.intervals)]

    def _founding_confidence(self, t: Tracklet) -> float:
        f = t.features
        need = self.cfg["candidate"]["confirm_valid_observations"]
        base = min(1.0, f.get("valid_observations", 0) / float(need))
        inc = f.get("in_court_fraction")
        return round(base * (inc if inc is not None else 0.5), 4)

    # ------------------------------------------------------------------ participants
    def _participants(self) -> None:
        cc = self.cfg["candidate"]
        for ident in self.identities:
            real = sum(len(t.real_obs) for t in ident.tracklets)
            dur = sum((t.end - t.start + 1) for t in ident.tracklets) / self.fps
            confirmed_cls = any(t.cls == CONFIRMED_PLAYER for t in ident.tracklets)
            participant = real >= cc["confirm_valid_observations"] and \
                dur >= cc["confirm_duration_seconds"] and confirmed_cls and \
                ident.kind == ANCHOR
            if ident.state in (IDENTITY_UNCERTAIN, IDENTITY_CONFLICT):
                ident.participant = participant
                continue
            if any(t.state == IDENTITY_REVIEW_REQUIRED for t in ident.tracklets):
                ident.state = IDENTITY_REVIEW_REQUIRED
            else:
                ident.state = CONFIRMED if participant else CANDIDATE
            ident.participant = participant
        # persistent: a player a PERSON confirmed (or created) is a participant
        forced = getattr(self, "user_forced_participants", None)
        if forced and self.version == "persistent":
            for ident in self.identities:
                if ident.player_id in forced and ident.kind == ANCHOR:
                    ident.participant = True
                    if ident.state not in (IDENTITY_UNCERTAIN, IDENTITY_CONFLICT):
                        ident.state = CONFIRMED

    def _concurrency(self) -> Tuple[Counter, int]:
        """Frame -> number of on-court participant identities (court-valid frames only)."""
        per_frame: Counter = Counter()
        for ident in self.identities:
            if not getattr(ident, "participant", False):
                continue
            for t in ident.tracklets:
                for o in t.real_obs:
                    if o.court is not None:
                        per_frame[o.frame] += 1
        dist = Counter(per_frame.values())
        return dist, (max(per_frame.values()) if per_frame else 0)

    def _on_court_concurrency(self) -> Counter:
        """
        Frame -> on-court player-class tracklets (court-valid, inside the court + margin),
        counted INDEPENDENTLY of identity resolution: the match format is how many people
        play, and that must not depend on how many of them this layer managed to name.
        """
        m = self.cfg["candidate"]["court_margin_m"]
        per_frame: Counter = Counter()
        for t in self.tracklets:
            if t.cls not in (CONFIRMED_PLAYER, PLAYER_CANDIDATE):
                continue
            for o in t.real_obs:
                if o.court is not None and -m <= o.court[0] <= COURT_W + m and \
                        -m <= o.court[1] <= COURT_L + m:
                    per_frame[o.frame] += 1
        return Counter(per_frame.values())

    def _match_mode(self) -> dict:
        _dist, mx = self._concurrency()
        dist = self._on_court_concurrency()
        total = sum(dist.values())
        inferred, evidence = UNKNOWN, {}
        if total:
            frac4 = sum(v for k, v in dist.items() if k >= 4) / total
            frac2 = sum(v for k, v in dist.items() if k <= 2) / total
            evidence = {"court_frames_with_players": total,
                        "fraction_frames_4_or_more": round(frac4, 3),
                        "fraction_frames_2_or_fewer": round(frac2, 3),
                        "concurrency_histogram": {str(k): v for k, v in sorted(dist.items())}}
            if frac4 >= 0.25:
                inferred = DOUBLES
            elif frac2 >= 0.9 and max(dist) <= 3:
                inferred = SINGLES
        used = self.declared_mode if self.declared_mode in (SINGLES, DOUBLES) else inferred
        return {"declared": self.declared_mode, "inferred": inferred, "used": used,
                "max_concurrent_participants": mx, "evidence": evidence}

    def _player_count(self, mode: dict) -> dict:
        parts = [i for i in self.identities if getattr(i, "participant", False)]
        n = len(parts)
        used = mode["used"]
        if used not in EXPECTED_PLAYERS:
            return {"status": PLAYER_COUNT_UNCERTAIN, "expected": None,
                    "participants": n, "reason": "match mode is neither declared nor "
                    "inferable from court occupancy, so no player count can be checked"}
        exp = EXPECTED_PLAYERS[used]
        if mode["max_concurrent_participants"] > exp:
            return {"status": PLAYER_IDENTITY_ANOMALY, "expected": exp, "participants": n,
                    "reason": f"{mode['max_concurrent_participants']} participant identities "
                              f"were on court at once; a {used} match has {exp}"}
        if n > exp:
            return {"status": PLAYER_IDENTITY_ANOMALY, "expected": exp, "participants": n,
                    "reason": f"{n} distinct participant identities for a {used} match "
                              f"({exp}): identity fragmentation, or footage that contains "
                              f"more than one match (a compilation). Nothing was merged to "
                              f"hide this."}
        if n < exp:
            return {"status": PLAYER_COUNT_UNCERTAIN, "expected": exp, "participants": n,
                    "reason": f"only {n} of {exp} expected participants have enough "
                              f"evidence to be confirmed"}
        return {"status": PLAYER_COUNT_CONSISTENT, "expected": exp, "participants": n,
                "reason": None}

    # ------------------------------------------------------------------ finalize
    def finalize(self) -> dict:
        if self._finalized is not None:
            return self._finalized
        t0 = time.perf_counter()
        self.build_tracklets()
        self.stitch()
        self.reanchored_lineages = self._reanchor()
        if self.version == "v5":
            from src.identity import player_identity_v5 as V5
            self.v5_result = V5.resolve_cross_cut(self)
        elif self.version == "v5_1":
            from src.identity import player_identity_v5_1 as V51
            self.v5_result = V51.resolve_cross_cut(self)
        elif self.version == "v6":
            from src.identity import player_identity_v6 as V6
            self.v5_result = V6.resolve_cross_cut(self)
        elif self.version == "v6_production":
            from src.identity import player_identity_production as VP
            self.v5_result = VP.resolve_cross_cut(self)
        elif self.version == "persistent":
            from src.identity import persistent_identity_manager as PM
            self.v5_result = PM.resolve_cross_cut(self)
        self._participants()
        mode = self._match_mode()
        count = self._player_count(mode)
        players = [self._player_record(i) for i in self.identities]
        # stable presentation order: participants first, then by first appearance
        order = sorted(self.identities, key=lambda i: (not getattr(i, "participant", False),
                                                        i.first_frame))
        display = {}
        n = 0
        for i in order:
            if getattr(i, "participant", False):
                n += 1
                display[i.player_id] = n
        for p in players:
            p["display_index"] = display.get(p["player_id"])
        self._parts_cache = self._participant_ids()
        track_map = [self._map_entry(t) for t in self.tracklets]
        canon = Counter(m["canonical_state"] for m in track_map)
        n_tracks = len(self.tracks)
        split_tracks = len({t.track_id for t in self.tracklets if t.seg > 0})
        stats = {
            "raw_tracks": n_tracks,
            "tracklets": len(self.tracklets),
            "tracks_split_for_purity": split_tracks,
            "split_reasons": dict(Counter(t.split_reason for t in self.tracklets if t.seg > 0)),
            "stitched_tracklets": sum(t.method == M_STITCHED for t in self.tracklets),
            "background_tracklets": sum(t.cls == OFF_COURT_PERSON for t in self.tracklets),
            "uncertain_tracklets": sum(t.state in (IDENTITY_UNCERTAIN, IDENTITY_CONFLICT,
                                                    IDENTITY_REVIEW_REQUIRED)
                                       for t in self.tracklets),
            "unassigned_tracklets": sum(t.player_id is None for t in self.tracklets),
            "identities": len(self.identities),
            "participants": sum(getattr(i, "participant", False) for i in self.identities),
            "tracklet_classes": dict(Counter(t.cls for t in self.tracklets)),
            "association_states": dict(Counter(t.state for t in self.tracklets)),
            "frames": self.frames_ingested,
            "scene_boundaries": len(self.boundaries),
            "scene_cuts_found_in_pixels": sorted(self.pixel_cuts),
            "appearance_observations":sum(o.app is not None for obs in self.tracks.values()
                                           for o in obs),
            "lower_body_observations": sum(bool(o.low) for obs in self.tracks.values()
                                           for o in obs),
            "canonical_states": dict(canon),
            "kinematic_jumps": len(self.kinematic_jumps),
            "reanchored_lineages": getattr(self, "reanchored_lineages", 0),
            "identity_version": self.version,
            "v4_crossings": len(getattr(self, "v4_crossings", []) or []),
            "v4_crossing_decisions": dict(Counter(g.get("v4_decision") for g in
                                                  getattr(self, "v4_crossings", []) or [])),
            "v4_uncertain_intervals": sum(len(v) for v in
                                          getattr(self, "v4_intervals", {}).values()),
            "encounters": len(self.encounters),
            "encounter_decisions": dict(Counter(g.get("decision") for g in self.encounters)),
            **({"camera_cuts": len((self.v5_result or {}).get("camera_cuts") or []),
                "v5_decisions": (self.v5_result or {}).get("decisions"),
                "v5_decision_observations": (self.v5_result or {}).get(
                    "decision_observations")}
               if self._cross_cut else {}),
            "uncertainty_rate": (round(sum(canon[s] for s in (IDENTITY_UNCERTAIN,
                                                               IDENTITY_CONFLICT,
                                                               RECOVERY_PENDING))
                                       / len(track_map), 4) if track_map else None),
        }
        self.timing["finalize_s"] = time.perf_counter() - t0
        self._finalized = {
            "schema": SCHEMA,
            "schema_version": PLAYER_IDENTITY_SCHEMA_VERSION,
            "video_id": self.video_id,
            "match_id": self.video_id,
            "fps": self.fps,
            "config_digest": config_digest(self.cfg),
            "config": self.cfg,
            "mode": self.cfg["mode"],
            # only the production mode, which config validation admits solely with a READY
            # readiness record, may call itself validated
            "validation_status": ("PRODUCTION_VALIDATED" if self.cfg["mode"] == MODE_PRODUCTION
                                  else "NOT_PRODUCTION_VALIDATED"),
            "encounters": [{k: v for k, v in g.items() if k not in ("before", "after", "during")}
                           for g in self.encounters],
            "kinematic_jumps": [{"track_id": a, "frame": b} for a, b in self.kinematic_jumps],
            "identity_version": self.version,
            "v4_crossings": [{k: v for k, v in g.items()
                              if k not in ("before", "after", "during")}
                             for g in getattr(self, "v4_crossings", []) or []],
            **({"camera_cuts": (self.v5_result or {}).get("camera_cuts"),
                "v5": {k: v for k, v in (self.v5_result or {}).items()
                       if k != "camera_cuts"}}
               if self._cross_cut else {}),
            "signals": {"court_geometry": self.cfg["court_geometry"],
                        "motion": self.cfg["motion"], "pose": self.cfg["pose"],
                        "appearance": self.cfg["appearance"] and stats[
                            "appearance_observations"] > 0,
                        "appearance_requested": self.cfg["appearance"],
                        "ocr": False, "ocr_reason": "no jersey OCR is wired into identity; "
                        "badminton kit is mostly unnumbered"},
            "match_mode": mode,
            "player_count": count,
            "players": players,
            "track_map": track_map,
            "stats": stats,
            "timing_seconds": {k: round(v, 4) for k, v in self.timing.items()},
            "contract": "track_id is never a player_id. Downstream analytics aggregate by "
                        "player_id through track_map (track_id, start_frame, end_frame). "
                        "A null player_id is unassigned, never 'player 0'.",
        }
        if self.version == "persistent":
            from src.identity import persistent_identity_manager as PM
            self._finalized["persistent"] = PM.persistent_block(self, track_map, players)
        return self._finalized

    def _player_record(self, i: Identity) -> dict:
        ts = sorted(i.tracklets, key=lambda t: t.start)
        real = [o for t in ts for o in t.real_obs]
        court = [(o.frame, round(o.court[0], 3), round(o.court[1], 3)) for o in real
                 if o.court is not None]
        step = max(1, len(court) // 200)
        poses = [o.pose_q for o in real if o.pose_q is not None]
        apps = sum(o.app is not None for o in real)
        weights = [len(t.obs) for t in ts]
        confs = [t.confidence if t.confidence is not None else 0.0 for t in ts]
        conf = float(np.average(confs, weights=weights)) if sum(weights) else 0.0
        sides = Counter(("near" if o.court[1] >= NET_Y else "far") for o in real
                        if o.court is not None)
        part = bool(getattr(i, "participant", False))
        # identity_evidence: observation-weighted mean of each component over the joins that
        # made this identity (null where never measured - never zero)
        ev: Dict[str, List[Tuple[float, int]]] = defaultdict(list)
        for t in ts:
            for k, v in (t.components or {}).items():
                if v is not None and not k.startswith("encounter_"):
                    ev[k].append((float(v), len(t.obs)))
        evidence = {k: (round(sum(v * n for v, n in ev[k]) / sum(n for _, n in ev[k]), 4)
                        if ev.get(k) else None)
                    for k in ("motion", "court", "pose", "appearance", "lower_body", "history",
                              "tracklet", "reid")}
        lows = sum(1 for o in real if o.low)
        if part:
            canonical = CONFIRMED_PLAYER
        elif i.kind == PROVISIONAL_KIND:
            canonical = IDENTITY_CONFLICT if i.state == IDENTITY_CONFLICT else IDENTITY_UNCERTAIN
        else:
            canonical = PLAYER_CANDIDATE
        return {
            "schema_version": SCHEMA,
            "public_player_id": i.player_id if part else None,
            "canonical_state": canonical,
            "identity_evidence": evidence,
            "lower_body_quality": (round(lows / len(real), 4) if real else None)
            if self.cfg["lower_body"] else None,
            "gallery": {"appearance_samples": len(i.gallery),
                        "lower_body_samples": {k: len(v) for k, v in i.lower_gallery.items()},
                        "trusted_history": len(i.history),
                        "rejected": dict(i.gallery_rejected)},
            "confidence_history": [(t.start, None if t.confidence is None
                                    else round(float(t.confidence), 4)) for t in ts],
            "player_id": i.player_id,
            "match_id": self.video_id,
            "identity_kind": i.kind,
            "identity_state": i.state,
            "participant": bool(getattr(i, "participant", False)),
            "first_seen_frame": i.first_frame,
            "last_seen_frame": i.last_frame,
            "duration_seconds": round((i.last_frame - i.first_frame + 1) / self.fps, 3),
            "observed_seconds": round(sum(len(t.obs) for t in ts) / self.fps, 3),
            "track_ids": sorted({t.track_id for t in ts}),
            "segments": [t.id for t in ts],
            "identity_confidence": round(conf, 4),
            "court_history": court[::step],
            "court_side_frames": dict(sides),
            "pose_quality": round(float(np.mean(poses)), 4) if poses else None,
            "appearance_quality": (round(apps / len(real), 4) if real else None)
            if self.cfg["appearance"] else None,
            "reassociation_count": i.reassociations,
            "uncertainty_count": i.uncertain,
            "possibly_same_as": list(i.possibly_same_as),
            "review_reasons": list(i.review_reasons),
        }

    def _tracker_state(self, t: Tracklet) -> Optional[str]:
        """V4: was the tracker's own identity for this piece kept (CONSISTENT) or overruled
        by strong evidence (CONFLICT)? Not reported for v1 / v3."""
        if not self._v4_logic:
            return None
        d = t.encounter_decision or {}
        return d.get("tracker_state") or TRACKER_CONSISTENT

    def _participant_ids(self) -> set:
        return {i.player_id for i in self.identities if getattr(i, "participant", False)}

    def _canonical(self, t: Tracklet, parts: set) -> str:
        """The production state vocabulary for one tracklet."""
        if t.cls == OFF_COURT_PERSON:
            return OFF_COURT_PERSON
        if t.recovery and t.recovery.get("status") == RECOVERY_PENDING:
            return RECOVERY_PENDING
        if t.state == IDENTITY_CONFLICT:
            return IDENTITY_CONFLICT
        if t.state == IDENTITY_UNCERTAIN:
            return IDENTITY_UNCERTAIN
        if t.state == IDENTITY_REVIEW_REQUIRED:
            # v1 drift flag (legacy mode only): joined, kept, but reviewed
            return CONFIRMED_PLAYER if t.player_id in parts else IDENTITY_UNCERTAIN
        if t.player_id is not None and t.player_id in parts:
            return CONFIRMED_PLAYER
        if t.player_id is not None:
            ident = self._ident(t.player_id)
            if ident is not None and ident.kind == PROVISIONAL_KIND:
                return IDENTITY_UNCERTAIN if ident.state != IDENTITY_CONFLICT \
                    else IDENTITY_CONFLICT
            return PLAYER_CANDIDATE
        if t.cls == TRACK_CANDIDATE:
            return TRACK_CANDIDATE
        if t.state == NEW_TRACK_CANDIDATE:
            return NEW_TRACK_CANDIDATE
        return UNASSIGNED

    def _tracklet_role(self, t: Tracklet) -> Optional[str]:
        """V4: a tracklet that joined an existing player, or one that may be a new player
        (it founded an identity, or no existing player was compatible with it). Uncertain
        and conflicting tracklets could be either: no role."""
        if t.method == M_STITCHED:
            return EXISTING_PLAYER_TRACKLET
        if t.method in (M_INITIALISED, M_PROVISIONAL) or \
                t.reason == "INSUFFICIENT_EVIDENCE_FOR_A_NEW_PLAYER":
            return NEW_PLAYER_CANDIDATE
        return None

    def _map_entry(self, t: Tracklet) -> dict:
        e = self._map_entry_base(t)
        if self._cross_cut:
            e["cross_cut"] = getattr(t, "cross_cut", None)
        if self.version in ("v6_production", "persistent"):
            # V6-P / persistent only: earlier modes' documents stay exactly as they were
            e["purity"] = getattr(t, "purity", None)
        if self._v4_logic:
            # V4-only fields: legacy and v3_rejected documents stay as they were
            e.update(tracker_state=self._tracker_state(t), intervals=t.intervals or None,
                     tracklet_role=self._tracklet_role(t))
        if self.version == "persistent":
            from src.identity import persistent_identity_manager as PM
            e["provenance"] = PM.provenance_of(self, t, e)
        return e

    def _map_entry_base(self, t: Tracklet) -> dict:
        parts = self._parts_cache
        return {
            "track_id": t.track_id, "segment_id": t.id,
            # `player_id` is the INTERNAL chain id (kept for the v1 consumers); the public id
            # is `public_player_id`: null unless the chain is a confirmed match participant
            "public_player_id": t.player_id if t.player_id in parts else None,
            "canonical_state": self._canonical(t, parts),
            "encounter": ({"group": t.encounter[0], "role": t.encounter[1],
                           **({k: v for k, v in t.encounter_decision.items() if k != "handled"}
                              if t.encounter_decision else {})}
                          if t.encounter else None),
            "recovery": t.recovery,
            "kinematic_epoch": t.kin_epoch,
            "gallery_trusted": t.trusted,
            "player_id": t.player_id,
            "start_frame": t.start, "end_frame": t.end,
            "association_confidence": t.confidence,
            "association_method": t.method,
            "association_reason": t.reason,
            "identity_state": t.state,
            "tracklet_class": t.cls,
            "split_reason": t.split_reason,
            "components": t.components or None,
            "candidates": t.candidates,
            "possible_players": t.possible_players or None,
            "features": t.features,
        }


# ======================================================================= lookups
class Resolution:
    """Read side of a finalized resolution: (track_id, frame) -> player."""

    def __init__(self, doc: dict):
        if not isinstance(doc, dict) or doc.get("schema") != SCHEMA:
            raise PlayerIdentityError("not a player_identity/1 resolution")
        self.doc = doc
        self._by_track: Dict[int, List[dict]] = defaultdict(list)
        for m in doc.get("track_map") or []:
            self._by_track[int(m["track_id"])].append(m)
        for v in self._by_track.values():
            v.sort(key=lambda m: m["start_frame"])
        self._starts = {k: [m["start_frame"] for m in v] for k, v in self._by_track.items()}
        self.players = {p["player_id"]: p for p in doc.get("players") or []}

    def entry(self, track_id: int, frame: int) -> Optional[dict]:
        rows = self._by_track.get(int(track_id))
        if not rows:
            return None
        i = bisect.bisect_right(self._starts[int(track_id)], int(frame)) - 1
        if i < 0:
            return None
        m = rows[i]
        return m if m["start_frame"] <= frame <= m["end_frame"] else None

    def player_id(self, track_id: int, frame: int, participants_only: bool = True
                  ) -> Optional[str]:
        m = self.entry(track_id, frame)
        if m is None or m.get("player_id") is None:
            return None
        if participants_only and not self.players.get(m["player_id"], {}).get("participant"):
            return None
        return m["player_id"]

    def tracker_state(self, track_id: Optional[int], frame: int) -> Optional[str]:
        m = self.entry(track_id, frame) if track_id is not None else None
        return (m or {}).get("tracker_state")

    def participants(self) -> List[dict]:
        ps = [p for p in self.players.values() if p.get("participant")]
        return sorted(ps, key=lambda p: (p.get("display_index") or 10 ** 6, p["player_id"]))

    def label(self, player_id: str) -> str:
        p = self.players.get(player_id) or {}
        n = p.get("display_index")
        return f"Player {n}" if n else player_id

    def event_identity(self, track_id: Optional[int], frame: int) -> dict:
        """The downstream contract every event carries. FOUR keys, and it stays four.

        Several existing tests assert this exact key set, on purpose: consumers depend on the
        shape. The production candidate's fifth field is published by `event_contract` below
        rather than by widening this, because a frozen contract is only frozen if adding to it
        is also refused."""
        if track_id is None:
            return {"track_id": None, "player_id": None, "player_identity_confidence": None,
                    "identity_state": None}
        m = self.entry(track_id, frame)
        if m is None:
            return {"track_id": int(track_id), "player_id": None,
                    "player_identity_confidence": None, "identity_state": None}
        pid = m.get("player_id")
        if pid is not None and not self.players.get(pid, {}).get("participant"):
            # an identity that never gathered enough evidence to be a match participant
            return {"track_id": int(track_id), "player_id": None,
                    "player_identity_confidence": None,
                    "identity_state": "NOT_A_CONFIRMED_PARTICIPANT"}
        return {"track_id": int(track_id), "player_id": pid,
                "player_identity_confidence": (m.get("association_confidence")
                                               if pid is not None else None),
                "identity_state": m.get("identity_state")}

    def event_contract(self, track_id: Optional[int], frame: int) -> dict:
        """
        The FIVE-field production contract (brief section 45): `event_identity` plus
        `track_segment_id`, and the purity record when the resolution has one.

        Why a second accessor instead of a fifth key on `event_identity`: the identity
        contract distinguishes a tracker trajectory from an identity-consistent SEGMENT of
        one, and the segment id has always existed on every `track_map` row while reaching no
        consumer - so nothing downstream could tell two segments of one track apart, which is
        precisely the distinction that matters when a track holds two people. But
        `event_identity`'s four-key shape is asserted by the V4, V5, V5.1 and V6 suites
        because consumers depend on it, and widening a contract that several frozen phases
        pinned would make "frozen" mean nothing. So this is additive and separate, and a
        consumer opts in.
        """
        base = self.event_identity(track_id, frame)
        m = self.entry(track_id, frame) if track_id is not None else None
        out = dict(base, track_segment_id=(m or {}).get("segment_id"))
        pur = (m or {}).get("purity")
        if pur:
            out["purity_state"] = (pur.get("chain") or {}).get("purity_state")
            out["purity_score"] = (pur.get("chain") or {}).get("purity_score")
        return out

    def canonical_state(self, track_id: Optional[int], frame: int) -> str:
        """The production state vocabulary (CANONICAL_STATES) for one observation. Kept out
        of `event_identity`, whose four-key contract downstream consumers depend on."""
        if track_id is None:
            return UNASSIGNED
        m = self.entry(track_id, frame)
        if m is None:
            return UNASSIGNED
        for iv in m.get("intervals") or []:
            if iv["start_frame"] <= frame <= iv["end_frame"] and \
                    m.get("canonical_state") == CONFIRMED_PLAYER:
                return iv["state"]             # V4: identity kept, certainty lowered here
        if m.get("canonical_state"):
            return m["canonical_state"]
        pid = m.get("player_id")          # a resolution written before the vocabulary
        if pid is not None and self.players.get(pid, {}).get("participant"):
            return CONFIRMED_PLAYER
        return IDENTITY_UNCERTAIN if pid is not None else UNASSIGNED


# ======================================================================= helpers
def _cut(obs: List[Obs], cuts: List[Tuple[int, str]]):
    pieces, prev, why = [], 0, "TRACK_START"
    for i, reason in sorted(cuts):
        if i > prev:
            pieces.append((obs[prev:i], why))
            prev, why = i, reason
    pieces.append((obs[prev:], why))
    return [(p, w) for p, w in pieces if p]


def _iou(a, b) -> float:
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    if inter <= 0:
        return 0.0
    ua = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / ua if ua > 0 else 0.0


def _coverage(a, b) -> float:
    """Fraction of box `a` covered by box `b`. Unlike IoU it is ~1 for a small far-court
    player hidden behind a large near-court one - which is exactly the occlusion that
    matters, and which IoU (area ratio ~0.1) misses."""
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    area = (a[2] - a[0]) * (a[3] - a[1])
    return (ix * iy) / area if area > 0 else 0.0


def _overlap(a: Tracklet, b: Tracklet) -> int:
    """Frames on which BOTH have a real detection - two boxes at once are two people."""
    lo, hi = max(a.first_real, b.first_real), min(a.last_real, b.last_real)
    if hi < lo:
        return 0
    fa = {o.frame for o in a.real_obs if lo <= o.frame <= hi}
    return sum(1 for o in b.real_obs if o.frame in fa)


def _mean_unit(es):
    m = np.mean(np.stack([np.asarray(e, np.float64) for e in es]), axis=0)
    n = float(np.linalg.norm(m))
    return m / n if n > 1e-9 else m


def _cos01(a, b) -> Optional[float]:
    if a is None or b is None:
        return None
    na, nb = float(np.linalg.norm(a)), float(np.linalg.norm(b))
    if na < 1e-9 or nb < 1e-9:
        return None
    return float(np.clip((float(np.dot(a, b)) / (na * nb) + 1.0) / 2.0, 0.0, 1.0))


def _decision_pool(cands: List[dict]) -> List[dict]:
    """
    Feasible, scored candidates of the HIGHEST evidence regime present, best first. A
    candidate with positional continuity (GEOMETRIC) outranks a re-identification (REID);
    their scores are on different scales and are never compared with each other.
    """
    feas = [c for c in cands if c.get("feasible") and c.get("score") is not None]
    geo = [c for c in feas if c.get("regime") == "GEOMETRIC"]
    pool = geo if geo else feas
    return sorted(pool, key=lambda c: -c["score"])


def _public_candidate(c: dict) -> dict:
    out = {"player_id": c["player_id"], "feasible": c.get("feasible"),
           "score": c.get("score"), "gap_seconds": c.get("gap_seconds"),
           "reason": c.get("reason"), "regime": c.get("regime")}
    if c.get("components"):
        out["components"] = {k: (None if v is None else round(float(v), 4))
                             for k, v in c["components"].items() if not k.startswith("_")}
        if c["components"].get("_appearance_raw") is not None:
            out["appearance_similarity_raw"] = round(c["components"]["_appearance_raw"], 4)
    return out
