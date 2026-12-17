"""Qass engine: every video operation, done with FFmpeg (and OpenCV for tracking).

No UI code lives here, so each function can be tested on its own.
"""
import io
import os
import re
import subprocess
import sys
import tempfile
from dataclasses import dataclass

import imageio_ffmpeg
from PIL import Image

FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()
_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0  # hide console popups on Windows

AUDIO_OUT = ["-c:a", "aac", "-b:a", "192k"]
MP4_FLAGS = ["-movflags", "+faststart"]
DISCORD_MB = 9.5  # stays safely under Discord's 10 MB limit


class Cancelled(Exception):
    pass


class FFmpegError(Exception):
    pass


# ---------------------------------------------------------------- export settings

@dataclass
class ExportOptions:
    resolution: int = 0          # 0 = original, else the short side (2160/1440/1080/720/480)
    quality: str = "high"        # high | balanced | small | discord
    encoder: str = "libx264"     # libx264 (CPU) or a GPU encoder from gpu_encoders()

    @property
    def lossless_ok(self) -> bool:
        """True when stream copy (no re-encode) is allowed."""
        return self.resolution == 0 and self.quality == "high"

    def _discord_kbps(self, duration):
        total = DISCORD_MB * 8 * 1000 / max(1.0, duration)
        return max(100, int(total - 96))

    def effective_resolution(self, duration):
        if self.quality == "discord" and self.resolution == 0:
            kbps = self._discord_kbps(duration)  # low bitrates look better at lower sizes
            return 0 if kbps > 2500 else 720 if kbps > 900 else 480
        return self.resolution

    def scale_filter(self, duration):
        r = self.effective_resolution(duration)
        if not r:
            return None
        # short side becomes r (up or down), even dimensions
        return f"scale=w='if(gte(iw,ih),-2,{r})':h='if(gte(iw,ih),{r},-2)':flags=lanczos"

    def video_args(self, duration):
        enc = self.encoder
        q = {"high": 0, "balanced": 1, "small": 2}.get(self.quality, 0)
        if self.quality == "discord":
            k = self._discord_kbps(duration)
            rate = ["-b:v", f"{k}k", "-maxrate", f"{int(k * 1.15)}k", "-bufsize", f"{k}k"]
        if enc == "h264_nvenc":
            base = ["-c:v", enc, "-preset", "p5", "-tune", "hq", "-pix_fmt", "yuv420p"]
            if self.quality == "discord":
                return base + ["-rc", "vbr"] + rate
            return base + ["-rc", "vbr", "-cq", str((19, 24, 29)[q]), "-b:v", "0"]
        if enc == "h264_amf":
            base = ["-c:v", enc, "-quality", "quality", "-pix_fmt", "yuv420p"]
            if self.quality == "discord":
                return base + ["-rc", "vbr_peak"] + rate
            qp = str((20, 25, 30)[q])
            return base + ["-rc", "cqp", "-qp_i", qp, "-qp_p", qp, "-qp_b", qp]
        if enc == "h264_qsv":
            base = ["-c:v", enc, "-preset", "medium"]
            if self.quality == "discord":
                return base + rate
            return base + ["-global_quality", str((20, 25, 30)[q])]
        base = ["-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p"]
        if self.quality == "discord":
            return base + rate
        return base + ["-crf", str((18, 23, 28)[q])]

    def on_cpu(self):
        return ExportOptions(self.resolution, self.quality, "libx264")

    def audio_args(self):
        return ["-c:a", "aac", "-b:a", "96k" if self.quality == "discord" else "192k"]


DEFAULT = ExportOptions()

GPU_NAMES = {"h264_nvenc": "NVIDIA", "h264_amf": "AMD", "h264_qsv": "Intel"}
_gpu_cache = None


def gpu_encoders():
    """GPU H.264 encoders that actually work on this PC (tested with a tiny encode),
    fastest first. Cached; takes a second or two the first time."""
    global _gpu_cache
    if _gpu_cache is None:
        found = []
        for enc in ("h264_nvenc", "h264_amf", "h264_qsv"):
            try:
                r = subprocess.run([FFMPEG, "-hide_banner", "-loglevel", "error", "-f", "lavfi",
                                    "-i", "color=c=black:s=320x240:r=30:d=0.2", "-c:v", enc,
                                    "-f", "null", "-"], capture_output=True, timeout=15,
                                   stdin=subprocess.DEVNULL, creationflags=_NO_WINDOW)
                if r.returncode == 0:
                    found.append(enc)
            except (OSError, subprocess.TimeoutExpired):
                pass
        _gpu_cache = found
    return list(_gpu_cache)


