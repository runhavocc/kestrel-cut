<p align="center"><img src="logo.png" width="120" alt="KestrelCut logo"></p>

# KestrelCut

![100% Open Source](https://img.shields.io/badge/100%25-Open%20Source-22d3ee) ![License: GPL v3](https://img.shields.io/badge/License-GPL%20v3-blue) ![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776ab) ![Platform: Windows 11](https://img.shields.io/badge/Platform-Windows%2011-0078d4) ![Downloads](https://img.shields.io/github/downloads/runhavocc/kestrel-cut/total?color=22d3ee&label=Downloads)

Open-source AI prompt video editor for Windows 11.

<p align="center"><img src="demo.gif" width="960" alt="KestrelCut demo"></p>

**[Download Windows 64-bit `.exe` (No Python Required)](https://github.com/runhavocc/kestrel-cut/releases/latest)**

Extract the zip. To link the suite apps, extract every zip into the same parent folder. Needs [FFmpeg](https://ffmpeg.org/download.html) (`ffmpeg`, `ffprobe`) on PATH. Captions in the `.exe` run on the CPU. The build is unsigned, so SmartScreen may warn: choose **More info**, then **Run anyway**.

![KestrelCut screenshot](screenshot.png)

## Install from source
Requires Windows 11, Python 3.10+ and FFmpeg (`ffmpeg`, `ffprobe`) on PATH.

    git clone https://github.com/runhavocc/kestrel-cut.git KestrelCut
    cd KestrelCut
    launch.bat

Keep the folder name `KestrelCut`: the suite apps find each other as sibling folders.
`launch.bat` creates `.venv` and installs the requirements on first run.

**Optional NVIDIA GPU acceleration:** the CUDA packages `nvidia-cublas-cu12` and `nvidia-cudnn-cu12` (about 1.3 GB) speed up captions. Delete those two lines from `requirements.txt` to run on the CPU only.

Open-source Windows 11 AI prompt video editor (GPL-3.0-or-later).

## Use
Drop `.mp4 .mkv .webm .mov .mp3 .wav` files on the window, then edit on the timeline or type into AI Director.
`Space` play, `S` split, `Del` delete, `Left/Right` frame step, `Ctrl+Z/Y` undo/redo, `Ctrl+Enter` apply prompt,
`Ctrl+wheel` zoom the timeline, double-click a text block to edit it. Drag clip edges to trim.

## Creator tools
- Looks: vibrant, cinematic, neon, moody, vhs, noir, hdr.
- FX: vignette, glitch, blur, motionblur, mirror, shake, punch, zoom, pan.
- Transitions (between split or separate clips): crossfade, black, whip pan, zoomin, slide, pixelize, radial.
- SFX: whoosh, bass drop, pop, static, hitmarker, riser, scratch, beep (generated locally).
- Save/Open `.kcut` projects. Prompt example: `cinematic grade, vignette and camera shake at 0:05`.
- FX and transitions show in the export, not the preview.

## AI
- With Ollama running and a model installed (`ollama pull <model>`), pick it in the dropdown.
  Otherwise a built-in rule parser handles common commands.
- Captions use `faster-whisper` `base`, downloaded on first use. It uses the GPU if CUDA libraries are
  installed and otherwise the CPU. Everything runs on your PC.

## Limits
- Video clips play back to back; there is no video layering.
- The preview doesn't show blurred fill, color boost or fades. They appear in the export.
- Volume above 100% is only audible in the export.

## Audio and replay tools
- Audio FX tab: bass boost, echo, radio comms, pitch shift, audio fades, -14 LUFS normalize.
- Adjust tab: brightness, contrast, saturation, sharpen, vignette, shake, zoom and focus, privacy blur box.
- Sliders apply to the selected clip, or to all clips when nothing is selected.
- Freeze frame, smooth 0.25x/0.5x slow-mo (optical flow is slow to export; say "blend" for the fast method).
- Detect Beats draws markers; Split and right-edge trims snap to them. Detect again after moving music.
- Save PNG Frame writes the source frame (without edits) to `thumbnails`.
- Prompts: `add bass boost, reverb, and normalize loudness`, `freeze frame at 0:05 for 1.5 seconds`,
  `smooth slow mo 0.25x`, `privacy blur box`, `detect beats`, `save thumbnail at 0:03`.
- Audio FX and adjustments are heard and seen in the export, not the preview.

## FAQ

### Why does Windows SmartScreen warn on the `.exe`?

The builds are unsigned. Code-signing certificates typically cost $100-300+ a year, and this is a free open-source project. SmartScreen warns about unsigned or little-known downloads; choose **More info**, then **Run anyway**. The full Python source code is in this repository, so you can read it or run the app from source instead.

## Why This vs. Paid/Bloated Apps

| | KestrelCut | Typical paid or account-based video editor |
|---|---|---|
| Price | Free, no paid tier | Subscription or one-time fee |
| Account | None | Often required |
| Watermark | None | Common on free tiers |
| AI processing | On your PC | Often in the cloud |
| Source code | Public, GPL v3 | Usually closed |
| Editing depth | Single video layer | Usually multi-layer |

The right-hand column describes common patterns, not any particular product.

## Part of the Kestrel Suite

| App | What it does | Windows build |
|---|---|---|
| [**Kestrel Launcher**](https://github.com/runhavocc/kestrel-launcher) | Game library that finds installed games and tracks playtime | [Download](https://github.com/runhavocc/kestrel-launcher/releases/latest) |
| [**Kestrel Hub**](https://github.com/runhavocc/kestrel-hub) | One window to launch, stop and theme the suite | [Download](https://github.com/runhavocc/kestrel-hub/releases/latest) |
| [**KestrelClip**](https://github.com/runhavocc/kestrel-clip) | Instant replay with FFmpeg and NVENC | [Download](https://github.com/runhavocc/kestrel-clip/releases/latest) |
| [**KestrelBoost**](https://github.com/runhavocc/kestrel-boost) | Process priority, power plan and RAM tool for gaming | [Download](https://github.com/runhavocc/kestrel-boost/releases/latest) |
| [**KestrelCut**](https://github.com/runhavocc/kestrel-cut) | Local AI prompt video editor | [Download](https://github.com/runhavocc/kestrel-cut/releases/latest) |
