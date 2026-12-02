# Round 005: annotation quality protocol

For the project owner, future annotators and adjudicators, and the engineers who maintain the
annotation tools. Date: 2026-11-18. Task BADMINTON-PRODUCTION-READINESS-005, G3.

**No annotator, adjudicator or label exists for first-party footage.** No identity or approval
was created this round, and no model is trained. This is the protocol that applies once people
are named (decision 12) and footage is cleared (`ROUND005_REAL_FOOTAGE_GATE.md`).

The detail lives in:
- `docs/data_collection/ANNOTATION_GUIDELINES.md`;
- `ANNOTATION_ADJUDICATION_WORKFLOW.md`;
- `DATASET_SPLIT_POLICY.md`;
- the proposed contract `config/stroke_annotation_contract.proposed.json`.

This document fixes the controls around them.

## 1. People and qualification

| Role | Count | Permission (granted by the owner in `config/stroke_permission_ledger.jsonl`) | Qualification record |
| --- | --- | --- | --- |
| Annotator, pass 1 | 1 per clip | `STROKE_ANNOTATE_PASS_1` | name, playing or coaching level, training completed on the guideline version, date |
| Annotator, pass 2 | 1 per clip, a different person | `STROKE_ANNOTATE_PASS_2` | same |
| Adjudicator | 1, neither annotator | `STROKE_ADJUDICATE` | same, plus adjudication training |

Registry: `config/reviewer_registry.json`. It holds one domain-reviewer entry (the owner, scope
serve-subtype and external-validation annotation), and nobody holds an annotation or
adjudication permission.

Note for the owner: the registry's summary fields read `EMPTY` / "0 ACTIVE reviewers" although
that entry is ACTIVE. This inconsistency is recorded, not changed.

## 2. Independence

- Each annotator labels the clip without seeing the other's labels, the model's prediction, or
  any earlier label of the clip. The annotation app hides them until both have submitted.
- Annotators do not discuss clips in the same batch before submission.
- The adjudicator sees both labels, the clip and the guideline. The adjudicator never relabels
  from scratch without recording that both labels were rejected.

## 3. Taxonomy and versions

- Labels use a **versioned** taxonomy and annotation contract. The current contract is
  `PROPOSED_NOT_APPROVED`, so no label can be accepted until the owner approves a version.
- Every label record names the contract version, taxonomy version, guideline version, annotator
  id and time.

## 4. Agreement and quality

- **Inter-annotator agreement:** Cohen's kappa on stroke class, and temporal agreement on contact
  frame (within ±N frames, N fixed in the contract), are reported per batch and per class.
- **Re-training:** a batch below the threshold the owner sets in the contract goes back to
  guideline review before adjudication.
- **Label-quality report per version:** counts per class, agreement, adjudication rate, the
  disagreement taxonomy, and clips rejected as unlabellable.
- **Gold checks:** gold clips (adjudicated) are re-inserted blind at a fixed rate to monitor
  drift.

## 5. Splits and leakage

- The unit is the **match (session)**. Every clip of one match goes to one partition (TRAIN,
  DEV or HELDOUT), recorded in the candidate entry's `partition` and `group`.
- No player appears in both TRAIN and HELDOUT where the policy requires player-disjoint
  evaluation.
- Near-duplicate checks are run and recorded (`near_duplicate_check`). Bytes already used as a
  final test are never reused (`prior_use`).

## 6. What remains

Before any label is collected:
- people, named and granted;
- an approved contract version;
- cleared footage;
- the owner's agreement thresholds.

No training is permitted in this round.
