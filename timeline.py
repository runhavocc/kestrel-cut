# SPDX-License-Identifier: GPL-3.0-or-later
"""QPainter multi-track timeline: seek, select, drag, trim."""
from pathlib import Path
from PyQt6.QtCore import Qt, QRectF, pyqtSignal
from PyQt6.QtGui import QColor, QPainter, QPen
from PyQt6.QtWidgets import QWidget
import editor_engine as E
import theme_manager

LEFT, RULER, ROW = 62, 22, 46
TRACKS = {"video": 0, "music": 1, "text": 2, "caption": 2}


class Timeline(QWidget):
    seek = pyqtSignal(float)
    selected = pyqtSignal(object)
    begin_edit = pyqtSignal()
    edited = pyqtSignal()
    rename = pyqtSignal(object)

    def __init__(self):
        super().__init__()
        self.state, self.playhead, self.sel, self.drag, self.zoom = E.new_project(), 0.0, None, None, 1.0
        self.setMinimumHeight(RULER + ROW * 3 + 8)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)

    def span(self):
        music = [m["start"] + m["out"] - m["in"] for m in self.state["music"]]
        return max([10.0, E.duration(self.state), *music]) * 1.05

    def scale(self):
        if self.drag:  # hold the scale still while dragging
            return self.drag["scale"]
        return max(1, self.width() - LEFT) / self.span()

    def items(self):
        """(ref, track, start, end, label)"""
        for i, (s, c) in enumerate(zip(E.starts(self.state), self.state["clips"])):
            extra = f"  {c['speed']}x" if c["speed"] != 1 else ""
            yield ("video", i), "video", s, s + E.length(c), Path(c["path"]).stem + extra
        for i, m in enumerate(self.state["music"]):
            yield ("music", i), "music", m["start"], m["start"] + m["out"] - m["in"], Path(m["path"]).stem
        for x in E.all_texts(self.state):
            yield x["ref"], x["ref"][0], x["start"], x["end"], x["text"]

    def rect_for(self, track, start, end):
        k = self.scale()
        return QRectF(LEFT + start * k, RULER + TRACKS[track] * ROW + 3, max(3, (end - start) * k - 1), ROW - 6)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QColor("#111318"))
        p.setPen(QColor("#929bb0"))
        for row, name in enumerate(("Video", "Audio", "Text")):
            p.drawText(8, RULER + row * ROW + 28, name)
            p.fillRect(LEFT, RULER + row * ROW + 2, self.width() - LEFT, ROW - 4, QColor("#1a1e28"))
        k = self.scale()
        step = next((s for s in (1, 2, 5, 10, 15, 30, 60, 120, 300, 600) if s * k >= 55), 1800)
        for t in range(0, int(self.span()) + step, step):
            p.drawText(int(LEFT + t * k) + 2, 15, f"{t // 60}:{t % 60:02}")
        colors = {"video": "#2c6e7c", "music": "#4d4690", "text": "#8a5a2b", "caption": "#6f6a2c"}
        for ref, track, a, b, label in self.items():
            r = self.rect_for(track, a, b)
            p.setBrush(QColor(colors[track]))
            p.setPen(QPen(QColor(theme_manager.accent() if ref == self.sel else "#394256"), 2 if ref == self.sel else 1))
            p.drawRoundedRect(r, 7, 7)
            p.setPen(QColor("#eef2fa"))
            p.drawText(r.adjusted(7, 0, -5, 0), Qt.AlignmentFlag.AlignVCenter, label)
        p.setPen(QPen(QColor(255, 210, 80, 90), 1))
        for b in self.state.get("beats", []):
            p.drawLine(int(LEFT + b * k), RULER, int(LEFT + b * k), self.height())
        x = LEFT + self.playhead * k
        p.setPen(QPen(QColor(theme_manager.accent()), 2))
        p.drawLine(int(x), 0, int(x), self.height())

    def hit(self, pos):
        for ref, track, a, b, _ in reversed(list(self.items())):
            r = self.rect_for(track, a, b)
            if r.contains(pos):
                edge = "left" if pos.x() - r.left() < 8 else "right" if r.right() - pos.x() < 8 else "move"
                return ref, a, b, edge
        return None

    def mousePressEvent(self, e):
        hit = self.hit(e.position())
        self.sel = hit[0] if hit else None
        self.selected.emit(self.sel)
        t = max(0, (e.position().x() - LEFT) / self.scale())
        if hit and self.sel[0] != "caption" and not (self.sel[0] == "video" and hit[3] == "move"):
            self.drag = {"ref": self.sel, "edge": hit[3], "x": e.position().x(), "scale": self.scale(),
                         "a": hit[1], "b": hit[2], "item": dict(self.item(self.sel)), "changed": False}
        else:
            self.seek.emit(t)
        self.update()

    def item(self, ref):
        key = {"video": "clips", "music": "music", "text": "texts"}[ref[0]]
        return self.state[key][ref[1]]

    def mouseMoveEvent(self, e):
        if not self.drag:
            if e.buttons() & Qt.MouseButton.LeftButton:
                self.seek.emit(max(0, (e.position().x() - LEFT) / self.scale()))
            else:
                hit = self.hit(e.position())
                self.setCursor(Qt.CursorShape.SizeHorCursor if hit and hit[3] != "move" and hit[0][0] != "caption"
                               else Qt.CursorShape.ArrowCursor)
            return
        d = self.drag
        delta = (e.position().x() - d["x"]) / d["scale"]
        if not d["changed"]:
            if abs(e.position().x() - d["x"]) < 3:
                return
            self.begin_edit.emit()
            d["changed"] = True
        it, old, edge, kind = self.item(d["ref"]), d["item"], d["edge"], d["ref"][0]
        if edge == "right":
            delta = next((b - d["b"] for b in self.state.get("beats", []) if abs(b - d["b"] - delta) * d["scale"] < 8), delta)
        if kind == "text":
            if edge != "right":
                it["start"] = max(0, min(d["a"] + delta, d["b"] - 0.2 if edge == "left" else 1e6))
            if edge == "left":
                it["end"] = d["b"]
            else:
                it["end"] = max(it["start"] + 0.2, d["b"] + delta)
        elif edge == "move":
            it["start"] = max(0, old["start"] + delta)
        else:
            speed = old.get("speed", 1.0)
            if edge == "left":
                it["in"] = max(0, min(old["out"] - 0.1, old["in"] + delta * speed))
                if kind == "music":
                    it["start"] = max(0, old["start"] + it["in"] - old["in"])
            else:
                it["out"] = min(old["max"], max(old["in"] + 0.1, old["out"] + delta * speed))
        self.update()

    def mouseReleaseEvent(self, _):
        changed = self.drag and self.drag["changed"]
        self.drag = None
        if changed:
            self.edited.emit()
        self.update()

    def mouseDoubleClickEvent(self, e):
        hit = self.hit(e.position())
        if hit and hit[0][0] in ("text", "caption"):
            self.drag = None
            self.rename.emit(hit[0])

    def wheelEvent(self, e):
        if not e.modifiers() & Qt.KeyboardModifier.ControlModifier:
            return e.ignore()
        self.zoom = min(20, max(1, self.zoom * (1.25 if e.angleDelta().y() > 0 else 0.8)))
        view = self.parentWidget().width()
        self.setMinimumWidth(int(view * self.zoom) if self.zoom > 1 else 0)
