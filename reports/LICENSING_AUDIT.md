# Licensing audit: Badminton AI Coach

Written for the project owner and whoever gives legal advice on the project. Date: 2026-11-10.
Repository `E:\badmitnton`, HEAD `d516b48`, plus uncommitted changes in the working tree.

The machine-readable inventory is `config/third_party_components.json` (55 components, plus all
177 installed distributions). The four Roboflow datasets are in `config/dataset_attributions.json`.
Ownership and licence status is in `config/project_licensing.json`. `scripts/validate_licensing.py`
checks all three. Statuses: VERIFIED, PENDING, NEEDS_REVIEW, BLOCKED, NOT_APPLICABLE.
**VERIFIED means the licence was read from an artefact on 2026-11-10. It is not a legal review,
and it does not cover a model's training data.**

## Summary

The project is **not commercially cleared**, for four reasons:

1. **Legal ownership is not independently verified.** The project owner **approved** the
   ownership decision on 2026-11-10 (OWNER_APPROVED, `docs/legal/OWNERSHIP_DECISION_REGISTER.md`,
   D-OWN-1). Ownership is therefore no longer an engineering blocker, but it is still a
   legal follow-up. Git shows two author identities, classified separately:
   - C1 (`main`, the whole product) is OWNER_APPROVED; its legal ownership is NOT_VERIFIED.
   - C2 (`techops@captainx.ai`, one commit on the unmerged `sooraj-pipeline` branch) is outside
     the decision and stays EMPLOYMENT_BASED_PENDING_VERIFICATION.

   No agreement, signature or assignment of any kind is in the repository (section 4). Items
   2 and 3 below are **model and dataset restrictions**, separate from ownership. The owner's
   approval does not touch them.
2. **The served contact detector and stroke classifier were trained on BFMD.** BFMD has no
   licence, and its videos are BWF TV broadcasts marked "do not redistribute" (BLOCKED).
3. **The court model's training set is broadcast footage.** That set is `shuttle.v1i`, a Roboflow
   CC BY 4.0 set, and two of its source clips are named `BWF-TV`. A CC BY 4.0 label from an
   uploader cannot license footage the uploader did not own (BLOCKED for third-party content).
4. **The licence model is undecided.** `LICENSE` is a draft marked NOT APPROVED.

The third-party software itself is permissive. No GPL or AGPL distribution is installed or
imported. Ultralytics YOLO (AGPL-3.0) is absent. The nearest obligations are weak copyleft: LGPL
in `pi_heif` and `python-bidi`, and MPL-2.0 in `certifi` and `tqdm`. FFmpeg libraries are bundled
inside the OpenCV, PyAV and imageio-ffmpeg wheels, and whether those are LGPL or GPL builds was
not verified.

| Area | Result |
| --- | --- |
| Technically implemented | LICENSE draft, NOTICE, inventory, dataset records, contributor register and templates, per-contribution ownership records, decision report, About page, PDF attribution, validator, 16 tests |
| Licence verified | 27 of 55 components VERIFIED; 16 NEEDS_REVIEW; 6 BLOCKED; 6 NOT_APPLICABLE (on the product path: 18 / 10 / 2 / 2). 1 of 4 Roboflow datasets VERIFIED (3 NEEDS_REVIEW: export says CC BY 4.0, current page not confirmed) |
| Ownership: owner decision | **OWNER_APPROVED** (2026-11-10, D-OWN-1; C1-main). Not an engineering blocker |
| Ownership: legal verification | **No** (C1: NOT_VERIFIED; C2: EMPLOYMENT_BASED_PENDING_VERIFICATION; no copyright holder named) |
| Contributor assignments completed | **No** (none exist). None is requested from C2: if C2 is the employer's employee working in the course of employment, the employer already owns the work (section 4) |
| Owner approval | **Pending** (licence model, LICENSE text, legal contact) |
| Legal review | **Pending** (items in section 6) |

