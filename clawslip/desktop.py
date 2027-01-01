"""Windows desktop client for printing, Orca monitoring and remote OpenClaw."""

import tkinter as tk
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import win32con as wc
import win32gui as gui
from PIL import Image, ImageDraw, ImageTk

from clawslip import openclaw, service
from clawslip.devices import discover, scan
from clawslip.orca import Monitor
from clawslip.protocol import PROTOCOLS
from clawslip.slip import BRAND, TYPES, render
from clawslip.tray import Tray, restore_existing

INK = "#0A2038"
RED = "#E4382E"
MUTED = "#536579"
LIGHT = "#E7EDF3"
BORDER = "#C7D3DF"
DISABLED = "#C8D4E0"
CREAM = "#FAF3E9"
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


OPENCLAW_INSTALL_PROMPT = """
ClawSlip remote OpenClaw setup

如果任务使用远程 OpenClaw，请另外在 Gateway 所在服务器安装插件。Windows CLI 不需要安装到服务器。
1. 在服务器下载官方源码 ZIP：https://github.com/TioGuo/ClawSlip/archive/refs/tags/v0.5.4.zip，解压后执行：curl -L https://github.com/TioGuo/ClawSlip/archive/refs/tags/v0.5.4.zip -o ClawSlip-v0.5.4.zip\n   unzip -q ClawSlip-v0.5.4.zip\n   openclaw plugins install ./ClawSlip-0.5.4/integrations/openclaw。
2. 在 OpenClaw 配置中启用 plugins.entries.clawslip.enabled=true，并设置 plugins.entries.clawslip.config.mode=auto、plugins.entries.clawslip.config.autoNotify=true，然后重启 Gateway。
3. 确认工具列表出现 clawslip_print。先调用参数 {kind:"note", message:"远程连接验证", agent:"OpenClaw", preview:true} 做无纸预览，再按需去掉 preview 正式打印。Windows 打印节点在线只代表节点连接成功，不代表服务器插件已经安装。

4. Generate a fresh setup code on the Gateway server:
   openclaw qr --limited --setup-code-only
5. In the Windows ClawSlip client, open Remote OpenClaw, paste the setup code, and click Pair and connect.
6. Ask the agent to call clawslip_print with preview:true once. Remove preview only after the paperless check succeeds.

报告 CLI、Skill、OpenClaw 插件的安装位置和验证结果，不要公开设备地址、Token 或本机路径。"""

