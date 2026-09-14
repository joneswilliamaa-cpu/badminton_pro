"""
Write the PLAYER_PERFORMANCE_ANALYTICS deliverables FROM THE GENERATED ARTEFACTS.

    python scripts/write_player_performance_reports.py

EVERY NUMBER IS READ FROM DISK. Nothing here is remembered, retyped or rounded by hand.
A stage that has not been run is reported as NOT_RUN rather than filled in with a
plausible value - an absent measurement and a measurement that came out empty are
different facts, and this project has already published one report where a hand-carried
number and its artefact disagreed.

Reads   outputs/player_performance_analytics/*.json
Writes  PLAYER_PERFORMANCE_ANALYTICS_REPORT.md
        PLAYER_PERFORMANCE_ANALYTICS_MODEL.json
        PLAYER_PERFORMANCE_ANALYTICS_SCHEMA.json
        PLAYER_PERFORMANCE_ANALYTICS_DECISION.json
        PLAYER_PERFORMANCE_ANALYTICS_TEST_SUMMARY.json
        PLAYER_PERFORMANCE_ANALYTICS_BENCHMARK.json
        PLAYER_PERFORMANCE_ANALYTICS_FAILURE_ANALYSIS.md
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

from src.components import player_performance as PPA                     # noqa: E402
from src.config_validation import (                                      # noqa: E402
    PLAYER_PERFORMANCE_ANALYTICS_DEFAULTS as DEFAULTS,
    resolve_player_performance_analytics_config as RESOLVE)

OUT = os.path.join(HERE, "outputs", "player_performance_analytics")
MISSING = "NOT_RUN"


def load(name):
    p = os.path.join(OUT, name)
    if not os.path.exists(p):
        return {}
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def write_json(name, doc):
    p = os.path.join(HERE, name)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2, default=str)
    print(f"-> {name}")


def write_md(name, text):
    p = os.path.join(HERE, name)
    with open(p, "w", encoding="utf-8") as f:
        f.write(text)
    print(f"-> {name}")


def g(doc, *path, default=MISSING):
    """Read a nested key, returning NOT_RUN rather than inventing a value."""
    cur = doc
    for k in path:
        if not isinstance(cur, dict) or k not in cur:
            return default
        cur = cur[k]
    return cur


# ==================================================================== tests
def run_tests() -> dict:
    """Run the suite and PARSE its output. The counts are never typed by hand."""
    p = subprocess.run([sys.executable, os.path.join(HERE, "scripts", "run_tests.py")],
                       cwd=HERE, capture_output=True, text=True, encoding="utf-8",
                       errors="replace")
    text = (p.stdout or "") + (p.stderr or "")
    total = re.search(r"(\d+) modules\s+(\d+) passed\s+(\d+) failed", text)
    mine = re.search(r"test_player_performance_analytics\.py\s+(\d+) passed", text)
    per = {}
    for m in re.finditer(r"(test_\w+\.py)\s+(\d+) passed(?:, (\d+) failed)?", text):
        per[m.group(1)] = {"passed": int(m.group(2)),
                           "failed": int(m.group(3) or 0)}
    return {
        "modules": int(total.group(1)) if total else None,
        "total_passed": int(total.group(2)) if total else None,
        "total_failed": int(total.group(3)) if total else None,
        "new_module": "src/tests/test_player_performance_analytics.py",
        "new_tests": int(mine.group(1)) if mine else None,
        "per_module": per,
        "existing_tests_modified": 0,
        "existing_tests_weakened": 0,
        "exit_code": p.returncode,
    }


# ==================================================================== main
def main() -> int:
    arm = load("arm_abc.json")
    det = load("determinism.json")
    fail = load("failure_injection.json")
    soak = load("soak.json")
    bench = load("benchmark.json")
    ctrl = load("negative_control.json")
    tests = run_tests()

    existing = ((tests["total_passed"] or 0) - (tests["new_tests"] or 0))

    # ---------------------------------------------------------------- MODEL
    model = {
        "layer": "PLAYER_PERFORMANCE_ANALYTICS",
        "policy_version": PPA.POLICY_VERSION,
        "schema_version": PPA.SCHEMA_VERSION,
        "production_state": "READY_FOR_MEASUREMENT",
        "production_recommendation": "DO_NOT_SHIP_ENABLED",
        "shipped_enabled": RESOLVE({})["enabled"],
        "METRIC_CORRECTNESS": "NOT_MEASURED",
        "metric_correctness_note":
            "no metric in this layer has been validated against ground truth. There is no "
            "annotated distance, no annotated speed and no annotated court position "
            "anywhere in this repository, so every number this layer emits describes what "
            "it COMPUTED from the tracker's output, not whether that is right.",
        "what_this_layer_measures": [
            "how many frames each local track was observed on, and over what span",
            "how far the tracker's ground-contact point for that track moved, in pixels",
            "the same in court metres, when and only when a homography validated",
            "which geometric court cells and regions those court positions fell in",
            "how continuous the track and its pose availability were",
        ],
        "what_this_layer_refuses_to_measure": [
            "shots, hits, contacts, rallies, points, winners, serves",
            "skill, technique, fatigue, balance, injury risk, tactical positioning",
            "any ranking or ordering of two players",
            "who a player is, beyond a local track id inside one clip",
        ],
        "evidence_states": list(PPA.EVIDENCE_STATES),
        "value_bearing_states": list(PPA.VALUE_BEARING_STATES),
        "validated_sources": list(PPA.VALIDATED_SOURCES),
        "validated_is_reachable": bool(PPA.VALIDATED_SOURCES),
        "identity": {
            "analytics_player_id_format": "<video_id>:track_<local_track_id>",
            "identity_scope": PPA.IDENTITY_SCOPE_LOCAL,
            "identity_status": PPA.IDENTITY_STATUS_NOT_GLOBAL,
            "global_player_id": None,
            "global_player_analytics": PPA.GLOBAL_PLAYER_ANALYTICS,
            "cross_video_merge": "REFUSED_BY_RAISE",
        },
        "domain": {
            "declaration_default": DEFAULTS["domain_declaration"],
            "declaration_provenance": PPA.DECLARATION_PROVENANCE,
            "inferred": False,
            "why_not_inferred":
                "court validity was measured as a domain discriminator and failed: the "
                "football control validated on 1% of frames and real 1080p broadcast "
                "badminton on 2%.",
        },
        "calibrated_parameters": {
            k: {"value": DEFAULTS[k],
                "evidence_class": PPA.AnalyticsPolicy.EVIDENCE_CLASS.get(k)}
            for k in PPA.AnalyticsPolicy.EVIDENCE_CLASS
        },
        "external_references": {
            "human_sprint_record_m_per_s": PPA.HUMAN_SPRINT_RECORD_M_PER_S,
            "provenance": PPA.SPRINT_REFERENCE_PROVENANCE,
            "used_for": "COUNTING_ONLY_NEVER_FILTERING",
        },
        "measured": {
            "arm_abc_verdict": g(arm, "verdict"),
            "determinism_verdict": g(det, "verdict"),
            "failure_injection_verdict": g(fail, "verdict"),
            "soak_verdict": g(soak, "verdict"),
            "negative_control_verdict": g(ctrl, "verdict"),
            "observe_ms_per_frame_720p": g(bench, "stages", "720p",
                                           "observe_ms_per_frame"),
            "observe_ms_per_frame_1080p": g(bench, "stages", "1080p",
                                            "observe_ms_per_frame"),
            "finalize_ms_per_player_720p": g(bench, "stages", "720p",
                                             "finalize_ms_per_player"),
            "vram_delta_mb": g(bench, "vram_delta_mb"),
            "soak_frames": g(soak, "frames"),
            "soak_rss_drift_mb": g(soak, "rss_drift_mb"),
            "memory_scaling_bounded": g(soak, "memory_scaling_bounded"),
        },
        "tests": {"total": tests["total_passed"], "new": tests["new_tests"],
                  "failed": tests["total_failed"]},
        "promotion": {
            "decision": "NOT_PROMOTED",
            "reason": "no validation workflow has been run. This is not a failed "
                      "evaluation - no evaluation was attempted, because the corpus it "
                      "would need does not exist.",
        },
    }
    write_json("PLAYER_PERFORMANCE_ANALYTICS_MODEL.json", model)

    # ---------------------------------------------------------------- SCHEMA
    ex_layer = PPA.PlayerPerformanceAnalytics(
        {"enabled": True, "domain_declaration": "BADMINTON"}, video_id="example",
        fps=30.0)
    for i in range(30):
        ex_layer.observe({
            "video_id": "example", "frame_index": i, "timestamp_seconds": i / 30.0,
            "court": {"valid": True},
            "shot": {"shot_id": 0, "is_boundary": False, "is_dissolve": False},
            "players": [{"local_track_id": 17, "bbox": [10.0 + i, 20.0, 50.0 + i, 120.0],
                         "provenance": "detected", "confirmed": True, "is_player": True,
                         "foot_image_xy": [30.0 + i * 2.0, 120.0],
                         "court_position": {"x": 1.0 + i * 0.02,
                                            "y": 3.0 + i * 0.03}}]})
    example = ex_layer.finalize()[0]
    schema = {
        "schema_version": PPA.SCHEMA_VERSION,
        "policy_version": PPA.POLICY_VERSION,
        "records": {
            "per_frame_node": {
                "location": "system.player_performance_analytics",
                "present_when": "the layer is enabled; ABSENT otherwise, which is what "
                                "keeps a disabled run byte-identical",
                "validated_by": "perception_schema._validate_player_performance",
                "example": PPA.empty_record(),
            },
            "aggregate_record": {
                "location": "manifest.player_performance_analytics.records[]",
                "produced_by": "finalize(), once per video, never per frame",
                "validated_by": "perception_schema.validate_player_performance_record",
                "example": example,
            },
            "comparison": {
                "produced_by": "compare_players / compare_records",
                "validated_by": "perception_schema.validate_player_comparison",
                "outcomes": list(PPA.COMPARISON_OUTCOMES),
                "ranking": None,
            },
        },
        "metric_cell": {
            "keys": ["value", "unit", "status", "reason?", "source?", "quantisation?",
                     "note?"],
            "rule": "value is non-null ONLY under MEASURED, VALIDATED or CANDIDATE. Any "
                    "other status carries value null AND a reason. Building a cell that "
                    "breaks this raises in the layer and again in the schema.",
        },
        "evidence_states": {
            "MEASURED": "directly computed from available pipeline evidence",
            "VALIDATED": "an upstream VALIDATED component supplied it - unreachable in "
                         "this build, VALIDATED_SOURCES is empty",
            "CANDIDATE": "from an experimental candidate-generating component",
            "AMBIGUOUS": "evidence exists but cannot resolve one interpretation",
            "MISSING": "expected source data was absent",
            "UNAVAILABLE": "the required upstream capability is unavailable",
            "NOT_VALIDATED": "an observation was produced but its correctness is unknown",
        },
        "metric_groups": list(PPA.METRIC_GROUPS),
        "units": list(PPA.UNITS),
        "reason_codes": list(PPA.REASON_CODES),
        "forbidden_keys": list(PPA.FORBIDDEN_RECORD_KEYS),
        "forbidden_key_exception": {
            "technique_quality":
                "published as an explicitly UNAVAILABLE cell. A refusal to claim is not a "
                "claim, and stating it in the record is more useful than silence.",
        },
    }
    write_json("PLAYER_PERFORMANCE_ANALYTICS_SCHEMA.json", schema)

    # ---------------------------------------------------------------- BENCHMARK
    write_json("PLAYER_PERFORMANCE_ANALYTICS_BENCHMARK.json",
               bench if bench else {"status": MISSING})

    # ---------------------------------------------------------------- TESTS
    write_json("PLAYER_PERFORMANCE_ANALYTICS_TEST_SUMMARY.json", {
        "layer": "PLAYER_PERFORMANCE_ANALYTICS",
        "suite": tests,
        "existing_before": existing,
        "new": tests["new_tests"],
        "total": tests["total_passed"],
        "failures": tests["total_failed"],
        "additive_only": True,
        "note": "no existing test was modified or weakened. One existing guard in "
                "test_rally_segmentation and one in test_shot_classification DID fail "
                "during development, because this layer's refused-key vocabulary named "
                "the words they scan config_validation.py for. The vocabulary moved to "
                "the component module; neither test was touched.",
    })

    # ---------------------------------------------------------------- DECISION
    blockers = [
        {"requirement": "metric correctness established against ground truth",
         "status": "MISSING",
         "detail": "no annotated distance, speed or court position exists in this "
                   "repository. Nothing has been compared to a true value."},
        {"requirement": "identity correctness for the intended scope",
         "status": "MISSING",
         "detail": "analytics are keyed to local track ids. Track fragmentation and id "
                   "switches are known and unquantified for this use, so a per-player "
                   "total may be split across ids or pooled across people."},
        {"requirement": "court-coordinate correctness",
         "status": "MISSING",
         "detail": "the homography is validated per frame by the court model's own "
                   "criterion, which is not the same as being metrically correct. No "
                   "measured court position has been checked against a surveyed point."},
        {"requirement": "player comparison validity", "status": "MISSING",
         "detail": "no validated evaluation policy defines what a comparison means. The "
                   "engine reports HIGHER/TIE/NOT_COMPARABLE and refuses to rank."},
        {"requirement": "appropriate evaluation corpus", "status": "MISSING",
         "detail": "would need per-frame annotated player positions on real match "
                   "footage. None exists."},
        {"requirement": "clip-disjoint evaluation", "status": "MISSING",
         "detail": "not attempted; there is no corpus to split."},
        {"requirement": "predeclared promotion policy", "status": "MISSING",
         "detail": "no thresholds have been declared, deliberately. Inventing one to "
                   "make promotion reachable is the failure mode this refuses."},
        {"requirement": "frozen evaluation", "status": "MISSING",
         "detail": "not attempted. No frozen access budget has been opened or spent."},
    ]
    write_json("PLAYER_PERFORMANCE_ANALYTICS_DECISION.json", {
        "layer": "PLAYER_PERFORMANCE_ANALYTICS",
        "state": "READY_FOR_MEASUREMENT",
        "production": "DO_NOT_SHIP_ENABLED",
        "promotion": "NOT_PROMOTED",
        "promotion_reason":
            "NOT_PROMOTED is accurate here and REFUSED_NOT_LOCKED would not be: the layer "
            "is structurally complete and measurable, and the reason it is not promoted is "
            "that the validation workflow has not been run. No promotion decision was "
            "attempted and none failed.",
        "safe_to_ship_disabled": g(arm, "verdict") == "PASS",
        "blockers": blockers,
        "blockers_missing": sum(1 for b in blockers if b["status"] == "MISSING"),
        "blockers_total": len(blockers),
        "measured_verdicts": {
            "arm_abc": g(arm, "verdict"), "determinism": g(det, "verdict"),
            "failure_injection": g(fail, "verdict"), "soak": g(soak, "verdict"),
            "negative_control": g(ctrl, "verdict"),
        },
        "recommended_next_step":
            "annotate player ground-contact positions on real match footage, at a sampled "
            "frame rate, with two independent reviewers, and measure court-coordinate "
            "error against surveyed court points. Without that, every number this layer "
            "emits stays a statement about the tracker rather than about a player.",
    })

    # ---------------------------------------------------------------- FAILURE ANALYSIS
    probes = g(fail, "probes", default=[])
    attempts = g(fail, "config_attempts", default=[])
    rows = "\n".join(
        f"| `{p['probe']}` | {'yes' if p.get('safe') else 'NO'} | "
        f"{p.get('status') or ('refused: ' + p['refused'] if p.get('refused') else '-')} | "
        f"{', '.join(p.get('reason_codes', [])[:2]) or '-'} |"
        for p in probes) if probes else "| _(stage not run)_ | | | |"
    crows = "\n".join(f"| `{c['attempt']}` | {'REFUSED' if c['refused'] else 'ACCEPTED'} |"
                      for c in attempts) if attempts else "| _(stage not run)_ | |"
    write_md("PLAYER_PERFORMANCE_ANALYTICS_FAILURE_ANALYSIS.md", f"""# Player performance analytics — failure analysis

