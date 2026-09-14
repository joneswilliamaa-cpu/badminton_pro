# Source Video Acquisition — Report

```
ANNOTATED MATCHES:            102
VIDEO_REFERENCES_PRESENT:      43
VIDEO_REFERENCES_MISSING:      59
VIDEOS_ACCESSIBLE:             43     (measured, not assumed)
VIDEOS_INACCESSIBLE:            0
VIDEOS_NOT_CHECKED:             0
LOCAL_VIDEOS_MATCHED:           0
EXACT_VIDEO_IDENTITIES:         0
REJECTED_VIDEO_IDENTITIES:    102
ACQUISITION_STATUS:           NOT_ATTEMPTED  (all 102)
```

**43 of ShuttleSet's 44 video references resolve and are public. Zero are present
locally, and none was downloaded.**

---

## 1. The distinction this phase established

**A reference that RESOLVES is not a video that is AVAILABLE.**

The previous phase reported the ShuttleSet videos as effectively unobtainable. That was
too strong, and this phase corrects it: **43 of the 44 are public and retrievable in the
ordinary sense**. The blocker is not that the footage does not exist — it is that
acquiring third-party match footage from a platform is a licensing decision belonging to
the repository's owner, not to an automated step.

So the manifest records `ACQUISITION_NOT_ATTEMPTED` on all 102 matches, never
"unavailable". The two would send a reader to different work: one says the footage cannot
be had, the other says nobody has tried and it is your call.

## 2. How the references were checked

**YouTube's public oEmbed endpoint** — a documented API that returns 200 with a title for
a retrievable public video and 404 for one that is private, removed, or absent.

```
no authentication used          no access control bypassed
nothing downloaded              no page scraped
no DRM touched                  no unofficial mirror consulted
```

Every one of the 44 ShuttleSet matches was checked, and each carries the HTTP status that
decided it (`test_03`). This is why `VIDEOS_ACCESSIBLE = 43` is a measurement rather than
an assumption — and why the zero that matters, `LOCAL_VIDEOS_MATCHED = 0`, is also
measured rather than assumed.

```
REFERENCE_PRESENT + ACCESSIBLE      43   http 200, title returned
REFERENCE_MISSING + NOT_APPLICABLE   1   ShuttleSet match id 12 has an empty url
REFERENCE_MISSING + NOT_APPLICABLE  58   every ShuttleSet22 match
```

A missing reference is `NOT_APPLICABLE` for access, never `INACCESSIBLE`: there was
nothing to check, which is a different statement from checking and failing.

## 3. ShuttleSet22 — no reference, and none invented

ShuttleSet22's `match.csv` has no `url` column. **No URL was constructed from a match
name**, and `test_05` scans the service for `youtube.com/watch`, `youtu.be`, `?v=` and
f-string URL construction to keep it that way.

Eight ShuttleSet22 matches share a folder name with a ShuttleSet match, and ShuttleSet has
a URL for those — **the temptation to inherit it is exactly the inference §4 forbids**. It
was not taken, and §5 below explains why doing so would have been wrong for a second
reason.

```
ShuttleSet22 references:  58 MISSING
ShuttleSet22 rows blocked from feature extraction:  52,356
```

## 4. Local video matching — by content, never by name

The project already has content identity: `pipeline_service.store_upload` names an upload
by `sha256(bytes)[:32]`, and `cache_service.video_digest` reads it back. That is reused;
`test_13` walks the AST to confirm this module computes no digest of its own.

**The limitation, reported rather than worked around:** a digest can only be computed over
bytes the project has ingested. No annotated match has been, so **EXACT identity is
unreachable for all 102** — not because the check failed, but because there is nothing to
check against.

What the local videos are:

```
digest prefix          fps      frames   duration   resolution
3df0dca45e088917…   30.034       1,778     59.2 s    1280x720
6cf5c762e49fe077…   29.970      26,287    877.1 s    1280x720
8a92b8d4b5684  5d…   30.000       1,281     42.7 s     720x1280
c3b748e38dc38936…   30.001      39,400   1313.3 s   1920x1080
ea675ebaca6c1b95…   30.001         772     25.7 s    1280x720
```

Measured with `pipeline_service.validate_video`, which records
`frame_count_provenance: DECLARED_BY_CONTAINER` — the container's own claim, often wrong
on a trimmed file, and not verified by decoding every frame.

**All 102 matches are REJECTED on evidence, not on a name.** ShuttleSet matches are
declared 34–83 minutes and ShuttleSet22's 34–93; the longest local video is 21.9 minutes.
A file shorter than the match it claims to be is not that match. The rejection carries the
numbers (`test_11`).

Two videos of equal length are still not the same video, so duration **rejects and never
accepts**.

## 5. The finding: eight matches are in both datasets

