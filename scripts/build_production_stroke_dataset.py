"""
Build the production 9-class stroke dataset FROM THE DATA THE PROJECT ALREADY HAS.

WHAT THIS SCRIPT IS
    An inventory-and-manifest builder. It reads every stroke-bearing source in the
    repository, applies the approved mapping registry, measures temporal-window
    constructibility against real video frame counts, and writes a manifest in which
    every row carries the evidence for its own eligibility.

WHAT IT REFUSES TO DO
    * invent a mapping. An unmapped source label produces stroke_label=null, never a guess.
    * convert `serve` into a serve subtype. That is the open review question, not a default.
    * treat a platform licence as rights in the underlying footage.
    * mark a sample training-eligible on fewer than all six independent clauses.
    * copy video. Clips are referenced by (video path, sha256, frame range).

WHY NOTHING IS ELIGIBLE TODAY
    `training_eligible` is a conjunction. Read the manifest's refusal_reasons to see which
    clause each row fails - they are not all the same clause, and that is the point.
"""
from __future__ import annotations

import collections
import csv
import hashlib
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

BUILDER_VERSION = "production_stroke_dataset_builder/1"
TAXONOMY_VERSION = "production_9_class_v1"

TAXONOMY_PATH = os.path.join(ROOT, "config", "stroke_taxonomy.dataset.json")
MAPPING_PATH = os.path.join(ROOT, "config", "stroke_taxonomy_mapping.json")
POLICY_PATH = os.path.join(ROOT, "config", "stroke_annotation_policy.json")
VIDEO_REGISTRY = os.path.join(ROOT, "data", "production", "metadata",
                              "video_registry.json")

BFMD_SINGLES = os.path.join(ROOT, "dataset", "BFMD_data", "annotations", "hit_inferred")
BFMD_DOUBLES = os.path.join(ROOT, "dataset", "BFMD_data", "annotations", "hits_doubles")
UNIFIED_STROKES = os.path.join(ROOT, "badminton_dataset", "unified", "annotations",
                               "strokes", "stroke_annotations.jsonl")
REVIEW_QUEUE = os.path.join(ROOT, "data", "stroke_review", "serve_subtypes")

OUT_DIR = os.path.join(ROOT, "data", "production")
MANIFEST_DIR = os.path.join(OUT_DIR, "manifest")
REPORTS = os.path.join(ROOT, "reports")

PRE, POST = 15, 15          # 15 before + contact + 15 after = 31
WINDOW = PRE + 1 + POST

# Mapping states. Only DIRECT and APPROVED may ever produce a trainable row.
DIRECT = "DIRECT"
APPROVED = "APPROVED"
CANDIDATE_ONLY = "CANDIDATE_ONLY"
REVIEW_REQUIRED = "REVIEW_REQUIRED"
NOT_IN_TAXONOMY = "NOT_IN_TAXONOMY"
UNMAPPED = "UNMAPPED"
TRAINABLE_MAPPING = (DIRECT, APPROVED)

# Licence states.
LIC_APPROVED = "APPROVED"
LIC_REVIEW = "REVIEW_REQUIRED"
LIC_UNKNOWN = "LICENSE_UNKNOWN"
LIC_BLOCKED = "LICENSE_BLOCKED"
LIC_NOT_ELIGIBLE = "NOT_PRODUCTION_ELIGIBLE"


def load(path):
    with io.open(path, encoding="utf-8") as fh:
        return json.load(fh)


