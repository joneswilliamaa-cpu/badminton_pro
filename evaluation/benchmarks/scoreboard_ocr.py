"""
Scoreboard OCR and match-state benchmark (SYNTHETIC_ONLY).

WHAT EXISTS (src/scoreboard): a template-matching digit reader over a MANUAL per-video calibration
(the owner marks the scoreboard rows on the AI Lab page; there is no automatic scoreboard
localisation), font templates by default and templates harvested from frames the owner labels,
two-reading confirmation, and BWF game/match rules. No OCR library or model is involved.

Each condition is a generated best-of-three match (src/scoreboard/synthetic.py) whose score is
known. Every frame is read with font templates and with templates harvested from five labelled
frames, as the owner's workflow would. Scored per condition and template set:
  - READ / UNCERTAIN / UNREADABLE shares;
  - confidently wrong reads (READ, value differs from the truth): must be 0;
  - reads of an ABSENT board (must be 0, i.e. never infer a score that is not visible);
  - rally winners recovered from score transitions vs the true sequence; games and match end.
Score changes are reported as score events; a rally winner is the board's attribution only.
"""
from __future__ import annotations

import time
from typing import Dict, List

import numpy as np

from evaluation import core as C

STYLES = {
    "clear": {},
    "low_resolution": {"size": (640, 360), "origin": (30, 20), "digit_scale": 0.55,
                       "thickness": 1},
    "small_glyphs": {"digit_scale": 0.6, "thickness": 1},
    "alternative_layout_font": {"origin": (800, 540), "font": 0, "digit_scale": 1.2},
    "noisy_blurred_jpeg": {"noise": 9.0, "blur": 3, "jpeg": 45},
}


def _read_all(items, cal, tpl):
    from src.scoreboard import ocr as OCR
    out = []
    for it in items:
        r = OCR.read_frame(it["image"], cal, tpl)
        r["frame"] = it["index"]
        r["timestamp"] = it["index"] * 0.1
        out.append(r)
    return out


def _score(items, readings, cal, points, absent=False):
    from src.scoreboard import ocr as OCR
    from src.scoreboard import score_state as SS
    n = len(items)
    states = {s: sum(1 for r in readings if r["state"] == s)
              for s in (OCR.READ, OCR.UNCERTAIN, OCR.UNREADABLE)}
    wrong = correct = absent_reads = 0
    for it, r in zip(items, readings):
        if r["state"] != OCR.READ:
            continue
        if it["truth"] is None:
            absent_reads += 1
            continue
        got = (tuple(r["rows"]["top"]["numbers"]), tuple(r["rows"]["bot"]["numbers"]))
        if got == tuple(tuple(x) for x in it["truth"]):
            correct += 1
        else:
            wrong += 1
    summ = SS.summarise(readings, cal)
    # align by (game, score after the point): each reported winner is checked against the
    # true point that produced that score
    true_w = {(p["set_no"], p["top"], p["bot"]): p["winner"] for p in points}
    got_w = [w for w in summ["rally_winners"]]
    k = wrong_w = 0
    for w in got_w:
        sa = w.get("score_after") or [None, None]
        t = true_w.get((w.get("game_no"), sa[0], sa[1]))
        if t is None:
            wrong_w += 1
        elif t == w["winner"]:
            k += 1
        else:
            wrong_w += 1
    games_true = []
    for p in points:
        if len(p["completed"]) > len(games_true):
            games_true = list(p["completed"])
    games_true.append((points[-1]["top"], points[-1]["bot"]))
    g_doc = summ.get("games") or {}
    games_got = [tuple(g.get("score") or ()) for g in g_doc.get("completed") or []]
    true_winner = "top" if sum(a > b for a, b in games_true) >= 2 else "bot"
    return {"frames": n, "read": states[OCR.READ], "uncertain": states[OCR.UNCERTAIN],
            "unreadable": states[OCR.UNREADABLE],
            "read_rate": states[OCR.READ] / n if n else None,
            "confidently_wrong_reads": wrong, "correct_reads": correct,
            "reads_of_absent_board": absent_reads,
            "rally_winners_true": len(true_w), "rally_winners_reported": len(got_w),
            "rally_winners_correct": k, "rally_winners_wrong_or_unmatched": wrong_w,
            "rally_winner_recall": (k / len(true_w)) if (true_w and not absent) else None,
            "flagged_events": len(summ.get("flagged_events") or []),
            "games_true": [list(g) for g in games_true],
            "games_reported": [list(g) for g in games_got],
            "match_winner_reported": g_doc.get("match_winner"),
            "match_end_correct": (bool(games_got == games_true
                                       and g_doc.get("match_winner") == true_winner)
                                  if not absent else g_doc.get("match_winner") is None)}


