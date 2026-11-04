# Four-player stroke classification: owner decisions

**Version:** 1.2 (2026-10-21). 1.1 added the owner's proposals; 1.2 adds the review-phase recommendations. All are pending approval. **Status: every decision below is PENDING.** Nothing here approves a taxonomy, clears footage, records consent, registers a person or grants a permission.

**Companion documents:**
- `FOUR_PLAYER_ACCEPTANCE_CRITERIA.md`: perception and pipeline criteria (proposal);
- `FOUR_PLAYER_DATA_READINESS_CHECKLIST.md`: evidence required before training, split policy and the development sequence.

**Evidence labels:**

| label | meaning |
|---|---|
| **[V]** | verified on local files; the source is named (this round, or the 2026-10-21 audit `FOUR_PLAYER_SIXCLASS_STROKE_AUDIT.md`) |
| **[H]** | a historical finding from an earlier report, not re-verified this round |
| **[R]** | a recommendation or proposal, for the owner to accept or reject |
| **[D]** | an owner decision, still pending |

**Roles are the project's own** (`src/stroke_temporal/governance.py`):

| role | who it is |
|---|---|
| `PROJECT_OWNER` | the owner; a reserved system identity, never a reviewer |
| `STROKE_CONTRACT_APPROVE` | approves the annotation contract |
| `STROKE_REQUIREMENTS_APPROVE` | approves data requirements, the dataset manifest and the held-out freeze |
| `DATASET_RIGHTS_REVIEW` | records footage rights decisions |
| `STROKE_ANNOTATE_PASS_1` / `_PASS_2` | annotators |
| `STROKE_ADJUDICATE` | adjudicator |

`STROKE_CONTRACT_APPROVE`, `STROKE_REQUIREMENTS_APPROVE` and `DATASET_RIGHTS_REVIEW` are granted only by `PROJECT_OWNER`. The two approval roles also require the registry role `APPROVING_AUTHORITY`.

---

## One-page summary: the three immediate decisions

Today nothing can start [V]:
- four-player training readiness is `TRAINING_BLOCKED`, 0 of 8 gates, 0 supervised examples;
- the annotation app refuses all 9 real videos it offers.

These three decisions unblock the first real annotation, in order:

| # | decision | decided by | recorded in (existing mechanism) | state today [V] | what it unblocks |
|---|---|---|---|---|---|
| **1** | **Approve the doubles stroke taxonomy:** label list, definitions, out-of-scope handling, source mappings (Decision A) | `PROJECT_OWNER` (taxonomy); a `STROKE_CONTRACT_APPROVE` holder (contract text) | `config/doubles_stroke_taxonomy.json` (absent; `id`, `labels`, `owner_approval_reference`, `mappings`, checked by `training_readiness.taxonomy_problems`); contract approvals log `config/stroke_annotation_contract.approvals.jsonl` (absent) | no doubles taxonomy; the app runs a **7-label draft** (`DRAFT_NOT_APPROVED`); the nine-class contract is `PROPOSED_NOT_APPROVED` | stroke labels that can ever be training data; gate `OWNER_TAXONOMY` |
| **2** | **Resolve footage rights and consent for eligible doubles video** (Decision B) | the session owner who holds the signed consent documents (consent entry); a `DATASET_RIGHTS_REVIEW` holder (decision) | `config/footage_rights_declaration.json`, `config/first_party_recording_consent.json`, `config/footage_rights_review_ledger.jsonl` (absent) | 0 rights declarations; 0 consent declarations; no rights-review log; no rights reviewer; **0 `RIGHTS_CLEARED` videos** | any real annotation; gate `RIGHTS_CLEARED_DOUBLES_FOOTAGE` |
| **3** | **Register authorised annotators and reviewers** (Decision C) | `PROJECT_OWNER` (or an effective contract approver, for labelling permissions) | `config/reviewer_registry.json` (identity) + `config/stroke_permission_ledger.jsonl` (permissions; absent) | 1 registered reviewer, **no permission**; no ledger | the gate's `reviewer_authorization` check; the app's annotate / review roles |

