const ASSESSMENT_ID = window.ASSESSMENT_ID;
const SUPABASE_URL = window.SUPABASE_URL;
const SUPABASE_KEY = window.SUPABASE_KEY;

let currentSession = null;
let currentPayload = null;
let currentVersionSeed = null;
let formCounter = 0;

function escapeHtml(text) {
    const div = document.createElement('div');
    div.textContent = text == null ? '' : String(text);
    return div.innerHTML;
}

function getAuthHeaders() {
    return {
        'Content-Type': 'application/json',
        'Authorization': `Bearer ${currentSession?.access_token || ''}`
    };
}

function showPrintError(message) {
    const container = document.getElementById('print-questions-container');
    if (!container) return;
    container.innerHTML = `<div class="print-error" role="alert">${escapeHtml(message)}</div>`;
}

function normalPdf(z) {
    return Math.exp(-0.5 * z * z) / Math.sqrt(2 * Math.PI);
}

function buildNormalCurveSvg(plotData, showKey) {
    const W = 420;
    const H = 135;
    const padL = 24;
    const padR = 24;
    const padT = 14;
    const baseY = 104;
    const xMin = -3.4;
    const xMax = 3.4;
    const sx = z => padL + ((z - xMin) / (xMax - xMin)) * (W - padL - padR);
    const sy = y => baseY - (y / 0.42) * (baseY - padT);

    const curvePts = [];
    for (let z = xMin; z <= xMax + 0.001; z += 0.1) {
        curvePts.push(`${sx(z).toFixed(1)},${sy(normalPdf(z)).toFixed(1)}`);
    }

    let shadePath = '';
    const shadeRange = (a, b) => {
        const lo = Math.max(xMin, a);
        const hi = Math.min(xMax, b);
        if (hi <= lo) return '';
        const pts = [`M ${sx(lo).toFixed(1)} ${baseY}`];
        for (let z = lo; z <= hi + 0.001; z += 0.08) {
            pts.push(`L ${sx(z).toFixed(1)} ${sy(normalPdf(z)).toFixed(1)}`);
        }
        pts.push(`L ${sx(hi).toFixed(1)} ${baseY} Z`);
        return pts.join(' ');
    };

    if (showKey && plotData) {
        if (plotData.type === 'between' && Number.isFinite(Number(plotData.z1)) && Number.isFinite(Number(plotData.z2))) {
            shadePath = shadeRange(Number(plotData.z1), Number(plotData.z2));
        } else if (plotData.type === 'left_tail' && Number.isFinite(Number(plotData.z))) {
            shadePath = shadeRange(xMin, Number(plotData.z));
        } else if (plotData.type === 'right_tail' && Number.isFinite(Number(plotData.z))) {
            shadePath = shadeRange(Number(plotData.z), xMax);
        } else if (plotData.type === 'inverse' && Number.isFinite(Number(plotData.z))) {
            shadePath = plotData.is_top
                ? shadeRange(Number(plotData.z), xMax)
                : shadeRange(xMin, Number(plotData.z));
        }
    }

    const mu = Number(plotData?.mu);
    const sigma = Number(plotData?.sigma);
    const ticks = [-3, -2, -1, 0, 1, 2, 3].map(z => {
        const px = sx(z).toFixed(1);
        const label = Number.isFinite(mu) && Number.isFinite(sigma)
            ? (mu + z * sigma).toFixed(sigma < 1 ? 2 : 1)
            : String(z);
        return `<line x1="${px}" y1="${baseY}" x2="${px}" y2="${baseY + 4}" stroke="#334155" stroke-width="1"/>`
            + `<text x="${px}" y="${baseY + 17}" font-size="9.5" text-anchor="middle" fill="#334155">${escapeHtml(label)}</text>`;
    }).join('');

    return `<svg viewBox="0 0 ${W} ${H}" width="390" height="126" role="img" aria-label="Normal distribution curve" style="max-width:100%;height:auto;">`
        + (shadePath ? `<path d="${shadePath}" fill="rgba(217, 119, 6, 0.28)" stroke="none"/>` : '')
        + `<line x1="${padL}" y1="${baseY}" x2="${W - padR}" y2="${baseY}" stroke="#0f172a" stroke-width="1.4"/>`
        + `<polyline fill="none" stroke="#0f172a" stroke-width="1.8" points="${curvePts.join(' ')}"/>`
        + ticks
        + `</svg>`;
}

