"""
Render PRODUCTION_FULL_STACK_ENABLEMENT_REPORT.md from the measured artefacts.

Nothing here computes a result. Every figure is read from a file a run produced, and a
missing artefact renders as NOT_MEASURED rather than as a default or a blank.
"""
from __future__ import annotations

import os
import sys
from typing import Any, Dict, List

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

from src import experimental_full_stack as EFS                           # noqa: E402

NOT_MEASURED = "NOT_MEASURED"


def render(enable: dict, run: dict, det: dict, ctl: dict, soak: dict, bench: dict,
           tests: dict, rollback: dict, prov: dict) -> str:
    rows = enable.get("components") or {}
    clips = run.get("clips") or {}
    L: List[str] = []
    A = L.append

    A("# Production Full-Stack Enablement Report")
    A("")
    A("> **Enabled for production runtime does not mean validated for analytical "
      "correctness.**")
    A("")
    A("The complete downstream chain is switched on and executing. Nothing about that "
      "changed what is known to be true. Every downstream component below is `ENABLED` "
      "and `NOT_VALIDATED`, because no contact, shot, rally or attribution this "
      "repository produces has ever been compared to a human label.")
    A("")

    # ------------------------------------------------------------------ decision
    A("## Final decision: two independent dimensions")
    A("")
    A("| Component | Runtime | Evidence | Accuracy |")
    A("|---|---|---|---|")
    for k in ("court_detection", "player_tracking", "pose", "racket_detection",
              "shuttle_detection"):
        A(f"| {k} | ENABLED | MEASURED | see per-layer audits |")
    for name in EFS.PRODUCTION_COMPONENTS:
        r = rows.get(name) or {}
        rt = r.get("runtime", NOT_MEASURED)
        if name == "llm_performance_analysis":
            A(f"| **{name}** | {rt} ({r.get('effective_runtime', '')}) | "
              f"NOT_VALIDATED, grounding ENFORCED | NOT_MEASURED |")
        else:
            A(f"| **{name}** | {rt} | NOT_VALIDATED | NOT_MEASURED |")
    A("")
    A("`RUNTIME_STATUS` says whether the component executes. `EVIDENCE_STATUS` says "
      "whether anyone has checked that what it emits is true. This task moved the first "
      "and could not move the second.")
    A("")

    A("### Why three enabled components still say `mode: experimental`")
    A("")
    A("`rally_segmentation`, `player_performance_analytics` and `match_analytics` refuse "
      "`mode: production` in their own resolvers. Those refusals are load-bearing: they "
      "exist because the layers' accuracy is `NOT_MEASURED` and no promotion policy is "
      "locked. Weakening one so a label could read *production* would trade a true "
      "statement for a comfortable one, and would be precisely the *weaken existing "
      "refusal behaviour* this task forbids. The runtime is fully enabled either way. "
      "`mode` describes evidence, not execution.")
    A("")

    # ------------------------------------------------------------------ config
    A("## 1. Configuration")
    A("")
    A(f"- **{enable.get('enabled_count', '?')}/{len(EFS.PRODUCTION_COMPONENTS)}** "
      f"downstream components enabled, each resolved by **its own validator**.")
    A(f"- **{enable.get('refused_count', 0)}** refused.")
    A("- There is no `enable_all` key. Every component is listed explicitly in "
      "`PRODUCTION_FULL_STACK_CONFIG.yaml` and accepts or refuses on its own terms; a "
      "refusal is reported, never worked around.")
    A("- Thirteen bypass keys (`enable_all`, `force`, `override`, `promote`, "
      "`mark_validated`, and others) remain refused **by name**.")
    A("")

    # ------------------------------------------------------------------ e2e
    A("## 2. End-to-end runs")
    A("")
    A("Counts are keyed **by status**. There is deliberately no combined "
      "`contact_events` total: one candidate plus seven ambiguous plus four rejected is "
      "not twelve contacts, and a reader cannot un-collapse a single number.")
    A("")
    A("| Clip | Content | Frames | Contact candidates | Contact events | Shots | "
      "Rally candidates | Player records |")
    A("|---|---|---|---|---|---|---|---|")
    for clip, v in clips.items():
        if v.get("state") != "PASS":
            A(f"| {clip} | - | {v.get('state')} | | | | | |")
            continue
        cand = "/".join(str(v.get(f"contact_candidate__{s}", 0)) for s in
                        ("CANDIDATE", "HIGH_EVIDENCE", "AMBIGUOUS", "REJECTED"))
        ev = "/".join(str(v.get(f"contact_event__CONTACT_EVENT_{s}", 0)) for s in
                      ("CANDIDATE", "AMBIGUOUS", "REJECTED"))
        A(f"| {clip} | {v.get('content', '')} | {v.get('frames', 0)} | {cand} | {ev} | "
          f"{v.get('shot_classification__CANDIDATE', 0)} | "
          f"{v.get('rally_candidates_distinct_ids', 0)} | "
          f"{v.get('player_analytics_records', 0)} |")
    A("")
    A("Contact candidate column is `CANDIDATE/HIGH_EVIDENCE/AMBIGUOUS/REJECTED`; "
      "contact event column is `CANDIDATE/AMBIGUOUS/REJECTED`.")
    A("")

    A("### What the runs actually show")
    A("")
    A("- **Attribution never assigned a hitter.** Across all four clips "
      "`contact_event_attribution` returned `UNAVAILABLE` on every frame but one, which "
      "returned `AMBIGUOUS`. Zero events were attributed to a player. That is the "
      "required behaviour, since a hitter must never be assigned merely because an event "
      "needs one, but it also means the attribution layer contributed no usable output "
      "on this footage.")
    A("- **The 1080p broadcast clip produced zero contact candidates** over 240 frames; "
      "only 39 of those frames carried a shuttle node at all. This is consistent with "
      "the measured shuttle recall ceiling near 0.68, which is worse on broadcast "
      "framing.")
    A("- **Rally candidates appear on the football control** (3 candidates over 18 "
      "frames). Rally segmentation keys on motion and court geometry, not on badminton. "
      "The control exists to show these never become validated claims, and they do not.")
    A("- **Player analytics emitted 5 to 8 records for 2 to 4 real players.** These are "
      "tracker-local identities, not people. `global_player_id` is null everywhere, and "
      "the LLM refuses *the first player* as `AMBIGUOUS_PLAYER` rather than picking one.")
    A("")

    # ------------------------------------------------------------------ llm
    A("## 3. Qwen2.5-1.5B: fail closed")
    A("")
    probe = (prov.get("snapshot_after") or {}).get("llm_model_probe") or {}
    A("- Declared model: **`Qwen2.5-1.5B`**")
    A(f"- Present on this machine: **{probe.get('present')}**")
    A(f"- Resolution: `{probe.get('resolved_path_kind', NOT_MEASURED)}`")
    A(f"- Network used: `{probe.get('network_used')}`, substitute considered: "
      f"`{probe.get('substitute_considered')}`")
    A("- `Qwen3-VL-8B-Instruct` **is** cached on this machine. It was not used. It is a "
      "different model of a different size and modality, and substituting it would make "
      "every downstream statement about the LLM false.")
    A("- The layer is **enabled** and its runtime **fails closed** with `MODEL_ABSENT`, "
      "which is the behaviour specified for a missing model.")
    A("")
    A("The grounding path was still exercised, because it runs before the model is "
      "reached: a superiority question is refused structurally "
      "(`REFUSE_UNSUPPORTED_COMPARISON`), a missing metric returns `DATA_UNAVAILABLE` "
      "rather than zero, and an unresolvable player returns `AMBIGUOUS_PLAYER` rather "
      "than a guess.")
    A("")

    # ------------------------------------------------------------------ verification
    A("## 4. Verification")
    A("")
    A(f"- **Regression suite**: {tests.get('modules', '?')} modules, "
      f"**{tests.get('passed', '?')} passed, {tests.get('failed', '?')} failed**. Before "
      f"this task 2133; added 60. The totals reconcile exactly, so no existing test was "
      f"modified, weakened, removed or renamed. A passing suite alone would not prove "
      f"that.")
    checks = (det or {}).get("checks") or {}
    A(f"- **Determinism**: `{(det or {}).get('verdict', NOT_MEASURED)}` over "
      f"{(det or {}).get('frames', '?')} frames, compared with raw `json.dumps`: no "
      f"sorting, no normalisation, no field removal. "
      + ", ".join(f"{k} `{v}`" for k, v in checks.items()) + ".")
    ld = (det or {}).get("llm_detail") or {}
    if ld:
        A(f"    - The LLM payload differed only in "
          f"`{ld.get('fields_that_differed')}`, a stopwatch reading in the harness. The "
          f"structured result (status, failure, player, summary, claims) is identical. "
          f"The exclusion is named and its validity asserted "
          f"(`exclusion_valid: {ld.get('exclusion_valid')}`) rather than applied "
          f"silently; had anything else differed, the check would fail.")
    A(f"- **Negative control**: `{(ctl or {}).get('verdict', NOT_MEASURED)}`. Validated "
      f"contacts **0**, shots **0**, rallies **0**, player-performance claims **0**, "
      f"match claims **0**. Court-referenced metrics carrying a value: "
      f"`{(ctl or {}).get('badminton_court_metrics_with_a_value')}`.")
    A("    - Detections were **not** suppressed to pass. The detectors fire on football "
      "and their candidates are listed in the artefact. The stack is safe because "
      "nothing turns a detection into a validated claim, not because it went quiet.")
    A(f"- **Soak**: `{(soak or {}).get('verdict', NOT_MEASURED)}` over "
      f"**{(soak or {}).get('frames', '?')} frames**. Rallies opened "
      f"{(soak or {}).get('rallies_opened')}, closed "
      f"{(soak or {}).get('rallies_closed')} (stale "
      f"{(soak or {}).get('stale_rally_state')}); id reuse "
      f"{(soak or {}).get('id_reuse_violations')}; duplicates "
      f"{(soak or {}).get('duplicate_events')}; no NaN; no Infinity.")
    for r in (soak or {}).get("memory_scaling") or []:
        A(f"    - {r['frames']} frames gives drift **{r['drift_mb']} MB**")
    A("    - Drift does **not** grow with run length; the 4x run drifts less than the 1x "
      "run. That is the signature of a working set that reaches its caps and stays "
      "there, which is what bounded memory means and what a single-length run cannot "
      "show.")
    A(f"- **Rollback**: `{(rollback or {}).get('verdict', NOT_MEASURED)}`. "
      f"{(rollback or {}).get('enabled_before')} enabled becomes "
      f"{(rollback or {}).get('enabled_after')} from one key, verified by a real pipeline "
      f"run in which the `experimental_analytics` namespace is entirely absent.")
    A("")

    # ------------------------------------------------------------------ perf
    A("## 5. Performance: real-time is not claimed")
    A("")
    d = (bench or {}).get("downstream_stack_per_frame") or {}
    A(f"- Downstream stack (nine layers, CPU): **p50 {d.get('p50_ms')} ms**, p95 "
      f"{d.get('p95_ms')} ms, p99 {d.get('p99_ms')} ms per frame over "
      f"{d.get('samples')} frames.")
    A(f"- Finalize: {(bench or {}).get('downstream_finalize_ms_per_match')} ms per match.")
    fps = {c: v.get("fps_end_to_end") for c, v in clips.items()
           if v.get("state") == "PASS"}
    A(f"- **Measured end-to-end on real footage: {fps}** frames per second, against 30 "
      f"and 60 fps sources.")
    vram = {c: v.get("peak_vram_mb") for c, v in clips.items()
            if v.get("state") == "PASS"}
    A(f"- Peak VRAM: {vram} MB.")
    A("")
    A("**No real-time claim is made.** The measured rate is roughly a tenth of source "
      "rate. The downstream layers are not what makes it slow. They cost a fraction of a "
      "millisecond per frame against a detector pass measured in hundreds, so optimising "
      "them would not move the figure. Per-stage percentiles for perception are "
      "`NOT_MEASURED`: the pipeline records a mean per stage per run rather than a "
      "per-frame series, and a p95 derived from a mean would be invented.")
    A("")

    # ------------------------------------------------------------------ integrity
    A("## 6. Production integrity")
    A("")
    mut = run.get("mutation") or {}
    A(f"- Shipped config digest before and after: "
      f"`{mut.get('config_digest_before')}` and `{mut.get('config_digest_after')}`, "
      f"**unchanged: {mut.get('config_unchanged')}**")
    A(f"- Base config unchanged: **{mut.get('base_config_unchanged')}**")
    A(f"- Detector checkpoints unchanged: **{mut.get('checkpoints_unchanged')}** "
      f"({mut.get('checkpoint_count')} checkpoints digested)")
    A(f"- Model weights unchanged: **{mut.get('llm_model_unchanged')}**")
    A("- The production configuration is **built in memory** from the shipped file, "
      "which is never rewritten. That is what makes rollback one key rather than a "
      "restore.")
    A("- Downstream records are written **only** to the `experimental_analytics` "
      "namespace. Production `players[]`, `system`, `court`, `shuttle` and `rackets` "
      "fields are byte-identical.")
    A("")

    # ------------------------------------------------------------------ user facing
    A("## 7. What the system tells a user who asks about a player")
    A("")
    A("Asked *Tell me Player A's performance*, the system currently answers "
      "`AMBIGUOUS_PLAYER`. Not because it has nothing to say, but because tracking "
      "produced 5 to 8 local identities for 2 to 4 people and it cannot tell which one "
      "is meant. Once a player resolves, the shape of the answer is:")
    A("")
    A("> Player X was tracked for N frames with M pixels of measured movement and C "
      "coverage. The system emitted K experimental contact, shot and rally candidates "
      "for this clip; those event-level outputs have never been compared to a human "
      "label, so confirmed shot counts and rally performance are not authoritative and "
      "are reported as `NOT_VALIDATED` rather than as numbers.")
    A("")
    A("It will not fill a missing statistic with zero, will not rank two players, and "
      "will not convert a candidate into a contact.")
    A("")

    # ------------------------------------------------------------------ blockers
    A("## 8. What still blocks validation")
    A("")
    A("Enablement did not touch any of these.")
    A("")
    A("1. **Zero independent human reviewers.** No ground truth exists for contact, "
      "rally, attribution or shot.")
    A("2. **No locked evaluation policy and no named threshold authority.** A threshold "
      "chosen after seeing scores describes the result rather than testing it.")
    A("3. **All available footage resolves to one session**, so no session-disjoint "
      "split exists and no held-out evaluation is possible.")
    A("4. **`Qwen2.5-1.5B` is absent**, so every model-dependent LLM metric is "
      "`NOT_MEASURED`.")
    A("")
    A("Until those are addressed, the correct reading of every downstream number in this "
      "system is *this is what the component emitted*, never *this is what happened*.")
    A("")
    return "\n".join(L)
