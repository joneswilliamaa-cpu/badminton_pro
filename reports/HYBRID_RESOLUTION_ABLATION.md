# Hybrid identity resolution: ablation

**Source.** `outputs/hybrid_identity/resolution/ablation.json`, from
`python scripts/hybrid_resolution_ablation.py`:

- measured 2026-10-09;
- code fingerprint `a4fe8d9b94b467db…`;
- pre-registration `60103212…`;
- calibration record `crossing_calibration.json`.

**Every label is MODEL-MADE**, and the "user" in arms 8 is SIMULATED from those labels. These
are development results: they measure the mechanism, never human accuracy or real users. None
of the six clips is an independent test (`MANIFEST.json`); the final test clip was not read.

## 1. Arms (identical data, manifest and scoring code)

| # | arm | what it is |
|---|---|---|
| 1 | legacy | production identity (v1) |
| 2 | V5.1 | existing |
| 3 | V6-P | existing |
| 4a | hybrid v2 | the hybrid without any crossing rule (the reference for clean-clip coverage) |
| 4 | **hybrid v3 (current)** | what shipped before this work: same-half unverified crossings split, jump carries withheld |
| 5 | jump rule only | v3 with `unverified_crossings: false` |
| 6 | every crossing split | v3's first design (every unverified crossing on a confirmed row) |
| 7 | v4 evidence-based resolution | the calibrated, cross-fitted model. **None exists**: no fold met the pre-registered rule, so this arm is v4's automatic stage without evidence decisions and must equal arm 4. It does on every clip |
| 7x | exploratory "sign" / "2σ" | **EXPLORATORY, UNCALIBRATED, NOT ELIGIBLE FOR ANY RELEASE**: equal weights on each clip's own standardized crossing statistics (label-free), threshold 0 or 2 |
| 8 | + simulated confirmation | v3 (user-identity questions) and **v4** (plus continuity / crossing questions about anyone), with a budget of 3, and unbounded |
| 9 | approved ReID / jersey provider | **NOT AVAILABLE**: none is owner-approved. 9x = 7x sign plus the benchmark-only DINOv2 channel |

**Column definitions:**

| column | meaning |
|---|---|
| coverage | labelled observations given an identity |
| unresolved | 1 − coverage |
| wrong-person share | identified observations whose person is not their identity's majority person (a split is not a wrong person) |
| 95 % intervals | 1,000 bootstrap resamples of whole tracks |
| resolver s | in-process seconds of the arm (assisted arms include every re-resolution) |

## 2. Results per clip

### `upload_85833c4c32` (development, doubles)

