import argparse
import json
import sys

from clawslip import service
from clawslip.devices import discover, scan
from clawslip.orca import watch
from clawslip.protocol import PROTOCOLS
from clawslip.slip import ORIENTATIONS, TYPES


def parser():
    app = argparse.ArgumentParser(prog="clawslip", description="ClawSlip · 小票蟹")
    sub = app.add_subparsers(dest="action", required=True)
    sub.add_parser("devices", help="列出 USB 和蓝牙缓存设备")
    sub.add_parser("scan", help="主动搜索附近的蓝牙打印机并列出 USB 设备")
    connect = sub.add_parser("connect", help="连接指定的打印机并检测协议，不打印")
    connect.add_argument("device", help="scan 列出的设备 ID")
    connect.add_argument("--protocol", choices=("auto", *PROTOCOLS), default="auto")
    connect.add_argument("--save", action="store_true", help="仅连接成功时设为默认")
    sub.add_parser("status", help="查看配置，不访问打印机")
    monitor = sub.add_parser("watch-orca", help="监听 Orca 工作区")
    target = monitor.add_mutually_exclusive_group()
    target.add_argument("folder", nargs="?", default=".")
    target.add_argument("--auto", action="store_true", help="自动识别全部本机工作区")
    sub.add_parser("probe", help="仅建立连接，不打印")
    config = sub.add_parser("config", help="保存设备与协议")
    config.add_argument("device", help="preview 或 devices 列出的设备 ID")
    config.add_argument("--protocol", choices=PROTOCOLS, default="a5")
    send = sub.add_parser("send", help="发送事件")
    send.add_argument("kind", choices=TYPES)
    send.add_argument("message")
    send.add_argument("--agent", default="Agent")
    hook = sub.add_parser("event", help="从标准输入读取一条 UTF-8 JSON 事件")
    for command in (config, send, hook):
        command.add_argument(
            "--orientation", choices=ORIENTATIONS, help="normal 正向，reverse 旋转 180°"
        )
    for command in (send, hook):
        command.add_argument("--preview", metavar="FILE.png", help="仅保存预览")
    return app


def run(args):
    if args.action == "watch-orca":
        return watch(None if args.auto else args.folder)
    if args.action == "devices":
        return {"devices": discover()}
    if args.action == "scan":
        return {"devices": scan()}
    if args.action == "connect":
        return service.connect(args.device, args.protocol, remember=args.save)
    if args.action == "status":
        return service.load()
    if args.action == "probe":
        return service.execute(service.load())
    if args.action == "config":
        return service.save(args.device, args.protocol, args.orientation)
    if args.action == "event":
        raw = sys.stdin.buffer.read(8193)
        if len(raw) > 8192:
            raise ValueError("事件超过 8 KiB")
        obj = json.loads(raw.decode("utf-8-sig"))
        if (
            not isinstance(obj, dict)
            or not {"kind", "message"} <= obj.keys()
            or obj.keys() - {"kind", "message", "agent"}
        ):
            raise ValueError("事件需要 kind、message，可选 agent")
        return service.submit(
            obj["kind"],
            obj["message"],
            obj.get("agent", "Agent"),
            args.preview,
            orientation=args.orientation,
        )
    return service.submit(
        args.kind, args.message, args.agent, args.preview, orientation=args.orientation
    )


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    args = parser().parse_args()
    try:
        result = run(args)
    except KeyboardInterrupt:
        return 130
    except service.ERRORS as exc:
        print(json.dumps({"status": "error", "error": str(exc)}, ensure_ascii=False))
        return 1
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
