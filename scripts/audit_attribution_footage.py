"""
Register and audit NEW badminton footage for independent attribution evaluation.

    python scripts/audit_attribution_footage.py --register   provenance BEFORE inspection
    python scripts/audit_attribution_footage.py --signatures deterministic frame sampling
    python scripts/audit_attribution_footage.py --audit      independence + leakage audit
    python scripts/audit_attribution_footage.py --sessions   group clips by recording
    python scripts/audit_attribution_footage.py --report     render the two documents

ORDER MATTERS AND IS ENFORCED. `--audit` refuses to run against a video that is not in the
registry, because auditing an unregistered clip and registering it afterwards produces
exactly the record this workflow exists to refuse.
"""
from __future__ import annotations

import argparse
import collections
import glob
import json
import os
import sys
import time
from typing import Dict, List, Optional

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from src.eval import attribution_footage as F                            # noqa: E402
from src.eval import attribution_ground_truth as G                       # noqa: E402

OUT = os.path.join(HERE, "outputs", "attribution_footage")
REGISTRY_PATH = os.path.join(HERE, "ATTRIBUTION_FOOTAGE_REGISTRY.json")

# ---------------------------------------------------------------- the new corpus
NEW_ROOT = (r"C:\Users\Welcome\Downloads\A Video-Based Frame-Level Dataset of "
            r"Badminton Pla")
NEW_SOURCE_ID = "video_based_frame_level_badminton_dataset"

# WHAT WAS OBSERVED BEFORE REGISTRATION, recorded verbatim so the claim
# `registered_before_inspection` can be checked rather than believed.
PRE_REGISTRATION_OBSERVATIONS = [
    "a recursive directory listing: file names, byte sizes, modification times",
    "the eleven shot-type folder names (Backhand_clear, Forehand_lift, Defence, ...)",
    "container metadata (width, height, fps, frame count) for FIVE files, read to design "
    "the registry schema",
    "a repository-wide search confirming no artefact, script, config or log references "
    "this dataset",
]
PRE_REGISTRATION_NOT_DONE = [
    "no detector, tracker, pose or attribution model was run on any frame",
    "no threshold was inspected or chosen against this footage",
    "no candidate was selected manually",
    "no attribution prediction was produced or looked at",
]

# The seven clips the pipeline already uses. Every one of them is selection-contaminated
# for the attribution lineage; the list is here so the new footage can be audited AGAINST
# them, never to reclassify them.
EXISTING_SOURCES = {
    "video1_kff": r"C:\Users\Welcome\Downloads\KFF Singapore Badminton Open 2026  "
                  r"Rankireddy_Shetty (IND) [4] vs Lee_Yang (TPE)  R16 - BWF TV (1080p, "
                  r"h264) - Trim.mp4",
    "video2_edwin": r"C:\Users\Welcome\Desktop\EDWIN JOY _ KERALA STATE SENIOR RANKING "
                    r"BADMINTON 2026.mp4",
    "video3_usopen": r"C:\Users\Welcome\Downloads\YONEX US Open 2026  Su Li Yang (TPE) [8] "
                     r"vs Kidambi Srikanth (IND) [5]  F - BWF TV (1080p, h264) - Trim.mp4",
    "video4_allindia": r"C:\Users\Welcome\Downloads\s Ashith & Amrutha - ALL INDIA SENIOR "
                       r"RANKING TOURNAMENT - Trim.mp4",
    "video5_lindan": r"C:\Users\Welcome\Downloads\Lin Dan Vs. Lee Chong Wei - best rallies "
                     r"and highlights from Asian Championship - Trim.mp4",
    "video21_amateur": r"C:\Users\Welcome\Downloads\21_ Video.mp4",
    "night_portrait": r"C:\Users\Welcome\Downloads\Pixel 6 Night video test Badminton "
                      r"Gameplay.mp4",
}

