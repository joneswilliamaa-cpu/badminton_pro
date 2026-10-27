"""
ShuttleSet22 -> the approved OPTION_B_12_FEATURE vector.

THE COORDINATE SYSTEM WAS MEASURED, NOT ASSUMED
    ShuttleSet22's hit/landing/player coordinates are CAMERA PIXELS (roughly 80..1224 by
    133..706 in a 1280x720 frame), not court coordinates. `homography.csv` publishes a
    3x3 matrix per match, and the README describes it only in prose, so its direction was
    tested rather than read off:

        H applied to the four camera-space court corners produces the SAME rectangle for
        every match - 300.2 x 660 - while H^-1 produces a non-rectangle. So H maps
        camera -> court, and every match lands in one shared frame.

    The published corner NAMES are unreliable: `downleft` and `downright` are swapped
    relative to `upleft`/`upright` in the corner columns. Taking them at face value
    measures a diagonal (725.07) and makes the court look the wrong shape. Corrected, the
    template is 300.2 wide by 660 long, an aspect ratio of 2.1985 against a real
    badminton court's 13.40/6.10 = 2.1967 - a 0.08% difference. The template is therefore
    metric, at about 49.2 units per metre.

NOTHING IS FABRICATED
    A feature that cannot be computed is absent. It is never 0, never the column mean and
    never a placeholder: a constant stands in for a measurement that was not made, and a
    model learns it as a signal. A record missing any of the twelve is rejected with the
    reason, and the rejection is reported.
"""
from __future__ import annotations

import collections
import csv
import io
import json
import math
import os
from typing import Any, Dict, List, Optional, Sequence

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ADAPTER_VERSION = "shuttleset22_adapter/2"

# The canonical court template H maps every match onto, in template units.
COURT_X_MIN, COURT_X_MAX = 27.4, 327.6
COURT_Y_MIN, COURT_Y_MAX = 150.0, 810.0
COURT_WIDTH = COURT_X_MAX - COURT_X_MIN           # 300.2
COURT_LENGTH = COURT_Y_MAX - COURT_Y_MIN          # 660.0
UNITS_PER_METRE = COURT_WIDTH / 6.10              # ~49.2
NET_Y_NORM = 0.5

FPS = 30.0

# The ten features OPTION_B_10_FEATURE names, in a fixed order. The order is part of
# the schema: a model checkpoint stores column positions, so reordering this tuple
# silently rewires every saved model.
TEN_FEATURE_NAMES = (
    "court_geometry.shuttle_court_x",
    "court_geometry.shuttle_court_y",
    "court_geometry.player_court_x",
    "court_geometry.player_court_y",
    "court_geometry.distance_to_net",
    "motion.pre_contact_speed",
    "motion.pre_contact_direction",
    "motion.post_contact_speed",
    "motion.post_contact_direction",
    "motion.direction_change",
)

# The twelve as originally approved. RETAINED, NOT DELETED: the decision to approve it
# was real, and a governance record that quietly loses a superseded option cannot explain
# why the current one exists.
TWELVE_FEATURE_NAMES = TEN_FEATURE_NAMES + (
    "shuttle_geometry.approach_direction",
    "shuttle_geometry.departure_direction",
)

# Neither of these may re-enter a ShuttleSet22 feature set. The reasons are measurements,
# recorded here so a later reader does not re-add them believing they were an oversight.
FORBIDDEN_FEATURES = {
    "shuttle_geometry.approach_direction": {
        "reason": "NOT_COMPUTABLE",
        "evidence": "In ShuttleSet22 stroke N's landing point IS stroke N+1's hit "
                    "point: 46,410 of 46,411 consecutive pairs are identical to the "
                    "digit (100.00%). The previous-landing-to-this-hit vector therefore "
                    "has zero length and no bearing exists.",
        "measured_rejections": 41761,
    },
    "shuttle_geometry.departure_direction": {
        "reason": "DUPLICATE",
        "evidence": "Reconstructs to the hit->landing bearing, which is exactly "
                    "motion.post_contact_direction. Two slots would carry one quantity "
                    "and a reader would count eleven independent signals where there "
                    "are ten.",
        "duplicate_of": "motion.post_contact_direction",
    },
}

