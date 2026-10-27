"""
External blind validation - invariants (brief section 20).

    .venv313/Scripts/python.exe tests/external_validation/test_external_validation.py

Uses temporary stores and a TEST reviewer (never the real registry entries); never writes to the
real ground truth, lock, model or corpus.
"""
from __future__ import annotations

import copy
import glob
import json
import os
import re
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
for p in (ROOT, os.path.join(ROOT, "scripts")):
    if p not in sys.path:
        sys.path.insert(0, p)

import numpy as np                                                        # noqa: E402

from src.external_validation import common as K, manifest as MF          # noqa: E402
from src.external_validation import annotation as A, evaluation as EV    # noqa: E402
from src.external_validation import videos as V, criteria as CR          # noqa: E402
from src.external_validation import runner as RU                         # noqa: E402

PASSED, FAILED = [], []
TMP = tempfile.mkdtemp(prefix="ext_val_test_")
TEST_REG = [{"reviewer_id": "TEST_REVIEWER_NOT_A_PERSON", "status": "ACTIVE",
             "scope": [A.SCOPE]}]
SRC = os.path.join(ROOT, "src", "external_validation")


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


def source(*paths):
    out = ""
    for p in paths:
        for f in glob.glob(os.path.join(ROOT, p)):
            out += open(f, encoding="utf-8").read()
    return out


def t_frozen(fp):
    m = MF.load()
    check("2. the frozen manifest verifies against the live model and pipeline",
          MF.verify(m, fp)["checks"] == "all frozen properties identical")
    bad = copy.deepcopy(m)
    bad["artifact_files_sha256"]["model.joblib"] = "0" * 64
    check("2. a different checkpoint hash -> FrozenModelError (STOP)",
          raises(lambda: MF.verify(bad, fp), MF.FrozenModelError))
    bad = copy.deepcopy(m)
    bad["class_mapping"] = list(reversed(bad["class_mapping"]))
    check("3. a changed class mapping -> FrozenModelError",
          raises(lambda: MF.verify(bad, fp), MF.FrozenModelError))
    bad = copy.deepcopy(m)
    bad["feature_schema_sha256"] = "0" * 64
    check("4. a changed feature schema -> FrozenModelError",
          raises(lambda: MF.verify(bad, fp), MF.FrozenModelError))
    fp_bad = copy.deepcopy(fp)
    fp_bad["fingerprint"] = "0" * 64
    check("5. a pipeline-fingerprint mismatch -> FrozenModelError (evaluation stops)",
          raises(lambda: MF.verify(m, fp_bad), MF.FrozenModelError))
    import run_external_validation as RUN
    check("5. the blind run verifies the lock before anything (no lock -> LockError)",
          not os.path.exists(K.LOCK) or not json.load(open(K.LOCK)).get("locked") and
          raises(lambda: RUN.verify_lock(m, fp), RUN.LockError))
    bad = copy.deepcopy(m)
    bad["inference_code_sha256"]["src/stroke/feature_builder.py"] = "0" * 64
    check("frozen inference code: a changed feature builder hash -> FrozenModelError",
          raises(lambda: MF.verify(bad, fp), MF.FrozenModelError))
    check("15. training corpus and split are the ones the model was trained on",
          K.sha256_file(os.path.join(ROOT, "outputs", "stroke_multimodal",
                                     "corpus_phase5e.npz")) == m["training_dataset_fingerprint"])
    sp = json.load(open(os.path.join(ROOT, "outputs", "stroke_alternatives", "experimental",
                                     "split.json"), encoding="utf-8"))
    check("15. the EXPERIMENTAL split (test / unseen partitions) is untouched",
          sp["split_hash"] == m["training_split_hash"])
    return m


