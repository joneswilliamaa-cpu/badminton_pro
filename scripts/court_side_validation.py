"""
Frozen validation protocol for court-side hitter attribution: freeze, status, evaluate.

    python scripts/court_side_validation.py freeze
        writes outputs/court_side_attribution/validation/{protocol.json, acceptance_criteria.json
        (PROPOSED_NOT_APPROVED, only when absent), freeze_manifest.json + .sha256}. Refused once
        a final read has happened.
    python scripts/court_side_validation.py status [--ground-truth PATH]
        read-only: why the evaluation cannot run; writes .../validation/status.json
    python scripts/court_side_validation.py evaluate --ground-truth PATH
        runs ONLY when every gate passes (src/stroke_doubles/court_side_validation.eligibility):
        the freeze verifies, the ground truth is eligible, the footage rights-review log clears
        every session for EVALUATION, and no session has a prior use. Then both frozen rules on
        the same contacts, the report, the decision; the single read is logged and the units
        are registered CONSUMED_FINAL_TEST. Otherwise NOT_EVALUATED, and nothing is written.

No video is opened: the ground truth names each session's frozen perception records (path and
sha256), which are read and verified. No model is loaded and nothing is trained.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.stroke_doubles import court_side_validation as V                    # noqa: E402

STATUS_PATH = os.path.join(V.VALIDATION_DIR, "status.json")
REPORT_PATH = os.path.join(V.VALIDATION_DIR, "final_report.json")


def load_records(gt_path: str, session: dict) -> list:
    """A session's frozen perception records, verified against their recorded sha256."""
    ref = session["records"]
    path = ref["path"] if os.path.isabs(ref["path"]) else os.path.join(
        os.path.dirname(os.path.abspath(gt_path)), ref["path"])
    raw = open(path, "rb").read()
    if hashlib.sha256(raw).hexdigest() != ref["sha256"]:
        raise ValueError("%s:RECORDS_SHA256_MISMATCH" % session["session_id"])
    if path.endswith(".gz"):
        doc = json.loads(gzip.decompress(raw).decode("utf-8"))
        return doc["records"] if isinstance(doc, dict) else doc
    text = raw.decode("utf-8")
    if path.endswith(".jsonl"):
        return [json.loads(line) for line in text.splitlines() if line.strip()]
    doc = json.loads(text)
    return doc["records"] if isinstance(doc, dict) else doc


def rights_check_from_log(session: dict) -> bool:
    """The footage rights-review log's CURRENT decision for these bytes and this declaration
    must be RIGHTS_CLEARED and permit evaluation, and the session must cite that decision."""
    from src.stroke_temporal import rights_review as RR
    perm = session.get("permissions") or {}
    cur = RR.RightsReviews().current(str(session.get("video_sha256") or ""),
                                     perm.get("declaration_sha256"))
    ref = str(perm.get("rights_decision_ref") or "")
    return (cur.get("state") == "DECIDED" and cur.get("decision") == "RIGHTS_CLEARED" and
            "evaluation" in (cur.get("permitted_uses") or []) and bool(ref) and
            str(cur.get("entry_sha256") or "").startswith(ref))


def cmd_evaluate(gt_path: str, out_path: str = REPORT_PATH) -> dict:
    from src.contact_events import data_usage as DU
    gt = json.load(open(gt_path, encoding="utf-8")) if gt_path and os.path.isfile(gt_path) \
        else None
    # the gates first: nothing about the sessions is read until they pass
    pre = V.eligibility(gt, rights_check=rights_check_from_log, usage_table=DU.used())
    if pre:
        return {"status": V.NOT_EVALUATED, "reasons": pre}
    records = {s["session_id"]: load_records(gt_path, s) for s in gt["sessions"]}
    criteria = json.load(open(V.CRITERIA_PATH, encoding="utf-8"))
    res = V.evaluate(gt, records, criteria=criteria, rights_check=rights_check_from_log,
                     usage_table=DU.used())
    if res["status"] == V.EVALUATED:
        V.write_json(out_path, {k: v for k, v in res.items() if k != "rows"})
        DU.append("CONSUMED_FINAL_TEST",
                  [DU.unit_key("VIDEO_SHA256", s["video_sha256"]) for s in gt["sessions"]],
                  "court-side attribution validation (%s), single final read" % V.VERSION,
                  V._rel(out_path))
    return res


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("freeze")
    st = sub.add_parser("status")
    st.add_argument("--ground-truth", default=None)
    ev = sub.add_parser("evaluate")
    ev.add_argument("--ground-truth", required=True)
    a = ap.parse_args(argv)
    if a.cmd == "freeze":
        man = V.freeze()
        print("frozen:", V._rel(V.FREEZE_PATH), "protocol", man["protocol"]["sha256"][:12])
        return 0
    if a.cmd == "status":
        doc = V.status(a.ground_truth)
        V.write_json(STATUS_PATH, doc)
        print(doc["status"], "-", len(doc["blockers"]), "blockers:",
              ", ".join(b["blocker"] for b in doc["blockers"]))
        return 0
    res = cmd_evaluate(a.ground_truth)
    print(res["status"], "; ".join(res.get("reasons") or [])[:2000])
    return 0 if res["status"] == V.EVALUATED else 3


if __name__ == "__main__":
    raise SystemExit(main())
