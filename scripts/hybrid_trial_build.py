"""
Build the frozen item set of the hybrid identity real-user trial (NON-PRODUCTION).

    HYBRID_IDENTITY_CONFIG=config/hybrid_identity.trial.yaml python scripts/hybrid_trial_build.py

Refuses to run unless the loaded configuration is a trial instance. Writes, inside the trial
namespace only (outputs/hybrid_identity_trial/):
    trial_manifest.json (+ .sha256)   the items, their pictures (sha256-pinned), their reference
                                      digests, resolver version and code fingerprint
    items/<item_id>/*.jpg             the pictures a participant sees

ITEM SELECTION (declared here, before any participant exists; never changed after a session):
  mandatory   case 1 (development clip): the crossing X12-16@161-203 and the continuity unit
              C:T12.0; case 2: the jump unit J:T35.2; the end-of-clip crossing X3-5@273-287 of
              upload_acde4ff912
  stratified  per clip, up to the numbers in PER_CLIP, crossings and continuity units chosen
              in a fixed order: internal category (model-made labels: SWAP / CONTINUE /
              UNKNOWN), then value, then id
The internal category, flags and the clip are never shown to a participant; they are only for
stratified analysis.

    ... scripts/hybrid_trial_build.py --provenance
re-runs the same selection into a temporary directory WITHOUT touching the frozen manifest,
verifies every re-rendered picture is byte-identical (sha256) to the frozen one, and writes
outputs/hybrid_identity_trial/trial_item_provenance.json: for every picture, the tracker segment,
track id and box it shows (internal; used only to derive each item's truth from adjudicated
identity ground truth, scripts/hybrid_trial_item_truth.py). The model-made category is NOT ground truth: accuracy is computed only
against independent human labels (scripts/hybrid_trial_analyze.py).
"""
from __future__ import annotations

import collections
import hashlib
import importlib.util
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.identity import persistent_identity_manager as PM              # noqa: E402
from src.identity.hybrid import config as HC                            # noqa: E402
from src.identity.hybrid import questions as Q                          # noqa: E402
from src.identity.hybrid import resolver as R                           # noqa: E402
from src.identity.hybrid import trial as TR                             # noqa: E402

MANDATORY = {"upload_85833c4c32": [("X12-16@161-203", "known_failure_case_1_crossing"),
                                   ("C:T12.0", "known_failure_case_1_continuity"),
                                   ("J:T35.2", "known_failure_case_2_jump")],
             "upload_acde4ff912": [("X3-5@273-287", "end_of_clip_crossing")]}
PER_CLIP = {"upload_85833c4c32": (3, 2), "heldout_ashith_1000": (3, 2),
            "heldout_compilation_560": (3, 1), "upload_0e46ae10d1": (0, 1),
            "video5_s0": (1, 0), "upload_acde4ff912": (0, 0)}   # (crossings, continuity)
RIGHTS = {"f274affa4d4f": "NEEDS_HUMAN_RIGHTS_REVIEW (config/stroke_video_rights_registry.json)",
          "ace52375cd24": "NEEDS_HUMAN_RIGHTS_REVIEW (config/stroke_video_rights_registry.json)"}


def _load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, "scripts",
                                                                     f"{name}.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


HBM = _load("hybrid_identity_benchmark")
PROVENANCE = {}
PB, B5, B6, BENCH = HBM.PB, HBM.B5, HBM.B6, HBM.BENCH


def sha_file(p):
    return TR.file_sha256(p)


def label_category_event(tab, ev):
    a, b = ev["tracks"]
    w = ev["windows"]
    p = [HBM._window_person(tab, a, *w[str(a)]["before"]),
         HBM._window_person(tab, a, *w[str(a)]["after"]),
         HBM._window_person(tab, b, *w[str(b)]["before"]),
         HBM._window_person(tab, b, *w[str(b)]["after"])]
    if None in p or "MIXED" in p or p[0] == p[2]:
        return "UNKNOWN"
    if p[0] == p[1] and p[2] == p[3]:
        return "CONTINUE"
    if p[0] == p[3] and p[2] == p[1]:
        return "SWAP"
    return "UNKNOWN"


def label_category_unit(tab, f, decs, u):
    tops = []
    for iid in u["pieces"]:
        c = HBM.people(tab, f, decs[iid]) if iid in decs else collections.Counter()
        if sum(c.values()) < 5:
            return "UNKNOWN"
        pp, n = c.most_common(1)[0]
        if n / sum(c.values()) < HBM.PURE:
            return "UNKNOWN"
        tops.append(pp)
    return "CONTINUE" if len(set(tops)) == 1 else "SWAP"


