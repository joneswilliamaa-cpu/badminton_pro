"""
Technical audit of four named videos. Read-only: no file is modified.

WHY THE ATOMS ARE PARSED BY HAND
    ffprobe is not installed in this environment. Rather than report "unknown" for codec,
    pixel format, audio presence and frame-rate constancy, the MP4 container is parsed
    directly: `stsd` for the codec and the H.264 SPS, `stts` for constant-vs-variable frame
    rate, and the handler atoms for audio. Every field that genuinely cannot be determined
    says so rather than carrying a plausible default.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import struct
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

AUDIT_VERSION = "four_video_technical_audit/1"

VIDEOS = [
    ("video_1_kff_singapore",
     r"C:\Users\Welcome\Downloads\KFF Singapore Badminton Open 2026  Rankireddy_Shetty (IND) [4] vs Lee_Yang (TPE)  R16 - BWF TV (1080p, h264) - Trim.mp4"),
    ("video_2_yonex_us_open",
     r"C:\Users\Welcome\Downloads\YONEX US Open 2026  Su Li Yang (TPE) [8] vs Kidambi Srikanth (IND) [5]  F - BWF TV (1080p, h264) - Trim.mp4"),
    ("video_3_ashith_amrutha",
     r"C:\Users\Welcome\Downloads\s Ashith & Amrutha - ALL INDIA SENIOR RANKING TOURNAMENT.mp4"),
    ("video_4_akshan_shetty",
     r"C:\Users\Welcome\Desktop\AKSHAN SHETTY_ YONEX SUNRISE ALL INDIA RANKING RAJAMUNDRY 2025.mp4"),
]


# --------------------------------------------------------------------- atom walk
def iter_atoms(fh, start, end):
    fh.seek(start)
    pos = start
    while pos + 8 <= end:
        fh.seek(pos)
        hdr = fh.read(8)
        if len(hdr) < 8:
            return
        size = struct.unpack(">I", hdr[:4])[0]
        typ = hdr[4:8]
        body = pos + 8
        if size == 1:
            size = struct.unpack(">Q", fh.read(8))[0]
            body = pos + 16
        elif size == 0:
            size = end - pos
        if size < 8:
            return
        yield typ, body, pos + size
        pos += size


def find_path(fh, path, start=0, end=None):
    """Walk a container path such as (moov, trak, mdia, minf, stbl, stsd)."""
    if end is None:
        fh.seek(0, os.SEEK_END)
        end = fh.tell()
    cur = [(start, end)]
    for want in path:
        nxt = []
        for s, e in cur:
            for typ, body, stop in iter_atoms(fh, s, e):
                if typ == want:
                    nxt.append((body, stop))
        if not nxt:
            return []
        cur = nxt
    return cur


class BitReader:
    """Minimal bit reader for Exp-Golomb, used only for the H.264 SPS."""

    def __init__(self, data):
        self.data = data
        self.pos = 0

    def bit(self):
        byte = self.data[self.pos >> 3]
        b = (byte >> (7 - (self.pos & 7))) & 1
        self.pos += 1
        return b

    def bits(self, n):
        v = 0
        for _ in range(n):
            v = (v << 1) | self.bit()
        return v

    def ue(self):
        lead = 0
        while self.bit() == 0:
            lead += 1
            if lead > 32:
                raise ValueError("exp-golomb overrun")
        if lead == 0:
            return 0
        return (1 << lead) - 1 + self.bits(lead)

    def se(self):
        k = self.ue()
        return (k + 1) // 2 if k % 2 else -(k // 2)


def unescape_rbsp(nal):
    out = bytearray()
    i = 0
    while i < len(nal):
        if i + 2 < len(nal) and nal[i] == 0 and nal[i + 1] == 0 and nal[i + 2] == 3:
            out += b"\x00\x00"
            i += 3
            continue
        out.append(nal[i])
        i += 1
    return bytes(out)


CHROMA = {0: "monochrome", 1: "yuv420p", 2: "yuv422p", 3: "yuv444p"}
PROFILES = {66: "Baseline", 77: "Main", 88: "Extended", 100: "High",
            110: "High 10", 122: "High 4:2:2", 244: "High 4:4:4"}
HIGH_PROFILES = {100, 110, 122, 244, 44, 83, 86, 118, 128, 138, 139, 134}


def parse_sps(sps):
    """Return profile, level, chroma format and bit depth from an H.264 SPS."""
    r = BitReader(unescape_rbsp(sps[1:]))      # skip the NAL header byte
    profile_idc = 0
    try:
        profile_idc = sps[1]
        r2 = BitReader(unescape_rbsp(sps[1:]))
        profile = r2.bits(8)
        r2.bits(8)                              # constraint flags + reserved
        level = r2.bits(8)
        r2.ue()                                 # seq_parameter_set_id
        chroma_idc, luma_depth, chroma_depth = 1, 8, 8
        if profile in HIGH_PROFILES:
            chroma_idc = r2.ue()
            if chroma_idc == 3:
                r2.bit()                        # separate_colour_plane_flag
            luma_depth = 8 + r2.ue()
            chroma_depth = 8 + r2.ue()
        return {
            "profile_idc": profile,
            "profile": PROFILES.get(profile, "profile_idc=%d" % profile),
            "level": round(level / 10.0, 1),
            "chroma_format_idc": chroma_idc,
            "pixel_format": CHROMA.get(chroma_idc, "chroma_format_idc=%d" % chroma_idc),
            "bit_depth_luma": luma_depth,
            "bit_depth_chroma": chroma_depth,
        }
    except Exception as exc:                                          # noqa: BLE001
        return {"profile_idc": profile_idc,
                "pixel_format": "NOT_DETERMINED",
                "parse_error": "%s: %s" % (type(exc).__name__, exc)}


def track_info(fh):
    """Per-track codec, sample-table timing and handler type."""
    tracks = []
    for tstart, tend in find_path(fh, (b"moov", b"trak")):
        info = {"handler": None, "codec": None, "sample_count": None,
                "stts_entries": None, "timescale": None, "duration_units": None}

        for hs, he in find_path(fh, (b"mdia", b"hdlr"), tstart, tend):
            fh.seek(hs)
            blob = fh.read(min(32, he - hs))
            if len(blob) >= 12:
                info["handler"] = blob[8:12].decode("latin-1", "replace")

        for ms, me in find_path(fh, (b"mdia", b"mdhd"), tstart, tend):
            fh.seek(ms)
            blob = fh.read(min(32, me - ms))
            if blob:
                ver = blob[0]
                if ver == 1 and len(blob) >= 28:
                    info["timescale"] = struct.unpack(">I", blob[20:24])[0]
                    info["duration_units"] = struct.unpack(">Q", blob[24:32])[0] \
                        if len(blob) >= 32 else None
                elif len(blob) >= 20:
                    info["timescale"] = struct.unpack(">I", blob[12:16])[0]
                    info["duration_units"] = struct.unpack(">I", blob[16:20])[0]

        for ss, se_ in find_path(fh, (b"mdia", b"minf", b"stbl", b"stsd"), tstart, tend):
            fh.seek(ss)
            blob = fh.read(min(4096, se_ - ss))
            if len(blob) >= 16:
                info["codec"] = blob[12:16].decode("latin-1", "replace")
            idx = blob.find(b"avcC")
            if idx > 0:
                avcc = blob[idx + 4:]
                if len(avcc) > 7:
                    num_sps = avcc[5] & 0x1F
                    p = 6
                    for _ in range(num_sps):
                        if p + 2 > len(avcc):
                            break
                        ln = struct.unpack(">H", avcc[p:p + 2])[0]
                        sps = avcc[p + 2:p + 2 + ln]
                        if sps:
                            info.update(parse_sps(sps))
                        p += 2 + ln
                        break

        # stts entry count is the honest CFR/VFR test: one entry means one constant delta
        for ts, te in find_path(fh, (b"mdia", b"minf", b"stbl", b"stts"), tstart, tend):
            fh.seek(ts)
            blob = fh.read(min(16, te - ts))
            if len(blob) >= 8:
                info["stts_entries"] = struct.unpack(">I", blob[4:8])[0]

        for cs, ce in find_path(fh, (b"mdia", b"minf", b"stbl", b"stsz"), tstart, tend):
            fh.seek(cs)
            blob = fh.read(min(16, ce - cs))
            if len(blob) >= 12:
                info["sample_count"] = struct.unpack(">I", blob[8:12])[0]

        tracks.append(info)
    return tracks


def sha256_of(path, chunk=8 << 20):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(chunk), b""):
            h.update(block)
    return h.hexdigest()


def audit_one(key, path):
    rec = {"video_key": key, "declared_path": path,
           "file_exists": os.path.exists(path)}
    if not rec["file_exists"]:
        rec["status"] = "MISSING"
        return rec

    rec["absolute_path"] = os.path.abspath(path)
    rec["file_size_bytes"] = os.path.getsize(path)
    rec["file_size_mb"] = round(rec["file_size_bytes"] / 1e6, 2)
    rec["sha256"] = sha256_of(path)

    import cv2
    cap = cv2.VideoCapture(path)
    rec["decode_success"] = bool(cap.isOpened())
    fps = cap.get(cv2.CAP_PROP_FPS)
    frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    rec["fps"] = round(fps, 4) if fps else None
    rec["frame_count"] = frames or None
    rec["width"] = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0) or None
    rec["height"] = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0) or None
    fourcc = int(cap.get(cv2.CAP_PROP_FOURCC) or 0)
    rec["fourcc"] = ("".join(chr((fourcc >> (8 * i)) & 0xFF) for i in range(4))
                     if fourcc else None)
    rec["duration_s"] = round(frames / fps, 3) if (fps and frames) else None

    # a real decode of the first and a mid frame, so "decode_success" means something
    ok_first, _f = cap.read()
    ok_mid = False
    if frames > 10:
        cap.set(cv2.CAP_PROP_POS_FRAMES, frames // 2)
        ok_mid, _m = cap.read()
    cap.release()
    rec["first_frame_decoded"] = bool(ok_first)
    rec["mid_frame_decoded"] = bool(ok_mid)

    with open(path, "rb") as fh:
        tracks = track_info(fh)
        # Container shape. A fragmented MP4 (many moof/mdat pairs, usually with an mfra
        # index) is what streaming delivery and DASH/HLS downloaders produce. A camera
        # writes one progressive moov. This is a technical fact with provenance weight, so
        # it is measured rather than inferred from the filename.
        fh.seek(0, os.SEEK_END)
        end = fh.tell()
        tops = [t.decode("latin-1", "replace") for t, _b, _s in iter_atoms(fh, 0, end)]
    rec["top_level_atoms"] = sorted(set(tops))
    rec["top_level_atom_sequence"] = tops[:6] + (["..."] if len(tops) > 6 else [])
    rec["moof_fragment_count"] = tops.count("moof")
    rec["has_mfra_index"] = "mfra" in tops
    rec["container_shape"] = ("FRAGMENTED_MP4" if rec["moof_fragment_count"] > 1
                              else "PROGRESSIVE_MP4")
    rec["container_shape_evidence"] = (
        "%d moof/mdat fragment pairs%s - the shape produced by streaming delivery and by "
        "DASH/HLS downloaders, not by a camera writing a single progressive moov"
        % (rec["moof_fragment_count"],
           " plus an mfra fragment-random-access index" if rec["has_mfra_index"] else "")
        if rec["container_shape"] == "FRAGMENTED_MP4" else
        "a single progressive moov with no moof fragments")
    rec["tracks"] = tracks
    vids = [t for t in tracks if t.get("handler") == "vide"]
    auds = [t for t in tracks if t.get("handler") == "soun"]
    rec["video_track_count"] = len(vids)
    rec["audio_present"] = bool(auds)
    rec["audio_codec"] = auds[0].get("codec") if auds else None
    if vids:
        v = vids[0]
        rec["codec"] = v.get("codec")
        rec["pixel_format"] = v.get("pixel_format", "NOT_DETERMINED")
        rec["h264_profile"] = v.get("profile")
        rec["h264_level"] = v.get("level")
        rec["bit_depth_luma"] = v.get("bit_depth_luma")
        rec["stts_entries"] = v.get("stts_entries")
        if v.get("stts_entries") == 1:
            rec["frame_rate_mode"] = "CONSTANT"
            rec["frame_rate_mode_evidence"] = (
                "the video track's stts has exactly one time-to-sample entry, so every "
                "sample carries the same duration")
        elif v.get("stts_entries"):
            rec["frame_rate_mode"] = "VARIABLE_OR_MULTI_ENTRY"
            rec["frame_rate_mode_evidence"] = (
                "the video track's stts has %d time-to-sample entries; sample durations are "
                "not all equal" % v["stts_entries"])
        elif v.get("stts_entries") == 0 and rec.get("moof_fragment_count", 0) > 1:
            # Not a parse failure: in a fragmented MP4 the moov's sample tables are empty
            # by design and per-sample timing lives in each moof/traf/trun.
            rec["frame_rate_mode"] = "NOT_DETERMINABLE_FROM_MOOV_FRAGMENTED"
            rec["frame_rate_mode_evidence"] = (
                "the moov's stts carries 0 entries because this is a fragmented MP4 with %d "
                "moof fragments; sample durations live in the fragments, so constancy cannot "
                "be established from the movie header alone"
                % rec["moof_fragment_count"])
        else:
            rec["frame_rate_mode"] = "NOT_DETERMINED"
            rec["frame_rate_mode_evidence"] = (
                "stts reported %r and the container is %s"
                % (v.get("stts_entries"), rec.get("container_shape")))
    if rec["duration_s"]:
        rec["bitrate_bps"] = int(rec["file_size_bytes"] * 8 / rec["duration_s"])
        rec["bitrate_mbps"] = round(rec["bitrate_bps"] / 1e6, 2)
    else:
        rec["bitrate_bps"] = None

    # the 31-frame window needs 30 fps to mean 1.033 s, as the production spec requires
    rec["fps_matches_production_requirement"] = bool(
        rec["fps"] and abs(rec["fps"] - 30.0) < 0.5)
    rec["status"] = "DECODED" if rec["decode_success"] and ok_first else "DECODE_FAILED"
    return rec


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", default=os.path.join(ROOT, "reports",
                                                  "four_video_technical_audit.json"))
    args = ap.parse_args()

    records = [audit_one(k, p) for k, p in VIDEOS]
    doc = {"audit_version": AUDIT_VERSION, "generated_at": "2026-09-24",
           "files_modified": False, "videos": records}
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    io.open(args.out, "w", encoding="utf-8").write(
        json.dumps(doc, ensure_ascii=False, indent=1))

    print("%-26s %9s %8s %7s %-11s %-7s %-9s %-6s %s"
          % ("video", "MB", "dur(s)", "fps", "resolution", "codec", "fps_mode",
             "audio", "sha256[:12]"))
    for r in records:
        if not r.get("file_exists"):
            print("%-26s MISSING" % r["video_key"])
            continue
        print("%-26s %9.1f %8s %7s %-11s %-7s %-9s %-6s %s"
              % (r["video_key"], r["file_size_mb"], r["duration_s"], r["fps"],
                 "%sx%s" % (r["width"], r["height"]), r.get("codec"),
                 r.get("frame_rate_mode", "?")[:9],
                 "yes" if r["audio_present"] else "no", r["sha256"][:12]))
    print()
    for r in records:
        if r.get("file_exists"):
            print("  %-26s profile=%s level=%s pix=%s depth=%s bitrate=%sMbps 30fps_ok=%s"
                  % (r["video_key"], r.get("h264_profile"), r.get("h264_level"),
                     r.get("pixel_format"), r.get("bit_depth_luma"),
                     r.get("bitrate_mbps"), r["fps_matches_production_requirement"]))
    print("\nwrote", os.path.relpath(args.out, ROOT))
    return doc


if __name__ == "__main__":
    main()
