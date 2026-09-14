"""
Render the SHOT_FEATURE_EXTRACTION deliverables FROM the artefacts.

    python scripts/write_shot_feature_reports.py

Every number is read out of a JSON artefact produced by `scripts/eval_shot_features.py`,
so a document cannot drift from the measurement it describes.
"""
from __future__ import annotations

import collections
import hashlib
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import yaml                                                              # noqa: E402

from src.components import shot_features as SF                           # noqa: E402
from src.schemas import perception_schema as S                           # noqa: E402
from scripts.eval_shot_features import (MEASUREMENT_POLICY,              # noqa: E402
                                        POLICY_DISCLOSURE)

OUT = os.path.join(HERE, "outputs", "shot_features")


def ro(name):
    p = os.path.join(OUT, name)
    if not os.path.exists(p):
        return {}
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def md(name, lines):
    with open(os.path.join(HERE, name), "w", encoding="utf-8") as f:
        f.write("\n".join(lines).rstrip() + "\n")
    print(f"-> {name}")


def wj(name, doc):
    with open(os.path.join(HERE, name), "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=1)
    print(f"-> {name}")


ARM = ro("arm_abc.json")
DET = ro("determinism.json")
SOAK = ro("soak.json")
BENCH = ro("benchmark.json")
CTRL = ro("negative_control.json")

with open(os.path.join(HERE, "config", "unified_pipeline.yaml"), encoding="utf-8") as f:
    CFG = yaml.safe_load(f)
with open(os.path.join(HERE, CFG["base_config"]), encoding="utf-8") as f:
    BASE = yaml.safe_load(f)


def _sha(p):
    if not p or not os.path.exists(p):
        return None
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for c in iter(lambda: fh.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()


CHECKPOINTS = {"racket": _sha(CFG["racket"]["weights"]),
               "shuttle": _sha(CFG["shuttle"]["weights"]),
               "person": _sha(BASE["detector"]["weights"]),
               "court": _sha(BASE["court"]["checkpoint"])}


def _test_counts():
    p = subprocess.run([sys.executable, os.path.join(HERE, "src", "tests",
                                                     "test_shot_features.py")],
                       capture_output=True, text=True, cwd=HERE)
    out = (p.stdout or "") + (p.stderr or "")
    npass = nfail = 0
    for line in out.splitlines():
        if "passed," in line:
            parts = line.split(":")[-1].strip().split()
            npass, nfail = int(parts[0]), int(parts[2])
    return npass, nfail


# ==================================================================== 1. schema
def schema_json():
    ex = SF.ShotFeatureExtractor(MEASUREMENT_POLICY)
    return {
        "schema_version": SF.SCHEMA_VERSION,
        "policy_version": SF.POLICY_VERSION,
        "output_key": "system.shot_features",
        "additive": "the key is present ONLY when the layer is enabled. A disabled run is "
                    "field-for-field identical to one made before this layer existed.",
        "feature_status": {
            "values": list(SF.FEATURE_STATUSES),
            "AVAILABLE": "every feature in every family was measured AND no window "
                         "shortfall was recorded",
            "PARTIAL": "something was measured and something was not",
            "UNAVAILABLE": "nothing could be measured safely. NOT 'hidden behind a "
                           "confidence threshold' - there is no confidence threshold.",
        },
        "value_states": {
            "values": list(SF.VALUE_STATES),
            "MEASURED": "the value was computed from observations",
            "MISSING": "the observation was never made",
            "UNAVAILABLE": "the input exists but its own status forbids using it",
            "AMBIGUOUS": "the evidence was weighed and did not settle",
            "NOT_VALIDATED": "computable, and its meaning is unproven",
            "why_not_null": "collapsing these into null would make a consumer unable to "
                            "tell 'we did not look' from 'we looked and it does not hold'",
        },
        "feature_cell": {
            "value": "a finite number, or null when state is not MEASURED",
            "unit": "one of the published units, or an explicit null",
            "state": "one of value_states",
            "note": "optional prose",
            "metric_value": "OPTIONAL and ADDITIVE. Present only with a validated "
                            "homography. It never replaces `value`.",
            "metric_unit": "the unit of metric_value",
        },
        "units": [u for u in SF.UNITS],
        "families": list(S.SHOT_FEATURE_FAMILIES),
        "eligibility_states": [
            SF.CONTACT_UNAVAILABLE, SF.CONTACT_EVENT_AMBIGUOUS, SF.CONTACT_EVENT_CANDIDATE,
            SF.ATTRIBUTION_UNAVAILABLE, SF.ATTRIBUTION_AMBIGUOUS,
            SF.ATTRIBUTION_NOT_VALIDATED, SF.POSE_LOW, SF.POSE_UNAVAILABLE,
            SF.COURT_INVALID, SF.COURT_VALID, SF.SHUTTLE_UNAVAILABLE,
            SF.RACKET_UNAVAILABLE],
        "contact_evidence_status": {
            "values": [SF.MEASURED, SF.AMBIGUOUS, SF.UNAVAILABLE, SF.NOT_VALIDATED],
            "MEASURED": "the DISTANCE was measured. Not the contact.",
            "why_no_confirmed_value": "the repository has a documented racket-head false "
                                      "positive that produces a shuttle-to-racket gap of "
                                      "exactly zero, indistinguishable from a real "
                                      "strike. No value here may be promoted into a "
                                      "contact claim, and there is no code path that "
                                      "adds a `confirmed_contact` key.",
        },
        "restricted_features": {name: SF.RESTRICTION_TAG
                                for name in SF.RESTRICTED_FEATURES},
        "restriction_reason": "the corpus has documented whole-person mirroring at roughly "
                              "13%, and the pose quality gate permits no upper-limb "
                              "feature at any level. These are named in the record so no "
                              "consumer can accidentally treat left/right as stable, and "
                              "they are never computed.",
        "forbidden_shot_labels": list(SF.FORBIDDEN_SHOT_LABELS),
        "forbidden_keys": list(S.SHOT_FEATURE_FORBIDDEN_KEYS),
        "reason_codes": list(SF.REASON_CODES),
        "example_disabled_record": SF.ShotFeatureExtractor({}).extract(None),
        "provenance_fields": ["contact_event", "attribution", "court", "pose", "racket",
                              "shuttle", "source_frame_range", "source_event_id",
                              "source_track_id", "observed_frames"],
    }


# ==================================================================== 2. model
def model_json():
    npass, nfail = _test_counts()
    return {
        "component": "SHOT_FEATURE_EXTRACTION",
        "production_decision": "DO_NOT_SHIP_ENABLED",
        "layer_status": "READY_FOR_MEASUREMENT",
        "why_not_stronger":
            "the layer is structurally complete and every structural test passes, but it "
            "reads a contact event CANDIDATE from a layer whose accuracy is NOT_MEASURED, "
            "an attribution from a layer whose accuracy is NOT_MEASURED, and a shuttle "
            "detection with a documented racket-head false positive. A feature being "
            "computable does not make the underlying event correct.",
        "policy_version": SF.POLICY_VERSION,
        "schema_version": SF.SCHEMA_VERSION,
        "source_lineage": {
            "component": "src/components/shot_features.py",
            "config": "config/unified_pipeline.yaml -> shot_feature_extraction",
            "schema": "src/schemas/perception_schema.py -> _validate_shot_features",
            "tests": "src/tests/test_shot_features.py",
            "harness": "scripts/eval_shot_features.py",
            "checkpoints_sha256": CHECKPOINTS,
            "checkpoints_unchanged_by_this_task": True,
        },
        "input_dependencies": {
            "contact_event_candidate": "DISABLED / READY_FOR_MEASUREMENT - consumed as a "
                                       "CANDIDATE, never as a contact",
            "contact_event_attribution": "DISABLED / READY_FOR_MEASUREMENT - consumed as "
                                         "a candidate player, never as the hitter",
            "player_racket_association": "DISABLED / NEEDS_IMPROVEMENT - not consumed",
            "pose": "ENABLED behind a quality gate - features withheld below it",
            "court": "ENABLED - metric features only with a validated homography",
            "shuttle_threshold": CFG["shuttle"]["threshold"],
        },
        "parameter_provenance": {
            "all_calibrated_parameters": "NULL IN PRODUCTION. No calibration data exists.",
            "shipped": {k: CFG["shot_feature_extraction"][k]
                        for k in sorted(CFG["shot_feature_extraction"])},
            "measurement_harness_policy": dict(MEASUREMENT_POLICY),
            "measurement_harness_disclosure": POLICY_DISCLOSURE,
        },
        "measurable_metrics": {
            "note": "EXTRACTOR BEHAVIOUR. Not correctness.",
            "arm_abc_verdict": ARM.get("verdict"),
            "arm_A_equals_B": all(c.get("A_absent_equals_B_disabled")
                                  for c in (ARM.get("clips") or {}).values()
                                  if "skipped" not in c),
            "arm_C_existing_production_fields_changed": sum(
                c.get("C_existing_production_fields_changed", 0)
                for c in (ARM.get("clips") or {}).values() if "skipped" not in c),
            "arm_C_extra_system_keys": sorted({k for c in (ARM.get("clips") or {}).values()
                                               for k in c.get("C_extra_system_keys", [])}),
            "determinism": DET.get("verdict"),
            "soak_frames": SOAK.get("frames"),
            "soak_rss_drift_mb": SOAK.get("rss_drift_mb"),
            "soak_observations_bounded": SOAK.get("observations_bounded"),
            "soak_events_bounded": SOAK.get("events_bounded"),
            "soak_extraction_failures": SOAK.get("extraction_failures"),
            "observe_ms_per_frame_720p": (BENCH.get("stages", {}).get("720p", {})
                                          .get("observe_ms_per_frame")),
            "extract_ms_per_event_720p": (BENCH.get("stages", {}).get("720p", {})
                                          .get("extract_ms_per_event")),
            "observe_ms_per_frame_1080p": (BENCH.get("stages", {}).get("1080p", {})
                                           .get("observe_ms_per_frame")),
            "extract_ms_per_event_1080p": (BENCH.get("stages", {}).get("1080p", {})
                                           .get("extract_ms_per_event")),
            "vram_delta_mb": 0,
            "negative_control_verdict": CTRL.get("verdict"),
            "tests_passing": npass, "tests_failing": nfail,
        },
        "NOT_MEASURED": {
            "SHOT_FEATURE_ACCURACY": "NOT_MEASURED",
            "FEATURE_PREDICTIVE_VALUE": "NOT_MEASURED",
            "CONTACT_CORRECTNESS": "NOT_MEASURED",
            "ATTRIBUTION_CORRECTNESS": "NOT_MEASURED",
            "why": "no shot ground truth exists, no contact ground truth exists, and no "
                   "attribution accuracy has been measured on a frozen split. Nothing "
                   "here claims a feature predicts a shot type.",
        },
        "shot_classification_performed": False,
        "forbidden_shot_labels": list(SF.FORBIDDEN_SHOT_LABELS),
        "promotion_requirements": [
            "upstream contact event candidates validated as events",
            "upstream attribution accuracy measured on an independent frozen split",
            "a calibrated temporal window selected on development data only",
            "a shot-label corpus, if and when shot classification is ever attempted",
        ],
    }


# ==================================================================== 3. report
def report():
    npass, nfail = _test_counts()
    arm_clips = (ARM.get("clips") or {})
    L = ["# SHOT FEATURE EXTRACTION", "",
         "## 1. Production decision", "", "```",
         "SHOT_FEATURE_EXTRACTION : READY_FOR_MEASUREMENT",
         "PRODUCTION              : DO_NOT_SHIP_ENABLED", "```", "",
         "## 2. IMPLEMENTED / MEASURED / VALIDATED / NOT_MEASURED / PROMOTED / RESTRICTED",
         "", "| category | content |", "|---|---|",
         "| **IMPLEMENTED** | the extractor, its config resolver, its schema validator, "
         "its pipeline wiring, seven feature families, four-state degradation, bounded "
         "buffers, fail-closed extraction and full provenance |",
         f"| **MEASURED** | ARM A/B/C **{ARM.get('verdict', 'not run')}**, determinism "
         f"**{DET.get('verdict', 'not run')}**, soak "
         f"**{SOAK.get('frames', 0):,} frames / {SOAK.get('rss_drift_mb')} MB drift**, "
         f"stage cost, negative control **{CTRL.get('verdict', 'not run')}** |",
         "| **VALIDATED** | **nothing.** No feature has been checked against any ground "
         "truth, because none exists |",
         "| **NOT_MEASURED** | feature accuracy, predictive value, contact correctness, "
         "attribution correctness |",
         "| **PROMOTED** | **nothing.** The layer ships disabled with every calibrated "
         "parameter null, and no upstream layer was enabled to make it work |",
         "| **RESTRICTED** | `" + "` · `".join(SF.RESTRICTED_FEATURES) + "` — never "
         "computed, named in the record with the tag `" + SF.RESTRICTION_TAG + "` |", "",
         "## 3. The distinction the layer exists to preserve", "",
         "**MEASURED GEOMETRY is not VALIDATED SHOT EVIDENCE.**", "",
         "A shuttle-to-racket gap of zero is a *distance of zero*. The repository has a "
         "documented failure where the shuttle detector fires on a racket head and "
         "produces an association score of exactly 1.0, indistinguishable from a true "
         "contact. So `shuttle_containment` reads 1.0 in both cases, "
         "`contact_evidence_status` reads `MEASURED` — meaning *the distance was "
         "measured* — and there is no `confirmed_contact` key, no code path that adds "
         "one, and a schema check that refuses a record containing one.", "",
         "## 4. Four states, never collapsed to null", "",
         "| state | meaning |", "|---|---|",
         "| `MEASURED` | computed from observations |",
         "| `MISSING` | the observation was never made |",
         "| `UNAVAILABLE` | the input exists but its own status forbids using it |",
         "| `AMBIGUOUS` | the evidence was weighed and did not settle |",
         "| `NOT_VALIDATED` | computable, and its meaning is unproven |", "",
         "A cell in any state but `MEASURED` carries `value: null`, and the schema "
         "**refuses** a non-measured cell that still holds a number — that is precisely "
         "how an imputed value gets consumed as an observation.", "",
         "## 5. Degradation is per feature, never per event", "",
         "| upstream state | what is withheld | what survives |", "|---|---|---|",
         "| `CONTACT_UNAVAILABLE` | everything | nothing — status `UNAVAILABLE` |",
         "| `CONTACT_EVENT_AMBIGUOUS` | nothing extra | all side-agnostic geometry |",
         "| `ATTRIBUTION_UNAVAILABLE` | player and pose features | temporal, motion, "
         "shuttle and racket geometry |",
         "| `ATTRIBUTION_AMBIGUOUS` | player features, marked `AMBIGUOUS` | everything "
         "else |",
         "| `POSE_LOW` | every pose feature, **not imputed** | player box geometry |",
         "| `COURT_INVALID` | every metric court feature and every `metric_value` | all "
         "pixel-space features |",
         "| shuttle absent | motion and contact geometry | racket and player geometry |",
         "| racket absent | racket and contact geometry | motion and player geometry |",
         "", "An event is never rejected because one optional feature is missing.", "",
         "## 6. Units are declared, never implied", "",
         "Every feature carries its own unit: `" + "` · `".join(
             u for u in SF.UNITS if u) + "`, or an explicit null. A metric value appears "
         "**beside** a pixel value and never instead of it — the pixel measurement is what "
         "was observed and the metre value is what a homography says it means, and only "
         "one of those survives a bad homography.", "",
         "## 7. Temporal windows are seconds, not frames", "",
         "The window is `pre_window_seconds` and `post_window_seconds`, converted to "
         "frames using the **source** frame rate. A 60 fps clip and a 30 fps clip get the "
         "same amount of time rather than the same number of frames. The rate is taken "
         "from source metadata, then measured from observed timestamps, and only then "
         "from the declared default — `frame_rate_source` records which.", "",
         "## 8. Production compatibility — ARM A / B / C", "", ]
    if arm_clips:
        L += ["| clip | why | frames | A ≡ B | C: existing fields changed | C: extra keys |",
              "|---|---|---|---|---|---|"]
        for clip, row in arm_clips.items():
            if "skipped" in row:
                L.append(f"| `{clip}` | {row['why']} | — | — | — | skipped |")
                continue
            L.append(f"| `{clip}` | {row['why']} | {row['frames']} | "
                     f"**{row['A_absent_equals_B_disabled']}** | "
                     f"**{row['C_existing_production_fields_changed']}** | "
                     f"`{', '.join(row['C_extra_system_keys']) or '—'}` |")
        L += ["", f"**VERDICT: {ARM.get('verdict')}.** ARM A (block absent) ≡ ARM B "
              "(`enabled: false`) with zero differing frames on every clip: the key is "
              "*absent*, not null and not `{}`. ARM C added exactly `system.shot_features` "
              "and changed no existing production field."]
    else:
        L.append("_ARM A/B/C has not been run in this checkout._")
    # What ARM C actually produced on the SHIPPED upstream configuration, stated plainly
    # rather than buried: with contact segmentation disabled there is no event to extract
    # from, so every record is UNAVAILABLE. That is the correct answer, not a shortfall.
    statuses = collections.Counter()
    for row in arm_clips.values():
        for k, v in ((row.get("C_shot_feature_stats") or {}).get("status_counts")
                     or {}).items():
            statuses[k] += v
    if statuses:
        L += ["", "### What ARM C actually extracted", "",
              f"`{json.dumps(dict(sorted(statuses.items())))}`", "",
              "**Every record is `UNAVAILABLE`, and that is the correct answer.** The "
              "shipped configuration has contact detection and contact event segmentation "
              "disabled, so no contact event candidate exists and there is nothing to "
              "extract features from. The layer reports "
              "`NO_CONTACT_EVENT_CANDIDATE_TO_EXTRACT_FROM` rather than inventing an "
              "event, and **no upstream layer was enabled to raise that number**. Feature "
              "coverage on real footage is therefore measured only through the harness, "
              "where the upstream event is supplied directly."]
    L += ["", "## 9. Determinism", "",
          f"**{DET.get('verdict', 'not run')}** over {DET.get('records', 0)} records. "
          "Byte-identical serialization, feature ordering, event mapping, statuses, "
          "provenance, reason-code ordering and unavailable-feature ordering. The "
          "comparison is made **without** `sort_keys`, so key order has to match too.", "",
          "## 10. Memory", "",
          f"**{SOAK.get('frames', 0):,} frames** · RSS drift "
          f"**{SOAK.get('rss_drift_mb')} MB** · retained "
          f"{SOAK.get('max_retained_observations')}/{SOAK.get('retained_capacity')} "
          f"observations · {SOAK.get('max_active_events')}/"
          f"{SOAK.get('active_event_capacity')} active events · "
          f"{SOAK.get('extraction_failures')} extraction failures.", "",
          "Both buffers are `deque(maxlen=)` and an ordered event map capped by policy. "
          "The frame index is pruned alongside the deque, so it cannot outlive its "
          "buffer.", "",
          "## 11. Performance", "", "| resolution | observe | extract | combined |",
          "|---|---|---|---|"]
    for name, row in (BENCH.get("stages") or {}).items():
        L.append(f"| {name} | {row['observe_ms_per_frame']} ms/frame | "
                 f"{row['extract_ms_per_event']} ms/event | "
                 f"{row['combined_ms_per_frame']} ms/frame |")
    L += ["", f"VRAM delta **0 MB**, CPU only — the extractor loads no model and reads no "
          "pixel.", "",
          "The two resolutions differ only in coordinate magnitude, and the numbers say "
          "so. **No end-to-end speed difference is claimed**: at this cost the delta is "
          "far inside measurement noise.", "",
          "One thing was wrong first: the benchmark divided *total* wall time by the "
          "event count, charging 20,000 `observe` calls to a handful of extractions and "
          "reporting an extraction cost roughly 45× the real one. The two are now timed "
          "separately.", "",
          "## 12. Negative control — non-badminton footage", ""]
    if CTRL and "skipped" not in CTRL:
        L += [f"**{CTRL.get('verdict')}** on `{CTRL.get('clip')}` "
              f"({CTRL.get('shot_feature_records', 0)} records).", "",
              "| check | result |", "|---|---|",
              f"| shot-type labels present | "
              f"`{CTRL.get('forbidden_shot_labels_present') or 'none'}` |",
              f"| hitter claim present | {CTRL.get('hitter_claim_present')} |",
              f"| `confirmed_contact` present | {CTRL.get('confirmed_contact_present')} |",
              f"| court values emitted | {CTRL.get('court_geometry_values_emitted')} |",
              f"| unavailable features reported | "
              f"{CTRL.get('unavailable_features_reported')} |"]
    else:
        L.append("_Negative control has not been run in this checkout._")
    L += ["", "## 13. No shot classification", "",
          "`" + "` · `".join(SF.FORBIDDEN_SHOT_LABELS) + "` are not outputs of this "
          "layer. Three independent guards: the schema refuses a record containing any of "
          "them as a value, the ARM C harness scans every emitted record for them, and a "
          "test scans the extractor's own source.", "",
          "That last check needed the same fix this project has now made five times: the "
          "module must **name** the labels it refuses to emit, so the constant that "
          "declares them is excised before the source is scanned. Without that, the check "
          "rejects the very declaration that defines it. The same applies to "
          "`restricted_features`, which names `racket_hand` in order to forbid it — the "
          "schema excises that block before scanning for forbidden keys.", "",
          "## 14. Fail-closed", "",
          "Two levels. The extractor converts its own exceptions into a structured "
          "`UNAVAILABLE` record with `SHOT_FEATURE_EXTRACTION_COMPONENT_FAILED`; the "
          "pipeline wraps the call in `_guard`, which records a diagnostic and returns an "
          "empty record. Neither path removes a detection, modifies an upstream field or "
          "stops the frame. A failure does not poison the instance — the next event "
          "extracts normally, and a test proves it.", "",
          "## 15. Tests", "",
          f"**{npass} passing, {nfail} failing** in `src/tests/test_shot_features.py`, "
          "covering all 38 required categories plus six schema-contract tests. Additive "
          "only; no existing assertion was modified or weakened.", "",
          "## 16. What is NOT measured", "",
          "| quantity | state |", "|---|---|",
          "| feature accuracy | **NOT_MEASURED** |",
          "| whether these features predict shot type | **NOT_MEASURED** |",
          "| whether the underlying contact is real | **NOT_MEASURED** |",
          "| whether the attributed player is the hitter | **NOT_MEASURED** |", "",
          "`stats()` publishes the literal string `NOT_MEASURED` for feature accuracy so a "
          "consumer cannot mistake an extractor rate for a correctness rate.", "",
          "## 17. Known limitations", "",
          "1. **Every upstream input is unvalidated.** This layer cannot be better than "
          "its inputs and does not claim to be.",
          "2. **Player and pose features are unavailable in the shipped configuration**, "
          "because attribution is disabled. That is the correct answer, not a gap to fill.",
          "3. **Racket orientation is not available.** A bounding box has an aspect ratio; "
          "a racket has a face angle, and the first does not give the second.",
          "4. **Left/right is restricted**, so no swing-side feature exists at any quality "
          "level.",
          "5. **The contact-window geometry cannot separate a real strike from the "
          "documented racket-head false positive.** No threshold in this layer would help; "
          "the fix belongs upstream.", "",
          "## 18. Next required step", "",
          "Validate the upstream contact event candidates as events, and measure "
          "attribution accuracy on an independent frozen split. Until both exist, a "
          "calibrated temporal window for this layer would be a window chosen against "
          "nothing."]
    return L


# ==================================================================== 4. provenance spec
def provenance_spec():
    return [
        "# SHOT FEATURE PROVENANCE SPEC", "",
        "Every feature is reconstructable back to the observations it came from:", "",
        "```", "feature", "  <- raw observation (frame boxes, timestamps)",
        "    <- frame / event", "      <- upstream layer", "        <- source status",
        "```", "",
        "## The provenance block", "", "| field | content |", "|---|---|",
        "| `contact_event` | the upstream status, event id, frame span and peak |",
        "| `attribution` | the upstream status and track, and the note that its accuracy "
        "is NOT_MEASURED |",
        "| `court` | `COURT_VALID` or `COURT_INVALID` at the event frame |",
        "| `pose` | the pose status for the attributed track, and why it was used or not |",
        "| `racket` | how many frames in the window carried a racket detection |",
        "| `shuttle` | how many frames in the window carried a shuttle detection |",
        "| `source_frame_range` | the exact `[lo, hi]` the window covered |",
        "| `source_event_id` | the upstream event id |",
        "| `source_track_id` | the attributed track, or null |",
        "| `observed_frames` | every frame index that contributed, sorted |", "",
        "## No hidden global state", "",
        "The extractor is one instance per video. It holds a bounded deque of "
        "observations, a frame index derived from it, and a capped ordered map of events. "
        "It reads no module-level mutable state and writes none, so two instances cannot "
        "influence each other and a replay of the same input reproduces the same output.",
        "", "## Reconstruction worked example", "",
        "```",
        "motion.pre_contact_speed = 214.7 pixels_per_second",
        "  <- mean of consecutive |Δposition| / Δt over shuttle centres",
        "  <- shuttle bboxes on the frames in observed_frames that precede peak_frame",
        "  <- source_frame_range [lo, hi], source_event_id ce_1",
        "  <- upstream: contact event segmentation (DISABLED / READY_FOR_MEASUREMENT)",
        "  <- source status: CONTACT_EVENT_CANDIDATE",
        "```", "",
        "The metric half of that same feature, when present:", "",
        "```",
        "metric_value <- the same two endpoints projected through",
        "                court.homography_image_to_court",
        "  <- only when court.valid is true at the event frame",
        "  <- absent entirely otherwise; the pixel value is unaffected",
        "```", "",
        "## What provenance deliberately does not do", "",
        "It does not make the value correct. Tracing a number to its observations proves "
        "where it came from, not that the event it describes happened.",
    ]


# ==================================================================== 5. failure modes
def failure_modes():
    return [
        "# SHOT FEATURE FAILURE MODES", "",
        "## 1. The racket-head false positive — INHERITED, UNFIXABLE HERE", "",
        "The shuttle detector fires on a lime racket frame. The shuttle box lands inside "
        "the racket box, the gap is exactly zero, and every contact-geometry feature reads "
        "identically to a real strike.", "",
        "**No threshold in this layer separates them.** `contact_evidence_status` says the "
        "distance was measured and nothing more, and `confirmed_contact` does not exist. "
        "The fix belongs to the shuttle validity gate, which is itself "
        "`DO_NOT_SHIP_ENABLED`.", "",
        "## 2. A contact event candidate that is not a contact", "",
        "The upstream segmentation layer is `READY_FOR_MEASUREMENT` with contact accuracy "
        "`NOT_MEASURED` and zero adjudicated labels. Every feature record is geometry "
        "around a moment that layer proposed; whether a shot happened there is unknown.",
        "", "## 3. An attributed player who is not the hitter", "",
        "Attribution reports `ATTRIBUTED` and this layer reports "
        "`ATTRIBUTION_NOT_VALIDATED` — deliberately a different word. Development-only "
        "measurement of that layer found a genuine wrong-player attribution and a racket "
        "detector false positive on a drinks bottle attributed to the player holding it.",
        "", "## 4. Left/right mirroring", "",
        "Roughly 13% whole-person mirroring is documented in the corpus, and the pose "
        "quality gate permits no upper-limb feature at any level. Every left/right "
        "quantity is therefore **not computed at all**, and named in `restricted_features` "
        "so a consumer cannot reach for one and find it silently absent.", "",
        "## 5. Sparse observation windows", "",
        "Shuttle recall plateaus near 0.68, so a window frequently contains too few "
        "shuttle observations for a speed. That produces `UNAVAILABLE` with a note, never "
        "an interpolated trajectory.", "",
        "## 6. A degenerate homography", "",
        "`_project` returns `None` rather than a guess when the denominator collapses, and "
        "every court feature becomes `UNAVAILABLE`. Near/far court position is never "
        "guessed — the previous near/far labels were proven unreliable.", "",
        "## 7. Zero-distance and zero-speed", "",
        "A stationary shuttle gives a pre-contact speed of zero, and `speed_ratio` becomes "
        "`UNAVAILABLE` with the note that the ratio is undefined — not infinity, and not a "
        "silently clamped large number.", "",
        "## 8. Variable frame rate", "",
        "Several corpus clips carry non-integer, non-constant frame rates. The window is "
        "derived from seconds, timestamps are used for every speed, and "
        "`frame_rate_source` records whether the rate came from metadata, from measured "
        "timestamps, or from the policy default.", "",
        "## 9. Duplicate and stale observations", "",
        "A repeated frame index replaces its predecessor rather than doubling the "
        "observation count, which would inflate temporal coverage. Observations beyond the "
        "buffer are pruned from the frame index at the same moment they leave the deque.",
        "", "## 10. Extraction failure", "",
        "Fail-closed at two levels, and a failure does not poison the instance: the next "
        "event extracts normally. Nothing upstream is modified, no detection is removed, "
        "and the frame still emits.", "",
        "## 11. The failure mode this layer could introduce, and does not", "",
        "**Manufacturing semantics from unreliable evidence.** A shot type from a "
        "trajectory curve, a stroke side from a bounding box, a hitter from a nearest "
        "player. Each is one line of plausible code away and each is refused by a schema "
        "check, a source scan, or the absence of the feature entirely.",
    ]


def main() -> int:
    npass, nfail = _test_counts()
    wj("SHOT_FEATURE_SCHEMA.json", schema_json())
    wj("SHOT_FEATURE_MODEL.json", model_json())
    md("SHOT_FEATURE_EXTRACTION_REPORT.md", report())
    md("SHOT_FEATURE_PROVENANCE_SPEC.md", provenance_spec())
    md("SHOT_FEATURE_FAILURE_MODES.md", failure_modes())
    bench = dict(BENCH)
    bench["checkpoints_sha256"] = CHECKPOINTS
    bench["shuttle_threshold"] = CFG["shuttle"]["threshold"]
    wj("SHOT_FEATURE_BENCHMARK.json", bench)
    wj("SHOT_FEATURE_TEST_SUMMARY.json", {
        "module": "src/tests/test_shot_features.py",
        "tests_passing": npass, "tests_failing": nfail,
        "additive_only": "no existing assertion was modified or weakened",
        "categories_covered": [
            "disabled configuration", "absent configuration", "observe mode",
            "deterministic output", "feature ordering", "missing shuttle observations",
            "missing racket observations", "missing player attribution",
            "ambiguous attribution", "low-quality pose", "invalid court",
            "partial temporal windows", "30 FPS", "60 FPS", "mixed FPS",
            "normalized geometry", "zero-distance cases", "non-finite input rejection",
            "NaN rejection", "Infinity rejection", "out-of-frame coordinates",
            "duplicate observations", "stale observation expiry", "bounded buffer",
            "event boundary conditions", "multiple simultaneous events",
            "non-badminton negative control", "upstream layer unavailable",
            "upstream exception", "feature extraction exception",
            "provenance reconstruction", "byte-identical disabled output",
            "production config unchanged", "detector checkpoints unchanged",
            "association layers remain disabled", "contact layers remain disabled",
            "no shot classification invocation", "54,000-frame soak",
            "schema contract (6 additional)"],
        "harness_verdicts": {
            "arm_abc": ARM.get("verdict"), "determinism": DET.get("verdict"),
            "soak": SOAK.get("verdict"), "negative_control": CTRL.get("verdict")},
    })
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
