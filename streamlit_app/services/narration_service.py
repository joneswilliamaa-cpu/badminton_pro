"""
One entry point for the AI analysis page: question in, structured answer out.

THE SPLIT THIS MODULE EXISTS TO MAKE
    `answer` is what a user reads. `validation` is what an auditor reads. They are
    separate keys in the result, and the page renders them in separate places, so a
    validator internal cannot leak into the answer by accident - there is no code path
    that puts an intent name or an evidence id into `answer.text`.

    Hiding the machinery is a presentation decision and nothing more. Every gate still
    runs, on every response, and a response that fails one is still discarded whole. The
    only change is where the reasoning is printed.

THE COMPACT BUNDLE
    The model is given the metrics relevant to the question, not all 39 cells. A prompt
    padded with irrelevant measurements is how a model ends up quoting a predicted-frame
    -share as a performance figure: every extra number is another wrong answer it can
    reach for.

    Grounding runs against the cells the model was given, so narrowing the prompt
    NARROWS what can be grounded rather than widening it. That is the safe direction: a
    number the model was never shown cannot become groundable by being omitted.
"""
from __future__ import annotations

import os
import sys
from typing import Any, Dict, List, Optional, Sequence

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import conversation_service as CV               # noqa: E402
from streamlit_app.services import display_service as DS                    # noqa: E402
from streamlit_app.services import entity_resolver as ER                    # noqa: E402
from streamlit_app.services import evidence_service as EV                   # noqa: E402
from streamlit_app.services import intent_resolver as IR                    # noqa: E402
from streamlit_app.services import llm_service as LS                        # noqa: E402
from streamlit_app.services import player_performance_service as PPS        # noqa: E402
from streamlit_app.services import report_service as RS                     # noqa: E402

SERVICE_VERSION = "narration_service/1"
PROMPT_VERSION = "measurements_led/2"

# Metrics worth putting in front of the model, by intent. Everything else stays in the
# evidence drawer: it is available to the reader, just not offered to the model as
# something to write a sentence about.
INTENT_METRICS: Dict[str, Sequence[str]] = {
    IR.PLAYER_PERFORMANCE: ("movement_distance", "average_speed", "court_coverage",
                            "visibility", "tracking_duration"),
    IR.PLAYER_COMPARISON: ("movement_distance", "average_speed", "court_coverage",
                           "visibility"),
    IR.MOVEMENT_ANALYSIS: ("movement_distance", "average_speed", "maximum_speed",
                           "court_coverage"),
    IR.MATCH_SUMMARY: ("movement_distance", "average_speed", "visibility"),
    IR.MATCH_ANALYTICS: ("movement_distance", "average_speed", "visibility"),
}
DEFAULT_METRICS = ("movement_distance", "average_speed", "court_coverage", "visibility")

# The chart shown beneath an answer, by intent.
INTENT_CHARTS: Dict[str, Sequence[str]] = {
    IR.MOVEMENT_ANALYSIS: ("movement_distance", "average_speed", "maximum_speed"),
    IR.PLAYER_COMPARISON: ("movement_distance", "average_speed", "court_coverage",
                           "visibility"),
}
DEFAULT_CHARTS = ("movement_distance", "average_speed", "court_coverage", "visibility")

REFUSAL_TEXT = ("The AI response could not be verified against the available evidence.")


