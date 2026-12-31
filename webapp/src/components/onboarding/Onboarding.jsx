import React, { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api } from "../../api.js";
import { useAuth } from "../../auth.jsx";
import Icon from "../Icons.jsx";
import { SAMPLE_TITLE, SAMPLE_NOTES, useTour } from "./TourContext.jsx";
import "./onboarding.css";

const WORKFLOW_STEPS = [
  {
    key: "mine",
    title: "My notes",
    desc: "Capture rough thoughts.",
    icon: (
      <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        <path d="M4 7h16M4 12h10M4 17h13" />
      </svg>
    ),
  },
  {
    key: "enhance",
    title: "Enhance",
    desc: "Organise notes using an AI template.",
    icon: (
      <svg width="16" height="16" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
        <path d="M10 3l1.9 5.1L17 10l-5.1 1.9L10 17l-1.9-5.1L3 10l5.1-1.9L10 3zM18 14l.9 2.1L21 17l-2.1.9L18 20l-.9-2.1L15 17l2.1-.9L18 14z" />
      </svg>
    ),
  },
  {
    key: "enhanced",
    title: "Enhanced",
    desc: "View the structured result.",
    icon: (
      <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        <rect x="4" y="4" width="16" height="16" rx="3" />
        <path d="M8 9.5h8M8 13.5h8M8 17.5h5" />
      </svg>
    ),
  },
];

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
  const tour = useTour();
  return (
    <section className="ob-welcome" aria-labelledby="ob-title">
      <header className="ob-hero">
        <span className="ob-kicker">Getting started</span>
        <h1 id="ob-title" className="ob-title">Welcome to Zorva</h1>
        <p className="ob-lead">Zorva is a calm notepad for meetings. Write rough lines while a call happens, then let Zorva combine them with the transcript into structured notes.</p>
        {tour && (
          <div className="ob-hero-actions">
            <button type="button" className="btn btn-primary btn-sm" onClick={() => tour.startTour(0)}>
              Take a 1-minute tour
            </button>
          </div>
        )}
      </header>

      <div className="ob-flow" role="region" aria-label="How Zorva turns notes into summaries">
        <div className="ob-flow-head">
          <span className="ob-flow-label">How it works</span>
        </div>
        <ol className="ob-flow-grid">
          {WORKFLOW_STEPS.map((step, idx) => (
            <React.Fragment key={step.key}>
              <li className="ob-flow-step">
                <span className={`ob-flow-ico ob-flow-ico-${step.key}`}>{step.icon}</span>
                <div className="ob-flow-copy">
                  <strong className="ob-flow-title">{step.title}</strong>
                  <span className="ob-flow-desc">{step.desc}</span>
                </div>
              </li>
              {idx < WORKFLOW_STEPS.length - 1 && (
                <li className="ob-flow-sep" aria-hidden="true">
                  <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
                    <path d="M5 12h14m-5-5 5 5-5 5" />
                  </svg>
                </li>
              )}
            </React.Fragment>
          ))}
        </ol>
      </div>

      <div className="ob-section-head">
        <h2 className="ob-section-title">Choose how you want to start</h2>
      </div>

      <div className="ob-cards">
        <button type="button" className="ob-card ob-card-primary" onClick={onNewNote}>
          <span className="ob-card-top">
            <span className="ob-num">1</span>
            <span className="ob-ico" aria-hidden="true"><Icon name="plus" size={16} /></span>
          </span>
          <strong className="ob-card-title">Write a note</strong>
          <span className="ob-card-desc">Open a blank page and type during any meeting, call or class. No setup needed.</span>
          <span className="ob-go">Start writing <span className="ob-arrow" aria-hidden="true">→</span></span>
        </button>

        <Link className="ob-card" to="/join">
          <span className="ob-card-top">
            <span className="ob-num">2</span>
            <span className="ob-ico" aria-hidden="true"><Icon name="video" size={16} /></span>
          </span>
          <strong className="ob-card-title">Send Zorva to a meeting</strong>
          <span className="ob-card-desc">Paste a Google Meet, Zoom or Teams link. Zorva joins, listens and writes the transcript for you.</span>
          <span className="ob-go">Paste a link <span className="ob-arrow" aria-hidden="true">→</span></span>
        </Link>

        <button type="button" className="ob-card" onClick={sample.create} disabled={sample.busy}>
          <span className="ob-card-top">
            <span className="ob-num">3</span>
            <span className="ob-ico" aria-hidden="true"><Icon name="chat" size={16} /></span>
          </span>
          <strong className="ob-card-title">Try a sample note</strong>
          <span className="ob-card-desc">Open a pre-filled note in the editor and test Enhance with nothing to set up.</span>
          <span className="ob-go">{sample.busy ? "Creating…" : <>Open the sample <span className="ob-arrow" aria-hidden="true">→</span></>}</span>
        </button>
      </div>

      {sample.error && <div className="alert ob-alert" role="alert">{sample.error}</div>}
      <p className="ob-foot">New here? Read the <Link to="/help">quick guide</Link> (2 minutes).</p>
    </section>
  );
}