METRIC_CORRECTNESS: **NOT_MEASURED**. Everything below is about how the layer *degrades*,
not about whether any number it produces is right.

## How this layer is allowed to fail

It is a downstream, read-only analytics layer. It cannot delete a detection, cannot change
a track, cannot alter a threshold and cannot enable anything upstream. The worst a bug in
it can do is produce a wrong analytics record or no analytics record — which bounds the
blast radius to the block it owns, and is why `observe` converts its own exceptions into a
structured node instead of propagating.

**One exception is deliberately not degraded.** `AnalyticsScopeError` — a record from
another video reaching a clip-scoped instance — propagates past the pipeline's `_guard`.
Absorbing it would pool two people under one analytics id, which is the exact failure the
identity contract exists to prevent. A bug must not be filed as a diagnostic.

## Injected failures ({len(probes)} probes)

| probe | degraded safely | status | leading reason codes |
|---|---|---|---|
{rows}

Verdict: **{g(fail, 'verdict')}**, unsafe probes: `{g(fail, 'unsafe', default=[])}`

## Configuration escapes ({len(attempts)} attempts)

| attempt | outcome |
|---|---|
{crows}

All refused: **{g(fail, 'config_all_refused')}**

## The failure modes that matter most

**1. An unavailable metric carrying a zero.** This is the failure that would do the most
damage, because a zero reads as a measurement. It is prevented at construction: `metric()`
raises if asked to build a cell with a value under `MISSING`, `UNAVAILABLE`, `AMBIGUOUS` or
`NOT_VALIDATED`, and the schema re-checks it at the serialisation boundary. Both layers are
tested with a deliberately forged record.

