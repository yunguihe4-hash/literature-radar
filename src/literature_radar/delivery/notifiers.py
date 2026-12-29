"""Optional local alert channels. Neither requires the core to run on Linux."""
from __future__ import annotations

import html
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from literature_radar.delivery.scientific import inline, plain
from literature_radar.delivery.cards import _readable_name


class NotificationUnavailable(RuntimeError):
    pass


class UnavailableNotifier:
    def send(self, payload: dict, idempotency_key: str) -> None:
        raise NotificationUnavailable("configured notification channel is unavailable")


def _safe(value) -> str:
    return inline(value)


def render_alert(payload: dict) -> str:
    paper = payload["paper"]
    reason = payload["reason"]
    transfer = payload.get("transfer_explanation") or {}
    transfers = "; ".join(
        item.get("from", "?") + " -> " + item.get("to", "?") + " (" + item["type"]
        + (", " + item["scope"] if item.get("scope") else "") + ")"
        for item in reason.get("transfers") or []
    )
    lines = [f"# {_safe(paper['title'])}", "",
             f"Priority: {_safe(payload['priority'])}",
             f"Authors: {_safe(', '.join(paper.get('authors') or []))}",
             f"Publication date: {_safe(paper.get('publication_date'))}",
             f"Sources: {_safe(', '.join(paper.get('sources') or []))}",
             f"DOI: {_safe(paper.get('doi'))}",
             f"Original: {_safe(paper.get('landing_url'))}", "",
             "## Recommendation",
             f"Relevance: {_safe(payload.get('relevance'))}",
             f"Transfer type: {_safe(payload.get('transfer_type'))}",
             f"Source species: {_safe(transfer.get('source_species'))}",
             f"Source research question: {_safe(transfer.get('source_research_question'))}",
             f"Source method: {_safe(transfer.get('source_method'))}",
             f"Target research question: {_safe(transfer.get('target_research_question'))}",
             f"Transfer rationale: {_safe(transfer.get('transfer_rationale'))}",
             f"Transfer evidence: {_safe(transfer.get('evidence_excerpt'))}",
             f"Research question: {_safe(payload.get('research_question'))}",
             f"Why recommended: {_safe(payload.get('why_recommended'))}",
             f"Questions: {_safe(', '.join(reason.get('questions') or []))}",
             f"Methods: {_safe(', '.join(reason.get('methods') or []))}",
             f"Applications: {_safe(', '.join(reason.get('applications') or []))}",
             f"Transfer: {_safe(transfers)}",
             "Evidence:"]
    lines.extend(f"- {_safe(item.get('field'))}: {_safe(item.get('excerpt') or item.get('phrase'))}"
                 for item in reason.get("evidence") or [])
    lines.extend(["", "Feedback: keep / must_read / later / discard.",
                  "Record a decision explicitly with:",
                  f"`literature-radar feedback --file {_safe(payload.get('feedback_file') or 'FEEDBACK_FILE')} --topic {_safe(payload['topic_id'])} "
                  f"--paper-key {_safe(paper['paper_id'])} --decision keep --reason YOUR_REASON`", ""])
    return "\n".join(lines)


class ObsidianNotifier:
    """Idempotent Inbox note; never writes the Knowledge tree."""
    def __init__(self, vault: Path):
        self.vault = Path(vault).expanduser().resolve()
        if not self.vault.is_dir():
            raise NotificationUnavailable("configured Vault directory does not exist")

    def send(self, payload: dict, idempotency_key: str) -> None:
        paper = payload["paper"]
        folder = self.vault / "Inbox" / "Literature"
        if not folder.resolve().is_relative_to(self.vault):
            raise NotificationUnavailable("Inbox resolves outside Vault")
        folder.mkdir(parents=True, exist_ok=True)
        import hashlib
        identity = hashlib.sha256(f"{payload['topic_id']}:{paper['paper_id']}".encode()).hexdigest()
        identity_marker = f"<!-- literature-radar-identity:{identity} -->"
        path = next((candidate for candidate in folder.glob("*.md")
                     if candidate.is_file() and not candidate.is_symlink()
                     and identity_marker in candidate.read_text(encoding="utf-8")), None)
        if path is None:
            path = folder / _readable_name(plain(paper["title"]), identity, folder)
        if path.is_symlink() or not path.resolve().is_relative_to(self.vault):
            raise NotificationUnavailable("Inbox note resolves outside Vault")
        marker = f"<!-- literature-radar-version:{payload['content_version']} -->"
        previous = path.read_text(encoding="utf-8") if path.exists() else ""
        if marker in previous:
            return
        section = marker + "\n" + render_alert(payload)
        content = previous + ("\n---\n\n" if previous else identity_marker + "\n") + section
        descriptor, temporary = tempfile.mkstemp(prefix=".literature-", suffix=".tmp", dir=folder)
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
                handle.write(content)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, path)
        except BaseException:
            try: os.unlink(temporary)
            except FileNotFoundError: pass
            raise


def _desktop_field(value, limit: int) -> str:
    if not isinstance(value, str):
        return ""
    if "\0" in value:
        return ""
    text = plain(value)
    if (text.startswith(("{", "[", "---", "Traceback")) or
            re.search(r"NOT_VERIFIED|file://|(?:^|[\s:(])(?:~?/|[A-Z]:\\)|\b[0-9a-f]{32,}\b",
                      text, re.I)):
        return ""
    if len(text) > limit:
        prefix = text[:limit - 1]
        space = prefix.rfind(" ")
        text = (prefix[:space] if space > limit * .7 else prefix) + "…"
    return html.escape(text, quote=False)


