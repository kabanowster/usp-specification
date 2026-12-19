#!/bin/bash

set -euo pipefail

BASE_URL="http://${USP_HOST:-127.0.0.1}:${USP_PORT:-7331}"
STEP_DELAY="${USP_STEP_DELAY:-1}"

mutate() {
    curl -fsS -X POST "${BASE_URL}/mutate" -H "Content-Type: application/json" --data-binary @- | python3 -m json.tool
    sleep "$STEP_DELAY"
}

inspect() {
    curl -fsS "${BASE_URL}/inspect"
}

mutate <<'JSON'
{
  "target": { "canvas_id": "mutations-demo" },
  "source": { "actor_id": "agent:phase2-removals" },
  "mutations": [
    { "op": "upsert", "node": { "id": "p2r-a", "geometry": { "x": 100, "y": 120 }, "semantics": { "label": "Producer" } } },
    { "op": "upsert", "node": { "id": "p2r-b", "geometry": { "x": 420, "y": 120 }, "semantics": { "label": "Worker to remove" } } },
    { "op": "upsert", "node": { "id": "p2r-c", "geometry": { "x": 740, "y": 120 }, "semantics": { "label": "Archive" } } },
    { "op": "upsert", "node": { "id": "p2r-edge-ab", "kind": "edge", "semantics": { "label": "sends" }, "endpoints": { "from": "p2r-a", "to": "p2r-b" } } },
    { "op": "upsert", "node": { "id": "p2r-edge-bc", "kind": "edge", "semantics": { "label": "stores" }, "endpoints": { "from": "p2r-b", "to": "p2r-c" } } },
    { "op": "upsert", "node": { "id": "p2r-edge-ac", "kind": "edge", "semantics": { "label": "audit copy" }, "endpoints": { "from": "p2r-a", "to": "p2r-c" } } }
  ]
}
JSON

mutate <<'JSON'
{
  "target": { "canvas_id": "mutations-demo" },
  "source": { "actor_id": "agent:phase2-removals" },
  "mutations": [
    { "op": "remove", "node": { "id": "p2r-b" } }
  ]
}
JSON

inspect | python3 -c '
import json, sys
snapshot = json.load(sys.stdin)
ids = {mutation["node"]["id"] for mutation in snapshot["mutations"]}
assert "p2r-b" not in ids
assert "p2r-edge-ab" not in ids and "p2r-edge-bc" not in ids
assert "p2r-a" in ids and "p2r-c" in ids and "p2r-edge-ac" in ids
print("Cascade removal verified: deleting p2r-b also removed both connected edges.")
'

mutate <<'JSON'
{
  "target": { "canvas_id": "mutations-demo" },
  "source": { "actor_id": "agent:phase2-removals" },
  "mutations": [
    { "op": "remove", "node": { "id": "p2r-edge-ac" } }
  ]
}
JSON

inspect | python3 -c '
import json, sys
ids = {mutation["node"]["id"] for mutation in json.load(sys.stdin)["mutations"]}
assert "p2r-edge-ac" not in ids
print("Direct edge removal verified: p2r-edge-ac is absent.")
'

mutate <<'JSON'
{
  "target": { "canvas_id": "mutations-demo" },
  "source": { "actor_id": "agent:phase2-removals" },
  "mutations": [
    { "op": "upsert", "node": { "id": "p2r-b", "geometry": { "x": 420, "y": 300 }, "appearance": { "tone": "warning" }, "semantics": { "label": "Replacement worker" } } },
    { "op": "upsert", "node": { "id": "p2r-edge-ab-replacement", "kind": "edge", "semantics": { "label": "reconnected" }, "endpoints": { "from": "p2r-a", "to": "p2r-b" } } }
  ]
}
JSON

inspect | python3 -c '
import json, sys
nodes = {mutation["node"]["id"]: mutation["node"] for mutation in json.load(sys.stdin)["mutations"]}
assert nodes["p2r-b"]["semantics"]["label"] == "Replacement worker"
assert nodes["p2r-edge-ab-replacement"]["endpoints"]["from"] == "p2r-a"
assert nodes["p2r-edge-ab-replacement"]["endpoints"]["to"] == "p2r-b"
assert "p2r-edge-ab" not in nodes and "p2r-edge-bc" not in nodes and "p2r-edge-ac" not in nodes
print("Re-upsert verified: replacement node and new edge are present, removed edges stay gone.")
'