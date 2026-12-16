/* Door and window constructor: templates/public/calculator.html and the CRM "Kalkulyator" pages.
 * Draws the construction of calc-model.js as inline SVG (viewBox in mm), lets the visitor pick a ready model, type
 * the sizes, tap a part to change how it opens, split or merge it, drag an impost, undo, and share a link (?m=).
 * The price comes from the server 400 ms after the last change (the request before it is aborted); the drawing
 * never waits for it. No libraries.
 *
 * Root [data-calc]; the config is the json_script "calc-config":
 *   {mode, endpoint, limits, labels, templates: [{id, name, kind, structure}], note, phones, telegram}
 *   mode "public" and "test": the price bar ("test": the admin endpoint; static/js/calc-test.js draws its breakdown
 *   from the "calc:price" event every answer fires on the root); "editor": no price, every change is written to
 *   [data-calc-output] (the hidden input of the CalcTemplate form) and [data-calc-kind] sets the kind.
 * [data-calc-thumb='<JSON>']: a small drawing (CRM model list); [data-calc-view]: read-only with dimensions (CRM lead).
 * root.calcNow() -> {c, name}; each change fires "calc:change" (static/js/lead.js).
 *
 * Opening symbols (the drawing and the edit sheet's pictograms use the same code):
 *   - the dashed lines start at the two HINGE-side corners and meet at the middle of the HANDLE side;
 *     "*_left" = hinges on the left, handle on the right ("*_right" is the mirror);
 *   - a tilt triangle starts at the two bottom corners and meets at the top middle;
 *   - a window sash has a small rounded handle at the middle of its handle side (a "tilt" sash: at the top),
 *     a door leaf a lever handle 1000 mm above its bottom. door_left + door_right side by side is a double door
 *     whose two leaves both open and both have a handle, meeting in the middle. */
