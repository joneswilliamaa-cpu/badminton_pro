"""
Four-player stroke training readiness, from what is on disk. Reads only; trains nothing.

    python scripts/four_player_training_readiness.py                print the decision
    python scripts/four_player_training_readiness.py --run-label NAME    ... also save
            inventory.json, eligibility.json and training_readiness.json under
            outputs/stroke_classification/four_player/runs/NAME/ (a new folder; an existing
            one is refused, so an earlier run's evidence is never overwritten)
    python scripts/four_player_training_readiness.py --write        the same three files directly
            under outputs/stroke_classification/four_player/ - refused when they already exist
    python scripts/four_player_training_readiness.py --extra-root LABEL=DIR
            also inventory DIR (for example an audit clone); only LABEL is written, never DIR
    python scripts/four_player_training_readiness.py --check        exit 3 when blocked

1. inventory of the two external sources (Drone_BD_ControlArea, Badminton hit detection) in the
   approved dataset locations: every matching file, hashed; per-task eligibility;
2. the other locally held doubles sources, re-read live (S2, BFMD doubles, FineBadminton-20K);
3. the project's OWN records: the footage-rights registry and review log, the consent and
   rights declarations, and - when one exists - the labelled-data manifest
   (config/doubles_stroke_evaluation_manifest.json) with its sessions' rights, contact frames,
   hitter boxes, stroke labels and partitions;
4. the owner's taxonomy (config/doubles_stroke_taxonomy.json, when one exists) and acceptance
   criteria;
5. the eight gates and the training decision.

Nothing is fetched, extracted, loaded or executed, and nothing is trained: with every gate
passed the answer is still "prerequisites met, owner approval required". No player name,
absolute path or annotation row is written: counts and pseudonymous references only.
"""
from __future__ import annotations

import collections
import datetime
import json
import os
import platform
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.stroke_doubles import acceptance as AC                          # noqa: E402
from src.stroke_doubles import data_inventory as DI                      # noqa: E402
from src.stroke_doubles import doubles_datasets as DD                    # noqa: E402
from src.stroke_doubles import s2_dataset as S2                          # noqa: E402
from src.stroke_doubles import training_readiness as TR                  # noqa: E402
from src.stroke_temporal import governance as GV                         # noqa: E402
from src.stroke_temporal import rights_review as RR                      # noqa: E402

OUT_DIR = os.path.join(ROOT, "outputs", "stroke_classification", "four_player")
BFMD_RIGHTS = os.path.join(ROOT, "reports", "bfmd_rights_assessment.json")
_CFG = os.path.join(ROOT, "config")
# Where each record lives. The manifest path is the one the manifest template names; the
# taxonomy path is where an owner-approved four-player taxonomy would be recorded (none exists).
PATHS = {"manifest": os.path.join(_CFG, "doubles_stroke_evaluation_manifest.json"),
         "taxonomy": os.path.join(_CFG, "doubles_stroke_taxonomy.json"),
         "acceptance_criteria": AC.PATH,
         "rights_reviews": RR.LEDGER_PATH, "reviewers": GV.REGISTRY_PATH,
         "ledger": GV.LEDGER_PATH,
         "rights_registry": os.path.join(_CFG, "stroke_video_rights_registry.json"),
         "consent": os.path.join(_CFG, "first_party_recording_consent.json"),
         "rights_declarations": os.path.join(_CFG, "footage_rights_declaration.json")}
OUTPUT_NAMES = ("inventory.json", "eligibility.json", "training_readiness.json")


def _task(status, reason, evidence):
    return {"status": status, "reason": reason, "evidence": evidence}


def _gate_reasons(fn, *args):
    try:
        fn(*args)
        return []
    except PermissionError as exc:
        return str(exc).split(": ", 1)[-1].split(", ")


