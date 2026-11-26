import React from "react";

export const STEPS = [
  ["LAUNCHING_BROWSER", "Launching browser"],
  ["OPENING_MEET", "Opening meeting"],
  ["PRE_JOIN", "Pre-join setup"],
  ["JOINING", "Joining"],
  ["IN_MEETING", "In meeting"],
  ["RECORDING", "Recording"],
  ["MEETING_ENDED", "Meeting ended"],
  ["TRANSCRIBING", "Transcribing"],
  ["GENERATING_NOTES", "Generating notes"],
  ["GENERATING_SUMMARY", "Generating summary"],
  ["COMPLETED", "Completed"],
];
export const TERMINAL = ["COMPLETED", "ERROR", "STOPPED"];
export const isActive = (s) => s && s !== "IDLE" && !TERMINAL.includes(s);

export default function StatusPanel({ status, error }) {
  const idx = STEPS.findIndex(([k]) => k === status);
  return (
    <section className="card md-status" aria-label="Bot status">
      <h2 className="eyebrow">Bot status</h2>
      <ol className="steps">
        {STEPS.map(([k, label], i) => {
          let cls = "";
          if (status === "COMPLETED" || (idx >= 0 && i < idx)) cls = "done";
          else if (i === idx) cls = "current";
          return (
            <li key={k} className={cls} aria-current={i === idx ? "step" : undefined}>
              <span className="dot" aria-hidden="true" />{label}
            </li>
          );
        })}
      </ol>
      {status === "ERROR" && <div className="alert" role="alert">{error || "The bot hit an error."}</div>}
      {status === "STOPPED" && <p className="muted">The bot was stopped.</p>}
    </section>
  );
}
