"""
The insight engine: measurements to a complete, correct answer, with no model involved.

THIS IS THE ANSWER. THE MODEL ONLY REPHRASES IT.
    Every fact is generated here first. The language layer receives finished sentences and
    is asked to join them readably - it is not asked to compose, choose, or conclude.

    That inverts the previous failure mode. When the model composed an answer it reached
    for evaluative language and was refused, and the reader saw an error. When it only
    rewrites correct sentences, the worst case is a rewrite that fails validation and the
    original facts are shown instead - which were already a good answer.
"""
from __future__ import annotations

import os
import sys
from typing import Any, Dict, List, Optional, Sequence

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services.ai_coach import coaching_modes as MODES          # noqa: E402
from streamlit_app.services.ai_coach import insight_rules as RULES           # noqa: E402
from streamlit_app.services.ai_coach import insight_templates as T           # noqa: E402
from streamlit_app.services.ai_coach import metric_interpreter as MI         # noqa: E402

ENGINE_VERSION = "insight_engine/1"


def build(mode: str,
          players: Sequence[Dict[str, Any]],
          bundles: Sequence[Dict[str, Any]],
          comparison: Optional[Dict[str, Any]] = None,
          comparability: Optional[Dict[str, Any]] = None,
          quality_status: Optional[str] = None,
          positions: Optional[Dict[str, Any]] = None,
          all_bundles: Optional[Sequence[Dict[str, Any]]] = None
          ) -> Dict[str, Any]:
    """
    The deterministic facts for one question, in the order they should be read.

    Returns the facts, the joined text, and the exact set of values that appear in them -
    the last is what the validator checks a rewrite against.
    """
    facts: List[Dict[str, Any]] = []
    labels = [p.get("label") or p.get("track_id") for p in players or []]

    if mode == MODES.PLAYER_COMPARISON_COACH and comparison:
        facts.extend(RULES.comparison_facts(comparison))

    elif mode == MODES.COURT_MOVEMENT_COACH:
        for index, label in enumerate(labels):
            bundle = (bundles or [None] * len(labels))[index] if index < len(bundles or []) \
                else None
            facts.extend(RULES.court_facts(label, (positions or {}).get(label), bundle))
        for label, bundle in zip(labels, bundles or []):
            facts.extend(RULES.player_facts(label, bundle,
                                            ("court_coverage", "movement_distance")))

    elif mode == MODES.LIMITATIONS_COACH:
        facts.extend(RULES.quality_facts(quality_status,
                                         (comparability or {}).get("status")))

    elif mode == MODES.DATA_EXPLANATION_COACH:
        if comparison:
            facts.extend(RULES.comparison_facts(comparison))
        facts.extend(RULES.quality_facts(quality_status,
                                         (comparability or {}).get("status")))

    elif mode == "MATCH_SUMMARY":
        facts.extend(RULES.match_facts(all_bundles or bundles))

    else:
        for label, bundle in zip(labels, bundles or []):
            facts.extend(RULES.player_facts(label, bundle))

    if mode != MODES.LIMITATIONS_COACH:
        facts.extend(RULES.quality_facts(quality_status,
                                         (comparability or {}).get("status")))

    # Closing note is a fact in its own right, appended last and never optional.
    facts.append({"text": T.CLOSING, "values": [], "kind": "CLOSING",
                  "card_key": None})

    values: List[str] = []
    for fact in facts:
        values.extend(fact["values"])

    return {
        "engine_version": ENGINE_VERSION,
        "source": "DETERMINISTIC_REPORT",
        "model_used": False,
        "mode": mode,
        "facts": facts,
        "text": " ".join(f["text"] for f in facts),
        "values": values,
        "metrics_used": sorted({f["card_key"] for f in facts if f.get("card_key")}),
        "unavailable": [f["card_key"] for f in facts
                        if f["kind"] in ("UNAVAILABLE", "COMPARISON_UNAVAILABLE",
                                         "COMPARISON_PARTIAL")],
    }


def insight_cards(bundle: Dict[str, Any],
                  card_keys: Optional[Sequence[str]] = None) -> List[Dict[str, Any]]:
    """Visual insight cards for one player: value, status, and what it does not show."""
    keys = list(card_keys or ("movement_distance", "average_speed", "court_coverage",
                              "tracking_duration", "visibility"))
    cells = bundle.get("cells") or {}
    return [MI.card(key, cells.get(key)) for key in keys]


def match_summary(bundles: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """The match-level insight summary, deterministic end to end."""
    return build("MATCH_SUMMARY", [], [], all_bundles=bundles)
