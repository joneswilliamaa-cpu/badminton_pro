# S² Doubles: audit, label mapping, alignment and training readiness

**Date:** 2026-10-26. **Final status: `S2_AUDIT_BLOCKED_RIGHTS_UNRESOLVED`**, with training also blocked on independent matches, video, contact timing and label approval.

Audit only. No video was fetched, decoded or hashed. No checkpoint was loaded, nothing was trained, and the source CSVs were not modified.

## 1. Local files and matches

| copy | commit | contents |
|---|---|---|
| `%LOCALAPPDATA%\badminton_pro\external_datasets\S2DoublesDataset` (the pinned clone the project's adapter accepts) | `c9168210` (2023-04-17), equal to the **remote HEAD today** (`git ls-remote`) | 217 CSV files, `README.md`, `doubles_court.png`; **0 video files** |
| `badminton_dataset/raw/s2_doubles/S2DoublesDataset` (older unpinned copy) | same files | refused by the adapter (`SOURCE_INSIDE_THE_REPOSITORY`) |

The 3 matches are men's doubles: `s2_m001`, `s2_m002`, `s2_m003`.

- **Annotation-only data.** The README says the videos "could be fetched from BWF YouTube channel"; no per-match video reference is published.
- **Hashes:** all 217 annotation CSVs are recorded in `outputs/stroke_classification/audits/s2_20261026/s2_annotation_audit.json`, which holds no names.

## 2. Authorisation and provenance

| question | evidence | status |
|---|---|---|
| author and source | HuangYuHsien/S2DoublesDataset (GitHub), S²-Labeling doubles method | documented |
| annotation-file permissions | **no LICENSE file** at the pinned commit; the README's "shared with the community to facilitate further research" is not a licence grant | **UNRESOLVED** |
| underlying video source and rights holder | BWF YouTube broadcasts; rights held by BWF; no grant in the project's records. The project's BWF determination (`reports/bfmd_rights_assessment.md`) treats such footage as LICENSE_BLOCKED for production. | **UNRESOLVED / BLOCKED** |
| storage, research, training, evaluation, publication of metrics, redistribution | not addressed by any document | **UNRESOLVED** for each |
| restrictions and expiry | none stated | — |
| covers the local files? | nothing to cover them | **UNRESOLVED** |
| project records | no rights-review or permission ledger exists; the rights registry has no S² entry | none |

**Your statement that permission is available.** It is a reason to collect the evidence; it is not a record. To make it effective:

1. Provide the written permission, naming the dataset or its authors, and **separately** the video rights holder (BWF) if the video is to be used.
2. A **registered reviewer** records it through the project's rights-review mechanism, stating the uses covered (storage, annotation, training, evaluation, publication) and an evidence reference.
3. The S² adapter's own gate (`s2_dataset.require_use`) blocks `train` and `evaluate` until the owner approves a change to it.

Until then, everything requiring permission stays stopped. Only metadata inspection, which the adapter allows, was done.

## 3. Hitter IDs

| match | A | B | C | D | missing or malformed |
|---|---|---|---|---|---|
| s2_m001 | 160 | 171 | 147 | 184 | 0 |
| s2_m002 | 159 | 189 | 181 | 158 | 0 |
| s2_m003 | 166 | 113 | 149 | 130 | 0 |

- **A–D are match-local player identities, not court sides.** `Match.csv` defines A and B as the winning team's players and C and D as the losing team's. Court sides change between sets; the adapter derives side from `RallySeg` Up/DownCourt and cross-checks it, with 0 mismatches.
- **Stable within each match.**
- **Not the project's P1–P4.** No document maps A–D to P1–P4. Any mapping is per match and must be recorded explicitly. A–D does carry team membership (AB versus CD), which P1–P4 in the app does only through the team map.
- **Names exist in the source** (Match.csv, RallySeg). The adapter replaces them in memory, and nothing written in this audit contains a name.

## 4. Stroke labels and the proposed mapping

`ball_type` is a **stroke type**. `server` is a **shot role**, not a stroke: 1 serve, 2 any rally shot, 3 the rally's last shot, whatever its type. Every `server`=1 row is a serve-type `ball_type`. The 2/2/5 serves per match with `server`=3 are serves that ended the rally, which explains why serve labels (69/69/69) outnumber `server`=1 rows (67/67/64).

**Serve versus serve-return is settled for S².** A serve is a serve stroke (short or long serve). The return of serve carries its own stroke label (push, net shot, lift, …). Unlike BFMD, S²'s serve never includes the return.

| source label | gloss | m001 | m002 | m003 | total | proposed target | confidence |
|---|---|---|---|---|---|---|---|
| 網前小球 | net shot | 94 | 153 | 143 | 390 | net_shot | DIRECT |
| 平球 | drive | 117 | 119 | 127 | 363 | drive | DIRECT |
| 挑球 | lift | 75 | 114 | 72 | 261 | lift | DIRECT |
| 殺球 | smash | 81 | 92 | 71 | 244 | smash | DIRECT |
| 推撲球 | push / rush (merged) | 84 | 93 | 46 | 223 | — | **UNRESOLVED** |
| 發短球 | short serve | 58 | 54 | 61 | 173 | serve | DIRECT |
| 切球 | drop (cut) | 12 | 44 | 18 | 74 | drop | DIRECT |
| 防守回抽 | defensive drive | 38 | 0 | 0 | 38 | drive | VARIANT |
| 發長球 | long serve | 11 | 15 | 8 | 34 | serve | DIRECT |
| 放小球 | net drop | 27 | 0 | 0 | 27 | net_shot | VARIANT |
| 擋小球 | block | 22 | 0 | 0 | 22 | — | **UNRESOLVED** |
| 小平球 | small drive | 19 | 0 | 0 | 19 | drive | VARIANT |
| 長球 | clear | 4 | 3 | 12 | 19 | clear | DIRECT |
| 防守回挑 | defensive lift | 12 | 0 | 0 | 12 | lift | VARIANT |
| 後場抽平球 | rear-court drive | 8 | 0 | 0 | 8 | drive | VARIANT |

**Notes:**

- **The proposal is a data file,** `config/s2_label_mapping.proposed.json` (`PROPOSED_NOT_APPROVED`). Every entry requires the owner's taxonomy approval, and the events keep the source labels verbatim. Existing S² test 02 still enforces that the adapter never maps labels.
- **Match 1 uses 15 labels; matches 2 and 3 use 9.** The six labels found only in match 1 (126 shots) are finer variants. Their targets assume the other matches folded them into the coarse labels, which is itself undocumented.
- **Push/rush (223) and block (22) stay unresolved.** Push/rush is also an open taxonomy question in the project.
- **Short and long serve both map to `serve`,** so the short/long distinction is lost under the draft's single serve class.

## 5. Timestamps and contact frames

- **Integrity:** 0 missing, 0 negative, 0 inverted, 0 duplicate starts, 0 non-monotonic, and 0 shots outside an annotated rally. One zero-length shot in m002 is marked `INVALID_ANNOTATION`.
- **Meaning:** `start_frame` is the "shot start time" and `end_frame` the "shot end time" (README). The median interval is 17–18 frames, about 0.6 s at the declared 30 fps. These are shot boundaries, **not contact frames**.
- **Contact timing:** `start_frame` is plausibly near the hit, but this can only be checked against video. Every record is `CONTACT_TIMING_UNVERIFIED`.
- **Frame base and fps:** the README declares 30 fps. Frame numbers start above 10,000 (minimum 10,554), consistent with frames of the full broadcast. Whether numbering starts at 0 or 1 cannot be determined without video.
- **The shuttle track** (`tracknet/*.csv`) uses rally-relative frame indices, which the adapter already handles.

## 6. Video availability and alignment

| match | video held | fps, duration, size | alignment |
|---|---|---|---|
| s2_m001, s2_m002, s2_m003 | **no** (none in either copy; no per-match URL) | unknown | **not checkable** |

Fetching the videos would mean acquiring BWF broadcasts, which needs a rights decision the project does not have. No sample of contact annotations could be checked against frames.

**What the annotations alone could support.** They include all four players' foot positions (court-projected), the shuttle track (pixels), hit and landing points, backhand and hit-height flags. That could support a **position-and-shuttle** classifier. It cannot support the project's existing classifier, which needs the hitter's **pose** (51 of its 104 features are pose, plus 16 joint coordinates), and S² has no pose.

## 7. Eligibility manifest

Manifest `outputs/stroke_classification/s2_eligibility/manifest_bdf0b7bc1d9b.json` (`s2_eligibility/1`; content sha256 `bdf0b7bc…`). It is written once and never overwritten.

Each record keeps its provenance, match, set, rally, hitter, frame interval, verbatim label, gloss, proposed target, mapping confidence, one primary status, and its other issues as secondary flags. Primary status takes the **first** issue in this precedence:

`EXCLUDED` > `INVALID_ANNOTATION` > `RIGHTS_UNRESOLVED` > `VIDEO_MISSING` > `LABEL_MAPPING_UNRESOLVED` > `CONTACT_TIMING_UNVERIFIED` > `ELIGIBLE_CANDIDATE`

| primary status | records |
|---|---|
| EXCLUDED (the one m002 rally the source flags as a video problem) | 11 |
| INVALID_ANNOTATION (the zero-length shot) | 1 |
| RIGHTS_UNRESOLVED | 1,895 |
| VIDEO_MISSING, LABEL_MAPPING_UNRESOLVED, CONTACT_TIMING_UNVERIFIED (as primary) | 0 (as flags: 1,907 each) |
| **ELIGIBLE_CANDIDATE** | **0** |

## 8. Match-level splits

**Matches 1 and 2 share players,** so they form one independent group. There are **2 independent groups**: {m001, m002} with 1,337 valid records and {m003} with 558. The approved minimum is 3, so the result is **`TRAINING_BLOCKED_INSUFFICIENT_INDEPENDENT_MATCHES`**.

No split is proposed, because none can be independent:

- Three matches would give only one match per split even if all were independent, which is weak evidence of generalisation.
- Here even that is impossible: m001 and m002 cannot go to different splits.

**Descriptive class counts per group** (valid records, proposed mapping; not eligible today):

| class | {m001, m002} | {m003} |
|---|---|---|
| drive | 300 | 127 |
| net_shot | 273 | 143 |
| lift | 197 | 72 |
| smash | 171 | 71 |
| serve | 137 | 69 |
| drop | 54 | **18** |
| clear | **7** | **12** |
| unresolved (push/rush; block) | 176; 22 | 46; 0 |

`clear` is below 30 even in the whole dataset (19), and `drop` is below 30 in m003.

## 9. Training compatibility and plan (not started)

**Compatibility:**

- **The existing classifier** consumes 31-frame windows of 104 hitter-centric features, including pose. S² has no pose and no video to extract it, so it is **incompatible** with that model as it stands.
- **Hitter identity** remains a separate attribution stage. The classifier itself does not need P1–P4.
- **Event definitions differ.** S² shot start and end are not the contact frame the window centres on, so they are unverified.
- **A position-and-shuttle model** would be a different, new model, needing a design decision before any training.

**Plan, to apply only after the blockers clear:**

| step | what |
|---|---|
| data | the eligibility manifest as the only source of training records (primary status `ELIGIBLE_CANDIDATE`) |
| loader | the existing S² adapter events, joined to the manifest by `event_id` |
| inputs | the agreed representation: pose windows (needs video), or position + shuttle (annotations) |
| targets | the approved taxonomy; unresolved labels excluded and counted, never forced |
| splits | at least 3 **independent** groups, assigned whole and recorded before training |
| preprocessing and augmentation | fitted on training data only |
| model selection | on the validation group only |
| test | the held-out group, read once |
| metrics | macro-F1, per-class precision, recall and F1, confusion matrix, per-match results, with the approved minimum (30 events per reported class) |
| reproducibility | seeds, manifest hash, code revision, checkpoint provenance |
| failure conditions | any blocker in §10 still open; any reported class below 30; any shared player across splits |

## 10. Blockers, in order

1. **Rights:** annotation licence and video rights, recorded through the rights-review mechanism.
2. **Video** of the three matches, or another lawful feature source, with alignment checked on a documented sample.
3. **Contact timing** verified against video.
4. **Taxonomy and mapping approval,** including push/rush and block, and clear's low count.
5. **Independent matches:** at least one more independent group. More matches are needed in any case for a meaningful test.

## 11. Files changed, tests, regression, rollback

Backups are in `outputs/stroke_classification/rollback/s2_audit_20261026/before/`.

| file | change |
|---|---|
| `src/stroke_doubles/s2_eligibility.py` | new: manifest, precedence, split plan, write-once |
| `config/s2_label_mapping.proposed.json` | new: proposed mapping, not approved |
| `scripts/s2_doubles_inspect.py` | `--eligibility` mode added (LF kept) |
| `tests/test_s2_doubles_dataset.py` | tests 13–18 added (LF kept) |
| `outputs/stroke_classification/audits/s2_20261026/s2_annotation_audit.json`, `outputs/stroke_classification/s2_eligibility/manifest_bdf0b7bc1d9b.json` | new outputs |

**Tests:**

- The S² suite passes **18/18**: hitter parsing, explicit mapping and ambiguous-label rejection, interval validation, precedence, rights and video blocking, match-level splits and minimums, reproducible write-once manifests, no file access during building, and the real clone.
- **Mutants:** 15/15 killed.
- **Isolation suites** (BST 36, doubles 35, research 18, court-side 10 + 10, training readiness 15, dataset inspection 7) pass under the guard, with **0 access attempts**.
- **Full regression:** §12.

**Rollback:**

1. Copy the two backups over their files.
2. Delete the new module, the mapping file and the two output files.
3. Point `CURRENT_RUN` back to `ablan21_RUN_20261026T035313`, and copy that run's `test_results.json` to `outputs/contact_stroke/test_results.json`.

Unchanged throughout: the adapter (disabled), TRAINING_BLOCKED, INTEGRATED_DISABLED, LEGACY_ALL_OFF, frozen and fingerprinted files, and all rights records.

## 12. Regression

Guarded full regression `s2audit22_RUN_20261026T095250`, compared with `ablan21_RUN_20261026T035313`:

| measure | result |
|---|---|
| verdict | **VALID_PASS** |
| modules | 73 of 73 |
| tests | 3,255 → **3,261** passed (+6: S² tests 13–18) |
| failures | 4 failed, the same pre-existing four |
| new failures | **0** |
| restricted-video guard | 114 guarded processes, **0** attempts |

It is now `CURRENT_RUN`.

**File hashes (sha256):**

| file | hash |
|---|---|
| `scripts/s2_doubles_inspect.py` | `55decaac16a6…` → `566ba86ac917…` |
| `tests/test_s2_doubles_dataset.py` | `cfaccfb402e3…` → `db33a708c1ff…` |
| `src/stroke_doubles/s2_eligibility.py` | new, `1b540a6a6be9…` |
| `config/s2_label_mapping.proposed.json` | new, `85254f54bda4…` |
| `outputs/stroke_classification/audits/s2_20261026/s2_annotation_audit.json` | new, `06e6736fa5aa…` |
| `outputs/stroke_classification/s2_eligibility/manifest_bdf0b7bc1d9b.json` | new, `0ab008cf534d…` |

