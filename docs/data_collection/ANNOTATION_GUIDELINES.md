# Annotation guidelines

For annotators and the adjudicator. It says what to mark, how, and when to mark "unknown".
The file format is `evaluation/datasets/ground_truth_schema.json`; this document is the
meaning behind its fields.

**Status:** a specification. No first-party footage has been annotated with it, so it has not
been tested against real disagreements. Expect to revise it after the first pilot session.

## 1. Rules that apply to everything

1. **Mark what you can see.** If you cannot tell, mark `UNKNOWN` (or the field's "not visible"
   value). A guessed label is worse than a missing one: it becomes ground truth.
2. **Do not look at model output.** Annotate from the video only. Model predictions, overlays
   and another annotator's work must not be visible while you annotate.
3. **Work alone.** Two annotators label every evaluation video independently
   (`ANNOTATION_ADJUDICATION_WORKFLOW.md`).
4. **Frames are the unit of time.** Use frame numbers of the original file, starting at 0.
   Timestamps are derived from them and the file's frame rate.
5. **Confidence is yours.** Where a field has a confidence, use `HIGH`, `MEDIUM` or `LOW` for
   how sure *you* are. It is not a probability.
6. **Only annotate footage you have been assigned**, which is footage cleared for annotation.

## 2. Player detection

| Field | How to mark it |
| --- | --- |
| Bounding box | the tightest box around the whole visible body, including the racket arm but not the racket |
| Player id | the participant id from the session record (`P-014`). Keep it for the whole session |
| Team | in doubles, the pair (`T1`, `T2`). In singles, leave empty |
| Court side | `near` or `far` half at this frame. It changes when players change ends |
| Visibility | `FULL`, `PARTIAL` (some of the body hidden or out of frame), `HIDDEN` |
| Occlusion | what hides the player: `PARTNER`, `OPPONENT`, `NET`, `OTHER`, or none |
| Confidence | your confidence in the identity, not the box |

- Annotate **players only**. Umpires, coaches, spectators and players on other courts get a
  box with the class `NON_PLAYER`, so a detector's box on them can be scored as wrong.
- A `HIDDEN` player has no box. Record the frame range and the cause instead.

## 3. Tracking

| Field | How to mark it |
| --- | --- |
| Frame number, timestamp | from the file |
| Identity | the same player id on every frame the player is visible |
| Track continuity | a player keeps one identity through occlusions; do not start a new id |
| Entry and exit | the first and last frame the player is in the image |
| Occlusion state | per frame, as in section 2 |

When two players overlap and you cannot tell which is which afterwards, mark the identity
`UNKNOWN` from the last frame you were sure until the first frame you are sure again. Do not
resolve it by position.

## 4. Shuttle

| Field | How to mark it |
| --- | --- |
| Position | a centre point at the cork. Use a box only if the tool requires one; then the tightest box around the whole shuttle |
| Visibility | `VISIBLE`, `BLURRED` (a streak: mark its centre), `NOT_VISIBLE` |
| Occlusion | `PLAYER`, `RACKET`, `NET`, `OUT_OF_FRAME`, or none |
| Confidence | `LOW` when you are choosing between the shuttle and something like it (a light, a line) |
| Trajectory id | one id per flight from one contact to the next contact or landing |

- `NOT_VISIBLE` is a label, and it matters: it is how a detector's false positives are counted.
  Every frame gets one of the three visibility values.
- Do not interpolate. If you cannot see the shuttle on a frame, do not place it where it
  "must" be.

## 5. Racket

| Field | How to mark it |
| --- | --- |
| Bounding box | the tightest box around head and shaft, excluding the hand |
| Player association | the player id holding it |
| Visibility | `FULL`, `PARTIAL`, `BLURRED`, `NOT_VISIBLE` |
| Confidence | as above |

## 6. Court

