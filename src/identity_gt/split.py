"""
DEVELOPMENT / FINAL_EVALUATION split of the identity benchmark (brief sections 28-29).

A clip's history matters as much as its split. Every identity phase recorded the role each clip
played (persistent_selection.json `roles`), and that history is turned into an EXPOSURE level:
    UNTOUCHED    no identity layer has ever read the clip                (FINAL_TEST)
    PROCESSED    identity layers ran; no labels; not used to choose     (LABEL_FREE)
    SELECTED_ON  results inspected to accept or reject an arm            (VALIDATION, REGRESSION)
    TUNED_ON     the clip identity arms were developed on                (DEVELOPMENT)

Leakage rules (a split is frozen only when none fires):
    L1  a FINAL_EVALUATION clip sharing a source video (sha256) with a DEVELOPMENT
        clip or any exposed clip, when either side's match and player groups are
        not DECLARED by a registered reviewer                                     LEAKAGE_RISK
    L2  a FINAL_EVALUATION clip whose exposure is not UNTOUCHED                     LEAKAGE
    L4  a declared match group or player shared by DEVELOPMENT (or any exposed
        clip) and FINAL_EVALUATION                                                LEAKAGE
A shared source video is RISK, not proof: a highlights compilation mixes matches, so two spans
of it may or may not show the same players. Only a person who watched both can say; their
declaration then decides through L4. Grouping is never inferred by a model, and an undeclared
clip's group is its source video, a proxy that can only ADD a finding, never clear one.
"""
from __future__ import annotations

import io
import json
import os
from typing import Any, Dict, List, Optional, Sequence

from src.identity_gt import auth as A
from src.identity_gt import manifest as MF
from src.identity_gt import schema as S

DEVELOPMENT = "DEVELOPMENT"
FINAL_EVALUATION = "FINAL_EVALUATION"
SPLITS = (DEVELOPMENT, FINAL_EVALUATION)

UNTOUCHED, PROCESSED, SELECTED_ON, TUNED_ON = ("UNTOUCHED", "PROCESSED", "SELECTED_ON",
                                               "TUNED_ON")
ROLE_EXPOSURE = {"FINAL_TEST": UNTOUCHED, "LABEL_FREE": PROCESSED, "VALIDATION": SELECTED_ON,
                 "REGRESSION": SELECTED_ON, "DEVELOPMENT": TUNED_ON}
CLEAN, LEAKAGE_RISK, LEAKAGE = "CLEAN", "LEAKAGE_RISK", "LEAKAGE"


def identity_exposure(selection_path: str) -> Dict[str, Dict[str, str]]:
    """{clip: {role, exposure}} from the latest identity benchmark's recorded clip roles."""
    with io.open(selection_path, encoding="utf-8") as fh:
        roles = json.load(fh).get("roles") or {}
    return {clip: {"role": role, "exposure": ROLE_EXPOSURE.get(role, TUNED_ON)}
            for clip, role in roles.items()}


