# Multi-Candidate Shuttle Recall and Candidate Selection Audit

**Decision: NO_ACTION_DETECTOR_IS_LIMIT**

This is an audit. Nothing was promoted, `keep_best_only` is unchanged, the threshold is
still 0.55, the checkpoint SHA-256 is unchanged, and the production JSONL schema is
untouched.

**The headline: candidate selection accounts for 1.46 pp of lost recall. The detector
finding nothing at all accounts for 32.33 pp.** The 6.8 pp benchmark/production gap is
real and fully explained, but only a fifth of it is a ranking problem.

---

## 1. Exact production candidate pipeline

Traced by re-running the detector with per-stage instrumentation, not by code reading.
Totals over each split:

| stage | valid (1936 frames) | test (1926 frames) |
|---|---:|---:|
| raw per-tile detections (floor 0.01) | 136,498 | 137,253 |
| removed by threshold 0.55 | 133,829 | 134,299 |
| **after threshold** | 2,669 | 2,954 |
| removed by NMS (IoU 0.45) | 1,057 | 1,232 |
| **after NMS → the candidate set** | **1,612** | **1,722** |
| discarded by `keep_best_only` | **199** | **235** |
| production emitted | 1,413 | 1,487 |

Every candidate carries its source tile, tile-local box, frame-space box and score, and
every NMS removal records which survivor suppressed it and at what IoU.

**The entire pool of discarded information is 235 candidates across 1926 frames.** That
bounds everything Top-K could ever recover.

## 2. Candidate count distribution

Candidates per frame after NMS:

| candidates | 0 | 1 | 2 | 3 | 4 | 5 |
|---|---:|---:|---:|---:|---:|---:|
| valid | 523 | 1264 | 102 | 44 | 3 | 0 |
| **test** | **439** | **1299** | **146** | **38** | **3** | **1** |

**Only 9.8% of test frames carry more than one candidate.** On 22.8% the detector
produces nothing at all.

Ground truth per frame (test): 0→310, 1→1452, 2→102, 3→52, 4→9, 5→1. **164 frames carry
more than one annotated shuttle**, making 237 GT instances (12.79%) structurally
unreachable while production emits one detection.

Those multi-GT boxes are not duplicate or motion-trail annotations — median separation is
**36.5 shuttle-widths**, only 1 of 299 pairs overlaps at all, and they appear in 53 of 65
clips. They are genuinely distinct shuttles (adjacent courts, floor shuttles).

## 3. Top-K recall curve — FROZEN HELD-OUT TEST

| strategy | recall | incremental |
|---|---:|---:|
| Top-1 (production) | **60.87%** | — |
| Top-2 | 66.27% | **+5.40 pp** |
| Top-3 | 67.57% | +1.30 pp |
| Top-5 | 67.67% | +0.10 pp |
| Top-10 | 67.67% | +0.00 pp |
| All candidates | **67.67%** | +0.00 pp |

**Recall saturates completely at Top-3.** Validation shows the same shape
(56.27 → 60.83 → 62.18 → 62.28, saturating at Top-5).

## 4. Ground-truth candidate rank distribution

Test split, 1853 GT instances:

| category | n | share |
|---|---:|---:|
| RANK_1 | 1128 | 60.87% |
| RANK_2 | 100 | 5.40% |
| RANK_3 | 24 | 1.30% |
| RANK_4_TO_5 | 2 | 0.11% |
| RANK_6_PLUS | 0 | 0.00% |
| **NO_MATCHING_CANDIDATE** | **599** | **32.33%** |

Validation: 1086 / 88 / 26 / 2 / 0 / **728 (37.72%)**.

**A third of all ground-truth shuttles have no matching candidate at any rank.** No
selection policy can recover them.

## 5. Failure mechanism analysis

Decomposing the recall loss by cause:

| cause | valid | test |
|---|---:|---:|
| **detector produced NO candidate** | 728 (**37.72 pp**) | 599 (**32.33 pp**) |
| additional shuttle on a multi-GT frame (one-per-frame cap) | 95 (4.92 pp) | 99 (5.34 pp) |
| **ranking failure — a false positive outranked the true shuttle** | 21 (**1.09 pp**) | 27 (**1.46 pp**) |
| emitted correctly at rank 1 | 1086 (56.27 pp) | 1128 (60.87 pp) |

