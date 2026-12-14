import React from "react";
import { Routes, Route, Navigate, useParams } from "react-router-dom";
import { AuthProvider, RequireAuth } from "./auth.jsx";
import { TourProvider } from "./components/onboarding/TourContext.jsx";
import TourOverlay from "./components/onboarding/TourOverlay.jsx";
import Layout from "./components/Layout.jsx";
import Home from "./pages/Home.jsx";
import Note from "./pages/Note.jsx";
import Folder from "./pages/Folder.jsx";
import Trash from "./pages/Trash.jsx";
import Search from "./pages/Search.jsx";
import Chat from "./pages/Chat.jsx";
import Meetings from "./pages/Meetings.jsx";
import Accounts from "./pages/Accounts.jsx";
import Help from "./pages/Help.jsx";
import Settings from "./pages/Settings.jsx";

function LegacyMeetingRedirect() {
  const { id } = useParams();
  return <Navigate to={`/notes/${id}`} replace />;
}

export default function App() {
  return (
    <AuthProvider>
      <RequireAuth>
        <TourProvider>
          <Layout>
            <Routes>
              <Route path="/" element={<Home />} />
              <Route path="/notes/:id" element={<Note />} />
              <Route path="/folders/:id" element={<Folder />} />
              <Route path="/trash" element={<Trash />} />
              <Route path="/search" element={<Search />} />
              <Route path="/chat" element={<Chat />} />
              <Route path="/join" element={<Meetings />} />
              <Route path="/meetings" element={<Navigate to="/join" replace />} />
              <Route path="/meetings/:id" element={<LegacyMeetingRedirect />} />
              <Route path="/accounts" element={<Accounts />} />
              <Route path="/help" element={<Help />} />
              <Route path="/settings" element={<Settings />} />
              <Route path="*" element={<Navigate to="/" replace />} />
            </Routes>
          </Layout>
          <TourOverlay />
        </TourProvider>
      </RequireAuth>
    </AuthProvider>
  );
}