| Field | How to mark it |
| --- | --- |
| Corners | the four outer corners of the doubles court |
| Keypoints | the line intersections listed in the schema (24 for this project's court model), each with `VISIBLE`, `OCCLUDED` (you can place it from the lines either side), or `OUT_OF_FRAME` |
| Lines | not marked separately; they follow from the keypoints |
| Singles or doubles geometry | which set of lines is in play |
| Calibration validity | `VALID` if at least the four corners and the net posts can be placed; otherwise `INVALID` with the reason |

Annotate the court once per camera position, and again whenever the camera moves.

## 7. Pose

| Field | How to mark it |
| --- | --- |
| Keypoints | the 17 COCO body joints, at the joint centre |
| Visibility | per joint: `VISIBLE`, `OCCLUDED` (hidden but you can place it), `NOT_LABELLED` (cannot place) |
| Left and right | the **player's** left and right, not the image's. A player facing away has their left on the image's left. This was the commonest error in the existing licensed pose set (about 13% mirrored) |
| Confidence | per person |

Wrists matter most for this project. If a wrist is hidden, mark it `OCCLUDED` only when the
forearm tells you where it is; otherwise `NOT_LABELLED`.

## 8. Contact

| Field | How to mark it |
| --- | --- |
| Contact frame | the frame where the shuttle changes direction on the strings. If it falls between two frames, the earlier one |
| Contact player | the player id that hit it |
| Evidence | what you saw: `SHUTTLE_DIRECTION_CHANGE`, `RACKET_ON_SHUTTLE`, `BOTH`, `SOUND_ONLY` (never sufficient alone) |
| Confidence | `HIGH`, `MEDIUM`, `LOW` |
| State | `CONTACT`, `AMBIGUOUS` (something happened, you cannot fix the frame within about 2 frames), `UNKNOWN_HITTER` (a contact is certain, the hitter is not) |

- A swing that misses is not a contact.
- A shuttle hitting the floor, the net or a body is not a contact; mark it as the rally's end
  event (section 10).
- Never infer the hitter from whose turn it should be.

## 9. Stroke

| Field | How to mark it |
| --- | --- |
| Class | **only** a class from the approved taxonomy (`config/stroke_taxonomy.production.json`). Do not add classes |
| Hitter | the player id |
| Start and end frame | from the start of the forward swing to the end of the follow-through |
| Contact frame | the contact from section 8 |
| Confidence | as above |
| Unknown | `UNKNOWN` when the stroke does not clearly fit one class |

`UNKNOWN` is expected and acceptable. Borderline cases (a flat clear or a drive, a lift or a
high serve) are exactly where forcing a label damages the ground truth. Mark `UNKNOWN` and add
a note saying which two classes you were choosing between.

The stroke taxonomy itself is governed elsewhere (`docs/STROKE_ANNOTATION_GUIDE.md` and the
taxonomy files); this document does not change it.

## 10. Rally

| Field | How to mark it |
| --- | --- |
| Rally start | the frame of the serve contact |
| Rally end | the frame the shuttle lands, hits the net and drops, or is caught or stopped |
| Ordered events | the contacts of section 8, in order |
| Winner | **only if independently known**: an umpire call, a scoreboard change you can see, or the session's score sheet. Record which |
| Outcome | `WINNER_KNOWN` with the source, or `UNCERTAIN` |

Do not decide the winner from where the shuttle landed unless the landing spot is unambiguous
and you record `LINE_JUDGED_BY_ANNOTATOR` as the source. A let is a rally with no winner.

## 11. What to do when unsure

| Situation | Do this |
| --- | --- |
| You cannot see it | mark the "not visible" or `UNKNOWN` value |
| You can see it but cannot classify it | mark `UNKNOWN` and note the candidates |
| The guideline does not cover it | stop, write the case down, and ask the adjudicator. The answer becomes a guideline change, with a version number |
| You think the footage should not have been recorded (an unconsented person in shot) | stop and tell the responsible owner; do not annotate around it |
