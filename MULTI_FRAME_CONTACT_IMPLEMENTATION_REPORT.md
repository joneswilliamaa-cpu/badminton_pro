# MULTI-FRAME SHUTTLE–RACKET CONTACT CANDIDATE DETECTION — IMPLEMENTATION AND EVALUATION

**Component:** `MULTI_FRAME_CONTACT_CANDIDATE_DETECTION`
**Policy version:** `contact_detection/1`
**Production decision:** **`READY_FOR_MEASUREMENT`**, which entails **`DO_NOT_SHIP_ENABLED`**
**Shipped:** `enabled: false`, `mode: experimental`, `action: observe`, every calibrated value `null`

| | |
|---|---|
| `CONTACT_CANDIDATE_GENERATION` | **MEASURED** |
| `CONTACT_CLASSIFICATION` | **NOT_MEASURED** |
| `CONTACT_ACCURACY` | **NOT_MEASURED** |

---

## 1. The headline, stated before the detail

The layer is **implemented, wired, bounded, deterministic, free, and off**. Every criterion that
can be checked without contact labels is measured and passes: the disabled path is
byte-identical, memory is flat over 54,000 frames, the frozen association baseline is
byte-for-byte unchanged, and the stage costs **0.074–0.089 ms/frame and 0 MB of VRAM**.

**No accuracy claim is made.** There is no contact or hit ground truth anywhere in this
repository — audited, §7 of `MULTI_FRAME_CONTACT_ARCHITECTURE.md` — so contact precision, recall
and F1 are unmeasured, and the schema rejects the field names that would imply otherwise. What
exists instead is a 66-packet blind review corpus with **zero labels filled in**, deliberately.

`READY_FOR_MEASUREMENT` therefore means exactly this: *the layer is safe to measure, and it is
not measured.* Safe and bounded is a different claim from correct.

---

## 2. What was built, and the one design decision that matters most

The layer answers one question per **event frame**, from a temporal window and never from a
single frame:

> does the observed multi-frame evidence form a contact candidate, and what is the evidence?

### 2.1 Single-frame proximity is not merely insufficient here — it is actively wrong

`distance(shuttle, racket) < threshold ⇒ HIT` would launder a **measured** upstream failure into
confident contact claims. On this corpus **169 of 2,384 shuttle detections (7.1%)** have their
centre inside a racket box and **135 (5.7%)** are almost wholly inside one, because the shuttle
detector runs at measured precision 0.728 and a racket head is small, bright and
shuttle-coloured. A racket-head false positive produces **containment 1.0 and gap 0.0** — the
identical geometry a genuine contact produces.

So the decision path is ordered so proximity can only ever *open* the question:

```
policy not usable                    -> NONE          POLICY_NOT_MEASURED
no DETECTED shuttle at the event     -> NONE          NO_SHUTTLE_AT_EVENT_FRAME
no racket in the window              -> NONE          NO_RACKET_IN_WINDOW
gap > proximity threshold            -> NONE          NOT_NEAR_ANY_RACKET
--- proximity satisfied: live, and still undecided ---
confounder guard measurable AND fires-> REJECTED      CONFOUNDER_GEOMETRY
trajectory terms unavailable         -> AMBIGUOUS     INSUFFICIENT_TEMPORAL_SUPPORT
direction AND speed change, full support -> HIGH_EVIDENCE
direction OR speed change            -> CANDIDATE
otherwise                            -> NONE          NO_TRAJECTORY_CHANGE
```

**The confounder guard is consulted before the trajectory terms, and the order is load-bearing.**
A racket-head false positive produces a *large* apparent direction change — the racket swings —
so letting trajectory answer first would convert the known failure into a candidate. Pinned by
`test_the_confounder_guard_is_consulted_before_the_trajectory_terms`, which also asserts that
switching the guard off turns the same window *into* a candidate, so the claim is a behavioural
difference and not a comment.

### 2.2 Delayed confirmation, and why the event frame stays correct

