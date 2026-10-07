"""
Merging a chunked parallel run back into one timeline. No GPU, no model weights.

A synthetic "match" of 180 frames at 10 fps is cut into three 6-second chunks with a
2-second lead-in, and each chunk is given what a real per-chunk run would produce: its
own tracker ids (restarted, swapped, and in one chunk COLLIDING with chunk 0's), its own
stable identity ids, and its own camera shot counter. The merge must give back one
timeline in which every player keeps one id from the first frame to the last.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from src import chunk_merge as CM
from src.schemas import perception_schema as S
from _runner import main

FPS = 10.0
T = 180                 # frames in the whole "video"
CHUNK_SEC = 6.0         # 60 frames per chunk
LEAD_SEC = 2.0          # 20 lead-in frames
VIDEO_ID = "match"

# Per chunk: the local tracker id and the local identity number each true player gets.
# Chunk 1 swaps A/B; chunk 2 restarts at 1 and so collides with chunk 0's ids.
LOCAL_IDS = [{"A": 1, "B": 2, "C": 9},
             {"A": 4, "B": 3, "C": 7},
             {"A": 1, "B": 2, "C": 5}]
LOCAL_SIDS = [{"A": 1, "B": 2, "C": 3},
              {"A": 2, "B": 1, "C": 3},
              {"A": 1, "B": 2, "C": 3}]
C_FROM = 150            # player C walks on in chunk 2's owned window


def _box(who, f):
    j = (f % 5) * 0.5   # small deterministic jitter, IoU stays high frame to frame
    x = {"A": 100.0, "B": 600.0, "C": 1100.0}[who] + j
    return (x, 300.0 + j, x + 80.0, 500.0 + j)


def _true_shot(f, cuts):
    return sum(1 for c in cuts if f >= c)


def _identity(sid):
    return {"stable_player_id": sid, "global_player_id": None,
            "identity_status": "ACTIVE", "identity_source": "TRACK_CONTINUITY",
            "identity_score": None,
            "identity_evidence": {k: None for k in S.IDENTITY_EVIDENCE_COMPONENTS}}


def _record(chunk, g, mode, read_from, cuts, with_c=True):
    vid = VIDEO_ID if mode == "seek" else f"cut_{chunk}"
    local_f = g if mode == "seek" else g - read_from
    players = []
    for who in ("A", "B", "C"):
        if who == "C" and (g < C_FROM or not with_c):
            continue
        players.append(S.make_player(
            local_track_id=LOCAL_IDS[chunk][who], bbox=_box(who, g), confidence=0.9,
            provenance=S.DETECTED, confirmed=True,
            identity=_identity(f"{vid}_player_{LOCAL_SIDS[chunk][who]:02d}")))
    # a chunk's shot counter starts at 0 on the first frame IT read
    local_shot = _true_shot(g, cuts) - _true_shot(read_from, cuts)
    rec = S.make_frame_record(
        video_id=vid, frame_index=local_f, timestamp_seconds=local_f / FPS,
        court=S.make_court(False, reason_invalid="synthetic"), players=players,
        rackets=[], shuttle=None,
        diagnostics={"court_status": "ok", "player_status": "ok",
                     "racket_status": "skipped", "shuttle_status": "skipped"},
        shot={"shot_id": local_shot, "is_boundary": g in cuts, "is_dissolve": False})
    return S.validate(rec)


def build_chunks(mode="seek", cuts=(100, 125), drop_tail_of=None, extra_summary=None,
                 trailing=3, chunk_sec=CHUNK_SEC, with_c=True):
    root = tempfile.mkdtemp(prefix="chunk_merge_")
    dirs = []
    per = int(chunk_sec * FPS)
    lead = int(LEAD_SEC * FPS)
    n = T // per
    for i in range(n):
        own_start, own_end = i * per, (i + 1) * per
        read_from = max(0, own_start - lead)
        # a seek-mode run that asks for slightly more than it owns publishes trailing
        # frames; the merge must drop them, not duplicate them
        read_to = min(T, own_end + (trailing if i < n - 1 else 0))
        if drop_tail_of == i:
            read_to = own_end - 10
        d = os.path.join(root, f"chunk_{i}")
        os.makedirs(d)
        vid = VIDEO_ID if mode == "seek" else f"cut_{i}"
        with open(os.path.join(d, f"{vid}.jsonl"), "w", encoding="utf-8") as f:
            for g in range(read_from, read_to):
                f.write(json.dumps(_record(i, g, mode, read_from, cuts, with_c)) + "\n")
        summary = {"video_id": vid, "fps": FPS, "stride": 1, "wall_seconds": 10.0 + i,
                   "fps_end_to_end": 3.0, "models": {},
                   "component_failures": {"failure_counts": {"pose": i}}}
        summary.update(extra_summary or {})
        with open(os.path.join(d, f"{vid}.summary.json"), "w", encoding="utf-8") as f:
            json.dump(summary, f)
        dirs.append(d)
    plan = CM.make_plan(VIDEO_ID, mode, dirs, chunk_sec, LEAD_SEC)
    return root, plan


def run_merge(plan, root, cfg=None):
    out = os.path.join(root, "merged", "match.jsonl")
    meta = CM.merge(plan, out, out[:-6] + ".summary.json", cfg=cfg)
    recs = [json.loads(l) for l in open(out, encoding="utf-8")]
    return meta, recs


def _ids_by_true_player(recs):
    seen = {}
    for r in recs:
        for p in r["players"]:
            who = {100: "A", 600: "B", 1100: "C"}[int(p["bbox"][0] // 100 * 100)]
            seen.setdefault(who, set()).add(
                (p["local_track_id"], p["identity"]["stable_player_id"]))
    return seen


# ---------------------------------------------------------------------------- tests
def test_seek_merge_is_one_contiguous_timeline():
    root, plan = build_chunks("seek")
    meta, recs = run_merge(plan, root)
    assert [r["frame_index"] for r in recs] == list(range(T))
    assert meta["records_written"] == T
    assert meta["merge"]["coverage_gaps"] == []
    assert {r["video_id"] for r in recs} == {VIDEO_ID}
    # trailing frames past a chunk's ownership were dropped, not duplicated
    assert meta["chunks"][0]["trailing_records_dropped"] == 3
    assert meta["chunks"][1]["lead_in_records_dropped"] == 20


def test_every_player_keeps_one_track_id_and_one_stable_id():
    root, plan = build_chunks("seek")
    _, recs = run_merge(plan, root)
    ids = _ids_by_true_player(recs)
    for who in ("A", "B", "C"):
        assert len(ids[who]) == 1, (who, ids[who])
    (a,), (b,), (c,) = ids["A"], ids["B"], ids["C"]
    # three people, three different ids - including C, whose local id 5 in chunk 2 must
    # not be confused with anyone in chunk 0
    assert len({a[0], b[0], c[0]}) == 3
    assert len({a[1], b[1], c[1]}) == 3
    # chunk 0 is the reference timeline: its ids survive unchanged
    assert a == (1, "match_player_01") and b == (2, "match_player_02")


def test_colliding_local_ids_in_a_later_chunk_are_not_merged_by_number():
    # chunk 2 reuses local ids 1 and 2, but chunk 1 swapped A/B to 4/3. If ids were joined
    # by number instead of by overlap, A and B would trade identities at 12 s.
    root, plan = build_chunks("seek")
    _, recs = run_merge(plan, root)
    for r in recs:
        for p in r["players"]:
            if p["bbox"][0] < 200:
                assert p["local_track_id"] == 1, r["frame_index"]


def test_shot_ids_continue_across_chunks():
    cuts = (100, 125)
    root, plan = build_chunks("seek", cuts=cuts)
    _, recs = run_merge(plan, root)
    for r in recs:
        assert r["shot"]["shot_id"] == _true_shot(r["frame_index"], cuts), r["frame_index"]


def test_cut_exactly_on_a_chunk_boundary():
    cuts = (60, 120)
    root, plan = build_chunks("seek", cuts=cuts)
    meta, recs = run_merge(plan, root)
    for r in recs:
        assert r["shot"]["shot_id"] == _true_shot(r["frame_index"], cuts), r["frame_index"]
    assert [b["cut_at_boundary"] for b in meta["merge"]["boundaries"]] == [True, True]


def test_boundary_report_names_every_pair():
    root, plan = build_chunks("seek")
    meta, _ = run_merge(plan, root)
    b1, b2 = meta["merge"]["boundaries"]
    assert {(p["global_track_id"], p["next_local_track_id"]) for p in b1["pairs"]} == \
        {(1, 4), (2, 3)}
    assert {(p["global_track_id"], p["next_local_track_id"]) for p in b2["pairs"]} == \
        {(1, 1), (2, 2)}
    for b in (b1, b2):
        assert b["overlap_frames_used"] == int(CM.DEFAULT_MATCH_WINDOW_SEC * FPS)
        assert b["unmatched_prev_track_ids"] == [] and "warning" not in b
    assert meta["gpu_seconds_total"] == 33.0 and meta["wall_seconds_slowest_chunk"] == 12.0
    assert meta["component_failures"]["failure_counts"] == {"pose": 3}


def test_split_mode_shifts_frames_back_to_source_time():
    root, plan = build_chunks("split")
    assert [c["file_offset_sec"] for c in plan["chunks"]] == [0.0, 4.0, 10.0]
    _, recs = run_merge(plan, root)
    assert [r["frame_index"] for r in recs] == list(range(T))
    assert all(abs(r["timestamp_seconds"] - r["frame_index"] / FPS) < 1e-6 for r in recs)
    assert {r["video_id"] for r in recs} == {VIDEO_ID}
    ids = _ids_by_true_player(recs)
    assert all(len(v) == 1 for v in ids.values()), ids
    # every stable id now lives in the merged video's namespace, not "cut_N_player_..."
    assert all(sid.startswith(f"{VIDEO_ID}_player_")
               for v in ids.values() for _, sid in v)


def test_split_mode_refuses_frame_hashed_layers():
    root, plan = build_chunks("split", extra_summary={"contact_detection": {}})
    try:
        run_merge(plan, root)
    except CM.MergeError as exc:
        assert "seek mode" in str(exc)
        return
    raise AssertionError("split-mode merge of contact ids was not refused")


def test_seek_mode_keeps_frame_hashed_layers():
    # in seek mode frame_index and video_id are already global, so a contact event id
    # sha1(video_id|frame) is the id a whole-video run would publish
    root, plan = build_chunks("seek", extra_summary={"contact_detection": {}})
    meta, _ = run_merge(plan, root)
    assert meta["records_written"] == T


def test_coverage_gap_is_reported():
    root, plan = build_chunks("seek", drop_tail_of=1, trailing=0)
    meta, recs = run_merge(plan, root)
    assert len(recs) == T - 10
    assert meta["merge"]["coverage_gaps"] == [
        {"after_chunk": 1, "from_frame": 109, "to_frame": 120}]


def test_plan_ownership_must_be_contiguous():
    root, plan = build_chunks("seek")
    plan["chunks"][1]["own_end_sec"] = 11.0
    try:
        CM.validate_plan(plan)
    except CM.MergeError as exc:
        assert "contiguous" in str(exc)
        return
    raise AssertionError("a gap in ownership was accepted")


def test_unfinished_chunk_is_refused():
    root, plan = build_chunks("seek")
    os.remove(os.path.join(plan["chunks"][2]["dir"], "match.summary.json"))
    try:
        run_merge(plan, root)
    except CM.MergeError as exc:
        assert "did not finish" in str(exc)
        return
    raise AssertionError("a chunk without a summary was merged")


def test_low_support_pair_is_not_stitched():
    # one coincidental overlapping frame must not join two different people
    prev = {f: [{"local_track_id": 1, "bbox": [0, 0, 10, 10]}] for f in range(20)}
    nxt = {f: [{"local_track_id": 8, "bbox": [500, 0, 510, 10]}] for f in range(20)}
    nxt[19] = [{"local_track_id": 8, "bbox": [0, 0, 10, 10]}]
    rep = CM.stitch_boundary(prev, nxt)
    assert rep["pairs"] == []
    assert rep["unmatched_prev_track_ids"] == [1]
    assert rep["unmatched_next_local_track_ids"] == [8]


def test_track_ids_are_remapped_at_any_depth():
    space = CM.IdSpace("v")
    r = CM.ChunkRemap(space, "c1", 0, FPS, is_first=False)
    r.tracks[4] = 1
    space.reserve_track(1)
    out = CM._rewrite_ids({"system": {"x": {"associated_local_track_id": 4,
                                            "track_ids": [4, 6],
                                            "scoped_track_id": "c1:4",
                                            "who": "c1_player_03"}}}, r)
    x = out["system"]["x"]
    assert x["associated_local_track_id"] == 1
    assert x["track_ids"][0] == 1 and x["track_ids"][1] != 1
    assert x["scoped_track_id"] == "v:1"
    assert x["who"] == "v_player_01"


AGGREGATES = {"rally_segmentation": {}, "player_performance_analytics": {},
              "match_analytics": {}}


def experimental_cfg():
    import yaml
    from src import experimental_full_stack as EFS
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    with open(os.path.join(root, "config", "unified_pipeline.yaml"), encoding="utf-8") as f:
        cfg = EFS.expand_experimental_config(yaml.safe_load(f))
    cfg["pipeline_mode"] = "experimental_full_stack"
    cfg["experimental_full_stack"] = {"enabled": True, "mode": "observe",
                                      "allow_experimental_execution": True,
                                      "domain_sport": "badminton", "domain_declared": True}
    return cfg


def _replayed(recs):
    names = [k for k in CM.REPLAYED_LAYERS]
    return [{n: (r.get("experimental_analytics") or {}).get(n) for n in names} for r in recs]


def test_replayed_aggregates_match_a_whole_video_run():
    # the same perception, once as three merged chunks and once as one unchunked run:
    # rally, player and match analytics must come out identical frame for frame
    cfg = experimental_cfg()
    root3, plan3 = build_chunks("seek", extra_summary=AGGREGATES, with_c=False)
    root1, plan1 = build_chunks("seek", extra_summary=AGGREGATES, with_c=False,
                                chunk_sec=T / FPS)
    meta3, recs3 = run_merge(plan3, root3, cfg)
    meta1, recs1 = run_merge(plan1, root1, cfg)
    assert len(recs3) == len(recs1) == T
    assert all(v is not None for v in _replayed(recs3)[0].values())
    assert _replayed(recs3) == _replayed(recs1)
    for k in ("rally_segmentation", "player_performance_analytics", "match_analytics"):
        assert json.dumps(meta3[k], sort_keys=True, default=str) ==             json.dumps(meta1[k], sort_keys=True, default=str), k
    assert meta3["merge"]["replayed_layers"] == [
        "rally_segmentation", "player_performance_analytics", "match_analytics"]


def test_per_chunk_aggregate_nodes_are_discarded():
    # a chunk's own rally node saw one minute; it must never survive into the merge
    cfg = experimental_cfg()
    root, plan = build_chunks("seek", extra_summary=AGGREGATES, with_c=False)
    path = os.path.join(plan["chunks"][1]["dir"], "match.jsonl")
    lines = [json.loads(l) for l in open(path, encoding="utf-8")]
    for r in lines:
        r.setdefault("experimental_analytics", {})["rally"] = {"stale": True}
    with open(path, "w", encoding="utf-8") as f:
        f.write("".join(json.dumps(r) + "\n" for r in lines))
    _, recs = run_merge(plan, root, cfg)
    assert not any((r.get("experimental_analytics") or {}).get("rally") == {"stale": True}
                   for r in recs)


def test_aggregates_without_a_config_that_enables_them_are_refused():
    import yaml
    root, plan = build_chunks("seek", extra_summary=AGGREGATES)
    here = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    with open(os.path.join(here, "config", "unified_pipeline.yaml"), encoding="utf-8") as f:
        production = yaml.safe_load(f)
    try:
        run_merge(plan, root, production)
    except CM.MergeError as exc:
        assert "does not enable" in str(exc)
        return
    raise AssertionError("aggregates were merged under a config that disables them")


def test_merge_does_not_import_torch():
    # the merge runs in a CPU-only container; it must not need the CUDA image
    import subprocess
    here = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    code = ("import sys; sys.path.insert(0, '.'); from src import chunk_merge as CM; "
            "CM._replay_pipeline_class(); print('torch' in sys.modules)")
    out = subprocess.run([sys.executable, "-c", code], cwd=here, capture_output=True,
                         text=True, check=True).stdout.strip()
    assert out == "False", out


if __name__ == "__main__":
    main(globals(), "chunk_merge")
