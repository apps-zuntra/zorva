import React, { useCallback, useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api } from "../api.js";
import { isActive } from "../components/meeting-detail/StatusPanel.jsx";
import Enhanced from "../components/note/Enhanced.jsx";
import Transcript from "../components/note/Transcript.jsx";
import { menuKeyDown } from "../components/note/menuKeys.js";
import BottomBar, { friendly } from "../components/note/BottomBar.jsx";
import useAutosave from "../components/note/useAutosave.js";
import { useTour } from "../components/onboarding/TourContext.jsx";
import "./note.css";

const TABS = [["mine", "My notes"], ["enh", "Enhanced"]];
const FORMATS = [["markdown", "Markdown"], ["json", "JSON"], ["zip", "ZIP (all files)"]];
const badgeClass = (s) => (s === "COMPLETED" ? "ok" : s === "ERROR" ? "err" : isActive(s) ? "warn" : "");
const textOf = (r, k) => (typeof r === "string" ? r : r?.[k] ?? r?.text ?? "");
const I = (d, extra) => <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" {...extra}>{d}</svg>;
const ICONS = {
  mine: I(<path d="M4 7h16M4 12h10M4 17h13" />),
  enh: <svg width="16" height="16" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M10 3l1.9 5.1L17 10l-5.1 1.9L10 17l-1.9-5.1L3 10l5.1-1.9L10 3zM18 14l.9 2.1L21 17l-2.1.9L18 20l-.9-2.1L15 17l2.1-.9L18 14z" /></svg>,
};
const SAVE_LABEL = { dirty: "Unsaved", saving: "Saving…", saved: "Saved" };

