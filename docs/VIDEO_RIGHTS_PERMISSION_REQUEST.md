# Video rights permission request

**Nothing here has been sent.** These are drafts for a person to review, translate and send. No
message was transmitted, no contact was made, and no automated sending is configured.

**Target footage** — three Wikimedia Commons videos, ~30 minutes total:

| id | file | duration | resolution |
|---|---|---|---|
| `web_0001` | Битва Корпорацій, badminton, Nova Poshta v Biscuit-Chocolate (women) | 858.7 s | 1920×1080 |
| `web_0002` | same league, men's tie | 519.4 s | 1920×1080 |
| `web_0003` | same league, Nova Poshta v Turboatom (men) | 438.7 s | 1920×1080 |

Licence **CC BY 3.0**, verified by Commons' `YouTubeReviewBot` against the YouTube source.
Copyright criteria 1–4 already pass. **The only open criterion is participant consent**, which no
licence can supply.

**Two separate recipients, because they hold different things.** `savinkins` holds copyright in
the recording. Only the league — or the players themselves — can speak to the participants'
rights. A yes from the uploader alone does not clear this footage, and the pipeline is built so
that it cannot: `participant_consent()` returns `UNKNOWN` with the basis
`UPLOADER_PERMISSION_IS_A_COPYRIGHT_GRANT_AND_DOES_NOT_REACH_PARTICIPANT_RIGHTS` however broad the
uploader's grant is.

> **Translate before sending.** Both recipients are Ukrainian. Send in Ukrainian, prepared by a
> native speaker — not by machine translation, because the phrases that must survive intact are
> the ones a rough translation is most likely to blur: *commercial* machine-learning training,
> *commercial deployment*, whether the league has *authority to grant permission on the players'
> behalf*, and the distinction between permission from the league and consent from each player.

---

## Message 1 — to `savinkins` (uploader, copyright holder)

**Subject:** Permission to use your Битва Корпорацій badminton videos for machine-learning research

Hello,

I found your three badminton videos from the Битва Корпорацій league on Wikimedia Commons, and
I'd like to ask your permission to use them.

I'm building software that recognises badminton strokes — smash, drop, clear, and so on — from
video. Your recordings are unusually well suited to it: full-court framing, a fixed camera, and
long enough to contain many rallies. Of everything I could find under an open licence, they are
the best material available.

I know the videos are published under CC BY 3.0, and I would of course credit you as required. But
I don't want to rely on the licence alone. A Creative Commons licence covers copyright; it
deliberately does **not** cover the rights of the people who appear in the video. Since this is
intended to become a commercial product, I'd rather ask you directly than assume.

Could you tell me:

1. **Do you hold the rights to this footage** — did you film it yourself, and are you free to give
   the permissions below? If someone else owns it, could you point me to them?
2. **May the footage be used to train a machine-learning model?**
3. **Including for commercial purposes?**
4. **May a model trained on it be deployed commercially** — that is, used in software that is sold
   or offered as a service?
5. **May I extract individual frames and short clips** (about one second each, around each stroke)
   and have a person label them?
6. **May the footage and those labels be stored** as part of a training dataset?
7. **May clips be sent to an external annotation service**, if I use one? I would name it before
   doing so.
8. **The players.** Do you know whether the participants agreed to their footage being used this
   way — or who I should ask? This is the part I most need help with, and I don't expect you to
   answer for them. A contact at the league organisers would be very useful.
9. **Any restrictions** I should respect: on redistribution, on publishing derived datasets, on
   releasing the model, on how you're credited, or anything else.

A plain reply by email is fine — I don't need anything formal. I'd like to keep your answer on
file as a record of what you permitted.

If the answer is no, or if you'd rather not, that's completely fine and I won't use the footage.
Thank you either way for publishing it openly.

Best regards,
______________________

---

## Message 2 — to the Битва Корпорацій organisers

**Subject:** Permission regarding badminton footage from the 5th season — players' rights

Hello,

I'm working on software that recognises badminton strokes from video, and I'd like to ask about
footage from the Битва Корпорацій league.

