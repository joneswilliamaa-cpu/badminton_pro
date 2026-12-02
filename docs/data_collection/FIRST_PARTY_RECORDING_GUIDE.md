# First-party recording guide

For whoever organises and films a recording session. It covers what to film, how to set up the
camera, and what to write down. It does not authorise any recording: permission comes from the
people being filmed and from the venue, through the workflow in
`CONSENT_AND_RIGHTS_WORKFLOW.md`. Do that first.

**Status:** a specification. No session has been recorded with it. The camera numbers below
are starting values chosen from how the current models were built; none has been validated on
first-party footage, because none exists yet.

## 1. Before the day

1. Every person who will be visible has signed the consent form, including the items for the
   uses you intend. The template is `docs/FIRST_PARTY_BADMINTON_VIDEO_CONSENT_TEMPLATE.md`.
2. The venue has agreed in writing to filming.
3. Nobody else will be in shot. If spectators, coaches, umpires or players on other courts can
   appear, either get their consent too or frame them out. A person in the background has the
   same rights as a player.
4. Minors: a parent or guardian signs, and the extra requirements in
   `config/first_party_recording_consent.json` apply. Ask for legal review before filming
   minors at all.
5. You have a session id (section 5) and a place to store the files that only named people can
   reach.

## 2. Camera placement

| Item | Do this | Why |
| --- | --- | --- |
| Position | behind one baseline, on the court's centre line | the court model expects the broadcast-style end view; a side view is a different problem |
| Height | 3 to 5 m above the floor | lower than about 2.5 m, the far player is hidden behind the net tape and partners hide each other |
| Distance | far enough that all four outer corners and both back lines are inside the frame with a margin | court calibration needs the full court; a cropped corner makes it extrapolate |
| Angle | tilted down so the near baseline is near the bottom of the frame and the far baseline is in the upper third | keeps both players large enough for pose |
| Stability | tripod or fixed mount, locked. No panning, no zoom, no hand-held | a moving camera breaks calibration on every frame |
| Second camera (optional) | same rules, other end or raised side | lets an annotator resolve an occlusion; record its camera id |

Check the framing with players at all four corners and at the net before you start.

## 3. Camera settings

| Setting | Value | Note |
| --- | --- | --- |
| Resolution | 1920x1080 or higher | the shuttle is a few pixels wide at 1080p |
| Frame rate | 60 fps if the camera allows it, otherwise 30 fps; constant, not variable | contact timing is judged to a few frames |
| Shutter | 1/500 s or faster | motion blur hides the shuttle and the racket |
| Exposure | manual, fixed for the session | auto-exposure pumps when players move |
| Focus | manual, fixed on mid-court | autofocus hunts |
| White balance | fixed | |
| Stabilisation | off on a tripod | digital stabilisation warps the court lines |
| Audio | off unless audio consent was given | audio is a separate permission |

**Lighting and background:** even hall lighting, no windows behind the far baseline, a floor
colour that contrasts with the lines, and as little clutter behind the court as possible. Note
anything unusual in the session record.

## 4. What to film

Film complete rallies from serve to the shuttle landing. Leave the camera running between
rallies; do not start and stop per rally.

**Singles**

| Scenario | Minimum |
| --- | --- |
| Full-court singles games | 2 games |
| Both players at each end (change ends) | at least once |
| Serve and receive, high and low serves, from both service courts | 20 serves each type |
| Front-court rallies (net shots, lifts) | 10 rallies |
| Back-court rallies (clears, smashes, drops) | 10 rallies |
| Fast flat exchanges (drives) | 10 rallies |

**Doubles**

| Scenario | Minimum |
| --- | --- |
| Full-court doubles games, all four players visible | 2 games |
| Front/back formation | 10 rallies |
| Side-by-side formation | 10 rallies |
| Rotation between the two | 10 rallies |
| Partners crossing | 10 rallies |
| One partner hiding the other from the camera, then separating | 10 rallies |
| Different kit colours for partners in some games, same kit in others | at least one game each |

These minimums make one session usable. The sizes a benchmark needs are larger and are in
`evaluation/config/acceptance_thresholds.yaml` (for example at least 20 singles and 20 doubles
rallies with identity boxes, 5,000 shuttle frames, 500 contacts, 50 strokes per class), and
they must come from several independent sessions (`DATASET_SPLIT_POLICY.md`).

## 5. What to write down

One record per video file, created on the day by the person who filmed it.

| Field | Example | Note |
| --- | --- | --- |
| Recording id | `REC-2026-11-20-A-01` | date, court, running number |
| Session id | `SES-2026-11-20-A` | one per continuous session; the split unit |
| Match id | `M01` | one per match within the session |
| Camera id | `CAM1` | |
| Date | 2026-11-20 | |
| Location | venue name, city, country | country decides which law applies |
| Resolution, frame rate | 1920x1080, 60 fps | as recorded, not as intended |
| Duration | 00:42:10 | |
| Format | singles or doubles | |
| Participants | participant ids, not names | names stay with the consent documents |
| Consent record references | one per participant | the document id from the consent workflow |
| Recording owner | the person or organisation that owns the file | |
| SHA-256 | computed after copying off the camera | identity of the file from then on |
| Storage location | where the original is kept | |
| Allowed uses | exactly the uses every participant agreed to | the intersection, not the union |
| Notes | lighting, interruptions, people who entered the frame | |

Participant ids are opaque (`P-014`). The table that maps an id to a person is kept with the
signed forms, not with the video and not in this repository.

## 6. After the day

1. Copy the files off the camera, compute SHA-256, and store the originals read-only.
2. If anyone appears who did not consent, the file is not usable until that is resolved. Do
   not "blur it later" as a plan; record it as restricted now.
3. Hand the session record and the consent references to the rights workflow. Until a reviewer
   records a decision there, nothing may read the footage for annotation, evaluation or
   training.
