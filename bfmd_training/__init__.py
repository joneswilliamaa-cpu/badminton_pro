"""
BFMD-only stroke-classification training pipeline.

WHAT THIS PACKAGE IS FOR
    Taking the BFMD corpus from raw annotations to a trained baseline classifier, in the
    order the decisions actually have to happen: audit, expert label review, taxonomy
    approval, feature validation, leakage analysis, split approval, then training.

    It performs every step that is a computation and refuses every step that is a
    judgement. The refusal is not a placeholder for missing code - it is the product.

FAIL CLOSED, AND SAY WHY
    `pipeline.run()` evaluates all fifteen readiness conditions and exits non-zero while
    any is unmet. It contains no training call at all: not a guarded one, not a dry-run
    one. Phase 9 is reached only from an all-green gate evaluation, and it has never been
    reached on this corpus.

    In particular this package will not create `artifacts/stroke_classifier/`. An empty
    `best_model/` directory is indistinguishable from a failed training run, and a reader
    who finds one will reasonably assume a model exists.

MODULES
    audit       Phase 1 - corpus audit, stable sample ids, quarantine with reasons
    review      Phase 2 - the expert review workflow and its five statuses
    taxonomy    Phases 3 and 4 - SERVE and DEFENCE taxonomy scaffolds and validation
    features    Phase 5 - the 19-feature schema and per-vector validation
    leakage     Phase 6 - seven levels of leakage analysis, pairwise
    splits      Phase 7 - deterministic grouped splitting, approved by nobody
    gates       Phase 8 - the readiness gates
    pipeline    the CLI; writes artifacts and sets the exit code
"""
PIPELINE_VERSION = "bfmd_training/1"
TAXONOMY_VERSION_REQUIRED = "serve_taxonomy/1"
FEATURE_SCHEMA_VERSION = "stroke_feature_schema/1"
