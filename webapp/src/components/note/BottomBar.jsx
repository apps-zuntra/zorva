import React, { useEffect, useRef, useState } from "react";
import { api } from "../../api.js";
import { menuKeyDown } from "./menuKeys.js";
import { useTour } from "../onboarding/TourContext.jsx";
import Icon from "../Icons.jsx";

const isNotConfigured = (e) => e?.status === 503 && /not configured/i.test(String(e?.message || ""));

export const friendly = (e) => {
  const c = e?.status;
  if (c === 503) {
    return isNotConfigured(e)
      ? "Enhance needs an AI key on the server. Your notes are safe."
      : "The AI service is busy or unavailable. Your notes are safe, please try again in a minute.";
  }
  if (c === 401 || c === 403) return "Your session ended. Please sign in again; your notes are safe.";
  if (c === 404) return "We could not find that. It may have been deleted.";
  if (c === 429) return "That was a lot at once. Wait a moment and try again.";
  if (c >= 500) return "Something went wrong on our side. Your notes are safe, please try again.";
  if (c >= 400) return "That did not work. Check what you entered and try again.";
  return "We could not reach Zorva. Check your connection and try again.";
};

const SUGGEST = ["List action items", "Write a follow-up email", "Summarize in 3 bullets"];
const Spark = () => <svg width="15" height="15" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M10 3l1.9 5.1L17 10l-5.1 1.9L10 17l-1.9-5.1L3 10l5.1-1.9L10 3zM18 14l.9 2.1L21 17l-2.1.9L18 20l-.9-2.1L15 17l2.1-.9L18 14z" /></svg>;

