# Approved Stroke Label Mappings

Phase 29 · `stroke_label_mapping_review/1`

> **Approved mappings: 0 of 12.**

**This is a review workflow, not a set of approvals.** Every row is `AWAITING_REVIEW`.

---

## Reviewer registry

```
EMPTY - 0 reviewers with role BADMINTON_DOMAIN_REVIEWER or APPROVING_AUTHORITY
```

> reviewer_identity is null on every row because no reviewer exists in the authorized registry. A name here would make the mapping look decided.

---

## Mappings

| BFMD source label | proposed project label | approved | conflicts / unresolved |
|---|---|---|---|
| `net_shot` | `NET_SHOT` | **no** | the project definition of NET_SHOT is PENDING approval |
| `lift` | `LIFT` | **no** | the project definition of LIFT is PENDING approval |
| `smash` | `SMASH` | **no** | the project definition of SMASH is PENDING approval |
| `block` | **none** | **no** | DEFENCE has no approved definition and this label is explicitly refused as a DEFENCE source |
| `drop` | `DROP` | **no** | the project definition of DROP is PENDING approval |
| `drive` | `DRIVE` | **no** | the project definition of DRIVE is PENDING approval |
| `serve` | **none** | **no** | SERVE exists in the taxonomy but is absent from the seven pending definitions and the taxonomy is not formally expanded |
| `clear` | `CLEAR` | **no** | the project definition of CLEAR is PENDING approval |
| `push` | **none** | **no** | DEFENCE has no approved definition and this label is explicitly refused as a DEFENCE source |
| `press` | **none** | **no** | DEFENCE has no approved definition and this label is explicitly refused as a DEFENCE source |
| `net_kill` | **none** | **no** | DEFENCE has no approved definition and this label is explicitly refused as a DEFENCE source |
| `flick_serve` | **none** | **no** | SERVE exists in the taxonomy but is absent from the seven pending definitions and the taxonomy is not formally expanded |

---

## Rules held

- BLOCK, PUSH, PRESS and NET_KILL are NOT mapped to DEFENCE. DEFENCE remains NOT_ESTABLISHED.
- SERVE and FLICK_SERVE are not used as project classes; the taxonomy has not been formally expanded.
- Lexical identity is not approval. Six labels spell the same word as a project class; that is a fact about orthography, not about meaning.

> With 0 approved mappings, every candidate row remains ineligible.
