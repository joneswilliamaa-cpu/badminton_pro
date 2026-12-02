"""
Output encoding for everything the dashboards render as HTML.

WHY THIS EXISTS
    The dashboards build HTML strings and hand them to `st.markdown(unsafe_allow_html=True)`.
    Streamlit does not sanitise that path. Any value that did not come from this repository's
    own source code (a display name someone typed, an uploaded file's name, a stored analysis
    field, a model's sentence) must be encoded for the exact place it lands in.

ONE FUNCTION PER CONTEXT
    text(v)   element content:            <div>{text(v)}</div>
    attr(v)   a quoted attribute value:   <span title='{attr(v)}'>
    css(v)    a class-name token:         <div class='bd-badge {css(v)}'>
    url(v)    an href/src value:          <a href='{url(v)}'>   ("" when the scheme is refused)
    md(v)     plain Markdown (no unsafe_allow_html): stops a value creating links or images

    Encoding is applied where a value is written out, never where it is stored: a stored
    value stays what the person typed, and a value already in storage is not trusted either.

WHAT IS NOT ENCODED
    Markup written in this repository's source (card skeletons, the stylesheet) is trusted
    and stays as it is. Builders that take a ready-made HTML fragment name the parameter
    `*_html`; everything else is text.
"""
from __future__ import annotations

import html as _html
import re
from typing import Any, Iterable

ALLOWED_URL_SCHEMES = ("http", "https")

_CSS_TOKEN = re.compile(r"[^A-Za-z0-9_\- ]")
_SCHEME = re.compile(r"^\s*([A-Za-z][A-Za-z0-9+.\-]*)\s*:")
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_MD_SPECIAL = re.compile(r"([\\`*_{}\[\]()#+!|<>~])")


def text(value: Any) -> str:
    """
    Element content. None renders as an empty string.

    Quotes are left alone: between tags they are inert, and encoding them would change
    every apostrophe the pages show. Use `attr` inside an attribute.
    """
    if value is None:
        return ""
    return _html.escape(_CONTROL.sub("", str(value)), quote=False)


def attr(value: Any) -> str:
    """A value inside a quoted attribute (single or double quotes)."""
    if value is None:
        return ""
    return _html.escape(_CONTROL.sub("", str(value)), quote=True).replace("`", "&#96;")


def css(value: Any) -> str:
    """A class-name token: anything outside [A-Za-z0-9_- ] is dropped."""
    if value is None:
        return ""
    return _CSS_TOKEN.sub("", str(value))


def url(value: Any, schemes: Iterable[str] = ALLOWED_URL_SCHEMES) -> str:
    """
    An href or src value. Returns "" unless the URL is relative or uses an allowed scheme;
    `javascript:`, `data:`, `vbscript:` and anything else are refused.
    """
    if value is None:
        return ""
    raw = _CONTROL.sub("", str(value)).strip()
    # Browsers ignore tabs and newlines inside a scheme, so strip them before judging.
    probe = re.sub(r"[\t\r\n ]", "", raw)
    match = _SCHEME.match(probe)
    if match:
        if match.group(1).lower() not in {s.lower() for s in schemes}:
            return ""
    elif probe.startswith("//"):
        return ""
    return attr(raw)


def md(value: Any) -> str:
    """A value placed in ordinary Markdown: it cannot open a link, image, emphasis or tag."""
    if value is None:
        return ""
    return _MD_SPECIAL.sub(r"\\\1", _CONTROL.sub("", str(value)))


# ---------------------------------------------------------------- mixed fragments
# A few older builders (the evidence tables, the banner) take cells that are sometimes a
# badge this repository built and sometimes a stored value. `fragment` lets the first
# through and neutralises the second: it re-emits only the tags and attributes listed
# here and writes everything else out as text.
_FRAGMENT_TAGS = {"b", "i", "em", "strong", "code", "br", "span", "div", "small", "sub",
                  "sup", "ul", "ol", "li", "p"}
_VOID_TAGS = {"br"}
_SAFE_STYLE = re.compile(r"^[A-Za-z\-]+\s*:\s*[#A-Za-z0-9 .,%()\-]+$")
_STYLE_REFUSED = ("url", "expression", "import", "behavior", "javascript")


def _safe_style(value: str) -> str:
    kept = []
    for declaration in str(value or "").split(";"):
        declaration = declaration.strip()
        if not declaration:
            continue
        lowered = declaration.lower()
        if any(word in lowered for word in _STYLE_REFUSED):
            continue
        if _SAFE_STYLE.match(declaration):
            kept.append(declaration)
    return ";".join(kept)


def fragment(value: Any) -> str:
    """
    A fragment that may contain this repository's own small markup (bold, a status badge).

    Allowed tags are re-emitted with only `class`, `style` (simple declarations) and
    `title`. Every other tag, attribute, comment or declaration is written out as text or
    dropped, so `<script>`, `<img onerror>`, `<svg onload>`, `<a href=javascript:>` and
    `<iframe>` cannot survive.
    """
    if value is None:
        return ""
    from html.parser import HTMLParser

    out = []

    class _Filter(HTMLParser):
        def __init__(self):
            super().__init__(convert_charrefs=True)

        def _emit(self, tag, attrs, closing=""):
            kept = []
            for name, raw in attrs:
                name = (name or "").lower()
                if name == "class":
                    kept.append(f" class='{css(raw)}'")
                elif name == "style":
                    style = _safe_style(raw)
                    if style:
                        kept.append(f" style='{attr(style)}'")
                elif name == "title":
                    kept.append(f" title='{attr(raw)}'")
            out.append(f"<{tag}{''.join(kept)}{closing}>")

        def handle_starttag(self, tag, attrs):
            if tag in _FRAGMENT_TAGS:
                self._emit(tag, attrs)
            else:
                out.append(text(self.get_starttag_text() or f"<{tag}>"))

        def handle_startendtag(self, tag, attrs):
            if tag in _FRAGMENT_TAGS:
                self._emit(tag, attrs)
            else:
                out.append(text(self.get_starttag_text() or f"<{tag}/>"))

        def handle_endtag(self, tag):
            if tag in _FRAGMENT_TAGS and tag not in _VOID_TAGS:
                out.append(f"</{tag}>")
            elif tag not in _FRAGMENT_TAGS:
                out.append(text(f"</{tag}>"))

        def handle_data(self, data):
            out.append(text(data))

        def handle_comment(self, data):
            pass

        def handle_decl(self, decl):
            pass

        def handle_pi(self, data):
            pass

        def unknown_decl(self, data):
            pass

    parser = _Filter()
    parser.feed(_CONTROL.sub("", str(value)))
    parser.close()
    return "".join(out)
