# Review request: may the BFMD-trained stroke checkpoint be used for a research evaluation?

**Status: DECISION PENDING.** The model manifest records `license_status: UNRESOLVED`. Nothing in this package changes that, and nothing here is a permission.

## 1. The question

May the project run the checkpoint below for **non-commercial research inference and evaluation**? The use in question is one experiment: measuring how its predictions change when four input features are blanked, on an authorised, labelled **singles** evaluation set. The experiment has not yet been identified (see §5).

These uses are **not** being asked about:

- deployment;
- redistribution of the weights or of any BFMD-derived data;
- further training or fine-tuning.

## 2. What exactly is being reviewed

| item | value |
|---|---|
| checkpoint | `outputs/stroke_models/BFMD_offline_tcn.pt`, 1,248,203 bytes, sha256 `cb4b12b225660c1cff0b21132426340717aaa1fbb189284d1db025317d5317d9` |
| model | temporal convolutional classifier (`stroke_temporal_model/1`), 12 BFMD stroke classes, trained 2026-09-18 by this project's trainer (`stroke_trainer/1`) |
| training data | **BFMD only**: BFMD annotation labels on BFMD-packaged BWF TV broadcast video |
| model manifest | `production_model_manifest.json`: `license_status: UNRESOLVED`; `redistribution_status: NOT_PERMITTED_PENDING_DETERMINATION`; `production_status: BLOCKED` |
| prior assessment | `reports/bfmd_rights_assessment.md` (final status for the project's intended use: `LICENSE_BLOCKED`) |

## 3. What the available terms say

All quotations come from `reports/bfmd_rights_assessment.md`, quoted there verbatim from BFMD's dataset page and package README.

> "The dataset is provided solely for non-commercial academic research and must not be redistributed."
>
> "The authors do not own the rights to the videos used in this dataset. All video content belongs to BWF TV."
>
> "This dataset is intended for academic research purposes only."
>
> "Video copyright belongs to BWF TV; do not redistribute."

| use | addressed by the terms? |
|---|---|
| commercial use, deployment | **excluded** (research only) |
| redistribution (data, derived samples) | **prohibited** |
| research use of the dataset | **granted on the dataset's web page** |
| training a model on it | **not addressed explicitly**. The prior assessment rates research training `NEEDS_HUMAN_RIGHTS_REVIEW`. |
| running or evaluating a model trained on it | **not addressed** |
| rights in the underlying video | **not held by the dataset authors**; BWF TV holds them, and no grant from BWF TV exists in the project's records |

## 4. Missing or contradictory evidence

- **No licence instrument** ships with the package. The research permission appears only on a web page, and a web page is not a licence attached to the artefact.
- **The video rights belong to a third party** (BWF TV). The dataset authors cannot grant rights they do not hold.
- **An internal record contradicts the files present.** `BFMD_DATASET_MANIFEST.json` says `videos_acquired: false`, while 19 local video files exist (noted in the prior assessment).
- **The project is not an academic institution**, as far as the records show. Whether "academic research" covers its research use is a question for the reviewer.
- **The checkpoint is already loaded routinely** by the served two-player dashboard route and its regression tests. That existing use is not covered by any recorded permission either.

## 5. Whose decision this is

- **The project owner**, advised by whoever handles the project's legal and rights questions, decides how the project uses the checkpoint.
- **Permission in the underlying video** can only come from **BWF** (BWF TV) as rights holder. The dataset terms and their research limitation come from **BFMD's authors** (Ding, Fujii & Tamaki, CVPR 2026 Workshops).
- If the reviewer concludes that research evaluation is outside the terms, or needs a grant the project does not hold, the answer is **refused**.

## 6. How a genuine decision is recorded

| step | where |
|---|---|
| the decision itself, with reviewer, date, scope (`research_evaluation` only) and reference | **no existing record type covers a model licence.** The rights-review log (`src/stroke_temporal/rights_review.py`) records decisions about footage, keyed by video sha256. The owner must designate a model-licence record, for example a signed decision file referenced from the manifest. It must not be created by an agent. |
| the model manifest | `license_status` changes **only** on a recorded decision. The adapter recognises **no** value as permitting today, so its gate (`four_player_stroke_adapter.checkpoint_permission`) also needs an owner-approved code change naming the value that permits research evaluation. |
| if refused | record the refusal. The checkpoint is then **rejected** for this use, and the ablation is abandoned. |

Until then, the four-player path leaves the checkpoint unused: `load_served_classifier()` refuses before reading a byte.


## 7. Decision matrix by use (2026-10-26, records-only)

| use of the checkpoint | status | evidence |
|---|---|---|
| research use in general | **UNRESOLVED** | the dataset page grants "non-commercial academic research" use of the *dataset*. A model trained on it, and this project's academic standing, are not addressed (assessment Q7: `NEEDS_HUMAN_RIGHTS_REVIEW`). |
| local evaluation (running it on an evaluation set, here) | **UNRESOLVED** | not addressed by any term; the manifest records `license_status: UNRESOLVED` |
| publication of metrics | **UNRESOLVED** | not addressed. The CVPR citation is a *request*, not a licence (assessment §9). |
| modification (calibration, fine-tuning) | **UNRESOLVED** | not addressed; for this purpose it falls under training, which is `NEEDS_HUMAN_RIGHTS_REVIEW` |
| commercial use and deployment | **PROHIBITED** | "solely for non-commercial academic research" |
| redistribution of the weights or derived data | **PROHIBITED** | "must not be redistributed"; "do not redistribute"; manifest `redistribution_status: NOT_PERMITTED_PENDING_DETERMINATION` |

**Records that hold no decision today:**

- `config/stroke_permission_ledger.jsonl` and `config/footage_rights_review_ledger.jsonl` do not exist;
- `config/stroke_video_rights_registry.json` has `declaration_state: EMPTY`;
- `config/footage_rights_declaration.json` holds 0 declarations.

**If the owner holds separate written authorisation** (for example from BWF, or a written opinion that research evaluation is within the terms), the existing route is:

1. **Have a registered reviewer record it.** That means `src/stroke_temporal/rights_review.RightsReviews.record()`, with the reviewed bytes' sha256 (the manifest's recorded `cb4b12b2…`), a decision from (`RIGHTS_CLEARED`, `NEEDS_MORE_EVIDENCE`, `REJECTED`, `LICENSE_BLOCKED`), the narrowest permitted use (`evaluation`), and an `evidence_reference` naming the written authorisation.
   - It refuses without a sound reviewer registry. Today one reviewer is registered, with no scopes, so a reviewer must first be registered properly.
   - This log was designed for footage. The owner should confirm it is the designated record for a model licence.
2. **Update the model manifest.** The owner changes `production_model_manifest.json` `license_status` with a reference to that record.
3. **Change the gate's code.** `four_player_stroke_adapter.checkpoint_permission()` recognises no permitting value today, so the owner must approve a change naming the value that permits **evaluation only**.

**A statement in a chat or a brief is not a record.** It is not accepted as the authorisation itself.
