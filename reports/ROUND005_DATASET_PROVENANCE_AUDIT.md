# Round 005: dataset provenance audit

For the project owner, legal counsel and the future dataset approver.
Date: 2026-11-18. Task BADMINTON-PRODUCTION-READINESS-005, F3 and F4.

**Status: no dataset is approved. PENDING_OWNER_ACTION.**
- The provenance record is `config/dataset_provenance.json` (generated 2026-11-10). It was not
  changed.
- The per-collection matrix is `ROUND005_DATASET_APPROVAL_MATRIX.csv`.
- **No media file was opened, read, hashed, moved or deleted.** Reconciliation used the manifests
  (the hash lists in `outputs/provenance/hashes/`) and `os.stat` only.

## 1. The round-004 counts, revalidated

| Status | Round 004 (reported) | Summary record | Sum of the per-file manifests | Sum of the collection records |
| --- | --- | --- | --- | --- |
| NEEDS_LEGAL_REVIEW | 131,753 | 131,753 | **131,753** | 131,753 |
| RESEARCH_ONLY | 14,663 | 14,663 | **14,663** | 14,647 |
| RESTRICTED_BROADCAST | 11,435 | 11,435 | **11,435** | 11,435 |
| UNKNOWN_PROVENANCE | 3,125 | 3,125 | **3,125** | 3,141 |
| LICENSED_DATASET | — | 8,314 | **8,314** | 8,314 |
| Total | — | 169,290 | 169,290 | 169,290 |

- **Confirmed.** The four reported counts equal the per-file manifests exactly.
- **On disk.** All 169,290 listed files exist, each with exactly its recorded size (stat only).
  0 are missing and 0 have changed size.
- **One discrepancy, explained.** In the collection record of `unclassified`, 16 files are
  UNKNOWN_PROVENANCE, while the manifest and the summary place them in RESEARCH_ONLY. The record
  lists 6 duplicate-status inconsistencies, each "resolved_to" the stricter known status
  (byte-identical copies of research-only assets), and the summary uses the resolved status. The
  collection record was not updated. **This is a record-keeping inconsistency for the owner to
  correct.** It does not change any total.
- **Other signals in the record:** 50 duplicate groups; 10 near-duplicate signals (for example
  the same broadcast recorded twice).

## 2. Collections

| Collection | Files | Status | Licence as recorded | Source |
| --- | --- | --- | --- | --- |
| rfdetr-shuttle | 74,791 | NEEDS_LEGAL_REVIEW | inherits shuttle-4sodm + badminton-crsqf (licence and content under review) | built from Roboflow sets |
| rfdetr-person-only | 23,997 | NEEDS_LEGAL_REVIEW | inherits badminton-crsqf | built from a Roboflow set |
| bfmd-feature-caches | 12,678 | RESEARCH_ONLY | inherits BFMD (research only) | features from BFMD and broadcast video |
| bfmd-extracted-frames | 11,317 | RESTRICTED_BROADCAST | BWF TV, do not redistribute | frames of the 19 BFMD videos |
| roboflow-shuttle-4sodm | 10,750 | NEEDS_LEGAL_REVIEW | CC BY 4.0 label | Roboflow Universe |
| roboflow-badminton-crsqf / clean-badminton-crsqf | 9,900 each | NEEDS_LEGAL_REVIEW | CC BY 4.0 label | Roboflow Universe |
| roboflow-pose / clean-pose | 4,157 each | LICENSED_DATASET | CC BY 4.0 | Roboflow Universe; still needs an approval record |
| unclassified | 2,443 | UNKNOWN_PROVENANCE (16 resolved to RESEARCH_ONLY) | unknown | not recorded |
| roboflow-shuttle-a3n01 | 2,362 | NEEDS_LEGAL_REVIEW | CC BY 4.0 label | Roboflow Universe (frames from broadcast; see the court model) |
| videobadminton | 1,873 | RESEARCH_ONLY | no data licence; paper CC BY-NC-SA 4.0 | GitHub / Drive |
| clean-court-corner | 694 | UNKNOWN_PROVENANCE | unknown | Roboflow-style export, no README |
| model-checkpoints | 146 | NEEDS_LEGAL_REVIEW 50 / RESEARCH_ONLY 96 | per model | trained by the project |
| broadcast-downloads | 51 | RESTRICTED_BROADCAST 50 / NEEDS_LEGAL_REVIEW 1 | none for reuse | yt-dlp downloads |
| finebadminton20k-videos | 29 | RESTRICTED_BROADCAST | card apache-2.0; footage BWF YouTube | Hugging Face |
| bfmd-videos | 19 | RESTRICTED_BROADCAST | none; "copyright BWF TV" | YouTube broadcasts |
| fine-badminton-zenodo | 11 | RESTRICTED_BROADCAST | CONFLICT: Zenodo CC BY 4.0 vs shipped CC BY-NC 4.0 | Zenodo |
| dashboard-uploads | 7 | RESTRICTED_BROADCAST 4 / UNKNOWN 3 | none | user uploads |
| external-validation-footage | 6 | RESTRICTED_BROADCAST 5 / UNKNOWN 1 | none | operator-held videos |
| badminton-dataset-workspace, external-s2-doubles | 1 each | NEEDS_LEGAL_REVIEW | mixed / none declared | — |

## 3. Two warnings for the approver

- A dataset licence label is not a clearance of every clip in it. Several Roboflow sets carry a
  CC BY 4.0 label from the uploader while their frames came from broadcast video the uploader
  did not own. Examples: `shuttle-a3n01`, and the frame sources of `crsqf` and `4sodm`, which are
  unknown.
- Presence on disk is not a licence. Restricted and unknown-origin media stay blocked by the
  real-footage gate's `license_scope` check, whatever records are added.

## 4. Approval workflow (no approval was created)

A dataset approval needs, per collection:
- the licence text as served, archived;
- the source of every item and the right to use it;
- the basis for identifiable people;
- a named dataset approver (decision 13) and the legal reviewer;
- an explicit decision and its date;
- the permitted scope (development, evaluation, training, commercial);
- the redistribution decision;
- an evidence reference.

The release gate's `datasets` condition stays PENDING_OWNER_ACTION until no blocking status
remains and each LICENSED_DATASET collection has an approval record.