def desktop_body(payload: dict) -> str:
    paper = payload["paper"]
    journal = _desktop_field(payload.get("journal") or paper.get("journal"), 65)
    date = _desktop_field(payload.get("display_date") or paper.get("publication_date"), 10)
    reason = _desktop_field(payload.get("desktop_reason"), 72)
    if reason.startswith("匹配研究问题 · "):
        reason = "对应课题问题「" + reason.removeprefix("匹配研究问题 · ") + "」"
    lines = [_desktop_field(payload.get("topic_name"), 48),
             _desktop_field(paper.get("title"), 180),
             " · ".join(filter(None, (journal, date))),
             "推荐理由：" + reason if reason else ""]
    return "\n".join(filter(None, lines))


class DesktopUnavailable(NotificationUnavailable):
    """Only fixed diagnostic categories may be persisted, never raw stderr."""


class DesktopTemporarilyUnavailable(DesktopUnavailable):
    pass


class DesktopNotifier:
    def __init__(self, *, test: bool = False, preview: bool = False,
                 binding: Path | None = None, uri: str | None = None):
        self.preview = preview
        self.binding = binding
        self.uri = uri
        self.test = test

    def send(self, payload: dict, idempotency_key: str) -> int:
        if payload.get("priority") != "HIGH":
            raise DesktopUnavailable("desktop requires final HIGH priority")
        binary = shutil.which("notify-send")
        if not binary:
            raise DesktopUnavailable("notify-send missing from PATH")
        title = ("【预览】" if self.preview else "") + "Literature Radar | HIGH 新文献"
        message = desktop_body(payload)
        if self.test:
            title = "Literature Radar | HIGH 通知测试"
            message = "HIGH 文献桌面通知功能验证\n此为测试消息，无需处理"
        uri = self.uri
        if self.binding and not self.test:
            from literature_radar.delivery.preview import bound_card
            try:
                _, uri = bound_card(self.binding, payload["paper"]["paper_id"], payload["topic_id"])
            except (OSError, KeyError, TypeError, ValueError):
                uri = None
        if uri:
            from literature_radar.delivery.desktop_action import send_action
            receipt = send_action(title, message, uri, 15000 if self.preview else -1)
            if receipt is not None:
                if receipt <= 0:
                    raise DesktopUnavailable("desktop action receipt unknown")
                return receipt
        env = os.environ.copy()
        runtime = env.get("XDG_RUNTIME_DIR")
        if runtime and not env.get("DBUS_SESSION_BUS_ADDRESS"):
            bus = Path(runtime) / "bus"
            if bus.is_socket():
                env["DBUS_SESSION_BUS_ADDRESS"] = "unix:path=" + str(bus)
        try:
            result = subprocess.run(
                [binary, "--app-name=Literature Radar", "--print-id", "--icon=applications-science",
                 *(["--expire-time=15000"] if self.preview else []), "--", title, message],
                capture_output=True, timeout=10, check=False, env=env,
                encoding="utf-8", errors="replace")
        except subprocess.TimeoutExpired as exc:
            raise DesktopUnavailable("notify-send timeout, receipt unknown") from exc
        except OSError as exc:
            raise DesktopUnavailable(f"notify-send execution failed (errno {exc.errno})") from exc
        if result.returncode:
            error = result.stderr.lower()
            if "unknown option" in error or "unrecognized option" in error:
                raise DesktopUnavailable("notify-send lacks --print-id support")
            if any(term in error for term in ("serviceunknown", "namehasnoowner",
                                               "not provided by any .service", "connection refused",
                                               "could not connect", "cannot autolaunch")):
                raise DesktopTemporarilyUnavailable("D-Bus session or notification service unavailable")
            raise DesktopUnavailable(f"notify-send exited {result.returncode}, check session bus and daemon")
        receipt = result.stdout.strip()
        if not receipt.isdecimal() or int(receipt) <= 0:
            raise DesktopUnavailable("notify-send returned no valid notification ID, receipt unknown")
        return int(receipt)


def configured_notifiers(bundle: dict, *, vault_override: Path | None = None,
                         desktop: bool = False) -> tuple[list[str], dict]:
    notification = bundle.get("delivery", {}).get("notification", {})
    channels, notifiers = [], {}
    if notification.get("enabled") and notification.get("provider") not in ("obsidian", "desktop"):
        channel = notification["provider"]
        channels.append(channel)
        notifiers[channel] = UnavailableNotifier()
    vault = vault_override or notification.get("extensions", {}).get("vault_path")
    if vault_override or (notification.get("enabled") and notification.get("provider") == "obsidian"):
        channels.append("obsidian")
        if vault:
            try:
                notifiers["obsidian"] = ObsidianNotifier(Path(vault))
            except NotificationUnavailable:
                notifiers["obsidian"] = UnavailableNotifier()
        else:
            notifiers["obsidian"] = UnavailableNotifier()
    if desktop or (notification.get("enabled") and notification.get("provider") == "desktop"):
        channels.append("desktop")
        notifiers["desktop"] = DesktopNotifier()
    return channels, notifiers