# The five court-geometry features, exactly as recorded in
# reports/feature_strategy_decision.json under options.B_reduced_feature.variant_5.
# Taken from that record rather than composed here: the decision document is where the
# option was defined, and a second definition would be a second thing to keep in step.
FIVE_FEATURE_NAMES = (
    "court_geometry.shuttle_court_x",
    "court_geometry.shuttle_court_y",
    "court_geometry.player_court_x",
    "court_geometry.player_court_y",
    "court_geometry.distance_to_net",
)

STRATEGIES = {
    "OPTION_B_5_FEATURE": {
        "features": FIVE_FEATURE_NAMES,
        "schema_version": "shuttleset22_option_b_5/1",
        "feature_count": len(FIVE_FEATURE_NAMES),
        "computable_on_shuttleset22": True,
        "status": "REGISTERED_NOT_APPROVED",
        "definition": "the five directly-available court-geometry features, after the "
                      "per-match homography transform",
        "source_of_definition": "reports/feature_strategy_decision.json "
                                "-> options.B_reduced_feature.variant_5",
        "needs_no_predecessor": True,
        "serve_coverage": (
            "ZERO. It was expected to retain the serve classes because it needs no "
            "preceding stroke, but ShuttleSet22 records NO hit_x/hit_y for any serve "
            "- 4,083 of 4,083 rows, 100% - and both shuttle_court features come from "
            "those columns. B-5 therefore represents 16 classes, the same 16 as B-10."),
    },
    "OPTION_B_12_FEATURE": {
        "features": TWELVE_FEATURE_NAMES,
        "schema_version": "shuttleset22_option_b_12/1",
        "feature_count": len(TWELVE_FEATURE_NAMES),
        "computable_on_shuttleset22": False,
        "status": "SUPERSEDED_FOR_SHUTTLESET22",
        "approved_at_the_time": True,
        "not_computable_reason": (
            "Two of the twelve cannot be represented faithfully by ShuttleSet22: "
            "shuttle_geometry.approach_direction is undefined because the previous "
            "landing point and the current hit point are the same point, and "
            "shuttle_geometry.departure_direction duplicates "
            "motion.post_contact_direction. Building the twelve produced 1 usable "
            "vector from 51,278 strokes."),
        "superseded_by": "OPTION_B_10_FEATURE",
        "migration_note": (
            "OPTION_B_10_FEATURE is this strategy minus those two. The ten survivors are "
            "unchanged in definition and order, so a decision made about any of them "
            "under the twelve still holds. Only the two removed names change meaning: "
            "they go from 'approved' to 'not representable by this dataset'."),
        "historical_record": (
            "Approved by a named human before the corpus was built. It is retained so "
            "the record shows what was decided and why it stopped being buildable, not "
            "merely what is current."),
    },
    "OPTION_B_10_FEATURE": {
        "features": TEN_FEATURE_NAMES,
        "schema_version": "shuttleset22_option_b_10/1",
        "feature_count": len(TEN_FEATURE_NAMES),
        "computable_on_shuttleset22": True,
        "status": "CURRENT",
        "definition": ("the approved 12-feature strategy, minus the undefined "
                       "shuttle_geometry.approach_direction, minus the duplicate "
                       "shuttle_geometry.departure_direction"),
        "derived_from": "OPTION_B_12_FEATURE",
        "removed_features": sorted(FORBIDDEN_FEATURES),
        "usable_rows_measured": 41762,
    },
}

# What the pipeline uses by default. The training run reads the APPROVED strategy from
# the governance gate and does not rely on this.
FEATURE_SET = "OPTION_B_10_FEATURE"
FEATURE_NAMES = TEN_FEATURE_NAMES


class FeatureSetError(ValueError):
    """Refusal to build a feature set that misrepresents the corpus."""


def feature_names_for(strategy: str) -> tuple:
    """The declared feature order for a strategy. Unknown names are refused."""
    entry = STRATEGIES.get(strategy)
    if entry is None:
        raise FeatureSetError(
            f"{strategy!r} is not a known feature strategy; known: "
            f"{sorted(STRATEGIES)}")
    return tuple(entry["features"])


