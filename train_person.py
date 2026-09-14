"""
Train the person detector — RF-DETR Medium on rfdetr_data/person_only.

Config rationale (RTX 3060, 12 GB):
  variant      Medium. Apache-2.0, the current efficient family, real-time at deploy.
  resolution   768. RF-DETR is single-scale at stride 16, so a 67px person spans
               67 * (768/640) / 16 = 5.0 feature cells — comfortably above the ~2
               needed. The 1344 figure quoted earlier was sized for RACKET (2.33c);
               person_only has no racket, so that resolution buys nothing and would
               not fit 12 GB.
  num_queries  30. Max objects per image in this corpus is 6. RF-DETR defaults to
               300; the surplus lets the no-object class dominate the classification
               loss and slows bipartite matching convergence. Decreasing queries is
               supported when loading pretrained weights; increasing is not.
  batch        4 x 4 accum = effective 16.
  init         COCO-pretrained. Never from scratch — 6,984 images is 5.9% of COCO,
               and DETR-family models need hundreds of epochs to converge cold.

Usage:
    python train_person.py
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "rfdetr_data", "person_only")
OUT = os.path.join(HERE, "runs", "person_medium_768")


def main():
    import torch
    from rfdetr import RFDETRMedium

    if not torch.cuda.is_available():
        sys.exit("No CUDA device — refusing to start a transformer detector on CPU.")
    name = torch.cuda.get_device_name(0)
    vram = torch.cuda.get_device_properties(0).total_memory / 1024 ** 3
    print(f"device : {name}  ({vram:.1f} GB)")
    print(f"data   : {DATA}")
    print(f"output : {OUT}\n")
    os.makedirs(OUT, exist_ok=True)

    model = RFDETRMedium(resolution=768, num_queries=30)
    model.train(
        dataset_dir=DATA,
        output_dir=OUT,
        epochs=60,
        batch_size=4,
        grad_accum_steps=4,
        lr=1e-4,
        lr_encoder=1.5e-5,
        warmup_epochs=3,
        early_stopping=True,
        checkpoint_interval=10,
        num_workers=4,
        run_test=True,
        tensorboard=True,
    )
    print("\ndone ->", OUT)


if __name__ == "__main__":
    main()
