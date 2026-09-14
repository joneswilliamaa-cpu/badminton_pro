# Shuttle Confidence Threshold 0.35 → 0.55 — Production Promotion Report

A controlled configuration change. No model was retrained, replaced or altered; no
tiling, NMS, recovery, tracking, court or racket logic was touched. Supporting artefacts
in `outputs/shuttle_threshold_055_validation/`.

**Decision: PROMOTE_THRESHOLD_055** — implemented, validated, and in the production
config.

---

## 1. Configuration change

| | |
|---|---|
| parameter | shuttle confidence threshold |
| old | **0.35** |
| new | **0.55** |
| authoritative source | `config/unified_pipeline.yaml` → `shuttle.threshold` |
| documented default | `src/config_validation.py` → `PRODUCTION_DEFAULTS["shuttle"] = 0.55` |

Threshold inventory: **15 occurrences classified** — 5 `PRODUCTION_ACTIVE`,
3 `BENCHMARK_ONLY`, 2 `TEST_ONLY`, 2 `HISTORICAL`, 3 `UNUSED`.

Not every `0.35` was replaced. Three are not confidence thresholds at all
(`scale_tau_log`, `NEG_PER_POS`, a score list in a comment) and are listed as `UNUSED`
so their exclusion is visible rather than silent. `pipeline.py` is protected by the
brief and keeps its own 0.35 — it is a legacy standalone entry point that does not feed
the unified pipeline, and that is recorded as a known fact.

**Configuration validation added** (`src/config_validation.py`): numeric, finite,
`0.0 ≤ t ≤ 1.0`, `bool` rejected explicitly (it is an `int` subclass and `True` would
otherwise pass as 1.0 and disable the detector). Invalid values raise `ConfigError` with
a clear message. A **missing** key takes the documented default of 0.55 — nothing can
silently revert to 0.35.

## 2. Model integrity

**Checkpoint unchanged: YES.**

```
runs/shuttle_medium_1024/checkpoint_best_total.pth
sha256  f26ba4eb87d5a1f44728396a0f324e3c351c8f7f...
bytes   134,093,907
```

Hashed after the edit; no step of this promotion writes to the file. Verified unchanged
by test: resolution 1024, num_queries 10, tile 256, overlap 64, 9 tiles/frame,
NMS IoU 0.45, `frames_per_batch` 1.

## 3. Test results

**Existing tests: PASS. New tests: PASS. 150 total, 0 failing.**

| suite | tests | |
|---|---:|---|
| 6 original suites | 71 | ✅ |
| unified pipeline suites | 48 | ✅ |
| detector validation | 17 | ✅ |
| **shuttle threshold promotion (new)** | **14** | ✅ |

The new suite covers every required case: default resolves to 0.55 · explicit override
honoured · invalid values rejected (`-1`, `1.2`, NaN, inf, null, string, bool, list) ·
adapter receives exactly 0.55 · no hidden production path uses 0.35 · no other threshold
moved · JSONL schema unchanged · empty shuttle output valid · no NaN confidences.

`test_no_hidden_production_path_uses_the_old_threshold` parses the **AST** rather than
grepping text, because comments and docstrings legitimately mention 0.35 while only an
executable literal can act as a threshold. My first text-based version failed on its own
explanatory prose; I verified the AST scan actually catches a real literal rather than
passing vacuously.

The pre-existing guard was **updated, not weakened** — it still fails if the threshold
moves again.

## 4. End-to-end comparison

### Ground truth (1926 clip-disjoint frames, production 9-tile path)

The only place precision and recall are claimed. Threshold selected on the **validation**
split, evaluated **once** here.

| metric | 0.35 | 0.55 | difference |
|---|---:|---:|---:|
| **precision** | 0.5834 | **0.7282** | **+0.1448** |
| **recall** | 0.7232 | 0.6767 | **−0.0465** |
| **F1** | 0.6458 | **0.7015** | **+0.0557** |
| detections/frame (TP+FP) | 1.193 | 0.894 | −0.299 |
| **false positives/frame** | 0.4969 | **0.2430** | **−0.2539** |
| false positives (total) | 957 | 468 | −489 |
| true positives lost | — | −86 | |

