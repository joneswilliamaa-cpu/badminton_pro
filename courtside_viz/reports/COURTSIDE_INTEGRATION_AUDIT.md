# COURTSIDE integration: audit, compatibility and architecture

**Version:** 1 (2026-10-28).

**Source inspected:** `jayclim/BadmintonAI`, commit `5c356f05cde0ed90c75316c133e0aba495e5232b` (2026-09-25), shallow-cloned into a scratch folder and read only. None of its code was run. Its 472 broadcast media files (441 clips cut from BWF matches, plus frames) were deleted unopened, together with the clone's git store, because this project treats BWF footage as licence-blocked.

## 0. Answer in brief

- **Most of COURTSIDE overlaps this project, and does it differently.**
  - Its orchestration is a chain of command-line stages joined by DuckDB. This project already runs every model in one chunked pass (`src/unified_pipeline.UnifiedPerceptionPipeline`), and that file is pinned by the stroke pipeline fingerprint.
  - Its player detection, pose and tracking come from Ultralytics YOLO11-Pose with ByteTrack (AGPL-3.0). This project uses RF-DETR, ViTPose and its own tracker. **Note: the pose model here is ViTPose (`usyd-community/vitpose-base-simple`), not RTMPose as the brief assumed.**
  - Its hit detection is a heuristic second contact detector. Its hitter attribution always picks the nearest wrist, with no abstention.
  - **None of these is adopted.** Each would duplicate inference or weaken a rule.
- **What is genuinely new, and adopted, is the visualization.** COURTSIDE draws four things this project's renderer does not:
  - pose skeletons;
  - a fading shuttle trail;
  - a top-down mini-court inset with live player positions;
  - a marker at each hit with its call.

  These drawing ideas are ported (MIT, with attribution) into a new, isolated package, `courtside_viz/`. It is fed only by this project's own records and events, through an explicit adapter.
- **COURTSIDE's court lesson is the important one for Phase 6.** COURTSIDE never auto-detects the court per frame: each match's four corners are clicked once and stored. This project takes the first frame flagged valid, and on `upload_0fa84e5a3b` that court fails the project's own check (FLIPPED, MIRRORED). The two projects also use **opposite y-axes**: COURTSIDE puts y = 0 at the near baseline, this project at the far baseline. Mixing them without a tested converter would flip every position.

## 1. Component compatibility

