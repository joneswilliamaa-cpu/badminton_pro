"""
PHASE 5F - per-event rebuild + cross-source coverage invariants (brief section 21).

    .venv313/Scripts/python.exe tests/test_phase5f.py

Reads the real Phase 5F artifacts and audit document; mutation cases work on copies in a
scratch folder. Nothing real is written.
"""
from __future__ import annotations

import collections
import gzip
import hashlib
import inspect
import io
import json
import math
import os
import re
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in (ROOT, os.path.join(ROOT, "scripts")):
    if p not in sys.path:
        sys.path.insert(0, p)
TMP = tempfile.mkdtemp(prefix="_p5f_", dir=os.path.join(ROOT, "outputs"))

import numpy as np                                                       # noqa: E402

import phase5b_serve_seed as S                                          # noqa: E402
import phase5d_readiness_audit as D                                     # noqa: E402
import phase5e_unified_rebuild as E                                     # noqa: E402
import phase5e_qc as Q                                                  # noqa: E402
import phase5e_audit as A5E                                             # noqa: E402
import phase5f_per_event as P                                           # noqa: E402
import phase5f_sources as SRC                                           # noqa: E402
import phase5f_qc as F                                                  # noqa: E402
import phase5f_audit as FA                                              # noqa: E402
from streamlit_app.services import high_serve_contact_annotation_service as SVC  # noqa: E402

PASSED, FAILED = [], []
FROZEN = ["smash", "drop", "clear", "drive", "lift", "net_shot", "high_serve", "flick_serve",
          "low_serve"]


def check(name, cond):
    (PASSED if cond else FAILED).append(name)
    print(("  ok    " if cond else "  FAIL  ") + name)


def load(p):
    with io.open(p, encoding="utf-8") as fh:
        return json.load(fh)


def h(x):
    return hashlib.sha256(np.ascontiguousarray(x, np.float32).tobytes()).hexdigest()


def meta():
    return Q.jsonl(FA.U_META)


def split_like(files):
    """Name-level screen (the Phase 5E fix): data files named with a partition token."""
    return [f for f in files if f.lower().endswith((".jsonl", ".json", ".csv", ".npz", ".txt"))
            and re.search(r"(^|[_\-.])(splits?|train|val|valid|validation|test)([_\-.]|$)",
                          f.lower())]


PARTS = {"train", "val", "valid", "validation", "test", "unseen_video_test"}


def assigns_partitions(path):
    """Content-level: does the file actually assign rows to train / val / test?"""
    try:
        if path.endswith(".jsonl"):
            with io.open(path, encoding="utf-8") as fh:
                for i, line in enumerate(fh):
                    if i > 200:
                        break
                    r = json.loads(line)
                    if str(r.get("split")) in PARTS or str(r.get("partition")) in PARTS:
                        return True
            return False
        if path.endswith(".json"):
            d = load(path)
            return isinstance(d, dict) and any(isinstance(d.get(k), list) for k in PARTS)
        if path.endswith(".csv"):
            head = io.open(path, encoding="utf-8").readline().lower().split(",")
            return "split" in head or "partition" in head
    except (ValueError, OSError):
        return False
    return False


def split_manifests(folder):
    """A split manifest = a partition-named data file whose CONTENT assigns partitions."""
    return [f for f in split_like(os.listdir(folder)) if assigns_partitions(os.path.join(folder, f))]


# ==================================================================== blocker 1
def t_state(doc):
    print("independent event state / tracker reset / determinism")
    rt = load(P.RESET_DOC)
    check("the reset test ran A >= 4 times (fresh process + after B, after C)",
          rt["a_runs"] >= 4)
    check("every A run is byte-identical (all frame records, all fields)",
          rt["verdict"] == "PASS" and rt["rows"]["A"]["identical"])
    src = inspect.getsource(__import__("src.unified_pipeline", fromlist=["x"])
                            .UnifiedPerceptionPipeline.run)
    check("run() builds the tracker anew on every call",
          "self.tracker = PlayerTrackerComponent(" in src)
    check("the shot-boundary detector lives in the tracker (reset with it)",
          "self.tracker.feed_shot_boundary" in inspect.getsource(
              __import__("src.unified_pipeline", fromlist=["x"]).UnifiedPerceptionPipeline))
    b = inspect.getsource(P.run_event)
    check("per-event runs use 5B's span arithmetic (start_sec = lo/fps, seconds = (hi-lo+1)/fps)",
          'pipe.cfg["video"]["start_sec"] = lo / fps' in b
          and 'pipe.cfg["video"]["seconds"] = (hi - lo + 1) / fps' in b)
    check("per-event span = [contact-55, contact+55]",
          P.per_event_span(1000) == (945, 1055) and P.per_event_span(10) == (0, 65))
    check("perception refuses to start if a perception input moved since Phase 5E",
          "PERCEPTION INPUTS DIFFER FROM PHASE 5E" in inspect.getsource(P.guard_fingerprint))


