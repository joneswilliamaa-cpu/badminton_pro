"""
The AI Coach orchestrator.

    analytics -> evidence -> quality -> comparability -> deterministic report
              -> coach context -> Qwen2.5-1.5B-Instruct -> validator -> UI

THE MODEL EXPLAINS. IT NEVER COMPUTES.
    Every number in a coach answer was computed before the model was called, and the
    validator checks the answer back against exactly the context that was offered. The
    comparison difference in particular is taken from the deterministic engine's own
    field; a model asked to subtract returns a plausible number cited as confidently as
    a correct one.

THE READER ALWAYS GETS AN ANSWER.
    Model absent, identity mismatch, failed validation - each produces the deterministic
    report rather than an error. The failure is recorded and visible in Advanced Details;
    it is not what a coach is shown instead of their measurements.
"""
from __future__ import annotations

import os
import sys
import time
from typing import Any, Dict, List, Optional, Sequence

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services.ai_coach import coach_context as CTX             # noqa: E402
from streamlit_app.services.ai_coach import coach_prompt as PROMPT           # noqa: E402
from streamlit_app.services.ai_coach import coach_response as RESP           # noqa: E402
from streamlit_app.services.ai_coach import coaching_modes as MODES          # noqa: E402
from streamlit_app.services.ai_coach import coaching_validator as VALIDATOR  # noqa: E402
from streamlit_app.services.ai_coach import limitations as LIM               # noqa: E402

SERVICE_VERSION = "coach_service/1"

# The declared model, and the identity that must match it. Stated here so a mismatch is
# detectable rather than assumed from a tag name.
DECLARED_MODEL = "Qwen2.5-1.5B-Instruct"
DECLARED_DIGEST = "65ec06548149b04c096a120e4a6da9d4"
DECLARED_QUANTIZATION = "Q4_K_M"

MODEL_ABSENT = "MODEL_ABSENT"
MODEL_IDENTITY_MISMATCH = "MODEL_IDENTITY_MISMATCH"
MODEL_READY = "READY"

# Comparisons are never generated. The natural phrasing of a comparison is a ranking.
DETERMINISTIC_MODES = (MODES.PLAYER_COMPARISON_COACH, MODES.LIMITATIONS_COACH)


def model_state() -> Dict[str, Any]:
    """
    Whether the declared model is present AND is the declared model.

    Absence and mismatch are different failures with different fixes: one means install
    it, the other means something else is installed under that name. There is no
    fallback in either case.
    """
    from streamlit_app.services import llm_service as LS
    verification = LS.verify_instruct_model()
    identity = verification.get("identity")
    digest = verification.get("digest")

    if not verification.get("available"):
        return {"status": MODEL_ABSENT, "ready": False,
                "identity": identity, "digest": digest,
                "declared": DECLARED_MODEL,
                "reason": verification.get("reason") or "the model is not present",
                "fallback_model": "REFUSED"}

    if identity != DECLARED_MODEL or (digest and digest != DECLARED_DIGEST):
        return {"status": MODEL_IDENTITY_MISMATCH, "ready": False,
                "identity": identity, "digest": digest,
                "declared": DECLARED_MODEL, "declared_digest": DECLARED_DIGEST,
                "reason": ("the present model does not match the declared identity or "
                           "digest"),
                "fallback_model": "REFUSED"}

    return {"status": MODEL_READY, "ready": True, "identity": identity,
            "digest": digest, "quantization": verification.get("quantization"),
            "declared": DECLARED_MODEL, "fallback_model": "REFUSED"}


def _generate(context: Dict[str, Any]) -> Dict[str, Any]:
    """One generation attempt, with the prompt built from the context."""
    from streamlit_app.services import llm_service as LS
    prompt = PROMPT.build(context)
    started = time.time()
    try:
        generator = LS._ollama_generator({"generation": {
            "max_new_tokens": 320, "temperature": 0.0, "top_p": 1.0,
            "repetition_penalty": 1.0, "seed": 0, "timeout_seconds": 300.0}})
        text, _telemetry = generator.generate(prompt)
        return {"ok": True, "text": text,
                "seconds": round(time.time() - started, 2),
                "prompt_version": PROMPT.PROMPT_VERSION,
                "prompt_characters": len(prompt)}
    except Exception as exc:                                              # noqa: BLE001
        return {"ok": False, "text": None, "error": type(exc).__name__,
                "seconds": round(time.time() - started, 2)}


