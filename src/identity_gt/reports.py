"""Markdown renderings of the per-session agreement and freeze records (written next to the
JSON they are made from; the JSON is the record, the markdown is for reading)."""
from __future__ import annotations

from typing import Any, Dict, Optional


def _pct(v: Optional[float]) -> str:
    return "n/a" if v is None else f"{100 * v:.1f} %"


def _kappa(k: Dict[str, Any]) -> str:
    if not k:
        return "—"
    if k.get("status") == "COMPUTED":
        return (f"κ = {k['kappa']:.3f} (n = {k['units']}, p_o {k['observed_agreement']:.3f}, "
                f"p_e {k['expected_agreement']:.3f})")
    return f"not computed: {k.get('reason')}"


def agreement_markdown(r: Dict[str, Any]) -> str:
    m = r["metrics"]
    lines = [
        f"# Agreement report: session {r['session_id']}",
        "",
        f"Video `{r['video_id']}`. Computed {r.get('computed_at', '')} from the two LOCKED "
        f"primary reviews ({r['agreement_version']}).",
        "",
        f"- Items in the manifest: {r['items_in_manifest']}; answered by both: "
        f"{r['items_annotated_by_both']}.",
        f"- Boundary tolerance: {r['boundary_tolerance_frames']} frames.",
        "",
        "## Metrics",
        "",
        "| metric | unit | samples | agree | disagree | agreement | kappa |",
        "|---|---|---|---|---|---|---|",
    ]
    for name in ("exact_agreement", "semantic_identity_agreement", "uncertainty_agreement",
                 "off_court_agreement", "transition_boundary_agreement"):
        x = m[name]
        kap = x.get("segment_level_kappa") or x.get("kappa")
        lines.append(f"| {name.replace('_', ' ')} | {x['unit']} | {x['sample_count']} | "
                     f"{x['agreement_count']} | {x['disagreement_count']} | "
                     f"{_pct(x['agreement'])} | {_kappa(kap)} |")
    lines += ["", "Frame-level proportions are frame-weighted: frames of one tracker segment "
              "are consecutive, so they are not independent decisions and no frame-level kappa "
              "is reported. Segment-level kappa is reported only when its pre-declared "
              "conditions hold.", "", "## Name mapping (B → A)", ""]
    nm = r["name_mapping"]
    lines.append(f"Method: {nm['method']}.")
    lines.append("")
    if nm["reviewer_b_to_reviewer_a"]:
        for b, a in nm["reviewer_b_to_reviewer_a"].items():
            lines.append(f"- B `{b}` → A `{a}`")
    else:
        lines.append("- (no PLAYER labels co-occur)")
    lines += ["", "## Disagreements", "",
              f"{r['disagreements']['count']} region(s) covering "
              f"{r['disagreements']['observation_frames']} observation frames.", "",
              "| type | regions | observation frames |", "|---|---|---|"]
    for t, v in r["disagreements"]["by_type"].items():
        lines.append(f"| {t} | {v['count']} | {v['observation_frames']} |")
    return "\n".join(lines) + "\n"


def freeze_markdown(doc: Dict[str, Any], meta: Dict[str, Any], written: Dict[str, Any]) -> str:
    agreed = sum(1 for r in doc["records"] if r["provenance"]["basis"] == "AGREED")
    lines = [
        f"# Freeze report: {doc['ground_truth_version']}",
        "",
        f"- Session `{doc['session_id']}`, video `{doc['video_id']}` "
        f"(sha256 `{doc['video_sha256']}`).",
        f"- Benchmark `{doc['benchmark_version']}`, dataset `{doc['dataset_version']}`, "
        f"manifest sha256 `{doc['manifest_sha256']}`.",
        f"- Frozen {meta['frozen_at']} by `{meta['frozen_by']}`.",
        f"- Records: {doc['record_count']} ({agreed} agreed, "
        f"{doc['record_count'] - agreed} adjudicated).",
        f"- Disagreements: {meta['disagreements']}; adjudication records: "
        f"{meta['adjudication_records']}.",
        f"- Ordering: {', '.join(doc['ordering'])}.",
        f"- **ground_truth_hash: `{written['ground_truth_hash']}`**",
        f"- Real store and registry: {meta['real_store']}.",
        "",
        "## Files (SHA256SUMS)",
        "",
    ]
    for name, sha in written["files"].items():
        lines.append(f"- `{sha}`  {name}")
    lines += ["", "`identity_ground_truth.json` is the canonical document itself, so its file "
              "sha256 equals the ground_truth_hash. `scripts/identity_gt.py verify` rebuilds it "
              "from the append-only store and compares."]
    return "\n".join(lines) + "\n"