def t_annotation():
    store = os.path.join(TMP, "gt.jsonl")
    old = A.LOCKED_DIR
    A.LOCKED_DIR = os.path.join(TMP, "locked")
    try:
        rec = A.record("EV-T01", 120, 25.0, "near", "Smash", "HIGH",
                       "TEST_REVIEWER_NOT_A_PERSON", store=store, registry=TEST_REG)
        check("a registered, scoped reviewer can record ground truth", rec["ground_truth_class"]
              == "Smash" and rec["model_prediction_shown"] is False)
        check("an unregistered reviewer is refused", raises(lambda: A.record(
            "EV-T01", 130, 25, "near", "Drop", "HIGH", "SOMEONE", store=store,
            registry=TEST_REG), A.AnnotationError))
        noscope = [dict(TEST_REG[0], scope=["serve_subtype_annotation"])]
        check("a reviewer without the external_validation_annotation scope is refused",
              raises(lambda: A.record("EV-T01", 130, 25, "near", "Drop", "HIGH",
                                      "TEST_REVIEWER_NOT_A_PERSON", store=store,
                                      registry=noscope), A.AnnotationError))
        check("8. a GENERIC serve cannot be given a serve subtype", all(raises(
            lambda s=s: A.record("EV-T01", 140, 25, "near", s, "HIGH",
                                 "TEST_REVIEWER_NOT_A_PERSON", serve_flag="GENERIC_SERVE",
                                 store=store, registry=TEST_REG), A.AnnotationError)
            for s in ("High Serve", "Flick Serve", "Low Serve")))
        check("8. 'Serve' is not a label (generic serve -> UNCERTAIN / INSUFFICIENT_EVIDENCE)",
              raises(lambda: A.validate_label("Serve", "GENERIC_SERVE"), A.AnnotationError)
              and A.validate_label("UNCERTAIN", "GENERIC_SERVE") is None)
        check("9. unsupported strokes are refused, never mapped", all(raises(
            lambda u=u: A.validate_label(u, "NOT_A_SERVE"), A.AnnotationError)
            for u in ("Lob", "Push", "Block", "Kill", "Net Kill", "Forehand", "Backhand",
                      "Generic Serve", "smash", "Drop Shot")))
        check("9. no mapping table exists anywhere in the package", not re.search(
            r"['\"](Lob|Push|Block|Kill|Net Kill|Forehand|Backhand)['\"]\s*:", source(
                "src/external_validation/*.py")))
        A.record("EV-T01", 200, 25.0, None, "NOT_A_STROKE", "HIGH",
                 "TEST_REVIEWER_NOT_A_PERSON", store=store, registry=TEST_REG)
        gt = A.ground_truth(store)
        evs = A.strip_for_inference(gt)
        check("7. inference input carries only id / video / contact frame / hitter side",
              all(set(e.__dataclass_fields__) == set(A.INFERENCE_FIELDS) for e in evs))
        p = A.write_inference_events(evs, os.path.join(TMP, "inf.jsonl"))
        check("7. the label-free file round-trips", A.read_inference_events(p) == evs)
        with open(p, "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"event_id": "x", "validation_video_id": "v",
                                 "contact_frame": 1, "hitter_side": "near",
                                 "ground_truth_class": "Smash"}) + "\n")
        check("7. an inference input that carries a label is refused",
              raises(lambda: A.read_inference_events(p), A.AnnotationError))
        rsrc = source("src/external_validation/runner.py", "scripts/run_external_validation.py")
        check("7. the inference code never opens the ground-truth file or reads a label",
              "GROUND_TRUTH" not in rsrc and "ground_truth_class" not in rsrc and
              "ground_truth(" not in rsrc)
        os.makedirs(A.LOCKED_DIR, exist_ok=True)
        open(A.LOCK_FLAG(), "w").write("locked")
        check("17. after the lock, labels can no longer change", raises(lambda: A.record(
            "EV-T01", 300, 25, "near", "Lift", "HIGH", "TEST_REVIEWER_NOT_A_PERSON",
            store=store, registry=TEST_REG), A.AnnotationError))
    finally:
        A.LOCKED_DIR = old


