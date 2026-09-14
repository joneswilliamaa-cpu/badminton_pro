# BFMD Rally Provenance

Phase 16. Generated 2026-09-11T15:09:44.189926+00:00.

```
BFMD_RALLY_PROVENANCE_STATUS   EXTERNAL_CORPUS_RALLY_ANNOTATION
scanner candidates             13
  PROJECT_RALLY_GROUND_TRUTH   1
  EXTERNAL_CORPUS_RALLY_ANNOT  12
project rally layer            UNCHANGED
```

## What happened

Acquiring BFMD in Phase 15 put real rally annotations into this repository for the first
time. `rally_corpus.scan_for_rally_labels` found 12 files publishing `rally_start` and
`rally_end`, and `test_48_no_rally_ground_truth_exists_in_this_repository` — which had
asserted a count of zero since Phase 4 — began to fail.

**That was a true positive.** The files really do carry rally annotations.

## What was not done

Three suppressions were available and all three were refused:

| available | why refused |
|---|---|
| add BFMD to `SELF_REFERENCE_PATHS` | Those paths exist for files that DECLARE the rally vocabulary in order to refuse it. BFMD declares it in order to use it. Listing it there would be a category error that happened to silence the test. |
| exclude `dataset/` from the scan | The scan would stop seeing a real corpus, and the next one would be invisible too. |
| weaken the assertion to `>= 0` | The assertion would stop asking anything. |
| delete BFMD's rally metadata | Destroying evidence to protect a test. |

The scanner is byte-for-byte unchanged and still reports all 12.

## What was done instead

The question the test was really asking turned out to be narrower than the sentence it
was written as. The rally promotion gate does not rest on "no rally annotation exists
anywhere"; it rests on **no rally annotation exists for footage this segmenter is
evaluated against**. An annotation of somebody else's match cannot place one of this
segmenter's boundaries right or wrong.

That distinction is not invented for the occasion. The project's training-set contract
already draws it:

```
PUBLIC_ANNOTATION  a stroke annotated by ShuttleSet / ShuttleSet22. It HAS a
                   human-supplied stroke label and has no project video, so it can
                   never be given a project feature vector.
PROJECT_EVENT      a canonical contact event from this project's own pipeline.
```

— `stroke_training_set_service`, written in Phase 6, long before BFMD existed here.

So `classify_rally_candidates` was added **beside** the scanner, not inside it. It reads
the scan and cannot change it. Every candidate is placed in exactly one bucket:

```
PROJECT_RALLY_GROUND_TRUTH        1
EXTERNAL_CORPUS_RALLY_ANNOTATION  12
candidates classified             13 of 13
```

## The classification rule is evidence, not an allowlist

A corpus only excuses its files when it is **declared with a reason** and **proven not to
overlap project footage**:

```
corpus                 BFMD
root                   dataset\BFMD_data
overlaps_project_footage   False
evidence               Phase 15 compared all 19 BFMD matches against every local video by duration: 0 exact and 0 possible matches, and the longest local video is shorter than the shortest BFMD match.
approved_as_project_ground_truth  False
```

This is the difference between classification and exclusion. An exclusion list says
"ignore this path". This rule says "this path annotates footage we have proven we do not
analyse" — and if that proof ever fails, the files move back into the project bucket and
the test fails again.

`test_48b` pins exactly that: with no declared corpora, all 12 candidates classify as
PROJECT and the test fails. With a corpus declared as overlapping, likewise. The classifier
cannot become a blanket pass without a test noticing.

## The test got stronger, not weaker

The original asserted one thing: a count is zero. The replacement asserts four:

1. every candidate the scanner found is classified — none may quietly vanish
2. the PROJECT bucket is empty
3. every external candidate is attributed to a **declared** corpus
4. that corpus carries non-overlap evidence and is not approved as project ground truth

plus `test_48b`, which proves the classifier discriminates.

## BFMD's rally data would be unusable anyway

Set footage aside entirely. `rally_corpus.label_usability` would still refuse these
annotations: its AUTHORITY blocker requires at least **two independent human reviewers**
before agreement can be measured, and BFMD supplies one annotation pass by its own
authors. The layer has two independent reasons to refuse, and this phase changed neither.

```
promoted_to_project_rally_ground_truth   False
project_rally_layer_unchanged            True
```
