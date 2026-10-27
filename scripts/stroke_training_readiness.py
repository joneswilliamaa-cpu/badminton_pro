"""
Nine-class stroke training / evaluation readiness, computed from the repository's own records.
READ-ONLY: it recounts, it approves nothing, and it writes no name, path or reviewer id.

    python scripts/stroke_training_readiness.py
        -> outputs/stroke_classification/training_readiness.json   (exit 0 READY, 1 BLOCKED)

Every number is recounted from its source file on each run:
    BFMD stroke labels         dataset/BFMD_data/annotations/hit_inferred/*.json
    licence of each source     src/stroke/dataset_adapters.py (+ reports/bfmd_rights_assessment.*)
    footage rights             config/footage_rights_declaration.json (human-written only),
                               config/stroke_video_rights_registry.json (findings record)
    reviewers                  config/reviewer_registry.json (ACTIVE count and scopes only)
    approved labels / mappings APPROVED_LABEL_MANIFEST.json, APPROVED_STROKE_LABEL_MAPPINGS.json
    serve-subtype review       data/stroke_review/serve_subtypes/
    external validation labels validation_external/annotations/ground_truth.jsonl
    High Serve contact marks   data/annotations/high_serve_contact/annotations.jsonl
    data already consumed      outputs/contact_stroke/data_usage_registry.jsonl
"""
from __future__ import annotations

import collections
import glob
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
OUT = os.path.join(ROOT, "outputs", "stroke_classification", "training_readiness.json")


def _j(rel):
    try:
        with open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def _jsonl(rel):
    p = os.path.join(ROOT, rel)
    if not os.path.exists(p):
        return []
    with open(p, encoding="utf-8") as fh:
        return [json.loads(l) for l in fh if l.strip()]


def bfmd_counts():
    files = glob.glob(os.path.join(ROOT, "dataset", "BFMD_data", "annotations", "hit_inferred",
                                   "**", "*.json"), recursive=True)
    c = collections.Counter()
    for p in files:
        with open(p, encoding="utf-8") as fh:
            d = json.load(fh)
        rows = d if isinstance(d, list) else (d.get("hits") or d.get("events")
                                              or d.get("annotations") or [])
        c.update(r.get("shot_type") for r in rows if isinstance(r, dict))
    return {"matches": len(files), "hits": sum(c.values()), "by_label": dict(c)}


