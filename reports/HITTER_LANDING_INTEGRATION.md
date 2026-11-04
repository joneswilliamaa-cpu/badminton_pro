# Side-first hitter attribution, landing estimation, and the COURTSIDE classifier

**Report version:** 1 (2026-10-28).

> **Superseded in part (2026-11-01, `reports/HITTER_LANDING_STAGE2.md`):**
> - The attribution rule is now `side_first_hitter_attribution/2`. The side is decided only when the shuttle's path AND the detector agree. /1's DETECTOR_ONLY fallback (section 3, step 1) was removed, so a serve with no shuttle seen before it is now UNKNOWN.
> - Landings are `shuttle_landing_estimate/2`, reported to 0.01 m with the uncertainty rounded up. /1 reported to the millimetre.
> - The regression and the counts below are this report's own round.

**Source compared:** COURTSIDE, `jayclim/BadmintonAI` at commit `5c356f05`. That is still upstream's HEAD; its code is MIT.

**Inputs used:**
- Every run below used synthetic data only: generated records, and the one video the project's rights gate clears, which is the synthetic demo.
- No real video, stored analysis or dataset was opened, decoded or hashed.
- No model was trained, fine-tuned or downloaded.

## 0. Answer in brief

| component | status | where |
|---|---|---|
| Hitter attribution | **Built, tested, integrated, OFF.** A new side-first rule. It abstains with a reason whenever the evidence is insufficient. | `src/contact_events/hitter_attribution.py` |
| Landing position | **Built, tested, integrated, OFF.** A landing in court metres with an uncertainty, or an abstention with a reason. | `src/contact_events/landing_estimate.py` |
| Integration point | `trajectory_layers.attach()`, behind its own switch (no file, so off). It adds keys to the project's own analysis result and changes no existing key. Its caller is the gated product path of the COURTSIDE-style viewer. | `src/contact_events/trajectory_layers.py`, `courtside_viz/orchestrator.py` |
| Coach dashboard | **Not wired. This is an owner decision.** Wiring needs two production-reachability allow-lists extended, and this brief forbids adding exception lists. The exact patch is ready (section 8). | `outputs/trajectory_layers/dashboard_wiring_proposal.patch` |
| COURTSIDE classifier, singles | **BLOCKED.** No fitted model exists to reuse. Using it means training, the BST weights' terms are unknown, and its training footage is licence-blocked. | section 5 |
| COURTSIDE classifier, doubles | **Not supported.** Even COURTSIDE uses its singles model unvalidated on doubles. | section 5 |
| Court correction (consensus) | **Diagnosed on synthetic data, not enabled.** The consensus court fixes both failure modes there. The real video's 34 contacts remain unvalidated. | section 6 |

**Accuracy on real footage is NOT_MEASURED for both layers.** The project's rights gate clears no real video for `evaluation`. Every number below comes from synthetic scenes with known answers.

## 1. What was inspected

**This project:**
- **Integration and rollback records:**
  - the two reports of the previous round (`reports/STROKE_TWO_PLAYER_ROOT_CAUSE.md`, `courtside_viz/reports/COURTSIDE_INTEGRATION_AUDIT.md`);
  - their rollback folder, `stroke2p_courtside_20261028`.
- **Protected and frozen files:**
  - the protected-file list (`scripts/dashboard_wiring_protection.py`, 15 files plus the recorded fingerprints);
  - the stroke pipeline fingerprint (8 code files);
  - the court-side validation freeze (15 files);
  - the frozen external-validation manifest.
- **Pipeline interfaces:**
  - contact and stroke: `contact_stroke_service.analyse`, `court_frame.associate_hitter`, `CourtFrame`;
  - the existing attribution layers: `doubles_attribution`, the frozen court-side candidate rule, `player_racket_attribution`;
  - court, trajectory and evidence: `court_policy` (the per-shot plan and `check_quad`), `shuttle_trajectory`, `player_evidence`, `production_layers.Context`;
  - flags, routing and rollout: `production_flags`, `flagged_analysis`, `contact_analysis_router`, `rollout`.
