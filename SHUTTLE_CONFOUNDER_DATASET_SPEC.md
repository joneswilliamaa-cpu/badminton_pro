# Shuttle Confounder Dataset Specification (STEP 2)

**Generated from** `outputs/shuttle_validity/evaluation/step2_dataset.json`.

## Headline

**Sufficiency verdict: `NOT_MEASURED`** for any promotion claim about
RACKET_CONFOUNDER rejection.

- the VALIDATION split has ZERO labels, so thresholds can only be selected on development
- the FROZEN TEST contains ZERO RACKET_CONFOUNDER labels, so confounder rejection cannot be bounded on held-out data
- all 8 RACKET_CONFOUNDER labels come from ONE clip, so no clip-level interval is computable for the class

> The dataset is too small and too concentrated to support a promotion claim about RACKET_CONFOUNDER rejection. Reported as NOT_MEASURED rather than as a confidence interval.

## Totals

| quantity | value |
|---|---|
| population episodes (every shuttle detection in the corpus) | **2384** |
| sampled episodes (review packets built) | 120 |
| **labelled episodes** | **35** |
| unlabelled sampled episodes | 85 |
| OTHER_CONFOUNDER | 3 |
| RACKET_CONFOUNDER | 8 |
| REAL_SHUTTLE | 23 |
| UNCERTAIN | 1 |

## Label counts by split - the decisive table

| split | OTHER_CONFOUNDER | RACKET_CONFOUNDER | REAL_SHUTTLE | UNCERTAIN | total |
|---|---|---|---|---|---|
| **development** | 0 | 8 | 11 | 1 | 20 |
| **validation** | 0 | 0 | 0 | 0 | 0 |
| **frozen_test** | 3 | 0 | 12 | 0 | 15 |
| **held_out_small** | 0 | 0 | 0 | 0 | 0 |

Two facts in this table determine the whole outcome of this task:

1. **The validation split has ZERO labels** - 40 episodes were sampled and none were
   labelled. Threshold selection therefore had to happen on DEVELOPMENT alone. That is
   weaker than the brief asks for and is reported as such, not relabelled.
2. **The frozen test contains ZERO `RACKET_CONFOUNDER` labels.** The benefit this
   component exists to deliver cannot be bounded on held-out data at all.

## Split

- Unit: **SOURCE VIDEO**
- Declared before any label existed: **True**

| split | clips | population episodes |
|---|---|---|
| development | `video2_edwin` | 596 |
| validation | `video4_allindia`, `video1_kff` | 842 |
| frozen_test | `video5_lindan`, `video3_usopen` | 799 |
| held_out_small | `video21_amateur`, `night_portrait` | 147 |

**Why by source video.** Adjacent frames of one rally are near-duplicates of each
other. A random frame-level split would put a frame in train and its neighbour in
test and would measure memorisation of a rally. Splitting by source also separates
camera, venue, lighting, kit and broadcast style - which is what a new upload actually
differs by.

## Source videos

| clip | resolution | fps | window | source file present | bytes |
|---|---|---|---|---|---|
| `night_portrait` | 720x1280 | 30.0 | 0.0s +30.0s | True | 2925676 |
| `video1_kff` | 1920x1080 | 30.001 | 200.0s +30.0s | True | 328772960 |
| `video21_amateur` | 1920x1080 | 30.0 | 30.0s +30.0s | True | 43503047 |
| `video2_edwin` | 1280x720 | 60.0 | 300.0s +30.0s | True | 270088292 |
| `video3_usopen` | 1920x1080 | 30.0 | 200.0s +30.0s | True | 324123910 |
| `video4_allindia` | 1280x720 | 30.003 | 40.0s +30.0s | True | 59933869 |
| `video5_lindan` | 1280x720 | 30.001 | 0.0s +30.0s | True | 6437623 |

Each clip is ONE contiguous window from ONE distinct source file. No two clips share
a source, so there is no overlapping footage between splits by construction.

## Population by overlap band

| band | population | share |
|---|---|---|
| `near_no_overlap` | 1761 | 0.7387 |
| `no_racket_in_frame` | 416 | 0.1745 |
| `inside_0.95+` | 135 | 0.0566 |
| `partial_0.25-0.95` | 49 | 0.0205 |
| `touching_0.01-0.25` | 23 | 0.0097 |

`inside_0.95+` is the confounder-relevant band. It is **135 of 2384 detections (5.66%)** - a rare event, which is why
the sample had to be stratified and why the positive class is small.

## Leakage audit

**Grouping key:** tuple of rounded published shuttle + racket box coordinates.

> SHA-256 catches byte-identical files only, and filename-derived grouping and a clip-parser bug have each produced a false no-leakage result in this repository before. Pose accuracy separately found 24 cross-split pixel-duplicate pairs that were invisible to BOTH SHA-256 and clip grouping.

Checks performed:

- byte-identical duplicates (source file size + existence)
- filename variation (clip id is assigned by the capture manifest, not parsed from a filename)
- pixel-near duplicates (minimum frame separation within a clip)
- overlapping source footage (one contiguous window per distinct source file; no two clips share a source)
- clip parser failures (clip ids come from the manifest keys, so there is no parser to fail)

| check | result |
|---|---|
| exact duplicate groups in the population | 82 |
| **cross-split duplicate groups** | **0** |
| source files sharing a byte size | none |
| enforced minimum frame separation within a clip | 10 |

Minimum observed frame gap between sampled episodes, per clip:

| clip | min frame gap |
|---|---|
| `video2_edwin` | 10 |
| `video5_lindan` | 11 |

## Known limitations of this corpus

- **8 RACKET_CONFOUNDER labels, one clip, substantially one incident.** No clip-level
  interval is computable for the class.
- **85 of 120 sampled episodes are unlabelled.** They are listed in the JSON. They
  were NOT labelled during this task, because by the time the corpus was reached the
  per-signal AUCs had already been read - so anyone labelling now is a contaminated
  reviewer, and adding labels after seeing model output is the contamination the
  protocol exists to prevent.
- **`video21_amateur` is not badminton** - it is a screen recording of a football
  coaching dashboard - and `night_portrait` has 14 shuttle detections in total. Both
  are controls, not evaluation data.
- **One reviewer, no inter-annotator agreement.**

