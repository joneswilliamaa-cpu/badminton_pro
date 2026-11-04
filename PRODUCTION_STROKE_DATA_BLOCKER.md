# Production stroke data blocker

# CURRENT STATUS = BLOCKED

**Exit condition: `DATA_BLOCKED`.**

The approved 9-class taxonomy cannot currently be trained because **High Serve and Low
Serve lack approved ground-truth media in the trainable corpus.**

No model was trained. No label was invented, translated or relabelled. The production
checkpoint was not touched.

---

## 1. The state of each required class

| Class | Labelled examples | Media behind them | Approved by a reviewer | Trainable |
| --- | --- | --- | --- | --- |
| `high_serve` | **0** | — | 0 | **no** |
| `low_serve` | **0** | — | 0 | **no** |
| `flick_serve` | **85** | **85 / 85** | **0** | **no — unapproved** |

`flick_serve` is the interesting case. It has a human label *and* full media, and is still
not trainable for production, because no registered reviewer has confirmed it under this
workflow. That is the reviewer blocker, not a data blocker.

## 2. A correction to the numbers this task was given

The brief states **"Flick Serve exists: 170"** and generic serve at 1,666. Both are
**double counts**, and they came from my own earlier audit.

| Label | `hit_inferred/` | `shot_type/` timeline | Earlier audit reported | Actual distinct events |
| --- | --- | --- | --- | --- |
| `serve` | 833 | 866 | 1,666 | **833** |
| `flick_serve` | 85 | 85 | 170 | **85** |

My dataset audit walked both annotation directories and counted the same events twice.
`hit_inferred/` is the authoritative per-hit record. **Flick Serve has 85 examples, not
170** — materially less evidence for a production class than the brief assumes.

## 3. What the media check actually found

This is better news than expected, and it changes where the blocker sits.

| | |
| --- | --- |
| BFMD serve events (serve + flick_serve) | **918** |
| Source videos present | **12 / 12 matches** |
| Serve events whose frames fall inside their video | **918 / 918** |
| Serve events where a 31-frame window can be built | **918 / 918** |
| Media-eligible candidates | **918 / 918** |

**The media is not missing.** All 12 source videos are on disk (8.2 GB), every annotated
serve frame is inside its video, and every one has the 15 frames of headroom each side that
the 104-feature / 31-frame window needs.

### A correction to my own earlier reading

I first reported the extracted frames as "a uniform 6-frame stride from frame 0", which
implied the annotated events had no media. That was wrong on both counts. The stride varies
per match (6, 19, 23, 24 …) because the extraction is largely hit-aligned, and **736 of the
918 serve frames are present as extracted JPGs exactly.** More importantly the extracted
frames are the wrong media to reason about: a sparse sample cannot yield a contiguous
31-frame window regardless, so the real media path is the source video — and that is
complete.

**So the blocker is not media. It is that nobody has said which of the 833 serves is high
and which is low.**

## 4. Why the 833 undifferentiated serves are not a solution yet

`reports/serve_subtype_annotation_candidates.json` holds **918 candidates, every one
`review_status: PENDING`**, and `candidate_subtype` is **null** on all 833 undifferentiated
serves. Nothing proposed a subtype for them, because proposing one from the annotation
alone is the automatic relabelling section 2 forbids — and the annotation records only that
a serve happened, not how high it was.

They are a **review pool**, not high_serve candidates. Until a qualified person watches
them, `high_serve` has zero candidates of its own, not 833.

## 5. ShuttleSet22 has the labels and cannot supply them

| Source label | Gloss | Instances | Proposed target | Status |
| --- | --- | --- | --- | --- |
| 發長球 | long serve | 1,029 | `high_serve` | **UNAPPROVED** |
| 發短球 | short serve | 3,054 | `low_serve` | **UNAPPROVED** |

Recorded in `reports/shuttleset22_mapping_candidates.json` and **not applied**. Two
independent reasons, either sufficient:

1. **No approved mapping.** A gloss is not an approval. "Long serve" and "high serve" are
   plausibly the same stroke, but that is a domain judgement, and
   `APPROVED_STROKE_LABEL_MAPPINGS.json` holds 0 approved mappings.
2. **No media.** 142 CSV files, 5.7 MB, zero video, zero extracted frames. Even fully
   approved, the mapping would yield **0 training examples** for a classifier that needs
   31 frames of pixels.

## 6. Reviewer registry is empty

`config/reviewer_registry.json` — `reviewer_registry_state: EMPTY`, 0 reviewers, no
identity invented.

A production-approved annotation requires `reviewer_id`, `review_date`, `review_scope` and
`reviewer_status`. With none registered, **no candidate can reach APPROVED**, so the gate
stays blocked no matter how much media exists.

The review workflow itself is built and waiting:
`data/stroke_review/serve_subtypes/{pending,approved,rejected,uncertain}`, with verdicts
limited to `high_serve`, `flick_serve`, `low_serve`, `not_a_serve`, `uncertain`. **Uncertain
remains uncertain** — never promoted, never tie-broken, never counted as evidence.

## 7. Quality control

`independent_review_percentage: null`, `status: NOT_ESTABLISHED`. No review policy exists in
this repository and section 8 forbids inventing a quality threshold. Agreement,
disagreement and uncertain rate are undefined rather than unknown: 0 annotations have been
reviewed, so there is nothing for two reviewers to agree about.

## 8. Production model unchanged

- Checkpoint: `outputs/stroke_models/BFMD_offline_tcn.pt`, `cb4b12b2…` — **untouched**
- `production_status: REJECTED` — **unchanged**
- `CHECKPOINT_TAXONOMY_MISMATCH` — **still reported to the reader**
- Runtime still loads its existing path; it was **not** pointed at a nonexistent candidate

## 9. Exit conditions, one by one

| # | Requirement | State |
| --- | --- | --- |
| 1 | High Serve has approved ground-truth media | **NO** — 0 approved |
| 2 | Flick Serve has approved ground-truth media | **NO** — 85 labelled with media, 0 approved |
| 3 | Low Serve has approved ground-truth media | **NO** — 0 approved |
| 4 | Reviewer registry established | **NO** — EMPTY |
| 5 | Required mappings approved | **NO** — 0 approved |
| 6 | Media physically available | **YES** — 918 / 918 eligible, 12 / 12 videos |
| 7 | Features can be generated | **YES** — 31-frame windows build for all 918 |
| 8 | Split strategy established | **YES** — MATCH level, 12 matches, 0 overlap |
| 9 | Train/val/test coverage established | **NO** — `EVALUATION_LIMITED` |
| 10 | Provenance complete | **PARTIAL** — labels GROUND_TRUTH, subtypes absent |

**4 of 10 satisfied. Exit: `DATA_BLOCKED`.**

## 10. What would actually unblock this

In order of how much they cost, and none of them is engineering:

1. **Register one qualified reviewer** in `config/reviewer_registry.json`. Without this,
   nothing else helps — every other artefact is already built and waiting.
2. **Review the 833 undifferentiated serves.** The media is complete and the workflow
   exists. This is the only realistic source of `high_serve` and `low_serve` in this
   repository. At roughly 70 serves per match across 12 matches, this is a bounded task,
   not an open-ended one.
3. **Confirm the 85 flick_serve labels** under the same workflow.
4. Optionally, approve the ShuttleSet22 mapping — but it yields 0 training examples until
   that corpus has video, so it does not unblock training on its own.

The shortest honest path is one reviewer and an afternoon with 833 clips, not a new dataset.
