# Four-player stroke annotation app

A standalone tool for a **person** to mark doubles stroke events in a badminton video. Each event records:

- the contact frame;
- who hit (match-local slot A, B, C or D);
- the stroke.

A second, different person reviews it.

AI outputs that already exist in the project can be shown as read-only suggestions. They never fill in the hitter or the stroke, and they never confirm or verify anything.

| | |
|---|---|
| Location | `four_player_annotation/` (separate from the pipeline, the dashboards and `streamlit_app/`) |
| Port | 8535 |
| Record schema | `four_player_stroke_annotation/2` (adds separate hitter and stroke uncertainty and the guidance version) |
| Export schema | `four_player_stroke_annotation_export/2` |
| Storage | SQLite, `four_player_annotation/data/annotations.sqlite` (git-ignored) |
| Models | none: the app loads no model, opens no checkpoint, runs no inference and trains nothing |
| Hitter ground truth | a separate page, `hitter_truth_app.py` (port 8536): blind hitter boxes in two independent passes plus adjudication, for the frozen attribution protocol. See section 4b. |

**What it cannot do today.** Every real video in the project is refused by the project's rights gate. The records that would clear one do not exist yet:

- a rights decision;
- a consent declaration;
- a permission grant;
- an approved annotation contract.

No owner-approved doubles taxonomy exists either. So every export is training-ineligible, and a training-ready export is refused. The app does not work around any of this.

A **synthetic demo** shows the whole workflow, using generated footage and a temporary rights world outside the repository.

---

## 1. Install and launch

Nothing new is installed. The project's `.venv313` already has everything:

- Streamlit 1.62;
- OpenCV 4.10 (headless);
- PyAV 18;
- Pillow;
- pandas;
- SQLite.

From the repository root:

```powershell
.venv313\Scripts\streamlit.exe run four_player_annotation/app.py --server.port 8535
```

Then open http://127.0.0.1:8535.

**Launch from the repository root.** Streamlit then applies the project's `.streamlit/config.toml`, which binds to the loopback address only. The page is then unreachable from other machines.

**Always pass `--server.port 8535`.** That file's default port, 8501, belongs to the main dashboard.

Settings live in `four_player_annotation/config/app_config.json`. To use another configuration file, set `FOUR_PLAYER_ANNOTATION_CONFIG`.

**The synthetic demo world** is built in `%TEMP%\four_player_annotation_demo`; set `FOUR_PLAYER_ANNOTATION_DEMO_DIR` to move it.

The app **refuses** to build a demo world inside the repository. This is deliberate: a governance log written inside the working copy is automatically recorded ("anchored") in the user's real audit-anchor journal in `%LOCALAPPDATA%\badminton_pro\audit_anchors`. Synthetic records must never reach that journal.

## 2. Inputs

### Videos

The video list is built from two places:

- the video named by each analysis summary in `outputs/analysis/`;
- the files in `outputs/uploads/`.

"Other file..." accepts any path.

**The file's identity is the sha256 of its bytes.** Every rights record uses that same key. The file name and folder are never identity, and never evidence of permission.

### AI outputs (read-only)

The app reads the perception pipeline's existing outputs and never writes to them:

- `outputs/analysis/<session>.json`: the summary (`session_id`, `video`, `frames`, `jsonl`);
- `outputs/analysis/<session>.jsonl`: one record per frame.

| field | used for |
|---|---|
| `frame_index` | the frame the record belongs to (0-based) |
| `timestamp_seconds` | checked against the video's own timestamps (drift of more than half a frame is reported) |
| `players[]` | `local_track_id`, `bbox` [x1, y1, x2, y2], `provenance` (`detected` / `recovered` / `predicted`), `pose.keypoints` (17 COCO points with confidence): drawn as overlays |
| `shuttle` | `bbox`: drawn as an overlay |
| `shot` | the camera shot; a change is shown as a camera-cut warning |
| `experimental_analytics.contact_event` | AI contact candidates (`event_key`, `peak_frame`, `start_frame`, `end_frame`): may be imported as DRAFT events |
| `video_id` | contains player names: never displayed and never stored |

**Validated, never repaired.** An invalid part of a record is left out and counted. Examples:

- a non-finite or inverted box;
- a negative frame;
- a duplicated frame;
- a malformed keypoint list.

The UI shows the counts.

**Alignment.** Before use, the AI outputs are checked against the video:

- whether the summary names this exact file (by sha256);
- whether any frames lie beyond the video;
- the timestamp drift.

The result is ALIGNED, MISALIGNED or UNVERIFIED, and it is shown before any suggestion.

**Warnings per window around the current frame:**

- missing records;
- a duplicated track id;
- a camera cut;
- predicted boxes;
- overlapping players;
- tracks starting or ending;
- implausible jumps (more than half a box height per frame);
- no shuttle.

These mark where a tracker id is likely to have switched people.

### Video timing

Frame ↔ time mapping uses the project's container-timestamp table and frame-exact decoder (`src/contact_events/timebase.py`). OpenCV seeking is not used because it lands on wrong frames for some files. Variable frame rates and gaps are handled, and an event's `contact_time_s` is the container timestamp of its frame.

## 3. Rights and permissions (the project's own gates, reused)

The app adds no permission mechanism of its own. Every check below calls existing project code. **The gate re-runs on every page update and before every write**, so a decision revoked after the video was opened takes effect at once.

| question | answered by |
|---|---|
| may this video be annotated? | `src/stroke_temporal/data_readiness.validate_candidate`, intended uses `storage` + `annotation`. Annotating means holding the bytes, so the rights decision must name `storage` too |
| may its labels be used for training? | the same gate, uses `storage` + `annotation` + `training` (checked at export only) |
| is the rights reviewer independent? | added on top of the gate, and it can only make the verdict stricter: whoever cleared these bytes' rights may not be assigned to annotate or adjudicate them (`RIGHTS_REVIEWER_IS_ASSIGNED_TO_THIS_VIDEO`) |
| may this person annotate? | `src/stroke_temporal/governance.Governance.effective`: `STROKE_ANNOTATE_PASS_1` or `_PASS_2`, **and** listed as an annotator of this video |
| may this person review? | `STROKE_ADJUDICATE`, **and** the assigned adjudicator of this video, **and** not the event's annotator or confirmer |

**Withdrawn consent fails the gate** (`CONSENT_WITHDRAWN`). The consent record withdraws a participant by setting their consent reference to `WITHDRAWN` with a date. The gate used to read that as a signed-document reference; it was repaired on 2026-10-21.

**The bytes are re-read** when you press **Check rights for this video** and whenever a video is opened. A page update uses the cached hash, which changes whenever the file's size or modification time does.

**How the gate's input is built.** The same way `scripts/stroke_data_readiness.py` builds it:

- **From the project's records:** the source family (the content-hash index, then the rights registry, then the uploads folder, otherwise "unregistered local file").
- **From an optional owner candidate list,** `four_player_annotation/config/owner_candidates.json`: the facts no record can know. This file is written only by the project owner, never by this app. It is absent today.
  - The owner list cannot re-label footage whose source the project's records already know.