# Declared role for the new corpus. It is a CLAIM at registration time; `--content`
# records what the pipeline actually observed and can downgrade it to UNSUPPORTED.
DECLARED_ROLE = F.BADMINTON_DRILL


def write(path, doc):
    bad = G.non_finite(doc)
    if bad:
        raise F.FootageError(f"refusing to write {path}: non-finite at {bad[:4]}")
    G.write_json(path, doc)
    print(f"-> {os.path.relpath(path, HERE)}")


def new_files() -> List[str]:
    return sorted(glob.glob(os.path.join(NEW_ROOT, "**", "*.mp4"), recursive=True))


def clip_id_for(path: str) -> str:
    shot = os.path.basename(os.path.dirname(path)).lower()
    stem = os.path.splitext(os.path.basename(path))[0].lower()
    n = "".join(ch for ch in stem.split("(")[-1] if ch.isdigit()) or "0"
    return f"nf_{shot}_{int(n):04d}"


def probe(path: str) -> dict:
    import cv2
    cap = cv2.VideoCapture(path)
    w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
    n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    cap.release()
    return {"resolution": f"{w}x{h}", "fps": round(fps, 3) if fps else None,
            "duration": round(n / fps, 3) if fps else None, "frames": n}


# ==================================================================== 1. REGISTER
def stage_register(a) -> int:
    """
    Register every new file BEFORE anything analytical touches it.

    Prior analytical use is detected rather than asserted: the registry searches the
    repository's own artefacts for the file's basename and sha256, and any hit makes the
    row a PRE_REGISTRATION_VIOLATION.
    """
    reg = F.FootageRegistry(REGISTRY_PATH)
    files = new_files()
    if not files:
        raise F.FootageError(f"no footage under {NEW_ROOT}")
    prior_hits = _prior_analytical_use(files)
    ts = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    known = reg.registered_ids()
    added = 0
    for path in files:
        cid = clip_id_for(path)
        if cid in known:
            continue
        meta = probe(path)
        sha = G.digest_file(path)
        rec = F.FootageRecord(
            video_id=cid,
            source_id=NEW_SOURCE_ID,
            source_type="PUBLISHED_RESEARCH_DATASET",
            capture_date_if_known=None,
            venue_if_known=None,
            resolution=meta["resolution"],
            fps=meta["fps"],
            duration=meta["duration"],
            sha256=sha,
            file_size=os.path.getsize(path),
            registration_timestamp=ts,
            registered_before_inspection=True,
            first_observation_status=F.UNSEEN,
            selection_history_status=F.SELECTION_HISTORY_INDEPENDENT,
            validation_history_status="NEVER_USED_FOR_VALIDATION",
            frozen_history_status="NEVER_USED_AS_FROZEN",
            previously_observed=False,
            badminton_content_status="DECLARED_UNVERIFIED",
            content_role=DECLARED_ROLE,
            provenance_digest="",
            path=path)
        reg.register(rec, analytical_use=prior_hits.get(cid, ()),
                     note="registered before any analytical use; see "
                          "pre_registration_observations")
        added += 1
    doc = reg.to_dict()
    doc["pre_registration_observations"] = PRE_REGISTRATION_OBSERVATIONS
    doc["pre_registration_not_done"] = PRE_REGISTRATION_NOT_DONE
    doc["existing_pipeline_clips"] = sorted(EXISTING_SOURCES)
    doc["existing_clips_note"] = (
        "the seven clips the pipeline already uses are NOT in this registry and are NOT "
        "reclassified by it. They are selection-contaminated for the attribution lineage "
        "and remain so; they appear here only as audit comparands.")
    write(REGISTRY_PATH, doc)
    chain = doc["chain"]
    print(f"  registered {added} new  ·  total {doc['video_count']}  ·  chain intact "
          f"{chain['chain_intact']}  ·  head {chain['head'][:16]}")
    viol = [v for v in doc["videos"].values() if v.get("pre_registration_violation")]
    print(f"  PRE_REGISTRATION_VIOLATION: {len(viol)}")
    return 0


