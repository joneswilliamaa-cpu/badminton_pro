"""
Isolation and rollback check for the hybrid identity real-user trial (run BEFORE inviting anyone).

    python scripts/hybrid_trial_isolation_check.py selftest
    python scripts/hybrid_trial_isolation_check.py snapshot --out <file>
    python scripts/hybrid_trial_isolation_check.py compare --before <file> [--after <file>]

`snapshot`/`compare` bracket anything done by hand (e.g. a session in the dashboard on 8502):
every file of the PRODUCTION identity data is hashed; any change is a FAIL. Files changed inside
the trial namespace are listed; files changed elsewhere (other processes on this machine) are
listed for attribution, not silently ignored.

`selftest` (writes outputs/hybrid_identity_trial/isolation_check.json):
  I1  snapshot the production identity data and the legacy identity output of 3 stored analyses
  I2  a complete trial session on the REAL trial configuration, store and item set, by a TEST
      principal (is_test, excluded from every analysis): consent, every item shown, answers of
      every kind incl. "I can't tell", a changed answer, finish; then the hash chains verify
  I3  the production data is byte-identical afterwards, every trial write is under the trial
      namespace, and the legacy identity output is byte-identical
  RB1 the shipped configuration is a production instance, rollout off: the analysis hook returns
      None and writes nothing; the dashboard's trial screen is not selected
  RB2 the analysis hook returns None on a trial instance (a trial process never hooks the
      analyses it launches)
  RB3 a production instance configured for hybrid runs as shadow (asking people is refused)
  RB4 a trial instance pointed at the production store (by store_dir or by the
      HYBRID_IDENTITY_ROOT override) is refused; a trial config with trial.enabled false cannot
      start a trial
  RB5 after the rollback the trial records are still intact (chains verify) and nothing in the
      production namespace refers to them
"""
from __future__ import annotations

import argparse
import copy
import glob
import hashlib
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

PROTECTED = ["config/player_identity.yaml", "config/player_identity_appearance_config.yaml",
             "config/player_identity_jersey.yaml", "config/player_identity_reid.yaml",
             "config/hybrid_identity.yaml", "config/reviewer_registry.json",
             "config/unified_pipeline.yaml", "outputs/player_names.json",
             "outputs/identity_confirmations/**", "outputs/identity_review/**",
             "outputs/analysis_pre_identity/**", "outputs/analysis/**",
             "outputs/identity_ground_truth/**", "artifacts/identity_ground_truth/**",
             "outputs/hybrid_identity/**"]
TRIAL_NS = "outputs/hybrid_identity_trial"
WATCH = ["outputs/**", "config/**", "artifacts/**"]
LEGACY_ANALYSES = ["upload_fbc41c248c", "upload_7e2d2e46f0", "upload_d77844af3d"]
TRIAL_CFG = "config/hybrid_identity.trial.yaml"
PROD_CFG = "config/hybrid_identity.yaml"


def _sha_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _files(patterns):
    out = set()
    for pat in patterns:
        for p in glob.glob(os.path.join(ROOT, pat), recursive=True):
            if os.path.isfile(p):
                out.add(os.path.relpath(p, ROOT).replace("\\", "/"))
    return out


def snapshot() -> dict:
    prot = {p: _sha_file(os.path.join(ROOT, p)) for p in sorted(_files(PROTECTED))}
    watch = {}
    for p in sorted(_files(WATCH)):
        if p in prot or p.startswith(TRIAL_NS + "/"):
            continue
        st = os.stat(os.path.join(ROOT, p))
        watch[p] = [st.st_size, st.st_mtime_ns]
    trial = {}
    for p in sorted(_files([TRIAL_NS + "/**"])):
        st = os.stat(os.path.join(ROOT, p))
        trial[p] = [st.st_size, st.st_mtime_ns]
    return {"at": time.strftime("%Y-%m-%dT%H:%M:%S"), "protected": prot, "watched": watch,
            "trial": trial}


def compare(a: dict, b: dict) -> dict:
    pa, pb = a["protected"], b["protected"]
    changed = sorted(k for k in set(pa) | set(pb) if pa.get(k) != pb.get(k))
    wa, wb = a["watched"], b["watched"]
    other = sorted(k for k in set(wa) | set(wb) if wa.get(k) != wb.get(k))
    ta, tb = a["trial"], b["trial"]
    trial = sorted(k for k in set(ta) | set(tb) if ta.get(k) != tb.get(k))
    return {"protected_files": len(pb), "protected_changed": changed,
            "trial_namespace_changed": trial, "other_changed_for_attribution": other,
            "verdict": "PASS" if not changed else "FAIL"}


# measured wall-clock runtimes, the only fields that differ between two runs of the same input
# (verified by diffing two runs): excluded from the identity comparison, nothing else is
VOLATILE = (("timing_seconds",), ("appearance_run", "total_seconds"), ("appearance_run", "decode_seconds"),
            ("appearance_run", "embed_seconds"))


