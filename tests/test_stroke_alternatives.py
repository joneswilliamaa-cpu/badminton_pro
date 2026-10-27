"""
Alternative stroke classifiers - invariants (brief section 33 and the safety rules).

    .venv313/Scripts/python.exe tests/test_stroke_alternatives.py

Runs on the REAL Phase 5E multimodal corpus. Every artifact is written to a temporary directory;
nothing is written to models/stroke_classifier/.
"""
from __future__ import annotations

import ast
import copy
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in (ROOT, os.path.join(ROOT, "scripts")):
    if p not in sys.path:
        sys.path.insert(0, p)

import numpy as np                                                       # noqa: E402

from src.stroke_multimodal import config as C, fingerprint as FP        # noqa: E402
from src.stroke_multimodal import gates as GT                           # noqa: E402
from src.stroke_alternatives import dataset as DS, representations as R  # noqa: E402
from src.stroke_alternatives import classical as CL, registry as REG    # noqa: E402
from src.stroke_alternatives import inference as INF, metrics as M      # noqa: E402
from src.stroke_alternatives import fewshot as FS, vlm as V             # noqa: E402
from src.stroke_alternatives import lightgbm_model as LGB, robustness as RB  # noqa: E402

PASSED, FAILED = [], []
CORPUS = os.path.join(ROOT, "outputs", "stroke_multimodal", "corpus_phase5e.npz")
TMP = tempfile.mkdtemp(prefix="stroke_alt_test_")
FROZEN = ["Smash", "Drop", "Clear", "Drive", "Lift", "Net Shot", "High Serve", "Flick Serve",
          "Low Serve"]


def check(name, cond):
    (PASSED if cond else FAILED).append(name)
    print(("  ok    " if cond else "  FAIL  ") + name)


def raises(fn, exc):
    try:
        fn()
    except exc:
        return True
    except Exception as e:                                           # noqa: BLE001
        print("        (raised %s: %s)" % (type(e).__name__, str(e)[:160]))
        return False
    return False


def small_rows(d, per=60):
    """Up to `per` rows per class from each partition (real rows, partition kept)."""
    out = {}
    for p, ix in d.idx.items():
        keep = []
        for c in range(C.N_CLASSES):
            keep += list(ix[d.y[ix] == c][:per])
        out[p] = np.array(sorted(keep))
    return out


# ==================================================================== contracts / data
def t_contracts(d):
    check("class order is the frozen 9-class order", list(C.CLASS_NAMES) == FROZEN)
    check("the ONE split is the neural benchmark's split (same hash as every neural run)",
          all(d.check_run_split(os.path.join(ROOT, json.loads(l)["out_dir"], "split.json"))
              for l in open(os.path.join(ROOT, "outputs", "stroke_multimodal", "evaluation",
                                         "runs.jsonl"), encoding="utf-8")))
    check("no video and no match in two partitions", not d.split["video_leakage"]
          and not d.split["match_leakage"])
    check("unseen_video_test is BFMD's own unseen partition only",
          all(d.corpus.rows[i]["dataset"] == "BFMD" and
              d.corpus.rows[i]["partition"] == "unseen_video_test"
              for i in d.idx["unseen_video_test"]))
    doc = d.split_doc()
    need = {"split_version", "dataset_fingerprint", "video_ids", "match_ids", "generated_at",
            "generator", "seed", "grouping_rule", "split_hash", "player_overlap"}
    check("split.json carries every required field", need <= set(doc))
    vids = {p: set(v) for p, v in doc["video_ids"].items()}
    check("video ids are disjoint across partitions", all(
        not (vids[a] & vids[b]) for a in vids for b in vids if a < b))
    mids = {p: set(v) for p, v in doc["match_ids"].items()}
    check("match ids are disjoint across partitions", all(
        not (mids[a] & mids[b]) for a in mids for b in mids if a < b))
    path = os.path.join(TMP, "split.json")
    d.write_split(path)
    other = dict(json.load(open(path)), split_hash="0" * 64)
    json.dump(other, open(path, "w"))
    check("a different split already on disk is never overwritten",
          raises(lambda: d.write_split(path), RuntimeError))
    check("PRODUCTION data refuses before loading (ProductionDatasetNotReady)",
          raises(lambda: DS.Data(CORPUS, C.MODE_PRODUCTION, split_path=path),
                 GT.ProductionDatasetNotReady))
    check("EXPERIMENTAL data cannot use a frozen production split",
          raises(lambda: DS.Data(CORPUS, C.MODE_EXPERIMENTAL, split_path=path), Exception))
    r = subprocess.run([sys.executable, os.path.join(ROOT, "scripts",
                                                     "train_stroke_alternatives.py"),
                        "--mode", "PRODUCTION", "--stage", "search"], capture_output=True,
                       text=True, cwd=ROOT)
    check("training CLI in PRODUCTION mode exits 2 with REFUSED",
          r.returncode == 2 and "REFUSED" in r.stderr)
    src = open(os.path.join(ROOT, "scripts", "train_stroke_alternatives.py"),
               encoding="utf-8").read()
    check("no gate-override flag exists", not any(f in src for f in (
        "--force", "--override", "--skip-gate", "--force-production", "--no-gate",
        "--unsafe")))