| arm | IDF1 | IDP | IDR | coverage (95 % CI) | unresolved | false merges (same-team) | false splits | switches | frag. | wrong-person share (95 % CI) | questions | resolver s |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 legacy | 0.312 | 0.491 | 0.228 | 0.465 (0.285–0.650) | 0.535 | 6 (6) | 4 | 11 | 9 | 0.270 (0.101–0.321) | — | 0.24 |
| 2 V5.1 | 0.409 | 0.618 | 0.305 | 0.494 (0.311–0.646) | 0.506 | 4 (4) | 3 | 8 | 6 | 0.174 (0.036–0.267) | — | 0.37 |
| 3 V6-P | 0.409 | 0.618 | 0.305 | 0.494 (0.311–0.646) | 0.506 | 4 (4) | 3 | 8 | 6 | 0.174 (0.036–0.267) | — | 1.96 |
| 4a hybrid v2 | 0.182 | 0.502 | 0.111 | 0.222 (0.066–0.452) | 0.778 | 2 (2) | 2 | 3 | 3 | 0.086 (0.000–0.210) | — | 0.37 |
| 4 hybrid v3 (current) | 0.177 | 0.763 | 0.100 | 0.131 (0.000–0.305) | 0.869 | 0 (0) | 1 | 1 | 1 | 0.000 (0.000–0.000) | — | 0.40 |
| 5 jump rule only | 0.183 | 0.521 | 0.111 | 0.214 (0.064–0.426) | 0.786 | 1 (1) | 1 | 2 | 2 | 0.052 (0.000–0.153) | — | 0.53 |
| 6 every crossing split | 0.179 | 0.855 | 0.100 | 0.117 (0.000–0.272) | 0.883 | 0 (0) | 1 | 1 | 1 | 0.000 (0.000–0.000) | — | 0.40 |
| 7 v4 evidence (no calibrated model) | 0.177 | 0.763 | 0.100 | 0.131 (0.000–0.305) | 0.869 | 0 (0) | 1 | 1 | 1 | 0.000 (0.000–0.000) | — | 0.43 |
| 7x exploratory sign | 0.177 | 0.763 | 0.100 | 0.131 (0.000–0.305) | 0.869 | 0 (0) | 1 | 1 | 1 | 0.000 (0.000–0.000) | — | 0.41 |
| 7x exploratory 2σ | 0.177 | 0.763 | 0.100 | 0.131 (0.000–0.305) | 0.869 | 0 (0) | 1 | 1 | 1 | 0.000 (0.000–0.000) | — | 0.42 |
| 8 v3 + 3 answers | 0.177 | 0.763 | 0.100 | 0.131 (0.000–0.305) | 0.869 | 0 (0) | 1 | 1 | 1 | 0.000 (0.000–0.000) | 3 | 1.52 |
| 8 v3 + unbounded | 0.367 | 0.882 | 0.232 | 0.263 (0.111–0.455) | 0.737 | 0 (0) | 1 | 1 | 1 | 0.000 (0.000–0.000) | 13 | 21.69 |
| 8 **v4 + 3 answers** | 0.172 | 0.623 | 0.100 | 0.161 (0.035–0.345) | 0.839 | 0 (0) | 1 | 1 | 1 | 0.000 (0.000–0.000) | 3 | 2.27 |
| 8 **v4 + unbounded** | 0.359 | 0.793 | 0.232 | 0.293 (0.143–0.500) | 0.707 | 0 (0) | 1 | 1 | 1 | 0.000 (0.000–0.000) | 18 | 30.18 |
| 9x sign + benchmark embedding | 0.177 | 0.763 | 0.100 | 0.131 (0.000–0.305) | 0.869 | 0 (0) | 1 | 1 | 1 | 0.000 (0.000–0.000) | — | 0.43 |

### `heldout_compilation_560` (development, doubles)

| arm | IDF1 | IDP | IDR | coverage (95 % CI) | unresolved | false merges (same-team) | false splits | switches | frag. | wrong-person share (95 % CI) | questions | resolver s |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 legacy | 0.118 | 0.517 | 0.066 | 0.128 (0.054–0.200) | 0.872 | 1 (1) | 3 | 5 | 5 | 0.084 (0.000–0.272) | — | 0.54 |
| 2 V5.1 | 0.121 | 1.000 | 0.064 | 0.064 (0.018–0.113) | 0.936 | 0 (0) | 0 | 0 | 0 | 0.000 (0.000–0.000) | — | 1.14 |
| 3 V6-P | 0.121 | 1.000 | 0.064 | 0.064 (0.018–0.113) | 0.936 | 0 (0) | 0 | 0 | 0 | 0.000 (0.000–0.000) | — | 3.90 |
| 4a hybrid v2 | 0.064 | 1.000 | 0.033 | 0.033 (0.000–0.076) | 0.967 | 0 (0) | 0 | 0 | 0 | 0.000 (0.000–0.000) | — | 0.54 |
| 4 hybrid v3 (current) | 0.032 | 1.000 | 0.016 | 0.016 (0.000–0.050) | 0.984 | 0 (0) | 0 | 0 | 0 | 0.000 (0.000–0.000) | — | 0.61 |
| 5 jump rule only | 0.064 | 1.000 | 0.033 | 0.033 (0.000–0.076) | 0.967 | 0 (0) | 0 | 0 | 0 | 0.000 (0.000–0.000) | — | 0.57 |
| 6 every crossing split | 0.032 | 1.000 | 0.016 | 0.016 (0.000–0.050) | 0.984 | 0 (0) | 0 | 0 | 0 | 0.000 (0.000–0.000) | — | 0.58 |
| 7 v4 evidence (no calibrated model) | 0.032 | 1.000 | 0.016 | 0.016 (0.000–0.050) | 0.984 | 0 (0) | 0 | 0 | 0 | 0.000 (0.000–0.000) | — | 0.62 |
| 7x exploratory sign | 0.064 | 1.000 | 0.033 | 0.033 (0.000–0.076) | 0.967 | 0 (0) | 0 | 0 | 0 | 0.000 (0.000–0.000) | — | 0.61 |
| 7x exploratory 2σ | 0.064 | 1.000 | 0.033 | 0.033 (0.000–0.076) | 0.967 | 0 (0) | 0 | 0 | 0 | 0.000 (0.000–0.000) | — | 0.59 |
| 8 v3 + 3 answers | 0.042 | 1.000 | 0.021 | 0.021 (0.000–0.056) | 0.979 | 0 (0) | 0 | 0 | 0 | 0.000 (0.000–0.000) | 3 | 2.42 |
| 8 v3 + unbounded | 0.282 | 1.000 | 0.165 | 0.165 (0.060–0.253) | 0.836 | 0 (0) | 0 | 0 | 0 | 0.000 (0.000–0.000) | 20 | 63.91 |
| 8 **v4 + 3 answers** | 0.071 | 1.000 | 0.037 | 0.037 (0.000–0.079) | 0.963 | 0 (0) | 0 | 0 | 0 | 0.000 (0.000–0.000) | 3 | 3.27 |
| 8 **v4 + unbounded** | 0.307 | 1.000 | 0.181 | 0.181 (0.083–0.260) | 0.819 | 0 (0) | 0 | 0 | 0 | 0.000 (0.000–0.000) | 20 | 68.04 |
| 9x sign + benchmark embedding | 0.064 | 1.000 | 0.033 | 0.033 (0.000–0.076) | 0.967 | 0 (0) | 0 | 0 | 0 | 0.000 (0.000–0.000) | — | 0.59 |