## 1. What was inspected and how

- **Imports.** An AST walk of every first-party `.py` file outside the data and venv folders
  found 108 non-stdlib top-level imports. Each was mapped to its installed distribution in
  `.venv313`, then version, declared licence, licence files and copyright lines were read from
  the distribution itself.
- **Product path.** A second AST walk from `streamlit_app/dashboard/app.py` and
  `scripts/analyse_video.py` reached 381 first-party modules. Components it reaches are marked
  `in_product_path` in the inventory.
- **Environment.** All 177 installed distributions were scanned for copyleft or missing licences.
- **Online sources (2026-11-10).** These were read where no local evidence existed: model cards on
  Hugging Face (ViTPose, Qwen2.5), the GitHub pages and LICENSE files of RF-DETR, COURTSIDE, BST
  and ViTPose, the Ollama Qwen2.5 page, and Roboflow Universe listings via its search API.
- **Copied code.** First-party source was searched for "Adapted from", "Ported from",
  copyright lines, SPDX tags, GitHub URLs and the deep_sort Kalman constants
  (`chi2inv95`, `_std_weight_*`). Licence files and font files were also searched for.
- **Contributors.** `git log --all`, `git shortlog`, the branches and the remote were read.

Nothing restricted was opened. Datasets were read for their README, COCO header and file names
only; no video was decoded, and no model was loaded or trained.

## 2. Third-party components (product path)

Full detail, including licence-term summaries, is in the inventory. The table lists what the
product reaches.

| Component | Version | Licence | Copyright notice | Status |
| --- | --- | --- | --- | --- |
| RF-DETR (`rfdetr`) | 1.9.1 | Apache-2.0 | Copyright 2025 Roboflow, Inc. | VERIFIED |
| RF-DETR Medium base weights | rfdetr 1.9.1 | Apache-2.0 (README table: N/S/M/L Apache, XL/2XL PML 1.0) | none in LICENSE | VERIFIED |
| PyTorch | 2.13.0+cu126 | Apache-2.0 AND BSD (expression) | Copyright (c) 2016- Facebook, Inc (Adam Paszke) | VERIFIED |
| torchvision | 0.28.0+cu126 | BSD (metadata only) | none shipped | NEEDS_REVIEW |
| transformers | 5.14.1 | Apache-2.0 | Copyright 2018- The Hugging Face team | VERIFIED |
| Streamlit | 1.62.0 | Apache-2.0 (metadata only, no licence text shipped) | none shipped | NEEDS_REVIEW |
| opencv-python-headless | 4.10.0.84 | MIT packaging + Apache-2.0 OpenCV + bundled third-party | Copyright (c) Olli-Pekka Heinisuo | NEEDS_REVIEW (bundled FFmpeg) |
| PyAV (`av`) | 18.0.0 | BSD-3-Clause | none found | NEEDS_REVIEW (bundled FFmpeg) |
| numpy, scipy, scikit-learn, joblib, Markdown, PyYAML, plotly, reportlab, safetensors | see inventory | BSD / MIT / Apache-2.0 | see inventory | VERIFIED |
| easyocr (package) | 1.7.2 | Apache-2.0 | none in LICENSE | VERIFIED |
| EasyOCR weights | downloaded at first use | not read | not read | NEEDS_REVIEW |
| xgboost | not installed | imported optionally | none | NEEDS_REVIEW |
| ViTPose-Base `usyd-community/vitpose-base-simple` | rev a93ac0c6 | Apache-2.0 (model card) | none shown | VERIFIED (training data terms not reviewed) |
| Qwen2.5-1.5B (base) | rev 8faed761 | Apache-2.0 (model card) | none shown | VERIFIED |
| Qwen2.5-1.5B-Instruct (Ollama) | digest not recorded | Apache-2.0 (HF card; Ollama page) | none shown | VERIFIED |
| Person / racket / shuttle detectors | `runs/*/checkpoint_best_total.pth` | first-party; inputs Apache-2.0 + CC BY 4.0 | n/a | NEEDS_REVIEW |
| Court keypoint model | `outputs/court_full/production_all_clips/model/best.pt` | first-party; ImageNet ResNet-18 backbone; `shuttle.v1i` data | n/a | NEEDS_REVIEW |
| Contact detector | `outputs/contact_models/contact_offline_h15_tcn_E_full.pt` | trained on BFMD | n/a | **BLOCKED** |
| Stroke classifier | `outputs/stroke_models/BFMD_offline_tcn.pt` | trained on BFMD | n/a | **BLOCKED** |
| COURTSIDE code (adapted) | 5c356f05 | MIT | Copyright (c) 2026 Jayden Lim | VERIFIED |
| ByteTrack | algorithm only | n/a | n/a | NOT_APPLICABLE (no copied code found; no line-by-line comparison done) |

