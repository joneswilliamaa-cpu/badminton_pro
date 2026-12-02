"""
The production release gate fails closed (BADMINTON-PRODUCTION-READINESS-004, G3).

No project record is written: the gate is read-only, and the "all conditions pass" case uses
stub checks, never a fabricated approval or consent record.
"""
from __future__ import annotations

import hashlib
import importlib.util
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

_spec = importlib.util.spec_from_file_location(
    "production_release_gate", os.path.join(ROOT, "scripts", "production_release_gate.py"))
G = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(G)
_STATE = {}


def _current():
    if not _STATE:
        _STATE["r"] = G.evaluate(ROOT)
    return _STATE["r"]


def test_01_the_current_project_is_release_blocked():
    r = _current()
    assert r["overall"] == "RELEASE_BLOCKED" and r["commercial_release"] == "BLOCKED"
    status = {c["condition"]: c["status"] for c in r["checks"]}
    assert status["models"] != G.PASS and status["datasets"] != G.PASS
    assert status["rights_and_consent"] != G.PASS and status["deployment"] != G.PASS
    assert status["authentication"] != G.PASS
    for check in r["checks"]:
        if check["status"] != G.PASS:
            assert check["reasons"], check["condition"]


def test_02_tenant_enforcement_is_checked_not_assumed():
    check = next(c for c in _current()["checks"] if c["condition"] == "tenant_enforcement")
    assert check["evidence"]["production_mode"] == "ENFORCED"
    assert check["evidence"]["service_boundary_hooks"] is True


def test_03_missing_records_fail_closed():
    empty = tempfile.mkdtemp(prefix="gate_empty_")
    r = G.evaluate(empty)
    assert r["overall"] == "RELEASE_BLOCKED" and not r["passed"]
    for check in r["checks"]:
        assert check["status"] != G.PASS and check["reasons"], check["condition"]


def test_04_every_condition_is_required():
    names = [name for name, _fn in G.CHECKS]
    saved = G.CHECKS
    try:
        G.CHECKS = tuple((n, lambda root: (G.PASS, {}, [])) for n in names)
        assert G.evaluate(ROOT)["overall"] == G.PASS
        for failing in names:
            G.CHECKS = tuple((n, (lambda root: (G.PENDING_OWNER_ACTION, {}, ["x"]))
                              if n == failing else (lambda root: (G.PASS, {}, [])))
                             for n in names)
            assert G.evaluate(ROOT)["overall"] == "RELEASE_BLOCKED", failing
        G.CHECKS = tuple((n, (lambda root: 1 / 0) if n == names[0]
                          else (lambda root: (G.PASS, {}, []))) for n in names)
        r = G.evaluate(ROOT)
        assert r["overall"] == "RELEASE_BLOCKED" and "failing closed" in r["checks"][0]["reasons"][0]
    finally:
        G.CHECKS = saved


def test_05_model_approval_must_be_bound_to_the_checkpoint():
    record = {"approved_by": "x", "approved_on": "d", "statement": "s", "evidence": "e"}
    model = {"checkpoint": {"sha256": "a" * 64},
             "approvals": {"owner_approval": record, "legal_approval": record,
                           "approved_checkpoint_sha256": "a" * 64}}
    assert G._approved(model) is True
    assert G._approved(dict(model, checkpoint={"sha256": "b" * 64})) is False
    assert G._approved({"approvals": {"owner_approval": record}}) is False
    assert G._approved({}) is False


def test_06_the_gate_writes_nothing():
    watched = [os.path.join(ROOT, "config", n) for n in (
        "runtime_model_registry.json", "dataset_provenance.json",
        "first_party_recording_consent.json", "project_licensing.json")]
    before = {p: hashlib.sha256(open(p, "rb").read()).hexdigest() for p in watched}
    G.evaluate(ROOT)
    after = {p: hashlib.sha256(open(p, "rb").read()).hexdigest() for p in watched}
    assert before == after


# ---------------------------------------------------------------- round 005: fifteen conditions
import json as _json                                                     # noqa: E402

FIFTEEN = ("authentication", "real_authentication", "tenant_enforcement", "security_tests",
           "external_penetration_test", "persistent_storage", "deployment", "container_security",
           "dependencies",
           "resource_limits", "backup_recovery", "models", "datasets", "rights_and_consent",
           "real_footage_evaluation", "runtime_packaging")


def _root_with(records):
    """A temporary root holding only the given reports/ records (never the project's)."""
    root = tempfile.mkdtemp(prefix="gate005_")
    os.makedirs(os.path.join(root, "reports"))
    for name, doc in records.items():
        with open(os.path.join(root, "reports", name), "w", encoding="utf-8") as fh:
            _json.dump(doc, fh)
    return root


def test_07_the_gate_evaluates_fifteen_independent_conditions():
    assert tuple(n for n, _fn in G.CHECKS) == FIFTEEN
    status = {c["condition"]: c["status"] for c in _current()["checks"]}
    assert set(status) == set(FIFTEEN)
    for name in ("real_authentication", "external_penetration_test", "container_security",
                 "resource_limits", "backup_recovery", "real_footage_evaluation",
                 "runtime_packaging"):
        assert status[name] != G.PASS, name
    assert status["external_penetration_test"] == G.PENDING_EXTERNAL_SECURITY_REVIEW


