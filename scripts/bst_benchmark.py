"""
BST compute cost (`bst_benchmark/1`): latency, model size and memory of the vendored BST_CG_AP and
of the input preparation. COMPUTE COST ONLY.

The weights are deterministic and UNTRAINED (no pretrained checkpoint is registered), so nothing
here says anything about accuracy. Cost does not depend on the weights' values: the same
architecture and shapes run the same operations.

    python scripts/bst_benchmark.py            print
    python scripts/bst_benchmark.py --write    also outputs/stroke_classification/bst/benchmark.json

GPU numbers are taken in a process that shares the GPU with whatever else is running; peak
memory is this process's own allocation (torch.cuda.max_memory_allocated), not the device total.
"""
from __future__ import annotations

import datetime
import json
import os
import platform
import statistics
import sys
import tempfile
import time
import tracemalloc

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import numpy as np                                                       # noqa: E402
import torch                                                             # noqa: E402

from src.stroke_bst import classifier as C                              # noqa: E402
from src.stroke_bst import model as M                                   # noqa: E402
from src.stroke_bst import segmentation as SEG                          # noqa: E402

OUT = os.path.join(ROOT, "outputs", "stroke_classification", "bst", "benchmark.json")
H = [[0.01, 0.0, 0.0], [0.0, 0.02, 0.0], [0.0, 0.0, 1.0]]
VIDEO = {"fps": 30.0, "width": 1280, "height": 720, "match_format": "SINGLES"}


def det_net(in_dim, seq, ncls):
    net = M.build(in_dim, seq, ncls)
    with torch.no_grad():
        for k, (n, p) in enumerate(net.state_dict().items()):
            if p.dtype.is_floating_point:
                z = np.random.default_rng(10000 + k).standard_normal(size=tuple(p.shape))
                p.copy_(torch.from_numpy(1.0 + 0.2 * np.abs(z) if n.endswith("running_var")
                                         else z / np.sqrt(max(1, int(np.prod(p.shape[1:])))))
                        .to(p.dtype))
    return net.eval()


def _player(tid, ax, ay):
    kp = [(ax + (j % 5 - 2) * 6.0, ay - 160.0 + j * 9.0) for j in range(17)]
    kp[15], kp[16] = (ax - 5.0, ay), (ax + 5.0, ay)
    xs, ys = [p[0] for p in kp], [p[1] for p in kp]
    return {"bbox": [min(xs) - 5, min(ys) - 5, max(xs) + 5, max(ys) + 5], "local_track_id": tid,
            "provenance": "detected", "is_player": True,
            "pose": {"status": "MEDIUM",
                     "keypoints": [{"x": x, "y": y, "confidence": 0.9} for x, y in kp]}}


def record(f):
    return {"frame_index": f, "timestamp_seconds": f / 30.0,
            "players": [_player(1, 300.0, 150.0), _player(2, 300.0, 550.0)],
            "shuttle": {"bbox": [637, 357, 643, 363], "provenance": "DETECTOR",
                        "temporal_status": "ACCEPTED", "confidence": 0.8},
            "court": {"valid": True, "homography_image_to_court": H}}


def _ms(fn, warm, reps, sync):
    for _ in range(warm):
        fn()
    out = []
    for _ in range(reps):
        if sync:
            torch.cuda.synchronize()
        t = time.perf_counter()
        fn()
        if sync:
            torch.cuda.synchronize()
        out.append((time.perf_counter() - t) * 1000)
    out.sort()
    return {"median_ms": round(statistics.median(out), 3),
            "p90_ms": round(out[int(0.9 * (len(out) - 1))], 3), "reps": reps}


