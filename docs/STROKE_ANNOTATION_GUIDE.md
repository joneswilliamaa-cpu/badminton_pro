# Badminton stroke annotation guide

**For human annotators.** Taxonomy `production_9_class_v1` — nine classes, frozen.

**Where you work:** the local annotation app, `streamlit_app/manual_stroke_annotation_app.py`.
That is the authoritative surface for production stroke labels. Roboflow is connected but is
**supplementary only** — frame-level perception work (player, racket, shuttle, court). It has no
temporal annotation primitive, so no stroke label comes from there.

You are labelling **stroke events**, not frames. Every sample you see is a **31-frame window**:
15 frames before contact, the contact frame, 15 frames after. At 30 fps that is 1.033 seconds.

The final label is a people's decision. Every stroke is labelled twice, by two different
annotators working **blind**: neither sees the other's label, and nobody sees any model output.
Where the two agree, that is the label. Where they disagree, a third person, the adjudicator,
decides. **A single pass is never final.** No model, no rule engine and no automatic conversion
may overrule the final label, and nothing labels a production sample except a person.

---

## 1. The nine classes

| ID | Label | App key | Shorthand of what it is |
|---|---|---|---|
| 0 | **Smash** | 1 | steep, fast, downward attacking stroke from above the head |
| 1 | **Drop** | 2 | overhead stroke played softly so the shuttle falls into the forecourt |
| 2 | **Clear** | 3 | overhead stroke sent high and deep to the opponent's rear court |
| 3 | **Drive** | 4 | flat, fast stroke travelling roughly parallel to the floor |
| 4 | **Lift** | 5 | underarm stroke from low, sent high and deep |
| 5 | **Net Shot** | 6 | soft stroke played at the net, shuttle crosses close to the tape |
| 6 | **High Serve** | 7 | serve sent high and deep — see §3, serves have their own rules |
| 7 | **Flick Serve** | 8 | serve that starts low then flicks up quickly and flat over the receiver |
| 8 | **Low Serve** | 9 | serve just clearing the net into the opponent's front service court |

**ID is the one canonical class-to-ID mapping**, 0 to 8, from
`config/stroke_taxonomy.production.json`. The annotation contract uses the same IDs, and every
stored label carries them. **App key** is only the keyboard shortcut in the annotation app. It
is a key, not an ID: key 1 is Smash, whose ID is 0.

**These nine and nothing else.** If you find yourself wanting *Block*, *Net Kill*, *Push*,
*Kill*, *Press* or a generic *Serve*, that is a stroke outside the nine: record `UNCERTAIN` with
the reason "outside the nine classes" and say what you saw. If you want *Unknown*, *Ambiguous* or
*Unlabelable*, those map onto the review states (§5). None of them is a class.

## 2. How to judge a stroke — never from one frame

Play the window through before deciding. A smash and a clear can look **identical at the moment
of contact**; what separates them happens after. Work through all nine:

| What to look at | What it tells you |
|---|---|
| **Preparation** | the backswing and body turn before contact — is the player loading for power or softening for a placement? |
| **Player pose** | is the contact overhead, at shoulder, or below the waist? Overhead rules out lift and net shot |
| **Racket motion** | a committed fast swing vs a controlled placement. Visible only sometimes — do not invent it |
| **Shuttle position** | where the shuttle is relative to the player and net at contact |
| **Contact** | the single frame where racket meets shuttle. Confirm it is actually the contact |
| **Follow-through** | *the most discriminating cue.* A full downward follow-through says smash; a checked, softened one says drop |
| **Recovery** | how the player resets — an attacking recovery differs from a defensive one |
| **Court position** | forecourt, midcourt or rear court. Net shot needs the net; clear and lift come from deeper |
| **Rally / serve context** | **is this the first contact of a rally?** If yes, it is a serve, and §3 applies instead |

### The distinctions that actually cause errors

**Smash vs Drop vs Clear** — all three are overhead. The shuttle's path after contact separates
them: steeply down and fast (smash), gently down into the forecourt (drop), up and deep (clear).

**Drive vs Smash** — a drive travels roughly flat; a smash travels distinctly downward. If the
shuttle leaves near-horizontally it is a drive however hard it was hit.

**Net Shot vs Drop** — both land in the forecourt. A net shot is *played from* the net; a drop is
played from further back, usually overhead.

**Lift vs Clear** — both send the shuttle high and deep. A lift is played from **below**, a clear
from **overhead**.

**Lift vs High Serve — read this one carefully.** These are close to kinematically identical: both
are underarm, both send the shuttle high and deep. The project measured a `lift` scoring **1.000**
on a high serve. There is exactly one reliable separator: **a serve is the first contact of a
rally.** If the window opens a rally, it is a serve and never a lift. If a rally is already in
progress, it is a lift and never a serve.

### Numbers for orientation only

