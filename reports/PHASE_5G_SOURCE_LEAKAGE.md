# PHASE 5G - Source leakage

> Pre-registered gate (sha256 `dd58dc1237f381d1dd8a71e5b6f427a13473ea30aeeac1b489ecae35a2c9816c`): **FAIL** - G1 coverage: ['smash', 'drop', 'clear', 'drive', 'lift', 'net_shot', 'high_serve', 'flick_serve', 'low_serve'] lack >= 2 domains with >= 30 windows from >= 3 matches; G2 association: Cramer's V 1.0000 >= 0.5

The brief quotes 'AUC < 0.5 as pre-registered'. The pre-registered Blocker-2 gate (sha above) is G1 coverage + G2 Cramer's V < 0.5; AUC 0.7142 is the Phase 5E large-effect reference, reported not gating. An orientation-free AUC cannot be below 0.5, so 'AUC < 0.5' could never pass. The pre-registered gate is applied unchanged.

| Measure | Value |
|---|---|
| Phase 5E class-matched AUC | 0.8024 |
| Phase 5F (as last audited) | {'SOURCE_LEAKAGE_AUC': 'INSUFFICIENT (BFMD vs ShuttleSet over the classes both hold, grouped by video; reported - the pre-registered gate is G1+G2)', 'SOURCE_CLASS_COVERAGE': "G1 FAIL (classes without 2 qualifying domains: smash, drop, clear, drive, lift, net_shot, high_serve, flick_serve, low_serve); G2 Cramer's V 1.0 (limit 0.5)", 'FINAL_STATUS': 'NOT_READY_FOR_SPLIT', 'generated_at': '2026-10-01T05:12:42.462234+00:00'} |
| Phase 5G Cramer's V (class x domain) | 1.0 |
| Phase 5G pooled source AUC, grouped by video | INSUFFICIENT |
| ... grouped by match | INSUFFICIENT |
| ... player-matched () | INSUFFICIENT |
| ... frame-rate-matched (30 fps) | INSUFFICIENT |

Coverage (G1): {'smash': [], 'drop': [], 'clear': [], 'drive': [], 'lift': [], 'net_shot': ['BFMD'], 'high_serve': [], 'flick_serve': [], 'low_serve': ['ShuttleSet']}

Contingency table: {'clear': {'BFMD': 2}, 'drive': {'BFMD': 9}, 'drop': {'BFMD': 7}, 'flick_serve': {'BFMD': 28}, 'high_serve': {'ShuttleSet': 3}, 'lift': {'BFMD': 19}, 'low_serve': {'ShuttleSet': 313}, 'net_shot': {'BFMD': 38}, 'smash': {'BFMD': 17}}
