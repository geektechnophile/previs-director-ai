import type { ReactNode } from "react";

interface PanelCardProps {
  icon: string;
  title: string;
  description?: string;
  actions?: ReactNode;
  children: ReactNode;
}

/**
 * Enterprise panel card: consistent header (icon chip, title, one-line
 * description, optional right-aligned actions) over a bordered surface.
 * Used for the Inputs and Metrics destinations so every page follows the
 * same representation standard.
 */
export function PanelCard({ icon, title, description, actions, children }: PanelCardProps) {
  return (
    <section className="panel-card">
      <header className="panel-head">
        <span className="panel-icon" aria-hidden="true">
          {icon}
        </span>
        <span className="panel-head-text">
          <span className="panel-title">{title}</span>
          {description ? <span className="panel-desc">{description}</span> : null}
        </span>
        {actions ? <span className="panel-actions-head">{actions}</span> : null}
      </header>
      <div className="panel-body">{children}</div>
    </section>
  );
}

interface EmptyStateProps {
  icon: string;
  title: string;
  message: string;
  actionLabel?: string;
  onAction?: () => void;
}

/**
 * Guided empty state for destinations with no content yet — explains what
 * will appear here and offers a one-click jump to the Inputs destination
 * where the run is started.
 */
export function EmptyState({ icon, title, message, actionLabel, onAction }: EmptyStateProps) {
  return (
    <div className="empty-state">
      <span className="empty-icon" aria-hidden="true">
        {icon}
      </span>
      <h3>{title}</h3>
      <p>{message}</p>
      {actionLabel && onAction ? (
        <button type="button" className="btn-primary" onClick={onAction}>
          {actionLabel}
        </button>
      ) : null}
    </div>
  );
}
