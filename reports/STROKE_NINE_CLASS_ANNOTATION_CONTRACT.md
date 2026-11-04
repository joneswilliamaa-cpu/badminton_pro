# Nine-class stroke annotation contract (PROPOSED)

**For:** the project owner, who approves it, and the domain reviewers and annotators who will apply it.

**Date:** 2026-10-11; updated 2026-10-12 with the owner's policy decisions (§12).

**Status: `PROPOSED_NOT_APPROVED`.** The owner's policy decisions shape the contract, but **they are not an approval of it.** An approval still needs the approval record below.

- **Where it lives:** the machine-readable contract is `config/stroke_annotation_contract.proposed.json` (`nine_class_annotation_contract/1`, sha256 **`2df5f6e124dff838…`**).
  - Earlier versions: `1f37f32f…` → `71296055…` (§11) → `2df5f6e1…` (§12).
  - Nothing had approved any earlier bytes.
- **How it gets approved:** only when the approval log `config/stroke_annotation_contract.approvals.jsonl` holds an approval of **this version and these exact bytes**. The approval must be made by a person who holds `STROKE_CONTRACT_APPROVE` in the permission ledger, both then and now.
  - Who can hold that permission, and how: `STROKE_ANNOTATION_GOVERNANCE.md`.
  - **Nobody holds it today. Nothing in the repository approves the contract, and nothing can.**
- **The validator:** `src/stroke_temporal/annotation_contract.py`. It checks the structure, the approval and every label record.

**What it builds on:**

- the existing annotator guide, `docs/STROKE_ANNOTATION_GUIDE.md`;
- the wording in `STROKE_LABEL_SPECIFICATION.json`.

**Where it differs** from those, it says so: §4 for the review states, and §9 for every difference from the guide, with the decision record in §10.

## 1. The unit of annotation

**One label per contact event**, either a detector event (any status) or a contact the annotator marks. Never a free frame, never a clip.

- **The annotator verifies the contact by eye.** The detector's status (CONFIRMED or CANDIDATE) never decides it.
- **A missed stroke** is labelled by marking its contact frame.
- **A detector event with no stroke** is `NOT_A_STROKE`.

**The window** is 15 frames before and after the contact. It is never padded.

## 2. The nine classes

**Ids and names are the frozen production contract.** The validator refuses any other order or spelling.

| id | class | operational meaning | required evidence | separated from |
|---|---|---|---|---|
| 0 | **Smash** | an overhead stroke hit steeply downward with power | overhead contact; steep downward departure; visibly the fastest of the rally's strokes; full follow-through | **drop:** pace and follow-through. **clear:** direction after contact (identical at contact). **drive:** a near-horizontal departure is a drive |
| 1 | **Drop** | an overhead stroke played softly so the shuttle descends into the forecourt | overhead contact from mid or rear court; descends; lands in the front third | **smash:** soft and checked. **clear:** down, not up and deep. **net shot:** played from further back, overhead |
| 2 | **Clear** | an overhead stroke sending the shuttle high and deep | overhead contact; rises; intended depth in the rear third | **lift:** overhead versus underarm, never mapped into each other. **smash / drop:** direction |
| 3 | **Drive** | a flat, fast stroke at about net height | contact between waist and shoulder; flat departure that stays within reach | **smash:** flat versus downward. **net shot:** pace and distance |
| 4 | **Lift** | an underarm stroke from low, sent high and deep, **during a rally** | contact below net height; steeply rising; the rally is already in progress | **clear:** underarm. **high serve:** rally context is the only reliable separator. **net shot:** rises high and deep |
| 5 | **Net Shot** | a soft stroke from near the net, crossing close to the tape | contact and landing in the front third; minimal height gain | **drop:** played FROM the net. **lift:** stays low and short |
| 6 | **High Serve** | the rally's opening stroke: a legal underarm serve sent high and deep | opens the rally; low contact (legal serve, proxy about 1.15 m); rises high and travels deep | **lift:** opens the rally. **flick serve:** high from the start. **low serve:** deep, not short |
| 7 | **Flick Serve** | a rally-opening serve prepared like a low serve, flicked quickly up and relatively flat over the receiver | opens the rally; short-serve preparation; passes over the receiver's reach | **low serve:** passes over rather than dropping short. **high serve:** lower, faster, from short-serve preparation |
| 8 | **Low Serve** | a rally-opening serve that just clears the net into the front of the service court | opens the rally; low contact; crosses close to the tape and descends near the short service line | **flick serve:** drops short. **high serve:** short, not deep |

