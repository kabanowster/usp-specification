#!/bin/bash

BASE_URL="http://${USP_HOST:-127.0.0.1}:${USP_PORT:-7331}"

curl -fsS -X POST "${BASE_URL}/mutate" -H "Content-Type: application/json" -d '{
     "usp": "0.2",
     "target": { "layer_id": "default" },
     "profiles": ["usp.profile.canvas-2d"],
     "source": { "actor_id": "agent:test" },
     "mutations": [
       { "op": "upsert", "element": { "id": "n1", "semantics": { "label": "Start" }, "data": { "body": "Entry node" } } },
       { "op": "upsert", "element": { "id": "n2", "spatial": { "place": { "relative_to": "n1", "direction": "right" } }, "semantics": { "label": "Next" } } },
       { "op": "upsert", "element": { "id": "e1", "type": "canvas.edge", "spatial": { "endpoints": { "from": "n1", "to": "n2" } } } }
     ]
   }' | python3 -m json.tool

curl -fsS "${BASE_URL}/inspect" | python3 -m json.tool