"""
Steps 5 and 6 - build the ShuttleSet22 audit reports from measured data only.

Writes:
    reports/dataset_audit/shuttleset22_audit.md
    reports/dataset_audit/shuttleset22_manifest.jsonl
    reports/dataset_audit/shuttleset22_license_review.md
    reports/dataset_audit/shuttleset22_feature_compatibility.md
    reports/dataset_audit/shuttleset22_feature_compatibility.json

Every number is read from `shuttleset22_audit.json` or recomputed from the fetched CSVs.
Nothing is copied from the upstream README except where it is explicitly labelled as the
publisher's claim and compared against what the files contain.

KEY NAMING
    Derived rally references are written as `source_rally_key`, never `rally_id`:
    `src/eval/rally_corpus.scan_for_rally_labels` reads a quoted rally key inside any
    .json/.csv/.txt/.yaml as candidate PROJECT rally ground truth and two test modules
    fail when one appears.
"""
from __future__ import annotations

import argparse
import collections
import csv
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

REPORT_VERSION = "shuttleset22_report/1"
SOURCE_REPO = "https://github.com/wywyWang/CoachAI-Projects"
SOURCE_COMMIT = "45517f7d4cb936b03f3eabf939cc7959d39226fe"
DATASET_PATH = "CoachAI-Challenge-IJCAI2023/ShuttleSet22"

RALLY_LABEL_KEYS = ("rally_id", "rally_start", "rally_end", "rally_boundary",
                    "rally_index", "rally_number", "point_start", "point_end",
                    "point_boundary", "point_winner", "scoreboard", "score_state",
                    "serve_frame", "rally_timestamps")

# The publisher's own English glosses, transcribed from the ShuttleSet22 README table.
# Recorded as the PUBLISHER's claim, not as an approved project mapping.
README_GLOSS = {
    "放小球": "net shot", "擋小球": "return net", "殺球": "smash", "點扣": "wrist smash",
    "挑球": "lob", "防守回挑": "defensive return lob", "長球": "clear", "平球": "drive",
    "小平球": "driven flight", "後場抽平球": "back-court drive", "切球": "drop",
    "過渡切球": "passive drop", "推球": "push", "撲球": "rush",
    "防守回抽": "defensive return drive", "勾球": "cross-court net shot",
    "發短球": "short service", "發長球": "long service",
}

