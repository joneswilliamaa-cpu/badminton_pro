"""
One question, routed through the checks that must happen before a model is reachable.

THE ORDER IS THE POINT

    question
       ↓  intent          — is this answerable at all?
       ↓  context         — does "he" refer to somebody?
       ↓  resolution      — which player, exactly one?
       ↓  availability    — was the thing asked about measured?
       ↓  deterministic   — the answer, computed
       ↓  optional rewrite

    Each stage can stop the pipeline, and each stops it BEFORE the model. That ordering
    is the whole safety property: a question about who is better never reaches a language
    model, so there is no opportunity for it to produce a fluent answer to a question the
    evidence cannot support.

WHAT THIS MODULE DECIDES AND WHAT IT DELEGATES
    It decides the ORDER and where to stop. It decides nothing else:

      · what a question is about      → `ai_coach.coaching_modes`
      · who the question names        → `player_reference_resolver`
      · what a pronoun refers to      → `coach_conversation_service`
      · whether a metric has a value  → `report_service.formatters`
      · what the answer says          → `coach_intelligence` / `report_service`

    A router that also answered would become a second opinion on all five, and the
    disagreement would surface as a coaching answer that contradicts the card beside it.

THE REFUSALS ARE NOT ERRORS
    "Who is fitter?" gets an answer: fitness is not measured by the available tracking
    data. That is a true, useful sentence and it is returned as a normal result, not as a
    failure. The distinction matters because a refusal rendered as an error reads as a
    broken system rather than an honest one.
"""
from __future__ import annotations

import os
import re
import sys
from typing import Any, Dict, List, Optional, Sequence

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import coach_conversation_service as CC        # noqa: E402
from streamlit_app.services import coach_intelligence as CINT              # noqa: E402
from streamlit_app.services import intent_specificity as IS               # noqa: E402
from streamlit_app.services import player_reference_resolver as PRR        # noqa: E402
from streamlit_app.services import report_service as RS                    # noqa: E402
from streamlit_app.services.ai_coach import coaching_modes as CM           # noqa: E402

SERVICE_VERSION = "coach_question_router/1"

# Where the pipeline stopped. The stage IS the explanation.
INTENT = "INTENT"
CONTEXT = "CONTEXT"
RESOLUTION = "RESOLUTION"
AVAILABILITY = "AVAILABILITY"
ANSWERABLE = "ANSWERABLE"

STAGES = (INTENT, CONTEXT, RESOLUTION, AVAILABILITY, ANSWERABLE)

REFUSED = "REFUSED"
NEEDS_SELECTION = "NEEDS_SELECTION"
NEEDS_CONTEXT = "NEEDS_CONTEXT"
NOT_MEASURED = "NOT_MEASURED"
OK = "OK"

# The refusals the brief names, in the wording it asks for. Sourced from
# `coaching_modes`' reason so the explanation and the rule cannot drift apart.
REFUSAL_OPENING = "This analysis contains tracking measurements, but "

MODEL_NEVER_SEES = (
    "A refused question is answered from this table and never sent to the model. A 1.5B "
    "model asked who is fitter will answer, fluently, with nothing behind it - and a "
    "fluent answer to an unanswerable question is indistinguishable from a real one.")


def _asks_about_a_rally_winner(question: str) -> bool:
    """
    Whether the refusal should be phrased about rally winners rather than about scores.

    A narrowing of the WORDING only. The question is refused either way, at the same
    stage, without a model — this decides which true sentence the reader is shown.
    """
    text = str(question or "").lower()
    return ("rally" in text or "point" in text) and (
        "won" in text or "win" in text or "winner" in text)


def refusal_sentence(reason: str) -> str:
    """The refusal, phrased as a fact about the data rather than as a rejection."""
    text = str(reason or "").strip()
    if not text:
        return ("This analysis contains tracking measurements, but they do not support "
                "that question.")
    return f"{REFUSAL_OPENING}{text}."


