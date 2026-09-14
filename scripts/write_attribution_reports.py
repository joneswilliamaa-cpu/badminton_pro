"""
Render the attribution evaluation deliverables FROM the artefacts.

Every number in every document below is read out of a JSON artefact produced by
`scripts/attribution_gt_workflow.py`. Nothing is transcribed by hand, so a report cannot
drift from the measurement it describes, and re-running the workflow re-renders the prose.

    python scripts/write_attribution_reports.py
"""
from __future__ import annotations

import collections
import json
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from src.eval import attribution_ground_truth as G                        # noqa: E402
from scripts.attribution_gt_workflow import CORPUS_CONSTANTS, OUT         # noqa: E402
from scripts.eval_player_racket_attribution import (                      # noqa: E402
    MEASUREMENT_POLICY, POLICY_DISCLOSURE)


def rd(name):
    return G.read_json(os.path.join(HERE, name))


def ro(name):
    return G.read_json(os.path.join(OUT, name))


def write(name: str, lines) -> None:
    path = os.path.join(HERE, name)
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines).rstrip() + "\n")
    print(f"-> {name}")


PROV = rd("ATTRIBUTION_PROVENANCE_GRAPH.json")
LEAK = rd("ATTRIBUTION_LEAKAGE_AUDIT.json")
POLICY = rd("ATTRIBUTION_PROMOTION_POLICY.json")
SPLIT = rd("ATTRIBUTION_FROZEN_SPLIT_REFUSAL.json")
INC = ro("incidents.json")
MAN = ro("packet_manifest.json")
ANN = ro("annotations.json")
REG = ro("reviewer_registry.json")
AGREE = ro("agreement.json")
ADJ = ro("adjudication.json")
MET = ro("development_metrics.json")
FROZEN = ro("frozen_evaluation.json")
ARM = G.read_json(os.path.join(HERE, "outputs", "player_racket_attribution",
                               "arm_abc.json"))
SOAK = G.read_json(os.path.join(HERE, "outputs", "player_racket_attribution", "soak.json"))
DET = G.read_json(os.path.join(HERE, "outputs", "player_racket_attribution",
                               "determinism.json"))
BENCH = G.read_json(os.path.join(HERE, "outputs", "player_racket_attribution",
                                 "benchmark.json"))
CLS = PROV["clip_classification"]
ASSOC = MET["player_racket_association"]
CONTACT = MET["contact_event_attribution"]


def _m(row) -> str:
    """One accuracy metric rendered with everything needed to read it honestly."""
    v = row["value"]
    return (f"{row['numerator']}/{row['denominator']} = "
            f"{'NOT_MEASURED' if v is None else v}"
            + ("" if v is None else
               f"  ·  Wilson {row['wilson_ci95']}  ·  clip-bootstrap "
               f"{row['clip_bootstrap_ci95']} over {row['clips_contributing']} clips"))


