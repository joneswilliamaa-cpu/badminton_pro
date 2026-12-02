"""
Production release gate (BADMINTON-PRODUCTION-READINESS-004, G3; 15 conditions since round 005,
16 since round 006: persistent_storage).
Fails closed.

Reads the project's own records and reports, for each condition, PASS or why not. It changes
nothing: no approval, rights, consent or flag record is written or edited here. Overall PASS
needs every condition to PASS; a missing, unreadable or unexpected record is a FAIL or a
PENDING state, never a skip.

    python scripts/production_release_gate.py [--root DIR] [--out FILE]
Exit code 0 only when the overall result is PASS.

Conditions (each evaluated on its own record)
    authentication          the identity provider is configured (check_auth_configuration.py)
    real_authentication     a person signed in through the REAL provider in a production
                            deployment and recorded the seven checks; a mock, stand-in or
                            simulated provider never satisfies it
    tenant_enforcement      a production deployment enforces access at the service boundary,
                            and the image runs the gated entry in production mode
    security_tests          the latest round's security test record exists and records no failure
    external_penetration_test  an independent tester's signed-off result with no open critical or
                            high finding (automated tests never satisfy it)
    persistent_storage      the compose file gives the read-only container a writable data
                            volume (P08) AND a real container showed data survive a restart
    deployment              a real container build of the commercial_production image was
                            validated (a development build never satisfies it)
    container_security      the built image's runtime security checks were recorded as passing
    dependencies            a dependency check and vulnerability scan ran inside the built image
    resource_limits         the compose file sets CPU and memory limits AND the owner approved them
    backup_recovery         an owner-approved backup policy AND a recorded restore test that passed
    models                  every runtime model carries owner + legal approval bound to its
                            checkpoint hash (config/runtime_model_registry.json rule)
    datasets                no data asset is restricted, of unknown provenance or awaiting review
    rights_and_consent      at least one first-party consent declaration exists, written by a
                            person; no footage is cleared without one
    real_footage_evaluation at least one real video is cleared by the records for evaluation use
                            (a synthetic video never satisfies it)
    runtime_packaging       every core runtime model's packaging decision is PACKAGE_APPROVED
                            (presence in the registry is not approval)
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from typing import Any, Dict, List

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PASS, FAIL = "PASS", "FAIL"
PENDING_CONFIGURATION, PENDING_DOCKER = "PENDING_CONFIGURATION", "PENDING_DOCKER"
PENDING_OWNER_ACTION = "PENDING_OWNER_ACTION"


def _load(root: str, *parts: str):
    path = os.path.join(root, *parts)
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def _check(name, fn, root) -> Dict[str, Any]:
    try:
        status, evidence, reasons = fn(root)
    except Exception as exc:                                              # noqa: BLE001
        status, evidence, reasons = FAIL, {}, ["the record could not be read (%s: %s): "
                                               "failing closed" % (type(exc).__name__,
                                                                    str(exc)[:160])]
    return {"condition": name, "status": status, "evidence": evidence, "reasons": reasons}


def authentication(root):
    out = subprocess.run([sys.executable, "-X", "utf8",
                          os.path.join(root, "scripts", "check_auth_configuration.py")],
                         cwd=root, capture_output=True, text=True, timeout=120)
    result = json.loads(out.stdout)
    missing = result.get("missing") or []
    real = result.get("real_sign_in_tested") is True
    if missing:
        return PENDING_CONFIGURATION, {"missing": missing, "real_sign_in_tested": real}, \
            ["provider configuration is incomplete: " + ", ".join(missing)]
    if result.get("status") not in ("CONFIGURED_UNVERIFIED", "CONFIGURED"):
        return FAIL, {"missing": [], "status": result.get("status")}, \
            ["the configuration check did not report a valid configuration"]
    # configuration only: a real sign-in is the separate `real_authentication` condition
    return PASS, {"missing": [], "status": result.get("status"),
                  "real_sign_in": "evaluated by real_authentication"}, []


def tenant_enforcement(root):
    sys.path.insert(0, root)
    from streamlit_app.security import boundary as B
    from streamlit_app.security import identity as ID
    decided = B.decide({ID.DEPLOYMENT_ENV: "commercial_production"})
    dockerfile = open(os.path.join(root, "Dockerfile"), encoding="utf-8").read()
    gated = "streamlit_app/dashboard/secure_app.py" in dockerfile
    production = "BADMINTON_DEPLOYMENT_MODE=commercial_production" in dockerfile
    hooks = all("_boundary.activate()" in open(os.path.join(root, *p), encoding="utf-8").read()
                for p in (("streamlit_app", "services", "__init__.py"),
                          ("src", "scoreboard", "__init__.py")))
    evidence = {"production_mode": decided["mode"], "image_runs_gated_entry": gated,
                "image_sets_production_mode": production, "service_boundary_hooks": hooks}
    reasons = [k for k, v in (("production deployment does not enforce",
                               decided["mode"] != B.ENFORCED),
                              ("the image does not run secure_app.py", not gated),
                              ("the image does not set production mode", not production),
                              ("a service-boundary hook is missing", not hooks)) if v]
    return (FAIL if reasons else PASS), evidence, reasons


def _approved(model) -> bool:
    approvals = model.get("approvals") or {}
    for key in ("owner_approval", "legal_approval"):
        record = approvals.get(key)
        if not isinstance(record, dict) or not all(record.get(f) for f in (
                "approved_by", "approved_on", "statement", "evidence")):
            return False
    checkpoint = (model.get("checkpoint") or {}).get("sha256")
    return bool(checkpoint) and approvals.get("approved_checkpoint_sha256") == checkpoint


def models(root):
    registry = _load(root, "config", "runtime_model_registry.json")
    rows = registry["models"]
    approved = [m.get("model_id") for m in rows if _approved(m)]
    evidence = {"models": len(rows), "approved": len(approved),
                "not_approved": [m.get("model_id") for m in rows if not _approved(m)]}
    if not rows:
        return FAIL, evidence, ["the model registry lists no model"]
    if len(approved) < len(rows):
        return PENDING_OWNER_ACTION, evidence, [
            "%d of %d runtime models carry no owner + legal approval bound to their checkpoint"
            % (len(rows) - len(approved), len(rows))]
    return PASS, evidence, []


BLOCKING_DATA = ("NEEDS_LEGAL_REVIEW", "UNKNOWN_PROVENANCE", "RESTRICTED_BROADCAST",
                 "RESEARCH_ONLY")


def datasets(root):
    provenance = _load(root, "config", "dataset_provenance.json")
    by_status = (provenance.get("summary") or {}).get("by_status") or {}
    if not by_status:
        return FAIL, {}, ["the dataset provenance record has no status summary"]
    blocking = {s: v.get("files") for s, v in by_status.items() if s in BLOCKING_DATA
                and v.get("files")}
    unknown = sorted(s for s in by_status if s not in BLOCKING_DATA + ("LICENSED_DATASET",))
    evidence = {"files_by_status": {s: v.get("files") for s, v in by_status.items()},
                "unrecognised_statuses": unknown}
    reasons = (["%s: %d files" % (s, n) for s, n in sorted(blocking.items())]
               + ["unrecognised status %s: failing closed" % s for s in unknown])
    if by_status.get("LICENSED_DATASET", {}).get("files"):
        reasons.append("LICENSED_DATASET assets still need a dataset approval record; none exists")
    return (PENDING_OWNER_ACTION if reasons else PASS), evidence, reasons


def rights_and_consent(root):
    consent = _load(root, "config", "first_party_recording_consent.json")
    declarations = consent.get("declarations") or []
    evidence = {"consent_declarations": len(declarations),
                "declaration_status": consent.get("declaration_status")}
    if not declarations:
        return PENDING_OWNER_ACTION, evidence, [
            "no participant consent declaration exists; no first-party footage is cleared"]
    return PASS, evidence, []


def dependencies(root):
    image_check = os.path.join(root, "reports", "DOCKER_PIP_CHECK.json")
    lock = os.path.join(root, "requirements", "runtime.lock.txt")
    evidence = {"runtime_lock_present": os.path.isfile(lock),
                "in_image_check_record": os.path.isfile(image_check)}
    if not evidence["runtime_lock_present"]:
        return FAIL, evidence, ["requirements/runtime.lock.txt is missing"]
    if not evidence["in_image_check_record"]:
        return PENDING_DOCKER, evidence, ["no dependency check has been run inside a built image"]
    record = _load(root, "reports", "DOCKER_PIP_CHECK.json")
    evidence.update({"pip_check": record.get("result"),
                     "vulnerability_scan": record.get("vulnerability_scan")})
    reasons = []
    if record.get("result") != "PASS":
        reasons.append("the in-image dependency check did not pass")
    if record.get("vulnerability_scan") != "PASS":
        reasons.append("no passing in-image vulnerability scan is recorded")
    return (FAIL if reasons else PASS), evidence, reasons


def _latest_security_record(root):
    """The newest ROUNDnnn_SECURITY_TEST_RESULTS.json in reports/ (round number, not mtime)."""
    folder = os.path.join(root, "reports")
    names = sorted(n for n in (os.listdir(folder) if os.path.isdir(folder) else [])
                   if n.startswith("ROUND") and n.endswith("_SECURITY_TEST_RESULTS.json")
                   and n[5:8].isdigit())
    return names[-1] if names else None


def security_tests(root):
    name = _latest_security_record(root)
    if not name:
        return FAIL, {"record": None}, ["no security test record for this round"]
    record = _load(root, "reports", name)
    failed = int(record.get("failed", -1))
    evidence = {"record": "reports/" + name,
                "passed": record.get("passed"), "failed": failed}
    if failed != 0:
        return FAIL, evidence, ["the security test record shows %s failure(s)" % failed]
    return PASS, evidence, []


PRODUCTION_BUILDS = ("commercial_production",)


def deployment(root):
    docker = shutil.which("docker")
    record = os.path.join(root, "reports", "DOCKER_IMAGE_VALIDATION.json")
    evidence = {"docker_on_this_machine": bool(docker),
                "validated_image_record": os.path.isfile(record)}
    if not os.path.isfile(record):
        return PENDING_DOCKER, evidence, ["no real container build has been validated"]
    data = _load(root, "reports", "DOCKER_IMAGE_VALIDATION.json")
    evidence.update({"deployment_mode": data.get("deployment_mode"),
                     "image_digest": data.get("image_digest")})
    reasons = []
    if data.get("result") != "PASS":
        reasons.append("the recorded image validation did not pass")
    if data.get("deployment_mode") not in PRODUCTION_BUILDS:
        reasons.append("the validated image is not the commercial_production build "
                       "(a development build never satisfies this gate)")
    if not str(data.get("image_digest") or "").startswith("sha256:"):
        reasons.append("the record names no image digest")
    return (FAIL if reasons else PASS), evidence, reasons


# ------------------------------------------------------------------ round 005 conditions
PENDING_EXTERNAL_SECURITY_REVIEW = "PENDING_EXTERNAL_SECURITY_REVIEW"
NOT_REAL_PROVIDERS = ("mock", "stand_in", "stand-in", "standin", "stub", "test", "simulated",
                      "fake", "local", "")
REAL_SIGN_IN_CHECKS = ("interactive_sign_in", "principal_matches_account", "role_from_mapping",
                       "sign_out_closes_dashboard", "idle_session_ends",
                       "unmapped_account_refused", "tenants_cannot_see_each_other")


def _record(root, name):
    path = os.path.join(root, "reports", name)
    return _load(root, "reports", name) if os.path.isfile(path) else None


def _missing_fields(doc, fields):
    return [f for f in fields if doc.get(f) in (None, "", [], {})]


def real_authentication(root):
    doc = _record(root, "REAL_SIGN_IN_VALIDATION.json")
    if doc is None:
        return PENDING_CONFIGURATION, {"record": None}, [
            "no real sign-in validation record (reports/REAL_SIGN_IN_VALIDATION.json); the "
            "seven checks must be done by a person through the running production deployment"]
    kind = str(doc.get("provider_kind", "")).strip().lower()
    checks = doc.get("checks") or {}
    evidence = {"provider_kind": kind, "deployment_mode": doc.get("deployment_mode"),
                "checks": {c: checks.get(c) for c in REAL_SIGN_IN_CHECKS}}
    reasons = ["missing field " + f for f in _missing_fields(
        doc, ("provider", "provider_kind", "performed_by", "performed_on", "evidence_ref"))]
    if kind in NOT_REAL_PROVIDERS:
        reasons.append("provider_kind %r is not a real identity provider" % kind)
    if doc.get("deployment_mode") not in PRODUCTION_BUILDS:
        reasons.append("the sign-in was not made against the commercial_production deployment")
    reasons += ["check %s is %r, not PASS" % (c, checks.get(c)) for c in REAL_SIGN_IN_CHECKS
                if checks.get(c) != "PASS"]
    return (FAIL if reasons else PASS), evidence, reasons


def external_penetration_test(root):
    doc = _record(root, "EXTERNAL_PENTEST_RESULT.json")
    if doc is None:
        return PENDING_EXTERNAL_SECURITY_REVIEW, {"record": None}, [
            "no independent penetration test result (reports/EXTERNAL_PENTEST_RESULT.json); "
            "automated tests never satisfy this condition"]
    open_findings = doc.get("open_findings") or {}
    evidence = {"tester_organisation": doc.get("tester_organisation"),
                "independent": doc.get("independent"), "open_findings": open_findings}
    reasons = ["missing field " + f for f in _missing_fields(
        doc, ("tester_organisation", "performed_on", "scope_ref", "report_ref",
              "signed_off_by"))]
    if doc.get("independent") is not True:
        reasons.append("the tester is not recorded as independent")
    for severity in ("critical", "high"):
        if open_findings.get(severity) != 0:
            reasons.append("open %s findings: %r" % (severity, open_findings.get(severity)))
    if doc.get("retest_complete") is not True:
        reasons.append("the fixes were not retested by the tester")
    return (FAIL if reasons else PASS), evidence, reasons


def container_security(root):
    doc = _record(root, "CONTAINER_SECURITY_VALIDATION.json")
    if doc is None:
        return PENDING_DOCKER, {"record": None}, [
            "no container security record: no image has been built and run"]
    required = ("non_root", "read_only_root_filesystem", "capabilities_dropped",
                "no_published_app_port", "health_check", "secrets_not_in_image",
                "no_restricted_media_in_image")
    checks = doc.get("checks") or {}
    evidence = {"deployment_mode": doc.get("deployment_mode"),
                "checks": {c: checks.get(c) for c in required}}
    reasons = ["check %s is %r, not PASS" % (c, checks.get(c)) for c in required
               if checks.get(c) != "PASS"]
    if doc.get("deployment_mode") not in PRODUCTION_BUILDS:
        reasons.append("the record is not for the commercial_production image")
    return (FAIL if reasons else PASS), evidence, reasons


def resource_limits(root):
    compose = open(os.path.join(root, "deploy", "secure", "docker-compose.yml"),
                   encoding="utf-8").read()
    in_compose = all(k in compose for k in ("limits:", "cpus:", "memory:"))
    approval = os.path.join(root, "config", "production_resource_limits.json")
    approved = False
    if os.path.isfile(approval):
        doc = _load(root, "config", "production_resource_limits.json")
        approved = not _missing_fields(doc, ("approved_by", "approved_on", "limits"))
    evidence = {"compose_sets_limits": in_compose, "owner_approved_limits": approved}
    reasons = ([] if in_compose else ["deploy/secure/docker-compose.yml sets no CPU and memory "
                                      "limits"]) + \
              ([] if approved else ["no owner-approved limits (config/"
                                    "production_resource_limits.json)"])
    return (PENDING_OWNER_ACTION if reasons else PASS), evidence, reasons


def backup_recovery(root):
    policy_path = os.path.join(root, "config", "backup_policy.json")
    policy = _load(root, "config", "backup_policy.json") if os.path.isfile(policy_path) else None
    test = _record(root, "BACKUP_RESTORE_TEST.json")
    evidence = {"owner_approved_policy": bool(policy) and not _missing_fields(
                    policy, ("approved_by", "approved_on", "rpo", "rto", "retention")),
                "restore_test": (test or {}).get("result")}
    reasons = ([] if evidence["owner_approved_policy"] else
               ["no owner-approved backup policy (config/backup_policy.json with rpo, rto, "
                "retention, approved_by, approved_on)"])
    if not test:
        reasons.append("no recorded restore test (reports/BACKUP_RESTORE_TEST.json)")
    elif test.get("result") != "PASS" or test.get("restore_verified") is not True:
        reasons.append("the recorded restore test did not pass")
    return (PENDING_OWNER_ACTION if reasons else PASS), evidence, reasons


def persistent_storage(root):
    """Round 006: the read-only container must have a writable, persistent data volume for
    everything the app writes (P08), AND a real container must have shown that data survives a
    restart per tenant. The compose file alone is configuration, not proof."""
    compose = open(os.path.join(root, "deploy", "secure", "docker-compose.yml"),
                   encoding="utf-8").read()
    app = compose.split("\n  app:\n", 1)[-1].split("\n  oauth2-proxy:\n", 1)[0]
    configured = ("read_only: true" in app and "appdata:/app/outputs" in app
                  and "BADMINTON_UPLOAD_STAGING_DIR: /app/outputs/" in app)
    doc = _record(root, "DOCKER_IMAGE_VALIDATION.json") or {}
    verified = doc.get("persistence_verified") is True and doc.get("result") == "PASS" \
        and doc.get("deployment_mode") in PRODUCTION_BUILDS
    evidence = {"compose_configures_data_volume": configured,
                "container_restart_persistence_verified": verified}
    if not configured:
        return FAIL, evidence, ["the compose file gives the read-only container no writable data "
                                "volume at /app/outputs (patch P08)"]
    if not verified:
        return PENDING_DOCKER, evidence, [
            "configured (P08), but no container has shown that uploads and analyses survive a "
            "restart (reports/DOCKER_IMAGE_VALIDATION.json persistence_verified)"]
    return PASS, evidence, []


def real_footage_evaluation(root):
    sys.path.insert(0, root)
    from streamlit_app.services import video_eligibility_service as VE
    steps = VE.clearance_steps("evaluation")
    if steps.get("error"):
        return FAIL, {}, ["the clearance records could not be read: failing closed"]
    cleared = int(steps.get("cleared") or 0)
    evidence = {"videos_cleared_for_evaluation": cleared,
                "records_present": {s["step"]: s.get("present") for s in steps.get("steps") or []}}
    if cleared < 1:
        return PENDING_OWNER_ACTION, evidence, [
            "no real video is cleared by the records for evaluation use; real-world accuracy "
            "stays NOT_EVALUATED_NO_ELIGIBLE_DATA (synthetic video never counts)"]
    return PASS, evidence, []


def runtime_packaging(root):
    rows = _load(root, "config", "runtime_model_registry.json")["models"]
    core = [m for m in rows if m.get("tier") == "CORE_DEFAULT_ON"]
    decisions = {m.get("model_id"): m.get("packaging_decision") for m in core}
    blocked = sorted(k for k, v in decisions.items() if v != "PACKAGE_APPROVED")
    evidence = {"core_models": len(core), "packaging_decisions": decisions}
    if not core:
        return FAIL, evidence, ["the registry lists no core runtime model"]
    if blocked:
        return PENDING_OWNER_ACTION, evidence, [
            "%d of %d core runtime models are not PACKAGE_APPROVED: %s"
            % (len(blocked), len(core), ", ".join(blocked))]
    return PASS, evidence, []


CHECKS = (("authentication", authentication), ("real_authentication", real_authentication),
          ("tenant_enforcement", tenant_enforcement), ("security_tests", security_tests),
          ("external_penetration_test", external_penetration_test),
          ("persistent_storage", persistent_storage),
          ("deployment", deployment), ("container_security", container_security),
          ("dependencies", dependencies), ("resource_limits", resource_limits),
          ("backup_recovery", backup_recovery), ("models", models), ("datasets", datasets),
          ("rights_and_consent", rights_and_consent),
          ("real_footage_evaluation", real_footage_evaluation),
          ("runtime_packaging", runtime_packaging))


def evaluate(root: str = ROOT) -> Dict[str, Any]:
    rows: List[Dict[str, Any]] = [_check(name, fn, root) for name, fn in CHECKS]
    overall = PASS if rows and all(r["status"] == PASS for r in rows) else "RELEASE_BLOCKED"
    return {"gate": "production_release_gate/1", "evaluated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "overall": overall, "fails_closed": True,
            "passed": [r["condition"] for r in rows if r["status"] == PASS],
            "not_passed": [r["condition"] for r in rows if r["status"] != PASS],
            "commercial_release": "BLOCKED" if overall != PASS else "ENGINEERING_GATE_PASSED",
            "note": "Passing this gate is an engineering condition only; it is not legal, rights, "
                    "model or dataset approval.",
            "checks": rows}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", default=ROOT)
    parser.add_argument("--out")
    args = parser.parse_args(argv)
    result = evaluate(os.path.abspath(args.root))
    text = json.dumps(result, indent=1, ensure_ascii=False)
    if args.out:
        with open(args.out, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text + "\n")
    print(text)
    return 0 if result["overall"] == PASS else 1


if __name__ == "__main__":
    raise SystemExit(main())
