---
name: spatial-canvas
description: Render visual diagrams, architecture maps, research boards, comparisons, and interactive HTML widgets onto a live 2D infinite canvas via the Universal Spatial Protocol (USP). Use whenever visual layout, spatial relationships, or interactive controls communicate results better than linear text.
---

# Spatial Canvas (usp/0.1)

Use this skill to project structured diagrams, system architectures, multi-card comparisons, or interactive HTML micro-apps onto a live browser canvas (`http://127.0.0.1:7331`).

## Workflow

1. Start & Share URL (First Use):
   Run `python3 scripts/usp.py start` (resolving `scripts/` relative to this `SKILL.md`). If `"already_running": false`, share `http://127.0.0.1:7331` with the user so they can open the live canvas.
2. Inspect Before Editing Existing State:
   Before modifying or expanding an existing board, run `python3 scripts/usp.py inspect --summary` to see existing node IDs, labels, and layout without wasting context tokens on full bodies. Use `--full` only when you need to read specific node contents.
3. Batch Mutations in One Call:
   Group related nodes, containers, and edges into a single `python3 scripts/usp.py mutate << 'EOF' ... EOF` invocation using deterministic semantic IDs (e.g., `"api-gw"`, `"edge-gw-auth"`).

## CLI Commands

* `python3 scripts/usp.py start` — Ensures the local host server is running and prints its URL.
* `python3 scripts/usp.py inspect [--summary | --full] [--ids id1,id2]` — Reads current canvas state as a USP envelope.
* `python3 scripts/usp.py mutate << 'EOF' ... EOF` — Applies `upsert`, `patch`, or `remove` operations from stdin (or a file path).
* `python3 scripts/usp.py clear` — Resets the canvas to an empty state.

## Best Practices for Clean Visuals

* **Avoid Manual Pixel Math:** Omit `x/y` for initial placement or use `geometry.place` (`{"relative_to": "<id>", "direction": "right" | "below" | "left" | "above" | "inside", "gap": 56}`).
* **Group Related Items:** Use `kind: "group"` with generous dimensions (`w: 640, h: 380`) to visually cluster subsystems, then place child nodes inside using `"place": {"relative_to": "<group-id>", "direction": "inside"}` or explicit offsets within the group's bounds.
* **Keep Cards Concise:** Put short, scannable Markdown bullets in `content.body` (`w: 280, h: 160`). Reserve `mime: "text/html"` for interactive sliders, calculators, charts, or SVG diagrams (rendered inside a sandboxed iframe).
* **Use Semantic Tones Sparingly:** Reserve `tone: "accent"`, `"warning"`, and `"critical"` to highlight key focal points, risks, or bottlenecks; keep standard cards `"neutral"`.

## USP Mutation Reference

```json
{
  "target": {
    "canvas_id": "architecture"
  },
  "source": {
    "actor_id": "agent:assistant"
  },
  "mutations": [
    {
      "op": "upsert",
      "node": {
        "id": "svc-gateway",
        "kind": "node",
        "geometry": {
          "w": 280,
          "h": 150
        },
        "semantics": {
          "label": "API Gateway",
          "role": "service",
          "tags": [
            "edge"
          ]
        },
        "appearance": {
          "variant": "card",
          "tone": "accent",
          "emphasis": "high"
        },
        "content": {
          "mime": "text/markdown",
          "body": "- Terminates TLS\n- Rate limits per tenant"
        }
      }
    },
    {
      "op": "upsert",
      "node": {
        "id": "svc-auth",
        "geometry": {
          "w": 280,
          "h": 150,
          "place": {
            "relative_to": "svc-gateway",
            "direction": "right",
            "gap": 64
          }
        },
        "semantics": {
          "label": "Auth Worker",
          "role": "service"
        },
        "content": {
          "mime": "text/markdown",
          "body": "- Validates JWT\n- Checks Redis ACLs"
        }
      }
    },
    {
      "op": "upsert",
      "node": {
        "id": "edge-gw-auth",
        "kind": "edge",
        "semantics": {
          "label": "verifies"
        },
        "endpoints": {
          "from": "svc-gateway",
          "to": "svc-auth",
          "directed": true
        }
      }
    }
  ]
}
```

## Supported Operations & Properties

* **op**: `"upsert"` (create or replace), `"patch"` (partial deep-merge update), `"remove"` (deletes node and automatically prunes connected edges).
* **kind**: `"node"` (default), `"group"` (background container frame), `"edge"` (requires `endpoints: {"from", "to", "directed"}`).
* **appearance**: `variant` (`"card"` | `"sticky"` | `"pill"`), tone (`"neutral"` | `"accent"` | `"warning"` | `"critical"`), `emphasis` (`"low"` | `"medium"` | `"high"`).
* **content.mime**: `"text/markdown"` (default), `"text/plain"`, `"application/json"`, `"text/html"` (isolated interactive widget).