def answer(question: str,
           bundles: Sequence[Dict[str, Any]],
           match_cells: Optional[Sequence[Dict[str, Any]]] = None,
           identity_records: Optional[Sequence[dict]] = None,
           history: Optional[Sequence[Dict[str, Any]]] = None) -> Dict[str, Any]:
    """
    Resolve, narrate and validate one question.

    Returns `answer` (user-facing), `charts`, `limitations`, `evidence` and `validation`
    (developer-facing). The page chooses which to render; it never has to decide what is
    safe to show, because an unverified response is not in `answer.text` at all.
    """
    ctx = CV.resolve(question, history or [])
    result: Dict[str, Any] = {
        "service_version": SERVICE_VERSION,
        "prompt_version": PROMPT_VERSION,
        "question": ctx["asked"],
        "context": ctx,
        "answer": {"text": None, "shown": False, "state": "PENDING"},
        "charts": [],
        "limitations": [],
        "evidence": [],
        "validation": {},
    }

    if ctx.get("status") == "NO_CONTEXT":
        result["answer"] = {"text": None, "shown": False, "state": "NO_CONTEXT",
                            "message": ctx["reason"]}
        result["validation"] = {"intent": None, "entity": None,
                                "reason": ctx["reason"]}
        return result

    effective = ctx["effective_question"]

    # "Show me Track 2" asks the interface to focus, not the model to speak. Routing it
    # through intent resolution refused it as an unsupported question, which told the
    # user the tool was broken when it simply was not a question at all.
    # An appearance reference is handled by the appearance route even when the sentence
    # opens with "show". "Show movement for the yellow shirt player" was being sent to
    # the entity resolver, which reads a colour as an unnamed player and returned
    # PLAYER_NOT_FOUND for a question the appearance route answers directly.
    def _has_appearance_reference(text: str) -> bool:
        from streamlit_app.services import player_reference as _PR
        return _PR.extract_reference(text).get("kind") == "APPEARANCE"

    if ctx.get("is_show_request") and not _has_appearance_reference(effective):
        ent = ER.resolve(effective, bundles, identity_records)
        result["validation"]["entity"] = ent
        if ent["status"] == ER.RESOLVED:
            b = next((x for x in bundles if x["player_id"] == ent["player_id"]), None)
            cells = list((b or {}).get("cells", {}).values())
            result["answer"] = {
                "text": None, "shown": False, "state": "SHOW_PLAYER",
                "focus_player_id": ent["player_id"],
                "message": f"Showing measured metrics for {ent.get('display')}.",
            }
            result["evidence"] = cells
            result["charts"] = _charts(IR.PLAYER_PERFORMANCE, bundles,
                                       {"player_ids": [ent["player_id"]]})
            result["limitations"] = _limitations(cells, bundles)
            result["subject"] = CV.subject_from(IR.PLAYER_PERFORMANCE, ent)
            return result
        result["answer"] = {
            "text": None, "shown": False,
            "state": ("PLAYER_NOT_FOUND" if ent["status"] == ER.NOT_FOUND
                      else "AMBIGUOUS_PLAYER"),
            "message": ent.get("reason") or "That player could not be resolved.",
            "candidates": ent.get("candidates"),
        }
        return result

    intent = IR.resolve(effective)
    result["validation"]["intent"] = intent

    if not intent.get("reaches_model"):
        result["answer"] = {
            "text": None, "shown": False, "state": "REFUSED",
            "message": intent.get("why_refused_early")
                       or intent.get("reason")
                       or "This question cannot be answered from the available evidence.",
        }
        result["validation"]["entity"] = None
        result["limitations"] = [intent.get("reason")] if intent.get("reason") else []
        return result

    scope, entity = _scope(effective, intent["intent"], bundles, match_cells,
                           identity_records)
    result["validation"]["entity"] = entity
    result["subject"] = CV.subject_from(intent["intent"], entity)

    # A comparison is computed, not generated. The natural way to phrase a comparison is
    # to rank, so asking a 1.5B model for one and then refusing its output produced a
    # refusal almost every time - while the honest answer was computable from the cells
    # all along. This path cannot rank, cannot invent a number, and always answers.
    # A ranking question is routed on its SHAPE, not only on its intent. "Which track
    # has the highest measured speed?" classifies as MOVEMENT_ANALYSIS, and answering it
    # through entity resolution refused it as naming no player - when it names every
    # player on purpose.
    if (ER.is_superlative(effective) and len(bundles) >= 2
            and intent["intent"] != IR.PLAYER_COMPARISON):
        # Gated by comparability, not availability alone: every value can exist and the
        # tracks still have been observed too differently to rank.
        rep = RS.quality_ranking(list(bundles), RS.metric_from_question(effective))
        result["answer"] = {
            "text": "\n\n".join(rep["lines"]), "shown": True,
            "state": "OK", "safe_to_display": True,
            "source": "DETERMINISTIC_REPORT", "model": None,
        }
        result["ranking"] = rep
        result["charts"] = _charts(intent["intent"], bundles, {})
        result["evidence"] = [c for b in bundles for c in _owned(b)]
        result["limitations"] = _limitations(result["evidence"], bundles)
        result["validation"]["generation"] = {
            "generated_by": "report_service.quality_ranking", "model_used": False,
            "why": ("a ranking is computed from the measured values and gated by the "
                    "comparability engine, so it is refused when any candidate is "
                    "unmeasured or not comparable."),
        }
        return result

    # An appearance reference ("the player in yellow") is resolved to a track and
    # answered deterministically. It is tried BEFORE the ordinary entity resolver, which
    # would read "yellow" as an unnamed player and refuse - or worse, fall through to the
    # only-two-players branch and answer about somebody else.
    appearance = _appearance_route(analysis_of(bundles), effective, bundles,
                                   identity_records, intent["intent"])
    if appearance is not None:
        result.update(appearance)
        return result

    if intent["intent"] == IR.PLAYER_COMPARISON:
        ids = list(entity.get("player_ids") or [])
        chosen = [b for b in bundles if b["player_id"] in ids] or list(bundles)

        if entity.get("status") == ER.RESOLVED and len(chosen) == 2:
            rep = RS.comparison(chosen[0], chosen[1])
            text = "\n\n".join(rep["summary"])
            generated_by = "report_service.comparison"
        elif entity.get("status") in (ER.RESOLVED, "ALL_PLAYERS") and chosen:
            # A superlative ("who moved the most?") is a ranking, and a ranking is only
            # honest when every candidate was measured. `rank` refuses and names the gap
            # rather than quietly ranking the subset it happens to be able to measure.
            rep = RS.quality_ranking(chosen, RS.metric_from_question(effective))
            text = "\n\n".join(rep["lines"])
            generated_by = "report_service.quality_ranking"
        elif len(bundles) >= 2:
            # "Compare movement distance" names a metric and no players: a request to
            # see the column, not to pick a winner.
            rep = RS.metric_across(list(bundles), RS.metric_from_question(effective))
            text = "\n\n".join(rep["summary"])
            generated_by = "report_service.metric_across"
        else:
            rep = None

        if rep is not None:
            result["answer"] = {
                "text": text, "shown": True, "state": "OK",
                "safe_to_display": True, "source": "DETERMINISTIC_REPORT",
                "model": None,
            }
            kind = rep.get("report_type")
            result["comparison"] = (
                rep if kind in ("PLAYER_COMPARISON", "METRIC_COMPARISON") else None)
            result["ranking"] = (rep if kind in ("METRIC_RANKING",
                                     "QUALITY_AWARE_RANKING") else None)
            result["charts"] = _charts(intent["intent"], bundles, entity)
            result["evidence"] = list(scope)
            result["limitations"] = _limitations(scope, bundles)
            result["validation"]["generation"] = {
                "generated_by": generated_by,
                "model_used": False,
                "why": ("templated from the evidence bundle: every sentence restates a "
                        "cell, so there is no claim for a validator to catch."),
            }
            return result

    if entity.get("status") in (ER.NOT_FOUND, ER.AMBIGUOUS):
        result["answer"] = {
            "text": None, "shown": False,
            "state": ("PLAYER_NOT_FOUND" if entity["status"] == ER.NOT_FOUND
                      else "AMBIGUOUS_PLAYER"),
            "message": entity.get("reason") or "That player could not be resolved.",
            "candidates": entity.get("candidates"),
        }
        return result

    # Full permitted set for grounding; a narrowed set for the prompt.
    permitted = [c for c in scope
                 if c.get("evidence_status") in EV.VALUE_BEARING
                 and c.get("value") is not None]
    result["evidence"] = list(scope)
    result["charts"] = _charts(intent["intent"], bundles, entity)
    result["limitations"] = _limitations(scope, bundles)

    if not permitted:
        result["answer"] = {
            "text": None, "shown": False, "state": "DATA_UNAVAILABLE",
            "message": ("No measured evidence is available to answer this. The metric is "
                        "unavailable from the current evidence."),
        }
        return result

    prompt_cells = _compact(permitted, intent["intent"])
    result["validation"]["prompt_cells"] = len(prompt_cells)
    result["validation"]["permitted_cells"] = len(permitted)
    result["validation"]["evidence_bundle_digest"] = EV.digest(
        [c["evidence_id"] for c in permitted])

    model = LS.verify_instruct_model()
    result["validation"]["model"] = model
    if not model.get("available"):
        result["answer"] = {
            "text": None, "shown": False, "state": "MODEL_ABSENT",
            "message": (f"{LS.DECLARED_MODEL}-Instruct is unavailable. Charts and "
                        f"analytics below are unaffected: they are computed from "
                        f"evidence, not generated."),
        }
        return result

    narration = LS.narrate(prompt_cells, effective, intent["intent"])
    result["validation"]["narration"] = narration

    if narration.get("shown"):
        # `safe_to_display` is the validator's own verdict, carried through rather than
        # recomputed. The page reads it as a second condition on rendering, so a future
        # change that sets `shown` without clearing it still cannot reach the reader.
        result["answer"] = {"text": narration["text"], "shown": True, "state": "OK",
                            "safe_to_display": narration.get("safe_to_display", True),
                            "model": narration.get("model_identity"),
                            "is_the_declared_model":
                                narration.get("is_the_declared_model")}
    else:
        result["answer"] = {
            "text": None, "shown": False, "state": narration.get("status", "REJECTED"),
            "message": REFUSAL_TEXT,
            "why": _refusal_reason(narration),
        }
    return result


