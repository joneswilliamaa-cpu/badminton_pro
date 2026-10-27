"""
Multimodal stroke classifier - invariants (brief section 28 and the safety rules).

    .venv313/Scripts/python.exe tests/test_stroke_multimodal.py

Runs on a small subset of the REAL Phase 5E multimodal corpus (whole videos per partition), on
CPU, in TEST mode inside a temporary directory: nothing is written to models/ or
outputs/stroke_training/.
"""
from __future__ import annotations

import copy
import importlib.util
import json
import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in (ROOT, os.path.join(ROOT, "scripts")):
    if p not in sys.path:
        sys.path.insert(0, p)

import numpy as np                                                       # noqa: E402
import torch                                                             # noqa: E402
import yaml                                                              # noqa: E402

from src.stroke_multimodal import config as C                           # noqa: E402
from src.stroke_multimodal import input_adapter as IA                   # noqa: E402
from src.stroke_multimodal import encoders as EN                        # noqa: E402
from src.stroke_multimodal import model as MM                           # noqa: E402
from src.stroke_multimodal import training as TR                        # noqa: E402
from src.stroke_multimodal import inference as INF                      # noqa: E402
from src.stroke_multimodal import export as EX                          # noqa: E402
from src.stroke_multimodal import fingerprint as FP                     # noqa: E402
from src.stroke_multimodal import gates as GT                           # noqa: E402
from src.stroke_multimodal import losses as LS                          # noqa: E402
from src.stroke_multimodal import calibration as CAL                    # noqa: E402

PASSED, FAILED = [], []
CORPUS = os.path.join(ROOT, "outputs", "stroke_multimodal", "corpus_phase5e.npz")
CFG = os.path.join(ROOT, "configs", "stroke_multimodal")
FROZEN = ["Smash", "Drop", "Clear", "Drive", "Lift", "Net Shot", "High Serve", "Flick Serve",
          "Low Serve"]
TMP = tempfile.mkdtemp(prefix="stroke_mm_test_")
CPU = torch.device("cpu")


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


def cfg(name, **over):
    with open(os.path.join(CFG, name), encoding="utf-8") as fh:
        c = yaml.safe_load(fh)
    c["training"].update(epochs=2, amp=False, batch_size=64)
    c.update(over)
    return c


def small_corpus():
    """Whole videos per partition from the real corpus -> a TMP npz + meta (same format)."""
    z = np.load(CORPUS)
    meta = json.load(open(CORPUS + ".meta.json", encoding="utf-8"))
    keys = [str(k) for k in z["keys"]]
    full = TR.Corpus(CORPUS)
    part = TR.experimental_split(full)["partition"]
    want = {"train": 6, "val": 3, "test": 3, "unseen_video_test": 2}
    chosen, seen = set(), {}
    for i, (k, p) in enumerate(zip(keys, part)):
        v = meta["rows"][k]["video"]
        if v in chosen:
            continue
        if seen.get(p, 0) < want[p]:
            chosen.add(v)
            seen[p] = seen.get(p, 0) + 1
    sel = np.array([i for i, k in enumerate(keys) if meta["rows"][k]["video"] in chosen])
    out = os.path.join(TMP, "corpus_small.npz")
    np.savez_compressed(out, **{a: z[a][sel] for a in z.files})
    m = dict(meta)
    m["rows"] = {keys[i]: meta["rows"][keys[i]] for i in sel}
    m["evidence"] = {keys[i]: meta["evidence"][keys[i]] for i in sel}
    json.dump(m, open(out + ".meta.json", "w", encoding="utf-8"))
    return out, full


def sample_of(corpus, i):
    a = {k: corpus.arrays[k][i] for k in TR.ARRAYS}
    a = {k: (v.astype(bool) if k.endswith("mask") else v.astype(np.float32)) for k, v in a.items()}
    return IA.StrokeSample(sample_id=corpus.keys[i], video_id=corpus.rows[i]["video"],
                           match_id=corpus.rows[i]["match"], player_id=corpus.rows[i].get("hitter"),
                           contact_frame=100, class_id=int(corpus.y[i]),
                           evidence=dict(corpus.evidence[i]), **a)


