"""
Tests for the authoritative evaluation registration (src/stroke_temporal/evaluation_registration.py).

    .venv313\\Scripts\\python.exe -X utf8 tests/test_evaluation_registration.py

Every world is SYNTHETIC and built in a temporary folder outside the repository with the project's
own governance APIs (registry, permission ledger, contract approval, rights review). The "video" is
random bytes: registration only ever hashes a file, it never decodes one. No project record is read
for a decision except in test 17, which reads the real records to show they register nothing. The
authentication provider is a TEST DOUBLE (HMAC keys made per run): the project has none.
"""
from __future__ import annotations

import atexit
import contextlib
import gc
import hashlib
import hmac
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
os.environ["BADMINTON_AUDIT_ANCHOR_DIR"] = tempfile.mkdtemp(prefix="evreg_anchor_guard_")
atexit.register(shutil.rmtree, os.environ["BADMINTON_AUDIT_ANCHOR_DIR"], ignore_errors=True)

from src.contact_events import data_usage as DU                            # noqa: E402
from src.stroke_temporal import annotation_contract as AC                 # noqa: E402
from src.stroke_temporal import data_readiness as DR                      # noqa: E402
from src.stroke_temporal import evaluation_registration as ER             # noqa: E402
from src.stroke_temporal import governance as GV                          # noqa: E402
from src.stroke_temporal import rights_review as RR                       # noqa: E402

_PASSED, _FAILED = [], []
ISO = "2026-10-01T00:00:00+00:00"
REF = "synthetic test authorisation (tests/test_evaluation_registration.py)"
PROTO = hashlib.sha256(b"synthetic frozen protocol").hexdigest()
PURPOSE = "court_side_attribution_validation"
EVAL_USES = ("storage", "annotation", "evaluation")
PEOPLE = (("rev1", "BADMINTON_DOMAIN_REVIEWER"), ("ann1", "BADMINTON_DOMAIN_REVIEWER"),
          ("ann2", "BADMINTON_DOMAIN_REVIEWER"), ("ann3", "BADMINTON_DOMAIN_REVIEWER"),
          ("adj1", "BADMINTON_DOMAIN_REVIEWER"), ("reg1", "BADMINTON_DOMAIN_REVIEWER"),
          ("dup1", "BADMINTON_DOMAIN_REVIEWER"), ("own1", "APPROVING_AUTHORITY"),
          ("appr1", "APPROVING_AUTHORITY"), ("appr2", "APPROVING_AUTHORITY"))
GRANTS = (("ann1", GV.PASS_1), ("ann2", GV.PASS_2), ("ann3", GV.PASS_1),
          ("adj1", GV.ADJUDICATE), ("own1", GV.CONTRACT_APPROVE), ("rev1", GV.RIGHTS_REVIEW),
          ("appr1", GV.REQUIREMENTS_APPROVE))


# ==================================================================== fixtures
@contextlib.contextmanager
def tmpdir():
    d = tempfile.mkdtemp(prefix="evreg_test_")
    try:
        yield d
    finally:
        gc.collect()
        shutil.rmtree(d, ignore_errors=True)


def _write(path, doc):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, indent=1)


