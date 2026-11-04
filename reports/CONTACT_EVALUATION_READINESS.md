# Contact evaluation readiness

**For:** the project owner, and whoever will run the independent evaluation.

**Date:** 2026-10-11. This replaces the version of 2026-10-10.

**Status: `BLOCKED`, and `PREDICTIVE_EVALUATION_BLOCKED`.**

- **Not run:** no independent evaluation can run, and none was run.
- **Not done:** nothing was trained or calibrated.
- **Not claimed:** no accuracy improvement for singles or doubles.

**The checks, re-run today (read-only):**

| command | result |
|---|---|
| `python scripts/contact_evaluation_dataset_check.py` | exit 1, **BLOCKED**: `NO_FROZEN_EVALUATION_MANIFEST`, plus six unmet prerequisites (footage, people, dataset, exclusion, separation, authorisation) |
| `python scripts/contact_evaluation_readiness.py` | exit 1, **NOT_READY**. Plan and scoring are met; the other six are not |
| `python scripts/contact_training_data.py gate` | **BLOCKED** for all 5 sources; 0 training authorisations |

## 1. The data-usage registry and the annotation workflow, audited

**Data-usage registry:** `outputs/contact_stroke/data_usage_registry.jsonl`.

- **Integrity:** 6 entries, append-only, and the hash chain verifies (`data_usage.verify_chain()` → no problems).
- **Coverage, by unit:**
  - **BFMD singles:** 12 matches, DETECTOR_TRAINING.
  - **BFMD doubles:** 30 units CONSUMED_FINAL_TEST and 31 DEVELOPMENT, across 7 matches.
  - **High Serve (FineBadminton):** 181 units CONSUMED_FINAL_TEST and 8 DEVELOPMENT, across 34 videos.

**A gap, closed this round.** The registry keys BFMD units by **match name** and High Serve units by **content hash**. A renamed copy of consumed BFMD footage would therefore not be caught by name.

- **The fix:** `scripts/build_registered_video_hashes.py` builds `outputs/contact_stroke/production_readiness/registered_video_hashes.json`, a **content-hash index of all 53 registered videos**.
- **What it holds:** the sha256, the registry source and the usages. It stores no names and no paths, and has 0 missing files.
- **How it is used:** the dataset check refuses any held-out video whose **content** appears there (production-readiness test 02).

**Annotation workflow** (`CONTACT_ANNOTATION_PROTOCOL.md`, `contact_annotation_protocol/2`): the protocol requires two blind passes, interval marking and adjudication.

- **What protocol v2 lacks:** it records **"hitter side" (NEAR / FAR / UNSURE)**, a court half. In doubles a half holds two people, so it cannot support attribution accuracy.
- **What else is missing:**
  - the v2 annotation tool, which needs PyAV timestamps, blind passes and adjudication;
  - the people: `config/reviewer_registry.json` has 1 active reviewer and 0 with `contact_annotation` or `contact_adjudication`.

## 2. Rights and consent: checked per video

**Every video in an evaluation manifest must carry these** (`evaluation_manifest.validate`):

| field | requirement | refused with |
|---|---|---|
| `rights.declaration_ref` | a declaration in `config/footage_rights_declaration.json`, made by the person who obtained the footage (the agent writes none) | `RIGHTS_MISSING:declaration_ref` |
| `rights.basis` | the rights basis (for example owned recording, licence) | `RIGHTS_MISSING:basis` |
| `rights.consent_ref` | **participant consent from every depicted player**. A licence cannot convey it (memory `participant-consent-blocker`) | `RIGHTS_MISSING:consent_ref` |
| `rights.permitted_use` | must include `EVALUATION` | `RIGHTS_NOT_PERMITTED_FOR_EVALUATION` |
| `rights.declared_by` | who declared it | `RIGHTS_MISSING:declared_by` |

**Today `config/footage_rights_declaration.json` holds 0 declarations.** Every candidate source on disk is research-only (BFMD, BWF), consumed, or has no record.

## 3. Independent annotation and adjudication

**Per video, the manifest must name** (all enforced):

- **two distinct annotators**, each ACTIVE in the reviewer registry with scope `contact_annotation`;
- **a third, distinct adjudicator** with scope `contact_adjudication`;
- **the protocol version**;
- **the sha256 of each pass file and of the adjudicated file.**

**Disagreement handling** (protocol v2): the two blind passes are compared at ±5 frames (166.7 ms at 30 fps). The adjudicator resolves every unmatched or conflicting event without seeing the model's output. The adjudicated file is the reference.

