import React, { useCallback, useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { api } from "../api.js";
import NoteList from "../components/notes/NoteList.jsx";
import AskBox from "../components/notes/AskBox.jsx";
import { LoadError, Loading } from "../components/notes/Status.jsx";
import useMeetings from "../components/notes/useMeetings.js";
import { notifyFolders } from "../components/notes/util.js";
import { Tip } from "../components/onboarding/Onboarding.jsx";
import "../components/notes/notes.css";

export default function Folder() {
  const { id } = useParams();
  const navigate = useNavigate();
  const { list, setList, error, reload } = useMeetings(`/meetings?folder_id=${encodeURIComponent(id)}`);
  const [name, setName] = useState(null);
  const [renaming, setRenaming] = useState(false);
  const [draft, setDraft] = useState("");
  const [confirmDel, setConfirmDel] = useState(false);
  const [err, setErr] = useState("");

  const loadName = useCallback(() => {
    setName(null);
    api.get("/folders").then((fs) => { const f = (fs || []).find((x) => x.id === id); setName(f ? f.name : "Folder"); }).catch(() => setName("Folder"));
  }, [id]);
  useEffect(() => { loadName(); setRenaming(false); setConfirmDel(false); setErr(""); }, [loadName]);

  const saveName = async () => {
    const v = draft.trim();
    setRenaming(false);
    if (!v || v === name) return;
    try { const f = await api.patch(`/folders/${id}`, { name: v }); setName(f?.name || v); notifyFolders(); }
    catch (e) { setErr(e.message || "Could not rename."); }
  };
  const remove = async (m) => {
    setErr("");
    try {
      await api.del(`/folders/${id}/notes/${m.id}`);
      setList((l) => l.filter((x) => x.id !== m.id));
      notifyFolders();
    } catch (e) { setErr(e.message || "Could not remove."); }
  };
  const del = async () => {
    try { await api.del(`/folders/${id}`); notifyFolders(); navigate("/"); }
    catch (e) { setErr(e.message || "Could not delete folder."); }
  };

  return (
    <div className="doc">
      <div className="notes-head">
        {renaming ? (
          <input className="rename" autoFocus aria-label="Folder name" value={draft} onChange={(e) => setDraft(e.target.value)}
            onBlur={saveName} onKeyDown={(e) => { if (e.key === "Enter") saveName(); if (e.key === "Escape") setRenaming(false); }} />
        ) : (
          <h1 className="doc-title">
            <button type="button" className="title-btn doc-title folder-title-btn" title="Rename folder" aria-label={`Folder ${name || ""}. Rename`}
              onClick={() => { setDraft(name || ""); setRenaming(true); }}>{name ?? " "}</button>
          </h1>
        )}
        {confirmDel ? (
          <span className="inline-confirm">
            <span>Delete this folder? Notes stay.</span>
            <button type="button" className="btn-text" onClick={del}>Delete</button>
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => setConfirmDel(false)}>Cancel</button>
          </span>
        ) : <button type="button" className="btn-text" onClick={() => setConfirmDel(true)}>Delete folder</button>}
      </div>
      <p className="page-sub folder-sub">Notes you filed here. Ask a question below to search only this folder.</p>
      {list && list.length > 0 && (
        <Tip id="folder-usage">
          Notes in a folder stay on Home too—removing one here only takes it out of this folder. Ask a question below to search across just these notes.
        </Tip>
      )}
      <div aria-live="assertive">{err && <div className="alert doc-alert" role="alert">{err}</div>}</div>
      {error ? <LoadError message={error} onRetry={reload} />
        : list === null ? <Loading />
        : list.length === 0 ? <div className="empty"><p>This folder is empty. On Home, hover a note and press the folder icon (Add to folder) to put it here.</p><button type="button" className="btn btn-primary" onClick={() => navigate("/")}>Go to Home</button></div>
        : <NoteList meetings={list} renderActions={(m) => (
          <button type="button" className="icon-btn act-btn txt" aria-label={`Remove ${m.title || "note"} from folder`} onClick={() => remove(m)}>Remove</button>
        )} />}
      <AskBox folderId={id} />
    </div>
  );
}
