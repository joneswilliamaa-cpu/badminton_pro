# Stroke dataset audit

Generated 2026-09-22T06:56:05 by `scripts/audit_stroke_dataset.py`.

Audited against the production taxonomy in `config/stroke_taxonomy.production.json`. **No label was translated, merged or mapped.** Chinese labels are reported verbatim.


## Sources

| Source | Lang | Labels read | Annotations | Videos | Matches | Extracted frames | Video files | Trainable |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `BFMD` | en | 116 | 56658 | 6 | 6 | 11317 | 12 | **yes** |
| `ShuttleSet22` | zh | 142 | 52356 | 3 | 3 | 0 | 0 | **NO** |
| `S2_doubles` | unknown | 0 | 0 | 0 | 0 | 0 | 0 | **NO** |
| `unified_workspace` | mixed | 5 | 0 | 0 | 0 | 0 | 0 | **NO** |

### Dataset hashes

- `BFMD`: `f7664baa475759eb449af4247e7c46090a720fe0cf5b8503a458a89d51db7f30`
- `ShuttleSet22`: `0d5ea230b73546c6c5212e7f4d8d91f5409ff6702db424a6fab6919e5329b067`
- `S2_doubles`: `ABSENT`
- `unified_workspace`: `0c65fd6954f2430044b6605e0d881c5775bd767640e0caf7988d2ba09cc9c01a`

## Production class coverage

`trainable` counts only instances in a corpus that also has frames or video. A label with no media cannot produce the 104-feature, 31-frame window this model consumes.

| Class | Total instances | Trainable instances | Trainable sources |
| --- | --- | --- | --- |
| `smash` | 2708 | 2708 | BFMD |
| `drop` | 1810 | 1810 | BFMD |
| `clear` | 1212 | 1212 | BFMD |
| `drive` | 1736 | 1736 | BFMD |
| `lift` | 4196 | 4196 | BFMD |
| `net_shot` | 5750 | 5750 | BFMD |
| `high_serve` | 0 | 0 | **NONE** |
| `flick_serve` | 170 | 170 | BFMD |
| `low_serve` | 0 | 0 | **NONE** |

## Serve subtype gate (section 4)

| Subtype | Exists as an independent label | Instances | Held by | Trainable |
| --- | --- | --- | --- | --- |
| `high_serve` | **no** | 0 | none | **no** |
| `flick_serve` | yes | 170 | BFMD | yes |
| `low_serve` | **no** | 0 | none | **no** |

## Every distinct label found, all sources combined

| Label | Instances | In production taxonomy |
| --- | --- | --- |
| `timelinelabels` | 33077 | no |
| `放小球` | 9262 | no |
| `挑球` | 8831 | no |
| `net_shot` | 5750 | yes |
| `擋小球` | 5628 | no |
| `長球` | 5000 | no |
| `lift` | 4196 | yes |
| `殺球` | 4032 | no |
| `切球` | 3942 | no |
| `發短球` | 3054 | no |
| `推球` | 2797 | no |
| `smash` | 2708 | yes |
| `點扣` | 2371 | no |
| `block` | 1838 | no |
| `drop` | 1810 | yes |
| `drive` | 1736 | yes |
| `serve` | 1666 | no |
| `clear` | 1212 | yes |
| `過度切球` | 1087 | no |
| `未知球種` | 1078 | no |
| `發長球` | 1029 | no |
| `push` | 1020 | no |
| `choices` | 943 | no |
| `勾球` | 877 | no |
| `平球` | 794 | no |
| `後場抽平球` | 783 | no |
| `撲球` | 660 | no |
| `防守回挑` | 612 | no |
| `防守回抽` | 493 | no |
| `press` | 310 | no |
| `net_kill` | 186 | no |
| `flick_serve` | 170 | yes |
| `videorectangle` | 36 | no |
| `小平球` | 26 | no |

## Imbalance

- **min_class_count**: 0
- **max_class_count**: 5750
- **max_over_min_ratio**: None
- **ratio_note**: not computable while any production class has 0 trainable instances; a ratio against zero is not a number
- **median_class_count**: 1736
- **classes_with_zero_trainable_instances**: ['high_serve', 'low_serve']