### `heldout_ashith_1000` (validation, doubles)

| arm | IDF1 | IDP | IDR | coverage (95 % CI) | unresolved | false merges (same-team) | false splits | switches | frag. | wrong-person share (95 % CI) | questions | resolver s |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 legacy | 0.810 | 1.000 | 0.680 | 0.680 (0.245–0.993) | 0.320 | 0 (0) | 0 | 0 | 0 | 0.000 (0.000–0.000) | — | 0.29 |
| 2 V5.1 | 0.997 | 1.000 | 0.993 | 0.993 (0.985–1.000) | 0.007 | 0 (0) | 0 | 0 | 0 | 0.000 (0.000–0.000) | — | 0.40 |
| 3 V6-P | 0.997 | 1.000 | 0.993 | 0.993 (0.985–1.000) | 0.007 | 0 (0) | 0 | 0 | 0 | 0.000 (0.000–0.000) | — | 2.57 |
| 4a hybrid v2 | 0.954 | 1.000 | 0.913 | 0.913 (0.715–0.993) | 0.087 | 0 (0) | 0 | 0 | 0 | 0.000 (0.000–0.000) | — | 0.16 |
| 4 hybrid v3 (current) | 0.157 | 1.000 | 0.085 | 0.085 (0.000–0.125) | 0.915 | 0 (0) | 0 | 0 | 0 | 0.000 (0.000–0.000) | — | 0.23 |
| 5 jump rule only | 0.954 | 1.000 | 0.913 | 0.913 (0.715–0.993) | 0.087 | 0 (0) | 0 | 0 | 0 | 0.000 (0.000–0.000) | — | 0.16 |
| 6 every crossing split | 0.157 | 1.000 | 0.085 | 0.085 (0.000–0.125) | 0.915 | 0 (0) | 0 | 0 | 0 | 0.000 (0.000–0.000) | — | 0.38 |
| 7 v4 evidence (no calibrated model) | 0.157 | 1.000 | 0.085 | 0.085 (0.000–0.125) | 0.915 | 0 (0) | 0 | 0 | 0 | 0.000 (0.000–0.000) | — | 0.24 |
| 7x exploratory sign | 0.236 | 1.000 | 0.134 | 0.134 (0.046–0.295) | 0.867 | 0 (0) | 0 | 0 | 0 | 0.000 (0.000–0.000) | — | 0.22 |
| 7x exploratory 2σ | 0.236 | 1.000 | 0.134 | 0.134 (0.046–0.295) | 0.867 | 0 (0) | 0 | 0 | 0 | 0.000 (0.000–0.000) | — | 0.23 |
| 8 v3 + 3 answers | 0.201 | 1.000 | 0.112 | 0.112 (0.000–0.171) | 0.888 | 0 (0) | 0 | 0 | 0 | 0.000 (0.000–0.000) | 3 | 0.76 |
| 8 v3 + unbounded | 0.630 | 1.000 | 0.460 | 0.460 (0.144–0.766) | 0.540 | 0 (0) | 0 | 0 | 0 | 0.000 (0.000–0.000) | 12 | 5.26 |
| 8 **v4 + 3 answers** | 0.954 | 1.000 | 0.913 | 0.913 (0.715–0.993) | 0.087 | 0 (0) | 0 | 0 | 0 | 0.000 (0.000–0.000) | 3 | 1.06 |
| 8 **v4 + unbounded** | 0.981 | 1.000 | 0.963 | 0.963 (0.917–0.997) | 0.037 | 0 (0) | 0 | 0 | 0 | 0.000 (0.000–0.000) | 4 | 4.02 |
| 9x sign + benchmark embedding | 0.236 | 1.000 | 0.134 | 0.134 (0.046–0.295) | 0.867 | 0 (0) | 0 | 0 | 0 | 0.000 (0.000–0.000) | — | 0.24 |

