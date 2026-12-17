# Third-party software

Qass's own code is under the [MIT License](LICENSE). `Qass.exe` and the Microsoft Store package also include the open-source software below, each under its own license.

## FFmpeg

Qass does all its video work by running FFmpeg as a separate program. The FFmpeg build included with Qass comes from [imageio-ffmpeg](https://github.com/imageio/imageio-ffmpeg) and is licensed under the **GNU General Public License, version 3** (GPLv3), because it includes GPL encoders such as x264.

- License: <https://www.gnu.org/licenses/gpl-3.0.html>
- FFmpeg source code: <https://ffmpeg.org/download.html> and <https://github.com/FFmpeg/FFmpeg>
- The build scripts for these binaries: <https://github.com/BtbN/FFmpeg-Builds>

FFmpeg is a trademark of Fabrice Bellard, originator of the FFmpeg project. Qass is not affiliated with FFmpeg.

## Python libraries

| Library | Used for | License |
|---|---|---|
| [Python](https://www.python.org) | runs Qass | PSF License |
| [CustomTkinter](https://github.com/TomSchimansky/CustomTkinter) | the interface | MIT / CC0 |
| [tkinterdnd2](https://github.com/Eliav2/tkinterdnd2) (with tkdnd) | drag and drop | MIT |
| [imageio-ffmpeg](https://github.com/imageio/imageio-ffmpeg) | ships FFmpeg | BSD-2-Clause |
| [OpenCV](https://opencv.org) (opencv-contrib-python-headless) | tracking a moving object | Apache 2.0 |
| [NumPy](https://numpy.org) | video frames | BSD-3-Clause |
| [Pillow](https://python-pillow.org) | images | MIT-CMU |
| [sounddevice](https://github.com/spatialaudio/python-sounddevice) (with PortAudio) | sound in the preview | MIT |
| [websocket-client](https://github.com/websocket-client/websocket-client) | Streamable sharing | Apache 2.0 |
| [arabic-reshaper](https://github.com/mpcabd/python-arabic-reshaper) | joining Arabic letters in the Text tool | MIT |
| [python-bidi](https://github.com/MeirKriheli/python-bidi) | right-to-left order in the Text tool | LGPL-3.0 |
| [darkdetect](https://github.com/albertosottile/darkdetect) | used by CustomTkinter | BSD-3-Clause |

## Icons

The interface icons are from [Lucide](https://lucide.dev) (ISC License), redrawn as PNG files in `assets/ui`. Copyright (c) 2026 Lucide Icons and Contributors. Parts of Lucide come from Feather, Copyright (c) 2013-present Cole Bemis (MIT).

The full license texts come with each library, and are included in the `_internal` folder of the Store version.
