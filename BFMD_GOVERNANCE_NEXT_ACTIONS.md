# BFMD Governance Next Actions

Phase 22 · `investigation_id: COURT_VALIDITY_INVARIANT/1`

Companion to `BFMD_GOVERNANCE_HANDOFF.md` (Phase 20), which this document does not
replace or amend. That document states the governance position. This one lists the
actions still outstanding against it.

> **This document requests decisions. It makes none.**
> No label is approved here, no mapping is ruled valid, no definition is written, and no
> gate is opened. Every item below is addressed to a registered badminton domain
> reviewer, and every one of them is still open.

---

## 0. The fact that governs every action below

**The 11,082 BFMD external annotations do not independently satisfy the human-ground-truth
gates.** Not partially, and not in proportion to their number.

This is not a volume problem. It is a provenance problem, and the difference decides
whether more work can fix it:

- BFMD annotations were produced by the BFMD authors, for the BFMD task, against BFMD
  video, under BFMD label definitions.
- `HUMAN_ANNOTATED` asks whether **this project's** eligible events carry an annotation
  from a reviewer **registered in this project's runtime environment**, with a role, a
  qualification basis and a rationale.
- A BFMD annotation attached to a project contact event answers *"what did the BFMD
  authors call this?"* It does not answer *"what does a qualified badminton reviewer of
  this project call this?"* Only the second question opens the gate.

So against the gate, 11,082 does not count as 11,082. It counts as **0**, and it will
still count as 0 if the corpus doubles.

Two further facts of the same kind:

- **Lexical identity is not approval.** Six BFMD labels spell the same word as six target
  classes. That is a fact about orthography and carries no information about what either
  annotator meant.
- **`DEFENCE` remains `NOT_ESTABLISHED`**, and `block` is not evidence for it. It is the
  most inviting equation in the corpus and the only one that would manufacture the class
  with no evidence behind it.

---

## 1. Who may answer — and who may not

Every action below requires a reviewer registered with role
`BADMINTON_DOMAIN_REVIEWER` or `APPROVING_AUTHORITY`.

**Currently registered: none.** `STROKE_DEFINITION_APPROVAL.json` records the blocker as
*"no reviewer with role BADMINTON_DOMAIN_REVIEWER or APPROVING_AUTHORITY is registered"*.

The following are **not** acceptable substitutes, in any combination or framing:

- Claude, ChatGPT, Qwen, or any other assistant, model, or AI system
- The repository author, a software developer, or a data engineer acting as reviewer
- The BFMD dataset authors — they annotated a different corpus for a different task
- A majority vote of model predictions, however many models
- An annotation "confirmed by inspection" with no registered reviewer identity

**If no real human reviewer is registered in the runtime environment, the correct outcome
is that the gate stays blocked.** A blocked gate is a true statement about the world, not
a defect to be worked around. Creating a reviewer identity to open one would make every
downstream number a fiction.

---

## 2. The seven actions

### Action 1 — Approve the seven pending badminton definitions

- **Store:** `STROKE_DEFINITION_APPROVAL.json` · **Gate:** `DEFINITIONS_APPROVED` (BLOCKED)
- **Currently pending, all seven:** `SMASH`, `CLEAR`, `DROP`, `DRIVE`, `LIFT`,
  `NET_SHOT`, `DEFENCE` — each recorded as *"has no approved domain decision"*
- **Approval modes available:** `ADOPT_REPOSITORY_WORDING` or `SUPPLY_NEW_WORDING`.
  Adopting the repository wording is a decision the reviewer makes and signs; it is not a
  default that applies if nobody acts.
- **Also outstanding in this store:** the twelve domain questions `Q1`–`Q12` are **all
  OPEN** (`DOMAIN_QUESTIONS_RESOLVED`, BLOCKED)
- **Never:** derive a definition from BFMD's label set and record it as approved. BFMD's
  taxonomy is evidence that *a* taxonomy exists, not that it is this project's.

This action is first because Actions 2, 3 and 4 are meaningless without it — they compare
BFMD labels *against the approved definitions*, and there are none yet.

### Action 2 — Review each relevant BFMD source label against the approved definitions

- **Precondition:** Action 1 complete
- **Labels to review:** `clear` (606), `drop` (905), `smash` (1,354), `drive` (868),
  `lift` (2,098), `net_shot` (2,875), plus the DEFENCE candidates in Action 4
- **Closes when:** each label carries a reviewer's finding on whether BFMD's annotation
  of that label satisfies this project's approved definition of the target class
- **Never:** treat the matching spelling as the review having been done

### Action 3 — Decide whether each proposed mapping is valid

- **Gate contribution:** feeds `LABEL_MAPPING_APPROVED`
- **Current state:** every row `NOT_AUTHORISED` / `NOT_APPROVED`

| source_label | proposed_target_label | decision required |
|---|---|---|
| `clear` | CLEAR | approve / reject |
| `drop` | DROP | approve / reject |
| `smash` | SMASH | approve / reject |
| `drive` | DRIVE | approve / reject |
| `lift` | LIFT | approve / reject |
| `net_shot` | NET_SHOT | approve / reject |

