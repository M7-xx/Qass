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

    def __init__(self):
        self.items: list[Item] = []
        self.speed = 1.0
        self.audio_on = True
        self.effect = None          # fn(frame, src_time, scale, item_index, live) -> frame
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
            r = subprocess.run([engine.FFMPEG, "-hide_banner", "-loglevel", "error",
                                "-ss", f"{t:.3f}", "-i", it.path, "-frames:v", "1",
                                "-vf", f"scale={w}:{h}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                               capture_output=True, stdin=subprocess.DEVNULL,
                               creationflags=engine._NO_WINDOW)
            if token != self._token or len(r.stdout) < w * h * 3:
                return
            frame = np.frombuffer(r.stdout[:w * h * 3], np.uint8).reshape(h, w, 3).copy()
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
        vproc = subprocess.Popen(
            [engine.FFMPEG, "-hide_banner", "-loglevel", "error", "-ss", f"{start:.3f}",
             "-i", it.path, "-t", f"{length:.3f}", "-an",
             "-vf", f"fps={fs:.4f},scale={w}:{h}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL,
            creationflags=engine._NO_WINDOW, bufsize=nf * 4)
        self._procs.append(vproc)

        started = threading.Event()
        latency = [0.0]
        if self.audio_on and it.has_audio and sd is not None:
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
        if abs(speed - 1.0) > 1e-3:
            af = ["-af", engine._atempo(speed)]
        aproc = subprocess.Popen(
            [engine.FFMPEG, "-hide_banner", "-loglevel", "error", "-ss", f"{start:.3f}",
             "-i", it.path, "-t", f"{length:.3f}", "-vn", *af,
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
    """Seek bar with coloured ranges (e.g. trims) and markers.
    With editable=True the ends of each range can be dragged."""

    EDGE = 7    # how close (px) the pointer must be to grab a range end

    def __init__(self, master, on_seek, bg, track, accent, **kw):
        super().__init__(master, height=30, bg=bg, highlightthickness=0, bd=0, **kw)
        self.on_seek = on_seek
        self.track, self.accent = track, accent
        self.duration = 1.0
        self.pos = 0.0
        self.ranges = []     # (start, end, colour)
        self.markers = []    # (t, colour)
        self.editable = False
        self.on_range_change = None   # fn(index, start, end, final)
        self.dragging = False
        self._edge = None             # (range index, 0 = start / 1 = end) while dragging an end
        self.bind("<Configure>", lambda e: self.redraw())
        self.bind("<ButtonPress-1>", self._press)
        self.bind("<B1-Motion>", self._drag)
        self.bind("<ButtonRelease-1>", self._release)
        self.bind("<Motion>", self._hover)

    def _x(self, t):
        w = self.winfo_width() - 16
        return 8 + w * (t / self.duration if self.duration else 0)

    def _t(self, x):
        w = max(1, self.winfo_width() - 16)
        return min(self.duration, max(0.0, (x - 8) / w * self.duration))

    def redraw(self):
        self.delete("all")
        y = 15
        x0, x1 = self._x(0), self._x(self.duration)
        self.create_line(x0, y, x1, y, fill=self.track, width=6, capstyle="round")
        for a, b, col in self.ranges:
            self.create_line(self._x(a), y, self._x(b), y, fill=col, width=10)
        self.create_line(x0, y, self._x(self.pos), y, fill=self.accent, width=4, capstyle="round")
        if self.editable:            # grab handles on each end
            for a, b, col in self.ranges:
                for t in (a, b):
                    x = self._x(t)
                    self.create_rectangle(x - 3, 4, x + 3, 26, fill=col, outline="white", width=1)
        for t, col in self.markers:
            x = self._x(t)
            self.create_line(x, 4, x, 26, fill=col, width=2)
        x = self._x(self.pos)
        self.create_oval(x - 7, y - 7, x + 7, y + 7, fill="white", outline="")

    def set(self, pos=None, duration=None):
        if duration is not None:
            self.duration = max(0.01, duration)
        if pos is not None and not self.dragging:
            self.pos = pos
        self.redraw()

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
            self.configure(cursor="sb_h_double_arrow" if self._edge_at(e.x) else "")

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
        self._edge = self._edge_at(e.x)
        if self._edge:
            self._move_edge(e.x, False)
            return
        self.pos = self._t(e.x)
        self.redraw()
        self.on_seek(self.pos, False)

    def _drag(self, e):
        if self._edge:
            self._move_edge(e.x, False)
            return
        self.pos = self._t(e.x)
        self.redraw()
        self.on_seek(self.pos, False)

    def _release(self, e):
        self.dragging = False
        if self._edge:
            self._move_edge(e.x, True)
            self._edge = None
            return
        self.on_seek(self._t(e.x), True)
