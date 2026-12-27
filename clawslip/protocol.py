"""P1 wire formats. One session per job, never retry a partial print."""

import struct
import time
import zlib

from .slip import raster

SEED = 0x35769521
PROTOCOLS = ("a5", "gen1", "gen2")
# Leave about 20 mm between the last row and the cutter on 200 dpi P1 printers.
TEAR_OFF_DOTS = 160


def u16(number):
    return struct.pack("<H", number)


def checksum(data, seed=SEED):
    return struct.pack("<I", zlib.crc32(data, seed))


def a5(cmd, data=b"", message_type=1):
    body = struct.pack(">HB", cmd, message_type) + u16(len(data)) + data
    return b"\xa5\x01" + u16(len(body)) + body + checksum(body) + b"\x5a"


def legacy(cmd, data, seed, index=0):
    return (
        bytes([2, cmd, index]) + u16(len(data)) + data + checksum(data, seed) + b"\x03"
    )


def value(body):
    fields = {}
    while body:
        if len(body) < 3:
            raise OSError("P1 返回字段不完整")
        key, length = struct.unpack_from("<BH", body)
        if key in fields or length > len(body) - 3:
            raise OSError("P1 返回字段异常")
        fields[key] = body[3 : 3 + length]
        body = body[3 + length :]
    if 1 not in fields:
        raise OSError("P1 未确认命令")
    return fields[1]


class Session:
    def __init__(self, link, protocol):
        if protocol not in PROTOCOLS:
            raise ValueError("未知 P1 协议")
        self.link = link
        self.protocol = protocol
        self.buffer = bytearray()
        self.seed = SEED

    def take(self, count, deadline):
        while len(self.buffer) < count:
            left = deadline - time.monotonic()
            if left <= 0:
                raise TimeoutError("等待 P1 应答超时")
            block = self.link.read(left)
            if not block:
                raise ConnectionError("P1 已断开")
            self.buffer.extend(block)
        data = bytes(self.buffer[:count])
        del self.buffer[:count]
        return data

    def response(self, cmd, timeout=5):
        deadline = time.monotonic() + timeout
        modern = self.protocol == "a5"
        while True:
            if self.take(1, deadline) != (b"\xa5" if modern else b"\x02"):
                continue
            header = self.take(3 if modern else 4, deadline)
            size = int.from_bytes(header[-2:], "little")
            if size > 4096 or (modern and (size < 5 or header[0] > 1)):
                raise OSError("P1 帧头异常")
            body = self.take(size, deadline)
            tail = self.take(5, deadline)
            if modern:
                if tail != checksum(body) + b"\x5a" or body[3:5] != u16(size - 5):
                    raise OSError("A5 应答校验失败")
                if body[:3] == struct.pack(">HB", cmd, 2):
                    return value(body[5:])
            else:
                seeds = (self.seed, SEED) if cmd == 24 else (self.seed,)
                if not any(tail == checksum(body, s) + b"\x03" for s in seeds):
                    raise OSError("旧版应答校验失败")
                if header[0] == cmd:
                    return body

    def request(self, cmd, data=b"", *, query=False, timeout=5):
        if self.protocol == "a5":
            self.link.write(a5(cmd, data))
        else:
            self.link.write(legacy(cmd, data, self.seed))
        reply = self.response(cmd, timeout)
        if not query and reply not in (b"", b"\0"):
            raise OSError(f"P1 拒绝命令 {cmd:04X}")
        return reply

    def connect(self):
        if self.protocol != "a5":
            new_seed = 0 if self.protocol == "gen2" else 0x06B8EF59
            self.link.write(legacy(24, struct.pack("<I", new_seed ^ SEED), self.seed))
            self.seed = new_seed
            if self.response(24) not in (b"", b"\0"):
                raise OSError("P1 初始化失败")
            return self.protocol
        if self.link.usb:
            self.link.write(bytes.fromhex("badcfe00c00300000a00"))
            time.sleep(0.25)
        version = self.request(0x0115, query=True)
        if not version or not version.isascii():
            raise OSError("未知固件")
        return "A5 " + version.decode("ascii")

    def print_slip(self, paper):
        bitmap = raster(paper)
        if self.protocol != "a5":
            self.request(44, b"\0")
            for i in range(0, len(bitmap), 1008):
                self.link.write(legacy(0, bitmap[i : i + 1008], self.seed, i // 1008))
                time.sleep(0.05)
            self.request(26, u16(TEAR_OFF_DOTS), timeout=20)
            return
        maximum = self.request(0x0114, query=True)
        size = min(960, (int.from_bytes(maximum, "little") - 26) // 48 * 48)
        if len(maximum) != 2 or size < 48:
            raise OSError("P1 包长无效")
        if self.request(0x050C, query=True) != b"\x01":
            raise OSError("请合上纸仓盖")
        if self.request(0x050D, query=True) != b"\x01":
            raise OSError("请检查热敏纸")
        self.request(0x0511, bytes([60]))
        self.request(0x0520, bytes(2))
        self.request(0x0519)
        for order, start in enumerate(range(0, len(bitmap), size), 1):
            block = bitmap[start : start + size]
            header = struct.pack(
                "<HHBHHBH", order, len(block) + 8, 1, 48, 0, 0, len(block)
            )
            self.request(0x051B, header + block, timeout=15)
        self.request(0x051A, timeout=30)
        self.request(0x0516, u16(TEAR_OFF_DOTS))
