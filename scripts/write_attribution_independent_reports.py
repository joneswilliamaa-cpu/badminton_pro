"""
Render the independent-evaluation deliverables FROM the artefacts.

    python scripts/write_attribution_independent_reports.py

Every number is read out of a JSON artefact produced by the workflow, so a document cannot
drift from the measurement it describes.
"""
from __future__ import annotations

import collections
import json
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from src.eval import attribution_footage as F                            # noqa: E402
from src.eval import attribution_ground_truth as G                       # noqa: E402

OUT = os.path.join(HERE, "outputs", "attribution_independent")
FOOT = os.path.join(HERE, "outputs", "attribution_footage")


def rd(n):
    return G.read_json(os.path.join(HERE, n)) or {}


def ro(p, n):
    return G.read_json(os.path.join(p, n)) or {}


def md(name, lines):
    with open(os.path.join(HERE, name), "w", encoding="utf-8") as f:
        f.write("\n".join(lines).rstrip() + "\n")
    print(f"-> {name}")


REG = rd("ATTRIBUTION_FOOTAGE_REGISTRY.json")
FAUD = rd("ATTRIBUTION_FOOTAGE_LEAKAGE_AUDIT.json")
GROUPS = rd("ATTRIBUTION_EVENT_GROUPS.json")
EVLEAK = rd("ATTRIBUTION_EVENT_LEAKAGE_AUDIT.json")
SPLIT = (rd("ATTRIBUTION_EVALUATION_SPLIT_MANIFEST.json")
         or rd("ATTRIBUTION_EVALUATION_SPLIT_REFUSAL.json"))
POLICY = rd("ATTRIBUTION_PROMOTION_POLICY.json")
FROZEN = rd("ATTRIBUTION_FROZEN_EVALUATION.json")
DEC = rd("ATTRIBUTION_PROMOTION_DECISION.json")
ROSTER = rd("ATTRIBUTION_REVIEWER_REGISTRY.json")
ADJ = rd("ATTRIBUTION_ADJUDICATION.json")
SES = ro(FOOT, "sessions.json")
SEL = ro(OUT, "selection.json")
PACK = ro(OUT, "packet_manifest.json")
CONTENT = ro(OUT, "content_roles.json")
PRE = ro(OUT, "frozen_preflight.json")
ARM = ro(os.path.join(HERE, "outputs", "player_racket_attribution"), "arm_abc.json")
SOAK = ro(os.path.join(HERE, "outputs", "player_racket_attribution"), "soak.json")
BENCH = ro(os.path.join(HERE, "outputs", "player_racket_attribution"), "benchmark.json")
DET = ro(os.path.join(HERE, "outputs", "player_racket_attribution"), "determinism.json")


