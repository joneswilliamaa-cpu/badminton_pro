"""
Production parity for the contact-and-stroke work.

    python scripts/contact_stroke_baseline.py record   # once, before any change
    python scripts/contact_stroke_baseline.py verify   # after: every hash and digest identical?

Records sha256 of the files production runs for contacts, strokes and rallies, and a digest of
`contact_stroke_service.analyse()` over stored analyses (timestamps excluded). `verify` also
checks that the new candidate layer, run over the same records, reproduces production's
contact frames exactly (its above-threshold events ARE production's events).
Writes outputs/contact_stroke/production_baseline.json / production_verify.json.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
OUT = os.path.join(ROOT, "outputs", "contact_stroke")
BASE = os.path.join(OUT, "production_baseline.json")
VERIFY = os.path.join(OUT, "production_verify.json")
AUTHORISED = os.path.join(OUT, "production_change_authorisations.json")


def authorised_files():
    """Files the owner authorised changing AND whose change is applied (recorded, never inferred)."""
    if not os.path.exists(AUTHORISED):
        return set()
    return {a["file"] for a in json.load(open(AUTHORISED, encoding="utf-8"))["authorisations"]
            if a.get("status") == "APPLIED"}
PROTECTED = [
    "config/unified_pipeline.yaml", "config/stroke_taxonomy.production.json",
    "STROKE_LABEL_SPECIFICATION.json", "CONTACT_GROUND_TRUTH_FINAL.json",
    "streamlit_app/services/contact_stroke_service.py",
    "streamlit_app/services/shot_event_service.py",
    "streamlit_app/services/stroke_annotation_service.py",
    "streamlit_app/services/high_serve_contact_annotation_service.py",
    "streamlit_app/dashboard/views/contact_stroke.py",
    "src/contact/detect.py", "src/contact/features.py", "src/contact/model.py",
    "src/contact/association.py", "src/contact/evaluate.py",
    "src/stroke/feature_builder.py", "src/stroke/model.py", "src/stroke/stroke_inference.py",
    "src/components/shot_features.py", "src/components/contact_detection.py",
    "src/components/rally_segmentation.py", "src/rally/segmenter.py",
    "src/rally/state_machine.py",
    "outputs/contact_models/contact_offline_h15_tcn_E_full.pt",
    "outputs/contact_models/contact_offline_h15_tcn_E_full_event_threshold.json",
    "outputs/stroke_models/BFMD_offline_tcn.pt",
    "data/annotations/high_serve_contact/annotations.jsonl",
]
ANALYSES = ("upload_af9cbeec82", "upload_84103b506e", "upload_0e46ae10d1")


def sha(p):
    h = hashlib.sha256()
    with open(os.path.join(ROOT, p), "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 22), b""):
            h.update(chunk)
    return h.hexdigest()


def _strip(o):
    if isinstance(o, dict):
        return {k: _strip(v) for k, v in o.items()
                if k not in ("generated_at", "seconds", "timing", "measured_at")}
    if isinstance(o, list):
        return [_strip(v) for v in o]
    return o


def _load(aid):
    frames = [json.loads(l) for l in open(os.path.join(ROOT, "outputs", "analysis",
                                                       aid + ".jsonl"), encoding="utf-8")
              if l.strip()]
    analysis = json.load(open(os.path.join(ROOT, "outputs", "analysis", aid + ".json"),
                              encoding="utf-8"))
    return frames, analysis


def digests(bundle):
    from streamlit_app.services import contact_stroke_service as CSS
    out = {}
    for aid in ANALYSES:
        frames, analysis = _load(aid)
        res = CSS.analyse(bundle, frames, analysis)
        core = {"contact": _strip(res.get("contact")), "stroke": _strip(res.get("stroke")),
                "rally": _strip(res.get("rally")), "events": _strip(res.get("events"))}
        out[aid] = {"sha256": hashlib.sha256(json.dumps(core, sort_keys=True, default=str)
                                             .encode()).hexdigest(),
                    "contact_frames": [e.get("frame") for e in (res.get("contact") or {})
                                       .get("events") or []],
                    "contact_state": (res.get("contact") or {}).get("state"),
                    "stroke_state": (res.get("stroke") or {}).get("state")}
    return out


def parity(bundle, base_digests):
    """The candidate layer's production arm must equal production's contact frames."""
    from streamlit_app.services import contact_stroke_service as CSS
    from src.contact_events import candidates as C
    rows = {}
    for aid in ANALYSES:
        frames, analysis = _load(aid)
        court = CSS.court_frame_for(CSS._video_id(analysis, frames), frames)
        if court is None or bundle.contact is None:
            rows[aid] = {"comparable": False}
            continue
        res = C.build(bundle.contact, frames, CSS._fps(analysis),
                      CSS._video_id(analysis, frames), court)
        mine = C.production_events(res)
        prod = sorted(base_digests[aid]["contact_frames"])
        rows[aid] = {"comparable": True, "identical": mine == prod, "production": len(prod),
                     "candidate_layer": len(mine),
                     "statuses": {s: sum(1 for c in res["candidates"] if c["status"] == s)
                                  for s in C.STATUSES}}
    return rows


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=("record", "verify"))
    a = ap.parse_args(argv)
    from streamlit_app.services import contact_stroke_service as CSS
    bundle = CSS.load_models()
    doc = {"measured_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
           "files": {p: sha(p) for p in PROTECTED if os.path.exists(os.path.join(ROOT, p))},
           "missing": [p for p in PROTECTED if not os.path.exists(os.path.join(ROOT, p))],
           "analyse_digests": digests(bundle)}
    if a.cmd == "record":
        if os.path.exists(BASE):
            print("refused: the baseline exists and is recorded once")
            return 2
        os.makedirs(OUT, exist_ok=True)
        with open(BASE, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(doc, fh, indent=1, sort_keys=True)
        print(json.dumps({k: v["contact_frames"].__len__() for k, v in
                          doc["analyse_digests"].items()}), "written", BASE)
        return 0
    base = json.load(open(BASE, encoding="utf-8"))
    changed = sorted(p for p in base["files"] if doc["files"].get(p) != base["files"][p])
    # An APPLIED owner-authorised change is reported separately and passes ONLY while every
    # analyse() digest is still identical; any other changed file fails the verification.
    unauthorised = [p for p in changed if p not in authorised_files()]
    dig = {aid: doc["analyse_digests"][aid]["sha256"] == base["analyse_digests"][aid]["sha256"]
           for aid in ANALYSES}
    doc.update({"baseline_measured_at": base["measured_at"], "files_changed": changed,
                "files_changed_authorised": [p for p in changed if p not in unauthorised],
                "files_changed_unauthorised": unauthorised,
                "analyse_identical": dig,
                "candidate_layer_parity": parity(bundle, base["analyse_digests"])})
    with open(VERIFY, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(doc, fh, indent=1, sort_keys=True)
    print(json.dumps({"files_changed": changed, "files_changed_unauthorised": unauthorised,
                      "analyse_identical": dig,
                      "parity": doc["candidate_layer_parity"]}, indent=1))
    ok = not unauthorised and all(dig.values()) and all(
        r.get("identical", True) for r in doc["candidate_layer_parity"].values())
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