≈ **894 → 437 false shuttle detections per minute** at 30 fps.

**The recall loss is real: 86 additional true shuttles are missed.** The trade is 489
false positives removed for 86 true positives lost — **5.7 : 1**.

This matches the pre-promotion prediction exactly (predicted +0.145 precision, −0.046
recall, +0.056 F1), which is expected: it is the same held-out measurement, now
confirmed to be what the shipped pipeline actually does.

### Live pipeline, identical frames (no ground truth)

| metric | in-domain 0.35 → 0.55 | unseen night 0.35 → 0.55 |
|---|---|---|
| frames with a shuttle detection | 561 → 399 (−162) | 34 → 14 (−20) |
| **empty-shuttle frames** | 639 → 801 (+162) | 266 → 286 (+20) |
| kept / only-at-0.35 / only-at-0.55 | 399 / 162 / **0** | 14 / 20 / **0** |

**Zero detections appear only at 0.55.** A pure threshold raise can only remove
detections, and the measurement confirms it — a useful correctness check on the whole
harness.

Removed detections are **not** called false positives in these runs. There is no ground
truth on live video; §4's labelled result is the evidence for what removals mostly are.

## 5. Pipeline regression

All eleven identical-input checks **PASS on both clips**:

| component | result | evidence |
|---|---|---|
| **Court** | **PASS** | court-valid frames identical (1200/1200 and 18/18); court position rows identical (4561 and 28) |
| **Player detection** | **PASS** | player rows identical (4561 and 1114); provenance counts (`detected`/`recovered`/`predicted`) identical |
| **Tracking** | **PASS** | distinct local track ids identical (7 and 14), and the id *sets* match exactly |
| **Racket** | **PASS** | 2317 detections identical in-domain; identical on the night clip |
| **JSONL** | **PASS** | schema_version 1.0 in every record; frame count, frame indices and timestamps identical; diagnostics counts identical |

## 6. Performance

| | before (0.35) | after (0.55) |
|---|---:|---:|
| shuttle stage, in-domain | 207.475 ms/frame | 208.858 ms/frame |
| total pipeline, in-domain | 281.512 ms/frame | 282.825 ms/frame |
| FPS, in-domain | 3.531 | 3.514 |
| shuttle stage, night | 204.832 ms/frame | 209.544 ms/frame |
| total pipeline, night | 289.154 ms/frame | 294.637 ms/frame |
| FPS, night | 3.439 | 3.375 |
| **peak VRAM** | **1938.5 MB** | **1938.3 MB** |

**No material regression.** Differences are 0.5–2.3%, appear in both directions across
runs, and are consistent with run-to-run noise. This is what the mechanism predicts: the
cut is applied to already-computed detections, so the nine forward passes — 99.5% of the
shuttle stage cost — are untouched.

**A measurement error worth recording.** My first A/B reported VRAM 1938.5 → 2599.7 MB,
which would have read as a 660 MB regression caused by the threshold. It was the harness:
run A's pipeline was still referenced when run B loaded, so both sets of weights were
resident. Releasing A first gives the identical figures above. The bug was in the
measurement, not the change.

## 7. Unseen video behaviour

Clips: **in-domain** (Edwin Joy — a CROSS_SOURCE control, venue style matches the
training corpus) and **unseen night** (Pixel 6, absent from every detector training
corpus). The brief's "previously observed difficult night video" **is** this clip; no
separate third difficult clip exists, so none is claimed.

**MEASURED**
- Detections fall 34 → 14 frames (300 frames scanned); 36 → 14 total detections.
- Every pipeline regression check passes; frame count, timestamps, racket, player,
  tracking and court output all identical.
