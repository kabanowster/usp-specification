#!/usr/bin/env python3
"""
USP v0.1 Terminal TUI Renderer (Adapter)
Subscribes to the USP Host SSE stream and renders the spatial scene graph
in any terminal using pure Python stdlib (curses + urllib).
"""

import curses
import json
import os
import threading
import time
from urllib.error import URLError
from urllib.request import Request, urlopen

HOST = os.environ.get("USP_HOST", "127.0.0.1")
PORT = int(os.environ.get("USP_PORT", "7331"))
BASE_URL = f"http://{HOST}:{PORT}"

# Scale factors mapping USP canvas units -> terminal character cells
SCALE_X = 12.0
SCALE_Y = 24.0


class TUIState:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.layer_id = "default"
        self.revision = 0
        self.elements: dict[str, dict] = {}
        self.status = "connecting"
        self.dirty = True
        self.cam_x = 0
        self.cam_y = 0

    def apply_envelope(self, envelope: dict) -> None:
        if not isinstance(envelope, dict) or not isinstance(envelope.get("mutations"), list):
            return

        with self.lock:
            target = envelope.get("target") or {}
            if target.get("layer_id"):
                self.layer_id = str(target["layer_id"])
            if isinstance(envelope.get("revision"), int):
                self.revision = envelope["revision"]

            source = envelope.get("source") or {}
            if source.get("actor_id") == "system:host":
                self.elements.clear()

            for mut in envelope["mutations"]:
                el = mut.get("element")
                if not isinstance(el, dict) or not el.get("id"):
                    continue
                eid = str(el["id"])
                if mut.get("op") == "remove":
                    self.elements.pop(eid, None)
                elif mut.get("op") in ("upsert", "patch"):
                    self.elements[eid] = el

            self.dirty = True



STATE = TUIState()


def sse_worker() -> None:
    """Background thread streaming live USP envelopes from /events."""
    while True:
        try:
            req = Request(f"{BASE_URL}/events", headers={"Accept": "text/event-stream"})
            with urlopen(req, timeout=30) as resp:
                with STATE.lock:
                    STATE.status = "connected"
                    STATE.dirty = True

                for raw_line in resp:
                    line = raw_line.decode("utf-8", errors="replace").strip()
                    if not line or line.startswith(":"):
                        continue
                    if line.startswith("data:"):
                        payload = line[5:].strip()
                        try:
                            envelope = json.loads(payload)
                            STATE.apply_envelope(envelope)
                        except json.JSONDecodeError:
                            pass
        except (URLError, OSError, TimeoutError):
            with STATE.lock:
                STATE.status = "reconnecting"
                STATE.dirty = True
            time.sleep(1.5)


def trigger_clear() -> None:
    try:
        req = Request(f"{BASE_URL}/clear", data=b"", method="POST")
        with urlopen(req, timeout=2):
            pass
    except Exception:
        pass


def to_cell_rect(geom: dict, is_group: bool = False) -> tuple[int, int, int, int]:
    cx = int(round((geom.get("x", 80)) / SCALE_X))
    cy = int(round((geom.get("y", 80)) / SCALE_Y))
    min_w = 24 if is_group else 18
    min_h = 8 if is_group else 5
    cw = max(min_w, int(round((geom.get("w", 280)) / SCALE_X)))
    ch = max(min_h, int(round((geom.get("h", 150)) / SCALE_Y)))
    return cx, cy, cw, ch


def safe_addstr(win, y: int, x: int, text: str, attr: int = 0) -> None:
    max_y, max_x = win.getmaxyx()
    if y < 1 or y >= max_y - 1 or x >= max_x - 1:
        return
    if x < 0:
        text = text[-x:]
        x = 0
    avail = (max_x - 1) - x
    if avail <= 0 or not text:
        return
    try:
        win.addstr(y, x, text[:avail], attr)
    except curses.error:
        pass


