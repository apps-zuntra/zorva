import React, { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { TOUR_STEPS, useTour } from "./TourContext.jsx";
import ZorvaMascot from "./Mascot.jsx";
import Icon from "../Icons.jsx";
import "./onboarding.css";

function isElementVisible(el) {
  if (!el || el.hidden) return false;
  const r = el.getBoundingClientRect();
  return r.width > 0 && r.height > 0;
}

export default function TourOverlay() {
  const tour = useTour();
  const cardRef = useRef(null);
  const [targetRect, setTargetRect] = useState(null);
  const [viewport, setViewport] = useState(() => ({
    w: typeof window !== "undefined" ? window.innerWidth : 1280,
    h: typeof window !== "undefined" ? window.innerHeight : 800,
  }));
  const [cardSize, setCardSize] = useState({ w: 380, h: 250 });
  const scrolledStepRef = useRef(null);

  const active = tour?.active;
  const step = tour?.currentStep;
  const stepIndex = tour?.stepIndex ?? 0;
  const pausedElsewhere = !!(tour?.isOffRoute || tour?.noteMissing);

  const findAndMeasure = useCallback(() => {
    if (!active || !step || pausedElsewhere) {
      setTargetRect(null);
      return;
    }

    setViewport({ w: window.innerWidth, h: window.innerHeight });

    if (step.tabToActivate) {
      const tabBtn = document.getElementById(step.tabToActivate);
      if (tabBtn && tabBtn.getAttribute("aria-selected") !== "true") {
        tabBtn.click();
      }
    }

    if (!step.selector) {
      setTargetRect(null);
      return;
    }

    let el = document.querySelector(step.selector);
    if (!isElementVisible(el) && step.fallbackSelector) {
      el = document.querySelector(step.fallbackSelector);
    }

    if (!isElementVisible(el)) {
      setTargetRect(null);
      return;
    }

    if (scrolledStepRef.current !== step.id && step.id !== "explore" && step.id !== "template" && step.id !== "enhance") {
      scrolledStepRef.current = step.id;
      const reduced = window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches;
      try {
        el.scrollIntoView({ behavior: reduced ? "auto" : "smooth", block: "nearest" });
      } catch {}
    }

    const r = el.getBoundingClientRect();
    const pad = step.id === "explore" ? 0 : 8;
    const left = Math.max(0, r.left - pad);
    const top = Math.max(0, r.top - pad);
    const right = Math.min(window.innerWidth, r.right + pad);
    const bottom = Math.min(window.innerHeight, r.bottom + pad);
    setTargetRect({
      top,
      left,
      width: Math.max(0, right - left),
      height: Math.max(0, bottom - top),
      right,
      bottom,
    });
  }, [active, step, pausedElsewhere]);

  useEffect(() => {
    scrolledStepRef.current = null;
  }, [step?.id]);

  useEffect(() => {
    if (!active || !step || pausedElsewhere) {
      setTargetRect(null);
      return undefined;
    }

    findAndMeasure();
    let rafId = 0;
    const schedule = () => {
      cancelAnimationFrame(rafId);
      rafId = requestAnimationFrame(findAndMeasure);
    };

    const t1 = setTimeout(findAndMeasure, 60);
    const t2 = setTimeout(findAndMeasure, 240);

    window.addEventListener("resize", schedule);
    window.addEventListener("scroll", schedule, true);

    const mo = new MutationObserver(schedule);
    mo.observe(document.body, {
      childList: true,
      subtree: true,
      attributes: true,
      attributeFilter: ["class", "hidden", "aria-selected"],
    });

    let ro = null;
    if (typeof ResizeObserver !== "undefined") {
      ro = new ResizeObserver(schedule);
      const targetEl = step.selector ? document.querySelector(step.selector) : null;
      if (targetEl) ro.observe(targetEl);
      ro.observe(document.body);
    }

    return () => {
      cancelAnimationFrame(rafId);
      clearTimeout(t1);
      clearTimeout(t2);
      window.removeEventListener("resize", schedule);
      window.removeEventListener("scroll", schedule, true);
      mo.disconnect();
      if (ro) ro.disconnect();
    };
  }, [active, step, pausedElsewhere, findAndMeasure]);

  useLayoutEffect(() => {
    if (!active || !cardRef.current) return;
    const r = cardRef.current.getBoundingClientRect();
    if (r.width > 0 && r.height > 0) {
      setCardSize((prev) => (Math.abs(prev.w - r.width) > 2 || Math.abs(prev.h - r.height) > 2 ? { w: r.width, h: r.height } : prev));
    }
  }, [active, step?.id, targetRect, tour?.feedback, tour?.navError, pausedElsewhere]);

  useEffect(() => {
    if (!active) return undefined;
    const onKey = (e) => {
      if (e.key === "Escape") {
        e.preventDefault();
        tour.skip();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [active, tour]);

  if (!active || !step) return null;

  const isMobile = viewport.w <= 800;

  if (pausedElsewhere) {
    return (
      <div className="tour-layer" aria-live="polite">
        <div
          ref={cardRef}
          className="tour-card tour-card-dock"
          role="dialog"
          aria-modal="false"
          aria-labelledby="tour-title"
        >
          <div className="tour-top">
            <div className="tour-agent">
              <ZorvaMascot mood="curious" size={40} />
              <div className="tour-meta">
                <span className="tour-step-badge">{step.kicker}</span>
                <h2 id="tour-title" className="tour-title">
                  {tour.noteMissing ? "Practice note unavailable" : "Tour paused"}
                </h2>
              </div>
            </div>
            <button type="button" className="icon-btn tour-close" aria-label="Skip tour" title="Skip tour" onClick={tour.skip}>
              <Icon name="x" size={14} />
            </button>
          </div>
          <div className="tour-bubble">
            <p className="tour-body">
              {tour.noteMissing
                ? "It looks like the practice note was removed. Open a fresh one to continue, or skip the tour."
                : "You navigated away from the current step. Return whenever you're ready to continue."}
            </p>
          </div>
          <div className="tour-foot">
            <button type="button" className="btn btn-sm tour-skip-btn" onClick={tour.skip}>
              Skip tour
            </button>
            <button
              type="button"
              className="btn btn-primary btn-sm"
              onClick={tour.noteMissing ? tour.recreatePracticeNote : tour.returnToStep}
              disabled={tour.busy}
            >
              {tour.busy ? "Opening…" : tour.noteMissing ? "New practice note" : "Return to step"}
            </button>
          </div>
        </div>
      </div>
    );
  }

  const isCentered = step.placement === "center" || !targetRect;
  let cardStyle = undefined;

  if (!isCentered && targetRect) {
    if (isMobile) {
      if (step.id === "template" || step.id === "enhance") {
        // Keep the entire bottom bar, upward template menu, and confirm/error dialogs unobstructed
        cardStyle = { left: 12, right: 12, top: 12, width: "auto" };
      } else {
        cardStyle = { left: 12, right: 12, bottom: 16, width: "auto" };
      }
    } else {
      const margin = 16;
      const cw = Math.min(392, viewport.w - margin * 2);
      const ch = cardSize.h || 250;

      if (step.placement === "top-right") {
        cardStyle = { right: 20, top: 20, width: cw };
      } else if (step.placement === "right" && targetRect.right + 18 + cw <= viewport.w - margin) {
        const left = targetRect.right + 18;
        const top = Math.min(Math.max(margin, targetRect.top + 32), viewport.h - ch - margin);
        cardStyle = { left: Math.round(left), top: Math.round(top), width: cw };
      } else {
        let left = Math.min(Math.max(margin, targetRect.left + (targetRect.width - cw) / 2), viewport.w - cw - margin);
        let top;
        if (targetRect.bottom + 14 + ch <= viewport.h - margin) {
          top = targetRect.bottom + 14;
        } else if (targetRect.top - 14 - ch >= margin) {
          top = targetRect.top - 14 - ch;
        } else {
          left = Math.max(margin, viewport.w - cw - 20);
          top = 20;
        }
        cardStyle = { left: Math.round(left), top: Math.round(top), width: cw };
      }
    }
  }

  const isWelcome = step.id === "welcome";
  const isComplete = step.id === "complete";
  const mascotMood = tour.feedbackTone === "ok" && step.requiresAction ? "celebrate" : step.mood;

  return (
    <div className="tour-layer" aria-live="polite">
      {isCentered ? (
        <div className="tour-backdrop" aria-hidden="true" />
      ) : (
        <div
          className="tour-spotlight"
          aria-hidden="true"
          style={{
            top: targetRect.top,
            left: targetRect.left,
            width: targetRect.width,
            height: targetRect.height,
          }}
        />
      )}

      <div
        ref={cardRef}
        className={`tour-card${isCentered ? " tour-card-center" : ""}`}
        style={cardStyle}
        role="dialog"
        aria-modal={isCentered ? "true" : "false"}
        aria-labelledby="tour-title"
      >
        <div className="tour-top">
          <div className="tour-agent">
            <ZorvaMascot mood={mascotMood} size={isCentered ? 56 : 44} />
            <div className="tour-meta">
              <span className="tour-step-badge">{step.kicker}</span>
              <h2 id="tour-title" className="tour-title">{step.title}</h2>
            </div>
          </div>
          {!isComplete && (
            <button
              type="button"
              className="icon-btn tour-close"
              aria-label="Skip tour"
              title="Skip tour"
              onClick={tour.skip}
            >
              <Icon name="x" size={14} />
            </button>
          )}
        </div>

        <div className="tour-bubble">
          <p className="tour-body">{step.body}</p>
          {tour.feedback && (
            <div className={`tour-status tour-status--${tour.feedbackTone}`} role="status">
              {tour.feedback}
            </div>
          )}
        </div>

        {tour.navError && (
          <div className="alert tour-alert" role="alert">
            {tour.navError}
          </div>
        )}

        <div className="tour-foot">
          <div className="tour-dots" aria-label={`Step ${stepIndex + 1} of ${TOUR_STEPS.length}`}>
            {TOUR_STEPS.map((s, i) => (
              <span
                key={s.id}
                className={`tour-dot${i === stepIndex ? " active" : i < stepIndex ? " done" : ""}`}
              />
            ))}
          </div>

          <div className="tour-actions">
            {isWelcome ? (
              <>
                <button type="button" className="btn btn-sm tour-skip-btn" onClick={tour.skip}>
                  Skip
                </button>
                <button type="button" className="btn btn-primary btn-sm" onClick={tour.next} disabled={tour.busy}>
                  {tour.busy ? "Opening…" : "Start tour"}
                </button>
              </>
            ) : isComplete ? (
              <>
                <button type="button" className="btn btn-sm" onClick={tour.back} disabled={tour.busy}>
                  Back
                </button>
                <button type="button" className="btn btn-primary btn-sm" onClick={tour.finish}>
                  Finish
                </button>
              </>
            ) : (
              <>
                <button type="button" className="btn btn-sm" onClick={tour.back} disabled={tour.busy}>
                  Back
                </button>
                <button
                  type="button"
                  className="btn btn-primary btn-sm"
                  onClick={tour.next}
                  disabled={tour.busy || !tour.canAdvance}
                  title={!tour.canAdvance ? "Complete this step first to continue" : undefined}
                >
                  {tour.busy ? "Opening…" : (step.nextLabel || "Next")}
                </button>
              </>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
