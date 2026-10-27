"""
SHOT FEATURE EXTRACTION - measured geometry from a contact event candidate.

WHAT THIS LAYER IS
    A converter. It takes a contact event CANDIDATE plus whatever observations happen to
    surround it, and produces a structured record of things that were actually measured.

WHAT IT IS NOT
    It is not a classifier and it never becomes one. `CLEAR`, `DROP`, `SMASH`, `DRIVE`,
    `LIFT`, `NET_SHOT`, `FOREHAND`, `BACKHAND` and `SERVE` do not appear in this module as
    predictions, and a test scans the source to keep it that way. The extractor supplies
    inputs a future classifier could use; naming the shot is somebody else's job and
    somebody else's evidence.

THE DISTINCTION THE WHOLE MODULE EXISTS TO PRESERVE
    MEASURED GEOMETRY is not VALIDATED SHOT EVIDENCE.

    Every upstream layer this reads from is DO_NOT_SHIP_ENABLED with accuracy
    NOT_MEASURED. A contact event candidate is not a contact. An attributed player is not
    the hitter. The repository has a documented failure where the shuttle detector fires on
    a racket head and produces an association score of exactly 1.0, indistinguishable from
    a true contact - so a small shuttle-to-racket distance measured here is a distance, and
    nothing else. `contact_evidence_status` carries that, and it can never read CONFIRMED.

FOUR STATES, NEVER COLLAPSED TO NULL
    MISSING        the observation was never made
    UNAVAILABLE    the input exists but its own status forbids using it
    AMBIGUOUS      the evidence was weighed and did not settle
    NOT_VALIDATED  the value is computable and its meaning is unproven

    Collapsing any of these into `null` would make a consumer unable to tell "we did not
    look" from "we looked and it does not hold".
"""
from __future__ import annotations

import collections
import dataclasses
import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

POLICY_VERSION = "shot_feature_extraction/1"
SCHEMA_VERSION = "shot_features/1"

# ==================================================================== states
AVAILABLE = "AVAILABLE"
PARTIAL = "PARTIAL"
UNAVAILABLE = "UNAVAILABLE"
FEATURE_STATUSES = (AVAILABLE, PARTIAL, UNAVAILABLE)

MISSING = "MISSING"
AMBIGUOUS = "AMBIGUOUS"
NOT_VALIDATED = "NOT_VALIDATED"
MEASURED = "MEASURED"
# The four the brief names, plus MEASURED for the positive case. Kept apart on purpose.
VALUE_STATES = (MEASURED, MISSING, UNAVAILABLE, AMBIGUOUS, NOT_VALIDATED)

# Eligibility, per input rather than per event. The layer degrades feature-by-feature.
CONTACT_UNAVAILABLE = "CONTACT_UNAVAILABLE"
CONTACT_EVENT_AMBIGUOUS = "CONTACT_EVENT_AMBIGUOUS"
CONTACT_EVENT_CANDIDATE = "CONTACT_EVENT_CANDIDATE"
ATTRIBUTION_UNAVAILABLE = "ATTRIBUTION_UNAVAILABLE"
ATTRIBUTION_AMBIGUOUS = "ATTRIBUTION_AMBIGUOUS"
ATTRIBUTION_NOT_VALIDATED = "ATTRIBUTION_NOT_VALIDATED"
POSE_LOW = "POSE_LOW"
POSE_UNAVAILABLE = "POSE_UNAVAILABLE"
COURT_INVALID = "COURT_INVALID"
COURT_VALID = "COURT_VALID"
SHUTTLE_UNAVAILABLE = "SHUTTLE_UNAVAILABLE"
RACKET_UNAVAILABLE = "RACKET_UNAVAILABLE"

# ==================================================================== reason codes
R_DISABLED = "SHOT_FEATURE_EXTRACTION_DISABLED"
R_POLICY_NOT_MEASURED = "SHOT_FEATURE_EXTRACTION_POLICY_NOT_MEASURED"
R_COMPONENT_FAILED = "SHOT_FEATURE_EXTRACTION_COMPONENT_FAILED"
R_NO_EVENT = "NO_CONTACT_EVENT_CANDIDATE_TO_EXTRACT_FROM"
R_EVENT_NOT_A_CANDIDATE = "CONTACT_EVENT_STATUS_IS_NOT_A_CANDIDATE"
R_EVENT_MALFORMED = "CONTACT_EVENT_RECORD_IS_MALFORMED"
R_NO_SHUTTLE_OBS = "NO_SHUTTLE_OBSERVATION_IN_THE_WINDOW"
R_NO_RACKET_OBS = "NO_RACKET_OBSERVATION_IN_THE_WINDOW"
R_NO_ATTRIBUTION = "NO_ATTRIBUTED_PLAYER_FOR_THIS_EVENT"
R_ATTRIBUTION_AMBIGUOUS = "ATTRIBUTION_IS_AMBIGUOUS_SO_PLAYER_FEATURES_ARE_WITHHELD"
R_POSE_BELOW_GATE = "POSE_QUALITY_BELOW_THE_GATE_SO_POSE_FEATURES_ARE_WITHHELD"
R_COURT_INVALID = "COURT_HOMOGRAPHY_IS_NOT_VALID_SO_METRIC_FEATURES_ARE_WITHHELD"
R_INSUFFICIENT_PRE = "FEWER_PRE_EVENT_OBSERVATIONS_THAN_THE_POLICY_MINIMUM"
R_INSUFFICIENT_POST = "FEWER_POST_EVENT_OBSERVATIONS_THAN_THE_POLICY_MINIMUM"
R_COVERAGE_BELOW_MIN = "TEMPORAL_COVERAGE_BELOW_THE_POLICY_MINIMUM"
R_NO_SAFE_FEATURES = "NO_FEATURE_COULD_BE_MEASURED_SAFELY"
R_NOT_A_VALIDATED_SHOT = ("MEASURED_GEOMETRY_ONLY_NO_VALIDATED_SHOT_EVIDENCE_AND_NO_SHOT_"
                          "TYPE_IS_IMPLIED_BY_ANY_VALUE_IN_THIS_RECORD")
R_LEFT_RIGHT_RESTRICTED = "LEFT_RIGHT_DEPENDENT_FEATURES_ARE_RESTRICTED_BY_POLICY"
R_NON_FINITE_INPUT = "AN_INPUT_OBSERVATION_WAS_NOT_FINITE_AND_WAS_DISCARDED"

REASON_CODES = (
    R_DISABLED, R_POLICY_NOT_MEASURED, R_COMPONENT_FAILED, R_NO_EVENT,
    R_EVENT_NOT_A_CANDIDATE, R_EVENT_MALFORMED, R_NO_SHUTTLE_OBS, R_NO_RACKET_OBS,
    R_NO_ATTRIBUTION, R_ATTRIBUTION_AMBIGUOUS, R_POSE_BELOW_GATE, R_COURT_INVALID,
    R_INSUFFICIENT_PRE, R_INSUFFICIENT_POST, R_COVERAGE_BELOW_MIN, R_NO_SAFE_FEATURES,
    R_NOT_A_VALIDATED_SHOT, R_LEFT_RIGHT_RESTRICTED, R_NON_FINITE_INPUT)

