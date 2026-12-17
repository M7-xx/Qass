<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/media/logo-dark.png">
    <img src="docs/media/logo-light.png" alt="Qass" width="420">
  </picture>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Made%20with%20%E2%9D%A4%EF%B8%8F%20by-M7--xx-22201D?style=for-the-badge&logo=github&logoColor=white" alt="Made with love by M7-xx">
</p>

<h3 align="center">The quick video editor for clips you actually share.</h3>

<p align="center">
  Cut the best part, join a few clips, hide a name, make it fit Discord.<br>
  See every change while it plays, then export once. Free and open source.
</p>

<p align="center">
  <a href="https://apps.microsoft.com/detail/9NZKRBQNDBNQ"><img src="https://img.shields.io/badge/Microsoft%20Store-Get%20it-0078D4?style=for-the-badge&logo=windows&logoColor=white" alt="Get it from the Microsoft Store"></a>
  <img src="https://img.shields.io/badge/made%20with-AI-857F78?style=for-the-badge" alt="Made with AI">
</p>

<p align="center">
  <b>English</b> · <a href="docs/README.ar.md">العربية</a>
</p>

<p align="center">
  <img src="docs/media/demo.gif" alt="Marking two parts while the clip plays, then a vertical crop, then pixelating player names" width="860">
</p>

## Seven tools, nothing else

<table>
  <tr>
    <td align="center" width="25%"><b>Trim</b><br><sub>Keep one part, or ten.</sub></td>
    <td align="center" width="25%"><b>Crop</b><br><sub>Vertical, square, rotated or flipped.</sub></td>
    <td align="center" width="25%"><b>Text</b><br><sub>A title or a caption, placed by dragging.</sub></td>
    <td align="center" width="25%"><b>Merge</b><br><sub>Join clips. Drag them into order.</sub></td>
  </tr>
  <tr>
    <td align="center"><b>Speed</b><br><sub>0.25× to 4×, or backwards.</sub></td>
    <td align="center"><b>Audio</b><br><sub>Volume, fades, music, mute or MP3.</sub></td>
    <td align="center"><b>Blur</b><br><sub>Blur or pixelate, even on things that move.</sub></td>
    <td align="center"><b>Save frame</b><br><sub>Any moment as a full-size picture.</sub></td>
  </tr>
</table>

Turn off the ones you don't use, and drag the rest into the order you like. Dark or light, your pick.

## Why Qass

**You see it before you save it.** Every tool has a player with sound, and your edit is applied while it plays: the new speed, the muted audio, the blur.

**Tools chain together.** Merge three clips, press **Continue in… → Trim**, keep the best part, then **Continue in… → Blur** and hide a gamertag. Nothing is saved until you export.

**Trimming works the way you watch.** Play the clip and press <kbd>I</kbd> where a moment starts and <kbd>O</kbd> where it ends. Do it as many times as you like. The filmstrip at the bottom shows each part in amber brackets: drag them, or nudge an edge one frame at a time, then join everything or save each part on its own.

**Blur that keeps up.** Draw a box over a name or a face, turn on *Follow moving object*, and it stays on it.

**Fast on your PC.** Exports use your NVIDIA, AMD or Intel graphics card. If the card can't handle a job, Qass finishes it on the CPU by itself.

**Made for sharing.** A Discord preset that stays under 10 MB, GIF export, up to 4K for YouTube, and a **Share to Streamable** button that uploads the video and puts the link on your clipboard.

## Screenshots

<table>
  <tr>
    <td width="50%"><img src="docs/media/trim.png" alt="Two parts marked on the filmstrip"><p align="center"><sub><b>Trim</b> · two parts marked on the filmstrip</sub></p></td>
    <td width="50%"><img src="docs/media/crop.png" alt="A 9:16 crop box on the video"><p align="center"><sub><b>Crop</b> · a 9:16 box for a vertical clip</sub></p></td>
  </tr>
  <tr>
    <td width="50%"><img src="docs/media/text.png" alt="A caption on the video"><p align="center"><sub><b>Text</b> · a caption at the bottom</sub></p></td>
    <td width="50%"><img src="docs/media/audio.png" alt="Volume, fade and music"><p align="center"><sub><b>Audio</b> · louder, a fade in and music</sub></p></td>
  </tr>
  <tr>
    <td width="50%"><img src="docs/media/blur.png" alt="Pixelating the kill feed"><p align="center"><sub><b>Blur</b> · player names pixelated</sub></p></td>
    <td width="50%"><img src="docs/media/merge.png" alt="Three clips in a list"><p align="center"><sub><b>Merge</b> · three clips in a row</sub></p></td>
  </tr>
</table>

## Get it