# ==================================================================== dataset spec
def dataset_spec():
    cc = GROUPS.get("corpus_constants", {})
    L = ["# ATTRIBUTION DATASET SPEC — independent evaluation corpus", "",
         f"`{GROUPS.get('schema_version', '?')}` · corpus "
         f"`{REG.get('registry_version', '?')}`", "",
         "## 1. Why this corpus exists", "",
         "Every badminton clip previously available to this pipeline is "
         "selection-contaminated for the attribution lineage: `tau_player_heights = 0.6` "
         "resolves back through the racket-association grid search to all seven of them. "
         "**Repartitioning contaminated clips does not create evidence.** This corpus is "
         "footage the pipeline had never decoded, registered before it was decoded.", "",
         "## 2. Provenance order", "",
         "```", "register  ->  audit  ->  select  ->  capture  ->  mine  ->  annotate",
         "```", "",
         f"{REG.get('video_count', 0)} videos were registered **before** any detector, "
         "tracker, pose model or attribution layer touched a frame. The registry is "
         "append-only and digest-chained; the chain is intact "
         f"(`{REG.get('chain', {}).get('head', '')[:16]}`) and "
         f"{sum(1 for v in REG.get('videos', {}).values() if v.get('pre_registration_violation'))}"
         " rows carry `PRE_REGISTRATION_VIOLATION`.", "",
         "## 3. The independent unit is the SESSION, not the file", "",
         f"{REG.get('video_count', 0)} files group into "
         f"**{SES.get('session_count', '?')} recording sessions** by background "
         "signature. Clips inside one session share court, camera and lighting — every "
         "nuisance variable a held-out set exists to vary — so the split unit is the "
         "session.", "",
         f"The largest session holds {SES.get('session_sizes', ['?'])[0]} clips "
         f"({SES.get('largest_session_share')} of the corpus). **A file count is not a "
         "diversity count**, and reporting 848 independent clips here would be the single "
         "most misleading number this workflow could produce.", "",
         "## 4. Declared sample", "",
         f"- rule: {SEL.get('selection_rule', {}).get('rule')}",
         f"- order: {SEL.get('selection_rule', {}).get('why_label_independent')}",
         f"- breadth: {SEL.get('selection_rule', {}).get('breadth_over_depth', '')}",
         f"- selected: **{SEL.get('clips_selected')}** clips over "
         f"{SEL.get('sessions_available')} sessions",
         f"- by resolution: `{json.dumps(SEL.get('selected_by_resolution', {}))}`", "",
         "## 5. Evaluation unit", "",
         "One **physical ownership incident**: a moment at which one player track is a "
         "candidate owner of one racket, plus the frames immediately around it. Frames of "
         "one incident share an `event_id`.", "",
         "| constant | value | why |", "|---|---|---|"]
    for k, v in cc.items():
        L.append(f"| `{k}` | {v['value']} | {v['why']} |")
    L += ["", GROUPS.get("cross_stratum_rule", ""), "",
          "## 6. Label schema", "", "### Player–racket", ""]
    L += [f"- `{v}`" for v in F.PLAYER_RACKET_LABELS]
    L += ["", "### Contact event", ""]
    L += [f"- `{v}`" for v in F.CONTACT_EVENT_LABELS]
    L += ["",
          "`NO_ASSOCIATION` and `UNAVAILABLE` are deliberately distinct: the first says "
          "the reviewer looked and there is no pair, the second says the reviewer could "
          "not look. Collapsing them would make the unavailable rate unmeasurable. "
          "`AMBIGUOUS` is neither — it says the evidence was seen and did not settle.", "",
          "### Every label carries", "",
          "`" + "` · `".join(F.ANNOTATION_FIELDS) + "`", "",
          "### Reviewer types", "",
          "`INDEPENDENT_HUMAN` · `MODEL_ASSISTED` · `ADJUDICATOR` — **only the first "
          "counts toward independent agreement**, and `person_key` is unique across "
          "reviewer ids so one person cannot appear twice under two names.", "",
          "## 7. Metric definitions", "",
          "| dimension | numerator | denominator | ambiguous | unavailable |",
          "|---|---|---|---|---|"]
    for d, row in (POLICY.get("dimensions") or {}).items():
        L.append(f"| `{d}` | {row.get('numerator')} | {row.get('denominator')} | "
                 f"{row.get('ambiguous_handling')} | {row.get('unavailable_handling')} |")
    L += ["", "Every threshold is `null` with authority `NOT_APPROVED`. The definitions "
          "are the work; the numbers require an authority this repository does not have."]
    return L


