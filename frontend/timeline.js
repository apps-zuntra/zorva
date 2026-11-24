/**
 * Zorva - How It Works Scroll-Linked Vertical Timeline
 * Smoothly links red progress line and step marker activations to scroll position.
 */

(function () {
  'use strict';

  function initTimelineProgress() {
    const section = document.getElementById('how-it-works');
    if (!section) return;

    const markers = section.querySelectorAll('.mkt-timeline-marker');
    const fills = section.querySelectorAll('.mkt-timeline-line-fill');
    if (markers.length < 4 || fills.length < 3) return;

    let ticking = false;

    function updateProgress() {
      ticking = false;

      const triggerY = window.innerHeight * 0.55;

      for (let i = 0; i < fills.length; i++) {
        const startRect = markers[i].getBoundingClientRect();
        const endRect = markers[i + 1].getBoundingClientRect();
        const segDist = endRect.top - startRect.top;

        let segProgress = 0;
        if (segDist > 0) {
          const travelled = triggerY - startRect.top;
          segProgress = Math.min(1, Math.max(0, travelled / segDist));
        }

        fills[i].style.height = `${(segProgress * 100).toFixed(2)}%`;

        // Marker i+1 activates as soon as the segment connecting to it completes
        if (segProgress >= 0.98) {
          markers[i + 1].classList.add('mkt-marker-active');
        } else {
          markers[i + 1].classList.remove('mkt-marker-active');
        }
      }

      // Step 1 marker is always active
      markers[0].classList.add('mkt-marker-active');
    }

    function onScroll() {
      if (!ticking) {
        ticking = true;
        requestAnimationFrame(updateProgress);
      }
    }

    window.addEventListener('scroll', onScroll, { passive: true });
    window.addEventListener('resize', onScroll, { passive: true });
    updateProgress();
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initTimelineProgress);
  } else {
    initTimelineProgress();
  }
})();
