<p align="center"><img src="logo.png" width="120" alt="KestrelCut logo"></p>

# KestrelCut

![100% Open Source](https://img.shields.io/badge/100%25-Open%20Source-22d3ee) ![License: GPL v3](https://img.shields.io/badge/License-GPL%20v3-blue) ![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776ab) ![Platform: Windows 11](https://img.shields.io/badge/Platform-Windows%2011-0078d4)

Open-source AI prompt video editor for Windows 11.

![KestrelCut screenshot](screenshot.png)

## Download (no Python needed)
Get the Windows 64-bit `.zip` from the [latest release](https://github.com/runhavocc/kestrel-cut/releases/latest) and extract it. Keep the Kestrel app folders side by side so they can find each other.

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
- Video clips play back to back; there is there is no video layering.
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
