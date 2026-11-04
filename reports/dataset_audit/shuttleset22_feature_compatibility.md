# ShuttleSet22 → 19-feature schema compatibility

Assessed against the live production schema (`stroke_training_set_service.feature_schema()`), not a copy.

| Feature | ShuttleSet22 source | Available? | Reconstruction possible? | Required action |
|---|---|---|---|---|
| `motion.pre_contact_speed` | hit_x/hit_y of this and the previous stroke, plus frame_num | **no** | partial, with documented loss | implement in the adapter and record the approximation |
| `motion.pre_contact_direction` | hit_x/hit_y deltas between consecutive strokes | **no** | partial, with documented loss | implement in the adapter and record the approximation |
| `motion.pre_observation_count` | not present | **no** | **no** | mask; never fill |
| `motion.post_contact_speed` | hit_x/hit_y to landing_x/landing_y, plus frame_num | **no** | partial, with documented loss | implement in the adapter and record the approximation |
| `motion.post_contact_direction` | hit -> landing bearing | **no** | partial, with documented loss | implement in the adapter and record the approximation |
| `motion.post_observation_count` | not present | **no** | **no** | mask; never fill |
| `motion.direction_change` | difference of the two reconstructed bearings | **no** | partial, with documented loss | implement in the adapter and record the approximation |
| `motion.curvature_pre` | not present | **no** | **no** | mask; never fill |
| `motion.curvature_post` | not present | **no** | **no** | mask; never fill |
| `court_geometry.shuttle_court_x` | hit_x | yes | direct | define and test the coordinate transform |
| `court_geometry.shuttle_court_y` | hit_y | yes | direct | define and test the coordinate transform |
| `court_geometry.player_court_x` | player_location_x | yes | direct | define and test the coordinate transform |
| `court_geometry.player_court_y` | player_location_y | yes | direct | define and test the coordinate transform |
| `court_geometry.distance_to_net` | derived from hit_y and the court model | yes | direct | define and test the coordinate transform |
| `player_geometry.pose_body_extent_x` | not present | **no** | **no** | mask; never fill |
| `player_geometry.pose_body_extent_y` | not present | **no** | **no** | mask; never fill |
| `player_geometry.pose_coverage` | not present | **no** | **no** | mask; never fill |
| `shuttle_geometry.approach_direction` | previous landing -> this hit | **no** | partial, with documented loss | implement in the adapter and record the approximation |
| `shuttle_geometry.departure_direction` | hit -> landing bearing | **no** | partial, with documented loss | implement in the adapter and record the approximation |

## Summary

```
AVAILABLE                  5 of 19
RECONSTRUCTIBLE_WITH_LOSS  7 of 19
NOT_AVAILABLE              7 of 19
```

## The three pose features are unavailable, and stay unavailable

`pose_body_extent_x`, `pose_body_extent_y` and `pose_coverage` need joint
coordinates. ShuttleSet22 publishes annotated court positions and areas — where
a player stood — and no keypoints. No transform recovers a body extent from a
court position.

They are **not** filled with zeroes, means or any constant. A constant is a
measurement the data never made, and worse, it is a perfectly consistent one: a
classifier trained on a mixed corpus learns the constant as the signal that
identifies which dataset a sample came from, and scores well by doing it.

## The honest options, neither implemented

**A. Feature mask.** Keep all 19 dimensions, add a 19-bit validity mask, and use
a model that reads it. Implication: the model must handle masked input natively;
a plain logistic regression or random forest cannot, so the mask has to be part
of the architecture rather than a preprocessing step.

**B. Reduced-feature baseline.** Train on the 5 AVAILABLE features, or the 12
available-plus-reconstructible, and state the reduction in every result.
Implication: this model is **not** comparable to a BFMD model trained on all 19.
Any cross-dataset comparison would be measuring the feature reduction as much as
the domain shift, and reporting the difference as domain shift would be wrong.

Neither is implemented. Both change what the eventual numbers mean, so the
choice belongs to you before Phase 1, not to the adapter afterwards.

## A further caution on the reconstructible six

`motion.post_contact_direction` and `shuttle_geometry.departure_direction` would
both be reconstructed as the hit→landing bearing — the same quantity twice. In
the project's own pipeline they differ, because one is measured over frames just
after contact and the other over the flight. Under reconstruction they collapse,
and a model would see a duplicated feature rather than two.