These are the thresholds the automated rule engine uses. They are marked `NOT_CALIBRATED` in
`config/stroke_decision_rules.json`, so treat them as a description of what the machine will
later measure — **not** as a checklist you must satisfy. Your eyes decide.

| Quantity | Rough bands |
|---|---|
| contact height | overhead ≥ 2.0 m · clearly high ≥ 2.4 m · low ≤ 1.2 m · net tape 1.524 m |
| shuttle speed after contact | smash ≥ 25 m/s · drive ≥ 14 m/s · soft ≤ 8 m/s |
| departure angle | steeply down ≤ −25° · gently down ≤ −8° · flat ±8° · up ≥ 15° · steeply up ≥ 35° |
| distance from net at contact | at the net ≤ 1.5 m · midcourt ≤ 4 m · rear court > 4 m |

If your judgement disagrees with these bands, **label what you see** and flag it. A disagreement
is information about the thresholds, which are uncalibrated by their own record.

## 3. Serves — the strictest rule in this guide

**There is no generic `Serve` label, and none may be created.** Every serve is assigned to
exactly one of:

- **High Serve** — high and deep, landing near the back of the service court
- **Flick Serve** — begins like a low serve, then flicks up fast and flat over the receiver
- **Low Serve** — just clears the net into the front of the service court

**Nothing is converted automatically.** `Serve → High Serve` is refused in code, as are
`Push → Drive`, `Block → Net Shot` and `Kill → Smash`. A test greps for each of those mappings.
If a reference dataset says only *"Serve"*, that sample cannot become a production serve label
without a person deciding which of the three it is.

**If you cannot confidently tell the subtype apart, choose `UNCERTAIN`.** Do not guess. A guessed
serve subtype is worse than an abstention: the abstention is visible and the guess is not.

### Confirming it is a serve at all

Two things should hold together:

1. **It opens the rally.** A serve is the first contact. Without rally-opening context, treat a
   serve-looking stroke as suspect and flag it.
2. **The contact is low.** BWF law requires the whole racket head to be below the server's hand;
   the project uses ≈1.15 m as the proxy. A contact well above that is not a legal serve, whatever
   else it resembles.

## 4. The 31-frame window

```
   frame index:  0 ............... 15 ................ 30
                 |                  |                  |
                 t-15            contact             t+15
                 15 frames       1 frame        15 frames
```

- **The contact frame must be at index 15.** Not near it — at it.
- **A window is never padded.** If the video does not have 15 frames on both sides of contact,
  the sample is incomplete. Record it as `INSUFFICIENT_EVIDENCE`, which the tool marks as an
  incomplete window, and never as a class. A padded window would present invented frames as
  measured ones.
- **A window shorter or longer than 31 frames is invalid**, and so is a window whose contact frame
  sits anywhere but the centre.

If the contact frame looks wrong to you — the shuttle has already left, or has not yet arrived —
that is a defect in the candidate, not something to label around. Flag it as
`INSUFFICIENT_EVIDENCE`.

Every accepted sample carries: `video_id`, the video's sha256 (exported as `sha256`),
`session_id` / `match_id`, `player_id` / `track_id` where available, `contact_frame`,
`start_frame`, `end_frame`, `fps`, `label`, both `annotator`s, the `adjudicator` where there was
one, `resolved_via`, `annotation_timestamp`, `annotation_status`, `rights_reference`.

## 5. When not to label

Three review states. They are **not** classes: they carry `label = null`, never enter training,
and never become a tenth class.

| State | Use it when |
|---|---|
| `UNCERTAIN` | it is a stroke, you cannot confidently name which — including a serve whose subtype you cannot resolve |
| `NOT_A_STROKE` | no stroke happens in this window: a miss, a let, a player walking, a replay, a crowd shot |
| `INSUFFICIENT_EVIDENCE` | you cannot see enough to judge — occlusion, blur, shuttle never visible, contact off-frame, wrong contact frame |

**Choosing a review state is a correct answer, not a failure.** Rejected and uncertain samples
stay in the record and remain auditable. Nothing ambiguous is silently deleted.

When `UNCERTAIN` names the classes the stroke lies between, list at least two of them, for
example between Smash and Drop.

### Names you may see elsewhere

Briefs and other tools use four more names. **They are not extra states:** the project owner
decided (2026-10-12) to keep exactly the three above and to map these onto them. The tool
converts them for you and keeps the name you chose next to the converted state, so nothing is
lost.

| name you may see | is recorded as | rule |
|---|---|---|
| `UNKNOWN` | `UNCERTAIN`, no classes listed | if you can name the classes it lies between, it is `AMBIGUOUS` instead |
| `AMBIGUOUS` | `UNCERTAIN`, listing the classes | you must name **at least two** of the nine |
| `UNLABELABLE` | `INSUFFICIENT_EVIDENCE` | — |
| `REVIEW_REQUIRED` | `UNCERTAIN` | — |

