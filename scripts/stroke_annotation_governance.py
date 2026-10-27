"""
Stroke annotation governance: read-only checks, and the recorded human acts.

READ-ONLY (write nothing)
    python scripts/stroke_annotation_governance.py status
        approving authority, permissions, registry soundness, contract / requirements /
        held-out freeze / dataset approvals, rights reviews. Exit 0 READY, 1 BLOCKED.
    python scripts/stroke_annotation_governance.py verify-anchors [--anchor-dir DIR]
        every audit log against the head hashes kept outside the working copy
        (src/stroke_temporal/audit_anchor.py). Exit 0 OK, 1 WARN or unsupported, 2 FAIL.
    python scripts/stroke_annotation_governance.py criteria-check
        the acceptance criteria: PROPOSED / VALID / FROZEN, every problem, and the owner's
        decisions still missing. Exit 0 VALID or FROZEN, 1 otherwise.

RECORDED ACTS - for THE PERSON RUNNING THE PROJECT. Each refuses without `--confirm`, refuses
unless the actor holds the permission in the ledger (or is PROJECT_OWNER where the rule allows),
and records an authorisation reference. The coding agent never runs them: it may not nominate,
register or approve anyone, or record a decision.

    grant  --reviewer ID --permission P --authorised-by PROJECT_OWNER|ID --reference REF
           [--reason R]
    revoke --reviewer ID --permission P --authorised-by ... --reference REF [--reason R]
    approve-contract     --approver ID --reference REF
    approve-requirements --approver ID --reference REF
    freeze-heldout       --approver ID --reference REF
                         freezes the acceptance criteria AND the data minimums; must precede
                         any held-out label
    approve-dataset      --approver ID --reference REF --manifest PATH
    authorise-evaluation --approver ID --reference REF
                         consume the held-out set once, for the frozen evaluation manifest
    set-acceptance-values --recall-floor F --abstention-ceiling C --criteria-version V
                         --authorised-by PROJECT_OWNER --reference REF
                         records the owner's two acceptance values (validated; refused once
                         frozen). Recording is not approval: `freeze-heldout` approves
    rights-decision --sha256 HEX --decision D --reviewer ID --evidence REF
                    --uses storage,annotation,training,evaluation [--declaration-sha256 HEX]
    invalidate-rights-decision --entry ENTRY_SHA256 --actor ID|PROJECT_OWNER --reason R
                    --evidence REF
                    reconsideration on new evidence; a LICENSE_BLOCKED decision only by
                    PROJECT_OWNER

Reviewer IDENTITY (reviewer_id, display_name, role, status, registered_at) is added to
config/reviewer_registry.json by the owner, as it always has been; this tool adds PERMISSIONS.
`PROJECT_OWNER` is a reserved system identity and can never be registered as a reviewer.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

EVALUATION_MANIFEST = os.path.join(ROOT, "outputs", "stroke_classification",
                                   "evaluation_manifest.json")
EVALUATION_AUTH = os.path.join(ROOT, "config", "stroke_evaluation_authorisation.approvals.jsonl")


def audit_logs() -> list:
    """Every append-only audit log the anchors cover."""
    from src.stroke_temporal import annotation_contract as AC
    from src.stroke_temporal import annotation_store as AS
    from src.stroke_temporal import governance as GV
    from src.stroke_temporal import heldout_freeze as HF
    from src.stroke_temporal import rights_review as RR
    from src.stroke_temporal import training_gate as TG
    return [GV.LEDGER_PATH, AC.APPROVALS_PATH, TG.PATHS["requirements_approvals"],
            HF.PATHS["heldout_freeze"], TG.PATHS["dataset_approvals"], EVALUATION_AUTH,
            RR.LEDGER_PATH, AS.REAL_STORE_PATH]


def status() -> dict:
    from src.stroke_temporal import annotation_contract as AC
    from src.stroke_temporal import governance as GV
    from src.stroke_temporal import heldout_freeze as HF
    from src.stroke_temporal import rights_review as RR
    from src.stroke_temporal import training_gate as TG
    gov = GV.Governance()
    g = gov.status()
    contract = AC.load()
    c = AC.approval_status(contract)
    _, r, _ = TG.approved_requirements(TG.PATHS, gov)
    f = HF.status(None, gov)
    from src.stroke_temporal import acceptance_criteria as ACR
    policy_doc = json.loads((TG._bytes(TG.PATHS["requirements"]) or b"{}").decode("utf-8"))
    crit = ACR.state(requirements=policy_doc, freeze=f)
    man = TG._bytes(TG.PATHS["dataset_manifest"])
    reviews = RR.RightsReviews()
    out = {"governance": g,
           "contract": {"version": contract["contract_version"], "status": c["status"],
                        "reasons": c.get("reasons")},
           "requirements": {"status": r["status"], "reasons": r.get("reasons")},
           "heldout_freeze": {"status": f["status"], "reasons": f.get("reasons"),
                              "acceptance_criteria_unset": HF.criteria_unset()},
           # four states, never inferred from one another: a document saying "APPROVED", a
           # name or a count is not an approval record
           "policy_states": {
               "requirements_policy": {"document": policy_doc.get("status"),
                                       "approval_record": r["status"]},
               "acceptance_criteria": {"state": crit["state"],
                                       "owner_decisions_missing":
                                           crit.get("owner_decisions_missing"),
                                       "problems": crit.get("problems")},
               "heldout_freeze_record": f["status"],
               "dataset_counts": "not evaluated here: the pre-training gate counts resolved "
                                 "labels only from an approved manifest (none exists)"},
           "dataset_manifest": "PRESENT" if man else "ABSENT",
           "rights_review_entries": len(reviews.log.entries()),
           "rights_review_chain": "OK" if not reviews.log.verify() else "BROKEN"}
    out["status"] = "READY" if (g["status"] == "READY" and c["status"] == "APPROVED"
                                and r["status"] == "APPROVED" and f["status"] == "APPROVED"
                                and man) else "BLOCKED"
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("status")
    va = sub.add_parser("verify-anchors")
    va.add_argument("--anchor-dir")
    sub.add_parser("criteria-check")
    sv = sub.add_parser("set-acceptance-values")
    sv.add_argument("--recall-floor", type=float, required=True)
    sv.add_argument("--abstention-ceiling", type=float, required=True)
    sv.add_argument("--criteria-version", required=True)
    sv.add_argument("--authorised-by", required=True)
    sv.add_argument("--reference", required=True)
    sv.add_argument("--confirm", action="store_true")
    for name in ("grant", "revoke"):
        s = sub.add_parser(name)
        s.add_argument("--reviewer", required=True)
        s.add_argument("--permission", required=True)
        s.add_argument("--authorised-by", required=True)
        s.add_argument("--reference", required=True)
        s.add_argument("--reason", default="")
        s.add_argument("--confirm", action="store_true")
    for name in ("approve-contract", "approve-requirements", "approve-dataset",
                 "freeze-heldout", "authorise-evaluation"):
        s = sub.add_parser(name)
        s.add_argument("--approver", required=True)
        s.add_argument("--reference", required=True)
        s.add_argument("--manifest")
        s.add_argument("--confirm", action="store_true")
    s = sub.add_parser("rights-decision")
    s.add_argument("--sha256", required=True)
    s.add_argument("--decision", required=True)
    s.add_argument("--reviewer", required=True)
    s.add_argument("--evidence", required=True)
    s.add_argument("--uses", default="")
    s.add_argument("--declaration-sha256")
    s.add_argument("--confirm", action="store_true")
    s = sub.add_parser("invalidate-rights-decision")
    s.add_argument("--entry", required=True)
    s.add_argument("--actor", required=True)
    s.add_argument("--reason", required=True)
    s.add_argument("--evidence", required=True)
    s.add_argument("--confirm", action="store_true")
    a = ap.parse_args(argv)
    if a.cmd in (None, "status"):
        st = status()
        print(json.dumps(st, indent=1))
        return 0 if st["status"] == "READY" else 1
    if a.cmd == "criteria-check":
        from src.stroke_temporal import acceptance_criteria as ACR
        from src.stroke_temporal import governance as GV
        from src.stroke_temporal import heldout_freeze as HF
        from src.stroke_temporal import training_gate as TG
        pol = json.loads((TG._bytes(TG.PATHS["requirements"]) or b"{}").decode("utf-8"))
        rep = ACR.state(requirements=pol, freeze=HF.status(None, GV.Governance()))
        print(json.dumps(rep, indent=1))
        return 0 if rep["state"] in ("VALID", "FROZEN") else 1
    if a.cmd == "verify-anchors":
        from src.stroke_temporal import audit_anchor as AA
        rep = AA.verify(audit_logs(), a.anchor_dir)
        print(json.dumps(rep, indent=1))
        return {"OK": 0, "WARN": 1, "UNSUPPORTED": 1}.get(rep["status"], 2)
    if not getattr(a, "confirm", False):
        print("refused: this records a human decision; re-run with --confirm if you are the "
              "person authorised to make it")
        return 2
    from src.stroke_temporal import annotation_contract as AC
    from src.stroke_temporal import data_readiness as DR
    from src.stroke_temporal import governance as GV
    from src.stroke_temporal import heldout_freeze as HF
    from src.stroke_temporal import rights_review as RR
    from src.stroke_temporal import training_gate as TG
    gov = GV.Governance()
    try:
        if a.cmd == "grant":
            e = gov.grant(a.reviewer, a.permission, authorised_by=a.authorised_by,
                          reference=a.reference, reason=a.reason)
            log = gov.ledger
        elif a.cmd == "revoke":
            e = gov.revoke(a.reviewer, a.permission, authorised_by=a.authorised_by,
                           reference=a.reference, reason=a.reason)
            log = gov.ledger
        elif a.cmd == "approve-contract":
            log = GV.ApprovalLog(AC.APPROVALS_PATH, GV.CONTRACT_APPROVE, gov)
            contract = AC.load()
            if AC.validate(contract):
                raise ValueError("the contract is not well formed: %s" % AC.validate(contract))
            e = log.approve(subject_version=contract["contract_version"],
                            subject_sha256=contract["_sha256"], approver=a.approver,
                            reference=a.reference)
        elif a.cmd == "approve-requirements":
            raw = open(TG.PATHS["requirements"], "rb").read()
            pol = json.loads(raw.decode("utf-8"))
            log = GV.ApprovalLog(TG.PATHS["requirements_approvals"], GV.REQUIREMENTS_APPROVE,
                                 gov)
            e = log.approve(subject_version=pol["policy_version"],
                            subject_sha256=hashlib.sha256(raw).hexdigest(),
                            approver=a.approver, reference=a.reference)
        elif a.cmd == "set-acceptance-values":
            from src.stroke_temporal import acceptance_criteria as ACR
            pol = json.loads((TG._bytes(TG.PATHS["requirements"]) or b"{}").decode("utf-8"))
            e = ACR.record_owner_values(
                recall_floor=a.recall_floor, abstention_ceiling=a.abstention_ceiling,
                criteria_version=a.criteria_version, authorised_by=a.authorised_by,
                reference=a.reference, requirements=pol,
                freeze_status=HF.status(None, gov))
            e["entry_sha256"] = e["sha256"]
            log = None
        elif a.cmd == "freeze-heldout":
            e = HF.freeze(approver=a.approver, reference=a.reference, gov=gov)
            log = None
        elif a.cmd in ("approve-dataset", "authorise-evaluation"):
            path = a.manifest or (TG.PATHS["dataset_manifest"] if a.cmd == "approve-dataset"
                                  else EVALUATION_MANIFEST)
            raw = open(path, "rb").read()
            man = json.loads(raw.decode("utf-8"))
            log = GV.ApprovalLog(TG.PATHS["dataset_approvals"] if a.cmd == "approve-dataset"
                                 else EVALUATION_AUTH, GV.REQUIREMENTS_APPROVE, gov)
            e = log.approve(subject_version=man["manifest_version"],
                            subject_sha256=hashlib.sha256(raw).hexdigest(),
                            approver=a.approver, reference=a.reference)
        elif a.cmd == "rights-decision":
            finding = DR.load_context()["findings"].get(a.sha256.lower())
            if a.decision == "RIGHTS_CLEARED" and finding == "LICENSE_BLOCKED":
                raise ValueError("the rights registry records these bytes as LICENSE_BLOCKED; "
                                 "no review decision can clear them")
            rr = RR.RightsReviews()
            e = rr.record(content_sha256=a.sha256, decision=a.decision, reviewer=a.reviewer,
                          evidence_reference=a.evidence,
                          permitted_uses=[u for u in a.uses.split(",") if u],
                          declaration_sha256=a.declaration_sha256)
            log = rr.log
        else:
            rr = RR.RightsReviews()
            e = rr.invalidate(decision_entry_sha256=a.entry, actor=a.actor, reason=a.reason,
                              evidence_reference=a.evidence)
            log = rr.log
    except (ValueError, OSError, KeyError) as exc:
        print("refused: %s" % exc)
        return 2
    anchor = getattr(log, "last_anchor", None) if log is not None else None
    print(json.dumps({"recorded": e.get("entry_sha256"),
                      "anchor": (anchor or {}).get("status", "see verify-anchors"),
                      "keep_this_head_hash_outside_the_repository": e.get("entry_sha256")},
                     indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
