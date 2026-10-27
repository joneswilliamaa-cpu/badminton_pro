"""
Identity ground truth: the operator command line (brief section 32).

    python scripts/identity_gt.py <command> [options]

Root of trust: whoever runs this on the server host. Admin and reviewer commands take a token
from the environment variable IDENTITY_GT_TOKEN or from --token-file, never from a command-line
argument (arguments end up in shell history and process lists).

  audit                    re-check the audit report and the static isolation properties
  freeze-manifest          build a benchmark manifest from tracker output and freeze it
  issue-admin-token        bootstrap: an ADMIN token for a registry reviewer with the admin scope
  init-session             register the frozen manifest and create a session for one video
  assign                   assign PRIMARY_A / PRIMARY_B / ADJUDICATOR, print their token once
  reissue-token | revoke-token | revoke-assignment | invalidate
  status                   admin view of sessions
  start | lock             a reviewer's own commands (their token)
  agreement                agreement of a session whose two reviews are locked
  start-adjudication       compute disagreements, open adjudication
  freeze                   freeze the final ground truth (re-run = verify)
  sha256 | verify          print / reproduce the ground-truth hash
  export                   the final ground truth of a FROZEN session
  split                    build (and with --freeze, freeze) the DEVELOPMENT / FINAL split
  readiness                write reports/IDENTITY_GT_READINESS.md
  serve-api                the JSON API on 127.0.0.1

Environment: IDENTITY_GT_ROOT (default artifacts/identity_ground_truth) and
IDENTITY_GT_REGISTRY (default config/reviewer_registry.json). The readiness report counts only
the default store and the real registry.
"""
from __future__ import annotations

import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.identity_gt import manifest as MF                               # noqa: E402
from src.identity_gt import schema as S                                  # noqa: E402
from src.identity_gt import split as SP                                  # noqa: E402
from src.identity_gt.service import IdentityGTService                    # noqa: E402

BENCH = os.path.join(ROOT, "outputs", "player_identity_benchmark")
PERCEPTION = os.path.join(BENCH, "perception")
SELECTION = os.path.join(BENCH, "persistent_selection.json")

PILOT_VERSION = "identity-gt-pilot-2"
BENCHMARK_VERSION = "identity-gt-benchmark-2"
DATASET_VERSION = "identity-gt-dataset-1"
SPLIT_VERSION = "identity-gt-split-1"

COMPILATION_BASIS = ("highlights compilation: rallies from several matches, so more than four "
                     "people can appear; 8 PLAYER labels offered")
DOUBLES_BASIS = "one mixed-doubles match: 4 players"
# The clips earlier phases designated for HUMAN labelling (V4 label packets), their split, and
# how many PLAYER labels each offers.
BENCHMARK_CLIPS = {
    "v4_dev_compilation_120": {"split": SP.DEVELOPMENT, "player_label_count": 8,
                               "basis": COMPILATION_BASIS},
    "v4_val_ashith_140": {"split": SP.DEVELOPMENT, "player_label_count": 4,
                          "basis": DOUBLES_BASIS},
    "v4_test_compilation_900": {"split": SP.FINAL_EVALUATION, "player_label_count": 8,
                                "basis": COMPILATION_BASIS},
}
PILOT = {"clip": "v4_dev_compilation_120", "max_items": 10}
# clips identity arms already saw: checked for leakage against the final split
EXPOSED_SOURCES = {
    "upload_85833c4c32": os.path.join(ROOT, "outputs", "uploads",
                                      "f274affa4d4f35b1f88e3d781189aefc.mp4"),
    "heldout_compilation_560": os.path.join(ROOT, "outputs", "uploads",
                                            "f274affa4d4f35b1f88e3d781189aefc.mp4"),
    "heldout_ashith_1000": r"C:\Users\Welcome\Downloads\s Ashith & Amrutha - ALL INDIA SENIOR "
                           r"RANKING TOURNAMENT.mp4",
    "upload_acde4ff912": os.path.join(ROOT, "outputs", "uploads",
                                      "8a92b8d4b56845d4c996317c43d102ae.mp4"),
    "upload_0e46ae10d1": r"C:\Users\Welcome\Desktop\WhatsApp Video 2026-08-25 at 10.04.04.mp4",
    "video5_s0": r"C:\Users\Welcome\Downloads\Lin Dan Vs. Lee Chong Wei - best rallies and "
                 r"highlights from Asian Championship - Trim.mp4",
}


def svc() -> IdentityGTService:
    return IdentityGTService()


def token(args) -> str:
    if getattr(args, "token_file", None):
        with open(args.token_file, encoding="utf-8") as fh:
            return fh.read().strip()
    t = os.environ.get("IDENTITY_GT_TOKEN")
    if not t:
        raise SystemExit("set IDENTITY_GT_TOKEN or pass --token-file")
    return t


