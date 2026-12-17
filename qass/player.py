"""Qass's built-in video player: plays a video (or a playlist of clips) inside a Tk
canvas with sound, and can show edits live (speed, mute, blur/pixelate, tracking).

Video frames are decoded by FFmpeg at preview size; sound plays through sounddevice.
"""
import queue
import subprocess
import threading
import time
import tkinter as tk
from dataclasses import dataclass

import numpy as np
from PIL import Image, ImageTk

from . import engine

try:
    import sounddevice as sd
except Exception:  # no audio library / device: video still plays
    sd = None

SR = 48000


@dataclass
class Item:
    path: str
    start: float
    end: float
    width: int          # display dimensions (rotation applied)
    height: int
    fps: float
    has_audio: bool

    @property
    def length(self):
        return max(0.0, self.end - self.start)

    @classmethod
    def from_info(cls, info, start=0.0, end=None, size=None):
        w, h = size or (info.width, info.height)
        return cls(info.path, start, info.duration if end is None else end, w, h,
                   info.fps if 1 <= info.fps <= 120 else 30.0, info.has_audio)


class Player:
    """Playback engine (no widgets). Frames are delivered through `latest`."""
    # the editor's own listening volume (shared by every tool, never part of the export)
    monitor = 1.0
    monitor_mute = False

    def __init__(self):
        self.items: list[Item] = []
        self.speed = 1.0
        self.audio_on = True
        self.effect = None          # fn(frame, src_time, scale, item_index, live) -> frame
        self.pre_filter = None      # FFmpeg filters before scaling (rotate / flip)
        self.last_raw = None        # (frame, item, time, size, pre_filter, path) of the last still
        self.audio_hook = None      # fn(item, start, length) -> (extra inputs, filter_complex|None)
        self.on_reset = None        # called when playback (re)starts — e.g. reset trackers
        self.pos = 0.0              # position on the timeline (seconds, source time)
        self.stop_at = None         # pause automatically here (e.g. at the end of one trim)
        self.playing = False
        self.frame_size = (0, 0)    # preview decode size
        self._token = 0
        self._lock = threading.Lock()
        self._latest = None         # (frame ndarray, item index)
        self.events = queue.Queue()
        self._procs = []

    @property
    def duration(self):
        return sum(i.length for i in self.items)

    def _locate(self, pos):
        acc = 0.0
        for k, it in enumerate(self.items):
            if pos < acc + it.length or k == len(self.items) - 1:
                return k, max(0.0, min(it.length, pos - acc)), acc
            acc += it.length
        return 0, 0.0, 0.0

    def take_frame(self):
        with self._lock:
            f, self._latest = self._latest, None
        return f

    def _put(self, frame, idx):
        with self._lock:
            self._latest = (frame, idx)

    @staticmethod
    def fit(item, box_w, box_h):
        s = min(box_w / item.width, box_h / item.height)
        return max(2, int(item.width * s) // 2 * 2), max(2, int(item.height * s) // 2 * 2)

    # ---- control
    def play(self, box_size):
        if not self.items:
            return
        self.stop()
        if self.pos >= self.duration - 0.05:
            self.pos = 0.0
        self.playing = True
        self._token += 1
        if self.on_reset:
            self.on_reset()
        threading.Thread(target=self._run, args=(self._token, self.pos, box_size),
                         daemon=True).start()

    def stop(self):
        self._token += 1
        self.playing = False
        for p in self._procs:
            try:
                p.kill()
            except Exception:
                pass
        self._procs = []

    def still(self, box_size):
        """Decode one frame at the current position (used while paused)."""
        if not self.items:
            return
        token = self._token
        pos = self.pos

        def work():
            k, off, _ = self._locate(pos)
            it = self.items[k]
            w, h = self.fit(it, *box_size)
            t = min(it.start + off, max(it.start, it.end - 0.04))
            pre = f"{self.pre_filter}," if self.pre_filter else ""
            r = subprocess.run([engine.FFMPEG, "-hide_banner", "-loglevel", "error",
                                "-ss", f"{t:.3f}", "-i", it.path, "-frames:v", "1",
                                "-vf", f"{pre}scale={w}:{h}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                               capture_output=True, stdin=subprocess.DEVNULL,
                               creationflags=engine._NO_WINDOW)
            if token != self._token or len(r.stdout) < w * h * 3:
                return
            frame = np.frombuffer(r.stdout[:w * h * 3], np.uint8).reshape(h, w, 3).copy()
            # keep the untouched frame: edits can then be redrawn on it instantly
            self.last_raw = (frame.copy(), k, round(t, 3), (w, h), self.pre_filter, it.path)
            if self.effect:
                frame = self.effect(frame, t, w / it.width, k, False)
            self.frame_size = (w, h)
            self._put(frame, k)
        threading.Thread(target=work, daemon=True).start()

    # ---- playback thread
    def _run(self, token, start_pos, box_size):
        k, off, base = self._locate(start_pos)
        while k < len(self.items) and token == self._token:
            it = self.items[k]
            self._play_item(token, k, it, it.start + off, base, box_size)
            base += it.length
            k += 1
            off = 0.0
        if token == self._token:
            self.playing = False
            self.pos = self.duration
            self.events.put("ended")

    def _play_item(self, token, k, it, start, base, box_size):
        speed = self.speed
        w, h = self.fit(it, *box_size)
        self.frame_size = (w, h)
        length = it.end - start
        if length <= 0.02:
            return
        fs = min(it.fps, 30.0 / speed)          # source frames decoded per source second
        rate = fs * speed                        # frames shown per real second
        nf = w * h * 3
        pre = f"{self.pre_filter}," if self.pre_filter else ""
        vproc = subprocess.Popen(
            [engine.FFMPEG, "-hide_banner", "-loglevel", "error", "-ss", f"{start:.3f}",
             "-i", it.path, "-t", f"{length:.3f}", "-an",
             "-vf", f"fps={fs:.4f},{pre}scale={w}:{h}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL,
            creationflags=engine._NO_WINDOW, bufsize=nf * 4)
        self._procs.append(vproc)

        started = threading.Event()
        latency = [0.0]
        if self.audio_on and (it.has_audio or self.audio_hook) and sd is not None:
            threading.Thread(target=self._audio, args=(token, it, start, length, speed,
                                                       started, latency), daemon=True).start()
            started.wait(1.5)
        t0 = time.perf_counter() + latency[0]

        i = 0
        while token == self._token:
            buf = vproc.stdout.read(nf)
            if len(buf) < nf:
                break
            due = t0 + i / rate
            now = time.perf_counter()
            if due > now:
                time.sleep(due - now)
            elif now - due > 2.5 / rate:        # running late: drop this frame
                i += 1
                continue
            src_t = start + i / fs
            frame = np.frombuffer(buf, np.uint8).reshape(h, w, 3)
            if self.effect:
                frame = self.effect(frame.copy(), src_t, w / it.width, k, True)
            if token != self._token:
                break
            self._put(frame, k)
            self.pos = base + (src_t - it.start)
            i += 1
            if self.stop_at is not None and self.pos >= self.stop_at - 1e-3:
                self.pos = self.stop_at
                self.stop_at = None
                self._token += 1          # ends this playback
                self.playing = False
                self.events.put("ended")
                break
        try:
            vproc.kill()
        except Exception:
            pass

    def _audio(self, token, it, start, length, speed, started, latency):
        af = []
        extra = []
        if self.audio_hook:
            extra, fc = self.audio_hook(it, start, length)
            if fc is None:
                started.set()
                return
            af = ["-filter_complex", fc, "-map", "[aout]"]
        elif abs(speed - 1.0) > 1e-3:
            af = ["-af", engine._atempo(speed)]
        aproc = subprocess.Popen(
            [engine.FFMPEG, "-hide_banner", "-loglevel", "error", "-ss", f"{start:.3f}",
             "-i", it.path, *extra, "-t", f"{length:.3f}", "-vn", *af,
             "-f", "s16le", "-ac", "2", "-ar", str(SR), "-"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL,
            creationflags=engine._NO_WINDOW)
        self._procs.append(aproc)
        stream = None
        try:
            stream = sd.RawOutputStream(samplerate=SR, channels=2, dtype="int16", blocksize=1024)
            stream.start()
            latency[0] = float(stream.latency or 0)
            first = True
            while token == self._token:
                data = aproc.stdout.read(4096)
                if not data:
                    break
                vol = 0.0 if Player.monitor_mute else Player.monitor
                if vol < 0.999:          # the editor's listening volume, applied live
                    a = np.frombuffer(data[:len(data) // 2 * 2], np.int16).astype(np.float32) * vol
                    data = a.astype(np.int16).tobytes()
                stream.write(data)
                if first:
                    started.set()
                    first = False
        except Exception:
            pass
        finally:
            started.set()
            try:
                aproc.kill()
            except Exception:
                pass
            if stream is not None:
                try:
                    stream.abort()
                    stream.close()
                except Exception:
                    pass


# ---------------------------------------------------------------- widgets

class Timeline(tk.Canvas):
    """Filmstrip timeline: thumbnails of the video, the parts you keep in amber brackets
    (everything else dimmed), a time ruler and the playhead. It zooms in for exact cuts.
    With editable=True the ends of each range can be dragged."""

    EDGE = 8      # how close (px) the pointer must be to grab a range end
    RULER = 18    # px for the time labels at the top
    PAD = 8

    def __init__(self, master, on_seek, bg, track, accent, text="#7d7d86", shade="#0a0a0c",
                 playhead="#ededef", **kw):
        super().__init__(master, height=96, bg=bg, highlightthickness=0, bd=0, **kw)
        self.on_seek = on_seek
        self.bgc, self.track, self.accent = bg, track, accent
        self.textc, self.shade, self.headc = text, shade, playhead
        self.duration = 1.0
        self.pos = 0.0
        self.ranges = []     # (start, end, colour)
        self.markers = []    # (t, colour)
        self.bounds = []     # times where one clip ends and the next starts (merge)
        self.shade_outside = False   # dim what's not in a range (trim)
        self.editable = False
        self.on_range_change = None   # fn(index, start, end, final)
        self.dragging = False
        self.zoom = 1.0
        self.view = 0.0               # first second shown when zoomed in
        self.thumbs = []              # PIL images, in time order
        self._strip_key = None
        self._strip = None
        self._photo = None
        self._edge = None
        self._resize_job = None
        self.bind("<Configure>", lambda e: self._resized())
        self.bind("<ButtonPress-1>", self._press)
        self.bind("<B1-Motion>", self._drag)
        self.bind("<ButtonRelease-1>", self._release)
        self.bind("<Motion>", self._hover)
        self.bind("<MouseWheel>", self._wheel)
        self.bind("<Button-4>", lambda e: self._wheel(e, 120))
        self.bind("<Button-5>", lambda e: self._wheel(e, -120))

    def _resized(self):
        """While a panel is being dragged bigger or smaller, redraw once it settles
        (rebuilding the filmstrip on every step is what made resizing stutter)."""
        if self._resize_job:
            self.after_cancel(self._resize_job)
        self._resize_job = self.after(60, self._settled)

    def _settled(self):
        self._resize_job = None
        self.redraw()

    # ---- geometry. "main" is the time axis (x, or y when the timeline stands upright),
    # "cross" the other one; the drawing helpers swap them when vertical.
    vertical = False

    def _main_len(self):
        return self.winfo_height() if self.vertical else self.winfo_width()

    def _cross_len(self):
        return self.winfo_width() if self.vertical else self.winfo_height()

    def _ruler(self):
        return 46 if self.vertical else self.RULER

    def _P(self, a, c):
        return (c, a) if self.vertical else (a, c)

    def _rect(self, a0, c0, a1, c1, **kw):
        return self.create_rectangle(*self._P(a0, c0), *self._P(a1, c1), **kw)

    def _line(self, a0, c0, a1, c1, **kw):
        return self.create_line(*self._P(a0, c0), *self._P(a1, c1), **kw)

    def _ev(self, e):
        """The pointer's position along the time axis."""
        return e.y if self.vertical else e.x

    def _span(self):
        return self.duration / self.zoom

    def _x(self, t):
        w = max(1, self._main_len() - 2 * self.PAD)
        return self.PAD + w * ((t - self.view) / self._span() if self.duration else 0)

    def _t(self, x):
        w = max(1, self._main_len() - 2 * self.PAD)
        return min(self.duration, max(0.0, self.view + (x - self.PAD) / w * self._span()))

    def set_vertical(self, v):
        if v != self.vertical:
            self.vertical = v
            self._strip_key = None
            self.configure(height=96 if not v else 200, width=200 if not v else 160)
            self.redraw()

    def set_zoom(self, z, around=None):
        z = min(40.0, max(1.0, z))
        around = self.pos if around is None else around
        frac = (around - self.view) / self._span() if self._span() else 0.5
        self.zoom = z
        self.view = around - frac * self._span()
        self._clamp_view()
        self.redraw()

    def _clamp_view(self):
        self.view = min(max(0.0, self.view), max(0.0, self.duration - self._span()))

    def _follow(self):
        """Keep the playhead in view while playing when zoomed in."""
        if self.zoom > 1 and not (self.view <= self.pos <= self.view + self._span()):
            self.view = self.pos - self._span() * 0.1
            self._clamp_view()

    def _wheel(self, e, delta=None):
        d = delta if delta is not None else e.delta
        if e.state & 0x0004:                      # Ctrl + wheel: zoom around the pointer
            self.set_zoom(self.zoom * (1.25 if d > 0 else 0.8), self._t(self._ev(e)))
        elif self.zoom > 1:                       # wheel: move along
            self.view -= self._span() * 0.15 * (1 if d > 0 else -1)
            self._clamp_view()
            self.redraw()
        if self.on_zoom:
            self.on_zoom(self.zoom)

    on_zoom = None

    def set_thumbs(self, images):
        self.thumbs = list(images)
        self._strip_key = None
        self.redraw()

    # ---- drawing
    def _strip_image(self, length, cross):
        """The filmstrip for the visible span as one PIL image (cached). Pictures stay
        upright: side by side, or stacked when the timeline is vertical."""
        key = (length, cross, round(self.view, 3), round(self.zoom, 3), len(self.thumbs), self.vertical)
        if key == self._strip_key:
            return self._strip
        n = len(self.thumbs)
        size = (cross, length) if self.vertical else (length, cross)
        strip = Image.new("RGB", size, (0, 0, 0))
        if n:
            tw, th = (cross, max(8, int(cross * 9 / 16))) if self.vertical else (max(8, int(cross * 16 / 9)), cross)
            step = th if self.vertical else tw
            a = 0
            while a < length:
                t = self.view + (a + step / 2) / length * self._span()
                i = min(n - 1, max(0, int(t / self.duration * n))) if self.duration else 0
                im = self.thumbs[i]
                if im.size != (tw, th):
                    im = im.resize((tw, th))
                strip.paste(im, (0, a) if self.vertical else (a, 0))
                a += step
        self._strip_key, self._strip = key, strip
        return strip

    def redraw(self):
        self.delete("all")
        L, C = self._main_len(), self._cross_len()
        if L < 30 or C < 30:
            return
        self._follow()
        top, bot = self._ruler(), C - 2
        x0, x1 = self.PAD, L - self.PAD
        # ruler
        span = self._span()
        step = next((s for s in (0.1, 0.2, 0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300, 600)
                     if span / s <= (10 if not self.vertical else max(3, L // 60))), 600)
        t = (int(self.view / step) + 1) * step if self.view % step else self.view
        while t <= self.view + span + 1e-6:
            x = self._x(t)
            m, sec = divmod(t, 60)
            lab = f"{int(m)}:{sec:04.1f}" if step < 1 else f"{int(m)}:{int(sec):02d}"
            if x0 <= x <= x1:
                if self.vertical:
                    self.create_text(top - 8, min(max(x, x0 + 6), x1 - 6), text=lab, anchor="e",
                                     fill=self.textc, font=("Consolas", 8))
                else:
                    self.create_text(min(max(x, x0 + 14), x1 - 14), 2, text=lab, anchor="n",
                                     fill=self.textc, font=("Consolas", 8))
            t += step
        # strip
        sw, sh = int(x1 - x0), int(bot - top)
        if self.thumbs and sw > 4 and sh > 4:
            img = self._strip_image(sw, sh)
            if self.shade_outside and self.ranges:
                mask = Image.new("L", img.size, 170)
                from PIL import ImageDraw
                d = ImageDraw.Draw(mask)
                for a, b, _ in self.ranges:
                    xa, xb = self._x(a) - x0, self._x(b) - x0
                    box = (0, xa, sh, max(xa, xb)) if self.vertical else (xa, 0, max(xa, xb), sh)
                    d.rectangle(box, fill=0)
                rgb = tuple(int(self.shade[i:i + 2], 16) for i in (1, 3, 5))
                img = Image.composite(Image.new("RGB", img.size, rgb), img, mask)
            self._photo = ImageTk.PhotoImage(img)
            self.create_image(*self._P(x0, top), anchor="nw", image=self._photo)
        else:
            self._rect(x0, top, x1, bot, fill=self.track, outline="")
        for t in self.bounds:            # clip boundaries (merge)
            x = self._x(t)
            self._line(x, top, x, bot, fill=self.bgc, width=3)
        # kept parts: amber brackets with a number
        for n, (a, b, col) in enumerate(self.ranges):
            xa, xb = self._x(a), self._x(b)
            if xb < x0 - 10 or xa > x1 + 10:
                continue
            self._rect(xa, top, xb, top + 3, fill=col, outline="")
            self._rect(xa, bot - 3, xb, bot, fill=col, outline="")
            self._rect(xa - 3, top, xa + 5, bot, fill=col, outline="")
            self._rect(xb - 5, top, xb + 3, bot, fill=col, outline="")
            if self.shade_outside and xb - xa > 34:
                self._rect(xa + 9, top + 6, xa + 25, top + 22, fill=col, outline="")
                self.create_text(*self._P(xa + 17, top + 14), text=str(n + 1), fill="#1a1206",
                                 font=("Segoe UI", 8, "bold"))
        for t, col in self.markers:
            x = self._x(t)
            self._rect(x - 3, top, x + 5, bot, fill=col, outline="")
        # playhead
        x = self._x(self.pos)
        if x0 - 2 <= x <= x1 + 2:
            self._line(x, top - 4, x, bot, fill=self.headc, width=2)
            pts = [self._P(x - 6, top - 8), self._P(x + 6, top - 8), self._P(x, top - 1)]
            self.create_polygon(*[v for p in pts for v in p], fill=self.headc, outline="")

    def set(self, pos=None, duration=None):
        if duration is not None:
            new = max(0.01, duration)
            if abs(new - self.duration) > 1e-6:
                self.duration = new
                self.zoom, self.view = 1.0, 0.0
        if pos is not None and not self.dragging:
            self.pos = pos
        self.redraw()

    # ---- interaction
    def _edge_at(self, x):
        if not self.editable:
            return None
        best = None
        for i, (a, b, _) in enumerate(self.ranges):
            for end, t in ((0, a), (1, b)):
                d = abs(self._x(t) - x)
                if d <= self.EDGE and (best is None or d < best[0]):
                    best = (d, i, end)
        return None if best is None else (best[1], best[2])

    def _hover(self, e):
        if not self.dragging:
            arrow = "sb_v_double_arrow" if self.vertical else "sb_h_double_arrow"
            self.configure(cursor=arrow if self._edge_at(self._ev(e)) else "hand2")

    def _move_edge(self, x, final):
        i, end = self._edge
        a, b, col = self.ranges[i]
        t = self._t(x)
        if end == 0:
            a = min(t, b - 0.1)
        else:
            b = max(t, a + 0.1)
        self.ranges[i] = (a, b, col)
        self.pos = a if end == 0 else b
        self.redraw()
        if self.on_range_change:
            self.on_range_change(i, a, b, final)
        self.on_seek(self.pos, False)

    def _press(self, e):
        self.dragging = True
        self._edge = self._edge_at(self._ev(e))
        if self._edge:
            self._move_edge(self._ev(e), False)
            return
        self.pos = self._t(self._ev(e))
        self.redraw()
        self.on_seek(self.pos, False)

    def _drag(self, e):
        if self._edge:
            self._move_edge(self._ev(e), False)
            return
        self.pos = self._t(self._ev(e))
        self.redraw()
        self.on_seek(self.pos, False)

    def _release(self, e):
        self.dragging = False
        if self._edge:
            self._move_edge(self._ev(e), True)
            self._edge = None
            return
        self.on_seek(self._t(self._ev(e)), True)
