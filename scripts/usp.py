#!/usr/bin/env python3
"""
USP v0.1 CLI Bridge (Phase 3)
Thin command-line client for AI agents and scripts to drive the USP Host Server.
Zero external dependencies — Python 3.9+ stdlib only.
"""

import argparse
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

HOST = os.environ.get("USP_HOST", "127.0.0.1")
PORT = int(os.environ.get("USP_PORT", "7331"))
BASE_URL = f"http://{HOST}:{PORT}"
PID_FILE = Path(os.environ.get("USP_PID_FILE", "/tmp/usp-server.pid"))
LOG_FILE = Path(os.environ.get("USP_LOG_FILE", "/tmp/usp-server.log"))
SERVER_SCRIPT = Path(__file__).resolve().parent / "server.py"


def http_json(method: str, path: str, payload: dict | None = None, timeout: float = 5.0) -> dict:
    url = f"{BASE_URL}{path}"
    data = None
    headers = {"Accept": "application/json"}
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json; charset=utf-8"

    req = Request(url, data=data, headers=headers, method=method)
    try:
        with urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8")
            return json.loads(raw) if raw else {"ok": True}
    except HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="replace")
        try:
            detail = json.loads(err_body)
        except json.JSONDecodeError:
            detail = {"ok": False, "error": err_body or str(exc)}
        return {"_http_status": exc.code, **detail}
    except URLError as exc:
        raise ConnectionError(f"Cannot reach USP host at {BASE_URL}: {exc.reason}") from exc


def is_healthy() -> dict | None:
    try:
        res = http_json("GET", "/health", timeout=1.0)
        if res.get("ok"):
            return res
    except ConnectionError:
        return None
    return None


def ensure_server_running() -> dict:
    health = is_healthy()
    if health:
        return {"ok": True, "already_running": True, "url": BASE_URL, "revision": health.get("revision", 0)}

    if not SERVER_SCRIPT.exists():
        raise FileNotFoundError(f"Server script not found at {SERVER_SCRIPT}")

    LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    log_fh = open(LOG_FILE, "a", encoding="utf-8")

    popen_kwargs: dict = {
        "stdout": log_fh,
        "stderr": subprocess.STDOUT,
        "stdin": subprocess.DEVNULL,
        "env": {**os.environ, "USP_HOST": HOST, "USP_PORT": str(PORT)},
    }
    if os.name == "nt":
        popen_kwargs["creationflags"] = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        popen_kwargs["start_new_session"] = True

    proc = subprocess.Popen([sys.executable, str(SERVER_SCRIPT)], **popen_kwargs)
    PID_FILE.write_text(str(proc.pid), encoding="utf-8")

    deadline = time.time() + 5.0
    while time.time() < deadline:
        health = is_healthy()
        if health:
            return {
                "ok": True,
                "already_running": False,
                "pid": proc.pid,
                "url": BASE_URL,
                "revision": health.get("revision", 0),
            }
        time.sleep(0.1)

    raise TimeoutError(f"USP server failed to start within 5s. Check logs at {LOG_FILE}")


def cmd_start(_args: argparse.Namespace) -> int:
    info = ensure_server_running()
    print(json.dumps(info, indent=2))
    return 0


def cmd_stop(_args: argparse.Namespace) -> int:
    if not PID_FILE.exists():
        print(json.dumps({"ok": True, "stopped": False, "reason": "No PID file found"}))
        return 0

    try:
        pid = int(PID_FILE.read_text(encoding="utf-8").strip())
        os.kill(pid, signal.SIGTERM)
        PID_FILE.unlink(missing_ok=True)
        print(json.dumps({"ok": True, "stopped": True, "pid": pid}))
        return 0
    except ProcessLookupError:
        PID_FILE.unlink(missing_ok=True)
        print(json.dumps({"ok": True, "stopped": False, "reason": "Process already exited"}))
        return 0
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)}), file=sys.stderr)
        return 1


def cmd_mutate(args: argparse.Namespace) -> int:
    if not args.no_autostart:
        ensure_server_running()

    if args.file and args.file != "-":
        raw_input = Path(args.file).read_text(encoding="utf-8")
    else:
        if sys.stdin.isatty():
            print(
                json.dumps({"ok": False, "error": "Provide a JSON file path or pipe USP envelope via stdin."}),
                file=sys.stderr,
            )
            return 1
        raw_input = sys.stdin.read()

    try:
        envelope = json.loads(raw_input)
    except json.JSONDecodeError as exc:
        print(json.dumps({"ok": False, "error": f"Invalid JSON input: {exc}"}), file=sys.stderr)
        return 1

    # Inject minimal USP v0.2 defaults if an agent omits wrapper boilerplate
    envelope.setdefault("usp", "0.2")
    envelope.setdefault("target", {"layer_id": "default"})
    envelope.setdefault("source", {"actor_id": "agent:cli", "actor_type": "agent"})
    envelope.setdefault("profiles", ["usp.profile.canvas-2d"])

    res = http_json("POST", "/mutate", payload=envelope)
    status = res.pop("_http_status", 200)
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0 if res.get("ok") and status < 400 else 1


def cmd_inspect(args: argparse.Namespace) -> int:
    if not args.no_autostart:
        ensure_server_running()

    params = {"detail": "full" if args.full else "summary"}
    if args.ids:
        params["ids"] = args.ids

    query = urlencode(params)
    res = http_json("GET", f"/inspect?{query}")
    status = res.pop("_http_status", 200)
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0 if status < 400 else 1


def cmd_clear(_args: argparse.Namespace) -> int:
    if not is_healthy():
        print(json.dumps({"ok": True, "revision": 0, "note": "Server not running"}))
        return 0
    res = http_json("POST", "/clear")
    print(json.dumps(res, indent=2))
    return 0 if res.get("ok") else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="usp.py",
        description="Universal Spatial Protocol (USP v0.1) CLI",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_start = sub.add_parser("start", help="Ensure the USP host server is running")
    p_start.set_defaults(func=cmd_start)

    p_stop = sub.add_parser("stop", help="Stop the background USP host server")
    p_stop.set_defaults(func=cmd_stop)

    p_mutate = sub.add_parser("mutate", help="Apply a USP mutation envelope from stdin or a JSON file")
    p_mutate.add_argument("file", nargs="?", default="-", help="Path to JSON file (defaults to stdin)")
    p_mutate.add_argument("--no-autostart", action="store_true", help="Do not auto-start server if down")
    p_mutate.set_defaults(func=cmd_mutate)

    p_inspect = sub.add_parser("inspect", help="Inspect current canvas state")
    group = p_inspect.add_mutually_exclusive_group()
    group.add_argument("--summary", action="store_true", help="Return metadata & layout without content bodies (default)")
    group.add_argument("--full", action="store_true", help="Return full node payloads including content bodies")
    p_inspect.add_argument("--ids", help="Comma-separated list of node IDs to filter")
    p_inspect.add_argument("--no-autostart", action="store_true", help="Do not auto-start server if down")
    p_inspect.set_defaults(func=cmd_inspect)

    p_clear = sub.add_parser("clear", help="Reset canvas state to revision 0")
    p_clear.set_defaults(func=cmd_clear)

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    try:
        return args.func(args)
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)}), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())