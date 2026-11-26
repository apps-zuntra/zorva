import React, { useEffect, useRef, useState } from "react";
import Markdown from "../meeting-detail/Markdown.jsx";

function Line({ line, onOpen }) {
  const [open, setOpen] = useState(false);
  const ref = useRef(null);
  useEffect(() => {
    if (!open) return;
    const k = (e) => { if (e.key === "Escape") { setOpen(false); ref.current?.querySelector("button")?.focus(); } };
    const d = (e) => { if (!ref.current?.contains(e.target)) setOpen(false); };
    document.addEventListener("keydown", k); document.addEventListener("mousedown", d);
    return () => { document.removeEventListener("keydown", k); document.removeEventListener("mousedown", d); };
  }, [open]);
  const quotes = line.quotes || [];
  const text = String(line.text || "");
  const h = text.match(/^#{1,6}\s+(.*)$/);
  if (h) return <li className="nt-hrow" role="presentation"><h3 className="nt-h"><span className="nt-hash" aria-hidden="true">#</span>{h[1]}</h3></li>;
  return (
    <li className={`nt-line${line.from_user_note ? " user" : ""}`} ref={ref}>
      <span className="nt-dot" aria-hidden="true" />
      <span className="nt-txt">{text.replace(/^\s*[-*]\s+/, "")}</span>
      <button className="icon-btn nt-src" aria-label="Show source" aria-expanded={open} onClick={() => setOpen((v) => !v)}>
        <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true"><circle cx="11" cy="11" r="7" /><path d="m20 20-3.5-3.5" /></svg>
      </button>
      {open && (
        <div className="nt-pop" role="dialog" aria-label="Sources">
          {quotes.length === 0 && <p className="muted small">No matching quote found in the transcript.</p>}
          {quotes.map((q, i) => (
            <button key={i} className="nt-quote" onClick={() => { setOpen(false); onOpen(q); }}>
              {q.speaker && <span className="nt-who">{q.speaker}</span>}“{q.text}”
            </button>
          ))}
        </div>
      )}
    </li>
  );
}

export default function Enhanced({ lines, notes, onOpenQuote }) {
  if (lines && lines.length) {
    const out = []; let last = null;
    lines.forEach((l, i) => {
      const sec = String(l.section || "").trim();
      const isHead = /^#{1,6}\s+/.test(String(l.text || ""));
      if (sec && sec !== last && !isHead) out.push(<Line key={`s${i}`} line={{ text: `# ${sec}` }} onOpen={onOpenQuote} />);
      if (sec) last = sec;
      out.push(<Line key={l.id ?? i} line={l} onOpen={onOpenQuote} />);
    });
    return <ul className="nt-lines">{out}</ul>;
  }
  if (notes && String(notes).trim()) return <Markdown text={notes} />;
  return <p className="muted nt-empty">Type notes, then press Enhance.</p>;
}
