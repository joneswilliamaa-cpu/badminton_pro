# Contact ground truth: readiness

**For:** the project owner, future annotators and reviewers, and engineers.

**Verdict: NOT READY for validating contact detection.**

- **The labels:** human contact labels exist in quantity, but every one is single-annotator, none has been independently reviewed, and all are on rights-restricted footage.
- **What they support:** an EXPERIMENTAL, research-only evaluation (`CONTACT_DETECTION_EVALUATION.md`). They cannot support promotion.
- **The project's own bar:** `CONTACT_GROUND_TRUTH_FINAL.json` requires 2 independent reviewers with complete adjudication. That bar is not met.

Machine-readable: `outputs/contact_stroke/contact_gt_audit.json`, produced by `python scripts/contact_gt_audit.py`.

## 1. What exists, measured

| source | contacts | other events | labelled by | review | temporal form | coverage | used to fit a contact detector | rights |
|---|---|---|---|---|---|---|---|---|
| BFMD singles (`hit_inferred` + `shot_type`) | 11,301 hits, 12 matches | 973 bounces, 210 net hits | human: dataset authors, Label Studio, 1 annotation per task | none | single-frame marks (0-length ranges), 30 fps | exhaustive inside 12,477 of 12,484 events' rally intervals | **yes**: train / calibrate / test of the served detector | research only (BFMD terms; BWF video) |
| BFMD doubles (`hits_doubles`) | 5,450 hits, 7 matches | 583 bounces, 209 net hits | human, 1 annotation per task | none | single-frame marks, 30 fps | exhaustive inside Rally intervals; **211 hits fall outside any Rally interval** (the intervals are incomplete in 2 matches) | no | research only |
| High Serve contact marks (`high_serve_contact/1`) | 188 events (235 store rows; 3 events revised) | — | human: one registered reviewer | none | single frame; 25 or 30 fps per video | positives only, plus the contact-free frames before each serve | no (used only to evaluate the flight-onset rule) | broadcast, LICENSE_BLOCKED |
| external validation | 3 events (4 rows) | — | human | none | single frame | — | no | mixed |
| contact GT corpus (`outputs/contact_ground_truth`) | 66 packets, 45 events, **0 settled** | — | — | — | — | — | — | — |

**Every source validates with 0 problems** under `contact_ground_truth/1`. There is one warning: two BFMD singles hits 1 frame apart.

**Model-generated events are refused as truth** (`gt_schema.REFUSED_SOURCES`):

- the flight-onset estimate;
- the high-serve automatic suggestion;
- ShuttleSet `frame_num`;
- ShuttleSet contacts verified by flight onset, which would be circular;
- FineBadminton hit spans;
- any detector output.

## 2. Temporal representation and precision

- **Every human source marks a single frame.** The recorded resolution is 1 frame: 33.3 ms at 30 fps, 40 ms at 25 fps.
- **The annotators' own placement agreement is NOT_MEASURED:** no contact has two independent marks. So a timing error near 1 frame cannot be separated from annotation jitter, which is why timing is reported beside the annotation resolution.
- **Frame alignment was checked, and it does NOT hold everywhere.** The question: does the image a human marked as frame *f* equal the image perception labelled *f*?
  - **Every High Serve event**, decoded two ways (the annotation app's direct seek and the pipeline's seek-then-read; `scripts/contact_candidate_eval.py clock` → `outputs/contact_stroke/eval/clock_check.json`):
    - **163 CONSISTENT and 22 CLOCK_MISMATCH**, plus 3 not checked (the 3 not-visible events, excluded anyway);
    - every mismatch is on the five FineBadminton videos with timestamp gaps (0012, 0017, 0022, 0025 and 0028; OpenCV reports 24.72–24.74 fps for them): 0025 has 13, 0012 has 5, 0022 has 2, and 0017 and 0028 have 1 each. The offsets are ±1 to ±3 frames.
    - *Corrected 2026-10-10:* this line first said "the two videos"; grouping by OpenCV's two reported rates had been misread as two videos (`VIDEO_TIMESTAMP_VALIDATION.md` §3).
  - **A seeded audit sample from 6 videos** (`contact_gt_audit.json`) also compared both decodes with a sequential decode from frame 0. The four constant-rate videos are exact on all three methods. On `fb20k_0022` the app and the pipeline agree with each other but both sit one frame off a sequential count, which does not affect evaluation. On `fb20k_0025` the two disagree, by 2 frames.
  - **BFMD doubles:** on 2 rallies, the pipeline's frame equals a sequential decode.
