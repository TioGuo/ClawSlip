"""Remote OpenClaw Gateway native Node client (role=node) for ClawSlip."""

from __future__ import annotations

import hashlib
import json
import re
import ssl
import threading
import time
import uuid
from contextlib import suppress

from websockets.exceptions import WebSocketException
from websockets.sync.client import connect as ws_connect

from . import __version__, service
from .openclaw_config import (
    DEFAULT_DISPLAY_NAME,
    DPAPI_PREFIX,
    LOCAL_SECRET_PREFIX,
    NODE_CLIENT_ID,
    NODE_CLIENT_MODE,
    PAIRING_PREFIX,
    _valid_identity,
    build_device_auth_payload,
    clear_config,
    config_path,
    decode_setup_code,
    generate_identity,
    load_config,
    normalize_gateway_url,
    normalize_tls_fingerprint,
    public_status,
    save_config,
    sign_device_auth_payload,
)
from .openclaw_invoke import (
    NODE_CAPS,
    NODE_COMMANDS,
    _parse_invoke_params,
    handle_invoke,
)

__all__ = [
    "DEFAULT_DISPLAY_NAME",
    "DPAPI_PREFIX",
    "LOCAL_SECRET_PREFIX",
    "NODE_CAPS",
    "NODE_CLIENT_ID",
    "NODE_CLIENT_MODE",
    "NODE_COMMANDS",
    "OPENCLAW_ERRORS",
    "PAIRING_PREFIX",
    "RECONNECT_DELAYS",
    "HandshakeError",
    "OpenClawNode",
    "build_device_auth_payload",
    "clear_config",
    "config_path",
    "decode_setup_code",
    "generate_identity",
    "handle_invoke",
    "load_config",
    "normalize_gateway_url",
    "normalize_tls_fingerprint",
    "pair_node",
    "public_status",
    "save_config",
    "sign_device_auth_payload",
]

RECONNECT_DELAYS = (2, 4, 8, 15, 30)
OPENCLAW_ERRORS = (*service.ERRORS, WebSocketException, ssl.SSLError, RuntimeError)

_PAIRING_RE = re.compile(
    r"not.?paired|pairing.?required|pending.?approval|device.?not.?approved",
    re.IGNORECASE,
)
_AUTH_RE = re.compile(
    r"unauthoriz|forbidden|invalid.?token|auth|token|not.?paired|pairing|401|403",
    re.IGNORECASE,
)


def _ssl_context(url: str, tls_fingerprint: str | None):
    if not url.startswith("wss://"):
        return None
    if tls_fingerprint:
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        return ctx
    return ssl.create_default_context()


def _verify_pinned_cert(ws, tls_fingerprint: str | None) -> None:
    if not tls_fingerprint:
        return
    sock = getattr(ws, "socket", None)
    if sock is None or not hasattr(sock, "getpeercert"):
        raise ssl.SSLError("无法获取对端 TLS 证书")
    cert_der = sock.getpeercert(binary_form=True)
    if not cert_der:
        raise ssl.SSLError("对端未提供 TLS 证书")
    actual = hashlib.sha256(cert_der).hexdigest()
    if actual != tls_fingerprint:
        raise ssl.SSLCertVerificationError("OpenClaw Gateway TLS 证书指纹不匹配")


def _extract_device_token(payload: object) -> str | None:
    if not isinstance(payload, dict):
        return None
    auth = payload.get("auth")
    if isinstance(auth, dict):
        token = auth.get("deviceToken")
        if isinstance(token, str) and token.strip():
            return token.strip()
    return None


def _format_handshake_error(raw: str, device_id: str) -> tuple[str, str]:
    if _PAIRING_RE.search(raw):
        short_id = device_id[:12]
        return (
            "pairing",
            f"等待云端批准设备（{short_id}…）：请在 OpenClaw 执行 openclaw devices approve 或在「设置 → 设备」同意接入",
        )
    if re.search(r"bootstrap|expired", raw, re.IGNORECASE):
        return ("error", f"设置码无效或已过期（{raw}）：请在 OpenClaw 重新生成设置码")
    return ("error", f"OpenClaw 握手失败：{raw}")


