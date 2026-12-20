#!/bin/bash

BASE_URL="http://${USP_HOST:-127.0.0.1}:${USP_PORT:-7331}"

curl -fsS -X POST "${BASE_URL}/mutate" -H "Content-Type: application/json" -d '{
     "usp": "0.2",
          "target": { "layer_id": "architecture" },
          "profiles": ["usp.profile.canvas-2d"],
          "source": { "actor_id": "agent:demo" },
          "mutations": [
            { "op": "upsert", "element": { "id": "grp-core", "type": "canvas.group", "spatial": { "x": 40, "y": 40, "w": 680, "h": 320 }, "semantics": { "label": "Core Pipeline", "role": "cluster" } } },
            { "op": "upsert", "element": { "id": "n-ingest", "spatial": { "x": 70, "y": 110, "w": 260, "h": 170 }, "style": { "tone": "accent" }, "semantics": { "label": "Ingest Worker", "role": "service", "tags": ["rust", "async"] }, "data": { "body": "Consumes **Kafka** events and validates schema." } } },
            { "op": "upsert", "element": { "id": "n-chart", "spatial": { "place": { "relative_to": "n-ingest", "direction": "right", "gap": 70 }, "w": 290, "h": 170 }, "semantics": { "label": "Live Throughput", "role": "widget" }, "data": { "mime": "text/html", "body": "<body style=\"margin:12px;font-family:sans-serif;background:#111;color:#eee\"><div style=\"font-size:12px;color:#8ab4f8\">Events / sec</div><div id=\"v\" style=\"font-size:28px;font-weight:bold;margin:6px 0\">14,200</div><input type=\"range\" min=\"1000\" max=\"50000\" value=\"14200\" oninput=\"document.getElementById('\''v'\'').textContent=Number(this.value).toLocaleString()\" style=\"width:100%\"></body>" } } },
            { "op": "upsert", "element": { "id": "e-flow", "type": "canvas.edge", "semantics": { "label": "streams" }, "spatial": { "endpoints": { "from": "n-ingest", "to": "n-chart" } } } }
          ]
        }' | python3 -m json.tool

curl -fsS "${BASE_URL}/inspect" | python3 -m json.tool