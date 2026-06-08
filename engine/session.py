"""Per-project session — remember what file we're working on."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from engine.workspace import HAI_DIR, ProjectWorkspace


@dataclass
class ProjectSession:
    last_file: str = ""
    last_lang: str = ""


def _session_path(ws: ProjectWorkspace) -> Path:
    return ws.hai_dir / "session.json"


def load_session(ws: ProjectWorkspace) -> ProjectSession:
    path = _session_path(ws)
    if not path.exists():
        return ProjectSession()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return ProjectSession(
            last_file=str(data.get("last_file", "")),
            last_lang=str(data.get("last_lang", "")),
        )
    except (json.JSONDecodeError, OSError):
        return ProjectSession()


def save_session(ws: ProjectWorkspace, file_path: str | Path, lang: str) -> None:
    ws.hai_dir.mkdir(parents=True, exist_ok=True)
    data = {"last_file": str(file_path), "last_lang": lang}
    _session_path(ws).write_text(json.dumps(data, indent=2), encoding="utf-8")
