# CONTACT_CLIP_INVENTORY

STEP 1 of CONTACT_EVENT_EVALUATION_CORPUS_REDESIGN.
Machine-readable artefact: `CONTACT_CLIP_INVENTORY.json`.

## Summary

```
clips discovered            : 7
total review packets        : 66
total physical event groups : 45
total labelled events       : 0
identifier collisions       : 0
source files reachable      : 7 / 7
clips with no packets       : ['video21_amateur']
```

## Clip identity is not the filename

content digest of the immutable source descriptor: absolute source path, start second, duration, resolution, fps and frame count. Filenames are NOT the identity: these clips are 30-second windows into longer videos, so several share one file.

Two of these clips come from the same source file at different offsets, so a file digest alone
would collapse distinct clips into one. The immutable identifier is a content digest of the source
DESCRIPTOR recorded at capture time, which stays stable even where the source file is not
reachable from this machine.

a source file that is not reachable from this machine cannot be byte-digested here. The immutable identifier is still stable, because it is a digest of the source DESCRIPTOR recorded at capture time, which does not depend on the file being present.

## Clips

| clip | resolution | fps | frames | duration | packets | event groups | candidate events | labelled | class | identifier |
|---|---|---|---|---|---|---|---|---|---|---|
| `night_portrait` | 720x1280 | 30.0 | 319 | 30.0s | 1 | 1 | 1 | 0 | BADMINTON | `1f1ea59f47d5` |
| `video1_kff` | 1920x1080 | 30.0 | 900 | 30.0s | 16 | 8 | 12 | 0 | BADMINTON | `32396fc97faa` |
| `video21_amateur` | 1920x1080 | 30.0 | 900 | 30.0s | 0 | 0 | 0 | 0 | NEGATIVE_CONTROL | `579a570fe8e6` |
| `video2_edwin` | 1280x720 | 60.0 | 1800 | 30.0s | 16 | 12 | 17 | 0 | BADMINTON | `218c026591d3` |
| `video3_usopen` | 1920x1080 | 30.0 | 900 | 30.0s | 1 | 1 | 1 | 0 | BADMINTON | `63528ffdc6a1` |
| `video4_allindia` | 1280x720 | 30.0 | 900 | 30.0s | 16 | 10 | 17 | 0 | BADMINTON | `810b22e58b33` |
| `video5_lindan` | 1280x720 | 30.0 | 772 | 30.0s | 16 | 13 | 16 | 0 | BADMINTON | `7c4c97adbd74` |

## Sources

- `night_portrait` -> `C:\Users\Welcome\Downloads\Pixel 6 Night video test Badminton Gameplay.mp4`  
  window: start 0.0s, 30.0s; file sha256 `7dde9c2032fcfdcd`
- `video1_kff` -> `C:\Users\Welcome\Downloads\KFF Singapore Badminton Open 2026  Rankireddy_Shetty (IND) [4] vs Lee_Yang (TPE)  R16 - BWF TV (1080p, h264) - Trim.mp4`  
  window: start 200.0s, 30.0s; file sha256 `c3b748e38dc38936`
- `video21_amateur` -> `C:\Users\Welcome\Downloads\21_ Video.mp4`  
  window: start 30.0s, 30.0s; file sha256 `77ada341aa6442fa`
- `video2_edwin` -> `C:\Users\Welcome\Desktop\EDWIN JOY _ KERALA STATE SENIOR RANKING BADMINTON 2026.mp4`  
  window: start 300.0s, 30.0s; file sha256 `4998bd329c80f0d4`
- `video3_usopen` -> `C:\Users\Welcome\Downloads\YONEX US Open 2026  Su Li Yang (TPE) [8] vs Kidambi Srikanth (IND) [5]  F - BWF TV (1080p, h264) - Trim.mp4`  
  window: start 200.0s, 30.0s; file sha256 `ca977719a32e772c`
- `video4_allindia` -> `C:\Users\Welcome\Downloads\s Ashith & Amrutha - ALL INDIA SENIOR RANKING TOURNAMENT - Trim.mp4`  
  window: start 40.0s, 30.0s; file sha256 `09675ecf84361f56`
- `video5_lindan` -> `C:\Users\Welcome\Downloads\Lin Dan Vs. Lee Chong Wei - best rallies and highlights from Asian Championship - Trim.mp4`  
  window: start 0.0s, 30.0s; file sha256 `ea675ebaca6c1b95`

## Content-class disagreements

a clip whose artefacts disagree about whether it is badminton cannot be relied on as either a positive corpus member or a negative control. The disagreement is reported rather than resolved, because resolving it requires watching the footage.

None.

## Duplication

No physical event is shared between clips: the grouping key is clip-scoped, so an incident cannot
span two clips. Duplication is WITHIN clips - 4 clip(s)
contain at least one incident sampled by more than one packet.

Labels: **0**. Every `label_class_counts` entry is zero because no
label exists, not because a class is empty.
