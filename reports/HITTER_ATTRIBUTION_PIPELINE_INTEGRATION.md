# Hitter evidence in the real result path

For engineers and the project owner. Date: 2026-11-15. Task BADMINTON-PRODUCTION-READINESS-003,
phase B2 (defect O1). Follows `HITTER_ATTRIBUTION_REMEDIATION.md`. Evidence label:
**SYNTHETIC_ONLY**. Hitter accuracy on real play is NOT_EVALUATED_NO_ELIGIBLE_DATA.

## 1. Outcome

| Question | Answer |
| --- | --- |
| Is the attribution logic connected to the real path? | **Yes.** Every contact every page sees now carries a hitter state |
| Was a hash-pinned file edited? | **No.** No re-freeze is needed for this |
| Is a hitter forced when a contact was missed? | No. That contact is `HITTER_UNKNOWN` unless a position cue supports it |
| Do all consumers act on the state? | **Not all.** The canonical rally set, the Contact & Stroke page, the page's JSON export and the Coach context do. Per-player stroke counts, the PDF report and older tables still read the decoder's own answer (section 5) |
| Status: HITTER_ATTRIBUTION_WIRED | **PARTIAL** |

## 2. The path, as it runs

```
person detection, tracking, court mapping, shuttle trajectory      (pipeline; stored frames)
        |
contact_stroke_service.analyse()        hash-pinned: contact candidates, side decoder,
        |                               stroke events, rally block
contact_identity_service.apply()        existing: re-keys contacts to persistent players
        |
hitter_evidence_service.apply()         NEW: a hitter state on every contact
        |                               (uses doubles slot certainty where there is one)
canonical_rally_service.publish()       rally records with hitter_refs
        |
every page, the reports, the Coach      through views/contact_stroke.result_for(ctx)
```

The call is in one place: `views/contact_stroke.result_for`, the public accessor every page
and the Coach use to reach the result. The page's internal `_result` is left returning exactly
the legacy result, because three existing tests freeze that output (section 8). A test checks
that `_result` is called only from `result_for`, that the page itself renders from
`result_for`, and that no other page reaches around it. The existing tested module
`src/contact/side_evidence.py` does the classification; it was not duplicated.

**Stored or computed?** The contact/stroke result is computed when a page first asks for it
and cached; it was never stored with the analysis. The hitter states are part of that cached
result. They are not written to `outputs/analysis/`.

## 3. States

| State | When | Names a hitter? |
| --- | --- | --- |
| `CONFIRMED` | the court-position cue and the sequence decoder agree | yes |
| `INFERRED` | only the sequence decoder answered, no contact was probably missed before it, and its confidence is at least 0.60 | yes, marked as an inference |
| `UNCERTAIN` | the two cues disagree; or the decoder's confidence is low; or (doubles) the hitter's slot identity is in doubt at that frame. Both candidates are kept | no |
| `HITTER_UNKNOWN` | no side was published; the frame number is invalid; no player track at the contact; or the only cue is the sequence prior after a probable missed contact | no |

Added to every contact, and to the matching stroke event, match event and rally step:
`hitter_state`, `hitter_player_id` (only for the first two states), `hitter_candidates`,
`hitter_basis`, `hitter_reason`, `decoder_player_id`, `missed_contact_before`.

The result also carries `hitter_attribution`: the counts by state, and each probable missed
contact as an inferred gap **with no hitter**.

Rules kept: a contact is never given the previous hitter; an inferred contact never has a
hitter; a predicted state is never promoted; nothing is upgraded.

## 4. On the generated singles analysis (20 detected contacts)

| State | Contacts |
| --- | --- |
| CONFIRMED | 14 |
| INFERRED | 2 |
| UNCERTAIN | 4 (position and sequence disagree) |
| HITTER_UNKNOWN | 0 |
| Probable missed contacts (no hitter) | 7 |

This is the layer working on generated play. It is not an accuracy figure. The accuracy
measured last round on 90 synthetic rallies (after a missed contact: 0.695 to 0.936 on the 71%
of hits it commits to) is unchanged and is in `evaluation/results/side_evidence.json`.

## 5. Who consumes the state

