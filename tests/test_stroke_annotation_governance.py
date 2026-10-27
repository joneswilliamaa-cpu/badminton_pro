"""
Tests for annotation authorisation and data readiness: who may approve, annotate, adjudicate and
review footage rights (`stroke_governance/1`); what a missing, unauthorised, stale or revoked
approval does; the human rights-review log (`footage_rights_review/1`); the two-pass workflow and
its ten readiness steps (`stroke_annotation_readiness/1`); dataset manifests and the approved
requirements policy (`stroke_training_gate/2`); and the guarded training entry
(`stroke_training_entry/1`).

    python tests/test_stroke_annotation_governance.py      (or pytest)

Every identity, grant, approval, declaration, decision and label here is SYNTHETIC and lives in
a temporary folder (tests/stroke_governance_fixtures.py). The repository's own records are only
read; the last tests check that they are still absent or unchanged.
"""
from __future__ import annotations

import collections
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in (ROOT, os.path.join(ROOT, "scripts"), os.path.join(ROOT, "tests")):
    if p not in sys.path:
        sys.path.insert(0, p)

import stroke_governance_fixtures as FX                                  # noqa: E402
from src.stroke_temporal import annotation_contract as AC              # noqa: E402
from src.stroke_temporal import annotation_readiness as AR             # noqa: E402
from src.stroke_temporal import annotation_store as AS                 # noqa: E402
from src.stroke_temporal import audit_anchor as AA                     # noqa: E402
from src.stroke_temporal import data_readiness as DR                   # noqa: E402
from src.stroke_temporal import governance as GV                       # noqa: E402
from src.stroke_temporal import heldout_freeze as HF                   # noqa: E402
from src.stroke_temporal import labels as LB                           # noqa: E402
from src.stroke_temporal import rights_review as RR                    # noqa: E402
from src.stroke_temporal import training_entry as TE                   # noqa: E402
from src.stroke_temporal import training_gate as TG                    # noqa: E402

_PASSED, _FAILED = [], []
NINE = LB.classes()
CONTRACT = AC.load()
AFTER_GRANTS = "2026-10-01T12:00:00+00:00"      # the fixtures' grants start 2026-10-01T09:00


# ==================================================================== helpers
def _raises(fn, exc=Exception, fragment=""):
    try:
        fn()
    except exc as e:                                                      # noqa: BLE001
        assert fragment in str(e), f"raised {e!r}, expected {fragment!r}"
        return
    raise AssertionError("did not raise")


def _sha_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _sha_file(path: str) -> str:
    with open(path, "rb") as fh:
        return _sha_bytes(fh.read())


def _rec(cls=None, **kw):
    return FX.record(cls, contract=CONTRACT, **kw)


def _adj(cls, frame=100, vid=0, who="adj1", reason="the follow-through settles it"):
    r = _rec(cls, p="ADJUDICATION", who=who, frame=frame, vid=vid)
    r["adjudication_reason"] = reason
    return r


def _gov(w):
    return GV.Governance(w["reviewers"], w["ledger"])


def _args(w):
    return dict(approvals_path=w["contract_approvals"], registry_path=w["reviewers"],
                ledger_path=w["ledger"])


def _store(w, d, name="labels.jsonl", sandbox=True):
    return AS.Store(os.path.join(d, name), sandbox=sandbox, **_args(w))


def _row(w, cand):
    return DR.validate_set([cand], DR.load_context(w))["rows"][0]


def _check(row, name):
    return next(c for c in row["checks"] if c["check"] == name)


def _tamper(path, index, mutate):
    with open(path, encoding="utf-8") as fh:
        lines = fh.read().splitlines()
    entry = json.loads(lines[index])
    mutate(entry)
    lines[index] = json.dumps(entry, sort_keys=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines) + "\n")


def _approve_policy(r):
    with open(r["pol_path"], "w", encoding="utf-8") as fh:
        json.dump(r["pol"], fh, indent=1, sort_keys=True)
    digest = _sha_file(r["pol_path"])
    GV.ApprovalLog(r["w"]["requirements_approvals"], GV.REQUIREMENTS_APPROVE, r["gov"]).approve(
        subject_version=r["pol"]["policy_version"], subject_sha256=digest, approver="own1",
        reference=FX.REF)
    return digest


def _approve_manifest(r, path=None):
    path = path or r["man_path"]
    with open(path, "rb") as fh:
        raw = fh.read()
    return GV.ApprovalLog(r["w"]["dataset_approvals"], GV.REQUIREMENTS_APPROVE, r["gov"]).approve(
        subject_version=json.loads(raw.decode("utf-8")).get("manifest_version"),
        subject_sha256=_sha_bytes(raw), approver="own1", reference=FX.REF)


def _config(d, man_path):
    """A copy of the training config pointing at `man_path` - the edit the owner would make."""
    import yaml
    with open(TG.PATHS["training_config"], encoding="utf-8") as fh:
        cfg = yaml.safe_load(fh)
    cfg["data"]["split_manifest"] = man_path
    path = os.path.join(d, "train_%s.yaml" % _sha_bytes(man_path.encode())[:8])
    with open(path, "w", encoding="utf-8") as fh:
        yaml.safe_dump(cfg, fh)
    return path


def _ready(d):
    """A synthetic world in which training would be permitted once the manifest is approved:
    three videos (TRAIN / DEV / HELDOUT), an approved requirements policy, criteria and minimums
    FROZEN before any label, two independent blind passes on every contact, two adjudicated
    disagreements (one in TRAIN, one in DEV) and a manifest built by `build_manifest`.
    Agreement: 10 of 12 events overall, 1 of 2 in DEV."""
    w = FX.world(d)
    gov = _gov(w)
    with open(w["requirements"], encoding="utf-8") as fh:
        pol = json.load(fh)
    pol["class_minimums"] = {"TRAIN": {c: 1 for c in NINE}, "DEV": {c: 0 for c in NINE},
                             "HELDOUT": {c: 0 for c in NINE}}
    pol["minimum_independent_sessions"] = {"HELDOUT": 1}
    pol["agreement"]["minimum_pass_agreement"] = 0.5
    r = {"d": d, "w": w, "gov": gov, "pol": pol, "pol_path": w["requirements"],
         "man_path": os.path.join(d, "manifest.json")}
    req_sha = _approve_policy(r)
    FX.align_criteria(w, pol)
    HF.freeze(approver="own1", reference=FX.REF, paths=w, gov=gov)
    st = _store(w, d)
    r["store"] = st
    frames = []
    for i, cls in enumerate(NINE):
        f = 100 + 40 * i
        frames.append(f)
        st.append(_rec(cls, p=1, who="ann1", frame=f))
        st.append(_rec("clear" if cls == "smash" else cls, p=2, who="ann2", frame=f))
    st.append(_adj("smash", frame=100))
    st.append(_rec("drop", p=1, who="ann1", frame=300, vid=1))
    st.append(_rec("drop", p=2, who="ann2", frame=300, vid=1))
    st.append(_rec("lift", p=1, who="ann1", frame=340, vid=1))
    st.append(_rec("drive", p=2, who="ann2", frame=340, vid=1))
    st.append(_adj("lift", frame=340, vid=1))
    st.append(_rec("drop", p=1, who="ann1", frame=300, vid=2))
    st.append(_rec("drop", p=2, who="ann2", frame=300, vid=2))
    r["cands"] = [FX.candidate(0, CONTRACT, contact_frames=frames),
                  FX.candidate(1, CONTRACT, contact_frames=[300, 340]),
                  FX.candidate(2, CONTRACT, contact_frames=[300])]
    AR.build_manifest(r["cands"], st, DR.load_context(w), manifest_version="synthetic/1",
                      requirements_sha256=req_sha, out_path=r["man_path"])
    return r


def _paths(r, man_path=None, **over):
    man_path = man_path or r["man_path"]
    p = {"dataset_manifest": man_path, "training_config": _config(r["d"], man_path),
         "requirements": r["pol_path"],
         "requirements_approvals": r["w"]["requirements_approvals"],
         "dataset_approvals": r["w"]["dataset_approvals"], "reviewers": r["w"]["reviewers"],
         "ledger": r["w"]["ledger"], "contract_approvals": r["w"]["contract_approvals"],
         "acceptance_criteria": r["w"]["acceptance_criteria"],
         "heldout_freeze": r["w"]["heldout_freeze"]}
    p.update(over)
    return p


def _gate(r, man_path=None, readiness=None, **over):
    return TG.evaluate(_paths(r, man_path, **over), readiness_paths=readiness or r["w"])


def _c(gate, name):
    return next(c for c in gate["checks"] if c["check"] == name)


def _variant(r, name, mutate, approve=True):
    with open(r["man_path"], encoding="utf-8") as fh:
        doc = json.load(fh)
    mutate(doc)
    path = os.path.join(r["d"], name)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, indent=1, sort_keys=True)
    if approve:
        _approve_manifest(r, path)
    return path


# ==================================================================== A: approving authority
def test_01_a_missing_approving_authority_keeps_the_contract_blocked():
    with tempfile.TemporaryDirectory() as d:
        w = FX.world(d, grants=False)
        st = AC.approval_status(CONTRACT, **_args(w))
        assert st["status"] == "NOT_APPROVED" and st["reasons"] == ["NO_APPROVAL_RECORD"]
        s = _gov(w).status()
        assert s["status"] == "BLOCKED"
        for b in ("NO_APPROVING_AUTHORITY_WITH_CONTRACT_APPROVAL", "NO_REQUIREMENTS_APPROVER",
                  "NEEDS_TWO_ANNOTATORS_AND_A_SEPARATE_ADJUDICATOR", "NO_DATASET_RIGHTS_REVIEWER"):
            assert b in s["blockers"], b
        # the APPROVING_AUTHORITY role in the registry is identity, not permission
        _raises(lambda: AC.approve(CONTRACT, approver="own1", reference=FX.REF, **_args(w)),
                ValueError, "NO_GRANT_IN_LEDGER")
        assert not os.path.exists(w["contract_approvals"]), "a refused approval writes nothing"
        assert _check(_row(w, FX.candidate(0, CONTRACT)), "annotation_contract")["reason"] \
            == "ANNOTATION_CONTRACT_NOT_APPROVED"
        real = _store(w, d, "real.jsonl", sandbox=False)
        _raises(lambda: real.append(_rec("smash")), ValueError, "not approved")
        assert real.entries() == []