**Positive and negative examples, boundary cases and confusion pairs** are given per class in the JSON. The rulings that matter most:

| case | ruling |
|---|---|
| a slow smash or a fast drop | `UNCERTAIN`, between [smash, drop] |
| a drop that lands mid-court | `UNCERTAIN`, between [drop, clear]. Never rounded to the nearer |
| contact height between overhead and underarm | `UNCERTAIN`, between [clear, lift] |
| a net shot that pops up high | label the stroke as executed; `UNCERTAIN` if unclear |
| a push, a block, a net kill, a press | **not a class.** `UNCERTAIN` with reason `OUTSIDE_NINE_CLASSES` and `observed_as` set to the stroke. Push is **never** mapped to drive, and net kill **never** to net shot |
| the window starts mid-action after a cut, and it is unclear whether the rally was in progress | `UNCERTAIN`, between [lift, high_serve] |
| a serve whose flight is not visible long enough to tell the subtype | `UNCERTAIN`, between the serve classes |

## 3. Serves, the strictest rules

- **No generic Serve label exists, and none may be created.** Every serve is high, flick, low, or `UNCERTAIN` between them.
- **A serve must open the rally.** The label record carries `evidence.rally_opening: true`, and the validator refuses a serve without it.
  - Conversely, a rally-opening stroke can never be a lift.
- **The subtype is never inferred from:** shuttle height, speed, trajectory heuristics, court position, frame timing, a model's prediction or confidence, or a reference dataset's generic "serve" label.

## 4. Review states, and how the brief's terms map onto them

**The guide's three states are kept.** They are not classes, and they never enter training as a class.

| state | use it when |
|---|---|
| `UNCERTAIN` | a stroke happened and you cannot confidently name it. `between` may list the 2 or more classes it lies between; `reason` says why |
| `NOT_A_STROKE` | no stroke at this contact: a miss, a let, a replay, a detector event with nothing behind it |
| `INSUFFICIENT_EVIDENCE` | you cannot see enough to judge: occlusion, blur, the shuttle never visible, the contact off-frame, a cut or a timestamp problem inside the window |

**The brief asks for `UNKNOWN`, `AMBIGUOUS` and `UNLABELABLE`.** This proposal maps them rather than adding tokens:

