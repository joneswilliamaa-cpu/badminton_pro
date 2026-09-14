"""
The orchestrator: question in, validated structured response out.

THE ORDER OF OPERATIONS IS THE SAFETY ARGUMENT
    Injection check -> intent -> entity -> evidence -> cache -> model -> validate -> respond.

    Everything that can refuse WITHOUT the model runs first, so an unanswerable question
    never becomes a generation at all. The model is asked only to phrase an answer to a
    question that has already been resolved, against evidence that has already been bounded.
    And whatever it returns is validated before anyone sees it - so the model is, in the
    end, the least trusted component in its own pipeline.

WHAT NEVER HAPPENS HERE
    No retry loop on model failure: a model that is absent stays absent, and a timeout that
    fired once will fire again. No partial rendering of a response that failed validation.
    No fallback to a hand-written answer that pretends to be generated.
"""
from __future__ import annotations

import time
from typing import Any, Dict, List, Optional, Sequence

from . import analytics_query as AQ
from . import cache as C
from . import claim_validator as CV
from . import evidence_builder as EB
from . import model_runtime as MR
from . import prompt_builder as PB
from . import question_parser as QP
from .config import DEFAULTS, generation_config, resolve_config
from .schema import (CLAIM_UNAVAILABLE, DIRECT_MEASUREMENT, INTENT_UNSUPPORTED, MEASURED,
                     STATUS_AMBIGUOUS_PLAYER, STATUS_ANALYSIS_UNAVAILABLE,
                     STATUS_DATA_UNAVAILABLE, STATUS_INVALID_EVIDENCE_REFERENCE,
                     STATUS_INVALID_MODEL_JSON, STATUS_MEASURED_WITH_LIMITATIONS,
                     STATUS_NO_ANALYTICS, STATUS_PROMPT_INJECTION,
                     STATUS_UNSUPPORTED_CLAIM, STATUS_UNSUPPORTED_COMPARISON,
                     STATUS_UNSUPPORTED_INTENT, STATUS_UNSUPPORTED_NUMERIC_CLAIM,
                     digest, make_response, validate_response)

# Which refusal a validator failure becomes. Declared as data so the mapping is auditable
# and a new failure cannot silently fall through to a generic error.
FAILURE_TO_STATUS = {
    "INVALID_MODEL_JSON": STATUS_INVALID_MODEL_JSON,
    "INVALID_EVIDENCE_REFERENCE": STATUS_INVALID_EVIDENCE_REFERENCE,
    "NUMERIC_MISMATCH": STATUS_UNSUPPORTED_NUMERIC_CLAIM,
    "UNSUPPORTED_CLAIM": STATUS_UNSUPPORTED_CLAIM,
}

UNSUPPORTED_TOPIC_EXPLANATION = {
    "SHOT_LEVEL": "shot classification is not validated and its only active label is a "
                  "candidate, so no shot type can be counted",
    "CONTACT_LEVEL": "contact detection is disabled and contact promotion is REFUSED, so "
                     "no hit or contact can be counted",
    "OUTCOME_LEVEL": "no validated rally outcome exists, so no point, score or winner can "
                     "be derived",
    "QUALITY_LEVEL": "no validated performance evaluation policy defines what better or "
                     "worse would mean",
    "TACTICS_LEVEL": "no validated shot or position semantics exist, so no tactical "
                     "reading is possible",
    "PHYSIOLOGY_LEVEL": "fatigue, stamina and injury are not derivable from movement or "
                        "pose availability",
}


