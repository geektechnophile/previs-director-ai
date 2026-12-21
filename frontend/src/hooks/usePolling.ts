import { useEffect, useRef } from "react";

/**
 * Polls `fn` every `intervalMs` while `enabled` is true. Overlapping calls
 * are skipped (the previous invocation must settle first), mirroring the
 * legacy page's busy-guarded setInterval loops.
 */
export function usePolling(
  fn: () => Promise<void> | void,
  intervalMs: number,
  enabled: boolean,
): void {
  const fnRef = useRef(fn);
  fnRef.current = fn;

  useEffect(() => {
    if (!enabled) return;
    let cancelled = false;
    let busy = false;
    const tick = async () => {
      if (busy || cancelled) return;
      busy = true;
      try {
        await fnRef.current();
      } catch {
        // Polling loops surface errors through their own handlers where
        // relevant; a failed tick must never kill the interval.
      } finally {
        busy = false;
      }
    };
    void tick();
    const id = window.setInterval(() => void tick(), intervalMs);
    return () => {
      cancelled = true;
      window.clearInterval(id);
    };
  }, [intervalMs, enabled]);
}

/** Formats a millisecond duration the way the legacy page did ("1m 2.3s" / "4.5s"). */
export function formatDuration(ms: number): string {
  if (ms >= 60000) {
    return `${Math.floor(ms / 60000)}m ${((ms % 60000) / 1000).toFixed(1)}s`;
  }
  return `${(ms / 1000).toFixed(1)}s`;
}
