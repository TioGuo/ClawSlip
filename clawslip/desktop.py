"""Windows desktop client for printing, Orca monitoring and remote OpenClaw."""

import faulthandler
import sys
import tkinter as tk
import traceback
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from datetime import datetime
from pathlib import Path
from tkinter import filedialog

from PIL import ImageTk

from clawslip import autostart, openclaw, service
from clawslip.desktop_about import AboutMixin
from clawslip.desktop_prompts import (
    INSTALL_PROMPT,
    OPENCLAW_NOTIFY_PROMPT,
    OPENCLAW_SETUP_CMD,
)
from clawslip.desktop_remote import RemoteOpenClawMixin
from clawslip.desktop_ui import (
    ALL_LOCAL,
    AUTO,
    BORDER,
    CHOOSE_FOLDER,
    CREAM,
    DISABLED,
    INK,
    LIGHT,
    MUTED,
    PREVIEW,
    RED,
    WHITE,
    UiMixin,
    font,
    logo,
    make_switch_images,
)
from clawslip.devices import discover, scan
from clawslip.orca import Monitor
from clawslip.protocol import PROTOCOLS
from clawslip.slip import BRAND, TYPES, render
from clawslip.tray import Tray, restore_existing

__all__ = [
    "ALL_LOCAL",
    "AUTO",
    "BORDER",
    "CHOOSE_FOLDER",
    "CREAM",
    "DISABLED",
    "INK",
    "INSTALL_PROMPT",
    "LIGHT",
    "MUTED",
    "OPENCLAW_NOTIFY_PROMPT",
    "OPENCLAW_SETUP_CMD",
    "PREVIEW",
    "RED",
    "WHITE",
    "App",
    "font",
    "logo",
]


