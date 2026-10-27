"""
Stroke-data approval and training-readiness pipeline.

WHAT THIS PACKAGE IS FOR
    Turning external stroke annotations into training rows is a sequence of decisions,
    most of which belong to a human. This package performs the parts that are
    computations - duplicate detection, leakage analysis, split feasibility, feature
    completeness - and refuses the parts that are judgements.

THE DESIGN RULE
    Fail closed. Every gate defaults to false and only a positive, persisted piece of
    evidence opens it. A gate that cannot be opened by any input would be a bug of the
    same shape as one that opens by accident, so `gates.evaluate` takes injectable state
    and the tests drive it BOTH ways.

MODULES
    canonical   numeric canonicalisation and content keys
    duplicates  duplicate groups, and the rule that copies never split across partitions
    leakage     player/match overlap, connected components, and split feasibility
    features    the annotation / video / feature-vector / trainable distinction
    gates       the ten approval gates, fail-closed
    artifacts   atomic writes with provenance
    pipeline    the CLI, non-zero exit when a required gate is false
"""
PIPELINE_VERSION = "stroke_governance/1"