**Not decided here, and not to be assumed:**
- the taxonomy (this package lists alternatives only);
- any rights status;
- any person's authority;
- acceptance thresholds (a proposal only);
- training readiness;
- production readiness.

---

## Owner proposals — pending explicit approval

**Recorded:** 2026-10-21. **Status: PROPOSED — NOT APPROVED.**

This records the owner's latest proposals as stated. **It is not an approval record.** It does not change the taxonomy, any mapping, any record or any gate.

| item | the owner's proposal | settled? |
|---|---|---|
| **taxonomy direction** | a **six-class** stroke taxonomy | **Direction only.** Not settled: the six labels, the class definitions, the mapping rules, the taxonomy id and version, the approver and the approval reference |
| **excluded class** | **UNRESOLVED.** The owner's response specified `out`. That does not identify one of the seven proposed labels (`smash`, `clear`, `drop`, `drive`, `net_shot`, `lift`, `serve`) | **No.** No label has been excluded, and none is assumed |
| **push/rush** | kept **unresolved / unknown pending explicit review**. Not mapped to another class, and not added as an approved class | **No.** The review, who performs it and its outcome are pending |
| **approval status** | **PROPOSED — NOT APPROVED** | — |
| **training authorisation** | **NONE** | — |
| **production authorisation** | **NONE** | — |

**Clarification needed from the owner:**

1. Which one of the seven proposed labels is excluded under the six-class direction? Please name it exactly as written in the list.
2. How should shots of the excluded label be recorded?

**What this proposal does not do:**

- **No taxonomy record is created or changed.**
  - `config/doubles_stroke_taxonomy.json` stays absent.
  - The authoritative nine-class taxonomy `config/stroke_taxonomy.production.json` (a protected file) is unchanged.
  - The annotation app's seven-label draft `four_player_annotation/config/taxonomy.draft.json` is unchanged and stays `DRAFT_NOT_APPROVED`.
  - The annotation contract and its approvals log are unchanged.
  - The acceptance criteria are unchanged.
- **No alternative in Decision A.3 is selected.** A.3 still lists them unchanged, and every field of the owner record (A.4) is still pending.
- **Unknown, unresolved, out-of-scope, missing and ambiguous labels stay statuses, never a stroke class.** No existing or future record is converted into a class by this proposal.
- **Synthetic practice data stays practice only** and never becomes training data.
- **Gates are unchanged:** `TRAINING_BLOCKED` (0 of 8 gates), `INTEGRATED_DISABLED`, `LEGACY_ALL_OFF`.

---

## Review-phase recommendations — PROPOSED — NOT APPROVED

**Recorded:** 2026-10-21. **Status: PROPOSED — NOT APPROVED.**

These are recommendations for the review phase. None is an approved project decision, and none changes the taxonomy, a mapping, a record or a gate.

**How they relate to the owner proposal above:** the six-class direction stays recorded and pending. These recommendations defer the six-versus-seven choice until eligible, permitted doubles annotations have been reviewed. The excluded label is still UNRESOLVED.

**Taxonomy**
- Keep all seven candidates (`smash`, `clear`, `drop`, `drive`, `net_shot`, `lift`, `serve`) during the review phase.
- Do not exclude a class merely to reach six.
- Defer the final six-versus-seven decision until eligible, permitted doubles annotations have been reviewed.
- Leave the authoritative nine-class taxonomy (`config/stroke_taxonomy.production.json`, protected) unmodified.
- Do not overwrite the app's seven-label draft (`four_player_annotation/config/taxonomy.draft.json`).

**Push / rush**
- Keep it unresolved and unknown pending review.
- It is not an approved class and is not mapped automatically to `drive`, `net_shot` or any other class.
- Candidate interpretations are recorded only as evidence (the "draft labels it might be" candidates on a `POSSIBLE_PUSH_RUSH` reading).

**Serve**
- Keep `serve` as a separate draft candidate.
- Do not introduce subtypes into the main taxonomy without explicit owner review.
- Alternatives for future consideration:
  - one `serve` class;
  - serve subtypes (high / flick / low, as in the nine-class taxonomy);
  - a separate rally-opening event type outside the stroke classes.

