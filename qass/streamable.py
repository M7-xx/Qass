"""One-click Streamable sharing.

Streamable has no public upload API, so Qass does what a person would do — the same
approach as Vein: it opens streamable.com in its own Edge window (a separate profile, so you
sign in once and it remembers), hands the file to the page's upload box, then watches for
the new video's link and returns it.
"""
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request
import webbrowser

HOME = "https://streamable.com/"
NOT_VIDEOS = ["login", "signup", "upload", "videos", "settings", "pricing", "documentation",
              "privacy", "terms", "about", "blog", "account", "billing", "dashboard", "recover",
              "reset", "logout", "support", "embed", "api"]


def links_js(all_links: bool) -> str:
    """JS returning streamable.com/<id> links on the page as a JSON string."""
    js = ("(() => { const not = " + json.dumps(NOT_VIDEOS) + "; const out = new Set();"
          " const take = v => { for (const m of String(v || '').matchAll("
          "/https?:\\/\\/(?:www\\.)?streamable\\.com\\/([a-z0-9]{4,12})(?![a-z0-9\\/])/gi))"
          " if (!not.includes(m[1].toLowerCase())) out.add('https://streamable.com/' + m[1]); };"
          " take(location.href);"
          " for (const el of document.querySelectorAll('input,textarea')) take(el.value);")
    if all_links:
        js += (" for (const el of document.querySelectorAll('a[href]')) take(el.href);"
               " take(document.body ? document.body.innerText : '');")
    return js + " return JSON.stringify([...out]); })()"


def app_data_dir() -> str:
    base = os.environ.get("APPDATA") or os.path.expanduser("~/.config")
    path = os.path.join(base, "Qass")
    if not os.path.isdir(path):
        os.makedirs(path, exist_ok=True)
        old = os.path.join(base, "ClipKit", "settings.json")   # carry settings over from ClipKit
        if os.path.isfile(old):
            try:
                shutil.copy2(old, os.path.join(path, "settings.json"))
            except OSError:
                pass
    return path


# Chromium-based browsers (they all support the automation Qass uses).
BROWSERS = {
    "brave": ("Brave", [r"BraveSoftware\Brave-Browser\Application\brave.exe"], ["brave-browser", "brave"]),
    "chrome": ("Google Chrome", [r"Google\Chrome\Application\chrome.exe"], ["google-chrome", "chromium"]),
    "edge": ("Microsoft Edge", [r"Microsoft\Edge\Application\msedge.exe"], ["msedge", "microsoft-edge"]),
    "opera_gx": ("Opera GX", [r"Programs\Opera GX\opera.exe"], []),
    "opera": ("Opera", [r"Programs\Opera\opera.exe"], ["opera"]),
    "vivaldi": ("Vivaldi", [r"Vivaldi\Application\vivaldi.exe"], ["vivaldi"]),
}
FALLBACK_ORDER = ["brave", "chrome", "edge", "opera_gx", "opera", "vivaldi"]


def installed_browsers() -> dict:
    """{key: exe path} for every supported browser found on this PC."""
    found = {}
    roots = [os.environ.get(k) for k in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA")]
    for key, (_, rels, names) in BROWSERS.items():
        for rel in rels:
            for root in roots:
                if root and os.path.isfile(os.path.join(root, rel)):
                    found.setdefault(key, os.path.join(root, rel))
        for n in names:
            if key not in found and shutil.which(n):
                found[key] = shutil.which(n)
    return found


_OTHER_BROWSERS = (("firefox", "Firefox"), ("librewolf", "LibreWolf"), ("waterfox", "Waterfox"),
                   ("zen", "Zen"), ("floorp", "Floorp"), ("arc", "Arc"), ("thebrowser", "Arc"),
                   ("yandex", "Yandex"), ("chromium", "Chromium"), ("iexplore", "Internet Explorer"))


def _default_prog_id():
    if sys.platform != "win32":
        return None
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\Shell"
                            r"\Associations\UrlAssociations\https\UserChoice") as k:
            return winreg.QueryValueEx(k, "ProgId")[0].lower()
    except OSError:
        return None


def default_browser_info():
    """(BROWSERS key or None, name) of the browser set as default in Windows.
    The key is None when that browser can't be used for sharing (e.g. Firefox)."""
    prog = _default_prog_id()
    if not prog:
        return None, None
    key = default_browser_key()
    if key:
        return key, BROWSERS[key][0]
    for needle, name in _OTHER_BROWSERS:
        if needle in prog:
            return None, name
    return None, prog.split(".")[0].replace("url", "").replace("html", "").strip() or prog


def default_browser_key():
    """The user's default web browser (Windows), as a BROWSERS key, or None."""
    prog = _default_prog_id()
    if not prog:
        return None
    for needle, key in (("brave", "brave"), ("chrome", "chrome"), ("msedge", "edge"),
                        ("opera gx", "opera_gx"), ("operagx", "opera_gx"), ("opera", "opera"),
                        ("vivaldi", "vivaldi")):
        if needle in prog:
            return key
    return None


