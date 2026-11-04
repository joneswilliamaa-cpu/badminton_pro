# Identity ground truth: audit of the existing annotation system

Audit date: 2026-10-08. Written **before** any identity ground-truth code was written (brief
section 2). Nothing was modified while auditing. A regression baseline of the existing
annotation, ground-truth and identity test modules was recorded before the first code change;
`IDENTITY_GT_SECURITY.md` §5 compares against it.

Scope: every annotation, review, ground-truth and identity-labelling path in the repository, read
for:

- isolation between reviewers;
- who decides who a reviewer is;
- what a reviewer can see;
- what is cached;
- what can be exported.

## 1. Current architecture

There is **no shared annotation platform**. There are eleven independent annotation or review
paths, each with its own store, and none has authentication.

| path | UI | service / store | what it labels |
|---|---|---|---|
| external validation | `streamlit_app/external_validation_annotation_app.py` (port 8533, supervised) | `src/external_validation/annotation.py` → one JSONL `GROUND_TRUTH`; `annotation_safety.py` journal | stroke class per contact |
| manual 9-class stroke | `streamlit_app/manual_stroke_annotation_app.py` (8530) | `streamlit_app/services/manual_stroke_annotation_service.py` → JSONL with `revision` | stroke class per 31-frame window |
| High Serve contact | `streamlit_app/high_serve_contact_app.py` (8531) | `high_serve_contact_annotation_service.py` → JSONL | contact frame |
| serve subtype review | `streamlit_app/serve_review_app.py` | `serve_annotation_service.py` → **one JSON file per event**, rewritten | serve subtype |
| project stroke annotation | dashboard pages | `project_annotation_service.py` (blind packet, second review, third-person adjudication) | stroke events |
| domain review | dashboard pages | `domain_review_service.py` → history JSONL | taxonomy decisions |
| attribution / contact GT | scripts | `src/eval/attribution_ground_truth.py`, `src/eval/contact_ground_truth.py` (round 1 / round 2 / adjudication queue) | hitter / contact |
| **identity, V4 human GT** | **none: hand-edited JSON** | `scripts/player_identity_v4_label_packets.py` → `outputs/player_identity_benchmark/ground_truth/v4_new/<clip>.annotator_{A,B}.TEMPLATE.json` | person per raw-track segment |
| identity, model-made labels | none | `outputs/player_identity_benchmark/ground_truth/<clip>.json`, pinned by `FROZEN.json` | person per segment (**MODEL_MADE**, not human) |
| identity, user confirmation (persistent mode) | dashboard `?section=identity` | `streamlit_app/services/identity_review_service.py` → `outputs/identity_confirmations/` | user answers that **steer** identity |
| identity evaluation protocol | none | `src/eval/player_identity_evaluation.py` | protocol text only; every metric `NOT_MEASURED` |

`src/eval/player_identity_evaluation.py:21-104` already writes the right **protocol** for identity
ground truth. It requires:

- two independent reviewers who are blind to the extractor;
- a third-person adjudicator;
- one person, one reviewer;
- no model adjudication.

Nothing implements it. The only identity human-GT path is the V4 template pair, which no one has
filled in. `HUMAN_VERIFICATION_REQUEST.json` → `v4_new_footage.status = PENDING`, with two
blockers:

- the registry has **1** ACTIVE reviewer;
- **0** ACTIVE reviewers carry the scope `player_identity_annotation`.

The identity benchmark numbers of every phase (V4 to persistent) are scored against
**model-made** labels (`labels: MODEL_MADE` in every `*_selection.json`).

## 2. Current annotation flow

**Identity (V4 templates).**

1. `player_identity_v4_label_packets.py` writes tracker-only contact sheets (`gt_sheets/<clip>/`).
2. It writes two empty templates, A and B, side by side in one directory.
3. A person is to fill in the JSON by hand.
4. Someone is to write `FROZEN_V4_HUMAN.json` listing the disagreements, resolutions and file
   hashes.

The process has no UI, no lock, no adjudication record format beyond a description, no hash
procedure beyond "{path: sha256}", and nothing to enforce the blindness that the protocol text
asks for.

**External validation (the most hardened path).**

1. The reviewer picks their own id in a sidebar dropdown.
2. They label a contact.
3. The label is appended to one JSONL.
4. The process is `qc → distribution lock → run → evaluate`.
5. A changed label after the lock needs `invalidate --reason`.