- **Rights:** the rights gate, `four_player_annotation/rights.RightsGate`.
- **Tests:** the reachability tests.

**COURTSIDE:**
- the hit detection, attribution and landing code (`src/badminton/hits.py`);
- the stroke pipeline and stacked classifier (`pipeline.py`, `shotclass.py`, `bst_eval.py`, `data/models/bst_ft/README.md`);
- the doubles strokes (`doubles/strokes.py`, `docs/DOUBLES.md`);
- the licence notes (`LICENSES/README.md`) and the README's accuracy table.

**Rights census, records only.** The gate was asked about each of the 58 videos its records know, without reading a byte of any of them.
- None has a rights declaration.
- For `product`: 55 FAIL and 3 BLOCKED.
- For `evaluation`: the same split, 55 FAIL and 3 BLOCKED.
- The only video cleared for any use is the synthetic demo video, and its gate clears that asset only.

## 2. What was taken from COURTSIDE, and what was not

| COURTSIDE component | decision | why |
|---|---|---|
| Doubles side from the shuttle's image-y extremum (`doubles/strokes.py`): a near contact is a local maximum and a far one a local minimum | **ADAPTED** into the side-first rule | It needs no homography, so a broken court cannot flip it. COURTSIDE measured nearest-wrist attribution as far-biased (~37 % net-crossing alternation), because the airborne shuttle projects up-frame. |
| Within-side choice that "can never cross sides" | **ADAPTED** | The worst case becomes a partner swap. This rule refuses that rather than risk it. |
| Continuous post-hit track: a gap or a jump over 100 px (or 45 px per frame across a gap, at most 250 px) ends it | **ADAPTED** into the landing walk | It separates a flight from a cut, a replay or an occlusion. |
| "Project only a floor point" | **KEPT** | An airborne shuttle has no ground-plane position. |
| Landing = the LOWEST image point of the track (`hits.find_landing`) | **REJECTED** | It is wrong for flights into the far court: the hitter's contact point is lower on screen than the far floor. On the same synthetic run it lands 3 m or more away (landing test 02). Here the landing is where a descending track comes to rest or rebounds. |
| Nearest-wrist attribution (`hits.attribute_hits`), always assigns | **REJECTED** | It guesses, and it is far-biased. |
| Non-final "landing" = the next hitter's feet | **REJECTED** | That is where the receiver stood, not a landing. |
| Kink / reversal / wrist-speed hit detector | **REJECTED** | It would be a second contact detector. |
| YOLO11-Pose / ByteTrack (Ultralytics) | **REJECTED** | AGPL-3.0, and it duplicates the project's RF-DETR, ViTPose and tracker. |
| Stacked HGB + BST-0 classifier | **BLOCKED** | See section 5. |
| Hand-clicked homography per match | **not adopted** (a design idea) | Recommended to the owner as an alternative to per-frame courts (section 6). |

## 3. Hitter attribution (`side_first_hitter_attribution/1`)

The rule was declared before any data was scored. It is untuned and uncalibrated. It reads only existing outputs:
- the served detector's contacts (frame and side);
- the tracks and ViTPose keypoints in the records;
- the shuttle trajectory, with OBSERVED / INTERPOLATED / MISSING per point;
- the **validated per-shot court**. Production's first-valid court is never used.

**How it decides:**
1. **Side.** The shuttle's image-y extremum is taken over OBSERVED points only, within ±6 frames. It must lie within ±2 frames of the contact, with 2 or more points on each side of it and enough prominence. The served detector's side must agree; a disagreement is SIDE_EVIDENCE_CONFLICT. When the trajectory cannot decide, the detector's side is used, labelled DETECTOR_ONLY at half strength, and only with a validated court.
2. **Halves.** A player's half comes from the validated shot court. A player on the net line blocks a decision.
3. **Candidates.** Players present at the contact (±1 frame) on that half. A plausible player who is missing at the contact may be the occluded hitter, so the contact is refused.
4. **Choice.**
   - One candidate: that track. No wrist is needed, so missing pose does not block it.
   - Two partners: both must show a wrist next to an OBSERVED shuttle (the hidden-wrist trap). The nearer must be within reach and beat the other by a margin. Overlapping partners are refused.
   - Three or more: refused.
