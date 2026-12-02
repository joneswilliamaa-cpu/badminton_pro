"""Audit a built image for restricted media. Fails closed.

    docker save badminton-ai-coach:<tag> -o image.tar
    python scripts/audit_docker_image.py --image-tar image.tar [--report ci/image_audit.json]

    # no Docker on this machine: audit the app layer the Dockerfile would produce
    python scripts/audit_docker_image.py --simulate-from-context --report outputs/packaging/simulated_image_audit.json

The image's layers are applied in order (whiteouts honoured) and the final filesystem is
checked: no video anywhere, no restricted SHA-256 anywhere, no unapproved checkpoint, nothing
but manifest-listed files under /app, and the packaging manifest present. Exit 0 = clean.

--simulate-from-context builds a docker-save-format archive with ONE layer holding exactly the
files of packaging/PACKAGING_MANIFEST.json under /app, plus an image configuration derived from
the Dockerfile's final stage (USER, EXPOSE, ENV, HEALTHCHECK), and audits that. It proves the
application layer and the declared configuration, not the base image or the Python environment
layers; its report says "simulated": true and must never be presented as a built-image audit.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import sys
import tarfile
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.asset_governance import common as C          # noqa: E402
from src.asset_governance import image_audit as A     # noqa: E402

RESTRICTED = os.path.join(ROOT, "config", "restricted_asset_hashes.json")
ALLOWLIST = os.path.join(ROOT, "config", "docker_packaging_allowlist.json")
MANIFEST = os.path.join(ROOT, "packaging", "PACKAGING_MANIFEST.json")


def dockerfile_config(path: str) -> dict:
    """The final stage's USER / EXPOSE / ENV / HEALTHCHECK as an image-config JSON."""
    lines, cur = [], ""
    for raw in open(path, encoding="utf-8").read().splitlines():
        if raw.strip().startswith("#") and not cur:
            continue
        cur += raw.rstrip("\\").strip() + " " if raw.rstrip().endswith("\\") else raw.strip()
        if not raw.rstrip().endswith("\\"):
            if cur.strip():
                lines.append(cur.strip())
            cur = ""
    stages = [i for i, l in enumerate(lines) if l.upper().startswith("FROM ")]
    final = lines[stages[-1]:] if stages else lines
    cfg = {"User": "", "ExposedPorts": {}, "Env": [], "Healthcheck": None}
    import shlex
    for l in final:
        word, _, rest = l.partition(" ")
        word = word.upper()
        if word == "USER":
            cfg["User"] = rest.strip()
        elif word == "EXPOSE":
            for port in rest.split():
                cfg["ExposedPorts"][port if "/" in port else port + "/tcp"] = {}
        elif word == "ENV":
            for tok in shlex.split(rest, posix=True):
                if "=" in tok:
                    cfg["Env"].append(tok)
        elif word == "HEALTHCHECK":
            if rest.strip().upper() == "NONE":
                cfg["Healthcheck"] = {"Test": ["NONE"]}
            elif " CMD " in " " + rest + " ":
                cfg["Healthcheck"] = {"Test": ["CMD", rest.split("CMD", 1)[1].strip()]}
    return {"config": cfg, "derived_from": "Dockerfile final stage (simulated)"}


def write_image_tar(out_path: str, layers, config: dict = None):
    """layers: list of {member path: bytes or None (whiteout marker handled by name)};
    config: the image configuration JSON (written as config.json when given)."""
    with tarfile.open(out_path, "w") as outer:
        names = []
        for i, files in enumerate(layers):
            buf = io.BytesIO()
            with tarfile.open(fileobj=buf, mode="w") as layer:
                for name, data in files.items():
                    info = tarfile.TarInfo(name)
                    info.size = len(data)
                    info.mode = 0o644
                    layer.addfile(info, io.BytesIO(data))
            raw = buf.getvalue()
            lname = "%s/layer.tar" % hashlib.sha256(raw).hexdigest()
            info = tarfile.TarInfo(lname)
            info.size = len(raw)
            outer.addfile(info, io.BytesIO(raw))
            names.append(lname)
        if config is not None:
            raw = json.dumps(config).encode()
            info = tarfile.TarInfo("config.json")
            info.size = len(raw)
            outer.addfile(info, io.BytesIO(raw))
        man = json.dumps([{"Config": "config.json" if config is not None else None,
                           "RepoTags": ["simulated:latest"], "Layers": names}]).encode()
        info = tarfile.TarInfo("manifest.json")
        info.size = len(man)
        outer.addfile(info, io.BytesIO(man))


def simulate(context: str, out_path: str) -> dict:
    man = C.load_json(MANIFEST)
    if not man:
        raise SystemExit("packaging manifest missing: run scripts/validate_docker_context.py --write-manifest")
    files = {}
    for f in man["files"]:
        with open(os.path.join(context, f["path"]), "rb") as fh:
            files["app/" + f["path"]] = fh.read()
    with open(MANIFEST, "rb") as fh:
        files["app/packaging/PACKAGING_MANIFEST.json"] = fh.read()
    write_image_tar(out_path, [files], config=dockerfile_config(os.path.join(context, "Dockerfile")))
    return {"files": len(files)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--image-tar")
    ap.add_argument("--simulate-from-context", action="store_true")
    ap.add_argument("--restricted", default=RESTRICTED)
    ap.add_argument("--allowlist", default=ALLOWLIST)
    ap.add_argument("--report")
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    simulated = False
    if a.simulate_from_context:
        tmp = tempfile.mkdtemp(prefix="sim_image_")
        image = os.path.join(tmp, "simulated_image.tar")
        info = simulate(ROOT, image)
        simulated = True
        print("SIMULATED app layer: %d files (not a built image)" % info["files"])
    elif a.image_tar:
        image = a.image_tar
    else:
        ap.error("--image-tar or --simulate-from-context is required")
    res = A.audit(image, a.restricted, a.allowlist, require_config=True)
    res["simulated"] = simulated
    res["image"] = "simulated app layer" if simulated else os.path.basename(image)
    print(json.dumps(res.get("required_counts", {})))
    print("config:", json.dumps(res.get("config", {})))
    for e in res["errors"][:50]:
        print("  ERROR", e)
    print("image audit:", "CLEAN" if res["ok"] else "REJECTED", "(SIMULATED)" if simulated else "")
    if a.report:
        C.write_json(a.report, res)
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
