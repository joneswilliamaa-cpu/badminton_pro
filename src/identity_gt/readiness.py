"""
GROUND_TRUTH_READY or GROUND_TRUTH_NOT_READY (brief section 31).

Evaluated on the REAL store (artifacts/identity_ground_truth) and the REAL registry
(config/reviewer_registry.json) only. A sandbox, a test fixture or any other root never counts:
a ground truth frozen there proves the software works, not that people labelled anything.

Gates that need people (assignments, completion, locks, adjudication, freeze) are read from the
store. Gates about the software (isolation, immutability, exports, caches, regressions) are read
from the recorded test run (`scripts/identity_gt_tests.py` -> test_results.json). Any gate that
cannot be evaluated FAILS: a missing input is not a pass.
"""
from __future__ import annotations

import ast
import datetime
import io
import json
import os
from typing import Any, Dict, List, Optional

from src.identity_gt import auth as A
from src.identity_gt import freeze as FZ
from src.identity_gt import manifest as MF
from src.identity_gt import schema as S
from src.identity_gt import split as SP
from src.identity_gt import store as ST
from src.identity_gt.service import DEFAULT_REGISTRY, DEFAULT_ROOT, IdentityGTService, ROOT

AUDIT = os.path.join(ROOT, "reports", "IDENTITY_GT_AUDIT.md")
REPORT = os.path.join(ROOT, "reports", "IDENTITY_GT_READINESS.md")
APP_DIR = os.path.join(ROOT, "identity_gt_app")
PKG_DIR = os.path.join(ROOT, "src", "identity_gt")
READY, NOT_READY = "GROUND_TRUTH_READY", "GROUND_TRUTH_NOT_READY"
# what the review UI and the GT package may import: never an identity algorithm, a dashboard
# or a model
ALLOWED_PREFIXES = ("src.identity_gt", "streamlit", "numpy", "cv2", "scipy", "__future__")
FORBIDDEN_PREFIXES = ("src.identity.", "src.identity ", "streamlit_app", "src.components",
                      "src.stroke", "src.unified_pipeline", "torch", "ultralytics")


def _imports(path: str) -> List[str]:
    with io.open(path, encoding="utf-8") as fh:
        tree = ast.parse(fh.read())
    out = []
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            out += [a.name for a in n.names]
        elif isinstance(n, ast.ImportFrom) and n.module:
            out.append(n.module)
    return out


def audit_check() -> Dict[str, Any]:
    checks = []
    text = io.open(AUDIT, encoding="utf-8").read() if os.path.exists(AUDIT) else ""
    missing = [n for n in range(1, 11) if f"## {n}. " not in text]
    checks.append({"check": "reports/IDENTITY_GT_AUDIT.md has sections 1-10",
                   "passed": bool(text) and not missing, "detail": missing})
    checks.append({"check": "the review app has no pages/ directory (no inherited dashboard)",
                   "passed": not os.path.exists(os.path.join(APP_DIR, "pages"))})
    app = os.path.join(APP_DIR, "app.py")
    app_text = io.open(app, encoding="utf-8").read() if os.path.exists(app) else ""
    checks.append({"check": "the review app registers one hidden page",
                   "passed": 'position="hidden"' in app_text})
    checks.append({"check": "the review app never reads tokens or identities from the URL",
                   "passed": bool(app_text) and "query_params" not in app_text})
    bad = {}
    for base in (APP_DIR, PKG_DIR):
        for name in sorted(os.listdir(base)) if os.path.isdir(base) else []:
            if name.endswith(".py"):
                imps = _imports(os.path.join(base, name))
                hits = [i for i in imps if any((i + " ").startswith(f) or i.startswith(f)
                                               for f in FORBIDDEN_PREFIXES)]
                if hits:
                    bad[f"{os.path.basename(base)}/{name}"] = hits
    checks.append({"check": "neither the app nor the package imports an identity algorithm, a "
                            "dashboard or a model", "passed": not bad, "detail": bad})
    return {"passed": all(c["passed"] for c in checks), "checks": checks}


def _tests(root: str) -> Optional[Dict[str, Any]]:
    p = os.path.join(root, "test_results.json")
    if not os.path.exists(p):
        return None
    with io.open(p, encoding="utf-8") as fh:
        return json.load(fh)


