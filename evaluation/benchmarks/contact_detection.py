"""
Contact detection and hitter-side attribution benchmark (SYNTHETIC_ONLY).

The production contact model (rt.contact-detector, offline TCN) and stroke model
(rt.stroke-classifier) run exactly as the dashboard runs them: ModelBundle().load() and
streamlit_app/services/contact_stroke_service.analyse over stored perception records. The records
come from src/contact_events/synthetic_rally.py, whose contact frames and hitters are KNOWN (the
generator places them; nothing is predicted and reused as truth).

Scored: event precision / recall / F1 within +-tolerance frames, timestamp error of matched
events, and side attribution (the court half of the hitter) for matched events.

Both models are REPLACEMENT_REQUIRED for commercial use and were trained on broadcast features;
generated rallies are a different feature domain, so these numbers describe the integration and
the model's behaviour on clean geometric input, not its accuracy on real matches.
"""
from __future__ import annotations

import time
from typing import Dict, List

import numpy as np

from evaluation import core as C
from evaluation.metrics import temporal_metrics as TM


def _rallies(n: int, rng) -> List[Dict]:
    from src.contact_events import synthetic_rally as SR
    out = []
    for i in range(n):
        k = int(rng.integers(3, 7))
        frame, hitter, contacts = int(rng.integers(10, 16)), int(rng.choice([1, 2])), []
        doubles = bool(i % 3 == 2)
        for _ in range(k):
            contacts.append((frame, hitter))
            frame += int(rng.integers(18, 36))
            if doubles:
                hitter = int(rng.choice([2, 4])) if hitter in (1, 3) else int(rng.choice([1, 3]))
            else:
                hitter = 1 if hitter == 2 else 2
        kw = {"contacts": tuple(contacts), "doubles": doubles,
              "video_id": "synthetic_contact_%02d" % i}
        if i % 5 == 3:
            kw["shuttle_gaps"] = [(contacts[1][0] - 4, contacts[1][0] + 2)]
        w = SR.rally(**kw)
        w["kind"] = ("doubles" if doubles else "singles") + (
            "+shuttle_gap" if "shuttle_gaps" in kw else "")
        out.append(w)
    return out


def _rate(counter, key):
    ok, bad = counter[(key, True)], counter[(key, False)]
    return ok / (ok + bad) if ok + bad else None