def t_manifest(doc):
    print("rebuild population")
    man = P.load_manifest()
    spans = {s["span_id"]: s for s in S.load(E.PLAN)["spans"]}
    ev = Q.events()
    mid = [e for e in ev if spans[e["span_id"]]["start"] !=
           P.per_event_span(e["original_contact_frame"])[0]]
    check("the manifest is exactly the events whose rally-level span did not start at the "
          "per-event start (%d)" % len(mid),
          {r["event_id"] for r in man} == {e["event_id"] for e in mid})
    check("no event appears twice", len({r["event_id"] for r in man}) == len(man))
    check("every manifest row names its per-event span and Phase 5E span",
          all(r["per_event_span"] == list(P.per_event_span(r["contact_frame"]))
              and r["phase5e_span_id"] for r in man))
    rb = doc["rebuild"]
    check("status counts come from the rebuild state",
          doc["status"]["TOTAL_TARGET_EVENTS"] == rb["target"] == len(man)
          and doc["status"]["PROCESSED"] == rb["processed"]
          and doc["status"]["FAILED"] == rb["failed"])


def t_equivalence(doc):
    print("rally/event equivalence")
    eq = load(F.EQUIV)
    rule = load(F.EQUIV_RULE)
    check("the rule file is the one hashed before scoring",
          D.sha256_file(F.EQUIV_RULE) == io.open(os.path.join(P.OUT, "equivalence_rule.sha256"),
                                                 encoding="utf-8").read().split()[0])
    check("tolerance is 0", rule["tolerance"] == 0)
    gated = [r for r in eq["rows"] if r["kind"] in ("E1", "E2", "E3")]
    done = [r for r in gated if r["status"] == "COMPARED"]
    check("E1 compares all 17 Phase 5E references",
          sum(1 for r in eq["rows"] if r["kind"] == "E1") == 17)
    check("E1/E2 also require the whole record list identical",
          all("whole_span_identical" in r for r in done if r["kind"] in ("E1", "E2")))
    check("an event is equivalent only if QC, window components, tensor (and whole span) agree",
          all(r["equivalent"] == (r["qc_identical"] and r["measured_identical_in_window"]
                                  and (r["tensors"] == "neither" or r["tensor_identical"])
                                  and r.get("whole_span_identical", True)) for r in done))
    v = eq["verdict_on_samples"]
    check("the sample verdict follows from the rows",
          v == ("INCOMPLETE" if len(done) < len(gated) else
                "PASS" if all(r["equivalent"] for r in done) else "FAIL"))
    check("E4 (rally-level vs per-event) is reported and never gated",
          all(r.get("gated") is False for r in eq["rows"] if r["kind"] == "E4"))
    check("the status counts equivalent / non-equivalent gated events",
          doc["status"]["EQUIVALENT_EVENTS"] == sum(1 for r in done if r["equivalent"])
          and doc["status"]["NON_EQUIVALENT_EVENTS"] == sum(1 for r in done
                                                           if not r["equivalent"]))
    b1 = doc["blocker_1"]
    check("BLOCKER 1 passes only with sample PASS, a complete rebuild and no rally-level "
          "mid-rally window", (b1["status"] == "PASS") == (
              v == "PASS" and doc["rebuild"]["pending"] == 0 and doc["rebuild"]["failed"] == 0
              and b1["mid_rally_rally_level_windows"] == 0))
    r0 = next((r for r in done if r["kind"] == "E1"), None)
    if r0:
        c = next(x for x in Q.equivalence_sample()["candidates"] if x["event_id"] == r0["event_id"])
        mine = P.cache_path(c["event_id"])
        check("mutation: a cache compared with itself is equivalent",
              F.compare(c, mine, mine, "T", whole=True)["equivalent"])
        with gzip.open(mine, "rt", encoding="utf-8") as fh:
            d = json.load(fh)
        f = c["contact_annotation"] + 3
        for x in d["records"]:
            if x.get("frame_index") == f:
                for pl in x.get("players") or []:
                    kp = (pl.get("pose") or {}).get("keypoints")
                    if kp:
                        kp[10]["y"] = float(kp[10]["y"]) + 0.01
                        break
        p = os.path.join(TMP, "nudged.json.gz")
        with gzip.open(p, "wt", encoding="utf-8") as fh:
            json.dump(d, fh)
        check("mutation: a 0.01 px keypoint change breaks equivalence and whole-span identity",
              not F.compare(c, mine, p, "T", whole=True)["equivalent"])


