import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from clawslip.__main__ import parser, run


class CLITests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = patch.dict(os.environ, CLAWSLIP_HOME=tmp.name)
        env.start()
        self.addCleanup(env.stop)
        self.output = Path(tmp.name) / "example.png"

    def command(self, *args):
        return run(parser().parse_args(args))

    @patch("clawslip.service.Session")
    @patch("clawslip.service.exclusive")
    def test_detect_then_save(self, transport, session):
        device = "bt:001122334455"
        session.return_value.connect.side_effect = [
            TimeoutError(),
            "A5 01.03.18",
            "gen2",
        ]
        self.assertEqual(self.command("connect", device)["protocol"], "a5")
        self.assertEqual(self.command("status")["device"], "preview")
        self.assertTrue(self.command("connect", device, "--save")["saved"])
        self.assertEqual(
            self.command("status"),
            {"device": device, "protocol": "gen2", "orientation": "normal"},
        )
        self.assertEqual(transport.call_count, 3)
        session.return_value.print_slip.assert_not_called()

    @patch("clawslip.service.Session")
    @patch("clawslip.service.exclusive")
    def test_failed_connect_keeps_config(self, transport, session):
        session.return_value.connect.side_effect = TimeoutError()
        with self.assertRaises(TimeoutError):
            self.command("connect", "bt:001122334455", "--protocol", "gen1", "--save")
        self.assertEqual(transport.call_count, 1)
        self.assertEqual(self.command("status")["device"], "preview")

    @patch("clawslip.service.exclusive")
    def test_dry_run(self, device):
        self.assertEqual(self.command("send", "note", "提醒")["status"], "preview")
        self.command("config", "bt:001122334455", "--protocol", "gen1")
        self.assertEqual(self.command("status")["protocol"], "gen1")
        self.command("send", "question", "下一步？", "--preview", str(self.output))
        self.assertTrue(self.output.exists())
        device.assert_not_called()

    @patch("clawslip.service.Session")
    @patch("clawslip.service.exclusive")
    def test_probe_only(self, _device, session):
        self.command("config", "usb:001122334455")
        self.assertEqual(self.command("probe")["status"], "connected")
        session.return_value.print_slip.assert_not_called()
        self.assertEqual(self.command("send", "done", "完成")["status"], "sent")
        session.return_value.print_slip.assert_called_once()

    @patch("sys.stdin")
    def test_event(self, stream):
        event = {"kind": "error", "message": "失败", "agent": "OpenClaw"}
        stream.buffer = io.BytesIO(json.dumps(event).encode())
        self.assertEqual(self.command("event")["status"], "preview")
        stream.buffer = io.BytesIO(
            json.dumps(dict(event, device="bt:001122334455")).encode()
        )
        with self.assertRaises(ValueError):
            self.command("event")

    @patch("clawslip.service.render")
    def test_orientation_override(self, render):
        (self.output.parent / "config.json").write_text(
            '{"device":"preview","protocol":"a5"}'
        )
        self.assertEqual(self.command("status")["orientation"], "normal")
        self.command("config", "preview", "--orientation", "reverse")
        self.command("send", "done", "完成")
        self.assertEqual(render.call_args.kwargs["orientation"], "reverse")
        self.command(
            "send",
            "note",
            "提醒",
            "--orientation",
            "normal",
            "--preview",
            str(self.output),
        )
        self.assertEqual(render.call_args.kwargs["orientation"], "normal")
        self.assertEqual(self.command("status")["orientation"], "reverse")
