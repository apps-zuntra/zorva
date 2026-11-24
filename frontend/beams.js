/**
 * Beams Background Animation
 * Pure Vanilla JavaScript & HTML5 Canvas implementation
 * Renders soft, blurred cyan and blue beams rising upward on a dark near-black background.
 */
(function() {
    function initBeams() {
        const canvas = document.getElementById('beams-canvas');
        if (!canvas) return;

        const ctx = canvas.getContext('2d', { alpha: false });
        if (!ctx) return;

        let width = 0;
        let height = 0;
        let dpr = 1;
        let animationFrameId = null;
        let isVisible = true;

        // Beam configuration
        const BEAM_COUNT = 24;
        const COLOR_PALETTE = [
            { r: 6, g: 182, b: 212 },   // cyan-500
            { r: 34, g: 211, b: 238 },  // cyan-400
            { r: 59, g: 130, b: 246 },  // blue-500
            { r: 96, g: 165, b: 250 },  // blue-400
            { r: 14, g: 165, b: 233 },  // sky-500
            { r: 79, g: 70, b: 229 }    // indigo-600
        ];

        class Beam {
            constructor() {
                this.reset(true);
            }

            reset(initial = false) {
                this.x = Math.random() * width;
                this.y = initial ? Math.random() * height : height + Math.random() * 80;
                this.width = 40 + Math.random() * 80;
                this.length = 180 + Math.random() * 320;
                this.speed = 0.5 + Math.random() * 1.2;
                this.drift = (Math.random() - 0.5) * 0.3;
                this.baseAlpha = 0.12 + Math.random() * 0.18;
                this.pulseSpeed = 0.0015 + Math.random() * 0.003;
                this.pulseOffset = Math.random() * Math.PI * 2;
                this.color = COLOR_PALETTE[Math.floor(Math.random() * COLOR_PALETTE.length)];
            }

            update(now) {
                this.y -= this.speed;
                this.x += this.drift;

                // Subtle pulsing intensity
                this.currentAlpha = this.baseAlpha * (0.75 + 0.25 * Math.sin(now * this.pulseSpeed + this.pulseOffset));

                // Reset beam once it leaves top of view
                if (this.y + this.length < -50) {
                    this.reset(false);
                }
            }

            draw(ctx) {
                const grad = ctx.createLinearGradient(this.x, this.y + this.length, this.x, this.y);
                const { r, g, b } = this.color;
                grad.addColorStop(0, `rgba(${r}, ${g}, ${b}, 0)`);
                grad.addColorStop(0.35, `rgba(${r}, ${g}, ${b}, ${this.currentAlpha * 0.8})`);
                grad.addColorStop(0.7, `rgba(${r}, ${g}, ${b}, ${this.currentAlpha})`);
                grad.addColorStop(1, `rgba(${r}, ${g}, ${b}, 0)`);

                ctx.save();
                ctx.fillStyle = grad;
                ctx.filter = 'blur(16px)';
                ctx.fillRect(this.x - this.width / 2, this.y, this.width, this.length);
                ctx.restore();
            }
        }

        let beams = [];

        function resize() {
            const container = canvas.parentElement || document.body;
            width = container.clientWidth || window.innerWidth;
            height = container.clientHeight || window.innerHeight;
            dpr = Math.min(window.devicePixelRatio || 1, 2);

            canvas.width = Math.floor(width * dpr);
            canvas.height = Math.floor(height * dpr);
            canvas.style.width = width + 'px';
            canvas.style.height = height + 'px';

            ctx.scale(dpr, dpr);

            if (beams.length === 0) {
                for (let i = 0; i < BEAM_COUNT; i++) {
                    beams.push(new Beam());
                }
            }
        }

        function render(now) {
            if (!isVisible) {
                animationFrameId = requestAnimationFrame(render);
                return;
            }

            // Dark near-black base background
            ctx.fillStyle = '#06080e';
            ctx.fillRect(0, 0, width, height);

            // Subtle dark radial gradient ambient center glow
            const ambient = ctx.createRadialGradient(
                width * 0.5, height * 0.85, 20,
                width * 0.5, height * 0.5, width * 0.8
            );
            ambient.addColorStop(0, 'rgba(8, 47, 73, 0.45)');
            ambient.addColorStop(0.5, 'rgba(15, 23, 42, 0.25)');
            ambient.addColorStop(1, 'rgba(6, 8, 14, 0)');
            ctx.fillStyle = ambient;
            ctx.fillRect(0, 0, width, height);

            // Draw animated beams
            for (let i = 0; i < beams.length; i++) {
                beams[i].update(now);
                beams[i].draw(ctx);
            }

            animationFrameId = requestAnimationFrame(render);
        }

        window.addEventListener('resize', resize, { passive: true });
        document.addEventListener('visibilitychange', () => {
            isVisible = !document.hidden;
        });

        resize();
        animationFrameId = requestAnimationFrame(render);
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', initBeams);
    } else {
        initBeams();
    }
})();

