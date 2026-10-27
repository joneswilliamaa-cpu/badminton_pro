"""
Check every headline number in the contact reports against the artefact it came from.

    .venv313/Scripts/python.exe scripts/verify_contact_reports.py

WHY THIS EXISTS
    A number transcribed into a Markdown table cannot be re-derived by a reader, and a report
    that drifts from its artefact is worse than no report: it looks like evidence. This script
    re-reads the JSON artefacts and asserts each figure the reports quote, with the tolerance the
    figure is quoted to. Exit code 1 on any mismatch.

    It is not decoration. On its first run it caught a real error - the live-perception side
    accuracy was quoted as "0.53 on n=19" when the artefact says 0.526 on n=38, which changes
    the stated confidence interval from +-0.22 to +-0.16.

WHAT IT DOES NOT DO
    It does not check prose, and it cannot verify a claim that has no artefact. A number missing
    from this file is unverified by it, not verified by it.
"""
from __future__ import annotations

import io
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.stdout.reconfigure(encoding="utf-8")


def load(p):
    with io.open(os.path.join(ROOT, p), encoding="utf-8") as fh:
        return json.load(fh)


fails = []


def check(label, got, want, tol=1e-6):
    ok = (got is None and want is None) or (
        got is not None and want is not None and abs(float(got) - float(want)) <= tol)
    print(f"  {'OK ' if ok else 'BAD'} {label:<52} artefact={got} report={want}")
    if not ok:
        fails.append(label)


print("=" * 78)
print("contact event evaluation (contact_offline_h15_tcn_E_full_events.json)")
d = load("outputs/contact_eval/contact_offline_h15_tcn_E_full_events.json")
check("event threshold", d["event_threshold"], 0.8)
for part, (P, R, F) in (("val", (0.9219, 0.8984, 0.9100)),
                        ("test", (0.9045, 0.8912, 0.8978)),
                        ("unseen_video_test", (0.9476, 0.9309, 0.9392))):
    a = d["partitions"][part]["aggregate"]
    check(f"{part} precision", a["precision"], P, 1e-4)
    check(f"{part} recall", a["recall"], R, 1e-4)
    check(f"{part} f1", a["f1"], F, 1e-4)
u = d["partitions"]["unseen_video_test"]["aggregate"]
check("unseen temporal MAE frames", u["temporal_error"]["mean_abs_frames"], 0.5421, 1e-3)
check("unseen within 1 frame", u["temporal_error"]["within_1_frames"], 0.920792, 1e-4)
check("unseen within 5 frames", u["temporal_error"]["within_5_frames"], 1.0)
pa = u["player_association"]
check("unseen side accuracy (corpus evidence)", pa["side_accuracy"], 0.8531, 1e-3)
check("unseen geometric side accuracy", pa["geometric_side_accuracy"], 0.6877, 1e-3)
check("unseen annotated contacts", u["annotated_contacts"], 1302)
check("unseen predicted events", u["predicted_events"], 1279)
print("  per-stroke unseen recall:")
for k, v in u["per_stroke"].items():
    print(f"      {k:<12} n={v['total']:>4} recall={v['recall']:.3f}")

print("=" * 78)
print("ablation (contact_ablation.json)")
ab = load("outputs/contact_eval/contact_ablation.json")
want = {"A_shuttle_only": (20, 0.9386, 0.8972, 0.9174, 0.611),
        "B_shuttle_interaction": (26, 0.9424, 0.9009, 0.9212, 0.638),
        "C_player_shuttle": (50, 0.9424, 0.9310, 0.9366, 0.604),
        "E_full": (96, 0.9309, 0.9476, 0.9392, 0.542)}
for r in ab["arms"]:
    f, R, P, F, M = want[r["arm"]]
    check(f"{r['arm']} features", r["features_visible"], f)
    check(f"{r['arm']} unseen recall", r["unseen_video_test"]["recall"], R, 1e-3)
    check(f"{r['arm']} unseen precision", r["unseen_video_test"]["precision"], P, 1e-3)
    check(f"{r['arm']} unseen f1", r["unseen_video_test"]["f1"], F, 1e-3)
    check(f"{r['arm']} unseen MAE", r["unseen_video_test"]["temporal_mae_frames"], M, 1e-2)
print(f"  D==E asserted: {ab['D_equals_E']}")
print(f"  group sizes: {ab['feature_group_sizes']}")

print("=" * 78)
print("rule baseline (rule_baseline_recheck.json)")
rb = load("outputs/contact_eval/rule_baseline_recheck.json")
check("annotated contacts in window", rb["annotated_contacts_in_window"], 45)
u1 = rb["arms"]["rule_uncalibrated"]
check("uncal +segmenter events", u1["detector_plus_segmenter"]["predicted_events"], 12)
check("uncal +segmenter count ratio", u1["detector_plus_segmenter"]["count_ratio"],
      0.266667, 1e-5)
