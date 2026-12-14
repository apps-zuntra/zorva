import React, { useCallback, useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api } from "../api.js";
import NoteList from "../components/notes/NoteList.jsx";
import { Welcome, Checklist } from "../components/onboarding/Onboarding.jsx";
import { useTour } from "../components/onboarding/TourContext.jsx";
import Icon from "../components/Icons.jsx";
import { useAuth } from "../auth.jsx";
import Toast from "../components/notes/Toast.jsx";
import { LoadError, Loading } from "../components/notes/Status.jsx";
import useMeetings from "../components/notes/useMeetings.js";
import { isInProgress, noteTitle, notifyFolders, putJson } from "../components/notes/util.js";
import "../components/notes/notes.css";

export default function Home() {
  const navigate = useNavigate();
  const { user } = useAuth();
  const tour = useTour();
  const { list, setList, error, reload } = useMeetings("/meetings?limit=100");
  const [folders, setFolders] = useState([]);
  const [filter, setFilter] = useState("all");
  const [toast, setToast] = useState(null);
  const [actionErr, setActionErr] = useState("");

  useEffect(() => {
    if (Array.isArray(list) && list.length === 0) {
      tour?.promptWelcomeIfNew();
    }
  }, [list, tour]);

  const loadFolders = useCallback(() => {
    api.get("/folders").then((f) => Array.isArray(f) && setFolders(f)).catch(() => {});
  }, []);
  useEffect(() => {
    loadFolders();
    window.addEventListener("folders:changed", loadFolders);
    return () => window.removeEventListener("folders:changed", loadFolders);
  }, [loadFolders]);
  const clearToast = useCallback(() => setToast(null), []);

  const newNote = async () => {
    try { const m = await api.post("/meetings", {}); navigate(`/notes/${m.id}`); }
    catch (e) { setActionErr(e.message || "Could not create a note."); }
  };
  const trash = async (m) => {
    const prev = list;
    setList((l) => l.filter((x) => x.id !== m.id));
    setActionErr("");
    try {
      await api.del(`/meetings/${m.id}`);
      setToast({ message: "Moved to trash", id: m.id });
    } catch (e) { setList(prev); setActionErr(e.message || "Could not move to trash."); }
  };
  const undo = async () => {
    const id = toast.id;
    setToast(null);
    try { await api.post(`/meetings/${id}/restore`); reload(); }
    catch (e) { setActionErr(e.message || "Could not restore."); }
  };
  const addToFolder = async (f, m) => {
    setActionErr("");
    try {
      await putJson(`/folders/${f.id}/notes/${m.id}`);
      notifyFolders();
      setToast({ message: `Added to ${f.name}` });
    } catch (e) { setActionErr(e.message); }
  };

  const hasNotes = Array.isArray(list) && list.length > 0;
  const firstName = (user?.full_name || "").trim().split(/\s+/)[0];
  const liveMeeting = hasNotes ? list.find((m) => isInProgress(m.status)) : null;
  const openNewFolder = () => window.dispatchEvent(new Event("folders:focus-new"));
  const filteredNotes = !hasNotes ? []
    : filter === "enhanced" ? list.filter((m) => !!m.notes_path)
    : filter === "meetings" ? list.filter((m) => !!(m.meet_url && String(m.meet_url).trim()))
    : list;

  return (
    <div className="doc home-doc">
      {(!list || error || hasNotes) && (
        <header className="home-head">
          <div className="home-head-copy">
            <span className="home-greet">{firstName ? `Welcome back, ${firstName}` : "Workspace"}</span>
            <h1 className="doc-title">Notes</h1>
            <p className="page-sub home-sub">Meeting notes, transcripts and rough drafts, newest first.</p>
          </div>
          {hasNotes && (
            <div className="home-actions">
              <button type="button" className="btn btn-primary" onClick={newNote}>
                <Icon name="plus" size={15} />New note
              </button>
              <Link className="btn home-join-btn" to="/join">
                <Icon name="video" size={15} />Join a meeting
              </Link>
            </div>
          )}
        </header>
      )}
      <div aria-live="assertive">{actionErr && <div className="alert home-alert" role="alert">{actionErr}</div>}</div>
      {liveMeeting && (
        <Link className="home-live" to={`/notes/${liveMeeting.id}`}>
          <span className="home-live-dot" aria-hidden="true" />
          <span>Zorva is active in <strong>{noteTitle(liveMeeting)}</strong></span>
          <span className="home-live-go">Open note →</span>
        </Link>
      )}
      {error ? <LoadError message={error} onRetry={reload} />
        : list === null ? <Loading />
        : list.length === 0 ? (
          <Welcome onNewNote={newNote} />
        ) : (
          <div className="home-grid">
            <section className="home-main" aria-label="Recent notes">
              <div className="home-sec-head">
                <h2 className="home-sec-title">Recent notes</h2>
                <div className="home-filters" role="group" aria-label="Filter notes">
                  {[["all", "All"], ["enhanced", "Enhanced"], ["meetings", "Meetings"]].map(([key, label]) => (
                    <button
                      key={key}
                      type="button"
                      className={`home-filter${filter === key ? " active" : ""}`}
                      aria-pressed={filter === key}
                      onClick={() => setFilter(key)}
                    >
                      {label}
                    </button>
                  ))}
                </div>
              </div>
              {filteredNotes.length === 0 ? (
                <div className="home-filter-empty">
                  <p>
                    {filter === "enhanced"
                      ? "No enhanced notes yet. Open any note, write a few lines in My notes, and press Enhance."
                      : "No meeting recordings yet. Paste a Google Meet, Zoom or Teams link under Join a meeting."}
                  </p>
                  <div className="home-filter-empty-actions">
                    <button type="button" className="btn btn-sm" onClick={() => setFilter("all")}>Show all notes</button>
                    {filter === "meetings" && <Link className="btn btn-primary btn-sm" to="/join">Join a meeting</Link>}
                  </div>
                </div>
              ) : (
                <NoteList meetings={filteredNotes} folders={folders} onAddToFolder={addToFolder}
                  renderActions={(m) => (
                    <button type="button" className="icon-btn act-btn" aria-label={`Move ${m.title || "note"} to trash`} title="Move to trash" onClick={() => trash(m)}><Icon name="trash" size={16} /></button>
                  )} />
              )}
            </section>
            <aside className="home-rail" aria-label="Workspace tools">
              <Checklist notes={list} folders={folders} userId={user?.id} />
              <section className="home-folders" aria-label="Folders">
                <div className="home-rail-head">
                  <h2 className="home-rail-title">Folders</h2>
                  <button type="button" className="icon-btn" aria-label="New folder" title="New folder" onClick={openNewFolder}>
                    <Icon name="plus" size={15} />
                  </button>
                </div>
                {folders.length === 0 ? (
                  <div className="home-folders-empty">
                    <p>Group related notes by team, project, or topic.</p>
                    <button type="button" className="ob-tour-link home-folder-cta" onClick={openNewFolder}>
                      + Create a folder
                    </button>
                  </div>
                ) : (
                  <nav className="home-folder-list" aria-label="Your folders">
                    {folders.map((f) => (
                      <Link key={f.id} className="home-folder-item" to={`/folders/${f.id}`}>
                        <Icon name="folder" size={15} />
                        <span className="truncate">{f.name}</span>
                        {typeof f.note_count === "number" && <span className="home-folder-count">{f.note_count}</span>}
                      </Link>
                    ))}
                  </nav>
                )}
              </section>
            </aside>
          </div>
        )}
      {toast && <Toast message={toast.message} actionLabel={toast.id ? "Undo" : undefined} onAction={undo} onDone={clearToast} />}
    </div>
  );
}