class World:
    """A complete synthetic governance world for one first-party video, cleared for evaluation."""

    def __init__(self, base, *, rights_decision="RIGHTS_CLEARED", uses=EVAL_USES,
                 consent_status="COMPLETE", grants=GRANTS, contract=True,
                 usage=(), video_bytes=4096):
        self.base = base
        g = os.path.join(base, "governance")
        self.paths = {
            "reviewers": os.path.join(g, "reviewers.json"),
            "ledger": os.path.join(g, "ledger.jsonl"),
            "contract_approvals": os.path.join(g, "contract_approvals.jsonl"),
            "rights_reviews": os.path.join(g, "rights_reviews.jsonl"),
            "requirements_approvals": os.path.join(g, "requirements_approvals.jsonl"),
            "rights": os.path.join(g, "rights.json"),
            "consent": os.path.join(g, "consent.json"),
            "registry": os.path.join(g, "registry.json"),
            "hash_index": os.path.join(g, "registered_video_hashes.json"),
            "requirements": os.path.join(g, "requirements.json"),
            "acceptance_criteria": os.path.join(g, "criteria.json"),
            "heldout_freeze": os.path.join(g, "heldout_freeze.jsonl"),
            "registrations": os.path.join(g, "evaluation_registrations.jsonl"),
            "usage_registry": os.path.join(g, "data_usage_registry.jsonl"),
            "freeze_manifest": os.path.join(g, "freeze_manifest.json"),
            "final_access_log": os.path.join(g, "final_access_log.jsonl"),
            "owner_candidates": None}
        self.anchor = os.path.join(base, "anchors")
        os.makedirs(base, exist_ok=True)
        self.video = os.path.join(base, "match_cam1.mp4")
        self.data = os.urandom(video_bytes)
        with open(self.video, "wb") as fh:
            fh.write(self.data)
        self.sha = hashlib.sha256(self.data).hexdigest()
        _write(self.paths["reviewers"], {"registry_version": "reviewer_registry/2", "reviewers": [
            {"reviewer_id": rid, "display_name": "Synthetic %s" % rid, "role": role,
             "status": "ACTIVE", "registered_at": ISO, "scope": []} for rid, role in PEOPLE]})
        real = json.load(open(DR.PATHS["rights"], encoding="utf-8"))
        self.decl = {"video_path": "<synthetic>", "video_sha256": self.sha,
                     "declared_by": "Synthetic Owner", "declared_at": ISO,
                     "rights_basis": "SELF_RECORDED_OWN_EQUIPMENT",
                     "rights_evidence": "synthetic test world",
                     "commercial_training_permitted": True, "deployment_permitted": False,
                     "derived_clip_redistribution_permitted": False,
                     "third_party_upload_permitted": False, "player_consent_obtained": True,
                     "player_consent_evidence": "synthetic: no person appears"}
        _write(self.paths["rights"], {
            "rights_basis_values": real["rights_basis_values"],
            "rights_basis_values_explicitly_not_accepted":
                real["rights_basis_values_explicitly_not_accepted"],
            "declarations": [self.decl]})
        self.write_consent(consent_status)
        _write(self.paths["registry"], {"videos": []})
        for key in ("requirements", "acceptance_criteria"):
            shutil.copyfile(DR.PATHS[key], self.paths[key])
        for usage_, units in usage:
            DU.append(usage_, units, "synthetic prior use", "test", path=self.paths["usage_registry"])
        self.rebuild_index()
        with open(self.paths["freeze_manifest"], "w", encoding="utf-8") as fh:
            json.dump({"protocol": {"sha256": PROTO}, "schema": "synthetic"}, fh)
        self.reseal_manifest()
        gov = GV.Governance(self.paths["reviewers"], self.paths["ledger"])
        for rid, perm in grants:
            gov.grant(rid, perm, authorised_by=GV.OWNER, reference=REF, effective_from=ISO)
        if contract:
            AC.approve(AC.load(), approver="own1", reference=REF,
                       approvals_path=self.paths["contract_approvals"],
                       registry_path=self.paths["reviewers"], ledger_path=self.paths["ledger"])
        if rights_decision:
            RR.RightsReviews(self.paths["rights_reviews"], self.paths["reviewers"],
                             self.paths["ledger"]).record(
                content_sha256=self.sha, decision=rights_decision, reviewer="rev1",
                evidence_reference=REF,
                permitted_uses=list(uses) if rights_decision == "RIGHTS_CLEARED" else [],
                declaration_sha256=RR.declaration_sha(self.decl))
        self.keys = {rid: os.urandom(16) for rid, _ in PEOPLE}

    def write_consent(self, status="COMPLETE", **extra):
        _write(self.paths["consent"], {"declarations": [{
            "session_id": "sess1", "recording_owner": "Synthetic",
            "recording_location": "synthetic hall", "recording_date": "2026-10-01",
            "participants": [{"participant": "P%d" % i, "consent_document_reference":
                              "syn-%d" % i} for i in range(1, 5)],
            "video_rights_owner": "Synthetic", "commercial_ml_training": True,
            "commercial_model_deployment": False, "temporal_annotation": True,
            "third_party_processing": False, "participant_consent": True,
            "consent_document_reference": "synthetic", "restrictions": "synthetic test data",
            "declaration_status": status, **extra}]})

    def rebuild_index(self, extra_videos=None, **override):
        """The content index the way scripts/build_registered_video_hashes.py derives it."""
        table = DU.used(self.paths["usage_registry"])
        videos = {}
        for key, uses in table.items():
            src, video, _iv = key.split("|", 2)
            sha = video if len(video) == 64 else hashlib.sha256(video.encode()).hexdigest()
            e = videos.setdefault(sha, {"sources": set(), "usages": set(),
                                        "video_key_refs": set()})
            e["sources"].add(src)
            e["usages"] |= set(uses)
            e["video_key_refs"].add(hashlib.sha256(video.encode()).hexdigest()[:12])
        doc = {"generated_at": ISO,
               "registry_entries": len(DU.entries(self.paths["usage_registry"])),
               "chain_problems": DU.verify_chain(self.paths["usage_registry"]),
               "videos": {k: {f: sorted(v) for f, v in e.items()} for k, e in videos.items()},
               "missing_files": []}
        doc["videos"].update(extra_videos or {})
        doc.update(override)
        _write(self.paths["hash_index"], doc)

    def reseal_manifest(self):
        raw = open(self.paths["freeze_manifest"], "rb").read()
        with open(self.paths["freeze_manifest"] + ".sha256", "w", encoding="utf-8") as fh:
            fh.write(hashlib.sha256(raw).hexdigest())

    # -------------------------------------------------------------- people and acts
    def verifier(self, identity, statement, attestation):
        k = self.keys.get(identity)
        if k is None:
            return False, "UNKNOWN_IDENTITY"
        want = hmac.new(k, statement.encode(), "sha256").hexdigest()
        ok = isinstance(attestation, str) and hmac.compare_digest(attestation, want)
        return (True, "OK") if ok else (False, "BAD_SIGNATURE")

    def sign(self, identity, subject, role, act):
        return hmac.new(self.keys[identity], ER.statement_sha(subject, role, identity, act)
                        .encode(), "sha256").hexdigest()

    def registrar(self, verifier=True):
        return ER.Registrar(self.paths, verifier=self.verifier if verifier else None,
                            provider_name="synthetic-hmac", anchor_dir=self.anchor)

    def request(self, **over):
        r = {"schema": ER.REQUEST_SCHEMA, "video_sha256": self.sha,
             "video_bytes": len(self.data), "source": "FIRST_PARTY_RECORDING",
             "dataset": "first_party_test", "session_id": "sess1", "match_group": "match1",
             "purpose": PURPOSE, "protocol_sha256": PROTO, "partition": "HELDOUT",
             "reviewers": {"pass_1": "ann1", "pass_2": "ann2", "adjudicator": "adj1"},
             "near_duplicate_check": {"method": "perceptual hash against the project corpus",
                                      "result": "NONE_FOUND", "checked_by": "dup1",
                                      "checked_at": ISO},
             "annotation_contract_version": AC.load()["contract_version"],
             "registrant": "reg1"}
        r.update(over)
        return r

    def approval_attestations(self, req, approver="appr1"):
        rsha = ER.request_sha(req)
        roles = {"registrant": req["registrant"], "approver": approver,
                 "near_duplicate_checker": req["near_duplicate_check"]["checked_by"],
                 **req["reviewers"]}
        return {role: self.sign(rid, rsha, role, ER.APPROVE) for role, rid in roles.items()
                if rid in self.keys}

    def register_attestations(self, req):
        return {"registrant": self.sign(req["registrant"], ER.request_sha(req), "registrant",
                                        ER.REGISTER)}

    def approve(self, req=None, approver="appr1", **kw):
        req = req or self.request()
        return self.registrar().approve(req, approver=approver,
                                        attestations=self.approval_attestations(req, approver),
                                        authorisation_reference=REF, **kw)

    def register(self, req=None, video=None):
        req = req or self.request()
        return self.registrar().register(req, attestations=self.register_attestations(req),
                                         video_path=video or self.video)