# ==================================================================== contracts
def t_contracts():
    m = C.class_mapping()
    check("class order is frozen: %s" % ", ".join(FROZEN), list(C.CLASS_NAMES) == FROZEN
          and [c["id"] for c in m["classes"]] == list(range(9)))
    check("class mapping agrees with config/stroke_attribute_schema.json", True)  # raised above
    bad = os.path.join(TMP, "reordered.json")
    mm = copy.deepcopy(m)
    mm["classes"][0], mm["classes"][1] = mm["classes"][1], mm["classes"][0]
    json.dump(mm, open(bad, "w", encoding="utf-8"))
    saved = C.CLASS_MAPPING_PATH
    try:
        C.CLASS_MAPPING_PATH = bad
        check("a silently reordered class mapping is refused (ContractError)",
              raises(C.class_mapping, C.ContractError))
    finally:
        C.CLASS_MAPPING_PATH = saved
    never = set(m.get("never_a_class") or [])
    check("lob / generic serve / forehand / backhand are listed as never-a-class",
          {"lob", "serve", "forehand", "backhand"} <= never
          and not ({"lob", "serve", "generic_serve", "forehand", "backhand"}
                   & set(C.CLASS_KEYS)))
    fs = C.feature_schema()
    check("104-feature contract unchanged (%s, 104 names)" % fs["version"],
          fs["version"] == "stroke_temporal_features/1" and len(fs["names"]) == 104)
    sk = C.skeleton()
    check("pose graph: 17 joints, 19 edges, from the pinned ViTPose config",
          len(sk["joints"]) == 17 and len(sk["edges"]) == 19)
    A = EN.adjacency(17, sk["edges"])
    check("adjacency symmetric with self-loops", bool((A == A.T).all()) and
          bool((torch.diag(A) == 1).all()) and int(A.sum()) == 17 + 2 * 19)


# ==================================================================== adapter / masks
def t_adapter(corpus):
    s = sample_of(corpus, 0)
    check("real StrokeSample shapes: [31,104] / [31,17,3] / [31,17] / [31,5] / [31,8]",
          s.engineered_features.shape == (31, 104) and s.pose.shape == (31, 17, 3)
          and s.shuttle.shape == (31, 17) and s.racket.shape == (31, 5)
          and s.context.shape == (31, 8))
    check("adapter rejects a [30,104] window",
          raises(lambda: IA.make_sample(np.zeros((30, 104), np.float32),
                                        {"event_id": "x", "contact_frame": 0}), IA.AdapterError))
    X = np.zeros((31, 104), np.float32)
    X[0, 0] = np.nan
    check("adapter rejects non-finite input",
          raises(lambda: IA.make_sample(X, {"event_id": "x", "contact_frame": 0}),
                 IA.AdapterError))
    Xr = corpus.arrays["engineered_features"][0]
    for lab in ("lob", "generic_serve", "forehand", "backhand", "serve"):
        smp = IA.make_sample(Xr, {"event_id": "x", "contact_frame": 0, "class": lab})
        if smp.class_id is not None:
            break
    check("invalid labels (lob/generic_serve/forehand/backhand/serve) get class_id None",
          smp.class_id is None)
    check("no window in the corpus has an unmapped label",
          bool(((corpus.y >= 0) & (corpus.y < 9)).all()))
    check("racket stream is UNAVAILABLE without perception records",
          IA.make_sample(Xr, {"event_id": "x", "contact_frame": 0}).evidence["racket"]
          == "UNAVAILABLE")
    # the builder's _diff takes a CENTRAL difference whenever both neighbours exist, even when
    # the shuttle is absent at t itself - so velocity there is measured, not imputed
    nm = C.feature_schema()["names"]
    X = corpus.arrays["engineered_features"]
    M = corpus.arrays["engineered_mask"]
    p = X[:, :, nm.index("shuttle.present")] > .5
    mv = M[:, :, nm.index("shuttle.vx")]
    both = np.zeros_like(p)
    both[:, 1:-1] = p[:, :-2] & p[:, 2:]
    check("engineered mask mirrors the builder: shuttle.vx measured iff present at t or at "
          "both neighbours", bool((mv == (p | both)).all()))
    check("every MASKED shuttle.vx / player.vx value is exactly 0 (nothing hidden)",
          all(float(np.abs(X[:, :, nm.index(f)][~M[:, :, nm.index(f)]]).max(initial=0)) == 0
              for f in ("shuttle.vx", "player.vx")))
    check("adapter mask on one real window == the corpus mask",
          bool((IA.engineered_mask(Xr, nm) == M[0]).all()))


