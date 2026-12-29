"""Read-only lookup of a delivered paper. No database or queue is opened."""
from pathlib import Path
from urllib.parse import quote

from literature_radar.delivery.cards import START, END, frontmatter
from literature_radar.delivery.obsidian import _load_manifest, _managed_card_location, _read_binding


def bound_card(config: Path, paper_id: str, topic: str | None = None) -> tuple[dict, str]:
    binding = _read_binding(config=config)
    if not binding:
        raise ValueError("No live Vault binding")
    root = Path(binding["delivery_root"]).resolve()
    matches = []
    for item in _load_manifest(config)["cards"].values():
        if not isinstance(item, dict) or not isinstance(item.get("relative_path"), str):
            continue
        relative = item["relative_path"]
        location = _managed_card_location(relative)
        if not location or (topic and location[1] != topic):
            continue
        path = root / relative
        if path.resolve() != path or not path.is_file():
            continue
        try:
            raw = path.read_text(encoding="utf-8")
            meta = frontmatter(raw)
        except (OSError, ValueError):
            continue
        if (meta.get("type") != "literature-review-card" or meta.get("paper_id") != paper_id
                or location[1] != meta.get("topic_id") or item.get("paper_key") != meta.get("paper_key")
                or raw.count(START) != 1 or raw.count(END) != 1 or raw.index(START) > raw.index(END)):
            continue
        body = raw.split(START)[1].split(END)[0]

        def field(prefix):
            return next((line[len(prefix):].strip() for line in body.splitlines()
                         if line.startswith(prefix)), "")

        question = field("- 研究问题：")
        payload = {"priority": "HIGH", "topic_id": location[1],
                   "topic_name": meta.get("topic_display_name") or location[1],
                   "paper": {"paper_id": paper_id, "title": field("# ") or meta.get("paper_title"),
                             "publication_date": field("- 发表时间：") or meta.get("publication_date"),
                             "journal": field("- Journal：") or meta.get("journal")},
                   "desktop_reason": "匹配研究问题 · " + question if question else field("- 迁移价值：")}
        matches.append((payload, "obsidian://open?path=" + quote(str(path), safe="")))
    if len(matches) != 1:
        raise ValueError("Expected one delivered card. Verify --paper-id and narrow with --topic")
    return matches[0]


def preview(topic=None, paper_id=None, binding=None) -> int:
    from literature_radar.delivery.notifiers import DesktopNotifier
    uri = None
    if paper_id:
        from literature_radar.delivery.obsidian import binding_file
        payload, uri = bound_card(binding or binding_file(), paper_id, topic)
    else:
        payload = {"priority": "HIGH", "topic_name": topic or "示例课题 · 植物光信号",
                   "paper": {"title": "Light sensing in a fictional alpine plant",
                             "journal": "Fictional Botany", "publication_date": "2025-04-02"},
                   "desktop_reason": "示例论文讨论了光感受与植物信号传导的关系。"}
    return DesktopNotifier(preview=True, uri=uri).send(payload, "preview")
