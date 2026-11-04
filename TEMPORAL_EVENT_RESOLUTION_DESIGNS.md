# Temporal Event Resolution — Candidate Designs

Phase 27 · Step 4 · **Designed, not deployed.** No production matcher, detector or
configuration was changed. Only design D1 was prototyped offline (Step 5).

**Label independence is a hard constraint on every design below.** None may use a BFMD
label, a target class, a class frequency, or a desired class balance to decide an event
boundary or an ownership. The measured per-label miss rates in the audit are a
*diagnostic* observation and must never become a rule.

---

## D1 — Matching-window tightening *(prototyped — see offline comparison)*

The audit showed the collision is a matching artefact, not a detector merge. D1 acts where
the defect is.

| | |
|---|---|
| **Input observations** | the existing Phase 23 correspondence output; no re-matching |
| **Candidate generation** | unchanged — the detector is untouched |
| **Event start / peak / end / duration** | unchanged |
| **Separation criterion** | an absolute threshold on each annotation's own recorded \|Δ\| |
| **Overlapping events** | not applicable — no event is created or destroyed |
| **Close peaks** | not applicable |
| **Missing observations** | an annotation outside the window becomes `UNMATCHED`, a first-class state, never reassigned |
| **Player attribution required** | none |
| **Shuttle trajectory required** | none |
| **Uncertainty states** | `UNMATCHED` · `AMBIGUOUS` (untouched) · `REJECTED` (untouched) |
| **Rejection states** | `OUTSIDE_MATCHING_WINDOW` |
| **Deterministic ties** | no tie arises — the rule is absolute per annotation, not comparative |
| **False splits** | none possible; no event is split |
| **Missed contacts** | none introduced; detector recall is unchanged |
| **Audit record** | one row per correspondence with its recorded Δ and the threshold applied |

**Why it is not a tie-break.** The rule never chooses between two rivals. It applies the
same absolute test to each annotation independently. The proof is in the result: at ±9,
**24 collisions remain** because *both* their annotations fall inside the window. A
tie-break would have resolved those too.

**Justification is distributional, not tuned.** 82% of matches at \|Δ\| 10–15 are
collision-involved (92% at 15), against 11% at \|Δ\| 0–3. The threshold cuts at the trough
of a bimodal distribution whose far mode was independently identified as the orphan
population.

**Cost:** it is a **production matching change**, which this phase forbids deploying.
Requires the separately approved design.

---

## D2 — Improved local-peak detection

Detect multiple local maxima inside one accumulation window instead of one global peak.

| | |
|---|---|
| **Input** | `WindowObservation` series already computed per frame |
| **Candidate generation** | local maxima in `gap_over_racket_diagonal`, each a candidate peak |
| **Peak semantics** | one peak per local minimum of the gap, not one per event |
| **Separation criterion** | a declared minimum peak separation in **frames and seconds** — `max_gap_seconds` is currently null and that FPS dependence must be closed first |
| **Close peaks** | below the separation threshold → one peak, recorded with a `PEAKS_MERGED` reason |
| **Missing observations** | a gap inside the window splits the event, as today |
| **Uncertainty** | `MULTI_PEAK_SUSPECTED` when two maxima are within the separation threshold |
| **Deterministic ties** | equal maxima resolve by lowest frame index, declared in advance |
| **False splits** | the main risk — noise in the gap series becomes a second "contact" |
| **Audit record** | every candidate peak with its score, plus which were merged and why |

**Verdict: would not have helped here.** Events average 3.18 frames; there is no room for
two maxima inside them. D2 addresses a defect this corpus does not exhibit.

---

## D3 — Explicit multi-peak event segmentation

Allow one accumulation to emit **several** events, lifting `max_active_events = 1`.

The current bound is justified in the source as "at most one shuttle per frame, so at most
one incident can be accumulating". That reasoning is sound for *simultaneous* contacts and
irrelevant to *consecutive* ones — but since `max_gap_frames = 3` already closes between
consecutive strokes, lifting the bound changes nothing for this corpus.

| | |
|---|---|
| **Separation criterion** | event closure already provides it at >3 frames |
| **Overlapping events** | would need an ordering and a disjointness guarantee |
| **Deterministic ties** | emission order by peak frame, then event id |
| **Risk** | unbounded state; the current bound is what makes occupancy independent of video length |