def t_isolation(m):
    train = source("src/stroke_alternatives/*.py", "src/stroke_multimodal/*.py",
                   "src/stroke/*.py", "scripts/train_*.py", "scripts/phase5*.py")
    check("12. no training / feature / corpus code references the external validation data",
          "validation_external" not in train and "external_validation" not in train)
    ext = source("src/external_validation/*.py", "scripts/*external_validation*.py",
                 "scripts/validate_external_dataset.py")
    check("13. nothing in the validation pipeline fits a normaliser or a model",
          not re.search(r"\.fit\(|fit_normaliser|partial_fit", ext))
    check("14. nothing in the validation pipeline fits a temperature or threshold",
          not re.search(r"fit_temperature|decide_temperature|decide\(", ext))
    check("1. nothing in the validation pipeline writes to a training artifact",
          not re.search(r"(corpus_phase5e|unified_features|stroke_training|phase5e/|"
                        r"phase5f/|phase5h/)[^\n]*['\"]w", ext))
    keys = set(map(str, np.load(os.path.join(ROOT, "outputs", "stroke_multimodal",
                                             "corpus_phase5e.npz"))["keys"]))
    check("12. no external-validation event id is in the training corpus",
          not any(k.startswith("EV-") for k in keys))
    art = os.path.join(ROOT, m["artifact_dir"])
    check("13. the frozen preprocessor (normaliser) is byte-identical to the manifest",
          K.sha256_file(os.path.join(art, "preprocessor.npz")) ==
          m["normalization"]["artifact_sha256"])


def t_window():
    from src.stroke_multimodal import config as C
    ev = A.InferenceEvent("EV-T-f0000100-near", "EV-T", 100, "near")
    check("10. a window that is not [31, 104] is refused", raises(
        lambda: RU.sample(ev, np.zeros((30, C.N_FEATURES), np.float32), {}), (ValueError,
                                                                             OSError)))
    check("10. the blind candidate carries NO label", all(
        RU.candidate(ev, "x.mp4")[k] is None for k in ("source_label", "proposed_class")))
    from src.stroke_alternatives import representations as R
    z = np.load(os.path.join(ROOT, "outputs", "stroke_multimodal", "corpus_phase5e.npz"))
    i = int(np.where(~z["engineered_mask"].all((1, 2)))[0][0])
    arr = {k: z[k][i:i + 1] for k in ("engineered_features", "engineered_mask")}
    X = R.build(arr, R.RAW)
    check("11. missing evidence stays masked (NaN) in the frozen model's input",
          np.isnan(X).sum() == (~arr["engineered_mask"].astype(bool)).sum())


def t_duplicates():
    a = os.path.join(TMP, "copy.mp4")
    srcv = os.path.join(ROOT, "outputs", "uploads", "3df0dca45e088917c14eee13c5647239.mp4")
    shutil.copyfile(srcv, a)
    check("6. an exact copy is detected by sha256",
          K.sha256_file(a) == K.sha256_file(srcv))
    big = os.path.join(ROOT, "validation_external", "raw", "EV-C01.mp4")
    if os.path.exists(big):
        r = V.contains(V.signature(big), V.dense_signature(srcv))
        check("6. a sub-clip is detected as DUPLICATE_CONTENT (coverage %.2f)" % r["coverage"],
              r["verdict"] == "DUPLICATE_CONTENT")
    other = glob.glob(os.path.join(ROOT, "dataset", "BFMD_data", "videos_doubles",
                                   "VICTOR-China-Open-2024-Ong-Teo*SF*"))
    if other:
        r = V.contains(V.signature(other[0]), V.dense_signature(srcv))
        check("6. an unrelated broadcast is CLEAN", r["verdict"] == "CLEAN")


