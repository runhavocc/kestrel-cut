# SPDX-License-Identifier: GPL-3.0-or-later
"""KestrelCut main window: preview, transport, timeline, AI Director and export."""
import sys
import copy, threading
from pathlib import Path
from PyQt6.QtCore import Qt, QTimer, QUrl, QSizeF, pyqtSignal
from PyQt6.QtGui import QBrush, QColor, QFont, QPainter, QPainterPath, QPen, QShortcut, QKeySequence, QIcon
from PyQt6.QtMultimedia import QMediaPlayer, QAudioOutput
from PyQt6.QtMultimediaWidgets import QGraphicsVideoItem
from PyQt6.QtWidgets import *
import ai_director as AI
import editor_engine as E
import audio_fx as AU
import fx_engine as FX
import project_manager
import sfx_studio
import winsound
from timeline import Timeline
import theme_manager

BASE = Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent
CLIPS = Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent.parent / "KestrelClip" / "clips"
PILLS = ["Cut dead silence", "Add bold captions", "Make 9:16 TikTok vertical", "Speed up 1.5x & boost colors"]
FILTER = "Media (*.mp4 *.mkv *.webm *.mov *.mp3 *.wav)"


def button(text, slot, name=None, tip=""):
    b = QPushButton(text)
    b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    b.clicked.connect(lambda _=False: slot())
    b.setToolTip(tip)
    if name:
        b.setObjectName(name)
    return b


def row(*widgets):
    h = QHBoxLayout()
    for w in widgets:
        h.addStretch() if w is None else h.addWidget(w)
    return h


class Preview(QGraphicsView):
    def __init__(self):
        super().__init__()
        self.setScene(QGraphicsScene(self))
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.frame = self.scene().addRect(0, 0, 1920, 1080, QPen(Qt.PenStyle.NoPen), QBrush(QColor("black")))
        self.frame.setFlag(QGraphicsItem.GraphicsItemFlag.ItemClipsChildrenToShape)
        self.video = QGraphicsVideoItem(self.frame)
        self.texts, self.shown, self.dims = [], None, (1920, 1080)
        self.setMinimumHeight(240)

    def set_canvas(self, aspect, fill):
        w, h = self.dims = E.canvas(aspect, 1080)
        self.frame.setRect(0, 0, w, h)
        self.scene().setSceneRect(0, 0, w, h)
        self.video.setSize(QSizeF(w, h))
        crop = aspect != "16:9" and fill == "crop"
        self.video.setAspectRatioMode(Qt.AspectRatioMode.KeepAspectRatioByExpanding if crop
                                      else Qt.AspectRatioMode.KeepAspectRatio)
        self.shown = None
        self.fit()

    def fit(self):
        self.fitInView(self.frame, Qt.AspectRatioMode.KeepAspectRatio)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.fit()

    def set_texts(self, texts):
        if texts == self.shown:
            return
        self.shown = texts
        for item in self.texts:
            self.scene().removeItem(item)
        self.texts = []
        w, h = self.dims
        font = QFont("Arial")
        font.setBold(True)
        font.setPixelSize(round(min(w, h) * 0.058))
        for x in texts:
            path = QPainterPath()
            path.addText(0, 0, font, x["text"])
            box = path.boundingRect()
            y = {"top": h * 0.11, "center": h / 2}.get(x.get("position"), h * 0.87)
            fill = QColor("#ffe500" if x.get("color") == "yellow" else "white")
            for pen, brush in ((QPen(QColor("black"), min(w, h) / 90), QBrush()),
                               (QPen(Qt.PenStyle.NoPen), QBrush(fill))):
                item = QGraphicsPathItem(path, self.frame)
                item.setPen(pen)
                item.setBrush(brush)
                scale = min(1.0, w * 0.92 / max(1, box.width()))
                item.setScale(scale)
                item.setPos(w / 2 - box.center().x() * scale, y)
                self.texts.append(item)


