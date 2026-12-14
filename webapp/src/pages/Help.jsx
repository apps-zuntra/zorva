import React, { useState } from "react";
import { Link } from "react-router-dom";
import { useAuth } from "../auth.jsx";
import { resetUserTips } from "../components/onboarding/Onboarding.jsx";
import { useTour } from "../components/onboarding/TourContext.jsx";
import "../components/onboarding/onboarding.css";

export default function Help() {
  const { user } = useAuth();
  const tour = useTour();
  const [tipsReset, setTipsReset] = useState(false);
  return (
    <div className="doc help">
      <h1 className="doc-title">Quick guide</h1>
      <p className="page-sub">Everything you need to get your first good notes, in two minutes.</p>

      <h2>The idea</h2>
      <p>You write a few private lines while a meeting happens. Zorva records the conversation as a transcript, then merges your lines with the transcript into tidy notes. Your own words stay at the centre, and you can check any line against what was actually said.</p>

      <h2>Start in three steps</h2>
      <ol>
        <li><strong>Make a note.</strong> Press <em>+ New note</em> in the sidebar. Type under <em>My notes</em>. It saves by itself.</li>
        <li><strong>Add the conversation (optional).</strong> Go to <Link to="/join">Join a meeting</Link>, paste a Google Meet, Zoom or Teams link and press <em>Start bot</em>. Zorva joins as a guest with mic and camera off and writes the transcript.</li>
        <li><strong>Press Enhance.</strong> At the bottom of the note, pick a template (for example 1:1 or Standup) and press <em>Enhance</em>. Open the <em>Enhanced</em> tab to read the result.</li>
      </ol>

      <h2>Words you will see</h2>
      <ul>
        <li><strong>My notes</strong>: your private, typed notes.</li>
        <li><strong>Enhanced</strong>: the clean notes Zorva writes from your notes plus the transcript. Lines that came from your own typing have a dark bar on the left.</li>
        <li><strong>Show source</strong> (magnifier on a line): the quotes behind that line. Click a quote to jump to it in the transcript.</li>
        <li><strong>Transcript</strong>: the waveform button on a note opens the full conversation on the right.</li>
        <li><strong>Templates</strong>: the layout of the finished notes (decisions, action items and so on).</li>
        <li><strong>Folders</strong>: group related notes. Use the + next to Folders in the sidebar.</li>
        <li><strong>Ask your notes</strong>: ask a question across everything you have written, for example &ldquo;What did we decide about pricing?&rdquo;.</li>
      </ul>

      <h2>Common questions</h2>
      <details><summary>Enhance says AI is not configured</summary><p>The AI features need a Gemini API key on the server (<code>GEMINI_API_KEY</code>). Your notes and transcripts still work without it. Ask whoever runs your Zorva server to add the key.</p></details>
      <details><summary>The bot cannot join my meeting</summary><p>Check the link is complete and the meeting has started. Some meetings put guests in a waiting room, so admit &ldquo;Zorva&rdquo; from the host side. For Google Meet, authenticate the bot account once under <Link to="/accounts">Meeting accounts</Link>.</p></details>
      <details><summary>Can I use Zorva without sending the bot?</summary><p>Yes. Make a note and type. You can press Enhance on your typed notes alone, but a transcript makes the result much richer.</p></details>
      <details><summary>I deleted a note by mistake</summary><p>Open <Link to="/trash">Trash</Link> in the sidebar and press Restore.</p></details>
      <details><summary>How do I get my notes out?</summary><p>Open a note and use <em>Export</em> to download Markdown, JSON or a ZIP.</p></details>

      <div className="help-actions">
        <Link className="btn btn-primary" to="/">Back to my notes</Link>
        {tour && (
          <button type="button" className="btn" onClick={() => tour.startTour(0)}>
            Replay guided tour
          </button>
        )}
        <button
          type="button"
          className="btn"
          onClick={() => { resetUserTips(user?.id); setTipsReset(true); }}
        >
          {tipsReset ? "Tips restored" : "Show dismissed tips"}
        </button>
      </div>
    </div>
  );
}
