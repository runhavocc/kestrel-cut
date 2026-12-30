"""Save and load .kcut project files (JSON)."""
import json
from pathlib import Path
import editor_engine as E


def save(state, path):
    Path(path).write_text(json.dumps({"kcut": 1, "state": state}, indent=1), "utf-8")


def load(path):
    state = json.loads(Path(path).read_text("utf-8"))["state"]
    if not set(E.new_project()) <= set(state):
        raise ValueError("Not a KestrelCut project.")
    missing = [x["path"] for x in state["clips"] + state["music"] if not Path(x["path"]).exists()]
    if missing:
        raise ValueError("Missing media: " + ", ".join(missing))
    return state