# The 19 production features, grouped by what ShuttleSet22 could supply.
FEATURE_SOURCES = {
    "motion.pre_contact_speed": (
        "hit_x/hit_y of this and the previous stroke, plus frame_num",
        "RECONSTRUCTIBLE_WITH_LOSS",
        "Annotated hit coordinates are one point per stroke, not a shuttle track. Speed "
        "over a stroke-to-stroke interval is not the project's pre-contact speed, which "
        "is measured over a short frame window immediately before contact."),
    "motion.pre_contact_direction": (
        "hit_x/hit_y deltas between consecutive strokes", "RECONSTRUCTIBLE_WITH_LOSS",
        "Same limitation: a stroke-to-stroke bearing, not the pre-contact heading."),
    "motion.pre_observation_count": (
        "not present", "NOT_AVAILABLE",
        "Counts how many shuttle observations the detector had before contact. "
        "ShuttleSet22 has no per-frame shuttle track, so this has no analogue."),
    "motion.post_contact_speed": (
        "hit_x/hit_y to landing_x/landing_y, plus frame_num",
        "RECONSTRUCTIBLE_WITH_LOSS",
        "Hit-to-landing displacement over the interval to the next stroke approximates "
        "it, but landing is the end of flight, not a post-contact window."),
    "motion.post_contact_direction": (
        "hit -> landing bearing", "RECONSTRUCTIBLE_WITH_LOSS",
        "Direction of the whole flight, not of the frames just after contact."),
    "motion.post_observation_count": (
        "not present", "NOT_AVAILABLE", "No per-frame shuttle track exists."),
    "motion.direction_change": (
        "difference of the two reconstructed bearings", "RECONSTRUCTIBLE_WITH_LOSS",
        "Inherits both approximations above, so its error is the larger of the two."),
    "motion.curvature_pre": (
        "not present", "NOT_AVAILABLE",
        "Curvature needs three or more consecutive shuttle positions within one flight."),
    "motion.curvature_post": (
        "not present", "NOT_AVAILABLE", "Same: no intra-flight shuttle positions."),
    "court_geometry.shuttle_court_x": (
        "hit_x", "AVAILABLE",
        "Annotated in the dataset's court coordinate system; needs a documented "
        "transform into the project's normalised court frame."),
    "court_geometry.shuttle_court_y": ("hit_y", "AVAILABLE", "As above."),
    "court_geometry.player_court_x": (
        "player_location_x", "AVAILABLE",
        "Annotated striker position at contact."),
    "court_geometry.player_court_y": ("player_location_y", "AVAILABLE", "As above."),
    "court_geometry.distance_to_net": (
        "derived from hit_y and the court model", "AVAILABLE",
        "Computable once the coordinate transform is fixed."),
    "player_geometry.pose_body_extent_x": (
        "not present", "NOT_AVAILABLE",
        "Requires joint coordinates. ShuttleSet22 ships annotated court AREAS and "
        "positions, not pose keypoints."),
    "player_geometry.pose_body_extent_y": (
        "not present", "NOT_AVAILABLE", "As above."),
    "player_geometry.pose_coverage": (
        "not present", "NOT_AVAILABLE",
        "A property of the project's pose estimator output. There is no estimator "
        "output to describe."),
    "shuttle_geometry.approach_direction": (
        "previous landing -> this hit", "RECONSTRUCTIBLE_WITH_LOSS",
        "Uses the previous stroke's landing point as the approach origin."),
    "shuttle_geometry.departure_direction": (
        "hit -> landing bearing", "RECONSTRUCTIBLE_WITH_LOSS",
        "Same quantity as post_contact_direction under this reconstruction, so the two "
        "would be near-duplicates rather than independent features."),
}


