# Player identity: human validation

**Status: NONE EXISTS. No identity number anywhere in this project has been checked against a
human.** Every metric in every report of this phase is measured against **model-made** labels.

This report records what the brief's sections 35 and 36 require, what the repository actually
has, and the one finding that makes the gap worse than a staffing problem.

---

## 1. What is required

| requirement (sections 35, 36) | state |
|---|---|
| minimum 2 independent reviewers | **1 active reviewer** |
| both hold `player_identity_annotation` scope | **0 reviewers hold it** |
| independent annotation of development, validation and final test | not started |
| disagreements resolved and recorded | nothing to resolve |
| frozen `ground_truth/FROZEN_HUMAN_PLAYER_IDENTITY.json` | **does not exist** |
| reviewer ids, annotation version, resolution, sha256 recorded | ground-truth hash is `null` |
| blind annotation: no predicted ids, no V6 results, no OCR or ReID predictions shown | **the tool cannot guarantee it** — §3 |

Reviewer registry sha256: `07ca8dfd819edacc534949e9fe85d817618d9e1e214c26bc3d3096e934fd2136`.

---

## 2. What exists instead, and how it is labelled

The labels used throughout are produced by a model and recorded as such. Every report states
it; the readiness record carries `"labels": "MODEL_MADE"`; the resolution documents carry
`identity_validated: false`; and the AI Coach appends, in prose, *"the identity itself is NOT
validated against human-verified ground truth"* to every player it describes.

Their structure is per raw track: `(track_id, start, end, person)` segments, plus a `persons`
map with team and role. That structure is what made this phase's central measurement possible —
44 identity changes inside raw tracks — so the labels are useful without being authoritative.

**Two places where the labels are demonstrably wrong:**

- `upload_85833c4c32`, scene 11: all five jersey crops read "SHETTY" and the crop visibly shows
  "SHETTY", contradicting the label. This makes the declared jersey calibration rule
  unsatisfiable (`RULE_UNSATISFIABLE_DECLARED_VALUES_KEPT`).
- `heldout_compilation_560` track 33: the labels record the swap, but the jersey read that V6
  acted on was correct for the frames it read.

Both are queued for human review. Until two scoped reviewers exist, **no metric in this project
can say who is right** — which is precisely why these are recorded rather than resolved by
changing a label.

---

## 3. The annotation tool cannot provide independent second review (F-ANN-1)

Found during the V6 phase's live reliability check (`v6_annotation_live_check.json`) and
unchanged:

- the store keeps **the latest record per event across reviewers**, so a second reviewer
  overwrites the first;
- **any** authorised reviewer can withdraw an event;
- the app shows **everyone's** labels under the heading "Your labels so far", including
  per-class counts.

A second reviewer would therefore see the first reviewer's answers before giving their own.
That defeats section 36's blindness requirement at the source — it is not a configuration
problem.

`src/external_validation/annotation.py` and `common.py` are the frozen annotation contract
(their hashes are recorded in the readiness record and pinned by a test), so this cannot be
fixed as part of this phase. **A second reviewer added to the current tool would produce
correlated labels, not independent ones**, and freezing those as ground truth would be worse
than having none: it would look like validation.

**Consequence: gates 21, 22 and 25 are BLOCKED, and the 11 accuracy gates that require a scored
final test are NOT_EVALUATED.** No amount of work inside the identity layer changes that.

---

## 4. What the system does in the absence of validation

It does not pretend. Specifically:

- `identity_certainty()` reports `identity_validated: false` with the note *"the identity layer
  has not been validated against independently human-verified ground truth"*.
- The dashboard shows the identity state and the uncertain share per player, and shows a
  `PLAYER_IDENTITY_ANOMALY` banner when the participant count disagrees with the match format —
  reported, never silently corrected.
- The AI Coach distinguishes `CONFIRMED_PERSISTENT_PLAYER`,
  `PERSISTENT_PLAYER_IDENTITY_PARTLY_UNCERTAIN` (with the percentage of uncertain tracked time)
  and `RAW_TRACK_ONLY`, and never receives a `player_id` at all — the key is on
  `FORBIDDEN_KEYS` and the block is enforced by a serialised-blob scan and asserted by a test.
- An event whose identity is uncertain or non-participant is **excluded and counted**, never
  attributed to a fallback.

---

## 5. What has to happen, in order

1. **Fix or replace the annotation store** so a second reviewer cannot see the first's labels,
   records are per-reviewer rather than last-write-wins, and withdrawal is scoped to its own
   author. The current contract is frozen, so this needs an owner decision about that contract.
2. **Register two reviewers with `player_identity_annotation` scope.**
3. **Annotate blind**: development, validation and final test, independently.
4. **Resolve disagreements** and record every resolution.
5. **Freeze** `ground_truth/FROZEN_HUMAN_PLAYER_IDENTITY.json`, recording reviewer ids,
   annotation version, resolutions and the sha256.
6. Only then can the candidate be frozen and the final test scored **once**.

Until step 5, the honest statement about every number in this phase is the one at the top of
this report.
