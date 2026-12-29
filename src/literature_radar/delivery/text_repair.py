"""Pure, conservative repair of program-owned display fields in historical cards."""
from __future__ import annotations

import html
import re

from literature_radar.delivery.scientific import normalize
from literature_radar.delivery.cards import START, END, frontmatter

_FIELDS = re.compile(r"^(- (?:Journal|研究问题|当前阶段|可迁移方法|迁移价值)：|# )(.+)$", re.M)
_SECTION = re.compile(r"(^## (摘要|为什么推荐|研究问题|方法学|相关性证据)\n\n)(.+?)(?=\n\n## |\n*\Z)", re.M | re.S)


def repair_card(text: str) -> str:
    meta = frontmatter(text)
    if (meta.get("type") != "literature-review-card" or not meta.get("paper_id")
            or not meta.get("paper_key", "").startswith(meta.get("topic_id", "") + "|")
            or text.count(START) != 1 or text.count(END) != 1 or text.index(START) >= text.index(END)):
        raise ValueError("ambiguous managed card")
    prefix, rest = text.split(START)
    body, tail = rest.split(END)
    if (not body.startswith("\n# ") or body.count("\n## 摘要\n") != 1
            or not any(h in body for h in ("\n## 为什么推荐\n", "\n## 为什么推给我\n"))
            or any(h in body for h in ("## 我的笔记", "## 我的评价", "<!--", "```"))):
        raise ValueError("unrecognized card layout")
    issues = set()

    def repair(value, multiline=False):
        rendered = normalize(value, issues=issues)
        if not multiline:
            rendered = " ".join(rendered.split())
        # Do not rewrite already readable punctuation or ordinary bracketed values.
        if rendered != value and html.unescape(rendered) == html.unescape(value) and not re.search(
                r"&lt;/?(?:sub|sup)&gt;|<(?!/?(?:sub|sup)>)|!?(?:\[\[|\[[^]]*\]\()", value):
            return value
        return rendered

    def field(match):
        value = match[2]
        if value.startswith(("{", "[")):
            return match[0]
        return match[1] + repair(value)

    def section(match):
        value = match[3]
        if value.startswith(("{", "[")):
            return match[0]
        return match[1] + repair(value, multiline=True)

    cleaned = _SECTION.sub(section, _FIELDS.sub(field, body))
    if issues:
        raise ValueError("review source evidence: " + ", ".join(sorted(issues)))
    return prefix + START + cleaned + END + tail