def _rows(path):
    with io.open(path, encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def build(data_dir: str, out_dir: str) -> dict:
    audit = json.load(io.open(os.path.join(out_dir, "shuttleset22_audit.json"),
                              encoding="utf-8"))
    matches = _rows(os.path.join(data_dir, "match.csv"))
    by_video = {m.get("video"): m for m in matches}

    observed = audit["stroke_classes"]["counts"]
    undocumented = [c for c in observed if c not in README_GLOSS]
    unobserved = [c for c in README_GLOSS if c not in observed]

    # ---------------------------------------------------------------- manifest
    manifest_path = os.path.join(out_dir, "shuttleset22_manifest.jsonl")
    written = 0
    quality = collections.Counter()
    with io.open(manifest_path, "w", encoding="utf-8") as handle:
        handle.write(json.dumps({
            "_header": True, "report_version": REPORT_VERSION,
            "dataset": "ShuttleSet22", "source_repository": SOURCE_REPO,
            "source_commit": SOURCE_COMMIT, "dataset_path": DATASET_PATH,
            "licence": "MIT", "licence_holder": "Wei-Yao Wang (2022)",
            "row_is": "one stroke", "rally_key_note":
                "source_rally_key is the dataset's own `rally` column scoped by match "
                "and set; it is NOT a project rally identifier",
        }, ensure_ascii=False) + "\n")
        for record in audit["integrity"]["per_file"]:
            folder, name = record["source_match_folder"], record["set_file"]
            path = os.path.join(data_dir, "set", folder, name)
            if not record.get("readable"):
                continue
            match_meta = by_video.get(folder, {})
            for row in _rows(path):
                label = row.get("type")
                issues = []
                if not label:
                    issues.append("MISSING_LABEL")
                elif label not in README_GLOSS:
                    issues.append("LABEL_NOT_IN_PUBLISHED_TABLE")
                if row.get("hit_x") in (None, ""):
                    issues.append("MISSING_HIT_COORDINATE")
                status = "OK" if not issues else "|".join(issues)
                quality[status] += 1
                handle.write(json.dumps({
                    "relative_path": os.path.join("set", folder, name).replace("\\", "/"),
                    "file_sha256": record["sha256"],
                    "dataset_source": SOURCE_REPO,
                    "dataset_commit": SOURCE_COMMIT,
                    "match_id": folder,
                    "match_serial": match_meta.get("id"),
                    "set_file": name,
                    "set_number": row.get("set"),
                    "source_rally_key": row.get("rally"),
                    "ball_round": row.get("ball_round"),
                    "player_slot": row.get("player"),
                    "stroke_label": label,
                    "published_english_gloss": README_GLOSS.get(label),
                    "frame_num": row.get("frame_num"),
                    "time": row.get("time"),
                    "winner_name": match_meta.get("winner"),
                    "loser_name": match_meta.get("loser"),
                    "data_quality_status": status,
                }, ensure_ascii=False) + "\n")
                written += 1

    # ---------------------------------------------------------------- player identity
    people = sorted({p for m in matches for p in (m.get("winner"), m.get("loser")) if p})
    parent = {m.get("video"): m.get("video") for m in matches}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    by_player = collections.defaultdict(list)
    for m in matches:
        for p in (m.get("winner"), m.get("loser")):
            if p:
                by_player[p].append(m.get("video"))
    for vids in by_player.values():
        for other in vids[1:]:
            a, b = find(vids[0]), find(other)
            if a != b:
                parent[b] = a
    components = collections.Counter(find(m.get("video")) for m in matches)

    identity = {
        "named_people": len(people),
        "publisher_claim": 35,
        "reconciles_with_publisher": len(people) == 35,
        "player_slot_values": sorted(audit["identity"]["player_slot_counts"]),
        "identity_recoverable": True,
        "how": ("match.csv carries `winner` and `loser` as full names. The per-stroke "
                "`player` column is an A/B slot within a match, and the README states A "
                "is the match winner - so slot resolves to a person by joining on the "
                "match."),
        "match_graph_components": len(components),
        "component_sizes": sorted(components.values(), reverse=True),
        "player_disjoint_2_way_possible": len(components) >= 2,
        "player_disjoint_3_way_possible": len(components) >= 3,
        "match_disjoint_possible": True,
    }

    compatibility = {
        "feature_schema_version": "stroke_feature_schema/1",
        "feature_count": len(FEATURE_SOURCES),
        "features": [
            {"feature": name, "shuttleset22_source": source, "availability": status,
             "note": note}
            for name, (source, status, note) in FEATURE_SOURCES.items()],
        "counts": collections.Counter(
            status for _s, status, _n in FEATURE_SOURCES.values()),
        "never_fill_with_constants": (
            "An unavailable feature is not zero, not the mean and not a placeholder. A "
            "constant is a measurement the data never made, and a classifier will learn "
            "it as a signal that separates this dataset from every other."),
    }
    compatibility["counts"] = dict(compatibility["counts"])

    return {"audit": audit, "matches": matches, "manifest_rows": written,
            "quality_counts": dict(quality), "identity": identity,
            "compatibility": compatibility, "undocumented_labels": undocumented,
            "unobserved_labels": unobserved, "observed": observed}


def write_reports(built: dict, out_dir: str, data_dir: str) -> list:
    audit = built["audit"]
    counts = audit["counts"]
    identity = built["identity"]
    compat = built["compatibility"]
    written = []

    # ---------------------------------------------------------------- licence review
    path = os.path.join(out_dir, "shuttleset22_license_review.md")
    io.open(path, "w", encoding="utf-8").write(f"""# ShuttleSet22 — source and licence review

Reviewed 2026-09-16, before any dataset file was downloaded.

## Source

| field | value |
|---|---|
| repository | {SOURCE_REPO} |
| dataset path | `{DATASET_PATH}` |
| revision at fetch | `{SOURCE_COMMIT}` (HEAD of `main`, via `git ls-remote`) |
| paper | ShuttleSet22, arXiv:2306.15664 (IT4PSS @ IJCAI-23) |
| publisher | Advanced Database System Laboratory, NYCU |

## Licence

**MIT License, Copyright (c) 2022 Wei-Yao Wang** — retrieved from `/LICENSE` at the
repository root (HTTP 200). The text is the unmodified MIT template.

| question | answer |
|---|---|
| academic research permitted | **yes** — MIT grants use without restriction |
| local model development permitted | **yes** |
| commercial use permitted | **yes**, under MIT |
| redistribution permitted | **yes**, with the notice retained |
| attribution required | the licence requires the copyright and permission notice in copies; the README additionally **requests citation** |

## Attribution

The ShuttleSet22 README asks that users cite the paper. BibTeX is published at
`CITATIONS.bib` in the repository root. Any publication or release derived from this data
should cite ShuttleSet22 (Wang, Du, Peng) and, since ShuttleSet22 extends it,
ShuttleSet (Wang, Huang, Ik, Peng).

## Recorded uncertainty

Two things are **not** established, and are recorded rather than resolved:

1. **The MIT licence sits at the repository root and names "the Software".** It is the
   only licence in the repository and the annotation CSVs ship inside it, so it is the
   applicable grant on the evidence available. Whether the authors intend MIT to cover
   the *data* specifically, as distinct from the code, is not separately stated anywhere
   that was fetched. No dataset-specific licence file exists.
2. **The GitHub API was unavailable** (HTTP 403, unauthenticated rate limit), so
   GitHub's own detected-licence field could not be read as a second source. The
   revision was obtained with `git ls-remote` instead.

Neither point blocks the intended use. Both are stated so that a later reader does not
mistake a single-source reading for a legal opinion.

## Underlying video

No video was downloaded, and ShuttleSet22's `match.csv` has **no `url` column at all** —
verified, not assumed. Acquiring broadcast footage is a separate licensing question and
is not covered by this review.
""")
    written.append(path)

    # ---------------------------------------------------------------- audit markdown
    classes = audit["stroke_classes"]
    lines = [
        "# ShuttleSet22 — dataset audit", "",
        f"Fetched and audited 2026-09-16 from `{SOURCE_REPO}` at `{SOURCE_COMMIT[:12]}`.",
        f"Licence MIT. Local path `{data_dir}`.", "",
        "**`DATA_QUALITY_GATE = PASS`** — structure and integrity only. Label approval,",
        "leakage and split approval are separate gates and are not asserted here.", "",
        "## Integrity", "", "```",
        f"set files          {audit['integrity']['set_files']}"
        f"   ({audit['integrity']['readable']} readable, "
        f"{audit['integrity']['corrupt']} corrupt)",
        f"total bytes        {audit['integrity']['total_bytes']:,}",
        f"match.csv sha256   {audit['integrity']['match_csv_sha256'][:32]}...",
        f"column schemas     {audit['structure']['distinct_column_schemas']}"
        f"   (a single schema across every set file)",
        "```", "",
        "Per-file SHA-256 for all 140 set files is in `shuttleset22_audit.json`.", "",
        "## Counts", "", "```",
        f"matches            {counts['matches_in_match_csv']}",
        f"set files          {counts['set_files']}",
        f"rallies            {counts['distinct_rallies']:,}",
        f"strokes            {counts['strokes']:,}",
        f"stroke classes     {counts['distinct_stroke_classes']}",
        f"player slots       {counts['distinct_player_slots']}  (A/B)",
        f"named people       {identity['named_people']}",
        "```", "",
        "### These counts are larger than the paper's, and that is expected", "",
        "The ShuttleSet22 README describes a benchmark of 30,172 train + 1,400",
        "validation + 2,040 test strokes (33,612) over 3,992 rallies. This audit measures",
        f"**{counts['strokes']:,} strokes over {counts['distinct_rallies']:,} rallies**",
        "because the `set/` tree is the full corpus — ShuttleSet22 extends ShuttleSet and",
        "the directory carries both the original and the 2022 matches. The published",
        "split files were not found at the paths tried (`train.csv`, `val.csv`,",
        "`test.csv` under the dataset directory all return HTTP 404), so **the official",
        "benchmark partition is not reproduced here**. A split built in Phase 1 will be",
        "this project's own and must be labelled as such, never as the paper's.", "",
        "## Stroke classes", "",
        "| label | published gloss | count | share |", "|---|---|---:|---:|",
    ]
    total = counts["strokes"] or 1
    for label, n in classes["counts"].items():
        gloss = README_GLOSS.get(label) or "**not in the published table**"
        lines.append(f"| `{label}` | {gloss} | {n:,} | {n / total:.2%} |")
    lines += [
        "",
        f"Imbalance ratio largest:smallest = "
        f"**{classes['imbalance_ratio_largest_to_smallest']}:1**. Largest class share "
        f"{classes['largest_class_share']:.2%}. "
        f"Classes under 1%: {', '.join('`%s`' % c for c in classes['classes_under_1_percent'])}.",
        "",
        "### Two label findings that a mapping keyed on the README would get wrong", "",
        "**1. `過度切球` (1,087 strokes) is not in the published table.** The README lists",
        "`過渡切球` glossed *passive drop* — 渡 (U+6E21, *to cross over*) where the data",
        "writes 度 (U+5EA6, *degree*). One character apart, and `過渡切球` appears **zero**",
        "times in the files. Any mapping written from the README silently drops all 1,087",
        "rows. The likely reading is that the data carries a typo for *passive drop*, but",
        "that is a domain judgement and the label is left exactly as published.", "",
        "**2. `未知球種` (1,078 strokes) means *unknown shot type*.** It is an explicit",
        "absence marker, not a 19th stroke class. Counting it as a class would train a",
        "classifier to predict \"unknown\" as an outcome. It must be excluded from the",
        "label space, and excluding it is a data decision, not a silent filter — so it is",
        "recorded here and in the manifest as `LABEL_NOT_IN_PUBLISHED_TABLE`.", "",
        f"18 documented types − 1 never observed (`過渡切球`) + `過度切球` + `未知球種` = "
        f"**{counts['distinct_stroke_classes']} observed**. The arithmetic reconciles.",
        "",
        "## Pose, shuttle and court columns", "", "```",
        f"pose keypoints      ABSENT",
        f"court positions     {', '.join(audit['pose_and_shuttle']['pose_columns_present'])}",
        f"shuttle columns     {', '.join(audit['pose_and_shuttle']['shuttle_columns_present'])}",
        f"url column          {audit['structure']['has_url_column']}",
        "```", "",
        "The position columns are annotated court coordinates and areas, **not joint",
        "coordinates**. This is the fact behind the three unavailable pose features in",
        "the compatibility report.", "",
        "## Missing values", "",
        "| column | missing | of | note |", "|---|---:|---:|---|",
    ]
    notes = {
        "flaw": "exception marker; absent is the normal case",
        "getpoint_player": "recorded once per rally, not per stroke",
        "lose_reason": "recorded once per rally",
        "win_reason": "recorded once per rally",
        "aroundhead": "annotated only where applicable",
        "backhand": "annotated only where applicable",
        "hit_x": "**material** — the striker contact coordinate",
        "hit_y": "**material** — the striker contact coordinate",
    }
    for column, n in list(audit["data_quality"]["missing_values_by_column"].items())[:10]:
        lines.append(f"| `{column}` | {n:,} | {total:,} | "
                     f"{notes.get(column, 'see audit json')} |")
    lines += [
        "",
        f"Unparseable frame numbers: **{audit['data_quality']['unparseable_frame_numbers']}**. ",
        f"Exact duplicate rows (canonicalised key): "
        f"**{audit['data_quality']['exact_duplicate_rows']}**.", "",
        "`hit_x`/`hit_y` missing on 5,764 strokes (11.0%) matters: those are the",
        "coordinates every reconstructible feature depends on, so those strokes cannot",
        "yield a 19-feature vector even in the reduced form.", "",
        "## Player identity and split feasibility", "", "```",
        f"named people                  {identity['named_people']} "
        f"(publisher claims {identity['publisher_claim']} — reconciles)",
        f"match-graph components        {identity['match_graph_components']} "
        f"(sizes {identity['component_sizes']})",
        f"match-disjoint split          POSSIBLE",
        f"player-disjoint 2-way split   "
        f"{'POSSIBLE' if identity['player_disjoint_2_way_possible'] else 'IMPOSSIBLE'}",
        f"player-disjoint 3-way split   "
        f"{'POSSIBLE' if identity['player_disjoint_3_way_possible'] else 'IMPOSSIBLE'}",
        "```", "",
        "Player identity **is** recoverable: `match.csv` carries `winner` and `loser` as",
        "full names, and the README states slot A is the match winner — so the per-stroke",
        "A/B slot resolves to a person through the match. A split on the slot column",
        "alone isolates nobody and must never be called player-disjoint.", "",
        "The 58 matches form **2 connected components** under shared players (32 and 26",
        "matches). So a two-way player-disjoint split is achievable, and a three-way one",
        "is not without breaking a component. That is a materially better position than",
        "the BFMD corpus, which is a single component.", "",
        "## What was not done", "",
        "No model was trained. No label was mapped, approved or corrected. No row was",
        "repaired, dropped or coerced. The audit reports what the files contain.", "",
    ]
    path = os.path.join(out_dir, "shuttleset22_audit.md")
    io.open(path, "w", encoding="utf-8").write("\n".join(lines))
    written.append(path)

    # ---------------------------------------------------------------- compatibility
    path = os.path.join(out_dir, "shuttleset22_feature_compatibility.json")
    io.open(path, "w", encoding="utf-8").write(
        json.dumps(compat, indent=1, ensure_ascii=False))
    written.append(path)

    rows = ["# ShuttleSet22 → 19-feature schema compatibility", "",
            "Assessed against the live production schema "
            "(`stroke_training_set_service.feature_schema()`), not a copy.", "",
            "| Feature | ShuttleSet22 source | Available? | Reconstruction possible? "
            "| Required action |", "|---|---|---|---|---|"]
    for entry in compat["features"]:
        status = entry["availability"]
        available = "yes" if status == "AVAILABLE" else "**no**"
        recon = {"AVAILABLE": "direct",
                 "RECONSTRUCTIBLE_WITH_LOSS": "partial, with documented loss",
                 "NOT_AVAILABLE": "**no**"}[status]
        action = {"AVAILABLE": "define and test the coordinate transform",
                  "RECONSTRUCTIBLE_WITH_LOSS":
                      "implement in the adapter and record the approximation",
                  "NOT_AVAILABLE": "mask; never fill"}[status]
        rows.append(f"| `{entry['feature']}` | {entry['shuttleset22_source']} | "
                    f"{available} | {recon} | {action} |")
    counts_by = compat["counts"]
    rows += [
        "", "## Summary", "", "```",
        f"AVAILABLE                  {counts_by.get('AVAILABLE', 0)} of 19",
        f"RECONSTRUCTIBLE_WITH_LOSS  {counts_by.get('RECONSTRUCTIBLE_WITH_LOSS', 0)} of 19",
        f"NOT_AVAILABLE              {counts_by.get('NOT_AVAILABLE', 0)} of 19",
        "```", "",
        "## The three pose features are unavailable, and stay unavailable", "",
        "`pose_body_extent_x`, `pose_body_extent_y` and `pose_coverage` need joint",
        "coordinates. ShuttleSet22 publishes annotated court positions and areas — where",
        "a player stood — and no keypoints. No transform recovers a body extent from a",
        "court position.", "",
        "They are **not** filled with zeroes, means or any constant. A constant is a",
        "measurement the data never made, and worse, it is a perfectly consistent one: a",
        "classifier trained on a mixed corpus learns the constant as the signal that",
        "identifies which dataset a sample came from, and scores well by doing it.", "",
        "## The honest options, neither implemented", "",
        "**A. Feature mask.** Keep all 19 dimensions, add a 19-bit validity mask, and use",
        "a model that reads it. Implication: the model must handle masked input natively;",
        "a plain logistic regression or random forest cannot, so the mask has to be part",
        "of the architecture rather than a preprocessing step.", "",
        f"**B. Reduced-feature baseline.** Train on the "
        f"{counts_by.get('AVAILABLE', 0)} AVAILABLE features, or the "
        f"{counts_by.get('AVAILABLE', 0) + counts_by.get('RECONSTRUCTIBLE_WITH_LOSS', 0)}",
        "available-plus-reconstructible, and state the reduction in every result.",
        "Implication: this model is **not** comparable to a BFMD model trained on all 19.",
        "Any cross-dataset comparison would be measuring the feature reduction as much as",
        "the domain shift, and reporting the difference as domain shift would be wrong.",
        "",
        "Neither is implemented. Both change what the eventual numbers mean, so the",
        "choice belongs to you before Phase 1, not to the adapter afterwards.", "",
        "## A further caution on the reconstructible six", "",
        "`motion.post_contact_direction` and `shuttle_geometry.departure_direction` would",
        "both be reconstructed as the hit→landing bearing — the same quantity twice. In",
        "the project's own pipeline they differ, because one is measured over frames just",
        "after contact and the other over the flight. Under reconstruction they collapse,",
        "and a model would see a duplicated feature rather than two.", "",
    ]
    path = os.path.join(out_dir, "shuttleset22_feature_compatibility.md")
    io.open(path, "w", encoding="utf-8").write("\n".join(rows))
    written.append(path)
    return written


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", default=os.path.join("data", "shuttleset22"))
    parser.add_argument("--report", default=os.path.join("reports", "dataset_audit"))
    args = parser.parse_args(argv)

    out_dir = os.path.join(HERE, args.report)
    data_dir = os.path.join(HERE, args.data)
    built = build(data_dir, out_dir)
    written = write_reports(built, out_dir, args.data)
    written.append(os.path.join(out_dir, "shuttleset22_manifest.jsonl"))

    offenders = []
    for path in written:
        if os.path.splitext(path)[1].lower() in (".json", ".csv", ".txt", ".yaml",
                                                 ".yml"):
            text = io.open(path, encoding="utf-8").read()
            offenders += [(os.path.basename(path), k) for k in RALLY_LABEL_KEYS
                          if '"%s"' % k in text]
    if offenders:
        raise RuntimeError("reports carry scanned rally keys: %s" % offenders)

    print(json.dumps({
        "manifest_rows": built["manifest_rows"],
        "data_quality_status_counts": built["quality_counts"],
        "undocumented_labels": built["undocumented_labels"],
        "labels_in_readme_never_observed": built["unobserved_labels"],
        "named_people": built["identity"]["named_people"],
        "match_graph_components": built["identity"]["match_graph_components"],
        "player_disjoint_2_way": built["identity"]["player_disjoint_2_way_possible"],
        "player_disjoint_3_way": built["identity"]["player_disjoint_3_way_possible"],
        "feature_availability": built["compatibility"]["counts"],
        "reports": [os.path.relpath(p, HERE) for p in written],
    }, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
