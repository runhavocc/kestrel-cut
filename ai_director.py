# SPDX-License-Identifier: GPL-3.0-or-later
"""Prompt -> validated timeline actions, via local Ollama or an offline rule parser."""
import json, re, shutil, subprocess, urllib.request
import ai_tools
import editor_engine as E
import fx_engine as FX

URL = "http://localhost:11434"
SYSTEM = """You convert video editing requests into JSON. Reply only with {"actions":[...]}.
Times are numbers in seconds on the current timeline. Include only what was asked for. Allowed actions:
{"type":"trim","start":s,"end":s}  keep only this range
{"type":"cut_range","start":s,"end":s}  remove this range
{"type":"split_at","time":s}
{"type":"speed","factor":0.25-4}
{"type":"crop_aspect","aspect":"16:9"|"9:16"|"1:1","mode":"blur"|"crop"}  mode is "blur" unless the user asks to crop or center
{"type":"add_text","text":"...","start":s,"end":s,"color":"white"|"yellow","position":"top"|"center"|"bottom"}
{"type":"auto_captions","color":"white"|"yellow"}
{"type":"remove_silence","threshold_db":-35,"min_silence":0.6}
{"type":"color_boost","enabled":true}
{"type":"volume","level":0-2,"target":"video"|"music"}
{"type":"fade","in":seconds,"out":seconds}""" + FX.PROMPT
ORDER = {"split_at": 0, "cut_range": 1, "trim": 2, "remove_silence": 3, "speed": 4, "slowmo": 4, "freeze": 4.5, "beats": 6, "grab": 7}


def models():
    """Installed Ollama model names, or None when Ollama isn't running."""
    try:
        with urllib.request.urlopen(URL + "/api/tags", timeout=2) as r:
            return [m["name"] for m in json.load(r).get("models", [])]
    except (OSError, ValueError):
        return None


def start_ollama():
    exe = shutil.which("ollama")
    if exe:
        subprocess.Popen([exe, "serve"], creationflags=E.NO_WINDOW, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL)
    return bool(exe)


