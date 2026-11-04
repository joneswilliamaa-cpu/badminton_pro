# Reusing the two-player stroke classifier for four-player doubles: compatibility review

**Date:** 2026-10-26. This review re-verifies the round-9 adapter (2026-10-13; `reports/FOUR_PLAYER_ADAPTER_IMPLEMENTATION.md`, `FOUR_PLAYER_FEATURE_COMPATIBILITY.md`, `FOUR_PLAYER_ADAPTATION_DECISION.md`) and adds the checkpoint's metadata, now read safely. No file was changed apart from this report, no real video was accessed, and no model output was produced from real data.

## 1. The existing model (read from the checkpoint itself)

`outputs/stroke_models/BFMD_offline_tcn.pt`: 1,248,203 bytes, sha256 `cb4b12b2…`, identical to `production_model_manifest.json`. It was read with `torch.load(weights_only=True)` (safe deserialisation; no inference run).

| field | value |
|---|---|
| architecture | TCN, hidden 128, dropout 0.3, `stroke_temporal_model/1`, trainer `stroke_trainer/1` |
| input | offline window of 31 frames (15 before the contact, 15 after; uses future frames) × 104 features = 3,224 values |
| feature schema | `stroke_temporal_features/1`. Names and order **identical** to this build's feature builder. |
| classes | 12 BFMD source labels: block, clear, drive, drop, flick_serve, lift, net_kill, net_shot, press, push, serve, smash |
| provenance | BFMD only; trained 2026-09-18, seed 20260918, selected on validation macro-F1 |
| evidence | **validation only**: 1,758 samples, accuracy 0.679, macro-F1 0.600. `test_read_during_training: false`; no test or unseen-match figure exists. |
| intended use and licence | manifest `license_status: UNRESOLVED`, redistribution not permitted pending a determination. BFMD is LICENSE_BLOCKED for production. |

**Weakest validation classes:** press F1 0.31, drive 0.37, net_kill 0.40, clear 0.43, drop 0.47, push 0.47. flick_serve has a single validation sample.

## 2. Does the model depend on player identity?

No. Its 104 per-frame features describe **one hitter** plus context:

| group | columns | content |
|---|---|---|
| pose_shape | 0–33 | the hitter's 17 keypoints relative to their box |
| pose_visibility | 34–50 | keypoint visibility |
| player | 51–62 | presence, box, court position of the hitter |
| joints | 63–78 | wrists and other joints in court coordinates |
| shuttle | 79–89 | shuttle presence and position |
| interaction | 90–96 | shuttle to wrist, feet and torso |
| opponent | 97–100 | `present`, `court_x`, `court_y`, `distance_to_player` |
| context | 101–103 | court valid, contact frame, relative position |

No feature is a track id, slot, team or identity. The model never needs to know which of P1–P4 hit. The adapter therefore keeps **hitter attribution as a separate output** and gives the classifier only the attributed hitter's own rows.

Two groups are still doubles-sensitive:

- **opponent (97–100):** filled only when exactly one opponent exists. A doubles frame has two, so the adapter's single-hitter view masks the group.
- **player and joint court positions:** doubles formations (front and back) place hitters where singles players rarely stand.

## 3. Feature-schema comparison: four-player pipeline vs model input

| model input | from the four-player pipeline | status |
|---|---|---|
| hitter pose, box, joints | the attributed hitter's own tracker rows (one row or none per frame) | **identical** to the unmodified window on synthetic two-player records (round-9 measurement: the 100 non-opponent columns match exactly) |
| shuttle and interaction | the same shuttle records | identical |
| opponent group | two opponents in doubles | **masked** (all 0); out of distribution, see §4 |
| court geometry | per-shot court, rebuilt with the video's real frame size | the adapter fixes the 1280 × 720 fallback |
| timestamps | the contact's own presentation times; the training rate is 30 fps ± 0.5 | checked; refused otherwise |

## 4. A new measurement: masking is out of distribution

The checkpoint's normaliser stores the training mean of `opponent.present`: **0.9618**. The opponent group was therefore absent in only **3.8 %** of training frames. The adapter masks it for **every** doubles event, so every four-player prediction would come from a regime the model saw in under 4 % of its training. This makes the adapter's existing refusal (`OPPONENT_MASKING_NOT_VALIDATED`) concrete: the masked representation must be measured before any prediction is trusted.

## 5. The adapter today (verified 2026-10-26)