# ============================================================ helpers
MATCH_INTENTS = (IR.MATCH_SUMMARY, IR.MATCH_ANALYTICS, IR.RALLY_ANALYSIS,
                 IR.SHOT_ANALYSIS, IR.AVAILABLE_METRICS)


def _owned(bundle):
    """
    A player's cells, each tagged with WHOSE they are.

    The cells carry no player field of their own, so a prompt built from several players
    was a list of unlabelled metrics - five Movement Distance lines with nothing to tell
    them apart. A model cannot attribute correctly from that, and neither could a reader.
    """
    who = (bundle.get("name") or {}).get("display", bundle.get("player_id"))
    return [{**c, "player": who} for c in (bundle.get("cells") or {}).values()]


def _scope(question, intent, bundles, match_cells, identity_records):
    """The cells this question is about, and the entity resolution that chose them."""
    if intent in MATCH_INTENTS:
        return list(match_cells or []), {"status": "MATCH", "by": "MATCH_SCOPE"}

    if intent == IR.PLAYER_COMPARISON:
        pair = ER.resolve_pair(question, bundles, identity_records)
        if pair["status"] == ER.RESOLVED:
            ids = {pair["a"]["player_id"], pair["b"]["player_id"]}
            cells = [c for b in bundles if b["player_id"] in ids for c in _owned(b)]
            return cells, {**pair, "player_ids": sorted(ids)}
        if pair["status"] == "ALL_PLAYERS":
            return [c for b in bundles for c in _owned(b)], pair
        return [], pair

    ent = ER.resolve(question, bundles, identity_records)
    if ent["status"] == ER.ALL_PLAYERS:
        return [c for b in bundles for c in _owned(b)], ent
    if ent["status"] == ER.RESOLVED:
        b = next((x for x in bundles if x["player_id"] == ent["player_id"]), None)
        return (_owned(b) if b else []), ent
    return [], ent


