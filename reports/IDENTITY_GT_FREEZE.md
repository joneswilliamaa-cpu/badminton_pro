# Identity ground truth: freeze

## Status: no ground truth is frozen

No session exists in the real store, so no final ground truth exists and **no ground-truth hash
exists**.

Two things are frozen today:

- the benchmark **manifests**, which decide what will be annotated;
- nothing else: the **split** is not frozen, because it is LEAKAGE_RISK.

| frozen artifact | sha256 (canonical JSON content) | state |
|---|---|---|
| `manifests/identity-gt-pilot-2/manifest.json` | `e47914a2a7de3eeb63c18ff4b53564549ce545fe9d0891d74ac478677f5262f6` | ready for a pilot session |
| `manifests/identity-gt-benchmark-2/manifest.json` | `8b594c5bee14ec7138028b1e42b6576098d4e9c317eaa3aae6f59f302c7f6bfe` | ready; the split decision is pending |
| `manifests/identity-gt-pilot-1/`, `identity-gt-benchmark-1/` | — | SUPERSEDED before any session: segments could span camera cuts (see `IDENTITY_GT_IMPLEMENTATION.md` §6) |

A manifest is written once. Re-freezing identical content is a no-op, and different content under
the same version is refused. Every service load re-verifies the manifest against its frozen hash,
so a manifest edited after freezing makes its sessions refuse to serve.

## 1. The workflow (brief section 18)

Each arrow is enforced by the store or the service:

1. **Dataset candidate**: the clips earlier phases designated for human labelling.
2. **Freeze benchmark manifest**: tracker-only, hashed, immutable.
3. **Assign Reviewer A / B**: two different registered people with the annotation scope, plus a
   third person as adjudicator.
4. **Independent blind review**: each reviewer sees only their own assignment.
5. **Reviewer A LOCK**, then **Reviewer B LOCK**, in either order; each is irreversible and
   records the hash-chain head.
6. **Agreement analysis**: computed once, from both locked reviews only.
7. **ADJUDICATION**: opened by an admin; decisions are new rows.
8. **Final GT**: built only when every disagreement has a decision.
9. **Deterministic ordering**, then **SHA256**, then **FROZEN**.

## 2. How the final record is built

Per tracker segment, per observation frame:

- **A's raw label equals B's raw label**: that label. UNSURE if either reviewer was unsure.
  Provenance `AGREED`.
- **Otherwise**: the latest adjudication of the disagreement covering that frame. Provenance
  `ADJUDICATED`, plus the `adjudication_reference`.
- **No decision exists**: the freeze is refused.

Consecutive frames with the same outcome form one final identity segment. The segments partition
the tracker segment.

Each record's `provenance` keeps both reviewers' assignment ids, their raw labels and the exact
submission ids. The final GT is therefore traceable to Reviewer A, Reviewer B and the
adjudication, without exposing any of it during primary review.

Players are renumbered **by first appearance** in the video (frame_start, then
track_segment_id), so the ground truth does not depend on which reviewer was called A. Each
record keeps its pre-renumbering label.

Record fields: `ground_truth_version, benchmark_version, dataset_version, session_id, video_id,
video_sha256, track_id, track_segment_id, identity_segment_id, frame_start, frame_end,
semantic_identity, uncertainty, off_court, transition_boundary, provenance,
adjudication_reference`. `track_id` was added because an evaluation joins on (track_id, frame).

## 3. Ordering and hash (brief section 20)

- **Order:** `video_id, track_segment_id, identity_segment_id, frame_start, frame_end`.
  Segment ids are zero-padded (`T0007.S002#I01`), so string order is stable.
- **Serialisation:** canonical JSON, meaning sorted keys, `(",", ":")` separators, UTF-8 and NaN
  refused. The hashed document contains **no timestamp**; `frozen_at` and `frozen_by` live in
  `metadata.json`.
- **ground_truth_hash** = SHA256 of that canonical document. `identity_ground_truth.json` *is*
  the canonical document, so `sha256sum identity_ground_truth.json` prints the ground-truth hash.
- `SHA256SUMS` covers `identity_ground_truth.json`, `identity_ground_truth.jsonl` and
  `metadata.json`.

## 4. Reproducibility and immutability

- **Repeated freeze:** running `freeze` again on a FROZEN session rebuilds the document from the
  append-only store, compares the hash and returns `ALREADY_FROZEN` with `reproduced`. It writes
  nothing, and file modification times are unchanged (test 26). A different version name for a
  frozen session is refused.
- **Verify:** `scripts/identity_gt.py verify` rebuilds and compares the hash, `SHA256SUMS` and
  the ordering.
- **What changes the hash:**
  - one label changes it (test 27);
  - one uncertainty changes it;
  - key order, input order and the order of disagreements do not (tests 24, 25).
- **After FROZEN:**
  - no submission and no adjudication can be added (database triggers);
  - no row can be updated or deleted;
  - the version directory is never overwritten;
  - a change needs a new session and a new `ground_truth_version`;
  - `INVALIDATED` can still be recorded against a frozen session, with a reason, and its files
    stay.

## 5. What a real freeze needs

1. The owner registers a second and a third real person, and grants the scopes
   (`player_identity_annotation` ×2, `player_identity_adjudication`, `player_identity_gt_admin`).
2. Pilot: one session on `identity-gt-pilot-2`, the whole workflow, freeze. A pilot GT is a
   DEVELOPMENT artefact and never evaluation data.
3. Benchmark: settle the split (§7 of `IDENTITY_GT_IMPLEMENTATION.md`), then one session per
   video of `identity-gt-benchmark-2`.
4. `scripts/identity_gt.py readiness`.