def t_representations(d):
    A = d.corpus.arrays
    X = R.build(A, R.RAW)
    nm = R.names(R.RAW)
    fn = C.feature_schema()["names"]
    t, f = 20, fn.index("shuttle.vx")
    j = nm.index("t%+03d:shuttle.vx" % (t - C.PRE))
    m = A["engineered_mask"][:, t, f].astype(bool)
    check("RAW flattening: 31 x 104 = 3,224 named columns, row-major time x feature",
          X.shape[1] == 3224 == len(nm) and nm[0] == "t-15:" + fn[0]
          and nm[-1] == "t+15:" + fn[-1])
    check("RAW column t+05:shuttle.vx == the window value where measured, NaN where masked",
          np.allclose(X[m, j], A["engineered_features"][m, t, f]) and np.isnan(X[~m, j]).all())
    check("representation ids are versioned", all(r.endswith("/1") for r in R.REPRESENTATIONS))
    check("representation fingerprints differ and are stable",
          len({R.fingerprint(r) for r in R.REPRESENTATIONS}) == 3
          and R.fingerprint(R.STATS) == R.fingerprint(R.STATS))
    Xs = np.zeros((1, 31, 104), np.float32)
    Ms = np.zeros((1, 31, 104), bool)
    Xs[0, [10, 15, 20], 0] = [1.0, 3.0, 5.0]
    Ms[0, [10, 15, 20], 0] = True
    st = R.temporal_stats(Xs, Ms)[0, 0]
    check("TEMPORAL_STATISTICS on a hand example (measured frames only)",
          np.allclose(st[[0, 2, 3, 4, 5, 6, 7, 8, 10]], [3, 1, 5, 1, 5, 1, 3, 5, 4])
          and abs(st[9] - 0.4) < 1e-9 and abs(st[1] - np.std([1, 3, 5])) < 1e-9)
    st2 = R.temporal_stats(Xs, Ms)[0, 1]
    check("a never-measured feature yields NaN statistics (no fabricated value)",
          np.isnan(st2).all())
    check("MULTIMODAL_SUMMARY is a separately labelled modality condition",
          R.MODALITY_CONDITION[R.MULTI] != R.MODALITY_CONDITION[R.STATS])


# ==================================================================== models
def t_models(d, sub):
    tr, va, te = sub["train"], sub["val"], sub["test"]
    reps = {r: R.build(d.corpus.arrays, r) for r in (R.RAW, R.STATS)}
    fp = FP.compute()
    made = {}
    fams = [("random_forest", R.STATS, {"n_estimators": 60}),
            ("linear_svm", R.STATS, {"C": 0.1}), ("rbf_svm", R.STATS, {"C": 3.0}),
            ("knn", R.STATS, {"n_neighbors": 5})]
    if "xgboost" in REG.FAMILIES:
        fams.append(("xgboost", R.STATS, {"n_estimators": 40, "max_depth": 3}))
    fams.append(("prototype", R.RAW, {"epochs": 3, "device": "cpu"}))
    for mt, rep, p in fams:
        X = reps[rep]
        m = REG.build(mt, rep, p, 7).fit(X[tr], d.y[tr], X[va], d.y[va])
        S = m.scores(X[te])
        P = M.softmax(S)
        check("%s: 9 probability columns in frozen order, rows sum to 1, finite" % mt,
              P.shape == (len(te), 9) and np.allclose(P.sum(1), 1) and np.isfinite(P).all())
        rec = CL.artifact_record(m, d, 1.0, "TEST - NOT A PRODUCTION MODEL",
                                 {}, None, fp)
        rec["mode"] = C.MODE_TEST
        art = CL.save_artifact(m, rec, fp, root=os.path.join(TMP, "art"))
        m2, rec2 = CL.load_artifact(art, REG.factory, fp, allow_experimental=True)
        check("%s serialisation round trip reproduces the scores exactly" % mt,
              np.allclose(m2.scores(X[te]), S, atol=1e-6))
        need = {"model_version", "model_type", "class_mapping_hash", "dataset_fingerprint",
                "feature_schema_hash", "normalizer_hash", "split_hash", "pipeline_fingerprint",
                "training_config_hash", "code_commit", "seed"}
        if not need <= set(rec2):
            check("%s artifact carries every versioning field" % mt, False)
        made[mt] = (m, art, rec2, X)
    check("every artifact carries every versioning field (section 27)", True)
    return made, reps, fp


