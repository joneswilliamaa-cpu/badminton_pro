"""
Model packaging policy: the one place that decides whether a model may be packaged or loaded
in a deployment mode (config/runtime_model_registry.json). Standard library only, so CI, the
Docker build and the runtime guard can use it without the ML stack.

    P = ModelPackagingPolicy()                       # registry + mode from the environment
    P.get_model_status("rt.contact-detector")        # the registry decision, with its evidence
    P.assert_packaging_allowed(model_id, "commercial_production")   # raises PackagingRefused
    P.assert_load_allowed(model_id, path, mode)      # + sha256 of the file on disk
    P.get_approved_runtime_models()                  # PACKAGE_APPROVED and fully approved
    P.validate_model_manifest()                      # schema + evidence problems ([] = valid)
    P.runtime_availability(mode)                     # what the app may run, per role

DEPLOYMENT MODES (env BADMINTON_DEPLOYMENT_MODE)
    development            local work. Research models within their recorded scope. Nothing
                           here changes how the existing loaders behave.
    evaluation             only models whose `permitted_modes` include "evaluation", matched by
                           sha256. Never implies commercial clearance.
    commercial_production  only PACKAGE_APPROVED models with both approval records and a
                           matching sha256. Everything else is refused; there is no fallback.
    An unset variable means development. ANY other value is treated as commercial_production
    (fail closed): a typo must never relax the policy.

A status is never inferred from a file name. A file is identified by its sha256; an unknown
hash is UNKNOWN_MODEL and is refused outside development.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
from typing import Any, Dict, List, Optional

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
REGISTRY = os.path.join(ROOT, "config", "runtime_model_registry.json")
ENV_MODE = "BADMINTON_DEPLOYMENT_MODE"

DEVELOPMENT, EVALUATION, PRODUCTION = "development", "evaluation", "commercial_production"
MODES = (DEVELOPMENT, EVALUATION, PRODUCTION)
STATUSES = ("PACKAGE_APPROVED", "RESEARCH_ONLY", "REPLACEMENT_REQUIRED", "BLOCKED", "PENDING_EVIDENCE")
CORE_TIER = "CORE_DEFAULT_ON"
REQUIRED_FIELDS = ("model_id", "tier", "role", "architecture", "framework", "checkpoint", "loader",
                   "training", "dataset_licence_evidence", "source_footage_provenance",
                   "redistribution_permission", "commercial_use_permission", "packaging_decision",
                   "commercial_status", "permitted_modes", "decision", "approvals", "evidence_refs")
APPROVAL_FIELDS = ("approved_by", "approved_on", "statement", "evidence")
ID_RX = re.compile(r"^(rt|cond)\.[a-z0-9][a-z0-9.\-]*$")
SHA_RX = re.compile(r"^[0-9a-f]{64}$")
ABS_WIN = re.compile(r"^[A-Za-z]:[\\/]|\\\\|^/(home|Users|mnt|root)/")


class PolicyError(Exception):
    """Base class: every refusal carries a machine-readable code."""

    def __init__(self, code: str, message: str):
        super().__init__("%s: %s" % (code, message))
        self.code = code


class UnknownModel(PolicyError):
    pass


class PackagingRefused(PolicyError):
    pass


def resolve_mode(value: Optional[str] = None) -> str:
    """The deployment mode. Unset -> development; unknown -> commercial_production."""
    v = os.environ.get(ENV_MODE) if value is None else value
    if v is None or v == "":
        return DEVELOPMENT
    v = str(v).strip().lower()
    return v if v in MODES else PRODUCTION


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 22), b""):
            h.update(block)
    return h.hexdigest()


def _approval_ok(rec: Any) -> bool:
    return isinstance(rec, dict) and all(isinstance(rec.get(k), str) and rec.get(k).strip()
                                         for k in APPROVAL_FIELDS)


class ModelPackagingPolicy:
    def __init__(self, registry_path: Optional[str] = None, registry: Optional[dict] = None,
                 mode: Optional[str] = None):
        self.registry_path = registry_path or REGISTRY
        if registry is None:
            try:
                with open(self.registry_path, encoding="utf-8") as fh:
                    registry = json.load(fh)
            except (OSError, ValueError) as exc:
                # no readable registry: an empty one, so every model is unknown (fail closed)
                registry = {"schema": None, "models": [], "load_error": str(exc)}
        self.registry = registry
        self.mode = resolve_mode(mode)
        self._by_id: Dict[str, dict] = {}
        for m in registry.get("models") or []:
            if isinstance(m, dict) and isinstance(m.get("model_id"), str):
                self._by_id.setdefault(m["model_id"], m)

    # ----------------------------------------------------------- lookups
    def model_ids(self) -> List[str]:
        return list(self._by_id)

    def _model(self, model_id: str) -> dict:
        m = self._by_id.get(model_id)
        if m is None:
            raise UnknownModel("UNKNOWN_MODEL", "%r is not in the runtime model registry" % model_id)
        return m

    def registry_model(self, model_id: str) -> dict:
        """The raw registry entry (a copy is not taken: callers must not modify it)."""
        return self._model(model_id)

    def get_model_status(self, model_id: str) -> Dict[str, Any]:
        m = self._model(model_id)
        d = m.get("decision") or {}
        return {"model_id": model_id, "tier": m.get("tier"), "role": m.get("role"),
                "packaging_decision": m.get("packaging_decision"),
                "commercial_status": m.get("commercial_status"),
                "permitted_modes": list(m.get("permitted_modes") or []),
                "checkpoint_sha256": (m.get("checkpoint") or {}).get("sha256"),
                "fully_approved": self._fully_approved(m),
                "missing_evidence": list(d.get("missing_evidence") or []),
                "required_action": d.get("required_action"),
                "approval_role": d.get("approval_role")}

    def model_for_sha256(self, sha: str) -> Optional[str]:
        for mid, m in self._by_id.items():
            ck = m.get("checkpoint") or {}
            hashes = {ck.get("sha256")} | {f.get("sha256") for f in (ck.get("files") or {}).values()
                                           if isinstance(f, dict)}
            if sha in hashes:
                return mid
        return None

    # ----------------------------------------------------------- decisions
    def _fully_approved(self, m: dict) -> bool:
        ap = m.get("approvals") or {}
        sha = (m.get("checkpoint") or {}).get("sha256")
        lic = m.get("dataset_licence_evidence")
        return (m.get("packaging_decision") == "PACKAGE_APPROVED"
                and _approval_ok(ap.get("owner_approval")) and _approval_ok(ap.get("legal_approval"))
                and isinstance(sha, str) and SHA_RX.match(sha) is not None
                and ap.get("approved_checkpoint_sha256") == sha
                and isinstance(lic, dict) and bool(lic))

    def assert_packaging_allowed(self, model_id: str, deployment_mode: Optional[str] = None) -> Dict[str, Any]:
        """Raises PackagingRefused unless the model may be used in this mode."""
        mode = resolve_mode(deployment_mode) if deployment_mode is not None else self.mode
        m = self._model(model_id)
        status = m.get("packaging_decision")
        if status not in STATUSES:
            raise PackagingRefused("INVALID_STATUS", "%s has status %r" % (model_id, status))
        if mode == PRODUCTION:
            if status != "PACKAGE_APPROVED":
                raise PackagingRefused("NOT_PACKAGE_APPROVED",
                                       "%s is %s; commercial_production loads only PACKAGE_APPROVED models"
                                       % (model_id, status))
            if not self._fully_approved(m):
                raise PackagingRefused("APPROVAL_RECORD_INCOMPLETE",
                                       "%s is marked PACKAGE_APPROVED without both approval records, licence "
                                       "evidence and an approved sha256" % model_id)
        elif mode == EVALUATION:
            if EVALUATION not in (m.get("permitted_modes") or []):
                raise PackagingRefused("NOT_PERMITTED_FOR_EVALUATION", "%s (%s)" % (model_id, status))
        else:
            dev_ok = DEVELOPMENT in (m.get("permitted_modes") or []) or status == "PACKAGE_APPROVED"
            if status == "BLOCKED" or not dev_ok:
                raise PackagingRefused("NOT_PERMITTED_FOR_DEVELOPMENT", "%s (%s)" % (model_id, status))
        return {"model_id": model_id, "mode": mode, "allowed": True, "packaging_decision": status}

    def assert_load_allowed(self, model_id: str, path: str, deployment_mode: Optional[str] = None,
                            verify_hash: Optional[bool] = None) -> Dict[str, Any]:
        """Packaging check plus the file itself: present, and (outside development, or when asked)
        hashing to the registered sha256. A missing or mismatched file fails closed."""
        mode = resolve_mode(deployment_mode) if deployment_mode is not None else self.mode
        out = self.assert_packaging_allowed(model_id, mode)
        if verify_hash is None:
            verify_hash = mode != DEVELOPMENT
        if not os.path.isfile(path):
            raise PackagingRefused("CHECKPOINT_MISSING", "%s: no file at the expected location" % model_id)
        if verify_hash:
            m = self._model(model_id)
            ck = m.get("checkpoint") or {}
            want = {ck.get("sha256")} | {f.get("sha256") for f in (ck.get("files") or {}).values()
                                         if isinstance(f, dict)}
            want.discard(None)
            got = sha256_file(path)
            if not want or got not in want:
                raise PackagingRefused("HASH_MISMATCH", "%s: file sha256 %s... is not the registered one"
                                       % (model_id, got[:12]))
            out["sha256"] = got
        return out

    def get_approved_runtime_models(self) -> List[str]:
        return [mid for mid, m in self._by_id.items() if self._fully_approved(m)]

    def runtime_availability(self, deployment_mode: Optional[str] = None) -> Dict[str, Any]:
        """Per role: may the app run it in this mode? Used for the explicit 'inference
        unavailable' status. Does not open any file."""
        mode = resolve_mode(deployment_mode) if deployment_mode is not None else self.mode
        rows = []
        for mid, m in self._by_id.items():
            try:
                self.assert_packaging_allowed(mid, mode)
                allowed, why = True, None
            except PolicyError as exc:
                allowed, why = False, exc.code
            rows.append({"model_id": mid, "tier": m.get("tier"), "role": m.get("role"),
                         "packaging_decision": m.get("packaging_decision"), "allowed": allowed,
                         "refusal": why})
        core = [r for r in rows if r["tier"] == CORE_TIER]
        n_ok = sum(r["allowed"] for r in core)
        return {"mode": mode, "core_roles": len(core), "core_roles_allowed": n_ok,
                "inference_available": bool(core) and n_ok == len(core),
                "summary": ("inference unavailable: %d of %d core model roles are permitted in %s"
                            % (n_ok, len(core), mode)) if n_ok < len(core) or not core else
                           "all %d core model roles permitted in %s" % (len(core), mode),
                "models": rows}

    # ----------------------------------------------------------- validation
    def validate_model_manifest(self, check_disk: bool = False, root: Optional[str] = None,
                                expected_core_roles: int = 7) -> List[str]:
        """Every problem found; [] means valid. Schema, completeness, evidence and approvals."""
        root = root or ROOT
        reg = self.registry
        problems: List[str] = []
        if reg.get("schema") != "runtime_model_registry/1":
            problems.append("registry schema is %r, expected runtime_model_registry/1" % reg.get("schema"))
        models = reg.get("models")
        if not isinstance(models, list) or not models:
            return problems + ["registry has no models"]
        seen = set()
        for i, m in enumerate(models):
            mid = m.get("model_id") if isinstance(m, dict) else None
            tag = mid or "models[%d]" % i
            if not isinstance(m, dict):
                problems.append("%s: not an object" % tag)
                continue
            if mid in seen:
                problems.append("%s: duplicate model_id" % tag)
            seen.add(mid)
            if not isinstance(mid, str) or not ID_RX.match(mid):
                problems.append("%s: model_id must match %s" % (tag, ID_RX.pattern))
            for f in REQUIRED_FIELDS:
                if f not in m:
                    problems.append("%s: missing field %s" % (tag, f))
            st = m.get("packaging_decision")
            if st not in STATUSES:
                problems.append("%s: invalid packaging_decision %r" % (tag, st))
            for md in m.get("permitted_modes") or []:
                if md not in MODES:
                    problems.append("%s: invalid permitted mode %r" % (tag, md))
            if PRODUCTION in (m.get("permitted_modes") or []):
                problems.append("%s: commercial_production is never listed; it follows PACKAGE_APPROVED" % tag)
            tr = m.get("training") or {}
            if not isinstance(tr, dict) or "lineage" not in tr:
                problems.append("%s: training lineage missing (provenance)" % tag)
            if not m.get("source_footage_provenance"):
                problems.append("%s: source_footage_provenance missing" % tag)
            if not m.get("evidence_refs"):
                problems.append("%s: no evidence references" % tag)
            ck = m.get("checkpoint") or {}
            p = ck.get("path")
            if isinstance(p, str) and ABS_WIN.search(p):
                problems.append("%s: checkpoint path is an absolute local path" % tag)
            if isinstance(p, str) and any(c in p for c in "*?["):
                problems.append("%s: wildcard checkpoint path" % tag)
            if ck.get("location") == "REPOSITORY" and ck.get("sha256") is not None and \
                    not SHA_RX.match(str(ck.get("sha256"))):
                problems.append("%s: malformed sha256" % tag)
            if st == "PACKAGE_APPROVED":
                if not isinstance(m.get("dataset_licence_evidence"), dict) or not m.get("dataset_licence_evidence"):
                    problems.append("%s: PACKAGE_APPROVED without licence evidence" % tag)
                if not self._fully_approved(m):
                    problems.append("%s: PACKAGE_APPROVED without both approval records and a matching "
                                    "approved sha256" % tag)
                if m.get("commercial_status") != "COMMERCIAL_USE_APPROVED":
                    problems.append("%s: PACKAGE_APPROVED but commercial_status is %r" % (tag, m.get("commercial_status")))
            if m.get("commercial_status") == "COMMERCIAL_USE_APPROVED" and st != "PACKAGE_APPROVED":
                problems.append("%s: commercial approval without PACKAGE_APPROVED" % tag)
            if check_disk and ck.get("location") == "REPOSITORY" and isinstance(p, str) and \
                    ck.get("sha256") and os.path.isfile(os.path.join(root, p)):
                if sha256_file(os.path.join(root, p)) != ck["sha256"]:
                    problems.append("%s: checkpoint on disk does not match the registered sha256" % tag)
            if check_disk and ck.get("location") == "REPOSITORY" and isinstance(p, str) and \
                    ck.get("sha256") and not os.path.exists(os.path.join(root, p)):
                problems.append("%s: registered checkpoint missing on disk" % tag)
        core = [m for m in models if isinstance(m, dict) and m.get("tier") == CORE_TIER]
        if expected_core_roles is not None and len(core) != expected_core_roles:
            problems.append("core runtime roles: %d registered, %d expected - report the discrepancy, do not "
                            "force the count" % (len(core), expected_core_roles))
        return problems
