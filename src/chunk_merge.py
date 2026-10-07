"""
Merge the per-chunk outputs of a parallel run back into ONE video timeline.

WHY THIS EXISTS
    A 10-minute 60 fps video is ~36,000 frames at ~3 fps end to end - over three hours
    on one GPU. Splitting it into one-minute chunks and running each chunk on its own GPU
    task cuts the wall clock ~10x, but every stateful layer then restarts per chunk:
    tracker ids restart, stable identity ids restart, camera shot ids restart, and the
    aggregate layers (rally, player analytics, match analytics) only ever saw one minute.
    This module puts one timeline back together.

THE CHUNK CONTRACT (written by the splitter, read here)
    Each chunk OWNS a half-open window [own_start_sec, own_end_sec) of the SOURCE video,
    and is run starting `lead_in` seconds EARLIER than it owns. The lead-in exists so
    every short-memory layer - the tracker, the shuttle temporal filter, contact detection,
    segmentation, association - is warmed up by the time the chunk's owned window starts.
    Lead-in frames are never published; they are used only to stitch ids across the
    boundary, because the same frames are also owned (and published) by the previous chunk.

    For a short-memory layer this makes the owned window's output identical to a whole-
    video run once the layer's memory is shorter than the lead-in. That is the whole
    argument for keeping those layers' per-chunk output, and it is why the lead-in is a
    parameter the plan records rather than a constant.

TWO WAYS A CHUNK CAN BE RUN
    seek   every task opens the SAME file with --start/--seconds. frame_index and
           video_id are already global, so every frame-derived id (contact event ids are
           sha1(video_id|frame)) is already the id a whole-video run would produce.
           RECOMMENDED: transcode a 4K upload to ONE 1080p file first, then seek into it.
    split  every task opens its OWN cut file. frame_index restarts at 0 and video_id is
           the cut file's name. Records are shifted back to source frames here, but ids
           HASHED from a local frame cannot be repaired, so split mode refuses to merge
           chunks that ran any layer which publishes such ids.

WHAT IS STITCHED, WHAT IS REPLAYED, WHAT IS KEPT
    stitched  local_track_id (and every field that carries one), stable_player_id,
              camera shot_id, video_id, frame_index/timestamp (split mode).
    replayed  rally_segmentation, player_performance_analytics, match_analytics. Their
              memory is unbounded (a rally can outlast any lead-in; the analytics
              aggregate the whole video), so per-chunk output is discarded and the layers
              are re-run over the merged records using the pipeline's OWN helper methods -
              see ReplayPipeline - so there is no second implementation to drift.
    kept      everything else, from the chunk that owns the frame.

WHAT THIS DOES NOT CLAIM
    Stitching is an IoU match over the overlap frames. It is reported per boundary - every
    accepted pair with its support, every track left unmatched - so a bad join is visible
    in the manifest instead of being silently folded into one player's history.
    `global_player_id` stays null: a chunk join is the same camera timeline, not a
    cross-video identity, and the schema's invariant is not touched.
"""
from __future__ import annotations

import glob
import json
import os
import re
import sys
from collections import Counter, OrderedDict, defaultdict
from typing import Dict, Iterator, List, Optional, Tuple

_HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

from src.schemas import perception_schema as S                          # noqa: E402

MODES = ("seek", "split")

# Every record field that carries a TRACKER id. Remapped wherever it appears, at any depth,
# so a layer that references a track (identity events, association, contact candidates)
# keeps pointing at the same player after the merge.
TRACK_ID_KEYS = frozenset({
    "local_track_id", "track_id", "player_track_id", "runner_up_player_track_id",
    "associated_local_track_id", "new_track_id", "old_track_id", "source_track_id",
    "candidate_track_id"})
TRACK_ID_LIST_KEYS = frozenset({"track_ids"})
SCOPED_TRACK_KEYS = frozenset({"scoped_track_id"})