- **Anything neither supplies stays empty, so the gate blocks.** An error while reading the records also blocks (`RIGHTS_GATE_ERROR:<type>`).

**On refusal**, the app decodes no frame. It shows a read-only **authorization checklist** (`authorization.py`), described in §3a.

**The typed reviewer id is only a claim.** The project's permission ledger decides what that id may do. The app has no login; see Limitations.

The owner candidate list uses the format `scripts/stroke_data_readiness.py --manifest` reads (illustration only):

```text
{"candidates": [{
   "content_sha256": "<64 hex characters>",
   "session_id": "<consent session id from the consent declaration>",
   "group": "<match id, e.g. club_2026_10_01_m1>",
   "reviewers": {"annotators": ["<id>", "<id>"], "adjudicator": "<id>"},
   "near_duplicate_check": {"method": "<...>", "result": "NONE_FOUND"},
   "annotation_contract_version": "<the approved contract's version>"}]}
```

Listing a video there clears nothing by itself. The gate still requires all of these:

- a `RIGHTS_CLEARED` decision for those exact bytes;
- a complete consent declaration;
- an approved annotation contract;
- the people's permissions.

### 3a. The authorization checklist and the path to authorization

For each check, the checklist shows:
- the gate's status;
- an approval state (only where the records support one);
- what is missing, in plain words, with the gate's reason code;
- who must supply or approve it.

It also shows where the source identity comes from, the fingerprint, and whether the rights declaration is **verified** (a current decision names it) or still a **claim**.

For a cleared video, the checklist is behind the **Show the authorization checklist** switch.

| state | meaning |
|---|---|
| `MISSING` | no record exists |
| `PENDING_REVIEW` | a record exists but needs a person's review or a fresh decision: an unreviewed declaration, a stale or invalidated decision, consent not `COMPLETE`, a contract approval for other bytes or by a revoked approver |
| `APPROVED` | the gate passed the check; never because something was submitted |
| `REJECTED` | a record refuses the use: a REJECTED or LICENSE_BLOCKED decision, a forbidden use, withdrawn consent, a refused rights basis, the rights reviewer assigned to the video |
| `EXPIRED` | a permission's `effective_until` has passed (the only expiry any record carries) |
| `BLOCKED` | anything else: malformed, contradictory, unauthorised, a broken chain |

**Nothing on the checklist records anything.** Each open item names the project's existing procedure, with this video's sha256 filled in. The person named records it on the project host:

| requirement | who | procedure |
|---|---|---|
| rights declaration | the person who obtained the footage | an entry keyed by the sha256 in `config/footage_rights_declaration.json` |
| consent and collection context | the holder of the signed consent documents | an entry per session in `config/first_party_recording_consent.json` |
| rights review | a `DATASET_RIGHTS_REVIEW` holder (granted only by `PROJECT_OWNER`), not assigned to the video | `python scripts/stroke_annotation_governance.py rights-decision --sha256 <sha> --decision RIGHTS_CLEARED --reviewer <id> --evidence <ref> --uses storage,annotation --declaration-sha256 <sha> --confirm` |
| people | `PROJECT_OWNER` | identities in `config/reviewer_registry.json`; `... grant --reviewer <id> --permission <P> --authorised-by PROJECT_OWNER --reference <ref> --confirm` |
| annotation contract | an `APPROVING_AUTHORITY` holding `STROKE_CONTRACT_APPROVE` | `... approve-contract --approver <id> --reference <ref> --confirm` |
| session link, assignment, near-duplicate check, contract version | `PROJECT_OWNER` | the owner candidate list above |

The app never runs these. It has no login, so a typed id is only a claim and could never approve anything. The full account is in `reports/RIGHTS_AUTHORIZATION_REPORT.md`.

## 4. Using the app

### 4.1 Choose the data and yourself

In the sidebar, under **Data**, choose **Project data (rights-gated)** or **Synthetic demo — practice only**, and type your pseudonymous reviewer id.

### Practice mode (synthetic demo)

Use it to practise while real footage is not cleared. When a real video is refused, the page itself points here.

1. Under **Data**, choose **Synthetic demo — practice only**. A red **SYNTHETIC DEMO — PRACTICE ONLY** banner appears in the sidebar and at the top of the page.
2. Type a demo reviewer id:
   - `ann1` or `ann2` annotate;
   - `adj1` reviews;
   - `ann3` has a permission but no assignment to the video, so it is refused.
3. Press **Check rights for this video**. The demo's own gate says PASS for annotation (and FAIL for training).
4. Step frames, create events, choose a hitter (A–D) and one of the seven draft labels. No label is pre-selected. Then tick both confirmations and press **Save and submit for review**.
5. Switch the id to `adj1` and approve the event in the **Review** tab.

What keeps practice separate:

- **Only the demo video can be opened.** The demo offers no "Other file...". Its gate refuses any other bytes before reading a record (`DEMO_GATE_CLEARS_ONLY_THE_SYNTHETIC_DEMO_ASSET`). The real gate never clears the demo video either.
- **Choosing the demo changes nothing about any real video.** Its rights records are read, never written, and stay exactly as they were.
- **Practice records stay in a demo-only store,** `%TEMP%\four_player_annotation_demo\store.sqlite`, opened in `SYNTHETIC` mode. They are marked `synthetic: true`. The real store refuses them, and they refuse it.
- **Practice exports are labelled as such.** They go to a `practice_export_...` folder, with manifest purpose `SYNTHETIC_DEMO_PRACTICE_ONLY_NOT_ANNOTATION_OR_TRAINING_DATA`. Every record is training-ineligible (`SYNTHETIC_DATA_IS_NEVER_TRAINING_DATA`), and a training-ready request is refused.
- **The demo's three AI contact candidates are synthetic examples.** Each carries `SYNTHETIC_DEMO_EVENT_NOT_A_CONFIRMED_CONTACT` and no hitter or stroke. The demo contains no ground-truth labels.
- **To start practice over,** stop the app and delete `%TEMP%\four_player_annotation_demo`. It is rebuilt on next use.

**Blind mode:** turn **Show AI outputs** off. This hides every overlay and suggestion. Each event records whether AI outputs were visible while it was created or edited (`ai_suggestions_shown`).

### 4.2 Video and rights

1. Pick the video and press **Check rights for this video**. This hashes the whole file. Press it again to re-read the bytes.
2. If the gate refuses, the page shows the source panel and the authorization checklist (§3a), then stops. No frame is decoded.
3. If it passes, the page shows:
   - whether you may annotate and/or review;
   - the frame count, fps, duration and timing class;
   - the alignment of the chosen AI outputs.

### 4.3 Navigating frames

The controls below all move one shared position (`navigation.py` holds the pure helpers):

- **Timeline:** a strip under the frame shows candidate moments (orange, top half), events (blue, bottom half) and the current frame (red). Drag the slider under it to scrub.
- **Frame stepping:** ±1 and ±N buttons (N is set in the sidebar), plus a frame number box.
- **Play / Pause:**
  - **Play** shows the next 0.5–5 s of frames at 0.25x, 0.5x or 1x, and stops on the last one. The browser may draw the frames more slowly than the speed you chose.
  - **Pause** stops a running playback on the frame it reached. The step buttons and **Previous / Next candidate** also continue from that frame.