function buildVennSvg(vennData, showKey) {
    const labelA = vennData?.label_a || vennData?.event_a || 'A';
    const labelB = vennData?.label_b || vennData?.event_b || 'B';
    const regions = vennData?.regions || vennData || {};
    const val = key => (showKey && regions[key] !== undefined && regions[key] !== null ? String(regions[key]) : '______');

    return `<svg viewBox="0 0 360 175" width="330" height="160" role="img" aria-label="Venn diagram" style="max-width:100%;height:auto;">`
        + `<rect x="8" y="8" width="344" height="159" rx="6" fill="#ffffff" stroke="#0f172a" stroke-width="1.5"/>`
        + `<circle cx="145" cy="92" r="56" fill="rgba(59, 130, 246, 0.08)" stroke="#0f172a" stroke-width="1.5"/>`
        + `<circle cx="215" cy="92" r="56" fill="rgba(16, 185, 129, 0.08)" stroke="#0f172a" stroke-width="1.5"/>`
        + `<text x="115" y="29" font-size="11" font-weight="700" text-anchor="middle" fill="#0f172a">${escapeHtml(labelA)}</text>`
        + `<text x="245" y="29" font-size="11" font-weight="700" text-anchor="middle" fill="#0f172a">${escapeHtml(labelB)}</text>`
        + `<text x="118" y="96" font-size="10.5" text-anchor="middle" fill="#334155">${escapeHtml(val('p_a_only'))}</text>`
        + `<text x="180" y="96" font-size="10.5" text-anchor="middle" fill="#334155">${escapeHtml(val('p_both'))}</text>`
        + `<text x="242" y="96" font-size="10.5" text-anchor="middle" fill="#334155">${escapeHtml(val('p_b_only'))}</text>`
        + `<text x="308" y="152" font-size="10.5" text-anchor="middle" fill="#334155">${escapeHtml(val('p_neither'))}</text>`
        + `</svg>`;
}

