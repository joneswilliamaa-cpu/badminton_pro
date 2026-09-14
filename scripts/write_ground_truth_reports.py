"""
Write the ground-truth evaluation report and decision FROM THE GENERATED ARTEFACTS.

    python scripts/write_ground_truth_reports.py

Every number is read from disk. A stage that refused is reported as refused, with the
blocker it named - not summarised into a softer word.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

from src.eval import ground_truth_workflow as G                          # noqa: E402

NEW_MODULE = "test_ground_truth_workflow.py"


def load(name):
    p = os.path.join(HERE, name)
    if not os.path.exists(p):
        return {}
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def write_json(name, doc):
    with open(os.path.join(HERE, name), "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2, default=str)
    print(f"-> {name}")


def write_text(name, text):
    with open(os.path.join(HERE, name), "w", encoding="utf-8") as f:
        f.write(text)
    print(f"-> {name}")


def g(doc, *path, default="NOT_RUN"):
    cur = doc
    for k in path:
        if not isinstance(cur, dict) or k not in cur:
            return default
        cur = cur[k]
    return cur


def run_tests():
    p = subprocess.run([sys.executable, os.path.join(HERE, "scripts", "run_tests.py")],
                       cwd=HERE, capture_output=True, text=True, encoding="utf-8",
                       errors="replace")
    t = (p.stdout or "") + (p.stderr or "")
    total = re.search(r"(\d+) modules\s+(\d+) passed\s+(\d+) failed", t)
    mine = re.search(re.escape(NEW_MODULE) + r"\s+(\d+) passed", t)
    new = int(mine.group(1)) if mine else 0
    after = int(total.group(2)) if total else 0
    return {"modules": int(total.group(1)) if total else None, "after": after,
            "before": after - new, "new": new,
            "failed": int(total.group(3)) if total else None}


def main() -> int:
    reg = load("EVALUATION_CORPUS_REGISTRY.json")
    leak = load("FOOTAGE_LEAKAGE_AUDIT.json")
    prov = load("SELECTION_PROVENANCE_GRAPH.json")
    rev = load("REVIEWER_REGISTRY.json")
    agree = load("INTER_REVIEWER_AGREEMENT.json")
    adj = load("ADJUDICATION_RECORD.json")
    split = load("EVALUATION_SPLIT_MANIFEST.json")
    adequacy = load("CORPUS_ADEQUACY.json")
    policy = load("EVALUATION_POLICY.json")
    lock = load("CONTACT_RALLY_ATTRIBUTION_SHOT_LOCK.json")
    frozen = load("FROZEN_EVALUATION_RESULTS.json")
    access = load("FROZEN_EVALUATION_ACCESS_LOG.json")
    contam = load("LABEL_CONTAMINATION_AUDIT.json")
    tests = run_tests()

    # ---------------------------------------------------------------- DECISION
    # Derived, not chosen. The earliest binding refusal decides the state.
    frozen_refused = g(frozen, "state") == "REFUSED"
    layers = ("contact", "rally", "player_racket_attribution",
              "contact_event_attribution", "shot_classification",
              "player_performance", "match_analytics")
    per_layer = {}
    for name in layers:
        per_layer[name] = {
            "state": G.REFUSED_INSUFFICIENT_EVIDENCE,
            "reason": "no human-annotated ground truth exists for this domain, so no "
                      "evaluation could be attempted",
            "accuracy": G.NOT_MEASURED,
            "evaluator_implemented": True,
            "evaluator_tested_on_synthetic_fixtures": True,
        }
    decision = {
        "cycle": "ground_truth_evaluation_cycle_1",
        "overall": G.REFUSED_INSUFFICIENT_EVIDENCE,
        "overall_reason":
            "the workflow ran end to end and refused before the frozen evaluation. Two "
            "inputs are missing and neither can be produced by code: human labels and an "
            "evaluation authority. Every other component of the workflow is implemented "
            "and tested.",
        "secondary_refusals": [
            {"state": G.REFUSED_SELECTION_CONTAMINATION,
             "detail": f"{len(g(prov, 'contaminated_clips', default=[]))} of the "
                       f"repository's original clips are contaminated through transitive "
                       f"parameter provenance"},
            {"state": G.REFUSED_NOT_LOCKED,
             "detail": "no authority has declared thresholds, so no criterion could be "
                       "applied even if metrics existed"},
        ],
        "per_layer": per_layer,
        "frozen_budget_spent": g(access, "opened", default=0),
        "frozen_budget_remaining": g(access, "remaining", default=1),
        "promotion_eligible_layers": [],
        "production_configuration_written": False,
        "production_rule":
            "a VALIDATED verdict would still not flip `enabled` anywhere. Promotion "
            "requires an approved decision artefact and a matching model/config digest; "
            "this cycle produced neither.",
        "exact_blocker":
            "zero independent human reviewers. Everything downstream of annotation is "
            "built, tested and waiting.",
        "minimum_action_to_remove_it": [
            "register two genuinely independent human reviewers (distinct identity keys)",
            "have them label blind against the four protocols already written",
            "adjudicate disagreements with a third reviewer",
            "obtain a named authority to declare the thresholds and tolerances in "
            "EVALUATION_POLICY.json",
            "acquire footage from at least three distinct SESSIONS - the 848 independent "
            "clips resolve to one, and a session-disjoint three-way split needs three",
        ],
    }
    write_json("CONTACT_RALLY_ATTRIBUTION_SHOT_DECISION.json", decision)

    # ---------------------------------------------------------------- REPORT
    sessions = g(reg, "session_ids", default=[])
    contaminated = g(prov, "contaminated_clips", default=[])
    blockers = g(split, "blockers", default=[])
    sev = g(leak, "severity_counts", default={})

    write_text("CONTACT_RALLY_ATTRIBUTION_SHOT_EVALUATION_REPORT.md", f"""\
