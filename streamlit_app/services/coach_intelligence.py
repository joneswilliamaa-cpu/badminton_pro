"""
Structured coaching insights, composed from measurements that already exist.

WHAT THIS LAYER IS
    A shape, not a calculation. Every number here was computed by
    `player_performance_service` and phrased by `report_service`; this module arranges
    those into cards a coach can read and returns them as data. It has no arithmetic in
    it at all, which is the property that lets a reader trust that the figure on a card
    is the figure in the evidence.

THE LINE IT MUST NOT CROSS
    A measurement may be DESCRIBED. It may not be converted into an ability.

    "Aarav recorded 29.08 m of measured movement" is a description: it says what the
    system computed and stops. "Aarav moves well" is an inference from that number to a
    quality of a person, and nothing in this pipeline measures a quality of a person.
    The distance between those two sentences is the entire product risk, because the
    second one sounds more useful and is unfalsifiable.

    So the vocabulary is closed: this module builds sentences from `plain_language` and
    `report_service` and never composes a comparative adjective of its own.

WHY "PREFERS" IS BANNED AND "OBSERVED" IS NOT
    "Aarav prefers the back court" claims a habit — a disposition that persists beyond
    the footage. What the pipeline has is 57 position samples from one video. So the
    wording is "most tracked positions were observed in the back-court area", which says
    exactly what happened and claims nothing about what usually happens.

    `visual_descriptor` already carries this rule as `NOT_A_HABIT`, and it travels with
    every court card rather than being restated here in weaker words.

MISSING IS NEVER ZERO
    A metric that was not measured is reported as not measured. Rendering it as 0 would
    put a real number where there is no observation, and a reader has no way to tell the
    two apart once it is on a card.
"""
from __future__ import annotations

import os
import sys
from typing import Any, Dict, List, Optional, Sequence

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import comparability as CP                    # noqa: E402
from streamlit_app.services import display_service as DS                  # noqa: E402
from streamlit_app.services import measurement_quality as MQ              # noqa: E402
from streamlit_app.services import report_service as RS                   # noqa: E402
from streamlit_app.services import visual_descriptor as VD                # noqa: E402
from streamlit_app.dashboard.pillars import plain_language as PL          # noqa: E402

SERVICE_VERSION = "coach_intelligence/1"

# ==================================================== card types
MOVEMENT_INSIGHT = "MOVEMENT_INSIGHT"
COURT_POSITION_INSIGHT = "COURT_POSITION_INSIGHT"
TRACKING_AVAILABILITY = "TRACKING_AVAILABILITY"
MEASUREMENT_LIMITATION = "MEASUREMENT_LIMITATION"
COMPARISON_INSIGHT = "COMPARISON_INSIGHT"

CARD_TYPES = (MOVEMENT_INSIGHT, COURT_POSITION_INSIGHT, TRACKING_AVAILABILITY,
              MEASUREMENT_LIMITATION, COMPARISON_INSIGHT)

# The metrics a movement insight is allowed to use. A closed list, so a card cannot
# quietly start reporting something the movement heading does not cover.
MOVEMENT_METRICS = ("movement_distance", "average_speed", "maximum_speed",
                    "tracking_duration", "court_coverage")

# The court regions this layer may name. `visual_descriptor` decides WHICH one applies;
# this only decides what it is called on screen.
COURT_REGIONS = {
    VD.FRONT: "front-court",
    VD.BACK: "back-court",
    VD.CENTER: "mid-court",
    VD.LEFT: "left",
    VD.RIGHT: "right",
}

VALUE_BEARING = ("MEASURED",)

# ==================================================== the things never said
#
# Kept as data rather than as a comment so a test can assert none of them appears in a
# rendered insight. Each is a claim about a PERSON inferred from a measurement of a
# track, which is the one step this layer exists to not take.
ABILITY_WORDS = ("better", "worse", "stronger", "weaker", "fitter", "faster player",
                 "more skilled", "less skilled", "superior", "inferior", "outperformed",
                 "dominated", "prefers", "likes to", "tends to", "usually plays")

