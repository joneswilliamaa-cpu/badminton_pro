# Stroke attribute coverage

Evidence state of every Layer C attribute, per dataset, over CONTACT and SERVE events. Computed from `data/manifests/production_stroke_manifest.jsonl`.

**MISSING EVIDENCE IS MASKED, NOT IMPUTED.** A `MISSING` or `UNAVAILABLE` attribute carries no value; a test asserts it across every record.

| state | meaning |
|---|---|
| `MEASURED` | measured, or a source annotation of it verified against the video |
| `NOT_VALIDATED` | a source annotation exists but has not been checked against video |
| `MISSING` | the dataset has the field; this row leaves it empty |
| `UNAVAILABLE` | the dataset does not provide the field at all |
| `AMBIGUOUS` | the evidence was weighed and did not settle |

## ShuttleSet — 36483 stroke events

| attribute | MEASURED | NOT_VALIDATED | MISSING | UNAVAILABLE | AMBIGUOUS |
|---|---|---|---|---|---|
| `around_head` | - | 9.1% | 90.9% | - | - |
| `attack_defence_state` | - | 1.9% | - | 98.1% | - |
| `contact_height` | - | 99.9% | 0.1% | - | - |
| `contact_position` | - | 87.0% | 13.0% | - | - |
| `court_geometry` | - | - | - | 100.0% | - |
| `court_position` | - | 1.5% | - | 98.5% | - |
| `hand` | - | 37.5% | 62.5% | - | - |
| `landing_height` | - | 82.7% | 17.3% | - | - |
| `landing_zone` | - | 96.8% | 3.2% | - | - |
| `opponent_position` | - | 96.8% | 3.2% | - | - |
| `player_position` | **80.3%** | 16.5% | 3.2% | - | - |
| `pose` | - | - | - | 100.0% | - |
| `racket` | - | - | - | 100.0% | - |
| `rally_phase` | **96.3%** | 3.7% | - | - | - |
| `serve_court` | - | - | - | 100.0% | - |
| `shuttle_direction` | - | 3.8% | - | 96.2% | - |
| `shuttle_speed` | - | - | - | 100.0% | - |

## ShuttleSet22 — 45455 stroke events

| attribute | MEASURED | NOT_VALIDATED | MISSING | UNAVAILABLE | AMBIGUOUS |
|---|---|---|---|---|---|
| `around_head` | - | 8.2% | 91.8% | - | - |
| `attack_defence_state` | - | 2.1% | - | 97.9% | - |
| `contact_height` | - | 99.7% | 0.3% | - | - |
| `contact_position` | - | 89.6% | 10.4% | - | - |
| `court_geometry` | - | - | - | 100.0% | - |
| `court_position` | - | 1.5% | - | 98.5% | - |
| `hand` | - | 36.5% | 63.5% | - | - |
| `landing_height` | - | 99.4% | 0.6% | - | - |
| `landing_zone` | - | 98.8% | 1.2% | - | - |
| `opponent_position` | - | 98.8% | 1.2% | - | - |
| `player_position` | - | 98.8% | 1.2% | - | - |
| `pose` | - | - | - | 100.0% | - |
| `racket` | - | - | - | 100.0% | - |
| `rally_phase` | **98.2%** | 1.8% | - | - | - |
| `serve_court` | - | - | - | 100.0% | - |
| `shuttle_direction` | - | 1.4% | - | 98.6% | - |
| `shuttle_speed` | - | - | - | 100.0% | - |

## BadmintonDB — 9725 stroke events

