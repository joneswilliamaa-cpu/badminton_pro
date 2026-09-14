# CONTACT-EVENT ATTRIBUTION — EVALUATION REPORT

```
CONTACT_EVENT_ATTRIBUTION_ACCURACY : NOT_MEASURED
PRODUCTION_DECISION                : DO_NOT_SHIP_ENABLED
```

## Why NOT_MEASURED, precisely

| quantity | value |
|---|---|
| settled CONTACT incidents in the corpus | **0** |
| precision | NOT_MEASURED |
| recall | NOT_MEASURED |
| wrong-player attribution rate | NOT_MEASURED |

**A zero denominator is NOT_MEASURED. It is not 0.0 and it is not 1.0**, and a test pins that so a future refactor cannot turn an empty class into a perfect score.

## Why the corpus contains no settled contact

The corpus samples ownership incidents on a uniform temporal grid, and most moments in a badminton clip are not contacts. Of the 48 packets reviewed, none produced a settled `CONTACT` label: the reviewer answered `NO_CONTACT` where the moment was visibly not a strike, and `AMBIGUOUS` where a swing was in progress but the shuttle could not be located in the frame.

That second rule is the binding one. The decision rule was fixed before labelling: **`CONTACT` requires seeing the shuttle at or against a racket.** Broadcast and phone footage at 30–60 fps rarely shows that; the shuttle is a few pixels and is usually motion-blurred out of the frame at the moment of impact. Loosening the rule to *a swing looks like a contact* would manufacture the positive class out of the model's own notion of a contact, which is the thing being evaluated.

## What this layer would need

1. A corpus sampled **at contact-event candidates**, not on a uniform grid — `CONTACT_EVENT_GROUPS.json` already holds 45 physical contact events with frame ranges, and this workflow already joins them to incidents (`contact_event_ids`).
2. Footage, or a labelling protocol, in which contact is visible. Higher frame rate, or adjacent-frame strips rather than a single peak frame.
3. The upstream contact layer validated as **events** before their attribution is claimed — `CONTACT_GROUND_TRUTH_FINAL.json` records zero contact labels and `FROZEN_EVALUATION: REFUSED_NOT_OPENED`.

## The derived truth field is ready and unused

`contact_attribution_truth` is computed from `contact_truth` plus the lettered player the reviewer named, against the model's named player - neither side having seen the other. It is exercised by tests in all five of its outcomes. It has no input here because there is no settled contact to derive it from.

## Structural state

The layer is implemented, deterministic and bounded; it ships `enabled: false` with `min_interval_overlap_frames: null`, and enabling it without `player_racket_attribution.enabled` is a hard `ConfigError` because its only evidence would be missing. None of that is evidence about correctness.
