# External validation plan

Generated 2026-10-03T13:48 from `outputs/external_validation/`, `validation_external/` and `models/frozen_external_validation/`. Label: **EXPERIMENTAL_EXTERNAL_VALIDATION** - not production validation; production readiness stays with the production gates.

## What is evaluated

The model is FROZEN and is not chosen here: it is the candidate the stroke bake-off designated (`Random Forest [RAW_ENGINEERED/1]`, experimental_random_forest_418b8a2bff_s2345; bake-off selection deferred). Manifest: `models/frozen_external_validation/model_manifest.json` (checkpoint sha256 `3369e811b6d79654`, pipeline fingerprint `870a3bc8db682a00`).

No retraining, fine-tuning, re-normalisation, threshold or calibration fitting, model re-selection or corpus change happens at any stage. External footage stays in `validation_external/` and never enters a training, normalisation, calibration or selection artifact.

## Workflow (blind)

1. `validate_external_dataset.py inventory` - register candidates (copy out-of-repository files to `validation_external/raw/`), hash and probe.
2. `validate_external_dataset.py leakage` - the 10 leakage checks; only ACCEPTED videos can be annotated.
3. `validate_external_dataset.py candidates` - Fine-Badminton stroke spans as candidate LOCATIONS; their source labels go to a hidden file.
4. Human annotation in `streamlit_app/external_validation_annotation_app.py` (port 8533): the reviewer marks the contact frame, hitter side, label, serve flag and confidence. No model prediction exists or is shown; source labels are hidden. The app declares itself as the only page, so the coach dashboard in `streamlit_app/pages/` (whose Video Analysis page can run the stroke classifier) is not linked and its URLs are refused - but only once the app's main page has been opened after a (re)start; open http://127.0.0.1:8533/ first.
5a. `validate_external_dataset.py qc` - annotation QC (duplicates, overlapping events, impossible frames, invalid labels, missing fields): ERRORs block the lock and are fixed by the reviewer in the app (re-annotate / withdraw), never silently.
5. `validate_external_dataset.py distribution lock` - class distribution, then the lock: video hashes, annotation hash, model hash, fingerprint, class mapping, schema, commit, and the label-free inference input (event id, video, contact frame, hitter side only).
6. `run_external_validation.py` - verifies manifest + lock (STOP on any mismatch) and runs the training path unchanged: per-event perception, `qc_one` with the HUMAN contact, contact-local court check, [31,104] window with masked evidence, canonical sample, frozen model. Failed QC = INSUFFICIENT_EVIDENCE (excluded, reported).
7. `evaluate_external_validation.py` - joins predictions with ground truth ONLY now.
8. `cleanup_external_validation.py` - dry run by default; `--confirm` removes only the temporary raw material.
- After a lock nothing may change. The only way back is `validate_external_dataset.py invalidate --reason "..."`, which archives the lock, records the reason and discards blind predictions made under it. The lock flag carries the lock's own sha256, so a hand-edited lock is refused.

## Validation groups

| group | meaning | candidates |
|---|---|---|
| A | different source | EV-A01, EV-A02, EV-A03, EV-A04, EV-A05, EV-A06, EV-A07, EV-A08, EV-A09, EV-A10, EV-A11, EV-A12 |
| B | different match / players | EV-B01, EV-B02, EV-B03, EV-B04, EV-B05, EV-B06-1, EV-B06-2, EV-B06-3, EV-B06-4, EV-B06-5, EV-B06-6, EV-B06-7 |
| C | different real-world recording | EV-C01, EV-C02, EV-C03, EV-C04, EV-C05 |

## Pre-registered status rule (src/external_validation/criteria.py)

Registered before any ground truth existed; copied into the lock.

```
{
 "registered_at": "2026-10-03 (before any ground truth existed)",
 "min_per_class": 30,
 "min_total": 270,
 "macro_f1_pass": 0.7,
 "min_class_recall": 0.5,
 "group_macro_f1": 0.6,
 "primary_metric": "macro-F1 of the top-1 prediction over evaluable events of classes with >= min_per_class events"
}
```

Primary population: events whose human label is one of the 9 classes AND whose window passed
the frozen QC (INSUFFICIENT_EVIDENCE events are excluded and reported separately). The primary
prediction is the model's top-1 class; REVIEW_REQUIRED outputs are also reported as abstentions.

    BLOCKED            no locked human ground truth, or the frozen model / pipeline check fails
    INSUFFICIENT_DATA  fewer than MIN_TOTAL evaluable events, or more than half of the 9
                       classes below MIN_PER_CLASS evaluable events
    FAIL               macro-F1 < MACRO_F1_PASS (classes with >= MIN_PER_CLASS events)
    PASS_WITH_LIMITATIONS
                       macro-F1 >= MACRO_F1_PASS but any class below MIN_PER_CLASS, any
                       well-sampled class with recall < MIN_CLASS_RECALL, or any validation group
                       below GROUP_MACRO_F1 / without data
    PASS               macro-F1 >= MACRO_F1_PASS, every class >= MIN_PER_CLASS with recall >=
                       MIN_CLASS_RECALL, and every group >= GROUP_MACRO_F1

MACRO_F1_PASS = 0.70 is the candidate's own internal TEST macro-F1 level (0.734 +- 0.038 over
seeds in the EXPERIMENTAL bake-off): passing means "not clearly worse on new footage than on the
internal held-out videos" - it is not a production criterion. Production readiness stays with
the production gates.

## Sample size

At least 30 independently annotated events per class (preferred 50; about 450 in total). A class below 30 is LOW_SAMPLE_VALIDATION and no class-level conclusion is drawn from it. Nothing is oversampled or augmented.

## Known confounds (measured, reported with the result)

- Frame rate: Fine-Badminton is 25 fps, the training corpus 30 fps - a 31-frame window spans 1.24 s instead of 1.03 s. No resampling exists in the pipeline, so none is applied; results are reported per group/video.
- Perception span: the model was trained on Phase 5E windows perceived over whole rally spans; external events are perceived per event (contact +-55, fresh state) - the live path. Phase 5E measured these two paths as NOT equivalent for mid-rally events (tracker warm-up).
- The training corpus is singles strokes; several candidates are doubles.
- Vertical phone footage and highlight reels (cuts) differ in framing; windows that span a cut are rejected by QC (CAMERA_CUT).
- The candidate model is the one in the bake-off most dependent on court-space features; court detection on non-broadcast footage is expected to be weaker.

## Decisions only the owner can take

- Reviewer scope `external_validation_annotation`: GRANTED to joneswilliam1011@gmail.com on 2026-10-03 (the project owner's explicit instruction in the external-validation unblock brief (STEP 3: add external_validation_annotation to the explicitly authorised reviewer))
- Annotate the events (the target is ~450).
- Footage rights / participant consent: no candidate has a rights grant or a consent declaration (`config/first_party_recording_consent.json` is EMPTY). This is model evaluation only; nothing is admitted to any training corpus.

