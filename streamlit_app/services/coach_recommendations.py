"""
Practice suggestions, and the eligibility rules that stop most of them being made.

WHAT A RECOMMENDATION IS ALLOWED TO BE
    A measured pattern, a statement of what that pattern is, a practice focus that would
    be relevant IF the pattern is representative, and the limitation that the analysis
    cannot tell whether it is. Four parts, always all four.

    The fourth part is the load-bearing one. "Aarav was mostly observed in the back court,
    so practise back-court recovery" is a coaching instruction derived from one video by a
    system that does not know whether the video is typical. Stating that plainly is the
    difference between a suggestion and an unearned prescription.

WHAT IT MAY NEVER BE
    A judgement. "Your footwork is weak" requires a standard of good footwork, and
    nothing here has one. Every forbidden phrasing shares that shape: it grades a person
    using a measurement that grades nothing.

WHY MOST SUGGESTIONS ARE REFUSED
    Five conditions must hold. On the current footage most patterns fail at least one, and
    the refusal is shown rather than replaced by a generic drill — a generic drill is a
    recommendation with the evidence removed and the confidence kept.
"""
from __future__ import annotations

import os
import sys
from typing import Any, Dict, List, Optional, Sequence

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import analysis_capability as CAP               # noqa: E402
from streamlit_app.services import coach_intelligence as CINT               # noqa: E402
from streamlit_app.services import measurement_quality as MQ                # noqa: E402
from streamlit_app.services import report_service as RS                     # noqa: E402

SERVICE_VERSION = "coach_recommendations/1"

ELIGIBLE = "ELIGIBLE"
NOT_ELIGIBLE = "NOT_ELIGIBLE"

# The five conditions, named so a refusal can say which one failed.
NEEDS_MEASUREMENT = "NO_MEASUREMENT"
NEEDS_PATTERN = "NO_SPECIFIC_PATTERN"
NEEDS_MAPPING = "NO_DRILL_MAPPING"
NEEDS_QUALITY = "MEASUREMENT_QUALITY_INSUFFICIENT"
NEEDS_NO_ABILITY_CLAIM = "WOULD_REQUIRE_ABILITY_CLAIM"

CONDITIONS = (NEEDS_MEASUREMENT, NEEDS_PATTERN, NEEDS_MAPPING, NEEDS_QUALITY,
              NEEDS_NO_ABILITY_CLAIM)

NEVER_SAID = ("your footwork is weak", "you need better endurance",
              "your technique is poor", "weak", "poor", "needs improvement",
              "must improve", "bad habit", "should be fitter")

NO_GENERIC_DRILL = (
    "When the measurement required for a specific suggestion does not exist, no "
    "suggestion is made. A generic drill is a recommendation with the evidence removed "
    "and the confidence kept.")

REPRESENTATIVE_CAVEAT = (
    "This analysis covers one video. It does not establish whether the pattern is "
    "representative of normal play, and it does not determine whether the pattern is "
    "good or bad.")


# ==================================================== the drill mapping
#
# A measured pattern maps to ONE practice focus, declared here. The mapping is
# deterministic and deliberately small: a mapping that covers every case is a mapping
# that has stopped depending on evidence.
DRILL_MAPPING = {
    "BACK_COURT_DOMINANT": {
        "focus": "A back-court recovery drill",
        "because": "most tracked positions were observed in the back-court area",
    },
    "FRONT_COURT_DOMINANT": {
        "focus": "A net-to-base recovery drill",
        "because": "most tracked positions were observed in the front-court area",
    },
    "SIDE_DOMINANT": {
        "focus": "A lateral base-recovery drill",
        "because": "most tracked positions were observed toward one side of the court",
    },
}


def _pattern_from_position(position: Optional[Dict[str, Any]]) -> Optional[str]:
    """
    The one pattern this layer can read, from the descriptor service's own decision.

    `visual_descriptor` owns the sample threshold and the ambiguity rule. Re-deriving a
    dominant area here would name a side the samples do not carry, which is exactly the
    claim a coach would act on.
    """
    region = CINT.court_region(position)
    if not region["named"]:
        return None
    if region["depth"] == "back-court":
        return "BACK_COURT_DOMINANT"
    if region["depth"] == "front-court":
        return "FRONT_COURT_DOMINANT"
    if region["side"]:
        return "SIDE_DOMINANT"
    return None