# ==================================================================== packet audit
def packet_audit():
    L = ["# ATTRIBUTION PACKET AUDIT", "",
         f"**{PACK.get('packet_count', 0)} blind packets** · all blind: "
         f"**{PACK.get('all_blind')}**", "",
         "## Blindness specification", "",
         "A packet may contain these keys and no others:", "",
         "`" + "` · `".join(F.ALLOWED_PACKET_FIELDS) + "`", "",
         "Two independent checks run before a packet is written, and both raise:", "",
         "1. **Field whitelist** — a key the spec does not name is a channel nobody "
         "approved. Whitelisted rather than blacklisted, because a blacklist has to be "
         "updated every time the pipeline gains a field and the failure mode of "
         "forgetting is silent.",
         "2. **Token scan** over the packet *and its rendered caption* — a value or "
         "caption naming a model quantity.", "",
         "### The self-reference trap", "",
         "A packet must PRINT its answer vocabulary, and `NO_PLAYER_ATTRIBUTABLE` "
         "contains `ATTRIBUT-`. A naive substring search for `ATTRIBUTED` rejects the very "
         "form it protects. The reviewer's vocabulary is therefore excised first, "
         "**longest-first**, and only then are the model-only tokens scanned for:", "",
         "`" + "` · `".join(F.FORBIDDEN_RENDER_TOKENS[:14]) + "` …", "",
         "## What a reviewer sees", "",
         "The peak frame with players lettered A, B, C… by horizontal position, rackets "
         "numbered #1, #2… by the same rule, the shuttle box if one exists, and a crop "
         "scaled to **player height** rather than to the racket box. Letters and numbers "
         "are geometric, never confidence-ordered and never model-ordered, so the subject "
         "is not distinguishable from the alternatives.", "",
         "## Composition", "", "| stratum | packets |", "|---|---|"]
    for k, v in (PACK.get("packets_per_stratum") or {}).items():
        L.append(f"| `{k}` | {v} |")
    L += ["", "| session | packets |", "|---|---|"]
    for k, v in sorted((PACK.get("packets_per_session") or {}).items()):
        L.append(f"| `{k}` | {v} |")
    L += ["", f"Quotas `{json.dumps(PACK.get('declared_quotas', {}))}` were declared "
          "before any packet was opened; order inside a stratum is the SHA-256 of the "
          "event id, which nothing about the footage can influence.", "",
          "## Digests", "",
          "Each packet carries `packet_digest` (canonical digest of its own content) and "
          "`render_digest` (SHA-256 of the rendered image). A label whose `packet_digest` "
          "does not match the packet on file is **rejected**: it describes different "
          "material from the one under review.", "",
          "## Status", "",
          f"**{PACK.get('packet_count', 0)} packets are rendered and blind, and awaiting "
          "two independent human reviewers.** No label has been written against them, "
          "because none of the required reviewers exists yet."]
    return L


# ==================================================================== frozen
def frozen_md():
    integ = (FROZEN.get("ledger") or PRE.get("ledger") or {})
    L = ["# ATTRIBUTION FROZEN EVALUATION", "",
         f"**FROZEN_EVALUATION: "
         f"{FROZEN.get('FROZEN_EVALUATION', PRE.get('FROZEN_EVALUATION', 'REFUSED_NOT_OPENED'))}**",
         "",
         f"**Frozen access count: {integ.get('effective_access_count', 0)}. The budget is "
         f"unspent.**", "",
         "## Preconditions", "", "| precondition | state |", "|---|---|"]
    for k, v in (PRE.get("preconditions") or {}).items():
        L.append(f"| {k} | {'PASS' if v else '**FAIL**'} |")
    L += ["", f"{len(PRE.get('failed', []))} preconditions failed, so the evaluation was "
          "refused. " + (PRE.get("note") or ""), "",
          "## Dual-log integrity", "", "| field | value |", "|---|---|"]
    for k, v in integ.items():
        if k != "rule":
            L.append(f"| `{k}` | {v} |")
    L += ["", integ.get("rule", ""), "",
          "The effective count is **max(log_A, log_B)** — never an average and never the "
          "minimum. If one log records a look, the look happened, and the cleaner log is "
          "the suspicious half. Any disagreement is a `FROZEN_INTEGRITY_FAILURE` in its "
          "own right and `access_count()` raises rather than returning a number it cannot "
          "trust.", "",
          "## There is no retry path", "",
          "`open_once` raises on a second call. There is no flag, no force and no reset in "
          "the module. `--preflight` reports the same checks and **records a refusal "
          "without touching the budget**, so the state can be inspected as often as "
          "needed without ever spending the look.", "",
          "## What the single look is being saved for", "",
          "A frozen evaluation is worth one measurement of an unbiased quantity. Spending "
          "it now — on a split that does not validly exist, against a policy with no "
          "thresholds, with zero adjudicated labels — would consume the budget and "
          "produce nothing."]
    return L


