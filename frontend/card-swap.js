/**
 * Zorva Platform Integration - 3D CardSwap
 * Adapted from React Bits CardSwap component into vanilla JavaScript.
 *
 * Implements:
 * - 3D stacked layout with perspective and skew
 * - 2nd-order spring ODE physics with settling bounce
 * - Staggered entrance fan-out animation
 * - Automatic swapping cycle (4000ms delay)
 * - Hover spread and pointer-driven parallax
 * - Mouse and touch drag/fling with velocity threshold
 * - Click-to-promote back cards (goTo)
 * - Viewport visibility observer & tab visibility pause
 * - prefers-reduced-motion support
 */

(function () {
  'use strict';

  const PERSPECTIVE = 900;
  const TAU = Math.PI * 2;
  const STEP = 1 / 240;
  const PAD = 32;
  const AXES = ['x', 'y', 'z', 'r', 'p'];
  const DOWN = { x: 0, y: 1 };

  function clamp(val, min, max) {
    return Math.min(max, Math.max(min, val));
  }

  function computeStackBounds({ width, height, cardDistance, verticalDistance, depth, skewAmount, visible, hoverSpread }) {
    const slope = Math.tan((skewAmount * Math.PI) / 180);
    const spread = 1 + Math.max(0, hoverSpread);
    let minX = Infinity;
    let maxX = -Infinity;
    let minY = Infinity;
    let maxY = -Infinity;

    for (let i = 0; i < visible; i++) {
      const scale = PERSPECTIVE / (PERSPECTIVE + i * depth);
      for (const u of [-width / 2, width / 2]) {
        for (const v of [-height / 2, height / 2]) {
          const x = (i * cardDistance * spread + u) * scale;
          const y = (-i * verticalDistance * spread + v + u * slope) * scale;
          minX = Math.min(minX, x);
          maxX = Math.max(maxX, x);
          minY = Math.min(minY, y);
          maxY = Math.max(maxY, y);
        }
      }
    }

    return {
      width: Math.ceil(maxX - minX + PAD * 2),
      height: Math.ceil(maxY - minY + PAD * 2),
      originX: PAD - minX,
      originY: PAD - minY
    };
  }

  function initCardSwap() {
    const root = document.getElementById('card-swap-root');
    if (!root) return;

    const stage = root.querySelector('.card-swap-stage');
    if (!stage) return;

    const slotEls = Array.from(root.querySelectorAll('.card-swap-slot'));
    const count = slotEls.length;
    if (count === 0) return;

    const reduce = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

    // Card & Stack Configuration
    const cardWidth = 460;
    const cardHeight = 340;
    const cardDistance = 60;
    const verticalDistance = 70;
    const depth = 90;
    const skewAmount = 6;
    const visibleCards = Math.min(3, count);
    const delay = 4000;
    const autoplay = true;
    const pauseOnHover = true;
    const draggable = true;
    const speed = 1.0;
    const bounce = 0.32;
    const parallax = 0.45;
    const hoverSpread = 0.12;
    const dim = 0.5;
    const cardRadius = 18;
    const intro = true;

    const bounds = computeStackBounds({
      width: cardWidth,
      height: cardHeight,
      cardDistance,
      verticalDistance,
      depth,
      skewAmount,
      visible: visibleCards,
      hoverSpread
    });

    const settings = {
      width: cardWidth,
      height: cardHeight,
      dx: cardDistance,
      dy: verticalDistance,
      dz: depth,
      skew: skewAmount,
      visible: visibleCards,
      delay,
      autoplay,
      pauseOnHover,
      draggable,
      speed: clamp(speed, 0.1, 4),
      bounce: clamp(bounce, 0, 1),
      parallax: clamp(parallax, 0, 1),
      hoverSpread: Math.max(0, hoverSpread),
      dim: clamp(dim, 0, 1),
      bounds
    };

    // Apply CSS variables to root
    root.style.setProperty('--swap-w', `${cardWidth}px`);
    root.style.setProperty('--swap-h', `${cardHeight}px`);
    root.style.setProperty('--swap-ox', `${bounds.originX}px`);
    root.style.setProperty('--swap-oy', `${bounds.originY}px`);
    root.style.setProperty('--swap-stage-w', `${bounds.width}px`);
    root.style.setProperty('--swap-stage-h', `${bounds.height}px`);
    root.style.setProperty('--swap-ratio', `${bounds.width} / ${bounds.height}`);
    root.style.setProperty('--swap-radius', `${cardRadius}px`);

    const deck = slotEls.map((el, index) => ({
      el,
      shade: el.querySelector('.card-swap-shade'),
      index,
      pos: index,
      from: index,
      hold: 0,
      nudge: 0,
      phase: 'rest',
      dir: DOWN,
      tilt: 0,
      top: 0,
      under: false,
      x: 0,
      y: 0,
      z: 0,
      r: 0,
      p: index,
      v: { x: 0, y: 0, z: 0, r: 0, p: 0 }
    }));

    const state = {
      order: Array.from({ length: count }, (_, i) => i),
      scale: 1,
      hovered: false,
      overCard: false,
      drag: null,
      dragged: false,
      inView: true,
      spread: 0,
      spreadV: 0,
      tx: 0,
      ty: 0,
      px: 0,
      py: 0,
      pvx: 0,
      pvy: 0,
      layers: 0,
      raf: 0,
      last: 0,
      timer: 0,
      queue: []
    };

    function slot(position, s) {
      const q = Math.min(position, s.visible);
      const spread = 1 + state.spread;
      return {
        x: q * s.dx * spread,
        y: -q * s.dy * spread,
        z: -q * s.dz,
        r: 0,
        p: q
      };
    }

    function clearance(s, dir) {
      return Math.abs(dir.x) * s.width + Math.abs(dir.y) * s.height + 12;
    }

    function targetOf(card, s, time) {
      if (card.phase === 'exit') {
        const base = slot(0, s);
        const reach = clearance(s, card.dir) * 1.3;
        return {
          x: base.x + card.dir.x * reach,
          y: base.y + card.dir.y * reach,
          z: base.z,
          r: card.tilt,
          p: 0
        };
      }
      if (card.phase === 'enter') {
        const base = slot(0, s);
        return {
          x: base.x,
          y: base.y + clearance(s, DOWN) * 1.3,
          z: base.z,
          r: 0,
          p: card.p
        };
      }
      const position = (time < card.hold ? card.from : card.pos) + card.nudge;
      return slot(Math.max(0, position), s);
    }

    function layerOf(card) {
      if (card.top) return 1000 + card.top;
      if (card.under) return 1;
      return 10 + (count - card.pos) * 2;
    }

    function write(card, s) {
      const { el, shade } = card;
      if (!el) return;
      el.style.transform = `translate3d(${card.x.toFixed(2)}px, ${card.y.toFixed(2)}px, ${card.z.toFixed(2)}px) rotate(${card.r.toFixed(3)}deg) skewY(${s.skew}deg)`;
      el.style.zIndex = String(layerOf(card));

      const fade = clamp(s.visible - card.p, 0, 1);
      el.style.opacity = fade < 1 ? fade.toFixed(3) : '';
      el.style.visibility = fade <= 0.001 ? 'hidden' : '';

      if (shade) {
        const depthT = clamp(card.p / Math.max(1, s.visible - 1), 0, 1);
        shade.style.opacity = (s.dim * 0.62 * depthT).toFixed(3);
      }

      el.style.cursor = card.phase === 'drag' ? 'grabbing' : card.pos > 0 ? 'pointer' : s.draggable ? 'grab' : '';
      if (card.pos === 0) {
        el.setAttribute('data-front', '');
      } else {
        el.removeAttribute('data-front');
      }
    }

    function writeStage(s) {
      const ox = s.bounds.originX + state.px;
      const oy = s.bounds.originY + state.py;
      stage.style.perspectiveOrigin = `${ox.toFixed(2)}px ${oy.toFixed(2)}px`;
    }

    function integrate(card, target, omega, zeta, dt) {
      const k = omega * omega;
      const d = 2 * zeta * omega;
      const steps = Math.max(1, Math.ceil(dt / STEP));
      const h = dt / steps;
      for (let i = 0; i < steps; i++) {
        for (const axis of AXES) {
          const velocity = card.v[axis] + (k * (target[axis] - card[axis]) - d * card.v[axis]) * h;
          card.v[axis] = velocity;
          card[axis] += velocity * h;
        }
      }
    }

    function scalar(value, velocity, target, omega, zeta, dt) {
      const k = omega * omega;
      const d = 2 * zeta * omega;
      const steps = Math.max(1, Math.ceil(dt / STEP));
      const h = dt / steps;
      let x = value;
      let v = velocity;
      for (let i = 0; i < steps; i++) {
        v += (k * (target - x) - d * v) * h;
        x += v * h;
      }
      return [x, v];
    }

    function frame(time) {
      state.raf = 0;
      const s = settings;
      const dt = state.last ? Math.min(0.05, (time - state.last) / 1000) : 1 / 60;
      state.last = time;
      const spd = s.speed;
      const restOmega = TAU * 1.7 * spd;
      const restZeta = reduce ? 1 : 1 - 0.72 * s.bounce;
      const exitOmega = TAU * 1.9 * spd;
      let busy = false;

      const spreadTarget = state.hovered && !reduce ? s.hoverSpread : 0;
      [state.spread, state.spreadV] = scalar(state.spread, state.spreadV, spreadTarget, TAU * 1.4, 0.9, dt);
      [state.px, state.pvx] = scalar(state.px, state.pvx, reduce ? 0 : state.tx, TAU * 1.1, 1, dt);
      [state.py, state.pvy] = scalar(state.py, state.pvy, reduce ? 0 : state.ty, TAU * 1.1, 1, dt);

      if (
        Math.abs(state.spread - spreadTarget) > 0.0005 ||
        Math.abs(state.spreadV) > 0.0005 ||
        Math.abs(state.px - state.tx) > 0.05 ||
        Math.abs(state.py - state.ty) > 0.05 ||
        Math.abs(state.pvx) + Math.abs(state.pvy) > 0.05
      ) {
        busy = true;
      }

      writeStage(s);

      for (const card of deck) {
        if (card.phase === 'drag') {
          busy = true;
          write(card, s);
          continue;
        }

        const target = targetOf(card, s, time);
        const moving = card.phase === 'exit' || card.phase === 'enter';
        integrate(card, target, moving ? exitOmega : restOmega, moving ? 1 : restZeta, dt);

        if (card.phase === 'exit') {
          const base = slot(0, s);
          const travelled = (card.x - base.x) * card.dir.x + (card.y - base.y) * card.dir.y;
          if (travelled >= clearance(s, card.dir)) {
            card.phase = 'rest';
            card.top = 0;
            card.hold = 0;
          }
        } else if (card.phase === 'enter') {
          const base = slot(0, s);
          if (card.y - base.y >= clearance(s, DOWN)) {
            card.phase = 'rest';
            card.under = false;
            card.hold = 0;
          }
        }

        if (card.hold > time || card.phase !== 'rest') busy = true;

        for (const axis of AXES) {
          const limit = axis === 'p' ? 0.001 : 0.02;
          if (Math.abs(target[axis] - card[axis]) > limit || Math.abs(card.v[axis]) > limit) {
            busy = true;
          }
        }

        write(card, s);
      }

      if (busy) {
        state.raf = requestAnimationFrame(frame);
      } else {
        state.last = 0;
        for (const card of deck) {
          if (card.top && card.phase === 'rest') card.top = 0;
        }
      }
    }

    function wake() {
      if (!state.raf) state.raf = requestAnimationFrame(frame);
    }

    function paused() {
      const s = settings;
      return (
        !s.autoplay ||
        count < 2 ||
        (s.pauseOnHover && state.overCard) ||
        state.drag ||
        !state.inView ||
        document.visibilityState === 'hidden'
      );
    }

    function schedule() {
      clearTimeout(state.timer);
      state.timer = 0;
      if (paused()) return;
      state.timer = window.setTimeout(() => {
        state.timer = 0;
        shift(1);
      }, Math.max(400, settings.delay));
    }

    function settleOrder(time, stagger) {
      state.order.forEach((index, position) => {
        const card = deck[index];
        if (card.pos === position) return;
        card.from = card.pos;
        card.pos = position;
        card.hold = time + Math.max(0, position) * stagger;
      });
    }

    function shift(direction, options = {}) {
      if (count < 2) return;
      const s = settings;
      const time = performance.now();
      const stagger = 0.05 / s.speed;

      if (direction > 0) {
        const front = deck[state.order[0]];
        state.order = [...state.order.slice(1), front.index];
        settleOrder(time, stagger * 1000);
        front.phase = 'exit';
        front.dir = options.dir ?? DOWN;
        front.tilt = options.tilt ?? 0;
        front.top = ++state.layers;
        front.under = false;
        front.nudge = 0;
        front.hold = 0;
        if (options.velocity) {
          front.v.x = options.velocity.x;
          front.v.y = options.velocity.y;
        }
      } else {
        const back = deck[state.order[count - 1]];
        state.order = [back.index, ...state.order.slice(0, count - 1)];
        settleOrder(time, stagger * 1000);
        back.phase = 'enter';
        back.top = 0;
        back.under = true;
        back.nudge = 0;
        back.hold = 0;
      }

      deck.forEach(card => {
        if (card.phase === 'rest') card.nudge = 0;
      });

      wake();
      schedule();
    }

    function goTo(position) {
      state.queue.forEach(clearTimeout);
      state.queue = [];
      const gap = 110 / settings.speed;
      for (let i = 0; i < position; i++) {
        state.queue.push(window.setTimeout(() => shift(1), i * gap));
      }
    }

    function fit() {
      const s = settings;
      const w = root.clientWidth;
      const h = root.clientHeight;
      const scale = Math.min(1, w / s.bounds.width, h > 0 ? h / s.bounds.height : 1);
      state.scale = scale > 0 ? scale : 1;
      stage.style.transform = `translate(-50%, -50%) scale(${state.scale.toFixed(4)})`;
    }

    function local(event) {
      const box = root.getBoundingClientRect();
      return {
        x: event.clientX - box.left,
        y: event.clientY - box.top,
        w: box.width,
        h: box.height
      };
    }

    function onMove(event) {
      const s = settings;
      if (event.pointerType !== 'touch') {
        const point = local(event);
        const nx = clamp((point.x / Math.max(1, point.w)) * 2 - 1, -1, 1);
        const ny = clamp((point.y / Math.max(1, point.h)) * 2 - 1, -1, 1);
        state.tx = nx * s.parallax * 0.35 * s.bounds.width;
        state.ty = ny * s.parallax * 0.35 * s.bounds.height;
        state.hovered = true;

        const overCard = Boolean(event.target.closest && event.target.closest('[data-swap-index]'));
        if (overCard !== state.overCard) {
          state.overCard = overCard;
          schedule();
        }
        wake();
      }

      const drag = state.drag;
      if (!drag || drag.id !== event.pointerId) return;

      const rawDx = event.clientX - drag.startX;
      const rawDy = event.clientY - drag.startY;
      const dx = rawDx / state.scale;
      const dy = rawDy / state.scale;

      if (!drag.active) {
        // Prevent accidental card drag on mobile vertical scroll
        if (event.pointerType === 'touch' && Math.abs(rawDy) > Math.abs(rawDx) * 1.5 && Math.abs(rawDy) > 8) {
          state.drag = null;
          return;
        }

        if (Math.hypot(dx, dy) < 6) return;
        drag.active = true;
        state.dragged = true;
        const card = deck[drag.index];
        card.phase = 'drag';
        card.v = { x: 0, y: 0, z: 0, r: 0, p: 0 };
        try {
          root.setPointerCapture(event.pointerId);
        } catch (_) {}
        root.style.cursor = 'grabbing';
      }

      const card = deck[drag.index];
      const base = slot(0, s);
      card.x = base.x + dx;
      card.y = base.y + dy;
      card.z = base.z;
      card.r = clamp(dx * 0.035, -9, 9);
      card.p = 0;

      const time = performance.now();
      drag.samples.push({ x: card.x, y: card.y, t: time });
      while (drag.samples.length > 2 && time - drag.samples[0].t > 90) {
        drag.samples.shift();
      }

      const progress = clamp(Math.hypot(dx, dy) / (Math.min(s.width, s.height) * 0.3), 0, 1);
      const nextCard = deck[state.order[1]];
      if (nextCard && nextCard.phase === 'rest') {
        nextCard.nudge = -0.22 * progress;
      }

      wake();
    }

    function onLeave(event) {
      if (event.pointerType === 'touch') return;
      if (state.drag && state.drag.active) return;
      state.hovered = false;
      state.overCard = false;
      state.tx = 0;
      state.ty = 0;
      schedule();
      wake();
    }

    function onDown(event) {
      const s = settings;
      state.dragged = false;
      if (!s.draggable || event.button > 0 || count < 2) return;

      const target = event.target.closest && event.target.closest('[data-swap-index]');
      if (!target || !root.contains(target)) return;

      const index = Number(target.getAttribute('data-swap-index'));
      if (index !== state.order[0] || deck[index].phase !== 'rest') return;

      state.drag = {
        id: event.pointerId,
        index,
        startX: event.clientX,
        startY: event.clientY,
        active: false,
        samples: []
      };
      schedule();
    }

    function onUp(event) {
      const drag = state.drag;
      if (!drag || drag.id !== event.pointerId) return;
      state.drag = null;
      root.style.cursor = '';

      if (!drag.active) {
        schedule();
        return;
      }

      try {
        root.releasePointerCapture(event.pointerId);
      } catch (_) {}

      const s = settings;
      const card = deck[drag.index];
      const base = slot(0, s);
      const first = drag.samples[0];
      const lastSample = drag.samples[drag.samples.length - 1];
      const span = first && lastSample ? Math.max(0.016, (lastSample.t - first.t) / 1000) : 1;
      const velocity = first && lastSample && lastSample !== first
        ? { x: (lastSample.x - first.x) / span, y: (lastSample.y - first.y) / span }
        : { x: 0, y: 0 };

      const offset = { x: card.x - base.x, y: card.y - base.y };
      const distance = Math.hypot(offset.x, offset.y);
      const fling = Math.hypot(velocity.x, velocity.y);

      const nextCard = deck[state.order[1]];
      if (nextCard) nextCard.nudge = 0;

      if (event.type !== 'pointercancel' && (distance > Math.min(s.width, s.height) * 0.3 || fling > 700)) {
        const aim = { x: offset.x + velocity.x * 0.12, y: offset.y + velocity.y * 0.12 };
        const length = Math.hypot(aim.x, aim.y) || 1;
        card.phase = 'rest';
        shift(1, {
          dir: { x: aim.x / length, y: aim.y / length },
          tilt: card.r,
          velocity
        });
      } else {
        card.phase = 'rest';
        card.v.x = velocity.x;
        card.v.y = velocity.y;
        wake();
        schedule();
      }
    }

    function onClick(event) {
      if (state.dragged) {
        state.dragged = false;
        return;
      }
      const target = event.target.closest && event.target.closest('[data-swap-index]');
      if (!target || !root.contains(target)) return;

      const index = Number(target.getAttribute('data-swap-index'));
      const position = state.order.indexOf(index);
      if (position > 0) {
        goTo(position);
      }
    }

    function onVisibility() {
      schedule();
    }

    function onKeyDown(event) {
      if (event.key === 'ArrowRight' || event.key === 'ArrowDown') {
        event.preventDefault();
        shift(1);
      } else if (event.key === 'ArrowLeft' || event.key === 'ArrowUp') {
        event.preventDefault();
        shift(-1);
      }
    }

    // Intro Animation Setup
    const now = performance.now();
    if (settings.intro && !reduce) {
      deck.forEach(card => {
        card.from = 0;
        card.hold = now + (card.pos * 70) / settings.speed;
      });
      if (stage.animate) {
        stage.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 420, easing: 'ease-out' });
      }
    } else {
      deck.forEach(card => {
        Object.assign(card, slot(card.pos, settings));
      });
    }

    fit();
    writeStage(settings);
    deck.forEach(card => write(card, settings));
    wake();

    // Resize & Intersection Observers
    let resizeObserver = null;
    if (typeof ResizeObserver !== 'undefined') {
      resizeObserver = new ResizeObserver(fit);
      resizeObserver.observe(root);
    } else {
      window.addEventListener('resize', fit);
    }

    let intersectionObserver = null;
    if (typeof IntersectionObserver !== 'undefined') {
      intersectionObserver = new IntersectionObserver(entries => {
        state.inView = entries[entries.length - 1] ? entries[entries.length - 1].isIntersecting : true;
        schedule();
      }, { threshold: 0.1 });
      intersectionObserver.observe(root);
    }

    root.addEventListener('pointermove', onMove);
    root.addEventListener('pointerleave', onLeave);
    root.addEventListener('pointerdown', onDown);
    root.addEventListener('pointerup', onUp);
    root.addEventListener('pointercancel', onUp);
    root.addEventListener('click', onClick);
    root.addEventListener('keydown', onKeyDown);
    document.addEventListener('visibilitychange', onVisibility);

    schedule();

    // Expose cleanup and API for debugging/testing
    window.__cardSwapApi = {
      next: () => shift(1),
      prev: () => shift(-1),
      goTo: (pos) => goTo(pos),
      getState: () => ({ order: [...state.order], inView: state.inView }),
      destroy: () => {
        cancelAnimationFrame(state.raf);
        clearTimeout(state.timer);
        state.queue.forEach(clearTimeout);
        if (resizeObserver) resizeObserver.disconnect();
        if (intersectionObserver) intersectionObserver.disconnect();
        root.removeEventListener('pointermove', onMove);
        root.removeEventListener('pointerleave', onLeave);
        root.removeEventListener('pointerdown', onDown);
        root.removeEventListener('pointerup', onUp);
        root.removeEventListener('pointercancel', onUp);
        root.removeEventListener('click', onClick);
        root.removeEventListener('keydown', onKeyDown);
        document.removeEventListener('visibilitychange', onVisibility);
      }
    };
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initCardSwap);
  } else {
    initCardSwap();
  }
})();