### `video5_s0` (regression, singles)

| arm | IDF1 | IDP | IDR | coverage (95 % CI) | unresolved | false merges (same-team) | false splits | switches | frag. | wrong-person share (95 % CI) | questions | resolver s |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 legacy | 0.805 | 0.857 | 0.760 | 0.887 (0.619–1.000) | 0.113 | 0 (0) | 1 | 2 | 1 | 0.000 (0.000–0.000) | — | 0.02 |
| 2 V5.1 | 0.862 | 0.917 | 0.813 | 0.886 (0.619–1.000) | 0.114 | 0 (0) | 1 | 1 | 1 | 0.000 (0.000–0.000) | — | 0.02 |
| 3 V6-P | 0.862 | 0.917 | 0.813 | 0.886 (0.619–1.000) | 0.114 | 0 (0) | 1 | 1 | 1 | 0.000 (0.000–0.000) | — | 0.10 |
| 4a hybrid v2 | 0.897 | 1.000 | 0.813 | 0.813 (0.458–1.000) | 0.187 | 0 (0) | 0 | 0 | 0 | 0.000 (0.000–0.000) | — | 0.00 |
| 4 hybrid v3 (current) | 0.897 | 1.000 | 0.813 | 0.813 (0.458–1.000) | 0.187 | 0 (0) | 0 | 0 | 0 | 0.000 (0.000–0.000) | — | 0.01 |
| 5 jump rule only | 0.897 | 1.000 | 0.813 | 0.813 (0.458–1.000) | 0.187 | 0 (0) | 0 | 0 | 0 | 0.000 (0.000–0.000) | — | 0.00 |
| 6 every crossing split | 0.463 | 1.000 | 0.301 | 0.301 (0.097–0.695) | 0.699 | 0 (0) | 0 | 0 | 0 | 0.000 (0.000–0.000) | — | 0.01 |
| 7 v4 evidence (no calibrated model) | 0.897 | 1.000 | 0.813 | 0.813 (0.458–1.000) | 0.187 | 0 (0) | 0 | 0 | 0 | 0.000 (0.000–0.000) | — | 0.01 |
| 7x exploratory sign | 0.897 | 1.000 | 0.813 | 0.813 (0.458–1.000) | 0.187 | 0 (0) | 0 | 0 | 0 | 0.000 (0.000–0.000) | — | 0.01 |
| 7x exploratory 2σ | 0.897 | 1.000 | 0.813 | 0.813 (0.458–1.000) | 0.187 | 0 (0) | 0 | 0 | 0 | 0.000 (0.000–0.000) | — | 0.01 |
| 8 v3 + 3 answers | 0.897 | 1.000 | 0.813 | 0.813 (0.458–1.000) | 0.187 | 0 (0) | 0 | 0 | 0 | 0.000 (0.000–0.000) | 1 | 0.01 |
| 8 v3 + unbounded | 0.897 | 1.000 | 0.813 | 0.813 (0.458–1.000) | 0.187 | 0 (0) | 0 | 0 | 0 | 0.000 (0.000–0.000) | 1 | 0.01 |
| 8 **v4 + 3 answers** | 0.897 | 1.000 | 0.813 | 0.813 (0.458–1.000) | 0.187 | 0 (0) | 0 | 0 | 0 | 0.000 (0.000–0.000) | 1 | 0.01 |
| 8 **v4 + unbounded** | 0.897 | 1.000 | 0.813 | 0.813 (0.458–1.000) | 0.187 | 0 (0) | 0 | 0 | 0 | 0.000 (0.000–0.000) | 1 | 0.01 |
| 9x sign + benchmark embedding | 0.897 | 1.000 | 0.813 | 0.813 (0.458–1.000) | 0.187 | 0 (0) | 0 | 0 | 0 | 0.000 (0.000–0.000) | — | 0.01 |