**Clear**
- Keep `clear` as a draft candidate. Rarity alone does not justify excluding it.
- Its frequency is **NOT MEASURED** until suitable, authorised annotations exist.

**Definitions**
- All stroke descriptions and boundary rules are provisional.
- Approval needs representative examples and a documented resolution of each ambiguity.

**Annotation protocol**
- Two independent, blind annotation passes on the same permitted sample.
- Disagreements are adjudicated by a separate authorised reviewer.
- Agreement is reported separately from correctness: agreement is consistency between two people, not ground truth.

**Definition-unclear events**
- The original label and its history are kept, and the event stays flagged for review.
- It is excluded from finalised evaluation labels until the definition is approved **and** an authorised reviewer re-checks the event.

**Approval**
- Only the designated project owner explicitly approves the final taxonomy, through the existing authorised workflow (`config/doubles_stroke_taxonomy.json`, absent today, with `owner_approval_reference`, checked by `taxonomy_problems`; contract text by a `STROKE_CONTRACT_APPROVE` holder).
- No approver, sign-off, approval date or approval record has been created.

**Tooling now available (draft-only):** a blind two-pass workflow in the annotation app (`four_player_annotation/blind.py`, the *Blind two-pass* tab).
- Pass annotators are told apart by the permission ledger (`STROKE_ANNOTATE_PASS_1` / `_PASS_2`) and the video's assignment.
- The video's assigned adjudicator fixes the sample and adjudicates.
- **Blindness holds inside the application for the identity the ledger recognises. It does not hold against someone typing another person's id (the app has no authentication) or opening the store file directly.** See `four_player_annotation/reports/BLIND_PROTOCOL_REPORT.md`.

---

## Decision A: stroke taxonomy [D]

**Owner proposals of 2026-10-21 are recorded in the section above. They are not an approval, and this decision stays pending.**

### A.1 Facts

| fact | label | source |
|---|---|---|
| The requested list `smash, clear, drop, drive, net_shot, lift, serve` has **seven** labels, though the target was "six classes" | [V] | the brief; the app draft `four_player_annotation/config/taxonomy.draft.json` holds exactly these seven, `DRAFT_NOT_APPROVED` |
| The authoritative project taxonomy is `stroke-9-class-v1`: smash, drop, clear, drive, lift, net_shot, high_serve, flick_serve, low_serve. Status `DECLARED_NOT_YET_SATISFIED_BY_ANY_CHECKPOINT`. A protected file; **not touched** | [V] | `config/stroke_taxonomy.production.json` |
| S² (3 doubles matches, 1,907 shots): push/rush 推撲球 **223 (11.7%)**; clear 長球 **19 (1.0%)**; drop 切球 74 (3.9%); serves 207 (short 173, long 34) | [V] | audit §2 |
| S² match 1 uses **15** labels; matches 2–3 only **9**. The 6 finer labels (126 shots) appear in match 1 only | [V] | audit §2 |
| The S² `server` column is a shot-type code (1 serve, 2 return, 3 dead ball), **not a player**. 9 rally-opening serves carry code 3 | [V] | S² README; audit §2 |
| S² `start_frame` is the **shot start**, not the shuttle contact | [V] | S² README |
| BFMD doubles strokes exist in **one** of 7 matches (D05): 926 labels, each at a hit frame. Lift 203, serve 198, push 131, smash 130, net shot 89, drive 81, drop 55, block 22, net kill 14, press down 3. **No clear** | [V] | audit §2 |
| BFMD singles uses 12 stroke classes, including block, push, press, net_kill and an undifferentiated serve plus flick_serve | [V] | audit §2 |

### A.2 Rules that hold whatever is chosen

- **`unknown`, `unresolved` and out-of-scope are not stroke classes.**
  - In the app, `UNKNOWN` (a person decided it cannot be told) and `UNRESOLVED` (not decided yet) are stroke **statuses** [V, `four_player_annotation/schema.py`].
  - An out-of-scope stroke is recorded as such, never forced into a class.
  - None of the three may appear in a class list, a mapping target or a class-balance count.