# ==================================================================== corpus
def t_corpus(doc):
    print("exact [31,104], no old features, provenance, duplicates")
    z = np.load(FA.U_NPZ)
    X, keys = z["X"], [str(k) for k in z["keys"]]
    m = meta()
    check("unified features are (N, 31, 104), finite", X.shape[1:] == (31, 104)
          and bool(np.isfinite(X).all()) and len(keys) == len(m))
    from src.stroke import feature_builder as FB
    nm = list(FB.FEATURE_NAMES)
    check("the mask contract holds for every window", not any(S.mask_violations(x, nm)
                                                             for x in X))
    old = {h(x) for x in np.load(D.BFMD_WIN_NPZ)["X"]}
    check("no window is a copy of an old Phase 5D BFMD window", not any(h(x) in old for x in X))
    man = {r["event_id"] for r in P.load_manifest()}
    check("no mid-rally event uses rally-level output", not any(
        r["event_id"] in man and r["generation"] == "RALLY_START_RALLY_LEVEL" for r in m))
    check("every BFMD window is per-event or a rally-start window", all(
        r["generation"] in ("PER_EVENT", "PER_EVENT_OUTSIDE_5E", "RALLY_START_RALLY_LEVEL")
        for r in m if r["dataset"] == "BFMD"))
    check("every window's perception cache exists", all(os.path.exists(S.R(r["perception_cache"]))
                                                        for r in m))
    check("no provenance gaps", doc["provenance_gaps"] == {}
          and doc["status"]["PROVENANCE_COMPLETE"] == "YES")
    prov = Q.jsonl(FA.U_PROV)
    check("every provenance row names source file/row and LICENSE_BLOCKED rights", all(
        p_["provenance"].get("source_file") and p_["provenance"].get("source_row")
        and p_["provenance"].get("rights_status") == "LICENSE_BLOCKED" for p_ in prov))
    ss = [r for r in Q.jsonl(F.SS_QC) if r["qc_status"] != "PENDING_PERCEPTION"]
    samp = Q.jsonl(SRC.SS_SAMPLE)
    check("every sampled ShuttleSet event is a CLASSIFIED label from an alignment-PASS match",
          len(samp) == 2100 and all(
              c["label_basis"].startswith("CLASSIFIED") and c["provenance"].get("alignment")
              == "FRAME_ALIGNMENT_PASS" and c["proposed_class"] in SRC.NON_SERVE for c in samp))
    check("every QC'd ShuttleSet record keeps that label basis and alignment", all(
        r["label_basis"].startswith("CLASSIFIED") and r["provenance"].get("alignment")
        == "FRAME_ALIGNMENT_PASS" for r in ss))
    check("every counted BFMD/ShuttleSet contact was corroborated within +-3", all(
        r["contact_frame_status"] == "VALIDATED_BY_EVIDENCE" for r in Q.jsonl(F.BFMD_QC) + ss
        if r["qc_status"] in ("PASS", "CONTROL_PASS")))
    rows = [{"canonical_video": r["canonical_video"], "side": r["side"],
             "contact_frame": r["contact_frame"], "event_id": r["event_id"]} for r in m]
    check("no two windows are one physical event", A5E.remaining_duplicates(rows) == [])
    recs = [{"role": "production", "qc_status": "PASS", "event_id": "a", "side": "top",
             "contact_frame": 100, "video_sha256": "s", "provenance": {"video_path": "v.mp4"}},
            {"role": "production", "qc_status": "PASS", "event_id": "b", "side": "top",
             "contact_frame": 112, "video_sha256": "s", "provenance": {"video_path": "w.mp4"}}]
    Q.dedup(recs, {"v.mp4": "s", "w.mp4": "s"}, [])
    check("mutation: one event under a twin filename is a DUPLICATE_EVENT",
          recs[1]["rejection_reason"] == "DUPLICATE_EVENT")
    cnt = collections.Counter(str(c) for c in z["classes"])
    check("status class counts come from the artifact", all(
        doc["counts"][c] == cnt.get(c, 0) for c in FROZEN))
    check("every window is one of the frozen nine", set(cnt) <= set(FROZEN))
    ctrl = [r for r in Q.jsonl(F.BFMD_QC) if r.get("role") == "generic_serve_control"]
    check("no generic serve was given a subtype or entered the corpus",
          all(r.get("stroke_class") is None for r in ctrl)
          and not ({r["event_id"] for r in ctrl} & set(keys)))
    check("ShuttleSet long serve never appears", not any(r.get("source_label") == "發長球"
                                                         for r in ss))