**Persistent identity (user confirmation).** A user answers "who is this?" for uncertain
segments. The screen deliberately **shows** the model's player options and reference frames,
because the answer steers the model. It is a product feature, not ground truth, and must never
be used as GT.

## 3. Current storage model

| store | append-only? | key of the "current" record | consequence |
|---|---|---|---|
| external validation `GROUND_TRUTH` | yes (file appends) | `event_id` (`src/external_validation/annotation.py:149-154`): `last[r["event_id"]] = r`; **reviewer not in the key** | **last-write-wins across reviewers** |
| High Serve contact | yes | `event_id` (`high_serve_contact_annotation_service.py:110-115`) | last-write-wins across reviewers |
| manual stroke | yes, `revision` + `supersedes_digest` | `sample_id`, highest revision (`manual_stroke_annotation_service.py:475-485`) | last-write-wins across reviewers (no reviewer in the key) |
| serve review | **no**: `record["reviewed_label"] = label`, then the file is rewritten with `"w"` (`serve_annotation_service.py:283-306`) | one mutable JSON per event | **primary label overwritten in place**; A and B share one mutable object that also stores `agreement_status` |
| domain review | yes | `question_id` (`domain_review_service.py:576-581`) | latest decision wins (single-decider by design) |
| project annotation | yes; adjudication is an additional record | per event, per reviewer | the best existing precedent (`project_annotation_service.py:1007-1160`) |
| identity V4 templates | **no**: a hand-edited JSON file | file per annotator | no history; an edit overwrites; no lock |
| identity confirmations (persistent) | yes, fsync | latest per segment | correct for its purpose (user steering), not GT |

There is no database. Every store is a JSON or JSONL file under `outputs/` or `annotations/`. The
OS user who runs the app can read and write all of them.

## 4. Current reviewer isolation

**None is enforced anywhere.**

- **Reviewer identity is chosen by the client.** It comes from a sidebar dropdown of the registry
  (`external_validation_annotation_app.py:96-98`, `high_serve_contact_app.py:113-119`,
  `serve_review_app.py:92-94`, `manual_stroke_annotation_app.py:274-280`). Anyone who can open
  the page can annotate as any registered reviewer.
- **The role is chosen by the client.** In serve review, "Record as SECOND reviewer" is a checkbox
  (`serve_review_app.py:99-102`).
- **The persistent identity screen takes free text**, `st.text_input("Confirmed by",
  value="user")` (`streamlit_app/dashboard/views/identity_review.py:108`). It is not checked
  against the registry. (This is my own earlier work. It is a steering feature, not GT, but the
  attribution is unverified.)
