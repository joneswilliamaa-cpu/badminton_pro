"""Model -> training-data dependency check.

    python scripts/check_asset_dependencies.py               # local: checkpoints present and hashed
    python scripts/check_asset_dependencies.py --ci          # records only (no footage, no weights)
    python scripts/check_asset_dependencies.py --json-out outputs/provenance/model_dependencies.json

For every model in config/model_training_dependencies.json: the checkpoint's SHA-256 from the
registry, its training collections with their aggregate hashes and statuses, and whether any of
them is restricted. It FAILS if:
  - a model whose training data includes RESTRICTED_BROADCAST or RESEARCH_ONLY data is not
    COMMERCIAL_USE_BLOCKED (moving or quarantining the data does not clean the model)
  - a model is APPROVED for commercial use or packaging while any training collection is not
    cleared
  - a referenced training collection or licence component does not exist
  - (local) a declared checkpoint is missing on disk or absent from the registry
Checkpoints that match no model are listed as UNKNOWN_PROVENANCE. Python files that hard-code
a quarantined location are listed in outputs/provenance/code_references.json, for the removal
plan. Exit 0 = consistent, 1 = findings.
"""
from __future__ import annotations

import argparse
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.asset_governance import common as C          # noqa: E402

MODELS = os.path.join(ROOT, "config", "model_training_dependencies.json")
REGISTRY = os.path.join(ROOT, "config", "dataset_provenance.json")
COMPONENTS = os.path.join(ROOT, "config", "third_party_components.json")
RESTRICTED_STATUSES = {"RESTRICTED_BROADCAST", "RESEARCH_ONLY"}
CODE_DIRS = ("src", "streamlit_app", "scripts", "player_tracking", "badminton_dataset/scripts")
QUARANTINED_LOCATIONS = ("dataset/BFMD_data/videos", "data/raw/broadcast", "validation_external/raw",
                         "outputs/uploads", "badminton_dataset/raw/finebadminton",
                         "badminton_dataset/raw/fine_badminton_zenodo", "badminton_dataset/extracted")


def code_references(root: str) -> dict:
    out = {}
    pats = {loc: re.compile(re.escape(loc).replace("/", r"[/\\\\]+")) for loc in QUARANTINED_LOCATIONS}
    for d in CODE_DIRS:
        base = os.path.join(root, d)
        for dirpath, dirnames, filenames in os.walk(base):
            dirnames[:] = [x for x in dirnames if x not in C.SKIP_DIRS]
            for f in filenames:
                if not f.endswith(".py"):
                    continue
                p = os.path.join(dirpath, f)
                if os.path.abspath(p) == os.path.abspath(__file__):
                    continue        # this checker names the locations itself
                try:
                    text = open(p, encoding="utf-8", errors="replace").read()
                except OSError:
                    continue
                for loc, rx in pats.items():
                    if rx.search(text):
                        out.setdefault(loc, []).append(C.rel(p, root))
    return {k: sorted(v) for k, v in sorted(out.items())}


