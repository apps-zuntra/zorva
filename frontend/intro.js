/**
 * Zorva Intro Animation Controller — React Bits Shiny Text Integration
 * 
 * Implements the exact React Bits Shiny Text effect:
 * - Base text color: #b5b5b5
 * - Shine color: #ffffff
 * - Speed: 2 seconds (2000ms)
 * - Delay: 0
 * - Angle: 120deg
 * - Shine width: 40%
 * - Softness: 0.8
 * - Bands: 1
 * - Glow: 0
 * - Direction: 'left'
 * - Easing: 'smooth'
 * - Trigger: 'loop'
 * - Yoyo: false
 * 
 * Sequence:
 * Stage 1: Stationary centered ZORVA text on solid black (#000000) starts Shiny Text immediately.
 * Stage 2: Glossy white reflection continuously sweeps across letters via requestAnimationFrame for 2.0s.
 * Stage 3: After exactly 2.0s, the entire word ZORVA disappears INSTANTLY (no upward movement, no fade).
 * Stage 4: Overlay smoothly dissolves, homepage is revealed without flashes, and all rAF/timers are cleaned up.
 */
(function () {
    'use strict';

    // React Bits Shiny Text Configuration
    var CONFIG = {
        baseColor: '#b5b5b5',
        shineColor: '#ffffff',
        speed: 2000,      // 2 seconds in milliseconds
        angle: '120deg',
        shineWidth: 40,   // 40% spread
        softness: 0.8,    // 0.8 softness ratio
        direction: 'left', // sweeps to the left
        duration: 2000    // total intro visibility: 2.0s
    };

    /**
     * Mathematical gradient generator matching React Bits Shiny Text.
     * Computes color stops based on shine position, width, and softness.
     */
    function computeShinyGradient(progress, cfg) {
        // Smooth easing (Hermite smoothstep for natural glossy light movement)
        var eased = progress * progress * (3 - 2 * progress);

        // Direction 'left': shine starts off-screen on the right (140%) and sweeps left (-40%)
        var startPos = cfg.direction === 'left' ? 140 : -40;
        var endPos = cfg.direction === 'left' ? -40 : 140;
        var center = startPos + (endPos - startPos) * eased;

        var halfWidth = cfg.shineWidth / 2; // 20%
        var coreRadius = halfWidth * (1 - cfg.softness); // 20 * (1 - 0.8) = 4%

        var stop1 = (center - halfWidth).toFixed(2);
        var stop2 = (center - coreRadius).toFixed(2);
        var stop3 = (center + coreRadius).toFixed(2);
        var stop4 = (center + halfWidth).toFixed(2);

        return 'linear-gradient(' + cfg.angle + ', ' +
            cfg.baseColor + ' 0%, ' +
            cfg.baseColor + ' ' + stop1 + '%, ' +
            cfg.shineColor + ' ' + stop2 + '%, ' +
            cfg.shineColor + ' ' + stop3 + '%, ' +
            cfg.baseColor + ' ' + stop4 + '%, ' +
            cfg.baseColor + ' 100%)';
    }

    function initZorvaIntro() {
        var intro = document.getElementById('zorva-intro');
        var word = document.getElementById('zorva-intro-word');
        if (!intro || !word) return;

        // Respect prefers-reduced-motion
        try {
            var prefersReduced = window.matchMedia('(prefers-reduced-motion: reduce)');
            if (prefersReduced && prefersReduced.matches) {
                intro.classList.add('zorva-intro-complete');
                intro.style.display = 'none';
                document.body.classList.remove('zorva-intro-active');
                return;
            }
        } catch (e) {
            // Ignore matchMedia evaluation errors
        }

        // Lock scrolling while intro is visible
        document.body.classList.add('zorva-intro-active');

        var rafId = null;
        var startTime = null;
        var introTimer = null;
        var cleanupTimer = null;
        var isCompleted = false;

        function finishIntro() {
            if (isCompleted) return;
            isCompleted = true;

            // Stop animation frame loop immediately
            if (rafId) {
                cancelAnimationFrame(rafId);
                rafId = null;
            }

            // Stage 3: INSTANT disappearance of the entire word ZORVA
            // Word remains stationary: no movement upward or in any direction, no fade-out, no split.
            word.classList.add('zorva-word-hidden');
            word.style.display = 'none';

            // Stage 4: Homepage reveal
            // Smoothly dissolve the intro overlay and re-enable page interactions
            intro.classList.add('zorva-intro-complete');
            document.body.classList.remove('zorva-intro-active');

            // Deactivate and remove overlay from layout flow after fade transition
            cleanupTimer = setTimeout(function () {
                intro.style.display = 'none';
                intro.setAttribute('aria-hidden', 'true');
            }, 350);
        }

        // Animation frame loop for continuous shiny reflection
        function animateShine(timestamp) {
            if (isCompleted) return;
            if (!startTime) startTime = timestamp;

            var elapsed = timestamp - startTime;
            if (elapsed >= CONFIG.duration) {
                finishIntro();
                return;
            }

            var progress = (elapsed % CONFIG.speed) / CONFIG.speed;
            var gradient = computeShinyGradient(progress, CONFIG);
            word.style.backgroundImage = gradient;

            rafId = requestAnimationFrame(animateShine);
        }

        // Start shiny reflection animation immediately
        rafId = requestAnimationFrame(animateShine);

        // Fallback hard timer guaranteed at exactly 2000ms
        introTimer = setTimeout(finishIntro, CONFIG.duration);
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', initZorvaIntro, { once: true });
    } else {
        initZorvaIntro();
    }
})();
