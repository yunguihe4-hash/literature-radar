"""Fictional evidence. No desktop, account, live discovery or user paths."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from literature_radar.cli import main
from literature_radar.delivery.cards import render_card, START, END
from literature_radar.delivery.notifiers import desktop_body, DesktopNotifier
from literature_radar.delivery.preview import bound_card
from literature_radar.delivery.scientific import normalize, plain
from literature_radar.delivery.text_repair import repair_card


class ScientificDisplay(unittest.TestCase):
    def test_entities_and_science(self):
        for raw, expected in [
            ("( &amp;lt;italic&amp;gt;Ax&amp;lt;/italic&amp;gt; , <i>Bz</i> )", "(*Ax*, *Bz*)"),
            ("&quot;α&#x3b2;&apos;&#39; &amp; γ&nbsp;δ", "\"αβ'' &amp; γ δ"),
            ("p < 0.05, n > 100, μm μL °C ± × ≥ ≤ ≠", "p &lt; 0.05, n &gt; 100, μm μL °C ± × ≥ ≤ ≠"),
            ("<jats:p>样本 <jats:italic>Flora ficta</jats:italic></jats:p><p>α</p>",
             "样本 *Flora ficta*\n\nα"),
            ("<sec><title>Tests</title><p><bold>abc</bold> <xref ref-type='bibr'>2</xref></p></sec>",
             "**Tests**\n\n**abc** 2"),
            ("<jats:sub>2</jats:sub><sup>−3</sup>", "<sub>2</sub><sup>−3</sup>"),
            ("<inline-formula>y = x<sup>2</sup></inline-formula>", "y = x<sup>2</sup>"),
            ("<span>ABC\u200b1</span>\u2009, <strong>测试</strong>", "ABC1, **测试**"),
            ("<i><i>AbC</i></i>", "*AbC*"),
            ("dage.\n <em>Ab</em>", "dage. *Ab*"),
        ]:
            with self.subTest(raw=raw):
                self.assertEqual(normalize(raw), expected)
                self.assertEqual(normalize(expected), expected)
                self.assertEqual(plain(plain(raw)), plain(raw))
        self.assertEqual(plain("F<sub>2</sub> × 10<sup>-9</sup>"), "F₂ × 10⁻⁹")
        self.assertEqual(plain("p<i and n>100, a*b*c"), "p<i and n>100, a*b*c")

    def test_unsafe_and_unresolved(self):
        flags = set()
        for value in ["<math><mfrac><mi>x</mi><mn>2</mn></mfrac></math>", "<unknown>β</unknown>",
                      "X <italic>AB", "�", "a <italic", "&" + "amp;" * 12 + "lt;"]:
            result = normalize(value, issues=flags)
            self.assertEqual(result, normalize(result, issues=flags))
        self.assertTrue({"unknown-or-mathml", "encoding", "unbalanced", "entity-depth", "tag-fragment"} <= flags)
        raw = '<!DOCTYPE x [<!ENTITY t SYSTEM "file:///private">]><script>bad()</script>![[hidden]] [x](obsidian://run) <img src="x">'
        result = normalize(raw)
        for value in ("<script", "bad()", "[[", "](", "<img", "file:///private"):
            self.assertNotIn(value, result)
        self.assertEqual(normalize(result), result)

    def card(self, priority="HIGH"):
        return render_card({"paper_id": "fictional", "title": "<i>Ab</i> studies",
                            "abstract": "Test (<italic>Ab</italic> , <italic>Cd</italic>)",
                            "journal": "<b>Science Example</b>", "method_evidence": "<i>AX</i>",
                            "research_alignment": "&lt;i&gt;BetA&lt;/i&gt;"},
                           topic_id="alpha", topic_name="Example", run_id="one",
                           seen_on="2025-01-01", attention=priority)

    def test_repair_boundaries(self):
        for priority in ("BOOTSTRAP_SEED", "HIGH"):
            current = self.card(priority)
            self.assertIn("(*Ab*, *Cd*)", current)
            self.assertIn("可迁移方法：*AX*", current)
            self.assertIn("迁移价值：*BetA*", current)
            old = current.replace("*Ab*", "&lt;italic&gt;Ab&lt;/italic&gt;").replace(
                'feedback_decision: ""', 'feedback_decision: "keep"') + "\nMy ![[notes]] &lt;i&gt;\n"
            repaired = repair_card(old)
            self.assertEqual(repaired.split(START)[0], old.split(START)[0])
            self.assertEqual(repaired.split(END)[1], old.split(END)[1])
            self.assertIn("(*Ab*, *Cd*)", repaired)
            self.assertEqual(repair_card(repaired), repaired)
            for malformed in (old + START, old.replace(END, ""), old.replace(END, "## 我的笔记\n" + END)):
                with self.assertRaises(ValueError):
                    repair_card(malformed)

    def test_preview_is_read_only(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(DesktopNotifier, "send", return_value=7) as send:
            root = Path(tmp)
            relative = "Bootstrap/alpha/HIGH/α 1 #? & %.md"
            card = root / relative
            card.parent.mkdir(parents=True)
            card.write_text(self.card())
            manifest = {"cards": {"key": {"paper_key": "alpha|id:fictional", "relative_path": relative}}}
            (root / "obsidian-delivery-manifest.json").write_text(json.dumps(manifest))
            config = root / "binding.json"
            with patch("literature_radar.delivery.preview._read_binding", return_value={"delivery_root": tmp}), \
                    patch("sqlite3.connect", side_effect=AssertionError):
                for options in ([], ["--topic", "Example"], ["--topic", "alpha", "--paper-id", "fictional",
                                                              "--binding-file", str(config)]):
                    self.assertEqual(main(["notification", "preview", *options]), 0)
                payload, uri = bound_card(config, "fictional", "alpha")
                self.assertEqual(parse_qs(urlsplit(uri).query)["path"], [str(card)])
                self.assertIn("Ab studies", desktop_body(payload))
                self.assertNotIn("*", desktop_body(payload))
                self.assertEqual(card.read_text(), self.card())
                with self.assertRaises(ValueError):
                    bound_card(config, "fictional", "beta")
                self.assertEqual(send.call_count, 3)

    def test_action_receipt_or_safe_fallback(self):
        from literature_radar.delivery.notifiers import DesktopUnavailable
        payload = {"priority": "HIGH", "topic_name": "A & B", "desktop_reason": "<i>calibration</i>",
                   "paper": {"title": "<bold>Test</bold> μm p < 0.05", "publication_date": "2025-04-02"}}
        alert = DesktopNotifier(preview=True, uri="obsidian://open?path=%2Fexample")
        with patch("shutil.which", return_value="notify-send"), \
                patch("literature_radar.delivery.desktop_action.send_action") as action, \
                patch("subprocess.run") as run:
            action.return_value = 18
            self.assertEqual(alert.send(payload, "preview"), 18)
            action.return_value = 0
            with self.assertRaises(DesktopUnavailable):
                alert.send(payload, "preview")
            run.assert_not_called()
            action.return_value = None
            run.return_value.returncode = 0
            run.return_value.stdout = "27"
            self.assertEqual(alert.send(payload, "preview"), 27)
            args = run.call_args.args[0]
            self.assertIn("预览", args[-2])
            self.assertIn("Test μm p &lt; 0.05", args[-1])
            self.assertNotIn("**", args[-1])
            self.assertIn("--expire-time=15000", args)

    def test_action_launch_outlives_listener(self):
        from literature_radar.delivery.desktop_action import open_card
        uri = "obsidian://open?path=%2FExample%20%26%20%24%28test%29.md"
        with patch("subprocess.run") as run:
            self.assertFalse(open_card("file:///untrusted"))
            run.assert_not_called()
            run.return_value.returncode = 0
            self.assertTrue(open_card(uri))
            args = run.call_args.args[0]
            self.assertIn("--property=ExitType=cgroup", args)
            self.assertEqual(args[-3:], ["--", "xdg-open", uri])
            self.assertNotIn("shell", run.call_args.kwargs)
