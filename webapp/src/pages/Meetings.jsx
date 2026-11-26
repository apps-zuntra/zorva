import { Tip } from "../components/onboarding/Onboarding.jsx";
import React, { useCallback, useEffect, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api } from "../api.js";
import Select from "../components/ui/Select.jsx";
import Icon from "../components/Icons.jsx";
import "./meetings.css";

const PLATFORM_LABELS = { GOOGLE_MEET: "Google Meet", ZOOM: "Zoom", TEAMS: "Microsoft Teams", UNKNOWN: "Unknown" };
const DONE = ["COMPLETED", "ERROR", "STOPPED", "IDLE"];
const isActive = (s) => !DONE.includes(s);

function badgeClass(s) {
  if (s === "COMPLETED") return "ok";
  if (s === "ERROR") return "err";
  if (s === "RECORDING" || s === "IN_MEETING") return "ok";
  if (s === "STOPPED" || s === "IDLE") return "";
  return "warn";
}
const pretty = (s) => (s || "").toLowerCase().replace(/_/g, " ").replace(/^\w/, (c) => c.toUpperCase());

function detectPlatform(url) {
  let host = "";
  try { host = new URL(/^https?:\/\//i.test(url.trim()) ? url.trim() : "https://" + url.trim()).hostname.toLowerCase(); } catch { return null; }
  if (host === "meet.google.com") return "GOOGLE_MEET";
  if (host === "zoom.us" || host.endsWith(".zoom.us") || host.endsWith(".zoom.com")) return "ZOOM";
  if (host === "teams.microsoft.com" || host === "teams.live.com") return "TEAMS";
  return "UNKNOWN";
}

function validUrl(url) {
  try {
    const u = new URL(url.trim());
    return /^https?:$/.test(u.protocol) && u.hostname.includes(".");
  } catch { return false; }
}

export default function Meetings() {
  const navigate = useNavigate();
  const [url, setUrl] = useState("");
  const [accounts, setAccounts] = useState([]);
  const [accountId, setAccountId] = useState("");
  const [formError, setFormError] = useState("");
  const [submitting, setSubmitting] = useState(false);

  const [meetings, setMeetings] = useState(null);
  const [listError, setListError] = useState("");
  const timer = useRef(null);
  const alive = useRef(true);

  const platform = url.trim() ? detectPlatform(url) : null;

  const load = useCallback(async () => {
    try {
      const data = await api.get("/meetings?limit=50");
      if (!alive.current) return;
      setMeetings(Array.isArray(data) ? data : []);
      setListError("");
    } catch (e) {
      if (alive.current) setListError(e.message || "Could not load meetings.");
    }
  }, []);

  useEffect(() => {
    alive.current = true;
    load();
    api.get("/accounts").then((list) => {
      if (!alive.current || !Array.isArray(list)) return;
      setAccounts(list);
      const def = list.find((a) => a.is_default);
      if (def) setAccountId(def.id);
    }).catch(() => {});
    return () => { alive.current = false; clearTimeout(timer.current); };
  }, [load]);

  const polling = meetings && meetings.some((m) => isActive(m.status));
  useEffect(() => {
    if (!polling) return undefined;
    timer.current = setTimeout(load, 5000);
    return () => clearTimeout(timer.current);
  }, [polling, meetings, listError, load]);

  async function submit(e) {
    e.preventDefault();
    setFormError("");
    if (!url.trim()) return setFormError("Enter a meeting URL.");
    if (!validUrl(url)) return setFormError("Enter a valid URL starting with https://");
    setSubmitting(true);
    try {
      const body = { meet_url: url.trim() };
      if (platform && platform !== "UNKNOWN") body.platform = platform;
      if (accountId) body.meeting_account_id = accountId;
      const m = await api.post("/meetings", body);
      await api.post(`/meetings/${m.id}/start`);
      navigate(`/meetings/${m.id}`);
    } catch (err) {
      setFormError("Could not start the bot. Check the link and try again.");
      setSubmitting(false);
    }
  }

  const botMeetings = meetings ? meetings.filter((m) => m.meet_url) : null;

  return (
    <div className="doc meetings-page">
      <h1 className="doc-title">Join a meeting</h1>
      <p className="page-sub">Paste a meeting link and Zorva joins, listens and writes the transcript for your note.</p>
      <Tip id="join-intro"><strong>Before you start:</strong> 1) paste a Google Meet, Zoom or Teams link, 2) press <em>Start bot</em>, 3) if the meeting has a waiting room, admit &ldquo;Zorva&rdquo;. The bot keeps its mic and camera off. First time with Google Meet? Sign the bot account in once under Meeting accounts.</Tip>

      <form className="card" onSubmit={submit} noValidate>
        <h2 className="meetings-h">Send Zorva to a meeting</h2>
        <div className="meetings-form">
          <div className="field">
            <label htmlFor="meet-url">Meeting URL</label>
            <input id="meet-url" type="url" inputMode="url" placeholder="https://meet.google.com/abc-defg-hij"
              value={url} onChange={(e) => setUrl(e.target.value)} disabled={submitting} autoComplete="off" />
            {platform && (
              <div className="muted small meetings-detect">
                Detected platform: <span className="badge">{PLATFORM_LABELS[platform]}</span>
              </div>
            )}
          </div>
          <div className="field">
            <label htmlFor="meet-account">Bot account (optional)</label>
            <Select id="meet-account" label="Meeting account" value={accountId} onChange={setAccountId} disabled={submitting}
              options={[{ value: "", label: "No account", description: "Join as a guest" }, ...accounts.map((a) => ({ value: a.id, label: a.display_name || a.email, description: a.email, badge: a.is_default ? "Default" : null, avatar: (a.display_name || a.email || "?").slice(0, 1).toUpperCase() }))]} />
          </div>
        </div>
        <div aria-live="polite">{formError && <div className="alert" role="alert">{formError}</div>}</div>
        <div className="meetings-actions">
          <button type="submit" className="btn btn-primary" disabled={submitting}>
            {submitting ? <><span className="spin" />Starting...</> : <><Icon name="video" size={16} />Start bot</>}
          </button>
        </div>
      </form>

      <h2 className="meetings-h meetings-list-h">Your meetings</h2>
      <div className="meetings-list" aria-live="polite">
        {listError && (
          <div className="meetings-state">
            <div className="alert" role="alert">{listError}</div>
            <button type="button" className="btn btn-ghost btn-sm" onClick={load}>Retry</button>
          </div>
        )}
        {!listError && meetings === null && <p className="muted meetings-state">Loading meetings...</p>}
        {!listError && botMeetings && botMeetings.length === 0 && (
          <p className="muted meetings-state">No meetings yet. Paste a link above and press Start bot to send Zorva to your first one. Notes you type yourself live on Home.</p>
        )}
        {botMeetings && botMeetings.length > 0 && (
          <div>
            {botMeetings.map((m) => (
              <Link key={m.id} className="mrow" to={`/notes/${m.id}`}>
                <span className="mrow-title">{m.title || m.meet_url}</span>
                <span className="mrow-meta">
                  <span>{PLATFORM_LABELS[m.platform] || m.platform}</span>
                  <span className={`badge ${badgeClass(m.status)}`}>{pretty(m.status)}</span>
                  <span>{m.created_at ? new Date(m.created_at.replace(" ", "T")).toLocaleString(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" }) : ""}</span>
                </span>
              </Link>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