(function () {
  'use strict';
  var M = window.CalcModel;
  var NS = 'http://www.w3.org/2000/svg';
  var FRAME = 60, IMPOST = 40, SASH = 55, OVERLAP = 10;  // drawn profile widths, mm (IMPOST: half the impost)
  var LABELS = {};  // {open: [short label, aria text]} from the config (src/apps/public/calculator.py)
  var uid = 0;

  function esc(text) {
    return String(text).replace(/[&<>"']/g, function (ch) {
      return {'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[ch];
    });
  }
  function n(v) { return Math.round(v * 10) / 10; }
  function rect(x, y, w, h, cls, extra) {
    return '<rect x="' + n(x) + '" y="' + n(y) + '" width="' + n(Math.max(w, 0)) + '" height="' + n(Math.max(h, 0)) +
      '" class="' + cls + '"' + (extra || '') + '/>';
  }
  function line(x1, y1, x2, y2, cls) {
    return '<line x1="' + n(x1) + '" y1="' + n(y1) + '" x2="' + n(x2) + '" y2="' + n(y2) + '" class="' + cls + '"/>';
  }
  function text(x, y, value, cls, size, rotate) {
    return '<text x="' + n(x) + '" y="' + n(y) + '" class="' + cls + '" font-size="' + n(size) + '"' +
      (rotate ? ' transform="rotate(-90 ' + n(x) + ' ' + n(y) + ')"' : '') + ' text-anchor="middle">' + value + '</text>';
  }

  /* ---------- symbols and handles (see the convention above) ---------- */

  function symbol(open, x, y, w, h) {
    var out = '', left = /_left$/.test(open), turn = open !== 'fixed' && open !== 'tilt';
    if (turn) {
      var hinge = left ? x : x + w, handle = left ? x + w : x;
      out += '<polyline points="' + [hinge, y, handle, y + h / 2, hinge, y + h].map(n).join(' ') + '" class="cz-sym"/>';
    }
    if (open === 'tilt' || /^tilt_turn/.test(open)) {
      out += '<polyline points="' + [x, y + h, x + w / 2, y, x + w, y + h].map(n).join(' ') + '" class="cz-sym"/>';
    }
    return out;
  }

  function pill(x, y, w, h, cls) { return rect(x, y, w, h, cls || '', ' rx="' + n(Math.min(w, h) / 2) + '"'); }

  function handle(open, sash, leafBottom, s) {
    var t = Math.max(26, 4 * s), len = Math.max(110, 15 * s), left = /_left$/.test(open), out;
    var hx = left ? sash.x + sash.w - SASH / 2 : sash.x + SASH / 2;
    if (open === 'tilt') out = pill(sash.x + sash.w / 2 - len / 2, sash.y + SASH / 2 - t / 2, len, t);
    else if (M.isDoor(open)) {
      var hy = sash.h > 1400 ? leafBottom - 1000 : sash.y + sash.h / 2, plate = Math.max(200, 24 * s);
      var lever = Math.max(150, 18 * s);  // points to the middle of the leaf
      out = pill(hx - t / 2, hy - plate / 2, t, plate) + pill(left ? hx - lever : hx, hy - t / 2, lever, t);
    } else out = pill(hx - t / 2, sash.y + sash.h / 2 - len / 2, t, len);
    return '<g class="cz-handle">' + out + '</g>';
  }

  /* ---------- the drawing ---------- */

  function sizeLabel(l) { return M.cm(l.w) + ' × ' + M.cm(l.h); }

  function partLabel(l, i) {
    var fill = l.fill === 'panel' ? ', panel' : l.fill === 'half_panel' ? ', pasti panel' : '';
    return (i + 1) + "-bo'lak: " + sizeLabel(l) + ' sm, ' + LABELS[l.open][1] + fill;
  }

  function leafMarkup(c, l, s, hatch) {
    var L = l.x === 0 ? FRAME : IMPOST, R = l.x + l.w === c.width ? FRAME : IMPOST;
    var T = l.y === 0 ? FRAME : IMPOST, B = l.y + l.h === c.height ? FRAME : IMPOST;
    var o = {x: l.x + L, y: l.y + T, w: l.w - L - R, h: l.h - T - B}, out = '', g = o;
    if (l.open !== 'fixed') {
      var sash = {x: o.x - OVERLAP, y: o.y - OVERLAP, w: o.w + 2 * OVERLAP, h: o.h + 2 * OVERLAP};
      out += rect(sash.x, sash.y, sash.w, sash.h, 'cz-sash');
      g = {x: sash.x + SASH, y: sash.y + SASH, w: sash.w - 2 * SASH, h: sash.h - 2 * SASH};
    }
    var panelFill = ' fill="url(#' + hatch + ')"';
    if (l.fill === 'glass') out += rect(g.x, g.y, g.w, g.h, 'cz-glass');
    else if (l.fill === 'panel') out += rect(g.x, g.y, g.w, g.h, 'cz-panel', panelFill);
    else {
      var cut = l.y + l.h - M.panelHeight(l.h);
      out += rect(g.x, g.y, g.w, cut - 25 - g.y, 'cz-glass') + rect(g.x, cut + 25, g.w, g.y + g.h - cut - 25, 'cz-panel', panelFill);
    }
    out += symbol(l.open, g.x, g.y, g.w, g.h);
    if (l.open !== 'fixed') out += handle(l.open, sash, l.y + l.h, s);
    return {markup: out, glass: g};
  }

  /* {markup, viewBox, width, height} of construction c at s millimetres per pixel.
     o: {thumb, selected: path, interactive} */
  function draw(c, s, o) {
    o = o || {};
    var W = c.width, H = c.height, leaves = M.measureLeaves(c), splits = M.measureSplits(c);
    var hatch = 'czh' + (++uid), font = 13 * s, out = [];
    var bottom = edges(leaves.filter(function (l) { return l.y + l.h === H; }), 'x', 'w');
    var right = edges(leaves.filter(function (l) { return l.x + l.w === W; }), 'y', 'h');
    var dims = !o.thumb;
    var mt = dims ? 30 : 3, ml = dims ? 34 : 3, mb = dims && bottom.length > 2 ? 30 : 3, mr = dims && right.length > 2 ? 34 : 3;
    out.push('<defs><pattern id="' + hatch + '" patternUnits="userSpaceOnUse" width="' + n(9 * s) + '" height="' + n(9 * s) +
      '" patternTransform="rotate(45)"><rect width="' + n(9 * s) + '" height="' + n(9 * s) + '" class="cz-panel"/>' +
      line(0, 0, 0, 9 * s, 'cz-hatch') + '</pattern></defs>');
    out.push(rect(0, 0, W, H, 'cz-frame'));
    leaves.forEach(function (l, i) {
      var drawn = leafMarkup(c, l, s, hatch), label = '';
      if (dims) {
        var one = sizeLabel(l), fs = 12 * s, room = (drawn.glass.w / s) - 8;
        if (room >= one.length * 7) label = text(l.x + l.w / 2, drawn.glass.y + drawn.glass.h - 10 * s, one, 'cz-size', fs);
        else if (room >= 30) {
          label = text(l.x + l.w / 2, drawn.glass.y + drawn.glass.h - 24 * s, M.cm(l.w), 'cz-size', fs) +
            text(l.x + l.w / 2, drawn.glass.y + drawn.glass.h - 10 * s, '× ' + M.cm(l.h), 'cz-size', fs);
        }
      }
      if (o.interactive) {
        out.push('<g class="cz-part' + (o.selected === l.path ? ' is-selected' : '') + '" data-path="' + l.path +
          '" role="button" tabindex="0" aria-label="' + esc(partLabel(l, i)) + '">' + rect(l.x, l.y, l.w, l.h, 'cz-hit') +
          drawn.markup + label + rect(l.x + 4 * s, l.y + 4 * s, l.w - 8 * s, l.h - 8 * s, 'cz-hl') + '</g>');
      } else out.push(drawn.markup + label);
    });
    splits.forEach(function (sp) {
      var at = 0;
      sp.sizes.slice(0, -1).forEach(function (size, i) {
        at += size;
        var v = sp.dir === 'v', p = (v ? sp.x : sp.y) + at;
        var a = v ? sp.y + (sp.y === 0 ? FRAME : 0) : sp.x + (sp.x === 0 ? FRAME : 0);
        var b = v ? sp.y + sp.h - (sp.y + sp.h === H ? FRAME : 0) : sp.x + sp.w - (sp.x + sp.w === W ? FRAME : 0);
        out.push(v ? rect(p - IMPOST, a, 2 * IMPOST, b - a, 'cz-impost') : rect(a, p - IMPOST, b - a, 2 * IMPOST, 'cz-impost'));
        if (o.interactive) {
          var grip = 26 * s, gw = 6 * s, hit = 22 * s, mid = (a + b) / 2;
          var attrs = ' data-split="' + sp.path + '" data-i="' + i + '"';
          out.push(v ? pill(p - gw / 2, mid - grip / 2, gw, grip, 'cz-grip') : pill(mid - grip / 2, p - gw / 2, grip, gw, 'cz-grip'));
          out.push(v ? rect(p - hit, a, 2 * hit, b - a, 'cz-mullion cz-mullion-v', attrs)
            : rect(a, p - hit, b - a, 2 * hit, 'cz-mullion cz-mullion-h', attrs));
        }
      });
    });
    if (dims) {
      out.push(dimLine([0, W], -12 * s, false, s, font, -5 * s));
      out.push(dimLine([0, H], -14 * s, true, s, font, -5 * s));
      if (bottom.length > 2) out.push(dimLine(bottom, H + 10 * s, false, s, font, 16 * s));
      if (right.length > 2) out.push(dimLine(right, W + 10 * s, true, s, font, 16 * s));
    }
    return {
      markup: out.join(''), width: (W / s) + ml + mr, height: (H / s) + mt + mb,
      viewBox: [-ml * s, -mt * s, W + (ml + mr) * s, H + (mt + mb) * s].map(n).join(' ')
    };
  }

  function edges(items, pos, size) {
    var set = {};
    items.forEach(function (l) { set[l[pos]] = 1; set[l[pos] + l[size]] = 1; });
    return Object.keys(set).map(Number).sort(function (a, b) { return a - b; });
  }

  /* A dimension chain: the line at `at` (y for horizontal, x for vertical), ticks at every edge, one label per
     segment, `gap` from the line to the text baseline. */
  function dimLine(stops, at, vertical, s, font, gap) {
    var out = '', tick = 5 * s;
    stops.forEach(function (p, i) {
      out += vertical ? line(at - tick, p, at + tick, p, 'cz-dim') : line(p, at - tick, p, at + tick, 'cz-dim');
      if (i) {
        var mid = (stops[i - 1] + p) / 2, label = M.cm(p - stops[i - 1]);
        out += vertical ? line(at, stops[i - 1], at, p, 'cz-dim') + text(at + gap, mid, label, 'cz-dim-text', font, true)
          : line(stops[i - 1], at, p, at, 'cz-dim') + text(mid, at + gap, label, 'cz-dim-text', font);
      }
    });
    return out;
  }

  function thumb(svg, c) {
    var s = Math.max(c.width / 110, c.height / 74), d = draw(c, s, {thumb: true});
    svg.setAttribute('viewBox', d.viewBox);
    svg.innerHTML = d.markup;
  }

  function pictogram(open, door) {
    var h = door ? 96 : 76;
    return '<svg class="cz-svg" viewBox="0 0 60 ' + h + '" aria-hidden="true" focusable="false">' + rect(1, 1, 58, h - 2, 'cz-frame') +
      rect(10, 10, 40, h - 20, 'cz-glass') + symbol(open, 10, 10, 40, h - 20) + '</svg>';
  }

  document.querySelectorAll('[data-calc-thumb],[data-calc-view]').forEach(function (svg) {
    try {
      var c = JSON.parse(svg.getAttribute('data-calc-thumb') || svg.getAttribute('data-calc-view')), d;
      if (svg.hasAttribute('data-calc-thumb')) return thumb(svg, c);
      d = draw(c, Math.max(c.width / 560, c.height / 480));
      svg.setAttribute('viewBox', d.viewBox);
      svg.innerHTML = d.markup;
    } catch (e) { /* a broken row stays empty */ }
  });
  window.CalcDraw = {draw: draw, thumb: thumb};

  /* ---------- the constructor ---------- */

  var rootEl = document.querySelector('[data-calc]');
  var configEl = document.getElementById('calc-config');
  if (!rootEl || !configEl || !M) return;
  var config = JSON.parse(configEl.textContent);
  LABELS = config.labels;
  var limits = config.limits, mode = config.mode || 'public';
  function $(sel) { return rootEl.querySelector(sel); }
  var svg = $('[data-calc-svg]'), stage = $('[data-calc-draw]'), errorBox = $('[data-calc-error]');
  var sheet = $('[data-calc-sheet]'), sheetEmpty = $('[data-calc-sheet-empty]');
  var widthIn = $('[data-calc-width]'), heightIn = $('[data-calc-height]'), qtyOut = $('[data-calc-qty]');
  var output = document.querySelector('[data-calc-output]'), kindSelect = document.querySelector('[data-calc-kind]');
  var templates = config.templates || [];
  var cur, base, kind, templateId = null, selected = null, undoStack = [], typing = null, timer = null, ctrl = null;
  var scale = 1, drag = null;

  rootEl.calcNow = function () {
    return {c: cur, name: (templates.filter(function (t) { return t.id === templateId; })[0] || {}).name || ''};
  };

  function defaultFor(k) {
    var door = k !== 'window';
    return {v: 1, kind: k, width: door ? 900 : 1000, height: door ? 2000 : 1400, qty: 1,
      root: {t: 'leaf', open: door ? 'door_left' : 'tilt_turn_right', fill: 'glass'}};
  }
  function copy(c) { return JSON.parse(JSON.stringify(c)); }

  function start() {
    var restored = null;
    if (mode !== 'editor') {
      var m = new URLSearchParams(location.search).get('m');
      var decoded = m ? M.decode(m) : null;
      if (decoded && !M.validate(decoded, limits)) restored = decoded;
    } else if (output && output.value) {
      try { restored = JSON.parse(output.value); } catch (e) { restored = null; }
      if (!restored || typeof restored !== 'object' || !restored.root) restored = null;
    }
    if (restored) {
      cur = restored;
      kind = cur.kind;
    } else {
      kind = kindSelect && kindSelect.value ? kindSelect.value : 'window';
      var first = templates.filter(function (t) { return t.kind === kind; })[0];
      if (mode !== 'editor' && first) { cur = copy(first.structure); templateId = first.id; } else cur = defaultFor(kind);
    }
    base = copy(cur);
    rootEl.hidden = false;
    renderAll();
    changed();
  }

  /* ---------- state changes ---------- */

  function commit(next, keepSelection) {
    if (JSON.stringify(next) === JSON.stringify(cur)) return;
    undoStack.push(cur);
    if (undoStack.length > 30) undoStack.shift();
    cur = next;
    if (!keepSelection && selected && !M.find(cur, selected)) selected = null;
    renderAll();
    changed();
  }

  function changed() {
    if (mode === 'editor') {
      if (output) output.value = JSON.stringify(cur);
      showError(M.validate(cur, limits));
      return;
    }
    rootEl.dispatchEvent(new Event('calc:change'));
    clearTimeout(timer);
    var error = M.validate(cur, limits);
    showError(error);
    if (error) {
      if (ctrl) ctrl.abort();
      setPrice('error', '—', "O'lchamni to'g'rilang: " + error.message);
      return;
    }
    setPrice('wait', null, 'Hisoblanmoqda…');
    var changedAt = performance.now();
    timer = setTimeout(function () { request(changedAt); }, 400);
  }

  function showError(error) {
    if (!errorBox) return;
    errorBox.textContent = error ? error.message : '';
    errorBox.hidden = !error;
  }

  /* ---------- rendering ---------- */

  function renderAll() {
    renderStrip();
    renderSizes();
    renderDrawing();
    renderSheet();
    var undo = $('[data-calc-undo]');
    if (undo) undo.disabled = !undoStack.length;
  }

  function renderStrip() {
    rootEl.querySelectorAll('[data-calc-tabs] [data-kind]').forEach(function (tab) {
      tab.setAttribute('aria-pressed', String(tab.getAttribute('data-kind') === kind));
    });
    var cards = $('[data-calc-cards]');
    if (!cards) return;
    var list = templates.filter(function (t) { return t.kind === kind; });
    if (cards.getAttribute('data-kind') !== kind) {
      cards.setAttribute('data-kind', kind);
      cards.innerHTML = list.map(function (t) {
        return '<button type="button" class="cz-card" data-template="' + t.id + '"><svg class="cz-svg" aria-hidden="true" focusable="false"></svg><span>' +
          esc(t.name) + '</span></button>';
      }).join('') || '<p class="cz-hint">Bu tur uchun tayyor model yo\'q.</p>';
      cards.querySelectorAll('[data-template]').forEach(function (btn, i) { thumb(btn.querySelector('svg'), list[i].structure); });
    }
    cards.querySelectorAll('[data-template]').forEach(function (btn) {
      btn.setAttribute('aria-pressed', String(btn.getAttribute('data-template') === String(templateId)));
    });
  }

  function renderSizes() {
    if (widthIn && document.activeElement !== widthIn) widthIn.value = M.cm(cur.width);
    if (heightIn && document.activeElement !== heightIn) heightIn.value = M.cm(cur.height);
    if (qtyOut) qtyOut.textContent = cur.qty;
    var dec = $('[data-calc-qty-dec]'), inc = $('[data-calc-qty-inc]');
    if (dec) dec.disabled = cur.qty <= M.MIN_QTY;
    if (inc) inc.disabled = cur.qty >= M.MAX_QTY;
  }

  function measure() {
    var cw = Math.max(stage.clientWidth, 200) - 70, ch = Math.max(window.innerHeight * 0.55, 220) - 62;
    scale = Math.max(cur.width / cw, cur.height / ch, 0.5);
  }

  function renderDrawing() {
    var focused = document.activeElement && svg.contains(document.activeElement) ?
      document.activeElement.getAttribute('data-path') : null;
    measure();
    var d = draw(cur, scale, {interactive: true, selected: selected});
    svg.setAttribute('viewBox', d.viewBox);
    svg.setAttribute('width', Math.round(d.width));
    svg.setAttribute('height', Math.round(d.height));
    svg.setAttribute('aria-label', 'Chizma: ' + M.KINDS[cur.kind] + ', ' + M.cm(cur.width) + ' × ' + M.cm(cur.height) + ' sm');
    svg.innerHTML = d.markup;
    if (focused) {
      var again = svg.querySelector('[data-path="' + focused + '"]');
      if (again) again.focus();
    }
  }

  function button(cls, attrs, inner) { return '<button type="button" class="cz-btn ' + cls + '" ' + attrs + '>' + inner + '</button>'; }

  function renderSheet() {
    if (!sheet) return;
    var info = selected ? M.find(cur, selected) : null;
    if (!info || info.node.t !== 'leaf') {
      sheet.hidden = true;
      if (sheetEmpty) sheetEmpty.hidden = false;
      return;
    }
    if (sheetEmpty) sheetEmpty.hidden = true;
    sheet.hidden = false;
    var leaf = info.node, index = M.measureLeaves(cur).map(function (l) { return l.path; }).indexOf(selected);
    $('[data-calc-sheet-title]').textContent = (index + 1) + "-bo'lak · " + M.cm(info.w) + ' × ' + M.cm(info.h) + ' sm';
    var door = info.h > info.w * 1.4;
    $('[data-calc-opens]').innerHTML = M.allowedOpens(cur, selected).map(function (open) {
      return button('cz-opt', 'data-open="' + open + '" aria-pressed="' + (leaf.open === open) + '" title="' + esc(M.OPENS[open]) + '"',
        pictogram(open, door) + '<span>' + LABELS[open][0] + '</span>');
    }).join('');
    $('[data-calc-fills]').innerHTML = M.allowedFills(cur, selected).map(function (fill) {
      return button('', 'data-fill="' + fill + '" aria-pressed="' + (leaf.fill === fill) + '"', M.FILLS[fill]);
    }).join('');
    var reasons = [];
    ['v', 'h'].forEach(function (dir) {
      var why = M.splitBlock(cur, selected, dir, limits), btn = $('[data-calc-split="' + dir + '"]');
      btn.disabled = !!why;
      if (why) reasons.push((dir === 'v' ? "Tik bo'lish" : "Yotiq bo'lish") + ': ' + why);
    });
    $('[data-calc-split-msg]').textContent = reasons.join(' ');
    var parentPath = M.parentOf(selected), mergeBtn = $('[data-calc-merge]'), sizes = $('[data-calc-sizes]');
    mergeBtn.hidden = !parentPath;
    if (!parentPath) { sizes.innerHTML = ''; return; }
    var parent = M.find(cur, parentPath), axis = parent.node.dir === 'v' ? 'eni' : "bo'yi";
    sizes.innerHTML = '<p class="cz-label">Qismlar o\'lchami</p><div class="cz-row">' + parent.node.sizes.map(function (size, i) {
      var min = M.minAlong(parent.node.items[i], parent.node.dir, limits.min_leaf);
      return '<label class="cz-field"><span>' + (i + 1) + '-qism ' + axis + ' (sm)</span><input class="cz-input" type="number" inputmode="numeric" min="' +
        M.cm(min) + '" step="1" value="' + M.cm(size) + '" data-part-size="' + i + '"></label>';
    }).join('') + '</div><p class="cz-hint" data-calc-sizes-msg></p>';
  }

  /* ---------- price ---------- */

  function csrf() {
    var match = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/), input = document.querySelector('[name=csrfmiddlewaretoken]');
    return match ? decodeURIComponent(match[1]) : input ? input.value : '';
  }

  function setPrice(state, price, status) {
    rootEl.setAttribute('data-calc-state', state);
    var priceEl = $('[data-calc-price]'), statusEl = $('[data-calc-status]');
    if (priceEl && price !== null) priceEl.textContent = price;
    if (priceEl) priceEl.classList.toggle('is-stale', state === 'wait');
    if (statusEl) statusEl.textContent = status || '';
  }

  function request(changedAt) {
    if (ctrl) ctrl.abort();
    var mine = ctrl = new AbortController();
    fetch(config.endpoint, {
      method: 'POST', credentials: 'same-origin', signal: mine.signal,
      headers: {'Content-Type': 'application/json', 'X-CSRFToken': csrf()}, body: JSON.stringify(cur)
    }).then(function (response) {
      return response.json().then(function (data) { return {status: response.status, data: data}; });
    }).then(function (result) {
      if (mine !== ctrl) return;
      rootEl.setAttribute('data-calc-ms', Math.round(performance.now() - changedAt));
      var data = result.data || {};
      if (data.ok) setPrice('ok', data.price_text, '');
      else if (data.reason === 'not_configured') setPrice('not_configured', '—', "Narxni aniqlash uchun qo'ng'iroq qiling");
      else setPrice('error', '—', data.error || "Narxni hisoblab bo'lmadi.");
      rootEl.dispatchEvent(new CustomEvent('calc:price', {detail: data}));
    }).catch(function (error) {
      if (error.name === 'AbortError' || mine !== ctrl) return;
      setPrice('offline', '—', "Internet yo'q — narxni keyinroq ko'ring");
    });
  }

  /* ---------- events ---------- */

  function select(path, focusSheet) {
    selected = path;
    renderDrawing();
    renderSheet();
    // phones: the sheet covers the lower half, so the drawing moves up under the header
    if (sheet && !sheet.hidden && getComputedStyle(sheet).position === 'fixed') stage.scrollIntoView({block: 'start'});
    if (focusSheet && sheet && !sheet.hidden) {
      var first = sheet.querySelector('[aria-pressed="true"]') || sheet.querySelector('button:not([disabled])');
      if (first) first.focus();
    }
  }

  function closeSheet() {
    var path = selected;
    selected = null;
    renderDrawing();
    renderSheet();
    var part = path && svg.querySelector('[data-path="' + path + '"]');
    if (part) part.focus();
  }

  svg.addEventListener('click', function (e) {
    if (drag && drag.moved) return;
    var part = e.target.closest('.cz-part');
    if (part) select(part.getAttribute('data-path'), false);
  });
  svg.addEventListener('keydown', function (e) {
    var part = e.target.closest('.cz-part');
    if (part && (e.key === 'Enter' || e.key === ' ')) {
      e.preventDefault();
      select(part.getAttribute('data-path'), true);
    }
  });

  /* Dragging an impost: the pointer is captured by the <svg> (it survives the redraws), the boundary moves on the
     1 cm grid between the minimum sizes of its two neighbours, and pointerup commits one undo step. */
  svg.addEventListener('pointerdown', function (e) {
    var bar = e.target.closest('.cz-mullion');
    if (!bar) return;
    e.preventDefault();
    var path = bar.getAttribute('data-split'), i = Number(bar.getAttribute('data-i')), info = M.find(cur, path);
    drag = {path: path, i: i, from: cur, sizes: info.node.sizes.slice(), dir: info.node.dir, x: e.clientX, y: e.clientY,
      lo: M.minAlong(info.node.items[i], info.node.dir, limits.min_leaf),
      hi: info.node.sizes[i] + info.node.sizes[i + 1] - M.minAlong(info.node.items[i + 1], info.node.dir, limits.min_leaf),
      moved: false, id: e.pointerId};
    svg.setPointerCapture(e.pointerId);
  });
  svg.addEventListener('pointermove', function (e) {
    if (!drag || e.pointerId !== drag.id) return;
    var delta = ((drag.dir === 'v' ? e.clientX - drag.x : e.clientY - drag.y) * scale);
    var size = Math.round((drag.sizes[drag.i] + delta) / 10) * 10;
    size = Math.min(drag.hi, Math.max(drag.lo, size));
    var sizes = drag.sizes.slice();
    sizes[drag.i + 1] += sizes[drag.i] - size;
    sizes[drag.i] = size;
    if (size !== drag.sizes[drag.i] || drag.moved) {
      drag.moved = true;
      cur = M.setSizes(drag.from, drag.path, sizes, limits);
      renderDrawing();
    }
  });
  function endDrag(e) {
    if (!drag || e.pointerId !== drag.id) return;
    var done = drag;
    if (svg.hasPointerCapture(e.pointerId)) svg.releasePointerCapture(e.pointerId);
    setTimeout(function () { drag = null; }, 0);
    if (done.moved) {
      var next = cur;
      cur = done.from;
      commit(next, true);
    }
  }
  svg.addEventListener('pointerup', endDrag);
  svg.addEventListener('pointercancel', endDrag);

  rootEl.addEventListener('click', function (e) {
    var t = e.target.closest('button');
    if (!t || !rootEl.contains(t)) return;
    if (t.hasAttribute('data-kind') && t.closest('[data-calc-tabs]')) {
      kind = t.getAttribute('data-kind');
      var first = templates.filter(function (x) { return x.kind === kind; })[0];
      if (first) pick(first);
      else renderStrip();
    } else if (t.hasAttribute('data-template')) {
      pick(templates.filter(function (x) { return String(x.id) === t.getAttribute('data-template'); })[0]);
    } else if (t.hasAttribute('data-open')) {
      commit(M.setOpen(cur, selected, t.getAttribute('data-open')), true);
    } else if (t.hasAttribute('data-fill')) {
      commit(M.setFill(cur, selected, t.getAttribute('data-fill')), true);
    } else if (t.hasAttribute('data-calc-split')) {
      var dir = t.getAttribute('data-calc-split'), parent = M.parentOf(selected);
      var joins = parent && M.get(cur, parent).dir === dir && M.get(cur, parent).items.length < M.MAX_ITEMS;
      var next = M.split(cur, selected, dir, limits);
      selected = joins ? selected : selected + '.items[0]';
      commit(next, true);
    } else if (t.hasAttribute('data-calc-merge')) {
      var up = M.parentOf(selected);
      var merged = M.merge(cur, selected);
      selected = up;
      commit(merged, true);
    } else if (t.hasAttribute('data-calc-sheet-close')) {
      closeSheet();
    } else if (t.hasAttribute('data-calc-undo')) {
      if (!undoStack.length) return;
      cur = undoStack.pop();
      if (selected && !M.find(cur, selected)) selected = null;
      kind = cur.kind;
      renderAll();
      changed();
    } else if (t.hasAttribute('data-calc-reset')) {
      selected = null;
      commit(copy(base));
    } else if (t.hasAttribute('data-calc-qty-dec') || t.hasAttribute('data-calc-qty-inc')) {
      var qty = cur.qty + (t.hasAttribute('data-calc-qty-inc') ? 1 : -1);
      if (qty >= M.MIN_QTY && qty <= M.MAX_QTY) commit(M.setQty(cur, qty), true);
    } else if (t.hasAttribute('data-calc-copy')) {
      share();
    }
  });

  function pick(template) {
    if (!template) return;
    templateId = template.id;
    kind = template.kind;
    selected = null;
    var next = copy(template.structure);
    next.qty = cur.qty;
    base = copy(next);
    commit(next);
    renderStrip();
  }

  function share() {
    var url = location.origin + location.pathname + '?m=' + M.encode(cur), status = $('[data-calc-copied]');
    window.history.replaceState(null, '', url);
    var done = function (text) {
      if (!status) return;
      status.textContent = text;
      clearTimeout(share.timer);
      share.timer = setTimeout(function () { status.textContent = ''; }, 4000);
    };
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(url).then(function () { done('Havola nusxalandi'); },
        function () { done("Havola manzil satrida — nusxalab oling"); });
    } else done("Havola manzil satrida — nusxalab oling");
  }

  /* The outer size: every keystroke redraws from the size before the typing started (the parts keep their
     proportions), the undo step is taken once when the typing ends. */
  function sizeInput(e) {
    var value = parseInt(e.target.value, 10);
    if (!typing) typing = cur;
    if (!(value > 0) || value > 10000) return;
    var w = e.target === widthIn ? value * 10 : typing.width, h = e.target === heightIn ? value * 10 : typing.height;
    cur = M.resize(typing, w, h, limits);
    if (selected && !M.find(cur, selected)) selected = null;
    renderDrawing();
    renderSheet();
    changed();
  }
  function sizeDone() {
    if (!typing) return;
    var next = cur;
    cur = typing;
    typing = null;
    commit(next, true);
  }
  [widthIn, heightIn].forEach(function (input) {
    if (!input) return;
    input.addEventListener('input', sizeInput);
    input.addEventListener('change', sizeDone);
    input.addEventListener('blur', sizeDone);
  });

  rootEl.addEventListener('change', function (e) {
    var input = e.target.closest('[data-part-size]');
    if (!input || !selected) return;
    var parentPath = M.parentOf(selected), parent = M.get(cur, parentPath), i = Number(input.getAttribute('data-part-size'));
    var value = parseInt(input.value, 10) * 10, sizes = parent.sizes.slice(), other = i < sizes.length - 1 ? i + 1 : i - 1;
    if (!(value > 0)) { renderSheet(); return; }
    sizes[other] += sizes[i] - value;
    sizes[i] = value;
    commit(M.setSizes(cur, parentPath, sizes, limits), true);
  });
  rootEl.addEventListener('input', function (e) {
    var input = e.target.closest('[data-part-size]'), msg = $('[data-calc-sizes-msg]');
    if (!input || !msg) return;
    var value = parseInt(input.value, 10);
    msg.textContent = !(value * 10 >= Number(input.min) * 10) ? 'Kamida ' + input.min + ' sm bo\'lsin.' : '';
  });

  if (sheet) {
    sheet.addEventListener('keydown', function (e) {
      if (e.key === 'Escape') { e.preventDefault(); closeSheet(); }
    });
  }
  if (kindSelect) {
    kindSelect.addEventListener('change', function () {
      kind = kindSelect.value;
      var untouched = JSON.stringify(cur) === JSON.stringify(base);
      selected = null;
      var next = untouched ? defaultFor(kind) : M.setKind(cur, kind);
      if (untouched) base = copy(next);
      commit(next);
    });
  }
  var resizeTimer = null;
  window.addEventListener('resize', function () {
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(renderDrawing, 120);
  });

  start();
}());
