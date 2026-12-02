# Final dashboard injection remediation

For engineers and the project owner. Date: 2026-11-15. Task BADMINTON-PRODUCTION-READINESS-003,
phase A1. Follows `SECURITY_XSS_REMEDIATION.md` (2026-11-13).

## 1. Outcome

| Question | Answer |
| --- | --- |
| Are the three exploitable values fixed? | **Yes.** All three now encode at the point of output |
| Was anything else found? | **Yes, one more.** The compact player card on the Comparison page wrote a stored display name unencoded. The previous round's audit had trusted that function without testing it. Fixed |
| Do the two owner-held files keep your other changes? | Yes. 3 lines added and 2 changed in each; line endings preserved; every other byte identical to the backup |
| Does a hostile stored name reach an HTML sink on any page? | No, on all 25 pages of the real dashboard (`evaluation/results/stored_name_probe.json`) |
| Status: XSS_REMEDIATION_COMPLETE | **YES** for stored and reflected HTML injection in the coach dashboard. Limits in section 6 |

## 2. The values

| # | File and line | Value and where it comes from | Context | Was | Now |
| --- | --- | --- | --- | --- | --- |
| 1 | `views/players.py:166` | the display name a user types for a player (name store) | text inside `<h1>` | `{label}` | `{SAFE.text(label)}` |
| 2 | `views/players.py:168` | the player descriptor, built from the stored appearance colour | text inside `<p>` | `{PC.descriptor(...)}` | `{SAFE.text(PC.descriptor(...))}` |
| 3 | `dashboard/app.py:142-143` | the loaded video's file name (stored analysis) | a single-quoted `title` attribute, and text | `title='{basename}'` and `{name}` | `title='{SAFE.attr(basename)}'` and `{SAFE.text(name)}` |
| 4 (new) | `components/player_card.py` `select_card()` | display name, descriptor, metric name and value | text inside `<div>` and `<b>` | four unencoded values | each through `SAFE.text` |
| 5 (new, hardening) | `pillars/player_analytics.py` `stat_row()` | stored metric name, value and absence text | text | unencoded | each through `SAFE.text` |

Value 3 was the most serious: a file name containing `'` closed the attribute and could add an
event handler. `SAFE.attr` encodes both quote characters and the backtick.

Encoding is by context (`text` for element content, `attr` for an attribute). HTML was not
switched off anywhere; the pages' own markup is unchanged.

## 3. How the owner patches were applied

| Patch | Reviewed | Result |
| --- | --- | --- |
| `reports/owner_patches/01_players_title_escape.patch` | target hash equals the hash recorded when the patch was written (`b2219542...`); `git apply --check` clean; changes 5 lines | **applied, by exact string replacement** |
| `reports/owner_patches/02_app_sidebar_filename_escape.patch` | target hash equals the recorded one (`1be3c71c...`); `git apply --check` clean; changes 5 lines | **applied, by exact string replacement** |

**`git apply` was tried first and undone.** It rewrote both files from LF to CRLF line endings,
which changed every line (563 and 399 lines differ byte for byte). That is a whole-file
reformat of your work, so both files were restored from the byte-exact backups (hashes
verified) and the same five-line change was made by replacing the exact strings. The resulting
diff against the backup is exactly the patch content and nothing else.

| File | SHA-256 before | SHA-256 after | Lines added / changed |
| --- | --- | --- | --- |
| `streamlit_app/dashboard/views/players.py` | `b2219542ed7f...` | `381ab2f637ff...` | 1 / 2 |
| `streamlit_app/dashboard/app.py` | `1be3c71c2da5...` | `75ad6cac4029...` | 1 / 2 |

Backups: `outputs/stroke_classification/rollback/production_readiness_003_20261115/before/`.
To undo one file, copy it back from there. The original patch files are kept.

`evaluation/security/html_sink_review.json`: the two `players.py` entries were removed from
`owner_held` (the audit now sees them as encoded), and the navigation `status` entry now says
its caller encodes. 8 owner-held entries remain, all in `components/navigation.py`, all module
constants or caller-built fragments; none is exploitable.

## 4. Why the fourth value was missed, and what now prevents a repeat

The static audit accepts a call to a function on its `BUILDERS` list as safe without reading
the function. `PC.select_card(` was on the list and did not encode. The previous round tested
the other builders with payloads and not that one.

`tests/test_final_xss.py` test 07 now fails unless **every** name on the `BUILDERS` list is
exercised with a payload in that test. Adding a builder to the list without proving it fails
the test.

This also means the previous round's statement "0 open in editable files" was wrong by one.

## 5. Tests

`tests/test_final_xss.py`, 13 tests, passing. With `tests/test_output_safety.py` (16): 29.

| Requirement | Test |
| --- | --- |
| `<script>alert(1)</script>`, `<img src=x onerror=alert(1)>`, `<svg onload=alert(1)>` | 02, 05, 10, 11, 12 |
| Encoded and double-encoded payloads are never decoded | 01 |
| Attribute break-out, both quote styles | 03, 12 |
| URL scheme injection (`javascript:`, `data:`, `vbscript:`, `file:`, `//host`) | 04 |
| Unicode and unusual whitespace (zero-width, full-width brackets, no-break space, newline, right-to-left override) | 02, 05 |
| Stored content loaded from the store | 10, 11: the name is written to a (temporary) name store, read back, and the real entry script is rendered |
| The real pages | 10 (player page title), 11 (Comparison, Players, Overview, Performance), 12 (sidebar on the real app) |
| The vulnerable statements are gone | 08 |
| Every trusted builder is proven | 07 |

**The tests fail on the vulnerable code.** The three pre-fix files were swapped in, the module
was run, and the fixed files were put back and compared byte for byte: 6 of 13 failed (05, 07,
08, 09, 10, 12). On the fixed code, 13 of 13 pass.

**Probe of every page:** `evaluation/security/stored_name_probe.py` stores
`<img src=x onerror=alert(1)>` as a player's name and renders all 25 pages of the real
dashboard. Result: 0 pages hand the raw name to an HTML sink, 0 exceptions. The raw name does
appear 35 times in plain Markdown, captions and info boxes; Streamlit shows those as text.

The page tests redirect the name store to a temporary file. `outputs/player_names.json` was
checked before and after every run: unchanged (`{}`).

## 6. Limits

- The tests check the HTML string Streamlit is given. **No browser was driven.**
- Plain Markdown is not an HTML sink, but Markdown syntax in a stored name (a link, an image
  reference) is still interpreted by Streamlit. Severity low; open (vulnerability 11 of the
  previous report).
- CSV formula injection in exports is open (vulnerability 10).
- The older dashboard (port 8501) was covered by the previous round's audit and not re-probed.
- JavaScript and SVG contexts: the dashboard writes no stored value into a `<script>` block,
  an event handler or an SVG element; `SAFE.fragment` drops such tags. There is no JavaScript
  encoder because there is no JavaScript sink, and one should not be added.
