# CONTACT_INTER_REVIEWER_AGREEMENT

STEP 4 of the Ground-Truth Contact Evaluation workflow.

Produced by `scripts/contact_gt_workflow.py --agreement`.
Machine-readable artefact: `CONTACT_INTER_REVIEWER_AGREEMENT.json`.

---

## 1. Result

```
MULTI_REVIEWER_AGREEMENT : NOT_MEASURED
independent_reviewer_count : 0
reviewers_round_1 : []
reviewers_round_2 : []
annotations_round_1 : 0
annotations_round_2 : 0
packet_level : null
event_level  : null
```

Reason, as recorded in the artefact:

> round 1 has 0 reviewer(s) and round 2 has 0. Agreement between fewer than two
> independent reviewers is not a quantity. No agreement figure is reported, and none is
> inferred.

**No agreement figure is reported. None is estimated, simulated, or inferred.**

---

## 2. Why the registry is empty by design

`outputs/contact_ground_truth/reviewer_registry.json` contains
`{"reviewers": {}}`, and this is deliberate.

Registering a reviewer id is an **assertion that a real independent human annotator is
available**. None is. So none is registered.

`G.validate_annotation` rejects any annotation whose `reviewer_id` is not in the registry
(`test_5_unknown_reviewer_is_rejected`). With an empty registry, the label store is
**structurally closed to the automated agent** — not closed by policy or by good
intentions, but by a validation gate that fails. The mechanism, not a promise, is what
prevents fabricated ground truth.

`test_30c_no_reviewer_is_registered_and_that_is_declared` asserts the registry is empty and
that the file states the consequence (`NOT_MEASURED`) and the rules for adding a real
reviewer.

Rejected alternatives:

| Alternative | Why rejected |
|---|---|
| The agent labels the packets | An automated process is not an independent human annotator. This repository already established that precedent: `small_shuttle_visibility_labels.py` discloses that the agent "is NOT an independent human annotator". |
| Simulate two reviewers with perturbed labels | Explicitly forbidden by the brief, and the resulting kappa would measure the perturbation function, not human agreement. |
| Report agreement as 0.0 or 1.0 | Both are claims. Neither was measured. |

---

## 3. The statistic that will be used, declared in advance

```
agreement_statistic : Cohen's kappa
justification       : two fixed raters, one nominal three-category scale, every item
                      rated by both. Percentage agreement alone is inflated by the
                      marginal distribution.
```

Declaring the statistic before any data exists removes the option of picking whichever
statistic flatters the result later.

The implementation (`G.cohens_kappa`) is verified against fixtures with known answers in
`test_26f_agreement_statistics_are_correct_and_kappa_degeneracy_is_reported`, including the
degenerate case: when both reviewers use only one category, kappa's expected agreement
equals its observed agreement, kappa is undefined, and the function **says so** instead of
returning 0 or 1.

Confidence intervals on agreement use `G.wilson_interval` rather than a normal
approximation, because with a small number of items the normal interval can extend outside
[0, 1].

### 3.1 Agreement will be reported at event level as well as packet level

`test_26h_event_level_agreement_collapses_correlated_packets` verifies that agreement
computed over the 45 event groups collapses correlated packets. Two reviewers agreeing on
four packets that are all the same physical incident have agreed **once**, not four times.
Packet-level agreement on this corpus would be inflated by up to 46.7% by construction —
see `CONTACT_LEAKAGE_AUDIT.md`.

---

## 4. Blind-review protocol implemented and tested (but never exercised with real people)

The machinery below is verified by tests. It has processed **zero real annotations**.

| Property | Mechanism | Test |
|---|---|---|
| Reviewer sees no model output | `reviewer_view` rebuilds the packet field by field | `test_9`, `test_27` |
| Round 2 cannot see round 1's labels | Round-2 view is byte-identical to a pristine view | `test_10` |
| A reviewer cannot be their own second opinion | Round-2 session by the round-1 reviewer is refused | `test_10` |
| A completed round cannot be reopened | `AnnotationSession` refuses | `test_10` |
| The session hands out copies, not live references | Mutating the handed packet cannot corrupt the corpus | `test_9` |
| One annotation per reviewer per packet | Duplicate submission rejected | `test_6` |
| Packets outside the manifest cannot be annotated | Rejected | `test_4` |
| Notes are never a decision channel | Optional, and never parsed for a label | `test_8` |
| Non-finite and malformed fields rejected | NaN, infinity, wrong types | `test_7` |
| Labels restricted to the declared vocabulary | `CONTACT` / `NO_CONTACT` / `UNCERTAIN` | `test_1`, `test_2` |

---

## 5. What has to happen to move this off NOT_MEASURED

1. Register **≥2 real independent human reviewers** in the registry.
2. Have each independently label **the 45 event groups** (not the 66 packets), in separate
   rounds, from the sanitised views in
   `outputs/contact_ground_truth/reviewer_packets/`.
3. Re-run `--agreement`. Kappa, its Wilson interval, and the per-category breakdown will
   be computed at both packet and event level.
4. Route disagreements through `--adjudicate`.

Until step 1 happens, this field stays **NOT_MEASURED**, and it is not a bug.
