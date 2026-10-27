"""
The Laya adapter: a structured decision layer over evidence JSON.

STATE OF THIS INTEGRATION
    Laya IS NOT PRESENT IN THIS REPOSITORY. A repository-wide search found the string only
    inside the words "displayable" and "playable"; there is no module, no installed package,
    no endpoint, no credential and no configuration. So this adapter is written against a
    declared contract and reports NOT_CONFIGURED until one is supplied. Every failure path -
    unavailable, timeout, malformed, invalid class, generic serve, no decision - is
    implemented and tested, because those are the paths production will actually take.

    What is deliberately NOT done: inventing a request shape, an endpoint or a response
    format and presenting it as Laya's. `call()` refuses rather than guessing.

WHAT LAYA RECEIVES
    Structured evidence JSON only. Never a video, never a frame, never a pixel. It is a
    second opinion on measurements the deterministic engine already made.

WHAT LAYA CANNOT DO
    Introduce a class. Its reply is validated against the frozen nine and rejected
    otherwise - including the specific case of it returning a generic "serve", which is the
    most likely wrong answer a language model gives on this taxonomy.
"""
from __future__ import annotations

import json
import os
import sys
import time
from typing import Any, Callable, Dict, Optional

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.stroke_decision import features as F                           # noqa: E402
from src.stroke_decision import schema as S                             # noqa: E402

ADAPTER_VERSION = "laya_adapter/1"

# The evidence payload version. A Laya deployment must be told which one it is answering.
EVIDENCE_SCHEMA_VERSION = "stroke_evidence_v1"