class App(UiMixin, RemoteOpenClawMixin, AboutMixin):
    def __init__(self, root):
        self.root = root
        root.title("ClawSlip  ·  小票蟹")
        root.iconbitmap(str(BRAND / "web/favicon.ico"))
        root.geometry("950x660")
        root.configure(bg=WHITE)
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.monitor = None
        self.openclaw_node = None
        self.tray = None
        self.busy = False
        self.switch_images = make_switch_images()
        self.launch_at_login = tk.BooleanVar(value=autostart.is_enabled())
        self.header()
        self.right = tk.Frame(root, bg=CREAM)
        self.right.place(x=490, y=68, width=460, height=592)
        self.label(38, 26, "打印预览", 18, True, parent=self.right)
        self.label(130, 31, "P1  /  384 点", 13, False, MUTED, self.right)
        self.orientation = tk.StringVar(value="normal")
        self.directions = []
        for x, title, value, width in (
            (252, "正向", "normal", 68),
            (324, "反向 180°", "reverse", 98),
        ):
            button = self.button(
                x,
                20,
                width,
                title,
                lambda v=value: self.rotate(v),
                WHITE,
                parent=self.right,
            )
            self.directions.append((button, value))
        self.canvas = tk.Canvas(self.right, bg=CREAM, highlightthickness=0)
        self.canvas.place(x=0, y=66, width=460, height=466)
        self.studio = logo(BRAND.parent / "youtiaostudio/youtiaostudio.png", 105)
        tk.Label(self.right, image=self.studio, bg=CREAM).place(x=176, y=543)
        self.section(95, "打印机")
        self.search = self.button(
            272, 88, 106, "扫描蓝牙", self.scan, "#FFF0EB", "#C63928"
        )
        self.reload = self.button(388, 88, 68, "刷新", self.refresh)
        self.device = self.combo(34, 132, 422, (), editable=True)
        self.protocol = self.combo(34, 177, 126, [AUTO, *PROTOCOLS])
        self.connect = self.button(172, 177, 132, "连接", self.probe)
        self.persist = self.button(316, 177, 140, "保存为默认", self.save)
        self.section(241, "小票内容")
        self.kind = self.combo(34, 276, 160, list(TYPES.values()))
        self.kind.current(0)
        self.kind.bind("<<ComboboxSelected>>", self.preview)
        self.agent = tk.StringVar(value="Orca")
        self.field(206, 276, 250, 34)
        tk.Entry(
            root,
            textvariable=self.agent,
            font=font(),
            fg=INK,
            bg=LIGHT,
            relief="flat",
            highlightthickness=0,
        ).place(x=222, y=276, width=222, height=34)
        self.body = tk.Text(
            root,
            font=font(16),
            fg=INK,
            bg=LIGHT,
            wrap="char",
            relief="flat",
            padx=12,
            pady=10,
            undo=True,
        )
        self.field(34, 322, 422, 98)
        self.body.place(x=37, y=325, width=416, height=92)
        self.body.lift()
        self.body.insert("1.0", "测试通过，构建包已生成。")
        self.body.bind("<<Modified>>", self.changed)
        self.agent.trace_add("write", self.preview)
        self.button(34, 434, 156, "导出 PNG", self.export, height=45)
        self.send = self.button(
            204, 434, 252, "保存预览", self.print_now, INK, WHITE, 45
        )
        self.section(507, "Orca 工作区")
        self.autostart_off = service.home() / "orca-autostart.off"
        self.autostart = tk.BooleanVar(value=not self.autostart_off.exists())
        tk.Checkbutton(
            root,
            text="  打开时监听",
            image=self.switch_images[0],
            selectimage=self.switch_images[1],
            compound="left",
            indicatoron=False,
            relief="flat",
            offrelief="flat",
            selectcolor=WHITE,
            bd=0,
            variable=self.autostart,
            command=self.save_autostart,
            font=font(14),
            bg=WHITE,
            fg=MUTED,
            activebackground=WHITE,
            cursor="hand2",
        ).place(x=156, y=504, height=30)
        self.workspace = self.label(278, 510, "未监听", 13, False, MUTED)
        self.workspace.place_configure(width=178)
        self.workspace.configure(anchor="e")
        self.folder = None
        self.scope = self.combo(34, 540, 263, [ALL_LOCAL, CHOOSE_FOLDER])
        self.scope.current(0)
        self.scope.bind("<<ComboboxSelected>>", self.choose_scope)
        self.toggle = self.button(310, 540, 146, "开始监听", self.toggle_monitor)
        self.status = self.label(34, 591, "", 14, False, MUTED)
        self.status.configure(wraplength=420, justify="left", anchor="nw")
        self.status.place_configure(width=422, height=60)
        self.remote_panel = tk.Frame(root, bg=CREAM)
        self.remote_controls()
        self.about_panel = tk.Frame(root, bg=CREAM)
        self.about_controls()
        self.device.bind("<<ComboboxSelected>>", self.select_device)
        self.device.bind("<KeyRelease>", self.select_device)
        root.protocol("WM_DELETE_WINDOW", self.hide)
        try:
            conf = service.load()
            self.orientation.set(conf.get("orientation", "normal"))
            self.protocol.set(AUTO if conf["device"] == "preview" else conf["protocol"])
            self.device.set(conf["device"] if conf["device"] != "preview" else PREVIEW)
            self.refresh()
        except service.ERRORS as exc:
            self.device.set(PREVIEW)
            self.protocol.current(0)
            self.report(str(exc), True)
        self.refresh_openclaw()
        self.preview()

    def rotate(self, value):
        self.orientation.set(value)
        self.preview()
        try:
            saved = service.load()
            service.save(saved["device"], saved["protocol"], value)
        except service.ERRORS as exc:
            self.report(str(exc), True)
            return
        self.report(
            f"已切换为{'反向 180°' if value == 'reverse' else '正向'}，下一条消息立即生效。"
        )

    def report(self, text, error=False):
        self.status.configure(text=text, fg=RED if error else MUTED)

    def copy_prompt(self):
        try:
            self.root.clipboard_clear()
            self.root.clipboard_append(INSTALL_PROMPT)
        except tk.TclError:
            self.report("剪贴板暂不可用，请稍后重试。", True)
            return
        self.report("已复制。粘贴给 AI，即可让它安装 ClawSlip CLI 和 Skill。")

    def update_action(self, *_):
        self.send.configure(
            text="保存预览" if self.device.get() == PREVIEW else "打印一张"
        )

    def select_device(self, *_):
        self.protocol.set(AUTO)
        self.update_action()

    def scan(self):
        self.start(scan)

    def refresh(self, found=None):
        try:
            if found is None:
                found = discover()
            options = [PREVIEW] + [f"{k}   {v}" for k, v in found.items()]
            self.device.configure(values=options)
            for option in options:
                if option.split()[0] == self.device.get().split(" ")[0]:
                    self.device.set(option)
            self.update_action()
            self.report(
                f"找到 {len(found)} 个连接选项，请从列表选择打印机，然后点「连接」。"
                if found
                else "请打开喵喵机，点「扫描蓝牙」或连接 USB 数据线后刷新。"
            )
        except service.ERRORS as exc:
            self.report(str(exc), True)

    def target(self):
        text = self.device.get().strip()
        return "preview" if text == PREVIEW else text.partition(" ")[0]

    def config(self):
        target = self.target()
        if target == "preview":
            return service.settings(orientation=self.orientation.get())
        if self.protocol.get() == AUTO:
            raise ValueError("请先点「连接」识别打印协议。")
        return service.settings(target, self.protocol.get(), self.orientation.get())

    def save(self):
        try:
            service.save(**self.config())
            self.report("默认设置已保存，CLI 和自动提醒将使用该设置。")
        except service.ERRORS as exc:
            self.report(str(exc), True)

    def content(self):
        return (
            list(TYPES)[self.kind.current()],
            self.body.get("1.0", "end-1c"),
            self.agent.get(),
        )

    def changed(self, *_):
        if self.body.edit_modified():
            self.body.edit_modified(False)
            self.preview()

    def preview(self, *_):
        for button, value in self.directions:
            self.button_color(button, INK if self.orientation.get() == value else WHITE)
        self.canvas.delete("all")
        for x in range(10, 460, 20):
            for row in range(12, 462, 20):
                self.canvas.create_oval(
                    x, row, x + 2, row + 2, outline="", fill="#E7D9C6"
                )
        try:
            paper = render(*self.content(), orientation=self.orientation.get())
        except service.ERRORS as exc:
            self.canvas.create_text(230, 218, text=str(exc), fill=RED, font=font())
            return
        self.photo = ImageTk.PhotoImage(paper)
        y = (446 - paper.height) // 2
        self.canvas.create_rectangle(
            42, y + 6, 426, y + paper.height + 26, fill="#EADDC9", outline=""
        )
        self.canvas.create_rectangle(
            38, y, 422, y + paper.height + 20, fill=WHITE, outline=""
        )
        self.canvas.create_image(38, y + 10, image=self.photo, anchor="nw")
        for x in range(38, 422, 12):
            self.canvas.create_polygon(x, y, x + 6, y + 6, x + 12, y, fill=CREAM)

    def export(self):
        filename = filedialog.asksaveasfilename(
            defaultextension=".png", filetypes=[("PNG", "*.png")]
        )
        if filename:
            try:
                service.submit(
                    *self.content(), output=filename, orientation=self.orientation.get()
                )
                self.report("已导出 " + Path(filename).name)
            except service.ERRORS as exc:
                self.report(str(exc), True)

    def print_now(self):
        try:
            self.start(service.submit, *self.content(), None, self.config())
        except service.ERRORS as exc:
            self.report(str(exc), True)

    def probe(self):
        protocol = self.protocol.get()
        self.start(
            service.connect, self.target(), "auto" if protocol == AUTO else protocol
        )

    def set_busy(self, busy):
        self.busy = busy
        for widget in (
            self.send,
            self.search,
            self.reload,
            self.connect,
            self.persist,
            self.device,
        ):
            self.set_widget_state(widget, "disabled" if busy else "normal")
        self.set_widget_state(self.protocol, "disabled" if busy else "readonly")

    def start(self, operation, *args):
        if self.busy:
            return
        self.set_busy(True)
        self.report(
            "正在搜索附近的蓝牙打印机，约需 7 秒…"
            if operation is scan
            else "正在处理，请稍候…"
        )
        self.finish(self.pool.submit(operation, *args))

    def finish(self, future):
        if not future.done():
            self.root.after(100, self.finish, future)
            return
        self.set_busy(False)
        if future.exception():
            self.report(f"{future.exception()}。请检查设备，避免重复发送。", True)
            return
        result = future.result()
        if "status" not in result:
            self.refresh(result)
        elif result["status"] == "preview":
            self.report("仅保存预览  " + result["path"])
        elif result["status"] == "connected":
            self.protocol.set(result["protocol"])
            self.report(f"连接成功 · {result['firmware']}。可试印或保存为默认设备。")
        else:
            self.report("设备已应答，请检查出纸。")

    def choose_scope(self, *_):
        if self.scope.get() == ALL_LOCAL:
            self.folder = None
        else:
            selected = filedialog.askdirectory(title="选择 Orca 本地工作区")
            if selected:
                self.folder = Path(selected)
        self.scope.set(self.folder.name if self.folder else ALL_LOCAL)
        if self.folder:
            self.report(str(self.folder))

    def monitor_state(self, text):
        self.workspace.configure(
            text=text, fg="#12745B" if text.startswith("监听中") else MUTED
        )
        if self.tray:
            self.tray.update(text)

    def startup(self, *, background=False):
        self.enable_tray()
        if background and self.tray:
            self.hide()
        if self.autostart.get() and self.monitor is None:
            self.toggle_monitor()
        try:
            config = service.load()
        except service.ERRORS:
            return
        if config["device"] != "preview":
            self.report("正在自动连接已保存的打印机…")
            self.start(service.connect, config["device"], config["protocol"])
        if openclaw.load_config() is not None:
            self.start_openclaw_node()
        self.start_update_check(silent=True)

    def save_launch_at_login(self):
        desired = bool(self.launch_at_login.get())
        try:
            autostart.set_enabled(desired)
        except OSError as exc:
            self.launch_at_login.set(not desired)
            self.report(f"无法更新开机自启设置：{exc}", True)
            return
        self.report(
            "已开启开机自启，登录 Windows 后自动在后台托盘运行。"
            if desired
            else "已关闭开机自启。"
        )

    def toggle_launch_at_login_from_tray(self):
        self.launch_at_login.set(not self.launch_at_login.get())
        self.save_launch_at_login()

    def save_autostart(self):
        try:
            if self.autostart.get():
                self.autostart_off.unlink(missing_ok=True)
            else:
                self.autostart_off.parent.mkdir(parents=True, exist_ok=True)
                self.autostart_off.touch()
        except OSError as exc:
            self.autostart.set(not self.autostart.get())
            self.report(str(exc), True)
            return
        self.report(
            "下次打开时自动监听全部本机工作区。"
            if self.autostart.get()
            else "下次打开时暂停监听。当前监听状态不变。"
        )

    def stop_monitor(self, reason="manual"):
        monitor = self.monitor
        if monitor is None:
            return
        monitor.stop()
        self.monitor = None
        self.scope.configure(state="readonly")
        self.toggle.configure(text="开始监听")
        if reason == "manual":
            self.monitor_state("已手动暂停")
            self.report("已手动暂停 Orca 监听，已开始的发送会继续。")
        elif reason == "error":
            self.monitor_state("发送失败 · 监听已停止")
            self.report("监听已停止。请检查打印机和连接后再重新开始。", True)

    def toggle_monitor(self):
        if self.monitor:
            self.stop_monitor("manual")
            return
        try:
            output = service.load()["device"]
        except service.ERRORS as exc:
            self.report(str(exc), True)
            return
        self.monitor = Monitor(self.folder)
        self.scope.configure(state="disabled")
        self.toggle.configure(text="停止监听")
        self.monitor_state("正在识别…")
        self.report(
            "监听中，当前仅保存预览。"
            if output == "preview"
            else "监听中，提醒将发送到已保存的默认打印机。"
        )
        self.poll(self.monitor)

    def poll(self, monitor, future=None):
        if self.monitor is not monitor:
            return
        if future is None:
            future = self.pool.submit(lambda: list(monitor.poll()))
        if not future.done():
            self.root.after(250, self.poll, monitor, future)
            return
        if future.exception():
            if monitor.query_failed:
                self.monitor_state("Orca 未就绪 · 15 秒后重试")
                self.report(str(future.exception()), True)
                self.root.after(15000, self.poll, monitor)
                return
            self.stop_monitor("error")
            self.report(f"监听错误：{future.exception()}", True)
            return
        if self.workspace.cget("text").endswith("重试"):
            self.report("Orca 已恢复连接。")
        self.monitor_state(f"监听中 · {monitor.workspace_count} 个工作区")
        if future.result():
            receipt = future.result()[-1]
            event = {
                "done": "会话已完成",
                "error": "会话报错",
                "waiting": "会话等待处理",
            }.get(receipt.get("event"), "会话状态已更新")
            self.monitor_state(
                f"{event} · 监听中 · {monitor.workspace_count} 个工作区"
            )
            self.report(f"Orca {event}，小票已处理  {receipt['status']}")
        self.root.after(5000, self.poll, monitor)

    def enable_tray(self):
        try:
            self.tray = Tray(self)
        except service.ERRORS as exc:
            self.report(f"系统托盘不可用，关闭窗口将退出。{exc}", True)
            return
        self.tray.update("未监听")
        self.button(694, 16, 90, "后台运行", self.hide, WHITE, MUTED)

    def hide(self):
        if self.tray:
            self.root.withdraw()
        else:
            self.close()

    def restore(self):
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()

    def close(self):
        if self.tray:
            self.tray.close()
            self.tray = None
        if self.monitor:
            self.monitor.stop()
        self.monitor = None
        if self.remote_timer:
            self.root.after_cancel(self.remote_timer)
        if getattr(self, "update_timer", None):
            self.root.after_cancel(self.update_timer)
            self.update_timer = None
        if self.openclaw_node and not self.remote_task:
            self.openclaw_node.stop()
        self.openclaw_node = None
        self.pool.shutdown(wait=False, cancel_futures=True)
        self.root.destroy()


def _log_crash(exc_type, exc_value, exc_tb):
    with suppress(OSError):
        service.home().mkdir(parents=True, exist_ok=True)
        path = service.home() / "desktop-crash.log"
        stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        body = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
        with path.open("a", encoding="utf-8") as handle:
            handle.write(f"\n[{stamp}]\n{body}")


def _install_crash_handlers(root):
    sys.excepthook = _log_crash
    root.report_callback_exception = _log_crash
    with suppress(OSError, ValueError):
        service.home().mkdir(parents=True, exist_ok=True)
        fault_file = (service.home() / "desktop-fault.log").open("a", encoding="utf-8")
        faulthandler.enable(file=fault_file, all_threads=True)
        root._fault_file = fault_file


if __name__ == "__main__":
    background = "--background" in sys.argv[1:]
    if not restore_existing(show=not background):
        window = tk.Tk()
        _install_crash_handlers(window)
        if background:
            window.withdraw()
        client = App(window)
        client.startup(background=background)
        if background and not client.tray:
            window.deiconify()
        window.mainloop()
