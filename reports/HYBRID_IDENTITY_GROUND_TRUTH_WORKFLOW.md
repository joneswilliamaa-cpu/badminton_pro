# Hybrid identity: human ground-truth workflow

**For:** the project owner, the future GT admin and reviewers, and engineers.

**Status:** built and tested end to end in sandboxes, with test principals and synthetic videos. **No real human ground truth exists yet**, for three reasons:

- no four-person team is registered (dependency D1);
- no footage is authorized for labelling (D3);
- no independent final-test footage exists (D4).

Nothing below was run on real annotations, and nothing simulates them.

## 1. The pipeline

```
blind GT app (src/identity_gt, port 8534)        two annotators label every tracker segment
   PRIMARY_A | PRIMARY_B  (never see each other's       independently; an adjudicator settles
   or any model output)  -> lock -> agreement           every disagreement; the admin freezes
   ADJUDICATOR -> adjudicate -> freeze (hash)           the session (sha256)
                     |
text annotation files (identity_text_annotation/1)  A and B: what each keyframe crop's jersey
   A, B independently -> merge_text (+ adjudicator) number / printed name shows, or that it is
                     |                               unreadable / absent / not visible
src/identity_gt/eval_dataset.py  build()          validate, provenance, splits, authorization,
                     |                               fingerprint, freeze (immutable)
scripts/hybrid_human_eval.py  freeze-config / evaluate   legacy | shadow | assisted | automatic,
                     |                               metrics with denominators and 95 % CIs
scripts/hybrid_release_report.py                   gate evidence (R11-R13 and the re-scored gates)
```

## 2. How uncertainty is represented, explicitly

| situation | representation |
|---|---|
| unresolved identity | label `UNKNOWN` (never a guessed PLAYER_n) |
| ambiguous identity | uncertainty `UNSURE`; a disagreement between A and B goes to the adjudicator, and if the frames cannot settle it, it stays UNKNOWN |
| not a player | `OFF_COURT` |
| box changes person (occlusion, crossing) | identity segments split inside the tracker segment; `TRANSITION` for the change frames |
| unreadable text | text state `UNREADABLE`; `NOT_PRESENT` (no text printed), `NOT_VISIBLE` (facing away or out of frame) |
| occlusion, blur, angle | text annotation `conditions` (`occlusion`, `blur`, `angle`); box height, sharpness and box overlap are measured, not annotated |
| insufficient evidence | UNKNOWN, with the adjudication type `INSUFFICIENT_EVIDENCE` |
| crossing outcome | derived from the labels, never annotated separately: CONTINUE / SWAP, or UNDETERMINED when any side lacks a pure PLAYER_n label |

## 3. What the dataset builder refuses (`src/identity_gt/eval_dataset.py`)

Each item is a refusal, never a warning.

**Source**

- **Wrong origin:** anything that is not an `identity_ground_truth/1` document from a FROZEN session whose files reproduce the recorded hash.
- **Model-made labels:** the old benchmark files (`annotator: claude-…`) and any document whose annotator names a model.

**Reviewers**

- A session whose A, B and adjudicator are not three different people.
- Adjudicated records without an adjudication.

**Records**

- Duplicate identity-segment ids.
- Empty or negative frame ranges.
- Overlaps or gaps inside a tracker segment.
- Labels outside the vocabulary.
- Records about another video.
- Missing primary-review provenance.
- Manifest items with no record (incomplete work).

**Splits**

- A source with no split, or in two splits.

**Text truth**

- Not validated.
- A, B and the adjudicator not three different people.
- Annotators without the scope.
- Text present when the state is not READABLE, or missing when it is.
- Missing crop references.
- An unresolved disagreement.

