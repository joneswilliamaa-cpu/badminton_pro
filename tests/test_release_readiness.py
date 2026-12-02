"""
Release readiness: the runtime model registry, the packaging policy, the runtime model guard, the
closure-based Docker context, the image audit's required counts, the dependency lock and the
release gate's new checks. Every check is shown to PASS on good input and to FAIL on bad input.

Synthetic registries and files only; the real registry is read, never written. The guard is
exercised in child processes (an installed audit hook cannot be removed).
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import subprocess
import sys
import textwrap

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

from src.asset_governance import common as C                    # noqa: E402
from src.asset_governance import docker_context as D            # noqa: E402
from src.asset_governance import image_audit as A               # noqa: E402
from src.asset_governance import model_policy as MP             # noqa: E402
from src.asset_governance import source_closure as SC           # noqa: E402

REGISTRY = os.path.join(ROOT, "config", "runtime_model_registry.json")
ALLOW = os.path.join(ROOT, "config", "docker_packaging_allowlist.json")
CORE = ["rt.person-detector", "rt.racket-detector", "rt.shuttle-detector", "rt.court-keypoints",
        "rt.pose-vitpose-b", "rt.contact-detector", "rt.stroke-classifier"]
APPROVAL = {"approved_by": "owner-id", "approved_on": "2026-11-11", "statement": "approved",
            "evidence": "docs/legal/x.md"}


def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _model(mid="rt.thing", status="PENDING_EVIDENCE", sha=None, modes=("development", "evaluation"),
           tier="CORE_DEFAULT_ON", approved=False):
    m = {"model_id": mid, "tier": tier, "role": "test role", "architecture": "a", "framework": "f",
         "checkpoint": {"location": "REPOSITORY", "path": "w/%s.pt" % mid, "sha256": sha, "size_bytes": 3},
         "loader": {"module": "x.py", "entry": "load"},
         "training": {"lineage": "checkpoint -> data"}, "dataset_licence_evidence": {"d": "CC BY 4.0, verified"},
         "source_footage_provenance": "FIRST_PARTY", "redistribution_permission": "x",
         "commercial_use_permission": "x", "packaging_decision": status,
         "commercial_status": "COMMERCIAL_USE_APPROVED" if status == "PACKAGE_APPROVED" else "COMMERCIAL_USE_BLOCKED",
         "permitted_modes": list(modes), "decision": {"missing_evidence": [], "required_action": "-", "approval_role": "owner"},
         "approvals": {"owner_approval": None, "legal_approval": None, "approved_checkpoint_sha256": None},
         "evidence_refs": ["config/x.json"]}
    if approved:
        m["approvals"] = {"owner_approval": dict(APPROVAL), "legal_approval": dict(APPROVAL),
                          "approved_checkpoint_sha256": sha}
    return m


def _registry(models, core=None):
    return {"schema": "runtime_model_registry/1", "models": models}


# ===================================================================== model registry
def test_01_the_real_registry_is_complete_valid_and_approves_nothing():
    pol = MP.ModelPackagingPolicy()
    assert pol.validate_model_manifest() == []
    assert pol.validate_model_manifest(check_disk=True) == []          # hashes on disk, where present
    core = [m for m in pol.model_ids() if pol.registry_model(m)["tier"] == MP.CORE_TIER]
    assert sorted(core) == sorted(CORE)                                 # the seven roles, by stable id
    assert len(pol.model_ids()) > 7                                     # conditional roles listed too
    assert pol.get_approved_runtime_models() == []
    for mid in ("rt.contact-detector", "rt.stroke-classifier", "rt.court-keypoints"):
        st = pol.get_model_status(mid)
        assert st["packaging_decision"] == "REPLACEMENT_REQUIRED" and st["commercial_status"] == "COMMERCIAL_USE_BLOCKED"
    for mid in ("rt.person-detector", "rt.racket-detector", "rt.shuttle-detector"):
        assert pol.get_model_status(mid)["packaging_decision"] == "PENDING_EVIDENCE"
    # the registry's repository hashes are the provenance registry's hashes for the same files
    prov = {a["relative_path"]: a for a in C.load_json(os.path.join(ROOT, "config", "dataset_provenance.json"))["assets"]}
    for mid in CORE:
        ck = pol.registry_model(mid)["checkpoint"]
        if ck["location"] == "REPOSITORY":
            assert prov[ck["path"]]["sha256"] == ck["sha256"], mid


def test_02_a_role_count_discrepancy_is_reported_not_forced():
    reg = copy.deepcopy(C.load_json(REGISTRY))
    reg["models"] = [m for m in reg["models"] if m["model_id"] != "rt.pose-vitpose-b"]
    probs = MP.ModelPackagingPolicy(registry=reg).validate_model_manifest()
    assert any("core runtime roles: 6 registered, 7 expected" in p for p in probs), probs


def test_03_duplicates_missing_provenance_invalid_status_and_unknown_models_are_rejected():
    good = _model("rt.a")
    assert MP.ModelPackagingPolicy(registry=_registry([good])).validate_model_manifest(expected_core_roles=1) == []
    assert any("duplicate model_id" in p for p in MP.ModelPackagingPolicy(
        registry=_registry([good, copy.deepcopy(good)])).validate_model_manifest(expected_core_roles=None))
    bad = copy.deepcopy(good)
    del bad["training"]["lineage"]
    bad["source_footage_provenance"] = ""
    probs = MP.ModelPackagingPolicy(registry=_registry([bad])).validate_model_manifest(expected_core_roles=1)
    assert any("lineage missing" in p for p in probs) and any("source_footage_provenance" in p for p in probs)
    bad = _model("rt.a", status="APPROVED")                       # not a status of the vocabulary
    assert any("invalid packaging_decision" in p for p in
               MP.ModelPackagingPolicy(registry=_registry([bad])).validate_model_manifest(expected_core_roles=1))
    with pytest.raises(MP.PackagingRefused) as e:
        MP.ModelPackagingPolicy(registry=_registry([bad])).assert_packaging_allowed("rt.a", "development")
    assert e.value.code == "INVALID_STATUS"
    with pytest.raises(MP.UnknownModel):
        MP.ModelPackagingPolicy().assert_packaging_allowed("rt.no-such-model", "development")
    # an absolute local path or a wildcard checkpoint is a registry defect
    bad = _model("rt.a")
    bad["checkpoint"]["path"] = "C:\\Users\\someone\\w.pt"
    assert any("absolute local path" in p for p in MP.ModelPackagingPolicy(
        registry=_registry([bad])).validate_model_manifest(expected_core_roles=1))
    bad["checkpoint"]["path"] = "runs/*/best.pt"
    assert any("wildcard" in p for p in MP.ModelPackagingPolicy(
        registry=_registry([bad])).validate_model_manifest(expected_core_roles=1))


def test_04_commercial_packaging_needs_licence_evidence_and_both_approvals(tmp_path):
    w = tmp_path / "w.pt"
    w.write_bytes(b"abc")
    m = _model("rt.a", status="PACKAGE_APPROVED", sha=_sha(b"abc"), approved=True)
    pol = MP.ModelPackagingPolicy(registry=_registry([m]))
    assert pol.validate_model_manifest(expected_core_roles=1) == []
    assert pol.assert_load_allowed("rt.a", str(w), "commercial_production")["sha256"] == _sha(b"abc")
    assert pol.get_approved_runtime_models() == ["rt.a"]
    for breaker in ("licence", "legal", "owner", "sha"):
        b = copy.deepcopy(m)
        if breaker == "licence":
            b["dataset_licence_evidence"] = {}
        elif breaker == "legal":
            b["approvals"]["legal_approval"] = None
        elif breaker == "owner":
            b["approvals"]["owner_approval"] = {"approved_by": "x"}          # incomplete record
        else:
            b["approvals"]["approved_checkpoint_sha256"] = _sha(b"other")
        p = MP.ModelPackagingPolicy(registry=_registry([b]))
        assert p.validate_model_manifest(expected_core_roles=1), breaker
        with pytest.raises(MP.PackagingRefused) as e:
            p.assert_packaging_allowed("rt.a", "commercial_production")
        assert e.value.code == "APPROVAL_RECORD_INCOMPLETE", breaker
        assert p.get_approved_runtime_models() == []


def test_05_hash_mismatch_and_missing_checkpoints_fail_closed(tmp_path):
    w = tmp_path / "w.pt"
    w.write_bytes(b"tampered")
    m = _model("rt.a", status="PACKAGE_APPROVED", sha=_sha(b"abc"), approved=True)
    pol = MP.ModelPackagingPolicy(registry=_registry([m]))
    with pytest.raises(MP.PackagingRefused) as e:
        pol.assert_load_allowed("rt.a", str(w), "commercial_production")
    assert e.value.code == "HASH_MISMATCH"
    with pytest.raises(MP.PackagingRefused) as e:
        pol.assert_load_allowed("rt.a", str(tmp_path / "absent.pt"), "commercial_production")
    assert e.value.code == "CHECKPOINT_MISSING"
    # evaluation verifies the hash too; development does not (today's behaviour is unchanged)
    ev = _model("rt.a", status="RESEARCH_ONLY", sha=_sha(b"abc"))
    pol = MP.ModelPackagingPolicy(registry=_registry([ev]))
    with pytest.raises(MP.PackagingRefused):
        pol.assert_load_allowed("rt.a", str(w), "evaluation")
    assert pol.assert_load_allowed("rt.a", str(w), "development")["allowed"]
    # the disk check of the manifest catches a changed file
    reg = _registry([dict(m, checkpoint=dict(m["checkpoint"], path="w.pt"))])
    assert any("does not match" in p for p in MP.ModelPackagingPolicy(registry=reg).validate_model_manifest(
        check_disk=True, root=str(tmp_path), expected_core_roles=1))


# ===================================================================== packaging policy
def test_06_blocked_research_replacement_and_pending_models_never_reach_production():
    models = [_model("rt.blocked", "BLOCKED", modes=()), _model("rt.research", "RESEARCH_ONLY", modes=("development",)),
              _model("rt.replace", "REPLACEMENT_REQUIRED"), _model("rt.pending", "PENDING_EVIDENCE")]
    pol = MP.ModelPackagingPolicy(registry=_registry(models))
    for mid in ("rt.blocked", "rt.research", "rt.replace", "rt.pending"):
        with pytest.raises(MP.PackagingRefused) as e:
            pol.assert_packaging_allowed(mid, "commercial_production")
        assert e.value.code == "NOT_PACKAGE_APPROVED", mid
    with pytest.raises(MP.PackagingRefused):
        pol.assert_packaging_allowed("rt.blocked", "development")              # blocked everywhere
    with pytest.raises(MP.PackagingRefused):
        pol.assert_packaging_allowed("rt.research", "evaluation")              # outside its scope
    assert pol.assert_packaging_allowed("rt.research", "development")["allowed"]
    assert pol.assert_packaging_allowed("rt.replace", "evaluation")["allowed"]
    av = pol.runtime_availability("commercial_production")
    assert av["inference_available"] is False and av["core_roles_allowed"] == 0
    assert "inference unavailable" in av["summary"]


def test_07_the_deployment_mode_fails_closed():
    assert MP.resolve_mode("") == "development"
    assert MP.resolve_mode("evaluation") == "evaluation"
    for typo in ("prod", "production", "commercial", "Commercial-Production", "dev"):
        assert MP.resolve_mode(typo) == "commercial_production", typo
    real = MP.ModelPackagingPolicy(mode="commercial_production").runtime_availability()
    assert real["core_roles"] == 7 and real["core_roles_allowed"] == 0


def test_08_registry_status_never_comes_from_a_file_name():
    pol = MP.ModelPackagingPolicy()
    assert pol.model_for_sha256(_sha(b"a file called approved_best.pt")) is None
    contact = pol.registry_model("rt.contact-detector")["checkpoint"]["sha256"]
    assert pol.model_for_sha256(contact) == "rt.contact-detector"


# ===================================================================== runtime guard (child processes)
def _child(code: str, mode: str, tmp_path, registry=None) -> subprocess.CompletedProcess:
    env = dict(os.environ, BADMINTON_DEPLOYMENT_MODE=mode, MODEL_GUARD_QUIET="1",
               MODEL_GUARD_LOG=str(tmp_path / "guard.jsonl"), PYTHONUTF8="1")
    env.pop("PYTHONPATH", None)
    prog = textwrap.dedent("""
        import sys
        sys.path.insert(0, %r)
        from src.asset_governance import model_guard as MG, model_policy as MP
        MG.install(MP.resolve_mode(), %r, %r)
    """ % (ROOT, registry or REGISTRY, str(tmp_path / "guard.jsonl"))) + textwrap.dedent(code)
    return subprocess.run([sys.executable, "-c", prog], capture_output=True, text=True, env=env,
                          cwd=str(tmp_path), timeout=600)


def test_09_the_guard_refuses_unapproved_weights_and_never_falls_back(tmp_path):
    ok, other = tmp_path / "approved.pt", tmp_path / "other.pt"
    ok.write_bytes(b"approved weights")
    other.write_bytes(b"research weights")
    reg = tmp_path / "reg.json"
    reg.write_text(json.dumps(_registry([_model("rt.a", "PACKAGE_APPROVED", sha=_sha(b"approved weights"),
                                                approved=True)])))
    code = """
        out = []
        for p in ("approved.pt", "other.pt"):
            try:
                open(p, "rb").read(); out.append("OPEN")
            except PermissionError as e:
                out.append("REFUSED" if "MODEL_PACKAGING_REFUSED" in str(e) else "OTHER")
        try:
            open("new.safetensors", "wb"); out.append("WRITE")
        except PermissionError:
            out.append("WRITE_REFUSED")
        open("notes.txt", "w").write("x"); out.append("TEXT_OK")
        print(",".join(out))
    """
    r = _child(code, "commercial_production", tmp_path, str(reg))
    assert r.returncode == 0, r.stderr[-800:]
    assert r.stdout.strip() == "OPEN,REFUSED,WRITE_REFUSED,TEXT_OK", r.stdout
    log = [json.loads(l) for l in open(tmp_path / "guard.jsonl", encoding="utf-8")]
    refused = [e for e in log if e["event"] == "MODEL_PACKAGING_REFUSED"]
    assert len(refused) == 2 and all("other.pt" not in json.dumps(e) for e in refused)   # hashes, no names
    # an unknown mode is production; development installs nothing
    r = _child(code, "typo-mode", tmp_path, str(reg))
    assert r.stdout.strip().startswith("OPEN,REFUSED")
    r = _child(code, "", tmp_path, str(reg))
    assert r.stdout.strip() == "OPEN,OPEN,WRITE,TEXT_OK"


def test_10_the_guard_closes_model_caches_and_local_model_servers(tmp_path):
    code = """
        import os, socket
        hf = os.path.join(os.path.expanduser("~"), ".cache", "huggingface", "hub", "probe-config.json")
        out = []
        try:
            open(hf, "rb"); out.append("CACHE_OPEN")
        except PermissionError:
            out.append("CACHE_REFUSED")
        except OSError:
            out.append("CACHE_OTHER")
        try:
            socket.create_connection(("127.0.0.1", 11434), timeout=1); out.append("OLLAMA_CONNECTED")
        except PermissionError:
            out.append("OLLAMA_REFUSED")
        except OSError:
            out.append("OLLAMA_OTHER")
        print(",".join(out), os.environ.get("HF_HUB_OFFLINE"))
    """
    r = _child(code, "commercial_production", tmp_path)
    assert r.stdout.split() == ["CACHE_REFUSED,OLLAMA_REFUSED", "1"], (r.stdout, r.stderr[-500:])


def test_11_inference_is_disabled_not_substituted_in_production(tmp_path):
    """The served loaders (whose files are hash-pinned and untouched) report an explicit error
    under the guard: the contact and stroke models are never loaded in commercial_production.
    Without torch (the CI job and the image install only the runtime lock) the test still runs:
    the loaders must then report an explicit error too, never a substitute model."""
    import importlib.util
    has_torch = importlib.util.find_spec("torch") is not None
    code = """
        from streamlit_app.services import contact_stroke_service as CSS
        b = CSS.ModelBundle().load()
        print("CONTACT", b.contact is None, "|", (b.contact_error or "")[:200])
        print("STROKE", b.stroke is None, "|", (b.stroke_error or "")[:200])
    """
    r = _child(code, "commercial_production", tmp_path)
    assert r.returncode == 0, r.stderr[-1500:]
    lines = dict(l.split(" ", 1) for l in r.stdout.strip().splitlines() if l.startswith(("CONTACT", "STROKE")))
    for k in ("CONTACT", "STROKE"):
        none, _, err = lines[k].partition(" | ")
        assert none == "True", lines
        assert err, "the refusal must be explicit"
        local = os.path.isfile(os.path.join(ROOT, "outputs", "contact_models", "contact_offline_h15_tcn_E_full.pt"))
        if local and has_torch:                       # the file is here: the GUARD refused it
            assert "MODEL_PACKAGING_REFUSED" in err, err
    # the same code in development mode still loads them (behaviour unchanged)
    r = _child(code, "", tmp_path)
    if has_torch and os.path.isfile(os.path.join(ROOT, "outputs", "contact_models",
                                                 "contact_offline_h15_tcn_E_full.pt")):
        assert "CONTACT False" in r.stdout, r.stdout + r.stderr[-800:]


def test_12_the_dashboard_starts_without_models_and_says_so(tmp_path):
    pytest.importorskip("streamlit")
    code = """
        import os
        from streamlit.testing.v1 import AppTest
        at = AppTest.from_file(os.path.join(%r, "streamlit_app", "dashboard", "app.py"), default_timeout=600)
        at.session_state["bd_section"] = "about"
        at.run()
        text = " ".join(str(w.value) for w in at.warning)
        print("EXC", len(at.exception), "UNAVAILABLE", "inference unavailable" in text)
    """ % ROOT
    r = _child(code, "commercial_production", tmp_path)
    assert "EXC 0 UNAVAILABLE True" in r.stdout, (r.stdout[-500:], r.stderr[-1500:])


def test_13_the_served_interfaces_are_unchanged():
    import ast
    want = {"src/contact/detect.py": ("ContactDetector", "load", ["cls", "checkpoint", "device"]),
            "src/stroke/stroke_inference.py": ("StrokeClassifier", "load", ["cls", "checkpoint", "device"])}
    for path, (cls, meth, args) in want.items():
        tree = ast.parse(open(os.path.join(ROOT, path), encoding="utf-8").read())
        c = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == cls)
        f = next(n for n in c.body if isinstance(n, ast.FunctionDef) and n.name == meth)
        assert [a.arg for a in f.args.args][:3] == args, path
    # the pinned served service is byte-identical (frozen external-validation fingerprint)
    sha = C.sha256_file(os.path.join(ROOT, "streamlit_app", "services", "contact_stroke_service.py"))
    assert sha.startswith("6aa2a68c0745b745")


# ===================================================================== Docker governance
def test_14_the_context_is_default_deny_and_has_no_source_wildcard():
    text = open(os.path.join(ROOT, ".dockerignore"), encoding="utf-8").read()
    lines = [l.strip() for l in text.splitlines() if l.strip() and not l.startswith("#")]
    assert lines[:2] == ["*", "**"]
    for l in lines:
        if l.startswith("!"):
            pat = l[1:]
            assert not (pat.endswith(".py") and any(c in pat for c in "*?[")), l      # no source wildcard
            assert pat not in ("**", "*", "**/*") and not pat.startswith("**/"), l
    rules = D.parse_dockerignore(text)
    for p in ("src/brand_new_module.py", "outputs/x.json", "dataset/a.jpg", "runs/w/best.pth",
              "models/m.pt", "config/footage_rights_declaration.json", ".env", ".git/config"):
        assert D.is_excluded(p, rules), p
    assert not D.is_excluded("streamlit_app/dashboard/app.py", rules)


def test_15_the_manifest_equals_the_resolved_context_and_the_closure():
    included, _l, _n = D.resolve_context(ROOT)
    man = C.load_json(os.path.join(ROOT, "packaging", "PACKAGING_MANIFEST.json"))
    assert sorted(f["path"] for f in man["files"]) == sorted(p for p in included if p != "packaging/PACKAGING_MANIFEST.json")
    for f in man["files"]:
        assert C.sha256_file(os.path.join(ROOT, f["path"])) == f["sha256"], f["path"]
    allow = C.load_json(ALLOW)
    errs, summ = D.source_closure_check(ROOT, allow, included)
    assert errs == [] and summ["extra"] == 0 and summ["missing"] == 0 and summ["research_only_files"] == 0
    # negative: a module missing from the context, an unreviewed dynamic load, an unreachable module
    some = next(p for p in included if p.startswith("streamlit_app/services/") and p.endswith(".py"))
    errs, _ = D.source_closure_check(ROOT, allow, [p for p in included if p != some])
    assert any("runtime source missing from the context: %s" % some in e for e in errs)
    a2 = copy.deepcopy(allow)
    a2["runtime_source"]["dynamic_load_sites"] = a2["runtime_source"]["dynamic_load_sites"][1:]
    errs, _ = D.source_closure_check(ROOT, a2, included)
    assert any("unreviewed dynamic load site" in e for e in errs)
    errs, _ = D.source_closure_check(ROOT, allow, list(included) + ["src/scoreboard/synthetic.py"])
    assert any("outside the runtime closure" in e for e in errs)
    # the path-loaded identity resolver is packaged (it was missing before 2026-11-11)
    assert "scripts/resolve_player_identity.py" in included


def test_16_private_records_and_registry_unapproved_checkpoints_are_rejected(tmp_path):
    ctx = tmp_path / "ctx"
    for rel, data in {"src/app.py": b"from src import mod\n", "src/mod.py": b"x = 1\n",
                      "config/footage_rights_declaration.json": b"{}\n",
                      "src/weights.py": b"\x80\x04weights", "LICENSE": b"L\n", "NOTICE": b"N\n"}.items():
        (ctx / rel).parent.mkdir(parents=True, exist_ok=True)
        (ctx / rel).write_bytes(data)
    (ctx / ".dockerignore").write_text("*\n**\n!src/app.py\n!src/mod.py\n!src/weights.py\n!LICENSE\n!NOTICE\n"
                                       "!config/footage_rights_declaration.json\n")
    allow = C.load_json(ALLOW)
    allow.update(include=["src/*.py", "config/*.json", "LICENSE", "NOTICE"], deny=["**/*.mp4"], required_files=[],
                 approved_checkpoints=[{"sha256": _sha(b"\x80\x04weights"), "model_id": "checkpoint:x"}])
    allow["runtime_source"] = dict(allow["runtime_source"], dynamic_load_sites=[],
                                   entry_points=[{"path": "src/app.py"}, {"path": "src/weights.py"}])
    ap = tmp_path / "allow.json"
    ap.write_text(json.dumps(allow))
    rp = tmp_path / "restricted.json"
    rp.write_text(json.dumps({"by_status": {"RESTRICTED_BROADCAST": []}}))
    deps = tmp_path / "deps.json"
    deps.write_text(json.dumps({"models": [{"id": "checkpoint:x", "packaging": "PACKAGED_APPROVED",
                                            "commercial_use": "APPROVED", "runtime_required": True}]}))
    reg = tmp_path / "reg.json"
    reg.write_text(json.dumps(_registry([_model("rt.x", "PENDING_EVIDENCE", sha=_sha(b"\x80\x04weights"))])))
    res = D.validate(str(ctx), str(ap), str(rp), str(deps), model_registry_path=str(reg), manifest_pending=True)
    assert any("private rights record in context: config/footage_rights_declaration.json" in e for e in res["errors"])
    assert any("not PACKAGE_APPROVED in the runtime model registry" in e for e in res["errors"])
    # positive: approve in the registry and drop the private record -> accepted
    reg.write_text(json.dumps(_registry([_model("rt.x", "PACKAGE_APPROVED", sha=_sha(b"\x80\x04weights"),
                                                approved=True)])))
    os.remove(ctx / "config/footage_rights_declaration.json")
    res = D.validate(str(ctx), str(ap), str(rp), str(deps), model_registry_path=str(reg), manifest_pending=True)
    assert not [e for e in res["errors"] if "registry" in e or "private" in e], res["errors"]


# ===================================================================== image audit
def _tar(path, layers, config=None):
    import audit_docker_image as AD
    AD.write_image_tar(path, layers, config=config)


def _manifest(files):
    return json.dumps({"schema": "packaging_manifest/1", "validation_ok": True,
                       "files": [{"path": p, "sha256": _sha(b), "size_bytes": len(b)} for p, b in files.items()]}).encode()


GOOD_CFG = {"config": {"User": "coach", "ExposedPorts": {"8502/tcp": {}}, "Healthcheck": {"Test": ["CMD", "x"]},
                       "Env": ["BADMINTON_DEPLOYMENT_MODE=commercial_production",
                               "PYTHONPATH=/app/packaging/runtime_guard"]}}


def test_17_the_image_audit_requires_every_count_zero_and_a_safe_config(tmp_path):
    rp = tmp_path / "restricted.json"
    rp.write_text(json.dumps({"by_status": {"RESTRICTED_BROADCAST": [], "UNKNOWN_PROVENANCE": []}}))
    app = {"src/app.py": b"x = 1\n"}
    layer = {"app/" + k: v for k, v in app.items()}
    layer["app/packaging/PACKAGING_MANIFEST.json"] = _manifest(app)
    clean = str(tmp_path / "clean.tar")
    _tar(clean, [layer], GOOD_CFG)
    r = A.audit(clean, str(rp), ALLOW, require_config=True)
    assert r["ok"] and r["required_counts_all_zero"], r["errors"]
    cases = {
        "research_only_code_files": ("src/stroke_alternatives/x.py", b"x = 1\n"),
        "private_rights_records": ("config/footage_rights_declaration.json", b"{}"),
        "credentials": ("config/keys.json", b'{"k": "-----BEGIN RSA PRIVATE KEY-----"}'),
        "unknown_provenance_media_files": ("static/photo.jpg", b"\xff\xd8\xff\xe0" + b"0" * 64),
    }
    for count, (rel, data) in cases.items():
        files = dict(app, **{rel: data})
        lay = {"app/" + k: v for k, v in files.items()}
        lay["app/packaging/PACKAGING_MANIFEST.json"] = _manifest(files)
        t = str(tmp_path / ("%s.tar" % count))
        _tar(t, [lay], GOOD_CFG)
        r = A.audit(t, str(rp), ALLOW, require_config=True)
        assert not r["ok"] and r["required_counts"][count] >= 1, (count, r["required_counts"])
    # the contributor and ownership registers name people: private records, never in an image
    allow = C.load_json(ALLOW)
    assert "docs/legal/DATASET_ATTRIBUTION.md" in allow["include"] and "docs/legal/*.md" not in allow["include"]
    for rel in ("docs/legal/CONTRIBUTOR_IP_REGISTER.md", "docs/legal/OWNERSHIP_DECISION_REGISTER.md"):
        assert rel in allow["private_records"], rel
        files = dict(app, **{rel: b"# register\n"})
        lay = {"app/" + k: v for k, v in files.items()}
        lay["app/packaging/PACKAGING_MANIFEST.json"] = _manifest(files)
        t = str(tmp_path / "register.tar")
        _tar(t, [lay], GOOD_CFG)
        r = A.audit(t, str(rp), ALLOW, require_config=True)
        assert not r["ok"] and r["required_counts"]["private_rights_records"] >= 1, (rel, r["required_counts"])
    for breaker, cfg in (("root", dict(GOOD_CFG["config"], User="")),
                         ("health", dict(GOOD_CFG["config"], Healthcheck=None)),
                         ("mode", dict(GOOD_CFG["config"], Env=["PYTHONPATH=/app/packaging/runtime_guard"])),
                         ("secret", dict(GOOD_CFG["config"], Env=GOOD_CFG["config"]["Env"] + ["HF_TOKEN=abcdef"]))):
        t = str(tmp_path / ("cfg_%s.tar" % breaker))
        _tar(t, [layer], {"config": cfg})
        assert not A.audit(t, str(rp), ALLOW, require_config=True)["ok"], breaker
    nocfg = str(tmp_path / "nocfg.tar")
    _tar(nocfg, [layer])
    assert not A.audit(nocfg, str(rp), ALLOW, require_config=True)["ok"]


def test_18_the_simulated_image_config_comes_from_the_dockerfile():
    import audit_docker_image as AD
    cfg = AD.dockerfile_config(os.path.join(ROOT, "Dockerfile"))["config"]
    assert A.config_checks({"config": cfg}) == []
    assert cfg["User"] == "coach" and "8502/tcp" in cfg["ExposedPorts"]
    assert "BADMINTON_DEPLOYMENT_MODE=commercial_production" in cfg["Env"]


# ===================================================================== dependencies and gate checks
def test_19_the_runtime_lock_is_minimal_pinned_and_complete(monkeypatch, tmp_path):
    import check_release_readiness as R
    assert R.check_dependency_lock() == []
    pins = R._lock()["pins"]
    assert "streamlit" in pins and "opencv-python-headless" in pins
    assert not {"torch", "transformers", "rfdetr", "easyocr", "pytest", "yt-dlp", "mlflow"} & set(pins)
    bad = tmp_path / "lock.txt"
    bad.write_text("# Python 3.13.14\n" + open(R.LOCK, encoding="utf-8").read()
                   + "torch==2.13.0\npytest==8.4.2\nnumpy>=2\n")
    monkeypatch.setattr(R, "LOCK", str(bad))
    errs = R.check_dependency_lock()
    assert any("model-inference package" in e and "torch" in e for e in errs)
    assert any("development/training" in e and "pytest" in e for e in errs)
    assert any("not pinned" in e for e in errs)
    short = tmp_path / "short.txt"
    short.write_text("# Python 3.13.14\nstreamlit==1.62.0\n")
    monkeypatch.setattr(R, "LOCK", str(short))
    assert any("not in the runtime lock" in e and "opencv" in e for e in R.check_dependency_lock())


def test_20_flags_and_approvals_are_checked_and_release_mode_fails_today(monkeypatch, tmp_path):
    import check_release_readiness as R
    assert R.check_production_flags(False) == []
    base = C.load_json(R.FLAG_BASELINE)
    tampered = copy.deepcopy(base)
    first = sorted(tampered["files"])[0]
    tampered["files"][first] = "0" * 64
    p = tmp_path / "baseline.json"
    p.write_text(json.dumps(tampered))
    monkeypatch.setattr(R, "FLAG_BASELINE", str(p))
    assert any("changed since the baseline" in e for e in R.check_production_flags(False))
    monkeypatch.undo()
    assert R.check_legal_approvals(False) == []
    rel = R.check_legal_approvals(True)
    assert any("NOT_CLEARED" in e for e in rel) and any("inference unavailable" in e for e in rel)
    sbom = R.build_sbom()
    assert sbom["bomFormat"] == "CycloneDX" and any(c["type"] == "container" for c in sbom["components"])
    assert R.check_sbom(None) == []


def test_21_the_new_code_never_names_isolated_research_components():
    """The isolation suites scan the repository for these names; the governance code must not
    trip them. The 2026-11-11 full runs failed twice on exactly this (first the four-player
    research names, then the adapter's name in a config JSON), so each scan is mirrored here with
    its own pattern, folders and file types. The patterns are assembled from fragments so this file
    does not match them itself."""
    import re
    sys.path.insert(0, os.path.join(ROOT, "tests"))
    import repo_layout as RL
    named = ["src", "streamlit_app", "scripts", "player_tracking", "tests", "config"]
    code = RL.code_tops()
    py_yaml, with_json = (".py", ".yaml", ".yml"), (".py", ".yaml", ".yml", ".json")
    j = "".join
    scans = [   # (pattern, folders scanned, file types)  from the isolation suite named in the comment
        (j([r"\bresearch_", r"(inference|features|rules)\b|four_player_stroke_", r"research\.json"]),
         code + ["tests"], with_json),                                      # four-player research
        (j([r"\bfour_player_stroke_", r"adapter\b"]), named, with_json),    # four-player adapter, test 14
        (j([r"\bresearch_court_side_", r"attribution\b|\bcourt_side_attribution_", r"experiment\b"]),
         code, with_json),                                                  # court-side attribution
        (j([r"\bcourt_side_", r"validation\b"]), code, py_yaml),            # court-side validation
        (j([r"\bcourtside", r"_viz\b"]), named[:4] + ["config"], with_json),  # COURTSIDE, test 13
        (j([r"\bsrc\.stroke_", r"bst\b|\bstroke_bst\s+", r"import\b|bst_stroke_", r"classifier\.json"]),
         named, py_yaml),                                                   # BST
        (j([r"\bsrc\.stroke_", r"doubles\b|\bstroke_doubles\s+", r"import\b|doubles_stroke_",
            r"classification\.json"]), named, py_yaml),                     # doubles stroke, test 22
    ]
    round_files = ["src/asset_governance/%s.py" % n for n in (
        "model_policy", "model_guard", "source_closure", "docker_context", "image_audit")] + [
        "scripts/check_release_readiness.py", "scripts/validate_docker_context.py",
        "scripts/audit_docker_image.py", "scripts/release_gate.py", "scripts/contact_stroke_tests.py",
        "packaging/runtime_guard/sitecustomize.py", "packaging/production_flags_baseline.json",
        "packaging/PACKAGING_MANIFEST.json", "config/runtime_model_registry.json",
        "config/docker_packaging_allowlist.json", "streamlit_app/dashboard/views/about.py",
        "tests/test_release_readiness.py", "tests/test_asset_governance.py"]
    checked = 0
    for f in round_files:
        text = open(os.path.join(ROOT, f), encoding="utf-8").read()
        top = f.split("/")[0]
        for pattern, tops, exts in scans:
            if top in tops and f.endswith(exts):
                checked += 1
                assert not re.search(pattern, text), (f, pattern)
    assert checked > len(round_files)   # every file is in the scope of at least one scan
    # the flag baseline must name the flag files, so it lives where no scan of those names looks
    assert not os.path.exists(os.path.join(ROOT, "config", "production_flags_baseline.json"))
