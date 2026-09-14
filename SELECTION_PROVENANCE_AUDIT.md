# Selection provenance audit

Provenance is resolved **recursively**. A parameter chosen on clip A and consumed by a layer that also consumes clip B contaminates both, and the contamination reaches every layer downstream of it.

- Transitively contaminated clips: `['video1_kff', 'video2_edwin', 'video4_allindia', 'video5', 'video6']`
- Contaminated if you stop at the first node: `[]`

The gap between those two lines is the entire point of resolving recursively.

## Registered sessions

- Selection-contaminated: ['s_allindia', 's_edwin_kerala', 's_kff_singapore', 's_lindan', 's_pixel6_night', 's_usopen']
- Pre-registered, uninspected: ['s_ardor_2026', 's_ardor_2027', 's_attribution_corpus', 's_whatsapp_0720', 's_whatsapp_0725']

Contaminated sessions can never enter the frozen split. This is not a comment on their quality: they took part in choosing the system's parameters, so measuring the system on them measures the choosing.

## Leakage

- BLOCKING findings: **0**
- UNVERIFIED checks: **15**

UNVERIFIED is not PASS. Pixel, perceptual and temporal-subsequence comparison needs both sides decoded frame by frame, which has not been done here, so the corpus cannot be called independent on the strength of this audit.