function renderPrintableSheet() {
    if (!currentPayload) return;
    const showWorkspace = document.getElementById('print-toggle-workspace')?.checked !== false;
    const showKey = Boolean(document.getElementById('print-toggle-key')?.checked);
    const showSolutions = Boolean(document.getElementById('print-toggle-solutions')?.checked);
    const formLabel = (document.getElementById('print-form-label')?.value || 'Form A').trim() || 'Form A';

    const banner = document.getElementById('print-key-banner');
    if (banner) {
        banner.style.display = showKey || showSolutions ? 'block' : 'none';
        banner.textContent = showKey && showSolutions
            ? 'Teacher Answer Key & Worked Solutions'
            : showKey
                ? 'Teacher Answer Key'
                : 'Teacher Worked Solutions';
    }

    const studentLines = document.getElementById('print-student-lines');
    if (studentLines) studentLines.style.display = showKey || showSolutions ? 'none' : 'grid';

    const titleEl = document.getElementById('print-title');
    if (titleEl) titleEl.textContent = `${currentPayload.title || 'Assessment'} (${formLabel})`;

    const metaLeft = document.getElementById('print-meta-left');
    if (metaLeft) {
        const typeLabel = currentPayload.type === 'test'
            ? 'Assessment'
            : currentPayload.type === 'test_correction'
                ? 'Test Corrections'
                : 'Assignment';
        const timePart = currentPayload.time_limit_minutes ? ` • Time Limit: ${currentPayload.time_limit_minutes} min` : '';
        metaLeft.textContent = `${typeLabel} • ${currentPayload.question_count || 0} Questions${timePart}`;
    }

    const metaRight = document.getElementById('print-meta-right');
    if (metaRight) {
        const duePart = currentPayload.due_date ? `Due: ${new Date(currentPayload.due_date).toLocaleDateString()} • ` : '';
        metaRight.textContent = `${duePart}Version Seed: ${currentPayload.version_seed}`;
    }

    document.title = `${currentPayload.title || 'Assessment'} — ${formLabel}${showKey ? ' (KEY)' : ''}`;

    const container = document.getElementById('print-questions-container');
    if (!container) return;
    container.replaceChildren();

    const questions = Array.isArray(currentPayload.questions) ? currentPayload.questions : [];
    if (!questions.length) {
        container.innerHTML = '<p style="color:#64748b;">No questions configured for this assessment.</p>';
        return;
    }

    questions.forEach(q => {
        const block = document.createElement('section');
        block.className = 'print-question';

        const head = document.createElement('div');
        head.className = 'print-q-head';
        const qTitle = document.createElement('div');
        qTitle.className = 'print-q-title';
        qTitle.textContent = `${q.q_num}. ${q.title || q.topic || 'Question'}`;
        const qMeta = document.createElement('div');
        qMeta.className = 'print-q-meta';
        const diffLabel = q.reading_difficulty ? q.reading_difficulty.charAt(0).toUpperCase() + q.reading_difficulty.slice(1) : '';
        qMeta.textContent = diffLabel;
        head.append(qTitle, qMeta);
        block.appendChild(head);

        if (q.prompt) {
            const promptEl = document.createElement('div');
            promptEl.className = 'print-q-prompt';
            promptEl.innerHTML = q.prompt;
            block.appendChild(promptEl);
        }

        if (q.table_data && Array.isArray(q.table_data.headers) && Array.isArray(q.table_data.rows)) {
            const tbl = document.createElement('table');
            tbl.className = 'print-table';
            const thead = document.createElement('thead');
            const hRow = document.createElement('tr');
            q.table_data.headers.forEach(h => {
                const th = document.createElement('th');
                th.textContent = String(h);
                hRow.appendChild(th);
            });
            thead.appendChild(hRow);
            tbl.appendChild(thead);
            const tbody = document.createElement('tbody');
            q.table_data.rows.forEach(r => {
                const tr = document.createElement('tr');
                (Array.isArray(r) ? r : [r]).forEach(cellVal => {
                    const td = document.createElement('td');
                    td.textContent = String(cellVal);
                    tr.appendChild(td);
                });
                tbody.appendChild(tr);
            });
            tbl.appendChild(tbody);
            block.appendChild(tbl);
        }

        if (q.plot_data) {
            const vis = document.createElement('div');
            vis.className = 'print-visual';
            vis.innerHTML = buildNormalCurveSvg(q.plot_data, showKey);
            block.appendChild(vis);
        }

        if (q.venn_diagram) {
            const vis = document.createElement('div');
            vis.className = 'print-visual';
            vis.innerHTML = buildVennSvg(q.venn_diagram, showKey);
            block.appendChild(vis);
        }

        if (Array.isArray(q.options) && q.options.length > 0 && !(Array.isArray(q.steps) && q.steps.length)) {
            const optList = document.createElement('ol');
            optList.type = 'A';
            optList.className = 'print-options';
            q.options.forEach(opt => {
                const li = document.createElement('li');
                li.textContent = String(opt.label ?? opt.value ?? '');
                optList.appendChild(li);
            });
            block.appendChild(optList);
        }

        if (Array.isArray(q.steps) && q.steps.length > 0) {
            q.steps.forEach(s => {
                const stepEl = document.createElement('div');
                stepEl.className = 'print-step';
                const lbl = document.createElement('div');
                lbl.innerHTML = `<strong>${escapeHtml(`Part ${s.step_num}:`)}</strong> ${escapeHtml(s.label || '')}`;
                stepEl.appendChild(lbl);

                if (Array.isArray(s.options) && s.options.length > 0) {
                    const optsLine = document.createElement('div');
                    optsLine.style.cssText = 'font-size:0.84rem;color:#334155;margin:4px 0 0 12px;';
                    optsLine.textContent = s.options.map(o => `[ ] ${o.label ?? o.value}`).join('    ');
                    stepEl.appendChild(optsLine);
                }

                if (showWorkspace) {
                    const isFrqStep = s.input_type === 'frq' || s.input_type === 'textarea';
                    const ws = document.createElement('div');
                    ws.className = `print-workspace-box${isFrqStep ? ' print-workspace-frq' : ''}`;
                    ws.textContent = isFrqStep ? 'Write your response here' : 'Show work / answer';
                    stepEl.appendChild(ws);
                } else {
                    const line = document.createElement('div');
                    line.className = 'print-answer-line';
                    line.textContent = 'Answer: ___________________________';
                    stepEl.appendChild(line);
                }

                if (showKey && Array.isArray(s.expected) && s.expected.length > 0) {
                    const keyBox = document.createElement('div');
                    keyBox.className = 'print-key-box';
                    keyBox.textContent = `Key: ${s.expected.join(' | ')}`;
                    stepEl.appendChild(keyBox);
                }
                block.appendChild(stepEl);
            });
        } else {
            const isFrq = q.problem_mode === 'full_frq' || q.input_type === 'frq';
            if (showWorkspace) {
                const ws = document.createElement('div');
                ws.className = `print-workspace-box${isFrq ? ' print-workspace-frq' : ''}`;
                ws.textContent = isFrq ? 'Write your full State / Plan / Do / Conclude response here' : 'Show your work here';
                block.appendChild(ws);
            }
            const ansLine = document.createElement('div');
            ansLine.className = 'print-answer-line';
            ansLine.textContent = `${q.input_label || 'Answer:'} ___________________________`;
            if (!isFrq) block.appendChild(ansLine);

            if (showKey && q.expected_answer) {
                const keyBox = document.createElement('div');
                keyBox.className = 'print-key-box';
                keyBox.textContent = `Key:\n${q.expected_answer}`;
                block.appendChild(keyBox);
            }
        }

        if (showSolutions && q.solution) {
            const solBox = document.createElement('div');
            solBox.className = 'print-solution-box';
            solBox.innerHTML = `<strong>Worked Solution:</strong><div style="margin-top:4px;">${q.solution}</div>`;
            block.appendChild(solBox);
        }

        container.appendChild(block);
    });

    if (window.renderMathInElement) {
        window.renderMathInElement(container, {
            delimiters: [
                { left: '$$', right: '$$', display: true },
                { left: '\\[', right: '\\]', display: true },
                { left: '\\(', right: '\\)', display: false },
                { left: '$', right: '$', display: false }
            ],
            throwOnError: false
        });
    }
}

