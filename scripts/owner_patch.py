"""
Check, apply or revert one prepared owner-decision patch. Nothing is applied without --confirm.

    python -X utf8 scripts/owner_patch.py check  reports/round005_owner_patches/P01_....json
    python -X utf8 scripts/owner_patch.py apply  PATCH.json --confirm --decision-ref REF
    python -X utf8 scripts/owner_patch.py revert PATCH.json --confirm

A patch is a list of exact text replacements per file, with each file's SHA-256 before and after.

  * `apply` refuses unless EVERY file's current hash equals its recorded `sha256_before`, and
    writes nothing unless every replacement matches exactly once and every result hashes to its
    recorded `sha256_after`. So a file changed since the patch was prepared is never touched.
  * `revert` is the inverse, guarded by `sha256_after`, and restores the exact bytes.
  * Line endings are kept: a CRLF file stays CRLF (the replacements are written in LF).
    `git apply` is not used: with core.autocrlf it rewrote whole files to CRLF (round 003).

The tool decides nothing. The decision is the owner's; `--decision-ref` records which decision
(for example a ticket or a dated note) authorised the change, in the output only.
Exit codes: 0 done / applicable, 1 refused, 2 usage error.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from typing import Any, Dict, List, Tuple

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _transform(raw: bytes, pairs: List[Tuple[str, str]]) -> Tuple[bytes, List[str]]:
    crlf = b"\r\n" in raw
    text = raw.decode("utf-8").replace("\r\n", "\n")
    problems = []
    for old, new in pairs:
        count = text.count(old)
        if count != 1:
            problems.append("%d matches for %r" % (count, old[:60]))
            continue
        text = text.replace(old, new)
    if crlf:
        text = text.replace("\n", "\r\n")
    return text.encode("utf-8"), problems


def plan(patch: Dict[str, Any], root: str, direction: str) -> Dict[str, Any]:
    """What `direction` (apply or revert) would write, or why it is refused. Writes nothing."""
    guard, target = (("sha256_before", "sha256_after") if direction == "apply"
                     else ("sha256_after", "sha256_before"))
    writes, refusals = [], []
    for entry in patch["files"]:
        path = os.path.join(root, entry["path"])
        if entry.get("create") and direction == "apply":
            if os.path.exists(path):
                refusals.append("%s: exists; the patch creates it" % entry["path"])
                continue
            data = entry["content"].encode("utf-8")
        elif entry.get("create"):
            if not os.path.isfile(path) or sha256(open(path, "rb").read()) != entry["sha256_after"]:
                refusals.append("%s: changed since it was created; not removed" % entry["path"])
            else:
                writes.append((path, None))
            continue
        else:
            if not os.path.isfile(path):
                refusals.append("%s: missing" % entry["path"])
                continue
            raw = open(path, "rb").read()
            if sha256(raw) != entry[guard]:
                refusals.append("%s: HASH MISMATCH (the file changed since this patch was "
                                "prepared); nothing written" % entry["path"])
                continue
            pairs = [(r["old"], r["new"]) if direction == "apply" else (r["new"], r["old"])
                     for r in entry["replacements"]]
            if direction == "revert":
                pairs.reverse()
            data, problems = _transform(raw, pairs)
            refusals += ["%s: %s" % (entry["path"], p) for p in problems]
        if sha256(data) != entry[target]:
            refusals.append("%s: result does not match the recorded %s" % (entry["path"], target))
            continue
        writes.append((path, data))
    return {"writes": writes, "refusals": refusals}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("action", choices=("check", "apply", "revert"))
    ap.add_argument("patch")
    ap.add_argument("--root", default=ROOT)
    ap.add_argument("--confirm", action="store_true")
    ap.add_argument("--decision-ref", default="")
    a = ap.parse_args(argv)
    patch = json.load(open(a.patch, encoding="utf-8"))
    direction = "revert" if a.action == "revert" else "apply"
    p = plan(patch, os.path.abspath(a.root), direction)
    head = "%s %s (decision %s)" % (a.action, patch["id"], patch.get("decision_id"))
    if p["refusals"]:
        print(head + ": REFUSED")
        for r in p["refusals"]:
            print("  " + r)
        return 1
    if a.action == "check":
        print(head + ": APPLICABLE (%d file(s)); nothing written" % len(p["writes"]))
        return 0
    if not a.confirm:
        print(head + ": add --confirm to write; nothing written")
        return 2
    if a.action == "apply" and not a.decision_ref:
        print(head + ": give --decision-ref (the owner's decision); nothing written")
        return 2
    for path, data in p["writes"]:
        if data is None:
            os.remove(path)
        else:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "wb") as fh:
                fh.write(data)
    print(head + ": DONE (%d file(s))%s" % (len(p["writes"]), (
        "; decision reference: " + a.decision_ref) if a.decision_ref else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