def main() -> int:
    from src.stroke import dataset_adapters as DA
    from src.stroke_temporal import labels as LB
    nine = LB.classes()
    bf = bfmd_counts()
    rights = _j("config/footage_rights_declaration.json") or {}
    reg = _j("config/stroke_video_rights_registry.json") or {}
    reviewers = (_j("config/reviewer_registry.json") or {}).get("reviewers") or []
    active = [r for r in reviewers if r.get("status") == "ACTIVE"]
    scopes = collections.Counter(s for r in active for s in (r.get("scope") or []))
    approved = _j("APPROVED_LABEL_MANIFEST.json") or {}
    mappings = _j("APPROVED_STROKE_LABEL_MAPPINGS.json") or {}
    consent = _j("config/first_party_recording_consent.json") or {}
    serve = collections.Counter()
    for p in glob.glob(os.path.join(ROOT, "data", "stroke_review", "serve_subtypes", "**",
                                    "*.json"), recursive=True):
        try:
            with open(p, encoding="utf-8") as fh:
                d = json.load(fh)
            serve[d.get("review_state") or d.get("state") or d.get("status") or "UNKNOWN"] += 1
        except (OSError, ValueError):
            serve["UNREADABLE"] += 1
    ext = _jsonl("validation_external/annotations/ground_truth.jsonl")
    hs = _jsonl("data/annotations/high_serve_contact/annotations.jsonl")
    usage = collections.Counter()
    for e in _jsonl("outputs/contact_stroke/data_usage_registry.jsonl"):
        for u in e.get("units") or []:
            usage[(u.split("|")[0], e.get("usage"))] += 1
    sources = []
    for cls in (DA.BFMDAdapter, DA.ShuttleSet22Adapter):
        sources.append({"source": cls.dataset_name, "license_status": cls.license_status,
                        "media_available": getattr(cls, "media_available", None)})
    bf_nine = {c: bf["by_label"].get(c, 0) for c in nine}
    bf_off = {k: v for k, v in bf["by_label"].items() if k not in nine}
    n_decl = rights.get("declaration_count") or len(rights.get("declarations") or [])
    n_cleared = (reg.get("summary") or {}).get("rights_cleared") or 0
    n_consent = consent.get("declaration_count") or 0
    stroke_scoped = sum(1 for r in active if "stroke_annotation" in (r.get("scope") or []))
    bf_missing = [c for c, v in bf_nine.items() if v == 0]
    licensed_media = [s["source"] for s in sources
                      if s["license_status"] == "APPROVED" and s["media_available"]]
    checks = [
        ("rights_cleared_footage", n_decl > 0 and n_cleared > 0,
         "%d footage declarations; %d rights-cleared videos in the registry"
         % (n_decl, n_cleared)),
        ("participant_consent", n_consent > 0,
         "%d first-party consent declarations (a licence cannot convey consent)" % n_consent),
        ("nine_classes_on_rights_cleared_media", n_cleared > 0 and not bf_missing,
         "no rights-cleared media exists; even on research-only BFMD, %s have 0 labels"
         % bf_missing),
        ("labels_human_approved", (approved.get("approved_count") or 0) > 0,
         "%s approved stroke labels; %s of %s source-label mappings approved"
         % (approved.get("approved_count"), mappings.get("approved_mappings"),
            mappings.get("total_source_labels"))),
        ("annotators_and_adjudicator", stroke_scoped >= 3,
         "%d ACTIVE reviewer(s); %d with a stroke-annotation scope; 2 annotators + 1 "
         "adjudicator are required" % (len(active), stroke_scoped)),
        ("training_source_licence", bool(licensed_media),
         "sources with an approved licence AND media: %s" % (licensed_media or "none")),
    ]
    doc = {"generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
           "taxonomy": LB.TAXONOMY_VERSION, "classes": nine,
           "bfmd": {"matches": bf["matches"], "hits": bf["hits"],
                    "nine_class_labels": bf_nine, "off_taxonomy_labels": bf_off,
                    "use": "research only; LICENSE_BLOCKED for production "
                           "(reports/bfmd_rights_assessment.md)"},
           "sources": sources,
           "footage_rights": {"declarations": rights.get("declaration_count"),
                              "registry_summary": reg.get("summary") and {
                                  "total": reg["summary"].get("total"),
                                  "rights_cleared": reg["summary"].get("rights_cleared")}},
           "reviewers": {"active": len(active), "scopes": dict(scopes)},
           "approved_labels": approved.get("approved_count"),
           "approved_label_mappings": mappings.get("approved_mappings"),
           "serve_subtype_review_states": dict(serve),
           "consent_declarations": n_consent,
           "external_validation_labels": {"total": len(ext), "by_class": dict(
               collections.Counter(r.get("ground_truth_class") for r in ext))},
           "high_serve_contact_marks": {
               "rows": len(hs), "note": "human-marked CONTACT frames on research-source High "
               "Serve clips (FineBadminton-20K); the stroke class comes from the source "
               "label, and the clips are not rights-cleared. Most were consumed as the "
               "contact final test (data_usage)."},
           "data_usage": {"%s|%s" % k: v for k, v in sorted(usage.items())},
           "checks": [{"check": c, "pass": bool(p), "evidence": e} for c, p, e in checks]}
    doc["status"] = "READY" if all(c["pass"] for c in doc["checks"]) else "BLOCKED"
    doc["training_or_calibration_permitted"] = doc["status"] == "READY"
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(doc, fh, indent=1, default=str)
    print(json.dumps({k: doc[k] for k in ("status", "bfmd", "reviewers", "approved_labels",
                                          "serve_subtype_review_states",
                                          "external_validation_labels", "checks")},
                     indent=1, default=str))
    return 0 if doc["status"] == "READY" else 1


if __name__ == "__main__":
    raise SystemExit(main())