def test_02_unauthorised_approvals_are_refused_and_hand_written_ones_are_invalid():
    with tempfile.TemporaryDirectory() as d:
        w = FX.world(d, approve_contract=False)
        for who, why in (("ann1", "ROLE_IS_NOT_APPROVING_AUTHORITY"),
                         ("rev1", "ROLE_IS_NOT_APPROVING_AUTHORITY"),
                         ("own2", "NO_GRANT_IN_LEDGER"), ("old1", "REVIEWER_NOT_ACTIVE"),
                         ("anon", "REGISTRY_IDENTITY_INCOMPLETE"),
                         ("ghost", "NOT_IN_REVIEWER_REGISTRY")):
            _raises(lambda: AC.approve(CONTRACT, approver=who, reference=FX.REF, **_args(w)),
                    ValueError, why)
        _raises(lambda: AC.approve(CONTRACT, approver="own1", reference="  ", **_args(w)),
                ValueError, "reference")
        assert not os.path.exists(w["contract_approvals"])
        log = GV.ChainedLog(w["contract_approvals"])
        log.append({"action": "APPROVE", "permission": GV.CONTRACT_APPROVE,
                    "subject_version": CONTRACT["contract_version"],
                    "subject_sha256": CONTRACT["_sha256"], "approved_by": "own2",
                    "approved_at": GV.now(), "authorisation_reference": "typed in by hand"})
        st = AC.approval_status(CONTRACT, **_args(w))
        assert st["status"] == "INVALID" and st["reasons"] == [
            "APPROVER_NOT_AUTHORISED_AT_APPROVAL:NO_GRANT_IN_LEDGER"]
        assert _check(_row(w, FX.candidate(0, CONTRACT)), "annotation_contract")["status"] \
            == "BLOCKED"
        # a backdated entry by a real approver, dated before their grant, is invalid too
        log.append({"action": "APPROVE", "permission": GV.CONTRACT_APPROVE,
                    "subject_version": CONTRACT["contract_version"],
                    "subject_sha256": CONTRACT["_sha256"], "approved_by": "own1",
                    "approved_at": "2026-09-01T00:00:00+00:00",
                    "authorisation_reference": "backdated"})
        assert AC.approval_status(CONTRACT, **_args(w))["status"] == "INVALID"


def test_03_grants_need_the_owner_a_reference_an_identity_and_separation_of_duties():
    with tempfile.TemporaryDirectory() as d:
        w = FX.world(d)
        gov = _gov(w)
        n0 = len(gov.ledger.entries())

        def g(rid, perm, by=GV.OWNER, ref=FX.REF):
            return gov.grant(rid, perm, authorised_by=by, reference=ref)
        _raises(lambda: g("own2", GV.CONTRACT_APPROVE, by="own2"), ValueError,
                "self-authorisation")
        _raises(lambda: g("own2", GV.CONTRACT_APPROVE, by="own1"), ValueError,
                "only by PROJECT_OWNER")
        _raises(lambda: g("ann2", GV.RIGHTS_REVIEW, by="own1"), ValueError,
                "only by PROJECT_OWNER")
        _raises(lambda: g("ann2", GV.PASS_1, by="ann1"), ValueError,
                "effective contract approver")
        _raises(lambda: g("ann2", GV.PASS_1, ref=""), ValueError, "authorisation_reference")
        _raises(lambda: g("ann2", "STROKE_EVERYTHING"), ValueError, "unknown permission")
        _raises(lambda: g("ann2", GV.CONTRACT_APPROVE), ValueError,
                "ROLE_IS_NOT_APPROVING_AUTHORITY")
        _raises(lambda: g("old1", GV.PASS_1), ValueError, "REVIEWER_NOT_ACTIVE")
        _raises(lambda: g("anon", GV.PASS_1), ValueError, "REGISTRY_IDENTITY_INCOMPLETE")
        _raises(lambda: g("ghost", GV.PASS_1), ValueError, "NOT_IN_REVIEWER_REGISTRY")
        # separation of duties, in both directions
        _raises(lambda: g("own1", GV.PASS_1), ValueError, "separation of duties")
        g("own2", GV.PASS_2)
        _raises(lambda: g("own2", GV.CONTRACT_APPROVE), ValueError, "separation of duties")
        # an effective contract approver may grant labelling permissions
        g("ann2", GV.PASS_1, by="own1")
        assert gov.effective("ann2", GV.PASS_1) == (True, "GRANTED")
        assert len(gov.ledger.entries()) == n0 + 2, "every refused change wrote nothing"
        # a grant appended around grant() still cannot give an annotator approval power
        gov.ledger.append({"ledger_version": GV.VERSION, "action": "GRANT", "reviewer_id": "own2",
                           "permission": GV.CONTRACT_APPROVE, "authorised_by": GV.OWNER,
                           "authorisation_reference": FX.REF, "effective_from": FX.ISO})
        assert gov.effective("own2", GV.CONTRACT_APPROVE) == (
            False, "SEPARATION_OF_DUTIES_HOLDS_LABELLING_PERMISSION")
        assert gov.ledger.verify() == []
    with tempfile.TemporaryDirectory() as d:
        reg = FX.registry_doc()
        for r in reg["reviewers"]:
            r["scope"] = ["stroke_annotation", "stroke_adjudication", GV.PASS_1,
                          GV.CONTRACT_APPROVE]
        w = FX.world(d, grants=False, registry=reg)
        gov = _gov(w)
        assert gov.effective("ann1", GV.PASS_1) == (False, "NO_GRANT_IN_LEDGER"), \
            "a scope typed into the registry grants nothing"
        assert gov.status()["holders"] == {p: 0 for p in GV.PERMISSIONS}


def test_04_revoked_and_expired_permissions_stop_counting_and_the_history_stays():
    with tempfile.TemporaryDirectory() as d:
        w = FX.world(d)
        gov = _gov(w)
        st = _store(w, d)
        gov.revoke("ann1", GV.PASS_1, authorised_by=GV.OWNER, reference=FX.REF,
                   reason="left the project")
        assert gov.effective("ann1", GV.PASS_1) == (False, "REVOKED")
        assert gov.effective("ann1", GV.PASS_1, at=AFTER_GRANTS) == (True, "GRANTED"), \
            "a revocation does not rewrite the past"
        _raises(lambda: st.append(_rec("smash", p=1, who="ann1")), ValueError, "REVOKED")
        assert [(e["action"], e["permission"]) for e in gov.ledger.entries()
                if e["reviewer_id"] == "ann1"] == [("GRANT", GV.PASS_1), ("REVOKE", GV.PASS_1)]
        gov.grant("ann2", GV.PASS_1, authorised_by=GV.OWNER, reference=FX.REF,
                  effective_from=FX.ISO, effective_until="2026-10-05T00:00:00+00:00")
        assert gov.effective("ann2", GV.PASS_1) == (False, "GRANT_EXPIRED")
        gov.grant("ann3", GV.ADJUDICATE, authorised_by=GV.OWNER, reference=FX.REF,
                  effective_from="2099-01-01T00:00:00+00:00")
        assert gov.effective("ann3", GV.ADJUDICATE) == (False, "NO_GRANT_IN_LEDGER")
        _raises(lambda: gov.revoke("rev1", GV.RIGHTS_REVIEW, authorised_by="own1",
                                   reference=FX.REF), ValueError, "only by PROJECT_OWNER")
        _raises(lambda: gov.revoke("rev1", GV.RIGHTS_REVIEW, authorised_by=GV.OWNER,
                                   reference=""), ValueError, "reference")
        reg = FX.registry_doc()
        next(r for r in reg["reviewers"] if r["reviewer_id"] == "ann2")["status"] = "INACTIVE"
        FX.write(d, "reviewers.json", reg)
        assert gov.effective("ann2", GV.PASS_2) == (False, "REVIEWER_NOT_ACTIVE"), \
            "an inactive identity overrides any grant"
        assert gov.status()["annotation_workflow_staffed"] is False
        row = _row(w, FX.candidate(0, CONTRACT))
        assert "ANNOTATOR_NOT_AUTHORISED" in _check(row, "reviewer_authorization")["reason"]
        assert gov.ledger.verify() == []


def test_05_version_mismatch_changed_bytes_and_a_revoked_approver():
    with tempfile.TemporaryDirectory() as d:
        w = FX.world(d)
        assert AC.approval_status(CONTRACT, **_args(w))["status"] == "APPROVED"
        other = dict(CONTRACT, contract_version="nine_class_annotation_contract/99")
        assert AC.approval_status(other, **_args(w))["status"] == "STALE"
        with open(AC.CONTRACT_PATH, encoding="utf-8") as fh:
            same_content = json.load(fh)
        edited = AC.load(FX.write(d, "contract.json", same_content))
        assert edited["_sha256"] != CONTRACT["_sha256"], "re-serialised bytes are other bytes"
        assert AC.approval_status(edited, **_args(w))["reasons"] == [
            "APPROVAL_IS_FOR_A_DIFFERENT_VERSION_OR_BYTES"]
        row = _row(w, FX.candidate(0, CONTRACT,
                                   annotation_contract_version="nine_class_annotation_contract/99"))
        assert _check(row, "annotation_contract")["reason"] == "CONTRACT_VERSION_MISMATCH"
        rec = _rec("smash")
        rec["contract_version"] = "nine_class_annotation_contract/99"
        _raises(lambda: _store(w, d).append(rec), ValueError, "CONTRACT_VERSION")
        _gov(w).revoke("own1", GV.CONTRACT_APPROVE, authorised_by=GV.OWNER, reference=FX.REF)
        st = AC.approval_status(CONTRACT, **_args(w))
        assert st["status"] == "STALE"
        assert st["reasons"] == ["APPROVER_NO_LONGER_AUTHORISED:REVOKED"]
        assert len(GV.ChainedLog(w["contract_approvals"]).entries()) == 1, \
            "the approval stays on record; it just stops counting"
        _raises(lambda: _store(w, d, "real.jsonl", sandbox=False).append(_rec("smash")),
                ValueError, "not approved")
        missing = AC.approval_status(CONTRACT, os.path.join(d, "absent.jsonl"), w["reviewers"],
                                     w["ledger"])
        assert missing["reasons"] == ["NO_APPROVAL_RECORD"]
        broken = json.loads(json.dumps(CONTRACT))
        broken["classes"][0]["name"] = "clear"
        assert AC.approval_status(broken, **_args(w))["reasons"] == ["CONTRACT_NOT_WELL_FORMED"]
        _raises(lambda: AC.approve(broken, approver="own1", reference=FX.REF, **_args(w)),
                ValueError, "not well formed")


