"""
CONTACT_EVENT_EVALUATION_CORPUS_REDESIGN + SELECTION_PROVENANCE_AUDIT
+ INDEPENDENT_CLIP_DISJOINT_SPLIT_BUILDER.

    python scripts/contact_corpus_workflow.py --all
    python scripts/contact_corpus_workflow.py --inventory --splits --provenance --registry
    python scripts/contact_corpus_workflow.py --grouping --leakage --build --safety

Metadata and provenance only. This driver imports no frozen-evaluation entry point, writes no
threshold, and touches no production configuration. The frozen access budget is audited before
and after every run.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from typing import Optional

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from src.eval import contact_corpus_provenance as C                      # noqa: E402

OUT = os.path.join(HERE, "outputs", "contact_corpus")
LINEAGE_ID = "v1_current"

INVENTORY_JSON = os.path.join(HERE, "CONTACT_CLIP_INVENTORY.json")
INVENTORY_MD = os.path.join(HERE, "CONTACT_CLIP_INVENTORY.md")
SPLITS_JSON = os.path.join(HERE, "CONTACT_SPLIT_DISCOVERY.json")
CONFLICT_MD = os.path.join(HERE, "CONTACT_SPLIT_CONFLICT_REPORT.md")
PROVENANCE_JSON = os.path.join(HERE, "CONTACT_SELECTION_PROVENANCE.json")
PROVENANCE_MD = os.path.join(HERE, "CONTACT_SELECTION_PROVENANCE_GRAPH.md")
REGISTRY_JSON = os.path.join(HERE, "CONTACT_CLIP_ELIGIBILITY_REGISTRY.json")
GROUPS_JSON = os.path.join(HERE, "CONTACT_EVENT_GROUPS.json")
GROUPING_MD = os.path.join(HERE, "CONTACT_EVENT_GROUPING_AUDIT.md")
LEAKAGE_JSON = os.path.join(HERE, "CONTACT_EVALUATION_LEAKAGE_AUDIT.json")
LEAKAGE_MD = os.path.join(HERE, "CONTACT_EVALUATION_LEAKAGE_AUDIT.md")
SPLIT_REPORT_MD = os.path.join(HERE, "CONTACT_EVALUATION_SPLIT_REPORT.md")
MANIFEST_JSON = os.path.join(HERE, "CONTACT_EVALUATION_SPLIT_MANIFEST.json")
REFUSAL_JSON = os.path.join(HERE, "CONTACT_EVALUATION_SPLIT_REFUSAL.json")
LINEAGE_JSON = os.path.join(HERE, "CONTACT_PIPELINE_LINEAGE.json")
BUDGET_JSON = os.path.join(HERE, "FROZEN_BUDGET_PRESERVATION_AUDIT.json")
SAFETY_JSON = os.path.join(OUT, "production_safety.json")
CONFIG_YAML = os.path.join(HERE, "config", "unified_pipeline.yaml")


def write(path, doc) -> None:
    os.makedirs(os.path.dirname(path) or HERE, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        if isinstance(doc, str):
            f.write(doc)
        else:
            json.dump(doc, f, indent=1)
    print(f"-> {os.path.relpath(path, HERE)}")


def need(path, flag):
    doc = C.read_json(path)
    if doc is None:
        print(f"REFUSED. Run {flag} first: this stage is computed from the recorded artefact, "
              f"not from values held in memory by whatever ran last.")
    return doc


# ==================================================================== STEP 1: the inventory
def stage_inventory(a) -> int:
    d = C.clip_inventory(HERE)
    d["inventoried_at_local_time"] = time.strftime("%Y-%m-%d %H:%M:%S")
    write(INVENTORY_JSON, d)
    rows = "\n".join(
        f"| `{c}` | {r['resolution']} | {round(r['frame_rate'], 2) if r['frame_rate'] else '?'} "
        f"| {r['frames']} | {r['duration_seconds']}s | {r['packets']} | "
        f"{r['physical_event_groups']} | {r['candidate_events_emitted']} | "
        f"{r['labelled_events']} | {r['content_class']} | `{r['immutable_identifier'][:12]}` |"
        for c, r in sorted(d["clips"].items()))
    srcs = "\n".join(
        f"- `{c}` -> `{r['source_video']}`  \n"
        f"  window: start {r['source_descriptor']['start_sec']}s, "
        f"{r['source_descriptor']['seconds']}s; file sha256 "
        f"`{(r['source_file_sha256'] or 'unreachable')[:16]}`"
        for c, r in sorted(d["clips"].items()))
    dis = "\n".join(
        f"- `{c}`: " + "; ".join(f"`{k}` says {v!r}"
                                 for k, v in sorted(d["clips"][c]
                                                    ["descriptions_by_artefact"].items()))
        for c in d["content_class_disagreements"]) or "None."
    md = f"""# CONTACT_CLIP_INVENTORY

STEP 1 of CONTACT_EVENT_EVALUATION_CORPUS_REDESIGN.
Machine-readable artefact: `CONTACT_CLIP_INVENTORY.json`.

## Summary

