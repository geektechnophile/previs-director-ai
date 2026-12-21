from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from previs.agents.events import get_agent_telemetry_collector
from previs.api.agent_routes import batch_router as agent_batch_router
from previs.api.agent_routes import router as agent_router

app = FastAPI(title="Previs Dynamic Agent API", version="0.2.0")
app.include_router(agent_router)
app.include_router(agent_batch_router)


@app.on_event("startup")
async def _startup() -> None:
    collector = get_agent_telemetry_collector()
    await collector.ensure_attached()


@app.get("/healthz")
async def healthz() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/studio", response_class=HTMLResponse)
async def studio_ui() -> HTMLResponse:
    return HTMLResponse("""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <title>Previs Dynamic Agent Studio</title>
  <style>
    body { font-family: system-ui, sans-serif; background: #0f172a; color: #e2e8f0; max-width: 1180px; margin: 2rem auto; padding: 0 1rem; }
    h1 { color: #38bdf8; margin-bottom: 0.25rem; }
    h3 { color: #7dd3fc; margin-bottom: 0.4rem; }
    label { display: block; margin-top: 0.8rem; font-weight: 600; }
    input, textarea { width: 100%; margin-top: 0.3rem; padding: 0.55rem; border-radius: 6px; border: 1px solid #334155; background: #1e293b; color: #f8fafc; box-sizing: border-box; }
    .btn-row { display: flex; gap: 0.6rem; flex-wrap: wrap; margin-top: 1rem; }
    button { padding: 0.65rem 1.1rem; border: none; border-radius: 6px; background: #0284c7; color: white; font-weight: 600; cursor: pointer; }
    button.secondary { background: #334155; }
    button.danger { background: #b91c1c; }
    .frames { display: grid; grid-template-columns: repeat(auto-fill, minmax(280px, 1fr)); gap: 1rem; margin-top: 1rem; }
    .frame-card { background: #1e293b; border: 1px solid #334155; border-radius: 8px; padding: 0.75rem; }
    .frame-card img { width: 100%; border-radius: 6px; display: block; border: 1px solid #475569; }
    .grid { display: grid; grid-template-columns: 1fr 1fr; gap: 1rem; margin-top: 1rem; }
    pre { background: #020617; border: 1px solid #1e293b; padding: 0.9rem; border-radius: 8px; overflow-x: auto; max-height: 340px; font-size: 0.83rem; }
  </style>
</head>
<body>
  <h1>Previs Dynamic Agent Studio</h1>
  <label>Run ID <input id="runId" value="run_studio_002" /></label>
  <label>Project ID <input id="projectId" value="proj_studio" /></label>
  <label>Screenplay Text <textarea id="script" rows="4">INT. BUNKER - NIGHT
Wide shot of command table.
Close-up of radar console.</textarea></label>
  <div class="btn-row">
    <button onclick="runAgent()">Run Autonomous Agent Loop</button>
    <button class="secondary" onclick="refreshAll()">Refresh Metrics, Events & Frames</button>
    <button class="danger" onclick="resetRun()">Reset Run</button>
  </div>

  <h3>Generated Storyboard Frames</h3>
  <div id="framesBox" class="frames">No frames rendered yet. Click "Run Autonomous Agent Loop".</div>

  <div class="grid">
    <div>
      <h3>1. Agent Metrics (/metrics)</h3>
      <pre id="outMetrics">Waiting for metrics...</pre>
    </div>
    <div>
      <h3>2. Background Event Bus Stream (/events)</h3>
      <pre id="outEvents">Waiting for events...</pre>
    </div>
    <div>
      <h3>3. Step Replay Trace (/replay)</h3>
      <pre id="outReplay">Waiting for replay...</pre>
    </div>
    <div>
      <h3>4. Agent Loop State (/state)</h3>
      <pre id="outState">Waiting for state...</pre>
    </div>
  </div>
  <script>
    async function fetchJson(url, opts) {
      const res = await fetch(url, opts);
      return await res.json();
    }
    function renderFrames(state) {
      const box = document.getElementById("framesBox");
      const frames = [];
      for (const rec of (state.history || [])) {
        if (rec.tool_output && rec.tool_output.image_url) {
          frames.push(rec.tool_output);
        }
      }
      if (!frames.length) {
        box.textContent = "No frames rendered yet.";
        return;
      }
      box.innerHTML = frames.map(f => `
        <div class="frame-card">
          <img src="${f.image_url}?t=${Date.now()}" alt="${f.frame_id}" />
          <p><strong>${f.scene_id} / ${f.shot_id} / ${f.frame_id}</strong> (rev ${f.revision})</p>
        </div>
      `).join("");
    }
    async function refreshAll() {
      const runId = encodeURIComponent(document.getElementById("runId").value.trim() || "run_studio_002");
      const [state, metrics, events, replay] = await Promise.all([
        fetchJson(`/runs/${runId}/agent/state`),
        fetchJson(`/runs/${runId}/agent/metrics`),
        fetchJson(`/runs/${runId}/agent/events`),
        fetchJson(`/runs/${runId}/agent/replay`)
      ]);
      document.getElementById("outState").textContent = JSON.stringify(state, null, 2);
      document.getElementById("outMetrics").textContent = JSON.stringify(metrics, null, 2);
      document.getElementById("outEvents").textContent = JSON.stringify(events, null, 2);
      document.getElementById("outReplay").textContent = JSON.stringify(replay, null, 2);
      renderFrames(state);
    }
    async function resetRun() {
      const runId = encodeURIComponent(document.getElementById("runId").value.trim() || "run_studio_002");
      await fetchJson(`/runs/${runId}/agent/reset`, { method: "DELETE" });
      document.getElementById("framesBox").textContent = "Run reset.";
      document.getElementById("outState").textContent = "{}";
    }
    async function runAgent() {
      const runId = document.getElementById("runId").value.trim() || "run_studio_002";
      const projectId = document.getElementById("projectId").value.trim() || "proj_studio";
      const screenplayText = document.getElementById("script").value;
      document.getElementById("outState").textContent = "Running autonomous loop...";
      await fetchJson(`/runs/${encodeURIComponent(runId)}/agent/run`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          project_id: projectId,
          screenplay_text: screenplayText,
          default_frame_count: 2,
          max_steps: 8,
          max_budget_usd: 1.0
        })
      });
      await refreshAll();
    }
  </script>
</body>
</html>""")

from previs.api.studio_stages import router as studio_stages_router
app.include_router(studio_stages_router)

from previs.api.studio_live_logs import router as studio_live_logs_router

app.router.routes = [r for r in app.router.routes if getattr(r, 'path', None) != '/studio']
app.include_router(studio_live_logs_router)

from previs.api.asset_routes import router as asset_routes_router
app.include_router(asset_routes_router)