| item | state |
|---|---|
| code | `src/stroke_doubles/four_player_stroke_adapter.py` (`four_player_stroke_adapter/1`), unchanged since 2026-10-13 |
| switch | `config/four_player_stroke_adapter.json`: `enabled: false`, `opponent_masking_validation: null` |
| importers | its test and the research baseline (`research_features.py`); no production path |
| permission gate | `load_served_classifier()` refuses: `CHECKPOINT_LICENCE_UNRESOLVED` |
| reachable statuses on real records | `DISABLED`, `REJECTED` |
| tests | 16/16 pass under the restricted-video guard, 0 access attempts |

The tests cover:

- a four-player input, with the two-player contract unchanged;
- two players on one side, a missing hitter pose, a missing partner and track-id switches;
- an unknown hitter;
- invalid court, window or timestamps, and a malformed shuttle;
- feature order, normalisation and tensor shape;
- masking against the original representation;
- refusal without permission or validation;
- nothing enabled by importing or running;
- structured results and determinism.

The inference smoke tests run the full adapter path with **synthetic, untrained** weights (`SYNTHETIC_UNTRAINED`). The served weights were **not** run on any input: the adapter's permission gate forbids it while the licence is unresolved, and that gate was not bypassed.

## 6. Label mapping to the draft four-player taxonomy

| draft label (`DRAFT_NOT_APPROVED`) | model class | note |
|---|---|---|
| smash, clear, drop, drive, net_shot, lift | same names | direct, if the owner approves the definitions |
| serve | serve (and flick_serve?) | **BFMD's `serve` also covers the return of serve** (reference audit, 2026-10-22), so the model's serve is not the draft's serve |
| none | block, push, net_kill, press | need an owner mapping, or are reported as out of taxonomy. Push/rush is already an open taxonomy question. |

## 7. Evaluation (step 8): no eligible labelled set exists

| requirement | today |
|---|---|
| four-player events with a verified hitter (P1–P4) and an approved stroke label | **0** (no real annotation store exists) |
| rights to process the footage | none: BFMD doubles is LICENSE_BLOCKED; no other doubles footage is held |
| independence from the training source | BFMD doubles shares the model's source; 6 of 7 matches carry consumed final-test units |
| approved taxonomy and mapping | draft only |
| permission to run the checkpoint | unresolved licence |

So the existing model **cannot be compared with the adapter** today.

## 8. Reuse unchanged, calibrate, fine-tune, or replace?

**Undetermined, and it cannot be determined without measurements.** Nothing measured so far says retraining is necessary, and nothing says reuse is adequate. The evidence points one way: in-distribution performance is already modest (macro-F1 0.60, validation only), and doubles inputs fall largely outside the training distribution (§4). Unchanged reuse is unlikely to be enough, but that is to be measured, not assumed.

**The minimum evidence, in order:**

1. **Owner:** resolve the checkpoint's terms of use, so it may be run at all. This is the adapter's permission gate.
2. **Masking compatibility on singles** (protocol `opponent_masking_compatibility/1`, already implemented):
   - run the same authorised, labelled singles windows twice, unmodified and with columns 97–100 masked;
   - report per-class F1 for both;
   - the owner sets the acceptable drop.

   This isolates the masking effect without any doubles data. It needs an authorised labelled singles set **not** used in training. The checkpoint's validation partition was used for selection, so it is not suitable.
3. **A four-player evaluation set:** rights-cleared doubles footage from matches independent of BFMD, with two blind annotation passes and adjudication. It must hold enough verified events per class to report per-class precision and recall with intervals, split by match into development and held-out.
4. **Then, in order of increasing change, on development matches only:**
   - (a) the adapter with the unchanged checkpoint;
   - (b) calibration, such as temperature or per-class thresholds;
   - (c) fine-tuning, only if (a) and (b) miss the owner's acceptance criteria.

   Report the held-out matches once, at the end.

Hitter attribution must be measured **separately** (correct P1–P4 rate on verified events) and end-to-end (correct hitter **and** stroke). A stroke prediction is only as good as the hitter whose pose fed it.

## 9. Related open owner decision (unchanged)

The served dashboard route already classifies doubles contacts. It first reduces each frame to the two court-depth extremes, so it uses **whichever partner stands further back**, which is not necessarily the hitter. This is existing behaviour of a protected file and is not changed here. Its stroke labels on doubles clips must not be read as the hitter's.
