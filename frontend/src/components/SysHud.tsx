import { useEffect, useRef, useState } from "react";

import { getSysMetrics } from "../api/client";
import type { SysMetrics } from "../types";

const HISTORY_LEN = 40;
const SIMPLIFIED = "-.-";
const FLOAT_KEY = "sysHudFloatPos";

function drawHeartbeat(
  canvas: HTMLCanvasElement | null,
  data: number[],
  strokeColor: string,
  glowColor: string,
): void {
  if (!canvas) return;
  const ctx = canvas.getContext("2d");
  if (!ctx) return;
  const w = canvas.width;
  const h = canvas.height;
  ctx.clearRect(0, 0, w, h);

  ctx.strokeStyle = "rgba(30,41,59,0.7)";
  ctx.lineWidth = 1;
  for (let y = 8; y < h; y += 8) {
    ctx.beginPath();
    ctx.moveTo(0, y);
    ctx.lineTo(w, y);
    ctx.stroke();
  }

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
    if (i === 0) ctx.moveTo(x, y);
    else ctx.lineTo(x, y);
  });
  ctx.stroke();
  ctx.shadowBlur = 0;

  const lastY = h - 3 - (Math.max(0, Math.min(100, data[data.length - 1])) / 100) * (h - 6);
  ctx.beginPath();
  ctx.fillStyle = strokeColor;
  ctx.arc(w - 2, lastY, 2.5, 0, Math.PI * 2);
  ctx.fill();
}

function loadFloatPosition(): { left: number; top: number } | null {
  try {
    const raw = localStorage.getItem(FLOAT_KEY);
    if (!raw) return null;
    const saved = JSON.parse(raw) as { left?: unknown; top?: unknown };
    if (typeof saved.left === "number" && typeof saved.top === "number") {
      return { left: saved.left, top: saved.top };
    }
  } catch {
    // ignore corrupt storage
  }
  return null;
}

/** CPU chip icon (replaces the "CPU" text label). */
function CpuIcon() {
  return (
    <svg className="sys-hud-icon" viewBox="0 0 24 24" width="15" height="15" aria-hidden="true">
      <rect x="6" y="6" width="12" height="12" rx="2" fill="none" stroke="currentColor" strokeWidth="1.8" />
      <rect x="10" y="10" width="4" height="4" rx="1" fill="currentColor" />
      <path
        d="M9 3v3M15 3v3M9 18v3M15 18v3M3 9h3M3 15h3M18 9h3M18 15h3"
        stroke="currentColor"
        strokeWidth="1.8"
        strokeLinecap="round"
      />
    </svg>
  );
}

/** GPU card icon (replaces the "GPU" text label). */
function GpuIcon() {
  return (
    <svg className="sys-hud-icon" viewBox="0 0 24 24" width="16" height="16" aria-hidden="true">
      <rect x="2" y="7" width="18" height="11" rx="2" fill="none" stroke="currentColor" strokeWidth="1.8" />
      <circle cx="9" cy="12.5" r="3" fill="none" stroke="currentColor" strokeWidth="1.8" />
      <path d="M15.5 10.5h3M15.5 14.5h3M5 18v-2.5" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
    </svg>
  );
}

type Pos = { left: number; top: number };

/**
 * Live system metrics. Docked by default as a compact bar in the header
 * (left of the LIVE badge): chip/GPU icons with digital readouts and a
 * mini heartbeat. Drag it and it undocks into the floating HUD (position
 * persisted); the ⤢ button docks it back. Polls /studio/sys-metrics 1.5s.
 */