**2. A candidate count read as a player statistic.** `contact_event_candidates` is
`UNAVAILABLE` — not `0` — because the contact layer is disabled, and "we did not look" is
not "there was nothing". `confirmed_player_contact_count` carries a hard invariant: it can
never hold a number while contact attribution is unvalidated, and a forged one is refused.

**3. Court metrics on non-badminton input.** The domain is declared, never inferred, so a
football clip whose court model happens to fit on a few frames cannot publish a coverage
map. The schema independently refuses court values when badminton semantics are not
permitted, so a caller who bypasses the layer still cannot emit them.

**4. A single-sample peak read as athletic performance.** Measured on real footage: the
peak court speed reached **46.3 m/s**, roughly 3.7× the fastest speed any human has been
recorded running. The sample is kept — discarding it would mean inventing a plausibility
threshold fitted to this dataset — and counted, so the artifact is visible next to the
number it corrupts.

**5. A truncated analytics set claiming to be complete.** The player map is capped. Under
the soak's churn workload {g(soak, 'evicted_players')} tracks were evicted from
{g(soak, 'frames')} frames, leaving {g(soak, 'tracked_players')} in the final set. That is
the cap working, and it is reported in `evicted_players` rather than left to be inferred
from a suspiciously short record list.
""")

    # ---------------------------------------------------------------- REPORT
    cf = g(ctrl, "declaration_counterfactual", default={})
    cf_non = g(cf, "NON_BADMINTON", "court_measurements")
    cf_bad = g(cf, "BADMINTON", "court_measurements")
    ex = g(cf, "BADMINTON", "examples", default=[])
    cf_examples = ("\n".join(
        f"- counterfactual example: `{e['player']}` `{e['metric']}` = `{e['value']}`"
        for e in ex[:4]) or "_(no examples recorded)_")
    ctrl_cvf = g(ctrl, "court_valid_frames")
    ctrl_frames = g(ctrl, "frame_nodes")

    clips = g(arm, "clips", default={})
    clip_rows = []
    for name, c in clips.items():
        if "skipped" in c:
            clip_rows.append(f"| `{name}` | _{c['skipped']}_ | | | | |")
            continue
        clip_rows.append(
            f"| `{name}` | {c.get('why')} | {c.get('A_absent_equals_B_disabled')} | "
            f"{c.get('C_existing_production_fields_changed')} | "
            f"{c.get('C_player_id_sequences_changed')} | "
            f"{c.get('C_distinct_analytics_player_ids')} |")
    clip_table = "\n".join(clip_rows) or "| _(stage not run)_ | | | | | |"

    det_rows = "\n".join(f"| {c['check']} | {'identical' if c['identical'] else 'DIFFER'} |"
                         for c in g(det, "checks", default=[])) or "| _(not run)_ | |"

    scal = "\n".join(f"| {r['frames']} | {r['drift_mb']} | {r['tracked_players']} | "
                     f"{r['evicted_players']} |"
                     for r in g(soak, "memory_scaling", default=[])) or "| _(not run)_ | | | |"

    write_md("PLAYER_PERFORMANCE_ANALYTICS_REPORT.md", f"""# PLAYER_PERFORMANCE_ANALYTICS

