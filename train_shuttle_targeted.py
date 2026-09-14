"""
STEP 6 - the controlled training experiment.

    python train_shuttle_targeted.py --arm control     # ORIGINAL data, same schedule
    python train_shuttle_targeted.py --arm candidate   # TARGETED data, same schedule

TWO ARMS, ONE VARIABLE
    Both arms start from the SAME frozen baseline checkpoint and run the SAME schedule,
    optimiser, learning rate, warm-up, batch size, seed and architecture. The only thing
    that differs is the training set:

        control     rfdetr_data/shuttle_tiled       the dataset the baseline was built on
        candidate   rfdetr_data/shuttle_targeted    the same source frames, rebalanced
                                                    toward the measured failure modes

    The control is not optional. Fine-tuning any model for three more epochs will move
    its metrics; without the control, a candidate improvement cannot be attributed to the
    data rather than to the extra training. STEP 6 asks "does targeted data improve the
    failure groups", and only the difference between these two arms answers it.

WHAT IS DELIBERATELY NOT CHANGED
    Architecture (RF-DETR Medium), resolution 1024, num_queries 10, tile 256/overlap 64,
    and the evaluation methodology. STEP 6 says do not change architecture and data at
    the same time, so nothing about the model moves here.

THE BASELINE CHECKPOINT IS NEVER TOUCHED
    Output goes to runs/shuttle_medium_1024_{control,targeted}/. The script refuses to
    start if the baseline SHA-256 has changed, and refuses to write into the baseline
    directory.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from shuttle_improvement import CKPT, OUT, verify_baseline           # noqa: E402

ARMS = {
    "control":   ("rfdetr_data/shuttle_tiled",    "runs/shuttle_medium_1024_control"),
    "candidate": ("rfdetr_data/shuttle_targeted", "runs/shuttle_medium_1024_targeted"),
}

# Identical for both arms. Halved from the original 1e-4 because this is a fine-tune of a
# converged checkpoint rather than a run from COCO initialisation; 1e-4 on an already
# converged detector is a good way to destroy it in one epoch.
SCHEDULE = {
    "epochs": 3,
    "batch_size": 3,
    "grad_accum_steps": 5,
    "lr": 5e-5,
    "lr_encoder": 7.5e-6,
    "warmup_epochs": 1,
    "checkpoint_interval": 1,
    "num_workers": 4,
    "early_stopping": False,     # 3 epochs; stopping logic would differ between arms
    "run_test": False,           # the frozen test is NOT touched by training
    "tensorboard": True,
    "resolution": 1024,
    "num_queries": 10,
    "seed": 20260823,
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--arm", required=True, choices=list(ARMS))
    a = ap.parse_args()

    import torch
    if not torch.cuda.is_available():
        sys.exit("No CUDA device.")
    sha = verify_baseline()

    data_rel, out_rel = ARMS[a.arm]
    data, out = os.path.join(HERE, data_rel), os.path.join(HERE, out_rel)
    if os.path.abspath(out) == os.path.abspath(os.path.dirname(CKPT)):
        sys.exit("refusing to write into the baseline checkpoint directory")
    if not os.path.isdir(data):
        sys.exit(f"missing {data} - run build_shuttle_targeted.py --stage build")
    os.makedirs(out, exist_ok=True)

    with open(os.path.join(data, "train", "_annotations.coco.json"),
              encoding="utf-8") as f:
        n_train = len(json.load(f)["images"])
    print(f"arm        : {a.arm}")
    print(f"init from  : {os.path.relpath(CKPT, HERE)}  sha {sha[:16]}...")
    print(f"data       : {data_rel}  ({n_train} training tiles)")
    print(f"output     : {out_rel}")
    print(f"schedule   : {json.dumps(SCHEDULE)}\n", flush=True)

    torch.manual_seed(SCHEDULE["seed"])
    from rfdetr import RFDETRMedium
    model = RFDETRMedium(pretrain_weights=CKPT,
                         resolution=SCHEDULE["resolution"],
                         num_queries=SCHEDULE["num_queries"],
                         num_classes=1, trust_checkpoint=True)
    t0 = time.perf_counter()
    model.train(
        dataset_dir=data, output_dir=out,
        epochs=SCHEDULE["epochs"], batch_size=SCHEDULE["batch_size"],
        grad_accum_steps=SCHEDULE["grad_accum_steps"],
        lr=SCHEDULE["lr"], lr_encoder=SCHEDULE["lr_encoder"],
        warmup_epochs=SCHEDULE["warmup_epochs"],
        early_stopping=SCHEDULE["early_stopping"],
        checkpoint_interval=SCHEDULE["checkpoint_interval"],
        num_workers=SCHEDULE["num_workers"],
        run_test=SCHEDULE["run_test"], tensorboard=SCHEDULE["tensorboard"],
    )
    wall = time.perf_counter() - t0

    rec = {"arm": a.arm, "init_checkpoint_sha256": sha,
           "dataset": data_rel, "training_tiles": n_train,
           "output_dir": out_rel, "schedule": SCHEDULE,
           "wall_seconds": round(wall, 1),
           "wall_hours": round(wall / 3600, 3),
           "produced": sorted(f for f in os.listdir(out) if f.endswith(".pth"))}
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, f"training_{a.arm}.json"), "w", encoding="utf-8") as f:
        json.dump(rec, f, indent=1)
    # the baseline must still be intact afterwards
    assert verify_baseline() == sha, "the baseline checkpoint changed during training"
    print(f"\ndone in {wall/3600:.2f} h -> {out_rel}")
    print(json.dumps(rec, indent=1))


if __name__ == "__main__":
    main()
