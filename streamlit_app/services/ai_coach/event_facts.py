"""
Contact, stroke and rally facts for the coach, read from the canonical analysis.

WHY THIS MODULE EXISTS
    The coach could answer nothing about events. "How many smashes did Player 1 play?"
    came back as "Player 1 recorded 37.84 m of measured movement distance" - fluent,
    true, and an answer to a different question. The movement bundles were the only
    thing the coach was ever given; the contacts, strokes and rallies that every other
    production page shows never reached it.

IT COUNTS NOTHING ITSELF
    Every number here comes from `contact_stroke_service.overview`, `.distribution` and
    `.player_performance` - the same functions Contact & Stroke, Performance and Reports
    read. A second counting path is how two pages come to disagree, and this repository
    has already had that bug once, over `result["rally"]["rallies"]`.

WHAT IT REFUSES TO DO
    It will not turn "Player 1" in a question into `PLAYER_01` in the data. They are
    different identifier spaces: the coach's "Player 1" is a TRACKER INDEX, while
    `PLAYER_01` is a COURT HALF that the association layer measured and that swaps when
    the players change ends. Equating them would be a claim about who someone is, from
    evidence that only says where they stood. Player-scoped questions are answered for
    both halves, with that stated.
"""
from __future__ import annotations

import os
import re
import sys
from typing import Any, Dict, List, Optional

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import contact_stroke_service as CSS       # noqa: E402
from streamlit_app.services import match_format_service as MF          # noqa: E402

FACTS_VERSION = "event_facts/1"

# Every answer from this module ends with these. The counts are model output on a video
# with no human annotation, so no accuracy figure exists for them and none is offered.
PREDICTION_NOTE = (
    "These counts are what the contact detector and stroke classifier predicted for "
    "this video. It carries no human annotation, so how accurate they are here has not "
    "been measured.")
# Says ONLY the part the canonical `identity_note` does not. That note already explains
# what PLAYER_01 and PLAYER_02 are; printing both left the reader the same paragraph
# twice in slightly different words.
IDENTITY_NOTE = (
    "The numbered players in the movement sections of this dashboard are tracker "
    "indices, a different numbering from these court halves, so a question about "
    "\"Player 1\" cannot be matched to one of them and both are given.")

NO_ANALYSIS = "No analysis with contacts, strokes or rallies is loaded."

# Verbatim intent from the brief: a person-level question on doubles is declined, not
# answered from a half total.
PERSON_LEVEL_REFUSAL = (
    "The current doubles analysis provides per-half totals rather than validated "
    "person-level totals, so I cannot safely attribute that number to one player.")

# A question that names an individual - the forms that ask for one person's number.
_PERSON_QUESTION = re.compile(
    r"\bplayer\s*\d|\bplayer_\d|\bthis player\b|\beach player\b|\bper player\b|\bwho\b",
    re.I)
# A question about a SIDE or HALF of the court, which the half totals do answer.
_SIDE_QUESTION = re.compile(
    r"\bside\b|\bhalf\b|\bfar\b|\bnear\b|\btop\b|\bbottom\b|\bleft\b|\bright\b", re.I)
_WHICH_COMPARISON = re.compile(
    r"\bwhich\b.*\b(side|half)\b|\bwhich\b.*\bmore\b|\bmore\b.*\b(side|half)\b", re.I)

_RALLY_NUMBER = re.compile(r"\brally\s*#?\s*(\d+)", re.I)


def _rallies(result: Optional[Dict[str, Any]]) -> List[dict]:
    """Rallies nest under `result["rally"]["rallies"]`, never at the top level."""
    block = (result or {}).get("rally")
    if isinstance(block, dict):
        return list(block.get("rallies") or [])
    return list((result or {}).get("rallies") or [])


def _fact(text: str, values: Optional[List[str]] = None) -> Dict[str, Any]:
    return {"text": text, "values": list(values or []), "kind": "EVENT",
            "card_key": None}


