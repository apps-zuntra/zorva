const DONE = ["COMPLETED", "ERROR", "STOPPED", "IDLE"];
export const isInProgress = (s) => !!s && !DONE.includes(s);
export const PLATFORM_LABELS = { GOOGLE_MEET: "Google Meet", ZOOM: "Zoom", TEAMS: "Teams" };
export const pretty = (s) => (s || "").toLowerCase().replace(/_/g, " ").replace(/^\w/, (c) => c.toUpperCase());

export function statusBadge(s) {
  if (s === "COMPLETED") return "ok";
  if (s === "ERROR") return "err";
  if (isInProgress(s)) return "warn";
  return "";
}
export function noteTitle(m) {
  if (m.title && m.title.trim()) return m.title.trim();
  if (m.meet_url) { try { return new URL(m.meet_url).host; } catch { /* ignore */ } }
  return "Untitled note";
}
export function parseDate(v) {
  if (!v) return null;
  // The server writes naive local timestamps (datetime.now()); treat them as local time.
  const s = typeof v === "string" ? v.replace(" ", "T") : v;
  const d = new Date(s);
  return isNaN(d) ? null : d;
}
const startOfDay = (d) => new Date(d.getFullYear(), d.getMonth(), d.getDate());
export function dayLabel(d) {
  if (!d) return "Earlier";
  const diff = Math.round((startOfDay(new Date()) - startOfDay(d)) / 86400000);
  if (diff === 0) return "Today";
  if (diff === 1) return "Yesterday";
  if (diff > 1 && diff < 7) return d.toLocaleDateString(undefined, { weekday: "long" });
  return d.toLocaleDateString(undefined, { month: "short", day: "numeric", year: d.getFullYear() === new Date().getFullYear() ? undefined : "numeric" });
}
export const timeLabel = (d) => (d ? d.toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" }) : "");
export function groupByDay(list) {
  const groups = [];
  for (const m of list) {
    const label = dayLabel(parseDate(m.created_at));
    const last = groups[groups.length - 1];
    if (last && last.label === label) last.items.push(m); else groups.push({ label, items: [m] });
  }
  return groups;
}
export const notifyFolders = () => window.dispatchEvent(new Event("folders:changed"));
// api.js has no PUT helper; small local one.
export async function putJson(path) {
  const res = await fetch(path, { method: "PUT", credentials: "include" });
  if (!res.ok) {
    let d = ""; try { d = (await res.json()).detail; } catch { /* ignore */ }
    throw new Error(typeof d === "string" && d ? d : "Request failed.");
  }
}
