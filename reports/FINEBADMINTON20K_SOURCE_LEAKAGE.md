# FineBadminton-20K - source leakage

Diagnostics use FEASIBILITY windows (contact = AUTOMATIC_SUGGESTION, not validated) - they describe whether FineBadminton footage is a distinct DOMAIN, never readiness. Grouped by video; target = source, never stroke.

| Scenario | Cramer's V (class x domain) |
|---|---|
| S0_current_phase5e_corpus | 1.0 |
| S1_plus_fb_feature_ready_under_existing_contract | 1.0 |
| S2_plus_fb_explicit_x_pilot_feasibility_rate (HYPOTHETICAL: needs validated contact and verified mapping) | 0.7711 |
| S3_plus_every_mapped_fb_candidate (UPPER BOUND, raw) | 0.7368 |

Gate reference: Phase 5F pre-registered gate G2: Cramer's V < 0.5; G1: every class >= 2 domains with >= 30 windows from >= 3 matches.

## Source-conditioned class distribution (upper-bound scenario)

| Class | BFMD | FineBadminton-20K | ShuttleSet |
|---|---|---|---|
| Clear | 249 | 1172 | 0 |
| Drive | 256 | 1642 | 0 |
| Drop | 213 | 1160 | 0 |
| Flick Serve | 28 | 0 | 0 |
| High Serve | 0 | 203 | 3 |
| Lift | 756 | 619 | 0 |
| Low Serve | 0 | 0 | 313 |
| Net Shot | 942 | 2656 | 0 |
| Smash | 426 | 2132 | 0 |

## Domain diagnostics (grouped by video; target = source)

| Diagnostic | n | videos | AUC | balanced acc | confusion |
|---|---|---|---|---|---|
| FB_smash_vs_BFMD_smash | [13, 426] | [13, 12] | 0.7485 | 0.5872 | [[3, 10], [24, 402]] |
| FB_drop_vs_BFMD_drop | [11, 213] | [11, 12] | 0.8391 | 0.6897 | [[5, 6], [16, 197]] |
| FB_clear_vs_BFMD_clear | [15, 249] | [15, 12] | 0.6846 | 0.6197 | [[6, 9], [40, 209]] |
| FB_drive_vs_BFMD_drive | [11, 256] | [11, 12] | 0.7493 | 0.6071 | [[3, 8], [15, 241]] |
| FB_lift_vs_BFMD_lift | [12, 756] | [12, 12] | 0.6685 | 0.6521 | [[4, 8], [22, 734]] |
| FB_net_shot_vs_BFMD_net_shot | [15, 942] | [15, 12] | 0.789 | 0.6523 | [[5, 10], [27, 915]] |
| FB_short_serve_vs_ShuttleSet_low_serve | [8, 313] | [8, 30] | 0.8395 | 0.6699 | [[3, 5], [11, 302]] |
| FB_high_serve_vs_ShuttleSet_low_serve (different classes; scale only) | [10, 313] | [10, 30] | 0.7463 | 0.6856 | [[4, 6], [9, 304]] |

Pilot feasibility rates used by S2: {'clear': 0.75, 'drive': 0.55, 'drop': 0.55, 'high_serve': 0.5, 'lift': 0.6, 'net_shot': 0.75, 'short_serve': 0.0, 'smash': 0.65}