def _named(tr: Dict[str, Any], needle: str, modules: Optional[List[str]] = None) -> Dict:
    hits = {}
    for mod, r in (tr.get("modules") or {}).items():
        if modules and not any(mod.endswith(m) for m in modules):
            continue
        for name, st in (r.get("tests") or {}).items():
            if needle in name:
                hits[f"{os.path.basename(mod)}::{name}"] = st
    return hits


def _module_clean(tr: Dict[str, Any], suffix: str) -> Optional[Dict[str, Any]]:
    for mod, r in (tr.get("modules") or {}).items():
        if mod.endswith(suffix):
            return r
    return None


def gate(gid: str, text: str, ok: bool, detail: Any) -> Dict[str, Any]:
    return {"id": gid, "gate": text, "status": "PASS" if ok else "FAIL", "detail": detail}


def evaluate(benchmark_version: str, root: str = DEFAULT_ROOT,
             registry_path: str = DEFAULT_REGISTRY) -> Dict[str, Any]:
    real = (os.path.normcase(os.path.abspath(root)) == os.path.normcase(DEFAULT_ROOT) and
            os.path.normcase(os.path.abspath(registry_path)) == os.path.normcase(
                DEFAULT_REGISTRY))
    gates: List[Dict[str, Any]] = []
    aud = audit_check()
    gates.append(gate("G01", "audit completed", aud["passed"],
                      [c["check"] for c in aud["checks"] if not c["passed"]] or "all checks"))

    # ---- people: read the real store
    svc = IdentityGTService(root=root, registry_path=registry_path)
    mpath = os.path.join(MF.manifest_dir(root, benchmark_version), "manifest.json")
    per_video: Dict[str, Dict[str, Any]] = {}
    manifest_note = None
    if not os.path.exists(mpath):
        manifest_note = f"benchmark manifest {benchmark_version} is not frozen"
    else:
        m = MF.load_manifest(mpath)
        with svc.store.read() as c:
            for v in m["videos"]:
                per_video[v["video_id"]] = _video_state(svc, c, benchmark_version, v,
                                                        registry_path)

    def people(gid, text, key):
        if manifest_note:
            return gate(gid, text, False, manifest_note)
        if not real:
            return gate(gid, text, False, "not the real store and registry")
        bad = {vid: st.get("why", {}).get(key, "not reached")
               for vid, st in per_video.items() if not st.get(key)}
        return gate(gid, text, not bad and bool(per_video),
                    bad or {vid: "ok" for vid in per_video})

    gates.append(people("G02", "independent A/B assignments exist", "ab_assigned"))

    tr = _tests(root)

    def tested(gid, text, needle=None, module=None, extra=None):
        if tr is None:
            return gate(gid, text, False, "no recorded test run (scripts/identity_gt_tests.py)")
        detail = {}
        ok = True
        if module:
            r = _module_clean(tr, module)
            ok = ok and bool(r) and r.get("exit") == 0 and (r.get("failed") == 0)
            detail[module] = (f"{r.get('passed')} passed, {r.get('failed')} failed"
                              if r else "not run")
        if needle:
            hits = _named(tr, needle)
            ok = ok and bool(hits) and all(v == "PASS" for v in hits.values())
            detail[f"tests named *{needle}*"] = (f"{sum(v == 'PASS' for v in hits.values())}"
                                                  f"/{len(hits)} pass")
        if extra is not None:
            ok = ok and extra[0]
            detail.update(extra[1])
        return gate(gid, text, ok, detail)

    gates.append(tested("G03", "server-side reviewer isolation verified",
                        needle="isolation", module="test_identity_gt_security.py"))
    gates.append(tested("G04", "primary UI hides model predictions", needle="absent",
                        module="test_identity_gt_ui.py"))
    gates.append(tested("G05", "A/B submissions are immutable", needle="immutable"))
    gates.append(tested("G06", "no last-write-wins", needle="last_write_wins"))
    gates.append(people("G07", "both reviewers completed", "completed"))
    gates.append(people("G08", "both reviewers locked", "locked"))
    gates.append(people("G09", "disagreements identified", "disagreements_identified"))
    gates.append(people("G10", "adjudication completed", "adjudicated"))
    gates.append(people("G11", "final GT generated", "gt_generated"))
    gates.append(people("G12", "final GT deterministically ordered", "ordered"))
    gates.append(people("G13", "SHA256 generated", "sha256"))
    gates.append(people("G14", "repeated freeze reproduces hash", "reproduced"))
    gates.append(people("G15", "final dataset frozen", "frozen"))
    gates.append(tested("G16", "security tests pass", module="test_identity_gt_security.py"))
    gates.append(tested("G17", "export isolation passes", needle="export"))
    gates.append(tested("G18", "cache isolation passes", needle="cache"))
    reg = (tr or {}).get("regression") or {}
    gates.append(tested("G19", "no regression in existing annotation system",
                        module="test_identity_gt_regression.py",
                        extra=(reg.get("new_failures") == 0 and reg.get("modules_compared", 0) > 0,
                               {"existing modules compared with the pre-change baseline":
                                reg.get("modules_compared"),
                                "new failures": reg.get("new_failures"),
                                "baseline measured": reg.get("baseline_measured_at")})))
    splits = [s for s in SP.frozen_splits(root) if s["benchmark_version"] == benchmark_version]
    ok_split = [s for s in splits if s["status"] == SP.CLEAN and s["intact"]]
    cand = os.path.join(root, "splits")
    cand_status = None
    if os.path.isdir(cand):
        for v in sorted(os.listdir(cand)):
            p = os.path.join(cand, v, "split_candidate.json")
            if os.path.exists(p):
                with io.open(p, encoding="utf-8") as fh:
                    d = json.load(fh)
                if d.get("benchmark_version") == benchmark_version:
                    cand_status = {"candidate": v, "status": d.get("status"),
                                   "findings": [f["rule"] + ": " + f["detail"]
                                                for f in d.get("findings") or []]}
    gates.append(gate("G20", "final evaluation split frozen", bool(ok_split),
                      ok_split or cand_status or "no split built"))
    status = READY if all(g["status"] == "PASS" for g in gates) and real else NOT_READY
    return {"status": status, "benchmark_version": benchmark_version, "real_store": real,
            "evaluated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(
                timespec="seconds"),
            "human_validated": status == READY, "videos": per_video, "gates": gates,
            "registry": _registry_summary(registry_path)}