# Aggregate layers: unbounded memory, so per-chunk output is wrong by construction and
# is replayed over the merged timeline. Order matters - it is _process_one's order.
REPLAYED_LAYERS = ("rally", "player_performance_analytics", "match_analytics")
REPLAYED_SUMMARY_KEYS = {"rally": "rally_segmentation",
                         "player_performance_analytics": "player_performance_analytics",
                         "match_analytics": "match_analytics"}

# Layers whose published ids are HASHED from (video_id, local frame index). Correct in seek
# mode, unrepairable in split mode.
FRAME_HASHED_SUMMARY_KEYS = ("contact_detection", "contact_event_segmentation",
                             "contact_event_attribution", "shot_features",
                             "shot_classification")

# IoU at or above which two boxes on the same frame are counted as the same player.
DEFAULT_MATCH_IOU = 0.5
# Seconds at the END of the overlap used for matching: the next chunk's tracker is still
# warming up at the start of its lead-in, and its early tracks are the least reliable.
DEFAULT_MATCH_WINDOW_SEC = 2.0
# A pair needs at least this many co-occurring frames, and at least this fraction of the
# frames on which the rarer of the two tracks was present.
DEFAULT_MIN_MATCH_FRAMES = 3
DEFAULT_MIN_MATCH_FRACTION = 0.5


class MergeError(Exception):
    """The chunks cannot be merged into a trustworthy timeline."""


# ------------------------------------------------------------------------------- plan
def load_plan(path: str) -> dict:
    with open(path, encoding="utf-8") as f:
        plan = json.load(f)
    return validate_plan(plan, base_dir=os.path.dirname(os.path.abspath(path)))


def validate_plan(plan: dict, base_dir: str = ".") -> dict:
    for key in ("video_id", "mode", "chunks"):
        if key not in plan:
            raise MergeError(f"plan is missing {key!r}")
    if plan["mode"] not in MODES:
        raise MergeError(f"plan mode must be one of {MODES}, got {plan['mode']!r}")
    chunks = sorted(plan["chunks"], key=lambda c: int(c["index"]))
    if not chunks:
        raise MergeError("plan has no chunks")
    if [int(c["index"]) for c in chunks] != list(range(len(chunks))):
        raise MergeError("chunk indices must be 0..N-1 with no gaps")
    for c in chunks:
        c["dir"] = c["dir"] if os.path.isabs(c["dir"]) else os.path.join(base_dir, c["dir"])
        c["file_offset_sec"] = float(c.get("file_offset_sec", 0.0))
        c["own_start_sec"] = float(c["own_start_sec"])
        c["own_end_sec"] = (None if c.get("own_end_sec") is None
                            else float(c["own_end_sec"]))
        if plan["mode"] == "seek" and c["file_offset_sec"] != 0.0:
            raise MergeError(f"chunk {c['index']}: seek mode reads the source file, so "
                             f"file_offset_sec must be 0")
    # Ownership must tile the timeline exactly: a gap loses frames, an overlap publishes
    # them twice.
    if chunks[0]["own_start_sec"] != 0.0:
        raise MergeError("chunk 0 must own the timeline from 0 s")
    for a, b in zip(chunks, chunks[1:]):
        if a["own_end_sec"] is None or a["own_end_sec"] != b["own_start_sec"]:
            raise MergeError(f"chunk {a['index']} owns up to {a['own_end_sec']} but chunk "
                             f"{b['index']} starts at {b['own_start_sec']}: ownership must "
                             f"be contiguous")
    plan["chunks"] = chunks
    return plan


def make_plan(video_id: str, mode: str, chunk_dirs: List[str], chunk_seconds: float,
              lead_in_seconds: float, video_path: Optional[str] = None,
              config: Optional[str] = None) -> dict:
    """The plan for fixed-length chunks, as the splitter would write it."""
    chunks = []
    for i, d in enumerate(chunk_dirs):
        own_start = i * chunk_seconds
        chunks.append({
            "index": i, "dir": d,
            "own_start_sec": own_start,
            "own_end_sec": None if i == len(chunk_dirs) - 1 else own_start + chunk_seconds,
            # split mode: the cut file begins lead_in seconds before the owned window
            "file_offset_sec": (0.0 if mode == "seek"
                                else max(0.0, own_start - lead_in_seconds)),
        })
    return validate_plan({"video_id": video_id, "mode": mode, "video_path": video_path,
                          "config": config, "lead_in_seconds": lead_in_seconds,
                          "chunks": chunks})


