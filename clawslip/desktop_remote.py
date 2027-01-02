"""Remote OpenClaw panel and node lifecycle mixin for the desktop client."""

import tkinter as tk
from collections import deque
from tkinter import messagebox

from clawslip import openclaw, service
from clawslip.desktop_prompts import OPENCLAW_NOTIFY_PROMPT, OPENCLAW_SETUP_CMD
from clawslip.desktop_ui import INK, MUTED, RED, WHITE, font


class RemoteOpenClawMixin:
    def copy_openclaw_command(self):
        try:
            self.root.clipboard_clear()
            self.root.clipboard_append(OPENCLAW_SETUP_CMD)
        except tk.TclError:
            self.remote_status.configure(text="剪贴板暂不可用，请稍后重试。", fg=RED)
            return
        self.remote_status.configure(
            text="已复制命令，在 OpenClaw 服务器执行即可拿到设置码。", fg=MUTED
        )

    def copy_openclaw_prompt(self):
        try:
            self.root.clipboard_clear()
            self.root.clipboard_append(OPENCLAW_NOTIFY_PROMPT)
        except tk.TclError:
            self.remote_status.configure(text="剪贴板暂不可用，请稍后重试。", fg=RED)
            return
        self.remote_status.configure(
            text="已复制通知规则，粘贴给 OpenClaw 即可直接打印。", fg=MUTED
        )

    def remote_controls(self):
        panel = self.remote_panel
        self.label(38, 40, "远程 OpenClaw", 21, True, parent=panel)
        self.button(326, 36, 96, "返回预览", self.hide_remote, WHITE, parent=panel)
        self.label(38, 110, "01   获取设置码（无需装插件）", 16, True, parent=panel)
        self.label(
            38,
            146,
            "在 Gateway 机器运行以下命令，复制输出：",
            14,
            False,
            MUTED,
            panel,
        )
        self.label(38, 178, OPENCLAW_SETUP_CMD, 15, True, parent=panel)
        self.button(
            38,
            212,
            184,
            "复制获取命令",
            self.copy_openclaw_command,
            WHITE,
            INK,
            34,
            panel,
        )
        self.button(
            238,
            212,
            184,
            "复制通知规则",
            self.copy_openclaw_prompt,
            WHITE,
            MUTED,
            34,
            panel,
        )
        self.label(38, 266, "02   粘贴设置码并连接", 16, True, parent=panel)
        self.remote_code = tk.Entry(
            panel, show="●", font=font(14), relief="flat", bg=WHITE, fg=INK
        )
        self.remote_code.place(x=38, y=304, width=246, height=40)
        self.remote_code.bind("<Return>", lambda _: self.remote_pair.invoke())
        self.remote_pair = self.button(
            294, 304, 128, "配对并连接", self.pair_openclaw, INK, WHITE, 40, panel
        )
        self.label(
            38,
            360,
            "配对后直接用原生通知出纸。设置码请勿发给 AI。",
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
        if hasattr(self, "about_panel") and self.about_panel.winfo_manager():
            self.hide_about()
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
        if record["command"] in ("clawslip.print", "system.notify"):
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
