# SPDX-License-Identifier: GPL-3.0-or-later
"""Timeline model and FFmpeg export. The project is a plain dict, so undo is a deep copy."""
import sys
import copy, json, os, shutil, subprocess, tempfile
from pathlib import Path
import transitions
import audio_fx

NO_WINDOW = subprocess.CREATE_NO_WINDOW
AUDIO_EXT = {".mp3", ".wav"}
VIDEO_EXT = {".mp4", ".mkv", ".webm", ".mov"}
PRESETS = {"1080p 60fps": (1080, 60, None), "1080p 120fps": (1080, 120, None), "4K 60fps": (2160, 60, None),
           "Discord 10 MB": (1080, 60, 10), "Discord 50 MB": (1080, 60, 50)}


def tool(name):
    found = shutil.which(name)
    if found:
        return found
    fallback = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft/WinGet/Links" / f"{name}.exe"
    if fallback.exists():
        return str(fallback)
    raise RuntimeError(f"{name} was not found. Install FFmpeg and add it to PATH.")


def run(args, **kw):
    return subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace",
                          creationflags=NO_WINDOW, **kw)


def probe(path):
    r = run([tool("ffprobe"), "-v", "error", "-show_entries", "format=duration:stream=codec_type",
             "-of", "json", str(path)])
    data = json.loads(r.stdout or "{}")
    kinds = {s.get("codec_type") for s in data.get("streams", [])}
    duration = float(data.get("format", {}).get("duration") or 0)
    if not duration or not kinds & {"video", "audio"}:
        raise ValueError(f"Can't read media: {Path(path).name}")
    return {"duration": duration, "video": "video" in kinds, "audio": "audio" in kinds}


def new_project():
    return {"clips": [], "music": [], "texts": [], "aspect": "16:9", "fill": "blur"}


def add_media(state, path, at=0.0):
    info = probe(path)
    item = {"path": str(path), "in": 0.0, "out": info["duration"], "max": info["duration"], "volume": 1.0}
    if Path(path).suffix.lower() in AUDIO_EXT or not info["video"]:
        state["music"].append({**item, "start": at})
    else:
        state["clips"].append({**item, "speed": 1.0, "audio": info["audio"], "boost": False,
                               "fade_in": 0.0, "fade_out": 0.0, "captions": []})


def length(clip):
    return (clip["out"] - clip["in"]) / clip.get("speed", 1.0)


def duration(state):
    return sum(map(length, state["clips"]))


def starts(state):
    t, out = 0.0, []
    for c in state["clips"]:
        out.append(t)
        t += length(c)
    return out


def locate(state, t):
    """Timeline time -> (clip index, source time)."""
    for i, (s, c) in enumerate(zip(starts(state), state["clips"])):
        if t < s + length(c) or i == len(state["clips"]) - 1:
            return i, min(c["out"], c["in"] + max(0, t - s) * c["speed"])
    return None, 0


def split_at(state, t):
    i, src = locate(state, t)
    if i is None:
        return False
    a = state["clips"][i]
    if not a["in"] + 0.05 < src < a["out"] - 0.05:
        return False
    b = copy.deepcopy(a)
    a["out"] = b["in"] = src
    a.pop("trans", None)
    a["fade_out"] = b["fade_in"] = 0.0
    state["clips"].insert(i + 1, b)
    return True


def cut_range(state, a, b):
    a, b = max(0.0, a), min(duration(state), b)
    if b - a < 0.05:
        return False
    split_at(state, b)
    split_at(state, a)
    state["clips"] = [c for s, c in zip(starts(state), state["clips"]) if not a <= s + length(c) / 2 <= b]
    shift = lambda t: t if t < a else a if t < b else t - (b - a)
    for x in state["texts"]:
        x["start"], x["end"] = shift(x["start"]), shift(x["end"])
    state["texts"] = [x for x in state["texts"] if x["end"] - x["start"] > 0.05]
    for m in state["music"]:
        m["start"] = shift(m["start"])
    if "beats" in state:
        state["beats"] = [shift(t) for t in state["beats"] if not a <= t < b]
    return True