def t_model(corpus):
    sk = C.skeleton()
    torch.manual_seed(0)
    net = MM.build(cfg("multimodal.yaml"), sk["edges"]).eval()
    corpus.to(CPU)
    b = corpus.batch(np.arange(16), CPU)
    with torch.no_grad():
        o = net(b)
    check("multimodal logits [16, 9], finite", tuple(o["logits"].shape) == (16, 9)
          and bool(torch.isfinite(o["logits"]).all()))
    check("fusion attention spans summary + 4 x 31 tokens",
          tuple(o["attention"].shape) == (16, 1 + 4 * 31))
    enc = net.enc["pose"]
    with torch.no_grad():
        tk, v = enc(b["pose"], b["pose_mask"])
    check("temporal dimension preserved: pose tokens [16, 31, 64]", tuple(tk.shape) == (16, 31, 64))
    # ---- mask propagation: values under a mask cannot change the output
    b2 = {k: v.clone() for k, v in b.items()}
    g = torch.Generator().manual_seed(1)
    for x, m in (("engineered_features", "engineered_mask"), ("shuttle", "shuttle_mask"),
                 ("racket", "racket_mask"), ("context", "context_mask")):
        noise = torch.randn(b2[x].shape, generator=g) * 1e3
        b2[x] = torch.where(b2[m], b2[x], noise)
    pn = torch.randn(b2["pose"].shape, generator=g) * 1e3
    b2["pose"] = torch.where(b2["pose_mask"].unsqueeze(-1), b2["pose"], pn)
    with torch.no_grad():
        o2 = net(b2)
    check("mask propagation: changing every MASKED value leaves logits unchanged",
          torch.allclose(o["logits"], o2["logits"], atol=1e-5))
    # ---- a masked joint contributes nothing to its neighbours
    blk = net.enc["pose"].blocks[0]
    x = torch.randn(2, 4, 31, 17)
    m = torch.ones(2, 31, 17)
    m[:, :, 0] = 0
    x2 = x.clone()
    x2[:, :, :, 0] = 999.0
    with torch.no_grad():
        y1, _ = blk(x * m.unsqueeze(1), m)
        y2, _ = blk(x2 * m.unsqueeze(1), m)
    check("ST-GCN: a masked joint's value does not reach its neighbours",
          torch.allclose(y1[:, :, :, 1:], y2[:, :, :, 1:], atol=1e-5))
    # ---- missing modality / all-missing
    b3 = {k: v.clone() for k, v in b.items()}
    b3["modality_available"][:, 1] = False
    b3["pose_mask"][:] = False
    with torch.no_grad():
        o3 = net(b3)
    check("pose missing: finite logits, and they differ from the pose-present logits",
          bool(torch.isfinite(o3["logits"]).all()) and
          not torch.allclose(o3["logits"], o["logits"]))
    b4 = {k: v.clone() for k, v in b.items()}
    for k in b4:
        if k.endswith("mask"):
            b4[k][:] = False
    b4["modality_available"][:] = False
    with torch.no_grad():
        o4 = net(b4)
    check("ALL modalities missing: finite logits (summary token only), no NaN",
          bool(torch.isfinite(o4["logits"]).all()))
    for arch in ("mlp", "gru", "tcn", "transformer"):
        n = MM.build(cfg("baseline.yaml", arch=arch) if arch != "transformer"
                     else cfg("transformer.yaml"), sk["edges"]).eval()
        with torch.no_grad():
            lo = n(b)["logits"]
        check("baseline %s available: logits [16, 9] finite" % arch,
              tuple(lo.shape) == (16, 9) and bool(torch.isfinite(lo).all()))
    rn = EN.RobustNormaliser(3)
    X = torch.tensor([[[0.0, 1.0, 1e7]] * 31] * 4)
    Mk = torch.ones_like(X, dtype=torch.bool)
    rn.fit(X, Mk)
    z = rn(torch.tensor([[1e7, 1e9, -1e9]]))
    check("RobustNormaliser bounds heavy tails (asinh) without clipping or NaN",
          bool(torch.isfinite(z).all()) and float(z.abs().max()) < 25)
    check("class weights: absent class gets 0, present mean 1",
          (lambda w: w[2] == 0 and abs(w[w > 0].mean() - 1) < 1e-6)(
              LS.class_weights(np.array([10, 5, 0, 20, 1, 1, 1, 1, 1]), "sqrt_inverse")))


