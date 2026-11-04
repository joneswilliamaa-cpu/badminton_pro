# Video rights acquisition report

**Audited 2026-09-26. 23 candidates searched and licence-verified. 0 are production eligible,
so nothing was downloaded.**

```
TOTAL CANDIDATES            23
RIGHTS_CLEARED               0
LICENSE_BLOCKED              2
NEEDS_HUMAN_RIGHTS_REVIEW   21
DOWNLOADED                   0
```

**Tests: 355 passed, 0 failed.**

---

## The finding that governs everything else

Searching harder for openly-licensed footage **cannot** solve this, and the reason is in the
licence text rather than in any gap in the search:

> **CC BY 4.0 §2(b)(1):** *"Moral rights, such as the right of integrity, are not licensed under
> this Public License, **nor are publicity, privacy, and/or other similar personality
> rights**"*
> **§1(7):** the Licensed Rights are *"limited to all Copyright and Similar Rights"*

**A copyright licence is not a consent form.** No CC licence — CC0 included — conveys the
depicted players' personality rights. So for footage of identifiable players destined for
commercial deployment, criterion 5 cannot be satisfied by *any* licence, only by the
participants themselves.

That is the same criterion that blocks the five local videos. It is not a property of a
particular file, and it is therefore not escapable by acquiring a different one. **Participant
consent is the binding constraint on every acquisition route.**

The corollary is uncomfortable but worth stating: the only badminton footage where criterion 5
is cleanly satisfiable is footage where the project obtains consent at recording time.

## 1. Search methodology

Licence first, download never. For each candidate: record the source URL → identify the licence
→ **open the authoritative licence page** → verify commercial use → verify derivatives → check
explicitly for ML/dataset clauses → assess participant rights → and only then consider download.
No file was downloaded, because no candidate passed.

Searches run across the nine classes and the licence vocabulary: `badminton CC0 video`,
`badminton public domain video`, `badminton Creative Commons commercial use`, plus
platform-scoped sweeps of Wikimedia Commons, Internet Archive, Pixabay, Pexels and Coverr.

Per-file licences for Commons candidates came from the **Commons API `extmetadata`**, not from
page scraping — `LicenseShortName`, `UsageTerms`, `Artist`, `Credit` and the category list for
each file.

### Statuses are derived, never typed in

Every `final_status` in `config/video_source_licenses.json` is **computed** by `evaluate()` from
the recorded licence facts. A hand-written `RIGHTS_CLEARED` is exactly the failure this pipeline
exists to prevent.

**That design caught my own error.** I had recorded `identifiable_players: false` for a Czech
talk show — plainly wrong, a talk show is nothing but identifiable people. The derivation
promoted it to `RIGHTS_CLEARED`, which was visibly absurd, and the absurdity is what exposed the
bad datum. Had the status been asserted by hand the error would have sat in the data unchallenged.
Two fixes followed: the datum was corrected, and **content suitability became an independent
bar** — a talk show, a ceremony, a different sport or incidental recreational footage can never
be production eligible however clean its licence.

## 2. Sources searched

| source | outcome |
|---|---|
| **Wikimedia Commons** | 20 badminton videos found, each with a verified per-file licence. The most productive source by far |
| **Pixabay** | licence read; library-level determination |
| **Pexels** | licence read; library-level determination |
| **Coverr** | licence read; **blocked on its own words** |
| **Internet Archive** | rights page read; the Archive disclaims copyright accuracy. Badminton results were books and magazines, not match video |
| Pond5, Storyblocks, Vecteezy, Vista | commercial stock libraries, not open-licence sources; not pursued |
| YouTube / BWF TV / broadcasts / social platforms | excluded by the brief absent explicit rights evidence. Relevant below — two Commons files are YouTube re-uploads |

## 3. The two hard blocks

### Coverr — prohibited in terms

> *"Using videos or music from Coverr.co for **training AI algorithms, creating AI models, or as
> a dataset in any form**"* is not permitted.

Search summaries described this library as *"cleared for ads, client projects, websites and
social posts"* with *"no attribution required"* — which reads as maximally permissive. It forbids
precisely the one use this project needs. **This is the case that vindicates reading licences
instead of inferring from tone.** Coverr also states model releases exist but are **not** provided
to users.

