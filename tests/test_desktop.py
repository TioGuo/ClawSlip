import os
import tempfile
import tkinter as tk
import unittest
from concurrent.futures import Future
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from clawslip.desktop import OPENCLAW_NOTIFY_PROMPT, OPENCLAW_SETUP_CMD, App
from clawslip.orca import Monitor


class DesktopTests(unittest.TestCase):
    @patch("clawslip.desktop.discover", return_value={})
    def test_monitor_stop_reasons_are_distinct(self, _devices):
        root = tk.Tk()
        root.withdraw()
        app = App(root)
        self.addCleanup(app.close)

        app.monitor = Monitor()
        app.stop_monitor("manual")
        manual = app.workspace.cget("text")

        app.monitor = Monitor()
        app.stop_monitor("error")
        error = app.workspace.cget("text")

        self.assertNotEqual(manual, error)
        self.assertIsNone(app.monitor)

    @patch("clawslip.desktop.discover", return_value={})
    def test_copy_prompt(self, _devices):
        root = tk.Tk()
        root.withdraw()
        app = App(root)
        self.addCleanup(app.close)
        with (
            patch.object(root, "clipboard_clear"),
            patch.object(root, "clipboard_append") as append,
        ):
            app.copy_prompt()
            prompt = append.call_args.args[0]
            self.assertIn("https://github.com/TioGuo/ClawSlip/releases/latest", prompt)
            self.assertIn("skills/clawslip", prompt)
            self.assertIn("--preview", prompt)
            self.assertIn("system.notify", prompt)
            self.assertIn(OPENCLAW_SETUP_CMD, prompt)
            self.assertNotIn(os.environ["USERPROFILE"], prompt)
            append.side_effect = tk.TclError()
            app.copy_prompt()
            self.assertIn("暂不可用", app.status.cget("text"))

    @patch("clawslip.desktop.discover", return_value={})
    def test_copy_openclaw_actions(self, _devices):
        root = tk.Tk()
        root.withdraw()
        app = App(root)
        self.addCleanup(app.close)
        with (
            patch.object(root, "clipboard_clear"),
            patch.object(root, "clipboard_append") as append,
        ):
            app.copy_openclaw_command()
            self.assertEqual(append.call_args.args[0], OPENCLAW_SETUP_CMD)
            app.copy_openclaw_prompt()
            prompt = append.call_args.args[0]
            self.assertEqual(prompt, OPENCLAW_NOTIFY_PROMPT)
            self.assertIn("system.notify", prompt)
            self.assertIn("ClawSlip P1", prompt)
            self.assertNotIn("openclaw plugins install", prompt)

        app.remote_event({"command": "system.notify", "result": {"status": "sent"}})
        self.assertEqual(app.remote_updates[-1], ("connected", "打印机已应答"))

    @patch("clawslip.desktop.discover", return_value={})
    @patch("clawslip.desktop.filedialog.askdirectory")
    def test_auto_monitor_without_dialog(self, picker, _devices):
        root = tk.Tk()
        root.withdraw()
        app = App(root)
        self.addCleanup(app.close)
        with patch.object(app, "poll"):
            app.toggle_monitor()
            self.assertIsNone(app.monitor.folder)
            picker.assert_not_called()
            app.toggle_monitor()
            picker.return_value = "C:/Workspace/Test"
            app.scope.current(1)
            app.choose_scope()
            app.toggle_monitor()
            self.assertEqual(app.monitor.folder.name, "Test")

    @patch("clawslip.desktop.discover", return_value={})
    @patch(
        "clawslip.desktop.service.load",
        return_value={"device": "preview", "protocol": "a5"},
    )
    def test_scan_and_connect(self, _load, _devices):
        root = tk.Tk()
        root.withdraw()
        app = App(root)
        self.addCleanup(app.close)
        key = "bt:001122334455"
        found, connected = Future(), Future()
        found.set_result({key: "蓝牙 · Paperang · 未配对"})
        connected.set_result(
            {"status": "connected", "protocol": "gen2", "firmware": "gen2"}
        )
        with patch.object(app.pool, "submit", side_effect=[found, connected]) as submit:
            app.scan()
            self.assertEqual(app.config()["device"], "preview")
            app.device.current(1)
            app.select_device()
            app.probe()
            self.assertEqual(submit.call_args.args[1:], (key, "auto"))
            self.assertEqual(
                app.config(),
                {"device": key, "protocol": "gen2", "orientation": "normal"},
            )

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
            app.orientation.set("reverse")
            app.preview()
            self.assertEqual(app.config()["orientation"], "reverse")
            app.save()
            self.assertIn("已保存", app.status.cget("text"))

    @patch("clawslip.desktop.discover", return_value={})
    def test_rotate_persists_orientation_immediately(self, _devices):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.dict(os.environ, CLAWSLIP_HOME=tmp),
        ):
            from clawslip import service

            service.save("bt:001122334455", "gen2", "normal")
            root = tk.Tk()
            root.withdraw()
            app = App(root)
            self.addCleanup(app.close)

            app.rotate("reverse")
            self.assertEqual(
                service.load(),
                {
                    "device": "bt:001122334455",
                    "protocol": "gen2",
                    "orientation": "reverse",
                },
            )
            self.assertIn("立即生效", app.status.cget("text"))

            app.rotate("normal")
            self.assertEqual(service.load()["orientation"], "normal")

    @patch("clawslip.desktop.discover", return_value={})
    @patch("clawslip.desktop.openclaw.OpenClawNode")
    def test_remote_panel(self, node, _devices):
        root = tk.Tk()
        root.withdraw()
        app = App(root)
        self.addCleanup(app.close)
        app.show_remote()
        self.assertTrue(app.remote_code.cget("show"))
        app.remote_code.insert(0, "sensitive")
        task = Future()
        task.set_result({"status": "pairing", "detail": "等待批准"})
        with patch.object(app.pool, "submit", return_value=task):
            app.pair_openclaw()
        self.assertEqual(app.remote_code.get(), "")
        self.assertEqual(app.remote_status.cget("text"), "等待批准")
        node.assert_not_called()
        app.toggle_openclaw()
        node.return_value.start.assert_called_once()
        node.call_args.kwargs["on_status"]("connected", "已在线")
        app.hide_remote()
        root.after(250, root.quit)
        root.mainloop()
        self.assertIn("在线", app.remote_button.cget("text"))
        node.return_value.stop.assert_not_called()

    @patch("clawslip.desktop.discover", return_value={})
    @patch.object(App, "start_update_check")
    @patch.object(App, "enable_tray")
    @patch.object(App, "poll")
    def test_launch_monitor_and_opt_out(self, poll, tray, _update, discover):
        with (
            tempfile.TemporaryDirectory() as home,
            patch.dict(os.environ, CLAWSLIP_HOME=home),
        ):
            for auto in (True, False, True):
                root = tk.Tk()
                root.withdraw()
                app = App(root)
                try:
                    app.startup()
                    self.assertEqual(bool(app.monitor), auto)
                    if auto:
                        self.assertIsNone(app.monitor.folder)
                        poll.assert_called_once_with(app.monitor)
                    else:
                        poll.assert_not_called()
                    poll.reset_mock()
                    app.autostart.set(not auto)
                    app.save_autostart()
                    self.assertEqual(bool(app.monitor), auto)
                finally:
                    app.close()

    @patch("clawslip.desktop.discover", return_value={})
    @patch("clawslip.desktop.openclaw.public_status", return_value={"configured": False, "paired": False})
    @patch("clawslip.desktop.openclaw.load_config", return_value={"url": "ws://test"})
    @patch.object(App, "start_update_check")
    @patch.object(App, "start_openclaw_node")
    @patch.object(App, "poll")
    @patch.object(App, "enable_tray")
    def test_startup_connects_saved_openclaw_node(self, tray, _poll, start_node, start_update, _config, _status, _devices):
        with tempfile.TemporaryDirectory() as home, patch.dict(os.environ, CLAWSLIP_HOME=home):
            root = tk.Tk()
            root.withdraw()
            app = App(root)
            try:
                app.startup()
                start_node.assert_called_once_with()
                start_update.assert_called_once_with(silent=True)
            finally:
                app.close()

    @patch("clawslip.desktop.discover", return_value={})
    @patch("clawslip.desktop.autostart.is_enabled", return_value=False)
    @patch("clawslip.desktop.autostart.set_enabled")
    def test_launch_at_login_toggle_and_error_rollback(self, set_enabled, _is_enabled, _devices):
        root = tk.Tk()
        root.withdraw()
        app = App(root)
        self.addCleanup(app.close)

        self.assertFalse(app.launch_at_login.get())
        app.launch_at_login.set(True)
        app.save_launch_at_login()
        set_enabled.assert_called_once_with(True)
        self.assertIn("已开启开机自启", app.status.cget("text"))

        set_enabled.side_effect = OSError("access denied")
        app.toggle_launch_at_login_from_tray()
        self.assertTrue(app.launch_at_login.get())
        self.assertIn("无法更新开机自启", app.status.cget("text"))

    @patch("clawslip.desktop.discover", return_value={})
    @patch("clawslip.desktop.openclaw.load_config", return_value=None)
    @patch.object(App, "start_update_check")
    @patch.object(App, "poll")
    def test_background_startup_hides_when_tray_ready(self, _poll, _update, _openclaw, _devices):
        with tempfile.TemporaryDirectory() as home, patch.dict(os.environ, CLAWSLIP_HOME=home):
            root = tk.Tk()
            root.withdraw()
            app = App(root)
            self.addCleanup(app.close)
            fake_tray = MagicMock()
            with (
                patch.object(app, "enable_tray", side_effect=lambda: setattr(app, "tray", fake_tray)),
                patch.object(app, "hide") as hide,
            ):
                app.startup(background=True)
                hide.assert_called_once_with()
            app.tray = None

    @patch("clawslip.desktop.discover", return_value={})
    def test_about_panel_sponsor_qrs_and_update_notice(self, _devices):
        root = tk.Tk()
        root.withdraw()
        app = App(root)
        self.addCleanup(app.close)

        self.assertEqual(len(app.qr_images), 2)
        app.show_remote()
        self.assertTrue(app.remote_panel.winfo_manager())
        app.show_about()
        self.assertTrue(app.about_panel.winfo_manager())
        self.assertFalse(app.remote_panel.winfo_manager())

        app._apply_update_result(
            {
                "current": "0.9.0",
                "latest": "0.9.1",
                "tag": "v0.9.1",
                "hasUpdate": True,
                "url": "https://github.com/TioGuo/ClawSlip/releases/tag/v0.9.1",
            },
            silent=True,
        )
        self.assertEqual(app.about_button.cget("text"), "有新版本")
        self.assertIn("v0.9.1", app.update_status.cget("text"))
        with patch("clawslip.desktop_about.webbrowser.open") as open_url:
            app.open_release_page()
            open_url.assert_called_once_with(
                "https://github.com/TioGuo/ClawSlip/releases/tag/v0.9.1"
            )

        app._apply_update_result(
            {
                "current": "0.9.0",
                "latest": "0.9.0",
                "tag": "v0.9.0",
                "hasUpdate": False,
                "url": "https://github.com/TioGuo/ClawSlip/releases/tag/v0.9.0",
            },
            silent=False,
        )
        self.assertEqual(app.about_button.cget("text"), "关于")
        self.assertIn("最新版本", app.update_status.cget("text"))

    @patch("clawslip.desktop.discover", return_value={})
    def test_title_bar_drag_moves_window_without_win32_modal_loop(self, _devices):
        root = tk.Tk()
        root.withdraw()
        root.geometry("950x660+100+120")
        root.update_idletasks()
        app = App(root)
        self.addCleanup(app.close)

        start_x, start_y = root.winfo_x(), root.winfo_y()
        with patch.object(root, "geometry", wraps=root.geometry) as set_geo:
            app.start_drag(SimpleNamespace(x_root=start_x + 40, y_root=start_y + 20))
            app.do_drag(SimpleNamespace(x_root=start_x + 110, y_root=start_y + 65))
            set_geo.assert_called_once_with(f"+{start_x + 70}+{start_y + 45}")
            app.end_drag()
            app.do_drag(SimpleNamespace(x_root=start_x + 300, y_root=start_y + 300))
            self.assertEqual(set_geo.call_count, 1)