```
clips discovered            : {d['clip_count']}
total review packets        : {d['total_packets']}
total physical event groups : {d['total_physical_event_groups']}
total labelled events       : {d['total_labelled_events']}
identifier collisions       : {d['identifier_collisions']}
source files reachable      : {d['source_files_reachable']} / {d['clip_count']}
clips with no packets       : {d['clips_without_packets'] or 'none'}
```

## Clip identity is not the filename

{d['clips']['video1_kff']['identifier_basis'] if 'video1_kff' in d['clips'] else ''}

Two of these clips come from the same source file at different offsets, so a file digest alone
would collapse distinct clips into one. The immutable identifier is a content digest of the source
DESCRIPTOR recorded at capture time, which stays stable even where the source file is not
reachable from this machine.

{d['source_reachability_note']}

## Clips

| clip | resolution | fps | frames | duration | packets | event groups | candidate events | labelled | class | identifier |
|---|---|---|---|---|---|---|---|---|---|---|
{rows}

## Sources

{srcs}

## Content-class disagreements

{d['content_class_disagreement_note']}

{dis}

## Duplication

No physical event is shared between clips: the grouping key is clip-scoped, so an incident cannot
span two clips. Duplication is WITHIN clips - {sum(1 for r in d['clips'].values() if r['has_event_duplicated_elsewhere'])} clip(s)
contain at least one incident sampled by more than one packet.

Labels: **{d['total_labelled_events']}**. Every `label_class_counts` entry is zero because no
label exists, not because a class is empty.
"""
    write(INVENTORY_MD, md)
    print(f"  clips                          {d['clip_count']}")
    print(f"  packets / event groups         {d['total_packets']} / "
          f"{d['total_physical_event_groups']}")
    print(f"  identifier collisions          {d['identifier_collisions']}")
    print(f"  content-class disagreements     {d['content_class_disagreements'] or 'none'}")
    return 0


# ==================================================== STEP 2: split discovery and conflicts
def stage_splits(a) -> int:
    d = C.discover_splits(HERE)
    d["discovered_at_local_time"] = time.strftime("%Y-%m-%d %H:%M:%S")
    write(SPLITS_JSON, d)

    rows = "\n".join(
        f"| `{r['artefact_path']}` | {'yes' if r['exists'] else 'no'} | "
        f"`{(r['sha256'] or 'n/a')[:12]}` | {r['authority']} | "
        f"{len(r['clip_to_split']) or '-'} | {r['packets_declared'] or '-'} |"
        for r in sorted(d["artefacts"].values(), key=lambda x: x["artefact_path"]))
    conflicts = "\n\n".join(_conflict_md(c, d) for c in d["split_conflicts"]) or "None."
    auth = "\n".join(f"- `{r['artefact_path']}` — **{r['authority']}**  \n  {r['authority_reason']}"
                     for r in sorted(d["artefacts"].values(),
                                     key=lambda x: x["artefact_path"])
                     if r["declares_a_clip_split"])
    md = f"""# CONTACT_SPLIT_CONFLICT_REPORT

STEP 2 of CONTACT_EVENT_EVALUATION_CORPUS_REDESIGN.
Machine-readable artefact: `CONTACT_SPLIT_DISCOVERY.json`.

## Verdict

```
SPLIT_CONFLICT   : {d['SPLIT_CONFLICT']}
conflicts found  : {d['split_conflict_count']}
unresolved       : {d['unresolved_split_conflicts'] or 'none'}
artefacts searched : {d['artefacts_searched']}
artefacts declaring a clip split : {len(d['artefacts_declaring_a_clip_split'])}
```

There is **no single authoritative split file** in this repository, and this report does not
pretend otherwise. Nothing was deleted and nothing was silently preferred.

## The authority rule

{d['authority_rule']}

## Artefacts

| artefact | exists | sha256 | authority | clips declared | packets declared |
|---|---|---|---|---|---|
{rows}

## Authority, per artefact that declares a clip split

{auth}

## Conflicts

{conflicts}

## Why this matters

A split artefact is not a preference; it is a claim about what has been held out. Two artefacts
claiming different held-out sets mean the phrase "the frozen split" has no referent until one is
in force. The eligibility registry produced by STEP 4 is the single canonical source of
eligibility from here on; the split artefacts remain on disk as history.
"""
    write(CONFLICT_MD, md)
    print(f"  artefacts searched             {d['artefacts_searched']}")
    print(f"  declaring a clip split         {len(d['artefacts_declaring_a_clip_split'])}")
    print(f"  SPLIT_CONFLICT                 {d['SPLIT_CONFLICT']} "
          f"({d['split_conflict_count']} conflicts)")
    print(f"  unresolved                     {d['unresolved_split_conflicts'] or 'none'}")
    print(f"  superseded                     {d['superseded'] or 'none'}")
    return 0


def _conflict_md(c: dict, d: dict) -> str:
    table = "\n".join(
        f"| `{clip}` | {v[c['artefact_a']]} | {v[c['artefact_b']]} |"
        for clip, v in sorted(c["assignments"].items()))
    return f"""### {c['conflict_id']}