@dataclass
class VideoInfo:
    path: str
    duration: float
    width: int
    height: int
    fps: float
    vcodec: str
    acodec: str | None
    bitrate: int = 0            # overall kb/s from the file header (0 if unknown)
    pix_fmt: str = ""           # e.g. yuv420p
    vprofile: str = ""          # e.g. High
    audio_fmt: str = ""         # e.g. "48000 Hz stereo"

    @property
    def has_audio(self) -> bool:
        return self.acodec is not None

    @property
    def name(self) -> str:
        return os.path.basename(self.path)


def estimate_size(out_dur, width, height, src_kbps, opts, copy=False, audio=True):
    """Rough output size in bytes, for the 'About 12 MB' hint. None if unknown."""
    if out_dur <= 0:
        return None
    if copy and src_kbps:
        kbps = src_kbps
    elif opts.quality == "discord":
        kbps = opts._discord_kbps(out_dur) + (96 if audio else 0)
    else:
        r = opts.effective_resolution(out_dur)
        short = min(width, height) or 1080
        scale = 1.0 if not r else (r / short) ** 2
        factor = {"high": 0.9, "balanced": 0.5, "small": 0.28}.get(opts.quality, 0.9)
        src_video = (src_kbps - 160) if src_kbps > 400 else width * height * 30 * 0.1 / 1000
        kbps = max(150.0, src_video * factor * scale) + (192 if audio else 0)
    return kbps * 1000 / 8 * out_dur


def fmt_size(nbytes):
    if nbytes is None:
        return ""
    mb = nbytes / 1e6
    if mb < 1:
        return f"{max(1, round(nbytes / 1e3))} KB"
    if mb >= 1000:
        return f"{mb / 1000:.1f} GB"
    return f"{mb:.0f} MB" if mb >= 10 else f"{mb:.1f} MB"


def fmt_time(seconds: float) -> str:
    seconds = max(0.0, seconds)
    m, s = divmod(seconds, 60)
    h, m = divmod(int(m), 60)
    return f"{h}:{m:02d}:{s:04.1f}" if h else f"{m}:{s:04.1f}"


_probe_cache = {}


def _file_key(path):
    try:
        st = os.stat(path)
        return (os.path.abspath(path), st.st_size, st.st_mtime)
    except OSError:
        return None


def probe(path: str) -> VideoInfo:
    """File details. Cached per file version, so reopening (theme switch...) is instant."""
    key = _file_key(path)
    if key and key in _probe_cache:
        return _probe_cache[key]
    info = _probe(path)
    if key:
        _probe_cache[key] = info
    return info


def media_duration(path: str) -> float:
    """Length of any audio or video file in seconds (0 if unknown)."""
    r = subprocess.run([FFMPEG, "-hide_banner", "-i", path], capture_output=True,
                       stdin=subprocess.DEVNULL, creationflags=_NO_WINDOW)
    m = re.search(r"Duration: (\d+):(\d+):([\d.]+)", r.stderr.decode("utf-8", "replace"))
    if not m or not re.search(r"Stream #\d+:\d+.*?: Audio:", r.stderr.decode("utf-8", "replace")):
        raise FFmpegError("This file has no sound Qass can read.")
    return int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3])


def _probe(path: str) -> VideoInfo:
    r = subprocess.run([FFMPEG, "-hide_banner", "-i", path], capture_output=True, stdin=subprocess.DEVNULL,
                       creationflags=_NO_WINDOW)
    text = r.stderr.decode("utf-8", "replace")

    m = re.search(r"Duration: (\d+):(\d+):([\d.]+)", text)
    if not m:
        raise FFmpegError("This file doesn't look like a video Qass can read.")
    duration = int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3])

    vline = re.search(r"Stream #\d+:\d+.*?: Video: (\w+)(.*)", text)
    if not vline:
        raise FFmpegError("No video track found in this file.")
    vcodec, rest = vline[1], vline[2]
    size = re.search(r"\b(\d{2,5})x(\d{2,5})\b", rest)
    width, height = (int(size[1]), int(size[2])) if size else (0, 0)
    fps_m = re.search(r"([\d.]+) fps", rest) or re.search(r"([\d.]+) tbr", rest)
    fps = float(fps_m[1]) if fps_m else 30.0

    rot = re.search(r"rotation of (-?[\d.]+) degrees", text)
    if rot and round(abs(float(rot[1]))) % 180 == 90:  # phone videos shot in portrait
        width, height = height, width

    aline = re.search(r"Stream #\d+:\d+.*?: Audio: (\w+)", text)
    br = re.search(r"Duration:.*?bitrate: (\d+) kb/s", text)
    pix = re.match(r"(?: \([^)]*\))*, ([a-z0-9_]+)", rest)
    prof = re.match(r" \(([^)/]*)\)", rest)
    afmt = re.search(r"Stream #\d+:\d+.*?: Audio: \w+.*?(\d+ Hz, [\w.()]+)", text)
    return VideoInfo(path, duration, width, height, fps, vcodec, aline[1] if aline else None,
                     int(br[1]) if br else 0, pix[1] if pix else "", prof[1].strip() if prof else "",
                     afmt[1] if afmt else "")


