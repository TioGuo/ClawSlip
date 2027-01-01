"""Remote OpenClaw Gateway native Node client (role=node) for ClawSlip."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import ssl
import tempfile
import threading
import time
import uuid
from contextlib import suppress
from urllib.parse import urlsplit

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from websockets.exceptions import WebSocketException
from websockets.sync.client import connect as ws_connect

from . import __version__, service
from .slip import ORIENTATIONS, TYPES

NODE_CLIENT_ID = "node-host"
NODE_CLIENT_MODE = "node"
NODE_CAPS = ("clawslip", "system")
NODE_COMMANDS = ("system.notify", "clawslip.print", "clawslip.status")
DEFAULT_DISPLAY_NAME = "ClawSlip P1"
PAIRING_PREFIX = "oc-pair://"
DPAPI_PREFIX = "dpapi:v1:"
LOCAL_SECRET_PREFIX = "local:v1:"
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


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64_decode_text(text: str) -> str:
    normalized = text.replace("-", "+").replace("_", "/")
    pad = (4 - len(normalized) % 4) % 4
    return base64.b64decode(normalized + "=" * pad).decode("utf-8")


def normalize_gateway_url(raw: str) -> str:
    text = raw.strip() if isinstance(raw, str) else ""
    if not text:
        raise ValueError("Gateway 地址不能为空")
    parts = urlsplit(text)
    if parts.username or parts.password:
        raise ValueError("Gateway 地址不支持嵌入用户名或密码")
    scheme = parts.scheme.lower()
    if scheme == "http":
        scheme = "ws"
    elif scheme == "https":
        scheme = "wss"
    if scheme not in ("ws", "wss") or not parts.hostname:
        raise ValueError("Gateway 地址须为 ws:// 或 wss://")
    host = f"[{parts.hostname}]" if ":" in parts.hostname else parts.hostname
    port = f":{parts.port}" if parts.port else ""
    path = "" if parts.path in ("", "/") else parts.path.rstrip("/")
    return f"{scheme}://{host}{port}{path}"


def normalize_tls_fingerprint(raw: str | None) -> str | None:
    if raw is None:
        return None
    if not isinstance(raw, str):
        raise TypeError("TLS 指纹格式无效")
    cleaned = raw.strip().lower()
    if not cleaned:
        return None
    for prefix in ("sha256:", "sha-256:"):
        if cleaned.startswith(prefix):
            cleaned = cleaned[len(prefix) :]
            break
    cleaned = cleaned.replace(":", "").replace(" ", "")
    if not re.fullmatch(r"[0-9a-f]{64}", cleaned):
        raise ValueError("TLS 指纹须为 64 位 SHA-256 十六进制字符串")
    return cleaned


def decode_setup_code(
    text: str, *, now_ms: int | None = None, allow_expired: bool = False
) -> dict:
    compact = "".join(text.split()) if isinstance(text, str) else ""
    if not compact:
        raise ValueError("请粘贴 OpenClaw 设置码")
    if compact.startswith("{"):
        try:
            data = json.loads(compact)
        except json.JSONDecodeError as exc:
            raise ValueError("设置码 JSON 格式无效，请重新复制") from exc
    else:
        body = (
            compact[len(PAIRING_PREFIX) :]
            if compact.lower().startswith(PAIRING_PREFIX)
            else compact
        )
        if not body or not re.fullmatch(r"[A-Za-z0-9+/_=-]+", body):
            raise ValueError("设置码包含非法字符，请重新从 OpenClaw 复制")
        try:
            data = json.loads(_b64_decode_text(body))
        except (ValueError, UnicodeDecodeError) as exc:
            raise ValueError("无法解码设置码，请确认粘贴完整") from exc
    if not isinstance(data, dict):
        raise TypeError("设置码内容无效")

    url = normalize_gateway_url(data.get("url", ""))
    bootstrap = data.get("bootstrapToken")
    if not isinstance(bootstrap, str) or not bootstrap.strip():
        raise ValueError("设置码缺少 bootstrapToken，请在 OpenClaw 重新生成")
    result: dict = {"url": url, "bootstrapToken": bootstrap.strip()}

    raw_urls = data.get("urls")
    if isinstance(raw_urls, list) and raw_urls:
        candidates = []
        for item in raw_urls:
            if isinstance(item, str):
                with suppress(ValueError):
                    normalized = normalize_gateway_url(item)
                    if normalized not in candidates:
                        candidates.append(normalized)
        if candidates:
            result["urls"] = candidates

    expires = data.get("expiresAtMs")
    if isinstance(expires, int) and not isinstance(expires, bool) and expires >= 0:
        result["expiresAtMs"] = expires
        current_ms = int(time.time() * 1000) if now_ms is None else now_ms
        if not allow_expired and expires <= current_ms:
            raise ValueError("设置码已过期，请在 OpenClaw 重新生成")

    fingerprint = normalize_tls_fingerprint(data.get("tlsFingerprint"))
    if fingerprint:
        result["tlsFingerprint"] = fingerprint
    return result


def generate_identity() -> dict:
    private_key = Ed25519PrivateKey.generate()
    raw_pub = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    private_pem = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode("ascii")
    return {
        "deviceId": hashlib.sha256(raw_pub).hexdigest(),
        "publicKey": _b64url_encode(raw_pub),
        "privateKeyPem": private_pem,
    }


def _valid_identity(value: object) -> bool:
    return (
        isinstance(value, dict)
        and isinstance(value.get("deviceId"), str)
        and len(value["deviceId"]) >= 32
        and isinstance(value.get("publicKey"), str)
        and len(value["publicKey"]) >= 32
        and isinstance(value.get("privateKeyPem"), str)
        and "BEGIN PRIVATE KEY" in value["privateKeyPem"]
    )


def build_device_auth_payload(
    *,
    device_id: str,
    signed_at_ms: int,
    token: str | None,
    nonce: str,
    client_id: str = NODE_CLIENT_ID,
    client_mode: str = NODE_CLIENT_MODE,
    role: str = "node",
    scopes: tuple[str, ...] = (),
) -> str:
    return "|".join(
        [
            "v2",
            device_id,
            client_id,
            client_mode,
            role,
            ",".join(scopes),
            str(signed_at_ms),
            token or "",
            nonce,
        ]
    )


def sign_device_auth_payload(private_key_pem: str, payload: str) -> str:
    key = serialization.load_pem_private_key(
        private_key_pem.encode("ascii"), password=None
    )
    if not isinstance(key, Ed25519PrivateKey):
        raise TypeError("设备私钥不是有效的 Ed25519 密钥")
    return _b64url_encode(key.sign(payload.encode("utf-8")))


def config_path():
    return service.home() / "openclaw.json"


def _protect_secret(value: str) -> str:
    if not isinstance(value, str):
        raise TypeError("secret must be text")
    raw = value.encode("utf-8")
    if os.name == "nt":
        try:
            import win32crypt

            protected = win32crypt.CryptProtectData(
                raw, "ClawSlip OpenClaw credential", None, None, None, 0
            )
        except Exception as exc:
            raise RuntimeError("Windows DPAPI is unavailable; refusing to store credentials") from exc
        return DPAPI_PREFIX + base64.b64encode(protected).decode("ascii")
    return LOCAL_SECRET_PREFIX + value


def _unprotect_secret(value: str) -> str:
    if not isinstance(value, str):
        raise TypeError("secret must be text")
    if value.startswith(DPAPI_PREFIX):
        if os.name != "nt":
            raise RuntimeError("DPAPI credential cannot be opened on this platform")
        try:
            import win32crypt

            protected = base64.b64decode(value[len(DPAPI_PREFIX) :], validate=True)
            _description, raw = win32crypt.CryptUnprotectData(protected, None, None, None, 0)
            return raw.decode("utf-8")
        except Exception as exc:
            raise RuntimeError("无法解密 OpenClaw 凭据，请重新配对") from exc
    if value.startswith(LOCAL_SECRET_PREFIX):
        return value[len(LOCAL_SECRET_PREFIX) :]
    return value


def _decode_identity(raw: object) -> object:
    if not isinstance(raw, dict):
        return raw
    identity = dict(raw)
    private_key = identity.get("privateKeyPem")
    if isinstance(private_key, str):
        identity["privateKeyPem"] = _unprotect_secret(private_key)
    return identity


def _harden_config_file(path) -> None:
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def load_config() -> dict | None:
    path = config_path()
    try:
        raw = json.loads(path.read_text("utf-8"))
    except FileNotFoundError:
        return None
    if not isinstance(raw, dict):
        raise TypeError("OpenClaw 配置文件已损坏")
    url = normalize_gateway_url(raw.get("url", ""))
    identity = _decode_identity(raw.get("identity"))
    if not _valid_identity(identity):
        raise ValueError("OpenClaw 设备身份无效，请重新配对")
    allow_insecure = raw.get("allowInsecure") is True
    device_token = (
        _unprotect_secret(raw["deviceToken"])
        if isinstance(raw.get("deviceToken"), str) and raw["deviceToken"].strip()
        else None
    )
    gateway_token = (
        _unprotect_secret(raw["token"])
        if isinstance(raw.get("token"), str) and raw["token"].strip()
        else None
    )
    if url.startswith("ws://") and (device_token or gateway_token) and not allow_insecure:
        raise ValueError("credential-bearing ws:// Gateway requires wss:// or explicit insecure opt-in")
    cfg: dict = {
        "url": url,
        "identity": identity,
        "displayName": (raw.get("displayName") or DEFAULT_DISPLAY_NAME).strip()[:64]
        or DEFAULT_DISPLAY_NAME,
    }
    if device_token:
        cfg["deviceToken"] = device_token.strip()
    if gateway_token:
        cfg["token"] = gateway_token.strip()
    if allow_insecure:
        cfg["allowInsecure"] = True
    fp = normalize_tls_fingerprint(raw.get("tlsFingerprint"))
    if fp:
        cfg["tlsFingerprint"] = fp
    if isinstance(raw.get("urls"), list):
        urls = []
        for item in raw["urls"]:
            if isinstance(item, str):
                with suppress(ValueError):
                    norm = normalize_gateway_url(item)
                    if norm not in urls:
                        urls.append(norm)
        if urls:
            cfg["urls"] = urls
    return cfg


def save_config(cfg: dict) -> dict:
    url = normalize_gateway_url(cfg["url"])
    identity = cfg.get("identity")
    if not _valid_identity(identity):
        raise ValueError("设备身份无效")
    allow_insecure = cfg.get("allowInsecure") is True
    gateway_token = cfg.get("token") if isinstance(cfg.get("token"), str) else None
    device_token = cfg.get("deviceToken") if isinstance(cfg.get("deviceToken"), str) else None
    if url.startswith("ws://") and (gateway_token or device_token) and not allow_insecure:
        raise ValueError("credential-bearing ws:// Gateway requires wss:// or explicit insecure opt-in")
    protected_identity = dict(identity)
    protected_identity["privateKeyPem"] = _protect_secret(identity["privateKeyPem"])
    clean: dict = {
        "url": url,
        "identity": protected_identity,
        "displayName": (cfg.get("displayName") or DEFAULT_DISPLAY_NAME).strip()[:64]
        or DEFAULT_DISPLAY_NAME,
    }
    if device_token and device_token.strip():
        clean["deviceToken"] = _protect_secret(device_token.strip())
    if gateway_token and gateway_token.strip():
        clean["token"] = _protect_secret(gateway_token.strip())
    if allow_insecure:
        clean["allowInsecure"] = True
    fp = normalize_tls_fingerprint(cfg.get("tlsFingerprint"))
    if fp:
        clean["tlsFingerprint"] = fp
    if isinstance(cfg.get("urls"), list) and cfg["urls"]:
        clean["urls"] = [normalize_gateway_url(u) for u in cfg["urls"]]
    service.home().mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=service.home(), delete=False
    ) as f:
        json.dump(clean, f, ensure_ascii=False, indent=2)
    os.replace(f.name, config_path())
    _harden_config_file(config_path())
    return clean


def clear_config() -> bool:
    path = config_path()
    if path.exists():
        path.unlink()
        return True
    return False


def public_status(cfg: dict | None = None) -> dict:
    if cfg is None:
        cfg = load_config()
    if cfg is None:
        return {"configured": False, "paired": False}
    info = {
        "configured": True,
        "url": cfg["url"],
        "deviceId": cfg["identity"]["deviceId"],
        "displayName": cfg["displayName"],
        "paired": bool(cfg.get("deviceToken")),
        "hasToken": bool(cfg.get("token")),
    }
    if cfg.get("tlsFingerprint"):
        info["tlsFingerprint"] = cfg["tlsFingerprint"]
    return info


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
                body = reply.get("payload") if isinstance(reply.get("payload"), dict) else {}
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
            raise HandshakeError(friendly, state=state, fatal=bool(_AUTH_RE.search(raw_msg)))


class HandshakeError(RuntimeError):
    def __init__(self, message: str, *, state: str = "error", fatal: bool = False):
        super().__init__(message)
        self.state = state
        self.fatal = fatal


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
    if target_url.startswith("ws://") and (has_bootstrap or has_token) and not allow_insecure:
        raise ValueError("credential-bearing ws:// Gateway requires wss:// or explicit insecure opt-in")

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