def out(obj) -> None:
    print(json.dumps(obj, indent=1, ensure_ascii=False, default=str))


def clip_spec(clip: str, count: int, basis: str, max_items=None) -> dict:
    meta = os.path.join(PERCEPTION, f"{clip}.meta.json")
    with open(meta, encoding="utf-8") as fh:
        pm = json.load(fh)
    video = pm["video"] if os.path.isabs(pm["video"]) else os.path.join(ROOT, pm["video"])
    return {"video_id": clip, "perception_jsonl": os.path.join(PERCEPTION, f"{clip}.jsonl"),
            "video_path": video, "player_label_count": count, "player_label_basis": basis,
            "max_items": max_items}


# ------------------------------------------------------------------------------ commands
def cmd_audit(args) -> int:
    from src.identity_gt import readiness as RD
    res = RD.audit_check()
    out(res)
    return 0 if res["passed"] else 1


def cmd_freeze_manifest(args) -> int:
    s = svc()
    if args.which == "pilot":
        specs = [clip_spec(PILOT["clip"], BENCHMARK_CLIPS[PILOT["clip"]]["player_label_count"],
                           BENCHMARK_CLIPS[PILOT["clip"]]["basis"], PILOT["max_items"])]
        version, purpose = PILOT_VERSION, ("PILOT: a small controlled run of the two-reviewer "
                                           "process on a DEVELOPMENT clip; never evaluation "
                                           "data")
    else:
        specs = [clip_spec(c, v["player_label_count"], v["basis"])
                 for c, v in BENCHMARK_CLIPS.items()]
        version, purpose = BENCHMARK_VERSION, ("identity benchmark: the clips earlier phases "
                                               "designated for human labelling")
    m = MF.build_manifest(version, DATASET_VERSION, specs, decode=True, purpose=purpose)
    summary = {v["video_id"]: {"items": len(v["items"]),
                               "eligible": v["eligible_segments"],
                               "excluded_short": v["excluded_short_segments"],
                               "frames_failing_decode": sum(
                                   1 for it in v["items"] for r in it["representative_frames"]
                                   if r.get("decode_failed"))}
               for v in m["videos"]}
    if args.dry_run:
        out({"benchmark_version": version, "dry_run": True, "videos": summary})
        return 0
    res = MF.freeze_manifest(m, s.root)
    out(dict(res, benchmark_version=version, videos=summary))
    return 0


def cmd_issue_admin_token(args) -> int:
    res = svc().issue_admin_token(args.reviewer_id, args.operator)
    print("ADMIN token (shown once; store it in a file only you can read):")
    out(res)
    return 0


def _manifest_path(s, version) -> str:
    return os.path.join(MF.manifest_dir(s.root, version), "manifest.json")


def cmd_init_session(args) -> int:
    s, t = svc(), token(args)
    reg = s.register_manifest(t, _manifest_path(s, args.benchmark_version))
    res = s.create_session(t, reg["manifest_id"], args.video_id)
    out(dict(res, manifest=reg))
    return 0


def cmd_assign(args) -> int:
    res = svc().assign(token(args), args.session, args.reviewer_id, args.role)
    print(f"{args.role} token for {args.reviewer_id} (shown once; give it to them privately):")
    out(res)
    return 0


def cmd_reissue(args) -> int:
    out(svc().reissue_token(token(args), args.assignment))
    return 0


def cmd_revoke_token(args) -> int:
    out(svc().revoke_token(token(args), args.token_id, args.reason))
    return 0


def cmd_revoke_assignment(args) -> int:
    out(svc().revoke_assignment(token(args), args.assignment, args.reason))
    return 0


def cmd_invalidate(args) -> int:
    out(svc().invalidate(token(args), args.session, args.reason))
    return 0


def cmd_status(args) -> int:
    s, t = svc(), token(args)
    out(s.session(t, args.session) if args.session else s.sessions(t))
    return 0


def cmd_start(args) -> int:
    out(svc().start(token(args)))
    return 0


def cmd_lock(args) -> int:
    if not args.confirm:
        raise SystemExit("locking is final: pass --confirm")
    out(svc().lock(token(args), confirm=True))
    return 0


def cmd_agreement(args) -> int:
    out(svc().agreement(token(args), args.session))
    return 0


def cmd_start_adjudication(args) -> int:
    res = svc().start_adjudication(token(args), args.session)
    res.pop("report", None)
    out(res)
    return 0


def cmd_freeze(args) -> int:
    out(svc().freeze(token(args), args.session, args.gt_version))
    return 0


def cmd_sha256(args) -> int:
    s, t = svc(), token(args)
    v = s.verify(t, args.session)
    gt = os.path.join(v["directory"], "identity_ground_truth.json")
    out({"ground_truth_hash": v["ground_truth_hash"],
         "sha256_of_identity_ground_truth_json": S.sha256_file(gt)})
    return 0


