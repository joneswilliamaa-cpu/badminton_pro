# Court-Validity Invariant — Independent Investigation

Phase 22 · `investigation_id: COURT_VALIDITY_INVARIANT/1`
**Read-only investigation. No repair, no rerun campaign, no training, no label approval.**

---

## 1. Executive summary

Twelve BFMD rallies terminated with an identical schema refusal:

```
shot_features.court_geometry.event_court_x has a value while court.valid is false
```

The investigation traced the production code path and reached a single finding:

> **The invariant is cross-frame, and the two frames are never the same frame.**
>
> `event_court_x` is measured at the contact event's **peak frame**. The schema validates
> it against `court.valid` on the **emitting frame** — the frame whose record carries the
> block. Measured across every event-carrying record in the 12 failed rallies:
> **70 of 70 had emitting frame ≠ peak frame**, with the emitting frame 5–10 frames later
> (mode +7). Not one record in the sample had them equal.

This is structural, not incidental. A contact event is emitted only when it *closes*, and
it closes on post-peak evidence, so the emitting frame is necessarily later than the peak.
The refusal fires on the subset of that population where court validity changed between
the two frames.

The geometry itself is **not wrong, not stale, and not invalid**. It is measured under a
validated homography at the peak frame. What fails is the check, which reads a different
frame than the one the measurement was taken on — while the schema's own comment declares
a same-frame rule ("no metric court feature without a validated court **this frame**").

**Four things this investigation did not do, deliberately:** it did not change the
invariant, did not rerun the 12 rallies (no repository procedure permits it — §10), did
not estimate the lost yield (§7), and did not alter any governance state (§8).

```
FINAL_DECISION_RETAINED = CORPUS_COMPLETE_ENGINEERING_BLOCKED
TRAINING_REMAINS_BLOCKED = true
```

---

## 2. Authoritative failure evidence

Source: the per-match rally checkpoints under `outputs/bfmd_analysis/*/_checkpoint.json`
and the partial record files they reference. All 12 non-`PROCESSED` rallies carry the same
canonical classification — `COURT_VALIDITY_INVARIANT_FAILURE` — and the same exception
type, `src.schemas.perception_schema.SchemaError`.

They span **8 of the 12 source matches**, so the condition is not confined to one video.

| rally_id | source match (abbrev.) | event frame | last written | records | events | elapsed s | exit |
|---|---|---|---|---|---|---|---|
| `game2_r023_106576_107334` | KAPAL Antonsen–Chou F | 107340 | 107339 | 795 | 22 | 251.66 | 1 |
| `game1_r028_40837_41161` | KAPAL Chou–Kunlavut SF | 40832 | 40831 | 26 | 0 | 21.20 | 1 |
| `game2_r036_84531_84594` | VICTOR Chou–Shi SF | 84579 | 84578 | 78 | 0 | 44.57 | 1 |
| `game1_r029_42408_42532` | VICTOR Shi–Wang F | 42439 | 42438 | 61 | 0 | 31.33 | 1 |
| `game2_r015_65440_65944` | VICTOR Shi–Wang F | 65868 | 65867 | 459 | 3 | 162.51 | 1 |
| `game3_r018_110830_111022` | VICTOR Shi–Wang F | 110841 | 110840 | 42 | 1 | 27.61 | 1 |
| `game3_r027_120370_120896` | VICTOR Shi–Wang F | 120771 | 120770 | 432 | 8 | 154.62 | 1 |
| `game2_r009_75438_75801` | VICTOR Wang–Antonsen SF | 75479 | 75478 | 71 | 1 | 41.44 | 1 |
| `game2_r016_69186_69825` | YONEX Lee–Lanier SF | 69725 | 69724 | 569 | 7 | 189.87 | 1 |
| `game2_r010_66030_66720` | YONEX Shi–Lee F | 66092 | 66091 | 92 | 1 | 50.10 | 1 |
| `game2_r025_87934_88282` | YONEX Shi–Lee F | 88111 | 88110 | 208 | 3 | 83.48 | 1 |
| `game2_r025_71369_73184` | YONEX Shi–Li SF | 73012 | 73011 | 1673 | 24 | 544.02 | 1 |

Full per-rally detail, including every required Step 3 field, is in
`COURT_VALIDITY_INVARIANT_FAILURES.json` and `.csv`.

