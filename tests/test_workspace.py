"""Tests for project workspace resolution."""

from __future__ import annotations

import json
import os
from pathlib import Path

from engine.workspace import ProjectWorkspace


def test_current_prefers_cwd_xcodeproj(tmp_path: Path, monkeypatch) -> None:
    xcode = tmp_path / "MyApp.xcodeproj"
    xcode.mkdir()
    (tmp_path / "MyApp" / "ContentView.swift").parent.mkdir(parents=True)
    (tmp_path / "MyApp" / "ContentView.swift").write_text("import SwiftUI\n", encoding="utf-8")

    global_cfg = tmp_path / "global.json"
    global_cfg.parent.mkdir(parents=True, exist_ok=True)
    other = tmp_path / "other"
    other.mkdir()
    global_cfg.write_text(json.dumps({"root": str(other)}), encoding="utf-8")

    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("HAI_PROJECT", raising=False)
    monkeypatch.setattr("engine.workspace.GLOBAL_CONFIG", global_cfg)

    ws = ProjectWorkspace.current()
    assert ws.root == tmp_path.resolve()


def test_infer_filename_uses_content_view_in_xcode_project(tmp_path: Path, monkeypatch) -> None:
    from engine.intent import infer_filename

    (tmp_path / "Todolist.xcodeproj").mkdir()
    cv = tmp_path / "Todolist" / "ContentView.swift"
    cv.parent.mkdir(parents=True)
    cv.write_text("import SwiftUI\n", encoding="utf-8")

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("HAI_PROJECT", str(tmp_path))

    path = infer_filename("build a simple todo list app in swift", ProjectWorkspace(root=tmp_path))
    assert path.replace("\\", "/") == "Todolist/ContentView.swift"
