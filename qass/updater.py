"""Checks GitHub Releases for a newer version of Qass.

Only the GitHub download checks: the Microsoft Store version is updated by the Store.
Nothing is downloaded or installed automatically. Qass only tells you, and the button
opens the release page in your browser.
"""
import json
import re
import sys
import urllib.request

from . import REPO, __version__

API = f"https://api.github.com/repos/{REPO}/releases/latest"
RELEASES_PAGE = f"https://github.com/{REPO}/releases/latest"


def is_store_build() -> bool:
    """True when running as the Microsoft Store (MSIX) package."""
    return "\\WindowsApps\\" in sys.executable or "/WindowsApps/" in sys.executable


def _parse(v: str):
    return tuple(int(x) for x in re.findall(r"\d+", v)[:3]) or (0,)


def is_newer(tag: str, current: str = __version__) -> bool:
    return _parse(tag) > _parse(current)


def latest(timeout: float = 6.0):
    """Returns (tag, page_url) of the newest release. Raises OSError/ValueError on failure."""
    req = urllib.request.Request(API, headers={"User-Agent": f"Qass/{__version__}",
                                               "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = json.loads(r.read().decode("utf-8"))
    return data["tag_name"], data.get("html_url") or RELEASES_PAGE
