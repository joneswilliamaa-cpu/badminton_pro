"""
Source-specific badminton stroke classification.

MODE A. `APPROVED_STROKE_LABEL_MAPPINGS.json` records 0 approved mappings of 12 and an
empty reviewer registry, so this package trains and serves ONE classifier PER SOURCE
TAXONOMY and never emits a unified label. Every prediction carries the
`source_dataset` whose vocabulary it was drawn from.

Modules
    labels            the three source label registries, verbatim, never merged
    court_frame       court quad -> normalised court coordinates, net line, side
    feature_builder   per-frame feature vector and the temporal window around a contact
    temporal_dataset  windows assembled from the annotation corpus, split by VIDEO
    model             MLP / GRU / TCN, all lightweight
    train             source-specific training
    evaluate          macro-F1-first metrics, confusion matrix, error taxonomy
    stroke_inference  runtime inference over live perception records
"""
from __future__ import annotations

PACKAGE_VERSION = "stroke/1"
CLASSIFICATION_MODE = "source_specific"
