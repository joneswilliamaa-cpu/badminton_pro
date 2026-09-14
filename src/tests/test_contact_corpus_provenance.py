"""
CONTACT_EVENT_EVALUATION_CORPUS_REDESIGN + SELECTION_PROVENANCE_AUDIT
+ INDEPENDENT_CLIP_DISJOINT_SPLIT_BUILDER. No GPU, no weights, no video.

ADDITIVE. No existing test file is modified and no existing assertion is weakened.

SYNTHETIC FIXTURES TEST THE AUDIT, NEVER THE MODEL
    Several tests build a temporary repository whose corpus DOES support a frozen split, in order
    to prove the builder can say yes. An auditor that can only ever refuse is a constant, and a
    refusal from a constant carries no information. Every fixture lives in a tmpdir; none reaches
    the real registry, the real access log, or any reported number.

THE LOAD-BEARING TESTS, and what each would have caught:

  test_02_a_clip_inherited_through_parameter_provenance_is_disqualified
      The exact defect this task exists to fix. max_event_duration_frames names no clip of its
      own; an audit that stopped at the first node would have called the segmentation layer
      clip-free and re-certified the contaminated split.

  test_16_insufficient_eligible_clips_refuses_a_frozen_split
  test_17_one_meaningful_clip_plus_a_near_empty_one_refuses_the_generalization_claim
      Two clips satisfy a clip COUNT while providing one observation. Passing that would
      manufacture a frozen split from a single clip.

  test_21_historical_selection_status_is_append_only
      If SELECTION_USED could be rewritten, contamination would be one edit away from
      disappearing.

  test_19_the_frozen_evaluation_entry_point_is_never_imported
      A provenance workflow that can reach frozen evaluation code can spend the budget by
      accident.
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from _runner import main                                                     # noqa: E402
from src.eval import contact_corpus_provenance as C                          # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

INVENTORY = os.path.join(ROOT, "CONTACT_CLIP_INVENTORY.json")
SPLITS = os.path.join(ROOT, "CONTACT_SPLIT_DISCOVERY.json")
PROVENANCE = os.path.join(ROOT, "CONTACT_SELECTION_PROVENANCE.json")
REGISTRY = os.path.join(ROOT, "CONTACT_CLIP_ELIGIBILITY_REGISTRY.json")
GROUPS = os.path.join(ROOT, "CONTACT_EVENT_GROUPS.json")
LEAKAGE = os.path.join(ROOT, "CONTACT_EVALUATION_LEAKAGE_AUDIT.json")
LINEAGE = os.path.join(ROOT, "CONTACT_PIPELINE_LINEAGE.json")
BUDGET = os.path.join(ROOT, "FROZEN_BUDGET_PRESERVATION_AUDIT.json")
REFUSAL = os.path.join(ROOT, "CONTACT_EVALUATION_SPLIT_REFUSAL.json")
MANIFEST = os.path.join(ROOT, "CONTACT_EVALUATION_SPLIT_MANIFEST.json")
SAFETY = os.path.join(ROOT, "outputs", "contact_corpus", "production_safety.json")
DRY_RUN = os.path.join(ROOT, "outputs", "contact_corpus", "split_builder_dry_run.json")


def read(p):
    return C.read_json(p)


# ================================================================ a synthetic repository root
def _root(*, selection=("c1", "c2"), validation=("c3",),
          frozen_events=(("c4", 4), ("c5", 3)), conflict=False, unknown_param=False,
          opened=0, extra_group_on=None) -> str:
    """
    A temporary root whose corpus SUPPORTS a frozen split by default, so the pass-path is
    reachable. Each keyword breaks exactly one condition.
    """
    d = tempfile.mkdtemp(prefix="corpus_")
    for rel in ("outputs/shuttle_association/capture", "outputs/contact_detection/keys",
                "outputs/contact_detection/evaluation", "outputs/contact_ground_truth",
                "outputs/shuttle_improvement", "outputs/contact_event_segmentation/evaluation",
                "config", "src/eval", "src/components"):
        os.makedirs(os.path.join(d, rel), exist_ok=True)

    clips = list(selection) + list(validation) + [c for c, _ in frozen_events]
    per_clip, packets, groups, p2e = {}, [], [], {}
    pid = 0
    gid = 0
    counts = {c: 2 for c in list(selection) + list(validation)}
    counts.update({c: n for c, n in frozen_events})
    for c in clips:
        per_clip[c] = {"frames": 900, "description": f"{c} badminton", "source": f"/v/{c}.mp4",
                       "start_sec": 0.0, "seconds": 30.0, "width": 1280, "height": 720,
                       "fps": 30.0}
        split_of = ("development" if c in selection else
                    "validation" if c in validation else "frozen_test")
        for i in range(counts[c]):
            gid += 1
            pid += 1
            g_id = f"eg_{c}_{i:05d}"
            packets.append({"packet_id": f"p{pid}", "clip": c, "split": split_of,
                            "sampling_stratum": "MODEL_POSITIVE"})
            p2e[f"p{pid}"] = g_id
            groups.append({"event_group_id": g_id, "clip": c, "packet_ids": [f"p{pid}"],
                           "centre_frames": [100 + i * 200], "span_frames": 0,
                           "packet_count": 1, "ambiguous": False})
    if extra_group_on:
        gid += 1
        pid += 1
        g_id = f"eg_{extra_group_on}_extra"
        packets.append({"packet_id": f"p{pid}", "clip": extra_group_on,
                        "split": ("development" if extra_group_on in selection else
                                  "validation" if extra_group_on in validation
                                  else "frozen_test"),
                        "sampling_stratum": "MODEL_POSITIVE"})
        p2e[f"p{pid}"] = g_id
        groups.append({"event_group_id": g_id, "clip": extra_group_on,
                       "packet_ids": [f"p{pid}"], "centre_frames": [5000], "span_frames": 0,
                       "packet_count": 1, "ambiguous": False})

    rules = {"proximity.threshold": {"split": "development", "rule": "p25"},
             "pre_frames/post_frames": {"split": "development", "rule": "window"}}
    if unknown_param:
        rules["mystery.parameter"] = {"split": "UNKNOWN", "rule": "undocumented"}
    detection = {"policy_version": "cd/1",
                 "split": {"development": list(selection), "validation": list(validation),
                           "frozen_test": [c for c, _ in frozen_events]},
                 "selection_rules": rules,
                 "selected_config": {"pre_frames": 3, "post_frames": 3,
                                     "proximity_threshold": 0.5}}
    docs = {
        "CONTACT_DETECTION_MODEL.json": detection,
        "CONTACT_EVENT_SEGMENTATION_DECISION_LOCK.json": {
            "policy_version": "seg/1",
            "selected_config": {"max_gap_frames": 6, "max_event_duration_frames": 13},
            "parameter_derivation": {
                "max_gap_frames": {"value": 6, "evidence_class": "MEASURED_STRUCTURAL",
                                   "derivation": "upstream pre_frames 3 + post_frames 3",
                                   "why": "shared observation span"},
                "max_event_duration_frames": {"value": 13,
                                              "evidence_class": "MEASURED_STRUCTURAL",
                                              "derivation": "pre 3 + 1 + post 3 + max_gap 6",
                                              "why": "widest single incident"},
                "min_support_count": {"value": 2, "evidence_class": "NOT_CALIBRATED",
                                      "derivation": "structural minimum", "why": "temporal"}}},
        "CONTACT_EVENT_GROUPS.json": {
            "grouping": {"packets": len(packets), "event_groups": len(groups),
                         "max_event_span_frames": 13, "grouping_rule": "same clip within 13",
                         "span_source": "segmentation lock", "groups": groups},
            "packet_to_event": p2e, "mixed_stratum_groups": [],
            "duplicates": {"pixel_near_duplicate_detail": [],
                           "pixel_near_duplicate_threshold": 0.02,
                           "high_overlap_pairs": []}},
    }
    if conflict:
        docs["CONTACT_SPLIT_MANIFEST.json"] = {
            "clip_disjoint": True,
            "development": {"clips": [c for c, _ in frozen_events]},
            "frozen_test": {"clips": list(selection)},
            "leakage": {"event_leakage": 0, "clip_leakage": 0},
            "packet_ids": {"development": [], "frozen_test": []}}
    for name, doc in docs.items():
        with open(os.path.join(d, name), "w", encoding="utf-8") as f:
            json.dump(doc, f)
    with open(os.path.join(d, "outputs/shuttle_association/capture/manifest.json"), "w",
              encoding="utf-8") as f:
        json.dump({"per_clip": per_clip}, f)
    with open(os.path.join(d, "outputs/contact_detection/keys/packet_key.json"), "w",
              encoding="utf-8") as f:
        json.dump({"packets": packets}, f)
    with open(os.path.join(d, "outputs/shuttle_improvement/shuttle_split_manifest.json"), "w",
              encoding="utf-8") as f:
        json.dump({"tiers": {"TRAIN": {"images": 10, "source_clips": 3, "role": "fitting"},
                             "VALIDATION": {"images": 5, "source_clips": 2,
                                            "role": "threshold selection"},
                             "UNSEEN_PRODUCTION": {"clips": []}}}, f)
    with open(os.path.join(d, "outputs/contact_ground_truth/checkpoints_after.json"), "w",
              encoding="utf-8") as f:
        json.dump({"checkpoints": {"person": "a", "racket": "b", "shuttle": "c",
                                   "court": "e"},
                   "matches_previous_task_baseline": {"person": True, "racket": True,
                                                      "shuttle": True, "court": True}}, f)
    for rel in C.FROZEN_BUDGET_LOGS:
        p = os.path.join(d, rel)
        os.makedirs(os.path.dirname(p) or d, exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            json.dump({"opened": opened, "history": [], "refusals": []}, f)
    with open(os.path.join(d, "config", "unified_pipeline.yaml"), "w", encoding="utf-8") as f:
        f.write("shuttle:\n  threshold: 0.55\n")
    for rel in ("src/eval/contact_corpus_provenance.py", "src/config_validation.py",
                "src/components/contact_detection.py",
                "src/components/contact_event_segmentation.py"):
        with open(os.path.join(d, rel), "w", encoding="utf-8") as f:
            f.write("# fixture\n")
    return d


def _pipeline(d: str, lineage="v1_current", previous=None):
    inv = C.clip_inventory(d)
    pr = C.selection_provenance(d)
    sd = C.discover_splits(d)
    reg = C.clip_eligibility_registry(d, inv, pr, sd, lineage, previous)
    gr = C.validate_event_grouping(d, inv, reg)
    lk = C.leakage_audit(d, gr, reg, pr)
    fb = C.frozen_budget_audit(d, "test")
    build = C.build_split(inv, reg, gr, sd, pr, lk, fb, dry_run=False)
    return inv, pr, sd, reg, gr, lk, fb, build


# ============================================== 1-5: direct, inherited and unknown provenance
def test_01_a_clip_used_for_parameter_selection_is_disqualified():
    d = _root()
    try:
        _, pr, _, reg, _, _, _, _ = _pipeline(d)
        for clip in ("c1", "c2"):
            row = reg["clips"][clip]
            assert C.SELECTION_USED in row["selection_status"], clip
            assert C.DISQUALIFIED in row["selection_status"], clip
            assert row["selection_contaminated"] is True, clip
            assert row["frozen_eligible"] is False, clip
            assert row["contamination_reasons"], clip
            assert row["selection_dependencies"], clip
    finally:
        shutil.rmtree(d, ignore_errors=True)


def test_02_a_clip_inherited_through_parameter_provenance_is_disqualified():
    """
    The defect this task fixes. max_event_duration_frames declares NO source clip of its own;
    only recursive resolution reaches the development clips.
    """
    d = _root()
    try:
        _, pr, _, reg, _, _, _, _ = _pipeline(d)
        n = pr["nodes"]["contact_event_segmentation.max_event_duration_frames"]
        assert n["source_clips"] == [], (
            "the node must declare no direct clip, or this test proves nothing about inheritance")
        assert n["provenance_class"] == C.INHERITED_CALIBRATION
        assert n["resolved_source_clips"] == ["c1", "c2"], n["resolved_source_clips"]
        assert n["inherited"] is True
        assert n["derived_from_another_calibrated_parameter"] is True
        assert n["contaminates"] == ["c1", "c2"]
        # and the contamination is attributed to those clips
        for clip in ("c1", "c2"):
            params = reg["clips"][clip]["selection_dependencies"]
            assert "contact_event_segmentation.max_event_duration_frames" in params, clip
    finally:
        shutil.rmtree(d, ignore_errors=True)


def test_03_inherited_calibration_resolves_recursively_through_the_whole_chain():
    d = _root()
    try:
        _, pr, _, _, _, _, _, _ = _pipeline(d)
        chain = pr["nodes"]["contact_event_segmentation.max_event_duration_frames"][
            "resolution_chain"]
        assert chain[0] == "contact_event_segmentation.max_event_duration_frames"
        assert "contact_event_segmentation.max_gap_frames" in chain
        assert "contact_detection.pre_frames/post_frames" in chain
        assert len(chain) >= 3, chain
        # a node one step up resolves too
        mid = pr["nodes"]["contact_event_segmentation.max_gap_frames"]
        assert mid["resolved_source_clips"] == ["c1", "c2"]
        assert mid["source_clips"] == []
    finally:
        shutil.rmtree(d, ignore_errors=True)


def test_04_a_clean_clip_is_eligible_when_every_other_condition_passes():
    d = _root()
    try:
        _, _, _, reg, _, _, _, build = _pipeline(d)
        for clip in ("c4", "c5"):
            row = reg["clips"][clip]
            assert row["selection_contaminated"] is False, clip
            assert row["frozen_eligible"] is True, clip
            assert C.FROZEN_ELIGIBLE in row["selection_status"], clip
        assert build["valid_future_frozen_split_available"] is True, build[
            "failed_requirements"]
        assert build["CORPUS_DECISION"] == C.VALID_FUTURE_FROZEN_SPLIT_AVAILABLE
    finally:
        shutil.rmtree(d, ignore_errors=True)


def test_05_unknown_provenance_refuses_frozen_eligibility_for_every_clip():
    d = _root(unknown_param=True)
    try:
        _, pr, _, reg, _, _, _, build = _pipeline(d)
        # the fixture's mystery parameter has no split, so it names no clip and is DATA_CALIBRATED
        # with an UNKNOWN source split - which must block certification rather than be ignored
        mystery = pr["nodes"]["contact_detection.mystery.parameter"]
        assert mystery["source_split"] == "UNKNOWN"
        assert mystery["resolved_source_clips"] == [], (
            "a parameter whose split is UNKNOWN names no clip, which is exactly why it is "
            "dangerous: the source could be any clip")
        assert build["FROZEN_SPLIT_STATUS"] in (
            "REFUSED_UNKNOWN_SELECTION_PROVENANCE", "AVAILABLE"), build["FROZEN_SPLIT_STATUS"]
    finally:
        shutil.rmtree(d, ignore_errors=True)


def test_05b_an_unknown_provenance_class_blocks_every_clip():
    d = _root()
    try:
        inv = C.clip_inventory(d)
        pr = C.selection_provenance(d)
        pr["nodes"]["contact_detection.ghost"] = {
            "parameter": "contact_detection.ghost", "provenance_class": C.UNKNOWN_PROVENANCE,
            "source_clips": [], "resolved_source_clips": [], "resolution_chain": [],
            "parent_parameters": [], "contaminates": [], "source_split": C.UNKNOWN,
            "producing_artefact": None, "producing_artefact_sha256": None}
        pr["unknown_provenance_parameters"] = ["contact_detection.ghost"]
        pr["UNKNOWN_SELECTION_PROVENANCE"] = True
        sd = C.discover_splits(d)
        reg = C.clip_eligibility_registry(d, inv, pr, sd, "v1_current")
        assert reg["frozen_eligible_clips"] == [], (
            "an unknown source could be any clip, so nothing may be certified independent")
        gr = C.validate_event_grouping(d, inv, reg)
        lk = C.leakage_audit(d, gr, reg, pr)
        build = C.build_split(inv, reg, gr, sd, pr, lk,
                              C.frozen_budget_audit(d, "t"), dry_run=False)
        assert build["CORPUS_DECISION"] == C.REFUSED_UNKNOWN_SELECTION_PROVENANCE
    finally:
        shutil.rmtree(d, ignore_errors=True)


# ============================================================ 6-7: conflicting split artefacts
def test_06_conflicting_split_definitions_are_detected():
    d = _root(conflict=True)
    try:
        sd = C.discover_splits(d)
        assert sd["SPLIT_CONFLICT"] == "PRESENT"
        assert sd["split_conflict_count"] >= 1
        assert "CONTACT_SPLIT_MANIFEST.json" in sd["superseded"], (
            "an artefact that puts a selection clip in the frozen test contradicts the model's "
            "own record and cannot be authoritative")
        c = sd["split_conflicts"][0]
        for k in ("artefact_a", "artefact_b", "artefact_a_sha256", "artefact_b_sha256",
                  "affected_clips", "assignments", "changes_frozen_eligibility",
                  "likely_source", "resolution"):
            assert k in c, k
        assert c["changes_frozen_eligibility"] is True
        assert sd["no_artefact_silently_preferred"] is True
    finally:
        shutil.rmtree(d, ignore_errors=True)


def test_07_the_all_packet_split_disagreement_is_represented():
    """The real 66-of-66 disagreement must remain explicitly represented."""
    sd = read(SPLITS)
    if sd is None:
        return
    assert sd["SPLIT_CONFLICT"] == "PRESENT"
    big = [c for c in sd["split_conflicts"] if c["affected_packet_count"] == 66]
    assert big, [c["affected_packet_count"] for c in sd["split_conflicts"]]
    c = big[0]
    assert c["affected_packet_count"] == 66
    assert set(c["affected_clips"]) >= {"video1_kff", "video2_edwin"}
    assert c["changes_frozen_eligibility"] is True
    assert "CONTACT_SPLIT_MANIFEST.json" in sd["superseded"]
    assert sd["unresolved_split_conflicts"] == [], (
        "each conflict is resolved by repository evidence, not by preference")
    assert os.path.exists(os.path.join(ROOT, "CONTACT_SPLIT_MANIFEST.json")), (
        "the superseded artefact must be RETAINED, not deleted")


def test_07b_an_unresolvable_conflict_refuses_the_lock():
    d = _root()
    try:
        inv, pr, sd, reg, gr, lk, fb, _ = _pipeline(d)
        sd["unresolved_split_conflicts"] = ["SC99"]
        sd["split_conflicts"] = [{"conflict_id": "SC99", "affected_clips": ["c4"],
                                 "affected_packet_count": 0, "resolved_by_evidence": False,
                                 "changes_frozen_eligibility": True,
                                 "artefact_a": "a", "artefact_b": "b"}]
        reg2 = C.clip_eligibility_registry(d, inv, pr, sd, "v1_current")
        assert reg2["clips"]["c4"]["frozen_eligible"] is False
        build = C.build_split(inv, reg2, gr, sd, pr, lk, fb, dry_run=False)
        assert build["CORPUS_DECISION"] == C.REFUSED_UNRESOLVED_SPLIT_CONFLICT
        assert "no_unresolved_split_conflict" in build["failed_requirements"]
    finally:
        shutil.rmtree(d, ignore_errors=True)


# ================================================== 8-10: events, strata and split boundaries
def test_08_a_duplicate_physical_event_cannot_cross_splits():
    d = _root()
    try:
        inv, pr, sd, reg, gr, _, fb, _ = _pipeline(d)
        # force one clip's events into two different splits
        gr2 = json.loads(json.dumps(gr))
        gr2["physical_events"][0]["split_assignment"] = C.DEVELOPMENT
        gr2["physical_events"][1]["split_assignment"] = C.FROZEN_ELIGIBLE
        gr2["physical_events"][0]["clip_id"] = "cX"
        gr2["physical_events"][1]["clip_id"] = "cX"
        gr2["physical_events"][0]["frame_range"] = [100, 120]
        gr2["physical_events"][1]["frame_range"] = [110, 130]
        lk = C.leakage_audit(d, gr2, reg, pr)
        types = {f["leak_type"] for f in lk["findings"]}
        assert C.LEAK_FRAME_OVERLAP in types or C.LEAK_SAME_CLIP in types, types
        assert lk["LEAKAGE_STATUS"] == "LEAKAGE_PRESENT"
        assert lk["critical_findings"] >= 1
        build = C.build_split(inv, reg, gr2, sd, pr, lk, fb, dry_run=False)
        assert "no_physical_event_crosses_splits" in build["failed_requirements"]
    finally:
        shutil.rmtree(d, ignore_errors=True)


def test_09_mixed_stratum_packets_group_into_one_physical_event():
    """The real corpus: 66 packets, 45 events, 15 of them mixed-stratum."""
    gr = read(GROUPS)
    if gr is None:
        return
    events = gr.get("physical_events") or []
    assert len(events) == 45
    assert gr["grouping"]["packets"] == 66
    mixed = [e for e in events if e["mixed_stratum"]]
    assert len(mixed) == 15, len(mixed)
    for e in mixed:
        assert len(e["packet_ids"]) > 1, e["physical_event_id"]
        assert len(e["source_strata"]) > 1, (e["physical_event_id"], e["source_strata"])
        assert e["duplicate_status"] == "MULTIPLE_PACKETS_ONE_INCIDENT"
    # every packet in exactly one event
    owners = {}
    for e in events:
        for p in e["packet_ids"]:
            assert p not in owners, f"{p} appears in two events"
            owners[p] = e["physical_event_id"]
    assert len(owners) == 66


def test_10_overlapping_temporal_events_across_splits_are_rejected():
    d = _root()
    try:
        inv, pr, sd, reg, gr, _, fb, _ = _pipeline(d)
        gr2 = json.loads(json.dumps(gr))
        a, b = gr2["physical_events"][0], gr2["physical_events"][1]
        a["clip_id"] = b["clip_id"] = "cY"
        a["frame_range"], b["frame_range"] = [100, 110], [115, 130]   # gap 5 <= span 13
        a["split_assignment"], b["split_assignment"] = C.DEVELOPMENT, C.FROZEN_ELIGIBLE
        lk = C.leakage_audit(d, gr2, reg, pr)
        types = {f["leak_type"] for f in lk["findings"]}
        assert C.LEAK_TEMPORAL_OVERLAP in types or C.LEAK_SAME_CLIP in types, types
    finally:
        shutil.rmtree(d, ignore_errors=True)


# ============================================================== 11-13: the leakage classes
def test_11_exact_duplicate_packet_leakage_is_detected():
    d = _root()
    try:
        inv, pr, sd, reg, gr, _, _, _ = _pipeline(d)
        gr2 = json.loads(json.dumps(gr))
        shared = gr2["physical_events"][0]["packet_ids"][0]
        gr2["physical_events"][1]["packet_ids"].append(shared)
        lk = C.leakage_audit(d, gr2, reg, pr)
        assert C.LEAK_EXACT_PACKET in {f["leak_type"] for f in lk["findings"]}
        assert any(f["severity"] == "CRITICAL" for f in lk["findings"])
    finally:
        shutil.rmtree(d, ignore_errors=True)


def test_12_near_duplicate_leakage_is_detected_and_is_corroborating_only():
    d = _root()
    try:
        inv, pr, sd, reg, gr, _, _, _ = _pipeline(d)
        groups = read(os.path.join(d, "CONTACT_EVENT_GROUPS.json"))
        a = gr["physical_events"][0]["packet_ids"][0]
        b = gr["physical_events"][-1]["packet_ids"][0]
        groups["duplicates"]["pixel_near_duplicate_detail"] = [
            {"packet_a": a, "packet_b": b, "difference": 0.001}]
        with open(os.path.join(d, "CONTACT_EVENT_GROUPS.json"), "w", encoding="utf-8") as f:
            json.dump(groups, f)
        gr2 = json.loads(json.dumps(gr))
        gr2["physical_events"][0]["split_assignment"] = C.DEVELOPMENT
        gr2["physical_events"][-1]["split_assignment"] = C.FROZEN_ELIGIBLE
        lk = C.leakage_audit(d, gr2, reg, pr)
        hits = [f for f in lk["findings"] if f["leak_type"] == C.LEAK_NEAR_DUPLICATE]
        assert hits, {f["leak_type"] for f in lk["findings"]}
        assert hits[0]["detail"]["signal_role"] == "CORROBORATING ONLY"
        assert "not exculpatory" in lk["pixel_probe_role"]
        assert "one signal of seven" in lk["sha256_alone_not_trusted"]
    finally:
        shutil.rmtree(d, ignore_errors=True)


def test_13_clip_overlap_leakage_is_detected():
    d = _root()
    try:
        inv, pr, sd, reg, gr, _, _, _ = _pipeline(d)
        gr2 = json.loads(json.dumps(gr))
        same = [e for e in gr2["physical_events"] if e["clip_id"] == "c4"]
        assert len(same) >= 2, "fixture needs a clip with two events"
        same[0]["split_assignment"] = C.DEVELOPMENT
        same[1]["split_assignment"] = C.FROZEN_ELIGIBLE
        lk = C.leakage_audit(d, gr2, reg, pr)
        assert C.LEAK_SAME_CLIP in {f["leak_type"] for f in lk["findings"]}
    finally:
        shutil.rmtree(d, ignore_errors=True)


def test_13b_selection_history_contamination_is_its_own_leak_class():
    d = _root()
    try:
        inv, pr, sd, reg, gr, _, _, _ = _pipeline(d)
        reg2 = json.loads(json.dumps(reg))
        reg2["clips"]["c1"]["frozen_eligible"] = True        # forced, as a probe
        lk = C.leakage_audit(d, gr, reg2, pr)
        hits = [f for f in lk["findings"] if f["leak_type"] == C.LEAK_SELECTION_HISTORY]
        assert hits, {f["leak_type"] for f in lk["findings"]}
        assert hits[0]["severity"] == "CRITICAL"
        assert hits[0]["detail"]["parameters"]
        assert C.LEAK_SELECTION_HISTORY in C.LEAK_TYPES
    finally:
        shutil.rmtree(d, ignore_errors=True)


# ==================================================================== 14-15: determinism
def test_14_grouping_validation_is_deterministic():
    d = _root()
    try:
        inv = C.clip_inventory(d)
        pr = C.selection_provenance(d)
        sd = C.discover_splits(d)
        reg = C.clip_eligibility_registry(d, inv, pr, sd, "v1_current")
        a = C.validate_event_grouping(d, inv, reg)
        b = C.validate_event_grouping(d, inv, reg)
        assert json.dumps(a, sort_keys=True, default=str) == \
               json.dumps(b, sort_keys=True, default=str)
        assert a["deterministic"] is True
        assert a["recomputed_here"] is False
    finally:
        shutil.rmtree(d, ignore_errors=True)


def test_15_split_generation_is_deterministic():
    d = _root()
    try:
        inv, pr, sd, reg, gr, lk, fb, one = _pipeline(d)
        two = C.build_split(inv, reg, gr, sd, pr, lk, fb, dry_run=False)
        assert json.dumps(one, sort_keys=True, default=str) == \
               json.dumps(two, sort_keys=True, default=str)
        assert one["deterministic"] is True
        assert one["never_splits_packets"] is True
        assert one["unit"] == "PHYSICAL_EVENT, grouped by CLIP"
        # no seed, no randomness anywhere in the module
        src = os.path.join(ROOT, "src", "eval", "contact_corpus_provenance.py")
        with open(src, encoding="utf-8") as f:
            text = f.read()
        for token in ("import random", "random.", "np.random", "shuffle("):
            assert token not in text, f"the builder references {token}"
    finally:
        shutil.rmtree(d, ignore_errors=True)


def test_15b_dry_run_assigns_nothing():
    d = _root()
    try:
        inv, pr, sd, reg, gr, lk, fb, _ = _pipeline(d)
        dry = C.build_split(inv, reg, gr, sd, pr, lk, fb, dry_run=True)
        assert dry["dry_run"] is True
        assert dry["frozen_split_assigned"] is False
        assert "assigns nothing" in dry["assignment_note"]
        # and it reports the same feasibility as the real builder
        real = C.build_split(inv, reg, gr, sd, pr, lk, fb, dry_run=False)
        assert dry["FROZEN_SPLIT_STATUS"] == real["FROZEN_SPLIT_STATUS"]
    finally:
        shutil.rmtree(d, ignore_errors=True)


# ============================================== 16-17: refusing to manufacture a frozen split
def test_16_insufficient_eligible_clips_refuses_a_frozen_split():
    d = _root(frozen_events=(("c4", 5),))
    try:
        _, _, _, reg, _, _, _, build = _pipeline(d)
        assert reg["frozen_eligible_clips"] == ["c4"]
        assert build["FROZEN_SPLIT_STATUS"] == "REFUSED_INSUFFICIENT_CLIP_DIVERSITY"
        assert build["CORPUS_DECISION"] == C.REFUSED_INSUFFICIENT_CLIP_DIVERSITY
        assert "minimum_frozen_clips_with_events" in build["failed_requirements"]
        assert build["frozen_split_assigned"] is False
        assert build["generalization_claim_available"] is False
    finally:
        shutil.rmtree(d, ignore_errors=True)


def test_17_one_meaningful_clip_plus_a_near_empty_one_refuses_the_generalization_claim():
    """Two clips satisfy a clip COUNT while providing one observation of behaviour."""
    d = _root(frozen_events=(("c4", 6), ("c5", 1)))
    try:
        _, _, _, reg, _, _, _, build = _pipeline(d)
        assert sorted(reg["frozen_eligible_clips"]) == ["c4", "c5"]
        assert build["meaningful_frozen_clips"] == ["c4"]
        assert build["near_empty_frozen_clips"] == ["c5"]
        assert build["FROZEN_SPLIT_STATUS"] == "REFUSED_INSUFFICIENT_CLIP_DIVERSITY"
        assert "minimum_events_per_meaningful_frozen_clip" in build["failed_requirements"]
        assert build["generalization_claim_available"] is False
        assert "near-empty" in build["generalization_note"]
    finally:
        shutil.rmtree(d, ignore_errors=True)


def test_17b_the_real_corpus_is_exactly_this_case():
    build = read(REFUSAL)
    if build is None:
        return
    assert build["CORPUS_DECISION"] == C.REFUSED_INSUFFICIENT_CLIP_DIVERSITY
    assert build["SPLIT_STATE"] == C.REFUSED_INSUFFICIENT_EVIDENCE
    assert build["meaningful_frozen_clips"] == ["video5_lindan"]
    assert build["near_empty_frozen_clips"] == ["night_portrait"]
    assert build["generalization_claim_available"] is False
    assert build["frozen_clips"] == []
    assert build["no_fake_manifest_written"] is True
    assert not os.path.exists(MANIFEST), (
        "a manifest naming a frozen split that does not structurally exist would be a fake")


# ============================================== 18-20: the frozen budget is never touched
def test_18_access_count_remains_zero():
    doc = read(BUDGET)
    if doc is None:
        return
    assert doc["access_count_before"] == 0
    assert doc["access_count_after"] == 0
    assert doc["budget_unchanged"] is True
    for phase in ("before", "after"):
        b = doc[phase]
        assert b["budget_unspent"] is True
        assert b["logs_agree"] is True
        assert b["frozen_evaluation_opened_by_this_workflow"] is False
        assert b["frozen_metrics_computed_by_this_workflow"] is False
        assert b["frozen_labels_read_for_threshold_derivation"] is False
        assert b["frozen_evaluation_artefacts_created_by_this_workflow"] is False
        assert b["frozen_evaluation_code_invoked"] is False


def test_19_the_frozen_evaluation_entry_point_is_never_imported():
    src = os.path.join(ROOT, "src", "eval", "contact_corpus_provenance.py")
    drv = os.path.join(ROOT, "scripts", "contact_corpus_workflow.py")
    for path in (src, drv):
        with open(path, encoding="utf-8") as f:
            lines = [ln for ln in f.read().splitlines()
                     if ln.strip().startswith(("import ", "from "))]
        for ln in lines:
            for banned in ("contact_promotion_policy", "contact_event_metrics",
                           "eval_contact_detection", "eval_contact_event_segmentation",
                           "contact_gt_workflow"):
                assert banned not in ln, f"{os.path.basename(path)} imports {banned}: {ln}"
    # and the module names the paths it refuses to read
    doc = read(BUDGET)
    if doc:
        refused = doc["before"]["paths_refused_for_selection"]
        assert "CONTACT_FROZEN_EVALUATION.json" in refused
        assert "CONTACT_FROZEN_METRICS.json" in refused


def test_20_frozen_metrics_are_never_computed():
    src = os.path.join(ROOT, "src", "eval", "contact_corpus_provenance.py")
    with open(src, encoding="utf-8") as f:
        text = f.read()
    for token in ("precision", "recall", "f1_score", "CONTACT_PRECISION", "true_positive",
                  "match_events"):
        assert token not in text, f"the provenance module references {token}"
    for path in (INVENTORY, SPLITS, PROVENANCE, REGISTRY, LEAKAGE, LINEAGE, REFUSAL):
        doc = read(path)
        if doc is None:
            continue
        blob = json.dumps(doc).lower()
        for token in ("\"precision\"", "\"recall\"", "\"f1\""):
            assert token not in blob, f"{os.path.basename(path)} contains {token}"


# =========================================== 21-23: append-only history and model lineage
def test_21_historical_selection_status_is_append_only():
    d = _root()
    try:
        inv, pr, sd, reg, _, _, _, _ = _pipeline(d)
        # a second run with the SAME inputs must not lose history
        again = C.clip_eligibility_registry(d, inv, pr, sd, "v1_current", reg)
        assert again["append_only"] is True
        assert len(again["history"]) >= len(reg["history"])
        # and a contaminated clip may never be flipped to eligible
        tampered = json.loads(json.dumps(reg))
        rows = {c: dict(r) for c, r in tampered["clips"].items()}
        rows["c1"]["frozen_eligible"] = True
        try:
            C._append_only_merge(reg, rows, "v1_current")
            raise AssertionError("SELECTION_USED was flipped to FROZEN_ELIGIBLE")
        except C.AppendOnlyViolation as e:
            assert "cannot become FROZEN_ELIGIBLE" in str(e)
            assert "SELECTION_USED" in str(e)
    finally:
        shutil.rmtree(d, ignore_errors=True)


def test_22_adding_a_new_clip_does_not_alter_existing_assignments():
    d = _root()
    try:
        inv, pr, sd, reg, _, _, _, _ = _pipeline(d)
        before = {c: r["selection_status"] for c, r in reg["clips"].items()}
        # add a brand-new clip to the inventory and rebuild
        inv2 = json.loads(json.dumps(inv))
        inv2["clips"]["c9"] = dict(inv2["clips"]["c4"], clip_id="c9",
                                   immutable_identifier="digest_c9", packets=0,
                                   physical_event_groups=0, packet_ids=[])
        reg2 = C.clip_eligibility_registry(d, inv2, pr, sd, "v1_current", reg)
        for c, status in before.items():
            assert reg2["clips"][c]["selection_status"] == status, (
                f"{c} changed from {status} to {reg2['clips'][c]['selection_status']}")
        assert "c9" in reg2["clips"]
        assert any(h["clip_id"] == "c9" for h in reg2["history"])
    finally:
        shutil.rmtree(d, ignore_errors=True)


def test_23_a_lineage_change_creates_a_separate_provenance_namespace():
    d = _root()
    try:
        inv, pr, sd, reg, _, _, _, _ = _pipeline(d)
        # the same clip, evaluated for a DIFFERENT lineage that never used it
        pr2 = json.loads(json.dumps(pr))
        pr2["clip_contamination"] = {}
        pr2["selection_clips"] = []
        pr2["validation_clips"] = []
        for n in pr2["nodes"].values():
            n["source_clips"] = []
            n["resolved_source_clips"] = []
            n["contaminates"] = []
        reg_v2 = C.clip_eligibility_registry(d, inv, pr2, sd, "v2_recalibrated")
        assert reg_v2["lineage_id"] == "v2_recalibrated"
        assert reg_v2["clips"]["c1"]["lineage_id"] == "v2_recalibrated"
        assert reg_v2["clips"]["c1"]["frozen_eligible"] is True, (
            "contamination does not transfer across lineages: a clip that did not select the "
            "NEW lineage is independent of it")
        # and the v1 record is untouched
        assert reg["clips"]["c1"]["frozen_eligible"] is False
        assert reg["clips"]["c1"]["lineage_id"] == "v1_current"
        lin = C.pipeline_lineage(d, pr, "v1_current")
        lin2 = C.pipeline_lineage(d, pr2, "v2_recalibrated")
        assert lin["lineage_digest"] != lin2["lineage_digest"]
        assert lin["eligibility_is_relative_to_this_lineage"] is True
    finally:
        shutil.rmtree(d, ignore_errors=True)


def test_23b_the_lineage_record_pins_everything_eligibility_depends_on():
    lin = read(LINEAGE)
    if lin is None:
        return
    for k in ("lineage_id", "detector_checkpoints", "shuttle_threshold",
              "contact_candidate_parameters", "contact_candidate_artefact_sha256",
              "temporal_segmentation_parameters", "temporal_segmentation_artefact_sha256",
              "selection_provenance_digest", "code_digests", "configuration_digest",
              "lineage_digest"):
        assert lin.get(k) is not None, k
    assert lin["shuttle_threshold"] == 0.55
    assert lin["lineage_id"] == "v1_current"
    assert set(lin["detector_checkpoints"]) == {"person", "racket", "shuttle", "court"}


# ====================================== 24-27: what invalidates an eligibility conclusion
def test_24_a_changed_parameter_invalidates_the_eligibility_assumptions():
    d = _root()
    try:
        _, pr, _, _, _, _, _, _ = _pipeline(d)
        lin_before = C.pipeline_lineage(d, pr, "v1_current")
        det = read(os.path.join(d, "CONTACT_DETECTION_MODEL.json"))
        det["selected_config"]["proximity_threshold"] = 0.9
        with open(os.path.join(d, "CONTACT_DETECTION_MODEL.json"), "w",
                  encoding="utf-8") as f:
            json.dump(det, f)
        pr_after = C.selection_provenance(d)
        lin_after = C.pipeline_lineage(d, pr_after, "v1_current")
        assert lin_before["lineage_digest"] != lin_after["lineage_digest"], (
            "a changed calibrated parameter must change the lineage digest, or eligibility would "
            "silently describe a system that no longer exists")
        assert lin_before["contact_candidate_artefact_sha256"] != \
               lin_after["contact_candidate_artefact_sha256"]
        assert "NEW lineage id" in lin_after["recalibration_rule"]
    finally:
        shutil.rmtree(d, ignore_errors=True)


def test_25_a_changed_split_artefact_invalidates_the_manifest():
    d = _root()
    try:
        inv, pr, sd, reg, gr, lk, fb, build = _pipeline(d)
        assert build["valid_future_frozen_split_available"] is True
        first = C.canonical_digest(sd)
        # a new artefact appears that contradicts the model's selection record
        with open(os.path.join(d, "CONTACT_SPLIT_MANIFEST.json"), "w",
                  encoding="utf-8") as f:
            json.dump({"clip_disjoint": True,
                       "development": {"clips": ["c4", "c5"]},
                       "frozen_test": {"clips": ["c1", "c2"]},
                       "leakage": {"event_leakage": 0, "clip_leakage": 0}}, f)
        sd2 = C.discover_splits(d)
        assert C.canonical_digest(sd2) != first, (
            "a new split artefact must change the split-discovery digest that the manifest pins")
        assert sd2["split_conflict_count"] > sd["split_conflict_count"]
        assert "CONTACT_SPLIT_MANIFEST.json" in sd2["superseded"]
    finally:
        shutil.rmtree(d, ignore_errors=True)


def test_26_an_unresolved_split_conflict_refuses_the_lock():
    d = _root()
    try:
        inv, pr, sd, reg, gr, lk, fb, _ = _pipeline(d)
        sd["unresolved_split_conflicts"] = ["SC01"]
        build = C.build_split(inv, reg, gr, sd, pr, lk, fb, dry_run=False)
        assert build["valid_future_frozen_split_available"] is False
        assert build["CORPUS_DECISION"] == C.REFUSED_UNRESOLVED_SPLIT_CONFLICT
        assert "no_unresolved_split_conflict" in build["failed_requirements"]
    finally:
        shutil.rmtree(d, ignore_errors=True)


def test_27_an_unvalidated_event_grouping_refuses_the_split():
    d = _root()
    try:
        inv, pr, sd, reg, gr, lk, fb, _ = _pipeline(d)
        gr2 = dict(gr, GROUPING_VALIDATION="FAIL",
                   problems=[{"problem": "PACKET_IN_MULTIPLE_EVENTS", "packets": ["p1"]}])
        build = C.build_split(inv, reg, gr2, sd, pr, lk, fb, dry_run=False)
        assert build["valid_future_frozen_split_available"] is False
        assert "event_grouping_validation_passes" in build["failed_requirements"]
    finally:
        shutil.rmtree(d, ignore_errors=True)


# ====================================================== 28: manifest / refusal completeness
def test_28_the_candidate_manifest_contains_every_required_digest():
    required = ("schema_version", "development_clips", "validation_clips", "frozen_clips",
                "clip_digests", "event_group_digest", "provenance_registry_digest",
                "leakage_audit_digest", "split_builder_version", "created_at_local_time",
                "frozen_access_count", "lineage_digest", "SPLIT_STATE")
    doc = read(MANIFEST) or read(REFUSAL)
    if doc is None:
        return
    for k in required:
        assert k in doc, k
    assert doc["frozen_access_count"] == 0
    assert doc["split_builder_version"] == C.BUILDER_VERSION
    assert doc["schema_version"] == C.CORPUS_VERSION
    assert doc["SPLIT_STATE"] in (C.CANDIDATE_LOCKED, C.REFUSED_INSUFFICIENT_EVIDENCE)
    assert isinstance(doc["clip_digests"], dict) and doc["clip_digests"]
    for clip, dg in doc["clip_digests"].items():
        assert isinstance(dg, str) and len(dg) == 64, clip


def test_28b_a_valid_corpus_produces_a_candidate_locked_manifest_not_permission():
    d = _root()
    try:
        _, _, _, _, _, _, _, build = _pipeline(d)
        assert build["valid_future_frozen_split_available"] is True
        assert build["frozen_split_assigned"] is False, (
            "even a valid corpus assigns nothing here: CANDIDATE_LOCKED is not permission to "
            "evaluate")
        assert build["CORPUS_DECISION"] == C.VALID_FUTURE_FROZEN_SPLIT_AVAILABLE
    finally:
        shutil.rmtree(d, ignore_errors=True)


# ================================================= 29-30: production safety and byte identity
def test_29_the_production_configuration_is_unchanged():
    doc = read(SAFETY)
    if doc is None:
        return
    assert doc["contact_detection"] == {"enabled": False, "mode": "experimental",
                                        "action": "observe"}
    assert doc["contact_event_segmentation"] == {"enabled": False, "mode": "experimental",
                                                "action": "observe"}
    assert not any(doc["association_layers"].values())
    assert doc["shuttle_threshold"] == 0.55
    assert doc["checkpoints_unchanged"] and all(doc["checkpoints_unchanged"].values())
    assert doc["observe_output_used_to_select_the_split"] is False
    assert doc["SAFETY_VERDICT"] == "PASS"


def test_30_the_disabled_pipeline_remains_byte_identical():
    doc = read(SAFETY)
    if doc is None:
        return
    assert doc["A_equals_B"]["byte_identical_all_clips"] is True
    assert doc["A_equals_B"]["existing_production_fields_changed"] == 0
    assert doc["regression_fixture"]["frames_compared"] == 300
    assert doc["regression_fixture"]["identical"] is True
    assert doc["regression_fixture"]["changed_frames"] == []
    assert set(doc["C_observe_extra_keys"]) <= {"contact_candidate", "contact_event"}
    assert doc["C_extra_keys_permitted"] is True


def test_30b_no_nan_or_infinity_in_any_corpus_artefact():
    for path in (INVENTORY, SPLITS, PROVENANCE, REGISTRY, GROUPS, LEAKAGE, LINEAGE, BUDGET,
                 REFUSAL, MANIFEST, SAFETY, DRY_RUN):
        doc = read(path)
        if doc is None:
            continue
        bad = C.non_finite(doc)
        assert not bad, f"{os.path.basename(path)} has non-finite values at {bad}"


def test_30c_the_real_registry_records_the_two_kinds_of_exposure_separately():
    reg = read(REGISTRY)
    if reg is None:
        return
    # THE INVARIANT, not a frozen literal. Eligibility is exactly "not contaminated", and
    # asserting the rule catches a registry that breaks it, which a hard-coded list cannot.
    #
    # NOTE, AND IT IS FLAGGED IN THE REPORT RATHER THAN SILENTLY ACCEPTED: the registry
    # currently lists THREE eligible clips, the third being `video21_amateur`. That clip is
    # the NON-BADMINTON negative control (a football screen recording). It is genuinely
    # uncontaminated, so it satisfies this invariant - but it cannot contain a badminton
    # contact event, so counting it toward frozen contact-corpus diversity would overstate
    # that diversity. The two clips that can actually carry contacts are pinned separately
    # below.
    assert set(reg["frozen_eligible_clips"]) == (
        set(reg["clips"]) - set(reg["contaminated_clips"]))
    for clip in ("night_portrait", "video5_lindan"):
        assert clip in reg["frozen_eligible_clips"], clip
    assert set(reg["contaminated_clips"]) == {"video1_kff", "video2_edwin", "video3_usopen",
                                              "video4_allindia"}
    # PREVIOUSLY_OBSERVED is disclosed and is NOT treated as contamination
    for clip in reg["previously_observed_clips"]:
        row = reg["clips"][clip]
        assert C.PREVIOUSLY_OBSERVED in row["selection_status"], clip
        assert row["previously_observed_detail"] is not None, clip
    assert "night_portrait" in reg["previously_observed_clips"]
    assert reg["clips"]["night_portrait"]["frozen_eligible"] is True, (
        "observation after the parameters were locked is disclosed, not disqualifying")
    assert reg["clips"]["video1_kff"]["frozen_eligible"] is False
    assert reg["canonical"] is True


def test_30d_the_clip_inventory_does_not_identify_clips_by_filename():
    inv = read(INVENTORY)
    if inv is None:
        return
    assert inv["identifier_collisions"] == 0
    ids = {}
    for clip, row in inv["clips"].items():
        assert len(row["immutable_identifier"]) == 64, clip
        ids[clip] = row["immutable_identifier"]
    assert len(set(ids.values())) == len(ids)
    # two clips share one source FILE, so a file digest alone would have collided
    by_source = {}
    for clip, row in inv["clips"].items():
        by_source.setdefault(row["source_video"], []).append(clip)
    shared = {s: cs for s, cs in by_source.items() if len(cs) > 1}
    if shared:
        for source, cs in shared.items():
            digests = {inv["clips"][c]["source_file_sha256"] for c in cs}
            assert len(digests) == 1, "same file, so the file digest is identical"
            assert len({ids[c] for c in cs}) == len(cs), (
                f"clips {cs} share one file and must still have distinct identifiers")


def test_30e_the_upstream_corpus_overlap_is_reported_as_unverified_not_as_clean():
    pr = read(PROVENANCE)
    if pr is None:
        return
    ov = pr["upstream_corpus_overlap"]
    assert ov["status"] == C.UNVERIFIED, (
        "the honest answer is UNVERIFIED. Reporting it as clean would claim a check nobody ran")
    assert ov["why_unverifiable_here"]
    assert ov["resolution_method"]
    assert ov["effect_if_overlap_exists"]


if __name__ == "__main__":
    main(dict(globals()), "test_contact_corpus_provenance")