DESCRIBES_NOT_JUDGES = (
    "These cards describe what was measured in this video. A measurement is not an "
    "ability: nothing here establishes skill, fitness, tactics or overall playing "
    "ability, and no card ranks the players.")

NOT_A_PREFERENCE = (
    "This says where the track was observed during the recorded period. It is not a "
    "claim about where the player usually stands or chooses to stand.")

# ==================================================== data limitations (section 8)
#
# Denial statements. They are authored here and rendered verbatim; they are never
# submitted to the claim guard, because that guard exists to police what a language
# model asserts, and a sentence whose whole content is "this system does not establish
# X" is the opposite of the claim it is looking for.
LIMITATIONS = (
    "These measurements are generated from the tracking pipeline in this video.",
    "MEASURED means the system computed the value from what it observed.",
    "Missing and unavailable measurements are reported as missing. They are never "
    "treated as zero.",
    "These measurements have not been validated against independent human ground truth.",
    "These measurements do not by themselves establish player skill, fitness, tactics, "
    "or overall playing ability.",
)

LIMITATIONS_ARE_DENIALS = (
    "Every sentence above withholds a claim rather than making one. They are authored by "
    "this service and rendered as written; they are not model output and are not passed "
    "through the claim guard, which checks what a model asserts.")


# ==================================================== helpers
def _cell(bundle: Optional[Dict[str, Any]], card_key: str) -> Optional[Dict[str, Any]]:
    return ((bundle or {}).get("cells") or {}).get(card_key)


def _status(cell: Optional[Dict[str, Any]]) -> str:
    return str((cell or {}).get("evidence_status") or "MISSING")


def _card(kind: str, title: str, value: str, explanation: str, status: str,
          **extra) -> Dict[str, Any]:
    """
    One insight card.

    `value` is always a STRING produced by the display layer, never a raw float, so a
    caller cannot round it a second time on the way to the screen.
    """
    card = {"service_version": SERVICE_VERSION, "type": kind, "title": title,
            "value": value, "explanation": explanation, "status": status,
            "value_bearing": status in VALUE_BEARING}
    card.update(extra)
    return card


# ==================================================== 1. movement insights
def movement_cards(bundle: Optional[Dict[str, Any]], label: str,
                   metrics: Sequence[str] = MOVEMENT_METRICS) -> List[Dict[str, Any]]:
    """
    One card per movement metric, measured or not.

    An absent metric still produces a card. Dropping it would leave a screen that looks
    complete while silently omitting the thing the reader came to check, and "not
    measured" is information.
    """
    cards = []
    for card_key in metrics:
        cell = _cell(bundle, card_key)
        status = _status(cell)
        cards.append(_card(
            MOVEMENT_INSIGHT,
            RS.display_name(card_key),
            PL.value_or_absence(cell),
            PL.sentence(card_key, cell, label),
            status,
            card_key=card_key,
            evidence_id=(cell or {}).get("evidence_id"),
            player=label))
    return cards


def movement_summary(bundle: Optional[Dict[str, Any]], label: str) -> str:
    """The headline sentence, in the deterministic layer's own words."""
    return PL.sentence("movement_distance", _cell(bundle, "movement_distance"), label)