### `upload_acde4ff912` (regression, doubles)

| arm | IDF1 | IDP | IDR | coverage (95 % CI) | unresolved | false merges (same-team) | false splits | switches | frag. | wrong-person share (95 % CI) | questions | resolver s |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 legacy | 1.000 | 1.000 | 1.000 | 1.000 (1.000–1.000) | 0.000 | 0 (0) | 0 | 0 | 0 | 0.000 (0.000–0.000) | — | 0.01 |
| 2 V5.1 | 1.000 | 1.000 | 1.000 | 1.000 (1.000–1.000) | 0.000 | 0 (0) | 0 | 0 | 0 | 0.000 (0.000–0.000) | — | 0.02 |
| 3 V6-P | 1.000 | 1.000 | 1.000 | 1.000 (1.000–1.000) | 0.000 | 0 (0) | 0 | 0 | 0 | 0.000 (0.000–0.000) | — | 0.19 |
| 4a hybrid v2 | 1.000 | 1.000 | 1.000 | 1.000 (1.000–1.000) | 0.000 | 0 (0) | 0 | 0 | 0 | 0.000 (0.000–0.000) | — | 0.00 |
| 4 hybrid v3 (current) | 0.705 | 1.000 | 0.544 | 0.544 (0.000–1.000) | 0.456 | 0 (0) | 0 | 0 | 0 | 0.000 (0.000–0.000) | — | 0.00 |
| 5 jump rule only | 1.000 | 1.000 | 1.000 | 1.000 (1.000–1.000) | 0.000 | 0 (0) | 0 | 0 | 0 | 0.000 (0.000–0.000) | — | 0.00 |
| 6 every crossing split | 0.705 | 1.000 | 0.544 | 0.544 (0.000–1.000) | 0.456 | 0 (0) | 0 | 0 | 0 | 0.000 (0.000–0.000) | — | 0.00 |
| 7 v4 evidence (no calibrated model) | 0.705 | 1.000 | 0.544 | 0.544 (0.000–1.000) | 0.456 | 0 (0) | 0 | 0 | 0 | 0.000 (0.000–0.000) | — | 0.00 |
| 7x exploratory sign | 0.705 | 1.000 | 0.544 | 0.544 (0.000–1.000) | 0.456 | 0 (0) | 0 | 0 | 0 | 0.000 (0.000–0.000) | — | 0.00 |
| 7x exploratory 2σ | 0.705 | 1.000 | 0.544 | 0.544 (0.000–1.000) | 0.456 | 0 (0) | 0 | 0 | 0 | 0.000 (0.000–0.000) | — | 0.00 |
| 8 v3 + 3 answers | 0.705 | 1.000 | 0.544 | 0.544 (0.000–1.000) | 0.456 | 0 (0) | 0 | 0 | 0 | 0.000 (0.000–0.000) | 1 | 0.01 |
| 8 v3 + unbounded | 0.705 | 1.000 | 0.544 | 0.544 (0.000–1.000) | 0.456 | 0 (0) | 0 | 0 | 0 | 0.000 (0.000–0.000) | 1 | 0.01 |
| 8 **v4 + 3 answers** | 0.705 | 1.000 | 0.544 | 0.544 (0.000–1.000) | 0.456 | 0 (0) | 0 | 0 | 0 | 0.000 (0.000–0.000) | 2 | 0.01 |
| 8 **v4 + unbounded** | 0.705 | 1.000 | 0.544 | 0.544 (0.000–1.000) | 0.456 | 0 (0) | 0 | 0 | 0 | 0.000 (0.000–0.000) | 2 | 0.01 |
| 9x sign + benchmark embedding | 0.705 | 1.000 | 0.544 | 0.544 (0.000–1.000) | 0.456 | 0 (0) | 0 | 0 | 0 | 0.000 (0.000–0.000) | — | 0.00 |

