# Production Full-Stack Enablement Report

> **Enabled for production runtime does not mean validated for analytical correctness.**

The complete downstream chain is switched on and executing. Nothing about that changed what is known to be true. Every downstream component below is `ENABLED` and `NOT_VALIDATED`, because no contact, shot, rally or attribution this repository produces has ever been compared to a human label.

## Final decision: two independent dimensions

| Component | Runtime | Evidence | Accuracy |
|---|---|---|---|
| court_detection | ENABLED | MEASURED | see per-layer audits |
| player_tracking | ENABLED | MEASURED | see per-layer audits |
| pose | ENABLED | MEASURED | see per-layer audits |
| racket_detection | ENABLED | MEASURED | see per-layer audits |
| shuttle_detection | ENABLED | MEASURED | see per-layer audits |
| **contact_detection** | ENABLED | NOT_VALIDATED | NOT_MEASURED |
| **contact_event_segmentation** | ENABLED | NOT_VALIDATED | NOT_MEASURED |
| **player_racket_attribution** | ENABLED | NOT_VALIDATED | NOT_MEASURED |
| **contact_event_attribution** | ENABLED | NOT_VALIDATED | NOT_MEASURED |
| **shot_feature_extraction** | ENABLED | NOT_VALIDATED | NOT_MEASURED |
| **shot_classification** | ENABLED | NOT_VALIDATED | NOT_MEASURED |
| **rally_segmentation** | ENABLED | NOT_VALIDATED | NOT_MEASURED |
| **player_performance_analytics** | ENABLED | NOT_VALIDATED | NOT_MEASURED |
| **match_analytics** | ENABLED | NOT_VALIDATED | NOT_MEASURED |
| **llm_performance_analysis** | ENABLED (FAIL_CLOSED_MODEL_ABSENT) | NOT_VALIDATED, grounding ENFORCED | NOT_MEASURED |

`RUNTIME_STATUS` says whether the component executes. `EVIDENCE_STATUS` says whether anyone has checked that what it emits is true. This task moved the first and could not move the second.

### Why three enabled components still say `mode: experimental`

`rally_segmentation`, `player_performance_analytics` and `match_analytics` refuse `mode: production` in their own resolvers. Those refusals are load-bearing: they exist because the layers' accuracy is `NOT_MEASURED` and no promotion policy is locked. Weakening one so a label could read *production* would trade a true statement for a comfortable one, and would be precisely the *weaken existing refusal behaviour* this task forbids. The runtime is fully enabled either way. `mode` describes evidence, not execution.

## 1. Configuration

- **10/10** downstream components enabled, each resolved by **its own validator**.
- **0** refused.
- There is no `enable_all` key. Every component is listed explicitly in `PRODUCTION_FULL_STACK_CONFIG.yaml` and accepts or refuses on its own terms; a refusal is reported, never worked around.
- Thirteen bypass keys (`enable_all`, `force`, `override`, `promote`, `mark_validated`, and others) remain refused **by name**.

## 2. End-to-end runs

Counts are keyed **by status**. There is deliberately no combined `contact_events` total: one candidate plus seven ambiguous plus four rejected is not twelve contacts, and a reader cannot un-collapse a single number.

| Clip | Content | Frames | Contact candidates | Contact events | Shots | Rally candidates | Player records |
|---|---|---|---|---|---|---|---|
| video2_edwin | 720p60 badminton | 480 | 2/0/4/1 | 1/7/4 | 1 | 3 | 5 |
| video1_kff | 1080p broadcast badminton | 240 | 0/0/0/0 | 0/0/0 | 0 | 4 | 8 |
| video4_allindia | 720p multi-player badminton | 240 | 0/1/0/1 | 1/0/1 | 1 | 1 | 6 |
| video21_amateur | NEGATIVE CONTROL - football, not badminton | 240 | 0/0/0/0 | 0/0/0 | 0 | 3 | 8 |

Contact candidate column is `CANDIDATE/HIGH_EVIDENCE/AMBIGUOUS/REJECTED`; contact event column is `CANDIDATE/AMBIGUOUS/REJECTED`.

### What the runs actually show

- **Attribution never assigned a hitter.** Across all four clips `contact_event_attribution` returned `UNAVAILABLE` on every frame but one, which returned `AMBIGUOUS`. Zero events were attributed to a player. That is the required behaviour, since a hitter must never be assigned merely because an event needs one, but it also means the attribution layer contributed no usable output on this footage.
- **The 1080p broadcast clip produced zero contact candidates** over 240 frames; only 39 of those frames carried a shuttle node at all. This is consistent with the measured shuttle recall ceiling near 0.68, which is worse on broadcast framing.
- **Rally candidates appear on the football control** (3 candidates over 18 frames). Rally segmentation keys on motion and court geometry, not on badminton. The control exists to show these never become validated claims, and they do not.
- **Player analytics emitted 5 to 8 records for 2 to 4 real players.** These are tracker-local identities, not people. `global_player_id` is null everywhere, and the LLM refuses *the first player* as `AMBIGUOUS_PLAYER` rather than picking one.

## 3. Qwen2.5-1.5B: fail closed