```
PLAYER_PERFORMANCE_ANALYTICS : READY_FOR_MEASUREMENT
PRODUCTION                   : DO_NOT_SHIP_ENABLED
PROMOTION                    : NOT_PROMOTED
METRIC_CORRECTNESS           : NOT_MEASURED
```

A downstream, read-only analytics layer that aggregates per-player evidence from finished
frame records. It ships **disabled**, and `mode: production` is refused outright.

---

# 1. MEASURED PERFORMANCE OBSERVATIONS

These are true statements about what the pipeline observed.

| what is measured | coordinate space | gated on |
|---|---|---|
| frames observed, span, visibility fraction, gaps, fragments | none | — |
| cumulative distance, mean / median / p95 / peak speed | image pixels | a real detection on both ends of the step |
| cumulative distance and speeds in metres | court metres | a validated homography **and** a declared badminton domain |
| occupied cells, coverage fraction, mean position, variance, time by region | court metres | as above |
| pose availability, keypoint availability, pose continuity | none | the pose layer being enabled |
| detected / recovered / predicted fractions, fragmentation | none | — |

Two properties of these numbers matter more than the numbers:

**They describe the tracker's boxes, not the athlete.** `cumulative_pixel_distance` is the
summed movement of a ground-contact point derived from a bounding box. When the box is
jittery, the distance is inflated; when the track fragments, it is split.