# ==================================================================== training
def t_training(small, full):
    meta = json.load(open(small + ".meta.json", encoding="utf-8"))
    for field, val in (("adapter_version", "stroke_multimodal_input/0"),
                       ("feature_schema", "0" * 64)):
        bad = os.path.join(TMP, "bad_%s.npz" % field)
        shutil.copyfile(small, bad)
        json.dump(dict(meta, **{field: val}), open(bad + ".meta.json", "w", encoding="utf-8"))
        check("corpus built under another %s is refused (fail closed)" % field,
              raises(lambda: TR.Corpus(bad), C.ContractError))
    corpus = TR.Corpus(small)
    sp = TR.experimental_split(corpus)
    check("EXPERIMENTAL split is named EXPERIMENTAL and is not a production split",
          sp["name"] == "EXPERIMENTAL" and sp["is_production_split"] is False)
    fs = TR.experimental_split(full)
    check("full EXPERIMENTAL split: 0 videos / 0 matches in two partitions",
          not fs["video_leakage"] and not fs["match_leakage"])
    unseen = {full.rows[i]["dataset"] for i, p in enumerate(fs["partition"])
              if p == "unseen_video_test"}
    check("unseen_video_test is only BFMD's own unseen partition (nothing moved into it)",
          unseen <= {"BFMD"} and all(full.rows[i]["partition"] == "unseen_video_test"
                                     for i, p in enumerate(fs["partition"])
                                     if p == "unseen_video_test"))
    check("player overlap between partitions is REPORTED", "player_overlap" in fs and
          isinstance(fs["player_overlap"].get("train|unseen_video_test"), list))
    # frozen split guards
    fz = os.path.join(TMP, "frozen.json")
    vids = sorted({r["video"] for r in corpus.rows})
    json.dump({"name": "P", "is_production_split": True,
               "videos": {"train": vids, "val": vids[:1]}}, open(fz, "w"))
    check("frozen split: a video in two partitions is refused",
          raises(lambda: TR.frozen_split(corpus, fz), RuntimeError))
    json.dump({"name": "P", "is_production_split": True, "videos": {"train": vids[1:]}},
              open(fz, "w"))
    check("frozen split: a corpus video missing from the split is refused",
          raises(lambda: TR.frozen_split(corpus, fz), RuntimeError))
    json.dump({"name": "P", "is_production_split": True, "videos": {"train": vids}},
              open(fz, "w"))
    check("a frozen production split cannot be used outside PRODUCTION mode",
          raises(lambda: TR.run(cfg("multimodal.yaml"), corpus, mode=C.MODE_TEST,
                                out_root=TMP, device="cpu", split_path=fz), RuntimeError))
    # ---- production gate: refuses BEFORE any output is created
    before = set(os.listdir(TR.TRAIN_ROOT)) if os.path.isdir(TR.TRAIN_ROOT) else set()
    check("PRODUCTION training raises ProductionDatasetNotReady on the current dataset",
          raises(lambda: TR.run(cfg("multimodal.yaml"), corpus, mode=C.MODE_PRODUCTION,
                                device="cpu", split_path=fz), GT.ProductionDatasetNotReady))
    after = set(os.listdir(TR.TRAIN_ROOT)) if os.path.isdir(TR.TRAIN_ROOT) else set()
    check("... and creates no output directory", before == after)
    check("TEST mode may not write under models/ or outputs/stroke_training/",
          raises(lambda: TR.run(cfg("multimodal.yaml"), corpus, mode=C.MODE_TEST,
                                out_root=os.path.join(ROOT, "models", "x")), ValueError)
          and raises(lambda: TR.run(cfg("multimodal.yaml"), corpus, mode=C.MODE_TEST,
                                    out_root=TR.TRAIN_ROOT), ValueError))
    src = open(os.path.join(ROOT, "scripts", "train_stroke_multimodal.py"),
               encoding="utf-8").read()
    check("training CLI has no gate-override flag",
          not any(f in src for f in ("--force", "--override", "--skip-gate", "--ignore-gate",
                                     "--no-gate", "--unsafe")))
    check("training CLI does not offer TEST mode", '"TEST"' not in src and
          "C.MODE_TEST]" not in src)
    # ---- a real (tiny) run
    exp = TR.run(cfg("multimodal.yaml"), corpus, mode=C.MODE_TEST, out_root=TMP, device="cpu")
    for k in ("experiment_id", "git", "dataset_fingerprint", "feature_schema_version",
              "model_config", "optimizer", "learning_rate", "batch_size", "epochs", "seed",
              "normalizer_fingerprint", "class_counts", "training_time_seconds", "gpu",
              "pytorch_version", "cuda_version", "pipeline_fingerprint", "production_gate"):
        if k not in exp:
            check("experiment record has %s" % k, False)
            break
    else:
        check("experiment record has every section-14 field", True)
    check("TEST run labelled not-production", "NOT A PRODUCTION" in exp["label"])
    # ---- normaliser fitted on TRAIN only
    P = np.array(sp["partition"])
    tri = np.where(P == "train")[0]
    rn = EN.RobustNormaliser(104).fit(
        torch.as_tensor(corpus.arrays["engineered_features"][tri]).float(),
        torch.as_tensor(corpus.arrays["engineered_mask"][tri]).bool())
    check("engineered normaliser == one fitted on the TRAIN rows alone",
          np.allclose(exp["normalisers"]["engineered"]["centre"], rn.centre.numpy())
          and np.allclose(exp["normalisers"]["engineered"]["scale"], rn.scale.numpy()))
    c2 = TR.Corpus(small)
    noise = np.random.default_rng(0).normal(0, 1e4, c2.arrays["engineered_features"].shape)
    keep = (P == "train")[:, None, None]
    c2.arrays["engineered_features"] = np.where(keep, c2.arrays["engineered_features"],
                                                noise).astype(np.float32)
    net = MM.build(cfg("multimodal.yaml"), C.skeleton()["edges"])
    nd = TR.fit_normalisers(net, c2, tri, CPU)
    check("normaliser leakage: rewriting every val/test/unseen value changes nothing",
          nd["engineered"]["sha256"] == exp["normalisers"]["engineered"]["sha256"])
    check("class weights come from TRAIN counts", exp["class_counts_train"] == {
        C.CLASS_NAMES[i]: int(((P == "train") & (corpus.y == i)).sum()) for i in range(9)})
    # ---- resume == straight
    a = TR.run(cfg("multimodal.yaml"), corpus, mode=C.MODE_TEST, out_root=TMP + "/a",
               device="cpu")
    i = TR.run(cfg("multimodal.yaml"), corpus, mode=C.MODE_TEST, out_root=TMP + "/b",
               device="cpu", stop_after=1)
    b = TR.run(cfg("multimodal.yaml"), corpus, mode=C.MODE_TEST, out_root=TMP + "/b",
               device="cpu", resume=True)
    check("interrupt + resume reproduces the straight run exactly",
          i.get("interrupted") and [h["val_macro_f1"] for h in a["history"]] ==
          [h["val_macro_f1"] for h in b["history"]])
    return exp, corpus