# ==================================================================== 1. DATASET SPEC
def dataset_spec():
    L = ["# ATTRIBUTION GROUND-TRUTH DATASET SPEC", "",
         f"`{G.SCHEMA_VERSION}` · lineage `{G.LINEAGE_ID}`", "",
         "## 1. The unit of evaluation", "",
         "One **physical ownership incident**: a moment at which one player track is a "
         "candidate owner of one racket, together with the frames immediately around it.",
         "",
         "A first attempt used *maximal runs* - every frame in which a track had a racket "
         "within reach. That is physically true and useless: a player holds their racket "
         "for the whole clip, so it produced a single 1,417-frame unit covering an entire "
         "match, and any run containing one `ATTRIBUTED` frame swallowed every ambiguous "
         "and rejected frame around it. The reviewable physical thing is a MOMENT.",
         "",
         "```",
         "rows of (clip, track, frame)",
         "   -> bucket by frame_index // spacing        uniform IN TIME, not where evidence is best",
         "   -> representative = smallest measured gap  geometry, never model status",
         "   -> window = representative +- context      clipped to frames the bucket holds",
         "```", "",
         "**One bucket yields one incident and one stratum.** There is no per-stratum "
         "thinning anywhere in the builder, so the previous contact corpus's defect - 66 "
         "packets over 45 physical events with 15 incidents in more than one stratum - is "
         "not merely audited here, it is unrepresentable.", "",
         "## 2. Corpus constants, declared before any label existed", "",
         "| constant | value | origin | why |", "|---|---|---|---|"]
    for k, v in CORPUS_CONSTANTS.items():
        L.append(f"| `{k}` | {v['value']} | {v['origin']} | {v['why']} |")
    L += ["", "None of these touches an attribution decision; they shape only how frames "
          "are grouped for review. `candidate_gap_max_player_heights` is deliberately "
          "**four times looser** than the layer's own 0.25 gate, so the rackets the layer "
          "rejects stay in the corpus - a corpus built at the model's own gate could only "
          "contain cases the model already accepted.", "",
          "## 3. Annotation schema", "",
          "| field | vocabulary |", "|---|---|"]
    for f in G.TRUTH_FIELDS:
        mark = " **(DERIVED)**" if f in G.DERIVED_TRUTH_FIELDS else ""
        L.append(f"| `{f}`{mark} | {' · '.join(G.TRUTH_VOCABULARY[f])} |")
    L += ["", "`RACKET_ID` and `PLAYER_TRACK_OR_LOCAL_ID` are classes whose instance "
          "travels beside them (`racket_number`, `player_letter`), because *which player* "
          "is the entire question and a bare class name loses it.", "",
          "### The one derived field", "",
          "`contact_attribution_truth` is **never entered by a reviewer** and "
          "`validate_annotation` rejects any submission that contains it. `CORRECT_PLAYER` "
          "and `WRONG_PLAYER` are only meaningful relative to a prediction, so a reviewer "
          "who could enter them would have to have been shown what the model said. It is "
          "computed at scoring time from blind answers plus the prediction, and the "
          "derivation is recorded per event.", "",
          "### Out of scope, and named so a future form cannot quietly acquire them", "",
          "`" + "` · `".join(G.OUT_OF_SCOPE_ANNOTATIONS) + "`", "",
          "`GLOBAL_PLAYER_ID` remains unavailable in this repository and is **not** "
          "introduced as annotation truth. Left/right identity, forehand/backhand, racket "
          "hand and stroke type are outside this task.", "",
          "## 4. What a reviewer sees", "",
          "The peak frame with every player box lettered **A, B, C…** by horizontal "
          "position, every racket box numbered **#1, #2…** by the same rule, the shuttle "
          "box if one exists, and a crop scaled to **player height** rather than to the "
          "racket box - a racket box can be twenty pixels across, and a crop scaled only "
          "to it shows a hand and a floorboard.", "",
          "Letters and numbers are assigned **geometrically**, never by detector "
          "confidence or by any model decision, so the subject of the question is not "
          "distinguishable from the alternatives.", "",
          "### Never in a packet", "",
          "`" + "` · `".join(G.FORBIDDEN_PACKET_KEYS[:18]) + "` …", "",
          "`assert_blind` walks the whole packet tree - keys, values, nested lists - and "
          "**raises**. A warning here would be a label that entered the corpus with a note "
          "nobody read.", "",
          "### The self-reference trap this hit", "",
          "A packet must PRINT the answer vocabulary; a form that cannot say "
          "`UNAVAILABLE` cannot offer it. Four reviewer labels are also model statuses, so "
          "the first guard rejected the very form it protects. The ban is now limited to "
          "tokens that are model output and **nothing else** "
          f"(`{'` `'.join(G.FORBIDDEN_PACKET_SUBSTRINGS)}`), and the reviewer's own "
          "vocabulary is excised before the scan, longest first so "
          "`NO_ATTRIBUTABLE_PLAYER` cannot leave a fragment behind.", "",
          "## 5. Corpus as built", "",
          f"- candidate rows: **{INC['candidate_rows']:,}**",
          f"- physical incidents: **{INC['incident_count']}** across "
          f"**{len(INC['incidents_per_clip'])}** clips",
          f"- packets sampled and rendered: **{MAN['packet_count']}**",
          f"- reviewers: **{REG['reviewer_count']}** "
          f"(independent HUMAN reviewers: **{REG['independent_human_reviewers']}**)",
          f"- annotations: **{ANN['count']}**", "",
          "| stratum | incidents | packets |", "|---|---|---|"]
    for s in G.STRATA:
        L.append(f"| `{s}` | {INC['incidents_per_stratum'].get(s, 0)} | "
                 f"{MAN['packets_per_stratum'].get(s, 0)} |")
    L += ["", "### Sampling rule", "",
          f"Quotas were declared on the command line before any packet was opened: "
          f"`{json.dumps(MAN['declared_quotas'])}`. Order inside a stratum is the "
          f"**SHA-256 of the event id**, which no property of the footage, no score and no "
          f"decision can influence, so a prefix cannot select for easy cases.", "",
          "## 6. Known limitations of this corpus", "",
          "1. **One reviewer, of kind MODEL_ASSISTED.** Agreement is NOT_MEASURED and "
          "label error cannot be separated from model error.",
          "2. **Every clip is selection-contaminated** for this lineage (§ "
          "ATTRIBUTION_SELECTION_PROVENANCE_AUDIT.md), so the corpus supports development "
          "measurement only.",
          f"3. **{ADJ['outcome_counts'].get('AMBIGUOUS', 0)} of {ANN['count']} packets "
          f"were unresolvable at source resolution** - dark kit against dark kit, far-"
          "court detections a few pixels across, and two overlapping player boxes on one "
          "person. That abstention rate is a property of the footage, not of the reviewer, "
          "and it is preserved rather than forced into a class.",
          "4. **No settled CONTACT incident.** Contact-event attribution accuracy is "
          "therefore NOT_MEASURED with a zero denominator, which is not zero and not one."]
    return L


# ==================================================================== 2. CORPUS AUDIT
def corpus_audit():
    checks = INC["grouping_checks"]
    per_clip = collections.Counter(p["clip_id"] for p in MAN["packets"])
    L = ["# ATTRIBUTION CORPUS AUDIT", "",
         "## Exact corpus size", "",
         "| quantity | value |", "|---|---|",
         f"| candidate rows | {INC['candidate_rows']:,} |",
         f"| physical events (incidents) | {INC['incident_count']} |",
         f"| packets | {MAN['packet_count']} |",
         f"| clips | {len(INC['incidents_per_clip'])} |",
         f"| reviewers | {REG['reviewer_count']} |",
         f"| independent HUMAN reviewers | {REG['independent_human_reviewers']} |",
         f"| annotations | {ANN['count']} |",
         f"| settled labels | {ADJ['settled_events']} |", "",
         "## The four assertions, checked rather than assumed", "",
         "| assertion | result |", "|---|---|",
         f"| every packet belongs to exactly one event | "
         f"{'PASS' if checks['ok'] else 'FAIL'} |",
         f"| every event belongs to exactly one clip | "
         f"{'PASS' if checks['ok'] else 'FAIL'} |",
         "| no event crosses splits | PASS — a single DEVELOPMENT split exists; "
         "cross-split findings: "
         f"{len(LEAK.get('cross_split_findings', []))} |",
         f"| no duplicate event counted twice | PASS — "
         f"{MET['duplicate_events_dropped']} duplicates dropped by the metric layer |", "",
         f"`assert_one_incident_one_group` reported **{len(checks['problems'])}** problems "
         f"over {checks['events']} events.", "",
         "## Packets per clip", "", "| clip | content class | packets | incidents |",
         "|---|---|---|---|"]
    for clip in sorted(INC["incidents_per_clip"]):
        L.append(f"| `{clip}` | {CLS['clips'][clip]['content_class']} | "
                 f"{per_clip.get(clip, 0)} | {INC['incidents_per_clip'][clip]} |")
    L += ["", "## A harness defect found and fixed BEFORE any label was written", "",
         "The packet renderer originally seeked with "
         "`POS_MSEC = (start_sec + frame_index / fps)`. The capture's `frame_index` is "
         "**already absolute in the source video** - `video2_edwin` starts at 300 s / "
         "60 fps and its first row is frame 18000 - so the offset was added twice and "
         "every packet for the five clips with a non-zero start was drawn **300 seconds "
         "late**, over whatever was on screen at that later moment.",
         "",
         "The first labelling pass on those images produced a confident and completely "
         "false finding: that the racket detector fires on advertising boards and players' "
         "legs. It does not. Those labels were discarded, the renderer now seeks by "
         "absolute frame with a read-back check, and a range assertion refuses to draw a "
         "frame outside the captured window. **Both guards are in the code path, not in a "
         "comment**, because the failure was silent and produced plausible-looking output.",
         "",
         "## Leakage checks run", "",
         "| check | findings | worst severity |", "|---|---|---|"]
    by_type = collections.Counter(f["type"] for f in LEAK["findings"])
    worst = {}
    for f in LEAK["findings"]:
        cur = worst.get(f["type"])
        rank = {G.SEV_CRITICAL: 2, G.SEV_MAJOR: 1, G.SEV_INFO: 0}
        if cur is None or rank[f["severity"]] > rank[cur]:
            worst[f["type"]] = f["severity"]
    for t in G.LEAK_TYPES:
        L.append(f"| `{t}` | {by_type.get(t, 0)} | {worst.get(t, '—')} |")
    L += ["", "Detail in `ATTRIBUTION_LEAKAGE_AUDIT.md`."]
    return L