def chunk_files(chunk_dir: str) -> Tuple[str, str]:
    """The one JSONL and its summary in a chunk's output directory."""
    jsonl = sorted(glob.glob(os.path.join(chunk_dir, "*.jsonl")))
    if len(jsonl) != 1:
        raise MergeError(f"{chunk_dir}: expected exactly one .jsonl, found {len(jsonl)} - "
                         f"give every chunk its own --out-dir")
    summary = jsonl[0][:-len(".jsonl")] + ".summary.json"
    if not os.path.exists(summary):
        raise MergeError(f"{chunk_dir}: {os.path.basename(summary)} is missing - the "
                         f"chunk did not finish")
    return jsonl[0], summary


def read_jsonl(path: str) -> Iterator[dict]:
    with open(path, encoding="utf-8") as f:
        for n, line in enumerate(f, 1):
            line = line.strip()
            if line:
                try:
                    yield json.loads(line)
                except json.JSONDecodeError as exc:
                    raise MergeError(f"{path}:{n}: truncated or corrupt record ({exc})")


# ----------------------------------------------------------------------- id remapping
class IdSpace:
    """
    Global id allocation across chunks. One instance per merge.

    Track ids: chunk 0 keeps its own ids; every later local id is either matched to an
    existing global id at its chunk's boundary or allocated a fresh one on first sight.
    Stable identity ids are renamed into the merged video's namespace the same way.
    """

    def __init__(self, video_id: str):
        self.video_id = video_id
        self.next_track = 1
        self.next_player = 1

    def new_track(self) -> int:
        tid = self.next_track
        self.next_track += 1
        return tid

    def reserve_track(self, tid: int) -> None:
        self.next_track = max(self.next_track, int(tid) + 1)

    def new_player(self) -> str:
        sid = f"{self.video_id}_player_{self.next_player:02d}"
        self.next_player += 1
        return sid

    def reserve_player(self, n: int) -> None:
        self.next_player = max(self.next_player, int(n) + 1)


class ChunkRemap:
    """The id, frame and shot translation for ONE chunk."""

    def __init__(self, space: IdSpace, chunk_video_id: str, frame_offset: int,
                 fps: float, is_first: bool):
        self.space = space
        self.chunk_video_id = chunk_video_id
        self.frame_offset = int(frame_offset)
        self.time_offset = frame_offset / fps if fps else 0.0
        self.is_first = is_first
        self.tracks: Dict[int, int] = {}
        self.players: Dict[str, str] = {}
        self._sid_re = re.compile(rf"^{re.escape(chunk_video_id)}_player_(\d+)$")
        self.shot_local0: Optional[int] = None
        self.shot_global0: Optional[int] = None

    # -- tracks
    def track(self, local: int) -> int:
        local = int(local)
        if local not in self.tracks:
            if self.is_first:
                # chunk 0 is the reference timeline: its ids are kept as they are
                self.space.reserve_track(local)
                self.tracks[local] = local
            else:
                self.tracks[local] = self.space.new_track()
        return self.tracks[local]

    # -- stable identity ids
    def player(self, sid: str) -> str:
        if sid not in self.players:
            m = self._sid_re.match(sid)
            if self.is_first and m:
                n = int(m.group(1))
                self.space.reserve_player(n)
                self.players[sid] = f"{self.space.video_id}_player_{n:02d}"
            else:
                self.players[sid] = self.space.new_player()
        return self.players[sid]

    def is_player_id(self, v) -> bool:
        return isinstance(v, str) and bool(self._sid_re.match(v))

    # -- camera shots
    def anchor_shots(self, local_shot: int, global_shot: int) -> None:
        self.shot_local0, self.shot_global0 = int(local_shot), int(global_shot)

    def shot(self, local_shot: int) -> int:
        if self.shot_local0 is None:
            return int(local_shot)
        return int(local_shot) - self.shot_local0 + self.shot_global0

    # -- whole record
    def apply(self, rec: dict, video_id: str) -> dict:
        rec = _rewrite_ids(rec, self)
        rec["video_id"] = video_id
        if self.frame_offset:
            rec["frame_index"] = int(rec["frame_index"]) + self.frame_offset
            rec["timestamp_seconds"] = round(
                float(rec["timestamp_seconds"]) + self.time_offset, 4)
        shot = rec.get("shot")
        if isinstance(shot, dict) and "shot_id" in shot:
            shot["shot_id"] = self.shot(shot["shot_id"])
        return rec


