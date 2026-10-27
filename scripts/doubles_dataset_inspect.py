"""
Doubles-suitability inspection of the locally held datasets: BFMD, FineBadminton-20K and (when
its pinned clone exists outside the repository) the S² Doubles Dataset. Reads only.

    python scripts/doubles_dataset_inspect.py                   print the summary
    python scripts/doubles_dataset_inspect.py --write           ... also save AGGREGATE results to
                                  outputs/stroke_classification/doubles_datasets/inspection.json
    python scripts/doubles_dataset_inspect.py --no-video-probe  skip reading video container metadata

Nothing is downloaded. No player name, file path of a video or annotation row is written.
"""
from __future__ import annotations

import datetime
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.stroke_doubles import doubles_datasets as DD                    # noqa: E402
from src.stroke_doubles import s2_dataset as S2                          # noqa: E402

OUT = os.path.join(ROOT, "outputs", "stroke_classification", "doubles_datasets",
                   "inspection.json")


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    probe = "--no-video-probe" not in argv
    bfmd = DD.bfmd_doubles(probe_video=probe)
    fb = DD.finebadminton(probe_video=probe)
    doc = {"version": DD.VERSION,
           "checked_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
           "bfmd": {"doubles": bfmd, "singles": DD.bfmd_singles_summary(),
                    "doubles_player_groups": DD.bfmd_doubles_groups()},
           "finebadminton_20k": {**fb, "player_groups": DD.fb_player_groups()}}
    src = S2.default_path()
    ver = S2.verify_source(src)
    if ver["ok"]:
        S2.require_use("inspect")
        rep = S2.validate(S2.load(src))
        doc["s2"] = {"totals": rep["totals"], "hitter_distribution": rep["hitter_distribution"],
                     "player_groups": rep["player_overlap"]["groups"],
                     "timestamp_problems": sum(sum(m["timestamp_problems"].values())
                                               for m in rep["matches"])}
    else:
        doc["s2"] = {"available": False, "verification": ver}
    if "--write" in argv:
        os.makedirs(os.path.dirname(OUT), exist_ok=True)
        with open(OUT, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(doc, fh, indent=1, ensure_ascii=False)
    summary = {"bfmd_doubles": bfmd.get("totals"), "bfmd_singles": doc["bfmd"]["singles"],
               "bfmd_doubles_groups": [len(g) for g in doc["bfmd"]["doubles_player_groups"]
                                       ["groups"]],
               "finebadminton_20k": fb.get("totals"),
               "finebadminton_groups": doc["finebadminton_20k"]["player_groups"],
               "s2": doc["s2"].get("totals", "UNAVAILABLE")}
    print(json.dumps(summary, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
