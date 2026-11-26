import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../../api.js";
import { isInProgress } from "./util.js";

// Loads a meetings list; polls every 5s while any note is in progress.
export default function useMeetings(path, { poll = true } = {}) {
  const [list, setList] = useState(null);
  const [error, setError] = useState("");
  const alive = useRef(true);
  const timer = useRef(null);

  const load = useCallback(async (silent) => {
    if (!silent) { setList(null); setError(""); }
    try {
      const d = await api.get(path);
      if (!alive.current) return;
      setList(Array.isArray(d) ? d : []);
      setError("");
    } catch (e) {
      if (!alive.current) return;
      if (!silent) setError(e.message || "Could not load notes.");
    }
  }, [path]);

  useEffect(() => {
    alive.current = true;
    load(false);
    return () => { alive.current = false; clearTimeout(timer.current); };
  }, [load]);

  const busy = poll && !!list && list.some((m) => isInProgress(m.status));
  useEffect(() => {
    if (!busy) return undefined;
    const id = setInterval(() => load(true), 5000);
    return () => clearInterval(id);
  }, [busy, load]);

  return { list, setList, error, reload: () => load(false) };
}
