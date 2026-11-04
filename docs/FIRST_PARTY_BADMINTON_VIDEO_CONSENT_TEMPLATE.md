# Participant consent — badminton video recording and machine learning

> **This is a template, not legal advice.** It was drafted by the project team as a starting
> point, not by a lawyer. Signing it does **not** automatically satisfy every legal requirement
> in every jurisdiction — consent, privacy, data-protection and image-rights law vary by country
> and by the age of the participant, and some jurisdictions impose requirements this form does
> not address. **Have it reviewed by a qualified lawyer for the country you are recording in
> before using it.** Where this form and applicable law disagree, the law governs.

---

## Plain-language summary

We want to film you playing badminton and use the footage to build software that recognises
badminton strokes automatically. That means a person will mark up short clips of your strokes, and
a computer model will learn from them. We intend to use the result commercially.

You do not have to agree. If you agree now you can change your mind later, and we will remove
your footage. Nothing about your participation in the session depends on signing this.

Please read the rest and tick only what you agree to.

---

## 1. Who is asking

| | |
|---|---|
| Project | ______________________________________________ |
| Person responsible | ______________________________________________ |
| Contact (email / phone) | ______________________________________________ |
| Organisation, if any | ______________________________________________ |

## 2. The recording

| | |
|---|---|
| Date | ______________________ |
| Venue and city | ______________________________________________ |
| Country | ______________________ |
| Session reference | ______________________ |
| What is recorded | video of badminton play; **audio: yes / no** (circle) |
| Roughly how long | ______________________ |

## 3. What we are asking permission for

Please initial each item you agree to. **You may decline any item and still take part.** Items
marked **required** are the ones without which the footage cannot be used for this project at all
— declining them is entirely your choice, and simply means we will not use your footage.

| | Permission | Initial |
|---|---|---|
| a | **Recording** — that we may film you playing badminton (**required**) | ______ |
| b | **Storage** — that we may keep the footage on project systems for as long as it is in use (**required**) | ______ |
| c | **Frame extraction** — that we may take still frames and short clips from the footage (**required**) | ______ |
| d | **Pose estimation** — that software may measure the position of your body joints in the footage | ______ |
| e | **Player, racket and shuttle detection** — that software may locate you, your racket and the shuttle in each frame | ______ |
| f | **Temporal stroke annotation** — that a person may watch short clips of your strokes and label which stroke each one is (**required**) | ______ |
| g | **Machine-learning training** — that the footage and labels may be used to train a model (**required**) | ______ |
| h | **Model evaluation** — that the footage may be used to test how accurate a model is | ______ |
| i | **Commercial deployment** — that a model trained on this footage may be used in a product sold or offered commercially (**required for commercial use**) | ______ |
| j | **Derived features** — that measurements taken from the footage (speeds, positions, stroke counts) may be stored and used separately from the video | ______ |
| k | **Research and publication** — that anonymised findings may be published, and that still frames may appear in papers or presentations **only if you also initial (l)** | ______ |
| l | **Recognisable images in publications** — that a frame in which you are recognisable may be published | ______ |
| m | **Third-party processing** — that the footage or clips from it may be sent to an external service for annotation or processing. Named services, if known: ____________________ | ______ |

**What we are *not* asking for**, and will not do without coming back to you: publishing the raw
footage; using it in advertising that implies you endorse a product; passing it to anyone not
named above; or using it for any purpose unrelated to badminton stroke analysis.

## 4. What happens to the footage

- It is stored on project systems, identified by a cryptographic hash of the file, together with a
  reference to this signed form. Every annotation derived from it carries that reference, so the
  chain from your consent to any use of your footage can be audited.
- Short clips of **31 frames** — about one second — are cut around each stroke contact and shown
  to a human annotator, who labels the stroke.
- A model learns from those labelled clips. The model stores learned parameters, not your video.
- Footage is not published, sold, or shared beyond what you have initialled above.

## 5. Changing your mind

**You can withdraw at any time**, without giving a reason, by contacting the person named in §1.

On withdrawal we will: stop using your footage; remove your footage and the annotations derived
from it from the dataset; and exclude them from future training.

What we **cannot** undo: a model already trained before you withdrew has already learned from the
data, and we cannot reliably remove one person's contribution from a trained model. Any **new**
model will be trained without your footage. We are telling you this plainly because it is a real
limit on withdrawal, not a small print detail.

Ask us at any time what footage of you we hold. You can ask for a copy.

## 6. If the participant is under 18

A parent or guardian must sign as well, and both must be named.

| | |
|---|---|
| Participant's name | ______________________________________________ |
| Date of birth | ______________________ |
| Parent / guardian name | ______________________________________________ |
| Relationship | ______________________ |
| Parent / guardian signature | ______________________________________________ |
| Date | ______________________ |

## 7. Declaration

> I have read this form, or had it read to me in a language I understand. I have had the chance to
> ask questions. I understand that I do not have to agree, that I may decline any individual item,
> and that I may withdraw later. I understand the limit on withdrawal described in §5. I agree to
> the items I have initialled in §3.

| | |
|---|---|
| Full name | ______________________________________________ |
| Signature | ______________________________________________ |
| Date | ______________________ |
| Preferred contact | ______________________________________________ |

**Countersigned for the project**

| | |
|---|---|
| Name | ______________________________________________ |
| Role | ______________________________________________ |
| Signature | ______________________________________________ |
| Date | ______________________ |

---

## For the project team — recording this in the pipeline

Once signed, add the session to `config/first_party_recording_consent.json`:

- one entry in `participants` **per person**, each carrying its own
  `consent_document_reference`. A count is not sufficient, because withdrawal is per person.
- `participant_consent: true` **only** when every identifiable person in the footage has a signed
  form on file. One unsigned person means the session is not cleared.
- if a participant declined item (i), the footage cannot be used for commercial deployment, and
  `commercial_model_deployment` must record that.
- `declaration_status: COMPLETE` only when every required field is supplied.

A completed entry is the **evidence** a human reviewer needs before recording a `RIGHTS_CLEARED`
decision with `scripts/stroke_annotation_governance.py rights-decision` (it is appended to
`config/footage_rights_review_ledger.jsonl`; the reviewer must hold `DATASET_RIGHTS_REVIEW`). It
does not itself clear anything: no part of the pipeline reads this form, or that file, as a
clearance. The video also needs its rights declaration and the owner's candidate entry;
`python -X utf8 scripts/video_clearance.py --sha256 HEX` lists what is still missing for one
video, and `reports/VIDEO_CLEARANCE_OWNER_PACK_20261103.md` walks through every step.

**Translate the form** into the language the participants actually speak before asking anyone to
sign it. A signature on a form somebody could not read is not consent.