def refused(fn, *a, contains="", **kw):
    try:
        fn(*a, **kw)
    except ER.RegistrationRefused as exc:
        joined = " | ".join(exc.problems)
        assert contains in joined, (contains, exc.problems)
        return exc.problems
    raise AssertionError("not refused (expected %s)" % contains)


def problems(w, req=None, act=ER.APPROVE, approver="appr1", video=None, attest=True):
    req = req or w.request()
    att = w.approval_attestations(req, approver) if attest else {}
    return w.registrar().check(req, act=act, attestations=att, approver=approver,
                               video_path=video)["problems"]


def has(probs, prefix):
    return any(p.startswith(prefix) for p in probs)


# ==================================================================== 1. valid
def test_01_a_complete_world_registers_and_stays_registered():
    with tmpdir() as d:
        w = World(d)
        req = w.request()
        assert problems(w, video=w.video) == []
        assert not os.path.exists(w.paths["registrations"])       # checking writes nothing
        a = w.approve(req)
        assert a["action"] == ER.APPROVE and a["request_sha256"] == ER.request_sha(req)
        assert a["request"] == req and a["approver"] == "appr1"
        assert a["authenticated_by"] == "synthetic-hmac"
        ev = a["evidence"]
        assert ev["rights"]["decision"] == "RIGHTS_CLEARED" and ev["rights"]["reviewer"] == "rev1"
        assert ev["consent_declaration_sha256"] and ev["project_gate"] == DR.PASS
        assert ev["prior_use"]["content_index"] == [] and ev["prior_use"]["usage_registry"] == []
        assert ev["protocol"]["sha256"] == PROTO
        r = w.register(req)
        assert r["action"] == ER.REGISTER and r["partition"] == "HELDOUT"
        assert r["approval_entry_sha256"] == a["entry_sha256"]
        assert r["evidence"]["bytes"] == {"sha256": w.sha, "size": len(w.data)}
        st = w.registrar().status(w.sha, video_path=w.video)
        assert st["state"] == ER.STATE_REGISTERED and st["partition"] == "HELDOUT"
        assert st["bytes_rechecked"] is True and st["problems"] == []
        # registration is never eligibility
        assert st["evaluation_eligible"] is False and "ground truth" in st["eligibility_note"]
        assert w.registrar().log.verify() == []
        assert [e["action"] for e in w.registrar().entries()] == [ER.APPROVE, ER.REGISTER]
        assert os.listdir(w.anchor)                       # every append is anchored
        refused(w.register, req, contains="NO_APPROVAL_FOR_THIS_REQUEST")   # approval spent
        refused(w.approve, req, contains="ALREADY_REGISTERED")              # and no second one


# ==================================================================== 2. invalid requests
def test_02_invalid_requests_are_refused_on_their_shape():
    with tmpdir() as d:
        w = World(d)
        cases = [({"video_sha256": "abc"}, "REQUEST_INVALID:VIDEO_SHA256"),
                 ({"video_sha256": w.sha.upper()}, "REQUEST_INVALID:VIDEO_SHA256"),
                 ({"video_bytes": 0}, "REQUEST_INVALID:VIDEO_BYTES"),
                 ({"video_bytes": True}, "REQUEST_INVALID:VIDEO_BYTES"),
                 ({"purpose": "training"}, "PURPOSE_NOT_AUTHORISED"),
                 ({"partition": "TRAIN"}, "PARTITION_MUST_BE_HELDOUT"),
                 ({"partition": None}, "PARTITION_MUST_BE_HELDOUT"),
                 ({"schema": "v0"}, "REQUEST_INVALID:SCHEMA"),
                 ({"reviewers": {"pass_1": "ann1", "pass_2": "ann2"}},
                  "REQUEST_INVALID:REVIEWERS"),
                 ({"session_id": " "}, "REQUEST_INVALID:SESSION_ID"),
                 ({"near_duplicate_check": {"method": "x", "result": "NONE_FOUND",
                                            "checked_by": "dup1", "checked_at": "yesterday"}},
                  "REQUEST_INVALID:NEAR_DUPLICATE_CHECK"),
                 ({"rights_decision_ref": "a" * 64}, "REQUEST_INVALID:UNKNOWN_FIELDS"),
                 ({"partition_evidence": "owner list"}, "REQUEST_INVALID:UNKNOWN_FIELDS")]
        for over, why in cases:
            probs = problems(w, w.request(**over))
            assert has(probs, why), (over, probs)
        missing = w.request()
        del missing["registrant"]
        assert has(problems(w, missing, attest=False), "REQUEST_INVALID:MISSING:registrant")
        assert ER.request_problems([]) == ["REQUEST_INVALID:NOT_AN_OBJECT"]
        refused(w.approve, w.request(partition="DEV"), contains="PARTITION_MUST_BE_HELDOUT")
        assert not os.path.exists(w.paths["registrations"])


