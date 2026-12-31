"""Windows desktop client for local printing and optional Orca monitoring."""

import tkinter as tk
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from PIL import Image, ImageTk

from clawslip import openclaw, service
from clawslip.devices import discover, scan
from clawslip.orca import Monitor
from clawslip.protocol import PROTOCOLS
from clawslip.slip import BRAND, TYPES, render
from clawslip.tray import Tray, restore_existing

INK = "#0A2038"
RED = "#E4382E"
MUTED = "#536579"
LIGHT = "#F0F3F6"
CREAM = "#FFF6E5"
WHITE = "#FFFFFF"
PREVIEW = "仅预览 · 不连接打印机"
AUTO = "自动识别"
ALL_LOCAL = "自动识别全部本机工作区"
CHOOSE_FOLDER = "选择单个工作区…"
INSTALL_PROMPT = """请在运行当前 Agent 的 Windows x64 电脑上安装 ClawSlip CLI 和 clawslip Skill。

1. 先检查 PATH、%LOCALAPPDATA%\\Programs\\ClawSlip 和当前 Agent 的技能目录。已有可用的 CLI 或 Skill 就复用，保留打印机设置和用户修改。
2. 如缺少组件，从官方 https://github.com/TioGuo/ClawSlip/releases/latest 下载同一版本的 Windows x64 ZIP 和 .sha256 文件。用 Get-FileHash 核对 SHA-256，一致后才解压。找不到对应文件或校验失败就停下说明。
3. 将 clawslip.exe 安装到当前用户的程序目录，按需把所在目录追加到用户 PATH，并让当前终端可用。不要覆盖其他 PATH 条目。
4. 把包内 skills/clawslip 整个文件夹安装到当前 Agent 支持的技能目录。Codex 优先用 $CODEX_HOME/skills，未设置时用 ~/.codex/skills。OpenClaw 用当前工作区的 skills 目录。确认 clawslip/SKILL.md 可读，并说明如何重新加载。
5. 运行 clawslip.exe status，再用 clawslip.exe send note "安装验证" --preview 指定一个全新的临时 PNG 文件，确认图片宽度为 384 像素。报告 CLI 和 Skill 的安装位置及验证结果，不要公开设备地址。只做预览，不实际打印，不修改默认设备，不开启自动监听。"""


def font(size=15, bold=False):
    return ("Microsoft YaHei UI", -size, "bold" if bold else "normal")


def logo(path, width):
    with Image.open(path) as image:
        return ImageTk.PhotoImage(
            image.resize(
                (width, round(width * image.height / image.width)),
                Image.Resampling.LANCZOS,
            )
        )


