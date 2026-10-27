"""
Final ground truth: build, order, serialise, hash, write once (brief sections 17-21).

Construction, per tracker segment, per observation frame:
    A's raw label == B's raw label  -> that label; UNSURE if either reviewer was unsure (AGREED)
    otherwise                        -> the latest adjudication of the disagreement region that
                                        covers the frame (ADJUDICATED); none -> refused
Consecutive frames with the same outcome form one final identity segment; segments partition
the tracker segment (frames between two observations belong to the earlier segment, which has
no effect on evaluation: there is no tracker box there).

Names: final PLAYER_n are renumbered by FIRST APPEARANCE in the video (frame_start, then
track_segment_id), so the ground truth does not depend on which reviewer was "A". Every record
keeps both reviewers' raw labels and submission ids, and the adjudication id, in `provenance`.

Hash: ground_truth_hash = sha256 of the canonical JSON of the ground-truth document, which
contains no timestamp. `identity_ground_truth.json` IS that canonical text, so
`sha256sum identity_ground_truth.json` prints the ground-truth hash.
"""
from __future__ import annotations

import io
import json
import os
import shutil
from typing import Any, Dict, List, Optional, Sequence, Tuple

from src.identity_gt import agreement as AG
from src.identity_gt import schema as S

LABEL_NUMBERING = ("PLAYER_n renumbered by first appearance in the video (frame_start, then "
                   "track_segment_id); reviewer names are kept in provenance")


def build_ground_truth(session: Dict[str, Any], video: Dict[str, Any],
                       a_latest: Dict[str, List[Dict[str, Any]]],
                       b_latest: Dict[str, List[Dict[str, Any]]],
                       disagreements: Sequence[Dict[str, Any]],
                       adjudications: Dict[str, Dict[str, Any]],
                       ground_truth_version: str,
                       a_assignment_id: str, b_assignment_id: str
                       ) -> Tuple[Dict[str, Any], List[str]]:
    """(document, unresolved disagreement ids). The document is only valid when the list is
    empty; the caller refuses to freeze otherwise."""
    regions: Dict[str, List[Dict[str, Any]]] = {}
    for d in disagreements:
        regions.setdefault(d["item_id"], []).append(d)
    unresolved: List[str] = []
    per_item: List[Tuple[Dict[str, Any], List[Dict[str, Any]]]] = []
    for it in video["items"]:
        iid = it["item_id"]
        if iid not in a_latest or iid not in b_latest:
            raise S.Conflict(f"{iid} was not answered by both reviewers")
        fa, fb = AG.lookup(a_latest[iid]), AG.lookup(b_latest[iid])
        runs: List[Dict[str, Any]] = []
        for f in AG.observation_frames(it):
            la, ua, ra = fa(f)
            lb, ub, rb = fb(f)
            if la == lb:
                key = (la, S.UNSURE if S.UNSURE in (ua, ub) else S.CONFIDENT, S.AGREED, None)
            else:
                d = next((d for d in regions.get(iid, [])
                          if d["frame_start"] <= f <= d["frame_end"]
                          and d["reviewer_a"]["label"] == la
                          and d["reviewer_b"]["label"] == lb), None)
                if d is None:
                    raise S.IntegrityError(f"{iid} frame {f}: reviewers differ but no "
                                           f"disagreement covers it")
                adj = adjudications.get(d["disagreement_id"])
                if adj is None:
                    if d["disagreement_id"] not in unresolved:
                        unresolved.append(d["disagreement_id"])
                    key = (None, None, S.ADJUDICATED, d["disagreement_id"])
                else:
                    key = (adj["final_identity"], adj["final_uncertainty"], S.ADJUDICATED,
                           adj["adjudication_id"])
            if runs and runs[-1]["key"] == key:
                run = runs[-1]
            else:
                run = {"key": key, "first": f, "a_ids": set(), "b_ids": set(),
                       "a_label": la, "b_label": lb}
                runs.append(run)
            run["a_ids"].add(ra["submission_id"])
            run["b_ids"].add(rb["submission_id"])
        segs = []
        for k, run in enumerate(runs):
            start = it["frame_start"] if k == 0 else run["first"]
            end = runs[k + 1]["first"] - 1 if k + 1 < len(runs) else it["frame_end"]
            label, unc, basis, ref = run["key"]
            segs.append({"frame_start": start, "frame_end": end, "label": label,
                         "uncertainty": unc, "basis": basis,
                         "adjudication_reference": ref if basis == S.ADJUDICATED else None,
                         "a_ids": sorted(run["a_ids"]), "b_ids": sorted(run["b_ids"]),
                         "a_label": run["a_label"], "b_label": run["b_label"]})
        per_item.append((it, segs))
    if unresolved:
        return {}, unresolved

    # first-appearance numbering, over the whole video
    order = sorted(((s["frame_start"], it["track_segment_id"], s) for it, segs in per_item
                    for s in segs), key=lambda x: (x[0], x[1]))
    renum: Dict[str, str] = {}
    for _, _, s in order:
        if S.is_player(s["label"]) and s["label"] not in renum:
            renum[s["label"]] = f"{S.PLAYER_PREFIX}{len(renum) + 1}"

    records = []
    for it, segs in per_item:
        for k, s in enumerate(segs):
            label = renum.get(s["label"], s["label"])
            left = segs[k - 1]["label"] if k > 0 else s["label"]
            right = segs[k + 1]["label"] if k + 1 < len(segs) else s["label"]
            records.append({
                "ground_truth_version": ground_truth_version,
                "benchmark_version": session["benchmark_version"],
                "dataset_version": session["dataset_version"],
                "session_id": session["session_id"], "video_id": video["video_id"],
                "video_sha256": session["video_sha256"], "track_id": it["track_id"],
                "track_segment_id": it["track_segment_id"],
                "identity_segment_id": f"{it['track_segment_id']}#I{k:02d}",
                "frame_start": s["frame_start"], "frame_end": s["frame_end"],
                "semantic_identity": label, "uncertainty": s["uncertainty"],
                "off_court": label == S.OFF_COURT,
                "transition_boundary": left != s["label"] or right != s["label"],
                "provenance": {
                    "basis": s["basis"],
                    "label_before_renumbering": s["label"],
                    "reviewer_a": {"assignment_id": a_assignment_id, "label": s["a_label"],
                                   "submission_ids": s["a_ids"]},
                    "reviewer_b": {"assignment_id": b_assignment_id, "label": s["b_label"],
                                   "submission_ids": s["b_ids"]}},
                "adjudication_reference": s["adjudication_reference"]})
    records.sort(key=sort_key)
    doc = {
        "schema": S.SCHEMA_VERSION,
        "ground_truth_version": ground_truth_version,
        "benchmark_version": session["benchmark_version"],
        "dataset_version": session["dataset_version"],
        "session_id": session["session_id"], "video_id": video["video_id"],
        "video_sha256": session["video_sha256"],
        "manifest_sha256": session["manifest_sha256"],
        "ordering": list(S.GT_ORDERING),
        "label_numbering": LABEL_NUMBERING,
        "record_count": len(records),
        "records": records,
    }
    return doc, []


