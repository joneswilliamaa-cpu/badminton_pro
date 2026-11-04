# Production serve annotation report

# CURRENT STATUS = DATA_BLOCKED

`scripts/run_serve_annotation_gate.py` → **7 of 14 checks pass, exit 1.**

No model was trained. No checkpoint was touched. No label was invented, inferred or
mapped. The annotation system is built, loaded with 918 real events, and correctly refuses
to record anything — because no reviewer exists to attribute a decision to.

---

## 1. Current blocker

**Nobody has said which of the 833 undifferentiated BFMD serves is high and which is low,
and `config/reviewer_registry.json` is `EMPTY`.**

The blocker is not media and not tooling. Both are now in place.

## 2. Available media

| | |
| --- | --- |
| Source matches | 12 |
| Source videos on disk | **12 / 12** |
| Serve events with source video | **918 / 918** |
| 31-frame windows buildable | **918 / 918** |
| Media-eligible candidates | **918 / 918** |

Media is **referenced, never copied**. Each review record carries `source_video_path`,
`match_id`, `frame_id`, `timestamp_seconds` and a frame window. The 12.4 GB of broadcast
footage stays where it is; frames are decoded on demand.

Temporal context comes from the **source video's own metadata** (`cv2` frame count and
fps), not from any assumption about extraction stride. My earlier "uniform 6-frame stride
from frame zero" reading was wrong and is not used anywhere in this system.

## 3–5. Serve events

| | Count |
| --- | --- |
| Total serve events | **918** |
| Generic `serve` | **833** |
| Existing `flick_serve` | **85** |
| `high_serve` approved | **0** |
| `low_serve` approved | **0** |

All 918 are materialised as review records at `PENDING`. `candidate_subtype` is **null**
on all 833 generic serves: proposing a subtype from an annotation that records only *that*
a serve happened would be the automatic relabelling this gate forbids.

## 6. Reviewer status

`reviewer_registry_state: EMPTY` — 0 reviewers, none invented.

The schema is complete and ready (`reviewer_id`, `display_name`, `role`, `status`,
`registered_at`, `scope`). Two properties are worth knowing:

- **The state is derived, not declared.** `serve_annotation_service.registry()` recomputes
  it from the list of ACTIVE reviewers on every read, so a file that claims `ACTIVE` with
  an empty list cannot unblock the gate by assertion.
- **A decision from an unregistered reviewer raises**, it does not warn. So does a
  registered reviewer without `serve_subtype_annotation` scope.

## 7. Annotation status

| Status | Count |
| --- | --- |
| PENDING | **918** |
| APPROVED | 0 |
| UNCERTAIN | 0 |
| REJECTED | 0 |
| REVIEW_BLOCKED | 0 |

`annotation_complete = false` (pending 918, `allow_pending_exclusion` false).

**The five canonical labels** are `high_serve`, `flick_serve`, `low_serve`, `uncertain`,
`not_a_serve`. The brief's own example list contained `flick_serve` twice;
`validate_allowed_labels` treats a duplicate as an **error**, not something to tidy away,
because a duplicated option in a review UI is a real way to record two meanings under one
name.

**Uncertain is a first-class outcome.** It is recorded, never promoted, never tie-broken,
and `trainable_examples()` excludes it at the source so no consumer can opt back in.

## 8–9. Class and match distribution

`reports/serve_subtype_distribution.json` — all zero except pending, because no review has
happened. Per-match distribution is reported alongside, since the final split is by MATCH
and a class present in only one match cannot support a leakage-free split.

Train/validation/test distribution is **deliberately absent**: the production split is not
rebuilt until approved labels exist.

## 10. Split status

The existing match-level split stands and is verified: **MATCH** unit, 12 matches, 8/2/2,
**zero overlap** on all three pairs. It will be rebuilt from approved labels once they
exist, and the 8/2/2 target will be abandoned if it creates zero-class test coverage.

## 11. Provenance status

`reports/serve_annotation_provenance.json` — 0 approved, 0 traceable, 0 incomplete.

Every approved example must carry `reviewer_id`, `review_timestamp`, `source_video`,
`match_id`, `original_label`, `reviewed_label`, `frame_id`, `timestamp_seconds` and
`policy_version`. An example missing any of them is reported as incomplete rather than
approved.