def t_normalisation(d, sub, reps):
    tr, va = sub["train"], sub["val"]
    X = reps[R.STATS]
    a = REG.build("linear_svm", R.STATS, {"C": 0.1}, 1).fit(X[tr], d.y[tr], X[va], d.y[va])
    Xn = X.copy()
    Xn[va] = np.random.default_rng(0).normal(0, 1e6, Xn[va].shape)
    b = REG.build("linear_svm", R.STATS, {"C": 0.1}, 1).fit(Xn[tr], d.y[tr], Xn[va], d.y[va])
    check("train-only normalisation: rewriting every validation value leaves the fit unchanged",
          a.normalizer_fingerprint() == b.normalizer_fingerprint())
    pre = CL.Preprocessor(CL.DENSE).fit(X[tr])
    Z = pre.transform(X[va])
    check("dense encoding: no NaN reaches a dense model; missing -> 0 plus indicator columns",
          np.isfinite(Z).all() and Z.shape[1] >= X.shape[1])
    check("tree encoding passes NaN through untouched (native missing handling)",
          np.isnan(CL.Preprocessor(CL.NATIVE).fit(X[tr]).transform(X[va])).sum() ==
          np.isnan(X[va]).sum())


def t_prototype(d, sub, reps, made):
    m, art, rec, X = made["prototype"]
    tr = sub["train"]
    E = m.embed(X[tr]).cpu().numpy()
    means = np.stack([E[d.y[tr] == c].mean(0) if (d.y[tr] == c).any() else np.zeros(E.shape[1])
                      for c in range(9)])
    P = m.net.prototypes.cpu().numpy()
    valid = m.net.proto_valid.cpu().numpy()
    check("prototypes == mean TRAIN embedding per class", np.allclose(P[valid], means[valid],
                                                                      atol=1e-5))
    check("prototype counts == TRAIN class counts", m.net.proto_count.tolist() ==
          [int((d.y[tr] == c).sum()) for c in range(9)])
    check("prototypes are stored in the artifact", "prototypes" in __import__("torch").load(
        os.path.join(art, "model.pt"), weights_only=True))
    rng = np.random.default_rng(3)
    sup = FS.draw_support(d.y[tr], 5, rng)
    check("few-shot support sets index TRAIN rows only, without replacement",
          all(len(v) == len(set(v.tolist())) and (len(v) == 0 or v.max() < len(tr))
              for v in sup.values()))
    check("few-shot: a class with fewer TRAIN windows than N contributes all it has",
          all(len(sup[c]) == min(5, int((d.y[tr] == c).sum())) for c in range(9)))
    q = {"val": (X[sub["val"]], d.y[sub["val"]])}
    before = m.net.prototypes.clone()
    st = FS.study(m, X[tr], d.y[tr], q, shots=(1, 3), draws=2, seed=1)
    check("few-shot study restores the full-TRAIN prototypes afterwards",
          bool((m.net.prototypes == before).all()) and set(st) == {"1", "3"})