def set_speed(state, factor, index=None):
    factor = min(4.0, max(0.25, float(factor)))
    old = [(s, length(c)) for s, c in zip(starts(state), state["clips"])]
    for i, c in enumerate(state["clips"]):
        if (index is None or i == index) and not c.get("freeze"):
            c["speed"] = factor
    new = [(s, length(c)) for s, c in zip(starts(state), state["clips"])]

    def remap(t):
        for (os_, od), (ns, nd) in zip(old, new):
            if t <= os_ + od:
                return ns + (t - os_) * nd / od
        return t
    for x in state["texts"]:
        x["start"], x["end"] = remap(x["start"]), remap(x["end"])


def all_texts(state):
    """Titles plus captions (stored in source time, so they follow trims and speed changes)."""
    out = [{**x, "ref": ("text", i)} for i, x in enumerate(state["texts"])]
    for i, (s, c) in enumerate(zip(starts(state), state["clips"])):
        for j, cap in enumerate(c["captions"]):
            a, b = max(cap["start"], c["in"]), min(cap["end"], c["out"])
            if b - a > 0.05:
                out.append({**cap, "start": s + (a - c["in"]) / c["speed"],
                            "end": s + (b - c["in"]) / c["speed"], "ref": ("caption", i, j)})
    return out


def canvas(aspect, short):
    long = short * 16 // 9 // 2 * 2
    return {"16:9": (long, short), "9:16": (short, long), "1:1": (short, short)}[aspect]


def ass_file(state, w, h):
    size = round(min(w, h) * 0.065)
    colors = {"white": "&H00FFFFFF", "yellow": "&H0000E5FF"}  # ASS order is BGR
    stamp = lambda t: f"{int(t // 3600)}:{int(t % 3600 // 60):02}:{t % 60:05.2f}"
    lines = ["[Script Info]", "ScriptType: v4.00+", f"PlayResX: {w}", f"PlayResY: {h}", "WrapStyle: 0",
             "[V4+ Styles]", "Format: Name,Fontname,Fontsize,PrimaryColour,OutlineColour,Bold,BorderStyle,"
             "Outline,Shadow,Alignment,MarginL,MarginR,MarginV",
             f"Style: D,Arial,{size},&H00FFFFFF,&H00000000,-1,1,{max(2, size // 12)},0,2,"
             f"{w // 20},{w // 20},{h // 9}",
             "[Events]", "Format: Layer,Start,End,Style,Text"]
    for x in all_texts(state):
        text = x["text"].replace("\\", "/").replace("{", "(").replace("}", ")").replace("\n", "\\N")
        align = {"top": 8, "center": 5}.get(x.get("position"), 2)
        lines.append(f"Dialogue: 0,{stamp(x['start'])},{stamp(x['end'])},D,"
                     f"{{\\an{align}\\c{colors.get(x.get('color'), colors['white'])}&}}{text}")
    return "\n".join(lines)


def atempo(speed):
    parts = []
    while speed < 0.5:
        parts.append("atempo=0.5")
        speed /= 0.5
    while speed > 2.0:
        parts.append("atempo=2.0")
        speed /= 2.0
    return ",".join(parts + [f"atempo={speed:.4f}"])


