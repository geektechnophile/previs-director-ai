# Previs Studio UI (React)

Vite + React + TypeScript single-page app replacing the legacy inline-HTML
Studio page. The page opens on a one-page **genie home**: an animated lamp
appears on open, offering two one-word options — **Masters** (Master Sheet
Generation) and **Storyboard** (Storyboard Generation) — each an icon orb
with a description popup anchored at the bottom of the icon. Clicking an
option opens that section's enterprise workspace on the same page: a sticky
topbar + destination navigation (**Inputs / Master sheets** for Masters;
**Inputs / Images / Agent logs / Metrics / Inspector** for Storyboard,
with live count badges) renders exactly one clean panel at a time instead
of everything stacked on one long page. Inputs (run settings, screenplay,
phase actions, adapter status) live in the Inputs destination; generated
images, logs, metrics and the inspector are each dedicated panels with
guided empty states ("Go to inputs") when no run has produced content yet,
and the latest run status stays visible in a persistent status strip.
Generated cards cascade in one after another. Fully responsive for phone,
iPad/tablet and laptop. Feature parity with the old page: Phase 1 Asset
Bible (gates,
evidence/conflict display, regen/approve, waivers via API), Phase 2 agent
(metrics, per-agent log tabs, storyboard frames with camera plans and
shot regen/approve), adapter status chips, draggable CPU/GPU HUD, image
hover preview, and the merged stage-outputs inspector.

## Develop

```bash
make ui-install        # npm install in frontend/
make ui-dev            # Vite dev server on :5173 (proxies API to :8000)
```

Start the backend separately (`uvicorn previs.api.app:app --port 8000` with
`PYTHONPATH=src`). In dev, open http://localhost:5173 — API calls are proxied
to the backend (`VITE_DEV_API` env var overrides the target).

## Build & serve

```bash
make ui-build          # tsc type-check + vite build -> frontend/dist
```

FastAPI serves the build automatically when present: `/studio` and
`/studio/stages` return the SPA entry page, hashed assets are mounted at
`/studio-assets/`. Without a build, the backend falls back to the legacy
inline-HTML pages (see `src/previs/api/studio_static.py`), so the Python
side never requires Node at runtime. The Docker image builds the frontend
in a Node stage and copies the output into the package.

## Layout

- `src/api/client.ts` — typed fetch layer over the existing REST contracts
- `src/components/` — GenieLamp (animated SVG lamp), GenieHome (one-word
  orbs + description popups), SectionNav (sticky enterprise destination
  tabs with count badges), PanelCard/EmptyState (standard panel shells),
  ScriptDock (shared controls/screenplay dock), ImageStylePicker
  (Finish × Medium × Color axes → canonical style key, incl. Arcane),
  GalleryPager (smooth pagination for the image galleries),
  SysHud, ControlsBar, AdapterChips, AssetBiblePanel, MetricsBar,
  AgentLogsPanel, FramesGrid, StagesInspector, ImageHoverPreview
- `src/App.tsx` — the three dynamic views (home → masters → storyboard) on
  one page; all backend calls and agent behaviour unchanged
- `src/constants.ts` — style/model/backend options, agent tabs, stage defs
- `src/types.ts` — API payload types mirroring `asset_routes`/`agent_routes`