def grab_frame(path: str, t: float, max_width: int | None = None) -> Image.Image:
    """Return the frame at time t as a PIL image (optionally scaled down)."""
    args = [FFMPEG, "-hide_banner", "-loglevel", "error", "-ss", f"{max(0.0, t):.3f}",
            "-i", path, "-frames:v", "1"]
    if max_width:
        args += ["-vf", f"scale='min({max_width},iw)':-2"]
    args += ["-f", "image2pipe", "-c:v", "ppm", "-"]
    r = subprocess.run(args, capture_output=True, stdin=subprocess.DEVNULL, creationflags=_NO_WINDOW)
    if not r.stdout:
        raise FFmpegError("Couldn't read a frame at that point.")
    return Image.open(io.BytesIO(r.stdout)).convert("RGB")


_strip_cache = {}


def filmstrip(path: str, duration: float, count: int = 24, height: int = 72):
    """count small frames spread over the video, for the timeline. One FFmpeg run. Cached."""
    key = (_file_key(path), count, height)
    if key[0] and key in _strip_cache:
        return list(_strip_cache[key])
    frames = _filmstrip(path, duration, count, height)
    if key[0] and frames:
        _strip_cache[key] = frames
    return list(frames)


def _filmstrip(path, duration, count, height):
    w = int(height * 16 / 9) // 2 * 2
    count = max(1, count)
    rate = count / max(0.1, duration)
    args = [FFMPEG, "-v", "error", "-skip_frame", "nokey", "-i", path, "-an", "-sn",
            "-vf", f"fps={rate:.6f},scale={w}:{height}:force_original_aspect_ratio=increase,crop={w}:{height}",
            "-frames:v", str(count), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    out = subprocess.run(args, capture_output=True, timeout=120, stdin=subprocess.DEVNULL,
                         creationflags=_NO_WINDOW).stdout
    size = w * height * 3
    return [Image.frombytes("RGB", (w, height), out[i:i + size])
            for i in range(0, len(out) - size + 1, size)]


def _err_tail(f):
    f.seek(0)
    lines = f.read().decode("utf-8", "replace").strip().splitlines()
    return "FFmpeg failed:\n" + "\n".join(lines[-3:])


def _run(args, total, on_progress, cancel_event):
    """Run ffmpeg, reporting progress 0..1. Raises Cancelled or FFmpegError."""
    cmd = [FFMPEG, "-hide_banner", "-y", "-nostats", "-progress", "pipe:1", *args]
    errlog = tempfile.TemporaryFile()
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=errlog,
                            stdin=subprocess.DEVNULL, creationflags=_NO_WINDOW)
    try:
        for raw in proc.stdout:
            if cancel_event is not None and cancel_event.is_set():
                proc.kill()
                proc.wait()
                raise Cancelled()
            line = raw.decode(errors="ignore").strip()
            if line.startswith("out_time_us=") and total > 0 and on_progress:
                try:
                    on_progress(min(1.0, int(line.split("=")[1]) / 1e6 / total))
                except ValueError:
                    pass
        proc.wait()
        if proc.returncode != 0:
            raise FFmpegError(_err_tail(errlog))
        if on_progress:
            on_progress(1.0)
    finally:
        errlog.close()


def _vf(*filters):
    chain = ",".join(f for f in filters if f)
    return ["-vf", chain] if chain else []


# ---------------------------------------------------------------- operations

