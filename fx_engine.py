"""Color looks, video FX, and the prompt/apply glue for FX, transitions and SFX."""
import re
import editor_engine as E
import sfx_studio
from transitions import TRANSITIONS

LOOKS = {"vibrant": "eq=saturation=1.45:contrast=1.12",
         "cinematic": "colorbalance=rs=-.15:bs=.15:rh=.12:bh=-.12,eq=contrast=1.08",
         "neon": "eq=saturation=1.8:contrast=1.15,colorbalance=rs=.1:bs=.25:gm=-.1",
         "moody": "eq=brightness=-.07:contrast=1.15:saturation=.75",
         "vhs": "curves=preset=vintage,noise=alls=12:allf=t,rgbashift=rh=3:bh=-3",
         "noir": "hue=s=0,eq=contrast=1.35:brightness=-.03",
         "hdr": "unsharp=5:5:1.2,eq=contrast=1.1:saturation=1.2"}
SIMPLE = {"vignette": "vignette=PI/5", "glitch": "rgbashift=rh=8:bh=-8,noise=alls=15:allf=t",
          "blur": "gblur=sigma=12", "motionblur": "tmix=frames=4", "mirror": "hflip"}
TIMED = ("shake", "punch", "zoom", "pan")
FX = [*SIMPLE, *TIMED]
KINDS = ("look", "fx", "transition", "sfx")
PROMPT = f'''
{{"type":"look","name":{"|".join(LOOKS)}}}  color grade
{{"type":"fx","name":{"|".join(FX)},"time":s}}  time only if given
{{"type":"transition","name":{"|".join(TRANSITIONS)},"duration":0.2-2}}
{{"type":"sfx","name":{"|".join(sfx_studio.SOUNDS)},"time":s}}'''


def chain(c, w, h, fps, length):
    out = [LOOKS[c["look"]]] if c.get("look") else []
    frames = max(1, int(length * fps))
    for name, src in c.get("fx", []):
        at = None if src is None else (src - c["in"]) / c["speed"]
        if name in SIMPLE:
            out.append(SIMPLE[name])
            continue
        if at is not None and not 0 <= at < length:
            continue
        a = at or 0
        if name == "shake":
            on = f"between(t,{a:.3f},{a + 0.6:.3f})"
            out.append(f"format=yuv420p,pad=iw+60:ih+60:30:30,fillborders=30:30:30:30:mirror,"
                       f"crop={w}:{h}:'30+28*{on}*sin(t*71)':'30+28*{on}*sin(t*93)'")
            continue
        n = int(a * fps)
        z = {"zoom": f"1+0.25*clip((on-{n})/{max(1, frames - n)},0,1)",
             "punch": f"if(between(on,{n},{n + fps}),min(1.4,1+(on-{n})*0.07),1)", "pan": "1.25"}[name]
        x = f"(iw-iw/zoom)*on/{frames}" if name == "pan" else "(iw-iw/zoom)/2"
        out.append(f"zoompan=z='{z}':x='{x}':y='(ih-ih/zoom)/2':d=1:s={w}x{h}:fps={fps}")
    return "".join("," + f for f in out) + adjust(c, w, h, fps)


def validate(a):
    if a["type"] in NEW:
        return validate_new(a)
    kind, name = a["type"], a["name"]
    if name not in {"look": LOOKS, "fx": FX, "transition": TRANSITIONS, "sfx": sfx_studio.SOUNDS}[kind]:
        raise ValueError(name)
    v = {"name": name}
    if a.get("time") is not None:
        v["time"] = max(0.0, float(a["time"]))
    if kind == "transition":
        v["duration"] = min(2.0, max(0.2, float(a.get("duration") or 0.5)))
    return v


WORDS = {"sfx": {"whoosh": "whoosh|swoosh", "bass": "bass ?drop|sub ?boom", "pop": r"\bpop sound|notification",
                 "static": "static", "hitmarker": "hit ?marker|impact sound", "riser": "riser|tension",
                 "scratch": "scratch", "beep": "beep"},
         "transition": {"crossfade": "cross ?fade|dissolve", "black": "fade to black", "whipleft": "whip ?pan(?! right)",
                        "whipright": "whip ?pan right", "zoomin": "zoom( in)? transition", "slide": "slide",
                        "pixelize": "pixel|glitch cut", "radial": "radial"},
         "look": {"vibrant": "vibrant pop", "cinematic": "cinematic|teal", "neon": "neon", "moody": "moody",
                  "vhs": "vhs|retro|90s", "noir": "noir|black ?(&|and)? ?white", "hdr": "hdr"},
         "fx": {"vignette": "vignette", "shake": "shake|impact hit", "glitch": "glitch(?! (cut|static))|chromatic",
                "motionblur": "motion blur", "blur": r"(?<!motion )\bblur\b(?! (fill|background))", "mirror": "mirror|flip",
                "punch": "punch", "zoom": r"zoom in(?! transition)|smooth zoom", "pan": r"\bpan left"}}