### Internet Archive — the host declines to vouch

> *"does not make guarantees as to the copyright status of items and cannot guarantee information
> posted regarding copyright or other intellectual property rights."*

Licences are entered by uploaders and are not verified. An uploader assertion the host explicitly
refuses to stand behind is not rights evidence.

## 4. Silence is not permission

| platform | commercial | derivatives | **ML training** | participant rights |
|---|---|---|---|---|
| Pixabay Content License | yes* | yes | **not mentioned → `UNKNOWN`** | disclaimed: *"your responsibility to check whether you require the consent of a third party"* |
| Pexels License | yes | yes | **not mentioned → `UNKNOWN`** | no model release granted |

\* both forbid standalone redistribution, which also makes third-party annotation upload
`UNKNOWN`.

Neither is CC0, despite a search summary calling Pixabay *"true CC0 public domain"*. Both are
bespoke platform licences. Per the brief, absence of a restriction is never a PASS.

## 5. Licence laundering — two Commons files, and the distinction between them

Commons hosting is not a rights guarantee; the uploader supplies the tag. Two files are YouTube
re-uploads, and Commons' own metadata separates them sharply:

| file | Commons category | weight |
|---|---|---|
| `web_0001`–`web_0003` Битва Корпорацій | **"License reviewed by YouTubeReviewBot"** | a bot **verified** the source carried CC BY at upload |
| `web_0005` Wang Zhiyi, China Open 2025 | **"License review needed (video)"** | *"has not yet been reviewed... to confirm that the above license is valid"* |

`web_0005` is BWF World Tour tournament footage carrying a CC BY tag applied by a channel very
unlikely to hold broadcast rights, re-uploaded by a third party, unverified. The tag is
downstream of the rights, not evidence of them — consistent with this project's existing BWF
determinations. Its `rights_owner_or_rights_basis` derives to `UNKNOWN`, and a test pins that an
unverified tag can never produce a `PASS` basis.

## 6. Candidate inventory

### Best technical candidates — 1080p, minutes of real match play

| id | title | licence | duration | resolution | status |
|---|---|---|---|---|---|
| `web_0001` | Битва Корпорацій, badminton, Nova Poshta v Biscuit-Chocolate (women) | CC BY 3.0 ✔reviewed | 858.7 s | 1920×1080 | review |
| `web_0002` | same league, men's tie | CC BY 3.0 ✔reviewed | 519.4 s | 1920×1080 | review |
| `web_0003` | same league, v Turboatom (men) | CC BY 3.0 ✔reviewed | 438.7 s | 1920×1080 | review |
| `web_0004` | Kaja Stanković championship point — **filmed by the club itself** | CC BY 3.0 | 32.5 s | 1920×1080 | review |

**~30 minutes of 1080p amateur corporate-league badminton with a bot-verified CC BY licence.**
Criteria 1–4 pass. Only participant consent is open. This is the strongest openly-licensed
badminton footage located anywhere in the search, and `web_0004` is notable for being
club-authored — the copyright author is plausibly first-party.

### Broadcast and news uploads

| id | title | licence | duration | resolution | note |
|---|---|---|---|---|---|
| `web_0005` | Wang Zhiyi, China Open 2025 | CC BY 3.0 **unreviewed** | 505.8 s | 1920×1080 | laundering risk (§5) |
| `web_0006` | Sport en France, Qi Xuefei feature | CC BY 3.0 | 645.2 s | **3840×2160** | 4K but an interview feature; low stroke yield |
| `web_0007` | China News Service, Fuzhou Open report | CC BY 3.0 | 180.4 s | 1920×1080 | news cutting defeats 31-frame windows |

### Strong licence, unusable footage