export default function Note() {
  const { id } = useParams();
  const nav = useNavigate();
  const tour = useTour();
  const [meeting, setMeeting] = useState(null);
  const [error, setError] = useState(null);
  const [title, setTitle] = useState("");
  const [mine, setMine] = useState("");
  const [ready, setReady] = useState(false);
  const [tab, setTab] = useState("mine");
  const [status, setStatus] = useState(null);
  const [lines, setLines] = useState(null);
  const [notes, setNotes] = useState("");
  const [transcript, setTranscript] = useState(null);
  const [trErr, setTrErr] = useState(null);
  const [drawer, setDrawer] = useState(false);
  const [focus, setFocus] = useState(null);
  const [hasAudio, setHasAudio] = useState(false);
  const [menu, setMenu] = useState(null);
  const [copied, setCopied] = useState(false);
  const [aiDown, setAiDown] = useState(false);
  const titleRef = useRef(null);
  const moreBtn = useRef(null), expBtn = useRef(null);
  const edRef = useRef(null);
  const enhRef = useRef(null);
  const [actionErr, setActionErr] = useState(null);
  const [retrying, setRetrying] = useState(false);
  const [confirmDel, setConfirmDel] = useState(false);
  const [confirmAudio, setConfirmAudio] = useState(false);
  const menuRef = useRef(null);

  const titleSave = useAutosave(title, (v) => api.patch(`/meetings/${id}`, { title: v }), ready);
  const notesSave = useAutosave(mine, (v) => api.patch(`/meetings/${id}`, { my_notes: v }), ready);
  const { markSaved: markTitle } = titleSave, { markSaved: markNotes } = notesSave;

  useEffect(() => {
    let off = false;
    setReady(false); setMeeting(null); setError(null);
    api.get(`/meetings/${id}`).then((m) => {
      if (off) return;
      setMeeting(m); setStatus(m.status);
      const t = m.title || ""; const n = m.my_notes || "";
      markTitle(t); markNotes(n); setTitle(t); setMine(n); setReady(true);
    }).catch((e) => !off && setError(e.status === 404 ? "Note not found." : friendly(e)));
    return () => { off = true; };
  }, [id, markTitle, markNotes]);

  const loadEnhanced = useCallback(async () => {
    let l = null;
    try { const r = await api.get(`/meetings/${id}/lines`); l = Array.isArray(r) ? r : r?.lines || []; } catch { /* fall back */ }
    setLines(l);
    try { setNotes(textOf(await api.get(`/meetings/${id}/notes`), "notes")); } catch { setNotes(""); }
  }, [id]);
  const loadTranscript = useCallback(async () => {
    try { setTranscript(textOf(await api.get(`/meetings/${id}/transcript`), "transcript")); setTrErr(null); }
    catch (e) { setTranscript(""); setTrErr(e.status === 404 ? null : friendly(e)); }
  }, [id]);
  useEffect(() => { if (ready) { loadEnhanced(); loadTranscript(); } }, [ready, loadEnhanced, loadTranscript]);

  const hasUrl = !!meeting?.meet_url;
  useEffect(() => {
    if (!hasUrl) return;
    let off = false;
    fetch(`/meetings/${id}/audio`, { method: "HEAD", credentials: "include" }).then((r) => !off && setHasAudio(r.ok)).catch(() => {});
    return () => { off = true; };
  }, [id, hasUrl, status]);

  const active = hasUrl && isActive(status);
  useEffect(() => {
    if (!active) return;
    let stop = false;
    const t = setInterval(async () => {
      try { const s = await api.get(`/meetings/${id}/status`); if (!stop) setStatus(s.status); } catch { /* keep polling */ }
    }, 2000);
    return () => { stop = true; clearInterval(t); };
  }, [id, active]);
  const prev = useRef(null);
  useEffect(() => {
    const changed = prev.current && prev.current !== status;
    prev.current = status;
    if (!changed || (status !== "COMPLETED" && status !== "ERROR")) return;
    let off = false;
    api.get(`/meetings/${id}`).then((m) => { if (!off) setMeeting(m); }).catch(() => {});
    if (status === "COMPLETED") { loadEnhanced(); loadTranscript(); }
    return () => { off = true; };
  }, [id, status, loadEnhanced, loadTranscript]);

  useEffect(() => {
    if (!menu) return;
    const h = (e) => { if (!menuRef.current?.contains(e.target)) { setMenu(null); setConfirmDel(false); setConfirmAudio(false); } };
    const k = (e) => { if (e.key === "Escape") { setMenu(null); setConfirmDel(false); setConfirmAudio(false); } };
    document.addEventListener("mousedown", h); document.addEventListener("keydown", k);
    return () => { document.removeEventListener("mousedown", h); document.removeEventListener("keydown", k); };
  }, [menu]);

  useEffect(() => {
    const el = edRef.current; if (!el) return;
    el.style.height = "auto"; el.style.height = `${el.scrollHeight}px`;
  }, [mine, tab, ready, meeting]);
  useEffect(() => {
    const el = titleRef.current; if (!el) return;
    el.style.height = "auto"; el.style.height = `${el.scrollHeight}px`;
  }, [title, meeting, drawer]);
  useEffect(() => { if (menu) setTimeout(() => menuRef.current?.querySelector(".nt-menu [role^=menuitem]")?.focus(), 0); }, [menu]);
  const copyNotes = async () => {
    const t = tab === "enh" && hasEnhancedText() ? enhancedText() : mine;
    try { await navigator.clipboard.writeText(t); setCopied(true); setTimeout(() => setCopied(false), 1500); } catch { setActionErr("Could not copy to the clipboard."); }
    setMenu(null);
  };
  const enhancedText = () => (lines && lines.length ? lines.map((l) => String(l.text || "")).join("\n") : String(notes || ""));
  const hasEnhancedText = () => !!enhancedText().trim();
  const openQuote = (q) => { setFocus({ quote: q?.text ?? q?.quote, n: Date.now() }); setDrawer(true); };
  const renameSpeaker = async (oldName, newName) => {
    await api.post(`/meetings/${id}/rename-speaker`, { old: oldName, new: newName });
    await Promise.all([loadTranscript(), loadEnhanced()]);
  };
  const onEnhanced = async () => {
    await loadEnhanced();
    try {
      const m = await api.get(`/meetings/${id}`);
      setMeeting(m); setStatus(m.status);
    } catch { /* ignore */ }
    setTab("enh");
  };
  const stopBot = async () => {
    setActionErr(null);
    try { await api.post(`/meetings/${id}/stop`); const s = await api.get(`/meetings/${id}/status`); setStatus(s.status); }
    catch (e) { setActionErr(friendly(e)); }
  };
  const retryProcessing = async () => {
    setRetrying(true); setActionErr(null);
    try { await api.post(`/meetings/${id}/retry-processing`); const s = await api.get(`/meetings/${id}/status`); setStatus(s.status); }
    catch (e) { setActionErr(friendly(e)); }
    finally { setRetrying(false); }
  };
  const del = async () => {
    try { await api.del(`/meetings/${id}`); nav("/"); } catch (e) { setActionErr(friendly(e)); setConfirmDel(false); }
  };
  const delAudio = async () => {
    setActionErr(null);
    try {
      await api.del(`/meetings/${id}/audio`);
      setHasAudio(false);
      const m = await api.get(`/meetings/${id}`);
      setMeeting(m); setStatus(m.status);
    } catch (e) { setActionErr(friendly(e)); }
    finally { setConfirmAudio(false); setMenu(null); }
  };
  const onTabKey = (e) => {
    const i = TABS.findIndex((t) => t[0] === tab);
    const n = e.key === "ArrowRight" ? i + 1 : e.key === "ArrowLeft" ? i - 1 : null;
    if (n === null) return;
    e.preventDefault();
    const next = TABS[(n + TABS.length) % TABS.length][0];
    setTab(next); document.getElementById(`ntab-${next}`)?.focus();
  };

  const hasEnhanced = (lines && lines.length > 0) || !!String(notes).trim();
  const tourActive = !!tour?.active;
  const reportNoteState = tour?.reportNoteState;

  useEffect(() => {
    if (!tourActive || !reportNoteState) return undefined;
    reportNoteState({
      noteId: id,
      ready,
      notFound: error === "Note not found.",
      hasError: !!error,
      tab,
      mineText: mine,
      mineSaveState: notesSave.state,
      hasEnhanced,
    });
  }, [tourActive, reportNoteState, id, ready, error, tab, mine, notesSave.state, hasEnhanced]);

  useEffect(() => () => { reportNoteState?.(null); }, [reportNoteState]);

  if (error) return <div className="doc"><div className="alert" role="alert">{error}</div></div>;
  if (!meeting) return <p className="muted" role="status">Loading note…</p>;
  const typed = !!mine.trim();
  const nudge = typed && !hasEnhanced && !aiDown;
  const hintText = aiDown ? "Enhance needs an AI key on the server. Your notes are safe."
    : active ? "Zorva is listening. Keep typing, we will combine it with the transcript."
    : hasEnhanced ? "Check any line with the magnifier, ask a question below, or Export."
    : typed ? "Ready: press Enhance to turn your notes into clean notes."
    : "Jot down what matters. It saves automatically.";
  const created = meeting.created_at ? new Date(meeting.created_at).toLocaleDateString(undefined, { weekday: "long", month: "short", day: "numeric" }) : "";
  const platform = String(meeting.platform || "").replace(/_/g, " ").toLowerCase();
  const ind = (s) => s.state === "error"
    ? <button className="nt-retry" onClick={s.retry}>Not saved. Retry</button>
    : <span className="nt-save" role="status" aria-live="polite">{SAVE_LABEL[s.state] || ""}</span>;
  const DESC = { markdown: "Plain text you can paste anywhere", json: "Structured data for other tools", zip: "Notes, transcript and audio together" };
  const exportLinks = FORMATS.map(([f, l]) => (
    <a key={f} role="menuitem" href={`/meetings/${id}/export?format=${f}`} download onClick={() => setMenu(null)}>
      <span className="nt-mico" aria-hidden="true">{I(<path d="M12 4v11m0 0-4-4m4 4 4-4M5 20h14" />)}</span>
      <span className="nt-mtxt"><span className="nt-mlabel">{f === "zip" ? "Export as ZIP" : `Export as ${l}`}</span><span className="nt-mdesc">{DESC[f]}</span></span>
    </a>));
  const closeMenu = () => { setMenu(null); setConfirmDel(false); setConfirmAudio(false); };
  const toggle = (m) => setMenu((v) => (v === m ? null : m));
  const canDelAudio = hasUrl && (status === "COMPLETED" || status === "ERROR");

  return (
    <div className={`nt${drawer ? " with-drawer" : ""}`}>
      <div className="nt-main">
        <div className="nt-top" ref={menuRef}>
          <button className="nt-back" aria-label="Back to home" onClick={() => nav("/")}>
            {I(<path d="m15 6-6 6 6 6" />, { width: 14, height: 14 })}
            {I(<path d="M4 11l8-7 8 7v8a1 1 0 0 1-1 1h-4v-6H9v6H5a1 1 0 0 1-1-1z" />)}
          </button>
          <span className="nt-grow" />
          <div className="nt-rel">
            <button ref={moreBtn} className="nt-more" title="More actions" aria-label="More actions" aria-haspopup="menu" aria-expanded={menu === "more"} onClick={() => toggle("more")}>
              <svg width="18" height="18" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><circle cx="5" cy="12" r="1.6" /><circle cx="12" cy="12" r="1.6" /><circle cx="19" cy="12" r="1.6" /></svg>
            </button>
            {menu === "more" && (
              <div className="nt-menu nt-dn" role="menu" aria-label="More actions" onKeyDown={(e) => menuKeyDown(e, closeMenu, moreBtn.current)}>
                {confirmDel ? (
                  <div className="nt-confirm"><span>Move this note to trash?</span>
                    <span className="nt-crow"><button role="menuitem" className="danger" onClick={del} autoFocus>Delete</button><button role="menuitem" onClick={() => setConfirmDel(false)}>Cancel</button></span></div>
                ) : confirmAudio ? (
                  <div className="nt-confirm"><span>Delete the recording? The transcript and notes stay, but this meeting can no longer be retried.</span>
                    <span className="nt-crow"><button role="menuitem" className="danger" onClick={delAudio} autoFocus>Delete</button><button role="menuitem" onClick={() => setConfirmAudio(false)}>Cancel</button></span></div>
                ) : (<>
                  <button role="menuitem" onClick={copyNotes}><span className="nt-mico" aria-hidden="true">{I(<><rect x="8" y="8" width="12" height="12" rx="2" /><path d="M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2" /></>)}</span><span className="nt-mtxt"><span className="nt-mlabel">Copy notes</span><span className="nt-mdesc">Copy the text to your clipboard</span></span></button>
                  {exportLinks}
                  <hr />
                  {canDelAudio && <button role="menuitem" className="danger" onClick={() => setConfirmAudio(true)}><span className="nt-mico" aria-hidden="true">{I(<path d="M5 7h14M10 7V4h4v3M7 7l1 13h8l1-13" />)}</span><span className="nt-mtxt"><span className="nt-mlabel">Delete recording</span><span className="nt-mdesc">Removes the audio file only</span></span></button>}
                  <button role="menuitem" className="danger" onClick={() => setConfirmDel(true)}><span className="nt-mico" aria-hidden="true">{I(<path d="M5 7h14M10 7V4h4v3M7 7l1 13h8l1-13" />)}</span><span className="nt-mtxt"><span className="nt-mlabel">Delete note</span><span className="nt-mdesc">Moves it to Trash</span></span></button>
                </>)}
              </div>
            )}
          </div>
          <div className="nt-rel">
            <button ref={expBtn} className="nt-export" title="Export this note" aria-haspopup="menu" aria-expanded={menu === "export"} onClick={() => toggle("export")}>Export</button>
            {menu === "export" && <div className="nt-menu nt-dn" role="menu" aria-label="Export" onKeyDown={(e) => menuKeyDown(e, closeMenu, expBtn.current)}>{exportLinks}</div>}
          </div>
        </div>

        <textarea ref={titleRef} rows={1} className="nt-title" aria-label="Note title" placeholder="Untitled note" value={title} onChange={(e) => setTitle(e.target.value.replace(/\n/g, " "))} onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); edRef.current?.focus(); } }} />
        <p className="nt-desc">{tab === "enh" ? "Clean notes made from your notes and the transcript. Hover a line and press the magnifier to see where it came from." : "Jot down anything during your meeting. When it ends, press Enhance below to get clean notes."}</p>
        <div className="nt-bar-row">
          <div className="nt-seg" role="tablist" aria-label="Note content" onKeyDown={onTabKey}>
            {TABS.map(([k, l]) => (
              <button key={k} id={`ntab-${k}`} role="tab" aria-selected={tab === k} aria-controls={`npanel-${k}`} aria-label={l} title={l} tabIndex={tab === k ? 0 : -1}
                className={`nt-segb${tab === k ? " on" : ""}`} onClick={() => setTab(k)}>{ICONS[k]}{tab === k && <span>{l}</span>}</button>
            ))}
          </div>
          {created && <span className="nt-pill">{I(<><rect x="4" y="5" width="16" height="15" rx="2.5" /><path d="M4 10h16M9 3v4M15 3v4" /></>)}{created}</span>}
          {platform && platform !== "unknown" && <span className="nt-pill">{platform}</span>}
          {meeting.source === "EXTENSION" && <span className="nt-pill">Browser extension</span>}
          {hasUrl && status && <span className={`nt-pill s-${badgeClass(status)}`}>{String(status).toLowerCase()}</span>}
          <button className={`nt-pill nt-pbtn${drawer ? " on" : ""}`} aria-label="Toggle transcript" aria-pressed={drawer} onClick={() => setDrawer((v) => !v)}>
            {I(<path d="M4 10v4M8 6v12M12 3v18M16 7v10M20 10v4" />)}Transcript
          </button>
          {active && <button className="nt-pill nt-stop" onClick={stopBot}>Stop</button>}
          {status === "ERROR" && (
            <button type="button" className="nt-pill" disabled={retrying} onClick={retryProcessing}>
              {retrying ? "Retrying..." : "Retry processing"}
            </button>
          )}
          <span className="nt-grow" />
          {copied ? <span className="nt-save" role="status">Copied</span> : tab === "mine" ? ind(notesSave) : ind(titleSave)}
        </div>
        {status === "COMPLETED" && meeting.error_message && (
          <div className="alert" role="alert" style={{ marginBottom: 12 }}>{meeting.error_message}</div>
        )}
        {actionErr && <div className="alert" role="alert" style={{ marginBottom: 12 }}>{actionErr}</div>}
        {hasAudio && <audio className="nt-audio" controls preload="none" src={`/meetings/${id}/audio`} aria-label="Recording" />}

        <div id="npanel-mine" role="tabpanel" aria-labelledby="ntab-mine" hidden={tab !== "mine"}>
          <textarea ref={edRef} className="nt-editor" aria-label="My notes" placeholder="Write notes..." value={mine} onChange={(e) => setMine(e.target.value)} />
        </div>
        <div id="npanel-enh" role="tabpanel" aria-labelledby="ntab-enh" hidden={tab !== "enh"}>
          <Enhanced
            lines={lines}
            notes={notes}
            onOpenQuote={openQuote}
            typed={typed}
            hasTranscript={!!String(transcript || "").trim()}
            aiDown={aiDown}
            tourActive={tourActive}
            onWriteNotes={() => { setTab("mine"); setTimeout(() => edRef.current?.focus(), 0); }}
            onEnhance={() => enhRef.current?.()}
          />
        </div>
        <p className="nt-hint" role="status">{hintText}{aiDown && <> <Link to="/help">Learn more</Link></>}</p>
        <BottomBar id={id} hasEnhanced={hasEnhanced} onEnhanced={onEnhanced} onCite={openQuote} nudge={nudge} onAiDown={() => setAiDown(true)} enhanceRef={enhRef} />
      </div>
      {drawer && <Transcript text={transcript} loading={transcript === null} error={trErr} focus={focus} hasUrl={hasUrl} onClose={() => setDrawer(false)} onRename={status === "COMPLETED" ? renameSpeaker : undefined} />}
    </div>
  );
}