# ==================================================== the router
def route(question: str,
          analysis: Optional[Dict[str, Any]] = None,
          player_labels: Optional[Dict[str, Any]] = None,
          bundles: Optional[Sequence[Dict[str, Any]]] = None,
          records: Optional[Sequence[dict]] = None,
          frames: Optional[Sequence[dict]] = None,
          positions: Optional[Dict[str, Any]] = None,
          context: Optional[Dict[str, Any]] = None,
          confirmed: Optional[Sequence[str]] = None) -> Dict[str, Any]:
    """
    Route one question and report where it got to.

    `reaches_model` is the caller's gate. It is false whenever the question was refused,
    blocked on an ambiguous reference, or blocked on a pronoun with no referent — and in
    every one of those cases there is still an ANSWER, because "this is not measured" and
    "which of these two did you mean" are both better than silence.
    """
    asked = str(question or "").strip()
    frames = list(frames or [])
    result: Dict[str, Any] = {
        "service_version": SERVICE_VERSION,
        "asked": asked,
        "question": asked,
        "stage": INTENT,
        "status": OK,
        "reaches_model": False,
        "mode": None,
        "tracks": [],
        "labels": [],
        "sentences": [],
        "resolution": None,
        "expansion": None,
        "metric": None,
        "available": None,
        "intent": None,
        "specificity": None,
        "capability": None,
        "level": None,
        "routes": [],
        "model_never_sees": MODEL_NEVER_SEES,
    }
    if not asked:
        result.update(status=REFUSED, sentences=["No question was asked."])
        return result

    # ---- 1. intent. An unsupported topic stops here, before anything is built.
    from streamlit_app.services.ai_coach import capabilities as CAPS
    classified = CAPS.apply_registry(asked, CM.classify(asked))
    result["mode"] = classified["mode"]
    if classified.get("capability"):
        # A question family the registry says the coach cannot answer: its stated response,
        # deterministically, with no model call and no unrelated measurement.
        result.update(status=REFUSED, stage=INTENT, reaches_model=False,
                      reason=classified.get("reason"), capability=classified["capability"],
                      intent=IS.UNSUPPORTED_ABILITY, specificity=IS.classify(asked),
                      sentences=[classified["refusal"], CINT.DESCRIBES_NOT_JUDGES])
        return result
    if classified["mode"] == CM.REFUSED:
        # A rally-winner question is refused for the right reason and answered in the
        # reader's own terms. "This pipeline observes no score" is true and general;
        # somebody who asked about Rally 1 should be told about rally winners.
        sentences = [refusal_sentence(classified.get("reason"))]
        if _asks_about_a_rally_winner(asked):
            from streamlit_app.services import rally_service as RLY
            from streamlit_app.services import canonical_rally_service as CRS  # noqa: E402
            refusal = CRS.winner(frames)
            sentences = [refusal["message"], refusal["never_inferred_from"]]
        else:
            sentences.append(CINT.DESCRIBES_NOT_JUDGES)
        result.update(status=REFUSED, stage=INTENT, reaches_model=False,
                      reason=classified.get("reason"),
                      intent=IS.UNSUPPORTED_ABILITY,
                      specificity=IS.classify(asked),
                      sentences=sentences)
        return result

    # ---- 2. context. "his" must refer to somebody this conversation named.
    expansion = CC.expand(asked, context, analysis, player_labels)
    result["expansion"] = expansion
    result["question"] = expansion["question"]
    if expansion["status"] in (CC.NO_CONTEXT, CC.STALE_CONTEXT):
        result.update(status=NEEDS_CONTEXT, stage=CONTEXT, reaches_model=False,
                      sentences=[expansion["message"]])
        return result

    # ---- 3. resolution. One resolver, and never a guess between two players.
    resolution = PRR.resolve(result["question"], analysis,
                             player_labels=player_labels,
                             appearance_records=records, frames=frames,
                             bundles=bundles)
    result["resolution"] = resolution
    result["stage"] = RESOLUTION

    tracks = [entry["track_id"] for entry in resolution["references"]]
    if resolution["needs_selection"] and not confirmed:
        result.update(status=NEEDS_SELECTION, reaches_model=False,
                      sentences=[resolution["selection_required"][0]["message"]])
        return result
    if not tracks and confirmed:
        tracks = [str(track) for track in confirmed]

    result["tracks"] = tracks
    result["labels"] = [(player_labels or {}).get(track, {}).get("label") or track
                        for track in tracks]

    # ---- 3b. intent specificity. WHICH data this question needs, decided before any
    # model runs — a model asked what a question is about would then be choosing which
    # measurements the reader is shown.
    specificity = IS.classify(result["question"])
    result["specificity"] = specificity
    result["intent"] = specificity["intent"]

    # How specific the question is, decided AFTER resolution so "was a player named"
    # comes from the one resolver rather than from a second guess at which words look
    # like names.
    detail = IS.specificity(result["question"], has_player=bool(tracks))
    result["level"] = detail["level"]
    result["routes"] = list(detail["routes"])
    result["level_reason"] = detail["reason"]

    # A stroke or rally question whose layer produced nothing is answered by saying so.
    # Sending an empty context to a model is how an unavailable feature acquires a
    # confident description of what it found.
    capability = IS.availability(specificity["intent"], records=frames)
    result["capability"] = capability
    if not capability["available"] and capability["required"]:
        result.update(status=NOT_MEASURED, stage=AVAILABILITY, reaches_model=False,
                      sentences=[capability["message"]])
        return result

    # ---- 4. availability. A question about a metric nobody measured is answered by
    # saying so, not by sending an empty context to a model that will fill it in.
    metric = RS.metric_from_question(result["question"])
    result["metric"] = metric
    result["stage"] = AVAILABILITY
    if metric and tracks:
        by_track = {(b.get("name") or {}).get("track_id"): b for b in bundles or []}
        missing = [label for track, label in zip(tracks, result["labels"])
                   if not _has(by_track.get(track), metric)]
        result["available"] = not missing
        if missing:
            result.update(status=NOT_MEASURED, reaches_model=False,
                          sentences=[_not_measured_sentence(metric, missing)])
            return result

    result.update(stage=ANSWERABLE, status=OK, reaches_model=True)
    return result