# --------------------------------------------------------------------------- sources
def source_registry():
    """
    Every source, with the licence finding recorded as evidence rather than a verdict
    pulled from the directory name.
    """
    return {
        "BFMD": {
            "long_name": "Badminton Full-Match Dense Dataset",
            "path": "dataset/BFMD_data",
            "declared_license": "NO_SPDX_LICENCE_DECLARED",
            "license_status": LIC_BLOCKED,
            "license_evidence": (
                "The dataset page states the data is provided solely for non-commercial "
                "academic research and must not be redistributed; video copyright belongs "
                "to BWF TV. The GitHub repository carries no licence file. Recorded in "
                "BFMD_DATASET_MANIFEST.json."),
            "commercial_training_permitted": False,
            "redistribution_permitted": False,
            "source_url": "https://github.com/Ning-D/BFMD",
            "media_available": True,
        },
        "ShuttleSet22": {
            "long_name": "ShuttleSet22 / CoachAI-Challenge-IJCAI2023",
            "path": "data/shuttleset22",
            "declared_license": "MIT (annotations)",
            "license_status": LIC_REVIEW,
            "license_evidence": (
                "MIT, Copyright (c) 2022 Wei-Yao Wang, verified at the repository root. "
                "That covers the ANNOTATION layer only. The corpus ships no video, and no "
                "rights in the underlying broadcast footage are established anywhere."),
            "commercial_training_permitted": None,
            "redistribution_permitted": None,
            "source_url": "https://github.com/wywyWang/CoachAI-Projects",
            "media_available": False,
        },
        "S2": {
            "long_name": "S2 Doubles Dataset",
            "path": "badminton_dataset/raw/s2_doubles",
            "declared_license": "NONE_DECLARED",
            "license_status": LIC_UNKNOWN,
            "license_evidence": (
                "No licence file and no licence statement in the README. Absence of a "
                "licence is not permission."),
            "commercial_training_permitted": None,
            "redistribution_permitted": None,
            "source_url": "https://github.com/ChengZhang-1/S2DoublesDataset",
            "media_available": False,
        },
        "RoboflowPoseKeypoints": {
            "long_name": "Badminton-Pose-Estimation-Keypoints v1 (Roboflow)",
            "path": "dataset/Badminton-Pose-Estimation-Keypoints.v1-badminton-pose.coco",
            "declared_license": "CC BY 4.0",
            "license_status": LIC_REVIEW,
            "license_evidence": (
                "README.dataset.txt declares CC BY 4.0. That is the uploader's declaration "
                "about the export. The export documents no provenance for the underlying "
                "frames, so rights in the imagery itself are not established."),
            "commercial_training_permitted": None,
            "redistribution_permitted": None,
            "source_url": "roboflow (export bundled in repository)",
            "media_available": False,
        },
    }


def label_mapping():
    """
    source_dataset -> source_label -> (canonical_label_or_None, mapping_status, evidence)

    DIRECT is claimed only where the source label IS the canonical identifier. Every
    cross-language and cross-corpus equivalence is CANDIDATE_ONLY, because deciding it is
    a badminton-domain judgement and no reviewer holds that scope.
    """
    ident = "the source label is the canonical identifier; no interpretation is involved"
    gloss = ("a translation gloss, not a decision: the two coaching vocabularies were "
             "never compared by a reviewer with scope to do so")
    m = {"BFMD": {}, "ShuttleSet22": {}, "S2": {}, "RoboflowPoseKeypoints": {}}

    for lab in ("smash", "drop", "clear", "drive", "lift", "net_shot"):
        m["BFMD"][lab] = (lab, DIRECT, ident)
    m["BFMD"]["flick_serve"] = (
        "flick_serve", DIRECT,
        ident + "; admission to training is separately gated by "
                "config/stroke_annotation_policy.json")
    m["BFMD"]["serve"] = (
        None, REVIEW_REQUIRED,
        "an undifferentiated serve. The corpus records THAT a serve happened, not how it "
        "was flighted, so high_serve / low_serve / flick_serve cannot be recovered from "
        "the annotation. Resolution path: data/stroke_review/serve_subtypes/.")
    for lab in ("block", "net_kill", "press", "push"):
        m["BFMD"][lab] = (
            None, NOT_IN_TAXONOMY,
            "a real, separately annotated class that is not one of the nine. It is "
            "excluded from production and preserved, never folded into a neighbour.")

    for src, tgt in (("殺球", "smash"), ("切球", "drop"),
                     ("長球", "clear"), ("平球", "drive"),
                     ("挑球", "lift"), ("放小球", "net_shot")):
        m["ShuttleSet22"][src] = (tgt, CANDIDATE_ONLY, gloss)
    m["ShuttleSet22"]["發長球"] = (
        "high_serve", CANDIDATE_ONLY,
        gloss + ". LONG serve and HIGH serve are not established as the same stroke.")
    m["ShuttleSet22"]["發短球"] = (
        "low_serve", CANDIDATE_ONLY,
        gloss + ". SHORT serve and LOW serve are not established as the same stroke.")

    for lab, tgt in (("Smash", "smash"), ("Lift", "lift"), ("NetShot", "net_shot")):
        m["RoboflowPoseKeypoints"][lab] = (
            tgt, CANDIDATE_ONLY,
            "a single-frame bounding-box label from an unrelated corpus; the annotator's "
            "stroke definitions are undocumented")
    m["RoboflowPoseKeypoints"]["Service"] = (
        None, REVIEW_REQUIRED, "undifferentiated serve, same problem as BFMD `serve`")
    for lab in ("BackHand", "ForeHand", "playing-Forhand", "ReadyPosition"):
        m["RoboflowPoseKeypoints"][lab] = (
            None, NOT_IN_TAXONOMY,
            "a grip or stance, not one of the nine stroke classes")
    return m


