"""Release-readiness checks that the release gate runs as separate steps. Standard library only.

    python scripts/check_release_readiness.py model-registry [--check-disk]
    python scripts/check_release_readiness.py dependency-lock
    python scripts/check_release_readiness.py production-flags [--write-baseline]
    python scripts/check_release_readiness.py legal-approvals [--release]
    python scripts/check_release_readiness.py sbom --out ci/sbom.cdx.json

model-registry    config/runtime_model_registry.json: schema and completeness (every core role,
                  provenance, evidence), statuses, approvals; each repository checkpoint's sha256
                  equals the provenance registry's record of that file (and, with --check-disk,
                  the file on disk); no model is approved for packaging in one record and not in
                  the other (config/model_training_dependencies.json).
dependency-lock   requirements/runtime.lock.txt: every line pinned; no inference, training,
                  development or data-collection package unless an approved model needs it; every
                  package the packaged code imports at module load is in the lock; the Dockerfile
                  installs this lock on the same CPython patch release.
production-flags  the production flag files listed in packaging/production_flags_baseline.json are
                  byte-identical to the hashes recorded there,
                  every research/stroke gate is enabled:false, and the contact rollout state is
                  LEGACY_ALL_OFF.
legal-approvals   every PACKAGE_APPROVED model has both approval records; with --release, the
                  project's commercial clearance must not be NOT_CLEARED and at least the core
                  roles must be approved.
sbom              a CycloneDX 1.5 JSON SBOM of the image: the pinned runtime packages (with their
                  declared licences from config/third_party_components.json), the base image by
                  digest and the packaged models (none today). Fails if any lock entry is missing.

Output names no restricted file; exit 0 = pass.
"""
from __future__ import annotations

import argparse
import glob
import hashlib
import json
import os
import re
import subprocess
import sys
import uuid

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.asset_governance import common as C              # noqa: E402
from src.asset_governance import model_policy as MP       # noqa: E402
from src.asset_governance import source_closure as SC     # noqa: E402

REGISTRY = os.path.join(ROOT, "config", "runtime_model_registry.json")
DEPS = os.path.join(ROOT, "config", "model_training_dependencies.json")
PROVENANCE = os.path.join(ROOT, "config", "dataset_provenance.json")
ALLOWLIST = os.path.join(ROOT, "config", "docker_packaging_allowlist.json")
LOCK = os.path.join(ROOT, "requirements", "runtime.lock.txt")
DOCKERFILE = os.path.join(ROOT, "Dockerfile")
FLAG_BASELINE = os.path.join(ROOT, "packaging", "production_flags_baseline.json")
LICENSING = os.path.join(ROOT, "config", "project_licensing.json")
COMPONENTS = os.path.join(ROOT, "config", "third_party_components.json")

# import name -> distribution
DIST_OF = {"cv2": "opencv-python-headless", "yaml": "pyyaml", "markdown": "markdown", "PIL": "pillow",
           "sklearn": "scikit-learn", "av": "av", "numpy": "numpy", "scipy": "scipy", "plotly": "plotly",
           "reportlab": "reportlab", "streamlit": "streamlit", "pandas": "pandas", "torch": "torch",
           "torchvision": "torchvision", "transformers": "transformers", "rfdetr": "rfdetr",
           "easyocr": "easyocr", "safetensors": "safetensors", "joblib": "joblib", "xgboost": "xgboost"}
# packages that may enter the runtime lock only for an approved model / never
INFERENCE_ONLY = {"torch", "torchvision", "transformers", "rfdetr", "easyocr", "safetensors",
                  "huggingface-hub", "accelerate", "supervision", "onnxruntime", "timm"}
NEVER_IN_RUNTIME = {"pytest", "mlflow", "mlflow-skinny", "wandb", "clearml", "tensorboard", "roboflow",
                    "yt-dlp", "scikit-learn", "xgboost", "lightgbm", "pytorch-lightning", "jupyter",
                    "notebook", "ipykernel", "playwright", "rf100vl", "peft"}
# imports that the packaged code makes only inside model loaders (lazily), with the model role
MODEL_IMPORTS = {"torch", "torchvision", "transformers", "rfdetr", "easyocr", "safetensors", "joblib",
                 "sklearn", "xgboost"}