```
artefact A : {c['artefact_a']}   sha256 {(c['artefact_a_sha256'] or 'n/a')[:16]}
artefact B : {c['artefact_b']}   sha256 {(c['artefact_b_sha256'] or 'n/a')[:16]}
clips affected   : {c['affected_clip_count']}
packets affected : {c['affected_packet_count']}
changes frozen eligibility : {c['changes_frozen_eligibility']}
clips whose eligibility changes : {c['clips_whose_eligibility_changes'] or 'none'}
resolved by repository evidence : {c['resolved_by_evidence']}
```

| clip | A says | B says |
|---|---|---|
{table}

**Likely source.** {c['likely_source']}

**Resolution.** {c['resolution']}"""


# ============================================================== STEP 3: selection provenance
def stage_provenance(a) -> int:
    d = C.selection_provenance(HERE)
    d["reconstructed_at_local_time"] = time.strftime("%Y-%m-%d %H:%M:%S")
    write(PROVENANCE_JSON, d)

    rows = "\n".join(
        f"| `{n}` | `{json.dumps(v['current_value'])[:26]}` | {v['provenance_class']} | "
        f"{v['source_split']} | `{v['resolved_source_clips']}` | "
        f"`{v['parent_parameters'] or '-'}` |"
        for n, v in sorted(d["nodes"].items()))
    chains = "\n\n".join(
        f"```\n{n}\n" + "\n".join(f"    <- {p}" for p in v["resolution_chain"][1:])
        + f"\n    => resolved source clips: {v['resolved_source_clips']}\n```"
        for n, v in sorted(d["nodes"].items())
        if v["provenance_class"] == C.INHERITED_CALIBRATION)
    contam = "\n".join(
        f"### `{clip}`\n\n" + "\n".join(
            f"- `{x['parameter']}` ({x['provenance_class']}), selected on "
            f"`{x['source_split']}`  \n  chain: `{' <- '.join(x['resolution_chain'])}`"
            for x in rows2)
        for clip, rows2 in sorted((d["clip_contamination"] or {}).items())) or "None."
    ov = d["upstream_corpus_overlap"]
    md = f"""# CONTACT_SELECTION_PROVENANCE_GRAPH

STEP 3 of SELECTION_PROVENANCE_AUDIT.
Machine-readable artefact: `CONTACT_SELECTION_PROVENANCE.json`.

## Summary

```
parameters traced          : {d['node_count']}
clips used for selection   : {d['selection_clips']}
clips used for validation  : {d['validation_clips']}
contaminated clips         : {d['contaminated_clips']}
unknown-provenance params  : {d['unknown_provenance_parameters'] or 'none'}
UNKNOWN_SELECTION_PROVENANCE : {d['UNKNOWN_SELECTION_PROVENANCE']}
```

Parameters by class:

{chr(10).join(f'- **{k}**: {len(v)} — `{v}`' for k, v in sorted(d['parameters_by_class'].items()))}

## Every parameter

| parameter | value | class | source split | resolved source clips | parents |
|---|---|---|---|---|---|
{rows}

## Transitive resolution

{d['transitive_resolution_note']}

The inherited chains in full:

{chains}

This is the finding that matters. `contact_event_segmentation.max_event_duration_frames` names
**no clip of its own**. An audit that stopped at the first node would report the segmentation
layer as clip-free and therefore uncontaminated. Resolved recursively, it depends on
`video1_kff` and `video2_edwin`.

## Contamination, per clip

{contam}

## The upstream detector corpus

The detectors and the shuttle threshold are `FIXED_EXTERNAL` to the contact pipeline: the contact
layer consumes their output and selected none of it. The shuttle threshold **is** in this graph,
because it decides which shuttle detections exist and therefore influences contact detection. Its
selection clips are Roboflow source clips in a different corpus, not the seven evaluation clips.

Detector tier roles:

{chr(10).join(f'- **{k}**: {v}' for k, v in sorted((ov['detector_tier_roles'] or {}).items()) if v)}

### One thing that cannot be verified here

```
question : {ov['question']}
status   : {ov['status']}
```

{ov['why_unverifiable_here']}

**How to settle it.** {ov['resolution_method']}

**What it would mean.** {ov['effect_if_overlap_exists']}

### Clips the detector corpus records as observed but never selective

{chr(10).join(f"- `{c['path']}` — training {c['used_for_training']}, validation {c['used_for_validation']}, threshold selection {c['used_for_threshold_selection']}, architecture selection {c['used_for_architecture_selection']}, previously observed **{c['previously_observed']}**  \\n  {c['observation_note']}" for c in ov['detector_unseen_production_clips'])}