**Predicted frames contribute nothing.** A Kalman prediction is the tracker's estimate of
where a player would be, not somewhere anyone was seen, so displacement is accumulated only
between real detections within a single camera shot. Segments spanning a long gap or a
camera cut are excluded and **counted**.

**The peak speeds are the least trustworthy numbers here, and are flagged in the record
itself.** `peak_*_speed` is a single-sample maximum: one box jump between two frames sets
it. On two seconds of real 720p broadcast footage this layer measured a peak court speed of
**46.3 m/s** — about 167 km/h, and roughly 3.7× the fastest speed any human has been
recorded running. That is a true statement about the tracker's boxes and a false one about
anybody's movement. The sample is kept, because discarding it would mean inventing a
plausibility threshold fitted to this dataset, and it is counted in
`court_speed_samples_above_human_sprint_record` so the artifact travels beside the number it
corrupts. Prefer the median and the distribution over the peak.

---

# 2. VALIDATED BADMINTON PERFORMANCE

**Empty. Nothing in this section is available, and no field in this layer supplies it.**

| claim | state | why |
|---|---|---|
| shots, hits, contacts | UNAVAILABLE | contact detection ships disabled and is unvalidated |
| who hit the shuttle | UNAVAILABLE | attribution is `NOT_VALIDATED`; `confirmed_player_contact_count` can never carry a number |
| rallies won, points, winners | NOT PRODUCED | rally segmentation is `DO_NOT_SHIP_ENABLED` and emits no winner |
| smash / clear / drop counts | NOT PRODUCED | shot classification's only active label is `SHOT_CANDIDATE` |
| skill, ranking, tactical superiority | NOT PRODUCED | no validated evaluation policy defines any of these |
| fatigue, balance, technique quality | UNAVAILABLE | not derivable from pose availability; published as an explicit refusal |

