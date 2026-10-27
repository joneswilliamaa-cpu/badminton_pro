"""
Reference-assisted annotation: the datasets ALREADY ON DISK, read as REFERENCES a person can
compare with. A reference is never a label for the current video until a person has looked at
the frames and decided; it never grants video access, and it is never training data.

A REFERENCE EVENT (`four_player_reference_event/1`)
    source_dataset        S2_DOUBLES / BFMD_DOUBLES / FINEBADMINTON_20K / SYNTHETIC_DEMO_REFERENCE
    source_record_id      pseudonymous and stable (never a match, file or player name)
    format                DOUBLES or SINGLES, as the source declares it
    frame                 the source's own frame index; `frame_semantics` says what it means
    hitter_slot           the source's own player slot A-D, or None. Never inferred - not from a
                          position, a court half or a tracker
    court_half            FineBadminton-20K's top / bottom: a half of the court, never a person
    stroke_source_label   the source's own label, verbatim, or None
    binding               how the reference is bound to video BYTES:
        CONTENT_HASH_INDEX      the project's content-hash index (scripts/
                                build_registered_video_hashes.py) holds the sha256 of the video
                                file the source shipped, joined by the file stem's key ref
        SYNTHETIC_DEMO_BINDING  the synthetic demo's own example references (practice only)
        None                    no video is bound: S² ships no video; no project record binds
                                FineBadminton-20K files to bytes

A SUGGESTION exists for the current video only when every condition holds:
    TRACEABLE   dataset, record id, a known binding method and its evidence are all present
    SAME BYTES  the binding's sha256 equals the current video's sha256
    IN RANGE    the frame is an integer inside the current video's frame range
    DOUBLES     singles data never feeds four-player suggestions
Anything else is listed as UNALIGNED with its reason, and nothing from it is offered for this
video: no timestamp, no hitter, no stroke.

STROKE CANDIDATE: the source label verbatim, plus a candidate from the DRAFT taxonomy only when
the names are equal after normalising case and separators (EXACT_NAME_AFTER_NORMALISATION).
Anything else has no candidate and the person chooses. The draft taxonomy is not approved.
One context rule, from the source's own records: a source `serve` label gives a `serve`
candidate only on the FIRST hit of an annotated rally. In BFMD's labelled match, 88 of its 102
annotated rallies carry `serve` on both the first AND the second hit, so the label also covers
the return of serve there; elsewhere it gives no candidate (SERVE_LABEL_NOT_ON_A_RALLY_FIRST_HIT).

BYTE BINDING EVIDENCE (BFMD): the content-hash index entry for the file stem AND the export's
own `data.video`, which must name that file (`<stem>.mp4`). Either missing: not bound.

Reads label files and project records only. It decodes no video and reads no video bytes: the
current video's sha256 comes from the rights gate, the reference videos' from the hash index.
"""
from __future__ import annotations

import collections
import glob
import hashlib
import json
import os
import re
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

SCHEMA = "four_player_reference_event/1"
S2, BFMD, FB, DEMO = "S2_DOUBLES", "BFMD_DOUBLES", "FINEBADMINTON_20K", "SYNTHETIC_DEMO_REFERENCE"
DOUBLES, SINGLES = "DOUBLES", "SINGLES"
HASH_INDEX, DEMO_BINDING = "CONTENT_HASH_INDEX", "SYNTHETIC_DEMO_BINDING"
BINDINGS = (HASH_INDEX, DEMO_BINDING)
ALIGNED = "ALIGNED"
NOT_TRACEABLE = "NOT_TRACEABLE"
NO_VIDEO = "NO_VIDEO_IN_SOURCE"
NOT_BOUND = "NO_PROJECT_RECORD_BINDS_THE_VIDEO_BYTES"
OTHER_VIDEO = "BOUND_TO_OTHER_VIDEO_BYTES"
OUT_OF_RANGE = "FRAME_NOT_IN_THIS_VIDEO"
SINGLES_EXCLUDED = "SINGLES_DATA_NOT_FOR_FOUR_PLAYER_SUGGESTIONS"
EXACT = "EXACT_NAME_AFTER_NORMALISATION"
NO_CANDIDATE = "NO_DRAFT_LABEL_WITH_THIS_NAME"
NO_LABEL = "NO_SOURCE_LABEL"
SERVE_CONTEXT = "SERVE_LABEL_NOT_ON_A_RALLY_FIRST_HIT"
OUTSIDE_RALLY = "OUTSIDE_ANY_RALLY"
SLOTS = ("A", "B", "C", "D")
_SHA = re.compile(r"^[0-9a-f]{64}$")
COMMON_NOTES = ("a source label, never verified by this project",
                "not training data: the source's own restrictions apply")