def find_browser(pref="auto"):
    """Returns (key, exe). pref: 'auto' (your default browser) or a BROWSERS key."""
    found = installed_browsers()
    if pref != "auto" and pref in found:
        return pref, found[pref]
    d = default_browser_key()
    if d in found:
        return d, found[d]
    for k in FALLBACK_ORDER:
        if k in found:
            return k, found[k]
    return None, None


def reveal(path):
    path = os.path.normpath(path)
    if sys.platform == "win32":
        subprocess.Popen(["explorer", "/select,", path])
    elif sys.platform == "darwin":
        subprocess.Popen(["open", "-R", path])
    else:
        subprocess.Popen(["xdg-open", os.path.dirname(path)])


class Closed(Exception):
    pass


class _CDP:
    """Minimal Chrome DevTools Protocol client over a websocket."""

    def __init__(self, ws_url):
        import websocket
        self.ws = websocket.create_connection(ws_url, suppress_origin=True, timeout=15)
        self.n = 0

    def call(self, method, **params):
        self.n += 1
        self.ws.send(json.dumps({"id": self.n, "method": method, "params": params}))
        while True:
            msg = json.loads(self.ws.recv())
            if msg.get("id") == self.n:
                if "error" in msg:
                    raise RuntimeError(msg["error"].get("message", "CDP error"))
                return msg.get("result", {})

    def eval(self, expr):
        r = self.call("Runtime.evaluate", expression=expr, returnByValue=True)
        return r.get("result", {}).get("value")

    def close(self):
        try:
            self.ws.close()
        except Exception:
            pass


def _get_json(url, method="GET"):
    req = urllib.request.Request(url, method=method)
    with urllib.request.urlopen(req, timeout=3) as r:
        return json.loads(r.read().decode())


def upload(file, on_status, cancel=None, home=HOME, extra_args=(), give_up=30 * 60,
           browser_pref="auto"):
    """Upload `file`; returns the video link, or None if it couldn't finish.
    on_status(key) is called with: opening, signin, uploading, nobrowser, closed, failed."""
    key, browser = find_browser(browser_pref)
    if not browser:
        webbrowser.open(home)
        reveal(file)
        on_status("nobrowser")
        return None

    profile = os.path.join(app_data_dir(), f"browser-profile-{key}")
    port_file = os.path.join(profile, "DevToolsActivePort")
    on_status("opening")

    port, target = None, None
    if os.path.exists(port_file):                      # Qass's window already open?
        try:
            p = open(port_file).read().split()[0]
            _get_json(f"http://127.0.0.1:{p}/json/version")
            target = _get_json(f"http://127.0.0.1:{p}/json/new?{home}", method="PUT")
            port = p
        except Exception:
            try:
                os.remove(port_file)
            except OSError:
                pass

    if port is None:
        subprocess.Popen([browser, f"--user-data-dir={profile}", "--remote-debugging-port=0",
                          "--no-first-run", "--no-default-browser-check",
                          "--window-size=1150,850", *extra_args, f"--app={home}"])
        deadline = time.time() + 25
        while time.time() < deadline and target is None:
            time.sleep(0.4)
            try:
                port = open(port_file).read().split()[0]
                pages = [t for t in _get_json(f"http://127.0.0.1:{port}/json/list")
                         if t.get("type") == "page"]
                target = pages[0] if pages else None
            except Exception:
                pass
        if target is None:
            on_status("failed")
            return None

    cdp = _CDP(target["webSocketDebuggerUrl"])
    try:
        before, attached = set(), False
        until = time.time() + give_up
        while time.time() < until:
            if cancel is not None and cancel.is_set():
                return None
            time.sleep(1.5)
            href = cdp.eval("location.href") or ""
            on_signin = "streamable.com/login" in href or "streamable.com/signup" in href
            if not attached:
                before |= set(json.loads(cdp.eval(links_js(True)) or "[]"))
                if not on_signin and _attach(cdp, file):
                    attached = True
                    on_status("uploading")
                else:
                    on_status("signin")
                continue
            if on_signin:                                  # signed out mid-way: try again later
                attached = False
                on_status("signin")
                continue
            for link in json.loads(cdp.eval(links_js(False)) or "[]"):
                if link not in before:
                    return link
        return None
    except Exception:
        on_status("closed")                               # the window was closed
        return None
    finally:
        cdp.close()


def _attach(cdp, file):
    """Give the page's file input our video. False while there's no upload box yet."""
    try:
        root = cdp.call("DOM.getDocument", depth=0)["root"]["nodeId"]
        node = cdp.call("DOM.querySelector", nodeId=root, selector="input[type=file]")["nodeId"]
        if not node:
            return False
        cdp.call("DOM.setFileInputFiles", files=[os.path.abspath(file)], nodeId=node)
        return True
    except RuntimeError:
        return False
