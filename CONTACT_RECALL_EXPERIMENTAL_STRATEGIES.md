# Contact Recall — Experimental Strategies (Phase E)

Phase 28 · **Designed and evaluated offline. Nothing was implemented against production.**
The original production output is untouched; no detector threshold, matcher or event rule
was changed.

---

## The constraint that shapes every strategy

> **There is no contact ground truth anywhere in this repository.**

So any strategy that raises recall by loosening a criterion has an **unmeasurable**
false-positive cost — not merely an unmeasured one. A strategy cannot be accepted on
"recall went up", because nothing can say whether the new events are contacts.

That is why every strategy below is judged on two questions, not one: does it add
*detections*, and can the additions be *shown* to be real?

---

## E1 — Lower the detector threshold · `NOT_EVALUABLE`

**Parameters that would change:** `proximity.threshold` 0.08,
`trajectory.direction_change_threshold` 35.0°, `trajectory.speed_change_threshold` 0.45.

Requires re-running the detector over the footage. The records expose **no sub-threshold
observation**, so the effect cannot be estimated offline, and a corpus-scale re-run is not
authorised here.

**Risk:** lowering a threshold manufactures events as well as recovering them, and with no
ground truth the trade is unmeasurable. This is the strategy most likely to look like
success while being unfalsifiable.

## E2 — Shorter or adaptive suppression interval · `NOT_APPLICABLE`

**No suppression or cooldown interval exists to shorten** (H3). There is nothing to tune.

## E3 — Higher temporal sampling · `NOT_SUPPORTED_BY_EVIDENCE`

H1 is rejected: the shuttle is already observed within ±3 frames for **92%** of missed
annotations, at 30 fps. More sampling would not supply evidence that is already there.

## E4 — Alternative peak detection · `NOT_APPLICABLE`

Events average **3.18 frames** (Phase 27). There is no interval in which to find a second
peak.

## E5 — Retain candidates before downstream gates · `REJECTED`

**Measured effect: 3,310 annotations** already have an event that exists but is graded
`AMBIGUOUS` (2,355) or not-a-candidate (955). Retaining them would raise apparent recall
by ~80% of the current matched total.

**Rejected, and this is the important one.** It improves recall *only by accepting events
the project itself graded as not-a-candidate*. That is promoting refused evidence — the
exact failure the `AMBIGUOUS` state exists to prevent. It would detect nothing new; it
would merely stop listening to the grading layer.

This is the single most tempting strategy in the phase, because the number is large and
the change is one line. It is also the one that would quietly destroy the meaning of the
dataset.

## E6 — Improved temporal context · `UNRESOLVED`

`pre_frames`/`post_frames` are 3/3, and missing **post** observations resolve to
`AMBIGUOUS` rather than to a contact. The 2,355 ambiguous matches are consistent with this.
Not tested against frame position within the rally, so it stays unresolved rather than
claimed.

## E7 — Player-aware candidate separation · `BLOCKED`

Requires a project-track → BFMD-player mapping. `player_alignment()` reports
`mapping_state = UNAVAILABLE`; no such mapping has ever been built.

## E8 — Explicit uncertainty and rejection states · `RECOMMENDED COMPANION`

Name an unresolved correspondence rather than dropping it silently. **Resolves nothing on
its own and must not be counted as a recall improvement** — but it should accompany
whichever strategy is eventually approved, so exclusions stay visible.

---

## Verification applied to every strategy

| check | result |
|---|---|
| Original production output untouched | ✅ no production file or artefact was written |
| Deterministic configuration | ✅ every offline measurement run twice, identical |
| All changed parameters recorded | ✅ E1's three thresholds; the rest change none |
| Artificial events created | **none** — no strategy creates an event; E5 would only promote existing ones, and is rejected for it |
| Source-label leakage | **none** — no strategy reads a source label, target class, class frequency or desired balance |
| Future-frame information | **none** beyond the detector's existing ±3 post-frame window |

---

## Outcome

**No strategy improves detector recall.** Three are inapplicable because the mechanism they
target does not exist (E2, E4) or is already satisfied (E3); two are blocked on missing
components (E1, E7); one is unresolved (E6); one is rejected for raising recall by
accepting refused evidence (E5); and one resolves nothing by design (E8).

```
ENG_002_DETECTOR_RECALL = UNRESOLVED
```

The concrete next step is **not** a threshold change. It is to **instrument the detector to
publish sub-threshold observations and a per-frame score series**, so H2 and H8 become
testable at all. That is a measurement change rather than a behaviour change, and it needs
its own approval.