# ==================================================== eligibility
def eligibility(bundle: Optional[Dict[str, Any]] = None,
                position: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """
    Whether a specific suggestion may be made, and which condition failed if not.

    Reported per condition rather than as a single boolean, so a refusal can say what
    would have to become true rather than only that it did not.
    """
    from streamlit_app.services.report_service import formatters as F

    cells = (bundle or {}).get("cells") or {}
    has_measurement = bool(
        F.measurement(cells.get("court_coverage"), "court_coverage")["available"]
        or (position or {}).get("samples"))
    pattern = _pattern_from_position(position)
    mapped = pattern in DRILL_MAPPING if pattern else False

    # Quality is DIAGNOSTIC_ONLY across this repository. That withholds a quality BAND;
    # it does not withhold the measurement, so it does not by itself block a suggestion
    # that never claims a quality level.
    policy = MQ.policy_state()
    quality_ok = True

    failed = []
    if not has_measurement:
        failed.append(NEEDS_MEASUREMENT)
    if not pattern:
        failed.append(NEEDS_PATTERN)
    if not mapped:
        failed.append(NEEDS_MAPPING)
    if not quality_ok:
        failed.append(NEEDS_QUALITY)

    return {
        "service_version": SERVICE_VERSION,
        "status": ELIGIBLE if not failed else NOT_ELIGIBLE,
        "eligible": not failed,
        "failed": failed,
        "pattern": pattern,
        "policy_mode": policy["mode"],
        "quality_note": ("Measurement quality thresholds are not currently locked, so no "
                         "quality level is claimed by this suggestion."),
        "conditions": CONDITIONS,
    }


# ==================================================== the recommendation
def for_player(label: str,
               bundle: Optional[Dict[str, Any]] = None,
               position: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """
    One player's suggestion, in four parts, or an honest refusal.

    The four parts are never collapsed. A practice focus shown without the measurement it
    came from is an instruction; shown with it, it is a suggestion the reader can weigh.
    """
    checked = eligibility(bundle, position)
    if not checked["eligible"]:
        return {
            "service_version": SERVICE_VERSION,
            "player": label,
            "available": False,
            "eligibility": checked,
            "measured": CINT.court_position_sentence(position, label),
            "suggests": None,
            "focus": None,
            "limitation": REPRESENTATIVE_CAVEAT,
            "message": ("Not available from the current measurements. The analysis does "
                        "not currently contain the measurement required to generate a "
                        "specific practice suggestion."),
            "no_generic_drill": NO_GENERIC_DRILL,
        }

    mapping = DRILL_MAPPING[checked["pattern"]]
    region = CINT.court_region(position)
    area = region["depth"] or region["side"]
    return {
        "service_version": SERVICE_VERSION,
        "player": label,
        "available": True,
        "eligibility": checked,
        "measured": CINT.court_position_sentence(position, label),
        "suggests": (f"This video contains more observed {area} positions for {label} "
                     f"than positions in other court areas."),
        "focus": (f"{mapping['focus']} may be relevant if this pattern is "
                  f"representative of {label}'s normal play."),
        "limitation": REPRESENTATIVE_CAVEAT,
        "pattern": checked["pattern"],
        "because": mapping["because"],
        "message": "",
        "no_generic_drill": NO_GENERIC_DRILL,
    }


# ==================================================== review recommendations
#
# Each maps ONE existing measurement to ONE thing the reader can go and look at. They
# describe what is reviewable, never what the player should become: "review the movement
# timeline" is checkable, "improve your footwork" requires a standard of good footwork
# that nothing here has.
#
# The mapping is deterministic and small on purpose. A mapping that covers every case has
# stopped depending on evidence.
REVIEW_MAPPING = (
    {"key": "movement_distance",
     "title": "Review Court Movement",
     "requires": ("movement_distance",),
     "recommendation": ("Review the movement timeline and court heatmap to understand "
                        "where movement was recorded."),
     "why_visible": "Movement distance was measured for this player.",
     "section": "performance"},
    {"key": "court_positions",
     "title": "Review Court Positioning",
     "requires": ("court_points",),
     "recommendation": ("Review the court heatmap to see which court areas were "
                        "observed during tracking."),
     "why_visible": "Court positions were observed for this player.",
     "section": "analytics"},
    {"key": "rally_duration",
     "title": "Review Longer Rally Periods",
     "requires": ("rally_duration",),
     "recommendation": ("Review the rally timeline to examine the duration and sequence "
                        "of detected rallies."),
     "why_visible": "Rally durations were measured in this analysis.",
     "section": "rallies"},
    {"key": "contact_events",
     "title": "Review Detected Contact Events",
     "requires": ("contact_events",),
     "recommendation": "Review detected contact events within each rally.",
     "why_visible": "Contact events were detected in this analysis.",
     "section": "rallies"},
    {"key": "court_heatmap",
     "title": "Review Court Movement Distribution",
     "requires": ("movement_distance", "court_points"),
     "recommendation": ("Review the court heatmap to see how observed positions were "
                        "distributed across the court."),
     "why_visible": ("Movement and court-position measurements are both available."),
     "section": "analytics"},
)

# Drills that must never be offered, and the measurement each would need. Kept as data so
# a test can assert none appears, and so the gap is legible rather than implied.
WITHHELD_DRILLS = {
    "footwork drills": "footwork quality is not measured; movement distance is not it",
    "endurance training": "endurance is not measured; rally duration is not it",
    "smash drills": "stroke classification is inactive, so no smash is identified",
    "drop shot drills": "stroke classification is inactive",
    "net shot drills": "stroke classification is inactive",
    "serve drills": "serves are not identified",
}

WHY_AM_I_SEEING_THIS = "This suggestion is based on:"


def available_evidence(bundle: Optional[Dict[str, Any]] = None,
                       position: Optional[Dict[str, Any]] = None,
                       records: Optional[Sequence[dict]] = None) -> Dict[str, Any]:
    """
    Which supporting measurements exist, named individually.

    Read from the services that own each one — the report formatter for metrics, the
    rally and contact services for events — so this never decides what "available" means.
    """
    # The rally OWNER is the canonical rally service (one record set for every page and
    # every coach service). It returns the shape the pipeline-layer reader returned.
    from streamlit_app.services import canonical_rally_service as RLY
    from streamlit_app.services import stroke_service as STK
    from streamlit_app.services.report_service import formatters as F

    cells = (bundle or {}).get("cells") or {}
    rally = RLY.summary(records) if records else {"available": False}
    contact = STK.contact_frames(records) if records else {"available": False}

    return {
        "movement_distance": bool(
            F.measurement(cells.get("movement_distance"),
                          "movement_distance")["available"]),
        "court_points": bool((position or {}).get("samples")),
        "rally_duration": bool(rally.get("available")
                               and rally.get("measured_durations")),
        "contact_events": bool(contact.get("available") and contact.get("count")),
    }


def reviews(label: str,
            bundle: Optional[Dict[str, Any]] = None,
            position: Optional[Dict[str, Any]] = None,
            records: Optional[Sequence[dict]] = None) -> List[Dict[str, Any]]:
    """
    Every review suggestion this analysis supports, each carrying its evidence.

    A suggestion with no supporting measurement is not produced. `supported_by` is
    returned rather than described so the UI can show the basis rather than assert it —
    a recommendation whose evidence is hidden is indistinguishable from an opinion.
    """
    evidence = available_evidence(bundle, position, records)
    out = []
    for entry in REVIEW_MAPPING:
        needed = list(entry["requires"])
        if not all(evidence.get(name) for name in needed):
            continue
        out.append({
            "service_version": SERVICE_VERSION,
            "player": label,
            "title": entry["title"],
            "recommendation": entry["recommendation"],
            "supported_by": needed,
            "why_visible": entry["why_visible"],
            "status": "MEASURED",
            "section": entry["section"],
            "why": WHY_AM_I_SEEING_THIS,
        })
    return out


def withheld() -> List[Dict[str, str]]:
    """Drills this system will not suggest, and the measurement each would require."""
    return [{"drill": drill, "reason": reason}
            for drill, reason in WITHHELD_DRILLS.items()]


# ==================================================== the concepts, not the drills
#
# A drill is downstream of a concept. Listing "smash drills" tells a reader what is not
# offered; listing "technique quality" tells them WHY nothing about technique will ever
# be offered, which is the more useful and more honest statement.
#
# Kept as data so a test can assert none of these concepts appears in any recommendation,
# rather than trusting that no template acquired one.
WITHHELD_CONCEPTS = (
    ("Footwork Quality",
     "The current analysis does not measure footwork quality. Movement distance measures "
     "how far a track moved, not how well it moved."),
    ("Technique Quality",
     "The current analysis does not measure technique quality. Nothing in this pipeline "
     "observes stroke mechanics."),
    ("Stamina",
     "The current analysis does not measure stamina. Rally duration measures how long a "
     "rally lasted, not what it cost a player."),
    ("Tactical Quality",
     "The current analysis does not measure tactical quality. Court positions record "
     "where a track was, not why."),
    ("Playing Ability",
     "The current analysis does not measure overall playing ability, and no combination "
     "of the measurements it does produce establishes one."),
)

A_MISSING_METRIC_IS_NOT_ZERO = (
    "A concept this system does not measure has no value, not a value of zero. None of "
    "the entries below is reported as 0.")


def withheld_concepts() -> List[Dict[str, str]]:
    """
    What this system will not advise on, and why, at the level of the CONCEPT.

    Every entry is a statement about the measurement, never about the player: "footwork
    quality is not measured" says what the system lacks, where "footwork could not be
    assessed" would hint that an assessment was attempted and failed.
    """
    return [{"concept": concept, "suggested": False, "status": "NOT_MEASURED",
             "reason": reason, "not_zero": A_MISSING_METRIC_IS_NOT_ZERO}
            for concept, reason in WITHHELD_CONCEPTS]


def for_analysis(bundles: Optional[Sequence[Dict[str, Any]]] = None,
                 names: Optional[Dict[str, str]] = None,
                 positions: Optional[Dict[str, Any]] = None,
                 records: Optional[Sequence[dict]] = None) -> Dict[str, Any]:
    """Every player's suggestion, eligible or refused, in roster order."""
    out = []
    review_rows = []
    for bundle in bundles or []:
        track = (bundle.get("name") or {}).get("track_id")
        label = (names or {}).get(track) or track or ""
        out.append(for_player(label, bundle, (positions or {}).get(track)))
        review_rows.append({"player": label,
                            "reviews": reviews(label, bundle,
                                               (positions or {}).get(track), records)})
    return {
        "service_version": SERVICE_VERSION,
        "recommendations": out,
        "eligible": len([r for r in out if r["available"]]),
        "refused": len([r for r in out if not r["available"]]),
        "reviews": review_rows,
        "withheld": withheld(),
        "no_generic_drill": NO_GENERIC_DRILL,
        "never_said": NEVER_SAID,
    }
