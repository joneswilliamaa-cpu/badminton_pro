# FineBadminton-20K - dataset audit

Generated 2026-10-02T19:55:12.287429+00:00. DATASET AUDIT ONLY: no model trained, no split written, the Phase 5E/5F corpus untouched, no label remapped into the project contract, no contact frame fabricated.

> **FINAL STATUS: VIDEO_PROCESSABLE** - per class: {'smash': 'AUDIT_ONLY', 'drop': 'AUDIT_ONLY', 'clear': 'AUDIT_ONLY', 'drive': 'AUDIT_ONLY', 'lift': 'AUDIT_ONLY', 'net_shot': 'AUDIT_ONLY', 'high_serve': 'VIDEO_PROCESSABLE', 'flick_serve': 'NOT_USABLE', 'low_serve': 'NOT_USABLE'}

## 1. Release

iLearn-Lab/Finebadminton-20K @ 72cae601 (last modified 2026-04-02T02:03:43.000Z): 70 videos (43.4 GB), 70 annotation files, 2066 rallies, 20757 hit annotations. Local copy verified byte-identical. Code repository iLearn-Lab/MM25-FineBadminton @ d3fd88b6. See FINEBADMINTON20K_PROVENANCE.md and FINEBADMINTON20K_LICENSE_PROVENANCE.md.

Annotation structure: per video a list of rallies {fps, resolution, start/end frame, hitting[], playerList, QA, evaluations}; each hit {start_frame, end_frame, player, Foundational Actions Level {hit type, subtype[], hitter top/bottom, ball area}, Tactical Semantics Level, Decision Evaluation Level}. Frame rates: 30 fps and ~24.6-25 fps; 1280x720 and 1920x1080 (1912x1080 in one video).

## 2. Mapping (strict; proposals, not contract)

| Class | Mapped | Explicit (finding) | Explicit name (proposed) | Pending review | On twin videos | Independent videos |
|---|---|---|---|---|---|---|
| Smash | 2432 | 0 | 0 | 2432 | 300 | 61 |
| Drop | 1370 | 0 | 935 | 435 | 210 | 61 |
| Clear | 1368 | 0 | 1368 | 0 | 196 | 61 |
| Drive | 1814 | 0 | 1814 | 0 | 172 | 61 |
| Lift | 705 | 0 | 705 | 0 | 86 | 59 |
| Net Shot | 2950 | 0 | 2950 | 0 | 294 | 61 |
| High Serve | 228 | 228 | 0 | 0 | 25 | 24 |
| Flick Serve | 0 | 0 | 0 | 0 | 0 | 0 |
| Low Serve | 0 | 0 | 0 | 0 | 0 | 0 |

Not in the nine: {'SOURCE_DEFINED_MAPPING_PENDING': 1719, 'AMBIGUOUS_MAPPING': 3548, 'UNSUPPORTED': 4573, 'UNMAPPED': 38, 'GENERIC_SERVE': 12}; short serve 1719 (mapping pending). Full table: FINEBADMINTON20K_CLASS_MAPPING.csv.

## 3. Contact

FineBadminton annotates a stroke SPAN (start -> follow-through end; median 26 frames). No field marks the contact. On the 9 frame-identical twin broadcasts, 2395 FineBadminton hits pair with a ShuttleSet annotated hit frame: it sits 9 frames after the span start (median; p10-p90 5-14), inside the span 2326 times. Against the 54 contacts the project already CORROBORATED, the contact sits -2.0 frames from the span start (p10-p90 -16-9) and inside the span only 27 times. Classification: CONTACT_EXACT 0; CONTACT_APPROXIMATE only on twins (= ShuttleSet events); STROKE_SPAN_ONLY everywhere else.

