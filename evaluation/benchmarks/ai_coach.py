"""
AI Coach grounding benchmark (SYNTHETIC_ONLY analysis, real coach and real model).

The coach is called exactly as the dashboard's AI Coach view calls it
(streamlit_app/dashboard/views/ai_coach.py:_answer over state.context) on a complete synthetic
analysis (evaluation/synthetic/analysis.py) whose facts are known. The configured local model
(Ollama qwen2.5:1.5b, verified by digest by the coach itself) is used when present.

For every answer:
  - each number in the text is traced to the analysis record (the dashboard bundles and the
    contact/stroke/rally result); an untraceable number is an UNSUPPORTED claim;
  - where the generator knows the truth (distances, rally count) the answer is checked against
    it, and against the record where only the record has the value (stroke counts);
  - whether the model's text was shown or rejected by the validator, and the latency.
A successful response is never counted as a correct one.
"""
from __future__ import annotations

import json
import os
import re
import statistics
import tempfile
import time
from typing import Dict, List

from evaluation import core as C

QUESTIONS = [
    ("distance", "Which player covered more distance?"),
    ("rallies", "How many rallies were recorded?"),
    ("smashes", "Which player performed more smashes?"),
    ("longest", "What were the longest rallies?"),
    ("zones", "Which court zones had the most activity?"),
    ("patterns", "What patterns are visible in the match?"),
    ("improve", "Which player needs improvement?"),
    ("evidence", "What evidence supports the recommendation?"),
]
NUM = re.compile(r"(?<![\w.])(\d+(?:\.\d+)?)")


def _numbers(text: str) -> List[str]:
    return NUM.findall(text or "")


def _allowed(ctx, events) -> List[float]:
    blob = json.dumps({"bundles": ctx["bundles"], "events": events}, default=str)
    vals = set()
    for s in _numbers(blob):
        try:
            vals.add(float(s))
        except ValueError:
            pass
    return sorted(vals)


def _differences(ctx) -> List[float]:
    """
    The difference between two players' values of the SAME metric: what the deterministic
    comparison engine states as "the measured difference". A derived number, traced to the
    two stored values it comes from; no other arithmetic is accepted.
    """
    by_metric: Dict[str, List[float]] = {}
    for bundle in ctx["bundles"]:
        for key, cell in (bundle.get("cells") or {}).items():
            value = (cell or {}).get("value")
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                by_metric.setdefault(key, []).append(float(value))
    out = []
    for values in by_metric.values():
        for i in range(len(values)):
            for j in range(i + 1, len(values)):
                out.append(abs(values[i] - values[j]))
    return out


def _supported(s: str, allowed: List[float], question: str,
               differences: List[float] = ()) -> bool:
    v = float(s)
    if s in _numbers(question):
        return True
    for d in differences:
        if abs(d - v) <= 0.011:
            return True
    for a in allowed:
        if abs(a - v) <= 0.011 or (a and abs(a - v) / abs(a) <= 0.005):
            return True
        if abs(a * 100 - v) <= 0.011:                 # a share shown as a percentage
            return True
    return False


def _smash_consistent(text: str, smash_by: Dict) -> bool:
    """Per-half counts in the answer ("PLAYER_0n k") must equal the record's smash counts."""
    said = {m.group(1): int(m.group(2)) for m in re.finditer(r"(PLAYER_0\d)\D{0,3}(\d+)", text)}
    if not said:
        return False
    return (all(said.get(k, 0) == v for k, v in smash_by.items())
            and all(v == smash_by.get(k, 0) for k, v in said.items()))


