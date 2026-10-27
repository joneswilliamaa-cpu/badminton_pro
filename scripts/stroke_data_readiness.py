"""
Per-video data-rights readiness for nine-class stroke training and evaluation. READ-ONLY by
default: it prints a summary and writes nothing unless `--write` is given.

    python scripts/stroke_data_readiness.py                    # the repository's known footage
    python scripts/stroke_data_readiness.py --manifest m.json  # an owner-supplied candidate list
    python scripts/stroke_data_readiness.py --write            # also save the report:
        outputs/stroke_classification/data_readiness.json      (no path, name or reviewer id)
    exit 0 READY, 1 BLOCKED

The default inventory is every video the project's own records know about:
    the 53 registered videos (BFMD singles / doubles, FineBadminton High Serve) from the
        content-hash index, with their prior project use
    the external-validation videos in config/stroke_video_rights_registry.json
    the operator's stored uploads (outputs/uploads) - RECORDS BEFORE BYTES (below)
each evaluated for the production question: may this footage be stored, annotated, trained on
and evaluated? Candidate fields the inventory cannot know (session, reviewers, partition,
near-duplicate check) are left EMPTY so they block - they are never filled in.

UPLOADS: RECORDS BEFORE BYTES
    The upload store names each file by the first 32 hex digits of its sha256. An upload's bytes
    are read (hashed) ONLY when exactly one record of the project names a full sha256 with that
    prefix AND a current rights decision clears those bytes for every intended use - the read
    then confirms them. Otherwise nothing is opened:
        one record names the prefix   the recorded fingerprint is used ("RECORDED_NOT_READ"); the
                                      record's own finding decides (a wrong name can only cause a
                                      refusal, never a pass)
        no record, or several         identity stays unknown ("NOT_READ_NO_SINGLE_RECORD"); the
                                      candidate fails on identity
    A rights-blocked or unknown video is never read, not even to hash it.
"""
from __future__ import annotations

import glob
import hashlib
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
OUT = os.path.join(ROOT, "outputs", "stroke_classification", "data_readiness.json")
PRODUCTION_USES = ["storage", "annotation", "training", "evaluation"]
VIDEO_EXT = (".mp4", ".mov", ".avi", ".mkv", ".m4v", ".webm")
UPLOAD_NAME = re.compile(r"^[0-9a-f]{32}$")       # the upload store's digest-prefix file names
SHA256 = re.compile(r"^[0-9a-f]{64}$")
RECORDED, READ_CLEARED = "RECORDED_NOT_READ", "READ_AFTER_RECORDS_CLEARED"
NOT_READ, READ_DIFFERS = "NOT_READ_NO_SINGLE_RECORD", "READ_BYTES_DIFFER_FROM_RECORD"


def _sha(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 22), b""):
            h.update(chunk)
    return h.hexdigest()


def recorded_fingerprints(paths) -> set:
    """Every full sha256 a project record names: the content-hash index, the rights registry,
    the rights declarations and the rights-review ledger. Read from records only."""
    from src.stroke_temporal import data_readiness as DR
    out = set((DR._load(paths["hash_index"]) or {}).get("videos") or {})
    for v in (DR._load(paths["registry"]) or {}).get("videos") or []:
        out.add(str(((v.get("file") or {}).get("sha256")) or ""))
    for d in (DR._load(paths["rights"]) or {}).get("declarations") or []:
        if isinstance(d, dict):
            out.add(str(d.get("video_sha256") or ""))
    if os.path.isfile(paths["rights_reviews"]):
        with open(paths["rights_reviews"], encoding="utf-8") as fh:
            for line in fh:
                if line.strip():
                    out.add(str(json.loads(line).get("content_sha256") or ""))
    return {s.lower() for s in out if SHA256.match(s.lower())}


def cleared(sha: str, ctx, uses) -> bool:
    """A current RIGHTS_CLEARED decision on these bytes' single declaration names every use, and
    no documentary finding stands against them (data_readiness's own records)."""
    from src.stroke_temporal import rights_review as RR
    decls = ctx["rights"].get(sha) or []
    if len(decls) != 1 or ctx["findings"].get(sha):
        return False
    cur = ctx["reviews"].current(sha, RR.declaration_sha(decls[0]))
    return cur.get("state") == "DECIDED" and cur.get("decision") == "RIGHTS_CLEARED" and \
        set(uses) <= set(cur.get("permitted_uses") or [])