def render(video, jobs, out_dir):
    """jobs: [(filename, frame, [(bbox, label or None)], crop_mode)] -> {filename: sha256}"""
    import cv2
    os.makedirs(out_dir, exist_ok=True)
    cap = cv2.VideoCapture(video)
    shas = {}
    try:
        for fname, frame, boxes, mode in jobs:
            cap.set(cv2.CAP_PROP_POS_FRAMES, int(frame))
            ok, img = cap.read()
            if not ok or img is None:
                continue
            xs = [v for b, _ in boxes for v in (b[0], b[2])]
            ys = [v for b, _ in boxes for v in (b[1], b[3])]
            w, h = max(xs) - min(xs), max(ys) - min(ys)
            pad = 0.15 if mode == "person" else 0.35
            if mode == "pair":
                for b, lab in boxes:
                    c = (0, 200, 255) if lab == "1" else (255, 80, 200)
                    cv2.rectangle(img, (int(b[0]), int(b[1])), (int(b[2]), int(b[3])), c, 2)
                    cv2.putText(img, lab, (int(b[0]), max(12, int(b[1]) - 4)),
                                cv2.FONT_HERSHEY_SIMPLEX, 0.6, c, 2)
            x1, y1 = max(0, int(min(xs) - pad * w)), max(0, int(min(ys) - pad * h))
            x2 = min(img.shape[1], int(max(xs) + pad * w))
            y2 = min(img.shape[0], int(max(ys) + pad * h))
            crop = img[y1:y2, x1:x2]
            if not crop.size:
                continue
            path = os.path.join(out_dir, fname)
            cv2.imwrite(path, crop, [int(cv2.IMWRITE_JPEG_QUALITY), 90])
            shas[fname] = sha_file(path)
    finally:
        cap.release()
    return shas