def s2_source():
    """S2: hitter A-D and a stroke type on every shot, but no video and no licence."""
    ver = S2.verify_source(S2.default_path())
    if not ver["ok"]:
        gone = _task(DI.MISSING_DATA, "PINNED_CLONE_NOT_AVAILABLE", ver.get("problems"))
        return {"available": False, "tasks": {t: gone for t in DI.TASKS}, "candidates": [],
                "units": []}
    S2.require_use("inspect")
    ds = S2.load(S2.default_path())
    rep = S2.validate(ds)
    events = S2.to_events(ds)
    cands = [{"event_id": "%s:%s:%s" % (e["match_ref"], e["rally_key"], e["ball_round"]),
              "source": "S2", "match_id": e["match_ref"], "rally_id": e["rally_key"],
              "frame": e["frame_index"], "frame_scope": "MATCH", "fps": e["fps_declared"],
              "hit": {"provenance": "OBSERVED", "contact_frame_validated": False,
                      "timing_uncertainty_frames": None},
              "hitter": {"kind": "TRACK_VERIFIED" if e["track_id"] is not None
                         else "DATASET_IDENTITY_UNMAPPED", "provenance": "HUMAN"},
              "stroke": {"status": "LABELLED" if e["stroke_source_label"] else None,
                         "label": e["stroke_source_label"], "taxonomy": "s2_native"}}
             for e in events]
    units = [{"match_id": m["match_ref"], "players": sorted(m["players"].values()),
              "video_sha256": None, "events": len(m["shots"])} for m in ds["matches"]]
    groups = TR.independent_groups(units)
    train_gate = _gate_reasons(S2.require_use, "train")
    no_video = _task(DI.MISSING_DATA, "NO_VIDEO_HELD",
                     {"videos": 0, "note": "annotations only; the source videos are broadcast "
                                           "matches not in the dataset"})
    return {
        "available": True, "commit": ver.get("commit"),
        "counts": {"matches": rep["totals"]["matches"], "videos": 0,
                   "rallies": rep["totals"]["rallies"], "hit_events": rep["totals"]["shots"],
                   "individual_hitter_identities": sum(rep["hitter_distribution"].values()),
                   "stroke_class_labels": sum(rep["class_distribution"].values()),
                   "stroke_classes": len(rep["class_distribution"]),
                   "independent_player_groups": len(groups["groups"])},
        "tasks": {
            "perception": no_video, "hit_timing": no_video,
            "stroke_training": _task(DI.INELIGIBLE, "LABELS_EXIST_BUT_CANNOT_BE_USED", {
                "use_gate": train_gate, "videos": 0,
                "hit_frame": "shot start, not a validated contact frame",
                "hitter": "per-match letters, not mapped to runtime tracks (no video)",
                "independent_player_groups": "%d of the %d a three-way split needs" % (
                    len(groups["groups"]), TR.MIN_INDEPENDENT_GROUPS)})},
        "candidates": cands, "units": units, "groups": groups}


def bfmd_source():
    """BFMD doubles: hit moments with local video, no hitter and no stroke."""
    b = DD.bfmd_doubles(probe_video=False)
    if not b.get("available"):
        gone = _task(DI.MISSING_DATA, "NOT_HELD_LOCALLY", b.get("why_zero"))
        return {"available": False, "tasks": {t: gone for t in DI.TASKS}}
    t = b["totals"]
    try:
        with open(BFMD_RIGHTS, encoding="utf-8") as fh:
            rights = json.load(fh).get("final_status")
    except (OSError, ValueError):
        rights = "NO_RIGHTS_RECORD_FOUND"
    groups = DD.bfmd_doubles_groups()["groups"]
    return {
        "available": True,
        "counts": {"matches": t["doubles_matches"], "videos": t["videos_present"],
                   "rallies": t["rallies"], "hit_events": t["hits"],
                   "individual_hitter_identities": t["events_with_four_player_hitter_identity"],
                   "stroke_class_labels": t["events_with_stroke_label"],
                   "hits_outside_any_rally": t["hits_outside_any_rally"],
                   "hits_inside_a_replay_interval": t["hits_inside_a_replay_interval"],
                   "duplicate_hit_frames": t["duplicate_hit_frames"],
                   "independent_team_groups": len(groups)},
        "recorded_rights_status": rights,
        "tasks": {
            "perception": _task(DI.INELIGIBLE, "NO_PLAYER_BOX_OR_POSE_LAYER_FOR_DOUBLES",
                                {"videos": t["videos_present"], "player_annotations": 0}),
            "hit_timing": _task(DI.INELIGIBLE, "RIGHTS_RECORD_BLOCKS_USE:%s" % rights,
                                {"technically_sufficient": True, "hit_events": t["hits"],
                                 "videos": t["videos_present"]}),
            "stroke_training": _task(DI.INELIGIBLE, "NO_STROKE_AND_NO_HITTER_LABELS",
                                     {"stroke_class_labels": t["events_with_stroke_label"],
                                      "individual_hitter_identities":
                                          t["events_with_four_player_hitter_identity"]})}}