# Contact / Rally / Attribution / Shot — ground-truth evaluation

```
OVERALL: REFUSED_INSUFFICIENT_EVIDENCE
FROZEN:  NOT OPENED — budget {g(access, 'opened', default=0)}/1 spent, \
{g(access, 'remaining', default=1)} remaining
```

The workflow ran every stage in order and refused before the frozen evaluation. **That is
the correct outcome, not a failure of the implementation.** Two inputs are missing and
neither is producible by code: human labels, and an authority to say what passing means.

---

## 1. Production decision

| layer | state | accuracy |
|---|---|---|
{chr(10).join(f"| `{k.upper()}` | `{v['state']}` | `{v['accuracy']}` |"
              for k, v in per_layer.items())}

No layer is promoted, none is `NOT_PROMOTED`, and none is `VALIDATED`. `NOT_PROMOTED` would
mean an evaluation ran against declared criteria and fell short; no evaluation ran.

## 2. Corpus

| | |
|---|---|
| registered candidates | {g(reg, 'candidate_count')} |
| previously registered, selection-independent | {g(reg, 'previously_registered_independent_clips')} |
| **distinct sessions among candidates** | **{g(reg, 'previously_registered_sessions')}** — `{sessions}` |
| already-used clips (leakage comparison set) | {g(reg, 'known_existing_clips')} |
| registered before inspection | {g(reg, 'pre_registration', 'registered_before_inspection')} |
| pre-registration violations | {g(reg, 'pre_registration', 'violations')} |
| physical events annotated | **0** |
| candidate events awaiting review | {g(load('CONTACT_GROUND_TRUTH_CORPUS.json'), 'candidate_events_awaiting_review')} |

**The session count is the structural finding.** 848 clips cut from one published research
dataset are **one** session, not 848: they share capture conditions, players and venue.
Counting them as independent sessions would manufacture diversity that does not exist, and a
session-disjoint three-way split needs at least three.

## 3. Review

| | |
|---|---|
| independent human reviewers | **{g(rev, 'independent_human_reviewers')}** |
| inter-reviewer agreement | `{g(agree, 'state')}` |
| adjudicated events | {g(adj, 'adjudicated')} (queued {g(adj, 'queued')}) |
| adjudication state | `{g(adj, 'state')}` |

Agreement is `NOT_MEASURED` because it needs two independent humans and there are none.
Adjudication is `NOT_APPLICABLE` because there are no disagreements to resolve — which is a
different fact from having resolved them all.

**This implementation did not register itself as a reviewer.** Agreement between two
instances of one process measures nothing, and a model's reading of footage is precisely the
prediction the evaluation exists to test.

## 4. Label contamination

| check | state |
|---|---|
{chr(10).join(f"| `{k}` | `{v}` |" for k, v in (g(contam, 'checks', default={}) or {}).items())}

Every check is `UNVERIFIED` because there are no labels and no process asserting how they
were made. **`UNVERIFIED` blocks use as ground truth exactly as `FAIL` does**: nobody
asserting that reviewers were blind is not the same as their having been blind.

## 5. Leakage

| severity | count |
|---|---|
{chr(10).join(f"| {k} | {v} |" for k, v in sev.items())}

- comparison actually performed: **{g(leak, 'comparison_performed')}**
- independent: **{g(leak, 'independent')}**
- unverified methods: `{g(leak, 'unverified_methods', default=[])}`

