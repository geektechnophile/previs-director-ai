import { useEffect, useRef, useState } from "react";

import { getSysMetrics } from "../api/client";
import type { SysMetrics } from "../types";

const HISTORY_LEN = 40;
const SIMPLIFIED = "-.-";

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

function loadSavedPosition(): { left: number; top: number } | null {
  try {
    const raw = localStorage.getItem("sysHudPos");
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

/**
 * Draggable CPU/GPU heartbeat HUD (fixed position, persisted to
 * localStorage), polling /studio/sys-metrics every 1.5s. Ported from the
 * legacy page's sysHud widget.
 */
export function SysHud() {
  const [pos, setPos] = useState<{ left: number; top: number }>(() => {
    const saved = loadSavedPosition();
    if (saved) {
      return {
        left: Math.max(0, Math.min(window.innerWidth - 60, saved.left)),
        top: Math.max(0, Math.min(window.innerHeight - 40, saved.top)),
      };
    }
    return { left: 12, top: 12 };
  });
  const [metrics, setMetrics] = useState<SysMetrics | null>(null);
  const hudRef = useRef<HTMLDivElement>(null);
  const cpuCanvasRef = useRef<HTMLCanvasElement>(null);
  const gpuCanvasRef = useRef<HTMLCanvasElement>(null);
  const cpuHistRef = useRef<number[]>(new Array(HISTORY_LEN).fill(0));
  const gpuHistRef = useRef<number[]>(new Array(HISTORY_LEN).fill(0));
  const dragRef = useRef<{ dragging: boolean; offsetX: number; offsetY: number }>({
    dragging: false,
    offsetX: 0,
    offsetY: 0,
  });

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

  // Drag handling (mouse + touch), position persisted on drop.
  useEffect(() => {
    const onStart = (clientX: number, clientY: number) => {
      const hud = hudRef.current;
      if (!hud) return;
      const rect = hud.getBoundingClientRect();
      dragRef.current = { dragging: true, offsetX: clientX - rect.left, offsetY: clientY - rect.top };
      hud.style.cursor = "grabbing";
    };
    const onMove = (clientX: number, clientY: number) => {
      const hud = hudRef.current;
      if (!hud || !dragRef.current.dragging) return;
      const maxLeft = window.innerWidth - hud.offsetWidth;
      const maxTop = window.innerHeight - hud.offsetHeight;
      setPos({
        left: Math.max(0, Math.min(maxLeft, clientX - dragRef.current.offsetX)),
        top: Math.max(0, Math.min(maxTop, clientY - dragRef.current.offsetY)),
      });
    };
    const onEnd = () => {
      const hud = hudRef.current;
      if (!hud || !dragRef.current.dragging) return;
      dragRef.current.dragging = false;
      hud.style.cursor = "grab";
      const rect = hud.getBoundingClientRect();
      try {
        localStorage.setItem("sysHudPos", JSON.stringify({ left: rect.left, top: rect.top }));
      } catch {
        // storage unavailable; position just won't persist
      }
    };
    const onMouseDown = (e: MouseEvent) => {
      if (e.button !== 0) return;
      onStart(e.clientX, e.clientY);
      e.preventDefault();
    };
    const onTouchStart = (e: TouchEvent) => {
      const t = e.touches[0];
      if (t) onStart(t.clientX, t.clientY);
    };
    const onTouchMove = (e: TouchEvent) => {
      const t = e.touches[0];
      if (t && dragRef.current.dragging) onMove(t.clientX, t.clientY);
    };
    const onMouseMove = (e: MouseEvent) => onMove(e.clientX, e.clientY);
    const hud = hudRef.current;
    hud?.addEventListener("mousedown", onMouseDown);
    hud?.addEventListener("touchstart", onTouchStart, { passive: true });
    hud?.addEventListener("touchmove", onTouchMove, { passive: true });
    window.addEventListener("mousemove", onMouseMove);
    window.addEventListener("mouseup", onEnd);
    window.addEventListener("touchend", onEnd);
    return () => {
      hud?.removeEventListener("mousedown", onMouseDown);
      hud?.removeEventListener("touchstart", onTouchStart);
      hud?.removeEventListener("touchmove", onTouchMove);
      window.removeEventListener("mousemove", onMouseMove);
      window.removeEventListener("mouseup", onEnd);
      window.removeEventListener("touchend", onEnd);
    };
  }, []);

  const cpu = metrics ? `${Number(metrics.cpu_pct || 0).toFixed(1)}%` : `${SIMPLIFIED}%`;
  const ram = metrics
    ? `RAM ${Number(metrics.ram_used_gb || 0).toFixed(1)}/${Number(metrics.ram_total_gb || 0).toFixed(0)}G`
    : "RAM --";
  const gpu = metrics ? `${Number(metrics.gpu_pct || 0).toFixed(1)}%` : `${SIMPLIFIED}%`;
  const vram = metrics
    ? `VRAM ${Number(metrics.vram_used_gb || 0).toFixed(1)}/${Number(metrics.vram_total_gb || 0).toFixed(0)}G`
    : "VRAM --";

  return (
    <div
      ref={hudRef}
      className="sys-hud"
      style={{ left: pos.left, top: pos.top }}
      title="System metrics (drag to move)"
    >
      <div className="sys-hud-row">
        <span className="sys-hud-label">CPU</span>
        <span className="sys-hud-cpu">{cpu}</span>
        <span className="sys-hud-sub">{ram}</span>
      </div>
      <canvas ref={cpuCanvasRef} className="sys-hud-canvas" width={214} height={32} />
      <div className="sys-hud-row" style={{ marginTop: 8 }}>
        <span className="sys-hud-label">GPU</span>
        <span className="sys-hud-gpu">{gpu}</span>
        <span className="sys-hud-sub">{vram}</span>
      </div>
      <canvas ref={gpuCanvasRef} className="sys-hud-canvas" width={214} height={32} />
    </div>
  );
}
