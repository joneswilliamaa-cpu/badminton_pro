# Four-player stroke classifier: training readiness

**Report version:** 1 (2026-10-12, round 6).

**Decision: `TRAINING_BLOCKED`. Training was not started.**

- No model was trained, no checkpoint was produced and no metric exists.
- `FOUR_PLAYER_TRAINING_RESULTS.md` was deliberately not created, because no training occurred.
- **No valid supervised four-player stroke dataset exists on this machine.** The usable example count is **0**.

**This is the evidence-based outcome, not a failure to try.** The data that would be needed is absent, unlabelled or not usable under the project's own rules.

**Machine-readable form:** `outputs/stroke_classification/four_player/training_readiness.json`.

**Evidence legend:**

- **V**: verified here;
- **D**: documentation;
- **A**: an assumption;
- **R**: a recommendation.

## 1. The decision and its six blockers (V)

| # | blocker | evidence |
|---|---|---|
| 1 | no source is eligible for stroke training | Drone_BD, hit detection, S², BFMD doubles and FineBadminton-20K are all `INELIGIBLE` (`FOUR_PLAYER_DATASET_ELIGIBILITY.md`) |
| 2 | no usable target taxonomy | no owner-approved four-player stroke taxonomy exists |
| 3 | no supervised examples | 1,907 candidate events screened, **0 accepted** |
| 4 | no valid match-level split | 2 independent player groups; a train / validation / test split needs at least 3 |
| 5 | acceptance criteria not set | `config/doubles_stroke_acceptance_criteria.json` is `PROPOSED`: 25 owner values missing (24 thresholds and the approval reference) |
| 6 | no rights decision permitting training | the footage-rights review log does not exist: 0 decisions |

**Each blocker is independent.** Removing one does not unblock training.

**The decision function never says "train".** With every prerequisite met it returns "prerequisites met, owner approval required".

## 2. Target taxonomy

**None is defined, and none was invented.** The module takes the taxonomy as an input that must carry an owner approval reference.

**Label sets that exist in the project (not chosen between):**

- the production singles taxonomy: 9 classes;
- S² Doubles: 15 types;
- BFMD: 12 types (singles only);
- FineBadminton-20K: 11 types (singles only).

**Mapping rule:** a label from another taxonomy is accepted only through a mapping that carries a verification reference. An unverified mapping refuses the event (`STROKE_MAPPING_NOT_VERIFIED`); nothing is guessed.

## 3. The supervised dataset: candidates, exclusions, usable examples (V)

| source | candidate events | accepted | why not |
|---|---|---|---|
| Drone_BD_ControlArea | 0 | 0 | no data on disk; no stroke or hitter field in its schema |
| Badminton hit detection | 0 | 0 | no data on disk; no stroke or hitter field in its schema |
| S² Doubles | 1,907 | **0** | below |
| BFMD doubles | 0 (5,450 hit moments carry no stroke and no hitter label) | 0 | nothing to supervise |
| FineBadminton-20K | 0 | 0 | singles only |
| **total usable examples** | | **0** | |

**S² exclusions (all 1,907 events):**

| reason | events |
|---|---|
| no usable target taxonomy (project-level) | 1,907 |
| hitter identity not mapped to a runtime track (no video) | 1,907 |
| hit frame is not a validated contact frame (a shot's start) | 1,907 |

The last two rows are a diagnostic: they are what would still refuse every event even if S²'s own 15 labels were the target. Computing them approved no taxonomy.

**No uncertain prediction was turned into ground truth.** The hit-event adapter's outputs are refused as training examples for four separate reasons (a predicted hit; timing uncertainty of 6 frames against a 5-frame tolerance; a rule's hitter or only a side; no stroke label).

**What a supervised example requires** (enforced by `training_readiness.screen`):

- a human-observed hit on a validated contact frame, in match-level frame numbers;
- an individual hitter from human ground truth (a drawn box, or a dataset identity with a recorded, verified mapping to a track);
- a stroke label in the owner-approved target taxonomy;
- a valid frame rate.

Two accepted candidates of one match within the project's event tolerance count as one hit; the later is quarantined.

## 4. Splits and leakage

**No split was made: too few independent matches.** S² has 3 matches in 2 player groups.

**What the split tooling guarantees when data exists (V, tested):**

- whole matches only, grouped by shared player or identical video bytes;
- one group never on two sides; the same video never on two sides; an example always with its match;
- a deterministic manifest: seed, source hashes, composition and class counts per partition, and a content hash;
- refusal below 3 independent groups;
- player overlap reported as **unknown** when identity metadata is absent, never as absent.

Partition fractions are declared by the caller. No default exists.

**A gap found in an existing validator (V; R).** The project's evaluation-manifest validator accepts the same video bytes in two partitions. The new leakage check catches it (`SAME_VIDEO_ON_SEVERAL_SIDES`). The validator itself was left unchanged, because it is an established contract; extending it is recommended and is the owner's call.

## 5. Conversions: what is preserved (V)