check("uncal +segmenter recall", u1["detector_plus_segmenter"]["recall"], 0.111111, 1e-5)
check("uncal det-only recall", u1["detector_only"]["recall"], 0.200, 1e-3)
c1 = rb["arms"]["rule_calibrated"]
check("cal proximity threshold", c1["config"]["proximity_threshold"], 0.586)
check("cal direction threshold", c1["config"]["direction_change_threshold"], 140.1)
check("cal det-only recall", c1["detector_only"]["recall"], 0.244, 1e-2)
check("cal +segmenter recall", c1["detector_plus_segmenter"]["recall"], 0.044, 1e-2)
check("cal +segmenter events", c1["detector_plus_segmenter"]["predicted_events"], 9)
lr = rb["arms"]["learned"]
check("learned recall (thr 0.7 run)", lr["recall"], 0.866667, 1e-5)
check("learned exact-frame hits", lr["exact_frame_hits"], 18)
print(f"  gate NO_SHUTTLE uncal: "
      f"{u1['gate_reason_counts'].get('NO_SHUTTLE_DETECTION_ON_THE_EVENT_FRAME')}")
print(f"  gate NO_SHUTTLE cal  : "
      f"{c1['gate_reason_counts'].get('NO_SHUTTLE_DETECTION_ON_THE_EVENT_FRAME')}")
print(f"  shuttle_at_event uncal: {u1['evidence_available'].get('shuttle_at_event')}")

print("=" * 78)
print("end to end (integration json)")
it = load("outputs/integration/YONEX-All-England-Open-2025-Shi-Yu-Qi-CHN-1-vs.-"
          "Li-Shi-Feng-CHN-6-SF_integration.json")
for arm, (n, f1, sacc) in (("detected", (12, 0.4, None)),
                           ("learned", (44, 0.8, 0.6875)),
                           ("annotated", (45, 1.0, 0.766667))):
    a = it["arms"][arm]
    check(f"{arm} contacts", a["contacts"], n)
    check(f"{arm} rally f1", a["rally_metrics"]["rally_f1"], f1, 1e-4)
    check(f"{arm} stroke accuracy", a["stroke_accuracy_on_graded"], sacc, 1e-4)
le = it["arms"]["learned"]["contact_quality"]
check("learned matched recall", le["recall"], 0.844444, 1e-5)
check("learned precision", le["precision"], 0.863636, 1e-5)
check("learned count ratio", le["count_ratio"], 0.977778, 1e-5)
check("learned exact-frame hits", le["exact_frame_hits"], 18)
check("learned rally recall", it["arms"]["learned"]["rally_metrics"]["rally_recall"], 1.0)
check("detected rally recall", it["arms"]["detected"]["rally_metrics"]["rally_recall"], 0.5)
check("learned threshold served", it["learned_contact_detector"]["threshold"], 0.8)
# the live-perception side accuracy and ITS SAMPLE SIZE, because the interval the reports
# quote depends on the second as much as the first
check("learned side acc on matched (live)", le["side_accuracy_on_matched"], 0.526316, 1e-5)
check("learned side sample size (live)", le["side_evaluated_on_matched"], 38)
print(f"  failure isolation identical: "
      f"{it['failure_isolation_end_to_end']['boundaries_identical']}")

print("=" * 78)
print("performance (performance.json)")
pf = load("outputs/contact_eval/performance.json")
check("contact video fps", pf["layers"]["contact"]["video_fps_achieved"], 899.4, 20)
check("contact peak CUDA MB", pf["layers"]["contact"]["cuda_mb_peak"], 53.9, 5)
check("contact structural latency frames",
      pf["layers"]["contact"]["latency_frames_structural"], 21)
check("stroke ms per contact", pf["layers"]["stroke"]["ms_per_contact"], 3.552, 1.0)
check("total video fps", pf["added_layers_total"]["video_fps_achieved"], 857.3, 30)
check("realtime factor", pf["added_layers_total"]["realtime_factor_at_30fps"], 28.58, 1.5)
check("perception fps", pf["perception_for_comparison"]["video_fps_achieved"], 2.74, 0.1)

print("=" * 78)
print("association fit (side_emission_report.json)")
se = load("outputs/contact/side_emission_report.json")
loo = se["leave_one_video_out_summary"]
check("LOO per-contact", loo["per_contact_accuracy"]["mean_over_videos"], 0.8300, 1e-3)
check("LOO phase", loo["chain_phase_accuracy"]["mean_over_videos"], 0.8928, 1e-3)
check("LOO side", loo["side_accuracy"]["mean_over_videos"], 0.8925, 1e-3)
check("LOO side worst video", loo["side_accuracy"]["min"], 0.7549, 1e-3)
check("alternation annotated", se["alternation_rate_annotated"], 0.9982)
check("alternation predicted", se["alternation_rate_predicted"], 0.9949)
check("rally gap seconds", se["gap_seconds"], 6.0)
print(f"  transition p_same: {se['transition_p_same']}")
print(f"  transition support: {se['transition_support']}")

print("=" * 78)
if fails:
    print(f"MISMATCHES ({len(fails)}):")
    for f in fails:
        print(f"   {f}")
    sys.exit(1)
print("every checked report number matches its artefact")
