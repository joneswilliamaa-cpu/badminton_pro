# Clearing a video for coach analysis: owner pack (2026-11-03)

Written for the project owner, who records the evidence.

**Status today: no video is cleared** (`NO_VIDEO_IS_CLEARED_FOR_THIS_USE`, product use). Your answer of 3 Nov is that no signed consent forms exist yet. Until they do, nothing below can be completed honestly, and the gate stays shut.

This pack is ready for the moment they exist. Every `<…>` is a fact only you can supply; nothing here is filled in for you.

## 1. Which videos can be cleared at all

| Group | Videos | Product clearance |
|---|---|---|
| BWF broadcasts (YONEX US Open, KFF Singapore) | 2 | **Never.** Documentary finding LICENSE_BLOCKED. |
| Research datasets (BFMD, FineBadminton, High Serve, …) | 53 | **Never.** Research-only source family. |
| Tournament stream downloads: Ashith & Amrutha (full and trim), Akshan Shetty, `videoplayback (1).mp4` | 4 | Only with a written licence from the event's rights holder, plus every player's consent. All are re-muxed streaming files with no camera-original markers. Not realistic. |
| `21_ Video.mp4` | 1 | A yt-dlp download signature (a matched `.webm`/`.mp4` pair). Not first-party. |
| **WhatsApp 2026-08-31 at 17.07.07** | 1 (3 copies) | **Possible**, with the records below. |
| **WhatsApp 2026-08-25 at 10.04.04** | 1 (2 copies) | **Possible**, with the records below. |
| Dashboard uploads with no original name: `3df0dca4…` (15 MB), `6cf5c762…` (79 MB), `ea675eba…` (6.4 MB) | 3 | Unknown origin. Possible only if you know they are yours. |

The copies, matched by size only (your hash in step 3 confirms whether the bytes are identical):
- **08-31 clip:** `C:\Users\Welcome\Desktop\WhatsApp Video 2026-08-31 at 17.07.07.mp4`, the `(1)` copy beside it, and the upload `outputs\uploads\8a92b8d4b56845d4c996317c43d102ae.mp4`, all 7,065,009 bytes.
- **08-25 clip:** `C:\Users\Welcome\Desktop\WhatsApp Video 2026-08-25 at 10.04.04.mp4` and the upload `outputs\uploads\a7fda09d8f8d02b9a6f1b23f9626a12e.mp4`, both 2,247,657 bytes.

The September survey (`reports/serve_collection_report.md`) recorded the WhatsApp clips as 478×850 portrait video, three files and 40 s in total. The gate has no resolution minimum for coach analysis, but the court and pose models were built for landscape match footage, so expect weak results.

## 2. Before any record: who filmed it, and who is in it

Rights and consent are separate questions, and both must be answered with documents.

**Who pressed record decides the rights basis.** WhatsApp re-compresses a video when it is sent, so a WhatsApp file may be someone else's recording.

| Who filmed it | `rights_basis` | `rights_evidence` |
|---|---|---|
| You, on your own phone | `SELF_RECORDED_OWN_EQUIPMENT` | e.g. "recorded by me on my phone on 2026-08-31 at <venue>" |
| You, at a venue that requires permission to film | `SELF_RECORDED_VENUE_PERMISSION` | the venue's permission |
| Someone else, who gave you written rights | `COMMISSIONED_WITH_WRITTEN_RIGHTS` or `LICENSED_FROM_RIGHTS_HOLDER` | their signed grant |
| Someone else, no written grant | **cannot be cleared** | — |

**Everyone identifiable must consent:** players, partners and anyone else recognisable in frame.
- Use `docs/FIRST_PARTY_BADMINTON_VIDEO_CONSENT_TEMPLATE.md`, translated into the language they read. Its header advises a lawyer's review for your country.
- Each person initials (a) recording, (b) storage, (c) frame extraction and **(i) commercial deployment**, which coach analysis needs.
- If they also initial (f) temporal annotation, (g) training and (h) evaluation, the same clip can later be cleared for evaluation too.
- A minor needs a parent or guardian, named on the form.
- Forms signed now for a recording made earlier are fine: the form records both dates. If anyone declines (i), the clip cannot be cleared for coach analysis.
- Give each signed form a reference (e.g. `CF-2026-11-001`) and keep the forms where you can produce them.

## 3. Hash the exact file

Run this in PowerShell, once per file:

```powershell
(Get-FileHash -Algorithm SHA256 "C:\Users\Welcome\Desktop\WhatsApp Video 2026-08-31 at 17.07.07.mp4").Hash.ToLower()
(Get-FileHash -Algorithm SHA256 "C:\Users\Welcome\Desktop\WhatsApp Video 2026-08-25 at 10.04.04.mp4").Hash.ToLower()
```

If the first 32 characters equal the upload's file name (`8a92b8d4b56845d4c996317c43d102ae`, `a7fda09d8f8d02b9a6f1b23f9626a12e`), the upload holds the same bytes, and one set of records covers both. A trimmed or re-saved copy is a different video.

## 4. Consent declaration (one entry per recording session)