A contact candidate needs frames *after* the event, and the JSONL is written once per frame and
never rewritten. So the record for event frame `e` is emitted on a **later** frame and names `e`
explicitly:

| field | meaning |
|---|---|
| `frame_index` | the **event** frame — the true event timing |
| `emitted_on_frame_index` | where the record physically landed |
| `latency_frames` | the difference, bounded and published |

Nothing is read ahead: `e` is evaluated only once every frame in its window has already been
observed. `validate()` rejects an event frame later than the record's own frame, and rejects a
`latency_frames` that does not equal the real difference.

**Measured latency:** typical **10 frames**, declared bound **38**, worst observed **23** (soak)
and **11** (frozen test).

### 2.3 Two honest consequences of that design

1. The final `post_frames` frames of a video never acquire a forward window —
   `frames_unevaluable_at_tail: 3` on every clip.
2. A de-duplication group still open at end of video has no later frame to be emitted on. Those
   events are published in the **run manifest** as `flushed_events` (1 on `video5_lindan`), not
   injected into the last frame's record, which would attribute an event to a frame it did not
   occur on.

### 2.4 Five observation states, deliberately not collapsible

`DETECTED` · `NO_DETECTION` · `COMPONENT_FAILED` · `INVALID` · `WITHHELD_UPSTREAM`

A shuttle absent because the **component failed** is not a shuttle that was absent. A trajectory
computed across a component failure would be a fabricated observation of absence. All five were
exercised in the soak: `DETECTED 47,582`, `NO_DETECTION 2,701`, `COMPONENT_FAILED 1,690`,
`WITHHELD_UPSTREAM 1,690`, `INVALID 337`.

### 2.5 Pose evidence is structurally unavailable — the audit's key finding

`src/components/pose_quality.py` already restricts, at **every** quality level including `HIGH`:

```python
F_SHUTTLE_CONTACT = "shuttle_contact_determination"
ALWAYS_RESTRICTED = (F_WRIST, F_LEFT_RIGHT, F_RACKET_HAND, F_FOREHAND_BACKHAND,
                     F_SHUTTLE_CONTACT, F_OCCLUSION)
```

with recorded reasons: wrists measure PCK@0.10 **0.736 / 0.783** with **64–71 px** p90 error;
~**13.5%** of persons are whole-person left/right mirrored and pose confidence does not flag it.

**The already-shipped pose policy forbids exactly the feature this layer would want.** So
`evidence.pose_support` is **always null** with provenance `NOT_PERMITTED`, the component imports
no pose module, no `Observation` or feature field is pose-derived, and the schema *rejects* any
other value. `test_pose_support_is_structurally_null` reads the restriction straight off
`pose_quality.ALWAYS_RESTRICTED`, so if it is ever lifted the test fails and the decision is
revisited deliberately rather than inherited.

---

## 3. Thresholds: every one from a measured distribution, and three rules respecified once

Selection rules were written into `scripts/contact_measure.py` **before** any percentile was
read, computed on **development only** (`video2_edwin`, `video1_kff`), reported on validation for
stability, and locked into `CONTACT_DETECTION_MODEL.json` **before** the frozen test was opened.

| parameter | value | rule | measured basis |
|---|---|---|---|
| `pre_frames` / `post_frames` | **3** | smallest window in [2,8] with ≥80% two-sided observability | w=3 → **0.8013** (w=2 → 0.7625). Independently equals the brief's design target |
| `max_gap_frames` | **3** | p90 of missing frames between consecutive detections | see respecification below |
| `proximity.threshold` | **0.586** racket diagonals | p25 of gap over all near-racket windows | "the closest quarter of measured configurations" |
| `direction_change_threshold` | **140.1°** | p95 of direction change over all measurable windows | per clip: 121.6° / 157.9° |
| `speed_change_threshold` | **0.989** | p95 of `\|post−pre\|/(post+pre)` | saturates near 1.0; reported, not hidden |
| `confounder_containment_min` | **1.0** | p75 of positive containment | the shuttle box wholly inside a racket box |
| `confounder_max_relative_motion_norm` | **0.025** | p10 of relative motion at high containment | "the most glued tenth" |
| `dedup.window_frames` | **6** | structural: `pre + post` | see respecification below |
| `dedup.max_group_frames` | **29** | 2 × p99 of grouped-run length | also sets the worst-case latency |

