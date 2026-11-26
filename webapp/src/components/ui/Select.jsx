import React, { useEffect, useId, useRef, useState } from "react";
import "./ui.css";

// options: [{ value, label, description?, badge?, avatar? }]
export default function Select({ id, value, onChange, options, label, placeholder = "Choose...", disabled }) {
  const uid = useId();
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const [up, setUp] = useState(false);
  const root = useRef(null);
  const btn = useRef(null);
  const list = useRef(null);
  const typed = useRef({ s: "", t: 0 });
  const sel = options.findIndex((o) => o.value === value);
  const cur = options[sel];

  const openIt = () => {
    if (disabled) return;
    const r = btn.current.getBoundingClientRect();
    const need = Math.min(options.length * 56 + 16, 320);
    setUp(window.innerHeight - r.bottom < need && r.top > window.innerHeight - r.bottom);
    setActive(Math.max(sel, 0));
    setOpen(true);
  };
  const pick = (i) => { const o = options[i]; if (o) onChange(o.value); setOpen(false); btn.current?.focus(); };

  useEffect(() => {
    if (!open) return undefined;
    list.current?.focus();
    const close = (e) => { if (!root.current?.contains(e.target)) setOpen(false); };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, [open]);
  useEffect(() => { if (open) list.current?.querySelector('[data-active="true"]')?.scrollIntoView({ block: "nearest" }); }, [active, open]);

  const onKey = (e) => {
    const n = options.length;
    if (e.key === "ArrowDown") { e.preventDefault(); setActive((a) => (a + 1) % n); }
    else if (e.key === "ArrowUp") { e.preventDefault(); setActive((a) => (a - 1 + n) % n); }
    else if (e.key === "Home") { e.preventDefault(); setActive(0); }
    else if (e.key === "End") { e.preventDefault(); setActive(n - 1); }
    else if (e.key === "Enter" || e.key === " ") { e.preventDefault(); pick(active); }
    else if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); setOpen(false); btn.current?.focus(); }
    else if (e.key === "Tab") setOpen(false);
    else if (e.key.length === 1) {
      const now = Date.now();
      typed.current.s = (now - typed.current.t > 700 ? "" : typed.current.s) + e.key.toLowerCase();
      typed.current.t = now;
      const i = options.findIndex((o) => o.label.toLowerCase().startsWith(typed.current.s));
      if (i >= 0) setActive(i);
    }
  };
  const onBtnKey = (e) => {
    if (["ArrowDown", "ArrowUp"].includes(e.key)) { e.preventDefault(); openIt(); }
  };
  const Av = ({ o }) => (o.avatar ? <span className="sel-av" aria-hidden="true">{o.avatar}</span> : null);

  return (
    <div className="sel" ref={root}>
      <button type="button" id={id} ref={btn} className="sel-btn" disabled={disabled} aria-haspopup="listbox" aria-expanded={open}
        aria-controls={open ? uid : undefined} aria-label={label} onClick={() => (open ? setOpen(false) : openIt())} onKeyDown={onBtnKey}>
        {cur ? <><Av o={cur} /><span className="sel-val truncate">{cur.label}</span></> : <span className="sel-val muted truncate">{placeholder}</span>}
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M6 9l6 6 6-6" /></svg>
      </button>
      {open && (
        <div className={"sel-panel" + (up ? " up" : "")} id={uid} ref={list} role="listbox" tabIndex={-1}
          aria-label={label} aria-activedescendant={`${uid}-${active}`} onKeyDown={onKey}>
          {options.map((o, i) => (
            <div key={String(o.value)} id={`${uid}-${i}`} role="option" aria-selected={i === sel} data-active={i === active}
              className={"sel-opt" + (i === active ? " active" : "")} onMouseMove={() => setActive(i)} onClick={() => pick(i)}>
              <Av o={o} />
              <span className="sel-txt">
                <span className="sel-label">{o.label}{o.badge && <span className="badge ok">{o.badge}</span>}</span>
                {o.description && <span className="sel-desc truncate">{o.description}</span>}
              </span>
              {i === sel && <svg className="sel-check" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M5 12.5l4.5 4.5L19 7" /></svg>}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