def test_08_a_mock_or_stand_in_provider_never_satisfies_real_authentication():
    good = {"provider": "Example IdP", "provider_kind": "oidc", "performed_by": "a person",
            "performed_on": "2026-12-01", "evidence_ref": "ticket-1",
            "deployment_mode": "commercial_production",
            "checks": {c: "PASS" for c in G.REAL_SIGN_IN_CHECKS}}
    assert G.real_authentication(_root_with({"REAL_SIGN_IN_VALIDATION.json": good}))[0] == G.PASS
    for kind in ("mock", "stand_in", "simulated", "test", ""):
        bad = dict(good, provider_kind=kind)
        assert G.real_authentication(_root_with({"REAL_SIGN_IN_VALIDATION.json": bad}))[0] \
            == G.FAIL, kind
    dev = dict(good, deployment_mode="development")
    assert G.real_authentication(_root_with({"REAL_SIGN_IN_VALIDATION.json": dev}))[0] == G.FAIL
    partial = dict(good, checks=dict(good["checks"], idle_session_ends="NOT_RUN"))
    assert G.real_authentication(_root_with({"REAL_SIGN_IN_VALIDATION.json": partial}))[0] \
        == G.FAIL
    assert G.real_authentication(_root_with({}))[0] == G.PENDING_CONFIGURATION


def test_09_a_development_build_never_satisfies_the_deployment_condition():
    rec = {"result": "PASS", "deployment_mode": "commercial_production",
           "image_digest": "sha256:" + "a" * 64}
    assert G.deployment(_root_with({"DOCKER_IMAGE_VALIDATION.json": rec}))[0] == G.PASS
    for change in ({"deployment_mode": "development"}, {"image_digest": None},
                   {"result": "PARTIAL"}):
        assert G.deployment(_root_with({"DOCKER_IMAGE_VALIDATION.json":
                                        dict(rec, **change)}))[0] == G.FAIL, change
    assert G.deployment(_root_with({}))[0] == G.PENDING_DOCKER


def test_10_automated_tests_never_satisfy_the_external_penetration_test():
    assert G.external_penetration_test(_root_with({}))[0] == G.PENDING_EXTERNAL_SECURITY_REVIEW
    rec = {"tester_organisation": "Example Security Ltd", "performed_on": "2026-12-01",
           "scope_ref": "scope-1", "report_ref": "report-1", "signed_off_by": "lead tester",
           "independent": True, "open_findings": {"critical": 0, "high": 0},
           "retest_complete": True}
    assert G.external_penetration_test(_root_with({"EXTERNAL_PENTEST_RESULT.json": rec}))[0] \
        == G.PASS
    for change in ({"independent": False}, {"open_findings": {"critical": 0, "high": 1}},
                   {"open_findings": {}}, {"retest_complete": False}, {"signed_off_by": ""}):
        assert G.external_penetration_test(_root_with({"EXTERNAL_PENTEST_RESULT.json":
                                                       dict(rec, **change)}))[0] == G.FAIL, change


def test_11_registry_presence_is_not_packaging_approval_and_synthetic_video_is_not_footage():
    pack = next(c for c in _current()["checks"] if c["condition"] == "runtime_packaging")
    assert pack["status"] == G.PENDING_OWNER_ACTION and pack["evidence"]["core_models"] == 7
    assert all(v != "PACKAGE_APPROVED" for v in pack["evidence"]["packaging_decisions"].values())
    real = next(c for c in _current()["checks"] if c["condition"] == "real_footage_evaluation")
    assert real["status"] == G.PENDING_OWNER_ACTION
    assert real["evidence"]["videos_cleared_for_evaluation"] == 0


def test_12_a_dependency_record_needs_an_in_image_vulnerability_scan():
    root = _root_with({"DOCKER_PIP_CHECK.json": {"result": "PASS"}})
    os.makedirs(os.path.join(root, "requirements"))
    open(os.path.join(root, "requirements", "runtime.lock.txt"), "w").close()
    assert G.dependencies(root)[0] == G.FAIL
    with open(os.path.join(root, "reports", "DOCKER_PIP_CHECK.json"), "w") as fh:
        _json.dump({"result": "PASS", "vulnerability_scan": "PASS"}, fh)
    assert G.dependencies(root)[0] == G.PASS


# ---------------------------------------------------------------- round 006: persistent storage
def test_13_persistent_storage_needs_a_real_container_restart_not_just_configuration():
    import shutil
    status = {c["condition"]: c for c in _current()["checks"]}["persistent_storage"]
    assert status["status"] == G.PENDING_DOCKER                     # P08 configured, no container
    assert status["evidence"]["compose_configures_data_volume"] is True
    root = _root_with({})
    os.makedirs(os.path.join(root, "deploy", "secure"))
    shutil.copy(os.path.join(ROOT, "deploy", "secure", "docker-compose.yml"),
                os.path.join(root, "deploy", "secure", "docker-compose.yml"))
    assert G.persistent_storage(root)[0] == G.PENDING_DOCKER
    ok = {"result": "PASS", "deployment_mode": "commercial_production", "persistence_verified": True,
          "image_digest": "sha256:" + "a" * 64}
    with open(os.path.join(root, "reports", "DOCKER_IMAGE_VALIDATION.json"), "w") as fh:
        _json.dump(ok, fh)
    assert G.persistent_storage(root)[0] == G.PASS
    with open(os.path.join(root, "reports", "DOCKER_IMAGE_VALIDATION.json"), "w") as fh:
        _json.dump(dict(ok, deployment_mode="development"), fh)
    assert G.persistent_storage(root)[0] == G.PENDING_DOCKER       # a development build never counts
    text = open(os.path.join(root, "deploy", "secure", "docker-compose.yml"), encoding="utf-8").read()
    with open(os.path.join(root, "deploy", "secure", "docker-compose.yml"), "w", encoding="utf-8") as fh:
        fh.write(text.replace("appdata:/app/outputs", "appdata:/elsewhere"))
    assert G.persistent_storage(root)[0] == G.FAIL                 # no data volume at all
