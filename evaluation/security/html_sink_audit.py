"""
Static audit of every place a dashboard writes HTML.

It finds each call that renders HTML (`unsafe_allow_html=True`, `st.html`,
`components.html`), pulls out every expression interpolated into the markup, and decides
whether that expression is safe by construction:

    SAFE     wrapped by the output encoder (`SAFE.text/attr/css/url/fragment`, `html.escape`)
    BUILDER  the return value of a builder that encodes its own arguments
    LITERAL  a constant, a number format, or a choice between constants
    REVIEWED listed in REVIEWED below with the reason it is safe
    OPEN     none of the above

`OPEN` in a file this round may edit fails the test. `OPEN` in a file that carries the
owner's uncommitted changes is reported in OWNER_PATCH_REQUIRED and listed in OWNER_HELD.

This is a guard against regressions, not a proof: it reads source, it does not run a
browser. The behavioural tests are in tests/test_output_safety.py.
"""
from __future__ import annotations

import ast
import pathlib
from typing import Any, Dict, List

ROOT = pathlib.Path(__file__).resolve().parents[2]
SCAN_ROOTS = ("streamlit_app", "identity_gt_app", "courtside_viz", "four_player_annotation",
              "external_validation", "manual_annotation")

ENCODERS = ("SAFE.text(", "SAFE.attr(", "SAFE.css(", "SAFE.url(", "SAFE.fragment(",
            "html.escape(", "_html.escape(", "_escape(")
# Builders whose own source encodes every argument (each is covered by a behavioural test).
BUILDERS = ("MC.html(", "QB.html(", "PC.html(", "PC.select_card(", "SB.badge(", "SB.dot(",
            "IN.card(", "card(", "html(", "stat_row(", "_bar(")

# file -> {expression source: why it is safe}. Reviewed by reading the code path.
REVIEWED: Dict[str, Dict[str, str]] = {}
# Sinks in files that hold the owner's uncommitted changes: not edited this round.
OWNER_HELD: Dict[str, Dict[str, str]] = {}


def _load_tables() -> None:
    import json
    path = pathlib.Path(__file__).with_name("html_sink_review.json")
    data = json.loads(path.read_text(encoding="utf-8"))
    REVIEWED.update(data["reviewed"])
    OWNER_HELD.update(data["owner_held"])


def _is_literal(node: ast.AST) -> bool:
    if isinstance(node, ast.Constant):
        return True
    if isinstance(node, ast.IfExp):
        return _is_literal(node.body) and _is_literal(node.orelse)
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) \
            and node.func.id in ("len", "int", "float", "round", "bool"):
        return True
    if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Mult, ast.Sub,
                                                            ast.Div)):
        return _is_literal(node.left) and _is_literal(node.right)
    return False


def _parts(node: ast.AST) -> List[ast.AST]:
    """The dynamic leaves of an HTML-building expression."""
    if isinstance(node, ast.Constant):
        return []
    if isinstance(node, ast.JoinedStr):
        out = []
        for value in node.values:
            if isinstance(value, ast.FormattedValue):
                if value.format_spec is not None and _numeric_spec(value.format_spec):
                    continue
                out.extend(_parts(value.value))
        return out
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        return _parts(node.left) + _parts(node.right)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mod):
        right = node.right.elts if isinstance(node.right, ast.Tuple) else [node.right]
        out = _parts(node.left)
        for item in right:
            out.extend(_parts(item))
        return out
    if isinstance(node, ast.IfExp):
        return _parts(node.body) + _parts(node.orelse)
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) \
            and node.func.attr == "join" and isinstance(node.func.value, ast.Constant) \
            and node.args and isinstance(node.args[0], (ast.GeneratorExp, ast.ListComp)):
        return _parts(node.args[0].elt)
    return [node]


def _numeric_spec(spec: ast.AST) -> bool:
    text = "".join(v.value for v in getattr(spec, "values", [])
                   if isinstance(v, ast.Constant))
    return bool(text) and text[-1] in "dfeg%"


def classify(node: ast.AST) -> str:
    if _is_literal(node):
        return "LITERAL"
    source = ast.unparse(node)
    if source.startswith(ENCODERS):
        return "SAFE"
    if source.startswith(BUILDERS):
        return "BUILDER"
    return "OPEN"


def scan() -> List[Dict[str, Any]]:
    _load_tables()
    rows: List[Dict[str, Any]] = []
    for root in SCAN_ROOTS:
        base = ROOT / root
        if not base.exists():
            continue
        for path in sorted(base.rglob("*.py")):
            rel = path.relative_to(ROOT).as_posix()
            if "_retired" in rel:
                continue
            source = path.read_text(encoding="utf-8", errors="replace")
            if "unsafe_allow_html" not in source and ".html(" not in source:
                continue
            tree = ast.parse(source)
            assigned = _assignments(tree)
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call) or not node.args:
                    continue
                keywords = {k.arg: k.value for k in node.keywords}
                name = ast.unparse(node.func)
                flagged = "unsafe_allow_html" in keywords and not (
                    isinstance(keywords["unsafe_allow_html"], ast.Constant)
                    and keywords["unsafe_allow_html"].value is False)
                if not flagged and name not in ("st.html", "components.html",
                                                "st.components.v1.html"):
                    continue
                first = node.args[0]
                if isinstance(first, ast.Name) and first.id in assigned:
                    leaves = []
                    for value in assigned[first.id]:
                        leaves.extend(_parts(value))
                else:
                    leaves = _parts(first)
                for leaf in leaves:
                    expression = ast.unparse(leaf)
                    verdict = classify(leaf)
                    reason = ""
                    if verdict == "OPEN":
                        if expression in REVIEWED.get(rel, {}):
                            verdict, reason = "REVIEWED", REVIEWED[rel][expression]
                        elif expression in OWNER_HELD.get(rel, {}):
                            verdict, reason = "OWNER_HELD", OWNER_HELD[rel][expression]
                    rows.append({"file": rel, "line": node.lineno, "expression": expression,
                                 "verdict": verdict, "reason": reason})
                if not leaves:
                    rows.append({"file": rel, "line": node.lineno, "expression": "",
                                 "verdict": "STATIC", "reason": ""})
    return rows


def _assignments(tree: ast.AST) -> Dict[str, List[ast.AST]]:
    """Simple `name = <expr>` and `name += <expr>` values, so a built-up string is followed."""
    found: Dict[str, List[ast.AST]] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and len(node.targets) == 1 \
                and isinstance(node.targets[0], ast.Name):
            found.setdefault(node.targets[0].id, []).append(node.value)
        elif isinstance(node, ast.AugAssign) and isinstance(node.target, ast.Name):
            found.setdefault(node.target.id, []).append(node.value)
    return found


def summary(rows: List[Dict[str, Any]]) -> Dict[str, Dict[str, int]]:
    out: Dict[str, Dict[str, int]] = {}
    for row in rows:
        out.setdefault(row["file"], {}).setdefault(row["verdict"], 0)
        out[row["file"]][row["verdict"]] += 1
    return out


if __name__ == "__main__":
    import json
    import sys
    result = scan()
    per_file = summary(result)
    still_open = [r for r in result if r["verdict"] == "OPEN"]
    print(json.dumps({"files": len(per_file), "sinks": len(result),
                      "open": len(still_open)}, indent=1))
    for row in still_open:
        print("%s:%d  %s" % (row["file"], row["line"], row["expression"][:110]))
    if len(sys.argv) > 1:
        pathlib.Path(sys.argv[1]).write_text(
            json.dumps({"per_file": per_file, "rows": result}, indent=1), encoding="utf-8")
