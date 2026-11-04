# ShuttleSet22 label review — decision required

**Status: `AWAITING_APPROVAL`. `policy_approved = false`, both `reviewer_decision` fields
are null.**

No source row has been deleted, renamed or rewritten. Excluded rows stay in the audit
manifest with an exclusion reason.

---

## `過度切球` — 1,087 strokes (2.08%), 56 of 58 matches

| field | value |
|---|---|
| exact spelling | `過度切球` |
| codepoints | 0x904e 0x5ea6 0x5207 0x7403 |
| in published table | **no** |
| nearest table entry | `過渡切球` — glossed *passive drop* |
| occurrences of the table spelling | **0** |

The two differ by **one character**: the data writes 度 (U+5EA6, *degree*); the table
writes 渡 (U+6E21, *to cross over*). A label map written from the README misses all
1,087 rows silently.

**Behavioural evidence, offered as evidence and not as a decision.** It behaves like
`切球` (*drop*): 745 of 1,087 land above the net line against 2,852 of 3,942, and the
median `landing_y` is 458 versus 451. That is consistent with it being *passive drop* —
i.e. a typo in the published data. It is not proof, and the reading is a domain judgement.

**Options:** map to passive drop · keep as its own class · exclude · manual review.
**Proposed default: `PRESERVE_UNCHANGED_PENDING_MANUAL_REVIEW`.**

*Effect if excluded:* 18 classes, 51,269 strokes. *Effect if kept separate:* a 2.08% class
competes with a near-identical one and both scores fall. *Effect if merged:* the passive
drop class roughly doubles.

---

## `未知球種` — 1,078 strokes (2.06%), 52 of 58 matches

| field | value |
|---|---|
| exact spelling | `未知球種` |
| in published table | **no** |
| literal meaning | "unknown ball type" — an absence marker, not a stroke |

**Supporting evidence:** 298 of 1,078 rows have an **empty** `landing_height`, against
almost none in the real classes. These rows are under-annotated generally, not merely
unlabelled — consistent with an annotator recording uncertainty.

**Options:** exclude from supervised training · keep as an auxiliary unknown category ·
treat as an ordinary class · manual review.
**Proposed default: `EXCLUDE_FROM_SUPERVISED_TRAINING`.**

*Effect on evaluation if trained on:* the classifier learns to emit "unknown" as a
prediction. That inflates accuracy on genuinely ambiguous strokes while making the output
unusable downstream — a predicted "unknown" tells a coach nothing.

---

## Two things this decision does **not** fix

**Class imbalance is unchanged by every policy.** The ratio stays **356:1** whichever
labels are excluded, because the extremes are `小平球` (26 strokes) and `放小球` (9,262) —
neither label under review is at either extreme. Imbalance is a separate problem needing a
separate decision (class weights, resampling, or merging rare classes).

**Neither exclusion distorts a split.** Both labels appear across nearly every match
(56 and 52 of 58), so excluding either removes no
match from the corpus.

---

## Approval requested

Confirm the two defaults, or state different handling for either label. I will not apply a
policy until this is set.