def run(cfg: Dict) -> List[Dict]:
    from src.scoreboard import ocr as OCR
    from src.scoreboard import synthetic as SY
    sc = cfg["scoreboard"]
    font = OCR.font_templates()
    fpr = int(sc.get("frames_per_rally", 8))
    results = {}
    t0 = time.perf_counter()
    total_frames = 0
    for ci, name in enumerate(list(STYLES) + ["partially_hidden", "camera_shift", "absent"]):
        points = SY.match(seed=100 + ci)
        style = dict(STYLES.get(name, {}))
        if name == "absent":
            items = SY.match_frames(points, frames_per_rally=fpr, replay_every=0, glitch_every=0)
            for it in items:
                it["image"], _ = SY.frame((0,), (0,), visible=False, seed=it["index"])
                it["truth"] = None
        else:
            items = SY.match_frames(points, frames_per_rally=fpr, **style)
        cal = items[0]["calibration"]
        if name != "absent":
            # the generator stops one frame after the last point; a broadcast keeps the final
            # board on screen, so hold it for ten frames (two readings must confirm a state)
            last = next(it["truth"] for it in reversed(items) if it["truth"] is not None)
            for _ in range(10):
                idx = items[-1]["index"] + 1
                img, _ = SY.frame(last[0], last[1], seed=idx,
                                  **{k: v for k, v in style.items()})
                items.append({"index": idx, "image": img, "calibration": cal, "rally": None,
                              "truth": last, "corrupt": None, "rally_end": False})
        if name == "camera_shift":                      # the graphic jitters, calibration fixed
            rng = np.random.default_rng(ci)
            for it in items:
                if it["truth"] is None:
                    continue
                dx, dy = int(rng.integers(-6, 7)), int(rng.integers(-4, 5))
                it["image"], _ = SY.frame(it["truth"][0], it["truth"][1], origin=(60 + dx, 40 + dy),
                                          seed=it["index"])
        if name == "partially_hidden":                  # the last cell of one row is covered
            for it in items[::3]:
                if it["truth"] is not None:
                    it["image"], _ = SY.frame(it["truth"][0], it["truth"][1], corrupt="cover",
                                              seed=it["index"])
                    it["covered"] = True
        total_frames += len(items)
        labelled = [(it["image"], {"top": list(it["truth"][0]), "bot": list(it["truth"][1])})
                    for it in items if it["truth"] is not None and not it.get("covered")
                    and it.get("corrupt") is None][:5]
        harvested = (OCR.harvest_templates(labelled, cal, base=font) if labelled else font)
        results[name] = {}
        for tname, tpl in (("font_templates", font), ("harvested_5_labelled_frames", harvested)):
            rd = _read_all(items, cal, tpl)
            results[name][tname] = _score(items, rd, cal, points, absent=(name == "absent"))
    wrong = sum(v["confidently_wrong_reads"] + v["reads_of_absent_board"]
                for c in results.values() for v in c.values())
    rec = C.new_record("scoreboard_ocr", model_id=None, model_sha256=None,
                       config=dict(sc, styles=STYLES),
                       dataset_id="synthetic:scoreboard_matches",
                       dataset_provenance="SYNTHETIC_GENERATED (src/scoreboard/synthetic.py)",
                       data_kind="SYNTHETIC", ground_truth_version="scoreboard_synthetic/1",
                       include_torch=False)
    rec["metrics"] = {"conditions": results, "confidently_wrong_reads_total": wrong,
                      "scoreboard_localisation": "NOT_IMPLEMENTED: manual per-video calibration "
                                                 "(AI Lab page)",
                      "engine": "template matching (src/scoreboard/ocr.py); no OCR model"}
    rec["frame_count"] = total_frames
    rec["resolution"] = "1280x720 except low_resolution 640x360"
    rec["processing_seconds"] = round(time.perf_counter() - t0, 2)
    rec["failure_count"] = wrong
    rec["acceptance"] = C.acceptance({"confidently_wrong_reads": wrong}, "scoreboard_ocr")
    rec["limitations"] = [
        "generated boards: real broadcast graphics, fonts, transparency and transitions differ",
        "scoreboard localisation is manual; an uncalibrated video has no OCR at all",
        "real scoreboard accuracy: NOT_EVALUATED_NO_ELIGIBLE_DATA",
        "a rally winner from a score change is the board's attribution; it is not checked "
        "against play (no layer observes the point outcome)"]
    rec["evidence"] = ["src/scoreboard/ocr.py", "src/scoreboard/score_state.py",
                       "src/scoreboard/synthetic.py"]
    C.decide(rec, "SYNTHETIC_ONLY")
    return [rec]