def event(*, source_dataset: str, source_record_id: str, format: str, frame: Any,
          frame_semantics: str, binding: Optional[Dict[str, Any]], hitter_slot: Optional[str] = None,
          stroke_source_label: Optional[str] = None, court_half: Optional[str] = None,
          stroke_link: Optional[str] = None, match_ref: Optional[str] = None,
          rally_position: Any = None, restrictions: Sequence[str] = (),
          notes: Sequence[str] = ()) -> Dict[str, Any]:
    """One reference event. A hitter slot that is not A-D, or any slot on singles data, is
    dropped rather than kept: it is never a four-player identity. `rally_position`: the hit's
    place in its annotated rally (0 = first), OUTSIDE_ANY_RALLY, or None when the source records
    no rally structure."""
    slot = hitter_slot if (format == DOUBLES and hitter_slot in SLOTS) else None
    return {"schema": SCHEMA, "source_dataset": source_dataset,
            "source_record_id": source_record_id, "match_ref": match_ref, "format": format,
            "frame": frame, "frame_semantics": frame_semantics, "rally_position": rally_position,
            "hitter_slot": slot,
            "court_half": court_half, "stroke_source_label": stroke_source_label or None,
            "stroke_link": stroke_link, "binding": binding, "restrictions": list(restrictions),
            "notes": list(COMMON_NOTES) + list(notes)}


def _norm(label: Any) -> str:
    return re.sub(r"[\s\-_]+", "_", str(label or "").strip().casefold())


def stroke_candidate(source_label: Optional[str], draft_labels: Iterable[str],
                     rally_position: Any = None) -> Tuple[Optional[str], str]:
    if not source_label:
        return None, NO_LABEL
    n = _norm(source_label)
    for lab in draft_labels:
        if _norm(lab) == n:
            if lab == "serve" and rally_position not in (None, 0):
                return None, SERVE_CONTEXT          # the source's `serve` here is not a serve
            return lab, EXACT
    return None, NO_CANDIDATE


def traceable(ev: Dict[str, Any]) -> bool:
    b = ev.get("binding")
    return bool(ev.get("source_dataset") and ev.get("source_record_id")) and (
        b is None or (isinstance(b, dict) and b.get("method") in BINDINGS and
                      bool(b.get("evidence"))))


def alignment(ev: Dict[str, Any], video_sha256: str, frame_count: int) -> Tuple[str, str]:
    """(ALIGNED, method) or (UNALIGNED reason, detail) for one reference and the current video."""
    if not traceable(ev):
        return NOT_TRACEABLE, "missing dataset, record id, binding method or binding evidence"
    if ev.get("format") != DOUBLES:
        return SINGLES_EXCLUDED, "format %s" % ev.get("format")
    b = ev.get("binding")
    if b is None:
        return (NO_VIDEO, "the source ships no video") if ev["source_dataset"] == S2 else \
            (NOT_BOUND, "no project record binds the source's video files to bytes")
    sha = str(b.get("video_sha256") or "").lower()
    if not _SHA.match(sha) or sha != str(video_sha256 or "").lower():
        return OTHER_VIDEO, "bound to bytes %s" % (sha[:12] or "?")
    f = ev.get("frame")
    if not isinstance(f, int) or isinstance(f, bool) or not 0 <= f < int(frame_count):
        return OUT_OF_RANGE, "frame %r, this video has %d frames" % (f, frame_count)
    return ALIGNED, b["method"]


# ------------------------------------------------------------------ the sources on disk
def s2_events(path: Optional[str] = None) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """S² Doubles through the project's adapter (inspection use only). No video: never aligned."""
    from src.stroke_doubles import s2_dataset as S2M
    S2M.require_use("inspect")
    path = path or S2M.default_path()
    if not os.path.isdir(path):
        return [], {"dataset": S2, "status": "ABSENT"}
    v = S2M.verify_source(path)
    if not v["ok"]:
        return [], {"dataset": S2, "status": "UNVERIFIED", "problems": v["problems"]}
    out = []
    for e in S2M.to_events(S2M.load(path)):
        out.append(event(
            source_dataset=S2, match_ref=e["match_ref"], format=DOUBLES,
            source_record_id="s2:%s:set%s:r%s:b%s" % (e["match_ref"], e["set"], e["rally_index"],
                                                     e["ball_round"]),
            frame=e["frame_index"], frame_semantics=str(e["frame_semantics"]), binding=None,
            rally_position=(e["ball_round"] - 1) if isinstance(e.get("ball_round"), int) else None,
            hitter_slot=e["dataset_player"], stroke_source_label=e["stroke_source_label"],
            restrictions=["uses allowed: %s" % ", ".join(S2M.ALLOWED_USES),
                          "uses blocked: %s" % ", ".join(S2M.BLOCKED_USES)],
            notes=["hitter slot is S²'s own A-D for its own match", "gloss (descriptive only): %s"
                   % e["stroke_gloss"]]))
    return out, {"dataset": S2, "status": "LOADED", "commit": v["commit"]}