def _canon(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _lock(path: str = None) -> dict:
    path = path or LOCK
    pins, bad = {}, []
    for line in open(path, encoding="utf-8"):
        s = line.strip()
        if not s or s.startswith("#") or s.startswith("--"):
            continue
        if "==" not in s or any(c in s for c in "<>~*"):
            bad.append(s)
            continue
        n, v = s.split("==", 1)
        pins[_canon(n)] = v.strip()
    return {"pins": pins, "unpinned": bad}


# ------------------------------------------------------------------ model registry
def check_model_registry(check_disk: bool) -> list:
    errors = []
    pol = MP.ModelPackagingPolicy(registry_path=REGISTRY)
    errors += pol.validate_model_manifest(check_disk=check_disk, root=ROOT)
    prov = {a["relative_path"]: a for a in (C.load_json(PROVENANCE) or {}).get("assets") or []}
    deps = {m["id"]: m for m in (C.load_json(DEPS) or {}).get("models") or []}
    for mid in pol.model_ids():
        m = pol.registry_model(mid)
        ck = m.get("checkpoint") or {}
        if ck.get("location") == "REPOSITORY" and ck.get("sha256"):
            a = prov.get(ck.get("path"))
            if a is None:
                errors.append("%s: checkpoint not in the provenance registry" % mid)
            elif a["sha256"] != ck["sha256"] or a["size_bytes"] != ck.get("size_bytes"):
                errors.append("%s: checkpoint hash/size differs from the provenance registry" % mid)
        approved = m.get("packaging_decision") == "PACKAGE_APPROVED"
        if m.get("tier") == MP.CORE_TIER and not approved:
            pass                                    # reported by the release check
        for dep in deps.values():
            if ck.get("path") and ck.get("path") in (dep.get("checkpoint_paths") or []):
                if (dep.get("packaging") == "PACKAGED_APPROVED") != approved:
                    errors.append("%s: packaging approval disagrees with %s in model_training_dependencies.json"
                                  % (mid, dep["id"]))
                if dep.get("commercial_use") == "COMMERCIAL_USE_BLOCKED" and \
                        m.get("commercial_status") != "COMMERCIAL_USE_BLOCKED":
                    errors.append("%s: commercially blocked in the dependency record but %s here"
                                  % (mid, m.get("commercial_status")))
    return errors


# ------------------------------------------------------------------ dependency lock
def check_dependency_lock() -> list:
    errors = []
    lk = _lock()
    pins = lk["pins"]
    for s in lk["unpinned"]:
        errors.append("runtime lock line not pinned with ==: %s" % s)
    approved = MP.ModelPackagingPolicy(registry_path=REGISTRY).get_approved_runtime_models()
    for name in sorted(pins):
        if name in NEVER_IN_RUNTIME:
            errors.append("development/training/data-collection package in the runtime lock: %s" % name)
        if name in INFERENCE_ONLY and not approved:
            errors.append("model-inference package in the runtime lock while no model is approved: %s" % name)
    allow = C.load_json(ALLOWLIST) or {}
    entries = [e["path"] for e in (allow.get("runtime_source") or {}).get("entry_points") or []]
    res = SC.closure(ROOT, entries)
    std = set(getattr(sys, "stdlib_module_names", ()))
    # repository-local top-level names: any top-level folder or module of the repository
    local = {os.path.splitext(n)[0] for n in os.listdir(ROOT)
             if os.path.isdir(os.path.join(ROOT, n)) or n.endswith(".py")}
    for top in sorted(res["third_party"]):
        if top in std or top.startswith("_") or top in local:
            continue
        if top in MODEL_IMPORTS:
            continue                                # model loaders import these lazily
        dist = _canon(DIST_OF.get(top, top))
        if dist not in pins:
            errors.append("imported by packaged code but not in the runtime lock: %s (%s)" % (top, dist))
    df = open(DOCKERFILE, encoding="utf-8").read()
    if "requirements/runtime.lock.txt" not in df or "inference.lock.txt" in df.split("FROM")[1]:
        errors.append("the Dockerfile does not install requirements/runtime.lock.txt (only)")
    m = re.search(r"python:(\d+\.\d+\.\d+)-slim[\w-]*@sha256:[0-9a-f]{64}", df)
    if not m:
        errors.append("the Dockerfile base image is not pinned to a patch release and digest")
    else:
        head = open(LOCK, encoding="utf-8").read(400)
        if "Python %s" % m.group(1) not in head:
            errors.append("the lock was not generated on the image's CPython %s" % m.group(1))
    return errors


# ------------------------------------------------------------------ production flags
def _flag_files() -> list:
    """The production flag files are listed in the baseline record itself (packaging/production_flags_baseline.json),
    so this script names none of them; adding a flag file is a deliberate baseline change."""
    return sorted(((C.load_json(FLAG_BASELINE) or {}).get("files") or {}).keys())


RESEARCH_GLOB = "config/*research*.json"


def _research_files() -> list:
    return sorted(glob.glob(os.path.join(ROOT, "config", "*research*.json")))


def check_production_flags(write_baseline: bool) -> list:
    """Research configs are matched by glob and recorded by CONTENT hash only: their names must
    not appear in a config record (their isolation tests scan config/ for any reference)."""
    errors = []
    current = {}
    names = _flag_files()
    if not names:
        return ["production flag baseline missing or empty: packaging/production_flags_baseline.json"]
    for rel in names:
        p = os.path.join(ROOT, rel)
        current[rel] = C.sha256_file(p) if os.path.isfile(p) else None
    research = sorted(C.sha256_file(p) for p in _research_files())
    if write_baseline:
        C.write_json(FLAG_BASELINE, {
            "schema": "production_flags_baseline/1",
            "rule": "The production flag files must stay byte-identical to these hashes. Changing a flag needs the "
                    "owner's explicit authorisation; then re-record this baseline in the same change.",
            "recorded_on": "2026-11-11", "recorded_against_commit": _git_head(), "files": current,
            "research_configs": {"glob": RESEARCH_GLOB, "content_sha256": research}})
        return []
    base_doc = C.load_json(FLAG_BASELINE) or {}
    base = base_doc.get("files") or {}
    if not base:
        return ["production flag baseline missing: packaging/production_flags_baseline.json"]
    for rel, h in base.items():
        if current.get(rel) != h:
            errors.append("production flag file changed since the baseline: %s" % rel)
    for rel in current:
        if rel not in base:
            errors.append("flag file not in the baseline: %s" % rel)
    if research != sorted((base_doc.get("research_configs") or {}).get("content_sha256") or []):
        errors.append("a research config (%s) changed, appeared or disappeared since the baseline" % RESEARCH_GLOB)
    for p in [os.path.join(ROOT, r) for r in names if r.endswith(".json")] + _research_files():
        if "contact_production_flags" in p:
            continue
        d = C.load_json(p) or {}
        if "enabled" in d and d["enabled"] is not False:
            errors.append("%s: enabled is %r, expected false" % (os.path.basename(p) if "research" not in p
                                                                 else RESEARCH_GLOB, d["enabled"]))
    flags = (C.load_json(os.path.join(ROOT, "config", "contact_production_flags.json")) or {}).get("flags") or {}
    for k, v in flags.items():
        if isinstance(v, bool) and v:
            errors.append("contact production flag %s is on" % k)
    try:
        from src.contact_events import rollout as RO
        state = RO.state().get("state")
        if state != "LEGACY_ALL_OFF":
            errors.append("contact rollout state is %s, expected LEGACY_ALL_OFF" % state)
    except Exception as exc:                                              # noqa: BLE001
        errors.append("contact rollout state could not be read: %s" % type(exc).__name__)
    return errors


def _git_head() -> str:
    try:
        return subprocess.run(["git", "-C", ROOT, "rev-parse", "HEAD"], capture_output=True, text=True,
                              timeout=30, check=True).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return "unknown"


# ------------------------------------------------------------------ legal approvals
def check_legal_approvals(release: bool) -> list:
    errors = []
    pol = MP.ModelPackagingPolicy(registry_path=REGISTRY)
    for mid in pol.model_ids():
        m = pol.registry_model(mid)
        if m.get("packaging_decision") == "PACKAGE_APPROVED" and mid not in pol.get_approved_runtime_models():
            errors.append("%s: PACKAGE_APPROVED without complete owner and legal approval records" % mid)
    if release:
        lic = C.load_json(LICENSING) or {}
        if lic.get("commercial_clearance") in (None, "NOT_CLEARED"):
            errors.append("project commercial clearance is %s (config/project_licensing.json)"
                          % lic.get("commercial_clearance"))
        avail = pol.runtime_availability(MP.PRODUCTION)
        if not avail["inference_available"]:
            errors.append("release: %s" % avail["summary"])
    return errors


# ------------------------------------------------------------------ SBOM
def build_sbom() -> dict:
    lk = _lock()
    lic = {_canon(d["distribution"]): d for d in ((C.load_json(COMPONENTS) or {}).get(
        "installed_environment") or {}).get("distributions") or []}
    df = open(DOCKERFILE, encoding="utf-8").read()
    base = re.search(r"(python:[\w.\-]+)@(sha256:[0-9a-f]{64})", df)
    comps = []
    for name, ver in sorted(lk["pins"].items()):
        c = {"type": "library", "bom-ref": "pypi:%s@%s" % (name, ver), "name": name, "version": ver,
             "purl": "pkg:pypi/%s@%s" % (name, ver)}
        rec = lic.get(name)
        if rec and rec.get("declared_licence"):
            c["licenses"] = [{"expression": rec["declared_licence"]}] if re.match(
                r"^[A-Za-z0-9.\-+ ()]+$", rec["declared_licence"]) else [{"license": {"name": rec["declared_licence"]}}]
        else:
            c["licenses"] = [{"license": {"name": "NOASSERTION"}}]
        comps.append(c)
    if base:
        comps.append({"type": "container", "bom-ref": "base-image", "name": base.group(1),
                      "version": base.group(2), "purl": "pkg:docker/library/%s?digest=%s" % (
                          base.group(1).replace(":", "@", 1), base.group(2))})
    pol = MP.ModelPackagingPolicy(registry_path=REGISTRY)
    for mid in pol.get_approved_runtime_models():
        ck = pol.registry_model(mid).get("checkpoint") or {}
        comps.append({"type": "machine-learning-model", "bom-ref": mid, "name": mid,
                      "hashes": [{"alg": "SHA-256", "content": ck.get("sha256")}]})
    lock_hash = C.sha256_file(LOCK)
    man = os.path.join(ROOT, "packaging", "PACKAGING_MANIFEST.json")
    return {"bomFormat": "CycloneDX", "specVersion": "1.5",
            "serialNumber": "urn:uuid:%s" % uuid.uuid5(uuid.NAMESPACE_URL, "badminton-ai-coach:" + lock_hash),
            "version": 1,
            "metadata": {"component": {"type": "application", "bom-ref": "app", "name": "badminton-ai-coach",
                                       "version": _git_head()},
                         "properties": [{"name": "runtime_lock_sha256", "value": lock_hash},
                                        {"name": "packaging_manifest_sha256",
                                         "value": C.sha256_file(man) if os.path.isfile(man) else ""},
                                        {"name": "packaged_models", "value": str(len(pol.get_approved_runtime_models()))},
                                        {"name": "generator", "value": "scripts/check_release_readiness.py sbom"}]},
            "components": comps,
            "dependencies": [{"ref": "app", "dependsOn": [c["bom-ref"] for c in comps]}]}


def check_sbom(out: str) -> list:
    sbom = build_sbom()
    pins = _lock()["pins"]
    names = {c["name"] for c in sbom["components"] if c["type"] == "library"}
    errors = ["SBOM misses lock entry %s" % n for n in sorted(set(pins) - names)]
    if not any(c["type"] == "container" for c in sbom["components"]):
        errors.append("SBOM has no base image component")
    if out:
        C.write_json(out, sbom)
    no_licence = sum(1 for c in sbom["components"] if c["type"] == "library" and
                     c["licenses"][0].get("license", {}).get("name") == "NOASSERTION")
    print("sbom: %d components (%d libraries, %d without a recorded licence)" % (
        len(sbom["components"]), len(names), no_licence))
    return errors


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("check", choices=["model-registry", "dependency-lock", "production-flags",
                                      "legal-approvals", "sbom"])
    ap.add_argument("--check-disk", action="store_true")
    ap.add_argument("--write-baseline", action="store_true")
    ap.add_argument("--release", action="store_true")
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if a.check == "model-registry":
        errs = check_model_registry(a.check_disk)
    elif a.check == "dependency-lock":
        errs = check_dependency_lock()
    elif a.check == "production-flags":
        errs = check_production_flags(a.write_baseline)
    elif a.check == "legal-approvals":
        errs = check_legal_approvals(a.release)
    else:
        errs = check_sbom(a.out)
    for e in errs:
        print("  ERROR", e)
    print("%s: %s" % (a.check, "PASS" if not errs else "FAIL (%d)" % len(errs)))
    return 0 if not errs else 1


if __name__ == "__main__":
    raise SystemExit(main())