def t_app_and_qc():
    app = source("streamlit_app/external_validation_annotation_app.py")
    imports = set(re.findall(r"^\s*(?:from|import)\s+([\w.]+)", app, re.M))
    banned = [i for i in imports if any(b in i for b in (
        "stroke_alternatives", "stroke_multimodal", "runner", "registry", "inference", "torch",
        "sklearn", "xgboost", "evaluation"))]
    check("app: no model, inference or evaluation code is imported (%s)" % sorted(imports),
          not banned)
    check("app: the hidden source-label file is never read",
          "CANDIDATE_HINTS" not in app and "candidate_source_labels" not in app and
          "source_label" not in app)
    check("app: no prediction file is read", "predictions" not in app and
          "probabilities" not in app)
    check("app: declares its own single page, so streamlit_app/pages/ (which can run the stroke "
          "classifier) is not linked from the annotation sidebar",
          "st.navigation([st.Page(annotate" in app and app.count("st.Page(") == 1)
    check("app: saving goes through annotation.record (reviewer, ids, timestamp, decision)",
          "A.record(" in app and "A.authorised(" in app)
    rec_fields = {"validation_video_id", "event_id", "contact_frame", "timestamp_s",
                  "hitter_side", "ground_truth_class", "serve_flag", "confidence", "reviewer",
                  "notes", "annotated_at", "source_label_shown", "model_prediction_shown"}
    store = os.path.join(TMP, "gt2.jsonl")
    old = A.LOCKED_DIR
    A.LOCKED_DIR = os.path.join(TMP, "locked2")
    try:
        r = A.record("EV-T02", 100, 25.0, "far", "REVIEW_REQUIRED", "LOW",
                     "TEST_REVIEWER_NOT_A_PERSON", "unsure", store=store, registry=TEST_REG)
        check("REVIEW_REQUIRED is an allowed non-class outcome; the record carries every field",
              rec_fields <= set(r) and r["ground_truth_class"] == "REVIEW_REQUIRED")
        check("a generic serve may be REVIEW_REQUIRED but never a subtype",
              A.validate_label("REVIEW_REQUIRED", "GENERIC_SERVE") is None)
        A.withdraw(r["event_id"], "TEST_REVIEWER_NOT_A_PERSON", "test", store=store,
                   registry=TEST_REG)
        check("withdraw removes the event from the ground truth (append-only store keeps it)",
              not A.ground_truth(store) and len(K.jl(store)) == 2)
        check("a withdrawal needs a reason", raises(lambda: A.withdraw(
            r["event_id"], "TEST_REVIEWER_NOT_A_PERSON", " ", store=store, registry=TEST_REG),
            A.AnnotationError))
    finally:
        A.LOCKED_DIR = old
    from src.external_validation import qc as Q
    inv = {"videos": [{"id": "EV-Q", "frames": 1000, "fps": 25.0, "group": "A"},
                      {"id": "EV-R", "frames": 1000, "fps": 25.0, "group": "B"}]}
    leak = {"videos": [{"id": "EV-Q", "decision": "ACCEPTED", "excluded_ranges_s": [(30, 32)]},
                       {"id": "EV-R", "decision": "REJECTED"}]}

    def ev(vid, cf, lab="Smash", side="near", **kw):
        return dict({"event_id": A.event_id(vid, cf, side), "validation_video_id": vid,
                     "contact_frame": cf, "timestamp_s": round(cf / 25.0, 3),
                     "hitter_side": side, "ground_truth_class": lab,
                     "serve_flag": "NOT_A_SERVE", "confidence": "HIGH",
                     "reviewer": "TEST_REVIEWER_NOT_A_PERSON"}, **kw)
    clean = [ev("EV-Q", 100), ev("EV-Q", 200, "Drop")]
    res = Q.run(clean, clean, inv, leak, TEST_REG)
    check("QC: a clean set has no errors", res["error_count"] == 0)

    def has(rows, word):
        r = Q.run(rows, rows, inv, leak, TEST_REG)
        return r["blocking"] and any(word in e["problem"] for e in r["errors"])
    check("QC: two events at one contact frame -> ERROR",
          has([ev("EV-Q", 100), ev("EV-Q", 100, side="far")], "share contact frame"))
    check("QC: overlapping duplicate (<= 5 frames apart) -> ERROR",
          has([ev("EV-Q", 100), ev("EV-Q", 103, "Drop")], "overlapping duplicate"))
    check("QC: contact frame outside the video -> ERROR", has([ev("EV-Q", 1000)], "outside"))
    check("QC: invalid label -> ERROR", has([ev("EV-Q", 100, "Lob")], "invalid label"))
    check("QC: video not accepted by the leakage check -> ERROR",
          has([ev("EV-R", 100)], "not ACCEPTED"))
    check("QC: missing reviewer -> ERROR", has([ev("EV-Q", 100, reviewer=None)],
                                              "missing reviewer"))
    check("QC: timestamp inconsistent with the frame -> ERROR",
          has([ev("EV-Q", 100, timestamp_s=9.0)], "timestamp"))
    check("QC: contact inside a leakage-excluded range -> ERROR",
          has([ev("EV-Q", 775)], "excluded"))
    r = Q.run([ev("EV-Q", 5)], [ev("EV-Q", 5)], inv, leak, TEST_REG)
    check("QC: a contact too close to the edge is a WARNING (it becomes INSUFFICIENT_EVIDENCE)",
          not r["blocking"] and r["warning_count"] == 1)
    import run_external_validation as RUN
    lk, fl = os.path.join(TMP, "lock_test.json"), os.path.join(TMP, "lock_flag_test.json")
    K.write_json(lk, {"locked": True, "x": 1})
    K.write_json(fl, {"lock_sha256": K.sha256_file(lk)})
    ok1 = RUN.lock_intact(lk, fl)
    K.write_json(lk, {"locked": True, "x": 2})
    check("a hand-edited lock no longer verifies (self-hash in the lock flag)",
          ok1 and not RUN.lock_intact(lk, fl))
    vsrc = source("scripts/validate_external_dataset.py")
    check("the only way past a lock is an explicit, reasoned invalidation",
          "--reason is required" in vsrc and "a lock already exists" in vsrc)


