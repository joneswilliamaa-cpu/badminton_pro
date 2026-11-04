# Contact detection: evaluation

**For:** engineers and the project owner.

**Status: the contact detector is EXPERIMENTAL and NOT VALIDATED.**

**What this evaluation is:** a frozen, one-time, research-only evaluation on human labels that were never used to fit the detector. Those labels are **single-annotator and on rights-restricted footage**, so this is engineering evidence, not validation.

**What it found:**

- **Doubles:** the detector that the dashboard serves today scores well below the figures quoted for it.
- **High Serves:** it misses almost all of them.
- **The new candidate layer:** it improves nothing measurable on doubles. On serves, it trades away half the remaining recall to remove pre-serve false contacts.

Nothing is promoted, and nothing is enabled.

Artifacts are in `outputs/contact_stroke/eval/`:

- `plan.json`, `clock_check.json`, `protocol.json` (sha256 `a56dd9cb…`), each written once;
- `final_results.json` (sha256 `a3798c41…`);
- `final_runs.jsonl`: one run, started 2026-10-10T00:58:34;
- `dev_results.json`.

## 1. Data and provenance

| set | footage | labels | unit of truth | FINAL_TEST size |
|---|---|---|---|---|
| **DOUBLES** | BFMD men's doubles broadcasts (2023–2024), 6 matches; live perception run here | human hit / bounce / net-hit marks, 1 annotator per match, never used to fit any contact detector | 30 rally intervals (seeded sample, eligibility declared before perception), exhaustive inside each | 283 hits, 3.9 min of rally |
| **HIGH_SERVE** | FineBadminton-20K / Fine-Badminton broadcasts, 31 videos; live perception cached by Phase 5B/5C | human serve-contact marks, 1 registered reviewer, never used to fit any detector | each serve; the contact-free frames before it; positives only after it | 156 serves scored, after excluding 22 CLOCK_MISMATCH and 3 not visible; 1.9 min of pre-serve frames |

**Independence and leakage:**

- **No same-match overlap** with the detector's BFMD singles training matches. There are 18 one-player overlaps (High Serve); contact physics does not depend on identity.
- **DEV vs FINAL_TEST:** DEV is 1 doubles match and 3 High Serve videos, used only to debug the harness. DEV and FINAL share one doubles pair.

**Rights:** BFMD is research-only. FineBadminton footage is LICENSE_BLOCKED.

**Frame clock:**

- High Serve marks were checked one by one: 163 consistent, 22 mismatched, all on the five FineBadminton videos with timestamp gaps (`CONTACT_GROUND_TRUTH_READINESS.md` §2). *Corrected 2026-10-10:* this line first said "two" videos.
- BFMD doubles matched a sequential decode at both checked frames.

## 2. Protocol (frozen before the FINAL_TEST read)

- **Detector:** `contact_offline_h15_tcn_E_full.pt` (sha in the protocol), with its validation-calibrated event threshold 0.80. It is called through production's own court path (`court_frame_for`). **Nothing was tuned.**
- **Tolerance:** 5/30 s = 166.7 ms (5 frames at 30 fps, 4 at 24.7–25 fps), with one-to-one matching (`src/contact/evaluate.match_events`). Bands are also reported at 1, 2 and 3 frames-at-30fps.
- **Arms on the same run:**
  - **PRODUCTION:** every peak at or above the threshold, which is what the dashboard shows. Its events are identical to production's on 3 stored analyses; see the integration report.
  - **CONFIRMED:** the candidate layer's evidence-sufficient events.
- **Scoring:**
  - DOUBLES: the rally interval; an unmatched detection there is a false contact, typed by whether it landed on a labelled bounce or net hit.
  - HIGH_SERVE: false contacts are counted only before the serve, since the opponent's return after it is unlabelled.
  - Half a detector window is excluded at every cached-span edge.

**Changes made before freezing, all on non-evaluation data or label metadata, never on a result:**