INSTALL_PROMPT += "\n\n" + OPENCLAW_INSTALL_PROMPT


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
        root.configure(bg=WHITE)
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.monitor = None
        self.openclaw_node = None
        self.tray = None
        self.busy = False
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
        self.switch_images = []
        for color, x in (("#C2CCD6", 2), ("#168569", 14)):
            switch = Image.new("RGBA", (90, 54))
            pen = ImageDraw.Draw(switch)
            pen.rounded_rectangle((0, 0, 89, 53), 27, fill=color)
            pen.ellipse((3 * x, 6, 3 * x + 41, 47), fill=WHITE)
            self.switch_images.append(
                ImageTk.PhotoImage(switch.resize((30, 18), Image.Resampling.LANCZOS))
            )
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

    def header(self):
        # The Tk wrapper retains its native taskbar entry, system menu and Alt+F4.
        root = self.root
        bar = tk.Frame(root, bg=WHITE)
        bar.place(x=0, y=0, width=950, height=67)
        self.brand = logo(BRAND / "png/clawslip-horizontal.png", 148)
        mark = tk.Label(bar, image=self.brand, bg=WHITE, bd=0)
        mark.place(x=30, rely=0.5, anchor="w")
        for area in (bar, mark):
            area.bind("<ButtonPress-1>", self.drag)
        self.button(346, 16, 140, "复制安装提示词", self.copy_prompt, WHITE, MUTED)
        self.remote_button = self.button(
            496, 16, 159, "远程 OpenClaw", self.show_remote
        )
        tk.Frame(root, bg="#E7EBF0").place(x=0, y=67, width=950, height=1)
        tk.Frame(root, bg="#E7EBF0").place(x=795, y=22, width=1, height=22)
        for x, symbol, action in [
            (813, "min", root.iconify),
            (874, "close", self.hide),
        ]:
            icon = tk.Canvas(bar, bg=WHITE, highlightthickness=0, cursor="hand2")
            icon.place(x=x, y=14, width=50, height=38)
            if symbol == "min":
                icon.create_line(19, 19, 32, 19, fill=INK, width=1)
            else:
                icon.create_line(20, 14, 30, 24, fill=INK, width=1)
                icon.create_line(20, 24, 30, 14, fill=INK, width=1)
            hover = LIGHT if symbol == "min" else "#FFE0D8"
            icon.bind("<Enter>", lambda e, c=hover: e.widget.configure(bg=c))
            icon.bind("<Leave>", lambda e: e.widget.configure(bg=WHITE))
            icon.bind("<ButtonRelease-1>", lambda _, fn=action: fn())
        root.bind("<Map>", self.style_window, add="+")
        style = ttk.Style(root)
        style.theme_use("clam")
        style.configure(
            "TCombobox",
            padding=(4, 2),
            arrowsize=14,
            foreground=INK,
            arrowcolor=MUTED,
            bordercolor=LIGHT,
            lightcolor=LIGHT,
            darkcolor=LIGHT,
            fieldbackground=LIGHT,
            background=LIGHT,
        )
        for option, color in (
            ("fieldbackground", LIGHT),
            ("background", LIGHT),
            ("foreground", INK),
            ("bordercolor", LIGHT),
            ("selectbackground", LIGHT),
            ("selectforeground", INK),
        ):
            style.map(
                "TCombobox",
                **{
                    option: [
                        ("disabled", color),
                        ("readonly", color),
                        ("!disabled", color),
                    ]
                },
            )
        root.option_add("*TCombobox*Listbox.font", font(14))

    def style_window(self, event):
        if event.widget is not self.root:
            return
        self.root.after_idle(self.fit_window)

    def fit_window(self):
        hwnd = gui.GetParent(self.root.winfo_id())
        style = gui.GetWindowLong(hwnd, wc.GWL_STYLE)
        if style & wc.WS_CAPTION:
            gui.SetWindowLong(hwnd, wc.GWL_STYLE, style & ~(wc.WS_CAPTION | wc.WS_THICKFRAME | wc.WS_MAXIMIZEBOX))
        if gui.GetClientRect(hwnd)[2:] != (950, 660) or style & wc.WS_CAPTION:
            gui.SetWindowPos(
                hwnd,
                0,
                0,
                0,
                950,
                660,
                wc.SWP_FRAMECHANGED
                | wc.SWP_NOMOVE
                | wc.SWP_NOZORDER
                | wc.SWP_NOACTIVATE,
            )
        region = gui.CreateRoundRectRgn(0, 0, 951, 661, 28, 28)
        gui.SetWindowRgn(hwnd, region, True)

    def drag(self, _event):
        gui.ReleaseCapture()
        gui.SendMessage(
            gui.GetParent(self.root.winfo_id()), wc.WM_NCLBUTTONDOWN, wc.HTCAPTION, 0
        )

    def section(self, y, title):
        tk.Frame(self.root, bg="#FF5648").place(x=34, y=y + 4, width=4, height=15)
        self.label(47, y, title, 17, True)

    def field(self, x, y, width, height):
        image = self.rounded(width, height, LIGHT)
        widget = tk.Label(self.root, image=image, bg=WHITE, bd=0)
        widget.image = image
        widget.place(x=x, y=y, width=width, height=height)

    @staticmethod
    def rounded(width, height, color):
        image = Image.new("RGBA", (width * 3, height * 3))
        outline = BORDER if color in (WHITE, LIGHT) else None
        ImageDraw.Draw(image).rounded_rectangle(
            (1, 1, width * 3 - 2, height * 3 - 2),
            24,
            fill=color,
            outline=outline,
            width=3 if outline else 1,
        )
        return ImageTk.PhotoImage(
            image.resize((width, height), Image.Resampling.LANCZOS)
        )

    def rotate(self, value):
        self.orientation.set(value)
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
        box = parent or self.root
        base = box.cget("bg")
        widget = tk.Button(
            box,
            text=text,
            command=command,
            bg=base,
            activebackground=base,
            bd=0,
            highlightthickness=0,
            compound="center",
            relief="flat",
            cursor="hand2",
            disabledforeground="#607386",
            font=font(15 if height > 40 else 14, True),
        )
        widget.faces = {}
        for color, ink in ((bg, fg), (INK, WHITE)):
            hover = (
                "#1D3C5B"
                if color == INK
                else "#E4EAF2"
                if color != "#FFF0EB"
                else "#FFE0D5"
            )
            widget.faces[color] = (
                self.rounded(width, height, color),
                self.rounded(width, height, hover),
                ink,
            )
        widget.disabled_face = self.rounded(width, height, DISABLED)
        self.button_color(widget, bg)
        widget.bind("<Enter>", lambda _: widget.configure(image=widget.face[1]))
        widget.bind("<Leave>", lambda _: widget.configure(image=widget.face[0]))
        widget.place(x=x, y=y, width=width, height=height)
        return widget

    @staticmethod
    def button_color(widget, bg):
        widget.face = widget.faces[bg]
        widget.configure(
            image=widget.face[0], fg=widget.face[2], activeforeground=widget.face[2]
        )

    @staticmethod
    def set_widget_state(widget, state):
        widget.configure(state=state)
        if hasattr(widget, "disabled_face"):
            widget.configure(image=widget.disabled_face if state == "disabled" else widget.face[0])

    def combo(self, x, y, width, values, editable=False):
        self.field(x, y, width, 34)
        widget = ttk.Combobox(
            self.root,
            values=values,
            font=font(),
            state="normal" if editable else "readonly",
        )
        widget.place(x=x + 6, y=y + 3, width=width - 12, height=28)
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

    def copy_openclaw_prompt(self):
        try:
            self.root.clipboard_clear()
            self.root.clipboard_append(OPENCLAW_INSTALL_PROMPT)
        except tk.TclError:
            self.report("OpenClaw plugin prompt copy failed.", True)
            return
        self.remote_status.configure(text="OpenClaw plugin install prompt copied.", fg=MUTED)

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
        self.button(
            38,
            210,
            384,
            "OpenClaw / " + "复制安装提示词",
            self.copy_openclaw_prompt,
            WHITE,
            MUTED,
            34,
            panel,
        )
        self.label(38, 260, "02   在这里粘贴设置码", 16, True, parent=panel)
        self.remote_code = tk.Entry(
            panel, show="●", font=font(14), relief="flat", bg=WHITE, fg=INK
        )
        self.remote_code.place(x=38, y=300, width=246, height=40)
        self.remote_code.bind("<Return>", lambda _: self.remote_pair.invoke())
        self.remote_pair = self.button(
            294, 300, 128, "配对并连接", self.pair_openclaw, INK, WHITE, 40, panel
        )
        self.label(
            38,
            360,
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
        if self.remote_panel.winfo_manager():
            self.hide_remote()
            return
        self.remote_panel.place(x=490, y=68, width=460, height=592)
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
        self.set_widget_state(
            self.remote_clear, "normal" if info["configured"] else "disabled"
        )
        self.set_widget_state(
            self.remote_toggle, "normal" if info["configured"] else "disabled"
        )
        self.remote_toggle.configure(text="连接节点")
        self.remote_button.configure(text="远程 OpenClaw")
        self.set_widget_state(self.remote_pair, "normal")

    def pair_openclaw(self):
        code = self.remote_code.get().strip()
        if not code:
            self.remote_status.configure(text="请先粘贴 OpenClaw 设置码。", fg=RED)
            return
        self.remote_code.delete(0, "end")
        self.remote_status.configure(text="正在验证设置码…", fg=MUTED)
        self.remote_task = self.pool.submit(openclaw.pair_node, setup_code=code)
        self.poll_remote()

    def start_openclaw_node(self):
        """Start the saved remote node without requiring the panel to be open."""
        if self.openclaw_node and self.openclaw_node.is_running():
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

    def toggle_openclaw(self):
        if self.openclaw_node:
            self.remote_task = self.pool.submit(self.openclaw_node.stop)
            self.remote_status.configure(text="正在断开…", fg=MUTED)
            return
        self.start_openclaw_node()

    def remote_event(self, record):
        if record["command"] == "clawslip.print":
            status = record["result"].get("status")
            detail = {"preview": "已保存远程预览", "sent": "打印机已应答"}.get(
                status, "发送失败，请检查设备"
            )
            self.remote_updates.append(("connected", detail))

    def poll_remote(self):
        self.remote_timer = None
        self.set_widget_state(self.remote_pair, "disabled")
        self.set_widget_state(self.remote_clear, "disabled")
        if self.remote_task:
            self.set_widget_state(self.remote_toggle, "disabled")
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

    def startup(self):
        self.enable_tray()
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
        self.button(665, 16, 106, "后台运行", self.hide, WHITE, MUTED)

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