def event_key(video_sha256, match_id, player_id, contact_frame):
    """
    The identity of a PHYSICAL STROKE EVENT, as specified: video digest + match + player
    + contact frame + taxonomy version.

    It is deliberately NOT unique per row. Two rows sharing an event_key are two records
    of the same real-world stroke, which is precisely what duplicate detection must find.
    Sources with no frame or player (ShuttleSet22 rows without media, the single-frame
    Roboflow corpus) collapse to a small number of keys - that collapse is information
    about those sources, not a defect to hash away.
    """
    raw = "|".join([str(video_sha256), str(match_id), str(player_id),
                    str(contact_frame), TAXONOMY_VERSION])
    return "ev_" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


def sample_id(video_sha256, match_id, player_id, contact_frame, source, event_ref):
    """
    The identity of a MANIFEST ROW: the event key plus where the record came from.

    Two fields are needed because the two questions differ. "Is this row duplicated?" is a
    question about bookkeeping; "is this stroke duplicated?" is a question about the data.
    Collapsing them would let a corpus with no frame numbers silently overwrite itself.
    """
    raw = "|".join([event_key(video_sha256, match_id, player_id, contact_frame),
                    str(source), str(event_ref)])
    return "st_" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


def build():
    taxonomy = load(TAXONOMY_PATH)
    classes = taxonomy["classes"]
    sources = source_registry()
    mapping = label_mapping()
    policy = load(POLICY_PATH) if os.path.exists(POLICY_PATH) else {}
    flick_policy = policy.get("existing_bfmd_flick_serve_policy", "UNKNOWN")

    videos = {v["video_id"]: v for v in load(VIDEO_REGISTRY)}

    # which serve events are still awaiting a human decision
    pending_serves = set()
    approved_serves = {}
    for state in ("pending", "approved", "rejected", "uncertain"):
        d = os.path.join(REVIEW_QUEUE, state)
        if not os.path.isdir(d):
            continue
        for name in os.listdir(d):
            if not name.endswith(".json"):
                continue
            key = name[:-5]
            if state == "pending":
                pending_serves.add(key)
            elif state == "approved":
                approved_serves[key] = load(os.path.join(d, name))

    rows = []

    # ---------------------------------------------------------------- BFMD singles
    for fname in sorted(os.listdir(BFMD_SINGLES)):
        if not fname.endswith(".json"):
            continue
        video_id = fname[:-5]
        vid = videos.get(video_id)
        data = load(os.path.join(BFMD_SINGLES, fname))
        for index, hit in enumerate(data.get("hits") or []):
            src_label = str(hit.get("shot_type", "")).strip()
            canonical, status, evidence = mapping["BFMD"].get(
                src_label, (None, UNMAPPED, "no mapping row exists for this source label"))
            frame = hit.get("frame")
            fps = vid["fps"] if vid else None
            total = vid["frame_count"] if vid else None
            constructible = bool(
                vid and frame is not None and frame - PRE >= 0
                and total is not None and frame + POST < total)

            review_key = "bfmd__%s__hit_%05d" % (video_id, index)
            if src_label == "serve":
                ann_status = "APPROVED" if review_key in approved_serves else "PENDING"
            else:
                ann_status = "PENDING"

            rows.append(make_row(
                source="BFMD", sources=sources, video_id=video_id, vid=vid,
                match_id=video_id, player_id=hit.get("player"),
                contact_frame=frame, fps=fps, src_label=src_label,
                canonical=canonical, status=status, evidence=evidence,
                constructible=constructible, total_frames=total,
                annotation_status=ann_status, classes=classes,
                flick_policy=flick_policy, court_side=hit.get("side"),
                match_format="singles",
                event_ref="annotations/hit_inferred/%s#hit_%05d" % (fname, index)))

    # ---------------------------------------------------------------- BFMD doubles
    # Media exists and contacts are annotated, but the timeline carries NO stroke type.
    for fname in sorted(os.listdir(BFMD_DOUBLES)):
        if not fname.endswith(".json"):
            continue
        video_id = fname[:-5]
        vid = videos.get(video_id)
        data = load(os.path.join(BFMD_DOUBLES, fname))
        index = 0
        for ann in data.get("annotations") or []:
            for res in ann.get("result") or []:
                value = res.get("value") or {}
                if "hit" not in (value.get("timelinelabels") or []):
                    continue
                for rng in value.get("ranges") or []:
                    frame = rng.get("start")
                    total = vid["frame_count"] if vid else None
                    constructible = bool(
                        vid and frame is not None and frame - PRE >= 0
                        and total is not None and frame + POST < total)
                    rows.append(make_row(
                        source="BFMD", sources=sources, video_id=video_id, vid=vid,
                        match_id=video_id, player_id=None,
                        contact_frame=frame, fps=vid["fps"] if vid else None,
                        src_label=None, canonical=None, status=UNMAPPED,
                        evidence=("the doubles timeline annotates WHERE contacts occur "
                                  "(hit / bounce / replay) and carries no stroke type at "
                                  "all, so there is no label to map"),
                        constructible=constructible, total_frames=total,
                        annotation_status="PENDING", classes=classes,
                        flick_policy=flick_policy, court_side=None,
                        match_format="doubles",
                        event_ref="annotations/hits_doubles/%s#hit_%05d" % (fname, index)))
                    index += 1

    # -------------------------------------------- ShuttleSet22 / S2 (no media at all)
    if os.path.exists(UNIFIED_STROKES):
        line_no = 0
        for line in io.open(UNIFIED_STROKES, encoding="utf-8"):
            line_no += 1
            line = line.strip()
            if not line:
                continue
            rec = json.loads(line)
            ds = rec.get("dataset")
            if ds not in ("ShuttleSet22", "S2"):
                continue
            src_label = str(rec.get("stroke_label", "")).strip()
            canonical, status, evidence = mapping.get(ds, {}).get(
                src_label, (None, UNMAPPED,
                            "no mapping row exists for this source label"))
            rows.append(make_row(
                source=ds, sources=sources, video_id=rec.get("video_id"), vid=None,
                match_id=rec.get("video_id"), player_id=rec.get("player_id"),
                contact_frame=rec.get("contact_frame") or rec.get("frame_id"),
                fps=None, src_label=src_label, canonical=canonical, status=status,
                evidence=evidence, constructible=False, total_frames=None,
                annotation_status="PENDING", classes=classes,
                flick_policy=flick_policy, court_side=None, match_format=None,
                event_ref="%s#row_%06d" % (rec.get("source"), line_no)))

    # ------------------------------------------------- Roboflow pose keypoint corpus
    pose_coco = os.path.join(
        ROOT, "dataset", "Badminton-Pose-Estimation-Keypoints.v1-badminton-pose.coco")
    for split in ("train", "valid", "test"):
        cpath = os.path.join(pose_coco, split, "_annotations.coco.json")
        if not os.path.exists(cpath):
            continue
        coco = load(cpath)
        cats = {c["id"]: c["name"] for c in coco.get("categories", [])}
        imgs = {i["id"]: i for i in coco.get("images", [])}
        for ann_index, ann in enumerate(coco.get("annotations", [])):
            src_label = cats.get(ann.get("category_id"), "")
            canonical, status, evidence = mapping["RoboflowPoseKeypoints"].get(
                src_label, (None, UNMAPPED,
                            "no mapping row exists for this source label"))
            img = imgs.get(ann.get("image_id"), {})
            rows.append(make_row(
                source="RoboflowPoseKeypoints", sources=sources,
                video_id=None, vid=None, match_id=None, player_id=None,
                contact_frame=None, fps=None, src_label=src_label,
                canonical=canonical, status=status, evidence=evidence,
                constructible=False, total_frames=None,
                annotation_status="PENDING", classes=classes,
                flick_policy=flick_policy, court_side=None, match_format=None,
                event_ref="%s/%s/%s#ann_%05d" % (
                    "Badminton-Pose-Estimation-Keypoints.v1", split,
                    img.get("file_name", "?"), ann_index)))

    return rows, sources, taxonomy