- **Closes when:** each row carries its own explicit approval or rejection
- **Never:** approve the table as a batch, or infer one row from another. These are six
  decisions, not one. The proposed target is the lexically identical class and nothing
  more — the table is a question put to a reviewer, not a recommendation.

### Action 4 — Resolve the `DEFENCE` boundary

- **Current state:** `DEFENCE = NOT_ESTABLISHED`; `defence_resolved: false`
- **Refused as DEFENCE sources, explicitly:** `block` (919), `push` (510), `press` (155),
  `net_kill` (93), `hit`. No mapping is recommended and none should be inferred.
- **Closes when both halves are done:** (a) DEFENCE is defined for this project, and
  (b) a reviewer rules whether any BFMD label — or combination — satisfies that
  definition. The second half is meaningless without the first.
- **Never:** map `block` → `defence`. A block is a specific reply: a short, soft return of
  a smash, usually played in front of the body toward the net. DEFENCE has no approved
  definition, so there is nothing for `block` to be equal to. Mapping them would not be a
  translation; it would be an act of definition performed by a script, for the one class
  in the taxonomy with no evidence behind it.

Also never: `push` → `drive`, `press` → `defence`, `net_kill` → `net_shot`,
`forehand` → `clear`, `backhand` → `drive`.

### Action 5 — Record per-label decisions in the append-only governance stores

- **Closes when:** every decision from Actions 1–4 is written to the append-only stores
  with reviewer identity, role, qualification basis, rationale, timestamp, protocol
  version and taxonomy version
- **Never:** rewrite or delete an existing entry. The stores are append-only so that a
  changed mind is recorded as a second decision rather than replacing the first. A
  decision with no reviewer provenance does not count as recorded.

### Action 6 — Obtain explicit approval for `LABEL_MAPPING_APPROVED`

- **Current state:** BLOCKED — one of the two standing governance blockers
- **Precondition:** Actions 1–5 complete
- **Closes when:** an approving authority records the mapping decision as a whole, on top
  of the per-label decisions
- **Never:** treat Action 3 finishing as this approval having happened. Per-label findings
  and the overall authorisation are separate records, and the second is not implied by the
  first.

### Action 7 — Obtain explicit approval for `GOVERNANCE_PERMITS_TRAINING`

- **Current state:** BLOCKED — the second standing governance blocker
- **Depends on five gates that currently refuse:** `HUMAN_ANNOTATED`,
  `DEFINITIONS_APPROVED`, `DOMAIN_QUESTIONS_RESOLVED`, `GROUND_TRUTH_APPROVED`,
  `EVALUATION_POLICY_APPROVED`
- **Requires, beyond Actions 1–6:** a registered reviewer; the twelve domain questions
  resolved; the inter-rater policy approved *before* annotation begins; project ground
  truth produced and approved; and the twenty evaluation thresholds set in advance
- **Never:** set an evaluation threshold after seeing a score, or read the test partition
  to choose one. Fit calls and test reads are both `0` and must stay `0` until this gate
  passes.

---

## 3. Engineering blocker — not a governance action, listed so it is not confused with one

The corpus also carries an engineering blocker, and it is **independent** of everything
above:

```
FINAL_DECISION = CORPUS_COMPLETE_ENGINEERING_BLOCKED
```

12 rallies terminated in `COURT_VALIDITY_INVARIANT_FAILURE`. That is owned by the schema
owner, not by a domain reviewer, and is documented in
`COURT_VALIDITY_INVARIANT_INVESTIGATION.md`.

The two blockers do not clear each other. If all 12 rallies were repaired tomorrow,
training would still be blocked, because Actions 1–7 would be untouched. If Actions 1–7
were all completed tomorrow, the engineering decision would still be outstanding.

One warning for whoever takes the invariant decision: the yield impact of the 12 failed
rallies is `UNDEMONSTRATED`. It is **not** an argument for changing the invariant, because
nobody has measured what those rallies would have produced. Anyone arguing the change on
yield grounds has to measure it first.

---

## 4. What is already done, and will not move any action above

| Item | State |
|---|---|
| BFMD corpus processing | 1,046 of 1,058 rallies processed |
| Contact correspondence | 4,158 of 11,082 shots matched a project event |
| Feature extraction | 8,476 feature records, 1,157 complete 19-feature vectors |
| Dataset fingerprint | `40e22e01950a9e4f6dbeec15abbf07df0e11a93f03ada0b645bbdfd2f36f497c` |
| Training | not run — fit calls `0`, `TRAINING_EXECUTED = NO` |
| Active labels | `('SHOT_CANDIDATE',)` |

Re-running the corpus changes none of the seven actions. The corpus is an input to a
decision nobody has made, not a substitute for making it.

---

## 5. Closing state

```
FINAL_DECISION_RETAINED = CORPUS_COMPLETE_ENGINEERING_BLOCKED
TRAINING_REMAINS_BLOCKED = true
```