def _hash_index(path: str) -> Dict[str, List[str]]:
    """video_key_ref -> sha256 of BFMD doubles videos, from the project's content-hash index."""
    try:
        with open(path, encoding="utf-8") as fh:
            vids = json.load(fh).get("videos") or {}
    except (OSError, ValueError):
        return {}
    out = collections.defaultdict(list)
    for sha, rec in vids.items():
        if BFMD in (rec.get("sources") or []):
            for k in rec.get("video_key_refs") or []:
                out[k].append(sha)
    return out


def bfmd_events(base: Optional[str] = None, hash_index: Optional[str] = None
                ) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """BFMD doubles hits. No hitter exists in the source. A stroke label is attached only where
    exactly one `shotType` result starts on exactly one hit's frame (one match has them)."""
    from src.stroke_doubles import doubles_datasets as DD
    from src.stroke_temporal import data_readiness as DR
    base = base or DD.BFMD_DIR
    files = sorted(glob.glob(os.path.join(base, "annotations", "hits_doubles", "*.json")))
    if not files:
        return [], {"dataset": BFMD, "status": "ABSENT"}
    index_path = hash_index or DR.PATHS["hash_index"]
    by_key = _hash_index(index_path)
    out, unbound, names_other = [], 0, 0
    for f in files:
        stem = os.path.splitext(os.path.basename(f))[0]
        ref = DD._ref("bfmd_d", stem)
        key_ref = hashlib.sha256(stem.encode("utf-8")).hexdigest()[:12]
        with open(f, encoding="utf-8") as fh:
            d = json.load(fh)
        task = d[0] if isinstance(d, list) else d
        # the export must itself name the file whose bytes the index holds
        named = os.path.basename(str((task.get("data") or {}).get("video") or "")) == \
            stem + ".mp4"
        names_other += not named
        shas = by_key.get(key_ref) or []
        binding = {"method": HASH_INDEX, "video_sha256": shas[0], "video_key_ref": key_ref,
                   "evidence": "%s (video_key_ref %s); the export names the same file" % (
                       os.path.basename(index_path), key_ref)} \
            if len(shas) == 1 and named else None
        unbound += binding is None
        results = ((task.get("annotations") or [{}])[0].get("result")) or []
        hits, rallies, strokes = [], [], collections.defaultdict(list)
        for r in results:
            v = r.get("value") or {}
            rg = (v.get("ranges") or [{}])[0]
            labs = v.get("timelinelabels") or []
            if "hit" in labs:
                hits.append((r.get("id"), rg.get("start")))
            elif "Rally" in labs:
                rallies.append((rg.get("start"), rg.get("end")))
            elif r.get("from_name") == "shotType":
                strokes[rg.get("start")].append((v.get("choices") or [None])[0])
        per_frame = collections.Counter(fr for _, fr in hits)
        position = {}
        for s, e in rallies:
            if isinstance(s, int) and isinstance(e, int):
                inside = sorted(fr for _, fr in hits if isinstance(fr, int) and s <= fr <= e)
                position.update({fr: i for i, fr in enumerate(inside)})
        for rid, fr in hits:
            ch = strokes.get(fr) or []
            unique = per_frame[fr] == 1 and len(ch) == 1
            label = ch[0] if unique else None
            out.append(event(
                source_dataset=BFMD, match_ref=ref, format=DOUBLES,
                source_record_id="%s:hit:%s" % (ref, rid), frame=fr,
                frame_semantics="Label Studio timeline start, as the project's BFMD adapter "
                                "reads it; numbering base (0 or 1) and exact frame not checked "
                                "against decoded frames",
                binding=binding, hitter_slot=None, stroke_source_label=label,
                rally_position=position.get(fr, OUTSIDE_RALLY) if rallies else None,
                stroke_link="SAME_START_FRAME_AS_EXACTLY_ONE_HIT" if label else
                ("AMBIGUOUS_FRAME" if ch and not unique else None),
                restrictions=["research-only source (LICENSE_BLOCKED for production)"],
                notes=["BFMD records no hitter"]))
    return out, {"dataset": BFMD, "status": "LOADED", "matches": len(files),
                 "matches_without_a_byte_binding": unbound,
                 "exports_naming_another_file": names_other}


