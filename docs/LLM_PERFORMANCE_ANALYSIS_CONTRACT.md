# LLM_PERFORMANCE_ANALYSIS — contract

Version `llm_analysis_contract/1` · schema `llm_performance_analysis/1` · prompt
`llm_analysis_prompt/1`

## What this layer is

An **explanation layer**. It describes measurements the analytics pipeline already computed.
It computes nothing, estimates nothing and infers nothing.

## The one rule

The model may describe evidence, restate it and say what is missing. It may never **upgrade**
it:

| never | into |
|---|---|
| `NOT_VALIDATED` | `VALIDATED` |
| `UNAVAILABLE` | `0` |
| `AMBIGUOUS` | `CONFIRMED` |
| `MISSING` | "no event happened" |
| a track | a person's identity |
| a rally candidate | a confirmed rally |
| a contact candidate | a confirmed contact |
| a shot candidate | a shot |

## Architecture

```
USER QUESTION -> injection check -> intent -> entity resolution -> evidence bundle
              -> prompt (3 separated regions) -> model -> claim validator
              -> numeric validator -> grounding validator -> response
```

Everything that can refuse **without** the model runs first. The model is asked only to
phrase an answer to a question already resolved, over evidence already bounded — and
whatever it returns is validated before anyone sees it. **The model is the least trusted
component in its own pipeline.**

## The evidence boundary

The model sees exactly three regions: the system contract, the evidence bundle, and the user
question fenced as untrusted data. It never sees raw pipeline state, arbitrary files, hidden
metrics, model internals, detector confidences outside the contract, raw video, the
filesystem, or a Python interpreter.

Bundles are **minimal per intent** and **id-addressed**: every fact carries an
`evidence_id`, and a claim citing an id that is not in the bundle is rejected. Paths,
credentials and checkpoint references are refused at construction.

## Claim types

| type | may cite | may contain a number |
|---|---|---|
| `DIRECT_MEASUREMENT` | `MEASURED` only | yes |
| `DERIVED_FROM_EVIDENCE` | `MEASURED` only | yes |
| `INTERPRETATION` | any status | **no** |
| `UNAVAILABLE` | any non-measured status | **no** |

## Numeric policy

A written figure must equal the **cited** evidence value rounded to the precision the figure
was written at. `4.2137` may be written `4.21`, `4.2` or `4`; it may **not** be written
`4.3`. Relative tolerance ships at `0.0`. Units are
never converted between measurement families — a pixel distance is never accepted for a
court distance.

## Refusal statuses

- `DATA_UNAVAILABLE`
- `ANALYSIS_UNAVAILABLE`
- `AMBIGUOUS_PLAYER`
- `REFUSE_UNSUPPORTED_COMPARISON`
- `UNSUPPORTED_NUMERIC_CLAIM`
- `UNSUPPORTED_CLAIM`
- `INVALID_EVIDENCE_REFERENCE`
- `INVALID_MODEL_JSON`
- `PROMPT_INJECTION_ATTEMPT`
- `UNSUPPORTED_INTENT`
- `NO_ANALYTICS_AVAILABLE`
- `STALE_EVIDENCE`

## Degradation

- `AMBIGUOUS_PLAYER` -> `AMBIGUOUS_PLAYER`, retries 0
- `CACHE_CORRUPTION` -> `None`, retries 0
- `INVALID_EVIDENCE_REFERENCE` -> `INVALID_EVIDENCE_REFERENCE`, retries 0
- `INVALID_MODEL_JSON` -> `INVALID_MODEL_JSON`, retries 0
- `MODEL_ABSENT` -> `ANALYSIS_UNAVAILABLE`, retries 0
- `MODEL_LOAD_FAILURE` -> `ANALYSIS_UNAVAILABLE`, retries 0
- `MODEL_TIMEOUT` -> `ANALYSIS_UNAVAILABLE`, retries 0
- `NO_ANALYTICS_AVAILABLE` -> `NO_ANALYTICS_AVAILABLE`, retries 0
- `NUMERIC_MISMATCH` -> `UNSUPPORTED_NUMERIC_CLAIM`, retries 0
- `PROMPT_INJECTION_ATTEMPT` -> `PROMPT_INJECTION_ATTEMPT`, retries 0
- `STALE_EVIDENCE` -> `STALE_EVIDENCE`, retries 0
- `UNSUPPORTED_CLAIM` -> `UNSUPPORTED_CLAIM`, retries 0

No retry loops. The analytics pipeline continues regardless.

## Security

`local_only: true`, `allow_network: false`, no tool execution, no shell, no filesystem
browsing. The layer cannot mutate: `production_config`, `model_checkpoints`, `analytics_artifacts`, `upstream_pipeline_outputs`, `detections`, `tracking`, `association`, `contact`, `shot`, `rally`.
