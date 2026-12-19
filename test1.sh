#!/bin/bash

BASE_URL="http://${USP_HOST:-127.0.0.1}:${USP_PORT:-7331}"

curl -fsS -X POST "${BASE_URL}/mutate" -H "Content-Type: application/json" -d '{
     "usp": "0.1",
     "target": { "canvas_id": "demo" },
     "source": { "actor_id": "agent:test" },
     "mutations": [
       { "op": "upsert", "node": { "id": "n1", "semantics": { "label": "Start" }, "content": { "body": "Entry node" } } },
       { "op": "upsert", "node": { "id": "n2", "geometry": { "place": { "relative_to": "n1", "direction": "right" } }, "semantics": { "label": "Next" } } },
       { "op": "upsert", "node": { "id": "e1", "kind": "edge", "endpoints": { "from": "n1", "to": "n2" } } }
     ]
   }' | python3 -m json.tool

curl -fsS "${BASE_URL}/inspect" | python3 -m json.tool