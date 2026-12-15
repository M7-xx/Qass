<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/media/logo-dark.png">
    <img src="docs/media/logo-light.png" alt="Qass" width="420">
  </picture>
</p>

<h3 align="center">The quick video editor for clips you actually share.</h3>

<p align="center">
  Cut the best part, join a few clips, hide a name, make it fit Discord.<br>
  See every change while it plays, then export once. Free and open source.
</p>

<p align="center">
  <a href="https://github.com/M7-xx/Qass/releases/latest/download/Qass.exe"><img src="https://img.shields.io/badge/Download%20for%20Windows-4F8CFF?style=for-the-badge&logo=windows&logoColor=white" alt="Download for Windows"></a>
</p>

<p align="center">
  <img src="https://img.shields.io/github/v/release/M7-xx/Qass?style=flat-square&color=4F8CFF&label=version" alt="Latest version">
  <img src="https://img.shields.io/badge/Windows-10%20%7C%2011-5B5650?style=flat-square" alt="Windows 10 and 11">
  <img src="https://img.shields.io/badge/license-MIT-5B5650?style=flat-square" alt="License: MIT">
  <img src="https://img.shields.io/badge/made%20with-AI-857F78?style=flat-square" alt="Made with AI">
  <img src="https://img.shields.io/badge/made%20with%20%E2%9D%A4%EF%B8%8F%20by-M7--xx-22201D?style=flat-square" alt="Made with love by M7-xx">
</p>

<p align="center">
  <b>English</b> · <a href="docs/README.ar.md">العربية</a>
</p>

<p align="center">
  <img src="docs/media/demo.gif" alt="Marking two trims while the clip plays, then pixelating a player's name that follows the car" width="860">
</p>

## Five tools, nothing else

<table>
  <tr>
    <td align="center" width="20%"><b>Merge</b><br><sub>Join clips. Drag them into order.</sub></td>
    <td align="center" width="20%"><b>Trim</b><br><sub>Keep one part, or ten.</sub></td>
    <td align="center" width="20%"><b>Speed</b><br><sub>0.25× to 4×, voices stay natural.</sub></td>
    <td align="center" width="20%"><b>Audio</b><br><sub>Mute it, or save the sound as MP3.</sub></td>
    <td align="center" width="20%"><b>Blur</b><br><sub>Blur or pixelate, even on things that move.</sub></td>
  </tr>
</table>

Turn off the ones you don't use, and drag the rest into the order you like.

## Why Qass

**You see it before you save it.** Every tool has a player with sound, and your edit is applied while it plays: the new speed, the muted audio, the blur.

**Tools chain together.** Merge three clips, press **Continue in… → Trim**, keep the best part, then **Continue in… → Blur** and hide a gamertag. Nothing is saved until you export.

**Trimming works the way you watch.** Play the clip and press <kbd>I</kbd> where a moment starts and <kbd>O</kbd> where it ends. Do it as many times as you like, drag the ends on the timeline to fix them, then join everything or save each part on its own.

**Blur that keeps up.** Draw a box over a name or a face, turn on *Follow moving object*, and it stays on it.

**Fast on your PC.** Exports use your NVIDIA, AMD or Intel graphics card. If the card can't handle a job, Qass finishes it on the CPU by itself.

**Made for sharing.** A Discord preset that stays under 10 MB, and a **Share to Streamable** button that uploads the video and puts the link on your clipboard.

## Screenshots

<table>
  <tr>
    <td width="50%"><img src="docs/media/trim.png" alt="Two trims on the timeline"><p align="center"><sub><b>Trim</b> · two parts marked, ready to join</sub></p></td>
    <td width="50%"><img src="docs/media/blur.png" alt="Pixelating a name"><p align="center"><sub><b>Blur</b> · the name is pixelated and follows the car</sub></p></td>
  </tr>
  <tr>
    <td width="50%"><img src="docs/media/merge.png" alt="Three clips in a list"><p align="center"><sub><b>Merge</b> · matching clips join with no quality loss</sub></p></td>
    <td width="50%"><img src="docs/media/speed.png" alt="Speed options"><p align="center"><sub><b>Speed</b> · preview plays at the new speed</sub></p></td>
  </tr>
</table>

## Get it

