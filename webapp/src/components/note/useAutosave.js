import { useCallback, useEffect, useRef, useState } from "react";

// Debounced autosave. Never drops text: on failure stays dirty and can be retried.
export default function useAutosave(value, save, ready, delay = 800) {
  const [state, setState] = useState("idle"); // idle | dirty | saving | saved | error
  const latest = useRef(value);
  const saved = useRef(value);
  const timer = useRef(null);
  const inflight = useRef(false);
  const saveRef = useRef(save);
  saveRef.current = save;
  latest.current = value;

  const flush = useCallback(async () => {
    clearTimeout(timer.current);
    if (inflight.current || latest.current === saved.current) return;
    inflight.current = true; setState("saving");
    const sent = latest.current;
    try {
      await saveRef.current(sent);
      saved.current = sent;
      inflight.current = false;
      if (latest.current !== sent) return flush();
      setState("saved");
    } catch {
      inflight.current = false; setState("error");
    }
  }, []);

  const markSaved = useCallback((v) => { saved.current = v; }, []);
  useEffect(() => {
    if (!ready || value === saved.current) return;
    setState("dirty");
    clearTimeout(timer.current);
    timer.current = setTimeout(flush, delay);
    return () => clearTimeout(timer.current);
  }, [value, ready, flush, delay]);
  useEffect(() => () => { if (latest.current !== saved.current) flush(); }, [flush]);
  return { state, retry: flush, markSaved };
}