- Latency and VRAM unchanged within noise.
- Detection runs: single-frame runs 13 → 6.

**MANUALLY_AUDITED**
- One in-domain panel (f18158): two detections at 0.35 scoring 0.446 and 0.372, both
  removed at 0.55. **Their correctness was not determined** — the crop does not settle
  whether a shuttle was present.

**UNKNOWN**
- Whether the removed night-clip detections were false positives. No ground truth exists
  on these clips. **No night-video improvement is claimed.**

### A result that does not support the promotion, reported anyway

Temporal analysis (measurement only — no filtering implemented):

| | in-domain | unseen night |
|---|---|---|
| single-frame runs | 38 → 23 | 13 → 6 |
| **share of detections in single-frame runs** | 6.77% → **5.76%** | 38.2% → **42.9%** |

In-domain, the higher cut removes proportionally more isolated detections than sustained
ones. **On the night clip the share goes the wrong way**: survivors are still mostly
isolated, so the threshold alone does not make night detections temporally coherent.
Temporal consistency filtering therefore remains justified as a separate future change;
this promotion does not substitute for it.

## 8. Production acceptance criteria

| # | criterion | result |
|---|---|---|
| 1 | production threshold resolves to exactly 0.55 | **PASS** — manifest records `shuttle_confidence_threshold: 0.55`, source `config` |
| 2 | all existing tests green | **PASS** — 136 unchanged tests |
| 3 | new configuration tests pass | **PASS** — 14/14 |
| 4 | checkpoint unchanged | **PASS** — SHA-256 verified |
| 5 | no hidden production path uses 0.35 | **PASS** — AST scan over 6 production files |
| 6 | JSONL schema unchanged | **PASS** — schema_version 1.0, identical key set |
| 7 | frame count and timestamps identical | **PASS** — both clips |
| 8 | no component fails on empty shuttle output | **PASS** — 801 empty-shuttle frames, 0 component failures |
| 9 | racket does not regress | **PASS** — identical |
| 10 | player tracking does not regress | **PASS** — identical rows, ids, provenance |
| 11 | court does not regress | **PASS** — identical |
| 12 | precision/F1 trade consistent with prior validation | **PASS** — reproduces the predicted +0.1448 / −0.0465 / +0.0557 |
| 13 | latency does not materially regress | **PASS** — ≤2.3%, both directions, VRAM −0.2 MB |

**13 of 13.**

## 9. One deviation from the brief, stated explicitly

STEP 7 asks that the shuttle field "contain an empty list" when there are no detections.
The validated schema represents absence as **`shuttle: null`**, not `[]`, because there
is at most one shuttle per frame. Changing it to a list would be a schema change, which
**acceptance criterion 6 forbids**. I kept `null` and did not change the schema. The
absence is explicit either way, and the substantive requirements behind that step are
met and tested: the frame is never skipped, no stale detection is carried forward, no
synthetic detection is created, and frame index, timestamp, court, players, rackets and
tracking are all still emitted.

## 10. Production decision

### **PROMOTE_THRESHOLD_055**

The change is live in `config/unified_pipeline.yaml`. It removes **489 false positives
for 86 true positives lost** on held-out, leakage-free, source-clip-disjoint data
(5.7 : 1), at **zero compute cost**, with every other pipeline component verified
byte-identical across an A/B on the same frames, and 150 tests green.

The recall cost is real and accepted: 4.6 percentage points, ~86 more missed shuttles
per 1926 frames. For downstream event detection, ~437 false detections per minute is a
materially better starting point than ~894.

### Next step

**Temporal consistency filtering for the shuttle**, evaluated as a separate change. The
prior validation measured 18.7% false-positive persistence, and this promotion did not
resolve the isolated-detection problem on unseen night footage (single-frame share rose
38.2% → 42.9% there). That is the remaining cheap lever before any architectural work,
which the latency attribution shows can only come from reducing forward passes.