**Verdict: no measured benefit.** The events are already separate.

---

## D4 — Player-aware temporal separation

Close an event when the hitter changes, not only when the *racket box* changes.

`separate_on_racket_change = True` is **already enabled** and keys on racket-box overlap
between successive observations.

| | |
|---|---|
| **Player attribution required** | **yes — and it does not exist.** 0 events carry a player identity; 120 of 662 carry a local `track_id`; `player_alignment()` reports `mapping_state = UNAVAILABLE` |
| **Separation criterion** | attributed player differs between successive observations |
| **Uncertainty** | `ATTRIBUTION_UNAVAILABLE` must remain first-class, never defaulted to "same player" |
| **Prerequisite** | a project-track → player mapping, which has never been built |

**Verdict: blocked on a missing component**, and in any case aimed at a merge that (per H2)
mostly did not happen. In 661 of 662 groups the two strokes *are* by opposing players, so
the signal is real — it simply has no consumer today.

---

## D5 — Shuttle-trajectory-aware separation

Use a measured direction or velocity reversal to bound a contact.

`direction_change_threshold = 35.0°` and `speed_change_threshold = 0.45` are already
configured and enabled inside detection.

| | |
|---|---|
| **Shuttle trajectory required** | **yes.** No per-frame trajectory-change series is published in the records, and `shuttle.valid` was false on every sampled frame |
| **Separation criterion** | a reversal exceeding the declared threshold ends a contact |
| **Uncertainty** | `TRAJECTORY_UNAVAILABLE` where the shuttle is unobserved — must not be read as "no reversal" |
| **Prerequisite** | publish the trajectory series so the criterion is auditable |

**Verdict: UNAVAILABLE to evaluate.** Reported as such rather than guessed.

---

## D6 — Combined evidence-based event resolver

Score each candidate boundary on proximity, trajectory reversal, racket identity and player
attribution, with each input's availability state carried explicitly.

| | |
|---|---|
| **Missing observations** | each input contributes `AVAILABLE` / `UNAVAILABLE`; a resolver may never treat `UNAVAILABLE` as evidence of absence |
| **Deterministic ties** | a declared, documented precedence over inputs — never a learned weighting fitted to labels |
| **Validation** | must be independent of the stroke labels it is meant to enable; fitting to them is circular |
| **Risk** | highest complexity; the most opportunity for label leakage through a tuned weight |

**Verdict: premature.** Two of its four inputs (D4, D5) are unavailable, so the resolver
would be scoring mostly on proximity — which is D1 with more machinery.

---

## D7 — Explicit `UNRESOLVED_MULTI_CONTACT` outcome

Rather than resolving a contested event, **name** it.

| | |
|---|---|
| **Semantics** | an event whose ownership cannot be established carries `UNRESOLVED_MULTI_CONTACT` and is excluded from candidacy by its own state, not by an external filter |
| **Missing observations** | unchanged |
| **Deterministic** | trivially |
| **False splits / missed contacts** | none |
| **Audit record** | the event states why it is unresolved, and the annotations that claimed it |

**Verdict: complementary, not competing.** D7 makes today's silent exclusion explicit and
should accompany whichever of D1/D4/D5 is eventually approved. It resolves nothing on its
own, and it should not be presented as if it did.

---

## Design comparison

| | D1 window | D2 local peaks | D3 multi-peak | D4 player | D5 trajectory | D6 combined | D7 name it |
|---|---|---|---|---|---|---|---|
| prototyped | **yes** | no | no | no | no | no | no |
| resolves contested events | **371–386** | 0 expected | 0 expected | ≤120 ceiling | unknown | unknown | 0 by design |
| changes the detector | no | **yes** | **yes** | **yes** | **yes** | **yes** | no |
| changes matching | **yes** | no | no | no | no | no | no |
| needs a missing component | no | no | no | **yes** (mapping) | **yes** (series) | **yes** (both) | no |
| label-independent | yes | yes | yes | yes | yes | yes | yes |
| false-split risk | none | **high** | medium | low | medium | medium | none |
| status | **prototyped offline** | not pursued | not pursued | blocked | unavailable | premature | recommended as a companion |

Only **D1** was prototyped, because it is the only design that acts on the layer the audit
identified as the cause and the only one whose inputs all exist today.