def test_06_edited_or_deleted_history_fails_closed_everywhere():
    with tempfile.TemporaryDirectory() as d:
        w = FX.world(d)
        gov = _gov(w)
        _tamper(w["ledger"], 0, lambda e: e.update(permission=GV.ADJUDICATE))
        assert gov.ledger.verify()
        assert gov.effective("ann2", GV.PASS_2) == (False, "PERMISSION_LEDGER_CHAIN_BROKEN")
        s = gov.status()
        assert s["ledger_chain"] == "BROKEN" and s["status"] == "BLOCKED"
        _raises(lambda: gov.grant("ann2", GV.PASS_1, authorised_by=GV.OWNER, reference=FX.REF),
                ValueError, "broken")
        assert AC.approval_status(CONTRACT, **_args(w))["status"] == "INVALID"
        row = _row(w, FX.candidate(0, CONTRACT))
        assert _check(row, "reviewer_authorization")["status"] == "FAIL"
        assert _check(row, "rights_review")["status"] == "FAIL"
    with tempfile.TemporaryDirectory() as d:
        w = FX.world(d)
        AC.approve(CONTRACT, approver="own1", reference="a second approval", **_args(w))
        with open(w["contract_approvals"], encoding="utf-8") as fh:
            lines = fh.read().splitlines()
        with open(w["contract_approvals"], "w", encoding="utf-8", newline="\n") as fh:
            fh.write("\n".join(lines[1:]) + "\n")
        st = AC.approval_status(CONTRACT, **_args(w))
        assert st["status"] == "INVALID" and st["reasons"] == ["APPROVAL_LOG_CHAIN_BROKEN"]
        _tamper(w["rights_reviews"], 0, lambda e: e.update(permitted_uses=list(RR.USES)))
        row = _row(w, FX.candidate(0, CONTRACT))
        assert _check(row, "rights_review")["reason"] == "RIGHTS_REVIEW_LOG_CHAIN_BROKEN"
        _raises(lambda: RR.RightsReviews(w["rights_reviews"], w["reviewers"], w["ledger"]).record(
            content_sha256=FX.sha(1), decision="REJECTED", reviewer="rev1",
            evidence_reference=FX.REF), ValueError, "broken")
    with tempfile.TemporaryDirectory() as d:
        w = FX.world(d)
        st = _store(w, d)
        st.append(_rec("smash", p=1, who="ann1"))
        st.append(_rec("drop", p=2, who="ann2"))
        _tamper(st.path, 0, lambda e: e["record"]["label"].update(
            class_name="drop", class_id=NINE.index("drop")))
        assert st.verify_chain()
        _raises(lambda: st.append(_adj("smash")), ValueError, "broken")
        row = AR.video_readiness(FX.candidate(0, CONTRACT, contact_frames=[100]), st,
                                 DR.load_context(w))
        assert _check(row, "history_preserved")["reason"] == "HISTORY_CHAIN_BROKEN"


# ==================================================================== B: rights onboarding
def test_07_missing_rights_or_consent_blocks_and_nothing_else_stands_in_for_them():
    with tempfile.TemporaryDirectory() as d:
        w = FX.world(tempfile.mkdtemp(dir=d), declarations=[], consent=[])
        row = _row(w, FX.candidate(0, CONTRACT, filename="licensed_and_consented.mp4",
                                   consent=True, uploaded_by="the owner"))
        for name, reason in (("rights_declaration", "NO_RIGHTS_DECLARATION"),
                             ("player_consent", "NO_CONSENT_DECLARATION"),
                             ("rights_review", "NO_RIGHTS_REVIEW_DECISION"),
                             ("storage_permitted", "STORAGE_NEEDS_A_VALID_RIGHTS_DECLARATION")):
            assert _check(row, name) == {"check": name, "status": "BLOCKED", "reason": reason}
        assert row["verdict"] == "BLOCKED"
        cleared_no_consent = _row(FX.world(tempfile.mkdtemp(dir=d), consent=[]),
                                  FX.candidate(0, CONTRACT))
        assert _check(cleared_no_consent, "rights_review")["status"] == "PASS"
        assert _check(cleared_no_consent, "player_consent")["status"] == "BLOCKED"
        assert cleared_no_consent["verdict"] == "BLOCKED", "a rights decision is not consent"
        no_review = _row(FX.world(tempfile.mkdtemp(dir=d), review_shas=[]),
                         FX.candidate(0, CONTRACT))
        assert _check(no_review, "rights_declaration")["status"] == "PASS"
        assert _check(no_review, "rights_review")["status"] == "BLOCKED"
        assert no_review["verdict"] == "BLOCKED", "a declaration still needs a human review"


def test_08_rights_review_records_human_decisions_and_never_makes_one():
    with tempfile.TemporaryDirectory() as d:
        decl = FX.rights_decl(FX.sha(0))
        w = FX.world(d, declarations=[decl], review_shas=[])
        rr = RR.RightsReviews(w["rights_reviews"], w["reviewers"], w["ledger"])
        ok = dict(content_sha256=FX.sha(0), decision="RIGHTS_CLEARED", reviewer="rev1",
                  evidence_reference=FX.REF, permitted_uses=FX.ALL_USES,
                  declaration_sha256=RR.declaration_sha(decl))
        for over, why in (({"reviewer": "ann1"}, "lacks DATASET_RIGHTS_REVIEW"),
                          ({"reviewer": "own1"}, "lacks DATASET_RIGHTS_REVIEW"),
                          ({"content_sha256": "abc"}, "64-hex"),
                          ({"decision": "APPROVED"}, "decision must be"),
                          ({"evidence_reference": ""}, "evidence_reference"),
                          ({"permitted_uses": ["selling"]}, "unknown use"),
                          ({"permitted_uses": []}, "permitted uses"),
                          ({"declaration_sha256": None}, "permitted uses")):
            _raises(lambda: rr.record(**{**ok, **over}), ValueError, why)
        assert not os.path.exists(w["rights_reviews"]), "a refused decision writes nothing"
        cand = FX.candidate(0, CONTRACT)
        assert _check(_row(w, cand), "rights_review")["reason"] == "NO_RIGHTS_REVIEW_DECISION"
        rr.record(**{**ok, "decision": "NEEDS_MORE_EVIDENCE", "permitted_uses": [],
                     "declaration_sha256": None})
        assert _check(_row(w, cand), "rights_review") == {
            "check": "rights_review", "status": "BLOCKED",
            "reason": "RIGHTS_REVIEW:NEEDS_MORE_EVIDENCE"}
        rr.record(**{**ok, "permitted_uses": ["storage", "annotation"]})
        assert _check(_row(w, cand), "rights_review")["reason"] == \
            "USES_NOT_CLEARED_BY_REVIEW:training,evaluation"
        rr.record(**ok)
        assert _check(_row(w, cand), "rights_review")["status"] == "PASS"
        # the declaration is edited after the decision: STALE, and nothing is erased
        with open(w["rights"], encoding="utf-8") as fh:
            doc = json.load(fh)
        doc["declarations"][0]["rights_evidence"] = "a different account of the recording"
        with open(w["rights"], "w", encoding="utf-8") as fh:
            json.dump(doc, fh)
        c = _check(_row(w, cand), "rights_review")
        assert c["status"] == "BLOCKED" and c["reason"] == "DECLARATION_CHANGED_SINCE_THE_DECISION"
        assert [e["decision"] for e in rr.history(FX.sha(0))] == [
            "NEEDS_MORE_EVIDENCE", "RIGHTS_CLEARED", "RIGHTS_CLEARED"]
        rr.record(**{**ok, "decision": "REJECTED", "permitted_uses": [],
                     "declaration_sha256": None})
        assert _check(_row(w, cand), "rights_review")["reason"] == "RIGHTS_REVIEW:REJECTED"
        # a decision made while authorised stands after the reviewer's revocation (a finding
        # about evidence at a point in time); the revoked reviewer can record nothing new
        _gov(w).revoke("rev1", GV.RIGHTS_REVIEW, authorised_by=GV.OWNER, reference=FX.REF)
        assert rr.current(FX.sha(0), None)["state"] == "DECIDED"
        _raises(lambda: rr.record(**ok), ValueError, "REVOKED")
        assert rr.log.verify() == [] and len(rr.history(FX.sha(0))) == 4


def test_09_a_content_hash_finding_outranks_any_label_filename_or_review():
    with tempfile.TemporaryDirectory() as d:
        blocked, waiting = FX.sha(0), FX.sha(1)
        w = FX.world(tempfile.mkdtemp(dir=d), registry_videos=[
            {"file": {"sha256": blocked}, "final_rights_status": "LICENSE_BLOCKED"}])
        relabelled = FX.candidate(0, CONTRACT, source="FIRST_PARTY", dataset="club_sessions",
                                  filename="our_own_club_recording.mp4",
                                  uploaded_by="the owner")
        row = _row(w, relabelled)
        assert _check(row, "documentary_finding") == {
            "check": "documentary_finding", "status": "FAIL",
            "reason": "DOCUMENTARY_FINDING:LICENSE_BLOCKED"}
        assert _check(row, "rights_review")["status"] == "PASS", \
            "even a current RIGHTS_CLEARED decision does not lift LICENSE_BLOCKED"
        assert _check(row, "rights_declaration")["reason"].startswith(
            "CONTRADICTS_DOCUMENTARY_FINDING")
        assert row["verdict"] == "FAIL"
        upload = FX.candidate(0, CONTRACT, candidate_id="upload", source="OPERATOR_UPLOAD",
                              dataset="operator_upload", group="match_9")
        rep = DR.validate_set([relabelled, upload], DR.load_context(w))
        assert rep["set_checks"][0]["reason"] == "SAME_BYTES_LISTED_TWICE"
        assert rep["verdicts"] == {"FAIL": 2}
        reg = [{"file": {"sha256": waiting}, "final_rights_status": "NEEDS_HUMAN_RIGHTS_REVIEW"}]
        w2 = FX.world(tempfile.mkdtemp(dir=d), registry_videos=reg, review_shas=[])
        cand = FX.candidate(1, CONTRACT)
        assert _check(_row(w2, cand), "documentary_finding")["reason"] == \
            "DOCUMENTARY_FINDING:NEEDS_HUMAN_RIGHTS_REVIEW"
        rr = RR.RightsReviews(w2["rights_reviews"], w2["reviewers"], w2["ledger"])
        rr.record(content_sha256=waiting, decision="NEEDS_MORE_EVIDENCE", reviewer="rev1",
                  evidence_reference=FX.REF)
        assert _check(_row(w2, cand), "documentary_finding")["status"] == "BLOCKED"
        rr.record(content_sha256=waiting, decision="RIGHTS_CLEARED", reviewer="rev1",
                  evidence_reference=FX.REF, permitted_uses=FX.ALL_USES,
                  declaration_sha256=RR.declaration_sha(FX.rights_decl(waiting)))
        c = _check(_row(w2, cand), "documentary_finding")
        assert c["status"] == "PASS" and c["detail"]["lifted_by"] == "RIGHTS_REVIEW"
        with open(w2["registry"], encoding="utf-8") as fh:
            assert json.load(fh)["videos"][0]["final_rights_status"] == \
                "NEEDS_HUMAN_RIGHTS_REVIEW", "the decision sits beside the finding, never over it"
        # the declaration changes: the decision is stale and the bytes are blocked again
        with open(w2["rights"], encoding="utf-8") as fh:
            doc = json.load(fh)
        next(x for x in doc["declarations"] if x["video_sha256"] == waiting)[
            "declared_by"] = "someone else"
        with open(w2["rights"], "w", encoding="utf-8") as fh:
            json.dump(doc, fh)
        assert _check(_row(w2, cand), "documentary_finding")["status"] == "BLOCKED"


