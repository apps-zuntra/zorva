import React, { useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { Tip } from "../onboarding/Onboarding.jsx";
import Icon from "../Icons.jsx";

const norm = (s) => String(s || "").toLowerCase().replace(/\s+/g, " ").trim();
export function parseTranscript(text) {
  const raw = typeof text === "string" ? text : text?.transcript || text?.text || "";
  const rows = raw.replace(/\r/g, "").split("\n").map((l) => l.trim()).filter(Boolean);
  const a = /^\[(\d{1,2}:\d{2}(?::\d{2})?)\]\s*([^:\]]{1,40}):\s*(.*)$/;
  const b = /^([^:\[\]]{1,40}):\s+(.*)$/;
  const parsed = rows.map((l) => {
    let m = l.match(a);
    if (m) return { time: m[1], speaker: m[2].trim(), text: m[3] };
    m = l.match(b);
    if (m) return { time: "", speaker: m[1].trim(), text: m[2] };
    return null;
  });
  const structured = rows.length > 0 && parsed.filter(Boolean).length >= rows.length / 2;
  const out = structured
    ? parsed.map((p, i) => p || { time: "", speaker: "", text: rows[i] })
    : raw.split(/\n\s*\n/).map((p) => p.trim()).filter(Boolean).map((t) => ({ time: "", speaker: "", text: t }));
  return out.map((x, i) => ({ ...x, id: i, me: /^(me|you)$/i.test(x.speaker) }));
}

export default function Transcript({ text, loading, error, focus, hasUrl = false, onClose }) {
  const [q, setQ] = useState("");
  const [copied, setCopied] = useState(false);
  const refs = useRef({});
  const bubbles = useMemo(() => parseTranscript(text), [text]);
  const shown = q ? bubbles.filter((b) => norm(b.text + " " + b.speaker).includes(norm(q))) : bubbles;
  const hit = useMemo(() => {
    const f = norm(focus?.quote);
    if (!f) return null;
    const probe = f.slice(0, 60);
    const found = bubbles.find((b) => norm(b.text).includes(probe) || (probe.length > 12 && f.includes(norm(b.text)) && norm(b.text).length > 12));
    return found ? found.id : null;
  }, [focus, bubbles]);
  useEffect(() => {
    if (hit !== null) refs.current[hit]?.scrollIntoView?.({ block: "center" });
  }, [hit, focus, shown.length]);
  useEffect(() => {
    const k = (e) => { if (e.key === "Escape") onClose(); };
    document.addEventListener("keydown", k);
    return () => document.removeEventListener("keydown", k);
  }, [onClose]);

  const copy = async () => {
    try { await navigator.clipboard.writeText(typeof text === "string" ? text : bubbles.map((b) => b.text).join("\n")); setCopied(true); setTimeout(() => setCopied(false), 1500); } catch { /* ignore */ }
  };
  return (
    <aside className="nt-drawer" aria-label="Transcript">
      <div className="nt-drawer-head">
        <strong>Transcript</strong>
        <span className="row" style={{ gap: 4 }}>
          <button className="btn btn-ghost btn-sm" onClick={copy} disabled={!bubbles.length}>{copied ? "Copied" : "Copy"}</button>
          <button type="button" className="icon-btn" aria-label="Close transcript" onClick={onClose}><Icon name="x" size={14} /></button>
        </span>
      </div>
      <input type="search" aria-label="Search transcript" placeholder="Search transcript" value={q} onChange={(e) => setQ(e.target.value)} />
      <div className="nt-bubbles">
        {loading && <p className="muted small">Loading transcript…</p>}
        {error && <p className="muted small">{error}</p>}
        {!loading && !error && !bubbles.length && (
          <div className="nt-tr-empty">
            <p className="muted small" style={{ margin: 0 }}>
              {hasUrl
                ? "No transcript yet. It appears here once Zorva finishes capturing the meeting."
                : "No transcript attached. You can still write in My notes and press Enhance—Zorva works on your typed notes alone too."}
            </p>
            {!hasUrl && (
              <p className="small" style={{ margin: "8px 0 0" }}>
                <Link to="/join">Send Zorva to a meeting</Link> to capture a live transcript.
              </p>
            )}
          </div>
        )}
        {!loading && bubbles.length > 0 && (
          <Tip id="transcript-how">
            <strong>How it fits together:</strong> Zorva merges this transcript with your <em>My notes</em> when you press <em>Enhance</em>. Click the magnifier on an enhanced line to jump to its quote here.
          </Tip>
        )}
        {!loading && bubbles.length > 0 && !shown.length && <p className="muted small">No matches.</p>}
        {shown.map((b) => (
          <div key={b.id} ref={(el) => { refs.current[b.id] = el; }} className={`nt-bubble${b.me ? " me" : ""}${b.id === hit ? " hit" : ""}`}>
            {(b.speaker || b.time) && <div className="nt-who">{b.speaker}{b.time ? ` · ${b.time}` : ""}</div>}
            {b.text}
          </div>
        ))}
      </div>
    </aside>
  );
}