# ==================================================================== units
U_PIXELS = "pixels"
U_PIXELS_PER_SECOND = "pixels_per_second"
U_PIXELS_PER_SECOND2 = "pixels_per_second_squared"
U_DEGREES = "degrees"
U_FRAMES = "frames"
U_SECONDS = "seconds"
U_METERS = "meters"
U_METERS_PER_SECOND = "meters_per_second"
U_RATIO = "ratio"
U_COUNT = "count"
U_HZ = "hertz"
UNITS = (U_PIXELS, U_PIXELS_PER_SECOND, U_PIXELS_PER_SECOND2, U_DEGREES, U_FRAMES,
         U_SECONDS, U_METERS, U_METERS_PER_SECOND, U_RATIO, U_COUNT, U_HZ, None)

# ==================================================================== forbidden output
# Shot-type vocabulary. These may never appear as a value this layer produces. A test
# scans this module's source with this tuple EXCISED first, so the declaration below does
# not trip the check it defines - the same self-reference trap that has bitten this
# project four times already.
FORBIDDEN_SHOT_LABELS = ("CLEAR", "DROP", "SMASH", "DRIVE", "LIFT", "NET_SHOT",
                         "FOREHAND", "BACKHAND", "SERVE")
# Left/right-dependent quantities the corpus cannot support: whole-person mirroring is
# documented at roughly 13% and the pose gate permits no upper-limb feature at any level.
RESTRICTED_FEATURES = ("left_arm_velocity", "right_arm_velocity", "left_wrist_trajectory",
                       "right_wrist_trajectory", "racket_hand", "handedness",
                       "stroke_side")
RESTRICTION_TAG = "NOT_RELIABLE_LEFT_RIGHT"


class ShotFeatureError(ValueError):
    """A violation of the feature contract. Never caught to continue."""


