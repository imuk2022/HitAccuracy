import re
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import history


class EnglishReport(unittest.TestCase):
    def test_report_filename(self):
        self.assertEqual(history.REPORT.name, "Stats.html")

    def test_bilingual_report(self):
        line = "[2026-12-14 01:20:51.880] [30.0] Script(C):[HA2] ROUND KILL | pdw 50% 1/2"
        games = history.LogReader().read([(line + "\n").encode()])
        games[0]["server"] = "武器</script>"
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "Stats.html"
            for english in (True, False):
                with patch.object(history, "ENGLISH", english), patch.object(history, "REPORT", path):
                    history.render(games)
                html = path.read_text("utf8")
                self.assertIn(r"武器\u003c/script>", html)
                self.assertIn('lang="en"' if english else 'lang="zh-CN"', html)
                self.assertEqual(html.count(r"武器\u003c/script>"), 1)
                self.assertIn('id="view-zh"', html)
                self.assertIn('id="view-en"', html)
                self.assertIn("游戏内 UI 设置", html)
                en = html.split('id="view-en"')[1].split('<div id="app">')[0]
                self.assertIn("HUD editor", en)
                self.assertIn("./HitAccuracy.exe --en", en)
                self.assertIn("「HitAccuracy.exe」", html)
                self.assertFalse(re.search("[一-龥]", en.replace("[一-龥]", "").replace("简体中文", "")))
