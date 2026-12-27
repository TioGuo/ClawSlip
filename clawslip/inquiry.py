"""Windows classic Bluetooth inquiry, including unpaired devices."""

import ctypes as c
import re
from ctypes import wintypes as w

PRINTER = re.compile(r"paperang|喵喵|miaomiao|^p1(l)?\b", re.IGNORECASE)
NO_MORE_ITEMS = 259


class Search(c.Structure):
    _fields_ = [
        ("size", w.DWORD),
        ("authenticated", w.BOOL),
        ("remembered", w.BOOL),
        ("unknown", w.BOOL),
        ("connected", w.BOOL),
        ("inquiry", w.BOOL),
        ("duration", w.BYTE),
        ("radio", w.HANDLE),
    ]


class Info(c.Structure):
    _fields_ = [
        ("size", w.DWORD),
        ("address", c.c_ulonglong),
        ("device_class", w.DWORD),
        ("connected", w.BOOL),
        ("remembered", w.BOOL),
        ("authenticated", w.BOOL),
        ("seen", w.WORD * 8),
        ("used", w.WORD * 8),
        ("name", w.WCHAR * 248),
    ]


def bluetooth_api():
    dll = c.WinDLL("bthprops.cpl", use_last_error=True)
    dll.BluetoothFindFirstDevice.argtypes = [c.POINTER(Search), c.POINTER(Info)]
    dll.BluetoothFindFirstDevice.restype = w.HANDLE
    dll.BluetoothFindNextDevice.argtypes = [w.HANDLE, c.POINTER(Info)]
    dll.BluetoothFindNextDevice.restype = w.BOOL
    dll.BluetoothFindDeviceClose.argtypes = [w.HANDLE]
    dll.BluetoothFindDeviceClose.restype = w.BOOL
    return dll


def inquiry():
    dll = bluetooth_api()
    params = Search(c.sizeof(Search), True, True, True, True, True, 5, None)
    item = Info(c.sizeof(Info))
    result = {}
    handle = dll.BluetoothFindFirstDevice(c.byref(params), c.byref(item))
    if not handle:
        error = c.get_last_error()
        if error == NO_MORE_ITEMS:
            return result
        raise c.WinError(error)
    try:
        while True:
            if item.address and PRINTER.search(item.name):
                state = "已配对" if item.authenticated else "未配对"
                result[f"bt:{item.address:012X}"] = f"蓝牙 · {item.name} · {state}"
            if not dll.BluetoothFindNextDevice(handle, c.byref(item)):
                error = c.get_last_error()
                if error != NO_MORE_ITEMS:
                    raise c.WinError(error)
                return result
    finally:
        dll.BluetoothFindDeviceClose(handle)
