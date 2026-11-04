# Four-player adaptation: decision

**Report version:** 1 (2026-10-13, round 9). It replaces the unpublished draft of the same name from the earlier adaptation brief.

**Decision: the adapter is built and stays disabled. No doubles stroke prediction may be produced. Evaluation and training stay blocked.**

- **Built:** a disabled adapter that gives the served two-player classifier the hitter's own track, and rejects everything it cannot do without inventing a value (`FOUR_PLAYER_ADAPTER_IMPLEMENTATION.md`).
- **Not usable for prediction:** the checkpoint's licence is unresolved, and masking the opponent features is unvalidated. Each refuses every event on its own.
- **Not evaluated:** no doubles footage is cleared for evaluation, and no labelled doubles set exists.
- **Unchanged:** `TRAINING_BLOCKED`, `INTEGRATED_DISABLED`, `LEGACY_ALL_OFF`.

## 1. State, verified before and after the change

| | before | after |
|---|---|---|
| training readiness | `TRAINING_BLOCKED`, 0 of 8 gates | the same |
| release state | `INTEGRATED_DISABLED` | the same |
| rollout state | `LEGACY_ALL_OFF`, all 7 flags off | the same |
| protected files (59) | identical to the round-7 capture | 59 compared, 0 changed |
| served checkpoint | sha256 equals the manifest's record | the same bytes |
| regression | `fourplayer7_RUN_20261013T011330`: 65 of 65 modules, 3,044 passed, 4 failed (pre-existing) | `fourplayer9_RUN_20261013T065351`: 66 of 66 modules, 3,060 passed, 4 failed (the same four), 0 new. `VALID_PASS` |

**Starting findings that were re-checked today, and held:** the shell worked; no regression was running; the round-7 run was still the current record and its file hash matched; the checkpoint's hash matched the manifest; BST has no checkpoint.

## 2. What the adapter can and cannot do today

| | |
|---|---|
| accept a doubles hit event and four-player records | yes |
| name the hitter as a tracker id, or say unknown | yes, with the existing rule, unchanged |
| build the classifier's input for that hitter without another player's data | yes; 100 of 104 features per frame, exactly as the builder computes them |
| fill the 4 opponent features | **no.** They are left in the "missing" form, and that is not validated |
| run the served checkpoint | **no.** Its licence is unresolved, so it is not loaded |
| return a stroke label | **no**, for both reasons above |
| say how accurate it would be on doubles | **no.** Nothing has been measured |

## 3. Why each blocker stands

| blocker | evidence | who can lift it |
|---|---|---|
| **checkpoint licence unresolved** | `production_model_manifest.json`: `license_status: UNRESOLVED`. The weights were fitted on BFMD, whose terms are research-only and whose footage is broadcast material | the owner, by a rights determination |
| **opponent masking unvalidated** | never measured. The experiment is defined and implemented, and is itself blocked (next row) | the owner, after the experiment, by setting what counts as acceptable |
| **compatibility experiment blocked** | needs the checkpoint to be loaded, and needs labelled singles data authorised for it; neither holds | the owner |
| **no doubles evaluation possible** | 0 videos cleared for evaluation; no labelled doubles set; acceptance criteria unset (RECORDED, rounds 6 and 7) | the owner: consented first-party footage, labels, criteria |
| **training blocked** | 0 of 8 readiness gates | unchanged from round 7 |

## 4. Decisions for the owner

**Listed in the order that unblocks the most.**

1. **The checkpoint's terms of use.** May weights fitted on BFMD be loaded and run locally, for research measurements only? Until this is recorded, nothing beyond source inspection is possible.
2. **Authorising the singles compatibility experiment.** If item 1 allows it: which labelled singles data may be used (validation partition only; the unread test partitions stay unread), and what change between the masked and unmodified results would be acceptable. The code decides nothing and sets no threshold.
3. **The served dashboard route on doubles clips.** Today, on a clip with more than two players, the served service gives the classifier the player farthest up the court and the player nearest the camera in each frame. The stroke shown for a court half can therefore be computed from the pose of the partner who did not hit. This is existing behaviour, found while reading the code, and it was not changed. The dashboard already labels doubles results per half, not per person. **Whether stroke labels should be shown at all on doubles and unknown-format clips is an owner decision.**
4. **The format of the masking-validation record.** The adapter checks what a record says, not who wrote it. Before the adapter is enabled, the record should be bound to the project's approvals log. Not built.
5. **Unchanged from earlier rounds:** consented first-party doubles footage cleared for evaluation; blind hitter and stroke labels in an approved taxonomy; acceptance thresholds.

## 5. What this round does not show

- **It does not show the classifier works on doubles.** No doubles input was classified.
- **It does not show masking is harmless.** Synthetic records and untrained weights test software only.
- **It does not show how many real events would pass the adapter's checks.** Coverage is unmeasured and is expected to be low: the hitter rule alone named a hitter for about 7% of contacts on development doubles rallies (RECORDED, 2026-10-10).

## 6. Next justified step

**None for engineering until the owner decides item 1 of section 4.**

If item 1 permits local research use and item 2 is authorised, the next step is the singles compatibility experiment, exactly as written in `FOUR_PLAYER_FEATURE_COMPATIBILITY.md`, section 6. Its result goes to the owner as an ablation on singles. It is not a doubles evaluation.

## 7. What would change this decision

| evidence | consequence |
|---|---|
| the singles experiment shows masking changes few predictions, and the owner accepts the result | the masking gate can be supplied with a record; the adapter still cannot be called accurate on doubles |
| the singles experiment shows masking harms predictions | the single-hitter view is not usable with this checkpoint; a model without an opponent group would be needed, which is a training question behind the training gate |
| labelled, cleared doubles data shows the unchanged model transfers | improve hitter coverage only |
| the same data shows it does not transfer | a fine-tuning proposal, through the training gate, with the owner's explicit authorisation |
| the checkpoint's licence is determined to forbid use | the adapter stays as an interface with no model behind it |
