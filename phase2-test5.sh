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
  "source": { "actor_id": "agent:phase2-atomicity" },
  "mutations": [
    { "op": "upsert", "node": { "id": "p2a-existing", "geometry": { "x": 100, "y": 120 }, "semantics": { "label": "State patch target" }, "content": { "mime": "text/markdown", "body": "Body retained across a state-only patch.", "state": { "step": "initial" } } } }
  ]
}
JSON

before_revision="$(inspect | python3 -c 'import json, sys; print(json.load(sys.stdin)["revision"])')"

response="$(curl -sS -w $'\n%{http_code}' -X POST "${BASE_URL}/mutate" -H "Content-Type: application/json" --data-binary @- <<'JSON'
{
  "target": { "canvas_id": "mutations-demo" },
  "source": { "actor_id": "agent:phase2-atomicity" },
  "mutations": [
    { "op": "upsert", "node": { "id": "p2a-should-not-exist", "semantics": { "label": "Must roll back" } } },
    { "op": "patch", "node": { "id": "p2a-missing", "semantics": { "label": "Missing target" } } }
  ]
}
JSON
)"
status="${response##*$'\n'}"
error_body="${response%$'\n'*}"
if [[ "$status" != "400" ]]; then
    printf 'Expected HTTP 400 for invalid batch, received %s\n%s\n' "$status" "$error_body" >&2
    exit 1
fi
python3 -c 'import json, sys; error = json.load(sys.stdin); assert error["ok"] is False and "Cannot patch non-existent node" in error["error"]' <<<"$error_body"

inspect | python3 -c '
import json, sys
snapshot = json.load(sys.stdin)
ids = {mutation["node"]["id"] for mutation in snapshot["mutations"]}
assert snapshot["revision"] == int(sys.argv[1])
assert "p2a-existing" in ids and "p2a-should-not-exist" not in ids
print("Atomic rollback verified: failed batch returned HTTP 400 without changing revision or creating its first node.")
' "$before_revision"

mutate <<'JSON'
{
  "target": { "canvas_id": "mutations-demo" },
  "source": { "actor_id": "agent:phase2-atomicity" },
  "mutations": [
    { "op": "patch", "node": { "id": "p2a-existing", "content": { "state": { "step": "state-only", "healthy": true } } } }
  ]
}
JSON

inspect | python3 -c '
import json, sys
snapshot = json.load(sys.stdin)
nodes = {mutation["node"]["id"]: mutation["node"] for mutation in snapshot["mutations"]}
node = nodes["p2a-existing"]
assert node["content"]["body"] == "Body retained across a state-only patch."
assert node["content"]["state"] == {"step": "state-only", "healthy": True}
assert snapshot["revision"] == int(sys.argv[1]) + 1
print("Deep patch verified: content.state changed while body was preserved.")
' "$before_revision"