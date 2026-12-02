# Upload isolation and concurrency (O9)

For engineers and the project owner. Date: 2026-11-13. Phase A3.

## 1. Outcome

| Question | Answer |
| --- | --- |
| Was the defect real? | Yes. With 2, 4 and 8 simultaneous uploads through the existing function, **0 uploads arrived intact** |
| Is it fixed? | In the multi-user entry (`secure_app.py`): yes, 2 of 2, 4 of 4, 8 of 8 intact. In the single-user path: only after the owner applies a 7-line patch |
| Status | **PARTIAL** |

## 2. The defect, measured

`pipeline_service.store_upload_stream` staged every upload to
`outputs/uploads/.incoming_<process id><extension>`. Streamlit serves every browser session
from one process, so all uploads of the same type shared one file.

`evaluation/concurrency/upload_collision.py` uploads N different generated files at once
(small byte strings with a video container signature; no footage), with a stream that yields
between chunks so the uploads really interleave. An upload is correct when it returns without
error and the stored bytes equal the bytes sent.

| Simultaneous uploads | Existing function | With the access guard installed |
| --- | --- | --- |
| 2 | 0 correct (1 error, 1 stored with another upload's bytes) | 2 correct |
| 4 | 0 correct (3 errors, 1 wrong bytes) | 4 correct |
| 8 | 0 correct (7 errors, 1 wrong bytes) | 8 correct |

Record: `evaluation/results/upload_collision.json`. The "wrong bytes" case is the dangerous
one: the upload succeeds, and the analysis that follows runs on a mixture of two people's
files.

## 3. The replacement

`streamlit_app/security/upload_staging.py`. One upload, one private folder:

```
<staging root>/user_<opaque id>/upload_<32 random hex>/source_video.tmp
                                                       upload_metadata.json
```

| Requirement | How it is met |
| --- | --- |
| Unique upload id, folder and file name | 128 random bits per upload; the file name is fixed. Nothing the uploader supplies becomes part of a path |
| Owner and session | recorded in the metadata; the folder is under the owner's opaque id (a keyed hash, not an e-mail address) |
| Timestamp, hash, size, validation, processing and cleanup status | all in `upload_metadata.json`, rewritten atomically |
| Maximum size | checked on the declared size, and again on the bytes actually received (a client that lies about its size is cut off mid-stream) |
| Allowed types | extension allow-list (`.mp4 .mov .avi .mkv`) |
| Real content check | the first bytes must be the container signature for that extension (ISO-BMFF `ftyp`, RIFF/AVI, Matroska). An executable or an SVG renamed `.mp4` is refused |
| Safe file names | the supplied name is reduced to a label and never used in a path |
| Atomic finalisation | the validated file is moved to `<digest><ext>` with one `os.replace`; nothing is visible at the final path before that |
| Hash verification | the staged file is re-hashed before the move; a file altered after validation is refused |
| Partial-upload cleanup | any refusal, interruption, cancellation or timeout removes that upload's folder |
| Timeout and cancellation | checked between chunks |
| Disk space | checked before writing and after |
| Ownership | the upload id and the video id are recorded for the uploader in the ownership registry |
| Cleanup cannot hit another upload | `cleanup` only removes a folder whose name is its own upload id inside the staging root. The sweep of abandoned uploads skips any upload still receiving with a recent heartbeat |

Identical content from two people is stored once (the final name is the content digest), with
one ownership grant each. Neither can see the other's analyses of it.

**How it is wired.** `streamlit_app/security/guard.py` replaces
`pipeline_service.store_upload_stream` and `store_upload` with this lifecycle when the app is
started through `secure_app.py`. `pipeline_service.py` itself was not edited because it holds
uncommitted owner changes; the in-file fix is `reports/owner_patches/03_...patch`.

## 4. Tests

`tests/test_upload_isolation.py`, 17 tests, all passing, run five times in a row without a
failure.

| Scenario asked for | Test |
| --- | --- |
| Two, four and eight users at once; same and different file names; different contents | 09 |
| Identical contents from eight users | 10 |
| Upload cancellation; timeout | 07 |
| Interrupted upload; truncated upload | 06 |
| Processing failure of one user while others upload | 11 |
| Repeated upload by the same user | 12 |
| Concurrent cleanup while uploads run | 15 |
| Session expiry leaving an unfinished upload | 16 |
| Cleanup cannot remove another upload, even with a tampered folder attribute | 13 |
| The sweep never removes an active upload | 14 |
| Path traversal in the file name and in the owner id | 02 |
| Wrong type by extension; wrong content under a right extension | 03 |
| Oversized, by declaration and by stream | 04 |
| No disk space | 05 |
| Atomic finalise, hash check, metadata fields | 08 |

Verified by these tests: no cross-user file access, no overwrite, no mixed bytes, no cleanup
of another user's active upload. The association between an upload and its owner in the
registry is tested in `tests/test_access_control.py` (16, 17, 18).

## 5. Bugs found in the new code by its own tests, and fixed

1. A refusal was acted on while the staged file was still open; on Windows the file could not
   be removed and stayed behind. The refusal is now decided in the loop and acted on after the
   file is closed.
2. The sweep and an upload could collide on the metadata file and on the per-user folder. The
   metadata rename now retries briefly, and neither cleanup nor the sweep removes a per-user
   folder.

## 6. Limits

- Tested with threads in one process, which is how Streamlit runs. Not tested across several
  server processes or a network file system; `os.replace` is atomic on a local file system
  only.
- Streamlit receives the whole upload into its own temporary storage before application code
  sees it. The limits here apply to the application's copy; Streamlit's own limit
  (`server.maxUploadSize`) and the proxy's `client_max_body_size` are the first line.
- A decode-level check (does the video actually decode) is still done afterwards by
  `validate_video`. The signature check only keeps obviously wrong content out of storage.
- The final store is shared and content-addressed. Deleting a stored video must check that no
  other owner still holds a grant on it; `ownership.release` returns the number of remaining
  grants for that purpose, and nothing deletes stored videos automatically.
