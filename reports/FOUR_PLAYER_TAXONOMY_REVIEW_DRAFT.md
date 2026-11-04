# Four-player stroke taxonomy: six- versus seven-class review (draft)

**Version:** 2 (2026-10-21; adds the review-phase recommendations, the two-pass policy and agreement figures). **Status: DRAFT for owner review. No taxonomy is approved, no class is removed, and no decision is taken here.**

`TRAINING_BLOCKED`, `INTEGRATED_DISABLED` and `LEGACY_ALL_OFF` are unchanged.

**Evidence labels:**
- **[V]** verified on local files this round;
- **[C]** context from licence-blocked or unverified sources, **never evidence** for this decision;
- **[R]** a recommendation or proposal;
- **[D]** an owner decision, pending.

**The owner's standing proposal** (`FOUR_PLAYER_OWNER_DECISIONS.md` v1.1), PROPOSED — NOT APPROVED:
- a six-class direction;
- the excluded label is **UNRESOLVED** (the owner wrote `out`, which names none of the seven);
- push/rush stays unresolved / unknown pending review.

This report keeps **all seven** candidates.

---

## 1. Bottom line

- **No eligible annotations exist, so the data cannot yet support a six- or a seven-class decision** [V]:
  - the project's real annotation store does not exist;
  - no real video is cleared for annotation;
  - the practice store holds no records, and practice records would not count anyway.
- Every per-class figure below is therefore **NOT MEASURED**. It is **not zero**. Unverified or unavailable labels are not zero-frequency classes.
- What the decision needs is in §6. The app now records the evidence the owner will need:
  - per-class labels with separate hitter and stroke uncertainty;
  - taxonomy-review flags (including push/rush);
  - reviewer disagreements, kept as evidence and never resolved automatically.

## 1a. What is observed, recommended, unresolved and approved

| kind | content |
|---|---|
| **observed** (project data) | **no eligible annotation exists**: no real video is cleared, and there is no real store. Every frequency and agreement figure is NOT MEASURED. Synthetic demo records are practice only |
| **recommended** (PROPOSED — NOT APPROVED) | §1b |
| **unresolved** | the excluded label for a six-class direction; push/rush; serve representation; six versus seven; definitions and boundaries; labelling policy (§6) |
| **approved records** | **none**: no taxonomy, definition, mapping, approver or approval record exists |

## 1b. Review-phase recommendations — PROPOSED — NOT APPROVED

Recorded 2026-10-21 and mirrored in `FOUR_PLAYER_OWNER_DECISIONS.md` v1.2.
- Keep all seven candidates during the review phase, and exclude none merely to reach six. Defer six versus seven until eligible, permitted doubles annotations have been reviewed.
- Leave the authoritative nine-class taxonomy and the app's seven-label draft untouched.
- **Push/rush:** unresolved and unknown; never mapped; candidate readings are evidence only.
- **Serve:** a separate draft candidate. The alternatives stay open: one class, subtypes, or a rally-opening event type. No subtypes without explicit owner review.
- **Clear:** stays. Rarity alone is no reason to drop it, and its frequency is NOT MEASURED.
- **Definitions:** provisional. Approval needs representative examples and documented resolutions of each ambiguity.
- **Annotation:** two independent blind passes on the same permitted sample, then adjudication. Agreement is kept apart from correctness.
- **Definition-unclear events:** keep the label and its history and stay flagged. They are excluded from finalised evaluation labels until the definition is approved and an authorised reviewer re-checks them.
- **Approval:** only by the designated project owner, through the existing workflow. None has been recorded or assumed.

## 1c. The proposed two-pass policy and adjudication (now supported in the app, draft-only)