1. Get Qass from the **[Microsoft Store](https://apps.microsoft.com/detail/9NZKRBQNDBNQ)**. That's the easiest way: no warnings, it's in the Start menu, and it updates itself.<br>
   Or download **[Qass.exe](https://github.com/M7-xx/Qass/releases/latest/download/Qass.exe)** (always the latest version, nothing to install), or pick a version on the [releases page](https://github.com/M7-xx/Qass/releases).
2. Run it. Nothing to install. The first start takes a few seconds.
3. Drop a video on the window, or click the empty player to open one.

With the exe, Windows may say the publisher is unknown, because it isn't signed. Choose **More info**, then **Run anyway**.

Needs Windows 10 or 11, 64-bit.

## Keyboard

| Keys | Does |
|---|---|
| <kbd>Space</kbd> | Play / pause |
| <kbd>←</kbd> <kbd>→</kbd> | Back / forward 1 second (hold <kbd>Shift</kbd> for 5) |
| <kbd>,</kbd> <kbd>.</kbd> | Previous / next frame |
| <kbd>Home</kbd> <kbd>End</kbd> | Start / end of the video |
| <kbd>I</kbd> <kbd>O</kbd> | Start here / End here (Trim, Text and Blur) |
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
- A part you only started runs to the end of the video. With nothing marked, the whole video is saved.
- Drag the amber brackets on the filmstrip, or use ‹ › on a part to move an edge one frame. Zoom the timeline with the slider or <kbd>Ctrl</kbd> + wheel.
- ▶ on a part plays only that part. *Preview trims* plays all of them back to back.
- Save the parts as one video, or each as its own file.

</details>

<details>
<summary><b>Crop</b></summary>

- Shapes: free, 16:9, 9:16 (TikTok, Shorts, Reels), 1:1 and 4:5.
- Drag a corner to resize, drag inside to move, or draw a new box. The rest of the picture is dimmed so you see the result.
- Exact width, height and position are shown, and *Center* puts the box in the middle.
- Rotate 90°, mirror or turn upside down, for phone videos filmed sideways. The preview shows it turned.

</details>

<details>
<summary><b>Text</b></summary>

- Type a title or a caption (several lines are fine, Arabic too).
- Six colours, or any colour from the built-in picker. Paste a code there too: `#ff8800`, `rgb(255, 136, 0)`, `hsl(32, 100%, 50%)` or a name like `orange`.
- A box with 8 handles, like in Word: corners, top and bottom resize the text; the sides make the box narrower or wider and the text wraps.
- Top, middle or bottom, or drag it anywhere on the video.
- The whole video, or only between *Start here* and *End here*.

</details>

<details>
<summary><b>Speed</b></summary>

- 0.25×, 0.5×, 0.75×, 1×, 1.25×, 1.5×, 2× or 4×.
- Voices keep their natural pitch. You can also drop the sound.
- *Play backwards*, at any of those speeds.
- The preview plays at the speed you picked.

</details>

<details>
<summary><b>Audio</b></summary>

- Make it louder or quieter (0 to 300%), and fade in at the start or out at the end.
- Add music under the video, with its own level. It repeats if it's shorter than the video.
- Mute the video. With *Original* and *High* settings this is instant and lossless.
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

- Click **Output** next to Export to change these without leaving the tool. The recommended choices are marked.
- MP4 video or GIF. Size: original, 4K, 1440p, 1080p, 720p or 480p. Quality: High, Balanced, Small file, or Discord (stays under 10 MB).
- Files are named after your clip, like `clip (Qass).mp4`.
- Shows roughly how big the file will be, and remembers the folder you last saved to.
- Uses NVIDIA (NVENC), AMD (AMF) or Intel (Quick Sync) when available. *CPU only* is there if you want it.
- **Share to Streamable** opens Streamable in your default browser (Brave, Chrome, Edge, Opera or Vivaldi), uploads the file and copies the link. You sign in once. It can also share every export automatically.

</details>

<details>
<summary><b>The app</b></summary>

- Drag and drop anywhere on the window.
- Put the tool panel on the left or right, and the timeline on any side (on the left or right it stands upright): drag a panel by its handle, or drag its edge to resize it. Qass remembers the layout. **Settings → Layout** has a reset.
- Switching tools with a video open asks whether to bring the video along (with your edit) or keep the tools separate. You can make it remember your choice.
- *Save frame* under the player saves the moment on screen as a PNG or JPG, with the tool's edit.
- A volume slider by the timeline sets how loud the editor plays. It doesn't change the video.
- Dark and light themes: the sun/moon button at the top, or **Settings → Look**.
- English and Arabic. In Arabic the whole window reads right to left.
- Remembers its size and position, your tools, their order and your export settings.
- Updates in one click: the exe downloads the new version, checks it against the release's SHA-256 and restarts. The Store version is updated by the Store, and **Settings → About** opens its Store page.

</details>

## Privacy

Qass has no account, no telemetry and no analytics. Your videos stay on your PC unless you press **Share to Streamable**.

The only other time it goes online is the update check, which asks GitHub for the latest version number. You can turn it off in **Settings → About**.

Settings are kept in `%APPDATA%\Qass`. Found a security problem? Please report it privately, as described in [SECURITY.md](SECURITY.md).

## FAQ

<details>
<summary><b>Why does Windows warn me when I open it?</b></summary>

The exe isn't signed with a paid certificate, so SmartScreen doesn't know it yet. Choose **More info**, then **Run anyway**, or get Qass from the [Microsoft Store](https://apps.microsoft.com/detail/9NZKRBQNDBNQ) instead, which shows no warning. To be sure your file is the real one, compare its SHA-256 with the one on the release page (see [SECURITY.md](SECURITY.md)).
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

To release, raise `__version__` in `qass/__init__.py`, add its section to [`CHANGELOG.md`](CHANGELOG.md), and push to `main`. GitHub Actions publishes `Qass.exe` as release `v<version>`, with that section and the exe's SHA-256 as the notes. `Qass.msix` (for the Microsoft Store) is attached to the workflow run.

</details>

## Made with AI

Qass was designed and built by M7-xx with the help of AI.

## License

[MIT](LICENSE). Qass ships with FFmpeg and other open-source libraries under their own licenses, listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

<p align="center"><sub>Qass (قص) means "cut" in Arabic. It cuts videos. It can't cut your lag. We tried.</sub></p>
