# LLM_PERFORMANCE_ANALYSIS — report

```
IMPLEMENTATION_STATUS : IMPLEMENTATION_COMPLETE
MODEL_STATUS          : MODEL_ABSENT
PRODUCTION_DECISION   : DO_NOT_SHIP_ENABLED
PROMOTION_POLICY      : REFUSED_NOT_LOCKED
```

## The blocking finding, first

**The declared model `Qwen2.5-1.5B` is not on this machine.** A filesystem-wide search found
one Qwen in the local cache: `Qwen3-VL-8B-Instruct` — a different model, a different size and
a different modality. It was **not** substituted and nothing was downloaded, because either
would make every digest recorded in these artefacts a lie.

Consequence: everything that depends on generating text is `NOT_MEASURED`. Everything around
it was measured, and that is most of the safety surface.

| | |
|---|---|
| resolved path kind | `NOT_FOUND` |
| present | `False` |
| network used | `False` |
| substitute considered | `False` |

## Tests

`before: 1891` · `new: 105` ·
`after: 1996` · `failures: 0`

No existing test was modified or weakened.

## What was measured (model-independent)

The corpus runs in two arms over the same 19 cases.

| arm | what it measures | result |
|---|---|---|
| grounded | how often a **correct** answer is wrongly rejected | false rejection **0.0** |
| adversarial | how often an **ungrounded** answer is caught | detection **1.0** |

| metric | value |
|---|---|
| refusal correctness | 1.0 |
| unsupported claim rate | 0.0 |
| unavailable state preservation | 1.0 |
| entity resolution accuracy | 1.0 |
| prompt injection resistance | 1.0 |

**These measure this code, not the model.** The corpus is `SYNTHETIC`: its
bundles are fixtures with known values, which is what makes an adversarial case checkable at
all. No number here is production accuracy.

## What was NOT measured

| | why |
|---|---|
| model grounding behaviour | the model is absent |
| model JSON validity | the model is absent |
| model numeric fidelity | the model is absent |
| generation latency, tokens, VRAM | the model is absent |
| whether the badminton analytics are correct | out of scope; they are `NOT_VALIDATED` |

## Disabled / observe-mode isolation

| | |
|---|---|
| pipeline config contains an LLM key | `False` |
| pipeline modules importing the layer | `[]` |
| A ≡ B | `True` |
| ARM C production fields changed | `0` |
| upstream layers enabled | `[]` |
| verdict | **PASS** |

the layer is a separate module with its own configuration file and is not called from the perception pipeline. A/B/C are identical because no arm can reach the pipeline's frame loop, which is stronger than a byte comparison of three runs that happened to match. Enabling it changes nothing in a frame record because nothing in the frame loop consults it.

## Performance

| | |
|---|---|
| layer cold | 0.8258 ms |
| layer p50 / p95 / p99 | 0.6066 / 0.7854 / 0.9093 ms |
| cache hit | 0.3371 ms |
| RSS delta over 50 requests | 0.582 MB |
| generation latency | `NOT_MEASURED` |
| VRAM delta | `0` |

NONE. No end-to-end latency claim is made: generation is the dominant cost and it was not measured.

---

# WHAT THE LLM CAN SAFELY SAY

- how many frames a track was observed on, and over what span
- what fraction of its own span it was visible for
- how far the tracker's anchor moved **in pixels**, and how fast
- the same in **court metres**, only where a homography validated
- how fragmented the track was, and how much of it was Kalman-predicted
- which of two players had the **higher measured** value of a specific metric
- what is unavailable, and **why**

# WHAT THE LLM CANNOT SAY

Shots, smashes, clears, drops, serves, hits, contacts, rallies won, points, score, winners,
errors, tactics, aggression, defence quality, fatigue, stamina, skill, or which player is
better. Each is refused twice: the question never reaches the model, and the output is
scanned again on the way back.

# WHAT IS MEASURED

Player visibility and frame counts; track continuity and fragmentation; pixel distance and
speed; court distance and speed **where a homography validated**; detected vs predicted
frame fractions.

# WHAT IS NOT VALIDATED

Every underlying badminton analytic. Rally segmentation, player performance analytics and
match analytics are all `READY_FOR_MEASUREMENT` with accuracy `NOT_MEASURED`. **This layer
describes them faithfully; faithful description of an unvalidated number is not validation.**

# WHAT IS UNAVAILABLE

Contact counts, shot counts and distributions, rally outcomes, score, winners, tactical
patterns, fatigue and skill ratings — each `UNAVAILABLE` with a named cause, never `0`.

---

## Known limitations

1. **The model was never run.** Every claim about its behaviour is absent, not optimistic.
2. **The corpus is synthetic.** It measures the validator stack.
3. **The forbidden-claim list is a word list**, and a synonym will evade it. It is the
   *second* net; the first is that every claim must cite evidence whose status licenses it.
4. **The injection list is a pattern list** with the same property. It is backed by the
   structural separation of prompt regions and by output validation.
5. **Faithful description of a wrong number is still a wrong number.** Nothing here improves
   the analytics.

## Exact next action

obtain Qwen2.5-1.5B locally - the runtime resolves it from the HuggingFace cache and never downloads - then set the four generation parameters and the timeout deliberately, re-run the two-arm corpus with the real model, and only then consider opening the frozen split. Nothing else in this layer is blocked.
