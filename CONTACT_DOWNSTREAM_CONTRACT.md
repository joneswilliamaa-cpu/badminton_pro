# CONTACT_DOWNSTREAM_CONTRACT

STEP 11 of CONTACT_EVENT_PROMOTION_POLICY_COMPLETION.

## What downstream consumers receive right now

```
automatic promotion decision : REFUSED
published status             : CONTACT_UNAVAILABLE
consumable                   : False
evidence level               : UNAVAILABLE
```

downstream consumers receive CONTACT_UNAVAILABLE and must infer NOTHING - not CONTACT, not NO_CONTACT, not AMBIGUOUS - as validated truth

Downstream consumers must infer **nothing** from this state:

```
may infer CONTACT as validated truth      : False
may infer NO_CONTACT as validated truth   : False
may infer AMBIGUOUS as validated truth    : False
```

`CONTACT_UNAVAILABLE` is not a weak contact, not a near miss and not a rejection. It asserts
nothing in either direction, and it is the only state published while promotion has not been
granted.

## The validated contract, published only on PROMOTED

Documented now so a future promotion publishes a contract that already exists rather than one
invented at enablement time.

```json
{
  "contract_version": "validated_contact_event/1",
  "event_id": "ce_<clip>_<peak_frame>",
  "event_start": 118,
  "event_end": 122,
  "frame_index": 120,
  "time_seconds": 4.0,
  "status": "CONTACT_VALIDATED | CONTACT_AMBIGUOUS | CONTACT_REJECTED | CONTACT_UNAVAILABLE",
  "evidence_level": "VALIDATED | EXPERIMENTAL | UNAVAILABLE",
  "consumable": false,
  "decision_provenance": {
    "policy_lock_digest": "...",
    "frozen_evaluation_digest": "...",
    "decision_digest": "..."
  },
  "timing_uncertainty": {
    "matching_tolerance_frames": null,
    "median_abs_frame_error": null,
    "annotation_tolerance_frames": null
  },
  "restrictions": [],
  "unavailable_reason": "..."
}
```

| field | meaning |
|---|---|
| `event_id` | deterministic: same clip and same peak frame give the same id across runs |
| `event_start` / `event_end` | inclusive temporal boundaries of the segmented event, in source frames |
| `frame_index` | the event's reference frame - the peak, chosen by closest measured approach |
| `time_seconds` | the reference frame's timestamp in the source video |
| `status` | the only field a consumer may branch on |
| `decision_provenance` | the three digests that identify which policy, which frozen run and which decision authorised the event |
| `timing_uncertainty` | the locked matching tolerance, the measured timing error, and the annotation's own precision. All null until measured |
| `restrictions` | measured limitations that bound downstream use |

### Confidence semantics

The contract publishes **no confidence, probability or score**. There is no calibrated
confidence for a contact event: calibration requires labels, and none exist. `evidence_level` is
the only confidence-like field and it is categorical, not numeric.

### Timing uncertainty semantics

`median_abs_frame_error` is meaningful only when read together with
`annotation_tolerance_frames`. An error smaller than the annotation's own precision measures the
annotation, not the model, so both are published or neither is.

### Ambiguity semantics

`CONTACT_AMBIGUOUS` means the frame-level evidence for the event was **contradictory** - it
contained both positive and rejected observations. It is not a weak contact and not a near miss;
it is a refusal to decide, and a consumer must handle it explicitly rather than treating it as
either class.

## Consumable statuses

```
CONSUMABLE : ['CONTACT_VALIDATED']
ALL OTHERS : MUST NOT enter downstream analytics
```

Only `CONTACT_VALIDATED` events may feed future player attribution, racket attribution, shot
feature extraction or shot classification.

```
player attribution                : NOT_IMPLEMENTED_IN_THIS_TASK
shot classification               : NOT_IMPLEMENTED_IN_THIS_TASK
player_racket_shuttle_association : REMAINS_DISABLED
```

None of those is implemented in this task, and with zero validated events none of them has an
input.

## Production state

```
{
 "contact_detection": {
  "enabled": false,
  "mode": "experimental",
  "action": "observe"
 },
 "contact_event_segmentation": {
  "enabled": false,
  "mode": "experimental",
  "action": "observe"
 },
 "shuttle_threshold": 0.55,
 "association_layers_disabled": {
  "racket_association": false,
  "player_racket_shuttle_association": false,
  "shuttle_validity": false,
  "shuttle_temporal_filter": false
 },
 "matches_required_disabled_state": true
}
```

```
production config digest unchanged : True
production gate                    : CONFIG_ERROR_RAISED
```

Attempting to generate an enabled contact configuration raises `ConfigError`:

```
refusing to generate an enabled contact configuration: the automatic promotion decision is 'REFUSED', and only PROMOTED permits enablement. The contact layers stay disabled, experimental and observe-only. There is no override.
```