5. **Track.** The chosen track needs continuity in the window, and the tracker must not be cold.

**What it outputs:**
- TRACK or UNKNOWN, with every reason;
- the side evidence;
- an uncalibrated evidence strength, never a probability;
- `player_identity: null`. A track is not a person, and identity stays the identity stage's.

It never writes the contact, the stroke, the events or identity.

**Tests:** `tests/test_hitter_attribution.py`, 13 of 13 pass. They cover the brief's list:

| case | result |
|---|---|
| correct attribution | the true track for every contact of clean singles and doubles rallies |
| ambiguous contacts | side conflict, player on the net line, overlapping partners, margin too small, out of reach, three on a side: all refused with the matching reason |
| missing pose | singles still attributes; a doubles partner without a wrist blocks the choice |
| occlusion | an absent hitter is never replaced by the other player or the partner |
| invalid court | flipped, mirrored and rotated record courts attribute nothing |
| unavailable tracks | no players, a cold tracker, a discontinuous track or feet that cannot be placed are refused |
| wrong temporal association | a contact 4 frames late loses the trajectory evidence (extremum outside tolerance); a hitter seen only before the contact counts as missing |
| abstention | every UNKNOWN has no track, no confidence and at least one reason |

Production's broken first-valid court does not leak into the result (test 07).

## 4. Landing estimation (`shuttle_landing_estimate/1`)

**Which flights can land:**
- Only a rally's final flight. Rally ends come from the rally records, or, without them, from a gap of more than 2.5 s to the next contact.
- A mid-rally flight is NOT_APPLICABLE (FLIGHT_ENDS_AT_NEXT_CONTACT).

**How the landing is found:**
1. The track is walked from the contact over OBSERVED points only. It stops at a gap over 6 frames, an implausible jump, or a camera cut.
2. The landing is where a descending track comes to rest (SETTLED: 3 more points within about 4 px) or rebounds (BOUNCE).
3. No such evidence means no landing.

**It refuses when:**
- the shuttle leaves the frame, or rests at the frame edge;
- the point lies on a player's body;
- the projection is off any plausible floor;
- there is no validated court;
- **a sharp reversal at speed occurs on the way down.** That is a hit the detector missed, so this flight ended there;
- **the landing is on the hitter's own half.** A flight must cross the net. A genuine net fault is refused too, which is the safe direction.

The two missed-contact rules came from the smoke run (section 7). Without them, a missed last hit credited the real landing to the previous flight.

**What it outputs:**
- metres in the project frame (origin far-left, y toward the near baseline), plus the near-origin frame, labelled (y′ = 13.40 − y);
- the half;
- an uncertainty in metres: the detection's pixel uncertainty, plus half a frame step for a bounce, projected through the same court;
- a line call: IN or OUT only when the nearest line is further away than the uncertainty, otherwise UNCERTAIN. With the discipline unknown, both the singles and doubles boundaries are checked.

**Tests:** `tests/test_landing_estimate.py`, 13 of 13 pass.

| case | result |
|---|---|
| valid trajectory and court | near and far landings within 0.05 m on noise-free synthetic data, SETTLED, IN |
| COURTSIDE's rule on the same run | wrong by more than 3 m |
| invalid court | no coordinates of any kind |
| missing trajectory frames | short gaps are bridged; a long gap or nothing after the contact is refused |
| occluded shuttle | lost while descending: refused |
| landing on a player | refused |
| shuttle leaving the frame | refused; so is a camera cut before the landing, and a landing at the frame edge |
| coordinate conversion | the near-origin frame is the reflection; a landing on the hitter's own half is refused |
| uncertainty | grows with the detection box and with distance; a bounce adds the frame step |
| boundary and out-of-court | OUT wide; UNCERTAIN on the singles and doubles sidelines; the doubles alley is IN for doubles, OUT for singles, UNCERTAIN when the discipline is unknown; an implausible projection is refused |
| missed contact | a missed last contact never moves the landing onto the earlier flight |
| purity | inputs are not mutated, and interpolated points never land |