def validate_feature_set(strategy: str,
                         names: Optional[Sequence[str]] = None) -> Dict[str, Any]:
    """
    Check a feature set before anything is built from it.

    Refuses a forbidden name, a wrong count, a duplicate and a non-deterministic order.
    The independence check stays here rather than in the audit alone, because by the time
    the audit runs the vectors already exist.
    """
    entry = STRATEGIES.get(strategy)
    if entry is None:
        raise FeatureSetError(f"{strategy!r} is not a known feature strategy")
    names = tuple(names if names is not None else entry["features"])

    problems = []
    forbidden = [n for n in names if n in FORBIDDEN_FEATURES]
    if forbidden:
        problems.append(
            "forbidden features present: %s" % ", ".join(
                "%s (%s)" % (n, FORBIDDEN_FEATURES[n]["reason"]) for n in forbidden))
    if len(names) != entry["feature_count"]:
        problems.append("expected %d features, got %d"
                        % (entry["feature_count"], len(names)))
    if len(set(names)) != len(names):
        repeated = sorted({n for n in names if list(names).count(n) > 1})
        problems.append("repeated feature names: %s" % repeated)
    if names != tuple(entry["features"]):
        problems.append("feature order does not match the declared schema order; a "
                        "checkpoint stores column positions, so reordering silently "
                        "rewires every saved model")
    if not entry["computable_on_shuttleset22"]:
        problems.append("%s is not computable on ShuttleSet22: %s"
                        % (strategy, entry.get("not_computable_reason")))

    return {
        "strategy": strategy,
        "feature_names": list(names),
        "feature_count": len(names),
        "expected_count": entry["feature_count"],
        "forbidden_present": forbidden,
        "computable": entry["computable_on_shuttleset22"],
        "problems": problems,
        "valid": not problems,
    }


def require_valid(strategy: str) -> tuple:
    """The feature order for `strategy`, or a refusal naming every problem."""
    report = validate_feature_set(strategy)
    if not report["valid"]:
        raise FeatureSetError("%s cannot be built: %s"
                              % (strategy, "; ".join(report["problems"])))
    return tuple(report["feature_names"])

REJECTION_REASONS = (
    "MISSING_HIT_COORDINATE",
    "MISSING_PLAYER_COORDINATE",
    "MISSING_LANDING_COORDINATE",
    "FIRST_STROKE_OF_RALLY_NO_PREDECESSOR",
    "PREDECESSOR_INCOMPLETE",
    "MISSING_FRAME_NUMBER",
    "NON_FINITE_FEATURE",
    "NO_HOMOGRAPHY_FOR_MATCH",
    "APPROACH_DIRECTION_UNDEFINED_LANDING_EQUALS_HIT",
)


class AdapterError(RuntimeError):
    """Refusal to emit a vector that would misrepresent the data."""


def _number(value) -> Optional[float]:
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(out) or math.isinf(out) else out