def sort_key(r: Dict[str, Any]) -> tuple:
    return tuple(r[k] for k in S.GT_ORDERING)


def is_ordered(records: Sequence[Dict[str, Any]]) -> bool:
    keys = [sort_key(r) for r in records]
    return keys == sorted(keys)


def ground_truth_hash(doc: Dict[str, Any]) -> str:
    return S.sha256_obj(doc)


# -------------------------------------------------------------------------------- files
GT_JSON = "identity_ground_truth.json"
GT_JSONL = "identity_ground_truth.jsonl"
METADATA = "metadata.json"
SUMS = "SHA256SUMS"


def write_final(final_root: str, doc: Dict[str, Any], metadata: Dict[str, Any]
                ) -> Dict[str, Any]:
    """Write final/<ground_truth_version>/ once, atomically. Never overwrites a version."""
    version = doc["ground_truth_version"]
    target = os.path.join(final_root, version)
    if os.path.exists(target):
        raise S.Conflict(f"ground truth version {version} already exists at {target}; a "
                         f"change needs a new version")
    tmp = os.path.join(final_root, f".{version}.partial")
    if os.path.exists(tmp):
        shutil.rmtree(tmp)
    os.makedirs(tmp)
    text = S.canonical_json(doc)
    with io.open(os.path.join(tmp, GT_JSON), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    with io.open(os.path.join(tmp, GT_JSONL), "w", encoding="utf-8", newline="\n") as fh:
        for r in doc["records"]:
            fh.write(S.canonical_json(r) + "\n")
    meta = dict(metadata, ground_truth_hash=ground_truth_hash(doc),
                gt_json_is_canonical_document=True)
    with io.open(os.path.join(tmp, METADATA), "w", encoding="utf-8", newline="\n") as fh:
        json.dump(meta, fh, indent=1, sort_keys=True, ensure_ascii=False)
    sums = {name: S.sha256_file(os.path.join(tmp, name)) for name in (GT_JSON, GT_JSONL,
                                                                       METADATA)}
    with io.open(os.path.join(tmp, SUMS), "w", encoding="utf-8", newline="\n") as fh:
        for name in (GT_JSON, GT_JSONL, METADATA):
            fh.write(f"{sums[name]}  {name}\n")
    os.replace(tmp, target)
    return {"directory": target, "files": sums, "ground_truth_hash": meta["ground_truth_hash"]}


def verify_files(directory: str, expected_hash: str) -> List[str]:
    """Every way the written ground truth differs from what was frozen. Empty means intact."""
    problems = []
    sums_path = os.path.join(directory, SUMS)
    if not os.path.exists(sums_path):
        return [f"{SUMS} missing in {directory}"]
    with io.open(sums_path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            want, name = line.split("  ", 1)
            p = os.path.join(directory, name)
            if not os.path.exists(p):
                problems.append(f"{name} missing")
            elif S.sha256_file(p) != want:
                problems.append(f"{name} does not match {SUMS}")
    gt = os.path.join(directory, GT_JSON)
    if os.path.exists(gt) and S.sha256_file(gt) != expected_hash:
        problems.append(f"{GT_JSON} does not hash to the frozen ground_truth_hash")
    if os.path.exists(gt):
        with io.open(gt, encoding="utf-8") as fh:
            doc = json.load(fh)
        if not is_ordered(doc.get("records") or []):
            problems.append("records are not in the documented order")
    return problems