def fb_source():
    """FineBadminton-20K: singles only."""
    f = DD.finebadminton(probe_video=False)
    if not f.get("available"):
        gone = _task(DI.MISSING_DATA, "NOT_HELD_LOCALLY", None)
        return {"available": False, "tasks": {t: gone for t in DI.TASKS}}
    t = f["totals"]
    singles = _task(DI.INELIGIBLE, "SINGLES_ONLY_NOT_FOUR_PLAYER", {"formats": t["formats"]})
    return {"available": True,
            "counts": {"annotation_files": t["annotation_files"],
                       "videos": t["videos_present_locally"], "rallies": t["rallies"],
                       "hit_events": t["hits"],
                       "individual_hitter_identities":
                           t["events_with_four_player_hitter_identity"],
                       "doubles_matches": 0},
            "tasks": {t_: singles for t_ in DI.TASKS}}


def structural_reasons(cands):
    """Why each candidate would be refused even if its OWN label set were the target - a
    diagnostic count; no taxonomy is approved by computing it."""
    labels = sorted({c["stroke"]["label"] for c in cands if c["stroke"]["label"]})
    native = {"id": "s2_native", "labels": labels}
    counts = collections.Counter()
    refused = 0
    for c in cands:
        r = TR.screen_event(c, native)["reasons"]
        refused += bool(r)
        counts.update(x.split(":")[0] for x in r)
    return {"candidates": len(cands), "refused": refused,
            "reasons": dict(sorted(counts.items()))}


def environment():
    from importlib import metadata
    out = {"python": platform.python_version(), "platform": platform.system()}
    for pkg in ("numpy", "torch", "opencv-python", "opencv-python-headless"):
        try:
            out[pkg] = metadata.version(pkg)
        except metadata.PackageNotFoundError:
            out[pkg] = None
    return out


