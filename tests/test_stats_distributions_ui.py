import shutil
import subprocess

import pytest
from fastapi.testclient import TestClient

import main


def test_binomial_calculator_modes_labels_and_boundary_cases():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js is required to execute stats_distributions.js")

    client = TestClient(main.app)
    stats_tool_html = client.get("/stats-tool").text
    assert f'/static/stats_distributions.js?v={main.STATIC_VERSION}' in stats_tool_html
    assert f'/static/style.css?v={main.STATIC_VERSION}' in stats_tool_html

    js_source = client.get("/static/stats_distributions.js").text
    script = r"""
const assert = require('assert');
const fs = require('fs');

class Element {
    constructor(tag) {
        this.tag = tag;
        this.id = '';
        this.className = '';
        this.type = '';
        this.inputMode = '';
        this.value = '';
        this.placeholder = '';
        this.title = '';
        this.hidden = false;
        this.selected = false;
        this.textContent = '';
        this.children = [];
        this.attributes = {};
        this.listeners = {};
    }
    setAttribute(name, value) { this.attributes[name] = String(value); }
    getAttribute(name) { return this.attributes[name] ?? null; }
    appendChild(child) { this.children.push(child); return child; }
    append(...children) { children.forEach(child => this.appendChild(child)); }
    replaceChildren(...children) { this.children = []; children.forEach(child => this.appendChild(child)); }
    addEventListener(name, fn) { (this.listeners[name] ||= []).push(fn); }
    dispatch(name) { (this.listeners[name] || []).forEach(fn => fn()); }
    find(predicate) {
        if (predicate(this)) return this;
        for (const child of this.children) {
            const match = child.find(predicate);
            if (match) return match;
        }
        return null;
    }
}

const root = new Element('div');
const byId = new Map();
function register(id, tag = 'div') {
    const el = new Element(tag);
    el.id = id;
    byId.set(id, el);
    root.appendChild(el);
    return el;
}

const kindSelect = register('dist-kind', 'select');
kindSelect.value = 'binomial';
const inputsContainer = register('dist-inputs', 'div');
register('dist-curve-wrap', 'div');
register('dist-curve', 'svg');
const errorEl = register('dist-error', 'div');
const resultsEl = register('dist-results', 'div');

const docListeners = {};
global.document = {
    getElementById(id) {
        return byId.get(id) || root.find(el => el.id === id);
    },
    createElement(tag) { return new Element(tag); },
    createElementNS(_, tag) { return new Element(tag); },
    addEventListener(name, fn) { (docListeners[name] ||= []).push(fn); },
};

const source = fs.readFileSync(0, 'utf8');
eval(source);
(docListeners.DOMContentLoaded || []).forEach(fn => fn());

const getCards = () => resultsEl.children.map(card => [card.children[0].textContent, card.children[1].textContent]);
const labelFor = id => inputsContainer.find(el => el.tag === 'label' && el.children.some(c => c.id === id));

// Default mode: Exact P(X = k) with concise labels and helper
const modeSelect = global.document.getElementById('dist-binom-mode');
assert(modeSelect, 'Expected binomial mode dropdown');
assert.deepEqual(
    modeSelect.children.map(opt => opt.value),
    ['exact', 'at_most', 'less', 'at_least', 'greater', 'between']
);
assert.equal(labelFor('dist-n').textContent, 'Trials (n)');
assert.equal(labelFor('dist-p').textContent, 'Success prob. (p)');
assert.equal(labelFor('dist-k').textContent, 'Successes (k)');
assert.equal(global.document.getElementById('dist-a'), null);
assert.equal(global.document.getElementById('dist-b'), null);

const kInput = global.document.getElementById('dist-k');
assert.equal(kInput.placeholder, '0 to n');
assert.equal(kInput.getAttribute('aria-describedby'), 'dist-binomial-help');
assert.equal(
    global.document.getElementById('dist-binomial-help').textContent,
    'X counts successes in n trials (whole number from 0 to n).'
);
assert.equal(errorEl.textContent, '');
// n=10, p=0.5, k=4: C(10,4)/1024 = 210/1024 = 0.205078125 -> 0.2051
assert.deepEqual(getCards(), [
    ['P(X = 4)  binompdf', '0.2051'],
    ['μ = np', '5.0000'],
    ['σ = √(np(1−p))', '1.5811'],
]);

// Update n and k and verify persistence across modes
global.document.getElementById('dist-n').value = '8';
global.document.getElementById('dist-k').value = '3';
global.document.getElementById('dist-k').dispatch('input');

// At most: P(X <= 3) for Binom(8, 0.5) = (1+8+28+56)/256 = 93/256 = 0.36328125 -> 0.3633
modeSelect.value = 'at_most';
modeSelect.dispatch('change');
assert.equal(global.document.getElementById('dist-n').value, '8');
assert.equal(global.document.getElementById('dist-k').value, '3');
assert.deepEqual(getCards()[0], ['P(X ≤ 3)  binomcdf', '0.3633']);

// Fewer than: P(X < 3) = P(X <= 2) = (1+8+28)/256 = 37/256 = 0.14453125 -> 0.1445
const mode2 = global.document.getElementById('dist-binom-mode');
mode2.value = 'less';
mode2.dispatch('change');
assert.deepEqual(getCards()[0], ['P(X < 3)', '0.1445']);

// Boundary: P(X < 0) = 0.0000
global.document.getElementById('dist-k').value = '0';
global.document.getElementById('dist-k').dispatch('input');
assert.deepEqual(getCards()[0], ['P(X < 0)', '0.0000']);

// At least: P(X >= 3) = 1 - P(X <= 2) = 219/256 = 0.85546875 -> 0.8555
global.document.getElementById('dist-k').value = '3';
const mode3 = global.document.getElementById('dist-binom-mode');
mode3.value = 'at_least';
mode3.dispatch('change');
assert.deepEqual(getCards()[0], ['P(X ≥ 3)', '0.8555']);

// More than: P(X > 3) = 1 - P(X <= 3) = 163/256 = 0.63671875 -> 0.6367
const mode4 = global.document.getElementById('dist-binom-mode');
mode4.value = 'greater';
mode4.dispatch('change');
assert.deepEqual(getCards()[0], ['P(X > 3)', '0.6367']);

// Boundary: P(X > n) = 0.0000
global.document.getElementById('dist-k').value = '8';
global.document.getElementById('dist-k').dispatch('input');
assert.deepEqual(getCards()[0], ['P(X > 8)', '0.0000']);

// Non-integer k validation
global.document.getElementById('dist-k').value = '2.5';
global.document.getElementById('dist-k').dispatch('input');
assert.equal(errorEl.textContent, 'Successes (k) must be a whole number.');
assert.equal(resultsEl.children.length, 0);

// Blank k shows mean and SD without error
global.document.getElementById('dist-k').value = '';
global.document.getElementById('dist-k').dispatch('input');
assert.equal(errorEl.textContent, '');
assert.deepEqual(getCards(), [
    ['μ = np', '4.0000'],
    ['σ = √(np(1−p))', '1.4142'],
]);

// Between mode: Min successes (a) and Max successes (b)
const mode5 = global.document.getElementById('dist-binom-mode');
mode5.value = 'between';
mode5.dispatch('change');
assert.equal(labelFor('dist-a').textContent, 'Min successes (a)');
assert.equal(labelFor('dist-b').textContent, 'Max successes (b)');
assert.equal(global.document.getElementById('dist-k'), null);
assert(global.document.getElementById('dist-binomial-help').textContent.includes('inclusive'));

// Binom(8, 0.5), P(3 <= X <= 6) = (56+70+56+28)/256 = 210/256 = 0.8203125 -> 0.8203
assert.deepEqual(getCards()[0], ['P(3 ≤ X ≤ 6)', '0.8203']);

// Validation when a > b
global.document.getElementById('dist-a').value = '7';
global.document.getElementById('dist-a').dispatch('input');
assert.equal(errorEl.textContent, 'Min successes (a) must not exceed Max successes (b).');

// Switching to geometric and verifying all probability modes & concise labels
global.document.getElementById('dist-a').value = '3';
kindSelect.value = 'geometric';
kindSelect.dispatch('change');
assert.equal(global.document.getElementById('dist-binomial-help'), null);
assert.equal(global.document.getElementById('dist-p').value, '0.25');
assert.equal(labelFor('dist-p').textContent, 'Success prob. (p)');
assert.equal(labelFor('dist-k').textContent, 'Trial (k)');
assert(global.document.getElementById('dist-geometric-help').textContent.includes('first success'));
// Geom(0.25), P(X = 4) = 0.75^3 * 0.25 = 0.10546875 -> 0.1055
assert.deepEqual(getCards()[0], ['P(X = 4)  geometpdf', '0.1055']);

const gMode1 = global.document.getElementById('dist-geom-mode');
gMode1.value = 'at_most';
gMode1.dispatch('change');
// P(X <= 4) = 1 - 0.75^4 = 0.68359375 -> 0.6836
assert.deepEqual(getCards()[0], ['P(X ≤ 4)  geometcdf', '0.6836']);

const gMode2 = global.document.getElementById('dist-geom-mode');
gMode2.value = 'less';
gMode2.dispatch('change');
// P(X < 4) = 1 - 0.75^3 = 0.578125 -> 0.5781
assert.deepEqual(getCards()[0], ['P(X < 4)', '0.5781']);

const gMode3 = global.document.getElementById('dist-geom-mode');
gMode3.value = 'at_least';
gMode3.dispatch('change');
// P(X >= 4) = 0.75^3 = 0.421875 -> 0.4219
assert.deepEqual(getCards()[0], ['P(X ≥ 4)', '0.4219']);

const gMode4 = global.document.getElementById('dist-geom-mode');
gMode4.value = 'greater';
gMode4.dispatch('change');
// P(X > 4) = 0.75^4 = 0.31640625 -> 0.3164
assert.deepEqual(getCards()[0], ['P(X > 4)', '0.3164']);

const gMode5 = global.document.getElementById('dist-geom-mode');
gMode5.value = 'between';
gMode5.dispatch('change');
assert.equal(labelFor('dist-a').textContent, 'Min trial (a)');
assert.equal(labelFor('dist-b').textContent, 'Max trial (b)');
// Geom(0.25), P(2 <= X <= 5) = (1 - 0.75^5) - (1 - 0.75^1) = 0.75 - 0.75^5 = 0.5126953125 -> 0.5127
assert.deepEqual(getCards()[0], ['P(2 ≤ X ≤ 5)', '0.5127']);

global.document.getElementById('dist-a').value = '0';
global.document.getElementById('dist-a').dispatch('input');
assert(errorEl.textContent.includes('at least 1'));

// Switching back to binomial preserves binomial values
kindSelect.value = 'binomial';
kindSelect.dispatch('change');
assert.equal(global.document.getElementById('dist-p').value, '0.5');
assert.equal(global.document.getElementById('dist-n').value, '8');
"""
    result = subprocess.run(
        [node, "-e", script],
        input=js_source,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def test_calculator_to_stats_clipboard_strips_math_delimiters():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js not available")

    script = r"""
const assert = require('assert');
const fs = require('fs');

const docListeners = {};
class FakeHTMLElement {
    constructor(tagName, type = '') {
        this.tagName = tagName;
        this.type = type;
        this.value = '';
        this.selectionStart = 0;
        this.selectionEnd = 0;
        this.dataset = {};
        this.listeners = {};
        this.events = [];
    }
    addEventListener(ev, fn) { (this.listeners[ev] ||= []).push(fn); }
    dispatchEvent(ev) { this.events.push(ev.type); }
    setRangeText(text, start, end) {
        this.value = this.value.slice(0, start) + text + this.value.slice(end);
        this.selectionStart = this.selectionEnd = start + text.length;
    }
}
class FakeHTMLInputElement extends FakeHTMLElement {
    constructor(type = 'text') { super('INPUT', type); }
}
class FakeHTMLTextAreaElement extends FakeHTMLElement {
    constructor() { super('TEXTAREA'); }
}

global.HTMLElement = FakeHTMLElement;
global.HTMLInputElement = FakeHTMLInputElement;
global.HTMLTextAreaElement = FakeHTMLTextAreaElement;
global.Event = function(type) { this.type = type; };
global.ResizeObserver = class { observe() {} };
global.window = {
    innerWidth: 1024,
    innerHeight: 768,
    addEventListener() {},
    dispatchEvent() {},
};
const mathFields = [];
const calcMf = new FakeHTMLElement('MATH-FIELD');
calcMf.selection = { ranges: [[0, 5]] };
calcMf.getValue = () => '$$ 47.25 $$';
mathFields.push(calcMf);

global.document = {
    body: { classList: { contains: () => false } },
    documentElement: { clientWidth: 1024, style: { setProperty() {} } },
    getElementById: () => null,
    querySelectorAll: sel => sel === 'math-field' ? mathFields : [],
    addEventListener: (ev, fn) => { (docListeners[ev] ||= []).push(fn); },
};

eval(fs.readFileSync('app/static/dock_manager.js', 'utf8'));

// 1. Delimiter stripping helper handles $$, \( \), \[ \] without harming prices or multi-block text
assert.strictEqual(window.stripMathClipboardDelimiters('$$ 47.25 $$'), '47.25');
assert.strictEqual(window.stripMathClipboardDelimiters('$$47.25$$'), '47.25');
assert.strictEqual(window.stripMathClipboardDelimiters('\\( 47.25 \\)'), '47.25');
assert.strictEqual(window.stripMathClipboardDelimiters('\\[ -1.96 \\]'), '-1.96');
assert.strictEqual(window.stripMathClipboardDelimiters('$47.25'), '$47.25');
assert.strictEqual(window.stripMathClipboardDelimiters('$$a$$ + $$b$$'), '$$a$$ + $$b$$');
assert.strictEqual(window.stripMathClipboardDelimiters('47.25'), '47.25');

// 2. DOMContentLoaded wires MathLive onExport & copy/cut on math-field elements
(docListeners['DOMContentLoaded'] || []).forEach(fn => fn());
assert.strictEqual(typeof calcMf.onExport, 'function');
assert.strictEqual(calcMf.onExport(calcMf, '$$ 47.25 $$'), '47.25');
assert.strictEqual(calcMf.onExport(calcMf, '47.25'), '47.25');
const copied = {};
(calcMf.listeners['copy'] || []).forEach(fn => fn({
    clipboardData: { setData: (k, v) => { copied[k] = v; } }
}));
assert.strictEqual(copied['text/plain'], '47.25');

// 3. Universal paste handler strips $$ 47.25 $$ into Stats & Graphing text and number inputs
const statsExpectedInput = new FakeHTMLInputElement('text');
let prevented = false;
(docListeners['paste'] || []).forEach(fn => fn({
    defaultPrevented: prevented,
    target: statsExpectedInput,
    clipboardData: { getData: () => '$$ 47.25 $$' },
    preventDefault: () => { prevented = true; },
}));
assert.strictEqual(prevented, true);
assert.strictEqual(statsExpectedInput.value, '47.25');
assert(statsExpectedInput.events.includes('input'));

const statsNumInput = new FakeHTMLInputElement('number');
let numPrevented = false;
(docListeners['paste'] || []).forEach(fn => fn({
    defaultPrevented: numPrevented,
    target: statsNumInput,
    clipboardData: { getData: () => '$$ 47.25 $$' },
    preventDefault: () => { numPrevented = true; },
}));
assert.strictEqual(numPrevented, true);
assert.strictEqual(statsNumInput.value, '47.25');
assert(statsNumInput.events.includes('input'));

// 4. Plain text paste is not needlessly intercepted
const plainInput = new FakeHTMLInputElement('text');
let plainPrevented = false;
(docListeners['paste'] || []).forEach(fn => fn({
    defaultPrevented: plainPrevented,
    target: plainInput,
    clipboardData: { getData: () => '47.25' },
    preventDefault: () => { plainPrevented = true; },
}));
assert.strictEqual(plainPrevented, false);
"""
    result = subprocess.run([node, "-e", script], capture_output=True, text=True, check=False)
    assert result.returncode == 0, f"Clipboard test failed:\n{result.stdout}\n{result.stderr}"

