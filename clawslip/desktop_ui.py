"""Shared Tk styling, window chrome, and rounded widget helpers."""

import tkinter as tk
from contextlib import suppress
from tkinter import ttk

import win32con as wc
import win32gui as gui
from PIL import Image, ImageDraw, ImageTk

from clawslip.slip import BRAND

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


def make_switch_images():
    images = []
    for color, x in (("#C2CCD6", 2), ("#168569", 14)):
        switch = Image.new("RGBA", (90, 54))
        pen = ImageDraw.Draw(switch)
        pen.rounded_rectangle((0, 0, 89, 53), 27, fill=color)
        pen.ellipse((3 * x, 6, 3 * x + 41, 47), fill=WHITE)
        images.append(
            ImageTk.PhotoImage(switch.resize((30, 18), Image.Resampling.LANCZOS))
        )
    return images


class UiMixin:
    def header(self):
        # The Tk wrapper retains its native taskbar entry, system menu and Alt+F4.
        root = self.root
        bar = tk.Frame(root, bg=WHITE)
        bar.place(x=0, y=0, width=950, height=67)
        self.brand = logo(BRAND / "png/clawslip-horizontal.png", 140)
        mark = tk.Label(bar, image=self.brand, bg=WHITE, bd=0)
        mark.place(x=24, rely=0.5, anchor="w")
        for area in (bar, mark):
            area.bind("<ButtonPress-1>", self.start_drag)
            area.bind("<B1-Motion>", self.do_drag)
            area.bind("<ButtonRelease-1>", self.end_drag)
        tk.Checkbutton(
            bar,
            text="  开机自启",
            image=self.switch_images[0],
            selectimage=self.switch_images[1],
            compound="left",
            indicatoron=False,
            relief="flat",
            offrelief="flat",
            selectcolor=WHITE,
            bd=0,
            variable=self.launch_at_login,
            command=self.save_launch_at_login,
            font=font(14),
            bg=WHITE,
            fg=MUTED,
            activebackground=WHITE,
            cursor="hand2",
        ).place(x=178, y=18, height=30)
        self.button(294, 16, 136, "复制安装提示词", self.copy_prompt, WHITE, MUTED)
        self.remote_button = self.button(
            440, 16, 150, "远程 OpenClaw", self.show_remote
        )
        self.about_button = self.button(
            600, 16, 84, "关于", self.show_about, LIGHT, INK
        )
        self.about_button.faces["#FFF0EB"] = (
            self.rounded(84, 34, "#FFF0EB"),
            self.rounded(84, 34, "#FFE0D5"),
            "#C63928",
        )
        tk.Frame(root, bg="#E7EBF0").place(x=0, y=67, width=950, height=1)
        tk.Frame(root, bg="#E7EBF0").place(x=798, y=22, width=1, height=22)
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
        with suppress(gui.error, tk.TclError):
            hwnd = gui.GetParent(self.root.winfo_id())
            if not hwnd:
                return
            style = gui.GetWindowLong(hwnd, wc.GWL_STYLE)
            if style & wc.WS_CAPTION:
                gui.SetWindowLong(
                    hwnd,
                    wc.GWL_STYLE,
                    style & ~(wc.WS_CAPTION | wc.WS_THICKFRAME | wc.WS_MAXIMIZEBOX),
                )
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

    def start_drag(self, event):
        self._drag_offset = (
            event.x_root - self.root.winfo_x(),
            event.y_root - self.root.winfo_y(),
        )

    def do_drag(self, event):
        offset = getattr(self, "_drag_offset", None)
        if offset is None:
            return
        x = event.x_root - offset[0]
        y = event.y_root - offset[1]
        self.root.geometry(f"+{x}+{y}")

    def end_drag(self, _event=None):
        self._drag_offset = None

    drag = start_drag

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
            widget.configure(
                image=widget.disabled_face if state == "disabled" else widget.face[0]
            )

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
