# PLAYER–RACKET ATTRIBUTION & CONTACT-EVENT ATTRIBUTION

## 1. Production decision

```
PLAYER_RACKET_ATTRIBUTION    : READY_FOR_MEASUREMENT
CONTACT_EVENT_ATTRIBUTION    : READY_FOR_MEASUREMENT
PRODUCTION                   : DO_NOT_SHIP_ENABLED
```

Both layers are structurally complete and every structural test passes. **No attribution
ground truth exists in this repository**, so nothing here measures whether an attributed
player is the right player. `CONDITIONALLY_READY`, `VALIDATED` and `PROMOTED` would each be
a correctness claim that this work does not support, and none is made.

## 2. Current evidence boundary

| claim | status |
|---|---|
| the mechanism is safe, bounded, deterministic and additive | **MEASURED** |
| the mechanism refuses rather than guesses when evidence is thin | **MEASURED** |
| an ATTRIBUTED player is the player who hit the shuttle | **NOT_MEASURED** |

The layer sits on two dependencies that are themselves unvalidated: Player–Racket
Association (`DISABLED / NEEDS_IMPROVEMENT`, precision 0.733 on its broader re-validation)
and contact-event candidates (`DISABLED / READY_FOR_MEASUREMENT`, never validated as
events). **This layer cannot be better validated than its inputs**, and it consumes both as
*candidates*, never as established fact.

## 3. Architecture

```
player tracks + racket detections
        ↓  PLAYER_RACKET_ATTRIBUTION      (per frame, per player)
temporal profiles → stable attribution intervals
        +  contact event CANDIDATE
        ↓  CONTACT_EVENT_ATTRIBUTION      (per event, joined at the peak frame)
observe-only output
```

Two logically separate layers. The second consumes the first's *intervals*, not its
per-frame records, and the event layer cannot be enabled without the player layer — a
`ConfigError`, because its only evidence would be missing.

## 4. Player eligibility

| provenance | policy |
|---|---|
| `detected` | eligible |
| `recovered` | **policy-controlled**, off by default |
| `predicted` | **never eligible** — cannot produce ATTRIBUTED, diagnostics only |
| missing | fails safely → `UNAVAILABLE` (`PROVENANCE_MISSING`) |
| malformed | fails safely → `UNAVAILABLE` (`PROVENANCE_UNKNOWN`) |

**Measured: 0 predicted-player attribution violations across 18,988 player records.**

## 5. Player–racket attribution mechanism

The existing association layer was audited, not replaced. It is consumed as a candidate
hint whose score is carried through as `association_score` and explicitly *not* trusted.
Evidence is published per record: `association_score`, `geometric_score`,
`temporal_support`, `ambiguity_margin`, `player_provenance`. Every number is an
**uncalibrated heuristic score**; none is called a probability.

## 6. Contact-event attribution mechanism

Nine documented cases (A–I) in `CASE_TABLE`, each now **published on the record** as
`case`, so an individual decision can be checked against the table and a test can prove
every documented case is reachable. Every emitted record carries a standing reason code
declaring it attributes a **candidate**, not a verified hitter. The vocabulary `hitter`,
`confirmed_player`, `actual_player`, `shot_owner` is banned in the module source and a test
enforces it.

## 7. Temporal join

`PRIMARY_JOIN_FRAME = event peak`, declared and documented. Not the first frame, not the
last, and never "whichever frame happens to carry an attribution". Cases B (different owner
during the span), C (missing at the join frame), H (outside every interval) and I
(insufficient overlap) are each resolved by an explicit rule rather than by falling through.

## 8. Evidence hierarchy

L0 none → `UNAVAILABLE` · L1 single-frame geometry → candidate only · L2 temporal
consistency → stronger · L3 event overlap → event evidence. **There is deliberately no
"validated" level.** No combination of heuristics becomes ground truth.

## 9. Ambiguity policy · 10. One-to-one guarantees

Best/second-best/margin/candidate-count are tracked and exposed. Separation below the
margin → `AMBIGUOUS`. An **exact** tie (fixture built symmetric about the racket centre so
the two scores are bit-identical) resolves to `AMBIGUOUS` on both runs — never to a winner
chosen by iteration order.

**Measured: 0 one-to-one violations across 6,491 frames / 8,051 racket detections.**

## 11–12. Disabled and observe-mode compatibility

**MEASURED on real clips through the full pipeline — VERDICT: PASS.**

