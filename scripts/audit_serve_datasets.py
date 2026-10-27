"""
PHASE 5A - High Serve / Low Serve / Flick Serve source audit.

    .venv313/Scripts/python.exe scripts/audit_serve_datasets.py

Every number in every report below is computed here from files on disk. Facts that cannot be
computed (URLs, licence statements, published definitions) come from
config/serve_source_registry.json, which records where each was read. Two earlier steps feed
this one and are re-run by hand, not from here, because they need a GPU or the network:

    scripts/replay_bfmd_serve_windows.py        -> reports/bfmd_serve_windows.{json,npz}
    scripts/probe_serve_feature_integration.py  -> reports/serve_integration_probe.json
    scripts/check_serve_source_leakage.py       -> reports/serve_source_leakage.json

NOTHING HERE TRAINS, LABELS OR WRITES A SPLIT
    No model, checkpoint, train/val/test manifest, oversampling or augmentation. The BFMD review
    CSV carries PROPOSALS for a human reviewer; every row is REVIEW_PENDING and no proposal is
    written into any label field anywhere.

OUTPUT
    reports/serve_dataset_audit.json
    reports/SERVE_DATASET_AUDIT.md
    reports/SERVE_DATASET_COMPARISON.csv
    reports/HIGH_LOW_SERVE_SOURCE_MATRIX.md
    reports/SERVE_FEATURE_COMPATIBILITY.md
    reports/SERVE_DOWNLOAD_RESULTS.md
    reports/BFMD_SERVE_REVIEW_CANDIDATES.csv
"""
from __future__ import annotations

import collections
import csv
import datetime
import glob
import hashlib
import io
import json
import os
import re
import statistics
import sys
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in (ROOT, os.path.join(ROOT, "scripts")):
    if p not in sys.path:
        sys.path.insert(0, p)

import serve_label_policy as POLICY                                     # noqa: E402

R = lambda *p: os.path.join(ROOT, *p)                                    # noqa: E731
REPORTS = R("reports")
REGISTRY = R("config", "serve_source_registry.json")
MANIFEST = R("data", "manifests", "production_stroke_manifest.jsonl")
CONTACTS = R("badminton_dataset", "unified", "annotations", "contacts",
             "contact_annotations.jsonl")
SHUTTLE = R("badminton_dataset", "unified", "annotations", "shuttle", "shuttle_trajectories.jsonl")
BFMD_VIDEOS = R("dataset", "BFMD_data", "videos")
BDB_JSON = R("badminton_dataset", "raw", "badmintondb", "json")
FB_DIR = R("badminton_dataset", "raw", "finebadminton")
VB_DIR = R("badminton_dataset", "raw", "videobadminton")
ZEN_DIR = R("badminton_dataset", "raw", "fine_badminton_zenodo")
PHASE5 = R("reports", "phase5_readiness.json")
REPLAY = R("reports", "bfmd_serve_windows.json")
REPLAY_NPZ = R("reports", "bfmd_serve_windows.npz")
PROBE = R("reports", "serve_integration_probe.json")
LEAKAGE = R("reports", "serve_source_leakage.json")
DEDUP = R("config", "video_dedup_registry.json")

OUT_JSON = R("reports", "serve_dataset_audit.json")
OUT_CSV_BFMD = R("reports", "BFMD_SERVE_REVIEW_CANDIDATES.csv")
OUT_CSV_CMP = R("reports", "SERVE_DATASET_COMPARISON.csv")

SERVE_CLASSES = POLICY.SERVE_CLASSES
REVIEW_PENDING = "REVIEW_PENDING"
ZENODO_SIZE = 6455837331
ZENODO_MD5 = "cb3fcaca0ae9b08c564ac2a19ae4e7a0"

# BFMD return label -> the FineBadminton hit types it names. A plain vocabulary crosswalk:
# no BFMD label is assigned a serve meaning here; the meaning is MEASURED from FineBadminton.
RETURN_CROSSWALK = {
    "net_shot": ("net shot", "cross-court net shot"), "push": ("push shot",),
    "lift": ("net lift",), "block": ("block",), "net_kill": ("net kill",),
    "smash": ("kill",), "clear": ("clear",), "drop": ("drop shot",), "drive": ("drive",),
    "press": (),
}
FAMILY_PURITY = 0.90          # a return type is SHORT/LONG-consistent at >= 90% purity


# ==================================================================== small helpers
def load(path, default=None):
    if not os.path.exists(path):
        return default
    with io.open(path, encoding="utf-8") as fh:
        return json.load(fh)


def jsonl(path, needle=None):
    with io.open(path, encoding="utf-8") as fh:
        for line in fh:
            if needle is None or needle in line:
                yield json.loads(line)


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def md5_of(path):
    h = hashlib.md5()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def pct(xs, q):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(q * len(xs)))] if xs else None


def dist(xs):
    xs = [x for x in xs if x is not None]
    if not xs:
        return {"n": 0}
    return {"n": len(xs), "p10": round(pct(xs, .10), 3), "p25": round(pct(xs, .25), 3),
            "median": round(statistics.median(xs), 3), "p75": round(pct(xs, .75), 3),
            "p90": round(pct(xs, .90), 3)}


def video_meta(path):
    import cv2
    cap = cv2.VideoCapture(path)
    ok, _ = cap.read()
    cc = int(cap.get(cv2.CAP_PROP_FOURCC))
    fps, n = cap.get(cv2.CAP_PROP_FPS), int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    meta = {"decodes": bool(ok), "fps": round(fps, 3) if fps else None, "frames": n,
            "width": int(cap.get(3)), "height": int(cap.get(4)),
            "codec": "".join(chr((cc >> 8 * i) & 255) for i in range(4)) if cc else None,
            "duration_s": round(n / fps, 2) if fps and n else None}
    cap.release()
    return meta


def rel(path):
    return os.path.relpath(path, ROOT).replace("\\", "/")


# ==================================================================== FineBadminton-20K
def fb_subtype(fa):
    return "+".join(sorted(fa.get("subtype") or [])) or "(none)"


def finebadminton(leak):
    serves = collections.Counter()
    videos = collections.defaultdict(set)
    players = collections.defaultdict(set)
    per_video_high = collections.Counter()
    gaps = collections.defaultdict(list)
    ret = collections.defaultdict(collections.Counter)
    fps_rallies = collections.Counter()
    rally_start_gap = collections.defaultdict(list)
    files = sorted(glob.glob(os.path.join(FB_DIR, "annotations", "*.json")))
    rallies = hits = 0
    for f in files:
        vid = os.path.basename(f)[:4]
        with io.open(f, encoding="utf-8") as fh:
            doc = json.load(fh)
        for r in doc:
            rallies += 1
            fps_rallies[r.get("fps")] += 1
            fps = r.get("fps") or 30.0
            hs = r.get("hitting") or []
            names = [p["name"] for p in r.get("playerList") or []]
            for i, h in enumerate(hs):
                hits += 1
                fa = h.get("Foundational Actions Level") or {}
                if fa.get("hit type") != "serve":
                    continue
                k = fb_subtype(fa)
                serves[k] += 1
                videos[k].add(vid)
                players[k].update(names)
                rally_start_gap[k].append(h["start_frame"] - r["start_frame"])
                if k == "high serve":
                    per_video_high[vid] += 1
                if i + 1 < len(hs):
                    gaps[k].append((hs[i + 1]["start_frame"] - h["start_frame"]) / fps)
                    ret[k][(hs[i + 1].get("Foundational Actions Level") or {}).get("hit type")] += 1
    registry = POLICY.load_registry()
    mapping = {k: POLICY.map_serve_label("FineBadminton-20K", k.split("+"), registry=registry)
               for k in serves}
    same = {r["finebadminton_video"] for r in (leak or {}).get("rows", [])
            if r["verdict"] == "SAME_BROADCAST"}
    in_shared = {k: sum(1 for v in videos[k] if v in same) for k in serves}
    tree = load(os.path.join(FB_DIR, "hf_video_tree.json"), [])
    return {
        "annotation_files": len(files), "rallies": rallies, "hits": hits,
        "serve_hits_by_subtype": dict(serves.most_common()),
        "videos_by_subtype": {k: len(v) for k, v in videos.items()},
        "players_by_subtype": {k: len(v) for k, v in players.items()},
        "videos_with_shared_broadcast_by_subtype": in_shared,
        "high_serve_per_video": dict(sorted(per_video_high.items())),
        "rally_fps_values": {str(k): v for k, v in fps_rallies.items()},
        "serve_to_next_hit_s": {k: dist(v) for k, v in gaps.items()},
        "return_hit_types": {k: dict(v.most_common()) for k, v in ret.items()},
        "serve_start_minus_rally_start_frames": {k: dist(v) for k, v in rally_start_gap.items()},
        "mapping": {k: {"result": m["result"], "basis": m["basis"]} for k, m in mapping.items()},
        "hosted_videos": len(tree),
        "hosted_bytes": sum(x.get("size", 0) for x in tree),
        "_gaps": gaps, "_ret": ret,
    }