# ==================================================================== blocker 2
def t_gate(doc):
    print("source/class matrix and the pre-registered gate")
    check("the gate file is the one hashed before any cross-source result",
          D.sha256_file(FA.GATE) == io.open(os.path.join(
              P.OUT, "source_gate_preregistration.sha256"), encoding="utf-8").read().split()[0]
          == doc["gate_sha256"])
    m = meta()
    tab = collections.defaultdict(collections.Counter)
    for r in m:
        tab[r["class"]][r["source_domain"]] += 1
    cl, dm = sorted(tab), sorted({d for v in tab.values() for d in v})
    n = sum(sum(v.values()) for v in tab.values())
    if len(cl) > 1 and len(dm) > 1:
        rt = {c: sum(tab[c].values()) for c in cl}
        ct = {d: sum(tab[c][d] for c in cl) for d in dm}
        chi2 = sum((tab[c][d] - rt[c] * ct[d] / n) ** 2 / (rt[c] * ct[d] / n)
                   for c in cl for d in dm)
        v = math.sqrt(chi2 / (n * (min(len(cl), len(dm)) - 1)))
        check("Cramer's V recomputed independently matches (%.4f)" % v,
              abs(v - doc["cramers_v"]["V"]) < 1e-3)
    check("Cramer's V of a perfectly aligned table is 1", FA.cramers_v(
        [{"class": "a", "domain": "x"}] * 5 + [{"class": "b", "domain": "y"}] * 5)["V"] == 1.0)
    check("Cramer's V of an independent table is 0", FA.cramers_v(
        [{"class": c, "domain": d} for c in "ab" for d in "xy" for _ in range(5)])["V"] == 0.0)
    for c in FROZEN:
        g = doc["g1"][c]
        cells = doc["coverage_cells"]
        q = [d for d in FA.DOMAINS if cells["%s|%s" % (c, d)]["windows"] >= 30
             and cells["%s|%s" % (c, d)]["matches"] >= 3]
        check("G1 %s: qualifying domains recomputed %s" % (c, q),
              sorted(q) == sorted(g["domains_meeting_floor"]) and g["pass"] == (len(q) >= 2))
    mx = doc["matrix"]
    check("VERIFIED exactly where feature-ready windows exist", all(
        (x["status"] == "VERIFIED") == (x["windows"] > 0) for row in mx.values()
        for x in row.values()))
    check("matrix statuses are VERIFIED / CANDIDATE / NOT_AVAILABLE only", all(
        x["status"] in ("VERIFIED", "CANDIDATE", "NOT_AVAILABLE") for row in mx.values()
        for x in row.values()))
    b2 = doc["blocker_2"]
    check("BLOCKER 2 = G1 and G2", (b2["status"] == "PASS") == (
        all(g["pass"] for g in doc["g1"].values()) and doc["cramers_v"]["V"] is not None
        and doc["cramers_v"]["V"] < 0.5))
    check("FINAL_STATUS is NOT_READY whenever a blocker fails",
          doc["status"]["FINAL_STATUS"] == "NOT_READY_FOR_SPLIT" or (
              doc["blocker_1"]["status"] == doc["blocker_2"]["status"] == "PASS"))