# ==================================================================== 3. missing evidence
def test_03_missing_evidence_blocks_registration():
    with tmpdir() as d:
        assert has(problems(World(os.path.join(d, "a"), rights_decision=None)),
                   "PROJECT_GATE:rights_review")
        w = World(os.path.join(d, "b"), uses=("storage", "annotation"))
        assert has(problems(w), "PROJECT_GATE:rights_review")
        w = World(os.path.join(d, "c"))
        _write(w.paths["consent"], {"declarations": []})
        assert has(problems(w), "PROJECT_GATE:player_consent:NO_CONSENT_DECLARATION")
        w = World(os.path.join(d, "d"), grants=tuple(g for g in GRANTS if g[1] != GV.PASS_2))
        assert has(problems(w), "PROJECT_GATE:reviewer_authorization")
        w = World(os.path.join(d, "e"), contract=False)
        assert has(problems(w), "PROJECT_GATE:annotation_contract:ANNOTATION_CONTRACT_NOT_APPROVED")
        w = World(os.path.join(d, "f"))
        nd = dict(w.request()["near_duplicate_check"], result="NOT_RUN")
        assert has(problems(w, w.request(near_duplicate_check=nd)),
                   "PROJECT_GATE:near_duplicate:NEAR_DUPLICATE_FOUND")
        # no attestation at all, and no provider at all: nobody is authenticated
        probs = problems(w, attest=False)
        assert all(has(probs, "NOT_AUTHENTICATED:%s:BAD_SIGNATURE" % r) for r in
                   ("registrant", "approver", "pass_1", "pass_2", "adjudicator",
                    "near_duplicate_checker"))
        res = w.registrar(verifier=False).check(w.request(), act=ER.APPROVE,
                                                attestations=w.approval_attestations(
                                                    w.request()), approver="appr1")
        assert has(res["problems"], "NOT_AUTHENTICATED:approver:NO_AUTHENTICATION_PROVIDER")
        # registration re-reads the file; no file, no registration
        w.approve()
        refused(w.registrar().register, w.request(),
                attestations=w.register_attestations(w.request()), video_path=None,
                contains="BYTES_NOT_CHECKED")
        refused(w.register, w.request(), os.path.join(d, "nope.mp4"),
                contains="VIDEO_FILE_MISSING")
        assert w.registrar().status(w.sha)["state"] == ER.STATE_NONE


# ==================================================================== 4. conflicting registries
def test_04_either_registry_or_any_disagreement_refuses_pending_resolution():
    with tmpdir() as d:
        # (a) the usage registry records a use the index does not know (stale index)
        w = World(os.path.join(d, "a"))
        DU.append("DEVELOPMENT", [DU.unit_key("FIRST_PARTY", w.sha)], "late entry", "test",
                  path=w.paths["usage_registry"])
        probs = problems(w)
        assert has(probs, "PRIOR_USE:USAGE_REGISTRY:DEVELOPMENT")
        assert has(probs, "REGISTRIES_DISAGREE") and has(probs, "REGISTRIES_OUT_OF_SYNC")
        # (b) the index reports a use the registry does not
        w = World(os.path.join(d, "b"))
        w.rebuild_index(extra_videos={w.sha: {"sources": ["X"], "usages": ["DETECTOR_TRAINING"],
                                              "video_key_refs": ["0" * 12]}})
        probs = problems(w)
        assert has(probs, "PRIOR_USE:CONTENT_INDEX:DETECTOR_TRAINING")
        assert has(probs, "REGISTRIES_DISAGREE") and not has(probs, "PRIOR_USE:USAGE_REGISTRY")
        # (c) both report the same use: refused for the use, no disagreement
        w = World(os.path.join(d, "c"), usage=[("CONSUMED_FINAL_TEST",
                                                [DU.unit_key("FIRST_PARTY", "SHA")])])
        DU.append("CONSUMED_FINAL_TEST", [DU.unit_key("FIRST_PARTY", w.sha)], "used", "test",
                  path=w.paths["usage_registry"])
        w.rebuild_index()
        probs = problems(w)
        assert has(probs, "PRIOR_USE:CONTENT_INDEX:CONSUMED_FINAL_TEST")
        assert has(probs, "PRIOR_USE:USAGE_REGISTRY:CONSUMED_FINAL_TEST")
        assert not has(probs, "REGISTRIES_DISAGREE") and not has(probs, "REGISTRIES_OUT_OF_SYNC")
        # (d) a match-name unit, found through the index's content join
        w = World(os.path.join(d, "d"))
        DU.append("DEVELOPMENT", [DU.unit_key("SOME_DATASET", "match_x", (0, 10))], "dev",
                  "test", path=w.paths["usage_registry"])
        w.rebuild_index(extra_videos={w.sha: {"sources": ["SOME_DATASET"],
                                              "usages": ["DEVELOPMENT"], "video_key_refs":
                                              [hashlib.sha256(b"match_x").hexdigest()[:12]]}})
        probs = problems(w)
        assert has(probs, "PRIOR_USE:USAGE_REGISTRY:DEVELOPMENT")
        assert has(probs, "PRIOR_USE:CONTENT_INDEX:DEVELOPMENT")
        assert not has(probs, "REGISTRIES_DISAGREE")
        # (e) a broken usage-registry chain, (f) an incomplete index, (g) unreadable files
        w = World(os.path.join(d, "e"), usage=[("DEVELOPMENT", ["A|b|"])])
        rows = open(w.paths["usage_registry"], encoding="utf-8").read()
        with open(w.paths["usage_registry"], "w", encoding="utf-8") as fh:
            fh.write(rows.replace('"reason": "synthetic prior use"', '"reason": "edited"'))
        assert has(problems(w), "USAGE_REGISTRY_CHAIN_BROKEN")
        w = World(os.path.join(d, "f"))
        w.rebuild_index(missing_files=[{"source": "X", "video_key_ref": "0" * 12}])
        assert has(problems(w), "CONTENT_INDEX_INCOMPLETE:1")
        w.rebuild_index(chain_problems=["entry 1: broken link"])
        assert has(problems(w), "CONTENT_INDEX_BUILT_FROM_A_BROKEN_REGISTRY")
        w = World(os.path.join(d, "g"))
        with open(w.paths["hash_index"], "w", encoding="utf-8") as fh:
            fh.write("{not json")
        assert has(problems(w), "CONTENT_INDEX_UNREADABLE")
        refused(w.approve, contains="CONTENT_INDEX_UNREADABLE")
        assert not os.path.exists(w.paths["registrations"])