**Only 27 GT instances across 21 frames are genuine ranking failures.** Their
`LOWER_CONFIDENCE_THAN_FALSE_POSITIVE` mechanism is real but marginal: the confidence gap
between the selected false positive and the true shuttle has a **median of 0.0205** and a
p90 of 0.0625 — the model rates them almost equally, so no confidence-based re-ranking
would reliably separate them.

Other mechanisms measured:

- **NMS_SUPPRESSED_TRUE_CANDIDATE: 30 instances** (22 near a tile seam) — 1.6% of GT.
  Real, small, and concentrated at tile boundaries, consistent with the earlier finding
  that seams produce ~18% of excess false positives.
- **TILE_MERGE_EFFECT: 0** — coordinate restoration is exact; unit-tested for all 9 tiles.
- **DUPLICATE_RANKING_EFFECT: 0** — ties break deterministically on tile index.
- **POSTPROCESSING_MISMATCH: 0** — see §6.

## 6. Benchmark vs production parity

**Parity holds. The gap is a policy difference, not a bug.**

The audit reproduces both quoted figures exactly from one instrumented run of the
production path on the test split:

| | recall |
|---|---:|
| production (`keep_best_only`, Top-1) | **0.6087** |
| benchmark (scores all surviving candidates) | **0.6767** |
| gap | **0.0680** |

These match the 0.6087 / 0.6767 / ~6.8 pp in the task statement to four decimals. The
benchmark greedily matches *every* candidate against *every* GT box; production emits one
detection. On a frame with one GT and one candidate the two agree exactly — the gap is
confined to multi-GT frames and to frames where rank 1 is a false positive.

`test_benchmark_production_parity` pins this so it cannot be re-diagnosed as a defect.

**No implementation bug was found.** No fix was required, so none was made.

## 7. Oracle upper bound — UPPER_BOUND_NOT_DEPLOYABLE

Selecting the best-matching candidate per GT using the labels. Evaluation only; never
deployable.

| | valid | test |
|---|---:|---:|
| production Top-1 recall | 0.5627 | 0.6087 |
| **oracle recall** | 0.6228 | 0.6767 |
| **maximum recoverable gain** | **+6.01 pp** | **+6.80 pp** |

A perfect, cheating selector gains 6.8 pp. Of that, **5.34 pp requires emitting more than
one shuttle per frame** (the multi-GT cap) and only **1.46 pp is reachable by better
ranking within a one-per-frame policy**.

## 8. Top-K precision / false-positive cost — FROZEN HELD-OUT TEST

| strategy | recall | precision | F1 | cand/frame | FP/frame | FP/min @30fps |
|---|---:|---:|---:|---:|---:|---:|
| **Top-1 (production)** | **0.6087** | **0.7586** | **0.6754** | 0.772 | **0.1864** | **335.5** |
| Top-2 | 0.6627 | 0.7331 | 0.6961 | 0.870 | 0.2321 | 417.8 |
| Top-3 | 0.6757 | 0.7292 | 0.7014 | 0.891 | 0.2414 | 434.6 |
| Top-5 | 0.6767 | 0.7282 | 0.7015 | 0.894 | 0.2430 | 437.4 |

Top-2 buys **+5.40 pp recall** for **−2.55 pp precision** and **+82 false positives per
minute**. F1 improves +0.021.

This is a genuine trade, not a free win — and it is the *same* trade the 0.35 → 0.55
promotion deliberately made in the opposite direction. That promotion accepted −4.6 pp
recall to halve false positives; adopting Top-2 now would give back roughly half of that
precision gain. **Doing both would be self-cancelling.**

## 9. Experimental candidate selection

**Not performed, deliberately.** STEP 8 is gated on "only if the audit shows meaningful
recoverable recall". It does not: the ceiling for any one-per-frame ranking policy is
**1.46 pp**, and the confidence gap in those 27 cases has a median of 0.0205 — the
detector does not rank them wrongly by much, it rates them almost equally. Building and
tuning a selector for 1.46 pp of theoretical headroom, against a signal that weak, is not
supported by this evidence.

Emitting Top-K is a **schema and product change**, not a selection policy — the additional
5.34 pp are *other shuttles in the frame*, not the shuttle in play. Whether downstream
analytics wants them is a product question this audit cannot answer.

## 10. Held-out evaluation