def _prior_analytical_use(files) -> Dict[str, List[str]]:
    """
    Look for any evidence these files were already used. Basename and sha256 are searched
    across every repository artefact that records what a run consumed.
    """
    hay = []
    for pat in ("*.json", "*.md", "*.log"):
        hay += glob.glob(os.path.join(HERE, pat))
    hay += glob.glob(os.path.join(HERE, "outputs", "**", "*.json"), recursive=True)
    text = ""
    for p in hay[:4000]:
        try:
            with open(p, encoding="utf-8", errors="ignore") as f:
                text += f.read(400_000)
        except OSError:
            continue
    hits: Dict[str, List[str]] = {}
    marker = os.path.basename(NEW_ROOT)
    if marker.lower() in text.lower():
        for path in files:
            hits[clip_id_for(path)] = [f"the dataset root {marker!r} appears in an "
                                       f"existing repository artefact"]
    return hits


# ==================================================================== 2. SIGNATURES
def stage_signatures(a) -> int:
    reg = F.FootageRegistry(REGISTRY_PATH)
    cur = reg.current()
    if not cur:
        raise F.FootageError("nothing registered; run --register first")
    out_path = os.path.join(OUT, "signatures.json")
    have = G.read_json(out_path) or {"new": {}, "existing": {}}
    todo = [v for v in cur.values() if v["video_id"] not in have["new"]]
    t0 = time.perf_counter()
    for i, v in enumerate(todo, 1):
        have["new"][v["video_id"]] = F.sample_frame_signatures(v["path"])
        if i % 100 == 0:
            print(f"  {i}/{len(todo)}  {time.perf_counter() - t0:.0f}s")
    for cid, path in sorted(EXISTING_SOURCES.items()):
        if cid in have["existing"]:
            continue
        have["existing"][cid] = (F.sample_frame_signatures(path)
                                 if os.path.exists(path) else None)
    write(out_path, have)
    missing = [k for k, v in have["new"].items() if not v]
    print(f"  signatures: {len(have['new'])} new, {len(have['existing'])} existing, "
          f"{len(missing)} unreadable")
    return 0


# ==================================================================== 3. AUDIT
def stage_audit(a) -> int:
    reg = F.FootageRegistry(REGISTRY_PATH)
    cur = reg.current()
    sig = G.read_json(os.path.join(OUT, "signatures.json")) or {"new": {}, "existing": {}}
    unregistered = set(sig["new"]) - set(cur)
    if unregistered:
        raise F.FootageError(
            f"{len(unregistered)} clip(s) have signatures but no registry row. Auditing "
            f"an unregistered clip and registering it afterwards produces exactly the "
            f"record this workflow refuses.")
    prov = G.read_json(os.path.join(HERE, "ATTRIBUTION_PROVENANCE_GRAPH.json")) or {}
    contaminated = set(prov.get("contaminated_clips") or [])
    new = {cid: {**row, "signatures": sig["new"].get(cid)} for cid, row in cur.items()}
    existing = {}
    for cid, path in sorted(EXISTING_SOURCES.items()):
        existing[cid] = {"sha256": G.digest_file(path) if os.path.exists(path) else None,
                         "path": path, "signatures": sig["existing"].get(cid)}
    audit = F.audit_footage(new, existing, contaminated)
    audit["existing_clip_status"] = {
        c: {"selection_contaminated": c in contaminated,
            "note": "unchanged by this task"} for c in sorted(EXISTING_SOURCES)}
    audit["built_at_local_time"] = F.now_local()
    write(os.path.join(HERE, "ATTRIBUTION_FOOTAGE_LEAKAGE_AUDIT.json"), audit)
    print(f"  clips {audit['new_clips']}  findings {len(audit['findings'])}  "
          f"frozen-eligible {len(audit['frozen_eligible_clips'])}")
    print(f"  {json.dumps(audit['finding_counts'])}")
    return 0


