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
  "usp": "0.2",
  "target": { "layer_id": "mutations-demo" },
  "profiles": ["usp.profile.canvas-2d"],
  "source": { "actor_id": "agent:phase2-removals" },
  "mutations": [
    { "op": "upsert", "element": { "id": "p2r-a", "spatial": { "x": 100, "y": 120 }, "semantics": { "label": "Producer" } } },
    { "op": "upsert", "element": { "id": "p2r-b", "spatial": { "x": 420, "y": 120 }, "semantics": { "label": "Worker to remove" } } },
    { "op": "upsert", "element": { "id": "p2r-c", "spatial": { "x": 740, "y": 120 }, "semantics": { "label": "Archive" } } },
    { "op": "upsert", "element": { "id": "p2r-edge-ab", "type": "canvas.edge", "semantics": { "label": "sends" }, "spatial": { "endpoints": { "from": "p2r-a", "to": "p2r-b" } } } },
    { "op": "upsert", "element": { "id": "p2r-edge-bc", "type": "canvas.edge", "semantics": { "label": "stores" }, "spatial": { "endpoints": { "from": "p2r-b", "to": "p2r-c" } } } },
    { "op": "upsert", "element": { "id": "p2r-edge-ac", "type": "canvas.edge", "semantics": { "label": "audit copy" }, "spatial": { "endpoints": { "from": "p2r-a", "to": "p2r-c" } } } }
  ]
}
JSON

mutate <<'JSON'
{
  "usp": "0.2",
  "target": { "layer_id": "mutations-demo" },
  "source": { "actor_id": "agent:phase2-removals" },
  "mutations": [
    { "op": "remove", "element": { "id": "p2r-b" } }
  ]
}
JSON

inspect | python3 -c '
import json, sys
snapshot = json.load(sys.stdin)
ids = {mutation["element"]["id"] for mutation in snapshot["mutations"]}
assert "p2r-b" not in ids
assert "p2r-edge-ab" not in ids and "p2r-edge-bc" not in ids
assert "p2r-a" in ids and "p2r-c" in ids and "p2r-edge-ac" in ids
print("Cascade removal verified: deleting p2r-b also removed both connected edges.")
'

mutate <<'JSON'
{
  "usp": "0.2",
  "target": { "layer_id": "mutations-demo" },
  "source": { "actor_id": "agent:phase2-removals" },
  "mutations": [
    { "op": "remove", "element": { "id": "p2r-edge-ac" } }
  ]
}
JSON

inspect | python3 -c '
import json, sys
ids = {mutation["element"]["id"] for mutation in json.load(sys.stdin)["mutations"]}
assert "p2r-edge-ac" not in ids
print("Direct edge removal verified: p2r-edge-ac is absent.")
'

mutate <<'JSON'
{
  "usp": "0.2",
  "target": { "layer_id": "mutations-demo" },
  "source": { "actor_id": "agent:phase2-removals" },
  "mutations": [
    { "op": "upsert", "element": { "id": "p2r-b", "spatial": { "x": 420, "y": 300 }, "style": { "tone": "warning" }, "semantics": { "label": "Replacement worker" } } },
    { "op": "upsert", "element": { "id": "p2r-edge-ab-replacement", "type": "canvas.edge", "semantics": { "label": "reconnected" }, "spatial": { "endpoints": { "from": "p2r-a", "to": "p2r-b" } } } }
  ]
}
JSON

inspect | python3 -c '
import json, sys
nodes = {mutation["element"]["id"]: mutation["element"] for mutation in json.load(sys.stdin)["mutations"]}
assert nodes["p2r-b"]["semantics"]["label"] == "Replacement worker"
assert nodes["p2r-edge-ab-replacement"]["spatial"]["endpoints"]["from"] == "p2r-a"
assert nodes["p2r-edge-ab-replacement"]["spatial"]["endpoints"]["to"] == "p2r-b"
assert "p2r-edge-ab" not in nodes and "p2r-edge-bc" not in nodes and "p2r-edge-ac" not in nodes
print("Re-upsert verified: replacement node and new edge are present, removed edges stay gone.")
'