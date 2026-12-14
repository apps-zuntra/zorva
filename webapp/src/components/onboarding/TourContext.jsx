import React, { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { useAuth } from "../../auth.jsx";
import { api } from "../../api.js";

export const SAMPLE_TITLE = "Sample: product sync";
export const SAMPLE_NOTES = `Product sync, Thursday
- Launch date: end of month (Dana to confirm)
- Pricing page needs the annual toggle fixed
- Question: do we offer a free plan for students?

Tip: this is your private notepad. Jot things down like this while a meeting runs.
When it ends, press Enhance (bottom of the page) and Zorva turns these lines plus the
transcript into clean notes, and shows the exact quote behind every line.`;

const PRACTICE_TITLE = "Practice: guided tour";

export const TOUR_STEPS = [
  {
    id: "welcome",
    kicker: "Step 1 of 7 · Welcome",
    title: "Hi! I'm Zorva, your meeting notepad.",
    body: "Learn by doing in about a minute: you'll jot a quick line in My notes, pick a template, and watch Enhance turn it into structured notes.",
    mood: "happy",
    selector: null,
    placement: "center",
    sidebarOpen: false,
    route: "/",
    requiresAction: false,
  },
  {
    id: "explore",
    kicker: "Step 2 of 7 · Explore",
    title: "Your workspace sidebar",
    body: "Use + New note anytime, search notes with Ctrl+K, ask questions across notes, send Zorva to a call via Join a meeting, or group notes into Folders. Next, we'll open a blank practice note so your own notes stay untouched.",
    mood: "curious",
    selector: "aside.sidebar",
    placement: "right",
    sidebarOpen: true,
    route: "/",
    requiresAction: false,
    nextLabel: "Open practice note",
  },
  {
    id: "my-notes",
    kicker: "Step 3 of 7 · Task 1",
    title: "Type a thought in My notes",
    body: "My notes is your private scratchpad during a meeting or on your own. Type a short sentence below and pause a moment for autosave.",
    mood: "curious",
    selector: "#npanel-mine",
    fallbackSelector: ".nt-seg",
    tabToActivate: "ntab-mine",
    placement: "bottom",
    sidebarOpen: false,
    needsNote: true,
    requiresAction: true,
  },
  {
    id: "template",
    kicker: "Step 4 of 7 · Task 2",
    title: "Choose an AI template",
    body: "Click the template arrow (▾) next to Enhance to see the available layouts, then select any template you want to try.",
    mood: "curious",
    selector: ".nt-caret",
    fallbackSelector: ".nt-split",
    placement: "top-right",
    sidebarOpen: false,
    needsNote: true,
    requiresAction: true,
  },
  {
    id: "enhance",
    kicker: "Step 5 of 7 · Task 3",
    title: "Press Enhance",
    body: "Click the Enhance button below. Zorva will organise your saved notes using the template you picked.",
    mood: "spark",
    selector: ".nt-enh",
    fallbackSelector: ".nt-split",
    placement: "top-right",
    sidebarOpen: false,
    needsNote: true,
    requiresAction: true,
  },
  {
    id: "enhanced",
    kicker: "Step 6 of 7 · Result",
    title: "Your structured output in Enhanced",
    body: "Enhanced keeps the AI-organised result separate from your raw My notes. Your original words remain untouched, and lines from your typing show a left accent bar.",
    mood: "happy",
    selector: "#npanel-enh",
    fallbackSelector: "#ntab-enh",
    tabToActivate: "ntab-enh",
    placement: "bottom",
    sidebarOpen: false,
    needsNote: true,
    requiresAction: true,
  },
  {
    id: "complete",
    kicker: "Step 7 of 7 · Complete",
    title: "Nice work—you completed your first enhanced note!",
    body: "You captured a thought, selected a template, and generated structured notes. Whenever you want Zorva to join a real call, open Join a meeting—or replay this tour anytime from Help.",
    mood: "celebrate",
    selector: null,
    placement: "center",
    sidebarOpen: false,
    needsNote: true,
    requiresAction: false,
  },
];

const EMPTY_TASKS = { myNotes: false, template: null, enhanced: false };
const doneKey = (uid) => `zorva.tour.v1.done.${uid}`;
const progressKey = (uid) => `zorva.tour.v1.progress.${uid}`;

function readDone(uid) {
  if (!uid) return null;
  try { return localStorage.getItem(doneKey(uid)); } catch { return null; }
}

function writeDone(uid, status) {
  if (!uid) return;
  try { localStorage.setItem(doneKey(uid), status); } catch {}
}

function readProgress(uid) {
  if (!uid) return null;
  try {
    const raw = sessionStorage.getItem(progressKey(uid));
    if (!raw) return null;
    const p = JSON.parse(raw);
    if (!p || typeof p.active !== "boolean") return null;
    const idx = Number.isInteger(p.step) ? Math.max(0, Math.min(TOUR_STEPS.length - 1, p.step)) : 0;
    const t = p.tasks && typeof p.tasks === "object"
      ? { myNotes: !!p.tasks.myNotes, template: p.tasks.template || null, enhanced: !!p.tasks.enhanced }
      : { ...EMPTY_TASKS };
    return { active: p.active, step: idx, noteId: p.noteId || null, tasks: t };
  } catch {
    return null;
  }
}

function writeProgress(uid, progress) {
  if (!uid) return;
  try {
    if (!progress || !progress.active) {
      sessionStorage.removeItem(progressKey(uid));
    } else {
      sessionStorage.setItem(progressKey(uid), JSON.stringify(progress));
    }
  } catch {}
}

const TourContext = createContext(null);

export function TourProvider({ children }) {
  const { user } = useAuth();
  const uid = user?.id || null;
  const navigate = useNavigate();
  const loc = useLocation();

  const [doneStatus, setDoneStatus] = useState(() => readDone(uid));
  const [active, setActive] = useState(() => readProgress(uid)?.active || false);
  const [stepIndex, setStepIndex] = useState(() => readProgress(uid)?.step || 0);
  const [noteId, setNoteId] = useState(() => readProgress(uid)?.noteId || null);
  const [tasks, setTasks] = useState(() => readProgress(uid)?.tasks || { ...EMPTY_TASKS });
  const [busy, setBusy] = useState(false);
  const [navError, setNavError] = useState("");

  // Live telemetry from Note.jsx and BottomBar.jsx
  const [noteState, setNoteState] = useState(null);
  const [bottomBarState, setBottomBarState] = useState(null);
  const [enhanceState, setEnhanceState] = useState({ noteId: null, status: "idle", error: null });

  const autoCheckedUid = useRef(null);
  const advancedEnhanceRef = useRef(false);

  // Isolate persisted progress and completion per authenticated user
  useEffect(() => {
    setDoneStatus(readDone(uid));
    const saved = readProgress(uid);
    if (saved?.active) {
      setActive(true);
      setStepIndex(saved.step);
      setNoteId(saved.noteId || null);
      setTasks(saved.tasks);
    } else {
      setActive(false);
      setStepIndex(0);
      setNoteId(null);
      setTasks({ ...EMPTY_TASKS });
    }
    setNavError("");
    setNoteState(null);
    setBottomBarState(null);
    setEnhanceState({ noteId: null, status: "idle", error: null });
    autoCheckedUid.current = null;
    advancedEnhanceRef.current = false;
  }, [uid]);

  useEffect(() => {
    if (!uid) return;
    writeProgress(uid, active ? { active: true, step: stepIndex, noteId, tasks } : null);
  }, [uid, active, stepIndex, noteId, tasks]);

  const reportNoteState = useCallback((nextState) => {
    setNoteState((prev) => {
      if (nextState === null && prev === null) return prev;
      if (nextState && prev
        && prev.noteId === nextState.noteId
        && prev.ready === nextState.ready
        && prev.notFound === nextState.notFound
        && prev.hasError === nextState.hasError
        && prev.tab === nextState.tab
        && prev.mineText === nextState.mineText
        && prev.mineSaveState === nextState.mineSaveState
        && prev.hasEnhanced === nextState.hasEnhanced) {
        return prev;
      }
      return nextState;
    });
  }, []);

  const reportBottomBarState = useCallback((nextState) => {
    setBottomBarState((prev) => {
      if (nextState === null && prev === null) return prev;
      if (nextState && prev
        && prev.noteId === nextState.noteId
        && prev.menuOpen === nextState.menuOpen
        && prev.confirmOpen === nextState.confirmOpen
        && prev.busy === nextState.busy
        && prev.enhanceError === nextState.enhanceError
        && prev.templateCount === nextState.templateCount
        && prev.currentTemplate?.id === nextState.currentTemplate?.id) {
        return prev;
      }
      return nextState;
    });
  }, []);

  const reportTemplatePicked = useCallback((template) => {
    setTasks((prev) => ({
      ...prev,
      template: template?.name || template?.id || "Selected",
    }));
  }, []);

  const reportEnhanceState = useCallback((nextEnhance) => {
    setEnhanceState(nextEnhance);
  }, []);

  const currentStep = active ? TOUR_STEPS[stepIndex] || TOUR_STEPS[0] : null;
  const tourSidebarOpen = !!(active && currentStep?.sidebarOpen);

  // Track real autosave success & template fallback for the active tour note
  const isOnTourNote = !!(noteId && loc.pathname === `/notes/${noteId}`);
  const noteReady = !!(isOnTourNote && noteState?.noteId === noteId && noteState?.ready);
  const noteMissing = !!(isOnTourNote && noteState?.noteId === noteId && noteState?.notFound);

  useEffect(() => {
    if (!active || !noteReady || !noteState) return;
    const hasText = noteState.mineText.trim().length > 0;
    if (!hasText) {
      setTasks((prev) => (prev.myNotes ? { ...prev, myNotes: false } : prev));
    } else if (noteState.mineSaveState === "saved") {
      setTasks((prev) => (prev.myNotes ? prev : { ...prev, myNotes: true }));
    }
  }, [active, noteReady, noteState]);

  // If the server returns 0 custom templates, opening the menu satisfies template choice
  useEffect(() => {
    if (!active || !isOnTourNote || !bottomBarState) return;
    if (bottomBarState.noteId === noteId && bottomBarState.templateCount === 0 && bottomBarState.menuOpen) {
      setTasks((prev) => (prev.template ? prev : { ...prev, template: "Default template" }));
    }
  }, [active, isOnTourNote, noteId, bottomBarState]);

  // Latch real enhancement completion and auto-move from Enhance -> Enhanced tab stage
  useEffect(() => {
    if (!active || !noteReady || !noteState) return;
    const enhancedHere = enhanceState.noteId === noteId && enhanceState.status === "success";
    if (enhancedHere && noteState.hasEnhanced) {
      setTasks((prev) => (prev.enhanced ? prev : { ...prev, enhanced: true }));
      if (currentStep?.id === "enhance" && !advancedEnhanceRef.current) {
        advancedEnhanceRef.current = true;
        setStepIndex(5); // Stage 6: enhanced
      }
    }
    if (currentStep?.id !== "enhance") {
      advancedEnhanceRef.current = false;
    }
  }, [active, noteReady, noteId, noteState, enhanceState, currentStep?.id]);

  // Compute task readiness & user-facing feedback for the current step
  const stepEvaluation = useMemo(() => {
    if (!active || !currentStep) {
      return { canAdvance: false, feedback: null, tone: "info" };
    }

    if (currentStep.id === "my-notes") {
      if (!isOnTourNote || !noteReady || !noteState) {
        return { canAdvance: false, feedback: "Open the practice note to start typing.", tone: "pending" };
      }
      const hasText = noteState.mineText.trim().length > 0;
      if (!hasText) {
        return { canAdvance: false, feedback: "Action needed: type a short sentence in My notes.", tone: "pending" };
      }
      if (noteState.mineSaveState === "dirty") {
        return { canAdvance: false, feedback: "Typing captured — waiting a moment to autosave…", tone: "info" };
      }
      if (noteState.mineSaveState === "saving") {
        return { canAdvance: false, feedback: "Saving your note…", tone: "info" };
      }
      if (noteState.mineSaveState === "error") {
        return { canAdvance: false, feedback: "Could not save — press 'Not saved. Retry' in the header.", tone: "err" };
      }
      if (tasks.myNotes || noteState.mineSaveState === "saved") {
        return { canAdvance: true, feedback: "✓ Saved! Press Next to choose a template.", tone: "ok" };
      }
      return { canAdvance: false, feedback: "Edit or add a thought so autosave saves it.", tone: "pending" };
    }

    if (currentStep.id === "template") {
      if (!isOnTourNote) {
        return { canAdvance: false, feedback: "Return to the practice note to pick a template.", tone: "pending" };
      }
      if (tasks.template) {
        return { canAdvance: true, feedback: `✓ Template selected: ${tasks.template}. Press Next.`, tone: "ok" };
      }
      if (bottomBarState?.noteId === noteId && bottomBarState.menuOpen) {
        return { canAdvance: false, feedback: "Pick any template from the open menu.", tone: "info" };
      }
      return { canAdvance: false, feedback: "Action needed: click ▾ next to Enhance and pick a template.", tone: "pending" };
    }

    if (currentStep.id === "enhance") {
      if (!isOnTourNote || !noteReady) {
        return { canAdvance: false, feedback: "Return to the practice note to run Enhance.", tone: "pending" };
      }
      const isLoading = (bottomBarState?.noteId === noteId && bottomBarState.busy)
        || (enhanceState.noteId === noteId && enhanceState.status === "loading");
      if (isLoading) {
        return { canAdvance: false, feedback: "Enhancing your notes with AI… please wait.", tone: "info" };
      }
      const enhErr = (bottomBarState?.noteId === noteId && bottomBarState.enhanceError)
        || (enhanceState.noteId === noteId && enhanceState.status === "error" ? enhanceState.error : null);
      if (enhErr) {
        return {
          canAdvance: false,
          feedback: `${enhErr} Retry Enhance or skip the tour for now.`,
          tone: "err",
        };
      }
      if (enhanceState.noteId === noteId && enhanceState.status === "success" && !noteState?.hasEnhanced) {
        return {
          canAdvance: false,
          feedback: "Enhance finished without output. Add a bit more detail in My notes and try again.",
          tone: "warn",
        };
      }
      if (noteState?.hasEnhanced) {
        return { canAdvance: true, feedback: "✓ Enhanced notes ready! Press Next to view them.", tone: "ok" };
      }
      return { canAdvance: false, feedback: "Action needed: press the Enhance button below.", tone: "pending" };
    }

    if (currentStep.id === "enhanced") {
      if (!isOnTourNote || !noteReady) {
        return { canAdvance: false, feedback: "Return to the practice note to inspect Enhanced.", tone: "pending" };
      }
      if (noteState?.hasEnhanced) {
        return { canAdvance: true, feedback: "✓ Structured output ready! Press Next to finish.", tone: "ok" };
      }
      return { canAdvance: false, feedback: "No enhanced output yet — go Back and run Enhance first.", tone: "warn" };
    }

    return { canAdvance: true, feedback: null, tone: "info" };
  }, [active, currentStep, isOnTourNote, noteReady, noteState, tasks, bottomBarState, enhanceState, noteId]);

  const ensurePracticeNoteId = useCallback(async (forceNew = false) => {
    if (!forceNew && noteId) {
      try {
        await api.get(`/meetings/${noteId}`);
        return noteId;
      } catch {
        // Recreate if deleted/missing
      }
    }
    const created = await api.post("/meetings", { title: PRACTICE_TITLE });
    return created.id;
  }, [noteId]);

  const goToStep = useCallback(async (targetIdx, { forceNewNote = false } = {}) => {
    const clamped = Math.max(0, Math.min(TOUR_STEPS.length - 1, targetIdx));
    const target = TOUR_STEPS[clamped];
    setNavError("");

    if (target.needsNote) {
      setBusy(true);
      try {
        const id = await ensurePracticeNoteId(forceNewNote);
        if (id !== noteId) {
          setNoteId(id);
          setTasks({ ...EMPTY_TASKS });
          setEnhanceState({ noteId: null, status: "idle", error: null });
        }
        setStepIndex(clamped);
        const dest = `/notes/${id}`;
        if (loc.pathname !== dest) navigate(dest);
      } catch (e) {
        setNavError(e?.message || "Could not open a practice note for the tour.");
      } finally {
        setBusy(false);
      }
      return;
    }

    setStepIndex(clamped);
    if (target.route && loc.pathname !== target.route) {
      navigate(target.route);
    }
  }, [ensurePracticeNoteId, noteId, loc.pathname, navigate]);

  const startTour = useCallback(async (initialStep = 0) => {
    setNavError("");
    setTasks({ ...EMPTY_TASKS });
    setNoteId(null);
    setEnhanceState({ noteId: null, status: "idle", error: null });
    advancedEnhanceRef.current = false;
    setActive(true);
    await goToStep(initialStep, { forceNewNote: true });
  }, [goToStep]);

  const promptWelcomeIfNew = useCallback(() => {
    if (!uid || active) return;
    if (autoCheckedUid.current === uid) return;
    autoCheckedUid.current = uid;
    if (readDone(uid)) return;
    setTasks({ ...EMPTY_TASKS });
    setNoteId(null);
    setStepIndex(0);
    setActive(true);
  }, [uid, active]);

  const next = useCallback(() => {
    if (busy || !stepEvaluation.canAdvance) return;
    if (stepIndex >= TOUR_STEPS.length - 1) {
      writeDone(uid, "completed");
      setDoneStatus("completed");
      setActive(false);
      return;
    }
    goToStep(stepIndex + 1);
  }, [busy, stepEvaluation.canAdvance, stepIndex, uid, goToStep]);

  const back = useCallback(() => {
    if (busy || stepIndex <= 0) return;
    goToStep(stepIndex - 1);
  }, [busy, stepIndex, goToStep]);

  const skip = useCallback(() => {
    writeDone(uid, "skipped");
    setDoneStatus("skipped");
    setActive(false);
    setNavError("");
  }, [uid]);

  const finish = useCallback(() => {
    writeDone(uid, "completed");
    setDoneStatus("completed");
    setActive(false);
    setNavError("");
  }, [uid]);

  const expectedRoute = currentStep
    ? (currentStep.route || (currentStep.needsNote && noteId ? `/notes/${noteId}` : null))
    : null;
  const isOffRoute = !!(active && !busy && expectedRoute && loc.pathname !== expectedRoute);

  const returnToStep = useCallback(() => {
    goToStep(stepIndex);
  }, [goToStep, stepIndex]);

  const recreatePracticeNote = useCallback(() => {
    goToStep(stepIndex, { forceNewNote: true });
  }, [goToStep, stepIndex]);

  const value = useMemo(() => ({
    active,
    busy,
    navError,
    stepIndex,
    totalSteps: TOUR_STEPS.length,
    currentStep,
    doneStatus,
    tourSidebarOpen,
    canAdvance: stepEvaluation.canAdvance,
    feedback: stepEvaluation.feedback,
    feedbackTone: stepEvaluation.tone,
    menuOpen: !!(bottomBarState?.noteId === noteId && bottomBarState?.menuOpen),
    confirmOpen: !!(bottomBarState?.noteId === noteId && bottomBarState?.confirmOpen),
    isOffRoute,
    noteMissing,
    startTour,
    promptWelcomeIfNew,
    next,
    back,
    skip,
    finish,
    returnToStep,
    recreatePracticeNote,
    reportNoteState,
    reportBottomBarState,
    reportTemplatePicked,
    reportEnhanceState,
  }), [
    active,
    busy,
    navError,
    stepIndex,
    currentStep,
    doneStatus,
    tourSidebarOpen,
    stepEvaluation,
    bottomBarState,
    noteId,
    isOffRoute,
    noteMissing,
    startTour,
    promptWelcomeIfNew,
    next,
    back,
    skip,
    finish,
    returnToStep,
    recreatePracticeNote,
    reportNoteState,
    reportBottomBarState,
    reportTemplatePicked,
    reportEnhanceState,
  ]);

  return <TourContext.Provider value={value}>{children}</TourContext.Provider>;
}

export function useTour() {
  return useContext(TourContext);
}
