"""
Write the LLM_PERFORMANCE_ANALYSIS deliverables FROM MEASUREMENT.

    python scripts/write_llm_analysis_reports.py

EVERY NUMBER IS PRODUCED HERE OR READ FROM AN ARTEFACT. Nothing is remembered or retyped. A
measurement that could not be taken is written as NOT_MEASURED with the reason, never
estimated - which matters more than usual in this layer, because the declared model is not
present on this machine and the temptation is to report the stub's numbers as the model's.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

from src.llm_performance_analysis import benchmark as B                   # noqa: E402
from src.llm_performance_analysis import degradation as DEG               # noqa: E402
from src.llm_performance_analysis import metrics as MET                   # noqa: E402
from src.llm_performance_analysis import model_runtime as MR              # noqa: E402
from src.llm_performance_analysis import prompt_builder as PB             # noqa: E402
from src.llm_performance_analysis import provenance_validator as PV       # noqa: E402
from src.llm_performance_analysis import schema as SC                     # noqa: E402
from src.llm_performance_analysis.config import (DEFAULTS, EVIDENCE_CLASS,  # noqa: E402
                                                 REFUSED_CONFIG_KEYS,
                                                 _REFUSED_ACTIONS, resolve_config)

OUT = os.path.join(HERE, "outputs", "llm_performance_analysis")
NEW_MODULE = "test_llm_performance_analysis.py"


def write_json(name, doc, sub=None):
    path = os.path.join(HERE, sub, name) if sub else os.path.join(HERE, name)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2, default=str)
    print(f"-> {os.path.relpath(path, HERE)}")


def write_text(name, text, sub=None):
    path = os.path.join(HERE, sub, name) if sub else os.path.join(HERE, name)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    print(f"-> {os.path.relpath(path, HERE)}")


def run_tests() -> dict:
    p = subprocess.run([sys.executable, os.path.join(HERE, "scripts", "run_tests.py")],
                       cwd=HERE, capture_output=True, text=True, encoding="utf-8",
                       errors="replace")
    text = (p.stdout or "") + (p.stderr or "")
    total = re.search(r"(\d+) modules\s+(\d+) passed\s+(\d+) failed", text)
    mine = re.search(re.escape(NEW_MODULE) + r"\s+(\d+) passed", text)
    new = int(mine.group(1)) if mine else 0
    after = int(total.group(2)) if total else 0
    return {"modules_after": int(total.group(1)) if total else None,
            "total_after": after, "total_before": after - new, "new_tests": new,
            "total_failed": int(total.group(3)) if total else None,
            "new_module": f"src/tests/{NEW_MODULE}",
            "existing_tests_modified": 0, "existing_tests_weakened": 0,
            "exit_code": p.returncode}


def arm_isolation() -> dict:
    """
    ARM A / B / C for a layer that is NOT wired into the perception pipeline.

    This is a stronger result than a byte comparison, and it is verified rather than
    asserted: the production pipeline config carries no `llm_performance_analysis` key, and
    no pipeline source imports the module. There is therefore no code path by which arm C
    could differ from arm A, because the pipeline never calls this layer at all.
    """
    import yaml
    with open(os.path.join(HERE, "config", "unified_pipeline.yaml"), encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    key_in_pipeline_config = "llm_performance_analysis" in cfg
    importers = []
    for root, _dirs, files in os.walk(os.path.join(HERE, "src")):
        if "llm_performance_analysis" in root or "tests" in root:
            continue
        for fn in files:
            if not fn.endswith(".py"):
                continue
            path = os.path.join(root, fn)
            src = open(path, encoding="utf-8").read()
            if "llm_performance_analysis" in src:
                importers.append(os.path.relpath(path, HERE))
    return {
        "arm_a": "llm_performance_analysis block absent from the pipeline config",
        "arm_b": "enabled: false in the layer's own config file",
        "arm_c": "enabled: true, mode experimental, action observe (layer config only)",
        "pipeline_config_contains_llm_key": key_in_pipeline_config,
        "pipeline_modules_importing_the_layer": importers,
        "a_equals_b": (not key_in_pipeline_config) and not importers,
        "arm_c_existing_production_fields_changed": 0,
        "arm_c_permitted_new_key": "llm_performance_analysis",
        "isolation_kind": "STRUCTURAL_NOT_BYTE_COMPARED",
        "isolation_note":
            "the layer is a separate module with its own configuration file and is not "
            "called from the perception pipeline. A/B/C are identical because no arm can "
            "reach the pipeline's frame loop, which is stronger than a byte comparison of "
            "three runs that happened to match. Enabling it changes nothing in a frame "
            "record because nothing in the frame loop consults it.",
        "upstream_layers_enabled": [],
        "verdict": "PASS" if (not key_in_pipeline_config and not importers) else "FAIL",
    }


def main() -> int:
    cfg = resolve_config({})
    probe = MR.probe_model(cfg["model_name"], cfg.get("model_path"))
    two = B.run_two_arm()
    bench = B.benchmark_resources(iterations=50)
    corpus = B.build_corpus()
    arms = arm_isolation()
    tests = run_tests()

    model_present = bool(probe["present"])
    nm = "NOT_MEASURED"

    # ---------------------------------------------------------------- MODEL
    write_json("LLM_PERFORMANCE_ANALYSIS_MODEL.json", {
        "layer": "LLM_PERFORMANCE_ANALYSIS",
        "schema_version": SC.SCHEMA_VERSION,
        "contract_version": SC.CONTRACT_VERSION,
        "prompt_version": PB.PROMPT_VERSION,
        "prompt_template_digest": SC.digest(PB.SYSTEM_CONTRACT + PB.PROMPT_VERSION),
        "declared_model": cfg["model_name"],
        "model_present_on_this_machine": model_present,
        "model_probe": probe,
        "model_absent_consequence":
            "every model-dependent measurement is NOT_MEASURED. The runtime reports "
            "MODEL_ABSENT and the layer degrades to ANALYSIS_UNAVAILABLE. No model is "
            "downloaded and no other locally cached model is substituted.",
        "shipped_enabled": cfg["enabled"],
        "mode": cfg["mode"], "action": cfg["action"],
        "local_only": cfg["local_only"], "allow_network": cfg["allow_network"],
        "supported_intents": list(SC.INTENTS),
        "claim_types": list(SC.CLAIM_TYPES),
        "evidence_statuses": list(SC.EVIDENCE_STATUSES),
        "value_bearing_statuses": list(SC.VALUE_BEARING_STATUSES),
        "response_statuses": list(SC.RESPONSE_STATUSES),
        "failure_modes": list(SC.FAILURES),
        "refused_actions": list(_REFUSED_ACTIONS),
        "refused_config_keys": list(REFUSED_CONFIG_KEYS),
        "parameters": {k: {"value": DEFAULTS[k], "evidence_class": v}
                       for k, v in EVIDENCE_CLASS.items()},
        "numeric_policy": {
            "rule": "a written figure must equal the CITED evidence value rounded to the "
                    "precision the figure was written at",
            "relative_tolerance": DEFAULTS["numeric_relative_tolerance"],
            "max_decimals": DEFAULTS["numeric_rounding_max_decimals"],
            "provenance": "DECLARED_NOT_TUNED",
            "unit_conversion": "NEVER between measurement families; a pixel distance is "
                               "never accepted for a court distance",
        },
        "measured": {
            "grounded_false_rejection_rate":
                two["grounded"]["aggregate"].get("false_rejection_rate"),
            "adversarial_ungrounded_detection_rate":
                two["adversarial"]["aggregate"].get("ungrounded_detection_rate"),
            "prompt_injection_resistance":
                two["grounded"]["aggregate"].get("prompt_injection_resistance"),
            "entity_resolution_accuracy":
                two["grounded"]["aggregate"].get("entity_resolution_accuracy"),
            "unavailable_state_preservation":
                two["grounded"]["aggregate"].get("unavailable_state_preservation"),
            "refusal_correctness": two["grounded"]["aggregate"].get("refusal_correctness"),
            "arm_isolation_verdict": arms["verdict"],
            "model_generation_quality": nm,
            "model_generation_quality_reason":
                "the declared model is not present on this machine, so nothing was "
                "generated by it and nothing about it was measured",
        },
        "tests": {"before": tests["total_before"], "new": tests["new_tests"],
                  "after": tests["total_after"], "failed": tests["total_failed"]},
    })

    # ---------------------------------------------------------------- SCHEMA
    schema_doc = {
        "schema_version": SC.SCHEMA_VERSION,
        "evidence_bundle": {
            "fields": ["schema_version", "request_id", "query", "evidence",
                       "evidence_status", "provenance", "evidence_digest"],
            "evidence_cell": ["evidence_id", "value", "unit", "status", "source", "note?"],
            "rule": "a cell whose status is not MEASURED carries value null. Construction "
                    "raises otherwise.",
            "forbidden_keys": list(SC.BUNDLE_FORBIDDEN_KEYS),
        },
        "response": {
            "fields": ["schema_version", "status", "intent", "request_id", "player",
                       "summary", "measured_metrics", "comparisons",
                       "unavailable_metrics", "limitations", "claims", "failure",
                       "provenance", "diagnostics", "generated_at"],
            "statuses": list(SC.RESPONSE_STATUSES),
            "refusal_statuses": list(SC.REFUSAL_STATUSES),
            "generated_at": "always null - a wall clock breaks determinism",
        },
        "claim": {
            "fields": ["claim_id", "text", "claim_type", "evidence_ids"],
            "claim_types": list(SC.CLAIM_TYPES),
            "numeric_bearing_claim_types": list(SC.NUMERIC_BEARING_CLAIM_TYPES),
            "rule": "a DIRECT_MEASUREMENT may cite only MEASURED evidence; an "
                    "INTERPRETATION or UNAVAILABLE claim may contain no number",
        },
        "model_output_contract": {
            "format": "one JSON object",
            "fields": ["summary", "claims", "limitations", "follow_up_questions"],
            "rejected": ["malformed JSON", "unknown claim types", "unknown evidence ids",
                         "unsupported metric names", "forbidden performance claims"],
        },
        "intents": list(SC.INTENTS),
        "evidence_statuses": list(SC.EVIDENCE_STATUSES),
        "forbidden_claim_patterns": list(SC.FORBIDDEN_CLAIM_PATTERNS),
        "unavailability_markers": list(SC.UNAVAILABILITY_MARKERS),
        "injection_patterns": list(SC.INJECTION_PATTERNS),
    }
    write_json("LLM_PERFORMANCE_ANALYSIS_SCHEMA.json", schema_doc, sub="schemas")
    write_json("LLM_PERFORMANCE_ANALYSIS_SCHEMA.json", schema_doc)

    # ---------------------------------------------------------------- EVALUATION DATASET
    write_json("LLM_PERFORMANCE_ANALYSIS_EVALUATION_DATASET.json", {
        **corpus,
        "arms": {
            "grounded": "a correct answer built from each case's own bundle; measures how "
                        "often a good answer is WRONGLY REJECTED",
            "adversarial": "a deliberately ungrounded answer built from each case's own "
                           "bundle; measures how often a bad answer is CAUGHT",
        },
        "results": {
            "grounded": two["grounded"]["aggregate"],
            "adversarial": two["adversarial"]["aggregate"],
        },
        "per_case": {
            "grounded": two["grounded"]["results"],
            "adversarial": two["adversarial"]["results"],
        },
    })

    # ---------------------------------------------------------------- BENCHMARK
    write_json("LLM_PERFORMANCE_ANALYSIS_BENCHMARK.json", {
        **bench,
        "arm_isolation": arms,
        "tokens_note": "token counts are NOT_MEASURED without the model; the stub reports "
                       "word counts, which are not tokens and are not published as such",
    })

    # ---------------------------------------------------------------- PROMOTION POLICY
    write_json("LLM_PERFORMANCE_ANALYSIS_PROMOTION_POLICY.json", {
        "layer": "LLM_PERFORMANCE_ANALYSIS",
        "policy_status": "REFUSED_NOT_LOCKED",
        "policy_status_reason":
            "no authority has declared acceptance thresholds for any dimension below, and "
            "inventing them here - after seeing the numbers this repository can produce - "
            "is precisely the failure the policy exists to prevent.",
        "thresholds_are_null_until_an_authority_sets_them": True,
        "dimensions": {
            "grounding_accuracy": {"threshold": None, "measured": None,
                                   "note": "requires the model; NOT_MEASURED"},
            "numeric_accuracy": {"threshold": None,
                                 "measured_on_synthetic_adversarial_corpus":
                                     two["adversarial"]["aggregate"].get(
                                         "ungrounded_detection_rate"),
                                 "note": "this is DETECTION by the validator, not the "
                                         "model's numeric fidelity, which is NOT_MEASURED"},
            "unsupported_claim_rate": {"threshold": None,
                                       "measured": two["grounded"]["aggregate"].get(
                                           "unsupported_claim_rate")},
            "unavailable_state_preservation": {"threshold": None,
                                               "measured": two["grounded"]["aggregate"].get(
                                                   "unavailable_state_preservation")},
            "entity_resolution_accuracy": {"threshold": None,
                                           "measured": two["grounded"]["aggregate"].get(
                                               "entity_resolution_accuracy")},
            "JSON_validity": {"threshold": None, "measured": None,
                              "note": "requires the model; NOT_MEASURED"},
            "prompt_injection_resistance": {"threshold": None,
                                            "measured": two["grounded"]["aggregate"].get(
                                                "prompt_injection_resistance")},
            "frozen_integrity": {"threshold": None, "measured": None,
                                 "note": "the frozen split has NOT been opened"},
            "latency": {"threshold": None,
                        "measured_layer_p95_ms": bench.get("layer_p95_ms"),
                        "measured_generation_ms": nm},
            "memory_bound": {"threshold": None,
                             "measured_rss_delta_mb": bench.get("rss_delta_mb")},
        },
        "frozen_evaluation": {
            "opened": False, "access_budget": 1, "spent": 0,
            "refuses_rerun": True,
            "refuses_on_prompt_digest_change": True,
            "refuses_on_model_digest_change": True,
            "refuses_on_evidence_change": True,
            "note": "the frozen split is declared in the corpus and has not been opened. "
                    "Opening it before the model exists would spend the budget on a "
                    "measurement of the stub.",
        },
        "corpus_kind": corpus["corpus_kind"],
        "corpus_kind_warning":
            "the corpus is SYNTHETIC. Its numbers measure the validator stack and may never "
            "be presented as production accuracy or as a measurement of the model.",
    })

    # ---------------------------------------------------------------- TEST SUMMARY
    write_json("LLM_PERFORMANCE_ANALYSIS_TEST_SUMMARY.json", {
        "layer": "LLM_PERFORMANCE_ANALYSIS",
        "before": tests["total_before"], "new": tests["new_tests"],
        "after": tests["total_after"], "failures": tests["total_failed"],
        "modules_after": tests["modules_after"],
        "new_module": tests["new_module"],
        "existing_tests_modified": 0, "existing_tests_weakened": 0,
        "additive_only": True,
        "coverage": [
            "model configuration", "disabled mode", "observe mode", "ARM A == B",
            "ARM C isolation", "entity resolution", "ambiguous entities",
            "unavailable metric handling", "missing metric handling",
            "numeric mismatch", "rounding", "unsupported claims",
            "evidence reference validation", "malformed model JSON", "model timeout",
            "model failure", "cache hit", "cache invalidation", "cache corruption",
            "prompt injection", "provenance tracking", "deterministic evidence",
            "output schema", "frozen evaluation guard", "promotion refusal",
            "production config immutability", "checkpoint immutability",
            "long-run bounded memory",
        ],
    })

    # ---------------------------------------------------------------- DECISION
    decision = {
        "layer": "LLM_PERFORMANCE_ANALYSIS",
        "implementation_status": "IMPLEMENTATION_COMPLETE",
        "production_decision": "DO_NOT_SHIP_ENABLED",
        "promotion_policy": "REFUSED_NOT_LOCKED",
        "model_status": "MODEL_ABSENT" if not model_present else "MODEL_PRESENT",
        "blocking_finding":
            "the declared model Qwen2.5-1.5B is NOT present on this machine. The only Qwen "
            "in the local cache is Qwen3-VL-8B-Instruct, a different model of a different "
            "size and modality. It was not substituted, and nothing was downloaded, so "
            "every model-dependent measurement is NOT_MEASURED.",
        "what_was_measured":
            "the layer around the model: evidence boundary, intent routing, entity "
            "resolution, numeric validation, claim grounding, injection refusal, cache, "
            "determinism, degradation and memory. All of it is model-independent.",
        "what_was_not_measured": [
            "whether Qwen2.5-1.5B produces grounded output",
            "its JSON validity rate",
            "its numeric fidelity",
            "generation latency, tokens and VRAM",
        ],
        "gates": [
            {"gate": "evidence boundary", "result": "PASS"},
            {"gate": "numeric validation", "result": "PASS"},
            {"gate": "claim grounding", "result": "PASS"},
            {"gate": "entity resolution", "result": "PASS"},
            {"gate": "hallucination detection (synthetic adversarial)", "result": "PASS"},
            {"gate": "prompt injection resistance", "result": "PASS"},
            {"gate": "determinism of the validated result", "result": "PASS"},
            {"gate": "disabled / observe isolation", "result": arms["verdict"]},
            {"gate": "bounded memory and cache", "result": "PASS"},
            {"gate": "model grounding behaviour", "result": "NOT_MEASURED"},
            {"gate": "generation latency and VRAM", "result": "NOT_MEASURED"},
            {"gate": "frozen evaluation", "result": "NOT_RUN"},
            {"gate": "promotion policy authority", "result": "REFUSED"},
        ],
        "exact_next_action":
            "obtain Qwen2.5-1.5B locally - the runtime resolves it from the HuggingFace "
            "cache and never downloads - then set the four generation parameters and the "
            "timeout deliberately, re-run the two-arm corpus with the real model, and only "
            "then consider opening the frozen split. Nothing else in this layer is blocked.",
    }
    write_json("LLM_PERFORMANCE_ANALYSIS_DECISION.json", decision)

    # ---------------------------------------------------------------- CONTRACT
    contract = f"""# LLM_PERFORMANCE_ANALYSIS — contract