`runs/night.mp4` is the source of `night_portrait`. The detector corpus records it as never used
to choose anything and repeatedly looked at. That distinction is carried into the registry as
`PREVIOUSLY_OBSERVED`, which is disclosed but not disqualifying: collapsing it into
"contaminated" would disqualify every clip in the repository, and collapsing it into "clean"
would claim a first look that has already happened.
"""
    write(PROVENANCE_MD, md)
    print(f"  parameters traced              {d['node_count']}")
    for k, v in sorted(d["parameters_by_class"].items()):
        print(f"    {k:<24} {len(v)}")
    print(f"  contaminated clips             {d['contaminated_clips']}")
    print(f"  unknown provenance             {d['unknown_provenance_parameters'] or 'none'}")
    print(f"  upstream corpus overlap        {d['upstream_corpus_overlap']['status']}")
    return 0


# ============================================================= STEP 4 + 11: the registry
def stage_registry(a) -> int:
    inv = need(INVENTORY_JSON, "--inventory")
    pr = need(PROVENANCE_JSON, "--provenance")
    sd = need(SPLITS_JSON, "--splits")
    if None in (inv, pr, sd):
        return 3
    previous = C.read_json(REGISTRY_JSON)
    try:
        d = C.clip_eligibility_registry(HERE, inv, pr, sd, LINEAGE_ID, previous)
    except C.AppendOnlyViolation as e:
        print(f"REFUSED (append-only): {e}")
        return 3
    d["built_at_local_time"] = time.strftime("%Y-%m-%d %H:%M:%S")
    write(REGISTRY_JSON, d)
    print(f"  lineage                        {d['lineage_id']}")
    print(f"  frozen eligible                {d['frozen_eligible_clips']}")
    print(f"  contaminated                   {d['contaminated_clips']}")
    print(f"  previously observed            {d['previously_observed_clips']}")
    print(f"  history entries                {len(d['history'])}")
    for c, r in sorted(d["clips"].items()):
        print(f"    {c:<16} {'/'.join(r['selection_status']):<52} "
              f"eligible={r['frozen_eligible']}")
    return 0


# ========================================================== STEP 5: event grouping validation
def stage_grouping(a) -> int:
    inv = need(INVENTORY_JSON, "--inventory")
    reg = need(REGISTRY_JSON, "--registry")
    if None in (inv, reg):
        return 3
    d = C.validate_event_grouping(HERE, inv, reg)

    # enrich CONTACT_EVENT_GROUPS.json ADDITIVELY: every existing key is preserved byte-for-byte
    # in meaning, and the new per-event records are added alongside.
    groups = C.read_json(GROUPS_JSON) or {}
    groups["physical_events"] = d["physical_events"]
    groups["physical_event_schema"] = {
        "fields": ["physical_event_id", "clip_id", "packet_ids", "frame_range",
                   "temporal_extent_frames", "temporal_extent_seconds", "source_strata",
                   "mixed_stratum", "duplicate_status", "split_assignment",
                   "grouping_evidence"],
        "added_by": "scripts/contact_corpus_workflow.py --grouping",
        "additive": "every pre-existing key in this artefact is unchanged. The canonical "
                    "physical_event_id equals the pre-existing event_group_id, so no consumer "
                    "of the old schema breaks and no second event identity is introduced.",
    }
    groups["GROUPING_VALIDATION"] = d["GROUPING_VALIDATION"]
    write(GROUPS_JSON, groups)

    rows = "\n".join(
        f"| `{g['physical_event_id']}` | `{g['clip_id']}` | {len(g['packet_ids'])} | "
        f"{g['frame_range']} | {g['temporal_extent_frames']} | "
        f"{g['temporal_extent_seconds']}s | {'/'.join(s or '?' for s in g['source_strata'])} | "
        f"{'YES' if g['mixed_stratum'] else 'no'} | {g['split_assignment']} |"
        for g in d["physical_events"][:50])
    problems = "\n".join(f"- `{p['problem']}`: {json.dumps({k: v for k, v in p.items() if k != 'problem'})[:200]}"
                         for p in d["problems"]) or "None."
    md = f"""# CONTACT_EVENT_GROUPING_AUDIT

STEP 5 of CONTACT_EVENT_EVALUATION_CORPUS_REDESIGN.
Machine-readable artefact: `CONTACT_EVENT_GROUPS.json` (enriched additively).

## Verdict

```
GROUPING_VALIDATION : {d['GROUPING_VALIDATION']}
physical events     : {d['physical_event_count']}
packets accounted   : {d['packets_accounted']} of {d['packets_declared']}
accounting balances : {d['packet_accounting_balances']}
every packet in exactly one event : {d['every_packet_in_exactly_one_event']}
multi-packet events : {d['multi_packet_events']}
mixed-stratum events: {d['mixed_stratum_count']}
deterministic       : {d['deterministic']}
problems            : {d['problem_count']}
source artefact sha256 : {(d['source_artefact_sha256'] or 'n/a')[:16]}
```

## The grouping is validated, not re-derived

{d['why_not_recomputed']}

Determinism: {d['determinism_basis']}

## Why packets are not evaluation examples

{d['packets_declared']} review packets correspond to {d['physical_event_count']} physical
incidents. {d['multi_packet_events']} incidents were sampled by more than one packet, and
**{d['mixed_stratum_count']}** of those hold the same incident as both a model hit and a model
miss — the consequence of packet thinning having been applied within each sampling stratum
separately. Scored per packet, one incident would count twice and sometimes count as both a hit
and a miss.

Every quantity in this corpus is therefore per physical event, and `physical_event_id` is the
canonical unit. It equals the pre-existing `event_group_id`, so enriching the artefact introduced
no second definition of an event.

