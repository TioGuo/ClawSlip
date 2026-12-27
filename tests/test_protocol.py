import unittest
from unittest.mock import Mock, patch

from PIL import Image

from clawslip.protocol import Session, a5, legacy, u16

VERSION = bytes.fromhex("a50110000115020b0001080030312e30332e3138b4204a405a")
ACK = bytes.fromhex("a5010800051b020300010000ac4a277f5a")


def response(cmd, data=b""):
    return a5(cmd, b"\x01" + u16(len(data)) + data, 2)


class ProtocolTests(unittest.TestCase):
    def setUp(self):
        self.link = Mock(usb=False)
        self.session = Session(self.link, "a5")
        self.image = Image.new("1", (384, 21), 0)

    def test_capture(self):
        self.link.read.side_effect = [b"junk" + VERSION[:7], VERSION[7:] + ACK]
        self.assertEqual(self.session.connect(), "A5 01.03.18")
        self.assertEqual(self.session.response(0x051B), b"")

    @patch("clawslip.protocol.time.sleep")
    def test_usb_job(self, _sleep):
        self.link.usb = True
        self.link.read.return_value = (
            VERSION
            + response(0x114, u16(1024))
            + response(0x50C, b"\1")
            + response(0x50D, b"\1")
            + b"".join(
                response(i) for i in (0x511, 0x520, 0x519, 0x51B, 0x51B, 0x51A, 0x516)
            )
        )
        self.session.connect()
        self.session.print_slip(self.image)
        writes = [call.args[0] for call in self.link.write.call_args_list]
        self.assertEqual(writes[0].hex(), "badcfe00c00300000a00")
        self.assertEqual(writes[-4][9:21].hex(), "0100c803013000000000c003")
        self.assertEqual(writes[-3][9:11], u16(2))
        self.assertEqual(writes[-3][21:-5], b"\xff" * 48)
        self.assertEqual(writes[-1], a5(0x516, u16(160)))

    def test_out_of_paper(self):
        self.link.read.return_value = (
            response(0x114, u16(1024)) + response(0x50C, b"\1") + response(0x50D, b"\0")
        )
        with self.assertRaisesRegex(OSError, "热敏纸"):
            self.session.print_slip(self.image)
        self.assertEqual(self.link.write.call_count, 3)

    def test_corrupt_or_disconnected(self):
        for data in (VERSION[:-2] + bytes(2), b""):
            self.link.read.return_value = data
            with self.assertRaises(OSError):
                Session(self.link, "a5").connect()
        self.assertEqual(self.link.write.call_count, 2)

    @patch("clawslip.protocol.time.sleep")
    def test_legacy(self, _sleep):
        for variant, seed in (("gen2", 0), ("gen1", 0x06B8EF59)):
            session = Session(self.link, variant)
            self.link.read.return_value = b"".join(
                legacy(i, b"\0", seed) for i in (24, 44, 0, 26)
            )
            session.connect()
            if variant == "gen2":
                self.assertEqual(
                    self.link.write.call_args.args[0].hex(),
                    "0218000400219576351cdf442103",
                )
            session.print_slip(self.image)
            self.assertEqual(
                self.link.write.call_args.args[0], legacy(26, u16(160), seed)
            )
            self.assertEqual(
                self.link.write.call_args_list[-2].args[0],
                legacy(0, b"\xff" * 1008, seed),
            )