def _rewrite_ids(node, remap: ChunkRemap):
    if isinstance(node, dict):
        out = {}
        for k, v in node.items():
            if k in TRACK_ID_KEYS and isinstance(v, int) and not isinstance(v, bool):
                out[k] = remap.track(v)
            elif k in TRACK_ID_LIST_KEYS and isinstance(v, list):
                out[k] = [remap.track(x) if isinstance(x, int) else x for x in v]
            elif k in SCOPED_TRACK_KEYS and isinstance(v, str) and ":" in v:
                _, tid = v.rsplit(":", 1)
                out[k] = (f"{remap.space.video_id}:{remap.track(int(tid))}"
                          if tid.isdigit() else v)
            else:
                out[k] = _rewrite_ids(v, remap)
        return out
    if isinstance(node, list):
        return [_rewrite_ids(v, remap) for v in node]
    if remap.is_player_id(node):
        return remap.player(node)
    return node


# --------------------------------------------------------------------- boundary stitch
def _iou(a, b) -> float:
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    if inter <= 0:
        return 0.0
    ua = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / ua if ua > 0 else 0.0


def _sid(p: dict) -> Optional[str]:
    ident = p.get("identity")
    return ident.get("stable_player_id") if isinstance(ident, dict) else None


def stitch_boundary(prev_frames: Dict[int, List[dict]], next_frames: Dict[int, List[dict]],
                    window_frames: Optional[set] = None, iou_thr: float = DEFAULT_MATCH_IOU,
                    min_frames: int = DEFAULT_MIN_MATCH_FRAMES,
                    min_fraction: float = DEFAULT_MIN_MATCH_FRACTION) -> dict:
    """
    Match the next chunk's LOCAL tracks to the previous chunk's GLOBAL tracks.

    `prev_frames` holds already-remapped player records keyed by GLOBAL frame index;
    `next_frames` the next chunk's lead-in records, unremapped, on the same frames. Greedy
    one-to-one assignment by co-occurrence count, then summed IoU. A pair is accepted only
    with enough support; everything else stays unmatched and gets a new id - a split
    player is a visible fragment, a wrong merge is two people's history under one id.
    """
    frames = sorted(set(prev_frames) & set(next_frames))
    if window_frames is not None:
        frames = [f for f in frames if f in window_frames]
    hits: Counter = Counter()
    iou_sum: Dict[Tuple[int, int], float] = defaultdict(float)
    seen_prev: Counter = Counter()
    seen_next: Counter = Counter()
    sid_votes: Dict[Tuple[int, int], Counter] = defaultdict(Counter)
    for f in frames:
        for a in prev_frames[f]:
            seen_prev[a["local_track_id"]] += 1
        for b in next_frames[f]:
            seen_next[b["local_track_id"]] += 1
        for a in prev_frames[f]:
            for b in next_frames[f]:
                v = _iou(a["bbox"], b["bbox"])
                if v >= iou_thr:
                    key = (a["local_track_id"], b["local_track_id"])
                    hits[key] += 1
                    iou_sum[key] += v
                    sa, sb = _sid(a), _sid(b)
                    if sa and sb:
                        sid_votes[key][(sa, sb)] += 1

    order = sorted(hits, key=lambda k: (-hits[k], -iou_sum[k], k))
    used_prev, used_next = set(), set()
    pairs, sid_pairs = [], {}
    for g, loc in order:
        if g in used_prev or loc in used_next:
            continue
        need = max(min_frames, min_fraction * min(seen_prev[g], seen_next[loc]))
        if hits[(g, loc)] < need:
            continue
        used_prev.add(g)
        used_next.add(loc)
        pairs.append({"global_track_id": g, "next_local_track_id": loc,
                      "frames": hits[(g, loc)],
                      "mean_iou": round(iou_sum[(g, loc)] / hits[(g, loc)], 3)})
        if sid_votes[(g, loc)]:
            (sa, sb), _ = sid_votes[(g, loc)].most_common(1)[0]
            if sb not in sid_pairs and sa not in sid_pairs.values():
                sid_pairs[sb] = sa
    return {
        "overlap_frames_used": len(frames),
        "pairs": pairs,
        "stable_id_pairs": [{"next": k, "global": v} for k, v in sorted(sid_pairs.items())],
        "unmatched_prev_track_ids": sorted(set(seen_prev) - used_prev),
        "unmatched_next_local_track_ids": sorted(set(seen_next) - used_next),
    }


