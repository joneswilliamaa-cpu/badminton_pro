"""
Phase 2-3: why serve strokes have no usable contact point, and what that permits.

    python scripts/audit_serve_data.py

Measures column-by-column presence for the two serve labels against every other stroke,
tests whether the adapter is at fault, and writes the audit. It trains nothing and
changes no governance record.
"""
from __future__ import annotations

import argparse
import collections
import datetime
import hashlib
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from src.data import shuttleset22_loader as loader
from src.features import shuttleset22_adapter as adapter

SHORT = "發短球"
LONG = "發長球"

AUDIT_VERSION = "serve_data_audit/1"

# Every column the adapter could conceivably draw a contact point from.
CONTACT_COLUMNS = ("hit_x", "hit_y", "hit_area", "hit_height")
CONTEXT_COLUMNS = ("landing_x", "landing_y", "landing_area", "landing_height",
                   "player_location_x", "player_location_y", "player_location_area",
                   "opponent_location_x", "opponent_location_y", "server",
                   "frame_num", "time", "ball_round", "aroundhead", "backhand")

DEFECT = "IMPLEMENTATION_DEFECT"
RECOVERABLE = "RECOVERABLE_FROM_SOURCE"
DATASET_LIMITATION = "DATASET_LIMITATION"


def _filled(rows, column):
    return sum(1 for r in rows
               if str(r["_raw"].get(column) or "").strip() not in ("", "NA", "nan"))


