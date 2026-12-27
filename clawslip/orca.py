"""Observe status transitions in one explicitly selected local workspace."""

import json
import os
import shutil
import subprocess
import time
from pathlib import Path

from .service import submit

STATES = {"working", "waiting", "blocked", "done"}


def snapshot(folder):
    cli = os.environ.get("ORCA_CLI_COMMAND") or shutil.which(
        "orca.exe", path=os.environ["PATH"]
    )
    if not cli:
        raise OSError("未找到 Orca CLI")
    try:
        result = subprocess.run(
            [
                cli,
                "agent",
                "list",
                "--environment",
                "local",
                "--worktree",
                "path:" + str(Path(folder).resolve()),
                "--json",
            ],
            check=False,
            capture_output=True,
            timeout=12,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
    except subprocess.TimeoutExpired as exc:
        raise TimeoutError("Orca 查询超时") from exc
    if result.returncode:
        raise OSError("Orca 查询失败，请确认工作区已打开且路径唯一")
    agents = json.loads(result.stdout).get("result", {}).get("agents")
    if not isinstance(agents, list):
        raise TypeError("Orca 没有返回任务列表")
    return {
        a["orcaSessionId"]: a["state"]
        for a in agents
        if a.get("orcaSessionId") and a.get("state") in STATES
    }


class Monitor:
    def __init__(self, folder):
        self.folder = Path(folder).resolve()
        self.previous = {}

    def poll(self):
        current = snapshot(self.folder)
        previous, self.previous = self.previous, current
        for key, state in current.items():
            old = previous.get(key)
            if old is None or old == state:
                continue
            if state == "done":
                yield submit(
                    "done", f"{self.folder.name} 本轮已结束，请查看结果。", "Orca"
                )
            elif state in ("blocked", "waiting") and old not in ("blocked", "waiting"):
                yield submit(
                    "waiting", f"{self.folder.name} 需要你处理，请返回会话。", "Orca"
                )


def watch(folder):
    monitor = Monitor(folder)
    while True:
        for receipt in monitor.poll():
            print(json.dumps(receipt, ensure_ascii=False), flush=True)
        time.sleep(5)