1. **The court rule became per camera shot.** It was per-frame `court.valid` at the peak. The parity check on stored uploads showed the per-frame flag is true on only 3–57 of 300 frames of fixed-camera footage, while the detector projects through one static court.
2. **The clock check was added**, with the CLOCK_MISMATCH exclusion. It was prompted by a sampled frame-alignment audit.
3. **An empty scoring region adds no exposure.** This is a guard; no planned unit triggers it.

## 3. Results [MEASURED, FINAL_TEST, read once]

### DOUBLES (30 rallies, 6 matches, 283 human contacts)

| | PRODUCTION | CONFIRMED |
|---|---|---|
| precision | **0.731** (158/216) [0.669, 0.786] | identical |
| recall | **0.558** (158/283) [0.500, 0.615] | identical |
| F1 | 0.633 | 0.633 |
| false contacts / minute | **14.8** (58 in 3.91 min) [11.3, 19.2] | identical |
| false contacts by type | 45 on nothing labelled, 9 on a bounce, 4 on a net hit | |
| serve recall (first hit of a rally, derived) | 0.433 (13/30) [0.274, 0.608]; 17 missed | |
| rally-shot recall | 0.573 (145/253) [0.512, 0.633]; 108 missed | |
| timing on matches | median signed +1 frame (+33 ms); mean absolute 1.56 frames (52 ms); p90 100 ms; 58 % within 1 frame, 77 % within 2, 91 % within 3, 100 % within 5 | |
| coverage (CONFIRMED / PRODUCTION) | 1.00 (216/216) | |

**Per match** (the unit of independence; the pooled intervals treat contacts as independent and so understate this spread):

| match | recall | precision | FP / min |
|---|---|---|---|
| Rankireddy/Shetty v Liu/Ou 2023 | 0.72 | 0.84 | 13.4 |
| Ong/Teo v He/Ren 2024 | 0.70 | 0.82 | 12.4 |
| Goh/Izzuddin v He/Ren 2024 | 0.63 | 0.73 | 14.0 |
| Fikri/Marthin v Goh/Izzuddin 2024 | 0.59 | 0.67 | 20.3 |
| Ong/Teo v Alfian/Ardianto 2024 | 0.42 | 0.79 | 7.7 |
| Fikri/Marthin v Kjær/Søgaard 2024 | **0.17** | **0.30** | 25.5 |

**Recall by evidence at the truth contact** (stratified by what the footage offered, not by what the detector did):

| stratum | recall |
|---|---|
| 0–3 shuttle detections within ±0.27 s | **0.04** (1/27) |
| 4–8 detections | 0.62 (51/82) |
| ≥ 9 detections | 0.61 (106/174) |
| low shuttle-detection quality (< 25 % of the window) | 0.18 (6/34) |
| camera cut inside the window | 0.00 (0/6) |
| ≥ 5 people in frame | 0.25 (3/12) |

### HIGH_SERVE (156 serves, 31 videos)

| | PRODUCTION | CONFIRMED |
|---|---|---|
| serve recall | **0.077** (12/156) [0.045, 0.130] | 0.038 (6/156) [0.018, 0.081] |
| false contacts before the serve | 5 in 1.86 min = 2.7 / min [0.9, 6.3]; precision there 0/5 | **0** [0, 2.0 / min] |
| timing on the 12 matches | median signed −1 frame; mean absolute 2.0 frames (70 ms) | |
| coverage | 0.904 (179/198 events kept) | |

**Where the nearest production event fell, for each serve:**

| distance from the human mark | serves | what it means |
|---|---|---|
| within 5 frames (matched) | 12 | detected |
| **6–15 frames late** | **27** | clustered at **+8 to +10 frames (~300 ms)** |
| 16–45 frames | 13 | |
| more than 45 frames | 80 | usually the opponent's return |
| none | 24 | |

**The serve result does not depend on shuttle visibility** (recall 0.03–0.11 in every stratum). So it is not the doubles failure mode.

## 4. What the numbers say