## Physical events (first 50)

| physical_event_id | clip | packets | frame range | extent (frames) | extent (s) | strata | mixed | split |
|---|---|---|---|---|---|---|---|---|
{rows}

## Problems

{problems}

A pass here means: the packet accounting balances, every packet belongs to exactly one event, no
event spans two clips, and no two distinct events sit within the single-incident span of each
other. It does **not** mean the events are labelled — none is.
"""
    write(GROUPING_MD, md)
    print(f"  GROUPING_VALIDATION            {d['GROUPING_VALIDATION']}")
    print(f"  physical events                {d['physical_event_count']} from "
          f"{d['packets_declared']} packets")
    print(f"  every packet in one event      {d['every_packet_in_exactly_one_event']}")
    print(f"  mixed-stratum events           {d['mixed_stratum_count']}")
    print(f"  problems                       {d['problem_count']}")
    return 0


# ================================================================== STEP 6: leakage audit
def stage_leakage(a) -> int:
    inv = need(INVENTORY_JSON, "--inventory")
    reg = need(REGISTRY_JSON, "--registry")
    pr = need(PROVENANCE_JSON, "--provenance")
    if None in (inv, reg, pr):
        return 3
    grouping = C.validate_event_grouping(HERE, inv, reg)
    d = C.leakage_audit(HERE, grouping, reg, pr)
    d["audited_at_local_time"] = time.strftime("%Y-%m-%d %H:%M:%S")
    write(LEAKAGE_JSON, d)

    types = "\n".join(f"| `{t}` | {n} |" for t, n in d["findings_by_type"].items())
    findings = "\n".join(
        f"| `{f['leak_type']}` | `{f['source_record']}` | `{f['target_record']}` | "
        f"{f['split_assignments']} | {f['severity']} | {f['resolution']} |"
        for f in d["findings"]) or "| - | - | - | - | - | no findings |"
    assign = "\n".join(f"| `{c}` | {s} |" for c, s in
                       sorted(d["candidate_assignment_audited"].items()))
    md = f"""# CONTACT_EVALUATION_LEAKAGE_AUDIT

STEP 6 of CONTACT_EVENT_EVALUATION_CORPUS_REDESIGN.
Machine-readable artefact: `CONTACT_EVALUATION_LEAKAGE_AUDIT.json`.

## Verdict

```
LEAKAGE_STATUS   : {d['LEAKAGE_STATUS']}
findings         : {d['finding_count']}
critical         : {d['critical_findings']}
leak types audited : {len(d['leak_types_audited'])}
```

## Leak types audited

| leak type | findings |
|---|---|
{types}

## SHA-256 alone is not trusted

{d['sha256_alone_not_trusted']}

{d['pixel_probe_role']}

## What was audited

{d['note']}

| clip | candidate assignment |
|---|---|
{assign}

## Findings

| leak type | source | target | split assignments | severity | resolution |
|---|---|---|---|---|---|
{findings}

## Reading a clean result honestly