**Named in the brief but not used:** RTMPose / MMPose (the pose model is ViTPose; nothing imports
mmpose), Ultralytics YOLO (not installed, not imported), and BadmintonAI-End2End (audited
read-only; nothing copied). All three are recorded as NOT_APPLICABLE so their absence is on the
record.

**OCR.** The scoreboard OCR (`src/scoreboard`) is the project's own code, using OpenCV Hershey
fonts and harvested templates. EasyOCR is used only for jersey numbers, which is identity
research.

**Fonts and icons.** No font or icon files exist in first-party folders. PDFs use ReportLab's
built-in Helvetica, a standard PDF font that is not embedded. The navigation icons are Unicode
emoji drawn by the viewer's system font.

## 3. External code adapted into the project

| Source | Where | What was taken | Licence | Notice kept |
| --- | --- | --- | --- | --- |
| COURTSIDE `jayclim/BadmintonAI` @5c356f05 | The COURTSIDE visualization package (court.py, render.py) | Drawing ideas, rewritten for this project's records | MIT, Jayden Lim | Yes: `LICENSE_COURTSIDE.txt` |
| same | `src/doubles_slots/` (assign, roles, validate) | Slot tracking logic: persistence, recovery, assignment, roles, teleport check | MIT, Jayden Lim | Only by reference in the module docstring. **Fixed in NOTICE**, which now carries the full MIT text; a copy beside the package is still advisable |
| BST `Va6lue/BST-Badminton-Stroke-type-Transformer` @fb9b310 | `src/stroke_bst/model.py` | Network definition, vendored | MIT, Jing-Yuan Chang | Yes: `LICENSE_BST.txt` |
| TemPose (inside BST) | same file | Transformer/TCN blocks | Covered by BST's MIT as distributed; original TemPose licence not verified | NEEDS_REVIEW |

COURTSIDE is recorded as adapted code because code was copied and modified. Its own README says
its YOLO and bundled ByteTrack are AGPL-3.0. Neither was copied, which was verified by the import
scan and by the package's own isolation test.

## 4. Ownership

What the evidence shows is in `docs/legal/CONTRIBUTOR_IP_REGISTER.md`. Owner decisions are in
`docs/legal/OWNERSHIP_DECISION_REGISTER.md`.

**Owner approval and legal ownership are recorded apart.** On 2026-11-10 the project owner
approved the ownership decision for the code on `main`, and said it should not remain an
active engineering blocker. `config/project_licensing.json` records this in
`ownership.owner_decision`, quoting the owner's words, with `ownership.status: OWNER_APPROVED`.
Legal ownership is recorded separately, in `ownership.legal_verification`, and is still
NOT_VERIFIED. The approval names no copyright holder, so none is shown anywhere. It creates no
signature or assignment.

`scripts/validate_licensing.py` refuses any of the following:

