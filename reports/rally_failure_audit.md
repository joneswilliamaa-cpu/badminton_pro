# Rally Detection / Segmentation Failure Audit

Phase 10 deliverable. Read-only investigation; the findings were then acted on in
`src/rally/` and in the two surgical fixes recorded in §7.

Evidence: `scripts/_verify_rally_scan_bug.py` output (reproduced inline),
`reports/stroke_rally_data_audit.json`, and direct reads of the modules named below.

---

## 1. Verdict

**Rally segmentation is not algorithmically broken. The existing state machine works. It is
switched off by a calibration gate whose stated justification — "no rally ground truth
exists anywhere in this repository" — is false, and is false because of a one-line bug in
the corpus scanner that decides it.**

Three distinct failures, in dependency order:

| # | failure | kind |
|---|---|---|
| **F1** | `scan_for_rally_labels` cannot see `.jsonl`, so 6,209 real rally intervals are invisible | **bug** |
| **F2** | Five calibration parameters ship `null` and enabling with a null raises | **gate** (correct behaviour, wrong premise) |
| **F3** | Stroke and rally `rally_id` namespaces do not join on BFMD or S2 | **bug** |

F1 causes F2's premise to be wrong. F3 is independent and blocks rally→stroke sequencing.

---

## 2. What rally segmentation depends on

`src/components/rally_segmentation.py` `build_evidence()` (lines 445–529) reads a finished
perception record and nothing else:

| dependency | used? | how |
|---|---|---|
| shuttle visibility | **yes** | `shuttle.bbox is not None` → `SHUTTLE_PRESENT`, plus derived continuity |
| player activity | **yes** | `players` non-empty, `len >= 2` |
| court validity | yes (non-deciding) | `court.valid` |
| camera cut | **yes** | `shot.is_boundary` / `is_dissolve` → ends a rally |
| time gaps | **yes** | seconds since the last **shuttle** detection |
| contact events | **read, but unavailable** | only if the contact layer is enabled; otherwise `UNAVAILABLE`, never a measured `False` |
| stroke events | **no** | not consulted at all |
| score information | **no** | no scoreboard signal exists |
| source rally annotations | **no** | nothing loads them |
| video metadata | fps only | every bound is in seconds, converted with source fps |

Two design decisions there are correct and were preserved in the new implementation:

* **The gap clock watches the shuttle, not "any evidence."** Documented from an observed
  failure: two players standing on court keep the player signals true indefinitely, so a
  gap measured over all supporting evidence never fires and *"three distinct rallies
  separated by three seconds of dead time merged into a single 27-second candidate."*
* **"Contact layer disabled" ≠ "no contact."** A disabled layer yields `UNAVAILABLE`; a
  layer that ran and saw nothing yields `MISSING`. Collapsing them would let a detector
  dropout become a rally boundary.

---

## 3. F2 — the calibration gate, quoted

`config/unified_pipeline.yaml` ships `rally_segmentation.enabled: false` with
`start_threshold`, `end_gap_seconds`, `minimum_duration_seconds`,
`minimum_evidence_frames` and `ambiguity_margin` all `null`. `src/unified_pipeline.py:380`
does not even construct the object when disabled, so a default run emits **no `rally` key
at all** — absent, not "no rally". `_upstream_enabled` publishes
`rally_segmentation: false` so downstream cannot misread absence as evidence.

Flipping `enabled` alone raises (`src/config_validation.py:2256`):

> rally_segmentation.enabled is true but ['start_threshold', 'end_gap_seconds',
> 'minimum_duration_seconds', 'minimum_evidence_frames', 'ambiguity_margin'] are null.
> Those values are NOT CALIBRATED: **no rally ground truth exists to calibrate a start
> threshold or an end gap against**, so enabling the layer would segment against bounds
> nobody chose. This is why `enabled: true` is not a one-line change.

`mode: production` is refused unconditionally (line 2245):

> RALLY_SEGMENTATION_MODEL.json records RALLY_BOUNDARY_ACCURACY NOT_MEASURED and **no rally
> ground truth exists anywhere in this repository**, so no promotion policy is locked. A
> temporally coherent segment is not a rally.

`action: emit` requires production, so emit is unreachable. `evidence_mode: ANCHORED` is
refused because nothing produces a `VALIDATED_CONTACT_EVENT`.

**The gate itself is correct.** Refusing to segment against uncalibrated bounds is the
right behaviour. The bolded premise is what is wrong.

There is one working configuration — `EXPERIMENTAL_FULL_STACK_CONFIG.yaml` supplies
`start_threshold: 0.6, end_gap_seconds: 1.0, minimum_duration_seconds: 0.5,
minimum_evidence_frames: 8, ambiguity_margin: 0.0` — and under it the layer produces real
candidates (1–4 per clip). So the machine runs. What never existed was any measurement of
whether its boundaries are right.