def cmd_verify(args) -> int:
    v = svc().verify(token(args), args.session)
    out(v)
    return 0 if v["reproduced"] else 1


def cmd_export(args) -> int:
    res = svc().export_final(token(args), args.session)
    with open(args.out, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(S.canonical_json(res["document"]))
    out({"written": args.out, "ground_truth_hash": res["ground_truth_hash"]})
    return 0


def cmd_split(args) -> int:
    s = svc()
    exposure = SP.identity_exposure(SELECTION)
    clips = [{"clip": c, "split": v["split"],
              "source_video": clip_spec(c, 1, "")["video_path"]}
             for c, v in BENCHMARK_CLIPS.items()]
    clips += [{"clip": c, "split": None, "source_video": p} for c, p in EXPOSED_SOURCES.items()
              if os.path.exists(p)]
    declared = None
    if args.declared_groups:
        with open(args.declared_groups, encoding="utf-8") as fh:
            declared = json.load(fh)
    doc = SP.build_split(args.split_version, args.benchmark_version, clips, exposure,
                         declared, registry_path=s.registry_path)
    path = SP.write_candidate(doc, s.root)
    res = {"candidate": path, "status": doc["status"], "findings": doc["findings"]}
    if args.freeze:
        res["freeze"] = SP.freeze_split(doc, s.root)
    out(res)
    return 0 if doc["status"] == SP.CLEAN else 2


def cmd_readiness(args) -> int:
    from src.identity_gt import readiness as RD
    res = RD.write_report(benchmark_version=args.benchmark_version)
    print(res["status"])
    for g in res["gates"]:
        print(f"  [{g['status']}] {g['id']} {g['gate']}")
    return 0


def cmd_serve_api(args) -> int:
    from src.identity_gt import api as API
    API.serve(svc(), port=args.port)
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)

    def add(name, fn, tok=False):
        p = sub.add_parser(name)
        p.set_defaults(fn=fn)
        if tok:
            p.add_argument("--token-file")
        return p

    add("audit", cmd_audit)
    p = add("freeze-manifest", cmd_freeze_manifest)
    p.add_argument("which", choices=("pilot", "benchmark"))
    p.add_argument("--dry-run", action="store_true")
    p = add("issue-admin-token", cmd_issue_admin_token)
    p.add_argument("--reviewer-id", required=True)
    p.add_argument("--operator", required=True)
    p = add("init-session", cmd_init_session, True)
    p.add_argument("--benchmark-version", required=True)
    p.add_argument("--video-id", required=True)
    p = add("assign", cmd_assign, True)
    p.add_argument("--session", required=True)
    p.add_argument("--role", required=True, choices=S.ASSIGNABLE_ROLES)
    p.add_argument("--reviewer-id", required=True)
    p = add("reissue-token", cmd_reissue, True)
    p.add_argument("--assignment", required=True)
    p = add("revoke-token", cmd_revoke_token, True)
    p.add_argument("--token-id", required=True)
    p.add_argument("--reason", required=True)
    p = add("revoke-assignment", cmd_revoke_assignment, True)
    p.add_argument("--assignment", required=True)
    p.add_argument("--reason", required=True)
    p = add("invalidate", cmd_invalidate, True)
    p.add_argument("--session", required=True)
    p.add_argument("--reason", required=True)
    p = add("status", cmd_status, True)
    p.add_argument("--session")
    add("start", cmd_start, True)
    p = add("lock", cmd_lock, True)
    p.add_argument("--confirm", action="store_true")
    for name, fn in (("agreement", cmd_agreement), ("start-adjudication",
                                                    cmd_start_adjudication),
                     ("sha256", cmd_sha256), ("verify", cmd_verify)):
        p = add(name, fn, True)
        p.add_argument("--session", required=True)
    p = add("freeze", cmd_freeze, True)
    p.add_argument("--session", required=True)
    p.add_argument("--gt-version", required=True)
    p = add("export", cmd_export, True)
    p.add_argument("--session", required=True)
    p.add_argument("--out", required=True)
    p = add("split", cmd_split)
    p.add_argument("--split-version", default=SPLIT_VERSION)
    p.add_argument("--benchmark-version", default=BENCHMARK_VERSION)
    p.add_argument("--declared-groups")
    p.add_argument("--freeze", action="store_true")
    p = add("readiness", cmd_readiness)
    p.add_argument("--benchmark-version", default=BENCHMARK_VERSION)
    p = add("serve-api", cmd_serve_api)
    p.add_argument("--port", type=int, default=8535)
    args = ap.parse_args(argv)
    try:
        return args.fn(args)
    except S.IdentityGTError as exc:
        print(f"REFUSED ({exc.code}): {exc}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
