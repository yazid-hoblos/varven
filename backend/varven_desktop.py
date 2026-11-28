from __future__ import annotations

import argparse
import json
import logging
import os
import platform
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path


APP_NAME = "VarVEn"
APP_VERSION = "0.1.0"
DEFAULT_PORT = 8765


def application_data_dir() -> Path:
    override = os.environ.get("VARVIZ_DATA_DIR")
    if override:
        return Path(override).expanduser().resolve()
    system = platform.system()
    if system == "Windows":
        parent = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    elif system == "Darwin":
        parent = Path.home() / "Library" / "Application Support"
    else:
        parent = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
    return (parent / APP_NAME).resolve()


def configure_environment(data_dir: Path | None = None) -> Path:
    target = (data_dir or application_data_dir()).resolve()
    target.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("VARVIZ_DATA_DIR", str(target))
    os.environ.setdefault("VARVEN_DESKTOP_MODE", "1")
    return target


def health_url(port: int) -> str:
    return f"http://127.0.0.1:{port}/api/health"


def is_varven_server(port: int) -> bool:
    try:
        with urllib.request.urlopen(health_url(port), timeout=0.5) as response:
            payload = json.loads(response.read())
        return payload.get("status") == "ok" and payload.get("service") == "varven"
    except (OSError, ValueError, urllib.error.URLError):
        return False


def available_port(preferred: int) -> int:
    for port in range(preferred, preferred + 20):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            try:
                probe.bind(("127.0.0.1", port))
            except OSError:
                continue
        return port
    raise RuntimeError("No available local port was found for VarVEn")


def open_directory(path: Path) -> None:
    if platform.system() == "Windows":
        os.startfile(path)  # type: ignore[attr-defined]
    elif platform.system() == "Darwin":
        subprocess.Popen(["open", str(path)])
    else:
        subprocess.Popen(["xdg-open", str(path)])