def check(ci: bool = False) -> dict:
    deps = C.load_json(MODELS)
    reg = C.load_json(REGISTRY)
    comps = {c["id"]: c for c in (C.load_json(COMPONENTS) or {}).get("components", [])}
    errors, findings, rows = [], [], []
    if not deps or not reg:
        return {"ok": False, "errors": ["model dependency record or registry missing"], "models": []}
    cols = {c["collection_id"]: c for c in reg.get("collections") or []}
    by_path = {a["relative_path"]: a for a in reg.get("assets") or []}
    for m in deps["models"]:
        row = {"id": m["id"], "role": m.get("role"), "architecture": m.get("architecture"),
               "commercial_use": m.get("commercial_use"), "packaging": m.get("packaging"),
               "runtime_required": m.get("runtime_required"), "checkpoints": [],
               "training_collections": [], "restricted_dependency": False}
        comp = comps.get(m.get("licence_component"))
        if comp is None:
            errors.append("%s: licence component %r not in third_party_components.json" % (
                m["id"], m.get("licence_component")))
        else:
            row["licence_status"] = comp.get("licence_status")
            row["licence"] = comp.get("licence")
        for p in m.get("checkpoint_paths") or []:
            a = by_path.get(p)
            entry = {"path": p, "sha256": a["sha256"] if a else None,
                     "size_bytes": a["size_bytes"] if a else None}
            if not ci:
                if not os.path.isfile(os.path.join(ROOT, p)):
                    errors.append("%s: declared checkpoint missing on disk: %s" % (m["id"], p))
                elif a is None:
                    errors.append("%s: checkpoint not in the registry: %s" % (m["id"], p))
            row["checkpoints"].append(entry)
        statuses = set()
        content_blocked = []
        for cid in m.get("training_collections") or []:
            c = cols.get(cid)
            if c is None:
                if ci:
                    findings.append("%s: training collection %s not in registry" % (m["id"], cid))
                else:
                    errors.append("%s: training collection %s not in registry" % (m["id"], cid))
                continue
            statuses |= set(c["by_status"])
            if c.get("content_rights_status") == "BLOCKED":
                content_blocked.append(cid)
            row["training_collections"].append({"collection_id": cid, "files": c["files"],
                                                "bytes": c["bytes"],
                                                "aggregate_sha256": c["aggregate_sha256"],
                                                "statuses": c["by_status"],
                                                "content_rights_status": c.get("content_rights_status")})
        # restricted if the data is restricted, or if its third-party content is BLOCKED
        restricted = bool(statuses & RESTRICTED_STATUSES) or bool(content_blocked)
        row["content_blocked_collections"] = content_blocked
        row["restricted_dependency"] = restricted
        if restricted and m.get("commercial_use") != "COMMERCIAL_USE_BLOCKED":
            errors.append("%s: trained on restricted data but commercial_use is %s" % (
                m["id"], m.get("commercial_use")))
        cleared = statuses <= {"LICENSED_DATASET", "FIRST_PARTY_RECORDING", "SYNTHETIC_DEMO"}
        if m.get("commercial_use") == "APPROVED" and (not cleared or not statuses):
            errors.append("%s: APPROVED while its training data is not cleared" % m["id"])
        if m.get("packaging") != "NOT_APPROVED" and m.get("commercial_use") != "APPROVED":
            errors.append("%s: packaging %s without commercial approval" % (m["id"], m.get("packaging")))
        rows.append(row)
    unmatched = [a["asset_id"] for a in reg.get("assets") or []
                 if a["kind"] == "checkpoint" and not a.get("model_id")]
    if unmatched:
        findings.append("%d checkpoint file(s) match no model (UNKNOWN_PROVENANCE)" % len(unmatched))
    refs = {} if ci else code_references(ROOT)
    return {"ok": not errors, "errors": errors, "findings": findings, "models": rows,
            "unmatched_checkpoints": unmatched, "code_references": refs}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ci", action="store_true")
    ap.add_argument("--json-out")
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    res = check(ci=a.ci)
    for r in res["models"]:
        print("%-36s %-24s restricted-data=%-5s runtime=%-5s packaging=%s" % (
            r["id"], r["commercial_use"], r["restricted_dependency"], r["runtime_required"],
            r["packaging"]))
    for f in res["findings"]:
        print("  FINDING", f)
    for e in res["errors"]:
        print("  ERROR", e)
    if not a.ci:
        C.write_json(os.path.join(ROOT, "outputs", "provenance", "code_references.json"),
                     res["code_references"])
        print("code referencing quarantined locations: %d location(s), %d file(s)" % (
            len(res["code_references"]), sum(len(v) for v in res["code_references"].values())))
    if a.json_out:
        C.write_json(a.json_out, res)
    print("model dependencies:", "CONSISTENT" if res["ok"] else "FAILED")
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
