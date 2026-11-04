# Contact ground truth and data governance

**For:** the project owner, and the people who will annotate, adjudicate and approve footage.

**Date:** 2026-10-11.

**Status: workflow IMPLEMENTED; evaluation data BLOCKED.**

- **What exists:** the code that validates, compares, adjudicates and freezes human contact labels, plus the manifest checks that refuse unlicensed, unconsented or previously-used footage.
- **What does not exist:**
  - a label;
  - a declared video;
  - a second registered reviewer.
- **What the agent did not do:** create, infer or fill in any label, rights record or reviewer.

## 1. Prerequisites, checked today (read-only)

| prerequisite | required | today | source |
|---|---|---|---|
| rights and consent per video | a declaration by the person who obtained the footage, a rights basis, **consent from every depicted player**, a permitted use including `EVALUATION`, and who declared it | **0 declarations** | `config/footage_rights_declaration.json` |
| annotators | 2 distinct people, ACTIVE, with scope `contact_annotation` | 1 reviewer registered, **0 with a contact scope** | `config/reviewer_registry.json` |
| adjudicator | a third person, scope `contact_adjudication`, who annotated none of the passes | **0** | same |
| footage never used before | no registry or content-hash match | 53 registered videos indexed by content hash; none may enter the held-out set | `registered_video_hashes.json` |
| data-usage registry | append-only, chain verifies | 6 entries, chain **OK** | `outputs/contact_stroke/data_usage_registry.jsonl` |
| frozen manifest | `contact_evaluation_manifest.json`, validated | **absent** | `contact_evaluation_dataset_check.py` → `BLOCKED` |
| authorised acceptance criteria | your record | **absent** (plan v1 says `PROPOSED`) | `CONTACT_INDEPENDENT_EVALUATION.md` §1 |
| authorisation to consume the held-out set | your record | **absent** | same |

**The rule the brief sets has been applied:** the prerequisites are missing, so the workflow is implemented and the evaluation is `BLOCKED`.

## 2. The workflow (`contact_annotation_workflow/1`)

**Module:** `src/contact_events/annotation_workflow.py`. It combines labels that people made, and **creates none.**

**One label per marked event** (`contact_reference_label/1`):

| field | meaning |
|---|---|
| `video_sha256`, `annotator`, `pass` (1 or 2), `protocol_version` | provenance. The annotator is a reviewer id from the registry |
| `kind` | `CONTACT`, `UNOBSERVABLE_CONTACT` (a hit happened but cannot be placed: off-frame or across a cut) or `NOT_SURE` |
| `t_s` | presentation time in seconds, from `frame_timeline/1`. **Never a frame index alone** |
| `frame_index` | the decoded frame the annotator saw, kept separate from `t_s` |
| `uncertainty_s` | the annotator's own ± bound |
| `visibility` | `VISIBLE`, `PARTIAL`, `OCCLUDED` or `OUT_OF_FRAME` |
| `camera_cut_near` | a cut inside the contact's evidence window |
| `missing_evidence` | for example `SHUTTLE_NOT_VISIBLE`, `RACKET_NOT_VISIBLE`, `HITTER_NOT_VISIBLE` |
| `hitter` | `PERSON_BOX` (a box the annotator draws, blind to tracker ids), `UNSURE` or `NOT_VISIBLE`, with an optional side |

**The steps (all frozen rules):**

1. **Two blind passes** by different annotators.
2. **Agreement** (`agreement`): one-to-one matching, greedy by smallest time difference, within 166.7 ms.
   - **On time:** a matched pair agrees when |Δt| ≤ half the tolerance.
   - **On the hitter:** when the two boxes have IoU ≥ 0.5, or both gave the same non-box answer.
   - **Reported:** an event-level agreement F1, alongside the counts.
3. **Adjudication queue** (`adjudication_queue`): every event found in one pass only, every time or hitter disagreement, and every `UNOBSERVABLE` / `NOT_SURE` event.
   - A fully agreeing pair is accepted without adjudication (time = the mean of the two), and **that is recorded per label**.
4. **Adjudication** (`apply_adjudication`) is **refused** in two cases:
   - when the adjudicator is one of the annotators;
   - when any queued item has no decision.
5. **Freeze** (`freeze`): sha256 of each pass and of the adjudicated reference, for the manifest.

**Tested:** `tests/test_contact_production_pipeline.py` test 12 covers label validation, agreement, every queue reason, refusal of a conflicted adjudicator and of a partial decision set, and hash determinism.

**Not built:** the annotation **tool** (the screen where a person marks events and draws hitter boxes on PTS-timed frames). The existing annotation apps on 8531 and 8533 are stroke- and serve-specific. A contact tool is required before anyone can annotate.

## 3. What an evaluation manifest must carry, per video (`evaluation_manifest.validate`)

**Rights:**

- `declaration_ref`, `basis`, `consent_ref`, `permitted_use ∋ EVALUATION`, `declared_by`.
- **A licence never stands in for participant consent.**

**People:**

- two annotators and a distinct adjudicator;
- each ACTIVE in the registry, with the right scope.

**Provenance:**

- the content sha256 and a pseudonymous group;
- the decoder and its version, the timebase (`PTS` or `INDEX_OVER_FPS`), the timing class, nominal fps and frame count;
- camera cuts, with the detector version;
- the scored intervals and the discipline.

