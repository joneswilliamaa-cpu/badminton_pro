"""
PHASE 5A section 8 - the serve label mapping policy, enforced in code.

    from serve_label_policy import map_serve_label

WHAT MAPS DIRECTLY
    EXPLICIT_NAME          the label IS the production class ('High Serve', 'flick_serve', ...)
    DOCUMENTED_DEFINITION  the source's own published definition matches the production one;
                           the registry must carry the source's verbatim definition
    EVIDENCE_RULE          only when a named per-event field satisfies an existing project rule
                           (config/stroke_attribute_schema.json serve_evidence_rules)

WHAT NEVER DOES
    A generic serve ('Serve', 'service', '發球', an empty subtype) is a SERVE EVENT that goes to
    MANUAL_REVIEW. That holds even if config/serve_source_registry.json is edited to say
    otherwise: the registry is checked, and a generic label mapped to a production class raises
    PolicyViolation instead of being honoured.

    A label carrying two production subtypes at once is CONTRADICTORY -> REVIEW_REQUIRED.
    A label nobody has mapped is UNMAPPED -> REVIEW_REQUIRED. Nothing is guessed.
"""
from __future__ import annotations

import io
import json
import os
from typing import Any, Dict, Iterable, List, Optional, Sequence, Union

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REGISTRY = os.path.join(ROOT, "config", "serve_source_registry.json")
SCHEMA = os.path.join(ROOT, "config", "stroke_attribute_schema.json")

SERVE_CLASSES = ("high_serve", "flick_serve", "low_serve")
MANUAL_REVIEW = "MANUAL_REVIEW"
REVIEW_REQUIRED = "REVIEW_REQUIRED"

# Normalised with norm(): casefold, '_' and '-' become spaces, whitespace collapsed.
GENERIC_SERVE_NAMES = frozenset({"serve", "service", "發球", "发球", "unspecified serve", "(none)",
                                 ""})
EXPLICIT_NAMES = {"high serve": "high_serve", "flick serve": "flick_serve",
                  "low serve": "low_serve"}
DIRECT_BASES = frozenset({"EXPLICIT_NAME", "DOCUMENTED_DEFINITION", "EVIDENCE_RULE"})
LOW_SERVE_RULE = "LOW_SERVE_BY_LANDING_HEIGHT"


class PolicyViolation(ValueError):
    """The registry asks for a mapping section 8 forbids."""


def norm(label: Any) -> str:
    return " ".join(str(label if label is not None else "").casefold()
                    .replace("_", " ").replace("-", " ").split())


def load_registry(path: str = REGISTRY) -> dict:
    with io.open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _evidence_rules(path: str = SCHEMA) -> dict:
    with io.open(path, encoding="utf-8") as fh:
        return json.load(fh).get("serve_evidence_rules", {})


def _source(registry: dict, dataset: str) -> Optional[dict]:
    return next((s for s in registry.get("sources", []) if s.get("id") == dataset), None)


def _registry_mapping(registry: dict, dataset: str, label: str) -> Optional[dict]:
    src = _source(registry, dataset) or {}
    return next((m for m in src.get("label_mappings") or []
                 if norm(m.get("source_label")) == norm(label)), None)


def _parts(label: Union[str, Sequence[str], None]) -> List[str]:
    if label is None:
        return []
    if isinstance(label, (list, tuple, set, frozenset)):
        items = list(label)
    else:
        items = str(label).split("+")
    return sorted({norm(x) for x in items if norm(x)})


