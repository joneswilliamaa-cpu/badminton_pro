# ATTRIBUTION PACKET AUDIT

**37 blind packets** · all blind: **True**

## Blindness specification

A packet may contain these keys and no others:

`packet_id` · `event_id` · `video_id` · `frame_start` · `frame_peak` · `frame_end` · `player_letters` · `racket_numbers` · `subject_racket_number` · `images` · `questions` · `instructions` · `label_vocabulary` · `packet_digest` · `render_digest` · `blindness_status` · `schema_version`

Two independent checks run before a packet is written, and both raise:

1. **Field whitelist** — a key the spec does not name is a channel nobody approved. Whitelisted rather than blacklisted, because a blacklist has to be updated every time the pipeline gains a field and the failure mode of forgetting is silent.
2. **Token scan** over the packet *and its rendered caption* — a value or caption naming a model quantity.

### The self-reference trap

A packet must PRINT its answer vocabulary, and `NO_PLAYER_ATTRIBUTABLE` contains `ATTRIBUT-`. A naive substring search for `ATTRIBUTED` rejects the very form it protects. The reviewer's vocabulary is therefore excised first, **longest-first**, and only then are the model-only tokens scanned for:

`ATTRIBUTED` · `REJECTED` · `NOT_EVALUATED` · `CONTACT_EVENT_CANDIDATE` · `attribution_status` · `attribution_score` · `association_score` · `raw_score` · `geometric_score` · `confidence` · `candidate_rank` · `runner_up` · `threshold` · `tau_player_heights` …

## What a reviewer sees

The peak frame with players lettered A, B, C… by horizontal position, rackets numbered #1, #2… by the same rule, the shuttle box if one exists, and a crop scaled to **player height** rather than to the racket box. Letters and numbers are geometric, never confidence-ordered and never model-ordered, so the subject is not distinguishable from the alternatives.

## Composition

| stratum | packets |
|---|---|
| `MODEL_AMBIGUOUS` | 6 |
| `MODEL_ATTRIBUTED` | 15 |
| `MODEL_REJECTED` | 6 |
| `MODEL_UNAVAILABLE` | 10 |

| session | packets |
|---|---|
| `session_001` | 4 |
| `session_002` | 3 |
| `session_003` | 3 |
| `session_004` | 1 |
| `session_005` | 4 |
| `session_006` | 5 |
| `session_007` | 6 |
| `session_008` | 8 |
| `session_009` | 2 |
| `session_010` | 1 |

Quotas `{"MODEL_ATTRIBUTED": 16, "MODEL_UNAVAILABLE": 10, "MODEL_REJECTED": 6, "MODEL_AMBIGUOUS": 6}` were declared before any packet was opened; order inside a stratum is the SHA-256 of the event id, which nothing about the footage can influence.

## Digests

Each packet carries `packet_digest` (canonical digest of its own content) and `render_digest` (SHA-256 of the rendered image). A label whose `packet_digest` does not match the packet on file is **rejected**: it describes different material from the one under review.

## Status

**37 packets are rendered and blind, and awaiting two independent human reviewers.** No label has been written against them, because none of the required reviewers exists yet.