# ==================================================================== 5. altered bytes
def test_05_altered_bytes_are_never_registered_and_invalidate_a_registration():
    with tmpdir() as d:
        w = World(d)
        w.approve()
        other = os.path.join(d, "edited.mp4")
        data = bytearray(w.data)
        data[100] ^= 0xFF
        with open(other, "wb") as fh:
            fh.write(bytes(data))
        refused(w.register, w.request(), other, contains="BYTES_CHANGED")
        longer = os.path.join(d, "longer.mp4")
        with open(longer, "wb") as fh:
            fh.write(w.data + b"\0")
        probs = refused(w.register, w.request(), longer, contains="BYTES_CHANGED")
        assert has(probs, "BYTES_SIZE_MISMATCH")
        w.register()
        with open(w.video, "r+b") as fh:                 # changed after registration
            fh.seek(10)
            fh.write(b"\x00\x01")
        st = w.registrar().status(w.sha, video_path=w.video)
        assert st["state"] == ER.STATE_INVALIDATED and st["partition"] is None
        assert has(st["problems"], "BYTES_CHANGED")
        # without a file to look at, the status says the bytes were not re-checked
        assert w.registrar().status(w.sha)["bytes_rechecked"] is False


# ==================================================================== 6. withdrawn consent
def test_06_withdrawn_consent_refuses_and_invalidates():
    with tmpdir() as d:
        w = World(os.path.join(d, "a"))
        w.write_consent(consent_status="WITHDRAWN")
        assert has(problems(w), "PROJECT_GATE:player_consent:CONSENT_WITHDRAWN")
        refused(w.approve, contains="CONSENT_WITHDRAWN")
        w = World(os.path.join(d, "b"))
        w.approve()
        w.register()
        w.write_consent(withdrawn_at="2026-10-20")           # after the registration
        st = w.registrar().status(w.sha, video_path=w.video)
        assert st["state"] == ER.STATE_INVALIDATED and has(st["problems"],
                                                            "PROJECT_GATE:player_consent")
        assert st["partition"] is None


# ==================================================================== 7. unauthorised people
def test_07_unauthorised_or_unauthenticated_people_are_refused():
    with tmpdir() as d:
        w = World(d)
        # a reviewer without the permission, a reviewer holding the wrong one
        assert has(problems(w, w.request(reviewers={"pass_1": "dup1", "pass_2": "ann2",
                                                    "adjudicator": "adj1"})),
                   "PROJECT_GATE:reviewer_authorization")
        assert has(problems(w, w.request(reviewers={"pass_1": "ann1", "pass_2": "ann3",
                                                    "adjudicator": "adj1"})),
                   "PROJECT_GATE:reviewer_authorization")
        assert has(problems(w, w.request(reviewers={"pass_1": "ann1", "pass_2": "ann2",
                                                    "adjudicator": "dup1"})),
                   "PROJECT_GATE:reviewer_authorization")
        # an approver without STROKE_REQUIREMENTS_APPROVE, or none at all, or no reference
        assert has(problems(w, approver="appr2"), "APPROVER_NOT_AUTHORISED")
        assert has(w.registrar().check(w.request(), act=ER.APPROVE, attestations={},
                                       approver=None)["problems"], "NO_APPROVER")
        refused(w.registrar().approve, w.request(), approver="appr1",
                attestations=w.approval_attestations(w.request()),
                authorisation_reference="  ", contains="NO_AUTHORISATION_REFERENCE")
        assert has(problems(w, approver="nobody"), "NOT_A_REGISTERED_PERSON:approver")
        # one person in two roles; the rights reviewer among the people; a self-checked duplicate
        assert has(problems(w, w.request(registrant="ann1")), "ROLES_NOT_DISTINCT")
        assert has(problems(w, approver="adj1"), "ROLES_NOT_DISTINCT")
        assert has(problems(w, w.request(registrant="rev1")), "RIGHTS_REVIEWER_NOT_INDEPENDENT")
        nd = dict(w.request()["near_duplicate_check"], checked_by="reg1")
        assert has(problems(w, w.request(near_duplicate_check=nd)),
                   "NEAR_DUPLICATE_CHECK_NOT_INDEPENDENT")
        assert has(problems(w, w.request(registrant="ghost")),
                   "NOT_A_REGISTERED_PERSON:registrant")
        # forged and replayed attestations
        req = w.request()
        att = w.approval_attestations(req)
        att["pass_2"] = att["pass_1"]
        res = w.registrar().check(req, act=ER.APPROVE, attestations=att, approver="appr1")
        assert res["problems"] == ["NOT_AUTHENTICATED:pass_2:BAD_SIGNATURE"]
        other = w.request(match_group="match2")
        replay = w.approval_attestations(other)              # signed for a different request
        res = w.registrar().check(req, act=ER.APPROVE, attestations=replay, approver="appr1")
        assert len([p for p in res["problems"] if p.startswith("NOT_AUTHENTICATED")]) == 6
        # an approval attestation is not a registration attestation
        w.approve(req)
        refused(w.registrar().register, req, attestations={"registrant": w.sign(
            "reg1", ER.request_sha(req), "registrant", ER.APPROVE)}, video_path=w.video,
            contains="NOT_AUTHENTICATED:registrant")
        # the approver's permission revoked before registration
        GV.Governance(w.paths["reviewers"], w.paths["ledger"]).revoke(
            "appr1", GV.REQUIREMENTS_APPROVE, authorised_by=GV.OWNER, reference=REF)
        refused(w.register, req, contains="APPROVER_NOT_AUTHORISED")


