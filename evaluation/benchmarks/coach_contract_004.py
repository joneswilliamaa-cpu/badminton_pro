"""
Coach contract benchmark, round 004 (BADMINTON-PRODUCTION-READINESS-004, E4).

Every one of the 13 registry families (its own example question) is asked through the AI Coach
page's own `_answer`, on the synthetic singles analysis, under each data condition below. The
model call is stubbed, so the text checked is the deterministic text every answer can fall back
to; one further pass on complete data uses the real local model (if present) to check that the
validators keep model text grounded.

GROUNDING IS CHECKED BY DECLARATION, NOT BY VALUE
    Each deterministic fact declares the values it states (`facts[].values`). A number in the
    displayed answer that is neither declared by a fact nor written in the question is an
    UNSUPPORTED claim. (The round-003 benchmark matched numbers to any value in the record, and a
    derived 1.89 m matched an unrelated 1.9 s; that tracer is not used here.)

FALSE AVAILABILITY
    Where a condition removes a measurement, its original displayed value must not appear in any
    answer, and the court rule must not call a measurement available that is not.

    python evaluation/benchmarks/coach_contract_004.py [--model]
Writes reports/ROUND004_COACH_BENCHMARK.json.
"""
from __future__ import annotations

import copy
import json
import os
import re
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

OUT = os.path.join(ROOT, "reports", "ROUND004_COACH_BENCHMARK.json")
NUMBER = re.compile(r"(?<![A-Za-z0-9_.])-?\d+(?:\.\d+)?(?![A-Za-z0-9_])")
CONDITIONS = ("complete", "partial", "missing", "conflicting", "unknown_player",
              "uncertain_hitter", "suspected_swap", "invalid_rally", "missing_court_position",
              "unsupported")


CLOCK = re.compile(r"(?<![0-9])[0-9]{1,2}:[0-9]{2}(?:[.][0-9]+)?(?![0-9])")
# player references are names, not numbers: "Player 2", "PLAYER_02", "S1", "D3"
LABEL = re.compile(r"(?:Player|player)[ ]+[0-9]+(?![0-9])|PLAYER_[0-9]+|(?<![A-Za-z0-9_])[SD][0-9](?![A-Za-z0-9_])")


def _numbers(text):
    """Numeric tokens: clock times as one token; player labels are not numbers."""
    text = str(text or "")
    clocks = CLOCK.findall(text)
    rest = LABEL.sub(" ", CLOCK.sub(" ", text))
    return clocks + [m.group(0) for m in NUMBER.finditer(rest)]


def _declared(answer):
    out = set()
    for fact in (answer.get("insights") or {}).get("facts") or []:
        for value in fact.get("values") or []:
            out.update(_numbers(str(value)))
            out.add(str(value))
    return out


def _shown(answer):
    response = answer.get("response")
    if isinstance(response, dict):
        return str(response.get("text") or " ".join(response.get("sentences") or []))
    return str(response or "")


def _strip_cells(bundle, keys):
    bundle = copy.deepcopy(bundle)
    for key in keys:
        (bundle.get("cells") or {}).pop(key, None)
    return bundle


def _ctx_for(condition, base):
    ctx = dict(base)
    ctx["bundles"] = list(base["bundles"])
    ctx["positions"] = dict(base["positions"])
    removed = {}
    if condition in ("partial", "conflicting"):
        from streamlit_app.dashboard import state as ST
        target = ST.bundle_for(base, "S2")
        index = next(i for i, b in enumerate(ctx["bundles"]) if b is target)
        keys = ("movement_distance", "court_coverage") if condition == "partial" \
            else ("court_coverage",)
        for key in keys:
            cell = (ctx["bundles"][index].get("cells") or {}).get(key) or {}
            if cell.get("display"):
                removed["S2." + key] = str(cell["display"])
        ctx["bundles"][index] = _strip_cells(ctx["bundles"][index], keys)
    if condition == "missing":
        for index, bundle in enumerate(ctx["bundles"]):
            for key, cell in (bundle.get("cells") or {}).items():
                if (cell or {}).get("display"):
                    removed["bundle%d.%s" % (index, key)] = str(cell["display"])
            ctx["bundles"][index] = _strip_cells(bundle, list((bundle.get("cells") or {})))
        ctx["positions"] = {}
    if condition == "missing_court_position":
        ctx["positions"] = {}
    return ctx, removed


def _result_for(condition, base_result):
    if condition == "missing":
        return {"events": [], "contact": {"available": False, "events": [],
                                          "message": "No contact data for this condition."},
                "stroke": {"available": False}, "rally": {"available": False, "rallies": []}}
    result = copy.deepcopy(base_result)
    if condition == "uncertain_hitter":
        for row in ((result.get("contact") or {}).get("events") or []) + \
                (result.get("events") or []):
            row["hitter_state"], row["hitter_player_id"] = "UNCERTAIN", None
            row["hitter_reason"] = "BENCHMARK_FORCED_UNCERTAIN"
    if condition == "invalid_rally":
        for rally in (result.get("rally") or {}).get("rallies") or []:
            rally["duration_seconds"] = -1.0
            rally["end_seconds"] = None
    return result


