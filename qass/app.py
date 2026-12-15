"""Qass — a small, clean video toolbox.

Merge · Trim · Speed · Audio · Blur, with a built-in player that previews every edit,
chaining between tools, export presets, drag & drop, Streamable sharing, English / Arabic.
"""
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

# Palette
BG = "#111318"
PANEL = "#181b22"
CARD = "#1f232c"
BORDER = "#2a2f3a"
TEXT = "#e8eaf0"
MUTED = "#8b93a5"
ACCENT = "#4f8cff"
ACCENT_HOVER = "#3d76e6"
GOOD = "#7ee2a8"
BAD = "#ff8a80"
BLUR_BOX = "#ffcc33"
TRIM_COL = "#3ccf8e"
STREAMABLE = "#0f90fa"
PLAYER_BG = "#0b0d11"

ctk.set_appearance_mode("dark")

SETTINGS_FILE = os.path.join(streamable.app_data_dir(), "settings.json")
ALL_FEATURES = ["merge", "trim", "speed", "audio", "blur"]
DEFAULT_SETTINGS = {"lang": "en", "resolution": 0, "quality": "high", "auto_share": False,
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


def font(size=13, weight="normal"):
    return ctk.CTkFont(family="Segoe UI", size=size, weight=weight)


# Icons: Windows' own icon font when available, simple symbols otherwise.
_GLYPHS = {"play": ("", "▶"), "pause": ("", "❚❚"), "settings": ("", "⚙"),
           "globe": ("", "ع"), "up": ("", "↑"), "down": ("", "↓"),
           "close": ("", "✕"), "grip": ("", "≡")}
_ICON_FAMILY = None


def icon(name, size=15):
    global _ICON_FAMILY
    if _ICON_FAMILY is None:
        fams = set(tkfont.families())
        _ICON_FAMILY = next((f for f in ("Segoe Fluent Icons", "Segoe MDL2 Assets") if f in fams), "")
    glyph, fallback = _GLYPHS[name]
    if _ICON_FAMILY:
        return glyph, ctk.CTkFont(family=_ICON_FAMILY, size=size)
    return fallback, ctk.CTkFont(family="Segoe UI", size=size)


def icon_button(master, name, command, size=34, icon_size=15, **kw):
    text, f = icon(name, icon_size)
    opts = dict(fg_color="transparent", hover_color=CARD, text_color=MUTED)
    opts.update(kw)
    return ctk.CTkButton(master, text=text, font=f, width=size, height=size, corner_radius=8,
                         command=command, **opts)


def video_types():
    return [(T("video_files"), VIDEO_EXTS), (T("all_files"), "*.*")]


def ghost_button(master, text, command, width=110, height=32, **kw):
    return ctk.CTkButton(master, text=text, command=command, width=width, height=height,
                         font=font(13), fg_color=CARD, hover_color=BORDER, border_width=1,
                         border_color=BORDER, text_color=TEXT, **kw)


def segmented(master, values, command):
    return ctk.CTkSegmentedButton(master, values=values, command=command, font=font(13),
                                  height=32, selected_color=ACCENT,
                                  selected_hover_color=ACCENT_HOVER, unselected_color=CARD,
                                  unselected_hover_color=BORDER, fg_color=CARD)


def row(master, pady=(10, 0)):
    r = ctk.CTkFrame(master, fg_color="transparent")
    r.pack(fill="x", pady=pady)
    return r


def label(master, text, width=0, muted=True, size=13, weight="normal"):
    return ctk.CTkLabel(master, text=text, width=width, anchor=anchor("w"), font=font(size, weight),
                        text_color=MUTED if muted else TEXT)


class Choice(ctk.CTkToplevel):
    """Small modal dialog with a message and a column of buttons. .result is the value."""

    def __init__(self, parent, title, message, options):
        super().__init__(parent, fg_color=PANEL)
        self.result = None
        self.title(APP_NAME)
        self.resizable(False, False)
        self.transient(parent)
        ctk.CTkLabel(self, text=title, font=font(18, "bold"), anchor=anchor("w")).pack(
            fill="x", padx=24, pady=(22, 4))
        ctk.CTkLabel(self, text=message, font=font(13), text_color=MUTED, anchor=anchor("w"),
                     justify="right" if i18n.rtl() else "left", wraplength=380).pack(
            fill="x", padx=24, pady=(0, 16))
        for text, value, primary in options:
            if primary:
                b = ctk.CTkButton(self, text=text, height=40, font=font(14, "bold"), fg_color=ACCENT,
                                  hover_color=ACCENT_HOVER, command=lambda v=value: self._pick(v))
            else:
                b = ghost_button(self, text, lambda v=value: self._pick(v), height=38)
            b.pack(fill="x", padx=24, pady=4)
        ctk.CTkButton(self, text=T("cancel"), height=32, font=font(13), fg_color="transparent",
                      hover_color=CARD, text_color=MUTED, command=self.destroy).pack(
            fill="x", padx=24, pady=(6, 20))
        self.update_idletasks()
        w, h = 430, self.winfo_reqheight()
        x = parent.winfo_rootx() + (parent.winfo_width() - w) // 2
        y = parent.winfo_rooty() + (parent.winfo_height() - h) // 3
        self.geometry(f"{w}x{h}+{max(0, x)}+{max(0, y)}")
        self.after(10, self._grab)
        self.bind("<Escape>", lambda e: self.destroy())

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


# ---------------------------------------------------------------- player widget

class PlayerView(ctk.CTkFrame):
    """Video area + play button + timeline. Edits are applied live through player.effect."""

    def __init__(self, master, draw=False, **kw):
        super().__init__(master, fg_color=CARD, corner_radius=12, **kw)
        self.player = Player()
        # the controls are packed first so they always keep their space; the video takes the rest
        bar = ctk.CTkFrame(self, fg_color="transparent")
        bar.pack(side="bottom", fill="x", padx=8, pady=(0, 8))
        self.canvas = tk.Canvas(self, bg=PLAYER_BG, highlightthickness=0, bd=0, height=120)
        self.canvas.pack(fill="both", expand=True, padx=8, pady=(8, 4))
        self.play_btn = icon_button(bar, "play", self.toggle, size=36, icon_size=16,
                                    fg_color=ACCENT, hover_color=ACCENT_HOVER, text_color="white")
        self.play_btn.pack(side="left")
        self.time_label = ctk.CTkLabel(bar, text="0:00.0 / 0:00.0", width=120, font=font(12),
                                       text_color=MUTED)
        self.time_label.pack(side="left", padx=8)
        self.timeline = Timeline(bar, self._seek, bg=CARD, track=BORDER, accent=ACCENT)
        self.timeline.pack(side="left", fill="x", expand=True)

        self.draw = draw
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
        self.canvas.bind("<Configure>", lambda e: self._resized())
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
        if self._still_job:
            self.after_cancel(self._still_job)
        self._still_job = self.after(60, self._do_still)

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
        self.play_btn.configure(text=icon("pause" if self.player.playing else "play", 16)[0])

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
        self.time_label.configure(text=f"{fmt_time(self.player.pos)} / {fmt_time(self.player.duration)}")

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

    def _resized(self):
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
        self.canvas.create_text(w // 2 if w > 1 else 300, h // 2 if h > 1 else 180,
                                text=T("empty_preview"), fill=MUTED, font=("Segoe UI", 13))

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
        self.photo = ImageTk.PhotoImage(img)
        ox, oy = (cw - w) // 2, (ch - h) // 2
        self._geom = (ox, oy, w, h, it.width, it.height)
        self.canvas.delete("all")
        self.canvas.create_image(ox, oy, anchor="nw", image=self.photo)
        if self.draw and not self.player.playing:
            for b in self.boxes:
                self._draw_box(b)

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
        self.canvas.create_rectangle(x1, y1, x2, y2, outline=BLUR_BOX, width=2, dash=(6, 3), tags=tag)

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
        ctk.CTkButton(self, text=T("open_video"), width=140, height=36, font=font(13, "bold"),
                      fg_color=CARD, hover_color=BORDER, border_width=1, border_color=BORDER,
                      command=self._pick).pack(side=side("left"))
        self.label = label(self, T("no_video"))
        self.label.pack(side=side("left"), padx=14, fill="x", expand=True)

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
        self.label.configure(text=f"{name}    ·    {info.width}×{info.height}    ·    "
                                  f"{fmt_time(info.duration)}    ·    {audio}", text_color=TEXT)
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

    def __init__(self, master, app):
        super().__init__(master, fg_color="transparent")
        self.app = app
        self.base_name = "video"
        ctk.CTkLabel(self, text=T(self.title_key), font=font(24, "bold"),
                     anchor=anchor("w")).pack(fill="x")
        ctk.CTkLabel(self, text=T(self.sub_key), font=font(13), text_color=MUTED,
                     anchor=anchor("w")).pack(fill="x", pady=(2, 14))
        self.body = ctk.CTkFrame(self, fg_color="transparent")
        self.body.pack(fill="both", expand=True)

    @property
    def action(self):
        return T(self.action_key)

    @property
    def shareable(self):
        return True

    def save_types(self):
        return [("MP4 video", "*.mp4")]

    def default_ext(self):
        return ".mp4"

    def suggested_name(self):
        return f"{self.base_name}_{self.key}{self.default_ext()}"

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


class SingleVideoPage(Page):
    """Base for pages that work on one video with the player."""
    draw = False

    def __init__(self, master, app):
        super().__init__(master, app)
        self.info = None
        self.frame_size = None
        self.filebar = FileBar(self.body, self.opened)
        self.filebar.pack(fill="x", pady=(0, 10))
        self.controls = ctk.CTkFrame(self.body, fg_color="transparent")
        self.controls.pack(side="bottom", fill="x", pady=(10, 0))
        self.pv = PlayerView(self.body, draw=self.draw)
        self.pv.on_empty_click = self.filebar._pick
        self.pv.pack(fill="both", expand=True)
        self.build_controls(self.controls)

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
        try:  # a real decoded frame gives exact dimensions (handles rotated phone video)
            self.frame_size = engine.grab_frame(info.path, 0).size
        except Exception:
            self.frame_size = (info.width, info.height)
        self.pv.boxes, self.pv.history = [], []
        self.pv.set_items([Item.from_info(info, size=self.frame_size)])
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
        ctk.CTkButton(r, text=T("start_here"), width=120, height=36, font=font(13, "bold"),
                      fg_color=CARD, hover_color=BORDER, border_width=1, border_color=TRIM_COL,
                      command=self._start_here).pack(side=side("left"))
        ctk.CTkButton(r, text=T("end_here"), width=120, height=36, font=font(13, "bold"),
                      fg_color=CARD, hover_color=BORDER, border_width=1, border_color=TRIM_COL,
                      command=self._end_here).pack(side=side("left"), padx=8)
        self.preview_btn = ghost_button(r, T("preview_trims"), self._toggle_preview, width=150, height=36)
        self.preview_btn.pack(side=side("right"))
        self.hint = label(r, T("trims_none"), size=12)
        self.hint.pack(side=side("left"), padx=8, fill="x", expand=True)
        self.list = ctk.CTkFrame(p, fg_color="transparent", height=1)   # grows with the chips
        self.list.pack(fill="x", pady=(8, 0))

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
        start = self.pending if self.pending is not None else 0.0
        if end - start >= 0.1:
            self._snapshot()
            self.segments.append((start, end))
            self.pending = None
        self._refresh()

    def _remove(self, i):
        self._snapshot()
        del self.segments[i]
        self._exit_preview()
        self._refresh()

    def estimate(self, opts):
        if not self.info or not self.segments:
            return None
        return self._est(opts, sum(b - a for a, b in self.segments))

    def mark_in(self):
        self._start_here()

    def mark_out(self):
        self._end_here()

    def _range_changed(self, i, a, b, final):
        """A trim's end was dragged on the timeline."""
        if self._range_before is None:
            self._range_before = (list(self.segments), self.pending)
        self.segments[i] = (a, b)
        if final:
            self.history.append(self._range_before)
            self._range_before = None
            self._refresh()
        else:
            total = sum(y - x for x, y in self.segments)
            self.hint.configure(text=T("trims_total", n=len(self.segments), t=fmt_time(total)),
                                text_color=MUTED)

    def _play_segment(self, i):
        """Play one trim and stop at its end."""
        self._exit_preview()
        a, b = self.segments[i]
        self.pv.player.pos = a
        self.pv.play()
        self.pv.player.stop_at = b

    def _toggle_preview(self):
        if not self.segments:
            self.app.set_status(T("need_trim"), BAD)
            return
        if self.previewing:
            self._exit_preview()
        else:
            self.previewing = True
            self.preview_btn.configure(text=T("show_full"))
            items = [Item.from_info(self.info, a, b, self.frame_size) for a, b in self.segments]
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
        if not self.previewing:
            self.pv.timeline.ranges = [(a, b, TRIM_COL) for a, b in self.segments]
            self.pv.timeline.markers = [(self.pending, BLUR_BOX)] if self.pending is not None else []
            self.pv.timeline.redraw()
        if self.pending is not None:
            self.hint.configure(text=T("start_set", t=fmt_time(self.pending)), text_color=BLUR_BOX)
        elif self.segments:
            total = sum(b - a for a, b in self.segments)
            self.hint.configure(text=T("trims_total", n=len(self.segments), t=fmt_time(total)),
                                text_color=MUTED)
        else:
            self.hint.configure(text=T("trims_none"), text_color=MUTED)
        for i, (a, b) in enumerate(self.segments):
            chip = ctk.CTkFrame(self.list, fg_color=CARD, corner_radius=8)
            chip.pack(side=side("left"), padx=(0, 6), pady=2)
            ctk.CTkLabel(chip, text=f"{i + 1}", font=font(12, "bold"), text_color=TRIM_COL,
                         width=18).pack(side="left", padx=(8, 2))
            ctk.CTkLabel(chip, text=f"{fmt_time(a)} → {fmt_time(b)}", font=font(12)).pack(side="left")
            icon_button(chip, "play", lambda i=i: self._play_segment(i), size=26, icon_size=11).pack(
                side="left", padx=(4, 0))
            icon_button(chip, "close", lambda i=i: self._remove(i), size=26, icon_size=11,
                        hover_color="#5a2a2a").pack(side="left", padx=(0, 4))
        self.app.register_drop(self.list)

    def plan(self):
        self.require_video()
        if not self.segments:
            raise ValueError(T("need_trim"))
        src, segs, audio = self.info.path, list(self.segments), self.info.has_audio
        if len(segs) > 1:
            choice = Choice.ask(self.app, T("merge_q_title"), T("merge_q_body", n=len(segs)),
                                [(T("merge_q_merge"), "merge", True),
                                 (T("merge_q_separate"), "separate", False)])
            if choice is None:
                return None
            if choice == "separate":
                return ("parts", [
                    (lambda dst, o, p, c, a=a, b=b: engine.trim(src, dst, a, b, True, o, p, c), b - a)
                    for a, b in segs])
        return ("job", lambda dst, o, p, c: engine.trim_segments(src, dst, segs, audio, o, p, c))


class SpeedPage(SingleVideoPage):
    key, nav_key, title_key, sub_key, action_key = "speed", "speed_nav", "speed_title", "speed_sub", "speed_action"
    SPEEDS = {"0.25×": 0.25, "0.5×": 0.5, "0.75×": 0.75, "1.25×": 1.25, "1.5×": 1.5, "2×": 2.0, "4×": 4.0}

    def build_controls(self, p):
        r = row(p, pady=(0, 0))
        label(r, T("speed_label"), width=60).pack(side=side("left"))
        self.choice = segmented(r, list(self.SPEEDS), lambda v: self._update())
        self.choice.set("2×")
        self.choice.pack(side=side("left"), padx=8)
        self.keep_audio = ctk.CTkSwitch(r, text=T("keep_audio"), font=font(13), progress_color=ACCENT,
                                        command=self._update)
        self.keep_audio.select()
        self.keep_audio.pack(side=side("right"))
        self.length = label(row(p, pady=(6, 0)), "")
        self.length.pack(side=side("left"))
        self.pv.player.speed = 2.0

    @property
    def factor(self):
        return self.SPEEDS[self.choice.get()]

    def suggested_name(self):
        return f"{self.base_name}_{self.choice.get().rstrip('×')}x.mp4"

    def estimate(self, opts):
        if not self.info:
            return None
        return self._est(opts, self.info.duration / self.factor,
                         audio=self.info.has_audio and bool(self.keep_audio.get()))

    def after_open(self):
        self._update()

    def _update(self):
        self.pv.player.speed = self.factor
        self.pv.player.audio_on = bool(self.keep_audio.get())
        if self.info:
            self.length.configure(text=T("new_length", t=fmt_time(self.info.duration / self.factor)))
            self.pv.restart_if_playing()

    def plan(self):
        self.require_video()
        i, f, keep = self.info, self.factor, bool(self.keep_audio.get())
        return ("job", lambda dst, o, p, c: engine.change_speed(
            i.path, dst, i.duration, f, keep, i.has_audio, o, p, c))


class AudioPage(SingleVideoPage):
    key, nav_key, title_key, sub_key = "audio", "audio_nav", "audio_title", "audio_sub"

    def build_controls(self, p):
        r = row(p, pady=(0, 0))
        self.modes = {T("mode_remove"): "remove", T("mode_extract"): "extract"}
        self.mode_btn = segmented(r, list(self.modes), lambda v: self._mode_changed())
        self.mode_btn.set(T("mode_remove"))
        self.mode_btn.pack(side=side("left"))
        self.br_frame = ctk.CTkFrame(r, fg_color="transparent")
        label(self.br_frame, T("mp3_quality")).pack(side=side("left"), padx=(0, 8))
        self.bitrate = ctk.CTkOptionMenu(self.br_frame, values=["128 kbps", "192 kbps", "320 kbps"],
                                         width=110, font=font(13), fg_color=CARD,
                                         button_color=BORDER, button_hover_color=ACCENT)
        self.bitrate.set("192 kbps")
        self.bitrate.pack(side=side("left"))
        self.hint = label(row(p, pady=(6, 0)), "", size=12)
        self.hint.pack(side=side("left"))
        self._mode_changed()

    @property
    def mode(self):
        return self.modes[self.mode_btn.get()]

    @property
    def can_continue(self):
        return self.mode == "remove"

    @property
    def shareable(self):
        return self.mode == "remove"

    @property
    def action(self):
        return T("remove_action" if self.mode == "remove" else "extract_action")

    def suggested_name(self):
        return f"{self.base_name}_{'muted' if self.mode == 'remove' else 'audio'}{self.default_ext()}"

    def default_ext(self):
        return ".mp4" if self.mode == "remove" else ".mp3"

    def estimate(self, opts):
        i = self.info
        if not i:
            return None
        if self.mode == "extract":
            return int(self.bitrate.get().split()[0]) * 1000 / 8 * i.duration if i.has_audio else None
        if opts.lossless_ok and i.bitrate:
            return max(0, i.bitrate - (160 if i.has_audio else 0)) * 1000 / 8 * i.duration
        return self._est(opts, i.duration, audio=False)

    def save_types(self):
        if self.mode == "remove":
            return [("MP4 video", "*.mp4")]
        return [("MP3 audio", "*.mp3"), ("WAV audio", "*.wav")]

    def _mode_changed(self):
        if self.mode == "extract":
            self.br_frame.pack(side=side("left"), padx=16)
            self.hint.configure(text=T("extract_hint"))
        else:
            self.br_frame.pack_forget()
            self.hint.configure(text=T("remove_hint"))
        self.pv.player.audio_on = self.mode == "extract"   # preview what you'll get
        self.pv.restart_if_playing()
        self.app.refresh_action()

    def after_open(self):
        if not self.info.has_audio:
            self.app.set_status(T("no_audio_warn"), BAD)

    def plan(self):
        self.require_video()
        i = self.info
        if self.mode == "remove":
            return ("job", lambda dst, o, p, c: engine.remove_audio(i.path, dst, i.duration, o, p, c))
        if not i.has_audio:
            raise ValueError(T("no_audio_warn"))
        br = int(self.bitrate.get().split()[0])
        return ("job", lambda dst, o, p, c: engine.extract_audio(i.path, dst, i.duration, br, p, c))


class BlurPage(SingleVideoPage):
    key, nav_key, title_key, sub_key, action_key = "blur", "blur_nav", "blur_title", "blur_sub", "blur_action"
    draw = True

    def build_controls(self, p):
        self.pv.on_boxes_changed = self._boxes_changed
        self.pv.player.effect = self._effect
        self.pv.player.on_reset = self._reset_trackers
        self._trackers = {}

        r = row(p, pady=(0, 0))
        self.effects = {T("eff_blur"): "blur", T("eff_pixel"): "pixelate"}
        self.effect = segmented(r, list(self.effects), lambda v: self.pv.restart_if_playing())
        self.effect.set(T("eff_blur"))
        self.effect.pack(side=side("left"))
        label(r, T("strength")).pack(side=side("left"), padx=(18, 6))
        self.strength = ctk.CTkSlider(r, from_=5, to=60, width=150, button_color=ACCENT,
                                      button_hover_color=ACCENT_HOVER, progress_color=ACCENT,
                                      command=lambda v: self.pv.refresh())
        self.strength.set(25)
        self.strength.pack(side=side("left"))
        ghost_button(r, T("clear_areas"), self.pv.clear_boxes).pack(side=side("right"))
        self.count = label(r, T("areas_none"))
        self.count.pack(side=side("right"), padx=12)

        r2 = row(p)
        self.follow = ctk.CTkSwitch(r2, text=T("follow"), font=font(13), progress_color=ACCENT,
                                    command=self._follow_changed)
        self.follow.pack(side=side("left"))
        for k, cmd in (("whole", self._whole), ("end_here", self._set_end), ("start_here", self._set_start)):
            ghost_button(r2, T(k), cmd, width=104).pack(side=side("right"), padx=(6, 0))
        self.range_label = label(r2, T("whole"), muted=False, weight="bold")
        self.range_label.pack(side=side("right"), padx=10)
        label(r2, T("when")).pack(side=side("right"))
        self.hint = label(row(p, pady=(6, 0)), "", size=12)
        self.hint.pack(side=side("left"))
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

    def _follow_changed(self):
        self.hint.configure(text=T("follow_hint") if self.follow.get() else "")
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
        arrow = "←" if i18n.rtl() else "→"
        self.range_label.configure(text=f"{fmt_time(self.t_start)}  {arrow}  {fmt_time(self.t_end)}")
        self.pv.timeline.ranges = [(self.t_start, self.t_end, BLUR_BOX)]
        self.pv.timeline.redraw()
        self.pv.refresh()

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


class DragList(ctk.CTkFrame):
    """A list of rows you reorder by holding a row and dragging it. The other rows slide
    out of the way. build_row(row, key) fills a row and returns the widgets that drag it."""
    ROW_H, GAP, PAD = 58, 6, 6
    TILE, HOVER, LIFTED = "#262b35", "#2c323e", "#343c4d"

    def __init__(self, master, build_row, on_reorder, **kw):
        super().__init__(master, fg_color="transparent", **kw)
        self.build_row, self.on_reorder = build_row, on_reorder
        self.box = tk.Frame(self, bg=CARD, height=self.PAD)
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
        top = row(self.body, pady=(0, 10))
        ctk.CTkButton(top, text=T("add_clips"), width=150, height=36, font=font(13, "bold"),
                      fg_color=CARD, hover_color=BORDER, border_width=1, border_color=BORDER,
                      command=self.add).pack(side=side("left"))
        ctk.CTkButton(top, text=T("clear"), width=80, height=36, font=font(13),
                      fg_color="transparent", hover_color=BORDER, text_color=MUTED,
                      command=self.clear).pack(side=side("left"), padx=8)
        self.total = label(top, "")
        self.total.pack(side=side("right"))
        self.note = label(self.body, "", size=12)
        self.note.pack(side="bottom", fill="x", pady=(8, 0))
        self.scroll = SmoothScrollFrame(self.body, fg_color=CARD, corner_radius=12, height=200)
        self.scroll.pack(side="bottom", fill="x", pady=(10, 0))
        self.empty = label(self.scroll, T("no_clips"))
        self.list = DragList(self.scroll, self._build_row, self._reordered)
        self.list.pack(fill="x")
        self.pv = PlayerView(self.body)
        self.pv.on_empty_click = self.add
        self.pv.pack(fill="both", expand=True)
        self.refresh()
        self.after(150, self._poll_thumbs)

    # ---- list rows
    def _build_row(self, r, uid):
        i = next(n for n, c in enumerate(self.clips) if c.uid == uid)
        c = self.clips[i]
        grip, gf = icon("grip", 17)
        g = ctk.CTkLabel(r, text=grip, font=gf, text_color=MUTED, width=30, cursor="fleur")
        g.pack(side=side("left"), padx=(10, 2))
        th = ctk.CTkLabel(r, text="", width=80, height=45, fg_color=PLAYER_BG, corner_radius=4,
                          image=self._thumbs.get(c.path))
        th.pack(side=side("left"), padx=6)
        if c.path not in self._thumbs:
            self._load_thumb(c)
        num = ctk.CTkLabel(r, text=f"{i + 1}", width=22, font=font(14, "bold"), text_color=ACCENT)
        num.pack(side=side("left"), padx=(6, 2))
        icon_button(r, "close", lambda u=uid: self.remove_uid(u), size=30, icon_size=12,
                    hover_color="#5a2a2a", text_color=TEXT).pack(side=side("right"), padx=(0, 10))
        info = label(r, f"{c.width}×{c.height}   {fmt_time(c.duration)}", size=12)
        info.pack(side=side("right"), padx=10)
        name = ctk.CTkLabel(r, text=getattr(c, "display", c.name), font=font(13), anchor=anchor("w"))
        name.pack(side=side("left"), fill="x", expand=True, padx=6)
        return [g, th, num, info, name]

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
                self._thumbs[path] = ctk.CTkImage(canvas, size=(80, 45))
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
                info = engine.probe(p)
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
            self.empty.pack(pady=50, before=self.list)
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

    def suggested_name(self):
        return f"{self.base_name}_merged.mp4"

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


PAGE_CLASSES = {"merge": MergePage, "trim": TrimPage, "speed": SpeedPage,
                "audio": AudioPage, "blur": BlurPage}
RESOLUTIONS = [0, 1080, 720, 480]
QUALITIES = ["high", "balanced", "small", "discord"]


class SettingsPage(Page):
    key, title_key, sub_key = "settings", "settings", "settings_sub"
    has_action = False

    def __init__(self, master, app):
        super().__init__(master, app)
        self.scroll = SmoothScrollFrame(self.body, fg_color="transparent")
        self.scroll.pack(fill="both", expand=True)
        self.build()

    def section(self, title, hint=None):
        label(self.scroll, title, size=11, weight="bold").pack(fill="x", pady=(14, 2))
        if hint:
            label(self.scroll, hint, size=12).pack(fill="x", pady=(0, 6))
        card = ctk.CTkFrame(self.scroll, fg_color=CARD, corner_radius=12)
        card.pack(fill="x", pady=(2, 4))
        return card

    def build(self):
        for w in self.scroll.winfo_children():
            w.destroy()
        s = self.app.settings

        card = self.section(T("features_hdr"), T("features_hint"))
        self._build_feature_rows(card)

        card = self.section(T("export_hdr"))
        self.res_names = [T("res_original"), "1080p", "720p", "480p"]
        self.q_names = [T("q_high"), T("q_balanced"), T("q_small"), T("q_discord")]
        for title, names, cur, cb in (
                (T("resolution"), self.res_names, self.res_names[RESOLUTIONS.index(s["resolution"])],
                 self._res), (T("quality"), self.q_names, self.q_names[QUALITIES.index(s["quality"])],
                              self._q)):
            r = ctk.CTkFrame(card, fg_color="transparent")
            r.pack(fill="x", padx=12, pady=6)
            label(r, title, width=110).pack(side=side("left"))
            m = ctk.CTkOptionMenu(r, values=names, command=cb, width=230, height=32, font=font(13),
                                  dropdown_font=font(13), fg_color=PANEL, button_color=BORDER,
                                  button_hover_color=ACCENT)
            m.set(cur)
            m.pack(side=side("left"))
        # video encoder: GPU when available (much faster), or CPU only
        gpus = self.app._gpus
        if gpus is None:
            auto = T("enc_checking")
        elif gpus:
            auto = T("enc_auto_gpu", name=engine.GPU_NAMES[gpus[0]])
        else:
            auto = T("enc_auto_cpu")
        self.enc_map = {auto: "auto", T("enc_cpu"): "cpu"}
        r = ctk.CTkFrame(card, fg_color="transparent")
        r.pack(fill="x", padx=12, pady=(6, 2))
        label(r, T("encoder"), width=110).pack(side=side("left"))
        m = ctk.CTkOptionMenu(r, values=list(self.enc_map), command=self._enc, width=230, height=32,
                              font=font(13), dropdown_font=font(13), fg_color=PANEL,
                              button_color=BORDER, button_hover_color=ACCENT)
        m.set(auto if s.get("encoder", "auto") == "auto" else T("enc_cpu"))
        m.pack(side=side("left"))
        label(card, T("encoder_hint"), size=12).pack(fill="x", padx=12, pady=(0, 10))

        card = self.section(T("sharing_hdr"), T("browser_hint"))
        found = streamable.installed_browsers()
        d_key, _ = streamable.find_browser("auto")
        d_name = streamable.BROWSERS[d_key][0] if d_key else T("browser_none")
        self.browser_map = {T("browser_auto", name=d_name): "auto"}
        for k in found:
            self.browser_map[streamable.BROWSERS[k][0]] = k
        r = ctk.CTkFrame(card, fg_color="transparent")
        r.pack(fill="x", padx=12, pady=6)
        label(r, T("browser"), width=110).pack(side=side("left"))
        m = ctk.CTkOptionMenu(r, values=list(self.browser_map), command=self._browser, width=230,
                              height=32, font=font(13), dropdown_font=font(13), fg_color=PANEL,
                              button_color=BORDER, button_hover_color=ACCENT)
        cur = next((n for n, k in self.browser_map.items() if k == s["browser"]), list(self.browser_map)[0])
        m.set(cur)
        m.pack(side=side("left"))
        r = ctk.CTkFrame(card, fg_color="transparent")
        r.pack(fill="x", padx=12, pady=(4, 10))
        self.auto = ctk.CTkSwitch(r, text=T("auto_share"), font=font(13), progress_color=STREAMABLE,
                                  command=self._auto)
        if s["auto_share"]:
            self.auto.select()
        self.auto.pack(side=side("left"))

        card = self.section(T("keys_hdr"))
        for keys, desc in (("Space", "k_play"), ("←  →", "k_seek"), (",  .", "k_frame"),
                           ("Home  End", "k_ends"), ("I  O", "k_marks"), ("Ctrl+Z", "k_undo"),
                           ("Ctrl+O", "k_open"), ("Ctrl+E", "k_export")):
            r = ctk.CTkFrame(card, fg_color="transparent")
            r.pack(fill="x", padx=12, pady=3)
            ctk.CTkLabel(r, text=keys, width=96, height=26, corner_radius=6, fg_color=PANEL,
                         font=font(12, "bold"), text_color=TEXT).pack(side=side("left"))
            label(r, T(desc)).pack(side=side("left"), padx=12)
        ctk.CTkFrame(card, fg_color="transparent", height=6).pack()

        card = self.section(T("language_hdr"))
        r = ctk.CTkFrame(card, fg_color="transparent")
        r.pack(fill="x", padx=12, pady=10)
        lang = segmented(r, ["English", "العربية"], self._lang)
        lang.set("العربية" if s["lang"] == "ar" else "English")
        lang.pack(side=side("left"))

        # ---- about
        card = self.section(T("about_hdr"))
        r = ctk.CTkFrame(card, fg_color="transparent")
        r.pack(fill="x", padx=14, pady=(14, 6))
        ico = os.path.join(RES_DIR, "qass.ico")
        if os.path.exists(ico):
            img = Image.open(ico)
            img.size = (256, 256)
            self._about_img = ctk.CTkImage(img.convert("RGBA"), size=(52, 52))
            ctk.CTkLabel(r, text="", image=self._about_img).pack(side=side("left"))
        txt = ctk.CTkFrame(r, fg_color="transparent")
        txt.pack(side=side("left"), padx=14)
        ctk.CTkLabel(txt, text=APP_NAME, font=font(20, "bold"), anchor=anchor("w")).pack(fill="x")
        label(txt, T("version", v=__version__), size=12).pack(fill="x")
        label(txt, T("made_by"), size=12).pack(fill="x")
        r = ctk.CTkFrame(card, fg_color="transparent")
        r.pack(fill="x", padx=14, pady=(6, 4))
        ghost_button(r, "GitHub", lambda: webbrowser.open(f"https://github.com/{REPO}"),
                     width=100).pack(side=side("left"))
        ghost_button(r, T("licenses"), lambda: webbrowser.open(
            f"https://github.com/{REPO}/blob/main/THIRD_PARTY_NOTICES.md"), width=110).pack(
            side=side("left"), padx=8)
        if updater.is_store_build():
            label(card, T("store_updates"), size=12).pack(fill="x", padx=14, pady=(4, 14))
        else:
            ghost_button(r, T("check_updates"), self.app.check_updates_now, width=170).pack(
                side=side("left"))
            r = ctk.CTkFrame(card, fg_color="transparent")
            r.pack(fill="x", padx=14, pady=(6, 14))
            self.auto_upd = ctk.CTkSwitch(r, text=T("auto_updates"), font=font(13),
                                          progress_color=ACCENT, command=self._auto_upd)
            if s.get("check_updates", True):
                self.auto_upd.select()
            self.auto_upd.pack(side=side("left"))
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
    ROW_H, GAP, PAD = 60, 8, 10
    TILE = "#252a34"
    HOVER = "#2c323e"
    LIFTED = "#343c4d"

    def _slot_y(self, i):
        return self.PAD + i * (self.ROW_H + self.GAP)

    def _build_feature_rows(self, card):
        s = self.app.settings
        n = len(s["order"])
        box = tk.Frame(card, bg=CARD, height=self._slot_y(n) + self.PAD - self.GAP)
        box.pack(fill="x", padx=10, pady=6)
        box.pack_propagate(False)
        self.row_box = box
        self.feature_rows, self._y, self._target = {}, {}, {}
        self._drag = None
        for i, key in enumerate(s["order"]):
            r = ctk.CTkFrame(box, fg_color=self.TILE, corner_radius=10, height=self.ROW_H,
                             border_width=0, cursor="hand2")
            r.pack_propagate(False)          # keep the full row height
            grip, gf = icon("grip", 19)
            g = ctk.CTkLabel(r, text=grip, font=gf, text_color=MUTED, width=36, cursor="fleur")
            g.pack(side=side("left"), padx=(12, 4))
            name = ctk.CTkLabel(r, text=T(PAGE_CLASSES[key].nav_key), font=font(17),
                                anchor=anchor("w"), cursor="hand2")
            name.pack(side=side("left"), fill="x", expand=True, padx=8)
            sw = ctk.CTkSwitch(r, text="", width=56, switch_width=48, switch_height=24,
                               progress_color=ACCENT, command=lambda k=key: self._toggle(k))
            if key not in s["disabled"]:
                sw.select()
            sw.pack(side=side("right"), padx=(0, 12))
            for w in (r, g, name, *g.winfo_children(), *name.winfo_children(), *r.winfo_children()):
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

    def _res(self, name):
        self.app.settings["resolution"] = RESOLUTIONS[self.res_names.index(name)]
        self.app.settings_changed(nav=False)

    def _q(self, name):
        self.app.settings["quality"] = QUALITIES[self.q_names.index(name)]
        self.app.settings_changed(nav=False)

    def _auto_upd(self):
        self.app.settings["check_updates"] = bool(self.auto_upd.get())
        self.app.settings_changed(nav=False)

    def _enc(self, name):
        self.app.settings["encoder"] = self.enc_map[name]
        self.app.settings_changed(nav=False)

    def _browser(self, name):
        self.app.settings["browser"] = self.browser_map[name]
        self.app.settings_changed(nav=False)

    def _auto(self):
        self.app.settings["auto_share"] = bool(self.auto.get())
        self.app.settings_changed(nav=False)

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
            self.after(250, lambda: self.iconbitmap(ico))   # after CustomTkinter sets its own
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
    def build(self):
        want = self.current
        for p in getattr(self, "pages", {}).values():
            if getattr(p, "pv", None):
                p.pv.player.stop()
        for w in self.winfo_children():
            if not isinstance(w, tk.Toplevel):
                w.destroy()
        self.side_bar = ctk.CTkFrame(self, fg_color=PANEL, corner_radius=0, width=210)
        self.side_bar.pack(side=side("left"), fill="y")
        self.side_bar.pack_propagate(False)
        ctk.CTkLabel(self.side_bar, text=APP_NAME, font=font(24, "bold"), text_color=TEXT,
                     anchor=anchor("w")).pack(fill="x", padx=22, pady=(26, 2))
        self.tagline = ctk.CTkLabel(self.side_bar, text=T("tagline"), font=font(13), text_color=MUTED,
                                    fg_color=PANEL, bg_color=PANEL, anchor=anchor("w"))
        self.tagline.pack(fill="x", padx=22, pady=(0, 24))
        self.nav_frame = ctk.CTkFrame(self.side_bar, fg_color="transparent")
        self.nav_frame.pack(fill="x")

        # small icon buttons: settings + language
        tools = ctk.CTkFrame(self.side_bar, fg_color="transparent")
        tools.pack(side="bottom", fill="x", padx=14, pady=14)
        self.settings_btn = icon_button(tools, "settings", lambda: self.show("settings"),
                                        size=38, icon_size=17)
        self.settings_btn.pack(side=side("left"))
        self.update_btn = ctk.CTkButton(tools, text="", height=30, corner_radius=15, font=font(12, "bold"),
                                        fg_color=ACCENT, hover_color=ACCENT_HOVER, text_color="white")
        self._show_update_banner()

        main = ctk.CTkFrame(self, fg_color="transparent")
        main.pack(side=side("left"), fill="both", expand=True, padx=28, pady=(22, 0))

        bar = ctk.CTkFrame(main, fg_color="transparent", height=72)
        bar.pack(side="bottom", fill="x")
        self.action = ctk.CTkButton(bar, text="", width=210, height=40, font=font(14, "bold"),
                                    fg_color=ACCENT, hover_color=ACCENT_HOVER, command=self.run)
        self.action.pack(side=side("right"), pady=16)
        self.continue_btn = ghost_button(bar, T("continue_btn"), self.continue_to, width=150, height=40)
        self.est_label = label(bar, "", size=12)
        self.progress = ctk.CTkProgressBar(bar, width=180, progress_color=ACCENT)
        self.share_btn = ctk.CTkButton(bar, text=T("share"), width=170, height=40, font=font(13, "bold"),
                                       fg_color=STREAMABLE, hover_color="#0b78d1", command=self.share_last)
        self.open_btn = ghost_button(bar, T("show_folder"), self.open_folder, width=130, height=40)
        self.status = label(bar, "")
        self.status.pack(side=side("left"), fill="x", expand=True, pady=18)

        self.pages = {k: cls(main, self) for k, cls in PAGE_CLASSES.items()}
        self.pages["settings"] = SettingsPage(main, self)
        self.build_nav()
        self.current = None
        self.show(want if want in self.pages and (want == "settings" or want in self.enabled)
                  else self.enabled[0])
        self.register_drop(self)
        for ms in (150, 600, 1500):      # Windows sometimes skips the first paint of this label
            self.after(ms, self._repaint)

    def _repaint(self):
        try:
            self.tagline.configure(text="")
            self.tagline.configure(text=T("tagline"))
            self.update_idletasks()
        except tk.TclError:
            pass

    def build_nav(self):
        for w in self.nav_frame.winfo_children():
            w.destroy()
        self.nav = {}
        for key in self.enabled:
            b = ctk.CTkButton(self.nav_frame, text="   " + T(PAGE_CLASSES[key].nav_key) + "   ",
                              anchor=anchor("w"), height=46, font=font(16), corner_radius=8,
                              fg_color="transparent", hover_color=CARD, text_color=MUTED,
                              command=lambda k=key: self.show(k))
            b.pack(fill="x", padx=12, pady=2)
            self.nav[key] = b
        self._highlight()

    def _highlight(self):
        for k, b in self.nav.items():
            on = k == self.current
            b.configure(fg_color=CARD if on else "transparent", text_color=TEXT if on else MUTED)
        self.settings_btn.configure(fg_color=CARD if self.current == "settings" else "transparent",
                                    text_color=TEXT if self.current == "settings" else MUTED)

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
            self.pages[self.current].on_hide()
            self.pages[self.current].pack_forget()
        self.current = key
        page = self.pages[key]
        page.pack(fill="both", expand=True)
        if page.has_action:
            self.action.pack(side=side("right"), pady=16)
        else:
            self.action.pack_forget()
        self._show_continue()
        self._highlight()
        self.refresh_action()
        self.set_status("")
        self._hide_result_buttons()

    def refresh_action(self):
        page = getattr(self, "pages", {}).get(self.current)
        if page is not None and page.has_action and self._cancel is None:
            self.action.configure(text=page.action)
        self._show_continue()

    def _update_estimate(self):
        """'About 12 MB' next to the buttons, refreshed while idle."""
        try:
            page = self.pages.get(self.current)
            est = None
            if page is not None and page.has_action and self._cancel is None:
                est = page.estimate(self.opts)
            text = T("est_size", size=engine.fmt_size(est)) if est else ""
            if text != self.est_label.cget("text"):
                self.est_label.configure(text=text)
                if text and not self.est_label.winfo_ismapped():
                    anchor_w = self.continue_btn if self.continue_btn.winfo_ismapped() else self.action
                    self.est_label.pack(side=side("right"), padx=(0, 14), after=anchor_w)
                elif not text:
                    self.est_label.pack_forget()
        except (tk.TclError, AttributeError):
            pass

    def _show_continue(self):
        btn = getattr(self, "continue_btn", None)
        page = getattr(self, "pages", {}).get(self.current)
        if btn is None or page is None:
            return
        if page.has_action and page.can_continue and self._cancel is None and len(self.enabled) > 1:
            if not btn.winfo_ismapped():
                btn.pack(side=side("right"), padx=(0, 10), after=self.action)
        else:
            btn.pack_forget()

    def set_status(self, text, color=MUTED):
        self.status.configure(text=text, text_color=color)

    def _hide_result_buttons(self):
        self.open_btn.pack_forget()
        self.share_btn.pack_forget()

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
        self.set_status(T("upd_checking"))
        self._check_updates(manual=True)

    def _check_updates(self, manual):
        def work():
            try:
                tag, url = updater.latest()
                self._events.put(("update", (manual, tag, url)))
            except Exception:
                self._events.put(("update", (manual, None, None)))
        threading.Thread(target=work, daemon=True).start()

    def _got_update(self, manual, tag, url):
        import time as _t
        if tag is None:
            if manual:
                self.set_status(T("upd_failed"), BAD)
            return
        self.settings["last_update_check"] = _t.time()
        save_settings(self.settings)
        if updater.is_newer(tag):
            self._update_info = (tag, url)
            self._show_update_banner()
            if manual:
                self.set_status(T("upd_available", v=tag.lstrip("v")), GOOD)
        elif manual:
            self.set_status(T("upd_latest", v=__version__), GOOD)

    def _show_update_banner(self):
        if not self._update_info or not hasattr(self, "update_btn"):
            return
        tag, url = self._update_info
        self.update_btn.configure(text=T("upd_banner", v=tag.lstrip("v")),
                                  command=lambda: webbrowser.open(url))
        self.update_btn.pack(side=side("left"), padx=(8, 0))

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
        i18n.LANG = self.settings["lang"]
        save_settings(self.settings)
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
        self._start([(job, dst, None)], self.opts, ("export", dst, page.shareable), "working")

    def _remember_dir(self, folder):
        if folder and folder != self.settings.get("last_dir"):
            self.settings["last_dir"] = folder
            save_settings(self.settings)

    def continue_to(self):
        """'Continue in…': apply this edit, then open the result in another tool."""
        if self._cancel is not None:
            return
        targets = [k for k in self.enabled if k != self.current]
        choice = Choice.ask(self, T("continue_title"), T("continue_body"),
                            [(T(PAGE_CLASSES[k].nav_key), k, False) for k in targets])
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
            items.append((fn, os.path.join(folder, f"{page.base_name}_part{n}.mp4"), length))
        self._start(items, self.opts, ("parts", items[0][1], len(items)), "working")

    def _start(self, jobs, opts, result, status_key, name=None):
        """jobs: [(fn, dst, length_or_None)] run one after another with one progress bar."""
        self._cancel = threading.Event()
        cancel = self._cancel
        self._hide_result_buttons()
        self.continue_btn.pack_forget()
        self.progress.set(0)
        self.progress.pack(side=side("right"), padx=14, after=self.action)
        self.action.configure(text=T("cancel"), fg_color=CARD, hover_color=BORDER)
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
        self.action.configure(fg_color=ACCENT, hover_color=ACCENT_HOVER)
        self.refresh_action()
        if kind == "done" and val[0] != "continue":
            self.continue_btn.pack_forget()      # result buttons take this space
        if kind == "done":
            what = val[0]
            if what == "continue":
                _, tmp, target, base, step_name = val
                self.chain.append(step_name)
                self.show(target)
                self.pages[target].load_path(tmp, T("result_of", steps=" → ".join(self.chain)), base)
                self.set_status(T("continued", name=T(PAGE_CLASSES[target].nav_key)), GOOD)
                return
            self.chain = []
            self._last_output = val[1]
            if what == "parts":
                self.set_status(T("saved_parts", n=val[2]), GOOD)
                self.open_btn.pack(side=side("right"), padx=(0, 10), after=self.action)
                return
            self.set_status(T("saved", name=os.path.basename(val[1])), GOOD)
            self.open_btn.pack(side=side("right"), padx=(0, 10), after=self.action)
            if val[2]:
                self.share_btn.configure(text=T("share"), command=self.share_last)
                self.share_btn.pack(side=side("right"), padx=(0, 10), after=self.open_btn)
                if self.settings["auto_share"]:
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