def _json(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def footage_records(paths):
    """What the project's own records say about footage it may use. Counts only: a record's
    file names, people and paths are never copied out."""
    reg = _json(paths["rights_registry"])
    videos = reg.get("videos") if isinstance(reg, dict) and isinstance(reg.get("videos"), list) \
        else []
    states = collections.Counter(str(v.get("final_rights_status")) for v in videos
                                 if isinstance(v, dict))
    consent, decl = _json(paths["consent"]), _json(paths["rights_declarations"])

    def entries(doc):
        return len(doc.get("declarations") or []) if isinstance(doc, dict) else None
    return {"rights_registry": {"present": reg is not None, "videos": len(videos),
                                "by_state": dict(sorted(states.items())),
                                "rights_cleared": states.get("RIGHTS_CLEARED", 0)},
            "first_party_consent_declarations": entries(consent),
            "footage_rights_declarations": entries(decl),
            "rights_review_log": TR.rights_evidence(paths["rights_reviews"])}


def project_data(paths):
    """The project's labelled-data manifest and the owner's taxonomy, when they exist."""
    taxonomy = _json(paths["taxonomy"]) if os.path.isfile(paths["taxonomy"]) else None
    if not os.path.isfile(paths["manifest"]):
        return taxonomy, TR.manifest_readiness(None, None, taxonomy)
    manifest = _json(paths["manifest"])
    if not isinstance(manifest, dict):
        return taxonomy, {"present": True, "valid": False, "problems": ["MANIFEST_UNREADABLE"],
                          "problem_count": 1}
    reviews = RR.RightsReviews(paths["rights_reviews"], paths["reviewers"], paths["ledger"])
    return taxonomy, TR.manifest_readiness(manifest, reviews, taxonomy)


def assess(paths, external_eligibility, s2, other):
    """Gates and decision from the evidence. `external_eligibility`: the inventory's per-source
    eligibility; `s2`: s2_source()'s result; `other`: the other local sources' task statuses."""
    taxonomy, m = project_data(paths)
    acc = AC.load(paths["acceptance_criteria"])
    acc_state = AC.state(acc)
    acc_missing = AC.missing_owner_values(acc) if isinstance(acc, dict) else ["CRITERIA_FILE"]
    rights = TR.rights_evidence(paths["rights_reviews"])
    gates = TR.gates(m, taxonomy, acc_state, acc_missing)
    passed = {g["gate"]: g["passed"] for g in gates}
    cands = s2.get("candidates") or []
    if m.get("present") and m.get("valid"):
        labelled = all(passed[g] for g in TR.GATES[:4])
        project = _task("ELIGIBLE_FOR_STROKE_TRAINING" if labelled else DI.INELIGIBLE,
                        "PROJECT_MANIFEST", m["events"])
        screening = {**m["screening"], "source": "project_manifest"}
        split = {"ok": not m["split_problems"], "problems": m["split_problems"],
                 "source": "project_manifest"}
    else:
        project = _task(DI.INELIGIBLE if m.get("present") else DI.MISSING_DATA,
                        "PROJECT_MANIFEST_INVALID" if m.get("present")
                        else "NO_PROJECT_MANIFEST", m.get("problems"))
        scr = TR.screen(cands, taxonomy)          # the only labelled events on disk: S2's
        screening = {"status": scr["status"], "candidates": scr["candidates"],
                     "accepted": len(scr["accepted"]), "source": "s2",
                     "exclusion_counts": scr["exclusion_counts"]}
        units = s2.get("units") or []
        groups = TR.independent_groups(units) if units else {"groups": []}
        n = len(groups.get("groups") or [])
        split = {"ok": False, "groups": n, "player_overlap": groups.get("player_overlap"),
                 "source": "s2", "problems": [
                     "TOO_FEW_INDEPENDENT_GROUPS:%d_OF_%d" % (n, TR.MIN_INDEPENDENT_GROUPS)
                     if n < TR.MIN_INDEPENDENT_GROUPS else "NO_SPLIT_PLANNED"]}
    every = {**external_eligibility, **other,
             "project_manifest": {"tasks": {"stroke_training": project}}}
    decision = TR.decision(eligibility=every, screening=screening, split=split,
                           acceptance_state=acc_state, acceptance_missing=acc_missing,
                           taxonomy=taxonomy, rights=rights)
    if all(passed.values()) != (decision["status"] == TR.PREREQUISITES_MET):
        decision = {**decision, "status": TR.BLOCKED, "blockers": decision["blockers"] + [
            {"code": "GATES_AND_DECISION_DISAGREE", "evidence": passed}]}     # fail closed
    return {"footage_records": footage_records(paths), "project_manifest": m,
            "target_taxonomy": {"defined": taxonomy is not None,
                                "problems": TR.taxonomy_problems(taxonomy)},
            "gates": gates, "screening": screening, "split": split,
            "acceptance_criteria": {"state": acc_state,
                                    "owner_values_missing": len(acc_missing)},
            "rights_log": rights, "decision": decision,
            "baseline_experiment": {"run": False, "reason": (
                "GATES_FAILED" if decision["status"] == TR.BLOCKED else
                "PREREQUISITES_MET_BUT_THIS_SCRIPT_NEVER_TRAINS")}}


def build(extra_roots=None, paths=None):
    paths = {**PATHS, **(paths or {})}
    roots = {**DI.approved_roots(), **(extra_roots or {})}
    inv = DI.inventory(roots)
    s2, bfmd, fb = s2_source(), bfmd_source(), fb_source()
    other = {"s2": {k: v for k, v in s2.items() if k not in ("candidates", "units")},
             "bfmd_doubles": bfmd, "finebadminton_20k": fb}
    a = assess(paths, inv["eligibility"], s2, other)
    cands = s2.get("candidates") or []
    a["screening"]["structural_reasons_s2"] = structural_reasons(cands) if cands else None
    readiness = {
        "version": TR.VERSION,
        "checked_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
        "environment": environment(),
        "inventory_content_sha256": inv["content_sha256"],
        "requested_sources": {s: {"data_files": v["data_files"],
                                 "tasks": {t: v["tasks"][t]["status"] for t in DI.TASKS}}
                             for s, v in inv["eligibility"].items()},
        "other_local_sources": other, **a}
    return inv, readiness


def save(docs, folder, fresh_folder):
    """Write the documents, never over an existing file. `fresh_folder`: the folder itself
    must not exist yet (a labelled run)."""
    if fresh_folder and os.path.exists(folder):
        raise FileExistsError("run folder already exists")
    clash = [n for n in docs if os.path.exists(os.path.join(folder, n))]
    if clash:
        raise FileExistsError("refusing to overwrite: %s" % ", ".join(sorted(clash)))
    os.makedirs(folder, exist_ok=True)
    for name, doc in docs.items():
        with open(os.path.join(folder, name), "w", encoding="utf-8", newline="\n") as fh:
            json.dump(doc, fh, indent=1, ensure_ascii=False)


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    extra, label = {}, None
    for i, a in enumerate(argv):
        if a == "--extra-root" and i + 1 < len(argv) and "=" in argv[i + 1]:
            name, path = argv[i + 1].split("=", 1)
            extra[name] = path
        if a == "--run-label":
            label = argv[i + 1] if i + 1 < len(argv) else ""
            if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", label):
                print(json.dumps({"error": "RUN_LABEL_INVALID"}))
                return 2
    inv, readiness = build(extra)
    if label is not None or "--write" in argv:
        docs = {"inventory.json": inv,
                "eligibility.json": {"version": DI.VERSION,
                                     "inventory_content_sha256": inv["content_sha256"],
                                     "requested_sources": inv["eligibility"],
                                     "other_local_sources": {
                                         k: {"tasks": v["tasks"], "counts": v.get("counts")}
                                         for k, v in readiness["other_local_sources"].items()}},
                "training_readiness.json": readiness}
        folder = os.path.join(OUT_DIR, "runs", label) if label is not None else OUT_DIR
        try:
            save(docs, folder, fresh_folder=label is not None)
        except FileExistsError as exc:
            print(json.dumps({"error": "NOT_SAVED", "reason": str(exc)}))
            return 2
    d = readiness["decision"]
    print(json.dumps({"searched": inv["searched"],
                      "requested_sources": readiness["requested_sources"],
                      "other_local_sources": {k: {t: v["tasks"][t]["status"] for t in DI.TASKS}
                                              for k, v in
                                              readiness["other_local_sources"].items()},
                      "footage_records": readiness["footage_records"],
                      "project_manifest_present": bool(readiness["project_manifest"].get(
                          "present")),
                      "gates": {g["gate"]: g["passed"] for g in readiness["gates"]},
                      "supervised_examples": d["supervised_examples"],
                      "decision": d["status"],
                      "blockers": [b["code"] for b in d["blockers"]],
                      "training_started": d["training_started"]}, indent=1))
    return 3 if ("--check" in argv and d["status"] == TR.BLOCKED) else 0


if __name__ == "__main__":
    raise SystemExit(main())
