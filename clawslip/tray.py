"""Notify-area icon on Tk's Windows message thread."""

from collections import deque
from contextlib import suppress

import win32api
import win32con as wc
import win32gui as gui

from .slip import BRAND

CLASS = "ClawSlip.Tray"
RESTORE = wc.WM_APP + 41
NOTIFY = wc.WM_APP + 42


def restore_existing(show=True):
    hwnd = gui.FindWindow(CLASS, None)
    if hwnd and show:
        gui.PostMessage(hwnd, RESTORE, 0, 0)
    return bool(hwnd)


class Tray:
    def __init__(self, app):
        self.app = app
        self.pending = deque()
        self.timer = None
        self.restart = gui.RegisterWindowMessage("TaskbarCreated")
        self.icon = self.hwnd = self.atom = None
        self.instance = win32api.GetModuleHandle(None)
        self.tip = "ClawSlip · 小票蟹"
        window = gui.WNDCLASS()
        window.hInstance = self.instance
        window.lpszClassName = CLASS
        window.lpfnWndProc = self.dispatch
        try:
            self.atom = gui.RegisterClass(window)
            self.hwnd = gui.CreateWindow(
                self.atom, "ClawSlip", 0, 0, 0, 0, 0, 0, 0, self.instance, None
            )
            self.icon = gui.LoadImage(
                0,
                str(BRAND / "web/favicon.ico"),
                wc.IMAGE_ICON,
                24,
                24,
                wc.LR_LOADFROMFILE,
            )
            self.install()
            self.timer = app.root.after(100, self.process)
        except gui.error:
            self.close()
            raise

    def install(self):
        flags = gui.NIF_ICON | gui.NIF_MESSAGE | gui.NIF_TIP
        gui.Shell_NotifyIcon(
            gui.NIM_ADD, (self.hwnd, 1, flags, NOTIFY, self.icon, self.tip)
        )

    def update(self, state):
        tip = "ClawSlip · " + state
        if tip != self.tip:
            self.tip = tip
            try:
                gui.Shell_NotifyIcon(
                    gui.NIM_MODIFY, (self.hwnd, 1, gui.NIF_TIP, 0, 0, tip)
                )
            except gui.error:
                self.app.restore()

    def menu(self):
        menu = gui.CreatePopupMenu()
        try:
            gui.AppendMenu(menu, wc.MF_STRING, 1, "打开 ClawSlip")
            gui.AppendMenu(
                menu, wc.MF_STRING, 2, "停止监听" if self.app.monitor else "开始监听"
            )
            if hasattr(self.app, "launch_at_login"):
                flags = wc.MF_STRING | (
                    wc.MF_CHECKED if self.app.launch_at_login.get() else 0
                )
                gui.AppendMenu(menu, flags, 4, "开机自启")
            gui.AppendMenu(menu, wc.MF_SEPARATOR, 0, "")
            gui.AppendMenu(menu, wc.MF_STRING, 3, "退出 ClawSlip")
            x, y = gui.GetCursorPos()
            with suppress(gui.error):
                gui.SetForegroundWindow(self.hwnd)
            action = gui.TrackPopupMenu(
                menu, wc.TPM_RETURNCMD | wc.TPM_RIGHTBUTTON, x, y, 0, self.hwnd, None
            )
            gui.PostMessage(self.hwnd, wc.WM_NULL, 0, 0)
            handlers = {
                1: self.app.restore,
                2: self.app.toggle_monitor,
                3: self.app.close,
                4: self.app.toggle_launch_at_login_from_tray,
            }
            if action in handlers:
                self.app.root.after_idle(handlers[action])
        finally:
            gui.DestroyMenu(menu)

    def process(self):
        self.timer = None
        try:
            while self.hwnd and self.pending:
                self.pending.popleft()()
        finally:
            if self.hwnd:
                self.timer = self.app.root.after(100, self.process)

    def dispatch(self, hwnd, msg, wparam, lparam):
        # Never re-enter Tcl while Tk is dispatching a native window message.
        if msg == self.restart:
            try:
                self.install()
            except gui.error:
                self.pending.append(self.app.restore)
        elif msg == RESTORE or (msg == NOTIFY and lparam == wc.WM_LBUTTONUP):
            self.pending.append(self.app.restore)
        elif msg == NOTIFY and lparam == wc.WM_RBUTTONUP:
            self.pending.append(self.menu)
        elif msg == wc.WM_CLOSE:
            self.pending.append(self.app.close)
        else:
            return gui.DefWindowProc(hwnd, msg, wparam, lparam)
        return 0

    def close(self):
        if self.timer:
            self.app.root.after_cancel(self.timer)
            self.timer = None
        if self.hwnd:
            with suppress(gui.error):
                gui.Shell_NotifyIcon(gui.NIM_DELETE, (self.hwnd, 1))
            gui.DestroyWindow(self.hwnd)
            self.hwnd = None
        if self.icon:
            gui.DestroyIcon(self.icon)
            self.icon = None
        if self.atom:
            gui.UnregisterClass(self.atom, self.instance)
            self.atom = None