**Recorded separately from correctness:** per source, the rights declaration, consent (via the collection manifest's `consent_session_id`) and the owner's footage-use confirmation. `authorized` is true only when all three hold. A correct label on unauthorized footage is still not usable for release.

**TEST_ONLY:** a dataset built from a non-real store or registry, or from test principals. It is refused as a final test, and the evaluation refuses it outside an explicit test flag.

**Immutability:** the dataset is fingerprinted (sha256 of its sessions, splits and text truth) and written once. `load()` re-verifies the fingerprint, and `records_of()` re-verifies the frozen files.

## 4. Evaluation protocol (`scripts/hybrid_human_eval.py`)

**Modes**, each reported on its own:

| mode | what it is | when it is NOT_EVALUATED |
|---|---|---|
| legacy | production identity | — |
| shadow | hybrid automatic identities, with cues computed but not applied | — |
| assisted | after real users' answers | no real answers exist (never simulated here) |
| automatic | a proposed automatic mode | only if a mode is frozen in the configuration (none is) |

**Freezing.** `freeze-config` freezes the evaluation configuration: cue rules, metric parameters, strata and mode definitions. The file is never overwritten; a change is a new file. A final-test run requires it.

**One configuration per final test.** Final-test runs are logged append-only. A second final-test run with a different configuration is refused, so thresholds cannot be tuned on the final test.

**Pinned sources.** Each source's frame records must hash to the GT manifest's `perception_sha256`. The labelled frames come from the manifest itself.

**Metrics.** Every rate has k / n and a 95 % Wilson interval. Observations of one track are correlated, so the clip and track counts are given beside the intervals.

- identity: automatic precision (majority and one-to-one mapping), coverage and abstention, false merges, false splits, identities given on UNKNOWN / OFF_COURT;
- crossings: accuracy of decided crossings and decided share, with wrong examples;
- cut links: precision and coverage;
- text: exact, normalized, misread, false read and abstention, by height, blur, occlusion and angle;
- latency per clip.

**Text cues** are scored only from a cue index produced by an owner-APPROVED provider.

## 5. Commands

```
python scripts/hybrid_gt_team.py check                         # are four different people registered?
python scripts/hybrid_trial_gt_manifest.py freeze              # admin: the pinned 154-segment queue
python scripts/identity_gt.py ...                              # sessions, assignment, adjudication, freeze
python scripts/hybrid_human_eval.py freeze-config              # before any final-test run
python scripts/hybrid_human_eval.py evaluate --dataset <dir> --split CALIBRATION --sources <json>
python scripts/hybrid_ocr_provider_validation.py run --provider <name> --dataset <dir> --sources <json>
python src/tests/test_hybrid_ground_truth_workflow.py          # 9 tests, sandbox only
```

The dataset is built in Python (`eval_dataset.build`) by the admin, from the frozen store, the split per source and the rights and consent records.

## 6. Tested [MEASURED, sandbox and synthetic only]

`src/tests/test_hybrid_ground_truth_workflow.py` (9/9) covers:

1. A dataset built only from a frozen, adjudicated session. It is reproducible, verified on load, and TEST_ONLY because its reviewers are test principals. Missing splits are refused, and tampered frozen files are detected.
2. Model-made labels refused (the real old benchmark file), plus every malformed-record case.
3. Text truth: two independent annotators, agreement after normalisation ("07" equals "7"), a disagreement left unresolved refused, adjudication applied, and the same person in two roles refused.
4. Authorization recorded apart from correctness.
5. and 6. Identity, crossing, cut-link and text metrics with exact expected counts.
7. Protocol: a TEST_ONLY final refused; a final without a frozen configuration refused; freezing happens once; a second final with another configuration refused; a modified configuration detected.
8. End to end with the real legacy and hybrid resolvers on sandbox data. Assisted and automatic are NOT_EVALUATED, cue scoring is NOT_EVALUATED without an approved provider, a tampered source is refused, and no final-run log is written.
9. Provider validation: refused while unapproved; the outcome taxonomy; zero misreads reported with an upper bound, not "error-free".

## 7. Known gaps

**There is no annotation UI for text truth.** Text truth is collected through the validated file format. Independence between A and B is therefore a process rule: each submits privately to the admin, and the builder checks only that they are different people. The identity labels themselves come through the blind GT app, where independence is enforced by the server.

**Roster-match accuracy is NOT_EVALUATED.** It needs verified rosters (D8) and a mapping from a session's PLAYER_n labels to roster players, which the protocol would have to add.

**Every metric is NOT_EVALUATED on real data:** there is no human ground truth yet.