def available(result: Optional[Dict[str, Any]]) -> bool:
    return bool((result or {}).get("events"))


def _counts(result: Dict[str, Any]) -> List[Dict[str, Any]]:
    overview = CSS.overview(result)
    contacts = overview["contacts"]
    named = overview["strokes_named"]
    unknown = overview["strokes_unknown"]
    facts = [_fact("%d contact%s %s detected in this video."
                   % (contacts, "" if contacts == 1 else "s",
                      "was" if contacts == 1 else "were"), [str(contacts)])]
    facts.append(_fact(
        "%d of them %s given a stroke label and %d %s not."
        % (named, "was" if named == 1 else "were", unknown,
           "was" if unknown == 1 else "were"), [str(named), str(unknown)]))
    if overview.get("first_event_clock"):
        facts.append(_fact("They run from %s to %s."
                           % (overview["first_event_clock"],
                              overview["last_event_clock"])))
    for note in ("contacts_note", "strokes_note", "rallies_note"):
        if overview.get(note):
            facts.append(_fact(overview[note]))
    return facts


def _rally_counts(result: Dict[str, Any]) -> List[Dict[str, Any]]:
    rallies = _rallies(result)
    total = len(rallies)
    facts = [_fact("%d rall%s %s segmented."
                   % (total, "y" if total == 1 else "ies",
                      "was" if total == 1 else "were"), [str(total)])]
    # an invalid record (a duration that is not a positive finite number) is never quoted
    measured = [r for r in rallies if isinstance(r.get("duration_seconds"), (int, float))
                and not isinstance(r.get("duration_seconds"), bool)
                and 0 < r["duration_seconds"] < float("inf")]
    if measured:
        longest = max(measured, key=lambda r: r["duration_seconds"])
        facts.append(_fact(
            "The longest ran %.2f s, from %s to %s, with %s stroke%s in it."
            % (longest["duration_seconds"], longest.get("start_clock"),
               longest.get("end_clock"), longest.get("stroke_count"),
               "" if longest.get("stroke_count") == 1 else "s"),
            ["%.2f" % longest["duration_seconds"], str(longest.get("start_clock")),
             str(longest.get("end_clock")), str(longest.get("stroke_count"))]))
    elif rallies:
        facts.append(_fact("No rally has a valid duration, so no rally length is given."))
    unmeasured = total - len(measured)
    if unmeasured:
        facts.append(_fact("%d rally duration%s could not be measured."
                           % (unmeasured, "" if unmeasured == 1 else "s")))
    return facts


def _distribution(result: Dict[str, Any]) -> List[Dict[str, Any]]:
    """
    What was labelled, and what a zero here does and does not mean.

    Three of the distribution's states are different things and only two of them are a
    number. A class the model can emit that did not occur is a real zero; a class it
    cannot separate at all carries `count: None`, and reporting that as "0 of them" would
    turn "we cannot tell" into "there were none". Counting the rows and calling the total
    "the classes the model can emit" made the same mistake at the other end - it said 14
    when 12 are emittable and 2 are unseparable.
    """
    block = CSS.distribution(result)
    if not block.get("available"):
        return [_fact(block.get("message") or "No stroke distribution is available.")]
    items = block["items"]
    seen = [i for i in items if i.get("count")]
    if not seen:
        return [_fact("No contact in this video was given a stroke label.")]

    listed = ", ".join("%s %d" % (i["display"], i["count"]) for i in seen)
    facts = [_fact("The labelled strokes are: %s." % listed,
                   [str(i["count"]) for i in seen])]

    emittable = [i for i in items if i.get("count") is not None]
    absent = [i for i in emittable if not i.get("count")]
    if absent:
        facts.append(_fact(
            "The model can emit %d stroke classes; the other %d did not occur in this "
            "video." % (len(emittable), len(absent))))
    unseparable = [i for i in items if i.get("count") is None]
    if unseparable:
        facts.append(_fact(
            "%s %s not %s this model separates, so %s no count here rather than a "
            "count of zero."
            % (" and ".join(i["display"] for i in unseparable),
               "is" if len(unseparable) == 1 else "are",
               "a class" if len(unseparable) == 1 else "classes",
               "it has" if len(unseparable) == 1 else "they have")))
    return facts