def _has(bundle: Optional[Dict[str, Any]], card_key: str) -> bool:
    from streamlit_app.services.report_service import formatters as F

    cells = (bundle or {}).get("cells") or {}
    return bool(F.measurement(cells.get(card_key), card_key)["available"])


def _not_measured_sentence(metric: str, missing: Sequence[str]) -> str:
    """
    Which player is missing what, said plainly.

    Naming the metric and the player lets the reader tell an absent measurement from a
    broken system. "No data" tells them neither.
    """
    name = RS.display_name(metric)
    who = " and ".join(missing)
    return (f"{name} was not measured for {who} in this video, so that question cannot "
            f"be answered from this analysis.")


# ==================================================== event-layer answers
#
# Rally and stroke questions are answered DETERMINISTICALLY and without the model. Their
# honest answers are mostly statements about what is not measured, and a rewrite of "no
# stroke name is active" is the single sentence on this dashboard most likely to come
# back as a stroke name.
# ==================================================== per-player event answers
def _player_event_lines(records, tracks, names, result):
    """
    A shot-event answer about the players the question named.

    THE COMPARISON RULE (one player or several, the same rule): a side with no measured
    count is reported as having no measured count. It is never rendered as 0, and a
    comparison with an unavailable side is refused as incomplete rather than decided in
    favour of the side that has a number.
    """
    from streamlit_app.services import shot_event_service as SE

    from streamlit_app.services import player_identity_service as PIDS
    counts = PIDS.player_shot_counts(records, names)
    per_track = counts["counts"]
    label = dict(names or {})

    if not result["attributed"]:
        return [result["message"], result["is_not_a_stroke"]]

    sides = []
    for track in tracks:
        # The service's own ordered rows for this track. Nothing here sorts, picks a
        # best match, or chooses between candidates — the ordering was decided once, by
        # the layer that produced the counts.
        rows = [r for r in counts["rows"] if r["track_id"] == track]
        sides.append({"track": track,
                      "name": label.get(track) or "This player",
                      "total": sum(r["count"] for r in rows) if rows else None,
                      "rows": rows})

    lines = []
    for side in sides:
        if side["total"] is None:
            # NO MEASURED COUNT IS NOT ZERO. The events exist; none of them was
            # attributed to this player, which is a statement about the attribution
            # layer and not about how much they played.
            lines.append(f"No shot event in this analysis is attributed to "
                         f"{side['name']}, so no measured count is available for them.")
        else:
            detail = ", ".join(f"{r['label'].replace('_', ' ').title()} {r['count']}"
                               for r in side["rows"])
            lines.append(f"{side['name']} recorded {side['total']} measured shot "
                         f"event{'' if side['total'] == 1 else 's'}: {detail}.")

    if len(sides) > 1:
        missing = [s["name"] for s in sides if s["total"] is None]
        if missing:
            lines.append(f"A complete comparison cannot be made because no measured "
                         f"count is available for {', '.join(missing)}. An unavailable "
                         f"count is not a zero.")
    if counts["excluded_rows"]:
        lines.append("Events not attributable to any player: "
                     + ", ".join(f"{row['count']} {row['display']}"
                                 for row in counts["excluded_rows"]) + ".")
    lines.append(result["is_not_a_stroke"])
    return lines


