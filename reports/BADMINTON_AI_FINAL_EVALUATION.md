# Badminton AI: final evaluation

For the project owner and the engineering lead. Date: 2026-11-12. Commit `d516b481` plus
uncommitted changes (nothing was committed or pushed).

This report says what the platform has been shown to do, on what evidence, and what stands
between it and a real deployment. The detail is in the component reports listed in §6.

## 1. Executive summary

**The pipeline works end to end, but almost none of it is validated on real badminton.**

- **What works:**
  - a video goes in, and records, annotated video, 25 dashboard pages and coach answers come out;
  - the stages hand each other the right data;
  - failures are counted, never hidden.
- **Why it is not validated:** no eligible real footage exists. There are no first-party
  recordings, no consent records, and every labelled video set is broadcast-derived or
  research-only. Only one real dataset could be used: a CC BY pose keypoint set (evaluation only).
- **What was measured on real data:**
  - **pose:** ViTPose AP 0.645, PCK@0.10 0.855, with wrists weakest at 0.74–0.78;
  - **person detection:** recall 0.914 on annotated persons.
- **Everything else is NOT_EVALUATED or SYNTHETIC_ONLY:** racket, shuttle, court, tracking,
  contact, stroke, rally, scoreboard, movement and the coach.

**The synthetic and code-level work found and fixed four defects:**

| Defect | Problem |
| --- | --- |
| D1 | a court homography published without being validated |
| D2 | a scoreboard reader that confidently misread a shifted board |
| D3 | unescaped user text in the coach chat |
| D4 | a wrong registry entry |

**It also confirmed open problems that matter more than any accuracy number:**

| Problem | Effect |
| --- | --- |
| Hitter side attribution | collapses to 0.61 after a missed contact |
| Distance and speed | inflate by 56–303% under realistic position jitter |
| Rallies | three pages give three different rally counts |
| Doubles partners | swap slots after an occlusion |
| Throughput | about 9 minutes of processing per minute of video |

**Commercial release stays BLOCKED, and nothing here changes that.** Release state stays
INTEGRATED_DISABLED, and 0 of 7 core models are approved.

## 2. Master scorecard

**Abbreviations in this table:**

| Abbreviation | Meaning |
| --- | --- |
| SYNTH | SYNTHETIC_ONLY |
| NE | NOT_EVALUATED_NO_ELIGIBLE_DATA |
| NI | NOT_IMPLEMENTED |

| Feature | Implementation | Tested | Accuracy measured | Result | Remaining issue |
| --- | --- | --- | --- | --- | --- |
| Person detection | RF-DETR Medium (PENDING_EVIDENCE) | yes | **real, eligible**: recall 0.914; precision not measurable | PARTIAL | precision, crowded/occluded/doubles frames need exhaustively labelled cleared footage |
| Racket detection | RF-DETR Medium | runs end to end | no | NE | no eligible labelled frames |
| Shuttle detection | RF-DETR Medium, tiled (68% of runtime) | runs end to end | no | NE | no eligible labelled frames; temporal filter off |
| Pose estimation | ViTPose-B | yes | **real, eligible**: AP 0.645, PCK@0.10 0.855 | PARTIAL | no approved target; wrists weakest; 13.5% mirrored GT; no temporal data |
| Court detection | ResNet-18 keypoints (REPLACEMENT_REQUIRED) | yes | synthetic: 4.2 cm on rendered courts; invariant 0 violations | SYNTH | D1 fixed; partially hidden court still marked valid (O5); no real venues |
| Player tracking | ByteTrack + filter + canonical slots | yes (12 scenarios) | synthetic: IDF1 0.99 clean, 0.74 doubles overlap | SYNTH | partner swaps (O2); umpire kept as player at tracker level (O3); no real GT |
| Contact detection | offline TCN (REPLACEMENT_REQUIRED) | yes | synthetic: P 0.99, R 0.60, side 0.76 | SYNTH | side attribution after misses (O1); first ~15 frames undetectable |
| Stroke classification | offline TCN, 12 BFMD classes (REPLACEMENT_REQUIRED) | structure only | no | NE | no eligible labels; no causal model; no doubles/player attribution |
| Rally segmentation | pipeline layer + TCN-contact segmenter | yes | synthetic: F1 1.0 (tIoU 0.91); shot counts all low | SYNTH | three pages disagree (O18); winner NI |
| Scoreboard OCR | template reader, manual calibration | yes (8 conditions) | synthetic: 0 wrong reads after D2 | SYNTH | localisation NI; no real boards |
| Movement analytics | PlayerPerformanceAnalytics per slot | yes | synthetic: exact on clean paths | SYNTH | jitter inflates distance 56–303% (O4); no real reference |
| AI Coach | deterministic facts + Qwen2.5-1.5B rewrite | yes (24 answers, real model) | synthetic: 0 unsupported numbers of 318 | SYNTH | model text never shown (15 of 15 rewrites rejected); 4 of 8 brief questions unrecognised; two numberings (O15) |
| Dashboard | 25 views | yes (50 renders) | synthetic: 0 exceptions; values match | SYNTH | rally contradiction (O18); 54 files render unescaped HTML (O10) |
| End-to-end pipeline | analyse_video configuration | yes (8 checks) | contracts only | SYNTH | never run on real eligible footage |
| Performance | RTX 3060 | yes (6 configurations) | measured: 3.3–3.4 fps, RTF 0.11 | SYNTH (content) | ~9 min per minute of video; target pending owner |
| Security | review + 3 regression tests | yes | — | PARTIAL | D3 fixed; HTML injection elsewhere, shared upload staging file, no authentication (open) |