def t_diagnostics(doc):
    print("grouped / player-matched / frame-rate-matched source diagnostics")
    dg = doc["diagnostics"]
    for k in ("pooled_by_video", "pooled_by_match", "player_matched", "frame_rate_matched"):
        c = dg[k]
        check("%s reports AUC, balanced accuracy and confusion matrix (or why not)" % k,
              (c.get("status") == "OK" and all(x in c for x in (
                  "auc", "balanced_accuracy", "confusion_matrix"))) or c.get("status") ==
              "INSUFFICIENT")
    check("folds are grouped (pooled diagnostic grouped by video)",
          dg["pooled_by_video"].get("grouping") == "canonical_video"
          and dg["pooled_by_match"].get("grouping") == "match")
    check("the camera/source-matched subset is reported as NOT_AVAILABLE with a reason",
          dg["camera_source_matched"]["status"] == "NOT_AVAILABLE"
          and dg["camera_source_matched"]["why"])
    rng = np.random.default_rng(1)
    from src.stroke import feature_builder as FB
    nm = list(FB.FEATURE_NAMES)
    mk = lambda mu, v: [{"X": rng.normal(mu, 1, (31, 104)), "canonical_video": "%s%d" % (v, i % 6),
                         "match": "%s%d" % (v, i % 6)} for i in range(60)]   # noqa: E731
    check("sanity: identical sources give AUC < 0.7",
          A5E.diagnostic(mk(0, "a"), mk(0, "b"), nm, "A", "B")["auc"] < 0.7)
    check("sanity: shifted sources give AUC > 0.95",
          A5E.diagnostic(mk(0, "a"), mk(1, "b"), nm, "A", "B")["auc"] > 0.95)
    check("the rank AUC still counts ties as half (Phase 5E fix)",
          A5E.auc1([1.0] * 40, [1.0] * 30) == 0.5)


