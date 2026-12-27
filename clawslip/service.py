import json
import os
import re
import tempfile
from pathlib import Path

import pywintypes

from .devices import exclusive
from .protocol import PROTOCOLS, Session
from .slip import ORIENTATIONS, render

ERRORS = (OSError, ValueError, TypeError, pywintypes.error)


def home():
    return Path(
        os.environ.get("CLAWSLIP_HOME") or Path(os.environ["LOCALAPPDATA"]) / "ClawSlip"
    )


def settings(device="preview", protocol="a5", orientation="normal"):
    if orientation not in ORIENTATIONS:
        raise ValueError("未知打印方向")
    if (
        not re.fullmatch(r"preview|(?:bt|usb):[0-9A-Fa-f]{12}", device)
        or protocol not in PROTOCOLS
    ):
        raise ValueError("设备或协议无效，请重新选择")
    return {"device": device, "protocol": protocol, "orientation": orientation}


def load():
    try:
        return settings(**json.loads((home() / "config.json").read_text("utf-8")))
    except FileNotFoundError:
        return settings()


def save(device, protocol, orientation=None):
    if orientation is None:
        orientation = load()["orientation"]
    config = settings(device, protocol, orientation)
    home().mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", dir=home(), delete=False) as f:
        json.dump(config, f)
    os.replace(f.name, home() / "config.json")
    return config


def execute(config, paper=None):
    target = config["device"]
    if target == "preview":
        raise ValueError("请先选择 USB 或蓝牙打印机")
    with exclusive(target) as link:
        session = Session(link, config["protocol"])
        firmware = session.connect()
        if paper is not None:
            session.print_slip(paper)
        return {
            "status": "sent" if paper is not None else "connected",
            "firmware": firmware,
        }


def connect(device, protocol="auto", *, remember=False):
    """Negotiate without printing. Reopen the transport between handshakes."""
    if device == "preview":
        raise ValueError("请先选择 USB 或蓝牙打印机")
    choices = ("gen2", "a5") if protocol == "auto" else (protocol,)
    for candidate in choices:
        config = settings(device, candidate, load()["orientation"])
        with exclusive(device) as link:
            try:
                firmware = Session(link, candidate).connect()
            except OSError:
                if candidate == choices[-1]:
                    raise
                continue
        if remember:
            save(**config)
        return {
            **config,
            "status": "connected",
            "firmware": firmware,
            "saved": remember,
        }


def submit(kind, message, agent="Agent", output=None, config=None, *, orientation=None):
    config = config or load()
    paper = render(
        kind,
        message,
        agent,
        orientation=orientation or config.get("orientation", "normal"),
    )
    if output is None:
        if config["device"] != "preview":
            return execute(config, paper)
        home().mkdir(parents=True, exist_ok=True)
        output = home() / "latest.png"
    path = Path(output).resolve()
    if path.suffix.lower() != ".png":
        raise ValueError("预览路径须以 .png 结尾")
    paper.save(path)
    return {"status": "preview", "path": str(path)}
