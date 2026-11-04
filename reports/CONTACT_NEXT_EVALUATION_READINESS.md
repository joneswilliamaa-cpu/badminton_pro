# Next contact evaluation: readiness

**For:** the project owner.

**Status: NOT_READY.** The fresh evaluation must not run, and was not run.

The checker reads every prerequisite from a record: `python scripts/contact_evaluation_readiness.py` → `outputs/contact_stroke/next_eval/readiness.json`. It exits 1 unless READY, and it can write none of the records it checks.

## 1. Prerequisites (measured 2026-10-10)

| prerequisite | met | evidence | what it needs |
|---|---|---|---|
| plan | **yes** | plan v1 intact (sha verified); acceptance block equals the bar; no policy change recorded | — |
| footage | no | `config/footage_rights_declaration.json`: 0 declarations | rights-cleared footage **with participant consent**, declared by the person who obtained it |
| people | no | 1 active reviewer, 0 with `contact_annotation`, 0 with `contact_adjudication` | two distinct contact annotators and a third, distinct adjudicator, registered by the owner |
| dataset | no | no frozen annotation dataset | labels under `CONTACT_ANNOTATION_PROTOCOL.md` v2, adjudicated, frozen with a fingerprint |
| exclusion | no (no dataset) | — | every dataset unit absent from the data-usage registry |
| separation | no (no dataset) | — | each source in exactly one of TRAIN / CALIBRATION / FINAL_TEST, fixed at intake |
| scoring | **yes** | tolerance 166.7 ms and the scoring rules registered in plan v1 | — |
| authorization | no | no `config/contact_evaluation_authorization.json` | the owner's recorded authorization to consume the new final test, naming the dataset fingerprint |

## 2. The acceptance bar, unchanged

**From `CONTACT_GROUND_TRUTH_FINAL.json`, copied into plan v1 and enforced by `eval_plan.check_acceptance`:**

- precision lower bound ≥ 0.80;
- recall lower bound ≥ 0.70;
- ≤ 2 false contacts per minute.

**Plus the bar's other criteria:**

- a missed-contact rate of at most 0.30;
- median timing error of at most 2 frames, and p90 of at most 5;
- at least 3 clips, with no clip contributing more than 50 % of contacts;
- an abstained share of at most 0.40, and 0 forced decisions on ambiguous truth;
- the dataset minimum, including 2 independent reviewers.

**Confidence intervals** use the whole-match cluster bootstrap (`eval_plan.cluster_bootstrap`, 10,000 resamples, seed 20261010).

**No change was made or proposed.**

## 3. Exclusions already enforced

**The data-usage registry** (`outputs/contact_stroke/data_usage_registry.jsonl`, hash-chained, 6 entries: 4 from earlier rounds plus the warm-up sweep spans and the trial-display interval added this round) refuses as a final test:

- the 12 BFMD singles matches (DETECTOR_TRAINING);
- the 211 consumed final-test units;
- every DEVELOPMENT unit: the DEV split, the 21-rally development sample, the warm-up sweep spans, and the trial-display VFR interval.

`eval_plan.check_dataset` and `training_data.training_gate` read it, and so does every script that perceives footage.

**In practice: no BFMD match, and no FineBadminton High Serve window already used, can be the next final test.** It needs new footage.

## 4. What the owner would do, in order

1. **Footage:** obtain consented, rights-cleared footage, and declare it in `config/footage_rights_declaration.json`. The person who obtained it fills this in; the agent writes none.
2. **People:** register two contact annotators and an adjudicator, three different people, with the scopes `contact_annotation` and `contact_adjudication`.
3. **Annotation:** have them label under protocol v2, which needs the v2 annotation tool first: pts decoding, two blind passes, interval marking and adjudication. Then freeze the dataset; the fingerprint is written by tooling.
4. **Authorization:** record the authorization to consume the final test.
5. **Run:** run the frozen-plan evaluation once, for the changed detector and the served baseline.

Until then, every contact figure in this project is development or research-only.