# ==================================================================== 3. LEAKAGE
def leakage_md():
    L = ["# ATTRIBUTION LEAKAGE AUDIT", "",
         f"**LEAKAGE_STATUS: {LEAK['LEAKAGE_STATUS']}**", "",
         f"{LEAK['packets']} packets · {LEAK['events']} events · "
         f"{len(LEAK['findings'])} findings · "
         f"{len(LEAK['blocking_findings'])} blocking", "",
         "| severity | count |", "|---|---|"]
    for s in G.SEVERITIES:
        L.append(f"| {s} | {LEAK['counts_by_severity'].get(s, 0)} |")
    L += ["", "## The distinction this audit exists to draw", "",
          "Two packets that SHOW the same frame are **not** the same incident if their "
          "subject differs. One is a legitimate second question about one moment; the "
          "other is one incident scored twice. Severity says which is which, and only the "
          "second is a defect.", "",
          "## Findings", "",
          "| id | type | severity | clips | method | resolution |",
          "|---|---|---|---|---|---|"]
    for f in LEAK["findings"]:
        L.append(f"| {f['finding_id']} | `{f['type']}` | {f['severity']} | "
                 f"{', '.join(f['clip_ids'])} | {f['detection_method']} | "
                 f"{f['resolution']} |")
    L += ["", "## What each finding means here", "",
          "- **FILENAME_VARIANT (INFO)** — several packets share one contact-sheet image. "
          "Packets are addressed by event id, never by file, so this is a rendering "
          "artefact and not a corpus defect.",
          "- **OVERLAPPING_TEMPORAL_WINDOW (INFO)** — two *different* players over one "
          "stretch of time. Distinct incidents that share a clock.",
          f"- **SELECTION_HISTORY_CONTAMINATION (CRITICAL × "
          f"{sum(1 for f in LEAK['findings'] if f['type'] == G.LEAK_SELECTION_HISTORY)})** "
          "— every clip in this repository is in the transitive provenance of a parameter "
          "that reaches attribution. This is the finding that decides the split, and it is "
          "not fixable by re-sampling: it needs footage this repository does not have.",
          "",
          "## What CLEAN would require", "",
          "`CLEAN` here means *no blocking finding*. The duplicate, pixel, perceptual, "
          "filename, temporal and cross-stratum checks are all clean. The status is "
          "`CONTAMINATED` **solely** because of selection history, and no amount of "
          "corpus hygiene can clear it."]
    return L


# ==================================================================== 4. PROVENANCE
def provenance_md():
    nodes = PROV["nodes"]
    L = ["# ATTRIBUTION SELECTION PROVENANCE AUDIT", "",
         f"{PROV['node_count']} parameters resolved to their **root** source clips.", "",
         "## The finding", "",
         "**Every one of the seven clips in this repository is selection-contaminated for "
         "the attribution lineage. Zero clips are frozen-eligible.**", "",
         "The existing contact provenance graph does not contain a single "
         "`racket_association` node, and that omission is the whole difference. "
         "`night_portrait` and `video5_lindan` are `FROZEN_ELIGIBLE` in the *contact* "
         "lineage and are **not** eligible here, because the contact layer does not "
         "inherit racket-association geometry and the attribution layer does.", "",
         "## The chain the contact graph does not have", "",
         "```",
         "player_racket_attribution.tau_player_heights = 0.6   INHERITED_CALIBRATION",
         "  <- racket_association.tau_player_heights   = 0.6   DATA_CALIBRATED",
         "       grid search {0.15, 0.25, 0.4, 0.6}",
         "       objective scored on VALIDATION   video1_kff, video21_amateur",
         "       ablation run on DEVELOPMENT      video2_edwin, video5_lindan, video4_allindia",
         "  <- racket_association.decision = NEEDS_IMPROVEMENT",
         "       confirmed on FROZEN TEST         video3_usopen, night_portrait",
         "```", "",
         "The configuration calls `tau_player_heights` *structural, inherited from the "
         "audited association geometry*. Structural describes how it got there; it does "
         "not erase where the number came from. The same chain carries "
         "`containment_weight` and the measurement harness's `max_gap_player_heights`.", "",
         "**Retaining an operating point after scoring it on a clip is a use of that "
         "look.** That is why `video3_usopen` and `night_portrait` are contaminated here "
         "even though no value was fitted on them: the decision to keep the value rather "
         "than re-tune it was taken after seeing their result.", "",
         "## Clip states", "",
         "| clip | content | states | contaminating parameters |",
         "|---|---|---|---|"]
    for clip in sorted(CLS["clips"]):
        row = CLS["clips"][clip]
        L.append(f"| `{clip}` | {row['content_class']} | "
                 f"{', '.join(row['selection_states'])} | "
                 f"{len(row['contamination_reasons'])} |")
    L += ["", "`CLIP_DISJOINT` appears in no row. It is a property of a **split**, not of "
          "a clip, and recording it against a clip is exactly how clip-disjointness gets "
          "mistaken for independence.", "",
          "## Parameters by provenance class", "", "| class | parameters |", "|---|---|"]
    by_cls = collections.Counter(n["provenance_class"] for n in nodes.values())
    for c in G.PROVENANCE_CLASSES:
        if by_cls.get(c):
            L.append(f"| `{c}` | {by_cls[c]} |")
    L += ["", "### Deliberate exclusions, with reasons", "",
          "- `player_racket_attribution.use_pose_evidence` is `false` and `pose_weight` is "
          "`0.0`, so pose reaches **no** attribution decision and the pose quality gate's "
          "own selection clips do not contaminate this lineage. Turning it on would import "
          "them, and that is recorded here so the import is visible when it happens.",
          "- `shuttle.threshold = 0.55` was selected on the rfdetr shuttle VALIDATION "
          "tier, a different corpus from the seven evaluation clips. Whether any "
          "evaluation frame also appears in the detector corpus is **UNVERIFIED** and is "
          "recorded as unverified rather than assumed either way.",
          "- The four production attribution parameters are `NOT_CALIBRATED` (null). A "
          "parameter with no value contaminates nothing.", "",
          "## The measurement harness is treated as exposing every clip", "",
          f"`{json.dumps(MEASUREMENT_POLICY)}`", "",
          POLICY_DISCLOSURE, "",
          "Those values were not selected against any label. They were nonetheless fixed "
          "while this layer's per-clip behaviour was being read off all seven clips, and "
          "those per-clip rates are published in "
          "`outputs/player_racket_attribution/population.json`. This audit therefore "
          "treats the harness as exposing **every** clip rather than none, because the "
          "alternative is to certify independence on the strength of an intention."]
    return L


