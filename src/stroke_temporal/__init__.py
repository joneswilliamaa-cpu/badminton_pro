"""
Production temporal stroke recognition, 9-class.

THE ORDER OF AUTHORITY
    perception -> temporal evidence -> TEMPORAL CLASSIFIER -> rule validation -> abstention

    The temporal classifier is primary. The deterministic rule engine in
    `src/stroke_decision/` is a VALIDATOR over its output, not a competitor to it. Laya is
    optional, comes after both, and is never required for stroke inference.

WHAT THIS PACKAGE ADDS, AND WHAT IT REUSES
    Reused unchanged: `src/stroke/model.py` (MLP/GRU/TCN backbones, n_classes and
    n_features already parameterised), `src/stroke/feature_builder.py` (104 features over a
    31-frame window with *_present masks), the perception pipeline, the contact detector.

    New here: the frozen 9-class production label space, modality grouping so a stream can
    be ablated, the dataset contract with rights and annotation gating, and the fusion that
    turns a model score plus rule evidence into a decision or an abstention.
"""
from __future__ import annotations

PACKAGE_VERSION = "stroke_temporal/1"
TAXONOMY_VERSION = "production_9_class_v1"
CLASSIFIER_VERSION = "temporal_stroke_classifier/1"
FUSION_POLICY_VERSION = "temporal_rule_fusion/1"
