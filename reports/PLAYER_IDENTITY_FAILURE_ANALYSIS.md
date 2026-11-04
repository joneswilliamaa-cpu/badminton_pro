# Persistent player identity manager: failure analysis

Status: **NO_ADMISSIBLE_ARM.** Measured on model-made labels with a simulated user. Section 1
is why it is not admissible; section 2 is what is still weak; section 3 lists the defects found
and fixed during development, disclosed because each one made a result look better or worse
than it was. The previous file of this name (V6-P) is archived as
`PLAYER_IDENTITY_V6P_FAILURE_ANALYSIS.md`.

## 1. Why no arm is admissible: G3, inherited same-kit merges

Every arm has the same 4 same-team false merges on `upload_85833c4c32`: V4, V5, V5.1, V6, V6-P,
the new manager without answers (E), with 8 answers (F8), and with the candidate models (G, H).
Legacy has 6.

- **Where they come from.** Within-shot impurity. By the model-made labels, several of the
  automatic players' segments hold two people of the same team. Track 10's segment T10.4 is
  PARTNER_BLUEKIT + SHETTY. The reference segments of three automatic players are impure:
  T12.0 is NAVEEN + BEARD, T16.0 is BEARD + NAVEEN, and T8.4 is SHETTY + PARTNER_BLUEKIT. This
  is the F-V6-1 mechanism (a tracker swap V4 does not split), on a clip without the camera cuts
  that made it visible before.
- **Why answers cannot fix them.** A person answers for a whole track segment. A segment that is
  two people can be answered for neither, and the simulated user correctly skips it
  (LABELS_HOLD_TWO_PEOPLE), or refuses to trust a player option whose reference shows two
  people (REFERENCE_HOLDS_TWO_PEOPLE). V6-P's purity analyzer can mark such segments but does
  not split them by design: splitting cost 8 spurious cuts for every 5 real changes
  (`PLAYER_IDENTITY_V6P_*`).
- **What would.** The brief's own ground-truth model already names it: a person should be able
  to mark the transition inside a segment ("label the transition/boundary"). An answer of the
  form "this segment changes person at about frame N" would let the manager split at the
  person's boundary, not at a detector's guess. **Not implemented.** It is the next capability
  this system needs, and G3 cannot pass without it or a better within-shot tracker.

## 2. What is still weak

| # | weakness | evidence |
|---|---|---|
| W1 | **Automatic identity alone recovers nothing after cuts with approved evidence.** E equals V6-P equals V5.1 | compilation IDF1 0.121, 0 of 68 re-identified |
| W2 | **The automatic stage fragments people into extra "players"**, and the person must answer against them | 7 participants for 4 people on `upload_85833c4c32`; the review screen offers Player 1–7 |
| W3 | **Some offered player options are themselves two people** (impure references) | 4 of 15 items skipped on `upload_85833c4c32`; a real person faces the same ambiguity |
| W4 | **Answers raise identity switches on one clip** (8 → 10 at F8) | they assign previously unassigned pieces of a person whose other pieces sit in a different fragment of the same person; no merge, no wrong link, nothing correct made wrong |
| W5 | **Coverage after 8 answers on the hardest clip is 0.36** | about 0.04 of coverage per answer, with precision staying 1.000 |
| W6 | **The review queue offers only the longest 12 segments at a time** | by design (a person's time); the queue refills after each answer |
| W7 | **The jersey-text path (unapproved) still adds coverage that the answers then do not need**; no approved model exists | H = V6-P P1 = 0.454 on the compilation |
| W8 | **No human has answered anything.** Every F number is a simulation from model-made labels | — |
| W9 | **The annotation tool cannot give independent second review** (F-ANN-1) | unchanged; the annotation contract is frozen |

## 3. Development defects found and fixed (disclosed)

Each was found by a test or a measurement, and each is covered by a test that fails without its
fix.

| # | defect | how found | fix | test |
|---|---|---|---|---|
| D1 | One answer **renumbered** the players: the anchored chain sorted after the others by id and founded its player last ("Player 1" became P4) | synthetic F-V5-1 world | a user chain sorts as the within-shot identity it came from | p08 (numbering) |
| D2 | **Cut recovery "off" still linked across cuts**: V4's own cross-scene links survived when the cross-cut stage was skipped | p06 | the resolver always runs; disabled association becomes a suggestion | p06 |
| D3 | **Stitching "off" still bridged gaps**, through V5's within-scene re-association | p07 | within-shot automatic associations become suggestions | p07 |
| D4 | **A rejection was never enforced**: the rejected player's reference belonged to no class | p09 | the rejection resolves to the player that holds the reference segment | p09 |
| D5 | **The feature switches overrode detailed settings** (forced V5.1 mechanisms on) | the V5.1 suite under persistent (t08) | kill-switch semantics: false forces off, true leaves the section in force | p27 |
| D6 | **The dashboard wrote answers to one store and the resolver read another** | end-to-end check | one source of truth: the service passes its store into the configuration | e2e |
| D7 | **An answer could found a new player instead of joining the named one**: the reference was the player's *longest* segment, which can come later than the answered one | end-to-end check on `upload_85833c4c32` (answered T8.5 → P5, not P1) | the reference is the player's **first appearance** | p22b; e2e checks chosen == resulting player |
| D8 | **An answer could strip the named player's own chain**: a suspect reference chain was split and the remainder lost its player (470 correct frames unassigned by one answer) | benchmark F1 on `upload_85833c4c32` ("previously correct now wrong") | a chain holding a reference stays whole; the purity rule applies only to propagation from the answered segment | p08b |
| D9 | **The simulated user read the unresolved manager** and so skipped everything ("answers 0") | benchmark | the oracle reads the resolved manager's segments | — (harness) |
| D10 | **The end-to-end check passed with D7 present**: it checked the source, not the player | review of its output | it now requires the resulting player to equal the chosen one | e2e |

D7 and D8 matter most. They are the two ways an answer could have made identity worse, and
both were invisible to a check that only asked "is the answered segment marked
USER_CONFIRMED?".

## 4. What held

Over every clip and every answer budget, the answers caused:

- 0 cross-team merges;
- 0 new same-team merges;
- 0 cut false merges;
- 0 wrong teammate links;
- 0 previously correct observations made wrong;
- 0 newly assigned wrong observations (on the clip that was checked observation by
  observation).

Contradictory answers are reported, not applied (p12). Revoked answers fall back to automatic
(p13). Ids that no longer exist are stale or remapped, never guessed (p14). Nothing is linked
across videos without a person (p17).
