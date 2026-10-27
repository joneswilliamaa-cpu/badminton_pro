# Reference-assisted annotation

**Version:** 1 (2026-10-21). **Scope:** a **Reference Suggestions** panel that uses the doubles datasets already on disk as references while a person annotates.

**What the panel can and cannot do.** It cannot label all four players automatically, and nothing on disk would let it:
- No reference on disk carries a four-player hitter for any video the app can open.
- The one source with four-player hitters (S²) has no video.
- The source with video (BFMD doubles) has no hitter, and its bytes are refused by the rights gate.

What the panel does: it offers references that are bound to the exact bytes of the video being annotated, says where each came from and how it was matched, and leaves every decision to a person who has looked at the frames.

- No dataset was downloaded and no restricted video was decoded or read.
- No rights, consent, permission or approval record was created or changed.
- `TRAINING_BLOCKED`, `INTEGRATED_DISABLED` and `LEGACY_ALL_OFF` are unchanged.

## 1. The references on disk, and whether each can be linked to exact bytes and frames

| | S² Doubles | BFMD doubles | FineBadminton-20K |
|---|---|---|---|
| where | `%LOCALAPPDATA%\badminton_pro\external_datasets\S2DoublesDataset` (verified at pinned commit c9168210) | `dataset/BFMD_data/annotations/hits_doubles/` (7 Label Studio exports) | `badminton_dataset/raw/finebadminton/annotations/` (70 files) |
| events read | 1,907 shots | 5,450 hits | 20,757 hits |
| format | doubles | doubles | **singles** |
| video | **none in the source** | 7 files on disk | 29 of 70 on disk |
| link to video bytes | **impossible** | **verified through a project record:** the content-hash index (`registered_video_hashes.json`, built by `scripts/build_registered_video_hashes.py`) holds the sha256 of each `videos_doubles/<stem>.mp4`, joined by `sha256(stem)[:12]`. All 7 exports bind to exactly one sha256; no video byte is read here | none: no project record binds its files to bytes |
| frame meaning | shot start (`start_frame`), not contact | Label Studio timeline start, as the project's BFMD adapter reads it. **Not checked against decoded frames** | hit start frame |
| hitter | A–D on every shot (S²'s own slots for its own match) | **none** | court half only (top/bottom), **never a player** |
| stroke | 15 source labels, every shot | 926 labels, all in one match. Each is linked to the hit that starts on the same frame: all 943 of that match's labels start on the frame of exactly one hit. 17 are empty | hit types |
| record ids | `s2:<match>:set<n>:r<rally>:b<shot>` | `bfmd_d_<hash>:hit:<region id>` (no names) | `fb_<hash>:r<n>:h<n>` |
| restrictions | the adapter allows inspection only; no licence | research-only, LICENSE_BLOCKED | singles; research-only |

S² matches (2022) and BFMD doubles matches (2023–24) are never the same match, so no label crosses between them.

## 2. How a reference becomes a suggestion, and what a person does with it

**Alignment (`references.py`).** A reference is offered for the current video only when all four conditions hold:
- **traceable:** dataset, record id, a known binding method and its evidence are all present;
- **same bytes:** the binding's sha256 equals the current video's sha256;
- **in range:** its frame is an integer inside the current video;
- **doubles:** singles data never feeds four-player suggestions.

Everything else is counted as UNALIGNED, with the reason (`NO_VIDEO_IN_SOURCE`, `BOUND_TO_OTHER_VIDEO_BYTES`, `FRAME_NOT_IN_THIS_VIDEO`, `SINGLES_DATA_NOT_FOR_FOUR_PLAYER_SUGGESTIONS`, `NOT_TRACEABLE`). None of its labels is shown against, or applied to, the video.

**Candidates.** For each aligned reference the panel shows:
- the contact frame;
- the reference's own hitter slot, or "none";
- the stroke source label, verbatim;
- a draft-taxonomy candidate, only when the names are equal after normalising case and separators (`EXACT_NAME_AFTER_NORMALISATION`). Push, block, net kill, press down and every S² term get no candidate.

Each row also names the source dataset, the record id, how it was matched, and the uncertainty notes.

**Decisions.** A person chooses one of five:
- **Accept** or **Correct:** allowed only after ticking "I looked at the frames around this reference and verified what I accept". The panel shows those frames. Both create a DRAFT event with origin `REFERENCE_SUGGESTED`, which still needs the person's hitter and stroke confirmations before it can be submitted.
- **Reject** or **Unknown:** a note is required; nothing is created.
- **Unresolved:** nothing is created.

**Re-deciding.** A decision that created no event can be changed later. Once an event exists, the event workflow takes over.

**Kept apart and audited:**
- The decision record (`review_records`, kind `REFERENCE_DECISION`) keeps a copy of the reference exactly as suggested, the person's values, the verification flag, the note and the event id.
- The event's `source_refs` keeps the reference's own label (`reference_label`, with `verified: false`).
- Every decision and every change is in the audit chain (`REFERENCE_ACCEPT` … and `CREATE_FROM_REFERENCE`).

**Safeguards:**
- The panel appears only on the Annotate tab, which exists only after the rights gate passes. A reference never grants access.
- Every decision re-runs the gate and the person check.
- Blind mode hides the panel.
- Export marks every reference-derived event `REFERENCE_SOURCE_NOT_CLEARED_FOR_TRAINING:<dataset>`.
- The demo's practice references are synthetic examples, marked as such, and practice exports stay training-ineligible.

## 3. What is possible today, and what is blocked

| reference | suggestions possible | blocked by |
|---|---|---|
| S² (1,907) | none, on any video | no video in the source. Its four-player hitters and strokes are available for inspection and reference analysis only |
| BFMD doubles (5,450) | only on the exact bytes of the 7 BFMD doubles files. There it would offer 5,450 contact timestamps, **0 hitters**, and 756 stroke candidates in its one labelled match (170 with no draft label, 17 empty) | **the rights gate refuses those 7 files** (research-only, LICENSE_BLOCKED), so in practice no BFMD suggestion can appear |
| FineBadminton-20K (20,757) | none | singles; a court half is not a player |
| the app's real videos (9 distinct fingerprints) | **0 aligned** | none of these bytes appear in any reference source |
| synthetic demo | 3 practice references (frames 20, 47, 74); one more is outside the video and one is bound to other bytes | practice only |

## 4. Tests and checks

| check | result |
|---|---|
| app suite, `python -X utf8 four_player_annotation/tests/test_four_player_annotation.py` | **47 passed, 0 failed** (41 before; tests 42-47 added) |
| app suite, pytest | **47 passed** (56.6 s) |
| `four_player_annotation/tests/mutation_check.py` | **158 of 158 mutants detected**; the unmodified copy passed 47 of 47; nothing left behind. The 18 new mutants cover: other bytes accepted, frame outside the video, singles allowed in, untraceable shown, singles / invalid slot kept, loose stroke-name matching, ambiguous frame given a stroke, ambiguous hash-index binding, acceptance without looking, a correction that changes nothing, reject without a note, an accepted reference re-decided, the reference dropped from the decision and from the event, a decision without the gate, an export without the reference reason, blind mode, the verification box ignored |
| related regression modules (run standalone) | `test_s2_doubles_dataset` 12, `test_doubles_dataset_inspection` 7, `test_four_player_training_readiness` 15, `test_four_player_event_adapter` 17, `test_four_player_stroke_adapter` 16, `test_doubles_stroke_classification` 35, `test_stroke_readiness_gates` 16, `test_stroke_annotation_governance` 28, `test_footage_rights_gate` 93: **all passed** |
| full regression | **not run**: no shared module (`src/`, `scripts/`, `config/`) changed; every edit is inside `four_player_annotation/`, which no regression module imports |
| live check (own instance, 127.0.0.1:8545, redirected config and demo folder) | a refused real video shows no reference panel and no image. In practice mode, the panel and the unaligned counts are shown, the frames around the chosen reference are captioned with their times, Accept without the box is refused (`VISUAL_VERIFICATION_REQUIRED`), and with the box it creates the draft event and marks the reference decided. 0 console errors; no real store; server stopped; the user's own 8535 server was left alone |

## 5. Confirmations

| check | result |
|---|---|
| restricted video decoded or read | **none**. `references.py` reads label files and the content-hash index only (test 45 checks its source); the panel exists only after the rights gate passes; the BFMD files were never opened |
| record hashes (27: rights, consent, permission and approval logs, taxonomies, checkpoints, flags, owner documents) | **none changed** |
| approvals, consent, rights decisions, permission entries | **none created**; the ledgers that would hold them are still absent |
| protected files (`compare reference_assist_before reference_assist_after`) | **59 compared, 0 changed**; live fingerprint identical; HEAD unchanged (`bb4363a`) |
| baseline (`before_` vs `after_reference_assist_20261021`) | all 13 sections identical; `LEGACY_ALL_OFF`, 0 rollout flags on, stroke classification `enabled: false`; audit anchors OK, anchor folder absent |
| release / training | `INTEGRATED_DISABLED`; `TRAINING_BLOCKED`, `training_started: false` (readiness `--check` exit 3) |
| rights gate | verdicts, reasons and checks identical for all 10 fingerprints before and after; demo world unchanged |
| git status (all files) | new: `four_player_annotation/references.py`; this report and the rollback snapshot were written after the check |

## 6. Limitations and owner decisions

- **BFMD frame alignment is the source's.** The indices are not checked against decoded frames, so a person must verify on the frames, which the panel requires.
- **Reference hitter slots are the source's own numbering,** not this video's slot map. Accepting copies the letter; correcting changes it.
- **Stroke candidates are exact name matches against the draft taxonomy,** which is not approved. Mapping push, block, net kill, press down or S²'s finer terms is an owner decision.
- **No reference source has a permitted use for training,** and no mechanism to clear one exists.
- **To make BFMD references usable,** its videos would have to pass the rights gate; they are LICENSE_BLOCKED. To make S² usable, its source videos (BWF broadcasts, also licence-blocked) would be needed. Neither is available, so for real footage the panel stays a reference counter until first-party, rights-cleared doubles footage exists.

## 7. Rollback

Copy the byte-exact backups in `outputs/stroke_classification/rollback/reference_assist_20261021/before/` over their files (every hash is in `SNAPSHOT.json`), then delete `four_player_annotation/references.py` and this report.

A store written after this change may hold `REFERENCE_SUGGESTED` events and `REFERENCE_DECISION` records. Older code flags such events as having an unknown origin.
