"""
Train the shuttle detector — RF-DETR Medium on rfdetr_data/shuttle_tiled.

Config rationale (RTX 3060, 12 GB):
  variant      Medium. Same Apache-2.0 family as the person model.
  resolution   1024. Tiles are 256px, so this is a 4.0x upscale -> a 7px shuttle
               spans 28px = 1.75 feature cells at stride 16. The 1344 ideal (2.31
               cells) is a 5.25x upscale and will not fit 12 GB at a usable batch
               size; 1024 keeps the shuttle above one cell, which full-frame
               training never achieved (0.92 cells).
  num_queries  10. At most a handful of shuttles land in one 256px tile.
  batch        3 x 5 accum = effective 15. Batch-2 measured 7.0 GB of 12 GB, so
               there was headroom; batch-3 cuts the step count by a third and should
               land near 9.7 GB. (Batch-4 at this resolution would be ~12.2 GB — OOM.)
  epochs       15 hard cap. Measured epoch time at batch-2 was ~90 min, so 30 epochs
               was ~45 h. Batch-3 should bring that to ~60 min.
  stopping     patience 3, min_delta 0.001. The default patience is 10, which at this
               epoch cost means waiting ~10 h past convergence before stopping.
               Checkpoints every 2 epochs so a kill never loses much.

INFERENCE MUST ALSO BE TILED. Slice the frame into 256px crops with 64px overlap,
run each, offset boxes by (ox, oy), then NMS across tiles. Feeding a whole frame
to this model shows it the wrong scale and it will detect nothing.

Usage:
    python train_shuttle.py
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "rfdetr_data", "shuttle_tiled")
OUT = os.path.join(HERE, "runs", "shuttle_medium_1024")


def main():
    import torch
    from rfdetr import RFDETRMedium

    if not torch.cuda.is_available():
        sys.exit("No CUDA device — refusing to start a transformer detector on CPU.")
    print(f"device : {torch.cuda.get_device_name(0)} "
          f"({torch.cuda.get_device_properties(0).total_memory / 1024**3:.1f} GB)")
    print(f"data   : {DATA}")
    print(f"output : {OUT}\n")
    os.makedirs(OUT, exist_ok=True)

    model = RFDETRMedium(resolution=1024, num_queries=10)
    model.train(
        dataset_dir=DATA,
        output_dir=OUT,
        epochs=15,
        batch_size=3,
        grad_accum_steps=5,
        lr=1e-4,
        lr_encoder=1.5e-5,
        warmup_epochs=2,
        early_stopping=True,
        early_stopping_patience=3,
        early_stopping_min_delta=0.001,
        checkpoint_interval=2,
        num_workers=4,
        run_test=True,
        tensorboard=True,
    )
    print("\ndone ->", OUT)


if __name__ == "__main__":
    main()