- an owner approval without an approver, a date and the owner's words;
- an approval missing from the decision register;
- legal VERIFIED without reviewed documents and a legal review;
- a holder in the copyright field before legal verification;
- a completed assignment with no signed document on record;
- commercial clearance claimed on owner approval alone.

In short:

- **C1, `joneswilliamaa-cpu` <joneswilliam1011@gmail.com>,** authored all 6 commits on `main`.
  The same account owns the GitHub remote. That is evidence of authorship, not of legal
  ownership.
  **Not assumed to be an employee** of `captainx.ai` or anyone else; employment status NOT
  DETERMINED. Classification: NOT_VERIFIED.
- **C2, `soorajvt` <techops@captainx.ai>,** authored 1 commit (`a14e1da`, 2026-10-07) on the
  unmerged branch `origin/sooraj-pipeline`. None of those files are on `main`, and the product
  does not run them. **Classification: EMPLOYMENT_BASED_PENDING_VERIFICATION.** Kept separate
  from C1 and from `main`.
- **AI assistance.** Four commits carry a `Co-Authored-By: Claude` trailer. Copyright in
  AI-generated code depends on the jurisdiction and on the human contribution to it.
- **No agreements on file.** No employment, institutional, client or contributor agreement
  appears anywhere in the repository.

### 4.1 C2: employment-based ownership (update of 2026-11-10)

The owner reports that C2 may be an employee of "the company" (not named). Under the Copyright
Act, 1957 (India), s. 17 proviso (c), a work made in the course of employment under a
**contract of service** belongs to the employer from creation, unless an agreement says
otherwise. If that applies, no assignment from C2 is needed, and none has been requested.

The six points the update asked to investigate, against what the repository can show:

| # | Question | Finding |
| --- | --- | --- |
| 1 | Identity and employment dates | **Not established.** `soorajvt` is a git configuration name. `techops@` is a role mailbox, which may not identify one person. No dates are recorded anywhere |
| 2 | Employment agreement and IP clauses | **None in the repository.** The employing legal entity is not identified; `captainx.ai` is a domain, not an entity |
| 3 | Created during employment? | **Not established.** The commit time (2026-10-07 17:52 +0530) is the machine's clock, not evidence of employment |
| 4 | Within assigned responsibilities? | **Not established.** The work is on this product's video pipeline, but C2's duties are not recorded |
| 5 | Commits and files | **Established from git.** One commit, `a14e1da`. New: `src/chunk_merge.py` (728 lines), `src/tests/test_chunk_merge.py` (371), `scripts/merge_chunks.py` (96), `src/aggregate_layers.py` (213). Edited: `src/unified_pipeline.py` (+3 / −191). 132 of the 133 distinct removed lines reappear in `aggregate_layers.py`, so most of that file is **C1's code, moved**, and is not C2's contribution |
| 6 | Contrary ownership agreement? | **None found.** That does not show none exists |

The documents needed, what each possible outcome means for ownership, and how to record it are
in `docs/legal/CONTRIBUTOR_IP_REGISTER.md` section 3. In short:

- If proviso (c) is established, `copyright_owner` for C2's contribution becomes the employing
  entity's registered name, after a legal review.
- If that employer is **not** the project owner, the project needs a written assignment or licence
  **from the employer** (s. 18–19), not from C2.
- If C2 was a contractor, or the work was outside the employment, proviso (c) does not apply.
  Only then is an assignment from C2 needed.

`config/project_licensing.json` holds the same classification in `ownership.contributions`.
`scripts/validate_licensing.py` refuses any of the following:

- a contribution marked VERIFIED with no reviewed documents, or with no recorded legal review;
- a copyright owner named before verification;
- an employment-based owner that is not the employing entity, or that is a bare domain;
- a contributor recorded as a presumed employee;
- a git author with no contribution record.

**Do not merge `sooraj-pipeline`** until C2's contribution is VERIFIED.

**So no copyright holder is named** in LICENSE, NOTICE, the About page or the PDFs. Each says
"Software ownership has not been verified".

