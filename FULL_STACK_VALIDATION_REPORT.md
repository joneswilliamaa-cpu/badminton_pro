# Full-Stack Validation Report

**Overall: `REFUSED_INSUFFICIENT_EVIDENCE`** - 9 of 10 success conditions unmet.

Two of the six blockers are now resolved. The other four need people, and no amount of engineering closes them: they exist precisely because they are outside the system being tested.

## Success conditions

| Condition | Required | Actual | Met |
|---|---|---|---|
| HUMAN_GROUND_TRUTH | COMPLETE | EMPTY | no |
| INDEPENDENT_REVIEW | COMPLETE | 0 reviewers | no |
| INTER_REVIEWER_AGREEMENT | MEASURED | NOT_MEASURED | no |
| ADJUDICATION | COMPLETE | NOT_APPLICABLE | no |
| INDEPENDENT_SESSIONS | >= 3 | 1 frozen-eligible of 7 badminton | no |
| PROVENANCE | CLEAN or EXPLICITLY QUALIFIED | QUALIFIED: 15 UNVERIFIED, 0 BLOCKING | no |
| SPLIT | CLIP_AND_SESSION_DISJOINT | REFUSED | no |
| POLICY | AUTHORITY_APPROVED and LOCKED | approved=False, locked=False | no |
| FROZEN | EXECUTED_ONCE | REFUSED, budget 0/1 spent | no |
| QWEN2_5_1_5B | PRESENT, VERIFIED, EVALUATED | present=True, verified=True, grounding=PASS | **yes** |

## Component decision

| Component | Runtime | Evidence | Accuracy | Promotion | Blocker |
|---|---|---|---|---|---|
| court_detection | ENABLED | MEASURED | NOT_MEASURED | NOT_PROMOTED | no human-labelled perception ground truth in this repository... |
| player_tracking | ENABLED | MEASURED | NOT_MEASURED | NOT_PROMOTED | no human-labelled perception ground truth in this repository... |
| pose | ENABLED | MEASURED | NOT_MEASURED | NOT_PROMOTED | no human-labelled perception ground truth in this repository... |
| racket_detection | ENABLED | MEASURED | NOT_MEASURED | NOT_PROMOTED | no human-labelled perception ground truth in this repository... |
| shuttle_detection | ENABLED | MEASURED | NOT_MEASURED | NOT_PROMOTED | no human-labelled perception ground truth in this repository... |
| contact_candidate_detection | ENABLED | NOT_VALIDATED | NOT_MEASURED | NOT_PROMOTED | no human contact ground truth; no approved threshold policy... |
| temporal_contact_event_segmentation | ENABLED | NOT_VALIDATED | NOT_MEASURED | NOT_PROMOTED | no human contact ground truth; no approved threshold policy... |
| player_racket_attribution | ENABLED | NOT_VALIDATED | NOT_MEASURED | NOT_PROMOTED | no human attribution ground truth; no approved threshold pol... |
| contact_event_attribution | ENABLED | NOT_VALIDATED | NOT_MEASURED | NOT_PROMOTED | no human attribution ground truth; no approved threshold pol... |
| shot_feature_extraction | ENABLED | NOT_VALIDATED | NOT_MEASURED | NOT_PROMOTED | no human shot ground truth; no approved threshold policy... |
| shot_classification | ENABLED | NOT_VALIDATED | NOT_MEASURED | NOT_PROMOTED | no human shot ground truth; no approved threshold policy... |
| rally_segmentation | ENABLED | NOT_VALIDATED | NOT_MEASURED | NOT_PROMOTED | no human rally ground truth; no approved threshold policy... |
| player_performance_analytics | ENABLED | NOT_VALIDATED | NOT_MEASURED | NOT_PROMOTED | no human downstream ground truth; no approved threshold poli... |
| match_analytics | ENABLED | NOT_VALIDATED | NOT_MEASURED | NOT_PROMOTED | no human downstream ground truth; no approved threshold poli... |
| llm_performance_analysis | ENABLED | NOT_VALIDATED | NOT_MEASURED | NOT_PROMOTED | declared model is a BASE model and does not satisfy the stru... |

## What was resolved

### 1. Evidence validation framework

`VALIDATED` is now structurally unreachable except through `EV.validate()`, which requires two registered reviewers, a protocol, an adjudication, a corpus digest not derived from model output, a locked policy with a named authority, and a measured pass. A component cannot mint it, and enabling one cannot confer it. The four collapses are enforced separately, because each fails differently: `NOT_MEASURED != 0`, `UNAVAILABLE != 0`, `AMBIGUOUS != VALIDATED`, `MEASURED != VALIDATED`.

### 2. Qwen2.5-1.5B

Obtained and verified. Parameter count **1,543,714,304**, architecture `['Qwen2ForCausalLM']`, weight digest `a961db72e75d52b18e6b0c9d379e51a2`. All six identity checks pass. `Qwen3-VL-8B-Instruct` remains cached on this machine and was not substituted.

**A real finding from running it.** Qwen2.5-1.5B is a *base* model, not instruction-tuned. Of 4 questions that reached it, **0** produced an answer: the rest were rejected as `INVALID_MODEL_JSON` or `UNSUPPORTED_CLAIM` because the model does not reliably emit the structured JSON the evidence contract requires.

**Unsupported claims that reached the user: 0.** That is the number worth quoting. The validators were measured against a real model producing real bad output, which is stronger evidence than a stub could give. It is still not accuracy.

An instruction-tuned variant would very likely satisfy the contract. It is a different model, and substituting it is forbidden, so this is reported for the owner to decide rather than resolved by swapping the model.

## What is still blocked, and why it cannot be engineered away

### Human ground truth

Zero annotations, zero registered reviewers. The four protocols and the annotation schema are written and the evaluators are built and tested, so labelling can begin immediately. What cannot happen is this process producing the labels: a label from the system under test measures the system's agreement with itself, which is high by construction and means nothing.

### Threshold authority

The policy has **20 unfilled thresholds** and no named authority. There are deliberately no defaults, because a default is a pass mark nobody chose. This process is refused *by name* as an authority: it cannot approve the criteria it is judged against.

### Independent sessions

**11 sessions registered, 860 clips.** Those numbers are deliberately different: clips cut from one recording share venue, camera, lighting and players, so the clip count is not an independence count.

Of these, **7** are declared badminton and **1** are frozen-eligible. Every one of the seven clips this pipeline was built on is selection-contaminated: they took part in choosing its thresholds, so measuring the system on them measures the choosing. That is not a comment on their quality and it cannot be undone by re-partitioning them.

### Frozen evaluation

**REFUSED**, 10 preconditions failed, budget **0/1** spent. A refusal costs nothing: if it consumed the budget, the guard would punish the correct behaviour of checking before opening. There is no `--force`, `--override` or `--rerun`.

## The exact next actions

1. **Register two independent human reviewers** with distinct identity keys, and have them label blind against the four written protocols.
2. **Name a threshold authority** and have them fill all 20 thresholds *before* any evaluation runs.
3. **Acquire badminton footage from at least three sessions** that have never touched this pipeline's parameter selection.
4. Adjudicate disagreements with a third person, then lock the policy and open the frozen set **once**.

Until then the correct reading of every downstream number in this system is *this is what the component emitted*, never *this is what happened*.