def _compact(permitted, intent):
    """
    The metrics worth offering the model for this question.

    Falls back to the full permitted set only when the narrowing would leave nothing -
    an empty prompt would produce a fluent answer with no evidence behind it, which is
    the one outcome worse than a cluttered prompt.
    """
    if intent in MATCH_INTENTS:
        # A match summary gets MATCH-level cells only. Given per-player cells it wrote
        # "the tracking process took 1.3 seconds" - one track's duration stated as a fact
        # about the whole match. Every number was real, correctly united and correctly
        # attributed to its metric; only the SUBJECT was wrong, which no value, unit or
        # metric check can see. The fix is to stop offering the model a number it would
        # have to guess the owner of.
        return [c for c in permitted
                if (c.get("provenance") or {}).get("component") == "match_analytics"] \
            or list(permitted)

    # Player cells carry their own `card_key`; use it rather than re-deriving one from
    # the metric name. The derivation returned None for anything it did not recognise and
    # None was treated as "keep", so a narrowing meant to offer 5 metrics per player was
    # still handing over 48 cells - including the predicted-frame-share the model then
    # quoted as a performance figure.
    wanted = set(INTENT_METRICS.get(intent, DEFAULT_METRICS))
    narrowed = [c for c in permitted if c.get("card_key") in wanted]
    return narrowed or list(permitted)


def _charts(intent, bundles, entity):
    """Chart series for the answer, drawn from the same bundles the cards use."""
    if not bundles:
        return []
    wanted = INTENT_CHARTS.get(intent, DEFAULT_CHARTS)
    ids = set(entity.get("player_ids") or [])
    scope = [b for b in bundles if b["player_id"] in ids] if ids else list(bundles)
    if not scope:
        scope = list(bundles)
    return [PPS.chart_series(scope, key) for key in wanted]


