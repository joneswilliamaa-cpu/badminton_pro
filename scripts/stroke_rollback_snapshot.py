"""
Byte-exact backup of files BEFORE they are edited (change control).

    python scripts/stroke_rollback_snapshot.py <directory name> "<path>::<reason>" ...

Writes outputs/stroke_classification/rollback/<directory name>/files/<path> and appends one entry
per file to SNAPSHOT.json there: path, sha256, bytes, timestamp, reason. A file already backed up
in that directory is refused (a backup is never overwritten); an EARLIER rollback directory is
never touched. Restore by copying files/<path> back and checking the recorded sha256.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import os
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE = os.path.join(ROOT, "outputs", "stroke_classification", "rollback")


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) < 2:
        print(__doc__)
        return 2
    dest = os.path.join(BASE, argv[0])
    manifest = os.path.join(dest, "SNAPSHOT.json")
    doc = {"schema": "rollback_snapshot/1", "directory": argv[0], "files": [],
           "created_by_the_change": []}
    if os.path.exists(manifest):
        with open(manifest, encoding="utf-8") as fh:
            doc = json.load(fh)
    done = {f["path"] for f in doc["files"]}
    for spec in argv[1:]:
        rel, _, reason = spec.partition("::")
        rel = rel.replace("\\", "/")
        if not reason.strip():
            print("refused: every backup needs a reason (%s)" % rel)
            return 2
        if rel in done:
            print("refused: %s is already backed up here; never overwritten" % rel)
            return 2
        src = os.path.join(ROOT, rel)
        raw = open(src, "rb").read()
        dst = os.path.join(dest, "files", rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy2(src, dst)
        if open(dst, "rb").read() != raw:
            print("refused: the copy of %s differs from the original" % rel)
            return 2
        doc["files"].append({"path": rel, "sha256": hashlib.sha256(raw).hexdigest(),
                             "bytes": len(raw), "reason": reason.strip(),
                             "backed_up_at": datetime.datetime.now().astimezone()
                             .isoformat(timespec="seconds")})
        done.add(rel)
        print("backed up", rel)
    os.makedirs(dest, exist_ok=True)
    with open(manifest, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(doc, fh, indent=1)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