# ----------------------------------------------------------------------- replay layer
def _replay_pipeline_class():
    """
    Built lazily so a merge with no aggregate layer enabled never imports the components.
    Torch-free: the aggregate layers live in src/aggregate_layers.py, so the merge can run
    in a CPU-only container.
    """
    from src.aggregate_layers import AggregateLayersMixin, ComponentFailure
    from src.config_validation import (assert_experimental_outputs_permitted,
                                       resolve_contact_detection_config,
                                       resolve_contact_event_attribution_config,
                                       resolve_contact_event_segmentation_config,
                                       resolve_experimental_full_stack_config,
                                       resolve_match_analytics_config,
                                       resolve_pipeline_mode,
                                       resolve_player_performance_analytics_config,
                                       resolve_player_racket_attribution_config,
                                       resolve_rally_segmentation_config,
                                       resolve_shot_classification_config,
                                       resolve_shot_feature_extraction_config)

    class _NoWatch:
        """The aggregate helpers time themselves; a merge reports no stage timing."""

        def add(self, *_a, **_k):
            pass

    class ReplayPipeline(AggregateLayersMixin):
        """
        The aggregate layers of UnifiedPerceptionPipeline, with no model loaded.

        Inherits _rally_for / _analytics_for / _match_for / _ns / _experimental_ns /
        _upstream_enablement / _analytics_records / _match_record UNCHANGED, so the
        replayed output is produced by the same code as a whole-video run. Only the
        construction and the end-of-video ordering below mirror run(); keep them in step.
        """

        def __init__(self, cfg: dict, model_meta: dict):
            self.cfg = cfg
            self.isolate = bool(cfg["runtime"].get("isolate_component_failures", True))
            self.failures = ComponentFailure()
            self.watch = _NoWatch()
            self._model_meta = model_meta
            self.contact_cfg = resolve_contact_detection_config(cfg)
            self.segmentation_cfg = resolve_contact_event_segmentation_config(cfg)
            self.attribution_cfg = resolve_player_racket_attribution_config(cfg)
            self.event_attribution_cfg = resolve_contact_event_attribution_config(cfg)
            self.shot_feature_cfg = resolve_shot_feature_extraction_config(cfg)
            self.shot_classification_cfg = resolve_shot_classification_config(cfg)
            self.rally_cfg = resolve_rally_segmentation_config(cfg)
            self.analytics_cfg = resolve_player_performance_analytics_config(cfg)
            self.match_cfg = resolve_match_analytics_config(cfg)
            self.pipeline_mode = resolve_pipeline_mode(cfg)
            self.efs_cfg = resolve_experimental_full_stack_config(cfg)
            assert_experimental_outputs_permitted(cfg)
            self.experimental = (self.pipeline_mode == "experimental_full_stack"
                                 and bool(self.efs_cfg.get("enabled")))
            self.rally = self.analytics = self.match = None

        def enabled(self) -> bool:
            return bool(self.rally_cfg["enabled"] or self.analytics_cfg["enabled"]
                        or self.match_cfg["enabled"])

        def begin(self, video_id: str, fps: float, video_path: Optional[str]):
            # mirrors UnifiedPerceptionPipeline.run()
            if self.rally_cfg["enabled"]:
                from src.components.rally_segmentation import RallySegmenter
                self.rally = RallySegmenter(self.rally_cfg, video_id=video_id, fps=fps)
            if self.analytics_cfg["enabled"]:
                from src.components.player_performance import PlayerPerformanceAnalytics
                self.analytics = PlayerPerformanceAnalytics(
                    self.analytics_cfg, video_id=video_id, fps=fps)
            if self.match_cfg["enabled"]:
                from src.components.match_analytics import MatchAnalytics
                self.match = MatchAnalytics(
                    self.match_cfg, video_id=video_id, fps=fps,
                    resolved_config=dict(self.match_cfg),
                    model_metadata=self._model_meta, video_path=video_path)

        def observe(self, rec: dict) -> dict:
            # mirrors the tail of UnifiedPerceptionPipeline._process_one: same order,
            # same namespace choice, each layer reading what the previous one wrote
            for ns in (rec.get("system") or {}, rec.get("experimental_analytics") or {}):
                for name in REPLAYED_LAYERS:
                    ns.pop(name, None)
            if self.rally is not None:
                node = self._rally_for(rec)
                if self.experimental:
                    self._experimental_ns(rec)["rally"] = node
                else:
                    rec["system"]["rally"] = node
            if self.analytics is not None:
                node = self._analytics_for(rec)
                if self.experimental:
                    self._experimental_ns(rec)["player_performance_analytics"] = node
                else:
                    rec["system"]["player_performance_analytics"] = node
            if self.match is not None:
                node = self._match_for(rec)
                if self.experimental:
                    self._experimental_ns(rec)["match_analytics"] = node
                else:
                    rec["system"]["match_analytics"] = node
            return rec

        def finalize(self) -> dict:
            # mirrors the end of UnifiedPerceptionPipeline.run(): rally flushed first,
            # player analytics before the match record that aggregates them
            meta = {}
            if self.rally is not None:
                self.rally.flush()
                meta["rally_segmentation"] = self.rally.stats()
            if self.analytics is not None:
                meta["player_performance_analytics"] = self.analytics.stats()
                meta["player_performance_analytics"]["records"] = self._analytics_records()
            if self.match is not None:
                ppa = None
                if self.analytics is not None:
                    ppa = [r for r in meta["player_performance_analytics"]["records"]
                           if isinstance(r, dict) and "movement" in r]
                meta["match_analytics"] = self.match.stats()
                meta["match_analytics"]["record"] = self._match_record(ppa)
            meta["replay_component_failures"] = self.failures.to_dict()
            return meta

    return ReplayPipeline


