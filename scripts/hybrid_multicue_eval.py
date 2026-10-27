"""
Multi-cue identity evaluation harness (reports/HYBRID_IDENTITY_MULTI_CUE_EVALUATION.md).

    python scripts/hybrid_multicue_eval.py extract  --provider qwen|easyocr [--clips ...]
    python scripts/hybrid_multicue_eval.py evaluate --provider qwen|easyocr

LABELS: every label here is MODEL-MADE (outputs/player_identity_benchmark/ground_truth: the
`annotator` field of each file), the clips are DEVELOPMENT footage, and the "user" in the
assisted arm is SIMULATED from those labels. This is engineering evidence, never release
evidence, and nothing here selects a threshold: the cue rules are the configured defaults,
fixed before this ran. The declared final-test clip is never read.

PROVIDERS: the jersey providers are LICENCE_VERIFIED_NOT_APPROVED, so they run with purpose
"benchmark" only (config/player_identity_jersey.yaml); reads are cached by crop content in the
V6 benchmark cache. Cue indexes are written to outputs/hybrid_identity/multicue/index/.

ARMS (same frozen data, same scoring code as scripts/hybrid_resolution_ablation.py)
  1 tracking_only        hybrid policy v4 automatic stage (no cue)
  2 number               + jersey-number proposals applied to crossings
  3 name                 + printed-name proposals
  4 shoes                + shoes only (shoes never decide: must equal arm 1)
  5 number_name          + number and name
  6 all_cues             + number, name and shoes (shoes may only contradict)
  7 all_cues_assisted_3  arm 6 + 3 simulated answers (the question loop)
  6r all_cues_roster_required   arm 6 with the production rule (verified roster required):
                         no roster exists, so it must equal arm 1
Arms 2-6 apply UNCALIBRATED cue proposals with the roster requirement off: a benchmark-only
measurement of what the cues could buy and cost; validation refuses both outside a benchmark.

PER CLIP AND ARM: IDF1 / IDP / IDR, coverage, false merges (same-team), false splits, identity
switches, fragmentation, unresolved share, wrong-person share, scenario breakdowns; per arm the
crossing proposals and their agreement with the model-made swap/continue category; cut-link
proposals and their agreement with the labels; identities flagged POSSIBLE_FALSE_MERGE versus
the scored false merges; OCR verdicts of name reads against the printed names recorded in the
labels (CORRECT / FALSE_RECOGNITION / MISREAD / UNVERIFIABLE); latency and memory.
"""
from __future__ import annotations

import argparse
import collections
import importlib.util
import json
import os
import re
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.identity.hybrid import config as HC                            # noqa: E402
from src.identity.hybrid import resolver as R                           # noqa: E402
from src.identity.hybrid.cues import common as C                        # noqa: E402
from src.identity.hybrid.cues import extract as X                       # noqa: E402

OUT_DIR = os.path.join(ROOT, "outputs", "hybrid_identity", "multicue")
IDX_DIR = os.path.join(OUT_DIR, "index")
PROVIDERS = {"qwen": "qwen3_vl_8b_ollama", "easyocr": "easyocr_en"}
EXTRACT_CFG = {"enabled": True, "jersey_number": {"enabled": True},
               "player_name": {"enabled": True}, "shoes": {"enabled": True},
               "budget": {"max_reads_per_track_segment": 8, "max_seconds_per_video": 3600.0}}


def _load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, "scripts",
                                                                     f"{name}.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ABL = _load("hybrid_resolution_ablation")
HBM, PB, B5, B6, BENCH = ABL.HBM, ABL.PB, ABL.B5, ABL.B6, ABL.BENCH
TB = _load("hybrid_trial_build")


def rss_mb():
    try:
        import psutil
        return round(psutil.Process().memory_info().rss / 2 ** 20, 1)
    except Exception:                                                     # noqa: BLE001
        return None


def index_path(clip, provider):
    return os.path.join(IDX_DIR, f"{clip}.{provider}.json")


