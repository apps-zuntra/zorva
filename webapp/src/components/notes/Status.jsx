import React from "react";

export function LoadError({ message, onRetry }) {
  return (
    <div className="alert" role="alert" aria-live="assertive">
      <span>{/^\d{3}\b|HTTP|Failed to fetch/i.test(message || "") ? "We could not load your notes. Check your connection and try again." : message}</span>{" "}
      <button type="button" className="btn btn-ghost btn-sm" onClick={onRetry}>Retry</button>
    </div>
  );
}
export const Loading = () => <p className="muted" role="status" aria-live="polite">Loading...</p>;
