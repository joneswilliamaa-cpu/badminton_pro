"""
Fit the side emission on TRAIN videos and report its leave-one-video-out behaviour.

    .venv313/Scripts/python.exe -m src.contact.fit_association

WHAT IS FITTED AND WHERE IT IS ALLOWED TO LOOK
    Eight weights and a bias, on the eight TRAIN videos, at ANNOTATED contact frames, against
    the ANNOTATED side. Neither val, nor test, nor the unseen video is read by this script -
    there is no code path here that can reach them, because `CD.videos_for("train")` is the
    only partition it asks for.

WHY LEAVE-ONE-VIDEO-OUT AND NOT A RANDOM SPLIT
    Contacts inside one video are not independent: the same two players, the same camera, the
    same court annotation. A random split over contacts would put near-duplicates on both
    sides and report a number that does not survive a new video. The video is the unit of
    independence, so the video is what is held out, and the per-video spread is printed rather
    than only the mean - one of the eight scores 0.75 while three score above 0.93, and that
    spread is the honest description of this cue.

WHY FIT AT ANNOTATED CONTACT FRAMES RATHER THAN AT PREDICTED ONES
    The emission answers "given that a contact happened here, who hit it". Fitting it on
    predicted frames would fold the detector's own temporal error into the weights and make the
    association depend on which detector produced the candidate. Annotated frames keep the two
    layers separable. The cost is measured rather than assumed: the evaluation applies this
    emission to PREDICTED frames and reports the side accuracy it achieves there.
"""
from __future__ import annotations

import argparse
import collections
import io
import json
import os
import sys
from typing import Any, Dict, List, Sequence, Tuple

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.contact import association as CA                              # noqa: E402
from src.contact import dataset as CD                                   # noqa: E402
from src.contact import labels as CL                                    # noqa: E402

FIT_ITERS = 800
FIT_LR = 0.5
FIT_L2 = 1.0


def fit_logistic(X: np.ndarray, y: np.ndarray, iters: int = FIT_ITERS,
                 lr: float = FIT_LR, l2: float = FIT_L2) -> np.ndarray:
    """
    Plain full-batch gradient descent on the logistic loss, with L2 on the weights only.

    Deterministic, no shuffling, no early stopping, so two runs on the same data give the same
    weights bit for bit. With 7,300 rows and nine parameters there is nothing here that needs
    a smarter optimiser, and a smarter one would only add a seed to reason about.
    """
    n, d = X.shape
    Xb = np.hstack([X, np.ones((n, 1))])
    w = np.zeros(d + 1, dtype=np.float64)
    for _ in range(int(iters)):
        p = 1.0 / (1.0 + np.exp(-np.clip(Xb @ w, -30.0, 30.0)))
        g = Xb.T @ (p - y) / n
        g[:d] += l2 * w[:d] / n
        w -= lr * g
    return w


# ---------------------------------------------------------------- data
def chains_for_video(video_id: str, fps: float = 30.0,
                     gap_seconds: float = CA.RALLY_GAP_SECONDS
                     ) -> List[List[Dict[str, Any]]]:
    """Annotated contacts of one video, grouped into chains, with features attached."""
    from src.contact.evaluate import evidence_for

    ev = evidence_for(video_id)
    court, poses, sh = ev["court"], ev["pose"], ev["shuttle"]
    contacts = sorted(CL.load_contacts(CL.BFMD, video_id),
                      key=lambda c: c["contact_frame"])
    contacts = [c for c in contacts if c.get("side")]
    frames = [c["contact_frame"] for c in contacts]
    groups = CA.build_chains(frames, fps, gap_seconds)
    out: List[List[Dict[str, Any]]] = []
    for g in groups:
        rows = []
        for i in g:
            c = contacts[i]
            r = CA.contact_side_features(court, poses, sh, c["contact_frame"])
            r["side"] = c["side"]
            r["stroke_label"] = c.get("stroke_label")
            r["rally_id"] = c.get("rally_id")
            r["frame"] = c["contact_frame"]
            rows.append(r)
        if rows:
            out.append(rows)
    return out