| COURTSIDE component | existing project equivalent | reuse strategy | status |
|---|---|---|---|
| `pipeline.py`, CLI stages joined by DuckDB | `src/unified_pipeline.UnifiedPerceptionPipeline` (pinned) plus `contact_stroke_service.analyse` (pinned) | **not reused.** Called unchanged, once each, by `courtside_viz/orchestrator.py` | INCOMPATIBLE (storage model) / DUPLICATE |
| `detect.py`: YOLO11-Pose, ByteTrack, foot point to homography | `PersonComponent` (RF-DETR), `PoseEstimator` (ViTPose), `PlayerTrackerComponent`, `court_position` in records | **not reused.** The ankle-midpoint foot point already exists (`court_frame.pose_feet_image`) | REPLACED BY OURS (AGPL avoided) |
| `doubles/track.py`: top 2 per half, stable slots | `player_tracker` plus the persistent identity layer (`contact_identity_service`) | not reused. Tracker ids stay transient here; identity is a separate, confirmed layer | INCOMPATIBLE (uses Ultralytics) |
| `shuttle.py`: TrackNetV3 (vendored, MIT) | RF-DETR shuttle detector plus `shuttle_temporal_filter` | not reused. Adding a second shuttle model needs a separate proposal; no shuttle-detection gap was measured that requires one | NOT ADOPTED |
| `hits.py`: kink / reversal / wrist-speed hit detection | `src/contact/detect.ContactDetector` (trained, frozen) | not reused. It would be a second contact detector | DUPLICATE |
| `hits.attribute_hits`: nearest wrist, always assigns | `court_frame.associate_hitter` (refuses when ambiguous) plus identity (stays unattributed) | **rejected.** It guesses where this project must abstain | VIOLATES POLICY |
| `contact.py`: contact height from the hitter as a ruler | none | not adopted. It adds a new measured quantity with no validation here | OUT OF SCOPE |
| `court.py`, `calibrate_court.py`: four clicked corners, near-origin frame | `court_frame_for` (first frame flagged valid), `court_policy.check_quad`, far-origin frame | **concept adopted**: an explicit, tested frame converter, and a court gate before any position is drawn. The calibration concept is recommended to the owner (section 5) | ADAPTED |
| `segment.py`: rally segmentation | `src/rally/segmenter.py` (protected) | not reused | DUPLICATE |
| `shotclass.py`, `bst_eval.py`: BST plus geometry shot classes | `src/stroke/stroke_inference.StrokeClassifier` (served) | not reused. The existing classifier stays the baseline (brief, Phase 6) | NOT ADOPTED |
| `render_overlay.py`: boxes, skeleton, foot dot, mini-court, shuttle trail, hit flash, label | `src/components/renderer.draw` (boxes, rackets, shuttle box, court text) plus `event_overlay_service` (contact/stroke badge) | **ported, drawing only**: skeleton, shuttle trail, mini-court inset, hit marker. Boxes stay with `renderer.draw`. The DuckDB reads and the video decoding are not ported | ADAPTED |
| `viz.py`: mini-court lines, `to_px`, `mpl_court` | `ui/badminton_court.py` (Plotly), `charts/court_heatmap.py` | **ported**: the line set and the pixel mapping, re-parameterised to this project's court constants and frame | ADAPTED |
| `doubles/movement.py`: per-slot heatmaps | `charts/court_heatmap.py`, `coach_dashboard.heatmap` | not reused | DUPLICATE |
| `doubles/render.py`: four-player annotated rally | the same port as `render_overlay` | the skeleton and court-line ideas are shared. Four-player labels need hit attribution, which is disabled | PARTIAL |
| web film room: 2D replay from tracks | none | **concept adopted**: a court-space replay frame drawn from records alone, with no video decoded, so restricted videos never need to be opened | ADAPTED |
| `web/` (Next.js, TypeScript) | Streamlit dashboards | **not reused.** A second front-end framework is unnecessary | INCOMPATIBLE FRAMEWORK |
| `app.py` (Streamlit lab) | the project's Streamlit dashboards | layout ideas only. The new viewer is a small separate Streamlit app (`courtside_viz/app.py`) | ADAPTED |
| `commentary.py` (LLM match report) | `streamlit_app/services/ai_coach` | not reused | DUPLICATE |
| `scoreboard.py`, `score_seq.py` (score OCR) | none | not requested; it reads broadcast scoreboards | OUT OF SCOPE |
| DuckDB storage | stored analysis JSON/JSONL and per-service caches | not reused | INCOMPATIBLE |

## 2. Licences and dependencies

| item | licence | decision |
|---|---|---|
| COURTSIDE's own code | MIT, © 2026 Jayden Lim | Drawing logic ported with modification. The MIT notice is reproduced in `courtside_viz/LICENSE_COURTSIDE.txt`, and each ported function names its origin |
| Ultralytics YOLO11-Pose, and the ByteTrack bundled with it | **AGPL-3.0**, including the network-use clause | **not used, not imported, not installed.** Replaced by this project's RF-DETR, ViTPose and tracker. A test checks that no `ultralytics` import exists |
| TrackNetV3 (MIT), BST (MIT), vendored in COURTSIDE's `third_party/` | MIT | not used; the folder is not in the repository |
| YOLO / TrackNetV3 / BST weights | separate from code, downloaded at run time | **none downloaded or copied** |
| `web/public/clips/*.mp4` and frames: BWF broadcast footage | broadcaster's rights; this project treats BWF as licence-blocked | **deleted unopened** from the scratch clone; nothing copied |
| `web/public/data/*.json`: derived from broadcasts and ShuttleSet | mixed | not copied |
| new Python dependencies | — | **none.** OpenCV, NumPy and Streamlit are already in `.venv313` |

