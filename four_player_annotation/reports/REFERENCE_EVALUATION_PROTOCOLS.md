# Evaluation protocols for reference-assisted four-player annotation (PROPOSED)

**Status:** PROPOSED, draft, version 1 (2026-10-22). Not approved.

**No performance is reported here.** There is no eligible ground truth: no rights-cleared doubles footage, no adjudicated four-player labels and no approved taxonomy. The project's contact `FINAL_TEST` is already consumed.

Three quantities are kept apart, because each needs different ground truth and different suggestions contaminate each:
- **A:** contact-frame accuracy;
- **B:** hitter attribution;
- **C:** stroke classification.

## Rules common to all three

1. **Eligible footage only.** A video counts only if the project's rights gate passes it for `storage`, `annotation` and `evaluation` on its exact bytes. Research-only sources (BFMD, ShuttleSet, BWF broadcasts) are excluded, and so is anything under a `CONSUMED_FINAL_TEST` entry in `outputs/contact_stroke/data_usage_registry.jsonl`.
2. **Ground truth comes from the blind two-pass workflow** (`blind.py`): two independent passes with AI outputs and references hidden, then adjudication. Only `CONFIRMED_AGREEMENT` and `RESOLVED` items count. `UNRESOLVED_DISAGREEMENT`, definition-unclear and taxonomy-review items are excluded and counted.
3. **No anchoring by the system under test.** An event cannot be ground truth for the quantity its source proposed:
   - a `REFERENCE_SUGGESTED` event is never contact ground truth for references. Blind samples already refuse such events (`EVENT_DERIVED_FROM_A_REFERENCE`);
   - an `AI_PROPOSED` event is never contact ground truth for the detector;
   - any record with `ai_suggestions_shown: true` is excluded from B and C ground truth.
4. **Splits are match-disjoint.** Groups follow players across datasets, because S² and BFMD share player tokens. The held-out set is frozen before any label is read and is read once, through a logged run.
5. **Thresholds are not invented here.** Contact thresholds are the project's pre-registered ones (`CONTACT_GROUND_TRUTH_FINAL.json`, `contact_evaluation_plan.v1.json`). Hitter and stroke thresholds are owner decisions, recorded in the acceptance criteria before any measurement.
6. **Every number carries its denominator and a 95% interval.** An empty denominator is reported as NOT MEASURED, never 0.

## A. Contact-frame accuracy

| | |
|---|---|
| question | how close are proposed contact frames (detector candidates or dataset references) to the true contact frames? |
| ground truth | adjudicated contact frames of events a person created by hand (`origin: MANUAL`) while the evaluated source was hidden |
| unit | one ground-truth contact |
| matching | one-to-one, greedy by absolute frame distance, within the project's tolerance (5 frames at 30 fps, scaled for other frame rates) |
| metrics | precision; recall (and its lower 95% bound); false contacts per minute; for matched pairs, the median and 90th percentile absolute frame error and the **signed** offset distribution |
| acceptance | the pre-registered contact criteria: precision ≥ 0.80 and recall ≥ 0.70 on the lower bound, ≤ 2 false contacts per minute, median ≤ 2 and p90 ≤ 5 frames. Changed only through `config/contact_acceptance_policy_changes.json` |
| reference-specific | the signed offset measures what metadata cannot: whether a source's frame numbering is 0- or 1-based, and any constant shift. For BFMD it is unknown today (§ audit report) |

## B. Hitter attribution (four players)

| | |
|---|---|
| question | does the system name the right player, A–D, for a contact? |
| ground truth | adjudicated hitter slots on eligible contacts. Each is a drawn `PERSON_BOX` per the doubles evaluation manifest (`src/stroke_doubles/evaluation_manifest.py`), matched to a track by `evaluation_manifest.hitter_track_from_box`. `UNKNOWN` and `UNRESOLVED` hitters are excluded and counted |
| unit | one adjudicated contact with a known hitter |
| comparison | **by player, never by letter.** The system's output is mapped to this video's slot map through tracks. A dataset reference's hitter letter is the source's own numbering and cannot be compared letter-to-letter without a recorded slot correspondence |
| metrics | coverage (the share not abstained); accuracy on covered contacts; accuracy over all contacts, with abstention counted wrong; the same split by condition (crossing, occlusion, front court, rear court, track-id change) and by team |
| acceptance | owner decision (none set) |
| today | **no source can be evaluated:** S² has hitters but no video; BFMD has video but no hitters |

## C. Stroke classification

| | |
|---|---|
| question | does the system give the right stroke label? |
| prerequisite | an owner-approved taxonomy. Until one exists, nothing in C is run (`TAXONOMY_NOT_APPROVED`) |
| ground truth | adjudicated stroke labels under that approved taxonomy. Push/rush, `NOT_A_CANDIDATE_LABEL` and taxonomy-review items are excluded and counted |
| unit | one adjudicated stroke |
| metrics | per-class recall and precision; macro-F1; confusion matrix; abstention rate; each with its denominator |
| reference mapping, separately | for dataset references, the agreement of each mapped candidate with the adjudicated label, **per source label and context**. This measures the MAPPING, not a model. Example: BFMD `serve` on a rally's first hit vs on later hits, which the context rule already withholds |
| acceptance | owner decision (the floor and abstention ceiling in `stroke_acceptance_criteria` are unset) |

## What would make each protocol runnable

| protocol | missing today |
|---|---|
| A | rights-cleared doubles footage; manual contact marks made blind to the evaluated source, in two passes plus adjudication |
| B | as A, plus drawn hitter boxes and a slot map per video |
| C | as A, plus an owner-approved taxonomy and acceptance criteria |