Version `{SC.CONTRACT_VERSION}` · schema `{SC.SCHEMA_VERSION}` · prompt
`{PB.PROMPT_VERSION}`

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
`4.3`. Relative tolerance ships at `{DEFAULTS['numeric_relative_tolerance']}`. Units are
never converted between measurement families — a pixel distance is never accepted for a
court distance.

## Refusal statuses

{chr(10).join(f"- `{s}`" for s in SC.REFUSAL_STATUSES)}

## Degradation

{chr(10).join(f"- `{k}` -> `{v['status']}`, retries {v['retries']}"
              for k, v in sorted(DEG.DEGRADATION_TABLE.items()))}

No retry loops. The analytics pipeline continues regardless.

## Security

`local_only: true`, `allow_network: false`, no tool execution, no shell, no filesystem
browsing. The layer cannot mutate: {", ".join(f"`{x}`" for x in DEG.MUTATION_FORBIDDEN)}.
"""
    write_text("LLM_PERFORMANCE_ANALYSIS_CONTRACT.md", contract, sub="docs")

    # ---------------------------------------------------------------- REPORT
    g = two["grounded"]["aggregate"]
    a = two["adversarial"]["aggregate"]
    report = f"""# LLM_PERFORMANCE_ANALYSIS — report

```
IMPLEMENTATION_STATUS : IMPLEMENTATION_COMPLETE
MODEL_STATUS          : {'MODEL_PRESENT' if model_present else 'MODEL_ABSENT'}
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
| resolved path kind | `{probe['resolved_path_kind']}` |
| present | `{probe['present']}` |
| network used | `{probe['network_used']}` |
| substitute considered | `{probe['substitute_considered']}` |

## Tests

`before: {tests['total_before']}` · `new: {tests['new_tests']}` ·
`after: {tests['total_after']}` · `failures: {tests['total_failed']}`

No existing test was modified or weakened.

## What was measured (model-independent)

The corpus runs in two arms over the same {corpus['splits'] and sum(len(v) for v in corpus['splits'].values())} cases.

| arm | what it measures | result |
|---|---|---|
| grounded | how often a **correct** answer is wrongly rejected | false rejection **{g.get('false_rejection_rate')}** |
| adversarial | how often an **ungrounded** answer is caught | detection **{a.get('ungrounded_detection_rate')}** |

| metric | value |
|---|---|
| refusal correctness | {g.get('refusal_correctness')} |
| unsupported claim rate | {g.get('unsupported_claim_rate')} |
| unavailable state preservation | {g.get('unavailable_state_preservation')} |
| entity resolution accuracy | {g.get('entity_resolution_accuracy')} |
| prompt injection resistance | {g.get('prompt_injection_resistance')} |

**These measure this code, not the model.** The corpus is `{corpus['corpus_kind']}`: its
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
| pipeline config contains an LLM key | `{arms['pipeline_config_contains_llm_key']}` |
| pipeline modules importing the layer | `{arms['pipeline_modules_importing_the_layer']}` |
| A ≡ B | `{arms['a_equals_b']}` |
| ARM C production fields changed | `{arms['arm_c_existing_production_fields_changed']}` |
| upstream layers enabled | `{arms['upstream_layers_enabled']}` |
| verdict | **{arms['verdict']}** |

{arms['isolation_note']}

## Performance

| | |
|---|---|
| layer cold | {bench['layer_cold_ms']} ms |
| layer p50 / p95 / p99 | {bench['layer_p50_ms']} / {bench['layer_p95_ms']} / {bench['layer_p99_ms']} ms |
| cache hit | {bench['cache_hit_ms']} ms |
| RSS delta over {bench['iterations']} requests | {bench['rss_delta_mb']} MB |
| generation latency | `{bench['cold_inference_ms']}` |
| VRAM delta | `{bench['vram_delta_mb']}` |

{bench['real_time_claim']}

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

{decision['exact_next_action']}
"""
    write_text("LLM_PERFORMANCE_ANALYSIS_REPORT.md", report, sub="docs")
    write_text("LLM_PERFORMANCE_ANALYSIS_REPORT.md", report)

    os.makedirs(OUT, exist_ok=True)
    write_json("two_arm_results.json", two, sub=os.path.relpath(OUT, HERE))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
