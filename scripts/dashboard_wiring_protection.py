"""
Protected-state capture for the dashboard wiring of the flagged contact analysis.

    python scripts/dashboard_wiring_protection.py capture before   # once, BEFORE any edit
    python scripts/dashboard_wiring_protection.py capture after    # after the edit
    python scripts/dashboard_wiring_protection.py compare [A B]    # exit 1 on any difference
                                                                   # (default: before after)

Records, without modifying anything:
  - git HEAD and the porcelain status listing (so user changes can be shown preserved)
  - sha256 of contact_stroke_service.py, fingerprint.py, the frozen external-validation
    manifest, every recorded experimental-model pipeline fingerprint, the frozen annotation
    contracts, the consumed evaluation records, the contact production baseline files
  - the LIVE stroke pipeline fingerprint (src/stroke_multimodal/fingerprint.compute)
  - the frozen manifest's verification result
  - the rollback materials and their hashes
Writes outputs/contact_stroke/dashboard_wiring/protected_<label>.json.
"""
from __future__ import annotations

import glob
import hashlib
import json
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in (ROOT, os.path.join(ROOT, "scripts")):
    if p not in sys.path:
        sys.path.insert(0, p)
OUT = os.path.join(ROOT, "outputs", "contact_stroke", "dashboard_wiring")

PROTECTED = [
    "streamlit_app/services/contact_stroke_service.py",
    "src/stroke_multimodal/fingerprint.py",
    "models/frozen_external_validation/model_manifest.json",
    "streamlit_app/services/contact_identity_service.py",
    "config/player_identity.yaml", "config/hybrid_identity.yaml",
    "STROKE_LABEL_SPECIFICATION.json", "CONTACT_GROUND_TRUTH_FINAL.json",
    "config/stroke_taxonomy.production.json",
    "outputs/contact_stroke/eval/final_runs.jsonl",
    "outputs/contact_stroke/eval/final_results.json",
    "outputs/contact_stroke/next_eval/contact_evaluation_plan.v1.json",
    "outputs/contact_stroke/data_usage_registry.jsonl",
    "outputs/contact_stroke/production_baseline.json",
    "outputs/contact_stroke/regression_baseline.json",
]
# the view is the ONE file this round is authorised to change; recorded, not protected
AUTHORISED = ["streamlit_app/dashboard/views/contact_stroke.py"]


def sha(rel):
    p = os.path.join(ROOT, rel)
    if not os.path.exists(p):
        return "MISSING"
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 22), b""):
            h.update(chunk)
    return h.hexdigest()


