"""
External validation DATASET stages (no model is loaded here):

    inventory     register the candidates (configs/external_validation/candidates.yaml): copy
                  out-of-repository files into validation_external/raw/, hash and probe each
    leakage       the 10 leakage checks against every project video and artifact
    candidates    candidate event locations for the human annotator (Fine-Badminton stroke
                  starts only); their source labels go to a HIDDEN file the annotator does not see
    distribution  class distribution of the human ground truth (LOW_SAMPLE_VALIDATION flags)
    lock          freeze videos + ground truth + model + pipeline into
                  reports/EXTERNAL_VALIDATION_LOCK.json (refuses without human ground truth)
    reports       PLAN / PROVENANCE / LEAKAGE reports

    .venv313/Scripts/python.exe scripts/validate_external_dataset.py inventory leakage reports
"""
from __future__ import annotations

import argparse
import collections
import csv
import datetime
import glob
import json
import os
import shutil
import sys

import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.external_validation import common as K, videos as V             # noqa: E402

CONFIG = os.path.join(ROOT, "configs", "external_validation", "candidates.yaml")
LEAKAGE_JSON = os.path.join(K.OUT_DIR, "leakage.json")


def expand(entry):
    p = entry["path"]
    absp = p if os.path.isabs(p) else os.path.join(ROOT, p)
    # only * and ? make a pattern: file names such as "... [4] vs ..." are literal
    hits = sorted(glob.glob(absp)) if any(ch in p for ch in "*?") else [absp]
    hits = [h for h in hits if os.path.isfile(h)]
    if not hits:
        return [dict(entry, missing=True)]
    if len(hits) == 1:
        return [dict(entry, original=hits[0])]
    return [dict(entry, id="%s-%d" % (entry["id"], i + 1), original=h)
            for i, h in enumerate(hits)]


def inventory(a):
    cfg = yaml.safe_load(open(CONFIG, encoding="utf-8"))
    os.makedirs(K.RAW_DIR, exist_ok=True)
    rows = []
    for e in cfg["candidates"]:
        for x in expand(e):
            if x.get("missing"):
                rows.append({"id": x["id"], "status": "MISSING", "path": x["path"]})
                print("MISSING", x["id"], x["path"])
                continue
            src = x["original"]
            if x.get("copy"):
                dst = os.path.join(K.RAW_DIR, "%s%s" % (x["id"], os.path.splitext(src)[1]))
                if not os.path.exists(dst):
                    shutil.copy2(src, dst)
                absp = dst
            else:
                absp = src
            idn = V.identity(absp)
            if x.get("copy") and V.identity(src)["sha256"] != idn["sha256"]:
                raise RuntimeError("copy of %s is not byte-identical" % src)
            st = os.stat(src)
            rows.append({
                "id": x["id"], "validation_video_id": x["id"], "group": x["group"],
                "group_meaning": K.GROUPS[x["group"]], "source": x["source"],
                "original_filename": os.path.basename(src),
                "source_path": src.replace(os.sep, "/") if x.get("copy") else K.rel(src),
                "held_at": K.rel(absp), "abs_path": absp, "copied": bool(x.get("copy")),
                "rights_status": x["rights"], "note": x.get("note"),
                "source_annotations": x.get("source_annotations"),
                "file_modified": datetime.datetime.fromtimestamp(
                    st.st_mtime, datetime.timezone.utc).isoformat(),
                "registered_at": K.now(), **{k: idn[k] for k in (
                    "sha256", "bytes", "frames", "fps", "duration_s", "resolution", "decodes")}})
            print("%-9s %s %6.0fs %s fps %s" % (x["id"], idn["sha256"][:12],
                                                 idn["duration_s"] or -1, idn["fps"],
                                                 os.path.basename(src)[:70]), flush=True)
    K.write_json(K.INVENTORY, {"created_at": K.now(), "config": K.rel(CONFIG),
                               "config_sha256": K.sha256_file(CONFIG),
                               "excluded_by_triage": cfg.get("excluded_by_triage", []),
                               "videos": rows})


def leakage(a):
    from src.external_validation import leakage as L
    inv = json.load(open(K.INVENTORY, encoding="utf-8"))
    cands = [r for r in inv["videos"] if r.get("status") != "MISSING" and r.get("decodes")]
    res = L.check(cands, log=lambda m: print(m, flush=True))
    for v in res["videos"]:
        print("%-9s %-8s %s %s" % (v["id"], v["decision"], "; ".join(v["rejection_reasons"]),
                                   "| " + "; ".join(v["notes"]) if v["notes"] else ""))
    K.write_json(LEAKAGE_JSON, res)


