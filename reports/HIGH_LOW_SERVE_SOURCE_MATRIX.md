# High / Low / Flick Serve source matrix

One row per source. Production-class counts follow `scripts/serve_label_policy.py`; `needs review` is never folded into a class. Generated from `reports/serve_dataset_audit.json`.

| Source | High Serve | Low Serve | Flick Serve | Generic Serve | Needs review | Basis / note |
|---|---|---|---|---|---|---|
| BFMD | 0 | 0 | 85 | 833 | 0 | flick = explicit flick_serve; generic 'serve' -> MANUAL_REVIEW |
| BadmintonDB | 0 | 0 | 45 | 811 | 0 | counted from the 9 primary JSON files |
| Fine-Badminton (Zenodo, temporal action localization) | 21 | 0 | 0 | 0 | 552 | serve labels in the CSVs: {'Short Serve': 449, '发小球': 67, 'Flat Serve': 26, 'High Serve': 21, '发平高球': 8, '发高远球': 2}; mapped per label under the policy |
| FineBadminton / Finebadminton-20K (ACM MM 2025) | 228 | 0 | 0 | 12 | 1825 | review = short serve (undocumented) 1719 + high+flick (contradictory) 105 + high+short 1 |
| VideoBadminton | 0 | 880 | 0 | 0 | 990 | low = Short Serve by the source's published definition (decodable clips); review = Long Serve (high OR flick) |
| ShuttleSet (KDD 2023) | 0 | 1518 | 0 | 0 | 906 | low = short serve meeting LOW_SERVE_BY_LANDING_HEIGHT; review = long serves + short serves without the evidence |
| ShuttleSet22 (IJCAI 2023 CoachAI Challenge) | 0 | 2624 | 0 | 0 | 1033 | low = short serve meeting LOW_SERVE_BY_LANDING_HEIGHT; review = long serves + short serves without the evidence |
| S² Doubles Dataset | 0 | 143 | 0 | 0 | 64 | low = short serve meeting LOW_SERVE_BY_LANDING_HEIGHT; review = long serves + short serves without the evidence |
| TemPose (CVPRW 2023) | 0 | 0 | 0 | 0 | 0 | no serve-type labels available to count |
| Badminton-hit-detection | 0 | 0 | 0 | 0 | 0 | no serve-type labels available to count |
| Badminton Activity Recognition (BAR) | 0 | 0 | 0 | 0 | 0 | no serve-type labels available to count |
| MultiSenseBadminton (Scientific Data 2024) | 0 | 0 | 0 | 0 | 0 | no serve-type labels available to count |
| Five-IMU Wearable Sensor Dataset for Subject-Independent Badminton Stroke Recognition | 0 | 0 | 0 | 0 | 0 | no serve-type labels available to count |
| A Video-Based Frame-Level Dataset of Badminton Player Movements for Motion Analysis | 0 | 0 | 0 | 0 | 0 | no serve-type labels available to count |
| Service-fault / service-height repositories | 0 | 0 | 0 | 0 | 0 | no serve-type labels available to count |

## Mapping bases

| Basis | Meaning |
|---|---|
| EXPLICIT_NAME | the source label names the production class itself (High Serve / Low Serve / Flick Serve). Direct. |
| DOCUMENTED_DEFINITION | the source's own published definition of its label matches the production definition. Both quotes are recorded. Direct. |
| EVIDENCE_RULE | the label maps only when a named per-event field satisfies an existing project rule (config/stroke_attribute_schema.json serve_evidence_rules); otherwise REVIEW_REQUIRED. |
| GENERIC | a serve with no subtype. SERVE EVENT -> MANUAL_REVIEW. Never High Serve, never Low Serve. |
| UNDOCUMENTED | a subtype name with no published definition. Not assumed equal to a production class. REVIEW_REQUIRED. |
| COVERS_TWO_CLASSES | the source definition spans two production classes (e.g. a long serve is high OR flick). REVIEW_REQUIRED. |
| CONTRADICTORY | one event carries two mutually exclusive production subtypes. REVIEW_REQUIRED. |
| NOT_IN_TAXONOMY | a serve type the frozen taxonomy has no class for. REVIEW_REQUIRED, never forced into a class. |

## Every recorded label mapping

