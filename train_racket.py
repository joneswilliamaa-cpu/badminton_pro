"""
Train the racket detector — RF-DETR Medium on rfdetr_data/racket_clean.

Config rationale (RTX 3060, 12 GB):
  resolution   1152. Racket median is 18.1px, so at stride 16 it spans
               18.1 * (1152/640) / 16 = 2.03 feature cells — just over the ~2 a
               transformer detector needs. 1024 gives only 1.81. 1152 is divisible
               by both 16 and 64.
  num_queries  20. At most a handful of rackets per frame.
  batch        2 x 8 accum = effective 16. 1152 gives (1152/16)^2 = 5184 tokens;
               the shuttle run measured 7.8 GB at 4096 tokens x batch 3, so batch 2
               here is a comparable load with margin.
  epochs       25 cap, patience 3. Only 2,964 training frames, so epochs are cheap.

DATA CAVEAT
  Frames were kept only where #racket >= #person, which removes false negatives but
  also selects for frames whose rackets were easy to see. Test mAP will read high
  relative to production frames with occluded or motion-blurred rackets.

Usage:
    python train_racket.py
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "rfdetr_data", "racket_clean")
OUT = os.path.join(HERE, "runs", "racket_medium_1152")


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

    model = RFDETRMedium(resolution=1152, num_queries=20)
    model.train(
        dataset_dir=DATA,
        output_dir=OUT,
        epochs=25,
        batch_size=2,
        grad_accum_steps=8,
        lr=1e-4,
        lr_encoder=1.5e-5,
        warmup_epochs=2,
        early_stopping=True,
        early_stopping_patience=3,
        early_stopping_min_delta=0.001,
        checkpoint_interval=5,
        num_workers=4,
        run_test=True,
        tensorboard=True,
    )
    print("\ndone ->", OUT)


if __name__ == "__main__":
    main()
