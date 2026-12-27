import unittest
from unittest.mock import patch

from clawslip.devices import USB, exclusive, open_device


class DeviceTests(unittest.TestCase):
    @patch.object(USB, "transfer", side_effect=[b"", b"", b"reply"])
    def test_empty_usb_reads_share_deadline(self, transfer):
        link = USB.__new__(USB)
        self.assertEqual(link.read(1), b"reply")
        self.assertLess(transfer.call_args.args[1], transfer.call_args_list[0].args[1])

    @patch.object(USB, "transfer", return_value=b"")
    def test_silent_usb(self, _transfer):
        with self.assertRaises(TimeoutError):
            USB.__new__(USB).read(0.03)

    @patch("clawslip.devices.usb_paths", return_value={})
    def test_unknown(self, _paths):
        for target in ("COM3", "usb:gone", "bt:zz", "file:///test"):
            with self.assertRaises((OSError, ValueError)):
                open_device(target)

    @patch("clawslip.devices.socket.socket")
    @patch("clawslip.devices.time.sleep")
    def test_rfcomm(self, _sleep, sock):
        with self.assertRaises(TimeoutError), exclusive("bt:001122334455") as link:
            link.write(b"test")
            raise TimeoutError()
        sock.return_value.connect.assert_called_once_with(("00:11:22:33:44:55", 1))
        sock.return_value.close.assert_called_once()

    @patch("clawslip.devices.win32file")
    def test_usb_timeout(self, api):
        api.ReadFile.return_value = (997, b"foo")
        with self.assertRaises(TimeoutError):
            USB("mock").read(0.01)
        api.CancelIo.assert_called_once()

    @patch("clawslip.devices.win32file")
    def test_usb_partial(self, api):
        api.WriteFile.return_value = (0, 2)
        api.GetOverlappedResult.return_value = 2
        with self.assertRaises(OSError):
            USB("mock").write(b"abc")