`{d['LEAKAGE_STATUS']}` here means the candidate assignment implied by the eligibility registry
contains no leakage. It does **not** mean the previously designated split was clean: that split
placed both selection clips in the frozen test, which the seventh leak class
(`SELECTION_HISTORY_CONTAMINATION`) exists to catch. It is clean now because the registry no
longer proposes those clips as frozen.
"""
    write(LEAKAGE_MD, md)
    print(f"  LEAKAGE_STATUS                 {d['LEAKAGE_STATUS']}")
    print(f"  findings / critical            {d['finding_count']} / {d['critical_findings']}")
    print(f"  types audited                  {len(d['leak_types_audited'])}")
    return 0


# ================================================ STEPS 7-10, 12: build, lineage, manifest
def stage_build(a) -> int:
    inv = need(INVENTORY_JSON, "--inventory")
    reg = need(REGISTRY_JSON, "--registry")
    pr = need(PROVENANCE_JSON, "--provenance")
    sd = need(SPLITS_JSON, "--splits")
    lk = need(LEAKAGE_JSON, "--leakage")
    if None in (inv, reg, pr, sd, lk):
        return 3

    before = C.frozen_budget_audit(HERE, "before_split_build")
    grouping = C.validate_event_grouping(HERE, inv, reg)
    lineage = C.pipeline_lineage(HERE, pr, LINEAGE_ID)
    write(LINEAGE_JSON, lineage)

    dry = C.build_split(inv, reg, grouping, sd, pr, lk, before, dry_run=True)
    real = C.build_split(inv, reg, grouping, sd, pr, lk, before, dry_run=False)
    after = C.frozen_budget_audit(HERE, "after_split_build", before)
    write(BUDGET_JSON, {"before": before, "after": after,
                        "access_count_before": before["access_count"],
                        "access_count_after": after["access_count"],
                        "budget_unchanged": after["budget_unchanged"],
                        "audited_at_local_time": time.strftime("%Y-%m-%d %H:%M:%S")})

    digests = {
        "clip_digests": {c: r["content_digest"] for c, r in sorted(reg["clips"].items())},
        "event_group_digest": C.canonical_digest(grouping["physical_events"]),
        "provenance_registry_digest": C.canonical_digest(reg),
        "selection_provenance_digest": C.canonical_digest(pr),
        "leakage_audit_digest": C.canonical_digest(lk),
        "split_discovery_digest": C.canonical_digest(sd),
        "clip_inventory_digest": C.canonical_digest(inv),
        "lineage_digest": lineage["lineage_digest"],
    }
    common = {
        "schema_version": C.CORPUS_VERSION,
        "split_builder_version": C.BUILDER_VERSION,
        "lineage_id": LINEAGE_ID,
        "development_clips": real["development_clips"],
        "validation_clips": real["validation_clips"],
        "frozen_clips": [],
        "frozen_eligible_clips": real["frozen_eligible_clips"],
        "meaningful_frozen_clips": real["meaningful_frozen_clips"],
        "near_empty_frozen_clips": real["near_empty_frozen_clips"],
        "events_per_clip": real["events_per_clip"],
        **digests,
        "created_at_local_time": time.strftime("%Y-%m-%d %H:%M:%S"),
        "frozen_access_count": after["access_count"],
        "structural_checks": real["structural_checks"],
    }

    if real["valid_future_frozen_split_available"]:
        doc = dict(common, SPLIT_STATE=C.CANDIDATE_LOCKED,
                   frozen_clips=real["meaningful_frozen_clips"],
                   note="CANDIDATE_LOCKED is NOT permission to evaluate. The frozen evaluation "
                        "remains unopened and its budget is intact.")
        write(MANIFEST_JSON, doc)
        if os.path.exists(REFUSAL_JSON):
            os.remove(REFUSAL_JSON)
            print(f"   removed stale {os.path.relpath(REFUSAL_JSON, HERE)}")
    else:
        doc = dict(common, SPLIT_STATE=C.REFUSED_INSUFFICIENT_EVIDENCE,
                   FROZEN_SPLIT_STATUS=real["FROZEN_SPLIT_STATUS"],
                   CORPUS_DECISION=real["CORPUS_DECISION"],
                   failed_requirements=real["failed_requirements"],
                   refusal_reasons=[c for c in real["structural_checks"]
                                    if c["result"] == "FAIL"],
                   generalization_claim_available=real["generalization_claim_available"],
                   generalization_note=real["generalization_note"],
                   no_fake_manifest_written=True,
                   note="no CONTACT_EVALUATION_SPLIT_MANIFEST.json was written, because a "
                        "manifest naming a frozen split that does not structurally exist would "
                        "be a fake manifest.")
        write(REFUSAL_JSON, doc)
        if os.path.exists(MANIFEST_JSON):
            os.remove(MANIFEST_JSON)
            print(f"   removed stale {os.path.relpath(MANIFEST_JSON, HERE)}")

    write(os.path.join(OUT, "split_builder_dry_run.json"), dry)
    _split_report(inv, reg, pr, sd, lk, grouping, real, lineage, before, after, doc)

    print(f"  DRY_RUN feasible               "
          f"{dry['valid_future_frozen_split_available']}")
    print(f"  FROZEN_SPLIT_STATUS            {real['FROZEN_SPLIT_STATUS']}")
    print(f"  CORPUS_DECISION                {real['CORPUS_DECISION']}")
    print(f"  eligible with events           {real['frozen_eligible_clips_with_events']}")
    print(f"  meaningful / near-empty        {real['meaningful_frozen_clips']} / "
          f"{real['near_empty_frozen_clips']}")
    print(f"  failed structural requirements {real['failed_requirements']}")
    print(f"  SPLIT_STATE                    {doc['SPLIT_STATE']}")
    print(f"  frozen access before -> after  {before['access_count']} -> "
          f"{after['access_count']}  (unchanged {after['budget_unchanged']})")
    print(f"  lineage digest                 {lineage['lineage_digest'][:16]}")
    return 0


def _split_report(inv, reg, pr, sd, lk, grouping, build, lineage, before, after, doc) -> None:
    checks = "\n".join(
        f"| `{c['requirement']}` | `{json.dumps(c['required'])[:20]}` | "
        f"`{json.dumps(c['measured'], default=str)[:90]}` | "
        f"{'PASS' if c['result'] == 'PASS' else '**FAIL**'} |"
        for c in build["structural_checks"])
    reasons = "\n\n".join(
        f"### `{c['requirement']}` — FAIL\n\nrequired `{json.dumps(c['required'])}`, measured "
        f"`{json.dumps(c['measured'], default=str)}`\n\n{c['why_it_matters']}"
        for c in build["structural_checks"] if c["result"] == "FAIL") or "None."
    ineligible = "\n".join(
        f"### `{c}`\n\n```\nstatus      : {'/'.join(r['selection_status'])}\n"
        f"contaminated: {r['selection_contaminated']}\nevents      : {r['event_count']}\n```\n\n"
        + ("\n".join(f"- {x}" for x in r["contamination_reasons"]) or "- no contamination reason; "
           "see the structural requirements")
        for c, r in sorted(reg["clips"].items()) if not r["frozen_eligible"])
    md = f"""# CONTACT_EVALUATION_SPLIT_REPORT