def cmd_extract(provider: str, clips) -> int:
    os.makedirs(IDX_DIR, exist_ok=True)
    cfg = HC.multi_cue_config(dict(EXTRACT_CFG, text_provider=PROVIDERS[provider]), "benchmark")
    for name in clips:
        t0 = time.perf_counter()
        m, _ = B6.load(name)
        res = R.HybridIdentityResolver(ABL.cfg_of("H_v4"), PB.HB.raw_section())
        doc0, f0 = res.finalize(m, [])
        p, pst = X.provider_for(cfg, "benchmark")
        print(f"{name}: provider {pst.get('status')} {pst.get('why') or ''}", flush=True)
        events = res.crossing_events(name, doc0, f0)
        idx = X.extract(m, f0, PB.B51.video_of(name), cfg, provider=p, provider_status=pst,
                        purpose="benchmark", events=events)
        idx["clip"], idx["rss_mb_after"] = name, rss_mb()
        idx["wall_s"] = round(time.perf_counter() - t0, 1)
        with open(index_path(name, provider), "w", encoding="utf-8", newline="\n") as fh:
            json.dump(idx, fh)
        st = collections.Counter((r["cue"], r["state"]) for r in idx["reads"])
        print(f"  {idx['status']} keyframes {idx.get('counts')} reads {dict(st)} "
              f"timing {idx['timing']} wall {idx['wall_s']} s", flush=True)
    return 0


# ------------------------------------------------------------------ label helpers (MODEL-MADE)
def printed_names(gt) -> dict:
    out = {}
    for p, d in (gt.get("persons") or {}).items():
        ev = str(d.get("evidence") or "")
        m = re.search(r"([A-Z]{3,})\s+printed", ev) or re.search(r"printed\s+([A-Z][A-Z ]{2,})", ev)
        if m:
            out[p] = re.sub(r"[^A-Z]", "", m.group(1).split(" /")[0])
    return out


def ocr_verdicts(idx, tab, names):
    from src.identity import player_identity_v6_evidence as V6E
    out = collections.Counter()
    for r in idx.get("reads") or []:
        if r["cue"] != "player_name" or r["state"] != C.MEASURED:
            continue
        lab = tab.get((r["frame"], r["track_id"]))
        person = lab[0] if lab else None
        want = names.get(person)
        if want is None:
            out["UNVERIFIABLE"] += 1
            continue
        sim = V6E.name_similarity(r["value"], want) or 0.0
        if sim >= 0.70:
            out["CORRECT"] += 1
        elif any((V6E.name_similarity(r["value"], o) or 0) >= 0.70
                 for p, o in names.items() if p != person):
            out["FALSE_RECOGNITION"] += 1
        else:
            out["MISREAD"] += 1
    return dict(out)


def piece_person(tab, tid, s, e):
    c = collections.Counter(tab[(f, tid)][0] for f in range(s, e + 1)
                            if (f, tid) in tab and tab[(f, tid)][0])
    if not c:
        return None
    p, n = c.most_common(1)[0]
    return p if n / sum(c.values()) >= 0.9 else "MIXED"


class CueResolver(R.HybridIdentityResolver):
    """The resolver with a fixed cue argument (so the simulated question loop sees cues)."""

    def __init__(self, *a, cues=None, **k):
        super().__init__(*a, **k)
        self._cues = cues

    def resolve(self, *a, **k):
        k.setdefault("cues", self._cues)
        return super().resolve(*a, **k)


ARMS = {"number": ("jersey_number",), "name": ("player_name",), "shoes": ("shoes",),
        "number_name": ("jersey_number", "player_name"),
        "all_cues": ("jersey_number", "player_name", "shoes")}


def arm_cfg(cues_on, require_roster=False):
    over = {"enabled": True, "fusion": {"apply_to_crossings": True,
                                        "require_roster": require_roster}}
    for c in ("jersey_number", "player_name", "shoes"):
        over[c] = {"enabled": c in cues_on}
    return HC.multi_cue_config(over, "benchmark")


