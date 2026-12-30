# SPDX-License-Identifier: GPL-3.0-or-later
"""Audio FX filter strings and beat detection."""
import subprocess
import numpy as np
import editor_engine as E


def chain(item):
    a, out = item.get("afx", {}), []
    if a.get("pitch"):
        r = 2 ** (a["pitch"] / 12)
        out.append(f"aresample=48000,asetrate={round(48000 * r)},aresample=48000,atempo={1 / r:.5f}")
    if a.get("bass"):
        out.append(f"bass=g={a['bass']}:f=100")
    if a.get("radio"):
        out.append("highpass=f=300,lowpass=f=3000,acrusher=bits=8:mode=log:mix=0.4")
    if a.get("echo"):
        out.append("aecho=0.8:0.85:60|140:0.35|0.2")
    return "".join("," + f for f in out)


def fades(item, length):
    a, out = item.get("afx", {}), ""
    for k in ("in", "out"):
        d = a.get("fade_" + k)
        if d:
            out += f",afade=t={k}:st={0 if k == 'in' else max(0, length - d):.3f}:d={d}"
    return out


def set_fx(state, name, value, index=None, kind="video"):
    if name == "normalize":
        state["normalize"] = bool(value)
        return
    if name == "bass" and value:
        value = min(15, max(3, value))
    elif name.startswith("fade") and value:
        value = min(5.0, max(0.2, value))
    clips, music = state["clips"], state["music"]
    if index is not None:
        targets = [(clips if kind == "video" else music)[index]]
    elif name == "fade_in":
        targets = clips[:1] + music
    elif name == "fade_out":
        targets = clips[-1:] + music
    else:
        targets = clips + music
    for x in targets:
        x.setdefault("afx", {})[name] = value


def detect_beats(state, index=None):
    """Store energy-onset times (timeline seconds) from a music item, else the first clip."""
    if state["music"]:
        m = state["music"][index or 0]
        offset, length = m["start"], m["out"] - m["in"]
    else:
        m = state["clips"][0]
        offset, length = 0.0, m["out"] - m["in"]
    r = subprocess.run([E.tool("ffmpeg"), "-v", "error", "-ss", str(m["in"]), "-t", str(length), "-i", m["path"],
                        "-vn", "-ac", "1", "-ar", "11025", "-f", "f32le", "-"],
                       capture_output=True, creationflags=E.NO_WINDOW)
    y, hop = np.frombuffer(r.stdout, np.float32), 512
    n = len(y) // hop
    if n < 2:
        raise ValueError("No audio to analyze.")
    env = np.sqrt((y[:n * hop].reshape(n, hop) ** 2).mean(1))
    onset = np.maximum(np.diff(env, prepend=env[0]), 0)
    limit, peaks = onset.mean() + 1.5 * onset.std(), []
    for i in np.argsort(onset)[::-1]:
        if onset[i] <= limit:
            break
        if all(abs(i - j) * hop / 11025 > 0.3 for j in peaks):
            peaks.append(i)
    rate = m.get("speed", 1.0)
    state["beats"] = sorted(round(offset + float(i) * hop / 11025 / rate, 3) for i in peaks)
    return len(peaks)
