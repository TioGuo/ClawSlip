import os
import tempfile
import tkinter as tk
import unittest
from unittest.mock import patch

from clawslip.desktop import App


class DesktopTests(unittest.TestCase):
    @patch("clawslip.desktop.discover", return_value={})
    def test_preview(self, _devices):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.dict(os.environ, CLAWSLIP_HOME=tmp),
        ):
            root = tk.Tk()
            root.withdraw()
            app = App(root)
            self.addCleanup(app.close)
            app.kind.current(1)
            app.agent.set("OpenClaw")
            root.update()
            self.assertEqual(app.photo.width(), 384)
            self.assertEqual(app.content()[:1], ("approval",))
            self.assertEqual(app.config()["device"], "preview")
            app.save()
            self.assertIn("已保存", app.status.cget("text"))