def build_graph(state, w, h, fps):
    inputs, graph = [], []
    fmt = "aresample=48000,aformat=channel_layouts=stereo"
    cover = lambda W, H: f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H}"
    contain = f"scale={w}:{h}:force_original_aspect_ratio=decrease:force_divisible_by=2"
    for i, c in enumerate(state["clips"]):
        d = length(c)
        hold = transitions.hold(state["clips"], i, length)
        import fx_engine
        inputs += ["-ss", f"{c['in']:.3f}", "-t", "0.500" if c.get("freeze") else f"{c['out'] - c['in']:.3f}", "-i", c["path"]]
        rate = f"fps={fps}"
        if c.get("smooth") and c["speed"] < 1:
            rate = f"minterpolate=fps={fps}:mi_mode={c['smooth']}"
        head = f"[{i}:v:0]setpts=(PTS-STARTPTS)/{c['speed']},{rate}"
        if c.get("freeze"):
            head = f"[{i}:v:0]trim=end_frame=1,setpts=PTS-STARTPTS,tpad=stop_mode=clone:stop_duration={d},fps={fps}"
        if state["aspect"] == "16:9":
            v = f"{head},{contain},pad={w}:{h}:(ow-iw)/2:(oh-ih)/2"
        elif state["fill"] == "crop":
            v = f"{head},{cover(w, h)}"
        else:
            small = cover(w // 8 * 2, h // 8 * 2)
            v = (f"{head},split[x{i}][y{i}];[x{i}]{small},boxblur=8:2,scale={w}:{h}[bg{i}];"
                 f"[y{i}]{contain}[fg{i}];[bg{i}][fg{i}]overlay=(W-w)/2:(H-h)/2")
        v += ",setsar=1" + fx_engine.chain(c, w, h, fps, d) + ",setsar=1"
        if c["boost"]:
            v += ",eq=saturation=1.35:contrast=1.08"
        a = (f"[{i}:a:0]asetpts=PTS-STARTPTS,{atempo(c['speed'])},volume={c['volume']},{fmt}{audio_fx.chain(c)},apad"
             if c["audio"] else "anullsrc=r=48000:cl=stereo")
        for kind, at in (("in", 0), ("out", max(0, d - c["fade_out"]))):
            if c["fade_" + kind] > 0:
                v += f",fade=t={kind}:st={at:.3f}:d={c['fade_' + kind]}"
        a += f",atrim=duration={d + hold:.3f}"
        for kind, at in (("in", 0), ("out", max(0, d - c["fade_out"]))):
            if c["fade_" + kind] > 0:
                a += f",afade=t={kind}:st={at:.3f}:d={c['fade_' + kind]}"
        a += audio_fx.fades(c, d)
        graph.append(f"{v},tpad=stop_mode=clone:stop_duration={1 + hold},trim=duration={d + hold:.3f},format=yuv420p,settb=AVTB[v{i}]")
        graph.append(f"{a}[a{i}]")
    n = len(state["clips"])
    transitions.join(graph, state["clips"], length)
    graph.append("[vc]ass=subs.ass[vo]" if all_texts(state) else "[vc]null[vo]")
    mix, total = "[ac]", duration(state)
    music = [m for m in state["music"] if m["start"] < total]
    for j, m in enumerate(music):
        inputs += ["-ss", f"{m['in']:.3f}", "-t", f"{m['out'] - m['in']:.3f}", "-i", m["path"]]
        graph.append(f"[{n + j}:a:0]{fmt},volume={m['volume']}{audio_fx.chain(m)}{audio_fx.fades(m, m['out'] - m['in'])},adelay={int(m['start'] * 1000)}:all=1[m{j}]")
        mix += f"[m{j}]"
    graph.append(f"{mix}amix=inputs={len(music) + 1}:duration=first:normalize=0,alimiter=limit=0.95[ao]"
                 if music else "[ac]anull[ao]")
    if state.get("normalize"):
        graph[-1] = graph[-1].replace("[ao]", "[pre]")
        graph.append("[pre]loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000[ao]")
    return inputs, ";\n".join(graph)


def encoder_works(name):
    return run([tool("ffmpeg"), "-v", "error", "-f", "lavfi", "-i", "color=s=320x240:d=0.1",
                "-c:v", name, "-f", "null", "-"]).returncode == 0


def export(state, out, preset="1080p 60fps", codec="h264_nvenc", progress=lambda f: None, cancel=None):
    """Render the project. Returns the encoder used."""
    total = duration(state)
    if not total:
        raise ValueError("Add a video clip first.")
    out = str(Path(out).resolve())
    if any(Path(out) == Path(c["path"]).resolve() for c in state["clips"] + state["music"]):
        raise ValueError("Choose a new file name: the export would overwrite a source file.")
    short, fps, mb = PRESETS[preset]
    if not encoder_works(codec):
        codec = "libx264"
    rate = 0
    if mb:
        rate = int(mb * 1024 * 1024 * 8 * 0.92 / total) - 96_000
        if rate < 100_000:
            raise ValueError(f"The video is too long to fit in {mb} MB.")
        if rate < 2_500_000:
            short, fps = (720, 30) if rate >= 700_000 else (480, 30)
    w, h = canvas(state["aspect"], short)
    with tempfile.TemporaryDirectory() as tmp:
        for attempt in range(3):
            inputs, graph = build_graph(state, w, h, fps)
            Path(tmp, "graph.txt").write_text(graph, "utf-8")
            Path(tmp, "subs.ass").write_text(ass_file(state, w, h), "utf-8")
            if rate:
                quality = ["-b:v", str(rate), "-maxrate", str(rate), "-bufsize", str(rate)]
            elif codec == "libx264":
                quality = ["-crf", "20"]
            else:
                quality = ["-rc", "vbr", "-cq", "21", "-b:v", "0"]
            args = [tool("ffmpeg"), "-y", "-v", "error", *inputs, "-/filter_complex", "graph.txt",
                    "-map", "[vo]", "-map", "[ao]", "-c:v", codec,
                    "-preset", "medium" if codec == "libx264" else "p5", *quality,
                    *(["-tag:v", "hvc1"] if codec.startswith("hevc") else []),
                    "-c:a", "aac", "-b:a", "96k" if mb else "192k", "-t", f"{total:.3f}",
                    "-movflags", "+faststart", "-progress", "pipe:1", out]
            with open(Path(tmp, "err.txt"), "w+", encoding="utf-8", errors="replace") as err:
                p = subprocess.Popen(args, cwd=tmp, stdout=subprocess.PIPE, stderr=err, text=True,
                                     creationflags=NO_WINDOW)
                for line in p.stdout:
                    if cancel and cancel.is_set():
                        p.kill()
                    key, _, value = line.strip().partition("=")
                    if key == "out_time_us" and value.isdigit():
                        progress(min(1.0, int(value) / 1e6 / total))
                p.wait()
                err.seek(0)
                message = err.read()[-1500:]
            if cancel and cancel.is_set():
                Path(out).unlink(missing_ok=True)
                raise RuntimeError("Export cancelled.")
            if p.returncode:
                raise RuntimeError(f"FFmpeg failed: {message}")
            if not mb or os.path.getsize(out) <= mb * 1024 * 1024:
                return codec
            rate = int(rate * 0.8)
    Path(out).unlink(missing_ok=True)
    raise RuntimeError(f"Could not get the video under {mb} MB.")


def grab(state, t, folder=None):
    """Save the source frame under timeline time t as a full-resolution PNG."""
    i, src = locate(state, t)
    if i is None:
        raise ValueError("Add a video clip first.")
    c = state["clips"][i]
    src = c["in"] if c.get("freeze") else max(0.0, min(src, probe(c["path"])["duration"] - 0.1))
    folder = Path(folder or Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent / "thumbnails")
    folder.mkdir(parents=True, exist_ok=True)
    out = folder / f"{Path(c['path']).stem}_{int(src * 1000):08d}ms.png"
    r = run([tool("ffmpeg"), "-y", "-v", "error", "-ss", f"{src:.3f}", "-i", c["path"], "-frames:v", "1", str(out)])
    if r.returncode or not out.exists():
        raise RuntimeError(f"Frame export failed: {r.stderr[-300:]}")
    return str(out)