def fb_sample(tree_path=os.path.join(FB_DIR, "hf_video_tree.json")):
    tree = {x["path"].split("/")[-1]: x for x in load(tree_path, [])}
    path = os.path.join(FB_DIR, "videos", "0068.mp4")
    if not os.path.exists(path):
        return {"status": "NOT_DOWNLOADED"}
    sha = sha256_of(path)
    lfs = (tree.get("0068.mp4") or {}).get("lfs") or {}
    return {"status": "DOWNLOADED", "url": ("https://huggingface.co/datasets/Moujuruo/"
                                            "Finebadminton-20K/resolve/main/videos/0068.mp4"),
            "file": rel(path), "bytes": os.path.getsize(path), "sha256": sha,
            "publisher_lfs_sha256": lfs.get("oid"), "sha_matches_publisher": sha == lfs.get("oid"),
            "contains": "high serve, short serve, high+flick serve (the three probed events)",
            **video_meta(path)}


def fb_vs_shuttleset(leak):
    """FineBadminton serve subtype vs ShuttleSet serve type on the SAME broadcast."""
    same = {r["finebadminton_video"]: r["match"] for r in (leak or {}).get("rows", [])
            if r["verdict"] == "SAME_BROADCAST"}
    ss = collections.defaultdict(list)
    for r in jsonl(MANIFEST, '"ShuttleSet"'):
        if r["dataset"] != "ShuttleSet" or r.get("match_id") not in same.values() \
                or r.get("event_type") != "SERVE" or r.get("contact_frame") is None:
            continue
        lh = ((r.get("attributes") or {}).get("landing_height") or {}).get("value")
        ss[r["match_id"]].append((r["contact_frame"], r["source_label"], lh))
    table, unmatched, deltas = collections.Counter(), collections.Counter(), []
    for vid, match in same.items():
        evs = ss.get(match, [])
        with io.open(os.path.join(FB_DIR, "annotations", "%s_updated.json" % vid),
                     encoding="utf-8") as fh:
            doc = json.load(fh)
        for r in doc:
            for h in r.get("hitting") or []:
                fa = h.get("Foundational Actions Level") or {}
                if fa.get("hit type") != "serve":
                    continue
                k = fb_subtype(fa)
                best = min(evs, key=lambda e: abs(e[0] - h["start_frame"]), default=None)
                if best is None or abs(best[0] - h["start_frame"]) > 30:
                    unmatched[k] += 1
                    continue
                deltas.append(h["start_frame"] - best[0])
                table["%s | %s | landing_height=%s" % (k, best[1], best[2])] += 1
    short_short = sum(v for k, v in table.items()
                      if k.startswith("short serve |") and "發短球" in k)
    short_any = sum(v for k, v in table.items() if k.startswith("short serve |"))
    long_long = sum(v for k, v in table.items()
                    if ("high serve" in k.split("|")[0]) and "發長球" in k)
    long_any = sum(v for k, v in table.items() if "high serve" in k.split("|")[0])
    return {"shared_broadcasts": len(same), "matched_within_frames": 30,
            "table": dict(table.most_common()), "unmatched_by_subtype": dict(unmatched),
            "finebadminton_short_is_shuttleset_short": [short_short, short_any],
            "finebadminton_high_or_flick_is_shuttleset_long": [long_long, long_any],
            "start_frame_minus_shuttleset_frame": dist(deltas)}


# ==================================================================== VideoBadminton
def videobadminton():
    zpath = os.path.join(VB_DIR, "VideoBadminton_Dataset.zip")
    if not os.path.exists(zpath):
        return {"status": "NOT_DOWNLOADED"}
    per, sizes = collections.Counter(), collections.Counter()
    with zipfile.ZipFile(zpath) as z:
        for i in z.infolist():
            n = i.filename
            if n.startswith("__MACOSX") or n.endswith("/") or os.path.basename(n).startswith("."):
                continue
            per[n.split("/")[1]] += 1
            sizes[n.split("/")[1]] += i.file_size
    out = {"status": "DOWNLOADED", "archive": rel(zpath), "archive_bytes": os.path.getsize(zpath),
           "archive_sha256": sha256_of(zpath),
           "url": "https://drive.google.com/file/d/1KW5Q8Hd8-J75FdnehMjHw1WvdXDv1UxB/view",
           "clips_by_class": dict(sorted(per.items())), "classes": len(per),
           "clips_total": sum(per.values()), "serve_classes": {}}
    import cv2
    registry = POLICY.load_registry()
    for cls, label in (("00_Short Serve", "Short Serve"), ("13_Long Serve", "Long Serve")):
        files = sorted(glob.glob(os.path.join(VB_DIR, "extract", "VideoBadminton_Dataset",
                                              cls, "*.mp4")))
        fps, res, codec, frames, empty, sessions, sides = (collections.Counter(),
                                                           collections.Counter(),
                                                           collections.Counter(), [], 0,
                                                           collections.Counter(),
                                                           collections.Counter())
        span_ok = 0
        for f in files:
            cap = cv2.VideoCapture(f)
            n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
            fr = cap.get(cv2.CAP_PROP_FPS)
            cc = int(cap.get(cv2.CAP_PROP_FOURCC))
            res[(int(cap.get(3)), int(cap.get(4)))] += 1
            cap.release()
            m = re.match(r"(.+?)_dataset_set\d+_\d+_(\d+)_(\d+)_([AB])_\d+\.mp4",
                         os.path.basename(f))
            if n <= 0:
                empty += 1
                continue
            fps[round(fr, 2)] += 1
            codec["".join(chr((cc >> 8 * i) & 255) for i in range(4))] += 1
            frames.append(n)
            if m:
                sessions[m.group(1)] += 1
                sides[m.group(4)] += 1
                if int(m.group(3)) - int(m.group(2)) == n:
                    span_ok += 1
        mapped = POLICY.map_serve_label("VideoBadminton", label, registry=registry)
        dur = [n / 30.0 for n in frames]
        out["serve_classes"][label] = {
            "clips_in_archive": per[cls], "clips_extracted": len(files),
            "undecodable_empty": empty, "decodable": len(frames),
            "fps": {str(k): v for k, v in fps.items()},
            "resolution": {"%dx%d" % k: v for k, v in res.items() if k != (0, 0)},
            "codec": dict(codec), "frames": dist(frames),
            "clip_seconds_at_30fps": dist(dur),
            "clips_with_at_least_31_frames": sum(1 for n in frames if n >= 31),
            "frame_count_equals_filename_span": span_ok,
            "sessions": len(sessions), "side_letters": dict(sides),
            "mapping": {"result": mapped["result"], "basis": mapped["basis"]},
        }
    return out


