# SPDX-License-Identifier: GPL-3.0-or-later
"""KestrelCut entry point. --selftest <video> <png> drives the UI once and exits."""
import sys, traceback
from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QApplication
from ui_main import BASE, Window


def selftest(app, window, media, shot):
    seen = {}

    def start():
        window.add_files([media])
        window.model.clear()
        window.model.addItem("Offline", None)
        window.prompt.setPlainText("speed up 1.5x & boost colors, add yellow text 'KestrelCut' and make it vertical")
        window.direct()
        QTimer.singleShot(1500, play)

    def play():
        window.toggle()
        QTimer.singleShot(1800, capture)

    def capture():
        seen["playhead"] = window.playhead
        window.grab().save(shot)
        window.pause()
        window.undo()
        ok = seen["playhead"] > 0.5 and window.state["aspect"] == "16:9" and not window.errors
        print(f"playhead={seen['playhead']:.2f}s undo_restored={window.state['aspect']} errors={window.errors}")
        window.dirty = False
        app.exit(0 if ok else 1)
    QTimer.singleShot(1200, start)


def main():
    app = QApplication(sys.argv)
    app.setStyleSheet((BASE / "styles.qss").read_text("utf-8"))
    errors = []

    def on_error(kind, value, tb):
        errors.append(value)
        text = "".join(traceback.format_exception(kind, value, tb))
        if sys.stderr:
            sys.stderr.write(text)
        with open(BASE / "error.log", "a", encoding="utf-8") as f:
            f.write(text)
    sys.excepthook = on_error
    window = Window()
    window.show()
    if "--selftest" in sys.argv:
        i = sys.argv.index("--selftest")
        selftest(app, window, sys.argv[i + 1], sys.argv[i + 2])
    code = app.exec()
    return 1 if errors else code


if __name__ == "__main__":
    sys.exit(main())
