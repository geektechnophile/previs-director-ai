interface Props {
  page: number;
  totalPages: number;
  totalItems: number;
  pageSize: number;
  pageSizeOptions?: number[];
  itemLabel: string;
  onPage: (page: number) => void;
  onPageSize: (size: number) => void;
}

/** Page numbers to render: all when few, windowed with ellipses when many. */
function pageWindow(page: number, totalPages: number): (number | "…")[] {
  if (totalPages <= 7) return Array.from({ length: totalPages }, (_, i) => i + 1);
  const pages = new Set<number>([1, 2, totalPages - 1, totalPages, page - 1, page, page + 1]);
  const sorted = [...pages].filter((n) => n >= 1 && n <= totalPages).sort((a, b) => a - b);
  const out: (number | "…")[] = [];
  let prev = 0;
  for (const n of sorted) {
    if (prev && n - prev > 1) out.push("…");
    out.push(n);
    prev = n;
  }
  return out;
}

/**
 * Enterprise gallery pagination: "Showing X–Y of Z" summary, page-size
 * selector, and First / Prev / numbered / Next / Last navigation with
 * proper disabled states. Rendered below image grids so long frame or
 * master-sheet lists page smoothly instead of stretching the panel.
 */
export function GalleryPager({
  page,
  totalPages,
  totalItems,
  pageSize,
  pageSizeOptions = [4, 8, 12, 24],
  itemLabel,
  onPage,
  onPageSize,
}: Props) {
  if (totalItems === 0) return null;
  const from = (page - 1) * pageSize + 1;
  const to = Math.min(totalItems, page * pageSize);
  const windowPages = pageWindow(page, totalPages);

  const btn = (label: string, target: number, opts?: { disabled?: boolean; active?: boolean; ariaLabel?: string }) => (
    <button
      key={label}
      type="button"
      className={`pager-btn${opts?.active ? " active" : ""}`}
      disabled={opts?.disabled}
      aria-label={opts?.ariaLabel ?? label}
      aria-current={opts?.active ? "page" : undefined}
      onClick={() => onPage(target)}
    >
      {label}
    </button>
  );

  return (
    <nav className="gallery-pager" aria-label={`${itemLabel} pagination`}>
      <span className="pager-summary">
        Showing <b>{from}–{to}</b> of <b>{totalItems}</b> {itemLabel}
      </span>
      <span className="pager-controls">
        {btn("«", 1, { disabled: page <= 1, ariaLabel: "First page" })}
        {btn("‹ Prev", page - 1, { disabled: page <= 1, ariaLabel: "Previous page" })}
        {windowPages.map((p, i) =>
          p === "…" ? (
            <span key={`gap-${i}`} className="pager-gap" aria-hidden="true">
              …
            </span>
          ) : (
            btn(String(p), p, { active: p === page, ariaLabel: `Page ${p}` })
          ),
        )}
        {btn("Next ›", page + 1, { disabled: page >= totalPages, ariaLabel: "Next page" })}
        {btn("»", totalPages, { disabled: page >= totalPages, ariaLabel: "Last page" })}
      </span>
      <label className="pager-size">
        Per page
        <select
          aria-label="Items per page"
          value={pageSize}
          onChange={(e) => onPageSize(Number(e.target.value))}
        >
          {pageSizeOptions.map((n) => (
            <option key={n} value={n}>
              {n}
            </option>
          ))}
        </select>
      </label>
    </nav>
  );
}
