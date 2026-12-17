"""Updates for Qass.

GitHub exe:   checks GitHub Releases, then "Update now" downloads the new Qass.exe,
              checks it against the release's SHA-256, swaps it in and restarts Qass.
Store app:    the Microsoft Store installs updates itself; the button opens Qass's Store
              page so you can get a waiting update right away.
From source:  the button opens the release page.
"""
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.request

from . import REPO, STORE_ID, __version__

API = f"https://api.github.com/repos/{REPO}/releases/latest"
RELEASES_PAGE = f"https://github.com/{REPO}/releases/latest"
STORE_LINK = f"ms-windows-store://pdp/?productid={STORE_ID}"
STORE_WEB = f"https://apps.microsoft.com/detail/{STORE_ID}"
EXE_NAME = "Qass.exe"


def is_store_build() -> bool:
    """True when running as the Microsoft Store (MSIX) package."""
    return "\\WindowsApps\\" in sys.executable or "/WindowsApps/" in sys.executable


def can_self_update() -> bool:
    """Only the one-file exe from GitHub replaces itself."""
    return bool(getattr(sys, "frozen", False)) and not is_store_build() and sys.platform == "win32"


def _parse(v: str):
    return tuple(int(x) for x in re.findall(r"\d+", v)[:3]) or (0,)


def is_newer(tag: str, current: str = __version__) -> bool:
    return _parse(tag) > _parse(current)


def _get(url, timeout):
    req = urllib.request.Request(url, headers={"User-Agent": f"Qass/{__version__}",
                                               "Accept": "application/vnd.github+json"})
    return urllib.request.urlopen(req, timeout=timeout)


def latest(timeout: float = 6.0):
    """Newest release as a dict: tag, page, exe (download url or None), sha (url or None),
    hash (the SHA-256 written in the release notes, or None). Raises OSError/ValueError."""
    import re
    with _get(API, timeout) as r:
        data = json.loads(r.read().decode("utf-8"))
    assets = {a.get("name"): a.get("browser_download_url") for a in data.get("assets", [])}
    # the notes end with: SHA-256 of `Qass.exe`: `<64 hex digits>`
    m = re.search(r"SHA-256 of `?" + re.escape(EXE_NAME) + r"`?:\s*`?([0-9a-fA-F]{64})", data.get("body") or "")
    return {"tag": data["tag_name"], "page": data.get("html_url") or RELEASES_PAGE,
            "exe": assets.get(EXE_NAME), "sha": assets.get(EXE_NAME + ".sha256"),
            "hash": m[1].lower() if m else None}


def download(info, progress=None, cancel=None, timeout: float = 20.0):
    """Download the new exe to a temp file and check its SHA-256. Returns the file path.
    progress(fraction) is called while downloading. Raises ValueError if the check fails."""
    if not info.get("exe") or not (info.get("hash") or info.get("sha")):
        raise ValueError("This release has no Qass.exe to download.")
    expected = info.get("hash")
    if not expected:
        with _get(info["sha"], timeout) as r:
            expected = r.read().decode("ascii", "ignore").split()[0].strip().lower()
    if len(expected) != 64:
        raise ValueError("The release checksum is missing or broken.")
    fd, path = tempfile.mkstemp(prefix="Qass-update-", suffix=".exe")
    h = hashlib.sha256()
    try:
        with os.fdopen(fd, "wb") as f, _get(info["exe"], timeout) as r:
            total = int(r.headers.get("Content-Length") or 0)
            done = 0
            while True:
                if cancel is not None and cancel.is_set():
                    raise InterruptedError
                chunk = r.read(1 << 16)
                if not chunk:
                    break
                f.write(chunk)
                h.update(chunk)
                done += len(chunk)
                if progress and total:
                    progress(done / total)
        if h.hexdigest() != expected:
            raise ValueError("The download didn't match the release checksum, so it wasn't installed.")
        return path
    except BaseException:
        try:
            os.remove(path)
        except OSError:
            pass
        raise


def install_and_restart(new_exe):
    """Start a small script that waits for Qass to close, replaces the exe and opens it again.
    The caller closes Qass right after this returns."""
    target = sys.executable
    # the one-file exe runs as two processes (a small launcher and Python); wait for the launcher,
    # which is the one holding Qass.exe open
    pid = os.getppid() if getattr(sys, "frozen", False) else os.getpid()
    script = os.path.join(tempfile.gettempdir(), f"qass-update-{os.getpid()}.cmd")
    # paths go in through environment variables, so folders with Arabic names work too
    lines = [
        "@echo off",
        "setlocal",
        ":wait",
        f'tasklist /FI "PID eq {pid}" 2>nul | find "{pid}" >nul',
        "if not errorlevel 1 (ping -n 2 127.0.0.1 >nul & goto wait)",
        "set tries=0",
        ":copy",
        'move /y "%QASS_NEW%" "%QASS_TARGET%" >nul 2>&1',
        "if not errorlevel 1 goto run",
        "set /a tries+=1",
        "if %tries% geq 15 goto run",       # still locked: give up and reopen the old version
        "ping -n 2 127.0.0.1 >nul",
        "goto copy",
        ":run",
        'start "" "%QASS_TARGET%"',
        '(goto) 2>nul & del "%~f0"',
    ]
    with open(script, "w", encoding="ascii") as f:
        f.write("\r\n".join(lines) + "\r\n")
    env = dict(os.environ, QASS_NEW=new_exe, QASS_TARGET=target)
    flags = 0x08000000 | 0x00000008   # CREATE_NO_WINDOW | DETACHED_PROCESS
    subprocess.Popen(["cmd.exe", "/c", script], creationflags=flags, close_fds=True,
                     cwd=tempfile.gettempdir(), env=env)


def open_store():
    """Open Qass's page in the Microsoft Store app (or the website if that fails)."""
    try:
        os.startfile(STORE_LINK)          # Windows only
    except Exception:
        import webbrowser
        webbrowser.open(STORE_WEB)
