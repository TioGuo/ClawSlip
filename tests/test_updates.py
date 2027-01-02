import io
import json
import unittest

from clawslip import updates


class _FakeResponse:
    def __init__(self, body: dict):
        self._buf = io.BytesIO(json.dumps(body).encode("utf-8"))

    def read(self):
        return self._buf.read()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class UpdatesTests(unittest.TestCase):
    def test_version_comparison(self):
        self.assertEqual(updates.parse_version("v0.9.0"), (0, 9, 0))
        self.assertTrue(updates.is_newer("v0.9.1", "0.9.0"))
        self.assertTrue(updates.is_newer("v1.0.0", "0.9.9"))
        self.assertFalse(updates.is_newer("v0.9.0", "0.9.0"))
        self.assertFalse(updates.is_newer("v0.8.9", "0.9.0"))
        self.assertFalse(updates.is_newer("invalid", "0.9.0"))

    def test_check_latest_detects_update_and_sanitizes_url(self):
        def fake_open(_req, timeout=0):
            return _FakeResponse(
                {
                    "tag_name": "v0.10.0",
                    "html_url": "https://github.com/TioGuo/ClawSlip/releases/tag/v0.10.0",
                }
            )

        info = updates.check_latest(current="0.9.0", opener=fake_open)
        self.assertTrue(info["hasUpdate"])
        self.assertEqual(info["latest"], "0.10.0")
        self.assertEqual(info["tag"], "v0.10.0")
        self.assertEqual(
            info["url"], "https://github.com/TioGuo/ClawSlip/releases/tag/v0.10.0"
        )

        # Untrusted redirect URLs fall back to the official GitHub releases page.
        def fake_evil(_req, timeout=0):
            return _FakeResponse(
                {"tag_name": "v0.9.0", "html_url": "https://evil.example/fake"}
            )

        safe = updates.check_latest(current="0.9.0", opener=fake_evil)
        self.assertFalse(safe["hasUpdate"])
        self.assertEqual(safe["url"], updates.RELEASES_PAGE)
