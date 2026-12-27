import tkinter as tk
import unittest
from unittest.mock import patch

import win32con
import win32gui

from clawslip.desktop import App
from clawslip.tray import NOTIFY, restore_existing


@patch("clawslip.tray.CLASS", "ClawSlip.TestTray")
class TrayTests(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.root.withdraw()
        self.app = App(self.root)
        self.addCleanup(self.app.close)

    def pump(self):
        self.root.after(200, self.root.quit)
        self.root.mainloop()

    @patch("clawslip.desktop.App.restore")
    @patch("clawslip.desktop.App.poll")
    def test_background_and_reopen(self, poll, restore):
        self.app.enable_tray()
        self.app.toggle_monitor()
        monitor = self.app.monitor
        self.app.hide()
        self.assertEqual(self.root.state(), "withdrawn")
        self.assertTrue(restore_existing())
        self.pump()
        restore.assert_called_once()
        poll.assert_called_once_with(monitor)
        self.assertFalse(monitor.stopped.is_set())
        self.app.toggle_monitor()
        self.assertTrue(monitor.stopped.is_set())
        self.app.tray.close()
        self.assertFalse(restore_existing())

    @patch("clawslip.tray.gui.TrackPopupMenu", return_value=3)
    @patch("clawslip.tray.gui.SetForegroundWindow")
    def test_menu_exit(self, _focus, menu):
        self.app.enable_tray()
        with patch.object(self.app, "close") as close:
            win32gui.PostMessage(self.app.tray.hwnd, NOTIFY, 1, win32con.WM_RBUTTONUP)
            self.pump()
            menu.assert_called_once()
            close.assert_called_once()