Label agreement with ShuttleSet on the SAME strokes (twins): {'None|None': 518, 'None|lift': 292, 'net_shot|net_shot': 248, 'None|net_shot': 220, 'clear|clear': 189, 'drop|drop': 151, 'smash|smash': 126, 'smash|None': 99, 'None|low_serve': 86, 'lift|lift': 82, 'drive|drive': 57, 'smash|drop': 50, 'drive|drop': 37, 'drop|None': 35, 'drive|None': 28, 'net_shot|None': 25, 'drive|lift': 24, 'high_serve|None': 24, 'drive|clear': 22, 'None|drive': 18, 'None|smash': 14, 'None|drop': 12, 'smash|drive': 12, 'drop|smash': 6, 'drop|net_shot': 5, 'drop|drive': 3, 'smash|clear': 2, 'smash|net_shot': 2, 'None|clear': 2, 'clear|None': 1, 'lift|smash': 1, 'clear|drop': 1, 'high_serve|smash': 1, 'clear|drive': 1, 'net_shot|lift': 1}

## 4. Perception pilot (feasibility, not training data)

| Group | Events | Perceived | Pass existing QC | Suggestion found | [31,104] at suggestion | Would pass other gates | Rejections at suggestion |
|---|---|---|---|---|---|---|---|
| clear | 20 | 20 | 0 | 15 | 15 | 15 | {'CONTACT_UNCERTAIN': 5} |
| drive | 20 | 20 | 0 | 11 | 11 | 11 | {'CONTACT_UNCERTAIN': 9} |
| drop | 20 | 20 | 0 | 11 | 11 | 11 | {'CONTACT_UNCERTAIN': 9} |
| high_serve | 20 | 20 | 0 | 11 | 10 | 10 | {'CONTACT_UNCERTAIN': 9, 'CAMERA_CUT': 1} |
| lift | 20 | 20 | 0 | 12 | 12 | 12 | {'CONTACT_UNCERTAIN': 8} |
| net_shot | 20 | 20 | 0 | 15 | 15 | 15 | {'CONTACT_UNCERTAIN': 4, 'MISSING_COURT': 1} |
| short_serve | 20 | 20 | 0 | 11 | 8 | 0 | {'CAMERA_CUT': 2, 'CONTACT_UNCERTAIN': 9, 'INSUFFICIENT_PRECONTACT': 1} |
| smash | 20 | 20 | 0 | 13 | 13 | 13 | {'CONTACT_UNCERTAIN': 7} |

Median perception 78.2 s/event; 13238.4 GPU-seconds in total. Every event fails the existing QC with CONTACT_UNCERTAIN, as it must: the source gives no contact and the only automatic estimator failed validation. The suggestion columns answer only 'can this footage yield a valid window'.

## 5. Duplicates, overlap, leakage

Per FineBadminton video (worst verdict): {'SAME_PLAYERS_DIFFERENT_MATCH': 4, 'UNRELATED': 54, 'SAME_MATCH_CANDIDATE_UNVERIFIED': 3, 'BROADCAST_TWIN': 9}. Rally-timing controls: {'positive_min_fraction': 0.875, 'negative_max_fraction': 0.5, 'threshold': 0.8, 'separates': True}. Events on twin videos: 2497. FineBadminton players in the current corpus: ['alex lanier', 'an se young', 'anders antonsen', 'angus ka long ng', 'axelsen viktor', 'blichfeldt mia', 'busanan ongbamrungphan', 'carolina marin', 'chen chou tien', 'chen long', 'cheuk lee yiu', 'chia hao lee', 'chochuwong pornpawee', 'christie jonatan', 'feng li shi', 'gemke rasmus', 'jia lee zii', 'katethong supanida', 'kento momota', 'kidambi srikanth', 'kunlavut vitidsarn', 'pusarla sindhu v.', 'qi shi yu', 'sameer verma', 'wang xing zheng']. Independent videos per class: {'smash': 61, 'drop': 61, 'clear': 61, 'drive': 61, 'lift': 59, 'net_shot': 61, 'high_serve': 24, 'flick_serve': 0, 'low_serve': 0}.