def run_clip(name, provider):
    meta = B5.CLIPS[name]
    m, _ = B6.load(name)
    gt = json.load(open(os.path.join(B5.GT_DIR, meta["gt"]), encoding="utf-8"))
    tab = BENCH.gt_table(gt, m)
    events_cut = B5.cut_events(m)
    person = HBM.user_person(tab)
    idx = json.load(open(index_path(name, provider), encoding="utf-8"))
    base_section = PB.HB.raw_section()
    hcfg = ABL.cfg_of("H_v4")
    res0 = R.HybridIdentityResolver(hcfg, base_section)
    base0 = res0.finalize(m, [])
    out = {"index": {"status": idx["status"], "counts": idx.get("counts"),
                     "timing": idx.get("timing"), "wall_s": idx.get("wall_s"),
                     "rss_mb_after": idx.get("rss_mb_after"),
                     "reads": dict(collections.Counter(f"{r['cue']}:{r['state']}"
                                                       for r in idx["reads"])),
                     "shoes": dict(collections.Counter(s["shoe"]["state"]
                                                       for s in idx["shoes"]))},
           "ocr_names_vs_labels": ocr_verdicts(idx, tab, printed_names(gt)),
           "arms": {}}

    def score(doc, dt):
        return PB.score_doc(name, doc, m, gt, tab, events_cut, meta, dt)

    t0 = time.perf_counter()
    doc = res0.resolve(m, video_id=name, base0=base0)
    out["arms"]["tracking_only"] = ABL.summarize(score(doc, time.perf_counter() - t0)[0],
                                                 ABL.own_rows(doc, tab))
    out["arms"]["tracking_only"]["decisions_sha256"] = doc["hybrid"]["decisions_sha256"]
    events = {e["event_id"]: e for e in doc["hybrid"].get("crossing_events") or []}
    for arm, cues_on in list(ARMS.items()) + [("all_cues_roster_required",
                                               ARMS["all_cues"])]:
        cfg = arm_cfg(cues_on, require_roster=arm.endswith("roster_required"))
        cues = {"index": idx, "cfg": cfg, "purpose": "benchmark", "roster": None}
        res = R.HybridIdentityResolver(hcfg, base_section)
        t0 = time.perf_counter()
        d = res.resolve(m, video_id=name, base0=base0, cues=cues)
        rec = ABL.summarize(score(d, time.perf_counter() - t0)[0], ABL.own_rows(d, tab))
        rec["decisions_sha256"] = d["hybrid"]["decisions_sha256"]
        mc = d["hybrid"].get("multi_cue") or {}
        props = []
        for eid, e in (mc.get("events") or {}).items():
            if e.get("proposal"):
                cat = TB.label_category_event(tab, events[eid]) if eid in events else None
                props.append({"event": eid, "proposal": e["proposal"], "status": e["status"],
                              "label_category": cat, "applied": eid in (mc.get("applied") or [])})
        agree = collections.Counter(
            "AGREES" if p["label_category"] == p["proposal"] else
            "UNLABELLED" if p["label_category"] in (None, "UNKNOWN") else "DISAGREES"
            for p in props if p["applied"])
        rec["cues"] = {"status": mc.get("status"), "applied": len(mc.get("applied") or []),
                       "proposals": props, "applied_vs_labels": dict(agree),
                       "event_reasons": dict(collections.Counter(
                           r for e in (mc.get("events") or {}).values()
                           for r in e.get("reasons") or [])),
                       "cut_links": len(mc.get("cut_links") or []),
                       "possible_false_merges": len(mc.get("identity_checks") or [])}
        if arm == "all_cues":
            E = None
            links = []
            for L in mc.get("cut_links") or []:
                def pp(x):
                    sid, rng = x.split("@")
                    s, e = (int(v) for v in rng.split("-"))
                    return piece_person(tab, int(sid[1:].split(".")[0]), s, e)
                a, b = pp(L["before"]), pp(L["after"])
                links.append("SAME" if a and a == b and a != "MIXED" else
                             "UNLABELLED" if not a or not b or "MIXED" in (a, b) else "DIFFERENT")
            rec["cues"]["cut_links_vs_labels"] = dict(collections.Counter(links))
            # would a link recover anything? (do the two pieces already share an identity?)
            pid_at = {}
            for dd in doc["hybrid"]["decisions"]:
                pid_at[(dd["track_segment_id"], dd["frame_start"], dd["frame_end"])] =                     dd.get("player_id")

            def pid_of(x):
                sid, rng = x.split("@")
                s_, e_ = (int(v) for v in rng.split("-"))
                hits = [p_ for (t_, a_, b_), p_ in pid_at.items()
                        if t_ == sid and a_ <= e_ and b_ >= s_ and p_]
                return hits[0] if len(set(hits)) == 1 else None
            rec["cues"]["cut_links_already_linked_by_resolver"] = sum(
                1 for L in mc.get("cut_links") or []
                if pid_of(L["before"]) and pid_of(L["before"]) == pid_of(L["after"]))
            rec["cues"]["crossing_sides_with_text"] = dict(collections.Counter(
                sum(k is not None for k in (e.get("keys") or {}).values())
                for e in (mc.get("events") or {}).values()))
            dg = mc.get("diagnostics") or []
            rec["cues"]["segments_with_measured_name"] = [
                sum(1 for x in dg if any(e.get("state") == C.MEASURED
                                         for e in x.get("player_name") or [])), len(dg)]
            rec["cues"]["segments_with_measured_shoes"] = [
                sum(1 for x in dg if any(e.get("state") == C.MEASURED
                                         for e in x.get("shoes") or [])), len(dg)]
            rec["cues"]["possible_false_merge_flags"] = [
                {"player_id": c_["player_id"], "keys": c_["keys"]}
                for c_ in mc.get("identity_checks") or []]
            # 7: the question loop on top of all cues
            cr = CueResolver(hcfg, base_section, cues=cues)
            t0 = time.perf_counter()
            d2, log, _st = HBM.simulate(cr, m, name, tab, person,
                                        int(hcfg["questions"]["max_per_video"]), hcfg, base0)
            r2, rows2 = score(d2, time.perf_counter() - t0)
            rr = ABL.summarize(r2, ABL.own_rows(d2, tab))
            rr["questions"] = {"asked": len(log), "by_kind": dict(collections.Counter(
                x["kind"] for x in log)), "answers": dict(collections.Counter(
                    x["answer"] for x in log))}
            out["arms"]["all_cues_assisted_3"] = rr
        out["arms"][arm] = rec
    out["production_rules_change_nothing"] = (
        out["arms"]["all_cues_roster_required"]["decisions_sha256"] ==
        out["arms"]["tracking_only"]["decisions_sha256"])
    return out