def t_fail_closed(made, fp):
    m, art, rec, X = made["random_forest"]
    bad = os.path.join(TMP, "bad")

    def tamper(fn):
        shutil.rmtree(bad, ignore_errors=True)
        shutil.copytree(art, bad)
        fn(bad)
        return bad
    p = tamper(lambda b: open(os.path.join(b, "model.joblib"), "ab").write(b"x"))
    check("altered model file -> refused BEFORE deserialising (sha256)",
          raises(lambda: CL.load_artifact(p, REG.factory, fp, True), CL.ArtifactError))

    def edit(b, k, v):
        r = json.load(open(os.path.join(b, "artifact.json")))
        r[k] = v
        json.dump(r, open(os.path.join(b, "artifact.json"), "w"))
    p = tamper(lambda b: edit(b, "class_names", list(reversed(FROZEN))))
    check("reordered class mapping -> refused", raises(
        lambda: CL.load_artifact(p, REG.factory, fp, True), CL.ArtifactError))
    p = tamper(lambda b: edit(b, "feature_schema_hash", "0" * 64))
    check("wrong feature schema -> refused", raises(
        lambda: CL.load_artifact(p, REG.factory, fp, True), CL.ArtifactError))
    p = tamper(lambda b: edit(b, "representation_fingerprint", "0" * 64))
    check("changed representation -> refused", raises(
        lambda: CL.load_artifact(p, REG.factory, fp, True), CL.ArtifactError))
    p = tamper(lambda b: edit(b, "normalizer_hash", "0" * 64))
    check("normaliser fingerprint mismatch -> refused", raises(
        lambda: CL.load_artifact(p, REG.factory, fp, True), CL.ArtifactError))
    fp_bad = copy.deepcopy(fp)
    fp_bad["fingerprint"] = "0" * 64
    k0 = sorted(fp_bad["files_sha256"])[0]
    fp_bad["files_sha256"][k0] = "f" * 64
    check("pipeline fingerprint mismatch -> FingerprintMismatch", raises(
        lambda: CL.load_artifact(art, REG.factory, fp_bad, True), FP.FingerprintMismatch))
    check("a TEST/EXPERIMENTAL artifact is refused without allow_experimental", raises(
        lambda: CL.load_artifact(art, REG.factory, fp, False), CL.ArtifactError))
    rec2 = dict(rec, mode=C.MODE_EXPERIMENTAL, training_config_hash="f" * 64)
    check("an EXPERIMENTAL run can never write under models/stroke_classifier/production/",
          raises(lambda: CL.save_artifact(m, rec2, fp, root=os.path.join(CL.PRODUCTION_ROOT,
                                                                          "t")),
                 CL.ArtifactError) and not os.path.exists(os.path.join(CL.PRODUCTION_ROOT, "t")))
    check("the default EXPERIMENTAL root is models/stroke_classifier/experimental",
          CL.EXPERIMENTAL_ROOT.endswith(os.path.join("stroke_classifier", "experimental")))
    check("artifacts are immutable (existing directory refused)", raises(
        lambda: CL.save_artifact(m, rec, fp, root=os.path.dirname(art)), CL.ArtifactError))


def t_interface(d, made, fp):
    keys = set(INF.RESULT_KEYS)
    s = d.sample(int(d.idx["test"][0]))
    outs = {}
    for mt, (m, art, rec, X) in made.items():
        pred = REG.load(art, allow_experimental=True, current_fingerprint=fp)
        outs[mt] = pred.predict(s)
    runs = [json.loads(l) for l in open(os.path.join(ROOT, "outputs", "stroke_multimodal",
                                                     "evaluation", "runs.jsonl"))]
    tcn = [r for r in runs if r["group"] == "baseline" and r["key"] == "C"][0]
    art_n = REG.register_neural(os.path.join(ROOT, tcn["out_dir"]), d, 1.0, {},
                                root=os.path.join(TMP, "neural"))
    pn = REG.load(art_n, allow_experimental=True, current_fingerprint=fp, device="cpu")
    outs["tcn"] = pn.predict(s)
    check("every model type (classical, prototype, neural) returns the same interface keys",
          all(keys <= set(o) for o in outs.values()))
    check("every result names its model_type and is labelled non-production",
          all(o["model_type"] and "NOT A PRODUCTION" in o["model_status"]
              for o in outs.values()))
    check("results are frozen classes or None with REVIEW_REQUIRED", all(
        o["stroke_class"] in FROZEN or (o["stroke_class"] is None and
                                        o["review_state"] == C.REVIEW_REQUIRED)
        for o in outs.values()))
    s2 = d.sample(int(d.idx["test"][0]))
    for k in ("pose", "shuttle", "racket"):
        s2.evidence[k] = "MISSING"
    check("insufficient evidence -> REVIEW_REQUIRED, no class, for every model type", all(
        REG_out["review_state"] == C.REVIEW_REQUIRED and REG_out["stroke_class"] is None
        for REG_out in [REG.load(a[1], allow_experimental=True, current_fingerprint=fp)
                        .predict(s2) for a in made.values()] + [pn.predict(s2)]))
    s3 = d.sample(int(d.idx["test"][0]))
    s3.pose = s3.pose[:30]
    pr = REG.load(made["random_forest"][1], allow_experimental=True, current_fingerprint=fp)
    check("malformed tensor -> InvalidInput (fail closed)", raises(lambda: pr.predict(s3),
                                                                    INF.InvalidInput))
    s4 = d.sample(int(d.idx["test"][0]))
    s4.racket = None
    check("missing required field -> MissingInput (fail closed)", raises(
        lambda: pr.predict(s4), INF.MissingInput))
    p1, p2 = pr.predict(s)["probabilities"], pr.predict(s)["probabilities"]
    check("classical inference is deterministic", p1 == p2)
    A = {k: v[d.idx["test"][:20]] for k, v in d.corpus.arrays.items()}
    E = [d.corpus.evidence[i] for i in d.idx["test"][:20]]
    B, Eb = RB.apply(A, E, "missing_pose", seed=1)
    Xb = R.build(B, R.STATS)
    Pb = M.softmax(made["random_forest"][0].scores(Xb))
    check("missing-pose windows (masked, not imputed) still give finite probabilities",
          np.isfinite(Pb).all() and np.isnan(Xb).any())


