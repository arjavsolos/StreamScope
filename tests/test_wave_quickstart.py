import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from streamscope.__main__ import main


class Quickstart(unittest.TestCase):
    def test_repeat_and_browser_opt_in(self):
        with tempfile.TemporaryDirectory() as tmp, patch("webbrowser.open") as browser:
            with patch("streamscope.quickstart.Path.cwd", return_value=Path(tmp)):
                self.assertEqual(main(["quickstart"]), 0)
                browser.assert_not_called()
                self.assertEqual(main(["quickstart", "--open"]), 0)
            roots = list(Path(tmp).iterdir())
            self.assertEqual(len(roots), 2)
            browser.assert_called_once()
            self.assertIn(browser.call_args.args[0], [(p/"index.html").as_uri() for p in roots])
            for root in roots:
                page = (root/"index.html").read_text(encoding="utf-8")
                for name in ("fault", "clean"):
                    self.assertIn(f'href="{name}.html"', page)
                    self.assertTrue((root/f"{name}.vcd").is_file())
                    self.assertIn("top.m_axis", (root/f"{name}.html").read_text(encoding="utf-8"))
