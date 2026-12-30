"""Procedural sound effects, synthesized locally with FFmpeg into the sfx folder on first use."""
import sys
from pathlib import Path
import editor_engine as E

FOLDER = Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent / "sfx"
SOUNDS = {"whoosh": "anoisesrc=d=0.7:c=pink:a=0.8,highpass=f=400,afade=d=0.35,afade=t=out:st=0.35:d=0.35",
          "bass": "aevalsrc='0.9*sin(2*PI*(90*t-25*t*t))*exp(-2*t)':d=1.5",
          "pop": "aevalsrc='0.8*sin(2*PI*880*t)*exp(-25*t)':d=0.25",
          "static": "anoisesrc=d=0.5:a=0.5,tremolo=f=25:d=1",
          "hitmarker": "aevalsrc='(random(0)-0.5+sin(2*PI*1800*t))*0.5*exp(-40*t)':d=0.15",
          "riser": "aevalsrc='0.2*t*sin(2*PI*(200*t+200*t*t))':d=2",
          "scratch": "aevalsrc='0.6*sin(2*PI*(500*t+60*sin(2*PI*6*t)))':d=0.6",
          "beep": "sine=f=1000:d=0.6"}


def path(name):
    out = FOLDER / f"{name}.wav"
    if not out.exists():
        FOLDER.mkdir(exist_ok=True)
        r = E.run([E.tool("ffmpeg"), "-y", "-v", "error", "-f", "lavfi", "-i", SOUNDS[name], "-ar", "48000", str(out)])
        if r.returncode:
            raise RuntimeError(r.stderr[-300:])
    return out