def _classifier_exists() -> bool:
    """
    Whether a trained stroke classifier exists at all.

    Read from the dataset layer rather than assumed, so this sentence stops being said
    the moment one is trained.
    """
    from streamlit_app.services import stroke_dataset_service as DS

    return bool(DS.activation_report()["activated"])


def _activation_sentence(label, activation):
    """
    What would have to happen before a stroke count could exist, or that one now does.

    Derived from the activation report, so the two cannot disagree. The pre-activation
    sentence is the brief's own wording; the post-activation one names the model, and is
    reachable only when the deterministic classifier has actually produced events.
    """
    if activation["activated"]:
        return (f"Active stroke labels: {', '.join(activation['activated'])}. "
                f"Counts for these come from the deterministic classifier, not from a "
                f"language model.")
    # No classifier exists, so there is no prediction to report and nothing to hedge
    # about. §18's pre-activation sentence, stated plainly.
    if not _classifier_exists():
        return ("Stroke-specific classification is not currently activated. No stroke "
                "classifier has been trained, so no event carries a predicted stroke "
                "label.")
    blockers = ", ".join(activation["first_blocker"]).replace("_", " ").lower()
    shown = (label or "stroke").replace("_", " ").lower()
    return (f"Stroke-specific classification has not been validated. No {shown} label "
            f"can be activated while the first unmet requirement is: {blockers}.")


