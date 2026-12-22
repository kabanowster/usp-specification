#!/bin/bash

python3 scripts/usp.py mutate << 'EOF'
{
  "usp": "0.2",
  "target": { "layer_id": "widget-lab" },
  "source": { "actor_id": "agent:planner" },
  "profiles": ["usp.profile.canvas-2d"],
  "mutations": [
    {
      "op": "upsert",
      "element": {
        "id": "el-capacity-widget",
        "type": "canvas.card",
        "spatial": { "x": 120, "y": 100, "w": 360, "h": 260 },
        "semantics": { "label": "Cluster Capacity Planner", "role": "widget" },
        "style": { "tone": "accent" },
        "data": {
          "mime": "text/html",
          "state": { "rps": 1200, "replicas": 4 },
          "body": "<style>body{margin:0;padding:14px;font-family:system-ui;background:#14171f;color:#e6e9f0;font-size:13px}label{display:flex;justify-content:space-between;margin:10px 0 4px}input{width:100%;accent-color:#5b8cff}.stat{margin-top:14px;padding:10px;border-radius:8px;background:#1c212e;font-family:monospace}</style><label><span>Target RPS</span><b id='v-rps'></b></label><input id='s-rps' type='range' min='100' max='5000' step='100'><label><span>Replicas</span><b id='v-rep'></b></label><input id='s-rep' type='range' min='1' max='16' step='1'><div class='stat' id='out'></div><script>const sRps=document.getElementById('s-rps'),sRep=document.getElementById('s-rep');function render(st){sRps.value=st.rps;sRep.value=st.replicas;document.getElementById('v-rps').textContent=st.rps;document.getElementById('v-rep').textContent=st.replicas;const perPod=Math.round(st.rps/st.replicas);document.getElementById('out').textContent='Load/pod: '+perPod+' rps '+(perPod>400?'⚠️ HIGH':'✅ OK');}window.usp.onState(render);sRps.oninput=()=>window.usp.setState({rps:+sRps.value});sRep.oninput=()=>window.usp.setState({replicas:+sRep.value});</script>"
        }
      }
    }
  ]
}
EOF