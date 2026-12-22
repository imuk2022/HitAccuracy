import re
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import history


class EnglishReport(unittest.TestCase):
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
                self.assertIn("HUD editor" if english else "游戏内 UI 设置", html)
                if english:
                    self.assertIn('lang="en"', html)
                    self.assertIn("View Stats.cmd", html)
                    self.assertFalse(re.search("[一-龥]", html.replace("[一-龥]", "").replace("武器", "")))