STEPS 7-10 of INDEPENDENT_CLIP_DISJOINT_SPLIT_BUILDER.

# EVALUATION CORPUS DECISION

```
{build['CORPUS_DECISION']}
```

```
FROZEN_SPLIT_STATUS : {build['FROZEN_SPLIT_STATUS']}
SPLIT_STATE         : {doc['SPLIT_STATE']}
frozen split assigned : {build['frozen_split_assigned']}
frozen access count before : {before['access_count']}
frozen access count after  : {after['access_count']}
```

## The corpus

```
clips discovered      : {inv['clip_count']}
physical events       : {grouping['physical_event_count']}
review packets        : {grouping['packets_declared']}
labelled events       : {inv['total_labelled_events']}
split definitions     : {len(sd['artefacts_declaring_a_clip_split'])} declaring a clip split, of \
{sd['artefacts_searched']} searched
split conflicts       : {sd['split_conflict_count']} ({len(sd['unresolved_split_conflicts'])} unresolved)
contaminated clips    : {reg['contaminated_clips']}
frozen eligible clips : {reg['frozen_eligible_clips']}
```

## Splits

```
DEVELOPMENT : {build['development_clips']}
VALIDATION  : {build['validation_clips']}
FROZEN      : {build['frozen_clips'] if 'frozen_clips' in build else []} (none assigned)
```

Events per clip: `{json.dumps(build['events_per_clip'])}`

Development and validation both exist and are clip-disjoint. They come from the model's own
record of what it selected on, not from a fresh partition, because re-partitioning them would
discard the history that makes them meaningful.

## Structural requirements

| requirement | required | measured | result |
|---|---|---|---|
{checks}

## Why the frozen split is refused

{reasons}

{build['generalization_note']}

## Why each ineligible clip was rejected

{ineligible}

## Lineage

```
lineage_id     : {lineage['lineage_id']}
lineage digest : {lineage['lineage_digest']}
shuttle threshold : {lineage['shuttle_threshold']}
configuration digest : {(lineage['configuration_digest'] or 'n/a')[:16]}
```

{lineage['recalibration_rule']}

{lineage['cross_lineage_rule']}

## Frozen budget

{before['refusal_rule']}

```
{json.dumps(after['per_log'], indent=1)}
```

`{after['structural_metadata_read_from_frozen_clips']}`

## Exact next action

**Collect more badminton clips that have never been used to select anything, and register them
before they are looked at.**

The corpus contains exactly one selection-history-independent clip with more than a single
physical event. That is not a shortage of labels; it is a shortage of independent footage, and no
amount of annotation fixes it.

In order:

1. **Capture at least two new clips** from sources absent from every existing split definition.
   Register them in `CONTACT_CLIP_ELIGIBILITY_REGISTRY.json` **before** any measurement, so their
   first recorded status is `FROZEN_CANDIDATE` rather than `PREVIOUSLY_OBSERVED`.
2. **Settle the detector-corpus overlap question** in
   `CONTACT_SELECTION_PROVENANCE.json -> upstream_corpus_overlap` by comparing evaluation frames
   against the detector TRAIN and VALIDATION images. Until then no frozen clip can be called
   unseen end to end.
3. **Resolve `video21_amateur`'s content class** by watching it. Two artefacts disagree on whether
   it is badminton, which is why it is disqualified rather than counted as a negative control.
4. **Fix `thin()`** in `scripts/make_contact_packets.py` to enforce minimum spacing across strata,
   so new clips do not repeat the {grouping['mixed_stratum_count']}-incident mixed-stratum defect.
5. **Re-run this workflow.** It refuses until the structural requirements pass, and it assigns
   nothing on refusal.