const KEY = (uid) => `zorva.checklist.dismissed.${uid || "me"}`;
export function Checklist({ notes, folders, userId }) {
  const tour = useTour();
  const [dismissed, setDismissed] = useState(() => { try { return localStorage.getItem(KEY(userId)) === "1"; } catch { return false; } });
  const [completedOpen, setCompletedOpen] = useState(false);
  useEffect(() => {
    try { setDismissed(localStorage.getItem(KEY(userId)) === "1"); } catch { setDismissed(false); }
    setCompletedOpen(false);
  }, [userId]);

  const typed = notes.some((n) => (n.my_notes || "").trim().length > 0);
  const enhanced = notes.some((n) => !!n.notes_path);
  const joined = notes.some((n) => !!n.meet_url);
  const firstUntyped = notes.find((n) => !(n.my_notes || "").trim()) || notes[0];
  const enhanceTarget = notes.find((n) => (n.my_notes || "").trim().length > 0) || notes[0];
  const openNewFolder = () => window.dispatchEvent(new Event("folders:focus-new"));

  const steps = [
    { done: notes.length > 0, label: "Create your first note", to: null },
    { done: typed, label: "Type something in My notes", to: firstUntyped ? `/notes/${firstUntyped.id}` : "/", hint: "Open a note and write a few lines." },
    { done: enhanced, label: "Press Enhance on a note", to: enhanceTarget ? `/notes/${enhanceTarget.id}` : "/", hint: "Uses your typed notes, with or without a transcript." },
    { done: folders.length > 0, label: "Make a folder to stay organised", action: openNewFolder, hint: "Opens + New folder in the sidebar." },
    { done: joined, label: "Send Zorva to a meeting (optional)", to: "/join", hint: "Or skip if you only take personal notes." },
  ];
  const doneCount = steps.filter((s) => s.done).length;
  const completed = doneCount === steps.length;

  const hide = () => {
    if (completed) {
      setCompletedOpen(false);
      return;
    }
    try { localStorage.setItem(KEY(userId), "1"); } catch {}
    setDismissed(true);
  };
  const reopen = () => {
    if (completed) {
      setCompletedOpen(true);
      return;
    }
    try { localStorage.removeItem(KEY(userId)); } catch {}
    setDismissed(false);
  };

  if (completed && !completedOpen) {
    return (
      <div className="ob-check-restore ob-check-complete" role="region" aria-label="Onboarding complete">
        <div className="ob-check-title-wrap">
          <span className="ob-done-badge" aria-hidden="true">✓</span>
          <strong>You&apos;re all set</strong>
          <span className="ob-check-count">{doneCount} of {steps.length} complete</span>
        </div>
        <div className="ob-check-tools">
          {tour && (
            <button type="button" className="ob-tour-link" onClick={() => tour.startTour(0)}>
              Guided tour
            </button>
          )}
          <button type="button" className="btn btn-sm ob-restore-btn" onClick={reopen}>
            Show checklist
          </button>
        </div>
      </div>
    );
  }

  if (!completed && dismissed) {
    return (
      <div className="ob-check-restore" role="region" aria-label="Getting started checklist">
        <div className="ob-check-title-wrap">
          <strong>Getting started</strong>
          <span className="ob-check-count">{doneCount} of {steps.length} complete</span>
        </div>
        <div className="ob-check-tools">
          {tour && (
            <button type="button" className="ob-tour-link" onClick={() => tour.startTour(0)}>
              Guided tour
            </button>
          )}
          <button type="button" className="btn btn-sm ob-restore-btn" onClick={reopen}>
            Show checklist
          </button>
        </div>
      </div>
    );
  }

  return (
    <aside className="ob-check" aria-label="Getting started checklist">
      <div className="ob-check-head">
        <div className="ob-check-title-wrap">
          <strong>{completed ? "You're all set" : "Getting started"}</strong>
          <span className="ob-check-count">{doneCount} of {steps.length} complete</span>
        </div>
        <div className="ob-check-tools">
          {tour && (
            <button type="button" className="ob-tour-link" onClick={() => tour.startTour(0)}>
              Guided tour
            </button>
          )}
          <button type="button" className="icon-btn ob-dismiss" aria-label="Hide checklist" title="Hide checklist" onClick={hide}>
            <Icon name="x" size={14} />
          </button>
        </div>
      </div>
      <div className="ob-bar" role="progressbar" aria-valuemin={0} aria-valuemax={steps.length} aria-valuenow={doneCount}><span style={{ width: `${(doneCount / steps.length) * 100}%` }} /></div>
      <ul>
        {steps.map((s) => (
          <li key={s.label} className={s.done ? "done" : ""}>
            <span className="ob-tick" aria-hidden="true">{s.done ? "✓" : ""}</span>
            <span className="ob-step-body">
              <span className="ob-step-label">
                {s.to && !s.done ? <Link to={s.to}>{s.label}</Link>
                  : s.action && !s.done ? <button type="button" className="ob-step-btn" onClick={s.action}>{s.label}</button>
                  : s.label}
              </span>
              {!s.done && s.hint && <span className="ob-step-hint">{s.hint}</span>}
            </span>
          </li>
        ))}
      </ul>
    </aside>
  );
}