def make_row(*, source, sources, video_id, vid, match_id, player_id, contact_frame,
             fps, src_label, canonical, status, evidence, constructible, total_frames,
             annotation_status, classes, flick_policy, court_side, match_format,
             event_ref):
    """One manifest row, carrying every clause its eligibility depends on."""
    meta = sources[source]
    sha = vid["sha256"] if vid else None
    ekey = event_key(sha, match_id, player_id, contact_frame)
    sid = sample_id(sha, match_id, player_id, contact_frame, source, event_ref)

    provenance = "VERIFIED" if (sha and contact_frame is not None) else "UNVERIFIED"

    # The flick_serve carve-out: the MAPPING is direct, but the project policy says these
    # 85 need provenance review before training. A DIRECT mapping does not overrule it.
    policy_block = None
    if canonical == "flick_serve" and flick_policy != "APPROVED":
        policy_block = "existing_bfmd_flick_serve_policy=%s" % flick_policy

    reasons = []
    if status not in TRAINABLE_MAPPING:
        reasons.append("mapping_status=%s" % status)
    if meta["license_status"] != LIC_APPROVED:
        reasons.append("license_status=%s" % meta["license_status"])
    if provenance != "VERIFIED":
        reasons.append("provenance_status=%s" % provenance)
    if annotation_status != "APPROVED":
        reasons.append("annotation_status=%s" % annotation_status)
    if not constructible:
        reasons.append("temporal_window_not_constructible")
    if canonical not in classes:
        reasons.append("no canonical stroke_label")
    if policy_block:
        reasons.append(policy_block)

    return {
        "sample_id": sid,
        "event_key": ekey,
        "video_id": video_id,
        "video_sha256": sha,
        "video_path": vid["path"] if vid else None,
        "match_id": match_id,
        "match_format": match_format,
        "player_id": player_id,
        "court_side": court_side,
        "contact_frame": contact_frame,
        "fps": fps,
        "timestamp": (round(contact_frame / fps, 3)
                      if (fps and contact_frame is not None) else None),
        "window_start": (contact_frame - PRE) if contact_frame is not None else None,
        "window_end": (contact_frame + POST) if contact_frame is not None else None,
        "window_frames": WINDOW,
        "temporal_window_constructible": constructible,
        "video_frame_count": total_frames,
        "stroke_label": canonical,
        "source_dataset": source,
        "source_label": src_label,
        "mapping_status": status,
        "mapping_evidence": evidence,
        "license_status": meta["license_status"],
        "provenance_status": provenance,
        "annotation_status": annotation_status,
        "training_eligible": not reasons,
        "refusal_reasons": reasons,
        "event_ref": event_ref,
        "taxonomy_version": TAXONOMY_VERSION,
        "builder_version": BUILDER_VERSION,
    }


def main():
    rows, sources, taxonomy = build()
    os.makedirs(MANIFEST_DIR, exist_ok=True)
    os.makedirs(REPORTS, exist_ok=True)

    path = os.path.join(MANIFEST_DIR, "production_manifest.jsonl")
    with io.open(path, "w", encoding="utf-8", newline="\n") as fh:
        for r in rows:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    print("manifest rows:", len(rows), "->", os.path.relpath(path, ROOT))

    eligible = [r for r in rows if r["training_eligible"]]
    print("training_eligible:", len(eligible))
    by_reason = collections.Counter()
    for r in rows:
        for reason in r["refusal_reasons"]:
            by_reason[reason] += 1
    print("\nrefusal clauses (a row may fail several):")
    for reason, n in by_reason.most_common():
        print("   %-46s %6d" % (reason, n))
    return rows


if __name__ == "__main__":
    main()