---

## 4. F1 — the scanner bug, proven

`src/eval/rally_corpus.py:129`:

```python
def scan_for_rally_labels(root, extensions=(".json", ".csv", ".txt", ".yaml",
                                            ".yml", ".srt", ".vtt")) -> dict:
```

`.jsonl` is absent. The entire unified annotation corpus is `.jsonl`. Measured, running the
shipped function twice against the repository root:

| extension list | `candidate_count` |
|---|---:|
| as shipped | **12** |
| with `.jsonl` added | **1100** |
| after the fix, with pipeline output excluded (§7) | **315** |

The 12 it originally found are BFMD *source* metadata files carrying
`rally_start` / `rally_end`. Among the newly visible files is the one that matters:

```
badminton_dataset\unified\annotations\rallies\rally_annotations.jsonl  keys=['rally_id']  bytes=2373821
```

Counted directly, that file holds:

| dataset | rally intervals | integer frame boundaries | provenance |
|---|---:|---:|---|
| BFMD | 1,058 | 1,058 | **explicit source** (`metadata.games.*.rallies`) + ms timestamps |
| ShuttleSet22 | 4,944 | 4,944 | **derived** (min/max stroke frame) |
| S2 | 207 | 207 | **explicit source** (`RallySeg.csv` Start/End) |
| **total** | **6,209** | **6,209** | |

**1,265 of these carry source-provided boundaries, not derived ones.** The scanner reports
`rally_annotations.jsonl` as NOT FOUND.