**All of these live in `CONTACT_DETECTION_MODEL.json`, not in `config/unified_pipeline.yaml`.**
The shipped config carries `null` for every one, and `enabled: true` with any of them null raises
`ConfigError` at load time. `test_locked_values_are_not_in_the_production_config` enforces it.

### 3.1 Three rules were respecified exactly once each — disclosed, not quietly fixed

All three failed for the *same class of reason*: the wrong statistic family for the job. None
consulted a contact label, because none exists. None was re-specified more than once, and the
rejected original result is recorded next to the replacement.

| rule | original | original result | why it was wrong |
|---|---|---|---|
| `max_gap_frames` | p75 | **0** | p75 of the gap distribution is 0 on every clip — detections are usually adjacent — so a *tolerance* of zero. Measured consequence: trajectory evidence available on only **23.4%** and **15.9%** of development windows. p75 describes the typical gap; a tolerance needs the tail |
| `proximity.threshold` | p90 over the `containment > 0` subpopulation | **0.004** | **degenerate by construction**: the reference population is a strict *subset* of what the threshold selects, so it could only return the gap of already-overlapping boxes. A shuttle box is ~10× smaller than a racket box, so p90 ≈ "the centre is inside the racket" — *the same geometry the confounder produces*. The trigger would have admitted almost exclusively the confounder population |
| `dedup.window_frames` | p90 of candidate spacing | **30** | the spacing distribution is strongly **bimodal** — p25 = 1, p50 = 4, p75 = 50.5, p90 = 223.5 frames — because it pools intra-incident spacing with the quiet intervals *between* incidents. A high percentile of a pooled bimodal distribution lands in the wrong mode and would merge distinct contacts, which the brief forbids |

A harness bug is also recorded: the first version of RULE C reconstructed containment *from* the
gap, which collapsed the reference population to the `gap == 0` set. Gap and containment are now
carried through from the feature extractor as **pairs**.

---

## 4. Results

### 4.1 Disabled-path byte identity — **PASS**

Three arms per clip, real pipeline, real checkpoints: **A** the config block absent entirely,
**B** the block present with `enabled: false`, **C** the block enabled in observe mode.

| clip | frames | A ≡ B byte-identical | extra `system` keys in C | other differences |
|---|---|---|---|---|
| `video1_kff` (1080p) | 120 | **true** | `['contact_candidate']` | **0** |
| `video2_edwin` (720p60) | 240 | **true** | `['contact_candidate']` | **0** |
| `video21_amateur` (negative control) | 120 | **true** | `['contact_candidate']` | **0** |

Also verified: the key is absent from every record when disabled; `contact_detection` is absent
from the manifest when disabled and present when enabled; record count equals unique frame
indices, monotonic, zero duplicates in all three arms; no NaN or Infinity anywhere.

### 4.2 No regression to the existing pipeline — **IDENTICAL**

`scripts/freeze_association_baseline.py --verify` → **300 frames compared, 0 changed**, pinned
config values unmoved, checkpoints unmoved. `outputs/shuttle_association/baseline/verify.json`
records `"identical": true`.

### 4.3 Bounded memory — **PASS**

54,000 frames — half an hour at 30 fps — the same length that caught the identity layer claiming
bounded memory from a 630-frame run and being wrong by 10.4 MB.

| | |
|---|---|
| RSS drift | **+0.34 MB** |
| Buffer occupancy | **14 / 14**, bounded |
| Pending group | bounded |
| Cost | **0.064 ms/frame** |
| Events | 1,349, **0** duplicate grouped frames, 1 flushed |
| Latency | max **23** ≤ bound **38** |
| Statuses exercised | all five |
| Observation states exercised | all five |
| Starved terms | none |