export function SysHud() {
  const [floatPos, setFloatPos] = useState<Pos | null>(() => {
    const saved = loadFloatPosition();
    if (!saved) return null;
    return {
      left: Math.max(0, Math.min(window.innerWidth - 60, saved.left)),
      top: Math.max(0, Math.min(window.innerHeight - 40, saved.top)),
    };
  });
  const [metrics, setMetrics] = useState<SysMetrics | null>(null);
  const rootRef = useRef<HTMLDivElement>(null);
  const cpuCanvasRef = useRef<HTMLCanvasElement>(null);
  const gpuCanvasRef = useRef<HTMLCanvasElement>(null);
  const miniCanvasRef = useRef<HTMLCanvasElement>(null);
  const cpuHistRef = useRef<number[]>(new Array(HISTORY_LEN).fill(0));
  const gpuHistRef = useRef<number[]>(new Array(HISTORY_LEN).fill(0));
  const dragRef = useRef<{
    pointerId: number;
    startX: number;
    startY: number;
    offsetX: number;
    offsetY: number;
    undocked: boolean;
  } | null>(null);

  // Polling loop (busy-guarded, 1.2s abort like the legacy page).
  useEffect(() => {
    let cancelled = false;
    let busy = false;
    const tick = async () => {
      if (busy || cancelled) return;
      busy = true;
      const ctrl = new AbortController();
      const tid = window.setTimeout(() => ctrl.abort(), 1200);
      try {
        const d = await getSysMetrics(ctrl.signal);
        if (cancelled) return;
        setMetrics(d);
        cpuHistRef.current.push(Number(d.cpu_pct || 0));
        cpuHistRef.current.shift();
        gpuHistRef.current.push(Number(d.gpu_pct || 0));
        gpuHistRef.current.shift();
      } catch {
        // Keep the heartbeat scrolling with the last known values.
        cpuHistRef.current.push(cpuHistRef.current[cpuHistRef.current.length - 1] || 0);
        cpuHistRef.current.shift();
        gpuHistRef.current.push(gpuHistRef.current[gpuHistRef.current.length - 1] || 0);
        gpuHistRef.current.shift();
      } finally {
        window.clearTimeout(tid);
        drawHeartbeat(cpuCanvasRef.current, cpuHistRef.current, "#38bdf8", "rgba(56,189,248,0.8)");
        drawHeartbeat(gpuCanvasRef.current, gpuHistRef.current, "#34d399", "rgba(52,211,153,0.8)");
        drawHeartbeat(miniCanvasRef.current, cpuHistRef.current, "#38bdf8", "rgba(56,189,248,0.7)");
        busy = false;
      }
    };
    void tick();
    const id = window.setInterval(() => void tick(), 1500);
    return () => {
      cancelled = true;
      window.clearInterval(id);
    };
  }, []);

  // Drag: docked -> floating once the pointer travels; floating drags live.
  // Position persists on drop only when floating.
  useEffect(() => {
    const onMove = (e: PointerEvent) => {
      const drag = dragRef.current;
      if (!drag || e.pointerId !== drag.pointerId) return;
      const el = rootRef.current;
      if (!el) return;
      const dx = e.clientX - drag.startX;
      const dy = e.clientY - drag.startY;
      if (!drag.undocked) {
        if (Math.abs(dx) < 5 && Math.abs(dy) < 5) return;
        drag.undocked = true;
      }
      const w = el.offsetWidth || 240;
      const h = el.offsetHeight || 120;
      setFloatPos({
        left: Math.max(0, Math.min(window.innerWidth - w, e.clientX - drag.offsetX)),
        top: Math.max(0, Math.min(window.innerHeight - h, e.clientY - drag.offsetY)),
      });
    };
    const onUp = (e: PointerEvent) => {
      const drag = dragRef.current;
      if (!drag || e.pointerId !== drag.pointerId) return;
      dragRef.current = null;
      const el = rootRef.current;
      if (el) el.style.cursor = "";
      if (drag.undocked) {
        setFloatPos((p) => {
          if (p) {
            try {
              localStorage.setItem(FLOAT_KEY, JSON.stringify(p));
            } catch {
              // storage unavailable; position just won't persist
            }
          }
          return p;
        });
      }
    };
    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerup", onUp);
    return () => {
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", onUp);
    };
  }, []);

  function onPointerDown(e: React.PointerEvent) {
    if (e.button !== 0) return;
    if ((e.target as HTMLElement).closest("[data-syshud-nodrag]")) return;
    const el = rootRef.current;
    if (!el) return;
    const rect = el.getBoundingClientRect();
    dragRef.current = {
      pointerId: e.pointerId,
      startX: e.clientX,
      startY: e.clientY,
      offsetX: e.clientX - rect.left,
      offsetY: e.clientY - rect.top,
      undocked: floatPos !== null,
    };
    el.style.cursor = "grabbing";
  }

  function dock() {
    dragRef.current = null;
    setFloatPos(null);
    try {
      localStorage.removeItem(FLOAT_KEY);
    } catch {
      // ignore
    }
  }

  const cpuVal = metrics ? Number(metrics.cpu_pct || 0) : null;
  const gpuVal = metrics ? Number(metrics.gpu_pct || 0) : null;
  const cpuTxt = cpuVal != null ? `${cpuVal.toFixed(1)}%` : `${SIMPLIFIED}%`;
  const gpuTxt = gpuVal != null ? `${gpuVal.toFixed(1)}%` : `${SIMPLIFIED}%`;
  const ramTxt = metrics
    ? `${Number(metrics.ram_used_gb || 0).toFixed(1)}/${Number(metrics.ram_total_gb || 0).toFixed(0)}G`
    : "--";
  const vramTxt = metrics
    ? `${Number(metrics.vram_used_gb || 0).toFixed(1)}/${Number(metrics.vram_total_gb || 0).toFixed(0)}G`
    : "--";
  const heat = (v: number | null) => (v != null && v >= 90 ? " crit" : v != null && v >= 75 ? " hot" : "");

  if (floatPos === null) {
    return (
      <div
        ref={rootRef}
        className="sys-hud-inline"
        onPointerDown={onPointerDown}
        title="System metrics — drag to undock into a floating HUD"
        aria-label={`CPU ${cpuTxt}, GPU ${gpuTxt}`}
      >
        <span className={`sys-hud-metric cpu${heat(cpuVal)}`}>
          <CpuIcon />
          <b>{cpuTxt}</b>
        </span>
        <canvas ref={miniCanvasRef} className="sys-hud-mini" width={104} height={20} aria-hidden="true" />
        <span className={`sys-hud-metric gpu${heat(gpuVal)}`}>
          <GpuIcon />
          <b>{gpuTxt}</b>
        </span>
        <span className="sys-hud-mem" title="RAM used/total">
          {ramTxt}
        </span>
        <span className="sys-hud-mem" title="VRAM used/total">
          {vramTxt}
        </span>
      </div>
    );
  }

  return (
    <div
      ref={rootRef}
      className="sys-hud"
      style={{ left: floatPos.left, top: floatPos.top }}
      onPointerDown={onPointerDown}
      title="System metrics (drag to move)"
    >
      <button
        type="button"
        className="sys-hud-dock"
        data-syshud-nodrag
        onClick={dock}
        title="Dock next to the LIVE badge"
        aria-label="Dock metrics in header"
      >
        ⤢
      </button>
      <div className="sys-hud-row">
        <span className={`sys-hud-label-ico cpu${heat(cpuVal)}`}>
          <CpuIcon />
        </span>
        <span className={`sys-hud-cpu${heat(cpuVal)}`}>{cpuTxt}</span>
        <span className="sys-hud-sub">RAM {ramTxt}</span>
      </div>
      <canvas ref={cpuCanvasRef} className="sys-hud-canvas" width={214} height={32} />
      <div className="sys-hud-row" style={{ marginTop: 8 }}>
        <span className={`sys-hud-label-ico gpu${heat(gpuVal)}`}>
          <GpuIcon />
        </span>
        <span className={`sys-hud-gpu${heat(gpuVal)}`}>{gpuTxt}</span>
        <span className="sys-hud-sub">VRAM {vramTxt}</span>
      </div>
      <canvas ref={gpuCanvasRef} className="sys-hud-canvas" width={214} height={32} />
    </div>
  );
}