# ==================================================== 2. court position insights
def court_region(position: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Which region the samples actually support, or none.

    `visual_descriptor` decides this - it holds the sample threshold and the ambiguity
    rule. A second opinion here would eventually name a side the samples do not carry,
    which is exactly the claim a coach would act on.
    """
    if not position or not position.get("samples"):
        return {"depth": None, "side": None, "samples": 0, "named": False}
    depth = (position.get("depth") or {}).get("position")
    side = (position.get("side") or {}).get("position")
    return {
        "depth": COURT_REGIONS.get(depth) if depth != VD.AMBIGUOUS else None,
        "side": COURT_REGIONS.get(side) if side != VD.AMBIGUOUS else None,
        "samples": position.get("samples"),
        "depth_fractions": (position.get("depth") or {}).get("fractions") or {},
        "side_fractions": (position.get("side") or {}).get("fractions") or {},
        "named": bool((depth and depth != VD.AMBIGUOUS)
                      or (side and side != VD.AMBIGUOUS)),
    }


def court_position_sentence(position: Optional[Dict[str, Any]], label: str) -> str:
    """
    Where the track was OBSERVED. Never where the player prefers to be.

    "Most tracked positions for Aarav were observed in the back-court area" reports the
    samples. "Aarav prefers the back court" claims a disposition that outlives the
    footage, from 57 points in one video. The first is checkable; the second is not, and
    it is the one a coach would change a training plan over.
    """
    region = court_region(position)
    if not region["samples"]:
        return f"No measured court positions are available for {label}."
    named = [text for text in (region["depth"], region["side"]) if text]
    if not named:
        return (f"Tracked positions for {label} were observed across the court without "
                f"settling on one area, so no single region is named.")
    where = " and ".join(f"the {text} area" for text in named)
    return (f"Most tracked positions for {label} were observed in {where} "
            f"({region['samples']} measured positions).")


def court_position_card(position: Optional[Dict[str, Any]],
                        label: str) -> Dict[str, Any]:
    region = court_region(position)
    named = [text for text in (region["depth"], region["side"]) if text]
    return _card(
        COURT_POSITION_INSIGHT,
        "Court Position",
        " · ".join(f"{text.title()} area" for text in named) or "No single area named",
        court_position_sentence(position, label),
        "MEASURED" if region["samples"] else "MISSING",
        samples=region["samples"],
        regions=named,
        not_a_preference=NOT_A_PREFERENCE,
        not_a_habit=VD.NOT_A_HABIT,
        player=label)


# ==================================================== 3. tracking availability
def availability_card(bundle: Optional[Dict[str, Any]], label: str) -> Dict[str, Any]:
    """
    How much of this report this player actually has.

    Counted over the cells the bundle already carries; the count is a length, never a
    quality score, and it is phrased as availability so it cannot be read as one.
    """
    cells = (bundle or {}).get("cells") or {}
    available = len([c for c in cells.values()
                     if _status(c) in VALUE_BEARING])
    total = len(cells)
    return _card(
        TRACKING_AVAILABILITY,
        "Measurement Availability",
        f"{available} of {total}",
        PL.availability_sentence(available, total, label),
        "MEASURED" if available else "MISSING",
        available=available, total=total, player=label,
        note=PL.NOT_A_ZERO)


# ==================================================== 4. comparison insights
def comparison_cards(report: Optional[Dict[str, Any]],
                     label_a: str, label_b: str,
                     bundle_a: Optional[Dict[str, Any]] = None,
                     bundle_b: Optional[Dict[str, Any]] = None
                     ) -> List[Dict[str, Any]]:
    """
    The deterministic engine's comparison, relabelled and nothing else.

    The sentences are `report_service`'s own. The natural way to write a comparison is to
    rank, and ranking is the single claim the evidence cannot support, so no sentence is
    composed here - only the engine's, with the player names swapped.

    A metric the comparability engine calls NOT_COMPARABLE is reported as not comparable
    rather than compared, because two numbers in the same unit measured under different
    conditions still do not compare.
    """
    if not report:
        return []
    cards = []
    for row in report.get("rows") or []:
        card_key = row.get("card_key") or row.get("key")
        comparable = None
        if bundle_a is not None and bundle_b is not None and card_key:
            comparable = CP.compare(bundle_a, bundle_b, card_key)

        # Branch on whether each SIDE has a value, not on the case word. `EQUAL` is a
        # case where both sides were measured and happen to match; reading it as "not
        # BOTH_MEASURED" reported four measured metrics as unavailable for both players,
        # which is the opposite of true and would have sent a reader looking for missing
        # data that was on the screen next to it.
        has_a = bool((row.get("a") or {}).get("available"))
        has_b = bool((row.get("b") or {}).get("available"))
        if not (has_a and has_b):
            cards.append(_card(
                COMPARISON_INSIGHT, RS.display_name(card_key) if card_key else "Metric",
                "Not comparable",
                _incomplete_sentence(row, card_key, label_a, label_b),
                str(row.get("case") or "MISSING"), card_key=card_key, comparable=False))
            continue

        # The comparability engine reports a STATUS, not a boolean. Reading a `comparable`
        # key it never returns defaulted to True and made this branch unreachable — every
        # metric compared, including any the engine had ruled out.
        #
        # Only NOT_COMPARABLE suppresses the comparison. POLICY_NOT_LOCKED is the current
        # state of every metric in this repo and means a VERDICT is withheld, not that the
        # measurements are hidden: suppressing on it would empty the table while the
        # values sat on the screen above it.
        status = str((comparable or {}).get("status") or "")
        if status == CP.NOT_COMPARABLE:
            cards.append(_card(
                COMPARISON_INSIGHT, RS.display_name(card_key), "Not comparable",
                _comparability_sentence(comparable),
                CP.NOT_COMPARABLE, card_key=card_key, comparable=False,
                reasons=list(comparable.get("reason") or [])))
            continue

        cards.append(_card(
            COMPARISON_INSIGHT, RS.display_name(card_key),
            _difference(row), _row_sentence(row, report, label_a, label_b),
            "MEASURED", card_key=card_key, comparable=True,
            comparability_status=status or None,
            policy_note=(quality_note()["message"]
                         if status == CP.POLICY_NOT_LOCKED else None)))
    return cards


def _comparability_sentence(comparable: Optional[Dict[str, Any]]) -> str:
    """The engine's own reasons, or the standard wording when it gave none."""
    reasons = [str(r) for r in (comparable or {}).get("reason") or [] if r]
    if reasons:
        return " ".join(reasons)
    return ("These measurements cannot be directly compared under the current "
            "comparability conditions.")


def _incomplete_sentence(row, card_key, label_a, label_b) -> str:
    """
    Which side is missing, said plainly.

    "A comparison cannot be made" without saying who is missing sends the reader looking
    for a fault in the system rather than at the player whose metric was not measured.

    The side dicts carry `available`, computed by the report engine. It is read rather
    than re-derived from the status word, so a metric that engine considers usable cannot
    be described here as absent.
    """
    name = RS.display_name(card_key) if card_key else "This measurement"
    has_a = bool((row.get("a") or {}).get("available"))
    has_b = bool((row.get("b") or {}).get("available"))
    if has_a and not has_b:
        return (f"{name} is available for {label_a} but not for {label_b}, so a "
                f"complete comparison cannot be made from this video.")
    if has_b and not has_a:
        return (f"{name} is available for {label_b} but not for {label_a}, so a "
                f"complete comparison cannot be made from this video.")
    return (f"{name} is not available for either player in this video, so a comparison "
            f"cannot be made.")


def _difference(row) -> str:
    """The engine's own formatted difference. Never re-formatted from the raw float."""
    return str(row.get("difference_display") or "—")


def _row_sentence(row, report, label_a, label_b) -> str:
    """
    The engine's sentence with only the player names swapped.

    The names swapped are the ones the ENGINE used (`player_a`, `player_b`), not a
    guessed placeholder: the engine writes "Track 1", and replacing a string it never
    wrote would leave its internal identifier on screen.
    """
    text = str(row.get("sentence") or "")
    for service_name, shown in ((report.get("player_a"), label_a),
                                (report.get("player_b"), label_b)):
        if service_name:
            text = text.replace(service_name, shown)
    return text


def relabelled_summary(report: Optional[Dict[str, Any]],
                       label_a: str, label_b: str) -> List[str]:
    """The engine's summary sentences with only the player names replaced."""
    if not report:
        return []
    out = []
    for line in report.get("summary") or []:
        out.append(str(line).replace(report.get("player_a", ""), label_a)
                   .replace(report.get("player_b", ""), label_b))
    return out


# ==================================================== 5. ranking, only where sanctioned
def highest(bundles: Sequence[Dict[str, Any]], card_key: str,
            names: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """
    Who recorded the most of a metric, in the ranking engine's own sanctioned words.

    Delegated entirely to `report_service.quality_ranking`, which is the phrasing allowed
    to say who recorded the most of something without saying who is better, and which
    carries its own exclusions and caveat. Composing this sentence here would drop the
    caveat, and the caveat is the part that keeps it honest.
    """
    ranking = RS.quality_ranking(bundles, card_key, among_available_only=True)
    lines = list(ranking.get("lines") or [])
    if names:
        lines = [_rename(line, bundles, names) for line in lines]
    return {"service_version": SERVICE_VERSION, "card_key": card_key,
            "ranking": ranking, "sentences": lines,
            "policy": MQ.policy_state()["mode"]}


def _rename(line: str, bundles, names: Dict[str, str]) -> str:
    out = str(line)
    for bundle in bundles or []:
        track = (bundle.get("name") or {}).get("track_id")
        if track in names:
            for service_name in (RS.player_name(bundle),
                                 (bundle.get("name") or {}).get("display")):
                if service_name:
                    out = out.replace(service_name, names[track])
    return out


# ==================================================== 5b. what the question asks FOR
#
# Which SUBJECT a question is about. Deliberately separate from
# `player_reference_resolver`, which decides WHO: "who did they mean" and "what did they
# ask for" are different questions, and a module that answered both would make a change
# to one silently alter the other.
RANKING = "RANKING"
COURT_POSITION = "COURT_POSITION"
MOVEMENT = "MOVEMENT"

_RANKING_WORDS = ("who recorded", "who has the highest", "who had the highest",
                  "which player recorded", "who covered the most", "highest measured",
                  "largest measured", "most measured", "who moved the most")
_COURT_WORDS = ("on the court", "court position", "where was", "where were",
                "which area", "which part of the court", "observed on the court",
                "back court", "front court", "mid court", "back-court", "front-court")
_MOVEMENT_WORDS = ("movement", "distance", "speed", "how far", "how much distance",
                   "covered")


def question_intent(question: str) -> Optional[str]:
    """
    What the question asks for, if it is one of the shapes this layer answers directly.

    Returns None for everything else, and None is the normal case: the coach service
    handles the general question. This exists only for the two shapes where answering
    generically would be wrong — a ranking, which must use the sanctioned wording, and a
    court-position question, whose honest answer is a sample description rather than a
    metric.
    """
    text = str(question or "").lower()
    if any(word in text for word in _RANKING_WORDS):
        return RANKING
    if any(word in text for word in _COURT_WORDS):
        return COURT_POSITION
    if any(word in text for word in _MOVEMENT_WORDS):
        return MOVEMENT
    return None


# ==================================================== 6. quality, stated not graded
def quality_note() -> Dict[str, Any]:
    """
    The policy state as it is, with no band derived from it.

    DIAGNOSTIC_ONLY means no threshold has been approved by a named authority. Inventing
    HIGH/MEDIUM/LOW here would fit a threshold to this pipeline's own output, which only
    proves the system agrees with itself while reading to a coach as a verdict.
    """
    policy = MQ.policy_state()
    diagnostic = policy["mode"] == "DIAGNOSTIC_ONLY"
    return {
        "service_version": SERVICE_VERSION,
        "mode": policy["mode"],
        "locked": policy["locked"],
        "message": ("Measurement quality thresholds are not currently locked."
                    if diagnostic else
                    f"Measurement quality policy: {policy['mode']}."),
        "bands_available": bool(policy["locked"]),
        "not_validation": policy["not_validation"],
    }


# ==================================================== 7. the whole player
def player_insights(bundle: Optional[Dict[str, Any]], label: str,
                    position: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """
    Every card for one player, in reading order, plus the three summary sentences.

    The summary is what §1 of the brief asks a coach to see first: what was measured,
    where it was observed, and whether it was available at all. Nothing else.
    """
    movement = movement_cards(bundle, label)
    court = court_position_card(position, label)
    availability = availability_card(bundle, label)
    return {
        "service_version": SERVICE_VERSION,
        "player": label,
        "summary": [movement_summary(bundle, label),
                    court_position_sentence(position, label),
                    PL.availability_sentence(
                        availability["available"], availability["total"], label)],
        "cards": movement + [court, availability],
        "movement": movement,
        "court": court,
        "availability": availability,
        "describes_not_judges": DESCRIBES_NOT_JUDGES,
    }


def match_summary(analysis: Optional[Dict[str, Any]] = None,
                  bundles: Optional[Sequence[Dict[str, Any]]] = None,
                  records: Optional[Sequence[dict]] = None,
                  positions: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """
    What this analysis contains, counted, with availability stated rather than implied.

    Extends `match_overview` with the two things a reader needs before trusting any of
    it: how many timestamped events exist at all, and whether movement and court
    observations are present. Both are AVAILABILITY answers, not scores — a summary that
    reported "movement: 3" would invite the reader to compare it with something.

    No average, no ranking, no winner. Every number is a length of something the pipeline
    wrote.
    """
    from streamlit_app.services import match_analytics_service as MAS
    # The rally OWNER is the canonical rally service (one record set for every page and
    # every coach service). It returns the shape the pipeline-layer reader returned.
    from streamlit_app.services import canonical_rally_service as RLY

    overview = match_overview(analysis, bundles or [], records)
    timeline = MAS.event_timeline(list(records or [])) if records else {"count": 0}
    rally = RLY.summary(records)

    movement = len([b for b in bundles or []
                    if _status((b.get("cells") or {}).get("movement_distance"))
                    in VALUE_BEARING])
    court = len([p for p in (positions or {}).values() if (p or {}).get("samples")])

    return {
        "service_version": SERVICE_VERSION,
        "players_tracked": overview["players_tracked"],
        "timeline_events": timeline.get("count"),
        "rallies_detected": rally["total"] if rally["available"] else None,
        "movement_observations": AVAILABLE if movement else NOT_AVAILABLE,
        "court_observations": AVAILABLE if court else NOT_AVAILABLE,
        "measurements_available": overview["measurements_available"],
        "measurements_total": overview["measurements_total"],
        "sentence": overview["sentence"],
        "not_measured": overview["not_measured"],
        "no_derived_score": ("Every number here is a count of something a pipeline layer "
                             "wrote. No average, ranking or overall figure is derived."),
    }


AVAILABLE = "Available"
NOT_AVAILABLE = "Not available"


def limitation_cards() -> List[Dict[str, Any]]:
    return [_card(MEASUREMENT_LIMITATION, "Data limitation", "", line, "STATED")
            for line in LIMITATIONS]


# ==================================================== 8. the match, counted not judged
def match_overview(analysis: Optional[Dict[str, Any]],
                   bundles: Sequence[Dict[str, Any]],
                   frames: Optional[Sequence[dict]] = None) -> Dict[str, Any]:
    """
    What the video contains, counted.

    No score, no winner, no rally count: nothing in this pipeline measures them, and a
    dashboard that shows an empty "Score" row invites somebody to fill it in.
    """
    cells = [cell for bundle in bundles or []
             for cell in ((bundle.get("cells") or {}).values())]
    available = len([c for c in cells if _status(c) in VALUE_BEARING])
    tracked = len(bundles or [])
    duration = (analysis or {}).get("duration_seconds")
    return {
        "service_version": SERVICE_VERSION,
        "players_tracked": tracked,
        "observed_tracks": tracked,
        "measurements_available": available,
        "measurements_total": len(cells),
        "duration_seconds": duration,
        "duration": (DS.format_number(duration, "seconds") if duration is not None
                     else "Not recorded"),
        "frames_observed": len(frames or []),
        "sentence": (f"{tracked} player{'s' if tracked != 1 else ''} "
                     f"{'were' if tracked != 1 else 'was'} tracked in this video."),
        "not_measured": ("Score, winner, rally count and match result are not measured "
                         "by this pipeline and are not reported."),
    }