**Why there is no PASS:** a result can be PASS only on eligible real data against an
owner-approved target. No such target exists (`evaluation/config/acceptance_thresholds.yaml`), and
the framework refuses PASS otherwise.

## 3. Status

| Status | Value | Why |
| --- | --- | --- |
| REPOSITORY_AUDIT_COMPLETE | YES | `FULL_PIPELINE_ARCHITECTURE_AUDIT.md`, `MODEL_EXECUTION_DEPENDENCY_GRAPH.md` |
| MODEL_BENCHMARK_FRAMEWORK_COMPLETE | YES | `evaluation/`: metrics with known-answer tests, append-only records, schema, runners |
| MODEL_EVALUATION_COMPLETE | PARTIAL | pose and person on real data; racket, shuttle, stroke NE; court and contact synthetic |
| TRACKING_EVALUATION_COMPLETE | PARTIAL | 12 synthetic scenarios; no real identity ground truth |
| SINGLES_VALIDATION_COMPLETE | PARTIAL | synthetic only |
| DOUBLES_VALIDATION_COMPLETE | PARTIAL | synthetic only; rendered doubles video produced no confirmed tracks |
| SHUTTLE_EVALUATION_COMPLETE | BLOCKED | no eligible shuttle labels |
| STROKE_EVALUATION_COMPLETE | BLOCKED | no eligible stroke labels |
| COURT_EVALUATION_COMPLETE | PARTIAL | synthetic only |
| RALLY_EVALUATION_COMPLETE | PARTIAL | synthetic only |
| SCOREBOARD_EVALUATION_COMPLETE | PARTIAL | synthetic only; localisation not implemented |
| MOVEMENT_EVALUATION_COMPLETE | PARTIAL | synthetic only |
| AI_COACH_EVALUATION_COMPLETE | PARTIAL | real model, synthetic analysis |
| END_TO_END_VALIDATION_COMPLETE | PARTIAL | generated video only |
| PERFORMANCE_VALIDATION_COMPLETE | YES | measured on the actual hardware (generated content) |
| SECURITY_REVIEW_COMPLETE | YES | `SECURITY_AND_RELIABILITY_REPORT.md` |
| DEFECT_REMEDIATION_COMPLETE | PARTIAL | 4 fixed; 19 tracked, blocked by pinned files, user changes, owner decisions or data |
| REGRESSION_PASS | YES | VALID_PASS: 97/97 modules, 3,664 passed, 4 failed (the 4 baseline failures), 0 new |
| COMMERCIAL_RELEASE_BLOCKED | YES | NOT_CLEARED; 0 of 7 core models approved; release state INTEGRATED_DISABLED unchanged |