| Consumer | Uses the state? |
| --- | --- |
| Canonical rally records (`hitter_refs`) | **yes**: a player is named only for CONFIRMED and INFERRED |
| Contact & Stroke page | **yes**: a "Hitter evidence" section (counts, one sentence, a row per contact, the inferred gaps) and a column in the event table |
| Contact & Stroke JSON download | **yes**: a `hitter_evidence` block |
| Coach canonical context (`canonical_context.build`) | **yes**: each contact has its state, and a canonical player only where committed |
| Coach rally details (`canonical_rally_service.details`) | **yes**: carried per contact |
| Per-player stroke counts and tables elsewhere on the Contact & Stroke page | **no**: built by the pinned service from `player_id`, the decoder's answer |
| CSV download | **no**: columns fixed by the pinned service |
| PDF and Markdown report (`event_report_service.py`, `match_report_service.py`) | **no**: your files; they copy `player_id` |
| Coach "which player hit more ..." answers | **no**: counts by court half from the decoder's answer. The registry states this limit on the family |

So the same contact can be "Not attributed" in the Hitter evidence section and carry a player
in an older table on the same page. The page says so in the section's caption.

### Owner decision

`player_id` was **not** changed. Blanking it for UNCERTAIN and HITTER_UNKNOWN contacts would
make every consumer consistent at once, and would also change per-player counts that existing
tests and the pinned service's own outputs rely on. On the generated analysis it would remove
the hitter from 4 of 20 contacts. That is a product decision for you, on evidence that is
synthetic only. If you want it: one line in `hitter_evidence_service.apply`, plus the report
service patch below.

Proposed, not applied (`OWNER_PATCH_REQUIRED.md`): `event_report_service.build` copies
`hitter_state` and uses `hitter_player_id` for its per-player table.

## 6. Tests

`tests/test_hitter_pipeline_integration.py`, 20 tests, passing.

| Required case | Test |
| --- | --- |
| Contact detected | 01 |
| Contact missed | 02, 03 |
| Delayed contact | 04 |
| Occluded shuttle | 05 |
| Player crossing (cues disagree) | 06 |
| Doubles overlap | 10 |
| Missing player track | 07 |
| Low-confidence court mapping | 08 |
| Invalid timestamps | 09 |
| Never upgraded, never invented | 11 |
| Reaches stroke events, match events and rally steps | 12 |
| Input not modified; idempotent | 13 |
| No contact is NOT_EVALUATED, not zero hitters | 14 |
| The sentence states exactly the counted states | 15 |
| **The accessor every page uses returns contacts with a state; there is no second route** | 16 |
| The pinned decoder files still match their pinned hashes | 17 |
| The canonical rally set carries the same states | 18 |
| The real Contact & Stroke page shows them | 19 |
| The page's JSON export carries them | 20 |

Tests 16 to 19 run the real service chain on the generated analysis and render the real
dashboard. Tests 01 to 15 use hand-built results in the service's shape.

## 7. Limits

- All evidence is synthetic. No hitter accuracy on real play exists.
- The 0.60 confidence threshold and the missed-contact gap (55 frames at 30 fps) are declared
  from the decoder's own published table, not tuned.
- The decoder's confidence is not calibrated.
- In doubles a court half is not a person. The layer downgrades a named hitter only when the
  reference names one of the four players; a half-level reference is left as it is.
- If the layer raises, the result says `NOT_EVALUATED` with the error type and no state is
  shown. It never falls back to a guess.

## 8. A regression this integration caused, and its fix

The first full regression of this round (`readiness003_RUN_20261115T171220`) failed with three
new failures:

| Module | Test |
| --- | --- |
| `tests/test_dashboard_flagged_integration.py` | 02 legacy outputs identical on the three stored analyses; 05 malformed configuration fails safe to legacy |
| `tests/test_stroke_classification_hardening.py` | 10 legacy is unchanged and the experimental block is isolated |

Cause: the layer was first applied inside `_result`, and those tests require `_result` on the
legacy route to be identical to the frozen legacy reference. Adding fields there broke that
guarantee.

Fix: the layer moved up one level to `result_for`. `_result` is byte-for-byte what it returned
before this round, the three tests pass unchanged, and pages still cannot obtain a result
without the hitter states. No test was edited.