## 5. The COURTSIDE stroke classifier (Phase 4: evaluation only, nothing trained)

| item | finding |
|---|---|
| architecture | A **stacked HistGradientBoosting** classifier (scikit-learn). Fallbacks: BST-0 argmax, then a geometry-only HGB. |
| input features | 14 geometry features: hitter, receiver and landing court positions with the hitter normalised to the bottom; time to the previous and next hit; rally position; depth, lateral and speed proxies; contact height in pixels. Plus an estimated contact height and the **BST-0 class probabilities**. |
| BST-0 input | ±15 frames: **two** players' COCO-17 pose (Top = far, Bottom = near), box-normalised, with bones, plus the TrackNetV3 shuttle track at 1280 × 720 |
| player and contact inputs | Exactly two players (near and far), a hitter side per contact, the next contact (for the landing proxy and timing), and a hand-clicked homography per match |
| output classes (10) | short service, long service, clear, drive, drop, lob, net shot, smash, push/rush, defensive shot |
| model weights | **No fitted stack ships.** It is fitted at run time on the ShuttleSet labels of every other labelled match, so using it is training. The BST-0 weights (`bst_0_JnB_bone_merged.pt`) come from the BST project's Google Drive, with no checksum and no stated terms; the project already holds them as unverifiable (`reports/BST_PRODUCTION_COMPATIBILITY_AUDIT.md`). The fine-tuned `bst_ft20.pt` is not in the repository. |
| training data | ShuttleSet / ShuttleSet22 annotations, MIT in the CoachAI repository, on BWF broadcast footage. In this project's records that footage is `LICENSE_BLOCKED` (41 local ShuttleSet broadcasts); the annotation licence grants nothing in the footage. |
| evaluation method | 4 BWF singles matches against ShuttleSet22 labels, matched contacts within ±6 frames, stack leave-one-match-out: 75.7–88.3 %, end to end 67–75 %. **This does not transfer:** different camera, players, footage and pipeline, and one match was used for tuning. |
| preprocessing | TrackNetV3 shuttle, YOLO11-Pose tracks in near/far slots, per-match frame offsets against ShuttleSet, a clicked homography |
| compatibility | Our contacts (frame and side) and tracks (RF-DETR, ViTPose with the same COCO-17 order, the project tracker) could feed the geometry features, given a validated court. Our shuttle is RF-DETR, not TrackNetV3. COURTSIDE's contact-height estimator is not ported. |

**Singles: BLOCKED.** It cannot be reused without retraining:
1. there is no fitted model to load; fitting the stack, or even the geometry fallback, is training, and this brief forbids it;
2. the BST-0 weights have no verifiable terms;
3. the training footage is licence-blocked;
4. its 10 classes do not map onto the project's taxonomy, which is still draft.

The project's own `src/stroke_bst` adapter already covers the BST part, and is blocked for the same reasons.

**Doubles: NOT SUPPORTED.** A model that accepts a contact is not doubles support. COURTSIDE itself labels its doubles shot types "transferred, NOT validated". Doubles would need:

| need | state |
|---|---|
| four-player identity | the persistent identity layer is NOT_READY across camera cuts |
| attribution among four | the side-first rule refuses partner ambiguity; there is no doubles hitter ground truth |
| input representation | BST is structurally two-player (one Top and one Bottom stream), so there is no valid four-player input; the geometry features assume one hitter and one receiver |
| label mapping | ShuttleSet classes are singles; there are no doubles labels |
| uncertainty and abstention | none calibrated |
| validation | no rights-cleared doubles footage with confirmed hitters and strokes |

## 6. Court correction: first-valid court versus consensus (Phase 5, diagnostic only)

**Input:** synthetic singles rallies with 4 known contacts and a known landing. Only the first court-valid frame carries a broken homography; every later frame is sound. The served contact and stroke checkpoints are the real ones.