def build_clip(name, cfg, items_root, n_item0):
    meta = B5.CLIPS[name]
    m, _info = B6.VB.load_clip(name)
    video = PB.B51.video_of(name)
    vsha = TR.file_sha256(video)
    gt = json.load(open(os.path.join(B5.GT_DIR, meta["gt"]), encoding="utf-8"))
    tab = BENCH.gt_table(gt, m)
    res = R.HybridIdentityResolver(cfg, PB.HB.raw_section())
    base0 = res.finalize(m, [])
    hyb = res.resolve(m, video_id=name, base0=base0)["hybrid"]
    f = base0[1]
    fps = float(f.fps or 30.0)
    by_t = {t.id: t for t in f.tracklets}
    decs = {d["identity_segment_id"]: d for d in hyb["decisions"]}
    cuts = sorted(int(c["frame"]) for c in (res.finalize(m, [])[0].get("camera_cuts") or []))
    events = {e["event_id"]: e for e in hyb["crossing_events"]
              if e["outcome"] == "NEEDS_USER_CONFIRMATION"}
    units = {u["target"]: u for u in hyb["verdict_units"]}
    chosen = []
    for target, cat in MANDATORY.get(name, []):
        if target in events or target in units:
            chosen.append((target, cat))
        else:
            print(f"  MANDATORY item {target} not available in this resolution", flush=True)
    n_x, n_c = PER_CLIP.get(name, (0, 0))
    order = {"SWAP": 0, "CONTINUE": 1, "UNKNOWN": 2}
    ev_c = sorted(((label_category_event(tab, e), -int(e.get("value") or 0), eid)
                   for eid, e in events.items() if eid not in dict(chosen)),
                  key=lambda x: (order[x[0]], x[1], x[2]))
    un_c = sorted(((label_category_unit(tab, f, decs, u), -int(u["value"]), t)
                   for t, u in units.items() if u["value"] >= 30 and t not in dict(chosen)),
                  key=lambda x: (order[x[0]], x[1], x[2]))
    chosen += [(eid, f"crossing_{cat.lower()}") for cat, _, eid in ev_c[:n_x]]
    chosen += [(t, f"continuity_{cat.lower()}") for cat, _, t in un_c[:n_c]]
    model_cat = {eid: label_category_event(tab, e) for eid, e in events.items()}
    model_cat.update({t: label_category_unit(tab, f, decs, u) for t, u in units.items()})
    coverage = {"askable_crossings": dict(collections.Counter(
                    model_cat[e] for e in events)),
                "continuity_units_value_ge_30": dict(collections.Counter(
                    model_cat[t] for t, u in units.items() if u["value"] >= 30))}
    print(f"  candidate coverage (MODEL_MADE labels): {coverage}", flush=True)
    out = []
    for k, (target, cat) in enumerate(chosen):
        prov = {}
        item_id = f"i{n_item0 + k:02d}"
        d_out = os.path.join(items_root, item_id)
        rel = os.path.relpath(d_out, ROOT).replace("\\", "/")
        if target in units:
            u = units[target]
            jobs, labels = [], []
            for j, iid in enumerate(u["pieces"]):
                d = decs[iid]
                t = by_t.get(d["track_segment_id"])
                obs = [o for o in (t.real_obs if t else [])
                       if d["frame_start"] <= o.frame <= d["frame_end"]]
                reps = PM.representative_frames(f, R.as_simple_segment(
                    d["track_segment_id"], d["frame_start"], d["frame_end"], obs),
                    3 if len(u["pieces"]) <= 4 else 2, 0.5) if obs else []
                for r_ in reps:
                    fn = f"m{j + 1}_{r_['frame']}.jpg"
                    jobs.append((fn, r_["frame"], [(r_["bbox"], None)], "person"))
                    labels.append((fn, f"Moment {j + 1}", r_["frame"]))
                    prov[fn] = {"frame": int(r_["frame"]), "boxes": [
                        {"track_segment_id": d["track_segment_id"], "moment": j + 1,
                         "bbox": [float(v) for v in r_["bbox"]]}]}
            shas = render(video, jobs, d_out)
            kind = Q.CONTINUITY
            images = [{"label": lab, "path": f"{rel}/{fn}", "sha256": shas[fn],
                       "frame": fr, "time_s": round(fr / fps, 2)}
                      for fn, lab, fr in labels if fn in shas]
            sequence = []
            flags = {"jump": bool(u.get("jump"))}
            ref_digest = u["ref_digest"]
        else:
            ev = events[target]
            jobs, labels = [], []
            for pi, X in enumerate(ev["tracks"]):
                w = ev["windows"][str(X)]
                segs = ev["track_segments"][str(X)]
                for side in ("before", "after"):
                    t = by_t.get(segs[side])
                    lo, hi = w[side]
                    obs = [o for o in (t.real_obs if t else []) if lo <= o.frame <= hi]
                    reps = PM.representative_frames(f, R.as_simple_segment(
                        segs[side], lo, hi, obs), 2, 0.5) if obs else []
                    for r_ in reps:
                        fn = f"p{pi + 1}_{side}_{r_['frame']}.jpg"
                        jobs.append((fn, r_["frame"], [(r_["bbox"], None)], "person"))
                        labels.append((fn, f"Player {pi + 1} {side}", r_["frame"]))
                        prov[fn] = {"frame": int(r_["frame"]), "boxes": [
                            {"track_segment_id": segs[side], "player": pi + 1, "side": side,
                             "bbox": [float(v) for v in r_["bbox"]]}]}
            f0, f1 = ev["frames"]
            seq_frames = list(range(max(0, f0 - 15), f1 + 16, max(1, (f1 - f0 + 30) // 8)))[:10]
            seq_jobs = []
            for fr in seq_frames:
                boxes, pb = [], []
                for pi, X in enumerate(ev["tracks"]):
                    for sid in sorted({v for v in ev["track_segments"][str(X)].values() if v}):
                        t = by_t.get(sid)
                        o = next((o for o in (t.real_obs if t else []) if o.frame == fr), None)
                        if o is not None:
                            boxes.append((list(o.bbox), str(pi + 1)))
                            pb.append({"track_segment_id": sid, "player": pi + 1,
                                       "bbox": [float(v) for v in o.bbox]})
                            break
                if len(boxes) == 2:
                    seq_jobs.append((f"seq_{fr}.jpg", fr, boxes, "pair"))
                    prov[f"seq_{fr}.jpg"] = {"frame": int(fr), "boxes": pb}
            shas = render(video, jobs + seq_jobs, d_out)
            kind = Q.CROSSING
            images = [{"label": lab, "path": f"{rel}/{fn}", "sha256": shas[fn],
                       "frame": fr, "time_s": round(fr / fps, 2)}
                      for fn, lab, fr in labels if fn in shas]
            sequence = [{"path": f"{rel}/{fn}", "sha256": shas[fn], "frame": fr,
                         "time_s": round(fr / fps, 2)}
                        for fn, fr, _b, _m in seq_jobs if fn in shas]
            near_cut = any(abs(c - f0) <= fps or abs(c - f1) <= fps for c in cuts)
            flags = {"near_camera_cut": near_cut, "crossing_frames": f1 - f0 + 1,
                     "same_half": ev["same_half"]}
            ref_digest = ev["ref_digest"]
        PROVENANCE[item_id] = {"clip": name, "target": target, "pictures": {
            f"{rel}/{fn}": dict(p_, sha256=shas.get(fn)) for fn, p_ in prov.items()
            if fn in shas}}
        out.append({"item_id": item_id, "kind": kind, "question": Q.TEXT[kind],
                    "choices": Q.CHOICES[kind], "images": images, "sequence": sequence,
                    "internal": {"clip": name, "target": target, "category": cat,
                                 "category_source": "MODEL_MADE labels (selection only)",
                                 "model_category": model_cat.get(target, "UNKNOWN"),
                                 "flags": flags, "ref_digest": ref_digest,
                                 "source_video_sha256": vsha,
                                 "rights_status": RIGHTS.get((vsha or "")[:12],
                                                             "NO_RIGHTS_RECORD")}})
        print(f"  {item_id} {kind:10s} {target:22s} {cat:36s} pictures {len(images)} "
              f"sequence {len(sequence)}", flush=True)
    return out, coverage


def provenance(cfg, root, man_path) -> int:
    """Re-run the frozen selection into a temporary directory; never touches the manifest."""
    import shutil
    import tempfile
    frozen = json.load(open(man_path, encoding="utf-8"))
    pinned = open(man_path + ".sha256").read().strip()
    if TR.file_sha256(man_path) != pinned:
        print("refused: the frozen manifest does not match its pinned sha256", flush=True)
        return 2
    tmp = tempfile.mkdtemp(prefix="trial_prov_", dir=root)
    try:
        items = []
        for name in PER_CLIP:
            print(name, flush=True)
            got, _cov = build_clip(name, cfg, os.path.join(tmp, "items"), len(items) + 1)
            items += got
        fz = {it["item_id"]: it for it in frozen["items"]}
        problems = []
        for it in items:
            f = fz.get(it["item_id"])
            if f is None or f["internal"]["target"] != it["internal"]["target"]:
                problems.append(f"{it['item_id']}: selection differs from the frozen manifest")
                continue
            want = {os.path.basename(im["path"]): im["sha256"]
                    for im in f["images"] + list(f.get("sequence") or [])}
            got = {os.path.basename(im["path"]): im["sha256"]
                   for im in it["images"] + list(it.get("sequence") or [])}
            if want != got:
                problems.append(f"{it['item_id']}: re-rendered pictures differ")
        out = {"schema": "hybrid_trial_item_provenance/1", "manifest_sha256": pinned,
               "built_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
               "verified_byte_identical": not problems and len(items) == len(fz),
               "problems": problems,
               "note": "INTERNAL. Never shown to participants. Picture paths are the frozen "
                       "manifest's; every picture was re-rendered from the same selection and "
                       "compared by sha256.",
               "items": {}}
        for iid, p in PROVENANCE.items():
            f = fz.get(iid)
            if f is None:
                continue
            rel_frozen = os.path.dirname(f["images"][0]["path"])
            out["items"][iid] = {"clip": p["clip"], "target": p["target"], "kind": f["kind"],
                                 "pictures": {f"{rel_frozen}/{os.path.basename(k)}": v
                                              for k, v in p["pictures"].items()}}
        dst = os.path.join(root, "trial_item_provenance.json")
        with open(dst, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(out, fh, indent=1)
        print("written", dst, "verified_byte_identical:", out["verified_byte_identical"],
              problems[:5], flush=True)
        return 0 if out["verified_byte_identical"] else 1
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main() -> int:
    cfg = HC.load()
    if cfg["instance"] != "trial" or not cfg["trial"]["enabled"]:
        print("refused: set HYBRID_IDENTITY_CONFIG=config/hybrid_identity.trial.yaml "
              "(a trial instance)", flush=True)
        return 2
    root = HC.store_root(cfg)
    items_root = os.path.join(root, "items")
    man_path = TR._abs(cfg["trial"]["manifest"])
    if "--provenance" in sys.argv[1:]:
        return provenance(cfg, root, man_path)
    if os.path.exists(man_path):
        print(f"refused: {man_path} exists - a trial manifest is frozen once built; build a "
              f"new version under a new name", flush=True)
        return 2
    items, coverage = [], {}
    for name in PER_CLIP:
        print(name, flush=True)
        got, coverage[name] = build_clip(name, cfg, items_root, len(items) + 1)
        items += got
    man = {"schema": "hybrid_trial_manifest/1", "built_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
           "trial_version": TR.TRIAL_VERSION, "resolver_version": R.RESOLVER_VERSION,
           "code_fingerprint": HC.code_fingerprint(), "config_digest": HC.digest(cfg),
           "config_path": os.path.relpath(HC.config_path(), ROOT),
           "selection_rule": __doc__.split("ITEM SELECTION")[1].split("The internal")[0].strip(),
           "split_note": "every trial clip is DEVELOPMENT footage (the dev and validation sources "
                         "were used to design the policy): a usability trial, never a final test",
           "candidate_coverage_model_made": coverage,
           "items": items}
    os.makedirs(os.path.dirname(man_path), exist_ok=True)
    with open(man_path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(man, fh, indent=1)
    h = TR.file_sha256(man_path)
    with open(man_path + ".sha256", "w", encoding="utf-8") as fh:
        fh.write(h + "\n")
    print("written", man_path, h[:16], len(items), "items")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