const TIP_KEY = (id, uid) => `zorva.tip.${id}.${uid || "me"}`;
export function resetUserTips(uid) {
  const suffix = `.${uid || "me"}`;
  try {
    for (let i = localStorage.length - 1; i >= 0; i -= 1) {
      const k = localStorage.key(i);
      if (k && k.startsWith("zorva.tip.") && k.endsWith(suffix)) {
        localStorage.removeItem(k);
      }
    }
  } catch {}
}

export function Tip({ id, userId, children }) {
  const auth = useAuth();
  const uid = userId || auth?.user?.id || "me";
  const k = TIP_KEY(id, uid);
  const [hidden, setHidden] = useState(() => { try { return localStorage.getItem(k) === "1"; } catch { return false; } });
  useEffect(() => {
    try { setHidden(localStorage.getItem(k) === "1"); } catch { setHidden(false); }
  }, [k]);
  if (hidden) return null;
  return (
    <div className="ob-tip" role="note">
      <span className="ob-tip-ico" aria-hidden="true">
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round">
          <circle cx="12" cy="12" r="9" />
          <path d="M12 11v5M12 8h.01" />
        </svg>
      </span>
      <span className="ob-tip-text">{children}</span>
      <button type="button" className="icon-btn ob-dismiss" aria-label="Dismiss tip" title="Dismiss tip" onClick={() => { try { localStorage.setItem(k, "1"); } catch {} setHidden(true); }}>
        <Icon name="x" size={14} />
      </button>
    </div>
  );
}
