# ATTRIBUTION LEAKAGE AUDIT

**LEAKAGE_STATUS: CONTAMINATED**

48 packets · 48 events · 9 findings · 7 blocking

| severity | count |
|---|---|
| CRITICAL | 7 |
| MAJOR | 0 |
| INFO | 2 |

## The distinction this audit exists to draw

Two packets that SHOW the same frame are **not** the same incident if their subject differs. One is a legitimate second question about one moment; the other is one incident scored twice. Severity says which is which, and only the second is a defect.

## Findings

| id | type | severity | clips | method | resolution |
|---|---|---|---|---|---|
| AL001 | `FILENAME_VARIANT` | INFO | night_portrait, video1_kff, video2_edwin, video3_usopen, video4_allindia, video5_lindan | normalised stem 'sheet' | shared sheet image - packets are addressed by event id, not by file |
| AL002 | `OVERLAPPING_TEMPORAL_WINDOW` | INFO | video4_allindia | temporal window intersection | two different players over one stretch of time - distinct incidents that share a clock, not a duplicate |
| AL003 | `SELECTION_HISTORY_CONTAMINATION` | CRITICAL | night_portrait | transitive parameter provenance resolution | the clip may be used for development and never for a frozen measurement of this lineage |
| AL004 | `SELECTION_HISTORY_CONTAMINATION` | CRITICAL | video1_kff | transitive parameter provenance resolution | the clip may be used for development and never for a frozen measurement of this lineage |
| AL005 | `SELECTION_HISTORY_CONTAMINATION` | CRITICAL | video21_amateur | transitive parameter provenance resolution | the clip may be used for development and never for a frozen measurement of this lineage |
| AL006 | `SELECTION_HISTORY_CONTAMINATION` | CRITICAL | video2_edwin | transitive parameter provenance resolution | the clip may be used for development and never for a frozen measurement of this lineage |
| AL007 | `SELECTION_HISTORY_CONTAMINATION` | CRITICAL | video3_usopen | transitive parameter provenance resolution | the clip may be used for development and never for a frozen measurement of this lineage |
| AL008 | `SELECTION_HISTORY_CONTAMINATION` | CRITICAL | video4_allindia | transitive parameter provenance resolution | the clip may be used for development and never for a frozen measurement of this lineage |
| AL009 | `SELECTION_HISTORY_CONTAMINATION` | CRITICAL | video5_lindan | transitive parameter provenance resolution | the clip may be used for development and never for a frozen measurement of this lineage |

## What each finding means here

- **FILENAME_VARIANT (INFO)** — several packets share one contact-sheet image. Packets are addressed by event id, never by file, so this is a rendering artefact and not a corpus defect.
- **OVERLAPPING_TEMPORAL_WINDOW (INFO)** — two *different* players over one stretch of time. Distinct incidents that share a clock.
- **SELECTION_HISTORY_CONTAMINATION (CRITICAL × 7)** — every clip in this repository is in the transitive provenance of a parameter that reaches attribution. This is the finding that decides the split, and it is not fixable by re-sampling: it needs footage this repository does not have.

## What CLEAN would require

`CLEAN` here means *no blocking finding*. The duplicate, pixel, perceptual, filename, temporal and cross-stratum checks are all clean. The status is `CONTAMINATED` **solely** because of selection history, and no amount of corpus hygiene can clear it.