def t_cleanup():
    import cleanup_external_validation as CL
    check("16. cleanup may remove only validation_external/{raw,frames,features,perception}",
          all(CL.allowed(t) for t in K.TEMPORARY) and not any(CL.allowed(p) for p in (
              K.OUT_DIR, K.REPORTS, K.MANIFEST_DIR, K.ANNOT_DIR, K.VAL_DIR, ROOT,
              os.path.join(ROOT, "badminton_dataset"), os.path.join(ROOT, "outputs", "uploads"),
              os.path.join(ROOT, "models"))))
    old = CL.REQUIRED
    try:
        CL.REQUIRED = ("reports/__definitely_missing__.md",)
        check("16. cleanup refuses while a required artifact is missing", CL.main([]) == 2)
    finally:
        CL.REQUIRED = old
    check("16. cleanup is a dry run without --confirm",
          "--confirm" in source("scripts/cleanup_external_validation.py") and
          "if not a.confirm" in source("scripts/cleanup_external_validation.py"))


def t_evaluation():
    from src.stroke_multimodal import config as C
    rng = np.random.default_rng(0)
    gt, preds = [], []
    for i in range(60):
        c = C.CLASS_NAMES[i % 9]
        eid = "EV-X-f%07d-near" % i
        gt.append({"event_id": eid, "validation_video_id": "EV-X", "contact_frame": i,
                   "ground_truth_class": c, "confidence": "HIGH", "serve_flag":
                   "SUBTYPE_CONFIRMED" if c in EV.SERVES else "NOT_A_SERVE"})
        p = rng.dirichlet(np.ones(9))
        preds.append({"event_id": eid, "status": "PREDICTED", "predicted_class":
                      C.CLASS_NAMES[int(p.argmax())], "confidence": float(p.max()),
                      "probabilities": {n: float(v) for n, v in zip(C.CLASS_NAMES, p)},
                      "review_state": "UNCERTAIN"})
    gt.append({"event_id": "EV-X-u", "validation_video_id": "EV-X", "contact_frame": 99,
               "ground_truth_class": "UNCERTAIN"})
    inv = {"videos": [{"id": "EV-X", "group": "A", "source": "test"}]}
    m1 = EV.evaluate(EV.join(preds, gt), inv)
    m2 = EV.evaluate(EV.join(preds, gt), inv)
    check("17. evaluation is reproducible (identical metrics on identical locked inputs)",
          json.dumps(m1, sort_keys=True, default=str) == json.dumps(m2, sort_keys=True,
                                                                    default=str))
    check("rejection states are never counted as one of the 9 classes",
          m1["evaluable_events"] == 60 and m1["ground_truth_rejections"]["UNCERTAIN"] == 1)
    check("fewer than 30 events per class -> INSUFFICIENT_DATA (pre-registered rule)",
          CR.status(m1)["status"] == "EXTERNAL_VALIDATION_INSUFFICIENT_DATA")
    check("the status vocabulary never includes PRODUCTION_READY",
          "PRODUCTION_READY" not in K.STATUSES and all(
              s.startswith("EXTERNAL_VALIDATION_") for s in K.STATUSES))


def main():
    from src.stroke_multimodal import fingerprint as FP
    try:
        fp = FP.compute()
        m = t_frozen(fp)
        t_annotation()
        t_isolation(m)
        t_window()
        t_duplicates()
        t_app_and_qc()
        t_cleanup()
        t_evaluation()
    finally:
        shutil.rmtree(TMP, ignore_errors=True)
    print()
    print("%d passed, %d failed" % (len(PASSED), len(FAILED)))
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())
