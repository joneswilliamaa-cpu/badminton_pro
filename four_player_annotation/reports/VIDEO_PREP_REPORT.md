# Human-in-the-loop video preparation

**Version:** 1 (2026-10-21). **Scope:** playback, scrubbing, frame stepping, timestamps and candidate contact moments in the four-player annotation app, all for a person to inspect. The hitter, the stroke, any uncertainty and its reason, and every save and review stay with the person.

- No taxonomy was approved, no footage cleared, nothing trained or loaded, no flag changed.
- No rights, consent, permission or approval record was created or changed.
- `TRAINING_BLOCKED`, `INTEGRATED_DISABLED` and `LEGACY_ALL_OFF` are unchanged.
- **The workflow has not been validated on real footage.** No real video is cleared, so everything was exercised on the synthetic demo only. Its exports stay practice-only and training-ineligible.

## 1. Inspection before editing: no blocker found

| inspected | finding |
|---|---|
| rights gate (`rights.py`, reusing `data_readiness.validate_candidate` + `governance.effective`) | the gate runs on the file's sha256 **before** any frame is decoded; a refusal returns before the video is opened. Nothing in this round needs to touch it |
| demo authorisation (`demo.py`, `DemoGate`) | clears only the demo asset's sha256; demo mode offers no other file. Reused unchanged for every test |
| record schema (`four_player_stroke_annotation/2`) | already has `source_refs` (with `verified`), hitter and stroke `UNRESOLVED` defaults, and separate hitter and stroke uncertainty with reasons. **No schema change was needed** |
| annotation service (`annotation.py`) | `import_ai_candidates` already creates DRAFTs with hitter and stroke `UNRESOLVED`, records the source with `verified: false`, skips re-imports and writes `CREATE_FROM_AI_CANDIDATE` to the audit chain. Submission already refuses `HITTER_UNRESOLVED`, `STROKE_UNRESOLVED`, an UNKNOWN without a reason, and a missing confirmation. **Reused unchanged** |
| tests | 32 tests and 105 mutants passing before the change |
| Git state | the whole app folder is untracked; the four files edited here were backed up byte-for-byte first |
| protected-file manifest | 59 files (including `config/stroke_taxonomy.production.json`); none is in the app folder, and none was touched |
| rollback convention | `outputs/stroke_classification/rollback/<name>/before/` + `SNAPSHOT.json` (used again, §7) |

Every requirement fits inside the existing safeguards, so nothing had to be bypassed and the work went ahead.

## 2. Who does what

| the software (proposes, shows) | the person (decides, records) |
|---|---|
| opens a video only after the rights gate passes it | chooses the hitter slot, or records UNKNOWN with a reason |
| plays, pauses, scrubs and steps frames, and shows each frame's time | chooses the stroke label from the seven DRAFT candidates, or records UNKNOWN with a reason |
| lists candidate contact moments, marked `UNCONFIRMED` | marks uncertainty and its reason, separately for hitter and stroke |
| shows the frames before and after a candidate, captioned with frame and time | decides whether a candidate becomes an event (one button), and on which frame |
| | saves, confirms and submits; a different person reviews |

**What the software never does.** It never creates an event by itself. It never fills a hitter, a player, a slot or a stroke from a candidate. It never confirms or verifies anything.

A candidate row carries only `frame`, `source`, `source_ref` and `interval`, plus its time and status. Tests 33 and 35 check that exact key set.

## 3. What changed (all inside `four_player_annotation/`)

| file | change |
|---|---|
| `navigation.py` (new) | pure helpers: `fmt_time`, `neighbours` (clamped, always includes the moment), `play_frames`, `shuttle_turn_candidates` (the heuristic), `candidate_rows` (statuses), `step_candidate`, `timeline_image` |
| `app.py` | Annotate tab: timeline strip + scrub slider; Play / Pause with length and speed (Pause, the step buttons and the candidate jumps continue from the frame a playback reached); `m:ss.mmm` timestamps; the **Candidate contact moments - UNCONFIRMED** panel (previous / next / choose, before-and-after frames, slow play-around, one human-initiated *Create a draft event from this candidate* button); heuristic switch, off by default; no candidates in blind mode |
| `tests/test_four_player_annotation.py` | tests 33–36 |
| `tests/mutation_check.py` | 21 new mutants (126 in all) |
| `README.md` | §4.3 navigation, §4.3a candidates, §4.5, tests, limitations |

**Unchanged:**
- `rights.py`, `demo.py`, `schema.py`, `annotation.py`, `store.py`, `export.py`, `blind.py`, `guidance.py`, `summary.py`, `taxonomy.py`;
- the draft taxonomy (seven labels, still DRAFT; push/rush still unresolved) and the production taxonomy;
- every rights, consent, permission and approval record.

## 4. Requirements and their evidence