def _handshake(
    ws,
    cfg: dict,
    *,
    bootstrap_token: str | None = None,
    timeout: float = 15.0,
) -> dict:
    started = time.monotonic()
    nonce = ""
    signed_at_ms = int(time.time() * 1000)

    try:
        raw = ws.recv(timeout=min(1.5, timeout))
        frame = json.loads(raw) if isinstance(raw, str) else {}
        if frame.get("type") == "event" and frame.get("event") == "connect.challenge":
            payload = frame.get("payload") or {}
            if isinstance(payload.get("nonce"), str):
                nonce = payload["nonce"]
            if isinstance(payload.get("ts"), (int, float)):
                signed_at_ms = int(payload["ts"])
    except TimeoutError:
        pass
    except json.JSONDecodeError:
        pass

    auth: dict[str, str] = {}
    sig_token = ""
    if bootstrap_token:
        auth["bootstrapToken"] = bootstrap_token
        sig_token = bootstrap_token
    elif cfg.get("deviceToken"):
        auth["deviceToken"] = cfg["deviceToken"]
        sig_token = cfg["deviceToken"]
    elif cfg.get("token"):
        auth["token"] = cfg["token"]
        sig_token = cfg["token"]

    identity = cfg["identity"]
    payload_str = build_device_auth_payload(
        device_id=identity["deviceId"],
        signed_at_ms=signed_at_ms,
        token=sig_token,
        nonce=nonce,
    )
    signature = sign_device_auth_payload(identity["privateKeyPem"], payload_str)
    connect_id = f"clawslip-connect-{uuid.uuid4().hex[:12]}"
    frame = {
        "type": "req",
        "id": connect_id,
        "method": "connect",
        "params": {
            "minProtocol": 3,
            "maxProtocol": 4,
            "client": {
                "id": NODE_CLIENT_ID,
                "displayName": cfg.get("displayName") or DEFAULT_DISPLAY_NAME,
                "version": __version__,
                "platform": "windows",
                "deviceFamily": "windows",
                "mode": NODE_CLIENT_MODE,
            },
            "role": "node",
            "scopes": [],
            "caps": list(NODE_CAPS),
            "commands": list(NODE_COMMANDS),
            "device": {
                "id": identity["deviceId"],
                "publicKey": identity["publicKey"],
                "signature": signature,
                "signedAt": signed_at_ms,
                "nonce": nonce,
            },
            **({"auth": auth} if auth else {}),
        },
    }
    ws.send(json.dumps(frame, ensure_ascii=False))

    deadline = time.monotonic() + timeout
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("OpenClaw Node 握手超时")
        raw = ws.recv(timeout=remaining)
        if not isinstance(raw, str):
            continue
        try:
            reply = json.loads(raw)
        except json.JSONDecodeError:
            continue
        if reply.get("type") == "res" and reply.get("id") == connect_id:
            if reply.get("ok"):
                body = (
                    reply.get("payload")
                    if isinstance(reply.get("payload"), dict)
                    else {}
                )
                return {
                    "latencyMs": int((time.monotonic() - started) * 1000),
                    "protocol": body.get("protocol"),
                    "issuedDeviceToken": _extract_device_token(body),
                }
            err = reply.get("error")
            raw_msg = (
                err.get("message")
                if isinstance(err, dict) and isinstance(err.get("message"), str)
                else str(err or "Node 握手被拒绝")
            )
            state, friendly = _format_handshake_error(raw_msg, identity["deviceId"])
            raise HandshakeError(
                friendly, state=state, fatal=bool(_AUTH_RE.search(raw_msg))
            )


class HandshakeError(RuntimeError):
    def __init__(self, message: str, *, state: str = "error", fatal: bool = False):
        super().__init__(message)
        self.state = state
        self.fatal = fatal


def _candidate_urls(cfg: dict) -> list[str]:
    seen = [cfg["url"]]
    for item in cfg.get("urls") or ():
        if item not in seen:
            seen.append(item)
    return seen


def _candidate_url_for_attempt(cfg: dict, attempts: int) -> str:
    candidates = _candidate_urls(cfg)
    return candidates[attempts % len(candidates)]


