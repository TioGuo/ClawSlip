import os
import tempfile
import unittest
from datetime import datetime
from unittest.mock import patch

from PIL import Image

from clawslip.slip import BUNDLED_FONT, TYPES, font, lines, raster, render


class SlipTests(unittest.TestCase):
    def test_bundled_cjk_font_fallback(self):
        self.assertTrue(BUNDLED_FONT.exists())
        font.cache_clear()
        self.addCleanup(font.cache_clear)
        with tempfile.TemporaryDirectory() as empty, patch.dict(os.environ, WINDIR=empty):
            loaded = font(26)
            self.assertEqual(loaded.path, str(BUNDLED_FONT))
            image = render("done", "无系统字体时使用内置开源中文字体渲染。", "OpenClaw")
            self.assertEqual(image.width, 384)
            self.assertEqual(image.getextrema(), (0, 255))

    def test_punctuation_stays_with_last_character(self):
        rows = lines("发布包已生成，全部测试通过。", font(26), 352, 5)
        self.assertEqual(rows[-1], "过。")

    def test_reverse_rotates_entire_raster(self):
        now = datetime(2026, 12, 27, 9, 30)
        normal = render("note", "方向测试", now=now)
        reverse = render("note", "方向测试", now=now, orientation="reverse")
        self.assertEqual(reverse.size, normal.size)
        self.assertEqual(
            raster(reverse), raster(normal.transpose(Image.Transpose.ROTATE_180))
        )
        self.assertNotEqual(raster(normal), raster(reverse))

    def test_slips(self):
        for kind in TYPES:
            image = render(kind, "请确认是否部署到生产环境？", "Orca")
            self.assertEqual(image.width, 384)
            self.assertEqual(len(raster(image)), image.height * 48)
            self.assertEqual(image.getextrema(), (0, 255))

    def test_black_left(self):
        image = Image.new("1", (384, 1), 255)
        image.putpixel((0, 0), 0)
        self.assertEqual(raster(image), b"\x80" + bytes(47))

    def test_limit(self):
        rows = lines("测试" * 200, font(26), 352, 5)
        self.assertEqual(len(rows), 5)
        self.assertTrue(rows[-1].endswith("…"))
        self.assertTrue(all(font(26).getlength(row) <= 352 for row in rows))
        for message in ("   ", "a" * 501):
            with self.assertRaises(ValueError):
                render("error", message)
