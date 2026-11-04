# Four-player classifier integration plan (external models)

**Report version:** 1 (2026-10-14, round 10). A PROPOSAL. Nothing in it is built.

**Recommendation: integrate none of the three external models. Leave the round-9 adapter as it is. No engineering step is justified now.**

| model | outcome | deciding evidence |
|---|---|---|
| single-frame image classifier (`deepaktalwardt/badminton-pose-analysis`) | **`INCOMPATIBLE`** | its input is one 128 × 128 grey image (`classifier/shot_inference.py`, lines 10–18); no window, no pose |
| BST transformer (`RichardPinter/badminton_shot_type`) | **`ARCHITECTURE_REFERENCE_ONLY`** | its `BST_8` class is the network already vendored in `src/stroke_bst/model.py`; no weights are in the repository; two players are fixed in the input (`bst.py`, line 2808) |
| LSTM (`RichardPinter/badminton_shot_type`) | **`BLOCKED_PERMISSION`** | weights are in the repository with no licence; trained on professional broadcast matches; its input scale cannot be established from the code |

**Smallest safe next step: an owner decision, not code.** Either confirm that neither repository is pursued (recommended), or authorise a written enquiry to the LSTM's authors (section 5).

**All production and training gates are unchanged:** `TRAINING_BLOCKED`, `INTEGRATED_DISABLED`, `LEGACY_ALL_OFF`.

Evidence for every statement about the external code is in `EXTERNAL_STROKE_MODEL_AUDIT.md`. The side-by-side comparison is in `BST_LSTM_COMPATIBILITY_MATRIX.md`.

## 1. Repository state this plan starts from

**Verified on 2026-10-14, before anything else was done.**

| check | result |
|---|---|
| shell access | works |
| regression running | no |
| current regression record | `fourplayer9_RUN_20261013T065351` (round 9: `VALID_PASS`, 66 of 66 modules, 3,060 passed, 4 pre-existing failures); the live record's hash equals the recorded one |
| files changed since round 9 closed | none in source, scripts, tests, config or reports |
| protected files | 59 compared with the round-9 capture, 0 changed |
| release, rollout, training readiness | `INTEGRATED_DISABLED`; `LEGACY_ALL_OFF`; `TRAINING_BLOCKED`, 0 of 8 gates |
| round-9 adapter | file hash equals the one recorded when it was created; its switch is off |
| served checkpoint | same bytes as the manifest records |

**This round changed no code, config or test.** Its only additions are three reports and the records of the checks.

**Checks run before the reports were copied in:**

- the eight suites that scan the source tree or read the gates, including the round-9 adapter's own: all passed (16, 36, 35, 17, 15, 12, 12 and 8 tests);
- the protected-file comparison above.

**No full regression was run.** No file that any test reads was changed, and no test scans the `reports/` folder. Round 9's run remains the regression baseline.

## 2. What the audit changes about the picture

1. **There is no external shortcut to a doubles stroke model in these two repositories.**
2. **The BST route is exhausted for now.** The project already holds the network. What was missing before is still missing: weights with stated terms, and an input for more than two players.
3. **A hitter-only model avoids the round-9 blocker.** Round 9 stopped on the opponent features, which the served classifier expects and doubles cannot supply. A model whose input is one player's pose has no such group. The LSTM shows the shape. It cannot supply the weights.

## 3. If an external hitter-only model were ever integrated: the adapter it would need

**This section answers the brief's request for an isolated adapter design. It is conditional.** Today no candidate reaches its first gate.

### 3.1 Shape

**A new module beside the round-9 adapter, not a change to it.** Disabled by default, with its own switch, imported by nothing but its tests.

```
contact-centred hit event + frame records + video facts
  1  switch off?                      -> DISABLED, nothing is read
  2  video, hit, window, court, timestamps        (round-9 checks, called as they are)
  3  hitter: the existing attribution rule        (unchanged)
  4  track: one tracker id for the model's WHOLE window   (round-9 check)
  5  pose: a measured hitter pose at the contact frame    (round-9 check)
  6  hitter sequence: that id's own rows only; a missing frame stays missing
  7  model contract: the declared input can be built from the sequence
  8  gates: model permission, representation validated, contract match
  9  the model
```

**Steps 2 to 5 already exist as callable functions in the round-9 adapter:** `verify_hit`, `timestamp_problems`, `track_problems`, `contact_pose_problems`, and the pipeline's `attribute_hitter`. The new module would call them. It would not copy them.

### 3.2 The brief's requirements, and how each is met