def build_split(split_version: str, benchmark_version: str,
                clips: Sequence[Dict[str, Any]], exposure: Dict[str, Dict[str, str]],
                declared_groups: Optional[Dict[str, Dict[str, Any]]] = None,
                registry_path: Optional[str] = None,
                video_sha: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """`clips`: [{clip, split, source_video}] for the benchmark's clips. Every OTHER clip in
    `exposure` (those the identity arms saw) is checked too, with its own source video taken
    from `exposed_sources` entries in `clips` marked split=None."""
    MF.check_name(split_version, "split_version")
    declared = dict(declared_groups or {})
    declared_ok: Dict[str, Dict[str, Any]] = {}
    for clip, g in declared.items():
        who = g.get("declared_by")
        try:
            if registry_path is None:
                raise S.Forbidden("no registry")
            if who not in [r.get("reviewer_id") for r in A.registry_reviewers(registry_path)
                           if r.get("status") == "ACTIVE"]:
                raise S.Forbidden(f"{who!r} is not an ACTIVE registered reviewer")
            declared_ok[clip] = g
        except S.IdentityGTError:
            continue                          # an unattributable declaration counts for nothing
    sha_cache = dict(video_sha or {})
    rows = []
    for c in clips:
        src = os.path.abspath(c["source_video"])
        if src not in sha_cache:
            sha_cache[src] = S.sha256_file(src)
        sha = sha_cache[src]
        g = declared_ok.get(c["clip"])
        rows.append({
            "clip": c["clip"], "split": c.get("split"), "source_video": src,
            "source_video_sha256": sha,
            "identity_role": (exposure.get(c["clip"]) or {}).get("role"),
            "exposure": (exposure.get(c["clip"]) or {}).get("exposure", UNTOUCHED),
            "match_group": g["match_group"] if g else f"SOURCE_VIDEO:{sha[:16]}",
            "player_group": sorted(g.get("player_group") or []) if g else None,
            "grouping_basis": (f"DECLARED by {g['declared_by']}" if g else
                               "SOURCE_VIDEO_PROXY (match and players not declared)")})
    findings: List[Dict[str, str]] = []
    dev = [r for r in rows if r["split"] == DEVELOPMENT]
    fin = [r for r in rows if r["split"] == FINAL_EVALUATION]
    exposed = [r for r in rows if r["exposure"] != UNTOUCHED]
    for f in fin:
        if f["exposure"] != UNTOUCHED:
            findings.append({"rule": "L2", "severity": LEAKAGE,
                             "detail": f"{f['clip']} is {f['exposure']} "
                                       f"(identity role {f['identity_role']})"})
        seen = set()
        for e in dev + exposed:
            if e["clip"] == f["clip"] or e["clip"] in seen or \
                    e["source_video_sha256"] != f["source_video_sha256"]:
                continue
            seen.add(e["clip"])
            if f["player_group"] is None or e["player_group"] is None:
                why = (f"DEVELOPMENT clip" if e["split"] == DEVELOPMENT else
                       f"clip identity arms saw ({e['exposure']}, role {e['identity_role']})")
                findings.append({"rule": "L1", "severity": LEAKAGE_RISK,
                                 "detail": f"{f['clip']} (FINAL) shares its source video with "
                                           f"{e['clip']}, a {why}; match and player groups "
                                           f"are not declared, so player overlap cannot be "
                                           f"ruled out"})
        for e in dev + exposed:
            if e["clip"] == f["clip"]:
                continue
            if e["player_group"] is not None and f["player_group"] is not None:
                shared = sorted(set(e["player_group"]) & set(f["player_group"]))
                if shared:
                    findings.append({"rule": "L4", "severity": LEAKAGE,
                                     "detail": f"{f['clip']} and {e['clip']} share declared "
                                               f"players {shared}"})
                if e["match_group"] == f["match_group"]:
                    findings.append({"rule": "L4", "severity": LEAKAGE,
                                     "detail": f"{f['clip']} and {e['clip']} share declared "
                                               f"match group {f['match_group']}"})
    if not fin:
        findings.append({"rule": "L0", "severity": LEAKAGE,
                         "detail": "no FINAL_EVALUATION clip"})
    sev = {x["severity"] for x in findings}
    status = LEAKAGE if LEAKAGE in sev else LEAKAGE_RISK if LEAKAGE_RISK in sev else CLEAN
    doc = {"schema": S.SPLIT_SCHEMA, "split_version": split_version,
           "benchmark_version": benchmark_version, "clips": rows,
           "rules": __doc__.split("Leakage rules")[1].split("Grouping")[0].strip(),
           "findings": findings, "status": status}
    doc["content_sha256"] = S.sha256_obj({k: v for k, v in doc.items()
                                          if k != "content_sha256"})
    return doc


def split_dir(root: str, split_version: str) -> str:
    return os.path.join(root, "splits", MF.check_name(split_version, "split_version"))


def write_candidate(doc: Dict[str, Any], root: str) -> str:
    d = split_dir(root, doc["split_version"])
    os.makedirs(d, exist_ok=True)
    path = os.path.join(d, "split_candidate.json")
    with io.open(path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(doc, fh, indent=1, sort_keys=True, ensure_ascii=False)
    return path


def freeze_split(doc: Dict[str, Any], root: str) -> Dict[str, Any]:
    if doc["status"] != CLEAN:
        raise S.Conflict(f"split {doc['split_version']} is {doc['status']}: "
                         + "; ".join(f["detail"] for f in doc["findings"][:3]))
    d = split_dir(root, doc["split_version"])
    path = os.path.join(d, "split_manifest.json")
    if os.path.exists(path):
        with io.open(path, encoding="utf-8") as fh:
            old = json.load(fh)
        if old.get("content_sha256") != doc["content_sha256"]:
            raise S.Conflict("this split version is already frozen with different content")
        return {"path": path, "status": "ALREADY_FROZEN_IDENTICAL",
                "content_sha256": doc["content_sha256"]}
    os.makedirs(d, exist_ok=True)
    with io.open(path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(doc, fh, indent=1, sort_keys=True, ensure_ascii=False)
    return {"path": path, "status": "FROZEN", "content_sha256": doc["content_sha256"]}


def frozen_splits(root: str) -> List[Dict[str, Any]]:
    out = []
    base = os.path.join(root, "splits")
    if not os.path.isdir(base):
        return out
    for v in sorted(os.listdir(base)):
        p = os.path.join(base, v, "split_manifest.json")
        if os.path.exists(p):
            with io.open(p, encoding="utf-8") as fh:
                doc = json.load(fh)
            want = S.sha256_obj({k: x for k, x in doc.items() if k != "content_sha256"})
            out.append({"path": p, "split_version": doc.get("split_version"),
                        "status": doc.get("status"), "intact": want == doc.get("content_sha256"),
                        "benchmark_version": doc.get("benchmark_version")})
    return out