def upload_candidate(path: str, recorded: set, ctx) -> dict:
    """One stored upload, identified records-first (module docstring). Opens the file only when
    the records clear the bytes its name points to."""
    stem = os.path.splitext(os.path.basename(path))[0].lower()
    named = sorted(s for s in recorded if UPLOAD_NAME.match(stem) and s.startswith(stem))
    base = {"source": "OPERATOR_UPLOAD", "dataset": "operator_upload",
            "intended_uses": list(PRODUCTION_USES)}
    if len(named) != 1:
        return {**base, "candidate_id": "upl_" + stem[:10], "content_sha256": None,
                "group": "grp_upl_" + stem[:10], "fingerprint": NOT_READ}
    sha = named[0]
    if cleared(sha, ctx, PRODUCTION_USES):
        read = _sha(path)
        return {**base, "candidate_id": "upl_" + read[:10], "content_sha256": read,
                "group": "grp_" + read[:10],
                "fingerprint": READ_CLEARED if read == sha else READ_DIFFERS}
    return {**base, "candidate_id": "upl_" + sha[:10], "content_sha256": sha,
            "group": "grp_" + sha[:10], "fingerprint": RECORDED}


def inventory(paths=None, uploads_dir=None):
    from src.stroke_temporal import data_readiness as DR
    paths = {**DR.PATHS, **(paths or {})}
    uploads_dir = uploads_dir or os.path.join(ROOT, "outputs", "uploads")
    out = []
    idx = (DR._load(paths["hash_index"]) or {}).get("videos") or {}
    for sha, rec in sorted(idx.items()):
        src = (rec.get("sources") or ["UNKNOWN"])[0]
        out.append({"candidate_id": "reg_" + sha[:10], "source": src,
                    "dataset": "registered_project_video", "content_sha256": sha,
                    "group": "grp_" + hashlib.sha256(
                        str((rec.get("video_key_refs") or [sha])[0]).encode()).hexdigest()[:10],
                    "intended_uses": list(PRODUCTION_USES)})
    reg = DR._load(paths["registry"]) or {}
    for v in reg.get("videos") or []:
        sha = str(((v.get("file") or {}).get("sha256")) or "").lower()
        src = "BWF_TV" if "BWF" in str(v.get("source") or "").upper() else "EXTERNAL_UNVERIFIED"
        out.append({"candidate_id": "ext_" + sha[:10], "source": src,
                    "dataset": "external_validation_candidate", "content_sha256": sha,
                    "group": "grp_" + sha[:10], "intended_uses": list(PRODUCTION_USES)})
    uploads = [p for p in sorted(glob.glob(os.path.join(uploads_dir, "*")))
               if p.lower().endswith(VIDEO_EXT)]
    if uploads:
        recorded, ctx = recorded_fingerprints(paths), DR.load_context(paths)
        out += [upload_candidate(p, recorded, ctx) for p in uploads]
    return out


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    from src.stroke_temporal import data_readiness as DR
    if "--manifest" in argv:
        path = argv[argv.index("--manifest") + 1]
        with open(path, encoding="utf-8") as fh:
            cands = json.load(fh).get("candidates") or []
    else:
        cands = inventory()
    rep = DR.validate_set(cands)
    by_source = {}
    for r in rep["rows"]:
        d = by_source.setdefault(r["source"] or "UNKNOWN", {})
        d[r["verdict"]] = d.get(r["verdict"], 0) + 1
    rep["verdicts_by_source"] = by_source
    summary = {k: rep[k] for k in ("version", "status", "candidates", "verdicts",
                                   "verdicts_by_source", "blocking_reasons", "set_checks")}
    print(json.dumps(summary, indent=1))
    if "--write" in argv:
        os.makedirs(os.path.dirname(OUT), exist_ok=True)
        with open(OUT, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(rep, fh, indent=1)
    return 0 if rep["status"] == "READY" else 1


if __name__ == "__main__":
    raise SystemExit(main())