### `upload_0e46ae10d1` (regression, singles)

| arm | IDF1 | IDP | IDR | coverage (95 % CI) | unresolved | false merges (same-team) | false splits | switches | frag. | wrong-person share (95 % CI) | questions | resolver s |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 legacy | 0.995 | 1.000 | 0.990 | 0.990 (0.990–0.990) | 0.010 | 0 (0) | 0 | 0 | 0 | 0.000 (0.000–0.000) | — | 0.01 |
| 2 V5.1 | 0.995 | 1.000 | 0.990 | 0.990 (0.990–0.990) | 0.010 | 0 (0) | 0 | 0 | 0 | 0.000 (0.000–0.000) | — | 0.02 |
| 3 V6-P | 0.995 | 1.000 | 0.990 | 0.990 (0.990–0.990) | 0.010 | 0 (0) | 0 | 0 | 0 | 0.000 (0.000–0.000) | — | 0.11 |
| 4a hybrid v2 | 0.995 | 1.000 | 0.990 | 0.990 (0.990–0.990) | 0.010 | 0 (0) | 0 | 0 | 0 | 0.000 (0.000–0.000) | — | 0.00 |
| 4 hybrid v3 (current) | 0.759 | 1.000 | 0.612 | 0.612 (0.238–0.990) | 0.389 | 0 (0) | 0 | 0 | 0 | 0.000 (0.000–0.000) | — | 0.01 |
| 5 jump rule only | 0.995 | 1.000 | 0.990 | 0.990 (0.990–0.990) | 0.010 | 0 (0) | 0 | 0 | 0 | 0.000 (0.000–0.000) | — | 0.00 |
| 6 every crossing split | 0.000 | — | 0.000 | 0.000 (0.000–0.000) | 1.000 | 0 (0) | 0 | 0 | 0 | — (—) | — | 0.01 |
| 7 v4 evidence (no calibrated model) | 0.759 | 1.000 | 0.612 | 0.612 (0.238–0.990) | 0.389 | 0 (0) | 0 | 0 | 0 | 0.000 (0.000–0.000) | — | 0.01 |
| 7x exploratory sign | 0.759 | 1.000 | 0.612 | 0.612 (0.238–0.990) | 0.389 | 0 (0) | 0 | 0 | 0 | 0.000 (0.000–0.000) | — | 0.01 |
| 7x exploratory 2σ | 0.759 | 1.000 | 0.612 | 0.612 (0.238–0.990) | 0.389 | 0 (0) | 0 | 0 | 0 | 0.000 (0.000–0.000) | — | 0.01 |
| 8 v3 + 3 answers | 0.945 | 1.000 | 0.895 | 0.895 (0.802–0.990) | 0.105 | 0 (0) | 0 | 0 | 0 | 0.000 (0.000–0.000) | 3 | 0.02 |
| 8 v3 + unbounded | 0.945 | 1.000 | 0.895 | 0.895 (0.802–0.990) | 0.105 | 0 (0) | 0 | 0 | 0 | 0.000 (0.000–0.000) | 3 | 0.02 |
| 8 **v4 + 3 answers** | 0.995 | 1.000 | 0.990 | 0.990 (0.990–0.990) | 0.010 | 0 (0) | 0 | 0 | 0 | 0.000 (0.000–0.000) | 2 | 0.01 |
| 8 **v4 + unbounded** | 0.995 | 1.000 | 0.990 | 0.990 (0.990–0.990) | 0.010 | 0 (0) | 0 | 0 | 0 | 0.000 (0.000–0.000) | 2 | 0.01 |
| 9x sign + benchmark embedding | 0.759 | 1.000 | 0.612 | 0.612 (0.238–0.990) | 0.389 | 0 (0) | 0 | 0 | 0 | 0.000 (0.000–0.000) | — | 0.01 |


## 3. What the ablation shows

**1. False merges: v3 and v4 are the only hybrid arms with zero on every clip** (and zero
wrong-person observations).

- The dev clip's 2 same-team merges (arm 4a) return with the jump rule alone (1 merge, arm 5).
- Legacy has 6 same-team merges on the dev clip; V5.1 and V6-P have 4.

**2. Clean-clip coverage: the automatic arms cannot recover it, and the assisted v4 arm can.**