- **No silent merges.** The following never happen without an explicit, recorded owner mapping:
  - `push/rush` into `drive`;
  - `lift` into `lob` (or the reverse);
  - serve subtypes into another class;
  - any finer S² label into a coarser one.
- **The authoritative nine-class taxonomy is not edited.** A doubles taxonomy is a separate record. How it relates to the nine classes is itself a decision (A.4, field 3).

### A.3 Alternatives (none chosen)

| | **1. Six classes:** smash, clear, drop, drive, net_shot, lift; `serve` and `push/rush` explicitly out of scope | **2. Seven classes:** the list as given, retaining `serve` | **3. An owner-approved alternative based on coverage** (e.g. adding `push`, or a different set) |
|---|---|---|---|
| **class balance** (S² shares, illustrative only) | in-scope shots ≈ 77% of S²; clear 1.0% → about **1.3% of in-scope**; drop ≈ 5.0% of in-scope. **Clear is the binding rarity** | serve adds 10.9% (207 shots); clear stays ≈ 1.0% | depends on the set. Adding `push` covers the 11.7% that options 1 and 2 leave out. Clear stays rare under any set that keeps it |
| **mapping** | serves and push/rush map to *out of scope* (null target), not to a class. Finer S² labels (defensive drive, net drop, block, small drive, defensive lift, rear-court drive) each need an explicit target or null | as 1, but serves map to `serve`. **High / flick / low cannot be recovered from a single `serve`** | every source label needs an explicit target or null under the new list |
| **annotation** | annotators must recognise and mark serves and pushes as out of scope (not UNKNOWN). The contract must define the boundary between push and drive, and between push and net_shot | serve is easy to mark (the rally's first contact), but its subtypes are lost unless recorded separately | definitions must be written for every class, including any new one |
| **historical labels** | S² and BFMD D05 labels could map only for in-scope classes, and only if their rights ever change (both are unusable today, Decision B). S² match 1's finer labels need a rule; matches 2–3 cannot be split back | as 1, plus serves map. BFMD singles `serve` + `flick_serve` and S² short / long serve collapse into one class | as 1, with a mapping table per source |
| **evaluation** | macro-F1 over six classes; clear will dominate the error bars; report the out-of-scope rate separately | macro-F1 over seven; serve is near-trivial to recognise (rally position), so **report the scores with and without serve** | as for the chosen set; per-class minimums apply to every class kept |
| **relation to the nine classes** | subset of the nine (serves excluded) | not a subset: one `serve` vs three serve subtypes | to be stated |

**[R] Not a choice, a note of evidence:**
- Whichever list is chosen, **clear will need targeted footage** (drills) to reach any per-class minimum.
- If `push` is excluded, roughly **one in nine doubles shots** will be recorded as out of scope.

### A.4 Owner record (fields to fill; all blank)

| field | value |
|---|---|
| 1. selected taxonomy: id and version | *pending* |
| 2. class list (each with a one-line definition and an example rule, e.g. "clear: overhead shot from the rear court travelling high to the opponent's rear court") | *pending* |
| 3. relation to `stroke-9-class-v1` (separate taxonomy / projection / subset) | *pending* |
| 4. out-of-scope strokes and how they are recorded | *pending* |
| 5. label mapping per source: S² (15 labels), BFMD doubles D05 (10 values), BFMD singles (12 classes). Each source label → target class or null | *pending* (mapping does not make a source usable; rights decide that) |
| 6. treatment of ambiguous labels (UNKNOWN) and missing labels (UNRESOLVED; never exported as training data) | *pending* |
| 7. treatment of S² match-1 finer labels vs matches 2–3 | *pending* |
| 8. approval date | *pending* |
| 9. authorised approver (`PROJECT_OWNER`; and a contract approval by a `STROKE_CONTRACT_APPROVE` holder for the definitions) | *pending* |
| 10. `owner_approval_reference` (where the signed decision is kept) | *pending* |

---

## Decision B: footage rights and consent [D]

### B.1 Permission types (the project's own vocabulary)

The rights gate (`src/stroke_temporal/data_readiness.py`) knows five uses: `storage`, `annotation`, `training`, `evaluation`, `product`. A `RIGHTS_CLEARED` decision names which of them it covers (`rights_review.USES`) [V].

| permission | gate use | needs in the rights declaration | needs in the consent declaration | other conditions |
|---|---|---|---|---|
| store the footage | `storage` | a valid declaration (accepted rights basis) | — | no `LICENSE_BLOCKED` finding for the bytes |
| annotate it | `annotation` | as storage | `temporal_annotation: true` | approved annotation contract; two annotators + a separate adjudicator assigned; consent session id; near-duplicate check recorded |
| train models on it | `training` | `commercial_training_permitted: true` | `commercial_ml_training: true`, `temporal_annotation: true` | a partition assigned (TRAIN / DEV / HELDOUT) |
| evaluate models on it | `evaluation` | `commercial_training_permitted: true` | `commercial_ml_training: true`, `temporal_annotation: true` | a partition; footage marked `CONSUMED_FINAL_TEST` may not be HELDOUT again |
| deploy a product on it | `product` | `deployment_permitted: true` | `commercial_model_deployment: true` | — |
| share derived annotations / publish results | **no gate use exists** | `derived_clip_redistribution_permitted`, `third_party_upload_permitted` are recorded fields | `third_party_processing`, `restrictions` | **[D]** the owner must decide a policy. No gate enforces publication today [V] |

**Participant consent** (`config/first_party_recording_consent.json`, gate rule) [V]:
- every identifiable person is listed, each with their own signed consent document;
- `declaration_status: COMPLETE`;
- withdrawal must be supported: a withdrawn person's samples are removed;
- minors need a parent or guardian's signature.

The consent entry is written by **the person who ran the session and holds the signed documents**, never by a coding agent.

**Never evidence of permission** [V, `first_party_recording_consent.json`; rights basis refusals]:
- local possession;
- public availability;
- a dataset's label or README;
- a GitHub or Creative Commons licence (these exclude personality rights);
- the project owning the camera;
- a venue's or club's permission;
- players being aware or adult;
- a verbal yes;
- "the model needs more data".

**Refused rights bases:** `DOWNLOADED_FROM_YOUTUBE`, `BROADCAST_RECORDING`, `PUBLICLY_AVAILABLE`, `FOUND_ONLINE`, `RESEARCH_DATASET_WITH_UNCLEAR_VIDEO_RIGHTS`.

### B.2 Rights status (existing evidence only; nothing changed)

| footage | local | status today | evidence |
|---|---|---|---|
| **BFMD doubles, 7 matches** (`dataset/BFMD_data/videos_doubles`) | yes | **BLOCKED**: `LICENSE_BLOCKED` for production; terms "solely for non-commercial academic research and must not be redistributed"; video © BWF TV. The gate treats `BFMD_DOUBLES` as research-only | [H] `reports/bfmd_rights_assessment.md` (verbatim terms); [V] `data_readiness.RESEARCH_ONLY` |
| BFMD singles, 12 matches | yes | blocked (same terms) | [H] same |
| ShuttleSet (41) + BadmintonDB (9) broadcasts (`data/raw/broadcast`) | yes | 49 `LICENSE_BLOCKED`, 1 `NEEDS_HUMAN_RIGHTS_REVIEW` (per-file provenance records) | [V] audit §2 |
| FineBadminton-20K (29 of 70), Fine-Badminton (10), VideoBadminton (1,872 clips) | yes | research-only or undeclared (BWF broadcasts; CC BY-NC conflict; no dataset licence) | [H] earlier audits; [V] `RESEARCH_ONLY` lists FineBadminton and VideoBadminton |
| S² (labels only) | labels only | no licence file; its footage is BWF broadcasts, not held | [V] audit §2 |
| operator uploads (7) and external validation (6) | yes | 0 `RIGHTS_CLEARED`. Registry: 2 `LICENSE_BLOCKED`, 3 `NEEDS_HUMAN_RIGHTS_REVIEW`. The real gate: 8 of the 9 videos the app offers `BLOCKED`, 1 `FAIL` | [V] this round |
| the synthetic demo video | outside the repository | cleared **by its own synthetic records, for annotation only and for this file only**. Never training data | [V] this round |

**The seven BFMD doubles matches stay blocked** unless a verified rights decision changes their status through the established workflow: a declaration, consent where required, and a `RIGHTS_CLEARED` decision by a `DATASET_RIGHTS_REVIEW` holder. Under the project's own refused-basis list, broadcast recordings cannot qualify.

### B.3 When a first-party doubles recording becomes eligible (requirements; decisions left to the rights authority)

1. **Recording.** Recorded by or for the project (`SELF_RECORDED_OWN_EQUIPMENT`, `SELF_RECORDED_VENUE_PERMISSION` or `COMMISSIONED_WITH_WRITTEN_RIGHTS`). The venue's terms are on file.
2. **Rights declaration** for the exact bytes (sha256), with: `rights_basis`, `rights_evidence`, `commercial_training_permitted`, `deployment_permitted`, `player_consent_obtained`, `player_consent_evidence`, `declared_by`, `declared_at`.
3. **Consent declaration** for the session. Every person who appears is listed with their own document reference, including any umpire, coach or spectator who is identifiable. The required fields are `commercial_ml_training`, `commercial_model_deployment`, `temporal_annotation`, `third_party_processing`, `participant_consent` and `restrictions`, and `declaration_status` must be `COMPLETE`.
4. **Rights decision:** `RIGHTS_CLEARED`, naming the uses actually granted (for example `storage`, `annotation`, `training`, `evaluation`), recorded by a `DATASET_RIGHTS_REVIEW` holder.
5. **Owner candidate entry** (`four_player_annotation/config/owner_candidates.json`, absent today, written only by the owner): the session id, the assigned annotators and adjudicator, the match group and a near-duplicate check.
6. **The gate then decides.** `data_readiness.validate_candidate` must PASS for the intended uses, and annotation clearance does not imply training clearance.

**[R]** Plan the sessions so that they also fill the rare classes (clear, drop) and both court positions (front, rear) for every player.

---

## Decision C: annotator and reviewer authorisation [D]

### C.1 Roles and what each may do

| action | who may do it | enforced by |
|---|---|---|
| create, edit, submit an event (contact, hitter A–D, stroke) | a registered, ACTIVE reviewer holding `STROKE_ANNOTATE_PASS_1` or `_PASS_2` **and** assigned as an annotator of that video | `four_player_annotation/annotation.py` (every write re-checks the gate and the person) [V] |
| confirm the hitter and the stroke | the submitting annotator: two explicit confirmations of exactly what the form shows | app tests 9, 18, 20 [V] |
| approve / return / reject on review | a holder of `STROKE_ADJUDICATE`, assigned as the video's adjudicator, who is **not** the event's annotator or confirmer | the app plus the gate's `REVIEWERS_NOT_DISTINCT` rule [V] |
| correct a reviewed event | an annotator edits it. Any substantive edit clears confirmations and review and returns it to DRAFT. A review rejection is final; create a new event instead | the app [V] |
| delete | only the creating annotator, only DRAFT or PENDING, with a reason. The record and history stay | the app [V] |
| approve the annotation contract | `STROKE_CONTRACT_APPROVE` (role `APPROVING_AUTHORITY`), who holds no labelling permission | `governance.py` separation of duties [V] |
| approve data requirements, the dataset manifest and the held-out freeze | `STROKE_REQUIREMENTS_APPROVE` (role `APPROVING_AUTHORITY`) | `training_gate.py`, `heldout_freeze.py` [V] |
| record rights decisions | `DATASET_RIGHTS_REVIEW` | `rights_review.py` [V] |
| grant any permission | `PROJECT_OWNER` (labelling permissions also by an effective contract approver); never self-granted; always with an authorisation reference | `governance.py` [V] |

### C.2 Independent review and disagreements

| policy | what it requires | status |
|---|---|---|
| project nine-class policy | **two blind passes** (`PASS_1`, `PASS_2`), raw agreement measured on DEV (proposed minimum 0.80), disagreements adjudicated by a third person | [V] the policy text in `config/stroke_training_requirements.proposed.json`; `PROPOSED_NOT_APPROVED` |
| the four-player app today | **one annotation pass plus review** by a different, authorised adjudicator | [V] app README §7 |

**[D] The owner chooses:**
- **either** one pass plus review, which then needs an explicit policy change, since `export.py` marks every record ineligible with `NO_APPROVED_DOUBLES_LABELLING_POLICY`;
- **or** two blind passes plus adjudication, which needs a second-pass and agreement tool (not built).

**[R]** For the pilot, one pass plus review is enough to measure effort and return rates. Training data should follow the two-pass policy.

### C.3 Identity, ledger and provenance requirements

- **Identity** comes only from `config/reviewer_registry.json`: an ACTIVE entry with `display_name` and `registered_at`. **Permissions** come only from `config/stroke_permission_ledger.jsonl` (absent today), an append-only, hash-chained ledger. A scope typed into the registry grants nothing, and a broken chain makes nothing effective [V].
- **Typing an id into the app is not authorisation.** The id is a claim. The app checks the ledger and the video's assignment at every action [V, app tests 9, 11].
- **Provenance.** Every governance log appended inside the working copy is anchored in `%LOCALAPPDATA%\badminton_pro\audit_anchors` (`audit_anchor.py`). Each app event carries:
  - the annotator, confirmer and reviewer ids;
  - timestamps;
  - whether AI suggestions were visible;
  - a hash-chained, append-only audit history (database triggers);
  - exports with file hashes and a manifest [V].
- **Pseudonymous ids only.** No real names in ids; slots A–D are match-local [V, app schema].

### C.4 Owner record (fields to fill; all blank)

| field | value |
|---|---|
| annotator 1 (id, role, qualification basis, `STROKE_ANNOTATE_PASS_1` grant reference) | *pending* |
| annotator 2 (id, role, qualification basis, `STROKE_ANNOTATE_PASS_2` grant reference) | *pending* |
| adjudicator (id, `STROKE_ADJUDICATE` grant reference; distinct from both annotators) | *pending* |
| contract approver (id, role `APPROVING_AUTHORITY`, `STROKE_CONTRACT_APPROVE`) | *pending* |
| requirements approver (id, role `APPROVING_AUTHORITY`, `STROKE_REQUIREMENTS_APPROVE`) | *pending* |
| rights reviewer (id, `DATASET_RIGHTS_REVIEW`) | *pending* |
| labelling policy (one pass + review / two blind passes + adjudication) | *pending* |
| may labels made with AI suggestions visible ever be training data? | *pending* (the app marks them ineligible) |

---

## Other decisions still pending (from earlier reports)

| decision | role | where it is detailed |
|---|---|---|
| acceptance criteria for contact detection, attribution, end-to-end and stroke classification | `PROJECT_OWNER`; `STROKE_REQUIREMENTS_APPROVE` | `FOUR_PLAYER_ACCEPTANCE_CRITERIA.md` |
| data minimums, split policy, held-out freeze | `STROKE_REQUIREMENTS_APPROVE` | `FOUR_PLAYER_DATA_READINESS_CHECKLIST.md` |
| whether broadcast-derived pretrained weights (BST) may ever be used | `PROJECT_OWNER` | checklist §6 |
| whether S² or BFMD may be used for any non-production analysis | `PROJECT_OWNER` + rights reviewer | audit §13 |
| the served route's doubles behaviour (it uses the rear partner's pose) | `PROJECT_OWNER` | `reports/FOUR_PLAYER_ADAPTATION_DECISION.md` |
| model-training authorisation | `PROJECT_OWNER` via `training_gate` | checklist §7 |


## Note (2026-10-25): the draft taxonomy moved

The seven-label draft named above as `four_player_annotation/config/taxonomy.draft.json` now lives at `config/doubles_stroke_taxonomy.draft.json`. Its bytes are unchanged (sha256 `cc8bb896db03bffa…`) and it is still `DRAFT_NOT_APPROVED`. The instructions above apply to the file at its new path. The move is recorded in `reports/TIER1_REFREEZE_PREPARATION.md`.