def draw_box(win, x: int, y: int, w: int, h: int, title: str, lines: list[str], attr: int, dashed: bool = False) -> None:
    tl, tr, bl, br = ("┌", "┐", "└", "┘") if dashed else ("╭", "╮", "╰", "╯")
    hz = "╌" if dashed else "─"
    vt = "┆" if dashed else "│"

    # Top border
    safe_addstr(win, y, x, tl + (hz * max(0, w - 2)) + tr, attr)

    # Interior & side borders
    for row in range(1, h - 1):
        safe_addstr(win, y + row, x, vt + (" " * max(0, w - 2)) + vt, attr)

    # Bottom border
    if h >= 2:
        safe_addstr(win, y + h - 1, x, bl + (hz * max(0, w - 2)) + br, attr)

    # Title bar
    inner_w = max(0, w - 4)
    if inner_w > 0 and h >= 3:
        header = title[:inner_w]
        safe_addstr(win, y + 1, x + 2, header, attr | curses.A_BOLD)
        if not dashed and h >= 4:
            safe_addstr(win, y + 2, x + 1, "─" * max(0, w - 2), attr)

    # Content lines
    start_row = 2 if dashed else 3
    for idx, line in enumerate(lines):
        row = y + start_row + idx
        if row >= y + h - 1:
            break
        safe_addstr(win, row, x + 2, line[:inner_w], attr)