def ask(question: str,
        players: Sequence[Dict[str, Any]],
        bundles: Sequence[Dict[str, Any]],
        comparison: Optional[Dict[str, Any]] = None,
        comparability: Optional[Dict[str, Any]] = None,
        quality: Optional[Dict[str, Any]] = None,
        positions: Optional[Dict[str, Any]] = None,
        analysis: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """
    One coach answer, always. The model may write it; the measurements always can.

    `players` and `bundles` are already resolved by the caller - the coach never chooses
    between ambiguous candidates, because that is a decision for a person.
    """
    from streamlit_app.services.ai_coach import capabilities as CAPS
    classification = CAPS.classify(question)
    result: Dict[str, Any] = {
        "service_version": SERVICE_VERSION,
        "question": question,
        "mode": classification["mode"],
        "model": model_state(),
    }

    if not classification.get("reaches_model"):
        result.update({
            "status": "REFUSED",
            "response": {
                "summary": classification.get(
                    "refusal", "This question cannot be answered from the available "
                               "measurements."),
                "key_observations": [], "comparison_explanation": None,
                "limitations": LIM.collect(bundles, comparability, quality, analysis),
                "coaching_note": LIM.NOT_ABILITY,
                "source": RESP.SOURCE_FALLBACK, "model_used": False,
                "text": classification.get("refusal", ""),
            },
            "validation": None,
            "refused_reason": classification.get("reason"),
        })
        return result

    context = CTX.build(question, classification["mode"], players, bundles,
                        comparison, comparability, quality, positions, analysis)
    result["context"] = context
    result["context_audit"] = CTX.audit(context)

    if classification["mode"] == MODES.LIMITATIONS_COACH:
        response = RESP.deterministic(context)
        response["summary"] = LIM.validation_sentence(quality)
        response["text"] = response["summary"]
        result.update({"status": "OK", "response": response, "validation": None,
                       "why_deterministic": ("a reliability answer is assembled from the "
                                             "policy state, which is a fact rather than "
                                             "something to phrase.")})
        return result

    if classification["mode"] == MODES.PLAYER_COMPARISON_COACH:
        result.update({"status": "OK", "response": RESP.deterministic(context),
                       "validation": None,
                       "why_deterministic": ("a comparison is computed. The natural way "
                                             "to phrase one is to rank, so it is not "
                                             "generated.")})
        return result

    state = result["model"]
    if not state["ready"]:
        response = RESP.deterministic(context)
        result.update({"status": state["status"], "response": response,
                       "validation": None,
                       "why_deterministic": (f"{state['status']}: no model answer was "
                                             f"produced, and no fallback model is "
                                             f"permitted. The measurements are "
                                             f"unaffected.")})
        return result

    generation = _generate(context)
    result["generation"] = {k: v for k, v in generation.items() if k != "text"}
    if not generation["ok"]:
        result.update({"status": "GENERATION_FAILED",
                       "response": RESP.deterministic(context), "validation": None,
                       "why_deterministic": "generation did not complete."})
        return result

    validation = VALIDATOR.validate(generation["text"], context)
    result["validation"] = validation
    result["rejected_text"] = None if validation["ok"] else generation["text"][:600]

    if validation["ok"]:
        result.update({"status": "OK",
                       "response": RESP.structure(generation["text"], context,
                                                  RESP.SOURCE_MODEL)})
    else:
        # The reader gets the measurements, not an error about the model.
        result.update({"status": "VALIDATION_FAILED",
                       "response": RESP.deterministic(context),
                       "why_deterministic": ("the generated answer failed validation, so "
                                             "the deterministic report is shown "
                                             "instead.")})
    return result


# ============================================================ insight-first coaching
DATA_MODE = "DATA_MODE"
COACH_MODE = "AI_COACH_MODE"


UNRECOGNISED_NOTICE = (
    "This coach did not recognise that question, so the measurements below are a "
    "description of movement rather than an answer to what you asked.")
UNRECOGNISED_ALTERNATIVES = (
    "It can answer questions about measured movement distance, average and peak court "
    "speed, court coverage, and how reliable those measurements are. Counts of "
    "contacts, strokes and rallies for this video are on the Contact & Stroke page; "
    "this coach does not report them.")
NO_COMPARISON_NOTICE = (
    "That question asks for a comparison, but only one player is selected, so nothing "
    "was compared. What follows describes that one player. Choose a second player in "
    "'Compare with' and ask again to get a comparison.")


def coach(question: str,
          players: Sequence[Dict[str, Any]],
          bundles: Sequence[Dict[str, Any]],
          comparison: Optional[Dict[str, Any]] = None,
          comparability: Optional[Dict[str, Any]] = None,
          quality: Optional[Dict[str, Any]] = None,
          positions: Optional[Dict[str, Any]] = None,
          all_bundles: Optional[Sequence[Dict[str, Any]]] = None,
          analysis: Optional[Dict[str, Any]] = None,
          ui_mode: str = COACH_MODE,
          events_result: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """
    The insight-first coach, with one guarantee added on top of the answer itself:
    a question this service did not understand is never presented as understood.

    `classify` falls through to MOVEMENT_COACH for anything no rule matches and records
    `defaulted: True` to say so. Nothing read that flag, so "How many smashes were hit?"
    came back as "Player 1 recorded 37.84 m of measured movement distance" - a true
    sentence, answering a question nobody asked, with no sign that the question had been
    understood as something else. The reader has no way to tell that apart from an
    answer. The mode is left alone (suggested questions must keep routing to a real
    mode); what changes is that the reply says so first.
    """
    result = _answer(question, players, bundles, comparison, comparability, quality,
                     positions, all_bundles, analysis, ui_mode, events_result)
    unrecognised = result.pop("question_not_recognised", False)
    uncompared = result.pop("comparison_not_made", False)

    notice: list = []
    if unrecognised:
        notice = [UNRECOGNISED_NOTICE, UNRECOGNISED_ALTERNATIVES]
    elif uncompared:
        notice = [NO_COMPARISON_NOTICE]
    if notice:
        response = result.get("response") or {}
        response["sentences"] = notice + list(response.get("sentences") or [])
        response["text"] = " ".join(notice + [str(response.get("text") or "")]).strip()
        result["response"] = response

    result["question_understood"] = not unrecognised
    result["comparison_made"] = not uncompared
    return result


def _answer(question: str,
            players: Sequence[Dict[str, Any]],
            bundles: Sequence[Dict[str, Any]],
            comparison: Optional[Dict[str, Any]] = None,
            comparability: Optional[Dict[str, Any]] = None,
            quality: Optional[Dict[str, Any]] = None,
            positions: Optional[Dict[str, Any]] = None,
            all_bundles: Optional[Sequence[Dict[str, Any]]] = None,
            analysis: Optional[Dict[str, Any]] = None,
            ui_mode: str = COACH_MODE,
            events_result: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """
    The insight-first coach: facts computed, then optionally rephrased.

    The facts are the answer. The model is a language layer over them, and every path -
    model absent, mismatched, failed, or rejected - still returns those facts. There is
    no branch that leaves the reader with an error.
    """
    from streamlit_app.services.ai_coach import chart_context as CHART
    from streamlit_app.services.ai_coach import coach_fallback as FALLBACK
    from streamlit_app.services.ai_coach import insight_engine as ENGINE
    from streamlit_app.services.ai_coach import response_validator as RV
    from streamlit_app.services.ai_coach import capabilities as CAPS

    classification = CAPS.classify(question)
    labels = [p.get("label") or p.get("track_id") for p in players or []]
    state = model_state()

    result: Dict[str, Any] = {
        "service_version": SERVICE_VERSION,
        "question": question,
        "mode": classification["mode"],
        "ui_mode": ui_mode,
        "model": state,
        # Set once, here, so it is true on every one of the six return paths below
        # rather than on whichever ones a later edit remembers.
        "question_not_recognised": bool(classification.get("defaulted")),
        # A comparison question with nothing to compare against. `insight_engine.build`
        # tests `mode == PLAYER_COMPARISON_COACH and comparison`, so an absent second
        # player drops silently into the single-player branch: "Who moved further?"
        # answers with one player's distance and never says that nothing was compared.
        "comparison_not_made": bool(
            classification["mode"] == MODES.PLAYER_COMPARISON_COACH
            and not comparison),
    }

    if not classification.get("reaches_model"):
        # A refusal still offers what the system CAN do, so the user is not left guessing.
        alternatives = ("I can compare measured movement distance, average speed, or "
                        "court coverage instead.")
        text = (classification.get("refusal", "") + " " + alternatives).strip()
        result.update({
            "status": "REFUSED",
            "insights": None,
            "response": {"text": text, "sentences": [text],
                         "source": FALLBACK.SOURCE_DETERMINISTIC,
                         "source_label": "📊 Deterministic Analytics Report",
                         "model_used": False, "reason": "REFUSED",
                         "reason_text": classification.get("reason"),
                         "metrics_used": [], "unavailable": []},
            "chart_action": None,
            "validation": None,
        })
        return result

    if classification["mode"] == MODES.MATCH_EVENTS_COACH:
        # Deterministic, like a comparison and for the same reason: these are counts.
        # A rewrite that changes "9 contacts" to "around ten" is not a rephrasing, and
        # the numbers must be the ones Contact & Stroke, Performance and Reports show.
        from streamlit_app.services.ai_coach import event_facts as EVENTS
        insights = EVENTS.build(question, events_result)
        result["insights"] = insights
        result["chart_action"] = None
        result.update({
            "status": "OK" if EVENTS.available(events_result) else "NO_EVENTS",
            "response": FALLBACK.build(insights, "MODE_IS_DETERMINISTIC"),
            "validation": None,
        })
        return result

    insights = ENGINE.build(classification["mode"], players, bundles, comparison,
                            comparability,
                            (quality or {}).get("mode") or (quality or {}).get(
                                "policy_status"),
                            positions, all_bundles)
    result["insights"] = insights
    result["chart_action"] = CHART.from_answer(classification["mode"], labels,
                                               insights["metrics_used"])

    if ui_mode == DATA_MODE:
        result.update({"status": "OK",
                       "response": FALLBACK.build(insights, "DATA_MODE"),
                       "validation": None})
        return result

    if classification["mode"] in DETERMINISTIC_MODES:
        result.update({"status": "OK",
                       "response": FALLBACK.build(insights,
                                                  "MODE_IS_DETERMINISTIC"),
                       "validation": None})
        return result

    if not state["ready"]:
        result.update({"status": state["status"],
                       "response": FALLBACK.build(insights, state["status"]),
                       "validation": None})
        return result

    from streamlit_app.services.ai_coach import coach_prompt as PROMPT
    generation = _generate_rewrite(PROMPT.build_rewrite(insights))
    result["generation"] = {k: v for k, v in generation.items() if k != "text"}
    if not generation["ok"]:
        result.update({"status": "GENERATION_FAILED",
                       "response": FALLBACK.build(insights, "GENERATION_FAILED"),
                       "validation": None})
        return result

    validation = RV.validate_rewrite(generation["text"], insights, labels)
    result["validation"] = validation
    result["rejected_text"] = None if validation["ok"] else generation["text"][:600]

    if validation["ok"]:
        result.update({"status": "OK",
                       "response": FALLBACK.from_model(generation["text"], insights)})
    else:
        result.update({"status": "VALIDATION_FAILED",
                       "response": FALLBACK.build(insights, "VALIDATION_FAILED")})
    return result


def _generate_rewrite(prompt: str) -> Dict[str, Any]:
    """One rewrite attempt. Deterministic settings, no retry."""
    from streamlit_app.services import llm_service as LS
    started = time.time()
    try:
        generator = LS._ollama_generator({"generation": {
            "max_new_tokens": 260, "temperature": 0.0, "top_p": 1.0,
            "repetition_penalty": 1.0, "seed": 0, "timeout_seconds": 300.0}})
        text, _telemetry = generator.generate(prompt)
        return {"ok": True, "text": text, "seconds": round(time.time() - started, 2),
                "prompt_characters": len(prompt)}
    except Exception as exc:                                              # noqa: BLE001
        return {"ok": False, "text": None, "error": type(exc).__name__,
                "seconds": round(time.time() - started, 2)}
