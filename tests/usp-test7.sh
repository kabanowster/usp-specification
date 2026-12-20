#!/bin/bash

python3 scripts/usp.py mutate << 'EOF'
{
  "usp": "0.2",
  "target": { "layer_id": "v02-demo" },
  "source": { "actor_id": "agent:tester" },
  "profiles": ["usp.profile.canvas-2d"],
  "mutations": [
    {
      "op": "upsert",
      "element": {
        "id": "el-title",
        "type": "canvas.card",
        "spatial": { "x": 80, "y": 40, "w": 420, "h": 50 },
        "style": { "variant": "raw", "tone": "accent" },
        "data": { "body": "# USP v0.2 Multi-Renderer Demo" }
      }
    },
    {
      "op": "upsert",
      "element": {
        "id": "el-card-a",
        "type": "canvas.card",
        "spatial": { "x": 80, "y": 120, "w": 260, "h": 140 },
        "semantics": { "label": "Core Protocol", "role": "spec" },
        "style": { "tone": "accent" },
        "data": { "body": "Strict envelope + 4 open facets." }
      }
    },
    {
      "op": "upsert",
      "element": {
        "id": "el-card-b",
        "type": "canvas.card",
        "spatial": { "place": { "relative_to": "el-card-a", "direction": "right", "gap": 70 } },
        "semantics": { "label": "Canvas 2D Profile", "role": "profile" },
        "style": { "variant": "sticky", "tone": "warning" },
        "data": { "body": "Cards, groups, edges & freehand strokes." }
      }
    },
    {
      "op": "upsert",
      "element": {
        "id": "el-edge-1",
        "type": "canvas.edge",
        "spatial": { "endpoints": { "from": "el-card-a", "to": "el-card-b", "directed": true } },
        "semantics": { "label": "extends" }
      }
    },
    {
      "op": "upsert",
      "element": {
        "id": "el-underline",
        "type": "canvas.stroke",
        "spatial": { "points": [[80, 95], [220, 102], [390, 92]] },
        "style": { "tone": "critical", "emphasis": "high" }
      }
    }
  ]
}
EOF