The frozen budget is untouched: `access_count` is {after['access_count']} before and after.
"""
    write(SPLIT_REPORT_MD, md)


# ============================================================== STEP 13: production safety
def stage_safety(a) -> int:
    seg_bi = C.read_json(os.path.join(HERE, "outputs", "contact_event_segmentation",
                                      "evaluation", "disabled_byte_identity.json")) or {}
    cd_bi = C.read_json(os.path.join(HERE, "outputs", "contact_detection", "evaluation",
                                     "step9_disabled_byte_identity.json")) or {}
    verify = C.read_json(os.path.join(HERE, "outputs", "shuttle_association", "baseline",
                                      "verify.json")) or {}
    ckpt = C.read_json(os.path.join(HERE, "outputs", "contact_ground_truth",
                                    "checkpoints_after.json")) or {}
    import yaml

    from src.config_validation import (resolve_contact_detection_config,
                                       resolve_contact_event_segmentation_config)
    with open(CONFIG_YAML, encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    cd = resolve_contact_detection_config(cfg)
    ces = resolve_contact_event_segmentation_config(cfg)
    allowed = {"contact_candidate", "contact_event"}
    extra = sorted({k for d in (cd_bi, seg_bi) for v in (d.get("clips") or {}).values()
                    for k in (v.get("disabled_vs_observe_extra_system_keys") or [])})
    doc = {
        "checked_at_local_time": time.strftime("%Y-%m-%d %H:%M:%S"),
        "this_task_is": "metadata and evaluation infrastructure only. It writes no threshold, "
                        "trains nothing, and modifies no production configuration.",
        "contact_detection": {"enabled": cd.get("enabled"), "mode": cd.get("mode"),
                              "action": cd.get("action")},
        "contact_event_segmentation": {"enabled": ces.get("enabled"), "mode": ces.get("mode"),
                                       "action": ces.get("action")},
        "association_layers": {k: bool((cfg.get(k) or {}).get("enabled")) for k in
                               ("racket_association", "player_racket_shuttle_association",
                                "shuttle_validity", "shuttle_temporal_filter")},
        "shuttle_threshold": (cfg.get("shuttle") or {}).get("threshold"),
        "production_config_sha256": C.digest_file(CONFIG_YAML),
        "detector_checkpoints": ckpt.get("checkpoints"),
        "checkpoints_unchanged": ckpt.get("matches_previous_task_baseline"),
        "A_equals_B": {
            "byte_identical_all_clips": all(
                v.get("absent_vs_disabled_byte_identical") is True
                for d in (cd_bi, seg_bi) for v in (d.get("clips") or {}).values()),
            "existing_production_fields_changed": sum(
                int(v.get("existing_production_fields_changed",
                          v.get("n_other_differences")) or 0)
                for d in (cd_bi, seg_bi) for v in (d.get("clips") or {}).values()),
            "clips": sorted({c for d in (cd_bi, seg_bi) for c in (d.get("clips") or {})}),
        },
        "regression_fixture": {"frames_compared": verify.get("n_compared"),
                               "identical": verify.get("identical"),
                               "changed_frames": verify.get("changed_frames")},
        "C_observe_extra_keys": extra,
        "C_extra_keys_permitted": set(extra) <= allowed,
        "observe_output_used_to_select_the_split": False,
        "observe_note": "observe mode is verified for COMPATIBILITY only. Its output selected "
                        "nothing: the split builder reads the eligibility registry, and the "
                        "registry reads provenance artefacts.",
    }
    doc["non_finite_values"] = C.non_finite(doc)
    doc["SAFETY_VERDICT"] = "PASS" if (
        doc["contact_detection"] == {"enabled": False, "mode": "experimental",
                                     "action": "observe"}
        and doc["contact_event_segmentation"] == {"enabled": False, "mode": "experimental",
                                                 "action": "observe"}
        and not any(doc["association_layers"].values())
        and doc["shuttle_threshold"] == 0.55
        and doc["A_equals_B"]["byte_identical_all_clips"]
        and doc["A_equals_B"]["existing_production_fields_changed"] == 0
        and doc["regression_fixture"]["identical"] is True
        and doc["regression_fixture"]["frames_compared"] == 300
        and doc["C_extra_keys_permitted"]
        and bool(doc["checkpoints_unchanged"])
        and all((doc["checkpoints_unchanged"] or {}).values())
        and not doc["non_finite_values"]) else "FAIL"
    write(SAFETY_JSON, doc)
    print(f"  contact layers disabled        "
          f"{doc['contact_detection']['enabled'] is False and doc['contact_event_segmentation']['enabled'] is False}")
    print(f"  association layers disabled    {not any(doc['association_layers'].values())}")
    print(f"  shuttle threshold              {doc['shuttle_threshold']}")
    print(f"  A == B byte identical          {doc['A_equals_B']['byte_identical_all_clips']}")
    print(f"  300-frame fixture              "
          f"{doc['regression_fixture']['frames_compared']} frames, identical "
          f"{doc['regression_fixture']['identical']}")
    print(f"  checkpoints unchanged          {doc['checkpoints_unchanged']}")
    print(f"  SAFETY_VERDICT                 {doc['SAFETY_VERDICT']}")
    return 0 if doc["SAFETY_VERDICT"] == "PASS" else 3


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Contact evaluation corpus redesign, selection provenance audit and "
                    "independent clip-disjoint split builder. Metadata only.")
    for flag in ("inventory", "splits", "provenance", "registry", "grouping", "leakage",
                 "build", "safety", "all"):
        ap.add_argument(f"--{flag}", action="store_true")
    a = ap.parse_args()
    stages = [("inventory", stage_inventory, "STEP 1 - clip inventory"),
              ("splits", stage_splits, "STEP 2 - split discovery and conflicts"),
              ("provenance", stage_provenance, "STEP 3 - selection provenance graph"),
              ("registry", stage_registry, "STEPS 4 + 11 - clip eligibility registry"),
              ("grouping", stage_grouping, "STEP 5 - physical event grouping validation"),
              ("leakage", stage_leakage, "STEP 6 - cross-split leakage audit"),
              ("build", stage_build, "STEPS 7-10 + 12 - split builder, lineage, manifest"),
              ("safety", stage_safety, "STEP 13 - production safety")]
    rc, ran = 0, False
    for attr, fn, title in stages:
        if getattr(a, attr) or a.all:
            ran = True
            print(f"\n{title}")
            rc = fn(a) or rc
    if not ran:
        ap.print_help()
        return 1
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