The two clips were filmed on different days, so they are two sessions. Whoever ran the session and holds the forms adds each entry to the `declarations` list in `config/first_party_recording_consent.json`. Change nothing else in the file.

```json
{"session_id": "<e.g. fp_2026_08_31_wa_1707>", "recording_owner": "<who filmed it>",
 "recording_location": "<venue, city, country>", "recording_date": "2026-08-31",
 "participants": [{"participant": "<full name>", "consent_document_reference": "<CF-…>"},
                  {"participant": "<full name>", "consent_document_reference": "<CF-…>"}],
 "video_rights_owner": "<who holds copyright>", "commercial_ml_training": <true|false>,
 "commercial_model_deployment": true, "temporal_annotation": <true|false>,
 "third_party_processing": false, "participant_consent": true,
 "consent_document_reference": "<where the signed forms are kept>",
 "restrictions": "<any limits, or \"none\">", "declaration_status": "COMPLETE"}
```

- `participant_consent: true` and `COMPLETE` only when every identifiable person has a signed form.
- Answer each permission with what the forms actually say.

## 5. Rights declaration (one entry per video)

Add each entry to `declarations` in `config/footage_rights_declaration.json`; leave the other fields alone (the gate reads only `declarations`).

```json
{"video_path": "C:\\Users\\Welcome\\Desktop\\WhatsApp Video 2026-08-31 at 17.07.07.mp4",
 "video_sha256": "<the 64-character hash from step 3>",
 "declared_by": "<your full name>", "declared_at": "<now, e.g. 2026-11-10T18:30:00+05:30>",
 "rights_basis": "<from the table in step 2>", "rights_evidence": "<what makes it true>",
 "commercial_training_permitted": <true|false|"UNKNOWN">, "deployment_permitted": true,
 "derived_clip_redistribution_permitted": false, "third_party_upload_permitted": false,
 "player_consent_obtained": true, "player_consent_evidence": "<session_id and form references>"}
```

## 6. Candidate entry

Create `config/coach_video_candidates.json` with one row per video:

```json
{"candidates": [
  {"content_sha256": "<hash of the 08-31 clip>", "session_id": "<its session_id>",
   "near_duplicate_check": {"method": "<the check you actually made>", "result": "NONE_FOUND"}},
  {"content_sha256": "<hash of the 08-25 clip>", "session_id": "<its session_id>",
   "near_duplicate_check": {"method": "<…>", "result": "NONE_FOUND"}}]}
```

The gate checks that a near-duplicate check is recorded, not how good it was. Write down the check you really made, for example that no other copy of the session exists in the project besides the copies listed in section 1.

## 7. Rights reviewer (you)

You chose to review yourself. The gate permits it: your registry entry (Jones William) is complete and active, and a grant authorised as `PROJECT_OWNER` is not a self-grant. A second person would make the review stronger.

```powershell
python -X utf8 scripts/stroke_annotation_governance.py grant --reviewer joneswilliam1011@gmail.com --permission DATASET_RIGHTS_REVIEW --authorised-by PROJECT_OWNER --reference "<where this authorisation is written down>" --confirm
```

## 8. Check, then decide

```powershell
python -X utf8 scripts/video_clearance.py --sha256 <HASH> --use product
```

- It lists every check still failing and which record settles it. Fix each until only `rights_review` remains.
- It also prints "current rights declaration (for --declaration-sha256)". Copy that value.

With the signed forms and the rights evidence in front of you, record the decision:

```powershell
python -X utf8 scripts/stroke_annotation_governance.py rights-decision --sha256 <HASH> --decision RIGHTS_CLEARED --reviewer joneswilliam1011@gmail.com --evidence "<where the forms and rights evidence are held>" --uses product --declaration-sha256 <DIGEST> --confirm
```

If you edit the rights declaration afterwards, the decision becomes STALE and no longer counts.

## 9. Confirm, then ask

- Run `video_clearance.py --sha256 <HASH> --use product` again: exit 0 means "the records clear it".
- Tell me. I will confirm three things, reading the video's bytes only because the records now clear it:
  - the rights check returns `CLEARED` for that file;
  - the Start an analysis box opens;
  - the post-upload check accepts it.
- The box opens on the running coach dashboard (8502) as soon as the records clear one video. 8502 shows the new step-by-step guide only after a restart.
- **I will not analyse the video until you ask me to.**

**What adding real records changes in the tests (expected, not regressions).** Some tests pin today's empty records and will fail once real ones exist:
- `tests/test_footage_rights_gate.py` ("declarations is empty", "declaration_count is 0");
- `tests/test_video_eligibility.py` tests 09, 15 and 16 (the owner list exists; one video is cleared; the live panel is open);
- `tests/test_video_eligibility_routes.py` (the live status is no longer BLOCKED).

They will need updating to the new state after your records are checked, not before.

**Clearing for coach analysis does not clear evaluation.** The evaluation dashboard (8538) asks about `evaluation` use: eight records, two annotators, an adjudicator and an approved annotation contract (`video_clearance.py --steps --use evaluation`).