Nothing was converted, because there is nothing to convert. No derived-data folder was created. The adapters were extended so that, when data exists, each of these survives:

| item | how |
|---|---|
| source and source-row provenance | the source id, pinned commit and the original frame (`source_frame`) travel with every record |
| match, rally, clip and frame ids | kept separately; a candidate declares `frame_scope` (`MATCH` or `CLIP`) |
| clip-local vs match-level frames | never combined. Drone_BD rows are marked `CLIP` with `frame_offset_verified: false`, because a declared offset is not a verified one |
| frame rate and timestamps | a timestamp is computed only when a frame rate is given; none is assumed |
| player slot vs tracked identity | slots `P1`–`P4` stay slots; `track_id` stays null |
| observed vs predicted | hit provenance, tracker box provenance and shuttle point status are kept verbatim |
| hit uncertainty | every hit prediction carries the source's 6-frame window and `within_project_tolerance: NOT_VALIDATED` |
| hitter, including unknown | `unknown` is a value; a side or a slot is never promoted |
| stroke class, including null | null stays null |

## 6. Why no self-supervised stage was built

The brief allows an experimental representation-learning stage only where the video and approved data permit. **They do not:** the footage-rights log holds 0 decisions, so no local video is approved for any training use, and the BFMD doubles videos carry a recorded `LICENSE_BLOCKED` determination. Nothing was built, and nothing is presented as a classifier.

## 7. Hardware

Not applicable: nothing was trained, so there is no VRAM, throughput or loss figure to report.

## 8. What was added this round

| file | purpose |
|---|---|
| `src/stroke_doubles/data_inventory.py` | file-by-file inventory of the two sources, verified counts, per-task eligibility; deterministic |
| `src/stroke_doubles/training_readiness.py` | event screening, match-group splits and leakage checks, checkpoint integrity, the training decision |
| `scripts/four_player_training_readiness.py` | builds the inventory, eligibility and decision from live local evidence |
| `tests/test_four_player_training_readiness.py` | 13 synthetic tests |
| `outputs/stroke_classification/four_player/*.json` | inventory, eligibility, training readiness |

**Existing files modified**, each backed up byte-exact first (§11):

| file | change |
|---|---|
| `src/stroke_doubles/external_sources.py` | each hit prediction now carries its timing-uncertainty window; Drone_BD output states its frames are clip-local with an unverified offset |
| `scripts/contact_stroke_tests.py` | the new suite added to the regression list |
| `tests/test_doubles_stroke_classification.py`, `tests/test_bst_stroke_classifier.py`, `tests/test_s2_doubles_dataset.py` | the new script and test added to the isolation allow-lists |
| `reports/BADMINTON_HIT_DETECTION_AUDIT.md`, `reports/DOUBLES_STROKE_CLASSIFICATION.md` | a dated correction appended (one wrong hash; `FOUR_PLAYER_DATA_INVENTORY.md` §4) |

**Not changed:** any production config, flag, protected file, acceptance value, rights record or checkpoint.

## 9. Tests

**Run:** `.venv313/Scripts/python.exe -X utf8 tests/test_four_player_training_readiness.py`

| # | test | required area |
|---|---|---|
| 01 | discovery: empty and absent roots, exact missing files, no attribution by a common folder name, hashes, broken files, archive never extracted, use gate | dataset discovery and missing files |
| 02 | malformed rows, duplicate and invalid frames, unreadable files, invalid frame / frame rate / uncertainty; extra columns never read as labels | malformed annotations and invalid timestamps |
| 03 | clip-local frames, declared vs verified offsets, source frame kept, 6-frame uncertainty against the 5-frame tolerance, non-contact frames | frame-offset conversion |
| 04 | slot and unmapped-identity hitters refused; verified mapping required | p1–p4 versus stable identity |
| 05 | a side is not a person; the adapter's real outputs are refused as labels | near / far semantics |
| 06 | missing, ambiguous and unmapped stroke labels; taxonomy approval; candidates from the project's manifest | missing and ambiguous stroke labels |
| 07 | duplicates within tolerance, order-independent | duplicate event handling |
| 08 | unknown hitter kinds; the null classifier's output is never a label | unknown hitter and null classifier outputs |
| 09 | grouping, deterministic split, refusal below 3 groups, every leak named, unknown overlap, the manifest gap | match-disjoint splits and leakage prevention |
| 10 | hash, size, schema, taxonomy order, load policy, missing file, incomplete record | checkpoint integrity and schema compatibility |
| 11 | inventory and split manifest: same inputs, same hash; changed inputs, changed hash | reproducibility of the dataset manifest |
| 12 | every blocker; the live project is blocked with 0 examples | the training decision |
| 13 | no write into the repository, protected hashes, no training or network code, no weights, no results report | isolation |

**Focused results** (after the files were applied):