# ==================================================================== Fine-Badminton (Zenodo)
def fine_badminton_zenodo():
    zpath = os.path.join(ZEN_DIR, "Fine-Badminton.zip")
    record = load(os.path.join(ZEN_DIR, "zenodo_record.json"), {})
    base = {"url": "https://zenodo.org/records/20292976/files/Fine-Badminton.zip?download=1",
            "published_bytes": ZENODO_SIZE, "published_md5": ZENODO_MD5,
            "record_licence_metadata": ((record.get("metadata") or {}).get("license") or {})
            .get("id")}
    if not os.path.exists(zpath):
        return dict(base, status="NOT_DOWNLOADED")
    size = os.path.getsize(zpath)
    if size != ZENODO_SIZE:
        return dict(base, status="DOWNLOAD_INCOMPLETE", bytes_on_disk=size)
    md5 = md5_of(zpath)
    out = dict(base, bytes_on_disk=size, md5=md5, md5_matches=md5 == ZENODO_MD5,
               sha256=sha256_of(zpath))
    if md5 != ZENODO_MD5:
        return dict(out, status="CHECKSUM_MISMATCH")
    with zipfile.ZipFile(zpath) as z:
        names = [n for n in z.namelist() if not n.startswith("__MACOSX") and not n.endswith("/")]
        out["entries"] = len(names)
        out["extensions"] = dict(collections.Counter(
            os.path.splitext(n)[1].lower() for n in names).most_common())
        readme = z.read("README.md").decode("utf-8", errors="replace")
        out["license_file_first_line"] = z.read("LICENSE").decode("utf-8", "replace") \
            .splitlines()[0].strip()
        out["labels"] = zenodo_labels(z, [n for n in names if n.endswith(".csv")], readme)
    out["videos"] = zenodo_videos()
    out["frames_total"] = sum(v["frames"] for v in out["videos"])
    out["status"] = "DOWNLOADED"
    return out


def is_serve_label(label):
    """A serve itself, not a return of one: 'Return of Serve' and 接发球 are receiver strokes."""
    lab = str(label)
    if "Return" in lab or "接发" in lab:
        return False
    return lab.endswith("Serve") or lab.startswith("发")


def zenodo_labels(z, csvs, readme):
    documented = re.findall(r"^\s*\d+\.\s+(.+?)\s*$",
                            readme.split("## Action Categories", 1)[-1].split("##", 1)[0],
                            flags=re.M)
    labels, serve, per_video, location, interval = (collections.Counter(), collections.Counter(),
                                                    collections.defaultdict(collections.Counter),
                                                    collections.Counter(),
                                                    collections.defaultdict(list))
    for n in csvs:
        video = os.path.basename(n).rsplit("_dataframe.csv", 1)[0]
        rows = list(csv.DictReader(io.StringIO(z.read(n).decode("utf-8", errors="replace"))))
        for r in rows:
            lab = r["label"]
            labels[lab] += 1
            if is_serve_label(lab):
                serve[lab] += 1
                per_video[video][lab] += 1
                location["%s | %s" % (lab, r.get("location"))] += 1
                interval[lab].append(int(r["end"]) - int(r["start"]))
    registry = POLICY.load_registry()
    mapping = {lab: POLICY.map_serve_label("Fine-Badminton", lab, registry=registry)
               for lab in serve}
    return {"instances": sum(labels.values()), "distinct_labels": len(labels),
            "documented_categories": documented, "documented_count": len(documented),
            "labels_outside_documented": sorted(k for k in labels if k not in documented),
            "instances_outside_documented": sum(v for k, v in labels.items()
                                                if k not in documented),
            "serve_label_counts": dict(serve.most_common()),
            "serve_labels_per_video": {k: dict(v) for k, v in per_video.items()},
            "videos_with_high_serve": sum(1 for v in per_video.values() if v.get("High Serve")),
            "serve_location": dict(location),
            "serve_interval_frames": {k: dist(v) for k, v in interval.items()},
            "mapping": {k: {"result": m["result"], "basis": m["basis"]}
                        for k, m in mapping.items()}}


def zenodo_videos():
    out = []
    for f in sorted(glob.glob(os.path.join(ZEN_DIR, "extract", "videos", "*.mp4"))):
        m = video_meta(f)
        m.update(file=os.path.basename(f), bytes=os.path.getsize(f), sha256=sha256_of(f))
        out.append(m)
    return out


# ==================================================================== manifest sources
def manifest_serves():
    by = collections.defaultdict(collections.Counter)
    videos = collections.defaultdict(set)
    matches = collections.defaultdict(set)
    players = collections.defaultdict(set)
    status = collections.defaultdict(collections.Counter)
    bdb = collections.Counter()
    for r in jsonl(MANIFEST):
        lab = str(r.get("source_label"))
        if r.get("event_type") != "SERVE" and "serve" not in lab.lower() and "發" not in lab:
            continue
        ds = r["dataset"]
        cls = r.get("stroke_class") or r.get("classification_status")
        by[ds]["%s -> %s" % (lab, cls)] += 1
        status[ds][cls] += 1
        if r.get("video_sha256"):
            videos[ds].add(r["video_sha256"])
        matches[ds].add(r.get("match_id"))
        players[ds].update(r.get("players_in_match") or [])
        if ds == "BadmintonDB":
            bdb[(lab, bool(r.get("video_sha256")), r.get("window_status"),
                 (r.get("measurement_sources") or {}).get("alignment"))] += 1
    return {"by_label": {d: dict(c.most_common()) for d, c in by.items()},
            "by_result": {d: dict(c.most_common()) for d, c in status.items()},
            "videos_with_sha": {d: len(v) for d, v in videos.items()},
            "matches": {d: len(v) for d, v in matches.items()},
            "players": {d: len(v) for d, v in players.items()},
            "badmintondb_events": [{"label": k[0], "video_held": k[1], "window_status": k[2],
                                    "alignment": k[3], "events": v}
                                   for k, v in bdb.most_common()]}


def badmintondb_intervals():
    """Section 14, from the primary JSON files."""
    counts, per_match, intervals = collections.Counter(), collections.Counter(), \
        collections.defaultdict(list)
    begins_at_point, first_stroke, with_times, server_side = 0, 0, 0, 0
    for path in sorted(glob.glob(os.path.join(BDB_JSON, "*.json"))):
        match = os.path.basename(path).rsplit("-1080p", 1)[0]
        with io.open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
        for pt in doc.values():
            info = pt.get("PointInfo") or {}
            srv = [k for k in ("T1P1", "T2P1", "T1P2", "T2P2")
                   if isinstance(info.get(k), dict) and info[k].get("Status") == "server"
                   and info[k].get("Location")]
            for s in info.get("Rally") or []:
                t = str(s.get("StrokeType"))
                base = t[:-3] if t.endswith("-Bh") else t
                if base not in ("Serve", "Flick-Serve"):
                    continue
                counts[t] += 1
                per_match[match] += 1
                b, e = s.get("StrokeBegin"), s.get("StrokeEnd")
                if s.get("StrokeNum") == 1:
                    first_stroke += 1
                if srv:
                    server_side += 1
                if isinstance(b, (int, float)) and isinstance(e, (int, float)):
                    with_times += 1
                    intervals[base].append(e - b)
                    if abs(b - float(info.get("PointBegin", -1))) < 1e-6:
                        begins_at_point += 1
    total = sum(counts.values())
    return {"files": len(glob.glob(os.path.join(BDB_JSON, "*.json"))),
            "serve_labels": dict(counts.most_common()), "serve_events": total,
            "per_match": dict(per_match), "with_begin_and_end": with_times,
            "stroke_number_1": first_stroke, "server_side_recorded": server_side,
            "stroke_begin_equals_point_begin": begins_at_point,
            "interval_s": {k: dist(v) for k, v in intervals.items()},
            "contact_marked": 0,
            "contact_note": ("no contact instant is annotated. Strokes are contiguous segments "
                             "(one stroke's StrokeEnd is the next one's StrokeBegin) and a "
                             "serve's StrokeBegin is the point's PointBegin, so the serve "
                             "interval includes the preparation and the contact lies somewhere "
                             "inside it, unmarked. Phase 4's contact_frame for BadmintonDB is "
                             "round(StrokeBegin x fps): the interval start, not the contact.")}