def wait_until_ready(port: int, timeout: float = 20.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if is_varven_server(port):
            return True
        time.sleep(0.15)
    return False


def run_worker(project_id: str) -> int:
    from app.database import update_project
    from app.worker import process_project

    try:
        process_project(project_id)
        return 0
    except Exception as exc:
        update_project(project_id, status="failed", current_stage="Failed", error=str(exc))
        print(str(exc), file=sys.stderr)
        return 1


def run_enrichment_worker(project_id: str) -> int:
    from app.enrichment_worker import read_state, run_enrichment, write_state

    try:
        run_enrichment(project_id)
        return 0
    except Exception as exc:
        state = read_state(project_id)
        state.update({"status": "failed", "stage": "Enrichment failed", "error": str(exc)})
        write_state(project_id, state)
        print(str(exc), file=sys.stderr)
        return 1


def self_test() -> int:
    with tempfile.TemporaryDirectory(prefix="varven-desktop-check-") as temporary:
        os.environ["VARVIZ_DATA_DIR"] = temporary
        configure_environment(Path(temporary))
        from app.config import FRONTEND_DIST, ensure_data_directories
        from app.database import init_db
        from app.main import app, health

        if not (FRONTEND_DIST / "index.html").is_file():
            raise RuntimeError(f"Bundled frontend is missing: {FRONTEND_DIST}")
        ensure_data_directories()
        init_db()
        if health().get("service") != "varven":
            raise RuntimeError("Desktop API health check failed")
        route_paths = {route.path for route in app.routes}
        if "/api/health" not in route_paths or "/{path:path}" not in route_paths:
            raise RuntimeError("Desktop routes are incomplete")
        if "VarVEn" not in (FRONTEND_DIST / "index.html").read_text(encoding="utf-8"):
            raise RuntimeError("Bundled frontend health check failed")
    print(f"{APP_NAME} {APP_VERSION} desktop self-test passed")
    return 0


def run_control_window(server, server_thread: threading.Thread, port: int, data_dir: Path) -> None:
    import tkinter as tk
    from tkinter import ttk

    url = f"http://127.0.0.1:{port}"
    root = tk.Tk()
    root.title(f"{APP_NAME} {APP_VERSION}")
    root.geometry("500x245")
    root.minsize(460, 225)
    root.configure(background="#f4f7f5")

    style = ttk.Style(root)
    style.configure("Title.TLabel", font=("Arial", 20, "bold"), foreground="#14282b", background="#f4f7f5")
    style.configure("Body.TLabel", font=("Arial", 10), foreground="#536568", background="#f4f7f5")
    style.configure("Accent.TButton", font=("Arial", 10, "bold"), padding=(16, 9))
    style.configure("Quiet.TButton", padding=(12, 8))

    frame = ttk.Frame(root, padding=26)
    frame.pack(fill="both", expand=True)
    ttk.Label(frame, text=APP_NAME, style="Title.TLabel").pack(anchor="w")
    ttk.Label(frame, text="Local cohort variant exploration", style="Body.TLabel").pack(anchor="w", pady=(0, 18))
    ttk.Label(frame, text=f"Running locally at {url}", style="Body.TLabel").pack(anchor="w")
    ttk.Label(frame, text=f"Project data: {data_dir}", style="Body.TLabel", wraplength=440).pack(anchor="w", pady=(3, 18))

    buttons = ttk.Frame(frame)
    buttons.pack(fill="x")
    ttk.Button(buttons, text="Open VarVEn", style="Accent.TButton", command=lambda: webbrowser.open(url)).pack(side="left")
    ttk.Button(buttons, text="Open data folder", style="Quiet.TButton", command=lambda: open_directory(data_dir)).pack(side="left", padx=8)

    def close() -> None:
        server.should_exit = True
        root.destroy()

    ttk.Button(buttons, text="Quit", style="Quiet.TButton", command=close).pack(side="right")
    root.protocol("WM_DELETE_WINDOW", close)
    root.mainloop()
    server.should_exit = True
    server_thread.join(timeout=8)


def run_desktop(port: int, open_browser: bool = True, show_window: bool = True) -> int:
    data_dir = configure_environment()
    if is_varven_server(port):
        if open_browser:
            webbrowser.open(f"http://127.0.0.1:{port}")
        return 0
    selected_port = available_port(port)

    import uvicorn
    from app.main import app

    log_path = data_dir / "launcher.log"
    logging.basicConfig(
        filename=log_path,
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        force=True,
    )
    logging.info("Starting VarVEn %s on port %s", APP_VERSION, selected_port)
    configuration = uvicorn.Config(
        app,
        host="127.0.0.1",
        port=selected_port,
        log_level="info",
        log_config=None,
        access_log=False,
    )
    server = uvicorn.Server(configuration)
    server_thread = threading.Thread(target=server.run, name="varven-server", daemon=True)
    server_thread.start()
    if not wait_until_ready(selected_port):
        logging.error("VarVEn did not start within 20 seconds")
        server.should_exit = True
        return 1
    url = f"http://127.0.0.1:{selected_port}"
    if open_browser:
        webbrowser.open(url)
    if show_window:
        run_control_window(server, server_thread, selected_port, data_dir)
    else:
        try:
            while server_thread.is_alive():
                server_thread.join(timeout=0.5)
        except KeyboardInterrupt:
            server.should_exit = True
            return 0
    return 0


def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser(description="VarVEn desktop launcher")
    result.add_argument("--worker", metavar="PROJECT_ID", help=argparse.SUPPRESS)
    result.add_argument("--enrichment-worker", metavar="PROJECT_ID", help=argparse.SUPPRESS)
    result.add_argument("--self-test", action="store_true", help="validate the packaged API and frontend")
    result.add_argument("--no-browser", action="store_true", help="do not open the default browser")
    result.add_argument("--no-window", action="store_true", help=argparse.SUPPRESS)
    result.add_argument("--port", type=int, default=int(os.environ.get("VARVEN_PORT", DEFAULT_PORT)))
    result.add_argument("--version", action="version", version=f"%(prog)s {APP_VERSION}")
    return result


def main() -> int:
    arguments = parser().parse_args()
    if arguments.self_test:
        return self_test()
    configure_environment()
    if arguments.worker:
        return run_worker(arguments.worker)
    if arguments.enrichment_worker:
        return run_enrichment_worker(arguments.enrichment_worker)
    return run_desktop(arguments.port, not arguments.no_browser, not arguments.no_window)


if __name__ == "__main__":
    raise SystemExit(main())