### 4.4 Frozen test — opened **exactly once**

Access-controlled in code, not by discipline: `--frozen` writes
`outputs/contact_detection/frozen_test_access_log.json` and refuses a second run unless a reopen
flag is passed. **`opened: 1`.**

| clip | frames | windows | candidate windows | events | positive | events/min | deterministic |
|---|---|---|---|---|---|---|---|
| `video5_lindan` (720p) | 772 | 754 | 26 | **16** | 10 | 37.31 | true |
| `video21_amateur` (1080p, negative control) | 900 | 870 | **0** | **0** | 0 | 0.00 | true |
| `night_portrait` (720×1280) | 319 | 313 | 1 | **1** | 0 | 5.64 | true |
| **total** | **1,991** | — | 27 | **17** | 10 | 15.37 | **all true** |

De-duplication on `video5_lindan`: 26 candidate windows → 19 runs → 16 published events
(ratio 1.368). Statuses: `CANDIDATE 9`, `AMBIGUOUS 5`, `HIGH_EVIDENCE 1`, `REJECTED 1`.
**Zero duplicate event ids, zero frames grouped into two events, all latency within bound.**

The negative control producing **exactly zero** candidates is the most reassuring number in the
table: on footage that is not badminton the layer says nothing at all.

### 4.5 Candidate rate across all seven clips

| clip | split | resolution | frames | events | events/min | action surface |
|---|---|---|---|---|---|---|
| `video2_edwin` | development | 1280×720 | 1800 | 15 | 30.00 | 2.01% |
| `video1_kff` | development | 1920×1080 | 900 | 10 | 20.00 | 3.29% |
| `video4_allindia` | validation | 1280×720 | 900 | 14 | 28.00 | 4.92% |
| `video3_usopen` | validation | 1920×1080 | 900 | 1 | 2.00 | 0.11% |
| `video5_lindan` | frozen | 1280×720 | 772 | 16 | 37.31 | 3.45% |
| `video21_amateur` | frozen | 1920×1080 | 900 | 0 | 0.00 | 0.00% |
| `night_portrait` | frozen | 720×1280 | 319 | 1 | 5.64 | 0.32% |

**Totals:** 6,491 frames, 2,384 shuttle detections, 6,365 windows, **57 events**,
**18.35 events/min**. Status mix: **59.65% positive**, **36.84% AMBIGUOUS**, **3.51% REJECTED**.

### 4.6 Performance — 720p and 1080p, fresh process per measurement

Fresh subprocess per arm, CUDA synchronisation on, two repeats, medians. In-process A/B is
invalid here: `torch.cuda.max_memory_allocated` is a process-lifetime high-water mark, so a
second arm can only report the first arm's peak or higher.

| | 720p (600 frames) | 1080p (300 frames) |
|---|---|---|
| baseline ms/frame | 324.77 | 346.73 |
| observe ms/frame | 326.39 | 345.21 |
| baseline FPS | 3.06 | 2.85 |
| observe FPS | 3.05 | 2.87 |
| **contact stage ms/frame** | **0.0888** (p95 0.197, p99 0.234) | **0.0741** (p95 0.184, p99 0.206) |
| peak VRAM | 2116.4 MB both arms | 2116.4 MB both arms |
| **VRAM delta** | **0.0 MB** | **0.0 MB** |
| RSS | 2102.6 → 2103.5 MB | 2089.3 → 2090.5 MB |

The end-to-end delta is **+1.62 ms** at 720p and **−1.51 ms** at 1080p. The sign flip is the
honest reading: run-to-run variance in the GPU stages is three orders of magnitude larger than
this layer, so **the end-to-end delta does not resolve it**. The attributable cost is the
directly measured contact stage: **under 0.09 ms/frame**, about **0.03%** of the frame budget.

### 4.7 Tests

| | |
|---|---|
| Existing tests before this work | **568** |
| New tests added (`src/tests/test_contact_detection.py`) | **135** |
| **Total** | **703** |
| **Failures** | **0** |
| Modules | 20 |
| Existing tests modified or weakened | **0** |