| brief term | maps to |
|---|---|
| `UNKNOWN` | `UNCERTAIN` with no `between` |
| `AMBIGUOUS` | `UNCERTAIN` with `between` naming 2 or more classes |
| `UNLABELABLE` | `INSUFFICIENT_EVIDENCE` |
| `REVIEW_REQUIRED` (the guide's alias) | `UNCERTAIN` |

**Why map instead of adding tokens:** `AMBIGUOUS` is already a reserved measurement state in the evidence vocabulary (`src/components/shot_features.py`). A second meaning in one pipeline is a defect the guide was written to avoid.

**The owner decided on 2026-10-12 to keep this mapping (§10).** The terms are accepted as *input* and mapped, with `mapped_from` kept. As *stored* states they are refused.

## 5. Observation rules

| situation | rule |
|---|---|
| occlusion | label only when the preparation or contact AND the shuttle's direction after contact are visible. Contact occluded but the flight before and after is clear: label, set `contact_visible=false`, give `contact_uncertainty_s`. Otherwise `INSUFFICIENT_EVIDENCE` |
| incomplete video | a contact within 15 frames of either end of the video: **always** `INSUFFICIENT_EVIDENCE`, with `window_complete=false`. The frozen feature contract needs all 31 frames, so a class label there could never become a sample. The validator refuses any other label on an incomplete window (`INCOMPLETE_WINDOW_REQUIRES_INSUFFICIENT_EVIDENCE`) |
| camera cut | a cut inside the window that hides the contact or the post-contact flight: `INSUFFICIENT_EVIDENCE`. Replay footage is never labelled; a replay-only event is `NOT_A_STROKE` |
| timestamp uncertainty | labels anchor to the contact's presentation timestamp (PTS), never to frame / fps alone. An unreliable time at the contact, or a timestamp gap in the window: `INSUFFICIENT_EVIDENCE` |

## 6. The workflow (two independent passes, then adjudication)

**The rules:**

1. **Two passes by two different annotators,** blind to each other and to model output.
   - Pass 1 needs `STROKE_ANNOTATE_PASS_1` in the permission ledger; pass 2 needs `STROKE_ANNOTATE_PASS_2`.
   - One person may hold both permissions, but never records both passes of one event.
2. **Agreement:** the same class, or the same review state. `between` sets are compared as sets.
3. **Adjudication:** every disagreement goes to a **third** person holding `STROKE_ADJUDICATE` who annotated neither pass.
   - The decision and its reason are **appended**: both original labels stay in the history and in every export.
   - An adjudicator cannot "correct" a pass: a correction may supersede only the same reviewer's own record for the same pass.
4. **Blinding:** every record attests what the labelling tool showed.
   - `blinding.model_output_shown` must be `false` for every pass and every adjudication: no AI-generated suggestion, ever.
   - `blinding.other_pass_shown` must be `false` for passes 1 and 2.
   - A record without the attestation is refused.
5. **Finality:** a single pass is never final. Only agreement of both passes, or an adjudication, makes a label final.
6. **History:** append-only and hash-chained.
   - A correction appends a superseding record. **Nothing is overwritten.**
   - A history whose chain is broken accepts nothing more until it is investigated.

**The label record** (`stroke_label_record/1`, in the JSON):

- the contract version;
- the event: video sha256, contact frame, PTS time and its source, who marked the contact;
- the pass;
- the reviewer id;
- the label: class id and name, or a review state with `between`, `reason` and `observed_as`;
- the evidence: contact and flight visible, rally opening, cut in window, timestamp reliable, window complete, contact uncertainty;
- the confidence.

**The validator** (`annotation_contract.validate_label`) refuses a record that:

- uses a class id outside 0–8, or a name that disagrees with its id;
- gives both or neither of a class and a review state;
- labels a serve without rally opening, or a rally-opening lift;
- has a `between` list of fewer than two classes;
- uses `observed_as` other than with `OUTSIDE_NINE_CLASSES`;
- names an unknown review state (including the brief's aliases);
- gives anything but `INSUFFICIENT_EVIDENCE` on an incomplete window.

## 7. Tooling (Phase D audit)

**The existing tool, `streamlit_app/manual_stroke_annotation_app.py` with `manual_stroke_annotation_service.py`:**

- **What it has:**
  - nine labels plus the three review states;
  - an ACTIVE reviewer required;
  - append-only storage with record digests and an audit log;
  - a rights gate on intake;
  - 31-frame window validation;
  - export with re-checks.
- **What it lacks:**
  - **two independent passes and adjudication** (one label per candidate, latest wins);
  - **a scope check** (any ACTIVE reviewer may label);
  - contract versioning;
  - contact-event anchoring with PTS time;
  - a hash-chained history.

**What was added: the back end, not a second app.** `src/stroke_temporal/annotation_store.py` (`stroke_annotation_store/1`):

- passes gated by **ledger permissions** (not registry scopes);
- independence;
- adjudication by a third person;
- superseding corrections;
- agreement, the adjudication queue and the resolved labels;
- export with contract and store hashes;
- **an export in the guide's own schema** (`export_guide_schema`, guide §9). Absent fields are null with a reason in the guide's evidence vocabulary;
- chain verification.

**Sandbox stores** for tests and annotator training are refused under `data/` and `outputs/`, so sandbox labels can never mix with real ones.

**Tested,** with synthetic fixtures in temporary folders only:

- `tests/test_stroke_readiness_gates.py` test 08;
- `tests/test_stroke_annotation_governance.py` tests 11 to 13.

**The integration plan** (not done; it needs the contract approved and people registered first):

1. Point the app's save action at `Store.append`, with a pass selector. The app hides the other pass and any model output.
2. Add an adjudication view that lists `Store.adjudication_queue()` to adjudicators only.
3. Replace the candidate source with contact events (event id, PTS time) and the window view the app already has.
4. Export with `Store.export()`. Its contract and store hashes go into the training dataset manifest, which the pre-training gate checks.

**Access control:**

- **The infrastructure is local files.**
- **Authorisation:** identity comes from the reviewer registry (ACTIVE, role); permission comes from the hash-chained ledger (`STROKE_ANNOTATION_GOVERNANCE.md`).
- **Every record is attributable and tamper-evident.**
- **There is no login system,** so the app runs on the reviewer's own machine, as the existing apps do.

## 8. What approval requires (your decisions)

1. **An approving authority.**
   - Register one person with role `APPROVING_AUTHORITY` in `config/reviewer_registry.json`. The project's own annotation policy names this role.
   - Grant them `STROKE_CONTRACT_APPROVE` as `PROJECT_OWNER`, with a written authorisation reference.
   - They must hold no labelling permission.
2. **Review** the nine definitions, the serve rules, the boundary rulings and the open differences in §9. Edit the JSON if needed; any edit changes its sha256.
3. **Review-state tokens:** decided by the owner on 2026-10-12. The three states are kept and the terms are mapped (§10).
4. **Approve:**

   ```text
   python -X utf8 scripts/stroke_annotation_governance.py approve-contract --approver ID --reference REF --confirm
   ```

   This records an approval of the current version and bytes. A later edit makes it `STALE`.
5. **Grant the labelling permissions:**
   - `STROKE_ANNOTATE_PASS_1` and `STROKE_ANNOTATE_PASS_2` to two annotators;
   - `STROKE_ADJUDICATE` to a third person.

**Until 1 and 4 happen, contract approval stays `BLOCKED`.** Every label outside a test sandbox is refused.

## 9. The contract against the annotator guide: every difference

**Compared:** `docs/STROKE_ANNOTATION_GUIDE.md` (taxonomy `production_9_class_v1`) against this contract, clause by clause.

**"Same"** rows are listed so that the comparison is visibly complete.

| # | topic | guide says | contract says | status |
|---|---|---|---|---|
| 1 | the nine classes, order, spelling | Smash … Low Serve; stored snake_case, shown in title case | the same names, in the same order | same |
| 2 | **class numbering** | was a `#` column numbered 1–9 | ids **0–8** (the frozen production contract) | **resolved 2026-10-12.** The guide now shows the canonical ids 0–8, with the app's keyboard keys 1–9 in a separate "App key" column labelled as keys, not ids |
| 3 | unit of annotation | "stroke events, not frames"; every sample is a 31-frame window | one **contact event**: a detector event, or a contact the annotator marks | **differs.** The guide has no annotator-marked contact; a wrong contact frame is `INSUFFICIENT_EVIDENCE`. The contract lets the annotator mark a missed contact (`contact_marked_by: ANNOTATOR`) |
| 4 | timing anchor | `contact_frame`, `fps` | the contact's **PTS time** (`contact_time_s`, `time_source`), never frame / fps alone | **differs.** The contract adds a field; it removes nothing |
| 5 | **incomplete window** | never padded; **rejected** | was "`INSUFFICIENT_EVIDENCE` unless decidable"; **now always `INSUFFICIENT_EVIDENCE`** | **resolved this round,** toward the guide (§11) |
| 6 | review states | `UNCERTAIN`, `NOT_A_STROKE`, `INSUFFICIENT_EVIDENCE` | the same three, plus `between`, `reason` and `observed_as` on `UNCERTAIN` | **differs.** The contract adds structure; the tokens are the same |
| 7 | brief / other aliases | all four terms in one table, with the same rules | `UNKNOWN` → `UNCERTAIN` with no `between`; `AMBIGUOUS` → `UNCERTAIN` with 2+ classes; `UNLABELABLE` → `INSUFFICIENT_EVIDENCE`; `REVIEW_REQUIRED` → `UNCERTAIN` | **resolved 2026-10-12** (owner decision 1; §10) |
| 8 | strokes outside the nine | Block, Net Kill, Push, Kill, Press, generic Serve → "a review state" | `UNCERTAIN` with reason `OUTSIDE_NINE_CLASSES` and `observed_as` ∈ {block, push, net_kill, press, other} | **differs.** The contract names the state. The guide's "Kill" has no `observed_as` value of its own; it is recorded as `other` |
| 9 | forbidden mappings | Serve→High Serve, Push→Drive, Block→Net Shot, Kill→Smash | all of those, plus lift→clear, net_shot↔net_kill, and any serve subtype→generic serve | the contract is a **superset** |
| 10 | serve legality proxy | contact ≈ 1.15 m | the same | same |
| 11 | a serve opens the rally | the one reliable lift / high-serve separator | required `evidence.rally_opening: true`; a rally-opening lift is refused | same rule; the contract enforces it |
| 12 | **AI suggestions** | **no AI-generated suggestion is ever shown** (passes and adjudication) | every record attests `blinding.model_output_shown: false` | **resolved 2026-10-12** (owner decision 2): stricter than the earlier recommendation, which would have allowed suggestions to the adjudicator |
| 13 | **finality of a label** | two blind passes, then adjudication; "a single pass is never final" | the same, enforced by the store, the training dataset and the legacy export | **resolved 2026-10-12** (owner decision 2) |
| 14 | who may label | "a person", via the app | a person holding the pass permission in the ledger | **differs.** Permission is now explicit |
| 15 | export `annotator` | a list of two, plus `adjudicator` and `resolved_via` | the same (`export_guide_schema`) | **resolved 2026-10-12** |
| 16 | `annotation_status` | `"APPROVED"` = human approval recorded | `APPROVED` = resolved by agreement or adjudication; a review state is reported by name | compatible; the meaning is narrowed |
| 17 | `annotation_timestamp` | now in both §4 and the §9 example | exported: when the label became final | **resolved 2026-10-12** |
| 18 | `video_sha256` vs `sha256` | §4 now says "the video's sha256 (exported as `sha256`)" | the record uses `video_sha256`; the export uses `sha256` | **resolved 2026-10-12** |
| 19 | `player_id` / `track_id` | "where available" | not part of a stroke label (hitter identity is a separate layer) | exported as null with reason `UNAVAILABLE` |
| 20 | null values | null **with a reason**, in the evidence vocabulary | `MISSING:` or `UNAVAILABLE:` plus a cause | **aligned this round** |
| 21 | row identity / duplicates | `event_key` (non-unique) plus `sample_id` per row | `event_key` = one physical contact (video sha256 + contact frame); each record's `entry_sha256` identifies the row | the same idea, different field name for the row id |
| 22 | where you work | `manual_stroke_annotation_app.py` is authoritative | the store is the back end; wiring the app to it is planned (§7) | **open,** until the contract is approved |
| 23 | current status | "0 rights-cleared videos" (2026-09-26) | still 0 (`STROKE_DATA_AND_TRAINING_READINESS.md` §A) | same |

**Rows 2, 7, 12 and 13 were decided by the owner on 2026-10-12, and the guide was edited to match.**

- The guide's pre-edit copy is in `outputs/stroke_classification/rollback/owner_policy_20261012/files/docs/STROKE_ANNOTATION_GUIDE.md`.
- **What remains open is row 22:** wiring the existing app to the two-pass store, which waits for an approved contract and registered people.
- Rows 3, 4, 6, 8, 14, 16, 19 and 21 are additions or differences of field name, not conflicts.

## 10. Decision record: `UNKNOWN`, `AMBIGUOUS`, `UNLABELABLE`

**The question:** should the brief's three terms become stored review states, or stay mapped onto the guide's existing three?

| | proposed by the brief | existing (guide and contract) |
|---|---|---|
| terms | `UNKNOWN`, `AMBIGUOUS`, `UNLABELABLE` | `UNCERTAIN` (with optional `between`), `NOT_A_STROKE`, `INSUFFICIENT_EVIDENCE` |
| what is covered | "cannot name it", "between classes", "cannot be labelled" | the same three situations, **plus** "no stroke here", which the brief's set has no token for |

**Option A: retain the mapping (recommended; the contract does this).**

- **Consequences:**
  - no schema change, no migration, no new test;
  - one meaning per token in the pipeline: `AMBIGUOUS` stays a measurement state in `src/components/shot_features.py`, never a human decision;
  - `NOT_A_STROKE` stays distinct (the brief's set would fold it into `UNKNOWN` or `UNLABELABLE`);
  - the brief's words remain usable in conversation and in reports, through the table in §4.
- **Cost:** a reader must use the mapping table.

**Option B: add distinct states.** Either replace the three, or add three more to make six.

- **Consequences:**
  - `AMBIGUOUS` would mean two things in one pipeline. A query for `AMBIGUOUS` would return both measurements that did not settle and human abstentions.
  - Six states split one decision across synonyms (`UNKNOWN` vs `UNCERTAIN` with no `between`), so agreement between passes falls for no real disagreement. That would make the agreement minimum harder to meet for a vocabulary reason, not a quality one.
- **What it would require:**

  | step | work |
  |---|---|
  | schema | `stroke_label_record/2`; `REVIEW_STATES` in the contract and the validator; `contract_version` `nine_class_annotation_contract/2` (a new approval) |
  | evidence vocabulary | rename the measurement state, or namespace both (for example `EVIDENCE_AMBIGUOUS` vs `REVIEW_AMBIGUOUS`). That touches `shot_features.py` and its consumers |
  | store migration | none for real data, because there is none. Sandbox stores are disposable. If real `/1` records existed: append-only translation records that supersede, never edits |
  | agreement | decide whether `UNKNOWN` and `UNCERTAIN` without `between` agree; `_label_token` in the store changes accordingly |
  | exports | `export_guide_schema` maps states into `annotation_status`; the guide's §5 table is rewritten |
  | compatibility tests | `/1` and `/2` records both validate under their own contract versions and are refused under the other; a `/1` → `/2` translation is lossless and recorded; `AMBIGUOUS` never appears unnamespaced in both vocabularies; agreement is unchanged on the existing synthetic corpus; the old exports stay byte-identical for `/1` stores |

**Decision (owner, 2026-10-12): Option A.** Keep the three canonical states and map the terms; introduce no new canonical state.

**Implemented as:**

- **`annotation_contract.map_review_term`** converts an input term to its canonical state.
  - It **refuses** a term whose `between` contradicts it: `UNKNOWN` with classes listed, or `AMBIGUOUS` with fewer than two. It never guesses.
  - It keeps the annotator's term as `label.mapped_from`.
- **The store applies it before validation,** so a stored record never carries an alias as its state.
- **The validator rejects** a `mapped_from` inconsistent with the mapping.
- **Agreement is computed after mapping.** `AMBIGUOUS` [drop, smash] against `UNCERTAIN` [smash, drop] agrees.
- **The guide's `REVIEW_REQUIRED` is included,** mapped to `UNCERTAIN`.

None of Option B's migration work is needed. Tests: governance test 21.

## 11. Changes this round (2026-10-11)

**`1f37f32f…` → `71296055…`.** Nothing had approved the old bytes, so no approval was invalidated.

| change | why |
|---|---|
| `status_note`: approval through the hash-chained approval log by a `STROKE_CONTRACT_APPROVE` holder | the single-file approval was replaced by the governance model |
| `workflow.passes` / `workflow.adjudication`: ledger permissions instead of registry scopes; originals kept on adjudication | registry scopes grant nothing for stroke work any more |
| `observation_rules.incomplete_video`: always `INSUFFICIENT_EVIDENCE` | aligned with the guide (§9 row 5) and with the frozen 31-frame feature contract |
| `guide_precedence` (new): the stricter rule applies to an unresolved difference | rows 12 and 13 of §9 |

**The nine classes, their ids, definitions, serve rules, boundary rulings and forbidden mappings are unchanged.**

## 12. Owner policy decisions (2026-10-12)

**`71296055…` → `2df5f6e1…`, still `PROPOSED_NOT_APPROVED`.** Nothing had approved the previous bytes.

| change | decision |
|---|---|
| `owner_decisions` (new): the three decisions, recorded as **policy, not approval** | 1–3 |
| `brief_term_mapping`: "map, never add", plus `REVIEW_REQUIRED` | 1 |
| `workflow.blinding` and `workflow.finality` (new); `label_record_schema` adds a required `blinding` and `label.mapped_from` | 2 |
| `class_id_source` (new): ids 0–8 from the protected `config/stroke_taxonomy.production.json`; the validator now also checks the contract against it (`CLASS_IDS_DIFFER_FROM_THE_CANONICAL_MAPPING`) | 3 |
| `guide_precedence`: reconciled on 2026-10-12; the stricter rule still applies to anything found later | 3 |

**The label record schema id stays `stroke_label_record/1`:**

- the contract has never been approved;
- no real label exists;
- so no stored record needs migrating.

**What was not changed:**

- the nine names and their order;
- `config/stroke_taxonomy.production.json`;
- `STROKE_LABEL_SPECIFICATION.json`;
- the served checkpoint;
- any dataset (governance test 23).

**Rollback:** byte-exact copies of the contract, the guide and every other file this round modified are in `outputs/stroke_classification/rollback/owner_policy_20261012/` (`SNAPSHOT.json` lists their hashes).

## 13. One versioned contract across every layer (verified 2026-10-12)

**`tests/test_stroke_production_readiness.py` test 08 pins every layer to the same nine names, in the same order, with ids 0–8:**

- the protected `config/stroke_taxonomy.production.json` (ids);
- `config/stroke_taxonomy.dataset.json`;
- `labels.classes()` and `label_to_index()`;
- this contract;
- `canonical_class_ids()`;
- the training config's taxonomy reference (`config/stroke_taxonomy.production.json`, 9 classes, 104 features);
- the frozen evaluation protocol's class-mapping hash (`d1e90ea4…` = sha256 of the ordered list);
- inference, which refuses a checkpoint whose `taxonomy_version` or class list differs;
- the classifier, which uses `labels.classes()`.

**The app's keyboard keys 1–9 are keys, not ids.**

**One naming split, documented rather than changed:** the same ordered list carries two version names.

| file | version name | used by |
|---|---|---|
| `config/stroke_taxonomy.production.json` (protected, carries the ids) | `stroke-9-class-v1` | the training config |
| `config/stroke_taxonomy.dataset.json` (the label vocabulary) | `production_9_class_v1` | this contract, the labels module, the dataset and inference |

- **Test 08 asserts that each layer names the file it reads,** and that the two lists are identical, so a divergence fails.
- **Renaming either** would change a protected file or the live training config, so it is left as an owner decision.

**Test 09:** contradictory records and class lists are rejected rather than guessed:

- a class id whose name disagrees (id 1 named smash);
- ids outside 0–8, booleans and strings;
- both a class and a review state;
- `UNKNOWN` with classes listed;
- a contract with two classes merged into one.
