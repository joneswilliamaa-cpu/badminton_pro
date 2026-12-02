# Round 004: hitter attribution in every downstream figure

For the project owner and the engineers who maintain the analytics. Date: 2026-11-18.
Task BADMINTON-PRODUCTION-READINESS-004, workstream C. Follows
`HITTER_ATTRIBUTION_PIPELINE_INTEGRATION.md` (round 003, where every contact got a state).

## 1. Outcome

| Question | Answer |
| --- | --- |
| Status | **PARTIAL**: integrated into every consumer listed in the brief. Real-world accuracy **NOT_EVALUATED_NO_ELIGIBLE_DATA** |
| One rule for every consumer? | Yes: `streamlit_app/services/contact_attribution_service.py` |
| Was the legacy `player_id` changed? | No (C3: owner decision). It keeps the side decoder's answer; each canonical record states that meaning |
| Hash-pinned file edited? | No. The pinned contact service's own per-player table is unchanged; the split is shown beside it |

## 2. The rule

| State | Counted for a player? |
| --- | --- |
| CONFIRMED | yes, in the confirmed column |
| INFERRED | yes, in a **separate** inferred column; never added to confirmed |
| UNCERTAIN | no: kept as an event, counted as "not attributed" |
| HITTER_UNKNOWN | no: kept as an event, counted as "not attributed" |
| no state (legacy result) | `NOT_EVALUATED`: nothing is split, nothing becomes zero |

## 3. Canonical contact record (C1), schema `canonical_contact/1`

| Field | Value |
| --- | --- |
| `contact_id` | `<analysis id>:c<frame, 7 digits>` |
| `frame`, `timestamp_seconds`, `clock` | from the contact detector |
| `rally_id` | from the match event at the same frame |
| `player_id` | the committed hitter, **only** for CONFIRMED / INFERRED, otherwise None |
| `attribution_status` | the state |
| `attribution_evidence` | basis, candidates, probable missed contact before, geometric side, decoded side |
| `attribution_confidence` | None. `attribution_confidence_calibrated: false`: no calibrated confidence exists, none is invented |
| `source_method` | "court-position cue and sequence decoder agree" / "sequence decoder only" / "no hitter committed" |
| `uncertainty_reason` | the layer's reason when not CONFIRMED |
| `legacy_player_id` + `legacy_player_id_meaning` | the decoder's answer, labelled "not hitter attribution" |
| `schema_version` | `canonical_contact/1` |

## 4. Where it is now used (C2)

| Consumer | File | What changed |
| --- | --- | --- |
| Per-player stroke counts | `views/contact_stroke.py` | "By hitter evidence" table under the per-side cards |
| PDF / Markdown match report | `services/event_report_service.py` (your file, proposal N1) | new "Hitter attribution" section (state counts, per-player confirmed / inferred, canonical records); the old per-player contact table is labelled "side decoder assignment, not hitter attribution" |
| Dashboard player analytics | `views/performance.py` | the same split beside the per-side totals |
| Rally summaries | `views/rallies.py` | each contact line states its hitter evidence; a player is named only for confirmed or inferred |
| AI Coach | `services/ai_coach/event_facts.py` | per-player answers add "Hitter evidence: ..." facts with the split, so an uncertain contact is not presented as the player's shot |
| Exported analytics JSON | `views/contact_stroke.py` export | `canonical_contacts` and `per_player_by_hitter_state` |

Not changed: `match_report_service.py` (your file) still counts per decoder side. It is
listed as an owner proposal (`ROUND004_OWNER_ACTION_REQUIRED.md`).

## 5. Tests (C4)

`tests/test_contact_attribution.py`, 19 tests, the real hitter layer then the split:

| Case | Test |
| --- | --- |
| correct confirmed attribution | 01 |
| incorrect attribution (cues disagree) | 02 |
| missing player | 03 |
| multiple possible hitters | 04 |
| occlusion (no position cue: inferred, kept apart) | 05 |
| overlapping players (doubles slot doubt) | 06 |
| missed contact (never inherits the previous hitter) | 07 |
| uncertain contact never counted as confirmed | 08 |
| unknown hitter keeps its event | 09 |
| legacy record without states: NOT_EVALUATED, not zero | 10 |
| schema and no invented confidence | 11 |
| counts balance | 12 |
| report, Coach, pages, rally lines, export, legacy field | 13 to 19 |

Separate counts on the synthetic singles analysis: CONFIRMED 14, INFERRED 2, UNCERTAIN 4,
HITTER_UNKNOWN 0 (20 contacts). These are counts of model output on generated data, not accuracy.

Existing suites rerun after the change: `test_coach_conversation` 63/63, `test_ai_coach`
52/52, `test_coach_phase2` 48/48, `test_coach_intelligence_phase` 40/40. The full regression
result is in the final report.

## 6. Limits

- Real-world accuracy: NOT_EVALUATED_NO_ELIGIBLE_DATA.
- The legacy `player_id` still carries the decoder's answer for uncertain contacts. Every new
  surface ignores it for attribution; older surfaces (the pinned service's own per-side table,
  `match_report_service`) still show it, now labelled where this round touched the page.
- The Coach engine reads attribution through `event_facts`; it does not yet read the canonical
  context as a whole.
