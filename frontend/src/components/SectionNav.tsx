import { useRef } from "react";

export interface SectionNavItem {
  id: string;
  label: string;
  icon: string;
  /** Optional count pill (e.g. number of generated images / log steps). */
  badge?: number | string;
  /** One-line explanation shown as the tab tooltip. */
  hint?: string;
}

interface Props {
  items: SectionNavItem[];
  value: string;
  onChange: (id: string) => void;
  ariaLabel: string;
  /** Accent gradient for the active tab. */
  accent?: "masters" | "storyboard";
}

/**
 * Enterprise section navigation: a sticky segmented tab bar with icon,
 * label and live count badge per destination. Only the selected panel is
 * rendered below it, so pages stay clean. Arrow-key navigation follows
 * the WAI-ARIA tabs pattern.
 */
export function SectionNav({ items, value, onChange, ariaLabel, accent }: Props) {
  const refs = useRef<Array<HTMLButtonElement | null>>([]);

  function onKeyDown(e: React.KeyboardEvent, index: number) {
    let next: number | null = null;
    if (e.key === "ArrowRight") next = (index + 1) % items.length;
    else if (e.key === "ArrowLeft") next = (index - 1 + items.length) % items.length;
    else if (e.key === "Home") next = 0;
    else if (e.key === "End") next = items.length - 1;
    if (next == null) return;
    e.preventDefault();
    onChange(items[next].id);
    refs.current[next]?.focus();
  }

  return (
    <nav
      className={`section-nav${accent ? ` nav-${accent}` : ""}`}
      role="tablist"
      aria-label={ariaLabel}
    >
      <div className="section-nav-inner">
        {items.map((item, i) => {
          const active = item.id === value;
          return (
            <button
              key={item.id}
              ref={(el) => {
                refs.current[i] = el;
              }}
              type="button"
              role="tab"
              id={`stab-${item.id}`}
              aria-selected={active}
              aria-controls={`spanel-${item.id}`}
              title={item.hint}
              className={`stab${active ? " active" : ""}`}
              onClick={() => onChange(item.id)}
              onKeyDown={(e) => onKeyDown(e, i)}
            >
              <span className="stab-icon" aria-hidden="true">
                {item.icon}
              </span>
              <span className="stab-label">{item.label}</span>
              {item.badge != null && item.badge !== "" ? (
                <span className="stab-badge">{item.badge}</span>
              ) : null}
            </button>
          );
        })}
      </div>
    </nav>
  );
}
