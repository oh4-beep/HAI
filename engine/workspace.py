"""Project workspace — open a folder and work inside it from the CLI."""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from pathlib import Path

from loguru import logger

HAI_DIR = ".hai"
PROJECT_FILE = "project.json"
GLOBAL_CONFIG = Path.home() / ".config" / "hai" / "active_project.json"


def sanitize_path(raw: str | Path) -> Path:
    """Clean user-provided paths — fixes accidental trailing commas/punctuation."""
    if isinstance(raw, Path):
        text = str(raw)
    else:
        text = raw.strip()
    # Remove trailing punctuation users accidentally type (e.g. "open .,")
    text = re.sub(r"[,;]+$", "", text.strip())
    text = text.strip("'\"")
    if text in ("", ".", "./"):
        return Path.cwd().resolve()
    return Path(text).expanduser().resolve()


@dataclass(frozen=True)
class ProjectWorkspace:
    """An opened HAI project folder."""

    root: Path

    @property
    def hai_dir(self) -> Path:
        return self.root / HAI_DIR

    @classmethod
    def open(cls, folder: str | Path) -> ProjectWorkspace:
        """Open a folder as the active HAI project."""
        root = sanitize_path(folder)
        root.mkdir(parents=True, exist_ok=True)
        hai = root / HAI_DIR
        hai.mkdir(parents=True, exist_ok=True)

        meta = {"root": str(root), "name": root.name}
        (hai / PROJECT_FILE).write_text(json.dumps(meta, indent=2), encoding="utf-8")

        GLOBAL_CONFIG.parent.mkdir(parents=True, exist_ok=True)
        GLOBAL_CONFIG.write_text(json.dumps(meta, indent=2), encoding="utf-8")

        logger.info("Opened project: {}", root)
        return cls(root=root)

    @classmethod
    def from_env(cls) -> ProjectWorkspace | None:
        """Load workspace from HAI_PROJECT env var."""
        env = os.environ.get("HAI_PROJECT")
        if env and Path(env).is_dir():
            return cls(root=Path(env).resolve())
        return None

    @classmethod
    def find(cls, start: Path | None = None) -> ProjectWorkspace | None:
        """Find workspace by walking up from start looking for .hai/project.json."""
        current = (start or Path.cwd()).resolve()
        for path in [current, *current.parents]:
            project_file = path / HAI_DIR / PROJECT_FILE
            if project_file.exists():
                try:
                    data = json.loads(project_file.read_text(encoding="utf-8"))
                    return cls(root=Path(data["root"]).resolve())
                except (json.JSONDecodeError, KeyError, OSError):
                    return cls(root=path)
        return None

    @classmethod
    def _is_project_root(cls, path: Path) -> bool:
        """True if cwd looks like the user's app project (not random folders)."""
        if any(path.glob("*.xcodeproj")):
            return True
        if (path / "Package.swift").exists():
            return True
        if (path / ".git").exists():
            return True
        if (path / HAI_DIR / PROJECT_FILE).exists():
            return True
        return False

    @classmethod
    def current(cls) -> ProjectWorkspace:
        """Return active workspace: env → cwd (if project) → walk up → global → cwd."""
        ws = cls.from_env()
        if ws is not None:
            return ws

        cwd = Path.cwd().resolve()

        # Prefer where the user actually is (Xcode app folder, git repo, etc.)
        if cls._is_project_root(cwd):
            return cls(root=cwd)

        found = cls.find(cwd)
        if found is not None:
            return found

        if GLOBAL_CONFIG.exists():
            try:
                data = json.loads(GLOBAL_CONFIG.read_text(encoding="utf-8"))
                root = Path(data["root"]).resolve()
                if root.is_dir() and (cwd == root or root in cwd.parents):
                    return cls(root=root)
            except (json.JSONDecodeError, KeyError, OSError):
                pass

        return cls(root=cwd)

    def rel_path(self, file_path: str | Path) -> Path:
        """Resolve a file path relative to project root."""
        p = Path(file_path)
        if p.is_absolute():
            return p
        return self.root / p

    def list_files(self, pattern: str = "*.py") -> list[Path]:
        """List project source files (excluding .hai cache)."""
        patterns = [pattern] if pattern != "*.py" else ["*.py", "*.swift"]
        files: list[Path] = []
        seen: set[Path] = set()
        for pat in patterns:
            for f in self.root.rglob(pat):
                if HAI_DIR in f.parts or ".venv" in f.parts or ".build" in f.parts:
                    continue
                rel = f.relative_to(self.root)
                if rel not in seen:
                    seen.add(rel)
                    files.append(rel)
        return sorted(files)

    def find_xcode_project(self) -> Path | None:
        for p in self.root.rglob("*.xcodeproj"):
            return p
        return None

    def find_swift_package(self) -> Path | None:
        for p in self.root.rglob("Package.swift"):
            return p.parent
        return None
