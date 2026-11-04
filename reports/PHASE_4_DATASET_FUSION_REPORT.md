# PHASE 4 — dataset acquisition and fusion

**Status: `BLOCKED`** — the dataset is technically built and verified, and **0 events are production-eligible** because no source video is rights-cleared.

**No model was trained.** No checkpoint, accuracy, F1 or confusion matrix exists or is claimed.

---

## 1–2. Datasets and repositories inspected

| dataset | repository | ships video? | video reference | licence found | outcome |
|---|---|---|---|---|---|
| BFMD | github.com/Ning-D/BFMD | no — URL list + yt-dlp script | BWF TV YouTube | **none**; site terms: *non-commercial academic research only* | 19 local videos, 12 singles verified |
| ShuttleSet | CoachAI-Projects/ShuttleSet | no | `match.csv` YouTube URLs (43/44) | **none** in README | re-fetched (44 matches, 104 sets); downloaded |
| ShuttleSet22 | CoachAI-Projects/…/ShuttleSet22 | no | **none** | MIT (annotations only) | annotation-only; 8 matches share ShuttleSet's video |
| BadmintonDB | github.com/kwban/badminton-db | no | README table, 9 YouTube URLs | **none** | cloned this phase; downloaded |
| S2 Doubles | HuangYuHsien/S2DoublesDataset | no | prose only — no per-match URL | not recorded | annotation-only (`MISSING_SOURCE_VIDEO`) |
| TemPose | CVPRW 2023 paper | — | — | — | **no public code or data release found** |
| Badminton-hit-detection | arthur900530/Automated-Hit-frame-Detection… | no | Google Drive folder | MIT (code) | no source video to acquire |
| BST | Va6lue/BST-Badminton-Stroke-type-Transformer | no — code only | *"Download the videos from links in `set/match.csv`"* | MIT (code) | re-references ShuttleSet; nothing new |

**A licence on code or annotations creates no rights in the footage they describe.** ShuttleSet22's MIT covers annotations of BWF broadcasts; BST's and hit-detection's MIT cover their code.

## 3–6. Videos discovered, downloaded, unavailable, access required

| | count |
|---|---|
| ShuttleSet references | 43 URL + 1 without |
| BadmintonDB references | 9 |
| downloaded this phase | **50** (ShuttleSet 41, BadmintonDB 9) |
| already local (BFMD) | 19 |
| download failed | 2 |
| access required | 0 |
| no published reference | 1 ShuttleSet + 58 ShuttleSet22 + 3 S2 |

## 7–8. Technical validation and annotation alignment

| dataset | PASS | REVIEW | FAIL | test |
|---|---|---|---|---|
| ShuttleSet | 36 | 3 | 2 | time-column consistency + person detector at `player_location`, with temporal and borrowed-location controls |
| BFMD | 12 | 7 | 0 | annotators' own `framesCount` + detector at tracked boxes, same controls |
| BadmintonDB | 0 | 9 | 0 | annotated camera switches vs detected cuts, with a ±5 s shifted control (no pixel coordinates exist) |

**Every test was built to be able to fail**, and each has a control that must lose. Two findings from building them:

- **ShuttleSet's `frame_num` is no longer UNKNOWN.** `floor(frame_num / 30) == time` held for 894 of 895 strokes on the pilot, and `player_location` lands on the hitter's feet — verified by eye frame by frame, then by detector across every download. The earlier finding that the files carry *"no fps and no origin"* missed the `time` column.
- **My first spatial control was vacuous for BFMD.** Borrowing a box *half a list away* meant half a match away for ShuttleSet, but BFMD's boxes are ordered track by track — so it borrowed the *other player at the same moment*, and the detector correctly found them there (control hit-rate 0.46–1.00). The control was fixed to require ≥30 s separation, identically for every dataset, **thresholds unchanged**. BFMD's hit-rate at offset 0 was identical before and after; only the control moved (to 0.21–0.46). 12 of 12 singles then passed.
- **BFMD doubles stay REVIEW** — they ship no box track, so there is no identity or spatial evidence to test, and none was invented.

### Videos that FAILED alignment — no windows generated from them

