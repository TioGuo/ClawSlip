"""Direct, bounded Windows USBPRINT and Bluetooth RFCOMM I/O."""

import ctypes
import hashlib
import re
import socket
import time
import uuid
import winreg
from contextlib import contextmanager

import pywintypes
import win32event
import win32file

from .inquiry import PRINTER, inquiry

USB_GUID = "a5dcbf10-6530-11d2-901f-00c04fb951ed"
BT_DEVICES = r"SYSTEM\CurrentControlSet\Services\BTHPORT\Parameters\Devices"


def usb_paths():
    cm = ctypes.WinDLL("cfgmgr32")
    guid = ctypes.create_string_buffer(uuid.UUID(USB_GUID).bytes_le)
    length = ctypes.c_ulong()
    if cm.CM_Get_Device_Interface_List_SizeW(ctypes.byref(length), guid, None, 0):
        raise OSError("无法枚举 USB 打印接口")
    buf = ctypes.create_unicode_buffer(length.value)
    if cm.CM_Get_Device_Interface_ListW(guid, None, buf, length, 0):
        raise OSError("USB 设备已变化，请刷新")
    result = {}
    for path in buf[:].split("\0"):
        if "vid_4348&pid_5584" in path.lower():
            key = hashlib.sha256(path.lower().encode()).hexdigest()[:12]
            result["usb:" + key] = path
    return result


def discover():
    found = {key: "USB · 4348:5584" for key in usb_paths()}
    try:
        root = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, BT_DEVICES)
    except FileNotFoundError:
        return found
    with root:
        for index in range(winreg.QueryInfoKey(root)[0]):
            try:
                addr = winreg.EnumKey(root, index)
                with winreg.OpenKey(root, addr) as device:
                    name = winreg.QueryValueEx(device, "Name")[0]
                if isinstance(name, bytes):
                    name = name.rstrip(b"\0").decode("utf-8", "replace")
                if PRINTER.search(name):
                    found["bt:" + addr.upper()] = "蓝牙 · " + name
            except OSError:
                continue
    return found


def scan():
    return discover() | inquiry()


class USB:
    usb = True

    def __init__(self, path):
        self.handle = win32file.CreateFile(
            path,
            win32file.GENERIC_READ | win32file.GENERIC_WRITE,
            0,
            None,
            win32file.OPEN_EXISTING,
            win32file.FILE_FLAG_OVERLAPPED,
            None,
        )

    def close(self):
        self.handle.Close()

    def transfer(self, data, seconds):
        op = pywintypes.OVERLAPPED()
        event = win32event.CreateEvent(None, True, False, None)
        op.hEvent = event
        if data is None:
            status, buffer = win32file.ReadFile(self.handle, 4096, op)
        else:
            status, _ = win32file.WriteFile(self.handle, data, op)
        if status == 997 and (
            win32event.WaitForSingleObject(event, int(seconds * 1000))
            != win32event.WAIT_OBJECT_0
        ):
            win32file.CancelIo(self.handle)
            try:
                win32file.GetOverlappedResult(self.handle, op, True)
            except pywintypes.error:
                pass
            raise TimeoutError("USB 传输超时")
        count = win32file.GetOverlappedResult(self.handle, op, True)
        if data is None:
            return bytes(buffer[:count])
        if count != len(data):
            raise OSError("USB 数据未发送完整")

    def read(self, seconds):
        # usbprint.sys may complete a read with zero bytes before the P1L replies.
        deadline = time.monotonic() + seconds
        while (left := deadline - time.monotonic()) > 0:
            data = self.transfer(None, left)
            if data:
                return data
            time.sleep(min(0.02, left))
        raise TimeoutError("等待 USB 打印机应答超时")

    def write(self, data):
        self.transfer(data, 5)


class Bluetooth:
    usb = False

    def __init__(self, address):
        self.sock = socket.socket(
            socket.AF_BLUETOOTH, socket.SOCK_STREAM, socket.BTPROTO_RFCOMM
        )
        try:
            # First contact with an unpaired P1L may take longer than 10 seconds.
            self.sock.settimeout(20)
            self.sock.connect((address, 1))
            time.sleep(0.35)
        except BaseException:
            self.close()
            raise

    def write(self, data):
        self.sock.settimeout(5)
        self.sock.sendall(data)

    def read(self, seconds):
        self.sock.settimeout(seconds)
        return self.sock.recv(4096)

    def close(self):
        self.sock.close()


def open_device(target):
    if target.startswith("usb:"):
        path = usb_paths().get(target)
        if not path:
            raise OSError("未找到选定的 USB 打印机，请检查数据线并刷新")
        return USB(path)
    if re.fullmatch(r"bt:[0-9a-fA-F]{12}", target):
        return Bluetooth(bytes.fromhex(target[3:]).hex(":").upper())
    raise ValueError("请选择 P1 或输入 bt: 后跟 12 位蓝牙地址")


@contextmanager
def exclusive(target):
    mutex = win32event.CreateMutex(None, False, r"Local\ClawSlip.P1")
    status = win32event.WaitForSingleObject(mutex, 30000)
    if status not in (win32event.WAIT_OBJECT_0, win32event.WAIT_ABANDONED):
        raise TimeoutError("打印机忙，请稍后再试")
    try:
        device = open_device(target)
        try:
            yield device
        finally:
            device.close()
    finally:
        win32event.ReleaseMutex(mutex)