# ==================================================================== 8. previously used match
def test_08_a_previously_used_match_is_never_held_out():
    with tmpdir() as d:
        w = World(os.path.join(d, "a"))
        DU.append("DEVELOPMENT", [DU.unit_key("FIRST_PARTY", w.sha)], "dev", "test",
                  path=w.paths["usage_registry"])
        w.rebuild_index()
        probs = problems(w)
        assert has(probs, "PRIOR_USE:USAGE_REGISTRY:DEVELOPMENT")
        assert has(probs, "PROJECT_GATE:prior_use:PREVIOUSLY_USED")      # the gate agrees
        # another video of the same session was used: the session is not held out
        w = World(os.path.join(d, "b"))
        sibling = hashlib.sha256(b"camera 2 of the same session").hexdigest()
        DU.append("DETECTOR_TRAINING", [DU.unit_key("FIRST_PARTY", sibling)], "trained", "test",
                  path=w.paths["usage_registry"])
        w.rebuild_index()
        owners = os.path.join(d, "owners.json")
        _write(owners, {"candidates": [
            {"content_sha256": w.sha, "session_id": "sess1", "group": "match1"},
            {"content_sha256": sibling, "session_id": "sess1", "group": "match1"}]})
        w.paths["owner_candidates"] = owners
        assert has(problems(w), "SESSION_HAS_PRIOR_USE:%s" % sibling[:12])
        _write(owners, {"candidates": [
            {"content_sha256": w.sha, "session_id": "sess1", "group": "match1"},
            {"content_sha256": hashlib.sha256(b"cam3").hexdigest(), "session_id": "sess1",
             "group": "match_other"}]})
        assert has(problems(w), "SESSION_GROUP_INCONSISTENT_IN_OWNER_LIST")
        # one session <-> one match group, across the ledger
        w = World(os.path.join(d, "c"))
        w.approve()
        w.register()
        second = ER.Registrar(w.paths)
        other = w.request(video_sha256=hashlib.sha256(b"x").hexdigest(), match_group="match2")
        assert has(second.check(other, act="CHECK")["problems"],
                   "SESSION_REGISTERED_UNDER_ANOTHER_MATCH_GROUP")
        moved = w.request(video_sha256=hashlib.sha256(b"y").hexdigest(), session_id="sess9")
        assert has(second.check(moved, act="CHECK")["problems"],
                   "MATCH_GROUP_BELONGS_TO_ANOTHER_SESSION")


# ==================================================================== 9. records before bytes
def test_09_a_file_is_never_read_unless_the_records_clear_it():
    seen, armed = [], [False]

    def hook(event, args):
        if armed[0] and event == "open" and args and isinstance(args[0], (str, os.PathLike)):
            seen.append(os.path.normcase(os.path.abspath(os.fspath(args[0]))))
    sys.addaudithook(hook)
    with tmpdir() as d:
        blocked = World(os.path.join(d, "blocked"), rights_decision="LICENSE_BLOCKED")
        nodecision = World(os.path.join(d, "none"), rights_decision=None)
        annot = World(os.path.join(d, "annot"), uses=("storage", "annotation"))
        cleared = World(os.path.join(d, "ok"))
        armed[0] = True
        try:
            results = {}
            for name, w in (("blocked", blocked), ("none", nodecision), ("annot", annot),
                            ("ok", cleared)):
                results[name] = w.registrar().check(w.request(), act="CHECK",
                                                    video_path=w.video)
        finally:
            armed[0] = False
        for name, w in (("blocked", blocked), ("none", nodecision), ("annot", annot)):
            assert os.path.normcase(os.path.abspath(w.video)) not in seen, name
            assert results[name]["bytes_checked"] is False
            assert str(results[name]["evidence"]["bytes"]).startswith("NOT_READ")
        assert os.path.normcase(os.path.abspath(cleared.video)) in seen   # the hook was live
        assert results["ok"]["bytes_checked"] is True


