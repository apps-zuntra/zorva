import React, { useCallback, useEffect, useRef, useState } from "react";
import { NavLink, useLocation, useNavigate } from "react-router-dom";
import { useAuth } from "../auth.jsx";
import { api } from "../api.js";
import Icon from "./Icons.jsx";
import { useTour } from "./onboarding/TourContext.jsx";

// Calm document-first shell. Other pages refresh the folder list with
// window.dispatchEvent(new Event("folders:changed")).
const isMac = typeof navigator !== "undefined" && /Mac|iPhone|iPad/.test(navigator.platform || navigator.userAgent || "");
const cls = ({ isActive }) => "nav-item" + (isActive ? " active" : "");

export default function Layout({ children }) {
  const { user, logout } = useAuth();
  const tour = useTour();
  const navigate = useNavigate();
  const loc = useLocation();
  const [folders, setFolders] = useState([]);
  const [collapsed, setCollapsed] = useState(false);
  const [open, setOpen] = useState(false);
  const [adding, setAdding] = useState(false);
  const [newName, setNewName] = useState("");
  const [q, setQ] = useState("");
  const [userMenu, setUserMenu] = useState(false);
  const searchRef = useRef(null);
  const userRef = useRef(null);

  const loadFolders = useCallback(async () => {
    try { setFolders(await api.get("/folders")); } catch { setFolders([]); }
  }, []);
  useEffect(() => {
    loadFolders();
    window.addEventListener("folders:changed", loadFolders);
    const focusFolder = () => { setCollapsed(false); setOpen(true); setAdding(true); };
    window.addEventListener("folders:focus-new", focusFolder);
    return () => {
      window.removeEventListener("folders:changed", loadFolders);
      window.removeEventListener("folders:focus-new", focusFolder);
    };
  }, [loadFolders]);

  useEffect(() => { setOpen(false); }, [loc.pathname]);

  useEffect(() => {
    const onKey = (e) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setCollapsed(false); setOpen(true);
        setTimeout(() => searchRef.current?.focus(), 30);
      } else if (e.key === "Escape") { setOpen(false); setUserMenu(false); }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
  useEffect(() => {
    if (!userMenu) return undefined;
    const close = (e) => { if (!userRef.current?.contains(e.target)) setUserMenu(false); };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, [userMenu]);

  const newNote = async () => {
    try {
      const m = await api.post("/meetings", {});
      navigate(`/notes/${m.id}`);
    } catch (e) { alert(e.message); }
  };
  const addFolder = async (e) => {
    e.preventDefault();
    const name = newName.trim();
    if (!name) return;
    try {
      await api.post("/folders", { name });
      setNewName("");
      setAdding(false);
      loadFolders();
      window.dispatchEvent(new Event("folders:changed"));
    } catch (err) { alert(err.message); }
  };
  const submitSearch = (e) => {
    e.preventDefault();
    if (q.trim()) navigate(`/search?q=${encodeURIComponent(q.trim())}`);
  };
  const name = user?.full_name || user?.email || "";
  const initials = (name.match(/\b\w/g) || ["Z"]).slice(0, 2).join("").toUpperCase();

  const effectiveCollapsed = collapsed && !tour?.tourSidebarOpen;
  const effectiveOpen = open || !!tour?.tourSidebarOpen;

  return (
    <div className={"shell" + (effectiveCollapsed ? " collapsed" : "") + (effectiveOpen ? " open" : "")}>
      <button type="button" className="icon-btn menu-btn" aria-label="Open menu" aria-expanded={open} onClick={() => setOpen(true)}><Icon name="menu" size={18} /></button>
      {effectiveCollapsed && (
        <button type="button" className="icon-btn expand-btn" aria-label="Expand sidebar" title="Expand sidebar" aria-expanded={false} onClick={() => setCollapsed(false)}>
          <Icon name="panel" size={17} />
        </button>
      )}
      {open && <button type="button" className="scrim" aria-label="Close menu" onClick={() => setOpen(false)} />}
      <aside className="sidebar" aria-label="Sidebar">
        <div className="side-top">
          <a className="brand" href="/">Zorva</a>
          <button type="button" className="icon-btn" aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"} title={open ? "Close menu" : collapsed ? "Expand sidebar" : "Collapse sidebar"} aria-expanded={!effectiveCollapsed} onClick={() => (open ? setOpen(false) : setCollapsed((c) => !c))}>
            <Icon name="panel" size={17} />
          </button>
        </div>
        <div className="side-actions">
          <button type="button" className="new-note" onClick={newNote}><Icon name="plus" size={15} />New note</button>
        </div>
        <form onSubmit={submitSearch} role="search" className="side-searchwrap">
          <Icon name="search" size={15} />
          <input ref={searchRef} className="side-search" type="search" placeholder="Search" aria-label="Search notes" aria-keyshortcuts="Control+K Meta+K" value={q} onChange={(e) => setQ(e.target.value)} />
          <span className="kbd" aria-hidden="true">{isMac ? "⌘K" : "Ctrl K"}</span>
        </form>
        <nav className="side-nav" aria-label="Main">
          <NavLink end to="/" className={cls} title="All your notes"><Icon name="home" />Home</NavLink>
          <NavLink to="/chat" className={cls} title="Ask a question across all your notes"><Icon name="chat" />Ask your notes</NavLink>
          <NavLink to="/join" className={cls} title="Paste a Meet, Zoom or Teams link and let Zorva join and transcribe"><Icon name="video" />Join a meeting</NavLink>
        </nav>
        <div className="side-section">
          <div className="side-section-head">
            <span className="side-label">Folders</span>
            <button className="icon-btn" aria-label="New folder" onClick={() => setAdding((a) => !a)}><Icon name="plus" size={15} /></button>
          </div>
          {adding && (
            <form onSubmit={addFolder} style={{ padding: "2px 4px 6px" }}><input autoFocus placeholder="Folder name" aria-label="Folder name" value={newName} onChange={(e) => setNewName(e.target.value)} onKeyDown={(e) => e.key === "Escape" && setAdding(false)} /></form>
          )}
          <nav className="side-nav" aria-label="Folders">
            {folders.length === 0 && !adding && <div className="muted small side-empty">No folders yet — click + to group notes by topic.</div>}
            {folders.map((f) => (
              <NavLink key={f.id} to={`/folders/${f.id}`} className={cls}>
                <Icon name="folder" />
                <span className="truncate">{f.name}</span>
                {typeof f.note_count === "number" && <span className="nav-count">{f.note_count}</span>}
              </NavLink>
            ))}
          </nav>
        </div>
        <div className="side-spacer" />
        <nav className="side-nav" aria-label="More">
          <NavLink to="/trash" className={cls} title="Notes you deleted. Restore them any time"><Icon name="trash" />Trash</NavLink>
          <NavLink to="/accounts" className={cls} title="Accounts the bot uses to join meetings"><Icon name="bot" />Bot accounts</NavLink>
          <NavLink to="/help" className={cls} title="A two-minute guide to Zorva"><Icon name="help" />Need help?</NavLink>
          <NavLink to="/settings" className={cls} title="Your profile and sign out"><Icon name="settings" />Settings</NavLink>
        </nav>
        <div className="side-user" ref={userRef}>
          <span className="avatar" aria-hidden="true">{initials}</span>
          <span className="side-user-name truncate">{name}</span>
          <button type="button" className="icon-btn" aria-label="Account menu" aria-haspopup="menu" aria-expanded={userMenu} onClick={() => setUserMenu((v) => !v)}><Icon name="more" size={18} /></button>
          {userMenu && (
            <div className="pop" role="menu">
              <button type="button" role="menuitem" autoFocus onClick={logout}>Log out</button>
            </div>
          )}
        </div>
      </aside>
      <main className="content">{children}</main>
    </div>
  );
}
