import os
import re
from datetime import datetime
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

BRAND = Path(__file__).resolve().parents[1] / "assets/brand/clawslip"
FONTS = Path(__file__).resolve().parents[1] / "assets/fonts"
BUNDLED_FONT = FONTS / "wqy-microhei.ttc"
WIDTH = 384
ORIENTATIONS = ("normal", "reverse")
TYPES = {
    "done": "任务完成",
    "approval": "等待审批",
    "question": "需要回答",
    "error": "任务报错",
    "note": "主动打印",
    "waiting": "等待处理",
}


def _font_candidates(bold=False):
    folder = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
    return (
        folder / ("msyhbd.ttc" if bold else "msyh.ttc"),
        folder / "simhei.ttf",
        Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"),
        BUNDLED_FONT,
    )


@lru_cache
def font(size, bold=False):
    for path in _font_candidates(bold):
        if path.exists():
            return ImageFont.truetype(str(path), size)
    raise OSError("未找到中文字体，请安装微软雅黑或使用包含内置字体的完整发布包")


def lines(text, face, width, limit):
    result, row = [], ""
    for ch in " ".join(text.split()):
        if face.getlength(row + ch) > width:
            if len(result) == limit - 1:
                while row and face.getlength(row + "…") > width:
                    row = row[:-1]
                row += "…"
                break
            tail = re.search(r"[a-zA-Z0-9_-]+$", row)
            if ch in "。，！？、；：）》」】" and len(row) > 1:
                # Move the last character with its punctuation to the next line.
                result.append(row[:-1].rstrip())
                row = row[-1]
            elif tail and tail.start() and ch.isascii() and ch.isalnum():
                result.append(row[: tail.start()].rstrip())
                row = tail.group()
            else:
                result.append(row.rstrip())
                row = ""
        row = (row + ch).lstrip()
    if row:
        result.append(row)
    return result


def render(kind, message, agent="Agent", now=None, *, orientation="normal"):
    if orientation not in ORIENTATIONS:
        raise ValueError("未知打印方向")
    if kind not in TYPES or not isinstance(message, str) or not message.strip():
        raise ValueError("请选择事件并填写小票内容")
    if not isinstance(agent, str) or not agent.strip():
        raise ValueError("请填写来源")
    if len(message) > 500 or len(agent) > 64:
        raise ValueError("正文最多 500 字，来源最多 64 字")
    body = lines(message, font(26), 352, 5)
    paper = Image.new("L", (WIDTH, 212 + 37 * len(body)), 255)
    with Image.open(BRAND / "p1/clawslip-header-384.png") as header:
        paper.paste(header, (0, 0))
    pen = ImageDraw.Draw(paper)
    pen.rounded_rectangle((14, 108, 138, 150), 6, fill=0)
    pen.text((76, 128), TYPES[kind], 255, font(26, True), anchor="mm")
    source = lines(agent, font(21, True), 214, 1)[0]
    pen.text((368, 129), source, 0, font(21, True), anchor="rm")
    for index, row in enumerate(body):
        pen.text((16, 181 + index * 37), row, 0, font(26), anchor="lm")
    y = paper.height - 42
    for x in range(16, 368, 12):
        pen.line((x, y, x + 5, y), 0, 2)
    pen.text((16, y + 20), "P1   /   " + kind.upper(), 0, font(16, True), anchor="lm")
    pen.text(
        (368, y + 20),
        (now or datetime.now()).strftime("%Y-%m-%d  %H:%M"),
        0,
        font(17),
        anchor="rm",
    )
    mono = paper.point(lambda value: 255 if value >= 155 else 0, mode="1")
    if orientation == "reverse":
        return mono.transpose(Image.Transpose.ROTATE_180)
    return mono


def raster(paper):
    if paper.width != WIDTH or paper.mode != "1":
        raise ValueError("P1 需要 384 点单色图")
    # Pillow uses white=1, the P1 thermal head uses black=1.
    return paper.tobytes().translate(bytes(reversed(range(256))))