def capture(label):
    import contact_stroke_baseline as B
    from src.stroke_multimodal import fingerprint as FP
    doc = {"label": label, "measured_at": time.strftime("%Y-%m-%dT%H:%M:%S")}
    git = lambda *a: subprocess.run(["git", *a], cwd=ROOT, capture_output=True, text=True,
                                    encoding="utf-8", errors="replace").stdout
    status = git("status", "--porcelain")
    doc["git"] = {"head": git("rev-parse", "HEAD").strip(),
                  "porcelain_entries": len([l for l in status.splitlines() if l.strip()]),
                  "porcelain_sha256": hashlib.sha256(status.encode()).hexdigest()}
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, f"git_status_{label}.txt"), "w", encoding="utf-8",
              newline="\n") as fh:
        fh.write(status)
    recorded_fp = sorted(glob.glob(os.path.join(ROOT, "models", "stroke_classifier",
                                                "experimental", "*", "pipeline_fingerprint.json"))
                         + glob.glob(os.path.join(ROOT, "outputs", "phase5e",
                                                  "pipeline_fingerprint*.json")))
    files = PROTECTED + [os.path.relpath(p, ROOT).replace("\\", "/") for p in recorded_fp]
    files += sorted(set(json.load(open(B.BASE, encoding="utf-8"))["files"]) - set(AUTHORISED))
    doc["protected_sha256"] = {f: sha(f) for f in sorted(set(files))}
    doc["authorised_sha256"] = {f: sha(f) for f in AUTHORISED}
    live = FP.compute()
    doc["live_stroke_pipeline_fingerprint"] = live["fingerprint"]
    doc["live_fingerprint_files"] = live["files_sha256"]
    try:
        from src.external_validation import common as K
        from src.external_validation import manifest as MF
        m = json.load(open(K.MANIFEST, encoding="utf-8"))
        MF.verify(m)
        doc["external_validation_manifest"] = {"verify": "OK",
                                               "pipeline_fingerprint": m["pipeline_fingerprint"]}
    except Exception as exc:                                              # noqa: BLE001
        doc["external_validation_manifest"] = {"verify": "FAILED",
                                               "error": f"{type(exc).__name__}: {exc}"[:300]}
    rb = os.path.join(ROOT, "outputs", "contact_stroke", "rollback")
    doc["rollback_materials"] = {os.path.basename(p): sha(os.path.relpath(p, ROOT))
                                 for p in sorted(glob.glob(os.path.join(rb, "*")))
                                 if os.path.isfile(p)}
    p = subprocess.run([sys.executable, "-X", "utf8", os.path.join(ROOT, "scripts",
                                                                   "contact_stroke_baseline.py"),
                        "verify"], cwd=ROOT, capture_output=True, text=True,
                       encoding="utf-8", errors="replace",
                       env=dict(os.environ, PYTHONIOENCODING="utf-8"))
    doc["baseline_verify_exit"] = p.returncode
    with open(os.path.join(OUT, f"protected_{label}.json"), "w", encoding="utf-8",
              newline="\n") as fh:
        json.dump(doc, fh, indent=1, sort_keys=True)
    print(json.dumps({k: doc[k] for k in ("measured_at", "git", "live_stroke_pipeline_fingerprint",
                                          "external_validation_manifest", "baseline_verify_exit",
                                          "authorised_sha256")}, indent=1))
    return 0


def compare(before="before", after="after"):
    a = json.load(open(os.path.join(OUT, f"protected_{before}.json"), encoding="utf-8"))
    b = json.load(open(os.path.join(OUT, f"protected_{after}.json"), encoding="utf-8"))
    # the authorised file is compared separately (`authorised_changed`), never as protected
    changed = sorted(f for f in a["protected_sha256"] if f not in a["authorised_sha256"]
                     and a["protected_sha256"][f] != b["protected_sha256"].get(f))
    out = {"protected_files_compared": len([f for f in a["protected_sha256"]
                                            if f not in a["authorised_sha256"]]),
           "protected_changed": changed,
           "live_fingerprint_identical": a["live_stroke_pipeline_fingerprint"]
           == b["live_stroke_pipeline_fingerprint"],
           "manifest_verify": [a["external_validation_manifest"]["verify"],
                               b["external_validation_manifest"]["verify"]],
           # every earlier rollback file unchanged; files added since (the view backup) listed
           "rollback_materials_preserved": all(b["rollback_materials"].get(k) == v
                                               for k, v in a["rollback_materials"].items()),
           "rollback_materials_added": sorted(set(b["rollback_materials"])
                                              - set(a["rollback_materials"])),
           "baseline_verify_exit": [a["baseline_verify_exit"], b["baseline_verify_exit"]],
           "authorised_changed": sorted(f for f in a["authorised_sha256"]
                                        if a["authorised_sha256"][f] != b["authorised_sha256"][f]),
           "git_head_same": a["git"]["head"] == b["git"]["head"]}
    with open(os.path.join(OUT, f"protected_compare_{before}_{after}.json"
                           if (before, after) != ("before", "after")
                           else "protected_compare.json"), "w", encoding="utf-8",
              newline="\n") as fh:
        json.dump(out, fh, indent=1)
    print(json.dumps(out, indent=1))
    ok = (not changed and out["live_fingerprint_identical"]
          and out["manifest_verify"] == ["OK", "OK"] and out["rollback_materials_preserved"])
    return 0 if ok else 1


if __name__ == "__main__":
    if sys.argv[1:2] == ["capture"]:
        raise SystemExit(capture(sys.argv[2]))
    if sys.argv[1:2] == ["compare"]:
        raise SystemExit(compare(*sys.argv[2:4]))
    raise SystemExit("usage: capture <label> | compare")