def draw_edge(win, src_rect: tuple[int, int, int, int], dst_rect: tuple[int, int, int, int], label: str, attr: int) -> None:
    sx, sy, sw, sh = src_rect
    dx, dy, dw, dh = dst_rect

    x1, y1 = sx + sw // 2, sy + sh // 2
    x2, y2 = dx + dw // 2, dy + dh // 2

    # Snap start/end to box edges roughly
    if abs(x2 - x1) >= abs(y2 - y1):
        x1 = sx + sw if x2 >= x1 else sx - 1
        x2 = dx - 1 if x2 >= sx else dx + dw
    else:
        y1 = sy + sh if y2 >= y1 else sy - 1
        y2 = dy - 1 if y2 >= sy else dy + dh

    mid_x = (x1 + x2) // 2

    # Horizontal segment 1: x1 -> mid_x at y1
    step1 = 1 if mid_x >= x1 else -1
    for cx in range(x1, mid_x + step1, step1):
        safe_addstr(win, y1, cx, "─", attr)

    # Vertical segment: y1 -> y2 at mid_x
    if y1 != y2:
        step_y = 1 if y2 >= y1 else -1
        for cy in range(y1, y2 + step_y, step_y):
            safe_addstr(win, cy, mid_x, "│", attr)

    # Horizontal segment 2: mid_x -> x2 at y2
    step2 = 1 if x2 >= mid_x else -1
    for cx in range(mid_x, x2 + step2, step2):
        safe_addstr(win, y2, cx, "─", attr)

    # Arrowhead at destination
    arrow = "▶" if x2 >= mid_x else "◀"
    if x2 == mid_x:
        arrow = "▼" if y2 >= y1 else "▲"
    safe_addstr(win, y2, x2, arrow, attr | curses.A_BOLD)

    if label:
        safe_addstr(win, (y1 + y2) // 2, mid_x - len(label) // 2, f"[{label}]", attr)


def format_element_lines(el: dict) -> list[str]:
    sem = el.get("semantics") or {}
    data = el.get("data") or {}
    mime = data.get("mime", "text/markdown")
    body = data.get("body", "")

    if mime == "text/html":
        summary = sem.get("summary") or "Interactive HTML Widget"
        return [f"[Widget] {summary}"]

    raw_text = str(body) if body else str(sem.get("summary", ""))
    lines: list[str] = []
    for raw_line in raw_text.splitlines():
        cleaned = raw_line.strip().lstrip("#").strip()
        if cleaned:
            lines.append(cleaned)
    return lines



def render_loop(stdscr) -> None:
    curses.curs_set(0)
    stdscr.nodelay(True)
    stdscr.keypad(True)

    curses.start_color()
    curses.use_default_colors()
    curses.init_pair(1, curses.COLOR_WHITE, -1)    # neutral
    curses.init_pair(2, curses.COLOR_CYAN, -1)     # accent
    curses.init_pair(3, curses.COLOR_YELLOW, -1)   # warning / sticky
    curses.init_pair(4, curses.COLOR_RED, -1)      # critical
    curses.init_pair(5, curses.COLOR_GREEN, -1)    # status connected
    curses.init_pair(6, curses.COLOR_MAGENTA, -1)  # edges / groups

    def tone_attr(el: dict) -> int:
        style = el.get("style") or {}
        tone = style.get("tone", "neutral")
        variant = style.get("variant", "card")
        if tone == "accent":
            return curses.color_pair(2)
        if tone == "warning" or variant == "sticky":
            return curses.color_pair(3)
        if tone == "critical":
            return curses.color_pair(4)
        return curses.color_pair(1)


    t = threading.Thread(target=sse_worker, daemon=True)
    t.start()

    while True:
        ch = stdscr.getch()
        if ch != -1:
            with STATE.lock:
                if ch in (ord("q"), ord("Q")):
                    break
                elif ch in (curses.KEY_RIGHT, ord("l")):
                    STATE.cam_x -= 4
                elif ch in (curses.KEY_LEFT, ord("h")):
                    STATE.cam_x += 4
                elif ch in (curses.KEY_DOWN, ord("j")):
                    STATE.cam_y -= 2
                elif ch in (curses.KEY_UP, ord("k")):
                    STATE.cam_y += 2
                elif ch == ord("0"):
                    STATE.cam_x, STATE.cam_y = 0, 0
                elif ch in (ord("c"), ord("C")):
                    threading.Thread(target=trigger_clear, daemon=True).start()
                STATE.dirty = True

        with STATE.lock:
            if not STATE.dirty:
                time.sleep(0.03)
                continue

            stdscr.erase()
            max_y, max_x = stdscr.getmaxyx()

            # Top HUD bar
            status_color = curses.color_pair(5) if STATE.status == "connected" else curses.color_pair(3)
            hud = f" ● USP TUI | layer: {STATE.layer_id} · rev {STATE.revision} · {len(STATE.elements)} items "
            try:
                stdscr.addstr(0, 0, hud[: max_x - 1], status_color | curses.A_BOLD)
            except curses.error:
                pass

            rects: dict[str, tuple[int, int, int, int]] = {}
            groups = []
            cards = []
            edges = []

            for el in STATE.elements.values():
                el_type = el.get("type", "canvas.card")
                if el_type == "canvas.edge":
                    edges.append(el)
                elif el_type == "canvas.stroke":
                    continue
                else:
                    cx, cy, cw, ch_box = to_cell_rect(
                        el.get("spatial") or {}, is_group=(el_type == "canvas.group")
                    )
                    rect = (cx + STATE.cam_x, cy + STATE.cam_y + 1, cw, ch_box)
                    rects[el["id"]] = rect
                    if el_type == "canvas.group":
                        groups.append((el, rect))
                    else:
                        cards.append((el, rect))

            # Layer 1: Groups
            for el, (rx, ry, rw, rh) in groups:
                label = (el.get("semantics") or {}).get("label") or el["id"]
                draw_box(stdscr, rx, ry, rw, rh, f"[{label}]", [], curses.color_pair(6), dashed=True)

            # Layer 2: Edges
            for edge in edges:
                ep = (edge.get("spatial") or {}).get("endpoints") or {}
                src_r = rects.get(ep.get("from", ""))
                dst_r = rects.get(ep.get("to", ""))
                if src_r and dst_r:
                    lbl = (edge.get("semantics") or {}).get("label", "")
                    if lbl == edge["id"]:
                        lbl = ""
                    draw_edge(stdscr, src_r, dst_r, lbl, curses.color_pair(6))

            # Layer 3: Cards / Elements
            for el, (rx, ry, rw, rh) in cards:
                sem = el.get("semantics") or {}
                label = sem.get("label") or el["id"]
                role = sem.get("role")
                title = f"{label} ({role})" if role and role != "item" else label
                lines = format_element_lines(el)
                draw_box(stdscr, rx, ry, rw, rh, title, lines, tone_attr(el), dashed=False)

            # Bottom help bar
            footer = " [Arrows/hjkl] Pan · [0] Reset Camera · [c] Clear Canvas · [q] Quit "

            try:
                stdscr.addstr(max_y - 1, 0, footer[: max_x - 1], curses.A_REVERSE)
            except curses.error:
                pass
            stdscr.refresh()
            STATE.dirty = False

def main() -> None:
    curses.wrapper(render_loop)

if __name__ == "__main__":
    main()