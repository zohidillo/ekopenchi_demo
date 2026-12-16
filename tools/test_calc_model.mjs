// static/js/calc-model.js against the shared fixtures of src/services/calculator/fixtures/ (the same files
// test_calculator_estimator.py runs through schema.py), plus split / merge / setSizes / resize / encode-decode.
// Run: node tools/test_calc_model.mjs   (test_calculator_js.py runs it and skips when node is missing)
import assert from 'node:assert/strict';
import {readdirSync, readFileSync} from 'node:fs';
import {createRequire} from 'node:module';
import {dirname, join} from 'node:path';
import {fileURLToPath} from 'node:url';

const root = join(dirname(fileURLToPath(import.meta.url)), '..');
const M = createRequire(import.meta.url)(join(root, 'static/js/calc-model.js'));
const fixtures = join(root, 'src/services/calculator/fixtures');
let checks = 0;

function check(name, fn) {
  try {
    fn();
    checks += 1;
  } catch (error) {
    console.error(`FAIL ${name}`);
    throw error;
  }
}

// 1. every fixture: the same verdict, message and path as schema.py
const files = readdirSync(fixtures).filter(f => f.endsWith('.json')).sort();
assert.ok(files.length >= 20, 'fixtures missing');
for (const file of files) {
  const fixture = JSON.parse(readFileSync(join(fixtures, file), 'utf8'));
  check(file, () => assert.deepEqual(M.validate(fixture.construction), fixture.error));
}

const leaf = (open = 'fixed', fill = 'glass') => ({t: 'leaf', open, fill});
const door = {v: 1, kind: 'door', width: 900, height: 1900, qty: 1, root: leaf('door_left')};

// 2. split: two equal parts on the 10 mm grid, both fixed glass; the original is untouched
check('split', () => {
  const two = M.split(door, 'root', 'v');
  assert.deepEqual(two.root, {t: 'split', dir: 'v', sizes: [450, 450], items: [leaf(), leaf()]});
  assert.equal(door.root.t, 'leaf');
  const odd = M.split({...door, width: 910}, 'root', 'v');
  assert.deepEqual(odd.root.sizes, [460, 450]);
  // a part of a split in the same direction joins that split instead of nesting
  const three = M.split({...door, width: 1500, root: {t: 'split', dir: 'v', sizes: [900, 600], items: [leaf(), leaf()]}},
    'root.items[0]', 'v');
  assert.deepEqual(three.root.sizes, [450, 450, 600]);
  assert.equal(M.validate(three), null);
  // too narrow to split: unchanged, with the reason
  assert.equal(M.split({...door, width: 500}, 'root', 'v').root.t, 'leaf');
  assert.equal(M.splitBlock({...door, width: 500}, 'root', 'v'), "Eni kamida 60 sm bo'lsa, ikkiga bo'linadi.");
  // the both-handles double door of the owner: split, then door_left + door_right
  let both = M.setOpen(M.setOpen(two, 'root.items[0]', 'door_left'), 'root.items[1]', 'door_right');
  assert.equal(M.validate(both), null);
  assert.deepEqual(M.measureLeaves(both).map(l => [l.x, l.w, l.open]),
    [[0, 450, 'door_left'], [450, 450, 'door_right']]);
});

// 3. merge: the split becomes one leaf with the first part's opening
check('merge', () => {
  const two = M.setOpen(M.split(door, 'root', 'v'), 'root.items[0]', 'door_right');
  assert.deepEqual(M.merge(two, 'root.items[1]').root, leaf('door_right'));
  assert.equal(M.merge(door, 'root'), door);
});

// 4. setSizes: the total is kept, every part keeps the minimum leaf, nested splits follow
check('setSizes', () => {
  const two = M.split(door, 'root', 'v');
  assert.deepEqual(M.setSizes(two, 'root', [350, 550]).root.sizes, [350, 550]);
  assert.deepEqual(M.setSizes(two, 'root', [354, 550]).root.sizes, [350, 550]);
  assert.deepEqual(M.setSizes(two, 'root', [100, 800]).root.sizes, [300, 600]);
  assert.deepEqual(M.setSizes(two, 'root', [800, 100]).root.sizes, [600, 300]);
  const nested = {v: 1, kind: 'window', width: 1300, height: 1400, qty: 1, root: {t: 'split', dir: 'v',
    sizes: [650, 650], items: [leaf(), {t: 'split', dir: 'v', sizes: [300, 350], items: [leaf(), leaf()]}]}};
  const moved = M.setSizes(nested, 'root', [500, 800]);
  assert.deepEqual(moved.root.sizes, [500, 800]);
  assert.equal(M.validate(moved), null);
  assert.deepEqual(M.setSizes(nested, 'root', [800, 500]).root.sizes, [700, 600]);  // the right part needs 60 sm
});

// 5. resize: proportional, 10 mm grid, remainder on the last part
check('resize', () => {
  const three = {v: 1, kind: 'window', width: 2000, height: 1400, qty: 1, root: {t: 'split', dir: 'v',
    sizes: [650, 700, 650], items: [leaf('tilt_turn_left'), leaf(), leaf('tilt_turn_right')]}};
  const wider = M.resize(three, 2410, 1500);
  assert.deepEqual([wider.width, wider.height, wider.root.sizes], [2410, 1500, [780, 840, 790]]);
  assert.equal(M.validate(wider), null);
  assert.deepEqual(three.root.sizes, [650, 700, 650]);
  const small = M.resize(three, 500, 1400);  // too small for three 30 sm parts: validation says so
  assert.equal(M.validate(small).message, "Har bir bo'lakning eni va bo'yi kamida 30 sm bo'lsin.");
});

// 6. encode / decode: a round trip, garbage gives null
check('encode', () => {
  for (const file of files) {
    const {construction} = JSON.parse(readFileSync(join(fixtures, file), 'utf8'));
    const text = M.encode(construction);
    assert.match(text, /^[A-Za-z0-9_-]+$/);
    assert.deepEqual(M.decode(text), construction);
  }
  assert.equal(M.decode('%%%'), null);
  assert.equal(M.decode('bm90IGpzb24'), null);
});

// 7. what the edit sheet offers
check('allowed', () => {
  const balcony = JSON.parse(readFileSync(join(fixtures, 'template_8.json'), 'utf8')).construction;
  assert.ok(M.allowedOpens(balcony, 'root.items[0]').includes('door_left'));
  assert.ok(!M.allowedOpens(balcony, 'root.items[1].items[0]').includes('door_left'));  // the upper part
  assert.deepEqual(M.allowedFills(balcony, 'root.items[0]'), ['glass', 'panel', 'half_panel']);
  assert.deepEqual(M.allowedFills(balcony, 'root.items[1].items[0]'), ['glass', 'panel']);
  const window = {v: 1, kind: 'window', width: 700, height: 1200, qty: 1, root: leaf()};
  assert.deepEqual(M.allowedFills(window, 'root'), ['glass']);
  assert.ok(!M.allowedOpens(window, 'root').includes('door_right'));
  assert.equal(M.setOpen(M.setFill(door, 'root', 'half_panel'), 'root', 'fixed').root.fill, 'glass');
});

console.log(`calc-model.js: ${checks} checks passed (${files.length} fixtures)`);
