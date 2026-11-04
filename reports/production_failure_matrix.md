# Failure isolation and input handling

Written for whoever operates this system and has to predict what a user sees when
something breaks.

Each component was removed and the pipeline re-run on a real analysis
(`upload_5f3b8c2ce1`, 810 frames). The question is not "does it still work" — it is
"does it say what is missing, or does it invent a replacement".

---

## 1. Component removal

| Removed | Crashed? | Contact layer | Stroke layer | Events | Fabricated? |
| --- | --- | --- | --- | --- | --- |
| Contact detector | No | `available: false` | `available: false` | 0 | No |
| Stroke classifier | No | `available: true` | `available: false` | 9 | No — contacts kept, no labels invented |
| Both event models | No | `available: false` | `available: false` | 0 | No |
| Court geometry (all frames) | No | `available: false` | `available: false` | 0 | No |
| Player detections (all frames) | No | `available: true` | `available: true` | 2 | **No — see below** |
| Shuttle detections (all frames) | No | `available: true` | `available: false` | 0 | No |

**6 of 6 degraded without raising.** No scenario crashed the application.

### The one that needed checking

Removing *all* player data still produced 2 events with `stroke_available: true`, which
looks like fabrication. It is not. Inspected directly:

```
00:02.033  player=PLAYER_01  stroke=Unknown  conf=None  status=NO_HITTER_ASSOCIATION
00:25.500  player=PLAYER_02  stroke=Unknown  conf=None  status=NO_HITTER_ASSOCIATION
```

Both contacts carry **no label and no confidence**. This is correct by design: contact
detection is driven by the shuttle trajectory and does not depend on player detections, so
contacts survive; the stroke classifier needs a pose window, gets none, and declines.
`player_id` still resolves because the side decoder reads the shuttle's net crossing, not
the players — a court half is not a person.

The one presentational gap: `stroke.available` is `true` with `message: null` even though
every event in it was declined. The per-event `reason` column does carry the cause, so the
reader is not misled, but the layer-level summary is less informative than it could be.
Recorded as an observation, not a blocker.

## 2. Malformed and hostile input

`pipeline_service.validate_video` was given each case directly.

| Case | Raised? | Verdict | Code |
| --- | --- | --- | --- |
| Empty file (0 bytes) | No | invalid | `VIDEO_INVALID` |
| 4 KB of random bytes named `.mp4` | No | invalid | `VIDEO_INVALID` |
| Text file with `.txt` extension | No | invalid | `VIDEO_INVALID` |
| Missing file | No | invalid | `VIDEO_INVALID` |
| A directory passed as a video | No | invalid | `VIDEO_INVALID` |
| Path traversal (`../../etc/passwd`) | No | invalid | `VIDEO_INVALID` |
| Empty string | No | invalid | `VIDEO_INVALID` |

**7 of 7 failed closed with a code and no traceback.** FFmpeg's own stderr
(`moov atom not found`) is emitted to the process log, not to the page.

## 3. Filename sanitisation

| Input | Stored as | Traversal survives? |
| --- | --- | --- |
| `../../evil.mp4` | `evil.mp4` | No |
| `..\..\evil.mp4` | `evil.mp4` | No |
| `C:\Windows\System32\x.mp4` | `x.mp4` | No |
| 300 × `a` + `.mp4` | truncated to 40 chars | No |
| `with space & symbol$.mp4` | `with_space_symbol_.mp4` | No |
| `""` (empty) | `video` | No |

Separators, drive letters and parent references are all stripped. One low-severity
observation: **`nul.mp4` passes through unchanged.** Win32 reserves device names
(`NUL`, `CON`, `AUX`, `COM1`…) *including with an extension*, so a file named `nul.mp4`
can behave unexpectedly on Windows. No traversal or execution risk; worth a reserved-name
filter if Windows is a supported deployment target.

## 4. Empty and partial data

`available: false` plus a reason, never a zero standing in for a measurement:

| Input | match_summary | player_performance | stroke_summary | rally_performance | report |
| --- | --- | --- | --- | --- | --- |
| `{}` | false | false | false | false | false |
| `None` | false | false | false | false | false |
| Real partial analysis (20 frames, 0 contacts) | false | false | false | false | false |

## 5. Dashboard under every state

9 production pages × 6 states (no analysis / singles / doubles / partial / unknown strokes
/ flagged movement) = **54 renders**. Scanned for tracebacks, `None` reprs, `NaN`, research
tokens, stale banners and wrong counts.

**Result: 54 renders, 1 real defect found and fixed.**

The defect: on a partial analysis the Contact & Stroke page printed
**"Player association: None."** — a Python repr reaching the screen, which reads as a named
method rather than an absence. Now: *"Player association: not applicable — no contact was
detected to associate."*

Two harness faults were found and corrected before they were reported as product faults,
and both are worth recording because either would have produced a false audit finding:

- I compared the banned-token list case-insensitively, so `"NaN"` matched the `nan` inside
  **gover-nan-ce** and every single render reported a NaN it did not contain.
- I seeded `uploaded_video` as `{"path": ...}`, which no code path in this application ever
  produces — all three producers set `display_name`. That manufactured a `KeyError` on the
  Video Analysis page that no user can reach. The bare subscript
  `video['display_name']` is a latent fragility worth hardening, but it is **not** a
  confirmed production defect and was left alone during an audit.
