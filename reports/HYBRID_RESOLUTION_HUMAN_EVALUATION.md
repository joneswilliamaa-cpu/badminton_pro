# Hybrid identity resolution: blind human ground-truth evaluation

## Status: BLOCKED, not run

**No blind human ground truth exists.** Every number in the other reports is measured against
model-made labels, with a simulated user. That is development evidence and is never called
human validation.

## 1. What exists (built, tested, idle)

The identity ground-truth system (`src/identity_gt/`, screen `identity_gt_app/app.py` on port
8534, reports `IDENTITY_GT_*.md`):

- **Blind annotation:** two annotators with model predictions hidden server-side, then an
  adjudicator.
- **Integrity:** submissions are immutable (database triggers) and hash-chained per assignment.
- **Freezing:** a deterministic freeze with sha256 and a repeated-freeze check.
- **Split tool:** splits by declared group.
- **Frozen manifests:**
  - `identity-gt-pilot-2` (10 items);
  - `identity-gt-benchmark-2` (171 tracker segments over `v4_dev_compilation_120`,
    `v4_val_ashith_140` and `v4_test_compilation_900`).

Its readiness (`artifacts/identity_ground_truth/readiness.json`): **GROUND_TRUTH_NOT_READY**.

- **Software gates pass:** G01, G03-G06, G16-G19.
- **Every gate that needs people fails:**

| gate | needs |
|---|---|
| G02 | independent A/B assignments |
| G07, G08 | both reviewers completed and locked |
| G09, G10 | disagreements found and adjudicated |
| G11-G15 | final ground truth generated, ordered, hashed, reproducible, frozen |
| G20 | the final evaluation split frozen |

## 2. What blocks it, and who can unblock it

1. **People.** `config/reviewer_registry.json` has one active reviewer, and nobody holds the
   `player_identity_annotation` or `_adjudication` scope. A, B and the adjudicator must be three
   different people. Registering them is the **project owner's decision**. This work did not
   add, simulate or stand in for a reviewer.
2. **An independent final split.**
   - `v4_test_compilation_900` shares its source video (`f274affa…`) with the development clip
     and `heldout_compilation_560`, which every identity phase was developed on.
   - The ground-truth split is therefore LEAKAGE_RISK.
   - The brief requires splitting by match. That needs either a human declaration of match
     groups (`scripts/identity_gt.py split --declared-groups`) or new final footage from other
     matches.
3. **More teammate pairs** (for the evidence calibration, `HYBRID_RESOLUTION_AUDIT.md` §4).
   Human labels on the existing footage cannot create the missing variety of teammate pairs.
   Calibrating automatic crossing resolution also needs footage from more doubles matches.

## 3. What the annotation must contain for this evaluation

**Annotation units.** The current benchmark manifest annotates whole tracker segments, which
cannot express a swap **inside** one.

- **Units must be identity-segment pieces.** The policy v4 BEFORE / BETWEEN / AFTER pieces
  (or frames) let an annotator say who each piece is.
- **Crossings must be reviewed as events.** Crossing events (`hybrid.crossing_events`: windows,
  frames, both players before and after) should be reviewed blind with the same three-way answer
  the screen uses (no swap / swapped / can't tell). The model's outcome is never shown.
- **Categories** (brief section 8) must each have enough items to report per category. Today's
  footage covers them as follows:

| category | where it occurs today | enough? |
|---|---|---|
| same-team crossings **with** a swap | dev clip (T12/T16 at E2-E4; T8.4 at E16-E17) | **no**: 2 events |
| same-team crossings without a swap | 10 dev, 29 validation, 4 compilation (model-made) | partly |
| long occlusions | the compilations | unknown until labelled |
| tracker interruptions / id changes | jumps on the dev clip; the 56-episode track-continuity set (a different, older layer) | partly |
| camera cuts | the compilations (11 cuts on the dev clip) | yes |
| same kit / look-alike teammates | the compilations | yes |
| entering and leaving the court | the compilations | unknown |
| singles and doubles | 2 singles, 4 doubles clips | yes, but few matches |
| clean clips the system already handles | `video5_s0`, `upload_0e46ae10d1`, `heldout_ashith_1000` | yes |
| players never confidently identifiable | the compilations | yes |

## 4. How the evaluation would run once ground truth is frozen

The steps are fixed now, so nothing is chosen after seeing results.

1. Freeze the ground truth: G11-G15 pass, sha256 recorded, split by match (G20).
2. Re-run `scripts/hybrid_resolution_ablation.py` with the frozen human labels in place of the
   model-made ones, on the frozen split only, with every threshold and policy value as frozen in
   `PREREGISTRATION.json` and the shipped configuration. No tuning on it.
3. Report every metric of `HYBRID_RESOLUTION_ABLATION.md`, overall and per category in §3, with
   track-clustered 95 % intervals.
4. Release gate R13 passes only if the frozen benchmark meets the release limits declared in
   `PREREGISTRATION.json` (RL1-RL8).
5. R07 (real users) is separate: real players answering in their own videos, recorded in
   `outputs/hybrid_identity/real_user_trials.json` with a sign-off.

**Until all of this exists:**

- release status stays BLOCKED (R07, R11, R12, R13);
- production stays legacy;
- no identity from this layer feeds player statistics, rankings or personalized coaching.
