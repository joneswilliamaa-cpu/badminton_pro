# Domain-Reviewer Approval Report

Verified live on 2026-09-15. **No approval exists. No approval was fabricated.**

---

## 1. The result

```
REGISTERED_DOMAIN_REVIEWERS = 0
APPROVED_LABEL_MAPPINGS     = 0
APPROVED_LABELS             = 0
TRAINING_PERMITTED          = false
```

---

## 2. The mechanism, as it actually exists

| item | value |
|---|---|
| Service | `streamlit_app/services/domain_review_service.py` |
| Registry store | `TAXONOMY_DOMAIN_REVIEW.json` |
| Read API | `reviewers()` · `domain_reviewers()` |
| Write API | `register_reviewer(reviewer_id, name_or_handle, role, qualification_basis)` |
| Roles that may decide | `BADMINTON_DOMAIN_REVIEWER`, `APPROVING_AUTHORITY` |
| Roles that may **not** | `REPOSITORY_AUTHOR`, `SOFTWARE_DEVELOPER`, `ANNOTATION_REVIEWER` |

`register_reviewer` requires a **mandatory, free-text `qualification_basis`** supplied by
the caller, and its own docstring is explicit that nothing infers it: *"a reviewer is a
badminton authority because somebody stated the basis, not because a role string was
passed."*

It also refuses a set of forbidden identities, with the comment: *"This process cannot be
the authority whose absence it reports."*

**So the blocker is not a missing feature.** The registration path exists and works. What
is missing is a qualified human being who has actually been registered.

---

## 3. Verified live

```
domain_review_service.reviewers()          -> []        (0 records)
domain_review_service.domain_reviewers()   -> []        (0 records)
stroke_model_training_service.fit_calls()  -> 0
stroke_model_training_service.training_gate()
    training_permitted = False
    first_blocker      = DATASET_NOT_READY
```

The review workflow was exercised against this state. An approval attempt was made and
**refused**:

```
$ python -m stroke_classification.label_review --approve <id> --reviewer test_reviewer \
      --class SMASH --confidence HIGH
REFUSED: reviewer 'test_reviewer' is not registered with a domain-decision role.
         Registered domain reviewers: 0.
```

The refusal is structural: `label_review.registered_reviewer()` reads the **live** registry
rather than trusting the `--reviewer` argument, so a caller cannot supply their own idea of
who is authorised.

---

## 4. The exact blocker

> **No person with role `BADMINTON_DOMAIN_REVIEWER` or `APPROVING_AUTHORITY` is registered
> in `TAXONOMY_DOMAIN_REVIEW.json`.**

Everything downstream follows from that single fact:

| consequence | value |
|---|---|
| labels a reviewer could approve | 759 candidates available, **0 approved** |
| source-to-project label mappings approved | **0 of 12** |
| stroke definitions approved | **0 of 7** (`SMASH`, `CLEAR`, `DROP`, `DRIVE`, `LIFT`, `NET_SHOT`, `DEFENCE`) |
| domain questions resolved | **0 of 12** (`Q1`–`Q12` all OPEN) |
| `DEFENCE` | `NOT_ESTABLISHED` |
| training rows | **0** |

---

## 5. What would clear it

A real person with badminton domain qualification, registered by someone able to vouch for
them:

```python
from streamlit_app.services import domain_review_service as DR
DR.register_reviewer(
    reviewer_id="...",            # their identifier
    name_or_handle="...",         # their name or handle
    role="BADMINTON_DOMAIN_REVIEWER",
    qualification_basis="...",    # why they are qualified - stated, never inferred
)
```

Then, in order: approve the seven stroke definitions → resolve `Q1`–`Q12` → rule on each of
the six proposed label mappings individually → decide the `DEFENCE` boundary → review
samples through `label_review.py`.

**I did not do any of this, and I will not.** Registering an identity to open the gate would
make every number downstream a fiction, and the service refuses to let this process
register itself regardless.

---

```
DOMAIN_REVIEWER_APPROVAL = BLOCKED
BLOCKER = no registered BADMINTON_DOMAIN_REVIEWER or APPROVING_AUTHORITY
FABRICATED_APPROVALS = 0
```