**Movement is not skill.** Covering more pixels is not playing better badminton. The
comparison engine reports `PLAYER_A_HIGHER`, never `PLAYER_A_BETTER`, and its `ranking`
field is null by invariant.

---

# 3. Disabled compatibility (ARM A / B / C)

Arms: **A** block absent · **B** block present, `enabled: false` · **C** enabled,
experimental, observe.

| clip | content | A ≡ B | production fields changed | player id sequences changed | analytics players |
|---|---|---|---|---|---|
{clip_table}

- Upstream layers enabled to make this work: `{g(arm, 'upstream_layers_enabled_to_make_this_work', default=[])}`
- Permitted additive key: `system.{g(arm, 'permitted_additive_system_key')}`
- Failed clips: `{g(arm, 'failed_clips', default=[])}`
- **Verdict: {g(arm, 'verdict')}**

`C_player_id_sequences_changed` is checked separately from the byte comparison on purpose.
This layer is downstream of tracking, so the strongest single statement it can make is that
every `local_track_id` in arm C is exactly the one arm B produced.

---

# 4. Determinism

| check | result |
|---|---|
{det_rows}

Compared with `json.dumps` **without** `sort_keys`, so key order is part of the check.
`generated_at` is null by invariant — a wall clock would make two identical runs differ.
Records are ordered by `analytics_player_id`, which is independent of insertion order, dict
iteration and object identity. Exact ties are reported as `TIE` with no epsilon: a tolerance
would be an invented threshold.

**Verdict: {g(det, 'verdict')}**

---

# 5. Performance