def run(with_model: bool = False, out: str = OUT):
    from evaluation.benchmarks import ai_coach as ACB
    from streamlit_app.dashboard import state as ST
    from streamlit_app.dashboard.views import ai_coach as VIEW
    from streamlit_app.dashboard.views import contact_stroke as VCS
    from streamlit_app.services import canonical_rally_service as CRS
    from streamlit_app.services.ai_coach import canonical_context as CC
    from streamlit_app.services.ai_coach import coach_service as CS
    from streamlit_app.services.ai_coach import insight_templates as T
    registry = json.load(open(os.path.join(ROOT, "config", "coach_capability_registry.json"),
                              encoding="utf-8"))
    families = registry["families"]
    _analysis, _truth, base = ACB._setup(tempfile.mkdtemp(prefix="coach004_"))
    base_result = VCS.result_for(base)
    real_generate, real_result_for = CS._generate, VCS.result_for
    real_rewrite = CS._generate_rewrite
    real_state = CS.model_state
    # One model-identity check, reused: without it every answer re-queries the local model
    # server (seconds each). The answer path is unchanged; only the repeated lookup is not.
    checked_state = real_state()
    stub = lambda context: {"ok": False, "text": None, "error": "STUB", "seconds": 0.0}  # noqa
    rows = []

    def ask(condition, family, question, model=False):
        ctx, removed = _ctx_for(condition, base)
        result = _result_for(condition, base_result)
        VCS.result_for = lambda _ctx, _r=result: _r
        CS._generate = real_generate if model else stub
        CS._generate_rewrite = real_rewrite if model else (lambda prompt: stub(None))
        CS.model_state = real_state if model else (lambda: checked_state)
        started = time.time()
        try:
            answer = VIEW._answer(ctx, question, "S1", "S2")
            error = None
        except Exception as exc:                                          # noqa: BLE001
            answer, error = {}, "%s: %s" % (type(exc).__name__, str(exc)[:160])
        finally:
            VCS.result_for, CS._generate = real_result_for, real_generate
            CS.model_state = real_state
            CS._generate_rewrite = real_rewrite
        shown = _shown(answer)
        declared = _declared(answer)
        asked = set(_numbers(question))
        unsupported = [n for n in _numbers(shown) if n not in declared and n not in asked]
        false_available = [k for k, v in removed.items() if v and v in shown]
        if condition in ("missing_court_position", "conflicting") and \
                family["family"] == "court_zones":
            for track in ("S1", "S2"):
                label = ST.label_for(ctx, track)
                if ST.position_for(ctx, track) and \
                        T.COURT_UNAVAILABLE.format(player=label) in shown:
                    false_available.append("court position said unavailable for " + label)
        rows.append({"family": family["family"], "registry_state": family["state"],
                     "condition": condition, "model": bool(model), "question": question,
                     "error": error, "status": answer.get("status"),
                     "mode": answer.get("mode"),
                     "answer_source": (answer.get("response") or {}).get("source")
                     if isinstance(answer.get("response"), dict) else None,
                     "numbers_shown": len(_numbers(shown)),
                     "unsupported_numbers": unsupported, "false_availability": false_available,
                     "seconds": round(time.time() - started, 2), "text": shown[:600]})

    for condition in CONDITIONS:
        if condition in ("unknown_player", "suspected_swap"):
            continue
        for family in families:
            if condition == "unsupported" and family["state"] not in (
                    "UNAVAILABLE_DATA", "NOT_IMPLEMENTED"):
                continue
            ask(condition, family, family["example"])
    if with_model:
        for family in families:
            ask("complete", family, family["example"], model=True)

    # unknown player: the resolver stops it before any answer is built
    unknown = CC.resolve_player({"players": CC.players_of(base)}, "Player 7")
    # canonical rally agreement: the coach's count equals the canonical set's
    summary = CRS.summary(base["frames"])
    rally_rows = [r for r in rows if r["family"] == "rally_statistics"
                  and r["condition"] == "complete" and not r["model"]]
    counts = [n for n in _numbers(rally_rows[0]["text"]) if ":" not in n] if rally_rows else []
    coach_count = int(counts[0]) if counts else None
    doc = {
        "benchmark": "coach_contract_004", "data_kind": "SYNTHETIC",
        "measured_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "grounding_rule": "a displayed number must be declared by a deterministic fact or "
                          "written in the question",
        "families": len(families), "conditions": list(CONDITIONS), "answers": len(rows),
        "answers_with_error": sum(1 for r in rows if r["error"]),
        "unsupported_numerical_claims": sum(len(r["unsupported_numbers"]) for r in rows),
        "false_availability_claims": sum(len(r["false_availability"]) for r in rows),
        "model_answers": sum(1 for r in rows if r["model"]),
        "model_state_checked_once": checked_state,
        "model_text_shown": sum(1 for r in rows if r["model"] and r["answer_source"]
                                and not str(r["answer_source"]).upper().startswith(
                                    "DETERMINISTIC")),
        "answer_sources": sorted({str(r["answer_source"]) for r in rows}),
        "unknown_player": {"question": "Player 7", "resolution": unknown,
                           "answered": False},
        "suspected_swap": {"state": "NOT_EVALUATED_AT_ANSWER_LEVEL",
                           "why": "the synthetic analysis is singles; the doubles warning "
                                  "reaches the Coach context (tests/test_identity_warnings.py "
                                  "14) but the answer engine does not read that context yet"},
        "canonical_rally": {"canonical_count": summary.get("total") if isinstance(summary, dict)
                            else None, "coach_count": coach_count},
        "rows": rows}
    with open(out, "w", encoding="utf-8") as handle:
        json.dump(doc, handle, indent=1, ensure_ascii=False, default=str)
    return doc


if __name__ == "__main__":
    result = run(with_model="--model" in sys.argv)
    print(json.dumps({k: v for k, v in result.items() if k != "rows"}, indent=1, default=str))
