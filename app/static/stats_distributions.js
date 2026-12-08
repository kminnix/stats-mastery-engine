(() => {
    const $ = id => document.getElementById(id);
    const rows = [['1', '0.2'], ['2', '0.3'], ['3', '0.5']];
    let kind = 'discrete';
    let normalMode = 'left';

    function erfc(x) {
        if (x >= 3) return erfcFraction(x);
        if (x <= -3) return 2 - erfcFraction(-x);
        return 1 - erfSeries(x);
    }

    function erfSeries(x) {
        let term = x;
        let sum = x;
        for (let n = 1; n < 200; n++) {
            term *= -x * x / n;
            const add = term / (2 * n + 1);
            sum += add;
            if (Math.abs(add) < 1e-17) break;
        }
        return 2 / Math.sqrt(Math.PI) * sum;
    }

    function erfcFraction(x) {
        let t = x;
        for (let k = 80; k >= 1; k--) t = x + (k / 2) / t;
        return Math.exp(-x * x) / (Math.sqrt(Math.PI) * t);
    }

    const normalCdf = z => 0.5 * erfc(-z / Math.SQRT2);

    function invStandardNormal(area) {
        let low = -40;
        let high = 40;
        for (let i = 0; i < 200; i++) {
            const mid = (low + high) / 2;
            if (normalCdf(mid) < area) low = mid;
            else high = mid;
        }
        return (low + high) / 2;
    }

    function logGamma(z) {
        const c = [676.5203681218851, -1259.1392167224028, 771.3234287776531,
            -176.6150291621406, 12.507343278686905, -0.13857109526572012,
            9.984369578019572e-6, 1.5056327351493116e-7];
        if (z < 0.5) return Math.log(Math.PI) - Math.log(Math.sin(Math.PI * z)) - logGamma(1 - z);
        z -= 1;
        let x = 0.9999999999998099;
        c.forEach((value, i) => { x += value / (z + i + 1); });
        const t = z + c.length - 0.5;
        return 0.5 * Math.log(2 * Math.PI) + (z + 0.5) * Math.log(t) - t + Math.log(x);
    }

    function binomPdf(n, p, k) {
        if (k < 0 || k > n) return 0;
        if (p === 0) return k === 0 ? 1 : 0;
        if (p === 1) return k === n ? 1 : 0;
        const logChoose = logGamma(n + 1) - logGamma(k + 1) - logGamma(n - k + 1);
        return Math.exp(logChoose + k * Math.log(p) + (n - k) * Math.log(1 - p));
    }

    function binomRange(n, p, low, high) {
        let total = 0;
        for (let k = Math.max(0, Math.ceil(low)); k <= Math.min(n, Math.floor(high)); k++) {
            total += binomPdf(n, p, k);
        }
        return Math.min(1, total);
    }

    function parseNumber(text) {
        const value = String(text).trim();
        const fraction = /^([+-]?\d*\.?\d+)\s*\/\s*([+-]?\d*\.?\d+)$/.exec(value);
        if (fraction) return Number(fraction[1]) / Number(fraction[2]);
        return /^[+-]?(?:\d+\.?\d*|\.\d+)(?:e[+-]?\d+)?$/i.test(value) ? Number(value) : NaN;
    }

    function fmt(value) {
        if (!Number.isFinite(value)) return String(value);
        const rounded = Number(value.toFixed(4));
        return Object.is(rounded, -0) ? '0.0000' : value.toFixed(4);
    }

    function card(label, value, exact = '') {
        const item = document.createElement('div');
        item.className = 'stats-card';
        const caption = document.createElement('span');
        caption.className = 'stats-card-label';
        caption.textContent = label;
        const strong = document.createElement('strong');
        strong.textContent = typeof value === 'number' ? fmt(value) : value;
        if (exact && typeof value === 'number') strong.title = `Exact: ${exact}`;
        item.append(caption, strong);
        return item;
    }

    function show(cards, warning = '') {
        $('dist-error').textContent = warning;
        $('dist-results').replaceChildren(...cards);
    }

    function fail(message) {
        $('dist-error').textContent = message;
        $('dist-results').replaceChildren();
    }

    function field(id, label, value) {
        const wrapper = document.createElement('label');
        wrapper.textContent = label;
        const input = document.createElement('input');
        input.id = id;
        input.type = 'text';
        input.inputMode = 'decimal';
        input.value = value;
        input.addEventListener('input', calculate);
        wrapper.appendChild(input);
        return wrapper;
    }

    function fields(defs) {
        const grid = document.createElement('div');
        grid.className = 'inf-fields';
        defs.forEach(([id, label, value]) => grid.appendChild(field(id, label, value)));
        return grid;
    }

    function read(id) {
        const input = $(id);
        return input ? parseNumber(input.value) : NaN;
    }

    function renderDiscrete(container) {
        const table = document.createElement('table');
        table.className = 'inf-table';
        table.innerHTML = '<thead><tr><th>x</th><th>P(x)</th><th aria-label="Remove row"></th></tr></thead>';
        const body = document.createElement('tbody');
        rows.forEach((row, index) => {
            const tr = document.createElement('tr');
            [0, 1].forEach(column => {
                const td = document.createElement('td');
                const input = document.createElement('input');
                input.type = 'text';
                input.inputMode = 'decimal';
                input.value = row[column];
                input.setAttribute('aria-label', column === 0 ? `Value x ${index + 1}` : `Probability ${index + 1}`);
                input.addEventListener('input', () => {
                    row[column] = input.value;
                    calculate();
                });
                td.appendChild(input);
                tr.appendChild(td);
            });
            const remove = document.createElement('td');
            const button = document.createElement('button');
            button.type = 'button';
            button.textContent = '×';
            button.setAttribute('aria-label', `Remove row ${index + 1}`);
            button.addEventListener('click', () => {
                if (rows.length > 1) rows.splice(index, 1);
                else rows[0] = ['', ''];
                renderInputs();
            });
            remove.appendChild(button);
            tr.appendChild(remove);
            body.appendChild(tr);
        });
        table.appendChild(body);
        const wrap = document.createElement('div');
        wrap.className = 'inf-table-wrap';
        wrap.appendChild(table);

        const actions = document.createElement('div');
        actions.className = 'inf-actions';
        const add = document.createElement('button');
        add.type = 'button';
        add.className = 'btn-secondary';
        add.textContent = '+ Row';
        add.addEventListener('click', () => {
            rows.push(['', '']);
            renderInputs();
        });
        const clear = document.createElement('button');
        clear.type = 'button';
        clear.className = 'btn-secondary';
        clear.textContent = 'Clear';
        clear.addEventListener('click', () => {
            rows.splice(0, rows.length, ['', ''], ['', '']);
            renderInputs();
        });
        actions.append(add, clear);

        const paste = document.createElement('label');
        paste.textContent = 'Or paste x and P(x) pairs (commas, spaces, or lines)';
        const area = document.createElement('textarea');
        area.id = 'dist-paste';
        area.rows = 3;
        area.placeholder = '1 0.2\n2 0.3\n3 0.5';
        paste.appendChild(area);
        const load = document.createElement('button');
        load.type = 'button';
        load.className = 'btn-secondary';
        load.textContent = 'Load pairs';
        load.addEventListener('click', () => {
            const tokens = area.value.split(/[\s,;]+/).filter(Boolean);
            if (tokens.length < 2 || tokens.length % 2) {
                fail('Enter x and P(x) values in pairs (an even number of values).');
                return;
            }
            const loaded = [];
            for (let i = 0; i < tokens.length; i += 2) loaded.push([tokens[i], tokens[i + 1]]);
            rows.splice(0, rows.length, ...loaded);
            renderInputs();
        });
        container.append(wrap, actions, paste, load);
    }

    function calcDiscrete() {
        const points = [];
        for (const [xText, pText] of rows) {
            if (!xText.trim() && !pText.trim()) continue;
            const x = parseNumber(xText);
            const p = parseNumber(pText);
            if (!Number.isFinite(x) || !Number.isFinite(p)) return fail('Enter a number for every x and P(x) in each populated row.');
            if (p < 0 || p > 1) return fail('Each probability must be between 0 and 1.');
            points.push([x, p]);
        }
        if (!points.length) return show([]);
        const total = points.reduce((sum, [, p]) => sum + p, 0);
        const mean = points.reduce((sum, [x, p]) => sum + x * p, 0);
        const variance = points.reduce((sum, [x, p]) => sum + (x - mean) ** 2 * p, 0);
        const warning = Math.abs(total - 1) > 0.005
            ? `Heads up: the probabilities sum to ${fmt(total)}, not 1.0000. Results use the values as entered.`
            : '';
        return show([
            card('Σ P(xᵢ)', total, String(total)),
            card('μₓ = E(X)', mean, String(mean)),
            card('σₓ² = Var(X)', variance, String(variance)),
            card('σₓ = SD(X)', Math.sqrt(variance), String(Math.sqrt(variance))),
        ], warning);
    }

    function calcBinomial() {
        const n = read('dist-n');
        const p = read('dist-p');
        const k = read('dist-k');
        const a = read('dist-a');
        const b = read('dist-b');
        if (!Number.isInteger(n) || n < 1 || n > 100000) return fail('Trials n must be a whole number from 1 to 100000.');
        if (!(p >= 0 && p <= 1)) return fail('Success probability p must be between 0 and 1.');
        const cards = [];
        if (Number.isInteger(k)) {
            cards.push(
                card(`P(X = ${k})  binompdf`, binomPdf(n, p, k)),
                card(`P(X ≤ ${k})  binomcdf`, binomRange(n, p, 0, k)),
                card(`P(X ≥ ${k})`, binomRange(n, p, k, n)),
            );
        } else if (Number.isFinite(k)) {
            return fail('k must be a whole number.');
        }
        if (Number.isInteger(a) && Number.isInteger(b)) {
            if (a > b) return fail('Lower bound a must not exceed upper bound b.');
            cards.push(card(`P(${a} ≤ X ≤ ${b})`, binomRange(n, p, a, b)));
        }
        cards.push(card('μ = np', n * p), card('σ = √(np(1−p))', Math.sqrt(n * p * (1 - p))));
        return show(cards);
    }

    function calcNormal() {
        const mu = read('dist-mu');
        const sigma = read('dist-sigma');
        if (!Number.isFinite(mu) || !(sigma > 0)) return fail('Enter a mean μ and a positive standard deviation σ.');
        const z = value => (value - mu) / sigma;
        const cards = [];
        if (normalMode === 'left' || normalMode === 'right') {
            const x = read('dist-x');
            if (!Number.isFinite(x)) return fail('Enter a number for x.');
            const left = normalCdf(z(x));
            cards.push(
                card('z-score', z(x)),
                card(normalMode === 'left' ? `P(X ≤ ${x})  normalcdf` : `P(X ≥ ${x})  normalcdf`,
                    normalMode === 'left' ? left : 1 - left),
            );
        } else if (normalMode === 'between') {
            const lower = read('dist-lower');
            const upper = read('dist-upper');
            if (!Number.isFinite(lower) || !Number.isFinite(upper)) return fail('Enter numbers for both bounds.');
            if (lower > upper) return fail('Lower bound must not exceed upper bound.');
            cards.push(
                card('z lower', z(lower)),
                card('z upper', z(upper)),
                card(`P(${lower} ≤ X ≤ ${upper})  normalcdf`, normalCdf(z(upper)) - normalCdf(z(lower))),
            );
        } else {
            const area = read('dist-area');
            if (!(area > 0 && area < 1)) return fail('The area must be strictly between 0 and 1.');
            const zValue = invStandardNormal(area);
            cards.push(card('z-score', zValue), card(`x with area ${area} to the left  invNorm`, mu + zValue * sigma));
        }
        return show(cards);
    }

    function calcGeometric() {
        const p = read('dist-p');
        const k = read('dist-k');
        if (!(p > 0 && p <= 1)) return fail('Success probability p must be greater than 0 and at most 1.');
        const cards = [];
        if (Number.isInteger(k) && k >= 1) {
            cards.push(
                card(`P(X = ${k})  geometpdf`, (1 - p) ** (k - 1) * p),
                card(`P(X ≤ ${k})  geometcdf`, 1 - (1 - p) ** k),
                card(`P(X > ${k})`, (1 - p) ** k),
            );
        } else if (Number.isFinite(k)) {
            return fail('k must be a whole number of at least 1 (the trial of the first success).');
        }
        cards.push(card('μ = 1/p', 1 / p), card('σ = √((1−p)/p²)', Math.sqrt((1 - p) / (p * p))));
        return show(cards);
    }

    function calculate() {
        ({ discrete: calcDiscrete, binomial: calcBinomial, normal: calcNormal, geometric: calcGeometric })[kind]();
    }

    function renderInputs() {
        const container = $('dist-inputs');
        container.replaceChildren();
        if (kind === 'discrete') {
            renderDiscrete(container);
        } else if (kind === 'binomial') {
            container.appendChild(fields([
                ['dist-n', 'Trials n', '10'], ['dist-p', 'Success probability p', '0.5'],
                ['dist-k', 'k', '4'], ['dist-a', 'Range a (optional)', '3'], ['dist-b', 'Range b (optional)', '6'],
            ]));
        } else if (kind === 'normal') {
            const select = document.createElement('select');
            select.id = 'dist-normal-mode';
            [['left', 'Left tail P(X ≤ x)'], ['right', 'Right tail P(X ≥ x)'],
                ['between', 'Between a and b'], ['inverse', 'invNorm (area to the left → x)']].forEach(([value, label]) => {
                const option = document.createElement('option');
                option.value = value;
                option.textContent = label;
                option.selected = value === normalMode;
                select.appendChild(option);
            });
            select.addEventListener('change', () => {
                normalMode = select.value;
                renderInputs();
            });
            const extra = {
                left: [['dist-x', 'x', '1']],
                right: [['dist-x', 'x', '1']],
                between: [['dist-lower', 'Lower bound', '-1'], ['dist-upper', 'Upper bound', '1']],
                inverse: [['dist-area', 'Area to the left', '0.95']],
            }[normalMode];
            container.append(select, fields([['dist-mu', 'Mean μ', '0'], ['dist-sigma', 'Standard deviation σ', '1'], ...extra]));
        } else {
            container.appendChild(fields([['dist-p', 'Success probability p', '0.25'], ['dist-k', 'k (first success on trial k)', '4']]));
        }
        calculate();
    }

    document.addEventListener('DOMContentLoaded', () => {
        const select = $('dist-kind');
        if (!select) return;
        select.addEventListener('change', () => {
            kind = select.value;
            renderInputs();
        });
        renderInputs();
    });
})();
