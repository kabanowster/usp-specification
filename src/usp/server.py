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

DEFAULT_NODE_SIZE = {"w": 280, "h": 150}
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

    def _empty_state(self) -> dict:
        return {
            "usp": "0.1",
            "canvas_id": "default",
            "revision": 0,
            "nodes": {},
        }

    def _load_initial(self) -> dict:
        if self.state_file.exists():
            try:
                data = json.loads(self.state_file.read_text(encoding="utf-8"))
                if isinstance(data, dict) and "nodes" in data:
                    return data
            except (json.JSONDecodeError, OSError):
                pass
        return self._empty_state()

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

    def reset(self) -> dict:
        with self.lock:
            self.state = self._empty_state()
            self._persist()
            snapshot = self.build_snapshot(detail="full")
            self._broadcast(snapshot)
            return {"ok": True, "revision": 0}

    def build_snapshot(self, detail: str = "full", ids: list[str] | None = None) -> dict:
        with self.lock:
            mutations = []
            for node_id, node in self.state["nodes"].items():
                if ids and node_id not in ids:
                    continue
                node_copy = copy.deepcopy(node)
                if detail == "summary" and isinstance(node_copy.get("content"), dict):
                    node_copy["content"].pop("body", None)
                mutations.append({"op": "upsert", "node": node_copy})

            return {
                "usp": "0.1",
                "target": {"canvas_id": self.state["canvas_id"]},
                "source": {"actor_id": "system:host", "actor_type": "system"},
                "revision": self.state["revision"],
                "mutations": mutations,
            }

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

        mutations = envelope.get("mutations")
        if not isinstance(mutations, list) or len(mutations) == 0:
            raise ValueError("Envelope must contain a non-empty 'mutations' list.")

        target = envelope.get("target") or {}
        source = envelope.get("source") or {"actor_id": "agent:default", "actor_type": "agent"}
        source.setdefault("actor_id", "agent:default")
        source.setdefault("actor_type", "agent")

        with self.lock:
            if target.get("canvas_id"):
                self.state["canvas_id"] = str(target["canvas_id"])

            committed_mutations = []
            touched_ids: list[str] = []

            for idx, mut in enumerate(mutations):
                if not isinstance(mut, dict):
                    raise ValueError(f"Mutation at index {idx} must be an object.")
                op = mut.get("op")
                raw_node = mut.get("node")
                if not isinstance(raw_node, dict) or not raw_node.get("id"):
                    raise ValueError(f"Mutation at index {idx} requires 'node.id'.")

                node_id = str(raw_node["id"])

                if op == "upsert":
                    existing = self.state["nodes"].get(node_id)
                    normalized = self._normalize_node(raw_node, existing)
                    self.state["nodes"][node_id] = normalized
                    touched_ids.append(node_id)
                    committed_mutations.append({"op": "upsert", "node": copy.deepcopy(normalized)})

                elif op == "patch":
                    existing = self.state["nodes"].get(node_id)
                    if not existing:
                        raise ValueError(f"Cannot patch non-existent node '{node_id}'.")
                    merged = deep_merge(existing, raw_node)
                    normalized = self._normalize_node(merged, existing)
                    self.state["nodes"][node_id] = normalized
                    touched_ids.append(node_id)
                    committed_mutations.append({"op": "patch", "node": copy.deepcopy(normalized)})

                elif op == "remove":
                    if node_id in self.state["nodes"]:
                        del self.state["nodes"][node_id]
                        committed_mutations.append({"op": "remove", "node": {"id": node_id}})
                        # Referential integrity: remove any edges referencing deleted node
                        dangling = [
                            eid
                            for eid, enode in self.state["nodes"].items()
                            if enode.get("kind") == "edge"
                               and (
                                       enode.get("endpoints", {}).get("from") == node_id
                                       or enode.get("endpoints", {}).get("to") == node_id
                               )
                        ]
                        for eid in dangling:
                            del self.state["nodes"][eid]
                            committed_mutations.append({"op": "remove", "node": {"id": eid}})
                else:
                    raise ValueError(f"Unsupported operation '{op}' at index {idx}.")

            # Resolve placement & collisions for newly touched spatial nodes
            self._resolve_layout(touched_ids)

            # Refresh committed upsert/patch payloads with resolved geometry
            for item in committed_mutations:
                nid = item["node"]["id"]
                if item["op"] in ("upsert", "patch") and nid in self.state["nodes"]:
                    item["node"] = copy.deepcopy(self.state["nodes"][nid])

            self.state["revision"] += 1
            revision = self.state["revision"]
            self._persist()

            outbound = {
                "usp": "0.1",
                "target": {"canvas_id": self.state["canvas_id"]},
                "source": source,
                "revision": revision,
                "mutations": committed_mutations,
            }
            self._broadcast(outbound)
            return {"ok": True, "revision": revision, "applied": len(committed_mutations)}

    def _normalize_node(self, raw: dict, existing: dict | None) -> dict:
        kind = raw.get("kind") or (existing.get("kind") if existing else "node")
        node: dict = {
            "id": str(raw["id"]),
            "kind": kind,
        }
        if raw.get("parent_id") is not None:
            node["parent_id"] = raw["parent_id"]
        elif existing and "parent_id" in existing:
            node["parent_id"] = existing["parent_id"]

        # Semantics
        raw_sem = raw.get("semantics") or {}
        node["semantics"] = {
            "label": raw_sem.get("label") or raw.get("label") or node["id"],
            "role": raw_sem.get("role", "item"),
            "summary": raw_sem.get("summary", ""),
            "tags": raw_sem.get("tags", []),
        }

        # Appearance
        raw_app = raw.get("appearance") or {}
        node["appearance"] = {
            "variant": raw_app.get("variant", "group" if kind == "group" else "card"),
            "tone": raw_app.get("tone", "neutral"),
            "emphasis": raw_app.get("emphasis", "medium"),
        }

        # Content
        raw_content = raw.get("content") or {}
        node["content"] = {
            "mime": raw_content.get("mime", "text/markdown"),
            "body": raw_content.get("body", ""),
            "state": raw_content.get("state", {}),
        }

        # Kind-specific fields
        if kind == "edge":
            endpoints = raw.get("endpoints") or {}
            node["endpoints"] = {
                "from": str(endpoints.get("from", "")),
                "to": str(endpoints.get("to", "")),
                "directed": bool(endpoints.get("directed", True)),
            }
        else:
            default_size = DEFAULT_GROUP_SIZE if kind == "group" else DEFAULT_NODE_SIZE

            raw_geom = raw.get("geometry") or {}
            geom = {
                "w": int(raw_geom.get("w", default_size["w"])),
                "h": int(raw_geom.get("h", default_size["h"])),
                "z": int(raw_geom.get("z", 0 if kind == "group" else 1)),
            }
            if "x" in raw_geom and "y" in raw_geom:
                geom["x"] = int(raw_geom["x"])
                geom["y"] = int(raw_geom["y"])
                geom["_auto_placed"] = False
            else:
                geom["_auto_placed"] = True
            if isinstance(raw_geom.get("place"), dict):
                geom["place"] = copy.deepcopy(raw_geom["place"])
            node["geometry"] = geom

        return node

    def _resolve_layout(self, touched_ids: list[str]) -> None:
        """Resolves relative placement hints and prevents overlapping unpinned nodes."""

        spatial_nodes = [
            n for n in self.state["nodes"].values()
            if n.get("kind") != "edge" and isinstance(n.get("geometry"), dict)
        ]
        # Pass 1: Resolve explicit place directives and missing coordinates
        for nid in touched_ids:
            node = self.state["nodes"].get(nid)
            if not node or node.get("kind") == "edge":
                continue
            geom = node.get("geometry")
            if not isinstance(geom, dict):
                continue
            place = geom.get("place")
            if isinstance(place, dict) and place.get("relative_to") in self.state["nodes"]:
                anchor = self.state["nodes"][place["relative_to"]]
                ag = anchor.get("geometry", {})
                ax, ay = ag.get("x", 80), ag.get("y", 80)
                aw, ah = ag.get("w", DEFAULT_NODE_SIZE["w"]), ag.get("h", DEFAULT_NODE_SIZE["h"])
                gap = int(place.get("gap", DEFAULT_GAP))
                direction = place.get("direction", "right")
                if direction == "right":
                    geom["x"], geom["y"] = ax + aw + gap, ay
                elif direction == "left":
                    geom["x"], geom["y"] = ax - geom["w"] - gap, ay
                elif direction == "below":
                    geom["x"], geom["y"] = ax, ay + ah + gap
                elif direction == "above":
                    geom["x"], geom["y"] = ax, ay - geom["h"] - gap
                elif direction == "inside":
                    geom["x"], geom["y"] = ax + 24, ay + 56
                    geom["_auto_placed"] = True
            elif geom.get("_auto_placed"):
                # Auto-place into a clean grid slot if no coordinates were supplied
                others = [n for n in spatial_nodes if n["id"] != nid and "x" in n["geometry"]]
                if not others:
                    geom["x"], geom["y"] = 80, 80
                else:
                    col_count = 3
                    idx = len(others)
                    col = idx % col_count
                    row = idx // col_count
                    geom["x"] = 80 + col * (DEFAULT_NODE_SIZE["w"] + DEFAULT_GAP)
                    geom["y"] = 80 + row * (DEFAULT_NODE_SIZE["h"] + DEFAULT_GAP)

        # Pass 2: Lightweight collision nudging for auto-placed peer nodes (skip groups)
        for nid in touched_ids:
            node = self.state["nodes"].get(nid)
            if not node or node.get("kind") in ("edge", "group"):
                continue
            geom = node.get("geometry")
            if not isinstance(geom, dict):
                continue
            if not geom.get("_auto_placed"):
                continue
            for _ in range(25):
                collided = False
                for other in spatial_nodes:
                    if other["id"] == nid or other.get("kind") == "group":
                        continue
                    og = other["geometry"]
                    if "x" not in og or "y" not in og:
                        continue
                    if self._rects_overlap(geom, og, pad=16):
                        geom["y"] = og["y"] + og["h"] + DEFAULT_GAP
                        collided = True
                        break
                if not collided:
                    break
        # Strip internal layout flag before emitting externally
        for node in spatial_nodes:
            node["geometry"].pop("_auto_placed", None)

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
            self._send_json(HTTPStatus.OK, {"ok": True, "revision": STORE.state["revision"]})
            return
        if path == "/inspect":
            qs = parse_qs(parsed.query)
            detail = qs.get("detail", ["full"])[0]
            ids = qs.get("ids", [None])[0]
            id_list = [x.strip() for x in ids.split(",") if x.strip()] if ids else None
            snapshot = STORE.build_snapshot(detail=detail, ids=id_list)
            self._send_json(HTTPStatus.OK, snapshot)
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
        if path == "/clear":
            res = STORE.reset()
            self._send_json(HTTPStatus.OK, res)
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