class LayaDecisionEngine:
    """
    Builds the evidence payload, calls Laya if configured, and validates the reply.

    `transport` exists so the adapter is testable without a live Laya: a callable taking
    the payload dict and returning a raw reply. Production passes None, which is precisely
    why production currently reports NOT_CONFIGURED rather than silently doing nothing.
    """

    version = ADAPTER_VERSION

    def __init__(self, config: Optional[Dict[str, Any]] = None,
                 transport: Optional[Callable[[Dict[str, Any]], Any]] = None,
                 enabled: bool = True):
        self.config = config or S.rules_config()
        self.laya_cfg = self.config.get("laya") or {}
        self.transport = transport
        self.enabled = enabled
        self.taxonomy = S.taxonomy()

    # ------------------------------------------------------------------ the payload
    def build_evidence(self, feats: Dict[str, Any], rule_result: Dict[str, Any],
                       event: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """
        The structured JSON Laya answers on.

        Only MEASURED values appear as numbers. A feature that is missing is listed under
        `unavailable_evidence` by name - so Laya is told what it cannot see, rather than
        being handed a payload that looks complete.
        """
        event = event or {}
        nodes = feats.get("features") or {}

        def num(name):
            return F.value_of(feats, name)

        unavailable = sorted(n for n, node in nodes.items()
                             if node.get("state") not in (S.MEASURED, S.NOT_VALIDATED))

        return {
            "evidence_schema_version": EVIDENCE_SCHEMA_VERSION,
            "taxonomy_version": S.TAXONOMY_VERSION,
            "event_id": feats.get("event_id") or event.get("event_id"),
            "contact": {
                "frame": event.get("contact_frame"),
                "confidence": num("contact_confidence"),
                "confidence_is_not_calibrated": True,
            },
            "player": {
                "zone_normalised": num("player_zone_normalised"),
                "contact_height_m": num("contact_height_m"),
            },
            "racket": {"speed_mps": num("racket_speed_mps")},
            "shuttle": {
                "speed_post_mps": num("shuttle_speed_post_mps"),
                "speed_pre_mps": num("shuttle_speed_pre_mps"),
                "trajectory_angle_deg": num("shuttle_trajectory_angle_deg"),
                "vertical_velocity_mps": num("shuttle_vertical_velocity_mps"),
                "acceleration_mps2": num("shuttle_acceleration_mps2"),
                "landing_zone_normalised": num("landing_zone_normalised"),
            },
            "court": {"net_distance_m": num("net_distance_m")},
            "temporal": {
                "window_frames": 31,
                "window_complete": feats.get("temporal_window_complete"),
                "coverage_ratio": num("temporal_coverage_ratio"),
            },
            "serve_context": rule_result.get("serve_context"),
            "candidate_classes": list(self.taxonomy["classes"]),
            "rule_evidence": dict(rule_result.get("scores") or {}),
            "unavailable_evidence": unavailable,
            "feature_quality": feats.get("feature_quality"),
            "instructions": {
                "choose_one_of": list(self.taxonomy["classes"]),
                "or_abstain_with": ["UNCERTAIN", "INSUFFICIENT_EVIDENCE"],
                "never_return": ["serve", "generic_serve", "block", "push", "press",
                                 "net_kill", "forehand", "backhand", "other"],
                "serve_rule": ("if the event is a serve you must name exactly one of "
                               "high_serve, flick_serve or low_serve. A bare 'serve' is "
                               "rejected."),
                "required_reply_shape": {"decision": "<class or abstention>",
                                         "confidence": "<0-1>",
                                         "reason": "<short text>",
                                         "alternatives": ["<class>", "..."]},
            },
        }

    # ------------------------------------------------------------------ the call
    def call(self, feats: Dict[str, Any], rule_result: Dict[str, Any],
             event: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """
        Ask Laya. Never raises, never blocks past the configured timeout, never crashes the
        video pipeline. Returns a typed outcome whose status says exactly what happened.
        """
        started = time.perf_counter()
        payload = self.build_evidence(feats, rule_result, event)

        if not self.enabled:
            return self._out(S.LAYA_DISABLED, payload, started,
                             "the Laya layer is disabled for this run")
        if self.transport is None:
            configured = (self.laya_cfg.get("endpoint") or self.laya_cfg.get("model"))
            return self._out(
                S.LAYA_NOT_CONFIGURED, payload, started,
                "no Laya transport is available. config/stroke_decision_rules.json records "
                "laya.status=%s and endpoint=%r. Nothing was called and no decision is "
                "reported." % (self.laya_cfg.get("status"), configured))

        timeout = float((self.laya_cfg.get("timeout_seconds") or {}).get("value") or 8.0)
        try:
            reply = self._with_timeout(self.transport, payload, timeout)
        except TimeoutError:
            return self._out(S.LAYA_TIMEOUT, payload, started,
                             "Laya did not answer within %.1fs" % timeout)
        except (KeyboardInterrupt, SystemExit):
            # These two must propagate. A Ctrl-C or an interpreter shutdown is the operator
            # stopping the run, not a Laya failure, and swallowing them would make the
            # pipeline unstoppable.
            raise
        except BaseException as exc:                                   # noqa: BLE001
            # Deliberately BaseException rather than Exception. A transport may be a C
            # extension or a generated client that raises outside the Exception hierarchy,
            # and section 10 requires that the video pipeline never dies because Laya
            # misbehaved. Anything that is not an operator interrupt becomes UNAVAILABLE.
            return self._out(S.LAYA_UNAVAILABLE, payload, started,
                             "transport raised %s: %s" % (type(exc).__name__, exc))
        return self._parse(reply, payload, started)

    def _with_timeout(self, fn, payload, timeout):
        """
        Enforce the timeout in-thread. A worker thread is used so a hung transport cannot
        hold the video pipeline: the call is abandoned and TimeoutError raised.
        """
        import threading
        box: Dict[str, Any] = {}

        def run():
            try:
                box["value"] = fn(payload)
            except BaseException as exc:                                # noqa: BLE001
                box["error"] = exc

        thread = threading.Thread(target=run, daemon=True)
        thread.start()
        thread.join(timeout)
        if thread.is_alive():
            raise TimeoutError("laya transport exceeded %.3fs" % timeout)
        if "error" in box:
            raise box["error"]
        return box.get("value")

    # ------------------------------------------------------------------ the reply
    def _parse(self, reply, payload, started) -> Dict[str, Any]:
        """
        Validate the reply against the frozen taxonomy.

        A free-form reply is never trusted. The specific rejections are worth naming: a
        generic "serve" is the most likely wrong answer on this taxonomy, and an
        out-of-taxonomy class is refused rather than mapped to its nearest neighbour.
        """
        if reply is None:
            return self._out(S.LAYA_NO_DECISION, payload, started,
                             "Laya returned nothing")
        if isinstance(reply, (bytes, str)):
            text = reply.decode("utf-8", "replace") if isinstance(reply, bytes) else reply
            try:
                reply = json.loads(text)
            except ValueError:
                return self._out(S.LAYA_MALFORMED, payload, started,
                                 "reply was not JSON: %s" % text[:160])
        if not isinstance(reply, dict):
            return self._out(S.LAYA_MALFORMED, payload, started,
                             "reply was %s, not an object" % type(reply).__name__)

        decision = reply.get("decision")
        if decision is None or (isinstance(decision, str) and not decision.strip()):
            return self._out(S.LAYA_NO_DECISION, payload, started,
                             "reply carried no decision field")
        if not isinstance(decision, str):
            return self._out(S.LAYA_MALFORMED, payload, started,
                             "decision was %s, not a string" % type(decision).__name__)
        decision = decision.strip()

        abstentions = {"UNCERTAIN", "INSUFFICIENT_EVIDENCE", "AMBIGUOUS"}
        if decision.upper() in abstentions:
            return self._out(S.LAYA_OK, payload, started,
                             "Laya abstained with %s" % decision.upper(),
                             decision=None, abstention=decision.upper(),
                             confidence=self._conf(reply),
                             reason=str(reply.get("reason") or "")[:400],
                             alternatives=self._alts(reply), raw=reply)

        if decision in S.FORBIDDEN_LABELS or decision.lower() in S.FORBIDDEN_LABELS:
            return self._out(
                S.LAYA_INVALID_CLASS, payload, started,
                "Laya returned %r, which may never be a production class. It is NOT mapped "
                "to a neighbour; the reply is rejected." % decision, raw=reply)
        if decision not in self.taxonomy["classes"]:
            return self._out(
                S.LAYA_INVALID_CLASS, payload, started,
                "Laya returned %r, which is not one of the nine canonical classes"
                % decision, raw=reply)

        return self._out(S.LAYA_OK, payload, started, "Laya decided %s" % decision,
                         decision=decision, confidence=self._conf(reply),
                         reason=str(reply.get("reason") or "")[:400],
                         alternatives=self._alts(reply), raw=reply)

    def _conf(self, reply) -> Optional[float]:
        c = reply.get("confidence")
        try:
            c = float(c)
        except (TypeError, ValueError):
            return None
        return c if 0.0 <= c <= 1.0 else None

    def _alts(self, reply):
        alts = reply.get("alternatives")
        if not isinstance(alts, (list, tuple)):
            return []
        return [a for a in alts if isinstance(a, str) and a in self.taxonomy["classes"]]

    def _out(self, status, payload, started, note, decision=None, confidence=None,
             reason="", alternatives=(), abstention=None, raw=None) -> Dict[str, Any]:
        return {
            "adapter_version": ADAPTER_VERSION,
            "laya_status": status,
            "laya_decision": decision,
            "laya_confidence": confidence,
            "laya_abstention": abstention,
            "laya_reason": reason,
            "laya_alternatives": list(alternatives),
            "laya_model": self.laya_cfg.get("model"),
            "laya_model_version": self.laya_cfg.get("model_version"),
            "note": note,
            "latency_ms": round((time.perf_counter() - started) * 1000.0, 3),
            # recorded for replay; §18 requires input, output, model, version, timestamp
            "request_payload": payload,
            "raw_reply": raw,
            "requested_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        }
