"""About panel with version update checks and sponsor QR codes."""

import threading
import tkinter as tk
import webbrowser
from collections import deque
from pathlib import Path

from PIL import Image, ImageTk

from clawslip import __version__, updates
from clawslip.desktop_ui import INK, LIGHT, MUTED, RED, WHITE, font

SPONSOR_DIR = Path(__file__).resolve().parents[1] / "docs/sponsor"
UPDATE_ACCENT_BG = "#FFF0EB"
UPDATE_ACCENT_FG = "#C63928"


def _load_qr(path: Path, size: int = 160):
    if not path.exists():
        return None
    with Image.open(path) as image:
        return ImageTk.PhotoImage(
            image.convert("RGB").resize((size, size), Image.Resampling.LANCZOS)
        )


class AboutMixin:
    def about_controls(self):
        panel = self.about_panel
        self.update_events = deque()
        self.update_timer = None
        self.update_checking = False
        self.latest_release_url = updates.RELEASES_PAGE
        self.qr_images = []

        self.label(38, 34, "关于 ClawSlip", 21, True, parent=panel)
        self.button(326, 30, 96, "返回预览", self.hide_about, WHITE, parent=panel)
        self.label(
            38,
            76,
            f"ClawSlip · 小票蟹   v{__version__}",
            14,
            False,
            MUTED,
            panel,
        )
        self.button(
            312,
            70,
            110,
            "GitHub 主页",
            self.open_repo_page,
            WHITE,
            MUTED,
            30,
            panel,
        )

        self.label(38, 118, "版本更新", 16, True, parent=panel)
        self.update_status = self.label(
            38, 148, f"当前版本 v{__version__}，点下方按钮检查更新。", 14, False, MUTED, panel
        )
        self.update_status.configure(wraplength=384, anchor="nw", justify="left")
        self.update_status.place_configure(width=384, height=44)

        self.check_update_button = self.button(
            38,
            198,
            184,
            "检查更新",
            self.check_updates_now,
            WHITE,
            INK,
            34,
            panel,
        )
        self.open_release_button = self.button(
            238,
            198,
            184,
            "打开下载页",
            self.open_release_page,
            WHITE,
            MUTED,
            34,
            panel,
        )

        tk.Frame(panel, bg="#E5D8C5").place(x=38, y=252, width=384, height=1)

        self.label(38, 270, "赞助支持", 16, True, parent=panel)
        intro = self.label(
            38,
            300,
            "如果 ClawSlip 帮你的桌边喵喵机派上了用场，欢迎请作者喝杯咖啡、添卷热敏纸。",
            13,
            False,
            MUTED,
            panel,
        )
        intro.configure(wraplength=384, anchor="nw", justify="left")
        intro.place_configure(width=384, height=42)

        for x, filename, title in (
            (38, "alipay.png", "支付宝"),
            (240, "wechat.png", "微信赞赏"),
        ):
            card = tk.Frame(panel, bg=WHITE)
            card.place(x=x, y=350, width=182, height=202)
            photo = _load_qr(SPONSOR_DIR / filename, 160)
            if photo is not None:
                self.qr_images.append(photo)
                tk.Label(card, image=photo, bg=WHITE, bd=0).place(x=11, y=10)
            else:
                tk.Label(
                    card,
                    text="收款码见\nGitHub 主页",
                    bg=WHITE,
                    fg=MUTED,
                    font=font(13),
                ).place(x=44, y=68)
            tk.Label(
                card,
                text=title,
                bg=WHITE,
                fg=INK,
                font=font(13, True),
            ).place(x=0, y=174, width=182)

        footer = self.label(
            38,
            564,
            "MIT License  ·  youtiaostudio",
            12,
            False,
            MUTED,
            panel,
        )
        footer.configure(anchor="center")
        footer.place_configure(width=384)

    def show_about(self):
        if self.about_panel.winfo_manager():
            self.hide_about()
            return
        if self.remote_panel.winfo_manager():
            self.hide_remote()
        self.about_panel.place(x=490, y=68, width=460, height=592)
        self.about_panel.lift()

    def hide_about(self):
        self.about_panel.place_forget()

    def open_repo_page(self):
        webbrowser.open(updates.REPO_URL)

    def open_release_page(self):
        webbrowser.open(self.latest_release_url)

    def check_updates_now(self):
        self.start_update_check(silent=False)

    def start_update_check(self, *, silent: bool = True):
        if self.update_checking:
            return
        self.update_checking = True
        if not silent:
            self.set_widget_state(self.check_update_button, "disabled")
            self.update_status.configure(text="正在检查 GitHub 最新版本…", fg=MUTED)

        def worker():
            try:
                info = updates.check_latest()
                self.update_events.append(("ok", info, silent))
            except updates.UPDATE_ERRORS as exc:
                self.update_events.append(("err", str(exc), silent))

        threading.Thread(
            target=worker, name="clawslip-update-check", daemon=True
        ).start()
        if self.update_timer is None:
            self.update_timer = self.root.after(150, self.poll_updates)

    def poll_updates(self):
        self.update_timer = None
        while self.update_events:
            kind, payload, silent = self.update_events.popleft()
            self.update_checking = False
            self.set_widget_state(self.check_update_button, "normal")
            if kind == "ok":
                self._apply_update_result(payload, silent=silent)
            elif not silent:
                self.update_status.configure(
                    text=f"检查更新失败：{payload}", fg=RED
                )
        if self.update_checking:
            self.update_timer = self.root.after(150, self.poll_updates)

    def _apply_update_result(self, info: dict, *, silent: bool):
        self.latest_release_url = info.get("url") or updates.RELEASES_PAGE
        if info.get("hasUpdate"):
            tag = info["tag"]
            self.about_button.configure(text="有新版本")
            self.button_color(self.about_button, UPDATE_ACCENT_BG)
            self.update_status.configure(
                text=f"发现新版本 {tag}（当前 v{info['current']}），点「打开下载页」更新。",
                fg=UPDATE_ACCENT_FG,
            )
            self.button_color(self.open_release_button, INK)
            self.report(f"发现新版本 {tag}，点顶部「有新版本」查看。")
        else:
            self.about_button.configure(text="关于")
            self.button_color(self.about_button, LIGHT)
            self.button_color(self.open_release_button, WHITE)
            if not silent or self.about_panel.winfo_manager():
                self.update_status.configure(
                    text=f"当前已是最新版本 v{info['current']}。", fg=MUTED
                )