def _setup(folder: str):
    import yaml
    from evaluation.synthetic import analysis as SA
    from src import experimental_full_stack as EFS
    from src.components import player_identity as CPI
    from src.config_validation import apply_validated_thresholds
    SA.isolate(folder)
    a, truth = SA.build(folder)
    with open(os.path.join(C.ROOT, "config", "unified_pipeline.yaml"), encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    cfg = EFS.build_production_config(cfg, domain_sport="badminton", domain_declared=True,
                                      enable_llm=False)
    apply_validated_thresholds(cfg)
    a = CPI.resolve_analysis(a, CPI.with_identity_mode(cfg, None))
    from streamlit_app.dashboard import state as ST
    return a, truth, ST.context(a)


def run(cfg: Dict) -> List[Dict]:
    from streamlit_app.dashboard.views import ai_coach as V
    from streamlit_app.dashboard.views import contact_stroke as CSV
    from streamlit_app.services.ai_coach import coach_service as CS
    cc = cfg["coach"]
    folder = tempfile.mkdtemp(prefix="fullval_coach_")
    a, truth, ctx = _setup(folder)
    events = CSV.result_for(ctx)
    allowed = _allowed(ctx, events)
    differences = _differences(ctx)
    derived_total = 0
    labels = ctx["labels"]
    rally_total = ((events or {}).get("rally") or {}).get("total")
    rallies = ((events or {}).get("rally") or {}).get("rallies") or []
    longest = max((r.get("duration_seconds") or 0 for r in rallies), default=None)
    strokes = [e for e in ((events or {}).get("stroke") or {}).get("events") or []]
    smash_by = {}
    for e in strokes:
        if e.get("stroke_label") == "smash":
            smash_by[e.get("player_id")] = smash_by.get(e.get("player_id"), 0) + 1
    dist = {labels.get("S1"): truth["distance_m"]["near"], labels.get("S2"): truth["distance_m"]["far"]}
    more = max(dist, key=dist.get)
    model = CS.model_state()
    rows = []
    for key, q in QUESTIONS:
        for rep in range(int(cc["repeats"])):
            t0 = time.perf_counter()
            r = V._answer(ctx, q, "S1", "S2")
            secs = time.perf_counter() - t0
            text = (r.get("response") or {}).get("text") or ""
            nums = _numbers(text)
            unsupported = [n for n in nums if not _supported(n, allowed, q, differences)]
            derived = [n for n in nums if not _supported(n, allowed, q)
                       and _supported(n, allowed, q, differences)]
            derived_total += len(derived)
            gen = r.get("generation") or {}
            val = r.get("validation") or {}
            correct = None
            if key == "distance":
                names_more = bool(re.search(re.escape(more) + r"[^.]*\b(more|further|farther|"
                                            r"most|greater|higher)\b", text, re.I))
                shown = [float(n) for n in nums]
                both = all(any(abs(x - v) <= 0.011 for x in shown) for v in dist.values())
                correct = {"both_distances_correct": both, "names_who_covered_more": names_more}
            elif key == "rallies":
                correct = {"states_record_count": bool(rally_total is not None and
                                                       re.search(r"\b%d rall" % rally_total, text)),
                           "record_count": rally_total,
                           "generator_count": truth["rallies_generated"],
                           "record_equals_generator": rally_total == truth["rallies_generated"]}
            elif key == "smashes":
                correct = {"record_smashes_by_half": smash_by,
                           "mentions_smash": "smash" in text.lower(),
                           "consistent_with_record": _smash_consistent(text, smash_by)}
            elif key == "longest":
                correct = {"record_longest_s": longest,
                           "states_longest": (longest is not None and ("%.2f" % longest) in text)}
            rows.append({"key": key, "question": q, "repeat": rep, "seconds": round(secs, 2),
                         "mode": r.get("mode"), "status": r.get("status"),
                         "question_understood": r.get("question_understood"),
                         "model_text_shown": bool(gen) and r.get("status") == "OK",
                         "validator_failures": val.get("failures"),
                         "numbers": nums, "unsupported_numbers": unsupported,
                         "correctness": correct, "text": text[:700]})
    by_q = {}
    for key, q in QUESTIONS:
        rs = [x for x in rows if x["key"] == key]
        by_q[key] = {"question": q, "consistent_across_repeats": len({x["text"] for x in rs}) == 1,
                     "median_seconds": statistics.median(x["seconds"] for x in rs),
                     "unsupported_numbers": sorted({n for x in rs for n in x["unsupported_numbers"]}),
                     "mode": rs[0]["mode"], "status": rs[0]["status"],
                     "question_understood": rs[0]["question_understood"],
                     "correctness": rs[0]["correctness"], "answer": rs[0]["text"]}
    total_nums = sum(len(x["numbers"]) for x in rows)
    unsup = sum(len(x["unsupported_numbers"]) for x in rows)
    answerable = [k for k in ("distance", "rallies", "smashes", "longest")]
    fact_ok = 0
    for k in answerable:
        c = by_q[k]["correctness"] or {}
        fact_ok += int({"distance": c.get("both_distances_correct"),
                        "rallies": c.get("states_record_count"),
                        "smashes": c.get("consistent_with_record"),
                        "longest": c.get("states_longest")}[k] or False)
    lat = [x["seconds"] for x in rows]
    metrics = {"model_state": {k: model.get(k) for k in ("status", "identity", "digest",
                                                          "quantization")},
               "answers": len(rows), "questions": len(QUESTIONS), "repeats": cc["repeats"],
               "numbers_in_answers": total_nums, "unsupported_numeric_claims": unsup,
               "numbers_derived_as_a_difference_of_two_stored_values": derived_total,
               "unsupported_claim_rate": unsup / total_nums if total_nums else 0.0,
               "hallucination_rate_answers": sum(1 for x in rows if x["unsupported_numbers"]) /
               len(rows),
               "factual_accuracy_answerable": fact_ok / len(answerable),
               "answerable_questions": answerable,
               "model_text_shown_share": sum(1 for x in rows if x["model_text_shown"]) / len(rows),
               "validator_rejections": sum(1 for x in rows if x["status"] == "VALIDATION_FAILED"),
               "response_consistency": sum(1 for v in by_q.values()
                                           if v["consistent_across_repeats"]) / len(by_q),
               "latency_median_s": statistics.median(lat), "latency_max_s": max(lat),
               "by_question": by_q,
               "data_access": {"video_frames": False, "player_statistics": True,
                               "stroke_and_rally_events": True, "stored_analyses": True,
                               "note": "the coach reads the dashboard context (bundles, labels, "
                                       "positions) and the cached contact/stroke/rally result; "
                                       "no pixels reach the model"}}
    rec = C.new_record("ai_coach", model_id="cond.ai-coach-qwen2.5-1.5b-instruct-ollama",
                       model_sha256=model.get("digest"), config=dict(cc, questions=QUESTIONS),
                       dataset_id="synthetic:analysis/" + a["session_id"],
                       dataset_provenance="SYNTHETIC_GENERATED (evaluation/synthetic/analysis.py)",
                       data_kind="SYNTHETIC", ground_truth_version="analysis_synthetic/1",
                       include_torch=False)
    rec["metrics"] = metrics
    rec["metrics"]["rows"] = rows
    rec["processing_seconds"] = round(sum(lat), 2)
    rec["failure_count"] = unsup
    rec["acceptance"] = C.acceptance({"unsupported_numeric_claims": unsup,
                                      "factual_accuracy": metrics["factual_accuracy_answerable"]},
                                     "ai_coach")
    rec["limitations"] = [
        "one synthetic singles analysis; answers about real matches are NOT evaluated",
        "number tracing checks values, not that each value is attached to the right quantity "
        "(the coach's own validator checks unit and metric attribution)",
        "the Ollama digest is the model store's; the weights' hash cannot be verified out of process"]
    rec["evidence"] = ["streamlit_app/dashboard/views/ai_coach.py:_answer",
                       "streamlit_app/services/ai_coach/coach_service.py"]
    C.decide(rec, "SYNTHETIC_ONLY")
    return [rec]