## 3. Architecture (what was built)

```
permitted video ──(project rights gate, use "product")──► UnifiedPerceptionPipeline   (existing, unchanged, once)
                                                                │ perception records (project schema)
                                                                ▼
                                    contact_stroke_service.analyse  (existing, unchanged; models loaded once)
                                    contact_identity_service.apply  (existing, unchanged)
                                    stroke_report_diagnostics.diagnose (two-player round; court check, per-contact outcome)
                                                                │ events + trace + court state
                                                                ▼
                     courtside_viz.adapter   ── explicit field mapping; missing = UNAVAILABLE / ABSTAINED
                     courtside_viz.court     ── project frame → mini-court; refuses a court that fails check_quad
                                                                ▼
                     courtside_viz.render    ── existing renderer.draw (boxes) + ported skeleton, trail,
                                                mini-court inset, hit marker with the outcome
                                                                ▼
                     annotated frames (permitted video only)  ·  court-space replay (records only)  ·  viewer app
```

**The interfaces the brief lists already exist here, so none was duplicated:**
- `PersonComponent` (player detector) and `PoseEstimator`;
- `PlayerTrackerComponent`;
- `ShuttleComponent` with `ShuttleTemporalFilter`, and `RacketComponent`;
- `CourtComponent` and `court_frame_for` (court estimator);
- `ContactDetector`;
- `associate_hitter` plus the identity layer (hitter attributor);
- `StrokeClassifier`;
- `renderer.draw` (visualization renderer).

The orchestrator calls them through their existing entry points. Its two pipeline stages (perception, analysis) are injectable callables, so a test can count calls and prove there is no duplicate inference.

**Files built:**