### One fact worth isolating

**In all 12 rallies the last written frame is exactly `event_frame − 1`.**

The refused record never reached disk. The pipeline wrote every frame up to the one before
the refusal, then stopped. This is the reason several fields below are `null` rather than
inferred — the evidence for them was in the record that was never written.

### Fields recorded as `null` / `UNAVAILABLE`, and why

| field | value | reason |
|---|---|---|
| `peak_frame` | `null` | In the refused record, which was never written. Not recoverable from any artefact, and not inferred. |
| `attempt_count` | `UNAVAILABLE` | The checkpoint schema records no attempt or retry history. See §5 — the rallies *were* re-attempted, but the count is not stored. |
| `attempt_outcomes` | `UNAVAILABLE` | Same. Only the latest outcome is kept. |
| `configuration_digest` | `UNAVAILABLE` | Not written into the rally checkpoint. |
| `pipeline_version` | `UNAVAILABLE` | Not written into the rally checkpoint. |

The checkpoint carries exactly: `bfmd_start_frame`, `bfmd_end_frame`, `bfmd_rally_number`,
`elapsed_seconds`, `exit_code`, `failure_reason`, `files`, `game`, `pad_seconds`,
`processed_start_frame`, `processed_end_frame`, `rally_key`, `records_path`,
`records_sha256`, `status`. Nothing was inferred to fill a gap in that list.

---

## 3. Exact production invariant trace

Three files participate. Each is correct in isolation.

### 3a. Where the geometry is measured — the **peak** frame

