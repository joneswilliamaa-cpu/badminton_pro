"""
The owner's per-video attestation for EVALUATION or LOCAL analysis (owner decisions, 2026-11-03).
Each use has its own statement (`video_eligibility_service.ATTESTATION_STATEMENTS`); a statement
for one use authorises only that use, and never product.

    attest(path, attested_by)   -> the appended row; raises when it cannot be recorded

On the evaluation dashboard, the person running the project ticks the statement
(`video_eligibility_service.ATTESTATION_STATEMENT`) and gives their name; the dashboard then calls
this for the file they chose. The row is bound to the sha256 of the file's bytes and appended to
`outputs/contact_stroke/evaluation_scope/owner_attestations.jsonl`. Nothing else writes that log,
and nothing here writes a rights, consent, reviewer or review record.

REFUSED, WHATEVER IS ATTESTED (nothing is written)
    - any use other than `evaluation` (product, training and annotation still need the records);
    - an empty name, or a file that does not exist;
    - bytes the project's records mark as never usable: a research-only or broadcast source, a
      LICENSE_BLOCKED finding, a consumed final test.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import os
from typing import Any, Dict, Optional

from streamlit_app.services import video_eligibility_service as VE


def _sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 22), b""):
            h.update(chunk)
    return h.hexdigest()


def attest(path: str, attested_by: str, use: Optional[str] = None,
           paths: Optional[Dict[str, str]] = None,
           candidates_path: Optional[str] = None) -> Dict[str, Any]:
    chosen = use or VE.process_use() or os.environ.get(VE.ENV_USE) or VE.USE
    if chosen not in VE.ATTESTED_USES:
        raise ValueError("an attestation authorises only %s use, not %s"
                         % ("/".join(VE.ATTESTED_USES), chosen))
    name = str(attested_by or "").strip()
    if not name:
        raise ValueError("the attestation needs the name of the person making it")
    path = os.path.abspath(str(path or "").strip().strip('"'))
    if not os.path.isfile(path):
        raise FileNotFoundError("no file at that path")
    sha = _sha256(path)
    never = VE.never_clearable(sha, path, chosen, paths, candidates_path)
    if never:
        raise VE.VideoNotEligible({**VE._answer(VE.REFUSED, never, sha, use=chosen),
                                   "note": "no attestation can clear these bytes"})
    for old in VE.attestation_rows(paths):     # the same statement for the same file: keep one
        if (old["content_sha256"], old.get("path"), old["attested_by"], old["use"]) == \
                (sha, path, name, chosen):
            return old
    row = {"version": VE.ATTESTATION_VERSION, "use": chosen, "content_sha256": sha,
           "file_name": os.path.basename(path), "path": path,
           "bytes": os.path.getsize(path), "attested_by": name,
           "attested_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
           "statement": VE.ATTESTATION_STATEMENTS[chosen],
           "made_in": "%s dashboard" % chosen}
    log = VE.attestation_path(paths)
    os.makedirs(os.path.dirname(log), exist_ok=True)
    with open(log, "a", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(row, sort_keys=True) + "\n")
    return row