The audit log (`reports/serve_annotation_audit.jsonl`) is **append-only**: a reviewer who
changes High Serve → Uncertain leaves both decisions behind, with old and new status, old
and new label, timestamp and reason.

**Independent review**: `independent_review_percentage: null`, status `NOT_ESTABLISHED`.
The schema supports `primary_reviewer` / `secondary_reviewer` / `agreement_status`
(`AGREE` / `DISAGREE` / `PENDING`) so it can be switched on later. Agreement is **not**
computed with one reviewer: reporting 100% agreement in that case would be arithmetically
true and completely misleading.

## 12. Existing flick_serve policy

`config/stroke_annotation_policy.json` → `existing_bfmd_flick_serve_policy:
REVIEW_REQUIRED` (the default).

The 85 existing labels are human annotations with complete media. Accepting them as
production ground truth is defensible — and it is a project decision about what counts as
evidence, not an engineering one, so it is not made here. Setting
`ACCEPT_AS_SOURCE_GROUND_TRUTH` must be a recorded, attributable act by an
`APPROVING_AUTHORITY`, and the policy file records who changed it and when.

## 13. ShuttleSet22 status

`reports/shuttleset22_mapping_candidates.json` — unchanged and **UNAPPROVED**:

| Source | Gloss | Instances | Proposed | Status |
| --- | --- | --- | --- | --- |
| 發長球 | long serve | 1,029 | `high_serve` | **UNAPPROVED** |
| 發短球 | short serve | 3,054 | `low_serve` | **UNAPPROVED** |

Not deleted, not used, not presented as ground truth. Zero ShuttleSet records exist in the
review pool — asserted by the gate and by `test_19`.

## 14. Production checkpoint status

| | |
| --- | --- |
| Checkpoint | `outputs/stroke_models/BFMD_offline_tcn.pt` |
| SHA256 | `cb4b12b2…` — **verified unchanged** |
| `production_status` | **REJECTED** |
| `CHECKPOINT_TAXONOMY_MISMATCH` | **still reported** |
| Runtime | unchanged; not pointed at any candidate |

## 15. Final data gate status

```
reviewer_registry                    BLOCKED   state=EMPTY, 0 active reviewers
event_count                          PASS      918 candidates, 918 review records
media_availability                   PASS      918 of 918 media-eligible
annotation_complete                  BLOCKED   pending=918
allowed_labels                       PASS      5 canonical labels
provenance                           BLOCKED   0 approved
audit_log                            PASS      0 entries for 0 approved
match_coverage                       BLOCKED   0 matches per subtype
production_split_integrity           BLOCKED   not rebuilt - requires approved labels
serve_subtype_coverage               BLOCKED   requires an approved-label split
nine_class_coverage                  BLOCKED   requires an approved-label split
no_invented_labels                   PASS      none
no_unapproved_cross_corpus_mappings  PASS      2 candidates, all UNAPPROVED
legacy_checkpoint_unchanged          PASS      sha256 matches the manifest
```

**CURRENT STATUS = DATA_BLOCKED**

## A contamination this task found in its own tests

The test fixture originally swapped the reviewer registry and the review directory but
**not** the audit path, so six fake-reviewer decisions were appended to the real
`reports/serve_annotation_audit.jsonl` — a production provenance record containing
fabricated human decisions, which is exactly what this gate exists to prevent.

The fixture now isolates the audit log too, `test_20` asserts no `test:` event id or fake
reviewer can appear in the production log, and the six entries were **quarantined**, not
deleted, to `artifacts/quarantine/`. The append-only rule protects real decisions from
being rewritten; it is not a reason to keep fabricated ones, nor to destroy the evidence
that they happened.

The production audit log is now absent, which is correct: **0 real decisions have been
made.**

## What unblocks this

1. **Register one qualified reviewer** in `config/reviewer_registry.json`.
2. Run the review tool:
   `.venv313\Scripts\streamlit.exe run streamlit_app/serve_review_app.py`
3. Work the 918-event queue. Nothing is pre-selected; Save is disabled until a label is
   chosen; Uncertain is a real answer.
4. Re-run `scripts/run_serve_annotation_gate.py`.

At roughly 70 serves per match across 12 matches this is a bounded task. Everything else —
media, windows, workflow, provenance, audit, split — is already in place and waiting.
