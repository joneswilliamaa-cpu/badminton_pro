# `stroke_governance`

The approval pipeline for badminton stroke training data. It computes what can be
computed, reports what a human has decided, and exits non-zero while anything required is
undecided.

**Current state: `BLOCKED`. 2 of 10 gates pass. No classifier has been trained.**

Every figure below was measured on 2026-09-15 by
`python -m stroke_governance.pipeline --gates`. They are a snapshot of a live
computation, not constants: rerun that command rather than trusting this file if the
corpus has changed since.

---

## 1. Five words that are not synonyms

Most of the confusion this package exists to prevent comes from one sentence: *"the
stroke classifier is done."* Done in which sense? These five states are sequential, and
each one requires something the previous one does not provide.

| state | what it means | who or what establishes it | can it be skipped? |
|---|---|---|---|
| **implemented** | the code exists and runs | an engineer | — |
| **verified** | the code computes what it claims, and both directions of every branch have been driven | the test suite | no |
| **approved** | a qualified human has decided the things that are not computable | a registered domain reviewer | **no — and nothing here can supply it** |
| **trainable** | approved labels AND valid feature vectors AND an approved split, together, for real rows | the data, once approved | no |
| **deployed** | the model is serving predictions | a separate production-release decision | no |

Where this package stands, today:

```
implemented   YES    8 modules, 32 tests
verified      YES    every gate driven open and closed; each closes on its own evidence
approved      NO     0 registered domain reviewers; 10 gates, 8 closed
trainable     NO     0 of 23,610 rows have a complete feature vector
deployed      NO     never reached
```

**`implemented` and `verified` are the only two this package can reach on its own.** That
is the design. A pipeline that could advance itself to `approved` would be the authority
whose absence it reports, and the report would mean nothing.

**No evidence this package generates can substitute for human domain approval.** Not a
passing test, not a green gate, not a reconciled count, not a clean leakage report. Those
establish `verified` and nothing beyond it. `approved` is a decision by a registered human
reviewer with a stated badminton qualification, and the reviewer-name guard exists
specifically so that this process cannot supply that decision to itself — see §7.

### Why these are worth separating

- *implemented ≠ verified.* The recurring defect in this repository is **a gate that is
  sealed, not merely shut**: it returns the correct answer today and cannot return any
  other answer ever. Four such gates have been found here. Code that runs proves nothing
  about the day a reviewer arrives, so `gates.evaluate()` takes injectable state and the
  suite drives all ten gates to both positions.
- *verified ≠ approved.* Verification is a computation. Approval is a human act about
  things no computation settles: whether 防守回挑 is DEFENCE, which axis DEFENCE is defined
  on, whether a split is acceptable. `registered_domain_reviewer_exists` is the first
  blocking gate, and it is false.
- *approved ≠ trainable.* An approved label on a row with no feature vector is not a
  training example. All 23,610 external rows carry an annotation; **0** carry a complete
  19-feature vector. See §4.
- *trainable ≠ deployed.* Not reached, and out of this package's scope.

---

## 2. Modules

| module | responsibility |
|---|---|
| `canonical.py` | numeric canonicalisation, field aliases, deterministic content keys |
| `duplicates.py` | duplicate groups; the partition rule that makes them binding |
| `leakage.py` | player overlap, connected components, the generalisation claim |
| `features.py` | the four data states, kept distinct |
| `gates.py` | the ten gates and the four training flags |
| `artifacts.py` | atomic writes, provenance, preserved history |
| `pipeline.py` | reads live state, runs everything, sets the exit code |

## 3. The ten gates

```
registered_domain_reviewer_exists     BLOCKED   <- first blocking condition
serve_taxonomy_approved               BLOCKED
defence_definition_approved           BLOCKED
defensive_label_mappings_approved     BLOCKED
related_labels_reviewed               BLOCKED
missing_video_policy_verified         BLOCKED
duplicate_handling_verified           PASS
player_overlap_reported               PASS
valid_split_approved                  BLOCKED
feature_vectors_verified              BLOCKED
```

All four training flags — `STROKE_CLASSIFIER_TRAINING_APPROVED`,
`SERVE_DEFENCE_DATA_APPROVED`, `LEAKAGE_CHECKS_PASSED`, `TRAINING_ELIGIBLE_PERMITTED` —
are derived from the gates and are false. None can be set independently.

## 4. Four data states, also not synonyms

```
annotation_available       23,610   the source dataset labelled the stroke
video_reference_present    10,761   a URL or filename is recorded
video_available                 0   the footage exists locally
feature_vector_available        0   this project's 19-feature vector was computed
training_eligible               0   all of the above, plus an approved label
```

The gap between 10,761 and 0 is the whole point. A reference is not a video, and a video
is not a feature vector; 12,849 rows do not even carry a reference, because ShuttleSet22's
`match.csv` has no `url` column at all. Collapsing any two of these states is how an
annotation becomes a training row without anyone deciding it should. Rows missing a vector
are **flagged and retained**, never zero-filled and never placeholder-filled.

## 5. Leakage

```
existing corpus players                        9
players in both corpora                        5
external rows with an overlapping player   7,814
connected components (existing corpus)         1
UNSEEN_PLAYER_GENERALIZATION        NOT_MEASURABLE
```

One connected component means every match is joined to every other through a shared
player, so a player-disjoint split over the existing corpus is not merely unapproved — it
is arithmetically impossible. `NOT_MEASURABLE` is therefore a measurement, not a caution.

## 6. Usage

```bash
python -m stroke_governance.pipeline --gates     # evaluate only, write nothing
python -m stroke_governance.pipeline --report    # evaluate and write artifacts
```

Exit code **1** while any gate is false, **0** only when all ten pass. The refusal is the
product: it is what a CI job acts on.

## 7. What this package will not do

It will not register a reviewer, infer a qualification, approve a mapping, approve a
split, fabricate a feature vector, or train a classifier. The reviewer register refuses
any identity naming this process — including one spelled with separators, homoglyphs,
full-width characters, zero-width joiners or a bidi override (see
`_names_this_process` in `streamlit_app/services/domain_review_service.py`, and tests
57–70 in `src/tests/test_domain_review_approval.py`).

## 8. To move past `approved`, then `trainable`

A human with a stated badminton qualification registers through
`domain_review_service.register_reviewer`, then decides: the SERVE taxonomy expansion,
the DEFENCE axis (one of `SITUATION` / `STROKE_SHAPE` / `RESPONSE_TO_ATTACK`), each
defensive and related label mapping, the missing-video policy, and a split option.
`feature_vectors_verified` additionally needs feature vectors that do not yet exist —
approval alone will not open it.

`trainable` then needs all three together: approved labels, valid 19-feature vectors, and
an approved split. Any one of them alone is not enough, and none of them is implied by the
others. `deployed` is a separate release decision beyond this package's scope.
