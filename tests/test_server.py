import json
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from usp import server


class ServerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.store = server.SceneStore(Path(self.temp_dir.name) / "scene.json")
        self.previous_store = server.STORE
        server.STORE = self.store
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.USPRequestHandler)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        self.base_url = f"http://127.0.0.1:{self.httpd.server_port}"

    def tearDown(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join()
        server.STORE = self.previous_store
        self.temp_dir.cleanup()

    def request(self, path: str, payload: dict | None = None) -> tuple[int, dict]:
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        request = Request(
            f"{self.base_url}{path}",
            data=data,
            headers={"Content-Type": "application/json"} if data is not None else {},
        )
        try:
            with urlopen(request) as response:
                return response.status, json.loads(response.read())
        except HTTPError as exc:
            with exc:
                return exc.code, json.loads(exc.read())

    def mutate(self, mutations: list[dict], **envelope_fields: dict) -> tuple[int, dict]:
        return self.request(
            "/mutate",
            {"usp": "0.1", "mutations": mutations, **envelope_fields},
        )

    def test_test1_envelope_layout_and_inspection(self) -> None:
        status, result = self.mutate(
            [
                {
                    "op": "upsert",
                    "node": {
                        "id": "n1",
                        "semantics": {"label": "Start"},
                        "content": {"body": "Entry node"},
                    },
                },
                {
                    "op": "upsert",
                    "node": {
                        "id": "n2",
                        "geometry": {
                            "place": {"relative_to": "n1", "direction": "right"}
                        },
                        "semantics": {"label": "Next"},
                    },
                },
                {
                    "op": "upsert",
                    "node": {
                        "id": "e1",
                        "kind": "edge",
                        "endpoints": {"from": "n1", "to": "n2"},
                    },
                },
            ],
            target={"canvas_id": "demo"},
            source={"actor_id": "agent:test"},
        )

        self.assertEqual(status, 200)
        self.assertEqual(result["revision"], 1)
        status, snapshot = self.request("/inspect")
        self.assertEqual(status, 200)
        nodes = {item["node"]["id"]: item["node"] for item in snapshot["mutations"]}
        self.assertEqual(set(nodes), {"n1", "n2", "e1"})
        self.assertEqual(nodes["n1"]["content"]["body"], "Entry node")
        self.assertEqual(nodes["n2"]["geometry"]["x"], nodes["n1"]["geometry"]["x"] + 280 + 48)
        self.assertEqual(nodes["n2"]["geometry"]["y"], nodes["n1"]["geometry"]["y"])
        self.assertEqual(nodes["e1"]["endpoints"]["to"], "n2")

    def test_health_and_summary_inspection(self) -> None:
        self.mutate(
            [{"op": "upsert", "node": {"id": "n1", "content": {"body": "hidden"}}}]
        )

        status, health = self.request("/health")
        self.assertEqual((status, health["revision"]), (200, 1))
        status, summary = self.request("/inspect?detail=summary")
        self.assertEqual(status, 200)
        self.assertNotIn("body", summary["mutations"][0]["node"]["content"])

    def test_patch_and_remove_cascades_referenced_edges(self) -> None:
        self.mutate(
            [
                {"op": "upsert", "node": {"id": "n1", "semantics": {"label": "Before"}}},
                {"op": "upsert", "node": {"id": "n2"}},
                {
                    "op": "upsert",
                    "node": {
                        "id": "e1",
                        "kind": "edge",
                        "endpoints": {"from": "n1", "to": "n2"},
                    },
                },
            ]
        )
        status, _ = self.mutate(
            [{"op": "patch", "node": {"id": "n1", "semantics": {"label": "After"}}}]
        )
        self.assertEqual(status, 200)
        self.assertEqual(self.store.state["nodes"]["n1"]["semantics"]["label"], "After")

        status, _ = self.mutate([{"op": "remove", "node": {"id": "n2"}}])
        self.assertEqual(status, 200)
        self.assertEqual(set(self.store.state["nodes"]), {"n1"})

    def test_invalid_json_returns_bad_request(self) -> None:
        request = Request(
            f"{self.base_url}/mutate",
            data=b"{invalid json",
            headers={"Content-Type": "application/json"},
        )
        with self.assertRaises(HTTPError) as error:
            urlopen(request)
        self.assertEqual(error.exception.code, 400)
        with error.exception:
            self.assertIn("Invalid JSON", json.loads(error.exception.read())["error"])

    def test_failed_batch_leaves_state_unchanged(self) -> None:
        status, result = self.mutate(
            [
                {"op": "upsert", "node": {"id": "n1"}},
                {"op": "unsupported", "node": {"id": "n2"}},
            ],
            target={"canvas_id": "failed-canvas"},
        )

        self.assertEqual(status, 400)
        self.assertIn("Unsupported operation", result["error"])
        self.assertEqual(self.store.state["revision"], 0)
        self.assertEqual(self.store.state["canvas_id"], "default")
        self.assertEqual(self.store.state["nodes"], {})
        self.assertFalse(self.store.state_file.exists())


if __name__ == "__main__":
    unittest.main()