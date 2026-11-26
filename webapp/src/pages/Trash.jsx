import React, { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api.js";
import NoteList from "../components/notes/NoteList.jsx";
import { LoadError, Loading } from "../components/notes/Status.jsx";
import useMeetings from "../components/notes/useMeetings.js";
import "../components/notes/notes.css";

export default function Trash() {
  const { list, setList, error, reload } = useMeetings("/meetings?trashed=true", { poll: false });
  const [confirmId, setConfirmId] = useState(null);
  const [err, setErr] = useState("");

  const act = async (m, fn) => {
    setErr("");
    try { await fn(); setList((l) => l.filter((x) => x.id !== m.id)); setConfirmId(null); }
    catch (e) { setErr(e.message || "That did not work."); }
  };
  return (
    <div className="doc">
      <h1 className="doc-title">Trash</h1>
      <p className="muted notes-sub">Restore a note or delete it for good.</p>
      <div aria-live="assertive">{err && <div className="alert" role="alert" style={{ margin: "12px 0" }}>{err}</div>}</div>
      {error ? <LoadError message={error} onRetry={reload} />
        : list === null ? <Loading />
        : list.length === 0 ? <div className="empty"><p>Trash is empty. Notes you delete from Home show up here and can be restored.</p><Link className="btn btn-primary" to="/">Back to notes</Link></div>
        : (
          <NoteList meetings={list} grouped={false} renderActions={(m) => confirmId === m.id ? (
            <span className="inline-confirm">
              <span>Delete forever?</span>
              <button type="button" className="btn-text" onClick={() => act(m, () => api.del(`/meetings/${m.id}?permanent=true`))}>Delete</button>
              <button type="button" className="btn btn-ghost btn-sm" onClick={() => setConfirmId(null)}>Cancel</button>
            </span>
          ) : (
            <>
              <button type="button" className="icon-btn act-btn txt" onClick={() => act(m, () => api.post(`/meetings/${m.id}/restore`))}>Restore</button>
              <button type="button" className="btn-text" onClick={() => setConfirmId(m.id)}>Delete forever</button>
            </>
          )} />
        )}
    </div>
  );
}