def run(cfg: Dict) -> List[Dict]:
    from src.contact_events import synthetic_rally as SR
    from streamlit_app.services import contact_stroke_service as CSS
    cc = cfg["contact"]
    rng = np.random.default_rng(int(cfg["seed"]))
    t0 = time.perf_counter()
    bundle = CSS.ModelBundle().load()
    load_s = time.perf_counter() - t0
    tol = int(cc["tolerance_frames"])
    per_kind: Dict[str, Dict] = {}
    all_gt = all_pred = tp = 0
    side_ok = side_n = 0
    timing = []
    stroke_labels = {}
    t1 = time.perf_counter()
    frames_total = 0
    import collections
    split, geo_stats, first_missed = collections.Counter(), collections.Counter(), 0
    for w in _rallies(int(cc["rallies"]), rng):
        res = CSS.analyse(bundle, w["records"], SR.analysis(w))
        frames_total += len(w["records"])
        ev = [e for e in (res.get("contact") or {}).get("events") or []]
        gt = [c["frame"] for c in w["contacts"]]
        pf = [int(e["frame"]) for e in ev]
        m = TM.match_events(gt, pf, tol)
        k = per_kind.setdefault(w["kind"], {"rallies": 0, "gt": 0, "pred": 0, "tp": 0})
        k["rallies"] += 1
        k["gt"] += len(gt)
        k["pred"] += len(pf)
        k["tp"] += m["tp"]
        all_gt += len(gt)
        all_pred += len(pf)
        tp += m["tp"]
        matched = {a for a, _ in m["pairs"]}
        for a, b in m["pairs"]:
            timing.append(pf[b] - gt[a])
            want = w["contacts"][a]["side"]
            got = ev[b].get("side")
            geo = ev[b].get("side_geometric")
            prev_missed = a > 0 and (a - 1) not in matched
            split[("after_missed" if prev_missed else "after_detected", got == want)] += 1
            geo_stats["ok" if geo == want else ("none" if geo is None else "wrong")] += 1
            if got is not None:
                side_n += 1
                side_ok += (str(got).lower() == str(want).lower())
        first_missed += int(0 not in matched)
        for e in (res.get("stroke") or {}).get("events") or []:
            lab = e.get("stroke_label") or e.get("status") or "UNKNOWN"
            stroke_labels[lab] = stroke_labels.get(lab, 0) + 1
    p = tp / all_pred if all_pred else None
    r = tp / all_gt if all_gt else None
    f1 = 2 * p * r / (p + r) if p and r else 0.0
    for k in per_kind.values():
        k["recall"] = k["tp"] / k["gt"] if k["gt"] else None
        k["precision"] = k["tp"] / k["pred"] if k["pred"] else None
    metrics = {"rallies": int(cc["rallies"]), "gt_contacts": all_gt, "predicted": all_pred,
               "tp": tp, "precision": p, "recall": r, "f1": f1, "tolerance_frames": tol,
               "mean_abs_timing_error_frames": float(np.mean(np.abs(timing))) if timing else None,
               "mean_signed_timing_error_frames": float(np.mean(timing)) if timing else None,
               "side_attribution_accuracy": side_ok / side_n if side_n else None,
               "side_attribution_evaluated": side_n, "by_kind": per_kind,
               "side_geometric_pass": dict(geo_stats),
               "side_geometric_accuracy": (geo_stats["ok"] / sum(geo_stats.values())
                                           if geo_stats else None),
               "side_final_accuracy_after_missed_contact": _rate(split, "after_missed"),
               "side_final_accuracy_after_detected_contact": _rate(split, "after_detected"),
               "side_final_counts": {"%s/%s" % (k[0], "ok" if k[1] else "wrong"): v
                                     for k, v in split.items()},
               "first_contact_of_rally_missed": first_missed,
               "first_contact_note": "the offline window needs context on both sides; a contact "
                                     "within the first ~15 frames of the analysed range is "
                                     "structurally undetectable",
               "stroke_label_distribution": stroke_labels,
               "stroke_accuracy": "NOT_EVALUATED_NO_ELIGIBLE_DATA (generated rallies carry no "
                                  "stroke type)",
               "contact_model_loaded": bundle.contact is not None,
               "contact_model_error": bundle.contact_error,
               "stroke_model_loaded": bundle.stroke is not None,
               "stroke_model_error": bundle.stroke_error,
               "model_load_seconds": round(load_s, 2),
               "inference_basis": "TCN over pose + shuttle evidence windows "
                                  "(src/contact/detect.py), side from the court half"}
    ck = C.checkpoint_sha("rt.contact-detector")
    rec = C.new_record("contact_detection", model_id="rt.contact-detector",
                       model_sha256=ck["disk_sha256"], config=cc,
                       dataset_id="synthetic:synthetic_rally",
                       dataset_provenance="SYNTHETIC_GENERATED (src/contact_events/synthetic_rally.py)",
                       data_kind="SYNTHETIC", ground_truth_version=SR.GENERATOR_VERSION)
    rec["metrics"] = metrics
    rec["frame_count"] = frames_total
    rec["resolution"] = list(SR.FRAME_WH)
    rec["processing_seconds"] = round(time.perf_counter() - t1, 2)
    rec["limitations"] = [
        "generated rallies: idealised pose and shuttle; the TCN was trained on broadcast "
        "features, so this is a domain-shifted behaviour test, not real accuracy",
        "real contact accuracy: NOT_EVALUATED_NO_ELIGIBLE_DATA (FINAL_TEST spent on "
        "BFMD-derived data; no cleared annotated footage)",
        "the model is REPLACEMENT_REQUIRED for commercial use"]
    rec["evidence"] = ["streamlit_app/services/contact_stroke_service.py:analyse",
                       "src/contact_events/synthetic_rally.py"]
    C.decide(rec, "SYNTHETIC_ONLY")
    return [rec]