def _registry_summary(path: str) -> Dict[str, Any]:
    rs = [r for r in A.registry_reviewers(path) if r.get("status") == "ACTIVE"]
    return {"active_reviewers": len(rs),
            "with_scope": {scope: sum(1 for r in rs if scope in (r.get("scope") or []))
                           for scope in sorted(set(S.ROLE_SCOPE.values()))}}


def _video_state(svc, c, benchmark_version, video, registry_path) -> Dict[str, Any]:
    why: Dict[str, str] = {}
    rows = ST.rows(c.execute("SELECT * FROM sessions WHERE benchmark_version=? AND video_id=? "
                             "ORDER BY created_at", (benchmark_version, video["video_id"])))
    live = [r for r in rows if ST.session_status(c, r["session_id"]) != S.INVALIDATED]
    st: Dict[str, Any] = {"sessions": len(rows), "why": why}
    if not live:
        for k in ("ab_assigned", "completed", "locked", "disagreements_identified",
                  "adjudicated", "gt_generated", "ordered", "sha256", "reproduced", "frozen"):
            why[k] = "no session for this video"
        return st
    s = live[-1]
    sid = s["session_id"]
    st["session_id"], st["status"] = sid, ST.session_status(c, sid)
    by_role = {a["reviewer_role"]: a for a in ST.active_assignments(c, sid)}
    a, b = by_role.get(S.PRIMARY_A), by_role.get(S.PRIMARY_B)
    ok_ab = bool(a and b and a["reviewer_id"] != b["reviewer_id"])
    if ok_ab:
        for x in (a, b):
            try:
                A.check_reviewer(registry_path, x["reviewer_id"], x["reviewer_role"])
            except S.IdentityGTError as exc:
                ok_ab, why["ab_assigned"] = False, str(exc)
    else:
        why["ab_assigned"] = "PRIMARY_A and PRIMARY_B are not both assigned to two people"
    st["ab_assigned"] = ok_ab
    items = {it["item_id"] for it in video["items"]}
    done = []
    for x in (a, b):
        if x:
            ans = set(ST.latest_revisions(ST.own_submissions(c, x["assignment_id"])))
            done.append(items <= ans)
    st["completed"] = len(done) == 2 and all(done)
    if not st["completed"]:
        why["completed"] = "not every item answered by both"
    st["locked"] = bool(a and b and a["status"] == S.A_LOCKED and b["status"] == S.A_LOCKED)
    if not st["locked"]:
        why["locked"] = "not both locked"
    snap = ST.one(c.execute("SELECT * FROM agreement_snapshots WHERE session_id=?", (sid,)))
    st["disagreements_identified"] = snap is not None
    if not snap:
        why["disagreements_identified"] = "adjudication not started"
    ds = ST.rows(c.execute("SELECT disagreement_id FROM disagreements WHERE session_id=?",
                           (sid,)))
    adj = ST.latest_adjudications(ST.rows(c.execute(
        "SELECT * FROM adjudications WHERE session_id=?", (sid,))))
    st["adjudicated"] = bool(snap) and all(d["disagreement_id"] in adj for d in ds)
    st["disagreement_count"] = len(ds)
    if not st["adjudicated"]:
        why["adjudicated"] = f"{sum(1 for d in ds if d['disagreement_id'] not in adj)} " \
                             f"undecided" if snap else "adjudication not started"
    gt = ST.one(c.execute("SELECT * FROM ground_truth_versions WHERE session_id=?", (sid,)))
    st["gt_generated"] = bool(gt) and os.path.isdir(gt["directory"])
    st["frozen"] = st["status"] == S.FROZEN
    if gt:
        problems = FZ.verify_files(gt["directory"], gt["ground_truth_hash"])
        st["ordered"] = not any("order" in p for p in problems)
        st["sha256"] = os.path.exists(os.path.join(gt["directory"], FZ.SUMS)) and \
            not any("hash" in p for p in problems)
        _, doc, unresolved, *_ = svc._build(c, sid, gt["ground_truth_version"])
        st["reproduced"] = (not unresolved and FZ.ground_truth_hash(doc) ==
                            gt["ground_truth_hash"] and not problems)
        st["ground_truth_hash"] = gt["ground_truth_hash"]
    else:
        for k in ("gt_generated", "ordered", "sha256", "reproduced"):
            st.setdefault(k, False)
            why[k] = "no frozen ground truth"
    if not st["frozen"]:
        why["frozen"] = f"session is {st['status']}"
    return st


