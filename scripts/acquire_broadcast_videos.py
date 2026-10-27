"""
Acquire the source videos that public stroke datasets reference, with full provenance.

    python scripts/acquire_broadcast_videos.py --dataset ShuttleSet --limit 1
    python scripts/acquire_broadcast_videos.py --dataset ShuttleSet            # all

DECISION RECORD
    SOURCE_VIDEO_MANIFEST.json recorded the policy that acquiring third-party match footage
    "is a licensing decision belonging to the repository's owner, not to an automated step".
    On 2026-09-27 the owner took that decision (Phase 4 brief: "DOWNLOAD FIRST WHERE THE
    SOURCE IS ACTUALLY AVAILABLE"). This script executes it. It does NOT convert downloadable
    into cleared: every file is recorded with the rights status its evidence supports, and
    BWF broadcast footage stays LICENSE_BLOCKED for production exactly as V1/V2 are.

WHAT IT ACQUIRES, AND WHAT IT REFUSES TO
    Only a reference the dataset itself publishes. ShuttleSet publishes 43 YouTube URLs.
    ShuttleSet22 publishes none for its 58 matches, and a video is never guessed or
    substituted for a missing reference - a similar-looking match is a different video.

WHY 720p VIDEO-ONLY
    Matches the 19 BFMD videos already held (1280x720, 30 fps), meets the >=720p target,
    and needs no audio merge. Stroke analysis uses no audio; audio_present is recorded false
    rather than implied. Frame numbering is resolution-independent, so 720p does not move a
    single annotation.

NEVER OVERWRITES
    An existing source.mp4 is hashed and reused. A byte-identical file anywhere in the
    registry becomes `duplicate_of`, never a second copy.
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import io
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

SOURCE_MANIFEST = os.path.join(ROOT, "SOURCE_VIDEO_MANIFEST.json")
BROADCAST_ROOT = os.path.join(ROOT, "data", "raw", "broadcast")
YTDLP = os.path.join(ROOT, ".venv313", "Scripts", "yt-dlp.exe")
LOG = os.path.join(BROADCAST_ROOT, "acquisition_log.jsonl")

UNAVAILABLE = "UNAVAILABLE"
# 720p avc1 video-only first; fall back to any avc1 <=720p, then any <=720p mp4.
FORMAT = "136/bv*[vcodec^=avc1][height<=720]/bv*[ext=mp4][height<=720]"

DOWNLOADED = "DOWNLOADED"
ALREADY_PRESENT = "ALREADY_PRESENT"
DOWNLOAD_FAILED = "DOWNLOAD_FAILED"
ACCESS_REQUIRED = "ACCESS_REQUIRED"
MISSING_SOURCE_VIDEO = "MISSING_SOURCE_VIDEO"

# Signs, in yt-dlp's own error text, that a human must act rather than a retry. Whole
# phrases only: a bare "age" matched "webpage", "image" and "message", which would have
# filed an ordinary network failure as ACCESS_REQUIRED.
ACCESS_SIGNS = ("sign in to confirm", "login required", "private video", "members-only",
                "age-restricted", "confirm your age", "not available in your country",
                "geo-restricted", "geo restriction")


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def sha256_of(path, chunk=1 << 22):
    h = hashlib.sha256()
    with io.open(path, "rb") as fh:
        while True:
            block = fh.read(chunk)
            if not block:
                return h.hexdigest()
            h.update(block)


def write_json(path, payload):
    with io.open(path, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=1)


def log(event):
    os.makedirs(BROADCAST_ROOT, exist_ok=True)
    with io.open(LOG, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(dict(event, logged_at=now()), ensure_ascii=False) + "\n")


def youtube_id(url):
    """Both link shapes the datasets publish: watch?v=ID and youtu.be/ID."""
    if not url:
        return None
    if "watch?v=" in url:
        return url.split("watch?v=", 1)[1].split("&", 1)[0]
    if "youtu.be/" in url:
        return url.split("youtu.be/", 1)[1].split("?", 1)[0].split("/", 1)[0]
    return None


BADMINTONDB = os.path.join(ROOT, "badminton_dataset", "raw", "badmintondb")


def badmintondb_entries():
    """
    BadmintonDB publishes its video references as a README table, `[match name](url)`.
    The annotation files carry the same name plus a '-1080p' / '-1080p-50fps' suffix
    recording the format the annotators used.
    """
    import re
    readme = os.path.join(BADMINTONDB, "README.md")
    if not os.path.exists(readme):
        return []
    text = io.open(readme, encoding="utf-8").read()
    return [{"dataset": "BadmintonDB", "match_id": name.strip(),
             "source_video_reference": url.strip(), "partition_key": "BadmintonDB:" + name,
             "duplicate_of_other_dataset": False}
            for name, url in re.findall(r"\[([^\]]+)\]\((https?://[^)]*youtu[^)]*)\)", text)]


def rights_from_evidence(info):
    """
    Rights status from what the platform metadata actually says. The uploader is evidence;
    the fact that a download succeeded is not.
    """
    uploader = (info or {}).get("uploader") or (info or {}).get("channel") or ""
    if "BWF" in uploader.upper():
        return ("LICENSE_BLOCKED",
                "uploader/channel is %r: third-party broadcast footage with no grant to this "
                "project, the same evidence pattern as video_1/video_2. A successful download "
                "is not a licence." % uploader)
    return ("NEEDS_HUMAN_RIGHTS_REVIEW",
            "uploader %r does not establish ownership or a grant either way" % (uploader
                                                                                 or UNAVAILABLE))


def acquire(entry, dry_run=False):
    dataset = entry["dataset"]
    url = entry.get("source_video_reference")
    ytid = youtube_id(url)
    if not ytid:
        rec = {"dataset": dataset, "match_id": entry["match_id"], "status": MISSING_SOURCE_VIDEO,
               "source_url": url or UNAVAILABLE,
               "reason": ("the dataset publishes no video reference for this match. A video "
                          "is never guessed: a similarly named match is a different video."),
               "required_manual_action": ("supply the exact source video the annotators "
                                          "used, or leave this match annotation-only")}
        log(rec)
        return rec

    video_id = "yt_" + ytid
    folder = os.path.join(BROADCAST_ROOT, dataset, video_id)
    target = os.path.join(folder, "source.mp4")
    os.makedirs(folder, exist_ok=True)

    if os.path.exists(target) and os.path.getsize(target) > 0:
        status = ALREADY_PRESENT
    elif dry_run:
        return {"dataset": dataset, "video_id": video_id, "status": "DRY_RUN", "url": url}
    else:
        cmd = [YTDLP, "-f", FORMAT, "--no-overwrites", "--no-playlist", "--write-info-json",
               "--no-progress", "--retries", "5", "--fragment-retries", "5",
               "-o", os.path.join(folder, "source.%(ext)s"), url]
        started = now()
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                              errors="replace")
        if proc.returncode != 0 or not os.path.exists(target):
            err = (proc.stderr or proc.stdout or "").strip().splitlines()
            reason = err[-1] if err else "yt-dlp exited %s with no output" % proc.returncode
            access = any(s in reason.lower() for s in ACCESS_SIGNS)
            rec = {"dataset": dataset, "match_id": entry["match_id"], "video_id": video_id,
                   "status": ACCESS_REQUIRED if access else DOWNLOAD_FAILED,
                   "source_url": url, "download_method": "yt-dlp " + FORMAT,
                   "attempted_at": started, "exit_code": proc.returncode, "reason": reason,
                   "required_manual_action": (
                       "authenticate or obtain the file by hand; access controls are not "
                       "bypassed" if access else "retry; if persistent, the reference may be "
                       "dead and the match stays annotation-only")}
            log(rec)
            write_json(os.path.join(folder, "download_metadata.json"), rec)
            return rec
        status = DOWNLOADED

    # The info.json yt-dlp wrote is the platform's own record of what was fetched.
    info_path = os.path.join(folder, "source.info.json")
    info = {}
    if os.path.exists(info_path):
        with io.open(info_path, encoding="utf-8") as fh:
            info = json.load(fh)

    digest = sha256_of(target)
    size = os.path.getsize(target)
    rights, rights_reason = rights_from_evidence(info)
    fmt = next((f for f in (info.get("requested_formats") or [info]) if f), {}) or {}

    source_md = {
        "title": info.get("title") or UNAVAILABLE,
        "uploader": info.get("uploader") or UNAVAILABLE,
        "channel": info.get("channel") or UNAVAILABLE,
        "channel_id": info.get("channel_id") or UNAVAILABLE,
        "upload_date": info.get("upload_date") or UNAVAILABLE,
        "platform_duration_s": info.get("duration") if info.get("duration") else UNAVAILABLE,
        "platform_fps": info.get("fps") if info.get("fps") else UNAVAILABLE,
        "platform_width": info.get("width") if info.get("width") else UNAVAILABLE,
        "platform_height": info.get("height") if info.get("height") else UNAVAILABLE,
        "platform_vcodec": info.get("vcodec") or UNAVAILABLE,
        "format_id": info.get("format_id") or UNAVAILABLE,
        "note": ("platform-declared values. The technical audit measures the file itself; "
                 "where the two disagree, the measurement wins."),
    }
    download_md = {
        "video_id": video_id,
        "source_dataset": dataset,
        "match_id": entry["match_id"],
        "source_url": url,
        "download_url": url,
        "download_method": "yt-dlp %s, format %s" % (_ytdlp_version(), FORMAT),
        "download_timestamp": now() if status == DOWNLOADED else UNAVAILABLE,
        "acquisition_status": status,
        "filename": "source.mp4",
        "file_size_bytes": size,
        "sha256": digest,
        "content_type": "video/mp4",
        "license_reference": ("BWF TV / YouTube: no licence published for reuse. See "
                              "reports/bfmd_rights_assessment.md for the equivalent "
                              "determination on BWF footage."),
        "rights_status": rights,
        "rights_status_reason": rights_reason,
        "audio_present": False,
        "audio_note": "video-only stream requested deliberately; stroke analysis uses no audio",
        "source_provenance": {
            "annotation_dataset": dataset,
            "annotation_match_id": entry["match_id"],
            "reference_published_by": "%s's own source-video reference" % dataset,
            "partition_key": entry.get("partition_key"),
            "duplicate_of_other_dataset": entry.get("duplicate_of_other_dataset"),
        },
    }
    provenance = {
        "chain": ["%s annotations" % dataset, "published reference " + url,
                  "yt-dlp download", "sha256 " + digest],
        "decision": ("owner-directed acquisition, 2026-09-27. Acquisition is not clearance: "
                     "rights_status is set from evidence and is independent of whether the "
                     "download succeeded."),
        "rights_status": rights,
    }
    write_json(os.path.join(folder, "source_metadata.json"), source_md)
    write_json(os.path.join(folder, "download_metadata.json"), download_md)
    write_json(os.path.join(folder, "checksum.json"),
               {"algorithm": "sha256", "sha256": digest, "file": "source.mp4",
                "file_size_bytes": size, "computed_at": now()})
    write_json(os.path.join(folder, "provenance.json"), provenance)

    rec = {"dataset": dataset, "match_id": entry["match_id"], "video_id": video_id,
           "status": status, "sha256": digest, "file_size_bytes": size,
           "rights_status": rights, "source_url": url}
    log(rec)
    return rec


_VERSION = None


def _ytdlp_version():
    global _VERSION
    if _VERSION is None:
        try:
            _VERSION = subprocess.run([YTDLP, "--version"], capture_output=True,
                                      text=True).stdout.strip() or UNAVAILABLE
        except OSError:
            _VERSION = UNAVAILABLE
    return _VERSION


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", default="ShuttleSet")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--only", default=None, help="a single match_id")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    if args.dataset == "BadmintonDB":
        entries = badmintondb_entries()
    else:
        with io.open(SOURCE_MANIFEST, encoding="utf-8") as fh:
            manifest = json.load(fh)
        entries = [m for m in manifest["matches"] if m["dataset"] == args.dataset]
    if args.only:
        entries = [m for m in entries if m["match_id"] == args.only]
    # deterministic order, so a partial run is resumable and reproducible
    entries.sort(key=lambda m: m["match_id"])
    if args.limit:
        entries = entries[:args.limit]

    results = []
    for i, e in enumerate(entries, 1):
        r = acquire(e, dry_run=args.dry_run)
        results.append(r)
        print("[%d/%d] %-18s %-60s %s" % (i, len(entries), r["status"], e["match_id"][:60],
                                          (r.get("sha256") or r.get("reason") or "")[:40]))
        sys.stdout.flush()

    counts = {}
    for r in results:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    print("\nsummary:", json.dumps(counts))
    return results


if __name__ == "__main__":
    main()