Every downstream refusal artefact inherits that stale zero:
`outputs/rally_segmentation/rally_label_scan.json` (`candidate_count: 0`),
`RALLY_SEGMENTATION_EVALUATION_REFUSAL.json` (blocker `NO_LABELS`: *"no rally, point or
scoreboard annotation exists in this repository"*), `RALLY_EVALUATION.json`
(`ground_truth_events: 0`, every metric `NOT_MEASURED`), `RALLY_EVALUATION_LOCK.json`
(`state: INCOMPLETE`), and `RALLY_SEGMENTATION_DATASET_AUDIT.md`, whose central claim —
*"No rally ground truth exists anywhere in this repository"* — is simply out of date.

### A second, smaller scanner defect

The key regex matches **quoted JSON keys only**:

```python
pattern = re.compile(r'"(' + "|".join(RALLY_LABEL_KEYS) + r')"')
```

S2's `RallySeg.csv` header is:

```
Score,UpCourt,DownCourt,Start,End,Comment
1_01_00,LIANG Wei Keng/WANG Chang,Fajar ALFIAN/Muhammad Rian ARDIANTO,12287,12609,0
```

Those are CSV **columns**, not quoted keys, so `.csv` being in the extension list buys
nothing. Real rally boundaries in CSV form are invisible for a second, independent reason.

### What fixing the scan does *not* fix

Honest accounting: repairing the scan clears the `NO_LABELS` and `GRANULARITY` blockers.
Three survive and are not scanner problems:

* **`AUTHORITY`** — `label_usability` requires 2 independent human reviewers; a corpus
  annotated once by its own authors supplies one. The module states this explicitly.
* **`matching_tolerance_seconds`** — has no default anywhere, by design, because it decides
  the verdict. It must be declared by an owner.
* **`TOO_FEW_CLEAN_SESSIONS`** — 5 of 7 pipeline clips are contaminated through the
  inherited 0.55 shuttle threshold.

So the frozen promotion path stays shut. What the fix unlocks is **calibration and
measurement**, which is what Phases 11–14 need and what was previously impossible.

---

## 5. F3 — the rally_id join bug

Measured across the whole corpus:

| dataset | stroke rally ids | rally rally ids | **intersection** | videos with zero overlap |
|---|---:|---:|---:|---|
| BFMD | 1,053 | 1,058 | **0** | **12 of 12** |
| ShuttleSet22 | 4,944 | 4,944 | 4,944 | 0 of 58 |
| S2 | 207 | 207 | **0** | **3 of 3** |

Concretely:

| dataset | strokes/contacts use | rallies/outcomes use |
|---|---|---|
| BFMD | `g1_r0`, `g1_r1`, … | `game1_r0`, `game1_r1`, … |
| S2 | `set1.csv::1`, `set1.csv::2`, … | `1_01_00`, `1_02_00`, … |
| pose (third namespace) | `rally_045_74939_75211` | — |

Consequence: on the two corpora that have **real** rally boundaries, a rally's stroke
sequence cannot be assembled at all. The one corpus that joins cleanly (ShuttleSet22) is the
one whose boundaries are derived from the strokes in the first place — which is why the
break went unnoticed.

### Three reconciliations, measured

| route | result |
|---|---|
| BFMD id rule `g<N>_r<M>` → `game<N>_r<M>` | **1,053 / 1,053 = 100%** |
| S2 alignment by (set, ordinal by start_frame) | counts match per set on all 3 matches (31/38, 38/31, 34/35) |
| **frame containment** — bind a contact to the rally whose `[start_frame, end_frame]` contains it | **11,301 / 11,301 = 100.00%**, 0 contacts outside every interval |

Frame containment is the better primary join: it depends on no id string convention, it is
verified at 100% on BFMD, and it degrades gracefully. The id rule is kept as a cross-check.

---

## 6. Why the existing state machine's output was untrustworthy even when it ran

From `RALLY_SEGMENTATION_REPORT.md`, and this is the most candid finding in the existing
work: a **football** clip produced **3 rally candidates — the same count as a real
badminton clip**, because the shuttle detector false-fires (21/240 frames) and court
validity does not discriminate (real 1080p broadcast badminton validated on 6/240 frames,
*worse* than football's 3/240). Its own conclusion:

> the layer segments *temporally coherent periods of shuttle-and-player activity*. It does
> not detect badminton, and no signal currently available to it does.

This is why the new implementation is anchored on **contact events** rather than shuttle
visibility alone: a contact event is a much stronger badminton prior than "a shuttle-like
object is visible."

---

## 7. Fixes applied

Both are integration bugs in non-perception modules. No detector, tracker, pose model,
trajectory estimator or contact detector was touched.

1. **`src/eval/rally_corpus.py`** — `scan_for_rally_labels` gains `.jsonl` and CSV
   header-column detection. Refusal semantics unchanged: `label_usability`,
   `build_split_or_refuse`, `FrozenAccessLedger` and `promotion_decision` are untouched, so
   `AUTHORITY` and the undeclared tolerance still block promotion.

   **Two consequences had to be handled honestly, because the widened scan tripped the
   repository's own guard.** `test_48_no_PROJECT_rally_ground_truth_exists_in_this_repository`
   asserts that nothing in the repo annotates *this project's own footage*. With the wider
   scan, 1,381 files landed in the project bucket. Both fixes below were verified before
   being declared, and **no path was added to `SELF_REFERENCE_PATHS` and no file was
   hidden** — the scan still counts all 315.

   * **Pipeline output is excluded by directory.** 1,073 of the 1,381 were run artefacts
     (`outputs/bfmd_analysis`, `outputs/production_full_stack`, `outputs/integration`, …)
     carrying the rally candidate ids a run produced. Counting a system's own predictions as
     ground truth is the most circular failure available, and the module already excluded
     three such directories for exactly this reason; the list is now complete.
   * **The external corpora that actually exist are now declared.** `DECLARED_EXTERNAL_CORPORA`
     previously named only BFMD. It now also names ShuttleSet22 (two roots), S2, the unified
     conversion, the six ShuttleSet review queues and the two BFMD diagnostic CSVs — each
     with evidence, each verified row by row:
     all 86,681 review-queue rows carry `source_dataset` in {ShuttleSet, ShuttleSet22}, and
     all 91 diagnostic rows name one of the 12 BFMD videos. None names a project clip.

   Result: `candidate_count` 315, project bucket **0**, every candidate attributed to a
   declared corpus. `test_48` passes on the corrected evidence, and `test_48b` — the
   anti-blanket-pass guard that requires everything to fall into the project bucket when
   nothing is declared — still passes.

   **This matters for how my own numbers should be read.** By this repository's taxonomy, the
   stroke and rally results are measured on an **external corpus** (BFMD's footage and BFMD's
   annotations), not on the project's own seven clips. That is a legitimate measurement —
   same footage, same annotations — but it is not evidence about the project's original
   material, and the promotion gate is right to remain shut.
2. **`src/rally/rally_corpus_loader.py`** (new) — loads real rally boundaries with
   provenance preserved (`ground_truth` vs `derived`), and binds contacts and strokes to
   rallies by **frame containment**, with the id rules as a cross-check.

---

## 8. Root cause statement

> Rally segmentation fails because the module that decides whether rally ground truth
> exists cannot read the file format the ground truth is stored in. `scan_for_rally_labels`
> omits `.jsonl` from its extension list, so 6,209 rally intervals — 1,265 of them with
> source-provided frame boundaries — are invisible to it. Every refusal artefact downstream
> then correctly reports zero labels, the five calibration parameters correctly stay null
> because there is apparently nothing to calibrate against, and the layer correctly refuses
> to run. The gate was working; its input was wrong. Independently, the stroke and rally
> `rally_id` namespaces do not join on either corpus that has real boundaries, so even with
> the layer running a rally's stroke sequence could not be assembled.
