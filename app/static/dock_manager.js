window.stripMathClipboardDelimiters = function stripMathClipboardDelimiters(text) {
    const raw = String(text ?? '');
    const trimmed = raw.trim();
    if (trimmed.length >= 4) {
        if (trimmed.startsWith('$$') && trimmed.endsWith('$$') && !trimmed.slice(2, -2).includes('$$')) {
            return trimmed.slice(2, -2).trim();
        }
        if (trimmed.startsWith('\\(') && trimmed.endsWith('\\)') && !trimmed.slice(2, -2).includes('\\)')) {
            return trimmed.slice(2, -2).trim();
        }
        if (trimmed.startsWith('\\[') && trimmed.endsWith('\\]') && !trimmed.slice(2, -2).includes('\\]')) {
            return trimmed.slice(2, -2).trim();
        }
    }
    return raw;
};

window.configureMathFieldClipboard = function configureMathFieldClipboard(mf) {
    if (!mf || mf.dataset?.plainClipboardBound === 'true') return;
    if (mf.dataset) mf.dataset.plainClipboardBound = 'true';
    // Override MathLive's default `$$ ... $$` export wrapper so Ctrl+C copies plain text/LaTeX.
    mf.onExport = (_from, latex) => window.stripMathClipboardDelimiters(latex);
    const sanitizeCopyEvent = event => {
        if (!event.clipboardData) return;
        let selected = '';
        try {
            if (typeof mf.getValue === 'function') {
                selected = mf.selection
                    ? mf.getValue(mf.selection, 'latex')
                    : mf.getValue('latex');
            }
        } catch (_err) {
            selected = '';
        }
        if (!selected) return;
        const cleaned = window.stripMathClipboardDelimiters(selected);
        event.clipboardData.setData('text/plain', cleaned);
    };
    if (typeof mf.addEventListener === 'function') {
        mf.addEventListener('copy', sanitizeCopyEvent);
        mf.addEventListener('cut', sanitizeCopyEvent);
    }
};

window.preventNumberInputWheel = event => {
    const input = event.target;
    if (typeof HTMLInputElement !== 'undefined' && input instanceof HTMLInputElement && input.type === 'number' && input === document.activeElement) {
        event.preventDefault();
    }
};

if (document.body?.classList?.contains('stats-standalone') || document.body?.classList?.contains('calculator-standalone')) {
    document.addEventListener('wheel', window.preventNumberInputWheel, { passive: false });
}

if (typeof document.addEventListener === 'function') {
    const configureAllMathFields = (root = document) => {
        if (typeof root?.querySelectorAll !== 'function') return;
        root.querySelectorAll('math-field').forEach(mf => window.configureMathFieldClipboard(mf));
    };

    document.addEventListener('DOMContentLoaded', () => {
        configureAllMathFields(document);
        if (typeof customElements !== 'undefined' && typeof customElements.whenDefined === 'function') {
            customElements.whenDefined('math-field').then(() => configureAllMathFields(document)).catch(() => {});
        }
        if (typeof MutationObserver === 'function' && document.body) {
            new MutationObserver(mutations => {
                for (const m of mutations) {
                    m.addedNodes?.forEach(node => {
                        if (node?.nodeType !== 1) return;
                        if (node.tagName === 'MATH-FIELD') window.configureMathFieldClipboard(node);
                        else if (typeof node.querySelectorAll === 'function') configureAllMathFields(node);
                    });
                }
            }).observe(document.body, { childList: true, subtree: true });
        }
    });

    // Defense-in-depth paste sanitizer across ALL inputs, textareas, and math-fields
    // (covers Stats & Plots, Inference, Distributions, pop-out tools, Calculator, FRQ, and Coach).
    document.addEventListener('paste', event => {
        if (event.defaultPrevented) return;
        const target = event.target;
        if (typeof HTMLElement === 'undefined' || !(target instanceof HTMLElement)) return;
        const isTextInput = typeof HTMLInputElement !== 'undefined' && target instanceof HTMLInputElement;
        const isTextarea = typeof HTMLTextAreaElement !== 'undefined' && target instanceof HTMLTextAreaElement;
        const isMathField = target.tagName === 'MATH-FIELD';
        if (!isTextInput && !isTextarea && !isMathField) return;
        if (isTextInput && ['checkbox', 'radio', 'file', 'button', 'submit', 'reset', 'hidden'].includes(target.type)) {
            return;
        }
        const pastedText = event.clipboardData?.getData('text/plain');
        if (typeof pastedText !== 'string') return;
        const normalizedText = window.stripMathClipboardDelimiters(pastedText);
        if (normalizedText === pastedText) return;

        event.preventDefault();
        if (isTextarea) {
            target.setRangeText(
                normalizedText,
                target.selectionStart || 0,
                target.selectionEnd || 0,
                'end',
            );
        } else if (isTextInput) {
            if (['text', 'search', 'url', 'tel', 'password'].includes(target.type)) {
                target.setRangeText(
                    normalizedText,
                    target.selectionStart || 0,
                    target.selectionEnd || 0,
                    'end',
                );
            } else {
                target.value = normalizedText;
            }
        } else if (typeof target.executeCommand === 'function') {
            target.executeCommand(['insert', normalizedText]);
            return;
        }
        target.dispatchEvent(new Event('input', { bubbles: true }));
    });
}


