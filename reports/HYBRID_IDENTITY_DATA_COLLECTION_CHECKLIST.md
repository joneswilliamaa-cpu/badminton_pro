# Hybrid identity: data-collection checklist (consented doubles footage)

**For:** the project owner and whoever records and declares the new footage.

**Status:** nothing has been collected. `python scripts/hybrid_collection_intake.py` reports `NOT_STARTED`:

- 0 of 30 teammate pairs;
- 0 of about 5.5 h;
- 0 rights declarations and 0 consent sessions on record.

**The automatic crossing resolver stays disabled** (`crossing_resolution.enabled: false`) until its pre-registered calibration rule passes on this footage. Nothing in this checklist changes that rule.

## Why new footage is needed

**No independent final test exists.** Every clip the identity work has used is listed in the lineage manifest (`python scripts/hybrid_identity_lineage.py`, `outputs/hybrid_identity/lineage/`). The declared final test shares its source video with the development clips.

**Calibration cannot run either.** It found 13 of the ≥ 298 label-free anchors it needs (`HYBRID_IDENTITY_DOUBLES_CALIBRATION.md`).

## Targets, fixed before collection

**Calibration sources (CALIBRATION):**

| target | value | checked by |
|---|---|---|
| distinct teammate pairs (two specific people) | ≥ 30 | intake |
| same-kit pairs (teammates in identical shirts) | ≥ 10 | intake |
| matches / independent sources | ≥ 6 / ≥ 4 | intake |
| camera set-ups / lighting conditions | ≥ 2 / ≥ 2 | intake |
| formats | men's, women's and mixed doubles | intake |
| footage | about 5.5 h (indicative) | intake |
| **label-free anchors** (the binding figure) | **≥ 298 in total, ≥ 149 per calibration side** | `scripts/hybrid_crossing_calibration.py` after perception |

**Final-test sources (FINAL_TEST):**

- whole sources never used for calibration or development;
- **≥ 300** same-team crossing events and **≥ 30** human-verified swaps;
- counted after perception and human ground truth.

## Checklist per recording session

**Before recording:**

- [ ] Each player, and every other identifiable person, signs a consent document covering:
  - annotation (frame extraction);
  - ML training;
  - model deployment;
  - any third-party processing.
- [ ] A parent or guardian signs for a minor.
- [ ] The venue permits filming.
- [ ] Teams are noted, including whether the two teammates wear identical shirts. Same-kit pairs are the hard case and are needed.

**Recording** (practical guidance, not a scored requirement):

- [ ] The whole court is in view, with both halves visible.
- [ ] Players' full bodies are visible, including legs and shoes. The identity channels use shorts, shins, shoes, size and torso.
- [ ] Use a steady camera, record whole matches rather than highlights, and avoid cutting between cameras.
- [ ] Use at least two camera set-ups across the collection, for example elevated end and side.

**After recording, and before anyone analyses the footage:**

- [ ] **Rights.** Add an entry to `config/footage_rights_declaration.json`:
  - the video's sha256 and an accepted `rights_basis` (for example SELF_RECORDED_OWN_EQUIPMENT);
  - `commercial_training_permitted`, `deployment_permitted` and `player_consent_obtained` all true.
- [ ] **Consent.** Add a COMPLETE session to `config/first_party_recording_consent.json`. Every person is listed with their own consent document reference.
- [ ] **Split.** Assign each **whole source** to CALIBRATION or FINAL_TEST, with your name and the time, in `outputs/hybrid_identity/collection/collection_manifest.json` (template: `COLLECTION_MANIFEST.template.json`).

  The split is decided before anyone looks at the footage, and a source is never split across the two.
- [ ] **Intake.** Run `python scripts/hybrid_collection_intake.py`. Each source must be ELIGIBLE. It checks:
  - the bytes against the declared sha256;
  - independence from every clip already used;
  - no duplicates;
  - the rights gate;
  - consent for every player;
  - a whole-source split assigned before analysis.

Only these people write entries in the registries. The coding agent never does.

## After intake

1. Run perception on the eligible sources.
2. Re-run the lineage manifest. It must list the new sources as independent.
3. **Calibration sources:** run `python scripts/hybrid_crossing_calibration.py`. The pre-registered rule decides, unchanged. Evidence resolution is enabled only if every condition passes, and only by the owner.
4. **Final-test sources:** build a GT queue (as for the trial clips) and label it with the four-person process (`HYBRID_IDENTITY_GT_REVIEW_PROTOCOL.md`). Then score the frozen release candidate once.
5. Re-run the 23 release gates.