def trim(src, dst, start, end, precise=True, opts=DEFAULT, on_progress=None, cancel=None):
    length = max(0.05, end - start)
    if precise or not opts.lossless_ok:
        codec = _vf(opts.scale_filter(length)) + opts.video_args(length) + opts.audio_args()
    else:  # instant, but cuts land on the nearest keyframe
        codec = ["-c", "copy", "-avoid_negative_ts", "make_zero"]
    args = ["-ss", f"{start:.3f}", "-i", src, "-t", f"{length:.3f}",
            "-map", "0:v:0", "-map", "0:a?", *codec, *MP4_FLAGS, dst]
    _run(args, length, on_progress, cancel)


def trim_segments(src, dst, segments, has_audio, opts=DEFAULT, on_progress=None, cancel=None):
    """Keep several parts of one video and join them, in order, into one file."""
    if len(segments) == 1:
        a, b = segments[0]
        return trim(src, dst, a, b, True, opts, on_progress, cancel)
    total = sum(b - a for a, b in segments)
    parts, pairs = [], ""
    for i, (a, b) in enumerate(segments):
        parts.append(f"[0:v]trim=start={a:.3f}:end={b:.3f},setpts=PTS-STARTPTS[v{i}]")
        pairs += f"[v{i}]"
        if has_audio:
            parts.append(f"[0:a]atrim=start={a:.3f}:end={b:.3f},asetpts=PTS-STARTPTS[a{i}]")
            pairs += f"[a{i}]"
    n = len(segments)
    parts.append(f"{pairs}concat=n={n}:v=1:a={1 if has_audio else 0}[v]" + ("[a]" if has_audio else ""))
    last = "v"
    scale = opts.scale_filter(total)
    if scale:
        parts.append(f"[v]{scale}[vs]")
        last = "vs"
    end = max(b for _, b in segments)
    args = ["-t", f"{end + 0.5:.3f}", "-i", src, "-filter_complex", ";".join(parts),
            "-map", f"[{last}]"]
    if has_audio:
        args += ["-map", "[a]", *opts.audio_args()]
    args += [*opts.video_args(total), *MP4_FLAGS, dst]
    _run(args, total, on_progress, cancel)


def remove_audio(src, dst, duration, opts=DEFAULT, on_progress=None, cancel=None):
    if opts.lossless_ok:
        codec = ["-c", "copy"]
    else:
        codec = _vf(opts.scale_filter(duration)) + opts.video_args(duration)
    _run(["-i", src, "-map", "0:v:0", *codec, "-an", *MP4_FLAGS, dst],
         duration, on_progress, cancel)


def extract_audio(src, dst, duration, bitrate=192, on_progress=None, cancel=None):
    if dst.lower().endswith(".wav"):
        codec = ["-c:a", "pcm_s16le"]
    else:
        codec = ["-c:a", "libmp3lame", "-b:a", f"{bitrate}k"]
    _run(["-i", src, "-vn", "-map", "0:a:0", *codec, dst], duration, on_progress, cancel)


def transform_filter(rotate=0, hflip=False, vflip=False):
    """FFmpeg filters for a clockwise rotation (0/90/180/270) then mirror flips."""
    f = {90: ["transpose=1"], 180: ["hflip", "vflip"], 270: ["transpose=2"]}.get(rotate % 360, [])
    if hflip:
        f.append("hflip")
    if vflip:
        f.append("vflip")
    return ",".join(f) or None


def crop(src, dst, box, duration, has_audio=True, opts=DEFAULT, on_progress=None, cancel=None,
         transform=None):
    """Rotate/flip (transform filters), then crop to box = (x, y, w, h) in those pixels.
    box None keeps the whole picture."""
    filters = [transform]
    if box is not None:
        x, y, w, h = (max(0, int(round(v))) for v in box)
        w, h = max(2, w - w % 2), max(2, h - h % 2)
        x, y = x - x % 2, y - y % 2
        filters.append(f"crop={w}:{h}:{x}:{y}")
    audio = ["-map", "0:a:0?", *opts.audio_args()] if has_audio else ["-an"]
    _run(["-i", src, "-map", "0:v:0", *_vf(*filters, opts.scale_filter(duration)),
          *opts.video_args(duration), *audio, *MP4_FLAGS, dst], duration, on_progress, cancel)


def _atempo(factor):
    parts = []
    while factor > 2.0:
        parts.append(2.0)
        factor /= 2.0
    while factor < 0.5:
        parts.append(0.5)
        factor /= 0.5
    parts.append(factor)
    return ",".join(f"atempo={p:.4f}" for p in parts)