def load_homographies(data_dir: str) -> Dict[str, List[List[float]]]:
    path = os.path.join(data_dir, "homography.csv")
    if not os.path.exists(path):
        raise AdapterError(
            f"{path} is absent. Without it every coordinate stays in camera pixels and "
            f"no court-frame feature can be computed.")
    out = {}
    with io.open(path, encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            try:
                out[row["video"]] = json.loads(row["homography_matrix"])
            except (KeyError, ValueError):
                continue
    return out


def to_court(matrix: Sequence[Sequence[float]], x: float,
             y: float) -> Optional[tuple]:
    """Camera pixels -> normalised court frame, origin at the far-left court corner."""
    a, b, c = matrix
    w = c[0] * x + c[1] * y + c[2]
    if not w or math.isnan(w) or math.isinf(w):
        return None
    cx = (a[0] * x + a[1] * y + a[2]) / w
    cy = (b[0] * x + b[1] * y + b[2]) / w
    if math.isnan(cx) or math.isnan(cy):
        return None
    return ((cx - COURT_X_MIN) / COURT_WIDTH, (cy - COURT_Y_MIN) / COURT_LENGTH)


def _bearing(x0, y0, x1, y1) -> Optional[float]:
    dx, dy = x1 - x0, y1 - y0
    if dx == 0 and dy == 0:
        return None
    return math.degrees(math.atan2(dy, dx))


def _angle_difference(a: float, b: float) -> float:
    """Signed smallest difference, wrapped to (-180, 180]."""
    return (b - a + 180.0) % 360.0 - 180.0


def requires_predecessor(feature_names: Sequence[str]) -> bool:
    """
    Whether a feature set needs the preceding stroke.

    Only the motion and shuttle-geometry reconstructions do. Court geometry is measured
    at the contact itself, so a set built from it alone can describe a serve - the first
    stroke of a rally, which has no predecessor by definition.
    """
    return any(name.startswith(("motion.", "shuttle_geometry."))
               for name in feature_names)


def build_vector(record: dict, predecessor: Optional[dict],
                 matrix: Sequence[Sequence[float]],
                 feature_names: Sequence[str] = TEN_FEATURE_NAMES) -> Dict[str, Any]:
    """
    The twelve features for one stroke, or the reason there are none.

    `predecessor` is the previous stroke in the same rally. It is required: every
    pre-contact quantity is reconstructed from it, so the first stroke of a rally cannot
    have a vector. That exclusion removes every serve, which is a class-dependent loss
    and is reported rather than absorbed.
    """
    raw = record.get("_raw") or {}
    reasons = []
    wanted = tuple(feature_names)
    needs_motion = requires_predecessor(wanted)

    hx, hy = _number(raw.get("hit_x")), _number(raw.get("hit_y"))
    px, py = _number(raw.get("player_location_x")), _number(raw.get("player_location_y"))
    lx, ly = _number(raw.get("landing_x")), _number(raw.get("landing_y"))
    frame = _number(raw.get("frame_num"))

    if hx is None or hy is None:
        reasons.append("MISSING_HIT_COORDINATE")
    if px is None or py is None:
        reasons.append("MISSING_PLAYER_COORDINATE")
    # Landing, frame and the predecessor are required ONLY by the motion features. A
    # court-geometry set that demanded them would reject rows it can describe perfectly
    # well, and the rejection would look like a data limitation rather than a bug.
    if needs_motion:
        if lx is None or ly is None:
            reasons.append("MISSING_LANDING_COORDINATE")
        if frame is None:
            reasons.append("MISSING_FRAME_NUMBER")
        if predecessor is None:
            reasons.append("FIRST_STROKE_OF_RALLY_NO_PREDECESSOR")
    if reasons:
        return {"features": None, "rejection_reasons": reasons}

    if not needs_motion:
        hit = to_court(matrix, hx, hy)
        player = to_court(matrix, px, py)
        if hit is None or player is None:
            return {"features": None, "rejection_reasons": ["NON_FINITE_FEATURE"]}
        values = {
            "court_geometry.shuttle_court_x": hit[0],
            "court_geometry.shuttle_court_y": hit[1],
            "court_geometry.player_court_x": player[0],
            "court_geometry.player_court_y": player[1],
            "court_geometry.distance_to_net": abs(hit[1] - NET_Y_NORM) * 2.0,
        }
        selected = {name: values[name] for name in wanted if name in values}
        if len(selected) != len(wanted):
            missing = sorted(set(wanted) - set(selected))
            raise FeatureSetError(
                "no builder for %s under a predecessor-free feature set" % missing)
        for value in selected.values():
            if value is None or math.isnan(value) or math.isinf(value):
                return {"features": None,
                        "rejection_reasons": ["NON_FINITE_FEATURE"]}
        return {"features": selected, "rejection_reasons": []}

    praw = predecessor.get("_raw") or {}
    phx, phy = _number(praw.get("hit_x")), _number(praw.get("hit_y"))
    plx, ply = _number(praw.get("landing_x")), _number(praw.get("landing_y"))
    pframe = _number(praw.get("frame_num"))
    if None in (phx, phy, plx, ply, pframe):
        return {"features": None,
                "rejection_reasons": ["PREDECESSOR_INCOMPLETE"]}

    hit = to_court(matrix, hx, hy)
    player = to_court(matrix, px, py)
    landing = to_court(matrix, lx, ly)
    prev_hit = to_court(matrix, phx, phy)
    prev_landing = to_court(matrix, plx, ply)
    if None in (hit, player, landing, prev_hit, prev_landing):
        return {"features": None, "rejection_reasons": ["NON_FINITE_FEATURE"]}

    # Seconds between the predecessor's contact and this one. Guarded: a non-positive
    # interval would make speed infinite or negative, and both are measurement failures
    # rather than fast strokes.
    dt_pre = (frame - pframe) / FPS
    if dt_pre <= 0:
        return {"features": None, "rejection_reasons": ["NON_FINITE_FEATURE"]}

    pre_speed = math.hypot(hit[0] - prev_hit[0], hit[1] - prev_hit[1]) / dt_pre
    pre_dir = _bearing(prev_hit[0], prev_hit[1], hit[0], hit[1])
    post_dir = _bearing(hit[0], hit[1], landing[0], landing[1])
    if pre_dir is None or post_dir is None:
        return {"features": None, "rejection_reasons": ["NON_FINITE_FEATURE"]}

    # Post-contact speed uses the same interval: ShuttleSet gives no landing TIME, so the
    # flight duration is unknown. Using the stroke-to-stroke interval makes this a
    # displacement rate over a known window rather than a fabricated flight time.
    post_speed = math.hypot(landing[0] - hit[0], landing[1] - hit[1]) / dt_pre

    values = {
        "court_geometry.shuttle_court_x": hit[0],
        "court_geometry.shuttle_court_y": hit[1],
        "court_geometry.player_court_x": player[0],
        "court_geometry.player_court_y": player[1],
        "court_geometry.distance_to_net": abs(hit[1] - NET_Y_NORM) * 2.0,
        "motion.pre_contact_speed": pre_speed,
        "motion.pre_contact_direction": pre_dir,
        "motion.post_contact_speed": post_speed,
        "motion.post_contact_direction": post_dir,
        "motion.direction_change": _angle_difference(pre_dir, post_dir),
        # shuttle_geometry.approach_direction and .departure_direction are NOT emitted.
        # The first is undefined on this corpus and the second duplicates
        # post_contact_direction; see FORBIDDEN_FEATURES for the measurements.
    }
    selected = {name: values[name] for name in wanted if name in values}
    if len(selected) != len(wanted):
        missing = sorted(set(wanted) - set(selected))
        raise FeatureSetError("no builder for %s" % missing)
    for value in selected.values():
        if value is None or math.isnan(value) or math.isinf(value):
            return {"features": None, "rejection_reasons": ["NON_FINITE_FEATURE"]}
    return {"features": selected, "rejection_reasons": []}


def adapt(kept: Sequence[dict], data_dir: str,
          strategy: str = FEATURE_SET) -> Dict[str, Any]:
    """Build vectors for every kept stroke, grouped by rally so predecessors resolve."""
    feature_names = require_valid(strategy)
    homographies = load_homographies(data_dir)

    by_rally: Dict[Any, List[dict]] = collections.defaultdict(list)
    for record in kept:
        by_rally[(record["match_id"], record["set_file"],
                  record["source_rally_key"])].append(record)
    for key in by_rally:
        by_rally[key].sort(key=lambda r: _number(r.get("ball_round")) or 0.0)

    vectors, rejected = [], []
    reasons = collections.Counter()
    for key, rally in sorted(by_rally.items(), key=lambda kv: str(kv[0])):
        matrix = homographies.get(key[0])
        for index, record in enumerate(rally):
            if matrix is None:
                rejected.append(dict(record,
                                     rejection_reasons=["NO_HOMOGRAPHY_FOR_MATCH"]))
                reasons["NO_HOMOGRAPHY_FOR_MATCH"] += 1
                continue
            predecessor = rally[index - 1] if index > 0 else None
            built = build_vector(record, predecessor, matrix, feature_names)
            if built["features"] is None:
                rejected.append(dict(record,
                                     rejection_reasons=built["rejection_reasons"]))
                for reason in built["rejection_reasons"]:
                    reasons[reason] += 1
            else:
                vectors.append(dict(record, features=built["features"]))

    return {
        "vectors": vectors,
        "rejected": rejected,
        "rejection_reason_counts": dict(reasons),
        "input_count": len(kept),
        "vector_count": len(vectors),
        "rejected_count": len(rejected),
        "reconciles": len(vectors) + len(rejected) == len(kept),
        "adapter_version": ADAPTER_VERSION,
        "feature_set": strategy,
        "feature_names": list(feature_names),
        "requires_predecessor": requires_predecessor(feature_names),
        "nothing_fabricated": (
            "A feature that could not be computed is absent and the whole record is "
            "rejected with the reason. No value is imputed."),
    }


def schema_version_for(strategy: str) -> str:
    """The schema version a strategy stamps on its artifacts."""
    entry = STRATEGIES.get(strategy)
    if entry is None or not entry.get("schema_version"):
        raise FeatureSetError(
            f"{strategy!r} declares no schema_version; artifacts written under it could "
            f"not be told apart from another strategy's")
    return entry["schema_version"]


def feature_schema(vectors: Sequence[dict],
                   strategy: str = FEATURE_SET) -> Dict[str, Any]:
    """The Phase 1 feature schema, with observed ranges measured from the vectors."""
    units = {
        "court_geometry.shuttle_court_x": "court_widths (0=left sideline, 1=right)",
        "court_geometry.shuttle_court_y": "court_lengths (0=far baseline, 1=near)",
        "court_geometry.player_court_x": "court_widths",
        "court_geometry.player_court_y": "court_lengths",
        "court_geometry.distance_to_net": "half_court_lengths (0=at net, 1=baseline)",
        "motion.pre_contact_speed": "court_lengths_per_second",
        "motion.post_contact_speed": "court_lengths_per_second",
        "motion.pre_contact_direction": "degrees (-180, 180]",
        "motion.post_contact_direction": "degrees (-180, 180]",
        "motion.direction_change": "degrees (-180, 180]",
        "shuttle_geometry.approach_direction": "degrees (-180, 180]",
        "shuttle_geometry.departure_direction": "degrees (-180, 180]",
    }
    sources = {
        "court_geometry.shuttle_court_x": "hit_x via per-match homography",
        "court_geometry.shuttle_court_y": "hit_y via per-match homography",
        "court_geometry.player_court_x": "player_location_x via homography",
        "court_geometry.player_court_y": "player_location_y via homography",
        "court_geometry.distance_to_net": "derived from shuttle_court_y",
        "motion.pre_contact_speed": "previous hit -> this hit over frame_num delta",
        "motion.pre_contact_direction": "previous hit -> this hit bearing",
        "motion.post_contact_speed": "this hit -> this landing over frame_num delta",
        "motion.post_contact_direction": "this hit -> this landing bearing",
        "motion.direction_change": "signed difference of the two bearings",
        "shuttle_geometry.approach_direction": "previous landing -> this hit bearing",
        "shuttle_geometry.departure_direction": "this hit -> this landing bearing "
                                                "(IDENTICAL to post_contact_direction)",
    }
    names = feature_names_for(strategy)
    records = []
    for index, name in enumerate(names):
        values = [v["features"][name] for v in vectors if name in v["features"]]
        values_sorted = sorted(values)
        records.append({
            "feature_name": name,
            "feature_index": index,
            "data_type": "float",
            "unit": units[name],
            "coordinate_system": ("normalised court frame from the per-match homography"
                                  if name.startswith("court_geometry") else "derived"),
            "valid_range": "[-180, 180]" if "direction" in name or "change" in name
                           else "unbounded_non_negative" if "speed" in name
                           else "[0, 1] nominal; values outside mean play beyond the "
                                "court lines and are retained",
            "missing_value_policy": "ABSENT_RECORD_REJECTED_NEVER_IMPUTED",
            "extraction_source": sources[name],
            "validation_rule": "must be finite; record rejected if any of the twelve "
                               "is not",
            "observed_count": len(values),
            "observed_min": values_sorted[0] if values else None,
            "observed_max": values_sorted[-1] if values else None,
            "observed_median": (values_sorted[len(values_sorted) // 2]
                                if values else None),
        })
    return {
        "feature_schema_version": schema_version_for(strategy),
        "feature_set": strategy,
        "feature_count": len(names),
        "distinct_quantities": len(names),
        "removed_from_the_approved_twelve": {
            name: entry["reason"] for name, entry in FORBIDDEN_FEATURES.items()},
        "duplication_note": (
            "The two shuttle_geometry names were REMOVED, not kept as duplicates: "
            "approach_direction is undefined on this corpus and departure_direction "
            "duplicated motion.post_contact_direction. The ten that remain are "
            "measurably distinct."),
        "court_template": {
            "width_units": COURT_WIDTH, "length_units": COURT_LENGTH,
            "aspect_ratio": round(COURT_LENGTH / COURT_WIDTH, 4),
            "real_court_aspect_ratio": round(13.40 / 6.10, 4),
            "units_per_metre": round(UNITS_PER_METRE, 3),
            "derivation": ("H applied to the four camera-space corners yields the same "
                           "rectangle for all 58 matches. The published corner names "
                           "are swapped (downleft/downright), and correcting that gives "
                           "300.2 x 660 - within 0.1% of a real court's aspect ratio."),
        },
        "features": records,
    }
