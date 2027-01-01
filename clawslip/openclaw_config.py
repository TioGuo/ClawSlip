"""OpenClaw setup code parsing, Ed25519 identity, and DPAPI-protected storage."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import tempfile
import time
from contextlib import suppress
from urllib.parse import urlsplit

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from . import service

NODE_CLIENT_ID = "node-host"
NODE_CLIENT_MODE = "node"
DEFAULT_DISPLAY_NAME = "ClawSlip P1"
PAIRING_PREFIX = "oc-pair://"
DPAPI_PREFIX = "dpapi:v1:"
LOCAL_SECRET_PREFIX = "local:v1:"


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
            raise RuntimeError(
                "Windows DPAPI is unavailable; refusing to store credentials"
            ) from exc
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
            _description, raw = win32crypt.CryptUnprotectData(
                protected, None, None, None, 0
            )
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
    if (
        url.startswith("ws://")
        and (device_token or gateway_token)
        and not allow_insecure
    ):
        raise ValueError(
            "credential-bearing ws:// Gateway requires wss:// or explicit insecure opt-in"
        )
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
    device_token = (
        cfg.get("deviceToken") if isinstance(cfg.get("deviceToken"), str) else None
    )
    if (
        url.startswith("ws://")
        and (gateway_token or device_token)
        and not allow_insecure
    ):
        raise ValueError(
            "credential-bearing ws:// Gateway requires wss:// or explicit insecure opt-in"
        )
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