def test_10_the_real_duplicate_uploads_keep_their_documentary_findings():
    """The two stored uploads that duplicate registered videos are recognised by the rights
    registry's RECORDED fingerprints (their digest-prefix file names point to them). Neither
    file - nor any other upload - is opened: none is cleared, so none may be read."""
    import stroke_data_readiness as SDR
    uploads = os.path.normcase(os.path.join(ROOT, "outputs", "uploads"))
    opened, armed = [], [True]

    def hook(event, args):
        if armed[0] and event == "open" and args and isinstance(args[0], (str, os.PathLike)):
            p = os.path.normcase(os.path.abspath(os.fspath(args[0])))
            if p.startswith(uploads):
                opened.append(p)
    sys.addaudithook(hook)
    try:
        cands = SDR.inventory()
        rep = DR.validate_set(cands)
    finally:
        armed[0] = False                         # an audit hook cannot be removed; disarmed
    assert opened == [], "an upload was read: %s" % opened[:2]
    recorded = {c["content_sha256"][:12] for c in cands
                if c["source"] == "OPERATOR_UPLOAD" and c["fingerprint"] == SDR.RECORDED}
    assert {"c3b748e38dc3", "f274affa4d4f"} <= recorded
    rows = collections.defaultdict(list)
    for r in rep["rows"]:
        rows[r["sha256_prefix"]].append(r)
    assert len(rows["c3b748e38dc3"]) >= 2 and len(rows["f274affa4d4f"]) >= 2, \
        "each upload duplicates a registered video by content hash"
    assert "OPERATOR_UPLOAD" in {r["source"] for r in rows["c3b748e38dc3"]}
    for r in rows["c3b748e38dc3"]:
        assert _check(r, "documentary_finding")["reason"] == "DOCUMENTARY_FINDING:LICENSE_BLOCKED"
        assert _check(r, "documentary_finding")["status"] == "FAIL" and r["verdict"] == "FAIL"
    for r in rows["f274affa4d4f"]:
        c = _check(r, "documentary_finding")
        assert c["status"] == "BLOCKED" and c["reason"] == \
            "DOCUMENTARY_FINDING:NEEDS_HUMAN_RIGHTS_REVIEW"
        assert r["verdict"] != "PASS"
    assert not os.path.exists(RR.LEDGER_PATH), "no rights decision has been recorded"
    assert all(_check(r, "rights_review")["reason"] == "NO_RIGHTS_REVIEW_DECISION"
               for r in rep["rows"])


# ==================================================================== C: two-pass workflow
def test_11_two_passes_by_two_permitted_people_and_no_unauthorised_label():
    with tempfile.TemporaryDirectory() as d:
        w = FX.world(d)
        gov = _gov(w)
        st = _store(w, d)
        for who, p, why in (("ann1", 2, "lacks STROKE_ANNOTATE_PASS_2"),
                            ("ann2", 1, "lacks STROKE_ANNOTATE_PASS_1"),
                            ("adj1", 1, "lacks"), ("own1", 1, "lacks"), ("rev1", 2, "lacks"),
                            ("old1", 1, "REVIEWER_NOT_ACTIVE"),
                            ("anon", 1, "REGISTRY_IDENTITY_INCOMPLETE"),
                            ("ghost", 1, "NOT_IN_REVIEWER_REGISTRY"),
                            ("temporal_stroke_model", 1, "NOT_IN_REVIEWER_REGISTRY")):
            _raises(lambda: st.append(_rec("smash", p=p, who=who)), ValueError, why)
        assert st.entries() == [], "no refused label reached the store"
        st.append(_rec("smash", p=1, who="ann3"))
        _raises(lambda: st.append(_rec("smash", p=2, who="ann3")), ValueError,
                "two different annotators")
        st.append(_rec("smash", p=2, who="ann2"))
        gov.grant("adj1", GV.PASS_1, authorised_by=GV.OWNER, reference=FX.REF)
        st.append(_rec("smash", p=1, who="adj1", frame=200))
        st.append(_rec("drop", p=2, who="ann2", frame=200))
        _raises(lambda: st.append(_adj("drop", frame=200)), ValueError, "must not have annotated")
        no_event = _rec("smash", p=1, who="ann1", frame=300)
        no_event["event"]["contact_frame"] = None
        _raises(lambda: st.append(no_event), ValueError, "EVENT_CONTACT_FRAME")
        _raises(lambda: AS.Store(os.path.join(ROOT, "outputs", "x.jsonl"), sandbox=True),
                ValueError, "sandbox")


def test_12_adjudication_appends_and_never_replaces_the_original_labels():
    with tempfile.TemporaryDirectory() as d:
        w = FX.world(d)
        st = _store(w, d)
        e1 = st.append(_rec("smash", p=1, who="ann1"))
        e2 = st.append(_rec("clear", p=2, who="ann2"))
        key = AS.event_key(e1["record"]["event"])
        sneaky = _adj("smash")
        sneaky["supersedes"] = e2["entry_sha256"]
        _raises(lambda: st.append(sneaky), ValueError, "same reviewer")
        over = _rec("smash", p=2, who="ann3")
        over["supersedes"] = e2["entry_sha256"]
        _raises(lambda: st.append(over), ValueError, "same reviewer")
        e3 = st.append(_adj("smash", reason="the racket face closes over the shuttle"))
        assert [(e["record"]["pass"], e["record"]["label"]["class_name"])
                for e in st.history(key)] == [(1, "smash"), (2, "clear"), ("ADJUDICATION", "smash")]
        assert st.agreement()[key] == "DISAGREED", "the disagreement itself stays on record"
        assert st.resolved()[key]["via"] == "ADJUDICATED"
        _raises(lambda: st.append(_adj("clear")), ValueError, "already recorded")
        st.append(_rec(state="UNCERTAIN", between=["drop", "net_shot"], p=1, who="ann1",
                       frame=200))
        st.append(_rec(state="UNCERTAIN", between=["net_shot", "drop"], p=2, who="ann2",
                       frame=200))
        rows = {r["contact_frame"]: r for r in st.export_guide_schema(
            {FX.sha(0): {"video_id": "v0", "fps": 30.0}})}
        a = rows[100]
        guide = {"video_id", "sha256", "session_id", "match_id", "player_id", "contact_frame",
                 "start_frame", "end_frame", "fps", "label", "annotator", "annotation_timestamp",
                 "annotation_status", "rights_reference"}
        assert guide <= set(a)
        assert a["label"] == "smash" and a["annotator"] == ["ann1", "ann2"]
        assert a["adjudicator"] == "adj1" and a["annotation_status"] == "APPROVED"
        assert (a["start_frame"], a["end_frame"]) == (85, 115)
        assert a["annotation_timestamp"] == e3["recorded_at"]
        assert a["video_id"] == "v0" and a["fps"] == 30.0 and a["player_id"] is None
        assert set(a["null_reasons"]) == {"session_id", "match_id", "rights_reference",
                                          "player_id"}, "absent fields are null WITH a reason"
        assert {v.split(":")[0] for v in a["null_reasons"].values()} <= {
            "MISSING", "UNAVAILABLE"}, "reasons use the guide's evidence vocabulary"
        u = rows[200]
        assert u["label"] is None and u["annotation_status"] == "UNCERTAIN"
        assert u["adjudicator"] is None


def test_13_annotation_readiness_walks_the_ten_steps_and_the_manifest_waits_for_all():
    steps = ("rights_and_consent", "contract", "reviewers", "first_pass", "second_pass",
             "agreement", "adjudication", "history_preserved", "schema", "hashes",
             "heldout_freeze")
    with tempfile.TemporaryDirectory() as d:
        w = FX.world(d)
        ctx = DR.load_context(w)
        st = _store(w, d)
        cand = FX.candidate(0, CONTRACT, contact_frames=[100, 140])

        def status():
            r = AR.video_readiness(cand, st, ctx)
            return r["verdict"], {c["check"]: c["status"] for c in r["checks"]}
        v, s = status()
        assert tuple(s) == steps and v == "BLOCKED" and s["first_pass"] == "BLOCKED"
        assert s["heldout_freeze"] == "NOT_APPLICABLE", "a TRAIN video needs no freeze"
        st.append(_rec("smash", p=1, who="ann1"))
        st.append(_rec("lift", p=1, who="ann1", frame=140))
        v, s = status()
        assert s["first_pass"] == "PASS" and s["second_pass"] == "BLOCKED"
        assert s["agreement"] == "BLOCKED"
        st.append(_rec("clear", p=2, who="ann2"))
        st.append(_rec("lift", p=2, who="ann2", frame=140))
        v, s = status()
        assert s["agreement"] == "PASS" and s["adjudication"] == "BLOCKED" and v == "BLOCKED"
        st.append(_adj("smash"))
        v, s = status()
        assert v == "PASS", s
        h = _check(AR.video_readiness(cand, st, ctx), "hashes")["detail"]
        assert h["video_sha256"] == FX.sha(0) and h["contract_sha256"] == CONTRACT["_sha256"]
        assert h["store_sha256"] == _sha_file(st.path)
        bad = FX.candidate(0, CONTRACT, contact_frames=[100, 140],
                           reviewers={"annotators": ["ann1", "old1"], "adjudicator": "adj1"})
        assert _check(AR.video_readiness(bad, st, ctx), "reviewers")["status"] == "FAIL"
        out = os.path.join(d, "manifest.json")
        kw = dict(manifest_version="synthetic/1", out_path=out)
        _raises(lambda: AR.build_manifest([], st, ctx, requirements_sha256="x", **kw),
                ValueError, "no candidates")
        _raises(lambda: AR.build_manifest([cand, FX.candidate(1, CONTRACT, contact_frames=[300])],
                                          st, ctx, requirements_sha256="x", **kw),
                ValueError, "not every video is ready")
        _raises(lambda: AR.build_manifest([cand], st, ctx, requirements_sha256="", **kw),
                ValueError, "requirements policy hash")
        assert not os.path.exists(out), "a refused manifest is never written, even partly"
        AR.build_manifest([cand], st, ctx, requirements_sha256="ab" * 32, **kw)
        with open(out, encoding="utf-8") as fh:
            man = json.load(fh)
        assert man["annotation_store_sha256"] == _sha_file(st.path) and man["sandbox"] is True
        assert man["contract_sha256"] == CONTRACT["_sha256"]
        assert man["video_sha256"] == [FX.sha(0)]