| id | title | licence | duration | resolution | why not |
|---|---|---|---|---|---|
| `web_0008` | Badminton in school, 2009 | **CC0 + own work** | 59.9 s | **320×240** | best copyright position of all; shuttle is a few pixels, and it shows **children** |
| `web_0009` | BIM badminton | CC0 | **2.6 s** | 1440×1440 | ~79 frames total |
| `web_0010` | **Demonstratie badminton (1932)** | **Public Domain** | 96.0 s | 720×576 | see below |
| `web_0011` | Jeugdkampioenschap badminton | CC BY-SA 3.0 nl | 91.3 s | 384×288 | resolution; **minors** |
| `web_0012` | Polygoon newsreel week 592 | CC BY-SA 3.0 nl | 73.6 s | 352×288 | badminton incidental |
| `web_0013` | New student sports centre | CC BY-SA 3.0 nl | 73.6 s | 320×240 | badminton incidental |
| `web_0014` | EuroGames Bern 2023 | CC BY-SA 4.0 | 96.9 s | 619×464 | real play, sub-720p |
| `web_0015` | EuroGames Bern 2023 (2) | CC BY-SA 4.0 | 25.6 s | 619×464 | as above |

**`web_0010` is the one candidate where consent is structurally different.** A 1932 newsreel: the
participants are near-certainly long deceased, so personality rights have *lapsed* rather than
merely being unobtained. It is the only candidate where criterion 5 is arguably moot. Against it:
720×576 monochrome SD, and 1932 technique and equipment may not map onto the modern nine classes.
Recorded for human review, not auto-passed — whether those rights have expired is a legal
judgement for a person.

### Matched the query, not the requirement

| id | title | defect |
|---|---|---|
| `web_0016` | Ball Badminton — CC BY 3.0, **1280×720** | **wrong sport.** Ball badminton is five-a-side with a wool ball. 720p and CC BY would otherwise qualify it, which is exactly why the title was not taken at face value |
| `web_0017` | Huldiging Special Olympics | a civic ceremony, not play; depicts people with intellectual disabilities, so consent requirements are heightened |
| `web_0018` | Show Jana Krause | a Czech talk show — the record that exposed my own data error (§1) |
| `web_0019` | LBJ Library home movie | incidental recreational play, no court or rally structure |

### Source-level determinations

| id | source | licence | status |
|---|---|---|---|
| `web_0020` | Pixabay library | Pixabay Content License | review — ML silent |
| `web_0021` | Pexels library | Pexels License | review — ML silent |
| `web_0022` | Coverr library | Coverr License | **`LICENSE_BLOCKED`** — AI training prohibited |
| `web_0023` | Internet Archive | `UNKNOWN` | **`LICENSE_BLOCKED`** — host disclaims |

## 7. Technical metadata

Duration, resolution, codec and MIME come from the Commons API for all 20 Commons files.

**`fps` is `null` for every record**, and that is deliberate: no file was downloaded, and Commons
`extmetadata` does not publish frame rate. Reporting a frame rate here would be a fabricated
measurement. The full technical audit in §9 of the brief — codec, pixel format, decode success,
camera angle, shuttle visibility — **requires the file**, so it runs after clearance, not before.

Against the preferences: 6 candidates are ≥1080p, 1 is 4K, and **8 of 20 Commons files are below
720p** — the Dutch institutional newsreels and the CC0 school clip in particular. Only `web_0001`
–`web_0003` combine adequate resolution with sustained match play.

## 8. Potential stroke coverage — hints, not labels

These are **search hints for a human reviewer**, never ground truth. No stroke was labelled and
no footage was decoded.

| class | LIKELY | POSSIBLE | NOT_OBSERVED |
|---|---|---|---|
| Smash | 4 | 12 | 7 |
| Drop | 4 | 10 | 9 |
| Clear | 4 | 12 | 7 |
| Drive | 4 | 12 | 7 |
| Lift | 4 | 9 | 10 |
| Net Shot | 4 | 10 | 9 |
| **High Serve** | **1** | **10** | **12** |
| **Flick Serve** | **1** | **6** | **16** |
| **Low Serve** | **1** | **10** | **12** |

The serve subtypes remain the scarcest, exactly as in every earlier phase. `Flick Serve` is the
rarest: it appears as even *potentially* present in only 7 of 23 candidates. Nothing here would
produce a balanced nine-class dataset.

**No generic `Serve` was mapped to a subtype.** A test refuses `serve`, `Serve` and
`generic_serve` from the production taxonomy, along with `block`, `push`, `press`, `net_kill`,
`Ambiguous`, `unlabeled` and `unknown`.

