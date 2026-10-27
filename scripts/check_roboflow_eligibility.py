"""
Which videos satisfy the COMPLETE production rights gate, and may therefore reach Roboflow?

    python scripts/check_roboflow_eligibility.py

THE FIVE CRITERIA
    rights_basis, training permission, deployment permission, participant consent, and
    third-party annotation permission. All five, or the video does not proceed.

WHAT GRANTS THEM
    Only an entry in `declarations` inside config/footage_rights_declaration.json, which a
    human writes. In particular an entry in `operator_use_authorizations` grants NONE of the
    five: an instruction to use a file is permission from the person instructing, not a grant
    of the copyright, broadcast or likeness rights that person may not hold.

WHY THE ACCEPTING PATH IS TESTED TOO
    A checker that always returned False would print the same "0 eligible" as a correct one.
    tests/test_footage_rights_gate.py injects a complete hypothetical declaration and asserts
    the video reaches 5/5, so the refusal is known to be a refusal.
"""
from __future__ import annotations

import importlib.util
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

DECLARATION = os.path.join(ROOT, "config", "footage_rights_declaration.json")
OUT = os.path.join(ROOT, "reports", "roboflow_eligibility.json")

CRITERIA = (
    ("rights_basis", "rights_basis"),
    ("training_permission", "commercial_training_permitted"),
    ("deployment_permission", "deployment_permitted"),
    ("participant_consent", "player_consent_obtained"),
    ("third_party_annotation_permission", "third_party_upload_permitted"),
)


def _resolver():
    spec = importlib.util.spec_from_file_location(
        "resolve_stroke_video_rights",
        os.path.join(ROOT, "scripts", "resolve_stroke_video_rights.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def load(path):
    with io.open(path, encoding="utf-8") as fh:
        return json.load(fh)


def evaluate(declaration=None):
    """Per-video, per-criterion evaluation. Pass a declaration dict to test a hypothetical."""
    rs = _resolver()
    decl = declaration if declaration is not None else load(DECLARATION)
    bases = decl.get("rights_basis_values") or []
    granted = {d.get("video_sha256"): d for d in (decl.get("declarations") or [])}
    authorized = {a["video_sha256"]: a for a in
                  (decl.get("operator_use_authorizations", {}).get("authorizations") or [])}

    rows = []
    for v in rs.build()["videos"]:
        digest = v["file"]["sha256"]
        grant = granted.get(digest)
        per = {}
        for label, field in CRITERIA:
            if grant is None:
                # No declaration entry. An authorization to use is not one of these.
                per[label] = False
            elif label == "rights_basis":
                per[label] = grant.get(field) in bases
            else:
                per[label] = grant.get(field) is True
        satisfied = sum(1 for ok in per.values() if ok)
        rows.append({
            "video_id": v["video_id"],
            "filename": v["filename"],
            "sha256": digest,
            "supplied_path": v["supplied_path"],
            "operator_use_authorized": v["operator_use_authorized"],
            "previous_rights_status": v["previous_rights_status"],
            "documentary_rights_status": v["documentary_rights_status"],
            "final_rights_status": v["final_rights_status"],
            "has_declaration_entry": grant is not None,
            "has_use_authorization": digest in authorized,
            "criteria": per,
            "criteria_satisfied": satisfied,
            "criteria_total": len(CRITERIA),
            "satisfies_complete_gate": satisfied == len(CRITERIA),
            "roboflow_eligible": satisfied == len(CRITERIA),
            "blocking_criteria": [k for k, ok in per.items() if not ok],
        })
    return rows


def main():
    rows = evaluate()
    eligible = [r for r in rows if r["roboflow_eligible"]]

    print("=" * 98)
    print("COMPLETE PRODUCTION RIGHTS GATE - per criterion")
    print("=" * 98)
    print("%-24s %-8s %-26s %-6s %-6s %-7s %-8s %-7s %s"
          % ("video", "op.auth", "final_rights_status", "basis", "train", "deploy",
             "consent", "upload", "elig"))
    for r in rows:
        c = r["criteria"]
        print("%-24s %-8s %-26s %-6s %-6s %-7s %-8s %-7s %s"
              % (r["video_id"], "YES" if r["operator_use_authorized"] else "-",
                 r["final_rights_status"], c["rights_basis"], c["training_permission"],
                 c["deployment_permission"], c["participant_consent"],
                 c["third_party_annotation_permission"], r["roboflow_eligible"]))
    print()
    print("videos satisfying the COMPLETE gate :", len(eligible))
    print("videos eligible for Roboflow        :", len(eligible))
    print("max criteria satisfied by any video : %d of %d"
          % (max(r["criteria_satisfied"] for r in rows), len(CRITERIA)))
    print("operator use-authorized but 0/5     :",
          [r["video_id"] for r in rows
           if r["operator_use_authorized"] and r["criteria_satisfied"] == 0])

    doc = {
        "generated_by": "scripts/check_roboflow_eligibility.py",
        "criteria": [label for label, _ in CRITERIA],
        "what_grants_a_criterion": (
            "only an entry in `declarations` in config/footage_rights_declaration.json. An "
            "entry in `operator_use_authorizations` grants none of the five."),
        "separation_statement": (
            "Operator authorization to use a file is recorded separately from documentary "
            "evidence of third-party copyright, participant consent, and commercial rights."),
        "videos": rows,
        "eligible_count": len(eligible),
        "eligible_video_ids": [r["video_id"] for r in eligible],
    }
    io.open(OUT, "w", encoding="utf-8").write(json.dumps(doc, ensure_ascii=False, indent=1))
    print()
    print("wrote", os.path.relpath(OUT, ROOT))
    return doc


if __name__ == "__main__":
    main()
