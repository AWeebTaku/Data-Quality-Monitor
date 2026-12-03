// Behaviour for the landing page. No scroll listeners: reveals, the nav state and the active link use IntersectionObserver.
(() => {
  const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const $$ = (s, r = document) => [...r.querySelectorAll(s)];

  // 1. Reveal on scroll, staggered inside groups that ask for it.
  $$("[data-stagger]").forEach((g) => [...g.children].forEach((c, i) => c.style.setProperty("--d", i * 80 + "ms")));
  const reveal = new IntersectionObserver((entries) => {
    entries.forEach((e) => { if (e.isIntersecting) { e.target.classList.add("in"); reveal.unobserve(e.target); } });
  }, { threshold: 0.18, rootMargin: "0px 0px -6% 0px" });
  $$(".reveal, [data-run]").forEach((el) => (reduce ? el.classList.add("in") : reveal.observe(el)));

  // 2. Nav gains a shadow once the page leaves the top.
  const nav = document.getElementById("nav");
  new IntersectionObserver(([e]) => nav.classList.toggle("scrolled", !e.isIntersecting)).observe(document.getElementById("top-sentinel"));

  // 3. The nav link of the section being read is underlined.
  const links = new Map($$("[data-link]").map((a) => [a.dataset.link, a]));
  const seen = new IntersectionObserver((entries) => {
    entries.forEach((e) => { if (e.isIntersecting) links.forEach((a, k) => a.classList.toggle("active", k === e.target.id)); });
  }, { rootMargin: "-45% 0px -50% 0px" });
  links.forEach((_, id) => { const s = document.getElementById(id); if (s) seen.observe(s); });

  // 4. Switch between pages of the app with a cross-fade. Arrow keys move between tabs.
  $$("[data-switcher]").forEach((box) => {
    const tabs = $$('[role="tab"]', box), slides = $$(".slide", box);
    slides.forEach((s) => s.removeAttribute("hidden"));
    const pick = (i, focus) => {
      tabs.forEach((t, j) => { t.setAttribute("aria-selected", j === i); t.tabIndex = j === i ? 0 : -1; });
      slides.forEach((s, j) => s.classList.toggle("on", j === i));
      if (focus) tabs[i].focus();
    };
    tabs.forEach((t, i) => {
      t.addEventListener("click", () => pick(i));
      t.addEventListener("keydown", (e) => {
        const n = e.key === "ArrowRight" ? (i + 1) % tabs.length : e.key === "ArrowLeft" ? (i + tabs.length - 1) % tabs.length : e.key === "Home" ? 0 : e.key === "End" ? tabs.length - 1 : null;
        if (n !== null) { e.preventDefault(); pick(n, true); }
      });
    });
  });

  // 5. Hero product image tilts a few degrees toward the pointer (fine pointers only).
  const tilt = document.getElementById("tilt");
  if (tilt && !reduce && matchMedia("(hover: hover) and (pointer: fine)").matches) {
    const img = tilt.querySelector("img");
    tilt.addEventListener("pointermove", (e) => {
      const r = tilt.getBoundingClientRect();
      const x = (e.clientX - r.left) / r.width - 0.5, y = (e.clientY - r.top) / r.height - 0.5;
      img.style.setProperty("--ry", (x * 5).toFixed(2) + "deg");
      img.style.setProperty("--rx", (-y * 4).toFixed(2) + "deg");
    });
    tilt.addEventListener("pointerleave", () => { img.style.setProperty("--ry", "0deg"); img.style.setProperty("--rx", "0deg"); });
  }

  // 6. Copy buttons confirm for a moment.
  $$(".copy").forEach((b) => {
    const label = b.querySelector("span");
    b.addEventListener("click", async () => {
      try { await navigator.clipboard.writeText(b.dataset.copy); label.textContent = "Copied"; b.classList.add("done"); }
      catch { label.textContent = "Press Ctrl+C"; }
      setTimeout(() => { label.textContent = "Copy"; b.classList.remove("done"); }, 1600);
    });
  });

  // 7. Mark the installers that match this computer. A browser cannot tell the Linux family, so it asks instead of guessing.
  const ua = (navigator.userAgentData?.platform || navigator.platform || "") + " " + navigator.userAgent;
  const os = /Win/i.test(ua) ? "windows" : /Mac|iPhone|iPad/i.test(ua) ? "mac" : /Linux|X11|CrOS/i.test(ua) ? "linux" : null;
  if (os === "linux") {
    const d = document.getElementById("detect");
    d.hidden = false; d.textContent = "You are on Linux. Pick the package for your distribution; the AppImage runs on any of them.";
  } else if (os) {
    $$(".platforms a[data-os]").forEach((a) => a.classList.toggle("mine", a.dataset.os === os));
  }
})();
