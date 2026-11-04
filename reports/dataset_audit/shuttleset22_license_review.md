# ShuttleSet22 — source and licence review

Reviewed 2026-09-16, before any dataset file was downloaded.

## Source

| field | value |
|---|---|
| repository | https://github.com/wywyWang/CoachAI-Projects |
| dataset path | `CoachAI-Challenge-IJCAI2023/ShuttleSet22` |
| revision at fetch | `45517f7d4cb936b03f3eabf939cc7959d39226fe` (HEAD of `main`, via `git ls-remote`) |
| paper | ShuttleSet22, arXiv:2306.15664 (IT4PSS @ IJCAI-23) |
| publisher | Advanced Database System Laboratory, NYCU |

## Licence

**MIT License, Copyright (c) 2022 Wei-Yao Wang** — retrieved from `/LICENSE` at the
repository root (HTTP 200). The text is the unmodified MIT template.

| question | answer |
|---|---|
| academic research permitted | **yes** — MIT grants use without restriction |
| local model development permitted | **yes** |
| commercial use permitted | **yes**, under MIT |
| redistribution permitted | **yes**, with the notice retained |
| attribution required | the licence requires the copyright and permission notice in copies; the README additionally **requests citation** |

## Attribution

The ShuttleSet22 README asks that users cite the paper. BibTeX is published at
`CITATIONS.bib` in the repository root. Any publication or release derived from this data
should cite ShuttleSet22 (Wang, Du, Peng) and, since ShuttleSet22 extends it,
ShuttleSet (Wang, Huang, Ik, Peng).

## Recorded uncertainty

Two things are **not** established, and are recorded rather than resolved:

1. **The MIT licence sits at the repository root and names "the Software".** It is the
   only licence in the repository and the annotation CSVs ship inside it, so it is the
   applicable grant on the evidence available. Whether the authors intend MIT to cover
   the *data* specifically, as distinct from the code, is not separately stated anywhere
   that was fetched. No dataset-specific licence file exists.
2. **The GitHub API was unavailable** (HTTP 403, unauthenticated rate limit), so
   GitHub's own detected-licence field could not be read as a second source. The
   revision was obtained with `git ls-remote` instead.

Neither point blocks the intended use. Both are stated so that a later reader does not
mistake a single-source reading for a legal opinion.

## Underlying video

No video was downloaded, and ShuttleSet22's `match.csv` has **no `url` column at all** —
verified, not assumed. Acquiring broadcast footage is a separate licensing question and
is not covered by this review.