| clip | why | frames | A ≡ B | C: existing production fields changed |
|---|---|---|---|---|
| `video2_edwin` | representative 720p60 badminton | 240 | **true** | **0** |
| `video1_kff` | difficult 1080p broadcast, camera cuts | 120 | **true** | **0** |
| `video4_allindia` | 720p multi-player, several racket detections | 120 | **true** | **0** |
| `video21_amateur` | **NEGATIVE CONTROL — football, not badminton** | 120 | **true** | **0** |

ARM A (blocks **absent** from the configuration) ≡ ARM B (`enabled: false`) with **zero
differing frames** on every clip: the attribution keys are *absent*, not null and not `{}`.
ARM C (`enabled: true, mode: experimental, action: observe`) changed **no existing
production field on any clip** and added exactly the two permitted additive keys —
`players[].player_racket_attribution` and `system.contact_event_attribution`.

Raw output: `outputs/player_racket_attribution/arm_abc.json`.

## 13. Determinism — **PASS**

240 frames, identical input twice: serialized records, statuses, player ids, racket ids,
reason codes, ordering and stats all identical. 60 exact-tie frames → `AMBIGUOUS` both runs.

## 14. Performance

| stage | cost |
|---|---|
| player–racket attribution | 0.0132 ms/frame |
| contact-event attribution | 0.0047 ms/event |
| **combined** | **0.0179 ms/frame** |
| VRAM delta | **0 MB** (CPU-only, loads no model) |

No end-to-end claim is made. At these costs the delta would be far inside GPU variance, and
the harness runs no detector.

## 15. Memory soak — **PASS**

54,000 frames · **RSS drift +0.055 MB** · profiles bounded at 2 of 16 capacity · intervals
at their 64 cap · 0.0181 ms/frame.

## 16. Measured metrics (mechanism, 6,491 frames / 18,988 player records)

| state | n | rate |
|---|---|---|
| ATTRIBUTED | 4,935 | 0.260 |
| AMBIGUOUS | 767 | 0.040 |
| REJECTED | 1,820 | 0.096 |
| UNAVAILABLE | 11,466 | **0.604** |

Ownership changes 918 · stale ownership events 479 · one-to-one violations **0** ·
predicted-player violations **0** · failure probes **22/22 pass**.

The 60% `UNAVAILABLE` rate is the design working: most player records are predicted,
unconfirmed, or have no racket in frame, and the layer says so rather than guessing.

## 17. NOT_MEASURED

`PLAYER_RACKET_ATTRIBUTION_ACCURACY` · `CONTACT_EVENT_ATTRIBUTION_ACCURACY` ·
`PLAYER_ID_PRECISION` · `PLAYER_ID_RECALL` — all **NOT_MEASURED**, and `stats()` now
publishes that string in its own payload so a consumer cannot mistake a mechanism rate for
a correctness rate.

## 18. Known failure modes

- **Inherited**: the racket-confounder failure — a shuttle false positive on a racket head
  scores identically to a true contact. Unfixed upstream.
- **Inherited**: association precision 0.733 on unseen footage.
- **Structural**: 479 stale-ownership events show intervals expiring while a rally
  continues; the layer degrades to `UNAVAILABLE` rather than carrying stale ownership.
- **Unquantified**: whether `AMBIGUOUS` fires on the *right* cases is unmeasured.

## 19. Prohibited uses

Do not use this output to state who hit the shuttle, to compute per-player shot counts,
rally statistics or performance metrics, or as a label source for training. `ATTRIBUTED`
means *the policy selected one candidate under a deterministic rule*, nothing more.

## 20. Promotion requirements

1. An attribution ground-truth corpus with clip-disjoint splits.
2. A frozen test never used for threshold selection.
3. Calibration of the four null parameters on development/validation only.
4. Measured precision/recall with clip-level intervals.
5. Upstream Player–Racket Association promoted out of `NEEDS_IMPROVEMENT`.
6. Contact-event candidates validated as events before their attribution is claimed.

Requirements 1–4 are **entirely unstarted**: no attribution corpus exists, so there is no
split to make disjoint and no threshold to calibrate. Requirements 5 and 6 belong to other
components. **Nothing in this task shortens that list**, and the structural PASSes above
must not be read as progress against it — they are a different kind of claim.

---

### Repository note found while running this task

`test_contact_corpus_provenance.test_30c` pinned two frozen-eligible clips; the registry
now lists **three**, the third being `video21_amateur` — the **non-badminton** negative
control (a football screen recording). It is genuinely uncontaminated, so it satisfies the
eligibility invariant, but it cannot contain a badminton contact event. Counting it toward
frozen contact-corpus diversity would overstate that diversity. The test now asserts the
invariant and pins the two clips that can actually carry contacts; **this needs a decision
from whoever owns the corpus registry.**
