import { useEffect, useRef, useState } from "react";

import { formatDuration } from "../hooks/usePolling";
import type { Asset, AssetBible } from "../types";
import { GalleryPager } from "./GalleryPager";
import { Lightbox } from "./Lightbox";

interface Props {
  bible: AssetBible | null;
  onApprove: (assetId: string) => void;
  onRegen: (assetId: string, note: string) => void;
}

function latestImage(asset: Asset) {
  const imgs = (asset.artefacts || []).filter((x) => x.kind === "image");
  return imgs.length ? imgs[imgs.length - 1] : null;
}

function isRendered(asset: Asset): boolean {
  const imgs = (asset.artefacts || []).filter(
    (x) => x.kind === "image" && !x.is_placeholder && (x.uri || ""),
  );
  const url = imgs.length ? imgs[imgs.length - 1].uri : asset.image_url || "";
  const st = (asset.status || "").toLowerCase();
  return Boolean(url) && !["failed", "pending", "not_rendered"].includes(st);
}

function AssetCard({
  asset,
  onApprove,
  onRegen,
  onOpen,
  enterDelayMs = 0,
}: {
  asset: Asset;
  onApprove: (assetId: string) => void;
  onRegen: (assetId: string, note: string) => void;
  onOpen?: () => void;
  enterDelayMs?: number;
}) {
  const [note, setNote] = useState(asset.reviewer_note || "");
  const id = asset.identity?.asset_id || "";
  const name = asset.identity?.canonical_name || id;
  const cat = asset.identity?.category || "generic";
  const dom = asset.identity?.domain || "";
  const latestImg = latestImage(asset);
  const imgUrl = latestImg?.uri || asset.image_url || "";
  const isPlaceholder = Boolean(latestImg?.is_placeholder);
  const modelInfo = latestImg
    ? `${latestImg.adapter_name || ""} (${latestImg.model_id || ""})`
    : "no render";
  const elapsedMs = latestImg?.generation_metadata?.elapsed_ms;
  const renderTime = typeof elapsedMs === "number" ? formatDuration(elapsedMs) : null;

  const evById: Record<string, Asset["evidence"] extends (infer E)[] | undefined ? E : never> = {};
  (asset.evidence || []).forEach((ev) => {
    if (ev.source_id) evById[ev.source_id] = ev;
  });
  const propLines = (asset.properties || [])
    .filter(
      (pr) =>
        (pr.evidence_refs && pr.evidence_refs.length) ||
        pr.resolution_note ||
        pr.provenance !== "estimated",
    )
    .map((pr) => {
      const srcs = (pr.evidence_refs || [])
        .map((rid) => {
          const ev = evById[rid];
          return ev
            ? `${ev.uri} [${ev.authority || "unverified"}${ev.source_hash ? `, sha ${String(ev.source_hash).slice(0, 8)}` : ""}]`
            : rid;
        })
        .join("; ");
      return (
        <div key={pr.property_id || pr.name}>
          • {pr.name} = <b>{`${pr.value ?? "—"}${pr.unit ? ` ${pr.unit}` : ""}`}</b> (
          {pr.provenance || "estimated"}, conf{" "}
          {typeof pr.confidence === "number" ? pr.confidence.toFixed(2) : "—"})
          {srcs ? ` ← ${srcs}` : ""}
          {pr.resolution_note ? <span className="evidence-conflict">⚠ {pr.resolution_note}</span> : ""}
        </div>
      );
    });

  return (
    <div
      className={`asset-card card-enter${asset.status === "approved" ? " approved" : ""}`}
      style={{ animationDelay: `${enterDelayMs}ms` }}
    >
      {imgUrl ? (
        <img
          src={`${imgUrl}?rev=${asset.revision ?? 1}`}
          alt={name}
          loading="lazy"
          className="zoomable"
          title="Click to enlarge"
          onClick={onOpen}
        />
      ) : (
        <div className="asset-noimg">Not rendered yet</div>
      )}
      <div className="asset-meta">
        <b>
          {id} · {name}
        </b>
        <br />
        <span className="asset-domcat">
          {dom} / {cat}
        </span>{" "}
        · Status: <b>{asset.status}</b> (rev {asset.revision})
        <div className="asset-backend">
          Backend: {modelInfo}
          {renderTime ? (
            <>
              {" "}
              · <span className="asset-time">Time: {renderTime}</span>
            </>
          ) : null}
          {isPlaceholder ? <b className="asset-placeholder"> [PLACEHOLDER]</b> : null}
        </div>
        <div className="asset-gates">
          {(asset.validation_reports || []).map((r) => (
            <span key={r.gate} className={r.passed ? "gate-ok" : "gate-fail"}>
              {r.gate}:{r.passed ? "OK" : "FAIL"}
            </span>
          ))}
        </div>
        {asset.reviewer_note ? (
          <div className="asset-note">{asset.reviewer_note}</div>
        ) : null}
        {propLines.length ? (
          <div className="asset-evidence">
            <b>Evidence</b>
            {propLines}
          </div>
        ) : null}
      </div>
      <div className="asset-actions">
        <input
          aria-label={`Tweak note for ${id}`}
          placeholder="Tweak note for regen..."
          value={note}
          onChange={(e) => setNote(e.target.value)}
        />
        <button className="btn-secondary" onClick={() => onRegen(id, note)}>
          Regen
        </button>
        <button className="btn-approve" onClick={() => onApprove(id)}>
          Approve
        </button>
      </div>
    </div>
  );
}

