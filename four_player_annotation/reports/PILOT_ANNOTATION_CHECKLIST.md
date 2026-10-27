# Pilot annotation checklist: 100–200 doubles stroke events

**Version:** 1 (2026-10-15).

**Status: CANNOT START.** Not one video is cleared for annotation today. Every precondition in section 1 is unmet: see `OWNER_DECISIONS_REQUIRED.md`, sections A1–A7.

**What the pilot is for.** It tests the workflow and measures effort and disagreement. **Its records are not training data:**

- the taxonomy is a draft;
- no doubles labelling policy is approved;
- the app marks every record training-ineligible and refuses a training-ready export.

## 1. Before the first event (all must hold; tick with evidence)

- [ ] **Footage chosen by the owner.** List each pilot video's sha256. Count events, not minutes, and stop at 200. Prefer two or more matches or sessions.
- [ ] **A1 rights declaration** for each video's exact bytes.
- [ ] **A2 consent declaration** for each session, covering all four players.
- [ ] **A3 rights decision:** `RIGHTS_CLEARED`, permitted uses include `annotation` and `storage`, recorded by a `DATASET_RIGHTS_REVIEW` holder.
- [ ] **No `LICENSE_BLOCKED` finding** for any pilot video in `config/stroke_video_rights_registry.json`.
- [ ] **A4 people:** annotator 1 (`PASS_1`), annotator 2 (`PASS_2`) and a different adjudicator (`ADJUDICATE`), each registered and granted by the owner.
- [ ] **A5 annotation contract** approved for this use.
- [ ] **A6 owner candidate list** written, one entry per video.
- [ ] **A7 slot convention** written into the pilot protocol, with an example frame per match.
- [ ] **Gate check per video.** It must print `PASS []`:

  ```powershell
  .venv313\Scripts\python.exe -X utf8 -c "from four_player_annotation import rights as R, settings as S; c=S.load(); g=R.RightsGate(None, c['owner_candidates_path'], c['uploads_dir']); p=r'<video path>'; v=g.check(R.fingerprint(p), p); print(v['verdict'], v['reasons'])"
  ```

- [ ] **App tests pass** on the pilot machine: `.venv313\Scripts\python.exe -X utf8 four_player_annotation/tests/test_four_player_annotation.py` prints 18 passed, 0 failed.
- [ ] **Taxonomy decision (B1) made, or the pilot recorded as workflow-only.** Draft `serve` labels cannot be mapped to high, flick or low serve later.

## 2. Setting up each video

1. Launch the app: `.venv313\Scripts\streamlit.exe run four_player_annotation/app.py --server.port 8535`.
2. Choose **Project data**, type your reviewer id, select the video, and press **Check rights**. It must say PASS. Keep the native player switched off while stepping frames.
3. Turn **Show AI outputs OFF** (blind). Labels made with AI visible are marked ineligible. Whether AI contact candidates may be used at all is owner decision B4.
4. **Slot map:** following the A7 convention, record which tracker id is which slot, over which frames. This is display only; it never fills in a hitter.
5. **Teams:** choose the two slots that form team T1.

## 3. For every event (annotator)

1. Step frame by frame (±1) to the frame where racket meets shuttle. Press **Create event at frame N**, using the rally number for the current rally.
2. If the exact contact frame is uncertain, tick **record a frame interval** and give the first and last plausible frame.
3. **Hitter:** A–D by the convention. Choose **UNKNOWN** if it cannot be told. Never guess from tracker ids or from who is nearest.
4. **Stroke:** pick a label, or **UNKNOWN** if it cannot be told. Never infer it from where the shuttle went or who won the rally.
5. Set visibility and quality, and add notes for anything unusual.
6. Check what the form shows, then tick both confirmations and press **Save and submit for review**. The values on screen are saved and submitted together. To save without submitting, press **Save changes**.
7. Anything still UNRESOLVED cannot be submitted; flag it for review instead. No stroke label is pre-selected, so choose one or set the stroke to UNKNOWN.

## 4. Review (adjudicator, a different person)

- Review every submitted event: approve, return (notes required) or reject (notes required).
- A reviewer never reviews an event they annotated or confirmed; the app refuses.
- Returned events go back to the annotator. A rejection on review is final; create a new event if needed.

## 5. After each session

- [ ] The **History** tab says "Audit history chain: intact".
- [ ] **Export**, then check the export with `export.load`. It must report `problems == []`:

  ```powershell
  .venv313\Scripts\python.exe -X utf8 -c "from four_player_annotation import export as EX; print(EX.load(r'<export folder>')['problems'])"
  ```

- [ ] Copy `four_player_annotation/data/annotations.sqlite` and the export folder to the owner's backup location. Both are git-ignored and hold data about real people.

## 6. What to report from the pilot

Report counts read from the export and the audit history. **No accuracy or quality metric is defined; the owner sets one (decision C1).**

- Events by status: DRAFT, PENDING, VERIFIED, REJECTED.
- Events by hitter slot, plus UNKNOWN.
- Events by stroke label, plus UNKNOWN.
- Contact intervals used.
- Returned and rejected counts, with reasons.
- Annotator time per event: the gap between the CREATE and SUBMIT entries in the audit history.
- Problems met in the app, with frame numbers.

## 7. Stop the pilot immediately if

- the rights gate refuses a pilot video, for example because a decision was revoked (the app then refuses every action);
- the History tab shows the audit chain is not intact;
- the app shows an error you cannot explain;
- anyone proposes using pilot records as training data before decisions B1–B6 are made.
