# Audit of reference-assisted annotation

**Version:** 1 (2026-10-22). **Scope:** an audit of `references.py`, the Reference Suggestions panel (`app.py`), reference decisions (`annotation.py`), the schema, export, the demo references and their tests; six defects fixed; a metadata-only investigation of BFMD's candidates; evaluation protocols.

- No restricted video was opened, decoded or read.
- No rights, consent, permission or approval record was created or changed.
- `TRAINING_BLOCKED`, `INTEGRATED_DISABLED` and `LEGACY_ALL_OFF` are unchanged.

## 1. Acceptance criteria

| criterion | status | evidence |
|---|---|---|
| no suggestion becomes an accepted label without human review | **holds** | Accept / Correct need the visual-verification tick and create only a DRAFT. Submitting needs the person's hitter and stroke confirmations; verification needs a different reviewer (tests 44, 46) |
| no cross-video label transfer without verified alignment | **holds** | suggestions are re-derived per decision for the exact sha256 and an in-range frame. BFMD binding now also requires the export to name the bound file (tests 42–44, 51) |
| no restricted video decoded or read | **holds** | the reference reader opens label files and the hash index only (test 45); the panel exists only after the rights gate passes (test 47) |
| reference-derived practice or draft events cannot enter training silently | **holds after fixes D1–D3** | schema validation plus an origin-based export rule; export reading re-derives ineligibility (test 48) |
| rights records and production flags unchanged | **holds** | § 8 |

## 2. Trace of one suggestion

| step | where | rule | test |
|---|---|---|---|
| load | `references.ReferenceIndex.load` | label files plus the content-hash index; no video | 42 |
| align | `references.alignment` | traceable; same sha256; frame in range; doubles only | 43 |
| display | `app._reference_panel` | only on the Annotate tab (after the gate); hidden in blind mode; unaligned references counted, never shown against the video | 46, 47 |
| decide | `AnnotationService.decide_reference` | gate and person re-checked; suggestion re-derived for these bytes; Accept / Correct need verification; Reject / Unknown need a note | 44 |
| persist | store `review_records` (`REFERENCE_DECISION`) and event `source_refs` | the reference kept apart; every change audited | 44, 50 |
| reload | reopen the store | decisions, events and history survive; the chain verifies | 50 |
| export | `export.build_rows` / `export.export` / `export.load` | invalid reference events refuse the export; valid ones are always ineligible; reading re-derives ineligibility | 45, 48 |

## 3. Defects found and fixed

| # | defect | consequence before the fix | fix | test / mutants |
|---|---|---|---|---|
| D1 | a `REFERENCE_SUGGESTED` event was valid with no reference source (or a reference source on another origin, or one marked verified) | after a hand edit or bad migration, it lost its reference barrier and still validated | schema: such an event carries exactly one well-formed, unverified reference and records suggestions shown; no other event carries one. Export adds the reference reason by origin **or** source | 48; 6 mutants |
| D2 | `export.load()` trusted the eligibility flag written in the file | an export edited to say "eligible" read back clean | reading re-derives: a synthetic or reference-derived record that claims eligibility, or lacks the reasons, is a problem | 48; 1 mutant |
| D3 | `decide_reference(ai_shown=False)` created an event claiming no suggestion was shown | its export lost `AI_SUGGESTIONS_WERE_VISIBLE_WHILE_LABELLING` | always `True`; the parameter removed | 48; 1 mutant |
| D4 | a reference-derived event with no hitter and no stroke could enter a blind two-pass sample | the person who accepted it had seen the reference's labels, so a blind pass could be anchored | `blind.create_sample` refuses it (`EVENT_DERIVED_FROM_A_REFERENCE`) | 49; 1 mutant |
| D5 | after an accepted reference's event was deleted or rejected, the reference was stuck | no re-decision; re-accepting would collide with the deleted event's fixed id | a decision whose event no longer stands can be re-decided; each attempt gets its own event id. The panel says so | 50; 2 mutants |
| D6 | BFMD `serve` gave a `serve` candidate on every hit carrying it | about 102 return-of-serve hits would have been suggested as serves (§ 5) | `serve` candidate only on a rally's first hit (`SERVE_LABEL_NOT_ON_A_RALLY_FIRST_HIT`) | 42, 51; 2 mutants |

**Also added:**
- **Binding check (E):** a BFMD binding also requires the export's own `data.video` to name the bound file (test 43, 1 mutant).
- **Changed-reference flag:** a decision made on a different version of a reference is flagged in the panel (`reference_changed`, test 50, 1 mutant).

**Blind mode** was verified unaffected (test 49):
- switching it on and off changes no event, decision or audit entry;
- an edit made with AI outputs hidden keeps `ai_suggestions_shown: true` and the reference source.

## 4. Earlier numbers superseded

`REFERENCE_ASSIST_REPORT.md` (2026-10-21) gave **756** BFMD stroke candidates. Under the serve rule (D6) the figure is **654**.

## 5. BFMD's candidates: what metadata alone establishes

Every figure below comes from label files and project records. No BFMD video was opened.

**Byte binding: corroborated.**
- Each of the 7 exports names exactly the file it ships with (`data.video` = `<stem>.mp4`).
- The content-hash index holds one sha256 for each stem.
- The six-class inventory (`outputs/stroke_classification/audits/sixclass_20261021/video_inventory.jsonl`) records 30 fps for all 7, and every hit frame lies inside the recorded length (0 beyond).
- Codecs are mixed (H.264, AV1, VP9), so these are re-encoded copies, not originals.

**Label linkage.** In the labelled match, each of the 943 stroke results starts on the frame of exactly one hit. Region ids do not match, so the link is by frame. 17 results are empty.