def change_speed(src, dst, duration, factor, keep_audio=True, has_audio=True,
                 opts=DEFAULT, on_progress=None, cancel=None, reverse=False, frame_size=None, fps=30.0):
    if reverse:
        return reverse_video(src, dst, duration, factor, keep_audio and has_audio, opts,
                             on_progress, cancel, frame_size, fps)
    out_len = duration / factor
    args = ["-i", src, *_vf(f"setpts=PTS/{factor}", opts.scale_filter(out_len)),
            *opts.video_args(out_len)]
    if keep_audio and has_audio:
        args += ["-af", _atempo(factor), *opts.audio_args()]
    else:
        args += ["-an"]
    _run([*args, *MP4_FLAGS, dst], out_len, on_progress, cancel)


def _effect_chain(mode, strength, w, h):
    if mode == "pixelate":
        block = max(2, int(strength / 2))   # strength 5..60 -> blocks of 2..30 px
        return (f"scale={max(1, w // block)}:{max(1, h // block)},"
                f"scale={w}:{h}:flags=neighbor")
    return f"gblur=sigma={strength}:steps=3"


def blur(src, dst, boxes, duration, strength=25, start=None, end=None, mode="blur",
         opts=DEFAULT, on_progress=None, cancel=None):
    """Static areas. boxes: list of (x, y, w, h[, t]) in video pixels."""
    if not boxes:
        raise FFmpegError("Draw at least one area to blur.")
    enable = ""
    if start is not None and end is not None:
        enable = f":enable='between(t,{start:.3f},{end:.3f})'"
    n = len(boxes)
    parts = [f"[0:v]split={n + 1}[base]" + "".join(f"[c{i}]" for i in range(n))]
    last = "base"
    for i, b in enumerate(boxes):
        x, y = int(b[0]) // 2 * 2, int(b[1]) // 2 * 2
        w, h = max(2, int(b[2]) // 2 * 2), max(2, int(b[3]) // 2 * 2)
        parts.append(f"[c{i}]crop={w}:{h}:{x}:{y},{_effect_chain(mode, strength, w, h)}[b{i}]")
        parts.append(f"[{last}][b{i}]overlay={x}:{y}{enable}[v{i}]")
        last = f"v{i}"
    scale = opts.scale_filter(duration)
    if scale:
        parts.append(f"[{last}]{scale}[out]")
        last = "out"
    args = ["-i", src, "-filter_complex", ";".join(parts), "-map", f"[{last}]",
            "-map", "0:a?", *opts.video_args(duration), *opts.audio_args(), *MP4_FLAGS, dst]
    _run(args, duration, on_progress, cancel)


def _make_tracker():
    import cv2
    for maker in ("TrackerCSRT_create", "TrackerKCF_create", "TrackerMIL_create"):
        if hasattr(cv2, maker):
            return getattr(cv2, maker)()
        if hasattr(cv2, "legacy") and hasattr(cv2.legacy, maker):
            return getattr(cv2.legacy, maker)()
    raise FFmpegError("Tracking isn't available (OpenCV is missing).")


def blur_tracked(src, dst, boxes, info, frame_size, strength=25, start=None, end=None,
                 mode="blur", opts=DEFAULT, on_progress=None, cancel=None):
    """Areas that follow a moving object. boxes: (x, y, w, h, t) where t is the moment
    the box was drawn — tracking starts there and follows the object forward."""
    import cv2
    import numpy as np

    if not boxes:
        raise FFmpegError("Draw at least one area to blur.")
    W, H = frame_size
    fps = info.fps if 1 <= info.fps <= 120 else 30.0
    total_frames = max(1, int(info.duration * fps))
    small = min(1.0, 640 / W)                       # track on a small copy: much faster
    fsize = W * H * 3

    dec = subprocess.Popen([FFMPEG, "-hide_banner", "-loglevel", "error", "-i", src,
                            "-vf", f"fps={fps:.4f}", "-f", "rawvideo", "-pix_fmt", "bgr24", "-"],
                           stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                           stdin=subprocess.DEVNULL, creationflags=_NO_WINDOW)
    errlog = tempfile.TemporaryFile()
    enc = subprocess.Popen([FFMPEG, "-hide_banner", "-y", "-loglevel", "error",
                            "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}",
                            "-r", f"{fps:.4f}", "-i", "-", "-i", src,
                            "-map", "0:v", "-map", "1:a?",
                            *_vf(opts.scale_filter(info.duration)),
                            *opts.video_args(info.duration), *opts.audio_args(),
                            "-shortest", *MP4_FLAGS, dst],
                           stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=errlog,
                           creationflags=_NO_WINDOW)
    trackers = [None] * len(boxes)
    current = [list(map(float, b[:4])) for b in boxes]
    i = 0
    try:
        while True:
            if cancel is not None and cancel.is_set():
                raise Cancelled()
            buf = dec.stdout.read(fsize)
            if len(buf) < fsize:
                break
            frame = np.frombuffer(buf, np.uint8).reshape(H, W, 3).copy()
            t = i / fps
            lite = cv2.resize(frame, None, fx=small, fy=small) if small < 1 else frame
            active = start is None or (start <= t <= end)
            for k, b in enumerate(boxes):
                if t + 0.5 / fps < b[4]:
                    continue                          # object not marked yet
                if trackers[k] is None:
                    trackers[k] = _make_tracker()
                    x, y, w, h = current[k]
                    trackers[k].init(lite, tuple(int(v * small) for v in (x, y, w, h)))
                else:
                    ok, r = trackers[k].update(lite)
                    if ok:
                        cx = (r[0] + r[2] / 2) / small    # keep the original box size,
                        cy = (r[1] + r[3] / 2) / small    # follow the centre
                        current[k][0] = cx - current[k][2] / 2
                        current[k][1] = cy - current[k][3] / 2
                if active:
                    x, y, w, h = current[k]   # 12% padding hides small tracking drift
                    _apply_effect(frame, (x - w * .12, y - h * .12, w * 1.24, h * 1.24),
                                  mode, strength)
            enc.stdin.write(frame.tobytes())
            i += 1
            if on_progress and i % 5 == 0:
                on_progress(min(0.99, i / total_frames))
        enc.stdin.close()
        enc.wait()
        if enc.returncode != 0:
            raise FFmpegError(_err_tail(errlog))
        if on_progress:
            on_progress(1.0)
    except (Cancelled, BrokenPipeError, OSError) as ex:
        for p in (dec, enc):
            p.kill()
        if isinstance(ex, Cancelled):
            raise
        raise FFmpegError(_err_tail(errlog))
    finally:
        dec.kill()
        errlog.close()


def _apply_effect(frame, box, mode, strength):
    import cv2
    H, W = frame.shape[:2]
    x, y, w, h = box
    x1, y1 = max(0, int(x)), max(0, int(y))
    x2, y2 = min(W, int(x + w)), min(H, int(y + h))
    if x2 - x1 < 2 or y2 - y1 < 2:
        return
    roi = frame[y1:y2, x1:x2]
    if mode == "pixelate":
        block = max(2, int(strength / 2))
        tiny = cv2.resize(roi, (max(1, (x2 - x1) // block), max(1, (y2 - y1) // block)),
                          interpolation=cv2.INTER_LINEAR)
        frame[y1:y2, x1:x2] = cv2.resize(tiny, (x2 - x1, y2 - y1), interpolation=cv2.INTER_NEAREST)
    else:
        frame[y1:y2, x1:x2] = cv2.GaussianBlur(roi, (0, 0), strength)


def same_format(infos):
    """True when clips can be joined without re-encoding: everything that has to match
    in the stream itself (codec, size, frame rate, pixel format, profile, audio format)."""
    def key(i):
        return (i.vcodec, i.width, i.height, round(i.fps), i.pix_fmt, i.vprofile,
                i.acodec, i.audio_fmt, os.path.splitext(i.path)[1].lower())
    a = key(infos[0])
    return all(key(i) == a for i in infos)


def merge(infos, dst, opts=DEFAULT, on_progress=None, cancel=None):
    """Join clips in order. Uses a lossless instant join when all clips match,
    otherwise re-encodes everything to the first clip's size."""
    if len(infos) < 2:
        raise FFmpegError("Add at least two clips to merge.")
    total = sum(i.duration for i in infos)

    if opts.lossless_ok and same_format(infos):
        fd, listfile = tempfile.mkstemp(suffix=".txt")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                for i in infos:
                    safe = os.path.abspath(i.path).replace("'", "'\\''")
                    f.write(f"file '{safe}'\n")
            _run(["-f", "concat", "-safe", "0", "-i", listfile, "-c", "copy", *MP4_FLAGS, dst],
                 total, on_progress, cancel)
            return
        except FFmpegError:
            pass  # fall through to the re-encode path
        finally:
            os.remove(listfile)

    W, H = infos[0].width, infos[0].height
    r = opts.effective_resolution(total)
    if r and min(W, H) != r:                     # apply the resolution setting
        k = r / min(W, H)
        W, H = int(W * k), int(H * k)
    W, H = W // 2 * 2, H // 2 * 2
    fps = infos[0].fps if 1 <= infos[0].fps <= 120 else 30
    inputs, chains, pairs = [], [], ""
    extra = len(infos)  # index of the next generated silent-audio input
    for info in infos:
        inputs += ["-i", info.path]
    for i, info in enumerate(infos):
        chains.append(f"[{i}:v]scale={W}:{H}:force_original_aspect_ratio=decrease,"
                      f"pad={W}:{H}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps={fps:.3f},"
                      f"format=yuv420p[v{i}]")
        if info.has_audio:
            a_src = f"{i}:a:0"
        else:  # silent track so every clip has audio
            inputs += ["-f", "lavfi", "-t", f"{info.duration:.3f}",
                       "-i", "anullsrc=r=48000:cl=stereo"]
            a_src = f"{extra}:a"
            extra += 1
        chains.append(f"[{a_src}]aresample=48000,aformat=channel_layouts=stereo[a{i}]")
        pairs += f"[v{i}][a{i}]"
    chains.append(f"{pairs}concat=n={len(infos)}:v=1:a=1[v][a]")
    _run([*inputs, "-filter_complex", ";".join(chains), "-map", "[v]", "-map", "[a]",
          *opts.video_args(total), *opts.audio_args(), *MP4_FLAGS, dst],
         total, on_progress, cancel)


# ---------------------------------------------------------------- reverse, GIF, audio, text

def reverse_video(src, dst, duration, factor=1.0, keep_audio=True, opts=DEFAULT,
                  on_progress=None, cancel=None, frame_size=None, fps=30.0):
    """Play backwards (optionally at another speed). FFmpeg's reverse filter keeps every
    frame in memory, so the video is reversed in short pieces that are joined last-first."""
    W, H = frame_size or (1920, 1080)
    fps = fps if 1 <= fps <= 240 else 30.0
    frame_bytes = W * H * 1.5
    piece = max(0.5, min(4.0, 500e6 / (frame_bytes * fps)))     # about 500 MB of frames each
    n = max(1, int(-(-duration // piece)))
    piece = duration / n
    out_piece = piece / factor
    tmpdir = tempfile.mkdtemp(prefix="qass_rev_")
    try:
        files = []
        for i in range(n):
            a = i * piece
            part = os.path.join(tmpdir, f"p{i:04d}.mp4")
            vf = _vf("reverse", f"setpts=PTS/{factor}" if factor != 1 else None,
                     opts.scale_filter(duration / factor))
            args = ["-ss", f"{a:.3f}", "-t", f"{piece:.3f}", "-i", src, "-map", "0:v:0", *vf,
                    *opts.video_args(duration / factor), "-r", f"{fps:.3f}"]
            if keep_audio:
                af = "areverse" + ("," + _atempo(factor) if factor != 1 else "")
                args += ["-map", "0:a:0?", "-af", af, *opts.audio_args(), "-ar", "48000", "-ac", "2"]
            else:
                args += ["-an"]
            prog = (lambda f, i=i: on_progress((i + f) / n * 0.95)) if on_progress else None
            _run([*args, "-t", f"{out_piece:.3f}", part], out_piece, prog, cancel)
            files.append(part)
        listfile = os.path.join(tmpdir, "list.txt")
        with open(listfile, "w", encoding="utf-8") as f:
            for part in reversed(files):
                f.write(f"file '{part}'\n")
        _run(["-f", "concat", "-safe", "0", "-i", listfile, "-c", "copy", *MP4_FLAGS, dst],
             duration / factor, None, cancel)
        if on_progress:
            on_progress(1.0)
    finally:
        import shutil
        shutil.rmtree(tmpdir, ignore_errors=True)


GIF_FPS = 15


def gif_width(width, height, resolution=0):
    """GIFs get big fast: the short side is the chosen resolution, at most 480 px."""
    short = min(width, height) or 360
    target = min(resolution or 360, 480, short)
    k = target / short
    return max(2, int(width * k) // 2 * 2)


def to_gif(src, dst, duration, width, on_progress=None, cancel=None):
    """Convert a video to an animated GIF with its own colour palette (sharp, small)."""
    vf = (f"fps={GIF_FPS},scale={width}:-2:flags=lanczos,split[a][b];"
          f"[a]palettegen=max_colors=128:stats_mode=diff[p];[b][p]paletteuse=dither=bayer:bayer_scale=3")
    _run(["-i", src, "-an", "-filter_complex", vf, "-loop", "0", dst], duration, on_progress, cancel)


def gif_size(duration, width, height, resolution=0):
    w = gif_width(width, height, resolution)
    h = w * height / max(1, width)
    return w * h * GIF_FPS * duration * 0.4


def audio_gain_expr(volume=1.0, fade_in=0.0, fade_out=0.0, duration=0.0, offset=0.0):
    """FFmpeg volume expression: a level plus fades at the start and the end.
    offset: where t=0 is in the video (the preview starts mid-way)."""
    parts = [f"{volume:.3f}"]
    if fade_in > 0:
        parts.append(f"min(1,(t+{offset:.3f})/{fade_in:.3f})")
    if fade_out > 0:
        parts.append(f"min(1,max(0,({duration:.3f}-(t+{offset:.3f}))/{fade_out:.3f}))")
    return "*".join(parts)


def audio_mix_args(volume, fade_in, fade_out, duration, music=None, music_vol=0.5,
                   has_audio=True, offset=0.0, music_len=0.0):
    """(extra inputs, filter_complex) for the sound of the Audio tool. The video's own
    input is 0; music (looped) is input 1. Output label [aout]."""
    gain = audio_gain_expr(volume, fade_in, fade_out, duration, offset)
    inputs, parts = [], []
    if has_audio:
        parts.append(f"[0:a]aresample=48000,aformat=channel_layouts=stereo,"
                     f"volume='{gain}':eval=frame[va]")
    if music:
        start = (offset % music_len) if music_len > 0 else 0.0
        inputs = ["-stream_loop", "-1", "-ss", f"{start:.3f}", "-i", music]
        mgain = audio_gain_expr(music_vol, fade_in, fade_out, duration, offset)
        parts.append(f"[1:a]aresample=48000,aformat=channel_layouts=stereo,"
                     f"volume='{mgain}':eval=frame[ma]")
    if has_audio and music:
        parts.append("[va][ma]amix=inputs=2:duration=first:normalize=0[aout]")
    elif music:
        parts[-1] = parts[-1].replace("[ma]", "[aout]")
    elif has_audio:
        parts[-1] = parts[-1].replace("[va]", "[aout]")
    else:
        return inputs, None
    return inputs, ";".join(parts)


def adjust_audio(src, dst, duration, volume=1.0, fade_in=0.0, fade_out=0.0, music=None,
                 music_vol=0.5, has_audio=True, opts=DEFAULT, on_progress=None, cancel=None):
    """Change the volume, fade in/out and/or mix in music. The picture is copied as-is
    when the export settings allow it (Original + High), so this is quick."""
    music_len = media_duration(music) if music else 0.0
    inputs, fc = audio_mix_args(volume, fade_in, fade_out, duration, music, music_vol,
                                has_audio, 0.0, music_len)
    if opts.lossless_ok:
        video = ["-c:v", "copy"]
    else:
        video = _vf(opts.scale_filter(duration)) + opts.video_args(duration)
    args = ["-i", src, *inputs, "-map", "0:v:0"]
    if fc:
        args += ["-filter_complex", fc, "-map", "[aout]", *opts.audio_args()]
    else:
        args += ["-an"]
    args += [*video, "-t", f"{duration:.3f}", *MP4_FLAGS, dst]
    _run(args, duration, on_progress, cancel)


def overlay_image(src, dst, png, x, y, duration, start=None, end=None, has_audio=True,
                  opts=DEFAULT, on_progress=None, cancel=None):
    """Put a transparent picture (rendered text) on the video at x, y, optionally only
    between start and end."""
    enable = ""
    if start is not None and end is not None:
        enable = f":enable='between(t,{start:.3f},{end:.3f})'"
    fc = f"[0:v][1:v]overlay={int(x)}:{int(y)}{enable}[v]"
    scale = opts.scale_filter(duration)
    if scale:
        fc += f";[v]{scale}[vs]"
    out = "[vs]" if scale else "[v]"
    audio = ["-map", "0:a:0?", *opts.audio_args()] if has_audio else ["-an"]
    _run(["-i", src, "-loop", "1", "-i", png, "-filter_complex", fc, "-map", out, *audio,
          *opts.video_args(duration), "-t", f"{duration:.3f}", *MP4_FLAGS, dst],
         duration, on_progress, cancel)