- **Timestamps:** the frame number and its time (`m:ss.mmm`, from the container's own timestamps) are shown against the video's last frame. Every inspection image is captioned with its frame and time.
- **Frames around this one:** a strip of frames around the current one.

Each frame is decoded exactly and drawn with the overlays you enabled.

The native video player is behind a switch that is **off by default**. While it is shown, Streamlit reads the whole video file on every page update, so every frame step would re-read the match video. The player is for watching only: it cannot draw overlays or report its position, so use the frame box to mark.

### 4.3a Candidate contact moments (UNCONFIRMED)

Under the frame, the app lists moments the software proposes for a person to inspect. A candidate is **not** a contact: it names no hitter and no stroke, and showing it creates nothing.

There are two sources:

| Source | What it is | On by default |
|---|---|---|
| `AI_CONTACT_EVENT` | the contact events already in the stored AI outputs (read-only; no model is run) | yes, when AI outputs are selected and shown |
| `SHUTTLE_DIRECTION_CHANGE_HEURISTIC` | a simple rule over the stored AI shuttle track: frames where its horizontal or vertical direction reverses. No model is used. **UNVALIDATED:** its precision and recall have never been measured. On the demo none of its 7 proposals is one of the 3 synthetic contacts. | no (a switch) |

**Statuses:**

- `UNCONFIRMED`: no event exists for this candidate.
- `IMPORTED_AS_EVENT`: a person made an event from it.
- `NEAR_AN_EVENT`: an event lies within the duplicate tolerance.

**What you can do with a candidate:**

- **Previous / Next candidate** jumps between candidates; choosing one in the list goes to it.
- The **frames before and after** it are shown, 3, 6 or 9 frames each side, every 1st, 2nd or 3rd frame, each captioned with its offset, frame and time.
- **Play around it at 0.25x** plays that stretch slowly.
- **Create a draft event from this candidate** is the only way a candidate becomes an event. This needs an assigned annotator.

An event made from a candidate:

- starts as a DRAFT, with hitter `UNRESOLVED` and stroke `UNRESOLVED`;
- records the candidate in `source_refs` with `verified: false`;
- is written to the audit history as `CREATE_FROM_AI_CANDIDATE`.

If the contact is on another frame, change the contact frame in the editor, or step to that frame and use **Create event at this frame**.

In blind mode (AI outputs off) there are no candidates.

### 4.3b Reference Suggestions (datasets already on disk)

The panel reads the doubles datasets the project already has (`references.py`), as references. It reads label files and project records only, and never reads or decodes a reference video.

| dataset | what it can offer | when |
|---|---|---|
| S² Doubles (1,907 shots; hitter A–D and stroke on every shot) | nothing for any video | it ships **no video**, so it is never aligned; it serves inspection and reference analysis only |
| BFMD doubles (5,450 hits, 7 matches) | a contact frame; a stroke candidate in its one labelled match; **never a hitter** (BFMD has none) | only on the exact bytes of its own 7 files, bound through the project's content-hash index. **The rights gate refuses those files,** so in practice nothing appears |
| FineBadminton-20K (20,757 hits) | nothing | singles; its top/bottom is a court half, never a player |
| demo (practice mode) | 3 synthetic example references | practice only, not ground truth |

**When a reference is offered.** Only when it is traceable (dataset, record id, binding method and evidence), bound to **these exact bytes** (sha256), its frame lies inside this video, and it is doubles. Every other reference is only counted, with the reason.

**What each row shows:** the source dataset, the record id, how it was matched, the reference hitter (source numbering), the source stroke label verbatim, and the draft candidate. A candidate is given only for an exact name match after normalising case and separators, so push, block, net kill and S² terms get none. Uncertainty notes are listed too.

**Rules found necessary in the audit (2026-10-22):**
- **The source's `serve` gives a `serve` candidate only on a rally's first hit.** BFMD's labelled match puts `serve` on the first and the second hit of 88 of its 102 rallies, so its `serve` covers the return of serve too (`SERVE_LABEL_NOT_ON_A_RALLY_FIRST_HIT`).
- **A BFMD binding also needs the export to name the bound file** (`data.video` = `<stem>.mp4`).
- **A decision can be revisited** once its event has been deleted or rejected; the new attempt gets its own event id. A decision made on a different version of a reference is flagged.
- **An event created from a reference never enters a blind two-pass sample:** whoever accepted it saw the reference's labels.
- **A `REFERENCE_SUGGESTED` event must carry exactly one unverified reference and record that suggestions were shown;** no other event may carry one. Export reading re-checks that such records are marked ineligible.

**Your decision:**
- **Accept** or **Correct** (only after ticking that you looked at the frames, which the panel shows) creates a DRAFT event, origin `REFERENCE_SUGGESTED`, that you still confirm and submit.
- **Reject** or **Unknown** (note required) creates nothing; so does **Unresolved**.
- The reference's own label is kept apart: in a `REFERENCE_DECISION` record and in the event's `source_refs`. Every decision is in the audit history.
- A decision that created no event can be changed; once an event exists, use the event editor.

**What a reference never does:** the panel lives on the Annotate tab, which exists only after the rights gate passes, so a reference never grants access to a video. Every decision re-runs the gate. Blind mode hides the panel. Every reference-derived event is training-ineligible (`REFERENCE_SOURCE_NOT_CLEARED_FOR_TRAINING:<dataset>`).

### 4.4 A–D slots and teams

Under **Track → slot map**:

- record which tracker id **you saw** as slot A, B, C or D, over which frame range;
- choose which two slots form team T1 (the other two form T2).

Slots are match-local: slot A in one match says nothing about slot A in another, and no real identity is stored.

**The slot map only labels boxes on screen. It never fills in a hitter:** the app never infers the hitter from proximity or a tracker id.

### 4.5 Creating events

- **Create event at this frame:** a manual DRAFT.
- **Create a draft event from this candidate** (section 4.3a): one DRAFT for the candidate you inspected.
- **Import AI candidates:** one DRAFT per AI contact event not imported before (re-importing skips them).

Both start with hitter `UNRESOLVED` and stroke `UNRESOLVED`. A new event within the duplicate tolerance of another (5 frames at 30 fps, scaled for other frame rates) is created but marked `near_duplicate_of`. An exact duplicate frame, or a frame outside the video, is refused.

### 4.6 Editing and submitting

Edit any of these:

- contact frame and optional interval;
- hitter (A–D, `UNKNOWN`, or `UNRESOLVED`);
- the hitter's tracker id at contact (evidence only);
- stroke status (`LABELLED` with a taxonomy label, `UNKNOWN`, or `UNRESOLVED`);
- visibility and quality;
- rally number;
- notes.

`UNKNOWN` means a person decided it cannot be told. `UNRESOLVED` means not decided yet. They are never merged. "unknown" is a status, never a stroke class.

**No stroke label is pre-selected.** Choosing `LABELLED` without picking a label is refused, so a label nobody chose can never be saved.

**Draft labelling guidance.** The Annotate tab opens with a panel: "Draft labelling guidance … provisional, NOT approved definitions". It comes from `config/labeling_guidance.draft.json` and holds:
- the seven candidate labels' provisional descriptions;
- the general rules;
- the push/rush rule;
- the overlaps the owner will review.

Every event records the guidance version it was made under (`guidance_version`). The guidance is a draft only. It applies only to the draft taxonomy it names, and it approves nothing.

**Recording uncertainty: the hitter and the stroke separately.**

| field | use it when | rules |
|---|---|---|
| *Why the hitter is not identified* (`OCCLUDED_AT_CONTACT`, `PLAYERS_OVERLAP`, `OUT_OF_FRAME`, `TRACK_IDENTITY_UNCERTAIN`, `OTHER`) + possible hitters + note | you cannot tell who hit | the hitter must then be UNKNOWN (or UNRESOLVED). **A guessed slot is never stored as the hitter**: name the possible slots instead. Required to submit an UNKNOWN hitter |
| *Why the stroke is not labelled, or why it needs taxonomy review* (`CONTACT_NOT_VISIBLE`, `TRAJECTORY_UNCLEAR`, `BETWEEN_CANDIDATES`, `POSSIBLE_PUSH_RUSH`, `NOT_A_CANDIDATE_LABEL`, `DEFINITION_UNCLEAR`, `OTHER`) + draft labels it might be + note | you cannot choose a label, or a chosen label's definition is unclear | the stroke must then be UNKNOWN, **except** `DEFINITION_UNCLEAR`, which keeps a chosen label. `BETWEEN_CANDIDATES` needs two labels. `NOT_A_CANDIDATE_LABEL` and `OTHER` need a note. Required to submit an UNKNOWN stroke |

**Taxonomy-review flags.** `BETWEEN_CANDIDATES`, `POSSIBLE_PUSH_RUSH`, `NOT_A_CANDIDATE_LABEL` and `DEFINITION_UNCLEAR` put the example on the owner's taxonomy-review list. They show in the event table and are exported as `TAXONOMY_REVIEW_PENDING:<reason>`.

**Push / rush** is unresolved pending explicit review. Record it as stroke UNKNOWN with `POSSIBLE_PUSH_RUSH`, naming the labels it resembles if you like. It is never saved as drive, net_shot or any other label.

**Evidence without a reason is refused.** Typing a note or choosing candidates without choosing a reason saves nothing; nothing is dropped silently.

**To submit**, tick both **I confirm the hitter** and **I confirm the stroke** in the form, then press **Save and submit for review**. Exactly the values the form shows are saved and then submitted, so a confirmation always applies to what is on screen. Unresolved values cannot be submitted. The event becomes PENDING, with you recorded as the confirmer.

The confirmations are never carried over to a new revision of the event.

A substantive edit after submission or review does three things:

- clears the confirmations and the review;
- returns the event to DRAFT;
- is kept in its history.

**Other actions:**

| action | effect | conditions |
|---|---|---|
| Flag: needs review | NEEDS_REVIEW | note required |
| Reject candidate | REJECTED (a false contact) | reason required; kept |
| Delete | soft delete: the record and its history stay | your own DRAFT or PENDING events only; reason required |

### 4.7 Review

In the **Review** tab, the assigned adjudicator sees PENDING and NEEDS_REVIEW events.

| decision | result | condition |
|---|---|---|
| Approve | VERIFIED | only for a PENDING (submitted) event |
| Return | NEEDS_REVIEW, confirmations cleared | notes required |
| Reject | REJECTED, closed: it cannot be edited back to life; create a new event instead | notes required |

A reviewer can never review an event they annotated or confirmed.

**A different reading.** With RETURN or REJECT, the reviewer may record their own reading of the hitter and / or the stroke. It is checked like a label, kept in the audit history as a disagreement, and shown in the Review summary. **It never replaces the annotator's reading.** Nothing is resolved by majority or automatically. A reading cannot be recorded with APPROVE.

### Review summary

The **Review summary** tab counts, for the store in use, without resolving anything:
- events by review state (draft / needs review / reviewed);
- each draft label (recorded and reviewed);
- UNKNOWN and UNRESOLVED;
- hitter states and why a hitter is unknown;
- taxonomy-review flags (with the label pairs, and what push/rush resembled);
- reviewer disagreements.

In practice mode it says the counts are practice and **not evidence**. A zero means "not recorded here", not "does not occur".

### Blind two-pass review (draft protocol)

The **Blind two-pass** tab runs two independent, blind passes on one fixed sample, then adjudication (`blind.py`). Who does what comes from the project's records, re-checked at every action:

| role | who | may |
|---|---|---|
| coordinator / adjudicator | the video's assigned adjudicator (`STROKE_ADJUDICATE`) | fix a sample from **unlabelled** contact events; compare an item's two passes **once both are submitted**; record an outcome with a rationale; read the agreement summary |
| pass 1 | an assigned annotator holding `STROKE_ANNOTATE_PASS_1` (and not `_PASS_2`) | label every item of the sample alone; see only their own readings |
| pass 2 | an assigned annotator holding `STROKE_ANNOTATE_PASS_2` (and not `_PASS_1`) | the same, for pass 2 |

**Rules:**
- **The sample is fixed and frames-only.** An event that already carries a reading cannot enter it. While an event is in a sample, its contact, hitter and stroke cannot be set or submitted in the single-pass workflow.
- **The same record rules apply as in the single-pass workflow:** hitter and stroke apart; no guessed hitter; an UNKNOWN needs its reason; push/rush stays UNKNOWN; status words are never classes.
- **A submitted pass is final.** Nobody can change it, including its author, and no one writes another annotator's pass.
- **Adjudication outcomes:**
  - `CONFIRMED_AGREEMENT`: only when the passes agree;
  - `RESOLVED`: with the adjudicator's validated reading;
  - `UNRESOLVED_DISAGREEMENT`;
  - `REFERRED_TO_TAXONOMY_REVIEW`.

  A rationale is always required. Both passes stay exactly as submitted, and the adjudication keeps copies of both. A re-adjudication keeps the earlier one in the history.
- **Nothing is resolved automatically.** Agreement is not correctness, and no accuracy is reported. An uncertain or missing reading is excluded from evaluation, never treated as a negative example.
- **The agreement summary** gives every figure with its numerator, denominator and scope:
  - stroke and hitter agreement, separately;
  - per class;
  - UNKNOWN among submitted readings;
  - drafts;
  - definition-unclear items;
  - items awaiting adjudication;
  - evaluation exclusions by reason.

  An empty population shows **NOT MEASURED**, never 0. In practice mode it says the counts are practice and not evidence.
- **The History tab never shows a blind pass's or an adjudication's details.**

**The limit of blindness:** it is enforced in the service the app calls, for the identity the permission ledger recognises. The app has **no authentication**, so it does not protect against someone typing another person's id, or opening the SQLite store file directly. See `reports/BLIND_PROTOCOL_REPORT.md` for a design that would.

### 4.8 Saving, resuming, history

**Every action is saved immediately.** There is no save button, so closing the browser loses nothing. Reopen the same video (same bytes) to resume.

Two people editing the same event: the second save is refused (`EVENT_CHANGED_SINCE_IT_WAS_READ`) instead of overwriting.

The **History** tab shows the audit trail: who did what, when, and what changed.

- It is append-only, enforced by database triggers.
- It is hash-chained, so `Store.verify_chain()` detects tampering.

Real and synthetic records live in different databases. A store refuses to open in the other mode.

## 4b. Blind hitter-box ground truth (its own page)

A second page, `hitter_truth_app.py`, collects human ground truth for **who hit the shuttle** at each contact. It exists so that the original and candidate four-player hitter-attribution rules can later be evaluated under the frozen validation protocol. It does not run that evaluation, and nothing it stores is evaluation data until the protocol's own registration step accepts it.

```powershell
.venv313\Scripts\streamlit.exe run four_player_annotation/hitter_truth_app.py --server.port 8536
```

| | |
|---|---|
| Data layer | `hitter_truth.py` holds every rule; the page only displays and calls it |
| Record schema | `four_player_hitter_ground_truth/1` |
| Stores | Project data: `data/hitter_ground_truth.sqlite` (REAL). Practice: `hitter_ground_truth_practice.sqlite` inside the demo world (SYNTHETIC). Neither is the stroke-annotation store, and the real one is not created until a video passes the gate. |
| Output | an in-memory document in the frozen protocol's ground-truth format (`court_side_attribution_ground_truth/1`), always marked `evaluation_ready: false` |

**Blind by construction.** The page and `hitter_truth.py` import only the rights gate, the store, the video reader, the settings and the demo builder. They never import or read any of:

- AI outputs or overlays;
- tracker records or AI identities;
- stroke predictions;
- dataset references or reference suggestions;
- either attribution rule;
- diagnostic or experiment outputs, including the 270 shuttle-path anchors.

The tests list every file a full round opens and every module the page loads. Nothing model-derived is loaded, so nothing can reach a panel, a reload, an export or an error message.

**Who may do what.** Roles are re-checked on every call. A typed id is a claim the permission ledger authorizes; it is not authentication.

| role | needs |
|---|---|
| pass A | an annotator assigned to the video, holding exactly one pass permission: `STROKE_ANNOTATE_PASS_1`. The first such person to save owns pass A for that video. |
| pass B | the same, with `STROKE_ANNOTATE_PASS_2` |
| adjudicator | the video's assigned adjudicator, holding `STROKE_ADJUDICATE` and not one of its annotators. Also describes the P1–P4 slots. |

**The video.** It opens only after the project's rights gate passes for the exact bytes and the purpose:

- ground truth needs storage, annotation **and** evaluation;
- practice needs storage and annotation, which is the demo's existing authorization.

A refused video is never decoded, probed or previewed. Every write re-reads the file's bytes, and bytes that changed since authorization refuse every action. Synthetic footage can never be ground truth, whatever a gate says.

**A round.**

1. **Slots.** The adjudicator describes P1–P4 for the match by court position and kit, never by name. The legend locks once any pass starts, so a slot means the same person for both passes and the whole match.
2. **Annotation.** Each annotator works alone. They step to the contact frame and drag a box around the hitter (or type its corners). They record:
   - the hitter as PERSON_BOX, UNSURE or NOT_VISIBLE;
   - the slot, P1–P4 or UNKNOWN;
   - contact certainty and hitter certainty, separately;
   - uncertainty reasons (the frozen protocol's seven conditions) and a note.

   Then they confirm that the box covers the intended player at that frame. The frame index and that frame's own timestamp are stored; nothing shifts the frame. Drafts can be corrected or withdrawn, and the history keeps every earlier value. Submitting the pass makes it final.
3. **Isolation.** A pass sees only its own records, before and after submitting. Nothing is prefilled, copied or inherited between passes. Changing the reviewer id in a browser session clears every unsaved input.
4. **Adjudication.** Once both passes are submitted, the adjudicator sees both side by side, with the video. Contacts are paired within 5 frames at 30 fps, and every disagreement is named: timing, outcome, box (IoU below 0.5), slot, reasons and certainty. Each item needs an explicit decision and a rationale:
   - `CONFIRMED_AGREEMENT` — only when nothing disagrees, and the adjudicator still chooses whose reading stands;
   - `RESOLVED` — a chosen pass, or the adjudicator's own reading;
   - `UNRESOLVED_DISAGREEMENT` — excluded; no hitter is asserted;
   - `NOT_A_CONTACT`.

   Nothing is resolved by majority vote or by a model. Both pass records, the decision, the rationale, the people and the times are kept.

**Not evaluation data by existing.** `readiness()` lists what is still missing. Today that list always includes:

- `IDENTITY_NOT_AUTHENTICATED`;
- the missing held-out registration;
- the prior-use check, which the frozen protocol runs, not this page.

The page has no way to register, approve, freeze or enable anything.

**Today no project video can open in ground-truth mode.** The rights, consent and reviewer records that would clear one do not exist. And even with them, the four-player gate never assigns a partition, so the `evaluation` use is always refused with `NO_PARTITION_ASSIGNED`. Practice mode on the demo works end to end.

## 5. Export

The **Export** tab writes a new folder `<export_root>/export_<UTC time>_<content hash>/` containing:

- `records.jsonl`: one record per event, sorted keys;
- `records.csv`: the same records, fixed column order (list fields as JSON text);
- `export_manifest.json`: counts by class and partition, taxonomy, the footage training gate per video, file hashes;
- the **partition files** (since 2026-10-25), each holding exactly the records of one partition:

  | file | partition | holds |
  |---|---|---|
  | `ai_proposals_unreviewed.jsonl` | `AI_PROPOSAL_UNREVIEWED` | AI contact proposals nobody has acted on: a DRAFT with hitter and stroke both unresolved |
  | `human_review_pending.jsonl` | `HUMAN_REVIEW_PENDING` | submitted by an annotator, awaiting review |
  | `adjudicated.jsonl` | `ADJUDICATED` | approved in review (VERIFIED) |
  | `excluded_or_unresolved.jsonl` | `EXCLUDED_OR_UNRESOLVED` | rejected, returned, or an unfinished draft |
  | `training_eligible.jsonl` | (a view) | only records passing **every** eligibility check. Written only when at least one does, which none can today. |

  `export.load` re-derives every partition from `records.jsonl` and reports any file whose content or hash differs. It also reports a training file that is present without an eligible record.

**Guarantees:**

- An existing folder is never overwritten.
- The folder is assembled under a temporary name and renamed into place in one step, so a failure leaves nothing behind.
- The same store state gives byte-identical record files.
- `export.load(<dir>)` reads an export back and checks the hashes, record validity, and that the CSV equals the JSONL.

**What is exported.** Every non-deleted event, with its `record_class`:

- DRAFT;
- PENDING (including NEEDS_REVIEW);
- VERIFIED;
- REJECTED.

An empty store is refused (`NOTHING_TO_EXPORT`), so an empty file cannot pass for a dataset.

One exported record, abridged (illustration only; real exports contain no names):

```text
{"event_id": "fpe_3f1c...", "match_id": "match_9a0b...", "rally_number": 1,
 "video_ref": "vid_9a0b...", "video_sha256": "<64 hex>", "contact_frame": 47,
 "contact_time_s": 1.566667, "contact_time_source": "CONTAINER_PTS",
 "hitter": "C", "hitter_confirmed_by": "ann1", "team": "T2",
 "stroke_label": "smash", "stroke_status": "LABELLED", "stroke_confirmed_by": "ann1",
 "taxonomy_id": "four_player_doubles_draft", "taxonomy_status": "DRAFT_NOT_APPROVED",
 "status": "VERIFIED", "reviewer_id": "adj1", "review_status": "APPROVED",
 "origin": "MANUAL", "ai_suggestions_shown": false, "synthetic": true,
 "record_class": "VERIFIED", "training_eligible": false,
 "training_ineligible_reasons": ["SYNTHETIC_DATA_IS_NEVER_TRAINING_DATA",
   "TAXONOMY_NOT_APPROVED", "FOOTAGE_NOT_CLEARED_FOR_TRAINING",
   "NO_APPROVED_DOUBLES_LABELLING_POLICY"]}
```

### Training eligibility (computed per record, never asserted)

A record is training-eligible only when **all** of these hold. Each failing condition is listed in `training_ineligible_reasons`.

| condition | reason when it fails |
|---|---|
| not synthetic | `SYNTHETIC_DATA_IS_NEVER_TRAINING_DATA` |
| VERIFIED | `NOT_VERIFIED:<status>` |
| hitter is A–D | `HITTER_NOT_IDENTIFIED:<value>` |
| stroke is LABELLED | `STROKE_NOT_LABELLED:<status>` |
| no taxonomy-review flag | `TAXONOMY_REVIEW_PENDING:<reason>` |
| owner-approved taxonomy | `TAXONOMY_NOT_APPROVED` |
| labelled under the current taxonomy version | `LABELLED_UNDER_A_DIFFERENT_TAXONOMY_VERSION` |
| footage cleared for **training** by the rights gate | `FOOTAGE_NOT_CLEARED_FOR_TRAINING` |
| labelled blind | `AI_SUGGESTIONS_WERE_VISIBLE_WHILE_LABELLING` |
| an approved doubles labelling policy | `NO_APPROVED_DOUBLES_LABELLING_POLICY`: always present today |

**Annotation clearance is not training clearance.** A video can pass the gate for `annotation` and still fail it for `training`; the demo world shows exactly that.

**A training-ready export** (the checkbox) is refused unless every record is eligible. Today it is always refused. The last condition cannot be met by editing a configuration file: lifting it needs an owner decision and a code change.

**Taxonomy.** The app runs on the shared project draft `config/doubles_stroke_taxonomy.draft.json` (in the repository's `config/`, moved out of the app on 2026-10-25 with its bytes and status unchanged), status `DRAFT_NOT_APPROVED`, with labels:

- smash;
- clear;
- drop;
- drive;
- net_shot;
- lift;
- serve.

It switches to an owner-approved doubles taxonomy only when one exists at `config/doubles_stroke_taxonomy.json` (repository root) and passes the project's own check, `src/stroke_doubles/training_readiness.taxonomy_problems`. The app never writes that file.

## 6. Tests

```powershell
.venv313\Scripts\python.exe -X utf8 four_player_annotation/tests/test_four_player_annotation.py
```

The test file can also be run with pytest.

Every test world is synthetic and built in a temporary folder outside the repository. The project's real records are only read, to show that they refuse.

The tests also do three other things:

- point `BADMINTON_AUDIT_ANCHOR_DIR` at a throwaway folder, so that even a mistake cannot touch the real anchor journal;
- check that no protected file, production flag or source file changes;
- check that no model or stroke-classifier module is imported.

| # | covers |
|---|---|
| 1 | valid and invalid AI records (validated, never repaired) |
| 2 | frame ↔ time at 25 and 30 fps, a video with a timestamp gap, drift → MISALIGNED |
| 3 | create, edit, delete; stable event ids |
| 4 | save, reload and resume; a stale revision refused by the store itself; real and synthetic stores never mixed |
| 5 | JSONL and CSV export round trip, byte-identical re-export |
| 6 | missing detections, pose and candidates |
| 7 | duplicate and out-of-range frames |
| 8 | UNKNOWN vs UNRESOLVED |
| 9 | a person must confirm; a different, authorised person reviews; only a submitted event is approved; a review rejection is final; a person later reassigned as adjudicator still cannot review what they annotated or confirmed |
| 10 | audit history recorded, append-only, tamper detected |
| 11 | rights refusals: real records, a decision revoked mid-session, eight broken-world variants, gate error, annotation vs training, owner list cannot re-label known footage |
| 12 | unapproved taxonomy is a draft and refuses training |
| 13 | export refusals: empty, training-ready, atomic failure, earlier exports untouched |
| 14 | source videos and AI outputs never modified |
| 15 | production flags, protected files, no model imports, isolation, no demo world inside the repository. **Fails today, by design of its last check:** files from later rounds name the app (see below) |
| 16 | track-switch and missing-frame warnings |
| 17 | the Streamlit app: real footage refused with no frame shown; the demo annotates; training-ready export refused |
| 18 | the Streamlit app submits exactly what the form shows; no stroke label is pre-selected; frame steps read no video file unless the native player is switched on |
| 19 | config, taxonomy and owner-list files saved with a byte-order mark are read, with identical decisions |
| 20 | practice mode end to end in the UI: a refused video is never decoded and points to practice; banner; demo video only; label, confirm, verify by a different person; practice export marked and refused for training; reload; no rights record, real store or anchor journal touched |
| 21 | all seven draft labels verified, missing or foreign labels refused; the demo gate cannot clear another video (even one its own records clear); unknown, pending or missing verdicts fail closed |
| 22 | seven draft candidates and draft guidance (only ever a draft, only for its own taxonomy, exactly its labels) without touching the production taxonomy or the draft file; guidance version stored on events |
| 23 | unknown / unresolved / out-of-scope words are never classes (even if a taxonomy lists them); push/rush is refused as a label and never stored as drive or net_shot; it stays UNKNOWN through review and export, flagged for taxonomy review |
| 24 | hitter and stroke uncertainty stay separate; a guessed slot is never the hitter; candidates and reasons are checked; an UNKNOWN cannot be submitted without its reason |
| 25 | uncertain events go to review unforced; a reviewer's reading is checked, kept as a disagreement and never replaces the label; the summary's counts and its practice / observed marking |
| 26 | the UI: guidance panel, separate uncertainty fields, evidence without a reason refused, submit, a reviewer's different reading, the summary tab |
| 27 | blind roles from the ledger and the assignment; only the adjudicator fixes a sample; labelled events cannot enter it; one shared sample; sampled events locked in the single-pass workflow; refused video blocks all |
| 28 | pass B never sees pass A (view, comparison, summary, history); a submitted pass is final; separate histories; the record rules on submission |
| 29 | adjudication: rationale required; disagreement cannot be "confirmed"; both originals kept; re-adjudication history; evaluation exclusions (definition-unclear excluded until re-reviewed) |
| 30 | agreement summary denominators; empty store shows NOT MEASURED, not 0; practice scope; hitter and stroke agreement apart |
| 31 | the UI end to end: pass 1 submits, pass 2's whole page holds nothing of it (History redacted), the adjudicator waits, then compares and records an outcome |
| 32 | edge cases: two annotators sharing a pass slot, both pass permissions, adjudication before both passes, a reassigned adjudicator who annotated, stale writes refused by the store |
| 33 | navigation helpers: timestamps; frames around a moment clamped and always including it; playback never past the end; timeline markers; the heuristic is deterministic, labelled, has a speed floor, never bridges track gaps and merges close proposals; candidate statuses (a rejected event hides nothing); rows carry no hitter or stroke |
| 34 | looking at candidates creates nothing; an unassigned person cannot create from one; an event made from one is a DRAFT with hitter and stroke UNRESOLVED and `verified: false`, is never imported twice, and cannot be submitted until a person chooses (or records UNKNOWN with a reason for each) and confirms |
| 35 | the UI: timeline, frame box, Play, Pause and stepping share one position (a step or candidate jump during a playback continues from the frame reached); candidates shown UNCONFIRMED with previous / next / choose and captioned before-and-after frames; the heuristic off by default; nothing created by looking; create-from-candidate disabled for an unassigned id, then UNRESOLVED; the submit refusals; history; no candidates in blind mode |
| 36 | a refused real video gets no player, timeline, controls or candidates, and is never opened; the demo opens through the same check; no rights record changes |
| 37 | a fully authorized video passes for storage and annotation only: every record APPROVED, evidence shown; training refused with each refusing record named; a decision without `storage` authorizes nothing |
| 38 | each missing, invalid, expired or withdrawn authorization keeps the video blocked with the right state: no review, missing / malformed / refused declaration, no session, no consent record, incomplete context, consent pending, consent withdrawn mid-session, unauthorized annotator, missing or unauthorized adjudicator, expired grant, revoked grant, unapproved or stale contract, rejected / licence-blocked / invalidated decision, the rights reviewer assigned to the video |
| 39 | authorization is bound to the exact bytes: an altered copy, records naming other bytes, and bytes changed in place with size and time restored (caught by a fresh re-read and when a video is opened) |
| 40 | the UI: the refused video's read-only checklist (MISSING states, roles, the command with its sha256, no input but the check, nothing decoded or stored); the demo's APPROVED checklist; consent withdrawn while the page is open refuses at the next update; in-place byte changes caught by the check button |
| 41 | the app's modules call no governance write (decision, invalidation, grant, revocation, approval); flags off, no ledger created, `INTEGRATED_DISABLED` |
| 42 | the real datasets: S² 1,907 shots never bound to a video; BFMD 5,450 hits bound through the content-hash index to its own 7 files, no hitter, 926 strokes; FineBadminton-20K singles with no hitter; nothing aligns with the selected upload or the demo; on a BFMD file only that match's hits, with push / block / net kill / press down unmapped and 17 missing strokes kept missing |
| 43 | the alignment rules (traceability, same bytes, frame range, doubles only), dropped singles / invalid slots, exact-name stroke candidates; the BFMD reader binds only through a single hash-index entry and attaches a stroke only to an unambiguous frame |
| 44 | decisions: unaligned or S² references cannot be decided; no acceptance without looking; unauthorised people refused; Accept keeps the reference apart; the event still needs confirmations; a missing stroke stays missing; Correct must change something; Reject / Unknown need a note and create nothing; re-decisions audited; an accepted one is final |
| 45 | a refused video refuses decisions; a reference aligned with some bytes opens nothing; reference-derived events are training-ineligible, synthetic or not; the reference reader touches no video |
| 46 | the UI: per-dataset unaligned counts, the 3 aligned demo references with source and match method, the frames around the chosen one, Accept refused without the box and recorded with it, Reject needs a note, blind mode hides the panel |
| 47 | a refused video gets no reference panel, no frame, no store |
| 48 | every malformed or legacy form of a reference event (no reference source, another origin, marked verified, no label, empty source, suggestions not shown, schema v1) refuses the export; the eligibility rule catches an origin alone; a training-ready export is refused; an export edited to claim eligibility is caught on reading |
| 49 | an edit with AI outputs hidden keeps the reference and `ai_suggestions_shown`; a reference-derived event cannot enter a blind sample (a manual one can); switching blind mode on and off in the UI changes no event, decision or history |
| 50 | an accepted reference cannot be re-decided while its event stands; after the event is deleted or rejected it can, with a new event id; everything survives a store reload and the audit chain verifies; a changed reference is recognised |
| 51 | the serve rule on a fixture: first hit gives `serve`, a later hit or one outside any rally gives no candidate; sources with no rally structure are unaffected |

**A passing suite shows the software behaves as specified.** It is not evidence about any model or dataset.

**The blind hitter-box page** has its own tests:

```powershell
.venv313\Scripts\python.exe -X utf8 four_player_annotation/tests/test_hitter_ground_truth.py
```

| # | covers |
|---|---|
| 1 | boxes stored exactly, in source pixels; edge-to-edge allowed; confirmation and a human source required; drag corners rounded and cut at the frame edge |
| 2 | frame index never shifted; the stored timestamp is that frame's own; a supplied timestamp one frame off is refused; a correction takes the new frame's time |
| 3 | out-of-frame, unordered, tiny, fractional and malformed boxes and out-of-range frames refused, with nothing written; a record without its rights or session provenance refused |
| 4 | the P1–P4 legend: required first, adjudicator only, four distinct descriptions, keyed by match group, revisable before any pass and locked after |
| 5 | UNKNOWN slot, UNSURE and NOT_VISIBLE with their reasons kept; contact and hitter certainty apart; the reasons are the frozen protocol's conditions word for word |
| 6 | pass A and pass B never read each other (records, corrections, withdrawals, history, refusal messages); a second holder of a pass permission is refused; nothing is prefilled |
| 7 | the page in a fresh process loads no AI, tracker, reference, stroke, attribution or rule module; the API has no input for a prediction; no record holds a prediction-like field |
| 7b | a full round opens only governance records, the video, project config and code: never the demo's AI outputs next door, a dataset, an anchor or an experiment file; nothing is written in the repository |
| 8 | the adjudicator sees both passes complete; disagreements named; nothing resolved automatically; agreement, resolution, unresolved and not-a-contact rules; re-adjudication history; the exported document |
| 9 | corrections keep the original in the history; stale revisions, duplicate frames and corrections after withdrawal or submission refused; duplicate event ids refused by the store; the history is append-only |
| 10 | empty, unknown, unassigned and case-changed ids refused everywhere; both or no pass permissions; adjudicator without permission or also an annotator |
| 11 | rejected, licence-blocked, undecided, consent-withdrawn and unlisted videos, other bytes and ground truth via the demo refused, with every decoder entry point trapped |
| 12, 12b | bytes appended, restored and changed in place (cache fooled) handled; a consent withdrawal after opening refuses the next call |
| 13 | practice records are PRACTICE_ONLY; no store, gate or purpose combination makes the demo, or any synthetic footage, ground truth |
| 14 | blindness through a change of identity in one session, a reload, an error, the export button and direct calls |
| 15 | a fully cleared (test-double) ground-truth round is still NOT_READY; the frozen protocol's own check refuses it only for not being registered; no register, approve or freeze path exists |
| 16, 17 | the page: a full practice round (legend, boxes, a correction, both passes, adjudication, the practice-marked download); ground-truth mode refuses a video before decoding and creates no store |
| 18 | repository isolation; the frozen protocol still verifies |

The `--hitter` mutation set removes one of 68 safeguards at a time and runs these tests:

```powershell
.venv313\Scripts\python.exe -X utf8 four_player_annotation/tests/mutation_check.py --hitter
```

Results: `reports/HITTER_GROUND_TRUTH_ANNOTATION.md`.

**The mutation check** (several minutes):

```powershell
.venv313\Scripts\python.exe -X utf8 four_player_annotation/tests/mutation_check.py
```

**Test 15 fails today, and that is a correct finding.** Its last check ("nothing outside the app imports or names it") has found references since 2026-10-22, all made by later rounds:

- one runtime read, in a frozen evaluator: its status check reads `four_player_annotation/schema.py`;
- one provenance string in a disabled research config;
- references in three test files that scan or hash the app's files.

None imports the app, reads AI outputs, or touches the rights gate. Until 2026-10-25 that check ran first, so its failure also stopped the rally-label audit, the pages check and the demo-world guard from running. It now runs last and names each reference's kind. Its condition is unchanged: the test still fails, and making it pass needs an owner decision (see `reports/GOVERNANCE_READINESS_REPORT.md`).

While test 15 fails, the default mutation run below stops at its unmutated copy. The guards only test 15 checks have their own set, which compares each mutant against that known failure:

```powershell
.venv313\Scripts\python.exe -X utf8 four_player_annotation/tests/mutation_check.py --test15
```

The default run removes one safeguard at a time (173 in all), each in a temporary copy of the app, and expects a test to fail every time. It stops if a run leaves anything behind:

- a change in `git status`;
- a file in the app's data folder;
- a change in the audit-anchor folder;
- a leftover temporary folder.

The last results are in `reports/REFERENCE_AUDIT_REPORT.md` (evaluation protocols: `reports/REFERENCE_EVALUATION_PROTOCOLS.md`); earlier: `reports/REFERENCE_ASSIST_REPORT.md`, `reports/RIGHTS_AUTHORIZATION_REPORT.md`, `reports/VIDEO_PREP_REPORT.md`, `reports/BLIND_PROTOCOL_REPORT.md`, `reports/REVIEW_WORKFLOW_REPORT.md`, `reports/DEMO_PRACTICE_MODE_REPORT.md`. Earlier rounds are in `reports/IMPLEMENTATION_REPORT.md` and `reports/ANNOTATION_READINESS_REPORT.md`.

## 7. Limitations

- **No authentication.** The typed reviewer id is a claim. The ledger decides what that id may do, but the app cannot prove who is typing. Run it only on a machine and network where that is acceptable.
- **No approval is recorded in the app,** for the same reason. The project's governance CLI also names its actor by a typed id; its authority rests on access to the project host. Authenticated governance acts are an owner decision.
- **Storage location and retention cannot be confirmed:** no project record holds them.
- **The consent-to-video link rests on the owner candidate list.** A consent declaration names a session, not bytes, and the owner list is a plain, unsigned file.
- **In-place byte changes** that restore the file's size and modification time are caught by the check button and when a video is opened, not by every page update.
- **References cannot label four players automatically.** No source on disk carries an aligned four-player hitter for any video the app can open: S² has no video; BFMD has no hitter and its files are refused by the rights gate. BFMD frame indices are the source's own (not checked against decoded frames), and reference hitter letters are the source's own numbering.
- **Two workflows, both draft-only.** The single-pass workflow records one annotator's confirmed labels and one reviewer's decision. The blind two-pass workflow follows the shape of the project's two-blind-passes-plus-adjudication policy (that policy itself is not approved).
- **Blindness is not authenticated.** The app enforces who reads what, for the identity the permission ledger recognises. It has no login, and the store file is readable by anyone with file access.
- **A sampled frame that turns out not to be a contact** has no dedicated reason yet. Record the stroke as UNKNOWN with reason `OTHER` and say so in the note.
- **The contract check is borrowed.** The gate requires the project's annotation contract (`nine_class_annotation_contract/1`, a singles contract) to be approved. No doubles contract exists; the app reuses that requirement rather than inventing a weaker one.
- **Owner-taxonomy check is minimal.** The project's `taxonomy_problems` checks shape (status, labels, version, approver fields), not who approved it.
- **The native video player cannot report its position.** Marking is done on decoded frames, not on the player.
- **Frame-step speed on real footage is unmeasured.** Each step decodes the current frame plus up to five neighbours (the "Frames around this one" strip, cached), and up to 19 more when a candidate is being inspected. No real video can be opened yet. Speed was checked only on the small synthetic demo video.
- **Playback is approximate.** Play draws decoded frames one at a time. The speed is a target, not a guarantee, and the browser may show frames more slowly.
- **The candidate heuristic is unvalidated.** It has no measured precision or recall, and on the demo it proposes none of the true synthetic contacts. It is off by default and only proposes frames to look at.
- **Real exports become project ground truth.** Several project tests count any `.json`/`.jsonl`/`.csv` holding a `rally_id` key as rally ground truth. A real export written under `four_player_annotation/exports/` will therefore move those suite counts. This is correct behaviour, but expect it.
- **Footage-derived data stays local.** `data/` and `exports/` are git-ignored. Back them up deliberately; they hold information about real people.
- **Hitter ground truth cannot be collected on project footage yet.** No project video is cleared, and the four-player gate cannot clear the `evaluation` use for any video, because it never assigns a partition. Practice on the demo is the only working mode.
- **The hitter box is drawn with a drag on the frame chart.** That needs a browser with the page open; typed corners work too. A drag past the frame edge is cut at the edge, and the page says so before the person confirms.
- **The hitter labels' identity limits are the app's own:** typed ids, no login, and a store file readable by anyone with file access.

## 8. Removing the app

The app changes no existing file. To remove it:

1. Stop the server (and the hitter page's, if running).
2. Delete the `four_player_annotation/` folder and, if present, `%TEMP%\four_player_annotation_demo`.

The hitter round (2026-10-24) also changed one line outside the app: `tests/test_court_side_validation.py` test 10 skips a file ending in `tests/test_hitter_ground_truth.py`. That line names no tool and does nothing once the app is gone.

Nothing outside it imports it. Since 2026-10-22, though, other components refer to its files (see test 15 in section 6):

- the frozen court-side evaluator's status check reads `schema.py`;
- the disabled research config names the draft taxonomy;
- three test files scan or hash the app.

After a removal, those tests would need updating, and the evaluator's status would stop listing its "no blind hitter-box tool" blocker, so decide that together with any re-freeze. The withdrawn-consent repair (2026-10-21) is in the project's own gate, `src/stroke_temporal/data_readiness.py`, with its test in `tests/test_stroke_readiness_gates.py`. It serves every consumer of that gate and should stay when the app is removed.
