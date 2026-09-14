"""
STEP 16 - blind labelling packets for cross-shot episodes.

    python scripts/make_cross_shot_packets.py

One directory per episode under outputs/cross_shot/review_packets/<episode_id>/:

    packet.json   the blind episode (CrossShotEpisode.blind()), guarded by assert_blind
    sheet.jpg     ONE image carrying everything pass 1 needs: the old track before it
                  dies, the transition itself, what the camera showed during the gap,
                  the new track after it is born, and the two crops side by side

WHAT THE ANNOTATOR IS SHOWN, AND WHAT IS WITHHELD
    Shown: raw frames, the two tracks drawn, every other tracked person in grey, the
    frame numbers, and an explicit panel of the intervening footage so the reviewer can
    say what the camera was actually on. That last panel is what makes the scene label
    (REPLAY / CLOSE_UP / CROWD / GRAPHIC / MATCH_PLAY) answerable at all.

    Withheld: the court distance, the boundary type, the profile sizes, the strata, and
    every model quantity. The whole cross-shot policy is a threshold on court distance
    and a gate on boundary type, so showing either would be showing the answer - which is
    why both are in `BANNED_IN_PACKET` even though they are measurements rather than
    predictions.

    NOT drawn, deliberately: the Kalman forward prediction that the same-shot packets
    carry. Across a cut the camera transform changed, so a pixel-space prediction of
    where the old track "should" be is meaningless, and drawing a confident white box in
    the wrong place would actively mislead the reviewer.
"""
from __future__ import annotations

import argparse
import json
import os
import sys

import cv2
import numpy as np

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

from make_continuity_review_packets import (banner, crop_box, dashed,   # noqa: E402,F401
                                            draw_panel, grid)
from player_tracking.continuity_groundtruth import sample_balanced      # noqa: E402
from player_tracking.cross_shot_groundtruth import (CROSS_SHOT_AXES,    # noqa: E402
                                                    CrossShotEpisode, assert_blind)
from player_tracking.schemas import to_jsonable                         # noqa: E402

CAND = os.path.join(HERE, "outputs", "cross_shot", "candidates")
SEGMENTS = os.path.join(HERE, "outputs", "identity_ground_truth", "candidates",
                        "segments")
OUT = os.path.join(HERE, "outputs", "cross_shot")

# ---------------------------------------------------------------- the sampling rule
# DECLARED BEFORE ANY LABEL EXISTS, and it is the SAME round-robin stratified sampler the
# same-shot corpus used, with a fixed seed. It selects by situation strata - boundary
# type, gap length, profile size, court evidence - and never by a model score or by a
# predicted class. The two datasets are therefore constructed the same way and their
# results are comparable.
SAMPLE_TARGET = 56
SAMPLE_SEED = 20260824
SAMPLING_RULE = {
    "target": SAMPLE_TARGET,
    "seed": SAMPLE_SEED,
    "sampler": "player_tracking.continuity_groundtruth.sample_balanced",
    "axes": list(CROSS_SHOT_AXES),
    "selects_by": "situation strata only",
    "never_selects_by": ["model score", "predicted class", "court distance rank",
                         "whether the pair looks like a match"],
    "why_56": "the same-shot frozen corpus is 56 episodes; matching it makes the "
              "cross-shot and same-shot results directly comparable rather than "
              "differently powered",
}


class Seg:
    """Sequential-ish frame access for one segment. Seeks only when it has to."""

    def __init__(self, tag):
        with open(os.path.join(SEGMENTS, f"{tag}_episodes.json"), encoding="utf-8") as f:
            self.meta = json.load(f)
        with open(os.path.join(SEGMENTS, f"{tag}_frames.json"), encoding="utf-8") as f:
            self.frames = {int(x["frame_index"]): x for x in json.load(f)["frames"]}
        self.cuts = set(int(x) for x in self.meta.get("shot_boundaries", []))
        self.cap = cv2.VideoCapture(self.meta["video"])
        self._pos = None

    def read(self, idx):
        idx = int(idx)
        if self._pos != idx:
            self.cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
        ok, f = self.cap.read()
        self._pos = idx + 1 if ok else None
        return f if ok else None

    def players(self, i):
        return (self.frames.get(int(i)) or {}).get("players", [])

    def court_valid(self, i):
        return bool((self.frames.get(int(i)) or {}).get("court_valid", False))