# ==================================================================== D: manifests and policy
def test_14_unapproved_incomplete_inconsistent_or_stale_manifests_refuse():
    with tempfile.TemporaryDirectory() as d:
        r = _ready(d)
        g = _gate(r)
        assert g["verdict"] == "BLOCKED" and g["failing"] == ["dataset_manifest"]
        assert _c(g, "dataset_manifest")["reason"].startswith("MANIFEST_NOT_APPROVED")
        _approve_manifest(r)
        assert _gate(r)["verdict"] == "READY_FOR_TRAINING"
        incomplete = _variant(r, "incomplete.json", lambda m: m.pop("requirements_sha256"))
        assert _c(_gate(r, incomplete), "dataset_manifest")["reason"] == "MANIFEST_INCOMPLETE"
        schema = _variant(r, "schema.json", lambda m: m.update(schema="other/1"))
        assert _c(_gate(r, schema), "dataset_manifest")["reason"] == "MANIFEST_INCOMPLETE"
        wrong_store = _variant(r, "store.json",
                               lambda m: m.update(annotation_store_sha256="0" * 64))
        assert _c(_gate(r, wrong_store), "labels")["reason"] == "STORE_DIFFERS_FROM_THE_MANIFEST"
        unlabelled = _variant(r, "unlabelled.json",
                              lambda m: m["candidates"][2]["contact_frames"].append(999))
        lab = _c(_gate(r, unlabelled), "labels")
        assert lab["status"] == "BLOCKED" and lab["detail"]["listed_without_a_resolved_label"] == 1
        twice = _variant(r, "twice.json", lambda m: m["candidates"].append(
            dict(m["candidates"][0], candidate_id="again", group="match_9")))
        g = _gate(r, twice)
        assert _c(g, "duplicates_and_leakage")["status"] == "FAIL"
        assert _c(g, "rights_and_consent")["status"] == "BLOCKED"
        edited = _variant(r, "edited.json", lambda m: m.update(manifest_version="synthetic/2"),
                          approve=False)
        assert _c(_gate(r, edited), "dataset_manifest")["reason"].startswith("MANIFEST_STALE:")
        with open(AC.CONTRACT_PATH, encoding="utf-8") as fh:
            contract_copy = FX.write(d, "contract_copy.json", json.load(fh))
        g = _gate(r, contract=contract_copy)
        assert _c(g, "dataset_manifest")["reason"] == \
            "MANIFEST_STALE:CONTRACT_CHANGED_SINCE_MANIFEST"
        assert _c(g, "annotation_contract")["reason"].startswith("STALE:")
        absent = _gate(r, os.path.join(d, "absent.json"))
        for name in ("rights_and_consent", "dataset_manifest"):
            assert _c(absent, name)["reason"] == "NO_TRAINING_DATASET_MANIFEST"
        assert _c(absent, "labels")["reason"] == "NO_ANNOTATION_STORE"
        no_req = _gate(r, requirements_approvals=os.path.join(d, "absent.jsonl"))
        assert _c(no_req, "requirements_policy")["reason"] == "NOT_APPROVED:NO_APPROVAL_RECORD"
        for name in ("label_quality", "class_coverage"):
            assert _c(no_req, name)["reason"] == "NO_APPROVED_REQUIREMENTS"
        r["gov"].revoke("own1", GV.REQUIREMENTS_APPROVE, authorised_by=GV.OWNER,
                        reference=FX.REF)
        g = _gate(r)
        assert _c(g, "requirements_policy")["reason"] == \
            "STALE:APPROVER_NO_LONGER_AUTHORISED:REVOKED"
        assert _c(g, "dataset_manifest")["status"] == "BLOCKED", \
            "the manifest approval falls with its approver"
        assert g["verdict"] == "BLOCKED"


def test_15_partition_leakage_and_prior_use_refuse():
    with tempfile.TemporaryDirectory() as d:
        r = _ready(d)
        _approve_manifest(r)
        leak = _variant(r, "leak.json", lambda m: m["candidates"][1].update(
            group=m["candidates"][0]["group"]))
        g = _gate(r, leak)
        assert _c(g, "partitions")["reason"] == "GROUP_SPANS_PARTITIONS"
        assert _c(g, "duplicates_and_leakage")["status"] == "FAIL"
        with open(leak, encoding="utf-8") as fh:
            leaked = json.load(fh)["candidates"]
        _raises(lambda: AR.build_manifest(leaked, r["store"], DR.load_context(r["w"]),
                                          manifest_version="v", requirements_sha256="ab" * 32,
                                          out_path=os.path.join(d, "never.json")),
                ValueError, "set-level check failed")
        assert not os.path.exists(os.path.join(d, "never.json"))
        no_heldout = _variant(r, "no_heldout.json",
                              lambda m: m["candidates"][2].update(partition="DEV"))
        assert _c(_gate(r, no_heldout), "partitions")["reason"] == \
            "TRAIN_DEV_HELDOUT_NOT_ALL_PRESENT"
        consumed = dict(r["w"], hash_index=FX.write(d, "consumed.json", {"videos": {
            FX.sha(2): {"usages": ["CONSUMED_FINAL_TEST"]}}}))
        g = _gate(r, readiness=consumed)
        assert _c(g, "duplicates_and_leakage") == {
            "check": "duplicates_and_leakage", "status": "FAIL", "reason": "prior_use"}
        assert _c(g, "rights_and_consent")["status"] == "BLOCKED"


def test_16_the_approved_policy_is_enforced_clause_by_clause_and_unapproved_means_blocked():
    with tempfile.TemporaryDirectory() as d:
        r = _ready(d)
        _approve_manifest(r)
        assert _c(_gate(r), "label_quality")["detail"] == {
            "agreement": 0.5, "minimum": 0.5, "partition": "DEV",
            "method": "pass_token_equality/1", "class_decision_agreement": 0.5}
        r["pol"]["agreement"]["minimum_pass_agreement"] = 0.75
        _approve_policy(r)
        q = _c(_gate(r), "label_quality")
        assert q["status"] == "FAIL" and q["detail"]["partition"] == "DEV", \
            "DEV agrees on 1 of 2 events: the 10-of-12 overall rate must not hide it"
        r["pol"]["agreement"].pop("partition")
        _approve_policy(r)
        assert _c(_gate(r), "label_quality")["status"] == "PASS"
        r["pol"]["class_minimums"]["HELDOUT"]["smash"] = 1
        _approve_policy(r)
        cov = _c(_gate(r), "class_coverage")
        assert cov["status"] == "FAIL" and cov["detail"]["short"] == {"HELDOUT": {"smash": 0}}
        r["pol"]["class_minimums"]["HELDOUT"]["smash"] = 0
        r["pol"]["minimum_independent_sessions"] = {"HELDOUT": 2}
        _approve_policy(r)
        cov = _c(_gate(r), "class_coverage")
        assert cov["reason"] == "TOO_FEW_INDEPENDENT_SESSIONS"
        assert cov["detail"]["sessions_short"] == {"HELDOUT": 1}
        # an edit nobody approved activates nothing: the whole policy stops counting
        r["pol"]["minimum_independent_sessions"] = {"HELDOUT": 1}
        with open(r["pol_path"], "w", encoding="utf-8") as fh:
            json.dump(r["pol"], fh)
        g = _gate(r)
        assert _c(g, "requirements_policy")["reason"].startswith("STALE:")
        assert _c(g, "class_coverage")["reason"] == "NO_APPROVED_REQUIREMENTS"
        assert g["verdict"] == "BLOCKED"


# ==================================================================== E: guarded training
def _weight_files():
    found = []
    for rel in (os.path.join("outputs", "stroke_models"),
                os.path.join("outputs", "stroke_classification")):
        for base, _, names in os.walk(os.path.join(ROOT, rel)):
            for n in names:
                if n.endswith((".pt", ".pth", ".ckpt", ".safetensors", ".onnx", ".bin")):
                    p = os.path.join(base, n)
                    found.append((os.path.relpath(p, ROOT), os.path.getsize(p)))
    return sorted(found)


def test_17_guarded_training_refuses_before_any_data_is_loaded_and_writes_no_weights():
    calls = []

    def train_fn(provenance):
        calls.append(provenance)
        return "weights would be written here"
    before = _weight_files()
    out = TE.guarded_training(train_fn)
    assert out["refused"] is True and out["trained"] is False and calls == []
    for name in ("dataset_manifest", "annotation_contract", "requirements_policy", "reviewers"):
        assert name in out["failing"], name
    assert _weight_files() == before, "a refused run creates no weights"
    with tempfile.TemporaryDirectory() as d:
        r = _ready(d)
        out = TE.guarded_training(train_fn, paths=_paths(r), readiness_paths=r["w"])
        assert out["refused"] and out["failing"] == ["dataset_manifest"] and calls == [], \
            "one missing approval is enough to keep train_fn from ever running"
        _approve_manifest(r)
        paths = _paths(r)
        out = TE.guarded_training(train_fn, paths=paths, readiness_paths=r["w"])
        assert out["trained"] is True and len(calls) == 1
        prov = calls[0]
        assert prov["manifest_sha256"] == _sha_file(r["man_path"])
        assert prov["requirements_sha256"] == _sha_file(r["pol_path"])
        assert prov["contract_sha256"] == CONTRACT["_sha256"]
        assert prov["feature_contract"] == "stroke_temporal_features/1"
        assert prov["class_mapping_sha256"] == _sha_bytes(json.dumps(NINE).encode())
        assert prov["training_config_sha256"] == _sha_file(paths["training_config"])
        assert prov["acceptance_criteria_sha256"] == _sha_file(r["w"]["acceptance_criteria"])
        assert prov["heldout_freeze_entry_sha256"], "the freeze record is part of provenance"


# ==================================================================== F: the repository today
def test_18_the_requirements_policy_is_proposed_and_not_in_force():
    with open(TG.PATHS["requirements"], encoding="utf-8") as fh:
        pol = json.load(fh)
    assert pol["status"] == "PROPOSED_NOT_APPROVED"
    for part in ("TRAIN", "DEV", "HELDOUT"):
        assert list(pol["class_minimums"][part]) == NINE, part
        serves = {pol["class_minimums"][part][s] for s in ("high_serve", "flick_serve",
                                                           "low_serve")}
        assert serves == {pol["class_minimums"][part]["smash"]}, "serves are never relaxed"
    policy, st, _ = TG.approved_requirements(TG.PATHS, GV.Governance())
    assert policy is None and st["status"] == "NOT_APPROVED"
    rep = TG.evaluate()
    assert rep["verdict"] == "BLOCKED" and rep["creates_weights"] is False
    for name in ("label_quality", "class_coverage"):
        assert _c(rep, name)["reason"] == "NO_APPROVED_REQUIREMENTS"


