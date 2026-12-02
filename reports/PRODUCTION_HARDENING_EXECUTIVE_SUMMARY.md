# Production hardening: executive summary

For the project owner. Date: 2026-11-14. Task BADMINTON-PRODUCTION-HARDENING-002. The full
account, with evidence for every statement, is `BADMINTON_PRODUCTION_HARDENING_FINAL.md`.

## The short version

The product is safer to run for one person and is **not yet safe to share**. The pieces a
shared deployment needs now exist and are tested, but four of them wait on you: three small
patches to files that hold your uncommitted work, a real identity provider, a container build,
and a handful of listed permission gaps.

Analytics are more honest, not more accurate. Pages no longer disagree about rallies or show a
false zero. The fixes for hitter attribution, doubles identity and movement distance were
built and measured on synthetic data, and none is switched on. Speed did not improve.

Nothing was enabled or approved. Commercial release stays blocked.

## What changed

| Area | Result |
| --- | --- |
| Dashboard HTML injection | Fixed in every file that could be edited (355 values reviewed in 56 files). 3 exploitable values remain in 2 of your files; patches are ready |
| Simultaneous uploads | The existing function lost every upload at 2, 4 and 8 users. The new path keeps all of them. Your single-user path needs a 7-line patch |
| Sign-in and permissions | A gated entry that refuses everything until an identity provider is configured, with five roles checked on the server. No provider is configured, so sign-in has never run end to end |
| Deployment | Proxy configuration written and checked on paper. No image was built (Docker is not available here) |
| Rally counts | One source for every dashboard page. Two coach services still use the old source |
| Hitter after a missed contact | New module: 0.70 to 0.94 accuracy on the 71% of hits it commits to, "unknown" otherwise. Synthetic. Not wired |
| Doubles identity | Swaps are flagged as uncertain, not corrected. Synthetic. Not wired |
| Movement distance | Still inflated in the product. The best estimator is within 1% to 3% on synthetic paths, but none met all four pre-set criteria, so none was switched on |
| Player naming | The two numbering schemes are documented and tested. Page labels are unchanged pending your choice |
| AI Coach | Wrong routes fixed; unsupported questions are refused. 6 of 13 question families cannot be answered from the records |
| Speed | Unchanged at 3.4 frames per second, about 9 minutes per minute of video. The shuttle model's forward pass is the cost; the best safe change saves 5% |
| Data collection | Recording guide, consent workflow, annotation guidelines, two-annotator procedure and split policy written. None has been used; the consent workflow needs legal review |

## Tests

Full regression on the final tree: 108 of 108 modules, 3,835 passed, 4 failed (the same 4 as
before the round), 0 new. 171 new tests in 11 modules.

One correction worth knowing: the regression runner does not include most coach and dashboard
suites. Running 27 of them by hand found 2 failures this round had caused (removed by
reverting two edits) and 18 that were already failing before the round.

## Decisions for you

1. Apply the three patches in `reports/owner_patches/`.
2. Supply an identity provider, then build and test the container.
3. Allow two pinned tests to be updated so the coach reads the same rally source as the pages.
4. Choose the player label wording.
5. Decide whether to wire the hitter and doubles layers (needs a re-freeze of pinned files).
6. Get legal review of the consent workflow before any recording.
7. Approve or change the provisional performance targets.

## What still blocks real-world validation and release

There is no eligible first-party footage with consent and ground truth, so every accuracy
number is synthetic. No core model is approved for commercial use and licensing is not
cleared. Security has not had a dependency scan, static analysis, a browser test or an
independent review.

## Your work

22 of your 23 modified files are byte-identical to how the round found them. One,
`scripts/contact_stroke_tests.py`, had 11 test modules appended to its list. Nothing was
committed or pushed. The rollback procedure and its drill result are in
`PRODUCTION_HARDENING_ROLLBACK.md`.
