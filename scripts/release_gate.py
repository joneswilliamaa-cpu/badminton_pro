"""CI release gate: run every governance check and write one auditable artifact.

    python scripts/release_gate.py --out ci/release_artifact.json [--release] [--image-audit ci/image_audit.json]

Steps (each a separate process, so one failure cannot hide another):
  provenance_records    scan_dataset_provenance.py --records-only
  tracked_media         scan_dataset_provenance.py --tracked
  quarantine_records    verify_quarantine.py --records-only
  model_dependencies    check_asset_dependencies.py --ci
  docker_context        validate_docker_context.py --write-manifest [--release]: allowlist, runtime
                        source closure (research-only code), restricted / unknown media, private
                        rights records, credentials, checkpoints vs the runtime model registry
  attribution           validate_licensing.py
  model_registry        check_release_readiness.py model-registry [--check-disk off CI]
  dependency_lock       check_release_readiness.py dependency-lock
  production_flags      check_release_readiness.py production-flags
  legal_approvals       check_release_readiness.py legal-approvals [--release]
  sbom                  check_release_readiness.py sbom (CycloneDX, written beside the artifact)
  image_audit           (when --image-audit is given) the audit_docker_image.py report

Without --release this is a DEVELOPMENT validation: it shows that nothing restricted is packaged,
not that a commercial release is allowed. --release is the commercial release validation; it
fails while any core model role is not PACKAGE_APPROVED or the project is NOT_CLEARED.

The artifact holds the build id, commit SHA, the packaging manifest's SHA-256, the included
files' and models' hashes, restricted-asset COUNTS and every step's exit code. It never holds a
restricted file's name or path, and the console shows only step names and exit codes, so it is
safe in public CI logs. Exit 0 only when every step passed.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.asset_governance import common as C          # noqa: E402

PY = sys.executable


def run(name: str, args, env=None) -> dict:
    p = subprocess.run([PY, "-X", "utf8"] + args, cwd=ROOT, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", env=env)
    return {"step": name, "command": " ".join(os.path.basename(x) if x.endswith(".py") else x
                                              for x in args),
            "exit_code": p.returncode, "passed": p.returncode == 0,
            "summary": [l for l in p.stdout.splitlines() if l.strip()][-1:] if p.stdout else []}


def _registry_summary() -> dict:
    from src.asset_governance import model_policy as MP
    pol = MP.ModelPackagingPolicy()
    avail = pol.runtime_availability(MP.PRODUCTION)
    return {"approved_models": pol.get_approved_runtime_models(), "summary": avail["summary"],
            "core": {r["model_id"]: r["packaging_decision"] for r in avail["models"]
                     if r["tier"] == MP.CORE_TIER}}


def commit() -> str:
    sha = os.environ.get("GITHUB_SHA")
    if sha:
        return sha
    try:
        return subprocess.run(["git", "-C", ROOT, "rev-parse", "HEAD"], capture_output=True,
                              text=True, check=True, timeout=30).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(ROOT, "ci", "release_artifact.json"))
    ap.add_argument("--release", action="store_true")
    ap.add_argument("--image-audit")
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    in_ci = bool(os.environ.get("GITHUB_ACTIONS"))
    sbom_out = os.path.join(os.path.dirname(os.path.abspath(a.out)), "sbom.cdx.json")
    rel = ["--release"] if a.release else []
    steps = [
        run("provenance_records", ["scripts/scan_dataset_provenance.py", "--records-only", "--public-log"]),
        run("tracked_media", ["scripts/scan_dataset_provenance.py", "--tracked", "--public-log"]),
        run("quarantine_records", ["scripts/verify_quarantine.py", "--records-only"]),
        run("model_dependencies", ["scripts/check_asset_dependencies.py", "--ci"]),
        run("docker_context", ["scripts/validate_docker_context.py", "--write-manifest",
                               "--public-log"] + (["--release"] if a.release else [])),
        run("attribution", ["scripts/validate_licensing.py", "--no-pdf"]),
        run("model_registry", ["scripts/check_release_readiness.py", "model-registry"]
            + ([] if in_ci else ["--check-disk"])),
        run("dependency_lock", ["scripts/check_release_readiness.py", "dependency-lock"]),
        run("production_flags", ["scripts/check_release_readiness.py", "production-flags"]),
        run("legal_approvals", ["scripts/check_release_readiness.py", "legal-approvals"] + rel),
        run("sbom", ["scripts/check_release_readiness.py", "sbom", "--out", sbom_out]),
    ]
    image = None
    if a.image_audit:
        image = C.load_json(a.image_audit)
        steps.append({"step": "image_audit", "command": "audit_docker_image.py",
                      "exit_code": 0 if image and image.get("ok") else 1,
                      "passed": bool(image and image.get("ok")),
                      "simulated": bool(image and image.get("simulated")),
                      "summary": [str((image or {}).get("counts"))]})
    manifest_path = os.path.join(ROOT, "packaging", "PACKAGING_MANIFEST.json")
    man = C.load_json(manifest_path) or {}
    restricted = C.load_json(os.path.join(ROOT, "config", "restricted_asset_hashes.json")) or {}
    qdigest = C.load_json(os.path.join(ROOT, "config", "quarantine_manifest_digest.json")) or {}
    artifact = {
        "schema": "release_gate_artifact/1",
        "generated_at": _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds"),
        "build_id": os.environ.get("GITHUB_RUN_ID", "local"),
        "build_attempt": os.environ.get("GITHUB_RUN_ATTEMPT"),
        "commit_sha": commit(),
        "release_mode": a.release,
        "validation_kind": ("COMMERCIAL_RELEASE_VALIDATION" if a.release else
                            "DEVELOPMENT_VALIDATION_NOT_A_RELEASE"),
        "packaging_manifest": {"path": "packaging/PACKAGING_MANIFEST.json",
                               "sha256": C.sha256_file(manifest_path) if os.path.isfile(manifest_path) else None,
                               "file_count": man.get("file_count"), "total_bytes": man.get("total_bytes")},
        "included_model_hashes": man.get("included_model_hashes", []),
        "included_file_hashes": [[f["path"], f["sha256"]] for f in man.get("files", [])],
        "excluded_restricted_asset_counts": {s: len(h) for s, h in (restricted.get("by_status") or {}).items()},
        "quarantine_counts": {b: {k: v[k] for k in ("file_count", "total_bytes", "verified_count",
                                                     "originals_removed")}
                              for b, v in (qdigest.get("buckets") or {}).items()},
        "runtime_model_dependencies": man.get("runtime_model_dependencies"),
        "runtime_model_registry": _registry_summary(),
        "sbom": {"path": os.path.basename(sbom_out),
                 "sha256": C.sha256_file(sbom_out) if os.path.isfile(sbom_out) else None},
        "validation_results": steps,
        "passed": all(s["passed"] for s in steps),
        "not_a_clearance": "Passing this gate means no restricted asset was found in the package. "
                           "It is not a licence or commercial clearance (reports/LICENSING_AUDIT.md).",
    }
    C.write_json(a.out, artifact)
    for s in steps:
        print("%-20s exit %d  %s" % (s["step"], s["exit_code"], "PASS" if s["passed"] else "FAIL"))
    print("release gate:", "PASS" if artifact["passed"] else "FAIL", "-", artifact["validation_kind"])
    return 0 if artifact["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