def test_19_no_real_record_exists_and_the_cli_refuses_without_confirmation():
    import stroke_annotation_governance as SAG
    records = (GV.LEDGER_PATH, AC.APPROVALS_PATH, RR.LEDGER_PATH,
               TG.PATHS["requirements_approvals"], TG.PATHS["dataset_approvals"],
               TG.PATHS["dataset_manifest"], HF.PATHS["heldout_freeze"], SAG.EVALUATION_AUTH,
               AS.REAL_STORE_PATH)
    for p in records:
        assert not os.path.exists(p), os.path.basename(p)
    registry_sha = _sha_file(GV.REGISTRY_PATH)
    s = GV.Governance().status()
    assert s["status"] == "BLOCKED" and set(s["holders"].values()) == {0}
    # the CLI must not shadow the existing top-level `stroke_governance` package (scripts/ sits
    # ahead of the repository root on sys.path in the test runners)
    import importlib
    assert hasattr(importlib.import_module("stroke_governance"), "__path__")
    cli = [sys.executable, "-X", "utf8",
           os.path.join(ROOT, "scripts", "stroke_annotation_governance.py")]
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    r = subprocess.run(cli + ["status"], capture_output=True, text=True, cwd=ROOT, env=env)
    assert r.returncode == 1 and json.loads(r.stdout)["status"] == "BLOCKED"
    assert "@" not in r.stdout and ROOT not in r.stdout
    for argv in (["grant", "--reviewer", "x", "--permission", GV.PASS_1,
                  "--authorised-by", GV.OWNER, "--reference", "r"],
                 ["approve-contract", "--approver", "x", "--reference", "r"],
                 ["approve-requirements", "--approver", "x", "--reference", "r"],
                 ["rights-decision", "--sha256", "0" * 64, "--decision", "RIGHTS_CLEARED",
                  "--reviewer", "x", "--evidence", "e"],
                 ["freeze-heldout", "--approver", "x", "--reference", "r"],
                 ["authorise-evaluation", "--approver", "x", "--reference", "r"],
                 ["invalidate-rights-decision", "--entry", "0" * 64, "--actor", GV.OWNER,
                  "--reason", "r", "--evidence", "e"]):
        r = subprocess.run(cli + argv, capture_output=True, text=True, cwd=ROOT, env=env)
        assert r.returncode == 2 and "refused" in r.stdout, argv[0]
    for p in records:
        assert not os.path.exists(p), os.path.basename(p)
    assert _sha_file(GV.REGISTRY_PATH) == registry_sha


def test_20_protected_state_is_unchanged_and_the_live_config_is_not_repointed():
    import yaml
    from src.external_validation import common as K
    from src.external_validation import manifest as MF
    from src.stroke_multimodal import fingerprint as FP
    from src.stroke_temporal import runtime_config as RC
    with open(K.MANIFEST, encoding="utf-8") as fh:
        manifest = json.load(fh)
    assert manifest["pipeline_fingerprint"] == FP.compute()["fingerprint"]
    MF.verify(manifest)
    assert _sha_file(os.path.join(ROOT, "src", "stroke", "stroke_inference.py")).startswith(
        "2ae233b7"), "the security proposal stays unapplied"
    prop = os.path.join(ROOT, "outputs", "stroke_classification", "proposals")
    with open(os.path.join(prop, "training_config_proposal_meta.json"), encoding="utf-8") as fh:
        meta = json.load(fh)
    live = os.path.join(ROOT, "config", "stroke_training.production.yaml")
    assert meta["applied"] is False and _sha_file(live) == meta["current_sha256"]
    assert _sha_file(os.path.join(prop, "stroke_training.production.current.yaml")) == \
        meta["current_sha256"], "the rollback copy is byte-identical"
    assert _sha_file(os.path.join(prop, "stroke_training.production.proposed.yaml")) == \
        meta["proposed_sha256"]
    with open(live, encoding="utf-8") as fh:
        cfg = yaml.safe_load(fh)
    assert cfg["data"]["split_manifest"] == "data/stroke_production/manifests/split_assignment.json"
    assert RC.load(RC.DEFAULT_PATH).enabled is False


# ==================================================================== G: owner decisions 2026-10-12
def test_21_review_terms_map_onto_the_three_canonical_states_and_none_is_added():
    assert AC.REVIEW_STATES == ("UNCERTAIN", "NOT_A_STROKE", "INSUFFICIENT_EVIDENCE")
    assert [x["state"] for x in CONTRACT["review_states"]] == list(AC.REVIEW_STATES)
    assert set(CONTRACT["brief_term_mapping"]) - {"note"} == set(AC.BRIEF_TERM_MAPPING)
    for term, between, want in (("UNKNOWN", [], ("UNCERTAIN", [])),
                                ("UNLABELABLE", [], ("INSUFFICIENT_EVIDENCE", [])),
                                ("REVIEW_REQUIRED", ["clear", "lift"],
                                 ("UNCERTAIN", ["clear", "lift"])),
                                ("AMBIGUOUS", ["smash", "drop"], ("UNCERTAIN", ["smash", "drop"]))):
        got = AC.map_review_term({"class_id": None, "class_name": None, "review_state": term,
                                  "between": between})
        assert (got["review_state"], got["between"]) == want and got["mapped_from"] == term
    with tempfile.TemporaryDirectory() as d:
        w = FX.world(d)
        st = _store(w, d)
        e = st.append(_rec(state="AMBIGUOUS", between=["smash", "drop"], p=1, who="ann1"))
        assert e["record"]["label"]["review_state"] == "UNCERTAIN"
        assert e["record"]["label"]["mapped_from"] == "AMBIGUOUS", "the annotator's term is kept"
        st.append(_rec(state="UNCERTAIN", between=["drop", "smash"], p=2, who="ann2"))
        assert st.agreement()[AS.event_key(e["record"]["event"])] == "AGREED", \
            "terms are compared after mapping"
        _raises(lambda: st.append(_rec(state="UNKNOWN", between=["smash", "drop"], frame=200)),
                ValueError, "AMBIGUOUS")
        _raises(lambda: st.append(_rec(state="AMBIGUOUS", between=["smash"], frame=200)),
                ValueError, "2+")
    raw = _rec(state="AMBIGUOUS", between=["smash", "drop"])
    assert "REVIEW_STATE" in AC.validate_label(raw, CONTRACT), "an alias is never a stored state"
    forged = _rec(state="INSUFFICIENT_EVIDENCE")
    forged["label"]["mapped_from"] = "AMBIGUOUS"
    assert "MAPPED_FROM_INCONSISTENT_WITH_THE_MAPPING" in AC.validate_label(forged, CONTRACT)


def test_22_passes_are_blind_and_no_single_pass_is_ever_final():
    from src.stroke_temporal import dataset as DS
    with tempfile.TemporaryDirectory() as d:
        w = FX.world(d)
        st = _store(w, d)
        unattested = _rec("smash")
        del unattested["blinding"]
        _raises(lambda: st.append(unattested), ValueError, "BLINDING_NOT_ATTESTED")
        for p_, who, blind, why in (
                (1, "ann1", {"model_output_shown": True, "other_pass_shown": False},
                 "MODEL_OUTPUT_WAS_SHOWN"),
                (2, "ann2", {"model_output_shown": False, "other_pass_shown": True},
                 "OTHER_PASS_WAS_SHOWN"),
                ("ADJUDICATION", "adj1", {"model_output_shown": True, "other_pass_shown": True},
                 "MODEL_OUTPUT_WAS_SHOWN")):
            rec = _rec("smash", p=p_, who=who, blinding=blind)
            rec["adjudication_reason"] = "x"
            _raises(lambda: st.append(rec), ValueError, why)
        assert st.entries() == [], "no unblinded record reached the store"
        e1 = st.append(_rec("smash", p=1, who="ann1"))
        key = AS.event_key(e1["record"]["event"])
        assert st.resolved() == {} and st.export()["rows"] == [] and \
            st.export_guide_schema() == [], "one pass is never final"
        st.append(_rec("clear", p=2, who="ann2"))
        assert st.resolved() == {} and st.adjudication_queue() == [key], \
            "a disagreement is not final either; it goes to adjudication"
        st.append(_adj("smash"))
        assert st.resolved()[key]["via"] == "ADJUDICATED"
        assert st.export_guide_schema()[0]["resolved_via"] == "ADJUDICATED"
    row = {"sample_id": "s1", "video_id": "v", "video_sha256": "a" * 64, "match_id": "m",
           "player_id": "p", "contact_frame": 500, "window_start": 485, "window_end": 515,
           "fps": 30.0, "label": "smash", "annotation_status": "APPROVED",
           "rights_status": "VERIFIED", "taxonomy_version": "production_9_class_v1",
           "reviewer_id": "r", "feature_quality": 0.9}
    assert any("single pass is not final" in r for r in DS.check_sample(row)), \
        "an APPROVED single-pass row must not be eligible"
    assert DS.check_sample(dict(row, resolved_via="AGREED", annotator=["a", "b"])) == []
    assert DS.check_sample(dict(row, resolved_via="AGREED", annotator=["a", "a"]))
    assert DS.check_sample(dict(row, resolved_via="ADJUDICATED", annotator=["a", "b"],
                                adjudicator="a"))
    from streamlit_app.services import manual_stroke_annotation_service as M
    assert "SINGLE_PASS_IS_NOT_FINAL" in M.SINGLE_PASS_REFUSAL
    app = open(os.path.join(ROOT, "streamlit_app", "manual_stroke_annotation_app.py"),
               encoding="utf-8").read()
    assert not any(t in app for t in ("StrokeInference", "predict(", "import torch")), \
        "the annotation app must never show model output"
    assert CONTRACT["workflow"]["blinding"] and CONTRACT["workflow"]["finality"]
    guide = open(os.path.join(ROOT, "docs", "STROKE_ANNOTATION_GUIDE.md"),
                 encoding="utf-8").read()
    assert "AI-assisted suggestions may be shown" not in guide
    assert "No AI-generated suggestion is ever shown" in guide and \
        "A single pass is never final" in guide


def test_23_one_canonical_class_to_id_mapping_in_the_contract_the_guide_and_the_code():
    canon = AC.canonical_class_ids()
    assert canon == dict(enumerate(LB.classes())) and len(canon) == 9
    assert {c["id"]: c["name"] for c in CONTRACT["classes"]} == canon
    assert LB.label_to_index() == {v: k for k, v in canon.items()}
    with open(AC.PRODUCTION_PATH, encoding="utf-8") as fh:
        display = {c["id"]: c["display"] for c in json.load(fh)["classes"]}
    guide = open(os.path.join(ROOT, "docs", "STROKE_ANNOTATION_GUIDE.md"),
                 encoding="utf-8").read()
    rows = re.findall(r"^\| (\d) \| \*\*([^*]+)\*\* \| (\d) \|", guide, re.M)
    assert [(int(i), name) for i, name, _ in rows] == sorted(display.items()), rows
    assert [int(k) for _, _, k in rows] == list(range(1, 10)), "app keys are keys, not ids"
    shifted = json.loads(json.dumps(CONTRACT))
    for c in shifted["classes"]:
        c["id"] += 1
    assert AC.validate(shifted), "a 1-based contract must be refused"
    # nothing existing was renumbered: protected taxonomy, label specification, served model
    with open(os.path.join(ROOT, "outputs", "contact_stroke", "dashboard_wiring",
                           "protected_governance_after.json"), encoding="utf-8") as fh:
        protected = json.load(fh)["protected_sha256"]
    for rel in ("config/stroke_taxonomy.production.json", "STROKE_LABEL_SPECIFICATION.json"):
        assert _sha_file(os.path.join(ROOT, rel)) == protected[rel], rel
    assert _sha_file(os.path.join(ROOT, "outputs", "stroke_models", "BFMD_offline_tcn.pt")) \
        .startswith("cb4b12b225660c1c")


