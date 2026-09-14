# SHOT FEATURE FAILURE MODES

## 1. The racket-head false positive — INHERITED, UNFIXABLE HERE

The shuttle detector fires on a lime racket frame. The shuttle box lands inside the racket box, the gap is exactly zero, and every contact-geometry feature reads identically to a real strike.

**No threshold in this layer separates them.** `contact_evidence_status` says the distance was measured and nothing more, and `confirmed_contact` does not exist. The fix belongs to the shuttle validity gate, which is itself `DO_NOT_SHIP_ENABLED`.

## 2. A contact event candidate that is not a contact

The upstream segmentation layer is `READY_FOR_MEASUREMENT` with contact accuracy `NOT_MEASURED` and zero adjudicated labels. Every feature record is geometry around a moment that layer proposed; whether a shot happened there is unknown.

## 3. An attributed player who is not the hitter

Attribution reports `ATTRIBUTED` and this layer reports `ATTRIBUTION_NOT_VALIDATED` — deliberately a different word. Development-only measurement of that layer found a genuine wrong-player attribution and a racket detector false positive on a drinks bottle attributed to the player holding it.

## 4. Left/right mirroring

Roughly 13% whole-person mirroring is documented in the corpus, and the pose quality gate permits no upper-limb feature at any level. Every left/right quantity is therefore **not computed at all**, and named in `restricted_features` so a consumer cannot reach for one and find it silently absent.

## 5. Sparse observation windows

Shuttle recall plateaus near 0.68, so a window frequently contains too few shuttle observations for a speed. That produces `UNAVAILABLE` with a note, never an interpolated trajectory.

## 6. A degenerate homography

`_project` returns `None` rather than a guess when the denominator collapses, and every court feature becomes `UNAVAILABLE`. Near/far court position is never guessed — the previous near/far labels were proven unreliable.

## 7. Zero-distance and zero-speed

A stationary shuttle gives a pre-contact speed of zero, and `speed_ratio` becomes `UNAVAILABLE` with the note that the ratio is undefined — not infinity, and not a silently clamped large number.

## 8. Variable frame rate

Several corpus clips carry non-integer, non-constant frame rates. The window is derived from seconds, timestamps are used for every speed, and `frame_rate_source` records whether the rate came from metadata, from measured timestamps, or from the policy default.

## 9. Duplicate and stale observations

A repeated frame index replaces its predecessor rather than doubling the observation count, which would inflate temporal coverage. Observations beyond the buffer are pruned from the frame index at the same moment they leave the deque.

## 10. Extraction failure

Fail-closed at two levels, and a failure does not poison the instance: the next event extracts normally. Nothing upstream is modified, no detection is removed, and the frame still emits.

## 11. The failure mode this layer could introduce, and does not

**Manufacturing semantics from unreliable evidence.** A shot type from a trajectory curve, a stroke side from a bounding box, a hitter from a nearest player. Each is one line of plausible code away and each is refused by a schema check, a source scan, or the absence of the feature entirely.