def model_cost():
    rows = []
    devices = ["cpu"] + (["cuda"] if torch.cuda.is_available() else [])
    for seq in (30, 100):
        net0 = det_net(72, seq, 25)
        params = sum(p.numel() for p in net0.parameters())
        for dev in devices:
            net = net0.to(dev)
            for b in (1, 16):
                rng = np.random.default_rng(seq * 100 + b)
                args = (torch.from_numpy(rng.normal(size=(b, seq, 2, 72)).astype(np.float32)),
                        torch.from_numpy(rng.uniform(size=(b, seq, 2)).astype(np.float32)),
                        torch.from_numpy(rng.uniform(size=(b, seq, 2, 2)).astype(np.float32)),
                        torch.full((b,), seq, dtype=torch.int64))
                args = tuple(a.to(dev) for a in args)
                if dev == "cuda":
                    torch.cuda.empty_cache()
                    torch.cuda.reset_peak_memory_stats()
                    base = torch.cuda.memory_allocated()

                def fwd():
                    with torch.inference_mode():
                        net(*args)
                t = _ms(fwd, 5, 30 if dev == "cuda" or b == 1 else 15, dev == "cuda")
                row = {"device": dev, "seq_len": seq, "batch": b, **t,
                       "per_event_ms": round(t["median_ms"] / b, 3), "params": params,
                       "weights_mb_fp32": round(params * 4 / 2 ** 20, 2)}
                if dev == "cuda":
                    row["peak_cuda_mb_above_weights_and_inputs"] = round(
                        (torch.cuda.max_memory_allocated() - base) / 2 ** 20, 2)
                    row["cuda_mb_allocated_total"] = round(torch.cuda.max_memory_allocated()
                                                           / 2 ** 20, 2)
                rows.append(row)
            net0 = net.cpu()
    return rows


def preparation_cost():
    tmp = tempfile.mkdtemp(prefix="bst_bench_")
    out = []
    for seg, seq in (("middle_in_a_sec", 30), ("between_2_hits_with_max_limits", 100)):
        path = os.path.join(tmp, "%s.json" % seg)
        json.dump({"enabled": True, "variant": {
            "architecture": "BST_CG_AP", "taxonomy": "bst_shuttleset_merged_25", "seq_len": seq,
            "pose_style": "JnB_bone", "segmentation": seg}}, open(path, "w"))
        clf = C.BSTStrokeClassifier(C.load_config(path))
        w = {**SEG.window(300, 30.0, seg, prev_hit=270, next_hit=330), "frame_index": 300}
        recs = {f: record(f) for f in range(w["start"], w["end"])}
        t = _ms(lambda: clf.prepare_sequence(recs, w, VIDEO), 3, 30, False)
        out.append({"segmentation": seg, "window_frames": w["end"] - w["start"], **t})
    # streaming memory over a long synthetic video (input path only: no model is registered)
    path = os.path.join(tmp, "middle_in_a_sec.json")
    clf = C.BSTStrokeClassifier(C.load_config(path))
    n = 30000
    contacts = [{"event_id": str(f), "frame_index": f, "status": "CONTACT_CANDIDATE",
                 "shot_id": f} for f in range(150, n - 100, 300)]
    tracemalloc.start()
    t0 = time.perf_counter()
    k = sum(1 for _ in clf.stream((record(f) for f in range(n)), contacts, VIDEO))
    secs = time.perf_counter() - t0
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    return out, {"frames": n, "events": k, "seconds": round(secs, 2),
                 "frames_per_second": round(n / secs, 1),
                 "python_heap_peak_mb": round(peak / 2 ** 20, 2),
                 "note": "tracemalloc, Python allocations only; records are generated on the fly"}


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    prep, stream = preparation_cost()
    doc = {"version": "bst_benchmark/1",
           "measured_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
           "weights": "deterministic UNTRAINED weights: compute cost only, no accuracy meaning",
           "environment": {"python": platform.python_version(), "torch": torch.__version__,
                           "cuda": torch.cuda.get_device_name(0) if torch.cuda.is_available()
                           else None, "cpu_threads": torch.get_num_threads()},
           "model_forward": model_cost(), "input_preparation": prep, "streaming": stream}
    if "--write" in argv:
        os.makedirs(os.path.dirname(OUT), exist_ok=True)
        with open(OUT, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(doc, fh, indent=1)
    print(json.dumps(doc, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