def write_report(benchmark_version: str) -> Dict[str, Any]:
    res = evaluate(benchmark_version)
    with io.open(os.path.join(DEFAULT_ROOT, "readiness.json"), "w", encoding="utf-8",
                 newline="\n") as fh:
        json.dump(res, fh, indent=1, sort_keys=True, ensure_ascii=False, default=str)
    lines = [
        "# Identity ground truth: readiness",
        "",
        f"**{res['status']}**",
        "",
        f"Benchmark `{benchmark_version}`, evaluated {res['evaluated_at']} on the real store "
        f"(`artifacts/identity_ground_truth`) and the real registry "
        f"(`config/reviewer_registry.json`). Generated by `scripts/identity_gt.py readiness`; "
        f"do not edit by hand.",
        "",
        f"- Human validated: **{'YES' if res['human_validated'] else 'NO'}**.",
        f"- Registry: {res['registry']['active_reviewers']} ACTIVE reviewer(s); with the "
        f"identity scopes: " + ", ".join(f"`{k}` {v}" for k, v in
                                         res["registry"]["with_scope"].items()) + ".",
        "",
        "| # | gate | status | evidence |",
        "|---|---|---|---|",
    ]
    for g in res["gates"]:
        d = g["detail"]
        d = json.dumps(d, ensure_ascii=False, default=str) if not isinstance(d, str) else d
        lines.append(f"| {g['id']} | {g['gate']} | **{g['status']}** | "
                     f"{d.replace('|', '/')[:400]} |")
    fails = [g for g in res["gates"] if g["status"] != "PASS"]
    lines += ["", f"{len(res['gates']) - len(fails)} of {len(res['gates'])} gates pass.", ""]
    if res["status"] != READY:
        lines += ["The ground truth is **not** ready. No fixture, simulation or model-made "
                  "label can pass the people gates: they read the real store, where only "
                  "registered reviewers holding the identity scopes can work.", ""]
    with io.open(REPORT, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines) + "\n")
    return res