def candidates(a):
    """Fine-Badminton stroke starts as candidate LOCATIONS; labels hidden from the annotator."""
    inv = json.load(open(K.INVENTORY, encoding="utf-8"))
    leak = json.load(open(LEAKAGE_JSON, encoding="utf-8"))
    ok = {v["id"]: v for v in leak["videos"] if v["decision"] == "ACCEPTED"}
    events, hidden = [], []
    for r in inv["videos"]:
        if r.get("id") not in ok or not r.get("source_annotations"):
            continue
        stem = os.path.splitext(r["original_filename"])[0]
        ann = os.path.join(ROOT, r["source_annotations"], stem + "_dataframe.csv")
        if not os.path.exists(ann):
            continue
        excl = ok[r["id"]]["excluded_ranges_s"]
        for i, row in enumerate(csv.DictReader(open(ann, encoding="utf-8"))):
            start = int(row["start"])
            t = start / r["fps"] if r["fps"] else None
            if t is not None and any(a0 <= t <= a1 for a0, a1 in excl):
                continue
            cid = "%s-c%04d" % (r["id"], i)
            events.append({"candidate_id": cid, "validation_video_id": r["id"],
                           "search_start_frame": start, "search_end_frame": int(row["end"]),
                           "origin": "Fine-Badminton stroke span (location only)"})
            hidden.append({"candidate_id": cid, "source_label": row["label"],
                           "source_location": row.get("location")})
    K.write_jsonl(K.CANDIDATES, events)
    K.write_jsonl(K.CANDIDATE_HINTS, hidden)
    print("%d candidate locations in %d videos (source labels hidden in %s)" % (
        len(events), len({e["validation_video_id"] for e in events}), K.rel(K.CANDIDATE_HINTS)))


def distribution(a):
    from src.external_validation import annotation as A
    gt = A.ground_truth()
    counts = collections.Counter(r["ground_truth_class"] for r in gt)
    rows = {c: {"events": counts.get(c, 0),
                "status": "OK" if counts.get(c, 0) >= K.PREFERRED_PER_CLASS else
                "MEETS_MINIMUM" if counts.get(c, 0) >= K.MIN_PER_CLASS else
                "LOW_SAMPLE_VALIDATION"} for c in K.PRODUCTION_CLASSES}
    rej = {s: counts.get(s, 0) for s in K.REJECTION_STATES}
    doc = {"created_at": K.now(), "per_class": rows, "rejection_states": rej,
           "total_labelled": len(gt), "target": "%d per class minimum, %d preferred" % (
               K.MIN_PER_CLASS, K.PREFERRED_PER_CLASS)}
    K.write_json(os.path.join(K.OUT_DIR, "class_distribution.json"), doc)
    print(json.dumps(doc, indent=1))


QC_JSON = os.path.join(K.OUT_DIR, "annotation_qc.json")
LOCK_HISTORY = os.path.join(K.OUT_DIR, "lock_history.jsonl")


def qc(a):
    from src.external_validation import annotation as A, qc as Q
    res = Q.run(A.ground_truth(), K.jl(K.GROUND_TRUTH),
                json.load(open(K.INVENTORY, encoding="utf-8")),
                json.load(open(LEAKAGE_JSON, encoding="utf-8")))
    K.write_json(QC_JSON, res)
    print("annotation QC: %d events, %d errors, %d warnings" % (
        res["events"], res["error_count"], res["warning_count"]))
    for x in res["errors"][:50]:
        print("  ERROR  ", x["event_id"], x["problem"])
    for x in res["warnings"][:20]:
        print("  warning", x["event_id"], x["problem"])
    return res


def invalidate(a):
    """The ONLY way to change anything after a lock: archive it, record why, start again."""
    from src.external_validation import annotation as A
    if not (a.reason or "").strip():
        raise SystemExit("REFUSED: --reason is required to invalidate a lock")
    if not os.path.exists(K.LOCK):
        raise SystemExit("no lock to invalidate")
    stamp = K.now().replace(":", "").replace("-", "")[:15]
    doc = json.load(open(K.LOCK, encoding="utf-8"))
    archived = K.LOCK.replace(".json", ".invalidated-%s.json" % stamp)
    K.write_json(archived, dict(doc, invalidated_at=K.now(), invalidation_reason=a.reason))
    os.remove(K.LOCK)
    for p in (A.LOCK_FLAG(), A.INFERENCE_EVENTS):
        if os.path.exists(p):
            os.remove(p)
    blind = os.path.join(K.OUT_DIR, "predictions_blind.jsonl")
    if os.path.exists(blind):
        os.replace(blind, blind.replace(".jsonl", ".invalidated-%s.jsonl" % stamp))
    with open(LOCK_HISTORY, "a", encoding="utf-8") as fh:
        fh.write(json.dumps({"invalidated_at": K.now(), "reason": a.reason,
                             "archived_lock": K.rel(archived)}) + "\n")
    print("lock invalidated and archived as %s" % K.rel(archived))


