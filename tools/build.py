"""Builds Qass with PyInstaller.

    python tools/build.py exe     dist/Qass.exe   one file, for the GitHub download
    python tools/build.py store   dist/Qass/      a folder, for the Microsoft Store package (msix/pack.ps1)

The folder build starts instantly; the single exe unpacks itself first, so it takes a few seconds.
"""
import os
import re
import sys

import PyInstaller.__main__

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)


def version():
    text = open(os.path.join("qass", "__init__.py"), encoding="utf-8").read()
    return re.search(r'__version__ = "(\d+)\.(\d+)\.(\d+)"', text).groups()


def version_file():
    """Windows file properties (right-click > Properties > Details)."""
    a, b, c = version()
    path = os.path.join("build", "version_info.txt")
    os.makedirs("build", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers=({a}, {b}, {c}, 0), prodvers=({a}, {b}, {c}, 0)),
  kids=[StringFileInfo([StringTable('040904B0', [
    StringStruct('CompanyName', 'M7-xx'),
    StringStruct('FileDescription', 'Qass video editor'),
    StringStruct('FileVersion', '{a}.{b}.{c}'),
    StringStruct('InternalName', 'Qass'),
    StringStruct('LegalCopyright', 'Copyright (c) 2026 M7-xx. MIT License.'),
    StringStruct('OriginalFilename', 'Qass.exe'),
    StringStruct('ProductName', 'Qass'),
    StringStruct('ProductVersion', '{a}.{b}.{c}')])]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])])
""")
    return path


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "exe"
    sep = ";" if os.name == "nt" else ":"
    args = ["main.py", "--name", "Qass", "--noconfirm", "--clean", "--windowed",
            "--icon", os.path.join("assets", "qass.ico"),
            "--add-data", f"{os.path.join('assets', 'qass.ico')}{sep}assets",
            "--add-data", f"{os.path.join('assets', 'mark.png')}{sep}assets",
            "--add-data", f"{os.path.join('assets', 'ui')}{sep}{os.path.join('assets', 'ui')}",
            "--version-file", version_file(),
            "--collect-all", "customtkinter", "--collect-all", "imageio_ffmpeg",
            "--collect-all", "tkinterdnd2", "--hidden-import", "sounddevice",
            "--hidden-import", "PIL._tkinter_finder", "--hidden-import", "PIL.ImageTk",
            "--hidden-import", "arabic_reshaper", "--hidden-import", "bidi", "--hidden-import", "bidi.algorithm"]
    try:
        import _sounddevice_data  # noqa: F401  (Windows: the PortAudio DLL)
        args += ["--collect-all", "_sounddevice_data"]
    except ImportError:
        pass
    args.append("--onefile" if mode == "exe" else "--onedir")
    PyInstaller.__main__.run(args)


if __name__ == "__main__":
    main()
