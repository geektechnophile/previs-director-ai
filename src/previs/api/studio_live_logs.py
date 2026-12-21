from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import HTMLResponse, Response

from previs.api.studio_static import studio_index_response

router = APIRouter(tags=["Studio UI"])

STUDIO_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <title>Previs Studio — Phase 1 Asset Bible &amp; Phase 2 Autonomous Agent</title>
  <style>
    * { box-sizing: border-box; }
    body {
      margin: 0;
      font-family: system-ui, -apple-system, Segoe UI, Roboto, sans-serif;
      background: #0b1120;
      color: #e2e8f0;
    }
    header {
      display: flex;
      justify-content: space-between;
      align-items: center;
      padding: 14px 24px;
      background: #0f172a;
      border-bottom: 1px solid #1e293b;
    }
    header h1 { margin: 0; font-size: 18px; color: #38bdf8; }
    .badge {
      font-size: 12px;
      padding: 4px 10px;
      border-radius: 999px;
      background: #1e293b;
      color: #94a3b8;
    }
    .badge.live { background: #064e3b; color: #6ee7b7; }
    .badge.warn { background: #78350f; color: #fde68a; }
    .badge.err { background: #7f1d1d; color: #fca5a5; }
    .container { padding: 18px 24px; max-width: 1400px; margin: 0 auto; }
    .controls {
      display: grid;
      grid-template-columns: 170px 150px 110px 110px 1fr auto;
      gap: 10px;
      margin-bottom: 12px;
    }
    input, textarea, select, button {
      font-family: inherit;
      font-size: 13px;
      border-radius: 8px;
      border: 1px solid #334155;
      background: #0f172a;
      color: #e2e8f0;
      padding: 8px 10px;
    }
    textarea { width: 100%; height: 110px; resize: vertical; font-family: ui-monospace, monospace; font-size: 12px; }
    .btn-row { display: flex; gap: 10px; align-items: center; margin: 10px 0 18px; flex-wrap: wrap; }
    button { cursor: pointer; font-weight: 600; border: none; padding: 9px 14px; }
    .btn-phase1 { background: #7c3aed; color: #fff; }
    .btn-phase1:hover { background: #6d28d9; }
    .btn-approve { background: #059669; color: #fff; }
    .btn-approve:hover { background: #047857; }
    .btn-primary { background: #0284c7; color: #fff; }
    .btn-primary:hover { background: #0369a1; }
    .btn-secondary { background: #1e293b; color: #e2e8f0; border: 1px solid #334155; }
    .btn-danger { background: #991b1b; color: #fff; }
    .phase-box {
      background: #0f172a;
      border: 1px solid #334155;
      border-radius: 12px;
      padding: 16px;
      margin-bottom: 20px;
    }
    .phase-header {
      display: flex;
      justify-content: space-between;
      align-items: center;
      margin-bottom: 12px;
      flex-wrap: wrap;
      gap: 10px;
    }
    .phase-header h2 { margin: 0; font-size: 15px; color: #c4b5fd; }
    .assets-grid {
      display: grid;
      grid-template-columns: repeat(auto-fill, minmax(260px, 1fr));
      gap: 12px;
    }
    .asset-card {
      background: #020617;
      border: 1px solid #1e293b;
      border-radius: 10px;
      overflow: hidden;
      display: flex;
      flex-direction: column;
    }
    .asset-card.approved { border-color: #10b981; }
    .asset-card img { width: 100%; display: block; background: #0b1120; min-height: 120px; object-fit: cover; }
    .asset-meta { padding: 10px; font-size: 12px; color: #cbd5e1; flex: 1; }
    .asset-actions { display: flex; gap: 6px; padding: 0 10px 10px; flex-wrap: wrap; }
    .asset-actions input { flex: 1; min-width: 120px; padding: 5px 8px; font-size: 11px; }
    .asset-actions button { padding: 5px 10px; font-size: 11px; }
    .metrics {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(140px, 1fr));
      gap: 10px;
      margin-bottom: 14px;
    }
    .card {
      background: #0f172a;
      border: 1px solid #1e293b;
      border-radius: 10px;
      padding: 12px 14px;
    }
    .card .label { font-size: 11px; color: #94a3b8; text-transform: uppercase; letter-spacing: 0.04em; }
    .card .val { font-size: 19px; font-weight: 700; margin-top: 4px; color: #f8fafc; }
    .progress-wrap {
      background: #1e293b;
      height: 10px;
      border-radius: 999px;
      overflow: hidden;
      margin-bottom: 16px;
    }
    .progress-bar {
      height: 100%;
      width: 0%;
      background: linear-gradient(90deg, #0284c7, #38bdf8, #34d399);
      transition: width 0.3s ease;
    }
    .tabs {
      display: flex;
      gap: 6px;
      flex-wrap: wrap;
      border-bottom: 1px solid #1e293b;
      padding-bottom: 8px;
      margin-bottom: 14px;
    }
    .tab {
      background: #0f172a;
      color: #94a3b8;
      border: 1px solid #1e293b;
      padding: 8px 14px;
      border-radius: 8px;
      cursor: pointer;
      font-size: 13px;
      font-weight: 600;
    }
    .tab.active {
      background: #0284c7;
      color: #fff;
      border-color: #38bdf8;
    }
    .tab .count {
      margin-left: 6px;
      font-size: 11px;
      padding: 1px 6px;
      border-radius: 999px;
      background: rgba(255,255,255,0.16);
    }
    .log-panel {
      background: #020617;
      border: 1px solid #1e293b;
      border-radius: 10px;
      padding: 14px;
      max-height: 420px;
      overflow-y: auto;
      font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
      font-size: 12px;
    }
    .log-entry {
      border-left: 3px solid #38bdf8;
      background: #0f172a;
      border-radius: 6px;
      padding: 10px 12px;
      margin-bottom: 10px;
    }
    .log-entry.ok { border-left-color: #34d399; }
    .log-entry.warn { border-left-color: #fbbf24; }
    .log-head {
      display: flex;
      justify-content: space-between;
      gap: 10px;
      margin-bottom: 6px;
      color: #7dd3fc;
      font-weight: 600;
    }
    pre {
      margin: 0;
      padding: 8px;
      background: #020617;
      border-radius: 6px;
      overflow-x: auto;
      color: #cbd5e1;
      white-space: pre-wrap;
      word-break: break-word;
    }
    .frames-grid {
      display: grid;
      grid-template-columns: repeat(auto-fill, minmax(260px, 1fr));
      gap: 12px;
      margin-top: 10px;
    }
    .frame-card {
      background: #0f172a;
      border: 1px solid #1e293b;
      border-radius: 10px;
      overflow: hidden;
    }
    .frame-card img { width: 100%; display: block; background: #020617; min-height: 120px; }
    .frame-meta { padding: 8px 10px; font-size: 12px; color: #cbd5e1; }
    .section-title { font-size: 15px; color: #38bdf8; margin: 20px 0 8px; }
  </style>
</head>
<body>
    <div id="sysHud" style="position:fixed;top:12px;left:12px;z-index:9999;cursor:grab;user-select:none;touch-action:none;background:rgba(15,23,42,0.92);border:1px solid #1e293b;border-radius:10px;padding:10px 12px;width:240px;box-shadow:0 8px 24px rgba(0,0,0,0.45);font-family:ui-monospace,SFMono-Regular,Menlo,monospace;backdrop-filter:blur(6px);">
      <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:4px;">
        <span style="font-size:11px;color:#94a3b8;">CPU</span>
        <span id="hudCpuVal" style="font-size:15px;font-weight:700;color:#38bdf8;">--.-%</span>
        <span id="hudRamVal" style="font-size:10px;color:#64748b;">RAM --</span>
      </div>
      <canvas id="hudCpuCanvas" width="214" height="32" style="width:100%;height:32px;background:#020617;border-radius:4px;border:1px solid #1e293b;margin-bottom:8px;display:block;"></canvas>
      <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:4px;">
        <span style="font-size:11px;color:#94a3b8;">GPU</span>
        <span id="hudGpuVal" style="font-size:15px;font-weight:700;color:#34d399;">--.-%</span>
        <span id="hudVramVal" style="font-size:10px;color:#64748b;">VRAM --</span>
      </div>
      <canvas id="hudGpuCanvas" width="214" height="32" style="width:100%;height:32px;background:#020617;border-radius:4px;border:1px solid #1e293b;display:block;"></canvas>
    </div>
    
  <header>
    <h1>Previs Studio — Phase 1 Asset Bible (HITL) &amp; Phase 2 Continuity Agent</h1>
    <span id="liveBadge" class="badge">Idle</span>
  </header>

  <div class="container">
    <div class="controls">
      <input id="runId" value="run_phase1_001" placeholder="Run ID" />
      <input id="projectId" value="proj_live" placeholder="Project ID" />
      <input id="maxSteps" type="number" value="45" placeholder="Max Steps" />
      <input id="maxBudget" type="number" step="0.1" value="2.0" placeholder="Budget USD" />
      <select id="imageStyle">
        <option value="sketch_line_drawing" selected>1. Sketch / Line Drawing</option>
        <option value="photoreal_grayscale">2. Photorealistic Grayscale Rendering</option>
        <option value="photoreal_monochrome">3. Photorealistic Monochrome Rendering</option>
        <option value="recon_3d_photoreal">4. 3D Photorealistic Reconstruction</option>
        <option value="clay_3d">5. 3D Clay Rendering</option>
      </select>
      <select id="modelName">
        <option value="flux-1-schnell" selected>Model: FLUX.1 schnell (Fast 4-step)</option>
        <option value="z-image-turbo">Model: Z-Image Turbo (BF16)</option>
      </select>
      <select id="imageBackend" title="Which image generator Phase 1/2 actually call. ComfyUI requires a reachable ComfyUI server (COMFYUI_URL, default http://host.docker.internal:8188); if it is unreachable the run fails loudly instead of drawing placeholder cards.">
        <option value="comfyui" selected>Backend: ComfyUI (live AI generation)</option>
        <option value="placeholder">Backend: Placeholder cards (offline demo, no AI)</option>
      </select>
      <label style="display:flex;align-items:center;gap:6px;font-size:12px;color:#94a3b8;">
        <input id="autoPoll" type="checkbox" checked /> Live Auto-Poll (1.5s)
      </label>
    </div>

    <textarea id="screenplayText" placeholder="Paste bounded multi-scene screenplay (INT./EXT. sluglines)...">EXT. NEON ELEVATED STATION - NIGHT
Lone courier Mara adjusts her black leather satchel beside her cracked smartwatch.
INT. ABANDONED SERVER VAULT - NIGHT
Mara grabs the gold neural drive as a security drone descends.</textarea>

    <div class="btn-row">
      <button class="btn-phase1" onclick="runPhase1()">Phase 1: Extract &amp; Generate Master Sheets</button>
      <button class="btn-approve" onclick="approveAllAssets()">Approve All Master Sheets</button>
      <button class="btn-primary" onclick="startRun()">Phase 2: Run Continuity Storyboard</button>
      <button class="btn-secondary" onclick="refreshAll()">Refresh All</button>
      <button class="btn-danger" onclick="resetRun()">Reset Phase 2 Run</button>
      <button class="btn-secondary" onclick="loadSampleScript()">Load sample screenplay</button>
      <span id="statusMsg" style="font-size:12px;color:#94a3b8;"></span>
    </div>

    <div id="adapterStatus" style="display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin:4px 0 10px;" title="Live reachability of optional adapters, from GET /health">
      <span style="font-size:12px;color:#94a3b8;">Adapters: checking…</span>
    </div>

    <div class="phase-box">
      <div class="phase-header">
        <h2>Phase 1: Master Reference Sheets &amp; HITL Approval Gate</h2>
        <span id="phase1Badge" class="badge">No Asset Bible</span>
      </div>
      <div id="assetsGrid" class="assets-grid">
        <div style="color:#94a3b8;font-size:13px;">Click <b>Phase 1: Extract &amp; Generate Master Sheets</b> to build the Asset Bible for this Run ID.</div>
      </div>
    </div>

    <div class="metrics">
      <div class="card"><div class="label">Phase 2 Status</div><div id="mStatus" class="val">—</div></div>
      <div class="card"><div class="label">Progress</div><div id="mSteps" class="val">0 / 0</div></div>
      <div class="card"><div class="label">Scenes</div><div id="mScenes" class="val">0</div></div>
      <div class="card"><div class="label">Frames</div><div id="mFrames" class="val">0</div></div>
      <div class="card"><div class="label">Budget Spent</div><div id="mBudget" class="val">$0.00</div></div>
      <div class="card"><div class="label">Animatic Ready</div><div id="mAnimatic" class="val">No</div></div>
    </div>

    <div class="progress-wrap"><div id="progressBar" class="progress-bar"></div></div>

    <div class="tabs" id="agentTabs"></div>
    <div style="display:flex;justify-content:flex-end;margin-bottom:8px;">
      <button class="btn-secondary" style="padding:5px 10px;font-size:12px;" onclick="copyAllLogs()">Copy Active Tab Logs</button>
    </div>
    <div id="logPanel" class="log-panel">No Phase 2 logs loaded yet.</div>

    <div class="section-title">Phase 2: Generated Storyboard Frames</div>
    <div id="framesGrid" class="frames-grid"></div>
  </div>

  <script>
    const AGENTS = [
      { id: "all", label: "All Agents" },
      { id: "planner", label: "Planner / Controller" },
      { id: "parser", label: "ScreenplayParser" },
      { id: "renderer", label: "RenderRouter (ComfyUI)" },
      { id: "critic", label: "VisualCritic" },
      { id: "continuity", label: "ContinuityAuditor" },
      { id: "manifest", label: "AnimaticManifest" }
    ];

    let activeTab = "all";
    let latestState = null;

    function classifyStep(step) {
      const tool = step?.decision?.action?.tool_name || "";
      const out = step?.tool_output || {};
      const tags = ["all", "planner"];
      if (tool === "plan_scenes_and_shots" || tool === "parse_screenplay") tags.push("parser");
      if (tool === "generate_or_regen_frame") tags.push("renderer");
      if (out && out.critic) tags.push("critic");
      if (tool === "lock_scene_continuity" || step?.observation_summary?.continuity_audit) tags.push("continuity");
      if (tool === "build_animatic_manifest") tags.push("manifest");
      return tags;
    }

    function renderTabs(history) {
      const counts = {};
      AGENTS.forEach(a => counts[a.id] = 0);
      (history || []).forEach(s => classifyStep(s).forEach(t => counts[t] = (counts[t] || 0) + 1));
      document.getElementById("agentTabs").innerHTML = AGENTS.map(a => `
        <button class="tab ${activeTab === a.id ? "active" : ""}" onclick="selectTab('${a.id}')">
          ${a.label}<span class="count">${counts[a.id] || 0}</span>
        </button>
      `).join("");
    }

    function selectTab(tabId) {
      activeTab = tabId;
      renderTabs(latestState?.history || []);
      renderLogs(latestState?.history || []);
    }

    function renderLogs(history) {
      const panel = document.getElementById("logPanel");
      const filtered = (history || []).filter(s => classifyStep(s).includes(activeTab));
      if (!filtered.length) {
        panel.innerHTML = `<div style="color:#94a3b8;">No log entries yet for <b>${activeTab}</b>.</div>`;
        return;
      }
      panel.innerHTML = filtered.slice().reverse().map(s => {
        const tool = s?.decision?.action?.tool_name || s?.decision?.status || "decision";
        const latency = s?.tool_output?.latency_ms != null ? `${s.tool_output.latency_ms} ms` : "—";
        const cost = s?.cost_delta_usd != null ? `$${Number(s.cost_delta_usd).toFixed(4)}` : "$0";
        const criticOk = s?.tool_output?.critic ? s.tool_output.critic.passed : true;
        return `
          <div class="log-entry ${criticOk ? "ok" : "warn"}">
            <div class="log-head">
              <span>Step #${s.step_number} · [${s.phase.toUpperCase()}] · ${tool}</span>
              <span>${latency} · ${cost} <button class="btn-secondary" style="padding:2px 8px;font-size:11px;" onclick="copySingleLog(${s.step_number})">Copy</button></span>
            </div>
            <div style="margin-bottom:6px;">${s?.decision?.reason || ""}</div>
            <pre>${JSON.stringify(s.tool_output || {}, null, 2)}</pre>
          </div>
        `;
      }).join("");
    }

    function esc(s) {
      return String(s ?? "").replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;").replace(/"/g,"&quot;");
    }

    function renderAssets(bible) {
      const badge = document.getElementById("phase1Badge");
      const grid = document.getElementById("assetsGrid");
      if (!bible || !bible.assets || !bible.assets.length) {
        badge.textContent = "No Asset Bible";
        badge.className = "badge";
        grid.innerHTML = `<div style="color:#94a3b8;font-size:13px;">Click <b>Phase 1: Extract &amp; Generate Master Sheets</b> to build the Asset Bible for this Run ID.</div>`;
        return;
      }
      const st = bible.phase_status || "draft";
      badge.textContent = st === "approved" ? "Approved (Phase 2 Ready)" : "Awaiting HITL Approval";
      badge.className = "badge " + (st === "approved" ? "live" : "warn");
      const totalMs = (bible.assets || []).reduce((acc, a) => {
        const imgs = (a.artefacts || []).filter(x => x.kind === "image");
        const last = imgs.length ? imgs[imgs.length - 1] : null;
        return acc + (typeof last?.generation_metadata?.elapsed_ms === "number" ? last.generation_metadata.elapsed_ms : 0);
      }, 0);
      if (totalMs > 0) {
        const totStr = totalMs >= 60000
          ? `${Math.floor(totalMs / 60000)}m ${((totalMs % 60000) / 1000).toFixed(1)}s`
          : `${(totalMs / 1000).toFixed(1)}s`;
        badge.textContent += ` · Total: ${totStr}`;
      }

      const renderedAssets = (bible.assets || []).filter(a => {
        const imgs = (a.artefacts || []).filter(x => x.kind === "image" && !x.is_placeholder && (x.uri || ""));
        const url = imgs.length ? imgs[imgs.length - 1].uri : (a.image_url || "");
        const stAsset = (a.status || "").toLowerCase();
        return Boolean(url) && !["failed", "pending", "not_rendered"].includes(stAsset);
      });
      if (!renderedAssets.length) {
        grid.innerHTML = `<div style="color:#94a3b8;font-size:13px;">Waiting for ComfyUI to finish rendering master sheets (${bible.assets.length} extracted)…</div>`;
        return;
      }
      grid.innerHTML = renderedAssets.map(a => {
        const id = a.identity?.asset_id || a.asset_id || "";
        const name = a.identity?.canonical_name || a.name || id;
        const cat = a.identity?.category || a.category || "generic";
        const dom = a.identity?.domain || "";
        const imgs = (a.artefacts || []).filter(x => x.kind === "image");
        const latestImg = imgs.length ? imgs[imgs.length - 1] : null;
        const imgUrl = latestImg?.uri || a.image_url || "";
        const isPlaceholder = !!latestImg?.is_placeholder;
        const modelInfo = latestImg ? `${latestImg.adapter_name || ""} (${latestImg.model_id || ""})` : "no render";
        const elapsedMs = latestImg?.generation_metadata?.elapsed_ms;
        const renderTime = (typeof elapsedMs === "number")
          ? (elapsedMs >= 60000
              ? `${Math.floor(elapsedMs / 60000)}m ${((elapsedMs % 60000) / 1000).toFixed(1)}s`
              : `${(elapsedMs / 1000).toFixed(1)}s`)
          : null;
        const gates = (a.validation_reports || [])
          .map(r => `<span style="color:${r.passed ? '#34d399' : '#f87171'};margin-right:6px;">${esc(r.gate)}:${r.passed ? 'OK' : 'FAIL'}</span>`)
          .join("");
        const note = a.reviewer_note || "";
        const evById = {};
        (a.evidence || []).forEach(ev => { evById[ev.source_id] = ev; });
        const propLines = (a.properties || [])
          .filter(pr => (pr.evidence_refs && pr.evidence_refs.length) || pr.resolution_note || pr.provenance !== "estimated")
          .map(pr => {
            const srcs = (pr.evidence_refs || []).map(rid => {
              const ev = evById[rid];
              return ev ? `${ev.uri} [${ev.authority || "unverified"}${ev.source_hash ? ", sha " + String(ev.source_hash).slice(0, 8) : ""}]` : rid;
            }).join("; ");
            const conflict = pr.resolution_note ? ` <span style="color:#fbbf24;">⚠ ${esc(pr.resolution_note)}</span>` : "";
            return `<div>• ${esc(pr.name)} = <b>${esc(String(pr.value ?? "—"))}${pr.unit ? " " + esc(pr.unit) : ""}</b> (${esc(pr.provenance || "estimated")}, conf ${typeof pr.confidence === "number" ? pr.confidence.toFixed(2) : "—"})${srcs ? ` ← ${esc(srcs)}` : ""}${conflict}</div>`;
          }).join("");
        const evidenceHtml = propLines ? `<div style="margin-top:6px;font-size:11px;color:#cbd5e1;border-top:1px solid #334155;padding-top:6px;"><b>Evidence</b>${propLines}</div>` : "";

        return `
        <div class="asset-card ${a.status === "approved" ? "approved" : ""}">
          ${imgUrl ? `<img src="${esc(imgUrl)}?t=${Date.now()}" alt="${esc(name)}" />` : `<div style="padding:24px;text-align:center;color:#64748b;">Not rendered yet</div>`}
          <div class="asset-meta">
            <b>${esc(id)} · ${esc(name)}</b><br/>
            <span style="color:#38bdf8;">${esc(dom)} / ${esc(cat)}</span> · Status: <b>${esc(a.status)}</b> (rev ${a.revision})<br/>
            <div style="margin-top:4px;font-size:11px;color:#94a3b8;">Backend: ${esc(modelInfo)}${renderTime ? ` · <span style="color:#38bdf8;"><b>Time: ${renderTime}</b></span>` : ""}${isPlaceholder ? ' <b style="color:#fbbf24;">[PLACEHOLDER]</b>' : ''}</div>
            <div style="margin-top:4px;font-size:11px;">${gates}</div>
            ${note ? `<div style="margin-top:4px;font-size:11px;color:#fde68a;">${esc(note)}</div>` : ""}
            ${evidenceHtml}
          </div>
          <div class="asset-actions">
            <input id="note_${esc(id)}" placeholder="Tweak note for regen..." value="${esc(note)}" />
            <button class="btn-secondary" onclick="regenAsset('${esc(id)}')">Regen</button>
            <button class="btn-approve" onclick="approveAsset('${esc(id)}')">Approve</button>
          </div>
        </div>`;
      }).join("");
    }

    function renderFrames(history) {
      const byFrame = {};
      (history || []).forEach(s => {
        const out = s?.tool_output;
        if (out && out.frame_id && out.image_url) byFrame[out.frame_id] = out;
      });
      const items = Object.values(byFrame);
      const grid = document.getElementById("framesGrid");
      if (!items.length) {
        grid.innerHTML = `<div style="color:#94a3b8;font-size:13px;">No Phase 2 frames generated yet.</div>`;
        return;
      }
      grid.innerHTML = items.map(f => `
        <div class="frame-card">
          <img src="${f.image_url}?t=${Date.now()}" alt="${f.frame_id}" />
          <div class="frame-meta">
            <b>${f.scene_id} / ${f.shot_id} / ${f.frame_id}</b> (rev ${f.revision})<br/>
            Adapter: ${f.render_meta?.adapter || "local"} (${f.render_meta?.model_id || ""})<br/>
            ${f.camera ? `📷 ${f.camera.lens_mm ?? "—"}mm · ${f.camera.framing || "—"} · ${f.camera.movement || "—"} · h=${f.camera.camera_height_m ?? "—"}m · az ${f.camera.azimuth_deg ?? "—"}° el ${f.camera.elevation_deg ?? "—"}°<br/>` : ""}
            Critic: ${f.critic?.passed ? "PASS" : "FLAGGED"} (${f.critic?.score ?? "—"})
          </div>
        </div>
      `).join("");
    }

    function updateMetrics(st) {
      if (!st) return;
      document.getElementById("mStatus").textContent = st.status || "—";
      document.getElementById("mSteps").textContent = `${st.step_count || 0} / ${st.max_steps || 0}`;
      document.getElementById("mScenes").textContent = st.scenes_count || 0;
      document.getElementById("mFrames").textContent = st.frames_count || 0;
      document.getElementById("mBudget").textContent = `$${Number(st.spent_budget_usd || 0).toFixed(3)}`;
      document.getElementById("mAnimatic").textContent = st.animatic_ready ? "Yes" : "No";
      const pct = st.max_steps ? Math.min(100, Math.round(((st.step_count || 0) / st.max_steps) * 100)) : 0;
      document.getElementById("progressBar").style.width = `${st.status === "completed" ? 100 : pct}%`;

      const badge = document.getElementById("liveBadge");
      badge.textContent = st.status === "running" ? "Running Live" : (st.status || "Idle");
      badge.className = "badge " + (st.status === "running" || st.status === "completed" ? "live" : (st.status === "failed" ? "err" : ""));
    }

    function copySingleLog(stepNum) {
      const item = (latestState?.history || []).find(x => x.step_number === stepNum);
      if (item) navigator.clipboard.writeText(JSON.stringify(item, null, 2));
    }
    function copyAllLogs() {
      const filtered = (latestState?.history || []).filter(s => classifyStep(s).includes(activeTab));
      navigator.clipboard.writeText(JSON.stringify(filtered, null, 2));
    }

    async function refreshAssets() {
      const runId = document.getElementById("runId").value.trim();
      if (!runId) return;
      const res = await fetch(`/runs/${encodeURIComponent(runId)}/assets`);
      if (res.ok) renderAssets(await res.json());
      else renderAssets(null);
    }

    async function refreshAll() {
      const runId = document.getElementById("runId").value.trim();
      if (!runId) return;
      await refreshAssets();
      const res = await fetch(`/runs/${encodeURIComponent(runId)}/agent/state`);
      if (!res.ok) return;
      const data = await res.json();
      latestState = data;
      updateMetrics(data);
      renderTabs(data.history || []);
      renderLogs(data.history || []);
      renderFrames(data.history || []);
    }

    const SAMPLE_SCRIPT = `EXT. NEON ELEVATED STATION - NIGHT
Lone courier Mara adjusts her black leather satchel beside her cracked smartwatch.
INT. ABANDONED SERVER VAULT - NIGHT
Mara grabs the gold neural drive as a security drone descends.`;

    function loadSampleScript() {
      document.getElementById("screenplayText").value = SAMPLE_SCRIPT;
      document.getElementById("statusMsg").textContent = "Sample screenplay loaded.";
    }

    async function runPhase1() {
      const runId = document.getElementById("runId").value.trim();
      const msg = document.getElementById("statusMsg");
      const _t0 = performance.now();
      const _fmt = ms => ms >= 60000 ? `${Math.floor(ms/60000)}m ${((ms%60000)/1000).toFixed(1)}s` : `${(ms/1000).toFixed(1)}s`;
      msg.textContent = "Phase 1: Extracting assets & generating master sheets... (0.0s)";
      const _timer = setInterval(() => {
        msg.textContent = `Phase 1: Extracting assets & generating master sheets... (${_fmt(performance.now() - _t0)})`;
      }, 500);
      const res = await fetch(`/runs/${encodeURIComponent(runId)}/assets/extract-and-generate`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          project_id: document.getElementById("projectId").value.trim(),
          screenplay_text: document.getElementById("screenplayText").value,
          image_style: document.getElementById("imageStyle").value,
        model_name: document.getElementById("modelName").value,
          image_backend: document.getElementById("imageBackend").value,
          generate_sheets: true
        })
      });
      const data = await res.json();
      clearInterval(_timer);
      if (!res.ok) {
        renderAssets(data);
        msg.textContent = `Phase 1 FAILED (${res.status}): ${data.detail || "image backend unavailable"}. Make sure ComfyUI is running and COMFYUI_URL points at it, or choose the Placeholder backend.`;
        return;
      }
      renderAssets(data);
      msg.textContent = `Phase 1 done: ${data.assets?.length || 0} master sheets ready for HITL approval.`;
    }

    async function approveAsset(assetId) {
      const runId = document.getElementById("runId").value.trim();
      await fetch(`/runs/${encodeURIComponent(runId)}/assets/${encodeURIComponent(assetId)}/approve`, { method: "POST" });
      clearInterval(_timer);
      await refreshAssets();
      msg.textContent = `Phase 1 complete in ${_fmt(performance.now() - _t0)}`;
    }

    async function regenAsset(assetId) {
      const runId = document.getElementById("runId").value.trim();
      const note = document.getElementById(`note_${assetId}`)?.value || "";
      const _rt0 = performance.now();
      const _msg = document.getElementById("statusMsg");
      const _rfmt = ms => ms >= 60000 ? `${Math.floor(ms/60000)}m ${((ms%60000)/1000).toFixed(1)}s` : `${(ms/1000).toFixed(1)}s`;
      _msg.textContent = `Regenerating ${assetId}... (0.0s)`;
      const _rtimer = setInterval(() => {
        _msg.textContent = `Regenerating ${assetId}... (${_rfmt(performance.now() - _rt0)})`;
      }, 500);
      await fetch(`/runs/${encodeURIComponent(runId)}/assets/${encodeURIComponent(assetId)}/regenerate`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ reviewer_note: note, image_style: document.getElementById("imageStyle").value, model_name: document.getElementById("modelName").value, image_backend: document.getElementById("imageBackend").value })
      }).then(async (r) => {
        if (!r.ok) {
          const d = await r.json().catch(() => ({}));
          document.getElementById("statusMsg").textContent = `Regeneration FAILED (${r.status}): ${d.detail || "image backend unavailable"}`;
          throw new Error("regen failed");
        }
      }).catch(() => {});
      await refreshAssets();
    }

    async function regenShot(shotId) {
      const runId = document.getElementById("runId").value.trim();
      const note = document.getElementById(`shot_note_${shotId}`)?.value || "";
      const style = document.getElementById("imageStyle").value;
      const model = document.getElementById("modelName").value;
      const _msg = document.getElementById("statusMsg");
      const _t0 = performance.now();
      const _fmt = ms => ms >= 60000 ? `${Math.floor(ms/60000)}m ${((ms%60000)/1000).toFixed(1)}s` : `${(ms/1000).toFixed(1)}s`;
      _msg.textContent = `Regenerating shot ${shotId}... (0.0s)`;
      const _timer = setInterval(() => {
        _msg.textContent = `Regenerating shot ${shotId}... (${_fmt(performance.now() - _t0)})`;
      }, 500);
      try {
        const _rres = await fetch(`/runs/${encodeURIComponent(runId)}/agent/shots/${encodeURIComponent(shotId)}/regenerate`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ reviewer_note: note, image_style: style, model_name: model, image_backend: document.getElementById("imageBackend").value })
        });
        if (!_rres.ok) {
          const _d = await _rres.json().catch(() => ({}));
          _msg.textContent = `Shot regeneration FAILED (${_rres.status}): ${_d.detail || "image backend unavailable"}`;
          return;
        }
      } finally {
        clearInterval(_timer);
        _msg.textContent = `Shot ${shotId} regenerated in ${_fmt(performance.now() - _t0)}`;
      }
    }

    async function approveShot(shotId) {
      const runId = document.getElementById("runId").value.trim();
      await fetch(`/runs/${encodeURIComponent(runId)}/agent/shots/${encodeURIComponent(shotId)}/approve`, { method: "POST" });
      document.getElementById("statusMsg").textContent = `Shot ${shotId} approved`;
    }

    async function approveAllAssets() {
      const runId = document.getElementById("runId").value.trim();
      await fetch(`/runs/${encodeURIComponent(runId)}/assets/approve-all`, { method: "POST" });
      await refreshAssets();
      document.getElementById("statusMsg").textContent = "All master sheets approved — ready for Phase 2!";
    }

    async function startRun() {
      const runId = document.getElementById("runId").value.trim();
      const msg = document.getElementById("statusMsg");
      msg.textContent = "Phase 2: Running continuity storyboard loop...";
      setTimeout(refreshAll, 300);
      const res = await fetch(`/runs/${encodeURIComponent(runId)}/agent/run`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          project_id: document.getElementById("projectId").value.trim(),
          screenplay_text: document.getElementById("screenplayText").value,
          max_steps: parseInt(document.getElementById("maxSteps").value || "45", 10),
          max_budget_usd: parseFloat(document.getElementById("maxBudget").value || "2.0"),
          image_style: document.getElementById("imageStyle").value,
        model_name: document.getElementById("modelName").value,
        image_backend: document.getElementById("imageBackend").value
        })
      });
      const data = await res.json();
      if (data.final_status === "backend_unavailable") {
        const errTxt = (data.state && data.state.last_error) || data.last_error || "Requested image backend (ComfyUI) is unreachable";
        msg.textContent = `Phase 2 stopped — image backend unavailable: ${errTxt}`;
      } else {
        msg.textContent = `Phase 2 finished: ${data.final_status} (${data.steps_executed} steps)`;
      }
      await refreshAll();
    }

    async function resetRun() {
      const runId = document.getElementById("runId").value.trim();
      await fetch(`/runs/${encodeURIComponent(runId)}/agent/reset`, { method: "DELETE" });
      latestState = null;
      document.getElementById("statusMsg").textContent = `Reset Phase 2 for ${runId}`;
      renderTabs([]);
      renderLogs([]);
      renderFrames([]);
      updateMetrics({ status: "idle", step_count: 0, max_steps: 0, scenes_count: 0, frames_count: 0, spent_budget_usd: 0, animatic_ready: false });
    }

    function _chip(label, ok, detail) {
      const color = ok === true ? "#14532d" : ok === false ? "#7f1d1d" : "#334155";
      const txt = ok === true ? "✓" : ok === false ? "✗" : "–";
      return `<span style="background:${color};color:#e2e8f0;border-radius:999px;padding:3px 10px;font-size:11px;">${txt} ${label}${detail ? ` (${detail})` : ""}</span>`;
    }

    async function refreshAdapterStatus() {
      const el = document.getElementById("adapterStatus");
      if (!el) return;
      try {
        const res = await fetch("/health");
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const h = await res.json();
        const a = h.adapters || {};
        const chips = [];
        if (a.comfyui) chips.push(_chip("ComfyUI", a.comfyui.reachable, a.comfyui.reachable ? a.comfyui.reachable_url : `tried ${a.comfyui.candidates.join(", ")}`));
        if (a.llm) chips.push(_chip("LLM planner", a.llm.enabled ? a.llm.reachable : null, a.llm.enabled ? a.llm.base_url : "deterministic profile"));
        if (a.vlm) chips.push(_chip("VLM critic", a.vlm.enabled ? a.vlm.reachable : null, a.vlm.enabled ? "enabled" : "off"));
        if (a.image_to_3d) chips.push(_chip("Image-to-3D", a.image_to_3d.enabled ? a.image_to_3d.reachable : null, a.image_to_3d.enabled ? a.image_to_3d.configured_url : "not configured"));
        if (a.trimesh) chips.push(_chip("Trimesh", a.trimesh.installed));
        if (a.cadquery) chips.push(_chip("CadQuery", a.cadquery.installed));
        if (a.ffmpeg) chips.push(_chip("FFmpeg", a.ffmpeg.available));
        if (a.kafka) chips.push(_chip("Kafka", a.kafka.enabled ? null : null, a.kafka.enabled ? a.kafka.bootstrap_servers : "outbox only"));
        el.innerHTML = `<span style="font-size:12px;color:#94a3b8;">Adapters:</span>` + chips.join("");
      } catch (e) {
        el.innerHTML = `<span style="font-size:12px;color:#f87171;">Adapters: health check failed (${e.message})</span>`;
      }
    }

    renderTabs([]);
    refreshAll();
    refreshAdapterStatus();
    setInterval(refreshAdapterStatus, 15000);
    setInterval(() => {
      if (document.getElementById("autoPoll").checked) refreshAll();
    }, 1500);
  
    const _cpuHist = new Array(40).fill(0);
    const _gpuHist = new Array(40).fill(0);

    function _drawHeartbeat(canvasId, data, strokeColor, glowColor) {
      const c = document.getElementById(canvasId);
      if (!c) return;
      const ctx = c.getContext("2d");
      const w = c.width, h = c.height;
      ctx.clearRect(0, 0, w, h);

      // Subtle oscilloscope grid
      ctx.strokeStyle = "rgba(30,41,59,0.7)";
      ctx.lineWidth = 1;
      for (let y = 8; y < h; y += 8) {
        ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(w, y); ctx.stroke();
      }

      // Heartbeat trace
      ctx.beginPath();
      ctx.strokeStyle = strokeColor;
      ctx.lineWidth = 1.8;
      ctx.shadowColor = glowColor;
      ctx.shadowBlur = 6;
      const step = w / (data.length - 1);
      data.forEach((v, i) => {
        const clamped = Math.max(0, Math.min(100, v));
        const x = i * step;
        const y = h - 3 - (clamped / 100) * (h - 6);
        if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
      });
      ctx.stroke();
      ctx.shadowBlur = 0;

      // Live pulse dot at leading edge
      const lastY = h - 3 - (Math.max(0, Math.min(100, data[data.length - 1])) / 100) * (h - 6);
      ctx.beginPath();
      ctx.fillStyle = strokeColor;
      ctx.arc(w - 2, lastY, 2.5, 0, Math.PI * 2);
      ctx.fill();
    }

    async function _pollSysHud() {
      const ctrl = new AbortController();
      const tid = setTimeout(() => ctrl.abort(), 1200);
      try {
        const r = await fetch("/studio/sys-metrics?t=" + Date.now(), {
          signal: ctrl.signal,
          cache: "no-store",
        });
        if (!r.ok) return;
        const d = await r.json();
        document.getElementById("hudCpuVal").textContent = `${Number(d.cpu_pct || 0).toFixed(1)}%`;
        document.getElementById("hudRamVal").textContent = `RAM ${Number(d.ram_used_gb || 0).toFixed(1)}/${Number(d.ram_total_gb || 0).toFixed(0)}G`;
        document.getElementById("hudGpuVal").textContent = `${Number(d.gpu_pct || 0).toFixed(1)}%`;
        document.getElementById("hudVramVal").textContent = `VRAM ${Number(d.vram_used_gb || 0).toFixed(1)}/${Number(d.vram_total_gb || 0).toFixed(0)}G`;
        _cpuHist.push(Number(d.cpu_pct || 0)); _cpuHist.shift();
        _gpuHist.push(Number(d.gpu_pct || 0)); _gpuHist.shift();
        _drawHeartbeat("hudCpuCanvas", _cpuHist, "#38bdf8", "rgba(56,189,248,0.8)");
        _drawHeartbeat("hudGpuCanvas", _gpuHist, "#34d399", "rgba(52,211,153,0.8)");
      } catch (e) {
        // Keep the heartbeat scrolling using the last known values if a single poll is slow
        _cpuHist.push(_cpuHist[_cpuHist.length - 1] || 0); _cpuHist.shift();
        _gpuHist.push(_gpuHist[_gpuHist.length - 1] || 0); _gpuHist.shift();
        _drawHeartbeat("hudCpuCanvas", _cpuHist, "#38bdf8", "rgba(56,189,248,0.8)");
        _drawHeartbeat("hudGpuCanvas", _gpuHist, "#34d399", "rgba(52,211,153,0.8)");
      } finally {
        clearTimeout(tid);
      }
    }
    _pollSysHud();
    setInterval(() => { if (!window._hudBusy) { window._hudBusy = true; _pollSysHud().finally(() => { window._hudBusy = false; }); } }, 1500);

    (function _makeHudDraggable() {
      const hud = document.getElementById("sysHud");
      if (!hud) return;

      // Restore last saved position if available
      try {
        const saved = JSON.parse(localStorage.getItem("sysHudPos") || "null");
        if (saved && typeof saved.left === "number" && typeof saved.top === "number") {
          hud.style.left = Math.max(0, Math.min(window.innerWidth - 60, saved.left)) + "px";
          hud.style.top = Math.max(0, Math.min(window.innerHeight - 40, saved.top)) + "px";
        }
      } catch (e) {}

      let dragging = false, offsetX = 0, offsetY = 0;

      const onStart = (clientX, clientY) => {
        dragging = true;
        const rect = hud.getBoundingClientRect();
        offsetX = clientX - rect.left;
        offsetY = clientY - rect.top;
        hud.style.cursor = "grabbing";
      };

      const onMove = (clientX, clientY) => {
        if (!dragging) return;
        const maxLeft = window.innerWidth - hud.offsetWidth;
        const maxTop = window.innerHeight - hud.offsetHeight;
        const left = Math.max(0, Math.min(maxLeft, clientX - offsetX));
        const top = Math.max(0, Math.min(maxTop, clientY - offsetY));
        hud.style.left = left + "px";
        hud.style.top = top + "px";
      };

      const onEnd = () => {
        if (!dragging) return;
        dragging = false;
        hud.style.cursor = "grab";
        try {
          const rect = hud.getBoundingClientRect();
          localStorage.setItem("sysHudPos", JSON.stringify({ left: rect.left, top: rect.top }));
        } catch (e) {}
      };

      // Mouse events
      hud.addEventListener("mousedown", (e) => {
        if (e.button !== 0) return;
        onStart(e.clientX, e.clientY);
        e.preventDefault();
      });
      window.addEventListener("mousemove", (e) => onMove(e.clientX, e.clientY));
      window.addEventListener("mouseup", onEnd);

      // Touch events
      hud.addEventListener("touchstart", (e) => {
        const t = e.touches[0];
        if (t) onStart(t.clientX, t.clientY);
      }, { passive: true });
      window.addEventListener("touchmove", (e) => {
        const t = e.touches[0];
        if (dragging && t) onMove(t.clientX, t.clientY);
      }, { passive: true });
      window.addEventListener("touchend", onEnd);
    })();
    
    
  </script>

  <style>
    #imgHoverModal {
      position: fixed;
      inset: 0;
      z-index: 9999;
      display: none;
      align-items: center;
      justify-content: center;
      background: rgba(2, 6, 23, 0.82);
      pointer-events: none;
      padding: 24px;
    }
    #imgHoverModal.visible {
      display: flex;
    }
    #imgHoverModal img {
      max-width: 90vw;
      max-height: 90vh;
      border-radius: 10px;
      border: 2px solid #475569;
      box-shadow: 0 20px 60px rgba(0, 0, 0, 0.75);
      background: #0f172a;
      object-fit: contain;
    }
  </style>
  <div id="imgHoverModal"><img id="imgHoverTarget" src="" alt="Preview" /></div>
  <script>
    (function () {
      const modal = document.getElementById("imgHoverModal");
      const target = document.getElementById("imgHoverTarget");
      if (!modal || !target) return;

      document.addEventListener("mouseover", (e) => {
        const img = e.target && e.target.closest ? e.target.closest("img") : null;
        if (!img || img.id === "imgHoverTarget") return;
        const src = img.currentSrc || img.getAttribute("src");
        if (!src || src.startsWith("data:image/svg")) return;
        target.src = src;
        modal.classList.add("visible");
      });

      document.addEventListener("mouseout", (e) => {
        const img = e.target && e.target.closest ? e.target.closest("img") : null;
        if (!img || img.id === "imgHoverTarget") return;
        modal.classList.remove("visible");
        target.src = "";
      });
    })();
  </script>


    <h2 style="margin-top:28px;">Stage outputs (inspector)</h2>
    <div style="color:#94a3b8;font-size:13px;margin-bottom:10px;">Per-agent stage inspection for the current run — merged from the former /studio/stages page (that URL still works standalone).</div>
    <style>
  :root {
    --bg: #0b1120; --panel: #111827; --card: #1e293b; --border: #334155;
    --text: #f1f5f9; --muted: #94a3b8; --accent: #38bdf8; --ok: #22c55e; --warn: #f59e0b; --err: #ef4444;
  }
  * { box-sizing: border-box; font-family: system-ui, -apple-system, sans-serif; }
  body { margin: 0; background: var(--bg); color: var(--text); padding: 20px; }
  h1 { margin: 0 0 4px; font-size: 20px; color: var(--accent); }
  .stg-subtitle { color: var(--muted); font-size: 13px; margin-bottom: 16px; }
  .stg-bar { display: flex; gap: 10px; align-items: center; margin-bottom: 16px; flex-wrap: wrap; }
  input { background: var(--panel); border: 1px solid var(--border); color: var(--text); padding: 8px 12px; border-radius: 6px; font-size: 14px; min-width: 220px; }
  button { background: var(--accent); color: #0b1120; border: none; padding: 8px 14px; border-radius: 6px; font-weight: 600; cursor: pointer; font-size: 13px; }
  button.secondary { background: var(--card); color: var(--text); border: 1px solid var(--border); }
  .stg-tabs { display: flex; gap: 6px; border-bottom: 1px solid var(--border); margin-bottom: 12px; flex-wrap: wrap; }
  .stg-tab { padding: 9px 14px; cursor: pointer; border-radius: 8px 8px 0 0; background: transparent; color: var(--muted); border: 1px solid transparent; font-size: 13px; font-weight: 600; }
  .stg-tab.active { background: var(--panel); color: var(--accent); border-color: var(--border); border-bottom-color: var(--panel); }
  .stg-subtabs { display: flex; gap: 8px; margin-bottom: 14px; flex-wrap: wrap; }
  .stg-subtab { padding: 6px 12px; cursor: pointer; border-radius: 999px; background: var(--card); color: var(--muted); border: 1px solid var(--border); font-size: 12px; }
  .stg-subtab.active { background: rgba(56, 189, 248, 0.16); color: var(--accent); border-color: var(--accent); }
  .stg-panel { background: var(--panel); border: 1px solid var(--border); border-radius: 10px; padding: 16px; min-height: 360px; }
  .stg-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(290px, 1fr)); gap: 14px; }
  .stg-card { background: var(--card); border: 1px solid var(--border); border-radius: 8px; padding: 12px; }
  .stg-card img { width: 100%; border-radius: 6px; border: 1px solid var(--border); margin-bottom: 8px; background: #020617; }
  .stg-badge { display: inline-block; padding: 2px 8px; border-radius: 999px; font-size: 11px; font-weight: 600; }
  .stg-ok { background: rgba(34,197,94,0.18); color: var(--ok); }
  .stg-warn { background: rgba(245,158,11,0.18); color: var(--warn); }
  .stg-err { background: rgba(239,68,68,0.18); color: var(--err); }
  table { width: 100%; border-collapse: collapse; font-size: 13px; }
  th, td { text-align: left; padding: 8px 10px; border-bottom: 1px solid var(--border); vertical-align: top; }
  th { color: var(--muted); font-weight: 600; background: rgba(30,41,59,0.5); }
  pre { background: #020617; border: 1px solid var(--border); border-radius: 8px; padding: 12px; overflow-x: auto; font-size: 12px; line-height: 1.5; max-height: 520px; }
  .stg-kpis { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 10px; margin-bottom: 14px; }
  .stg-kpi { background: var(--card); border: 1px solid var(--border); border-radius: 8px; padding: 12px; }
  .stg-kpi .stg-label { font-size: 11px; color: var(--muted); text-transform: uppercase; letter-spacing: .04em; }
  .stg-kpi .stg-val { font-size: 20px; font-weight: 700; margin-top: 4px; }
  .stg-empty { color: var(--muted); padding: 24px; text-align: center; }
</style>
    
  

  <div class="stg-bar">
    <input id="stgRunId" value="run_live_001" placeholder="Enter run_id (e.g. run_live_001)" />
    <button onclick="stgLoadRun()">Load Run Stages</button>
    <button class="stg-secondary" onclick="window.location.href='/studio'">Back to /studio</button>
    <span id="stgStatus" style="color:var(--muted);font-size:13px;"></span>
  </div>

  <div id="stgMainTabs" class="stg-tabs"></div>
  <div id="stgSubTabs" class="stg-subtabs"></div>
  <div id="stgContent" class="stg-panel"><div class="stg-empty">Enter a Run ID and click <b>Load Run Stages</b>.</div></div>


    <script>
const STG_STAGE_DEFS = [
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

let stgActiveMain = "orchestrator";
let stgActiveSub = "summary";
let stgRunData = null;



function stgRenderTabs() {
  const m = document.getElementById("stgMainTabs");
  m.innerHTML = STG_STAGE_DEFS.map(t =>
    `<div class="stg-tab stg-${t.id===stgActiveMain?'active':''}" onclick="stgSelectMain('${t.id}')">${t.stg-label}</div>`
  ).join("");

  const cur = STG_STAGE_DEFS.find(t => t.id === stgActiveMain);
  const s = document.getElementById("stgSubTabs");
  s.innerHTML = cur.subs.map(st =>
    `<div class="stg-subtab stg-${st.id===stgActiveSub?'active':''}" onclick="stgSelectSub('${st.id}')">${st.stg-label}</div>`
  ).join("");
}

function stgSelectMain(id) {
  stgActiveMain = id;
  stgActiveSub = STG_STAGE_DEFS.find(t => t.id === id).subs[0].id;
  stgRenderTabs();
  stgRenderContent();
}

function stgSelectSub(id) {
  stgActiveSub = id;
  stgRenderTabs();
  stgRenderContent();
}

async function stgLoadRun() {
  const runId = document.getElementById("stgRunId").value.trim();
  if (!runId) return;
  const statusEl = document.getElementById("stgStatus");
  statusEl.textContent = "Loading...";
  try {
    const res = await fetch(`/runs/${encodeURIComponent(runId)}/agent/state`);
    if (!res.stg-ok) throw new Error(`HTTP ${res.status}`);
    stgRunData = await res.json();
    statusEl.textContent = `Loaded ${runId} — status: ${stgRunData.status || stgRunData.state?.status || 'ok'}`;
    stgRenderContent();
  } catch (e) {
    statusEl.textContent = `Error: ${e.message}`;
    document.getElementById("stgContent").innerHTML = `<div class="stg-empty">Could not load run <b>${esc(runId)}</b> (${esc(e.message)}).</div>`;
  }
}

function getState() {
  if (!stgRunData) return null;
  return stgRunData.state || stgRunData;
}

function stgRenderContent() {
  const box = document.getElementById("stgContent");
  const st = getState();
  if (!st) {
    box.innerHTML = `<div class="stg-empty">No run loaded yet. Click <b>Load Run Stages</b>.</div>`;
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

  if (stgActiveMain === "orchestrator") {
    if (stgActiveSub === "summary") {
      box.innerHTML = `
        <div class="stg-kpis">
          <div class="stg-kpi"><div class="stg-label">Status</div><div class="stg-val">${esc(st.status)}</div></div>
          <div class="stg-kpi"><div class="stg-label">Steps</div><div class="stg-val">${st.step_count} / ${st.max_steps}</div></div>
          <div class="stg-kpi"><div class="stg-label">Scenes</div><div class="stg-val">${st.scenes_count}</div></div>
          <div class="stg-kpi"><div class="stg-label">Frames</div><div class="stg-val">${st.frames_count}</div></div>
          <div class="stg-kpi"><div class="stg-label">Spent USD</div><div class="stg-val">$${Number(st.spent_budget_usd||0).toFixed(4)}</div></div>
          <div class="stg-kpi"><div class="stg-label">Animatic Ready</div><div class="stg-val">${st.animatic_ready ? "YES" : "NO"}</div></div>
        </div>
        <div class="stg-card"><b>Goal:</b> ${esc(st.goal)}</div>`;
      return;
    }
    if (stgActiveSub === "governance") {
      box.innerHTML = `<table>
        <tr><th>Guardrail</th><th>Configured</th><th>Current</th><th>State</th></tr>
        <tr><td>max_steps</td><td>${st.max_steps}</td><td>${st.step_count}</td><td><span class="stg-badge stg-ok">OK</span></td></tr>
        <tr><td>max_budget_usd</td><td>$${st.max_budget_usd}</td><td>$${Number(st.spent_budget_usd||0).toFixed(4)}</td><td><span class="stg-badge stg-ok">OK</span></td></tr>
        <tr><td>no_progress_streak</td><td>&lt; 3</td><td>${st.no_progress_streak}</td><td><span class="stg-badge stg-${st.no_progress_streak>0?'warn':'ok'}">${st.no_progress_streak>0?'WATCH':'CLEAR'}</span></td></tr>
        <tr><td>last_state_fingerprint</td><td colspan="2"><code>${esc(st.last_state_fingerprint)}</code></td><td><span class="stg-badge stg-ok">TRACKED</span></td></tr>
        <tr><td>last_error</td><td colspan="3">${esc(st.last_error || "None")}</td></tr>
      </table>`;
      return;
    }
    box.innerHTML = `<pre>${esc(JSON.stringify(st, null, 2))}</pre>`;
    return;
  }

  if (stgActiveMain === "planner") {
    if (stgActiveSub === "decisions") {
      box.innerHTML = `<table>
        <tr><th>Step</th><th>Status</th><th>Chosen Tool</th><th>Confidence</th><th>Reason</th></tr>
        ${history.map(h => `<tr>
          <td>${h.step_number}</td>
          <td><span class="stg-badge stg-${h.decision?.status==='finish'?'ok':'warn'}">${esc(h.decision?.status)}</span></td>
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

  if (stgActiveMain === "parser") {
    if (stgActiveSub === "scenes") {
      const grouped = {};
      plannedShots.forEach(ps => {
        grouped[ps.scene_id] = grouped[ps.scene_id] || { heading: ps.heading, shots: [] };
        grouped[ps.scene_id].shots.push(ps);
      });
      box.innerHTML = Object.entries(grouped).map(([sid, info]) => `
        <div class="stg-card" style="margin-bottom:10px;">
          <div style="margin-bottom:6px;"><b>${esc(sid)}</b> — ${esc(info.heading)} <span class="stg-badge stg-ok">${info.shots.length} shots</span></div>
          ${info.shots.map(sh => `<div style="font-size:13px;color:var(--muted);padding:3px 0;"><code>${esc(sh.shot_id)} / ${esc(sh.frame_id)}</code> — ${esc(sh.action_text)}</div>`).join("")}
        </div>`).join("") || `<div class="stg-empty">No parsed scenes found.</div>`;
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

  if (stgActiveMain === "render") {
    if (stgActiveSub === "gallery") {
      box.innerHTML = `<div class="stg-grid">${frameSteps.map(h => {
        const o = h.tool_output;
        return `<div class="stg-card">
          <img src="${esc(o.image_url)}" alt="${esc(o.frame_id)}" loading="lazy" />
          <div><b>${esc(o.scene_id)} / ${esc(o.frame_id)}</b> <span class="stg-badge stg-${o.critic?.passed?'ok':'err'}">${o.critic?.passed?'PASSED':'FLAGGED'}</span></div>
          <div style="font-size:12px;color:var(--muted);margin-top:4px;">${esc(o.render_meta?.adapter)} · ${esc(o.render_meta?.model_id)}</div>
          <div style="font-size:12px;color:var(--muted);margin-top:4px;">${esc((o.prompt||'').slice(0,120))}</div>
        </div>`;
      }).join("")}</div>`;
      return;
    }
    if (stgActiveSub === "critic") {
      box.innerHTML = `<table>
        <tr><th>Frame</th><th>Score</th><th>Pass</th><th>Bytes</th><th>Method</th><th>Defect</th></tr>
        ${frameSteps.map(h => {
          const c = h.tool_output.critic || {};
          return `<tr>
            <td><code>${esc(h.tool_output.frame_id)}</code></td>
            <td><b>${c.score ?? "—"}</b></td>
            <td><span class="stg-badge stg-${c.passed?'ok':'err'}">${c.passed?'PASS':'FAIL'}</span></td>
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
          <td><span class="stg-badge stg-${m.live_backend?'ok':'warn'}">${m.live_backend?'LIVE GPU':'FALLBACK'}</span></td>
          <td>${h.tool_output.latency_ms ?? "—"}</td>
        </tr>`;
      }).join("")}
    </table>`;
    return;
  }

  if (stgActiveMain === "continuity") {
    if (stgActiveSub === "locks") {
      box.innerHTML = `<table>
        <tr><th>Step</th><th>Scene ID</th><th>Locked</th><th>Latency (ms)</th></tr>
        ${lockSteps.map(h => `<tr>
          <td>${h.step_number}</td>
          <td><code>${esc(h.tool_output.scene_id)}</code></td>
          <td><span class="stg-badge stg-ok">${h.tool_output.locked?'LOCKED':'OPEN'}</span></td>
          <td>${h.tool_output.latency_ms ?? "—"}</td>
        </tr>`).join("")}
      </table>`;
      return;
    }
    const lastAudit = history[history.length - 1]?.observation_summary?.continuity_audit || {};
    box.innerHTML = `<pre>${esc(JSON.stringify(lastAudit, null, 2))}</pre>`;
    return;
  }

  if (stgActiveMain === "animatic") {
    if (stgActiveSub === "manifest") {
      box.innerHTML = animStep
        ? `<pre>${esc(JSON.stringify(animStep.tool_output, null, 2))}</pre>`
        : `<div class="stg-empty">Animatic manifest not built yet.</div>`;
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

stgRenderTabs();

function stgSyncRunId() {
  const main = document.getElementById("runId");
  const stg = document.getElementById("stgRunId");
  if (main && stg) stg.value = main.value;
  stgLoadRun();
}
try { stgRenderTabs(); } catch (e) {}
</script>
</body>
</html>
"""

@router.get("/studio", response_class=HTMLResponse)
async def studio_ui() -> Response:
    # React build when present (frontend/dist or packaged studio_dist);
    # legacy inline page otherwise.
    return studio_index_response() or HTMLResponse(content=STUDIO_HTML)


_LATEST_SYS_METRICS = {
    "cpu_pct": 0.0,
    "ram_pct": 0.0,
    "ram_used_gb": 0.0,
    "ram_total_gb": 0.0,
    "gpu_pct": 0.0,
    "vram_pct": 0.0,
    "vram_used_gb": 0.0,
    "vram_total_gb": 0.0,
}

def _sys_metrics_loop():
    import json as _json
    import os as _os
    import subprocess as _sp
    import time as _time
    import urllib.request as _req

    def _read_cpu():
        with open("/proc/stat", "r", encoding="utf-8") as f:
            parts = [float(x) for x in f.readline().split()[1:]]
        idle = parts[3] + (parts[4] if len(parts) > 4 else 0.0)
        return idle, sum(parts)

    prev_i, prev_t = 0.0, 0.0
    try:
        prev_i, prev_t = _read_cpu()
    except Exception:
        pass

    base = _os.getenv("COMFYUI_URL", "http://172.27.120.10:8188").rstrip("/")

    while True:
        _time.sleep(1.0)
        # CPU %
        cpu_pct = _LATEST_SYS_METRICS["cpu_pct"]
        try:
            cur_i, cur_t = _read_cpu()
            dt = cur_t - prev_t
            if dt > 0:
                cpu_pct = max(0.0, min(100.0, (1.0 - (cur_i - prev_i) / dt) * 100.0))
            prev_i, prev_t = cur_i, cur_t
        except Exception:
            pass

        # RAM %
        ram_pct = _LATEST_SYS_METRICS["ram_pct"]
        ram_used_gb = _LATEST_SYS_METRICS["ram_used_gb"]
        ram_total_gb = _LATEST_SYS_METRICS["ram_total_gb"]
        try:
            mem = {}
            with open("/proc/meminfo", "r", encoding="utf-8") as f:
                for line in f:
                    k, v = line.split(":", 1)
                    mem[k.strip()] = float(v.strip().split()[0])
            total_kb = mem.get("MemTotal", 1.0)
            avail_kb = mem.get("MemAvailable", mem.get("MemFree", 0.0))
            used_kb = max(0.0, total_kb - avail_kb)
            ram_total_gb = total_kb / (1024 * 1024)
            ram_used_gb = used_kb / (1024 * 1024)
            ram_pct = (used_kb / total_kb) * 100.0
        except Exception:
            pass

        # GPU / VRAM (prefer nvidia-smi, fallback to ComfyUI /system_stats)
        gpu_pct = _LATEST_SYS_METRICS["gpu_pct"]
        vram_pct = _LATEST_SYS_METRICS["vram_pct"]
        vram_used_gb = _LATEST_SYS_METRICS["vram_used_gb"]
        vram_total_gb = _LATEST_SYS_METRICS["vram_total_gb"]

        got_gpu = False
        try:
            out = _sp.check_output(
                ["nvidia-smi", "--query-gpu=utilization.gpu,memory.used,memory.total", "--format=csv,noheader,nounits"],
                stderr=_sp.DEVNULL,
                timeout=1.0,
            ).decode().strip()
            if out:
                u, mu, mt = [float(x.strip()) for x in out.splitlines()[0].split(",")]
                gpu_pct = u
                vram_used_gb = mu / 1024.0
                vram_total_gb = mt / 1024.0
                vram_pct = (mu / mt * 100.0) if mt > 0 else 0.0
                got_gpu = True
        except Exception:
            pass

        if not got_gpu:
            try:
                with _req.urlopen(f"{base}/system_stats", timeout=2.0) as r:
                    data = _json.loads(r.read().decode())
                devs = data.get("devices") or []
                if devs:
                    d = devs[0]
                    vt = float(d.get("vram_total") or 1.0)
                    vf = float(d.get("vram_free") or 0.0)
                    vu = max(0.0, vt - vf)
                    vram_total_gb = vt / (1024 ** 3)
                    vram_used_gb = vu / (1024 ** 3)
                    vram_pct = (vu / vt) * 100.0
                    gpu_pct = vram_pct
            except Exception:
                pass

        _LATEST_SYS_METRICS.update({
            "cpu_pct": round(cpu_pct, 1),
            "ram_pct": round(ram_pct, 1),
            "ram_used_gb": round(ram_used_gb, 1),
            "ram_total_gb": round(ram_total_gb, 1),
            "gpu_pct": round(gpu_pct, 1),
            "vram_pct": round(vram_pct, 1),
            "vram_used_gb": round(vram_used_gb, 1),
            "vram_total_gb": round(vram_total_gb, 1),
        })



def _collect_sys_metrics_once() -> dict:
    """One-shot system metrics sample (CPU sampled over ~0.15s)."""

    import json as _json
    import os as _os
    import shutil as _shutil
    import subprocess as _sp
    import time as _time
    import urllib.request as _req

    def _read_cpu():
        with open("/proc/stat", "r", encoding="utf-8") as f:
            parts = [float(x) for x in f.readline().split()[1:]]
        return parts[3], sum(parts)

    cpu_pct = 0.0
    try:
        prev_idle, prev_total = _read_cpu()
        _time.sleep(0.15)
        cur_idle, cur_total = _read_cpu()
        dt = cur_total - prev_total
        if dt > 0:
            cpu_pct = max(0.0, min(100.0, (1.0 - (cur_idle - prev_idle) / dt) * 100.0))
    except Exception:
        pass

    ram_pct = ram_used_gb = ram_total_gb = 0.0
    try:
        mem = {}
        with open("/proc/meminfo", "r", encoding="utf-8") as f:
            for line in f:
                k, v = line.split(":", 1)
                mem[k.strip()] = float(v.strip().split()[0])
        total_kb = mem.get("MemTotal", 1.0)
        avail_kb = mem.get("MemAvailable", mem.get("MemFree", 0.0))
        used_kb = max(0.0, total_kb - avail_kb)
        ram_total_gb = total_kb / (1024 * 1024)
        ram_used_gb = used_kb / (1024 * 1024)
        ram_pct = (used_kb / total_kb) * 100.0
    except Exception:
        pass

    gpu_pct = vram_pct = vram_used_gb = vram_total_gb = 0.0
    got_gpu = False
    if _shutil.which("nvidia-smi"):
        try:
            out = _sp.check_output(
                ["nvidia-smi", "--query-gpu=utilization.gpu,memory.used,memory.total", "--format=csv,noheader,nounits"],
                stderr=_sp.DEVNULL,
                timeout=2.0,
            ).decode().strip()
            if out:
                u, mu, mt = [float(x.strip()) for x in out.splitlines()[0].split(",")]
                gpu_pct = u
                vram_used_gb = mu / 1024.0
                vram_total_gb = mt / 1024.0
                vram_pct = (mu / mt * 100.0) if mt > 0 else 0.0
                got_gpu = True
        except Exception:
            pass
    if not got_gpu:
        base = _os.getenv("COMFYUI_URL", "").rstrip("/")
        if base:
            try:
                with _req.urlopen(f"{base}/system_stats", timeout=2.0) as r:
                    data = _json.loads(r.read().decode())
                devs = data.get("devices") or []
                if devs:
                    d = devs[0]
                    vt = float(d.get("vram_total") or 1.0)
                    vf = float(d.get("vram_free") or 0.0)
                    vu = max(0.0, vt - vf)
                    vram_total_gb = vt / (1024**3)
                    vram_used_gb = vu / (1024**3)
                    vram_pct = (vu / vt) * 100.0
                    gpu_pct = vram_pct
            except Exception:
                pass

    result = {
        "cpu_pct": round(cpu_pct, 1),
        "ram_pct": round(ram_pct, 1),
        "ram_used_gb": round(ram_used_gb, 1),
        "ram_total_gb": round(ram_total_gb, 1),
        "gpu_pct": round(gpu_pct, 1),
        "vram_pct": round(vram_pct, 1),
        "vram_used_gb": round(vram_used_gb, 1),
        "vram_total_gb": round(vram_total_gb, 1),
    }
    _LATEST_SYS_METRICS.update(result)
    return dict(result)


@router.get("/studio/sys-metrics")
async def get_sys_metrics():
    """Sample CPU/RAM/GPU/VRAM on demand (no import-time background thread)."""
    import asyncio as _asyncio

    return await _asyncio.to_thread(_collect_sys_metrics_once)
