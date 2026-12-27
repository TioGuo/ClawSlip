import ctypes as c
import unittest
from unittest.mock import patch

from clawslip.inquiry import Info, Search, inquiry


class InquiryTests(unittest.TestCase):
    @patch("clawslip.inquiry.bluetooth_api")
    def test_discovery(self, factory):
        api = factory.return_value

        def first(params, info):
            search = c.cast(params, c.POINTER(Search)).contents
            self.assertTrue(search.inquiry and search.unknown)
            device = c.cast(info, c.POINTER(Info)).contents
            device.name = "Headphones"
            device.address = 1
            return 70000

        def advance(_handle, info):
            device = c.cast(info, c.POINTER(Info)).contents
            if device.address == 1:
                device.name = "Paperang"
                device.address = 0x0123456789AB
                return True
            c.set_last_error(259)
            return False

        api.BluetoothFindFirstDevice.side_effect = first
        api.BluetoothFindNextDevice.side_effect = advance
        self.assertEqual(inquiry(), {"bt:0123456789AB": "蓝牙 · Paperang · 未配对"})
        api.BluetoothFindDeviceClose.assert_called_once_with(70000)

    @patch("clawslip.inquiry.bluetooth_api")
    def test_error_closes_handle(self, factory):
        api = factory.return_value
        api.BluetoothFindFirstDevice.return_value = 7
        api.BluetoothFindNextDevice.return_value = False
        with patch("ctypes.get_last_error", return_value=5), self.assertRaises(OSError):
            inquiry()
        api.BluetoothFindDeviceClose.assert_called_once_with(7)