| video | match | time consistency | hit@0 | borrowed-location control |
|---|---|---|---|---|
| `yt_8E98Gpk-fOM` | CHOU_Tien_Chen_Jonatan_CHRISTIE_Sudirman_Cup_2019_Quarter-fi | 1.0 | 0.042 | 0.0 |
| `yt_li1sbr6S34g` | CHOU_Tien_Chen_NG_Ka_Long_Angus_Sudirman_Cup_2019_Group_Stag | 1.0 | 0.167 | 0.167 |

**Time consistency is perfect on these, and it is exactly why it is not enough.** `time` and `frame_num` both come from the annotation file, so they agree with each other whatever video they are laid against. Only the video can say whether the origin is right.

Inspecting `yt_8E98Gpk-fOM` at its annotated frames shows **between-point close-ups of the players and a *TOURNAMENT RESULT* graphic from an earlier match** — where live rallies should be. That is the signature of a different time origin: the upload the URL now serves carries lead-in the annotators' copy did not. Both failing matches are the Sudirman Cup 2019, a team event whose uploads bundle several ties.

**No offset was estimated and applied.** Shifting the annotations to fit would invent the correspondence this step exists to prove. Without the test, these matches would have produced thousands of 31-frame windows of close-up faces labelled as smashes and clears.

## 9. Video deduplication

| | |
|---|---|
| unique videos (by sha256) | 74 |
| byte-identical duplicates | 0 |
| near-duplicate candidates (same frames + fps, different bytes) | 1 |

Includes the three operator-authorised local files, represented at their existing registry status. Perceptual hashing was not run; the near-duplicate screen is the metadata step only.

## 10. Event deduplication

| | |
|---|---|
| raw events | 122574 |
| merged as duplicates | 6902 |
| canonical events | 115672 |

The merges are exactly two kinds: **6,901** strokes of the 8 matches present in both ShuttleSet and ShuttleSet22, and **1** row repeated verbatim in a ShuttleSet source file. Both keep every source in `provenance.sources`.

**Two bugs in my own dedup were caught by the counts and fixed:**

- **Frame collisions are not duplicates.** Some ShuttleSet rallies give balls 1, 3 and 5 the *same* `frame_num`. Two strokes cannot share a frame, so the frame is wrong — but merging them hid real strokes, and in 9 cases folded a real label (a smash, a lift) into an *unknown* record. They are now kept apart: **620** records marked `SOURCE_FRAME_DEFECT`, none technically ready, including real labels that would otherwise have vanished.
- **Never form an identity from null fields.** BadmintonDB times strokes in seconds, so before its video's fps is measured there is no frame. `(match, None, player)` collapsed ~9,700 strokes into a handful of records — the same identity collapse this project once hit with 4,785 Roboflow rows. With no frame, rally position now identifies the stroke.

## 11. Source label distribution

| dataset | source label | records |
|---|---|---|
| ShuttleSet22 | 放小球 | 8164 |
| ShuttleSet22 | 挑球 | 7962 |
| ShuttleSet | 放小球 | 6290 |
| BFMD | hit | 5450 |
| ShuttleSet | 挑球 | 5330 |
| ShuttleSet22 | 擋小球 | 4987 |
| ShuttleSet22 | 長球 | 4362 |
| ShuttleSet | 擋小球 | 3620 |
| ShuttleSet22 | 切球 | 3530 |
| ShuttleSet22 | 殺球 | 3470 |
| BFMD | Rally | 3376 |
| ShuttleSet | 推球 | 2925 |
| ShuttleSet | 長球 | 2922 |
| BFMD | net_shot | 2875 |
| ShuttleSet22 | 發短球 | 2730 |
| ShuttleSet | 殺球 | 2586 |
| ShuttleSet22 | 推球 | 2160 |
| ShuttleSet | 切球 | 2144 |
| ShuttleSet22 | 點扣 | 2138 |
| BFMD | lift | 2098 |
| ShuttleSet | 發短球 | 2051 |
| ShuttleSet | 點扣 | 1648 |
| BFMD | bounce | 1556 |
| ShuttleSet | 未知球種 | 1407 |
| ShuttleSet | 勾球 | 1371 |
| ShuttleSet | 過度切球 | 1356 |
| BFMD | smash | 1354 |
| BadmintonDB | Net-Lift-Bh | 1211 |
| BadmintonDB | Smash | 1202 |
| BadmintonDB | Net-Shot-Bh | 1012 |
| BadmintonDB | Net-Lift | 947 |
| BadmintonDB | Net-Shot | 933 |
| ShuttleSet22 | 發長球 | 927 |
| BFMD | block | 919 |
| BFMD | drop | 905 |
| BFMD | drive | 868 |
| BadmintonDB | Block-Bh | 857 |
| BFMD | serve | 833 |
| BadmintonDB | Serve | 811 |
| ShuttleSet22 | 過度切球 | 803 |
| ShuttleSet22 | 未知球種 | 712 |
| ShuttleSet | 平球 | 700 |
| BadmintonDB | Dropshot | 666 |
| ShuttleSet22 | 後場抽平球 | 659 |
| ShuttleSet22 | 平球 | 655 |

