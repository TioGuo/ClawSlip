"""Optional Windows per-user launch-at-login helper (HKCU Run registry key)."""

from __future__ import annotations

import os
import sys
from pathlib import Path

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
APP_NAME = "ClawSlip"


def _winreg():
    if os.name != "nt":
        return None
    import winreg

    return winreg


def startup_command(
    *, executable: str | None = None, frozen: bool | None = None
) -> str:
    exe = Path(executable or sys.executable).resolve()
    is_frozen = bool(getattr(sys, "frozen", False)) if frozen is None else frozen
    if is_frozen:
        return f'"{exe}" --background'
    pythonw = exe.with_name("pythonw.exe")
    launcher = pythonw if pythonw.exists() else exe
    return f'"{launcher}" -m clawslip.desktop --background'


def is_enabled() -> bool:
    reg = _winreg()
    if reg is None:
        return False
    try:
        with reg.OpenKey(reg.HKEY_CURRENT_USER, RUN_KEY, 0, reg.KEY_READ) as key:
            value, _kind = reg.QueryValueEx(key, APP_NAME)
            return isinstance(value, str) and bool(value.strip())
    except FileNotFoundError:
        return False
    except OSError:
        return False


def set_enabled(enabled: bool, *, command: str | None = None) -> bool:
    reg = _winreg()
    if reg is None:
        raise OSError("仅 Windows 支持开机自启设置")
    with reg.CreateKeyEx(
        reg.HKEY_CURRENT_USER, RUN_KEY, 0, reg.KEY_SET_VALUE
    ) as key:
        if enabled:
            reg.SetValueEx(key, APP_NAME, 0, reg.REG_SZ, command or startup_command())
            return True
        try:
            reg.DeleteValue(key, APP_NAME)
        except FileNotFoundError:
            pass
        return False
