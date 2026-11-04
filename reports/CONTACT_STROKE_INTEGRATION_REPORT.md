# Contact and stroke: integration report

**For:** engineers and the project owner. This is the final report of the contact-and-stroke increment.

**Production behaviour is unchanged.**

- Coaches see exactly the contact, stroke and rally output they saw before. The parity check is in §4.
- Nothing new is enabled.
- Hybrid identity is untouched, nothing was committed or deployed, and no production configuration was modified.

## 1. What changed

**New files only.** No existing contract, model, threshold or production configuration changed.

| file | purpose |
|---|---|
| `src/contact_events/__init__.py` | the package (experimental; production does not import it) |
| `src/contact_events/gt_schema.py` | `contact_ground_truth/1` plus validation; refused model-made sources |
| `src/contact_events/gt_adapters.py` | read-only adapters: BFMD singles and doubles, High Serve marks, external validation, contact GT corpus |
| `src/contact_events/candidates.py` | `contact_candidate_event/1`: the served detector wrapped unchanged, with evidence, missing evidence and CONFIRMED / UNRESOLVED / REJECTED |
| `src/contact_events/evaluation.py` | event-level scoring: tolerance in ms, Wilson and Garwood intervals, false contacts by type, strata |
| `src/contact_events/rally_adapter.py` | explicit adapter to `src.rally.segmenter`, provenance preserved, disabled by default |
| `src/contact_events/stroke_gate.py` | 9-class integrity, the 6-class experiment, prohibited mappings, split isolation, the stroke gate |
| `config/contact_candidates.experimental.json` | `enabled: false`, `mode: experimental`; read by no production code |
| `scripts/contact_gt_audit.py` | Phase 2 audit, including the frame-alignment check |
| `scripts/contact_candidate_eval.py` | plan → perceive → clock → freeze → dev → final (once) |
| `scripts/contact_rally_integration.py` | DEV-only rally integration observation |
| `scripts/stroke_recognition_gate.py` | Phase 5 gate |
| `scripts/contact_stroke_baseline.py` | production parity: file hashes, `analyse()` digests, and candidate-layer equivalence |
| `scripts/contact_stroke_tests.py` | before/after test runner with a write-once baseline |
| `tests/test_contact_stroke_increment.py` | 29 tests |
| `reports/CONTACT_STROKE_IMPLEMENTATION_AUDIT.md`, `CONTACT_GROUND_TRUTH_READINESS.md`, `CONTACT_DETECTION_EVALUATION.md`, `STROKE_RECOGNITION_EVALUATION.md`, this report | deliverables |

**Two earlier changes are still present and are not part of this round:**

- `tests/test_serve_annotation_gate.py`, the registry-isolation fix from the hybrid-identity release round;
- the hybrid-identity files.

## 2. Rally integration (Phase 6)

**The adapter.** `rally_adapter.to_rally_contacts`:

- validates every candidate (schema, frame, and that its timestamp agrees with frame / fps);
- filters by policy: CONFIRMED_ONLY by default, or PRODUCTION_EQUIVALENT;
- orders events by frame;
- merges duplicates inside 0.2 s, keeping the higher detector probability and reporting both ids;
- hands the segmenter exactly the dicts it reads today, with `player_id` None, because a local track is not a player.

`rally_adapter.segment` joins provenance back onto every rally contact:

- candidate id, status and reasons;
- `validated: false`;
- the timestamp;
- the uncalibrated probability;
- the local track;
- missing evidence;
- versions.

It also lists the candidates the policy excluded inside each rally, and the contacts that fell outside every rally.

**The runtime state is verified, not assumed:**

- the shipped config returns `DISABLED` (test 17);
- no production entry point imports the package (test 25);
- `config/unified_pipeline.yaml` keeps every rally and contact layer off (test 26);
- the dashboard's own rally path (`contact_stroke_service._rally_block`) is unchanged (§4).

**Tested:**

- ordering, deduplication, refusal of bad records (tests 18–19);
- a run through the real segmenter with the calibrated BFMD policy, including a run with no events at all (test 20).

**Observed on the 5 DEV doubles rallies** (`outputs/contact_stroke/rally_integration_dev.json`; adapter enabled in memory only):

- each annotated rally produced exactly one predicted rally under both policies;
- every adapted contact carries provenance, and excluded candidates are reported on the rally they fall in;
- start error ranged from −0.83 s to +1.1 s;
- **end error was +1.0 s on 4 of the 5 rallies and +0.97 s on the fifth.** That is an artefact, not a measurement: the calibrated policy needs 1.0 s without a shuttle plus 0.4 s of confirmation to end a rally, and the perceived spans extend only 1.0 s past the annotated end. Rally end accuracy is therefore NOT_MEASURED here.

## 3. Contact and stroke outcomes (details in the two evaluation reports)

**Contact (FINAL_TEST, read once, research-only, single-annotator labels).** The served detector:

| set | precision [95 %] | recall [95 %] | false contacts / min | serve recall |
|---|---|---|---|---|
| doubles, 30 rallies | 0.731 [0.669, 0.786] | 0.558 [0.500, 0.615] | 14.8 | 0.433 |
| High Serves, 156 | 0.00 (0/5), before the serve only | 0.077 [0.045, 0.130] | 2.7, before the serve | 0.077 |