## 6. Class balance

| Class | Current (5E) | FB raw mapped | FB feature-ready | Combined potential (raw) | Relative gain (raw) |
|---|---|---|---|---|---|
| Smash | 426 | 2432 | 0 | 2858 | 5.71 |
| Drop | 213 | 1370 | 0 | 1583 | 6.43 |
| Clear | 249 | 1368 | 0 | 1617 | 5.49 |
| Drive | 256 | 1814 | 0 | 2070 | 7.09 |
| Lift | 756 | 705 | 0 | 1461 | 0.93 |
| Net Shot | 942 | 2950 | 0 | 3892 | 3.13 |
| High Serve | 3 | 228 | 0 | 231 | 76.0 |
| Flick Serve | 28 | 0 | 0 | 28 | 0.0 |
| Low Serve | 313 | 0 | 0 | 313 | 0.0 |

## 7. Readiness criteria

| Criterion | Met |
|---|---|
| 1_provenance_documented | True |
| 2_license_provenance_reviewed | True |
| 4_continuous_videos | True |
| 5_temporal_context | True |
| 6_contact_strategy_validated | False |
| 8_existing_qc_passes | False |
| 9_duplicate_audit_completed | True |
| 10_11_video_match_leakage_controlled | True |
| 12_source_confounding_analysed | True |
| 3_nine_class_mapping_verified | only High Serve (explicit); all else needs review |
| 7_[31,104]_demonstrated | at a suggested contact only |

## 8. Answers