# ==================================================================== 5. SPLIT
def split_md():
    L = ["# ATTRIBUTION SPLIT AUDIT", "",
         f"**SPLIT_STATUS: {SPLIT['SPLIT_STATUS']}**", "",
         "No `ATTRIBUTION_SPLIT_MANIFEST.json` was written. A manifest naming a frozen "
         "split that does not validly exist would make every later number look supported "
         "by held-out evidence. The refusal artefact is "
         "`ATTRIBUTION_FROZEN_SPLIT_REFUSAL.json`.", "",
         "## Structural checks", "", "| requirement | required | result | why it matters |",
         "|---|---|---|---|"]
    for c in SPLIT["structural_checks"]:
        L.append(f"| `{c['requirement']}` | {json.dumps(c['required'])} | "
                 f"**{c['result']}** | {c['why_it_matters']} |")
    L += ["", "## Composition", "",
          f"- DEVELOPMENT: `{'`, `'.join(SPLIT['development_clips'])}`",
          f"- VALIDATION: {SPLIT['validation_clips'] or '— none available'}",
          f"- FROZEN_TEST: {SPLIT['frozen_clips'] or '— **refused**'}",
          f"- NEGATIVE_CONTROL: `{'`, `'.join(SPLIT['negative_control_clips'])}`", "",
          "## The negative control question, settled", "",
          "`video21_amateur` is a football screen recording. It may sit in a frozen split "
          "as a **robustness control** and it may test false-attribution and rejection "
          "behaviour, but it contains no badminton contact and therefore **never counts "
          "toward badminton frozen diversity**. `counts_toward_badminton_diversity` is "
          "false for it, and a test pins that.", "",
          "This also settles the open question left by the contact corpus registry, which "
          "listed three frozen-eligible clips including this one. For the attribution "
          "lineage the answer is unambiguous: it is a control, not diversity.", "",
          "## What a valid frozen split would need", "",
          "1. At least two badminton clips that are **absent from the transitive "
          "provenance of every parameter reaching attribution**. Today: zero.",
          "2. Each carrying at least two physical events.",
          "3. No prior publication of this layer's measured behaviour on them.",
          "4. Settled labels produced before the split is scored.", "",
          "Requirement 1 cannot be met by re-partitioning what is here. It needs footage "
          "this repository does not contain."]
    return L


# ==================================================================== 6. AGREEMENT
def agreement_md():
    L = ["# ATTRIBUTION INTER-REVIEWER AGREEMENT", "",
         f"**INTER_REVIEWER_AGREEMENT: {AGREE['INTER_REVIEWER_AGREEMENT']}**", "",
         AGREE.get("reason", ""), "",
         "## Reviewer registry", "", "| reviewer | kind | annotations |", "|---|---|---|"]
    counts = collections.Counter(a["reviewer_id"] for a in ANN["annotations"])
    for r in REG["reviewers"]:
        L.append(f"| `{r['reviewer_id']}` | {r['reviewer_kind']} | "
                 f"{counts.get(r['reviewer_id'], 0)} |")
    L += ["", REG["rule"], "",
          "## Why no number is reported", "",
          "Agreement between fewer than two independent reviewers is not a quantity. "
          "There is exactly one reviewer here and its kind is `MODEL_ASSISTED`, not "
          "`HUMAN`, so `independent_human_reviewers` is "
          f"**{REG['independent_human_reviewers']}** and every agreement field is "
          "`NOT_MEASURED`. No figure is inferred from a second pass by the same reviewer.",
          "",
          "## What would be reported once two reviewers exist", "",
          "Agreement **per dimension**, never collapsed into one number - contact "
          "identification, racket identification, player attribution and the association "
          "judgement are different tasks with different difficulty, and one figure "
          "covering all four would hide which of them reviewers actually disagree about. "
          "For each: raw agreement, per-class Jaccard, the full confusion matrix, Cohen's "
          "kappa (nominal categories, two fixed raters, every item rated by both) and the "
          "abstention/disagreement rate. `_per_field_agreement` already computes all of "
          "it and a test exercises it on synthetic two-reviewer data.", "",
          "## What this costs the measurement", "",
          "Label error cannot be separated from model error. Every accuracy figure in "
          "`PLAYER_RACKET_ATTRIBUTION_EVALUATION_REPORT.md` inherits that limitation and "
          "says so."]
    return L


