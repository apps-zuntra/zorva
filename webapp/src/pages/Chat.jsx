import React, { useEffect, useRef, useState } from "react";
import { api } from "../api.js";
import { Citations, chatError } from "../components/notes/AskBox.jsx";
import "../components/notes/notes.css";

const SUGGESTIONS = ["What did we decide this week?", "Open action items", "Summarize my last meeting"];

export default function Chat() {
  const [q, setQ] = useState("");
  const [msgs, setMsgs] = useState([]);
  const [busy, setBusy] = useState(false);
  const endRef = useRef(null);
  useEffect(() => { endRef.current?.scrollIntoView?.({ block: "end" }); }, [msgs, busy]);

  const ask = async (text) => {
    const question = text.trim();
    if (!question || busy) return;
    setQ(""); setBusy(true);
    setMsgs((m) => [...m, { role: "user", text: question }]);
    try {
      const r = await api.post("/chat", { question });
      setMsgs((m) => [...m, { role: "assistant", text: r.answer || "", citations: r.citations }]);
    } catch (e) {
      setMsgs((m) => [...m, { role: "error", text: chatError(e) }]);
    } finally { setBusy(false); }
  };

  return (
    <div className="doc">
      <h1 className="doc-title">Ask your notes</h1>
      <p className="page-sub">Answers come from your meetings, with the quotes they were drawn from.</p>
      <div className="msg-list" aria-live="polite">
        {msgs.map((m, i) => m.role === "user" ? <div key={i} className="msg-user">{m.text}</div>
          : m.role === "error" ? <div key={i} className="alert" role="alert">{m.text}</div>
          : <div key={i} className="ans-panel msg-assistant"><div className="answer">{m.text}</div><Citations citations={m.citations} /></div>)}
        {busy && <p className="muted small">Thinking...</p>}
        <div ref={endRef} />
      </div>
      <form className={`ask-box${msgs.length ? "" : " ask-box-empty"}`} onSubmit={(e) => { e.preventDefault(); ask(q); }}>
        <input aria-label="Ask your notes" placeholder="Ask anything about your meetings..." value={q} onChange={(e) => setQ(e.target.value)} />
        <button type="submit" className="btn btn-primary" disabled={busy || !q.trim()}>Ask</button>
      </form>
      {msgs.length === 0 && (
        <div className="suggest">
          {SUGGESTIONS.map((s) => <button type="button" key={s} onClick={() => ask(s)}>{s}</button>)}
        </div>
      )}
    </div>
  );
}