- Declared model: **`Qwen2.5-1.5B`**
- Present on this machine: **False**
- Resolution: `NOT_FOUND`
- Network used: `False`, substitute considered: `False`
- `Qwen3-VL-8B-Instruct` **is** cached on this machine. It was not used. It is a different model of a different size and modality, and substituting it would make every downstream statement about the LLM false.
- The layer is **enabled** and its runtime **fails closed** with `MODEL_ABSENT`, which is the behaviour specified for a missing model.

The grounding path was still exercised, because it runs before the model is reached: a superiority question is refused structurally (`REFUSE_UNSUPPORTED_COMPARISON`), a missing metric returns `DATA_UNAVAILABLE` rather than zero, and an unresolvable player returns `AMBIGUOUS_PLAYER` rather than a guess.

## 4. Verification

- **Regression suite**: 37 modules, **2201 passed, 0 failed**. Before this task 2133; added 60. The totals reconcile exactly, so no existing test was modified, weakened, removed or renamed. A passing suite alone would not prove that.
- **Determinism**: `PASS` over 480 frames, compared with raw `json.dumps`: no sorting, no normalisation, no field removal. frame_records_identical `True`, rally_ids `True`, contact_event_ids `True`, shot_predictions `True`, evidence_states `True`, llm_structured_result `True`.
    - The LLM payload differed only in `['latency_ms']`, a stopwatch reading in the harness. The structured result (status, failure, player, summary, claims) is identical. The exclusion is named and its validity asserted (`exclusion_valid: True`) rather than applied silently; had anything else differed, the check would fail.
- **Negative control**: `PASS`. Validated contacts **0**, shots **0**, rallies **0**, player-performance claims **0**, match claims **0**. Court-referenced metrics carrying a value: `[]`.
    - Detections were **not** suppressed to pass. The detectors fire on football and their candidates are listed in the artefact. The stack is safe because nothing turns a detection into a validated claim, not because it went quiet.
- **Soak**: `PASS` over **54000 frames**. Rallies opened 271, closed 271 (stale 0); id reuse 0; duplicates 0; no NaN; no Infinity.
    - 54000 frames gives drift **7.5 MB**
    - 108000 frames gives drift **3.324 MB**
    - 216000 frames gives drift **3.402 MB**
    - Drift does **not** grow with run length; the 4x run drifts less than the 1x run. That is the signature of a working set that reaches its caps and stays there, which is what bounded memory means and what a single-length run cannot show.
- **Rollback**: `PASS`. 10 enabled becomes 0 from one key, verified by a real pipeline run in which the `experimental_analytics` namespace is entirely absent.

## 5. Performance: real-time is not claimed

- Downstream stack (nine layers, CPU): **p50 0.1748 ms**, p95 0.2549 ms, p99 0.3159 ms per frame over 6000 frames.
- Finalize: 0.6538 ms per match.
- **Measured end-to-end on real footage: {'video2_edwin': 3.178, 'video1_kff': 2.961, 'video4_allindia': 3.244, 'video21_amateur': 3.154}** frames per second, against 30 and 60 fps sources.
- Peak VRAM: {'video2_edwin': 2116.4, 'video1_kff': 2116.4, 'video4_allindia': 2116.4, 'video21_amateur': 2116.4} MB.

**No real-time claim is made.** The measured rate is roughly a tenth of source rate. The downstream layers are not what makes it slow. They cost a fraction of a millisecond per frame against a detector pass measured in hundreds, so optimising them would not move the figure. Per-stage percentiles for perception are `NOT_MEASURED`: the pipeline records a mean per stage per run rather than a per-frame series, and a p95 derived from a mean would be invented.

## 6. Production integrity

- Shipped config digest before and after: `9af77b44cc4a77e6` and `9af77b44cc4a77e6`, **unchanged: True**
- Base config unchanged: **True**
- Detector checkpoints unchanged: **True** (4 checkpoints digested)
- Model weights unchanged: **True**
- The production configuration is **built in memory** from the shipped file, which is never rewritten. That is what makes rollback one key rather than a restore.
- Downstream records are written **only** to the `experimental_analytics` namespace. Production `players[]`, `system`, `court`, `shuttle` and `rackets` fields are byte-identical.

## 7. What the system tells a user who asks about a player

Asked *Tell me Player A's performance*, the system currently answers `AMBIGUOUS_PLAYER`. Not because it has nothing to say, but because tracking produced 5 to 8 local identities for 2 to 4 people and it cannot tell which one is meant. Once a player resolves, the shape of the answer is:

> Player X was tracked for N frames with M pixels of measured movement and C coverage. The system emitted K experimental contact, shot and rally candidates for this clip; those event-level outputs have never been compared to a human label, so confirmed shot counts and rally performance are not authoritative and are reported as `NOT_VALIDATED` rather than as numbers.

It will not fill a missing statistic with zero, will not rank two players, and will not convert a candidate into a contact.

## 8. What still blocks validation

Enablement did not touch any of these.

1. **Zero independent human reviewers.** No ground truth exists for contact, rally, attribution or shot.
2. **No locked evaluation policy and no named threshold authority.** A threshold chosen after seeing scores describes the result rather than testing it.
3. **All available footage resolves to one session**, so no session-disjoint split exists and no held-out evaluation is possible.
4. **`Qwen2.5-1.5B` is absent**, so every model-dependent LLM metric is `NOT_MEASURED`.

Until those are addressed, the correct reading of every downstream number in this system is *this is what the component emitted*, never *this is what happened*.