[`src/components/shot_features.py:460-480`](src/components/shot_features.py#L460-L480)

```python
peak = event.get("peak_frame")
...
at = self._by_frame.get(peak)                                    # line 472
...
court_status = (COURT_VALID if at is not None and at.court_valid and at.homography
                else COURT_INVALID)                              # lines 479-480
```

`at` is the observation **at the peak frame**. `court_status` is that frame's validity.

[`src/components/shot_features.py:993-1004`](src/components/shot_features.py#L993-L1004)

```python
def _court_geometry(self, at, attr, court_status) -> dict:
    ...
    if court_status != COURT_VALID or at is None:
        return {k: unavailable(u, "no validated homography at the event frame, ...")
                for k, u in keys}
    H = at.homography
```

So `event_court_x` is produced **only** when the peak frame has a valid court and a
homography. The producing side is fail-closed and internally consistent.

The extractor says so explicitly in its own diagnostics —
[`shot_features.py:553`](src/components/shot_features.py#L553):

```python
"court": f"{court_status} at frame {peak}",
```

**The producing side documents that court status is evaluated at the peak frame.**

### 3b. Where the block is attached — the **emitting** frame

[`src/unified_pipeline.py:840-845`](src/unified_pipeline.py#L840-L845)

```python
if self.shot_features is not None:
    _node = self._shot_features_for(rec, fr)
    ...
    self._experimental_ns(rec)["shot_features"] = _node
```

`rec` is the record for the frame currently being processed. The feature block — carrying
geometry measured at the peak frame — is attached to **this** record.

### 3c. Where the invariant is checked — against the **emitting** frame

[`src/schemas/perception_schema.py:1986-1993`](src/schemas/perception_schema.py#L1986-L1993)

```python
# THE rule, inherited from the record-level court invariant: no metric court feature
# without a validated court this frame.
if not (rec.get("court") or {}).get("valid"):
    for name, cell in (node.get("court_geometry") or {}).items():
        if isinstance(cell, dict) and cell.get("value") is not None:
            bad(f"shot_features.court_geometry.{name} has a value while court.valid "
                f"is false")
```

`rec["court"]["valid"]` is the **emitting** frame's court validity. `bad()` raises at
[`perception_schema.py:1479`](src/schemas/perception_schema.py#L1479), which is the frame
that appears in the stored traceback.

### 3d. The ten trace questions, answered

| # | Question | Answer |
|---|---|---|
| 1 | Where is `court.valid` computed? | The per-frame court component; published onto the record by `unified_pipeline._court_record` ([line 1071](src/unified_pipeline.py#L1071)) and read by the validator from `rec["court"]["valid"]`. A court that does not validate publishes **no homography** |
| 2 | Which frame? | The **emitting** frame — the record being validated |
| 3 | Where is `event_court_x` computed? | `shot_features._court_geometry`, via `_project(..., at.homography)` |
| 4 | Which frame? | The **peak** frame, `at = self._by_frame.get(peak)` |
| 5 | Guaranteed identical? | **No — and measured never to be.** See §4 |
| 6 | Does the peak frame differ from the emitting frame? | Yes, structurally: an event is emitted only on close, which requires post-peak evidence |
| 7 | Which intermediate values are nullable? | `at` (no observation at peak), `at.homography`, `ref`/`pl` projections, and every feature cell's `value` |
| 8 | Which validator raises? | `perception_schema.validate` → `bad()`, `SchemaError` |
| 9 | Checked before or after assembly? | **After.** The whole feature block is assembled, attached, then the record is validated |
| 10 | Deterministic? | Yes — see §5 |

---

## 4. Frame-identity analysis

Measured over the records that *were* written in the 12 failed rallies. Read-only; full
data in `COURT_VALIDITY_FRAME_DIAGNOSTIC.json`.

### The core measurement

```
records carrying a contact_event      70
  emitting frame == peak frame         0
  emitting frame != peak frame        70      (100%)

offset (emitting − peak), in frames:
   +5 :  1
   +7 : 40      <- mode
   +8 : 20
   +9 :  8
  +10 :  1
```

**The two frames are never equal in the observed data.** The offset is tight (+5 to +10)
and always positive, which is what the design implies: the segmenter emits an event on
`_close_and_emit`, triggered by a frame gap, a duration cap or an observation cap — all of
which require frames *after* the peak. The event cannot be emitted on its own peak frame.

### Answers to the Step 4 questions

**1. Are `court.valid` and `event_court_x` evaluated on the same frame?**
No. In 70 of 70 event-carrying records they were 5–10 frames apart.

**2. Is that difference intentional and documented?**
Each half is documented; the *relationship between them* is not. `shot_features.py:553`
records court status "at frame {peak}". `perception_schema.py:1986` declares "a validated
court **this frame**". Both statements are true of their own file, and they refer to
different frames. No module declares that the two must be the same frame, and nothing
enforces it.

**3. How often does the mismatch occur among the 12 failures?**
The frame mismatch occurs in 100% of event-carrying records — it is the normal case, not
the exception. The *refusal* occurs on the subset where court validity additionally
**changed** between the peak frame and the emitting frame. Court validity is volatile in
these rallies: 2 to 131 validity flips per rally, with the valid-court share ranging from
**10.65% to 96.48%**. A 7-frame gap is ample room for a flip.

**4. Is the mismatch observable in existing artefacts?**
Yes — the offsets above are read directly from written records. In addition, 6 of the 12
rallies show, in their written records, an event peaking on a valid court with a later
frame invalid.

**5. Is the geometry stale or invalid, or merely evaluated on a different frame?**
**Merely evaluated on a different frame.** `_court_geometry` refuses to emit any value
unless the peak frame had both `court_valid` and a homography. The number is a real
measurement correctly taken at the event's own frame. Nothing about it is stale or
imputed; it is checked against a frame it was never measured on.

**6. Does the schema enforce a cross-frame invariant without declaring frame identity?**
**Yes.** This is the finding. The validator's comment states a same-frame rule, the
producing layer measures on a different frame by design, and no declaration reconciles
them.

### The band check — labelled HYPOTHETICAL

The refused record was never written, so the peak frame of the event that actually
triggered each refusal is unrecoverable. Using the measured offset band
(`event_frame−5` … `event_frame−10`), read from the records that *were* written:

```
rallies with >= 1 VALID court frame inside the observed peak-offset band : 12 of 12
rallies whose frame immediately before the refusal was already INVALID   : 10 of 12
```

Consistent with the traced mechanism in every one of the 12. **This is not a
measurement of any specific refused event** — it does not identify a peak frame, and no
value here may be read as a production output. It is reported as corroboration, labelled
hypothetical, and nothing downstream depends on it.

### A selection effect, stated so it is not misread

Zero written records carry a `court_geometry` value while `court.valid` is false. That
figure is **tautological, not reassuring**: any such record would have been refused and
would have stopped the run — which is exactly what happened, 12 times. The written records
are, by construction, the ones that passed. This number must not be cited as evidence that
the condition is rare.

---

## 5. Determinism and retry evidence

**The failures are deterministic, and the rallies were genuinely attempted.**

| Evidence | Value |
|---|---|
| Elapsed processing before refusal | 21.20 s – 544.02 s (none aborted at startup) |
| Records written before refusal | 26 – 1,673 frames |
| Exit code | `1` for all 12 (not the `3221225794` environmental code) |
| Failing feature | `event_court_x` in all 12 |
| Exception type | `SchemaError` in all 12 |

**Retry behaviour.** The harness skips only completed rallies —
[`scripts/build_bfmd_candidates.py:261`](scripts/build_bfmd_candidates.py#L261):

```python
if key in done and done[key].get("status") == "PROCESSED":
    continue
```

A `FAILED` rally is therefore **re-attempted on every resume run**. The corpus was built
across multiple resumed runs (Phases 18, 20 and 20B), so each of these 12 rallies was
attempted more than once and refused identically each time, at the same frame, on the same
feature.

**But the attempt count is not recorded.** Each attempt overwrites the checkpoint entry
with its outcome, and no attempt history is kept. So:

- *"These rallies were re-attempted and refused identically"* — supported by the harness's
  resume logic plus the multi-run build history.
- *"They were attempted N times"* — **not available.** `attempt_count` is `UNAVAILABLE`,
  not `1`, and not a guess.

These are different claims and only the first is made.

**Not** infrastructure failures, **not** retryable, **not** unattempted, **not** missing
videos. A transient fault does not reproduce at the same frame across separate runs.

---

## 6. Known facts versus unknowns

### Known

| Fact | Value |
|---|---|
| Terminal failed rallies | **12** |
| BFMD shots inside those rallies | **219** |
| Production records accepted from them | **0** |
| Distinct source matches affected | 8 of 12 |
| Canonical failure class | `COURT_VALIDITY_INVARIANT_FAILURE` (all 12) |
| Failing feature | `event_court_x` (all 12) |
| Emitting ≠ peak frame | 70 of 70 event-carrying records |
| Offset range / mode | +5…+10 frames / +7 |

### Unknown

| Unknown | Status |
|---|---|
| Contact correspondence for the 219 shots | **UNKNOWN** — never measured |
| Feature yield for the 219 shots | **UNKNOWN** — never measured |
| Complete 19-feature vectors those rallies would have produced | **UNKNOWN** |
| `peak_frame` of each refused event | **UNKNOWN** — record never written |
| Attempt count per rally | **UNAVAILABLE** — not recorded |
| Configuration digest / pipeline version per rally | **UNAVAILABLE** — not recorded |
| Whether repairing the invariant would add usable candidates | **UNKNOWN** |

No unknown in the right-hand table has been converted into a number anywhere in this
investigation.

---

## 7. Why yield impact remains undemonstrated

```
YIELD_IMPACT = UNDEMONSTRATED
```

The 12 rallies produced **no accepted production records**. There is therefore no measured
contact correspondence and no measured feature yield for the 219 BFMD shots inside them.

**The tempting calculation, and why it is not performed.** The corpus reached roughly 37.5%
contact correspondence (4,158 of 11,082) over 1,046 processed rallies. Applying that rate
to 219 shots would produce a number. That number would be fiction, for two independent
reasons:

1. **It assumes the failed rallies resemble the successful ones.** They demonstrably do
   not. These are rallies with volatile court estimation — 2 to 131 validity flips each,
   and valid-court share as low as 10.65%. Court validity is an *input* to contact
   matching and to the entire court-geometry feature family. Rallies selected by a
   court-validity failure are, by construction, the rallies where the court was hardest to
   estimate. They are a biased sample in precisely the dimension that drives yield.
2. **Correspondence is not yield.** A matched contact still has to produce a feature
   record, and a feature record still has to be complete. Across the corpus only 1,157 of
   8,476 feature records are complete. Chaining three estimated rates onto a biased base
   compounds the error rather than averaging it out.

**So the honest statement is the short one:** the yield impact of these 12 rallies has not
been measured, cannot be measured without rerunning them, and is not claimed. Repairing the
invariant *might* add usable candidates, or might add none — the evidence to distinguish
those outcomes does not exist.

This matters for the decision in front of the schema owner: **"we lose N candidates" is not
available as an argument for changing the invariant.** Anyone making that argument has to
measure it first.

---

## 8. Corpus-integrity preservation

Verified by reading the live services before and after this investigation. Full detail in
`PHASE_22_MANIFEST.json`.

| State | Value | Preserved |
|---|---|---|
| `FINAL_DECISION` | `CORPUS_COMPLETE_ENGINEERING_BLOCKED` | ✅ |
| `TRAINING_ELIGIBLE` | `0` | ✅ |
| `FIT_CALLS` | `0` | ✅ |
| test-partition reads | `0` | ✅ |
| `DEFENCE` | `NOT_ESTABLISHED` | ✅ |
| `DATASET_FINGERPRINT` | `40e22e01950a9e4f6dbeec15abbf07df0e11a93f03ada0b645bbdfd2f36f497c` | ✅ |
| `IMMUTABLE_PURGED_COUNT` | `491` | ✅ |
| feature schema | `stroke_feature_schema/1`, 19 features | ✅ |
| governance gates | unchanged — 6 `BLOCKED`, 2 `NOT_CHECKED`, 2 `PASS` | ✅ |

Also verified:

- No closing-audit artefact was rewritten.
- No corpus record was added, removed or modified.
- No production configuration was changed.
- No model was trained; no label mapping was approved.
- No production module was modified. Four were imported **read-only** to verify the state
  above.
- All investigation code ran from a temporary session scratchpad **outside the
  repository**. No investigation module was added to the repository, and none is imported
  by production code.

Files created by this phase are listed in §11. Files modified: **none**.

### One integrity check fired on this phase's own artefacts

Worth recording, because it is the repository working as designed.

The first version of `COURT_VALIDITY_INVARIANT_FAILURES.json` and
`COURT_VALIDITY_FRAME_DIAGNOSTIC.json` keyed each row `"rally_id"`. That key is part of
this repository's rally-annotation vocabulary
([`src/eval/rally_corpus.py:51`](src/eval/rally_corpus.py#L51)), so
`scan_for_rally_labels` picked both files up as candidate rally corpora and
`classify_rally_candidates` placed them in the **project** bucket — making
`project_rally_ground_truth_count` non-zero for the first time, and failing
`test_bfmd_bridge.test_28`.

The fix was applied to **this phase's artefacts, not to the test and not to the scanner**:
the row key was renamed `bfmd_rally_key`, which is also the more accurate name — the
harness checkpoint field is `rally_key`, and these are BFMD rally keys, not project rally
ids. The `rally_id` column required by the Step 3 report specification remains in the CSV,
whose unquoted header is not part of that vocabulary scan.

After the change: `project_rally_ground_truth_count = 0`, all 12 candidates classified as
external corpus annotations, and `test_bfmd_bridge` (47) and `test_rally_segmentation`
(113) both pass.

Adding these files to `SELF_REFERENCE_PATHS` was considered and rejected twice over: it
would modify a production module, which this phase forbids, and it would be untrue — that
list is for files that carry the vocabulary *in order to refuse it*, which a failure log
does not.

---

## 9. Governance handoff actions

Prepared separately in **`BFMD_GOVERNANCE_NEXT_ACTIONS.md`**, alongside the Phase 20
`BFMD_GOVERNANCE_HANDOFF.md`, which this phase read and did not modify.

Seven actions remain, all requiring a **registered badminton domain reviewer**
(currently: none registered):

1. Approve the seven pending badminton definitions.
2. Review each relevant BFMD source label against the approved definitions.
3. Decide whether each proposed mapping is valid.
4. Resolve the `DEFENCE` boundary.
5. Record per-label decisions in the append-only governance stores.
6. Obtain explicit approval for `LABEL_MAPPING_APPROVED`.
7. Obtain explicit approval for `GOVERNANCE_PERMITS_TRAINING`.

**No governance decision was made in this phase, and no label was approved.**

The load-bearing statement, repeated here because it decides everything downstream:

> **The 11,082 external BFMD annotations do not independently satisfy the
> human-ground-truth gates.** This is a provenance problem, not a volume problem. BFMD is
> an external corpus annotated by its authors for their own task; it is not a registered
> reviewer of this project's footage. Against the gate, 11,082 counts as **0**, and it
> will still count as 0 if the corpus doubles.

Note the independence: **the governance blocker and the engineering blocker do not clear
each other.** Repairing all 12 rallies would leave training blocked. Completing all seven
actions would leave the engineering decision outstanding.

---

## 10. Limitations

**1. No rerun was performed, because no procedure permits one.**

The phase instruction was explicit: *do not rerun the 12 failed rallies unless the
repository's existing investigation procedure explicitly permits it; if reruns are not
permitted, stop at static tracing and report the limitation.*

The repository was searched for such a procedure — for an investigation-only rerun mode,
an `INVESTIGATION_ONLY` / `NOT_PRODUCTION_MEASUREMENT` output path, a documented
`rerun_permitted` flag, or any written procedure governing re-execution of failed units.
**No such procedure exists.** Therefore **no rally was rerun**, and this analysis stopped
at static code tracing plus read-only inspection of artefacts already on disk.

**Consequences of that limitation, stated plainly:**

- The `peak_frame` of each refused event is unrecoverable (`null`), because its record was
  never written.
- The frame-identity finding rests on the **70 event-carrying records that were written**,
  not on the 12 refused records themselves.
- The 12-of-12 peak-band corroboration in §4 is **hypothetical**, not measured.
- Yield impact cannot be measured at all (§7).

**2. Sample scope.** The frame-offset distribution is measured within the 12 failed
rallies. It is not a corpus-wide statistic, and no claim is made about the offset
distribution across the 1,046 successful rallies.

**3. Missing provenance fields.** `attempt_count`, `attempt_outcomes`,
`configuration_digest` and `pipeline_version` are not recorded by the checkpoint schema and
are reported `UNAVAILABLE` rather than reconstructed.

**4. The invariant was not fixed, and no fix is proposed as settled.** §3 identifies where
the frames diverge. Deciding *which* frame is the correct one to validate against is a
schema-ownership decision with consequences beyond BFMD — the condition is not
BFMD-specific, since project footage flips court validity too. This phase deliberately
stops at the diagnosis.

---

## 11. Deliverable manifest

| # | File | Contents |
|---|---|---|
| 1 | `COURT_VALIDITY_INVARIANT_INVESTIGATION.md` | This report |
| 2 | `COURT_VALIDITY_INVARIANT_FAILURES.json` | All 12 failures, every Step 3 field plus supporting evidence |
| 3 | `COURT_VALIDITY_INVARIANT_FAILURES.csv` | The same 12 rows, exactly the 17 required columns |
| 4 | `COURT_VALIDITY_FRAME_DIAGNOSTIC.json` | Step 5 read-only frame diagnostic, `COURT_VALIDITY_FRAME_DIAGNOSTIC/1` |
| 5 | `BFMD_GOVERNANCE_NEXT_ACTIONS.md` | The seven outstanding domain-reviewer actions |
| 6 | `PHASE_22_MANIFEST.json` | Phase manifest and the Step 7 preservation verification |

Every file is new. **No existing artefact was modified by this phase.**

Manifest values:

```
phase                        = 22
purpose                      = independent court-validity investigation and governance handoff
status                       = COMPLETE
production_pipeline_modified = false
production_corpus_modified   = false
training_run                 = false
fit_calls                    = 0
failed_rally_count           = 12
failed_shot_count            = 219
yield_impact                 = UNDEMONSTRATED
final_decision_preserved     = true
governance_state_preserved   = true
investigation_only           = true
```

---

## 12. Training remains blocked

Training is blocked, and **this investigation did nothing to unblock it.**

Two independent blockers stand:

- **Engineering** — 12 rallies terminated in `COURT_VALIDITY_INVARIANT_FAILURE`, and no
  policy in this repository accepts terminal failed units inside an engineering freeze.
  The absence of that policy is the deciding fact: a freeze that silently tolerated failed
  units would be asserting a policy nobody wrote.
- **Governance** — `LABEL_MAPPING_APPROVED` and `GOVERNANCE_PERMITS_TRAINING` both refuse,
  and five underlying gates are `BLOCKED`. No registered badminton domain reviewer exists.

Neither blocker was cleared. Neither can clear the other. The engineering blocker is
**not** declared resolved, the corpus is **not** declared training-ready, and **no label
mapping is approved**.

```
FINAL_DECISION_RETAINED = CORPUS_COMPLETE_ENGINEERING_BLOCKED
TRAINING_REMAINS_BLOCKED = true
```
