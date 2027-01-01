(() => {
    const $ = id => document.getElementById(id);
    const rows = [['1', '0.2'], ['2', '0.3'], ['3', '0.5']];
    let kind = 'discrete';
    let binomialMode = 'exact';
    let geometricMode = 'exact';
    let normalMode = 'left';
    let normalInverseRegion = 'left';
    let tOperation = 'tcdf';
    let tTail = 'left';
    let tInverseTail = 'left';
    let chi2Operation = 'cdf';
    let chi2Tail = 'right';
    let chi2InverseTail = 'right';
    let fOperation = 'cdf';
    let fTail = 'right';
    let fInverseTail = 'right';
    const binomialValues = { n: '10', p: '0.5', k: '4', a: '3', b: '6' };
    const geometricValues = { p: '0.25', k: '4', a: '2', b: '5' };
    const tValues = { df: '10', area: '0.95', x: '1', lower: '-1', upper: '1' };
    const chi2Values = { df: '4', x: '9.488', lower: '1', upper: '9.488', area: '0.05' };
    const fValues = { df1: '3', df2: '20', x: '3.10', lower: '0.5', upper: '3.10', area: '0.05' };
    const normalValues = { mu: '0', sigma: '1', x: '1', lower: '-1', upper: '1', area: '0.95' };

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

    function betaFraction(a, b, x) {
        const tiny = 1e-300;
        let c = 1;
        let d = 1 - (a + b) * x / (a + 1);
        if (Math.abs(d) < tiny) d = tiny;
        d = 1 / d;
        let h = d;
        for (let m = 1; m <= 10000; m++) {
            const m2 = 2 * m;
            let term = m * (b - m) * x / ((a + m2 - 1) * (a + m2));
            d = 1 + term * d;
            if (Math.abs(d) < tiny) d = tiny;
            c = 1 + term / c;
            if (Math.abs(c) < tiny) c = tiny;
            d = 1 / d;
            h *= d * c;
            term = -(a + m) * (a + b + m) * x / ((a + m2) * (a + m2 + 1));
            d = 1 + term * d;
            if (Math.abs(d) < tiny) d = tiny;
            c = 1 + term / c;
            if (Math.abs(c) < tiny) c = tiny;
            d = 1 / d;
            const delta = d * c;
            h *= delta;
            if (Math.abs(delta - 1) < 1e-14) return h;
        }
        return NaN;
    }

    function regularizedBeta(x, a, b) {
        if (x <= 0) return 0;
        if (x >= 1) return 1;
        const factor = Math.exp(logGamma(a + b) - logGamma(a) - logGamma(b)
            + a * Math.log(x) + b * Math.log1p(-x));
        const value = x < (a + 1) / (a + b + 2)
            ? factor * betaFraction(a, b, x) / a
            : 1 - factor * betaFraction(b, a, 1 - x) / b;
        return Math.max(0, Math.min(1, value));
    }

    function tCdf(value, df) {
        if (value === 0) return 0.5;
        const tail = regularizedBeta(df / (df + value * value), df / 2, 0.5) / 2;
        return value < 0 ? tail : 1 - tail;
    }

    function inverseTCdf(area, df) {
        if (area === 0.5) return 0;
        const cdf = value => tCdf(value, df);
        let low, high;
        if (area < 0.5) {
            high = 0;
            low = -1;
            let probability = cdf(low);
            while (Number.isFinite(probability) && probability > area && low > -1e15) {
                low *= 2;
                probability = cdf(low);
            }
            if (!Number.isFinite(probability) || probability > area) return NaN;
        } else {
            low = 0;
            high = 1;
            let probability = cdf(high);
            while (Number.isFinite(probability) && probability < area && high < 1e15) {
                high *= 2;
                probability = cdf(high);
            }
            if (!Number.isFinite(probability) || probability < area) return NaN;
        }
        for (let i = 0; i < 160; i++) {
            const mid = (low + high) / 2;
            const probability = cdf(mid);
            if (!Number.isFinite(probability)) return NaN;
            if (probability < area) low = mid;
            else high = mid;
        }
        return (low + high) / 2;
    }

    function lowerGammaP(a, x) {
        if (x <= 0) return 0;
        if (a <= 0) return NaN;
        if (x < a + 1) {
            let ap = a;
            let del = 1 / a;
            let sum = del;
            for (let n = 1; n <= 400; n++) {
                ap += 1;
                del *= x / ap;
                sum += del;
                if (Math.abs(del) < Math.abs(sum) * 1e-14) break;
            }
            return Math.max(0, Math.min(1, sum * Math.exp(-x + a * Math.log(x) - logGamma(a))));
        }
        // Lentz continued fraction for upper regularized gamma Q(a, x)
        const tiny = 1e-300;
        let b = x + 1 - a;
        let c = 1 / tiny;
        let d = Math.abs(b) < tiny ? 1 / tiny : 1 / b;
        let h = d;
        for (let i = 1; i <= 400; i++) {
            const an = -i * (i - a);
            b += 2;
            d = an * d + b;
            if (Math.abs(d) < tiny) d = tiny;
            c = b + an / c;
            if (Math.abs(c) < tiny) c = tiny;
            d = 1 / d;
            const delta = d * c;
            h *= delta;
            if (Math.abs(delta - 1) < 1e-14) break;
        }
        const q = Math.exp(-x + a * Math.log(x) - logGamma(a)) * h;
        return Math.max(0, Math.min(1, 1 - q));
    }

    function chi2Pdf(x, df) {
        if (x <= 0) return df === 2 ? 0.5 : 0;
        const k = df / 2;
        return Math.exp((k - 1) * Math.log(x) - x / 2 - k * Math.log(2) - logGamma(k));
    }

    function chi2Cdf(x, df) {
        if (x <= 0) return 0;
        return lowerGammaP(df / 2, x / 2);
    }

    function inverseChi2Cdf(area, df) {
        if (!(area > 0 && area < 1) || !(df > 0)) return NaN;
        let low = 0;
        let high = Math.max(1, df + 4 * Math.sqrt(2 * df));
        while (chi2Cdf(high, df) < area && high < 1e12) {
            high *= 2;
        }
        for (let i = 0; i < 160; i++) {
            const mid = (low + high) / 2;
            if (chi2Cdf(mid, df) < area) low = mid;
            else high = mid;
        }
        return (low + high) / 2;
    }

    function fPdf(x, df1, df2) {
        if (x <= 0) return 0;
        const a = df1 / 2;
        const b = df2 / 2;
        const logBeta = logGamma(a) + logGamma(b) - logGamma(a + b);
        const logNum = a * Math.log(df1) + b * Math.log(df2) + (a - 1) * Math.log(x);
        const logDen = (a + b) * Math.log(df1 * x + df2);
        return Math.exp(logNum - logDen - logBeta);
    }

    function fCdf(x, df1, df2) {
        if (x <= 0) return 0;
        return regularizedBeta((df1 * x) / (df1 * x + df2), df1 / 2, df2 / 2);
    }

    function inverseFCdf(area, df1, df2) {
        if (!(area > 0 && area < 1) || !(df1 > 0 && df2 > 0)) return NaN;
        let low = 0;
        let high = 4;
        while (fCdf(high, df1, df2) < area && high < 1e12) {
            high *= 2;
        }
        for (let i = 0; i < 160; i++) {
            const mid = (low + high) / 2;
            if (fCdf(mid, df1, df2) < area) low = mid;
            else high = mid;
        }
        return (low + high) / 2;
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

    function field(id, label, value, options = {}) {
        const wrapper = document.createElement('label');
        wrapper.textContent = label;
        const input = document.createElement('input');
        input.id = id;
        input.type = 'text';
        input.inputMode = 'decimal';
        input.value = value;
        if (options.placeholder) input.placeholder = options.placeholder;
        if (options.title) input.title = options.title;
        if (options.ariaDescribedBy) input.setAttribute('aria-describedby', options.ariaDescribedBy);
        input.addEventListener('input', calculate);
        wrapper.appendChild(input);
        return wrapper;
    }

    function fields(defs) {
        const grid = document.createElement('div');
        grid.className = 'inf-fields';
        defs.forEach(([id, label, value, options]) => grid.appendChild(field(id, label, value, options)));
        return grid;
    }

    function selectField(id, label, options, selectedValue, onChange) {
        const wrapper = document.createElement('label');
        wrapper.textContent = label;
        const select = document.createElement('select');
        select.id = id;
        options.forEach(([value, name]) => {
            const option = document.createElement('option');
            option.value = value;
            option.textContent = name;
            option.selected = value === selectedValue;
            select.appendChild(option);
        });
        select.addEventListener('change', () => onChange(select.value));
        wrapper.appendChild(select);
        return wrapper;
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
        if (!Number.isInteger(n) || n < 1 || n > 100000) return fail('Trials (n) must be a whole number from 1 to 100000.');
        if (!(p >= 0 && p <= 1)) return fail('Success prob. (p) must be between 0 and 1.');
        const cards = [];
        if (binomialMode === 'between') {
            const a = read('dist-a');
            const b = read('dist-b');
            if (!Number.isInteger(a) || !Number.isInteger(b)) {
                return fail('Min successes (a) and Max successes (b) must be whole numbers.');
            }
            if (a > b) return fail('Min successes (a) must not exceed Max successes (b).');
            cards.push(card(`P(${a} ≤ X ≤ ${b})`, binomRange(n, p, a, b)));
        } else {
            const kRaw = ($('dist-k')?.value ?? '').trim();
            if (kRaw !== '') {
                const k = read('dist-k');
                if (!Number.isInteger(k)) return fail('Successes (k) must be a whole number.');
                if (binomialMode === 'exact') {
                    cards.push(card(`P(X = ${k})  binompdf`, binomPdf(n, p, k)));
                } else if (binomialMode === 'at_most') {
                    cards.push(card(`P(X ≤ ${k})  binomcdf`, binomRange(n, p, 0, k)));
                } else if (binomialMode === 'less') {
                    cards.push(card(`P(X < ${k})`, binomRange(n, p, 0, k - 1)));
                } else if (binomialMode === 'at_least') {
                    cards.push(card(`P(X ≥ ${k})`, binomRange(n, p, k, n)));
                } else {
                    cards.push(card(`P(X > ${k})`, binomRange(n, p, k + 1, n)));
                }
            }
        }
        cards.push(card('μ = np', n * p), card('σ = √(np(1−p))', Math.sqrt(n * p * (1 - p))));
        return show(cards);
    }

    function calcNormal() {
        const mu = read('dist-mu');
        const sigma = read('dist-sigma');
        if (!Number.isFinite(mu) || !Number.isFinite(sigma) || !(sigma > 0)) {
            return fail('Enter a finite mean μ and a finite positive standard deviation σ.');
        }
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
            if (normalInverseRegion === 'left' || normalInverseRegion === 'right') {
                const leftArea = normalInverseRegion === 'left' ? area : 1 - area;
                const zValue = invStandardNormal(leftArea);
                cards.push(
                    card(normalInverseRegion === 'left' ? 'Area to the left' : 'Area to the right', area),
                    card('z-score', zValue),
                    card('Cutoff x  invNorm', mu + zValue * sigma),
                );
            } else {
                const central = normalInverseRegion === 'between';
                const zValue = invStandardNormal(central ? (1 + area) / 2 : 1 - area / 2);
                const lowerX = mu - zValue * sigma;
                const upperX = mu + zValue * sigma;
                cards.push(
                    card(central ? 'Central area' : 'Combined tail area', area),
                    ...(!central ? [card('Area in each tail', area / 2)] : []),
                    card('Lower z-score', -zValue),
                    card('Upper z-score', zValue),
                    card('Lower cutoff x₁  invNorm', lowerX),
                    card('Upper cutoff x₂  invNorm', upperX),
                );
            }
        }
        return show(cards);
    }

    function geomPdf(p, k) {
        if (!Number.isInteger(k) || k < 1) return 0;
        return (1 - p) ** (k - 1) * p;
    }

    function geomCdf(p, k) {
        if (k < 1) return 0;
        return 1 - (1 - p) ** Math.floor(k);
    }

    function calcGeometric() {
        const p = read('dist-p');
        if (!(p > 0 && p <= 1)) return fail('Success prob. (p) must be greater than 0 and at most 1.');
        const cards = [];
        if (geometricMode === 'between') {
            const a = read('dist-a');
            const b = read('dist-b');
            if (!Number.isInteger(a) || !Number.isInteger(b) || a < 1 || b < 1) {
                return fail('Min trial (a) and Max trial (b) must be whole numbers of at least 1.');
            }
            if (a > b) return fail('Min trial (a) must not exceed Max trial (b).');
            cards.push(card(`P(${a} ≤ X ≤ ${b})`, Math.max(0, Math.min(1, geomCdf(p, b) - geomCdf(p, a - 1)))));
        } else {
            const kRaw = ($('dist-k')?.value ?? '').trim();
            if (kRaw !== '') {
                const k = read('dist-k');
                if (!Number.isInteger(k) || k < 1) {
                    return fail('Trial (k) must be a whole number of at least 1 (the trial of the first success).');
                }
                if (geometricMode === 'exact') {
                    cards.push(card(`P(X = ${k})  geometpdf`, geomPdf(p, k)));
                } else if (geometricMode === 'at_most') {
                    cards.push(card(`P(X ≤ ${k})  geometcdf`, geomCdf(p, k)));
                } else if (geometricMode === 'less') {
                    cards.push(card(`P(X < ${k})`, geomCdf(p, k - 1)));
                } else if (geometricMode === 'at_least') {
                    cards.push(card(`P(X ≥ ${k})`, (1 - p) ** (k - 1)));
                } else {
                    cards.push(card(`P(X > ${k})`, (1 - p) ** k));
                }
            }
        }
        cards.push(card('μ = 1/p', 1 / p), card('σ = √((1−p)/p²)', Math.sqrt((1 - p) / (p * p))));
        return show(cards);
    }

    function calcT() {
        const df = read('dist-t-df');
        if (!(Number.isFinite(df) && df > 0)) return fail('Degrees of freedom df must be a finite number greater than 0.');
        if (tOperation === 'invT') {
            const area = read('dist-t-area');
            if (!(area > 0 && area < 1)) return fail('Tail area must be strictly between 0 and 1.');
            const cumulativeArea = tInverseTail === 'left' ? area : 1 - area;
            const value = inverseTCdf(cumulativeArea, df);
            if (!Number.isFinite(value)) return fail('The requested t quantile is outside the supported numeric range.');
            return show([
                card('Degrees of freedom (df)', df),
                card('Tail', tInverseTail === 'left' ? 'Left' : 'Right'),
                card('Area in selected tail', area),
                card('t*  invT', value),
            ]);
        }
        let probability;
        let label;
        if (tTail === 'between') {
            const lower = read('dist-t-lower');
            const upper = read('dist-t-upper');
            if (!Number.isFinite(lower) || !Number.isFinite(upper)) return fail('Enter finite values for both t bounds.');
            if (lower > upper) return fail('Lower t bound a must not exceed upper bound b.');
            probability = tCdf(upper, df) - tCdf(lower, df);
            label = `P(${lower} ≤ T ≤ ${upper})  tcdf`;
        } else {
            const x = read('dist-t-x');
            if (!Number.isFinite(x)) return fail('Enter a finite t value x.');
            if (tTail === 'left') {
                probability = tCdf(x, df);
                label = `P(T ≤ ${x})  tcdf`;
            } else if (tTail === 'right') {
                probability = tCdf(-x, df);
                label = `P(T ≥ ${x})  tcdf`;
            } else {
                probability = 2 * tCdf(-Math.abs(x), df);
                label = `P(|T| ≥ |${x}|)  tcdf`;
            }
        }
        if (!Number.isFinite(probability)) return fail('Could not compute the t-distribution probability for these inputs.');
        return show([
            card('Degrees of freedom (df)', df),
            card(label, Math.max(0, Math.min(1, probability))),
        ]);
    }

    function calcChi2() {
        const df = read('dist-chi2-df');
        if (!(Number.isFinite(df) && df > 0)) return fail('Degrees of freedom df must be a finite number greater than 0.');
        const cards = [card('Degrees of freedom (df)', df)];
        if (chi2Operation === 'inv') {
            const area = read('dist-chi2-area');
            if (!(area > 0 && area < 1)) return fail('Tail area must be strictly between 0 and 1.');
            const cumArea = chi2InverseTail === 'left' ? area : 1 - area;
            const value = inverseChi2Cdf(cumArea, df);
            if (!Number.isFinite(value)) return fail('The requested χ² critical value is outside the supported numeric range.');
            cards.push(
                card('Tail', chi2InverseTail === 'left' ? 'Left' : 'Right'),
                card('Area in selected tail', area),
                card('χ²*  invχ²', value),
            );
        } else if (chi2Tail === 'between') {
            const lower = read('dist-chi2-lower');
            const upper = read('dist-chi2-upper');
            if (!Number.isFinite(lower) || !Number.isFinite(upper)) return fail('Enter finite values for both χ² bounds.');
            if (lower > upper) return fail('Lower bound a must not exceed upper bound b.');
            const prob = Math.max(0, Math.min(1, chi2Cdf(upper, df) - chi2Cdf(lower, df)));
            cards.push(card(`P(${lower} ≤ χ² ≤ ${upper})  χ²cdf`, prob));
        } else {
            const x = read('dist-chi2-x');
            if (!Number.isFinite(x)) return fail('Enter a finite χ² value x.');
            const prob = chi2Tail === 'left' ? chi2Cdf(x, df) : Math.max(0, 1 - chi2Cdf(x, df));
            cards.push(card(chi2Tail === 'left' ? `P(χ² ≤ ${x})  χ²cdf` : `P(χ² ≥ ${x})  χ²cdf`, Math.max(0, Math.min(1, prob))));
        }
        cards.push(card('μ = df', df), card('σ = √(2·df)', Math.sqrt(2 * df)));
        return show(cards);
    }

    function calcF() {
        const df1 = read('dist-f-df1');
        const df2 = read('dist-f-df2');
        if (!(Number.isFinite(df1) && df1 > 0 && Number.isFinite(df2) && df2 > 0)) {
            return fail('Both numerator (df₁) and denominator (df₂) degrees of freedom must be greater than 0.');
        }
        const cards = [card('df₁ (num), df₂ (den)', `${df1}, ${df2}`)];
        if (fOperation === 'inv') {
            const area = read('dist-f-area');
            if (!(area > 0 && area < 1)) return fail('Tail area must be strictly between 0 and 1.');
            const cumArea = fInverseTail === 'left' ? area : 1 - area;
            const value = inverseFCdf(cumArea, df1, df2);
            if (!Number.isFinite(value)) return fail('The requested F critical value is outside the supported numeric range.');
            cards.push(
                card('Tail', fInverseTail === 'left' ? 'Left' : 'Right'),
                card('Area in selected tail', area),
                card('F*  invF', value),
            );
        } else if (fTail === 'between') {
            const lower = read('dist-f-lower');
            const upper = read('dist-f-upper');
            if (!Number.isFinite(lower) || !Number.isFinite(upper)) return fail('Enter finite values for both F bounds.');
            if (lower > upper) return fail('Lower bound a must not exceed upper bound b.');
            const prob = Math.max(0, Math.min(1, fCdf(upper, df1, df2) - fCdf(lower, df1, df2)));
            cards.push(card(`P(${lower} ≤ F ≤ ${upper})  Fcdf`, prob));
        } else {
            const x = read('dist-f-x');
            if (!Number.isFinite(x)) return fail('Enter a finite F value x.');
            const prob = fTail === 'left' ? fCdf(x, df1, df2) : Math.max(0, 1 - fCdf(x, df1, df2));
            cards.push(card(fTail === 'left' ? `P(F ≤ ${x})  Fcdf` : `P(F ≥ ${x})  Fcdf`, Math.max(0, Math.min(1, prob))));
        }
        if (df2 > 2) cards.push(card('μ = df₂ / (df₂ − 2)', df2 / (df2 - 2)));
        if (df2 > 4) {
            const variance = (2 * df2 * df2 * (df1 + df2 - 2)) / (df1 * (df2 - 2) * (df2 - 2) * (df2 - 4));
            cards.push(card('σ', Math.sqrt(variance)));
        }
        return show(cards);
    }

    function curveElement(name, attributes = {}, text = '') {
        const node = document.createElementNS('http://www.w3.org/2000/svg', name);
        Object.entries(attributes).forEach(([key, value]) => node.setAttribute(key, String(value)));
        if (text) node.textContent = text;
        return node;
    }

    function drawNonNegativeCurve(chart, wrap) {
        wrap.hidden = false;
        chart.replaceChildren();
        let distributionLabel = '';
        let density;
        let maxX = 10;
        const regions = [];
        const marks = [];
        if (kind === 'chi2') {
            const rawDf = read('dist-chi2-df');
            const df = Number.isFinite(rawDf) && rawDf > 0 ? rawDf : 4;
            distributionLabel = `χ²-distribution (df = ${df})`;
            density = x => chi2Pdf(x, df);
            maxX = Math.max(df + 4 * Math.sqrt(2 * df), 8);
            if (chi2Operation === 'inv') {
                const area = read('dist-chi2-area');
                if (area > 0 && area < 1) {
                    const val = inverseChi2Cdf(chi2InverseTail === 'left' ? area : 1 - area, df);
                    if (Number.isFinite(val)) {
                        maxX = Math.max(maxX, val * 1.25);
                        regions.push(chi2InverseTail === 'left' ? [0, val] : [val, maxX]);
                        marks.push({ value: val, label: `χ²* = ${fmt(val)}` });
                    }
                }
            } else if (chi2Tail === 'between') {
                const lo = Math.max(0, read('dist-chi2-lower'));
                const hi = Math.max(0, read('dist-chi2-upper'));
                if (Number.isFinite(lo) && Number.isFinite(hi) && lo <= hi) {
                    maxX = Math.max(maxX, hi * 1.25);
                    regions.push([lo, hi]);
                    marks.push({ value: lo, label: `a = ${fmt(lo)}` }, { value: hi, label: `b = ${fmt(hi)}` });
                }
            } else {
                const x = read('dist-chi2-x');
                if (Number.isFinite(x)) {
                    const cx = Math.max(0, x);
                    maxX = Math.max(maxX, cx * 1.25);
                    regions.push(chi2Tail === 'left' ? [0, cx] : [cx, maxX]);
                    marks.push({ value: cx, label: `x = ${fmt(cx)}` });
                }
            }
        } else {
            const rawD1 = read('dist-f-df1');
            const rawD2 = read('dist-f-df2');
            const df1 = Number.isFinite(rawD1) && rawD1 > 0 ? rawD1 : 3;
            const df2 = Number.isFinite(rawD2) && rawD2 > 0 ? rawD2 : 20;
            distributionLabel = `F-distribution (df₁ = ${df1}, df₂ = ${df2})`;
            density = x => fPdf(x, df1, df2);
            const q99 = inverseFCdf(0.99, df1, df2);
            maxX = Number.isFinite(q99) ? Math.min(Math.max(q99 * 1.15, 4), 200) : 8;
            if (fOperation === 'inv') {
                const area = read('dist-f-area');
                if (area > 0 && area < 1) {
                    const val = inverseFCdf(fInverseTail === 'left' ? area : 1 - area, df1, df2);
                    if (Number.isFinite(val)) {
                        maxX = Math.max(maxX, val * 1.25);
                        regions.push(fInverseTail === 'left' ? [0, val] : [val, maxX]);
                        marks.push({ value: val, label: `F* = ${fmt(val)}` });
                    }
                }
            } else if (fTail === 'between') {
                const lo = Math.max(0, read('dist-f-lower'));
                const hi = Math.max(0, read('dist-f-upper'));
                if (Number.isFinite(lo) && Number.isFinite(hi) && lo <= hi) {
                    maxX = Math.max(maxX, hi * 1.25);
                    regions.push([lo, hi]);
                    marks.push({ value: lo, label: `a = ${fmt(lo)}` }, { value: hi, label: `b = ${fmt(hi)}` });
                }
            } else {
                const x = read('dist-f-x');
                if (Number.isFinite(x)) {
                    const cx = Math.max(0, x);
                    maxX = Math.max(maxX, cx * 1.25);
                    regions.push(fTail === 'left' ? [0, cx] : [cx, maxX]);
                    marks.push({ value: cx, label: `x = ${fmt(cx)}` });
                }
            }
        }
        const left = 44, right = 596, baselineY = 188, curveHeight = 142;
        const mapX = v => left + (v / maxX) * (right - left);
        const samples = Array.from({ length: 181 }, (_, i) => (i / 180) * maxX);
        const ys = samples.map(v => {
            const d = density(v === 0 ? maxX * 0.004 : v);
            return Number.isFinite(d) ? d : 0;
        });
        const peak = Math.max(...ys.filter(Number.isFinite), 1e-9);
        const capPeak = Math.min(peak, (ys.slice().sort((a, b) => a - b)[Math.floor(ys.length * 0.96)] || peak) * 1.6);
        const scaleY = capPeak > 0 ? curveHeight / capPeak : 0;
        const mapY = v => {
            const d = density(v === 0 ? maxX * 0.004 : v);
            const clamped = Math.min(capPeak, Number.isFinite(d) ? d : 0);
            return baselineY - scaleY * clamped;
        };
        chart.appendChild(curveElement('text', { x: 320, y: 20, 'text-anchor': 'middle', class: 'dist-curve-title' }, distributionLabel));
        regions.forEach(([low, high]) => {
            const from = Math.max(0, low), to = Math.min(maxX, high);
            if (!(from < to)) return;
            const pts = Array.from({ length: 61 }, (_, i) => {
                const v = from + (to - from) * i / 60;
                return `L ${mapX(v)} ${mapY(v)}`;
            });
            chart.appendChild(curveElement('path', {
                d: `M ${mapX(from)} ${baselineY} ${pts.join(' ')} L ${mapX(to)} ${baselineY} Z`,
                fill: '#e5b842', opacity: '0.52'
            }));
        });
        const curve = samples.map((v, i) => `${i ? 'L' : 'M'} ${mapX(v)} ${mapY(v)}`).join(' ');
        chart.appendChild(curveElement('line', { x1: left, y1: baselineY, x2: right, y2: baselineY, stroke: '#64748b' }));
        chart.appendChild(curveElement('path', { d: curve, fill: 'none', stroke: '#1e4d3b', 'stroke-width': '3' }));
        chart.appendChild(curveElement('text', { x: left, y: baselineY + 20, 'text-anchor': 'middle' }, '0'));
        chart.appendChild(curveElement('text', { x: right, y: baselineY + 20, 'text-anchor': 'middle' }, fmt(maxX)));
        marks.forEach(m => {
            const clampedX = Math.max(0, Math.min(maxX, m.value));
            const xp = mapX(clampedX);
            chart.appendChild(curveElement('line', { x1: xp, y1: mapY(clampedX), x2: xp, y2: baselineY + 5, stroke: '#936037', 'stroke-dasharray': '4 3' }));
            chart.appendChild(curveElement('text', { x: Math.max(left + 26, Math.min(right - 26, xp)), y: baselineY + 36, 'text-anchor': 'middle' }, m.label));
        });
    }

    function drawCurve() {
        const wrap = $('dist-curve-wrap');
        const chart = $('dist-curve');
        if (!wrap || !chart) return;
        if (kind === 'chi2' || kind === 'f') {
            drawNonNegativeCurve(chart, wrap);
            return;
        }
        if (kind !== 'normal' && kind !== 't') {
            wrap.hidden = true;
            return;
        }
        wrap.hidden = false;
        chart.replaceChildren();
        const regions = [];
        const marks = [];
        let centerLabel = 'Center';
        let distributionLabel = 'Distribution';
        let density = value => Math.exp(-0.5 * value * value);
        let extent = 4;
        if (kind === 'normal') {
            distributionLabel = 'Normal distribution';
            const mu = read('dist-mu');
            const sigma = read('dist-sigma');
            centerLabel = Number.isFinite(mu) ? `μ = ${fmt(mu)}` : 'μ';
            const validScale = Number.isFinite(mu) && Number.isFinite(sigma) && sigma > 0;
            const addCutoff = (value, label) => {
                if (!Number.isFinite(value)) return;
                marks.push({ value, label });
                extent = Math.max(extent, Math.abs(value) + 0.5);
            };
            if (validScale && (normalMode === 'left' || normalMode === 'right')) {
                const x = read('dist-x');
                if (Number.isFinite(x)) {
                    const cutoff = (x - mu) / sigma;
                    regions.push(normalMode === 'left' ? [-Infinity, cutoff] : [cutoff, Infinity]);
                    addCutoff(cutoff, `x = ${fmt(x)}`);
                }
            } else if (validScale && normalMode === 'between') {
                const lower = read('dist-lower');
                const upper = read('dist-upper');
                if (Number.isFinite(lower) && Number.isFinite(upper) && lower <= upper) {
                    const lowZ = (lower - mu) / sigma;
                    const highZ = (upper - mu) / sigma;
                    regions.push([lowZ, highZ]);
                    addCutoff(lowZ, `x₁ = ${fmt(lower)}`);
                    addCutoff(highZ, `x₂ = ${fmt(upper)}`);
                }
            } else if (validScale && normalMode === 'inverse') {
                const area = read('dist-area');
                if (area > 0 && area < 1) {
                    if (normalInverseRegion === 'left' || normalInverseRegion === 'right') {
                        const z = invStandardNormal(normalInverseRegion === 'left' ? area : 1 - area);
                        const x = mu + z * sigma;
                        regions.push(normalInverseRegion === 'left' ? [-Infinity, z] : [z, Infinity]);
                        addCutoff(z, `x = ${fmt(x)}`);
                    } else {
                        const central = normalInverseRegion === 'between';
                        const z = invStandardNormal(central ? (1 + area) / 2 : 1 - area / 2);
                        const lower = -z, upper = z;
                        if (central) regions.push([lower, upper]);
                        else regions.push([-Infinity, lower], [upper, Infinity]);
                        addCutoff(lower, `x₁ = ${fmt(mu + lower * sigma)}`);
                        addCutoff(upper, `x₂ = ${fmt(mu + upper * sigma)}`);
                    }
                }
            }
        } else {
            distributionLabel = 't-distribution';
            const rawDf = read('dist-t-df');
            const df = Number.isFinite(rawDf) && rawDf > 0 ? Math.min(rawDf, 1000000) : 10;
            centerLabel = 't = 0';
            density = value => Math.exp(logGamma((df + 1) / 2) - logGamma(df / 2))
                / Math.sqrt(df * Math.PI) * (1 + value * value / df) ** (-(df + 1) / 2);
            const addCutoff = (value, label) => {
                if (!Number.isFinite(value)) return;
                marks.push({ value, label });
                extent = Math.max(extent, Math.abs(value) + 0.5);
            };
            if (tOperation === 'invT') {
                const area = read('dist-t-area');
                if (area > 0 && area < 1) {
                    const value = inverseTCdf(tInverseTail === 'left' ? area : 1 - area, df);
                    if (Number.isFinite(value)) {
                        regions.push(tInverseTail === 'left' ? [-Infinity, value] : [value, Infinity]);
                        addCutoff(value, `t* = ${fmt(value)}`);
                    }
                }
            } else if (tTail === 'between') {
                const lower = read('dist-t-lower');
                const upper = read('dist-t-upper');
                if (Number.isFinite(lower) && Number.isFinite(upper) && lower <= upper) {
                    regions.push([lower, upper]);
                    addCutoff(lower, `a = ${fmt(lower)}`);
                    addCutoff(upper, `b = ${fmt(upper)}`);
                }
            } else {
                const value = read('dist-t-x');
                if (Number.isFinite(value)) {
                    if (tTail === 'left') {
                        regions.push([-Infinity, value]);
                        addCutoff(value, `x = ${fmt(value)}`);
                    } else if (tTail === 'right') {
                        regions.push([value, Infinity]);
                        addCutoff(value, `x = ${fmt(value)}`);
                    } else {
                        const cutoff = Math.abs(value);
                        regions.push([-Infinity, -cutoff], [cutoff, Infinity]);
                        addCutoff(-cutoff, `−${fmt(cutoff)}`);
                        addCutoff(cutoff, fmt(cutoff));
                    }
                }
            }
        }
        extent = Math.min(kind === 'normal' ? 8 : 16, extent);
        const left = 44, right = 596, baselineY = 188, curveHeight = 142;
        const mapX = value => left + (value + extent) / (2 * extent) * (right - left);
        const peak = Math.max(...Array.from({ length: 161 }, (_, index) =>
            density(-extent + index * 2 * extent / 160)));
        const scaleY = peak > 0 ? curveHeight / peak : 0;
        const mapY = value => baselineY - scaleY * density(value);
        chart.appendChild(curveElement('text', { x: 320, y: 20, 'text-anchor': 'middle', class: 'dist-curve-title' }, distributionLabel));
        regions.forEach(([low, high]) => {
            const from = Math.max(-extent, low), to = Math.min(extent, high);
            if (!(from < to)) return;
            const curvePoints = Array.from({ length: 61 }, (_, index) => {
                const value = from + (to - from) * index / 60;
                return `L ${mapX(value)} ${mapY(value)}`;
            });
            chart.appendChild(curveElement('path', {
                d: `M ${mapX(from)} ${baselineY} L ${mapX(from)} ${mapY(from)} ` +
                    `${curvePoints.slice(1).join(' ')} L ${mapX(to)} ${baselineY} Z`,
                fill: '#e5b842', opacity: '0.52'
            }));
        });
        const curve = Array.from({ length: 181 }, (_, index) => {
            const value = -extent + index * 2 * extent / 180;
            return `${index ? 'L' : 'M'} ${mapX(value)} ${mapY(value)}`;
        }).join(' ');
        chart.appendChild(curveElement('line', { x1: left, y1: baselineY, x2: right, y2: baselineY, stroke: '#64748b' }));
        chart.appendChild(curveElement('path', {
            d: curve, fill: 'none', stroke: '#1e4d3b', 'stroke-width': '3'
        }));
        const centerX = mapX(0);
        chart.appendChild(curveElement('line', {
            x1: centerX, y1: baselineY, x2: centerX, y2: baselineY + 8, stroke: '#334155'
        }));
        const axisLabels = [{
            x: centerX,
            text: centerLabel,
        }];
        marks.forEach(mark => {
            const value = Math.max(-extent, Math.min(extent, mark.value));
            const x = Math.max(left, Math.min(right, mapX(value)));
            chart.appendChild(curveElement('line', {
                x1: x, y1: mapY(value),
                x2: x, y2: baselineY + 5, stroke: '#936037', 'stroke-dasharray': '4 3'
            }));
            axisLabels.push({ x, text: mark.label });
        });
        const labelRows = [baselineY + 20, baselineY + 36, baselineY + 52];
        const occupiedRows = labelRows.map(() => []);
        axisLabels.sort((a, b) => a.x - b.x);
        axisLabels.forEach(label => {
            const width = label.text.length * 7;
            const rowIndex = occupiedRows.findIndex(row => row.every(existing =>
                Math.abs(label.x - existing.x) >= (width + existing.width) / 2 + 6
            ));
            const row = rowIndex >= 0
                ? rowIndex
                : occupiedRows.reduce((best, current, index, all) =>
                    current.length < all[best].length ? index : best, 0);
            const x = Math.max(left + width / 2, Math.min(right - width / 2, label.x));
            chart.appendChild(curveElement('text', {
                x, y: labelRows[row], 'text-anchor': 'middle'
            }, label.text));
            occupiedRows[row].push({ x, width });
        });
    }

    function calculate() {
        const calculators = {
            discrete: calcDiscrete,
            binomial: calcBinomial,
            normal: calcNormal,
            geometric: calcGeometric,
            t: calcT,
            chi2: calcChi2,
            f: calcF,
        };
        const calculator = calculators[kind];
        if (!calculator) {
            fail('Select a supported distribution calculator.');
            drawCurve();
            return;
        }
        calculator();
        drawCurve();
    }

    function renderInputs() {
        const container = $('dist-inputs');
        const previousValues = {};
        const normalInputKeys = {
            'dist-mu': 'mu',
            'dist-sigma': 'sigma',
            'dist-x': 'x',
            'dist-lower': 'lower',
            'dist-upper': 'upper',
            'dist-area': 'area',
        };
        Object.entries(normalInputKeys).forEach(([id, key]) => {
            const input = $(id);
            if (input) normalValues[key] = input.value;
        });
        const tInputKeys = {
            'dist-t-df': 'df',
            'dist-t-area': 'area',
            'dist-t-x': 'x',
            'dist-t-lower': 'lower',
            'dist-t-upper': 'upper',
        };
        Object.entries(tInputKeys).forEach(([id, key]) => {
            const input = $(id);
            if (input) {
                previousValues[id] = input.value;
                tValues[key] = input.value;
            }
        });
        const chi2InputKeys = {
            'dist-chi2-df': 'df',
            'dist-chi2-x': 'x',
            'dist-chi2-lower': 'lower',
            'dist-chi2-upper': 'upper',
            'dist-chi2-area': 'area',
        };
        Object.entries(chi2InputKeys).forEach(([id, key]) => {
            const input = $(id);
            if (input) chi2Values[key] = input.value;
        });
        const fInputKeys = {
            'dist-f-df1': 'df1',
            'dist-f-df2': 'df2',
            'dist-f-x': 'x',
            'dist-f-lower': 'lower',
            'dist-f-upper': 'upper',
            'dist-f-area': 'area',
        };
        Object.entries(fInputKeys).forEach(([id, key]) => {
            const input = $(id);
            if (input) fValues[key] = input.value;
        });
        const binomialInputKeys = {
            'dist-n': 'n',
            'dist-p': 'p',
            'dist-k': 'k',
            'dist-a': 'a',
            'dist-b': 'b',
        };
        if ($('dist-n')) {
            Object.entries(binomialInputKeys).forEach(([id, key]) => {
                const input = $(id);
                if (input) binomialValues[key] = input.value;
            });
        } else if ($('dist-geom-mode')) {
            const geometricInputKeys = {
                'dist-p': 'p',
                'dist-k': 'k',
                'dist-a': 'a',
                'dist-b': 'b',
            };
            Object.entries(geometricInputKeys).forEach(([id, key]) => {
                const input = $(id);
                if (input) geometricValues[key] = input.value;
            });
        }
        const previousNormalValue = id => normalValues[normalInputKeys[id]];
        const previousValue = id => previousValues[id] ?? tValues[tInputKeys[id]];
        container.replaceChildren();
        if (kind === 'discrete') {
            renderDiscrete(container);
        } else if (kind === 'binomial') {
            const modeSelect = selectField('dist-binom-mode', 'Probability', [
                ['exact', 'Exact: P(X = k)  (binompdf)'],
                ['at_most', 'At most: P(X ≤ k)  (binomcdf)'],
                ['less', 'Fewer than: P(X < k)'],
                ['at_least', 'At least: P(X ≥ k)'],
                ['greater', 'More than: P(X > k)'],
                ['between', 'Between: P(a ≤ X ≤ b)'],
            ], binomialMode, value => {
                binomialMode = value;
                renderInputs();
            });
            const help = document.createElement('p');
            help.id = 'dist-binomial-help';
            help.className = 'dist-help';
            help.textContent = binomialMode === 'between'
                ? 'Both endpoints are inclusive: P(a ≤ X ≤ b) counts successes from a through b out of n trials.'
                : 'X counts successes in n trials (whole number from 0 to n).';
            const extra = binomialMode === 'between'
                ? [
                    ['dist-a', 'Min successes (a)', binomialValues.a, {
                        placeholder: '0 to n',
                        title: 'Minimum number of successes (inclusive, 0 to n)',
                        ariaDescribedBy: 'dist-binomial-help',
                    }],
                    ['dist-b', 'Max successes (b)', binomialValues.b, {
                        placeholder: '0 to n',
                        title: 'Maximum number of successes (inclusive, 0 to n)',
                        ariaDescribedBy: 'dist-binomial-help',
                    }],
                ]
                : [
                    ['dist-k', 'Successes (k)', binomialValues.k, {
                        placeholder: '0 to n',
                        title: 'Number of successes out of n trials (whole number from 0 to n)',
                        ariaDescribedBy: 'dist-binomial-help',
                    }],
                ];
            container.append(
                modeSelect,
                fields([
                    ['dist-n', 'Trials (n)', binomialValues.n, { placeholder: 'e.g. 10' }],
                    ['dist-p', 'Success prob. (p)', binomialValues.p, { placeholder: '0 to 1' }],
                    ...extra,
                ]),
                help
            );
        } else if (kind === 'normal') {
            const select = document.createElement('select');
            select.id = 'dist-normal-mode';
            [['left', 'Left tail: P(X ≤ x)'], ['right', 'Right tail: P(X ≥ x)'],
                ['between', 'Between: P(a ≤ X ≤ b)'], ['inverse', 'invNorm (cutoff value(s))']].forEach(([value, label]) => {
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
            let inverseRegionSelect = null;
            if (normalMode === 'inverse') {
                inverseRegionSelect = selectField('dist-invnorm-region', 'Area region', [
                    ['left', 'Area to the left → cutoff x'],
                    ['right', 'Area to the right → cutoff x'],
                    ['between', 'Central area between symmetric cutoffs'],
                    ['tails', 'Combined outer-tail area'],
                ], normalInverseRegion, value => {
                    normalInverseRegion = value;
                    renderInputs();
                });
            }
            const extra = {
                left: [['dist-x', 'Cutoff (x)', previousNormalValue('dist-x') || '1']],
                right: [['dist-x', 'Cutoff (x)', previousNormalValue('dist-x') || '1']],
                between: [
                    ['dist-lower', 'Lower bound (a)', previousNormalValue('dist-lower') || '-1'],
                    ['dist-upper', 'Upper bound (b)', previousNormalValue('dist-upper') || '1']
                ],
                inverse: [['dist-area', ({
                    left: 'Area to the left (0 < area < 1)',
                    right: 'Area to the right (0 < area < 1)',
                    between: 'Central area (0 < area < 1)',
                    tails: 'Combined area in both tails (0 < area < 1)',
                })[normalInverseRegion], previousNormalValue('dist-area') || '0.95']],
            }[normalMode];
            container.append(select);
            if (inverseRegionSelect) container.appendChild(inverseRegionSelect);
            container.appendChild(fields([
                ['dist-mu', 'Mean (μ)', previousNormalValue('dist-mu') || '0'],
                ['dist-sigma', 'Std. dev. (σ)', previousNormalValue('dist-sigma') || '1'],
                ...extra
            ]));
        } else if (kind === 't') {
            const operation = selectField('dist-t-operation', 'Operation', [
                ['tcdf', 'tcdf (probability)'],
                ['invT', 'invT (critical value)'],
            ], tOperation, value => {
                tOperation = value;
                renderInputs();
            });
            if (tOperation === 'invT') {
                const tail = selectField('dist-t-inv-tail', 'Tail', [
                    ['left', 'Left tail (area to the left)'],
                    ['right', 'Right tail (area to the right)'],
                ], tInverseTail, value => {
                    tInverseTail = value;
                    renderInputs();
                });
                container.append(
                    operation,
                    tail,
                    fields([
                        ['dist-t-df', 'Degrees of freedom (df)', previousValue('dist-t-df') ?? '10'],
                        ['dist-t-area', 'Area in selected tail (0 < area < 1)', previousValue('dist-t-area') ?? '0.95'],
                    ])
                );
            } else {
                const tail = selectField('dist-t-tail', 'Probability', [
                    ['left', 'Left tail: P(T ≤ x)'],
                    ['right', 'Right tail: P(T ≥ x)'],
                    ['between', 'Between: P(a ≤ T ≤ b)'],
                    ['two', 'Two-tail: P(|T| ≥ |x|)'],
                ], tTail, value => {
                    tTail = value;
                    renderInputs();
                });
                const defs = tTail === 'between'
                    ? [
                        ['dist-t-df', 'Degrees of freedom (df)', previousValue('dist-t-df') ?? '10'],
                        ['dist-t-lower', 'Lower bound (a)', previousValue('dist-t-lower') ?? '-1'],
                        ['dist-t-upper', 'Upper bound (b)', previousValue('dist-t-upper') ?? '1'],
                    ]
                    : [
                        ['dist-t-df', 'Degrees of freedom (df)', previousValue('dist-t-df') ?? '10'],
                        ['dist-t-x', 't-value (x)', previousValue('dist-t-x') ?? '1'],
                    ];
                container.append(operation, tail, fields(defs));
            }
        } else if (kind === 'chi2') {
            const op = selectField('dist-chi2-operation', 'Operation', [
                ['cdf', 'χ²cdf (probability)'],
                ['inv', 'invχ² (critical value)'],
            ], chi2Operation, value => {
                chi2Operation = value;
                renderInputs();
            });
            if (chi2Operation === 'inv') {
                const tail = selectField('dist-chi2-inv-tail', 'Tail', [
                    ['right', 'Right tail (upper α)'],
                    ['left', 'Left tail (area to the left)'],
                ], chi2InverseTail, value => {
                    chi2InverseTail = value;
                    renderInputs();
                });
                container.append(op, tail, fields([
                    ['dist-chi2-df', 'Degrees of freedom (df)', chi2Values.df],
                    ['dist-chi2-area', 'Area in selected tail (0 < area < 1)', chi2Values.area],
                ]));
            } else {
                const tail = selectField('dist-chi2-tail', 'Probability', [
                    ['right', 'Right tail: P(χ² ≥ x)'],
                    ['left', 'Left tail: P(χ² ≤ x)'],
                    ['between', 'Between: P(a ≤ χ² ≤ b)'],
                ], chi2Tail, value => {
                    chi2Tail = value;
                    renderInputs();
                });
                const defs = chi2Tail === 'between'
                    ? [
                        ['dist-chi2-df', 'Degrees of freedom (df)', chi2Values.df],
                        ['dist-chi2-lower', 'Lower bound (a)', chi2Values.lower],
                        ['dist-chi2-upper', 'Upper bound (b)', chi2Values.upper],
                    ]
                    : [
                        ['dist-chi2-df', 'Degrees of freedom (df)', chi2Values.df],
                        ['dist-chi2-x', 'χ² value (x)', chi2Values.x],
                    ];
                container.append(op, tail, fields(defs));
            }
        } else if (kind === 'f') {
            const op = selectField('dist-f-operation', 'Operation', [
                ['cdf', 'Fcdf (probability)'],
                ['inv', 'invF (critical value)'],
            ], fOperation, value => {
                fOperation = value;
                renderInputs();
            });
            if (fOperation === 'inv') {
                const tail = selectField('dist-f-inv-tail', 'Tail', [
                    ['right', 'Right tail (upper α)'],
                    ['left', 'Left tail (area to the left)'],
                ], fInverseTail, value => {
                    fInverseTail = value;
                    renderInputs();
                });
                container.append(op, tail, fields([
                    ['dist-f-df1', 'Numerator df (df₁)', fValues.df1],
                    ['dist-f-df2', 'Denominator df (df₂)', fValues.df2],
                    ['dist-f-area', 'Area in selected tail (0 < area < 1)', fValues.area],
                ]));
            } else {
                const tail = selectField('dist-f-tail', 'Probability', [
                    ['right', 'Right tail: P(F ≥ x)'],
                    ['left', 'Left tail: P(F ≤ x)'],
                    ['between', 'Between: P(a ≤ F ≤ b)'],
                ], fTail, value => {
                    fTail = value;
                    renderInputs();
                });
                const defs = fTail === 'between'
                    ? [
                        ['dist-f-df1', 'Numerator df (df₁)', fValues.df1],
                        ['dist-f-df2', 'Denominator df (df₂)', fValues.df2],
                        ['dist-f-lower', 'Lower bound (a)', fValues.lower],
                        ['dist-f-upper', 'Upper bound (b)', fValues.upper],
                    ]
                    : [
                        ['dist-f-df1', 'Numerator df (df₁)', fValues.df1],
                        ['dist-f-df2', 'Denominator df (df₂)', fValues.df2],
                        ['dist-f-x', 'F value (x)', fValues.x],
                    ];
                container.append(op, tail, fields(defs));
            }
        } else if (kind === 'geometric') {
            const modeSelect = selectField('dist-geom-mode', 'Probability', [
                ['exact', 'Exact: P(X = k)  (geometpdf)'],
                ['at_most', 'At most: P(X ≤ k)  (geometcdf)'],
                ['less', 'Fewer than: P(X < k)'],
                ['at_least', 'At least: P(X ≥ k)'],
                ['greater', 'More than: P(X > k)'],
                ['between', 'Between: P(a ≤ X ≤ b)'],
            ], geometricMode, value => {
                geometricMode = value;
                renderInputs();
            });
            const help = document.createElement('p');
            help.id = 'dist-geometric-help';
            help.className = 'dist-help';
            help.textContent = geometricMode === 'between'
                ? 'Both endpoints are inclusive: P(a ≤ X ≤ b) is the probability the first success occurs on trial a through b (a, b ≥ 1).'
                : 'X counts the trial of the first success (whole number ≥ 1).';
            const extra = geometricMode === 'between'
                ? [
                    ['dist-a', 'Min trial (a)', geometricValues.a, {
                        placeholder: '1 or more',
                        title: 'Minimum trial number of first success (inclusive, ≥ 1)',
                        ariaDescribedBy: 'dist-geometric-help',
                    }],
                    ['dist-b', 'Max trial (b)', geometricValues.b, {
                        placeholder: '≥ a',
                        title: 'Maximum trial number of first success (inclusive, ≥ a)',
                        ariaDescribedBy: 'dist-geometric-help',
                    }],
                ]
                : [
                    ['dist-k', 'Trial (k)', geometricValues.k, {
                        placeholder: '1, 2, 3, ...',
                        title: 'Trial number of the first success (whole number ≥ 1)',
                        ariaDescribedBy: 'dist-geometric-help',
                    }],
                ];
            container.append(
                modeSelect,
                fields([
                    ['dist-p', 'Success prob. (p)', geometricValues.p, { placeholder: '0 to 1' }],
                    ...extra,
                ]),
                help
            );
        } else {
            fail('Select a supported distribution calculator.');
        }
        calculate();
    }

    document.addEventListener('DOMContentLoaded', () => {
        const select = $('dist-kind');
        if (!select) return;
        kind = select.value;
        select.addEventListener('change', () => {
            kind = select.value;
            renderInputs();
        });
        renderInputs();
    });
})();
