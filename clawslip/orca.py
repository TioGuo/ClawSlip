"""Observe Orca transitions in one folder or across local workspaces."""

import json
import os
import shutil
import subprocess
import time
from pathlib import Path
from threading import Event

from .service import submit

STATES = {"working", "waiting", "blocked", "done", "interrupted", "error"}
INTERRUPTED_OUTCOMES = {"cancellation", "cancelled", "canceled", "interrupted", "aborted"}
INTERRUPTED_STATUSES = {"interrupted", "cancelled", "canceled", "aborted"}
ERROR_OUTCOMES = {"error", "failure", "failed"}


def _is_primary_session(agent):
    """Keep primary user and bot main chats, and ignore child/subagent sessions."""
    if agent.get("parentPaneKey"):
        return False
    if agent.get("parentAgentId") or agent.get("parentSessionId"):
        return False
    if agent.get("isSubagent") is True or agent.get("subagent") is True:
        return False
    if str(agent.get("kind") or "").lower() in {"subagent", "worker"}:
        return False
    return not (agent.get("bot") and agent.get("botHome") is not True)


def _session_detail(agent):
    main = agent.get("mainAgent") if isinstance(agent.get("mainAgent"), dict) else {}
    activity = agent.get("activity") if isinstance(agent.get("activity"), dict) else {}
    return {
        "interrupted": agent.get("interrupted") is True,
        "outcome": str(main.get("outcome") or agent.get("outcome") or "").strip().lower(),
        "activity_status": str(activity.get("status") or "").strip().lower(),
    }


def _effective_state(state, agent, meta=None):
    if state != "done":
        return state
    merged = _session_detail(agent)
    if meta:
        merged["interrupted"] = merged["interrupted"] or meta.get("interrupted") is True
        merged["outcome"] = merged["outcome"] or meta.get("outcome", "")
        merged["activity_status"] = merged["activity_status"] or meta.get("activity_status", "")
    if (
        merged["interrupted"]
        or merged["outcome"] in INTERRUPTED_OUTCOMES
        or merged["activity_status"] in INTERRUPTED_STATUSES
    ):
        return "interrupted"
    if merged["outcome"] in ERROR_OUTCOMES:
        return "error"
    return "done"


def _worktree_metadata(cli):
    """Read worktree metadata for child filtering and turn interruption status."""
    try:
        result = subprocess.run(
            [cli, "worktree", "ps", "--json"],
            check=False,
            capture_output=True,
            timeout=12,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        if result.returncode:
            return set(), set(), {}
        payload = json.loads(result.stdout).get("result", {})
    except (OSError, subprocess.TimeoutExpired, ValueError, TypeError):
        return set(), set(), {}

    ignored_worktrees = set()
    ignored_sessions = set()
    session_meta = {}
    for worktree in payload.get("worktrees", []):
        worktree_id = worktree.get("worktreeId")
        is_child_worktree = bool(
            worktree.get("parentWorktreeId")
            or worktree.get("parent")
            or (worktree.get("bot") and worktree.get("botHome") is not True)
        )
        if is_child_worktree and worktree_id:
            ignored_worktrees.add(worktree_id)
        for agent in worktree.get("agents", []):
            session = agent.get("orcaSessionId")
            if agent.get("parentPaneKey"):
                if session:
                    ignored_sessions.add(session)
            elif session:
                session_meta[session] = _session_detail(agent)
    return ignored_worktrees, ignored_sessions, session_meta


def snapshot(folder=None):
    cli = os.environ.get("ORCA_CLI_COMMAND") or shutil.which(
        "orca.exe", path=os.environ["PATH"]
    )
    if not cli:
        raise OSError("未找到 Orca CLI")
    args = [cli, "agent", "list", "--environment", "local", "--json"]
    if folder is not None:
        args.extend(["--worktree", "path:" + str(Path(folder).resolve())])
    try:
        result = subprocess.run(
            args,
            check=False,
            capture_output=True,
            timeout=12,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
    except subprocess.TimeoutExpired as exc:
        raise TimeoutError("Orca 查询超时") from exc
    if result.returncode:
        raise OSError("Orca 查询失败，请确认工作区已打开且路径唯一")
    payload = json.loads(result.stdout).get("result", {})
    if payload.get("truncated"):
        raise OSError("Orca 会话列表不完整，请指定单个工作区")
    agents = payload.get("agents")
    if not isinstance(agents, list):
        raise TypeError("Orca 没有返回任务列表")
    ignored_worktrees, ignored_sessions, session_meta = _worktree_metadata(cli)
    sessions = {}
    for agent in agents:
        workspace = agent.get("worktreeId")
        session = agent.get("orcaSessionId")
        state = agent.get("state")
        if not session or state not in STATES:
            continue
        if (
            not _is_primary_session(agent)
            or workspace in ignored_worktrees
            or session in ignored_sessions
        ):
            continue
        if folder is None and (agent.get("hostId") != "local" or not workspace):
            continue
        effective = _effective_state(state, agent, session_meta.get(session))
        name = agent.get("workspace") or ""
        repo = agent.get("repo") or ""
        if folder is not None:
            name = Path(folder).name
        elif repo and name not in ("", "main", "master", repo):
            name = f"{repo} / {name}"
        else:
            name = repo or name
        sessions[workspace, session] = (effective, (name or "Orca")[:32])
    return sessions


class Monitor:
    def __init__(self, folder=None):
        self.folder = Path(folder).resolve() if folder is not None else None
        self.previous = {}
        self.workspace_count = 0
        self.stopped = Event()
        self.query_failed = False

    def stop(self):
        self.stopped.set()

    def poll(self):
        if self.stopped.is_set():
            return
        self.query_failed = True
        current = snapshot(self.folder)
        self.query_failed = False
        previous, self.previous = self.previous, current
        self.workspace_count = len({key[0] for key in current})
        for key, (state, name) in current.items():
            if self.stopped.is_set():
                return
            old = previous.get(key, (None, ""))[0]
            if old is None or old == state:
                continue
            if state == "done":
                receipt = submit("done", f"{name} 本轮已结束，请查看结果。", "Orca")
                receipt["event"] = "done"
                yield receipt
            elif state == "error":
                receipt = submit("error", f"{name} 本轮报错，请返回会话检查。", "Orca")
                receipt["event"] = "error"
                yield receipt
            elif state in ("blocked", "waiting") and old not in ("blocked", "waiting"):
                receipt = submit("waiting", f"{name} 需要你处理，请返回会话。", "Orca")
                receipt["event"] = "waiting"
                yield receipt


def watch(folder):
    monitor = Monitor(folder)
    while True:
        for receipt in monitor.poll():
            print(json.dumps(receipt, ensure_ascii=False), flush=True)
        time.sleep(5)