def last_court_valid(seg: Seg, tid: int, lo: int, hi: int, tail: bool = True):
    """
    The frame the identity evidence actually comes from, and the box on it.

    A long track that was alive when the camera went to a close-up keeps being tracked
    onto whatever the box lands on, so its LAST frame is frequently a drifted slice of a
    background person. Production never uses that frame - the court profile is built from
    court-valid observations - so showing the annotator the last frame would be showing
    them worse evidence than the model gets, and inviting a DIFFERENT_PLAYER verdict for
    a reason the model cannot see. This returns the last (or first) frame where the court
    solved AND the track was really detected there.
    """
    rng = range(hi, lo - 1, -1) if tail else range(lo, hi + 1)
    for fi in rng:
        if not seg.court_valid(fi):
            continue
        for p in seg.players(fi):
            if int(p.get("track_id", -1)) != int(tid):
                continue
            if (p.get("detection_source") or "") == "predicted":
                continue
            return fi, p.get("bbox_xyxy")
    return None, None


def build_sheet(ep: CrossShotEpisode, seg: Seg, out_dir: str) -> bool:
    oe, ns = ep.old_track_end, ep.new_track_start
    gap = ns - oe
    of, ob = last_court_valid(seg, ep.old_track_id, ep.old_track_start, oe, tail=True)
    nf, nb = last_court_valid(seg, ep.new_track_id, ns, ep.new_track_end, tail=False)
    # Three samples INSIDE the gap, evenly spaced, so the reviewer sees what the camera
    # was on rather than having to infer it from the two endpoints.
    g1, g2, g3 = oe + max(1, gap // 4), oe + max(1, gap // 2), oe + max(1, 3 * gap // 4)
    picks = [
        (of, f"OLD TRACK T{ep.old_track_id} - LAST CLEAR VIEW"),
        (oe, f"old track T{ep.old_track_id} last frame"),
        (g1, "during the gap"),
        (g2, "during the gap"),
        (g3, "during the gap"),
        (ns, f"new track T{ep.new_track_id} first frame"),
        (nf, f"NEW TRACK T{ep.new_track_id} - FIRST CLEAR VIEW"),
        (None if nf is None else nf + 25, "new track, later"),
    ]
    tiles = []
    for fi, lab in picks:
        if fi is None:
            continue
        f = seg.read(fi)
        if f is None:
            continue
        tiles.append(draw_panel(f, seg.players(fi), ep.old_track_id, ep.new_track_id,
                                None, f"f{fi}  {lab}", seg.court_valid(fi),
                                fi in seg.cuts, scale_to=(512, 288)))
    if len(tiles) < 4:
        return False
    sheet = grid(tiles, 4, 512, 288)

    # ---- the crop pair, on the SAME sheet so one image answers the question. Taken from
    # the CLEAR VIEW frames, for the same reason the panels are.
    strip = None
    fo = None if of is None else seg.read(of)
    fn = None if nf is None else seg.read(nf)
    if fo is not None and fn is not None and ob and nb:
        a, b = crop_box(fo, ob, out_h=300), crop_box(fn, nb, out_h=300)
        pad = np.zeros((300, 30, 3), np.uint8)
        strip = np.hstack([a, pad, b])
        lab = banner([f"LEFT = OLD track {ep.old_track_id} at f{of}      "
                      f"RIGHT = NEW track {ep.new_track_id} at f{nf}",
                      "same shirt / shorts / skin tone / build?  "
                      "(crops are scaled to equal height - ignore apparent size)"],
                     max(strip.shape[1], 640))
        if lab.shape[1] > strip.shape[1]:
            strip = np.hstack([strip, np.zeros((300, lab.shape[1] - strip.shape[1], 3),
                                               np.uint8)])
        strip = np.vstack([lab, strip])
        if strip.shape[1] < sheet.shape[1]:
            strip = np.hstack([strip, np.zeros(
                (strip.shape[0], sheet.shape[1] - strip.shape[1], 3), np.uint8)])
        else:
            strip = strip[:, :sheet.shape[1]]

    head = banner([
        f"{ep.episode_id}   {ep.video_id} / {ep.segment_id}",
        f"OLD track {ep.old_track_id} (amber, frames {ep.old_track_start}-{oe})   ->   "
        f"NEW track {ep.new_track_id} (cyan, frames {ns}-{ep.new_track_end})",
        f"temporal gap {gap} frames    grey boxes = other tracked people",
        "Q1: are the old track and the new track the SAME PHYSICAL PLAYER?   "
        "SAME_PLAYER / DIFFERENT_PLAYER / UNCERTAIN",
        "Q2: what did the camera show DURING the gap?   MATCH_PLAY / REPLAY / CLOSE_UP "
        "/ CROWD_OR_BENCH / GRAPHIC / UNRELATED_SCENE / UNCLEAR",
    ], sheet.shape[1])
    parts = [head, sheet] + ([strip] if strip is not None else [])
    cv2.imwrite(os.path.join(out_dir, "sheet.jpg"), np.vstack(parts),
                [cv2.IMWRITE_JPEG_QUALITY, 82])
    return True


def _box(players, tid):
    for p in players:
        if int(p.get("track_id", -1)) == int(tid):
            return p.get("bbox_xyxy")
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", default=OUT)
    ap.add_argument("--target", type=int, default=SAMPLE_TARGET)
    ap.add_argument("--only", default=None)
    a = ap.parse_args()

    with open(os.path.join(CAND, "all_cross_shot_pairs.json"), encoding="utf-8") as f:
        src = json.load(f)
    pop = [CrossShotEpisode(**e) for e in src["episodes"]]

    chosen, sample_meta = sample_balanced(pop, a.target, seed=SAMPLE_SEED)
    chosen.sort(key=lambda e: (e.video_id, e.segment_id, e.old_track_end,
                               e.new_track_start))

    frozen, segs = [], {}
    want = None if not a.only else set(a.only.split(","))
    for i, ep in enumerate(chosen, 1):
        source = ep.episode_id
        ep.episode_id = f"xs_{i:03d}"
        frozen.append({**ep.to_dict(), "source_episode_id": source})
        if want is not None and ep.episode_id not in want:
            continue
        if ep.segment_id not in segs:
            segs[ep.segment_id] = Seg(ep.segment_id)
        d = os.path.join(a.out_dir, "review_packets", ep.episode_id)
        os.makedirs(d, exist_ok=True)
        packet = assert_blind(ep.blind())
        with open(os.path.join(d, "packet.json"), "w", encoding="utf-8") as f:
            json.dump(to_jsonable(packet), f, indent=1)
        ok = build_sheet(ep, segs[ep.segment_id], d)
        print(f"  {ep.episode_id}  {ep.segment_id}  T{ep.old_track_id}->"
              f"T{ep.new_track_id}  gap {ep.gap_frames}"
              + ("" if ok else "   (INCOMPLETE)"), flush=True)

    for s in segs.values():
        s.cap.release()

    os.makedirs(os.path.join(a.out_dir, "labels"), exist_ok=True)
    with open(os.path.join(a.out_dir, "labels", "episodes_frozen.json"), "w",
              encoding="utf-8") as f:
        json.dump(to_jsonable({
            "n": len(frozen),
            "population": len(pop),
            "sampling_rule": SAMPLING_RULE,
            "sample_meta": sample_meta,
            "note": "canonical cross-shot episode list. episode_id is assigned here and "
                    "is stable; the join key to model output is "
                    "(video_id, segment_id, old_track_id, new_track_id).",
            "episodes": frozen}), f, indent=1)
    print(f"\n{len(frozen)} of {len(pop)} episodes frozen -> "
          f"labels/episodes_frozen.json   {sample_meta}")


if __name__ == "__main__":
    main()