## 12. Normalised nine-class distribution

| class | all canonical records | technically ready |
|---|---|---|
| Smash | 8892 | **3448** |
| Drop | 9620 | **3758** |
| Clear | 8599 | **3106** |
| Drive | 4879 | **2274** |
| Lift | 18692 | **6691** |
| Net Shot | 21713 | **9107** |
| High Serve | 0 | **0** |
| Flick Serve | 130 | **85** |
| Low Serve | 4285 | **1120** |

Every mapping is in `config/stroke_attribute_schema.json` with a recorded argument; nothing is hard-coded in the builder.

## 13–14. Unsupported and review-required labels

| source label | records |
|---|---|
| 擋小球 | 8629 |
| 推球 | 5085 |
| 點扣 | 3786 |
| 發長球 | 1334 |
| 撲球 | 1068 |
| block | 919 |
| Block-Bh | 857 |
| 發短球 | 669 |
| Block | 541 |
| push | 510 |
| 推撲球 | 223 |
| press | 155 |
| net_kill | 93 |
| Net-Kill | 70 |
| Net-Kill-Bh | 47 |

Block, Push, Net Kill, Press and the ShuttleSet kill (`點扣`) keep their source label with `stroke_class: null`. None was mapped: Push→Drive, Block→Net Shot and Kill→Smash are the unsafe mappings the brief forbids.

| classification status (CONTACT + SERVE) | records |
|---|---|
| `CLASSIFIED` | 76810 |
| `REVIEW_REQUIRED` | 23986 |
| `NOT_A_STROKE` | 5450 |
| `INSUFFICIENT_EVIDENCE` | 2431 |
| `MANUAL_REQUIRED` | 1644 |

## 15. Serve subtype coverage

| source label | stroke class | status | records |
|---|---|---|---|
| 發短球 | low_serve | `CLASSIFIED` | 4285 |
| 發長球 | - | `REVIEW_REQUIRED` | 1334 |
| serve | - | `MANUAL_REQUIRED` | 833 |
| Serve | - | `MANUAL_REQUIRED` | 811 |
| 發短球 | - | `REVIEW_REQUIRED` | 669 |
| flick_serve | flick_serve | `CLASSIFIED` | 85 |
| Flick-Serve | flick_serve | `CLASSIFIED` | 45 |

| subtype | all records | technically ready |
|---|---|---|
| High Serve | 0 | 0 |
| Flick Serve | 130 | 85 |
| Low Serve | 4285 | 1120 |

- **Low Serve is evidenced, not asserted.** ShuttleSet's *short serve* is accepted only where `landing_height` says the receiver met the shuttle *below* the net. The README defines 1=above and **0**=below; the data carries 1 and **2**, never 0 — the encoding disagrees with its own documentation, and is recorded rather than silently reinterpreted.
- **High Serve is 0, and cannot be otherwise from any annotation.** A *long serve* is either a high serve or a flick serve; both arrive above the net and land deep. The separator is trajectory shape, which no source annotates. The downloaded video makes it *measurable* — shuttle tracking over the window — which is a Phase 5 measurement.
- **Flick Serve comes only from BFMD and BadmintonDB**, which annotate the subtype directly.

## 16. Attribute coverage

See `STROKE_ATTRIBUTE_COVERAGE_REPORT.md`. Summary: `MEASURED` is limited to detector-verified player position and `ball_round`-derived rally phase; everything a human annotated is `NOT_VALIDATED`; shuttle speed and racket are `UNAVAILABLE` everywhere. Nothing is imputed.

## 17. 31-frame validation

