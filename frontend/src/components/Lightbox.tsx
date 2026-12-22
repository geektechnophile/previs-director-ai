import { useEffect } from "react";

export interface LightboxImage {
  src: string;
  caption?: string;
}

interface Props {
  images: LightboxImage[];
  index: number;
  onClose: () => void;
  onIndex: (index: number) => void;
}

/**
 * macOS Photos-style image viewer: click a thumbnail and the image pops
 * into a full-screen blurred backdrop with a spring scale-in; ←/→ (or the
 * chevrons) walk the whole gallery, Esc or a backdrop click dismisses.
 */
export function Lightbox({ images, index, onClose, onIndex }: Props) {
  const current = images[index];

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
      else if (e.key === "ArrowRight") onIndex((index + 1) % images.length);
      else if (e.key === "ArrowLeft") onIndex((index - 1 + images.length) % images.length);
    };
    document.addEventListener("keydown", onKey);
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      document.removeEventListener("keydown", onKey);
      document.body.style.overflow = prevOverflow;
    };
  }, [index, images.length, onClose, onIndex]);

  if (!current) return null;

  return (
    <div
      className="lightbox"
      role="dialog"
      aria-modal="true"
      aria-label={current.caption || "Image viewer"}
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <button type="button" className="lightbox-close" onClick={onClose} aria-label="Close viewer">
        ✕
      </button>
      {images.length > 1 ? (
        <>
          <button
            type="button"
            className="lightbox-nav prev"
            aria-label="Previous image"
            onClick={() => onIndex((index - 1 + images.length) % images.length)}
          >
            ‹
          </button>
          <button
            type="button"
            className="lightbox-nav next"
            aria-label="Next image"
            onClick={() => onIndex((index + 1) % images.length)}
          >
            ›
          </button>
        </>
      ) : null}
      <figure className="lightbox-fig">
        <img key={current.src} src={current.src} alt={current.caption || ""} className="lightbox-img" />
        <figcaption className="lightbox-cap">
          {current.caption ? <span>{current.caption}</span> : null}
          {images.length > 1 ? (
            <span className="lightbox-count">
              {index + 1} / {images.length}
            </span>
          ) : null}
        </figcaption>
      </figure>
    </div>
  );
}
