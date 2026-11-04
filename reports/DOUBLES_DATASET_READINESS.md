# Doubles datasets: readiness for a four-player stroke classifier

**Date:** 2026-10-12.

**Status: `BLOCKED` for training and for production.** It stays blocked until all three are resolved:

1. data eligibility;
2. an independent-match evaluation;
3. the project owner's acceptance criteria.

**None is resolved by S², BFMD or FineBadminton-20K.** Evidence: `DOUBLES_DATASET_COMPARISON.md`.

## 1. Readiness per dataset

| requirement | S² | BFMD (doubles) | FineBadminton-20K |
|---|---|---|---|
| four-player hitter identity per event | **yes** (1,907) | **no** (0) | **no** (singles) |
| stroke label on the same event | **yes** (1,907, S² taxonomy) | **no** (0) | **no** for doubles |
| video available | **no** (not in the repository; not fetched) | **yes, locally** (7 doubles videos) | singles only (29 / 70 locally) |
| annotation licence | **none** | **none**; research-only, no-redistribution terms | `apache-2.0` (card metadata only) |
| video rights for the intended use | **not cleared** (BWF) | **not cleared** (BWF; `LICENSE_BLOCKED`) | **not cleared** (BWF; `LICENSE_BLOCKED`) |
| independent-match evaluation feasible | no (3 matches, 2 player groups, no video) | timing only (2 team groups, no labels) | n/a for doubles |
| perception run possible today | no (no video) | technically yes (local video); **blocked** for production use | singles only |
| **verdict** | **NOT_READY** | **NOT_READY** (supplementary hit timing, research-scope) | **NOT_READY / out of scope** |

## 2. Known limitations, and the evidence that would resolve each

| # | limitation | evidence that resolves it |
|---|---|---|
| 1 | no annotation licence (S², BFMD) | a written licence from the authors, recorded with the dataset |
| 2 | BWF broadcast video, no rights basis (all three) | a rights basis per video, then a `RIGHTS_CLEARED` decision in `config/footage_rights_review_ledger.jsonl` permitting the specific use (`evaluation` / `training`) |
| 3 | S² has no video | lawful access to each match's exact source, plus a verified frame-offset check (S² `time` ↔ `start_frame`) |
| 4 | S² hitter letters are not runtime tracks | `map_slots_to_tracks` on runtime records from those videos, with a per-rally mapping rate reported |
| 5 | BFMD doubles have no hitter and no stroke labels | new labels under the project's two-pass blind protocol (hitter box + stroke), or an annotated release from the authors with terms |
| 6 | BFMD's site describes doubles boxes the local package lacks | the authors' current release, with checksums, compared file by file |
| 7 | label taxonomies differ (S² 15 types; BFMD 12; FineBadminton 11; production 9) | an owner-approved label policy. Until then labels stay verbatim, never mapped |
| 8 | too few independent matches; players repeat across matches and across datasets | first-party doubles footage, many sessions, grouped by player |
| 9 | no attribution or stroke acceptance thresholds | the owner's values in `config/doubles_stroke_acceptance_criteria.json` (all null today) |

## 3. What the project can do with each, now

| dataset | allowed use now |
|---|---|
| S² | metadata inspection; local preparation outside the repository (`s2_dataset.require_use`); schema reference |
| BFMD | metadata inspection. Its project uses stay inside the scope recorded in `reports/bfmd_rights_assessment.md` (research-only; no redistribution; no production) |
| FineBadminton-20K | metadata inspection; no doubles use |

**No dataset may be used to train, fine-tune, evaluate for release, or ship.**

## 4. What was added (reproducible, read-only)

| file | purpose |
|---|---|
| `src/stroke_doubles/doubles_datasets.py` | BFMD doubles and FineBadminton-20K inspection: counts, label coexistence, timestamp / duplicate / replay checks, container metadata, player-overlap groups. No names |
| `scripts/doubles_dataset_inspect.py` | the CLI (`--write`, `--no-video-probe`) |
| `tests/test_doubles_dataset_inspection.py` | 7 tests: 6 synthetic + 1 real-copy test, skipped when absent |
| `src/stroke_doubles/s2_dataset.py`, `scripts/s2_doubles_inspect.py`, `tests/test_s2_doubles_dataset.py` | the S² adapter, CLI and 12 tests (`S2_DOUBLES_DATASET_AUDIT.md`) |

**Existing files modified, each backed up first** in `outputs/stroke_classification/rollback/datasets_round4_20261012/`:

- `tests/test_doubles_stroke_classification.py` and `tests/test_bst_stroke_classifier.py`: the new read-only tooling added to their isolation allow-lists. The transitive guarantee is unchanged: no production module imports `src.stroke_doubles` or `src.stroke_bst`.
- `scripts/contact_stroke_tests.py`: the two new suites added to the regression list.

**Two tool-hygiene changes** came out of the existing guards, rather than weakening them:

- docstrings saying "downloads nothing" were reworded, because the doubles package bans the word in its network scan;
- the S² module was added to BST's doubles-layer allow-list, because it reads BST's label lists.

## 5. Commands and outcomes

```
.venv313/Scripts/python.exe -X utf8 scripts/doubles_dataset_inspect.py --write
    exit 0; BFMD doubles 7 / 634 / 5,450, hitter 0, stroke 0; FineBadminton 70 files, all SINGLES, 2,066 / 20,757; S² 3 / 207 / 1,907
.venv313/Scripts/python.exe -X utf8 scripts/s2_doubles_inspect.py --write
    exit 0; source verified at c9168210
.venv313/Scripts/python.exe -X utf8 tests/test_doubles_dataset_inspection.py     7 passed, 0 failed
.venv313/Scripts/python.exe -X utf8 tests/test_s2_doubles_dataset.py             12 passed, 0 failed
.venv313/Scripts/python.exe -X utf8 tests/test_doubles_stroke_classification.py  35 passed, 0 failed
.venv313/Scripts/python.exe -X utf8 tests/test_bst_stroke_classifier.py          36 passed, 0 failed
```

## 6. Full regression

**Run `datasets4_RUN_20261012T185907`:** `scripts/contact_stroke_tests.py run` (`.venv313`, Python 3.13.14), 18:59–20:24 IST. Exactly one run; nothing else was launched while it ran.

| | result |
|---|---|
| verdict (`scripts/contact_regression_record_check.py`) | **`VALID_PASS`**; the known-invalid control record still fails (`INVALID_INCOMPLETE`) |
| modules | 63 / 63 executed (the 61 before + the two new suites); 0 incomplete; 0 startup crashes |
| tests | 3,012 passed, 4 failed. The 4 are the pre-existing baseline failures: `bfmd_contact_recall` test_24, `rally_segmentation` test_48, `stroke_inference` online-checkpoint check, `stroke_model_training` test_11 |
| new failures | **0** (47 existing modules compared) |
| release gates | `regression_tests` PASS; release state `INTEGRATED_DISABLED` (unchanged); the owner / data gates still FAIL or NOT_RUN |
| rollout gate | live state `LEGACY_ALL_OFF`, no violations |
| protected files | `dashboard_wiring_protection.py compare doubles3_after datasets4_after`: 59 compared, **0 changed**; live fingerprint identical; manifests OK; git HEAD unchanged |
| readiness baseline | `outputs/stroke_classification/baselines/after_datasets_round4_20261012.json` |

**Record:** `outputs/contact_stroke/regression_history/datasets4_RUN_20261012T185907/`. It is now `CURRENT_RUN`, superseding `doubles3_RUN_20261012T173233`, which stays valid for the round-2/3 code.
