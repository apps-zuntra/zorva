import React, { createContext, useContext, useEffect, useState, useCallback } from "react";
import { api } from "./api.js";

const AuthCtx = createContext(null);
export const useAuth = () => useContext(AuthCtx);

export function AuthProvider({ children }) {
  const [state, setState] = useState({ loading: true, user: null });

  const refresh = useCallback(async () => {
    try {
      const s = await api.authStatus();
      setState({ loading: false, user: s.is_signed_in ? s : null });
    } catch {
      setState({ loading: false, user: null });
    }
  }, []);

  useEffect(() => { refresh(); }, [refresh]);

  const logout = useCallback(async () => {
    try { await api.logout(); } finally { window.location.href = "/login"; }
  }, []);

  return <AuthCtx.Provider value={{ ...state, refresh, logout }}>{children}</AuthCtx.Provider>;
}

// Unauthenticated users are sent to the marketing login page (outside the SPA).
export function RequireAuth({ children }) {
  const { loading, user } = useAuth();
  if (loading) return <div className="center-fill muted">Loading…</div>;
  if (!user) {
    const next = encodeURIComponent(window.location.pathname + window.location.search);
    window.location.href = `/login?next=${next}`;
    return null;
  }
  return children;
}