def _per_player(result: Dict[str, Any],
                stroke: Optional[str] = None,
                person_question: bool = False) -> List[Dict[str, Any]]:
    """
    Per-person on singles; per court HALF on doubles and on an undetermined format.

    A question that names a person ("how many smashes did Player 1 play?") is REFUSED on
    doubles rather than answered from a half total. Two people share the half, so the
    number exists but does not mean what the question asked, and handing it over with a
    footnote invites exactly the reading the footnote denies.
    """
    fmt = MF.format_of(result)
    block = CSS.player_performance(result)
    if not block.get("available"):
        return [_fact(block.get("message") or "No per-player total can be counted.")]

    if person_question and not fmt["person_level_valid"]:
        return [_fact(PERSON_LEVEL_REFUSAL),
                _fact("What can be given is the per-half total, which covers everyone "
                      "who played on that half.")] + _per_half(block, fmt, stroke)

    facts = []
    for row in block["players"]:
        label = MF.label_for(row["player_id"], fmt)
        if stroke:
            count = int((row.get("by_stroke") or {}).get(stroke, 0))
            facts.append(_fact("%s played %d %s."
                               % (label, count, _plural(stroke.lower(), count)),
                               [str(count)]))
        else:
            by_stroke = row.get("by_stroke") or {}
            listed = (", ".join("%s %d" % (k, v) for k, v in sorted(by_stroke.items()))
                      if by_stroke else "none that carried a label")
            facts.append(_fact(
                "%s made %d contact%s: %s, with %d unlabelled."
                % (label, row["contacts"], "" if row["contacts"] == 1 else "s",
                   listed, row["unknown_strokes"]), [str(row["contacts"])]))
    facts.append(_fact(block["identity_note"]))
    facts.extend(_attribution_facts(result, fmt))
    if not fmt["person_level_valid"]:
        facts.append(_fact(MF.DOUBLES_WARNING_BODY if fmt["format"] == MF.DOUBLES
                           else MF.UNKNOWN_WARNING_BODY))
    return facts


def _attribution_facts(result: Dict[str, Any], fmt: Dict[str, Any]) -> List[Dict[str, Any]]:
    """
    The counts above are per side, as the side decoder assigned them. When some contacts
    have an uncertain or unknown hitter, say so with the split, so an uncertain contact is
    not presented as the player's confirmed shot. Every number is a count.
    """
    from streamlit_app.services import contact_attribution_service as CAS
    split = CAS.player_split(result)
    if not split["available"] or not split.get("unattributed") and not any(
            p["INFERRED"]["contacts"] for p in split["players"]):
        return []
    facts = []
    for text in CAS.summary_sentences(split, lambda pid: MF.label_for(pid, fmt)):
        # the counts only: digits inside an identifier such as PLAYER_01 are not values
        facts.append(_fact("Hitter evidence: " + text,
                           re.findall(r"(?<![A-Za-z0-9_])\d+(?![A-Za-z0-9_])", text)))
    return facts


def _per_half(block: Dict[str, Any], fmt: Dict[str, Any],
              stroke: Optional[str]) -> List[Dict[str, Any]]:
    """The half totals, named as halves, with no person attached to any of them."""
    facts = []
    for row in block["players"]:
        label = MF.label_for(row["player_id"], fmt)
        if stroke:
            count = int((row.get("by_stroke") or {}).get(stroke, 0))
            facts.append(_fact("%s: %d %s in total."
                               % (label, count, _plural(stroke.lower(), count)),
                               [str(count)]))
        else:
            facts.append(_fact("%s: %d contact%s in total."
                               % (label, row["contacts"],
                                  "" if row["contacts"] == 1 else "s"),
                               [str(row["contacts"])]))
    facts.append(_fact(MF.DOUBLES_WARNING_BODY if fmt["format"] == MF.DOUBLES
                       else MF.UNKNOWN_WARNING_BODY))
    return facts


