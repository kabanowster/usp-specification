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
import urllib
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


def cmd_mutate(args: argparse.Namespace) -> None:
    if args.file:
        raw_text = Path(args.file).read_text(encoding="utf-8")
    else:
        if sys.stdin.isatty():
            print(json.dumps({"ok": False, "error": "Provide a JSON file path or pipe JSON via stdin."}))
            sys.exit(1)
        raw_text = sys.stdin.read()

    try:
        envelope = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        print(json.dumps({"ok": False, "error": f"Invalid JSON payload: {exc}"}))
        sys.exit(1)

    if not isinstance(envelope, dict):
        print(json.dumps({"ok": False, "error": "Payload must be a JSON object."}))
        sys.exit(1)

    envelope.setdefault("usp", "0.2")
    if args.layer is not None:
        target = envelope.get("target", {})
        if not isinstance(target, dict):
            raise ValueError("'target' must be an object.")
        envelope["target"] = {**target, "layer_id": args.layer}
    envelope.setdefault("source", {"actor_id": "agent:cli", "actor_type": "agent"})
    envelope.setdefault("profiles", ["usp.profile.canvas-2d"])

    body = json.dumps(envelope).encode("utf-8")
    req = urllib.request.Request(
        f"{BASE_URL}/mutate",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            print(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="replace")
        print(err_body or json.dumps({"ok": False, "error": f"HTTP {exc.code}"}))
        sys.exit(1)
    except urllib.error.URLError as exc:
        print(json.dumps({"ok": False, "error": f"Server unreachable at {BASE_URL}: {exc}"}))
        sys.exit(1)


def cmd_inspect(args: argparse.Namespace) -> None:
    detail = "summary" if args.summary else "full"
    params = {"detail": detail}
    if getattr(args, "layer", None):
        params["layer"] = args.layer
    if args.ids:
        params["ids"] = args.ids

    url = f"{BASE_URL}/inspect?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(url, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            print(resp.read().decode("utf-8"))
    except urllib.error.URLError as exc:
        print(json.dumps({"ok": False, "error": f"Server unreachable at {BASE_URL}: {exc}"}))
        sys.exit(1)

def cmd_layers(_args: argparse.Namespace) -> None:
    req = urllib.request.Request(f"{BASE_URL}/layers", method="GET")
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            print(resp.read().decode("utf-8"))
    except urllib.error.URLError as exc:
        print(json.dumps({"ok": False, "error": f"Server unreachable at {BASE_URL}: {exc}"}))
        sys.exit(1)



def cmd_clear(args: argparse.Namespace) -> None:
    payload = {}
    if args.layer is not None:
        payload["layer_id"] = args.layer
    body = json.dumps(payload).encode("utf-8")

    req = urllib.request.Request(
        f"{BASE_URL}/clear",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            print(resp.read().decode("utf-8"))
    except urllib.error.URLError as exc:
        print(json.dumps({"ok": False, "error": f"Server unreachable at {BASE_URL}: {exc}"}))
        sys.exit(1)


def cmd_remove_layer(args: argparse.Namespace) -> int:
    result = http_json("POST", "/remove-layer", {"layer_id": args.layer})
    result.pop("_http_status", None)
    ok = result.get("ok") is True
    print(json.dumps(result, indent=2), file=sys.stdout if ok else sys.stderr)
    return 0 if ok else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="USP v0.2 Spatial Canvas CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    p_start = sub.add_parser("start", help="Start the local USP host server if not already running")
    p_start.set_defaults(func=cmd_start)

    p_stop = sub.add_parser("stop", help="Stop the local USP host server")
    p_stop.set_defaults(func=cmd_stop)

    p_layers = sub.add_parser("layers", help="List all active layers on the host server")
    p_layers.set_defaults(func=cmd_layers)

    p_inspect = sub.add_parser("inspect", help="Inspect layer state as a USP v0.2 envelope")
    p_inspect.add_argument("--summary", action="store_true", help="Omit data.body payloads to save tokens")
    p_inspect.add_argument("--full", action="store_true", help="Include full element payloads (default)")
    p_inspect.add_argument("--layer", type=str, default=None, help="Target layer_id to inspect")
    p_inspect.add_argument("--ids", type=str, default=None, help="Comma-separated element IDs to filter")
    p_inspect.set_defaults(func=cmd_inspect)

    p_mutate = sub.add_parser("mutate", help="Apply a USP v0.2 mutation envelope from file or stdin")
    p_mutate.add_argument("file", nargs="?", default=None, help="Optional path to JSON file (defaults to stdin)")
    p_mutate.add_argument("--layer", type=str, default=None,
                          help="Override target.layer_id (defaults to the active layer if no target is supplied)")
    p_mutate.set_defaults(func=cmd_mutate)

    p_clear = sub.add_parser("clear", help="Reset a specific layer (or all layers if omitted)")
    p_clear.add_argument("--layer", type=str, default=None, help="Target layer_id to clear")
    p_clear.set_defaults(func=cmd_clear)

    p_remove_layer = sub.add_parser("remove-layer", help="Permanently remove a named layer and all its elements")
    p_remove_layer.add_argument("--layer", required=True, help="Layer ID to remove (the default layer is protected)")
    p_remove_layer.set_defaults(func=cmd_remove_layer)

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