---

## 5. Failure modes discovered

1. **The proximity trigger's natural reference population *is* the confounder population.**
   The first RULE C produced a trigger of 0.004 racket diagonals — effectively "the shuttle
   centre is inside the racket box" — which is exactly the racket-head false-positive signature.
   Detected only because the rule was written down and its output inspected. This is the single
   most important finding in the task: a naive proximity trigger on this footage selects *for*
   the known detector failure.

2. **Window-endpoint trajectory estimation smears the event across the whole window.** The first
   implementation reported a 180° direction change on frames 8–12 for a reversal at frame 10,
   because every one of those windows *contained* the reversal. Fixed by averaging **per-step
   unit vectors**, where no step crosses the event. Pinned by
   `test_per_step_vectors_localise_the_event`.

3. **Ranking a de-duplication group by score misplaces the event timing.** Trajectory change is
   unavoidably smeared; proximity is not. The peak is therefore selected by **closest measured
   approach**, with score and then frame index as deterministic tie-breaks. Residual localisation
   uncertainty on synthetic reversals is **±1 frame**.

4. **Adjacent incidents inside one de-duplication window merge, and the group's best-ranked
   status hides the others.** Found while building the soak: a `REJECTED` confounder immediately
   followed by a `HIGH_EVIDENCE` reversal published as `HIGH_EVIDENCE` alone. Correct for one
   incident, misleading for a soak claiming full status coverage. Mitigated by publishing
   `member_status_counts` and appending `GROUPED_FRAMES_DISAGREED_ON_STATUS`; the soak synthetic
   now carries quiet separators.

5. **`AMBIGUOUS` dominates on short windows.** Every event in the 4-second A/B windows was
   `AMBIGUOUS`, and 36.84% of all events across the corpus are. The cause is measured: two-sided
   observability at w=3 is only **0.8013**, so a fifth of detections cannot support a
   trajectory at all.

6. **Two clips produce almost nothing, for opposite reasons.**
   - `video21_amateur`: **zero** candidates. Shuttle detection rate 0.148 and only 8 near-racket
     detections in 900 frames. Terms `direction_change`, `speed_change` and `confounder_guard`
     are reported **starved** — enabled and never fed — which is exactly the instrumentation that
     stops a starved arm being reported as a result.
   - `night_portrait`: detection rate **0.044** (14 detections in 319 frames). One candidate,
     `AMBIGUOUS`.

7. **Detector pathologies visible in the distributions, and inherited rather than caused.**
   `video4_allindia` has shuttle detection rate **0.709** with median per-frame displacement of
   **0.035 px** — a persistent near-static detection, almost certainly a fixed-object false
   positive — and it also has the highest action surface (4.92%). `video3_usopen` shows p90
   displacement of **1,278 px/frame**, i.e. the "shuttle" teleporting across the frame. Both
   inflate candidate counts for reasons that have nothing to do with contact.

8. **A `NONE` record with no reason failed its own schema check.** Found by the new tests: the
   published record must always explain itself, so a `NONE` record now carries the window's
   reason (`TEMPORAL_WINDOW_NOT_YET_COMPLETE`, `NO_RACKET_IN_WINDOW`, …), which is an explanation
   and not an assertion — it names no event, racket, player or score.

9. **A disclosed process hole.** The `--population` stage read the frozen-test clips once,
   after the lock and before `--frozen`, without going through the access log. Nothing was
   re-selected afterwards. Recorded in `frozen_test_access_log.json` under `disclosure` rather
   than left implicit.

---

## 6. Promotion criteria — predeclared, and the result

### 6.1 Measurable without contact labels — **11 / 11 PASS**