/**
 * Phase 1 Asset Bible panel: phase badge (+ total render time), asset grid
 * with gate chips, per-property evidence/provenance/conflict rendering, and
 * per-asset note/regen/approve actions. Ported from the legacy renderAssets.
 */
export function AssetBiblePanel({ bible, onApprove, onRegen }: Props) {
  const [lightboxIndex, setLightboxIndex] = useState<number | null>(null);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(8);
  const wrapRef = useRef<HTMLDivElement | null>(null);

  const renderedAll: Asset[] = (bible?.assets || []).filter(isRendered);
  const totalPages = Math.max(1, Math.ceil(renderedAll.length / pageSize));
  useEffect(() => {
    if (page > totalPages) setPage(totalPages);
  }, [page, totalPages]);
  // A new bible (new run or fresh extraction) starts back at page 1.
  useEffect(() => {
    setPage(1);
  }, [bible?.run_id, bible?.assets?.length]);

  function goToPage(next: number) {
    setPage(Math.min(Math.max(1, next), totalPages));
    wrapRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  if (!bible || !bible.assets || !bible.assets.length) {
    return (
      <div className="phase-box">
        <div className="phase-header">
          <h2>Phase 1: Master Reference Sheets &amp; HITL Approval Gate</h2>
          <span className="badge">No Asset Bible</span>
        </div>
        <div className="assets-grid">
          <div className="muted-note">
            Click <b>Phase 1: Extract &amp; Generate Master Sheets</b> to build the Asset Bible for
            this Run ID.
          </div>
        </div>
      </div>
    );
  }

  const st = bible.phase_status || "draft";
  const approved = st === "approved";
  const totalMs = (bible.assets || []).reduce((acc, a) => {
    const last = latestImage(a);
    const ms = last?.generation_metadata?.elapsed_ms;
    return acc + (typeof ms === "number" ? ms : 0);
  }, 0);
  const badgeText =
    (approved ? "Approved (Phase 2 Ready)" : "Awaiting HITL Approval") +
    (totalMs > 0 ? ` · Total: ${formatDuration(totalMs)}` : "");

  const rendered = renderedAll.slice((page - 1) * pageSize, page * pageSize);

  return (
    <div className="phase-box gallery-wrap" ref={wrapRef}>
      <div className="phase-header">
        <h2>Phase 1: Master Reference Sheets &amp; HITL Approval Gate</h2>
        <span className={`badge ${approved ? "live" : "warn"}`}>{badgeText}</span>
      </div>
      {renderedAll.length ? (
        <>
          <div className="assets-grid" key={`${page}-${pageSize}`}>
            {rendered.map((a, i) => (
              <AssetCard
                key={a.identity?.asset_id}
                asset={a}
                onApprove={onApprove}
                onRegen={onRegen}
                onOpen={() => setLightboxIndex((page - 1) * pageSize + i)}
                enterDelayMs={i * 70}
              />
            ))}
          </div>
          <GalleryPager
            page={page}
            totalPages={totalPages}
            totalItems={renderedAll.length}
            pageSize={pageSize}
            itemLabel="master sheets"
            onPage={goToPage}
            onPageSize={(size) => {
              setPageSize(size);
              setPage(1);
            }}
          />
        </>
      ) : (
        <div className="assets-grid">
          <div className="muted-note">
            Waiting for ComfyUI to finish rendering master sheets ({bible.assets.length} extracted)…
          </div>
        </div>
      )}
      {lightboxIndex != null && renderedAll.length ? (
        <Lightbox
          images={renderedAll.map((a) => {
            const li = latestImage(a);
            const url = li?.uri || a.image_url || "";
            const nm = a.identity?.canonical_name || a.identity?.asset_id || "master sheet";
            return {
              src: `${url}?rev=${a.revision ?? 1}`,
              caption: `${a.identity?.asset_id || ""} · ${nm} · rev ${a.revision ?? 1} · ${a.status || ""}`,
            };
          })}
          index={Math.min(lightboxIndex, renderedAll.length - 1)}
          onClose={() => setLightboxIndex(null)}
          onIndex={setLightboxIndex}
        />
      ) : null}
    </div>
  );
}