class App:
    def __init__(self, root):
        self.root = root
        root.title("ClawSlip  ·  小票蟹")
        root.iconbitmap(str(BRAND / "web/favicon.ico"))
        root.geometry("950x660")
        root.resizable(False, False)
        root.configure(bg=WHITE)
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.monitor = None
        self.openclaw_node = None
        self.tray = None
        self.busy = False
        self.brand = logo(BRAND / "png/clawslip-horizontal.png", 180)
        self.studio = logo(BRAND.parent / "youtiaostudio/youtiaostudio.png", 104)
        tk.Label(root, image=self.brand, bg=WHITE).place(x=32, y=24)
        self.button(222, 29, 140, "复制安装提示词", self.copy_prompt)
        self.right = tk.Frame(root, bg=CREAM)
        self.right.place(x=490, y=0, width=460, height=660)
        self.label(38, 35, "打印预览", 19, True, parent=self.right)
        self.label(134, 40, "P1  /  384 点", 14, True, MUTED, self.right)
        self.orientation = tk.StringVar(value="normal")
        for x, title, value, width in (
            (243, "正向", "normal", 72),
            (316, "反向 180°", "reverse", 106),
        ):
            tk.Radiobutton(
                self.right,
                text=title,
                value=value,
                variable=self.orientation,
                indicatoron=False,
                relief="flat",
                offrelief="flat",
                borderwidth=0,
                bg=WHITE,
                fg=INK,
                selectcolor="#FFD3BF",
                activebackground="#FFE0D0",
                font=font(14, True),
                cursor="hand2",
                command=self.preview,
            ).place(x=x, y=30, width=width, height=36)
        self.canvas = tk.Canvas(self.right, bg=CREAM, highlightthickness=0)
        self.canvas.place(x=0, y=84, width=460, height=474)
        tk.Label(self.right, image=self.studio, bg=CREAM).place(x=318, y=585)
        self.label(34, 103, "打印机", 16, True)
        self.search = self.button(248, 97, 122, "扫描蓝牙", self.scan)
        self.reload = self.button(384, 97, 72, "刷新", self.refresh)
        self.device = self.combo(34, 139, 422, (), editable=True)
        self.protocol = self.combo(34, 184, 126, [AUTO, *PROTOCOLS])
        self.connect = self.button(172, 184, 132, "连接", self.probe)
        self.persist = self.button(316, 184, 140, "保存为默认", self.save)
        self.label(34, 247, "小票内容", 16, True)
        self.kind = self.combo(34, 282, 160, list(TYPES.values()))
        self.kind.current(0)
        self.kind.bind("<<ComboboxSelected>>", self.preview)
        self.agent = tk.StringVar(value="Orca")
        tk.Entry(
            root,
            textvariable=self.agent,
            font=font(),
            fg=INK,
            bg=LIGHT,
            relief="flat",
            highlightthickness=0,
        ).place(x=210, y=282, width=246, height=34)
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
        self.body.place(x=34, y=329, width=422, height=101)
        self.body.insert("1.0", "测试通过，构建包已生成。")
        self.body.bind("<<Modified>>", self.changed)
        self.agent.trace_add("write", self.preview)
        self.button(34, 448, 156, "导出 PNG", self.export, height=45)
        self.send = self.button(
            204, 448, 252, "保存预览", self.print_now, INK, WHITE, 45
        )
        self.label(34, 510, "Orca 工作区", 16, True)
        self.autostart_off = service.home() / "orca-autostart.off"
        self.autostart = tk.BooleanVar(value=not self.autostart_off.exists())
        tk.Checkbutton(
            root,
            text="打开时监听",
            variable=self.autostart,
            command=self.save_autostart,
            font=font(14),
            bg=WHITE,
            fg=MUTED,
            activebackground=WHITE,
            cursor="hand2",
        ).place(x=144, y=507, height=30)
        self.workspace = self.label(253, 512, "未监听", 13, False, MUTED)
        self.workspace.place_configure(width=203)
        self.workspace.configure(anchor="e")
        self.folder = None
        self.scope = self.combo(34, 540, 263, [ALL_LOCAL, CHOOSE_FOLDER])
        self.scope.current(0)
        self.scope.bind("<<ComboboxSelected>>", self.choose_scope)
        self.toggle = self.button(310, 540, 146, "开始监听", self.toggle_monitor)
        self.status = self.label(34, 591, "", 14, False, MUTED)
        self.status.configure(wraplength=420, justify="left", anchor="nw")
        self.status.place_configure(width=422, height=60)
        self.remote_button = self.button(
            528, 578, 206, "远程 OpenClaw", self.show_remote
        )
        self.remote_panel = tk.Frame(root, bg=CREAM)
        self.remote_controls()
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

    def label(self, x, y, text, size=15, bold=False, color=INK, parent=None):
        box = parent or self.root
        widget = tk.Label(
            box,
            text=text,
            bg=box.cget("bg"),
            fg=color,
            font=font(size, bold),
            padx=0,
            pady=0,
        )
        widget.place(x=x, y=y)
        return widget

    def button(
        self, x, y, width, text, command, bg=LIGHT, fg=INK, height=34, parent=None
    ):
        widget = tk.Button(
            parent or self.root,
            text=text,
            command=command,
            bg=bg,
            fg=fg,
            activebackground="#FF493E",
            activeforeground=WHITE,
            font=font(15, True),
            relief="flat",
            cursor="hand2",
        )
        widget.place(x=x, y=y, width=width, height=height)
        return widget

    def combo(self, x, y, width, values, editable=False):
        widget = ttk.Combobox(
            self.root,
            values=values,
            font=font(),
            state="normal" if editable else "readonly",
        )
        widget.place(x=x, y=y, width=width, height=34)
        return widget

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

    def remote_controls(self):
        panel = self.remote_panel
        self.label(38, 40, "远程 OpenClaw", 21, True, parent=panel)
        self.button(326, 36, 96, "返回预览", self.hide_remote, WHITE, parent=panel)
        self.label(38, 110, "01   在服务器启用 ClawSlip 扩展", 16, True, parent=panel)
        self.label(
            38,
            148,
            "在 Gateway 所在机器运行以下命令获取设置码。",
            14,
            False,
            MUTED,
            panel,
        )
        self.label(
            38, 180, "openclaw qr --limited --setup-code-only", 15, True, parent=panel
        )
        self.label(38, 247, "02   在这里粘贴设置码", 16, True, parent=panel)
        self.remote_code = tk.Entry(
            panel, show="●", font=font(14), relief="flat", bg=WHITE, fg=INK
        )
        self.remote_code.place(x=38, y=288, width=246, height=40)
        self.remote_code.bind("<Return>", lambda _: self.remote_pair.invoke())
        self.remote_pair = self.button(
            294, 288, 128, "配对并连接", self.pair_openclaw, INK, WHITE, 40, panel
        )
        self.label(
            38,
            347,
            "仅连接你信任的服务器。设置码请勿发给 AI。",
            14,
            False,
            MUTED,
            panel,
        )
        self.label(38, 414, "打印节点", 16, True, parent=panel)
        self.remote_status = self.label(38, 453, "", 14, False, MUTED, panel)
        self.remote_status.configure(wraplength=380, anchor="nw", justify="left")
        self.remote_status.place_configure(width=384, height=87)
        self.remote_toggle = self.button(
            38, 548, 184, "连接节点", self.toggle_openclaw, WHITE, parent=panel
        )
        self.remote_clear = self.button(
            238, 548, 184, "清除配对", self.clear_openclaw, WHITE, RED, parent=panel
        )
        self.remote_updates = deque()
        self.remote_task = None
        self.remote_timer = None

    def show_remote(self):
        self.remote_panel.place(x=490, y=0, width=460, height=660)
        self.remote_panel.lift()
        self.remote_code.focus_set()

    def hide_remote(self):
        self.remote_code.delete(0, "end")
        self.remote_panel.place_forget()

    def refresh_openclaw(self):
        try:
            info = openclaw.public_status()
        except service.ERRORS as exc:
            self.remote_status.configure(text=str(exc), fg=RED)
            return
        state = "未配对"
        if info["configured"]:
            state = "已配对" if info["paired"] else "已保存设备身份"
            state += "  ·  " + info["displayName"] + "\n" + info["url"]
        self.remote_status.configure(text=state, fg=MUTED)
        self.remote_clear.configure(
            state="normal" if info["configured"] else "disabled"
        )
        self.remote_toggle.configure(
            state="normal" if info["configured"] else "disabled", text="连接节点"
        )
        self.remote_button.configure(text="远程 OpenClaw")
        self.remote_pair.configure(state="normal")

    def pair_openclaw(self):
        code = self.remote_code.get().strip()
        if not code:
            self.remote_status.configure(text="请先粘贴 OpenClaw 设置码。", fg=RED)
            return
        self.remote_code.delete(0, "end")
        self.remote_status.configure(text="正在验证设置码…", fg=MUTED)
        self.remote_task = self.pool.submit(openclaw.pair_node, setup_code=code)
        self.poll_remote()

    def toggle_openclaw(self):
        if self.openclaw_node:
            self.remote_task = self.pool.submit(self.openclaw_node.stop)
            self.remote_status.configure(text="正在断开…", fg=MUTED)
            return
        try:
            self.openclaw_node = openclaw.OpenClawNode(
                on_status=lambda state, detail: self.remote_updates.append(
                    (state, detail)
                ),
                on_event=self.remote_event,
            )
            self.openclaw_node.start()
        except openclaw.OPENCLAW_ERRORS as exc:
            self.openclaw_node = None
            self.remote_status.configure(text=str(exc), fg=RED)
            return
        self.remote_toggle.configure(text="断开节点")
        self.poll_remote()

    def remote_event(self, record):
        if record["command"] == "clawslip.print":
            status = record["result"].get("status")
            detail = {"preview": "已保存远程预览", "sent": "打印机已应答"}.get(
                status, "发送失败，请检查设备"
            )
            self.remote_updates.append(("connected", detail))

    def poll_remote(self):
        self.remote_timer = None
        self.remote_pair.configure(state="disabled")
        self.remote_clear.configure(state="disabled")
        if self.remote_task:
            self.remote_toggle.configure(state="disabled")
            if self.remote_task.done():
                task, self.remote_task = self.remote_task, None
                self.openclaw_node = None
                self.remote_updates.clear()
                self.refresh_openclaw()
                if task.exception():
                    self.remote_status.configure(text=str(task.exception()), fg=RED)
                elif task.result():
                    if task.result()["status"] == "pairing":
                        self.remote_status.configure(text=task.result()["detail"])
                    else:
                        self.toggle_openclaw()
                return
        elif self.openclaw_node:
            running = self.openclaw_node.is_running()
            if not running:
                self.openclaw_node = None
                self.refresh_openclaw()
            while self.remote_updates:
                state, detail = self.remote_updates.popleft()
                label = {
                    "connected": "在线",
                    "connecting": "连接中",
                    "pairing": "待批准",
                    "error": "连接失败",
                    "disconnected": "已断开",
                }.get(state, state)
                self.remote_button.configure(text="OpenClaw  ·  " + label)
                self.remote_status.configure(
                    text=detail, fg=RED if state == "error" else MUTED
                )
            if not running:
                return
        self.remote_timer = self.root.after(150, self.poll_remote)

    def clear_openclaw(self):
        if not messagebox.askyesno(
            "清除配对", "删除本机节点身份？再次连接需要新的设置码。", parent=self.root
        ):
            return
        try:
            openclaw.clear_config()
            self.refresh_openclaw()
        except service.ERRORS as exc:
            self.remote_status.configure(text=str(exc), fg=RED)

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
        self.canvas.delete("all")
        try:
            paper = render(*self.content(), orientation=self.orientation.get())
        except service.ERRORS as exc:
            self.canvas.create_text(230, 218, text=str(exc), fill=RED, font=font())
            return
        self.photo = ImageTk.PhotoImage(paper)
        y = (454 - paper.height) // 2
        self.canvas.create_rectangle(
            42, y + 6, 426, y + paper.height + 26, fill="#EFDDBC", outline=""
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
            widget.configure(state="disabled" if busy else "normal")
        self.protocol.configure(state="disabled" if busy else "readonly")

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
        self.workspace.configure(text=text)
        if self.tray:
            self.tray.update(text)

    def startup(self):
        self.enable_tray()
        if self.autostart.get() and self.monitor is None:
            self.toggle_monitor()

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

    def toggle_monitor(self):
        if self.monitor:
            self.monitor.stop()
            self.monitor = None
            self.scope.configure(state="readonly")
            self.toggle.configure(text="开始监听")
            self.monitor_state("未监听")
            self.report("已停止监听，已开始的发送会继续。")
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
            self.toggle_monitor()
            self.monitor_state("发送失败 · 监听已停止")
            self.report(f"监听已停止。{future.exception()}", True)
            return
        if self.workspace.cget("text").endswith("重试"):
            self.report("Orca 已恢复连接。")
        self.monitor_state(f"监听中 · {monitor.workspace_count} 个工作区")
        if future.result():
            self.report("Orca 提醒已处理  " + future.result()[-1]["status"])
        self.root.after(5000, self.poll, monitor)

    def enable_tray(self):
        try:
            self.tray = Tray(self)
        except service.ERRORS as exc:
            self.report(f"系统托盘不可用，关闭窗口将退出。{exc}", True)
            return
        self.tray.update("未监听")
        self.button(372, 29, 84, "后台运行", self.hide)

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
        if self.openclaw_node and not self.remote_task:
            self.openclaw_node.stop()
        self.openclaw_node = None
        self.pool.shutdown(wait=False, cancel_futures=True)
        self.root.destroy()


if __name__ == "__main__" and not restore_existing():
    window = tk.Tk()
    client = App(window)
    client.startup()
    window.mainloop()