class Window(QMainWindow):
    post = pyqtSignal(object)

    def __init__(self):
        super().__init__()
        self.state, self.undo_stack, self.redo_stack = E.new_project(), [], []
        self.playhead, self.index, self.playing, self.busy = 0.0, 0, False, False
        self.current, self.pending, self.cancel, self.dirty, self.errors = None, None, threading.Event(), False, []
        self.post.connect(self.call)
        self.setWindowTitle("KestrelCut")
        self.setWindowIcon(QIcon(str(BASE / "launcher.ico")))
        self.setAcceptDrops(True)
        self.resize(1320, 860)
        split = QSplitter()
        self.setCentralWidget(split)
        split.addWidget(self.editor_side())
        split.addWidget(self.side_tabs())
        split.setSizes([950, 370])
        self.player, self.audio = QMediaPlayer(self), QAudioOutput(self)
        self.player.setAudioOutput(self.audio)
        self.player.setVideoOutput(self.preview.video)
        self.player.mediaStatusChanged.connect(self.media_status)
        self.player.errorOccurred.connect(lambda _, text: self.fail(f"Preview: {text}"))
        self.music, self.music_audio, self.music_path = QMediaPlayer(self), QAudioOutput(self), None
        self.music.setAudioOutput(self.music_audio)
        self.clock = QTimer(self, interval=30)
        self.clock.timeout.connect(self.tick)
        self.clock.start()
        for keys, slot in (("Ctrl+Z", self.undo), ("Ctrl+Y", self.redo)):
            QShortcut(QKeySequence(keys), self, activated=slot)
        self.refresh()
        self.refresh_models()
        self.theme = theme_manager.Theme(self, BASE)

    def call(self, fn):
        fn()

    # Layout
    def editor_side(self):
        self.outer = QWidget()
        outer = QVBoxLayout(self.outer)
        editor = self.editor = QWidget()
        editor.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        v = QVBoxLayout(editor)
        v.setContentsMargins(0, 0, 0, 0)
        self.aspect, self.fill = QComboBox(), QComboBox()
        for label, value in (("16:9 Landscape", "16:9"), ("9:16 Shorts / TikTok", "9:16"), ("1:1 Square", "1:1")):
            self.aspect.addItem(label, value)
        for label, value in (("Blurred background", "blur"), ("Center crop", "crop")):
            self.fill.addItem(label, value)
        self.aspect.activated.connect(lambda _: self.edit(lambda s: s.update(aspect=self.aspect.currentData())))
        self.fill.activated.connect(lambda _: self.edit(lambda s: s.update(fill=self.fill.currentData())))
        top = [button("Import media", self.browse, "primary")]
        if CLIPS.is_dir():
            top.append(button("KestrelClip clips", lambda: self.browse(CLIPS)))
        v.addLayout(row(*top, None, self.aspect, self.fill, button("Undo", self.undo, tip="Ctrl+Z"),
                        button("Redo", self.redo, tip="Ctrl+Y")))
        self.preview = Preview()
        v.addWidget(self.preview, 1)
        self.timecode = QLabel()
        self.play_button = button("Play", self.toggle, "primary", "Space")
        v.addLayout(row(None, button("Frame back", lambda: self.step(-1), tip="Left arrow"), self.play_button,
                        button("Frame forward", lambda: self.step(1), tip="Right arrow"), self.timecode, button("\U0001F4F7 Save PNG Frame", self.save_frame), None))
        self.freeze_time, self.freeze_style = QDoubleSpinBox(), QComboBox()
        self.freeze_time.setRange(0.2, 10)
        self.freeze_time.setValue(1.5)
        self.freeze_time.setSuffix(" s")
        self.freeze_style.addItems(["none", "zoom", "gray"])
        v.addLayout(row(button("Freeze frame", lambda: self.tool({"type": "freeze", "time": self.playhead,
                        "duration": self.freeze_time.value(), "style": self.freeze_style.currentText()})),
                        self.freeze_time, self.freeze_style,
                        button("Smooth 0.5x", lambda: self.tool({"type": "slowmo", "factor": 0.5, "mode": "mci", "time": self.playhead})),
                        button("Smooth 0.25x", lambda: self.tool({"type": "slowmo", "factor": 0.25, "mode": "mci", "time": self.playhead})),
                        button("Detect Beats", lambda: self.tool({"type": "beats"})), None))
        self.speed = QComboBox()
        for s in (0.25, 0.5, 0.75, 1.0, 1.25, 1.5, 2.0, 3.0, 4.0):
            self.speed.addItem(f"{s}x", s)
        self.speed.activated.connect(lambda _: self.edit(self.apply_speed))
        self.clip_volume, self.music_volume = self.volume("clips", "video"), self.volume("music", "music")
        v.addLayout(row(button("Split", self.split, tip="S"), button("Delete", self.delete, "danger", "Del"),
                        QLabel("Speed"), self.speed, QLabel("Clip volume"), self.clip_volume,
                        QLabel("Music volume"), self.music_volume))
        self.timeline = Timeline()
        self.timeline.seek.connect(self.seek)
        self.timeline.selected.connect(lambda ref: (setattr(self.timeline, "sel", ref), self.sync_controls()))
        self.timeline.begin_edit.connect(self.snapshot)
        self.timeline.edited.connect(self.refresh)
        self.timeline.rename.connect(self.rename)
        area = QScrollArea(widgetResizable=True)
        area.setWidget(self.timeline)
        area.setFixedHeight(self.timeline.minimumHeight() + 20)
        v.addWidget(area)
        v.addLayout(row(QLabel("AI tools", objectName="muted"),
                        button("Auto-captions", lambda: self.tool({"type": "auto_captions", "color": "white"})),
                        button("Auto-trim silence", lambda: self.tool(
                            {"type": "remove_silence", "threshold_db": -35, "min_silence": 0.6})),
                        button("Vertical: blur fill", lambda: self.vertical("blur")),
                        button("Vertical: crop", lambda: self.vertical("crop")), None))
        self.library = QComboBox()
        for kind, names in (("look", FX.LOOKS), ("fx", FX.FX), ("transition", FX.TRANSITIONS), ("sfx", sfx_studio.SOUNDS)):
            for n in names:
                self.library.addItem(f"{kind.upper()}: {n}", {"type": kind, "name": n})
        v.addLayout(row(self.library, button("Add at playhead", self.add_library), button("Play SFX", self.play_sfx),
                        button("Clear FX", self.clear_fx), None, button("Open project", self.open_project),
                        button("Save project", self.save_project)))
        for key, slot in (("Space", self.toggle), ("S", self.split), ("Del", self.delete),
                          ("Left", lambda: self.step(-1)), ("Right", lambda: self.step(1))):
            QShortcut(QKeySequence(key), editor, activated=slot,
                      context=Qt.ShortcutContext.WidgetWithChildrenShortcut)
        outer.addWidget(editor, 1)
        self.preset, self.codec = QComboBox(), QComboBox()
        self.preset.addItems(E.PRESETS)
        for label, value in (("H.264 NVENC", "h264_nvenc"), ("HEVC NVENC", "hevc_nvenc"),
                             ("H.264 CPU (x264)", "libx264")):
            self.codec.addItem(label, value)
        self.progress = QProgressBar()
        outer.addLayout(row(self.preset, self.codec, button("Export video", self.export, "primary"),
                            self.progress, button("Cancel", self.cancel.set, "danger")))
        return self.outer

    def creator_tab(self, key, specs):
        box = QWidget()
        form = QFormLayout(box)
        for name, label, lo, hi, default, div in specs:
            if hi == 1:
                w = QCheckBox()
                w.toggled.connect(lambda v, n=name: self.set_value(key, n, int(v)))
            else:
                w = QSlider(Qt.Orientation.Horizontal)
                w.setRange(lo, hi)
                w.setTracking(False)
                w.valueChanged.connect(lambda v, n=name, d=div: self.set_value(key, n, v / d))
            form.addRow(label, w)
            self.controls.append((key, name, w, default, div))
        return box

    def set_value(self, key, name, value):
        def fn(state):
            sel = self.timeline.sel
            index = sel[1] if sel and sel[0] == "video" else None
            if key == "afx":
                kind = sel[0] if sel and sel[0] in ("video", "music") else "video"
                AU.set_fx(state, name, value, sel[1] if sel and sel[0] == kind else None, kind)
            else:
                for c in state["clips"] if index is None else [state["clips"][index]]:
                    c.setdefault("adj", {})[name] = int(value)
        self.edit(fn)

    def side_tabs(self):
        self.controls = []
        tabs = QTabWidget()
        tabs.addTab(self.director_side(), "AI Director")
        tabs.addTab(self.creator_tab("afx", [
            ("bass", "Bass boost (dB)", 0, 15, 0, 1), ("pitch", "Pitch (semitones)", -12, 12, 0, 1),
            ("echo", "Echo / reverb", 0, 1, 0, 1), ("radio", "Radio comms", 0, 1, 0, 1),
            ("fade_in", "Audio fade in", 0, 50, 0, 10), ("fade_out", "Audio fade out", 0, 50, 0, 10),
            ("normalize", "Normalize -14 LUFS", 0, 1, 0, 1)]), "Audio FX")
        tabs.addTab(self.creator_tab("adj", [
            (n, label, lo, hi, d, 1) for n, label, lo, hi, d in (
                ("brightness", "Brightness", -100, 100, 0), ("contrast", "Contrast", -100, 100, 0),
                ("saturation", "Saturation", -100, 100, 0), ("sharpen", "Sharpen", 0, 100, 0),
                ("vignette", "Vignette", 0, 100, 0), ("shake", "Camera shake", 0, 30, 0),
                ("zoom", "Zoom %", 100, 300, 100), ("zx", "Zoom focus X", 0, 100, 50), ("zy", "Zoom focus Y", 0, 100, 50),
                ("bx", "Blur box X %", 0, 100, 0), ("by", "Blur box Y %", 0, 100, 0),
                ("bw", "Blur box width %", 0, 100, 0), ("bh", "Blur box height %", 0, 100, 0))]), "Adjust")
        return tabs

    def director_side(self):
        panel = QFrame(objectName="card")
        v = QVBoxLayout(panel)
        v.addWidget(QLabel("AI Director", objectName="heroTitle"))
        self.model = QComboBox()
        v.addWidget(self.model)
        v.addLayout(row(button("Refresh models", self.refresh_models), button("Start Ollama", self.start_ollama)))
        self.prompt = QPlainTextEdit(placeholderText="Cut out 0:10 to 0:22, speed up 1.5x, add yellow "
                                                     "captions and convert to 9:16")
        self.prompt.setAcceptDrops(False)
        self.prompt.setFixedHeight(100)
        v.addWidget(self.prompt)
        for text in PILLS:
            v.addWidget(button(text.replace("&", "&&"), lambda t=text: self.prompt.setPlainText(t)))
        self.go = button("Apply edit", self.direct, "primary", "Ctrl+Enter")
        v.addWidget(self.go)
        QShortcut(QKeySequence("Ctrl+Return"), self.prompt, activated=self.direct)
        self.log_view = QPlainTextEdit(readOnly=True)
        v.addWidget(self.log_view, 1)
        return panel

    def volume(self, key, kind):
        s = QSlider(Qt.Orientation.Horizontal)
        s.setRange(0, 200)
        s.setTracking(False)

        def change(value):
            def fn(state):
                sel = self.timeline.sel
                chosen = [state[key][sel[1]]] if sel and sel[0] == kind else state[key]
                for item in chosen:
                    item["volume"] = value / 100
            self.edit(fn)
        s.valueChanged.connect(change)
        return s

    # State and history
    def log(self, text):
        self.log_view.appendPlainText(text)

    def fail(self, text):
        self.errors.append(text)
        self.log(text)

    def snapshot(self):
        self.undo_stack = self.undo_stack[-99:] + [copy.deepcopy(self.state)]
        self.redo_stack.clear()
        self.dirty = True

    def commit(self, new):
        if new != self.state:
            self.snapshot()
            self.state = new
            self.timeline.sel = None
            self.refresh()

    def edit(self, fn):
        if not self.busy:
            new = copy.deepcopy(self.state)
            fn(new)
            sel = self.timeline.sel
            self.commit(new)
            self.timeline.sel = sel if fn.__name__ != "<lambda>" else None
            self.sync_controls()

    def swap(self, source, target):
        if source and not self.busy:
            target.append(copy.deepcopy(self.state))
            self.state = source.pop()
            self.timeline.sel = None
            self.refresh()

    def undo(self):
        self.swap(self.undo_stack, self.redo_stack)

    def redo(self):
        self.swap(self.redo_stack, self.undo_stack)

    def refresh(self):
        self.pause()
        self.timeline.state = self.state
        self.preview.set_canvas(self.state["aspect"], self.state["fill"])
        self.aspect.setCurrentIndex(self.aspect.findData(self.state["aspect"]))
        self.fill.setCurrentIndex(self.fill.findData(self.state["fill"]))
        self.sync_controls()
        self.seek(min(self.playhead, E.duration(self.state)))

    def sync_controls(self):
        sel = self.timeline.sel
        for slider, key, kind in ((self.clip_volume, "clips", "video"), (self.music_volume, "music", "music")):
            items = self.state[key]
            i = sel[1] if sel and sel[0] == kind and sel[1] < len(items) else 0
            slider.blockSignals(True)
            slider.setValue(round(items[i]["volume"] * 100) if items else 100)
            slider.blockSignals(False)
        clips = self.state["clips"]
        i = sel[1] if sel and sel[0] == "video" and sel[1] < len(clips) else 0
        self.speed.setCurrentIndex(self.speed.findData(clips[i]["speed"] if clips else 1.0))
        for key, name, w, default, div in self.controls:
            item = clips[i] if clips else {}
            if key == "afx" and sel and sel[0] == "music" and sel[1] < len(self.state["music"]):
                item = self.state["music"][sel[1]]
            value = self.state.get(name, False) if name == "normalize" else item.get(key, {}).get(name, default)
            w.blockSignals(True)
            w.setChecked(bool(value)) if isinstance(w, QCheckBox) else w.setValue(round(value * div))
            w.blockSignals(False)
        self.timeline.update()

    # Editing
    def browse(self, folder=None):
        paths, _ = QFileDialog.getOpenFileNames(self, "Import media", str(folder or Path.home()), FILTER)
        self.add_files(paths)

    def add_files(self, paths):
        if self.busy:
            return
        new = copy.deepcopy(self.state)
        for p in paths:
            if Path(p).suffix.lower() not in E.VIDEO_EXT | E.AUDIO_EXT:
                self.log(f"Unsupported file: {Path(p).name}")
                continue
            try:
                E.add_media(new, p, self.playhead if new["clips"] else 0)
                self.log(f"Imported {Path(p).name}")
            except (ValueError, RuntimeError, OSError) as e:
                self.fail(str(e))
        self.commit(new)

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        self.add_files([u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()])

    def split(self):
        near = [b for b in self.state.get("beats", []) if abs(b - self.playhead) < 0.15]
        t = min(near, key=lambda b: abs(b - self.playhead)) if near else self.playhead
        self.edit(lambda s: E.split_at(s, t))

    def save_frame(self):
        try:
            self.log(f"Saved {E.grab(self.state, self.playhead)}")
        except (ValueError, RuntimeError, OSError) as e:
            self.fail(str(e))

    def delete(self):
        ref = self.timeline.sel
        if not ref:
            return

        def remove(s):
            if ref[0] == "video":
                a = E.starts(s)[ref[1]]
                E.cut_range(s, a, a + E.length(s["clips"][ref[1]]))
            elif ref[0] == "caption":
                del s["clips"][ref[1]]["captions"][ref[2]]
            else:
                del s["music" if ref[0] == "music" else "texts"][ref[1]]
        self.timeline.sel = None
        self.edit(remove)

    def apply_speed(self, state):
        sel = self.timeline.sel
        E.set_speed(state, self.speed.currentData(), sel[1] if sel and sel[0] == "video" else None)

    def rename(self, ref):
        item = (self.state["texts"][ref[1]] if ref[0] == "text"
                else self.state["clips"][ref[1]]["captions"][ref[2]])
        text, ok = QInputDialog.getText(self, "Edit text", "Text", text=item["text"])
        if ok and text.strip():
            def change(s):
                target = s["texts"][ref[1]] if ref[0] == "text" else s["clips"][ref[1]]["captions"][ref[2]]
                target["text"] = text.strip()
            self.edit(change)

    # FX library and projects
    def add_library(self):
        a = dict(self.library.currentData(), time=self.playhead, duration=0.5)
        if a["type"] == "look" or a["name"] in FX.SIMPLE or a["name"] in ("zoom", "pan"):
            del a["time"]
        self.tool(FX.validate(a) | {"type": a["type"]})

    def play_sfx(self):
        a = self.library.currentData()
        if a["type"] == "sfx":
            winsound.PlaySound(str(sfx_studio.path(a["name"])), winsound.SND_FILENAME | winsound.SND_ASYNC)

    def clear_fx(self):
        def clear(s):
            for c in s["clips"]:
                for key in ("look", "fx", "trans", "adj", "afx", "smooth"):
                    c.pop(key, None)
        self.edit(clear)

    def save_project(self):
        path, _ = QFileDialog.getSaveFileName(self, "Save project", "project.kcut", "KestrelCut (*.kcut)")
        if path:
            project_manager.save(self.state, path)
            self.dirty = False
            self.log(f"Saved {path}")

    def open_project(self):
        path, _ = QFileDialog.getOpenFileName(self, "Open project", "", "KestrelCut (*.kcut)")
        if path and not self.busy:
            try:
                self.commit(project_manager.load(path))
            except (ValueError, KeyError, OSError) as e:
                self.fail(str(e))

    # Playback
    def toggle(self):
        if self.playing:
            return self.pause()
        total = E.duration(self.state)
        if total:
            self.playing = True
            self.play_button.setText("Pause")
            self.seek(0 if self.playhead >= total - 0.05 else self.playhead)

    def pause(self):
        self.playing = False
        if hasattr(self, "player"):
            self.player.pause()
            self.music.pause()
            self.play_button.setText("Play")

    def step(self, direction):
        self.pause()
        self.seek(self.playhead + direction / 30)

    def seek(self, t):
        self.playhead = max(0.0, min(t, E.duration(self.state)))
        if not hasattr(self, "player"):
            return
        i, src = E.locate(self.state, self.playhead)
        if i is None:
            self.current = self.pending = None
            self.player.setSource(QUrl())
        else:
            self.index, clip = i, self.state["clips"][i]
            self.player.setPlaybackRate(clip["speed"])
            self.audio.setVolume(min(1.0, clip["volume"]))
            if clip["path"] != self.current:
                self.current, self.pending = clip["path"], int(src * 1000)
                self.player.setSource(QUrl.fromLocalFile(clip["path"]))
            elif self.pending is not None:
                self.pending = int(src * 1000)
            else:
                self.player.setPosition(int(src * 1000))
                self.run_video()
        self.show_time()

    def media_status(self, status):
        if self.pending is not None and status in (QMediaPlayer.MediaStatus.LoadedMedia,
                                                   QMediaPlayer.MediaStatus.BufferedMedia):
            ms, self.pending = self.pending, None
            self.player.setPosition(ms)
            self.run_video()

    def run_video(self):
        frozen = self.state["clips"][self.index].get("freeze")
        self.player.play() if self.playing and not frozen else self.player.pause()

    def tick(self):
        if not self.playing or self.pending is not None or not self.state["clips"]:
            return
        clip, start = self.state["clips"][self.index], E.starts(self.state)[self.index]
        pos = self.player.position() / 1000
        if clip.get("freeze"):
            pos = clip["in"] + self.playhead - start + 0.03
        if pos >= clip["out"] - 0.03 or (not clip.get("freeze") and self.player.mediaStatus() == QMediaPlayer.MediaStatus.EndOfMedia):
            if self.index + 1 < len(self.state["clips"]):
                self.seek(start + E.length(clip) + 0.001)
            else:
                self.playhead = E.duration(self.state)
                self.pause()
        else:
            self.playhead = start + max(0, pos - clip["in"]) / clip["speed"]
        self.show_time()

    def show_time(self):
        clock = lambda t: f"{int(t // 60):02}:{t % 60:05.2f}"
        self.timecode.setText(f"{clock(self.playhead)} / {clock(E.duration(self.state))}")
        self.timeline.playhead = self.playhead
        self.timeline.update()
        self.preview.set_texts([x for x in E.all_texts(self.state) if x["start"] <= self.playhead < x["end"]])
        m = next((m for m in self.state["music"]
                  if m["start"] <= self.playhead < m["start"] + m["out"] - m["in"]), None)
        if not m or not self.playing:
            self.music.pause()
            return
        if m["path"] != self.music_path:
            self.music_path = m["path"]
            self.music.setSource(QUrl.fromLocalFile(m["path"]))
        target = int((m["in"] + self.playhead - m["start"]) * 1000)
        self.music_audio.setVolume(min(1.0, m["volume"]))
        if abs(self.music.position() - target) > 300:
            self.music.setPosition(target)
        if self.music.playbackState() != QMediaPlayer.PlaybackState.PlayingState:
            self.music.play()

    # Background work
    def job(self, work, done):
        """Run work() off the UI thread. Editing is locked until it finishes."""
        if self.busy:
            return
        self.pause()
        self.busy = True
        self.cancel.clear()
        self.editor.setEnabled(False)
        self.go.setEnabled(False)

        def finish(fn):
            self.busy = False
            self.editor.setEnabled(True)
            self.go.setEnabled(True)
            fn()

        def target():
            try:
                result = work()
                self.post.emit(lambda: finish(lambda: done(result)))
            except Exception as e:
                message = str(e) or type(e).__name__
                self.post.emit(lambda: finish(lambda: self.fail(message)))
        threading.Thread(target=target, daemon=True).start()

    def run_edit(self, planner):
        if not self.state["clips"]:
            return self.log("Import a video first.")
        new = copy.deepcopy(self.state)

        new["_playhead"] = self.playhead

        def work():
            actions, source, notes = planner(E.duration(new))
            lines = AI.apply(new, actions, cancel=self.cancel)
            new.pop("_playhead", None)
            return source, notes, actions, lines

        def done(result):
            source, notes, actions, lines = result
            self.commit(new)
            self.log(f"\nVia {source}")
            for line in notes + lines:
                self.log("• " + line)
            for a in actions:
                self.log("   " + ", ".join(f"{k}={v}" for k, v in a.items()))
        self.log("Working… (first captions download the Whisper base model)")
        self.job(work, done)

    def direct(self):
        prompt, model = self.prompt.toPlainText().strip(), self.model.currentData()
        if prompt and not self.busy:
            self.log(f"\n> {prompt}")
            self.run_edit(lambda total: AI.plan(prompt, total, model))

    def tool(self, action):
        self.run_edit(lambda total: ([action], "AI tools", []))

    def vertical(self, fill):
        self.tool({"type": "crop_aspect", "aspect": "9:16", "mode": fill})

    def refresh_models(self):
        def work():
            found = AI.models()

            def show():
                self.model.clear()
                for name in found or []:
                    self.model.addItem(f"Ollama: {name}", name)
                why = "not running" if found is None else "no models installed" if not found else "not used"
                self.model.addItem(f"Offline parser (Ollama {why})", None)
            self.post.emit(show)
        threading.Thread(target=work, daemon=True).start()

    def start_ollama(self):
        if AI.start_ollama():
            QTimer.singleShot(3000, self.refresh_models)
        else:
            self.log("Ollama isn't installed or isn't on PATH.")

    def export(self):
        if self.busy:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Export video", str(Path.home() / "Videos/kestrelcut.mp4"),
                                              "MP4 video (*.mp4)")
        if not path:
            return
        path = str(Path(path).with_suffix(".mp4"))
        state, preset, codec = copy.deepcopy(self.state), self.preset.currentText(), self.codec.currentData()
        report = lambda f: self.post.emit(lambda: self.progress.setValue(int(f * 100)))

        def done(used):
            self.progress.setValue(100)
            self.dirty = False
            self.log(f"Exported with {used}: {path}")
        self.progress.setValue(0)
        self.job(lambda: E.export(state, path, preset, codec, report, self.cancel), done)

    def closeEvent(self, e):
        if self.dirty and self.state["clips"] and QMessageBox.question(
                self, "Close KestrelCut", "Unexported edits will be lost. Close anyway?"
        ) != QMessageBox.StandardButton.Yes:
            return e.ignore()
        self.cancel.set()
        e.accept()