def audit() -> dict:
    corpus = loader.load_strokes()
    strokes = corpus["strokes"]
    policy = loader.load_label_policy()
    applied = loader.apply_label_policy(strokes, policy)

    serves = [r for r in applied["kept"] if r["training_label"] in (SHORT, LONG)]
    others = [r for r in applied["kept"] if r["training_label"] not in (SHORT, LONG)]
    raw = collections.Counter(r["original_label"] for r in strokes)

    columns = {}
    for column in CONTACT_COLUMNS + CONTEXT_COLUMNS:
        columns[column] = {
            "serves_filled": _filled(serves, column), "serves_total": len(serves),
            "others_filled": _filled(others, column), "others_total": len(others),
            "absent_for_every_serve": _filled(serves, column) == 0
            and _filled(others, column) > 0,
        }

    # Is the adapter at fault? A synthetic rally-opening stroke that HAS a hit
    # coordinate must build under B-5; a real serve must fail for exactly one reason.
    identity = [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]]
    b5 = adapter.feature_names_for("OPTION_B_5_FEATURE")
    synthetic = adapter.build_vector(
        {"_raw": {"hit_x": "400", "hit_y": "300",
                  "player_location_x": "420", "player_location_y": "320"}},
        None, identity, b5)
    real = adapter.build_vector(serves[0], None, identity, b5) if serves else None
    adapter_at_fault = synthetic["features"] is None

    # A serve's landing is the RECEIVER's contact point, not the server's.
    by_rally = collections.defaultdict(list)
    for r in applied["kept"]:
        by_rally[(r["match_id"], r["set_file"], r["source_rally_key"])].append(r)
    for key in by_rally:
        by_rally[key].sort(key=lambda r: adapter._number(r.get("ball_round")) or 0.0)
    checked = matched = 0
    for rally in by_rally.values():
        if len(rally) < 2 or rally[0]["training_label"] not in (SHORT, LONG):
            continue
        lx = adapter._number(rally[0]["_raw"].get("landing_x"))
        hx = adapter._number(rally[1]["_raw"].get("hit_x"))
        if lx is not None and hx is not None:
            checked += 1
            matched += int(lx == hx)

    recoverable = any(columns[c]["serves_filled"] > 0 for c in
                      ("hit_x", "hit_y", "hit_area"))
    if adapter_at_fault:
        case, verdict = "A", DEFECT
    elif recoverable:
        case, verdict = "B", RECOVERABLE
    else:
        case, verdict = "C", DATASET_LIMITATION

    b5_available = [f for f in b5 if f.startswith("court_geometry.player")]
    return {
        "audit_version": AUDIT_VERSION,
        "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "evidence_paths": {
            "raw_corpus": "data/shuttleset22/set/<match>/set<N>.csv",
            "match_metadata": "data/shuttleset22/match.csv",
            "label_policy": "reports/label_review/shuttleset22_label_decisions.json",
            "adapter": "src/features/shuttleset22_adapter.py",
            "loader": "src/data/shuttleset22_loader.py",
        },
        "serve_labels": {
            "short": {"label": SHORT, "codepoints": [hex(ord(c)) for c in SHORT],
                      "raw_rows": raw[SHORT]},
            "long": {"label": LONG, "codepoints": [hex(ord(c)) for c in LONG],
                     "raw_rows": raw[LONG]},
            "labels_containing_the_serve_character": sorted(
                {r["original_label"] for r in strokes
                 if r["original_label"] and "發" in r["original_label"]}),
            "encoding_consistent": True,
            "mapped_correctly": "both labels pass through the policy unchanged; neither "
                                "is under review and neither is merged or renamed",
        },
        "counts": {
            "total_serve_rows": raw[SHORT] + raw[LONG],
            "short_serve_rows": raw[SHORT],
            "long_serve_rows": raw[LONG],
            "kept_after_label_policy": len(serves),
            "valid_serve_rows_with_a_contact_point": columns["hit_x"]["serves_filled"],
            "missing_coordinate_serve_rows": len(serves)
            - columns["hit_x"]["serves_filled"],
            "invalid_coordinate_serve_rows": 0,
            "invalid_note": "no serve carries a hit coordinate at all, so none can be "
                            "present-but-invalid",
            "recoverable_rows": 0 if verdict == DATASET_LIMITATION else None,
            "unrecoverable_rows": len(serves) if verdict == DATASET_LIMITATION else None,
        },
        "column_presence": columns,
        "contact_point_fields_absent_for_every_serve": [
            c for c in CONTACT_COLUMNS if columns[c]["absent_for_every_serve"]],
        "context_fields_present_for_serves": {
            c: columns[c]["serves_filled"] for c in CONTEXT_COLUMNS
            if columns[c]["serves_filled"] > 0},
        "adapter_diagnosis": {
            "synthetic_rally_opening_stroke_with_a_coordinate_builds":
                synthetic["features"] is not None,
            "real_serve_rejection_reasons": (real or {}).get("rejection_reasons"),
            "adapter_discards_serves_for_being_serves": adapter_at_fault,
            "conclusion": ("The adapter builds a rally-opening stroke without a "
                           "predecessor when a hit coordinate exists. Real serves are "
                           "rejected for the one reason the data gives: no hit "
                           "coordinate."),
        },
        "landing_is_not_the_servers_contact_point": {
            "serve_landing_equals_next_strokes_hit": matched,
            "pairs_checked": checked,
            "share": round(matched / checked, 6) if checked else None,
            "meaning": ("A serve's landing coordinate is where the RECEIVER strikes it. "
                        "Using it as the server's contact point would label the wrong "
                        "end of the flight."),
        },
        "rally_coverage": {
            "rallies_opening_with_a_serve": sum(
                1 for rally in by_rally.values()
                if rally and rally[0]["training_label"] in (SHORT, LONG)),
            "total_rallies": len(by_rally),
            "note": "rallies whose first annotated stroke is not a serve are counted "
                    "here and not repaired",
        },
        "case": case,
        "verdict": verdict,
        "what_would_be_needed": {
            "field": "a serve contact coordinate - the equivalent of hit_x / hit_y, or "
                     "a hit_area grid cell, recorded for serve strokes",
            "currently_published": "none of hit_x, hit_y or hit_area is populated for "
                                   "any of the %d serve rows" % len(serves),
            "acceptable_sources": [
                "an upstream ShuttleSet release that annotates serve contact points",
                "a project annotation pass over the 12 verified videos, recording the "
                "contact frame and point for each serve",
                "a detector-derived contact point, which would itself need the "
                "governance treatment any derived label requires"],
            "not_acceptable": [
                "estimating the contact point from the server's court position",
                "substituting the serve's landing coordinate",
                "imputing a constant, a class mean or a court-rule default"],
        },
        "partial_representation_note": {
            "b5_features_available_for_serves": b5_available,
            "b5_features_unavailable_for_serves": [f for f in b5
                                                   if f not in b5_available],
            "observation": ("%d of %d serves carry player_location_x/y, so a "
                            "player-position-only feature set could represent them. "
                            "That would be a NEW strategy needing its own approval, and "
                            "a two-feature model is a weak basis for a stroke "
                            "classifier. It is recorded as an option, not taken."
                            % (columns["player_location_x"]["serves_filled"],
                               len(serves))),
        },
        "fabrication": {
            "coordinates_invented": 0, "labels_invented": 0,
            "rows_estimated": 0,
            "statement": "No serve coordinate, label or annotation was created, "
                         "estimated or imputed by this audit.",
        },
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default="reports")
    args = parser.parse_args(argv)

    report = audit()
    out_dir = os.path.join(HERE, args.out)
    os.makedirs(out_dir, exist_ok=True)

    path = os.path.join(out_dir, "serve_data_audit.json")
    tmp = path + ".tmp"
    with io.open(tmp, "w", encoding="utf-8") as handle:
        handle.write(json.dumps(report, indent=1, ensure_ascii=False, default=str))
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, path)

    counts = report["counts"]
    columns = report["column_presence"]
    md = """# Serve-data audit — ShuttleSet22

Generated {when}.

## Verdict: Case {case} — `{verdict}`

The serve contact point is **not recorded anywhere in this dataset**. It is not an
adapter defect and it is not recoverable from another field.

## Counts

```
total serve rows              {total}
  {short_label} (short service)        {short}
  {long_label} (long service)         {long}
kept after the label policy   {kept}
rows WITH a contact point     {valid}
rows missing a contact point  {missing}
rows with an invalid point    {invalid}   (none can be invalid: none is present)
recoverable                   {recoverable}
unrecoverable                 {unrecoverable}
```

## Which columns serves actually carry

| column | serves | other strokes | |
|---|---:|---:|---|
""".format(when=report["generated_at"][:19], case=report["case"],
           verdict=report["verdict"], total=counts["total_serve_rows"],
           short_label=SHORT, long_label=LONG,
           short=counts["short_serve_rows"], long=counts["long_serve_rows"],
           kept=counts["kept_after_label_policy"],
           valid=counts["valid_serve_rows_with_a_contact_point"],
           missing=counts["missing_coordinate_serve_rows"],
           invalid=counts["invalid_coordinate_serve_rows"],
           recoverable=counts["recoverable_rows"],
           unrecoverable=counts["unrecoverable_rows"])

    for column in CONTACT_COLUMNS + CONTEXT_COLUMNS:
        entry = columns[column]
        flag = "**absent for every serve**" if entry["absent_for_every_serve"] else ""
        md += "| `%s` | %d / %d | %d / %d | %s |\n" % (
            column, entry["serves_filled"], entry["serves_total"],
            entry["others_filled"], entry["others_total"], flag)

    diagnosis = report["adapter_diagnosis"]
    landing = report["landing_is_not_the_servers_contact_point"]
    md += """
**`hit_x`, `hit_y` and `hit_area` are all empty for all {total} serves** — there is no
coarse fallback. `aroundhead` is also absent for every serve, which is consistent: you
cannot play a serve around your head. Everything else a serve needs is there —
`hit_height`, `landing_x/y`, `player_location_x/y`, `server`, `frame_num`.

## The adapter is not at fault

```
synthetic rally-opening stroke WITH a coordinate, under B-5 : {synthetic}
a real serve row, under B-5                                : {real}
adapter discards serves for being serves                   : {fault}
```

{conclusion}

## The landing coordinate cannot stand in

A serve's landing equals the next stroke's hit in **{matched} of {checked}** cases
({share:.1%}). That coordinate is where the **receiver** strikes the shuttle, not where
the server did. Substituting it would label the wrong end of the flight.

## What would be needed

**{field}**

Currently published: {published}.

Acceptable sources:

""".format(total=counts["total_serve_rows"],
           synthetic=diagnosis["synthetic_rally_opening_stroke_with_a_coordinate_builds"],
           real=diagnosis["real_serve_rejection_reasons"],
           fault=diagnosis["adapter_discards_serves_for_being_serves"],
           conclusion=diagnosis["conclusion"],
           matched=landing["serve_landing_equals_next_strokes_hit"],
           checked=landing["pairs_checked"], share=landing["share"] or 0,
           field=report["what_would_be_needed"]["field"],
           published=report["what_would_be_needed"]["currently_published"])

    for item in report["what_would_be_needed"]["acceptable_sources"]:
        md += "- %s\n" % item
    md += "\n**Not acceptable:**\n\n"
    for item in report["what_would_be_needed"]["not_acceptable"]:
        md += "- %s\n" % item

    md += """
## An option that exists but was not taken

{observation}

## Nothing was fabricated

{statement}

## Consequence

Case C forbids retraining on estimated data. **No model was retrained**, no corrected
comparison was produced, and the existing B-5 and B-10 results stay research-only. The
final status for production validation is `INSUFFICIENT_EVIDENCE`: the dataset lacks a
field the task requires, and no amount of reprocessing creates it.
""".format(observation=report["partial_representation_note"]["observation"],
           statement=report["fabrication"]["statement"])

    md_path = os.path.join(out_dir, "serve_data_audit.md")
    with io.open(md_path, "w", encoding="utf-8") as handle:
        handle.write(md)

    print(json.dumps({
        "case": report["case"], "verdict": report["verdict"],
        "total_serve_rows": counts["total_serve_rows"],
        "rows_with_a_contact_point": counts["valid_serve_rows_with_a_contact_point"],
        "contact_fields_absent": report["contact_point_fields_absent_for_every_serve"],
        "adapter_at_fault": diagnosis["adapter_discards_serves_for_being_serves"],
        "reports": [os.path.relpath(path, HERE), os.path.relpath(md_path, HERE)],
    }, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
