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
  "source": { "actor_id": "agent:phase2-mutations" },
  "mutations": [
    { "op": "upsert", "element": { "id": "p2m-group", "type": "canvas.group", "spatial": { "x": 50, "y": 50, "w": 760, "h": 380 }, "semantics": { "label": "Mutation walkthrough", "role": "cluster" } } },
    { "op": "upsert", "element": { "id": "p2m-api", "spatial": { "x": 90, "y": 140, "w": 210, "h": 150 }, "style": { "tone": "accent" }, "semantics": { "label": "API", "role": "service", "tags": ["http", "public"] }, "data": { "body": "Accepts incoming requests." } } },
    { "op": "upsert", "element": { "id": "p2m-worker", "spatial": { "x": 350, "y": 140, "w": 210, "h": 150 }, "semantics": { "label": "Worker", "role": "service", "tags": ["queue"] }, "data": { "body": "Processes queued jobs." } } },
    { "op": "upsert", "element": { "id": "p2m-store", "spatial": { "x": 610, "y": 140, "w": 170, "h": 150 }, "style": { "tone": "accent" }, "semantics": { "label": "Store", "role": "database" }, "data": { "body": "Persists results." } } },
    { "op": "upsert", "element": { "id": "p2m-edge-api-worker", "type": "canvas.edge", "semantics": { "label": "enqueues" }, "spatial": { "endpoints": { "from": "p2m-api", "to": "p2m-worker" } } } },
    { "op": "upsert", "element": { "id": "p2m-edge-worker-store", "type": "canvas.edge", "semantics": { "label": "writes" }, "spatial": { "endpoints": { "from": "p2m-worker", "to": "p2m-store" } } } }
  ]
}
JSON

mutate <<'JSON'
{
  "usp": "0.2",
  "target": { "layer_id": "mutations-demo" },
  "source": { "actor_id": "agent:phase2-mutations" },
  "mutations": [
    { "op": "patch", "element": { "id": "p2m-worker", "spatial": { "x": 390, "y": 230 } } }
  ]
}
JSON

mutate <<'JSON'
{
  "usp": "0.2",
  "target": { "layer_id": "mutations-demo" },
  "source": { "actor_id": "agent:phase2-mutations" },
  "mutations": [
    { "op": "patch", "element": { "id": "p2m-worker", "style": { "tone": "warning" } } }
  ]
}
JSON

mutate <<'JSON'
{
  "usp": "0.2",
  "target": { "layer_id": "mutations-demo" },
  "source": { "actor_id": "agent:phase2-mutations" },
  "mutations": [
    { "op": "patch", "element": { "id": "p2m-worker", "style": { "tone": "critical" } } }
  ]
}
JSON

mutate <<'JSON'
{
  "usp": "0.2",
  "target": { "layer_id": "mutations-demo" },
  "source": { "actor_id": "agent:phase2-mutations" },
  "mutations": [
    { "op": "patch", "element": { "id": "p2m-worker", "data": { "body": "Updated job processor: **retrying** transient failures." }, "semantics": { "summary": "Retries failed jobs with backoff." } } }
  ]
}
JSON

mutate <<'JSON'
{
  "usp": "0.2",
  "target": { "layer_id": "mutations-demo" },
  "source": { "actor_id": "agent:phase2-mutations" },
  "mutations": [
    { "op": "patch", "element": { "id": "p2m-worker", "semantics": { "tags": ["queue", "retrying", "healthy"] } } },
    { "op": "patch", "element": { "id": "p2m-edge-api-worker", "semantics": { "label": "routes jobs" }, "style": { "tone": "accent" } } }
  ]
}
JSON

inspect | python3 -c '
import json, sys
snapshot = json.load(sys.stdin)
nodes = {mutation["element"]["id"]: mutation["element"] for mutation in snapshot["mutations"]}
worker = nodes["p2m-worker"]
edge = nodes["p2m-edge-api-worker"]
assert worker["spatial"]["x"] == 390 and worker["spatial"]["y"] == 230
assert worker["style"]["tone"] == "critical"
assert worker["data"]["body"] == "Updated job processor: **retrying** transient failures."
assert worker["semantics"]["summary"] == "Retries failed jobs with backoff."
assert worker["semantics"]["tags"] == ["queue", "retrying", "healthy"]
assert edge["semantics"]["label"] == "routes jobs" and edge["style"]["tone"] == "accent"
print("Patch showcase verified: spatial, style, data, tags, and edge label/tone.")
'