1. Download **[Qass.exe](https://github.com/M7-xx/Qass/releases/latest/download/Qass.exe)**, or pick a version on the [releases page](https://github.com/M7-xx/Qass/releases).
2. Run it. Nothing to install. The first start takes a few seconds.
3. Drop a video on the window, or click the empty player to open one.

Windows may say the publisher is unknown, because the exe isn't signed. Choose **More info**, then **Run anyway**.

Needs Windows 10 or 11, 64-bit.

## Keyboard

| Keys | Does |
|---|---|
| <kbd>Space</kbd> | Play / pause |
| <kbd>←</kbd> <kbd>→</kbd> | Back / forward 1 second (hold <kbd>Shift</kbd> for 5) |
| <kbd>,</kbd> <kbd>.</kbd> | Previous / next frame |
| <kbd>Home</kbd> <kbd>End</kbd> | Start / end of the video |
| <kbd>I</kbd> <kbd>O</kbd> | Start here / End here (Trim and Blur) |
| <kbd>Ctrl</kbd> <kbd>Z</kbd> | Undo |
| <kbd>Ctrl</kbd> <kbd>O</kbd> | Open a video |
| <kbd>Ctrl</kbd> <kbd>E</kbd> | Export |

## Everything it does

<details>
<summary><b>Merge</b></summary>

- Add clips with the button, or drop several on the window at once. Each one gets a thumbnail.
- Drag a clip by its handle to move it. <kbd>Ctrl</kbd> <kbd>Z</kbd> brings back one you removed.
- Clips with the same format are joined instantly, with no quality loss. Different sizes are scaled to the first clip and centred.
- The preview plays all the clips back to back.

</details>

<details>
<summary><b>Trim</b></summary>

- Mark parts with *Start here* / *End here* or <kbd>I</kbd> / <kbd>O</kbd>, while the video plays or paused.
- Drag the ends of a part on the timeline to fine-tune it.
- ▶ on a part plays only that part. *Preview trims* plays all of them back to back.
- With more than one part, Qass asks whether to join them into one video or save each part as its own file.

</details>

<details>
<summary><b>Speed</b></summary>

- 0.25×, 0.5×, 0.75×, 1.25×, 1.5×, 2× or 4×.
- Voices keep their natural pitch. You can also drop the sound.
- The preview plays at the speed you picked.

</details>

<details>
<summary><b>Audio</b></summary>

- Remove the sound from a video. With *Original* and *High* settings this is instant and lossless.
- Or save only the sound, as MP3 (128, 192 or 320 kbps) or WAV.

</details>

<details>
<summary><b>Blur</b></summary>

- Draw as many areas as you need. Drag inside one to move it, drag a corner to resize it, right-click to remove it.
- Blur or pixelate, with a strength slider.
- The whole video, or only between *Start here* and *End here*.
- *Follow moving object* tracks what's in the box from the frame where you drew it.

</details>

<details>
<summary><b>Export and sharing</b></summary>

- Size: original, 1080p, 720p or 480p. Quality: High, Balanced, Small file, or Discord (stays under 10 MB).
- Shows roughly how big the file will be, and remembers the folder you last saved to.
- Uses NVIDIA (NVENC), AMD (AMF) or Intel (Quick Sync) when available. *CPU only* is there if you want it.
- **Share to Streamable** opens Streamable in your default browser (Brave, Chrome, Edge, Opera or Vivaldi), uploads the file and copies the link. You sign in once. It can also share every export automatically.

</details>

<details>
<summary><b>The app</b></summary>

- Drag and drop anywhere on the window.
- English and Arabic. In Arabic the whole window reads right to left.
- Remembers its size and position, your tools, their order and your export settings.
- Tells you when a new version is out (GitHub version; the Store keeps the Store version up to date).

</details>

## Privacy

Qass has no account, no telemetry and no analytics. Your videos stay on your PC unless you press **Share to Streamable**.

The only other time it goes online is the update check, which asks GitHub for the latest version number. You can turn it off in **Settings → About**.

Settings are kept in `%APPDATA%\Qass`. Found a security problem? Please report it privately, as described in [SECURITY.md](SECURITY.md).

## FAQ

<details>
<summary><b>Why does Windows warn me when I open it?</b></summary>

The exe isn't signed with a paid certificate, so SmartScreen doesn't know it yet. Choose **More info**, then **Run anyway**. To be sure your file is the real one, compare its SHA-256 with the one on the release page (see [SECURITY.md](SECURITY.md)).
</details>

<details>
<summary><b>Why does it take a few seconds to open?</b></summary>

`Qass.exe` is a single file that unpacks itself each time it starts. The Microsoft Store version opens straight away.
</details>

<details>
<summary><b>Is it using my graphics card?</b></summary>

Open **Settings** and look at **Video encoder**. It names the card Qass found. While exporting, the status line says *NVIDIA GPU*, *AMD GPU* or *Intel GPU* when the card is doing the work.
</details>

<details>
<summary><b>The blur slides off what I'm tracking.</b></summary>

Draw the box on the first frame where the object appears, a little bigger than the object. Hard cuts, or the object leaving the screen, can make the tracker lose it. For those parts, use a normal area with *Start here* / *End here*.
</details>

<details>
<summary><b>How does Streamable sign-in work?</b></summary>

The first time you share, Streamable opens in your browser. Sign in there once. The upload then starts by itself, and the link is copied when it's ready. Qass never sees your password.
</details>

<details>
<summary><b>How do I uninstall it?</b></summary>

Delete `Qass.exe` and the folder `%APPDATA%\Qass`.
</details>

## Build from source

<details>
<summary>For developers</summary>

Qass is written in Python: CustomTkinter for the window, FFmpeg for the video work, OpenCV for tracking and sounddevice for preview audio.

```bat
run.bat                      :: run from source (installs the requirements the first time)
build_exe.bat                :: build Qass.exe
python tools\build.py store  :: folder build for the Store package
.\msix\pack.ps1              :: pack it into dist\Qass.msix
```

You need [Python](https://www.python.org) 3.10 or newer. The Store package also needs the Windows SDK.

```
main.py           starts Qass
qass/
  app.py          the window, the five tools, settings
  player.py       preview player and timeline
  engine.py       video work (FFmpeg), GPU detection, tracking (OpenCV)
  streamable.py   Share to Streamable
  updater.py      update check
  i18n.py         English and Arabic text
assets/           icon
msix/             Microsoft Store package: manifest, tiles, pack.ps1
tools/build.py    PyInstaller build
docs/             Arabic README and images
```

To release, raise `__version__` in `qass/__init__.py` and push to `main`. GitHub Actions builds `Qass.exe` and `Qass.msix` and publishes them as release `v<version>`, with the exe's SHA-256.

</details>

## Made with AI

Qass was designed and built by M7-xx with the help of AI.

## License

[MIT](LICENSE). Qass ships with FFmpeg and other open-source libraries under their own licenses, listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

<p align="center"><sub>Qass (قص) means "cut" in Arabic. It cuts videos. It can't cut your lag. We tried.</sub></p>