## 9. Player and session diversity

| | |
|---|---|
| rights-cleared source videos | **0** |
| unique players | **0** measurable — requires decode |
| unique matches/sessions | 4 distinct events among the plausible candidates (one Ukrainian league date, one Slovenian final, two EuroGames clips) |
| camera angles | not measurable without decode |
| **player-independent split** | **`NOT_POSSIBLE`** |
| **match-independent split** | **`NOT_POSSIBLE`** |

Both are `NOT_POSSIBLE` on 0 cleared videos — a split needs ≥3 sources, and there are none. Even
if `web_0001`–`web_0003` cleared, they are **one league on one date**, so they would likely share
players across all three files; that would be match-disjoint at best and **not** player-disjoint.
No player independence is claimed.

## 10. Rejected sources and reasons

| reason | count |
|---|---|
| participant consent not established (no licence conveys it) | **21** |
| explicit AI-training prohibition | 1 |
| host disclaims licence accuracy | 1 |
| ML/deployment permission silent in licence | 2 |
| unverified third-party licence tag | 1 |
| share-alike leaves deployment unsettled | 5 |
| below 720p | 8 |
| content is not badminton match play | 4 |
| minors visible without guardian consent | 2 |
| too short for meaningful windows | 1 |

Rows overlap — most candidates fail several ways. The universal one is the first.

## 11. Integration with the existing rights gate

All 23 are folded into `config/stroke_video_rights_registry.json` under
`web_acquisition_candidates`, carried in their own section rather than merged into `videos`
because **every one has `sha256: null`** — nothing was downloaded. The annotation queue resolves
rights by digest, so a candidate becomes reachable only once it is both cleared **and**
downloaded, in that order.

**Nothing was weakened.** The five local videos are unchanged: 0 cleared, V1/V2 still
`LICENSE_BLOCKED`, `declarations: []`, `declaration_state: EMPTY`, consent still `NO`. Tests
assert BWF footage remains blocked and that a blocked registry entry cannot enter the queue.

## 12. Tests

| suite | result |
|---|---|
| **`tests/test_video_acquisition.py`** | **68 passed, 0 failed** (new) |
| `tests/test_footage_rights_gate.py` | 93 passed, 0 failed |
| `tests/test_roboflow_annotation_batch.py` | 24 passed, 0 failed |
| `tests/test_manual_annotation.py` | 26 passed, 0 failed |
| `tests/test_production_dataset.py` | 20 passed, 0 failed |
| `tests/test_temporal_stroke_classifier.py` | 35 passed, 0 failed |
| `tests/test_serve_annotation_gate.py` | 20 passed, 0 failed |
| **total** | **286 passed, 0 failed** |

All 20 §22 cases are covered. **No existing test was weakened.** Each refusal has a passing
partner — case 4b constructs a CC0 video with nobody identifiable and confirms it **does** reach
`RIGHTS_CLEARED`, which proves the derivation can clear a video rather than merely refusing
everything.

## 13. Unresolved rights issues

1. **Participant consent on 21 candidates.** The binding issue. No licence conveys it.
2. **Share-alike and the model.** Whether a model trained on CC BY-SA footage is an "adaptation"
   requiring CC BY-SA release is unsettled. Recorded `UNKNOWN` for deployment on 5 candidates
   rather than guessed. Getting it wrong would oblige us to licence the production model under
   CC BY-SA.
3. **Territorial scope of `web_0010`.** "Public domain in its country of origin" is not
   automatically public domain elsewhere.
4. **Attribution mechanics.** CC BY requires attribution to survive into derivatives, including a
   training corpus and arguably a deployed model. No attribution mechanism exists in the pipeline.
5. **`web_0005`'s unverified tag** should be treated as blocked in practice.
6. **Minors** in `web_0008` and `web_0011`; **vulnerable participants** in `web_0017`.

## 13a. PHASE 3 — closing the participant-rights gap

**Updated 2026-09-26.** Broad open-licence searching is **no longer the primary strategy**, and
this section records why, plus what replaced it.

### Why searching further cannot work