**Registering people is the owner's action.** The agent registers no reviewer.

## 4. Hitter identity labels (required for doubles attribution)

**A new label schema, `contact_hitter_label/1`, with its validator:**

- per contact: `contact_ref`, `video_sha256`, `frame`, `annotator`, `pass` (1, 2 or ADJUDICATED);
- `hitter.kind` is `PERSON_BOX` (a box the **annotator draws** around the person who hit), `UNSURE` or `NOT_VISIBLE`;
- an optional `side`.

**The annotator never sees the tracker's ids or boxes,** so the label is blind to the model. At evaluation time only, the box is matched to the predicted track at that frame (`hitter_track_from_box`):

- IoU ≥ 0.5 with exactly one track → that track;
- two tracks → `AMBIGUOUS`, and the reference is excluded and counted;
- none → `NO_TRACK_MATCHES_THE_HITTER_BOX`, which counts as an attribution miss.

**Required for every doubles video in the attribution evaluation.** The manifest refuses one without it (`DOUBLES_ATTRIBUTION_NEEDS_HITTER_LABELS`).

**Decision needed from the owner:** adopt this as protocol v3, which extends v2, and have the annotation tool support drawing the box. Nothing in the frozen contact or stroke taxonomies changes.

## 5. Partitions, provenance and conventions

**Partitions** (`TRAIN` / `DEV` / `HELDOUT`):

- They are assigned by **group** (match or source), never by clip.
- A group in two partitions is refused, and so is a video listed twice.
- A HELDOUT video with **any** prior use in the registry or the hash index is refused: consumed final test, detector training or development.

**Per video, the manifest records:**

- content sha256 and a pseudonymous group;
- the **decoder and its version**;
- the **timebase**: `PTS` (presentation timestamps) or `INDEX_OVER_FPS`;
- the **timing class** (CFR / CFR_WITH_TIMESTAMP_JITTER / VFR_OR_GAPS from `timebase.timing_stats`);
- nominal fps and frame count;
- **camera cuts**, with the detector version;
- annotation versions and hashes;
- scored intervals;
- discipline.

**A VFR or gapped video must be annotated and scored on presentation timestamps** (`VFR_REQUIRES_PTS`). Five FineBadminton videos are VFR, with `frame / fps` drifting by up to 0.70 s.

**A manifest marked `template` is never accepted as a dataset.**

## 6. Event matching and the reported metrics

**Matching** (plan v1, frozen, sha `0c6b1098…`):

- one-to-one;
- greedy by smallest time difference;
- ±166.7 ms;
- inside scored intervals only;
- warm-up and context frames never scored.

**Reported** (`evaluation_manifest.metrics_with_ci`), every interval from a **match-cluster bootstrap** (10,000 resamples, seed 20261010):

| metric | definition |
|---|---|
| precision, recall, F1 | per event, after matching |
| false contacts per minute | false positives ÷ scored minutes |
| timing error | mean absolute error in frames; in ms where the timebase permits |
| abstention rate | `CONTACT_UNCERTAIN` / candidates |
| attribution accuracy | two forms: over attributed contacts, and with UNKNOWN counted wrong |
| known-player coverage | attributed ÷ matched references with a hitter label. **Always reported beside accuracy**, never blended |

**Strata, where sample sizes allow:** singles / doubles, serve / rally, camera cut in window, occlusion (`IDENTITY_SWAP_RISK`), shuttle-evidence quality.

**Comparison:** against the frozen production baseline (arm A).

**Acceptance.** The bar in `CONTACT_GROUND_TRUTH_FINAL.json`, copied into plan v1, **unchanged**:

- precision lower bound ≥ 0.80;
- recall lower bound ≥ 0.70;
- ≤ 2 false contacts per minute;
- the timing, abstention and dataset minimums.

**It is never re-set after results.**

## 7. What remains, in order (owner actions)

1. **Footage:** consented, rights-cleared, never-used footage, declared by the person who obtained it.
2. **People:** two contact annotators and an adjudicator, three different people, registered with scopes.
3. **Protocol:** adopt v3 with the hitter-box field, and build the blind v2/v3 annotation tool.
4. **Annotate, adjudicate and freeze** the dataset, then write the manifest. `contact_evaluation_dataset_check.py` must report `READY_FOR_INDEPENDENT_EVALUATION`.
5. **Authorise** consuming the held-out set once.
6. **Run once:** arms A (served baseline), B (`shot_consensus`), and alignment / attribution where labels allow.

**Until then, every contact figure in this project is a development diagnostic.**
