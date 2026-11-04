# Proposal: stroke model-loading security fix and online-window check

**For:** the project owner, who must decide whether to apply this.

**Date:** 2026-10-11.

**Status: `AWAITING_OWNER_AUTHORISATION`. Nothing is applied.**

- **What exists:** a minimal patch to `src/stroke/stroke_inference.py`. It is prepared, and verified against the real tests and the served dashboard path **in memory**.
- **Why it is not applied:** the file is **fingerprint-locked**. Applying it breaks the frozen external-validation model (§4), so the decision is yours.
- **The protected file's state:** byte-identical to before (sha256 `2ae233b7d6f59e36…`, checked before and after every step).

## 1. The two defects

| | D2 — unsafe checkpoint loading | D6 — online checkpoints always refused |
|---|---|---|
| where | `StrokeClassifier.load`: `torch.load(checkpoint, ..., weights_only=False)` | `_verify_feature_domain`: compares `pre_frames` / `post_frames` with the **offline** defaults (15 / 15) whatever the checkpoint's window mode |
| effect | loading a checkpoint can execute arbitrary pickled code from the file | every valid online checkpoint is refused. `BFMD_online_tcn.pt` declares the builder's own online window (30 before / 0 after) and is rejected with "fitted with pre_frames=30 but this build uses 15" |
| evidence | **the served checkpoints contain only tensors and primitives:** both BFMD checkpoints load with `weights_only=True` | reproduced: `src/tests/test_stroke_inference.py::test_the_online_checkpoint_is_causal_safe` fails today (22 / 23) |
| cause | a stale loading call | a **runtime defect** in the verifier. It is not a stale test (the test's intent, an online model that is causal-safe, is correct), not a mock problem, and not a real incompatibility |
| practical risk today | **low.** Exploiting it needs write access to `outputs/stroke_models/`, and the served checkpoint's hash is recorded and re-checked by `scripts/dashboard_wiring_protection.py compare` | **none for coaches.** The online model is not served; this blocks only a test and any future causal use |

## 2. The patch

**The prepared files** (`outputs/stroke_classification/proposals/`):

| file | sha256 | what |
|---|---|---|
| `stroke_inference.current.py` | `2ae233b7d6f59e36…` | **rollback copy, verified byte-identical** to the protected file |
| `stroke_inference.proposed.py` | `90b26d9213f23200…` | the patched file |
| `stroke_inference.patch` | — | unified diff, 70 lines |
| `proposal_meta.json` | — | hashes, fingerprints, status |

**What the patch changes** (nothing else):

1. **Safe loading.**
   - `torch.load(..., weights_only=True)`.
   - On failure: `StrokeInferenceError("could not be loaded safely")`, **never** a retry with `weights_only=False`.
2. **Schema check** (`_verify_payload_schema`). A served checkpoint must carry these keys, with these types, or it is refused:
   - `state_dict`, `architecture`, `n_classes`, `window_frames`, `features_per_frame`, `window_mode`, `source_dataset`, `feature_schema`, `feature_names`, `taxonomy`.
3. **A mode-aware window check.**
   - **offline:** (`DEFAULT_PRE`, `DEFAULT_POST`) = (15, 15);
   - **online:** (`DEFAULT_ONLINE_PRE`, 0) = (30, 0);
   - **an unknown mode:** refused.

   Every existing check (schema version, feature names and order, feature count, mode and dataset expectations) is kept.

**What it does not do:**

- It does not make the served path accept a nine-class checkpoint.
- It does not let the nine-class path accept the 12-class one: `src/stroke_temporal/inference.py` still refuses it by name.

## 3. Verification (without touching the protected file)

**Command:** `python -X utf8 scripts/verify_stroke_inference_proposal.py` → `proposals/proposal_verification.json`. **All pass.**

**How it runs:** the proposed module is loaded in memory under the real module name, before anything imports the real one.

| check | result |
|---|---|
| the project's own suite, `src/tests/test_stroke_inference.py`, unmodified | **23 / 23** (today: 22 / 23) |
| served dashboard path: `contact_stroke_service.analyse` on the 3 stored analyses vs the recorded baseline digests | **identical, 3 / 3**: the patch changes no coach-visible output |
| the dashboard's model bundle uses the proposed module | yes |
| `BFMD_offline_tcn.pt` and `BFMD_online_tcn.pt` load with `weights_only=True`; the online one is causal-safe | yes / yes |
| the protected file's sha256, before and after | unchanged |

**Focused tests** (`tests/test_stroke_readiness_gates.py`):

- **test 10:** the proposed loader refuses corrupted bytes, a pickled object, a missing schema key, reordered feature names, a wrong window for the mode, an unknown mode and a missing file. The nine-class path still refuses the 12-class checkpoint.
- **test 11:**
  - the protected file is in exactly one of the two known states (current or proposed);
  - the rollback copy is intact;
  - the fingerprint prediction below is reproduced.

## 4. What applying it would change

**The live stroke-pipeline fingerprint changes:**

- `870a3bc8db682a00…` → **`9d6112b11af8d4ba…`**.
- `stroke_inference.py` is one of the files the fingerprint byte-pins.
- The prediction was computed by re-running the fingerprint algorithm, which first reproduced the current value exactly.

**Then, by the project's own rules:**

1. **The frozen external-validation manifest stops verifying**, and nothing re-freezes it in place:
   - `src/external_validation/manifest.py` `write()` refuses to overwrite a different frozen manifest ("a new validation run needs a new manifest path");
   - `build()` refuses while the designated model artifact (an experimental Random Forest) records the old fingerprint.

   **So external validation needs a new manifest path AND a model artifact built on the new pipeline**: that is a training action, which needs its own authorisation. External validation currently holds 4 human labels.
2. **Experimental models that pin the fingerprint** (multimodal and alternatives) refuse to load under it. This is intended behaviour.
3. **Tests that pin the recorded fingerprint or verify the manifest go red until their evidence is re-captured** (never by weakening an assertion):
   - `tests/test_dashboard_flagged_integration.py` test 04;
   - `tests/test_stroke_classification_hardening.py` test 13;
   - the manifest check in `tests/test_doubles_contact_intelligence.py`;
   - `src/tests/test_player_identity_layer.py` (manifest verify);
   - the fingerprint checks in `tests/test_stroke_alternatives.py` and `tests/test_stroke_multimodal.py`.
4. **`scripts/contact_stroke_baseline.py verify`** and **`dashboard_wiring_protection.py compare`** report the file as changed until it is added to their authorised list.
5. **`src/tests/test_stroke_inference.py`** goes from 22 / 23 to **23 / 23**.

## 5. Options (your decision)

| option | what happens | cost |
|---|---|---|
| **A. apply now** | D2 and D6 are fixed today | the external-validation manifest and the experimental models are invalidated. A new manifest path, a re-built model and re-captured evidence follow, each needing authorisation |
| **B. defer and bundle** (recommended) | apply together with the first nine-class model release, which needs a new fingerprint and manifest anyway | D2 stays open until then. The practical risk is low (§1), and the checkpoint hash is already watched |
| C. operational only | keep recording and comparing the served checkpoint's hash | detects tampering, does not prevent it. It is the status quo |

## 6. The protected-file process (where this stands)

| step | status |
|---|---|
| 1. record the current hash and fingerprint | **done**: `2ae233b7…`, fingerprint `870a3bc8…` |
| 2. byte-identical rollback copy | **done and verified** |
| 3. minimal patch | **done** (70-line diff) |
| 4. reason and expected effects | **done** (§1, §4) |
| 5. dependent tests and manifests | **done** (§4) |
| 6. owner authorisation | **waiting** |
| 7. apply only the authorised change | not done |
| 8. update fingerprints and manifests by the documented process | not done; requires a new external-validation manifest path (§4) |
| 9. focused tests | prepared |
| 10. full regression vs the known baseline | to run after applying. The latest valid baseline is 56 modules, 2,864 passed, 4 pre-existing failures; this round re-runs it |
| 11. prove rollback restores the exact prior state | the copy is ready: `stroke_inference.current.py`, sha `2ae233b7…` |