# ==================================================================== inference / export
def t_inference(exp, corpus):
    ck = os.path.join(exp["out_dir"], "model.pt")
    fp = exp["pipeline_fingerprint"]
    check("a TEST/EXPERIMENTAL checkpoint is refused without allow_experimental",
          raises(lambda: INF.StrokeClassifier(ck, device="cpu", current_fingerprint=fp),
                 INF.ExperimentalModelRefused))
    clf = INF.StrokeClassifier(ck, device="cpu", allow_experimental=True, current_fingerprint=fp)
    s = sample_of(corpus, 3)
    r1, r2 = clf.predict(s), clf.predict(s)
    clf2 = INF.StrokeClassifier(ck, device="cpu", allow_experimental=True,
                                current_fingerprint=fp)
    check("deterministic inference (same instance twice, two instances)",
          r1["probabilities"] == r2["probabilities"] ==
          clf2.predict(s)["probabilities"])
    need = {"stroke_class", "class_id", "confidence", "probabilities", "evidence",
            "model_version", "pipeline_fingerprint", "dataset_version",
            "feature_schema_version", "review_state"}
    check("result carries the brief's fields + versions", need <= set(r1))
    check("result class is a frozen class, or None with REVIEW_REQUIRED",
          r1["stroke_class"] in FROZEN or (r1["stroke_class"] is None and
                                            r1["review_state"] == C.REVIEW_REQUIRED))
    check("result labelled with its non-production mode", "TEST" in r1["model_version"]
          and "NOT A PRODUCTION" in r1["model_status"])
    corpus.to(CPU)
    with torch.no_grad():
        lg = clf.net(corpus.batch(np.array([3]), CPU))["logits"].numpy()
    from src.stroke_multimodal import metrics as MT
    check("inference equivalence: API probabilities == softmax(net logits / T)",
          np.allclose(MT.softmax(lg, clf.temperature)[0],
                      [r1["probabilities"][n] for n in FROZEN], atol=1e-6))
    s_bad = sample_of(corpus, 3)
    s_bad.pose = s_bad.pose[:30]
    check("invalid tensor shape -> InvalidInput", raises(lambda: clf.predict(s_bad),
                                                         INF.InvalidInput))
    s_miss = sample_of(corpus, 3)
    s_miss.racket = None
    check("missing required input -> MissingInput", raises(lambda: clf.predict(s_miss),
                                                           INF.MissingInput))
    s_ev = sample_of(corpus, 3)
    s_ev.evidence = dict(s_ev.evidence, pose="GUESSED")
    check("unknown evidence state -> MissingInput", raises(lambda: clf.predict(s_ev),
                                                           INF.MissingInput))
    s_none = sample_of(corpus, 3)
    for k in ("pose", "shuttle", "racket"):
        s_none.evidence[k] = "MISSING"
    r = clf.predict(s_none)
    check("no pose and no shuttle evidence -> REVIEW_REQUIRED with no stroke class",
          r["review_state"] == C.REVIEW_REQUIRED and r["stroke_class"] is None
          and r["class_id"] is None)
    check("evidence reports state, never an explanation",
          all(set(v) == {"state", "measured_fraction"} for v in r["evidence"].values()))
    ev = INF.coach_event(r1, s)
    check("coach event: units + evidence states; rally id UNAVAILABLE, not invented",
          ev["rally_id"] is None and ev["rally_id_state"] == "UNAVAILABLE"
          and "unit" in ev["shuttle_speed"] and ev["shuttle_speed"]["state"] in
          ("MEASURED", "MISSING"))
    # ---- fail-closed loading
    fp_bad = copy.deepcopy(fp)
    fp_bad["fingerprint"] = "0" * 64
    k0 = sorted(fp_bad["files_sha256"])[0]
    fp_bad["files_sha256"][k0] = "f" * 64
    check("pipeline fingerprint mismatch -> FingerprintMismatch (fail closed)",
          raises(lambda: INF.StrokeClassifier(ck, device="cpu", allow_experimental=True,
                                              current_fingerprint=fp_bad),
                 FP.FingerprintMismatch))
    check("FP.verify passes on an identical fingerprint", FP.verify(fp, fp) == fp)
    ckd = torch.load(ck, map_location="cpu", weights_only=True)

    def tampered(mut, name):
        d = copy.deepcopy(ckd)
        mut(d)
        p = os.path.join(TMP, name)
        torch.save(d, p)
        return p
    p1 = tampered(lambda d: d["class_mapping"]["classes"].reverse(), "cm.pt")
    check("checkpoint with a reordered class mapping -> UnknownClassMapping",
          raises(lambda: INF.StrokeClassifier(p1, device="cpu", allow_experimental=True,
                                              current_fingerprint=fp), INF.UnknownClassMapping))
    p2 = tampered(lambda d: d["feature_schema"].update(sha256="0" * 64), "fs.pt")
    check("checkpoint with another feature schema -> FeatureSchemaMismatch",
          raises(lambda: INF.StrokeClassifier(p2, device="cpu", allow_experimental=True,
                                              current_fingerprint=fp),
                 INF.FeatureSchemaMismatch))
    p3 = tampered(lambda d: d.pop("pipeline_fingerprint"), "nofp.pt")
    check("checkpoint without a fingerprint -> IncompatibleCheckpoint",
          raises(lambda: INF.StrokeClassifier(p3, device="cpu", allow_experimental=True,
                                              current_fingerprint=fp),
                 INF.IncompatibleCheckpoint))
    p4 = tampered(lambda d: d["config"].update(d_model=32), "arch.pt")
    check("weights that do not fit the configured model -> IncompatibleCheckpoint",
          raises(lambda: INF.StrokeClassifier(p4, device="cpu", allow_experimental=True,
                                              current_fingerprint=fp),
                 INF.IncompatibleCheckpoint))
    # ---- export
    b = corpus.batch(np.arange(24), CPU)
    out = os.path.join(TMP, "export")
    rep = EX.export(ck, b, out_dir=out)
    check("checkpoint loading round trip: exported model.pt loads in the inference API",
          INF.StrokeClassifier(os.path.join(out, "model.pt"), device="cpu",
                               allow_experimental=True, current_fingerprint=fp) is not None)
    ts = rep["forms"]["torchscript"]
    check("TorchScript within tolerance on real + masked-modality windows (max %.1e)"
          % ts.get("max_abs_diff", -1), ts["status"] == "OK")
    tsm = torch.jit.load(os.path.join(out, "model.ts"))
    bm = EX.with_masked_copies(b)
    with torch.no_grad():
        y = tsm(*[bm[k] for k in EX.INPUTS])
    check("TorchScript is not a constant trace: masked copies change the logits",
          not torch.allclose(y[:8], y[24:32]))
    onnx = rep["forms"]["onnx"]
    check("ONNX export: %s" % onnx["status"],
          onnx["status"] == "OK" if importlib.util.find_spec("onnx") and
          importlib.util.find_spec("onnxruntime") else onnx["status"] in
          ("NOT_AVAILABLE", "EXPORTED_UNVERIFIED") and onnx.get("why"))
    need = {"model.pt", "model.ts", "config.yaml", "class_mapping.json", "normalizer.json",
            "pipeline_fingerprint.json", "model_card.md", "export_report.json"}
    check("export writes the artifact set", need <= set(os.listdir(out)))
    check("model card says NOT A PRODUCTION MODEL",
          "NOT A PRODUCTION MODEL" in open(os.path.join(out, "model_card.md"),
                                           encoding="utf-8").read())
    check("exports are immutable (existing directory refused)",
          raises(lambda: EX.export(ck, b, out_dir=out), EX.ExportRefused))
    check("a non-production checkpoint cannot be exported into models/stroke_classifier/",
          raises(lambda: EX.export(ck, b, out_dir=os.path.join(EX.PRODUCTION_ROOT, "t")),
                 EX.ExportRefused) and not os.path.exists(os.path.join(EX.PRODUCTION_ROOT, "t")))