def test_24_agreement_is_calculated_exactly_as_the_policy_records_it():
    with open(TG.PATHS["requirements"], encoding="utf-8") as fh:
        ag = json.load(fh)["agreement"]
    for k in ("method", "statistic", "unit_of_comparison", "match_rule", "uncertain_labels",
              "denominator", "formula"):
        assert ag.get(k), k
    assert ag["method"] in TG.SUPPORTED_AGREEMENT_METHODS
    assert (ag["partition"], ag["minimum_pass_agreement"]) == ("DEV", 0.80)
    with tempfile.TemporaryDirectory() as d:
        w = FX.world(d)
        st = _store(w, d)
        cases = {  # frame: (pass 1, pass 2, expected) - the policy's uncertain-label rules
            100: (dict(cls="smash"), dict(state="UNCERTAIN", between=["smash", "drop"]),
                  "DISAGREED"),
            140: (dict(state="INSUFFICIENT_EVIDENCE"), dict(state="INSUFFICIENT_EVIDENCE"),
                  "AGREED"),
            180: (dict(state="UNCERTAIN", between=["smash", "drop"]),
                  dict(state="UNCERTAIN", between=["smash", "clear"]), "DISAGREED"),
            220: (dict(state="NOT_A_STROKE"), dict(state="NOT_A_STROKE"), "AGREED"),
            260: (dict(state="AMBIGUOUS", between=["drop", "smash"]),
                  dict(state="UNCERTAIN", between=["smash", "drop"]), "AGREED")}
        for f, (a, b, _) in cases.items():
            st.append(FX.record(a.pop("cls", None), p=1, who="ann1", frame=f, contract=CONTRACT,
                                **a))
            st.append(FX.record(b.pop("cls", None), p=2, who="ann2", frame=f, contract=CONTRACT,
                                **b))
        e = st.append(_rec("smash", p=1, who="ann1", frame=300))
        st.append(_rec("drop", p=2, who="ann2", frame=300))
        corr = _rec("drop", p=1, who="ann1", frame=300)
        corr["supersedes"] = e["entry_sha256"]
        st.append(corr)
        st.append(_rec("lift", p=1, who="ann1", frame=340))
        agree = st.agreement()
        for f, (_, _, want) in cases.items():
            assert agree[AS.event_key({"video_sha256": FX.sha(0), "contact_frame": f})] == want, f
        assert agree[AS.event_key({"video_sha256": FX.sha(0), "contact_frame": 300})] == \
            "AGREED", "the latest non-superseded pass is compared"
        assert agree[AS.event_key({"video_sha256": FX.sha(0), "contact_frame": 340})] == \
            "INCOMPLETE", "an event missing a pass is outside the rate"
    with tempfile.TemporaryDirectory() as d:
        r = _ready(d)
        _approve_manifest(r)
        r["pol"]["agreement"]["method"] = "cohen_kappa/1"
        _approve_policy(r)
        q = _c(_gate(r), "label_quality")
        assert q["status"] == "FAIL" and q["reason"] == \
            "AGREEMENT_METHOD_NOT_IMPLEMENTED:cohen_kappa/1", \
            "a policy may not name a calculation the gate does not perform"


def test_25_criteria_and_minimums_are_frozen_before_any_heldout_label():
    assert HF.criteria_unset() == ["per_class_recall.floor", "abstention_rate.ceiling"], \
        "the real criteria keep the owner's two choices open"
    assert _c(TG.evaluate(), "heldout_freeze")["reason"] == "NO_HELDOUT_FREEZE_APPROVAL"
    with tempfile.TemporaryDirectory() as d:
        w = FX.world(d)
        gov = _gov(w)
        _raises(lambda: HF.freeze(approver="own1", reference=FX.REF, paths=w, gov=gov),
                ValueError, "must be APPROVED")
        r = {"w": w, "gov": gov, "pol": FX.requirements_policy(), "pol_path": w["requirements"]}
        _approve_policy(r)
        open_criteria = dict(w, acceptance_criteria=HF.PATHS["acceptance_criteria"])
        _raises(lambda: HF.freeze(approver="own1", reference=FX.REF, paths=open_criteria,
                                  gov=gov), ValueError, "only the owner can set")
        _raises(lambda: HF.freeze(approver="ann1", reference=FX.REF, paths=w, gov=gov),
                ValueError, "lacks")
        assert HF.status(w, gov)["status"] == "NOT_APPROVED"
        cand = FX.candidate(2, CONTRACT, contact_frames=[300])          # HELDOUT
        guarded = AS.Store(os.path.join(d, "guarded.jsonl"), sandbox=True,
                           heldout_videos={FX.sha(2)}, freeze_paths=w, **_args(w))
        _raises(lambda: guarded.append(_rec("drop", vid=2, frame=300)), ValueError,
                "not been frozen")
        guarded.append(_rec("drop", vid=0, frame=300))                  # TRAIN: no freeze needed
        early = _store(w, d, "early.jsonl")                             # a store not told
        early.append(_rec("drop", p=1, who="ann1", vid=2, frame=300))
        time.sleep(0.05)
        f = HF.freeze(approver="own1", reference=FX.REF, paths=w, gov=gov)
        st = HF.status(w, gov)
        assert st["status"] == "APPROVED" and st["approved_at"] == f["approved_at"]
        guarded.append(_rec("drop", p=1, who="ann1", vid=2, frame=300))
        assert not HF.labels_before_freeze(guarded, [cand], st["approved_at"])
        early.append(_rec("drop", p=2, who="ann2", vid=2, frame=300))
        assert HF.labels_before_freeze(early, [cand], st["approved_at"])
        row = AR.video_readiness(cand, early, DR.load_context(w))
        assert _check(row, "heldout_freeze")["reason"] == "HELDOUT_LABELLED_BEFORE_FREEZE"
        assert row["verdict"] == "FAIL"
        with open(w["acceptance_criteria"], encoding="utf-8") as fh:
            crit = json.load(fh)
        moved = json.loads(json.dumps(crit))
        moved["criteria"]["abstention_rate"]["ceiling"] = 0.5
        FX.write(d, "criteria.json", moved)
        assert HF.status(w, gov)["status"] == "STALE", "a frozen value moved"
        FX.write(d, "criteria.json", crit)
        assert HF.status(w, gov)["status"] == "APPROVED"
        gov.revoke("own1", GV.REQUIREMENTS_APPROVE, authorised_by=GV.OWNER, reference=FX.REF)
        st = HF.status(w, gov)
        assert st["status"] == "APPROVED" and st["approver_authorised_now"] is False, \
            "revoking the approver does not reopen a freeze"


