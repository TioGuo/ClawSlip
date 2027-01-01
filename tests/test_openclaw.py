import base64
import hashlib
import json
import os
import tempfile
import threading
import unittest
from contextlib import suppress
from pathlib import Path
from unittest.mock import patch

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from PIL import Image
from websockets.exceptions import WebSocketException
from websockets.sync.server import serve

from clawslip import openclaw
from clawslip.__main__ import parser, run


def make_setup_code(payload: dict, *, prefix: str = "oc-pair://") -> str:
    raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    token = base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")
    return prefix + token


class OpenClawUnitTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = patch.dict(os.environ, CLAWSLIP_HOME=tmp.name)
        env.start()
        self.addCleanup(env.stop)
        self.home = Path(tmp.name)

    def test_decode_setup_code_variants(self):
        fp = "AA:BB:" + "cc" * 30
        code = make_setup_code(
            {
                "url": "https://gw.example.com/ws/",
                "urls": ["https://gw.example.com/ws/", "ws://10.0.0.2:18789"],
                "bootstrapToken": "boot-123",
                "expiresAtMs": 2_000_000,
                "tlsFingerprint": "sha256:" + fp,
            }
        )
        decoded = openclaw.decode_setup_code(code, now_ms=1_000_000)
        self.assertEqual(decoded["url"], "wss://gw.example.com/ws")
        self.assertEqual(
            decoded["urls"], ["wss://gw.example.com/ws", "ws://10.0.0.2:18789"]
        )
        self.assertEqual(decoded["bootstrapToken"], "boot-123")
        self.assertEqual(decoded["tlsFingerprint"], "aabb" + "cc" * 30)

        # Raw base64url without prefix and raw JSON also work.
        plain = make_setup_code(
            {"url": "http://127.0.0.1:18789", "bootstrapToken": "b2"}, prefix=""
        )
        self.assertEqual(
            openclaw.decode_setup_code(plain)["url"], "ws://127.0.0.1:18789"
        )
        raw_json = json.dumps({"url": "wss://host.test", "bootstrapToken": "b3"})
        self.assertEqual(
            openclaw.decode_setup_code(raw_json)["url"], "wss://host.test"
        )

        # Reject expired and credential-bearing URLs.
        with self.assertRaises(ValueError):
            openclaw.decode_setup_code(code, now_ms=2_000_000)
        with self.assertRaises(ValueError):
            openclaw.decode_setup_code(
                make_setup_code(
                    {"url": "wss://user:pass@gw.example.com", "bootstrapToken": "x"}
                )
            )

    def test_ed25519_identity_and_signature(self):
        ident = openclaw.generate_identity()
        raw_pub = base64.urlsafe_b64decode(ident["publicKey"] + "==")
        self.assertEqual(len(raw_pub), 32)
        self.assertEqual(ident["deviceId"], hashlib.sha256(raw_pub).hexdigest())

        payload = openclaw.build_device_auth_payload(
            device_id=ident["deviceId"],
            signed_at_ms=1700000000000,
            token="tok-abc",
            nonce="nonce-1",
        )
        sig_b64 = openclaw.sign_device_auth_payload(ident["privateKeyPem"], payload)
        sig = base64.urlsafe_b64decode(sig_b64 + "=" * (-len(sig_b64) % 4))
        Ed25519PublicKey.from_public_bytes(raw_pub).verify(sig, payload.encode("utf-8"))

    def test_credentials_are_protected_and_ws_requires_explicit_opt_in(self):
        identity = openclaw.generate_identity()
        with self.assertRaises(ValueError):
            openclaw.save_config(
                {
                    "url": "ws://gateway.example.test",
                    "identity": identity,
                    "token": "gateway-secret",
                }
            )

        openclaw.save_config(
            {
                "url": "wss://gateway.example.test",
                "identity": identity,
                "token": "gateway-secret",
                "deviceToken": "device-secret",
            }
        )
        raw = (self.home / "openclaw.json").read_text("utf-8")
        self.assertNotIn("gateway-secret", raw)
        self.assertNotIn("device-secret", raw)
        self.assertNotIn("BEGIN PRIVATE KEY", raw)
        loaded = openclaw.load_config()
        self.assertEqual(loaded["token"], "gateway-secret")
        self.assertEqual(loaded["deviceToken"], "device-secret")
        self.assertEqual(loaded["identity"]["privateKeyPem"], identity["privateKeyPem"])

        with self.assertRaises(ValueError):
            openclaw.pair_node(url="ws://gateway.example.test", token="gateway-secret")

    def test_saved_gateway_urls_rotate_for_reconnect(self):
        cfg = {
            "url": "wss://primary.example.test",
            "urls": ["wss://primary.example.test", "wss://backup.example.test"],
        }
        self.assertEqual(openclaw._candidate_url_for_attempt(cfg, 0), cfg["url"])
        self.assertEqual(
            openclaw._candidate_url_for_attempt(cfg, 1), "wss://backup.example.test"
        )
        self.assertEqual(openclaw._candidate_url_for_attempt(cfg, 2), cfg["url"])

    @patch("clawslip.openclaw.load_config", side_effect=RuntimeError("DPAPI unavailable"))
    def test_node_reports_config_decryption_failure(self, _load):
        statuses = []
        node = openclaw.OpenClawNode(on_status=lambda state, detail: statuses.append((state, detail)))
        node.run_forever()
        self.assertEqual(node.state, "error")
        self.assertIn("DPAPI unavailable", statuses[-1][1])

    def test_handle_invoke_sanitizes_status_and_print(self):
        res_status = openclaw.handle_invoke(
            "clawslip.status",
            {},
            load_fn=lambda: {
                "device": "bt:001122334455",
                "protocol": "gen2",
                "orientation": "reverse",
            },
        )
        self.assertTrue(res_status["ok"])
        self.assertEqual(res_status["payload"]["mode"], "bt")
        self.assertTrue(res_status["payload"]["configured"])
        self.assertNotIn("001122334455", json.dumps(res_status))

        # Preview print creates 384px PNG in home without leaking local path.
        res_print = openclaw.handle_invoke(
            "clawslip.print",
            {
                "kind": "approval",
                "message": "远程任务需要审批，请回到 OpenClaw 确认。",
                "agent": "OpenClaw",
                "preview": True,
                "output": "C:/evil/outside.png",
            },
        )
        self.assertTrue(res_print["ok"])
        self.assertEqual(res_print["payload"]["status"], "preview")
        self.assertNotIn("path", res_print["payload"])
        latest = self.home / "latest.png"
        self.assertTrue(latest.exists())
        with Image.open(latest) as img:
            self.assertEqual(img.width, 384)

        # Unknown command and invalid kind are rejected cleanly.
        unknown = openclaw.handle_invoke("system.run", {"cmd": "whoami"})
        self.assertFalse(unknown["ok"])
        self.assertEqual(unknown["error"]["code"], "UNKNOWN_COMMAND")

        bad_kind = openclaw.handle_invoke("clawslip.print", {"kind": "shell", "message": "hi"})
        self.assertFalse(bad_kind["ok"])
        self.assertEqual(bad_kind["error"]["code"], "INVALID_PARAMS")

    def test_handle_invoke_system_notify_maps_to_slip(self):
        calls = []

        def fake_submit(kind, message, agent, output=None, orientation=None):
            calls.append((kind, message, agent, output, orientation))
            return {"status": "preview"}

        res_done = openclaw.handle_invoke(
            "system.notify",
            {"title": "任务完成", "body": "编译和打包已结束。"},
            submit_fn=fake_submit,
        )
        self.assertTrue(res_done["ok"])
        self.assertEqual(res_done["payload"]["kind"], "done")
        self.assertEqual(calls[-1][:3], ("done", "编译和打包已结束。", "OpenClaw"))

        res_named = openclaw.handle_invoke(
            "system.notify",
            {"title": "部署失败", "body": "端口 8080 被占用。"},
            submit_fn=fake_submit,
        )
        self.assertTrue(res_named["ok"])
        self.assertEqual(res_named["payload"]["kind"], "error")
        self.assertEqual(calls[-1][:3], ("error", "部署失败：端口 8080 被占用。", "OpenClaw"))

        res_urgent = openclaw.handle_invoke(
            "system.notify",
            {"body": "请确认是否合并分支。", "priority": "timeSensitive"},
            submit_fn=fake_submit,
        )
        self.assertTrue(res_urgent["ok"])
        self.assertEqual(res_urgent["payload"]["kind"], "waiting")

        res_long = openclaw.handle_invoke(
            "system.notify",
            {"body": "A" * 600, "preview": True},
            submit_fn=fake_submit,
        )
        self.assertTrue(res_long["ok"])
        self.assertEqual(len(calls[-1][1]), 500)
        self.assertTrue(calls[-1][1].endswith("…"))
        self.assertEqual(calls[-1][3], self.home / "latest.png")

        empty = openclaw.handle_invoke("system.notify", {"title": "  ", "body": ""})
        self.assertFalse(empty["ok"])
        self.assertEqual(empty["error"]["code"], "INVALID_PARAMS")

    def test_pair_and_live_node_invoke_over_websocket(self):
        received = {"connect": None, "results": []}
        done_event = threading.Event()

        def handler(ws):
            ws.send(
                json.dumps(
                    {
                        "type": "event",
                        "event": "connect.challenge",
                        "payload": {"nonce": "n-42", "ts": 1700000000123},
                    }
                )
            )
            req = json.loads(ws.recv())
            received["connect"] = req
            params = req["params"]
            device = params["device"]
            auth = params.get("auth") or {}
            token = auth.get("bootstrapToken") or auth.get("deviceToken") or ""
            signed = openclaw.build_device_auth_payload(
                device_id=device["id"],
                signed_at_ms=device["signedAt"],
                token=token,
                nonce=device["nonce"],
            )
            raw_pub = base64.urlsafe_b64decode(
                device["publicKey"] + "=" * (-len(device["publicKey"]) % 4)
            )
            sig = base64.urlsafe_b64decode(
                device["signature"] + "=" * (-len(device["signature"]) % 4)
            )
            Ed25519PublicKey.from_public_bytes(raw_pub).verify(
                sig, signed.encode("utf-8")
            )

            if auth.get("bootstrapToken") == "boot-secret":
                ws.send(
                    json.dumps(
                        {
                            "type": "res",
                            "id": req["id"],
                            "ok": True,
                            "payload": {
                                "protocol": 3,
                                "auth": {"deviceToken": "dev-token-999"},
                            },
                        }
                    )
                )
                return

            if auth.get("deviceToken") == "dev-token-999":
                ws.send(
                    json.dumps(
                        {
                            "type": "res",
                            "id": req["id"],
                            "ok": True,
                            "payload": {"protocol": 3},
                        }
                    )
                )
                ws.send(
                    json.dumps(
                        {
                            "type": "event",
                            "event": "node.invoke.request",
                            "payload": {
                                "id": "inv-1",
                                "nodeId": device["id"],
                                "command": "clawslip.status",
                                "paramsJSON": "{}",
                            },
                        }
                    )
                )
                received["results"].append(json.loads(ws.recv()))
                ws.send(
                    json.dumps(
                        {
                            "type": "event",
                            "event": "node.invoke.request",
                            "payload": {
                                "id": "inv-2",
                                "nodeId": device["id"],
                                "command": "clawslip.print",
                                "paramsJSON": json.dumps(
                                    {
                                        "kind": "done",
                                        "message": "远程任务已完成。",
                                        "agent": "OpenClaw",
                                    }
                                ),
                            },
                        }
                    )
                )
                received["results"].append(json.loads(ws.recv()))
                ws.send(
                    json.dumps(
                        {
                            "type": "event",
                            "event": "node.invoke.request",
                            "payload": {
                                "id": "inv-3",
                                "nodeId": device["id"],
                                "command": "system.notify",
                                "paramsJSON": json.dumps(
                                    {
                                        "title": "Build Done",
                                        "body": "原生通知直接出纸。",
                                    }
                                ),
                            },
                        }
                    )
                )
                received["results"].append(json.loads(ws.recv()))
                done_event.set()
                with suppress(OSError, WebSocketException):
                    ws.recv(timeout=2.0)

        with serve(handler, "127.0.0.1", 0) as server:
            port = server.socket.getsockname()[1]
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            self.addCleanup(server.shutdown)

            code = make_setup_code(
                {"url": f"ws://127.0.0.1:{port}", "bootstrapToken": "boot-secret"}
            )
            paired = run(
                parser().parse_args(["openclaw", "pair", code, "--allow-insecure"])
            )
            self.assertEqual(paired["status"], "connected")
            self.assertTrue(paired["paired"])
            self.assertNotIn("dev-token-999", json.dumps(paired))
            self.assertNotIn("boot-secret", (self.home / "openclaw.json").read_text("utf-8"))

            status = run(parser().parse_args(["openclaw", "status"]))
            self.assertTrue(status["configured"])
            self.assertTrue(status["paired"])
            self.assertNotIn("privateKeyPem", json.dumps(status))

            events = []
            node = openclaw.OpenClawNode(on_event=events.append)
            node.start()
            self.addCleanup(node.stop)
            self.assertTrue(done_event.wait(timeout=5.0))
            node.stop()

            self.assertEqual(len(received["results"]), 3)
            self.assertIn("system.notify", received["connect"]["params"]["commands"])
            self.assertIn("system", received["connect"]["params"]["caps"])
            self.assertEqual(received["results"][0]["method"], "node.invoke.result")
            self.assertTrue(received["results"][0]["params"]["ok"])
            self.assertTrue(received["results"][1]["params"]["ok"])
            self.assertTrue(received["results"][2]["params"]["ok"])
            print_payload = json.loads(received["results"][1]["params"]["payloadJSON"])
            self.assertEqual(print_payload["status"], "preview")
            notify_payload = json.loads(received["results"][2]["params"]["payloadJSON"])
            self.assertEqual(notify_payload["kind"], "done")
            self.assertEqual(notify_payload["status"], "preview")
            self.assertTrue((self.home / "latest.png").exists())
            self.assertEqual(len(events), 3)

            cleared = run(parser().parse_args(["openclaw", "clear"]))
            self.assertTrue(cleared["cleared"])
            self.assertFalse(run(parser().parse_args(["openclaw", "status"]))["configured"])

    def test_pairing_pending_preserves_identity(self):
        def handler(ws):
            ws.send(
                json.dumps(
                    {
                        "type": "event",
                        "event": "connect.challenge",
                        "payload": {"nonce": "n-1", "ts": 1700000000000},
                    }
                )
            )
            req = json.loads(ws.recv())
            ws.send(
                json.dumps(
                    {
                        "type": "res",
                        "id": req["id"],
                        "ok": False,
                        "error": {"code": "NOT_PAIRED", "message": "pairing required"},
                    }
                )
            )

        with serve(handler, "127.0.0.1", 0) as server:
            port = server.socket.getsockname()[1]
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            self.addCleanup(server.shutdown)

            res = openclaw.pair_node(
                url=f"ws://127.0.0.1:{port}", token="gw-tok", allow_insecure=True
            )
            self.assertEqual(res["status"], "pairing")
            self.assertFalse(res["paired"])
            saved = openclaw.load_config()
            self.assertEqual(saved["identity"]["deviceId"], res["deviceId"])
            self.assertEqual(saved["token"], "gw-tok")