async function fetchPrintable(versionSeed = null) {
    const query = versionSeed ? `?version_seed=${encodeURIComponent(versionSeed)}` : '';
    const res = await fetch(
        `/api/teacher/assessments/${encodeURIComponent(ASSESSMENT_ID)}/printable${query}`,
        { headers: getAuthHeaders() }
    );
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
        throw new Error(data.detail || `Could not load printable assessment (${res.status}).`);
    }
    currentPayload = data;
    currentVersionSeed = data.version_seed;
    renderPrintableSheet();
}

function nextFormLabel() {
    formCounter += 1;
    const letter = String.fromCharCode(65 + (formCounter % 26));
    const input = document.getElementById('print-form-label');
    if (input) input.value = `Form ${letter}`;
}

async function initPrintPage() {
    const params = new URLSearchParams(window.location.search);
    const seedParam = params.get('version_seed');
    if (seedParam && /^\d+$/.test(seedParam)) {
        currentVersionSeed = Number(seedParam);
    }

    ['print-toggle-workspace', 'print-toggle-key', 'print-toggle-solutions'].forEach(id => {
        document.getElementById(id)?.addEventListener('change', renderPrintableSheet);
    });
    document.getElementById('print-form-label')?.addEventListener('input', renderPrintableSheet);
    document.getElementById('print-now-btn')?.addEventListener('click', () => window.print());
    document.getElementById('print-reroll-btn')?.addEventListener('click', async () => {
        const nextSeed = Math.floor(100000000 + Math.random() * 899999999);
        nextFormLabel();
        const url = new URL(window.location.href);
        url.searchParams.set('version_seed', String(nextSeed));
        window.history.replaceState({}, '', url.toString());
        try {
            await fetchPrintable(nextSeed);
        } catch (err) {
            showPrintError(err.message || 'Could not generate a new version.');
        }
    });

    if (!window.supabase || !SUPABASE_URL || !SUPABASE_KEY) {
        showPrintError('Supabase configuration is missing.');
        return;
    }
    const client = window.supabase.createClient(SUPABASE_URL, SUPABASE_KEY);
    const { data, error } = await client.auth.getSession();
    if (error || !data?.session) {
        const next = encodeURIComponent(window.location.pathname + window.location.search);
        window.location.href = `/login?next=${next}`;
        return;
    }
    currentSession = data.session;
    await fetchPrintable(currentVersionSeed);
}

window.addEventListener('load', () => {
    initPrintPage().catch(error => {
        console.error('Could not load printable worksheet:', error);
        showPrintError(error.message || 'Could not load printable assessment.');
    });
});