# ==================================================================== policy
def t_policy(doc):
    print("no training, no split files, Phase 5E untouched, High Serve")
    check("TRAINING NOT_PERFORMED", doc["status"]["TRAINING"] == "NOT_PERFORMED"
          and doc["training_performed"] is False)
    check("SPLIT_MANIFESTS NOT_CREATED", doc["status"]["SPLIT_MANIFESTS"] == "NOT_CREATED")
    for part in ("train", "val", "test"):
        check("no production_stroke_%s.jsonl" % part, not os.path.exists(S.R(
            "data", "manifests", "production_stroke_%s.jsonl" % part)))
    check("no split manifest in outputs/phase5f (partition-named AND assigning partitions)",
          split_manifests(P.OUT) == [])
    d = os.path.join(TMP, "splitcheck")
    os.makedirs(d, exist_ok=True)
    for name, body in (("train.jsonl", '{"event_id": "a", "split": "train"}\n'),
                       ("bfmd_test_split.json", '{"test": ["a"], "train": ["b"]}'),
                       ("reset_test.json", '{"verdict": "PASS"}'),
                       ("test_phase5f.log", "x")):
        with io.open(os.path.join(d, name), "w", encoding="utf-8") as fh:
            fh.write(body)
    check("mutation: real manifests are caught; a test result and a log are not",
          sorted(split_manifests(d)) == ["bfmd_test_split.json", "train.jsonl"])
    check("the split check flags manifests and ignores logs (Phase 5E fix kept)", split_like(
        ["train.jsonl", "x_split.json", "test_phase5f.log", "unified_manifest.json"])
          == ["train.jsonl", "x_split.json"])
    check("no model file in outputs/phase5f", not any(
        f.endswith((".pt", ".pth", ".pkl", ".joblib")) for f in os.listdir(P.OUT)))
    md = S.R("outputs", "stroke_models")
    t0 = os.path.getmtime(P.MANIFEST)
    check("no stroke model checkpoint written during Phase 5F", not any(
        os.path.getmtime(os.path.join(md, f)) > t0 for f in os.listdir(md))
          if os.path.isdir(md) else True)
    rec = load(S.R("outputs", "phase5e", "artifact_hashes.json"))["sha256"]
    incidents = [load(os.path.join(P.OUT, f)) for f in os.listdir(P.OUT)
                 if f.startswith("INCIDENT_")]
    named = {i["file"] for i in incidents}
    changed = A5E.recheck_hashes(rec)
    check("every Phase 5E artifact not named in an incident still has its recorded hash",
          not (set(changed) - named))
    for i in incidents:
        check("the incident file has not changed again since the incident was recorded",
              D.sha256_file(S.R(i["file"])) == i["current_sha256"])
    check("Phase 5E outputs/phase5e/pipeline_fingerprint.json has its recorded hash "
          "(FAILS while the Phase 5F overwrite incident is unresolved)",
          "outputs/phase5e/pipeline_fingerprint.json" not in changed)
    src = "".join(inspect.getsource(m) for m in (P, SRC, F, FA))
    check("no Phase 5F code writes the Phase 5E fingerprint path",
          "E.FINGERPRINT = FINGERPRINT" in inspect.getsource(P.fingerprint)
          and "E.fingerprint()" not in inspect.getsource(P.guard_fingerprint))
    fp = load(E.FINGERPRINT)
    pinned = {"qc_5b": S.R("scripts", "phase5b_serve_seed.py"),
              "qc_5c": S.R("scripts", "phase5c_qc.py"),
              "qc_5e": S.R("scripts", "phase5e_qc.py"),
              "audit_5e": S.R("scripts", "phase5e_audit.py"),
              "rebuild_5e": S.R("scripts", "phase5e_unified_rebuild.py")}
    check("no pinned 5B/5C/5E code file was modified", all(
        E.sha(p) == fp["files_sha256"][k] for k, p in pinned.items()))
    hs = doc["high_serve"]
    check("High Serve confirmed == the service's strict HUMAN confirmations",
          doc["status"]["HIGH_SERVE_CONFIRMED"] == hs["contact_confirmed"]
          == len(SVC.confirmed_contacts()))
    check("deferred High Serves are not counted as High Serve windows",
          doc["counts"]["high_serve"] <= 3 + hs["contact_confirmed"])
    check("the status block has exactly the section-26 fields", list(doc["status"]) == [
        "PER_EVENT_REBUILD", "TOTAL_TARGET_EVENTS", "PROCESSED", "VALID", "REJECTED", "FAILED",
        "RALLY_EVENT_EQUIVALENCE", "EQUIVALENT_EVENTS", "NON_EQUIVALENT_EVENTS",
        "SOURCE_CLASS_COVERAGE", "BFMD", "SHUTTLESET", "BADMINTONDB", "OTHER",
        "HIGH_SERVE_CROSS_SOURCE", "FLICK_SERVE_CROSS_SOURCE", "LOW_SERVE_CROSS_SOURCE",
        "SOURCE_LEAKAGE_AUC", "SOURCE_LEAKAGE_THRESHOLD", "PLAYER_MATCHED_SOURCE_AUC",
        "FRAME_RATE_MATCHED_SOURCE_AUC", "VIDEO_LEAKAGE", "MATCH_LEAKAGE",
        "UNSEEN_VIDEO_LEAKAGE", "HIGH_SERVE_CONFIRMED", "HIGH_SERVE_DEFERRED", "FEATURE_SHAPE",
        "PROVENANCE_COMPLETE", "TRAINING", "SPLIT_MANIFESTS", "FINAL_STATUS"])
    check("reports are newer than the feature artifacts and hashes are unchanged",
          doc["freshness"]["stale_reports"] == [] and
          doc["freshness"]["artifacts_changed_since_hashing"] == [])


def main():
    doc = load(FA.REPORTS["json"])
    t_state(doc)
    t_manifest(doc)
    t_equivalence(doc)
    t_corpus(doc)
    t_gate(doc)
    t_diagnostics(doc)
    t_policy(doc)
    import shutil
    shutil.rmtree(TMP, ignore_errors=True)
    print()
    print("%d passed, %d failed" % (len(PASSED), len(FAILED)))
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())
