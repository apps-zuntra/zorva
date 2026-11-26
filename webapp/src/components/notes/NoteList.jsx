import React from "react";
import NoteRow from "./NoteRow.jsx";
import { groupByDay } from "./util.js";
import "./notes.css";

// grouped=true shows day headings. renderActions(meeting) returns extra action buttons.
export default function NoteList({ meetings, grouped = true, folders, onAddToFolder, renderActions }) {
  const rows = (items) => items.map((m) => (
    <NoteRow key={m.id} meeting={m} folders={folders} onAddToFolder={onAddToFolder}>{renderActions?.(m)}</NoteRow>
  ));
  if (!grouped) return <div>{rows(meetings)}</div>;
  return (
    <div>
      {groupByDay(meetings).map((g) => (
        <section key={g.label} aria-label={g.label}>
          <h2 className="day-head">{g.label}</h2>
          {rows(g.items)}
        </section>
      ))}
    </div>
  );
}
