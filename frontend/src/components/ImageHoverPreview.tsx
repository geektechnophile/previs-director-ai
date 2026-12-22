import { useEffect, useRef, useState } from "react";

interface PreviewState {
  src: string;
  x: number;
  y: number;
}

/**
 * Small cursor-following thumbnail shown while hovering a content image
 * (clicking opens the full Lightbox viewer). Ignores the preview itself,
 * inline SVG data URIs, and anything inside the lightbox.
 */
export function ImageHoverPreview() {
  const [preview, setPreview] = useState<PreviewState | null>(null);
  const previewRef = useRef<PreviewState | null>(null);

  useEffect(() => {
    previewRef.current = preview;
  }, [preview]);

  useEffect(() => {
    const pick = (e: MouseEvent): string | null => {
      const t = e.target as HTMLElement | null;
      if (!t || typeof t.closest !== "function") return null;
      if (t.closest(".lightbox")) return null;
      const img = t.closest("img");
      if (!img || img.id === "imgHoverTarget") return null;
      const s = img.currentSrc || img.getAttribute("src");
      if (!s || s.startsWith("data:image/svg")) return null;
      return s;
    };
    const clampPos = (x: number, y: number) => ({
      x: Math.min(x + 18, window.innerWidth - 300),
      y: Math.min(y + 18, window.innerHeight - 220),
    });
    const onOver = (e: MouseEvent) => {
      const s = pick(e);
      if (!s) return;
      const { x, y } = clampPos(e.clientX, e.clientY);
      setPreview({ src: s, x, y });
    };
    const onMove = (e: MouseEvent) => {
      const cur = previewRef.current;
      if (!cur) return;
      if (!pick(e)) {
        setPreview(null);
        return;
      }
      const { x, y } = clampPos(e.clientX, e.clientY);
      if (Math.abs(x - cur.x) > 2 || Math.abs(y - cur.y) > 2) {
        setPreview({ ...cur, x, y });
      }
    };
    const onOut = (e: MouseEvent) => {
      const t = e.target as HTMLElement | null;
      const img = t && typeof t.closest === "function" ? t.closest("img") : null;
      if (!img || img.id === "imgHoverTarget") return;
      setPreview(null);
    };
    document.addEventListener("mouseover", onOver);
    document.addEventListener("mousemove", onMove);
    document.addEventListener("mouseout", onOut);
    return () => {
      document.removeEventListener("mouseover", onOver);
      document.removeEventListener("mousemove", onMove);
      document.removeEventListener("mouseout", onOut);
    };
  }, []);

  return (
    <div
      id="imgHoverModal"
      className={preview ? "visible" : undefined}
      style={preview ? { left: preview.x, top: preview.y } : undefined}
      aria-hidden="true"
    >
      <img id="imgHoverTarget" src={preview?.src || ""} alt="" />
    </div>
  );
}
