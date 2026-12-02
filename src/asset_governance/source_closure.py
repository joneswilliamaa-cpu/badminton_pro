"""
The runtime source closure: every repository Python file the image's entry points can import.
Standard library only (ast), so the Docker build's verify stage can run it.

    closure(root, entries) -> {"files": sorted relative paths, "third_party": {top: [importers]},
                               "missing": [entry or path-loaded file that does not exist]}

What counts as an import: every `import` / `from ... import` statement anywhere in a module
(including lazy imports inside functions) and `importlib.import_module("literal")`. Importing
`a.b.c` also imports the packages `a` and `a.b`. A module loaded BY FILE PATH (spec_from_file_location,
runpy, a subprocess) is invisible to this analysis, so the allowlist names such files explicitly
as entries, each with the reason; `dynamic_load_sites()` lists every such call in the closure so
a new one cannot slip in unreviewed.
"""
from __future__ import annotations

import ast
import os
import re
from typing import Dict, Iterable, List, Set

SKIP_DIRS = {".git", "__pycache__", "outputs", "dataset", "dataset_clean", "data", "badminton_dataset",
             "rfdetr_data", "runs", "validation_external", "models", "artifacts", "node_modules"}
DYNAMIC = re.compile(r"importlib\.import_module\((?!\s*['\"])|__import__\(\s*[a-z_]|runpy\.|"
                     r"spec_from_file_location\(|subprocess\.(Popen|run|call|check_output)\(")


def module_map(root: str) -> Dict[str, str]:
    mods = {}
    for dp, dn, fn in os.walk(root):
        dn[:] = [d for d in dn if d not in SKIP_DIRS and not d.startswith(".")]
        for f in fn:
            if f.endswith(".py"):
                rel = os.path.relpath(os.path.join(dp, f), root).replace(os.sep, "/")
                name = rel[:-3].replace("/", ".")
                if name.endswith(".__init__"):
                    name = name[:-9]
                mods[name] = rel
    return mods


def _imports(path: str, modname: str, is_pkg: bool) -> List[str]:
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            tree = ast.parse(fh.read())
    except SyntaxError:
        return []
    pkg = modname if is_pkg else modname.rpartition(".")[0]
    names: List[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names += [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if node.level:
                parts = pkg.split(".") if pkg else []
                if node.level > 1:
                    parts = parts[:len(parts) - (node.level - 1)]
                base = ".".join([x for x in parts + ([base] if base else []) if x])
            names.append(base)
            names += [base + "." + a.name for a in node.names if a.name != "*"]
        elif isinstance(node, ast.Call) and getattr(node.func, "attr", None) == "import_module" \
                and node.args and isinstance(node.args[0], ast.Constant) \
                and isinstance(node.args[0].value, str):
            names.append(node.args[0].value)
    return [n for n in names if n]


def closure(root: str, entries: Iterable[str]) -> dict:
    root = os.path.abspath(root)
    mods = module_map(root)
    by_rel = {v: k for k, v in mods.items()}

    def resolve(name: str):
        parts = name.split(".")
        for k in range(len(parts), 0, -1):
            n = ".".join(parts[:k])
            if n in mods:
                return n
        return None

    seen: Set[str] = set()
    third: Dict[str, Set[str]] = {}
    missing = []
    stack = []
    for e in entries:
        if e in by_rel:
            stack.append(by_rel[e])
        else:
            missing.append(e)
    while stack:
        m = stack.pop()
        if m in seen:
            continue
        seen.add(m)
        parts = m.split(".")
        for k in range(1, len(parts)):
            if ".".join(parts[:k]) in mods:
                stack.append(".".join(parts[:k]))
        rel = mods[m]
        for n in _imports(os.path.join(root, rel), m, rel.endswith("__init__.py")):
            r = resolve(n)
            if r:
                stack.append(r)
            else:
                third.setdefault(n.split(".")[0], set()).add(rel)
    return {"files": sorted(mods[m] for m in seen),
            "third_party": {k: sorted(v) for k, v in sorted(third.items())}, "missing": missing}


def dynamic_load_sites(root: str, files: Iterable[str]) -> List[str]:
    """`path:line` of every file-path import, subprocess or computed import in these files."""
    out = []
    for rel in files:
        try:
            with open(os.path.join(root, rel), encoding="utf-8", errors="replace") as fh:
                lines = fh.read().splitlines()
        except OSError:
            continue
        for i, line in enumerate(lines, 1):
            s = line.strip()
            if s.startswith("#"):
                continue
            if DYNAMIC.search(s):
                out.append("%s:%d" % (rel, i))
    return out
