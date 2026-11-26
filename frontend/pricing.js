/**
 * Zorva - Premium Pricing Section Controller
 * 
 * Centralized pricing configuration, monthly/annual billing toggle with smooth
 * number animations, subtle celebration confetti micro-interaction, and scroll
 * entrance animations.
 */

(function () {
  'use strict';

  // 1. Centralized Pricing Configuration
  const PRICING_CONFIG = {
    billing: 'monthly', // 'monthly' | 'annual'
    annualDiscountPercent: 20,
    plans: {
      starter: {
        id: 'starter',
        name: 'STARTER',
        popular: false,
        monthlyPrice: 'Free',
        annualPrice: 'Free',
        description: 'For individuals exploring automated meeting assistance.',
        buttonText: 'Start Free Trial',
        buttonHref: '/signup',
        features: [
          'Limited meetings per month',
          'Automatic meeting joining',
          'Meeting audio capture',
          'Meeting transcription',
          'Basic AI meeting summaries',
          'Meeting history'
        ]
      },
      professional: {
        id: 'professional',
        name: 'PROFESSIONAL',
        popular: true,
        monthlyPrice: 10,
        annualPrice: 8,
        description: 'For professionals with frequent meetings.',
        buttonText: 'Get Started',
        buttonHref: '/signup',
        features: [
          'Higher monthly meeting allowance',
          'Automatic meeting joining',
          'Full meeting transcription',
          'AI-generated summaries and notes',
          'Searchable meeting history',
          'Audio playback',
          'Markdown, JSON and ZIP exports'
        ]
      },
      enterprise: {
        id: 'enterprise',
        name: 'ENTERPRISE',
        popular: false,
        monthlyPrice: 30,
        annualPrice: 24,
        description: 'For teams and organizations managing multiple meetings.',
        buttonText: 'Contact Sales',
        buttonHref: 'mailto:sales@zorva.ai',
        features: [
          'Everything in Professional',
          'Team-oriented usage options',
          'Higher meeting capacity',
          'Centralized meeting management',
          'Customized onboarding',
          'Priority support'
        ]
      }
    }
  };

  /**
   * Smooth number counter animation (NumberFlow-inspired)
   */
  function animatePrice(element, startVal, endVal, duration) {
    if (startVal === endVal) {
      element.textContent = endVal;
      return;
    }

    const prefersReducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    if (prefersReducedMotion) {
      element.textContent = endVal;
      return;
    }

    const startTime = performance.now();
    const dur = duration || 280;

    function step(currentTime) {
      const elapsed = currentTime - startTime;
      const progress = Math.min(1, elapsed / dur);
      // Ease out cubic
      const eased = 1 - Math.pow(1 - progress, 3);
      const current = Math.round(startVal + (endVal - startVal) * eased);
      element.textContent = current;

      if (progress < 1) {
        requestAnimationFrame(step);
      } else {
        element.textContent = endVal;
      }
    }

    requestAnimationFrame(step);
  }

  /**
   * Subtle Confetti Celebration Burst (vanilla canvas, 0 external deps)
   */
  function triggerSubtleConfetti(canvas) {
    if (!canvas) return;
    const prefersReducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    if (prefersReducedMotion) return;

    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    const width = canvas.width = 320;
    const height = canvas.height = 140;

    // Palette: Zorva red, soft gold, bright white, muted grey
    const colors = ['#fc1f4b', '#ff4d6d', '#ffffff', '#fbbf24', '#e2e8f0'];
    const particles = [];
    const particleCount = 28;

    for (let i = 0; i < particleCount; i++) {
      const angle = (Math.PI / 6) + Math.random() * (2 * Math.PI / 3); // upward spread
      const speed = 2.5 + Math.random() * 4.5;
      particles.push({
        x: width / 2 + (Math.random() - 0.5) * 40,
        y: height - 20,
        vx: (Math.random() - 0.5) * 6,
        vy: -Math.sin(angle) * speed,
        size: 3 + Math.random() * 4,
        color: colors[Math.floor(Math.random() * colors.length)],
        rotation: Math.random() * 360,
        vRot: (Math.random() - 0.5) * 12,
        opacity: 1,
        life: 0.9 + Math.random() * 0.3
      });
    }

    let start = performance.now();
    const duration = 750; // ms

    function render(now) {
      const elapsed = now - start;
      const progress = Math.min(1, elapsed / duration);
      ctx.clearRect(0, 0, width, height);

      let alive = false;
      for (let i = 0; i < particles.length; i++) {
        const p = particles[i];
        p.x += p.vx;
        p.y += p.vy;
        p.vy += 0.18; // gravity
        p.rotation += p.vRot;
        p.opacity = Math.max(0, 1 - (progress / p.life));

        if (p.opacity > 0) {
          alive = true;
          ctx.save();
          ctx.translate(p.x, p.y);
          ctx.rotate((p.rotation * Math.PI) / 180);
          ctx.globalAlpha = p.opacity;
          ctx.fillStyle = p.color;
          ctx.fillRect(-p.size / 2, -p.size / 2, p.size, p.size);
          ctx.restore();
        }
      }

      if (progress < 1 && alive) {
        requestAnimationFrame(render);
      } else {
        ctx.clearRect(0, 0, width, height);
      }
    }

    requestAnimationFrame(render);
  }

  /**
   * Position toggle background pill under active button
   */
  function updateTogglePill(toggleContainer, activeBtn) {
    const pill = toggleContainer.querySelector('.mkt-toggle-pill');
    if (!pill || !activeBtn) return;
    const btnRect = activeBtn.getBoundingClientRect();
    const containerRect = toggleContainer.getBoundingClientRect();
    const left = btnRect.left - containerRect.left;
    pill.style.width = `${btnRect.width}px`;
    pill.style.transform = `translateX(${left}px)`;
  }

  /**
   * Initialize Pricing Section
   */
  function initPricing() {
    const section = document.getElementById('pricing');
    if (!section) return;

    const toggle = section.querySelector('.mkt-pricing-toggle');
    const buttons = section.querySelectorAll('.mkt-toggle-btn');
    const priceEls = section.querySelectorAll('.mkt-price-val');
    const sublabelEls = section.querySelectorAll('.mkt-price-sublabel');
    const confettiCanvas = document.getElementById('mkt-confetti-canvas');
    const grid = section.querySelector('.mkt-pricing-grid');

    // Helper: update currency symbol visibility based on price value ('Free' vs numeric)
    function updateCurrencyVisibility(currencyEl, val) {
      if (!currencyEl) return;
      const isFree = val === 'Free' || typeof val === 'string';
      currencyEl.style.display = isFree ? 'none' : '';
    }

    // 1. Toggle billing logic
    function setBilling(mode, triggerCelebration) {
      PRICING_CONFIG.billing = mode;
      const isAnnual = mode === 'annual';

      buttons.forEach(btn => {
        const isTarget = btn.getAttribute('data-billing') === mode;
        btn.classList.toggle('active', isTarget);
        btn.setAttribute('aria-checked', isTarget ? 'true' : 'false');
        if (isTarget && toggle) {
          updateTogglePill(toggle, btn);
        }
      });

      // Update prices with smooth number transition
      priceEls.forEach(el => {
        const planKey = el.getAttribute('data-plan');
        const planData = PRICING_CONFIG.plans[planKey];
        if (!planData) return;

        const targetVal = isAnnual ? planData.annualPrice : planData.monthlyPrice;
        const currencyEl = el.parentElement ? el.parentElement.querySelector('.mkt-price-currency') : null;

        updateCurrencyVisibility(currencyEl, targetVal);

        if (targetVal === 'Free' || typeof targetVal === 'string') {
          el.textContent = targetVal;
        } else {
          const currentVal = parseInt(el.textContent, 10);
          if (isNaN(currentVal)) {
            el.textContent = targetVal;
          } else {
            animatePrice(el, currentVal, targetVal, 260);
          }
        }
      });

      // Update sublabels synchronized with selection
      sublabelEls.forEach(el => {
        const planKey = el.getAttribute('data-plan');
        const planData = PRICING_CONFIG.plans[planKey];
        if (!planData) return;

        if (isAnnual) {
          if (typeof planData.annualPrice === 'number') {
            const yearlyTotal = planData.annualPrice * 12;
            el.textContent = `Billed annually ($${yearlyTotal}/yr)`;
          } else {
            el.textContent = 'Billed annually';
          }
        } else {
          el.textContent = 'Billed monthly';
        }
      });

      // Trigger subtle celebration when annual is selected
      if (isAnnual && triggerCelebration) {
        triggerSubtleConfetti(confettiCanvas);
      }
    }

    buttons.forEach(btn => {
      btn.addEventListener('click', function () {
        const mode = this.getAttribute('data-billing');
        setBilling(mode, mode === 'annual');
      });
    });

    // Ensure initial currency symbol visibility matches active billing mode
    priceEls.forEach(el => {
      const planKey = el.getAttribute('data-plan');
      const planData = PRICING_CONFIG.plans[planKey];
      const currencyEl = el.parentElement ? el.parentElement.querySelector('.mkt-price-currency') : null;
      const initialVal = planData ? (PRICING_CONFIG.billing === 'annual' ? planData.annualPrice : planData.monthlyPrice) : el.textContent.trim();
      updateCurrencyVisibility(currencyEl, initialVal);
    });

    // Initialize pill position
    const activeBtn = toggle ? toggle.querySelector('.mkt-toggle-btn.active') : null;
    if (toggle && activeBtn) {
      updateTogglePill(toggle, activeBtn);
      window.addEventListener('resize', () => {
        const curActive = toggle.querySelector('.mkt-toggle-btn.active');
        if (curActive) updateTogglePill(toggle, curActive);
      }, { passive: true });
    }

    // 2. Entrance Animation via IntersectionObserver
    if ('IntersectionObserver' in window && grid) {
      const observer = new IntersectionObserver((entries) => {
        entries.forEach(entry => {
          if (entry.isIntersecting) {
            grid.classList.add('mkt-pricing-visible');
            observer.unobserve(entry.target);
          }
        });
      }, {
        threshold: 0.12,
        rootMargin: '0px 0px -40px 0px'
      });

      observer.observe(section);
    } else if (grid) {
      grid.classList.add('mkt-pricing-visible');
    }
  }

  // Auto-init on DOM readiness
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initPricing);
  } else {
    initPricing();
  }

  // Export config to window for inspectability/testing
  window.ZorvaPricingConfig = PRICING_CONFIG;
})();
