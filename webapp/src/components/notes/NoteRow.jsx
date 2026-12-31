import React, { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import Icon from "../Icons.jsx";
import { PLATFORM_LABELS, noteTitle, parseDate, timeLabel, statusBadge, pretty } from "./util.js";
import "./notes.css";

// Row = link to the note + hover actions. `children` renders extra action buttons.
export default function NoteRow({ meeting: m, folders, onAddToFolder, children }) {
  const [menu, setMenu] = useState(false);
  const ref = useRef(null);
  useEffect(() => {
    if (!menu) return undefined;
    const close = (e) => { if (e.type === "keydown" ? e.key === "Escape" : !ref.current?.contains(e.target)) setMenu(false); };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", close);
    return () => { document.removeEventListener("mousedown", close); document.removeEventListener("keydown", close); };
  }, [menu]);
  const t = timeLabel(parseDate(m.created_at));
  const preview = (m.my_notes || "").split("\n").map((l) => l.replace(/^[\s#>*\-\u2022]+/, "").trim()).find(Boolean) || "";
  const plat = PLATFORM_LABELS[m.platform];
  return (
    <div className="nrow" ref={ref}>
      <Link className="note-row" to={`/notes/${m.id}`}>
        <span className="nrow-main">
          <span className="nrow-title truncate">{noteTitle(m)}</span>
          {preview && <span className="nrow-prev truncate">{preview}</span>}
        </span>
        <span className="nrow-meta">
          {m.notes_path && <span className="badge enh">Enhanced</span>}
          {plat && <span className="chip">{plat}</span>}
          {t && <span>{t}</span>}
          {m.status && m.status !== "IDLE" && <span className={`badge ${statusBadge(m.status)}`}>{pretty(m.status)}</span>}
        </span>
      </Link>
      <div className={"nrow-actions" + (menu ? " open" : "")}>
        {onAddToFolder && (
          <button type="button" className="icon-btn act-btn" title="Add to folder" aria-label={`Add ${noteTitle(m)} to folder`} aria-haspopup="menu" aria-expanded={menu} onClick={() => setMenu((v) => !v)}>
            <Icon name="folderplus" size={16} />
          </button>
        )}
        {children}
      </div>
      {menu && (
        <div className="menu" role="menu">
          {(!folders || folders.length === 0) && <div className="menu-head muted">No folders yet. Create one in the sidebar.</div>}
          {(folders || []).map((f) => (
            <button type="button" role="menuitem" key={f.id} onClick={() => { setMenu(false); onAddToFolder(f, m); }}>{f.name}</button>
          ))}
        </div>
      )}
    </div>
  );
}
