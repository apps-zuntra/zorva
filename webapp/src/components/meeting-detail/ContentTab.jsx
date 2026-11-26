import React, { useCallback, useEffect, useState } from "react";
import { api } from "../../api.js";
import Markdown from "./Markdown.jsx";

// Lazily fetches /meetings/{id}/{kind} and renders it. `field` is the response key.
export default function ContentTab({ meetingId, kind, field, markdown, refreshKey }) {
  const [state, setState] = useState({ loading: true, text: null, error: null });
  const [copied, setCopied] = useState(false);

  const load = useCallback(async () => {
    setState({ loading: true, text: null, error: null });
    try {
      const d = await api.get(`/meetings/${meetingId}/${kind}`);
      setState({ loading: false, text: d && d.available ? d[field] : null, error: null });
    } catch (e) {
      if (e.status === 404) setState({ loading: false, text: null, error: null });
      else setState({ loading: false, text: null, error: e.message || "Failed to load" });
    }
  }, [meetingId, kind, field]);

  useEffect(() => { load(); }, [load, refreshKey]);

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(state.text);
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch { /* clipboard unavailable */ }
  };

  if (state.loading) return <p className="muted" role="status">Loading {kind}…</p>;
  if (state.error) {
    return (
      <div className="alert" role="alert">
        {state.error} <button className="btn btn-sm" onClick={load}>Retry</button>
      </div>
    );
  }
  if (!state.text) {
    return <p className="muted">The {kind} is not ready yet. It appears once the meeting has been processed.</p>;
  }
  return (
    <div>
      <div className="md-actions">
        <button className="btn btn-sm" onClick={copy} aria-live="polite">{copied ? "Copied" : "Copy"}</button>
      </div>
      {markdown ? <Markdown text={state.text} /> : <pre className="md-pre">{state.text}</pre>}
    </div>
  );
}
