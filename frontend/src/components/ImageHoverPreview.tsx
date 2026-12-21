import { useEffect, useState } from "react";

/**
 * Full-screen preview shown while hovering any content image (legacy
 * parity). Ignores the preview image itself and inline SVG data URIs.
 */
export function ImageHoverPreview() {
  const [src, setSrc] = useState<string | null>(null);

  useEffect(() => {
    const onOver = (e: MouseEvent) => {
      const t = e.target as HTMLElement | null;
      const img = t && typeof t.closest === "function" ? t.closest("img") : null;
      if (!img || img.id === "imgHoverTarget") return;
      const s = img.currentSrc || img.getAttribute("src");
      if (!s || s.startsWith("data:image/svg")) return;
      setSrc(s);
    };
    const onOut = (e: MouseEvent) => {
      const t = e.target as HTMLElement | null;
      const img = t && typeof t.closest === "function" ? t.closest("img") : null;
      if (!img || img.id === "imgHoverTarget") return;
      setSrc(null);
    };
    document.addEventListener("mouseover", onOver);
    document.addEventListener("mouseout", onOut);
    return () => {
      document.removeEventListener("mouseover", onOver);
      document.removeEventListener("mouseout", onOut);
    };
  }, []);

  return (
    <div id="imgHoverModal" className={src ? "visible" : undefined}>
      <img id="imgHoverTarget" src={src || ""} alt="Preview" />
    </div>
  );
}
