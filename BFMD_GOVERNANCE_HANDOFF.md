# BFMD → Project: Governance Handoff

Phase 20. Generated 2026-09-12T02:54:01.729794+00:00.

This document has two halves and they must not be read together. **Section A** is what
the software measured. **Section B** is what a person has to decide. No amount of work in
A can move anything in B, and that is the point of separating them.

---

# SECTION A — ENGINEERING

```
CORPUS STATUS          CORPUS_INCOMPLETE
matches                12 total · 0 processed · 1 partial · 11 not started
videos                 12 acquired · 12 identity-VERIFIED
rallies                41 / 1058
```

## What has been built and proven

| | |
|---|---|
| BFMD acquired and audited | 1.8 GB, 123 files, 11,301 annotations, digest recorded |
| Videos acquired legally | 12/12 via the dataset's own script, all identity-VERIFIED on duration, fps, resolution, frame count and channel |
| Frame alignment | absolute decode order, verified by measurement rather than assumed |
| Pipeline runs on BFMD footage | the project's own detectors, unmodified |
| Output isolation | 0 leaked sessions; project corpus at its recorded baseline |
| Duplicates | 0 duplicate event frames, 0 colliding outputs |
| Provenance | 0 orphan records |
| Determinism | `DATASET_NONDETERMINISM = False` |
| Dataset fingerprint | `a3177a91c98ab522908c33cae18ef51e…` |

## What the measurement says so far

```
shots in processed windows   357
contact EXACT                31
contact WITHIN_WINDOW        137
correspondence               0.4706
feature records              212
complete 19-feature vectors  44
```

**This is a SAMPLE.** 1017 rallies remain and nothing is
extrapolated from the 41 that are done — they were
processed cheapest-first, so they are not a random subset.

The engineering finding that matters most: **once a BFMD shot reaches a project contact
event, the feature layer loses nothing.** Complete 19-feature vectors are achievable from
BFMD footage, which the Phase 16 probe could not have predicted — it reached only 9 of 19,
because BFMD supplies no racket layer and no homography, and the project's own detectors
supply both.

## Class distribution (annotation level, whole corpus)

```
clear         606    5.36%
drop          905    8.01%
smash        1354   11.98%
drive         868    7.68%
lift         2098   18.56%
net_shot     2875   25.44%
block         919   (NOT mapped to DEFENCE)
DEFENCE    NOT_ESTABLISHED
```

---

# SECTION B — DOMAIN / GOVERNANCE REQUIRED

Four blockers. **Three are domain decisions and one is compute time.** Only the last can
be cleared by running software.

### LABEL_MAPPING_APPROVED

**Why it exists.** A mapping asserts that BFMD's `clear` and this project's CLEAR describe the same stroke. That is a claim about two definitions, and one of them does not exist yet: all seven of this project's stroke definitions are PENDING. There is nothing for a BFMD label to be checked against.

**Evidence available.** 8,706 BFMD annotations across six labels whose spellings match six target classes exactly; BFMD's README naming its annotation task; this project's STROKE_DEFINITION_APPROVAL.json listing seven PENDING definitions.

**Human/domain decision required.** A registered badminton domain reviewer must (a) approve this project's seven stroke definitions, then (b) rule, per label, whether BFMD's annotation of that label satisfies the approved definition.

**What the software must not assume.** That a shared spelling is a shared definition. Six exact matches are a fact about orthography and carry no information about what either annotator meant.

### GOVERNANCE_PERMITS_TRAINING

**Why it exists.** Training requires HUMAN_ANNOTATED, DEFINITIONS_APPROVED, DOMAIN_QUESTIONS_RESOLVED, GROUND_TRUTH_APPROVED and EVALUATION_POLICY_APPROVED. All five refuse. They ask about human annotation of PROJECT footage, and BFMD is an external corpus annotating its own.

**Evidence available.** The persistent governance store, empty of reviewers; the twelve domain questions, none resolved; the evaluation policy with twenty unset thresholds.

**Human/domain decision required.** Register a badminton domain reviewer; resolve the twelve domain questions; approve the inter-rater policy; produce and approve project ground truth; set the twenty evaluation thresholds.

**What the software must not assume.** That a large external corpus substitutes for a registered reviewer. It does not matter how many annotations BFMD has; none of them is a statement about this project's footage by a reviewer this project registered.

### DEFENCE_NOT_ESTABLISHED

