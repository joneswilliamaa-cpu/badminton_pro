"""
Turn dataset_clean/ into a production training setup for a DETR-family detector.

Produces, under ./training/:

  yolo/<task>/{train,valid,test}/{images,labels}   ultralytics-format copies
  data_full.yaml       3 classes, one model            (baseline / comparison)
  data_players.yaml    person + racket, 960px          (objects >= 2 feature cells)
  data_shuttle.yaml    shuttle only, 1536px            (needs the resolution)
  relabel_queue.csv    images with rackets missing, worst first

Why the split: at DETR/RT-DETR stride 8, a racket is ~2.8 cells and a shuttle ~1.1.
One input resolution cannot serve both without wasting compute on person or
starving shuttle. Two models, two resolutions.

Usage:
    python prepare_training.py
    python prepare_training.py --skip-images     # regenerate yaml/csv only
"""
import collections
import csv
import json
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "dataset_clean", "badminton.v1i.coco")
OUT = os.path.join(HERE, "training")
SPLITS = ["train", "valid", "test"]

TASKS = {
    "full":    ["person", "racket", "shuttle"],
    "players": ["person", "racket"],
    "shuttle": ["shuttle"],
}
IMGSZ = {"full": 960, "players": 960, "shuttle": 1536}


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


def build_task(task, keep, skip_images):
    print(f"\n  task '{task}'  classes={keep}  imgsz={IMGSZ[task]}")
    kept_idx = {name: i for i, name in enumerate(keep)}
    counts = collections.Counter()
    for sp in SPLITS:
        j = load(sp)
        cm = {c["id"]: c["name"] for c in j["categories"]}
        dims = {i["id"]: (i["width"], i["height"], i["file_name"]) for i in j["images"]}

        by_img = collections.defaultdict(list)
        for a in j["annotations"]:
            name = cm[a["category_id"]]
            if name not in kept_idx:
                continue
            by_img[a["image_id"]].append((kept_idx[name], a["bbox"]))

        img_dir = os.path.join(OUT, "yolo", task, sp, "images")
        lbl_dir = os.path.join(OUT, "yolo", task, sp, "labels")
        os.makedirs(img_dir, exist_ok=True)
        os.makedirs(lbl_dir, exist_ok=True)

        n_img = 0
        for im in j["images"]:
            W, H, fn = dims[im["id"]]
            boxes = by_img.get(im["id"], [])
            # a shuttle-only model still wants negative images, but not 100% of them
            if task == "shuttle" and not boxes and n_img % 4 != 0:
                continue
            if not skip_images:
                link_or_copy(os.path.join(SRC, sp, fn), os.path.join(img_dir, fn))
            stem = os.path.splitext(fn)[0]
            with open(os.path.join(lbl_dir, stem + ".txt"), "w", encoding="utf-8") as f:
                for cid, (x, y, w, h) in boxes:
                    cx, cy = (x + w / 2) / W, (y + h / 2) / H
                    f.write(f"{cid} {cx:.6f} {cy:.6f} {w/W:.6f} {h/H:.6f}\n")
                    counts[keep[cid]] += 1
            n_img += 1
        print(f"    [{sp:<5}] {n_img:>5} images")

    yaml_path = os.path.join(OUT, f"data_{task}.yaml")
    with open(yaml_path, "w", encoding="utf-8") as f:
        f.write(f"# badminton — task '{task}'\n")
        f.write(f"# recommended imgsz: {IMGSZ[task]}\n")
        f.write(f"path: {os.path.join(OUT, 'yolo', task).replace(os.sep, '/')}\n")
        f.write("train: train/images\nval: valid/images\ntest: test/images\n\n")
        f.write(f"nc: {len(keep)}\nnames:\n")
        for i, n in enumerate(keep):
            f.write(f"  {i}: {n}\n")
    print(f"    -> {os.path.basename(yaml_path)}   instances: {dict(counts)}")


def relabel_queue():
    """Rank images by how many rackets are probably missing."""
    rows = []
    per_clip = collections.defaultdict(lambda: [0, 0])
    for sp in SPLITS:
        j = load(sp)
        cm = {c["id"]: c["name"] for c in j["categories"]}
        by = collections.defaultdict(collections.Counter)
        for a in j["annotations"]:
            by[a["image_id"]][cm[a["category_id"]]] += 1
        for im in j["images"]:
            c = by[im["id"]]
            gap = c["person"] - c["racket"]
            clip = im["file_name"].split("_jpg.rf.")[0].rsplit("-", 1)[0]
            per_clip[clip][1] += 1
            if gap > 0:
                per_clip[clip][0] += 1
                rows.append({
                    "split": sp,
                    "file_name": im["file_name"],
                    "clip": clip,
                    "person": c["person"],
                    "racket": c["racket"],
                    "shuttle": c["shuttle"],
                    "missing_rackets": gap,
                })
    rows.sort(key=lambda r: (-r["missing_rackets"], r["clip"], r["file_name"]))
    path = os.path.join(OUT, "relabel_queue.csv")
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    worst = sorted(per_clip.items(), key=lambda kv: -(kv[1][0] / max(kv[1][1], 1)))
    print(f"\n  relabel_queue.csv: {len(rows)} images need racket review")
    print(f"  worst clips (fix these first — annotator drift is per-clip):")
    for clip, (bad, tot) in worst[:10]:
        print(f"    {clip[:30]:<32} {bad:>4}/{tot:<5} frames ({100*bad/tot:5.1f}%)")
    return len(rows)


def main():
    skip = "--skip-images" in sys.argv
    if not os.path.isdir(SRC):
        raise SystemExit(f"{SRC} not found — run remediate.py first.")
    os.makedirs(OUT, exist_ok=True)
    print("building training sets from dataset_clean/ ...")
    for task, keep in TASKS.items():
        build_task(task, keep, skip)
    n = relabel_queue()

    print(f"""
{'=' * 78}
NEXT STEPS
{'=' * 78}

1. Baseline, right architecture (RT-DETR is multi-scale P3/P4/P5 — DETR is not):

     from ultralytics import RTDETR
     m = RTDETR("rtdetr-l.pt")            # COCO-pretrained; do NOT train from scratch
     m.train(data="training/data_players.yaml", imgsz=960, epochs=120,
             batch=8, optimizer="AdamW", lr0=1e-4, warmup_epochs=5, patience=30)

2. Shuttle, separately, at high resolution:

     m = RTDETR("rtdetr-l.pt")
     m.train(data="training/data_shuttle.yaml", imgsz=1536, epochs=150,
             batch=2, optimizer="AdamW", lr0=1e-4, mosaic=1.0, scale=0.9)

3. Fix the racket labels ({n} images in relabel_queue.csv) and rebuild.
   Until that is done, racket AP is measuring your annotation gaps, not the model.

Use data_full.yaml only as a comparison baseline — one resolution cannot serve
an 84px person and an 8.7px shuttle at the same time.
""")


if __name__ == "__main__":
    main()
