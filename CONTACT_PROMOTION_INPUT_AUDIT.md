# CONTACT_PROMOTION_INPUT_AUDIT

STEP 2 of the VALIDATED_CONTACT_EVENT promotion workflow.
Machine-readable artefact: `CONTACT_PROMOTION_INPUT_AUDIT.json`.

## Verdict

```
INPUT_AUDIT: PASS
artefacts required : 13
artefacts present  : 13
consistency checks : 9 run, 9 passed
non-finite values  : 0 artefact(s) affected
blockers           : 0
```

A PASS here means the inputs are present, parseable, mutually consistent and free of NaN or
Infinity. It does **not** mean they contain evidence. Two artefacts pass this audit while
recording that nothing was measured.

## Artefacts

| input | present | parses | sha256 (first 16) |
|---|---|---|---|
| `adjudication` | yes | yes | `475847abbf11a2fa` |
| `agreement` | yes | yes | `2e32d1df51707cbf` |
| `decision_lock` | yes | yes | `b564964e43c5d441` |
| `detection_model` | yes | yes | `166020cd09d86fbc` |
| `error_analysis` | yes | yes | `fc8270ba1a7eeae0` |
| `event_groups` | yes | yes | `d65db912c9d83360` |
| `frozen_access_log` | yes | yes | `b58736ba4d160f09` |
| `frozen_metrics` | yes | yes | `cf004b179b547480` |
| `ground_truth_final` | yes | yes | `a75d0d9a4f323007` |
| `packet_manifest` | yes | yes | `a2f556e28732a1b9` |
| `reviewer_registry` | yes | yes | `479bd341ce446649` |
| `segmentation_lock` | yes | yes | `f34afe3c2bb24f27` |
| `split_manifest` | yes | yes | `fa64533dbde35274` |

## Cross-artefact consistency

Each check names two artefacts that must agree. A disagreement means one of them was
regenerated without the other, and the promotion decision would then be computed from a
mixture of two different states.

| check | result | detail |
|---|---|---|
| event group count agrees between grouping and split | PASS | grouping says 45, split manifest says 45 |
| packet count agrees between grouping and split | PASS | grouping says 66, split halves sum to 66 |
| packet count agrees between manifest and grouping | PASS | manifest 66, grouping 66 |
| final artefact agrees on the physical event count | PASS | final 45, grouping 45 |
| split manifest digest matches the value pinned in the decision lock | PASS | lock pinned fa64533dbde352748ed6b20cae0db94cc9a26b4a8498c6e281e82f0fdd4737d7, file is now fa64533dbde352748ed6b20cae0db94cc9a26b4a8498c6e281e82f0fdd4737d7 |
| the decision lock and the frozen artefact agree that no selection ran | PASS | lock selection_state='NOT_PERFORMED', frozen FROZEN_EVALUATION='REFUSED_NOT_OPENED' |
| frozen access count agrees between the frozen artefact and the access log | PASS | frozen artefact 0, access log 0 |
| reviewer count agrees between the agreement artefact and the registry | PASS | agreement lists 0, registry holds 0 |
| adjudication count agrees between the adjudication store and the final artefact | PASS | adjudication 0, final 0 |

## Reviewer annotations

Reviewer annotations are a required promotion input, so their absence is recorded explicitly
rather than by omission.

```
state                      : ABSENT
round 1 reviewer documents : 0
round 2 reviewer documents : 0
registered reviewers       : 0
settled labels             : 0
```

An empty annotation store is not a corrupt one, so it does not fail this audit. It blocks the
promotion decision at the `GROUND_TRUTH_MEASURED` gate instead.

## Pinned digests

```
{
 "split_manifest_digest": "fa64533dbde352748ed6b20cae0db94cc9a26b4a8498c6e281e82f0fdd4737d7",
 "label_store_digest": "f650bd803b1b5233cab21d2c8b89e5b2b557cee5f9554f60ebaf2a12fde93957",
 "event_groups_sha256": "d65db912c9d8336043d743bb839335f01746df57cf157dfab23b8e3294b5555d",
 "decision_lock_sha256": "b564964e43c5d4413c1ebd522d3e0bee6288b5c3a21b1935ea63e811fde79862",
 "frozen_metrics_sha256": "cf004b179b547480168b88639473b9c1b3fc64b9f93a0d7181de65632d87ef62",
 "detection_model_sha256": "166020cd09d86fbc087b3567e98aa6b321258fd8a791ee9f91b2c68cfd75fab2",
 "segmentation_lock_sha256": "f34afe3c2bb24f2703c8e34054e6e218f76c0766fa41b747db93467cb1c56418"
}
```

### On the label-store digest

`label_store_digest` is a digest over an **empty** store. It pins "no labels" rather than
pinning a label set. Verifying it proves that nothing was added or edited since the lock; it
is not evidence that labels exist or that any label is correct.

## Blockers

None.
