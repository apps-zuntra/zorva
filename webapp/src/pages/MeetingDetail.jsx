import React, { useCallback, useEffect, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api } from "../api.js";
import ContentTab from "../components/meeting-detail/ContentTab.jsx";
import StatusPanel, { isActive } from "../components/meeting-detail/StatusPanel.jsx";
import "./meeting-detail.css";

const TABS = [
  ["summary", "Summary", "summary", true],
  ["notes", "Notes", "notes", true],
  ["transcript", "Transcript", "transcript", false],
];
const FORMATS = [["markdown", "Markdown"], ["json", "JSON"], ["zip", "ZIP (all files)"]];
const badgeClass = (s) => (s === "COMPLETED" ? "ok" : s === "ERROR" ? "err" : isActive(s) ? "warn" : "");

export default function MeetingDetail() {
  const { id } = useParams();
  const [meeting, setMeeting] = useState(null);
  const [status, setStatus] = useState(null);
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(true);
  const [tab, setTab] = useState("summary");
  const [visited, setVisited] = useState({ summary: true });
  const [hasAudio, setHasAudio] = useState(false);
  const [busy, setBusy] = useState(null);
  const [actionErr, setActionErr] = useState(null);
  const [menu, setMenu] = useState(false);
  const [refreshKey, setRefreshKey] = useState(0);
  const menuRef = useRef(null);

  const load = useCallback(async () => {
    setLoading(true); setError(null);
    try {
      const m = await api.get(`/meetings/${id}`);
      setMeeting(m); setStatus({ status: m.status, error_message: m.error_message });
    } catch (e) {
      setError(e.status === 404 ? "Meeting not found." : e.message || "Failed to load meeting.");
    } finally { setLoading(false); }
  }, [id]);
  useEffect(() => { load(); }, [load]);

  // Poll status while in progress; stops on terminal state or unmount.
  const current = status?.status;
  useEffect(() => {
    if (!isActive(current)) return;
    let stop = false;
    const t = setInterval(async () => {
      try {
        const s = await api.get(`/meetings/${id}/status`);
        if (!stop) setStatus(s);
      } catch { /* transient; keep polling */ }
    }, 2000);
    return () => { stop = true; clearInterval(t); };
  }, [id, current]);

  // When processing finishes, refresh content and audio.
  useEffect(() => {
    if (current === "COMPLETED") { setRefreshKey((k) => k + 1); load(); }
  }, [current]); // eslint-disable-line

  useEffect(() => {
    if (!meeting) return;
    let off = false;
    fetch(`/meetings/${id}/audio`, { method: "HEAD", credentials: "include" })
      .then((r) => { if (!off) setHasAudio(r.ok); }).catch(() => {});
    return () => { off = true; };
  }, [id, meeting?.status, refreshKey]); // eslint-disable-line

  useEffect(() => {
    if (!menu) return;
    const h = (e) => { if (!menuRef.current?.contains(e.target)) setMenu(false); };
    const k = (e) => { if (e.key === "Escape") setMenu(false); };
    document.addEventListener("mousedown", h); document.addEventListener("keydown", k);
    return () => { document.removeEventListener("mousedown", h); document.removeEventListener("keydown", k); };
  }, [menu]);

  const act = async (name, path) => {
    setBusy(name); setActionErr(null);
    try {
      await api.post(path);
      const s = await api.get(`/meetings/${id}/status`);
      setStatus(s); setRefreshKey((k) => k + 1);
    } catch (e) { setActionErr(e.message || "Action failed"); }
    finally { setBusy(null); }
  };

  const openTab = (k) => { setTab(k); setVisited((v) => ({ ...v, [k]: true })); };
  const onTabKey = (e) => {
    const i = TABS.findIndex((t) => t[0] === tab);
    const n = e.key === "ArrowRight" ? i + 1 : e.key === "ArrowLeft" ? i - 1 : null;
    if (n === null) return;
    const next = TABS[(n + TABS.length) % TABS.length][0];
    openTab(next);
    document.getElementById(`tab-${next}`)?.focus();
  };

  if (loading && !meeting) return <p className="muted" role="status">Loading meeting…</p>;
  if (error) {
    return (
      <div>
        <Link className="md-back" to="/meetings">&larr; Back to meetings</Link>
        <div className="alert" role="alert" style={{ marginTop: 16 }}>
          {error} <button className="btn btn-sm" onClick={load}>Retry</button>
        </div>
      </div>
    );
  }

  const active = isActive(current);
  const created = meeting.created_at ? new Date(meeting.created_at).toLocaleString() : "";

  return (
    <div>
      <header className="md-head">
        <Link className="md-back" to="/meetings">&larr; Back to meetings</Link>
        <h1 className="page-title md-title">{meeting.meet_url}</h1>
        <div className="row" style={{ gap: 10, flexWrap: "wrap" }}>
          <span className={`badge ${badgeClass(current)}`}>{current}</span>
          <span className="muted">{String(meeting.platform || "").replace(/_/g, " ")}</span>
          {created && <span className="muted">Created {created}</span>}
        </div>
        <div className="md-bar">
          {active && (
            <button className="btn btn-danger" disabled={busy === "stop"} onClick={() => act("stop", `/meetings/${id}/stop`)}>
              {busy === "stop" ? "Stopping…" : "Stop bot"}
            </button>
          )}
          {current === "ERROR" && (
            <button className="btn" disabled={busy === "retry"} onClick={() => act("retry", `/meetings/${id}/retry-processing`)}>
              {busy === "retry" ? "Retrying…" : "Retry processing"}
            </button>
          )}
          <button className="btn" disabled={active || busy === "re"} onClick={() => act("re", `/meetings/${id}/reprocess?action=all`)}>
            {busy === "re" ? "Reprocessing…" : "Re-summarize"}
          </button>
          <div className="md-export" ref={menuRef}>
            <button className="btn" aria-haspopup="true" aria-expanded={menu} onClick={() => setMenu((v) => !v)}>Export ▾</button>
            {menu && (
              <div className="md-menu" role="menu">
                {FORMATS.map(([f, label]) => (
                  <a key={f} role="menuitem" href={`/meetings/${id}/export?format=${f}`} download onClick={() => setMenu(false)}>{label}</a>
                ))}
              </div>
            )}
          </div>
        </div>
        {actionErr && <div className="alert" role="alert" style={{ marginTop: 12 }}>{actionErr}</div>}
      </header>

      {(active || current === "ERROR" || current === "STOPPED") && (
        <StatusPanel status={current} error={status?.error_message} />
      )}

      {hasAudio && (
        <section className="card md-audio" aria-label="Audio recording">
          <h2 className="eyebrow">Recording</h2>
          <audio controls preload="none" src={`/meetings/${id}/audio`} />
        </section>
      )}

      <div className="tabs" role="tablist" aria-label="Meeting content" onKeyDown={onTabKey}>
        {TABS.map(([k, label]) => (
          <button key={k} id={`tab-${k}`} role="tab" aria-selected={tab === k} aria-controls={`panel-${k}`}
            tabIndex={tab === k ? 0 : -1} className={`tab${tab === k ? " active" : ""}`} onClick={() => openTab(k)}>
            {label}
          </button>
        ))}
      </div>
      {TABS.map(([k, , kind, md]) => visited[k] && (
        <div key={k} id={`panel-${k}`} role="tabpanel" aria-labelledby={`tab-${k}`} hidden={tab !== k} className="card">
          <ContentTab meetingId={id} kind={kind} field={kind} markdown={md} refreshKey={refreshKey} />
        </div>
      ))}
    </div>
  );
}