| attribute | MEASURED | NOT_VALIDATED | MISSING | UNAVAILABLE | AMBIGUOUS |
|---|---|---|---|---|---|
| `around_head` | - | - | - | 100.0% | - |
| `attack_defence_state` | - | - | - | 100.0% | - |
| `contact_height` | - | - | - | 100.0% | - |
| `contact_position` | - | - | - | 100.0% | - |
| `court_geometry` | - | - | - | 100.0% | - |
| `court_position` | - | 22.2% | - | 77.8% | - |
| `hand` | - | 100.0% | - | - | - |
| `landing_height` | - | - | - | 100.0% | - |
| `landing_zone` | - | - | - | 100.0% | - |
| `opponent_position` | - | - | - | 100.0% | - |
| `player_position` | - | - | - | 100.0% | - |
| `pose` | - | - | - | 100.0% | - |
| `racket` | - | - | - | 100.0% | - |
| `rally_phase` | **100.0%** | - | - | - | - |
| `serve_court` | - | - | - | 100.0% | - |
| `shuttle_direction` | - | - | - | 100.0% | - |
| `shuttle_speed` | - | - | - | 100.0% | - |

## S2 — 1907 stroke events

| attribute | MEASURED | NOT_VALIDATED | MISSING | UNAVAILABLE | AMBIGUOUS |
|---|---|---|---|---|---|
| `around_head` | - | - | - | 100.0% | - |
| `attack_defence_state` | - | 2.6% | - | 97.4% | - |
| `contact_height` | - | 100.0% | - | - | - |
| `contact_position` | - | 100.0% | - | - | - |
| `court_geometry` | - | 100.0% | - | - | - |
| `court_position` | - | 1.4% | - | 98.6% | - |
| `hand` | - | 100.0% | - | - | - |
| `landing_height` | - | - | - | 100.0% | - |
| `landing_zone` | - | - | - | 100.0% | - |
| `opponent_position` | - | - | - | 100.0% | - |
| `player_position` | - | - | - | - | 100.0% |
| `pose` | - | - | - | 100.0% | - |
| `racket` | - | - | - | 100.0% | - |
| `rally_phase` | **100.0%** | - | - | - | - |
| `serve_court` | - | - | - | 100.0% | - |
| `shuttle_direction` | - | - | - | 100.0% | - |
| `shuttle_speed` | - | - | - | 100.0% | - |

## BFMD — 16751 stroke events

| attribute | MEASURED | NOT_VALIDATED | MISSING | UNAVAILABLE | AMBIGUOUS |
|---|---|---|---|---|---|
| `around_head` | - | - | - | 100.0% | - |
| `attack_defence_state` | - | - | - | 100.0% | - |
| `contact_height` | - | - | - | 100.0% | - |
| `contact_position` | - | - | - | 100.0% | - |
| `court_geometry` | - | 100.0% | - | - | - |
| `court_position` | - | - | - | 100.0% | - |
| `hand` | - | - | - | 100.0% | - |
| `landing_height` | - | - | - | 100.0% | - |
| `landing_zone` | - | - | - | 100.0% | - |
| `opponent_position` | - | - | - | 100.0% | - |
| `player_position` | - | - | - | 100.0% | - |
| `pose` | - | 100.0% | - | - | - |
| `racket` | - | - | - | 100.0% | - |
| `rally_phase` | - | - | - | 100.0% | - |
| `serve_court` | - | - | - | 100.0% | - |
| `shuttle_direction` | - | - | - | 100.0% | - |
| `shuttle_speed` | - | - | - | 100.0% | - |

## What this says

- **`MEASURED` is rare by design.** Only `player_position` on alignment-PASS videos and `rally_phase` derived from `ball_round` qualify. A human annotation is `NOT_VALIDATED` until checked against the video, however plausible it looks.
- **`shuttle_speed` is `UNAVAILABLE` everywhere.** No source annotates it. It is measurable from the downloaded video by shuttle tracking — which is also what could separate High Serve from Flick Serve — but that is a Phase 5 measurement.
- **`racket` is `UNAVAILABLE` everywhere**, and stays excluded from the production representation (`RACKET_STATUS`) until train/inference consistency is established.
- **`hand` is carried but restricted.** `shot_features.py` lists handedness under `NOT_RELIABLE_LEFT_RIGHT`; it must not reach the classifier until that is lifted.
