import React, { useEffect, useState } from "react";
import { api } from "../api.js";
import { useAuth } from "../auth.jsx";

const label = (k) => k.replace(/_/g, " ").replace(/^\w/, (c) => c.toUpperCase());

function flatten(obj, prefix = "") {
  const rows = [];
  for (const [k, v] of Object.entries(obj || {})) {
    const key = prefix ? `${prefix} / ${label(k)}` : label(k);
    if (v && typeof v === "object" && !Array.isArray(v)) rows.push(...flatten(v, key));
    else rows.push([key, v]);
  }
  return rows;
}

function Value({ v }) {
  if (v === true) return <span className="badge ok">Yes</span>;
  if (v === false) return <span className="badge err">No</span>;
  if (v === null || v === undefined || v === "") return <span className="muted">-</span>;
  if (Array.isArray(v)) return v.length ? v.join(", ") : <span className="muted">none</span>;
  return String(v);
}

function KV({ data }) {
  return (
    <dl className="kv">
      {flatten(data).map(([k, v]) => <React.Fragment key={k}><dt>{k}</dt><dd><Value v={v} /></dd></React.Fragment>)}
    </dl>
  );
}

export default function Settings() {
  const { user, refresh, logout } = useAuth();
  const [name, setName] = useState(user?.full_name || "");
  const [saving, setSaving] = useState(false);
  const [fb, setFb] = useState(null);
  const [status, setStatus] = useState({ loading: true });
  const [health, setHealth] = useState(null);
  const [extToken, setExtToken] = useState("");
  const [extLoading, setExtLoading] = useState(false);
  const [extConnecting, setExtConnecting] = useState(false);
  const [extRevoking, setExtRevoking] = useState(false);
  const [extError, setExtError] = useState("");
  const [extSuccess, setExtSuccess] = useState("");

  useEffect(() => { setName(user?.full_name || ""); }, [user?.full_name]);

  const loadStatus = async () => {
    setStatus({ loading: true });
    try { setStatus({ data: await api.systemStatus() }); }
    catch (e) { setStatus({ error: e.message || "Could not load status" }); }
    try { setHealth(await api.get("/health")); } catch { setHealth(null); }
  };
  useEffect(() => { loadStatus(); }, []);

  const save = async (e) => {
    e.preventDefault();
    const full_name = name.trim();
    if (!full_name) return setFb({ ok: false, text: "Full name cannot be empty." });
    if (full_name.length > 100) return setFb({ ok: false, text: "Full name must be 100 characters or fewer." });
    setSaving(true); setFb(null);
    try { await api.patch("/system/profile", { full_name }); await refresh(); setFb({ ok: true, text: "Profile saved." }); }
    catch (ex) { setFb({ ok: false, text: ex.message || "Could not save profile" }); }
    finally { setSaving(false); }
  };

  const sendToExtension = (id, token) => new Promise((resolve) => {
    if (typeof chrome === "undefined" || !chrome.runtime || typeof chrome.runtime.sendMessage !== "function") {
      return resolve({ ok: false, error: "Chrome extension runtime is unavailable." });
    }
    try {
      chrome.runtime.sendMessage(id, { type: "zorva-connect", token }, (reply) => {
        const err = chrome.runtime.lastError;
        if (err) return resolve({ ok: false, error: err.message });
        if (reply && reply.ok) return resolve({ ok: true });
        return resolve({ ok: false, error: reply?.error || "Extension did not confirm connection." });
      });
    } catch (e) {
      resolve({ ok: false, error: e.message || "Could not message extension." });
    }
  });

  const connectExtension = async () => {
    setExtConnecting(true); setExtError(""); setExtSuccess(""); setExtToken("");
    try {
      const res = await api.post("/system/extension-token");
      const token = res?.token || "";
      const ids = Array.isArray(res?.extension_ids) ? res.extension_ids : [];
      if (!token) {
        setExtError("Could not generate extension token.");
        return;
      }
      if (typeof chrome === "undefined" || !chrome.runtime || typeof chrome.runtime.sendMessage !== "function") {
        setExtToken(token);
        setExtError("Could not reach the extension automatically from this browser. Copy the token below and paste it in Extension options.");
        return;
      }
      if (ids.length === 0) {
        setExtToken(token);
        setExtError("No extension IDs are configured on the server. Copy the token below and paste it in Extension options.");
        return;
      }
      let lastErr = "";
      for (const id of ids) {
        const r = await sendToExtension(id, token);
        if (r.ok) {
          setExtSuccess("Extension connected.");
          return;
        }
        lastErr = r.error || "Could not connect to extension.";
      }
      setExtToken(token);
      setExtError(`${lastErr} Copy the token below and paste it in Extension options.`);
    } catch (ex) {
      setExtError(ex.message || "Could not connect extension");
    } finally {
      setExtConnecting(false);
    }
  };

  const generateExtensionToken = async () => {
    setExtLoading(true); setExtError(""); setExtSuccess("");
    try {
      const res = await api.post("/system/extension-token");
      setExtToken(res?.token || "");
    } catch (ex) {
      setExtError(ex.message || "Could not generate extension token");
    } finally {
      setExtLoading(false);
    }
  };

  const revokeExtensionAccess = async () => {
    setExtRevoking(true); setExtError(""); setExtSuccess("");
    try {
      await api.post("/system/extension-token/revoke");
      setExtToken("");
      setExtSuccess("Extension access revoked.");
    } catch (ex) {
      setExtError(ex.message || "Could not revoke extension access");
    } finally {
      setExtRevoking(false);
    }
  };

  return (
    <div className="doc">
      <h1 className="doc-title">Settings</h1>
      <p className="page-sub">Your profile and the state of the Zorva services.</p>

      <form className="card" onSubmit={save} style={{ marginBottom: 24 }}>
        <h2 style={{ fontSize: 20, marginBottom: 16 }}>Profile</h2>
        <div className="field"><label htmlFor="s-name">Full name</label><input id="s-name" value={name} maxLength={100} onChange={(e) => setName(e.target.value)} /></div>
        <div className="field"><label htmlFor="s-email">Email</label><input id="s-email" value={user?.email || ""} readOnly disabled /></div>
        {fb && (fb.ok ? <p className="small" style={{ color: "var(--olive)", marginBottom: 16 }}>{fb.text}</p> : <div className="alert" style={{ marginBottom: 16 }}>{fb.text}</div>)}
        <button className="btn btn-primary" disabled={saving}>{saving ? "Saving…" : "Save changes"}</button>
      </form>

      <div className="card" style={{ marginBottom: 24 }}>
        <div className="row spread" style={{ marginBottom: 12 }}>
          <h2 style={{ fontSize: 20 }}>System status</h2>
          <button className="btn btn-ghost btn-sm" onClick={loadStatus} disabled={status.loading}>Refresh</button>
        </div>
        {status.loading && <div className="muted">Loading status…</div>}
        {status.error && <div className="alert">{status.error}</div>}
        {status.data && <KV data={status.data} />}
        {health && <>
          <h3 className="section-title" style={{ margin: "20px 0 4px" }}>Health</h3>
          <KV data={health} />
        </>}
      </div>

      <div className="card" style={{ marginBottom: 24 }}>
        <h2 style={{ fontSize: 20, marginBottom: 16 }}>Browser extension</h2>
        <p className="muted small" style={{ marginBottom: 16 }}>
          Extension tokens can only upload recordings and cannot access your notes or account settings.
        </p>
        {extToken && (
          <div className="field">
            <label htmlFor="s-ext-token">Extension token</label>
            <input id="s-ext-token" value={extToken} readOnly onFocus={(e) => e.target.select()} />
            <p className="muted small" style={{ marginTop: 6 }}>Copy it now. It is shown once and works for 30 days.</p>
          </div>
        )}
        {extError && <div className="alert" style={{ marginBottom: 16 }}>{extError}</div>}
        {extSuccess && <p className="small" style={{ color: "var(--olive)", marginBottom: 16 }}>{extSuccess}</p>}
        <div className="row" style={{ gap: 12, flexWrap: "wrap" }}>
          <button type="button" className="btn btn-primary" onClick={connectExtension} disabled={extConnecting || extLoading || extRevoking}>
            {extConnecting ? "Connecting…" : "Connect extension"}
          </button>
          <button type="button" className="btn" onClick={generateExtensionToken} disabled={extConnecting || extLoading || extRevoking}>
            {extLoading ? "Generating…" : "Generate extension token"}
          </button>
          <button type="button" className="btn" onClick={revokeExtensionAccess} disabled={extConnecting || extLoading || extRevoking}>
            {extRevoking ? "Revoking…" : "Revoke extension access"}
          </button>
        </div>
      </div>

      <div className="card row spread">
        <div><h2 style={{ fontSize: 20 }}>Session</h2><div className="muted small">Sign out of Zorva on this browser.</div></div>
        <button className="btn" onClick={logout}>Log out</button>
      </div>
    </div>
  );
}
