"""
Measures defect O9 and its fix with the same workload.

N threads upload N different generated files at once (small byte strings with a video
container signature; no footage), through:

  BEFORE  pipeline_service.store_upload_stream called directly (the single-user entry)
  AFTER   the same call with the access guard installed (the multi-user entry)

Until 2026-11-15 the BEFORE path staged every upload of a process in one file and lost all of
them (kept in results/upload_collision_20261112_before_fix.json). Both paths now call
upload_staging.store_isolated, so both are expected to be fully correct.

An upload is CORRECT when it returns without error and the stored file's bytes are exactly
the bytes that user sent. Run:  python evaluation/concurrency/upload_collision.py
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import sys
import tempfile
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


class _Slow(io.BytesIO):
    def read(self, size=-1):
        time.sleep(0.001)
        return super().read(size)


def _payload(seed: int) -> bytes:
    return b"\x00\x00\x00\x18ftypmp42" + hashlib.sha256(str(seed).encode()).digest() * 4000


def _run(service, users: int, principals=None, guard=None):
    outcomes = {}

    def one(index):
        if guard is not None:
            guard.set_principal_for_thread(principals[index])
        data = _payload(index)
        stream = _Slow(data)
        stream.name, stream.size = "match.mp4", len(data)
        try:
            stored = service.store_upload_stream(stream, chunk=4096)
            with open(stored["path"], "rb") as handle:
                outcomes[index] = "CORRECT" if handle.read() == data else "WRONG_BYTES"
        except Exception as exc:                                          # noqa: BLE001
            outcomes[index] = "ERROR:" + type(exc).__name__
    threads = [threading.Thread(target=one, args=(i,)) for i in range(users)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(120)
    return outcomes


def main():
    from streamlit_app.security import guard as GUARD
    from streamlit_app.security import identity as ID
    from streamlit_app.security import ownership as OWN
    from streamlit_app.services import pipeline_service as PS
    rows = []
    for users in (2, 4, 8):
        for label in ("BEFORE", "AFTER"):
            folder = tempfile.mkdtemp(prefix="o9_")
            original_dir = PS.UPLOAD_DIR
            PS.UPLOAD_DIR = os.path.join(folder, "uploads")
            os.environ[OWN.REGISTRY_ENV] = os.path.join(folder, "ownership.json")
            os.environ[GUARD.AUDIT_ENV] = os.path.join(folder, "audit.jsonl")
            os.environ["BADMINTON_UPLOAD_STAGING_DIR"] = os.path.join(folder, "staging")
            try:
                if label == "AFTER":
                    GUARD.install(PS)
                    people = [ID.Principal("u_%d" % i, "t_%d" % (i % 2), "COACH", "test")
                              for i in range(users)]
                    outcomes = _run(PS, users, people, GUARD)
                else:
                    outcomes = _run(PS, users)
            finally:
                GUARD.set_principal_for_thread(None)
                GUARD.uninstall()
                PS.UPLOAD_DIR = original_dir
            counts = {}
            for value in outcomes.values():
                counts[value] = counts.get(value, 0) + 1
            rows.append({"users": users, "path": label, "correct": counts.get("CORRECT", 0),
                         "outcomes": counts})
            print(users, label, counts)
    out = os.path.join(ROOT, "evaluation", "results", "upload_collision.json")
    with open(out, "w", encoding="utf-8") as handle:
        json.dump({"benchmark": "upload_collision", "data_kind": "SYNTHETIC",
                   "paths": {"BEFORE": "single-user entry (direct call)",
                             "AFTER": "multi-user entry (guard installed)"},
                   "measured_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "rows": rows},
                  handle, indent=1)
    return rows


if __name__ == "__main__":
    main()
