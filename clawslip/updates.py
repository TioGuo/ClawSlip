"""Check GitHub Releases for newer ClawSlip versions without auto-downloading."""

from __future__ import annotations

import json
import re
import urllib.request

from . import __version__

REPO_URL = "https://github.com/TioGuo/ClawSlip"
RELEASES_PAGE = f"{REPO_URL}/releases/latest"
RELEASES_API = "https://api.github.com/repos/TioGuo/ClawSlip/releases/latest"
UPDATE_ERRORS = (OSError, ValueError, TypeError)
_ALLOWED_PREFIX = f"{REPO_URL}/"


def parse_version(raw: str) -> tuple[int, ...]:
    if not isinstance(raw, str):
        return ()
    cleaned = raw.strip().lstrip("vV")
    core = cleaned.split("-", 1)[0].split("+", 1)[0]
    parts = re.findall(r"\d+", core)
    return tuple(int(item) for item in parts[:4])


def is_newer(latest: str, current: str = __version__) -> bool:
    latest_parts = parse_version(latest)
    current_parts = parse_version(current)
    if not latest_parts or not current_parts:
        return False
    width = max(len(latest_parts), len(current_parts))
    left = latest_parts + (0,) * (width - len(latest_parts))
    right = current_parts + (0,) * (width - len(current_parts))
    return left > right


def check_latest(
    *, current: str = __version__, timeout: float = 6.0, opener=None
) -> dict:
    request = urllib.request.Request(
        RELEASES_API,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": f"ClawSlip/{current}",
        },
    )
    fetch = opener or urllib.request.urlopen
    with fetch(request, timeout=timeout) as response:
        payload = json.loads(response.read().decode("utf-8"))
    if not isinstance(payload, dict):
        raise TypeError("更新检查返回格式无效")
    tag = str(payload.get("tag_name") or "").strip()
    if not parse_version(tag):
        raise ValueError("未获取到有效版本号")
    raw_url = str(payload.get("html_url") or "").strip()
    url = raw_url if raw_url.startswith(_ALLOWED_PREFIX) else RELEASES_PAGE
    return {
        "current": current,
        "latest": tag.lstrip("vV"),
        "tag": tag,
        "hasUpdate": is_newer(tag, current),
        "url": url,
    }