While keying the reference probe I gave ShuttleSet's URL to eight ShuttleSet22 matches and
the accessible count read 51 where 43 had been probed. The cause is worth more than the
bug:

**Eight match folder names appear in BOTH ShuttleSet and ShuttleSet22, with identical
per-stroke content — 6,901 strokes.** Same rally, same ball_round, same frame_num, same
type; the files differ only in numeric formatting (`1.0` versus `1`).

```
Anders_Antonsen_Viktor_Axelsen_HSBC_BWF_WORLD_TOUR_FINALS_2020_Finals          895
Anthony_Sinisuka_Ginting_Lee_Zii_Jia_HSBC_BWF_WORLD_TOUR_FINALS_2020_QF        815
Anthony_Sinisuka_Ginting_Rasmus_Gemke_YONEX_Thailand_Open_2021_QF            1,127
Carolina_Marin_An_Se_Young_HSBC_BWF_WORLD_TOUR_FINALS_2020_QF                  814
Carolina_Marin_Pornpawee_Chochuwong_HSBC_BWF_WORLD_TOUR_FINALS_2020_SF         577
Ng_Ka_Long_Angus_Kidambi_Srikanth_HSBC_BWF_WORLD_TOUR_FINALS_2020_QF         1,200
Ng_Ka_Long_Angus_Lee_Cheuk_Yiu_YONEX_Thailand_Open_2021_QF                     829
Pusarla_V._Sindhu_Pornpawee_Chochuwong_HSBC_BWF_WORLD_TOUR_FINALS_2020_QF      644
```

**This breaks the split I built last phase.** That plan keyed partitions on
`dataset:match`, which treats the eight as sixteen distinct matches — so one copy could
land in TRAIN and the other in TEST. **The dataset prefix created the leakage it was meant
to prevent.**

Repaired: every duplicated match now carries a shared `partition_key` so both copies
travel together, and `STROKE_TRAINING_MATRIX_MANIFEST.json` gained a
`match_name_overlaps` check that the old plan would have failed. `test_36` asserts no
match **name** appears in two partitions.

```
TRAIN       63 matches   57 partition keys
VALIDATION  20 matches   19 partition keys
TEST        19 matches   18 partition keys
match-name overlaps: 0 / 0 / 0
```

## 6. BadmintonDB

`INTEGRATED = NO`, unchanged. Its nine matches are referenced as YouTube links in its
README and no video is distributed. It is not in the video manifest at all (`test_38`),
because integrating it would mean putting rows into a matrix that the previous phase
established cannot accept them — its labels carry the FOREHAND/BACKHAND axis this project
has BLOCKED.

## 7. What the seven gates say

```
VIDEO_AVAILABLE              no    43 references resolve; 0 present locally
VIDEO_IDENTITY_VERIFIED      no    no digest exists for a video never ingested
FRAME_ALIGNMENT_EXACT        no    frame base UNKNOWN, tolerance NOT_CONFIGURED
CONTACT_EVENT_MATCHED        no    the pipeline has not run on any source video
FEATURE_EXTRACTION_POSSIBLE  no    no contact events, so no feature vector
DOMAIN_MAPPING_APPROVED      no    0 eligible reviewers registered
TRAINING_ELIGIBLE            no    every gate above must hold
```

First failing gate: **VIDEO_AVAILABLE**.

They are reported separately because §16's example is precisely the situation this layer
exists to make visible — a video could be present and exactly aligned while the mapping is
still unapproved, and `TRAINING_ELIGIBLE` would still be NO.

## 8. Frame numbering — still UNKNOWN, still not guessed

```
dataset        frame field   base       offset          fps source
ShuttleSet     frame_num     UNKNOWN    NOT_ESTABLISHED  NOT_STATED
ShuttleSet22   frame_num     UNKNOWN    NOT_ESTABLISHED  NOT_STATED
```

No set file in either dataset begins at 0 or 1 — the smallest observed first frames are
1,874 and 186 — so the data cannot settle the base. The published field list defines
`frame_num` as `sec * fps` without giving fps or an origin.

`test_18` walks the AST of `frame_convention` and fails on **any** integer constant, so no
offset can be introduced there even by accident. A one-frame convention error is a
one-frame error on every stroke in an 88,840-stroke corpus.

## 9. What would change these numbers

1. **A locally available copy of a source video**, obtained by whatever means the owner
   judges appropriate. Put it through the normal upload path and its content digest
   becomes available like any other video — at which point `identify()` can return EXACT,
   and `test_10` already proves that path works.
2. **The frame convention established** from an authoritative source, or measured against
   a video once one is present.
3. **An approved alignment tolerance**, which needs an annotation protocol first.
4. **A registered badminton domain reviewer** for the mapping — independent of all of the
   above.

The first is the only one that unblocks the first gate, and it is not a technical problem.