def ask_ollama(model, prompt, total):
    body = {"model": model, "stream": False, "format": "json", "think": False, "options": {"temperature": 0},
            "messages": [{"role": "system", "content": SYSTEM},
                         {"role": "user", "content": f"Timeline length: {total:.2f} s. Request: {prompt}"}]}

    def post():
        req = urllib.request.Request(URL + "/api/chat", json.dumps(body).encode(),
                                     {"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=120) as r:
            return json.load(r)["message"]["content"]
    try:
        text = post()
    except urllib.error.HTTPError:
        body.pop("think")  # some models or older servers reject it
        text = post()
    return validate(json.loads(text))


def validate(data):
    """Keep only known actions with sane values. Raises ValueError if nothing usable remains."""
    items = data.get("actions") if isinstance(data, dict) else data
    out = []
    num = lambda v, lo, hi: min(hi, max(lo, float(v)))
    pick = lambda v, allowed: v if v in allowed else allowed[0]
    for a in items if isinstance(items, list) else []:
        try:
            kind = a["type"]
            if kind in ("trim", "cut_range"):
                s, e = num(a["start"], 0, 1e6), num(a["end"], 0, 1e6)
                if e <= s:
                    continue
                v = {"start": s, "end": e}
            elif kind == "split_at":
                v = {"time": num(a["time"], 0, 1e6)}
            elif kind == "speed":
                v = {"factor": num(a["factor"], 0.25, 4)}
            elif kind == "crop_aspect":
                v = {"aspect": {"16:9": "16:9", "9:16": "9:16", "1:1": "1:1"}[a["aspect"]],
                     "mode": pick(a.get("mode"), ["blur", "crop"])}
            elif kind == "add_text":
                v = {"text": str(a["text"])[:200], "color": pick(a.get("color"), ["white", "yellow"]),
                     "position": pick(a.get("position"), ["bottom", "top", "center"]),
                     "start": num(a.get("start") or 0, 0, 1e6),
                     "end": None if a.get("end") is None else num(a["end"], 0, 1e6)}
            elif kind == "auto_captions":
                v = {"color": pick(a.get("color"), ["white", "yellow"])}
            elif kind == "remove_silence":
                v = {"threshold_db": num(a.get("threshold_db", -35), -70, -10),
                     "min_silence": num(a.get("min_silence", 0.6), 0.2, 10)}
            elif kind == "color_boost":
                v = {"enabled": a.get("enabled", True) is not False}
            elif kind == "volume":
                v = {"level": num(a["level"], 0, 2), "target": pick(a.get("target"), ["video", "music"])}
            elif kind == "fade":
                v = {"in": num(a.get("in") or 0, 0, 10), "out": num(a.get("out") or 0, 0, 10)}
            elif kind in FX.KINDS:
                v = FX.validate(a)
            else:
                continue
            out.append({"type": kind, **v})
        except (KeyError, TypeError, ValueError):
            continue
    if not out:
        raise ValueError("No usable edit actions.")
    return out


T = r"(\d+(?::\d+){1,2}(?:\.\d+)?|\d+(?:\.\d+)?(?:\s*(?:seconds?|secs?|s|minutes?|mins?|m)\b)?)"


def seconds(text):
    if ":" in text:
        total = 0.0
        for part in text.split(":"):
            total = total * 60 + float(part)
        return total
    value = float(re.match(r"[\d.]+", text).group())
    return value * 60 if re.search(r"\d\s*m", text) else value


def parse_offline(prompt, total):
    """Rule-based parser. Returns (actions, clauses it did not understand)."""
    quotes = []
    text = re.sub(r"[\"“](.+?)[\"”]|(?<!\w)'(.+?)'(?!\w)",
                  lambda m: quotes.append(m[1] or m[2]) or f" QUOTE{len(quotes) - 1} ", prompt)
    actions, unknown = [], []
    for raw in re.split(r",|;|&|\band\b|\bthen\b|\.(?!\d)", text, flags=re.I):
        c, found = raw.strip().lower(), []
        if not c:
            continue
        add = lambda kind, **v: found.append({"type": kind, **v})
        extra = FX.parse_clause(c, FX.parse_time(prompt))
        if extra:
            actions += extra
            continue
        aspect = re.search(r"9:16|tik ?tok|vertical|shorts|reels?\b|1:1|square|16:9|landscape|widescreen", c)
        if aspect:
            a = aspect[0]
            ratio = "1:1" if a in ("1:1", "square") else "16:9" if a in ("16:9", "landscape", "widescreen") else "9:16"
            if "9:16" in c or re.search(r"tik ?tok|vertical|shorts", c):
                ratio = "9:16"
            add("crop_aspect", aspect=ratio, mode="crop" if re.search(r"crop|cent(?:er|re)", c) else "blur")
            c = re.sub(r"\b(16:9|9:16|1:1)\b", " ", c)
        color = "yellow" if "yellow" in c else "white"
        title = re.search(r"quote(\d+)", c)
        span = re.search(T + r"\s*(?:to|-|–|until)\s*" + T, c)
        keep = re.search(r"\b(keep|trim to)\b", c) or re.match(r"trim\b", c)
        cut = re.search(r"\b(cut|remove|delete|drop)\b", c)
        edge = re.search(r"\b(first|last)\s+" + T, c)
        if title and re.search(r"text|title|caption|say", c):
            pos = "top" if "top" in c else "center" if re.search("cent|middle", c) else "bottom"
            add("add_text", text=quotes[int(title[1])], color=color, position=pos,
                start=seconds(span[1]) if span else 0, end=seconds(span[2]) if span else None)
        elif re.search(r"silen|dead ?air|quiet (parts|gaps)", c):
            add("remove_silence", threshold_db=-35, min_silence=0.6)
        elif re.search(r"caption|subtitle", c):
            add("auto_captions", color=color)
        elif edge and (keep or cut):
            n = seconds(edge[2])
            a, b = (0, n) if edge[1] == "first" else (max(0, total - n), total)
            add("trim" if keep else "cut_range", start=a, end=b)
        elif span and (keep or cut):
            add("trim" if keep else "cut_range", start=seconds(span[1]), end=seconds(span[2]))
        elif re.search(r"split|razor", c) and re.search(T, c):
            add("split_at", time=seconds(re.search(T, c)[1]))
        speed = re.search(r"(\d*\.?\d+)\s*x\b", c)
        if speed:
            add("speed", factor=float(speed[1]))
        elif re.search(r"speed up|faster", c):
            add("speed", factor=1.5)
        elif re.search(r"slow ?(down|mo)|slower", c):
            add("speed", factor=0.5)
        if re.search(r"colou?rs?\b.*(boost|pop)|(boost|enhance|punch).*colou?r|vibrant|saturat", c):
            add("color_boost", enabled=True)
        percent = re.search(r"(\d+)\s*%", c)
        target = "music" if "music" in c else "video"
        if re.search(r"\bmute\b", c):
            add("volume", level=0, target=target)
        elif percent and re.search("volume|music|audio", c):
            add("volume", level=int(percent[1]) / 100, target=target)
        elif re.search("louder|quieter", c):
            add("volume", level=1.5 if "louder" in c else 0.5, target=target)
        if "fade" in c:
            d = re.search(r"(\d*\.?\d+)\s*s", c)
            d = float(d[1]) if d else 1.0
            both = not re.search(r"\b(in|out)\b", c)
            add("fade", **{"in": d if both or re.search(r"\bin\b", c) else 0,
                           "out": d if both or re.search(r"\bout\b", c) else 0})
        actions += found
        if not found:
            unknown.append(raw.strip())
    return actions, unknown


def plan(prompt, total, model=None):
    """Returns (actions, source label, notes)."""
    notes = []
    if model:
        try:
            actions = ask_ollama(model, prompt, total)
            if not re.search(r"crop(?!.?aspect)|cent(?:er|re)", prompt, re.I):
                for a in actions:
                    if a["type"] == "crop_aspect":
                        a["mode"] = "blur"  # small models pick crop unasked
            return actions, model, notes
        except Exception as e:
            notes.append(f"Ollama failed ({e}); used the offline parser.")
    actions, unknown = parse_offline(prompt, total)
    notes += [f"Not understood: “{u}”" for u in unknown]
    if not actions:
        raise ValueError("I couldn't find an edit in that. Try “cut 0:10 to 0:22” or “make it vertical”.")
    return validate(actions), "offline parser", notes


def apply(state, actions, transcribe=ai_tools.transcribe, cancel=None):
    """Edit state in place and return a log line per action."""
    log = []
    cuts = [a for a in actions if a["type"] == "transition" and a.get("time") is None]
    for k, a in enumerate(cuts):
        a["slot"] = (k, len(cuts))  # several transitions alternate across the cuts
    # Time-based edits run first, later ranges first, so earlier timestamps stay valid.
    for a in sorted(actions, key=lambda a: (ORDER.get(a["type"], 5), -a.get("start", a.get("time", 0)))):
        kind, total = a["type"], E.duration(state)
        if kind == "cut_range":
            ok = E.cut_range(state, a["start"], a["end"])
            log.append(f"Cut {a['start']:.1f}s–{a['end']:.1f}s" if ok else "Cut range is outside the timeline")
        elif kind == "trim":
            if a["start"] >= total:
                log.append("Trim range is outside the timeline")
                continue
            E.cut_range(state, a["end"], total)
            E.cut_range(state, 0, a["start"])
            log.append(f"Kept {a['start']:.1f}s–{min(a['end'], total):.1f}s")
        elif kind == "split_at":
            log.append(f"Split at {a['time']:.1f}s" if E.split_at(state, a["time"]) else "Nothing to split there")
        elif kind == "speed":
            E.set_speed(state, a["factor"])
            log.append(f"Speed {a['factor']}x")
        elif kind == "crop_aspect":
            state["aspect"], state["fill"] = a["aspect"], a["mode"]
            log.append(f"Aspect {a['aspect']}" + (f" ({a['mode']} fill)" if a["aspect"] != "16:9" else ""))
        elif kind == "add_text":
            start = min(a["start"], max(0, total - 0.1))
            end = total if a["end"] is None else a["end"]
            state["texts"].append({"text": a["text"], "color": a["color"], "position": a["position"],
                                   "start": start, "end": max(start + 0.5, end)})
            log.append(f"Added text “{a['text']}”")
        elif kind == "auto_captions":
            count = 0
            for c in state["clips"]:
                if cancel and cancel.is_set():
                    raise RuntimeError("Cancelled.")
                if c["audio"]:
                    c["captions"] = [{**x, "color": a["color"], "position": "bottom"}
                                     for x in transcribe(c["path"], c["in"], c["out"])]
                    count += len(c["captions"])
            log.append(f"Added {count} {a['color']} caption blocks" if count else "No speech found to caption")
        elif kind == "remove_silence":
            removed = ai_tools.remove_silence(state, a["threshold_db"], a["min_silence"])
            log.append(f"Removed {removed:.1f}s of silence")
        elif kind in FX.KINDS:
            log.append(FX.apply(state, a))
        elif kind == "color_boost":
            for c in state["clips"]:
                c["boost"] = a["enabled"]
            log.append("Color boost " + ("on" if a["enabled"] else "off"))
        elif kind == "volume":
            for c in state["clips" if a["target"] == "video" else "music"]:
                c["volume"] = a["level"]
            log.append(f"{a['target'].title()} volume {a['level']:.0%}")
        elif kind == "fade" and state["clips"]:
            state["clips"][0]["fade_in"] = a["in"] or state["clips"][0]["fade_in"]
            state["clips"][-1]["fade_out"] = a["out"] or state["clips"][-1]["fade_out"]
            log.append(f"Fade in {a['in']}s, out {a['out']}s")
    return log
