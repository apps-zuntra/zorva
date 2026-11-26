import React, { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../../api.js";
import "./notes.css";

export function Citations({ citations }) {
  if (!citations?.length) return null;
  return (
    <div className="cites">
      {citations.map((c, i) => (
        <Link key={i} className="cite" to={`/notes/${c.meeting_id}`}>
          <b>{c.title || "Untitled note"}</b>
          {c.quote && <span>"{c.quote}"</span>}
        </Link>
      ))}
    </div>
  );
}

export function chatError(e) {
  return e?.status === 503
    ? "The AI assistant is unavailable right now. Your notes are safe; please try again in a bit."
    : e?.message || "Something went wrong. Please try again.";
}

// Small ask-this-folder form (single answer).
export default function AskBox({ folderId }) {
  const [q, setQ] = useState("");
  const [busy, setBusy] = useState(false);
  const [res, setRes] = useState(null);
  const [err, setErr] = useState("");
  const submit = async (e) => {
    e.preventDefault();
    const question = q.trim();
    if (!question || busy) return;
    setBusy(true); setErr(""); setRes(null);
    try { setRes(await api.post("/chat", { question, folder_id: folderId })); }
    catch (x) { setErr(chatError(x)); }
    finally { setBusy(false); }
  };
  return (
    <section style={{ marginTop: 40 }} aria-label="Folder chat">
      <form className="ask-box" onSubmit={submit}>
        <input aria-label="Ask this folder" placeholder="Ask this folder..." value={q} onChange={(e) => setQ(e.target.value)} />
        <button type="submit" className="btn btn-primary" disabled={busy || !q.trim()}>{busy ? "Asking..." : "Ask"}</button>
      </form>
      <div aria-live="polite">
        {err && <div className="alert" role="alert" style={{ marginTop: 12 }}>{err}</div>}
        {res && <div className="ans-panel"><div className="answer">{res.answer}</div><Citations citations={res.citations} /></div>}
      </div>
    </section>
  );
}