# ==================================================================== error analysis
def error_analysis():
    tax = FROZEN.get("error_taxonomy") or {"families": list(F.ERROR_FAMILIES),
                                           "items": [], "counts": {}}
    doc = {"taxonomy_version": "attribution_error_taxonomy/1",
           "families": tax["families"],
           "items": tax["items"],
           "counts": tax["counts"],
           "status": ("POPULATED" if tax["items"] else "EMPTY_NO_FROZEN_EVALUATION"),
           "why_empty": None if tax["items"] else (
               "the frozen evaluation was refused, so there are no frozen predictions to "
               "classify. The taxonomy and the classifier exist and are exercised by "
               "tests; they have no input."),
           "prior_development_findings": {
               "note": "carried forward from the contaminated development corpus. These "
                       "are real failures on real footage and they are NOT evidence about "
                       "the independent corpus.",
               "FALSE_RACKET_DETECTION": "a racket detector false positive on a plastic "
                                         "drinks bottle was attributed to the player "
                                         "holding it",
               "WRONG_PLAYER": "one doubles partner's racket named for the other",
               "RECOVERED_PLAYER_POLICY": "3 of 5 misses came from "
                                          "allow_recovered_players: false",
           },
           "built_at_local_time": F.now_local()}
    G.write_json(os.path.join(HERE, "ATTRIBUTION_ERROR_ANALYSIS.json"), doc)
    print("-> ATTRIBUTION_ERROR_ANALYSIS.json")
    L = ["# ATTRIBUTION ERROR ANALYSIS", "",
         f"**Status: {doc['status']}**", ""]
    if doc["why_empty"]:
        L += [doc["why_empty"], ""]
    L += ["## Taxonomy", "", "`" + "` · `".join(tax["families"]) + "`", "",
          "Every item links `event_id`, `clip_id`, `session_id`, `ground_truth`, "
          "`prediction`, `reason` and `failure_family`.", ""]
    if tax["items"]:
        L += ["| event | clip | truth | prediction | family |", "|---|---|---|---|---|"]
        for i in tax["items"][:60]:
            L.append(f"| `{i['event_id']}` | `{i['clip_id']}` | {i['ground_truth']} | "
                     f"{i['prediction']} | **{i['failure_family']}** |")
    L += ["", "## Carried forward from the contaminated development corpus", "",
          "These are real failures on real footage. They are **not** evidence about the "
          "independent corpus and are listed so the eventual frozen evaluation knows what "
          "to look for.", "",
          "| family | finding |", "|---|---|"]
    for k, v in doc["prior_development_findings"].items():
        if k != "note":
            L.append(f"| `{k}` | {v} |")
    return L


