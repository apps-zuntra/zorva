import React, { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../api.js";
import NoteList from "../components/notes/NoteList.jsx";
import { Welcome, Checklist } from "../components/onboarding/Onboarding.jsx";
import Icon from "../components/Icons.jsx";
import { useAuth } from "../auth.jsx";
import Toast from "../components/notes/Toast.jsx";
import { LoadError, Loading } from "../components/notes/Status.jsx";
import useMeetings from "../components/notes/useMeetings.js";
import { notifyFolders, putJson } from "../components/notes/util.js";
import "../components/notes/notes.css";

export default function Home() {
  const navigate = useNavigate();
  const { user } = useAuth();
  const { list, setList, error, reload } = useMeetings("/meetings?limit=100");
  const [folders, setFolders] = useState([]);
  const [toast, setToast] = useState(null);
  const [actionErr, setActionErr] = useState("");

  useEffect(() => { api.get("/folders").then((f) => Array.isArray(f) && setFolders(f)).catch(() => {}); }, []);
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

  return (
    <div className="doc">
      <div className="notes-head" style={{alignItems:"flex-start"}}>
        <div><h1 className="doc-title">Notes</h1><p className="page-sub" style={{marginBottom:8}}>Everything you have written or recorded, newest first.</p></div>
        
      </div>
      <div aria-live="assertive">{actionErr && <div className="alert" role="alert" style={{ margin: "12px 0" }}>{actionErr}</div>}</div>
      {error ? <LoadError message={error} onRetry={reload} />
        : list === null ? <Loading />
        : list.length === 0 ? (
          <Welcome onNewNote={newNote} />
        ) : (
          <>
          <Checklist notes={list} folders={folders} userId={user?.id} />
          <NoteList meetings={list} folders={folders} onAddToFolder={addToFolder}
            renderActions={(m) => (
              <button type="button" className="icon-btn act-btn" aria-label={`Move ${m.title || "note"} to trash`} title="Move to trash" onClick={() => trash(m)}><Icon name="trash" size={16} /></button>
            )} />
          </>
        )}
      {toast && <Toast message={toast.message} actionLabel={toast.id ? "Undo" : undefined} onAction={undo} onDone={clearToast} />}
    </div>
  );
}