def fb_events(base: Optional[str] = None) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """FineBadminton-20K: SINGLES. Its `hitter` is a court half and is kept only as such."""
    from src.stroke_doubles import doubles_datasets as DD
    base = base or DD.FB_DIR
    files = sorted(glob.glob(os.path.join(base, "annotations", "*.json")))
    if not files:
        return [], {"dataset": FB, "status": "ABSENT"}
    out = []
    for f in files:
        vid = re.sub(r"_updated$", "", os.path.splitext(os.path.basename(f))[0])
        ref = DD._ref("fb", vid)
        with open(f, encoding="utf-8") as fh:
            rallies = json.load(fh)
        for ri, r in enumerate(rallies):
            for hi, h in enumerate(r.get("hitting") or []):
                fal = h.get("Foundational Actions Level") or {}
                out.append(event(
                    source_dataset=FB, match_ref=ref, format=SINGLES,
                    source_record_id="%s:r%d:h%d" % (ref, ri, hi), frame=h.get("start_frame"),
                    frame_semantics="hit start frame (FineBadminton-20K)", binding=None,
                    court_half=fal.get("hitter"), stroke_source_label=fal.get("hit type"),
                    restrictions=["singles; kept separate from four-player work"],
                    notes=["court half (top / bottom) is not a player identity"]))
    return out, {"dataset": FB, "status": "LOADED", "files": len(files)}


# ------------------------------------------------------------------ the index
class ReferenceIndex:
    def __init__(self, events: Sequence[Dict[str, Any]], sources: Sequence[Dict[str, Any]] = ()):
        self.events = list(events)
        self.sources = list(sources)

    @classmethod
    def load(cls, project: bool = True, extra: Sequence[Dict[str, Any]] = (),
             s2_path: Optional[str] = None, bfmd_base: Optional[str] = None,
             hash_index: Optional[str] = None, fb_base: Optional[str] = None
             ) -> "ReferenceIndex":
        events, sources = list(extra), []
        if extra:
            sources.append({"dataset": DEMO, "status": "LOADED", "events": len(extra)})
        if project:
            for fn, kw in ((s2_events, {"path": s2_path}),
                           (bfmd_events, {"base": bfmd_base, "hash_index": hash_index}),
                           (fb_events, {"base": fb_base})):
                try:
                    ev, st = fn(**kw)
                except Exception as exc:                                  # noqa: BLE001
                    ev, st = [], {"dataset": fn.__name__, "status": "ERROR",
                                  "error": type(exc).__name__}
                events += ev
                sources.append({**st, "events": len(ev)})
        return cls(events, sources)

    def suggestions(self, video_sha256: str, frame_count: int, draft_labels: Sequence[str]
                    ) -> List[Dict[str, Any]]:
        """The ALIGNED references for these exact bytes, each with its candidates and how
        they were obtained. Nothing else is ever returned."""
        out = []
        for ev in self.events:
            status, how = alignment(ev, video_sha256, frame_count)
            if status != ALIGNED:
                continue
            cand, method = stroke_candidate(ev["stroke_source_label"], draft_labels,
                                            ev.get("rally_position"))
            out.append({"source_dataset": ev["source_dataset"],
                        "source_record_id": ev["source_record_id"],
                        "alignment": {"status": ALIGNED, "method": how,
                                      "evidence": ev["binding"]["evidence"]},
                        "frame": ev["frame"], "frame_semantics": ev["frame_semantics"],
                        "rally_position": ev.get("rally_position"),
                        "hitter_slot": ev["hitter_slot"],
                        "stroke_source_label": ev["stroke_source_label"],
                        "stroke_candidate": cand, "stroke_mapping": method,
                        "stroke_link": ev.get("stroke_link"),
                        "uncertainty": ev["notes"] + (
                            ["no hitter in the reference"] if not ev["hitter_slot"] else []) + (
                            ["no draft label for this stroke: choose one"] if not cand and
                            ev["stroke_source_label"] else []),
                        "restrictions": ev["restrictions"]})
        return sorted(out, key=lambda s: (s["frame"], s["source_record_id"]))

    def unaligned_summary(self, video_sha256: str, frame_count: int) -> List[Dict[str, Any]]:
        """Per dataset: how many references exist, how many align with these bytes, and why the
        rest do not. Counts only - no reference label is shown against this video."""
        rows: Dict[str, Dict[str, Any]] = {}
        for ev in self.events:
            status, _ = alignment(ev, video_sha256, frame_count)
            r = rows.setdefault(ev.get("source_dataset") or "?", {
                "dataset": ev.get("source_dataset") or "?", "events": 0, "aligned": 0,
                "with_hitter": 0, "with_stroke": 0, "unaligned": collections.Counter()})
            r["events"] += 1
            r["with_hitter"] += bool(ev.get("hitter_slot"))
            r["with_stroke"] += bool(ev.get("stroke_source_label"))
            if status == ALIGNED:
                r["aligned"] += 1
            else:
                r["unaligned"][status] += 1
        return [{**r, "unaligned": dict(r["unaligned"])} for _, r in sorted(rows.items())]

    def get(self, source_record_id: str) -> Optional[Dict[str, Any]]:
        return next((e for e in self.events if e.get("source_record_id") == source_record_id),
                    None)
