"""Presentation only. Never feed these strings into evidence, identity or ranking."""
from __future__ import annotations

import html
import logging
import re
from html.entities import html5

_LOG = logging.getLogger(__name__)
_ENTITY = re.compile(r"&(#(?:[0-9]{1,8}|[xX][0-9a-fA-F]{1,6})|[A-Za-z][A-Za-z0-9]{1,31});")
# Tokenize complete tags, including quoted attributes. No XML parser, DTD or URL resolution.
_TAG = re.compile(
    r"""<(/?)([A-Za-z][\w:.-]*)(?:\s+[\w:.-]+\s*=\s*(?:"[^"]*"|'[^']*'|[^\s<>"']+))*\s*/?>"""
)
_BLOCK = set("p sec abstract div para br li ul ol list list-item".split())
_HEADING = set("title h1 h2 h3 h4 h5 h6".split())
_STYLE = {"i": "*", "italic": "*", "em": "*", "b": "**", "strong": "**", "bold": "**"}
_INLINE = set("span xref ext-link inline-formula named-content styled-content sc u a font underline".split())
_SCRIPT = re.compile(r"<(script|style|iframe)\b[^>]*>.*?</\1\s*>", re.I | re.S)
_CONTROLS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\u200b\u200e\u200f\u202a-\u202e\u2060\u2066-\u2069\ufeff]")
_DIGITS = "0123456789+−-=()"
_SUP = str.maketrans(_DIGITS, "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁻⁼⁽⁾")
_SUB = str.maketrans(_DIGITS, "₀₁₂₃₄₅₆₇₈₉₊₋₋₌₍₎")


def _issue(issues: set[str] | None, kind: str) -> None:
    if issues is not None:
        issues.add(kind)
    else:
        _LOG.warning("Scientific display needs review (%s). Check source evidence.", kind)


def _decode(match: re.Match) -> str:
    key = match[1]
    if key.startswith("#"):
        return html.unescape(match[0]) or match[0]
    return html5.get(key + ";", match[0])


def _safe_text(text: str) -> str:
    # Encode delimiters, not the visible characters. Prevent even nested Wiki links,
    # Markdown images, code blocks and Obsidian comments from becoming active.
    text = html.escape(text, quote=False)
    text = text.translate(str.maketrans({"[": "&#91;", "]": "&#93;", "`": "&#96;"}))
    text = text.replace("%%", "&#37;&#37;")
    return re.sub(r"(?m)^(#{1,6}|[-+*]|\d+[.)]|---+|~~~+)(?=\s|$)",
                  lambda m: f"&#{ord(m[0][0])};" + m[0][1:], text)


def _format(tag: str, body: str, markdown: bool) -> str:
    if tag in _HEADING:
        return "\n\n" + ("**" + body.strip() + "**" if markdown else body.strip()) + "\n\n"
    if tag in _STYLE:
        marker = _STYLE[tag]
        clean = body.strip()
        if not markdown or not clean:
            return clean
        if clean.startswith(marker) and clean.endswith(marker):
            return clean
        return marker + clean + marker
    if markdown:
        return f"<{tag}>{body.strip()}</{tag}>"
    if all(c in _DIGITS for c in body.strip()):
        return body.strip().translate(_SUP if tag == "sup" else _SUB)
    return ("^(" if tag == "sup" else "_(") + body.strip() + ")"