```
tests/test_four_player_training_readiness.py     13 passed, 0 failed   (also 13 passed under pytest)
tests/test_four_player_event_adapter.py          17 passed, 0 failed
tests/test_doubles_stroke_classification.py      35 passed, 0 failed
tests/test_bst_stroke_classifier.py              36 passed, 0 failed
tests/test_s2_doubles_dataset.py                 12 passed, 0 failed
tests/test_doubles_dataset_inspection.py         7 passed, 0 failed
scripts/four_player_training_readiness.py --check    exit 3 (TRAINING_BLOCKED)
```

**One failure was found and fixed before the regression.** The round-5 suite's isolation scan flagged the new script: it used `external_sources` as an output key, which is also the name of a gated module. The key was renamed (`requested_sources`); the scan was not widened.

**Mutation check** (a session-local script, not in the repository): 44 deliberate faults in the three modules. Examples: any `videos/` folder attributed to Drone_BD; the use gate ignored; predicted hits accepted; two groups treated as enough; a leak not reported; a checkpoint hash not compared; the decision reporting that training started. **44 of 44 caught**; the unmutated suite passes 13 of 13.

## 10. Full regression, gates and protected files

**No regression was running when this round started**, so no competing run existed. Exactly one full run was made, after the files were applied and the focused suites passed.

**Run `fourplayer6_RUN_20261012T224135`:** `scripts/contact_stroke_tests.py run` (`.venv313`, Python 3.13.14), 22:41–00:03 IST.

| | result |
|---|---|
| verdict (`scripts/contact_regression_record_check.py`) | **`VALID_PASS`**; the known-invalid control record still fails (`INVALID_INCOMPLETE`) |
| modules | 65 / 65 executed (the 64 before + the new suite); 0 incomplete; 0 startup crashes |
| tests | 3,042 passed, 4 failed. The 4 are the pre-existing baseline failures: `bfmd_contact_recall` test_24, `rally_segmentation` test_48, `stroke_inference` online-checkpoint check, `stroke_model_training` test_11 |
| new failures | **0** (47 existing modules compared) |
| the two four-player suites inside the run | training readiness 13 passed, 0 failed; event adapter 17 passed, 0 failed |
| release gates (`scripts/contact_release_gates.py`) | `regression_tests` PASS; release state **`INTEGRATED_DISABLED`** (unchanged). Still FAIL: `acceptance_criteria_authorised`, `rights_cleared_independent_dataset`, `no_unresolved_critical_defects`, `human_approval_before_activation`. Still NOT_RUN: `independent_evaluation_passed`, `singles_and_doubles_documented` |
| rollout gate (`scripts/contact_rollout_gate.py`) | live state **`LEGACY_ALL_OFF`**, no violations |
| protected files | `dashboard_wiring_protection.py compare fourplayer5_after fourplayer6_after`: 59 compared, **0 changed**; live fingerprint identical; manifests OK; rollback materials preserved; git HEAD unchanged. The same comparison taken before any edit (`fourplayer5_after` against `fourplayer6_before`) also showed 0 changed |
| readiness baseline | before / after (`outputs/stroke_classification/baselines/{before,after}_four_player_round6_20261012.json`): the only differences are the capture time, two more untracked files, the current regression record, tests passed (3,029 → 3,042) and the new rollback folder. No flag, config, fingerprint or governance field changed |

**Record:** `outputs/contact_stroke/regression_history/fourplayer6_RUN_20261012T224135/`. It is now `CURRENT_RUN`, superseding `fourplayer5_RUN_20261012T202535`, which stays valid for the round-5 code.

**What the run covers.** Every module, script and test this round added or edited was last written before the run started and was not touched during it. The three output files were written before it too. The three reports and the Git-status record were added after it finished; no test enumerates those folders.

## 11. Rollback and state before the change

**Rollback folder:** `outputs/stroke_classification/rollback/four_player_round6_20261012/`. It holds the seven byte-exact backups with their hashes, and the list of files this round created. To roll back: restore the seven backups and delete the listed files.

**Git state before any edit (V):** HEAD `bb4363a` unchanged; 42 tracked files modified (all from earlier work, none by this round); 544 untracked entries; 217 ignored entries. Nothing was committed or pushed.

**Round-5 baseline confirmed before starting (V):** regression `fourplayer5_RUN_20261012T202535` `VALID_PASS`, 64 / 64 modules, 3,029 passed, the same 4 pre-existing failures, 0 new; 59 protected files unchanged; release state `INTEGRATED_DISABLED`; rollout state `LEGACY_ALL_OFF`; no regression running.

## 12. What is missing, and what annotation would fix it (R)

**Exactly what is missing for a supervised four-player stroke dataset:**

1. footage the project may train on: first-party, consented doubles matches with a recorded rights decision naming training;
2. on that footage, per event: a validated contact frame, the hitter as a drawn box, and a stroke label, under the project's two-pass blind protocol with adjudication;
3. an owner-approved four-player stroke taxonomy;
4. at least 3 independent player groups, and realistically many more for a meaningful held-out test;
5. the owner's acceptance thresholds.

**The single most important next action:** the project owner decides on, and records, a source of first-party consented doubles footage. Every other blocker depends on having footage the project is allowed to label and train on.
