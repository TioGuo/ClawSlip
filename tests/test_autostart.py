import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from clawslip import autostart


class _FakeKey:
    def __init__(self, store):
        self.store = store

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class _FakeWinReg:
    HKEY_CURRENT_USER = object()
    KEY_READ = 1
    KEY_SET_VALUE = 2
    REG_SZ = 1

    def __init__(self):
        self.values = {}

    def OpenKey(self, _hive, _subkey, _reserved, _access):
        return _FakeKey(self.values)

    def CreateKeyEx(self, _hive, _subkey, _reserved, _access):
        return _FakeKey(self.values)

    def QueryValueEx(self, key, name):
        if name not in key.store:
            raise FileNotFoundError(name)
        return key.store[name], self.REG_SZ

    def SetValueEx(self, key, name, _reserved, _kind, value):
        key.store[name] = value

    def DeleteValue(self, key, name):
        if name not in key.store:
            raise FileNotFoundError(name)
        del key.store[name]


class AutoStartTests(unittest.TestCase):
    def test_startup_command_for_frozen_and_source(self):
        frozen_cmd = autostart.startup_command(
            executable=r"C:\Apps\ClawSlip-Desktop.exe", frozen=True
        )
        self.assertEqual(frozen_cmd, '"C:\\Apps\\ClawSlip-Desktop.exe" --background')

        with tempfile.TemporaryDirectory() as tmp:
            py = Path(tmp) / "python.exe"
            py.write_text("", encoding="utf-8")
            cmd_py = autostart.startup_command(executable=str(py), frozen=False)
            self.assertEqual(cmd_py, f'"{py.resolve()}" -m clawslip.desktop --background')

            pyw = Path(tmp) / "pythonw.exe"
            pyw.write_text("", encoding="utf-8")
            cmd_pyw = autostart.startup_command(executable=str(py), frozen=False)
            self.assertEqual(
                cmd_pyw, f'"{pyw.resolve()}" -m clawslip.desktop --background'
            )

    def test_enable_disable_round_trip(self):
        fake = _FakeWinReg()
        with patch.object(autostart, "_winreg", return_value=fake):
            self.assertFalse(autostart.is_enabled())
            self.assertTrue(
                autostart.set_enabled(True, command='"C:\\ClawSlip-Desktop.exe" --background')
            )
            self.assertTrue(autostart.is_enabled())
            self.assertEqual(
                fake.values[autostart.APP_NAME],
                '"C:\\ClawSlip-Desktop.exe" --background',
            )
            self.assertFalse(autostart.set_enabled(False))
            self.assertFalse(autostart.is_enabled())
            # Disabling again when already absent stays idempotent.
            self.assertFalse(autostart.set_enabled(False))
