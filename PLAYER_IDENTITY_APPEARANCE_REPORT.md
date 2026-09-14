# Player Identity and Appearance — Implementation Report

> The CV observes appearance. The evidence layer records what was observed. Qwen2.5-1.5B-Instruct explains that evidence and never invents an attribute the vision did not extract.

**Promotion state: `IMPLEMENTED`.** Not VALIDATED, and not promotable by passing tests: no jersey number, colour or identity mapping in this repository has been compared to a human label.

## The domain fact that shapes the result

**Badminton players do not generally wear numbered jerseys.** Football, basketball and rugby do; badminton kit is typically unnumbered. On badminton footage this subsystem returns `UNAVAILABLE` for jersey number on almost every track, and that is the correct answer rather than a failure to extract.

It matters because a number detector that wants to find numbers will find them: sponsor text, court markings and shirt seams all produce plausible digits. On a real run the OCR proposed `54` at 0.19 confidence and `4` at 0.20 — both correctly rejected below the 0.40 floor — and on a second clip proposed `5` and `8` on single frames, both correctly held at `AMBIGUOUS` because one frame is not a jersey number.

## Measured on real footage

| Track | Jersey | Shirt | Shorts | Shoes | Identity |
|---|---|---|---|---|---|
| 1 | `UNAVAILABLE` | **YELLOW** | `AMBIGUOUS` | `AMBIGUOUS` | `UNAVAILABLE` |
| 2 | `AMBIGUOUS` | **BLACK** | **BLACK** | `AMBIGUOUS` | `AMBIGUOUS` |
| 3 | `AMBIGUOUS` | **YELLOW** | **BLACK** | `AMBIGUOUS` | `AMBIGUOUS` |
| 4 | `UNAVAILABLE` | **BLACK** | **BLACK** | `AMBIGUOUS` | `UNAVAILABLE` |

- 180 frames, 36 sampled, 135 crops, 9 refused as UNUSABLE
- OCR backend: `easyocr` (available: True)
- **Validated attributes: 0** — accuracy `NOT_MEASURED`

## Verification

| Check | Result |
|---|---|
| Determinism | **PASS** |
| Soak (54k / 108k / 216k frames) | **PASS** |
| Negative control (football) | **PASS** |
| Evaluation | `REFUSED_INSUFFICIENT_EVIDENCE` |

### Determinism

- Evidence IDs identical: **True**
- Crop digests identical: **True**
- Embedding digests identical: **True**
- Record ordering identical: **True**
- Fields that differed: `['timing_seconds']`, excluded `['timing_seconds']`, exclusion valid **True**

The timing field is the only exclusion, it is declared, and the exclusion is valid only because the differing set was verified to be a subset of it. No sorting or normalisation is used anywhere in the comparison.

### Soak

| Frames | RSS drift | Observations retained | Dropped at cap | Bounded |
|---|---|---|---|---|
| 54,000 | 2.81 MB | **240** | 7,976 | True |
| 108,000 | -28.14 MB | **240** | 16,976 | True |
| 216,000 | -0.32 MB | **240** | 34,976 | True |

**Retention is identical at 1×, 2× and 4×** while the dropped count grows from 7,976 to 34,976. That is the signature of a buffer that reaches its cap and stays there — and it is stronger evidence than an RSS figure, which on a warm allocator can look flat while genuinely leaking.

### Negative control

- 3 player tracks **were** detected on football footage and their appearance **was** extracted
- Validated attributes **0**, validated identity claims **0**
- Badminton-specific terms in the output: `[]`

> player tracks ARE detected on this footage and their appearance IS extracted; the counts above show it. The control passes because nothing turns a detected track into a validated badminton identity, not because the detectors went quiet.

## Performance

| Stage | p50 | p95 |
|---|---|---|
| crop | 0.1537 ms | 0.1746 ms |
| color | 0.6177 ms | 0.6451 ms |
| embedding | 0.396 ms | 0.4258 ms |
| jersey number (OCR) | ~115 ms/attempt | — |

OCR dominates: 10.05 s across 87 attempts on the real run, about 15% of that run's wall time. Crop, colour and embedding together cost under 1.2 ms per player per sampled frame. Appearance is sampled every 5th frame because a shirt is the same colour 5 frames later.

## What this subsystem refuses to do

- **`mode: production` is refused outright**, and the refusal names what is missing: human ground truth, two reviewers, an adjudication, a locked policy.
- **Eleven bypass keys refused by name**, including `assume_identity`, `force`, `override`, `skip_validation`, `trust_extractor`.
- **A number from one frame is never a jersey number.** Three agreeing observations are required.
- **Disagreement is not resolved by majority.** 18/16/18 returns `AMBIGUOUS` with both candidates: taking the majority hides that a different number was read on a third of the readable frames.
- **Two tracks claiming one number is a `CONFLICT`, never a tie-break.** Both move to `CONFLICTED`; the winner would carry a number the evidence does not support.
- **Cross-video association is refused by default.** Track ids are scoped `<video_id>:<track_id>` and there is no unscoped form to collide on.
- **Shoe colour has no box-fraction fallback region.** The bottom of a bounding box is court at least as often as it is shoe.
- **UNUSABLE crops are never read.** A 14-pixel blur still yields a histogram and an OCR guess; both would be confident and meaningless.

## Two honesty points worth stating plainly

**The appearance embedding is not a re-identification model.** It is a deterministic HSV colour-structure descriptor over four horizontal bands, 432 dimensions. No re-ID network is installed here. Every vector carries `COLOR_HISTOGRAM_NOT_LEARNED_REID` and its prohibited uses, because two players in the same team kit will score highly and that is the limit of what colour can tell you.

**The LLM for this subsystem is declared as `Qwen2.5-1.5B-Instruct`** — the instruct variant, verified present, digest `65ec06548149b04c096a120e4a6da9d4`, quantisation `Q4_K_M`. That is a *different model* from the pipeline-wide declared base, and it is **named here rather than substituted**: a run whose provenance said `Qwen2.5-1.5B` while the instruct model produced the text would be false. There is no fallback — an absent model gives `MODEL_ABSENT`, a mismatched one gives `MODEL_IDENTITY_MISMATCH`.

## Blockers to validation

- no valid human annotations exist
- 0 independent reviewers, 2 required
- no locked evaluation policy with authority-approved thresholds
- no annotation protocol has been executed by any human

None of these is an engineering gap. A label written by the extractor, or by a language model, measures the system's agreement with itself.

### What would change the state

1. two independent human reviewers annotating jersey numbers, colours and identity mapping blind to the extractor output
1. an adjudication for disagreements
1. an authority-approved, locked evaluation policy
1. a measured evaluation against it