The audit being complete does not make the product production-ready. It is not.

## 4. What must happen before a real production deployment

1. **Eligible real footage and ground truth (owner).** Without it, no accuracy claim can be made
   for any model but pose.
   - First-party recordings, with consent records from every visible player.
   - Two-annotator labels to `evaluation/datasets/ground_truth_schema.json`.
   - Minimum sizes are in `acceptance_thresholds.yaml`, for example ≥ 20 singles and ≥ 20 doubles
     rallies with identity boxes, ≥ 5,000 shuttle frames, ≥ 500 contacts, and ≥ 50 strokes per
     class.
2. **Approved targets (owner).** Every accuracy target is TARGET_PENDING_OWNER_APPROVAL.
3. **Fix the open P1s.**
   - O1 (side attribution): needs real contacts.
   - O18: one rally source for every page.
4. **Movement:** a validated smoother before any distance or speed is shown as a measurement (O4).
5. **Security before any shared deployment.**
   - Escape display names in the label sources.
   - Unique upload staging files.
   - Authentication.
   - The Docker image binds 0.0.0.0.
6. **Throughput (owner decision):** decide whether ~9 minutes per minute of video is acceptable.
   If not, the shuttle stage is the place to start.
7. **Licences, consent and replacements:** everything in `reports/RELEASE_READINESS_REPORT.md` §F
   still applies.

## 5. Regression

**VALID_PASS**, run `fullval_RUN_20261112T112815` (detail in `FULL_REGRESSION_REPORT.md`).

| | Baseline | This run |
| --- | --- | --- |
| Modules | 92 | 97 (5 added this round) |
| Passed | 3,632 | 3,664 (+32, the new tests) |
| Failed | 4 | the same 4 |

- The regression ran once, without interruption, and every module completed.
- The restricted-video guard refused 0 access attempts across 153 processes.
- Outside the runner, the coach dashboard suite passes 74 of 76. Its 2 failures (`test_16`,
  `test_61`) also fail with the original files, so this round did not cause them.
- CI was not run.

## 6. Component reports

| Report | Covers |
| --- | --- |
| `FULL_PIPELINE_ARCHITECTURE_AUDIT.md` | architecture, entry points, stages |
| `MODEL_EXECUTION_DEPENDENCY_GRAPH.md` | the 15 roles, Mermaid diagram |
| `MODEL_EVALUATION_REPORT.md` | pose, person, racket, shuttle, conditional roles |
| `PLAYER_TRACKING_EVALUATION.md` | singles and doubles tracking |
| `SHUTTLE_TRAJECTORY_EVALUATION.md` | shuttle, contact and attribution |
| `STROKE_CLASSIFICATION_EVALUATION.md` | stroke model |
| `COURT_GEOMETRY_EVALUATION.md` | court model and homography |
| `RALLY_SEGMENTATION_EVALUATION.md` | rallies and match events |
| `SCOREBOARD_OCR_EVALUATION.md` | scoreboard reader |
| `MOVEMENT_ANALYTICS_EVALUATION.md` | movement and court analytics |
| `END_TO_END_PIPELINE_EVALUATION.md` | integration matrix |
| `DASHBOARD_VALIDATION_REPORT.md` | the 25 views |
| `AI_COACH_EVALUATION.md` | the coach |
| `PERFORMANCE_BENCHMARK_REPORT.md` | throughput and resources |
| `SECURITY_AND_RELIABILITY_REPORT.md` | security and reliability |
| `DEFECT_REMEDIATION_REPORT.md` | fixed and open defects |
| `FULL_REGRESSION_REPORT.md` | the full regression run |
| `BADMINTON_AI_ROLLBACK.md` | how to undo this round |

**Machine-readable results:** `evaluation/results/*.json`. Every entry links to its benchmark id,
dataset id, model hash and configuration hash.