| criterion | target | result |
|---|---|---|
| Disabled output byte-identical | block absent ≡ `enabled: false` | **PASS** |
| No skipped or duplicate frames | count = unique indices, monotonic | **PASS** |
| No NaN / Infinity | every record passes `assert_no_nan` | **PASS** |
| Bounded memory | occupancy bounded, RSS drift < 5 MB / 54k frames | **PASS** (+0.34 MB) |
| Deterministic event ids | same clip → same records | **PASS** |
| Duplicate event rate | zero duplicate ids, zero shared frames | **PASS** |
| Latency bounded | observed ≤ declared bound | **PASS** (23 ≤ 38) |
| Acceptable cost | < 1 ms/frame, 0 MB VRAM | **PASS** (0.074–0.089 ms, 0 MB) |
| No regression | frozen baseline IDENTICAL | **PASS** (300/300) |
| Checkpoints unmodified | all four unchanged | **PASS** |
| Candidate coverage | non-zero rate on unseen clips | **PASS** (17 events) |

### 6.2 Not measurable without contact labels — **all NOT_MEASURED**

| criterion | state |
|---|---|
| Contact precision | **NOT_MEASURED** — requires `CONTACT` / `NO_CONTACT` labels |
| Contact recall | **NOT_MEASURED** — requires an enumeration of true contacts |
| Contact F1 | **NOT_MEASURED** |
| False event rate per minute | **NOT_MEASURED** — the *event* rate is measured (18.35/min); whether an event is false is not |
| Event timing error | **NOT_MEASURED** — needs a labelled contact frame |
| Unseen-clip correctness | **NOT_MEASURED** |

### 6.3 The rule, applied

> The feature may **not** be enabled while any criterion in the second table is unmeasured.
> Passing every measurable criterion establishes that the layer is **safe** and **bounded**,
> which is a different claim from **correct**.

Every measurable criterion passes; every accuracy criterion is unmeasured; the blind corpus that
would measure them exists with **0 labels**. Hence **`READY_FOR_MEASUREMENT`**, and the layer
**stays disabled**.

---

## 7. Non-negotiables — verified, not asserted

| Requirement | State | Enforcement |
|---|---|---|
| Shuttle validity gate not enabled | `enabled: false` | `test_no_disabled_component_is_enabled_by_this_layer` |
| Player–Racket Association not enabled | `enabled: false` | same test |
| Player–Racket–Shuttle Association not enabled | `enabled: false` | same test |
| Shuttle temporal filter not enabled | `enabled: false` | same test |
| Shuttle threshold unchanged | **0.55** | same test + frozen baseline pinned values |
| Racket threshold unchanged | **0.45** | same test + frozen baseline pinned values |
| Checkpoints unmodified | all four SHA-256 identical before/after, and identical to the previous task's baseline | `checkpoints_before.json` / `checkpoints_after.json` |
| No hit accuracy claimed | `NOT_MEASURED` everywhere; `hit`/`contact`/`probability`/`confidence` are rejected keys | `test_schema_rejects_calibration_and_contact_language` |
| Left/right pose identity unused | no pose module imported; no pose-shaped field exists | `test_the_component_never_reads_pose_at_all` |
| Wrist trajectory unused | same | same |
| Predicted-player pose unused | a `PREDICTED` player is never even named | `test_a_predicted_player_is_never_named`, schema check |
| Thresholds not selected on the frozen test | lock written before it opened; access log shows `opened: 1` | `test_model_file_declares_the_selection_discipline` |
| No existing label silently altered | none touched; new packets ship unlabelled | `test_packet_labels_are_unfilled_and_that_is_declared` |
| No existing test weakened | 568 → 568 existing, all still passing | `scripts/run_tests.py` |
| No production output field replaced | exactly one additive key under `system` | byte-identity A/B |
| No frame skipped on failure | a raise degrades one field only | `test_failure_never_skips_or_changes_a_frame` |
| Debug visualisation off by default | `debug_visualisation: false` | `test_shipped_config_ships_disabled_and_uncalibrated` |

---

## 8. Recommendation for the next workflow step

**Collect contact labels. Nothing else in this layer is worth changing first.**

The layer is not threshold-limited, it is **evidence-limited**. Its accuracy is unmeasured, and
no amount of further tuning changes that — tuning against no ground truth is how a plausible
number gets manufactured.