# ==================================================================== BFMD special audit
def fb_reference(fbstats):
    """Timing bands and return families, measured on FineBadminton's EXPLICIT labels only."""
    g = fbstats["_gaps"]
    short, high, flick = g.get("short serve", []), g.get("high serve", []), \
        g.get("flick serve+high serve", [])
    low_cut = min(pct(high, .10), pct(flick, .10))
    ref = {"source": "FineBadminton-20K explicit serve subtypes (not BFMD)",
           "short_serve_p90_s": round(pct(short, .90), 3),
           "high_serve_p10_s": round(pct(high, .10), 3),
           "high_serve_p25_s": round(pct(high, .25), 3),
           "flick_high_p10_s": round(pct(flick, .10), 3),
           "flick_high_p90_s": round(pct(flick, .90), 3)}
    ref["LOW_BAND_below_s"] = round(min(low_cut, pct(short, .90)), 3)
    ref["HIGH_BAND_from_s"] = round(max(pct(high, .25), pct(flick, .90)), 3)
    after = collections.defaultdict(lambda: [0, 0])          # hit type -> [after short, after long]
    for k, c in fbstats["_ret"].items():
        col = 0 if k == "short serve" else (1 if "high serve" in k and "short" not in k else None)
        if col is None:
            continue
        for t, n in c.items():
            after[t][col] += n
    fam = {}
    for bfmd, fb_types in RETURN_CROSSWALK.items():
        s = sum(after[t][0] for t in fb_types)
        lo = sum(after[t][1] for t in fb_types)
        if s + lo == 0:
            fam[bfmd] = ("UNMAPPED", 0, 0)
        elif s / (s + lo) >= FAMILY_PURITY:
            fam[bfmd] = ("SHORT", s, lo)
        elif lo / (s + lo) >= FAMILY_PURITY:
            fam[bfmd] = ("LONG", s, lo)
        else:
            fam[bfmd] = ("NEUTRAL", s, lo)
    ref["return_family"] = {k: {"family": v[0], "fb_after_short": v[1], "fb_after_long": v[2]}
                            for k, v in fam.items()}
    ref["family_purity"] = FAMILY_PURITY
    return ref


def propose(gap, ret_label, ref, position):
    """
    One serve's evidence -> a PROPOSAL for a reviewer. Never a label.

    Two independent items, both measured against FineBadminton's explicit labels: the time to
    the receiver's return, and which family the return belongs to. A proposal needs the timing
    band; the return either agrees, is neutral, or conflicts (conflict -> UNCERTAIN).
    """
    if position != 0:
        return "UNCERTAIN", "NONE", "RALLY_POSITION_ANOMALY (a 'serve' that is not the first contact)"
    if gap is None:
        return "UNCERTAIN", "NONE", "NO_RETURN_EVENT"
    band = ("LOW_BAND" if gap < ref["LOW_BAND_below_s"] else
            "HIGH_BAND" if gap >= ref["HIGH_BAND_from_s"] else "MIXED_BAND")
    fam = (ref["return_family"].get(ret_label) or {}).get("family", "UNMAPPED")
    if band == "LOW_BAND":
        if fam == "SHORT":
            return "low_serve", "HEURISTIC_2_OF_2", band
        if fam in ("NEUTRAL", "UNMAPPED"):
            return "low_serve", "HEURISTIC_1_OF_2", band
        return "UNCERTAIN", "NONE", band + "_RETURN_CONFLICT"
    if band == "HIGH_BAND":
        if fam == "LONG":
            return "high_serve", "HEURISTIC_2_OF_2", band
        if fam in ("NEUTRAL", "UNMAPPED"):
            return "high_serve", "HEURISTIC_1_OF_2", band
        return "UNCERTAIN", "NONE", band + "_RETURN_CONFLICT"
    if fam == "LONG":
        return "FLICK_OR_HIGH", "NONE", band
    return "UNCERTAIN", "NONE", band


def bfmd_special(fbstats):
    ref = fb_reference(fbstats)
    contacts = [r for r in jsonl(CONTACTS, '"BFMD"')
                if r["dataset"] == "BFMD" and r.get("contact_frame") is not None]
    rallies = collections.defaultdict(list)
    for r in contacts:
        rallies[(r["video_id"], r["rally_id"])].append(r)
    for v in rallies.values():
        v.sort(key=lambda r: r["contact_frame"])

    track = collections.defaultdict(dict)
    for s in jsonl(SHUTTLE, '"BFMD"'):
        if s["dataset"] == "BFMD" and s.get("visible"):
            track[s["video_id"]][int(s["frame_id"])] = float(s["y"])
    heights = {}
    for v in {r["video_id"] for r in contacts}:
        p = os.path.join(BFMD_VIDEOS, "%s.mp4" % v)
        heights[v] = video_meta(p)["height"] if os.path.exists(p) else None

    replay = load(REPLAY, {}) or {}
    built = {(o["video_id"], o["contact_frame"]): o for o in replay.get("outcomes", [])}
    eid = {}
    for r in jsonl(MANIFEST, '"BFMD"'):
        if r["dataset"] == "BFMD" and r.get("source_label") in ("serve", "flick_serve"):
            eid[(r["video_id"], r["contact_frame"])] = r["event_id"]

    rows, flick_check = [], collections.Counter()
    for (vid, rally), rs in sorted(rallies.items()):
        for i, r in enumerate(rs):
            lab = r["stroke_label"]
            if lab not in ("serve", "flick_serve"):
                continue
            nxt = rs[i + 1] if i + 1 < len(rs) else None
            gap = ((nxt["timestamp_ms"] - r["timestamp_ms"]) / 1000.0) if nxt else None
            proposal, conf, why = propose(gap, nxt["stroke_label"] if nxt else None, ref, i)
            if lab == "flick_serve":
                flick_check[proposal] += 1
                continue
            a = r["contact_frame"]
            b = nxt["contact_frame"] if nxt else a + 60
            tr = track.get(vid, {})
            pts = [tr[f] for f in range(a, b + 1) if f in tr]
            c = next((tr[f] for f in range(a - 2, a + 3) if f in tr), None)
            H = heights.get(vid)
            rise = round((c - min(pts)) / H, 3) if (pts and c is not None and H) else None
            cover = round(len(pts) / max(1, b - a + 1), 3)
            o = built.get((vid, a)) or {}
            window = ("BUILT" if o.get("window_built") else
                      (o.get("reject_reason") or "NOT_REACHED"))
            rows.append({
                "event_id": eid.get((vid, a)), "video_id": vid, "contact_frame": a,
                "timestamp": round(r["timestamp_ms"] / 1000.0, 3),
                "player_id": r.get("player_id"), "source_label": lab,
                "proposed_label": proposal, "confidence": conf,
                "evidence": ("serve_to_return_s=%s (%s; LOW<%.2f HIGH>=%.2f from FineBadminton); "
                             "return=%s (%s); shuttle_rise_frac=%s; track_coverage=%s; "
                             "window=%s" % (None if gap is None else round(gap, 3), why,
                                            ref["LOW_BAND_below_s"], ref["HIGH_BAND_from_s"],
                                            nxt["stroke_label"] if nxt else None,
                                            (ref["return_family"].get(
                                                nxt["stroke_label"] if nxt else "") or {})
                                            .get("family", "NONE"), rise, cover, window)),
                "review_status": REVIEW_PENDING,
                "rally_id": rally, "side": (r.get("notes") or "").replace("side=", "") or None,
                "rally_position": i, "serve_to_return_s": None if gap is None else round(gap, 3),
                "return_label": nxt["stroke_label"] if nxt else None,
                "shuttle_rise_frac": rise, "shuttle_track_coverage": cover,
                "window_status": window,
            })

    prop = collections.Counter(r["proposed_label"] for r in rows)
    prop_built = collections.Counter(r["proposed_label"] for r in rows
                                     if r["window_status"] == "BUILT")
    conf = collections.Counter((r["proposed_label"], r["confidence"]) for r in rows)
    rise_by = collections.defaultdict(list)
    for r in rows:
        rise_by[r["proposed_label"]].append(r["shuttle_rise_frac"])
    return {
        "reference": ref,
        "generic_serves": len(rows),
        "usable_video_windows": sum(1 for r in rows if r["window_status"] == "BUILT"),
        "window_rejections": dict(collections.Counter(r["window_status"] for r in rows
                                                      if r["window_status"] != "BUILT")),
        "proposals": dict(prop), "proposals_with_built_window": dict(prop_built),
        "proposals_by_confidence": {"%s|%s" % k: v for k, v in conf.items()},
        "high_serve_candidates": prop.get("high_serve", 0),
        "low_serve_candidates": prop.get("low_serve", 0),
        "flick_serve_candidates": prop.get("FLICK_OR_HIGH", 0),
        "flick_serve_candidates_note": ("FLICK_OR_HIGH: long-family return in the band where "
                                        "FineBadminton's high and flick+high serves overlap. "
                                        "No reference separates flick from high by timing."),
        "uncertain": prop.get("UNCERTAIN", 0),
        "serve_to_return_s": dist([r["serve_to_return_s"] for r in rows]),
        "shuttle_rise_frac_by_proposal": {k: dist(v) for k, v in rise_by.items()},
        "shuttle_track_coverage": dist([r["shuttle_track_coverage"] for r in rows]),
        "shuttle_source": "BFMD shuttle_trajectories.jsonl, TrackNet output (machine-generated)",
        "sanity_check_on_explicit_flick_serves": {
            "events": sum(flick_check.values()), "proposals": dict(flick_check),
            "proposed_low_serve": flick_check.get("low_serve", 0),
            "meaning": ("the same rule, applied to BFMD's EXPLICIT flick serves. A flick serve "
                        "proposed as low_serve is a measured error of the rule. The rule's "
                        "thresholds came from FineBadminton, so this is not a fit to itself."),
        },
        "rows": rows,
    }