## 5. Datasets

See `docs/legal/DATASET_ATTRIBUTION.md`.

**Roboflow.** All four exports state CC BY 4.0 on disk. Only the pose dataset was still listed
as CC BY 4.0 when checked online. The other three were not found by search, so they are
NEEDS_REVIEW. Two more questions sit on top of the licence:

- **Third-party content.** The court set is BLOCKED because it is made of broadcast frames. The
  other three are NEEDS_REVIEW because the source of their frames is not recorded.
- **An earlier report overstates this.** `reports/production_data_provenance.md` (2026-09-22)
  marked all four "VERIFIED, commercial use Yes". That report stays as it was, but this audit
  supersedes those two columns.

**Other corpora.**

| Corpus | Status | Why |
| --- | --- | --- |
| BFMD | BLOCKED | No licence; videos are BWF TV broadcasts. It trains the served contact and stroke models |
| Fine-Badminton | BLOCKED | **Licence conflict**: the Zenodo record says CC BY 4.0, but the LICENSE file shipped inside the package says CC BY-NC 4.0 |
| S2 Doubles | BLOCKED | No licence |
| ShuttleSet | NEEDS_REVIEW | MIT repository, broadcast footage |
| Drill corpus | NEEDS_REVIEW | CC BY 4.0 record, mostly YouTube-derived clips |

## 6. Items for legal review

1. Legal ownership of the original code on `main`. The owner approved the decision
   (D-OWN-1). The review must still confirm C1's status (individual, employee, contractor,
   student) without presuming employment, and rule out any claim from an organisation. It
   also needs the copyright holder's legal name, which the owner has not yet supplied.
2. C2's employment-based ownership (section 4.1): contract of service or for service, the
   employing entity, course of employment, contrary agreements, whether Indian law governs,
   and the wording of s. 17(c) against the official text. Only after that review is the
   `sooraj-pipeline` branch merged, if ever.
3. Copyright in AI-assisted code.
4. Whether model weights trained on CC BY 4.0 data are "Adapted Material". The project
   attributes the datasets anyway.
5. The BFMD-trained contact and stroke models. Options are a licence from the BFMD authors
   and BWF, retraining on cleared data, or withdrawal.
6. Rights in the broadcast frames behind `shuttle.v1i` and the court model.
7. Fine-Badminton's conflicting licence.
8. FFmpeg build licences in the OpenCV, PyAV and imageio-ffmpeg wheels, if the product is ever
   shipped as an installable package rather than run as a hosted service.
9. Apache-2.0 distribution duties. Any distribution must include each Apache component's
   licence and NOTICE files. Those are in the installed dist-info folders and are not
   reproduced in full in NOTICE.

## 7. What was changed in the application

- **About page.** `streamlit_app/dashboard/views/about.py` adds an "About & Legal Information"
  page to the coach dashboard. It is reached from a footer link under every page. It is
  deliberately not in the sidebar or mobile bar, whose lists are pinned by tests and by earlier
  owner decisions. It has six expandable sections and reads everything through
  `streamlit_app/services/legal_attribution_service.py`.
- **PDF reports.** Both PDF builders, the Reports page (`match_report_service.pdf_bytes`) and
  the Contact & Stroke report (`event_report_service`), now append three sections: Legal
  attribution, Dataset acknowledgements, and Third-party software and model acknowledgements.
  They also draw a wrapped legal footer, with the page number, on every page.
- **HTML fallback.** The Contact & Stroke report's HTML fallback, used only when reportlab is
  missing, does not carry the attribution. reportlab 5.0.1 is installed, so the PDF path is the
  live one.
- **The PDFs do not claim that analysis results share the software's licence.** They say the
  software licence grants no rights in the footage and does not apply to analysis results.

Backups and rollback: `outputs/stroke_classification/rollback/licensing_20261110/ROLLBACK.md`.