def t_tracks():
    av = LGB.availability({"lightgbm_dependency_approved": False})
    check("LightGBM without explicit approval -> NOT_AVAILABLE, no substitute",
          av["status"] == "NOT_AVAILABLE" and av["substitute"] is None)
    check("VLM parser: exact label (any case / separator) -> VALID",
          V.parse_label(" net_shot. ")["label"] == "Net Shot"
          and V.parse_label("SMASH")["status"] == V.VALID)
    check("VLM parser: 'probably a smash' -> REVIEW_REQUIRED, no label",
          V.parse_label("probably a smash")["status"] == V.REVIEW
          and V.parse_label("probably a smash")["label"] is None)
    check("VLM parser: two labels -> REJECTED_MULTIPLE",
          V.parse_label("Smash or Drop")["status"] == V.MULTIPLE)
    check("VLM parser: unsupported stroke types / free text -> REJECTED_UNKNOWN",
          all(V.parse_label(t)["status"] == V.UNKNOWN for t in ("lob", "backhand", "unclear",
                                                                "", "a block")))
    for mod in ("inference", "registry", "classical"):
        tree = ast.parse(open(os.path.join(ROOT, "src", "stroke_alternatives", mod + ".py"),
                              encoding="utf-8").read())
        names = [n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)] + \
            [a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names]
        names += [a.name for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)
                  for a in n.names]
        if any("vlm" in x for x in names):
            check("VLM is isolated: %s.py does not import it" % mod, False)
            break
    else:
        check("VLM is isolated: the production inference path never imports it", True)
    probe = subprocess.run([sys.executable, "-c", "import importlib.util as u; "
                            "print(u.find_spec('xgboost') is None)"], capture_output=True,
                           text=True, cwd=ROOT)
    check("xgboost is NOT installed in the shared environment (the legacy training service "
          "must not see it)", probe.stdout.strip() == "True")
    from src.stroke_alternatives import xgboost_model as XG
    check("the benchmark's isolated xgboost never stays on sys.path",
          not any(XG.VENDOR == p for p in sys.path))
    import phase5f_audit as FA
    cls = [0, 0, 1, 1, 2, 2, 0, 1]
    dom = ["a", "a", "b", "b", "a", "b", "b", "a"]
    check("Cramer's V is the frozen phase5f_audit implementation",
          M.cramers_v(cls, dom)["V"] == FA.cramers_v([{"class": C.CLASS_NAMES[c], "domain": x}
                                                       for c, x in zip(cls, dom)])["V"])


def main():
    if not os.path.exists(CORPUS):
        print("  FAIL  corpus missing: %s" % CORPUS)
        return 1
    try:
        d = DS.Data(CORPUS)
        sub = small_rows(d)
        t_contracts(d)
        t_representations(d)
        made, reps, fp = t_models(d, sub)
        t_normalisation(d, sub, reps)
        t_prototype(d, sub, reps, made)
        t_fail_closed(made, fp)
        t_interface(d, made, fp)
        t_tracks()
    finally:
        shutil.rmtree(TMP, ignore_errors=True)
    print()
    print("%d passed, %d failed" % (len(PASSED), len(FAILED)))
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())
