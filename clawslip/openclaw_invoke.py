"""OpenClaw node command handlers (system.notify, clawslip.print, clawslip.status)."""

from __future__ import annotations

import json

from . import __version__, service
from .slip import ORIENTATIONS, TYPES

NODE_CAPS = ("clawslip", "system")
NODE_COMMANDS = ("system.notify", "clawslip.print", "clawslip.status")

_NOTIFY_KIND_RULES = (
    ("error", ("error", "fail", "failed", "报错", "失败", "错误", "异常")),
    ("approval", ("approval", "approve", "confirm", "审批", "批准", "确认")),
    ("question", ("question", "ask", "提问", "问题", "询问", "需要回答")),
    ("waiting", ("waiting", "wait", "blocked", "等待", "暂停", "阻塞")),
    ("done", ("done", "complete", "completed", "finished", "success", "完成", "成功")),
)
_GENERIC_NOTIFY_TITLES = {
    "openclaw",
    "clawslip",
    "clawslip p1",
    "notification",
    "通知",
    "便签",
    *{k.lower() for k in TYPES},
    *{v.lower() for v in TYPES.values()},
}


def _infer_notify_kind(title: str, priority: str) -> str:
    lowered = title.lower()
    for kind, keywords in _NOTIFY_KIND_RULES:
        if any(word in lowered for word in keywords):
            return kind
    if priority.lower() == "timesensitive":
        return "waiting"
    return "note"


def _parse_notify_params(params: dict) -> tuple[str, str, str, str | None, bool]:
    title = params.get("title").strip() if isinstance(params.get("title"), str) else ""
    body = params.get("body").strip() if isinstance(params.get("body"), str) else ""
    if not body and isinstance(params.get("message"), str):
        body = params["message"].strip()
    if not title and not body:
        raise ValueError("通知内容不能为空")

    raw_kind = params.get("kind")
    if isinstance(raw_kind, str) and raw_kind.strip():
        kind = raw_kind.strip()
        if kind not in TYPES:
            raise ValueError(f"kind 必须为 {', '.join(TYPES)}")
    else:
        priority = (
            params.get("priority").strip()
            if isinstance(params.get("priority"), str)
            else ""
        )
        kind = _infer_notify_kind(title, priority)

    raw_agent = params.get("agent")
    agent = (
        raw_agent.strip()[:64]
        if isinstance(raw_agent, str) and raw_agent.strip()
        else "OpenClaw"
    )
    orientation = params.get("orientation")
    if orientation is not None and orientation not in ORIENTATIONS:
        raise ValueError("orientation 必须为 normal 或 reverse")

    if title and body:
        message = body if title.lower() in _GENERIC_NOTIFY_TITLES else f"{title}：{body}"
    else:
        message = body or title
    if len(message) > 500:
        message = message[:499] + "…"
    return kind, message, agent, orientation, bool(params.get("preview", False))


def _submit_remote_slip(
    kind: str,
    message: str,
    agent: str,
    *,
    orientation: str | None = None,
    preview_only: bool = False,
    submit_fn,
) -> dict:
    output = None
    if preview_only:
        service.home().mkdir(parents=True, exist_ok=True)
        output = service.home() / "latest.png"
    try:
        receipt = submit_fn(
            kind, message, agent, output=output, orientation=orientation
        )
    except service.ERRORS as exc:
        return {
            "ok": False,
            "error": {"code": "PRINT_FAILED", "message": str(exc)},
        }
    payload = {"status": receipt["status"], "kind": kind, "agent": agent}
    if "firmware" in receipt:
        payload["firmware"] = receipt["firmware"]
    return {"ok": True, "payload": payload}


def handle_invoke(command: str, params: object, *, submit_fn=None, load_fn=None) -> dict:
    load_fn = load_fn or service.load
    submit_fn = submit_fn or service.submit

    if command == "clawslip.status":
        local = load_fn()
        device = local["device"]
        mode = "preview" if device == "preview" else device.split(":", 1)[0]
        return {
            "ok": True,
            "payload": {
                "configured": device != "preview",
                "mode": mode,
                "protocol": local["protocol"],
                "orientation": local["orientation"],
                "version": __version__,
            },
        }

    if command == "system.notify":
        if not isinstance(params, dict):
            return {
                "ok": False,
                "error": {"code": "INVALID_PARAMS", "message": "参数必须是 JSON 对象"},
            }
        try:
            kind, message, agent, orientation, preview_only = _parse_notify_params(
                params
            )
        except ValueError as exc:
            return {
                "ok": False,
                "error": {"code": "INVALID_PARAMS", "message": str(exc)},
            }
        return _submit_remote_slip(
            kind,
            message,
            agent,
            orientation=orientation,
            preview_only=preview_only,
            submit_fn=submit_fn,
        )

    if command == "clawslip.print":
        if not isinstance(params, dict):
            return {
                "ok": False,
                "error": {"code": "INVALID_PARAMS", "message": "参数必须是 JSON 对象"},
            }
        kind = params.get("kind")
        message = params.get("message")
        agent = params.get("agent")
        if agent is None or (isinstance(agent, str) and not agent.strip()):
            agent = "OpenClaw"
        orientation = params.get("orientation")
        preview_only = bool(params.get("preview", False))

        if kind not in TYPES:
            return {
                "ok": False,
                "error": {
                    "code": "INVALID_PARAMS",
                    "message": f"kind 必须为 {', '.join(TYPES)}",
                },
            }
        if orientation is not None and orientation not in ORIENTATIONS:
            return {
                "ok": False,
                "error": {
                    "code": "INVALID_PARAMS",
                    "message": "orientation 必须为 normal 或 reverse",
                },
            }
        return _submit_remote_slip(
            kind,
            message,
            agent,
            orientation=orientation,
            preview_only=preview_only,
            submit_fn=submit_fn,
        )

    return {
        "ok": False,
        "error": {"code": "UNKNOWN_COMMAND", "message": f"不支持的节点命令: {command}"},
    }


def _parse_invoke_params(payload: dict) -> dict:
    raw_json = payload.get("paramsJSON")
    if isinstance(raw_json, str) and raw_json.strip():
        try:
            parsed = json.loads(raw_json)
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            return {}
    raw_params = payload.get("params")
    return raw_params if isinstance(raw_params, dict) else {}