def lock(a):
    from src.external_validation import annotation as A, manifest as MF
    gt = A.ground_truth()
    if not gt:
        raise SystemExit("REFUSED: no human ground truth - the validation set cannot be locked")
    q = qc(a)
    if q["blocking"]:
        raise SystemExit("REFUSED: annotation QC found %d error(s) - fix them in the annotation "
                         "app (re-annotate / withdraw), then lock again" % q["error_count"])
    m = MF.load()
    MF.verify(m)
    inv = json.load(open(K.INVENTORY, encoding="utf-8"))
    leak = json.load(open(LEAKAGE_JSON, encoding="utf-8"))
    accepted = {v["id"] for v in leak["videos"] if v["decision"] == "ACCEPTED"}
    used = {r["validation_video_id"] for r in gt}
    if used - accepted:
        raise SystemExit("REFUSED: ground truth on non-accepted videos %s" % sorted(used - accepted))
    vids = {r["id"]: {"sha256": V.identity(r["abs_path"])["sha256"], "held_at": r["held_at"]}
            for r in inv["videos"] if r.get("id") in used}
    for k, v in vids.items():
        rec = [r for r in inv["videos"] if r.get("id") == k][0]
        if v["sha256"] != rec["sha256"]:
            raise SystemExit("REFUSED: %s changed since inventory" % k)
    from src.stroke_multimodal import config as C
    doc = {"locked": True, "label": K.LABEL, "locked_at": K.now(),
           "video_hashes": vids, "annotation_file": K.rel(K.GROUND_TRUTH),
           "annotation_sha256": K.sha256_file(K.GROUND_TRUTH), "annotated_events": len(gt),
           "model": {"manifest": K.rel(K.MANIFEST), "manifest_sha256": K.sha256_file(K.MANIFEST),
                     "checkpoint_sha256": m["checkpoint_sha256"],
                     "model_version": m["model_version"]},
           "pipeline_fingerprint": m["pipeline_fingerprint"],
           "class_mapping": list(C.CLASS_NAMES), "class_mapping_sha256": C.class_mapping_sha256(),
           "feature_schema": C.feature_schema()["version"],
           "feature_schema_sha256": C.feature_schema()["sha256"],
           "inventory_sha256": K.sha256_file(K.INVENTORY),
           "dataset_manifest": {"inventory": K.rel(K.INVENTORY),
                                "inventory_sha256": K.sha256_file(K.INVENTORY),
                                "leakage": K.rel(LEAKAGE_JSON)},
           "accepted_video_ids": sorted(accepted),
           "annotated_video_ids": sorted(used),
           "event_ids": sorted(r["event_id"] for r in gt),
           "ground_truth_sha256": K.sha256_file(K.GROUND_TRUTH),
           "class_counts": dict(collections.Counter(r["ground_truth_class"] for r in gt)),
           "group_counts": dict(collections.Counter(
               [x for x in inv["videos"] if x.get("id") == r["validation_video_id"]][0]["group"]
               for r in gt)),
           "reviewers": sorted({r["reviewer"] for r in gt}),
           "annotation_qc": {"file": K.rel(QC_JSON), "sha256": K.sha256_file(QC_JSON),
                             "errors": q["error_count"], "warnings": q["warning_count"]},
           "leakage_sha256": K.sha256_file(LEAKAGE_JSON), "git_commit": K.git_commit(),
           "rule": "after this point labels, videos, model, thresholds, preprocessing and class "
                   "mapping may not change unless the whole run is restarted and the reason is "
                   "documented"}
    if os.path.exists(K.LOCK):
        old = json.load(open(K.LOCK, encoding="utf-8"))
        if old.get("locked"):
            raise SystemExit("REFUSED: a lock already exists; restart the run explicitly")
    # the label-free inference input is cut HERE, once, from the frozen ground truth
    ev_path = A.write_inference_events(A.strip_for_inference(gt))
    doc["inference_events_file"] = K.rel(ev_path)
    doc["inference_events_sha256"] = K.sha256_file(ev_path)
    doc["inference_fields"] = list(A.INFERENCE_FIELDS)
    from src.external_validation import criteria as CR
    doc["pass_criteria"] = CR.PASS_CRITERIA
    doc["pass_criteria_module_sha256"] = K.sha256_file(CR.__file__)
    K.write_json(K.LOCK, doc)
    # the flag carries the lock's own hash: a hand-edited lock no longer verifies
    K.write_json(A.LOCK_FLAG(), {"locked_at": doc["locked_at"],
                                 "lock_sha256": K.sha256_file(K.LOCK)})
    with open(LOCK_HISTORY, "a", encoding="utf-8") as fh:
        fh.write(json.dumps({"locked_at": doc["locked_at"], "events": len(gt),
                             "lock_sha256": K.sha256_file(K.LOCK)}) + "\n")
    print("locked: %d events, annotation %s" % (len(gt), doc["annotation_sha256"][:12]))


def reports(a):
    from scripts import external_validation_reports as R
    R.dataset_reports()


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("stages", nargs="+", choices=["inventory", "leakage", "candidates", "qc",
                                                   "distribution", "lock", "invalidate",
                                                   "reports"])
    ap.add_argument("--reason", help="invalidate: why the lock is being invalidated")
    a = ap.parse_args()
    for s in a.stages:
        {"inventory": inventory, "leakage": leakage, "candidates": candidates, "qc": qc,
         "distribution": distribution, "lock": lock, "invalidate": invalidate,
         "reports": reports}[s](a)


if __name__ == "__main__":
    main()
