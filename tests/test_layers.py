import http.client
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

from scripts import server


ROOT = Path(__file__).resolve().parents[1]


def read_event(response):
    event = "message"
    while True:
        line = response.readline()
        if not line:
            raise EOFError("Event stream ended")
        if line.startswith(b"event: "):
            event = line[7:].decode().strip()
        elif line.startswith(b"data: "):
            data = json.loads(line[6:])
            if response.readline() != b"\n":
                raise ValueError("Missing SSE frame separator")
            return event, data


class LayerTests(unittest.TestCase):
    def setUp(self):
        state_dir = self.enterContext(tempfile.TemporaryDirectory())
        self.store = server.SceneStore(Path(state_dir) / "scene.json")
        self.enterContext(patch.object(server, "STORE", self.store))
        host = self.enterContext(server.ThreadingHTTPServer(("127.0.0.1", 0), server.USPRequestHandler))
        self.port = host.server_port
        worker = threading.Thread(target=host.serve_forever)
        worker.start()
        self.addCleanup(worker.join)
        self.addCleanup(host.shutdown)

    def request(self, method, path, payload=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=3)
        try:
            connection.request(method, path, json.dumps(payload) if payload is not None else None)
            response = connection.getresponse()
            return response.status, json.load(response)
        finally:
            connection.close()

    def stream(self, path):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=3)
        self.addCleanup(connection.close)
        connection.request("GET", path)
        response = connection.getresponse()
        self.addCleanup(response.close)
        self.assertEqual(response.status, 200)
        return response

    def cli(self, *args, envelope=None):
        result = subprocess.run(
            [sys.executable, str(ROOT / "scripts/usp.py"), *args],
            input=json.dumps(envelope) if envelope is not None else "",
            capture_output=True, text=True, check=True,
            env={**os.environ, "USP_HOST": "127.0.0.1", "USP_PORT": str(self.port)},
        )
        return json.loads(result.stdout)

    def test_cli_target_override_and_relative_layout_are_layer_local(self):
        def place(layer, x):
            return self.cli("mutate", "--layer", layer, envelope={
                "target": {"layer_id": "ignored"},
                "mutations": [
                    {"op": "upsert", "element": {"id": "anchor", "spatial": {"x": x, "y": 0}}},
                    {"op": "upsert", "element": {
                        "id": "peer", "spatial": {"place": {"relative_to": "anchor", "direction": "right"}},
                    }},
                ],
            })

        self.assertEqual(place("first", 0)["layer_id"], "first")
        self.assertEqual(place("second & more", 1000)["revision"], 1)
        result = self.cli("mutate", envelope={
            "mutations": [{"op": "patch", "element": {"id": "anchor", "semantics": {"selected": True}}}],
        })
        self.assertEqual(result["layer_id"], "second & more")
        first = self.cli("inspect", "--layer", "first")
        second = self.cli("inspect")
        self.assertEqual((first["revision"], second["revision"]), (1, 2))
        self.assertNotIn("selected", first["mutations"][0]["element"]["semantics"])
        self.assertTrue(second["mutations"][0]["element"]["semantics"]["selected"])
        self.assertEqual(first["mutations"][1]["element"]["spatial"]["x"], 328)
        self.assertEqual(second["mutations"][1]["element"]["spatial"]["x"], 1328)
        self.assertEqual(server.SceneStore(self.store.state_file).build_snapshot(), second)

    def test_sse_follows_active_or_stays_pinned_and_refreshes_on_reset(self):
        follow = self.stream("/events")
        pinned = self.stream("/events?layer=default")
        for stream in (follow, pinned):
            self.assertEqual(read_event(stream)[1]["target"]["layer_id"], "default")
            self.assertEqual(read_event(stream)[0], "layers")

        status, _ = self.request("POST", "/mutate", {
            "target": {"layer_id": "design"},
            "mutations": [{"op": "upsert", "element": {"id": "new"}}],
        })
        self.assertEqual(status, 200)
        _, snapshot = read_event(follow)
        self.assertEqual(snapshot["target"]["layer_id"], "design")
        self.assertEqual(snapshot["source"]["actor_id"], "system:host")
        self.assertEqual(snapshot["mutations"][0]["element"]["id"], "new")
        self.assertEqual(read_event(follow)[0], "layers")
        self.assertEqual(read_event(pinned)[0], "layers")

        design = self.stream("/events?layer=design")
        self.assertEqual(read_event(design), ("message", snapshot))
        self.assertEqual(read_event(design)[0], "layers")
        self.assertEqual(self.request("POST", "/clear", {"layer_id": "default"})[0], 200)
        self.assertEqual(read_event(pinned)[1]["mutations"], [])
        self.assertEqual(read_event(pinned)[0], "layers")
        self.assertEqual(read_event(follow)[0], "layers")
        self.assertEqual(read_event(design)[0], "layers")

        self.assertEqual(self.request("POST", "/clear")[0], 200)
        for stream in (follow, pinned, design):
            self.assertEqual(read_event(stream)[1]["target"]["layer_id"], "default")
            self.assertEqual([item["layer_id"] for item in read_event(stream)[1]["layers"]], ["default"])

    def test_legacy_state_loads_without_creating_layers_on_inspection(self):
        self.store.state_file.write_text(json.dumps({
            "usp": "0.2", "layer_id": "previous", "revision": 7, "elements": {"card": {"id": "card"}},
        }), encoding="utf-8")
        store = server.SceneStore(self.store.state_file)
        self.assertEqual(store.build_snapshot()["revision"], 7)
        self.assertEqual(store.build_snapshot()["mutations"][0]["element"]["id"], "card")
        self.assertEqual(store.build_snapshot(layer_id="missing")["mutations"], [])
        self.assertNotIn("missing", [item["layer_id"] for item in store.list_layers()["layers"]])

    def test_removing_layers_updates_streams_and_persists(self):
        for layer in ("default", "draft", "design"):
            self.store.apply_envelope({
                "target": {"layer_id": layer},
                "mutations": [{"op": "upsert", "element": {"id": layer}}],
            })

        follow = self.stream("/events")
        draft = self.stream("/events?layer=draft")
        default = self.stream("/events?layer=default")
        for stream in (follow, draft, default):
            read_event(stream)
            read_event(stream)

        result = self.cli("remove-layer", "--layer", "draft")
        self.assertEqual(result, {"ok": True, "layer_id": "draft", "removed": True, "active_layer_id": "design"})
        self.assertEqual(read_event(draft)[1]["target"]["layer_id"], "design")
        for stream in (follow, draft, default):
            event, catalog = read_event(stream)
            self.assertEqual(event, "layers")
            self.assertEqual([layer["layer_id"] for layer in catalog["layers"]], ["default", "design"])

        self.assertEqual(self.request("POST", "/remove-layer", {"layer_id": "design"})[0], 200)
        for stream in (follow, draft):
            event, snapshot = read_event(stream)
            self.assertEqual(event, "message")
            self.assertEqual(snapshot["target"]["layer_id"], "default")
            self.assertEqual(snapshot["mutations"][0]["element"]["id"], "default")
        for stream in (follow, draft, default):
            self.assertEqual(read_event(stream)[1]["active_layer_id"], "default")

        reloaded = server.SceneStore(self.store.state_file)
        self.assertEqual(reloaded.list_layers(), {
            "usp": "0.2", "active_layer_id": "default",
            "layers": [{"layer_id": "default", "revision": 1, "element_count": 1}],
        })

    def test_remove_layer_requires_an_existing_non_default_target(self):
        for payload, expected_status in (({}, 400), ({"layer_id": "default"}, 400), ({"layer_id": "missing"}, 404)):
            with self.subTest(payload=payload):
                status, result = self.request("POST", "/remove-layer", payload)
                self.assertEqual(status, expected_status)
                self.assertFalse(result["ok"])
        self.assertEqual(self.store.list_layers()["active_layer_id"], "default")