def _strip_volatile(r: dict) -> dict:
    r = copy.deepcopy(r)
    for path in VOLATILE:
        d = r
        for k in path[:-1]:
            d = d.get(k) if isinstance(d, dict) else None
        if isinstance(d, dict):
            d.pop(path[-1], None)
    return r


def legacy_digests() -> dict:
    import yaml
    from src.components import player_identity as CPI
    from src.config_validation import resolve_player_identity_config
    with open(os.path.join(ROOT, "config", "unified_pipeline.yaml"), encoding="utf-8") as fh:
        ic = resolve_player_identity_config(yaml.safe_load(fh))
    out = {"mode": ic.get("mode")}
    for name in LEGACY_ANALYSES:
        with open(os.path.join(ROOT, "outputs", "analysis", f"{name}.json"),
                  encoding="utf-8") as fh:
            a = json.load(fh)
        r = _strip_volatile(CPI.resolve_jsonl(a["jsonl"], a.get("video"), ic))
        # non-vacuity: the compared content is a real resolution, not an emptied shell
        assert r.get("track_map") and r.get("mode") == "legacy", name
        out[name] = hashlib.sha256(json.dumps(r, sort_keys=True, default=str).encode()
                                   ).hexdigest()
        out[name + ".track_map_entries"] = len(r["track_map"])
    return out


def trial_session(cfg) -> dict:
    from src.identity.hybrid import questions as Q
    from src.identity.hybrid import service as HS
    from src.identity.hybrid import shadow as SH
    from src.identity.hybrid import trial as TR
    ts = TR.TrialService(cfg, HS.HybridIdentityService(cfg, SH.production_identity_section()))
    r = ts.register_participant("isolation_check (automated TEST principal)", is_test=True)
    tok = r["token"]
    ts.consent(tok, True)
    sid = ts.start_session(tok)
    n, kinds, rts = 0, {}, []
    while True:
        it = ts.next_item(tok, sid)
        if it is None:
            break
        again = ts.next_item(tok, sid)               # a Streamlit rerun: not a new showing
        assert again["item_id"] == it["item_id"]
        choices = [c["choice"] for c in it["choices"]]
        ch = choices[n % len(choices)]
        res = ts.answer(tok, sid, it["item_id"], ch, confidence=1 + n % 3)
        rts.append(res["response_ms"])
        kinds[it["kind"]] = kinds.get(it["kind"], 0) + 1
        n += 1
    first = ts.answered_items(tok, sid)[0]
    other = next(c for c in ts.items[first["item_id"]]["choices"] if c != first["choice"])
    ts.change_answer(tok, sid, first["item_id"], other)
    ts.finish(tok, sid)
    ev = [e for e in ts.export()["events"] if e["session_id"] == sid]
    return {"participant_id": r["participant_id"], "session_id": sid, "items_answered": n,
            "kinds": kinds, "cant_tell_answers": sum(1 for e in ev if e["kind"] == "ANSWER"
                                                     and e["choice"] == Q.NOT_SURE),
            "changes": sum(1 for e in ev if e["kind"] == "CHANGE"),
            "shown_events": sum(1 for e in ev if e["kind"] == "SHOWN"),
            "max_response_ms": max(rts) if rts else None,
            "chain_problems": ts.verify_chains(), "store": os.path.relpath(
                ts.store.path, ROOT).replace("\\", "/")}