def _limitations(scope, bundles):
    """
    What this answer cannot cover, in words rather than in status vocabulary.

    Stated on every answer, not only failing ones: a reader who sees limitations only
    when something went wrong learns to read their absence as a guarantee.
    """
    out: List[str] = []
    missing = {}
    for c in scope:
        if c.get("evidence_status") in EV.VALUE_BEARING and c.get("value") is not None:
            continue
        label = c.get("label") or c.get("metric_name")
        missing.setdefault(str(c.get("evidence_status")), set()).add(label)
    for status, labels in sorted(missing.items()):
        out.append(f"{DS.empty_state(status)} ({status}): "
                   + ", ".join(sorted(labels)[:6]))
    out.append("Nothing here is validated against independent human ground truth. "
               "MEASURED means the pipeline computed it, not that anyone checked it.")
    out.append("These are measured tracking metrics and do not by themselves establish "
               "playing ability.")
    flagged = [b for b in bundles or [] if b.get("impossible_speed_samples")]
    if flagged:
        out.append(f"{len(flagged)} track(s) contain speed samples above the human "
                   f"sprint record. They are shown rather than filtered, because a "
                   f"filter chosen to remove a known bad case is fitted to it.")
    return out


def _refusal_reason(narration):
    """A short, non-technical account of which gate refused, for the warning box."""
    status = narration.get("status")
    if narration.get("forbidden_claims"):
        return ("It made a judgement the measurements cannot support, such as ranking "
                "players by ability.")
    numeric = narration.get("numeric") or {}
    if numeric.get("misattributed"):
        m = numeric["misattributed"][0]
        return (f"It attached a real measurement to the wrong metric "
                f"(quoted {m['numeral']} as {m['named_metric']}).")
    if numeric.get("ungrounded"):
        return "It contained a number that does not appear in the evidence."
    if status == "UNCITED_CLAIM":
        return "Nothing in it could be traced back to a measurement."
    return "It did not pass evidence validation."


# ============================================================ appearance references
def analysis_of(bundles):
    """
    The analysis these bundles came from, reconstructed for scope checking.

    `answer()` receives bundles rather than the analysis, so the video scope is rebuilt
    from the scoped player ids. Without it, appearance records could not be checked
    against this video at all - and an unchecked record is the cross-video contamination
    the whole identity layer exists to prevent.
    """
    for b in bundles or []:
        pid = str(b.get("player_id") or "")
        if ":" in pid:
            clip = pid.rsplit(":", 1)[0]
            return {"session_id": clip, "video": clip}
    return None


def _appearance_route(analysis, question, bundles, identity_records, intent):
    """
    Answer an appearance-referenced question, or return None to let the normal path run.

    Returns None whenever the question contains no appearance reference at all, so this
    is additive: questions that worked before are untouched.
    """
    from streamlit_app.services import player_reference as PR

    reference = PR.extract_reference(question)
    if reference.get("kind") != "APPEARANCE":
        return None

    if intent == IR.PLAYER_COMPARISON:
        report = PR.comparison(analysis, question, bundles, identity_records)
    else:
        report = PR.performance(analysis, question, bundles, identity_records)

    if report["status"] != PR.RESOLVED:
        return {
            "answer": {"text": None, "shown": False, "state": report["status"],
                       "message": report["message"],
                       "candidates": report.get("candidates")},
            "validation": {"intent": {"intent": intent},
                           "entity": report.get("resolution"),
                           "generation": {"generated_by": "player_reference",
                                          "model_used": False,
                                          "why": ("an appearance reference that does not "
                                                  "resolve to exactly one track is "
                                                  "refused, never guessed.")}},
            "charts": [], "evidence": [], "limitations": [PR.NOT_ABILITY],
        }

    return {
        "answer": {"text": report["text"], "shown": True, "state": "OK",
                   "safe_to_display": True, "source": "DETERMINISTIC_REPORT",
                   "model": None, "label": report.get("label")},
        "comparison": report.get("comparison"),
        "charts": _charts(intent, bundles, {}),
        "evidence": [c for b in bundles for c in _owned(b)],
        "limitations": [PR.NOT_ABILITY, PR.APPEARANCE_IS_NOT_IDENTITY],
        "validation": {"intent": {"intent": intent},
                       "entity": report.get("resolution"),
                       "generation": {"generated_by": "player_reference",
                                      "model_used": False,
                                      "why": ("an appearance reference resolves to a "
                                              "track, and the track's measurements are "
                                              "read from the evidence bundle.")}},
    }
