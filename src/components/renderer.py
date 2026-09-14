"""
Optional debug renderer. The production pipeline must run without it.

Draws ONLY what is in the perception record, never from internal state. That is
deliberate: if the render looks wrong, the record is wrong, and a renderer that reached
into the tracker could hide exactly the desynchronisation this integration exists to
prevent.
"""
from __future__ import annotations

import cv2

P_DETECTED = (120, 255, 120)     # green
P_RECOVERED = (0, 190, 255)      # amber
P_PREDICTED = (140, 140, 140)    # grey
RACKET_C = (0, 220, 255)
SHUTTLE_C = (255, 0, 200)
COURT_OK = (120, 255, 120)
COURT_BAD = (80, 80, 255)

PROV_COLOR = {"detected": P_DETECTED, "recovered": P_RECOVERED,
              "predicted": P_PREDICTED}


def draw(frame_bgr, rec: dict, cfg: dict):
    d = frame_bgr.copy()
    H, W = d.shape[:2]
    o = cfg["output"]

    if o.get("draw_players", True):
        for p in rec["players"]:
            col = PROV_COLOR.get(p["provenance"], P_PREDICTED)
            x1, y1, x2, y2 = [int(round(v)) for v in p["bbox"]]
            th = 2 if p["confirmed"] else 1
            cv2.rectangle(d, (x1, y1), (x2, y2), col, th)
            lab = f"P#{p['local_track_id']} {p['provenance'].upper()}"
            if p["confidence"] is not None:
                lab += f" {p['confidence']:.2f}"
            cv2.putText(d, lab, (x1, max(12, y1 - 6)), cv2.FONT_HERSHEY_SIMPLEX,
                        0.5, col, 2, cv2.LINE_AA)
            cp = p["court_position"]
            if cp is not None:
                cv2.putText(d, f"({cp['x']:.1f},{cp['y']:.1f})m", (x1, min(H - 6, y2 + 16)),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.45, col, 1, cv2.LINE_AA)

    if o.get("draw_rackets", True):
        for r in rec["rackets"]:
            x1, y1, x2, y2 = [int(round(v)) for v in r["bbox"]]
            cv2.rectangle(d, (x1, y1), (x2, y2), RACKET_C, 2)
            cv2.putText(d, f"RACKET {r['confidence']:.2f}", (x1, max(12, y1 - 6)),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.45, RACKET_C, 1, cv2.LINE_AA)

    if o.get("draw_shuttle", True) and rec["shuttle"] is not None:
        s = rec["shuttle"]
        x1, y1, x2, y2 = [int(round(v)) for v in s["bbox"]]
        # the shuttle is a few pixels across; pad the box so it is visible at all
        cv2.rectangle(d, (x1 - 6, y1 - 6), (x2 + 6, y2 + 6), SHUTTLE_C, 2)
        cv2.putText(d, f"SHUTTLE {s['confidence']:.2f}", (x1 - 6, max(12, y1 - 12)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, SHUTTLE_C, 2, cv2.LINE_AA)

    if o.get("draw_court", True):
        ok = rec["court"]["valid"]
        txt = "COURT VALID" if ok else f"COURT INVALID: {rec['court']['reason_invalid']}"
        cv2.putText(d, txt, (12, H - 34), cv2.FONT_HERSHEY_SIMPLEX, 0.6,
                    COURT_OK if ok else COURT_BAD, 2, cv2.LINE_AA)

    head = (f"f{rec['frame_index']}  t={rec['timestamp_seconds']:.2f}s  "
            f"shot {rec['shot']['shot_id']}  players {len(rec['players'])}  "
            f"rackets {len(rec['rackets'])}  "
            f"shuttle {'yes' if rec['shuttle'] else 'no'}")
    cv2.rectangle(d, (0, 0), (W, 26), (0, 0, 0), -1)
    cv2.putText(d, head, (10, 18), cv2.FONT_HERSHEY_SIMPLEX, 0.55,
                (255, 255, 255), 1, cv2.LINE_AA)
    bad = [k for k, v in rec["diagnostics"].items() if v == "failed"]
    if bad:
        cv2.putText(d, "FAILED: " + ",".join(bad), (12, H - 12),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.55, (60, 60, 255), 2, cv2.LINE_AA)
    return d