1. **Label the 66 existing blind packets** with **two independent human reviewers**, then
   adjudicate disagreements. The infrastructure, the blinding, the strata and the protocol are
   already built; only the labels are missing. This is the single highest-value action available.
2. **Extend the corpus to the predeclared minimum**: ≥ 60 `CONTACT` and ≥ 60 `NO_CONTACT` labels
   across ≥ 4 clip-disjoint clips, with no single clip contributing more than half the positives.
   That bar exists because the shuttle-validity work failed promotion for exactly the opposite
   situation: 8 labels, one clip, mostly one incident.
3. **Then and only then** compute contact precision, recall, F1, event timing error and false
   event rate per minute — with **clip-level** confidence intervals. Do not bootstrap
   neighbouring frames; one incident contributes many correlated frames and the interval would
   come out several times too narrow.
4. **Re-select the policy on development + validation only**, write a *new* decision lock, and
   open a *new* frozen test once.
5. **Investigate two upstream issues that this layer surfaced but cannot fix.** The
   `video4_allindia` near-static detection (rate 0.709, median displacement 0.035 px) and the
   `video3_usopen` teleporting detection (p90 1,278 px/frame) both inflate candidate counts for
   reasons unrelated to contact. Fixing them at the detector would improve this layer for free.
6. **Do not enable this layer, and do not enable any of the four disabled components, to make
   this one look better.** In particular the shuttle validity gate remains
   `DO_NOT_SHIP_ENABLED` on its own evidence, and enabling it would change this layer's input
   without measurement on either side.

### Deliberately not recommended

- **Tuning any threshold.** They are measured selections; the limitation is the absence of
  labels, not the value of a percentile.
- **Adding pose evidence.** Structurally forbidden by the shipped pose quality policy, and
  lifting that restriction requires an independent pose measurement, not a decision here.
- **Adding an `action: gate`.** The only implemented action is `observe`, and a layer whose
  accuracy is unmeasured must not be able to remove anything.

---

## 9. Artefacts

| Path | Contents |
|---|---|
| `MULTI_FRAME_CONTACT_ARCHITECTURE.md` | interface audit, schema, buffering lifecycle, memory bounds, failure isolation |
| `MULTI_FRAME_CONTACT_IMPLEMENTATION_REPORT.md` | this document |
| `CONTACT_CANDIDATE_DATASET_SPEC.md` | blind corpus design, blinding rules, labelling protocol |
| `CONTACT_DETECTION_MODEL.json` | the decision lock: split, rules, selected values, criteria, decision |
| `benchmark/contact_detection_benchmark.json` | 720p / 1080p, fresh processes |
| `src/components/contact_detection.py` | the component |
| `src/tests/test_contact_detection.py` | 135 additive tests |
| `scripts/contact_measure.py` | STEP 4 distributions and threshold selection |
| `scripts/eval_contact_detection.py` | `--ab --soak --population --frozen --finalise` |
| `scripts/make_contact_packets.py` | blind review corpus |
| `scripts/visualise_contact_candidates.py` | debug overlay, off by default, `annotated` / `blind` |
| `scripts/contact_checkpoint_baseline.py` | checkpoint SHA-256 before / after |
| `outputs/contact_detection/measurement/step4_distributions.json` | every measured distribution |
| `outputs/contact_detection/evaluation/step9_disabled_byte_identity.json` | byte-identity A/B |
| `outputs/contact_detection/evaluation/step3_soak.json` | 54,000-frame soak |
| `outputs/contact_detection/evaluation/step11_population.json` | rate across all clips |
| `outputs/contact_detection/evaluation/step11_frozen_test.json` | the single frozen pass |
| `outputs/contact_detection/frozen_test_access_log.json` | `opened: 1`, plus the disclosure |
| `outputs/contact_detection/review_packets/` | 66 blind packets, 0 labels |
| `outputs/contact_detection/keys/packet_key.json` | the join key, kept separate |
| `outputs/contact_detection/review_sheets/` | 66 blind temporal contact sheets |
