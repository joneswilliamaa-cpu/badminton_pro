"""
Build RF-DETR-ready datasets from dataset_clean/.

RF-DETR reads COCO directly: <root>/{train,valid,test}/_annotations.coco.json
so these are drop-in — no conversion step.

Produces under ./rfdetr_data/ :

  person_only/    1 class.  Every label is trustworthy. Train this today.
  person_racket/  2 classes. Blocked on racket relabelling — see WARNING.txt.

Shuttle is deliberately excluded from both. At RF-DETR's stride-16 single-scale
grid a 6.9px shuttle is 0.38 cells at the stock 560 resolution and still only
0.91 cells at 1344. It is not a detection problem; use a TrackNet-style
temporal heatmap model instead.

Usage:
    python build_rfdetr.py
"""
import collections
import json
import os
import shutil

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "dataset_clean", "badminton.v1i.coco")
OUT = os.path.join(HERE, "rfdetr_data")
SPLITS = ["train", "valid", "test"]

TASKS = {
    "person_only":   ["person"],
    "person_racket": ["person", "racket"],
}


def load(sp):
    with open(os.path.join(SRC, sp, "_annotations.coco.json"), encoding="utf-8") as f:
        return json.load(f)


def link_or_copy(src, dst):
    if os.path.exists(dst):
        return
    try:
        os.link(src, dst)
    except OSError:
        shutil.copy2(src, dst)


def build(task, keep):
    print(f"\n  {task}  classes={keep}")
    new_id = {name: i for i, name in enumerate(keep)}
    totals = collections.Counter()

    for sp in SPLITS:
        j = load(sp)
        cm = {c["id"]: c["name"] for c in j["categories"]}
        out_dir = os.path.join(OUT, task, sp)
        os.makedirs(out_dir, exist_ok=True)

        by_img = collections.defaultdict(list)
        for a in j["annotations"]:
            name = cm[a["category_id"]]
            if name in new_id:
                by_img[a["image_id"]].append((new_id[name], a))

        images, annotations = [], []
        next_img = next_ann = 0
        for im in sorted(j["images"], key=lambda i: i["file_name"]):
            anns = by_img.get(im["id"], [])
            if not anns:
                continue                      # RF-DETR tolerates empties; skip to keep it tight
            images.append({
                "id": next_img,
                "license": im.get("license", 1),
                "file_name": im["file_name"],
                "height": im["height"],
                "width": im["width"],
                "date_captured": im.get("date_captured", ""),
            })
            for cid, a in anns:
                x, y, w, h = a["bbox"]
                annotations.append({
                    "id": next_ann,
                    "image_id": next_img,
                    "category_id": cid,
                    "bbox": [round(float(v), 3) for v in (x, y, w, h)],
                    "area": round(float(w) * float(h), 3),
                    "iscrowd": 0,
                    "segmentation": [],
                })
                totals[keep[cid]] += 1
                next_ann += 1
            link_or_copy(os.path.join(SRC, sp, im["file_name"]),
                         os.path.join(out_dir, im["file_name"]))
            next_img += 1

        doc = {
            "info": {"description": f"badminton {task} — RF-DETR ready", "version": "1"},
            "licenses": [{"id": 1, "url": "https://creativecommons.org/licenses/by/4.0/",
                          "name": "CC BY 4.0"}],
            "categories": [{"id": i, "name": n, "supercategory": "badminton"}
                           for i, n in enumerate(keep)],
            "images": images,
            "annotations": annotations,
        }
        with open(os.path.join(out_dir, "_annotations.coco.json"), "w", encoding="utf-8") as f:
            json.dump(doc, f)
        print(f"    [{sp:<5}] {len(images):>5} images  {len(annotations):>6} annotations")

    print(f"    totals: {dict(totals)}")


def warning_file():
    path = os.path.join(OUT, "person_racket", "WARNING.txt")
    with open(path, "w", encoding="utf-8") as f:
        f.write(
            "DO NOT TRAIN THIS YET.\n"
            "\n"
            "Racket annotations are incomplete across the whole dataset, not just in\n"
            "isolated clips. Measured per source clip, the fraction of frames where\n"
            "#racket >= #person is:\n"
            "\n"
            "    p10 = 0.06   p25 = 0.27   p50 = 0.49   p75 = 0.60   p90 = 0.70\n"
            "    clips at >= 90% complete:  0 of 58\n"
            "    clips at >= 80% complete:  1 of 58\n"
            "\n"
            "There is no clean subset to filter down to. RF-DETR uses Hungarian\n"
            "matching with an explicit no-object class, so every visible-but-\n"
            "unlabelled racket is trained as a negative on every epoch.\n"
            "\n"
            "Fix the labels first. See ../../training/relabel_queue.csv (5,627 images,\n"
            "worst first). Then re-run remediate.py and build_rfdetr.py.\n"
        )


def main():
    if not os.path.isdir(SRC):
        raise SystemExit(f"{SRC} not found — run remediate.py first.")
    os.makedirs(OUT, exist_ok=True)
    print("building RF-DETR datasets from dataset_clean/ ...")
    for task, keep in TASKS.items():
        build(task, keep)
    warning_file()

    print(f"""
{'=' * 76}
READY TO TRAIN
{'=' * 76}

    from rfdetr import RFDETRLarge

    model = RFDETRLarge(resolution=1344, num_queries=30)
    model.train(
        dataset_dir="rfdetr_data/person_only",
        epochs=80, batch_size=2, grad_accum_steps=8,
        lr=1e-4, lr_encoder=1.5e-5, early_stopping=True,
    )

  resolution=1344  -> person sits at ~8.8 feature cells. Valid for patch-14 and
                      patch-16 variants alike (56x24, 64x21).
  num_queries=30   -> max objects per image is 6; the 300 default lets the
                      no-object class swamp the classification loss.
  If VRAM is tight: resolution=896, batch_size=1, grad_accum_steps=16.
  Person is still ~5.9 cells at 896.

person_racket/ is built but gated — read its WARNING.txt.
""")


if __name__ == "__main__":
    main()