| requirement | how | test |
|---|---|---|
| playback controls, scrubbing, frame stepping, visible timestamps | Play / Pause, timeline slider, ±1 / ±N, frame box; time of every shown frame | 33, 35 |
| candidates proposed but clearly unconfirmed | panel heading and every row `UNCONFIRMED` until a person acts; demo candidates labelled synthetic examples, not ground truth | 33, 35 |
| inspect frames before and after each candidate | 3, 6 or 9 frames each side, every 1st to 3rd frame, captioned; slow play-around | 33, 35 |
| the person selects hitter and stroke, or UNKNOWN with a reason | an event from a candidate starts `UNRESOLVED` / `UNRESOLVED`; submit refused until chosen, reasons required, confirmation required | 34, 35 |
| history and timestamps preserved | audit chain: `CREATE_FROM_AI_CANDIDATE` … `SUBMIT`, each with its time | 34, 35 |
| no silent labels, no hitter inferred from the detector | viewing creates nothing; only the button creates, and it names no hitter or stroke | 34, 35 |
| refuse blocked real videos before decoding | refused video: no `Video` object opened, no image, no player, timeline, controls or candidates, no store | 36 (and 17, 20) |
| seven labels stay draft candidates; push/rush unresolved | taxonomy and guidance untouched; tests 21–23 still pass | 21–23 |

## 5. Candidate sources and how far to trust them

| source | what it is | trust |
|---|---|---|
| `AI_CONTACT_EVENT` | contact events already in the stored AI outputs; read-only, no model run | as good as the stored pipeline output; never verified here |
| `SHUTTLE_DIRECTION_CHANGE_HEURISTIC` | a reversal of the stored shuttle centre's direction between near-contiguous detections, both moves ≥ 2 px/frame, proposals < 8 frames apart merged | **UNVALIDATED.** On the demo it proposes frames 13, 26, 40, 53, 67, 80 and 94, and **none** of the 3 synthetic contacts (20, 47, 74). The demo's shuttle path is drawn, not hit, so this says nothing about real footage either way. Off by default |

## 6. Tests and checks

| check | result |
|---|---|
| `python -X utf8 four_player_annotation/tests/test_four_player_annotation.py` | **36 passed, 0 failed, 0 skipped** (32 before; tests 33-36 added) |
| `python -X utf8 -m pytest -q -p no:cacheprovider four_player_annotation/tests/test_four_player_annotation.py` | **36 passed in 33.42 s** |
| `python -X utf8 four_player_annotation/tests/mutation_check.py` | **126 of 126 mutants detected**; the unmodified copy passed 36 of 36; nothing left behind. The 21 new mutants cover: candidate status, the candidate row fields, rejected events, clamping, the moment always shown, previous-candidate order, the heuristic's speed floor, gaps and merging, auto-import on inspection, the annotator check on creation, the heuristic default, blind mode, choose-goes-to, timeline scrub and sync, playback position, Pause, steps and candidate jumps after a playback, and the stale position. (A first run, before the live fix below, detected 124 of 124.) |
| live launch and browser check (port 8535, redirected config and demo folder, Playwright) | health 200, bound to 127.0.0.1. Demo gate PASS; timeline and candidate panel shown. Play 5 s at 0.25x, then Pause, stopped on frame 26 and did not resume. **Defect found:** +1 pressed during a playback at frame 52 landed on 27. **Fixed and re-checked:** +1 landed on 27, from the 26 reached; Next candidate during a playback past 46 went to 74. The before/after strip showed f68 to f80, each with its time. Create from a candidate gave a DRAFT with hitter and stroke UNRESOLVED. 0 console errors (only Streamlit theme-colour warnings). No real store created; server stopped, port freed; the browser tool's files moved out of the repository |
| record hashes (27: rights, consent, permission, approval logs, taxonomies, checkpoints, flag configs, owner documents) | **none changed** |
| protected files (`compare video_prep_before video_prep_after`) | **59 compared, 0 changed**; live fingerprint identical; HEAD unchanged (`bb4363a`) |
| baseline (`before_` vs `after_video_prep_20261021`) | 13 sections identical; `LEGACY_ALL_OFF`, 0 rollout flags on, stroke classification `enabled: false`; audit anchors OK, anchor folder absent |
| release / training | `INTEGRATED_DISABLED`; `TRAINING_BLOCKED`, `training_started: false` (readiness `--check` exit 3) |
| rights gates | demo and real verdicts identical; demo world unchanged |
| git status (all files) | new: `four_player_annotation/navigation.py`; this report and the rollback snapshot were written after the check. The edited files were already untracked |
| full regression | **not run**: every change is inside `four_player_annotation/`; no shared module (`src/`, `scripts/`, `config/`) was changed; no regression module imports the app (test 15) |

## 7. Limitations

- **Not validated on real footage.** No real video is cleared, so frame-step, inspection and playback speed on a match video are unmeasured.
- **Playback is approximate.** Frames are decoded and drawn one at a time. The chosen speed is a target, and the browser may draw more slowly.
- **A click during a playback.** Such a click reaches a run in which the browser still holds the frame from before the playback.
  - **Found in the live browser check:** +1 pressed while frame 52 was showing landed on frame 27.
  - **Fixed:** Pause, the step buttons and Previous / Next candidate now continue from the frame reached. This is pinned by test 35 and three mutants, and was re-checked live.
  - **Still the case:** a control drawn before the playback keeps its label and frame from then. For example, *Create event at frame N* still names, and uses, the pre-playback frame N. Nothing is created on a frame other than the one its label names.
- **The heuristic is unvalidated** (§5) and is off by default.
- **No authentication** (unchanged): a typed reviewer id is a claim; the permission ledger decides what that id may do.

## 8. Rollback

Copy the four byte-exact backups in `outputs/stroke_classification/rollback/video_prep_20261021/before/` over their files. Each sha256 is recorded in that folder's `SNAPSHOT.json`. Then delete `four_player_annotation/navigation.py` and this report.

No store format changed, so stores written with this version open in the previous one.