def design_for(chains: Sequence[Sequence[Dict[str, Any]]], mean=None, std=None
               ) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Standardised design matrix over every contact in every chain, plus the labels."""
    raw = np.empty((sum(len(c) for c in chains), CA.N_FEATURES), dtype=np.float64)
    y = np.empty(raw.shape[0], dtype=np.float64)
    at = 0
    for ch in chains:
        osc = CA._chain_oscillation(ch)
        for r, o in zip(ch, osc):
            v = dict(r["values"])
            v["osc_img_y"], v["osc_court_y"] = o
            raw[at] = [v[k] for k in CA.FEATURE_NAMES]
            y[at] = 1.0 if r["side"] == CA.SIDE_TOP else 0.0
            at += 1
    mask = np.isfinite(raw)
    if mean is None:
        mean = np.array([raw[mask[:, j], j].mean() if mask[:, j].any() else 0.0
                         for j in range(CA.N_FEATURES)])
        std = np.array([(raw[mask[:, j], j].std() or 1.0) if mask[:, j].any() else 1.0
                        for j in range(CA.N_FEATURES)])
    Xs = np.where(mask, (np.where(mask, raw, mean) - mean) / std, 0.0)
    return Xs, y, np.asarray(mean), np.asarray(std)


# ---------------------------------------------------------------- scoring
def score_chains(chains: Sequence[Sequence[Dict[str, Any]]], em: CA.SideEmission,
                 decoder: str = "viterbi") -> Dict[str, Any]:
    """
    Per-contact, chain-phase and decoded side accuracy for one set of chains.

    Scored with the decoder that is actually SERVED, so the number reported here and the number
    reported by the event evaluation differ only in the frames they are measured on - annotated
    here, predicted there - and not in the decoding.
    """
    pc_ok = pc_n = 0
    side_ok = side_n = 0
    phase_ok = phase_n = 0
    by_stroke: Dict[str, List[int]] = collections.defaultdict(lambda: [0, 0])
    by_len: Dict[int, List[int]] = collections.defaultdict(lambda: [0, 0])
    for ch in chains:
        osc = CA._chain_oscillation(ch)
        z, _mask = em.log_odds(ch, osc)
        truth = [r["side"] for r in ch]
        for k in range(len(z)):
            pc_n += 1
            pc_ok += int((CA.SIDE_TOP if z[k] > 0 else CA.SIDE_BOTTOM) == truth[k])
        fr = [int(r["frame"]) for r in ch]
        gaps = [0] + [fr[k] - fr[k - 1] for k in range(1, len(fr))]
        dec = CA.decode_chain(z, gaps, decoder)
        phase_n += 1
        phase_ok += int(dec["start_side"] == truth[0])
        for k, s in enumerate(dec["sides"]):
            good = int(s == truth[k])
            side_n += 1
            side_ok += good
            lab = ch[k].get("stroke_label") or "<none>"
            by_stroke[lab][0] += good
            by_stroke[lab][1] += 1
        L = min(len(ch), 12)
        by_len[L][0] += int(dec["start_side"] == truth[0])
        by_len[L][1] += 1
    return {
        "contacts": pc_n, "chains": phase_n,
        "per_contact_accuracy": round(pc_ok / max(1, pc_n), 6),
        "chain_phase_accuracy": round(phase_ok / max(1, phase_n), 6),
        "side_accuracy": round(side_ok / max(1, side_n), 6),
        "per_stroke_side_accuracy": {k: {"n": v[1], "accuracy": round(v[0] / max(1, v[1]), 6)}
                                     for k, v in sorted(by_stroke.items())},
        "phase_by_chain_length": {str(k): {"chains": v[1],
                                           "accuracy": round(v[0] / max(1, v[1]), 6)}
                                  for k, v in sorted(by_len.items())},
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--fps", type=float, default=30.0)
    ap.add_argument("--gap-seconds", type=float, default=CA.RALLY_GAP_SECONDS)
    ap.add_argument("--decoder", default="viterbi", choices=("viterbi", "alternating"))
    ap.add_argument("--out", default=CA.DEFAULT_EMISSION_PATH)
    ap.add_argument("--report", default=os.path.join(ROOT, "outputs", "contact",
                                                     "side_emission_report.json"))
    a = ap.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")

    videos = CD.videos_for("train")
    print(f"fitting the side emission on {len(videos)} TRAIN videos "
          f"(val/test/unseen are never read)")
    data: Dict[str, List[List[Dict[str, Any]]]] = {}
    for v in videos:
        data[v] = chains_for_video(v, a.fps, a.gap_seconds)
        print(f"  {v[:56]:<58} chains={len(data[v]):>4} "
              f"contacts={sum(len(c) for c in data[v]):>5}")

    # ---------------- leave-one-video-out
    print(f"\nleave-one-video-out (the video is the unit of independence)")
    hdr = (f"  {'held-out video':<46}{'per-contact':>12}{'phase':>9}{'side':>9}"
           f"{'contacts':>10}")
    print(hdr)
    print("  " + "-" * (len(hdr) - 2))
    loo: List[Dict[str, Any]] = []
    for held in videos:
        tr = [ch for v in videos if v != held for ch in data[v]]
        Xs, y, mean, std = design_for(tr)
        w = fit_logistic(Xs, y)
        em = CA.SideEmission(w, mean, std, CA.FEATURE_NAMES, {"fitted": True})
        s = score_chains(data[held], em, a.decoder)
        s["video_id"] = held
        loo.append(s)
        print(f"  {held[:44]:<46}{s['per_contact_accuracy']:>12.4f}"
              f"{s['chain_phase_accuracy']:>9.4f}{s['side_accuracy']:>9.4f}"
              f"{s['contacts']:>10}")
    def agg(key):
        vals = [x[key] for x in loo]
        ns = [x["contacts"] for x in loo]
        return {
            "mean_over_videos": round(float(np.mean(vals)), 6),
            "min": round(float(np.min(vals)), 6),
            "max": round(float(np.max(vals)), 6),
            "std": round(float(np.std(vals)), 6),
            "contact_weighted": round(float(np.average(vals, weights=ns)), 6),
        }
    loo_summary = {k: agg(k) for k in ("per_contact_accuracy", "chain_phase_accuracy",
                                       "side_accuracy")}
    print(f"  {'MEAN over videos':<46}"
          f"{loo_summary['per_contact_accuracy']['mean_over_videos']:>12.4f}"
          f"{loo_summary['chain_phase_accuracy']['mean_over_videos']:>9.4f}"
          f"{loo_summary['side_accuracy']['mean_over_videos']:>9.4f}")
    print(f"  {'WORST video':<46}"
          f"{loo_summary['per_contact_accuracy']['min']:>12.4f}"
          f"{loo_summary['chain_phase_accuracy']['min']:>9.4f}"
          f"{loo_summary['side_accuracy']['min']:>9.4f}")

    # ---------------- baselines under the identical decoder
    print("\nbaselines, identical chains and identical decoder")
    allch = [ch for v in videos for ch in data[v]]
    Xs, y, mean, std = design_for(allch)
    base_rows = []
    for name, idx in (("wrist_margin_px only", CA.FEATURE_NAMES.index("wrist_margin_px")),
                      ("wrist_margin_norm only",
                       CA.FEATURE_NAMES.index("wrist_margin_norm")),
                      ("osc_court_y only", CA.FEATURE_NAMES.index("osc_court_y")),
                      ("post_dy only", CA.FEATURE_NAMES.index("post_dy"))):
        w = np.zeros(CA.N_FEATURES + 1)
        w[idx] = 1.0
        em = CA.SideEmission(w, mean, std, CA.FEATURE_NAMES, {"fitted": False})
        s = score_chains(allch, em, a.decoder)
        base_rows.append({"cue": name, **{k: s[k] for k in
                                          ("per_contact_accuracy",
                                           "chain_phase_accuracy", "side_accuracy")}})
        print(f"  {name:<28}per-contact={s['per_contact_accuracy']:.4f} "
              f"phase={s['chain_phase_accuracy']:.4f} side={s['side_accuracy']:.4f}")

    # ---------------- final fit on all of train
    w = fit_logistic(Xs, y)
    em = CA.SideEmission(w, mean, std, CA.FEATURE_NAMES, {
        "fitted": True,
        "fitted_on": "BFMD train partition, annotated contact frames",
        "fitted_on_videos": list(videos),
        "fit_contacts": int(len(y)),
        "fit_chains": len(allch),
        "optimiser": (f"full-batch gradient descent, {FIT_ITERS} iterations, lr={FIT_LR}, "
                      f"l2={FIT_L2} on weights only, deterministic"),
        "validation": "leave-one-video-out inside train",
        "decoder": a.decoder,
        "leave_one_video_out": loo_summary,
        "unit_of_independence": "video",
        "never_read": ["val", "test", "unseen_video_test"],
    })
    in_sample = score_chains(allch, em, a.decoder)
    print(f"\nfit on all {len(videos)} train videos ({len(y)} contacts, "
          f"{len(allch)} chains)")
    for k, name in enumerate(CA.FEATURE_NAMES):
        print(f"  {name:<20} {w[k]:+.4f}")
    print(f"  {'bias':<20} {w[-1]:+.4f}")
    print(f"  in-sample: per-contact={in_sample['per_contact_accuracy']:.4f} "
          f"phase={in_sample['chain_phase_accuracy']:.4f} "
          f"side={in_sample['side_accuracy']:.4f}")

    path = em.save(a.out)
    report = {
        "association_version": CA.ASSOCIATION_VERSION,
        "fitted_on_videos": list(videos),
        "gap_seconds": a.gap_seconds,
        "gap_measured_on": CA.RALLY_GAP_MEASURED_ON,
        "decoder": a.decoder,
        "transition_measured_on": CA.TRANSITION_MEASURED_ON,
        "transition_lower_edges": list(CA.TRANSITION_LOWER_EDGES),
        "transition_p_same": list(CA.TRANSITION_P_SAME),
        "transition_support": list(CA.TRANSITION_SUPPORT),
        "alternation_rate_annotated": CA.ALTERNATION_RATE_ANNOTATED,
        "alternation_rate_predicted": CA.ALTERNATION_RATE_PREDICTED,
        "leave_one_video_out_per_video": loo,
        "leave_one_video_out_summary": loo_summary,
        "single_cue_baselines": base_rows,
        "in_sample": in_sample,
        "weights": {n: round(float(w[i]), 6) for i, n in enumerate(CA.FEATURE_NAMES)},
        "bias": round(float(w[-1]), 6),
        "emission_path": os.path.relpath(path, ROOT).replace("\\", "/"),
        "caveat": ("fitted at ANNOTATED contact frames; the event evaluation applies it to "
                   "PREDICTED frames and reports the side accuracy achieved there"),
    }
    os.makedirs(os.path.dirname(a.report), exist_ok=True)
    with io.open(a.report, "w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=1, ensure_ascii=False)
    print(f"\nwrote {os.path.relpath(path, ROOT)}")
    print(f"wrote {os.path.relpath(a.report, ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
