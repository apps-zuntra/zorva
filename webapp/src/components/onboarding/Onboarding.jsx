import React, { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api } from "../../api.js";
import "./onboarding.css";

const SAMPLE_TITLE = "Sample: product sync";
const SAMPLE_NOTES = `Product sync, Thursday
- Launch date: end of month (Dana to confirm)
- Pricing page needs the annual toggle fixed
- Question: do we offer a free plan for students?

Tip: this is your private notepad. Jot things down like this while a meeting runs.
When it ends, press Enhance (bottom of the page) and Zorva turns these lines plus the
transcript into clean notes, and shows the exact quote behind every line.`;

export function useSampleNote() {
  const navigate = useNavigate();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const create = async () => {
    setBusy(true); setError("");
    try {
      const m = await api.post("/meetings", { title: SAMPLE_TITLE });
      await api.patch(`/meetings/${m.id}`, { title: SAMPLE_TITLE, my_notes: SAMPLE_NOTES });
      navigate(`/notes/${m.id}`);
    } catch (e) { setError(e.message || "Could not create the sample note."); setBusy(false); }
  };
  return { create, busy, error };
}

export function Welcome({ onNewNote }) {
  const sample = useSampleNote();
  return (
    <section className="ob-welcome" aria-labelledby="ob-title">
      <h2 id="ob-title" className="ob-title">Welcome to Zorva</h2>
      <p className="ob-lead">Zorva is a notepad for meetings. You write a few lines, Zorva listens and turns it all into clean notes. Pick how you want to start:</p>
      <div className="ob-cards">
        <button type="button" className="ob-card" onClick={onNewNote}>
          <span className="ob-num">1</span>
          <strong>Write a note</strong>
          <span>Open a blank page and type while you are in any meeting, call or class. No setup needed.</span>
          <span className="ob-go">Start writing →</span>
        </button>
        <Link className="ob-card" to="/join">
          <span className="ob-num">2</span>
          <strong>Send Zorva to a meeting</strong>
          <span>Paste a Google Meet, Zoom or Teams link. Zorva joins, listens and writes the transcript for you.</span>
          <span className="ob-go">Paste a link →</span>
        </Link>
        <button type="button" className="ob-card" onClick={sample.create} disabled={sample.busy}>
          <span className="ob-num">3</span>
          <strong>Try a sample note</strong>
          <span>See what a finished note looks like and how the editor works, with nothing to set up.</span>
          <span className="ob-go">{sample.busy ? "Creating…" : "Open the sample →"}</span>
        </button>
      </div>
      {sample.error && <div className="alert" role="alert">{sample.error}</div>}
      <p className="ob-foot">New here? Read the <Link to="/help">quick guide</Link> (2 minutes).</p>
    </section>
  );
}

const KEY = (uid) => `zorva.checklist.dismissed.${uid || "me"}`;
export function Checklist({ notes, folders, userId }) {
  const [dismissed, setDismissed] = useState(() => { try { return localStorage.getItem(KEY(userId)) === "1"; } catch { return false; } });
  const typed = notes.some((n) => (n.my_notes || "").trim().length > 0);
  const enhanced = notes.some((n) => !!n.notes_path);
  const joined = notes.some((n) => !!n.meet_url);
  const steps = [
    { done: notes.length > 0, label: "Create your first note", to: null },
    { done: typed, label: "Type something in My notes", to: notes[0] ? `/notes/${notes[0].id}` : "/", hint: "Open a note and write a few lines." },
    { done: joined, label: "Send Zorva to a meeting", to: "/join" },
    { done: enhanced, label: "Press Enhance on a note", to: notes[0] ? `/notes/${notes[0].id}` : "/", hint: "Needs a transcript or some typed notes." },
    { done: folders.length > 0, label: "Make a folder to stay organised", to: "/help", hint: "Use the + next to Folders in the sidebar." },
  ];
  const doneCount = steps.filter((s) => s.done).length;
  if (dismissed || doneCount === steps.length) return null;
  const dismiss = () => { try { localStorage.setItem(KEY(userId), "1"); } catch {} setDismissed(true); };
  return (
    <aside className="ob-check" aria-label="Getting started checklist">
      <div className="ob-check-head">
        <strong>Getting started · {doneCount} of {steps.length}</strong>
        <button type="button" className="icon-btn" aria-label="Hide checklist" onClick={dismiss}>✕</button>
      </div>
      <div className="ob-bar" role="progressbar" aria-valuemin={0} aria-valuemax={steps.length} aria-valuenow={doneCount}><span style={{ width: `${(doneCount / steps.length) * 100}%` }} /></div>
      <ul>
        {steps.map((s) => (
          <li key={s.label} className={s.done ? "done" : ""}>
            <span className="ob-tick" aria-hidden="true">{s.done ? "✓" : ""}</span>
            <span>{s.to && !s.done ? <Link to={s.to}>{s.label}</Link> : s.label}{!s.done && s.hint && <span className="muted small"> · {s.hint}</span>}</span>
          </li>
        ))}
      </ul>
    </aside>
  );
}

export function Tip({ id, children }) {
  const k = `zorva.tip.${id}`;
  const [hidden, setHidden] = useState(() => { try { return localStorage.getItem(k) === "1"; } catch { return false; } });
  if (hidden) return null;
  return (
    <div className="ob-tip" role="note">
      <span>{children}</span>
      <button type="button" className="icon-btn" aria-label="Dismiss tip" onClick={() => { try { localStorage.setItem(k, "1"); } catch {} setHidden(true); }}>✕</button>
    </div>
  );
}