Three videos from your 5th season (21 June 2020 — Nova Poshta v Biscuit-Chocolate, and Nova Poshta
v Turboatom) are published on Wikimedia Commons under an open licence by `savinkins`. I'm asking
that person separately about the recording itself. I'm writing to you about something the licence
cannot settle: **the players.**

An open copyright licence lets me use the recording. It explicitly does not give me any permission
concerning the people filmed. Because this is intended to become a commercial product, I need to
know that the players are content with their footage being used, and you're better placed than I am
to know how that works in your league.

Could you tell me:

1. **Did the players agree**, when entering the league, that footage of them could be used beyond
   the event itself — for example in a participation waiver or league rules? If so, could you share
   the relevant wording?
2. **Can the league grant this permission on the players' behalf**, or does each player need to be
   asked individually? If the league can, what document establishes that? I ask specifically
   because a general permission to film is not the same as permission for commercial
   machine-learning use, and I don't want to treat one as the other.
3. **If players need to be asked individually**, would you be willing to pass on a short consent
   form? I can provide one, translated.
4. **Does the league itself object** to any of this?

What I would be doing, concretely: a person watches roughly one-second clips around each stroke and
records which stroke it is; a model learns from those labelled clips. The raw video would not be
published, sold or shared. Individual players would not be named. The result is a stroke
classifier, not anything about particular people.

Any player can withdraw later and I will remove their footage.

If the answer is that this isn't something you can agree to, I'll leave the footage alone. I'd
rather ask and be told no than proceed on an assumption.

Best regards,
______________________

---

## Recording a reply

When an answer arrives, record it — do **not** act on it informally.

1. **Save the actual message.** An email, a screenshot, a letter. A remembered conversation is not
   evidence; the pipeline needs a reference it can produce on request.
2. **Add an `authorizations` block** to the candidate in
   `scripts/audit_video_source_licenses.py`:

```python
"authorizations": {
    "uploader_permission": {
        "granted": True,
        "scope": ["machine_learning_training", "commercial_ml_training",
                  "commercial_model_deployment",
                  "frame_extraction_and_temporal_annotation",
                  "production_dataset_storage", "third_party_processing"],
        "evidence_reference": "<where the reply is filed>",
    },
    "organizer_permission": {
        "granted": True,
        "scope": [...],
        # the field that decides whether this reaches participant consent at all:
        "authority_to_bind_participants": True,
        "authority_evidence": "<the waiver or rule that establishes it>",
    },
}
```

3. **Re-run the audit.** `python scripts/audit_video_source_licenses.py` re-derives every status.
   Do not edit a status by hand — a typed-in `RIGHTS_CLEARED` is the failure this pipeline exists
   to prevent.

### What each answer actually achieves

| what you get back | effect on participant consent |
|---|---|
| uploader grants every copyright permission | **nothing.** Basis: a copyright grant does not reach participant rights |
| organizer grants permission, no documented authority over players | **nothing.** Basis: `ORGANIZER_PERMISSION_WITHOUT_DOCUMENTED_AUTHORITY_OVER_PARTICIPANT_RIGHTS` |
| organizer grants **and** documents authority to bind participants, covering every scope | **PASS** |
| each player signs a consent form covering every scope | **PASS** |
| any of the above covering only *some* scopes | **UNKNOWN**, and the uncovered scopes are named |

Even a PASS on all five criteria yields `NEEDS_HUMAN_RIGHTS_REVIEW`, not `RIGHTS_CLEARED`. A named
person must sign off, because the criteria are a checklist and a checklist is not an authority. No
reviewer currently registered on this project holds rights scope — the one ACTIVE reviewer is a
`BADMINTON_DOMAIN_REVIEWER` scoped to `serve_subtype_annotation` — so that role needs filling
before anything can clear.

### If the answer is no, or never comes

That is a normal outcome, and the three videos stay `NEEDS_HUMAN_RIGHTS_REVIEW`. **Do not**
downgrade the requirement, reinterpret silence as assent, or fall back on the CC BY licence as
though it covered the players. The first-party recording route
(`docs/FIRST_PARTY_BADMINTON_VIDEO_CONSENT_TEMPLATE.md`) does not depend on anyone answering, and
remains the primary path.