**Why not separate states?** Two buttons meaning the same thing split one decision across two
labels, so two annotators who agree would look as if they disagreed. `AMBIGUOUS` is also already
a reserved value in the project's *evidence* vocabulary (`MEASURED` / `MISSING` / `UNAVAILABLE` /
`AMBIGUOUS` / `NOT_VALIDATED`, in `src/components/shot_features.py`). There it describes a
**measurement** that was weighed and did not settle, not a person's decision. Storing it as a
human label would give one token two meanings.

## 6. Manual annotation only: two blind passes

- **No automatic classification produces a production label.** Not the rule engine, not the
  temporal classifier, not an LLM or VLM.
- **No AI-generated suggestion is ever shown while you label.** That holds for the first pass,
  the second pass and adjudication alike. A suggestion seen by both annotators would make them
  agree for the wrong reason. Every label record states what the tool showed you, and a record
  that admits a suggestion was shown is refused.
- **Two independent passes.** Each stroke is labelled by two different annotators. You never
  see the other annotator's label, and you never do both passes of the same stroke.
- **A single pass is never final.** Your label counts once the other annotator's label agrees
  with it, or once an adjudicator has decided between the two.
- **Disagreements go to an adjudicator,** a third person who did neither pass. The adjudicator's
  decision and reason are *added* to the record: both original labels stay, and nothing is
  overwritten.
- **Corrections are added too.** If you correct your own label, the correction names the label
  it replaces, and the old one stays in the history.
- **No label is imported from an external dataset by conversion.** BFMD, ShuttleSet and the drill
  corpus labels do not map onto this taxonomy, and the mapping is refused in code rather than
  approximated.
- Keyboard shortcuts never submit a label on their own; saving is always an explicit action.

## 7. Quality control — every accepted annotation

| | Check |
|---|---|
| ☐ | exactly one of the nine production classes |
| ☐ | valid 31-frame window, contact at index 15 |
| ☐ | contact frame verified by eye, not assumed |
| ☐ | source video identified by `video_sha256` |
| ☐ | source video is rights-cleared |
| ☐ | no duplicate window — same physical stroke not labelled twice |
| ☐ | player / track correct where available |
| ☐ | no unsupported class present |
| ☐ | two independent blind passes (plus an adjudication if they disagreed), each with the person's identity and a timestamp |
| ☐ | complete provenance chain intact |

### Duplicates

Two rows may describe the same physical stroke — that is what `event_key` is for, and it is
deliberately non-unique. `sample_id` identifies the row. A duplicate means the *same physical
stroke* entering the dataset twice, which inflates a class and leaks between splits. One stroke,
one approved sample.

## 8. Provenance chain

This chain must never break:

```
original video → sha256 → rights declaration → annotation → production manifest
```

Every link is checked before a sample becomes training data. A sample whose rights reference does
not resolve is refused regardless of how good the annotation is.

## 9. Export schema

Exported annotations preserve temporal provenance:

```json
{
  "video_id":          "...",
  "sha256":            "...",
  "session_id":        "...",
  "match_id":          "...",
  "player_id":         "...",
  "contact_frame":     15234,
  "start_frame":       15219,
  "end_frame":         15249,
  "fps":               30.0,
  "label":             "smash",
  "resolved_via":      "AGREED",
  "annotator":         ["...", "..."],
  "adjudicator":       null,
  "annotation_timestamp": "...",
  "annotation_status": "APPROVED",
  "rights_reference":  "..."
}
```

**`annotator`** lists the two people who did the passes. **`resolved_via`** is `AGREED` when
they agreed, or `ADJUDICATED` when the adjudicator decided; `adjudicator` is then filled in.
**`annotation_status: APPROVED`** means the label is final in that sense, never that one person
approved it. **`annotation_timestamp`** is when the label became final.

**No field is fabricated.** A value that does not exist is represented explicitly — `null` with a
recorded reason, using the project's evidence vocabulary (`MEASURED`, `MISSING`, `UNAVAILABLE`,
`AMBIGUOUS`, `NOT_VALIDATED`) — never a plausible-looking default. `player_id` is genuinely
unavailable on some samples; recording it as `null` is correct and inventing one is not.

Labels are stored in snake_case (`net_shot`, `high_serve`) and displayed in title case
(`Net Shot`, `High Serve`). The mapping is 1:1 and frozen.

---

## Current status

**No annotation is open yet.** As of 2026-10-12 there are **0 rights-cleared videos**, no
approved annotation contract and no annotator holding a labelling permission. No footage is
queued.

This guide was reconciled with the nine-class annotation contract on 2026-10-12, under the
owner's decisions: one class-to-ID mapping, the three review states with the other names mapped
onto them, and two blind passes with adjudication. What is still blocking is listed in
`reports/STROKE_ANNOTATION_GOVERNANCE.md` and `reports/STROKE_DATA_AND_TRAINING_READINESS.md`.
