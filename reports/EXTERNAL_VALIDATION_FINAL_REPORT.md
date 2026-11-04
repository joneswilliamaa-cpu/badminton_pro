# External validation - final report

Generated 2026-10-04T22:28 from `outputs/external_validation/`, `validation_external/` and `models/frozen_external_validation/`. Label: **EXPERIMENTAL_EXTERNAL_VALIDATION** - not production validation; production readiness stays with the production gates.

## Final status: **EXTERNAL_VALIDATION_BLOCKED**

- no locked validation set: no human ground truth exists yet (0 labelled events); the lock is created by `validate_external_dataset.py lock` after annotation

## Model

| field | value |
|---|---|
| model evaluated | Random Forest [RAW_ENGINEERED/1] (experimental_random_forest_418b8a2bff_s2345) |
| designation | Random Forest [RAW_ENGINEERED/1] - the bake-off's EXPERIMENTAL indication; selection was deferred, so this is EXPERIMENTAL_EXTERNAL_VALIDATION |
| checkpoint | models/stroke_classifier/experimental/experimental_random_forest_418b8a2bff_s2345/model.joblib |
| checkpoint sha256 | 3369e811b6d79654c26193ddb32f20cad763ccb12a531147a264201c048a0e57 |
| pipeline fingerprint | 870a3bc8db682a00001cdffb3634413182fc18af63d2971ed6223b7c58647b0e |
| class mapping | Smash, Drop, Clear, Drive, Lift, Net Shot, High Serve, Flick Serve, Low Serve |
| feature schema | stroke_temporal_features/1, window [31, 104], 3224 features |

## The questions this validation must answer

1. **How many completely independent videos were tested?** 0 (accepted by the leakage check: 25 - EV-A01, EV-A02, EV-A03, EV-A04, EV-A05, EV-A06, EV-A07, EV-A08, EV-A09, EV-A10, EV-A11, EV-A12, EV-B01, EV-B02, EV-B03, EV-B06-1, EV-B06-2, EV-B06-3, EV-B06-4, EV-B06-5, EV-B06-6, EV-B06-7, EV-C01, EV-C02, EV-C03)
2. **How many matches?** 0 tested; one validation video = one match
3. **How many players?** not measured - player metadata is recorded only where the reviewer enters it
4. **How many different sources?** 10 accepted (BFMD doubles (not in the singles training corpus); BWF TV (user download); BWF broadcast (user download, match not identified); Fine-Badminton (Zenodo); Indian domestic tournament stream (zeetius TV); YouTube highlight compilation (user download); broadcast (user download, match not identified); dashboard upload (Tokyo 2020 Olympics clip); dashboard upload (vertical phone recording); phone recording (Pixel 6 night test)); tested: 0
5. **How many different camera styles?** groups accepted: {'A': 12, 'B': 10, 'C': 3}; tested: none
6. **How many events per class?** Smash 0, Drop 0, Clear 0, Drive 0, Lift 0, Net Shot 0, High Serve 0, Flick Serve 0, Low Serve 0
7. **Overall macro-F1?** - (not measured)
8. **Balanced accuracy?** - (not measured)
9. **Per-class F1?** not measured
10. **Which classes were confused?** not measured
11. **How well did the model recognise serves?** not measured
12. **How well did it perform on completely different footage?** not measured
13. **How many events were rejected due to insufficient evidence?** 0 (nothing run)
14. **How many predictions were uncertain?** 0 (nothing run)
15. **Was any leakage detected?** 0 exact, 0 content, 0 suspected, 0 match-overlap, 4 candidate-duplicate findings; 4 videos rejected (details in the leakage report)
16. **Was the model modified in any way?** No. The manifest verification (checkpoint, artifact files, class mapping, feature schema, representation, inference code, live pipeline fingerprint) passed; nothing was trained, tuned or re-fitted.
17. **Was the validation data used for training or tuning?** No. External footage is held only under validation_external/; no training, normalisation, calibration, threshold or selection code reads it (tests enforce this).
18. **What are the major failure modes?** not measured
19. **Which conclusions are statistically reliable?** classes with >= 30 evaluable events: none
20. **Which conclusions are limited by sample size?** Smash (0), Drop (0), Clear (0), Drive (0), Lift (0), Net Shot (0), High Serve (0), Flick Serve (0), Low Serve (0): insufficient sample size for reliable class-level conclusion
21. **Does the evidence support generalisation to new footage?** Not established - nothing has been evaluated.

## Cleanup (NOT executed)

After the reports are verified, the temporary raw material can be removed with:

```
.venv313/Scripts/python.exe scripts/cleanup_external_validation.py --confirm
```

It refuses unless every required artifact exists, and removes only `validation_external/raw/`, `frames/`, `features/` and `perception/`.

