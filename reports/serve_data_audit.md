# Serve-data audit — ShuttleSet22

Generated 2026-09-16T17:19:02.

## Verdict: Case C — `DATASET_LIMITATION`

The serve contact point is **not recorded anywhere in this dataset**. It is not an
adapter defect and it is not recoverable from another field.

## Counts

```
total serve rows              4083
  發短球 (short service)        3054
  發長球 (long service)         1029
kept after the label policy   4083
rows WITH a contact point     0
rows missing a contact point  4083
rows with an invalid point    0   (none can be invalid: none is present)
recoverable                   0
unrecoverable                 4083
```

## Which columns serves actually carry

| column | serves | other strokes | |
|---|---:|---:|---|
| `hit_x` | 0 / 4083 | 46542 / 47195 | **absent for every serve** |
| `hit_y` | 0 / 4083 | 46542 / 47195 | **absent for every serve** |
| `hit_area` | 0 / 4083 | 46546 / 47195 | **absent for every serve** |
| `hit_height` | 4083 / 4083 | 47195 / 47195 |  |
| `landing_x` | 4081 / 4083 | 47193 / 47195 |  |
| `landing_y` | 4081 / 4083 | 47193 / 47195 |  |
| `landing_area` | 4081 / 4083 | 47194 / 47195 |  |
| `landing_height` | 4035 / 4083 | 47184 / 47195 |  |
| `player_location_x` | 4080 / 4083 | 47195 / 47195 |  |
| `player_location_y` | 4080 / 4083 | 47195 / 47195 |  |
| `player_location_area` | 4080 / 4083 | 47195 / 47195 |  |
| `opponent_location_x` | 4080 / 4083 | 47194 / 47195 |  |
| `opponent_location_y` | 4080 / 4083 | 47194 / 47195 |  |
| `server` | 4083 / 4083 | 47195 / 47195 |  |
| `frame_num` | 4083 / 4083 | 47195 / 47195 |  |
| `time` | 4083 / 4083 | 47195 / 47195 |  |
| `ball_round` | 4083 / 4083 | 47195 / 47195 |  |
| `aroundhead` | 0 / 4083 | 4568 / 47195 | **absent for every serve** |
| `backhand` | 2954 / 4083 | 16050 / 47195 |  |

**`hit_x`, `hit_y` and `hit_area` are all empty for all 4083 serves** — there is no
coarse fallback. `aroundhead` is also absent for every serve, which is consistent: you
cannot play a serve around your head. Everything else a serve needs is there —
`hit_height`, `landing_x/y`, `player_location_x/y`, `server`, `frame_num`.

## The adapter is not at fault

```
synthetic rally-opening stroke WITH a coordinate, under B-5 : True
a real serve row, under B-5                                : ['MISSING_HIT_COORDINATE']
adapter discards serves for being serves                   : False
```

The adapter builds a rally-opening stroke without a predecessor when a hit coordinate exists. Real serves are rejected for the one reason the data gives: no hit coordinate.

## The landing coordinate cannot stand in

A serve's landing equals the next stroke's hit in **4031 of 4031** cases
(100.0%). That coordinate is where the **receiver** strikes the shuttle, not where
the server did. Substituting it would label the wrong end of the flight.

## What would be needed

**a serve contact coordinate - the equivalent of hit_x / hit_y, or a hit_area grid cell, recorded for serve strokes**

Currently published: none of hit_x, hit_y or hit_area is populated for any of the 4083 serve rows.

Acceptable sources:

- an upstream ShuttleSet release that annotates serve contact points
- a project annotation pass over the 12 verified videos, recording the contact frame and point for each serve
- a detector-derived contact point, which would itself need the governance treatment any derived label requires

**Not acceptable:**

- estimating the contact point from the server's court position
- substituting the serve's landing coordinate
- imputing a constant, a class mean or a court-rule default

## An option that exists but was not taken

4080 of 4083 serves carry player_location_x/y, so a player-position-only feature set could represent them. That would be a NEW strategy needing its own approval, and a two-feature model is a weak basis for a stroke classifier. It is recorded as an option, not taken.

## Nothing was fabricated

No serve coordinate, label or annotation was created, estimated or imputed by this audit.

## Consequence

Case C forbids retraining on estimated data. **No model was retrained**, no corrected
comparison was produced, and the existing B-5 and B-10 results stay research-only. The
final status for production validation is `INSUFFICIENT_EVIDENCE`: the dataset lacks a
field the task requires, and no amount of reprocessing creates it.