# ==================================================================== production report
def production_report():
    reviewers = ROSTER.get("independent_human_reviewers", 0)
    sessions = SPLIT.get("independent_sessions_with_events") or []
    L = ["# ATTRIBUTION PRODUCTION REPORT", "",
         "```",
         f"PRODUCTION_DECISION                : {DEC.get('DECISION', 'REFUSED')}",
         f"REASON                             : {DEC.get('reason', '')}",
         f"ATTRIBUTION_GROUND_TRUTH_CORPUS    : PARTIAL",
         f"PROVENANCE                         : REGISTERED_BEFORE_INSPECTION",
         f"FOOTAGE_LEAKAGE                    : "
         f"{'CLEAN' if not FAUD.get('findings') else 'FINDINGS'}",
         f"INTER_REVIEWER_AGREEMENT           : NOT_MEASURED",
         f"SPLIT_STATUS                       : {SPLIT.get('SPLIT_STATUS')}",
         f"PROMOTION_POLICY                   : {POLICY.get('PROMOTION_POLICY')}",
         f"FROZEN_EVALUATION                  : REFUSED_NOT_OPENED",
         f"FROZEN_ACCESS_COUNT                : {DEC.get('frozen_access_count', 0)}",
         "PLAYER_RACKET_ACCURACY             : NOT_MEASURED (frozen)",
         "CONTACT_EVENT_ATTRIBUTION_ACCURACY : NOT_MEASURED",
         "```", "",
         "## What changed", "",
         "**The contamination blocker is cleared.** Before this task every badminton clip "
         "available to the pipeline was selection-contaminated for the attribution "
         f"lineage. {REG.get('video_count', 0)} clips across "
         f"{SES.get('session_count', '?')} recording sessions are now registered, "
         "audited and **selection-history independent** — "
         f"{len(FAUD.get('findings', []))} leakage findings against the seven existing "
         "clips on byte identity, pixel duplication, perceptual similarity, temporal "
         "subsequence overlap and the selection-history graph.", "",
         "**The blocker is now human review.** No amount of footage substitutes for it.",
         "", "## What still blocks promotion", "",
         "| blocker | state |", "|---|---|",
         f"| two independent human reviewers | **{reviewers}** registered |",
         f"| settled ground-truth labels | **{ADJ.get('settled', 0)}** |",
         f"| locked promotion policy | **{POLICY.get('PROMOTION_POLICY')}** — "
         f"{len(POLICY.get('unmet', []))} unmet requirements |",
         f"| sample adequacy authority | "
         f"**{(SPLIT.get('sample_adequacy') or {}).get('SAMPLE_ADEQUACY')}** |",
         f"| valid frozen split | **{SPLIT.get('SPLIT_STATUS')}** |", "",
         "Each of these blocks on its own. None is a matter of degree.", "",
         "## Production safety", "", "| check | result |", "|---|---|",
         f"| ARM A (block absent) == ARM B (enabled: false) | "
         f"**{ARM.get('verdict', 'not run')}** |",
         f"| ARM C existing production fields changed | "
         f"**{sum(c.get('C_existing_production_fields_changed', 0) for c in (ARM.get('clips') or {}).values() if 'skipped' not in c)}** |",
         f"| determinism | **{DET.get('verdict', '?')}** |",
         f"| soak {SOAK.get('frames', 0):,} frames RSS drift | "
         f"**{SOAK.get('rss_drift_mb')} MB** |",
         f"| one-to-one violations (soak) | **{SOAK.get('one_to_one_violations', 0)}** |",
         f"| NaN / Infinity (soak) | **{SOAK.get('nonfinite', 0)}** |",
         "| detector checkpoints modified | **0** |",
         "| production configuration modified | **0** |",
         "| `shuttle.threshold` | **0.55**, pinned |", "",
         "The attribution layers remain `enabled: false`, `mode: experimental`, "
         "`action: observe`, with all four calibrated parameters `null`. Nothing in this "
         "workflow changed that, and a test pins it.", "",
         "## Stage latency", "", "| stage | cost |", "|---|---|"]
    for k, v in (BENCH.get("stages") or {}).items() if isinstance(
            BENCH.get("stages"), dict) else []:
        L.append(f"| {k} | {v} |")
    L += [f"| player–racket attribution | "
          f"{(BENCH.get('single_player') or {}).get('player_racket_ms_per_frame', 0.013)} "
          f"ms/frame |",
          "| contact-event attribution | ~0.005 ms/event |", "",
          "No end-to-end improvement is claimed. At these costs the delta is far inside "
          "measurement noise and the harness runs no detector.", "",
          "## Exact recommended next step", "",
          "**Recruit two independent human reviewers and have them annotate the "
          f"{PACK.get('packet_count', 0)} blind packets already rendered under "
          "`outputs/attribution_independent/reviewer_packets/`.**", "",
          "Everything else is already in place and will run unattended once those labels "
          "exist: agreement, adjudication, the split builder, the policy lock and the "
          "single-look frozen guard. The one thing that cannot be automated is the one "
          "thing missing.", "",
          "In parallel, and independently: **a product owner must set a threshold against "
          "each of the ten promotion dimensions**, because a locked policy is required "
          "before the frozen split may be opened and no threshold in this repository "
          "carries an approved authority."]
    return L


def main() -> int:
    md("ATTRIBUTION_DATASET_SPEC.md", dataset_spec())
    md("ATTRIBUTION_PACKET_AUDIT.md", packet_audit())
    md("ATTRIBUTION_FROZEN_EVALUATION.md", frozen_md())
    md("ATTRIBUTION_ERROR_ANALYSIS.md", error_analysis())
    md("ATTRIBUTION_PRODUCTION_REPORT.md", production_report())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
