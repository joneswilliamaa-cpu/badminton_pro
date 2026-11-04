# Player identity: same-kit teammates

The hardest case in this footage, and the only one that has ever produced a wrong identity in
this project. Sources: `production_selection.json`, `purity_probe*.json`,
`purity_benchmark.json`, `v6_reid_benchmark.json`, and the V5.1 same-kit analysis.

All labels are **model-made**.

---

## 1. Why same-kit is the whole problem

Doubles partners wear the same shirt, the same shorts and often the same shoes. Every
appearance channel the system has was built to tell *teams* apart, and across a camera cut it
does that almost perfectly while failing on teammates:

| comparison | shirt AUC across a cut |
|---|---|
| cross-team | 0.983 – 1.000 |
| **same-kit teammates** | **0.56 – 0.69** (best local model: 0.686) |

Every wrong identity this project has measured — V5's 8 teammate swaps, V6's 2 — is between
same-kit teammates. **Cross-team merges have been 0 in every arm of every phase.**

---

## 2. Two different same-kit questions, with opposite answers

The production phase found that "appearance cannot separate teammates" is true of one
comparison and false of another.

| question | comparison | measured separation |
|---|---|---|
| Is this post-cut chain teammate A or teammate B? | one chain's mean against a player's **gallery**, across a cut, different shot/lighting/scale | shirt AUC **0.56** |
| Did the person inside this track change at frame *f*? | two windows **45 frames apart**, same shot, same lighting, same scale | lower body AUC **0.910 / 0.959**, shirt **0.860 / 0.935** |

The channel is identical. The *comparison* is what destroys or preserves the signal. That is
the single technical insight the production candidate is built on: a local purity check can see
a same-kit identity change that the cross-cut matcher provably cannot.

It is also why the purity component is not a back door to same-kit identity. It can say "the
person here changed"; it still cannot say **who** either person is.

---

## 3. What protects a same-kit decision today

Layered, and every layer is still in force under the candidate:

1. **The cross-team guard** (`min_cross_cut_appearance` 0.80) refuses a link whose shirt
   similarity is below the no-resemblance floor. It cannot separate teammates — that is the
   definition of same-kit — so two teammates are precisely the pair it lets through.
2. **V5.1 same-kit protection**: a decision between same-kit players needs the chain's **own**
   appearance-type margin over every competing teammate. Pose, history, court half and the
   new-player column cannot create that margin. Otherwise
   `SAME_KIT_CONFLICT_UNRESOLVED` → uncertain.
3. **Identity inertia and switch cost**: moving an identity away from the player the same raw
   track carried costs `switch_margin` 0.0641.
4. **Temporal confirmation**: most 30-frame windows must favour the assigned player.
5. **Gallery protection**: no write from an exclusion, none from the frames right after a cut,
   none from a chain closer to a teammate than to itself.
6. **NEW — the purity gate**: a chain whose purity is not positively established may not supply
   a jersey name in either direction, and may not anchor a same-kit exclusion.

Layer 6 is what F-V6-1 needed. Layers 1–5 all assume the chain is one person; none of them
checks.

---

## 4. Measured same-kit outcomes

`heldout_compilation_560` — doubles, 19 cuts, both teams in matching kit:

| | same-kit IDF1 | same-kit coverage | **teammate swaps** | same-team merges | cross-team |
|---|---|---|---|---|---|
| V5 | 0.550 | 0.563 | **8** | 4 | 0 |
| V5.1 | 0.121 | 0.064 | 0 | 0 | 0 |
| V6 shipped | 0.121 | 0.064 | 0 | 0 | 0 |
| **V6_D** | 0.571 | 0.432 | **2** | 1 | 0 |
| **P1 (candidate)** | **0.454** | **0.298** | **0** | **0** | **0** |

`upload_85833c4c32` — doubles, 11 cuts: every arm from V5 onwards has 0 teammate swaps and 4
same-team merges, including the candidate. The 4 merges are within-shot V4 merges, not cross-cut
links.

`heldout_ashith_1000` (validation) — doubles: 0 swaps, 0 merges, every arm.

**The candidate is the first configuration to reach non-trivial same-kit coverage with zero
teammate swaps.** V5.1's zero is zero out of zero links; the candidate makes links and gets
them right.

---

## 5. What still cannot be done

- **No model separates same-kit teammates.** The best local embedding reaches 0.686 AUC and
  7% TAR at 1% FAR; none is ReID-trained, none is approved, and none was downloaded. The
  benchmark confirms it operationally: adding the embedding (P2) made the compilation
  *worse* than jersey alone (0.436 vs 0.454).
- **The printed name is the only evidence that names a person**, and it is readable only for
  back-facing, near-court players. On the compilation one team's two founding chains have no
  readable name at all, which is why candidate coverage stops at 0.298 rather than going
  higher.
- **Purity recall is 0.50 / 0.36.** Half the within-track same-kit changes are not detected, and
  one of F-V6-1's two swaps is invisible to appearance entirely.
- **No human has checked any of this.** Two jersey reads recorded in the V6 phase contradict the
  model-made labels, so on those observations the labels are the thing that is wrong — and
  until two scoped reviewers exist, no metric here can settle it.