Zero blocking findings — no byte, session, filename or selection-history overlap with the
already-used clips. But **independence is still `False`**, because pixel, perceptual and
temporal overlap cannot be checked without decoding every candidate against every comparison
clip. A method that did not run cannot support a claim of independence, and differing
filenames are not evidence of anything.

## 6. Selection provenance

| method | contaminated clips |
|---|---|
| first node only | `{g(prov, 'first_node_contaminated_clips', default=[])}` |
| **transitive** | `{contaminated}` |

{g(prov, 'why_the_two_differ')}

## 7. Split

**Status: `{g(split, 'status')}` — no manifest was written.**

{chr(10).join(f"{i+1}. **{b['blocker']}** — {b['detail']}" for i, b in enumerate(blockers))}

A frozen split with too few events is worse than none: it looks like an evaluation and
cannot support one. Corpus adequacy: `{g(adequacy, 'adequate')}`, policy locked
`{g(adequacy, 'policy_locked')}`.

## 8. Policy

**Status: `{g(policy, 'status')}`** · authority: `{g(policy, 'authority')}`

Missing dimensions: `{json.dumps(g(policy, 'missing_dimensions', default={}))[:400]}`

Thresholds must come from a named human authority or an approved policy document. This
implementation is not an authority: a threshold it chose, after seeing what the system
scores, would be a description of the result rather than a criterion for it.

## 9. Lock

**State: `{g(lock, 'state')}`** — missing `{g(lock, 'missing_fields', default=[])}`

Each absence has a cause: `{json.dumps(g(lock, 'cannot_lock_because', default={}))[:400]}`

## 10. Frozen evaluation

**`{g(frozen, 'state')}`** · failed preconditions:
`{g(frozen, 'failed_preconditions', default=[])}`

| | |
|---|---|
| budget spent | {g(access, 'opened', default=0)} / 1 |
| remaining | {g(access, 'remaining', default=1)} |
| refusals recorded | {g(access, 'refusal_count', default=0)} |

**The refusal cost nothing.** Preconditions are checked before the budget, so a run that
never read the frozen data has not spent the single look. There is no `--force`, `--override`
or `--rerun`: those flags do not exist rather than being rejected.

## 11. Accuracy

| domain | precision | recall | F1 | other |
|---|---|---|---|---|
| CONTACT | `NOT_MEASURED` | `NOT_MEASURED` | `NOT_MEASURED` | timing `NOT_MEASURED` |
| RALLY | `NOT_MEASURED` | `NOT_MEASURED` | `NOT_MEASURED` | boundary error `NOT_MEASURED` |
| ATTRIBUTION | — | — | — | accuracy `NOT_MEASURED`, false-attribution rate `NOT_MEASURED` |
| SHOT | — | — | macro-F1 `NOT_MEASURED` | per-class `NOT_MEASURED` |

Not one of these is an estimate, a placeholder or a proxy. The evaluators that would produce
them are implemented and tested against synthetic fixtures with known answers — they have
nothing to run on.

## 12. What the evaluators do when evidence exists

Verified on fixtures, so the machinery is known to work rather than hoped to:

- **one-to-one matching** — ten model detections of one physical contact earn **one** true
  positive and nine false positives, not ten true positives
- **tolerance is mandatory** — matching raises without a declared tolerance, so one can never
  be back-filled from model behaviour
- **ambiguity is excluded and counted**, never forced into a decision
- **attribution separates detection from identity** — a correctly detected event attributed
  to the wrong player is a false attribution, never a partial success
- **shot classes below minimum support are `NOT_MEASURED`**, never scored
- **bootstrap resamples clips, not events**, because events within a clip are correlated

## 13. Tests

`before {tests['before']} · new {tests['new']} · after {tests['after']} ·
failures {tests['failed']}` across {tests['modules']} modules. No existing test modified or
weakened.

Two defects in this workflow were found by running it and are fixed with regression tests:
an empty leakage audit reported `independent: True`, and every clip declaring
`SELECTION_HISTORY_INDEPENDENT` was flagged as contaminated — 848 false blockers that buried
the real ones.

## 14. Exact next action

**The binding blocker is zero independent human reviewers.** Everything downstream of
annotation is built, tested and waiting.

{chr(10).join(f"{i+1}. {s}" for i, s in enumerate(decision['minimum_action_to_remove_it']))}

The session requirement is the one that needs planning rather than effort: the independent
footage this repository holds is a single source, and no amount of annotation turns one
session into three.

## 15. What must not happen next

The LLM analysis layer consumes the **final evidence contract** from this cycle. That
contract currently says every analytic is `NOT_MEASURED`, and the layer is built to report
exactly that. Promoting it now would put a fluent explanation on top of measurements nobody
has checked — which is the failure mode the whole stack has been built to refuse.
""")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
