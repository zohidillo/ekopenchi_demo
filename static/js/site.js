/* Public site (templates/public/): the phone menu, the theme switch, the bottom action bar, the count-up numbers,
   the fallbacks of the scroll animations and the photo lightbox of a work page. No libraries; one global
   (window.Ekopenchi). The page is complete without this file: every text is in the HTML, every animation is an
   extra: the hidden starting states only exist under html.js (the <head> script) and html.js-motion (this file),
   and what is on the first screen at load is marked .seen so it never starts faded.
   Scroll-driven CSS (animation-timeline) does the animations where the browser has it; elsewhere one
   IntersectionObserver reveals the sections and one passive scroll listener (requestAnimationFrame, class and
   CSS-variable writes only) runs the action bar, the header line and the "Deraza qanday yasaladi" progress.
   prefers-reduced-motion: nothing moves, the numbers are final and the story is a plain list. */
(function () {
  'use strict';
  var root = document.documentElement;
  var reduced = window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches;
  var timelines = !!(window.CSS && CSS.supports && CSS.supports('animation-timeline: view()'));
  var THEME_KEY = 'ekopenchi.theme';

  function $all(selector, scope) { return Array.prototype.slice.call((scope || document).querySelectorAll(selector)); }

  /* ---------- phone menu: a full-height sheet; Esc and the links close it, focus returns to the button ---------- */
  function menu() {
    var toggle = document.querySelector('[data-menu-toggle]'), sheet = document.querySelector('[data-menu]');
    if (!toggle || !sheet) return;
    function set(open) {
      sheet.hidden = !open;
      toggle.setAttribute('aria-expanded', String(open));
      root.style.overflow = open ? 'hidden' : '';
      if (open) { var first = sheet.querySelector('nav a'); if (first) first.focus(); } else toggle.focus();
    }
    toggle.addEventListener('click', function () { set(true); });
    sheet.addEventListener('click', function (e) {
      if (e.target.closest('[data-menu-close]') || e.target.closest('a')) set(false);
    });
    document.addEventListener('keydown', function (e) { if (e.key === 'Escape' && !sheet.hidden) set(false); });
  }

  /* ---------- theme: auto (the device) / light / dark, kept in localStorage; the <head> script applies it early ---------- */
  function theme() {
    var group = document.querySelector('[data-theme-switch]');
    if (!group) return;
    var saved = 'auto';
    try { saved = localStorage.getItem(THEME_KEY) || 'auto'; } catch (e) { /* private mode: auto */ }
    $all('input', group).forEach(function (input) {
      input.checked = input.value === saved;
      input.addEventListener('change', function () {
        if (input.value === 'auto') delete root.dataset.theme; else root.dataset.theme = input.value;
        try {
          if (input.value === 'auto') localStorage.removeItem(THEME_KEY); else localStorage.setItem(THEME_KEY, input.value);
        } catch (e) { /* the choice still holds for this page */ }
      });
    });
    group.hidden = false;
  }

  /* ---------- count-up: once, about a second; the final number is already in the HTML ---------- */
  function countUp(el) {
    var target = parseInt(el.getAttribute('data-count'), 10), start = null;
    if (!(target > 0)) return;
    function frame(time) {
      if (start === null) start = time;
      var t = Math.min(1, (time - start) / 1000), eased = 1 - Math.pow(1 - t, 3);
      el.setAttribute('data-n', String(Math.round(target * eased)));
      if (t < 1) requestAnimationFrame(frame); else el.classList.remove('is-counting');
    }
    // the running number is drawn over the final one (CSS ::after): the layout never changes, nothing shifts
    el.setAttribute('data-n', '0');
    el.classList.add('is-counting');
    requestAnimationFrame(frame);
  }

  /* ---------- one observer: count-up everywhere, reveals and the process line where timelines are missing ---------- */
  function observe() {
    if (reduced || !('IntersectionObserver' in window)) return;
    var counters = $all('[data-count]'), fallback = !timelines;
    var reveals = $all('.reveal, .reveal-stagger');
    if (!fallback) {  // the scroll timelines reveal what comes into view; what is on the first screen at load stays put
      // (an observer, not getBoundingClientRect: no forced layout while the page is still being laid out)
      var first = new IntersectionObserver(function (entries) {
        entries.forEach(function (entry) { if (entry.isIntersecting) entry.target.classList.add('seen'); });
        first.disconnect();
      });
      reveals.forEach(function (el) { first.observe(el); });
      reveals = [];
    }
    var process = fallback ? $all('[data-process]') : [];
    if (fallback) root.classList.add('js-motion');
    var io = new IntersectionObserver(function (entries) {
      entries.forEach(function (entry) {
        var el = entry.target;
        if (el.hasAttribute('data-process')) {
          var ratio = entry.intersectionRatio;
          el.style.setProperty('--draw', ratio.toFixed(2));
          $all('.process-dot', el).forEach(function (dot, i) { dot.classList.toggle('is-done', ratio >= (i + 1) * 0.2); });
          return;
        }
        if (!entry.isIntersecting) return;
        io.unobserve(el);
        if (el.hasAttribute('data-count')) countUp(el); else el.classList.add('is-in');
      });
    }, {threshold: [0, 0.25, 0.5, 0.75, 1], rootMargin: '0px 0px -8% 0px'});
    counters.concat(reveals, process).forEach(function (el) { io.observe(el); });
  }

  /* ---------- the passive scroll loop: action bar, header line, story progress (no work when nothing changed) ---------- */
  function scrolling() {
    var bar = document.querySelector('[data-action-bar]'), header = document.querySelector('[data-header]');
    var story = !timelines && !reduced ? document.querySelector('[data-story]') : null;
    var steps = story ? $all('.story-step', story) : [];
    // nothing is read at start-up (scrollY would force a layout of the whole page): a reload in the middle of the
    // page restores the position with a scroll event, which runs update()
    var lastY = null, ticking = false, step = -1;
    function update() {
      ticking = false;
      var y = window.scrollY;
      if (lastY === null) lastY = y;
      if (bar) bar.classList.toggle('is-hidden', y > lastY + 4 && y > 120);
      if (bar && y < lastY - 4) bar.classList.remove('is-hidden');
      if (header) header.classList.toggle('is-scrolled', y > 8);
      if (story) {
        var box = story.getBoundingClientRect(), range = box.height - window.innerHeight;
        var p = range > 0 ? Math.min(1, Math.max(0, -box.top / range)) : 1;
        story.style.setProperty('--p', p.toFixed(3));
        var now = Math.min(4, Math.floor(p * 5));
        if (now !== step) { step = now; steps.forEach(function (el, i) { el.classList.toggle('is-on', i === now); }); }
      }
      lastY = y;
    }
    window.addEventListener('scroll', function () {
      if (!ticking) { ticking = true; requestAnimationFrame(update); }
    }, {passive: true});
    // the bar never covers what is being typed
    document.addEventListener('focusin', function (e) {
      if (e.target.matches('input, textarea, select')) root.classList.add('is-typing');
    });
    document.addEventListener('focusout', function () { root.classList.remove('is-typing'); });
  }

  /* ---------- lightbox of a work page: a native <dialog>, Tab stays on its buttons, arrows / swipe change ---------- */
  function lightbox() {
    var dialog = document.querySelector('[data-lightbox-dialog]');
    var links = $all('[data-lightbox]');
    if (!dialog || !links.length || typeof dialog.showModal !== 'function') return;
    var stage = dialog.querySelector('[data-lightbox-stage]'), counter = dialog.querySelector('[data-lightbox-count]');
    var closeBtn = dialog.querySelector('[data-lightbox-close]'), prevBtn = dialog.querySelector('[data-lightbox-prev]');
    var nextBtn = dialog.querySelector('[data-lightbox-next]');
    var index = 0, opener = null, startX = null;
    if (links.length < 2) { prevBtn.hidden = true; nextBtn.hidden = true; }

    function show(i) {
      index = (i + links.length) % links.length;
      var link = links[index], thumb = link.querySelector('img'), img = document.createElement('img');
      img.src = link.href;
      img.alt = thumb ? thumb.alt : '';
      img.width = +link.dataset.width;
      img.height = +link.dataset.height;
      img.decoding = 'async';
      stage.replaceChildren(img);
      counter.textContent = links.length > 1 ? (index + 1) + ' / ' + links.length : '';
    }
    links.forEach(function (link, i) {
      link.addEventListener('click', function (e) {
        if (e.ctrlKey || e.metaKey || e.shiftKey) return;
        e.preventDefault();
        opener = link;
        show(i);
        dialog.showModal();
        closeBtn.focus();
      });
    });
    closeBtn.addEventListener('click', function () { dialog.close(); });
    prevBtn.addEventListener('click', function () { show(index - 1); });
    nextBtn.addEventListener('click', function () { show(index + 1); });
    dialog.addEventListener('close', function () { stage.replaceChildren(); if (opener) opener.focus(); });
    stage.addEventListener('click', function (e) { if (e.target === stage) dialog.close(); });
    dialog.addEventListener('keydown', function (e) {
      if (e.key === 'ArrowLeft') { e.preventDefault(); show(index - 1); }
      else if (e.key === 'ArrowRight') { e.preventDefault(); show(index + 1); }
      else if (e.key === 'Tab') {
        var buttons = [closeBtn, prevBtn, nextBtn].filter(function (b) { return !b.hidden; });
        var at = buttons.indexOf(document.activeElement);
        e.preventDefault();
        buttons[(at + (e.shiftKey ? -1 : 1) + buttons.length) % buttons.length].focus();
      }
    });
    stage.addEventListener('touchstart', function (e) { startX = e.touches[0].clientX; }, {passive: true});
    stage.addEventListener('touchend', function (e) {
      if (startX === null) return;
      var dx = e.changedTouches[0].clientX - startX;
      startX = null;
      if (Math.abs(dx) > 50) show(index + (dx < 0 ? 1 : -1));
    });
  }

  menu();
  theme();
  observe();
  scrolling();
  lightbox();
  window.Ekopenchi = {reduced: reduced, timelines: timelines};
}());