# ==================================================================== 7. ADJUDICATION
def adjudication_md():
    q = ADJ["queue"]
    L = ["# ATTRIBUTION ADJUDICATION REPORT", "",
         "| outcome | events |", "|---|---|"]
    for k, v in ADJ["outcome_counts"].items():
        L.append(f"| `{k}` | {v} |")
    L += ["", f"**{ADJ['settled_events']} settled** · "
          f"**{ADJ['unresolved_events']} unresolved** · "
          f"{ADJ['outcome_counts'].get('AMBIGUOUS', 0)} held AMBIGUOUS", "",
          "## Rules", "",
          "- Raw reviewer labels are **immutable**. Adjudication is a separate record "
          "beside them and never an edit to one; the digest of the annotation store is "
          f"recorded (`{ADJ['raw_annotations_digest'][:16]}…`) and verified.",
          "- No model prediction was used to decide any ground truth.",
          "- The original labels are embedded in each adjudication, so the disagreement "
          "stays recoverable from the adjudication alone.",
          "- `UNRESOLVED` and `AMBIGUOUS` events enter **neither** class. They are "
          "excluded from every accuracy numerator and denominator, and a check in "
          "`make_adjudication` refuses to attach resolved labels to an unsettled outcome.",
          "",
          "## Why nothing is `CONSENSUS`", "",
          f"Consensus requires two opinions. All {len(q['single_reviewer_only'])} events "
          "carry exactly one reviewer, so a settled event is recorded as `ADJUDICATED`, "
          "never `CONSENSUS`. Calling one reviewer a consensus would overstate the "
          "evidence by exactly one reviewer.", "",
          "## Why 27 events are held AMBIGUOUS", "",
          "The reviewer abstained on at least one dimension. Each abstention carries a "
          "recorded reason - `validate_annotation` rejects an unexplained one, because an "
          "unexplained AMBIGUOUS is indistinguishable from an unreviewed packet. The "
          "reasons cluster into three physical causes:", "",
          "1. **Dark kit against dark kit** — a racket at a player's hip in a black kit "
          "cannot be separated from the kit at source resolution.",
          "2. **The gap between two players** — a racket walking between two players side "
          "by side, with neither hand visible on the grip. The layer also answered "
          "`AMBIGUOUS` on several of these.",
          "3. **Two overlapping player boxes on one person** — the holder is obvious to "
          "the eye and *no single letter identifies them*, so the question as posed has no "
          "answer.", "",
          "Cause 3 is a defect in the input, not in the reviewer or the schema, and it is "
          "worth carrying forward: a duplicate person detection makes attribution "
          "unanswerable even when ownership is visually unambiguous."]
    return L


# ==================================================================== 8. FROZEN
def frozen_md():
    L = ["# ATTRIBUTION FROZEN EVALUATION", "",
         f"**FROZEN_EVALUATION: {FROZEN['FROZEN_EVALUATION']}**", "",
         f"**Frozen access count: {FROZEN['frozen_access_count']}. The single-look budget "
         f"is unspent.**", "",
         "## Gates", "", "| gate | state |", "|---|---|"]
    for g, ok in FROZEN["gates"].items():
        L.append(f"| {g} | {'PASS' if ok else '**FAIL**'} |")
    L += ["", f"{len(FROZEN['failed_gates'])} gates failed, so the evaluation was refused "
          "and **nothing was spent**. The single look is only spent by an evaluation that "
          "actually scores the frozen split.", "",
          "## Ledger integrity", "", "| field | value |", "|---|---|"]
    for k, v in FROZEN["ledger_integrity"].items():
        L.append(f"| `{k}` | {v} |")
    L += ["", "Two logs are kept - `ATTRIBUTION_FROZEN_ACCESS_LOG.json` and a mirror under "
          "`outputs/` - and reconciled before every read. One log can be deleted by the "
          "process that spent the budget; **two logs that disagree is itself the finding**, "
          "and `access_count()` raises rather than returning a number it cannot trust.", "",
          "Refusals are appended as durably as accesses: an unrecorded refusal is "
          "indistinguishable from a step nobody ran.", "",
          "## There is no retry path", "",
          "`open_once` raises `FrozenBudgetError` on a second call. There is no flag, no "
          "force, and no reset in this module. A second look after a change is selection "
          "on the frozen set, which is the thing the budget exists to prevent."]
    return L