**Label semantics: a problem found.** In 88 of its 102 annotated rallies, both the first and the second hit carry `serve`. 79 rallies hold exactly two serve labels and 9 hold three. Of 198 serve labels, 96 are on a first hit, 97 on a later hit and 5 outside any rally. BFMD's `serve` therefore also covers the return of serve, and a plain name match would mislabel those hits.

| | count |
|---|---|
| hits in the labelled match | 943 (101 first in a rally, 834 later, 8 outside any rally) |
| candidates after the fix | **654**: lift 203, smash 130, serve 96 (first hits only), net shot 89, drive 81, drop 55 |
| withheld by the serve rule | 102 |
| no draft label | 170: push 131, block 22, net kill 14, press down 3 |
| empty | 17 |

**Cannot be established without decoding** (and the files are rights-blocked):
- whether each frame is the exact contact frame;
- the frame-numbering base. The earliest labelled frame is above 10,000 in every export, and the export carries no frame rate;
- whether each label is correct;
- who hit: BFMD has no hitter.

## 6. Matching an event to its own source video and frame

| evidence needed | exists? | used |
|---|---|---|
| the sha256 of the exact file the labels were made on | yes, for BFMD (content-hash index), corroborated by the export naming the file | **yes**, as the binding (check E added) |
| the frame count and rate of those bytes | yes, recorded by the six-class audit inventory | checked offline (0 frames beyond); in the app, the opened video's own frame table is the check |
| the labelling tool's frame-numbering base and frame rate at labelling time | **no** (not in the exports) | **blocker:** a ±1-frame ambiguity remains |
| a human check of labelled frames against decoded frames (signed offsets) | **no** | **blocker:** needs the BFMD videos opened, which the rights gate refuses |
| S²'s source video | **no** (not shipped) | **blocker:** S² can never be aligned |

## 7. Evaluation

Protocols for contact-frame accuracy, hitter attribution and stroke classification are in `REFERENCE_EVALUATION_PROTOCOLS.md` (PROPOSED). **No performance is reported**: no eligible ground truth exists.

## 8. Tests and checks

| check | result |
|---|---|
| app suite, script runner | **51 passed, 0 failed** (47 before; tests 48–51 added; tests 42–45 updated for the fixes) |
| app suite, pytest | **51 passed** (59.9 s) |
| `four_player_annotation/tests/mutation_check.py` | **173 of 173 mutants detected**; the unmodified copy passed 51 of 51; nothing left behind. 15 new mutants cover D1–D6, check E and the changed-reference flag; 3 existing ones were re-pointed at the lines the fixes replaced |
| related regression modules (run standalone) | S² dataset 12, doubles inspection 7, four-player readiness 15, event adapter 17, stroke adapter 16, doubles classification 35, readiness gates 16, governance 28, footage rights gate 93: **all passed** |
| full regression | **not run**: no shared module (`src/`, `scripts/`, `config/`) changed; every edit is inside `four_player_annotation/`, which no regression module imports |
| BFMD investigation | label files, the content-hash index and the six-class inventory only. No BFMD video was opened; the folder was last changed 2026-09-11 |

## 9. Audit

| check | result |
|---|---|
| record hashes (27: rights, consent, permission and approval logs, taxonomies, checkpoints, flags, owner documents) | **none changed** |
| approvals, consent, rights decisions, permission entries | none created; the ledgers that would hold them are still absent |
| protected files (`compare reference_audit_before reference_audit_after`) | **59 compared, 0 changed**; live fingerprint identical; HEAD unchanged (`bb4363a`) |
| baseline (`before_` vs `after_reference_audit_20261022`) | all 13 sections identical; `LEGACY_ALL_OFF`, 0 rollout flags on, stroke classification `enabled: false`; audit anchors OK, anchor folder absent |
| release / training | `INTEGRATED_DISABLED`; `TRAINING_BLOCKED`, `training_started: false` (readiness `--check` exit 3) |
| video fingerprints and the rights gate | verdicts, reasons and checks identical for all 10 fingerprints, for annotation and for training. The content-hash index (last written 2026-10-11) and the six-class inventory are unchanged |
| git status (all files) | new: `reports/REFERENCE_EVALUATION_PROTOCOLS.md`; this report and the rollback snapshot were written after the check. The other edited files were already untracked |

## 10. Remaining blockers

1. **No eligible ground truth** for any of the three protocols: no rights-cleared doubles footage, no adjudicated four-player labels.
2. **BFMD:** rights-blocked videos, no hitter labels, frame-numbering base unverifiable, labels in one match only.
3. **S²:** no video.
4. **Taxonomy:** draft only. Push/rush, block, net kill and press down have no draft label, and BFMD `serve` semantics differ from the draft's.
5. **Identity:** the app and the governance tool still take typed ids; there is no authentication.

## 11. Files changed and rollback

Edited:
- `references.py`, `schema.py`, `export.py`, `annotation.py`, `blind.py`, `app.py`;
- `README.md`;
- `tests/test_four_player_annotation.py` (tests 48–51; tests 42–45 updated);
- `tests/mutation_check.py`.

New: `reports/REFERENCE_AUDIT_REPORT.md` and `reports/REFERENCE_EVALUATION_PROTOCOLS.md`.

**Rollback:** copy the byte-exact backups in `outputs/stroke_classification/rollback/reference_audit_20261022/before/` over their files (hashes in `SNAPSHOT.json`), then delete the two new reports.

**After a rollback:**
- events created since then use attempt-numbered origin keys, which old code reads fine;
- a reference-derived event left in a blind sample would no longer be refused.