def event_answer(intent: str,
                 records: Optional[Sequence[dict]] = None,
                 question: str = "",
                 labels: Optional[Sequence[str]] = None,
                 tracks: Optional[Sequence[str]] = None,
                 names: Optional[Dict[str, str]] = None) -> Optional[List[str]]:
    """
    The deterministic answer for a rally or stroke question, or None to fall through.

    Returns None for every other intent, so the general coach path is unchanged.

    `tracks` are the track ids the central resolver produced for this question, and
    `names` the display map. They are supplied by the caller and never resolved here —
    a second resolver in this module is exactly what the resolution phase removed.
    """
    from streamlit_app.services import intent_specificity as IS
    from streamlit_app.services import rally_service as RLY
    from streamlit_app.services import canonical_rally_service as CRS  # noqa: E402
    from streamlit_app.services import stroke_service as STK
    from streamlit_app.services import trajectory_quality_service as TQ

    text = str(question or "").lower()
    picked = [t for t in (tracks or []) if t]

    if intent == IS.RALLY:
        # A winner question is refused before anything is counted: no layer observes a
        # point outcome, and a rally duration is not evidence of who won it.
        if "won" in text or "winner" in text or "win" in text:
            refusal = CRS.winner(records)
            return [refusal["message"], refusal["never_inferred_from"]]

        summary = CRS.summary(records)
        if not summary["available"]:
            return [summary["message"]]

        # ---- "What happened in Rally 2?" — a SPECIFIC EVENT, answered about that rally.
        #
        # Answering with the match-wide summary would be answering a question the reader
        # did not ask, under a heading that says they did.
        numbered = re.search(r"\brally\s*(?:number\s*)?(\d+)\b", text)
        if numbered:
            wanted = int(numbered.group(1))
            detail = CRS.details(records, wanted)
            if not detail["available"]:
                return [f"Rally {wanted} is not present in this analysis. "
                        f"{summary['total']} rall"
                        f"{'y was' if summary['total'] == 1 else 'ies were'} detected."]
            rally = detail["rally"]
            lines = [f"Rally {wanted} lasted {rally['duration_display']}."
                     if rally["duration_seconds"] is not None else
                     f"Rally {wanted}'s duration could not be measured."]
            if detail["contact_count"] is not None:
                lines.append(
                    f"{detail['contact_count']} contact event"
                    f"{'' if detail['contact_count'] == 1 else 's'} "
                    f"{'was' if detail['contact_count'] == 1 else 'were'} detected "
                    f"during this rally.")
            elif detail["window_note"]:
                lines.append(detail["window_note"])
            lines.append("No rally winner measurement is available.")
            lines.append(detail["never_named"])
            return lines

        lines = [f"The analysis detected {summary['total']} rally "
                 f"event{'' if summary['total'] == 1 else 's'}."]
        if summary["longest_display"]:
            lines.append(f"The longest measured rally lasted "
                         f"{summary['longest_display']}.")
        if summary["exclusion_note"]:
            lines.append(summary["exclusion_note"])
        longest = summary["longest"]
        if longest and ("longest" in text or "happened" in text):
            detail = CRS.details(records, longest["number"])
            if detail["available"] and detail["contact_count"] is not None:
                lines.append(
                    f"That rally contained {detail['contact_count']} detected contact "
                    f"candidate{'' if detail['contact_count'] == 1 else 's'}. "
                    f"Individual stroke types are currently unavailable.")
        return lines

    if intent == IS.SHOT_CANDIDATE:
        # The one event question this build can answer with a real count. Answered with
        # what a candidate IS, so the number is not read as a stroke tally.
        result = STK.candidates_by_player(records, names)

        # ---- "How many shot events did Aarav record?" — answered ABOUT AARAV.
        #
        # Answering with the match total under a question that named a player would give
        # a number that is real and about somebody else.
        if picked:
            return _player_event_lines(records, picked, names, result)

        # THE PARTITION, from the audit layer, stated as three figures and never as an
        # addition. "5 of 7 were attributed" is true and invites the reader to work out
        # the remaining 2 for themselves; saying all three removes the arithmetic.
        from streamlit_app.services import shot_audit_service as AUD

        split = AUD.match_vs_player(records, names)
        lines = [f"{result['total']} shot candidate"
                 f"{'' if result['total'] == 1 else 's'} "
                 f"{'was' if result['total'] == 1 else 'were'} detected."]
        if not result["attributed"]:
            lines.append(result["message"])
        elif result["rows"]:
            named = [r for r in result["rows"] if r["player"]]
            if named:
                lines.append("Attributed to a player: "
                             + ", ".join(f"{r['player']} {r['candidates']}"
                                         for r in named) + ".")   # already ordered
            if split["unassigned"]:
                lines.append(
                    f"{split['match_events']} event"
                    f"{'' if split['match_events'] == 1 else 's'} at match level, "
                    f"{split['player_attributed']} attributed to a player and "
                    f"{split['unassigned']} left unassigned: "
                    + ", ".join(f"{row['count']} {row['display']}"
                                for row in split["unassigned_breakdown"]) + ".")
        lines.append(result["is_not_a_stroke"])
        return lines

    if intent == IS.SERVE:
        rows = STK.serve_rows(records)
        declared = [r for r in rows if r["status"] != STK.NOT_DECLARED]
        undeclared = [r for r in rows if r["status"] == STK.NOT_DECLARED]
        lines = []
        if declared:
            names = ", ".join(r["display"] for r in declared)
            lines.append(f"{names} is declared in the shot taxonomy and is not active in "
                         f"this build, so no measured serve count is available.")
        if undeclared:
            names = ", ".join(r["display"] for r in undeclared)
            lines.append(f"{names} are not declared in the shot taxonomy at all, so they "
                         f"have no status to activate and no count to report.")
        lines.append(STK.NOT_VALIDATED)
        return lines

    if intent == IS.STROKE:
        summary = STK.summary(records)
        named = [label for label in STK.STROKE_TAXONOMY
                 if label.replace("_", " ").lower() in text
                 or label.lower() in text]
        lines = []
        # ---- "How many smashes did Aarav hit?"
        #
        # The refusal is about the CATEGORY, and it is said about the player the question
        # named. A generic "stroke classification is inactive" answers a question nobody
        # asked; a per-player zero would answer it wrongly.
        # The activation status, read rather than described. When a label does become
        # active this sentence changes by itself; a hardcoded "not validated" would keep
        # saying so after it stopped being true.
        from streamlit_app.services import stroke_dataset_service as DS

        activation = DS.activation_report()

        if named and picked:
            who = ", ".join((names or {}).get(t) or "this player" for t in picked)
            gate = STK.evaluate(named[0], records, per_player=True)
            lines.append(f"No measured {named[0].replace('_', ' ').lower()} count is "
                         f"available for {who}. {gate['reason']}")
            lines.append("An unavailable count is not a zero: nothing counted "
                         f"{named[0].replace('_', ' ').lower()}es for anybody in this "
                         f"analysis." if named[0].endswith("SH") else
                         "An unavailable count is not a zero: this category was never "
                         "counted for anybody in this analysis.")
            lines.append(_activation_sentence(named[0], activation))
            lines.append(STK.NOT_VALIDATED)
            return lines
        if named:
            # A question naming a stroke gets an answer about THAT stroke's status, not a
            # generic unavailability notice: the reader asked about smashes.
            shown = named[0].replace("_", " ").title()
            lines.append(
                f"{shown} classification is currently inactive for this analysis. The "
                f"available measurements do not provide sufficient validated shuttle "
                f"trajectory and stroke classification evidence to reliably count "
                f"{shown.lower()}es." if shown.lower().endswith("sh") else
                f"{shown} classification is currently inactive for this analysis. The "
                f"available measurements do not provide sufficient validated shuttle "
                f"trajectory and stroke classification evidence to reliably count them.")
        if summary["available"]:
            lines.append(f"The analysis produced {summary['total']} stroke "
                         f"event{'' if summary['total'] == 1 else 's'}, none of which "
                         f"carries a badminton stroke name.")
        else:
            lines.append(summary["message"])
        lines.extend(TQ.why_strokes_unavailable(records)[:1])
        lines.append(_activation_sentence(named[0] if named else None, activation))
        lines.append(STK.NOT_VALIDATED)
        return lines

    return None


# ==================================================== the three answer layers
FACTS = "FACTS"
INTERPRETATION = "INTERPRETATION"
REWRITE = "REWRITE"


def layers(bundle: Optional[Dict[str, Any]], label: str,
           position: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """
    The two deterministic layers, which exist whether or not a model does.

    LAYER 1 is what was measured. LAYER 2 describes the measured data and nothing beyond
    it — where positions were observed, which metrics one player has and another does
    not. LAYER 3 is the optional rewrite and belongs to `ai_coach`; it is named here only
    so the ordering is visible in one place.
    """
    insights = CINT.player_insights(bundle, label, position)
    return {
        "service_version": SERVICE_VERSION,
        FACTS: [insights["summary"][0]],
        INTERPRETATION: insights["summary"][1:],
        "cards": insights["cards"],
        "approved": list(insights["summary"]),
        "rule": ("only these sentences may be offered for rewrite. The model receives "
                 "finished sentences, never raw pipeline data, so there is nothing in "
                 "its input to compute a new number from."),
    }


def approved_facts(sentences: Sequence[str]) -> List[str]:
    """The sentences a rewrite may see: deterministic output, already phrased."""
    return [str(s) for s in sentences or [] if str(s).strip()]