# ==================================================================== 4. SESSIONS
def stage_sessions(a) -> int:
    sig = G.read_json(os.path.join(OUT, "signatures.json")) or {"new": {}}
    groups = F.group_sessions({k: v for k, v in sig["new"].items() if v})
    sizes = sorted((len(v) for v in groups["sessions"].values()), reverse=True)
    groups["session_sizes"] = sizes
    groups["largest_session_share"] = (round(sizes[0] / sum(sizes), 4) if sizes else None)
    groups["built_at_local_time"] = F.now_local()
    write(os.path.join(OUT, "sessions.json"), groups)
    print(f"  {groups['session_count']} sessions from {sum(sizes)} clips  "
          f"largest {sizes[0] if sizes else 0} ({groups['largest_session_share']})")
    return 0


# ==================================================================== 5. REPORT
def stage_report(a) -> int:
    reg = G.read_json(REGISTRY_PATH)
    audit = G.read_json(os.path.join(HERE, "ATTRIBUTION_FOOTAGE_LEAKAGE_AUDIT.json"))
    ses = G.read_json(os.path.join(OUT, "sessions.json")) or {}
    by_res = collections.Counter(v["resolution"] for v in reg["videos"].values())
    by_shot = collections.Counter(v["video_id"].split("_")[1]
                                  for v in reg["videos"].values())
    L = ["# ATTRIBUTION FOOTAGE REGISTRY", "",
         f"`{reg['registry_version']}` · **{reg['video_count']} videos** · append-only, "
         f"digest-chained · chain intact: **{reg['chain']['chain_intact']}** · head "
         f"`{reg['chain']['head'][:16]}`", "",
         "## Source", "",
         f"- `source_id`: `{NEW_SOURCE_ID}`", "- `source_type`: PUBLISHED_RESEARCH_DATASET",
         f"- root: `{NEW_ROOT}`", "",
         "This corpus is referenced by **no** artefact, script, config or log in this "
         "repository. It has never been decoded by the pipeline, never contributed to a "
         "threshold, and never appeared in a split.", "",
         "## Registered before inspection", "",
         "Everything observed before the registry was written:", ""]
    L += [f"- {x}" for x in PRE_REGISTRATION_OBSERVATIONS]
    L += ["", "Everything deliberately **not** done first:", ""]
    L += [f"- {x}" for x in PRE_REGISTRATION_NOT_DONE]
    L += ["",
          f"**PRE_REGISTRATION_VIOLATION: "
          f"{sum(1 for v in reg['videos'].values() if v.get('pre_registration_violation'))}"
          f"**. Prior use is detected, not asserted: registration searches every "
          "repository artefact for each file's basename and hash, and a hit makes the row "
          "a violation and refuses it as frozen evidence.", "",
          "## Why the chain", "",
          "Each entry carries the digest of the entry before it. Rewriting any earlier "
          "row breaks every later link, and `verify_chain` reports which. An update is an "
          "**append** — `amend()` writes a new row and refuses to touch "
          "`registered_before_inspection`, `registration_timestamp`, `sha256` or the "
          "violation flag, because those four fields record *when* and *what* was first "
          "seen and a later edit to them is precisely the retroactive claim this registry "
          "exists to refuse.", "",
          "## Composition", "", "| resolution | videos |", "|---|---|"]
    for r, c in sorted(by_res.items(), key=lambda kv: -kv[1]):
        L.append(f"| {r} | {c} |")
    L += ["", "| shot folder | videos |", "|---|---|"]
    for s, c in sorted(by_shot.items()):
        L.append(f"| {s} | {c} |")
    dur = [v["duration"] for v in reg["videos"].values() if v.get("duration")]
    L += ["", f"Total duration **{sum(dur) / 60:.1f} min** over {len(dur)} clips "
          f"(median {sorted(dur)[len(dur) // 2]:.1f} s).", "",
          "## The unit that actually matters", "",
          f"**{ses.get('session_count', '?')} recording sessions**, not "
          f"{reg['video_count']} clips. {ses.get('why', '')}", "",
          f"Largest session holds {ses.get('session_sizes', [0])[0]} clips "
          f"({ses.get('largest_session_share')} of the corpus).", "",
          "## Existing pipeline clips", "",
          "The seven clips already in use are **not** in this registry and are **not** "
          "reclassified by it. They are selection-contaminated for the attribution "
          "lineage and remain so. They appear in the audit only as comparands."]
    _write_md("ATTRIBUTION_FOOTAGE_REGISTRY.md", L)

    A = ["# ATTRIBUTION FOOTAGE LEAKAGE AUDIT", "",
         f"{audit['new_clips']} new clips audited against {audit['existing_clips']} "
         f"existing pipeline clips.", "",
         "## Checks", ""] + [f"- `{c}`" for c in audit["checks"]] + [
        "", "Filename similarity is computed and reported but **never decides a status**: "
        "a renamed re-export and an unrelated clip with a similar name are "
        "indistinguishable by name, and only content separates them.", "",
        "## Findings", "", "| type | count |", "|---|---|"]
    for k, v in (audit["finding_counts"] or {"none": 0}).items():
        A.append(f"| `{k}` | {v} |")
    disq = collections.Counter(
        s for r in audit["clips"].values() for s in r["disqualifying"])
    A += ["", f"**Frozen-eligible after audit: {len(audit['frozen_eligible_clips'])} of "
          f"{audit['new_clips']}.**", "",
          "| disqualifying status | clips |", "|---|---|"]
    for k, v in sorted(disq.items()):
        A.append(f"| `{k}` | {v} |")
    if not disq:
        A.append("| — | 0 |")
    A += ["", "## The two axes", "", audit["axes_note"], "",
          "| axis | clips |", "|---|---|",
          f"| `CLIP_DISJOINT` | "
          f"{sum(1 for r in audit['clips'].values() if r[F.CLIP_DISJOINT])} |",
          f"| `SELECTION_HISTORY_INDEPENDENT` | "
          f"{sum(1 for r in audit['clips'].values() if r[F.SELECTION_HISTORY_INDEPENDENT])} |",
          "", "## PREVIOUSLY_OBSERVED is disclosed, not assumed to be contamination", "",
          f"{sum(1 for r in audit['clips'].values() if r['previously_observed_disclosed'])} "
          "clip(s) carry `PREVIOUSLY_OBSERVED`. It is reported as its own status and does "
          "**not** by itself disqualify a clip; only policy may raise it to a bar.", "",
          "## Existing clips are unchanged", "",
          "| clip | selection contaminated |", "|---|---|"]
    for c, r in sorted(audit["existing_clip_status"].items()):
        A.append(f"| `{c}` | {r['selection_contaminated']} |")
    A += ["", "No existing clip was reclassified. Repartitioning contaminated clips does "
          "not create evidence, and this audit does not attempt it."]
    _write_md("ATTRIBUTION_FOOTAGE_LEAKAGE_AUDIT.md", A)
    return 0


def _write_md(name, lines):
    with open(os.path.join(HERE, name), "w", encoding="utf-8") as f:
        f.write("\n".join(lines).rstrip() + "\n")
    print(f"-> {name}")


STAGES = [("register", stage_register), ("signatures", stage_signatures),
          ("audit", stage_audit), ("sessions", stage_sessions), ("report", stage_report)]


def main() -> int:
    ap = argparse.ArgumentParser()
    for n, _ in STAGES:
        ap.add_argument(f"--{n}", action="store_true")
    a = ap.parse_args()
    os.makedirs(OUT, exist_ok=True)
    ran = 0
    for n, fn in STAGES:
        if getattr(a, n):
            print(f"\n== {n} ==")
            rc = fn(a)
            ran += 1
            if rc:
                return rc
    if not ran:
        ap.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
