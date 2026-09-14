# CONTACT_ADJUDICATION_REPORT

STEP 5 of the Ground-Truth Contact Evaluation workflow.

Produced by `scripts/contact_gt_workflow.py --adjudicate`.
Machine-readable artefact: `CONTACT_ADJUDICATION.json`.

---

## 1. Result

```
ADJUDICATION : NOT_APPLICABLE
queued       : 0
adjudicated  : 0
original_annotations_immutable : { checked: 0, changed: [], missing: [], immutable: true }
```

There are no reviewer annotations, so there are no disagreements, so there is nothing to
adjudicate. `NOT_APPLICABLE` rather than `PASS`: a pass would imply that adjudication ran
and found nothing wrong.

The immutability check reports `immutable: true` over `checked: 0` items. That is
vacuously true and is labelled as such — it is not evidence that the immutability
mechanism works on real data. The evidence for that is
`test_11_original_annotations_are_immutable`, which writes an annotation, records its
digest, **tampers with the file**, and asserts the verifier catches it.

---

## 2. Adjudication rules, recorded before any adjudication

From the artefact:

1. Only packets with a **disagreement**, an **invalid annotation**, or coverage by **only
   one reviewer** enter adjudication.
2. Original reviewer annotations are **NEVER overwritten** — adjudicated labels live in a
   separate store, and the originals are digest-verified.
3. The adjudicator sees both reviewer labels **only during adjudication**.
4. An `adjudication_reason` and an `adjudicator_id` are **mandatory**.

### 2.1 Why rule 1 is restrictive on purpose

`test_12b_only_disagreements_enter_adjudication` asserts that packets on which both
reviewers agreed do **not** enter the queue. An adjudicator who reviews agreed items is an
opportunity to overwrite two independent humans with one opinion, which converts a
two-reviewer dataset into a one-reviewer dataset while still reporting two-reviewer
agreement.

Single-coverage packets are queued because a single label is not a settled label — it has
no second opinion, so it cannot be checked.

### 2.2 Why rule 2 needs a separate store

Overwriting the original label destroys the agreement statistic. Kappa is computed from
what the reviewers **actually said**, and if adjudication rewrites round 1 to match round 2,
kappa rises toward 1.0 without any reviewer changing their mind. The originals are
immutable and digest-verified; adjudicated labels are a distinct layer.

`test_12_adjudication_provenance_is_mandatory_and_originals_survive` asserts both halves:
provenance fields are required, and the original annotation files still verify against
their recorded digests afterwards.

---

## 3. Digest verification

`G.verify_annotations_immutable(root, recorded_digests)` recomputes
`G.canonical_digest` over each stored annotation round and compares it to the digest
recorded at close time. It reports `changed` and `missing` separately: a changed file is
tampering, a missing file is loss, and the two need different responses.

Digests are computed over canonical JSON (sorted keys), so verification survives
reformatting and still catches content changes
(`test_30e_digests_are_content_stable_not_format_stable`).

---

## 4. What has to happen to move this off NOT_APPLICABLE

Two real reviewers must annotate the 45 event groups. Then `--adjudicate` will queue the
disagreements, single-coverage items, and invalid annotations, and a named human
adjudicator must settle each with a written reason.