def parse_time(text):
    m = re.search(r"\bat (?:(\d+):)?(\d+(?:\.\d+)?)", text, re.I)
    return int(m[1] or 0) * 60 + float(m[2]) if m else None


def parse_clause(clause, shared_time):
    time, found = parse_time(clause), []
    new = parse_new(clause, shared_time if time is None else time)
    if new:
        return new
    for kind, names in WORDS.items():
        for name, pattern in names.items():
            if re.search(pattern, clause):
                a = {"type": kind, "name": name}
                if kind == "sfx" or name in ("shake", "punch"):
                    a["time"] = time if time is not None else shared_time
                found.append(a)
    return found


def apply(state, a):
    if a["type"] in NEW:
        return apply_new(state, a)
    kind, name, t = a["type"], a["name"], a.get("time")
    if kind == "sfx":
        E.add_media(state, sfx_studio.path(name), t or 0)
        return f"SFX {name} at {t or 0:.1f}s"
    i = None if t is None else E.locate(state, t)[0]
    clips = state["clips"] if i is None else [state["clips"][i]]
    if kind == "transition":
        targets = [c for c in clips if c is not state["clips"][-1]]
        if i is None:  # several transitions in one request alternate across the free cuts
            k, n = a.get("slot", (0, 1))
            targets = targets[k::n]
        for c in targets:
            c["trans"] = [name, a["duration"]]
        return f"Transition {name} on {len(targets)} cut(s)" if targets else "No cut for a transition (split first)"
    for c in clips:
        if kind == "look":
            c["look"] = name
        else:
            src = None if t is None else E.locate(state, t)[1]
            c["fx"] = c.get("fx", []) + [[name, src]]
    return f"{kind.title()} {name}"


# Creator tools: adjustments, freeze frame, slow-mo, blur box and audio FX actions
import copy, itertools
import audio_fx

NEW = ("afx", "freeze", "slowmo", "blur_box", "beats", "grab")
KINDS = KINDS + NEW
AFX = ("bass", "echo", "radio", "pitch", "fade_in", "fade_out", "normalize")
_label = itertools.count()
PROMPT += """
{"type":"afx","name":"bass"|"echo"|"radio"|"pitch"|"fade_in"|"fade_out"|"normalize","value":n}  bass is dB 3-15, pitch is semitones -12..12, fades are seconds, others 1
{"type":"freeze","time":s,"duration":s,"style":"none"|"zoom"|"gray"}
{"type":"slowmo","factor":0.25|0.5,"mode":"mci"|"blend"}  smooth slow motion
{"type":"blur_box","x":0-100,"y":0-100,"w":1-100,"h":1-100}  percent of frame, privacy blur
{"type":"beats"}  detect music beats
{"type":"grab","time":s}  save a PNG frame"""