| requirement | mechanism | exists today? |
|---|---|---|
| receives a contact-centred event | the same hit form the round-9 adapter takes | yes |
| uses the hitter's stable tracker id | the hitter is a tracker id from the existing rule; the detector's side is only a hint | yes |
| preserves identity through the full window | lifetime, duplicate-id, position-jump and overlap checks over the model's own window length | yes; a longer window rejects more events |
| rejects unknown hitters, track switches, invalid court | named reason codes, one stage each | yes |
| rejects unvalidated feature representations | a representation gate per model (3.3) | the gate pattern exists; no model passes it |
| never replaces missing hitter data with a partner's | the sequence holds one tracker id's rows; nothing else can enter it | yes |
| predicts only when model, input and permissions are verified | three gates, all required | yes, as a pattern |
| stays disabled | own switch, off; no importer | to be built with the module |

### 3.3 What a model must declare before it may be plugged in

**A model that cannot state all of these is rejected at step 7 or 8. None of the three can today.**

| declaration | frame classifier | BST | LSTM |
|---|---|---|---|
| input built from one tracked player, without pixels | no | no: needs a second complete player | yes |
| keypoint list and order | — | yes | yes |
| the exact coordinate transform used in training, with a worked example the adapter can reproduce | — | yes (in code) | **no** |
| window length and how frames are sampled | — | yes | **not established** |
| how a missing frame is represented | — | yes | differs from the adapter's (frames are dropped) |
| class list with definitions | yes | yes | yes |
| checkpoint file and sha256 | file present | **no file** | file present |
| licence for code, weights and training footage | **none** | code only; not weights or footage | **none** |
| owner approval recorded in the project's approvals log | none | none | none |

### 3.4 What the adapter must refuse outright

- **Filling a second player** for a two-player model: with the partner, an opponent, the two largest boxes, or zeros.
- **Flipping a far-half hitter** to suit a model trained on one court side.
- **Closing time gaps** by dropping frames the hitter was not seen in.
- **A substitute court** when the camera shot has none. The external BST pipeline falls back to an identity matrix; that is a fabricated court.
- **Mapping the model's classes onto the production nine.**
- **Opening weights with full unpickling.** One external loader does (`run_bst_on_triplet.py`, line 114).

### 3.5 Why not extend the round-9 adapter instead

- **This round may not edit it.**
- **Its later stages are specific to the served classifier:** they call that classifier's own feature builder and check that model's opponent columns.
- **Its earlier stages are already separate functions,** so a second module can share them without touching the file.

## 4. Steps, in order

**Nothing below is authorised. Each step waits on the one before.**

| # | step | who | blocked by |
|---|---|---|---|
| 0 | the served checkpoint's terms of use (round 9, first decision) | owner | open since round 9 |
| 1 | decide whether the LSTM is worth an enquiry at all (section 5) | owner | — |
| 2 | written enquiry to the LSTM's authors: a licence for code and weights; their rights in the 15 matches; the input scale used in training | owner | step 1 |
| 3 | reproduce the authors' worked example with the weights, to fix the input transform | engineering | step 2; loading the weights needs the permission first |
| 4 | build the isolated module, disabled; tests, a mutation check, one full regression | engineering | step 3 |
| 5 | evaluation on doubles | — | the same blockers as round 9: no cleared labelled doubles footage, no acceptance criteria |

**Step 4 is roughly the size of round 9's adapter.** Steps 2 and 3 depend on people outside the project.

## 5. Is the LSTM worth pursuing? A judgement, for the owner

**My recommendation is no.**

| if every blocker were lifted, the project would have | |
|---|---|
| classes | six broad groups; serves and plain drops fall inside `net`; none is mappable to the production nine |
| training domain | singles broadcast footage, one player chosen by frame count |
| accuracy evidence | none: no figure, no split, a checkpoint chosen on training loss |
| known code defects | input scaled differently in training and prediction |
| new dependencies | TensorFlow and Keras, which the project does not use |

**The same effort spent on the project's own blockers buys more:** the served checkpoint's terms (round 9, item 1) and first-party doubles footage (round 8, not yet executed).

**What is worth keeping from this audit is the architectural point,** not either repository: a hitter-only input has no opponent to mask.

## 6. What stays unchanged

- The round-9 adapter, its switch and its two refusing gates.
- The served dashboard route and every protected file.
- `src/stroke_bst`: still the project's only BST copy, still disabled, still without weights.
- Every release flag and the training gate.
- No external weight was fetched, opened or run; nothing was installed.

## 7. Final recommendation

| candidate | outcome | smallest safe next step |
|---|---|---|
| frame classifier (repository 1) | `INCOMPATIBLE` | none; close |
| BST transformer (repository 2) | `ARCHITECTURE_REFERENCE_ONLY` | none; the project's vendored copy from the original source remains the reference |
| LSTM (repository 2) | `BLOCKED_PERMISSION` | owner decides: close (recommended), or authorise the enquiry in step 2 |