**Timing:** a VFR or gapped video must be scored on PTS (`VFR_REQUIRES_PTS`).

**Partition:**

- `TRAIN`, `DEV` or `HELDOUT`, by group (match or source), never by clip;
- a group in two partitions is refused;
- a held-out video with **any** prior use is refused, including one whose content hash matches a registered video under another name.

**Doubles:** hitter labels on every contact used for attribution (`DOUBLES_ATTRIBUTION_NEEDS_HITTER_LABELS`).

**Hashes:** each pass, and the adjudicated reference.

**Templates:** a manifest marked `template` is never accepted.

## 4. Consumed and restricted data (what must never be the independent set)

| data | status | why |
|---|---|---|
| BFMD doubles, 30 units | `CONSUMED_FINAL_TEST` | spent by the 2026-10-10 final test (`final_runs.jsonl`, sha `fd7900c2…`, unchanged) |
| High Serve (FineBadminton), 181 units | `CONSUMED_FINAL_TEST` | same |
| BFMD singles, 12 matches | `DETECTOR_TRAINING` | the served detector learned from them |
| BFMD doubles, 31 units; the 4 held-out singles videos | development | read this round and before; the harness's `dev` mode only |
| all BFMD and BWF footage | **research-only, `LICENSE_BLOCKED` for production** | the dataset's own terms; the video belongs to BWF |

**Nothing was uploaded.** A Roboflow connector is available in this session, and no footage, frame or label was sent to it or to any other service. Uploading BFMD or BWF footage would be redistribution.

## 5. Splits

**Partition rules:**

- **By source group**, never by clip: several rallies of one match are one group.
- **Singles and doubles** are each represented in DEV and HELDOUT; the per-discipline result is always reported.
- **HELDOUT** is touched once, by `scripts/contact_evaluation_harness.py final`, after your authorisation.

**Recording use:** every use is appended to the data-usage registry, whose hash chain makes a silent re-use detectable.

## 6. The dataset and training plan (required because the false-contact target is not met)

**The gap:** on development data, no arm gets below 4.7 false contacts per scored minute against the proposed 2 (defect D4, CRITICAL). The per-shot court and the evidence rules together already remove what they can: G cuts the rate from 11.5 to 4.8 per minute. **The rest has to come from the model.**

**Nothing below was done this round.** No training, no calibration, no threshold change.

1. **Find out what the false contacts are**, on development units only. Classify each one as:
   - a real contact outside the timing tolerance;
   - a second report of one contact;
   - shuttle flight with no hit;
   - a swing without a hit;
   - dead-ball handling between rallies.
   That split decides between a timing fix, hard-negative data, or a different decision rule.
2. **Collect rights-cleared footage**: owned or commissioned recordings with consent from every player, singles and doubles, several venues and camera positions, uploads similar to what coaches send.
3. **Annotate with the workflow above**, adding **explicit `NO_CONTACT` intervals**: shuttle flight, feints, net cords, racket swings without contact, and between-rally handling. The served detector has never been trained on rights-cleared negatives.
4. **Split by session:** TRAIN / DEV / HELDOUT.
5. **Train and calibrate on TRAIN and DEV only.**
   - Fine-tune or retrain the contact head on the v2 feature contract.
   - **The current checkpoint stays the arm-A baseline.**
   - Any threshold is set on DEV and frozen before HELDOUT is opened.
6. **Run the independent evaluation once**, with all arms.

**Licensing of the served detector.** The checkpoint was trained on BFMD singles, which are research-only. This is part of the production audit's existing licence finding, and a rights-cleared retraining resolves it too.

**How many sessions** (planning estimate, not a requirement).

- **What sets it:** the between-session spread, not the number of contacts.
- **How it was estimated:** with development spreads (SD across groups: singles recall 0.11, doubles precision 0.11, doubles recall 0.13), applying a t-interval to session means.

| target | development point estimate | sessions needed for the lower bound to clear |
|---|---|---|
| singles recall ≥ 0.70 | 0.82 (G) | about **6–8** singles sessions |
| doubles precision ≥ 0.80 | 0.84 (G) | about **28** doubles sessions |
| doubles recall ≥ 0.70 | 0.61 (G), 0.74 (B) | **not reachable with G**; about 50 with B |

**Plan v1's dataset minimum** (60 contacts, 60 non-contacts, 4 clips) is a **floor**. On these spreads it cannot produce a lower bound of 0.80 unless precision is near-perfect.

**These estimates assume development performance carries over.** BFMD is broadcast footage, and coaches' uploads are not, so it may well not.

## 7. Owner actions, in order

1. **Footage:** declare rights-cleared, consented footage (`config/footage_rights_declaration.json`). Only the person who obtained it can do this.
2. **People:** register two annotators and an adjudicator with scopes (`config/reviewer_registry.json`).
3. **Tool:** approve building the contact annotation tool. Its back end is this workflow.
4. **Criteria:** authorise the acceptance criteria, including how "per minute" is read (`CONTACT_INDEPENDENT_EVALUATION.md` §5).
5. **Annotate, adjudicate, freeze, manifest.** The dataset check must report `READY_FOR_INDEPENDENT_EVALUATION`.
6. **Authorise** the single held-out run.
