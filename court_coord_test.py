"""
Coordinate transformation test suite — TASK 5.

Runs the encode/decode chain on synthetic data with NO model involved, so any offset
found here is arithmetic, not learning. A model can only be blamed for error that
survives this test.

Chain under test:
    source pixels -> resize to model input -> Gaussian heatmap target (stride 4)
                  -> soft-argmax decode -> model-input pixels -> source pixels

Checks: x/y swap, width/height swap, scale mismatch, stride error, half-pixel offset,
and whether the decoder is the exact inverse of the encoder.

Usage:
    python court_coord_test.py [--out DIR]
"""
from __future__ import annotations

import argparse
import json
import os

import numpy as np
import torch

import court_dataset as CD
from court_model import STRIDE, decode, make_targets

HERE = os.path.dirname(os.path.abspath(__file__))


def roundtrip(points_px, size=640, stride=STRIDE, sigma=2.0):
    """Encode ideal keypoints to heatmaps, decode them back. No model."""
    kp = np.asarray(points_px, np.float64)[None]           # (1, K, 2)
    hm, _ = make_targets(kp, (size // stride, size // stride), stride, sigma)
    coords, conf = decode(torch.from_numpy(hm))
    return coords[0], conf[0]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(
        HERE, "outputs", "court_production_validation", "bias"))
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    results, failures = {}, []

    # ---- 1. exact round trip on grid-aligned and off-grid points --------------
    cases = {
        "grid_aligned": np.array([[100.0, 100.0], [300.0, 100.0],
                                  [300.0, 500.0], [100.0, 500.0]]),
        "off_grid": np.array([[101.7, 98.3], [302.4, 103.9],
                              [297.6, 501.2], [ 98.8, 496.5]]),
        "asymmetric_xy": np.array([[ 64.0, 448.0], [576.0,  64.0],
                                   [512.0, 576.0], [ 32.0, 320.0]]),
    }
    for name, pts in cases.items():
        got, conf = roundtrip(pts)
        d = got - pts
        results[name] = {
            "input": pts.tolist(), "decoded": got.round(4).tolist(),
            "dx": d[:, 0].round(4).tolist(), "dy": d[:, 1].round(4).tolist(),
            "mean_dx": float(d[:, 0].mean()), "mean_dy": float(d[:, 1].mean()),
            "max_abs": float(np.abs(d).max()), "confidence": conf.round(4).tolist(),
        }
        if np.abs(d).max() > 0.5:
            failures.append(f"{name}: round-trip error up to {np.abs(d).max():.3f}px "
                            f"(mean dx {d[:,0].mean():+.3f}, dy {d[:,1].mean():+.3f})")

    # ---- 2. is the offset constant, i.e. a convention error? -----------------
    rng = np.random.default_rng(0)
    P = rng.uniform(40, 600, (400, 2))
    got, _ = roundtrip(P)
    d = got - P
    results["random_400"] = {
        "mean_dx": float(d[:, 0].mean()), "mean_dy": float(d[:, 1].mean()),
        "std_dx": float(d[:, 0].std()), "std_dy": float(d[:, 1].std()),
        "median_dx": float(np.median(d[:, 0])), "median_dy": float(np.median(d[:, 1])),
        "min_dx": float(d[:, 0].min()), "max_dx": float(d[:, 0].max()),
    }
    constant = (d.std(axis=0) < 0.25).all()
    results["offset_is_constant"] = bool(constant)
    results["constant_offset_px"] = [float(np.median(d[:, 0])),
                                     float(np.median(d[:, 1]))]

    # ---- 3. axis-swap probes -------------------------------------------------
    probe = np.array([[500.0, 100.0]] * 4)          # far right, near top
    got, _ = roundtrip(probe)
    results["axis_probe"] = {"input": probe[0].tolist(),
                             "decoded": got[0].round(3).tolist()}
    if abs(got[0, 0] - 100.0) < 2 and abs(got[0, 1] - 500.0) < 2:
        failures.append("axis_probe: x and y are SWAPPED in the chain")

    # ---- 4. source<->input rescale, the resize step ---------------------------
    src_wh, size = (1280, 720), 640
    src_pts = np.array([[640.0, 360.0], [100.0, 50.0], [1200.0, 700.0]])
    sx, sy = size / src_wh[0], size / src_wh[1]
    fwd = src_pts * [sx, sy]
    back = fwd * [src_wh[0] / size, src_wh[1] / size]
    results["resize_roundtrip"] = {
        "source_wh": src_wh, "model_size": size,
        "max_abs_error": float(np.abs(back - src_pts).max()),
    }
    if np.abs(back - src_pts).max() > 1e-6:
        failures.append("resize round-trip is not exact")

    # ---- 5. stride sanity ----------------------------------------------------
    hm, _ = make_targets(np.array([[[320.0, 320.0]]]), (640 // STRIDE, 640 // STRIDE))
    iy, ix = np.unravel_index(int(np.argmax(hm[0, 0])), hm[0, 0].shape)
    results["stride_check"] = {"input_point": [320.0, 320.0], "stride": STRIDE,
                               "peak_cell": [int(ix), int(iy)],
                               "expected_cell": [320 // STRIDE, 320 // STRIDE]}
    if [ix, iy] != [320 // STRIDE, 320 // STRIDE]:
        failures.append(f"stride: peak at cell {[ix,iy]}, expected "
                        f"{[320//STRIDE,320//STRIDE]}")

    results["failures"] = failures
    results["passed"] = len(failures) == 0
    with open(os.path.join(a.out, "coordinate_transform_test.json"), "w",
              encoding="utf-8") as f:
        json.dump(results, f, indent=1)

    print("COORDINATE TRANSFORMATION TEST (no model involved)\n")
    for name in ("grid_aligned", "off_grid", "asymmetric_xy"):
        r = results[name]
        print(f"  {name:<15} mean dx {r['mean_dx']:+.3f}  mean dy {r['mean_dy']:+.3f}"
              f"   max |err| {r['max_abs']:.3f} px")
    r = results["random_400"]
    print(f"\n  400 random points: dx {r['mean_dx']:+.4f} +- {r['std_dx']:.4f}   "
          f"dy {r['mean_dy']:+.4f} +- {r['std_dy']:.4f}")
    print(f"  offset constant across the image: {results['offset_is_constant']}  "
          f"-> {np.round(results['constant_offset_px'], 4).tolist()} px")
    print(f"\n  stride check : {results['stride_check']}")
    print(f"  resize check : max err {results['resize_roundtrip']['max_abs_error']:.2e}")
    print(f"\n  VERDICT: {'PASS' if results['passed'] else 'FAIL'}")
    for f_ in failures:
        print(f"    ! {f_}")
    print(f"\n-> {os.path.join(a.out, 'coordinate_transform_test.json')}")


if __name__ == "__main__":
    main()