1. **Sample.** The video's assigned adjudicator fixes a sample of **unlabelled** contact events from a rights-cleared video. An event that already carries a reading cannot enter a sample, and a sampled event cannot be labelled in the single-pass workflow.
2. **Two blind passes.** An assigned annotator holding `STROKE_ANNOTATE_PASS_1` and one holding `STROKE_ANNOTATE_PASS_2` each label every item alone: the hitter, or UNKNOWN with why; the stroke, or UNKNOWN with why; and evidence. A pass annotator sees only their own readings. A submitted pass is final.
3. **Adjudication**, only once both passes of an item are submitted, by the assigned adjudicator (never one of the item's annotators). The outcomes are:
   - `CONFIRMED_AGREEMENT`: only when the passes agree;
   - `RESOLVED`: with the adjudicator's own validated reading;
   - `UNRESOLVED_DISAGREEMENT`;
   - `REFERRED_TO_TAXONOMY_REVIEW`.

   A rationale is required. Both passes are kept exactly as submitted, the adjudication holds copies of both, and re-adjudication keeps the earlier decision in the history.
4. **Nothing is automatic.** There is no majority vote, and no agreement becomes a label by itself. An uncertain or missing reading is excluded from evaluation, never treated as a negative example.
5. **Agreement summary** (adjudicator only). Every figure carries its denominator and scope:
   - stroke agreement and hitter agreement, separately;
   - per-class agreement (both chose it / either chose it);
   - UNKNOWN among submitted readings;
   - drafts;
   - definition-unclear items;
   - items awaiting adjudication;
   - evaluation exclusions by reason.

   An empty population shows **NOT MEASURED**, never 0. A synthetic store is labelled practice, not evidence. No accuracy is reported.

**Blindness limit:** the app has no authentication. Blindness holds for the identity the permission ledger recognises inside the application, not against impersonation or direct reading of the store file. A safe design for that is proposed in `four_player_annotation/reports/BLIND_PROTOCOL_REPORT.md`.

## 2. The seven draft candidates and their provisional descriptions

These are the provisional descriptions given for review, stored as draft guidance (`four_player_annotation/config/labeling_guidance.draft.json`, `DRAFT_NOT_APPROVED`). **They are not approved definitions.**

| label | provisional description |
|---|---|
| smash | An attacking overhead stroke hit forcefully with a downward trajectory. |
| clear | A stroke intended to travel high and deep toward the opponent's backcourt. |
| drop | A stroke intended to travel over the net and fall into the opponent's front court. |
| drive | A fast, relatively flat stroke travelling across the court. |
| net_shot | A controlled stroke played close to the net, intended to remain near the opponent's net area. |
| lift | An upward stroke from the front or lower court area intended to send the shuttle toward the opponent's backcourt. |
| serve | The stroke that initiates a rally. |

**Push / rush:** `UNRESOLVED_PENDING_EXPLICIT_REVIEW`. It is not a candidate and is not mapped to any label. It is recorded as stroke UNKNOWN with reason `POSSIBLE_PUSH_RUSH`.

**Unknown, unresolved and out-of-scope** are statuses, never classes. The record format refuses them as labels whatever a taxonomy file says (`NOT_A_STROKE_CLASS`).

## 3. Overlaps that need review (from the descriptions; no examples observed yet)

| overlap | why it is ambiguous | how an annotator records it today |
|---|---|---|
| drive vs push/rush | both are fast and flat; push/rush is unresolved | stroke UNKNOWN, reason `POSSIBLE_PUSH_RUSH`, candidate `drive` |
| net_shot vs push/rush | a pushed forecourt shot can look like a net shot | stroke UNKNOWN, `POSSIBLE_PUSH_RUSH`, candidate `net_shot` |
| drop vs net_shot | a soft shot near the service line fits both descriptions | stroke UNKNOWN, `BETWEEN_CANDIDATES` [drop, net_shot]; or a chosen label + `DEFINITION_UNCLEAR` |
| clear vs lift | both travel high and deep; the descriptions differ by hitting position ("overhead" is not stated for clear) | `BETWEEN_CANDIDATES` [clear, lift] |
| smash vs drop | deceptive overhead strokes | `BETWEEN_CANDIDATES` [drop, smash] |
| serve vs net_shot | a low serve resembles a net shot; serve is defined by rally position | serve when it starts the rally; serve subtypes cannot be recorded with one `serve` label |
| a stroke outside the seven (e.g. block, net kill) | no candidate fits | stroke UNKNOWN, `NOT_A_CANDIDATE_LABEL`, with a note |

## 4. Label counts from eligible, permitted annotations

| label | eligible annotations | reviewed | status |
|---|---|---|---|
| smash, clear, drop, drive, net_shot, lift, serve | — | — | **NOT MEASURED**: 0 eligible annotations exist [V] |
| UNKNOWN / UNRESOLVED | — | — | NOT MEASURED |
| taxonomy-review flags (push/rush, between candidates, not a candidate, definition unclear) | — | — | NOT MEASURED |
| reviewer disagreements | — | — | NOT MEASURED |
| two-pass agreement: stroke, hitter, per class | — | — | **NOT MEASURED**: no eligible blind sample exists |
| items awaiting adjudication; definition-unclear items; evaluation exclusions | — | — | NOT MEASURED |

**How the figures will be produced:** the app's **Review summary** tab (`four_player_annotation/summary.py`) counts, for the store it reads:
- events by review state (draft / needs review / reviewed);
- each draft label (recorded and reviewed);
- UNKNOWN and UNRESOLVED, separately;
- hitter states and why a hitter is unknown;
- every taxonomy-review flag, including the label pairs and what push/rush resembled;
- each reviewer disagreement.

A synthetic store is labelled `SYNTHETIC_PRACTICE_NOT_EVIDENCE`, and a zero means "not recorded here", not "does not occur".

### Context only: licence-blocked sources [C] (not evidence, not used for any conclusion)

From `FOUR_PLAYER_SIXCLASS_STROKE_AUDIT.md`:
- in S² (no licence; BWF footage not held), push/rush was 11.7% of shots and clear 1.0%;
- in BFMD doubles (`LICENSE_BLOCKED`), one match carried 926 stroke choices with no `clear`.

These figures explain **why** the push/rush and clear questions arise. They do not measure the project's own doubles footage. They come from other annotation protocols and cannot be used as training or acceptance evidence.

## 5. Each candidate: why it might or might not suit the final classifier [R] (arguments, not decisions)

| label | for keeping it | concerns to resolve |
|---|---|---|
| smash | distinct attacking stroke; central to doubles analysis | boundary with drop (deception), and with net kill / press (not candidates) |
| clear | a basic stroke the descriptions separate clearly | may be rare in doubles, and may never reach a per-class minimum without targeted drill footage; boundary with lift |
| drop | tactically important | boundary with net_shot near the service line, and with smash |
| drive | expected to be frequent in doubles | boundary with push/rush is the single largest open question |
| net_shot | expected to be frequent | boundary with push/rush and with drop |
| lift | the main defensive stroke | boundary with clear; the description says "front or lower court", and defensive lifts from the rear court need a rule |
| serve | identified by rally position, so easy to annotate | the authoritative nine-class taxonomy splits serves into high / flick / low, which a single `serve` cannot recover; serves could instead be handled as a rally-structure event; a near-trivial class inflates headline accuracy (report with and without serve) |

**Six or seven: what would decide it [R].** Not the label list alone. It needs, from a pilot on cleared doubles footage:
1. per-class frequency;
2. per-class reviewer agreement and disagreement patterns, from the Review summary;
3. how many examples land in push/rush or between-candidate flags;
4. whether the product needs serves as a classified stroke.

**The available eligible data supports neither choice today.**

## 6. Questions requiring explicit owner approval [D]

1. **Which label is excluded under the six-class direction?** The owner's `out` names none of the seven. *Owner (`PROJECT_OWNER`).*
2. **Push / rush:** after review, should it become a class, be out of scope, or be split by an explicit rule? Until then, it stays UNKNOWN with `POSSIBLE_PUSH_RUSH`.
3. **Serve:** a stroke class, subtypes (high / flick / low), or a rally-structure event?
4. **Clear:** keep it despite expected rarity in doubles, and if so, commission targeted footage?
5. **Definitions:** approve, amend or replace the provisional descriptions, and the boundary rules for the overlaps in §3. *The contract text needs a `STROKE_CONTRACT_APPROVE` holder.*
6. **Labelling policy:** one pass plus review (what the app does), or two blind passes plus adjudication? What per-class agreement is needed to keep a class?
7. **Labels with `DEFINITION_UNCLEAR`:** may they count toward a class total once the definition is settled, or must they be re-annotated?
8. **Taxonomy record:** id and version, approver, and `owner_approval_reference` in `config/doubles_stroke_taxonomy.json` (absent). **This report writes none of them.**
9. **Serve representation:** one class, subtypes, or a rally-opening event type?
10. **Two-pass policy:** adopt the proposed two blind passes plus adjudication (§1c)? If so, what per-class agreement, measured on eligible data, is required before a class can be approved?

**Required approval steps, in order.** None has been taken.
1. Footage rights and consent for a doubles sample (Decision B).
2. Register and grant the two pass annotators and the adjudicator (Decision C).
3. Run the two-pass review on that sample; collect agreement, flags and adjudications.
4. Settle definitions and boundaries with representative examples.
5. The owner approves the taxonomy through the existing workflow, with the contract text approved by a `STROKE_CONTRACT_APPROVE` holder.
6. Re-check definition-unclear events under the approved definitions.

## 7. What changed to support this review

See `four_player_annotation/reports/REVIEW_WORKFLOW_REPORT.md`:
- separate hitter and stroke uncertainty, with reasons and candidates as evidence only;
- the push/rush rule;
- draft guidance shown in the app and versioned on each event;
- reviewer readings kept as disagreements;
- the Review summary;
- taxonomy-review flags exported as an ineligibility reason.
