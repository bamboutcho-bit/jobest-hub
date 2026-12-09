#!/usr/bin/env python3
"""JoBestHub one-command launcher. Run it with:  python start.py   (or double-click start.bat / start.sh)

First run:
  1. creates a private Python environment in .venv and installs the dependencies
  2. asks for your email and a password, and writes a .env with fresh random secrets
  3. uses a local SQLite database in data/ (no Postgres, Docker or Redis needed)
Every run:
  starts the dashboard on http://127.0.0.1:<port> and opens it in your browser. Ctrl+C stops it.

Safe defaults: applications are only DRAFTED (AUTO_APPLY_MODE=draft); nothing is sent until you
change that in .env. The app only listens on this computer (127.0.0.1), not on your network.

Options:
  --port N          use port N (default 8080, or the next free one)
  --scheduler       also scan for jobs automatically every few hours while it runs
  --reset-password  set a new admin password
  --no-browser      don't open the browser
"""
from __future__ import annotations

import argparse
import getpass
import os
import re
import secrets
import socket
import subprocess
import sys
import time
import venv
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VENV = ROOT / ".venv"
ENV_FILE = ROOT / ".env"
DATA = ROOT / "data"
REQS = ROOT / "requirements.txt"
STAMP = VENV / ".requirements-installed"
MIN_PY = (3, 10)


def say(msg: str) -> None:
    print(f"[JoBestHub] {msg}", flush=True)


def venv_python() -> Path:
    return VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def ensure_venv() -> None:
    if not venv_python().exists():
        say("First run: creating a private Python environment in .venv ...")
        venv.EnvBuilder(with_pip=True).create(VENV)
    reqs = REQS.read_bytes()
    if STAMP.exists() and STAMP.read_bytes() == reqs:
        return
    say("Installing dependencies (a few minutes the first time) ...")
    py = str(venv_python())
    subprocess.check_call([py, "-m", "pip", "install", "--disable-pip-version-check", "-q", "--upgrade", "pip"])
    subprocess.check_call([py, "-m", "pip", "install", "--disable-pip-version-check", "-q", "-r", str(REQS)])
    STAMP.write_bytes(reqs)
    say("Dependencies installed.")


def read_env() -> dict[str, str]:
    values: dict[str, str] = {}
    if ENV_FILE.exists():
        for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
            m = re.match(r"\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)$", line)
            if m and not line.lstrip().startswith("#"):
                values[m.group(1)] = m.group(2).strip().strip('"').strip("'")
    return values


def set_env_values(updates: dict[str, str]) -> None:
    """Update or append KEY=value lines in .env, keeping everything else as it is."""
    lines = ENV_FILE.read_text(encoding="utf-8").splitlines() if ENV_FILE.exists() else []
    done = set()
    for i, line in enumerate(lines):
        m = re.match(r"\s*([A-Za-z_][A-Za-z0-9_]*)\s*=", line)
        if m and m.group(1) in updates:
            lines[i] = f"{m.group(1)}={updates[m.group(1)]}"
            done.add(m.group(1))
    lines += [f"{k}={v}" for k, v in updates.items() if k not in done]
    ENV_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")
    if os.name != "nt":
        ENV_FILE.chmod(0o600)


def ask_admin() -> tuple[str, str]:
    if not sys.stdin.isatty():
        pw = secrets.token_urlsafe(12)
        say("No terminal to ask in: generated an admin password, saved as ADMIN_PASSWORD in .env")
        return "admin@jobesthub.local", pw
    print()
    say("Let's create your account (it stays on this computer).")
    email = ""
    while not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        email = input("  Your email: ").strip().lower()
    while True:
        pw = getpass.getpass("  Choose a password (8+ characters): ")
        if len(pw) < 8:
            print("  Too short.")
        elif pw != getpass.getpass("  Repeat it: "):
            print("  They don't match.")
        else:
            return email, pw