- **The identity V4 templates for A and B sit in the same directory.** The blindness rule ("do not
  open any identity-layer output") is an instruction only. The same disk holds every identity
  resolution, dashboard and overlay for the DEVELOPMENT clips.
- **Progress leaks.** `serve_review_app.py:113-119` shows global Approved / Uncertain / Rejected
  counts, which are every reviewer's decisions combined.
- **Streamlit page auto-discovery.** Any app under `streamlit_app/` also serves
  `streamlit_app/pages/`, the coach dashboard. Its Players and Video Analysis pages run identity
  and the stroke classifier, so a "blind" app placed there can be bypassed by URL (memory:
  external-validation; fixed for 8533 with a hidden single-page `st.navigation`). Even with the
  fix, right after a server restart a **direct** dashboard URL is served until the main page has
  loaded once.

## 5. Current API authorization

**No HTTP API exists.** Every annotation path is a Streamlit app calling a Python service
in-process.

- Authorization is the service checking the **client-supplied** `reviewer_id` against
  `config/reviewer_registry.json`: ACTIVE plus scope (`annotation.py:61-72`,
  `serve_annotation_service.py:254-262`).
- That check proves the id is registered. It does not prove the caller **is** that reviewer.
- No module creates or checks a token, password, session secret or `hmac.compare_digest`. The
  only "password" hits are unrelated.
- Network exposure: `.streamlit/config.toml` binds `127.0.0.1` for apps launched from the repo
  root. Ports listening now: 8501, 8502, 8531, 8533. A reviewer on another machine would need
  that binding changed, and the dashboards would then become reachable too.

Registry facts (`config/reviewer_registry.json`):

- one ACTIVE reviewer, `joneswilliam1011@gmail.com`;
- scopes `serve_subtype_annotation` and `external_validation_annotation`;
- **no identity scope**;
- roles are limited to `BADMINTON_DOMAIN_REVIEWER | APPROVING_AUTHORITY`;
- `no_reviewer_was_invented: true`.

## 6. Current UI payload

| UI | model output visible to the annotator? |
|---|---|
| external validation | no stroke prediction (`model_prediction_shown: False` is recorded) |
| manual stroke | no prediction; 31 frames only |
| serve review | the candidate's **source label** is shown by design (it is a review of an existing label) |
| identity V4 sheets | tracker boxes only (`gt_sheets/`) |
| persistent identity review | **yes, by design**: player options, reference frames from the model's players, uncertainty reasons |
| coach dashboard (same host) | identity overlays, player ids, `stable_player_id` |

The perception records also carry identity in **every** player entry: `identity` (the in-pipeline
stable identity and its evidence), `global_player_id`, `is_player`, `court_half`. A GT manifest
built carelessly from those records would leak model identity into the reviewer payload.

## 7. Current caching

`st.cache_data` and `st.cache_resource` are **process-global**: shared by every browser session
of a Streamlit server.

- `manual_stroke_annotation_app.py:49` (`read_window`, frames);
- `high_serve_contact_app.py:39,48,63`;
- `serve_review_app.py:52` (`ttl=60`);
- `identity_review.py:37` (`_crops`);
- `external_validation_annotation_app.py:37` (`reader`, the decoder, serialised by a lock).

Today all of them cache **frames or static data**, so there is no cross-reviewer label leak. That
is a property of what happens to be cached, not of the cache keys. None of the keys carries a
reviewer, session or assignment, so the first function that caches reviewer-scoped data would
serve reviewer A's response to reviewer B. `st.session_state` is per browser session and is the
only per-reviewer state.

## 8. Current export behaviour

- `scripts/export_stroke_annotations.py` (manual stroke) re-checks rights, window, status and label
  at export, and writes nothing when empty. Good.
- External validation: `strip_for_inference` (`annotation.py:157-167`) is the single place GT
  becomes inference input, and it drops labels. Good.
- Neither export is scoped to a reviewer. Whoever runs the script exports everyone's labels.
  There is no notion of "before the freeze, a reviewer may export only their own".
- Identity: there is no export. `FROZEN.json` pins sha256 hashes of the model-made label files;
  the V4 freeze format lists `{path: sha256}`. Neither defines an ordering or a canonical
  serialisation, so "the same labels" can hash differently.

## 9. Current failure modes

| # | failure mode | where | severity for identity GT |
|---|---|---|---|
| F1 | **last-write-wins across reviewers**: the "current" record is keyed by event, not by reviewer | external validation, High Serve, manual stroke | fatal: B silently replaces A |
| F2 | **mutable shared record**: primary label and agreement in one rewritten file | serve review | fatal |
| F3 | **reviewer identity supplied by the client** (dropdown or free text) | every UI | fatal: impersonation is one click |
| F4 | **role supplied by the client** ("second reviewer" checkbox) | serve review | fatal |
| F5 | no lock or immutability in identity GT; templates are hand-edited files | V4 templates | fatal |
| F6 | A and B files in one directory; blindness by instruction only | V4 templates | fatal for blindness |
| F7 | model identity present in every perception player entry | perception JSONL | leak risk for any manifest builder |
| F8 | process-global caches keyed without reviewer context | every Streamlit app | latent |
| F9 | `streamlit_app/pages/` inherited by any app under `streamlit_app/` | Streamlit discovery | leak of identity/stroke output |
| F10 | global progress counters | serve review | progress leak |
| F11 | no canonical ordering or serialisation before hashing | identity freeze formats | hash not reproducible |
| F12 | **the designated identity final test shares a source video with development clips** | `v4_test_compilation_900`, `upload_85833c4c32`, `heldout_compilation_560` and `v4_dev_compilation_120` are all spans of `outputs/uploads/f274affa4d4f35b1f88e3d781189aefc.mp4` | split leakage risk (players recur across a highlights compilation) |
| F13 | no registered reviewer holds an identity scope; one ACTIVE reviewer in total | registry | blocks any real A/B/adjudication |

What holds:

- `v4_test_compilation_900` has never been read by any identity layer. Every readiness file from
  V4 to persistent records it as "NOT read", and `identity_outputs_of_v4_test_compilation_900`
  is `[]`.
- `project_annotation_service.py` already implements the right ideas: a byte-identical blind
  packet for the second reviewer, refusal of a second review by the same person, and
  adjudication as an additional record by a third person.

## 10. Exact changes required

All additive. **No existing annotation service, store, UI or contract is modified.**

- `event_identity` keeps its four keys.
- The frozen stroke annotation contract, the external-validation store, the serve-review store
  and every identity algorithm stay as they are.
- F1–F4 in the *existing* stroke and serve paths are documented here, not repaired: those
  contracts are frozen, and their own suites pin them.

The new identity ground-truth layer avoids every failure above by construction:

| failure | change |
|---|---|
| F1, F2 | New package `src/identity_gt/` with its own store: SQLite with **triggers that abort every UPDATE and DELETE** on every table, plus a per-assignment sha256 **hash chain**. Every submission is a new row; the "current" annotation is the latest revision **within one assignment**, so A and B never share a key. |
| F3, F4 | **Server-side principals from bearer tokens.** Only the operator CLI on the host can issue a token, and only for a reviewer who is ACTIVE in `config/reviewer_registry.json` with the role's scope. Only the sha256 of a token is stored. The principal (reviewer, role, session, assignment) is derived from the token on **every** call. Any `reviewer_id`, `assignment_id`, `session_id` or `role` in a URL, query or body that differs from the principal is refused as forged and audited. |
| F5 | Explicit session and assignment state machines (invalid transitions raise). LOCK REVIEW is irreversible for the reviewer. After the lock, the server refuses submissions. Only an admin can INVALIDATE. |
| F6, F10 | Primary payloads are built from an **allowlist** of manifest fields plus the caller's own submissions. Session status and other reviewers' progress are never in a primary payload. The adjudicator sees disagreements only in ADJUDICATION, which requires both locks. |
| F7 | The manifest builder reads only tracker fields: `local_track_id`, `bbox`, `provenance == detected`, frame index and timestamp, and the camera `shot`. Box size and pose keypoints are used **internally** to choose HIGH_QUALITY and JERSEY_VISIBLE frames; neither value is stored. A builder test fails if any identity field reaches the manifest. |
| F8 | No `st.cache_*` for reviewer-scoped data. The service's cache is a `ScopedCache` whose key is derived from the authenticated principal (token id, session, assignment, store version), consulted only **after** authorization. API responses carry `Cache-Control: no-store, private` and `Vary: Authorization`. |
| F9 | The review UI lives **outside** `streamlit_app/` (`identity_gt_app/`, no `pages/` directory), with a single hidden `st.navigation` page as defence in depth. It imports no identity, dashboard or model module. It runs on its own port (8534), bound to 127.0.0.1. |
| F11 | The final GT is ordered `(video_id, track_segment_id, identity_segment_id, frame_start, frame_end)` and serialised as canonical JSON (sorted keys, compact separators, UTF-8, no timestamps inside the hashed document). SHA256 is computed over that document. Freeze writes versioned directories, refuses to overwrite, and a repeated freeze verifies instead of rewriting. |
| F12 | A split module: DEVELOPMENT / FINAL_EVALUATION with source-video sha256, declared match and player groups, and each clip's prior identity-layer exposure. **It refuses to freeze a split with leakage**, and an undeclared grouping that shares a source video counts as leakage risk. |
| F13 | Nothing is invented. The registry scopes needed are `player_identity_annotation` (PRIMARY_A / PRIMARY_B), `player_identity_adjudication` (ADJUDICATOR) and `player_identity_gt_admin` (ADMIN). Adding them, and registering real second and third people, is the project owner's decision. |

Identity semantics the new layer adds (brief sections 5–6):

- The unit of work is a **tracker segment**: one raw track id within one camera shot, split at
  gaps over 2 s. These come from tracker output and shot boundaries only, never from an identity
  layer, so building the manifest of the final-test clip runs no identity layer.
- The reviewer's answer is a list of **identity segments** that exactly partitions the tracker
  segment, each labelled `PLAYER_n | UNKNOWN | OFF_COURT | TRANSITION` with an uncertainty. A
  person change inside a tracker segment is a boundary between identity segments. The tracker
  output is never altered.
- `PLAYER_n` names are each reviewer's own. Agreement maps A's names to B's (optimal one-to-one
  over co-labelled frames) and reports exact (raw) and semantic (mapped) agreement separately.
- The final GT is renumbered by first appearance, so it does not depend on which reviewer was A.

Model-assisted frame selection, disclosed (brief section 7):

- **HIGH_QUALITY** = the largest detector box not touching the image border.
- **JERSEY_VISIBLE** = a box where the pose model sees both shoulders and both hips confidently
  but not the face (back to camera).

These choose **which** frames to show. No box size, keypoint, confidence or identity value is
shown, and the label is the reviewer's.
