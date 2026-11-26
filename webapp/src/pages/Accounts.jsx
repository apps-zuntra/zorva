import React, { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api.js";
import Select from "../components/ui/Select.jsx";
import Icon from "../components/Icons.jsx";
import "./accounts.css";

const PLATFORMS = { GOOGLE_MEET: "Google Meet", ZOOM: "Zoom", TEAMS: "Microsoft Teams" };
const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
const friendly = (e, fallback) => (e?.message && !/^\d{3}\b|HTTP/i.test(e.message) ? e.message : fallback);

function Check() { return <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M5 12.5l4.5 4.5L19 7" /></svg>; }
function Warn() { return <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true"><circle cx="12" cy="12" r="9" /><path d="M12 7.5v5M12 16v.1" /></svg>; }

function CardMenu({ acc, busy, onDefault, onCheck, onDelete }) {
  const [open, setOpen] = useState(false);
  const ref = useRef(null);
  useEffect(() => {
    if (!open) return undefined;
    const c = (e) => { if (!ref.current?.contains(e.target)) setOpen(false); };
    const k = (e) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("mousedown", c); document.addEventListener("keydown", k);
    return () => { document.removeEventListener("mousedown", c); document.removeEventListener("keydown", k); };
  }, [open]);
  const item = (fn) => () => { setOpen(false); fn(); };
  return (
    <div className="acc-menu" ref={ref}>
      <button type="button" className="icon-btn" aria-label={`More options for ${acc.display_name}`} title="More options" aria-haspopup="menu" aria-expanded={open} onClick={() => setOpen((v) => !v)}><Icon name="more" size={18} /></button>
      {open && (
        <div className="pop" role="menu">
          {!acc.is_default && <button type="button" role="menuitem" autoFocus onClick={item(onDefault)} disabled={!!busy}>Use by default</button>}
          {acc.platform === "GOOGLE_MEET" && <button type="button" role="menuitem" autoFocus={acc.is_default} onClick={item(onCheck)}>Check sign-in status</button>}
          <button type="button" role="menuitem" className="danger" onClick={item(onDelete)}>Delete account</button>
        </div>
      )}
    </div>
  );
}

function AccountCard({ acc, auth, onChanged, onAuthRefresh }) {
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState("");
  const [msg, setMsg] = useState(null);
  const [waiting, setWaiting] = useState(false);
  const [gaveUp, setGaveUp] = useState(false);
  const alive = useRef(true);
  useEffect(() => () => { alive.current = false; }, []);
  const meet = acc.platform === "GOOGLE_MEET";
  const signedIn = auth?.is_signed_in;

  const run = async (key, fn) => {
    setBusy(key); setMsg(null);
    try { await fn(); } catch (e) { setMsg(friendly(e, "That did not work. Please try again.")); }
    finally { if (alive.current) setBusy(""); }
  };
  const makeDefault = () => run("default", async () => { await api.patch(`/accounts/${acc.id}/default`); await onChanged(); });
  const remove = () => run("delete", async () => { await api.del(`/accounts/${acc.id}`); await onChanged(); });
  const signIn = () => run("auth", async () => {
    setGaveUp(false);
    await api.post(`/accounts/${acc.id}/auth-browser`);
    setWaiting(true);
    for (let i = 0; i < 40 && alive.current; i++) {
      await new Promise((r) => setTimeout(r, 3000));
      if (!alive.current) return;
      try {
        const s = await api.get(`/accounts/${acc.id}/auth-status`);
        if (s?.is_signed_in) { await onAuthRefresh(acc.id); setWaiting(false); return; }
      } catch { /* keep trying */ }
    }
    if (alive.current) { setWaiting(false); setGaveUp(true); await onAuthRefresh(acc.id); }
  });

  let status;
  if (!meet) status = <p className="acc-status ok"><Check />No sign-in needed. The bot joins as a guest.</p>;
  else if (auth === undefined) status = <p className="acc-status muted">Checking sign-in...</p>;
  else if (signedIn) status = <p className="acc-status ok"><Check />Signed in to Google. Ready to join Meet calls.</p>;
  else status = <p className="acc-status warn"><Warn />Not signed in yet. Google Meet may not let the bot in until you sign in.</p>;

  return (
    <div className="card acc-card">
      <div className="acc-top">
        <span className="avatar acc-av" aria-hidden="true">{(acc.display_name || "?").trim().slice(0, 2).toUpperCase()}</span>
        <div className="acc-id">
          <div className="acc-name">{acc.display_name}
            {acc.is_default && <span className="tag" title="New meetings use this account unless you pick another">Used by default</span>}
          </div>
          <div className="muted small truncate">{PLATFORMS[acc.platform] || acc.platform}{acc.email ? ` · ${acc.email}` : ""}</div>
        </div>
        <CardMenu acc={acc} busy={busy} onDefault={makeDefault} onCheck={() => { setGaveUp(false); onAuthRefresh(acc.id); }} onDelete={() => setConfirming(true)} />
      </div>
      <div aria-live="polite">
        {status}
        {waiting && <p className="acc-status muted"><span className="spin dark" />Waiting for you to sign in. We check every few seconds.</p>}
        {gaveUp && !signedIn && <p className="acc-status warn"><Warn />Still not signed in, try again.</p>}
      </div>
      {meet && !signedIn && auth !== undefined && !confirming && (
        <div className="acc-act">
          <button type="button" className="btn btn-primary" disabled={!!busy} onClick={signIn}>
            {busy === "auth" ? <><span className="spin" />Waiting for sign-in...</> : <><Icon name="video" size={16} />Sign in to Google</>}
          </button>
          <p className="muted small">A Chrome window opens on the computer that runs Zorva. Sign in there, then close the window. We detect it automatically.</p>
        </div>
      )}
      {msg && <div className="alert" role="alert">{msg}</div>}
      {confirming && (
        <div className="acc-confirm" role="alertdialog" aria-label="Confirm delete">
          <span>Remove this bot account? Past meetings keep their notes.</span>
          <button type="button" className="btn-text" disabled={!!busy} onClick={remove}>{busy === "delete" ? "Removing..." : "Yes, remove"}</button>
          <button type="button" className="btn btn-sm" disabled={!!busy} onClick={() => setConfirming(false)}>Cancel</button>
        </div>
      )}
    </div>
  );
}

function AddForm({ first, onCreated, onCancel }) {
  const [f, setF] = useState({ email: "", display_name: "", platform: "GOOGLE_MEET", is_default: false });
  const [err, setErr] = useState("");
  const [saving, setSaving] = useState(false);
  const set = (k) => (e) => setF({ ...f, [k]: e.target.type === "checkbox" ? e.target.checked : e.target.value });
  const meet = f.platform === "GOOGLE_MEET";

  const submit = async (e) => {
    e.preventDefault();
    const email = f.email.trim(), name = f.display_name.trim();
    if (!name) return setErr("Type the name people will see in the meeting.");
    if (meet || email) { if (!EMAIL_RE.test(email)) return setErr("Enter the Google email the bot signs in with, like bot@example.com."); }
    setSaving(true); setErr("");
    try {
      await api.post("/accounts", { email: email || `${name.toLowerCase().replace(/[^a-z0-9]+/g, ".")}@guest.zorva`, display_name: name, platform: f.platform, is_default: f.is_default });
      await onCreated();
    } catch (ex) { setErr(friendly(ex, "Could not add the account. Please try again.")); setSaving(false); }
  };
  return (
    <form className="card acc-form" onSubmit={submit}>
      <h2 className="section-title">{first ? "Add your first bot account" : "Add another bot account"}</h2>
      <div className="field"><label htmlFor="acc-name">Name shown in the meeting</label><input id="acc-name" value={f.display_name} onChange={set("display_name")} placeholder="Zorva Notetaker" /></div>
      <div className="field"><label htmlFor="acc-platform">Platform</label>
        <Select id="acc-platform" label="Platform" value={f.platform} onChange={(v) => setF({ ...f, platform: v })}
          options={Object.entries(PLATFORMS).map(([k, v]) => ({ value: k, label: v, avatar: v[0], description: k === "GOOGLE_MEET" ? "Bot signs in with a Google account" : "Bot joins as a guest" }))} />
      </div>
      <div className="field"><label htmlFor="acc-email">Google email (only needed for Google Meet)</label><input id="acc-email" type="email" value={f.email} onChange={set("email")} placeholder="bot@example.com" /></div>
      <div className="field"><label className="acc-check"><input type="checkbox" checked={f.is_default} onChange={set("is_default")} /> Make this the default</label>
        <p className="muted small" style={{ marginLeft: 26 }}>New meetings use the default account unless you pick another.</p></div>
      {err && <div className="alert" role="alert" style={{ marginBottom: 16 }}>{err}</div>}
      <div className="row">
        <button className="btn btn-primary" disabled={saving}>{saving ? <><span className="spin" />Adding...</> : <><Icon name="plus" size={16} />Add account</>}</button>
        <button type="button" className="btn" onClick={onCancel}>Cancel</button>
      </div>
    </form>
  );
}

export default function Accounts() {
  const [accounts, setAccounts] = useState(null);
  const [auth, setAuth] = useState({});
  const [error, setError] = useState("");
  const [adding, setAdding] = useState(false);

  const refreshAuth = useCallback(async (id) => {
    setAuth((a) => ({ ...a, [id]: undefined }));
    try { const s = await api.get(`/accounts/${id}/auth-status`); setAuth((a) => ({ ...a, [id]: s })); }
    catch { setAuth((a) => ({ ...a, [id]: { is_signed_in: false } })); }
  }, []);
  const load = useCallback(async () => {
    try {
      const list = await api.get("/accounts");
      setAccounts(list); setError(""); setAdding(false);
      list.forEach((a) => refreshAuth(a.id));
    } catch { setError("We could not load your bot accounts. Check your connection and try again."); setAccounts((x) => x || []); }
  }, [refreshAuth]);
  useEffect(() => { load(); }, [load]);

  const needsHelp = accounts && (accounts.length <= 1 || accounts.some((a) => a.platform === "GOOGLE_MEET" && auth[a.id] && !auth[a.id].is_signed_in));
  return (
    <div className="doc">
      <div className="page-head">
        <div>
          <h1 className="doc-title">Bot accounts</h1>
          <p className="page-sub">Zorva joins your meetings as a guest using one of these accounts. This is the name people see in the meeting.</p>
        </div>
        {!adding && accounts && accounts.length > 0 && <button className="btn btn-primary" onClick={() => setAdding(true)}><Icon name="plus" size={16} />Add account</button>}
      </div>
      {needsHelp && (
        <ol className="acc-steps" aria-label="How bot accounts work">
          <li><b>1</b>Sign the bot in to Google once (Google Meet only)</li>
          <li><b>2</b>Pick the account when you send the bot to a meeting</li>
          <li><b>3</b>Zorva joins under that name</li>
        </ol>
      )}
      {error && <div className="alert" role="alert" style={{ marginBottom: 16 }}>{error} <button className="btn btn-sm" onClick={load}>Try again</button></div>}
      {adding && <AddForm first={accounts?.length === 0} onCreated={load} onCancel={() => setAdding(false)} />}
      {accounts === null ? <div className="muted">Loading your accounts...</div>
        : accounts.length === 0 && !error ? (!adding && (
          <div className="empty-state">
            <p>A bot account is the identity Zorva uses to join a meeting, like a guest called "Zorva Notetaker". Add one to get started.</p>
            <button className="btn btn-primary" onClick={() => setAdding(true)}><Icon name="plus" size={16} />Add your first bot account</button>
          </div>
        )) : (
          <div className="acc-list">
            {accounts.map((a) => <AccountCard key={a.id} acc={a} auth={auth[a.id]} onChanged={load} onAuthRefresh={refreshAuth} />)}
          </div>
        )}
    </div>
  );
}