def test_26_rights_decisions_stay_auditable_and_reconsideration_is_explicit():
    with tempfile.TemporaryDirectory() as d:
        w = FX.world(d)
        gov = _gov(w)
        rr = RR.RightsReviews(w["rights_reviews"], w["reviewers"], w["ledger"])
        cand = FX.candidate(0, CONTRACT)
        first = rr.history(FX.sha(0))[-1]
        gov.revoke("rev1", GV.RIGHTS_REVIEW, authorised_by=GV.OWNER, reference=FX.REF)
        cur = rr.current(FX.sha(0), RR.declaration_sha(FX.rights_decl(FX.sha(0))))
        assert (cur["state"], cur["decision"]) == ("DECIDED", "RIGHTS_CLEARED")
        assert cur["reviewer_authorised_now"] is False and cur["reviewer_status_now"] == "REVOKED"
        row = _row(w, cand)
        assert _check(row, "rights_review")["status"] == "PASS"
        assert row["rights_reviewer_authorised_now"] is False, "the revocation is visible"
        _raises(lambda: rr.record(content_sha256=FX.sha(1), decision="REJECTED", reviewer="rev1",
                                  evidence_reference=FX.REF), ValueError, "REVOKED")
        gov.grant("own2", GV.RIGHTS_REVIEW, authorised_by=GV.OWNER, reference=FX.REF)
        good = {"decision_entry_sha256": first["entry_sha256"], "actor": "own2",
                "reason": "the club withdrew the recording licence",
                "evidence_reference": "letter of 2026-10-12"}
        for over, why in (({"decision_entry_sha256": "0" * 64}, "no rights decision"),
                          ({"reason": ""}, "reason"), ({"evidence_reference": " "}, "reason"),
                          ({"actor": "ann1"}, "lacks"), ({"actor": "rev1"}, "REVOKED"),
                          ({"actor": "project owner"}, "imitates")):
            _raises(lambda: rr.invalidate(**{**good, **over}), ValueError, why)
        rr.invalidate(**good)
        assert _check(_row(w, cand), "rights_review") == {
            "check": "rights_review", "status": "BLOCKED",
            "reason": "DECISION_INVALIDATED_PENDING_RECONSIDERATION"}
        _raises(lambda: rr.invalidate(**good), ValueError, "already invalidated")
        assert [e.get("action") for e in rr.history(FX.sha(0))] == ["DECIDE", "INVALIDATE"], \
            "nothing is erased"
        rr.record(content_sha256=FX.sha(0), decision="RIGHTS_CLEARED", reviewer="own2",
                  evidence_reference="the renewed licence", permitted_uses=FX.ALL_USES,
                  declaration_sha256=RR.declaration_sha(FX.rights_decl(FX.sha(0))))
        assert _check(_row(w, cand), "rights_review")["status"] == "PASS"
        blk = rr.record(content_sha256=FX.sha(1), decision="LICENSE_BLOCKED", reviewer="own2",
                        evidence_reference="broadcaster's terms")
        _raises(lambda: rr.record(content_sha256=FX.sha(1), decision="RIGHTS_CLEARED",
                                  reviewer="own2", evidence_reference="x",
                                  permitted_uses=FX.ALL_USES, declaration_sha256="ab" * 32),
                ValueError, "LICENSE_BLOCKED")
        rr.log.append({"review_version": RR.VERSION, "action": RR.DECIDE,
                       "content_sha256": FX.sha(1), "decision": "RIGHTS_CLEARED",
                       "permitted_uses": list(FX.ALL_USES), "reviewer": "own2",
                       "declaration_sha256": RR.declaration_sha(FX.rights_decl(FX.sha(1))),
                       "evidence_reference": "appended around record()", "decided_at": GV.now()})
        cur = rr.current(FX.sha(1), RR.declaration_sha(FX.rights_decl(FX.sha(1))))
        assert cur["decision"] == "LICENSE_BLOCKED" and \
            cur["reason"] == "LICENCE_BLOCK_STANDS_AGAINST_A_LATER_DECISION"
        assert _check(_row(w, FX.candidate(1, CONTRACT)), "rights_review")["reason"] == \
            "RIGHTS_REVIEW:LICENSE_BLOCKED"
        _raises(lambda: rr.invalidate(decision_entry_sha256=blk["entry_sha256"], actor="own2",
                                      reason="r", evidence_reference="e"),
                ValueError, "only by PROJECT_OWNER")
        rr.invalidate(decision_entry_sha256=blk["entry_sha256"], actor=GV.OWNER,
                      reason="a licence for this broadcast was obtained",
                      evidence_reference="licence agreement of 2026-10-12")
        assert rr.current(FX.sha(1), None)["state"] == "INVALIDATED"
    # a documentary LICENSE_BLOCKED finding: the command line refuses before anything is written
    blocked = next(s_ for s_, v in DR.load_context()["findings"].items()
                   if s_.startswith("c3b748e38dc3") and v == "LICENSE_BLOCKED")
    out = subprocess.run([sys.executable, "-X", "utf8",
                          os.path.join(ROOT, "scripts", "stroke_annotation_governance.py"),
                          "rights-decision", "--sha256", blocked, "--decision", "RIGHTS_CLEARED",
                          "--reviewer", "nobody", "--evidence", "e", "--uses", "training",
                          "--declaration-sha256", "ab" * 32, "--confirm"],
                         capture_output=True, text=True, cwd=ROOT,
                         env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    assert out.returncode == 2 and "no review decision can clear them" in out.stdout
    assert not os.path.exists(RR.LEDGER_PATH)


def test_27_project_owner_is_reserved_and_no_permission_can_be_escalated():
    for variant in ("PROJECT_OWNER", "project_owner", "Project Owner", "PROJECT-OWNER",
                    "\uff30\uff32\uff2f\uff2a\uff25\uff23\uff34\uff3f"
                    "\uff2f\uff37\uff2e\uff25\uff32"):
        assert GV.is_reserved_identity(variant), variant
    assert not GV.is_reserved_identity("own1") and not GV.is_reserved_identity("")
    with tempfile.TemporaryDirectory() as d:
        reg = FX.registry_doc()
        reg["reviewers"].append(FX._person("Project Owner", role="APPROVING_AUTHORITY"))
        w = FX.world(d, grants=False, registry=reg)
        gov = _gov(w)
        assert gov.registry_problems() == ["RESERVED_SYSTEM_IDENTITY_IN_REGISTRY:Project Owner"]
        st = gov.status()
        assert st["status"] == "BLOCKED" and "REVIEWER_REGISTRY_UNSOUND" in st["blockers"]
        assert gov.effective("Project Owner", GV.CONTRACT_APPROVE) == (
            False, "RESERVED_SYSTEM_IDENTITY")
        for act in (lambda: gov.grant("ann1", GV.PASS_1, authorised_by=GV.OWNER,
                                      reference=FX.REF),
                    lambda: AC.approve(CONTRACT, approver="own1", reference=FX.REF, **_args(w)),
                    lambda: RR.RightsReviews(w["rights_reviews"], w["reviewers"], w["ledger"])
                    .record(content_sha256=FX.sha(0), decision="REJECTED", reviewer="rev1",
                            evidence_reference=FX.REF)):
            _raises(act, ValueError, "registry must be corrected")
        assert not os.path.exists(w["ledger"]) and not os.path.exists(w["contract_approvals"])
        from streamlit_app.services import manual_stroke_annotation_service as M
        saved = M.REVIEWER_REGISTRY
        M.REVIEWER_REGISTRY = w["reviewers"]
        try:
            ids = [r["reviewer_id"] for r in M.active_reviewers()]
        finally:
            M.REVIEWER_REGISTRY = saved
        assert "Project Owner" not in ids and "ann1" in ids
    with tempfile.TemporaryDirectory() as d:
        w = FX.world(d)
        gov = _gov(w)
        n0 = len(gov.ledger.entries())
        _raises(lambda: gov.grant(GV.OWNER, GV.CONTRACT_APPROVE, authorised_by=GV.OWNER,
                                  reference=FX.REF), ValueError, "reserved system identity")
        _raises(lambda: gov.revoke(GV.OWNER, GV.CONTRACT_APPROVE, authorised_by=GV.OWNER,
                                   reference=FX.REF), ValueError, "reserved system identity")
        for imitation in ("project_owner", "PROJECT OWNER"):
            _raises(lambda: gov.grant("ann2", GV.PASS_1, authorised_by=imitation,
                                      reference=FX.REF), ValueError, "imitates")
        _raises(lambda: AC.approve(CONTRACT, approver=GV.OWNER, reference=FX.REF, **_args(w)),
                ValueError, "RESERVED_SYSTEM_IDENTITY")
        _raises(lambda: gov.grant("own2", GV.CONTRACT_APPROVE, authorised_by="own1",
                                  reference=FX.REF), ValueError, "only by PROJECT_OWNER")
        _raises(lambda: gov.grant("own1", GV.PASS_1, authorised_by="own1", reference=FX.REF),
                ValueError, "self-authorisation")
        _raises(lambda: gov.revoke("rev1", GV.RIGHTS_REVIEW, authorised_by="own1",
                                   reference=FX.REF), ValueError, "only by PROJECT_OWNER")
        _raises(lambda: gov.revoke("ann2", GV.PASS_2, authorised_by="ann1", reference=FX.REF),
                ValueError, "effective contract approver")
        assert len(gov.ledger.entries()) == n0, "every refused change wrote nothing"

        def forged(rid, perm, by, ref=FX.REF, start=FX.ISO):
            return gov.ledger.append({"ledger_version": GV.VERSION, "action": "GRANT",
                                      "reviewer_id": rid, "permission": perm,
                                      "authorised_by": by, "authorisation_reference": ref,
                                      "effective_from": start})
        forged("own2", GV.CONTRACT_APPROVE, "own1")
        forged("ann2", GV.ADJUDICATE, "ann1")
        forged("ann1", GV.ADJUDICATE, "ann1")
        forged("ann2", GV.ADJUDICATE, GV.OWNER, ref="")
        forged("own2", GV.REQUIREMENTS_APPROVE, "project_owner")
        assert gov.ledger.verify() == [], "the forgeries chain correctly; only the rules stop them"
        for rid, perm in (("own2", GV.CONTRACT_APPROVE), ("own2", GV.REQUIREMENTS_APPROVE),
                          ("ann2", GV.ADJUDICATE), ("ann1", GV.ADJUDICATE)):
            assert gov.effective(rid, perm)[0] is False, (rid, perm)
        st = gov.status()
        assert {g["why"] for g in st["unauthorised_ledger_grants"]} == {
            "OWNER_ONLY_PERMISSION_GRANTED_BY_own1",
            "GRANTOR_WAS_NOT_AN_EFFECTIVE_CONTRACT_APPROVER", "SELF_GRANTED",
            "NO_AUTHORISATION_REFERENCE", "IMITATES_THE_RESERVED_OWNER_IDENTITY"}
        assert "LEDGER_HOLDS_UNAUTHORISED_GRANTS" in st["blockers"]
        gov.grant("ann2", GV.ADJUDICATE, authorised_by="own1", reference=FX.REF)
        assert gov.effective("ann2", GV.ADJUDICATE) == (True, "GRANTED"), \
            "a labelling grant by an effective approver counts"
        gov.grant("own2", GV.CONTRACT_APPROVE, authorised_by=GV.OWNER, reference=FX.REF)
        forged("own2", GV.PASS_1, "own1", start=GV.now())
        forged("own1", GV.PASS_1, "own2", start=GV.now())
        assert gov.effective("own1", GV.CONTRACT_APPROVE) == (
            False, "SEPARATION_OF_DUTIES_HOLDS_LABELLING_PERMISSION"), \
            "mutual grants between two approvers terminate, and separation still holds"


def test_28_audit_heads_are_anchored_outside_the_working_copy_and_a_rewrite_shows():
    real_dir = AA.default_dir()
    existed = os.path.exists(real_dir)
    with tempfile.TemporaryDirectory() as d, tempfile.TemporaryDirectory() as anchors:
        path = os.path.join(d, "audit.jsonl")
        key = AA.log_key(path)
        log = GV.ChainedLog(path, anchor_dir=anchors)
        for i in range(3):
            log.append({"n": i})
            assert log.last_anchor["status"] == "ANCHORED"
        rep_ = AA.verify([path], anchors)
        assert rep_["status"] == "OK" and rep_["logs"][key]["state"] == "CONSISTENT"
        unanchored = GV.ChainedLog(path)
        unanchored.append({"n": 3})
        assert unanchored.last_anchor["status"] == "NOT_COVERED"
        rep_ = AA.verify([path], anchors)
        assert rep_["status"] == "WARN" and rep_["logs"][key]["state"] == "EXTENDED"
        rows = [json.loads(line) for line in open(path, encoding="utf-8")]
        rows[1]["n"] = 99
        prev = None
        for r in rows:
            r["prev_entry_sha256"] = prev
            r["entry_sha256"] = GV.entry_sha(r)
            prev = r["entry_sha256"]
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write("".join(json.dumps(r, sort_keys=True) + "\n" for r in rows))
        assert GV.ChainedLog(path).verify() == [], "the rewrite is internally consistent"
        rep_ = AA.verify([path], anchors)
        assert rep_["status"] == "FAIL" and rep_["logs"][key]["state"] == "REWRITTEN", \
            "the anchor catches what the chain alone cannot"
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write("".join(json.dumps(r, sort_keys=True) + "\n" for r in rows[:1]))
        assert AA.verify([path], anchors)["logs"][key]["state"] == "REWRITTEN"
        os.remove(path)
        assert AA.verify([path], anchors)["logs"][key]["state"] == "MISSING"
        _tamper(AA.journal_path(anchors), 0, lambda e: e.update(entries=999))
        rep_ = AA.verify([path], anchors)
        assert rep_["status"] == "FAIL" and rep_["journal_chain"] == "BROKEN"
        assert AA.resolve_dir(os.path.join(ROOT, "outputs", "anchors")) == (
            None, "ANCHOR_FOLDER_INSIDE_THE_WORKING_COPY")
        assert AA.anchor(os.path.join(d, "x.jsonl"), 1, "ab")["status"] == "NOT_COVERED"
        assert AA.log_key(os.path.join(ROOT, "config", "x.jsonl")) == "config/x.jsonl"
        w = FX.world(tempfile.mkdtemp(dir=d))
        sandbox = _store(w, d)
        sandbox.append(_rec("smash"))
        assert sandbox.last_anchor["status"] == "NOT_COVERED"
        with tempfile.TemporaryDirectory() as more:
            anchored = AS.Store(os.path.join(d, "anchored.jsonl"), sandbox=True,
                                anchor_dir=more, **_args(w))
            anchored.append(_rec("smash"))
            assert anchored.last_anchor["status"] == "ANCHORED"
            assert AA.verify([anchored.path], more)["status"] == "OK"
    assert os.path.exists(real_dir) == existed, "a test wrote to the real anchor folder"
    report = json.dumps(AA.verify([], None))
    for leak in (os.path.expanduser("~"), os.path.basename(os.path.expanduser("~")),
                 os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")):
        assert json.dumps(leak)[1:-1] not in report, "the anchor folder's local path leaked"


# ==================================================================== runner
def _all():
    return sorted((k, v) for k, v in globals().items()
                  if k.startswith("test_") and callable(v))


if __name__ == "__main__":
    for name, fn in _all():
        try:
            fn()
            _PASSED.append(name)
            print(f"  PASS {name}")
        except Exception as exc:                                          # noqa: BLE001
            _FAILED.append(name)
            print(f"  FAIL {name}: {type(exc).__name__}: {exc}")
    print(f"\n{len(_PASSED)} passed, {len(_FAILED)} failed")
    raise SystemExit(1 if _FAILED else 0)