def validate_registry(registry: dict, rules: Optional[dict] = None) -> List[str]:
    """Every way the registry could smuggle a forbidden mapping, as a list of problems."""
    rules = _evidence_rules() if rules is None else rules
    problems = []
    for src in registry.get("sources", []):
        for m in src.get("label_mappings") or []:
            where = "%s:%s" % (src.get("id"), m.get("source_label"))
            result, basis = m.get("result"), m.get("basis")
            if norm(m.get("source_label")) in GENERIC_SERVE_NAMES and result in SERVE_CLASSES:
                problems.append("%s generic serve mapped to %s" % (where, result))
            if result in SERVE_CLASSES and basis not in DIRECT_BASES:
                problems.append("%s maps to %s on basis %s" % (where, result, basis))
            if basis == "DOCUMENTED_DEFINITION":
                defs = src.get("serve_definitions_verbatim") or {}
                if not any(norm(k) == norm(m.get("source_label")) for k in defs):
                    problems.append("%s DOCUMENTED_DEFINITION without the source's verbatim "
                                    "definition" % where)
            if basis == "EVIDENCE_RULE" and m.get("rule") not in rules:
                problems.append("%s EVIDENCE_RULE names unknown rule %r" % (where, m.get("rule")))
            if basis == "EXPLICIT_NAME" and EXPLICIT_NAMES.get(norm(m.get("source_label"))) \
                    != result:
                problems.append("%s EXPLICIT_NAME but the label does not name %s"
                                % (where, result))
    return problems


def _low_serve_evidence(evidence: Optional[dict]) -> bool:
    """LOW_SERVE_BY_LANDING_HEIGHT: landing_height (or S2 return_height) is 2 = met below net."""
    if not evidence:
        return False
    for field in ("landing_height", "return_height"):
        v = evidence.get(field)
        try:
            if v is not None and float(v) == 2.0:
                return True
        except (TypeError, ValueError):
            continue
    return False


def map_serve_label(dataset: str, label: Union[str, Sequence[str], None],
                    evidence: Optional[dict] = None,
                    registry: Optional[dict] = None) -> Dict[str, Any]:
    """
    One source label -> a production serve class, or a review state. Never a guess.

    `label` may be a single name, a '+'-joined multi-label or a list of subtypes.
    """
    registry = load_registry() if registry is None else registry
    parts = _parts(label)
    out = {"dataset": dataset, "source_label": label, "result": None, "basis": None}

    # --- a registry that asks for a forbidden mapping is refused, not honoured
    reg = _registry_mapping(registry, dataset, "+".join(parts) if parts else "(none)")
    if reg is not None:
        bad = validate_registry({"sources": [dict(_source(registry, dataset) or {},
                                                  label_mappings=[reg])]})
        if bad:
            raise PolicyViolation("; ".join(bad))

    if len(parts) > 1:
        named = {EXPLICIT_NAMES.get(p) for p in parts} - {None}
        out.update(result=REVIEW_REQUIRED, basis="CONTRADICTORY",
                   reason="one event carries %d subtypes %s" % (len(parts), parts))
        if not named:
            out["reason"] += " (none is a production class name)"
        return out

    name = parts[0] if parts else ""
    if name in GENERIC_SERVE_NAMES:
        out.update(result=MANUAL_REVIEW, basis="GENERIC",
                   reason="generic serve: a SERVE EVENT for manual review, never a subtype")
        return out
    if name in EXPLICIT_NAMES:
        out.update(result=EXPLICIT_NAMES[name], basis="EXPLICIT_NAME")
        return out

    if reg is None:
        out.update(result=REVIEW_REQUIRED, basis="UNMAPPED",
                   reason="no mapping is recorded for this label")
        return out

    basis = reg.get("basis")
    if basis == "EVIDENCE_RULE":
        if reg.get("rule") == LOW_SERVE_RULE and _low_serve_evidence(evidence):
            out.update(result="low_serve", basis=basis, rule=reg["rule"])
        else:
            out.update(result=REVIEW_REQUIRED, basis=basis, rule=reg.get("rule"),
                       reason="the rule's per-event evidence is absent or not satisfied")
        return out
    out.update(result=reg.get("result"), basis=basis, reason=reg.get("justification"))
    return out


def count_mappings(dataset: str, labels: Iterable[Any], registry: Optional[dict] = None
                   ) -> Dict[str, int]:
    """Tally map_serve_label results for a stream of labels (no per-event evidence)."""
    registry = load_registry() if registry is None else registry
    tally: Dict[str, int] = {}
    for lab in labels:
        r = map_serve_label(dataset, lab, registry=registry)["result"]
        tally[r] = tally.get(r, 0) + 1
    return tally
