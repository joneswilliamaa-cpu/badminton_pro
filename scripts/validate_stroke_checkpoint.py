"""
Validate a stroke checkpoint against the production 9-class taxonomy.

This is a GATE, not a report. It exits non-zero when the checkpoint cannot serve the
production contract, and it is deliberately blunt about why: the failure mode it exists to
prevent is an incompatible checkpoint becoming production because nothing refused it.

Checks:
    1. checkpoint class count == 9
    2. checkpoint class names == the production taxonomy, exactly and in no other order
    3. no off-taxonomy class present (block, net_kill, press, push, bare serve)
    4. runtime class names == checkpoint class names
    5. runtime class count == 9
    6. checkpoint SHA256 matches the manifest, when a manifest is given

Usage:
    python scripts/validate_stroke_checkpoint.py [--checkpoint PATH] [--manifest PATH]
Exit:
    0 = the checkpoint may serve production
    1 = it may not
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

TAXONOMY_CONFIG = os.path.join(ROOT, "config", "stroke_taxonomy.production.json")

# Names that must never appear in a production stroke checkpoint. `serve` is on this list
# because an undifferentiated serve cannot stand in for high_serve or low_serve.
FORBIDDEN = ("block", "net_kill", "press", "push", "serve")


def sha256_of(path: str) -> str:
    digest = hashlib.sha256()
    with io.open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def load_taxonomy() -> list:
    with io.open(TAXONOMY_CONFIG, encoding="utf-8") as handle:
        config = json.load(handle)
    return [entry["name"] for entry in config["classes"]]


def checkpoint_classes(path: str):
    import torch
    payload = torch.load(path, map_location="cpu", weights_only=True)
    taxonomy = payload.get("taxonomy") or {}
    classes = [c.get("source_label") for c in (taxonomy.get("classes") or [])]
    return classes, payload.get("n_classes"), payload


def runtime_classes():
    """What the RUNTIME reports, which is the thing a user is actually served."""
    from streamlit_app.services import contact_stroke_service as CSS
    bundle = CSS.load_models()
    return list(bundle.stroke_labels or []), CSS.STROKE_CHECKPOINT


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--checkpoint", default=None,
                        help="checkpoint to validate; defaults to the runtime's")
    parser.add_argument("--manifest", default=None,
                        help="a manifest whose checkpoint_sha256 must match")
    parser.add_argument("--skip-runtime", action="store_true",
                        help="check the file only, not the loaded runtime")
    args = parser.parse_args(argv)

    approved = load_taxonomy()
    failures = []
    checks = []

    from streamlit_app.services import contact_stroke_service as CSS
    path = args.checkpoint or CSS.STROKE_CHECKPOINT
    if not os.path.exists(path):
        print("FAIL: no checkpoint at %s" % path)
        return 1

    classes, declared_count, _payload = checkpoint_classes(path)
    digest = sha256_of(path)

    def check(name, ok, detail):
        checks.append({"check": name, "status": "PASS" if ok else "FAIL",
                       "detail": detail})
        if not ok:
            failures.append(name)

    check("checkpoint_class_count_is_9", declared_count == 9,
          "declared %s, required 9" % declared_count)
    check("checkpoint_class_names_match_taxonomy", classes == approved,
          "checkpoint %s" % (classes,))
    present_forbidden = [c for c in classes if c in FORBIDDEN]
    check("no_off_taxonomy_class_present", not present_forbidden,
          "off-taxonomy classes present: %s" % (present_forbidden or "none"))
    missing = [c for c in approved if c not in classes]
    check("every_production_class_present", not missing,
          "absent from the checkpoint: %s" % (missing or "none"))

    if not args.skip_runtime:
        live, live_path = runtime_classes()
        check("runtime_class_count_is_9", len(live) == 9,
              "runtime reports %d classes" % len(live))
        check("runtime_matches_checkpoint", sorted(live) == sorted(classes),
              "runtime %s" % (live,))
        check("runtime_loads_the_validated_checkpoint",
              os.path.abspath(live_path) == os.path.abspath(path),
              "runtime loads %s" % os.path.relpath(live_path, ROOT))

    if args.manifest:
        if not os.path.exists(args.manifest):
            check("manifest_exists", False, args.manifest)
        else:
            with io.open(args.manifest, encoding="utf-8") as handle:
                manifest = json.load(handle)
            expected = manifest.get("checkpoint_sha256")
            check("checkpoint_sha256_matches_manifest", expected == digest,
                  "manifest %s vs file %s" % (str(expected)[:16], digest[:16]))

    print("=" * 74)
    print("STROKE CHECKPOINT VALIDATION")
    print("=" * 74)
    print("  checkpoint : %s" % os.path.relpath(path, ROOT))
    print("  sha256     : %s" % digest)
    print("  classes    : %d %s" % (len(classes), classes))
    print("  required   : %d %s" % (len(approved), approved))
    print()
    for row in checks:
        print("  %-42s %s   %s" % (row["check"], row["status"], row["detail"][:90]))
    print()
    if failures:
        print("RESULT: FAIL (%d of %d checks failed)" % (len(failures), len(checks)))
        print("This checkpoint MUST NOT serve production. Do not rename or map any class "
              "to satisfy these checks.")
        return 1
    print("RESULT: PASS - this checkpoint satisfies the production taxonomy contract")
    return 0


if __name__ == "__main__":
    sys.exit(main())