Protocol: the audit was developed and all distributions measured on the **validation**
split; `--stage audit` refuses to run on test. The test split was opened once, by
`--stage frozen`. Nothing was tuned on it — there was nothing to tune, since no policy was
selected.

Both splits agree on every conclusion: recall saturates by Top-3, NO_MATCHING_CANDIDATE
dominates (37.7% / 32.3%), ranking failures are ~1 pp, oracle gain ~6–7 pp.

## 11. Unseen / night video

**MEASURED** (300 frames, Pixel 6 night clip):

| | |
|---|---:|
| candidates/frame | 0.0467 |
| frames with ≥1 candidate | 14 |
| **frames with >1 candidate** | **0** |
| **candidates discarded by `keep_best_only`** | **0** |
| detection runs / single-frame runs | 8 / 6 (share 0.75) |
| runtime | 213.6 ms/frame |

**On the night clip the candidate set is never larger than one, so Top-K is exactly
equivalent to Top-1 and can recover nothing.** The multi-candidate hypothesis has no
purchase on the footage where the detector struggles most.

**MANUALLY_AUDITED** — none. With zero multi-candidate frames there is nothing to
adjudicate; presenting samples would imply an effect that was not observed.

**UNKNOWN** — true recall and true precision on this clip. It has no labels and no
accuracy claim is made.

## 12. Regression

Production is unchanged and verified:

| | |
|---|---|
| shuttle threshold | **0.55** |
| `keep_best_only` | **true** |
| temporal filter | **disabled** |
| checkpoint SHA-256 | `f26ba4eb87d5a1f44728396a0f324e3c351c8f7f…` unchanged |
| JSONL schema | unchanged |
| protected legacy files | untouched |

## 13. Test results

**199 tests passing, 0 failing** (179 existing, unmodified + 20 new).

`src/tests/test_shuttle_candidate_audit.py` covers all 16 mandatory cases: single
candidate · sorted candidates · true below false · NMS removal (with suppressor
recorded) · tile-merge survival · empty frame · coordinate transformation for all 9 tiles
· deterministic ranking · tied confidence · Top-K > candidate count · `keep_best_only`
compatibility · benchmark/production parity · identical inputs → identical outputs ·
production unchanged when experimental disabled · no future-frame dependency ·
configuration validation.

Plus: stage counts internally consistent, all-below-threshold yields nothing, audit
constants match the production config, seam geometry matches production.

## 14. Performance

The audit is offline tooling and is **not** a production runtime component. Instrumented
caching runs at ~4.7 img/s (detector-bound, unchanged from production's 209 ms/frame);
the offline analysis over 1926 frames takes seconds. **No production latency or memory
was affected, because the production path was not modified.**

No experimental policy was benchmarked, because none was built (§9).

## 15. Production recommendation

### **NO_ACTION_DETECTOR_IS_LIMIT**

The decision rule in the brief resolves cleanly:

> *If Top-K recall barely improves and NO_MATCHING_CANDIDATE dominates → the detector is
> the bottleneck.*

**NO_MATCHING_CANDIDATE is 32.33% of all ground truth** — 22× larger than the 1.46% that
ranking costs. Recall saturates at Top-3, and the total oracle headroom is 6.8 pp, of
which 5.34 pp needs a multi-shuttle output policy rather than better selection.

The hypothesis that production discards true shuttles through `keep_best_only` is
**partly true but small**: 235 candidates are discarded on the test split, and they
contain 27 true shuttles that a false positive outranked. That is 1.46 pp.

### Recommended next action

**Targeted detector improvement, not selection or tracking.** Specifically: the 32.33% of
shuttles with no candidate at any rank is where the recall lives. From the earlier
detector validation, that population is dominated by `FALSE_NEGATIVE_SMALL` (52.6% of
misses, median GT 7.6 px) — so the highest-value work is data or model capacity aimed at
very small, low-contrast shuttles, not post-processing.

**Do not proceed to shuttle tracking on the current candidate set.** A tracker consumes
detections, and a third of the shuttles are simply absent; tracking cannot recover an
observation that was never made.

One further finding worth recording for the product owner: **164 test frames contain more
than one genuinely distinct annotated shuttle.** If downstream analytics only ever cares
about the shuttle in play, then 5.34 pp of the measured "recall loss" is not a loss at
all, and the true production recall ceiling is correspondingly higher than the benchmark
figure suggests.