- **Timing on matched contacts:** a median of 1 frame.
- **The candidate layer's CONFIRMED arm:**
  - doubles: equal to production;
  - High Serves: 0 false contacts before the serve, but recall 0.038.
- **No acceptance criterion is met.** The detector is EXPERIMENTAL and not validated.

**Stroke: BLOCKED, by the gate's own computation.** No classifier was trained or evaluated. The four blockers:

- the labels are single-annotator;
- the labels are research-only;
- the precision lower bound is below the bar;
- the recall lower bound is below the bar.

## 4. Production behaviour: verified unchanged

**`python scripts/contact_stroke_baseline.py verify`**, against the baseline recorded before any change:

- **Files:** 0 of 25 production files changed. That covers the pipeline config, `contact_stroke_service.py`, `shot_event_service.py`, the 7-class annotation service, the dashboard view, `src/contact/*`, `src/stroke/{feature_builder,model,stroke_inference}.py`, `shot_features.py`, `contact_detection.py`, both rally segmenters, the served checkpoints and the event-threshold sidecar. The High Serve store is also hashed, and it too is unchanged.
- **Output:** `contact_stroke_service.analyse()` gives an **identical digest** on 3 stored analyses (2 distinct videos; `upload_84103b506e` and `upload_0e46ae10d1` are the same video). That covers the contact, stroke, rally and unified event output, timestamps excluded.
- **Candidate layer:** its production arm reproduces production's contact frames **exactly** on all 3 (8 / 7 / 7 events).

**Also unchanged:**

- **Hybrid identity:** the 10 identity config files match their recorded hashes, and `player_identity.mode` is `legacy`.
- **The pipeline YAML:** every contact, shot and rally layer is still `enabled: false`.
- **Git:** HEAD is `bb4363a`; nothing committed or deployed.

## 4b. Tests: before and after

**`python scripts/contact_stroke_tests.py baseline` and then `run`:**

- **Scope:** 47 existing contact, rally, shot-feature, stroke, serve and annotation modules, plus the new one.
- **Results:** `outputs/contact_stroke/regression_baseline.json` and `test_results.json`.

| | result |
|---|---|
| new module `tests/test_contact_stroke_increment.py` | **29 / 29** |
| existing modules, after | **2,740 passed, 4 failed**, across 47 modules |
| new failures vs the baseline | **0** (compared test by test; a rising unnamed failure count would also count) |

**The 4 failures are identical before and after.** Each is attributed to something older than this work (`CONTACT_STROKE_IMPLEMENTATION_AUDIT.md` §7):

- `test_stroke_inference`: the online checkpoint's `pre_frames` is 30 vs 15;
- `test_stroke_model_training`: test 11, a stale manifest;
- `test_rally_segmentation`: test 48 flags 5 Fine-Badminton Zenodo CSVs;
- `test_bfmd_contact_recall`: test 24 finds `outputs/analysis` sessions from 2026-09-17 to 10-06.

**Runner notes:**

- `test_contact_association` and `test_contact_detection_learned` are pytest-style and were run under pytest (36 / 36 each).
- `test_bfmd_contact_recall` takes about 78 minutes per run.

## 5. Commands run

```
python scripts/contact_stroke_tests.py baseline          # before any change (write-once)
python scripts/contact_stroke_baseline.py record         # production parity baseline (write-once)
python scripts/contact_candidate_eval.py plan            # seeded sample + splits + leakage (write-once)
python scripts/contact_candidate_eval.py perceive        # 35 doubles rally spans, live perception
python scripts/contact_gt_audit.py                       # Phase 2 audit + frame alignment
python scripts/contact_candidate_eval.py dev             # harness debugging, DEV only
python scripts/contact_candidate_eval.py clock           # per-event frame-clock check (write-once)
python scripts/contact_candidate_eval.py freeze          # protocol (write-once)
python scripts/contact_candidate_eval.py final           # FINAL_TEST, once
python scripts/contact_rally_integration.py              # DEV only, adapter enabled in memory
python scripts/stroke_recognition_gate.py
python scripts/contact_stroke_baseline.py verify
python tests/test_contact_stroke_increment.py
python scripts/contact_stroke_tests.py run               # after: new module + every baseline module
```

## 6. Unresolved

1. **The dashboard serves a contact detector that does not meet its quoted quality on new footage.**
   - Measured here on doubles: recall 0.56, precision 0.73, 14.8 false contacts per minute. Its model card quotes 0.931 recall and 0.948 precision on BFMD.
   - It also misses about 92 % of High Serves.
   - The display text already says the figures do not describe the uploaded video. Whether to keep showing these contacts is an **owner decision**, and it is not changed here.
2. **Human High Serve marks vs the detector: a +8 to +10-frame cluster.** Detector lateness and a labelling-convention difference cannot be told apart without a second annotator.
3. **Variable-frame-rate footage (5 videos, 50 marks, of which 22 mismatched; corrected 2026-10-10 from "2 videos"): exact frame comparison is impossible** until those videos are decoded by presentation timestamp (`VIDEO_TIMESTAMP_VALIDATION.md`).
4. **Labels:** none is independently reviewed; all footage is research-only; the contact GT corpus has 0 settled labels.
5. **The rally end boundary is not measurable** on the perceived spans (§2).
6. **Two version strings exist for the 9-class taxonomy** (`stroke-9-class-v1` and `production_9_class_v1`).
