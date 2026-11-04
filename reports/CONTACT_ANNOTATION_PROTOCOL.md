# Contact annotation protocol, version 2

**For:** the project owner, future contact annotators and the adjudicator, and the engineers who build the tool.

**Version:** `contact_annotation_protocol/2`. It extends `ANNOTATION_PROTOCOL_CONTACT.md` (`annotation_protocol/1`) and keeps its unit, its decision vocabulary, its blind-annotation rule and its adjudication rule. Where v1 said "absent today", v2 says what to do.

**Status: written, not in use.**

- **People:** no contact annotator or adjudicator is registered (`config/reviewer_registry.json` has no contact scope).
- **Footage:** no footage has rights and participant consent for this use.
- **Labels:** none exists under this protocol.

## 1. What a contact is

**A racket–shuttle contact** is the instant the racket (strings, frame or handle) touches the shuttle, by any player, anywhere on court. This includes:

- mishits and frame shots;
- contacts that do not clear the net;
- the serve.

**Not a contact:**

- the shuttle striking a body, the net, the floor or a post (v1);
- a swing that misses (`NO_CONTACT`, v1);
- a player picking the shuttle up or passing it between rallies (outside any scoring interval).

**The contact frame** (v1's `peak_frame`, the frame matching uses) is the **first frame whose image shows the shuttle touching or overlapping the racket head**. If no frame shows it, because the contact fell between frames, it is **the last frame before the shuttle is visibly on its new trajectory**. In that case the timing certainty must be marked (§3).

**Serves need extra care.** The contact is the racket meeting the shuttle, **not**:

- the moment the server releases the shuttle;
- the frame the shuttle first appears in flight.

**Do not use a flight-onset estimate.** `phase5b_serve.flight_onset` is a shuttle-departure estimate that failed its validation (28.5 % within ±3 frames). It is never shown and never used.

**Do not infer a contact from the trajectory that follows it** (v1). That inference is what the detector does; a label made that way would be a prediction.

## 2. Exhaustive intervals

Before marking contacts, the annotator marks each **scoring interval**: a rally, from the serve's preparation to the shuttle coming to rest.

Inside a scoring interval, **every** contact must be labelled. An unlabelled moment inside an interval asserts that no contact happened there. This is what lets a detection inside an interval be counted as a false contact.

**Interval rules:**

- Contacts outside every interval are not labelled and never scored.
- An interval that cannot be completed (the rally leaves the frame, a replay cuts in) is marked `INCOMPLETE` and excluded from false-contact scoring.

This closes the gap measured in BFMD doubles, where 211 hits fall outside any marked rally interval.

## 3. What each event records

| field | values | notes |
|---|---|---|
| decision | `CONTACT`, `NO_CONTACT`, `AMBIGUOUS`, `UNAVAILABLE` | v1 vocabulary, unchanged |
| contact frame | frame index plus presentation time (§4) | required for CONTACT; optional for AMBIGUOUS |
| visibility of the contact moment | `CLEAR`, `PARTIAL`, `NOT_VISIBLE` | NOT_VISIBLE implies UNAVAILABLE |
| occlusion source | `NONE`, `PLAYER`, `NET`, `RACKET`, `OUT_OF_FRAME`, `CAMERA_CUT`, `MOTION_BLUR` | several allowed |
| shuttle visibility at contact | `VISIBLE`, `BLURRED`, `NOT_VISIBLE` | a recorded label, independent of any detector |
| timing certainty | `EXACT_FRAME`, `WITHIN_1`, `WITHIN_2`, `WORSE` | `WORSE` implies AMBIGUOUS |
| role | `SERVE`, `RALLY_SHOT` | the first contact of an interval is the serve; marked, not derived |
| hitter side | `NEAR`, `FAR`, `UNSURE` | court half, not a person |
| notes | free text | never a model's output |

**No stroke type is asked for.** Contact labelling and stroke labelling are separate passes; a stroke label is not needed to place a contact.

## 4. Timestamp and frame provenance

**Every frame the tool shows** is decoded by the authoritative timebase (`src/contact_events/timebase.py`, `video_timebase/1`):

- **frame index** = 0-based presentation order;
- **time** = the frame's presentation timestamp;
- **the image** = `exact_frame`, which matches by pts after a keyframe seek.

**OpenCV `CAP_PROP_POS_FRAMES` must not be used** unless `verify_opencv_seek` passed for that video. It is inexact on variable-frame-rate files, and 22 High Serve marks are affected (`VIDEO_TIMESTAMP_VALIDATION.md`).

**Every label stores:**

- the video sha256;
- the frame table's sha256;
- the frame index, pts and time base, and presentation time in seconds;
- the decoder and its version;
- the tool version and the protocol version.

**Perception for evaluation** must use the same frame table: the same index means the same pts means the same image.

## 5. Process

1. **Two independent annotators** label every scoring interval and every contact in it.
   - **Blind to model output** (v1): no candidate list, no detection overlay, no confidence, and **no automatic suggestion**. The v1-era High Serve tool showed one, labelled as failed. That is not allowed under v2.
   - **Blind to each other:** neither sees the other's labels.
2. **Disagreement** is any of:
   - a different decision label;
   - contact frames more than 1 frame apart;
   - visibility differing by more than one level;
   - a contact present in one set and absent from the other.
3. **The adjudicator** settles every disagreement, citing the protocol clause relied on and recording a reason. **The two original labels are never overwritten** (v1). The adjudicated label is a third record.
4. **Agreement is measured and reported before any evaluation:**
   - contact-frame agreement within ±1 and ±2 frames;
   - Cohen's κ on the decision labels;
   - share of contacts found by only one annotator.
   - The measured ±1/±2 agreement becomes the recorded **annotation tolerance**. v1 left this "absent today"; a model timing error smaller than it measures the annotators, not the model.
5. **Calibration of annotators first:** both annotators label a CALIBRATION subset, agreement is measured, and the protocol is clarified if needed. Only then is FINAL_TEST labelled. FINAL_TEST is never used to train annotators.

**People.** The roles need **three different registered people**:

- two with a `contact_annotation` scope;
- one with `contact_adjudication`, who is neither annotator.

**None exists today.** The registry enforces distinct people, and nothing in this work registered anyone.

## 6. Consent and footage use

**Recorded per source, separately from label correctness:**

- the rights basis for the footage;
- **participant consent from every depicted player** for this use (a licence cannot convey it; memory `participant-consent-blocker`);
- the owner's confirmation of footage use.

**Research-only footage stays research-only.** BFMD and FineBadminton can never yield production validation, however well they are labelled.

## 7. Splits

- **Unit:** the whole source video (recording session). Assigned by a seeded hash of its sha256 **at intake, before any label or perception exists**.
- **CALIBRATION (about 40 %):** annotator calibration, threshold and abstention-rule fitting, harness debugging.
- **FINAL_TEST (about 60 %):** sealed by hash at intake and read once by a logged run.
- **Excluded:** every unit already in the data-usage registry (`outputs/contact_stroke/data_usage_registry.jsonl`):
  - the 12 BFMD singles matches (DETECTOR_TRAINING);
  - the 7 BFMD doubles matches (development / consumed);
  - the FineBadminton High Serve windows (consumed).

## 8. Coverage targets for the new collection

These are design targets for interpretable strata. The acceptance bar's own dataset minimum (`CONTACT_NEXT_EVALUATION_PLAN.md`) still applies.

| stratum | target in FINAL_TEST |
|---|---|
| independent recording sessions | ≥ 8, no session > 20 % of contacts |
| adjudicated contacts | ≥ 300 |
| doubles matches | ≥ 4 |
| serves | ≥ 60, of which High Serves ≥ 30 |
| occluded or partly visible contacts | ≥ 30 |
| camera-cut windows (broadcast) | ≥ 20 |
| sources below 720p (phone, club camera) | ≥ 2 |
| shuttle visibility at contact: VISIBLE / BLURRED / NOT_VISIBLE | ≥ 30 each where the footage allows |
| fixed-camera amateur footage and broadcast | both present |

## 9. Tooling: what exists and what does not

| piece | state |
|---|---|
| label schema `contact_ground_truth/1` plus validation | exists (`src/contact_events/gt_schema.py`); v2 maps to `review_level` DOUBLE_INDEPENDENT / ADJUDICATED |
| authoritative timebase | exists (`src/contact_events/timebase.py`), tested on synthetic CFR and VFR video |
| blind packet workflow (v1) | exists (`scripts/contact_gt_workflow.py`, 66 packets, 0 settled) |
| a v2 annotation tool (PTS decoding, two blind passes, interval marking, adjudication view) | **not built**. The existing High Serve tool decodes with OpenCV seeks and shows a suggestion, so it does not meet v2 |
| registered annotators and adjudicator | **none** |
| consented footage | **none** |