# ==================================================================== gates / calibration
def t_gates():
    s = GT.status()
    check("gate refuses the current dataset (%d failures)" % len(s["failures"]),
          not s["ready"] and len(s["failures"]) >= 1)
    check("source-independence gate is the frozen Cramer's V < 0.5, not an AUC",
          "cramers_v_below_0_5_frozen_gate" in GT.REQUIRED and
          not any("auc" in k.lower() for k in GT.REQUIRED))
    feats = os.path.join(TMP, "feats.npz")
    np.savez(feats, a=np.zeros(3))
    import hashlib
    sha = hashlib.sha256(open(feats, "rb").read()).hexdigest()
    st = os.path.join(TMP, "status.json")
    good = {"final_status": "READY_FOR_SPLIT", "unified_features_sha256": sha,
            "gates": {k: True for k in GT.REQUIRED if k != "feature_artifact_fresh"}}
    json.dump(good, open(st, "w"))
    check("all gates true + fresh artifact -> ready",
          GT.status(st, feats)["ready"] and GT.assert_production_ready(st, feats)["ready"])
    for k in list(good["gates"])[:3] + ["cramers_v_below_0_5_frozen_gate"]:
        bad = copy.deepcopy(good)
        bad["gates"][k] = False
        json.dump(bad, open(st, "w"))
        if not raises(lambda: GT.assert_production_ready(st, feats), GT.ProductionDatasetNotReady):
            check("one failing gate (%s) blocks" % k, False)
            break
    else:
        check("any single failing gate blocks production", True)
    np.savez(feats, a=np.ones(3))
    json.dump(good, open(st, "w"))
    check("a feature artifact changed after the status was written blocks (freshness)",
          raises(lambda: GT.assert_production_ready(st, feats), GT.ProductionDatasetNotReady))
    bad = copy.deepcopy(good)
    bad.pop("unified_features_sha256")
    json.dump(bad, open(st, "w"))
    check("a status that records no feature sha blocks (freshness unproven)",
          not GT.status(st, feats)["ready"])
    rng = np.random.default_rng(0)
    y = rng.integers(0, 9, 600)
    logits = rng.normal(0, 1, (600, 9))
    logits[np.arange(600), y] += 2.0
    over = logits * 6.0                                    # badly over-confident
    vids = ["v%d" % (i % 40) for i in range(600)]
    d = CAL.decide_temperature(over, y, vids)
    check("temperature scaling adopted for over-confident logits (T > 1), decided on val folds",
          d["adopted"] and d["temperature"] > 1 and len(d["folds"]) == 2)


def main():
    if not os.path.exists(CORPUS):
        print("  FAIL  corpus missing: %s" % CORPUS)
        return 1
    try:
        t_contracts()
        small, full = small_corpus()
        t_adapter(full)
        t_model(full)
        exp, corpus = t_training(small, full)
        t_inference(exp, corpus)
        t_gates()
    finally:
        shutil.rmtree(TMP, ignore_errors=True)
    print()
    print("%d passed, %d failed" % (len(PASSED), len(FAILED)))
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())
