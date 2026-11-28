from __future__ import annotations

from app import runtime


def test_source_worker_command(monkeypatch):
    monkeypatch.delattr(runtime.sys, "frozen", raising=False)
    monkeypatch.setattr(runtime.sys, "executable", "/python")
    command, working_directory = runtime.child_process_command("app.worker", "project-1")
    assert command == ["/python", "-m", "app.worker", "project-1"]
    assert working_directory == runtime.BACKEND_ROOT


def test_frozen_worker_commands(monkeypatch):
    monkeypatch.setattr(runtime.sys, "frozen", True, raising=False)
    monkeypatch.setattr(runtime.sys, "executable", "/VarVEn")
    command, working_directory = runtime.child_process_command("app.worker", "project-2")
    assert command == ["/VarVEn", "--worker", "project-2"]
    assert working_directory is None

    command, working_directory = runtime.child_process_command("app.enrichment_worker", "project-2")
    assert command == ["/VarVEn", "--enrichment-worker", "project-2"]
    assert working_directory is None
