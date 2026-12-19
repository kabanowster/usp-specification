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
  "usp": "0.1",
  "target": { "canvas_id": "mutations-demo" },
  "source": { "actor_id": "agent:phase2-mutations" },
  "mutations": [
    { "op": "upsert", "node": { "id": "p2m-group", "kind": "group", "geometry": { "x": 50, "y": 50, "w": 760, "h": 380 }, "semantics": { "label": "Mutation walkthrough", "role": "cluster" } } },
    { "op": "upsert", "node": { "id": "p2m-api", "geometry": { "x": 90, "y": 140, "w": 210, "h": 150 }, "appearance": { "tone": "accent" }, "semantics": { "label": "API", "role": "service", "tags": ["http", "public"] }, "content": { "body": "Accepts incoming requests." } } },
    { "op": "upsert", "node": { "id": "p2m-worker", "geometry": { "x": 350, "y": 140, "w": 210, "h": 150 }, "semantics": { "label": "Worker", "role": "service", "tags": ["queue"] }, "content": { "body": "Processes queued jobs." } } },
    { "op": "upsert", "node": { "id": "p2m-store", "geometry": { "x": 610, "y": 140, "w": 170, "h": 150 }, "appearance": { "tone": "accent" }, "semantics": { "label": "Store", "role": "database" }, "content": { "body": "Persists results." } } },
    { "op": "upsert", "node": { "id": "p2m-edge-api-worker", "kind": "edge", "semantics": { "label": "enqueues" }, "endpoints": { "from": "p2m-api", "to": "p2m-worker" } } },
    { "op": "upsert", "node": { "id": "p2m-edge-worker-store", "kind": "edge", "semantics": { "label": "writes" }, "endpoints": { "from": "p2m-worker", "to": "p2m-store" } } }
  ]
}
JSON

mutate <<'JSON'
{
  "target": { "canvas_id": "mutations-demo" },
  "source": { "actor_id": "agent:phase2-mutations" },
  "mutations": [
    { "op": "patch", "node": { "id": "p2m-worker", "geometry": { "x": 390, "y": 230 } } }
  ]
}
JSON

mutate <<'JSON'
{
  "target": { "canvas_id": "mutations-demo" },
  "source": { "actor_id": "agent:phase2-mutations" },
  "mutations": [
    { "op": "patch", "node": { "id": "p2m-worker", "appearance": { "tone": "warning" } } }
  ]
}
JSON

mutate <<'JSON'
{
  "target": { "canvas_id": "mutations-demo" },
  "source": { "actor_id": "agent:phase2-mutations" },
  "mutations": [
    { "op": "patch", "node": { "id": "p2m-worker", "appearance": { "tone": "critical" } } }
  ]
}
JSON

mutate <<'JSON'
{
  "target": { "canvas_id": "mutations-demo" },
  "source": { "actor_id": "agent:phase2-mutations" },
  "mutations": [
    { "op": "patch", "node": { "id": "p2m-worker", "content": { "body": "Updated job processor: **retrying** transient failures." }, "semantics": { "summary": "Retries failed jobs with backoff." } } }
  ]
}
JSON

mutate <<'JSON'
{
  "target": { "canvas_id": "mutations-demo" },
  "source": { "actor_id": "agent:phase2-mutations" },
  "mutations": [
    { "op": "patch", "node": { "id": "p2m-worker", "semantics": { "tags": ["queue", "retrying", "healthy"] } } },
    { "op": "patch", "node": { "id": "p2m-edge-api-worker", "semantics": { "label": "routes jobs" }, "appearance": { "tone": "accent" } } }
  ]
}
JSON

inspect | python3 -c '
import json, sys
snapshot = json.load(sys.stdin)
nodes = {mutation["node"]["id"]: mutation["node"] for mutation in snapshot["mutations"]}
worker = nodes["p2m-worker"]
edge = nodes["p2m-edge-api-worker"]
assert worker["geometry"]["x"] == 390 and worker["geometry"]["y"] == 230
assert worker["appearance"]["tone"] == "critical"
assert worker["content"]["body"] == "Updated job processor: **retrying** transient failures."
assert worker["semantics"]["summary"] == "Retries failed jobs with backoff."
assert worker["semantics"]["tags"] == ["queue", "retrying", "healthy"]
assert edge["semantics"]["label"] == "routes jobs" and edge["appearance"]["tone"] == "accent"
print("Patch showcase verified: geometry, appearance, content, tags, and edge label/tone.")
'