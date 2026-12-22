import copy
import json
import os
import queue
import threading
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

HOST = os.environ.get("USP_HOST", "127.0.0.1")
PORT = int(os.environ.get("USP_PORT", "7331"))
STATE_FILE = Path(os.environ.get("USP_STATE_FILE", "/tmp/usp-scene.json"))
PUBLIC_DIR = Path(__file__).resolve().parent / "public"

SUPPORTED_PROFILES = ["usp.profile.canvas-2d"]

DEFAULT_CARD_SIZE = {"w": 280, "h": 150}
DEFAULT_GROUP_SIZE = {"w": 640, "h": 420}
DEFAULT_GAP = 48


def deep_merge(base: dict, patch: dict) -> dict:
    """Recursively merges patch into base without mutating inputs."""
    result = copy.deepcopy(base)
    for k, v in patch.items():
        if isinstance(v, dict) and isinstance(result.get(k), dict):
            result[k] = deep_merge(result[k], v)
        else:
            result[k] = copy.deepcopy(v)
    return result


class SceneStore:
    def __init__(self, state_file: Path):
        self.state_file = state_file
        self.lock = threading.RLock()
        self.subscribers: list[queue.Queue] = []
        self.state = self._load_initial()

    def _new_layer(self) -> dict:
        return {
            "revision": 0,
            "elements": {},
        }

    def _empty_state(self) -> dict:
        return {
            "usp": "0.2",
            "active_layer_id": "default",
            "profiles": list(SUPPORTED_PROFILES),
            "layers": {
                "default": self._new_layer(),
            },
        }

    def _load_initial(self) -> dict:
        if self.state_file.exists():
            try:
                data = json.loads(self.state_file.read_text(encoding="utf-8"))
                if isinstance(data, dict) and data.get("usp") == "0.2" and "layers" in data:
                    return data
            except (json.JSONDecodeError, OSError):
                pass
        return self._empty_state()

    def _get_layer(self, layer_id: str | None = None) -> tuple[str, dict]:
        lid = str(layer_id or self.state.get("active_layer_id") or "default")
        if lid not in self.state["layers"]:
            self.state["layers"][lid] = self._new_layer()
        return lid, self.state["layers"][lid]

    def list_layers(self) -> dict:
        with self.lock:
            return {
                "usp": "0.2",
                "active_layer_id": self.state["active_layer_id"],
                "layers": [
                    {
                        "layer_id": lid,
                        "revision": ldata["revision"],
                        "element_count": len(ldata["elements"]),
                    }
                    for lid, ldata in self.state["layers"].items()
                ],
            }


    def _persist(self) -> None:
        self.state_file.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self.state_file.with_suffix(".tmp")
        tmp_path.write_text(
            json.dumps(self.state, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        os.replace(tmp_path, self.state_file)

    def subscribe(self) -> queue.Queue:
        q: queue.Queue = queue.Queue(maxsize=64)
        with self.lock:
            self.subscribers.append(q)
        return q

    def unsubscribe(self, q: queue.Queue) -> None:
        with self.lock:
            if q in self.subscribers:
                self.subscribers.remove(q)

    def _broadcast(self, envelope: dict) -> None:
        payload = json.dumps(envelope, ensure_ascii=False)
        dead: list[queue.Queue] = []
        for q in self.subscribers:
            try:
                q.put_nowait(payload)
            except queue.Full:
                dead.append(q)
        for q in dead:
            self.subscribers.remove(q)

    def build_snapshot(
            self,
            detail: str = "full",
            ids: list[str] | None = None,
            layer_id: str | None = None,
    ) -> dict:
        with self.lock:
            lid, layer = self._get_layer(layer_id)
            mutations = []
            for el_id, el in layer["elements"].items():
                if ids and el_id not in ids:
                    continue
                el_copy = copy.deepcopy(el)
                if detail == "summary" and isinstance(el_copy.get("data"), dict):
                    el_copy["data"].pop("body", None)
                mutations.append({"op": "upsert", "element": el_copy})

            return {
                "usp": "0.2",
                "target": {"layer_id": lid},
                "source": {"actor_id": "system:host", "actor_type": "system"},
                "revision": layer["revision"],
                "profiles": list(self.state.get("profiles", SUPPORTED_PROFILES)),
                "mutations": mutations,
            }

    def reset(self, layer_id: str | None = None) -> dict:
        with self.lock:
            if layer_id:
                lid, _ = self._get_layer(layer_id)
                self.state["layers"][lid] = self._new_layer()
            else:
                self.state = self._empty_state()
                lid = "default"
            self._persist()
            snap = self.build_snapshot(layer_id=lid)
            self._broadcast(snap)
            return snap


    def apply_envelope(self, envelope: dict) -> dict:
        with self.lock:
            previous_state = self.state
            self.state = copy.deepcopy(self.state)
            try:
                return self._apply_envelope(envelope)
            except Exception:
                self.state = previous_state
                raise

    def _apply_envelope(self, envelope: dict) -> dict:
        if not isinstance(envelope, dict):
            raise ValueError("Envelope must be a JSON object.")

        if envelope.get("usp") not in (None, "0.2"):
            raise ValueError(f"Unsupported USP version '{envelope.get('usp')}'. Expected '0.2'.")

        mutations = envelope.get("mutations")
        if not isinstance(mutations, list) or len(mutations) == 0:
            raise ValueError("Envelope must contain a non-empty 'mutations' list.")

        target = envelope.get("target") or {}
        source = envelope.get("source") or {"actor_id": "agent:default", "actor_type": "agent"}
        source.setdefault("actor_id", "agent:default")
        source.setdefault("actor_type", "agent")

        with self.lock:
            lid, layer = self._get_layer(target.get("layer_id"))
            if source.get("actor_type") == "agent":
                self.state["active_layer_id"] = lid

            elements = layer["elements"]
            committed_mutations = []
            touched_ids: list[str] = []

            for idx, mut in enumerate(mutations):
                if not isinstance(mut, dict):
                    raise ValueError(f"Mutation at index {idx} must be an object.")
                op = mut.get("op")
                raw_el = mut.get("element")
                if not isinstance(raw_el, dict) or not raw_el.get("id"):
                    raise ValueError(f"Mutation at index {idx} requires 'element.id'.")

                el_id = str(raw_el["id"])

                if op == "upsert":
                    existing = elements.get(el_id)
                    normalized = self._normalize_element(raw_el, existing)
                    elements[el_id] = normalized
                    touched_ids.append(el_id)
                    committed_mutations.append({"op": "upsert", "element": copy.deepcopy(normalized)})

                elif op == "patch":
                    existing = elements.get(el_id)
                    if not existing:
                        raise ValueError(f"Cannot patch non-existent element '{el_id}' in layer '{lid}'.")
                    merged = deep_merge(existing, raw_el)
                    normalized = self._normalize_element(merged, existing)
                    elements[el_id] = normalized
                    touched_ids.append(el_id)
                    committed_mutations.append({"op": "patch", "element": copy.deepcopy(normalized)})

                elif op == "remove":
                    if el_id in elements:
                        del elements[el_id]
                        committed_mutations.append({"op": "remove", "element": {"id": el_id}})
                        dangling = [
                            eid
                            for eid, eel in elements.items()
                            if eel.get("type") == "canvas.edge"
                               and (
                                       eel.get("spatial", {}).get("endpoints", {}).get("from") == el_id
                                       or eel.get("spatial", {}).get("endpoints", {}).get("to") == el_id
                               )
                        ]
                        for eid in dangling:
                            del elements[eid]
                            committed_mutations.append({"op": "remove", "element": {"id": eid}})
                else:
                    raise ValueError(f"Unsupported operation '{op}' at index {idx}.")

            self._resolve_layout(layer, touched_ids)

            for item in committed_mutations:
                eid = item["element"]["id"]
                if item["op"] in ("upsert", "patch") and eid in elements:
                    item["element"] = copy.deepcopy(elements[eid])

            layer["revision"] += 1
            revision = layer["revision"]
            self._persist()

            outbound = {
                "usp": "0.2",
                "target": {"layer_id": lid},
                "source": source,
                "revision": revision,
                "profiles": list(self.state.get("profiles", SUPPORTED_PROFILES)),
                "mutations": committed_mutations,
            }
            self._broadcast(outbound)
            return {"ok": True, "layer_id": lid, "revision": revision, "applied": len(committed_mutations)}

    def _normalize_element(self, raw: dict, existing: dict | None) -> dict:
        el_type = raw.get("type") or (existing.get("type") if existing else "canvas.card")
        el: dict = {
            "id": str(raw["id"]),
            "type": str(el_type),
        }

        if "parent_id" in raw:
            el["parent_id"] = raw["parent_id"]
        elif existing and "parent_id" in existing:
            el["parent_id"] = existing["parent_id"]

        # Open facet bags (preserve all profile/custom keys)
        sem = copy.deepcopy(raw.get("semantics") or {})
        sem.setdefault("label", el["id"])
        el["semantics"] = sem

        style = copy.deepcopy(raw.get("style") or {})
        style.setdefault("variant", "group" if el_type == "canvas.group" else "card")
        style.setdefault("tone", "neutral")
        style.setdefault("emphasis", "medium")
        el["style"] = style

        data = copy.deepcopy(raw.get("data") or {})
        data.setdefault("mime", "text/markdown")
        data.setdefault("body", "")
        el["data"] = data

        spatial = copy.deepcopy(raw.get("spatial") or {})
        if el_type == "canvas.edge":
            ep = spatial.get("endpoints") or {}
            spatial["endpoints"] = {
                "from": str(ep.get("from", "")),
                "to": str(ep.get("to", "")),
                "directed": bool(ep.get("directed", True)),
            }
        elif el_type != "canvas.stroke":
            default_size = DEFAULT_GROUP_SIZE if el_type == "canvas.group" else DEFAULT_CARD_SIZE
            spatial["w"] = int(spatial.get("w", default_size["w"]))
            spatial["h"] = int(spatial.get("h", default_size["h"]))
            spatial["z"] = int(spatial.get("z", 0 if el_type == "canvas.group" else 1))

            if "x" in spatial and "y" in spatial:
                spatial["x"] = int(spatial["x"])
                spatial["y"] = int(spatial["y"])
                spatial["_auto_placed"] = False
            else:
                spatial["_auto_placed"] = True

        el["spatial"] = spatial
        return el

    def _resolve_layout(self, touched_ids: list[str]) -> None:
        """Resolves relative placement hints and prevents overlapping unpinned elements."""
        spatial_els = [
            e for e in self.state["elements"].values()
            if e.get("type") not in ("canvas.edge", "canvas.stroke")
               and isinstance(e.get("spatial"), dict)
        ]

        # Pass 1: Resolve explicit place directives and missing coordinates
        for eid in touched_ids:
            el = self.state["elements"].get(eid)
            if not el or el.get("type") in ("canvas.edge", "canvas.stroke"):
                continue
            sp = el.get("spatial")
            if not isinstance(sp, dict):
                continue
            place = sp.get("place")

            if isinstance(place, dict) and place.get("relative_to") in self.state["elements"]:
                anchor = self.state["elements"][place["relative_to"]]
                ag = anchor.get("spatial", {})
                ax, ay = ag.get("x", 80), ag.get("y", 80)
                aw, ah = ag.get("w", DEFAULT_CARD_SIZE["w"]), ag.get("h", DEFAULT_CARD_SIZE["h"])
                gap = int(place.get("gap", DEFAULT_GAP))
                direction = place.get("direction", "right")

                if direction == "right":
                    sp["x"], sp["y"] = ax + aw + gap, ay
                elif direction == "left":
                    sp["x"], sp["y"] = ax - sp["w"] - gap, ay
                elif direction == "below":
                    sp["x"], sp["y"] = ax, ay + ah + gap
                elif direction == "above":
                    sp["x"], sp["y"] = ax, ay - sp["h"] - gap
                elif direction == "inside":
                    sp["x"], sp["y"] = ax + 24, ay + 56
                sp["_auto_placed"] = True

            elif sp.get("_auto_placed"):
                others = [e for e in spatial_els if e["id"] != eid and "x" in e["spatial"]]
                if not others:
                    sp["x"], sp["y"] = 80, 80
                else:
                    col_count = 3
                    idx = len(others)
                    col = idx % col_count
                    row = idx // col_count
                    sp["x"] = 80 + col * (DEFAULT_CARD_SIZE["w"] + DEFAULT_GAP)
                    sp["y"] = 80 + row * (DEFAULT_CARD_SIZE["h"] + DEFAULT_GAP)

        # Pass 2: Lightweight collision nudging for auto-placed peer cards (skip groups)
        for eid in touched_ids:
            el = self.state["elements"].get(eid)
            if not el or el.get("type") in ("canvas.edge", "canvas.stroke", "canvas.group"):
                continue
            sp = el.get("spatial")
            if not isinstance(sp, dict) or not sp.get("_auto_placed"):
                continue

            for _ in range(25):
                collided = False
                for other in spatial_els:
                    if other["id"] == eid or other.get("type") == "canvas.group":
                        continue
                    og = other["spatial"]
                    if "x" not in og or "y" not in og:
                        continue
                    if self._rects_overlap(sp, og, pad=16):
                        sp["y"] = og["y"] + og["h"] + DEFAULT_GAP
                        collided = True
                        break
                if not collided:
                    break

        for el in spatial_els:
            el["spatial"].pop("_auto_placed", None)

    @staticmethod
    def _rects_overlap(a: dict, b: dict, pad: int = 0) -> bool:
        return not (
                a["x"] + a["w"] + pad <= b["x"]
                or b["x"] + b["w"] + pad <= a["x"]
                or a["y"] + a["h"] + pad <= b["y"]
                or b["y"] + b["h"] + pad <= a["y"]
        )


STORE = SceneStore(STATE_FILE)


class USPRequestHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args) -> None:
        # Keep stdout clean; log errors only
        if len(args) > 1 and str(args[1]).startswith(("4", "5")):
            super().log_message(format, *args)

    def _send_json(self, status: int, payload: dict) -> None:
        body = json.dumps(payload, indent=2, ensure_ascii=False).encode("utf-8")

        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self) -> None:
        self.send_response(HTTPStatus.NO_CONTENT)

        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def do_GET(self) -> None:
        parsed = urlparse(self.path)

        path = parsed.path
        if path == "/health":
            self._send_json(HTTPStatus.OK, {"ok": True})
            return

        if path == "/layers":
            self._send_json(200, STORE.list_layers())
            return

        if path == "/inspect":
            params = parse_qs(parsed.query)
            detail = params.get("detail", ["full"])[0]
            layer_id = params.get("layer", [None])[0]
            raw_ids = params.get("ids", [None])[0]
            ids = [i.strip() for i in raw_ids.split(",") if i.strip()] if raw_ids else None
            self._send_json(200, STORE.build_snapshot(detail=detail, ids=ids, layer_id=layer_id))
            return

        if path == "/events":
            self._handle_sse()
            return
        if path in ("/", "/index.html"):
            index_file = PUBLIC_DIR / "index.html"
            if index_file.exists():
                content = index_file.read_bytes()
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(content)))
                self.end_headers()
                self.wfile.write(content)
                return
            else:
                msg = b"USP Host RunningPhase 2 public/index.html not installed yet."
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(msg)))
                self.end_headers()
                self.wfile.write(msg)
                return
        self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "Not found"})

    def do_POST(self) -> None:
        parsed = urlparse(self.path)

        path = parsed.path
        if parsed.path == "/clear":
            length = int(self.headers.get("Content-Length", "0"))
            layer_id = None
            if length > 0:
                try:
                    data = json.loads(self.rfile.read(length).decode("utf-8"))
                    if isinstance(data, dict):
                        layer_id = data.get("layer_id")
                except json.JSONDecodeError:
                    pass
            STORE.reset(layer_id=layer_id)
            self._send_json(200, {"ok": True, "layer_id": layer_id or "all", "cleared": True})
            return

        if path == "/mutate":
            try:
                length = int(self.headers.get("Content-Length", "0"))
                raw_body = self.rfile.read(length).decode("utf-8")
                envelope = json.loads(raw_body)
                result = STORE.apply_envelope(envelope)
                self._send_json(HTTPStatus.OK, result)
            except json.JSONDecodeError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": f"Invalid JSON: {exc}"})
            except ValueError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": str(exc)})
            except Exception as exc:
                self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"ok": False, "error": str(exc)})
            return
        self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "Not found"})

    def _handle_sse(self) -> None:
        self.send_response(HTTPStatus.OK)

        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "keep-alive")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        q = STORE.subscribe()
        try:
            # Immediately push full snapshot on connect
            initial = json.dumps(STORE.build_snapshot(detail="full"), ensure_ascii=False)
            self.wfile.write(f"data: {initial}\n\n".encode("utf-8"))
            self.wfile.flush()
            while True:
                try:
                    msg = q.get(timeout=15)
                    self.wfile.write(f"data: {msg}\n\n".encode("utf-8"))
                    self.wfile.flush()
                except queue.Empty:
                    # Keep-alive heartbeat comment
                    self.wfile.write(b": ping\n\n")
                    self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass
        finally:
            STORE.unsubscribe(q)


def main() -> None:
    server = ThreadingHTTPServer((HOST, PORT), USPRequestHandler)

    print(f"USP Host listening on http://{HOST}:{PORT} (state: {STATE_FILE})", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()