# ==================================================================== 10. no other partition source
def test_10_a_partition_comes_only_from_the_ledger():
    with tmpdir() as d:
        w = World(d)
        owners = os.path.join(d, "owners.json")
        _write(owners, {"candidates": [{"content_sha256": w.sha, "session_id": "sess1",
                                        "group": "match1", "partition": "HELDOUT"}]})
        w.paths["owner_candidates"] = owners
        st = w.registrar().status(w.sha, video_path=w.video)
        assert st["state"] == ER.STATE_NONE and st["partition"] is None
        # a self-declared partition is only a request: it designates nothing until approved,
        # registered, and still valid
        w.approve()
        assert w.registrar().status(w.sha)["partition"] is None
        w.register()
        assert w.registrar().status(w.sha)["partition"] == "HELDOUT"
        # the request cannot carry its own evidence
        assert has(ER.request_problems({**w.request(), "rights_cleared": True}),
                   "REQUEST_INVALID:UNKNOWN_FIELDS")


# ==================================================================== 11. ledger integrity
def test_11_the_ledger_is_append_only_and_tamper_evident():
    with tmpdir() as d:
        w = World(d)
        w.approve()
        w.register()
        text = open(w.paths["registrations"], encoding="utf-8").read()
        with open(w.paths["registrations"], "w", encoding="utf-8") as fh:
            fh.write(text.replace('"match1"', '"match7"', 1))
        st = w.registrar().status(w.sha)
        assert st["state"] == ER.STATE_BROKEN and st["partition"] is None
        refused(w.approve, w.request(match_group="match2"), contains="LEDGER_BROKEN")
        refused(w.register, contains="LEDGER_BROKEN")
        refused(w.registrar().withdraw, w.sha, actor="appr1", attestation="x", reason="r",
                evidence_reference="e", contains="LEDGER_BROKEN")


# ==================================================================== 12. withdrawal
def test_12_withdrawal_needs_an_authorised_authenticated_approver():
    with tmpdir() as d:
        w = World(d)
        a = w.approve()
        refused(w.registrar().withdraw, w.sha, actor="ann1",
                attestation=w.sign("ann1", a["entry_sha256"], "withdrawer", ER.WITHDRAW),
                reason="r", evidence_reference="e", contains="WITHDRAWER_NOT_AUTHORISED")
        refused(w.registrar().withdraw, w.sha, actor="appr1", attestation="forged", reason="r",
                evidence_reference="e", contains="NOT_AUTHENTICATED:withdrawer")
        refused(w.registrar().withdraw, w.sha, actor="appr1",
                attestation=w.sign("appr1", a["entry_sha256"], "withdrawer", ER.WITHDRAW),
                reason=" ", evidence_reference="e", contains="NEEDS_A_REASON")
        w.registrar().withdraw(w.sha, actor="appr1", attestation=w.sign(
            "appr1", a["entry_sha256"], "withdrawer", ER.WITHDRAW), reason="consent query",
            evidence_reference="owner note 1")
        refused(w.register, contains="NO_APPROVAL_FOR_THIS_REQUEST")    # the approval ended
        a2 = w.approve()
        r = w.register()
        w.registrar().withdraw(w.sha, actor="appr1", attestation=w.sign(
            "appr1", r["entry_sha256"], "withdrawer", ER.WITHDRAW), reason="match reused",
            evidence_reference="owner note 2")
        st = w.registrar().status(w.sha)
        assert st["state"] == ER.STATE_WITHDRAWN and st["partition"] is None
        assert a2["entry_sha256"] != a["entry_sha256"]
        # the approval was spent by the withdrawn registration: no re-registration with it
        refused(w.register, contains="NO_APPROVAL_FOR_THIS_REQUEST")
        refused(w.registrar().withdraw, w.sha, actor="appr1", attestation="x", reason="r",
                evidence_reference="e", contains="NOTHING_ACTIVE_TO_WITHDRAW")


# ==================================================================== 13. protocol binding
def test_13_registration_binds_the_frozen_protocol():
    with tmpdir() as d:
        w = World(os.path.join(d, "a"))
        assert has(problems(w, w.request(protocol_sha256="b" * 64)), "PROTOCOL_SHA256_MISMATCH")
        with open(w.paths["freeze_manifest"], "a", encoding="utf-8") as fh:
            fh.write(" ")
        assert has(problems(w), "FREEZE_MANIFEST_SIDECAR_MISMATCH")
        w.reseal_manifest()
        with open(w.paths["final_access_log"], "w", encoding="utf-8") as fh:
            fh.write('{"read": 1}\n')
        assert has(problems(w), "PROTOCOL_FINAL_READ_ALREADY_HAPPENED")
        os.remove(w.paths["freeze_manifest"])
        assert has(problems(w), "PROTOCOL_NOT_FROZEN")


# ==================================================================== 14. writes
def test_14_only_the_ledger_and_its_anchor_are_written_and_refusals_write_nothing():
    seen, armed = [], [False]

    def hook(event, args):
        if not armed[0] or event != "open" or not args or \
                not isinstance(args[0], (str, os.PathLike)):
            return
        mode = args[1] if len(args) > 1 else None
        if isinstance(mode, str) and any(c in mode for c in "wax+"):
            seen.append(os.path.normcase(os.path.abspath(os.fspath(args[0]))))
    sys.addaudithook(hook)
    with tmpdir() as d:
        w = World(d)
        bad = World(os.path.join(d, "bad"), rights_decision=None)
        armed[0] = True
        try:
            refused(bad.approve, contains="PROJECT_GATE")
            w.registrar().check(w.request(), act="CHECK", video_path=w.video)
            w.registrar().status(w.sha, video_path=w.video)
            w.approve()
            w.register()
        finally:
            armed[0] = False
        assert not os.path.exists(bad.paths["registrations"])
        led = os.path.normcase(os.path.abspath(w.paths["registrations"]))
        anchor = os.path.normcase(os.path.abspath(w.anchor))
        assert seen and all(p == led or p.startswith(anchor) for p in seen), seen