Record: `outputs/trajectory_layers/court_consensus_comparison_synthetic.json` (script beside it).

| broken first court | production first-valid court | per-shot consensus court |
|---|---|---|
| **collapsed** (two corners 2 px apart, one above the frame; the problem video's shape) | NON_CONVEX, FLIPPED, MIRRORED. All players on one half in 133 of 133 frames. The stroke-layer hitter rule refuses every contact (AMBIGUOUS_SAME_SIDE / NO_CANDIDATE_ON_SIDE). The served detector finds 0 contacts. | Passes `check_quad` (43 of 44 quads kept). Every contact bound to the true hitter. The served detector finds 2 (+1 frame each, correct sides). |
| **rotated** (far/near and left/right swapped) | FLIPPED, MIRRORED, PERSPECTIVE_INVERTED. Players stay on opposite halves, swapped. **The stroke-layer hitter rule binds the WRONG player to all 4 known contacts, and the stroke model runs on the wrong player's features: a silent error.** The served detector finds contacts at +2 (wrong side) and +39 (spurious). | Every contact bound to the true hitter. The served detector finds 2 (+1, correct sides). |

**On both, the side-first layer is right:**
- it uses only the per-shot plan;
- it attributes every known contact correctly;
- it refuses the one detected contact whose side the broken court flipped (SIDE_EVIDENCE_CONFLICT);
- the landing is estimated at (4.6, 11.6) m against a true (4.6, 11.6).

**Conclusions:**
- **The correction is valid as a mechanism:** with known truth, the consensus court removes both failure modes.
- **It does not validate the real video's 34 contacts.** There is no ground truth for that video, and it is not cleared for `evaluation`. The 27 → 34 change shows the contacts move with the court, not that 34 is right.
- **The contact baseline must be re-recorded if the owner enables consensus.** The served detector's output depends on the court here too (0 → 2, and 2 → 2 at different frames).
- **The rotated case is a new finding.** Production can be silently wrong, not only refusing. The report's court check (two-player round) flags it, but nothing stops the stroke model running on it.

Nothing was enabled and no frozen file was touched. The decision stays with the owner, as before (`reports/STROKE_TWO_PLAYER_ROOT_CAUSE.md`, section 6):
- enable `shot_consensus`; or
- gate `court_frame_for`, which needs a re-freeze; or
- confirm a court quad per video, COURTSIDE's clicked-corner idea.

## 7. Integration, smoke run, tests and regression

**Integration:**
- `trajectory_layers.attach(result, records, analysis, switch)` builds `production_layers.Context` once. That gives the per-shot court plan, the trajectory, the evidence windows and the timeline.
- It then adds `side_first_attribution`, `landing_estimate` and `trajectory_layers`, and nothing else.
- The switch `config/contact_trajectory_layers.json` follows `production_flags`' rules:
  - no file means off;
  - only a literal `true` enables a layer;
  - any error means off;
  - it is read once per process.
- `rollout.py` lists both layers. `LEGACY_ALL_OFF` covers them, and the gate BLOCKs them until there is an owner authorisation, a passing independent evaluation and, for attribution, a human-review workflow for unknown hitters.
- The COURTSIDE-style viewer's gated path calls `attach` after the analysis. The view draws:
  - a landing cross in its uncertainty circle, only on frames whose own court passes the check, and never for an abstention;
  - a "side-first" line beside, never instead of, the identity layer's player.

**Synthetic smoke run.** It ran on the gate-cleared synthetic video, offline, under the guard, with weights-only loading forced: 35 s and 0 restricted-video attempts. Record: `outputs/trajectory_layers/smoke_synthetic.json`.

| part | input | result | stages |
|---|---|---|---|
| A: fully real | the real models on the cleared video | Gate PASS. 0 players on the drawn frames, so 0 contacts; the layers attached and correctly produced nothing. | pipeline, models, attach, context and each layer: once each |
| B: served stroke model | the scaled known rally | Side-first T2, T1, T2, T1, all correct. Landing (4.6, 11.6) ±0.093 m, IN. Marker on the 14 rendered frames after the landing; the replay is drawn from records only. | classifier called 4 times; no second perception or model load |
| C: served contact detector | the same rally | 1 contact, attributed correctly. The landing is **refused** (SHARP_REVERSAL_BEFORE_LANDING) because the detector missed the last hit. | — |

Checkpoint loads: six `torch.load` calls, all weights-only under the forced setting. The switch was back off afterwards, and `LEGACY_ALL_OFF` held.

**Tests run on their own** (under the guard, 0 restricted attempts):

| module | result |
|---|---|
| `tests/test_hitter_attribution.py` | 13 / 0 |
| `tests/test_landing_estimate.py` | 13 / 0 |
| `tests/test_trajectory_layers.py` | 10 / 0 (switch, disabled = unchanged, additive only, each stage once, rollout, cache key, contained failure, no assumed frame size, isolation) |
| `courtside_viz/tests/test_courtside_viz.py` | 20 / 0 (17 + 3 new) |
| `tests/test_production_readiness.py` | 8 / 0 |
| `tests/test_dashboard_flagged_integration.py` | 12 / 0 |
| `tests/test_contact_inference_hardening.py` | 22 / 0 |
| `tests/test_contact_stroke_increment.py` | 29 / 0 |
| `tests/test_doubles_contact_intelligence.py` | 21 / 0 |
| `tests/test_stroke_classification_hardening.py` | 14 / 0 |
| `tests/test_stroke_report_diagnostics.py` | 14 / 0 |
| `tests/test_court_side_validation.py` (the court-side freeze) | 10 / 0 |

**Mutation checks** (each mutant removes one safeguard in a temporary copy; the repository was untouched):

| check | result |
|---|---|
| `tests/trajectory_layers_mutation.py` | **42 of 42** mutants killed, 0 restricted attempts, nothing left behind |
| `courtside_viz/tests/mutation_check.py` | **27 of 27** (21 earlier + 6 for the new view code) |

Two survivors in the first pass revealed test gaps (an extremum-tolerance case, and the status of a serve with no shuttle before it). A third revealed a vacuous assertion (a marker-expiry check on a frame past the records). All three were fixed by testing the right case; no test was loosened.

**Final guarded regression: `trajlayers_RUN_20261028T232653`.**
- Command, from the repository root: `.venv313\Scripts\python.exe -X utf8 scripts/guarded_regression.py --log <run>/guard.jsonl run`. That is the project runner under the restricted-video guard, deny mode.
- It is compared with the unchanged-code baseline `stroke2pcourt_RUN_20261028T192024`, which ran on the code this round started from.

| | baseline (unchanged code) | final (this round) |
|---|---|---|
| modules executed / expected | 74 / 74 | 77 / 77 |
| tests passed | 3,280 | 3,316 |
| tests failed | 4 | 4 |
| new failures compared with the baseline | — | 0 |
| restricted-video access attempts | 0 (115 guarded processes) | 0 (118 guarded processes) |
| record check | `VALID_PASS` | `VALID_PASS` |

**The only differences from the baseline are the three added modules:** 13 + 13 + 10 = 36 tests. Every other module has the same pass and fail counts.

**The 4 failures are the baseline's own:**
- BFMD contact recall, test 24;
- rally segmentation, test 48;
- the online-checkpoint causality test;
- stroke training, test 11.

**Release gate:** it passes on this record (`INTEGRATED_DISABLED`), and it fails on the known-invalid control, as it must.

**Records:** the run is now `CURRENT_RUN`, and the per-module comparison is `baseline_compare.json` in its folder.

## 8. Proposal: wiring the layers into the coach dashboard (not applied)

**What was tried.** Attaching the layers on the dashboard's flagged route (`contact_analysis_router.run`) was implemented, tested and **reverted**.

**Why it was reverted.** It makes three new modules reachable from production entry points. Two existing tests forbid that unless they are added to an explicit allow-list:
- `tests/test_contact_inference_hardening.py` test 19;
- `tests/test_contact_stroke_increment.py` test 25.

Every earlier flagged layer got that addition as a dated, owner-authorised premise change. This brief forbids adding exception lists, so the change is the owner's to make.

**The patch.** `outputs/trajectory_layers/dashboard_wiring_proposal.patch` (apply with `git apply -p2`) contains:
- the router edit exactly as tested: attach after identity on the flagged route, decode the frame size when only these layers are on, and add the switch to the cache key;
- the two allow-list additions.

The restored router is byte-identical to its committed version: its `git hash-object` equals HEAD's blob `e7429379`. `git status` still lists it, because rewriting the file left git's stat cache stale under this repository's line-ending settings; `git diff` shows no change.

**Approving the patch alone changes nothing a coach sees.** The route stays `legacy` and the switch stays off.

## 9. State, flags and rights

- **Protected, pinned and frozen files: unchanged.**
  - 59 protected files were compared from the end of the previous round to now (`scripts/dashboard_wiring_protection.py`, `stroke2p_after` → `traj_after`), and none changed.
  - The live stroke-pipeline fingerprint is identical, and both frozen manifests verify. The authorised-change view is unchanged.
  - The court-side freeze test passes (10 / 0).
- **Rollout: `LEGACY_ALL_OFF`.** There are now 9 flags: the earlier 7 plus `side_first_attribution` and `landing_estimate`. None is on, there are no violations, and both new features are BLOCKED. The switch file `config/contact_trajectory_layers.json` does not exist.
- **Release: `INTEGRATED_DISABLED`** (the gate on the final record). **Training: `TRAINING_BLOCKED`** (the four-player training check; `training_started: false`). No production inference was enabled.
- **Rights and governance: unchanged.**
  - The readiness snapshots (`scripts/stroke_readiness_baseline.py`) show no change in governance, contracts, acceptance criteria, configuration, fingerprints or the held-out freeze. They differ only in the two new rollout keys (both false), the git counts, the current regression record and the rollback folders.
  - No permission, rights decision, consent record or approval was created. The audit-anchor folder does not exist.
  - The taxonomy stays draft, and the BFMD licence is unresolved.
- **Restricted videos: 0 access attempts in every run.** That covers the targeted suites, both mutation checks, the court comparison, the smoke run and the regression.
- **Repository:**
  - Tracked edits: `src/contact_events/rollout.py`, `tests/test_production_readiness.py`, and `scripts/contact_stroke_tests.py` (three modules appended to the runner).
  - Untracked edits, in `courtside_viz/` from the previous round: `adapter.py`, `render.py`, `orchestrator.py`, `README.md` and the two test files.
  - New files: 4 modules and 4 test files, this report, and `outputs/trajectory_layers/`.
  - `git status` also lists `contact_analysis_router.py`, which is byte-identical to HEAD (section 8).
  - **Nothing is committed.**

## 10. Known blockers

1. **No accuracy for either layer on real footage.** No video is cleared for `evaluation`, and no hitter or landing ground truth exists for this project's footage.
2. **Dashboard wiring** needs the owner's approval of the reachability allow-list change (section 8).
3. **Court selection on the default route** is still the owner's decision (section 6). The new rotated-court finding makes it more urgent: production can bind the wrong player silently.
4. **COURTSIDE classifier** is blocked by licence, the training requirement and the taxonomy; doubles is not supported (section 5).
5. **BFMD licence** is unresolved, so the served stroke model's outputs are not evaluation evidence. The taxonomy stays draft.

## 11. Rollback

The folder is `outputs/stroke_classification/rollback/trajectory_layers_20261028/`:
- `before/` holds byte-exact copies of every edited file;
- `SNAPSHOT.json` lists their hashes and every created file;
- `ROLLBACK.md` gives the steps.

To undo:
1. Restore the edited files from `before/`.
2. Delete the created files (listed in `SNAPSHOT.json`).
3. Move `CURRENT_RUN` back if this round's regression became current.

No flag, rights or governance record was changed, so none needs restoring.