export default function BottomBar({ id, hasEnhanced, onEnhanced, onCite, nudge, onAiDown, enhanceRef }) {
  const tour = useTour();
  const [templates, setTemplates] = useState([]);
  const [tid, setTid] = useState(() => { try { return localStorage.getItem("nt-template") || ""; } catch { return ""; } });
  const [menu, setMenu] = useState(false);
  const [previewId, setPreviewId] = useState("");
  const [confirm, setConfirm] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState(null);
  const [q, setQ] = useState("");
  const [asking, setAsking] = useState(false);
  const [answer, setAnswer] = useState(null);
  const wrap = useRef(null);
  const caretRef = useRef(null);

  useEffect(() => { api.get("/templates").then((t) => setTemplates(Array.isArray(t) ? t : [])).catch(() => {}); }, []);
  useEffect(() => {
    const d = (e) => { if (!wrap.current?.contains(e.target)) setMenu(false); };
    const k = (e) => { if (e.key === "Escape") { setMenu(false); setConfirm(false); setAnswer(null); } };
    document.addEventListener("mousedown", d); document.addEventListener("keydown", k);
    return () => { document.removeEventListener("mousedown", d); document.removeEventListener("keydown", k); };
  }, []);

  useEffect(() => { if (menu) setTimeout(() => (wrap.current?.querySelector('[aria-checked="true"]') || wrap.current?.querySelector('[role^="menuitem"]'))?.focus(), 0); }, [menu]);
  const current = templates.find((t) => t.id === tid) || templates[0];
  const currentId = current?.id || "";
  const currentName = current?.name || "";
  const shown = templates.find((t) => t.id === previewId) || current;
  useEffect(() => { if (menu) setPreviewId(currentId); }, [menu, currentId]);
  const tourActive = !!tour?.active;
  const reportBottomBarState = tour?.reportBottomBarState;

  useEffect(() => {
    if (!tourActive || !reportBottomBarState) return undefined;
    reportBottomBarState({
      noteId: id,
      menuOpen: menu,
      confirmOpen: confirm,
      busy,
      enhanceError: err,
      templateCount: templates.length,
      currentTemplate: currentId ? { id: currentId, name: currentName } : null,
    });
  }, [tourActive, reportBottomBarState, id, menu, confirm, busy, err, templates.length, currentId, currentName]);

  useEffect(() => () => { reportBottomBarState?.(null); }, [reportBottomBarState]);

  const enhActionRef = useRef(null);
  enhActionRef.current = () => (hasEnhanced ? setConfirm(true) : run());
  useEffect(() => {
    if (!enhanceRef) return undefined;
    enhanceRef.current = () => { if (!busy) enhActionRef.current?.(); };
    return () => { enhanceRef.current = null; };
  }, [enhanceRef, busy]);

  const pick = (t) => {
    setTid(t.id);
    setMenu(false);
    try { localStorage.setItem("nt-template", t.id); } catch { /* ignore */ }
    tour?.reportTemplatePicked(t);
  };
  const run = async () => {
    setConfirm(false); setBusy(true); setErr(null);
    tour?.reportEnhanceState({ noteId: id, status: "loading", error: null });
    try {
      await api.post(`/meetings/${id}/enhance`, current ? { template_id: current.id } : {});
      await onEnhanced();
      tour?.reportEnhanceState({ noteId: id, status: "success", error: null });
    } catch (e) {
      const msg = friendly(e);
      setErr(msg);
      tour?.reportEnhanceState({ noteId: id, status: "error", error: msg });
      if (isNotConfigured(e)) onAiDown?.();
    } finally { setBusy(false); }
  };
  const send = async (question) => {
    if (!question || asking) return;
    setAsking(true); setErr(null);
    try { setAnswer(await api.post(`/meetings/${id}/chat`, { question })); setQ(""); }
    catch (x) { setErr(friendly(x)); } finally { setAsking(false); }
  };
  const ask = (e) => { e.preventDefault(); send(q.trim()); };
  const showSuggest = !q && !answer && !confirm && !menu;

  return (
    <div className="nt-bar-wrap" ref={wrap}>
      {err && <div className="alert nt-card" role="alert">{err} <button className="nt-linkbtn" onClick={() => setErr(null)}>Dismiss</button></div>}
      {answer && (
        <div className="card nt-card" role="region" aria-label="Answer">
          <p>{answer.answer}</p>
          {(answer.citations || []).length > 0 && (
            <div className="nt-chips">
              {answer.citations.map((c, i) => (
                <button key={i} className="nt-chip" onClick={() => onCite(c)} title={c.quote}>“{String(c.quote).slice(0, 48)}”</button>
              ))}
            </div>
          )}
          <button type="button" className="icon-btn nt-x" aria-label="Dismiss answer" onClick={() => setAnswer(null)}><Icon name="x" size={14} /></button>
        </div>
      )}
      {confirm && (
        <div className="card nt-card" role="alertdialog" aria-label="Confirm overwrite">
          <p className="small">This replaces the current enhanced notes. Continue?</p>
          <div className="row" style={{ marginTop: 8 }}>
            <button className="btn btn-sm" onClick={run} autoFocus>Replace</button>
            <button className="btn btn-sm btn-ghost" onClick={() => setConfirm(false)}>Cancel</button>
          </div>
        </div>
      )}
      {showSuggest && (
        <div className="nt-suggest" role="group" aria-label="Suggestions">
          {SUGGEST.map((t) => <button key={t} type="button" className="nt-sg" disabled={asking} onClick={() => send(t)}>{t}</button>)}
        </div>
      )}
      <form className="nt-bar" onSubmit={ask}>
        <div className="nt-split">
          <button type="button" className={`nt-btn nt-enh${nudge ? " nudge" : ""}`} disabled={busy} onClick={() => (hasEnhanced ? setConfirm(true) : run())}>
            {busy ? <><span className="nt-spin" aria-hidden="true" /> Enhancing...</> : <><Spark /> Enhance</>}
          </button>
          <button type="button" ref={caretRef} className="nt-btn nt-caret" title="Choose a template" aria-label="Choose template" aria-haspopup="menu" aria-expanded={menu} disabled={busy} onClick={() => setMenu((v) => !v)}><svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="m6 9 6 6 6-6" /></svg></button>
          {menu && (
            <div className="nt-menu nt-up nt-tmenu" role="menu" aria-label="Templates" onKeyDown={(e) => menuKeyDown(e, () => setMenu(false), caretRef.current)}>
              <div className="nt-mhead">Choose a template</div>
              {templates.length === 0 ? (
                <div className="nt-mdesc" style={{ padding: 8 }}>Default template</div>
              ) : (
                <div className="nt-tmenu-body" onMouseLeave={() => setPreviewId(currentId)}>
                  <div className="nt-tlist">
                    {templates.map((t) => {
                      const isSel = t.id === current?.id;
                      const isPrev = t.id === shown?.id;
                      return (
                        <button
                          type="button"
                          key={t.id}
                          role="menuitemradio"
                          aria-checked={isSel}
                          className={`nt-titem${isPrev ? " preview" : ""}`}
                          onMouseEnter={() => setPreviewId(t.id)}
                          onFocus={() => setPreviewId(t.id)}
                          onClick={() => pick(t)}
                        >
                          <span className="nt-mlabel truncate">{t.name}</span>
                          {isSel && (
                            <svg className="nt-mchk" width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                              <path d="m5 12 5 5 9-10" />
                            </svg>
                          )}
                        </button>
                      );
                    })}
                  </div>
                  {shown && (
                    <div className="nt-tdetail" aria-label="Template details">
                      <div className="nt-td-head">
                        <strong className="nt-td-name">{shown.name}</strong>
                        {shown.id === current?.id && <span className="nt-td-badge">Selected</span>}
                      </div>
                      {shown.description && <p className="nt-td-desc">{shown.description}</p>}
                      {Array.isArray(shown.sections) && shown.sections.length > 0 && (
                        <div className="nt-td-secs">
                          <span className="nt-td-label">Sections</span>
                          <ul className="nt-td-list">
                            {shown.sections.map((s, idx) => (
                              <li key={s.title || idx}>{s.title}</li>
                            ))}
                          </ul>
                        </div>
                      )}
                    </div>
                  )}
                </div>
              )}
            </div>
          )}
        </div>
        {current && <span className="nt-tname truncate" title="Template used by Enhance">{current.name}</span>}
        <input className="nt-ask" aria-label="Ask anything" placeholder="Ask anything..." value={q} onChange={(e) => setQ(e.target.value)} disabled={asking} />
        {asking && <span className="nt-spin" role="status" aria-label="Thinking" />}
      </form>
    </div>
  );
}
