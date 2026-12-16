/* Door and window calculator: the construction model as pure functions (no DOM). Mirrors
 * src/services/calculator/schema.py rule for rule and message for message; the shared cases in
 * src/services/calculator/fixtures/*.json are run through both (tools/test_calc_model.mjs).
 *
 * A construction: {v: 1, kind, width, height, qty, root}, sizes in integer millimetres. A node is a leaf
 * {t: "leaf", open, fill} or a split {t: "split", dir: "v"|"h", sizes, items} (2-4 items, sizes add up exactly).
 * A part is addressed by its path: "root", "root.items[1]", "root.items[1].items[0]".
 * Every function returns a new object and never changes its arguments (undo keeps the old ones).
 * Browser: window.CalcModel; Node: module.exports. */
(function (root, factory) {
  var api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  else root.CalcModel = api;
}(this, function () {
  'use strict';

  var KINDS = {window: 'Deraza', door: 'Eshik', balcony: 'Balkon bloki'};
  var OPENS = {
    fixed: 'Ochilmaydi',
    turn_left: "Oshiq-moshig'i chapda, o'ngdan ochiladi",
    turn_right: "Oshiq-moshig'i o'ngda, chapdan ochiladi",
    tilt_turn_left: "Ochiladi va qiyalaydi (oshiq-moshig'i chapda)",
    tilt_turn_right: "Ochiladi va qiyalaydi (oshiq-moshig'i o'ngda)",
    tilt: 'Fortochka (tepadan qiyalaydi)',
    door_left: "Eshik, oshiq-moshig'i chapda",
    door_right: "Eshik, oshiq-moshig'i o'ngda"
  };
  var FILLS = {glass: 'Oyna', panel: 'Panel', half_panel: 'Pasti panel'};
  var DOOR_OPENS = ['door_left', 'door_right'];
  var DOOR_KINDS = ['door', 'balcony'];
  var MAX_DEPTH = 3, MAX_LEAVES = 8, MIN_ITEMS = 2, MAX_ITEMS = 4, MIN_QTY = 1, MAX_QTY = 20;
  var HALF_PANEL_MAX = 700;
  var DEFAULT_LIMITS = {min_side: 300, max_width: 3500, max_height: 2800, min_leaf: 300};
  var TOP_KEYS = ['v', 'kind', 'width', 'height', 'qty', 'root'];
  var SPLIT_KEYS = ['t', 'dir', 'sizes', 'items'];
  var LEAF_KEYS = ['t', 'open', 'fill'];

  var E = {
    object: "Ma'lumot noto'g'ri: obyekt kutilgan.",
    unknown: "Noma'lum maydon: {key}.",
    missing: '"{key}" maydoni yo\'q.',
    version: "Format versiyasi noto'g'ri (v = 1 bo'lishi kerak).",
    kind: "Turi noto'g'ri: deraza, eshik yoki balkon bloki bo'lsin.",
    integer: "O'lcham butun son (mm) bo'lsin.",
    width: "Eni {low}–{high} sm oralig'ida bo'lsin.",
    height: "Bo'yi {low}–{high} sm oralig'ida bo'lsin.",
    qty: "Soni 1 dan 20 gacha bo'lsin.",
    node: "Bo'lak turi noto'g'ri.",
    dir: "Bo'linish yo'nalishi noto'g'ri (v yoki h).",
    items: "Bo'lak 2–4 qismga bo'linadi.",
    sizesCount: "Qismlar o'lchami soni qismlar soniga teng bo'lsin.",
    sumV: "Qismlar eni yig'indisi {total} sm bo'lishi kerak (hozir {actual} sm).",
    sumH: "Qismlar bo'yi yig'indisi {total} sm bo'lishi kerak (hozir {actual} sm).",
    depth: "Bo'lish chuqurligi 3 darajadan oshmasin.",
    leaves: "Bo'laklar soni 8 tadan oshmasin.",
    leafSmall: "Har bir bo'lakning eni va bo'yi kamida {low} sm bo'lsin.",
    open: "Ochilish turi noto'g'ri.",
    fill: "To'ldirish turi noto'g'ri.",
    doorKind: "Eshik tabaqasi faqat eshik yoki balkon blokida bo'ladi.",
    doorBottom: "Eshik tabaqasi pastgacha tushishi kerak (pastki qismda bo'lsin).",
    panelKind: "Panel faqat eshik yoki balkon blokida bo'ladi.",
    halfPanel: '"Pasti panel" faqat eshik tabaqasida bo\'ladi.'
  };

  function fmt(text, values) {
    return text.replace(/\{(\w+)\}/g, function (m, name) { return values[name]; });
  }
  function cm(mm) { return String(mm / 10); }
  function isInt(v) { return typeof v === 'number' && Number.isInteger(v); }
  function isChoice(v, options) {
    return typeof v === 'string' && Object.prototype.hasOwnProperty.call(options, v);
  }
  function isObject(v) { return v !== null && typeof v === 'object' && !Array.isArray(v); }
  function fail(message, path) { var e = new Error(message); e.path = path; e.calc = true; throw e; }
  function sum(list) { return list.reduce(function (a, b) { return a + b; }, 0); }

  function checkKeys(data, path, keys) {
    if (!isObject(data)) fail(E.object, path);
    Object.keys(data).forEach(function (key) {
      if (keys.indexOf(key) < 0) fail(fmt(E.unknown, {key: key}), path ? path + '.' + key : key);
    });
    keys.forEach(function (key) {
      if (!(key in data)) fail(fmt(E.missing, {key: key}), path ? path + '.' + key : key);
    });
  }

  /* The same pre-order walk as schema._Validator: the first error and its path match the backend. */
  function checkNode(state, data, path, x, y, w, h, depth) {
    if (!isObject(data)) fail(E.object, path);
    if (data.t === 'split') return checkSplit(state, data, path, x, y, w, h, depth + 1);
    if (data.t === 'leaf') return checkLeaf(state, data, path, y, w, h);
    fail(E.node, path);
  }

  function checkSplit(state, data, path, x, y, w, h, depth) {
    checkKeys(data, path, SPLIT_KEYS);
    if (depth > MAX_DEPTH) fail(E.depth, path);
    if (!isChoice(data.dir, {v: 1, h: 1})) fail(E.dir, path + '.dir');
    var items = data.items, sizes = data.sizes;
    if (!Array.isArray(items) || items.length < MIN_ITEMS || items.length > MAX_ITEMS) fail(E.items, path + '.items');
    if (!Array.isArray(sizes) || sizes.length !== items.length) fail(E.sizesCount, path + '.sizes');
    sizes.forEach(function (size, i) { if (!isInt(size)) fail(E.integer, path + '.sizes[' + i + ']'); });
    var total = data.dir === 'v' ? w : h;
    if (sum(sizes) !== total) {
      fail(fmt(data.dir === 'v' ? E.sumV : E.sumH, {total: cm(total), actual: cm(sum(sizes))}), path + '.sizes');
    }
    var offset = 0;
    items.forEach(function (item, i) {
      var p = path + '.items[' + i + ']';
      if (data.dir === 'v') checkNode(state, item, p, x + offset, y, sizes[i], h, depth);
      else checkNode(state, item, p, x, y + offset, w, sizes[i], depth);
      offset += sizes[i];
    });
  }

  function checkLeaf(state, data, path, y, w, h) {
    checkKeys(data, path, LEAF_KEYS);
    state.leaves += 1;
    if (state.leaves > MAX_LEAVES) fail(E.leaves, path);
    if (Math.min(w, h) < state.limits.min_leaf) fail(fmt(E.leafSmall, {low: cm(state.limits.min_leaf)}), path);
    if (!isChoice(data.open, OPENS)) fail(E.open, path + '.open');
    if (!isChoice(data.fill, FILLS)) fail(E.fill, path + '.fill');
    var door = DOOR_OPENS.indexOf(data.open) >= 0, doorKind = DOOR_KINDS.indexOf(state.kind) >= 0;
    if (door && !doorKind) fail(E.doorKind, path + '.open');
    if (door && y + h !== state.height) fail(E.doorBottom, path + '.open');
    if (data.fill === 'panel' && !doorKind) fail(E.panelKind, path + '.fill');
    if (data.fill === 'half_panel' && !door) fail(E.halfPanel, path + '.fill');
  }

  /* null when valid, else {message, path} (the Uzbek text of schema.py). */
  function validate(c, limits) {
    limits = Object.assign({}, DEFAULT_LIMITS, limits || {});
    try {
      checkKeys(c, '', TOP_KEYS);
      if (c.v !== 1) fail(E.version, 'v');
      if (!isChoice(c.kind, KINDS)) fail(E.kind, 'kind');
      if (!isInt(c.width)) fail(E.integer, 'width');
      if (c.width < limits.min_side || c.width > limits.max_width) {
        fail(fmt(E.width, {low: cm(limits.min_side), high: cm(limits.max_width)}), 'width');
      }
      if (!isInt(c.height)) fail(E.integer, 'height');
      if (c.height < limits.min_side || c.height > limits.max_height) {
        fail(fmt(E.height, {low: cm(limits.min_side), high: cm(limits.max_height)}), 'height');
      }
      if (!isInt(c.qty) || c.qty < MIN_QTY || c.qty > MAX_QTY) fail(E.qty, 'qty');
      checkNode({kind: c.kind, height: c.height, limits: limits, leaves: 0}, c.root, 'root', 0, 0, c.width, c.height, 0);
      return null;
    } catch (e) {
      if (!e.calc) throw e;
      return {message: e.message, path: e.path};
    }
  }

  /* ---------- reading ---------- */

  function steps(path) {
    return (path.match(/\[(\d+)\]/g) || []).map(function (s) { return Number(s.slice(1, -1)); });
  }
  function parentOf(path) {
    var i = path.lastIndexOf('.items[');
    return i < 0 ? null : path.slice(0, i);
  }
  function indexOf(path) { var s = steps(path); return s.length ? s[s.length - 1] : -1; }

  function walk(node, x, y, w, h, path, depth, out) {
    out.push({path: path, x: x, y: y, w: w, h: h, node: node, depth: depth});
    if (node.t === 'split') {
      var offset = 0;
      node.items.forEach(function (item, i) {
        var p = path + '.items[' + i + ']';
        if (node.dir === 'v') walk(item, x + offset, y, node.sizes[i], h, p, depth + 1, out);
        else walk(item, x, y + offset, w, node.sizes[i], p, depth + 1, out);
        offset += node.sizes[i];
      });
    }
    return out;
  }
  function nodes(c) { return walk(c.root, 0, 0, c.width, c.height, 'root', 0, []); }
  function find(c, path) {
    return nodes(c).filter(function (n) { return n.path === path; })[0] || null;
  }
  function get(c, path) { var n = find(c, path); return n ? n.node : null; }

  /* [{path, x, y, w, h, open, fill}] in mm, left to right and top to bottom. */
  function measureLeaves(c) {
    return nodes(c).filter(function (n) { return n.node.t === 'leaf'; }).map(function (n) {
      return {path: n.path, x: n.x, y: n.y, w: n.w, h: n.h, open: n.node.open, fill: n.node.fill};
    });
  }
  /* [{path, x, y, w, h, dir, sizes, depth}]: every split, outermost first (depth 1 = the root split). */
  function measureSplits(c) {
    return nodes(c).filter(function (n) { return n.node.t === 'split'; }).map(function (n) {
      return {path: n.path, x: n.x, y: n.y, w: n.w, h: n.h, dir: n.node.dir, sizes: n.node.sizes.slice(),
        depth: n.depth + 1};
    });
  }
  function leafCount(c) { return measureLeaves(c).length; }
  function isDoor(open) { return DOOR_OPENS.indexOf(open) >= 0; }
  function panelHeight(h) { return Math.min(HALF_PANEL_MAX, Math.floor(h / 2)); }

  /* The smallest size a node can take along the "v" (width) or "h" (height) axis. */
  function minAlong(node, axis, minLeaf) {
    if (node.t === 'leaf') return minLeaf;
    var mins = node.items.map(function (item) { return minAlong(item, axis, minLeaf); });
    return node.dir === axis ? sum(mins) : Math.max.apply(null, mins);
  }

  /* ---------- changing (each returns a new construction) ---------- */

  function clone(v) { return JSON.parse(JSON.stringify(v)); }

  function replace(c, path, fn) {
    var copy = clone(c), s = steps(path);
    if (!s.length) { copy.root = fn(copy.root); return copy; }
    var parent = copy.root;
    for (var i = 0; i < s.length - 1; i++) parent = parent.items[s[i]];
    parent.items[s[s.length - 1]] = fn(parent.items[s[s.length - 1]]);
    return copy;
  }

  /* Sizes to the 10 mm grid that add up to total: each at least its minimum where possible, the remainder on the
     last part (taken back from the parts before it, right to left, when the last one gets too small). */
  function fit(sizes, total, mins) {
    var out = sizes.map(function (s, i) { return Math.max(mins[i] || 0, Math.round(s / 10) * 10); });
    var last = out.length - 1;
    out[last] += total - sum(out);
    for (var i = last - 1; i >= 0 && out[last] < (mins[last] || 0); i--) {
      var spare = Math.max(0, out[i] - (mins[i] || 0)), take = Math.min(spare, (mins[last] || 0) - out[last]);
      out[i] -= take;
      out[last] += take;
    }
    return out;
  }

  function resizeNode(node, w, h, minLeaf) {
    if (node.t === 'leaf') return node;
    var total = node.dir === 'v' ? w : h, old = sum(node.sizes) || 1;
    var mins = node.items.map(function (item) { return minAlong(item, node.dir, minLeaf || 0); });
    var sizes = fit(node.sizes.map(function (s) { return s * total / old; }), total, mins);
    return {t: 'split', dir: node.dir, sizes: sizes, items: node.items.map(function (item, i) {
      return node.dir === 'v' ? resizeNode(item, sizes[i], h, minLeaf) : resizeNode(item, w, sizes[i], minLeaf);
    })};
  }

  /* New outer size: the parts keep their proportions (10 mm grid, the remainder on the last part). */
  function resize(c, width, height, limits) {
    var minLeaf = (limits || DEFAULT_LIMITS).min_leaf;
    var copy = clone(c);
    copy.width = width;
    copy.height = height;
    copy.root = resizeNode(copy.root, width, height, minLeaf);
    return copy;
  }

  /* New part sizes of the split at splitPath, kept to the split's total and to each part's minimum. */
  function setSizes(c, splitPath, sizes, limits) {
    var minLeaf = (limits || DEFAULT_LIMITS).min_leaf, info = find(c, splitPath);
    if (!info || info.node.t !== 'split') return c;
    var node = info.node, total = node.dir === 'v' ? info.w : info.h;
    var mins = node.items.map(function (item) { return minAlong(item, node.dir, minLeaf); });
    var fitted = fit(sizes, total, mins);
    return replace(c, splitPath, function (n) {
      return {t: 'split', dir: n.dir, sizes: fitted, items: n.items.map(function (item, i) {
        return n.dir === 'v' ? resizeNode(item, fitted[i], info.h, minLeaf) : resizeNode(item, info.w, fitted[i], minLeaf);
      })};
    });
  }

  function freshLeaf() { return {t: 'leaf', open: 'fixed', fill: 'glass'}; }

  /* Why the leaf at path cannot be split in direction dir ("" when it can). */
  function splitBlock(c, path, dir, limits) {
    limits = Object.assign({}, DEFAULT_LIMITS, limits || {});
    var info = find(c, path);
    if (!info || info.node.t !== 'leaf') return "Bo'lak topilmadi.";
    if (leafCount(c) >= MAX_LEAVES) return "Bo'laklar soni 8 tadan oshmaydi.";
    var size = dir === 'v' ? info.w : info.h;
    if (size < 2 * limits.min_leaf) {
      return (dir === 'v' ? 'Eni' : "Bo'yi") + ' kamida ' + cm(2 * limits.min_leaf) + " sm bo'lsa, ikkiga bo'linadi.";
    }
    var parent = parentOf(path) ? get(c, parentOf(path)) : null;
    var joins = parent && parent.dir === dir && parent.items.length < MAX_ITEMS;
    if (!joins && info.depth + 1 > MAX_DEPTH) return "Bo'lish chuqurligi 3 darajadan oshmaydi.";
    return '';
  }

  /* The leaf in two equal parts (10 mm grid), both "fixed" glass. A part of a split in the same direction
     becomes two parts of that split (no extra level) while it has fewer than 4 parts. */
  function split(c, path, dir, limits) {
    if (splitBlock(c, path, dir, limits)) return c;
    var info = find(c, path), size = dir === 'v' ? info.w : info.h;
    var a = Math.round(size / 20) * 10, b = size - a;
    var parentPath = parentOf(path), parent = parentPath ? get(c, parentPath) : null;
    if (parent && parent.dir === dir && parent.items.length < MAX_ITEMS) {
      var i = indexOf(path);
      return replace(c, parentPath, function (n) {
        var sizes = n.sizes.slice(), items = n.items.slice();
        sizes.splice(i, 1, a, b);
        items.splice(i, 1, freshLeaf(), freshLeaf());
        return {t: 'split', dir: n.dir, sizes: sizes, items: items};
      });
    }
    return replace(c, path, function () {
      return {t: 'split', dir: dir, sizes: [a, b], items: [freshLeaf(), freshLeaf()]};
    });
  }

  function firstLeaf(node) { return node.t === 'leaf' ? node : firstLeaf(node.items[0]); }

  /* The split that holds the part at path becomes one leaf with the first part's opening and fill. */
  function merge(c, path) {
    var parentPath = parentOf(path);
    if (!parentPath) return c;
    return replace(c, parentPath, function (n) {
      var first = firstLeaf(n);
      return {t: 'leaf', open: first.open, fill: first.fill};
    });
  }

  function setOpen(c, path, open) {
    return replace(c, path, function (n) {
      var fill = n.fill === 'half_panel' && !isDoor(open) ? 'glass' : n.fill;
      return {t: 'leaf', open: open, fill: fill};
    });
  }

  function setFill(c, path, fill) {
    return replace(c, path, function (n) { return {t: 'leaf', open: n.open, fill: fill}; });
  }

  function setKind(c, kind) { var copy = clone(c); copy.kind = kind; return copy; }
  function setQty(c, qty) { var copy = clone(c); copy.qty = qty; return copy; }

  /* The openings and fills the edit sheet offers for this part. */
  function allowedOpens(c, path) {
    var info = find(c, path), doors = DOOR_KINDS.indexOf(c.kind) >= 0 && info && info.y + info.h === c.height;
    return Object.keys(OPENS).filter(function (open) { return doors || !isDoor(open); });
  }
  function allowedFills(c, path) {
    var node = get(c, path);
    return Object.keys(FILLS).filter(function (fill) {
      if (fill === 'panel') return DOOR_KINDS.indexOf(c.kind) >= 0;
      if (fill === 'half_panel') return !!node && isDoor(node.open);
      return true;
    });
  }

  /* ?m= links: URL-safe base64 of the compact JSON; decode gives null for anything unreadable. */
  function encode(c) {
    return btoa(JSON.stringify(c)).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
  }
  function decode(text) {
    try {
      var b64 = String(text).replace(/-/g, '+').replace(/_/g, '/');
      while (b64.length % 4) b64 += '=';
      return JSON.parse(atob(b64));
    } catch (e) {
      return null;
    }
  }

  return {
    KINDS: KINDS, OPENS: OPENS, FILLS: FILLS, DOOR_OPENS: DOOR_OPENS, DOOR_KINDS: DOOR_KINDS,
    MAX_DEPTH: MAX_DEPTH, MAX_LEAVES: MAX_LEAVES, MAX_ITEMS: MAX_ITEMS, MIN_QTY: MIN_QTY, MAX_QTY: MAX_QTY,
    DEFAULT_LIMITS: DEFAULT_LIMITS,
    validate: validate, measureLeaves: measureLeaves, measureSplits: measureSplits, find: find, get: get,
    parentOf: parentOf, indexOf: indexOf, leafCount: leafCount, isDoor: isDoor, panelHeight: panelHeight,
    minAlong: minAlong, cm: cm,
    split: split, splitBlock: splitBlock, merge: merge, setOpen: setOpen, setFill: setFill, setSizes: setSizes,
    resize: resize, setKind: setKind, setQty: setQty, allowedOpens: allowedOpens, allowedFills: allowedFills,
    encode: encode, decode: decode
  };
}));
