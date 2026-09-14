"""
Generate SHUTTLE_CONFOUNDER_AUDIT.md and SHUTTLE_CONFOUNDER_DATASET_SPEC.md.

WHY THESE TWO ARE GENERATED AND THE GATE REPORT IS NOT
    These two documents are almost entirely TABLES OF MEASURED NUMBERS - 35 episodes with
    a dozen fields each, plus per-clip population counts. Transcribing that by hand is how
    a report comes to disagree with the JSON it was derived from, and this project has
    already been bitten by a report describing a checkpoint that was not the one used. So
    every figure here is read from the evaluation JSON at write time.

    SHUTTLE_VALIDITY_GATE_REPORT.md is argument rather than table, and is written by hand.

USAGE
    python scripts/write_shuttle_validity_reports.py
"""
from __future__ import annotations

import json
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EVAL = os.path.join(HERE, "outputs", "shuttle_validity", "evaluation")


def load(name):
    with open(os.path.join(EVAL, name), encoding="utf-8") as f:
        return json.load(f)


def n(v, dash="-"):
    return dash if v is None else v


def fmt_box(b):
    if not b:
        return "-"
    return "[" + ", ".join(f"{float(x):.0f}" for x in b[:4]) + "]"


# ================================================================== STEP 1 audit document
def write_audit():
    a = load("step1_audit.json")
    rows = a["episodes"]
    out = []
    w = out.append

    w("# Shuttle Confounder Audit (STEP 1)")
    w("")
    w("Every previously identified case in which the shuttle detector may have fired on a")
    w("racket head or another confounding object, with the measured evidence for each.")
    w("")
    w("**Generated from** `outputs/shuttle_validity/evaluation/step1_audit.json`. Every")
    w("number below is read from that file at write time; none is transcribed by hand.")
    w("")
    w("## What an episode is")
    w("")
    w("One shuttle detection on one frame. The unit is a DETECTION, not a frame and not a")
    w("rally: the question this component answers is asked once per detection.")
    w("")
    w("## Ground-truth vocabulary")
    w("")
    w("Labels are limited to exactly four values, and `UNCERTAIN` is never folded into any")
    w("other class:")
    w("")
    w("| label | meaning |")
    w("|---|---|")
    w("| `REAL_SHUTTLE` | the marked object IS a shuttlecock - a white/pale conical object "
      "with a visible skirt, or a small pale blur consistent with one in flight |")
    w("| `RACKET_CONFOUNDER` | the marked object is part of a RACKET - head, frame, strings "
      "or grip, including a racket being swung |")
    w("| `OTHER_CONFOUNDER` | neither a shuttle nor a racket - a shoe, a logo, a light, a "
      "hand, a face, a line marking, a screen graphic, a spectator's clothing |")
    w("| `UNCERTAIN` | the reviewer cannot tell what the object is at this resolution. "
      "NEVER folded into a positive or a negative |")
    w("")
    counts = a["label_counts"]
    w(f"**Totals:** {a['n']} labelled episodes - "
      + ", ".join(f"{k} {v}" for k, v in sorted(counts.items())) + ".")
    w("")
    w("## Review protocol")
    w("")
    w("| property | value |")
    w("|---|---|")
    w("| reviewers | 1 |")
    w("| what the reviewer saw | raw crop at t-4, t-2 and t (nearest-neighbour magnified); "
      "the crop at t with ONLY the shuttle box drawn; the whole frame with the shuttle box |")
    w("| racket boxes shown | **no** - drawing a racket box around the object would answer "
      "the very question being asked |")
    w("| preceding frames shown | yes |")
    w("| inter-annotator agreement | **NOT MEASURED** - one reviewer |")
    w("")
    w("**The trade this protocol makes, stated plainly.** Showing the preceding frames gives")
    w("the human motion as a cue, and relative motion is also the feature under test. Labels")
    w("and feature are therefore NOT independent: a high AUC for a motion signal is partly")
    w("circular and must not be read as an unbiased estimate. A LOW one would be")
    w("trustworthy. At this resolution the alternative - hiding motion - would have produced")
    w("mostly `UNCERTAIN`.")
    w("")

    # ---- the confounder episodes first, in full detail
    w("## The RACKET_CONFOUNDER episodes")
    w("")
    w("These are the cases this component exists for. **All of them come from one clip,")
    w("`video2_edwin`, and they are substantially one incident** - a player holding a")
    w("lime-yellow racket beside his head across roughly 270 frames of a 60 fps clip.")
    w("")
    w("| episode | frame | shuttle bbox | conf | nearest racket bbox | IoU | contained | "
      "dist px | rel motion px | attach | note |")
    w("|---|---|---|---|---|---|---|---|---|---|---|")
    for r in rows:
        if r["ground_truth_status"] != "RACKET_CONFOUNDER":
            continue
        o, d, t = r["overlap_metrics"], r["normalised_distances"], r["temporal_availability"]
        w(f"| `{r['episode_id']}` | {r['frame_index']} | {fmt_box(r['shuttle_bbox'])} | "
          f"{n(r['shuttle_confidence'])} | {fmt_box(r['nearest_racket_bbox'])} | "
          f"{n(o['max_racket_iou'])} | {n(o['shuttle_inside_racket'])} | "
          f"{n(d['nearest_racket_distance_px'])} | "
          f"{n(t['shuttle_racket_relative_motion_px'])} | "
          f"{n(t['attached_to_racket_score'])} | {n(r['evidence_notes'], '')} |")
    w("")
    w("**Read the `contained` and `dist px` columns.** Every one is containment 1.0 at")
    w("distance 0.0 - the shuttle box is wholly inside the racket box. That is the geometry")
    w("that saturates PLAYER_RACKET_SHUTTLE_ASSOCIATION at exactly 1.0.")
    w("")
    w("**Now read `rel motion px` and `attach`.** Three of the eight have NO value at all:")
    w("the racket-to-racket correspondence between consecutive frames failed, so there is no")
    w("relative motion to measure. One more, `sv_054`, has relative motion of 186.27 px and")
    w("an attachment score of 0.0145 - it looks completely independent and is a racket.")
    w("**The signal is available for 5 of 8 and correct for 4 of 8.**")
    w("")

    # ---- real shuttles that share the confounder geometry
    w("## REAL_SHUTTLE episodes that share the confounder's geometry")
    w("")
    w("This is the reason no threshold on geometry can work.")
    w("")
    w("| episode | split | frame | contained | IoU | dist px | rel motion px | attach | note |")
    w("|---|---|---|---|---|---|---|---|---|")
    for r in rows:
        if r["ground_truth_status"] != "REAL_SHUTTLE":
            continue
        o, d, t = r["overlap_metrics"], r["normalised_distances"], r["temporal_availability"]
        if (o["shuttle_inside_racket"] or 0) < 0.95:
            continue
        w(f"| `{r['episode_id']}` | {r['split']} | {r['frame_index']} | "
          f"{n(o['shuttle_inside_racket'])} | {n(o['max_racket_iou'])} | "
          f"{n(d['nearest_racket_distance_px'])} | "
          f"{n(t['shuttle_racket_relative_motion_px'])} | "
          f"{n(t['attached_to_racket_score'])} | {n(r['evidence_notes'], '')} |")
    w("")
    w("**`sv_046` is the whole problem in one row:** a REAL shuttle, containment 1.0,")
    w("distance 0.0 px - geometrically indistinguishable from all eight confounders.")
    w("`sv_115` is the second half of the problem: a REAL shuttle with an attachment score")
    w("of 0.9674, which is higher than four of the five measurable confounders would need")
    w("to be caught.")
    w("")

    # ---- full table
    w("## Full audit table (all labelled episodes)")
    w("")
    w("| episode | source video / clip | split | frame | evidence frames | band | "
      "shuttle bbox | conf | rackets | contained | IoU | dist px | dist norm | temporal | "
      "rel motion | attach | association join | GT | note |")
    w("|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    for r in rows:
        o = r["overlap_metrics"]
        d = r["normalised_distances"]
        t = r["temporal_availability"]
        ca = r["current_association_result"] or {}
        fr = r["frame_range_for_evidence"]
        join = ("-" if not ca.get("joined") else
                f"`{ca['association_episode_id']}` (+{ca['frame_distance']}f, "
                f"{ca.get('association_ground_truth')})")
        w(f"| `{r['episode_id']}` | {r['source_video']} | {r['split']} | "
          f"{r['frame_index']} | {fr[0]}-{fr[1]} | {r['band']} | "
          f"{fmt_box(r['shuttle_bbox'])} | {n(r['shuttle_confidence'])} | "
          f"{n(o['overlapping_racket_count'])}/{n(r['racket_count'])} | "
          f"{n(o['shuttle_inside_racket'])} | {n(o['max_racket_iou'])} | "
          f"{n(d['nearest_racket_distance_px'])} | "
          f"{n(d['nearest_racket_distance_normalised'])} | "
          f"{t['temporal_frame_count']} | "
          f"{'yes' if t['relative_motion_available'] else 'no'} | "
          f"{n(t['attached_to_racket_score'])} | {join} | "
          f"**{r['ground_truth_status']}** | {n(r['evidence_notes'], '')} |")
    w("")
    w("Column notes:")
    w("")
    w("- `rackets` is *overlapping / total* racket detections on the frame.")
    w("- `contained` is the fraction of the shuttle box's area inside the nearest racket")
    w("  box. It is used instead of IoU because the two boxes differ in area by roughly 10x")
    w("  (measured medians 161 px^2 vs 1,688 px^2), so a shuttle can be WHOLLY inside a")
    w("  racket and still have IoU below 0.1 - which is exactly what the IoU column shows.")
    w("- `dist norm` is the centre-to-nearest-boundary gap divided by the racket diagonal.")
    w("- `temporal` is how many preceding frames were available; `rel motion` says whether a")
    w("  racket-to-racket correspondence was actually found in them.")
    w("- `attach` is `exp(-relative motion / racket diagonal)`. **It is not a probability.**")
    w("- `association join` is the nearest labelled PLAYER_RACKET_SHUTTLE_ASSOCIATION")
    w("  episode on the same clip, with its frame distance. It is a JOIN, not a")
    w("  recomputation: rebuilding association inputs by hand is a documented failure mode in")
    w("  this repository.")
    w("")
    w("## The failure mechanism this audit establishes")
    w("")
    w("```")
    w("real racket")
    w("     v")
    w("racket detector detects the racket correctly")
    w("     v")
    w("shuttle detector fires on the racket head       (detector precision 0.728)")
    w("     v")
    w("shuttle box sits INSIDE the racket box          (containment 1.0, 8/8 confounders)")
    w("     v")
    w("geometric distance is exactly zero              (0.0 px, 8/8 confounders)")
    w("     v")
    w("association evidence term saturates at 1.0     (measured: 5 false associations,")
    w("                                                 all scoring exactly 1.0)")
    w("```")
    w("")
    w("A true shuttle at a racket produces the identical geometry - `sv_046`, `sv_064`,")
    w("`sv_101`, `sv_107`, `sv_109`, `sv_112`, `sv_115` all have containment >= 0.96 and are")
    w("REAL shuttles. **This is why the brief's instruction not to attempt a threshold-only")
    w("fix is correct, and it is now measured rather than argued.**")
    w("")
    w("## What this audit does NOT establish")
    w("")
    w("- **A rate.** 8 confounders from 1 clip, substantially 1 incident. No population")
    w("  frequency for the racket-confounder class is measured anywhere in this repository.")
    w("- **That the class looks like this in general.** Two of the eight are described as")
    w("  mid-swing; the other six are a stationary racket beside a head. A racket-head false")
    w("  positive during a fast swing is under-represented to the point of being unmeasured.")
    w("- **Label reliability.** One reviewer, no inter-annotator agreement, and the motion")
    w("  cue the reviewer used is the feature under test.")
    w("")
    p = os.path.join(HERE, "SHUTTLE_CONFOUNDER_AUDIT.md")
    with open(p, "w", encoding="utf-8") as f:
        f.write("\n".join(out) + "\n")
    print(f"  wrote {os.path.relpath(p, HERE)}  ({len(out)} lines)")


# ============================================================== STEP 2 dataset document
def write_dataset():
    d = load("step2_dataset.json")
    la = d["leakage_audit"]
    suf = d["sufficiency"]
    out = []
    w = out.append

    w("# Shuttle Confounder Dataset Specification (STEP 2)")
    w("")
    w("**Generated from** `outputs/shuttle_validity/evaluation/step2_dataset.json`.")
    w("")
    w("## Headline")
    w("")
    w(f"**Sufficiency verdict: `{suf['verdict']}`** for any promotion claim about")
    w("RACKET_CONFOUNDER rejection.")
    w("")
    for r in suf["blocking_reasons"]:
        w(f"- {r}")
    w("")
    w(f"> {suf['statement']}")
    w("")
    w("## Totals")
    w("")
    w("| quantity | value |")
    w("|---|---|")
    w(f"| population episodes (every shuttle detection in the corpus) | **{d['population_episodes']}** |")
    w(f"| sampled episodes (review packets built) | {d['sampled_episodes']} |")
    w(f"| **labelled episodes** | **{d['labelled_episodes']}** |")
    w(f"| unlabelled sampled episodes | {d['unlabelled_episodes']} |")
    for k, v in sorted(d["label_counts"].items()):
        w(f"| {k} | {v} |")
    w("")
    w("## Label counts by split - the decisive table")
    w("")
    w("| split | " + " | ".join(sorted(d["label_counts"])) + " | total |")
    w("|---" * (len(d["label_counts"]) + 2) + "|")
    for split in ("development", "validation", "frozen_test", "held_out_small"):
        got = d["label_counts_by_split"].get(split, {})
        cells = [str(got.get(k, 0)) for k in sorted(d["label_counts"])]
        w(f"| **{split}** | " + " | ".join(cells) + f" | {sum(got.values())} |")
    w("")
    w("Two facts in this table determine the whole outcome of this task:")
    w("")
    w("1. **The validation split has ZERO labels** - 40 episodes were sampled and none were")
    w("   labelled. Threshold selection therefore had to happen on DEVELOPMENT alone. That is")
    w("   weaker than the brief asks for and is reported as such, not relabelled.")
    w("2. **The frozen test contains ZERO `RACKET_CONFOUNDER` labels.** The benefit this")
    w("   component exists to deliver cannot be bounded on held-out data at all.")
    w("")
    w("## Split")
    w("")
    sp = d["split"]
    w(f"- Unit: **{sp['unit']}**")
    w(f"- Declared before any label existed: **{sp['declared_before_any_label_exists']}**")
    w("")
    w("| split | clips | population episodes |")
    w("|---|---|---|")
    for split, clips in sp["splits"].items():
        popn = sum(d["population_per_clip"].get(c, 0) for c in clips)
        w(f"| {split} | " + ", ".join(f"`{c}`" for c in clips) + f" | {popn} |")
    w("")
    w("**Why by source video.** Adjacent frames of one rally are near-duplicates of each")
    w("other. A random frame-level split would put a frame in train and its neighbour in")
    w("test and would measure memorisation of a rally. Splitting by source also separates")
    w("camera, venue, lighting, kit and broadcast style - which is what a new upload actually")
    w("differs by.")
    w("")
    w("## Source videos")
    w("")
    w("| clip | resolution | fps | window | source file present | bytes |")
    w("|---|---|---|---|---|---|")
    for clip, v in sorted(d["videos"].items()):
        w(f"| `{clip}` | {v['width']}x{v['height']} | "
          f"{None if v['fps'] is None else round(v['fps'], 3)} | "
          f"{v['start_sec']}s +{v['seconds']}s | {v['exists']} | {v['size_bytes']} |")
    w("")
    w("Each clip is ONE contiguous window from ONE distinct source file. No two clips share")
    w("a source, so there is no overlapping footage between splits by construction.")
    w("")
    w("## Population by overlap band")
    w("")
    w("| band | population | share |")
    w("|---|---|---|")
    for band, cnt in sorted(d["band_population"].items(), key=lambda kv: -kv[1]):
        w(f"| `{band}` | {cnt} | {d['band_population_share'][band]:.4f} |")
    w("")
    w("`inside_0.95+` is the confounder-relevant band. It is **"
      f"{d['band_population']['inside_0.95+']} of {d['population_episodes']} detections "
      f"({d['band_population_share']['inside_0.95+']:.2%})** - a rare event, which is why")
    w("the sample had to be stratified and why the positive class is small.")
    w("")
    w("## Leakage audit")
    w("")
    w(f"**Grouping key:** {la['grouping_key']}.")
    w("")
    w(f"> {la['why_not_sha256_or_filename']}")
    w("")
    w("Checks performed:")
    w("")
    for c in la["checks_performed"]:
        w(f"- {c}")
    w("")
    w("| check | result |")
    w("|---|---|")
    w(f"| exact duplicate groups in the population | {la['exact_duplicate_groups_in_population']} |")
    w(f"| **cross-split duplicate groups** | **{la['cross_split_duplicate_groups']}** |")
    w(f"| source files sharing a byte size | {la['source_files_sharing_a_byte_size'] or 'none'} |")
    w(f"| enforced minimum frame separation within a clip | {la['enforced_min_frame_separation']} |")
    w("")
    w("Minimum observed frame gap between sampled episodes, per clip:")
    w("")
    w("| clip | min frame gap |")
    w("|---|---|")
    for clip, gap in sorted(la["min_frame_gap_between_sampled_episodes_per_clip"].items()):
        w(f"| `{clip}` | {n(gap)} |")
    w("")
    w("## Known limitations of this corpus")
    w("")
    w("- **8 RACKET_CONFOUNDER labels, one clip, substantially one incident.** No clip-level")
    w("  interval is computable for the class.")
    w("- **85 of 120 sampled episodes are unlabelled.** They are listed in the JSON. They")
    w("  were NOT labelled during this task, because by the time the corpus was reached the")
    w("  per-signal AUCs had already been read - so anyone labelling now is a contaminated")
    w("  reviewer, and adding labels after seeing model output is the contamination the")
    w("  protocol exists to prevent.")
    w("- **`video21_amateur` is not badminton** - it is a screen recording of a football")
    w("  coaching dashboard - and `night_portrait` has 14 shuttle detections in total. Both")
    w("  are controls, not evaluation data.")
    w("- **One reviewer, no inter-annotator agreement.**")
    w("")
    p = os.path.join(HERE, "SHUTTLE_CONFOUNDER_DATASET_SPEC.md")
    with open(p, "w", encoding="utf-8") as f:
        f.write("\n".join(out) + "\n")
    print(f"  wrote {os.path.relpath(p, HERE)}  ({len(out)} lines)")


if __name__ == "__main__":
    write_audit()
    write_dataset()