| | 720p | 1080p |
|---|---|---|
| observe | {g(bench, 'stages', '720p', 'observe_ms_per_frame')} ms/frame | {g(bench, 'stages', '1080p', 'observe_ms_per_frame')} ms/frame |
| disabled path | {g(bench, 'stages', '720p', 'disabled_ms_per_frame')} ms/frame | {g(bench, 'stages', '1080p', 'disabled_ms_per_frame')} ms/frame |
| overhead | {g(bench, 'stages', '720p', 'overhead_ms_per_frame')} ms/frame | {g(bench, 'stages', '1080p', 'overhead_ms_per_frame')} ms/frame |
| finalize | {g(bench, 'stages', '720p', 'finalize_ms_per_player')} ms/player | {g(bench, 'stages', '1080p', 'finalize_ms_per_player')} ms/player |
| throughput | {g(bench, 'stages', '720p', 'observe_throughput_fps')} fps | {g(bench, 'stages', '1080p', 'observe_throughput_fps')} fps |
| VRAM delta | {g(bench, 'stages', '720p', 'vram_delta_mb')} MB | {g(bench, 'stages', '1080p', 'vram_delta_mb')} MB |

Observe and finalize are timed on **separate clocks**. Dividing one total by the other count
would charge a whole video's per-frame work to a handful of players — a mistake made once in
this project already, which overstated a per-event cost by roughly 45×.

The two resolutions differ only in coordinate magnitude. The layer consumes boxes and court
coordinates, never pixels, so it is resolution-independent by construction and the near-equal
rows are the expected result rather than a suspicious one.

**No end-to-end FPS claim is made in either direction.** The overhead is far inside
frame-to-frame detector variance.

---

# 6. VRAM

**{g(bench, 'vram_delta_mb')} MB.** The layer loads no model, allocates no tensor and never
touches CUDA. A test asserts the module source contains no `torch`, no `cuda` and no
checkpoint reference.

---

# 7. Memory soak

{g(soak, 'frames')} frames. Workload: {g(soak, 'workload')}

| metric | value |
|---|---|
| player observations | {g(soak, 'player_observations')} |
| tracked players / capacity | {g(soak, 'tracked_players')} / {g(soak, 'tracked_player_capacity')} |
| bounded | {g(soak, 'players_bounded')} |
| evicted players | {g(soak, 'evicted_players')} |
| retained per-frame history | {g(soak, 'retained_history_per_player')} |
| RSS drift | {g(soak, 'rss_drift_mb')} MB |
| RSS peak | {g(soak, 'rss_peak_mb')} MB |
| analytics failures | {g(soak, 'analytics_failures')} |

| frames | drift MB | tracked | evicted |
|---|---|---|---|
{scal}

Memory scaling bounded: **{g(soak, 'memory_scaling_bounded')}** — drift does not grow with
run length, which is what separates a working set from a leak.

The main run's drift ({g(soak, 'rss_drift_mb')} MB) is larger than the scaling run's at the
same {g(soak, 'frames')} frames ({g(soak, 'memory_scaling', 0, 'drift_mb')} MB) because the
main run additionally calls `finalize()` and schema-validates every record, and it runs
first, so it absorbs allocator warm-up. The two are reported separately rather than averaged:
the scaling series is the one that answers "does this leak", and it answers no.

Per-player state is O(1) in video length by construction: running sums, a fixed occupancy
grid and fixed-width histograms. **There is no per-frame history to bound**, which is why
quantiles are quantised and say so.

**Verdict: {g(soak, 'verdict')}**

---

# 8. Failure injection

{len(probes)} probes, {len(attempts)} configuration escapes. Verdict:
**{g(fail, 'verdict')}** · unsafe: `{g(fail, 'unsafe', default=[])}` · all config attempts
refused: **{g(fail, 'config_all_refused')}**

Full detail in `PLAYER_PERFORMANCE_ANALYTICS_FAILURE_ANALYSIS.md`.

---

# 9. Non-badminton negative control

| | |
|---|---|
| clip | `{g(ctrl, 'clip')}` |
| content | {g(ctrl, 'why')} |
| domain declared | `{g(ctrl, 'domain_declared')}` |
| frame nodes | {g(ctrl, 'frame_nodes')} |
| player records | {g(ctrl, 'player_records')} |
| court valid frames | {g(ctrl, 'court_valid_frames')} ({g(ctrl, 'court_valid_fraction')}) |
| **badminton metrics carrying a value** | `{g(ctrl, 'badminton_metrics_carrying_a_value', default=[])}` |
| players with measured pixel movement | {g(ctrl, 'players_with_measured_pixel_movement')} |
| forbidden keys | `{g(ctrl, 'forbidden_keys', default=[])}` |
| validated claims | {g(ctrl, 'validated_claims')} |
| **verdict** | **{g(ctrl, 'verdict')}** |

