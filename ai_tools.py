# SPDX-License-Identifier: GPL-3.0-or-later
"""Local AI tools: faster-whisper captions and FFmpeg silence detection."""
import importlib.util, os, re, tempfile, wave
from pathlib import Path
from editor_engine import cut_range, run, starts, tool

_models = {}
_dll_dirs = {}


def _add_cuda_dlls():
    """Let Windows find the DLLs from the nvidia-cublas-cu12 and nvidia-cudnn-cu12 wheels."""
    spec = importlib.util.find_spec("nvidia")
    for root in (spec.submodule_search_locations or []) if spec else []:
        for lib in ("cublas", "cudnn"):
            folder = str(Path(root, lib, "bin"))
            if folder not in _dll_dirs and os.path.isdir(folder):
                _dll_dirs[folder] = os.add_dll_directory(folder)
                os.environ["PATH"] = folder + os.pathsep + os.environ.get("PATH", "")


def _whisper(wav, device):
    import numpy as np
    _add_cuda_dlls()
    from faster_whisper import WhisperModel
    if device not in _models:
        _models[device] = WhisperModel("base", device=device,
                                       compute_type="float16" if device == "cuda" else "int8")
    with wave.open(wav) as f:  # pass samples directly: newer PyAV breaks faster-whisper's file decoder
        samples = np.frombuffer(f.readframes(f.getnframes()), np.int16).astype(np.float32) / 32768
    segments, _ = _models[device].transcribe(samples, vad_filter=True, word_timestamps=True)
    return [w for s in segments for w in (s.words or [])]


def transcribe(path, start, end):
    """Caption chunks in source seconds. Uses the GPU if its CUDA libraries are present."""
    with tempfile.TemporaryDirectory() as tmp:
        wav = str(Path(tmp, "speech.wav"))
        r = run([tool("ffmpeg"), "-y", "-v", "error", "-ss", str(start), "-t", str(end - start), "-i", path,
                 "-vn", "-ac", "1", "-ar", "16000", wav])
        if r.returncode:
            raise RuntimeError(f"Couldn't extract audio: {r.stderr[-400:]}")
        try:
            words = _whisper(wav, "cuda")
        except Exception:  # missing cuBLAS/cuDNN DLLs only show up at run time
            _models.pop("cuda", None)
            words = _whisper(wav, "cpu")
    chunks = []
    for w in words:
        a, b, text = start + w.start, start + w.end, w.word.strip()
        last = chunks[-1] if chunks else None
        if last and len(last["text"].split()) < 5 and a - last["end"] < 0.6 and b - last["start"] < 2.8 \
                and not last["text"].endswith((".", "?", "!")):
            last["text"] += " " + text
            last["end"] = b
        else:
            chunks.append({"start": a, "end": b, "text": text})
    return chunks


def detect_silence(path, start, end, db=-35.0, minimum=0.6):
    r = run([tool("ffmpeg"), "-hide_banner", "-nostats", "-ss", str(start), "-t", str(end - start), "-i", path,
             "-vn", "-af", f"silencedetect=noise={db}dB:d={minimum}", "-f", "null", "-"])
    if r.returncode:
        raise RuntimeError(f"Silence detection failed: {r.stderr[-400:]}")
    begins = [float(x) for x in re.findall(r"silence_start: (-?[\d.]+)", r.stderr)]
    ends = [float(x) for x in re.findall(r"silence_end: (-?[\d.]+)", r.stderr)]
    ends += [end - start] * (len(begins) - len(ends))
    return [(start + max(0, a), start + min(end - start, b)) for a, b in zip(begins, ends)]


def remove_silence(state, db=-35.0, minimum=0.6, pad=0.12, detect=detect_silence):
    """Cut quiet gaps from every clip. Returns seconds removed."""
    ranges = []
    for s, c in zip(starts(state), state["clips"]):
        if not c["audio"]:
            continue
        for a, b in detect(c["path"], c["in"], c["out"], db, minimum):
            a = a + pad if a > c["in"] + 0.05 else a  # keep a breath next to speech
            b = b - pad if b < c["out"] - 0.05 else b
            if b - a > 0.05:
                ranges.append((s + (a - c["in"]) / c["speed"], s + (b - c["in"]) / c["speed"]))
    removed = 0.0
    for a, b in sorted(ranges, reverse=True):
        if cut_range(state, a, b):
            removed += b - a
    return removed
