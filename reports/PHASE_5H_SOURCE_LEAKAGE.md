# PHASE 5H - Source leakage

> Frozen gate (outputs/phase5f/source_gate_preregistration.json, sha256 `dd58dc1237f381d1dd8a71e5b6f427a13473ea30aeeac1b489ecae35a2c9816c`): **FAIL** - G1 coverage: ['smash', 'drop', 'clear', 'drive', 'lift', 'net_shot', 'high_serve', 'flick_serve', 'low_serve'] lack >= 2 domains with >= 30 windows from >= 3 matches; G2 association: Cramer's V 1.0000 >= 0.5

Cramér's V is the pass/fail statistic; AUC is diagnostic only (an orientation-free AUC cannot be below 0.5).

Method: Pearson chi-square of the contingency table, V = sqrt(chi2 / (n (min(r,c)-1))), no continuity correction.

| Measure | Value |
|---|---|
| Cramér's V, class x source domain (FROZEN GATE) | 1.0 |
| sample count | 436 |
| Cramér's V, class x Source A/B (reported) | None |
| source AUC, grouped by video | INSUFFICIENT |
| source AUC, grouped by match | INSUFFICIENT |
| player-matched () | INSUFFICIENT |
| frame-rate-matched (30 fps) | INSUFFICIENT |

Contingency table (class x domain): {'clear': {'BFMD': 2}, 'drive': {'BFMD': 9}, 'drop': {'BFMD': 7}, 'flick_serve': {'BFMD': 28}, 'high_serve': {'ShuttleSet': 3}, 'lift': {'BFMD': 19}, 'low_serve': {'ShuttleSet': 313}, 'net_shot': {'BFMD': 38}, 'smash': {'BFMD': 17}}

G1 coverage: {'smash': [], 'drop': [], 'clear': [], 'drive': [], 'lift': [], 'net_shot': ['BFMD'], 'high_serve': [], 'flick_serve': [], 'low_serve': ['ShuttleSet']}
