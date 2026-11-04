# Hybrid identity: owner-action checklist (consent, footage rights, people)

**For:** the project owner.

Every item below needs your decision. None has been made for you. Each item's status comes from the record that would prove it, so it changes only when that record exists.

To see the current state at any time:

```
python scripts/hybrid_owner_checklist.py      # -> outputs/hybrid_identity_trial/owner_checklist.json
```

## Current state (2026-10-09 15:52)

| # | decision | status | where it is recorded | blocks |
|---|---|---|---|---|
| O1 | approve the trial consent text | **OPEN** | `config/hybrid_identity_owner_decisions.json` (CONSENT_TEXT_APPROVED) | the trial (R07) |
| O2 | decide whether the trial footage may be shown | **OPEN** | `trial.footage_use_confirmed_by` in `config/hybrid_identity.trial.yaml` | the trial and the GT labelling (R07, R11) |
| O3 | register the four-person identity GT team | **OPEN** | `config/reviewer_registry.json` | GT (R11–R13) |
| O4 | freeze the 154-segment queue into the GT store | WAITING (O2, O3) | the GT admin runs it | GT |
| O5 | run the trial with real participants and sign it off | WAITING (O1, O2) | `outputs/hybrid_identity/real_user_trials.json` | R07 |
| O6 | collect consented, source-independent doubles footage | **OPEN** | footage and consent registries, plus `outputs/hybrid_identity/collection/collection_manifest.json` | calibration (R19) and the final test (R13) |
| O7 | approve or amend the proposed performance policy | **OPEN** | `config/hybrid_identity_owner_decisions.json` (PERFORMANCE_POLICY) | R14 and R15 rest on it |
| O8 | (optional) approve an identification provider | not requested | the provider's registry entry | nothing; providers stay off |
| O9 | decide on a production rollout | NOT AVAILABLE | only when all 23 gates pass | — |

## O1: consent text

**What it is:** `config/hybrid_identity_trial_consent_v1.md` is a **draft** written for you to review. It is not legal advice.

**To approve:**

1. Edit it as needed and remove the DRAFT paragraph at the top.
2. If you changed the wording, keep `trial.consent_version` in `config/hybrid_identity.trial.yaml` in step: version it `-v2`, and rename the file to match.
3. Compute the file's sha256 and add a decision to `config/hybrid_identity_owner_decisions.json`:

```json
{"type": "CONSENT_TEXT_APPROVED", "decided_by": "<your name>", "decided_at": "<ISO time>",
 "consent_version": "hybrid-trial-consent-v1", "consent_text_sha256": "<sha256 of the file>"}
```

**The approval binds to the exact text.** Editing the file afterwards voids it. Any consent a participant gave to an earlier text stops counting; the trial software already enforces this.

## O2: may the trial footage be shown?

The trial pictures and the GT queue come from five videos. Your confirmation covers showing them to trial participants **and** to the GT reviewers.

| source (sha256 prefix) | trial items | rights registry | rights declaration | players' consent record |
|---|---|---|---|---|
| f274affa: AKSHAN SHETTY / YONEX SUNRISE ALL INDIA RANKING 2025 compilation | 11 | NEEDS_HUMAN_RIGHTS_REVIEW | none | none |
| ace52375: Ashith & Amrutha, ALL INDIA SENIOR RANKING TOURNAMENT | 5 | NEEDS_HUMAN_RIGHTS_REVIEW | none | none |
| 8a92b8d4 (upload_acde4ff912) | 1 | no record | none | none |
| a7fda09d (WhatsApp video, upload_0e46ae10d1) | 1 | no record | none | none |
| ea675eba (Lin Dan vs Lee Chong Wei highlights) | 1 | no record | none | none |

**The two paths:**

1. **Confirm.** Only after the rights and the depicted players' consent are settled for every source above:
   - record rights in `config/footage_rights_declaration.json` and consent in `config/first_party_recording_consent.json`;
   - then set `trial.footage_use_confirmed_by: "<your name>"`.

   The project's own rule applies here: footage that was downloaded, or that shows tournament players, needs each player's consent. An uploader's permission or public availability is not consent.
2. **Decline**, and have a new trial item set built from footage you recorded with the players' consent (O6). The build script already supports a new, separately named item set: `scripts/hybrid_trial_build.py`.

Until you choose, sessions refuse to start for anyone except labelled test accounts.

## O3: the GT team

You need four different people:

- two annotators (`player_identity_annotation`);
- one adjudicator (`player_identity_adjudication`);
- one admin (`player_identity_gt_admin`), who does not annotate.

Today the registry has one person, with neither scope. A fill-in template is in `outputs/hybrid_identity_trial/reviewer_registry_entries.TEMPLATE.json`. Its status values are placeholders, so an unedited copy authorises nobody. Check with:

```
python scripts/hybrid_gt_team.py check
```

The reviewers' instructions are in `HYBRID_IDENTITY_GT_REVIEW_PROTOCOL.md`.

## O4: freeze the queue (the GT admin)

After O2 and O3: run `python scripts/hybrid_trial_gt_manifest.py freeze`. It freezes exactly the pinned, sandbox-validated queue (sha256 `f2f71821…`), then the admin opens the sessions.

## O5: the trial

After O1 and O2:

1. Recruit participants. Not GT reviewers.
2. Issue each a code with `scripts/hybrid_trial.py add-participant --operator "<name>"`.
3. Let them use `http://<host>:8502/?section=whoami`.
4. Then run `scripts/hybrid_trial.py verify` and `scripts/hybrid_trial_analyze.py`.
5. Sign off, and record `outputs/hybrid_identity/real_user_trials.json`:

```json
{"real_users": <number of real participants>, "analysis_sha256": "<result_sha256 of trial_analysis.json>",
 "signed_off_by": "<your name>", "signed_off_at": "<ISO time>"}
```

Accuracy in that analysis appears only after the GT exists (O3, O4).

## O6: new footage

The plan, with targets fixed before any collection, is in `HYBRID_IDENTITY_DATA_COLLECTION_CHECKLIST.md`. In short:

- **Calibration:** ≥ 30 distinct teammate pairs, ≥ 6 matches, ≥ 4 sources and about 5.5 h of doubles. The binding figure is ≥ 298 label-free anchors.
- **Final test:** separate whole sources.

Check progress with `python scripts/hybrid_collection_intake.py`.

## O7: performance policy

The policy in `config/hybrid_identity.yaml` is still PROPOSED:

- a long video may lose ≤ 1 % FPS;
- a short video may gain ≤ 10 s.

It is unchanged and untouched by this work. Measured today:

- 120 s video: −0.36 % FPS;
- 10 s videos: +1.3 s and +1.0 s.

Approve it as it is, or amend it, with a PERFORMANCE_POLICY decision. An amendment is applied to the config first, then performance is re-measured.

## What will not happen without you

The following will not happen without your recorded decision:

- the consent text being approved;
- footage use being confirmed;
- a rights declaration or consent record being written;
- a reviewer being registered;
- the GT queue being frozen;
- a provider being approved;
- the performance policy being changed;
- production being switched.

Production stays on the legacy identity, and the hybrid layer stays off.