1. **The served detector does not transfer to new broadcast footage at the quality quoted for it.**
   - The dashboard's model card (`contact_stroke_service.VALIDATION_METRICS`) quotes recall 0.931 and precision 0.948, on BFMD singles features from BFMD's own annotation layers, and 0.844 recall on live perception.
   - On unseen doubles with live perception, recall is 0.56 and precision 0.73; one match falls to 0.17 and 0.30.
   - **Shuttle detection near the contact is the dominant driver:** with fewer than 4 shuttle detections around a contact, it is found 4 % of the time.
2. **High Serve contacts are essentially not detected at the frozen tolerance.**
   - **What was found:** most serves had no detection near the contact. The rest had one 8–10 frames after the human mark.
   - **Two possible readings:**
     - **Detector lateness on serves:** a serve has no pre-contact trajectory, so the detector may be keying on the visible departure.
     - **A labelling-convention difference:** this annotator may mark contact earlier than BFMD's annotators did.
   - **Why they cannot be separated:** a single annotator cannot settle it. The frozen 5-frame result stands; a looser tolerance was not, and must not be, applied after the fact.
3. **The candidate layer did not improve measurable performance.**
   - **On doubles:** every event inside a rally passed its evidence check, so the CONFIRMED arm equals production. The rules abstain on what they were designed to catch (truncated windows, cuts, sparse shuttle, no pose), but those cases sit mostly at span edges here.
   - **On serves:** it removed all 5 pre-serve false contacts, at the cost of 6 of 12 true detections.
   - **Conclusion:** the layer is kept as an auditable evidence record with abstention, not as a performance improvement.
4. **No acceptance criterion is met.** The project's proposed bar (`CONTACT_GROUND_TRUTH_FINAL.json`) requires precision ≥ 0.80 and recall ≥ 0.70 on interval lower bounds, and ≤ 2 false contacts per minute. Doubles gives 0.669, 0.500 and 14.8. The labels also fail the 2-reviewer requirement.

## 5. Latency and memory [MEASURED, one host, RTX 3060]

| item | measurement |
|---|---|
| detector plus candidate layer over stored perception | **1.27 ms per frame** (29,332 frames in 37.3 s, 186 units) |
| GPU peak allocated | 53.5 MB |
| process RSS | 968 MB |
| perception itself, for reference (this host, contended) | about 0.3 s per frame (e.g. 328 frames in 106 s). It dominates end-to-end cost by roughly 250× |

## 6. Limitations

- **Labels:** single annotator everywhere, so annotation jitter is unmeasured. BFMD has no observability field. The doubles serve role is derived from hit order.
- **Precision for serves:** measured only before the serve, on 1.9 minutes.
- **Clustering:** intervals assume independent contacts. The per-match table shows strong clustering.
- **Rights:** research-only footage. These numbers may not be used as production validation.
- **Not covered:** non-broadcast footage, phone or club video, and singles live perception on new matches.

## 7. Verdict

**EXPERIMENTAL; the evaluation is research-only; the detector is not validated.**

- The contact layers stay disabled in the pipeline.
- The dashboard path is unchanged; changing what it serves is an owner decision, informed by §4.1.
- Stroke work stays gated (`STROKE_RECOGNITION_EVALUATION.md`).

## Note added 2026-10-10: two caveats found later. The numbers above are unchanged and were not re-scored.

1. **Cold-start confound.** Every perceived unit started cold:
   - 30 frames before each doubles rally;
   - 40–50 frames before each High Serve.

   A controlled experiment on development rallies (`SHUTTLE_CONTACT_COVERAGE_DIAGNOSTICS.md` §4) shows that shuttle detection is unaffected by a cold start, but **player tracking lags for about 60 frames**. Singles contacts within 30–59 frames of a cold start are found 52 % of the time, against about 70 % later. The serve results above (doubles serve recall 0.43; High Serve recall 0.077) are therefore likely understated relative to a whole-video production run, by an amount not measured for serves.
2. **Five videos, not two.** The 22 CLOCK_MISMATCH marks are on five variable-frame-rate videos, not two (`VIDEO_TIMESTAMP_VALIDATION.md`).
