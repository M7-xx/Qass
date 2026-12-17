"""Qass — a small, clean video toolbox.

Merge · Trim · Crop · Text · Speed · Audio · Blur, with a built-in player that previews every edit,
chaining between tools, export presets, drag & drop, Streamable sharing, English / Arabic.
"""
import copy
import json
import os
import queue
import sys
import shutil
import tempfile
import threading
import tkinter as tk
import tkinter.font as tkfont
import webbrowser
from tkinter import filedialog, messagebox

import customtkinter as ctk
import numpy as np
from PIL import Image, ImageTk

from . import engine
from . import i18n
from . import streamable
from . import textart
from . import updater
from .engine import fmt_time
from .i18n import T, anchor, side
from .player import Item, Player, Timeline

try:  # drag & drop is optional: the app still works without it
    from tkinterdnd2 import DND_FILES, TkinterDnD
    _Base = type("DnDCTk", (ctk.CTk, TkinterDnD.DnDWrapper), {})
    HAS_DND = True
except Exception:
    _Base, HAS_DND = ctk.CTk, False

from . import __version__, APP_NAME, REPO
# Bundled files: inside the .exe they live in _MEIPASS, from source in the repo's assets folder.
RES_DIR = os.path.join(getattr(sys, "_MEIPASS", os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                       "assets")
VIDEO_EXTS = "*.mp4 *.mov *.mkv *.avi *.webm *.m4v *.wmv *.flv *.ts"

# Themes. Amber is the "cut" colour (kept parts, the Export button); the rest stays neutral,
# so the video itself is the colourful part of the window.
THEMES = {
    "dark": dict(SIDE="#0f0f11", BG="#0f0f11", PANEL="#151517", CARD="#1a1a1d", RAISED="#1f1f23",
                 HOVER="#2a2a2f", FIELD="#26262b", KEY="#2e2e34", BORDER="#26262b", TEXT="#ededef",
                 SECOND="#a1a1a9", MUTED="#7d7d86", PLAYER_BG="#000000", SHADE="#0a0a0c",
                 SEG_SEL="#34343b", SEG_HOVER="#3c3c44", TRACK="#2e2e33", SWITCH_OFF="#3a3a40",
                 PRIMARY="#ededef", PRIMARY_HOVER="#ffffff", ON_PRIMARY="#0f0f11", SEL="#2a2418",
                 SEL_HOVER="#352d1d", SEL_BORDER="#5c4719", ACCENT_INK="#f5a524"),
    "light": dict(SIDE="#f4f3ef", BG="#f4f3ef", PANEL="#ffffff", CARD="#ffffff", RAISED="#efeee9",
                  HOVER="#e4e3dd", FIELD="#e7e6e0", KEY="#deddd6", BORDER="#e2e1db", TEXT="#18181b",
                  SECOND="#52525a", MUTED="#6b6b73", PLAYER_BG="#000000", SHADE="#f4f3ef",
                  SEG_SEL="#ffffff", SEG_HOVER="#f7f6f2", TRACK="#dddcd5", SWITCH_OFF="#cfcec8",
                  PRIMARY="#18181b", PRIMARY_HOVER="#2c2c30", ON_PRIMARY="#ffffff", SEL="#fdf1dc",
                  SEL_HOVER="#fbe8c4", SEL_BORDER="#eec27a", ACCENT_INK="#9a5b00"),
}
ACCENT = "#f5a524"      # amber: kept parts, selection, the Export button
ACCENT_HOVER = "#e8981a"
ON_ACCENT = "#1a1206"
GOOD = "#3fb27f"
BAD = "#e5484d"
THEME = "dark"


def apply_theme(name):
    """Set the colour globals the widgets read when they are built."""
    global THEME
    THEME = name if name in THEMES else "dark"
    g = globals()
    g.update(THEMES[THEME])
    g["BLUR_BOX"] = ACCENT
    g["TRIM_COL"] = ACCENT
    ctk.set_appearance_mode("light" if THEME == "light" else "dark")


apply_theme("dark")

SETTINGS_FILE = os.path.join(streamable.app_data_dir(), "settings.json")
ALL_FEATURES = ["merge", "trim", "crop", "text", "speed", "audio", "blur"]
DEFAULT_SETTINGS = {"lang": "en", "theme": "dark", "save_mode": "merge", "resolution": 0, "quality": "high",
                    "format": "mp4", "monitor_volume": 1.0, "monitor_mute": False, "auto_share": False,
                    "browser": "auto", "order": list(ALL_FEATURES), "disabled": [],
                    "encoder": "auto", "last_dir": "", "check_updates": True, "last_update_check": 0}


def load_settings():
    try:
        with open(SETTINGS_FILE, encoding="utf-8") as f:
            s = {**DEFAULT_SETTINGS, **json.load(f)}
    except Exception:
        s = json.loads(json.dumps(DEFAULT_SETTINGS))
    s["order"] = [k for k in s["order"] if k in ALL_FEATURES] + \
                 [k for k in ALL_FEATURES if k not in s["order"]]
    return s


def save_settings(s):
    try:
        with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
            json.dump(s, f)
    except OSError:
        pass


# Type: Segoe UI Variable on Windows 11, Segoe UI on Windows 10 (and for Arabic, which it covers).
# Emphasis uses the Semibold face instead of bold; hierarchy comes from size and colour.
_FAMILIES = {}


def _pick_family(kind):
    if kind in _FAMILIES:
        return _FAMILIES[kind]
    fams = set(tkfont.families())
    wants = {
        "ui": ["Segoe UI Variable Text", "Segoe UI", "Inter", "DejaVu Sans"],
        "semi": ["Segoe UI Variable Text Semibold", "Segoe UI Semibold", "Inter Medium", "Inter SemiBold"],
        "display": ["Segoe UI Variable Display Semibold", "Segoe UI Semibold", "Inter Display Medium",
                    "Inter Medium"],
        "mono": ["Cascadia Mono", "Consolas", "JetBrains Mono", "DejaVu Sans Mono"],
        "ar": ["Segoe UI", "IBM Plex Sans Arabic", "Noto Sans Arabic", "DejaVu Sans"],
        "ar_semi": ["Segoe UI Semibold", "IBM Plex Sans Arabic SemiBold", "Noto Sans Arabic SemiBold"],
    }[kind]
    _FAMILIES[kind] = next((f for f in wants if f in fams), "")
    return _FAMILIES[kind]


def font(size=13, weight="normal", kind=None):
    """weight 'bold' means semibold. kind: 'display' for page titles, 'mono' for figures."""
    semi = weight == "bold"
    if kind == "mono":
        return ctk.CTkFont(family=_pick_family("mono") or "Consolas", size=size)
    if i18n.rtl():
        fam = _pick_family("ar_semi") if semi else _pick_family("ar")
        if fam:
            return ctk.CTkFont(family=fam, size=size)
        return ctk.CTkFont(family=_pick_family("ar") or "Segoe UI", size=size, weight=weight)
    if kind == "display":
        fam = _pick_family("display")
    else:
        fam = _pick_family("semi") if semi else _pick_family("ui")
    if fam:
        return ctk.CTkFont(family=fam, size=size)
    return ctk.CTkFont(family="Segoe UI", size=size, weight=weight)


# Icons: Lucide line icons (ISC licence) stored as white masks and tinted to the theme.
ICON_DIR = os.path.join(RES_DIR, "ui")
_ICONS = {}
_MASKS = {}


def _role_color(role):
    return {"text": TEXT, "second": SECOND, "muted": MUTED, "accent": ACCENT, "ink": ACCENT_INK,
            "dark": ON_ACCENT, "on_primary": ON_PRIMARY}.get(role, role)


def icon_img(name, role="second", size=18):
    """CTkImage of a Lucide icon in a text role ('text', 'second', 'muted', 'accent') or a colour."""
    color = _role_color(role)
    key = (name, color, size)
    if key not in _ICONS:
        try:
            if name not in _MASKS:
                _MASKS[name] = Image.open(os.path.join(ICON_DIR, f"{name}.png")).convert("RGBA").getchannel("A")
            alpha = _MASKS[name]
            im = Image.new("RGBA", alpha.size, color)
            im.putalpha(alpha)
            _ICONS[key] = ctk.CTkImage(im, im, size=(size, size))
        except (OSError, ValueError):
            _ICONS[key] = None
    return _ICONS[key]


def icon_photo(name, role="second", size=28):
    """Plain Tk PhotoImage of an icon, for drawing on a canvas."""
    color = _role_color(role)
    key = ("photo", name, color, size)
    if key not in _ICONS:
        try:
            alpha = Image.open(os.path.join(ICON_DIR, f"{name}.png")).convert("RGBA").getchannel("A")
            im = Image.new("RGBA", alpha.size, color)
            im.putalpha(alpha)
            _ICONS[key] = ImageTk.PhotoImage(im.resize((size, size), Image.LANCZOS))
        except OSError:
            _ICONS[key] = None
    return _ICONS[key]


def icon(name, size=15):
    """Kept for older callers: returns (text, font) of an empty label; use icon_img instead."""
    return "", font(size)


def icon_button(master, name, command, size=32, icon_size=18, role="second", **kw):
    opts = dict(fg_color="transparent", hover_color=RAISED, text_color=SECOND)
    opts.update(kw)
    img = icon_img(name, role, icon_size)
    return ctk.CTkButton(master, text="" if img else "•", image=img, width=size, height=size,
                         corner_radius=8, command=command, **opts)


def fmt_tc(t):
    """0:05.40 style time with hundredths, for the player."""
    t = max(0.0, t or 0.0)
    m, sec = divmod(t, 60)
    return f"{int(m)}:{sec:05.2f}"


def video_types():
    return [(T("video_files"), VIDEO_EXTS), (T("all_files"), "*.*")]


def ghost_button(master, text, command, width=110, height=32, icon_name=None, icon_after=False, **kw):
    """Secondary button: raised surface, hairline, primary text."""
    img = icon_img(icon_name, "second", 16) if icon_name else None
    b = ctk.CTkButton(master, text=text, command=command, width=width, height=height,
                      font=font(13), fg_color=RAISED, hover_color=HOVER, border_width=1,
                      border_color=BORDER, text_color=TEXT, corner_radius=8, image=img,
                      compound=side("right" if icon_after else "left"), **kw)
    return b


def primary_button(master, text, command, width=180, height=36, **kw):
    return ctk.CTkButton(master, text=text, command=command, width=width, height=height,
                         font=font(13, "bold"), fg_color=PRIMARY, hover_color=PRIMARY_HOVER,
                         text_color=ON_PRIMARY, corner_radius=8, **kw)


def accent_button(master, text, command, width=120, height=36, **kw):
    return ctk.CTkButton(master, text=text, command=command, width=width, height=height,
                         font=font(13, "bold"), fg_color=ACCENT, hover_color=ACCENT_HOVER,
                         text_color=ON_ACCENT, text_color_disabled=ON_ACCENT, corner_radius=8, **kw)


def segmented(master, values, command, height=32):
    return ctk.CTkSegmentedButton(master, values=values, command=command, font=font(13),
                                  height=height, corner_radius=8, selected_color=SEG_SEL,
                                  selected_hover_color=SEG_HOVER, unselected_color=RAISED,
                                  unselected_hover_color=HOVER, fg_color=RAISED,
                                  text_color=TEXT)


def option_menu(master, values, width=200, command=None, **kw):
    return ctk.CTkOptionMenu(master, values=values, width=width, height=32, font=font(13),
                             corner_radius=8, fg_color=RAISED, button_color=RAISED,
                             button_hover_color=HOVER, text_color=TEXT, dropdown_font=font(13),
                             dropdown_fg_color=CARD, dropdown_hover_color=RAISED,
                             dropdown_text_color=TEXT, command=command, **kw)


def switch(master, text, command=None, **kw):
    return ctk.CTkSwitch(master, text=text, command=command, font=font(13), text_color=TEXT,
                         progress_color=ACCENT, button_color="#ffffff", button_hover_color="#ffffff",
                         fg_color=SWITCH_OFF, switch_width=36, switch_height=20, **kw)


def slider(master, from_, to, command=None, width=150, **kw):
    return ctk.CTkSlider(master, from_=from_, to=to, width=width, height=16, button_color=TEXT,
                         button_hover_color=SECOND, progress_color=ACCENT, fg_color=TRACK,
                         command=command, **kw)


def keycap(master, text, bg=None):
    """Small keycap, the signature detail for shortcuts."""
    return ctk.CTkLabel(master, text=text, font=font(11, kind="mono"), text_color=SECOND,
                        fg_color=bg or KEY, corner_radius=4, height=20, width=max(20, 8 * len(text) + 8))


class KeyButton(ctk.CTkFrame):
    """Secondary button with its keyboard shortcut shown as a keycap, e.g. [Start here  I]."""

    def __init__(self, master, text, key, command, height=32):
        super().__init__(master, fg_color=RAISED, corner_radius=8, border_width=1,
                         border_color=BORDER, height=height)
        self.command = command
        inner = ctk.CTkFrame(self, fg_color="transparent")
        inner.place(relx=0.5, rely=0.5, anchor="center")
        self.lbl = ctk.CTkLabel(inner, text=text, font=font(13, "bold"), text_color=TEXT, fg_color="transparent")
        self.lbl.pack(side=side("left"), padx=(0, 8) if not i18n.mirrored() else (8, 0))
        self.cap = keycap(inner, key)
        self.cap.pack(side=side("left"))
        self.configure(width=max(120, len(text) * 8 + 56))
        for w in (self, inner, self.lbl, self.cap):
            w.bind("<Enter>", lambda e: self.configure(fg_color=HOVER))
            w.bind("<Leave>", lambda e: self.configure(fg_color=RAISED))
            if w is not self:
                w.bind("<Enter>", lambda e, w=w: self.configure(fg_color=HOVER), add="+")
            w.bind("<Button-1>", lambda e: self.command())
            w.configure(cursor="hand2")


def row(master, pady=(12, 0)):
    r = ctk.CTkFrame(master, fg_color="transparent")
    r.pack(fill="x", pady=pady)
    return r


def label(master, text, width=0, muted=True, size=13, weight="normal", color=None):
    return ctk.CTkLabel(master, text=text, width=width, anchor=anchor("w"), font=font(size, weight),
                        text_color=color or (SECOND if muted else TEXT))


def hint_label(master, text="", wrap=256):
    """Small muted help text that wraps inside the settings column."""
    h = ctk.CTkLabel(master, text=text, anchor=anchor("w"), font=font(12), text_color=MUTED,
                     justify="right" if i18n.rtl() else "left", wraplength=wrap)
    return h


def big_button(master, text, command, height=40, icon_name=None):
    """A wide secondary button (Start here / End here)."""
    img = icon_img(icon_name, "second", 16) if icon_name else None
    return ctk.CTkButton(master, text=text, command=command, height=height, font=font(13, "bold"),
                         fg_color=RAISED, hover_color=HOVER, border_width=1, border_color=BORDER,
                         text_color=TEXT, corner_radius=8, image=img, compound=side("left"))


def set_window_icon(win):
    """Use the Qass icon on a window (CustomTkinter puts its own on new windows first)."""
    ico = os.path.join(RES_DIR, "qass.ico")
    if sys.platform != "win32" or not os.path.exists(ico):
        return

    def apply():
        try:
            win.iconbitmap(ico)
        except tk.TclError:
            pass
    win.after(260, apply)


def rec_pill(master):
    """The 'Recommended' mark: a small amber star with the word."""
    return ctk.CTkLabel(master, text=" " + T("recommended"), image=icon_img("star", "ink", 12),
                        compound=side("left"), font=font(11, "bold"), text_color=ACCENT_INK,
                        fg_color=SEL, corner_radius=9, height=18, padx=6)


class RadioList(ctk.CTkFrame):
    """Options as a column of rows; the chosen one is outlined in amber. Each option is
    (label, value, note or None, recommended)."""

    def __init__(self, master, options, value, command, row_h=36):
        super().__init__(master, fg_color="transparent")
        self.command = command
        self.value = value
        self.rows = {}
        for text, val, note, rec in options:
            r = ctk.CTkFrame(self, corner_radius=8, border_width=1, height=row_h + (14 if note else 0),
                             cursor="hand2")
            r.pack(fill="x", pady=(0, 6))
            r.pack_propagate(False)
            dot = ctk.CTkFrame(r, width=16, height=16, corner_radius=8, border_width=2)
            dot.pack(side=side("left"), padx=(12, 10) if not i18n.mirrored() else (10, 12))
            txt = ctk.CTkFrame(r, fg_color="transparent")
            txt.pack(side=side("left"), fill="x", expand=True)
            name = ctk.CTkLabel(txt, text=text, font=font(13), text_color=TEXT, anchor=anchor("w"), height=18)
            name.pack(fill="x")
            parts = [r, dot, txt, name]
            if note:
                n = ctk.CTkLabel(txt, text=note, font=font(11), text_color=MUTED, anchor=anchor("w"), height=14)
                n.pack(fill="x")
                parts.append(n)
            if rec:
                pill = rec_pill(r)        # packed ahead of the text so it always gets its room
                pill.pack(side=side("right"), padx=(0, 10) if not i18n.mirrored() else (10, 0), before=txt)
                parts.append(pill)
            for w in parts:
                w.bind("<Button-1>", lambda e, v=val: self.set(v, fire=True))
                w.bind("<Enter>", lambda e, v=val: self._paint(v, hover=True))
                w.bind("<Leave>", lambda e, v=val: self._paint(v))
            self.rows[val] = (r, dot)
        for v in self.rows:
            self._paint(v)

    def _paint(self, v, hover=False):
        r, dot = self.rows[v]
        on = v == self.value
        try:
            r.configure(fg_color=SEL if on else (HOVER if hover else RAISED),
                        border_color=ACCENT if on else BORDER)
            dot.configure(fg_color=ACCENT if on else "transparent",
                          border_color=ACCENT if on else MUTED)
        except tk.TclError:
            pass

    def set(self, v, fire=False):
        old, self.value = self.value, v
        for k in (old, v):
            if k in self.rows:
                self._paint(k)
        if fire and self.command and old != v:
            self.command(v)

    def get(self):
        return self.value


class Chips(ctk.CTkFrame):
    """A small grid of toggle chips (one chosen). options: (label, value, recommended)."""

    def __init__(self, master, options, value, command, cols=3, height=32):
        super().__init__(master, fg_color="transparent")
        self.command, self.value, self.btns = command, value, {}
        for i, (text, val, rec) in enumerate(options):
            b = ctk.CTkButton(self, text=text, height=height, corner_radius=8, border_width=1,
                              font=font(12, "bold"), compound=side("left"),
                              command=lambda v=val: self.set(v, fire=True))
            b._rec = rec
            b.grid(row=i // cols, column=i % cols, sticky="ew", padx=(0, 6) if i % cols < cols - 1 else 0,
                   pady=(0, 6))
            self.btns[val] = b
        for c in range(cols):
            self.grid_columnconfigure(c, weight=1, uniform="chips")
        self._paint()

    def _paint(self):
        for v, b in self.btns.items():
            on = v == self.value
            b.configure(fg_color=SEL if on else RAISED, hover_color=SEL_HOVER if on else HOVER,
                        border_color=ACCENT if on else BORDER, text_color=TEXT,
                        image=icon_img("star", "ink", 12) if b._rec else None)

    def set(self, v, fire=False):
        old, self.value = self.value, v
        self._paint()
        if fire and self.command and old != v:
            self.command(v)

    def get(self):
        return self.value


class Choice(ctk.CTkToplevel):
    """Small modal dialog with a message and a column of buttons. .result is the value."""

    def __init__(self, parent, title, message, options):
        super().__init__(parent, fg_color=CARD)
        self.result = None
        self.title(APP_NAME)
        self.resizable(False, False)
        self.transient(parent)
        ctk.CTkLabel(self, text=title, font=font(17, "bold"), text_color=TEXT,
                     anchor=anchor("w")).pack(fill="x", padx=24, pady=(24, 4))
        ctk.CTkLabel(self, text=message, font=font(13), text_color=SECOND, anchor=anchor("w"),
                     justify="right" if i18n.rtl() else "left", wraplength=380).pack(
            fill="x", padx=24, pady=(0, 20))
        for text, value, primary in options:
            if primary:
                b = primary_button(self, text, lambda v=value: self._pick(v), height=36)
            else:
                b = ghost_button(self, text, lambda v=value: self._pick(v), height=36)
            b.pack(fill="x", padx=24, pady=(0, 8))
        ctk.CTkButton(self, text=T("cancel"), height=32, font=font(13), fg_color="transparent",
                      hover_color=RAISED, text_color=SECOND, corner_radius=8,
                      command=self.destroy).pack(fill="x", padx=24, pady=(0, 20))
        self.update_idletasks()
        w, h = 430, self.winfo_reqheight()
        x = parent.winfo_rootx() + (parent.winfo_width() - w) // 2
        y = parent.winfo_rooty() + (parent.winfo_height() - h) // 3
        self.geometry(f"{w}x{h}+{max(0, x)}+{max(0, y)}")
        self.after(10, self._grab)
        self.bind("<Escape>", lambda e: self.destroy())
        set_window_icon(self)

    def _grab(self):
        try:
            self.grab_set()
            self.focus_force()
        except tk.TclError:
            pass

    def _pick(self, v):
        self.result = v
        self.destroy()

    @classmethod
    def ask(cls, parent, title, message, options):
        d = cls(parent, title, message, options)
        parent.wait_window(d)
        return d.result


class ToolPicker(ctk.CTkToplevel):
    """'Continue editing in': the other tools as tiles with what each one does."""

    def __init__(self, parent, tools, chain):
        super().__init__(parent, fg_color=CARD)
        self.result = None
        self.title(APP_NAME)
        self.resizable(False, False)
        self.transient(parent)
        pad = 24
        ctk.CTkLabel(self, text=T("continue_title"), font=font(18, "bold", kind="display"), text_color=TEXT,
                     anchor=anchor("w")).pack(fill="x", padx=pad, pady=(22, 4))
        ctk.CTkLabel(self, text=T("continue_body"), font=font(13), text_color=SECOND, anchor=anchor("w"),
                     justify="right" if i18n.rtl() else "left", wraplength=440).pack(fill="x", padx=pad)
        if chain:
            arrow = " ← " if i18n.rtl() else " → "
            ctk.CTkLabel(self, text=T("so_far", steps=arrow.join(chain)), font=font(12), text_color=ACCENT_INK,
                         anchor=anchor("w")).pack(fill="x", padx=pad, pady=(8, 0))
        grid = ctk.CTkFrame(self, fg_color="transparent")
        grid.pack(fill="x", padx=pad, pady=(16, 8))
        for n, key in enumerate(tools):
            tile = ctk.CTkFrame(grid, fg_color=RAISED, corner_radius=10, border_width=1, border_color=BORDER,
                                height=64, cursor="hand2")
            tile.grid(row=n // 2, column=n % 2, sticky="ew", padx=(0, 8) if n % 2 == 0 else 0, pady=(0, 8))
            tile.pack_propagate(False)
            ic = ctk.CTkLabel(tile, text="", image=icon_img(key, "text", 20), width=36, height=36,
                              fg_color=SEL, corner_radius=8)
            ic.pack(side=side("left"), padx=12)
            txt = ctk.CTkFrame(tile, fg_color="transparent")
            txt.pack(side=side("left"), fill="x", expand=True, pady=10)
            name = ctk.CTkLabel(txt, text=T(PAGE_CLASSES[key].nav_key), font=font(14, "bold"), text_color=TEXT,
                                anchor=anchor("w"), height=20)
            name.pack(fill="x")
            desc = ctk.CTkLabel(txt, text=T("desc_" + key), font=font(11), text_color=MUTED, anchor=anchor("w"),
                                height=16)
            desc.pack(fill="x")
            for w in (tile, ic, txt, name, desc):
                w.bind("<Button-1>", lambda e, k=key: self._pick(k))
                w.bind("<Enter>", lambda e, t=tile: t.configure(fg_color=HOVER, border_color=ACCENT))
                w.bind("<Leave>", lambda e, t=tile: t.configure(fg_color=RAISED, border_color=BORDER))
        grid.grid_columnconfigure((0, 1), weight=1, uniform="tiles")
        ctk.CTkButton(self, text=T("cancel"), height=32, font=font(13), fg_color="transparent",
                      hover_color=RAISED, text_color=SECOND, corner_radius=8,
                      command=self.destroy).pack(padx=pad, pady=(0, 18))
        self.update_idletasks()
        w, h = 500, self.winfo_reqheight()
        x = parent.winfo_rootx() + (parent.winfo_width() - w) // 2
        y = parent.winfo_rooty() + (parent.winfo_height() - h) // 3
        self.geometry(f"{w}x{h}+{max(0, x)}+{max(0, y)}")
        self.bind("<Escape>", lambda e: self.destroy())
        self.after(10, self._grab)
        set_window_icon(self)

    def _grab(self):
        try:
            self.grab_set()
            self.focus_force()
        except tk.TclError:
            pass

    def _pick(self, k):
        self.result = k
        self.destroy()


class SwitchDialog(ctk.CTkToplevel):
    """Switching tools with a video open: bring it along, or keep the tools separate."""

    def __init__(self, parent, tool):
        super().__init__(parent, fg_color=CARD)
        self.result, self.remember = None, False
        self.title(APP_NAME)
        self.resizable(False, False)
        self.transient(parent)
        pad = 24
        ctk.CTkLabel(self, text=T("switch_title", tool=tool), font=font(18, "bold", kind="display"),
                     text_color=TEXT, anchor="w").pack(fill="x", padx=pad, pady=(22, 14))
        for value, icon_name, title, sub in (("bring", "next", T("switch_bring"), T("switch_bring_sub")),
                                             ("separate", "add", T("switch_sep"), T("switch_sep_sub"))):
            tile = ctk.CTkFrame(self, fg_color=RAISED, corner_radius=10, border_width=1, border_color=BORDER,
                                height=62, cursor="hand2")
            tile.pack(fill="x", padx=pad, pady=(0, 8))
            tile.pack_propagate(False)
            ic = ctk.CTkLabel(tile, text="", image=icon_img(icon_name, "ink", 18), width=36, height=36,
                              fg_color=SEL, corner_radius=8)
            ic.pack(side="left", padx=12)
            txt = ctk.CTkFrame(tile, fg_color="transparent")
            txt.pack(side="left", fill="x", expand=True, pady=10)
            a = ctk.CTkLabel(txt, text=title, font=font(14, "bold"), text_color=TEXT, anchor="w", height=20)
            a.pack(fill="x")
            b = ctk.CTkLabel(txt, text=sub, font=font(11), text_color=MUTED, anchor="w", height=16)
            b.pack(fill="x")
            for w in (tile, ic, txt, a, b):
                w.bind("<Button-1>", lambda e, v=value: self._pick(v))
                w.bind("<Enter>", lambda e, t=tile: t.configure(fg_color=HOVER, border_color=ACCENT))
                w.bind("<Leave>", lambda e, t=tile: t.configure(fg_color=RAISED, border_color=BORDER))
        self.chk = ctk.CTkCheckBox(self, text=T("switch_remember"), font=font(12), text_color=SECOND,
                                   fg_color=ACCENT, hover_color=ACCENT_HOVER, border_color=MUTED,
                                   checkmark_color=ON_ACCENT, checkbox_width=18, checkbox_height=18)
        self.chk.pack(fill="x", padx=pad, pady=(6, 4))
        ctk.CTkButton(self, text=T("cancel"), height=32, font=font(13), fg_color="transparent",
                      hover_color=RAISED, text_color=SECOND, corner_radius=8,
                      command=self.destroy).pack(padx=pad, pady=(4, 16))
        self.update_idletasks()
        w, h = 440, self.winfo_reqheight()
        x = parent.winfo_rootx() + (parent.winfo_width() - w) // 2
        y = parent.winfo_rooty() + (parent.winfo_height() - h) // 3
        self.geometry(f"{w}x{h}+{max(0, x)}+{max(0, y)}")
        self.bind("<Escape>", lambda e: self.destroy())
        self.after(10, self._grab)
        set_window_icon(self)

    def _grab(self):
        try:
            self.grab_set()
            self.focus_force()
        except tk.TclError:
            pass

    def _pick(self, v):
        self.result, self.remember = v, bool(self.chk.get())
        self.destroy()


# ---------------------------------------------------------------- player widget

class PlayerView(ctk.CTkFrame):
    """Video area + play button + timeline. Edits are applied live through player.effect."""

    def __init__(self, master, draw=False, timeline_master=None, **kw):
        super().__init__(master, fg_color="transparent", **kw)
        self.player = Player()
        # transport under the picture: -5 s, previous frame, play, next frame, +5 s, time
        bar = ctk.CTkFrame(self, fg_color="transparent", height=40)
        bar.pack(side="bottom", fill="x", pady=(10, 0))
        self.canvas = tk.Canvas(self, bg=PLAYER_BG, highlightthickness=0, bd=0, height=120)
        self.canvas.pack(fill="both", expand=True)
        tb = dict(size=32, icon_size=16)
        icon_button(bar, "rewind", lambda: self.seek_to(self.pos - 5), **tb).pack(side="left")
        icon_button(bar, "prev", lambda: self.step_frame(-1), **tb).pack(side="left", padx=(2, 0))
        self.play_btn = ctk.CTkButton(bar, text="", image=icon_img("play", "on_primary", 16), width=40,
                                      height=40, corner_radius=20, border_spacing=0, fg_color=PRIMARY,
                                      hover_color=PRIMARY_HOVER, command=self.toggle)
        self.play_btn.pack(side="left", padx=6)
        icon_button(bar, "next", lambda: self.step_frame(1), **tb).pack(side="left")
        icon_button(bar, "ffwd", lambda: self.seek_to(self.pos + 5), **tb).pack(side="left", padx=(2, 0))
        self.time_label = ctk.CTkLabel(bar, text="0:00.00", font=font(13, kind="mono"), text_color=TEXT)
        self.time_label.pack(side="left", padx=(12, 6))
        self.time_rest = ctk.CTkLabel(bar, text="", font=font(12, kind="mono"), text_color=MUTED)
        self.time_rest.pack(side="left")
        self.on_snapshot = None      # set by the app: save the frame on screen as a picture
        self.snap_btn = ctk.CTkButton(bar, text=T("save_frame"), image=icon_img("camera", "second", 16),
                                      compound="left", height=32, width=40, font=font(12),
                                      fg_color="transparent", hover_color=RAISED, text_color=SECOND,
                                      corner_radius=8, command=lambda: self.on_snapshot and self.on_snapshot())
        self.snap_btn.pack(side="right")
        bar.bind("<Configure>", lambda e: self.snap_btn.configure(
            text=T("save_frame") if e.width > 620 else ""), add="+")
        self.hint_label = ctk.CTkLabel(bar, text="", font=font(12), text_color=MUTED)
        self.hint_label.pack(side="right")
        self.timeline = Timeline(timeline_master or bar, self._seek, bg=PANEL, track=TRACK, accent=ACCENT,
                                 text=MUTED, shade=SHADE, playhead=TEXT)
        if timeline_master is None:
            self.timeline.pack(side="left", fill="x", expand=True)

        self.draw = draw
        self.overlay = None          # fn() drawing on top of each frame (crop box)
        self.image_filter = None     # fn(PIL image, scale) -> image, before it is shown
        self.on_empty_click = None   # called when the empty preview is clicked (opens a file)
        self.boxes = []              # (x, y, w, h, t) video pixels; t = when drawn
        self.history = []            # earlier versions of self.boxes, for undo
        self.on_boxes_changed = None
        self.on_tick = None          # called with position while playing / seeking
        self.photo = None
        self._geom = None            # (ox, oy, w, h, item_width, item_height)
        self._drag = None
        self._still_job = None
        self._last_frame = None
        self._resize_job = None
        self.canvas.bind("<Configure>", lambda e: self._resized_soon())
        if not draw:
            self.canvas.bind("<ButtonPress-1>", lambda e: self._empty_click())
        if draw:
            self.canvas.bind("<ButtonPress-1>", self._press)
            self.canvas.bind("<B1-Motion>", self._motion)
            self.canvas.bind("<ButtonRelease-1>", self._release)
            self.canvas.bind("<Button-3>", self._delete_at)
            self.canvas.bind("<Motion>", self._hover_box)
        self._empty()
        self.after(15, self._poll)

    # ---- content
    def set_items(self, items, keep_pos=False):
        was_playing = self.player.playing
        self.player.stop()
        self.player.items = items
        if not keep_pos:
            self.player.pos = 0.0
        self.player.pos = min(self.player.pos, self.player.duration)
        self.timeline.set(self.player.pos, self.player.duration)
        self._update_time()
        if not items:
            self._last_frame = None
            self._geom = None
            self._empty()
        elif was_playing:
            self.play()
        else:
            self.refresh()

    def clear(self):
        self.boxes = []
        self.set_items([])

    @property
    def pos(self):
        return self.player.pos

    def box_size(self):
        return max(64, self.canvas.winfo_width()), max(36, self.canvas.winfo_height())

    def refresh(self):
        """Re-render the current frame (call after changing an effect setting)."""
        if self.player.playing:
            return
        if self._reapply():
            return
        if self._still_job:
            self.after_cancel(self._still_job)
        self._still_job = self.after(60, self._do_still)

    def _reapply(self):
        """Redraw the edit on the frame already decoded (no FFmpeg): instant while dragging."""
        pl = self.player
        lr = pl.last_raw
        if lr is None or not pl.items:
            return False
        raw, k0, t0, size0, pre0, path0 = lr
        k, off, _ = pl._locate(pl.pos)
        if k >= len(pl.items):
            return False
        it = pl.items[k]
        t = min(it.start + off, max(it.start, it.end - 0.04))
        if (k != k0 or abs(round(t, 3) - t0) > 1e-3 or pre0 != pl.pre_filter or path0 != it.path
                or size0 != pl.fit(it, *self.box_size())):
            return False
        frame = raw.copy()
        if pl.effect:
            frame = pl.effect(frame, t, size0[0] / it.width, k, False)
        self._last_frame = (frame, k)
        self._render()
        return True

    def _do_still(self):
        self._still_job = None
        if self.player.items:
            self.player.still(self.box_size())

    def restart_if_playing(self):
        if self.player.playing:
            self.play()
        else:
            self.refresh()

    # ---- transport
    def play(self):
        if not self.player.items:
            return
        self.player.play(self.box_size())
        self._set_icon()

    def pause(self):
        self.player.stop()
        self.player.stop_at = None
        self._resume = False
        self._set_icon()
        self.refresh()

    def toggle(self):
        self.pause() if self.player.playing else self.play()

    def stop(self):
        if self.player.playing:
            self.pause()

    def seek_to(self, t):
        """Jump to time t (keeps playing if it was playing)."""
        if not self.player.items:
            return
        t = min(max(0.0, t), self.player.duration)
        was = self.player.playing
        if was:
            self.player.stop()
        self.player.pos = t
        self.timeline.set(t)
        self._update_time()
        if self.on_tick:
            self.on_tick(t)
        self.play() if was else self.refresh()

    def step_frame(self, n):
        """Pause and move n frames."""
        if not self.player.items:
            return
        if self.player.playing:
            self.pause()
        k, _, _ = self.player._locate(self.player.pos)
        fps = self.player.items[k].fps or 30
        self.seek_to(self.player.pos + n / fps)

    def _set_icon(self):
        self.play_btn.configure(image=icon_img("pause" if self.player.playing else "play", "on_primary", 16))

    def _seek(self, t, final):
        if self.player.playing:            # pause while scrubbing, resume on release
            self.player.stop()
            self._resume = True
        self.player.pos = t
        self._update_time()
        if self.on_tick:
            self.on_tick(t)
        if final and getattr(self, "_resume", False):
            self._resume = False
            self.play()
        else:
            self.refresh()

    def _update_time(self):
        pos = self.player.pos
        fps = 30.0
        try:
            if self.player.items:
                k, _, _ = self.player._locate(pos)
                fps = self.player.items[k].fps or 30.0
        except Exception:
            pass
        self.time_label.configure(text=fmt_tc(pos))
        self.time_rest.configure(text=f"/ {fmt_tc(self.player.duration)} · {T('frame')} {int(pos * fps + 1e-6)}"
                                 if self.player.items else "")

    def _poll(self):
        try:
            if not self.winfo_exists():
                return
        except tk.TclError:
            return
        f = self.player.take_frame()
        if f is not None:
            self._last_frame = f
            self._render()
        if self.player.playing:
            self.timeline.set(self.player.pos)
            self._update_time()
            if self.on_tick:
                self.on_tick(self.player.pos)
        try:
            while True:
                if self.player.events.get_nowait() == "ended":
                    self._set_icon()
                    self.timeline.set(self.player.pos)
                    self._update_time()
        except queue.Empty:
            pass
        self.after(15, self._poll)

    def _resized_soon(self):
        """Re-fit the picture once the size settles, not on every step of a drag."""
        if self._resize_job:
            self.after_cancel(self._resize_job)
        self._resize_job = self.after(60, self._resized)

    def _resized(self):
        self._resize_job = None
        if self._last_frame is not None and self.player.items:
            self._render()
            self.refresh()
        else:
            self._empty()

    def _empty_click(self):
        if not self.player.items and self.on_empty_click:
            self.on_empty_click()

    def _update_cursor(self):
        empty = not self.player.items
        if empty == getattr(self, "_was_empty", None):
            return                    # unchanged: leave the hover cursor (move/resize) alone
        self._was_empty = empty
        if empty:
            self.canvas.configure(cursor="hand2")
        else:
            self.canvas.configure(cursor="crosshair" if self.draw else "")

    def _empty(self):
        self._update_cursor()
        self.canvas.delete("all")
        w, h = self.canvas.winfo_width(), self.canvas.winfo_height()
        cx, cy = (w // 2 if w > 1 else 300), (h // 2 if h > 1 else 180)
        ph = icon_photo("open", "#a1a1a9", 28)
        if ph:
            self.canvas.create_image(cx, cy - 36, image=ph)
        f1, f2 = font(14, "bold"), font(13)
        self.canvas.create_text(cx, cy, text=T("empty_title"), fill="#ededef",
                                font=(f1.cget("family"), 14))
        self.canvas.create_text(cx, cy + 24, text=T("empty_preview"), fill="#85858b",
                                font=(f2.cget("family"), 12))

    def _render(self):
        self._update_cursor()
        frame, k = self._last_frame
        if k >= len(self.player.items):
            return
        it = self.player.items[k]
        h, w = frame.shape[:2]
        cw, ch = self.canvas.winfo_width(), self.canvas.winfo_height()
        img = Image.fromarray(frame)
        s = min(cw / w, ch / h)
        if s < 0.98:                    # canvas shrank: fit the frame
            img = img.resize((max(1, int(w * s)), max(1, int(h * s))))
            w, h = img.size
        if self.image_filter:
            img = self.image_filter(img, w / it.width)
        self.photo = ImageTk.PhotoImage(img)
        ox, oy = (cw - w) // 2, (ch - h) // 2
        self._geom = (ox, oy, w, h, it.width, it.height)
        self.canvas.delete("all")
        self.canvas.create_image(ox, oy, anchor="nw", image=self.photo)
        if self.draw and not self.player.playing:
            for b in self.boxes:
                self._draw_box(b)
        if self.overlay:
            self.overlay()

    # ---- drawing boxes (blur)
    def _to_video(self, cx, cy):
        ox, oy, w, h, vw, vh = self._geom
        s = w / vw
        return min(max(0, (cx - ox) / s), vw), min(max(0, (cy - oy) / s), vh)

    def _to_canvas(self, x, y):
        ox, oy, w, h, vw, vh = self._geom
        s = w / vw
        return ox + x * s, oy + y * s

    def _draw_box(self, box, tag="box"):
        x1, y1 = self._to_canvas(box[0], box[1])
        x2, y2 = self._to_canvas(box[0] + box[2], box[1] + box[3])
        self.canvas.create_rectangle(x1, y1, x2, y2, outline=BLUR_BOX, width=2, tags=tag)
        for px, py in ((x1, y1), (x2, y1), (x1, y2), (x2, y2)):     # corner handles
            self.canvas.create_rectangle(px - 3, py - 3, px + 3, py + 3, fill=BLUR_BOX, outline="", tags=tag)

    # boxes: drag empty space to draw, drag inside a box to move it, drag a corner to resize
    HANDLE = 9   # px around a corner that grabs it

    def _hit(self, cx, cy):
        """('corner', index, (fixed corner in video px)) / ('move', index) / None."""
        if self._geom is None:
            return None
        for i in range(len(self.boxes) - 1, -1, -1):
            x, y, w, h = self.boxes[i][:4]
            x1, y1 = self._to_canvas(x, y)
            x2, y2 = self._to_canvas(x + w, y + h)
            for (px, py), fixed in (((x1, y1), (x + w, y + h)), ((x2, y1), (x, y + h)),
                                    ((x1, y2), (x + w, y)), ((x2, y2), (x, y))):
                if abs(cx - px) <= self.HANDLE and abs(cy - py) <= self.HANDLE:
                    return ("corner", i, fixed, (px, py) in ((x1, y1), (x2, y2)))
        for i in range(len(self.boxes) - 1, -1, -1):
            x, y, w, h = self.boxes[i][:4]
            x1, y1 = self._to_canvas(x, y)
            x2, y2 = self._to_canvas(x + w, y + h)
            if x1 <= cx <= x2 and y1 <= cy <= y2:
                return ("move", i)
        return None

    def _hover_box(self, e):
        if not self.draw or not self.player.items or self._drag:
            return
        hit = self._hit(e.x, e.y)
        if hit is None:
            cur = "crosshair"
        elif hit[0] == "move":
            cur = "fleur"
        else:
            cur = "size_nw_se" if hit[3] else "size_ne_sw"
            if sys.platform != "win32":
                cur = "sizing"
        self.canvas.configure(cursor=cur)

    def _press(self, e):
        if not self.player.items:
            self._empty_click()
            return
        if self._geom is None:
            return
        if self.player.playing:
            self.pause()
        hit = self._hit(e.x, e.y)
        if hit and hit[0] == "move":
            vx, vy = self._to_video(e.x, e.y)
            b = self.boxes[hit[1]]
            self._drag = ("move", hit[1], vx - b[0], vy - b[1])
        elif hit:
            self._drag = ("resize", hit[1], hit[2])
        else:
            self._drag = ("new", self._to_video(e.x, e.y))
        self._before = list(self.boxes)

    def _motion(self, e):
        d = self._drag
        if not d:
            return
        vx, vy = self._to_video(e.x, e.y)
        if d[0] == "new":
            self.canvas.delete("drag")
            self._draw_box(self._rect(d[1], (vx, vy)), tag="drag")
            return
        ox, oy, w_, h_, vw, vh = self._geom
        vw, vh = self.player.items[0].width, self.player.items[0].height
        b = self.boxes[d[1]]
        if d[0] == "move":
            x = min(max(0, vx - d[2]), vw - b[2])
            y = min(max(0, vy - d[3]), vh - b[3])
            self.boxes[d[1]] = (x, y, b[2], b[3], b[4])
        else:
            x, y, w, h = self._rect(d[2], (vx, vy))
            if w >= 8 and h >= 8:
                self.boxes[d[1]] = (x, y, w, h, b[4])
        self._redraw_boxes()

    def _release(self, e):
        d = self._drag
        if not d:
            return
        self._drag = None
        self.canvas.delete("drag")
        if d[0] == "new":
            x, y, w, h = self._rect(d[1], self._to_video(e.x, e.y))
            if w < 8 or h < 8:
                return
            self.boxes.append((x, y, w, h, self.player.pos))
        if self.boxes != self._before:
            self.history.append(self._before)
            self._boxes_changed()

    def _redraw_boxes(self):
        self.canvas.delete("box")
        for b in self.boxes:
            self._draw_box(b)

    def undo(self):
        if self.history:
            self.boxes = self.history.pop()
            self._boxes_changed()
            return True
        return False

    @staticmethod
    def _rect(a, b):
        x1, x2 = sorted((a[0], b[0]))
        y1, y2 = sorted((a[1], b[1]))
        return (x1, y1, x2 - x1, y2 - y1)

    def _delete_at(self, e):
        if self._geom is None:
            return
        x, y = self._to_video(e.x, e.y)
        for b in reversed(self.boxes):
            if b[0] <= x <= b[0] + b[2] and b[1] <= y <= b[1] + b[3]:
                self.history.append(list(self.boxes))
                self.boxes.remove(b)
                self._boxes_changed()
                return

    def clear_boxes(self):
        if self.boxes:
            self.history.append(list(self.boxes))
        self.boxes = []
        self._boxes_changed()

    def _boxes_changed(self):
        if self.on_boxes_changed:
            self.on_boxes_changed()
        self.refresh()


# ---------------------------------------------------------------- small widgets

class FileBar(ctk.CTkFrame):
    """'Open video' button plus file name and details."""

    def __init__(self, master, on_open):
        super().__init__(master, fg_color="transparent")
        self.on_open = on_open
        ghost_button(self, T("open_video"), self._pick, width=88, height=28, icon_name="open").pack(
            side=side("left"))
        self.label = ctk.CTkLabel(self, text=T("no_video"), font=font(13, "bold"), text_color=MUTED)
        self.label.pack(side=side("left"), padx=(12, 0) if not i18n.mirrored() else (0, 12))
        self.meta = ctk.CTkLabel(self, text="", font=font(12, kind="mono"), text_color=MUTED,
                                 anchor=anchor("w"))
        self.meta.pack(side=side("left"), padx=12, fill="x", expand=True)

    def _pick(self):
        path = filedialog.askopenfilename(title=T("choose_video"), filetypes=video_types())
        if path:
            self.load(path)

    def load(self, path, display_name=None):
        try:
            info = engine.probe(path)
        except Exception as ex:
            messagebox.showerror(APP_NAME, str(ex))
            return
        audio = T("has_audio") if info.has_audio else T("no_audio")
        name = display_name or info.name
        self.label.configure(text=name, text_color=TEXT)
        fps = f"{info.fps:.0f} fps  ·  " if getattr(info, "fps", 0) else ""
        self.meta.configure(text=f"{info.width}×{info.height}  ·  {fps}{fmt_time(info.duration)}  ·  {audio}")
        self.on_open(info, display_name)


# ---------------------------------------------------------------- pages

class SmoothScrollFrame(ctk.CTkScrollableFrame):
    """Scrollable frame that glides to the new position and repaints its
    rows on every step, so content doesn't smear while scrolling."""

    STEP = 90          # pixels per wheel notch
    EASE = 0.35        # share of the remaining distance covered per frame

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self._target = None
        self._anim = None
        # pixel-exact positions; larger increments make the glide snap
        self._parent_canvas.configure(yscrollincrement=1)
        self._bar_on = True
        self._parent_canvas.bind("<Configure>", lambda e: self.after_idle(self._auto_bar), add="+")
        self.bind("<Configure>", lambda e: self.after_idle(self._auto_bar), add="+")

    def _auto_bar(self):
        """Show the scrollbar only when there's something to scroll to."""
        try:
            need = self.winfo_reqheight() > self._parent_canvas.winfo_height() + 2
            if need != self._bar_on:
                self._bar_on = need
                if need:
                    self._scrollbar.grid()
                else:
                    self._scrollbar.grid_remove()
                    self._parent_canvas.yview_moveto(0)
                if getattr(self, "on_bar", None):
                    self.on_bar(need)
        except tk.TclError:
            pass

    def _bounds(self):
        c = self._parent_canvas
        region = c.cget("scrollregion").split()
        total = float(region[3]) if len(region) == 4 else float(self.winfo_reqheight())
        view = max(1, c.winfo_height())
        return c, total, max(0.0, total - view)

    def _mouse_wheel_all(self, event):
        if not self._check_if_valid_scroll(event.widget) or self._shift_pressed:
            return super()._mouse_wheel_all(event)
        c, total, maxtop = self._bounds()
        if maxtop <= 0:
            return
        if sys.platform == "darwin":
            notches = -event.delta / 3
        elif getattr(event, "num", None) in (4, 5):
            notches = -1 if event.num == 4 else 1
        else:
            notches = -event.delta / 120
        cur = self._target if self._target is not None else c.yview()[0] * total
        self._target = min(maxtop, max(0.0, cur + notches * self.STEP))
        if self._anim is None:
            self._glide()

    def _glide(self):
        c, total, maxtop = self._bounds()
        if self._target is None or total <= 0:
            self._anim = None
            return
        cur = c.yview()[0] * total
        diff = self._target - cur
        if abs(diff) < 1:
            c.yview_moveto(self._target / total)
            c.update_idletasks()
            self._target = self._anim = None
            return
        step = diff * self.EASE
        if abs(step) < 1:
            step = 1 if diff > 0 else -1
        c.yview_moveto((cur + step) / total)
        c.update_idletasks()   # repaint rows now, not after the move
        self._anim = self.after(10, self._glide)


class Page(ctk.CTkFrame):
    key = nav_key = title_key = sub_key = action_key = ""
    can_continue = True         # result can be sent to another tool
    has_action = True
    has_inspector = True        # tool settings in the right column
    has_timeline = True         # filmstrip along the bottom
    video_out = True            # makes a video (so GIF can be chosen)

    def __init__(self, master, app):
        super().__init__(master, fg_color="transparent")
        self.app = app
        self.base_name = "video"
        self.inspector = self.bottom = None
        if self.has_inspector:
            self.inspector = ctk.CTkFrame(app.inspector_host, fg_color="transparent")
            self._title_lbl = ctk.CTkLabel(self.inspector, text=T(self.title_key),
                                           font=font(18, "bold", kind="display"), text_color=TEXT, anchor="w")
            self._title_lbl.pack(fill="x")
            self._sub_lbl = ctk.CTkLabel(self.inspector, text=T(self.sub_key), font=font(13), text_color=SECOND,
                                         anchor="w", justify="right" if i18n.rtl() else "left", wraplength=256)
            self._sub_lbl.pack(fill="x", pady=(4, 16))
            self.insp = ctk.CTkFrame(self.inspector, fg_color="transparent")
            self.insp.pack(fill="both", expand=True)
            self._cols = []           # columns while the panel is wide (top or bottom)
            self._flow_key = None
        if self.has_timeline:
            self.bottom = ctk.CTkFrame(app.timeline_host, fg_color="transparent")
            # header: title on the left, a move handle in the middle, sound and zoom on the right
            self.head = ctk.CTkFrame(self.bottom, fg_color="transparent", height=26)
            self.head.pack(fill="x")
            self.head.pack_propagate(False)
            self.timeline_title = label(self.head, T("timeline"), size=12)
            self.grip = app.dock_grip(self.head, "timeline")
            self.ctrls = ctk.CTkFrame(self.bottom, fg_color="transparent")
            zf = self._zf = ctk.CTkFrame(self.ctrls, fg_color="transparent")
            # the editor's own listening volume: only for editing, never saved in the video
            vf = self._vf = ctk.CTkFrame(self.ctrls, fg_color="transparent")
            self.mute_btn = icon_button(vf, "volume", self._toggle_mute, size=24, icon_size=14)
            self.mute_btn.pack(side="left")
            self.vol_slider = slider(vf, 0, 1, command=self._monitor, width=70)
            self.vol_slider.pack(side="left", padx=(4, 0))
            self.vol_label = ctk.CTkLabel(vf, text="", font=font(11, kind="mono"), text_color=MUTED, width=34)
            self.vol_label.pack(side="left", padx=(4, 0))
            self.sync_monitor()
            icon_button(zf, "zoomout", lambda: self._zoom(1 / 1.6), size=24, icon_size=14).pack(side="left")
            self.zoom_slider = slider(zf, 0, 1, command=self._zoom_slider, width=70)
            self.zoom_slider.set(0)
            self.zoom_slider.pack(side="left", padx=4)
            icon_button(zf, "zoomin", lambda: self._zoom(1.6), size=24, icon_size=14).pack(side="left")
            self.timeline_holder = ctk.CTkFrame(self.bottom, fg_color="transparent")
            self._vertical = None
            self.layout_head(False)
        self.body = self

    # ---- a wide panel (top or bottom): the settings flow into columns, so nothing needs scrolling
    def _units(self, items):
        """Keep a heading with its control, and a hint with what it explains."""
        units = []
        for w in items:
            hint = isinstance(w, ctk.CTkLabel) and int(w.cget("wraplength") or 0) > 0 and w is not self._sub_lbl
            last = units[-1][-1] if units else None
            small = last is not None and last is not self._sub_lbl and last.winfo_reqheight() <= 30
            if units and (hint or w is self._sub_lbl or self._is_heading(last) or small):
                units[-1].append(w)
            else:
                units.append([w])
        return units

    def _is_heading(self, w):
        if w is self._title_lbl or w is self._sub_lbl:
            return False
        return isinstance(w, ctk.CTkLabel) and not int(w.cget("wraplength") or 0) and bool(w.cget("text"))

    @staticmethod
    def _opts(w):
        info = dict(w.pack_info())
        info.pop("in", None)
        return info

    @staticmethod
    def _height(w):
        p = w.pack_info().get("pady", 0)
        import re
        parts = [int(float(v)) for v in re.findall(r"\d+(?:\.\d+)?", str(p))] or [0]
        pad = sum(parts) if len(parts) > 1 else parts[0] * 2
        return w.winfo_reqheight() + pad

    def unflow(self):
        if not self.has_inspector or not self._cols:
            return
        order = [w for col in self._cols for w in col.pack_slaves()]
        for w in order:
            opts = self._opts(w)
            if w in (self._title_lbl, self._sub_lbl):
                w.pack(in_=self.inspector, before=self.insp, **opts)
            else:
                w.pack(in_=self.insp, **opts)
        for col in self._cols:
            col.destroy()
        self._cols, self._flow_key = [], None

    def flow(self, width, height):
        """Lay the settings out in columns as tall as the panel."""
        if not self.has_inspector:
            return
        items = [w for col in self._cols for w in col.pack_slaves()] if self._cols else \
            [self._title_lbl, self._sub_lbl] + list(self.insp.pack_slaves())
        ncol = max(1, int(width) // 270)
        units = self._units(items)
        heights = [sum(self._height(w) for w in u) for u in units]
        key = (ncol, int(height) // 8, tuple(id(w) for w in items), tuple(heights))
        if key == self._flow_key:
            return
        self.unflow()
        cols = [ctk.CTkFrame(self.insp, fg_color="transparent") for _ in range(ncol)]
        for c in cols:
            c.pack(side="left", fill="y", expand=True, anchor="n", padx=(0, 20))
        self._cols = cols
        ci, used = 0, 0
        for u, uh in zip(units, heights):
            if used and used + uh > height and ci < ncol - 1:
                ci, used = ci + 1, 0
            for w in u:
                w.pack(in_=cols[ci], **self._opts(w))
                w.lift()          # above the column, which was made after it
            used += uh
        for c in cols:
            if not c.pack_slaves():
                c.pack_forget()
        colw = max(180, int(width) // ncol - 24)       # help texts wrap to their column
        for w in items:
            if isinstance(w, ctk.CTkLabel) and int(w.cget("wraplength") or 0) > 0:
                w.configure(wraplength=colw)
        self._flow_key = key

    def layout_head(self, vertical):
        """Lay the timeline's header out for a wide strip, or for a tall one at the side."""
        if not self.has_timeline or vertical == self._vertical:
            return
        self._vertical = vertical
        for w in (self.timeline_title, self.grip, self.ctrls, self.timeline_holder):
            w.place_forget()
            w.pack_forget()
        self.grip.place(relx=0.5, rely=0.5, anchor="center")
        self._vf.pack_forget()
        self._zf.pack_forget()
        if vertical:              # tall: title, then sound and zoom on lines of their own
            self._vf.pack(side="top", anchor="w")
            self._zf.pack(side="top", anchor="w", pady=(4, 0))
            self.timeline_title.configure(text=T("timeline_short"))
            self.timeline_title.place(x=0, rely=0.5, anchor="w")
            self.ctrls.pack(fill="x", pady=(4, 0), after=self.head)
            self.timeline_holder.pack(fill="both", expand=True, pady=(6, 0))
        else:
            self._vf.pack(side="left")
            self._zf.pack(side="left", padx=(20, 0))
            self.timeline_title.configure(text=T("timeline"))
            self.timeline_title.place(x=0, rely=0.5, anchor="w")
            self.ctrls.place(relx=1.0, rely=0.5, anchor="e", in_=self.head)
            self.timeline_holder.pack(fill="both", expand=True, pady=(4, 0))
        pv = getattr(self, "pv", None)
        if pv is not None:
            pv.timeline.set_vertical(vertical)

    # ---- the editor's listening volume (shared by every tool)
    def sync_monitor(self):
        if not self.has_timeline:
            return
        s = self.app.settings
        Player.monitor = float(s.get("monitor_volume", 1.0))
        Player.monitor_mute = bool(s.get("monitor_mute", False))
        self.vol_slider.set(Player.monitor)
        self._paint_monitor()

    def _paint_monitor(self):
        off = Player.monitor_mute or Player.monitor <= 0.001
        self.mute_btn.configure(image=icon_img("mute" if off else "volume", "second", 14))
        self.vol_label.configure(text="0%" if Player.monitor_mute else f"{round(Player.monitor * 100)}%")

    def _monitor(self, v):
        Player.monitor = float(v)
        Player.monitor_mute = False
        self.app.settings["monitor_volume"] = round(float(v), 2)
        self.app.settings["monitor_mute"] = False
        self._paint_monitor()
        self.app.save_settings_later()

    def _toggle_mute(self):
        Player.monitor_mute = not Player.monitor_mute
        self.app.settings["monitor_mute"] = Player.monitor_mute
        self._paint_monitor()
        self.app.save_settings_later()

    # ---- timeline zoom (slider is 0..1 → zoom 1..40, logarithmic)
    def _zoom(self, factor):
        pv = getattr(self, "pv", None)
        if pv:
            pv.timeline.set_zoom(pv.timeline.zoom * factor)
            self._sync_zoom(pv.timeline.zoom)

    def _zoom_slider(self, v):
        pv = getattr(self, "pv", None)
        if pv:
            pv.timeline.set_zoom(40 ** float(v))

    def _sync_zoom(self, z):
        import math
        self.zoom_slider.set(math.log(max(1.0, z), 40))

    def _attach_timeline(self):
        tl = self.pv.timeline
        tl.pack(in_=self.timeline_holder, fill="both", expand=True)
        tl.on_zoom = self._sync_zoom

    def load_strip(self, infos):
        """Fill the timeline's filmstrip in the background (one or more clips in a row)."""
        pv = getattr(self, "pv", None)
        if not pv or not infos:
            if pv:
                pv.timeline.set_thumbs([])
            return
        total = sum(i.duration for i in infos) or 1
        token = object()
        self._strip_token = token
        q = queue.Queue()

        def work():
            frames = []
            for i in infos:
                n = max(2, round(32 * i.duration / total))
                try:
                    frames += engine.filmstrip(i.path, i.duration, n)
                except Exception:
                    pass
            q.put(frames)

        def poll():
            try:
                frames = q.get_nowait()
            except queue.Empty:
                self.after(120, poll)
                return
            if getattr(self, "_strip_token", None) is token:
                pv.timeline.set_thumbs(frames)
        threading.Thread(target=work, daemon=True).start()
        self.after(120, poll)

    # keep the open video across a theme or language switch
    def snapshot(self):
        info = self.__dict__.get("info")
        return (info.path, getattr(self, "_display", None), self.base_name) if info else None

    def restore(self, snap):
        path, display, base = snap
        if os.path.exists(path):
            self.load_path(path, display, base)

    @property
    def action(self):
        return T(self.action_key)

    @property
    def shareable(self):
        return True

    @property
    def gif(self):
        return self.video_out and self.app.settings.get("format") == "gif"

    def save_types(self):
        if self.gif:
            return [("GIF", "*.gif")]
        return [("MP4 video", "*.mp4")]

    def default_ext(self):
        return ".gif" if self.gif else ".mp4"

    def suggested_name(self):
        return f"{self.base_name} (Qass){self.default_ext()}"

    def out_shape(self):
        """(seconds, width, height) of what the export makes, for the GIF size guess."""
        info = self.__dict__.get("info")
        if not info:
            return None
        w, h = getattr(self, "frame_size", None) or (info.width, info.height)
        return info.duration, w, h

    def snapshot_filter(self, img, t):
        """Apply this tool's edit to a full-size frame (for Save frame)."""
        return img

    def has_video(self):
        return self.__dict__.get("info") is not None

    def has_edit(self):
        """True when something was changed, so bringing the video along applies it."""
        return False

    def source(self):
        """(path, shown name, base name) of the open video, to bring it to another tool as is."""
        info = self.__dict__.get("info")
        return (info.path, getattr(self, "_display", None), self.base_name) if info else None

    def drop(self, paths):
        pass

    def load_path(self, path, display_name=None, base_name=None):
        pass

    def on_hide(self):
        pv = getattr(self, "pv", None)
        if pv:
            pv.stop()

    def estimate(self, opts):
        """Rough output size in bytes (None = don't show)."""
        return None

    # keyboard shortcut hooks (pages override what they support)
    def undo(self):
        return False

    def mark_in(self):
        pass

    def mark_out(self):
        pass

    def open_file(self):
        pass

    def plan(self):
        """Return ('job', fn(dst, opts, prog, cancel)) or ('parts', [fn...]) or None.
        Raise ValueError with a message if the page isn't ready."""
        raise NotImplementedError


_FRAME_SIZES = {}


class SingleVideoPage(Page):
    """Base for pages that work on one video with the player."""
    draw = False

    def __init__(self, master, app):
        super().__init__(master, app)
        self.info = None
        self.frame_size = None
        self.filebar = FileBar(self.body, self.opened)
        self.filebar.pack(fill="x", pady=(0, 12))
        self.pv = PlayerView(self.body, draw=self.draw, timeline_master=self.timeline_holder)
        self._attach_timeline()
        self.pv.on_empty_click = self.filebar._pick
        self.pv.on_snapshot = lambda: self.app.save_frame(self)
        self.pv.pack(fill="both", expand=True)
        self.controls = self.insp
        self.build_controls(self.insp)

    def build_controls(self, parent):
        pass

    def drop(self, paths):
        self.load_path(paths[0])

    def open_file(self):
        self.filebar._pick()

    def _est(self, opts, out_dur, copy=False, audio=None):
        i = self.info
        if not i:
            return None
        audio = i.has_audio if audio is None else audio
        return engine.estimate_size(out_dur, i.width, i.height, i.bitrate, opts, copy, audio)

    def estimate(self, opts):
        return self._est(opts, self.info.duration) if self.info else None

    def load_path(self, path, display_name=None, base_name=None):
        self._pending_base = base_name
        self.filebar.load(path, display_name)

    def opened(self, info, display_name=None):
        self.info = info
        self.base_name = getattr(self, "_pending_base", None) or os.path.splitext(info.name)[0]
        self._pending_base = None
        key = engine._file_key(info.path)
        if key in _FRAME_SIZES:
            self.frame_size = _FRAME_SIZES[key]
        else:
            try:  # a real decoded frame gives exact dimensions (handles rotated phone video)
                self.frame_size = engine.grab_frame(info.path, 0).size
            except Exception:
                self.frame_size = (info.width, info.height)
            _FRAME_SIZES[key] = self.frame_size
        self._display = display_name
        self.pv.boxes, self.pv.history = [], []
        self.pv.set_items([Item.from_info(info, size=self.frame_size)])
        self.load_strip([info])
        self.after_open()

    def after_open(self):
        pass

    def require_video(self):
        if not self.info:
            raise ValueError(T("need_video"))


class TrimPage(SingleVideoPage):
    key, nav_key, title_key, sub_key, action_key = "trim", "trim_nav", "trim_title", "trim_sub", "trim_action"

    def build_controls(self, p):
        self.segments = []
        self.pending = None
        self.previewing = False
        self.history, self._range_before = [], None
        self.pv.timeline.on_range_change = self._range_changed
        r = row(p, pady=(0, 0))
        self._mark_row = r
        big_button(r, T("start_here"), self._start_here).pack(side=side("left"), fill="x", expand=True)
        big_button(r, T("end_here"), self._end_here).pack(
            side=side("left"), fill="x", expand=True, padx=(8, 0) if not i18n.mirrored() else (0, 8))
        self.hint = label(p, T("trims_none"), size=12, color=MUTED)
        self.hint.configure(wraplength=256, justify="right" if i18n.rtl() else "left")
        self.hint.pack(fill="x", pady=(10, 0))
        head = row(p, pady=(14, 0))
        label(head, T("parts_hdr")).pack(side=side("left"))
        self.total_lbl = ctk.CTkLabel(head, text="", font=font(12, kind="mono"), text_color=SECOND)
        self.total_lbl.pack(side=side("right"))
        self.list = ctk.CTkFrame(p, fg_color="transparent", height=1)   # grows with the parts
        self.list.pack(fill="x", pady=(8, 0))
        self.nudge_hint = label(p, T("nudge_hint"), size=12, color=MUTED)
        self.nudge_hint.pack_forget()
        self.nudge_hint.configure(wraplength=256, justify="right" if i18n.rtl() else "left")
        label(p, T("save_parts")).pack(fill="x", pady=(14, 6))
        self.save_names = {T("save_one"): "merge", T("save_sep"): "separate"}
        self.save_mode = segmented(p, list(self.save_names), self._save_mode)
        cur = self.app.settings.get("save_mode", "merge")
        self.save_mode.set(next(n for n, v in self.save_names.items() if v == cur))
        self.save_mode.pack(fill="x")
        self.preview_btn = ghost_button(p, T("preview_trims"), self._toggle_preview, icon_name="play")
        self.preview_btn.pack(fill="x", pady=(12, 0))

    def snapshot(self):
        base = super().snapshot()
        return base + (list(self.segments), self.pending) if base else None

    def restore(self, snap):
        super().restore(snap[:3])
        if self.info and len(snap) > 4:
            self.segments, self.pending = snap[3], snap[4]
            self._refresh()

    def _save_mode(self, _=None):
        self.app.settings["save_mode"] = self.save_names[self.save_mode.get()]
        save_settings(self.app.settings)

    def _fps(self):
        return (self.info.fps if self.info and self.info.fps else 30.0)

    def _nudge(self, i, end, frames):
        """Move the start (end=0) or end (end=1) of part i by whole frames."""
        if i >= len(self.segments):        # the open part: only its start can move
            self._snapshot()
            self.pending = min(max(0.0, self.pending + frames / self._fps()), self.info.duration - 0.1)
            self._refresh()
            self.pv.seek_to(self.pending)
            return
        a, b = self.segments[i]
        step = frames / self._fps()
        if end == 0:
            a = min(max(0.0, a + step), b - 0.1)
        else:
            b = max(min(self.info.duration, b + step), a + 0.1)
        self._snapshot()
        self._exit_preview()
        self.segments[i] = (a, b)
        self._refresh()
        self.pv.seek_to(a if end == 0 else b)

    def after_open(self):
        self.segments, self.pending, self.previewing = [], None, False
        self.history, self._range_before = [], None
        self.preview_btn.configure(text=T("preview_trims"))
        self._refresh()

    def _snapshot(self):
        self.history.append((list(self.segments), self.pending))

    def undo(self):
        if not self.history:
            return False
        self._exit_preview()
        self.segments, self.pending = self.history.pop()
        self._refresh()
        return True

    def _start_here(self):
        if not self.info:
            return
        self._exit_preview()
        self._snapshot()
        self.pending = self.pv.pos
        self._refresh()

    def _end_here(self):
        if not self.info:
            return
        self._exit_preview()
        end = self.pv.pos
        # no start set: begin where the previous part ends (or at the start of the video)
        start = self.pending if self.pending is not None else \
            max([b for _, b in self.segments if b <= end - 0.1], default=0.0)
        if end - start >= 0.1:
            self._snapshot()
            self.segments.append((start, end))
            self.pending = None
        self._refresh()

    def _remove(self, i, is_open=False):
        self._snapshot()
        if is_open:
            self.pending = None
        else:
            del self.segments[i]
        self._exit_preview()
        self._refresh()

    def parts(self):
        """What gets saved: the marked parts, a started part that runs to the end of the
        video, or (nothing marked) the whole video."""
        if not self.info:
            return []
        segs = list(self.segments)
        if self.pending is not None and self.info.duration - self.pending >= 0.1:
            segs.append((self.pending, self.info.duration))
        return segs or [(0.0, self.info.duration)]

    def estimate(self, opts):
        if not self.info:
            return None
        return self._est(opts, sum(b - a for a, b in self.parts()))

    def out_shape(self):
        base = super().out_shape()
        return (sum(b - a for a, b in self.parts()),) + base[1:] if base else None

    def mark_in(self):
        self._start_here()

    def mark_out(self):
        self._end_here()

    def _range_changed(self, i, a, b, final):
        """A trim's end was dragged on the timeline."""
        if self._range_before is None:
            self._range_before = (list(self.segments), self.pending)
        if i >= len(self.segments):        # the open part (start set, no end yet) becomes a part
            self.segments.append((a, b))
            self.pending = None
        self.segments[i] = (a, b)
        if final:
            self.history.append(self._range_before)
            self._range_before = None
            self._refresh()
        else:
            total = sum(y - x for x, y in self.segments)
            self.hint.configure(text=T("trims_total", n=len(self.segments), t=fmt_time(total)),
                                text_color=MUTED)

    def _play_range(self, a, b):
        """Play one part and stop at its end."""
        self._exit_preview()
        self.pv.player.pos = a
        self.pv.play()
        self.pv.player.stop_at = b

    def _toggle_preview(self):
        if not self.info:
            return
        if self.previewing:
            self._exit_preview()
        else:
            self.previewing = True
            self.preview_btn.configure(text=T("show_full"))
            items = [Item.from_info(self.info, a, b, self.frame_size) for a, b in self.parts()]
            self.pv.timeline.ranges, self.pv.timeline.markers = [], []
            self.pv.timeline.editable = False
            self.pv.set_items(items)
            self.pv.play()

    def _exit_preview(self):
        if self.previewing:
            self.previewing = False
            self.preview_btn.configure(text=T("preview_trims"))
            self.pv.set_items([Item.from_info(self.info, size=self.frame_size)])
            self._refresh()

    def _refresh(self):
        for w in self.list.winfo_children():
            w.destroy()
        self.pv.timeline.editable = not self.previewing
        open_part = self.pending is not None and self.info is not None
        self.pv.timeline.shade_outside = (bool(self.segments) or open_part) and not self.previewing
        if not self.previewing:
            ranges = [(a, b, TRIM_COL) for a, b in self.segments]
            if open_part:
                ranges.append((self.pending, self.info.duration, TRIM_COL))
            self.pv.timeline.ranges = ranges
            self.pv.timeline.markers = []
            self.pv.timeline.redraw()
        if self.pending is not None:
            self.hint.configure(text=T("start_set", t=fmt_time(self.pending)), text_color=ACCENT_INK)
        elif self.segments:
            self.hint.configure(text="")
        else:
            self.hint.configure(text=T("trims_none"), text_color=MUTED)
        if self.hint.cget("text"):
            self.hint.pack(fill="x", pady=(10, 0), after=self._mark_row)
        else:
            self.hint.pack_forget()
        shown = list(self.segments)
        if open_part:
            shown.append((self.pending, self.info.duration))
        total = sum(b - a for a, b in shown)
        self.total_lbl.configure(text=T("secs_total", s=f"{total:.1f}") if shown else "")
        for i, (a, b) in enumerate(shown):
            is_open = i >= len(self.segments)
            card = ctk.CTkFrame(self.list, fg_color=RAISED, corner_radius=8, border_width=1,
                                border_color=BORDER)
            card.pack(fill="x", pady=(0, 8))
            top = ctk.CTkFrame(card, fg_color="transparent")
            top.pack(fill="x", padx=10, pady=(8, 0))
            ctk.CTkLabel(top, text=str(i + 1), width=20, height=20, corner_radius=5, fg_color=ACCENT,
                         text_color=ON_ACCENT, font=font(11, "bold")).pack(side=side("left"))
            ctk.CTkLabel(top, text=T("part_n", n=i + 1), font=font(13, "bold"), text_color=TEXT).pack(
                side=side("left"), padx=8)
            icon_button(top, "close", lambda i=i, o=is_open: self._remove(i, o), size=24,
                        icon_size=14).pack(side=side("right"))
            icon_button(top, "play", lambda i=i, a=a, b=b: self._play_range(a, b), size=24,
                        icon_size=14).pack(side=side("right"))
            ctk.CTkLabel(top, text=f"{b - a:.1f} s", font=font(12, kind="mono"), text_color=MUTED).pack(
                side=side("right"), padx=6)
            edges = ctk.CTkFrame(card, fg_color="transparent")
            edges.pack(fill="x", padx=10, pady=(6, 10))
            for end, t in ((0, a), (1, b)):
                f = ctk.CTkFrame(edges, fg_color=FIELD, corner_radius=6, height=28)
                f.pack(side=side("left"), fill="x", expand=True,
                       padx=(0, 4) if end == 0 else (4, 0))
                if is_open and end == 1:       # no end chosen yet: runs to the end of the video
                    ctk.CTkLabel(f, text=T("to_the_end"), font=font(12), text_color=SECOND).pack(
                        side=side("left"), padx=8, pady=3)
                    continue
                ctk.CTkLabel(f, text=fmt_tc(t), font=font(12, kind="mono"), text_color=TEXT).pack(
                    side=side("left"), padx=8)
                ctk.CTkButton(f, text="›", width=22, height=22, corner_radius=4, font=font(14),
                              fg_color="transparent", hover_color=HOVER, text_color=SECOND,
                              command=lambda i=i, e=end: self._nudge(i, e, 1)).pack(side=side("right"), padx=(0, 3))
                ctk.CTkButton(f, text="‹", width=22, height=22, corner_radius=4, font=font(14),
                              fg_color="transparent", hover_color=HOVER, text_color=SECOND,
                              command=lambda i=i, e=end: self._nudge(i, e, -1)).pack(side=side("right"))
        if shown:
            self.nudge_hint.pack(fill="x", after=self.list)
        else:
            self.nudge_hint.pack_forget()
        self.app.register_drop(self.list)

    def has_edit(self):
        return bool(self.segments) or self.pending is not None

    def plan(self):
        self.require_video()
        src, segs, audio = self.info.path, self.parts(), self.info.has_audio
        if len(segs) > 1:
            if self.save_names[self.save_mode.get()] == "separate":
                return ("parts", [
                    (lambda dst, o, p, c, a=a, b=b: engine.trim(src, dst, a, b, True, o, p, c), b - a)
                    for a, b in segs])
        return ("job", lambda dst, o, p, c: engine.trim_segments(src, dst, segs, audio, o, p, c))


class SpeedPage(SingleVideoPage):
    key, nav_key, title_key, sub_key, action_key = "speed", "speed_nav", "speed_title", "speed_sub", "speed_action"
    SPEEDS = {"0.25×": 0.25, "0.5×": 0.5, "0.75×": 0.75, "1×": 1.0, "1.25×": 1.25, "1.5×": 1.5, "2×": 2.0,
              "4×": 4.0}

    def build_controls(self, p):
        label(p, T("slower")).pack(fill="x", pady=(0, 6))
        self.slow = segmented(p, ["0.25×", "0.5×", "0.75×"], lambda v: self._pick("slow"), height=36)
        self.slow.pack(fill="x")
        label(p, T("faster")).pack(fill="x", pady=(12, 6))
        self.fast = segmented(p, ["1×", "1.25×", "1.5×", "2×", "4×"], lambda v: self._pick("fast"), height=36)
        self.fast.set("2×")
        self.fast.pack(fill="x")
        self.choice = self
        self.length = label(p, "", size=13, color=TEXT)
        self.length.pack(fill="x", pady=(10, 0))
        self.keep_audio = switch(p, T("keep_audio"), command=self._update)
        self.keep_audio.select()
        self.keep_audio.pack(anchor=anchor("w"), pady=(16, 0))
        self.reverse = switch(p, T("reverse"), command=self._update)
        self.reverse.pack(anchor=anchor("w"), pady=(12, 0))
        self.hint = hint_label(p, T("speed_hint"))
        self.hint.pack(fill="x", pady=(10, 0))
        self.pv.player.speed = 2.0

    def get(self):
        """The chosen speed label, from whichever row has one (1× when backwards only)."""
        return self.fast.get() or self.slow.get() or "1×"

    def set(self, value):
        (self.slow if self.SPEEDS[value] < 1 else self.fast).set(value)
        (self.fast if self.SPEEDS[value] < 1 else self.slow).set("")

    def _pick(self, which):
        (self.fast if which == "slow" else self.slow).set("")
        self._update()

    @property
    def factor(self):
        return self.SPEEDS[self.get()]

    def estimate(self, opts):
        if not self.info:
            return None
        return self._est(opts, self.info.duration / self.factor,
                         audio=self.info.has_audio and bool(self.keep_audio.get()))

    def out_shape(self):
        base = super().out_shape()
        return (base[0] / self.factor,) + base[1:] if base else None

    def after_open(self):
        self._update()

    def _update(self):
        self.pv.player.speed = self.factor
        self.pv.player.audio_on = bool(self.keep_audio.get())
        self.hint.configure(text=T("reverse_hint") if self.reverse.get() else T("speed_hint"))
        if self.info:
            self.length.configure(text=T("new_length", t=fmt_time(self.info.duration / self.factor)))
            self.pv.restart_if_playing()

    def has_edit(self):
        return self.factor != 1 or bool(self.reverse.get()) or not self.keep_audio.get()

    def plan(self):
        self.require_video()
        i, f, keep = self.info, self.factor, bool(self.keep_audio.get())
        rev, size = bool(self.reverse.get()), self.frame_size
        return ("job", lambda dst, o, p, c: engine.change_speed(
            i.path, dst, i.duration, f, keep, i.has_audio, o, p, c, reverse=rev, frame_size=size, fps=i.fps))


class AudioPage(SingleVideoPage):
    key, nav_key, title_key, sub_key = "audio", "audio_nav", "audio_title", "audio_sub"
    FADES = [("off", 0.0), ("0.5 s", 0.5), ("1 s", 1.0), ("2 s", 2.0)]

    def build_controls(self, p):
        self.music = None             # (path, length) of added music
        self._restart_job = None
        self.modes = {T("mode_adjust"): "adjust", T("mode_remove"): "remove", T("mode_extract"): "extract"}
        self.mode_btn = segmented(p, list(self.modes), lambda v: self._mode_changed(), height=36)
        self.mode_btn.set(T("mode_adjust"))
        self.mode_btn.pack(fill="x")

        # adjust: volume, fades, music. These sit straight in the panel (not in a box of their
        # own) so a wide panel can spread them over columns.
        self.adj = p
        _before = set(p.winfo_children())
        r = row(self.adj, pady=(16, 0))
        label(r, T("volume")).pack(side=side("left"))
        self.vol_lbl = ctk.CTkLabel(r, text="100%", font=font(12, kind="mono"), text_color=TEXT)
        self.vol_lbl.pack(side=side("right"))
        self.volume = slider(self.adj, 0, 3, command=self._vol_changed, width=256, number_of_steps=60)
        self.volume.set(1.0)
        self.volume.pack(fill="x", pady=(8, 0))
        marks = ctk.CTkFrame(self.adj, fg_color="transparent")
        marks.pack(fill="x")
        for txt, pos in (("0%", 0.0), ("100%", 1 / 3), ("300%", 1.0)):
            ctk.CTkLabel(marks, text=txt, font=font(10, kind="mono"), text_color=MUTED, height=14).place(
                relx=pos, rely=0, anchor="n" if 0 < pos < 1 else ("nw" if pos == 0 else "ne"))
        marks.configure(height=16)
        self.fade_names = {(T("fade_off") if k == "off" else k): v for k, v in self.FADES}
        label(self.adj, T("fade_in")).pack(fill="x", pady=(14, 6))
        self.fade_in = segmented(self.adj, list(self.fade_names), lambda v: self._changed())
        self.fade_in.set(T("fade_off"))
        self.fade_in.pack(fill="x")
        label(self.adj, T("fade_out")).pack(fill="x", pady=(12, 6))
        self.fade_out = segmented(self.adj, list(self.fade_names), lambda v: self._changed())
        self.fade_out.set(T("fade_off"))
        self.fade_out.pack(fill="x")
        label(self.adj, T("music")).pack(fill="x", pady=(16, 6))
        self.music_btn = ghost_button(self.adj, T("add_music"), self._pick_music, height=36, icon_name="music")
        self.music_btn.pack(fill="x")
        self.music_box = ctk.CTkFrame(self.adj, fg_color=RAISED, corner_radius=8, border_width=1,
                                      border_color=BORDER)
        top = ctk.CTkFrame(self.music_box, fg_color="transparent")
        top.pack(fill="x", padx=10, pady=(8, 0))
        ctk.CTkLabel(top, text="", image=icon_img("music", "ink", 16), width=18).pack(side=side("left"))
        self.music_name = ctk.CTkLabel(top, text="", font=font(13), text_color=TEXT, anchor=anchor("w"))
        self.music_name.pack(side=side("left"), fill="x", expand=True, padx=8)
        icon_button(top, "close", self._clear_music, size=24, icon_size=14).pack(side=side("right"))
        r = ctk.CTkFrame(self.music_box, fg_color="transparent")
        r.pack(fill="x", padx=10, pady=(6, 10))
        label(r, T("music_level"), size=12).pack(side=side("left"))
        self.music_lbl = ctk.CTkLabel(r, text="40%", font=font(12, kind="mono"), text_color=TEXT, width=36)
        self.music_lbl.pack(side=side("right"))
        self.music_vol = slider(r, 0, 1, command=self._music_vol, width=110, number_of_steps=20)
        self.music_vol.set(0.4)
        self.music_vol.pack(side=side("right"), padx=6)
        self._adj_items = self._take(p, _before)
        self._adj_items.insert([w for w, _ in self._adj_items].index(self.music_btn) + 1,
                               (self.music_box, {"fill": "x"}))

        # extract: MP3 quality
        self.ext = p
        _before = set(p.winfo_children())
        label(self.ext, T("mp3_quality")).pack(fill="x", pady=(16, 8))
        self.bitrate = RadioList(self.ext, [("128 kbps", 128, T("mp3_small"), False),
                                            ("192 kbps", 192, T("mp3_good"), True),
                                            ("320 kbps", 320, T("mp3_best"), False)], 192, None)
        self.bitrate.pack(fill="x")
        self._ext_items = self._take(p, _before)

        self.hint = hint_label(p)
        self.hint.pack(fill="x", pady=(12, 0))
        self.pv.player.audio_hook = self._hook
        self._mode_changed()

    @property
    def mode(self):
        return self.modes[self.mode_btn.get()]

    @property
    def can_continue(self):
        return self.mode != "extract"

    @property
    def shareable(self):
        return self.mode != "extract" and not self.gif

    @property
    def video_out(self):
        return self.mode != "extract"

    @property
    def action(self):
        return T("export")

    def default_ext(self):
        return ".mp3" if self.mode == "extract" else super().default_ext()

    def suggested_name(self):
        return f"{self.base_name} (Qass){self.default_ext()}"

    # ---- settings of the adjust mode
    def levels(self):
        fi = self.fade_names.get(self.fade_in.get(), 0.0)
        fo = self.fade_names.get(self.fade_out.get(), 0.0)
        return float(self.volume.get()), fi, fo

    def _vol_changed(self, v):
        self.vol_lbl.configure(text=f"{round(float(v) * 100)}%")
        self._changed()

    def _music_vol(self, v):
        self.music_lbl.configure(text=f"{round(float(v) * 100)}%")
        self._changed()

    def _changed(self):
        """Hear the change: restart the sound shortly after the slider stops moving."""
        if self._restart_job:
            self.after_cancel(self._restart_job)
        self._restart_job = self.after(250, self._restart)

    def _restart(self):
        self._restart_job = None
        if self.pv.player.playing:
            self.pv.play()

    def _pick_music(self):
        path = filedialog.askopenfilename(title=T("add_music"), filetypes=[
            (T("audio_files"), "*.mp3 *.wav *.m4a *.aac *.ogg *.flac *.opus *.mp4 *.mkv *.webm"),
            (T("all_files"), "*.*")])
        if not path:
            return
        try:
            length = engine.media_duration(path)
        except Exception as ex:
            self.app.set_status(str(ex), BAD)
            return
        self.music = (path, length)
        self.music_name.configure(text=os.path.basename(path))
        self.music_box.pack(fill="x", after=self.music_btn)
        self.music_btn.pack_forget()
        self._changed()

    def _clear_music(self):
        self.music = None
        if self.mode == "adjust":
            self.music_btn.pack(fill="x", before=self.music_box)
        self.music_box.pack_forget()
        self._changed()

    def _hook(self, it, start, length):
        """The preview's sound: in Adjust it plays what the export will sound like."""
        if self.mode != "adjust":
            return [], ("[0:a]anull[aout]" if it.has_audio else None)
        vol, fi, fo = self.levels()
        music, mlen = self.music if self.music else (None, 0.0)
        return engine.audio_mix_args(vol, fi, fo, it.end, music, float(self.music_vol.get()),
                                     it.has_audio, start, mlen)

    def estimate(self, opts):
        i = self.info
        if not i:
            return None
        if self.mode == "extract":
            return self.bitrate.get() * 1000 / 8 * i.duration if i.has_audio else None
        if opts.lossless_ok and i.bitrate:
            v = max(0, i.bitrate - (160 if i.has_audio else 0)) * 1000 / 8 * i.duration
            return v if self.mode == "remove" else v + 192 * 1000 / 8 * i.duration
        return self._est(opts, i.duration, audio=self.mode == "adjust")

    def save_types(self):
        if self.mode == "extract":
            return [("MP3 audio", "*.mp3"), ("WAV audio", "*.wav")]
        return super().save_types()

    @staticmethod
    def _take(p, before):
        """The widgets just made in p, with how they were packed; then hide them."""
        items = []
        for w in p.winfo_children():
            if w not in before and w.winfo_manager() == "pack":
                info = dict(w.pack_info())
                info.pop("in", None)
                items.append((w, info))
                w.pack_forget()
        return items

    def _show_items(self, items):
        for w, info in items:
            if w is self.music_box and self.music is None:
                continue
            if w is self.music_btn and self.music is not None:
                continue
            w.pack(before=self.hint, **info)

    def _mode_changed(self):
        m = self.mode
        for w, _ in self._adj_items + self._ext_items:
            w.pack_forget()
        if m == "adjust":
            self._show_items(self._adj_items)
            self.hint.configure(text=T("adjust_hint"))
        elif m == "extract":
            self._show_items(self._ext_items)
            self.hint.configure(text=T("extract_hint"))
        else:
            self.hint.configure(text=T("remove_hint"))
        self.pv.player.audio_on = m != "remove"   # preview what you'll get
        self.pv.restart_if_playing()
        self.app.refresh_action()

    def after_open(self):
        if not self.info.has_audio:
            self.app.set_status(T("no_audio_warn"), BAD)

    def has_edit(self):
        if self.mode != "adjust":
            return True
        vol, fi, fo = self.levels()
        return abs(vol - 1) > 0.01 or fi or fo or self.music is not None

    def plan(self):
        self.require_video()
        i = self.info
        if self.mode == "remove":
            return ("job", lambda dst, o, p, c: engine.remove_audio(i.path, dst, i.duration, o, p, c))
        if self.mode == "adjust":
            vol, fi, fo = self.levels()
            music = self.music[0] if self.music else None
            mv = float(self.music_vol.get())
            if not i.has_audio and not music:
                raise ValueError(T("no_audio_add_music"))
            return ("job", lambda dst, o, p, c: engine.adjust_audio(
                i.path, dst, i.duration, vol, fi, fo, music, mv, i.has_audio, o, p, c))
        if not i.has_audio:
            raise ValueError(T("no_audio_warn"))
        br = self.bitrate.get()
        return ("job", lambda dst, o, p, c: engine.extract_audio(i.path, dst, i.duration, br, p, c))


class BlurPage(SingleVideoPage):
    key, nav_key, title_key, sub_key, action_key = "blur", "blur_nav", "blur_title", "blur_sub", "blur_action"
    draw = True

    def build_controls(self, p):
        self.pv.on_boxes_changed = self._boxes_changed
        self.pv.player.effect = self._effect
        self.pv.player.on_reset = self._reset_trackers
        self._trackers = {}

        self.effects = {T("eff_blur"): "blur", T("eff_pixel"): "pixelate"}
        self.effect = segmented(p, list(self.effects), lambda v: self.pv.restart_if_playing(), height=36)
        self.effect.set(T("eff_blur"))
        self.effect.pack(fill="x")
        r = row(p, pady=(14, 0))
        label(r, T("strength")).pack(side=side("left"))
        self.strength = slider(r, 5, 60, command=lambda v: self.pv.refresh(), width=170)
        self.strength.set(25)
        self.strength.pack(side=side("right"))
        r = row(p, pady=(14, 0))
        self.count = label(r, T("areas_none"), color=TEXT)
        self.count.pack(side=side("left"))
        ghost_button(r, T("clear_areas"), self.pv.clear_boxes, width=96, height=28).pack(side=side("right"))
        self.follow = switch(p, T("follow"), command=self._follow_changed)
        self.follow.pack(anchor=anchor("w"), pady=(14, 0))
        r = row(p, pady=(16, 0))
        label(r, T("when")).pack(side=side("left"))
        self.range_label = ctk.CTkLabel(r, text=T("whole"), font=font(12, kind="mono"), text_color=TEXT)
        self.range_label.pack(side=side("right"))
        r = row(p, pady=(8, 0))
        big_button(r, T("start_here"), self._set_start, height=36).pack(side=side("left"), fill="x", expand=True)
        big_button(r, T("end_here"), self._set_end, height=36).pack(
            side=side("left"), fill="x", expand=True, padx=(8, 0) if not i18n.mirrored() else (0, 8))
        ghost_button(p, T("whole"), self._whole, height=32).pack(fill="x", pady=(8, 0))
        self.hint = label(p, T("blur_tip"), size=12, color=MUTED)
        self.hint.configure(wraplength=256, justify="right" if i18n.rtl() else "left")
        self.hint.pack(fill="x", pady=(12, 0))
        self.t_start = self.t_end = None

    # live preview of the effect, on preview-sized frames
    def _reset_trackers(self):
        self._trackers = {}

    def _effect(self, frame, t, scale, k, live):
        if self.t_start is not None and not (self.t_start <= t <= self.t_end):
            return frame
        mode = self.effects[self.effect.get()]
        strength = max(1.0, float(self.strength.get()) * scale)
        follow = bool(self.follow.get())
        import cv2
        for n, b in enumerate(list(self.pv.boxes)):
            x, y, w, h = (v * scale for v in b[:4])
            if follow:
                if t + 0.02 < b[4]:
                    continue
                if live:
                    tr = self._trackers.get(n)
                    if tr is None:
                        tr = engine._make_tracker()
                        tr.init(frame, (int(x), int(y), max(2, int(w)), max(2, int(h))))
                        self._trackers[n] = [tr, x, y]
                    else:
                        ok, r = tr[0].update(frame)
                        if ok:
                            tr[1] = r[0] + r[2] / 2 - w / 2
                            tr[2] = r[1] + r[3] / 2 - h / 2
                        x, y = tr[1], tr[2]
                x, y, w, h = x - w * .12, y - h * .12, w * 1.24, h * 1.24
            engine._apply_effect(frame, (x, y, w, h), mode, strength)
        return frame

    def snapshot_filter(self, img, t):
        frame = np.array(img)
        self._trackers = {}
        frame = self._effect(frame, t, 1.0, 0, False)
        return Image.fromarray(frame)

    def _follow_changed(self):
        self.hint.configure(text=T("follow_hint") if self.follow.get() else T("blur_tip"))
        self.pv.restart_if_playing()

    def after_open(self):
        self._whole()
        self._boxes_changed()

    def _boxes_changed(self):
        n = len(self.pv.boxes)
        self.count.configure(text=T("areas_none") if n == 0 else T("areas_n", n=n))
        self._trackers = {}

    def undo(self):
        return self.pv.undo()

    def mark_in(self):
        self._set_start()

    def mark_out(self):
        self._set_end()

    def _set_start(self):
        if not self.info:
            return
        self.t_start = self.pv.pos
        if self.t_end is None or self.t_end <= self.t_start:
            self.t_end = self.info.duration
        self._show_range()

    def _set_end(self):
        if not self.info:
            return
        self.t_end = self.pv.pos
        if self.t_start is None or self.t_start >= self.t_end:
            self.t_start = 0.0
        self._show_range()

    def _whole(self):
        self.t_start = self.t_end = None
        self.range_label.configure(text=T("whole"))
        self.pv.timeline.ranges = []
        self.pv.timeline.redraw()
        self.pv.refresh()

    def _show_range(self):
        arrow = "→"
        self.range_label.configure(text=f"{fmt_time(self.t_start)}  {arrow}  {fmt_time(self.t_end)}")
        self.pv.timeline.ranges = [(self.t_start, self.t_end, BLUR_BOX)]
        self.pv.timeline.redraw()
        self.pv.refresh()

    def has_edit(self):
        return bool(self.pv.boxes)

    def plan(self):
        self.require_video()
        if not self.pv.boxes:
            raise ValueError(T("need_area"))
        i, size = self.info, self.frame_size
        boxes, s = list(self.pv.boxes), int(self.strength.get())
        a, b = self.t_start, self.t_end
        mode = self.effects[self.effect.get()]
        if self.follow.get():
            return ("job", lambda dst, o, p, c: engine.blur_tracked(
                i.path, dst, boxes, i, size, s, a, b, mode, o, p, c))
        return ("job", lambda dst, o, p, c: engine.blur(
            i.path, dst, boxes, i.duration, s, a, b, mode, o, p, c))


class CropPage(SingleVideoPage):
    key, nav_key, title_key, sub_key, action_key = "crop", "crop_nav", "crop_title", "crop_sub", "crop_action"
    RATIOS = [("free", None), ("16:9", 16 / 9), ("9:16", 9 / 16), ("1:1", 1.0), ("4:5", 4 / 5)]
    GRAB = 10

    def build_controls(self, p):
        self.rect = None              # [x, y, w, h] in video pixels
        self.history = []
        self._drag = None
        self.ratio_names = {(T("crop_free") if k == "free" else k): r for k, r in self.RATIOS}
        label(p, T("crop_shape")).pack(fill="x", pady=(0, 6))
        self.ratio = segmented(p, list(self.ratio_names), self._ratio_changed, height=36)
        self.ratio.set(T("crop_free"))
        self.ratio.pack(fill="x")
        grid = ctk.CTkFrame(p, fg_color="transparent")
        grid.pack(fill="x", pady=(14, 0))
        self.fields = {}
        for n, key in enumerate(("W", "H", "X", "Y")):
            f = ctk.CTkFrame(grid, fg_color=FIELD, corner_radius=6, height=32)
            f.grid(row=n // 2, column=n % 2, sticky="ew", padx=(0, 4) if n % 2 == 0 else (4, 0), pady=(0, 8))
            ctk.CTkLabel(f, text=key, font=font(11, kind="mono"), text_color=MUTED, width=18).pack(
                side=side("left"), padx=(8, 0))
            lab = ctk.CTkLabel(f, text="–", font=font(12, kind="mono"), text_color=TEXT)
            lab.pack(side=side("right"), padx=10)
            self.fields[key] = lab
        grid.grid_columnconfigure((0, 1), weight=1)
        self.out_size = label(p, "", size=12, color=MUTED)
        self.out_size.pack(fill="x")
        r = row(p, pady=(12, 0))
        ghost_button(r, T("crop_center"), self._center, height=32).pack(side=side("left"), fill="x", expand=True)
        ghost_button(r, T("crop_reset"), self._reset, height=32, icon_name="reset").pack(
            side=side("left"), fill="x", expand=True, padx=(8, 0) if not i18n.mirrored() else (0, 8))
        hint = hint_label(p, T("crop_hint"))
        hint.pack(fill="x", pady=(12, 0))
        # rotate and flip
        self.rot, self.hflip, self.vflip = 0, False, False
        label(p, T("rotate_flip")).pack(fill="x", pady=(18, 6))
        r = row(p, pady=(0, 0))
        for n, (ic, tip, fn) in enumerate((("rotate", T("rotate"), self._rotate),
                                           ("fliph", T("flip_h"), lambda: self._flip("h")),
                                           ("flipv", T("flip_v"), lambda: self._flip("v")))):
            b = ctk.CTkButton(r, text=tip, image=icon_img(ic, "second", 16), compound="top", height=56,
                              font=font(11), fg_color=RAISED, hover_color=HOVER, border_width=1,
                              border_color=BORDER, text_color=TEXT, corner_radius=8, command=fn)
            b.grid(row=0, column=n, sticky="ew", padx=(0, 6) if n < 2 else 0)
            r.grid_columnconfigure(n, weight=1, uniform="rot")
        self.turn_lbl = hint_label(p)
        self.turn_lbl.pack(fill="x", pady=(6, 0))
        self.pv.overlay = self._draw_crop
        self.pv.image_filter = self._dim_outside
        c = self.pv.canvas
        c.unbind("<ButtonPress-1>")
        c.bind("<ButtonPress-1>", self._press)
        c.bind("<B1-Motion>", self._motion)
        c.bind("<ButtonRelease-1>", self._release)
        c.bind("<Motion>", self._hover)

    # ---- rotate / flip (the preview shows it, and the box is drawn on the turned picture)
    def _transform(self):
        return engine.transform_filter(self.rot, self.hflip, self.vflip)

    def _apply_transform(self, keep_box=False):
        self.pv.player.pre_filter = self._transform()
        w, h = self._vsize()
        self.pv.set_items([Item.from_info(self.info, size=(w, h))], keep_pos=True)
        if not keep_box:
            self.history = []
            self.rect = self._fit(self.ratio_names[self.ratio.get()])
        parts = []
        if self.rot:
            parts.append(f"{self.rot}°")
        if self.hflip:
            parts.append(T("flip_h"))
        if self.vflip:
            parts.append(T("flip_v"))
        self.turn_lbl.configure(text=T("turned", what=" · ".join(parts)) if parts else "")
        self._changed()

    def _rotate(self):
        if not self.info:
            return
        self.rot = (self.rot + 90) % 360
        self._apply_transform()

    def _flip(self, which):
        if not self.info:
            return
        if which == "h":
            self.hflip = not self.hflip
        else:
            self.vflip = not self.vflip
        self._apply_transform()

    # ---- geometry
    def _vsize(self):
        w, h = self.frame_size or (self.info.width, self.info.height)
        return (h, w) if self.rot in (90, 270) else (w, h)

    def _full(self):
        w, h = self._vsize()
        return [0, 0, w, h]

    def _fit(self, ratio, around=None):
        """Largest box with this ratio that fits, centred on around (or the middle)."""
        W, H = self._vsize()
        if ratio is None:
            return self._full()
        w, h = (W, W / ratio) if W / ratio <= H else (H * ratio, H)
        cx, cy = around or (W / 2, H / 2)
        x = min(max(0, cx - w / 2), W - w)
        y = min(max(0, cy - h / 2), H - h)
        return [x, y, w, h]

    def _ratio_changed(self, _=None):
        if not self.info:
            return
        r = self.rect or self._full()
        self.history.append(list(r))
        self.rect = self._fit(self.ratio_names[self.ratio.get()], (r[0] + r[2] / 2, r[1] + r[3] / 2))
        self._changed()

    def _center(self):
        if not self.info or not self.rect:
            return
        W, H = self._vsize()
        self.history.append(list(self.rect))
        self.rect[0], self.rect[1] = (W - self.rect[2]) / 2, (H - self.rect[3]) / 2
        self._changed()

    def _reset(self):
        if not self.info:
            return
        self.history.append(list(self.rect or self._full()))
        self.ratio.set(T("crop_free"))
        self.rect = self._full()
        self._changed()

    def undo(self):
        if not self.history:
            return False
        self.rect = self.history.pop()
        self._changed()
        return True

    def after_open(self):
        self.history = []
        self.rot, self.hflip, self.vflip = 0, False, False
        self.pv.player.pre_filter = None
        self.turn_lbl.configure(text="")
        self._ratio_changed()

    def out_shape(self):
        base = super().out_shape()
        if not base or not self.rect:
            return base
        return base[0], int(self.rect[2]), int(self.rect[3])

    def snapshot_filter(self, img, t):
        turn = {90: Image.Transpose.ROTATE_270, 180: Image.Transpose.ROTATE_180,   # clockwise
                270: Image.Transpose.ROTATE_90}.get(self.rot)
        if turn is not None:
            img = img.transpose(turn)
        if self.hflip:
            img = img.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
        if self.vflip:
            img = img.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
        if self.rect:
            x, y, w, h = self.rect
            img = img.crop((int(x), int(y), int(x + w), int(y + h)))
        return img

    def _changed(self):
        x, y, w, h = (int(round(v)) for v in self.rect)
        for k, v in zip("WHXY", (w - w % 2, h - h % 2, x - x % 2, y - y % 2)):
            self.fields[k].configure(text=str(v))
        W, H = self._vsize()
        self.out_size.configure(text=T("crop_from", a=f"{W}×{H}", b=f"{w - w % 2}×{h - h % 2}"))
        self.pv.refresh()
        if not self.pv.player.playing and self.pv._last_frame is not None:
            self.pv._render()

    # ---- drawing on the preview
    def _dim_outside(self, img, scale):
        """Darken the picture outside the box (on the preview image itself)."""
        if not self.rect:
            return img
        x, y, w, h = (v * scale for v in self.rect)
        from PIL import ImageDraw
        mask = Image.new("L", img.size, 150)
        ImageDraw.Draw(mask).rectangle((x, y, max(x, x + w - 1), max(y, y + h - 1)), fill=0)
        return Image.composite(Image.new("RGB", img.size, (0, 0, 0)), img.convert("RGB"), mask)

    def _draw_crop(self):
        g = self.pv._geom
        if not g or not self.rect:
            return
        c = self.pv.canvas
        ox, oy, w, h = g[:4]
        x1, y1 = self.pv._to_canvas(self.rect[0], self.rect[1])
        x2, y2 = self.pv._to_canvas(self.rect[0] + self.rect[2], self.rect[1] + self.rect[3])
        for k in (1, 2):                                    # rule of thirds
            xx = x1 + (x2 - x1) * k / 3
            yy = y1 + (y2 - y1) * k / 3
            c.create_line(xx, y1, xx, y2, fill="#ffffff", dash=(2, 4))
            c.create_line(x1, yy, x2, yy, fill="#ffffff", dash=(2, 4))
        c.create_rectangle(x1, y1, x2, y2, outline=ACCENT, width=2)
        L = 14
        for px, py, dx, dy in ((x1, y1, 1, 1), (x2, y1, -1, 1), (x1, y2, 1, -1), (x2, y2, -1, -1)):
            c.create_line(px, py, px + L * dx, py, fill=ACCENT, width=4)
            c.create_line(px, py, px, py + L * dy, fill=ACCENT, width=4)

    # ---- mouse
    def _hit(self, cx, cy):
        if not self.rect or not self.pv._geom:
            return None
        x1, y1 = self.pv._to_canvas(self.rect[0], self.rect[1])
        x2, y2 = self.pv._to_canvas(self.rect[0] + self.rect[2], self.rect[1] + self.rect[3])
        for (px, py), corner in (((x1, y1), "nw"), ((x2, y1), "ne"), ((x1, y2), "sw"), ((x2, y2), "se")):
            if abs(cx - px) <= self.GRAB and abs(cy - py) <= self.GRAB:
                return corner
        if x1 <= cx <= x2 and y1 <= cy <= y2:
            return "move"
        return None

    def _hover(self, e):
        if not self.info or self._drag:
            return
        hit = self._hit(e.x, e.y)
        cur = {"nw": "size_nw_se", "se": "size_nw_se", "ne": "size_ne_sw", "sw": "size_ne_sw",
               "move": "fleur"}.get(hit, "crosshair")
        try:
            self.pv.canvas.configure(cursor=cur)
        except tk.TclError:
            self.pv.canvas.configure(cursor="crosshair")

    def _press(self, e):
        if not self.info:
            self.pv._empty_click()
            return
        if self.pv.player.playing:
            self.pv.pause()
        hit = self._hit(e.x, e.y)
        vx, vy = self.pv._to_video(e.x, e.y)
        self._drag = (hit or "new", vx, vy, list(self.rect))
        self.history.append(list(self.rect))

    def _motion(self, e):
        if not self._drag:
            return
        kind, sx, sy, r0 = self._drag
        W, H = self._vsize()
        vx, vy = self.pv._to_video(e.x, e.y)
        ratio = self.ratio_names[self.ratio.get()]
        if kind == "move":
            x = min(max(0, r0[0] + vx - sx), W - r0[2])
            y = min(max(0, r0[1] + vy - sy), H - r0[3])
            self.rect = [x, y, r0[2], r0[3]]
        else:
            if kind == "new":
                ax, ay = sx, sy
            else:   # the opposite corner stays put
                ax = r0[0] + (r0[2] if "w" in kind else 0)
                ay = r0[1] + (r0[3] if "n" in kind else 0)
            w, h = abs(vx - ax), abs(vy - ay)
            if ratio:
                if w / max(h, 1) > ratio:
                    w = h * ratio
                else:
                    h = w / ratio
            w, h = max(16, w), max(16, h)
            x = ax - w if vx < ax else ax
            y = ay - h if vy < ay else ay
            x, y = max(0, x), max(0, y)
            w, h = min(w, W - x), min(h, H - y)
            if ratio:
                if w / h > ratio:
                    w = h * ratio
                else:
                    h = w / ratio
            self.rect = [x, y, w, h]
        self._changed()

    def _release(self, e):
        if self._drag and self._drag[3] == self.rect:
            self.history.pop()          # a click without a drag changes nothing
        self._drag = None

    # ---- export
    def estimate(self, opts):
        if not self.info or not self.rect:
            return None
        i = self.info
        return engine.estimate_size(i.duration, int(self.rect[2]), int(self.rect[3]), i.bitrate, opts,
                                    False, i.has_audio)

    def has_edit(self):
        if not self.info or not self.rect:
            return False
        W, H = self._vsize()
        return bool(self._transform()) or self.rect[2] < W - 1 or self.rect[3] < H - 1

    def plan(self):
        self.require_video()
        i, box = self.info, list(self.rect or self._full())
        W, H = self._vsize()
        if box[2] >= W - 1 and box[3] >= H - 1:
            box = None                 # the whole picture: only rotate / flip (or just re-save)
        tf = self._transform()
        # FFmpeg turns phone videos upright before cropping, so the preview's pixels match
        return ("job", lambda dst, o, p, c: engine.crop(i.path, dst, box, i.duration, i.has_audio, o, p, c,
                                                        transform=tf))


def parse_color(text, widget=None):
    """Any common colour code to '#rrggbb': #f80, #ff8800, ff8800, rgb(255, 136, 0),
    255 136 0, hsl(32, 100%, 50%), hsv(32, 100%, 100%) or a name like 'orange'. None if unknown."""
    import colorsys
    import re
    t = (text or "").strip().lower()
    if not t:
        return None
    m = re.fullmatch(r"#?([0-9a-f]{3}|[0-9a-f]{6})", t)
    if m:
        h = m[1] if len(m[1]) == 6 else "".join(c * 2 for c in m[1])
        return "#" + h
    nums = [float(v) for v in re.findall(r"-?\d+(?:\.\d+)?", t)]
    if t.startswith(("hsl", "hsv", "hsb")) and len(nums) >= 3:
        h, a, b = nums[0] / 360 % 1, min(nums[1], 100) / 100, min(nums[2], 100) / 100
        r, g, bl = colorsys.hls_to_rgb(h, b, a) if t.startswith("hsl") else colorsys.hsv_to_rgb(h, a, b)
        return "#%02x%02x%02x" % tuple(round(v * 255) for v in (r, g, bl))
    if (t.startswith("rgb") or re.fullmatch(r"[\d.\s,;/]+", t)) and len(nums) >= 3:
        return "#%02x%02x%02x" % tuple(int(min(255, max(0, v))) for v in nums[:3])
    if widget is not None and re.fullmatch(r"[a-z ]+", t):
        try:
            r, g, b = widget.winfo_rgb(t.replace(" ", ""))
            return "#%02x%02x%02x" % (r // 257, g // 257, b // 257)
        except tk.TclError:
            return None
    return None


class ColorPanel(ctk.CTkFrame):
    """Pick any colour: a shade square, a hue bar and one box for a colour code."""
    SV_H, HUE_H = 120, 12

    def __init__(self, master, color, on_change):
        super().__init__(master, fg_color=RAISED, corner_radius=10, border_width=1, border_color=BORDER)
        import colorsys
        self.on_change = on_change
        r, g, b = (int(color[i:i + 2], 16) / 255 for i in (1, 3, 5))
        self.h, self.s, self.v = colorsys.rgb_to_hsv(r, g, b)
        self.sv = tk.Canvas(self, height=self.SV_H, highlightthickness=0, bd=0, bg=RAISED, cursor="crosshair")
        self.sv.pack(fill="x", padx=10, pady=(10, 8))
        self.hue = tk.Canvas(self, height=self.HUE_H, highlightthickness=0, bd=0, bg=RAISED, cursor="hand2")
        self.hue.pack(fill="x", padx=10)
        r = ctk.CTkFrame(self, fg_color="transparent")
        r.pack(fill="x", padx=10, pady=(10, 10))
        self.preview = ctk.CTkFrame(r, width=30, height=30, corner_radius=15, border_width=2,
                                    border_color=BORDER)
        self.preview.pack(side="left")
        self.entry = ctk.CTkEntry(r, height=30, font=font(12, kind="mono"), fg_color=FIELD, text_color=TEXT,
                                  border_width=1, border_color=BORDER, corner_radius=6,
                                  placeholder_text=T("color_code"), placeholder_text_color=MUTED)
        self.entry.pack(side="left", fill="x", expand=True, padx=(8, 0))
        self.entry.bind("<Return>", lambda e: self._typed())
        self.entry.bind("<FocusOut>", lambda e: self._typed(quiet=True))
        self.note = ctk.CTkLabel(self, text=T("color_code_hint"), font=font(11), text_color=MUTED, anchor="w",
                                 height=14)
        self.note.pack(fill="x", padx=10, pady=(0, 8))
        for ev, fn in (("<ButtonPress-1>", self._sv_at), ("<B1-Motion>", self._sv_at)):
            self.sv.bind(ev, fn)
        for ev, fn in (("<ButtonPress-1>", self._hue_at), ("<B1-Motion>", self._hue_at)):
            self.hue.bind(ev, fn)
        self.sv.bind("<Configure>", lambda e: self._paint(True))
        self.hue.bind("<Configure>", lambda e: self._paint(True))
        self._sv_img = self._hue_img = None
        self._img_key = None
        self._show_code()

    @property
    def hex(self):
        import colorsys
        r, g, b = colorsys.hsv_to_rgb(self.h, self.s, self.v)
        return "#%02x%02x%02x" % (round(r * 255), round(g * 255), round(b * 255))

    def _paint(self, rebuild=False):
        W = self.sv.winfo_width()
        if W < 20:
            return
        key = (W, round(self.h, 3))
        if rebuild or key != self._img_key:
            import colorsys
            self._img_key = key
            sx = np.linspace(0, 1, W, dtype=np.float32)[None, :]
            vy = np.linspace(1, 0, self.SV_H, dtype=np.float32)[:, None]
            base = np.array(colorsys.hsv_to_rgb(self.h, 1, 1), np.float32)
            img = vy[..., None] * (1 - sx[..., None] + sx[..., None] * base)   # white→hue, then darker
            self._sv_img = ImageTk.PhotoImage(Image.fromarray((img * 255).astype(np.uint8)))
            hx = np.linspace(0, 1, W, endpoint=False)
            row = np.array([colorsys.hsv_to_rgb(v, 1, 1) for v in hx], np.float32)
            strip = np.repeat(row[None, :, :], self.HUE_H, axis=0)
            self._hue_img = ImageTk.PhotoImage(Image.fromarray((strip * 255).astype(np.uint8)))
        self.sv.delete("all")
        self.sv.create_image(0, 0, anchor="nw", image=self._sv_img)
        x, y = self.s * (W - 1), (1 - self.v) * (self.SV_H - 1)
        ring = "#000000" if self.v > 0.6 and self.s < 0.5 else "#ffffff"
        self.sv.create_oval(x - 6, y - 6, x + 6, y + 6, outline=ring, width=2)
        self.hue.delete("all")
        self.hue.create_image(0, 0, anchor="nw", image=self._hue_img)
        hx = self.h * (W - 1)
        self.hue.create_rectangle(hx - 2, 0, hx + 2, self.HUE_H, outline="#ffffff", width=2)

    def _sv_at(self, e):
        W = max(1, self.sv.winfo_width() - 1)
        self.s = min(1, max(0, e.x / W))
        self.v = min(1, max(0, 1 - e.y / (self.SV_H - 1)))
        self._changed()

    def _hue_at(self, e):
        self.h = min(0.999, max(0, e.x / max(1, self.hue.winfo_width() - 1)))
        self._changed()

    def _changed(self):
        self._paint()
        self._show_code()
        self.on_change(self.hex)

    def _show_code(self):
        self.preview.configure(fg_color=self.hex)
        self.entry.delete(0, "end")
        self.entry.insert(0, self.hex)

    def set(self, color):
        import colorsys
        r, g, b = (int(color[i:i + 2], 16) / 255 for i in (1, 3, 5))
        self.h, self.s, self.v = colorsys.rgb_to_hsv(r, g, b)
        self._paint()
        self._show_code()

    def _typed(self, quiet=False):
        c = parse_color(self.entry.get(), self)
        if c is None:
            if not quiet:
                self.note.configure(text=T("color_unknown"), text_color=BAD)
            return
        self.note.configure(text=T("color_code_hint"), text_color=MUTED)
        if c != self.hex:
            self.set(c)
            self.on_change(c)


class TextPage(SingleVideoPage):
    key, nav_key, title_key, sub_key = "text", "text_nav", "text_title", "text_sub"
    COLORS = ["#ffffff", "#111111", "#f5a524", "#e5484d", "#3fb27f", "#4f8cff"]
    PLACES = {"top": 0.12, "middle": 0.5, "bottom": 0.86}

    @property
    def action(self):
        return T("export")

    def build_controls(self, p):
        # what the preview thread reads (never Tk widgets from that thread)
        self.state = ("", 8.0, "#ffffff", "shadow")
        self.center = [0.5, self.PLACES["bottom"]]
        self.boxf = None                 # text box (width, height) as shares of the video (None: fits the text)
        self.t_start = self.t_end = None
        self._cache = {}
        self._drag = None
        label(p, T("text_label")).pack(fill="x", pady=(0, 6))
        self.box = ctk.CTkTextbox(p, height=72, font=font(14), fg_color=FIELD, text_color=TEXT,
                                  border_width=1, border_color=BORDER, corner_radius=8, wrap="word")
        self.box.pack(fill="x")
        self.box.bind("<KeyRelease>", lambda e: self._changed())
        if i18n.rtl():
            self.box._textbox.tag_configure("rtl", justify="right")
        r = row(p, pady=(14, 0))
        label(r, T("text_size")).pack(side=side("left"))
        self.size_lbl = ctk.CTkLabel(r, text="", font=font(12, kind="mono"), text_color=TEXT)
        self.size_lbl.pack(side=side("right"))
        self.size = slider(p, 2, 40, command=lambda v: self._changed(), width=256)
        self.size.set(8)
        self.size.pack(fill="x", pady=(8, 0))
        label(p, T("text_color")).pack(fill="x", pady=(14, 6))
        self.color_panel = None
        self._color_slot = ctk.CTkFrame(p, fg_color="transparent", height=1)
        self._color_slot.pack(fill="x")
        sw = ctk.CTkFrame(p, fg_color="transparent")
        sw.pack(fill="x")
        self.swatches = {}
        for c in self.COLORS:
            b = ctk.CTkButton(sw, text="", width=30, height=30, corner_radius=15, fg_color=c, hover_color=c,
                              border_width=2, command=lambda c=c: self._pick_color(c))
            b.pack(side=side("left"), padx=(0, 8) if not i18n.mirrored() else (8, 0))
            self.swatches[c] = b
        # any colour: the last circle opens a colour picker and then shows the colour you chose
        self.custom = "#9b5cff"
        self.custom_btn = ctk.CTkButton(sw, text="", width=30, height=30, corner_radius=15, border_width=2,
                                        image=icon_img("plus", "text", 14), command=self._pick_custom)
        self.custom_btn.pack(side=side("left"))
        label(p, T("text_style")).pack(fill="x", pady=(14, 6))
        self.styles = {T("style_plain"): "plain", T("style_shadow"): "shadow", T("style_box"): "box"}
        self.style = segmented(p, list(self.styles), lambda v: self._changed())
        self.style.set(T("style_shadow"))
        self.style.pack(fill="x")
        label(p, T("text_pos")).pack(fill="x", pady=(14, 6))
        self.places = {T("pos_top"): "top", T("pos_middle"): "middle", T("pos_bottom"): "bottom"}
        self.place_btn = segmented(p, list(self.places), self._place)
        self.place_btn.set(T("pos_bottom"))
        self.place_btn.pack(fill="x")
        hint_label(p, T("text_drag")).pack(fill="x", pady=(6, 0))
        r = row(p, pady=(16, 0))
        label(r, T("when")).pack(side=side("left"))
        self.range_label = ctk.CTkLabel(r, text=T("whole"), font=font(12, kind="mono"), text_color=TEXT)
        self.range_label.pack(side=side("right"))
        r = row(p, pady=(8, 0))
        big_button(r, T("start_here"), self._set_start, height=36).pack(side=side("left"), fill="x", expand=True)
        big_button(r, T("end_here"), self._set_end, height=36).pack(
            side=side("left"), fill="x", expand=True, padx=(8, 0) if not i18n.mirrored() else (0, 8))
        ghost_button(p, T("whole"), self._whole, height=32).pack(fill="x", pady=(8, 0))
        self.pv.player.effect = self._effect
        self.pv.overlay = self._outline
        c = self.pv.canvas
        c.unbind("<ButtonPress-1>")
        c.bind("<ButtonPress-1>", self._press)
        c.bind("<B1-Motion>", self._motion)
        c.bind("<ButtonRelease-1>", lambda e: setattr(self, "_drag", None))
        c.bind("<Motion>", self._hover)
        self._paint_swatches()
        self._changed()

    # ---- settings
    def _pick_color(self, c):
        if self.color_panel is not None and c in self.swatches:
            self.color_panel.set(c)
        self.state = self.state[:2] + (c,) + self.state[3:]
        self._paint_swatches()
        self._changed()

    def _paint_swatches(self):
        cur = self.state[2]
        for c, b in self.swatches.items():
            b.configure(border_color=ACCENT if c == cur else BORDER)
        on = cur not in self.swatches
        self.custom_btn.configure(fg_color=cur if on else RAISED, hover_color=cur if on else HOVER,
                                  border_color=ACCENT if on else BORDER,
                                  image=None if on else icon_img("plus", "text", 14))

    def _pick_custom(self):
        """Open (or close) the colour picker above the circles."""
        if self.color_panel is not None:
            self.color_panel.destroy()
            self.color_panel = None
            self._color_slot.configure(height=1)
            return
        start = self.state[2] if self.state[2] not in self.swatches else self.custom
        self.color_panel = ColorPanel(self._color_slot, start, self._custom_changed)
        self.color_panel.pack(fill="x", pady=(0, 10))
        self._custom_changed(start)

    def _custom_changed(self, c):
        self.custom = c
        self._pick_color(c)

    def _place(self, v):
        self.center = [0.5, self.PLACES[self.places[v]]]
        self._changed()

    def _changed(self):
        if i18n.rtl():
            self.box._textbox.tag_add("rtl", "1.0", "end")
        text = self.box.get("1.0", "end").rstrip("\n")
        size = float(self.size.get())
        self.size_lbl.configure(text=f"{round(size)}%")
        self.state = (text, size, self.state[2], self.styles[self.style.get()])
        self.pv.refresh()
        if not self.pv.player.playing and self.pv._last_frame is not None:
            self.pv._render()

    def _image(self, scale):
        """The caption drawn for a picture scale (1 = the video's own size). Cached."""
        text, size, color, style = self.state
        if not text.strip() or not self.frame_size:
            return None
        px = size / 100 * self.frame_size[1] * scale
        box = None
        if self.boxf:
            box = (round(self.boxf[0] * self.frame_size[0] * scale), round(self.boxf[1] * self.frame_size[1] * scale))
        key = (text, round(px), color, style, box)
        if key not in self._cache:
            if len(self._cache) > 40:
                self._cache.clear()
            self._cache[key] = textart.render(text, px, color, style, box=box)
        return self._cache[key]

    def _spot(self, img, scale):
        """Top-left corner for the caption, kept inside the picture."""
        W, H = (v * scale for v in self.frame_size)
        x = self.center[0] * W - img.width / 2
        y = self.center[1] * H - img.height / 2
        return int(min(max(0, x), max(0, W - img.width))), int(min(max(0, y), max(0, H - img.height)))

    # ---- preview
    def _effect(self, frame, t, scale, k, live):
        if self.t_start is not None and not (self.t_start <= t <= self.t_end):
            return frame
        img = self._image(scale)
        if img is None:
            return frame
        x, y = self._spot(img, scale)
        h, w = frame.shape[:2]
        cw, ch = min(img.width, w - x), min(img.height, h - y)
        if cw <= 0 or ch <= 0:
            return frame
        arr = np.asarray(img)[:ch, :cw]
        a = arr[..., 3:4].astype(np.float32) / 255.0
        region = frame[y:y + ch, x:x + cw].astype(np.float32)
        frame[y:y + ch, x:x + cw] = (region * (1 - a) + arr[..., :3] * a).astype(np.uint8)
        return frame

    def snapshot_filter(self, img, t):
        return Image.fromarray(self._effect(np.array(img), t, 1.0, 0, False))

    def _bbox(self):
        """Caption box on the canvas, or None."""
        g = self.pv._geom
        if not g or not self.frame_size:
            return None
        scale = g[2] / g[4]
        img = self._image(scale)
        if img is None:
            return None
        x, y = self._spot(img, scale)
        return g[0] + x, g[1] + y, g[0] + x + img.width, g[1] + y + img.height

    # ---- the box around the caption: 8 handles, like a text box in Word
    HANDLE_CUR = {"nw": "size_nw_se", "se": "size_nw_se", "ne": "size_ne_sw", "sw": "size_ne_sw",
                  "n": "sb_v_double_arrow", "s": "sb_v_double_arrow", "e": "sb_h_double_arrow",
                  "w": "sb_h_double_arrow"}

    def _handles(self):
        b = self._bbox()
        if not b:
            return {}
        x0, y0, x1, y1 = b[0] - 4, b[1] - 4, b[2] + 4, b[3] + 4
        xm, ym = (x0 + x1) / 2, (y0 + y1) / 2
        return {"nw": (x0, y0), "n": (xm, y0), "ne": (x1, y0), "e": (x1, ym),
                "se": (x1, y1), "s": (xm, y1), "sw": (x0, y1), "w": (x0, ym)}

    def _outline(self):
        b = self._bbox()
        if b and not self.pv.player.playing:
            c = self.pv.canvas
            c.create_rectangle(b[0] - 4, b[1] - 4, b[2] + 4, b[3] + 4, outline=ACCENT, dash=(4, 3))
            for x, y in self._handles().values():
                c.create_rectangle(x - 4, y - 4, x + 4, y + 4, fill="#ffffff", outline=ACCENT, width=2)

    def _handle_at(self, x, y):
        for k, (hx, hy) in self._handles().items():
            if abs(x - hx) <= 8 and abs(y - hy) <= 8:
                return k
        return None

    def _hover(self, e):
        if not self.info or self._drag:
            return
        b = self._bbox()
        h = self._handle_at(e.x, e.y)
        if h:
            cur = self.HANDLE_CUR[h]
        elif b and b[0] <= e.x <= b[2] and b[1] <= e.y <= b[3]:
            cur = "fleur"
        else:
            cur = "crosshair"
        try:
            self.pv.canvas.configure(cursor=cur)
        except tk.TclError:
            self.pv.canvas.configure(cursor="sizing")

    # ---- drag the caption on the picture, or a handle to resize it
    def _press(self, e):
        if not self.info:
            self.pv._empty_click()
            return
        if self.pv.player.playing:
            self.pv.pause()
        g = self.pv._geom
        if not g:
            return
        b = self._bbox()
        h = self._handle_at(e.x, e.y)
        if h and b:
            # the opposite side stays where it is
            fx = b[2] if "w" in h else b[0] if "e" in h else None
            fy = b[3] if "n" in h else b[1] if "s" in h else None
            self._drag = ("size", h, fx, fy, b[2] - b[0], b[3] - b[1], float(self.size.get()), self.boxf)
            return
        self._drag = (e.x, e.y, list(self.center))
        if not (b and b[0] <= e.x <= b[2] and b[1] <= e.y <= b[3]):   # click elsewhere: move it there
            self._drag = (e.x, e.y, [(e.x - g[0]) / g[2], (e.y - g[1]) / g[3]])
            self._motion(e)

    def _resize_to(self, e):
        _, h, fx, fy, w0, h0, s0, box0 = self._drag
        g = self.pv._geom
        bw, bh = box0 if box0 else (w0 / g[2], h0 / g[3])
        if h in ("e", "w"):                       # sides: the box gets narrower or wider, text wraps
            bw = max(24.0, abs(e.x - fx) - 4) / g[2]
            self.boxf = (min(1.0, bw), bh)
        elif h in ("n", "s"):                     # top and bottom: the box gets shorter or taller
            bh = max(16.0, abs(e.y - fy) - 4) / g[3]
            self.boxf = (bw, min(1.0, bh))
        else:                                     # corners: box and text grow or shrink together
            dx, dy = max(0.0, abs(e.x - fx) - 4), max(0.0, abs(e.y - fy) - 4)
            r = max(0.1, (dx * w0 + dy * h0) / max(1.0, w0 * w0 + h0 * h0))
            new = min(40.0, max(2.0, s0 * r))
            r = new / s0
            self.size.set(new)
            if box0:
                self.boxf = (min(1.0, box0[0] * r), min(1.0, box0[1] * r))
        self._changed()
        # keep the opposite side in place, using the size the text really has now
        nb = self._bbox()
        if not nb:
            return
        nw, nh = nb[2] - nb[0], nb[3] - nb[1]
        cx, cy = (nb[0] + nb[2]) / 2, (nb[1] + nb[3]) / 2
        if fx is not None:
            cx = fx - nw / 2 if "w" in h else fx + nw / 2
        if fy is not None:
            cy = fy - nh / 2 if "n" in h else fy + nh / 2
        self.center = [min(1, max(0, (cx - g[0]) / g[2])), min(1, max(0, (cy - g[1]) / g[3]))]
        if self.pv._last_frame is not None:
            self.pv._render()

    def _motion(self, e):
        if not self._drag or not self.pv._geom:
            return
        g = self.pv._geom
        if self._drag[0] == "size":
            self._resize_to(e)
            return
        x0, y0, c0 = self._drag
        self.center = [min(1, max(0, c0[0] + (e.x - x0) / g[2])), min(1, max(0, c0[1] + (e.y - y0) / g[3]))]
        self.place_btn.set("")
        self.pv.refresh()
        if self.pv._last_frame is not None:
            self.pv._render()

    # ---- when
    def mark_in(self):
        self._set_start()

    def mark_out(self):
        self._set_end()

    def _set_start(self):
        if not self.info:
            return
        self.t_start = self.pv.pos
        if self.t_end is None or self.t_end <= self.t_start:
            self.t_end = self.info.duration
        self._show_range()

    def _set_end(self):
        if not self.info:
            return
        self.t_end = self.pv.pos
        if self.t_start is None or self.t_start >= self.t_end:
            self.t_start = 0.0
        self._show_range()

    def _whole(self):
        self.t_start = self.t_end = None
        self.range_label.configure(text=T("whole"))
        self.pv.timeline.ranges = []
        self.pv.timeline.redraw()
        self.pv.refresh()

    def _show_range(self):
        arrow = "→"
        self.range_label.configure(text=f"{fmt_time(self.t_start)}  {arrow}  {fmt_time(self.t_end)}")
        self.pv.timeline.ranges = [(self.t_start, self.t_end, ACCENT)]
        self.pv.timeline.redraw()
        self.pv.refresh()

    def after_open(self):
        self._cache = {}
        self.boxf = None
        self._whole()
        self._changed()

    def has_edit(self):
        return bool(self.state[0].strip())

    def plan(self):
        self.require_video()
        img = self._image(1.0)
        if img is None:
            raise ValueError(T("need_text"))
        self.app._step += 1
        png = os.path.join(self.app._tmpdir, f"text{self.app._step}.png")
        img.save(png)
        x, y = self._spot(img, 1.0)
        i, a, b = self.info, self.t_start, self.t_end
        return ("job", lambda dst, o, p, c: engine.overlay_image(i.path, dst, png, x, y, i.duration, a, b,
                                                                 i.has_audio, o, p, c))


class DragList(ctk.CTkFrame):
    """A list of rows you reorder by holding a row and dragging it. The other rows slide
    out of the way. build_row(row, key) fills a row and returns the widgets that drag it."""
    ROW_H, GAP, PAD = 52, 4, 0

    def __init__(self, master, build_row, on_reorder, **kw):
        self.TILE, self.HOVER, self.LIFTED = RAISED, HOVER, HOVER
        self._init(master, build_row, on_reorder, **kw)

    def _init(self, master, build_row, on_reorder, **kw):
        super().__init__(master, fg_color="transparent", **kw)
        self.build_row, self.on_reorder = build_row, on_reorder
        self.box = tk.Frame(self, bg=PANEL, height=self.PAD)
        self.box.pack(fill="x")
        self.box.pack_propagate(False)
        self.order, self.rows, self._y, self._target = [], {}, {}, {}
        self._drag, self._animating = None, False

    def _slot(self, i):
        return self.PAD + i * (self.ROW_H + self.GAP)

    def set_rows(self, keys):
        for w in self.box.winfo_children():
            w.destroy()
        self.order, self.rows = list(keys), {}
        self.box.configure(height=self._slot(len(keys)) + self.PAD - self.GAP if keys else self.PAD)
        for i, key in enumerate(keys):
            r = ctk.CTkFrame(self.box, fg_color=self.TILE, corner_radius=10, height=self.ROW_H,
                             cursor="hand2")
            r.pack_propagate(False)
            handles = [r] + list(self.build_row(r, key))
            for w in handles:
                for sub in [w] + list(w.winfo_children()):
                    sub.bind("<ButtonPress-1>", lambda e, k=key: self._press(e, k), add="+")
                    sub.bind("<B1-Motion>", self._motion, add="+")
                    sub.bind("<ButtonRelease-1>", self._release, add="+")
                    sub.bind("<Enter>", lambda e, k=key: self._hover(k, True), add="+")
                    sub.bind("<Leave>", lambda e, k=key: self._hover(k, False), add="+")
            self.rows[key] = r
            self._y[key] = self._target[key] = float(self._slot(i))
            r.place(x=0, y=self._y[key], relwidth=1.0)

    def _inside(self, key):
        r = self.rows.get(key)
        if r is None:
            return False
        x, y = r.winfo_pointerxy()
        return (r.winfo_rootx() <= x < r.winfo_rootx() + r.winfo_width() and
                r.winfo_rooty() <= y < r.winfo_rooty() + r.winfo_height())

    def _hover(self, key, inside):
        if self._drag is not None or key not in self.rows:
            return
        if not inside and self._inside(key):
            return
        self.rows[key].configure(fg_color=self.HOVER if inside else self.TILE)

    def _press(self, e, key):
        r = self.rows[key]
        self._drag = {"key": key, "start": e.y_root, "offset": e.y_root - r.winfo_rooty(), "active": False}

    def _motion(self, e):
        d = self._drag
        if d is None:
            return
        if not d["active"]:
            if abs(e.y_root - d["start"]) < 5:
                return
            d["active"] = True
            self.rows[d["key"]].configure(fg_color=self.LIFTED)
            self.rows[d["key"]].lift()
        n, key = len(self.order), d["key"]
        y = e.y_root - self.box.winfo_rooty() - d["offset"]
        y = max(self._slot(0) - 4, min(self._slot(n - 1) + 4, y))
        self._y[key] = self._target[key] = y
        self.rows[key].place_configure(y=y)
        idx = max(0, min(n - 1, int(round((y - self.PAD) / (self.ROW_H + self.GAP)))))
        if idx != self.order.index(key):
            self.order.insert(idx, self.order.pop(self.order.index(key)))
            for i, k in enumerate(self.order):
                if k != key:
                    self._target[k] = float(self._slot(i))
            self._animate()

    def _release(self, e):
        d, self._drag = self._drag, None
        if d is None or not d["active"]:
            return
        for r in self.rows.values():
            r.configure(fg_color=self.TILE)
        key = d["key"]
        self._target[key] = float(self._slot(self.order.index(key)))
        self._animate()
        self.after(220, lambda: self.on_reorder(list(self.order)))

    def _animate(self):
        if not self._animating:
            self._animating = True
            self._step()

    def _step(self):
        moving = False
        dragging = self._drag["key"] if self._drag and self._drag.get("active") else None
        for k, r in list(self.rows.items()):
            if k == dragging:
                continue
            cur, tgt = self._y[k], self._target[k]
            if abs(tgt - cur) > 0.5:
                cur += (tgt - cur) * 0.3
                moving = True
            else:
                cur = tgt
            self._y[k] = cur
            try:
                r.place_configure(y=int(cur))
            except tk.TclError:
                self._animating = False
                return
        if moving:
            self.after(12, self._step)
        else:
            self._animating = False


class MergePage(Page):
    key, nav_key, title_key, sub_key, action_key = "merge", "merge_nav", "merge_title", "merge_sub", "merge_action"

    def __init__(self, master, app):
        super().__init__(master, app)
        self.clips = []
        self.history = []
        self._uid = 0
        self._thumbs = {}               # path -> CTkImage
        self._thumb_q = queue.Queue()
        top = row(self.body, pady=(0, 12))
        ghost_button(top, T("add_clips"), self.add, width=100, height=28, icon_name="add").pack(side=side("left"))
        self.total = ctk.CTkLabel(top, text="", font=font(12, kind="mono"), text_color=MUTED)
        self.total.pack(side=side("left"), padx=12)
        self.pv = PlayerView(self.body, timeline_master=self.timeline_holder)
        self._attach_timeline()
        self.pv.on_empty_click = self.add
        self.pv.on_snapshot = lambda: self.app.save_frame(self)
        self.pv.pack(fill="both", expand=True)
        p = self.insp
        r = row(p, pady=(0, 0))
        ghost_button(r, T("add_clips"), self.add, height=36, icon_name="add").pack(
            side=side("left"), fill="x", expand=True)
        ctk.CTkButton(r, text=T("clear"), width=72, height=36, font=font(13), corner_radius=8,
                      fg_color="transparent", hover_color=RAISED, text_color=SECOND,
                      command=self.clear).pack(side=side("left"), padx=(8, 0) if not i18n.mirrored() else (0, 8))
        self.scroll = SmoothScrollFrame(p, fg_color="transparent", height=200,
                                        scrollbar_button_color=RAISED,
                                        scrollbar_button_hover_color=HOVER)
        self.scroll.pack(fill="both", expand=True, pady=(12, 0))
        self.empty = label(self.scroll, T("no_clips"), color=MUTED)
        self.empty.configure(wraplength=250, justify="center")
        self.list = DragList(self.scroll, self._build_row, self._reordered)
        self.list.pack(fill="x")
        self.note = label(p, "", size=12, color=MUTED)
        self.note.configure(wraplength=256, justify="right" if i18n.rtl() else "left")
        self.note.pack(fill="x", pady=(8, 0))
        self.refresh()
        self.after(150, self._poll_thumbs)

    # ---- list rows
    def _build_row(self, r, uid):
        i = next(n for n, c in enumerate(self.clips) if c.uid == uid)
        c = self.clips[i]
        g = ctk.CTkLabel(r, text="", image=icon_img("grip", "muted", 16), width=20, cursor="fleur")
        g.pack(side=side("left"), padx=(4, 2))
        th = ctk.CTkLabel(r, text="", width=64, height=36, fg_color=PLAYER_BG, corner_radius=4,
                          image=self._thumbs.get(c.path))
        th.pack(side=side("left"), padx=4)
        if c.path not in self._thumbs:
            self._load_thumb(c)
        icon_button(r, "close", lambda u=uid: self.remove_uid(u), size=26, icon_size=14).pack(
            side=side("right"), padx=(0, 4))
        txt = ctk.CTkFrame(r, fg_color="transparent")
        txt.pack(side=side("left"), fill="x", expand=True, padx=6)
        name = ctk.CTkLabel(txt, text=f"{i + 1}. " + getattr(c, "display", c.name), font=font(12, "bold"),
                            text_color=TEXT, anchor=anchor("w"))
        name.pack(fill="x")
        info = ctk.CTkLabel(txt, text=f"{c.width}×{c.height} · {fmt_time(c.duration)}",
                            font=font(11, kind="mono"), text_color=MUTED, anchor=anchor("w"))
        info.pack(fill="x")
        num = info
        return [g, th, num, info, name, txt]

    def _load_thumb(self, c):
        def work():
            try:
                img = engine.grab_frame(c.path, min(1.0, c.duration / 2), max_width=160)
                self._thumb_q.put((c.path, img))
            except Exception:
                pass
        threading.Thread(target=work, daemon=True).start()

    def _poll_thumbs(self):
        changed = False
        try:
            while True:
                path, img = self._thumb_q.get_nowait()
                img = img.copy()
                img.thumbnail((160, 90))
                canvas = Image.new("RGB", (160, 90), PLAYER_BG)
                canvas.paste(img, ((160 - img.width) // 2, (90 - img.height) // 2))
                self._thumbs[path] = ctk.CTkImage(canvas, size=(64, 36))
                changed = True
        except queue.Empty:
            pass
        if changed:
            self._rebuild_rows()
        try:
            self.after(150, self._poll_thumbs)
        except tk.TclError:
            pass

    def _reordered(self, order):
        pos = {uid: n for n, uid in enumerate(order)}
        new = sorted(self.clips, key=lambda c: pos[c.uid])
        if [c.uid for c in new] != [c.uid for c in self.clips]:
            self.history.append(list(self.clips))
            self.clips = new
            self.refresh()

    # ---- editing
    def add(self):
        self.add_paths(filedialog.askopenfilenames(title=T("choose_clips"), filetypes=video_types()))

    def open_file(self):
        self.add()

    def drop(self, paths):
        self.add_paths(paths)

    def load_path(self, path, display_name=None, base_name=None):
        self.add_paths([path], display_name)
        if base_name and len(self.clips) == 1:
            self.base_name = base_name

    def add_paths(self, paths, display_name=None):
        bad, before = [], list(self.clips)
        for p in paths:
            try:
                info = copy.copy(engine.probe(p))      # its own copy: the probe result is cached
                info.display = display_name or info.name
                self._uid += 1
                info.uid = self._uid
                self.clips.append(info)
            except Exception:
                bad.append(os.path.basename(p))
        if bad:
            messagebox.showwarning(APP_NAME, T("couldnt_read") + "\n" + "\n".join(bad))
        if len(self.clips) != len(before):
            self.history.append(before)
        if self.clips and self.base_name == "video":
            self.base_name = os.path.splitext(self.clips[0].name)[0]
        self.refresh()

    def clear(self):
        if self.clips:
            self.history.append(list(self.clips))
        self.clips = []
        self.base_name = "video"
        self.refresh()

    def remove_uid(self, uid):
        self.history.append(list(self.clips))
        self.clips = [c for c in self.clips if c.uid != uid]
        self.refresh()

    def undo(self):
        if not self.history:
            return False
        self.clips = self.history.pop()
        self.refresh()
        return True

    def _rebuild_rows(self):
        self.list.set_rows([c.uid for c in self.clips])
        self.app.register_drop(self.list)

    def refresh(self):
        if self.clips:
            self.empty.pack_forget()
        else:
            self.empty.pack(pady=40, fill="x", before=self.list)
        self._rebuild_rows()
        total = sum(c.duration for c in self.clips)
        self.total.configure(text=T("clips_count", n=len(self.clips), t=fmt_time(total))
                             if self.clips else "")
        if len(self.clips) >= 2 and not engine.same_format(self.clips):
            f = self.clips[0]
            self.note.configure(text=T("merge_mixed", w=f.width, h=f.height))
        elif len(self.clips) >= 2:
            self.note.configure(text=T("merge_same"))
        else:
            self.note.configure(text="")
        self.pv.set_items([Item.from_info(c) for c in self.clips], keep_pos=True)
        acc, bounds = 0.0, []
        for c in self.clips[:-1]:
            acc += c.duration
            bounds.append(acc)
        self.pv.timeline.bounds = bounds
        key = tuple(c.uid for c in self.clips)
        if key != getattr(self, "_strip_key", None):
            self._strip_key = key
            self.load_strip(list(self.clips))

    def snapshot(self):
        return [c.path for c in self.clips] or None

    def restore(self, snap):
        self.add_paths([p for p in snap if os.path.exists(p)])

    def has_video(self):
        return bool(self.clips)

    def has_edit(self):
        return len(self.clips) >= 2

    def source(self):
        if not self.clips:
            return None
        c = self.clips[0]
        return c.path, getattr(c, "display", None), self.base_name

    def out_shape(self):
        if len(self.clips) < 2:
            return None
        return sum(c.duration for c in self.clips), self.clips[0].width, self.clips[0].height

    def estimate(self, opts):
        if len(self.clips) < 2:
            return None
        total = sum(c.duration for c in self.clips)
        if opts.lossless_ok and engine.same_format(self.clips) and all(c.bitrate for c in self.clips):
            return sum(c.bitrate * 1000 / 8 * c.duration for c in self.clips)
        f = self.clips[0]
        return engine.estimate_size(total, f.width, f.height,
                                    max(c.bitrate for c in self.clips), opts, False, True)

    def plan(self):
        if len(self.clips) < 2:
            raise ValueError(T("need_two"))
        clips = list(self.clips)
        return ("job", lambda dst, o, p, c: engine.merge(clips, dst, o, p, c))


PAGE_CLASSES = {"merge": MergePage, "trim": TrimPage, "crop": CropPage, "text": TextPage,
                "speed": SpeedPage, "audio": AudioPage, "blur": BlurPage}
RESOLUTIONS = [0, 2160, 1440, 1080, 720, 480]


def output_controls(parent, app, on_change=None, padx=0):
    """Format, resolution, quality and encoder pickers (the Output panel and Settings)."""
    s = app.settings

    def put(key, v):
        s[key] = v
        app.settings_changed(nav=False)
        app._update_output()
        app.refresh_action()
        if on_change:
            on_change()

    def head(text, first=False):
        label(parent, text, weight="bold", color=TEXT).pack(fill="x", padx=padx, pady=((0 if first else 14), 8))

    head(T("format"), first=True)
    Chips(parent, [(T("fmt_mp4"), "mp4", True), (T("fmt_gif"), "gif", False)], s.get("format", "mp4"),
          lambda v: put("format", v), cols=2).pack(fill="x", padx=padx)
    head(T("resolution"))
    Chips(parent, [(T("res_original"), 0, True), ("4K", 2160, False), ("1440p", 1440, False),
                   ("1080p", 1080, False), ("720p", 720, False), ("480p", 480, False)],
          s["resolution"], lambda v: put("resolution", v), cols=3).pack(fill="x", padx=padx)
    hint_label(parent, T("res_hint"), wrap=250).pack(fill="x", padx=padx)
    head(T("quality"))
    RadioList(parent, [(T("q_high"), "high", None, True), (T("q_balanced"), "balanced", None, False),
                       (T("q_small"), "small", None, False), (T("q_discord"), "discord", None, False)],
              s["quality"], lambda v: put("quality", v), row_h=34).pack(fill="x", padx=padx)
    head(T("encoder"))
    gpus = app._gpus
    if gpus is None:
        auto, note = T("enc_checking"), None
    elif gpus:
        auto, note = T("enc_gpu", name=engine.GPU_NAMES[gpus[0]]), T("enc_gpu_note")
    else:
        auto, note = T("enc_auto_cpu"), None
    RadioList(parent, [(auto, "auto", note, True), (T("enc_cpu"), "cpu", T("enc_cpu_note"), False)],
              s.get("encoder", "auto"), lambda v: put("encoder", v)).pack(fill="x", padx=padx)
QUALITIES = ["high", "balanced", "small", "discord"]


class SettingsPage(Page):
    key, title_key, sub_key = "settings", "settings", "settings_sub"
    has_action = False
    has_inspector = False
    has_timeline = False

    def __init__(self, master, app):
        super().__init__(master, app)
        ctk.CTkLabel(self, text=T("settings"), font=font(22, "bold", kind="display"), text_color=TEXT,
                     anchor=anchor("w")).pack(fill="x", padx=12, pady=(8, 0))
        ctk.CTkLabel(self, text=T("settings_sub"), font=font(13), text_color=SECOND,
                     anchor=anchor("w")).pack(fill="x", padx=12, pady=(4, 16))
        self.scroll = SmoothScrollFrame(self.body, fg_color="transparent")
        self.scroll.pack(fill="both", expand=True)
        self.build()

    def section(self, title, hint=None, first=False):
        label(self.scroll, title, size=14, weight="bold", color=TEXT).pack(
            fill="x", pady=((0 if first else 28), 4))
        if hint:
            label(self.scroll, hint, size=13).pack(fill="x", pady=(0, 4))
        card = ctk.CTkFrame(self.scroll, fg_color=CARD, corner_radius=12, border_width=1,
                            border_color=BORDER)
        card.pack(fill="x", pady=(8, 0))
        return card

    def field(self, card, title, pady=(12, 0)):
        r = ctk.CTkFrame(card, fg_color="transparent")
        r.pack(fill="x", padx=16, pady=pady)
        label(r, title, width=150, color=SECOND).pack(side=side("left"))
        return r

    def build(self):
        for w in self.scroll.winfo_children():
            w.destroy()
        s = self.app.settings

        card = self.section(T("features_hdr"), T("features_hint"), first=True)
        self._build_feature_rows(card)

        card = self.section(T("export_hdr"), T("export_hint"))
        inner = ctk.CTkFrame(card, fg_color="transparent", width=460)
        inner.pack(anchor=anchor("w"), padx=16, pady=16)
        output_controls(inner, self.app)

        card = self.section(T("sharing_hdr"), T("browser_hint"))
        found = streamable.installed_browsers()
        win_key, win_name = streamable.default_browser_info()
        # first: the browser Windows uses; then every browser Qass can share with
        first = T("browser_win", name=win_name) if win_name else T("browser_win_unknown")
        self.browser_map = {first: "auto"}
        for k in found:
            self.browser_map[streamable.BROWSERS[k][0]] = k
        r = self.field(card, T("browser"), pady=(16, 0))
        m = option_menu(r, list(self.browser_map), 300, self._browser)
        cur = next((n for n, k in self.browser_map.items() if k == s["browser"]), first)
        m.set(cur)
        m.pack(side=side("left"))
        if win_name and not win_key:          # e.g. Firefox: say plainly what happens instead
            used, _ = streamable.find_browser("auto")
            note = T("browser_unsupported", name=win_name,
                     other=streamable.BROWSERS[used][0] if used else T("browser_none"))
            hint_label(card, note, wrap=520).pack(fill="x", padx=16, pady=(8, 0))
        elif not found:
            hint_label(card, T("browser_missing"), wrap=520).pack(fill="x", padx=16, pady=(8, 0))
        r = ctk.CTkFrame(card, fg_color="transparent")
        r.pack(fill="x", padx=16, pady=(16, 16))
        self.auto = switch(r, T("auto_share"), command=self._auto)
        if s["auto_share"]:
            self.auto.select()
        self.auto.pack(side=side("left"))

        card = self.section(T("keys_hdr"))
        ctk.CTkFrame(card, fg_color="transparent", height=8).pack()
        for keys, desc in (("Space", "k_play"), ("←|→", "k_seek"), (",|.", "k_frame"),
                           ("Home|End", "k_ends"), ("I|O", "k_marks"), ("Ctrl|Z", "k_undo"),
                           ("Ctrl|O", "k_open"), ("Ctrl|E", "k_export")):
            r = ctk.CTkFrame(card, fg_color="transparent", height=32)
            r.pack(fill="x", padx=16)
            caps = ctk.CTkFrame(r, fg_color="transparent", width=150, height=32)
            caps.pack(side=side("left"))
            caps.pack_propagate(False)
            for k in keys.split("|"):
                keycap(caps, k).pack(side=side("left"), padx=(0, 4) if not i18n.mirrored() else (4, 0), pady=6)
            label(r, T(desc), color=TEXT).pack(side=side("left"))
        ctk.CTkFrame(card, fg_color="transparent", height=8).pack()

        card = self.section(T("look_hdr"))
        r = self.field(card, T("theme"), pady=(16, 0))
        self.theme_names = {T("theme_dark"): "dark", T("theme_light"): "light"}
        th = segmented(r, list(self.theme_names), self._theme)
        th.set(T("theme_light") if THEME == "light" else T("theme_dark"))
        th.pack(side=side("left"))
        r = self.field(card, T("language_hdr"), pady=(12, 16))
        lang = segmented(r, ["English", "العربية"], self._lang)
        lang.set("العربية" if s["lang"] == "ar" else "English")
        lang.pack(side=side("left"))

        # ---- layout: where the panels sit, and switching tools
        card = self.section(T("layout_hdr"), T("layout_hint"))
        r = self.field(card, T("panel_side"), pady=(16, 0))
        names = {T("top"): "top", T("bottom"): "bottom", T("left"): "left", T("right"): "right"}
        seg = segmented(r, list(names), lambda v, n=names: self.app.set_dock("side", n[v]))
        seg.set(next((k for k, v in names.items() if v == s.get("side_dock", "right")), T("right")))
        seg.pack(side="left")
        r = self.field(card, T("timeline_side"))
        names2 = {T("top"): "top", T("bottom"): "bottom", T("left"): "left", T("right"): "right"}
        seg = segmented(r, list(names2), lambda v, n=names2: self.app.set_dock("timeline", n[v]))
        seg.set(next((k for k, v in names2.items() if v == s.get("timeline_dock", "bottom")), T("bottom")))
        seg.pack(side="left")
        r = self.field(card, T("outer_panel"))
        outer = {T("panel_side"): "side", T("timeline_side"): "timeline"}
        seg = segmented(r, list(outer), lambda v, n=outer: self._outer(n[v]))
        seg.set(T("timeline_side") if s.get("outer") == "timeline" else T("panel_side"))
        seg.pack(side="left")
        label(r, T("outer_hint"), size=12, color=MUTED).pack(side="left", padx=12)
        r = self.field(card, T("switching"))
        modes = {T("sw_ask"): "ask", T("switch_bring"): "bring", T("switch_sep"): "separate"}
        seg = segmented(r, list(modes), lambda v, n=modes: self._switch_mode(n[v]))
        seg.set(next(k for k, v in modes.items() if v == s.get("switch_mode", "ask")))
        seg.pack(side="left")
        r = ctk.CTkFrame(card, fg_color="transparent")
        r.pack(fill="x", padx=16, pady=(14, 16))
        ghost_button(r, T("reset_layout"), self.app.reset_layout, width=160, icon_name="reset").pack(side="left")

        # ---- about + updates
        card = self.section(T("about_hdr"))
        r = ctk.CTkFrame(card, fg_color="transparent")
        r.pack(fill="x", padx=16, pady=(16, 0))
        mark = os.path.join(RES_DIR, "mark.png")
        if os.path.exists(mark):
            img = Image.open(mark).convert("RGBA")
            self._about_img = ctk.CTkImage(img, img, size=(44, 44))
            ctk.CTkLabel(r, text="", image=self._about_img).pack(side=side("left"))
        txt = ctk.CTkFrame(r, fg_color="transparent")
        txt.pack(side=side("left"), padx=12)
        ctk.CTkLabel(txt, text=APP_NAME, font=font(17, "bold"), text_color=TEXT,
                     anchor=anchor("w")).pack(fill="x")
        meta = ctk.CTkLabel(txt, text=f"{T('version', v=__version__)}  ·  {T('made_by')}",
                            font=font(12), text_color=MUTED, anchor=anchor("w"))
        meta.pack(fill="x")
        r = ctk.CTkFrame(card, fg_color="transparent")
        r.pack(fill="x", padx=16, pady=(16, 0))
        if updater.is_store_build():
            ghost_button(r, T("store_open"), self.app.open_store, width=180,
                         icon_name="store").pack(side=side("left"))
        else:
            self.upd_btn = ghost_button(r, T("check_updates"), self.app.check_updates_now, width=170,
                                        icon_name="update")
            self.upd_btn.pack(side=side("left"))
        ghost_button(r, "GitHub", lambda: webbrowser.open(f"https://github.com/{REPO}"),
                     width=96).pack(side=side("left"), padx=8)
        ghost_button(r, T("licenses"), lambda: webbrowser.open(
            f"https://github.com/{REPO}/blob/main/THIRD_PARTY_NOTICES.md"), width=104).pack(
            side=side("left"))
        r = ctk.CTkFrame(card, fg_color="transparent")
        r.pack(fill="x", padx=16, pady=(16, 16))
        if updater.is_store_build():
            label(r, T("store_updates"), size=12, color=MUTED).pack(side=side("left"))
        else:
            self.auto_upd = switch(r, T("auto_updates"), command=self._auto_upd)
            if s.get("check_updates", True):
                self.auto_upd.select()
            self.auto_upd.pack(side=side("left"))
        ctk.CTkFrame(self.scroll, fg_color="transparent", height=24).pack()
        self.app.register_drop(self.scroll)

    def _toggle(self, key):
        s = self.app.settings
        if key in s["disabled"]:
            s["disabled"].remove(key)
        else:
            if len(s["disabled"]) >= len(ALL_FEATURES) - 1:
                self.app.set_status(T("need_one_feature"), BAD)
                self.build()
                return
            s["disabled"].append(key)
        self.app.settings_changed()

    # ---- drag to reorder (hold a row and move it; the others slide out of the way)
    ROW_H, GAP, PAD = 48, 4, 8

    def _slot_y(self, i):
        return self.PAD + i * (self.ROW_H + self.GAP)

    def _build_feature_rows(self, card):
        self.TILE, self.HOVER, self.LIFTED = RAISED, HOVER, HOVER   # this theme's colours
        s = self.app.settings
        n = len(s["order"])
        box = tk.Frame(card, bg=CARD, height=self._slot_y(n) + self.PAD - self.GAP)
        box.pack(fill="x", padx=8, pady=0)
        box.pack_propagate(False)
        self.row_box = box
        self.feature_rows, self._y, self._target = {}, {}, {}
        self._drag = None
        for i, key in enumerate(s["order"]):
            r = ctk.CTkFrame(box, fg_color=self.TILE, corner_radius=8, height=self.ROW_H,
                             border_width=0, cursor="hand2")
            r.pack_propagate(False)          # keep the full row height
            g = ctk.CTkLabel(r, text="", image=icon_img("grip", "muted", 16), width=24, cursor="fleur")
            g.pack(side=side("left"), padx=(8, 4))
            ic = ctk.CTkLabel(r, text="", image=icon_img(key, "second", 18), width=24)
            ic.pack(side=side("left"), padx=(4, 6))
            name = ctk.CTkLabel(r, text=T(PAGE_CLASSES[key].nav_key), font=font(14), text_color=TEXT,
                                anchor=anchor("w"), cursor="hand2")
            name.pack(side=side("left"), fill="x", expand=True, padx=4)
            sw = switch(r, "", command=lambda k=key: self._toggle(k), width=44)
            if key not in s["disabled"]:
                sw.select()
            sw.pack(side=side("right"), padx=(0, 12))
            for w in (r, g, ic, name, *g.winfo_children(), *name.winfo_children(), *r.winfo_children()):
                if w is sw or w in sw.winfo_children():
                    continue
                w.bind("<ButtonPress-1>", lambda e, k=key: self._press(e, k), add="+")
                w.bind("<B1-Motion>", self._motion, add="+")
                w.bind("<ButtonRelease-1>", self._release, add="+")
                w.bind("<Enter>", lambda e, k=key: self._hover(k, True), add="+")
                w.bind("<Leave>", lambda e, k=key: self._hover(k, False), add="+")
            self.feature_rows[key] = r
            self._y[key] = self._target[key] = float(self._slot_y(i))
            r.place(x=0, y=self._y[key], relwidth=1.0)
        self._animating = False

    def _hover(self, key, inside):
        if self._drag is not None:
            return
        r = self.feature_rows.get(key)
        if r is None:
            return
        if not inside:   # <Leave> also fires when moving onto a child: check the pointer
            x, y = r.winfo_pointerxy()
            if r.winfo_rootx() <= x < r.winfo_rootx() + r.winfo_width() and \
               r.winfo_rooty() <= y < r.winfo_rooty() + r.winfo_height():
                return
        r.configure(fg_color=self.HOVER if inside else self.TILE)

    def _pointer_in(self, key):
        r = self.feature_rows.get(key)
        if r is None:
            return False
        x, y = r.winfo_pointerxy()
        return (r.winfo_rootx() <= x < r.winfo_rootx() + r.winfo_width() and
                r.winfo_rooty() <= y < r.winfo_rooty() + r.winfo_height())

    def _press(self, e, key):
        r = self.feature_rows[key]
        self._drag = {"key": key, "start": e.y_root, "offset": e.y_root - r.winfo_rooty(),
                      "active": False}

    def _motion(self, e):
        d = self._drag
        if d is None:
            return
        if not d["active"]:
            if abs(e.y_root - d["start"]) < 5:   # a small threshold so clicks don't drag
                return
            d["active"] = True
            r = self.feature_rows[d["key"]]
            r.configure(fg_color=self.LIFTED)
            r.lift()
        order = self.app.settings["order"]
        n = len(order)
        key = d["key"]
        top = self.row_box.winfo_rooty()
        y = e.y_root - top - d["offset"]
        y = max(self._slot_y(0) - 4, min(self._slot_y(n - 1) + 4, y))
        self._y[key] = self._target[key] = y
        self.feature_rows[key].place_configure(y=y)
        # which slot does the row's centre sit in?
        idx = int(round((y - self.PAD) / (self.ROW_H + self.GAP)))
        idx = max(0, min(n - 1, idx))
        if idx != order.index(key):
            order.insert(idx, order.pop(order.index(key)))
            for i, k in enumerate(order):
                if k != key:
                    self._target[k] = float(self._slot_y(i))
            self._animate()

    def _release(self, e):
        d, self._drag = self._drag, None
        if d is None or not d["active"]:
            return
        key = d["key"]
        for k, row_ in self.feature_rows.items():      # clear highlights, keep hover under pointer
            row_.configure(fg_color=self.TILE)
        self.after(250, lambda: self._hover(key, True) if self._pointer_in(key) else None)
        self._target[key] = float(self._slot_y(self.app.settings["order"].index(key)))
        self._animate()
        self.app.settings_changed()

    def _animate(self):
        if self._animating:
            return
        self._animating = True
        self._step_anim()

    def _step_anim(self):
        moving = False
        dragging = self._drag["key"] if self._drag and self._drag.get("active") else None
        for k, r in self.feature_rows.items():
            if k == dragging:
                continue
            cur, tgt = self._y[k], self._target[k]
            if abs(tgt - cur) > 0.5:
                cur += (tgt - cur) * 0.3          # ease toward the new slot
                moving = True
            else:
                cur = tgt
            self._y[k] = cur
            try:
                r.place_configure(y=int(cur))
            except tk.TclError:
                self._animating = False
                return
        if moving:
            self.after(12, self._step_anim)
        else:
            self._animating = False

    def _auto_upd(self):
        self.app.settings["check_updates"] = bool(self.auto_upd.get())
        self.app.settings_changed(nav=False)

    def _browser(self, name):
        self.app.settings["browser"] = self.browser_map[name]
        self.app.settings_changed(nav=False)

    def _auto(self):
        self.app.settings["auto_share"] = bool(self.auto.get())
        self.app.settings_changed(nav=False)

    def _outer(self, which):
        self.app.settings["outer"] = which
        self.app.settings_changed(nav=False)

    def _switch_mode(self, mode):
        self.app.settings["switch_mode"] = mode
        self.app.settings_changed(nav=False)

    def _theme(self, value):
        if self.theme_names[value] != THEME:
            self.app.toggle_theme()

    def _lang(self, value):
        want = "ar" if value == "العربية" else "en"
        if want != self.app.settings["lang"]:
            self.app.toggle_language()

    def plan(self):
        return None


# ---------------------------------------------------------------- main window

class App(_Base):
    def __init__(self):
        super().__init__(fg_color=BG)
        if HAS_DND:
            try:
                self.TkdndVersion = TkinterDnD._require(self)
            except Exception:
                globals()["HAS_DND"] = False
        self.title(APP_NAME)
        self.minsize(960, 680)
        self.settings = load_settings()
        self._restore_window()
        i18n.LANG = self.settings["lang"]
        self._events = queue.Queue()
        self._cancel = None
        self._sharing = False
        self._shareable = False
        self._last_output = None
        self._tmpdir = tempfile.mkdtemp(prefix="qass_")
        self._gpus = None             # filled in by _detect_gpus()
        self._update_info = None      # (tag, url) when a newer version exists
        self._job_encoder = "libx264"
        self._step = 0
        self.chain = []               # names of tools already applied to the current result
        self.current = None
        self.protocol("WM_DELETE_WINDOW", self._close)
        ico = os.path.join(RES_DIR, "qass.ico")
        if sys.platform == "win32" and os.path.exists(ico):
            try:
                self.iconbitmap(default=ico)                 # every window of the app
            except tk.TclError:
                pass
            self.after(250, lambda: self.iconbitmap(ico))   # after CustomTkinter sets its own
        Player.monitor = float(self.settings.get("monitor_volume", 1.0))
        Player.monitor_mute = bool(self.settings.get("monitor_mute", False))
        self._popover = None
        self._save_job = None
        self.bind_all("<ButtonPress-1>", self._click_anywhere, add="+")
        self.build()
        self.after(80, self._poll)
        self.after(400, self._detect_gpus)
        self._bind_keys()
        self.after(3000, self._auto_update_check)

    def _center(self, w, h):
        """Open in the middle of the screen (and never bigger than it)."""
        try:
            scale = self._get_window_scaling()
        except Exception:
            scale = 1.0
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        w = min(w, int(sw / scale * 0.92))
        h = min(h, int(sh / scale * 0.88))
        x = max(0, (sw - int(w * scale)) // 2)
        y = max(0, (sh - int(h * scale)) // 2 - 20)
        self.geometry(f"{w}x{h}+{x}+{y}")

    def _restore_window(self):
        """Reopen where it was last time; centre it the first time (or if that spot is off-screen)."""
        g = self.settings.get("window")
        try:
            import re
            m = re.match(r"(\d+)x(\d+)\+(-?\d+)\+(-?\d+)", g or "")
            if m:
                w, h, x, y = map(int, m.groups())
                vx, vy = self.winfo_vrootx(), self.winfo_vrooty()
                vw = max(self.winfo_vrootwidth(), self.winfo_screenwidth())
                vh = max(self.winfo_vrootheight(), self.winfo_screenheight())
                if vx - 100 <= x <= vx + vw - 150 and vy - 10 <= y <= vy + vh - 100:
                    self.geometry(f"{w}x{h}+{x}+{y}")
                    if self.settings.get("zoomed"):
                        self.after(80, lambda: self.state("zoomed"))
                    return
        except Exception:
            pass
        self._center(1180, 800)

    def _remember_window(self):
        try:
            zoomed = self.state() == "zoomed"
            self.settings["zoomed"] = zoomed
            if not zoomed:
                self.settings["window"] = self.geometry()
            save_settings(self.settings)
        except Exception:
            pass

    def _close(self):
        self._remember_window()
        for p in getattr(self, "pages", {}).values():
            pv = getattr(p, "pv", None)
            if pv:
                pv.player.stop()
        shutil.rmtree(self._tmpdir, ignore_errors=True)
        self.destroy()

    @property
    def enabled(self):
        return [k for k in self.settings["order"] if k not in self.settings["disabled"]]

    # ---- layout
    def teardown(self):
        """Remember what's open in each tool and remove the window's contents."""
        self.close_popover()
        keep = dict(getattr(self, "_keep", {}))
        for k, p in getattr(self, "pages", {}).items():
            keep[k] = p.snapshot()
            if getattr(p, "pv", None):
                p.pv.player.stop()
        self._keep = keep
        for w in self.winfo_children():
            if not isinstance(w, tk.Toplevel):
                w.destroy()
        self.pages = {}

    def build(self):
        want = self.current
        if getattr(self, "pages", None):
            self.teardown()
        self.pages = {}
        self._panel_wide = None
        self.configure(fg_color=BG)

        # ---- top bar: brand · tools as tabs · theme, settings, export
        top = ctk.CTkFrame(self, fg_color=PANEL, corner_radius=0, height=56)
        top.pack(side="top", fill="x")
        top.pack_propagate(False)
        tk.Frame(self, bg=BORDER, height=1).pack(side="top", fill="x")
        brand = ctk.CTkFrame(top, fg_color="transparent", width=220, height=56)
        brand.pack(side=side("left"), padx=(20, 0))
        brand.pack_propagate(False)
        mark = os.path.join(RES_DIR, "mark.png")
        if os.path.exists(mark):
            im = Image.open(mark).convert("RGBA")
            self._mark = ctk.CTkImage(im, im, size=(26, 26))
            ctk.CTkLabel(brand, text="", image=self._mark, width=26).pack(side=side("left"))
        ctk.CTkLabel(brand, text=T("brand"), font=font(15, "bold"), text_color=TEXT).pack(
            side=side("left"), padx=10)
        right = ctk.CTkFrame(top, fg_color="transparent", width=260, height=56)
        right.pack(side=side("right"), padx=(0, 20))
        right.pack_propagate(False)
        self.action = accent_button(right, "", self.run, width=128, height=36)
        self.action.pack(side=side("right"))
        self.settings_btn = icon_button(right, "settings", lambda: self.show("settings"), size=36)
        self.settings_btn.pack(side=side("right"), padx=(0, 8))
        self.theme_btn = icon_button(right, "sun" if THEME == "dark" else "moon", self.toggle_theme, size=36)
        self.theme_btn.pack(side=side("right"))
        self.update_btn = ctk.CTkButton(right, text="", height=28, corner_radius=14, font=font(12, "bold"),
                                        fg_color=RAISED, hover_color=HOVER, text_color=TEXT,
                                        image=icon_img("update", "accent", 16), compound=side("left"),
                                        command=self.start_update)
        self._show_update_banner()
        self.nav_frame = ctk.CTkFrame(top, fg_color="transparent")
        self.nav_frame.pack(side=side("left"), expand=True)

        # ---- the timeline strip (bottom or top) and the tool panel (right or left): both can be
        # resized by dragging their edge and moved by dragging their handle; the app remembers it
        st = self.settings
        self.middle = ctk.CTkFrame(self, fg_color="transparent")
        self.middle.pack(side="top", fill="both", expand=True)
        self.timeline_host = ctk.CTkFrame(self.middle, fg_color=PANEL, corner_radius=0,
                                          height=int(st.get("timeline_h", 150)))
        self.timeline_host.pack_propagate(False)
        self.tl_split = self._splitter(self.middle, "y", "timeline")
        self.right_col = ctk.CTkFrame(self.middle, fg_color=PANEL, corner_radius=0,
                                      width=int(st.get("side_w", 316)), height=int(st.get("side_h", 260)))
        self.right_col.pack_propagate(False)
        self.side_split = self._splitter(self.middle, "x", "side")
        head = ctk.CTkFrame(self.right_col, fg_color="transparent", height=26)
        head.pack(side="top", fill="x", pady=(4, 0))
        head.pack_propagate(False)
        self.dock_grip(head, "side").place(relx=0.5, rely=0.5, anchor="center")
        # the output box always stays visible; the tool's settings scroll
        out = self.out_box = ctk.CTkFrame(self.right_col, fg_color="transparent")
        self._out_spacer = tk.Frame(out, width=300, height=0, bg=PANEL)
        self.inspector_host = SmoothScrollFrame(self.right_col, fg_color="transparent",
                                                scrollbar_button_color=RAISED,
                                                scrollbar_button_hover_color=HOVER)
        # text wraps to the panel whenever its width changes
        self.inspector_host._parent_canvas.bind("<Configure>", lambda e: self._fit_soon(), add="+")
        # with no scrollbar, keep the same margin on both sides
        self.inspector_host.on_bar = lambda need: self.inspector_host._parent_frame.pack_configure(
            padx=(12, 4) if need else (12, 18))
        self._out_line = tk.Frame(out, bg=BORDER, height=1)
        self._out_line.pack(fill="x", pady=(0, 8))
        # one line: what you'll get (click to change it) and about how big it will be
        self.out_btn = ctk.CTkFrame(out, fg_color="transparent", corner_radius=8, cursor="hand2", height=32)
        self.out_btn.pack(fill="x")
        self.out_btn.pack_propagate(False)
        self.out_label = ctk.CTkLabel(self.out_btn, text="", font=font(13, "bold"), text_color=TEXT)
        self.out_label.pack(side="left", padx=(8, 2))
        ch = ctk.CTkLabel(self.out_btn, text="", image=icon_img("chevron", "second", 14), width=16)
        ch.pack(side="left")
        self.est_label = ctk.CTkLabel(self.out_btn, text="–", font=font(12, kind="mono"), text_color=SECOND)
        self.est_label.pack(side="right", padx=8)
        for w in (self.out_btn, ch, self.out_label, self.est_label):
            w.bind("<Button-1>", lambda e: self.toggle_popover())
            w.bind("<Enter>", lambda e: self.out_btn.configure(fg_color=RAISED))
            w.bind("<Leave>", lambda e: self.out_btn.configure(fg_color="transparent"))
        self._slot_cont = tk.Frame(out, bg=PANEL)
        self._slot_cont.pack(fill="x")
        # Continue in: amber-tinted so it reads as the next step, but quieter than Export
        self.continue_btn = ctk.CTkButton(self._slot_cont, text=T("continue_btn"), command=self.continue_to,
                                          height=36, font=font(13, "bold"), fg_color=SEL, hover_color=SEL_HOVER,
                                          border_width=1, border_color=SEL_BORDER, text_color=TEXT,
                                          corner_radius=8, compound="right",
                                          image=icon_img("next", "ink", 16))
        self._slot_prog = tk.Frame(out, bg=PANEL)
        self._slot_prog.pack(fill="x")
        self.progress = ctk.CTkProgressBar(self._slot_prog, height=4, progress_color=ACCENT,
                                           fg_color=RAISED, corner_radius=2)
        self._slot_status = tk.Frame(out, bg=PANEL)
        self._slot_status.pack(fill="x")
        self.status = ctk.CTkLabel(self._slot_status, text="", font=font(12), text_color=MUTED, anchor="w",
                                   justify="right" if i18n.rtl() else "left", wraplength=260)
        self._slot_res = tk.Frame(out, bg=PANEL)
        self._slot_res.pack(fill="x")
        self.open_btn = ghost_button(self._slot_res, T("show_folder"), self.open_folder, height=30,
                                     icon_name="folder")
        self.share_btn = ghost_button(self._slot_res, T("share_short"), self.share_last, height=30,
                                      icon_name="share")
        self.left = ctk.CTkFrame(self.middle, fg_color="transparent")

        # tools are built the first time they're shown, so starting and switching theme is quick
        self.build_nav()
        self.current = None
        self.show(want if want == "settings" or want in self.enabled else self.enabled[0])
        self.register_drop(self)

    def page(self, key):
        """The tool's page, built on first use (and given back what it had open before)."""
        p = self.pages.get(key)
        if p is None:
            cls = SettingsPage if key == "settings" else PAGE_CLASSES[key]
            p = self.pages[key] = cls(self.left, self)
            snap = getattr(self, "_keep", {}).pop(key, None)
            if snap:
                try:
                    p.restore(snap)
                except Exception:
                    pass
            self.register_drop(p)
            if p.inspector is not None:
                self.register_drop(p.inspector)
            if p.bottom is not None:
                self.register_drop(p.bottom)
        return p

    def toggle_theme(self):
        if self._cancel is not None:
            return
        self.settings["theme"] = "light" if THEME == "dark" else "dark"
        save_settings(self.settings)
        self.teardown()            # remove the old widgets first: then nothing old gets recoloured
        apply_theme(self.settings["theme"])
        _ICONS.clear()
        self.build()

    def _nav_button(self, master, icon_name, text, command, role="second"):
        b = ctk.CTkButton(master, text=text, image=icon_img(icon_name, role, 16), compound=side("left"),
                          height=36, font=font(13, "bold"), corner_radius=8, width=40,
                          fg_color="transparent", hover_color=RAISED, text_color=SECOND,
                          border_spacing=6, command=command)
        b._icon_name = icon_name
        return b

    def build_nav(self):
        for w in self.nav_frame.winfo_children():
            w.destroy()
        self.nav = {}
        for key in self.enabled:
            col = ctk.CTkFrame(self.nav_frame, fg_color="transparent")
            col.pack(side=side("left"), padx=2)
            b = self._nav_button(col, key, T(PAGE_CLASSES[key].nav_key), lambda k=key: self.nav_to(k))
            b.pack()
            bar = tk.Frame(col, height=2, bg=PANEL)
            bar.pack(fill="x", padx=10)
            b._bar = bar
            self.nav[key] = b
        self._highlight()

    def _highlight(self):
        for k, b in self.nav.items():
            on = k == self.current
            b.configure(fg_color=RAISED if on else "transparent", text_color=TEXT if on else SECOND,
                        image=icon_img(b._icon_name, "text" if on else "second", 16))
            b._bar.configure(bg=ACCENT if on else PANEL)
        on = self.current == "settings"
        self.settings_btn.configure(fg_color=RAISED if on else "transparent",
                                    image=icon_img("settings", "text" if on else "second", 18))

    def register_drop(self, root):
        """Accept dropped files anywhere in the window."""
        if not HAS_DND:
            return
        stack = [root]
        while stack:
            w = stack.pop()
            if isinstance(w, (tk.Menu, tk.Toplevel)) and w is not self:
                continue        # registering menus would make them pop up
            stack.extend(w.winfo_children())
            try:
                w.drop_target_register(DND_FILES)
                w.dnd_bind("<<Drop>>", self._on_drop)
            except Exception:
                pass

    def _on_drop(self, event):
        if self._cancel is None and self.current != "settings":
            paths = [p for p in self.tk.splitlist(event.data) if os.path.isfile(p)]
            if paths:
                self.chain = []
                self.pages[self.current].drop(paths)
        return getattr(event, "action", None)

    def show(self, key):
        if self._cancel is not None or key == self.current:
            return  # don't switch pages mid-export
        if self.current in self.pages:
            old = self.pages[self.current]
            old.on_hide()
            old.pack_forget()
            if old.inspector is not None:
                old.inspector.pack_forget()
            if old.bottom is not None:
                old.bottom.pack_forget()
        self.close_popover()
        self.current = key
        page = self.page(key)
        if hasattr(page, "sync_monitor"):
            page.sync_monitor()
        if page.inspector is not None:
            page.inspector.pack(fill="both", expand=True)
            try:
                self.inspector_host._parent_canvas.yview_moveto(0)
            except Exception:
                pass
        if page.bottom is not None:
            page.bottom.pack(fill="both", expand=True, padx=20, pady=(6, 10))
        page.pack(fill="both", expand=True, padx=20, pady=(16, 12))
        self.arrange()
        if page.has_action:
            self.action.pack(side=side("right"), before=self.settings_btn)
        else:
            self.action.pack_forget()
        self._update_output()
        self._show_continue()
        self._highlight()
        self.refresh_action()
        self.set_status("")
        self._hide_result_buttons()

    def _update_output(self):
        s = self.settings
        r = s["resolution"]
        res = T("res_original") if not r else ("4K" if r == 2160 else f"{r}p")
        q = {"high": T("q_high"), "balanced": T("q_balanced"), "small": T("q_small"),
             "discord": "Discord"}[s["quality"]]
        enc = "GPU" if self.encoder != "libx264" else "CPU"
        page = self.pages.get(self.current) if getattr(self, "pages", None) else None
        parts = [res, q, enc]
        if s.get("format") == "gif" and (page is None or page.video_out):
            parts = ["GIF", res]
        sep = "\u200f · \u200f" if i18n.rtl() else " · "     # keeps the order right in Arabic
        try:
            self.out_label.configure(text=sep.join(parts))
        except (tk.TclError, AttributeError):
            pass

    # ---- the Output panel (opens from the output summary)
    def toggle_popover(self):
        if self._popover is not None:
            self.close_popover()
            return
        if self._cancel is not None:
            return
        pop = ctk.CTkFrame(self, fg_color=CARD, corner_radius=12, border_width=1, border_color=BORDER, width=320)
        head = ctk.CTkFrame(pop, fg_color="transparent")
        head.pack(fill="x", padx=16, pady=(14, 6))
        ctk.CTkLabel(head, text=T("output"), font=font(16, "bold"), text_color=TEXT).pack(side=side("left"))
        icon_button(head, "close", self.close_popover, size=28, icon_size=16).pack(side=side("right"))
        body = SmoothScrollFrame(pop, fg_color="transparent", width=290, height=440,
                                 scrollbar_button_color=RAISED, scrollbar_button_hover_color=HOVER)
        body.pack(fill="both", expand=True, padx=(10, 4), pady=(0, 6))
        output_controls(body, self, padx=4)
        primary_button(pop, T("done"), self.close_popover, height=34).pack(fill="x", padx=16, pady=(4, 14))
        self.update_idletasks()
        h = min(600, max(300, self.winfo_height() - 140))
        # next to the panel when it's at a side; above or below the output line otherwise
        bx, by = self.out_btn.winfo_rootx() - self.winfo_rootx(), self.out_btn.winfo_rooty() - self.winfo_rooty()
        dock = self._dock("side")
        if dock == "left":
            x = self.right_col.winfo_rootx() - self.winfo_rootx() + self.right_col.winfo_width() + 10
        elif dock == "right":
            x = self.right_col.winfo_rootx() - self.winfo_rootx() - 330
        else:
            x = bx + self.out_btn.winfo_width() - 320
        x = min(max(8, x), self.winfo_width() - 328)
        y = by + 34 - h if by + 34 - h >= 64 else by + 36
        y = max(64, min(y, self.winfo_height() - h - 8))
        pop.configure(width=320, height=h)
        pop.pack_propagate(False)
        pop.place(x=max(8, x), y=y)
        pop.lift()
        self._popover = pop
        self.bind("<Escape>", lambda e: self.close_popover(), add="+")

    def close_popover(self):
        pop, self._popover = getattr(self, "_popover", None), None
        if pop is not None:
            try:
                pop.destroy()
            except tk.TclError:
                pass
            self._update_output()
            self._update_estimate()

    def _click_anywhere(self, e):
        """Clicking outside the Output panel closes it."""
        pop = self._popover
        if pop is None:
            return
        w = str(e.widget)
        if w.startswith(str(pop)) or w.startswith(str(self.out_btn)):
            return
        try:
            if e.widget.winfo_toplevel() is not self:
                return            # a menu or dialog opened from the panel
        except (tk.TclError, AttributeError):
            return
        self.after(1, self.close_popover)

    def save_settings_later(self):
        """For sliders: write settings once they stop moving."""
        if self._save_job:
            self.after_cancel(self._save_job)
        self._save_job = self.after(600, lambda: save_settings(self.settings))

    def refresh_action(self):
        page = getattr(self, "pages", {}).get(self.current)
        if page is not None and page.has_action and self._cancel is None:
            self.action.configure(text=T("export"))
        self._show_continue()

    def _update_estimate(self):
        """'about 12 MB · 0:09.9' in the output box, refreshed while idle."""
        try:
            page = self.pages.get(self.current)
            est = None
            if page is not None and page.has_action and self._cancel is None:
                if page.gif:
                    shape = page.out_shape()
                    est = engine.gif_size(shape[0], shape[1], shape[2], self.settings["resolution"]) \
                        if shape else None
                else:
                    est = page.estimate(self.opts)
            text = engine.fmt_size(est) if est else "–"
            if text != self.est_label.cget("text"):
                self.est_label.configure(text=text)
        except (tk.TclError, AttributeError):
            pass

    # ---- panels: where they sit, their size, moving and resizing them
    SIZE_KEYS = {("side", "x"): ("side_w", 316, 240, 900), ("side", "y"): ("side_h", 260, 150, 700),
                 ("timeline", "x"): ("timeline_w", 300, 170, 900), ("timeline", "y"): ("timeline_h", 150, 100, 700)}

    def _dock(self, what):
        key, default = ("side_dock", "right") if what == "side" else ("timeline_dock", "bottom")
        v = self.settings.get(key, default)
        return v if v in ("left", "right", "top", "bottom") else default

    def _size(self, what):
        axis = "x" if self._dock(what) in ("left", "right") else "y"
        key, default, lo, hi = self.SIZE_KEYS[(what, axis)]
        return axis, key, int(self.settings.get(key, default)), lo, hi

    def arrange(self):
        """Put the tool panel and the timeline on the sides the user chose (any side, both on
        the same side too), at the sizes they chose."""
        page = self.pages.get(self.current)
        if page is None:
            return
        sd, tl = self._dock("side"), self._dock("timeline")
        for w in (self.timeline_host, self.tl_split, self.right_col, self.side_split, self.left):
            w.pack_forget()
        panels = []
        if page.inspector is not None:
            panels.append(("side", sd, self.right_col, self.side_split))
        if page.bottom is not None:
            panels.append(("timeline", tl, self.timeline_host, self.tl_split))
        if len(panels) == 2:
            if sd == tl:      # same side: the one the user put at the edge goes first
                if self.settings.get("outer", "side") == "timeline":
                    panels.reverse()
            elif tl in ("top", "bottom") and sd in ("left", "right"):
                panels.reverse()    # a timeline along the top or bottom runs the full width
        for what, dock, frame, split in panels:
            axis, key, size, lo, hi = self._size(what)
            self._set_split_axis(split, axis)
            frame.configure(**({"width": size} if axis == "x" else {"height": size}))
            frame.pack(side=dock, fill="y" if axis == "x" else "x")
            split.pack(side=dock, fill="y" if axis == "x" else "x")
        self.left.pack(side="left", fill="both", expand=True)
        wide = sd in ("top", "bottom")
        self._layout_side_panel(wide, page)
        if page.bottom is not None:
            upright = tl in ("left", "right")
            page.layout_head(upright)
            page.bottom.pack_configure(padx=(12 if upright else 20), pady=(10 if upright else 6, 10))
        self.after_idle(self._fit_inspector)

    def _layout_side_panel(self, wide, page):
        """A tall panel: settings, then the output box under them. A wide one (top or bottom):
        settings on the left, the output box on the right."""
        if getattr(self, "_panel_wide", None) != wide:
            self._panel_wide = wide
            self.out_box.pack_forget()
            self.inspector_host.pack_forget()
            self._out_spacer.pack_forget()
            if wide:
                self._out_line.pack_forget()
                self._out_spacer.pack(side="top", before=self.out_btn)
                self.out_box.pack(side="right", fill="y", padx=16, pady=(0, 12))
                self.inspector_host.pack(side="left", fill="both", expand=True, padx=(12, 4), pady=(0, 8))
            else:
                self._out_line.pack(fill="x", pady=(0, 8), before=self.out_btn)
                self.out_box.pack(side="bottom", fill="x", padx=16, pady=(0, 12))
                self.inspector_host.pack(side="top", fill="both", expand=True, padx=(12, 4), pady=(6, 0))
        if page.inspector is not None:
            page.inspector.pack_configure(fill="both", expand=True)
            if not wide:
                page.unflow()
        self.after(30, self._reflow)

    def _reflow(self):
        """Wide panel: settings in columns as tall as the panel. Tall panel: one column."""
        page = self.pages.get(self.current)
        if page is None or page.inspector is None or not getattr(self, "_panel_wide", False):
            return
        c = self.inspector_host._parent_canvas
        page.flow(c.winfo_width() - 8, c.winfo_height() - 8)

    def _fit_soon(self):
        if getattr(self, "_fit_job", None):
            self.after_cancel(self._fit_job)
        self._fit_job = self.after(40, self._fit_inspector)

    def _fit_inspector(self):
        """After the panel changes size: text wraps to it and nothing is cut off."""
        try:
            host = self.inspector_host
            host._parent_canvas.xview_moveto(0)
            self._fit_job = None
            if getattr(self, "_panel_wide", False):
                return                       # columns set their own text width
            w = max(200, min(560, host._parent_canvas.winfo_width() - 24))
            stack = [host]
            while stack:
                wd = stack.pop()
                stack.extend(wd.winfo_children())
                if isinstance(wd, ctk.CTkLabel) and int(wd.cget("wraplength") or 0) > 0:
                    if int(wd.cget("wraplength")) != w:
                        wd.configure(wraplength=w)
        except (tk.TclError, AttributeError):
            pass

    def _splitter(self, master, axis, which):
        """A thin edge you drag to resize the panel next to it, live."""
        sp = tk.Frame(master, bg=BG)
        sp.pack_propagate(False)
        sp._line = tk.Frame(sp, bg=BORDER)
        sp._axis = None
        self._set_split_axis(sp, axis)
        for w in (sp, sp._line):
            w.bind("<B1-Motion>", lambda e, k=which: self._resize_drag(e, k))
            w.bind("<ButtonRelease-1>", lambda e, k=which: self._resize_done(e, k))
            w.bind("<Enter>", lambda e, l=sp._line: l.configure(bg=ACCENT))
            w.bind("<Leave>", lambda e, l=sp._line: l.configure(bg=BORDER))
        return sp

    def _set_split_axis(self, sp, axis):
        if sp._axis == axis:
            return
        sp._axis = axis
        cur = "sb_h_double_arrow" if axis == "x" else "sb_v_double_arrow"
        sp.configure(cursor=cur, width=6 if axis == "x" else 1, height=6 if axis == "y" else 1)
        sp._line.configure(cursor=cur)
        sp._line.place_forget()
        if axis == "x":
            sp._line.place(relx=0.5, rely=0, relheight=1, width=1, anchor="n")
        else:
            sp._line.place(relx=0, rely=0.5, relwidth=1, height=1, anchor="w")

    def _new_size(self, e, which):
        frame = self.right_col if which == "side" else self.timeline_host
        dock = self._dock(which)
        axis, key, cur, lo, hi = self._size(which)
        x0, y0 = frame.winfo_rootx(), frame.winfo_rooty()
        x1, y1 = x0 + frame.winfo_width(), y0 + frame.winfo_height()
        v = {"left": e.x_root - x0, "right": x1 - e.x_root, "top": e.y_root - y0, "bottom": y1 - e.y_root}[dock]
        room = (self.middle.winfo_width() if axis == "x" else self.middle.winfo_height()) - 200
        return frame, axis, key, int(min(max(lo, v), max(lo, min(hi, room))))

    def _resize_drag(self, e, which):
        """Resize while dragging: the panel follows the pointer, and the window repaints
        straight away (the video and timeline re-fit when you stop)."""
        import time as _t
        self._pending_resize = (e.x_root, e.y_root, which)
        now = _t.perf_counter()
        if now - getattr(self, "_last_resize", 0) >= 0.012:
            self._last_resize = now
            self._apply_resize()
        elif not getattr(self, "_resize_job", None):
            self._resize_job = self.after(12, self._apply_resize)

    def _apply_resize(self):
        self._resize_job = None
        p = getattr(self, "_pending_resize", None)
        if not p:
            return
        e = type("E", (), {"x_root": p[0], "y_root": p[1]})
        frame, axis, key, v = self._new_size(e, p[2])
        if v != int(self.settings.get(key, -1)):
            self.settings[key] = v
            frame.configure(**({"width": v} if axis == "x" else {"height": v}))
            self.update_idletasks()          # lay out and paint now: no half-drawn frames

    def _resize_done(self, e, which):
        if getattr(self, "_resize_job", None):
            self.after_cancel(self._resize_job)
            self._resize_job = None
        self._pending_resize = (e.x_root, e.y_root, which)
        self._apply_resize()
        self._pending_resize = None
        save_settings(self.settings)
        self.after(30, self._fit_inspector)

    def dock_grip(self, master, what):
        """The dots you hold to move a panel. Same look on every panel."""
        g = ctk.CTkLabel(master, text="", image=icon_img("grip_h", "second", 20), width=44, height=22,
                         corner_radius=6, cursor="fleur")
        g.bind("<Enter>", lambda e: g.configure(fg_color=RAISED), add="+")
        g.bind("<Leave>", lambda e: g.configure(fg_color="transparent"), add="+")
        self._dock_handle(g, what)
        return g

    def _dock_handle(self, w, what):
        """Drag this handle to move the tool panel (left/right) or the timeline (any edge)."""
        w.bind("<ButtonPress-1>", lambda e: self._dock_start(what), add="+")
        w.bind("<B1-Motion>", lambda e: self._dock_move(e, what), add="+")
        w.bind("<ButtonRelease-1>", lambda e: self._dock_drop(e, what), add="+")

    def _dock_start(self, what):
        self._dock_zone = None
        self._dock_shade = ctk.CTkFrame(self, fg_color=SEL, border_width=2, border_color=ACCENT, corner_radius=10)
        ctk.CTkLabel(self._dock_shade, text=T("drop_here"), font=font(13, "bold"),
                     text_color=ACCENT_INK).place(relx=0.5, rely=0.5, anchor="center")

    def _thickness(self, what):
        axis, key, size, lo, hi = self._size(what)
        return size

    def _dock_zone_at(self, e, what):
        """(side, outer): the edge the pointer is nearest, and when the other panel is already
        on that side, whether to go outside it (pointer over it) or between it and the video."""
        m = self.middle
        x, y = e.x_root - m.winfo_rootx(), e.y_root - m.winfo_rooty()
        W, H = max(1, m.winfo_width()), max(1, m.winfo_height())
        d = {"left": x / W, "right": (W - x) / W, "top": y / H, "bottom": (H - y) / H}
        side_ = min(d, key=d.get)
        other = "timeline" if what == "side" else "side"
        page = self.pages.get(self.current)
        shown = page is not None and (page.bottom if other == "timeline" else page.inspector) is not None
        if not shown or self._dock(other) != side_:
            return side_, None
        dist = {"left": x, "right": W - x, "top": y, "bottom": H - y}[side_]
        return side_, dist < self._thickness(other)

    def _dock_move(self, e, what):
        shade = getattr(self, "_dock_shade", None)
        if shade is None:
            return
        zone = self._dock_zone_at(e, what)
        if zone == self._dock_zone:
            return
        self._dock_zone = zone
        side_, outer = zone
        W, H = self.winfo_width(), self.winfo_height()
        top = self.middle.winfo_rooty() - self.winfo_rooty()
        mh = self.middle.winfo_height()
        other = "timeline" if what == "side" else "side"
        # going inside the other panel on the same side: the outline sits next to it
        off = self._thickness(other) + 6 if outer is False else 0
        if side_ in ("left", "right"):
            w = self._size_for(what, "x")
            shade.configure(width=w, height=max(100, mh - 16))
            shade.place(x=(8 + off) if side_ == "left" else W - w - 8 - off, y=top + 8)
        else:
            h = self._size_for(what, "y")
            shade.configure(width=W - 16, height=h)
            shade.place(x=8, y=(top + 8 + off) if side_ == "top" else top + mh - h - 8 - off)
        shade.lift()

    def _size_for(self, what, axis):
        key, default, lo, hi = self.SIZE_KEYS[(what, axis)]
        return int(self.settings.get(key, default))

    def _dock_drop(self, e, what):
        shade, self._dock_shade = getattr(self, "_dock_shade", None), None
        if shade is not None:
            shade.destroy()
        if self._dock_zone is None:
            return                          # a click without a drag
        side_, outer = self._dock_zone_at(e, what)
        if outer is not None:               # sharing a side: which one sits at the window's edge
            other = "timeline" if what == "side" else "side"
            self.settings["outer"] = what if outer else other
        self.settings["side_dock" if what == "side" else "timeline_dock"] = side_
        save_settings(self.settings)
        self.arrange()

    def set_dock(self, what, where):
        key = "side_dock" if what == "side" else "timeline_dock"
        if self.settings.get(key) != where:
            self.settings[key] = where
            save_settings(self.settings)
            self.arrange()

    def reset_layout(self):
        for k in ("side_dock", "timeline_dock", "side_w", "side_h", "timeline_h", "timeline_w", "outer"):
            self.settings.pop(k, None)
        save_settings(self.settings)
        self.arrange()

    def _show_continue(self):
        btn = getattr(self, "continue_btn", None)
        page = getattr(self, "pages", {}).get(self.current)
        if btn is None or page is None:
            return
        if page.has_action and page.can_continue and self._cancel is None and len(self.enabled) > 1:
            if not btn.winfo_ismapped():
                btn.pack(fill="x", pady=(8, 0))
        else:
            btn.pack_forget()

    def set_status(self, text, color=None):
        self.status.configure(text=text, text_color=color or MUTED)
        if text:
            if not self.status.winfo_ismapped():
                self.status.pack(fill="x", pady=(8, 0))
        else:
            self.status.pack_forget()

    def _hide_result_buttons(self):
        self.open_btn.pack_forget()
        self.share_btn.pack_forget()

    def _show_results(self, share):
        """Show in folder and Share, side by side."""
        self.open_btn.pack(side="left", fill="x", expand=True, pady=(8, 0))
        if share:
            self.share_btn.configure(text=T("share_short"), command=self.share_last)
            self.share_btn.pack(side="left", fill="x", expand=True, padx=(6, 0), pady=(8, 0))

    # ---- settings
    @property
    def opts(self):
        return engine.ExportOptions(self.settings["resolution"], self.settings["quality"],
                                    self.encoder)

    @property
    def encoder(self):
        """The encoder exports use now: the first working GPU encoder, unless set to CPU."""
        if self.settings.get("encoder") == "cpu" or self._gpus is None or not self._gpus:
            return "libx264"
        return self._gpus[0]

    # ---- updates (GitHub version only; the Store updates the Store version)
    def _auto_update_check(self):
        import time as _t
        if updater.is_store_build() or not self.settings.get("check_updates", True):
            return
        if _t.time() - self.settings.get("last_update_check", 0) < 12 * 3600:
            return
        self._check_updates(manual=False)

    def check_updates_now(self):
        if self._update_info:                 # already know about one: offer it
            self.start_update()
            return
        self.set_status(T("upd_checking"))
        self._check_updates(manual=True)

    def _check_updates(self, manual):
        def work():
            try:
                self._events.put(("update", (manual, updater.latest())))
            except Exception:
                self._events.put(("update", (manual, None)))
        threading.Thread(target=work, daemon=True).start()

    def _got_update(self, manual, info):
        import time as _t
        if info is None:
            if manual:
                self.set_status(T("upd_failed"), BAD)
            return
        self.settings["last_update_check"] = _t.time()
        save_settings(self.settings)
        if updater.is_newer(info["tag"]):
            self._update_info = info
            self._show_update_banner()
            if manual:
                self.start_update()
        elif manual:
            self.set_status(T("upd_latest", v=__version__), GOOD)

    def _show_update_banner(self):
        if not self._update_info or not hasattr(self, "update_btn"):
            return
        v = self._update_info["tag"].lstrip("v")
        self.update_btn.configure(text=T("upd_banner", v=v))
        if not self.update_btn.winfo_ismapped():
            self.update_btn.pack(side=side("right"), padx=(0, 8))

    def open_store(self):
        updater.open_store()

    def start_update(self):
        """'Update now': the exe downloads, checks and swaps itself; otherwise open the page."""
        info = self._update_info
        if not info or self._cancel is not None:
            return
        v = info["tag"].lstrip("v")
        if not updater.can_self_update() or not info.get("exe"):
            webbrowser.open(info["page"])
            return
        pick = Choice.ask(self, T("upd_q_title", v=v), T("upd_q_body"),
                          [(T("upd_now"), "now", True), (T("upd_notes"), "notes", False)])
        if pick == "notes":
            webbrowser.open(info["page"])
            return
        if pick != "now":
            return
        self._cancel = threading.Event()
        self.action.configure(state="disabled")
        self.update_btn.configure(state="disabled")
        self.progress.set(0)
        self.progress.pack(fill="x", pady=(12, 0))
        self.set_status(T("upd_downloading", p=0))
        cancel = self._cancel

        def work():
            try:
                path = updater.download(info, lambda f: self._events.put(("upd_progress", f)), cancel)
                self._events.put(("upd_ready", path))
            except InterruptedError:
                self._events.put(("upd_error", None))
            except Exception as ex:
                self._events.put(("upd_error", str(ex)))
        threading.Thread(target=work, daemon=True).start()

    def _update_done(self, kind, val):
        if kind == "upd_progress":
            self.progress.set(val)
            self.set_status(T("upd_downloading", p=int(val * 100)))
            return
        if kind == "upd_ready":
            self.set_status(T("upd_restarting"), GOOD)
            try:
                updater.install_and_restart(val)
            except Exception as ex:
                kind, val = "upd_error", str(ex)
            else:
                self.after(300, self._close)
                return
        self._cancel = None
        self.progress.pack_forget()
        self.action.configure(state="normal")
        self.update_btn.configure(state="normal")
        self.set_status(T("upd_failed_dl") if val else "", BAD)
        if val:
            messagebox.showerror(APP_NAME, val)

    # ---- keyboard shortcuts
    SHORTCUTS = [  # (keys, action) — also listed in Settings
        (("<space>",), "play"),
        (("<Left>",), "back1"), (("<Right>",), "fwd1"),
        (("<Shift-Left>",), "back5"), (("<Shift-Right>",), "fwd5"),
        (("<comma>",), "prev_frame"), (("<period>",), "next_frame"),
        (("<Home>",), "home"), (("<End>",), "end"),
        (("<KeyPress-i>", "<KeyPress-I>"), "mark_in"), (("<KeyPress-o>", "<KeyPress-O>"), "mark_out"),
        (("<Control-z>", "<Control-Z>"), "undo"),
        (("<Control-o>", "<Control-O>"), "open"),
        (("<Control-e>", "<Control-E>", "<Control-s>", "<Control-S>"), "export"),
    ]

    def _bind_keys(self):
        for keys, action in self.SHORTCUTS:
            for k in keys:
                self.bind_all(k, lambda e, a=action: self._shortcut(a))

    def _shortcut(self, action):
        if isinstance(self.focus_get(), (tk.Entry, tk.Text)):
            return None               # typing in a text field
        if any(isinstance(w, tk.Toplevel) and w.winfo_viewable() for w in self.winfo_children()):
            return None               # a dialog is open
        if self._cancel is not None:
            return "break"            # exporting: ignore
        page = self.pages.get(self.current)
        if page is None or self.current == "settings":
            return None
        pv = getattr(page, "pv", None)
        if action == "export":
            self.run()
        elif action == "open":
            page.open_file()
        elif action == "undo":
            if not page.undo():
                self.set_status(T("nothing_to_undo"))
        elif action == "mark_in":
            page.mark_in()
        elif action == "mark_out":
            page.mark_out()
        elif pv is None or not pv.player.items:
            return "break"
        elif action == "play":
            pv.toggle()
        elif action in ("back1", "fwd1", "back5", "fwd5"):
            step = {"back1": -1, "fwd1": 1, "back5": -5, "fwd5": 5}[action]
            pv.seek_to(pv.pos + step)
        elif action in ("prev_frame", "next_frame"):
            pv.step_frame(-1 if action == "prev_frame" else 1)
        elif action == "home":
            pv.seek_to(0)
        elif action == "end":
            pv.seek_to(pv.player.duration)
        return "break"

    def _detect_gpus(self):
        def work():
            gpus = engine.gpu_encoders()
            self._events.put(("gpus", gpus))
        threading.Thread(target=work, daemon=True).start()

    def settings_changed(self, nav=True):
        save_settings(self.settings)
        if nav:
            self.build_nav()

    def toggle_language(self):
        if self._cancel is not None:
            return
        self.settings["lang"] = "ar" if self.settings["lang"] == "en" else "en"
        save_settings(self.settings)
        self.teardown()
        i18n.LANG = self.settings["lang"]
        self.build()

    # ---- export / continue
    def _plan(self):
        page = self.pages[self.current]
        if getattr(page, "pv", None):
            page.pv.stop()
        try:
            return page, page.plan()
        except ValueError as ex:
            self.set_status(str(ex), BAD)
            return page, None

    def run(self):
        """The main button: export straight away."""
        if self._cancel is not None:
            self._cancel.set()
            self.set_status(T("cancelling"))
            return
        page, plan = self._plan()
        if plan is None:
            return
        kind, job = plan
        if page.gif:
            job = self._as_gif(job) if kind == "job" else [(self._as_gif(fn), n) for fn, n in job]
        if kind == "parts":
            return self._export_parts(page, job)
        last = self.settings.get("last_dir") or ""
        dst = filedialog.asksaveasfilename(title=T("save_as"), defaultextension=page.default_ext(),
                                           initialfile=page.suggested_name(),
                                           initialdir=last if os.path.isdir(last) else None,
                                           filetypes=page.save_types())
        if not dst:
            return
        self._remember_dir(os.path.dirname(dst))
        share = page.shareable and not page.gif
        self._start([(job, dst, None)], self.opts, ("export", dst, share), "working")

    def _as_gif(self, fn):
        """Make the video, then turn it into a GIF."""
        res = self.settings["resolution"]
        tmpdir = self._tmpdir

        def run(dst, o, p, c):
            self._step += 1
            tmp = os.path.join(tmpdir, f"gif{self._step}.mp4")
            fn(tmp, engine.ExportOptions(0, "high", o.encoder), (lambda f: p(f * 0.6)) if p else None, c)
            info = engine.probe(tmp)
            engine.to_gif(tmp, dst, info.duration, engine.gif_width(info.width, info.height, res),
                          (lambda f: p(0.6 + f * 0.4)) if p else None, c)
            try:
                os.remove(tmp)
            except OSError:
                pass
        return run

    def save_frame(self, page):
        """Save the frame on screen (with this tool's edit) as a full-size picture."""
        pv = getattr(page, "pv", None)
        if pv is None or not pv.player.items:
            self.set_status(T("need_video"), BAD)
            return
        pv.stop()
        k, off, _ = pv.player._locate(pv.pos)
        it = pv.player.items[k]
        t = it.start + off
        try:
            img = engine.grab_frame(it.path, t)
            img = page.snapshot_filter(img, t)
        except Exception as ex:
            self.set_status(str(ex), BAD)
            return
        last = self.settings.get("last_dir") or ""
        stamp = fmt_tc(pv.pos).replace(":", "-")
        dst = filedialog.asksaveasfilename(title=T("save_frame"), defaultextension=".png",
                                           initialfile=f"{page.base_name} (Qass) {stamp}.png",
                                           initialdir=last if os.path.isdir(last) else None,
                                           filetypes=[("PNG", "*.png"), ("JPEG", "*.jpg")])
        if not dst:
            return
        try:
            if dst.lower().endswith((".jpg", ".jpeg")):
                img.convert("RGB").save(dst, quality=95)
            else:
                img.save(dst)
        except OSError as ex:
            self.set_status(str(ex), BAD)
            return
        self._remember_dir(os.path.dirname(dst))
        self._last_output = dst
        self.set_status(T("frame_saved", name=os.path.basename(dst)), GOOD)
        self._hide_result_buttons()
        self._show_results(False)

    def _remember_dir(self, folder):
        if folder and folder != self.settings.get("last_dir"):
            self.settings["last_dir"] = folder
            save_settings(self.settings)

    def nav_to(self, key):
        """A tool tab was clicked. With a video open here, ask whether to bring it along."""
        if self._cancel is not None or key == self.current:
            return
        page = self.pages.get(self.current)
        if self.current == "settings" or page is None or not page.has_video():
            return self.show(key)
        mode = self.settings.get("switch_mode", "ask")
        if mode == "ask":
            d = SwitchDialog(self, T(PAGE_CLASSES[key].nav_key))
            self.wait_window(d)
            if d.result is None:
                return
            mode = d.result
            if d.remember:
                self.settings["switch_mode"] = mode
                save_settings(self.settings)
        if mode == "separate":
            return self.show(key)
        self.bring_to(key)

    def bring_to(self, key):
        """Open what's being edited in another tool: with the edit applied, or as is if unedited."""
        page = self.pages[self.current]
        if page.has_edit() and page.can_continue:
            return self.continue_to(key)
        src = page.source()
        self.show(key)
        if src:
            target = self.page(key)
            if key == "merge":
                target.add_paths([src[0]], src[1])
            else:
                target.load_path(*src)

    def continue_to(self, choice=None):
        """'Continue in…': apply this edit, then open the result in another tool."""
        if self._cancel is not None:
            return
        if choice is None:
            targets = [k for k in self.enabled if k != self.current]
            self.close_popover()
            d = ToolPicker(self, targets, self.chain + [T(self.pages[self.current].nav_key)])
            self.wait_window(d)
            choice = d.result
        if choice is None:
            return
        page, plan = self._plan()
        if plan is None:
            return
        kind, job = plan
        if kind == "parts":       # several separate trims can't continue as one video
            self.set_status(T("need_trim"), BAD)
            return
        self._step += 1
        tmp = os.path.join(self._tmpdir, f"step{self._step}.mp4")
        name = T(PAGE_CLASSES[choice].nav_key)
        self._start([(job, tmp, None)], engine.ExportOptions(0, "high"),
                    ("continue", tmp, choice, page.base_name, T(page.nav_key)), "preparing", name=name)

    def _export_parts(self, page, jobs):
        last = self.settings.get("last_dir") or ""
        folder = filedialog.askdirectory(title=T("choose_folder"),
                                         initialdir=last if os.path.isdir(last) else None)
        if not folder:
            return
        self._remember_dir(folder)
        items = []
        for n, (fn, length) in enumerate(jobs, 1):
            items.append((fn, os.path.join(folder, f"{page.base_name} (Qass) part {n}{page.default_ext()}"), length))
        self._start(items, self.opts, ("parts", items[0][1], len(items)), "working")

    def _start(self, jobs, opts, result, status_key, name=None):
        """jobs: [(fn, dst, length_or_None)] run one after another with one progress bar."""
        self._cancel = threading.Event()
        cancel = self._cancel
        self._hide_result_buttons()
        self.continue_btn.pack_forget()
        self.progress.set(0)
        self.progress.pack(fill="x", pady=(12, 0))
        self.action.configure(text=T("cancel"), fg_color=RAISED, hover_color=HOVER, text_color=TEXT)
        self._status_key, self._status_name = status_key, name
        self._job_encoder = opts.encoder
        self._show_progress(0)
        weights = [j[2] or 1.0 for j in jobs]
        total = sum(weights)

        def work():
            done = 0.0
            try:
                for (fn, dst, _), wgt in zip(jobs, weights):
                    prog = lambda f, d=done, w=wgt: self._events.put(("progress", (d + f * w) / total))
                    try:
                        fn(dst, opts, prog, cancel)
                    except engine.FFmpegError:
                        if opts.encoder == "libx264":
                            raise
                        # the GPU encoder failed (driver, unusual size...): redo this part on the CPU
                        self._events.put(("gpu_failed", None))
                        fn(dst, opts.on_cpu(), prog, cancel)
                    done += wgt
                self._events.put(("done", result))
            except engine.Cancelled:
                for _, dst, _ in jobs:
                    try:
                        os.remove(dst)
                    except OSError:
                        pass
                self._events.put(("cancelled", None))
            except Exception as ex:
                self._events.put(("error", str(ex)))
        threading.Thread(target=work, daemon=True).start()

    def _show_progress(self, f):
        p = int(f * 100)
        if self._status_key == "preparing":
            self.set_status(T("preparing", name=self._status_name, p=p))
        else:
            enc = self._job_encoder
            gpu = f"  ·  {engine.GPU_NAMES[enc]} GPU" if enc in engine.GPU_NAMES else ""
            self.set_status(T("working", p=p) + gpu)

    def _poll(self):
        try:
            while True:
                kind, val = self._events.get_nowait()
                if kind == "progress":
                    self.progress.set(val)
                    self._show_progress(val)
                elif kind == "update":
                    self._got_update(*val)
                elif kind in ("upd_progress", "upd_ready", "upd_error"):
                    self._update_done(kind, val)
                elif kind == "gpus":
                    self._gpus = val
                    if self.current == "settings":
                        self.pages["settings"].build()
                elif kind == "gpu_failed":
                    self._job_encoder = "libx264"
                elif kind == "share_status":
                    self.set_status(T("sh_" + val), BAD if val in ("closed", "failed") else MUTED)
                elif kind == "share_done":
                    self._share_finished(val)
                else:
                    self._finish(kind, val)
        except queue.Empty:
            pass
        self._tick = getattr(self, "_tick", 0) + 1
        if self._tick % 8 == 0:
            self._update_estimate()
        self.after(80, self._poll)

    def _finish(self, kind, val):
        self._cancel = None
        self.progress.pack_forget()
        self.action.configure(fg_color=ACCENT, hover_color=ACCENT_HOVER, text_color=ON_ACCENT)
        self.refresh_action()
        if kind == "done" and val[0] != "continue":
            self.continue_btn.pack_forget()      # result buttons take this space
        if kind == "done":
            what = val[0]
            if what == "continue":
                _, tmp, target, base, step_name = val
                self.chain.append(step_name)
                self.show(target)
                self.page(target).load_path(tmp, T("result_of", steps=" → ".join(self.chain)), base)
                self.set_status(T("continued", name=T(PAGE_CLASSES[target].nav_key)), GOOD)
                return
            self.chain = []
            self._last_output = val[1]
            if what == "parts":
                self.set_status(T("saved_parts", n=val[2]), GOOD)
                self._show_results(False)
                return
            self.set_status(T("saved", name=os.path.basename(val[1])), GOOD)
            self._show_results(bool(val[2]))
            if val[2] and self.settings["auto_share"]:
                self.share_last()
        elif kind == "cancelled":
            self.set_status(T("cancelled"))
        else:
            self.set_status(T("failed"), BAD)
            messagebox.showerror(APP_NAME, val)

    def open_folder(self):
        if self._last_output:
            streamable.reveal(self._last_output)

    # ---- streamable
    def share_last(self):
        if not self._last_output or self._sharing:
            return
        self._sharing = True
        self.share_btn.configure(state="disabled")
        path, pref = self._last_output, self.settings["browser"]

        def work():
            try:
                link = streamable.upload(path, lambda k: self._events.put(("share_status", k)),
                                         browser_pref=pref)
            except Exception:
                self._events.put(("share_status", "failed"))
                link = None
            self._events.put(("share_done", link))
        threading.Thread(target=work, daemon=True).start()

    def _share_finished(self, link):
        self._sharing = False
        self.share_btn.configure(state="normal")
        if not link:
            if self.status.cget("text") in (T("sh_uploading"), T("sh_signin"), T("sh_opening")):
                self.set_status(T("sh_timeout"), BAD)
            return
        self.clipboard_clear()
        self.clipboard_append(link)
        self.set_status(T("sh_done", link=link), GOOD)
        self.share_btn.configure(text=T("open_link"), command=lambda: webbrowser.open(link))


def main():
    import traceback
    log = os.path.join(streamable.app_data_dir(), "error.log")
    try:
        App().mainloop()
    except Exception:
        with open(log, "w", encoding="utf-8") as f:
            f.write(traceback.format_exc())
        try:
            messagebox.showerror(APP_NAME, f"{APP_NAME} hit an error. Details were saved to:\n{log}")
        except Exception:
            pass


if __name__ == "__main__":
    main()