- **Q1** 20757 hit annotations (2066 rallies, 70 videos)
- **Q2** 10867 map to a production class at all; only 8000 by an explicit class name, and only 228 (High Serve) under an existing project finding - every other mapping is a proposal that needs a reviewer
- **Q3** Smash 2432 (0 explicit, 0 explicit-proposed, 2432 pending); Drop 1370 (0 explicit, 935 explicit-proposed, 435 pending); Clear 1368 (0 explicit, 1368 explicit-proposed, 0 pending); Drive 1814 (0 explicit, 1814 explicit-proposed, 0 pending); Lift 705 (0 explicit, 705 explicit-proposed, 0 pending); Net Shot 2950 (0 explicit, 2950 explicit-proposed, 0 pending); High Serve 228 (228 explicit, 0 explicit-proposed, 0 pending); Flick Serve 0 (0 explicit, 0 explicit-proposed, 0 pending); Low Serve 0 (0 explicit, 0 explicit-proposed, 0 pending); short serve 1719 pending (Low Serve unverified)
- **Q4** all 20757 - every annotation sits in a full-match video in the release (29 videos local; the rest downloadable, LFS sha256 published)
- **Q5** every annotation with a span (20756 of 20757) has >= 15 frames either side inside its full-match video; the pilot's per-event spans ran with 40 frames margin
- **Q6** 0 exact. FineBadminton gives a stroke SPAN only. On the 9 broadcast-twin videos a ShuttleSet hit frame can anchor the contact (2497 events there, all duplicates of ShuttleSet events); elsewhere no contact is approved
- **Q7** 95 of 160 pilot events built [31,104] at an AUTOMATIC_SUGGESTION contact (feasibility only - not a validated contact)
- **Q8** 0 of 160 pilot events pass the existing QC unchanged (no validated contact => CONTACT_UNCERTAIN); 87 would pass every other gate at the suggested contact
- **Q9** 70 videos, 70 matches (one video = one match), 69 players; independent of the existing corpus: 61 videos
- **Q10** 0 exact duplicates; 9 broadcast twins (ShuttleSet); 0 BFMD / BadmintonDB / Fine-Badminton duplicates; 4 same-players-different-match; 3 unverified ShuttleSet22 names (no video)
- **Q11** Smash: POTENTIALLY - 2132 explicit on 61 independent videos, contact needs a person; Drop: POTENTIALLY - 1160 explicit on 61 independent videos, contact needs a person; Clear: POTENTIALLY - 1172 explicit on 61 independent videos, contact needs a person; Drive: POTENTIALLY - 1642 explicit on 61 independent videos, contact needs a person; Lift: POTENTIALLY - 619 explicit on 59 independent videos, contact needs a person; Net Shot: POTENTIALLY - 2656 explicit on 61 independent videos, contact needs a person; High Serve: POTENTIALLY - 203 explicit on 24 independent videos, contact needs a person; Flick Serve: NO - 0 explicit flick serves (all 104 flick labels co-occur with high serve); Low Serve: NOT YET - short serve -> Low Serve mapping unverified
- **Q12** Not under the existing contract (0 feature-ready => Cramer's V unchanged at 1.0). As an upper bound, adding every mapped candidate would move V to 0.7368; even then Flick Serve gains nothing and Low Serve depends on an unverified mapping
- **Q13** Not yet. Full processing (~208 GPU-hours for the mapped non-twin candidates at the pilot's ~78 s/event) buys nothing feature-ready until a contact strategy and the label mappings are approved
- **Q14** Technically processable (continuous video, perception runs, [31,104] builds) but not yet corpus-ready: no validated contact, mappings unverified, and LICENSE_BLOCKED like every source
- **Q15** Decide the contact strategy for FineBadminton spans (human contact marks in the existing High Serve tool, or a pre-registered contact rule validated on the twin-video events that pair with a ShuttleSet CORROBORATED contact - 54 so far) and have a reviewer verify the proposed mappings (smash-family 'kill', drive, drop variants, short serve). High Serve is the first candidate: 228 explicit labels already queued in high_serve_contact_app.py

## 9. Summary

```
FineBadminton-20K Audit
========================

RAW ANNOTATIONS: 20757
VIDEOS: 70
RALLIES: 2066

CLASS COUNTS:
Smash: 2432
Drop: 1370
Clear: 1368
Drive: 1814
Lift: 705
Net Shot: 2950
High Serve: 228
Flick Serve: 0
Low Serve: 0

FEATURE-READY:
Smash: 0
Drop: 0
Clear: 0
Drive: 0
Lift: 0
Net Shot: 0
High Serve: 0
Flick Serve: 0
Low Serve: 0

TOTAL FEATURE-READY: 0

UNIQUE VIDEOS: 70
UNIQUE MATCHES: 70
UNIQUE PLAYERS: 69

DUPLICATES: 0 exact (video level); 2497 events sit on broadcast-twin videos (the same footage as ShuttleSet; 2395 pair with a ShuttleSet-annotated stroke)
BROADCAST TWINS: 9 videos (all ShuttleSet)

VIDEO LEAKAGE: 0 after canonical grouping (the 9 twins resolve to their ShuttleSet video)
MATCH LEAKAGE: 0 after canonical grouping
PLAYER OVERLAP: 25 of 69 FineBadminton players appear in the current corpus

SOURCE-LEAKAGE RESULT: no change under the existing contract (Cramer's V 1.0; 0 feature-ready added); upper bound with every mapped candidate V 0.7368

LICENSE: Apache-2.0 (code repo LICENSE file; dataset card metadata only); videos are BWF broadcasts with no rights grant -> LICENSE_BLOCKED for production
PROVENANCE: release iLearn-Lab/Finebadminton-20K@72cae601 verified byte-identical locally

FINAL STATUS: VIDEO_PROCESSABLE

NEXT ACTION: Decide the contact strategy for FineBadminton spans (human contact marks in the existing High Serve tool, or a pre-registered contact rule validated on the twin-video events that pair with a ShuttleSet CORROBORATED contact - 54 so far) and have a reviewer verify the proposed mappings (smash-family 'kill', drive, drop variants, short serve). High Serve is the first candidate: 228 explicit labels already queued in high_serve_contact_app.py
```