def adjust(c, w, h, fps):
    a, out = c.get("adj", {}), []
    if c.get("freeze") == "gray":
        out.append("hue=s=0")
    if c.get("freeze") == "zoom":
        out.append(f"zoompan=z='min(1.35,1+on*0.006)':x='(iw-iw/zoom)/2':y='(ih-ih/zoom)/2':d=1:s={w}x{h}:fps={fps}")
    if a.get("bw") and a.get("bh"):
        bw, bh = max(8, int(w * a["bw"] / 100) // 2 * 2), max(8, int(h * a["bh"] / 100) // 2 * 2)
        bw, bh = min(bw, w), min(bh, h)
        x, y = min(w - bw, int(w * a.get("bx", 0) / 100)), min(h - bh, int(h * a.get("by", 0) / 100))
        k, r = next(_label), max(1, min(20, min(bw, bh) // 4 - 1))
        out.append(f"format=yuv420p,split[bp{k}][bq{k}];[bq{k}]crop={bw}:{bh}:{x}:{y},boxblur={r}:3[br{k}];"
                   f"[bp{k}][br{k}]overlay={x}:{y}")
    z = a.get("zoom", 100) / 100
    if z > 1:
        out.append(f"crop=iw/{z}:ih/{z}:(iw-iw/{z})*{a.get('zx', 50) / 100}:(ih-ih/{z})*{a.get('zy', 50) / 100},scale={w}:{h}")
    if a.get("brightness") or a.get("contrast") or a.get("saturation"):
        out.append(f"eq=brightness={a.get('brightness', 0) / 200}:contrast={1 + a.get('contrast', 0) / 100}"
                   f":saturation={1 + a.get('saturation', 0) / 100}")
    if a.get("sharpen"):
        out.append(f"unsharp=5:5:{a['sharpen'] / 50}")
    if a.get("vignette"):
        out.append(f"vignette=angle={a['vignette'] / 100 * 1.047:.3f}")
    if a.get("shake"):
        k = a["shake"]
        out.append(f"scale={w + 2 * k}:{h + 2 * k},crop={w}:{h}:'{k}+{k}*sin(t*71)':'{k}+{k}*sin(t*93)'")
    return "".join("," + f for f in out)


def freeze(state, t, dur, style):
    t = min(max(0.0, t), E.duration(state))
    i, src = E.locate(state, t)
    if i is None:
        return "Nothing to freeze"
    end = E.starts(state)[i] + E.length(state["clips"][i])
    at = i + 1 if E.split_at(state, t) or t >= end - 0.05 else i
    c = copy.deepcopy(state["clips"][i])
    src = max(0.0, min(src, c["max"] - 0.1))
    c.update({"in": src, "out": src + dur, "max": src + 30, "speed": 1.0, "audio": False, "captions": [],
              "fx": [], "freeze": style, "fade_in": 0.0, "fade_out": 0.0})
    c.pop("trans", None)
    c.pop("smooth", None)
    state["clips"].insert(at, c)
    for x in state["texts"]:
        if x["start"] >= t:
            x["start"] += dur
        if x["end"] > t:
            x["end"] += dur
    return f"Freeze frame {dur:.1f}s at {t:.1f}s"


def validate_new(a):
    k = a["type"]
    num = lambda key, d, lo, hi: min(hi, max(lo, float(d if a.get(key) is None else a[key])))
    v = {} if a.get("time") is None else {"time": num("time", 0, 0, 1e6)}
    if k == "afx":
        if a["name"] not in AFX:
            raise ValueError(a["name"])
        v.update(name=a["name"], value=num("value", 1, -12, 15))
    elif k == "freeze":
        v.update(duration=num("duration", 1.5, 0.2, 10), style=a.get("style") if a.get("style") in ("zoom", "gray") else "none")
    elif k == "slowmo":
        v.update(factor=num("factor", 0.5, 0.25, 1), mode="blend" if a.get("mode") == "blend" else "mci")
    elif k == "blur_box":
        v.update(x=num("x", 0, 0, 99), y=num("y", 60, 0, 99), w=num("w", 35, 1, 100), h=num("h", 30, 1, 100))
    return v


def apply_new(state, a):
    k, t = a["type"], a.get("time")
    if k == "afx":
        audio_fx.set_fx(state, a["name"], a["value"])
        return f"Audio {a['name']} {a['value']:g}"
    if k == "freeze":
        return freeze(state, state.get("_playhead", 0) if t is None else t, a["duration"], a["style"])
    if k == "slowmo":
        i = None if t is None else E.locate(state, t)[0]
        E.set_speed(state, a["factor"], i)
        for c in state["clips"] if i is None else [state["clips"][i]]:
            if not c.get("freeze"):
                c["smooth"] = a["mode"]
        return f"Smooth slow-mo {a['factor']}x"
    if k == "blur_box":
        for c in state["clips"]:
            c.setdefault("adj", {}).update(bx=a["x"], by=a["y"], bw=a["w"], bh=a["h"])
        return "Privacy blur box added"
    if k == "beats":
        return f"Found {audio_fx.detect_beats(state)} beats"
    return f"Saved {E.grab(state, state.get('_playhead', 0) if t is None else t)}"


def parse_new(c, t):
    def num(pattern, default):
        m = re.search(pattern, c)
        return float(m[1]) if m else default
    base = {} if t is None else {"time": t}
    fx = lambda name, value=1: {"type": "afx", "name": name, "value": value}
    if "freeze" in c:
        style = "gray" if re.search(r"gr[ae]y|black (and|&) white", c) else "zoom" if "zoom" in c else "none"
        return [{"type": "freeze", "duration": num(r"(?:for )?(\d*\.?\d+)\s*(?:s\b|sec)", 1.5), "style": style, **base}]
    if re.search(r"detect.*beat|beat.?(sync|marker)", c):
        return [{"type": "beats"}]
    if re.search(r"thumbnail|\bpng\b|(save|grab|export).*frame", c):
        return [{"type": "grab", **base}]
    if re.search(r"blur box|privacy|censor", c):
        return [{"type": "blur_box", **base}]
    if re.search(r"slow.?mo", c) and re.search(r"smooth|flow|blend|replay", c):
        return [{"type": "slowmo", "factor": num(r"(\d*\.?\d+)\s*x\b", 0.5), "mode": "blend" if "blend" in c else "mci", **base}]
    out = []
    if "bass boost" in c or "boost bass" in c:
        out.append(fx("bass", num(r"(\d+)\s*db", 8)))
    if re.search(r"echo|reverb", c):
        out.append(fx("echo"))
    if re.search(r"radio|walkie|comms", c):
        out.append(fx("radio"))
    if re.search(r"pitch|voice (up|down)|deep(er)? voice|chipmunk", c):
        out.append(fx("pitch", num(r"(\d+)\s*semi", 4) * (-1 if re.search(r"down|deep|lower", c) else 1)))
    if re.search(r"normali[sz]e|loudness|lufs", c):
        out.append(fx("normalize"))
    if "fade" in c and re.search(r"audio|music|sound", c):
        d, both = num(r"(\d*\.?\d+)\s*s", 1.0), not re.search(r"\b(in|out)\b", c)
        out += [fx("fade_" + k, d) for k in ("in", "out") if both or re.search(rf"\b{k}\b", c)]
    return out
