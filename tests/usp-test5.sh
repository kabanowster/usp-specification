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
  "source": { "actor_id": "agent:phase2-content" },
  "mutations": [
    { "op": "upsert", "element": { "id": "p2c-content", "spatial": { "x": 100, "y": 120, "w": 270, "h": 190 }, "semantics": { "label": "Content MIME cycle", "role": "preview" }, "data": { "mime": "text/markdown", "body": "# Starting state\nThis begins as **Markdown**." } } },
    { "op": "upsert", "element": { "id": "p2c-sticky", "spatial": { "x": 430, "y": 120 }, "style": { "variant": "sticky", "emphasis": "low", "tone": "warning" }, "semantics": { "label": "Sticky note", "tags": ["sticky"] }, "data": { "body": "Low emphasis sticky card." } } },
    { "op": "upsert", "element": { "id": "p2c-pill", "spatial": { "x": 760, "y": 120 }, "style": { "variant": "pill", "emphasis": "high", "tone": "accent" }, "semantics": { "label": "Pill badge", "role": "status" }, "data": { "body": "High emphasis pill." } } }
  ]
}
JSON

mutate <<'JSON'
{
  "usp": "0.2",
  "target": { "layer_id": "mutations-demo" },
  "source": { "actor_id": "agent:phase2-content" },
  "mutations": [
    { "op": "patch", "element": { "id": "p2c-content", "data": { "mime": "text/plain", "body": "Plain text body:\nline two remains visible." } } }
  ]
}
JSON

mutate <<'JSON'
{
  "usp": "0.2",
  "target": { "layer_id": "mutations-demo" },
  "source": { "actor_id": "agent:phase2-content" },
  "mutations": [
    { "op": "patch", "element": { "id": "p2c-content", "data": { "mime": "application/json", "body": { "phase": 2, "metrics": { "events": 42, "healthy": true } } } } }
  ]
}
JSON

mutate <<'JSON'
{
  "usp": "0.2",
  "target": { "layer_id": "mutations-demo" },
  "source": { "actor_id": "agent:phase2-content" },
  "mutations": [
    { "op": "patch", "element": { "id": "p2c-content", "data": { "mime": "text/html", "body": "<main style=\"font-family:sans-serif;padding:16px;color:#234\"><h2>Live HTML card</h2><p>Rendered in a sandboxed frame.</p></main>" } } }
  ]
}
JSON

mutate <<'JSON'
{
  "usp": "0.2",
  "target": { "layer_id": "mutations-demo" },
  "source": { "actor_id": "agent:phase2-content" },
  "mutations": [
    { "op": "patch", "element": { "id": "p2c-sticky", "style": { "emphasis": "high" } } },
    { "op": "patch", "element": { "id": "p2c-pill", "style": { "emphasis": "low" } } }
  ]
}
JSON

inspect | python3 -c '
import json, sys
nodes = {mutation["element"]["id"]: mutation["element"] for mutation in json.load(sys.stdin)["mutations"]}
content = nodes["p2c-content"]["data"]
assert content["mime"] == "text/html"
assert "<h2>Live HTML card</h2>" in content["body"]
assert nodes["p2c-sticky"]["style"]["variant"] == "sticky"
assert nodes["p2c-sticky"]["style"]["emphasis"] == "high"
assert nodes["p2c-pill"]["style"]["variant"] == "pill"
assert nodes["p2c-pill"]["style"]["emphasis"] == "low"
print("Content and appearance showcase verified: MIME cycle, sticky/pill variants, and emphasis patches.")
'