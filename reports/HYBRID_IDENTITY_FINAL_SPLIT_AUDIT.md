# Hybrid identity: final split audit

**Verdict: NO INDEPENDENT FINAL TEST EXISTS.**

- **The declared final test is not independent of development.** Clip `v4_test_compilation_900` comes from the same source video as three development and validation clips.
- **No clip has human ground truth.**

A final test needs new footage from a source used nowhere else, labelled by the human process in `HYBRID_IDENTITY_HUMAN_GROUND_TRUTH.md`. Reusing this split and calling it independent is refused.

## 1. Lineage manifest [MEASURED]

`python scripts/hybrid_identity_lineage.py` writes two files to `outputs/hybrid_identity/lineage/`:

- `LINEAGE_MANIFEST.json` (sha256 `a26fed8c…`);
- `FINAL_SPLIT_AUDIT.json` (sha256 `a9ed3c60…`).

Every field is read from files or hashed: the clip registry, perception metadata, analysis and frame records, ground-truth files and rights registries. The source video sha256 is computed over the whole file.

| clip | split / use so far | source group (sha256[:12]) | range in source | annotation | rights |
|---|---|---|---|---|---|
| upload_85833c4c32 | DEVELOPMENT: policy v1–v4 designed on it | f274affa4d4f | 0–120 s | model-made | NEEDS_HUMAN_RIGHTS_REVIEW |
| v4_dev_compilation_120 | DEVELOPMENT | f274affa4d4f | 120–300 s | none | NEEDS_HUMAN_RIGHTS_REVIEW |
| heldout_compilation_560 | CONSUMED_VALIDATION | f274affa4d4f | 560–740 s | model-made | NEEDS_HUMAN_RIGHTS_REVIEW |
| **v4_test_compilation_900** | **declared FINAL_TEST**, never read by the hybrid work | **f274affa4d4f** | 900–1080 s | none | NEEDS_HUMAN_RIGHTS_REVIEW |
| v4_val_ashith_140 | VALIDATION | ace52375cd24 | 140–320 s | none | NEEDS_HUMAN_RIGHTS_REVIEW |
| heldout_ashith_1000 | CONSUMED_TEST, then the policy-v4 validation clip | ace52375cd24 | 1000–1180 s | model-made | NEEDS_HUMAN_RIGHTS_REVIEW |
| upload_acde4ff912 | REGRESSION, known failure | 8a92b8d4b568 | 0–10 s | model-made | NO_RIGHTS_RECORD |
| upload_0e46ae10d1 | REGRESSION, singles | a7fda09d8f8d | 0–10 s | model-made | NO_RIGHTS_RECORD |
| video5_s0 | REGRESSION, singles | ea675ebaca6c | 0–25 s | model-made | NO_RIGHTS_RECORD |

**Match ID: UNKNOWN for every clip.** No match or player registry exists. f274affa is a highlights compilation from one tournament ("AKSHAN SHETTY_ YONEX SUNRISE ALL INDIA RANKING RAJAMUNDRY 2025", from the file name, unverified), so it can contain several matches with the same players.

## 2. Independence rule

This rule was fixed in the script before any new footage exists:

> A FINAL test clip is independent only if its source video (sha256) is used by no development, validation, regression or trial clip.

Players, venue and match cannot be compared, because nothing records them. A clip that passes the rule is therefore "source-independent", not proven player-independent.

| final-test clip | shares its source with | verdict |
|---|---|---|
| v4_test_compilation_900 | upload_85833c4c32, heldout_compilation_560, v4_dev_compilation_120 | **NOT_INDEPENDENT** |

**[INFERRED] Why the 0 s time overlap does not rescue it:** the four f274affa ranges never overlap in time. But a single-player highlights compilation shows the same people throughout. A policy tuned on 0–300 s and 560–740 s has effectively seen the test's players, kit and venue.

**The ashith group** (ace52375) is consumed too. heldout_ashith_1000 became the policy-v4 validation clip, so it cannot be promoted to a final test.

## 3. What a valid final test needs

1. **New doubles footage** from sources not in the table above.
   - The owner must confirm the rights and the depicted players' consent before anyone labels or watches it.
   - Today `footage_rights_declaration.json` and `first_party_recording_consent.json` are both EMPTY.
2. **A frozen final split.**
   - The GT system's split (`scripts/identity_gt.py split --freeze`) is frozen BEFORE anyone sees its labels.
   - The new sources are assigned whole to FINAL_EVALUATION. No source is ever split across development and final.
3. **Human ground truth** on it (`HYBRID_IDENTITY_HUMAN_GROUND_TRUTH.md` §6).
4. **One scoring run** of the frozen release candidate, with the release limits in `HYBRID_IDENTITY_RELEASE_GATES.md`.

The sizes and diversity this footage needs are in `HYBRID_IDENTITY_DOUBLES_CALIBRATION.md` §3.

**Gate effect:** R13 (final benchmark) stays BLOCKED, and the GT system's G20 (final evaluation split frozen) stays FAIL.