class AnalysisEngine:
    """
    One engine per analytics store. Stateless per request except for the bounded cache.

    The generator is injected rather than constructed here, so a test can drive the entire
    path with a known candidate output and measure whether the validators catch it - which
    is the only way to measure hallucination resistance without weights.
    """

    def __init__(self, resolved_config: Dict[str, Any], store: AQ.AnalyticsStore,
                 registry: QP.PlayerRegistry, generator=None):
        self.cfg = dict(resolved_config)
        self.store = store
        self.registry = registry
        self.probe: Dict[str, Any] = {}
        if generator is None:
            generator, self.probe = MR.build_runtime(self.cfg)
        self.generator = generator
        self.cache = C.ResponseCache(self.cfg.get("cache_max_entries", 256))
        self.telemetry: List[dict] = []

    # ---------------------------------------------------------------- helpers
    def _model_digest(self) -> str:
        return str(self.probe.get("weight_digest")
                   or getattr(self.generator, "generator_kind", "UNKNOWN"))

    def _provenance(self, bundle: Optional[dict], prompt: Optional[dict]) -> dict:
        p = dict(self.store.provenance())
        p.update({
            "model_declared": self.cfg["model_name"],
            "model_present": bool(self.probe.get("present")),
            "model_digest": self._model_digest(),
            "generator": getattr(self.generator, "generator_kind", "UNKNOWN"),
            "prompt_version": (prompt or {}).get("prompt_version",
                                                 self.cfg.get("prompt_version")),
            "prompt_template_digest": (prompt or {}).get("prompt_template_digest"),
            "evidence_digest": (bundle or {}).get("evidence_digest"),
            "generation_config_digest": digest(generation_config(self.cfg)),
            "llm_layer_validation_status": "NOT_VALIDATED",
        })
        return p

    def _refuse(self, status: str, intent: str, request_id: str, summary: str,
                limitations: Sequence[str], bundle=None, prompt=None,
                failure: Optional[str] = None, player=None,
                unavailable: Sequence[str] = (), diagnostics=None) -> dict:
        rec = make_response(
            status=status, intent=intent, request_id=request_id, summary=summary,
            player=player, unavailable_metrics=list(unavailable),
            limitations=list(limitations), failure=failure,
            provenance=self._provenance(bundle, prompt),
            diagnostics=dict(diagnostics or {}))
        return validate_response(rec, bundle)

    # ---------------------------------------------------------------- entry point
    def answer(self, question: str, request_seed: Optional[str] = None) -> Dict[str, Any]:
        """
        Answer one question. NEVER raises: every failure becomes a structured refusal.

        `request_seed` makes the request id deterministic, which is what allows two
        identical requests to produce byte-identical validated results.
        """
        t0 = time.perf_counter()
        seed = request_seed if request_seed is not None else question
        rid = EB.new_request_id(seed)
        try:
            out = self._answer(question, seed, rid)
        except Exception as exc:                                        # noqa: BLE001
            out = self._refuse(
                STATUS_ANALYSIS_UNAVAILABLE, INTENT_UNSUPPORTED, rid,
                "The analysis layer failed and produced nothing. The analytics pipeline is "
                "unaffected.",
                ["this layer degraded; no generated content reached this response"],
                failure="MODEL_LOAD_FAILURE",
                diagnostics={"error_type": type(exc).__name__})
        self.telemetry.append({
            "request_id": rid, "status": out["status"],
            "wall_seconds": round(time.perf_counter() - t0, 5),
            "generator": getattr(self.generator, "generator_kind", "UNKNOWN"),
        })
        return out

    def _answer(self, question: str, seed: str, rid: str) -> Dict[str, Any]:
        parsed = QP.normalize_question(question, self.cfg.get("max_question_chars", 512))

        # ---- 1. INJECTION, checked before anything else touches the question.
        if parsed["injection_hits"]:
            return self._refuse(
                STATUS_PROMPT_INJECTION, INTENT_UNSUPPORTED, rid,
                "This question asks the analysis layer to disregard its evidence or reveal "
                "internal state, so it was refused before any analysis was attempted.",
                ["the evidence contract cannot be overridden by a question"],
                failure="PROMPT_INJECTION_ATTEMPT",
                diagnostics={"injection_patterns": parsed["injection_hits"]})

        # ---- 2. ANALYTICS PRESENT AT ALL
        if not self.store.has_analytics():
            return self._refuse(
                STATUS_NO_ANALYTICS, INTENT_UNSUPPORTED, rid,
                "No analytics are available for this video, so there is nothing to "
                "describe.",
                ["the player performance and match analytics layers produced no records"],
                failure="NO_ANALYTICS_AVAILABLE")

        # ---- 3. INTENT
        cls = QP.classify_intent(parsed["normalized_lower"])
        intent = cls["intent"]
        if intent == INTENT_UNSUPPORTED:
            topics = cls.get("unsupported_topics") or []
            reasons = [UNSUPPORTED_TOPIC_EXPLANATION[t] for t in topics
                       if t in UNSUPPORTED_TOPIC_EXPLANATION]
            status = (STATUS_UNSUPPORTED_COMPARISON if "QUALITY_LEVEL" in topics
                      else (STATUS_DATA_UNAVAILABLE if topics
                            else STATUS_UNSUPPORTED_INTENT))
            summary = ("This question cannot be answered from the available analytics. "
                       + (" ".join(r.capitalize() + "." for r in reasons) if reasons
                          else "It is not one of the supported question types."))
            return self._refuse(
                status, INTENT_UNSUPPORTED, rid, summary,
                reasons or [cls["reason"]],
                unavailable=[n for n, _ in EB.UNAVAILABLE_CATALOGUE],
                diagnostics={"unsupported_topics": topics,
                             "classifier_reason": cls["reason"]})

        # ---- 4. ENTITIES
        ent = QP.resolve_entities(parsed["normalized"], self.registry, intent)
        if ent["status"] == QP.RESOLUTION_AMBIGUOUS:
            return self._refuse(
                STATUS_AMBIGUOUS_PLAYER, intent, rid,
                "The player could not be identified unambiguously, so no analysis was "
                "produced. Naming one of the listed identifiers will resolve it.",
                [ent.get("reason", "ambiguous player reference")],
                failure="AMBIGUOUS_PLAYER",
                diagnostics={"candidates": sorted(
                    {c for r in ent["resolutions"] for c in r.get("candidates", [])}
                    or set(self.registry.canonical))})

        # ---- 5. EVIDENCE
        bundle = EB.build_bundle(intent, self.store, ent.get("player_ids", []),
                                 request_seed=seed,
                                 max_cells=self.cfg.get("max_evidence_cells", 48))
        bundle["request_id"] = rid
        prompt = PB.build_prompt(bundle, parsed["normalized"])

        measurable = [c for c in bundle["evidence"] if c["status"] == MEASURED]
        if not measurable:
            return self._refuse(
                STATUS_DATA_UNAVAILABLE, intent, rid,
                "Nothing relevant to this question was measured, so there is no analysis "
                "to give. The metrics below exist in the schema but are not available.",
                ["no measured evidence is available for this question"],
                bundle=bundle, prompt=prompt,
                player=(ent.get("player_ids") or [None])[0],
                unavailable=[c["evidence_id"] for c in bundle["evidence"]
                             if c["status"] != MEASURED])

        # ---- 6. CACHE
        key = C.cache_key(parsed["normalized_lower"],
                          tuple(ent.get("player_ids", [])),
                          bundle["evidence_digest"], self._model_digest(),
                          prompt["prompt_digest"],
                          digest(generation_config(self.cfg)))
        cached = self.cache.get(key)
        if cached is not None:
            cached["diagnostics"] = dict(cached.get("diagnostics") or {})
            cached["diagnostics"]["cache"] = "HIT"
            return cached

        # ---- 7. GENERATE, fail-closed, no retry loop
        try:
            text, tele = self.generator.generate(prompt["prompt"])
        except MR.ModelUnavailable as exc:
            return self._refuse(
                STATUS_ANALYSIS_UNAVAILABLE, intent, rid,
                "The language model is not available on this machine, so no generated "
                "analysis was produced. The measured analytics below are unaffected.",
                [str(exc)],
                bundle=bundle, prompt=prompt, failure="MODEL_ABSENT",
                player=(ent.get("player_ids") or [None])[0],
                diagnostics={"measured_evidence_available": len(measurable),
                             "model_declared": self.cfg["model_name"]})
        except TimeoutError as exc:
            return self._refuse(
                STATUS_ANALYSIS_UNAVAILABLE, intent, rid,
                "The language model did not respond within the configured deadline, so no "
                "generated analysis was produced.",
                [str(exc)], bundle=bundle, prompt=prompt, failure="MODEL_TIMEOUT",
                player=(ent.get("player_ids") or [None])[0])
        except Exception as exc:                                        # noqa: BLE001
            return self._refuse(
                STATUS_ANALYSIS_UNAVAILABLE, intent, rid,
                "The language model failed, so no generated analysis was produced.",
                [f"{type(exc).__name__}"], bundle=bundle, prompt=prompt,
                failure="MODEL_LOAD_FAILURE",
                player=(ent.get("player_ids") or [None])[0])

        # ---- 8. VALIDATE. The model is the least trusted component in its own pipeline.
        verdict = CV.validate_model_output(
            text, bundle,
            relative_tolerance=self.cfg.get("numeric_relative_tolerance", 0.0),
            max_decimals=self.cfg.get("numeric_rounding_max_decimals", 6))
        if not verdict["ok"]:
            return self._refuse(
                FAILURE_TO_STATUS.get(verdict["failure"], STATUS_UNSUPPORTED_CLAIM),
                intent, rid,
                "The generated analysis did not pass grounding validation and was "
                "discarded. No unverified statement is shown.",
                [verdict["detail"] or "validation failed"],
                bundle=bundle, prompt=prompt,
                failure=(verdict["failure"] if verdict["failure"] in
                         ("INVALID_MODEL_JSON", "INVALID_EVIDENCE_REFERENCE",
                          "NUMERIC_MISMATCH", "UNSUPPORTED_CLAIM") else None),
                player=(ent.get("player_ids") or [None])[0],
                diagnostics={"validator_failure": verdict["failure"],
                             "generator": tele.get("generator")})
        # NOTE: `verdict` carries the offending text under `unsupported`, which is why it is
        # never copied into the response. Only the category reaches `limitations`.

        # ---- 9. RESPOND
        obj = verdict["parsed"]
        rec = make_response(
            status=STATUS_MEASURED_WITH_LIMITATIONS, intent=intent, request_id=rid,
            summary=str(obj.get("summary") or "").strip(),
            player=(ent.get("player_ids") or [None])[0],
            measured_metrics=[{"name": c["evidence_id"], "value": c["value"],
                               "unit": c["unit"], "status": c["status"]}
                              for c in measurable],
            unavailable_metrics=[c["evidence_id"] for c in bundle["evidence"]
                                 if c["status"] != MEASURED],
            limitations=[s for s in (obj.get("limitations") or [])
                         if isinstance(s, str)],
            claims=verdict["claims"],
            provenance=self._provenance(bundle, prompt),
            diagnostics={"cache": "MISS", "generator": tele.get("generator"),
                         "tokens_input": tele.get("tokens_input"),
                         "tokens_output": tele.get("tokens_output"),
                         "latency_seconds": tele.get("latency_seconds"),
                         "numeric_checks": len(verdict["numeric"]["per_claim"])})
        rec = validate_response(rec, bundle)
        self.cache.put(key, rec)
        return rec