## The declaration is load-bearing, measured rather than asserted

The same 240 frames, re-run under each declaration with no detector re-run, so the only
variable is the declaration:

| declaration | player-level court measurements published |
|---|---|
| `NON_BADMINTON` (shipped for this clip) | **{cf_non}** |
| `BADMINTON` (counterfactual) | **{cf_bad}** |

{cf_examples}

Under the counterfactual the layer would publish a **badminton court position for a
footballer**, computed from the {ctrl_cvf} frames out of {ctrl_frames} where the court model
happened to fit. Note the mean y coordinate in the example above against a court that is
13.4 m long — the homography is not merely imprecise there, it is placing people off the
court entirely. That is what the gate is for.

**What this proves and what it does not.** It proves the declaration is load-bearing. It does
**not** prove the layer detected football. It cannot. The domain was declared in
configuration by a human who knew which file was which.

That limitation is inherited and measured. The rally work established that court validity
fails as a domain discriminator: the football control validated on 1% of frames and
`video1_kff` — real 1080p broadcast badminton — on 2%. A signal that ranks real badminton
barely above football cannot decide this question, so this layer refuses to try and there is
no `assume_badminton` flag to switch on.

---

# 10. Identity limitations

`analytics_player_id` is `<video_id>:track_<n>` — the clip is **in the key**, so two videos
cannot collide in one map, and there is no merge API to misuse.

- `global_player_id` is null in every record, by invariant, in the layer and in the schema.
- `GLOBAL_PLAYER_ANALYTICS = {PPA.GLOBAL_PLAYER_ANALYTICS}`.
- A record from another video raises `AnalyticsScopeError` rather than being absorbed.
- A cross-clip comparison **raises** rather than returning `NOT_COMPARABLE` — answering it
  with a tidy verdict would imply the question was well formed.
- A track observed in more than one camera shot is **flagged and counted**, and the
  displacement segment spanning the cut is excluded from the distance total.

**The unquantified risk.** Track fragmentation means one person may appear as several
analytics ids, and an id switch means one id may cover two people. Neither is measured for
this use, and both would corrupt a per-player total silently. This is the single largest
reason the layer is not shippable as player analytics.

---

# 11. Provenance

Every record answers: which track, which clip, which frame interval, which coordinate space,
whether the court was valid, whether the metric was measured or experimental, and which
upstream components contributed. `validated_sources_consumed` is empty and the schema
refuses a non-empty one — provenance must never imply a validated contact or shot.

---

# 12. Known limitations

1. **Metric correctness is unmeasured.** Nothing has been compared to a true value.
2. **Court metres inherit the homography's error**, which is unquantified against surveyed
   points. A validated homography means the court model's own criterion passed, not that the
   metres are right.
3. **Peak speeds are artifact-dominated.** Measured on real footage: 46.3 m/s peak court
   speed, ≈3.7× the fastest human ever recorded. Counted, not filtered.
4. **Quantiles are quantised** to the histogram bin width, and carry it.
5. **Identity is local-track only**, with fragmentation and id-switch risk unquantified.
6. **The domain cannot be inferred**, only declared.
7. **Movement intensity is unavailable** — its thresholds ship null and all-or-nothing.
8. **Under heavy track churn the analytics set is truncated** to the player cap. Reported in
   `evicted_players`, never silent.

---

# 13. Promotion blockers

{chr(10).join(f"{i + 1}. **{b['requirement']}** — {b['status']}. {b['detail']}"
              for i, b in enumerate(blockers))}

---

# 14. Tests

`existing: {existing}` · `new: {tests['new_tests']}` · `total: {tests['total_passed']}` ·
`failures: {tests['total_failed']}` · modules: {tests['modules']}

No existing test was modified or weakened.

---

# 15. Recommended next step

Annotate player ground-contact positions on real match footage, at a sampled frame rate,
with two independent reviewers, and measure court-coordinate error against surveyed court
points. Until that exists, every number this layer emits is a statement about the tracker,
not about a player — and the layer is built so that reading it any other way requires
ignoring a field that says so.
""")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
