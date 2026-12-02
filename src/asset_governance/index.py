"""The file index: SHA-256, size and timestamps of every governed file under the given roots.

Incremental: a file whose size and modification time match the previous index keeps its
recorded hash (`--rehash` forces a full pass). One JSON object per line, so a partial run is
still readable.
"""
from __future__ import annotations

import json
import os
import sys
import time
from typing import Dict, Iterable, Optional

from . import common as C


def load_index(path: str) -> Dict[str, dict]:
    out: Dict[str, dict] = {}
    if not os.path.isfile(path):
        return out
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                row = json.loads(line)
                out[row["key"]] = row
    return out


def build_index(roots: Dict[str, str], out_path: str, rehash: bool = False,
                progress: bool = True, governed_only: bool = True) -> Dict[str, int]:
    """roots: {label: absolute path}. Keys are '<label>:<relative path>'."""
    previous = {} if rehash else load_index(out_path)
    tmp = out_path + ".partial"
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    counts = {"files": 0, "hashed": 0, "reused": 0, "bytes": 0, "symlinks": 0, "errors": 0}
    t0, last = time.time(), 0.0
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        for label, root in roots.items():
            if not os.path.isdir(root):
                continue
            for path, st, is_link in C.walk_files(root):
                relp = C.rel(path, root)
                key = "%s:%s" % (label, relp)
                if is_link:
                    counts["symlinks"] += 1
                    target = os.path.realpath(path)
                    fh.write(json.dumps({"key": key, "root": label, "path": relp,
                                         "symlink": True, "target": target}) + "\n")
                    continue
                head = C.read_head(path, 300)
                if governed_only and not C.is_governed(path, head):
                    continue
                old = previous.get(key)
                if old and old.get("size") == st.st_size and \
                        old.get("mtime_ns") == st.st_mtime_ns and old.get("sha256"):
                    sha = old["sha256"]
                    counts["reused"] += 1
                else:
                    try:
                        sha = C.sha256_file(path)
                    except OSError:
                        counts["errors"] += 1
                        continue
                    counts["hashed"] += 1
                counts["files"] += 1
                counts["bytes"] += st.st_size
                fh.write(json.dumps({
                    "key": key, "root": label, "path": relp, "size": st.st_size,
                    "mtime_ns": st.st_mtime_ns, "ctime_ns": st.st_ctime_ns,
                    "sha256": sha, "kind": C.kind_of(path, head),
                    "sniffed": C.sniff(head)}) + "\n")
                if progress and time.time() - last > 30:
                    last = time.time()
                    print("  %d files, %s, %.0f s" % (counts["files"], C.human(counts["bytes"]),
                                                      last - t0), flush=True)
    os.replace(tmp, out_path)
    counts["seconds"] = round(time.time() - t0, 1)
    return counts


def main(argv: Optional[Iterable[str]] = None) -> int:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", action="append", required=True, help="label=path")
    ap.add_argument("--out", required=True)
    ap.add_argument("--rehash", action="store_true")
    a = ap.parse_args(list(argv) if argv is not None else None)
    roots = dict(r.split("=", 1) for r in a.root)
    print(json.dumps(build_index(roots, a.out, rehash=a.rehash)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