def cmd_evaluate(provider: str, clips) -> int:
    PB.HB.check_gt_frozen()
    assert HBM.FINAL_TEST not in clips, "the final test is never read"
    res = {"schema": "hybrid_multicue_eval/1", "measured_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
           "labels": "MODEL_MADE", "footage": "DEVELOPMENT", "simulated_user": True,
           "final_test_read": False, "provider": PROVIDERS[provider],
           "provider_approval": "LICENCE_VERIFIED_NOT_APPROVED (benchmark purpose only)",
           "code_fingerprint": HC.code_fingerprint(),
           "cue_rules": "configured defaults (src/identity/hybrid/config.py DEFAULTS.multi_cue), "
                        "fixed before this run; no threshold selected here", "clips": {}}
    out = os.path.join(OUT_DIR, f"evaluation_{provider}.json")
    for name in clips:
        if not os.path.exists(index_path(name, provider)):
            print(f"{name}: no cue index (run extract first)", flush=True)
            continue
        print(name, flush=True)
        res["clips"][name] = run_clip(name, provider)
        for arm, r in res["clips"][name]["arms"].items():
            q = (r.get("questions") or {}).get("asked")
            cu = r.get("cues") or {}
            print(f"  {arm:28s} IDF1 {r['IDF1']}  IDP {r['IDP']}  cov {r['coverage']}  "
                  f"FM {r['false_merges']} ({r['same_team_merges']})  FS {r['false_splits']}  "
                  f"applied {cu.get('applied')} vs labels {cu.get('applied_vs_labels')}  q {q}",
                  flush=True)
        with open(out, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(dict(res, status="PARTIAL"), fh, indent=1, default=str)
    with open(out, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(dict(res, status="COMPLETE"), fh, indent=1, default=str)
    print("written", out)
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=("extract", "evaluate"))
    ap.add_argument("--provider", choices=sorted(PROVIDERS), required=True)
    ap.add_argument("--clips", nargs="*")
    args = ap.parse_args(argv)
    clips = args.clips or [c for c in PB.LABELLED]
    if HBM.FINAL_TEST in clips:
        raise SystemExit("the final-test clip is never read")
    return cmd_extract(args.provider, clips) if args.cmd == "extract" else \
        cmd_evaluate(args.provider, clips)


if __name__ == "__main__":
    raise SystemExit(main())