def write_bfmd_csv(rows):
    cols = ["event_id", "video_id", "contact_frame", "timestamp", "player_id", "source_label",
            "proposed_label", "confidence", "evidence", "review_status",
            "rally_id", "side", "rally_position", "serve_to_return_s", "return_label",
            "shuttle_rise_frac", "shuttle_track_coverage", "window_status"]
    with io.open(OUT_CSV_BFMD, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader()
        for r in rows:
            w.writerow({c: r.get(c) for c in cols})


def bfmd_window_quality():
    """Pre-/post-contact presence in the 549 BFMD serve windows: the quality baseline."""
    import numpy as np
    from src.stroke import feature_builder as FB
    names = list(FB.FEATURE_NAMES)
    idx = {n: names.index(n) for n in names if n.endswith(".present")}
    z = np.load(REPLAY_NPZ)
    X = z["X"]
    out = {"windows": int(X.shape[0]), "shape": list(X.shape[1:]),
           "nan_count": int(np.isnan(X).sum())}
    for n, i in idx.items():
        out[n] = {"pre_contact_mean_frames": round(float((X[:, :15, i] > .5).sum(1).mean()), 2),
                  "post_contact_mean_frames": round(float((X[:, 16:, i] > .5).sum(1).mean()), 2)}
    return out


# ==================================================================== leakage
def leakage_summary(leak, vb):
    rows = (leak or {}).get("rows", [])
    verdicts = collections.Counter(r["verdict"] for r in rows)
    same = sorted({(r["finebadminton_video"], r["dataset"], r["match"]) for r in rows
                   if r["verdict"] == "SAME_BROADCAST"})
    dedup = load(DEDUP, {}) or {}
    known = {e["video_sha256"] for e in dedup.get("canonical", []) if e.get("video_sha256")}
    known |= {e["video_sha256"] for e in dedup.get("duplicates", [])
              if isinstance(e, dict) and e.get("video_sha256")}
    vb_hits = 0
    vb_checked = 0
    for f in glob.glob(os.path.join(VB_DIR, "extract", "VideoBadminton_Dataset", "*", "*.mp4")):
        vb_checked += 1
        if sha256_of(f) in known:
            vb_hits += 1
    return {"finebadminton_pair_verdicts": dict(verdicts),
            "finebadminton_same_broadcast": [{"finebadminton_video": a, "dataset": b,
                                              "match": c} for a, b, c in same],
            "finebadminton_hash_rule_alone_rejects_every_decoy":
                (leak or {}).get("hash_rule_alone_rejects_every_decoy"),
            "finebadminton_separation": (leak or {}).get("separation"),
            "videobadminton_clips_sha_checked": vb_checked,
            "videobadminton_sha_known_to_dedup_registry": vb_hits,
            "videobadminton_sha_registry_size": len(known),
            "fine_badminton_zenodo": {
                "videos_checked": len(((leak or {}).get("fine_badminton_zenodo") or {})
                                      .get("rows", [])),
                "corpus_videos_compared": ((leak or {}).get("fine_badminton_zenodo") or {})
                .get("corpus_videos"),
                "verdicts": dict(collections.Counter(
                    r["verdict"] for r in ((leak or {}).get("fine_badminton_zenodo") or {})
                    .get("rows", []))),
                "duration_only_matches": [
                    {"zenodo_video": r["zenodo_video"], "matches": r["duration_matches"]}
                    for r in ((leak or {}).get("fine_badminton_zenodo") or {}).get("rows", [])
                    if r["duration_matches"]]},
            "tempose_and_s2": ("no media released by either, so there is nothing to collide; "
                               "S2's annotations are already in the Phase 4 manifest")}


# ==================================================================== compatibility
def compatibility(fb, vb, zen, bdb, bfmd, probe):
    entries = {p["probe_id"]: p for p in (probe or {}).get("probes", [])}

    def other_shot(p, v):
        lo, hi = v.get("window_frames") or (None, None)
        ids = p.get("shot_id_by_frame") or {}
        own = ids.get(str(p["contact_anchor"]))
        return None if lo is None else sum(1 for f, sid in ids.items()
                                           if lo <= int(f) <= hi and sid != own)

    def probed(prefix):
        out = {}
        for k, p in entries.items():
            if not k.startswith(prefix):
                continue
            v = p["arms"]["anchor_nearest"]
            f = p["arms"]["first_valid"]
            out[k] = {"tensor_built": v.get("tensor_built"), "shape": v.get("shape"),
                      "reject_reason": v.get("reject_reason"),
                      "first_valid_court_built": f.get("tensor_built"),
                      "pre_contact_player_frames": (v.get("presence_pre_contact") or {})
                      .get("player.present"),
                      "window_frames_outside_source": v.get("window_frames_outside_source"),
                      "crosses_shot_boundary": v.get("window_crosses_shot_boundary"),
                      "window_frames_in_another_shot": other_shot(p, v)}
        return out

    zen_ok = zen.get("status") == "DOWNLOADED"
    return [
        {"dataset": "BFMD", "pose": "YES (BFMD pose annotations)",
         "shuttle": "YES (TrackNet, machine-generated)", "player": "YES", "court": "YES",
         "31_frame": "YES - %d of %d generic serves built" % (bfmd["usable_video_windows"],
                                                             bfmd["generic_serves"]),
         "contact": "YES (explicit contact_frame)",
         "class": "DIRECT_FEATURE_READY",
         "why": "per-frame pose, shuttle and court already exist; the project's unchanged "
                "build_dataset produced the windows. The LABELS are generic and need review."},
        {"dataset": "FineBadminton-20K", "pose": "GENERATED by perception", "shuttle":
         "GENERATED by perception", "player": "GENERATED", "court": "GENERATED (homography)",
         "31_frame": "YES on the probes", "contact": "DERIVED (start_frame is the segment "
         "start; contact read by eye, NOT_VALIDATED)", "class": "VIDEO_PROCESSABLE",
         "probes": probed("finebadminton_"),
         "why": "full-match video + hit intervals; features must be generated. Two defects "
                "measured: the first-valid court frame can come from another camera shot, and "
                "a serve window can cross a shot cut (the builder does not detect it)."},
        {"dataset": "Fine-Badminton (Zenodo)", "pose": "GENERATED by perception" if zen_ok
         else "NOT_TESTED", "shuttle": "GENERATED by perception" if zen_ok else "NOT_TESTED",
         "player": "GENERATED (court half given per event)" if zen_ok else "NOT_TESTED",
         "court": "GENERATED (homography)" if zen_ok else "NOT_TESTED",
         "31_frame": "YES on the probes" if zen_ok else "NOT_TESTED",
         "contact": "DERIVED - inside the motion-start..follow-through interval, unmarked; "
                    "read by eye ~4-5 frames after start, NOT_VALIDATED",
         "class": "VIDEO_PROCESSABLE" if zen_ok else "NOT_TESTED",
         "probes": probed("finebadmintonzen"),
         "why": ("10 full matches + frame-level intervals in an md5-verified archive; features "
                 "must be generated. The same two defects as FineBadminton-20K recur: a "
                 "first-valid court from the wrong moment, and a high-serve window crossing "
                 "a camera cut." if zen_ok else
                 "archive not verified: %s" % zen.get("status"))},
        {"dataset": "VideoBadminton", "pose": "GENERATED (post-contact only)",
         "shuttle": "GENERATED", "player": "GENERATED", "court": "GENERATED (homography)",
         "31_frame": "PARTIAL - the release is hit-to-hit clips; pre-contact frames do not exist",
         "contact": "clip starts at or within a few frames of contact (by eye, NOT_VALIDATED)",
         "class": "VIDEO_PROCESSABLE",
         "probes": probed("videobadminton"),
         "why": "real video with class folders, but every serve window loses its pre-contact "
                "half: the serve preparation is not in the release. Short-serve clips median "
                "%s frames." % ((vb.get("serve_classes", {}).get("Short Serve") or {})
                                .get("frames", {}).get("median"))},
        {"dataset": "BadmintonDB", "pose": "NOT IN ANNOTATIONS - generatable from the "
         "downloaded video", "shuttle": "NOT IN ANNOTATIONS - generatable", "player":
         "PARTIAL (server/receiver + top/bottom per point)", "court": "generatable",
         "31_frame": "NOT_TESTED - alignment of the downloaded uploads is REVIEW 9/9",
         "contact": "UNAVAILABLE (StrokeBegin/End interval; serve begins at PointBegin)",
         "class": "VIDEO_PROCESSABLE",
         "why": "video references + intervals exist, but no contact and unverified alignment; "
                "labels are generic Serve except %d Flick-Serve"
                % bdb["serve_labels"].get("Flick-Serve", 0)},
        {"dataset": "ShuttleSet", "pose": "NOT IN ANNOTATIONS - generatable", "shuttle":
         "NOT IN ANNOTATIONS - generatable", "player": "YES (player_location pixels, verified)",
         "court": "generatable", "31_frame": "NOT_TESTED here (Phase 4 windows are aligned, "
         "not feature-built)", "contact": "IMPLICIT (frame_num, placement verified to ~1 s)",
         "class": "VIDEO_PROCESSABLE",
         "why": "44 downloaded broadcasts with stroke events; features must be generated"},
        {"dataset": "ShuttleSet22", "pose": "NO", "shuttle": "NO", "player": "annotation only",
         "court": "NO", "31_frame": "NO", "contact": "implicit, no video",
         "class": "LABEL_ONLY", "why": "no per-match video is published"},
        {"dataset": "S2", "pose": "NO", "shuttle": "NO", "player": "annotation only",
         "court": "NO", "31_frame": "NO", "contact": "implicit, no video",
         "class": "LABEL_ONLY", "why": "no per-match video is published"},
        {"dataset": "TemPose", "pose": "NO", "shuttle": "NO", "player": "NO", "court": "NO",
         "31_frame": "NO", "contact": "NO", "class": "NOT_USABLE",
         "why": "code repository only; no data released"},
        {"dataset": "Badminton-hit-detection", "pose": "NO", "shuttle": "NO", "player": "NO",
         "court": "NO", "31_frame": "NO", "contact": "NO", "class": "NOT_USABLE",
         "why": "tools and notebooks only; hit detection, not stroke type"},
        {"dataset": "BAR", "pose": "NO (IMU)", "shuttle": "NO", "player": "NO", "court": "NO",
         "31_frame": "NO", "contact": "NO", "class": "NOT_USABLE",
         "why": "wearable IMU, no video; class list unverified behind an IEEE login"},
        {"dataset": "MultiSenseBadminton", "pose": "NO", "shuttle": "NO", "player": "NO",
         "court": "NO", "31_frame": "NO", "contact": "NO", "class": "NOT_USABLE",
         "why": "records forehand clear and backhand drive only - no serve of any kind"},
        {"dataset": "Five-IMU-Zenodo", "pose": "NO (IMU)", "shuttle": "NO", "player": "NO",
         "court": "NO", "31_frame": "NO", "contact": "NO", "class": "NOT_USABLE",
         "why": "wearable IMU, no video; classes unverified"},
        {"dataset": "Mendeley-3sp4xntp34", "pose": "NO", "shuttle": "NO", "player": "NO",
         "court": "NO", "31_frame": "NO", "contact": "NO", "class": "NOT_USABLE",
         "why": "ships no labels at all"},
        {"dataset": "service-legality-repositories", "pose": "NO", "shuttle": "NO",
         "player": "NO", "court": "NO", "31_frame": "NO", "contact": "NO",
         "class": "AUXILIARY_ONLY",
         "why": "service LEGALITY (fault / service height), not stroke type (section 17); no "
                "labelled dataset released"},
    ]


# ==================================================================== decisions + recovery
def decisions(fb, vb, zen, bdb, bfmd, ms, probe):
    fbh = fb["serve_hits_by_subtype"]
    vbs = vb.get("serve_classes", {})
    zen_ok = zen.get("status") == "DOWNLOADED"
    zl = (zen.get("labels") or {}).get("serve_label_counts") or {}
    return [
        {"dataset": "BFMD", "decision": "USE_AFTER_MANUAL_LABELING",
         "evidence": "%d generic serves, %d with a built (31,104) window; labels generic -> "
                     "MANUAL_REVIEW. %d explicit flick serves already counted. LICENSE_BLOCKED."
                     % (bfmd["generic_serves"], bfmd["usable_video_windows"],
                        bfmd["sanity_check_on_explicit_flick_serves"]["events"])},
        {"dataset": "FineBadminton-20K", "decision": "USE_AFTER_PERCEPTION_PROCESSING",
         "evidence": "%d explicit single-label high serves in %d videos (the larger of the two "
                     "explicit High Serve sources); features must be generated; probes built (31,104) "
                     "from real video. short serve (%d) and high+flick (%d) need review. "
                     "LICENSE_BLOCKED (BWF footage)."
                     % (fbh.get("high serve", 0), fb["videos_by_subtype"].get("high serve", 0),
                        fbh.get("short serve", 0), fbh.get("flick serve+high serve", 0))},
        {"dataset": "Fine-Badminton (Zenodo)",
         "decision": "USE_AFTER_PERCEPTION_PROCESSING" if zen_ok else "DO_NOT_USE",
         "evidence": ("%d explicit High Serve (a named category) in %d of 10 matches; %d other "
                      "serve instances need review; both probes built (31,104). Archive "
                      "LICENSE says CC BY-NC 4.0 while Zenodo metadata says cc-by-4.0; "
                      "redistribution needs written permission. LICENSE_BLOCKED."
                      % (zl.get("High Serve", 0),
                         zen["labels"]["videos_with_high_serve"],
                         sum(v for k, v in zl.items() if k != "High Serve"))
                      if zen_ok else
                      "archive not verified (%s); nothing counted from it" % zen.get("status"))},
        {"dataset": "VideoBadminton", "decision": "USE_AFTER_PERCEPTION_PROCESSING",
         "evidence": "%d decodable Short Serve clips map to low_serve by the source's published "
                     "definition; %d Long Serve clips need review. Pre-contact frames absent "
                     "from every clip; licence not stated; consent not documented."
                     % ((vbs.get("Short Serve") or {}).get("decodable", 0),
                        (vbs.get("Long Serve") or {}).get("decodable", 0))},
        {"dataset": "BadmintonDB", "decision": "USE_AFTER_MANUAL_LABELING",
         "evidence": "%d generic Serve + %d Flick-Serve from the primary JSON; no contact; "
                     "alignment REVIEW. LICENSE_BLOCKED."
                     % (bdb["serve_labels"].get("Serve", 0),
                        bdb["serve_labels"].get("Flick-Serve", 0))},
        {"dataset": "ShuttleSet", "decision": "USE_AFTER_PERCEPTION_PROCESSING",
         "evidence": "short serves map to low_serve under LOW_SERVE_BY_LANDING_HEIGHT; long "
                     "serves need review; 44 broadcasts held; features not built. "
                     "LICENSE_BLOCKED."},
        {"dataset": "ShuttleSet22", "decision": "AUXILIARY_ONLY",
         "evidence": "annotations only, no video; cannot produce a (31,104) window"},
        {"dataset": "S2", "decision": "AUXILIARY_ONLY",
         "evidence": "annotations only, no video; licence unknown"},
        {"dataset": "TemPose", "decision": "DO_NOT_USE", "evidence": "no data released"},
        {"dataset": "Badminton-hit-detection", "decision": "DO_NOT_USE",
         "evidence": "no data released; not a stroke-type dataset"},
        {"dataset": "BAR", "decision": "DO_NOT_USE", "evidence": "IMU only; classes unverified"},
        {"dataset": "MultiSenseBadminton", "decision": "DO_NOT_USE", "evidence": "no serves"},
        {"dataset": "Five-IMU-Zenodo", "decision": "DO_NOT_USE", "evidence": "IMU only"},
        {"dataset": "Mendeley-3sp4xntp34", "decision": "DO_NOT_USE", "evidence": "no labels"},
        {"dataset": "service-legality-repositories", "decision": "AUXILIARY_ONLY",
         "evidence": "service-legality labels, not stroke type; no released dataset"},
    ]


def recovery(fb, vb, bfmd, ms, t3, zen):
    zl = (zen.get("labels") or {}).get("serve_label_counts") or {}
    fbh = fb["serve_hits_by_subtype"]
    vbs = vb.get("serve_classes", {})
    by = ms["by_label"]
    ss_low = sum(v for d in ("ShuttleSet",) for k, v in by.get(d, {}).items()
                 if k.endswith("-> low_serve"))
    ss_long = sum(v for d in ("ShuttleSet",) for k, v in by.get(d, {}).items()
                  if k.startswith("發長球"))
    return {
        "current_feature_ready": t3,
        "high_serve": {
            "available_immediately": 0,
            "potentially_recoverable": {
                "FineBadminton-20K explicit high serve": fbh.get("high serve", 0),
                "Fine-Badminton (Zenodo) explicit High Serve": zl.get("High Serve", 0),
                "BFMD generic serves proposed high_serve (review)": bfmd["high_serve_candidates"],
                "ShuttleSet long serves (review high vs flick)": ss_long,
                "VideoBadminton Long Serve clips (review high vs flick)":
                    (vbs.get("Long Serve") or {}).get("decodable", 0)},
            "requires_manual_labeling": ["BFMD generic serves", "BadmintonDB generic Serve",
                                         "ShuttleSet / VideoBadminton long serves",
                                         "FineBadminton high+flick multi-label"],
            "requires_perception_processing": ["FineBadminton-20K", "Fine-Badminton (Zenodo)",
                                               "ShuttleSet", "VideoBadminton", "BadmintonDB"],
            "requires_new_recording": "only if the recoverable pools fail review or rights; "
                                      "no count is invented here"},
        "low_serve": {
            "available_immediately": 0,
            "potentially_recoverable": {
                "VideoBadminton Short Serve (documented definition)":
                    (vbs.get("Short Serve") or {}).get("decodable", 0),
                "ShuttleSet short serve + landing_height=2 (evidence rule)": ss_low,
                "BFMD generic serves proposed low_serve (review)": bfmd["low_serve_candidates"],
                "FineBadminton-20K short serve (review)": fbh.get("short serve", 0),
                "Fine-Badminton (Zenodo) Short Serve + \u53d1\u5c0f\u7403 (review)":
                    zl.get("Short Serve", 0) + zl.get("\u53d1\u5c0f\u7403", 0)},
            "requires_manual_labeling": ["BFMD generic serves", "BadmintonDB generic Serve",
                                         "FineBadminton short serve"],
            "requires_perception_processing": ["VideoBadminton", "ShuttleSet",
                                               "FineBadminton-20K"],
            "requires_new_recording": "only if the recoverable pools fail review or rights; "
                                      "no count is invented here"},
        "flick_serve": {
            "available_immediately": t3.get("flick_serve", 0),
            "potentially_recoverable": {
                "BadmintonDB explicit Flick-Serve": sum(
                    v for k, v in by.get("BadmintonDB", {}).items() if k.startswith("Flick")),
                "BFMD generic serves proposed FLICK_OR_HIGH (review)":
                    bfmd["flick_serve_candidates"],
                "FineBadminton high+flick (review)": fbh.get("flick serve+high serve", 0)}},
        "overlaps_not_to_double_count": (
            "FineBadminton videos that are the same broadcast as a ShuttleSet match carry the "
            "SAME serves: they are one event with two labels, counted once."),
    }


# ==================================================================== reports
def md_table(header, rows):
    out = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    for r in rows:
        out.append("| " + " | ".join(str(x).replace("|", "/") for x in r) + " |")
    return "\n".join(out)


def write(path, text):
    with io.open(path, "w", encoding="utf-8") as fh:
        fh.write(text if text.endswith("\n") else text + "\n")


def build():
    registry = POLICY.load_registry()
    problems = POLICY.validate_registry(registry)
    if problems:
        raise SystemExit("serve_source_registry.json violates the mapping policy: %s" % problems)
    leak = load(LEAKAGE, {})
    probe = load(PROBE, {})
    phase5 = load(PHASE5, {}) or {}
    t3 = {c: (phase5.get("t3_classes", {}).get(c) or {}).get("events", 0) for c in SERVE_CLASSES}

    fb = finebadminton(leak)
    doc = {
        "generated_by": "scripts/audit_serve_datasets.py",
        "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "training_performed": False,
        "labels_written": False,
        "splits_written": False,
        "frozen_taxonomy": registry["frozen_taxonomy"],
        "current_feature_ready": t3,
    }
    doc["finebadminton"] = {k: v for k, v in fb.items() if not k.startswith("_")}
    doc["finebadminton_sample_download"] = fb_sample()
    doc["finebadminton_vs_shuttleset"] = fb_vs_shuttleset(leak)
    doc["videobadminton"] = videobadminton()
    doc["fine_badminton_zenodo"] = fine_badminton_zenodo()
    doc["manifest_serves"] = manifest_serves()
    doc["badmintondb"] = badmintondb_intervals()
    bf = bfmd_special(fb)
    write_bfmd_csv(bf["rows"])
    doc["bfmd"] = {k: v for k, v in bf.items() if k != "rows"}
    doc["bfmd"]["csv"] = rel(OUT_CSV_BFMD)
    doc["bfmd"]["window_quality_baseline"] = bfmd_window_quality()
    doc["integration_test"] = probe
    doc["leakage"] = leakage_summary(leak, doc["videobadminton"])
    doc["compatibility"] = compatibility(fb, doc["videobadminton"], doc["fine_badminton_zenodo"],
                                         doc["badmintondb"], doc["bfmd"], probe)
    doc["decisions"] = decisions(fb, doc["videobadminton"], doc["fine_badminton_zenodo"],
                                 doc["badmintondb"], doc["bfmd"], doc["manifest_serves"], probe)
    doc["recovery"] = recovery(fb, doc["videobadminton"], doc["bfmd"], doc["manifest_serves"], t3,
                               doc["fine_badminton_zenodo"])
    doc["sources"] = [{k: v for k, v in s.items()} for s in registry["sources"]]
    doc["status"] = status_block(doc, registry)
    with io.open(OUT_JSON, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, ensure_ascii=False, indent=1, default=str)
    import audit_serve_reports as REP
    REP.write_all(doc, registry)
    return doc


def status_block(doc, registry):
    cls = collections.Counter(c["class"] for c in doc["compatibility"])
    fbh = doc["finebadminton"]["serve_hits_by_subtype"]
    vbs = doc["videobadminton"].get("serve_classes", {})
    bdb = doc["badmintondb"]["serve_labels"]
    ms = doc["manifest_serves"]["by_label"]
    flick_verified = (sum(v for k, v in ms.get("BFMD", {}).items() if k.startswith("flick"))
                      + sum(v for k, v in ms.get("BadmintonDB", {}).items()
                            if k.startswith("Flick")))
    low_verified = ((vbs.get("Short Serve") or {}).get("decodable", 0)
                    + sum(v for d in ("ShuttleSet", "ShuttleSet22", "S2")
                          for k, v in ms.get(d, {}).items() if k.endswith("-> low_serve")))
    zl = (doc["fine_badminton_zenodo"].get("labels") or {}).get("serve_label_counts") or {}
    no_video_low = sum(v for d in ("ShuttleSet22", "S2")
                       for k, v in ms.get(d, {}).items() if k.endswith("-> low_serve"))
    generic = (doc["bfmd"]["generic_serves"] + bdb.get("Serve", 0) + fbh.get("(none)", 0))
    import audit_serve_reports as REP
    counts = REP.serve_counts(doc)
    has_serve = {k for k, c in counts.items()
                 if any(isinstance(c.get(x), int) and c.get(x) > 0
                        for x in ("high", "low", "flick", "generic", "review"))}
    # Only sources that actually carry serve labels: a video source with no serve is not a
    # serve video source (MultiSenseBadminton has video and no serve of any kind).
    video_sources = [s["id"] for s in registry["sources"] if s["id"] in has_serve
                     and s.get("video_availability") in ("VIDEO_AVAILABLE",
                                                         "SOURCE_VIDEO_EXTERNAL", "VIDEO_PARTIAL")]
    temporal = [s["id"] for s in registry["sources"] if s["id"] in has_serve
                and (s.get("annotation") or {}).get("temporal", "none released")
                not in ("none released", "UNVERIFIED", "clip")]
    compatible = [c["dataset"] for c in doc["compatibility"]
                  if c["class"] in ("DIRECT_FEATURE_READY", "VIDEO_PROCESSABLE")
                  and any(p.get("tensor_built") for p in (c.get("probes") or {}).values())
                  or c["class"] == "DIRECT_FEATURE_READY"]
    dup = doc["leakage"]["finebadminton_same_broadcast"]
    return {
        "DATASETS_INSPECTED": len(registry["sources"]),
        "HIGH_SERVE_SOURCES_FOUND": [x for x, n in (("FineBadminton-20K", fbh.get("high serve")),
                                                    ("Fine-Badminton (Zenodo)",
                                                     zl.get("High Serve"))) if n],
        "LOW_SERVE_SOURCES_FOUND": [x for x, ok in (
            ("VideoBadminton (documented definition)", bool(vbs.get("Short Serve"))),
            ("ShuttleSet / ShuttleSet22 / S2 (evidence rule)", True)) if ok],
        "FLICK_SERVE_SOURCES_FOUND": ["BFMD", "BadmintonDB"],
        # "Verified" = the label was read from the source file and maps under the policy.
        # It is NOT feature-ready and NOT rights-cleared; those counts are stated beside it.
        "HIGH_SERVE_EXAMPLES_VERIFIED": "%d label-level (FineBadminton-20K %d + Fine-Badminton "
                                        "%d, both explicit); %d feature-ready"
                                        % (fbh.get("high serve", 0) + zl.get("High Serve", 0),
                                           fbh.get("high serve", 0), zl.get("High Serve", 0),
                                           doc["current_feature_ready"]["high_serve"]),
        "LOW_SERVE_EXAMPLES_VERIFIED": "%d label-level (VideoBadminton %d by definition + "
                                       "ShuttleSet/ShuttleSet22/S2 %d by evidence rule, %d of "
                                       "them without video); %d feature-ready"
                                       % (low_verified,
                                          (vbs.get("Short Serve") or {}).get("decodable", 0),
                                          low_verified - (vbs.get("Short Serve") or {})
                                          .get("decodable", 0), no_video_low,
                                          doc["current_feature_ready"]["low_serve"]),
        "FLICK_SERVE_EXAMPLES_VERIFIED": "%d label-level (BFMD + BadmintonDB explicit); %d "
                                         "feature-ready" % (flick_verified,
                                                            doc["current_feature_ready"]
                                                            ["flick_serve"]),
        "GENERIC_SERVE_EXAMPLES": generic,
        "ACTUAL_VIDEO_SOURCES": video_sources,
        "TEMPORAL_ANNOTATION_SOURCES": temporal,
        "DIRECT_FEATURE_READY": cls.get("DIRECT_FEATURE_READY", 0),
        "VIDEO_PROCESSABLE": cls.get("VIDEO_PROCESSABLE", 0),
        "LABEL_ONLY": cls.get("LABEL_ONLY", 0),
        "AUXILIARY_ONLY": cls.get("AUXILIARY_ONLY", 0),
        "NOT_USABLE": cls.get("NOT_USABLE", 0) + cls.get("NOT_TESTED", 0),
        "EXISTING_CORPUS_DUPLICATES": len(dup),
        "HIGH_SERVE_RECOVERY_OPTIONS": list(doc["recovery"]["high_serve"]
                                            ["potentially_recoverable"]),
        "LOW_SERVE_RECOVERY_OPTIONS": list(doc["recovery"]["low_serve"]
                                           ["potentially_recoverable"]),
        "31x104_COMPATIBLE_SOURCES": compatible,
        "BFMD_GENERIC_SERVES_REVIEWABLE": doc["bfmd"]["usable_video_windows"],
        "BADMINTONDB_SERVES_REVIEWABLE": sum(
            e["events"] for e in doc["manifest_serves"]["badmintondb_events"]
            if e["label"] == "Serve" and e["video_held"] and e["window_status"] == "VALID"),
        "TRAINING": "NOT_PERFORMED",
        "FINAL_STATUS": "BLOCKED_FOR_9_CLASS_TRAINING - High Serve and Low Serve still have 0 "
                        "feature-ready, rights-cleared examples",
    }


def main():
    doc = build()
    print("SERVE_DATASET_AUDIT_STATUS")
    for k, v in doc["status"].items():
        print("%s: %s" % (k, v))


if __name__ == "__main__":
    main()