| clip (0 merges under v2) | v2 coverage | v3 / v4 automatic | **v4 + 3 answers** | v4 unbounded (answers) |
|---|---|---|---|---|
| `heldout_ashith_1000` (validation) | 0.913 | 0.085 | **0.913** | 0.963 (4) |
| `upload_0e46ae10d1` | 0.990 | 0.612 | **0.990** | 0.990 (2) |
| `heldout_compilation_560` | 0.033 | 0.016 | **0.037** | 0.181 (20) |
| `video5_s0` | 0.813 | 0.813 | 0.813 | 0.813 (1) |
| `upload_acde4ff912` | 1.000 | 0.544 | **0.544** | 0.544 (2) |

- On the validation clip, two "same player throughout" answers restore what v3 withholds from
  29 benign teammate crossings. v3's own question flow needs 12 answers for 0.460.
- `upload_acde4ff912` is **not recovered**. Its one crossing is at the very end of the clip.
  It is asked about, but the simulated user answers "not sure", because the model-made labels
  have no person in the few frames after the crossing. A person looking at the review card may
  well be able to answer; the simulation cannot claim it.

**3. The exploratory evidence arms recover little, even untrusted.**

- **Few events are evaluable.** On the validation clip 44 of 56 events are not evaluable (a
  track does not continue, or a window is empty).
- **Decisions are sparse:** 11 SAME decisions, coverage 0.085 → 0.134.
- **They made no merge here.** On the dev clip "sign" decided 8 SAME and 2 DIFFERENT. The case-1
  swap was not among the SAME.
- **That is not evidence of safety.** One labelled swap cannot bound a false-merge rate
  (`HYBRID_RESOLUTION_AUDIT.md` §4).
- **The benchmark-only DINOv2 channel (9x) changes nothing** relative to 7x.

**4. Precision versus coverage.**

- **The 3-answer v4 arm on the dev clip:**
  - raises coverage (0.131 → 0.161);
  - lowers identity precision (0.763 → 0.623) with **no wrong-person observation**.
- **Why precision drops:** the restored segments belong to BEARD's second automatic identity
  (P8). That is the cross-cut split behind H1 (`HYBRID_RESOLUTION_AUDIT.md` §5), and identity
  precision charges a split.
- **The unbounded arm:** the user localized the dev clip's swap (one "swapped" answer, one "no
  swap" answer).

**5. Mistakes the answers made.** Every assisted arm, on every clip:

| check | result |
|---|---|
| observations made wrong | 0 |
| wrong identities after confirmation | 0 |
| poisoned gallery entries | 0 |

`gallery_admitted_auto` (LOW-trust entries the policy would admit for the user) is 0-2 per clip.

**6. Per category, v3 → v4 + 3 answers** (`ablation.json` → `scenarios`):

| clip | same kit | post cut | occlusion |
|---|---|---|---|
| validation | 0.085 → 0.913 | 0.133 → 0.999 | 0.026 → 0.914 |
| `0e46` | — | — | 0.442 → 1.000 |

Precision is unchanged at 1.0 in all of these.

## 4. Coverage recovered per question

Coverage gained over the same arm without answers, divided by the questions asked:

| clip | v3, 3 answers | **v4, 3 answers** | v3 unbounded | v4 unbounded |
|---|---|---|---|---|
| `heldout_ashith_1000` | 0.009 | **0.276** | 0.031 | 0.219 |
| `upload_0e46ae10d1` | 0.095 | **0.189** | 0.095 | 0.189 |
| `upload_85833c4c32` | 0.000 | 0.010 | 0.010 | 0.009 |
| `heldout_compilation_560` | 0.002 | 0.007 | 0.007 | 0.008 |

## 5. Limits of this evidence

- **Development data only.** Model-made labels on six clips from four source videos, all of
  which informed the design.
- **Wide intervals.** The track-clustered intervals are wide wherever a clip has few tracks:
  `upload_acde4ff912` 0.000–1.000, validation automatic 0.000–0.125.
- **Simulated answers.** The simulated user is an oracle on model labels: it never misclicks,
  never misreads a picture, and is "not sure" exactly where the labels are. Real users (R07)
  and blind human ground truth (R11-R13) are required before any claim
  (`HYBRID_RESOLUTION_HUMAN_EVALUATION.md`).