window.dockManager = (() => {
    const slots = { left: [], right: [], bottom: [] };
    const handlers = {};
    const elements = {
        stats: () => document.getElementById('floating-stats-window'),
        tables: () => document.getElementById('floating-tables-window'),
        calc: () => document.getElementById('calc-dock')
    };
    const widths = { tables: 330, calc: 330, stats: 340 };
    let bottomHeight = 230;

    function maxWidth(side) {
        return Math.max(0, ...slots[side].map(name => widths[name]));
    }

    function sideSpace() {
        const viewport = document.documentElement.clientWidth;
        const minCenter = slots.bottom.length
            ? Math.min(440, viewport * 0.55)
            : Math.min(420, viewport * 0.52);
        return Math.max(0, viewport - minCenter);
    }

    function reflow() {
        const available = sideSpace();
        let left = maxWidth('left');
        let right = maxWidth('right');
        if (left + right > available) {
            const ratio = available / (left + right);
            left *= ratio;
            right *= ratio;
        }

        const root = document.documentElement.style;
        root.setProperty('--left-dock-w', `${left}px`);
        root.setProperty('--right-dock-w', `${right}px`);
        const maxBottomFraction = window.innerHeight <= 760 ? 0.6 : 0.85;
        let dockHeight = slots.bottom.length
            ? Math.min(bottomHeight, window.innerHeight * maxBottomFraction)
            : 0;
        if (slots.bottom.includes('calc')) {
            const minCalcH = window.innerHeight <= 760 ? 250 : 280;
            const maxCalcH = Math.max(minCalcH, Math.min(420, window.innerHeight * maxBottomFraction));
            dockHeight = Math.max(minCalcH, Math.min(maxCalcH, dockHeight));
        }
        root.setProperty('--bottom-dock-h', `${dockHeight}px`);

        for (const side of Object.keys(slots)) {
            const names = slots[side];
            const count = names.length;
            names.forEach((name, index) => {
                const node = elements[name]?.();
                if (!node) return;
                if (side === 'bottom') {
                    const slotWidth = Math.max(
                        0,
                        (window.innerWidth - left - right) / count
                    );
                    node.style.setProperty('--dock-slot-left', `${left + slotWidth * index}px`);
                    node.style.setProperty('--dock-slot-width', `${slotWidth}px`);
                    if (name === 'calc') node.style.setProperty('--calc-dock-h', `${dockHeight}px`);
                } else {
                    const slotHeight = window.innerHeight / count;
                    node.style.setProperty('--dock-slot-top', `${slotHeight * index}px`);
                    node.style.setProperty('--dock-slot-height', `${slotHeight}px`);
                    if (name === 'calc') node.style.removeProperty('--calc-dock-h');
                }
            });
        }

        for (const [name, getElement] of Object.entries(elements)) {
            const node = getElement();
            if (!node) continue;
            if (!Object.values(slots).some(names => names.includes(name))) {
                ['--dock-slot-left', '--dock-slot-width', '--dock-slot-top', '--dock-slot-height', '--calc-dock-h']
                    .forEach(property => node.style.removeProperty(property));
            }
        }
        window.dispatchEvent(new Event('dock-layout-change'));
    }

    function removeFromSlots(name) {
        Object.values(slots).forEach(names => {
            const index = names.indexOf(name);
            if (index !== -1) names.splice(index, 1);
        });
    }

    function set(name, mode) {
        if (!handlers[name]) throw new Error(`Dock tool is not registered: ${name}`);
        if (mode !== 'float' && !Object.hasOwn(slots, mode)) {
            throw new Error(`Unknown dock edge: ${mode}`);
        }
        removeFromSlots(name);
        if (mode !== 'float') slots[mode].push(name);
        handlers[name](mode);
        reflow();
    }

    window.addEventListener('resize', reflow);
    document.addEventListener('DOMContentLoaded', () => {
        reflow();
        let lastWidth = document.documentElement.clientWidth;
        new ResizeObserver(() => {
            const width = document.documentElement.clientWidth;
            if (width !== lastWidth) {
                lastWidth = width;
                reflow();
            }
        }).observe(document.documentElement);
    });

    return {
        slots,
        register(name, apply) { handlers[name] = apply; },
        set,
        reflow,
        release(name) {
            removeFromSlots(name);
            reflow();
        },
        resize(name, dimension) {
            const side = Object.keys(slots).find(key => slots[key].includes(name));
            if (!side) return;
            if (side === 'bottom') {
                bottomHeight = Math.min(window.innerHeight * 0.85, Math.max(320, dimension));
            } else {
                const opposite = side === 'left' ? 'right' : 'left';
                const other = maxWidth(opposite);
                const max = Math.max(200, sideSpace() - other);
                const width = Math.max(200, Math.min(max, dimension));
                slots[side].forEach(tool => { widths[tool] = width; });
            }
            reflow();
        }
    };
})();
