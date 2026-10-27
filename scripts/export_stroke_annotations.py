"""
Export manual stroke annotations, and build the annotated production manifest.

    python scripts/export_stroke_annotations.py

Two outputs:
    data/production/annotations/stroke_annotations.jsonl          (already append-only)
    data/production/manifest/annotated_production_manifest.jsonl  (rebuilt from scratch)

The manifest is rebuilt rather than appended, because it is a derived view. The annotation
log it derives from is the append-only record and is never rewritten.

Four conditions are re-checked here rather than trusted from the annotation record: rights
verified, window valid, review_status APPROVED, label one of the nine. A record that lost its
rights basis after being annotated is refused at export, which is the point of re-checking.
"""
from __future__ import annotations

import argparse
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import manual_stroke_annotation_service as M  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--annotations", default=None)
    ap.add_argument("--candidates", default=None)
    ap.add_argument("--out", default=None)
    ap.add_argument("--dry-run", action="store_true",
                    help="report what would be exported without writing the manifest")
    args = ap.parse_args()

    result = M.export_production(annotation_path=args.annotations,
                                 candidate_path=args.candidates,
                                 out_path=args.out, write=not args.dry_run)

    annotations = M.annotations(args.annotations)
    print("=" * 72)
    print("STROKE ANNOTATION EXPORT")
    print("=" * 72)
    print("annotation log        :", os.path.relpath(
        args.annotations or M.ANNOTATION_PATH, ROOT))
    print("annotations on disk   :", len(annotations))
    print("exported to manifest  :", result["exported"])
    print("manifest written      :", result["written"])
    if not result["written"]:
        print("  reason              :", result["not_written_reason"])
    print("manifest path         :", os.path.relpath(result["out_path"], ROOT))
    if result["per_class"]:
        print("\nper class:")
        for label, n in sorted(result["per_class"].items(), key=lambda kv: -kv[1]):
            print("   %-14s %-14s %6d" % (label, M.display_name(label), n))
    if result["refusals"]:
        print("\nrefused at export:")
        for reason, n in sorted(result["refusals"].items(), key=lambda kv: -kv[1]):
            print("   %-52s %6d" % (reason, n))
    print("\nreview states never exported:", ", ".join(result["review_states_excluded"]))
    return result


if __name__ == "__main__":
    main()