def pair_node(
    *,
    setup_code: str | None = None,
    url: str | None = None,
    token: str | None = None,
    display_name: str | None = None,
    tls_fingerprint: str | None = None,
    allow_insecure: bool = False,
    timeout: float = 15.0,
    connect_fn=None,
) -> dict:
    """Pair this PC as a ClawSlip Node with a remote OpenClaw Gateway."""
    connect_fn = connect_fn or ws_connect
    existing = None
    with suppress(ValueError):
        existing = load_config()
    identity = (
        existing["identity"]
        if existing and _valid_identity(existing.get("identity"))
        else generate_identity()
    )

    bootstrap_token = None
    candidate_urls: list[str] = []
    if setup_code is not None:
        decoded = decode_setup_code(setup_code)
        target_url = decoded["url"]
        bootstrap_token = decoded["bootstrapToken"]
        candidate_urls = decoded.get("urls") or []
        fp = decoded.get("tlsFingerprint")
    elif url is not None:
        target_url = normalize_gateway_url(url)
        fp = normalize_tls_fingerprint(tls_fingerprint)
    else:
        raise ValueError("请提供 OpenClaw 设置码或 Gateway 地址")

    has_bootstrap = bool(bootstrap_token and bootstrap_token.strip())
    has_token = bool(token and token.strip())
    if (
        target_url.startswith("ws://")
        and (has_bootstrap or has_token)
        and not allow_insecure
    ):
        raise ValueError(
            "credential-bearing ws:// Gateway requires wss:// or explicit insecure opt-in"
        )

    name = (
        (display_name or (existing["displayName"] if existing else DEFAULT_DISPLAY_NAME))
        .strip()[:64]
        or DEFAULT_DISPLAY_NAME
    )
    cfg: dict = {
        "url": target_url,
        "identity": identity,
        "displayName": name,
    }
    if candidate_urls:
        cfg["urls"] = candidate_urls
    if fp:
        cfg["tlsFingerprint"] = fp
    if token and token.strip():
        cfg["token"] = token.strip()
    if allow_insecure:
        cfg["allowInsecure"] = True

    urls_to_try = _candidate_urls(cfg)
    last_error: Exception | None = None
    for candidate in urls_to_try:
        ssl_ctx = _ssl_context(candidate, fp)
        kwargs: dict = {"open_timeout": timeout, "max_size": 262144}
        if ssl_ctx is not None:
            kwargs["ssl"] = ssl_ctx
        try:
            with connect_fn(candidate, **kwargs) as ws:
                _verify_pinned_cert(ws, fp)
                hello = _handshake(
                    ws, cfg, bootstrap_token=bootstrap_token, timeout=timeout
                )
        except HandshakeError as exc:
            if exc.state == "pairing":
                cfg["url"] = candidate
                save_config(cfg)
                return {
                    **public_status(cfg),
                    "status": "pairing",
                    "detail": str(exc),
                }
            raise
        except OPENCLAW_ERRORS as exc:
            last_error = exc
            continue

        cfg["url"] = candidate
        if hello.get("issuedDeviceToken"):
            cfg["deviceToken"] = hello["issuedDeviceToken"]
            cfg.pop("token", None)
        save_config(cfg)
        return {
            **public_status(cfg),
            "status": "connected",
            "latencyMs": hello["latencyMs"],
        }

    raise ConnectionError(f"无法连接 OpenClaw Gateway：{last_error}")