The constraint is not that the right video has yet to be found. It is that **the thing missing
from every candidate is not something a licence can supply.** 21 of 23 candidates fail on exactly
one criterion — participant consent — and CC BY 4.0 §2(b)(1) excludes publicity, privacy and
personality rights from the copyright grant by design. A better search returns more videos with
the same gap.

So the objective changed from *find another video* to **obtain documented authorization for an
identifiable source.**

### The gap is now modelled in code, not just described

`participant_consent()` in `scripts/audit_video_source_licenses.py` resolves criterion 5, and its
value is in what it refuses:

| what you have | criterion 5 | recorded basis |
|---|---|---|
| CC0, public domain, CC BY, CC BY-SA | `UNKNOWN` | `NO_PARTICIPANT_AUTHORIZATION_ON_FILE` |
| uploader grants **every** copyright permission | `UNKNOWN` | `UPLOADER_PERMISSION_IS_A_COPYRIGHT_GRANT_AND_DOES_NOT_REACH_PARTICIPANT_RIGHTS` |
| organizer grants permission | `UNKNOWN` | `ORGANIZER_PERMISSION_WITHOUT_DOCUMENTED_AUTHORITY_OVER_PARTICIPANT_RIGHTS` |
| organizer grants **and** documents authority to bind participants, full scope | **`PASS`** | `ORGANIZER_WITH_DOCUMENTED_AUTHORITY_TO_BIND_PARTICIPANTS` |
| each participant signs, full scope | **`PASS`** | `DOCUMENTED_PARTICIPANT_CONSENT` |
| any of the above at partial scope | `UNKNOWN` | names the uncovered scopes |

Copyright and personality rights are held by different people, so the most generous copyright
grant imaginable leaves criterion 5 exactly where it started. The uploader row is the one that
matters most in practice, because a friendly yes from `savinkins` is the easiest thing to
over-read.

**And criteria passing is still not clearance.** All five `PASS` yields
`eligible_for_clearance: true` with status `NEEDS_HUMAN_RIGHTS_REVIEW`. `RIGHTS_CLEARED` requires
a `human_rights_signoff` naming a reviewer — the criteria are a checklist, and a checklist is not
an authority. No reviewer currently registered holds rights scope, so that role needs filling.

### Route A (primary) — first-party recording

Does not depend on anyone replying, and is the only route that also produces `High Serve`,
`Flick Serve` and `Low Serve`, which no rights-viable source contains.

- **`config/first_party_recording_consent.json`** — the declaration schema. **`declarations: []`,
  `declaration_status: EMPTY`.** No value was invented. Consent is recorded **per person**, not as
  a count, because withdrawal is per person. Lists 10 things consent may never be derived from,
  including project ownership of the camera and the footage.
- **`docs/FIRST_PARTY_BADMINTON_VIDEO_CONSENT_TEMPLATE.md`** — a 13-item consent form covering
  recording through commercial deployment, each separately initialled and declinable. Marked a
  template, not legal advice, with an explicit instruction to have it reviewed for the recording
  jurisdiction. It states the real limit on withdrawal plainly: a model already trained cannot
  have one person's contribution reliably removed, so withdrawal governs future training. Minors
  require a guardian signature.

### Route B (bounded) — the three Ukrainian league videos

- **`docs/VIDEO_RIGHTS_PERMISSION_REQUEST.md`** — two drafts, because two parties hold different
  things: `savinkins` holds copyright, and only the league or the players can speak to participant
  rights. Covers requirements A–I. Includes what each possible answer actually achieves, so a
  partial yes is not mistaken for a full one.

**Nothing was sent.** No message was transmitted, no contact made, no automated sending
configured. Both recipients are Ukrainian and the drafts carry an instruction to translate via a
native speaker rather than machine translation, naming the phrases most likely to be blurred.

### Unresolved requirements, exactly

For `web_0001`–`web_0003`, all of the following are still required:

1. `savinkins` confirms rights ownership and grants ML training, commercial training, commercial
   deployment, frame extraction, dataset storage and third-party processing
2. **either** the league documents authority to bind participants, **or** each player signs
3. a named reviewer with rights scope signs off
4. the CC BY-SA share-alike question does not apply here (these are CC BY), but attribution must
   survive into the corpus and arguably the model — no attribution mechanism exists yet