- **Consequence, declared before the frozen evaluation:**
  - the 22 CLOCK_MISMATCH events are excluded from the High Serve headline and reported separately;
  - a mark on a variable-frame-rate video cannot be compared with perception at frame precision until the decode is made exact, for example by re-encoding to a constant rate, or by decoding sequentially in both the tool and the pipeline.

## 3. Serve contact vs `phase5b_serve.flight_onset`

**They are different events.**

- **`flight_onset`:** the first frame at which the shuttle is within 0.6 × hitter-box height of the server and then moves away (≥ 0.15 × box height, ≥ 6 px, seen in ≥ 3 of the next 4 frames). It is a **shuttle-departure estimate from detections**.
- **Against 1,151 BFMD human contacts:**
  - an estimate exists for 635 (failure rate 44.8 %);
  - 28.5 % fall within ±3 frames, and 35.5 % within ±5;
  - the median signed error is +1 frame.
- **Verdict:** it FAILED its pre-registered ≥ 90 %-within-±3 gate (`outputs/phase5g/contact_validation.json`).
- **Status:** it is never used as racket contact, and is listed as a refused source.

## 4. Uncertain, occluded, ambiguous, unobservable

**The schema carries these as states** (`observability`), never as omissions: OBSERVED, UNCERTAIN, OCCLUDED, AMBIGUOUS, UNOBSERVABLE and NOT_RECORDED.

| source | how it is recorded |
|---|---|
| High Serve | 185 OBSERVED; 3 UNOBSERVABLE (CONTACT_NOT_VISIBLE or CAMERA_CUT_AT_SERVE). The evaluation excludes these 3 together with their neighbourhood, so they are neither scored as misses nor allowed to create false contacts. |
| BFMD | no observability field exists. Every mark is OBSERVED by assumption. This is a limitation of the source, recorded rather than invented. |

**Contact role (serve or rally shot):**

- **High Serve:** marked.
- **BFMD singles:** from the human shot-type label.
- **BFMD doubles:** **derived** from order (first hit of a Rally interval = serve), and labelled as derived.

## 5. Which clips can evaluate contacts

| set | what it can measure | why |
|---|---|---|
| BFMD doubles rallies (seeded sample of 35 eligible rallies) | precision, recall, false contacts per minute, false contacts at bounces and net hits, timing | exhaustive inside the rally interval. Eligibility (declared before perception): ≥ 2 hits inside; no labelled hit within 60 frames outside the interval; no replay or challenge overlap; ≤ 600 frames |
| High Serve marks | serve recall, serve timing, and false contacts in the contact-free pre-serve frames | positives only after the serve: the opponent's return is unlabelled |
| BFMD singles | in-domain reference only | it trained the detector; not independent |

## 6. Schema and adapter

**`contact_ground_truth/1`** (`src/contact_events/gt_schema.py`) is an adapter target. The source contracts are untouched: `high_serve_contact/1`, `external_validation_ground_truth/1`, the BFMD exports and the contact GT corpus.

**Every record carries:**

- labeller type and review level;
- temporal resolution and observability;
- coverage kind and interval;
- rights usage;
- a revision.

**The validator rejects:**

- duplicates and inconsistent timestamps;
- missing videos and frames beyond the video;
- vocabulary errors;
- sides without an origin;
- out-of-interval frames;
- model-made records.

**The adapters write nothing back** and pseudonymise annotator ids; no e-mail address reaches a record (test 06).

## 7. What would make it ready

1. **Two independent annotators plus an adjudicator** for contact labelling. `config/reviewer_registry.json` has no contact scope, and the identity GT team is also unformed.
2. **Rights-cleared, consented footage**, or an owner decision that research-only evaluation is acceptable for a stated purpose. Production promotion would still need the former.
3. **A labelling pass over the existing contact GT corpus packets** (66 packets, 45 events). The workflow exists (`scripts/contact_gt_workflow.py`); only people are missing.
4. **Locking the promotion policy thresholds**, all currently null (`CONTACT_PROMOTION_POLICY.json`), and then the one-time frozen evaluation.
