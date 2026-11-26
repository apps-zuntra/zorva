import React, { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import NoteList from "../components/notes/NoteList.jsx";
import { LoadError, Loading } from "../components/notes/Status.jsx";
import useMeetings from "../components/notes/useMeetings.js";
import "../components/notes/notes.css";

function Results({ q }) {
  const { list, error, reload } = useMeetings(`/meetings?q=${encodeURIComponent(q)}`, { poll: false });
  if (error) return <LoadError message={error} onRetry={reload} />;
  if (list === null) return <Loading />;
  return (
    <>
      <p className="muted small" role="status" aria-live="polite" style={{ margin: "12px 0" }}>
        {list.length === 0 ? `No notes match "${q}". Try a shorter word, check the spelling, or search for a name instead.` : `${list.length} ${list.length === 1 ? "result" : "results"}`}
      </p>
      {list.length > 0 && <NoteList meetings={list} grouped={false} />}
    </>
  );
}

export default function Search() {
  const [params, setParams] = useSearchParams();
  const q = (params.get("q") || "").trim();
  const [text, setText] = useState(params.get("q") || "");
  useEffect(() => { setText(params.get("q") || ""); }, [params]);
  const submit = (e) => {
    e.preventDefault();
    const v = text.trim();
    setParams(v ? { q: v } : {});
  };
  return (
    <div className="doc">
      <h1 className="doc-title">Search</h1>
      <p className="page-sub" style={{ marginBottom: 12 }}>Find any note by its title, what you typed, or what was said.</p>
      <form onSubmit={submit} role="search" className="ask-box" style={{ marginTop: 12 }}>
        <input type="search" aria-label="Search notes" placeholder="Search titles, notes and transcripts" value={text} onChange={(e) => setText(e.target.value)} />
        <button type="submit" className="btn btn-primary">Search</button>
      </form>
      {q ? <Results key={q} q={q} /> : <div className="empty"><p>Type a word or phrase to search across all your notes, then press Enter.</p></div>}
    </div>
  );
}