def _finite(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _f(v) -> Optional[float]:
    return float(v) if _finite(v) else None


def _round(v, n=6) -> Optional[float]:
    return None if v is None else round(float(v), n)


# ==================================================================== the feature cell
def feature(value, unit, state: str = MEASURED, note: str = "",
            metric_value=None, metric_unit=None) -> dict:
    """
    ONE FEATURE, with its unit and its state attached rather than implied.

    A bare number cannot say whether it is pixels or metres, whether it was measured or
    imputed, or whether the thing it describes was ever validated. Every feature in this
    module is one of these, so a consumer that ignores `state` has to ignore it on purpose.

    `metric_value` is ADDITIVE. A metric conversion never replaces the raw measurement:
    the pixel value is what was observed and the metre value is what a homography says it
    means, and only one of those survives a bad homography.
    """
    if state not in VALUE_STATES:
        raise ShotFeatureError(f"unknown feature state {state!r}")
    if unit not in UNITS:
        raise ShotFeatureError(f"unknown unit {unit!r}")
    if state != MEASURED and value is not None:
        raise ShotFeatureError(
            f"a feature in state {state} carries a value {value!r}. A non-measured "
            f"feature with a number in it is exactly how an imputed value gets consumed "
            f"as an observation.")
    if value is not None and not _finite(value):
        raise ShotFeatureError(f"non-finite feature value {value!r}")
    if metric_value is not None and not _finite(metric_value):
        raise ShotFeatureError(f"non-finite metric value {metric_value!r}")
    out = {"value": _round(value), "unit": unit, "state": state}
    if note:
        out["note"] = note
    if metric_value is not None:
        out["metric_value"] = _round(metric_value)
        out["metric_unit"] = metric_unit
    return out


def unavailable(unit, note: str) -> dict:
    return feature(None, unit, UNAVAILABLE, note)


def missing(unit, note: str) -> dict:
    return feature(None, unit, MISSING, note)


def ambiguous(unit, note: str) -> dict:
    return feature(None, unit, AMBIGUOUS, note)


# ==================================================================== policy
@dataclasses.dataclass
class ShotFeaturePolicy:
    """
    Resolved configuration. Every calibrated value ships null and `usable()` is false until
    one is supplied deliberately, so an uncalibrated window cannot decide what a shot is.
    """
    enabled: bool = False
    mode: str = "experimental"
    action: str = "observe"
    policy_version: str = POLICY_VERSION
    pre_window_seconds: Optional[float] = None
    post_window_seconds: Optional[float] = None
    min_pre_observations: Optional[int] = None
    min_post_observations: Optional[int] = None
    min_temporal_coverage: Optional[float] = None
    default_fps: float = 30.0
    max_retained_frames: int = 240
    max_active_events: int = 8
    emit_metric_when_court_valid: bool = True
    require_attribution_for_player_features: bool = True

    REQUIRED = ("pre_window_seconds", "post_window_seconds", "min_pre_observations",
                "min_post_observations", "min_temporal_coverage")

    @classmethod
    def from_dict(cls, cfg: Optional[dict]) -> "ShotFeaturePolicy":
        p = cls()
        for k, v in (cfg or {}).items():
            if not hasattr(p, k):
                raise ShotFeatureError(f"unknown shot_feature_extraction key {k!r}")
            setattr(p, k, v)
        return p

    def missing_required(self) -> List[str]:
        return [k for k in self.REQUIRED if getattr(self, k) is None]

    def usable(self) -> bool:
        return bool(self.enabled) and not self.missing_required()

    def to_dict(self) -> dict:
        return {f.name: getattr(self, f.name) for f in dataclasses.fields(self)}


# ==================================================================== observations
@dataclasses.dataclass(frozen=True)
class Observation:
    """One frame's worth of the things this layer reads. Immutable and self-describing."""
    frame_index: int
    timestamp_seconds: float
    shuttle_bbox: Optional[Tuple[float, float, float, float]]
    racket_bboxes: Tuple[Tuple[float, float, float, float], ...]
    players: Tuple[dict, ...]
    court_valid: bool
    homography: Optional[Tuple[Tuple[float, ...], ...]]

    @staticmethod
    def from_record(rec: dict) -> Optional["Observation"]:
        """
        Build one observation from a perception record, discarding anything non-finite.

        A non-finite box is dropped rather than repaired: an out-of-frame coordinate is a
        real thing a tracker produces and is kept, but a NaN is not a coordinate at all.
        """
        fi = rec.get("frame_index")
        ts = rec.get("timestamp_seconds")
        if not isinstance(fi, int) or fi < 0 or not _finite(ts):
            return None
        sh = rec.get("shuttle")
        sbox = None
        if isinstance(sh, dict) and _box(sh.get("bbox")):
            sbox = tuple(float(v) for v in sh["bbox"])
        rboxes = tuple(tuple(float(v) for v in r["bbox"])
                       for r in (rec.get("rackets") or [])
                       if isinstance(r, dict) and _box(r.get("bbox")))
        players = tuple(p for p in (rec.get("players") or [])
                        if isinstance(p, dict) and _box(p.get("bbox")))
        court = rec.get("court") or {}
        valid = bool(court.get("valid"))
        H = court.get("homography_image_to_court")
        hom = None
        if valid and isinstance(H, (list, tuple)) and len(H) == 3:
            rows = [tuple(float(v) for v in row) for row in H
                    if isinstance(row, (list, tuple)) and len(row) == 3
                    and all(_finite(v) for v in row)]
            hom = tuple(rows) if len(rows) == 3 else None
        return Observation(int(fi), float(ts), sbox, rboxes, players, valid, hom)


def _box(b) -> bool:
    return (isinstance(b, (list, tuple)) and len(b) == 4 and all(_finite(v) for v in b)
            and float(b[2]) > float(b[0]) and float(b[3]) > float(b[1]))


def _centre(b) -> Tuple[float, float]:
    return ((b[0] + b[2]) / 2.0, (b[1] + b[3]) / 2.0)


def _diag(b) -> float:
    return math.hypot(b[2] - b[0], b[3] - b[1])


def _dist(a, b) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


def _gap_to_box(pt, b) -> float:
    """Distance from a point to the nearest boundary of a box; 0 when inside."""
    dx = max(b[0] - pt[0], 0.0, pt[0] - b[2])
    dy = max(b[1] - pt[1], 0.0, pt[1] - b[3])
    return math.hypot(dx, dy)


def _project(pt, H) -> Optional[Tuple[float, float]]:
    """Image point -> court point. Returns None rather than a guess when H degenerates."""
    if H is None:
        return None
    x, y = pt
    den = H[2][0] * x + H[2][1] * y + H[2][2]
    if not _finite(den) or abs(den) < 1e-9:
        return None
    cx = (H[0][0] * x + H[0][1] * y + H[0][2]) / den
    cy = (H[1][0] * x + H[1][1] * y + H[1][2]) / den
    return (cx, cy) if _finite(cx) and _finite(cy) else None


# BWF singles/doubles court, metres. Used ONLY for distance-to-line features and only
# when a validated homography exists.
COURT_LENGTH_M = 13.4
COURT_WIDTH_M = 6.1
NET_Y_M = COURT_LENGTH_M / 2.0


# ==================================================================== the extractor
class ShotFeatureExtractor:
    """
    One instance per video. Frame-synchronous, streaming, CPU-only, deterministic.

    Bounded by construction: observations live in a `deque(maxlen=)` and the active-event
    map is capped, so a long match cannot grow either. Nothing here reads global state and
    nothing here writes any.
    """

    def __init__(self, cfg: Optional[dict] = None):
        self.policy = ShotFeaturePolicy.from_dict(cfg)
        cap = max(1, int(self.policy.max_retained_frames))
        self._obs: "collections.deque[Observation]" = collections.deque(maxlen=cap)
        self._by_frame: Dict[int, Observation] = {}
        self._events: "collections.OrderedDict[str, dict]" = collections.OrderedDict()
        self.frames_seen = 0
        self.events_seen = 0
        self.records_emitted = 0
        self.status_counts = collections.Counter({k: 0 for k in FEATURE_STATUSES})
        self.reason_counts: collections.Counter = collections.Counter()
        self.unavailable_counts: collections.Counter = collections.Counter()
        self.max_retained = 0
        self.max_active_events = 0
        self.extraction_failures = 0

    # ---------------------------------------------------------------- ingest
    def observe(self, rec: dict) -> None:
        """Record one frame. Never raises on a malformed record; it simply keeps nothing."""
        self.frames_seen += 1
        # the frame the next extract() is emitted ON (the pipeline observes, then extracts)
        if isinstance(rec, dict):
            self._emit_frame = rec.get("frame_index")
            self._emit_court_valid = bool((rec.get("court") or {}).get("valid"))
        ob = Observation.from_record(rec)
        if ob is None:
            self.reason_counts[R_NON_FINITE_INPUT] += 1
            return
        if self._obs and ob.frame_index == self._obs[-1].frame_index:
            # A duplicate frame index is one physical frame delivered twice. The later copy
            # replaces the earlier rather than doubling the observation count, because an
            # inflated count would inflate temporal coverage.
            self._by_frame.pop(self._obs[-1].frame_index, None)
            self._obs.pop()
        while len(self._obs) == self._obs.maxlen and self._obs:
            self._by_frame.pop(self._obs[0].frame_index, None)
            self._obs.popleft()
        self._obs.append(ob)
        self._by_frame[ob.frame_index] = ob
        self.max_retained = max(self.max_retained, len(self._obs))
        # expire anything the deque dropped, so the index cannot outlive the buffer
        live = {o.frame_index for o in self._obs}
        for k in [k for k in self._by_frame if k not in live]:
            self._by_frame.pop(k, None)

    # ---------------------------------------------------------------- extract
    def extract(self, event: Optional[dict], fps: Optional[float] = None) -> dict:
        """
        Produce one feature record for one contact event candidate.

        FAIL-CLOSED. Any exception inside becomes a structured UNAVAILABLE record with
        `SHOT_FEATURE_EXTRACTION_COMPONENT_FAILED`; nothing propagates to the pipeline and
        no upstream field is touched.
        """
        try:
            rec = self._extract(event, fps)
        except Exception as exc:                                      # noqa: BLE001
            self.extraction_failures += 1
            rec = self._empty(UNAVAILABLE, [R_COMPONENT_FAILED],
                              event_id=(event or {}).get("event_id"))
            rec["quality"]["extraction_error"] = type(exc).__name__
        self.records_emitted += 1
        self.status_counts[rec["feature_status"]] += 1
        for r in rec["reason_codes"]:
            self.reason_counts[r] += 1
        for u in rec["unavailable_features"]:
            self.unavailable_counts[u] += 1
        self.max_active_events = max(self.max_active_events, len(self._events))
        return rec

    # ---------------------------------------------------------------- empty record
    def _empty(self, status: str, reasons: Sequence[str],
               event_id=None, provenance: Optional[dict] = None,
               unavailable_features: Sequence[str] = ()) -> dict:
        """The SAME SHAPE always. A consumer never has to ask whether a key exists."""
        codes = sorted(set(list(reasons) + [R_NOT_A_VALIDATED_SHOT,
                                            R_LEFT_RIGHT_RESTRICTED]))
        return {
            "schema_version": SCHEMA_VERSION,
            "policy_version": self.policy.policy_version,
            "event_id": event_id,
            "feature_status": status,
            "feature_provenance": provenance or {
                "contact_event": MISSING, "attribution": MISSING, "court": MISSING,
                "pose": MISSING, "racket": MISSING, "shuttle": MISSING},
            "temporal": {}, "spatial": {}, "motion": {}, "racket_geometry": {},
            "shuttle_geometry": {}, "player_geometry": {}, "court_geometry": {},
            "quality": {
                "contact_event_status": MISSING, "attribution_status": MISSING,
                "pose_status": MISSING, "court_status": MISSING,
                "shuttle_observation_coverage": None, "racket_observation_coverage": None,
                "temporal_observation_coverage": None,
                "feature_completeness_ratio": 0.0,
                "ambiguous_feature_count": 0,
                "unavailable_feature_count": len(unavailable_features),
                "not_a_confidence_score":
                    "every value in this block is a coverage or a count. None of them is "
                    "calibrated and none of them is a confidence.",
            },
            "restricted_features": {name: RESTRICTION_TAG
                                    for name in RESTRICTED_FEATURES},
            "unavailable_features": sorted(set(unavailable_features)),
            "ambiguities": [],
            "reason_codes": codes,
        }

    # ---------------------------------------------------------------- the real work
    def _extract(self, event: Optional[dict], fps: Optional[float]) -> dict:
        if not self.policy.enabled:
            return self._empty(UNAVAILABLE, [R_DISABLED])
        if self.policy.missing_required():
            return self._empty(UNAVAILABLE, [R_POLICY_NOT_MEASURED])
        if not isinstance(event, dict):
            return self._empty(UNAVAILABLE, [R_NO_EVENT])
        status = event.get("status")
        eid = event.get("event_id")
        if status is None or not isinstance(eid, str):
            return self._empty(UNAVAILABLE, [R_EVENT_MALFORMED], event_id=eid)
        if status != CONTACT_EVENT_CANDIDATE:
            # AMBIGUOUS events still yield side-agnostic geometry; anything else does not.
            if status != AMBIGUOUS:
                return self._empty(UNAVAILABLE, [R_EVENT_NOT_A_CANDIDATE], event_id=eid)
        self.events_seen += 1
        self._events[eid] = {"status": status}
        while len(self._events) > max(1, int(self.policy.max_active_events)):
            self._events.popitem(last=False)

        peak = event.get("peak_frame")
        start = event.get("start_frame", peak)
        end = event.get("end_frame", peak)
        if not all(isinstance(v, int) for v in (peak, start, end)) or not start <= peak <= end:
            return self._empty(UNAVAILABLE, [R_EVENT_MALFORMED], event_id=eid)

        rate = self._frame_rate(fps)
        pre_frames = int(round(self.policy.pre_window_seconds * rate))
        post_frames = int(round(self.policy.post_window_seconds * rate))
        lo, hi = peak - pre_frames, peak + post_frames
        window = [o for o in self._obs if lo <= o.frame_index <= hi]
        pre = [o for o in window if o.frame_index < peak]
        post = [o for o in window if o.frame_index > peak]
        at = self._by_frame.get(peak)

        reasons: List[str] = []
        unavail: List[str] = []
        ambig: List[dict] = []

        # ---------------- eligibility, per input
        court_status = (COURT_VALID if at is not None and at.court_valid and at.homography
                        else COURT_INVALID)
        # THE EMITTING FRAME. This record is attached to the frame being processed, and the
        # schema's court invariant is judged on THAT frame: no metric court feature on a frame
        # whose own court is invalid. An event whose peak frame had a valid court but is
        # emitted on a frame without one (heldout_compilation_560, f21413) withholds its court
        # features - it used to raise SchemaError and stop the whole perception run.
        withheld_at_emission = (court_status == COURT_VALID and
                                getattr(self, "_emit_court_valid", None) is False)
        if withheld_at_emission:
            court_status = COURT_INVALID
        if court_status == COURT_INVALID:
            reasons.append(R_COURT_INVALID)
        shuttle_obs = [o for o in window if o.shuttle_bbox is not None]
        racket_obs = [o for o in window if o.racket_bboxes]
        if not shuttle_obs:
            reasons.append(R_NO_SHUTTLE_OBS)
        if not racket_obs:
            reasons.append(R_NO_RACKET_OBS)
        attr = self._attribution_state(event)
        if attr["state"] == ATTRIBUTION_UNAVAILABLE:
            reasons.append(R_NO_ATTRIBUTION)
        elif attr["state"] == ATTRIBUTION_AMBIGUOUS:
            reasons.append(R_ATTRIBUTION_AMBIGUOUS)
            ambig.append({"feature_family": "player_geometry",
                          "why": "the attributed player is AMBIGUOUS upstream, so naming "
                                 "one would resolve an ambiguity this layer did not "
                                 "measure"})
        pose_state = self._pose_state(at, attr)

        n_pre, n_post = len(pre), len(post)
        expected = max(1, pre_frames + post_frames + 1)
        coverage = len(window) / float(expected)
        if n_pre < int(self.policy.min_pre_observations):
            reasons.append(R_INSUFFICIENT_PRE)
        if n_post < int(self.policy.min_post_observations):
            reasons.append(R_INSUFFICIENT_POST)
        if coverage < float(self.policy.min_temporal_coverage):
            reasons.append(R_COVERAGE_BELOW_MIN)

        # ---------------- families
        temporal = self._temporal(event, at, peak, start, end, rate, pre_frames,
                                  post_frames, window, n_pre, n_post, coverage)
        motion = self._motion(pre, post, at, peak, court_status)
        shuttle_geom, contact_state = self._shuttle_geometry(window, at, peak, court_status)
        racket_geom = self._racket_geometry(window, at, racket_obs, rate)
        player_geom = self._player_geometry(at, attr, window, rate)
        pose_feats = self._pose_features(at, attr, pose_state)
        court_geom = self._court_geometry(at, attr, court_status)
        spatial = self._spatial(at, attr, court_status)

        families = {"temporal": temporal, "spatial": spatial, "motion": motion,
                    "racket_geometry": racket_geom, "shuttle_geometry": shuttle_geom,
                    "player_geometry": {**player_geom, **pose_feats},
                    "court_geometry": court_geom}
        for fam, block in families.items():
            for name, cell in block.items():
                if isinstance(cell, dict) and cell.get("state") in (UNAVAILABLE, MISSING):
                    unavail.append(f"{fam}.{name}")
                elif isinstance(cell, dict) and cell.get("state") == AMBIGUOUS:
                    ambig.append({"feature": f"{fam}.{name}",
                                  "why": cell.get("note", "")})

        total = sum(len(b) for b in families.values())
        measured = sum(1 for b in families.values() for c in b.values()
                       if isinstance(c, dict) and c.get("state") == MEASURED)
        # AVAILABLE requires every family to have produced something AND no required
        # window shortfall. PARTIAL is the honest middle. UNAVAILABLE means nothing safe
        # could be measured - never "we hid it behind a confidence threshold".
        shortfall = {R_INSUFFICIENT_PRE, R_INSUFFICIENT_POST,
                     R_COVERAGE_BELOW_MIN} & set(reasons)
        if measured == 0:
            status_out = UNAVAILABLE
            reasons.append(R_NO_SAFE_FEATURES)
        elif measured == total and not shortfall:
            status_out = AVAILABLE
        else:
            status_out = PARTIAL

        provenance = {
            "contact_event": f"{status} event_id={eid} frames=[{start},{end}] peak={peak}",
            "attribution": attr["provenance"],
            "court": (f"{court_status}: valid at peak frame {peak} but not at the emitting "
                      f"frame {getattr(self, '_emit_frame', None)}, so court features are "
                      f"withheld" if withheld_at_emission
                      else f"{court_status} at frame {peak}"),
            "pose": pose_state["provenance"],
            "racket": (f"{len(racket_obs)} frame(s) with a racket detection in "
                       f"[{lo},{hi}]" if racket_obs else RACKET_UNAVAILABLE),
            "shuttle": (f"{len(shuttle_obs)} frame(s) with a shuttle detection in "
                        f"[{lo},{hi}]" if shuttle_obs else SHUTTLE_UNAVAILABLE),
            "source_frame_range": [lo, hi],
            "source_event_id": eid,
            "source_track_id": attr["track_id"],
            "observed_frames": sorted(o.frame_index for o in window),
        }
        out = self._empty(status_out, reasons, event_id=eid, provenance=provenance,
                          unavailable_features=unavail)
        out.update(families)
        out["quality"].update({
            "contact_event_status": status,
            "attribution_status": attr["state"],
            "pose_status": pose_state["status"],
            "court_status": court_status,
            "contact_evidence_status": contact_state,
            "shuttle_observation_coverage": _round(
                len(shuttle_obs) / float(expected), 4),
            "racket_observation_coverage": _round(len(racket_obs) / float(expected), 4),
            "temporal_observation_coverage": _round(coverage, 4),
            "feature_completeness_ratio": _round(measured / total, 4) if total else 0.0,
            "ambiguous_feature_count": len(ambig),
            "unavailable_feature_count": len(unavail),
            "frame_rate_source": self._rate_source(fps),
        })
        out["ambiguities"] = sorted(ambig, key=lambda a: str(sorted(a.items())))
        return out

    # ---------------------------------------------------------------- frame rate
    def _frame_rate(self, fps: Optional[float]) -> float:
        """
        Prefer the source's own rate, then a rate measured from the observed timestamps,
        then the declared default. Never assume 30.
        """
        if _finite(fps) and fps > 0:
            return float(fps)
        if len(self._obs) >= 2:
            a, b = self._obs[0], self._obs[-1]
            dt = b.timestamp_seconds - a.timestamp_seconds
            df = b.frame_index - a.frame_index
            if dt > 0 and df > 0:
                return df / dt
        return float(self.policy.default_fps)

    def _rate_source(self, fps: Optional[float]) -> str:
        if _finite(fps) and fps > 0:
            return "SOURCE_METADATA"
        if len(self._obs) >= 2:
            a, b = self._obs[0], self._obs[-1]
            if b.timestamp_seconds > a.timestamp_seconds and b.frame_index > a.frame_index:
                return "MEASURED_FROM_OBSERVED_TIMESTAMPS"
        return "POLICY_DEFAULT"

    # ---------------------------------------------------------------- upstream states
    def _attribution_state(self, event: dict) -> dict:
        """
        Read the attribution record WITHOUT trusting it.

        Even ATTRIBUTED is reported as ATTRIBUTION_NOT_VALIDATED, because the upstream
        layer's own model artefact records accuracy NOT_MEASURED. Player features are
        emitted under that state and labelled with it; they are never emitted as though
        the player were established.
        """
        node = event.get("attribution")
        if not isinstance(node, dict):
            return {"state": ATTRIBUTION_UNAVAILABLE, "track_id": None,
                    "provenance": ATTRIBUTION_UNAVAILABLE}
        st = node.get("status")
        tid = node.get("player_track_id")
        if st == "ATTRIBUTED" and isinstance(tid, int) and not isinstance(tid, bool):
            return {"state": ATTRIBUTION_NOT_VALIDATED, "track_id": tid,
                    "provenance": (f"upstream status ATTRIBUTED for track {tid}; that "
                                   f"layer's accuracy is NOT_MEASURED, so every player "
                                   f"feature below inherits NOT_VALIDATED")}
        if st == AMBIGUOUS:
            return {"state": ATTRIBUTION_AMBIGUOUS, "track_id": None,
                    "provenance": "upstream attribution is AMBIGUOUS"}
        return {"state": ATTRIBUTION_UNAVAILABLE, "track_id": None,
                "provenance": f"upstream attribution status {st!r}"}

    def _pose_state(self, at: Optional[Observation], attr: dict) -> dict:
        if at is None or attr["track_id"] is None:
            return {"status": POSE_UNAVAILABLE, "bucket": None, "available": False,
                    "provenance": POSE_UNAVAILABLE}
        p = self._player(at, attr["track_id"])
        pose = (p or {}).get("pose") or {}
        st = pose.get("status")
        if st in (None, "LOW", "FAILED", "UNAVAILABLE"):
            return {"status": st or POSE_UNAVAILABLE, "bucket": st,
                    "available": False,
                    "provenance": f"pose status {st!r} - below the gate, so pose features "
                                  f"are withheld rather than imputed"}
        return {"status": st, "bucket": st, "available": True,
                "provenance": f"pose status {st} for track {attr['track_id']}"}

    @staticmethod
    def _player(ob: Observation, track_id: Optional[int]) -> Optional[dict]:
        if track_id is None:
            return None
        for p in ob.players:
            if p.get("local_track_id") == track_id:
                return p
        return None

    # ---------------------------------------------------------------- A. temporal
    def _temporal(self, event, at, peak, start, end, rate, pre_frames, post_frames,
                  window, n_pre, n_post, coverage) -> dict:
        ts = at.timestamp_seconds if at is not None else None
        return {
            "event_frame": feature(peak, U_FRAMES),
            "event_timestamp": (feature(ts, U_SECONDS) if ts is not None else
                                missing(U_SECONDS, "no observation at the peak frame")),
            "pre_event_duration": feature(pre_frames / rate, U_SECONDS),
            "post_event_duration": feature(post_frames / rate, U_SECONDS),
            "event_span_frames": feature(end - start + 1, U_FRAMES),
            "observation_window_frames": feature(pre_frames + post_frames + 1, U_FRAMES),
            "observation_window_seconds": feature(
                (pre_frames + post_frames + 1) / rate, U_SECONDS),
            "frame_rate": feature(rate, U_HZ),
            "number_of_valid_pre_frames": feature(n_pre, U_COUNT),
            "number_of_valid_post_frames": feature(n_post, U_COUNT),
            "temporal_coverage_ratio": feature(coverage, U_RATIO),
        }

    # ---------------------------------------------------------------- B. motion
    def _motion(self, pre, post, at, peak, court_status) -> dict:
        """
        Shuttle motion from consecutive observed positions.

        Speed is only ever emitted in pixels per second, computed from REAL timestamps.
        A metric value appears beside it only when a validated homography projects both
        endpoints; it never replaces the pixel value, and a bad homography removes only
        the metric half.
        """
        pre_s = [o for o in pre if o.shuttle_bbox is not None]
        post_s = [o for o in post if o.shuttle_bbox is not None]
        note_pre = "fewer than two shuttle observations before the event"
        note_post = "fewer than two shuttle observations after the event"

        v_pre = self._segment(pre_s, court_status)
        v_post = self._segment(post_s, court_status)
        out: Dict[str, dict] = {}
        out["pre_contact_speed"] = (
            feature(v_pre["speed"], U_PIXELS_PER_SECOND, metric_value=v_pre["metric"],
                    metric_unit=U_METERS_PER_SECOND)
            if v_pre["speed"] is not None else unavailable(U_PIXELS_PER_SECOND, note_pre))
        out["post_contact_speed"] = (
            feature(v_post["speed"], U_PIXELS_PER_SECOND, metric_value=v_post["metric"],
                    metric_unit=U_METERS_PER_SECOND)
            if v_post["speed"] is not None else unavailable(U_PIXELS_PER_SECOND, note_post))
        if v_pre["speed"] is not None and v_post["speed"] is not None:
            out["speed_change"] = feature(v_post["speed"] - v_pre["speed"],
                                          U_PIXELS_PER_SECOND)
            out["speed_ratio"] = (
                feature(v_post["speed"] / v_pre["speed"], U_RATIO) if v_pre["speed"] > 0
                else unavailable(U_RATIO, "pre-contact speed is zero, so the ratio is "
                                          "undefined rather than infinite"))
            d = _angle_delta(v_pre["direction"], v_post["direction"])
            out["direction_change"] = (feature(d, U_DEGREES) if d is not None else
                                       unavailable(U_DEGREES, "a direction is undefined"))
        else:
            out["speed_change"] = unavailable(U_PIXELS_PER_SECOND, "one side is missing")
            out["speed_ratio"] = unavailable(U_RATIO, "one side is missing")
            out["direction_change"] = unavailable(U_DEGREES, "one side is missing")
        out["pre_contact_direction"] = (
            feature(v_pre["direction"], U_DEGREES) if v_pre["direction"] is not None
            else unavailable(U_DEGREES, note_pre))
        out["post_contact_direction"] = (
            feature(v_post["direction"], U_DEGREES) if v_post["direction"] is not None
            else unavailable(U_DEGREES, note_post))
        out["trajectory_length_pre"] = (
            feature(v_pre["length"], U_PIXELS) if v_pre["length"] is not None
            else unavailable(U_PIXELS, note_pre))
        out["trajectory_length_post"] = (
            feature(v_post["length"], U_PIXELS) if v_post["length"] is not None
            else unavailable(U_PIXELS, note_post))
        out["curvature_pre"] = (feature(v_pre["curvature"], U_DEGREES)
                                if v_pre["curvature"] is not None else
                                unavailable(U_DEGREES, "fewer than three observations"))
        out["curvature_post"] = (feature(v_post["curvature"], U_DEGREES)
                                 if v_post["curvature"] is not None else
                                 unavailable(U_DEGREES, "fewer than three observations"))
        out["acceleration_pre"] = (feature(v_pre["accel"], U_PIXELS_PER_SECOND2)
                                   if v_pre["accel"] is not None else
                                   unavailable(U_PIXELS_PER_SECOND2,
                                               "fewer than three observations"))
        out["acceleration_post"] = (feature(v_post["accel"], U_PIXELS_PER_SECOND2)
                                    if v_post["accel"] is not None else
                                    unavailable(U_PIXELS_PER_SECOND2,
                                                "fewer than three observations"))
        out["pre_observation_count"] = feature(len(pre_s), U_COUNT)
        out["post_observation_count"] = feature(len(post_s), U_COUNT)
        # A count of the observations a value rests on. NOT a confidence: it says how much
        # was seen, never how right it is.
        out["measurement_support"] = feature(len(pre_s) + len(post_s), U_COUNT)
        return out

    @staticmethod
    def _segment(obs: List[Observation], court_status: str) -> dict:
        out = {"speed": None, "metric": None, "direction": None, "length": None,
               "curvature": None, "accel": None}
        pts = [(_centre(o.shuttle_bbox), o.timestamp_seconds, o) for o in obs]
        if len(pts) < 2:
            return out
        total = 0.0
        speeds: List[float] = []
        for (p0, t0, _), (p1, t1, _) in zip(pts, pts[1:]):
            d = _dist(p0, p1)
            total += d
            dt = t1 - t0
            if dt > 0:
                speeds.append(d / dt)
        out["length"] = total
        if speeds:
            out["speed"] = sum(speeds) / len(speeds)
        (ax, ay), _, o_a = pts[0]
        (bx, by), _, o_b = pts[-1]
        if (bx - ax) or (by - ay):
            out["direction"] = math.degrees(math.atan2(by - ay, bx - ax)) % 360.0
        if court_status == COURT_VALID and o_a.homography is not None:
            ca, cb = _project((ax, ay), o_a.homography), _project((bx, by), o_b.homography)
            dt = pts[-1][1] - pts[0][1]
            if ca and cb and dt > 0:
                out["metric"] = _dist(ca, cb) / dt
        if len(pts) >= 3:
            angs = []
            for (p0, _, _), (p1, _, _), (p2, _, _) in zip(pts, pts[1:], pts[2:]):
                a1 = math.degrees(math.atan2(p1[1] - p0[1], p1[0] - p0[0]))
                a2 = math.degrees(math.atan2(p2[1] - p1[1], p2[0] - p1[0]))
                angs.append(abs(_angle_delta(a1 % 360.0, a2 % 360.0) or 0.0))
            out["curvature"] = sum(angs) / len(angs) if angs else None
        if len(speeds) >= 2:
            dt = pts[-1][1] - pts[0][1]
            if dt > 0:
                out["accel"] = (speeds[-1] - speeds[0]) / dt
        return out

    # ---------------------------------------------------------------- C. contact geometry
    def _shuttle_geometry(self, window, at, peak, court_status) -> Tuple[dict, str]:
        """
        Shuttle-to-racket geometry, and the status that stops it being read as proof.

        `contact_evidence_status` is MEASURED when the geometry was computed, and MEASURED
        means the DISTANCE was measured - not the contact. The repository's racket-head
        false positive produces a gap of exactly zero, indistinguishable from a real
        strike, so no value here may be promoted into a contact claim. There is
        deliberately no `confirmed_contact` key and no code path that could add one.
        """
        rows = [(o, _centre(o.shuttle_bbox), r) for o in window
                if o.shuttle_bbox is not None for r in o.racket_bboxes]
        if not rows:
            note = "no frame in the window carries both a shuttle and a racket detection"
            keys = ("shuttle_to_racket_centre_distance", "shuttle_to_racket_box_gap",
                    "shuttle_containment", "closest_approach_frame",
                    "closest_approach_distance", "normalised_position_x",
                    "normalised_position_y", "approach_direction", "departure_direction",
                    "pre_displacement_to_racket", "post_displacement_to_racket")
            return ({k: unavailable(U_PIXELS if "distance" in k or "displacement" in k
                                    else U_FRAMES if "frame" in k
                                    else U_DEGREES if "direction" in k
                                    else U_RATIO, note) for k in keys},
                    UNAVAILABLE)
        best = min(rows, key=lambda t: (_gap_to_box(t[1], t[2]), t[0].frame_index))
        ob, spt, rbox = best
        rc = _centre(rbox)
        gap = _gap_to_box(spt, rbox)
        diag = _diag(rbox) or 1.0
        w = (rbox[2] - rbox[0]) or 1.0
        h = (rbox[3] - rbox[1]) or 1.0
        pre_rows = [t for t in rows if t[0].frame_index < peak]
        post_rows = [t for t in rows if t[0].frame_index > peak]
        out = {
            "shuttle_to_racket_centre_distance": feature(_dist(spt, rc), U_PIXELS),
            "shuttle_to_racket_box_gap": feature(gap, U_PIXELS),
            "shuttle_to_racket_gap_normalised": feature(gap / diag, U_RATIO),
            "shuttle_containment": feature(1.0 if gap == 0.0 else 0.0, U_RATIO,
                                           note="1 = the shuttle centre lies inside the "
                                                "racket box. Containment is a geometric "
                                                "relation, not a contact."),
            "closest_approach_frame": feature(ob.frame_index, U_FRAMES),
            "closest_approach_distance": feature(gap, U_PIXELS),
            "normalised_position_x": feature((spt[0] - rbox[0]) / w, U_RATIO),
            "normalised_position_y": feature((spt[1] - rbox[1]) / h, U_RATIO),
            "approach_direction": self._dir_between(pre_rows, spt, U_DEGREES,
                                                    "no pre-event pair"),
            "departure_direction": self._dir_between([(ob, spt, rbox)] + post_rows, spt,
                                                     U_DEGREES, "no post-event pair"),
            "pre_displacement_to_racket": (
                feature(_gap_to_box(pre_rows[0][1], pre_rows[0][2]), U_PIXELS)
                if pre_rows else unavailable(U_PIXELS, "no pre-event observation")),
            "post_displacement_to_racket": (
                feature(_gap_to_box(post_rows[-1][1], post_rows[-1][2]), U_PIXELS)
                if post_rows else unavailable(U_PIXELS, "no post-event observation")),
        }
        return out, MEASURED

    @staticmethod
    def _dir_between(rows, ref, unit, note) -> dict:
        if len(rows) < 2:
            return unavailable(unit, note)
        a, b = rows[0][1], rows[-1][1]
        if a == b:
            return unavailable(unit, "the two endpoints coincide, so no direction exists")
        return feature(math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])) % 360.0, unit)

    # ---------------------------------------------------------------- D. racket
    def _racket_geometry(self, window, at, racket_obs, rate) -> dict:
        """
        Racket box geometry. Explicitly NOT racket orientation.

        A bounding box has an aspect ratio; a racket has a face angle. The first does not
        give the second, so `aspect_ratio` is published as a box property and nothing here
        infers a hand, a face direction or a stroke.
        """
        if at is None or not at.racket_bboxes:
            note = "no racket detection at the event frame"
            return {k: unavailable(u, note) for k, u in (
                ("bbox_width", U_PIXELS), ("bbox_height", U_PIXELS),
                ("bbox_diagonal", U_PIXELS), ("aspect_ratio", U_RATIO),
                ("centre_x", U_PIXELS), ("centre_y", U_PIXELS),
                ("frame_to_frame_displacement", U_PIXELS),
                ("velocity", U_PIXELS_PER_SECOND),
                ("detection_continuity", U_RATIO), ("observation_coverage", U_RATIO))}
        b = min(at.racket_bboxes, key=lambda r: (r[0], r[1]))
        c = _centre(b)
        prev = [o for o in window if o.frame_index < at.frame_index and o.racket_bboxes]
        disp, vel = None, None
        if prev:
            p = prev[-1]
            pb = min(p.racket_bboxes, key=lambda r: (r[0], r[1]))
            disp = _dist(c, _centre(pb))
            dt = at.timestamp_seconds - p.timestamp_seconds
            vel = disp / dt if dt > 0 else None
        n = len(window) or 1
        return {
            "bbox_width": feature(b[2] - b[0], U_PIXELS),
            "bbox_height": feature(b[3] - b[1], U_PIXELS),
            "bbox_diagonal": feature(_diag(b), U_PIXELS),
            "aspect_ratio": feature((b[2] - b[0]) / (b[3] - b[1]), U_RATIO,
                                    note="a BOX property. A bounding box has no "
                                         "orientation, so this is not racket orientation "
                                         "and implies no stroke."),
            "centre_x": feature(c[0], U_PIXELS),
            "centre_y": feature(c[1], U_PIXELS),
            "frame_to_frame_displacement": (feature(disp, U_PIXELS) if disp is not None
                                            else unavailable(U_PIXELS, "no earlier racket "
                                                                       "observation")),
            "velocity": (feature(vel, U_PIXELS_PER_SECOND) if vel is not None
                         else unavailable(U_PIXELS_PER_SECOND,
                                          "no earlier racket observation with a positive "
                                          "time delta")),
            "detection_continuity": feature(len(racket_obs) / n, U_RATIO),
            "observation_coverage": feature(len(racket_obs) / n, U_RATIO),
        }

    # ---------------------------------------------------------------- E. player
    def _player_geometry(self, at, attr, window, rate) -> dict:
        """
        Side-agnostic player geometry, and only when an attribution names a track.

        Every value carries NOT_VALIDATED through `quality.attribution_status`: the player
        is a candidate, not an established hitter. Left/right quantities are not computed
        at all - they appear in `restricted_features` with the tag and nowhere else.
        """
        keys = (("bbox_width", U_PIXELS), ("bbox_height", U_PIXELS),
                ("centre_x", U_PIXELS), ("centre_y", U_PIXELS),
                ("velocity", U_PIXELS_PER_SECOND), ("displacement", U_PIXELS),
                ("player_to_racket_normalised_distance", U_RATIO),
                ("player_to_shuttle_normalised_distance", U_RATIO))
        if attr["state"] == ATTRIBUTION_AMBIGUOUS:
            return {k: ambiguous(u, "attribution is AMBIGUOUS upstream") for k, u in keys}
        p = self._player(at, attr["track_id"]) if at is not None else None
        if p is None:
            return {k: unavailable(u, "no attributed player observation at the event "
                                      "frame") for k, u in keys}
        b = tuple(float(v) for v in p["bbox"])
        c = _centre(b)
        height = (b[3] - b[1]) or 1.0
        prev = [o for o in window if o.frame_index < at.frame_index
                and self._player(o, attr["track_id"]) is not None]
        disp = vel = None
        if prev:
            q = prev[-1]
            pc = _centre(tuple(float(v) for v in self._player(q, attr["track_id"])["bbox"]))
            disp = _dist(c, pc)
            dt = at.timestamp_seconds - q.timestamp_seconds
            vel = disp / dt if dt > 0 else None
        rb = min(at.racket_bboxes, key=lambda r: (r[0], r[1])) if at.racket_bboxes else None
        out = {
            "bbox_width": feature(b[2] - b[0], U_PIXELS),
            "bbox_height": feature(height, U_PIXELS),
            "centre_x": feature(c[0], U_PIXELS),
            "centre_y": feature(c[1], U_PIXELS),
            "velocity": (feature(vel, U_PIXELS_PER_SECOND) if vel is not None
                         else unavailable(U_PIXELS_PER_SECOND, "no earlier observation "
                                                               "of this track")),
            "displacement": (feature(disp, U_PIXELS) if disp is not None
                             else unavailable(U_PIXELS, "no earlier observation")),
            "player_to_racket_normalised_distance": (
                feature(_gap_to_box(_centre(rb), b) / height, U_RATIO) if rb is not None
                else unavailable(U_RATIO, "no racket at the event frame")),
            "player_to_shuttle_normalised_distance": (
                feature(_gap_to_box(_centre(at.shuttle_bbox), b) / height, U_RATIO)
                if at.shuttle_bbox is not None
                else unavailable(U_RATIO, "no shuttle at the event frame")),
        }
        return out

    # ---------------------------------------------------------------- F. pose
    def _pose_features(self, at, attr, pose_state) -> dict:
        keys = (("pose_visible_keypoints", U_COUNT), ("pose_coverage", U_RATIO),
                ("pose_body_extent_x", U_PIXELS), ("pose_body_extent_y", U_PIXELS),
                ("pose_confidence_mean", U_RATIO))
        if not pose_state["available"]:
            return {k: unavailable(u, pose_state["provenance"]) for k, u in keys}
        p = self._player(at, attr["track_id"])
        kps = ((p or {}).get("pose") or {}).get("keypoints") or []
        good = [k for k in kps if isinstance(k, dict) and _finite(k.get("x"))
                and _finite(k.get("y")) and _finite(k.get("confidence"))]
        if not good:
            return {k: unavailable(u, "pose status permits use but no finite keypoint "
                                      "exists") for k, u in keys}
        xs = [k["x"] for k in good]
        ys = [k["y"] for k in good]
        return {
            "pose_visible_keypoints": feature(len(good), U_COUNT),
            "pose_coverage": feature(len(good) / float(len(kps) or 1), U_RATIO),
            "pose_body_extent_x": feature(max(xs) - min(xs), U_PIXELS),
            "pose_body_extent_y": feature(max(ys) - min(ys), U_PIXELS),
            "pose_confidence_mean": feature(
                sum(k["confidence"] for k in good) / len(good), U_RATIO,
                note="a mean of detector confidences. NOT calibrated and NOT a "
                     "probability that the pose is correct."),
        }

    # ---------------------------------------------------------------- G. court
    def _court_geometry(self, at, attr, court_status) -> dict:
        keys = (("event_court_x", U_METERS), ("event_court_y", U_METERS),
                ("player_court_x", U_METERS), ("player_court_y", U_METERS),
                ("shuttle_court_x", U_METERS), ("shuttle_court_y", U_METERS),
                ("distance_to_net", U_METERS), ("distance_to_nearest_sideline", U_METERS),
                ("distance_to_nearest_baseline", U_METERS))
        if court_status != COURT_VALID or at is None:
            return {k: unavailable(u, "no validated homography at the event frame, so no "
                                      "metric court feature may be produced. Near/far "
                                      "court position is deliberately not guessed.")
                    for k, u in keys}
        H = at.homography
        out: Dict[str, dict] = {}
        ref = None
        if at.shuttle_bbox is not None:
            ref = _project(_centre(at.shuttle_bbox), H)
        sh = ref
        pl = None
        p = self._player(at, attr["track_id"]) if attr["track_id"] is not None else None
        if p is not None:
            foot = p.get("foot_image_xy")
            pt = (tuple(float(v) for v in foot) if isinstance(foot, (list, tuple))
                  and len(foot) == 2 and all(_finite(v) for v in foot)
                  else _centre(tuple(float(v) for v in p["bbox"])))
            pl = _project(pt, H)
        if ref is None and pl is not None:
            ref = pl
        for name, val, idx in (("event_court_x", ref, 0), ("event_court_y", ref, 1),
                               ("player_court_x", pl, 0), ("player_court_y", pl, 1),
                               ("shuttle_court_x", sh, 0), ("shuttle_court_y", sh, 1)):
            out[name] = (feature(val[idx], U_METERS) if val is not None
                         else unavailable(U_METERS, "the source point is not available"))
        if ref is None:
            for k in ("distance_to_net", "distance_to_nearest_sideline",
                      "distance_to_nearest_baseline"):
                out[k] = unavailable(U_METERS, "no projectable reference point")
        else:
            out["distance_to_net"] = feature(abs(ref[1] - NET_Y_M), U_METERS)
            out["distance_to_nearest_sideline"] = feature(
                min(abs(ref[0]), abs(COURT_WIDTH_M - ref[0])), U_METERS)
            out["distance_to_nearest_baseline"] = feature(
                min(abs(ref[1]), abs(COURT_LENGTH_M - ref[1])), U_METERS)
        return out

    # ---------------------------------------------------------------- spatial
    def _spatial(self, at, attr, court_status) -> dict:
        if at is None:
            return {"event_image_x": missing(U_PIXELS, "no observation at the peak frame"),
                    "event_image_y": missing(U_PIXELS, "no observation at the peak frame"),
                    "frame_space": feature(None, None, UNAVAILABLE,
                                           "no observation at the peak frame")}
        pt = None
        src = None
        if at.shuttle_bbox is not None:
            pt, src = _centre(at.shuttle_bbox), "shuttle_detection"
        elif at.racket_bboxes:
            pt, src = _centre(min(at.racket_bboxes, key=lambda r: (r[0], r[1]))), \
                "racket_detection"
        if pt is None:
            return {"event_image_x": unavailable(U_PIXELS, "no shuttle or racket at the "
                                                           "event frame"),
                    "event_image_y": unavailable(U_PIXELS, "no shuttle or racket at the "
                                                           "event frame"),
                    "frame_space": feature(None, None, UNAVAILABLE, "no reference point")}
        return {"event_image_x": feature(pt[0], U_PIXELS, note=f"from {src}"),
                "event_image_y": feature(pt[1], U_PIXELS, note=f"from {src}"),
                "frame_space": feature(1.0, U_RATIO,
                                       note="image space. Metric court space appears in "
                                            "court_geometry and only with a validated "
                                            "homography.")}

    # ---------------------------------------------------------------- stats
    def stats(self) -> dict:
        n = max(1, self.records_emitted)
        return {
            "policy_version": self.policy.policy_version,
            "shot_feature_accuracy": "NOT_MEASURED",
            "accuracy_note":
                "this layer extracts geometry. Whether the underlying event is a real "
                "contact, whether the attributed player is the hitter, and whether these "
                "values predict anything are all unmeasured. Every rate below describes "
                "EXTRACTOR BEHAVIOUR, not correctness.",
            "shot_classification_performed": False,
            "frames_seen": int(self.frames_seen),
            "events_seen": int(self.events_seen),
            "records_emitted": int(self.records_emitted),
            "status_counts": {k: int(self.status_counts[k]) for k in FEATURE_STATUSES},
            "status_rates": {k: round(self.status_counts[k] / n, 4)
                             for k in FEATURE_STATUSES},
            "reason_counts": {k: int(v) for k, v in sorted(self.reason_counts.items())},
            "top_unavailable_features": {k: int(v) for k, v in sorted(
                self.unavailable_counts.items(), key=lambda kv: (-kv[1], kv[0]))[:12]},
            "extraction_failures": int(self.extraction_failures),
            "max_retained_observations": int(self.max_retained),
            "retained_capacity": int(self._obs.maxlen or 0),
            "observations_bounded": len(self._obs) <= (self._obs.maxlen or 0),
            "max_active_events": int(self.max_active_events),
            "active_event_capacity": int(self.policy.max_active_events),
            "events_bounded": len(self._events) <= int(self.policy.max_active_events),
            "restricted_features": list(RESTRICTED_FEATURES),
            "forbidden_shot_labels_emitted": 0,
        }


def _angle_delta(a: Optional[float], b: Optional[float]) -> Optional[float]:
    """Smallest signed difference between two bearings, in [-180, 180]."""
    if a is None or b is None:
        return None
    return ((b - a + 180.0) % 360.0) - 180.0


def empty_record(reason: str = R_DISABLED) -> dict:
    """The record a disabled or failed layer would publish, if it published one."""
    return ShotFeatureExtractor({}).extract(None)
