(function () {
  "use strict";

  var DEMO_TEMPLATES = {
    general: {
      label: "General meeting",
      sections: [
        {
          title: "Key decisions",
          items: [
            { text: "Target November 18 for launch once staging sign-off clears Monday.", user: true, quote: "q1" },
            { text: "Keep existing Free plan for students rather than building a separate tier.", user: true, quote: "q4" },
          ],
        },
        {
          title: "Action items",
          items: [
            { text: "Sam to patch annual toggle overlap on narrow viewports today.", user: true, quote: "q2" },
            { text: "Team to review student inquiry response before Friday.", user: false, quote: "q3" },
          ],
        },
      ],
    },
    "one-on-one": {
      label: "One-on-one",
      sections: [
        {
          title: "Progress & blockers",
          items: [
            { text: "Q4 launch readiness stays on track for November 18 pending staging.", user: true, quote: "q1" },
            { text: "Annual pricing toggle mobile bug queued for today.", user: true, quote: "q2" },
          ],
        },
        {
          title: "Next steps",
          items: [
            { text: "Point student pricing requests to the Free starter tier.", user: true, quote: "q4" },
          ],
        },
      ],
    },
    standup: {
      label: "Daily standup",
      sections: [
        {
          title: "Planned next",
          items: [
            { text: "Sam: fix annual toggle layout on small mobile screens.", user: true, quote: "q2" },
            { text: "Dana: complete staging sign-off Monday ahead of Nov 18 launch.", user: true, quote: "q1" },
          ],
        },
        {
          title: "Open questions",
          items: [
            { text: "Resolved with Alex: no dedicated student plan yet.", user: true, quote: "q3" },
          ],
        },
      ],
    },
  };

  function initMobileNav() {
    var toggle = document.getElementById("home-menu-btn");
    var drawer = document.getElementById("home-mobile-nav");
    if (!toggle || !drawer) return;

    function setOpen(open) {
      toggle.setAttribute("aria-expanded", open ? "true" : "false");
      drawer.classList.toggle("is-open", open);
      drawer.setAttribute("aria-hidden", open ? "false" : "true");
    }

    toggle.addEventListener("click", function (e) {
      e.stopPropagation();
      setOpen(!drawer.classList.contains("is-open"));
    });

    drawer.querySelectorAll("a").forEach(function (link) {
      link.addEventListener("click", function () { setOpen(false); });
    });

    document.addEventListener("click", function (e) {
      if (!drawer.contains(e.target) && !toggle.contains(e.target)) setOpen(false);
    });

    document.addEventListener("keydown", function (e) {
      if (e.key === "Escape" && drawer.classList.contains("is-open")) {
        setOpen(false);
        toggle.focus();
      }
    });
  }

  function initHeroDemo() {
    var stage = document.getElementById("hero-demo-stage");
    var enhContent = document.getElementById("demo-enh-content");
    var trList = document.getElementById("demo-tr-list");
    var tabMine = document.getElementById("demo-tab-mine");
    var tabEnh = document.getElementById("demo-tab-enh");
    var panelMine = document.getElementById("demo-panel-mine");
    var panelEnh = document.getElementById("demo-panel-enh");
    var enhBtn = document.getElementById("demo-enhance-btn");
    var enhLabel = document.getElementById("demo-enh-label");
    var tplToggle = document.getElementById("demo-tpl-toggle");
    var tplMenu = document.getElementById("demo-tpl-menu");
    var tplChip = document.getElementById("demo-tpl-chip");
    if (!stage || !enhContent || !trList) return;

    var activeTemplate = "general";
    var activeQuote = "q1";

    function highlightQuote(qId) {
      activeQuote = qId;
      trList.querySelectorAll(".demo-bubble").forEach(function (b) {
        b.classList.toggle("is-hit", b.getAttribute("data-quote") === qId);
      });
      enhContent.querySelectorAll(".demo-line").forEach(function (l) {
        l.classList.toggle("is-active", l.getAttribute("data-quote") === qId);
      });
    }

    function renderTemplate(tplId) {
      var tpl = DEMO_TEMPLATES[tplId] || DEMO_TEMPLATES.general;
      activeTemplate = tplId;
      if (tplChip) tplChip.textContent = tpl.label;

      enhContent.innerHTML = "";
      tpl.sections.forEach(function (sec) {
        var wrap = document.createElement("div");
        wrap.className = "demo-enh-sec";

        var h = document.createElement("h3");
        h.className = "demo-enh-h";
        h.textContent = sec.title;
        wrap.appendChild(h);

        var ul = document.createElement("ul");
        ul.className = "demo-enh-list";
        sec.items.forEach(function (item) {
          var li = document.createElement("li");
          li.className = "demo-line" + (item.user ? " is-user" : "");
          li.setAttribute("data-quote", item.quote);

          var dot = document.createElement("span");
          dot.className = "demo-dot";
          dot.setAttribute("aria-hidden", "true");
          li.appendChild(dot);

          var txt = document.createElement("span");
          txt.className = "demo-line-text";
          txt.textContent = item.text;
          li.appendChild(txt);

          var btn = document.createElement("button");
          btn.type = "button";
          btn.className = "demo-src-btn";
          btn.setAttribute("aria-label", "Show transcript quote");
          btn.setAttribute("title", "Show source quote");
          btn.innerHTML = '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><circle cx="11" cy="11" r="7"></circle><path d="m20 20-3.5-3.5"></path></svg>';
          btn.addEventListener("click", function () { highlightQuote(item.quote); });
          li.appendChild(btn);

          ul.appendChild(li);
        });
        wrap.appendChild(ul);
        enhContent.appendChild(wrap);
      });

      var firstQuote = tpl.sections[0] && tpl.sections[0].items[0] ? tpl.sections[0].items[0].quote : "q1";
      highlightQuote(firstQuote);
    }

    function setTab(which) {
      var isEnh = which === "enh";
      tabMine.classList.toggle("is-active", !isEnh);
      tabMine.setAttribute("aria-selected", !isEnh ? "true" : "false");
      tabEnh.classList.toggle("is-active", isEnh);
      tabEnh.setAttribute("aria-selected", isEnh ? "true" : "false");
      panelMine.hidden = isEnh;
      panelEnh.hidden = !isEnh;
    }

    tabMine.addEventListener("click", function () { setTab("mine"); });
    tabEnh.addEventListener("click", function () { setTab("enh"); });

    trList.querySelectorAll(".demo-bubble").forEach(function (bubble) {
      bubble.addEventListener("click", function () {
        setTab("enh");
        highlightQuote(bubble.getAttribute("data-quote"));
      });
    });

    if (enhBtn) {
      enhBtn.addEventListener("click", function () {
        var reduced = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
        if (reduced) {
          renderTemplate(activeTemplate);
          setTab("enh");
          return;
        }
        enhBtn.disabled = true;
        if (enhLabel) enhLabel.textContent = "Enhancing…";
        setTimeout(function () {
          renderTemplate(activeTemplate);
          setTab("enh");
          if (enhLabel) enhLabel.textContent = "Enhance";
          enhBtn.disabled = false;
        }, 280);
      });
    }

    if (tplToggle && tplMenu) {
      tplToggle.addEventListener("click", function (e) {
        e.stopPropagation();
        var nextOpen = tplMenu.hidden;
        tplMenu.hidden = !nextOpen;
        tplToggle.setAttribute("aria-expanded", nextOpen ? "true" : "false");
      });

      tplMenu.querySelectorAll("button").forEach(function (btn) {
        btn.addEventListener("click", function () {
          var chosen = btn.getAttribute("data-demo-tpl");
          tplMenu.querySelectorAll("button").forEach(function (b) {
            b.setAttribute("aria-checked", b === btn ? "true" : "false");
          });
          tplMenu.hidden = true;
          tplToggle.setAttribute("aria-expanded", "false");
          renderTemplate(chosen);
          setTab("enh");
        });
      });

      document.addEventListener("click", function (e) {
        if (!tplMenu.hidden && !tplMenu.contains(e.target) && !tplToggle.contains(e.target)) {
          tplMenu.hidden = true;
          tplToggle.setAttribute("aria-expanded", "false");
        }
      });
    }

    // Restrained pointer parallax on fine-pointer desktop viewports
    var finePointer = window.matchMedia && window.matchMedia("(hover: hover) and (pointer: fine)").matches;
    var reducedMotion = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (finePointer && !reducedMotion) {
      stage.addEventListener("mousemove", function (e) {
        var r = stage.getBoundingClientRect();
        var nx = ((e.clientX - r.left) / r.width - 0.5) * 2;
        var ny = ((e.clientY - r.top) / r.height - 0.5) * 2;
        stage.style.setProperty("--px", (nx * 6).toFixed(1) + "px");
        stage.style.setProperty("--py", (ny * 5).toFixed(1) + "px");
      });
      stage.addEventListener("mouseleave", function () {
        stage.style.setProperty("--px", "0px");
        stage.style.setProperty("--py", "0px");
      });
    }

    renderTemplate(activeTemplate);
    setTab("enh");
  }

  function initScrollWorkflow() {
    var track = document.getElementById("wf-track");
    var fill = document.getElementById("wf-line-fill");
    if (!track || !fill) return;

    var steps = Array.prototype.slice.call(track.querySelectorAll("[data-wf-step]"));
    if (!steps.length) return;

    var reduced = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (reduced) {
      fill.style.height = "100%";
      steps.forEach(function (s) { s.classList.add("is-active"); });
      return;
    }

    var ticking = false;

    function update() {
      ticking = false;
      var firstNum = steps[0].querySelector(".wf-num") || steps[0];
      var lastNum = steps[steps.length - 1].querySelector(".wf-num") || steps[steps.length - 1];
      var startY = firstNum.getBoundingClientRect().top;
      var endY = lastNum.getBoundingClientRect().top;
      var triggerY = window.innerHeight * 0.58;

      var totalDist = endY - startY;
      var progress = totalDist > 0 ? Math.min(1, Math.max(0, (triggerY - startY) / totalDist)) : 1;
      fill.style.height = (progress * 100).toFixed(1) + "%";

      steps.forEach(function (step, idx) {
        if (idx === 0) {
          step.classList.add("is-active");
          return;
        }
        var marker = step.querySelector(".wf-num") || step;
        var rect = marker.getBoundingClientRect();
        step.classList.toggle("is-active", rect.top <= triggerY + 24);
      });
    }

    function onScroll() {
      if (!ticking) {
        ticking = true;
        requestAnimationFrame(update);
      }
    }

    window.addEventListener("scroll", onScroll, { passive: true });
    window.addEventListener("resize", onScroll, { passive: true });
    update();
  }

  function initScrollReveals() {
    var targets = document.querySelectorAll("[data-reveal]");
    if (!targets.length) return;

    var reduced = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (reduced || typeof IntersectionObserver === "undefined") {
      targets.forEach(function (el) { el.classList.add("is-visible"); });
      return;
    }

    document.documentElement.classList.add("home-is-reveal");
    var io = new IntersectionObserver(function (entries) {
      entries.forEach(function (entry) {
        if (entry.isIntersecting) {
          entry.target.classList.add("is-visible");
          io.unobserve(entry.target);
        }
      });
    }, { threshold: 0.12, rootMargin: "0px 0px -32px 0px" });

    targets.forEach(function (el) { io.observe(el); });
  }

  function init() {
    initMobileNav();
    initHeroDemo();
    initScrollWorkflow();
    initScrollReveals();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