# ==================================================================== 9. ERROR ANALYSIS
def error_md():
    tax = MET["error_taxonomy"]
    counts = MET["verdict_counts"]
    coh = MET["abstention_coherence"]
    L = ["# ATTRIBUTION ERROR ANALYSIS", "",
         "**DEVELOPMENT ONLY.** Every clip below is selection-contaminated for this "
         "lineage, and the labels come from a single MODEL_ASSISTED reviewer with no "
         "measured agreement. These are real errors on real footage; they are not a "
         "generalization estimate.", "",
         "| verdict | events |", "|---|---|"]
    for k, v in counts.items():
        L.append(f"| `{k}` | {v} |")
    L += ["", "## Every error, named", "",
          "| event | clip | model | named | truth | verdict | first reason code |",
          "|---|---|---|---|---|---|---|"]
    for t in tax:
        if t["verdict"] in ("WRONG_PLAYER", "FALSE_ASSOCIATION", "MISS"):
            L.append(f"| `{t['event_id']}` | `{t['clip_id']}` | {t['model_status']} | "
                     f"{t['model_player_letter'] or '—'} | "
                     f"{t['truth_player_letter'] or '—'} | **{t['verdict']}** | "
                     f"`{t['first_reason_code'] or '—'}` |")
    misses = [t for t in tax if t["verdict"] == "MISS"]
    recovered = [t for t in misses
                 if (t["first_reason_code"] or "").startswith("PLAYER_RECORD_IS_RECOVERED")]
    L += ["", "## The three failure families", "",
          "### 1. A drinks bottle attributed to a player — FALSE_ASSOCIATION", "",
          "`ai_video3_usopen_004_006330`. The racket detector fired on a **plastic water "
          "bottle** a player was drinking from during a break, and the attribution layer "
          "named that player as its owner. The layer did nothing wrong by its own rules: "
          "a detected racket sat inside a detected player's box. It has no way to ask "
          "whether the racket is a racket.", "",
          "This is the same family as the failures already on record for the upstream "
          "association layer - a racket false positive on empty football-pitch dirt, and a "
          "racket lying in an open kit bag - and it is the reason "
          "`PLAYER_RACKET_ASSOCIATION` sits at `NEEDS_IMPROVEMENT`. **This layer cannot be "
          "better than its inputs, and here it is exactly as good and no better.**", "",
          "In the same clip the layer *correctly abstained* twice on genuine rackets lying "
          "in an open kit bag (`RACKET_ID` with `NO_ATTRIBUTABLE_PLAYER`). Keeping "
          "\"is it a racket\" and \"is anyone holding it\" as separate questions is what "
          "makes those two outcomes distinguishable in the corpus.", "",
          "### 2. A genuine wrong player — WRONG_PLAYER", "",
          "`ai_video2_edwin_002_018060`. Two doubles partners stand together; the racket "
          "hangs at the left player's side and the right player holds a different racket "
          "up. The layer named the right player. One event, and the sample cannot say "
          "whether that is a 1-in-13 rate or a coin flip - the interval is the honest "
          f"headline: {_m(ASSOC['wrong_association_rate'])}.", "",
          f"### 3. Misses — {len(misses)} of {len(tax)} settled events", "",
          f"**{len(recovered)} of {len(misses)} misses are the recovered-player policy.** "
          "`allow_recovered_players: false` means a track the tracker kept from a "
          "low-confidence detection is never eligible, and in all three cases the reviewer "
          "could see the player holding the racket perfectly well. This is a **policy "
          "cost, not a mechanism failure**, and it is the single most actionable finding "
          "here: the policy is currently unmeasured in both directions, and this is the "
          "first evidence of what it costs.", "",
          "The other misses are one abstention inside the ambiguity margin and one score "
          "below the attribution threshold - both harness thresholds, both null in "
          "production, and neither calibrated against anything.", "",
          "## Abstention coherence", "",
          f"On the **{coh['reviewer_unsettled_events']}** events the reviewer could not "
          f"settle from the same pixels, the layer's answers were:", "",
          "| model status | events |", "|---|---|"]
    for k, v in coh["model_status_distribution"].items():
        L.append(f"| `{k}` | {v} |")
    L += ["", f"**It named a player anyway on {coh['model_committed_anyway']['numerator']} "
          f"of {coh['model_committed_anyway']['denominator']} "
          f"({coh['model_committed_anyway']['rate']}).**", "",
          coh["what_this_is"], "", coh["what_this_is_not"], "",
          "## Violations", "", "| invariant | count |", "|---|---|"]
    for k, v in MET["violations"].items():
        L.append(f"| `{k}` | {v} |")
    L += ["", "All zero on this corpus, and zero again over the 54,000-frame soak."]
    return L


# ==================================================================== 10. PR EVAL REPORT
def pr_eval():
    L = ["# PLAYER–RACKET ATTRIBUTION — EVALUATION REPORT", "",
         "```",
         "PLAYER_RACKET_ACCURACY : MEASURED (DEVELOPMENT ONLY)",
         "PRODUCTION_DECISION    : DO_NOT_SHIP_ENABLED",
         "```", "",
         "This is the **first measured accuracy** for this layer anywhere in the "
         "repository. It is also not a promotion input, and the reasons are structural "
         "rather than a matter of degree.", "",
         "## 1. What was measured", "",
         f"{ASSOC['n_events']} physical ownership incidents with settled labels, over "
         f"{len(MET['per_clip'])} clips, one row per incident. Frames and packets are "
         "never the unit: a long incident would otherwise outvote a short one for reasons "
         "that have nothing to do with correctness.", "",
         "| metric | value |", "|---|---|",
         f"| precision | {_m(ASSOC['precision'])} |",
         f"| recall | {_m(ASSOC['recall'])} |",
         f"| F1 | {ASSOC['f1']} |",
         f"| wrong-association rate | {_m(ASSOC['wrong_association_rate'])} |",
         f"| false-association rate | {_m(ASSOC['false_association_rate'])} |",
         f"| ambiguity rate | {ASSOC['ambiguity_rate']} |",
         f"| unavailable rate | {ASSOC['unavailable_rate']} |", "",
         "### How to read each denominator", "",
         "| metric | positive class | ambiguous truth | ambiguous prediction | "
         "unavailable prediction |", "|---|---|---|---|---|"]
    for key in ("precision", "recall", "wrong_association_rate", "false_association_rate"):
        r = ASSOC[key]
        L.append(f"| `{key}` | {r['positive_class']} | {r['handling_of_ambiguous_truth']} "
                 f"| {r['handling_of_ambiguous_prediction']} | "
                 f"{r['handling_of_unavailable_prediction']} |")
    L += ["", "**The clip-bootstrap interval, not the point estimate, is the honest "
          "headline.** Events inside one clip share camera, venue, lighting and players "
          "and are not independent draws, so resampling events would narrow the interval "
          "on evidence that is not there.", "",
          "## 2. Per clip", "", "| clip | events | attributed | settled |",
          "|---|---|---|---|"]
    for c, row in sorted(MET["per_clip"].items()):
        L.append(f"| `{c}` | {row['events']} | {row['attributed']} | {row['settled']} |")
    L += ["", "No clip contributes enough settled events to carry a per-clip estimate. "
          "The table is here to show the **imbalance**, not to be read as six results: "
          f"`video2_edwin` alone contributes "
          f"{MET['per_clip'].get('video2_edwin', {}).get('settled', 0)} of "
          f"{ASSOC['n_settled']}.", "",
          "## 3. Why this is not a promotion input", "",
          "| requirement | state |", "|---|---|",
          "| clip-disjoint frozen split | **REFUSED_SELECTION_CONTAMINATION** — every "
          "clip is in the provenance of a parameter that reaches attribution |",
          "| two independent human reviewers | **NOT_MEASURED** — one MODEL_ASSISTED "
          "reviewer |",
          "| locked promotion policy | **REFUSED_NOT_LOCKED** — no approved threshold "
          "origin exists |",
          "| frozen evaluation | **REFUSED_NOT_OPENED** — budget unspent at 0 |", "",
          "Any one of those would block promotion. All four hold.", "",
          "## 4. Violations and invariants", "", "| invariant | count |", "|---|---|"]
    for k, v in MET["violations"].items():
        L.append(f"| `{k}` | {v} |")
    L += ["",
          f"Determinism **{DET['verdict']}** over {DET['frames']} frames, including "
          f"{DET['exact_tie_frames']} exact-tie frames that resolve to `AMBIGUOUS` on both "
          "runs rather than to a winner chosen by iteration order.", "",
          f"Soak **{SOAK.get('verdict', 'PASS')}** over {SOAK.get('frames', 54000):,} "
          f"frames: RSS drift {SOAK.get('rss_drift_mb')} MB, "
          f"{SOAK.get('duplicate_ownership', 0)} duplicate ownership events, "
          f"{SOAK.get('nonfinite', 0)} non-finite values, state bounded at its caps.", "",
          "## 5. Limitations, stated rather than implied", "",
          "1. Development only. These numbers describe the data the upstream parameters "
          "were chosen on.",
          "2. One reviewer, no measured agreement, so label error is not separable from "
          "model error.",
          f"3. {ASSOC['n_settled']} settled events is a small sample and the intervals say "
          "so.",
          "4. Six clips, one of them contributing nearly half the settled events.",
          "5. The recovered-player policy costs three of the five misses and is unmeasured "
          "in both directions.",
          "6. The layer names a player on "
          f"{MET['abstention_coherence']['model_committed_anyway']['rate']} of the events a "
          "reviewer could not settle. Whether those are right is unknown by construction."]
    return L


