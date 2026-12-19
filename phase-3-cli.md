# What scripts/usp.py Does

Like `server.py`, it uses Python 3's standard library only (urllib.request, subprocess, json, sys, time) and exposes five crisp, agent-friendly subcommands:
1. `usp.py start`: Checks /health; if the server isn't running yet, spawns `server.py` detached in the background, waits until `/health` responds, and prints `{"ok": true, "url": "http://127.0.0.1:7331", "revision": ...}`.
2. `usp.py mutate [file.json]`: Reads a USP Envelope from stdin (ideal for agent heredocs `<< 'EOF'`) or a file path, auto-starts the server if needed (`--no-autostart` to disable), posts to `/mutate`, and prints the JSON response.
3. `usp.py inspect [--summary | --full] [--ids a,b]`: Fetches the current canvas state (`--summary` defaults to stripping `content.body` so agents don't blow up their context window).
4. `usp.py clear`: Resets the canvas state via POST `/clear`.
5. `usp.py stop`: Stops the background server cleanly using its PID file (`/tmp/usp-server.pid`).