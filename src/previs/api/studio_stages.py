from fastapi import APIRouter
from fastapi.responses import HTMLResponse, Response

from previs.api.studio_static import studio_index_response

router = APIRouter()

STAGES_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>previs-mvp — Agent Stage Outputs</title>
<style>
  :root {
    --bg: #0b1120; --panel: #111827; --card: #1e293b; --border: #334155;
    --text: #f1f5f9; --muted: #94a3b8; --accent: #38bdf8; --ok: #22c55e; --warn: #f59e0b; --err: #ef4444;
  }
  * { box-sizing: border-box; font-family: system-ui, -apple-system, sans-serif; }
  body { margin: 0; background: var(--bg); color: var(--text); padding: 20px; }
  h1 { margin: 0 0 4px; font-size: 20px; color: var(--accent); }
  .subtitle { color: var(--muted); font-size: 13px; margin-bottom: 16px; }
  .bar { display: flex; gap: 10px; align-items: center; margin-bottom: 16px; flex-wrap: wrap; }
  input { background: var(--panel); border: 1px solid var(--border); color: var(--text); padding: 8px 12px; border-radius: 6px; font-size: 14px; min-width: 220px; }
  button { background: var(--accent); color: #0b1120; border: none; padding: 8px 14px; border-radius: 6px; font-weight: 600; cursor: pointer; font-size: 13px; }
  button.secondary { background: var(--card); color: var(--text); border: 1px solid var(--border); }
  .tabs { display: flex; gap: 6px; border-bottom: 1px solid var(--border); margin-bottom: 12px; flex-wrap: wrap; }
  .tab { padding: 9px 14px; cursor: pointer; border-radius: 8px 8px 0 0; background: transparent; color: var(--muted); border: 1px solid transparent; font-size: 13px; font-weight: 600; }
  .tab.active { background: var(--panel); color: var(--accent); border-color: var(--border); border-bottom-color: var(--panel); }
  .subtabs { display: flex; gap: 8px; margin-bottom: 14px; flex-wrap: wrap; }
  .subtab { padding: 6px 12px; cursor: pointer; border-radius: 999px; background: var(--card); color: var(--muted); border: 1px solid var(--border); font-size: 12px; }
  .subtab.active { background: rgba(56, 189, 248, 0.16); color: var(--accent); border-color: var(--accent); }
  .panel { background: var(--panel); border: 1px solid var(--border); border-radius: 10px; padding: 16px; min-height: 360px; }
  .grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(290px, 1fr)); gap: 14px; }
  .card { background: var(--card); border: 1px solid var(--border); border-radius: 8px; padding: 12px; }
  .card img { width: 100%; border-radius: 6px; border: 1px solid var(--border); margin-bottom: 8px; background: #020617; }
  .badge { display: inline-block; padding: 2px 8px; border-radius: 999px; font-size: 11px; font-weight: 600; }
  .ok { background: rgba(34,197,94,0.18); color: var(--ok); }
  .warn { background: rgba(245,158,11,0.18); color: var(--warn); }
  .err { background: rgba(239,68,68,0.18); color: var(--err); }
  table { width: 100%; border-collapse: collapse; font-size: 13px; }
  th, td { text-align: left; padding: 8px 10px; border-bottom: 1px solid var(--border); vertical-align: top; }
  th { color: var(--muted); font-weight: 600; background: rgba(30,41,59,0.5); }
  pre { background: #020617; border: 1px solid var(--border); border-radius: 8px; padding: 12px; overflow-x: auto; font-size: 12px; line-height: 1.5; max-height: 520px; }
  .kpis { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 10px; margin-bottom: 14px; }
  .kpi { background: var(--card); border: 1px solid var(--border); border-radius: 8px; padding: 12px; }
  .kpi .label { font-size: 11px; color: var(--muted); text-transform: uppercase; letter-spacing: .04em; }
  .kpi .val { font-size: 20px; font-weight: 700; margin-top: 4px; }
  .empty { color: var(--muted); padding: 24px; text-align: center; }
</style>
</head>
<body>
  <h1>previs-mvp — Autonomous Agent Stage Outputs</h1>
  <div class="subtitle">Inspect what every agent & specialist worker produced across stages, separated into tabs and sub-tabs.</div>

  <div class="bar">
    <input id="runId" value="run_live_001" placeholder="Enter run_id (e.g. run_live_001)" />
    <button onclick="loadRun()">Load Run Stages</button>
    <button class="secondary" onclick="window.location.href='/studio'">Back to /studio</button>
    <span id="status" style="color:var(--muted);font-size:13px;"></span>
  </div>

  <div id="mainTabs" class="tabs"></div>
  <div id="subTabs" class="subtabs"></div>
  <div id="content" class="panel"><div class="empty">Enter a Run ID and click <b>Load Run Stages</b>.</div></div>

<script>
const STAGE_DEFS = [
  { id: "orchestrator", label: "1. Orchestrator", subs: [
      { id: "summary", label: "Run Summary" },
      { id: "governance", label: "Budget & Kill-Switches" },
      { id: "raw", label: "Raw State JSON" }
  ]},
  { id: "planner", label: "2. Planner / Router", subs: [
      { id: "decisions", label: "Decisions Timeline" },
      { id: "tools", label: "Tool Calls" }
  ]},
  { id: "parser", label: "3. Parser & Prompts", subs: [
      { id: "scenes", label: "Scenes (SC_001..SC_N)" },
      { id: "prompts", label: "Compiled Prompts" }
  ]},
  { id: "render", label: "4. Render & Critic", subs: [
      { id: "gallery", label: "Rendered Frames" },
      { id: "critic", label: "Critic Scores" },
      { id: "meta", label: "Render Meta" }
  ]},
  { id: "continuity", label: "5. Continuity Auditor", subs: [
      { id: "locks", label: "Scene Lock Status" },
      { id: "audit", label: "Audit Report" }
  ]},
  { id: "animatic", label: "6. Animatic & Traces", subs: [
      { id: "manifest", label: "Manifest Summary" },
      { id: "traces", label: "Step Latency & Cost" }
  ]}
];

let activeMain = "orchestrator";
let activeSub = "summary";
let runData = null;

function esc(s) {
  return String(s ?? "").replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;");
}

function renderTabs() {
  const m = document.getElementById("mainTabs");
  m.innerHTML = STAGE_DEFS.map(t =>
    `<div class="tab ${t.id===activeMain?'active':''}" onclick="selectMain('${t.id}')">${t.label}</div>`
  ).join("");

  const cur = STAGE_DEFS.find(t => t.id === activeMain);
  const s = document.getElementById("subTabs");
  s.innerHTML = cur.subs.map(st =>
    `<div class="subtab ${st.id===activeSub?'active':''}" onclick="selectSub('${st.id}')">${st.label}</div>`
  ).join("");
}

function selectMain(id) {
  activeMain = id;
  activeSub = STAGE_DEFS.find(t => t.id === id).subs[0].id;
  renderTabs();
  renderContent();
}

function selectSub(id) {
  activeSub = id;
  renderTabs();
  renderContent();
}

async function loadRun() {
  const runId = document.getElementById("runId").value.trim();
  if (!runId) return;
  const statusEl = document.getElementById("status");
  statusEl.textContent = "Loading...";
  try {
    const res = await fetch(`/runs/${encodeURIComponent(runId)}/agent/state`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    runData = await res.json();
    statusEl.textContent = `Loaded ${runId} — status: ${runData.status || runData.state?.status || 'ok'}`;
    renderContent();
  } catch (e) {
    statusEl.textContent = `Error: ${e.message}`;
    document.getElementById("content").innerHTML = `<div class="empty">Could not load run <b>${esc(runId)}</b> (${esc(e.message)}).</div>`;
  }
}

function getState() {
  if (!runData) return null;
  return runData.state || runData;
}

function renderContent() {
  const box = document.getElementById("content");
  const st = getState();
  if (!st) {
    box.innerHTML = `<div class="empty">No run loaded yet. Click <b>Load Run Stages</b>.</div>`;
    return;
  }
  const history = st.history || [];
  const plannedShots = (() => {
    for (let i = history.length - 1; i >= 0; i--) {
      const ps = history[i]?.observation_summary?.planned_shots;
      if (ps && ps.length) return ps;
    }
    return [];
  })();
  const frameSteps = history.filter(h => h.decision?.action?.tool_name === "generate_or_regen_frame" && h.tool_output?.frame_id);
  const lockSteps = history.filter(h => h.decision?.action?.tool_name === "lock_scene_continuity");
  const animStep = history.find(h => h.decision?.action?.tool_name === "build_animatic_manifest");

  if (activeMain === "orchestrator") {
    if (activeSub === "summary") {
      box.innerHTML = `
        <div class="kpis">
          <div class="kpi"><div class="label">Status</div><div class="val">${esc(st.status)}</div></div>
          <div class="kpi"><div class="label">Steps</div><div class="val">${st.step_count} / ${st.max_steps}</div></div>
          <div class="kpi"><div class="label">Scenes</div><div class="val">${st.scenes_count}</div></div>
          <div class="kpi"><div class="label">Frames</div><div class="val">${st.frames_count}</div></div>
          <div class="kpi"><div class="label">Spent USD</div><div class="val">$${Number(st.spent_budget_usd||0).toFixed(4)}</div></div>
          <div class="kpi"><div class="label">Animatic Ready</div><div class="val">${st.animatic_ready ? "YES" : "NO"}</div></div>
        </div>
        <div class="card"><b>Goal:</b> ${esc(st.goal)}</div>`;
      return;
    }
    if (activeSub === "governance") {
      box.innerHTML = `<table>
        <tr><th>Guardrail</th><th>Configured</th><th>Current</th><th>State</th></tr>
        <tr><td>max_steps</td><td>${st.max_steps}</td><td>${st.step_count}</td><td><span class="badge ok">OK</span></td></tr>
        <tr><td>max_budget_usd</td><td>$${st.max_budget_usd}</td><td>$${Number(st.spent_budget_usd||0).toFixed(4)}</td><td><span class="badge ok">OK</span></td></tr>
        <tr><td>no_progress_streak</td><td>&lt; 3</td><td>${st.no_progress_streak}</td><td><span class="badge ${st.no_progress_streak>0?'warn':'ok'}">${st.no_progress_streak>0?'WATCH':'CLEAR'}</span></td></tr>
        <tr><td>last_state_fingerprint</td><td colspan="2"><code>${esc(st.last_state_fingerprint)}</code></td><td><span class="badge ok">TRACKED</span></td></tr>
        <tr><td>last_error</td><td colspan="3">${esc(st.last_error || "None")}</td></tr>
      </table>`;
      return;
    }
    box.innerHTML = `<pre>${esc(JSON.stringify(st, null, 2))}</pre>`;
    return;
  }

  if (activeMain === "planner") {
    if (activeSub === "decisions") {
      box.innerHTML = `<table>
        <tr><th>Step</th><th>Status</th><th>Chosen Tool</th><th>Confidence</th><th>Reason</th></tr>
        ${history.map(h => `<tr>
          <td>${h.step_number}</td>
          <td><span class="badge ${h.decision?.status==='finish'?'ok':'warn'}">${esc(h.decision?.status)}</span></td>
          <td><code>${esc(h.decision?.action?.tool_name || "—")}</code></td>
          <td>${h.decision?.confidence ?? "—"}</td>
          <td>${esc(h.decision?.reason || "")}</td>
        </tr>`).join("")}
      </table>`;
      return;
    }
    box.innerHTML = `<table>
      <tr><th>Step</th><th>Tool</th><th>Arguments</th><th>Rationale</th></tr>
      ${history.filter(h => h.decision?.action).map(h => `<tr>
        <td>${h.step_number}</td>
        <td><code>${esc(h.decision.action.tool_name)}</code></td>
        <td><pre style="margin:0;max-height:140px;">${esc(JSON.stringify(h.decision.action.arguments, null, 2))}</pre></td>
        <td>${esc(h.decision.action.rationale || "")}</td>
      </tr>`).join("")}
    </table>`;
    return;
  }

  if (activeMain === "parser") {
    if (activeSub === "scenes") {
      const grouped = {};
      plannedShots.forEach(ps => {
        grouped[ps.scene_id] = grouped[ps.scene_id] || { heading: ps.heading, shots: [] };
        grouped[ps.scene_id].shots.push(ps);
      });
      box.innerHTML = Object.entries(grouped).map(([sid, info]) => `
        <div class="card" style="margin-bottom:10px;">
          <div style="margin-bottom:6px;"><b>${esc(sid)}</b> — ${esc(info.heading)} <span class="badge ok">${info.shots.length} shots</span></div>
          ${info.shots.map(sh => `<div style="font-size:13px;color:var(--muted);padding:3px 0;"><code>${esc(sh.shot_id)} / ${esc(sh.frame_id)}</code> — ${esc(sh.action_text)}</div>`).join("")}
        </div>`).join("") || `<div class="empty">No parsed scenes found.</div>`;
      return;
    }
    box.innerHTML = `<table>
      <tr><th>Scene / Shot</th><th>Frame</th><th>Compiled Prompt</th></tr>
      ${plannedShots.map(sh => `<tr>
        <td><code>${esc(sh.scene_id)} / ${esc(sh.shot_id)}</code></td>
        <td><code>${esc(sh.frame_id)}</code></td>
        <td>${esc(sh.compiled_prompt)}</td>
      </tr>`).join("")}
    </table>`;
    return;
  }

  if (activeMain === "render") {
    if (activeSub === "gallery") {
      box.innerHTML = `<div class="grid">${frameSteps.map(h => {
        const o = h.tool_output;
        return `<div class="card">
          <img src="${esc(o.image_url)}" alt="${esc(o.frame_id)}" loading="lazy" />
          <div><b>${esc(o.scene_id)} / ${esc(o.frame_id)}</b> <span class="badge ${o.critic?.passed?'ok':'err'}">${o.critic?.passed?'PASSED':'FLAGGED'}</span></div>
          <div style="font-size:12px;color:var(--muted);margin-top:4px;">${esc(o.render_meta?.adapter)} · ${esc(o.render_meta?.model_id)}</div>
          <div style="font-size:12px;color:var(--muted);margin-top:4px;">${esc((o.prompt||'').slice(0,120))}</div>
        </div>`;
      }).join("")}</div>`;
      return;
    }
    if (activeSub === "critic") {
      box.innerHTML = `<table>
        <tr><th>Frame</th><th>Score</th><th>Pass</th><th>Bytes</th><th>Method</th><th>Defect</th></tr>
        ${frameSteps.map(h => {
          const c = h.tool_output.critic || {};
          return `<tr>
            <td><code>${esc(h.tool_output.frame_id)}</code></td>
            <td><b>${c.score ?? "—"}</b></td>
            <td><span class="badge ${c.passed?'ok':'err'}">${c.passed?'PASS':'FAIL'}</span></td>
            <td>${c.byte_size ?? 0}</td>
            <td><code>${esc(c.method)}</code></td>
            <td>${esc(c.defect_reason || "—")}</td>
          </tr>`;
        }).join("")}
      </table>`;
      return;
    }
    box.innerHTML = `<table>
      <tr><th>Frame</th><th>Adapter</th><th>Model</th><th>Live Backend</th><th>Latency (ms)</th></tr>
      ${frameSteps.map(h => {
        const m = h.tool_output.render_meta || {};
        return `<tr>
          <td><code>${esc(h.tool_output.frame_id)}</code></td>
          <td><code>${esc(m.adapter)}</code></td>
          <td><code>${esc(m.model_id)}</code></td>
          <td><span class="badge ${m.live_backend?'ok':'warn'}">${m.live_backend?'LIVE GPU':'FALLBACK'}</span></td>
          <td>${h.tool_output.latency_ms ?? "—"}</td>
        </tr>`;
      }).join("")}
    </table>`;
    return;
  }

  if (activeMain === "continuity") {
    if (activeSub === "locks") {
      box.innerHTML = `<table>
        <tr><th>Step</th><th>Scene ID</th><th>Locked</th><th>Latency (ms)</th></tr>
        ${lockSteps.map(h => `<tr>
          <td>${h.step_number}</td>
          <td><code>${esc(h.tool_output.scene_id)}</code></td>
          <td><span class="badge ok">${h.tool_output.locked?'LOCKED':'OPEN'}</span></td>
          <td>${h.tool_output.latency_ms ?? "—"}</td>
        </tr>`).join("")}
      </table>`;
      return;
    }
    const lastAudit = history[history.length - 1]?.observation_summary?.continuity_audit || {};
    box.innerHTML = `<pre>${esc(JSON.stringify(lastAudit, null, 2))}</pre>`;
    return;
  }

  if (activeMain === "animatic") {
    if (activeSub === "manifest") {
      box.innerHTML = animStep
        ? `<pre>${esc(JSON.stringify(animStep.tool_output, null, 2))}</pre>`
        : `<div class="empty">Animatic manifest not built yet.</div>`;
      return;
    }
    box.innerHTML = `<table>
      <tr><th>Step</th><th>Tool</th><th>Latency (ms)</th><th>Cost (USD)</th><th>Timestamp</th></tr>
      ${history.map(h => `<tr>
        <td>${h.step_number}</td>
        <td><code>${esc(h.decision?.action?.tool_name || "finish")}</code></td>
        <td>${h.tool_output?.latency_ms ?? 0}</td>
        <td>$${Number(h.cost_delta_usd||0).toFixed(4)}</td>
        <td style="font-size:12px;color:var(--muted);">${esc(h.timestamp_utc)}</td>
      </tr>`).join("")}
    </table>`;
  }
}

renderTabs();
</script>
</body>
</html>
"""


@router.get("/studio/stages", response_class=HTMLResponse)
async def studio_stages_page() -> Response:
    # The React Studio is a single-page app; the stages inspector is a
    # section of it. Serve the SPA entry when built, legacy page otherwise.
    return studio_index_response() or HTMLResponse(STAGES_HTML)