class OpenClawNode:
    """Background persistent WebSocket Node session for remote OpenClaw."""

    def __init__(
        self,
        *,
        on_status=None,
        on_event=None,
        connect_fn=None,
        submit_fn=None,
        load_fn=None,
    ):
        self.on_status = on_status
        self.on_event = on_event
        self.connect_fn = connect_fn or ws_connect
        self.submit_fn = submit_fn or service.submit
        self.load_fn = load_fn or service.load
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._ws = None
        self._thread: threading.Thread | None = None
        self.state = "disconnected"
        self.detail = ""

    def _emit_status(self, state: str, detail: str = "") -> None:
        self.state = state
        self.detail = detail
        if self.on_status:
            self.on_status(state, detail)

    def _emit_event(self, record: dict) -> None:
        if self.on_event:
            self.on_event(record)

    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self) -> None:
        if self.is_running():
            return
        cfg = load_config()
        if cfg is None:
            raise ValueError("尚未配对远程 OpenClaw，请先输入设置码")
        self._stop.clear()
        self._thread = threading.Thread(
            target=self.run_forever, name="clawslip-openclaw-node", daemon=True
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        with self._lock:
            ws = self._ws
        if ws is not None:
            with suppress(Exception):
                ws.close()
        thread = self._thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=3.0)
        self._thread = None
        self._emit_status("disconnected", "已断开远程 OpenClaw")

    def _send_result(self, ws, req_id: str, node_id: str, response: dict) -> None:
        params: dict = {"id": req_id, "nodeId": node_id, "ok": response["ok"]}
        if response["ok"]:
            params["payloadJSON"] = json.dumps(
                response.get("payload") or {"ok": True}, ensure_ascii=False
            )
        else:
            params["error"] = response.get("error") or {
                "code": "ACTION_FAILED",
                "message": "命令执行失败",
            }
        frame = {
            "type": "req",
            "id": f"clawslip-res-{uuid.uuid4().hex[:12]}",
            "method": "node.invoke.result",
            "params": params,
        }
        ws.send(json.dumps(frame, ensure_ascii=False))

    def _handle_frame(self, ws, cfg: dict, frame: dict) -> None:
        if frame.get("type") != "event" or frame.get("event") != "node.invoke.request":
            return
        payload = frame.get("payload")
        if not isinstance(payload, dict):
            return
        req_id = payload.get("id")
        command = payload.get("command")
        if not isinstance(req_id, str) or not req_id.strip():
            return
        if not isinstance(command, str) or not command.strip():
            return
        node_id = (
            payload.get("nodeId").strip()
            if isinstance(payload.get("nodeId"), str) and payload["nodeId"].strip()
            else cfg["identity"]["deviceId"]
        )
        params = _parse_invoke_params(payload)
        response = handle_invoke(
            command.strip(),
            params,
            submit_fn=self.submit_fn,
            load_fn=self.load_fn,
        )
        self._send_result(ws, req_id.strip(), node_id, response)
        self._emit_event(
            {
                "command": command.strip(),
                "ok": response["ok"],
                "result": response.get("payload")
                if response["ok"]
                else response.get("error"),
            }
        )

    def run_forever(self) -> None:
        attempts = 0
        while not self._stop.is_set():
            try:
                cfg = load_config()
            except (*service.ERRORS, RuntimeError) as exc:
                self._emit_status("error", str(exc))
                return
            if cfg is None:
                self._emit_status("disconnected", "未配对远程 OpenClaw")
                return

            candidate = _candidate_url_for_attempt(cfg, attempts)
            self._emit_status("connecting", f"正在连接远程 OpenClaw：{candidate}")
            ssl_ctx = _ssl_context(candidate, cfg.get("tlsFingerprint"))
            kwargs: dict = {
                "open_timeout": 15.0,
                "ping_interval": 25.0,
                "ping_timeout": 15.0,
                "max_size": 262144,
            }
            if ssl_ctx is not None:
                kwargs["ssl"] = ssl_ctx

            fatal = False
            try:
                with self.connect_fn(candidate, **kwargs) as ws:
                    with self._lock:
                        self._ws = ws
                    try:
                        _verify_pinned_cert(ws, cfg.get("tlsFingerprint"))
                        hello = _handshake(ws, cfg, timeout=15.0)
                        changed_url = candidate != cfg["url"]
                        if changed_url:
                            cfg["url"] = candidate
                        if hello.get("issuedDeviceToken"):
                            cfg["deviceToken"] = hello["issuedDeviceToken"]
                            cfg.pop("token", None)
                            changed_url = True
                        if changed_url:
                            save_config(cfg)
                        attempts = 0
                        self._emit_status(
                            "connected", f"已在线 · {hello['latencyMs']}ms"
                        )
                        while not self._stop.is_set():
                            try:
                                raw = ws.recv(timeout=1.0)
                            except TimeoutError:
                                continue
                            if not isinstance(raw, str):
                                continue
                            try:
                                frame = json.loads(raw)
                            except json.JSONDecodeError:
                                continue
                            self._handle_frame(ws, cfg, frame)
                    finally:
                        with self._lock:
                            if self._ws is ws:
                                self._ws = None
            except HandshakeError as exc:
                fatal = exc.fatal
                self._emit_status(exc.state, str(exc))
            except OPENCLAW_ERRORS as exc:
                if not self._stop.is_set():
                    self._emit_status("error", f"远程连接中断：{exc}")

            if self._stop.is_set() or fatal:
                break
            delay = RECONNECT_DELAYS[min(attempts, len(RECONNECT_DELAYS) - 1)]
            attempts += 1
            self._emit_status("connecting", f"连接断开，{delay} 秒后重连…")
            if self._stop.wait(delay):
                break