| Source | Label | Result | Basis | Justification |
|---|---|---|---|---|
| BFMD | serve | MANUAL_REVIEW | GENERIC | BFMD's 'serve' carries serve_type 'unspecified_serve' on every row. |
| BFMD | flick_serve | flick_serve | EXPLICIT_NAME | BFMD labels this subtype by name; serve_type 'flick_serve'. |
| BadmintonDB | Serve | MANUAL_REVIEW | GENERIC | no subtype is annotated. |
| BadmintonDB | Flick-Serve | flick_serve | EXPLICIT_NAME | named subtype. |
| Fine-Badminton | High Serve | high_serve | EXPLICIT_NAME | one of the README's 29 named categories. |
| Fine-Badminton | Short Serve | REVIEW_REQUIRED | UNDOCUMENTED | named, not defined: the README says only that names came from consultation with athletes. Not assumed to be Low Serve. |
| Fine-Badminton | Flat Serve | REVIEW_REQUIRED | NOT_IN_TAXONOMY | the frozen taxonomy has no flat serve; it is not forced into flick or high. |
| Fine-Badminton | 发小球 | REVIEW_REQUIRED | UNDOCUMENTED | a Chinese label found in the files but outside the README's 29 categories (literally 'serve small ball'). The source gives no translation; none is assumed. |
| Fine-Badminton | 发平高球 | REVIEW_REQUIRED | UNDOCUMENTED | Chinese label outside the documented 29 (literally 'serve flat-high ball'). |
| Fine-Badminton | 发高远球 | REVIEW_REQUIRED | UNDOCUMENTED | Chinese label outside the documented 29 (literally 'serve high-far ball'). Not assumed to be High Serve without the source's own definition. |
| FineBadminton-20K | high serve | high_serve | EXPLICIT_NAME | subtype named High Serve, when it is the ONLY subtype on the hit. |
| FineBadminton-20K | flick serve | flick_serve | EXPLICIT_NAME | subtype named Flick Serve, when it is the ONLY subtype on the hit. |
| FineBadminton-20K | short serve | REVIEW_REQUIRED | UNDOCUMENTED | the paper publishes no definition of 'short serve'. Measured: on the 9 broadcasts shared with ShuttleSet every matched FineBadminton short serve is a ShuttleSet short serve, but a ShuttleSet short serve is itself low_serve only under LOW_SERVE_BY_LANDING_HEIGHT. |
| FineBadminton-20K | flick serve+high serve | REVIEW_REQUIRED | CONTRADICTORY | high_serve and flick_serve are separate production classes; one hit carries both. |
| FineBadminton-20K | high serve+short serve | REVIEW_REQUIRED | CONTRADICTORY | one hit carries two mutually exclusive subtypes. |
| FineBadminton-20K | (none) | MANUAL_REVIEW | GENERIC | hit type 'serve' with an empty subtype list. |
| VideoBadminton | Short Serve | low_serve | DOCUMENTED_DEFINITION | source: 'A serve that just clears the net and lands near the front of the service court.' production: 'just clears the net into the front of the service court'. Same trajectory, same target. |
| VideoBadminton | Long Serve | REVIEW_REQUIRED | COVERS_TWO_CLASSES | source: 'A serve that targets the back of the service court.' Both high_serve and flick_serve target the back; the definition does not separate them. |
| ShuttleSet | 發短球 | low_serve | EVIDENCE_RULE | short serve AND landing_height == 2 (met below the net). Otherwise REVIEW_REQUIRED. |
| ShuttleSet | 發長球 | REVIEW_REQUIRED | COVERS_TWO_CLASSES | a long serve is high OR flick (serve_evidence_rules.HIGH_VS_FLICK: UNRESOLVABLE_FROM_ANY_ANNOTATION). |
| ShuttleSet22 | 發短球 | low_serve | EVIDENCE_RULE | as ShuttleSet. |
| ShuttleSet22 | 發長球 | REVIEW_REQUIRED | COVERS_TWO_CLASSES | as ShuttleSet. |
| S2 | 發短球 | low_serve | EVIDENCE_RULE | via S2 return_height == 2 (S2 README: '1: over net, 2: below net'). |
| S2 | 發長球 | REVIEW_REQUIRED | COVERS_TWO_CLASSES | as ShuttleSet. |
