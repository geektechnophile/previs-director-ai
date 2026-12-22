import { useEffect, useMemo, useRef, useState } from "react";

import type { StepRecord, ToolOutput } from "../types";
import { GalleryPager } from "./GalleryPager";
import { Lightbox } from "./Lightbox";

interface Props {
  history: StepRecord[];
  onRegenShot: (shotId: string, note: string) => void;
  onApproveShot: (shotId: string) => void;
}

function FrameCard({
  frame,
  onRegenShot,
  onApproveShot,
  onOpen,
  enterDelayMs = 0,
}: {
  frame: ToolOutput;
  onRegenShot: (shotId: string, note: string) => void;
  onApproveShot: (shotId: string) => void;
  onOpen?: () => void;
  enterDelayMs?: number;
}) {
  const [note, setNote] = useState("");
  const shotId = frame.shot_id || "";
  const critic = frame.critic;
  const cam = frame.camera;
  const route = frame.camera_route;
  const continuityLabel =
    route?.reference_source === "previous_frame"
      ? `chained from previous frame${route.previous_frame_id ? ` (${route.previous_frame_id})` : ""}`
      : route?.reference_source === "master_sheet"
        ? "master-sheet reference"
        : route?.reference_source === "master_strip"
          ? "master-strip reference"
          : route?.reference_source
            ? "master reference"
            : null;
  return (
    <div className="frame-card card-enter" style={{ animationDelay: `${enterDelayMs}ms` }}>
      {frame.image_url ? (
        <img
          src={`${frame.image_url}?rev=${frame.revision ?? 1}`}
          alt={frame.frame_id}
          loading="lazy"
          className="zoomable"
          title="Click to enlarge"
          onClick={onOpen}
        />
      ) : null}
      <div className="frame-meta">
        <b>
          {frame.scene_id} / {frame.shot_id} / {frame.frame_id}
        </b>{" "}
        (rev {frame.revision})
        <br />
        Adapter: {String(frame.render_meta?.adapter || "local")} (
        {String(frame.render_meta?.model_id || "")})
        <br />
        {cam ? (
          <>
            📷 {cam.lens_mm ?? "—"}mm · {cam.framing || "—"} · {cam.movement || "—"} · h=
            {cam.camera_height_m ?? "—"}m · az {cam.azimuth_deg ?? "—"}° el{" "}
            {cam.elevation_deg ?? "—"}°
            <br />
          </>
        ) : null}
        Critic: {critic?.passed ? "PASS" : "FLAGGED"} ({critic?.score ?? "—"})
        {continuityLabel ? (
          <>
            <br />
            🔗 Continuity: {continuityLabel}
            {route?.denoise != null ? ` · denoise ${route.denoise}` : ""}
          </>
        ) : null}
        {critic?.defect_reason ? (
          <>
            <br />
            <span className="frame-defect">{String(critic.defect_reason)}</span>
          </>
        ) : null}
      </div>
      <div className="frame-actions">
        <input
          aria-label={`Regen note for ${shotId}`}
          placeholder="Note for regen..."
          value={note}
          onChange={(e) => setNote(e.target.value)}
        />
        <button className="btn-secondary" onClick={() => onRegenShot(shotId, note)}>
          Regen
        </button>
        <button className="btn-approve" onClick={() => onApproveShot(shotId)}>
          Approve
        </button>
      </div>
    </div>
  );
}

/**
 * Phase 2 storyboard frames: latest render per frame_id from the run
 * history, with the 📷 camera plan line and critic verdict. Includes
 * per-shot regen/approve actions (endpoints existed in the legacy page
 * but its frame cards never rendered the buttons).
 */
export function FramesGrid({ history, onRegenShot, onApproveShot }: Props) {
  const [lightboxIndex, setLightboxIndex] = useState<number | null>(null);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(8);
  const wrapRef = useRef<HTMLDivElement | null>(null);

  const frames = useMemo(() => {
    const byFrame: Record<string, ToolOutput> = {};
    (history || []).forEach((s) => {
      const out = s?.tool_output;
      if (out && out.frame_id && out.image_url) byFrame[out.frame_id] = out;
    });
    return Object.values(byFrame);
  }, [history]);

  const totalPages = Math.max(1, Math.ceil(frames.length / pageSize));
  useEffect(() => {
    if (page > totalPages) setPage(totalPages);
  }, [page, totalPages]);

  function goToPage(next: number) {
    setPage(Math.min(Math.max(1, next), totalPages));
    wrapRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  const pageFrames = frames.slice((page - 1) * pageSize, page * pageSize);

  return (
    <div ref={wrapRef} className="gallery-wrap">
      <div className="section-title">Phase 2: Generated Storyboard Frames</div>
      {frames.length ? (
        <>
          <div className="frames-grid" key={`${page}-${pageSize}`}>
            {pageFrames.map((f, i) => (
              <FrameCard
                key={f.frame_id}
                frame={f}
                onRegenShot={onRegenShot}
                onApproveShot={onApproveShot}
                onOpen={() => setLightboxIndex((page - 1) * pageSize + i)}
                enterDelayMs={i * 70}
              />
            ))}
          </div>
          <GalleryPager
            page={page}
            totalPages={totalPages}
            totalItems={frames.length}
            pageSize={pageSize}
            itemLabel="frames"
            onPage={goToPage}
            onPageSize={(size) => {
              setPageSize(size);
              setPage(1);
            }}
          />
        </>
      ) : (
        <div className="frames-grid">
          <div className="muted-note">No Phase 2 frames generated yet.</div>
        </div>
      )}
      {lightboxIndex != null && frames.length ? (
        <Lightbox
          images={frames.map((f) => ({
            src: `${f.image_url}?rev=${f.revision ?? 1}`,
            caption: `${f.scene_id} / ${f.shot_id} / ${f.frame_id} · rev ${f.revision ?? 1} · Critic ${
              f.critic?.passed ? "PASS" : "FLAGGED"
            } (${f.critic?.score ?? "—"})`,
          }))}
          index={Math.min(lightboxIndex, frames.length - 1)}
          onClose={() => setLightboxIndex(null)}
          onIndex={setLightboxIndex}
        />
      ) : null}
    </div>
  );
}
