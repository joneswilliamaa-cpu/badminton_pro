"""
Derive the trial items' truth from FROZEN, ADJUDICATED identity ground truth (src/identity_gt).

    set HYBRID_IDENTITY_CONFIG=config/hybrid_identity.trial.yaml
    python scripts/hybrid_trial_item_truth.py --gt <frozen GT directory> --hash <ground_truth_hash> [--gt ... --hash ...]

The only input is the identity ground-truth system's frozen output (two blind primary reviews,
adjudication of every disagreement, frozen and hash-verified: HYBRID_IDENTITY_HUMAN_GROUND_TRUTH.md).
Trial answers, model outputs and the manifest's model-made categories are never read as truth.

For every picture of an item, trial_item_provenance.json names the tracker segment and box it
shows; the truth of that box is the frozen identity record of the same video (sha256), track and
frame. Then, per item:
  CONTINUITY  SAME_PLAYER_THROUGHOUT if every picture is the same PLAYER_n; NOT_THE_SAME_PLAYER
              if every picture is a PLAYER_n and at least two differ; otherwise UNDETERMINED
  CROSSING    with L(p, side) the single PLAYER_n of Player p's pictures on that side:
              NO_SWAP  if L(1,b)=L(1,a), L(2,b)=L(2,a) and L(1,b)!=L(2,b)
              SWAPPED  if L(1,a)=L(2,b), L(2,a)=L(1,b) and L(1,b)!=L(2,b)
              otherwise UNDETERMINED
UNKNOWN / OFF_COURT / TRANSITION / a missing record make a picture undetermined; an
UNDETERMINED item is reported and excluded from accuracy, never guessed.

Track ids: a hybrid tracker segment "T<k>.<n>" is piece n of perception track k, the same
track id the identity ground-truth manifest is built from (both read the analysis's frame
records); the video is matched by sha256, never by name.

Writes outputs/hybrid_identity_trial/item_ground_truth.json (read by hybrid_trial_analyze.py).
"""
from __future__ import annotations

import argparse
import io
import json
import os
import re
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.identity.hybrid import config as HC                            # noqa: E402
from src.identity.hybrid import questions as Q                          # noqa: E402
from src.identity.hybrid import trial as TR                             # noqa: E402
from src.identity_gt import freeze as FZ                                # noqa: E402
from src.identity_gt import schema as S                                 # noqa: E402

UNDETERMINED = "UNDETERMINED"
SEG_RE = re.compile(r"^T(\d+)\.\d+$")


def track_of(track_segment_id: str):
    m = SEG_RE.match(str(track_segment_id or ""))
    return int(m.group(1)) if m else None


def lookup(records, video_sha, track, frame):
    for r in records.get((video_sha, track), []):
        if r["frame_start"] <= frame <= r["frame_end"]:
            return r
    return None


def item_truth(item, prov, records, video_sha):
    labels, refs = {}, []
    for path, p in prov["pictures"].items():
        if os.path.basename(path).startswith("seq_"):
            continue                      # the pair sequence only illustrates the crossing
        b = p["boxes"][0]
        r = lookup(records, video_sha, track_of(b["track_segment_id"]), p["frame"])
        lab = r["semantic_identity"] if r and S.is_player(r["semantic_identity"]) else None
        key = (b.get("player"), b.get("side")) if item["kind"] == Q.CROSSING else \
            ("moment", b.get("moment"))
        labels.setdefault(key, []).append(lab)
        refs.append({"picture": path, "identity_segment_id": r and r["identity_segment_id"],
                     "label": r and r["semantic_identity"]})
    flat = [x for v in labels.values() for x in v]
    if not flat or None in flat:
        return UNDETERMINED, refs
    if item["kind"] == Q.CONTINUITY:
        return (Q.SAME_THROUGHOUT if len(set(flat)) == 1 else Q.NOT_THE_SAME), refs
    one = {}
    for k, v in labels.items():
        if len(set(v)) != 1:
            return UNDETERMINED, refs
        one[k] = v[0]
    try:
        b1, a1 = one[(1, "before")], one[(1, "after")]
        b2, a2 = one[(2, "before")], one[(2, "after")]
    except KeyError:
        return UNDETERMINED, refs
    if b1 == b2:
        return UNDETERMINED, refs
    if b1 == a1 and b2 == a2:
        return Q.NO_SWAP, refs
    if a1 == b2 and a2 == b1:
        return Q.SWAPPED, refs
    return UNDETERMINED, refs


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--gt", action="append", required=True, help="frozen GT directory")
    ap.add_argument("--hash", action="append", required=True, help="its ground_truth_hash")
    args = ap.parse_args(argv)
    if len(args.gt) != len(args.hash):
        raise SystemExit("one --hash per --gt")
    cfg = HC.load()
    if cfg["instance"] != "trial":
        raise SystemExit("refused: HYBRID_IDENTITY_CONFIG must name a trial configuration")
    root = HC.store_root(cfg)
    man = TR.load_manifest(cfg["trial"]["manifest"])
    prov = json.load(open(os.path.join(root, "trial_item_provenance.json"), encoding="utf-8"))
    if not prov.get("verified_byte_identical") or \
            prov["manifest_sha256"] != TR.file_sha256(TR._abs(cfg["trial"]["manifest"])):
        raise SystemExit("refused: the provenance file is not verified against this manifest")
    records, sources = {}, []
    for d, h in zip(args.gt, args.hash):
        problems = FZ.verify_files(d, h)
        if problems:
            raise SystemExit(f"refused: {d} does not verify: {problems}")
        with io.open(os.path.join(d, FZ.GT_JSON), encoding="utf-8") as fh:
            doc = json.load(fh)
        sources.append({"session_id": doc["session_id"], "video_sha256": doc["video_sha256"],
                        "ground_truth_hash": h, "records": doc["record_count"]})
        for r in doc["records"]:
            records.setdefault((r["video_sha256"], int(r["track_id"])), []).append(r)
    out = {}
    for it in man["items"]:
        p = prov["items"].get(it["item_id"])
        vsha = it["internal"]["source_video_sha256"]
        src = next((s for s in sources if s["video_sha256"] == vsha), None)
        if p is None or src is None:
            continue
        label, refs = item_truth(it, p, records, vsha)
        out[it["item_id"]] = {"label": label, "source": f"identity_gt session "
                              f"{src['session_id']} (frozen, hash {src['ground_truth_hash']})",
                              "adjudicated_by": "identity_gt two-blind-review + adjudication "
                              f"of session {src['session_id']}", "pictures": refs}
    dst = os.path.join(root, "item_ground_truth.json")
    with open(dst, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(out, fh, indent=1)
    print(json.dumps({"items_with_truth": len(out), "of": len(man["items"]),
                      "undetermined": sum(v["label"] == UNDETERMINED for v in out.values()),
                      "sources": sources, "built_at": time.strftime("%Y-%m-%dT%H:%M:%S")},
                     indent=1))
    print("written", dst)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
