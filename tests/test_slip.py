import unittest

from PIL import Image

from clawslip.slip import TYPES, font, lines, raster, render


class SlipTests(unittest.TestCase):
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