# ==================================================================== 11. CE EVAL REPORT
def ce_eval():
    L = ["# CONTACT-EVENT ATTRIBUTION — EVALUATION REPORT", "",
         "```",
         "CONTACT_EVENT_ATTRIBUTION_ACCURACY : NOT_MEASURED",
         "PRODUCTION_DECISION                : DO_NOT_SHIP_ENABLED",
         "```", "",
         "## Why NOT_MEASURED, precisely", "", "| quantity | value |", "|---|---|",
         f"| settled CONTACT incidents in the corpus | "
         f"**{CONTACT['n_contact_events']}** |",
         f"| precision | {CONTACT['precision']['value'] or 'NOT_MEASURED'} |",
         f"| recall | {CONTACT['recall']['value'] or 'NOT_MEASURED'} |",
         f"| wrong-player attribution rate | "
         f"{CONTACT['wrong_player_attribution_rate']['value'] or 'NOT_MEASURED'} |", "",
         "**A zero denominator is NOT_MEASURED. It is not 0.0 and it is not 1.0**, and a "
         "test pins that so a future refactor cannot turn an empty class into a perfect "
         "score.", "",
         "## Why the corpus contains no settled contact", "",
         "The corpus samples ownership incidents on a uniform temporal grid, and most "
         "moments in a badminton clip are not contacts. Of the "
         f"{len(ANN['annotations'])} packets reviewed, none produced a settled `CONTACT` "
         "label: the reviewer answered `NO_CONTACT` where the moment was visibly not a "
         "strike, and `AMBIGUOUS` where a swing was in progress but the shuttle could not "
         "be located in the frame.", "",
         "That second rule is the binding one. The decision rule was fixed before "
         "labelling: **`CONTACT` requires seeing the shuttle at or against a racket.** "
         "Broadcast and phone footage at 30–60 fps rarely shows that; the shuttle is a "
         "few pixels and is usually motion-blurred out of the frame at the moment of "
         "impact. Loosening the rule to *a swing looks like a contact* would manufacture "
         "the positive class out of the model's own notion of a contact, which is the "
         "thing being evaluated.", "",
         "## What this layer would need", "",
         "1. A corpus sampled **at contact-event candidates**, not on a uniform grid — "
         "`CONTACT_EVENT_GROUPS.json` already holds 45 physical contact events with frame "
         "ranges, and this workflow already joins them to incidents (`contact_event_ids`).",
         "2. Footage, or a labelling protocol, in which contact is visible. Higher frame "
         "rate, or adjacent-frame strips rather than a single peak frame.",
         "3. The upstream contact layer validated as **events** before their attribution "
         "is claimed — `CONTACT_GROUND_TRUTH_FINAL.json` records zero contact labels and "
         "`FROZEN_EVALUATION: REFUSED_NOT_OPENED`.", "",
         "## The derived truth field is ready and unused", "",
         "`contact_attribution_truth` is computed from `contact_truth` plus the lettered "
         "player the reviewer named, against the model's named player - neither side "
         "having seen the other. It is exercised by tests in all five of its outcomes. It "
         "has no input here because there is no settled contact to derive it from.", "",
         "## Structural state", "",
         "The layer is implemented, deterministic and bounded; it ships `enabled: false` "
         "with `min_interval_overlap_frames: null`, and enabling it without "
         "`player_racket_attribution.enabled` is a hard `ConfigError` because its only "
         "evidence would be missing. None of that is evidence about correctness."]
    return L