def load_config(path: str) -> dict:
    import yaml
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


# ------------------------------------------------------------------------------ merge
def merge(plan: dict, out_jsonl: str, out_summary: Optional[str] = None,
          cfg: Optional[dict] = None, iou_thr: float = DEFAULT_MATCH_IOU,
          match_window_sec: float = DEFAULT_MATCH_WINDOW_SEC,
          validate: bool = True) -> dict:
    """
    Stream every chunk's owned frames into one JSONL, in source frame order.

    `cfg` is the pipeline config the chunks ran with; needed only when an aggregate layer
    was enabled, and then taken from the chunk summaries' `config_file` if not given.
    """
    video_id = plan["video_id"]
    mode = plan["mode"]
    chunks = plan["chunks"]
    summaries, jsonls = [], []
    for c in chunks:
        j, s = chunk_files(c["dir"])
        with open(s, encoding="utf-8") as f:
            summaries.append(json.load(f))
        jsonls.append(j)

    fps = float(summaries[0]["fps"])
    for c, s in zip(chunks, summaries):
        if abs(float(s["fps"]) - fps) > 1e-3:
            raise MergeError(f"chunk {c['index']} reports {s['fps']} fps but chunk 0 "
                             f"reports {fps}: they are not the same source")
        if s.get("stride", 1) != summaries[0].get("stride", 1):
            raise MergeError(f"chunk {c['index']} ran with a different stride")
        if mode == "split":
            hashed = [k for k in FRAME_HASHED_SUMMARY_KEYS if k in s]
            if hashed:
                raise MergeError(
                    f"chunk {c['index']} ran {hashed}, whose ids are hashed from the cut "
                    f"file's LOCAL frame index and cannot be repaired. Re-run those chunks "
                    f"in seek mode (one source file, --start/--seconds).")

    # ---- aggregate replay set-up
    replay = None
    needs_replay = any(k in s for s in summaries for k in REPLAYED_SUMMARY_KEYS.values())
    if needs_replay:
        if cfg is None:
            path = plan.get("config") or summaries[0].get("config_file")
            if not path or not os.path.exists(path):
                raise MergeError("aggregate layers were enabled in the chunks but no "
                                 "pipeline config was given and the chunk summary's "
                                 "config_file is not readable - pass --config")
            cfg = load_config(path)
        replay = _replay_pipeline_class()(cfg, summaries[0].get("models") or {})
        if not replay.enabled():
            raise MergeError("chunks published aggregate layers that the given config "
                             "does not enable - pass the config the chunks ran with")
        replay.begin(video_id, fps / int(summaries[0].get("stride", 1)),
                     plan.get("video_path"))

    space = IdSpace(video_id)
    window = max(1, int(round(match_window_sec * fps)))
    boundaries, per_chunk = [], []
    prev_tail: "OrderedDict[int, List[dict]]" = OrderedDict()  # last owned frames, remapped
    prev_last_shot: Optional[int] = None
    last_frame = -1
    n_out = 0
    diag_totals: Counter = Counter()

    os.makedirs(os.path.dirname(os.path.abspath(out_jsonl)), exist_ok=True)
    with open(out_jsonl, "w", encoding="utf-8") as out:
        for c, s, path in zip(chunks, summaries, jsonls):
            own_start = int(round(c["own_start_sec"] * fps))
            own_end = (None if c["own_end_sec"] is None
                       else int(round(c["own_end_sec"] * fps)))
            frame_offset = int(round(c["file_offset_sec"] * fps))
            remap = ChunkRemap(space, s.get("video_id", video_id), frame_offset, fps,
                               is_first=(c["index"] == 0))
            lead: Dict[int, List[dict]] = {}
            lead_shot: Dict[int, int] = {}
            stitched = c["index"] == 0
            first_owned = last_owned = None
            owned = dropped_lead = dropped_tail = 0
            tail_keep = int(round(30 * fps))     # bound on what a boundary can need

            for rec in read_jsonl(path):
                g = int(rec["frame_index"]) + frame_offset
                if g < own_start:
                    # lead-in: not published; kept only to stitch the boundary
                    lead[g] = rec.get("players") or []
                    lead_shot[g] = (rec.get("shot") or {}).get("shot_id", 0)
                    dropped_lead += 1
                    continue
                if own_end is not None and g >= own_end:
                    dropped_tail += 1
                    continue

                if not stitched:
                    # first owned frame: join this chunk to the previous one
                    lo = own_start - window
                    rep = stitch_boundary(prev_tail, lead,
                                          set(range(lo, own_start)), iou_thr)
                    for p in rep["pairs"]:
                        remap.tracks[p["next_local_track_id"]] = p["global_track_id"]
                        space.reserve_track(p["global_track_id"])
                    for p in rep["stable_id_pairs"]:
                        remap.players[p["next"]] = p["global"]
                    is_cut = bool((rec.get("shot") or {}).get("is_boundary"))
                    remap.anchor_shots((rec.get("shot") or {}).get("shot_id", 0),
                                       (prev_last_shot or 0) + (1 if is_cut else 0))
                    rep.update({"boundary_sec": c["own_start_sec"],
                                "lead_in_frames": len(lead),
                                "match_window_frames": window,
                                "cut_at_boundary": is_cut})
                    if not lead:
                        rep["warning"] = ("chunk has no lead-in frames: no overlap to "
                                          "stitch, every track gets a new id")
                    elif rep["overlap_frames_used"] == 0:
                        rep["warning"] = ("lead-in does not overlap the previous chunk's "
                                          "owned frames: ids not stitched")
                    boundaries.append(rep)
                    stitched = True
                    lead.clear()

                rec = remap.apply(rec, video_id)
                if rec["frame_index"] <= last_frame:
                    raise MergeError(f"chunk {c['index']}: frame {rec['frame_index']} is "
                                     f"not after {last_frame} - chunks overlap or are out "
                                     f"of order")
                last_frame = rec["frame_index"]
                if replay is not None:
                    rec = replay.observe(rec)
                if validate:
                    S.validate(rec)
                for k, v in (rec.get("diagnostics") or {}).items():
                    diag_totals[f"{k}={v}"] += 1
                out.write(json.dumps(rec, separators=(",", ":")) + "\n")
                n_out += 1
                owned += 1
                if first_owned is None:
                    first_owned = g
                last_owned = g
                prev_last_shot = rec["shot"]["shot_id"]
                prev_tail[g] = rec.get("players") or []
                if len(prev_tail) > tail_keep:
                    prev_tail.popitem(last=False)

            if not owned:
                raise MergeError(f"chunk {c['index']} produced no frames inside its owned "
                                 f"window - it failed or ran on the wrong range")
            per_chunk.append({
                "index": c["index"], "dir": c["dir"],
                "own_start_sec": c["own_start_sec"], "own_end_sec": c["own_end_sec"],
                "first_owned_frame": first_owned, "last_owned_frame": last_owned,
                "records_published": owned, "lead_in_records_dropped": dropped_lead,
                "trailing_records_dropped": dropped_tail,
                "wall_seconds": s.get("wall_seconds"),
                "fps_end_to_end": s.get("fps_end_to_end"),
                "peak_vram_mb": s.get("peak_vram_mb"),
                "component_failures": s.get("component_failures"),
                "tracking": s.get("tracking"),
            })

    # Coverage: a chunk that starts late or ends early leaves a hole no merge can fill.
    gaps = []
    step = int(summaries[0].get("stride", 1))
    for a, b in zip(per_chunk, per_chunk[1:]):
        if b["first_owned_frame"] - a["last_owned_frame"] > step:
            gaps.append({"after_chunk": a["index"], "from_frame": a["last_owned_frame"],
                         "to_frame": b["first_owned_frame"]})

    failures = Counter()
    for s in summaries:
        for k, v in ((s.get("component_failures") or {}).get("failure_counts") or {}).items():
            failures[k] += int(v)

    walls = [s.get("wall_seconds") or 0.0 for s in summaries]
    meta = {
        "video_id": video_id,
        "video": plan.get("video_path"),
        "schema_version": S.SCHEMA_VERSION,
        "merge": {
            "mode": mode, "chunks": len(chunks), "fps": fps,
            "lead_in_seconds": plan.get("lead_in_seconds"),
            "match_iou": iou_thr, "match_window_sec": match_window_sec,
            "boundaries": boundaries,
            "coverage_gaps": gaps,
            "replayed_layers": ([REPLAYED_SUMMARY_KEYS[k] for k in REPLAYED_LAYERS
                                 if any(REPLAYED_SUMMARY_KEYS[k] in s for s in summaries)]
                                if replay else []),
        },
        "records_written": n_out,
        "first_frame": per_chunk[0]["first_owned_frame"],
        "last_frame": per_chunk[-1]["last_owned_frame"],
        # wall clock of the PARALLEL run is the slowest chunk; GPU time is the sum
        "wall_seconds_slowest_chunk": round(max(walls), 3),
        "gpu_seconds_total": round(sum(walls), 3),
        "diagnostics_totals": dict(diag_totals),
        "component_failures": {"failure_counts": dict(failures)},
        "models": summaries[0].get("models"),
        "chunks": per_chunk,
        "jsonl": os.path.abspath(out_jsonl),
    }
    if replay is not None:
        meta.update(replay.finalize())
    if out_summary:
        with open(out_summary, "w", encoding="utf-8") as f:
            json.dump(meta, f, indent=1, default=str)
    return meta
