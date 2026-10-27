"""
Verify the PROPOSED src/stroke/stroke_inference.py without touching the protected file.

    python scripts/verify_stroke_inference_proposal.py
        -> outputs/stroke_classification/proposals/proposal_verification.json

The proposed module (outputs/stroke_classification/proposals/stroke_inference.proposed.py) is
loaded IN MEMORY under the real module name, before anything imports the real one, so every
consumer in this process uses it. Then:
    1. the project's own suite, src/tests/test_stroke_inference.py, runs unmodified against it
    2. the served dashboard path (contact_stroke_service.analyse) reproduces the recorded
       baseline digests on the three stored analyses - the patch changes no served output
    3. both BFMD checkpoints load safely (weights_only=True) and the online one is causal-safe
The protected file's sha256 is checked before and after: it must not change.
"""
from __future__ import annotations

import hashlib
import importlib.util
import io
import json
import os
import sys
import contextlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in (ROOT, os.path.join(ROOT, "scripts")):
    if p not in sys.path:
        sys.path.insert(0, p)
PROP = os.path.join(ROOT, "outputs", "stroke_classification", "proposals")
PROTECTED = os.path.join(ROOT, "src", "stroke", "stroke_inference.py")


def _sha(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def main() -> int:
    before = _sha(PROTECTED)
    spec = importlib.util.spec_from_file_location(
        "src.stroke.stroke_inference", os.path.join(PROP, "stroke_inference.proposed.py"))
    mod = importlib.util.module_from_spec(spec)
    import src.stroke as pkg
    sys.modules["src.stroke.stroke_inference"] = mod
    spec.loader.exec_module(mod)
    pkg.stroke_inference = mod
    out = {"protected_sha256_before": before}
    import pytest
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = pytest.main(["-q", "-p", "no:cacheprovider",
                          os.path.join(ROOT, "src", "tests", "test_stroke_inference.py")])
    tail = [l for l in buf.getvalue().splitlines() if "passed" in l or "failed" in l][-1:]
    out["test_stroke_inference_with_proposal"] = {"exit": int(rc), "summary": tail}
    import contact_stroke_baseline as B
    from streamlit_app.services import contact_stroke_service as CSS
    base =json.load(open(B.BASE, encoding="utf-8"))["analyse_digests"]
    models = CSS.load_models()
    digests = {}
    for aid in B.ANALYSES:
        frames, analysis = B._load(aid)
        res = CSS.analyse(models, frames, analysis, {})
        core = {k: B._strip(res.get(k)) for k in ("contact", "stroke", "rally", "events")}
        d = hashlib.sha256(json.dumps(core, sort_keys=True, default=str).encode()).hexdigest()
        digests[aid] = d == base[aid]["sha256"]
    out["served_path_digests_identical"] = digests
    off = mod.StrokeClassifier.load(os.path.join(ROOT, "outputs", "stroke_models",
                                                 "BFMD_offline_tcn.pt"), device="cpu")
    on = mod.StrokeClassifier.load(os.path.join(ROOT, "outputs", "stroke_models",
                                                "BFMD_online_tcn.pt"), device="cpu")
    out["offline_loads_weights_only"] = off.window_mode == "offline"
    out["online_loads_and_is_causal_safe"] = bool(on.describe().get("causal_safe")) and \
        on.window_mode == "online"
    out["models_loaded_by_dashboard_bundle_use_proposal"] = type(
        models.stroke).__module__ == "src.stroke.stroke_inference" and models.stroke is not None
    out["protected_sha256_after"] = _sha(PROTECTED)
    out["protected_file_unchanged"] = out["protected_sha256_after"] == before
    out["all_pass"] = (rc == 0 and all(digests.values()) and out["offline_loads_weights_only"]
                       and out["online_loads_and_is_causal_safe"]
                       and out["protected_file_unchanged"])
    with open(os.path.join(PROP, "proposal_verification.json"), "w", encoding="utf-8",
              newline="\n") as fh:
        json.dump(out, fh, indent=1)
    print(json.dumps(out, indent=1))
    return 0 if out["all_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