def ensure_env(reset_password: bool) -> None:
    env = read_env()
    DATA.mkdir(exist_ok=True)
    updates: dict[str, str] = {}
    if not env:
        email, pw = ask_admin()
        updates.update({
            "APP_ENVIRONMENT": "production",
            "DATABASE_URL": f"sqlite:///{(DATA / 'jobesthub.db').as_posix()}",
            "DASHBOARD_HOST": "127.0.0.1",
            "ADMIN_EMAIL": email,
            "ADMIN_PASSWORD": pw,
            "DASHBOARD_USERNAME": email,
            "DASHBOARD_PASSWORD": pw,
            # Safe by default: draft applications, never send until the user opts in.
            "AUTO_APPLY_MODE": "draft",
            "AUTO_APPLY_WEB_ENABLED": "false",
            "OUTBOUND_SEND_ENABLED": "false",
            "AI_PROVIDER": "heuristic",
            # Real job descriptions from LinkedIn (slower scans, but jobs can be scored on more than their title)
            "LINKEDIN_FETCH_DESCRIPTION": "true",
        })
        say(f"Created .env for {email}. Edit it later to add an AI key or email sending.")
    elif reset_password:
        _, pw = ask_admin()
        updates.update({"ADMIN_PASSWORD": pw, "DASHBOARD_PASSWORD": pw})
    if len(env.get("AUTH_SECRET_KEY", "")) < 32:
        updates["AUTH_SECRET_KEY"] = secrets.token_urlsafe(48)
    if not env.get("N8N_WEBHOOK_SECRET"):
        updates["N8N_WEBHOOK_SECRET"] = secrets.token_urlsafe(32)
    if updates:
        set_env_values(updates)


def free_port(preferred: int) -> int:
    for port in range(preferred, preferred + 20):
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", port)) != 0:
                return port
    sys.exit(f"No free port between {preferred} and {preferred + 19}; pass --port")


def wait_until_up(port: int, proc: subprocess.Popen, timeout: float = 90) -> bool:
    end = time.time() + timeout
    while time.time() < end:
        if proc.poll() is not None:
            return False
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", port)) == 0:
                return True
        time.sleep(0.5)
    return False


def main() -> None:
    parser = argparse.ArgumentParser(description="Start JoBestHub locally.")
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--scheduler", action="store_true", help="also scan for jobs every few hours")
    parser.add_argument("--reset-password", action="store_true")
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()

    if sys.version_info < MIN_PY:
        sys.exit(f"JoBestHub needs Python {MIN_PY[0]}.{MIN_PY[1]}+ (you have {sys.version.split()[0]}). "
                 "Get it from https://www.python.org/downloads/")
    os.chdir(ROOT)  # .env and relative paths are read from the project folder
    ensure_venv()
    ensure_env(args.reset_password)

    port = free_port(args.port)
    child_env = {**os.environ, "DASHBOARD_PORT": str(port), "DASHBOARD_HOST": "127.0.0.1",
                 "PYTHONUNBUFFERED": "1"}
    py = str(venv_python())
    procs = [subprocess.Popen([py, "scripts/dashboard.py"], env=child_env)]
    url = f"http://127.0.0.1:{port}"
    if not wait_until_up(port, procs[0]):
        procs[0].terminate()
        sys.exit("The dashboard failed to start; see the messages above.")
    if args.scheduler:
        procs.append(subprocess.Popen([py, "scripts/run_pipeline.py", "--loop"], env=child_env))

    print()
    say(f"Running at {url}  (log in with the email you chose). Press Ctrl+C to stop.")
    if not args.no_browser:
        webbrowser.open(url)
    try:
        while all(p.poll() is None for p in procs):
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        say("Stopping ...")
        for p in procs:
            if p.poll() is None:
                p.terminate()
        for p in procs:
            try:
                p.wait(timeout=10)
            except subprocess.TimeoutExpired:
                p.kill()


if __name__ == "__main__":
    main()