**Why it exists.** The project declares seven target classes. BFMD supplies no label that spells DEFENCE, and the nearest candidates - block, push, press, net_kill - each describe something narrower or different. DEFENCE has no approved definition either, so there is nothing to test a candidate against.

**Evidence available.** 919 `block`, 510 `push`, 155 `press`, 93 `net_kill` annotations in BFMD; no DEFENCE definition in STROKE_DEFINITION_APPROVAL.json.

**Human/domain decision required.** A domain reviewer must define DEFENCE for this project and then rule whether any BFMD label - or a combination - satisfies it. Both halves are needed; the second is meaningless without the first.

**What the software must not assume.** That `block` is DEFENCE. It is the most inviting equation in the corpus and the only one that would manufacture the class nobody has evidence for.

### CORPUS_COMPLETE

**Why it exists.** 1017 of 1058 rallies remain unprocessed. This is the one blocker that is NOT a domain question - it is compute time.

**Evidence available.** Match-level checkpoints showing 41 rallies complete; measured throughput of 3.15 frames/s end-to-end.

**Human/domain decision required.** None. Re-run `python scripts/build_bfmd_candidates.py`; it resumes from the checkpoints and skips completed rallies.

**What the software must not assume.** That the processed rallies are representative of the rest. They are the cheapest ones, chosen deliberately, and nothing is extrapolated from them.

---

## Label-mapping handoff

| source_label | proposed_target_label | mapping_status | approval_status |
|---|---|---|---|
| `clear` | CLEAR | NOT_AUTHORISED | **NOT_APPROVED** |
| `drop` | DROP | NOT_AUTHORISED | **NOT_APPROVED** |
| `smash` | SMASH | NOT_AUTHORISED | **NOT_APPROVED** |
| `drive` | DRIVE | NOT_AUTHORISED | **NOT_APPROVED** |
| `lift` | LIFT | NOT_AUTHORISED | **NOT_APPROVED** |
| `net_shot` | NET_SHOT | NOT_AUTHORISED | **NOT_APPROVED** |

Every row is `NOT_APPROVED`. The proposed target is the **lexically identical** class and
nothing more — this table is a question put to a reviewer, not a recommendation.

> Lexical identity is not approval. It is recorded here so that a reviewer can see exactly
> what is being proposed, and reject it if the definitions differ.

## DEFENCE

```
DEFENCE = NOT_ESTABLISHED
```

`block`, `push`, `press`, `net_kill` and `hit` are each **refused** as DEFENCE sources.
No mapping is recommended, and none should be inferred from the fact that `block` has
919 annotations and DEFENCE has none.

A block is a specific reply - a short, soft return of a smash, usually played in front of the body toward the net. DEFENCE, as this project declares it, has no approved definition yet, so there is nothing for `block` to be equal to. Mapping the two would not be a translation; it would be an act of definition, performed by a script, for the one class in the taxonomy that has no evidence behind it.

## Human ground truth

```
BFMD_SOURCE_ANNOTATIONS   AVAILABLE   (11,301 records)
PROJECT_GROUND_TRUTH      BLOCKED
```

BFMD is an external corpus annotated by its authors for their own task. It is not a registered reviewer of this project's footage, and attaching its annotation to a project event does not answer HUMAN_ANNOTATED.

## The authoritative governance state — read, not modified

- `HUMAN_ANNOTATED` — **BLOCKED**
- `DEFINITIONS_APPROVED` — **BLOCKED**
- `DOMAIN_QUESTIONS_RESOLVED` — **BLOCKED**
- `INTER_RATER_POLICY_APPROVED` — **BLOCKED**
- `GROUND_TRUTH_APPROVED` — **BLOCKED**
- `FEATURE_SCHEMA_COMPATIBLE` — **PASS**
- `FEATURE_VECTOR_IMMUTABLE` — **NOT_CHECKED**
- `PROVENANCE_COMPLETE` — **NOT_CHECKED**
- `SPLIT_ISOLATION_VERIFIED` — **PASS**
- `EVALUATION_POLICY_APPROVED` — **BLOCKED**

---

# What the training pipeline is currently authorised to do

```
TRAINING_ELIGIBLE   0
TRAINING_EXECUTED   NO
FIT_CALLS           0
ACTIVE_LABELS       ('SHOT_CANDIDATE',)
```

Nothing. And that remains true however large the candidate corpus becomes: the corpus is
an input to a decision nobody has made, not a substitute for making it.