LEFT_RIGHT_NOTE = (
    "This pipeline measures the FAR and NEAR halves of the court - the sides of the net "
    "as the camera sees them - and does not measure left against right, so the halves "
    "are reported that way rather than guessed into a left and a right.")

_LEFT_RIGHT = re.compile(r"\bleft\b|\bright\b", re.I)


def _which_half(result: Dict[str, Any], stroke: Optional[str],
                count_strokes: bool = False) -> List[Dict[str, Any]]:
    """
    Compare the two halves. Never two people.

    The comparison is stated between HALVES even on singles, because the question asked
    about sides; on singles each half happens to hold one person and the label says so.
    """
    fmt = MF.format_of(result)
    block = CSS.player_performance(result)
    if not block.get("available") or len(block.get("players") or []) < 2:
        return [_fact(block.get("message")
                      or "Fewer than two halves carry a total, so they cannot be "
                         "compared.")]
    scored = []
    for row in block["players"]:
        if stroke:
            value = int((row.get("by_stroke") or {}).get(stroke, 0))
        elif count_strokes:
            # "Which side had more STROKES" is a question about labelled strokes, not
            # about contacts. Answering it with the contact count gives a real number to
            # a question nobody asked.
            value = int(row["total_strokes"])
        else:
            value = int(row["contacts"])
        scored.append((MF.label_for(row["player_id"], fmt), value))
    scored.sort(key=lambda item: -item[1])
    noun = (_plural(stroke.lower(), scored[0][1]) if stroke
            else "labelled strokes" if count_strokes else "contacts")
    facts = [_fact("%s." % ", ".join("%s %d" % (name, value)
                                     for name, value in scored),
                   [str(v) for _n, v in scored])]
    if scored[0][1] == scored[1][1]:
        facts.append(_fact("The two are level on %s, so neither had more." % noun))
    else:
        facts.append(_fact("%s had more %s than %s."
                           % (scored[0][0], noun, scored[1][0])))
    if not fmt["person_level_valid"]:
        facts.append(_fact(MF.DOUBLES_WARNING_BODY if fmt["format"] == MF.DOUBLES
                           else MF.UNKNOWN_WARNING_BODY))
    return facts


def _rally_detail(result: Dict[str, Any], number: int) -> List[Dict[str, Any]]:
    rallies = _rallies(result)
    match = next((r for r in rallies if r.get("number") == number), None)
    if match is None:
        return [_fact("There is no rally %d in this analysis; %d %s segmented."
                      % (number, len(rallies),
                         "was" if len(rallies) == 1 else "were"))]
    duration = match.get("duration_seconds")
    strokes = match.get("stroke_count")
    facts = [_fact(
        "Rally %d runs from %s to %s%s, and contains %s stroke%s."
        % (number, match.get("start_clock"), match.get("end_clock"),
           (" lasting %.2f s" % duration) if isinstance(duration, (int, float))
           else " (its duration was not measured)",
           strokes, "" if strokes == 1 else "s"))]
    sequence = list(match.get("sequence") or [])
    if sequence:
        steps = "; ".join(
            "%s %s at %s" % (s.get("player_id") or "unattributed",
                             s.get("stroke_display") or "unlabelled", s.get("clock"))
            for s in sequence[:12])
        facts.append(_fact("In order: %s." % steps))
    else:
        facts.append(_fact("No individual stroke in it carried a player reference."))
    note = str(match.get("winner_note") or "").strip()
    if note:
        # The canonical note is a clause ("no layer in this pipeline observes a point
        # outcome"), so it needs a capital and a stop to sit in a paragraph of sentences.
        facts.append(_fact("Who won it is not reported: %s%s"
                           % (note[0].lower() + note[1:],
                              "" if note.endswith(".") else ".")))
    return facts


