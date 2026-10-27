"""
Training-free badminton stroke decision engine, 9-class production taxonomy.

DETERMINISTIC FIRST. The rule engine decides from measured geometry and kinematics against
configured thresholds. Laya, when configured, is a second opinion on structured evidence -
never the perception layer, and never the sole decider.

No module here trains anything, and none loads a stroke classifier checkpoint.
"""
from __future__ import annotations

ENGINE_VERSION = "stroke_decision_engine/1"
TAXONOMY_VERSION = "production_9_class_v1"
RULE_ENGINE_VERSION = "stroke_rules_v1"
DECISION_SCHEMA_VERSION = "stroke_decision_v1"
