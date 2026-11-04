# Identity ground truth: agreement

## Status: no agreement has been measured

No human has annotated anything. No session exists in the real store
(`artifacts/identity_ground_truth`): the registry has one ACTIVE reviewer, and nobody holds the
identity scopes. **This report contains no agreement number, by design.**

The test suite runs the agreement code on scripted fixture answers from fake TEST principals.
Those runs prove the arithmetic, not the labels, and none of their numbers is reported here as
agreement.

Each real session will produce its own record, `sessions/<id>/reports/agreement_report.{json,md}`.
It is computed from the two LOCKED reviews at the moment adjudication starts, stored in the
append-only store (`agreement_snapshots`), and never recomputed differently afterwards.

Everything below was fixed **before** any annotation exists, so no rule can be fitted to a
result.

## 1. What is compared

| item | definition |
|---|---|
| unit | the REAL observation frames of each tracker segment (frames with a tracker box), from the frozen manifest |
| A's label at a frame | the label of the identity segment, in A's LATEST revision of that item, that covers the frame |
| B's label | the same for B |
| name mapping | PLAYER_n is each reviewer's own name. The A↔B correspondence is the one-to-one Hungarian assignment maximising co-labelled observation frames over the whole video (PLAYER labels only); pairs with zero co-occurrence are never mapped, and an unmapped B label stays distinct from every A label |
| boundary tolerance | 0.5 s (15 frames at 30 fps) |

To keep names aligned without seeing each other, both reviewers are told to number players in
order of first appearance in their own item list.

## 2. Metrics (brief section 15)

| metric | unit | agreement means | kappa |
|---|---|---|---|
| exact agreement | observation frame | raw labels equal **and** uncertainty equal | not computed at frame level |
| semantic identity agreement | observation frame | A's label equals B's label after mapping B's names onto A's | segment-level Cohen's kappa (below) |
| uncertainty agreement | observation frame; also per segment | same CONFIDENT/UNSURE; per segment: UNSURE anywhere in both answers or in neither | segment-level kappa |
| off-court agreement | observation frame; also per segment | both say OFF_COURT or neither does; per segment: OFF_COURT anywhere | segment-level kappa |
| transition-boundary agreement | tracker segment | same number of person changes, each pair within the tolerance; a TRANSITION span counts as part of its change interval | none (placement is not a categorical rating) |

Each metric reports sample count, agreement count, disagreement count and the proportion.

**When kappa is computed.** Cohen's kappa is computed only when all of these hold; otherwise it is
reported `NOT_COMPUTED` with the reason:

- the unit is the tracker segment, never the frame. Frames of one segment are consecutive and not
  independent decisions, so frame-level proportions are reported as frame-weighted proportions
  only;
- at least **20** units;
- at least two categories observed, and expected agreement below 1.

Semantic kappa uses only segments both reviewers answered with a single identity segment.

Limitations, written into every report:

- segments of the same people recur, so units are not fully independent;
- the name mapping is chosen to maximise agreement, so semantic kappa is an **upper bound**.

## 3. Disagreements (brief sections 14, 16)

A disagreement is a maximal run of consecutive observation frames of one tracker segment where A's
and B's **raw** labels differ and the pair stays the same. Uncertainty-only differences are not
disagreements: the final record is UNSURE if either reviewer was unsure.

Taxonomy, applied in this order:

| type | rule |
|---|---|
| SAME_PERSON_DIFFERENT_LABEL | both PLAYER, and B's label maps to A's: the same person under two names. Still adjudicated: the mapping is never applied silently |
| TEMPORAL_BOUNDARY_DISAGREEMENT | the run is within tolerance of a person change, and both reviewers placed matching changes in the segment (they disagree only on where) |
| TRANSITION_BOUNDARY_DISAGREEMENT | the run is within tolerance of a person change, and the reviewers do not agree that the segment changes person |
| DIFFERENT_PERSON | both PLAYER, different persons after mapping |
| UNKNOWN_VS_PLAYER | one UNKNOWN, one PLAYER |
| OFF_COURT_VS_PLAYER | one OFF_COURT, one PLAYER |
| INSUFFICIENT_EVIDENCE | one UNKNOWN against OFF_COURT or TRANSITION |
| OTHER | anything else (for example OFF_COURT against TRANSITION away from any change) |

Disagreement ids are deterministic (a sha256 of session, item, frame range and both labels), and
their order is deterministic (manifest item order, then frame).

The adjudicator sees, per disagreement:

- the type and frame range;
- A's label and uncertainty, B's label (also in A's naming) and uncertainty, and both notes;
- three frames of the region and a scrubber over the segment with its context.

Decisions are new rows (`adjudications`, versioned); the reviews are never touched.

## 4. Where the numbers will appear

| file | content |
|---|---|
| `sessions/<id>/reports/agreement_report.json` | the full record |
| `sessions/<id>/reports/agreement_report.md` | readable table of the five metrics, the name mapping, disagreements by type |
| `sessions/<id>/adjudication/disagreements.json` | every disagreement with both labels and frames |

Command: `python scripts/identity_gt.py agreement --session <S>` (admin, once both reviews are
locked).
