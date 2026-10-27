"""
A content-hash index of every video the data-usage registry already covers, so a proposed held-out
video can be refused BY CONTENT, whatever it is named.

    python scripts/build_registered_video_hashes.py
        -> outputs/contact_stroke/production_readiness/registered_video_hashes.json

The registry keys BFMD units by match name and High Serve units by sha256. This hashes each BFMD
video file and indexes the High Serve keys directly. The index stores the sha256, the registry
SOURCE and the usages - never a match name or a path (the video key is kept only as its own
sha256 prefix, so the two indexes can be joined without naming anyone). Reads the registry and the
video files; writes only the index.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
OUT = os.path.join(ROOT, "outputs", "contact_stroke", "production_readiness",
                   "registered_video_hashes.json")
DIRS = {"BFMD_SINGLES": os.path.join(ROOT, "dataset", "BFMD_data", "videos"),
        "BFMD_DOUBLES": os.path.join(ROOT, "dataset", "BFMD_data", "videos_doubles")}


def file_sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 22), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    from src.contact_events import data_usage as DU
    table = DU.used()
    index, missing = {}, []
    for key, uses in table.items():
        source, video, _iv = key.split("|", 2)
        if source in DIRS:
            path = os.path.join(DIRS[source], video + ".mp4")
            if not os.path.exists(path):
                missing.append({"source": source, "video_key_ref":
                                hashlib.sha256(video.encode()).hexdigest()[:12]})
                continue
            sha = file_sha(path)
        else:
            sha = video                                  # HIGH_SERVE units are keyed by sha256
        e = index.setdefault(sha, {"sources": set(), "usages": set(), "video_key_refs": set()})
        e["sources"].add(source)
        e["usages"] |= set(uses)
        e["video_key_refs"].add(hashlib.sha256(video.encode()).hexdigest()[:12])
    doc = {"generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
           "registry_entries": len(DU.entries()), "chain_problems": DU.verify_chain(),
           "videos": {k: {f: sorted(v) for f, v in e.items()} for k, e in sorted(index.items())},
           "missing_files": missing}
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(doc, fh, indent=1)
    print(json.dumps({"videos_indexed": len(index), "missing_files": len(missing),
                      "chain_problems": doc["chain_problems"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
