"""Use a real overlapped Windows handle with a simulated P1 peer."""

import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

import win32file
import win32pipe

from clawslip.devices import USB
from clawslip.protocol import a5, u16
from clawslip.service import submit


class WindowsIOTests(unittest.TestCase):
    def setUp(self):
        self.path = r"\\.\pipe\clawslip-" + uuid.uuid4().hex
        self.peer = win32pipe.CreateNamedPipe(
            self.path,
            win32pipe.PIPE_ACCESS_DUPLEX,
            win32pipe.PIPE_TYPE_BYTE,
            1,
            4096,
            4096,
            500,
            None,
        )
        self.addCleanup(self.peer.Close)

    def test_cancel_pending(self):
        link = USB(self.path)
        self.addCleanup(link.close)
        with self.assertRaises(TimeoutError):
            link.read(0.02)
        win32file.WriteFile(self.peer, b"test")
        self.assertEqual(link.read(1), b"test")

    def read(self, size):
        result = b""
        while len(result) < size:
            result += win32file.ReadFile(self.peer, size - len(result))[1]
        return result

    def printer(self):
        self.assertEqual(self.read(10).hex(), "badcfe00c00300000a00")
        replies = {0x115: b"01.03.18", 0x114: u16(1024), 0x50C: b"\1", 0x50D: b"\1"}
        commands = []
        while True:
            start = self.read(4)
            self.assertEqual(start[:2], b"\xa5\x01")
            rest = self.read(int.from_bytes(start[2:], "little") + 5)
            cmd = int.from_bytes(rest[:2], "big")
            self.assertEqual(a5(cmd, rest[5:-5]), start + rest)
            commands.append(cmd)
            data = replies.get(cmd, b"")
            reply = a5(cmd, b"\1" + u16(len(data)) + data, 2)
            win32file.WriteFile(self.peer, reply[:3])
            win32file.WriteFile(self.peer, reply[3:])
            if cmd == 0x516:
                return commands

    def test_round_trip(self):
        target = "usb:000000000001"
        with (
            patch("clawslip.devices.usb_paths", return_value={target: self.path}),
            ThreadPoolExecutor(1) as pool,
        ):
            # Connect before starting the peer's first blocking read.
            real_open = USB.__init__
            jobs = []

            def connected(link, path):
                real_open(link, path)
                jobs.append(pool.submit(self.printer))

            with patch.object(USB, "__init__", connected):
                receipt = submit(
                    "question",
                    "是否继续？",
                    config={"device": target, "protocol": "a5"},
                )
            self.assertEqual(receipt, {"status": "sent", "firmware": "A5 01.03.18"})
            commands = jobs[0].result(timeout=2)
            self.assertEqual(
                commands[:7], [0x115, 0x114, 0x50C, 0x50D, 0x511, 0x520, 0x519]
            )
            self.assertEqual(commands[7:-2], [0x51B] * 13)
            self.assertEqual(commands[-2:], [0x51A, 0x516])