def _render(text: str, markdown: bool, issues: set[str] | None) -> str:
    if re.search(r"</?(?:jats:)?(?:italic|bold|sub|sup|xref|span|inline-formula)\b[^<>]*$", text, re.I):
        _issue(issues, "tag-fragment")
    text = _SCRIPT.sub(" ", text)
    if not markdown and re.search(r"<(?:mml:)?math\b", text, re.I):
        _issue(issues, "unknown-or-mathml")
        text = re.sub(r"<(?:mml:)?math\b[^>]*>.*?</(?:mml:)?math>", "〔公式见原文〕",
                      text, flags=re.I | re.S)
    text = re.sub(r"<!--.*?-->|<!DOCTYPE[^>]*>|<!ENTITY[^>]*>", " ", text, flags=re.I | re.S)
    stack: list[tuple[str, list[str]]] = []
    parts: list[str] = []
    pos = 0
    for match in _TAG.finditer(text):
        parts.append(text[pos:match.start()])
        pos = match.end()
        tag = match[2].casefold().removeprefix("jats:")
        if tag in _BLOCK:
            parts.append("\n\n")
        elif tag in _INLINE or tag in {"img", "script", "style", "iframe"}:
            continue
        elif tag in _STYLE or tag in _HEADING or tag in ("sup", "sub"):
            if match[1]:
                if stack and stack[-1][0] == tag:
                    body = "".join(parts)
                    _, parts = stack.pop()
                    parts.append(_format(tag, body, markdown))
                else:
                    _issue(issues, "unbalanced")
            elif not match[0].endswith("/>") and len(stack) < 32:
                stack.append((tag, parts))
                parts = []
        else:
            # Keep unknown syntax inert and recoverable, including MathML operators.
            _issue(issues, "unknown-or-mathml")
            parts.append(match[0] if markdown or (len(tag) == 1 and not match[1]) else " ")
    parts.append(text[pos:])
    while stack:
        _issue(issues, "unbalanced")
        _, parent = stack.pop()
        parent.extend(parts)
        parts = parent
    text = "".join(parts)
    text = re.sub(r"\*{4,}([^*\n]+)\*{4,}", r"**\1**", text)
    if not markdown:
        text = re.sub(r"!?\[([^\]\n]+)\]\([^()\n]*\)", r"\1", text)
        text = text.replace("![[", "").replace("[[", "").replace("]]", "")
        text = re.sub(r"(?<!\w)(_+)([^_\n]+)\1(?!\w)", r"\2", text)
        text = re.sub(r"(?<!\w)(\*{1,3})([^*\s](?:[^*\n]*[^*\s])?)\1(?!\w)", r"\2", text).replace("`", "")
    paragraphs = []
    for chunk in re.split(r"\n\s*\n", text):
        line = " ".join(chunk.split())
        line = re.sub(r" +([,.;:!?，。；：！？、)）])", r"\1", line)
        line = re.sub(r"([(（]) +", r"\1", line)
        if line:
            paragraphs.append(line)
    if not markdown:
        return " ".join(paragraphs)
    escaped = _safe_text("\n\n".join(paragraphs))
    return re.sub(r"&lt;(/?)(sub|sup)&gt;", r"<\1\2>", escaped)


def _once(value, markdown: bool, issues: set[str]) -> str:
    """Bound decoding and refuse to guess at broken encodings or deep nesting."""
    text = str(value if value is not None else "")
    text = _CONTROLS.sub("", text.replace("\r\n", "\n").replace("\r", "\n"))
    for _ in range(4):
        decoded = _ENTITY.sub(_decode, text)
        if decoded == text:
            break
        text = decoded
    else:
        if _ENTITY.sub(_decode, text) != text:
            _issue(issues, "entity-depth")
            # Break only excessive entity chains, preserving the undecoded spelling.
            text = _ENTITY.sub(lambda m: "＆" + m[0][1:], text)
    if re.search(r"�|Ã[\x80-\xbf]|â€", text):
        _issue(issues, "encoding")
    return _render(_CONTROLS.sub("", text), markdown, issues)


def normalize(value, *, markdown: bool = True, issues: set[str] | None = None) -> str:
    """Return stable Markdown or plain display text. No recursive decoding."""
    flags: set[str] = set()
    current = str(value if value is not None else "")
    for _ in range(4):
        result = _once(current, markdown, flags)
        if result == current:
            break
        current = result
    else:
        flags.add("unstable-markup")
        # Refuse deeply nested active markup. Original evidence remains in the source.
        current = current.translate(str.maketrans("<>&*_`[]", "＜＞＆＊＿｀［］"))
    for flag in sorted(flags):
        _issue(issues, flag)
    return current


def inline(value) -> str:
    return " ".join(normalize(value).split())


def plain(value) -> str:
    return normalize(value, markdown=False)