def rollback_checks(trial_cfg) -> dict:
    from src.identity.hybrid import config as HC
    from src.identity.hybrid import shadow as SH
    from src.identity.hybrid import trial as TR
    out = {}
    analysis = json.load(open(os.path.join(ROOT, "outputs", "analysis",
                                           f"{LEGACY_ANALYSES[0]}.json"), encoding="utf-8"))
    prod = HC.load(os.path.join(ROOT, PROD_CFG))
    before = snapshot()
    hook = SH.after_identity(analysis, prod)
    after = snapshot()
    out["RB1"] = {"instance": prod["instance"], "effective_rollout": HC.effective_rollout(prod)[0],
                  "hook_returned": hook, "writes": compare(before, after)["protected_changed"]
                  + compare(before, after)["trial_namespace_changed"],
                  "trial_screen_selected": prod["instance"] == "trial"
                  and prod["trial"]["enabled"]}
    out["RB1"]["pass"] = (prod["instance"] == "production" and out["RB1"]["effective_rollout"]
                          == HC.OFF and hook is None and not out["RB1"]["writes"]
                          and not out["RB1"]["trial_screen_selected"])
    hook_t = SH.after_identity(analysis, trial_cfg)
    out["RB2"] = {"hook_returned": hook_t, "pass": hook_t is None}
    p2 = copy.deepcopy(prod)
    p2.update(enabled=True, rollout=HC.HYBRID)
    roll, why = HC.effective_rollout(HC.validate(p2))
    out["RB3"] = {"effective_rollout": roll, "why": why, "pass": roll == HC.SHADOW}
    refusals = {}
    t2 = copy.deepcopy(trial_cfg)
    t2["store_dir"] = HC.PRODUCTION_STORE_DIR
    try:
        HC.validate(t2)
        refusals["store_dir"] = "NOT REFUSED"
    except HC.HybridConfigError as exc:
        refusals["store_dir"] = f"refused: {exc}"
    os.environ["HYBRID_IDENTITY_ROOT"] = os.path.join(ROOT, HC.PRODUCTION_STORE_DIR)
    try:
        HC.store_root(trial_cfg)
        refusals["env_override"] = "NOT REFUSED"
    except HC.HybridConfigError as exc:
        refusals["env_override"] = f"refused: {exc}"
    finally:
        os.environ.pop("HYBRID_IDENTITY_ROOT", None)
    t3 = copy.deepcopy(trial_cfg)
    t3["trial"]["enabled"] = False
    try:
        TR.TrialService(t3, None)
        refusals["trial_disabled"] = "NOT REFUSED"
    except TR.TrialRefused as exc:
        refusals["trial_disabled"] = f"refused: {exc}"
    out["RB4"] = {"refusals": refusals,
                  "pass": all(v.startswith("refused") for v in refusals.values())}
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("snapshot")
    s.add_argument("--out", required=True)
    c = sub.add_parser("compare")
    c.add_argument("--before", required=True)
    c.add_argument("--after")
    sub.add_parser("selftest")
    args = ap.parse_args(argv)
    if args.cmd == "snapshot":
        with open(args.out, "w", encoding="utf-8") as fh:
            json.dump(snapshot(), fh, indent=1)
        print("written", args.out)
        return 0
    if args.cmd == "compare":
        a = json.load(open(args.before, encoding="utf-8"))
        b = json.load(open(args.after, encoding="utf-8")) if args.after else snapshot()
        r = compare(a, b)
        print(json.dumps(r, indent=1))
        return 0 if r["verdict"] == "PASS" else 1
    from src.identity.hybrid import config as HC
    from src.identity.hybrid import trial as TR
    trial_cfg = HC.load(os.path.join(ROOT, TRIAL_CFG))
    t0 = time.time()
    s0, l0 = snapshot(), legacy_digests()
    l0b = legacy_digests()                                 # determinism control
    sess = trial_session(trial_cfg)
    s1, l1 = snapshot(), legacy_digests()
    iso = compare(s0, s1)
    rb = rollback_checks(trial_cfg)
    ts = TR.TrialService(trial_cfg, _Dummy())
    rb["RB5"] = {"chain_problems": ts.verify_chains(),
                 "production_files_mentioning_trial": [
                     p for p in s1["protected"]
                     if p.endswith((".json", ".yaml", ".jsonl"))
                     and sess["session_id"] in open(os.path.join(ROOT, p), encoding="utf-8",
                                                    errors="replace").read()]}
    rb["RB5"]["pass"] = not rb["RB5"]["chain_problems"] and \
        not rb["RB5"]["production_files_mentioning_trial"]
    res = {"measured_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "seconds": round(time.time() - t0, 1),
           "code_fingerprint": HC.code_fingerprint(), "trial_config": TRIAL_CFG,
           "I1_protected_files": len(s0["protected"]), "I2_session": sess,
           "I3_isolation": iso, "I3_legacy_before": l0, "I3_legacy_after": l1,
           "I3_legacy_volatile_fields_excluded": [".".join(v) for v in VOLATILE],
           "I3_legacy_determinism_control": l0 == l0b,
           "I3_legacy_identical": l0 == l1, "rollback": rb}
    res["I2_pass"] = (not sess["chain_problems"] and sess["items_answered"] ==
                      len(json.load(open(TR._abs(trial_cfg["trial"]["manifest"]),
                                         encoding="utf-8"))["items"])
                      and sess["shown_events"] == sess["items_answered"]
                      and sess["cant_tell_answers"] > 0 and sess["changes"] == 1)
    res["I3_pass"] = iso["verdict"] == "PASS" and res["I3_legacy_identical"] and         res["I3_legacy_determinism_control"] and all(
        p.startswith(TRIAL_NS + "/") for p in iso["trial_namespace_changed"])
    res["verdict"] = "PASS" if res["I2_pass"] and res["I3_pass"] and all(
        v["pass"] for v in rb.values()) else "FAIL"
    out = os.path.join(ROOT, TRIAL_NS, "isolation_check.json")
    with open(out, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(res, fh, indent=1, default=str)
    print(json.dumps({k: v for k, v in res.items() if k not in ("I3_isolation",)}, indent=1,
                     default=str)[:6000])
    print("other files changed meanwhile (attribution):",
          iso["other_changed_for_attribution"][:20])
    print("written", out)
    return 0 if res["verdict"] == "PASS" else 1


class _Dummy:
    """verify_chains needs no hybrid service."""


if __name__ == "__main__":
    raise SystemExit(main())