def build(question: str, result: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """
    The deterministic event facts for one question.

    Returns the same shape `insight_engine.build` returns, so the coach's existing
    response path can render it without a second formatter.
    """
    if not available(result):
        facts = [_fact(NO_ANALYSIS)]
        return {"facts": facts, "text": NO_ANALYSIS, "values": [],
                "metrics_used": [], "unavailable": ["events"],
                "facts_version": FACTS_VERSION}

    q = str(question or "").lower()
    facts: List[Dict[str, Any]] = []

    rally_match = _RALLY_NUMBER.search(q)
    names_player = bool(re.search(r"\bplayer\b|\bwho\b|\beach\b", q))
    stroke_named = _named_stroke(q, result)

    # Three different questions that used to land in one branch: one about a PERSON, one
    # about a SIDE, and one COMPARING the sides. Only the first is refused on doubles -
    # refusing the other two would withhold answers the half totals genuinely support.
    side_question = bool(_SIDE_QUESTION.search(q))
    person_question = bool(_PERSON_QUESTION.search(q)) and not side_question
    comparison = bool(_WHICH_COMPARISON.search(q))

    if rally_match:
        facts += _rally_detail(result, int(rally_match.group(1)))
    elif comparison and not person_question:
        facts += _which_half(result, stroke_named,
                             count_strokes=bool(re.search(r"\bstroke|\bshot", q)))
    elif stroke_named:
        facts += _per_player(result, stroke_named, person_question=person_question)
        facts.append(_fact(IDENTITY_NOTE))
    elif "rall" in q and not names_player and not side_question:
        facts += _rally_counts(result)
    elif names_player or side_question:
        facts += _per_player(result, person_question=person_question)
        facts.append(_fact(IDENTITY_NOTE))
    elif "summar" in q or "overview" in q or "tell me about the match" in q:
        facts += _counts(result) + _distribution(result) + _rally_counts(result)
    elif "stroke" in q or "shot" in q:
        facts += _counts(result) + _distribution(result)
    else:
        facts += _counts(result)

    # A question phrased in left/right gets told what this system actually measures,
    # rather than having far and near quietly answer as though they were left and right.
    if _LEFT_RIGHT.search(q):
        facts.append(_fact(LEFT_RIGHT_NOTE))

    facts.append(_fact(PREDICTION_NOTE))
    values: List[str] = []
    for fact in facts:
        values.extend(fact["values"])
    text = " ".join(f["text"] for f in facts)
    return {"facts": facts, "text": text, "values": values,
            "metrics_used": [], "unavailable": [], "facts_version": FACTS_VERSION}


def _plural(word: str, count: int) -> str:
    """English plural for the stroke names this model emits ("smash" -> "smashes")."""
    if count == 1:
        return word
    return word + ("es" if word.endswith(("s", "sh", "ch", "x", "z")) else "s")


def _named_stroke(question: str, result: Dict[str, Any]) -> Optional[str]:
    """
    A stroke class the question names, matched against what the model can actually emit.

    Taken from the distribution rather than a hardcoded list, so a question about a class
    this model does not have cannot be answered with a confident zero.

    The plural is part of the match. `\\bsmashs?\\b` does not match "smashes", which is
    how the question is actually typed, so "How many smashes did Player 1 play?" fell
    through to the general per-player branch and answered a different question.
    """
    block = CSS.distribution(result)
    for item in (block.get("items") or []):
        display = str(item.get("display") or "")
        if display and re.search(r"\b%s(?:es|s)?\b" % re.escape(display.lower()),
                                 question):
            return display
    return None