# ==================================================================== 15. the command
def test_15_the_command_reads_and_never_writes_without_a_provider():
    script = os.path.join(ROOT, "scripts", "evaluation_registration.py")
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    run = lambda *a: subprocess.run([sys.executable, "-X", "utf8", script, *a],
                                    capture_output=True, text=True, encoding="utf-8", env=env,
                                    timeout=300)
    r = run("template")
    assert r.returncode == 0 and json.loads(r.stdout)["schema"] == ER.REQUEST_SCHEMA
    with tmpdir() as d:
        w = World(d)
        req_path = os.path.join(d, "request.json")
        _write(req_path, w.request())
        # against the PROJECT's records: nothing about these bytes exists, so it refuses
        r = run("check", "--request", req_path)
        assert r.returncode == 1, r.stdout[-500:]
        out = json.loads(r.stdout)
        assert any(p.startswith("PROJECT_GATE:rights_review") for p in out["problems"])
        assert out["bytes_checked"] is False
        for act in ("approve", "register", "withdraw"):
            r = run(act, "--request", req_path)
            assert r.returncode == 2 and "NO_AUTHENTICATION_PROVIDER" in r.stdout, r.stdout
        r = run("status", "--sha", w.sha)
        assert r.returncode == 0 and json.loads(r.stdout)["state"] == ER.STATE_NONE
    assert not os.path.exists(ER.PATHS["registrations"])            # the project has no ledger


# ==================================================================== 16. isolation
def test_16_isolated_from_the_app_the_evaluator_rules_and_decoders():
    # (that neither file names the annotation app is the app's own test 15, which scans src,
    # scripts and tests; spelling the app's folder name here would make this file one of its hits)
    names = re.compile(r"\b(court_side_validation|"
                       r"research_court_side_attribution|court_side_attribution_experiment|"
                       r"research_(inference|features|rules))\b|four_player_stroke_research\.json")
    for p in (ER.__file__, os.path.join(ROOT, "scripts", "evaluation_registration.py")):
        m = names.search(open(p, encoding="utf-8").read())
        assert m is None, (p, m.group(0))
    # importing the registrar loads EXACTLY its own project modules - an allow-list, so every
    # other layer (stroke code, attribution, the doubles layer, the timebase) fails it without
    # being named here (naming the doubles package would make this file a doubles-layer user
    # in the BST and doubles isolation scans) - and no model framework, decoder or dashboard
    own = ["src", "src.contact_events", "src.contact_events.data_usage", "src.stroke_temporal",
           "src.stroke_temporal.audit_anchor", "src.stroke_temporal.data_readiness",
           "src.stroke_temporal.evaluation_registration", "src.stroke_temporal.governance"]
    code = ("import sys; sys.path.insert(0, %r)\n"
            "from src.stroke_temporal import evaluation_registration as ER\n"
            "own = set(%r)\n"
            "bad = sorted(m for m in sys.modules if m.split('.')[0] in ('torch', 'cv2', 'av', "
            "'ultralytics', 'streamlit', 'streamlit_app') or "
            "((m == 'src' or m.startswith('src.')) and m not in own))\n"
            "print(bad)" % (ROOT, own))
    r = subprocess.run([sys.executable, "-X", "utf8", "-c", code], capture_output=True,
                       text=True, encoding="utf-8")
    assert r.returncode == 0 and r.stdout.strip() == "[]", (r.stdout, r.stderr[-400:])
    # the allow-list is not vacuous: the same check refuses one more project module
    probe = code.replace("as ER\n", "as ER\nimport src.stroke_temporal.rights_review\n", 1)
    assert probe != code
    r = subprocess.run([sys.executable, "-X", "utf8", "-c", probe], capture_output=True,
                       text=True, encoding="utf-8")
    assert r.returncode == 0 and "'src.stroke_temporal.rights_review'" in r.stdout, \
        (r.stdout, r.stderr[-400:])


# ==================================================================== 17. the project today
def test_17_the_project_today_registers_nothing():
    reg = ER.Registrar()
    assert reg.verifier is ER.no_provider and reg.provider_name is None
    assert not os.path.exists(reg.paths["registrations"])
    st = reg.status("0" * 64)
    assert st["state"] == ER.STATE_NONE and st["partition"] is None
    assert st["evaluation_eligible"] is False
    assert reg.prior_use("0" * 64)["problems"] == []     # the two registries agree today


# ==================================================================== runner
def _all():
    return sorted((k, v) for k, v in globals().items()
                  if k.startswith("test_") and callable(v))


if __name__ == "__main__":
    only = sys.argv[1:]
    for name, fn in _all():
        if only and not any(o in name for o in only):
            continue
        try:
            fn()
            _PASSED.append(name)
            print(f"  PASS {name}", flush=True)
        except Exception as exc:                                          # noqa: BLE001
            import traceback
            _FAILED.append(name)
            print(f"  FAIL {name}: {type(exc).__name__}: {exc}", flush=True)
            if os.environ.get("EVREG_TRACE"):
                traceback.print_exc(limit=8)
            if os.environ.get("EVREG_FAILFAST"):
                break
    print(f"\n{len(_PASSED)} passed, {len(_FAILED)} failed")
    raise SystemExit(1 if _FAILED else 0)
