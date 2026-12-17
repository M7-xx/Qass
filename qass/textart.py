"""Draws the Text tool's caption as a transparent picture (PIL), the same way for the
preview and for the export, so what you see is what you get. Arabic is joined and put
right-to-left before drawing."""
import os
import sys

from PIL import Image, ImageDraw, ImageFilter, ImageFont, features

_FONT_FILES = {
    "win32": ["segoeuib.ttf", "seguisb.ttf", "arialbd.ttf", "tahomabd.ttf"],
    "other": ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
              "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
              "/System/Library/Fonts/Supplemental/Arial Bold.ttf"],
}
_font_path = None
_fonts = {}
_RAQM = features.check("raqm")


def font_path():
    global _font_path
    if _font_path is None:
        if sys.platform == "win32":
            base = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
            paths = [os.path.join(base, f) for f in _FONT_FILES["win32"]]
        else:
            paths = _FONT_FILES["other"]
        _font_path = next((p for p in paths if os.path.exists(p)), "")
    return _font_path


def _font(px):
    px = max(6, int(px))
    if px not in _fonts:
        path = font_path()
        try:
            if _RAQM:
                _fonts[px] = ImageFont.truetype(path, px, layout_engine=ImageFont.Layout.RAQM)
            else:
                _fonts[px] = ImageFont.truetype(path, px, layout_engine=ImageFont.Layout.BASIC)
        except OSError:
            _fonts[px] = ImageFont.load_default(px)
    return _fonts[px]


def _is_rtl(text):
    return any("\u0590" <= ch <= "\u08ff" or "\ufb1d" <= ch <= "\ufefc" for ch in text)


def _shape(line):
    """Arabic letters joined and in visual order when Pillow can't do it itself."""
    if _RAQM or not _is_rtl(line):
        return line
    try:
        import arabic_reshaper
        from bidi.algorithm import get_display
        return get_display(arabic_reshaper.reshape(line))   # marks like shadda are dropped here
    except Exception:
        return line


def _rgb(hexcolor):
    h = hexcolor.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def _wrap(text, fnt, width, kw):
    """Break lines at spaces so none is wider than width (a box you made narrower)."""
    out = []
    for para in text.split("\n"):
        words, line = para.split(" "), ""
        for w in words:
            cand = f"{line} {w}" if line else w
            if line and fnt.getlength(_shape(cand), **kw) > width:
                out.append(line)
                line = w
            else:
                line = cand
        out.append(line)
    return out


def render(text, px, color="#ffffff", style="shadow", wrap=None, box=None):
    """RGBA image of the caption. px: letter size in pixels. style: plain | shadow | box.
    wrap: the widest a line may be, in pixels (None: only your own line breaks).
    box: (width, height) of a text box the caption sits in the middle of (it grows if the
    text needs more room); a boxed style fills the whole box."""
    if box:
        bw, bh = int(box[0]), int(box[1])
        inner = render(text, px, color, "plain" if style == "box" else style,
                       wrap=max(px, bw - px * 0.9))
        if inner is None:
            return None
        W, H = max(bw, inner.width), max(bh, inner.height)
        out = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        if style == "box":
            dark_text = sum(_rgb(color)) < 200
            fill = (255, 255, 255, 225) if dark_text else (0, 0, 0, 160)
            ImageDraw.Draw(out).rounded_rectangle((0, 0, W - 1, H - 1), radius=int(px * 0.3), fill=fill)
        out.alpha_composite(inner, ((W - inner.width) // 2, (H - inner.height) // 2))
        return out
    text = (text or "").strip("\n")
    if not text.strip():
        return None
    fnt = _font(px)
    rtl = _is_rtl(text)
    kw = {"direction": "rtl"} if (_RAQM and rtl) else {}
    raw = _wrap(text, fnt, wrap, kw) if wrap else text.split("\n")
    lines = [_shape(line) for line in raw]
    gap = int(px * 0.22)
    sizes = []
    for line in lines:
        l, t, r, b = fnt.getbbox(line or " ", **kw)
        sizes.append((r - l, b - t, l, t))
    line_h = int(px * 1.18)
    tw = max(s[0] for s in sizes)
    th = line_h * (len(lines) - 1) + max(sizes[-1][1], int(px * 0.8))
    stroke = max(1, int(px * 0.07)) if style == "shadow" else 0
    pad = int(px * 0.45) if style == "box" else int(px * 0.25) + stroke
    W, H = tw + pad * 2, th + pad * 2
    rgb = _rgb(color)
    dark_text = sum(rgb) < 200
    out = Image.new("RGBA", (W, H), (0, 0, 0, 0))

    def draw_text(dr, fill, stroke_fill=None, sw=0, dx=0, dy=0):
        for n, (line, (lw, lh, l, t)) in enumerate(zip(lines, sizes)):
            x = pad + (tw - lw) / 2 - l + dx
            y = pad + n * line_h - fnt.getbbox("Hg", **kw)[1] + dy
            dr.text((x, y), line, font=fnt, fill=fill, stroke_width=sw,
                    stroke_fill=stroke_fill, **kw)

    if style == "box":
        box = (255, 255, 255, 225) if dark_text else (0, 0, 0, 160)
        ImageDraw.Draw(out).rounded_rectangle((0, 0, W - 1, H - 1), radius=int(px * 0.3), fill=box)
    elif style == "shadow":
        sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        off = max(1, int(px * 0.05))
        shade = (255, 255, 255, 150) if dark_text else (0, 0, 0, 170)
        draw_text(ImageDraw.Draw(sh), shade, shade, stroke, off, off)
        sh = sh.filter(ImageFilter.GaussianBlur(max(1, px * 0.06)))
        out.alpha_composite(sh)
    edge = ((255, 255, 255, 255) if dark_text else (0, 0, 0, 255)) if stroke else None
    draw_text(ImageDraw.Draw(out), rgb + (255,), edge, stroke)
    return out