| window status | records |
|---|---|
| `VALID` | 64863 |
| `MISSING_SOURCE_VIDEO` | 50135 |
| `SOURCE_FRAME_DEFECT` | 620 |
| `INVALID_WINDOW` | 54 |

A window is `VALID` only against a held video's *measured* frame count: `end − start + 1 == 31`, contact at index 15, `start ≥ 0`, `end < frame_count`. Without a video it is `MISSING_SOURCE_VIDEO`, never assumed valid. No window is padded or extrapolated.

## 18–19. Player overlap and split

| split | events | videos | matches | players |
|---|---|---|---|---|
| train | 20168 | 34 | 34 | 29 |
| val | 4566 | 7 | 7 | 11 |
| test | 4855 | 7 | 7 | 12 |

| shared players | count | who |
|---|---|---|
| train&val | 9 | an se young, anders antonsen, angus ka long ng, chen chou tien, chen long, intanon ratchanok, kento momota, qi shi yu |
| train&test | 10 | anders antonsen, angus ka long ng, axelsen viktor, carolina marin, chen chou tien, chia hao lee, feng li shi, hans-kristian solberg vittinghus |
| val&test | 5 | anders antonsen, angus ka long ng, chen chou tien, kento momota, qi shi yu |

- **Unit: `video_sha256`.** No window from one video can land in two splits; video overlap is **none**.
- **Player independence: `False`.** Players recur across matches — the same elite players appear throughout BWF footage, and all 9 BadmintonDB matches are the *same two players*. These splits measure generalisation to new **matches**, not new **players**, and must not be described otherwise.
- Names are normalised across datasets (`CHOU Tien Chen` = `Chou Tien Chen`) so overlap is not under-counted. An earlier version reported `player_independent: true` because BFMD contributed no players to the check at all — the vacuous case. A test now proves the check can report False.
- The split covers only technically-ready events and is **technical only**: rights block production use of every one.

## 20. Provenance completeness

| | |
|---|---|
| records with ≥1 source | 115672 of 115672 |
| records with video provenance, where a video is held | 65262 of 65262 |
| records carrying a rights reference | 115672 of 115672 |

Chain: dataset → source file and row → source video → sha256 → download metadata → frame → 31-frame window → normalised class → attributes. **No orphans.**

## 21. Rights and provenance status

| rights status | records |
|---|---|
| `LICENSE_BLOCKED` | 64506 |
| `NOT_APPLICABLE_NO_VIDEO` | 50410 |
| `NEEDS_HUMAN_RIGHTS_REVIEW` | 756 |

No held video is rights-cleared. Every one is BWF World Tour broadcast footage with no grant to this project. Acquisition did not change that, and the rights registry now lists every Phase 4 download by sha256 so the annotation queue refuses each one *for the right reason* (`LICENSE_BLOCKED`, not merely "unknown"). `declarations: []` is untouched; participant consent is still `NO`.

## 22. Final production-ready event count

| | |
|---|---|
| technically ready (class + valid window + alignment PASS + identity) | **29589** |
| **production eligible** | **0** |

The gap between those two numbers is entirely rights.

## 23. Blockers

1. **Rights.** No source video is rights-cleared: BWF TV uploads are `LICENSE_BLOCKED`, and the one personal re-upload is `NEEDS_HUMAN_RIGHTS_REVIEW` over the same BWF broadcast. No amount of engineering clears BWF broadcast footage; only a licence from BWF, or first-party footage with participant consent, can.
2. **High Serve has no source.** Not a data-volume problem — no annotation anywhere separates it from Flick Serve.
3. **ShuttleSet22 (50 matches) and S2 have no video.** Their references are absent, and a video is never guessed.
4. **Player independence is not achievable** on this corpus; splits generalise to new matches only.
5. **BFMD doubles alignment is REVIEW** (no box track).

## 24. Next action

For the **engineering** path: measure shuttle trajectories on the technically-ready windows. That is what separates High from Flick Serve, and it fills the `shuttle_speed` attribute that is `UNAVAILABLE` everywhere today.

For the **production** path, nothing above changes the answer the rights work already reached: **record first-party footage with written participant consent**, using `docs/FIRST_PARTY_BADMINTON_VIDEO_CONSENT_TEMPLATE.md`. Everything this phase built — adapters, identity, dedup, alignment tests, windows, split — applies to that footage unchanged the moment it exists.