Until 1–3 are all satisfied, these three stay `NEEDS_HUMAN_RIGHTS_REVIEW`. **They were not
changed.**

### Nothing was fabricated

`declarations: []` · `first_party_recording_consent.json` EMPTY · consent still `NO` · V1/V2 still
`LICENSE_BLOCKED` · BFMD-derived material still blocked · no `data/raw/licensed/` directory ·
taxonomy `production_9_class_v1` unchanged · no training, no checkpoint · `src/stroke/model.py`,
`feature_builder.py` and `stroke_annotation_service.py` untouched.

Coverage figures come from the machine-readable audit, not from re-estimation — a test asserts
Smash is 4 LIKELY / 12 POSSIBLE and Flick Serve is potentially present in 7 of 23, so the
hand-estimation error corrected earlier cannot recur silently.

## 14. Recommended next actions

**1. Record first-party footage under `config/serve_collection_protocol.json`.** This is the
recommendation, and §1 is why: consent cannot be acquired by finding a better file. A session the
project records, with written consent captured at the time, is the only route that satisfies all
five criteria — and the only one that produces `High Serve`, `Flick Serve` and `Low Serve`, which
no rights-viable source contains. The protocol already specifies 30 fps, ≥1280×720, fixed tripod,
shuttle visible ≥15 frames after contact, both service courts, ≥8 players, ≥4 sessions, ≥2 camera
positions, written commercial consent.

**2. If open footage is still wanted, pursue `web_0001`–`web_0003`.** ~30 minutes of 1080p match
play with a bot-verified CC BY licence, criteria 1–4 passing. Contact the uploader `savinkins` and
the organisers of Битва Корпорацій for participant consent. That is a real, bounded ask with a
named counterparty — unlike BWF.

**3. Ask a lawyer the share-alike question** before building anything on CC BY-SA footage.

**4. Treat `web_0010` (1932) as a genuine curiosity worth a decision.** If a human accepts that
personality rights have expired, it becomes the only candidate passing all five criteria. It is SD
monochrome and its technique is archaic, so it would not carry a production dataset — but it would
be the project's first genuinely rights-clean badminton footage, and useful for testing the
annotation path end to end.

**Do not** pursue: Coverr (prohibited), Internet Archive without per-item review, `web_0005`, or
any further broadcast footage.

---

## Final status

```
TOTAL CANDIDATES              23
RIGHTS_CLEARED                 0
LICENSE_BLOCKED                2
NEEDS_HUMAN_RIGHTS_REVIEW     21

RIGHTS-CLEARED FOOTAGE     0 min    (0 files downloaded)
TECHNICALLY VALID          0        (technical audit requires the file; it runs after clearance)

POTENTIAL COVERAGE (hints, not labels)
  Smash        4 LIKELY / 12 POSSIBLE
  Drop         4 LIKELY / 10 POSSIBLE
  Clear        4 LIKELY / 12 POSSIBLE
  Drive        4 LIKELY / 12 POSSIBLE
  Lift         4 LIKELY /  9 POSSIBLE
  Net Shot     4 LIKELY / 10 POSSIBLE
  High Serve   1 LIKELY / 10 POSSIBLE
  Flick Serve  1 LIKELY /  6 POSSIBLE      <- scarcest
  Low Serve    1 LIKELY / 10 POSSIBLE
```

```
RIGHTS-CLEARED PRODUCTION VIDEOS:  0
```

**No video satisfies the production rights criteria.** No eligibility was manufactured, no
registry entry was changed to make a video pass, and the dataset is **not** production ready. That
number changes only when documented authorization actually exists — not to unblock the pipeline.

**Phase 3 deliverables, all with empty/unsigned state:**

| file | state |
|---|---|
| `config/first_party_recording_consent.json` | `declarations: []`, `EMPTY` |
| `docs/FIRST_PARTY_BADMINTON_VIDEO_CONSENT_TEMPLATE.md` | template, unsigned |
| `docs/VIDEO_RIGHTS_PERMISSION_REQUEST.md` | drafts, **nothing sent** |

**Recommended next step: record first-party footage with written participant consent.** Every
other route ends at the same criterion, and that route does not depend on anyone replying.