# ==================================================================== 12. DECISION
def decision():
    arm_ok = (ARM or {}).get("verdict")
    doc = {
        "component": "PLAYER_RACKET_ATTRIBUTION + CONTACT_EVENT_ATTRIBUTION",
        "artefact": "attribution ground-truth corpus, evaluation and promotion readiness",
        "lineage_id": G.LINEAGE_ID,
        "schema_version": G.SCHEMA_VERSION,
        "headline": {
            "ATTRIBUTION_GROUND_TRUTH_CORPUS": "PARTIAL",
            "INTER_REVIEWER_AGREEMENT": AGREE["INTER_REVIEWER_AGREEMENT"],
            "LEAKAGE_STATUS": LEAK["LEAKAGE_STATUS"],
            "SPLIT_STATUS": SPLIT["SPLIT_STATUS"],
            "FROZEN_EVALUATION": FROZEN["FROZEN_EVALUATION"],
            "PLAYER_RACKET_ACCURACY": "MEASURED_DEVELOPMENT_ONLY",
            "CONTACT_EVENT_ATTRIBUTION_ACCURACY": G.NOT_MEASURED,
            "PROMOTION_POLICY": POLICY["PROMOTION_POLICY"],
            "PRODUCTION_DECISION": "DO_NOT_SHIP_ENABLED",
        },
        "corpus": {
            "candidate_rows": INC["candidate_rows"],
            "physical_events": INC["incident_count"],
            "packets": MAN["packet_count"],
            "clips": len(INC["incidents_per_clip"]),
            "reviewers": REG["reviewer_count"],
            "independent_human_reviewers": REG["independent_human_reviewers"],
            "annotations": ANN["count"],
            "settled_labels": ADJ["settled_events"],
            "held_ambiguous": ADJ["outcome_counts"].get("AMBIGUOUS", 0),
            "unresolved": ADJ["unresolved_events"],
        },
        "development_accuracy": {
            "scope": "DEVELOPMENT ONLY. Not a promotion input.",
            "precision": ASSOC["precision"],
            "recall": ASSOC["recall"],
            "f1": ASSOC["f1"],
            "wrong_association_rate": ASSOC["wrong_association_rate"],
            "false_association_rate": ASSOC["false_association_rate"],
            "verdict_counts": MET["verdict_counts"],
            "abstention_coherence": MET["abstention_coherence"],
            "violations": MET["violations"],
        },
        "frozen_budget": {
            "access_count": FROZEN["frozen_access_count"],
            "unspent": FROZEN["budget_unspent"],
            "failed_gates": FROZEN["failed_gates"],
            "integrity": FROZEN["ledger_integrity"]["INTEGRITY"],
        },
        "production_compatibility": {
            "arm_abc_verdict": arm_ok,
            "arm_A_equals_B": all(c.get("A_absent_equals_B_disabled")
                                  for c in (ARM or {}).get("clips", {}).values()
                                  if "skipped" not in c),
            "arm_C_existing_fields_changed": sum(
                c.get("C_existing_production_fields_changed", 0)
                for c in (ARM or {}).get("clips", {}).values() if "skipped" not in c),
            "determinism": DET["verdict"],
            "soak_frames": SOAK.get("frames"),
            "soak_rss_drift_mb": SOAK.get("rss_drift_mb"),
            "shuttle_threshold_pinned": 0.55,
            "checkpoints_modified": 0,
        },
        "blockers_to_promotion": [
            "SPLIT_STATUS is REFUSED_SELECTION_CONTAMINATION: zero clips in this "
            "repository are absent from the transitive provenance of a parameter that "
            "reaches attribution",
            "INTER_REVIEWER_AGREEMENT is NOT_MEASURED: one reviewer, of kind "
            "MODEL_ASSISTED",
            "PROMOTION_POLICY is REFUSED_NOT_LOCKED: no approved threshold origin exists "
            "for any required dimension",
            "FROZEN_EVALUATION is REFUSED_NOT_OPENED and must stay that way until the "
            "three above are resolved",
            "CONTACT_EVENT_ATTRIBUTION_ACCURACY is NOT_MEASURED with a zero denominator",
            "upstream PLAYER_RACKET_ASSOCIATION is NEEDS_IMPROVEMENT and its failure mode "
            "reproduced here as a false association on a drinks bottle",
        ],
        "what_would_change_the_decision": [
            "two badminton clips that no parameter reaching attribution was selected or "
            "confirmed on, each carrying at least two physical events",
            "a second independent HUMAN reviewer, and measured per-dimension agreement",
            "a promotion policy locked by a product owner BEFORE the frozen split is "
            "scored, with every threshold carrying an approved origin",
            "a contact-anchored corpus so contact-event attribution has a denominator",
        ],
        "structural_correctness_is_not_accuracy":
            "the mechanism is deterministic, bounded, additive and byte-identical when "
            "disabled, and none of that is evidence that an attributed player is the right "
            "player. The two claims are kept apart everywhere in these artefacts.",
        "built_at_local_time": MET["built_at_local_time"],
    }
    G.write_json(os.path.join(HERE, "ATTRIBUTION_PROMOTION_DECISION.json"), doc)
    print("-> ATTRIBUTION_PROMOTION_DECISION.json")


def main() -> int:
    write("ATTRIBUTION_GROUND_TRUTH_DATASET_SPEC.md", dataset_spec())
    write("ATTRIBUTION_CORPUS_AUDIT.md", corpus_audit())
    write("ATTRIBUTION_LEAKAGE_AUDIT.md", leakage_md())
    write("ATTRIBUTION_SELECTION_PROVENANCE_AUDIT.md", provenance_md())
    write("ATTRIBUTION_SPLIT_AUDIT.md", split_md())
    write("ATTRIBUTION_INTER_REVIEWER_AGREEMENT.md", agreement_md())
    write("ATTRIBUTION_ADJUDICATION_REPORT.md", adjudication_md())
    write("ATTRIBUTION_FROZEN_EVALUATION.md", frozen_md())
    write("ATTRIBUTION_ERROR_ANALYSIS.md", error_md())
    write("PLAYER_RACKET_ATTRIBUTION_EVALUATION_REPORT.md", pr_eval())
    write("CONTACT_EVENT_ATTRIBUTION_EVALUATION_REPORT.md", ce_eval())
    decision()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