| file | role |
|---|---|
| `courtside_viz/court.py` | The frame converter `project_to_courtside` (y' = 13.40 − y) and its inverse. The per-frame court state comes from `court_policy.quad_from_homography` and `check_quad`. A player position is returned only on a sound court, and is marked off-court beyond a 2 m margin. The mini-court is ported from COURTSIDE `viz.py`: the line set, `to_px`, far baseline at the top. |
| `courtside_viz/adapter.py` | Maps project records and events to the view model. Players are shown by tracker id (`T<id>`) with their keypoints. A court position is kept only on a sound court. The shuttle is image-space only. A stroke label and score appear only for `PREDICTED`. A hitter appears only when one was resolved, otherwise `UNATTRIBUTED`. |
| `courtside_viz/render.py` | Draws the ported skeleton (COCO-17, confidence floor 0.3), the 12-frame fading trail (no gap filled), the contact ring with its call, and the mini-court inset. Boxes are still drawn by `src/components/renderer.draw`. Also holds the court-space replay, and `render_video`, which reads frames through the project's `VideoReader`. |
| `courtside_viz/orchestrator.py` | The gated path: rights gate (records first, use `product`), then the byte check, then perception once, analysis once, diagnostics, view and render. |
| `courtside_viz/demo.py` | The synthetic world. It has a gate-cleared synthetic video, schema-valid records and a labelled stub contact detector. |
| `courtside_viz/app.py` | The viewer (Streamlit, port 8537). It shows the synthetic demo and stored analyses, in court space only. |
| `courtside_viz/LICENSE_COURTSIDE.txt`, `README.md` | The MIT notice, and how to run and read the view. |
| `courtside_viz/tests/test_courtside_viz.py`, `courtside_viz/tests/mutation_check.py` | 17 tests and 21 mutants (section 7). |
| `four_player_annotation/demo.py` (edited) | One new keyword, `deployment_consented` (default `False`), so the synthetic world can clear `product` for its own video. Under the default it writes the same records as before. |

**The stroke-report changes this path relies on** (`stroke_report_diagnostics.py`, `match_report_service.py`, `views/reports.py`) are described in `reports/STROKE_TWO_PLAYER_ROOT_CAUSE.md`.

## 4. Phase 6: the court and attribution failures (`upload_0fa84e5a3b`)

These were investigated in the two-player round; see `reports/STROKE_TWO_PLAYER_ROOT_CAUSE.md`.
- **The cause is the court.** Production uses the first frame flagged court-valid (frame 988), and that court fails `check_quad` (FLIPPED, MIRRORED). Every player lands on one half, so the hitter rule refuses all 27 contacts: 16 find no candidate on the side, 11 find two on the same side.
- **The classifier is not the cause.** On the same video, with only sound courts allowed (in memory), it runs on all 34 detected contacts.
- **The new visualization refuses to plot positions** on any frame whose court fails the check. It shows "court failed check" instead, so the defect is visible rather than silently drawn as a flipped court.

## 5. Remaining blockers and owner decisions

1. **Court selection on the default route** needs one of two owner decisions:
   - enable the existing `shot_consensus` court policy (this changes rollout flags);
   - approve a `check_quad` gate inside the pinned `court_frame_for` (re-freezing two manifests).

   COURTSIDE's alternative, a **human-confirmed court quad per video**, fits this project's annotation tools and would remove the dependence on per-frame detection. It needs a design and an owner decision.
2. The served stroke classifier is BFMD-trained (licence unresolved), and its 12 classes include ones outside the requested list.
3. Four-player hit attribution and classification stay disabled.

## 6. Next four-player phase (recommendation)

- **Fix the court first**, by consensus or calibration. Every doubles stage depends on it.
- **Reuse COURTSIDE's doubles ideas that need no model:** formation (front/back versus side-by-side), rotations and court control from tracks. All of them must run over **this project's** persistent identity layer, never over tracker ids.
- **Keep hit attribution abstaining among four players.** Supervision remains the bottleneck (no cleared doubles footage with confirmed hitters).

## 7. Tests

Every run was made under the restricted-video guard (deny mode).

**`courtside_viz/tests/test_courtside_viz.py`: 17 tests, all passing.**

| test | what it pins |
|---|---|
| 01–02 | the two court frames are one reflection apart, and positions keep their side and their left/right |
| 03 | a flipped or mirrored court places nobody |
| 04 | the adapter maps the project schema and invents nothing |
| 05 | a label is shown only when the classifier named one. Labels and scores injected on non-predictions upstream are dropped |
| 06 | every layer draws what the records hold, and nothing else |
| 07 | the court replay needs no video |
| 08 | an uncleared video is refused before a byte is read |
| 09 | cleared records do not clear other bytes |
| 10 | end to end on a cleared synthetic video, each stage runs once |
| 11 | the default perception is the project pipeline, called once |
| 12 | the analysis models load once per process |
| 13 | licence isolation (no `ultralytics` import), and no frozen file touched |
| 14 | the viewer app renders the synthetic demo |
| 15 | the skeleton draws existing keypoints above the confidence floor only |
| 16 | the trail is chronological and fading, and never fills a gap |
| 17 | the replay marks only an attributed contact on the court |

**`courtside_viz/tests/mutation_check.py`: 21 of 21 mutants killed.**
- Each mutant plants one defect in a copy of the package, then runs the tests against that copy.
- Examples of planted defects:
  - the gate verdict ignored;
  - other bytes accepted;
  - perception run twice;
  - the frame conversion not reflected;
  - an unsound court still placing players;
  - a label shown without a prediction;
  - the shuttle given a court position;
  - the trail fabricating a missing detection;
  - the replay showing an older contact over a newer one;
  - the replay opening the video.
- No mutant made a restricted-video attempt, and nothing was left behind.

**These tests are not in the project runner, by design.** Test 13 forbids any mention of the package under `scripts/`. Listing it in the runner would need an exception, so it is run on its own, like `four_player_annotation`.

## 8. Real-model smoke run (synthetic video only)

**Setup:**
- The run was offline, under the guard (deny mode), with weights-only loading forced (`TORCH_FORCE_WEIGHTS_ONLY_LOAD=1`).
- The input was the demo's synthetic video: 96 frames, 640 × 360.
- The project gate cleared it for `product` from its records. No other video was opened.
- Duration 49 s. 0 restricted-video attempts.

**Part A: the whole path with the real models.**
- The gate passed, and the bytes matched the cleared sha256.
- The pipeline was built once and run once (96 records). The analysis models loaded once.
- **Players: 0 detected on every frame.** The real person detector does not see the drawn synthetic figures, so there were no poses and no skeletons.
- **Shuttle:** found on 16 frames. That produced 193 trail points across the 96 rendered frames.
- **Court:** 93 frames had no court and 3 failed the check. No frame was sound, so the mini-court placed nobody and said why.
- **Contacts: 0,** so the stroke model status is `NOT_INVOKED`.
- **Output:** 96 annotated frames, a mini-court inset on each, and 4 replay images. No component failures.

**Part B: the served stroke model on two synthetic contacts.**
- The stub contact detector fixed two contacts on synthetic records that have a sound court. The contact and stroke service ran with the real served checkpoint.
- The model was called twice. Both contacts were `PREDICTED` "Serve (undifferentiated)", with scores 0.69 and 0.76 (uncalibrated).
- The contact ring was drawn on 14 frames, because each call stays on screen for several frames.
- **The replay placed no court marker.** Part B ran the service without the identity layer, so the contacts carry a side-based player label but no tracklet. The replay wrote "position unavailable" instead of guessing.

**This is not an accuracy result.** The contacts are invented, and there is no ground truth.

**Checkpoint loads:**
- six `torch.load` calls, all weights-only under the forced setting;
- the contact and stroke loaders pass `weights_only=False`, and the environment setting overrides it (`torch/serialization.py`).

## 9. Final regression and state

- The final guarded regression is `stroke2pcourt_RUN_20261028T192024`: `VALID_PASS`, 74 of 74 modules, 3,280 passed and 4 failed (the same 4 as the unchanged-code baseline), 0 new failures, and 0 restricted-video attempts in 115 guarded processes. The full comparison is in `reports/STROKE_TWO_PLAYER_ROOT_CAUSE.md`, section 4.
- **Protected files:** 59 protected files were compared before and after the change (`scripts/dashboard_wiring_protection.py`), and none changed. The live stroke-pipeline fingerprint is identical, both frozen manifests verify, and the authorised-change file `views/contact_stroke.py` is unchanged.
- **Flags:** Three states hold:
  - `LEGACY_ALL_OFF`: 7 rollout flags, none on;
  - `INTEGRATED_DISABLED`: the release gate on the final record;
  - `TRAINING_BLOCKED`: the four-player training check.

  The readiness snapshots taken before and after (`scripts/stroke_readiness_baseline.py`) show no change in flags, configuration, contracts, acceptance criteria or fingerprints.
- **Rights gate:** No rights, consent, approval or governance record changed (readiness snapshot), and no authorization record was created. The audit-anchor folder outside the repository does not exist.

**Guard findings outside the runner.** The original code produces both of these identically:
- `four_player_annotation/tests/test_hitter_ground_truth.py` test 07 fails under the guard: a subprocess call naming `synthetic_demo.mp4` is refused.
- `src/tests/test_match_format.py` passes, but one of its opens under `outputs/annotated` is refused.

`four_player_annotation` test 15 has failed since 2026-10-22, for a reason unrelated to this round.

## 10. Rollback

The rollback folder is `outputs/stroke_classification/rollback/stroke2p_courtside_20261028/`. It covers both this package and the two-player report round. See `ROLLBACK.md` there.
