/* Shared Teacher-Created Questions Bank API client & authoring editor modal. */
(function () {
    const TYPE_META = {
        numeric: { label: 'Numeric', badge: 'cq-badge-numeric' },
        multiple_choice: { label: 'Multiple Choice', badge: 'cq-badge-mc' },
        multi_step: { label: 'Multi-Step', badge: 'cq-badge-multistep' },
        free_response: { label: 'Free Response', badge: 'cq-badge-frq' },
    };

    const CATEGORY_SUGGESTIONS = [
        'Teacher Created',
        'Exploring One-Variable Data',
        'Exploring Two-Variable Data',
        'Collecting Data',
        'Probability & Random Variables',
        'Sampling Distributions',
        'Confidence Intervals (Proportions)',
        'Confidence Intervals (Means)',
        'Hypothesis Testing (Proportions)',
        'Hypothesis Testing (Means)',
        'Chi-Square Inference',
        'Linear Regression Inference',
    ];

    function typeLabel(qType) {
        return TYPE_META[qType]?.label || qType || 'Custom';
    }

    function typeBadgeClass(qType) {
        return TYPE_META[qType]?.badge || 'cq-badge-numeric';
    }

    function hasDynamicVariables(question) {
        return Array.isArray(question?.definition?.variables) && question.definition.variables.length > 0;
    }

    async function apiJson(url, options = {}) {
        const res = await fetch(url, options);
        const data = await res.json().catch(() => ({}));
        if (!res.ok) {
            const err = new Error(data.detail || `Request failed (${res.status}).`);
            err.status = res.status;
            err.data = data;
            throw err;
        }
        return data;
    }

    const CustomQuestionBank = {
        typeLabel,
        typeBadgeClass,
        hasDynamicVariables,
        async list(getAuthHeaders, includeArchived = false) {
            return apiJson(`/api/teacher/custom-questions?include_archived=${includeArchived ? 'true' : 'false'}`, {
                headers: getAuthHeaders(),
            });
        },
        async get(id, getAuthHeaders) {
            const data = await apiJson(`/api/teacher/custom-questions/${encodeURIComponent(id)}`, {
                headers: getAuthHeaders(),
            });
            return data.question;
        },
        async create(payload, getAuthHeaders) {
            const data = await apiJson('/api/teacher/custom-questions', {
                method: 'POST',
                headers: { ...getAuthHeaders(), 'Content-Type': 'application/json' },
                body: JSON.stringify(payload),
            });
            return data.question;
        },
        async update(id, payload, getAuthHeaders) {
            const data = await apiJson(`/api/teacher/custom-questions/${encodeURIComponent(id)}`, {
                method: 'PUT',
                headers: { ...getAuthHeaders(), 'Content-Type': 'application/json' },
                body: JSON.stringify(payload),
            });
            return data.question;
        },
        async duplicate(id, getAuthHeaders) {
            const data = await apiJson(`/api/teacher/custom-questions/${encodeURIComponent(id)}/duplicate`, {
                method: 'POST',
                headers: getAuthHeaders(),
            });
            return data.question;
        },
        async setArchived(id, isArchived, getAuthHeaders) {
            const data = await apiJson(`/api/teacher/custom-questions/${encodeURIComponent(id)}/archive`, {
                method: 'PATCH',
                headers: { ...getAuthHeaders(), 'Content-Type': 'application/json' },
                body: JSON.stringify({ is_archived: Boolean(isArchived) }),
            });
            return data.question;
        },
        async remove(id, getAuthHeaders) {
            return apiJson(`/api/teacher/custom-questions/${encodeURIComponent(id)}`, {
                method: 'DELETE',
                headers: getAuthHeaders(),
            });
        },
        async previewDraft(payload, getAuthHeaders) {
            return apiJson('/api/teacher/custom-questions/preview-draft', {
                method: 'POST',
                headers: { ...getAuthHeaders(), 'Content-Type': 'application/json' },
                body: JSON.stringify(payload),
            });
        },
        async importQuestions(questions, getAuthHeaders) {
            return apiJson('/api/teacher/custom-questions/import', {
                method: 'POST',
                headers: { ...getAuthHeaders(), 'Content-Type': 'application/json' },
                body: JSON.stringify({ questions }),
            });
        },
    };

    const STARTER_TEMPLATES = [
        {
            id: 'param_prop',
            label: '🎲 Parameterized Sample Proportion',
            title: 'Sample Proportion Practice',
            category: 'Confidence Intervals (Proportions)',
            question_type: 'numeric',
            definition: {
                prompt: 'In a random sample of \\(n = {{n}}\\) students, \\(x = {{x}}\\) reported getting at least 8 hours of sleep. Compute the sample proportion \\(\\hat{p}\\). Round to four decimal places.',
                variables: [
                    { name: 'n', kind: 'choice', choices: [80, 100, 120, 150] },
                    { name: 'x', kind: 'int', min: 24, max: 60, step: 2 },
                ],
                expected: '{{x / n}}',
                tolerance: 0.002,
                input_label: 'Sample proportion (p̂):',
                input_mode: 'number',
                hint: 'Divide successes (x) by the sample size (n).',
                solution: 'Compute \\(\\hat{p} = \\frac{{{x}}}{{{n}}} = {{round(x / n, 4)}}\\).',
            },
        },
        {
            id: 'concept_mc',
            label: '☑️ Conceptual Multiple Choice',
            title: 'Interpreting a P-Value',
            category: 'Hypothesis Testing (Proportions)',
            question_type: 'multiple_choice',
            definition: {
                prompt: 'A hypothesis test yields a p-value of 0.023 at \\(\\alpha = 0.05\\). Which interpretation is correct?',
                input_label: 'Select the best interpretation:',
                options: [
                    'Assuming the null hypothesis is true, there is a 2.3% chance of observing a sample statistic at least as extreme as the one obtained.',
                    'There is a 2.3% probability that the null hypothesis is true.',
                    'There is a 97.7% probability that the alternative hypothesis is true.',
                    'The sample proportion is 2.3% lower than the claimed value.',
                ],
                correct_index: 0,
                shuffle_options: true,
                hint: 'A p-value always conditions on the null hypothesis being true.',
                solution: 'A p-value measures how likely the observed result (or more extreme) would be if \\(H_0\\) were true.',
            },
        },
        {
            id: 'multi_step_inf',
            label: '🧩 Multi-Step Inference Problem',
            title: 'One-Sample Proportion Check',
            category: 'Hypothesis Testing (Proportions)',
            question_type: 'multi_step',
            definition: {
                prompt: 'A district claims \\(p = 0.60\\) of students bike or walk to school. In a random sample of {{n}} students, {{x}} say they do. Test at \\(\\alpha = 0.05\\).',
                variables: [
                    { name: 'n', kind: 'choice', choices: [100, 125, 150] },
                    { name: 'x', kind: 'int', min: 45, max: 75, step: 3 },
                ],
                steps: [
                    { label: 'Compute the sample proportion (p̂)', step_type: 'numeric', expected: '{{x / n}}', tolerance: 0.002, input_mode: 'number', hint: 'p̂ = x / n' },
                    { label: 'Identify the correct null hypothesis', step_type: 'multiple_choice', options: ['p = 0.60', 'p̂ = 0.60', 'p ≠ 0.60'], correct_index: 0, hint: 'Hypotheses always refer to the population parameter.' },
                    { label: 'Compute the standard error under H₀', step_type: 'numeric', expected: '{{sqrt(0.6 * 0.4 / n)}}', tolerance: 0.002, input_mode: 'math', hint: '√(p₀(1 − p₀) / n)' },
                ],
                solution: 'Sample proportion: {{round(x / n, 4)}}. Under \\(H_0: p = 0.60\\), \\(SE = \\sqrt{\\frac{0.6(0.4)}{{{n}}}} = {{round(sqrt(0.6 * 0.4 / n), 4)}}\\).',
            },
        },
        {
            id: 'frq_keyword',
            label: '📝 AP-Style Free Response',
            title: 'Confidence Interval Interpretation',
            category: 'Confidence Intervals (Proportions)',
            question_type: 'free_response',
            definition: {
                prompt: 'A 95% confidence interval for the proportion of local voters who favor a new park trail is (0.54, 0.66). Interpret this interval in context.',
                grading_mode: 'rubric_keywords',
                rubric_criteria: [
                    { label: 'Confidence Level', keywords: ['95%', 'confident'], min_matches: 2 },
                    { label: 'Parameter & Context', keywords: ['proportion', 'voters', 'park', 'trail'], min_matches: 2 },
                    { label: 'Interval Bounds', keywords: ['0.54', '0.66'], min_matches: 2 },
                ],
                exemplar: 'We are 95% confident that the true proportion of local voters who favor a new park trail is between 0.54 and 0.66.',
                hint: 'Include confidence level, population parameter in context, and both interval bounds.',
                solution: 'A complete interpretation avoids saying "95% probability" and states confidence in capturing the true population proportion.',
            },
        },
        {
            id: 'data_viz',
            label: '📊 Data Visualization (Boxplot)',
            title: 'Comparing Test Score Spread',
            category: 'Exploring One-Variable Data',
            question_type: 'numeric',
            definition: {
                prompt: 'The boxplot below shows quiz scores (out of 100) for a sample of 11 students. Use the summary distribution to estimate the **median** score.',
                chart_spec: {
                    chart_type: 'boxplot',
                    title: 'AP Statistics Quiz Scores',
                    x_label: 'Score (points)',
                    y_label: '',
                    values: [62, 68, 71, 74, 77, 81, 83, 86, 89, 92, 96],
                },
                expected: '81',
                tolerance: 0.5,
                input_label: 'Median score:',
                input_mode: 'number',
                hint: 'Locate the center vertical line inside the box.',
                solution: 'The ordered data has 11 values; the 6th value (center line of the box) is 81.',
            },
        },
    ];

    function injectStylesOnce() {
        if (document.getElementById('cq-editor-styles')) return;
        const style = document.createElement('style');
        style.id = 'cq-editor-styles';
        style.textContent = `
            .cq-badge { display:inline-flex; align-items:center; padding:2px 8px; border-radius:999px; font-size:0.74rem; font-weight:700; white-space:nowrap; }
            .cq-badge-numeric { background:#dbeafe; color:#1e40af; }
            .cq-badge-mc { background:#ede9fe; color:#5b21b6; }
            .cq-badge-multistep { background:#dcfce7; color:#166534; }
            .cq-badge-frq { background:#fef3c7; color:#92400e; }
            #custom-question-editor-dialog {
                width: min(1280px, 96vw);
                max-height: 92vh;
                padding: 0;
                border: 1px solid #cbd5e1;
                border-radius: 14px;
                box-shadow: 0 24px 48px rgba(15,23,42,0.28);
                background: #f8fafc;
                color: #0f172a;
                overflow: hidden;
            }
            #custom-question-editor-dialog::backdrop { background: rgba(15,23,42,0.55); }
            #custom-question-editor-dialog math-field::part(virtual-keyboard-toggle),
            #custom-question-editor-dialog math-field::part(menu-toggle) { display: none; }
            .cq-modal-shell { display:flex; flex-direction:column; max-height:92vh; }
            .cq-modal-header {
                display:flex; align-items:center; justify-content:space-between; gap:12px;
                padding:14px 20px; background:#fff; border-bottom:1px solid #e2e8f0;
            }
            .cq-modal-header h2 { margin:0; font-size:1.15rem; color:#0f172a; }
            .cq-modal-body {
                display:grid; grid-template-columns: minmax(0, 1.25fr) minmax(0, 0.9fr);
                gap:16px; padding:16px 20px; overflow-y:auto; flex:1; align-items:start;
            }
            #cq-preview-col {
                position: sticky; top: 0; align-self: start;
                max-height: calc(92vh - 150px); overflow-y: auto;
            }
            @media (max-width: 960px) {
                .cq-modal-body { grid-template-columns: 1fr; }
                #cq-preview-col { position: static; max-height: none; }
            }
            .cq-col {
                display:flex; flex-direction:column; gap:12px; min-width:0;
                background:#fff; border:1px solid #e2e8f0; border-radius:10px; padding:14px 16px;
            }
            .cq-field { display:flex; flex-direction:column; gap:4px; }
            .cq-field label { font-size:0.84rem; font-weight:600; color:#334155; }
            .cq-field-hint { font-size:0.76rem; color:#64748b; }
            .cq-field input[type="text"], .cq-field input[type="number"], .cq-field select, .cq-field textarea {
                width:100%; box-sizing:border-box; padding:7px 10px; border:1px solid #cbd5e1;
                border-radius:6px; font:inherit; font-size:0.88rem; color:#0f172a; background:#fff;
            }
            .cq-field textarea { resize:vertical; min-height:74px; line-height:1.48; }
            .cq-grid-2 { display:grid; grid-template-columns:1fr 1fr; gap:10px; }
            .cq-grid-3 { display:grid; grid-template-columns:1.2fr 1fr 1fr; gap:8px; }
            @media (max-width: 640px) { .cq-grid-2, .cq-grid-3 { grid-template-columns:1fr; } }
            .cq-toolbar {
                display:flex; flex-direction:column; gap:5px; padding:6px 8px;
                background:#f8fafc; border:1px solid #e2e8f0; border-radius:7px;
            }
            .cq-toolbar-row { display:flex; flex-wrap:wrap; align-items:center; gap:4px; }
            .cq-chip-row { display:flex; flex-wrap:wrap; gap:5px; }
            .cq-chip-btn {
                padding:3px 7px; font-size:0.76rem; border:1px solid #cbd5e1; border-radius:5px;
                background:#fff; color:#334155; cursor:pointer; font-family:inherit; line-height:1.25;
            }
            .cq-chip-btn:hover { background:#e2e8f0; }
            .cq-chip-var { background:#eff6ff; border-color:#93c5fd; color:#1d4ed8; font-family:ui-monospace,monospace; }
            .cq-chip-accent { background:#1d4ed8; border-color:#1e40af; color:#fff; font-weight:600; }
            .cq-chip-accent:hover { background:#1e40af; }
            .cq-chip-auto { background:#f0fdf4; border-color:#86efac; color:#166534; font-weight:600; }
            .cq-chip-auto:hover { background:#dcfce7; }
            .cq-toolbar-select {
                padding:3px 6px; font-size:0.76rem; border:1px solid #cbd5e1; border-radius:5px;
                background:#fff; color:#334155; width:auto !important; max-width:210px;
            }
            .cq-details { border:1px solid #e2e8f0; border-radius:8px; padding:8px 12px; background:#f8fafc; }
            .cq-details summary { cursor:pointer; font-weight:600; font-size:0.86rem; color:#1e293b; }
            .cq-details-body { margin-top:10px; display:flex; flex-direction:column; gap:8px; }
            .cq-subcard {
                border:1px solid #cbd5e1; border-radius:8px; padding:10px 12px;
                background:#fff; display:flex; flex-direction:column; gap:8px;
            }
            .cq-subcard-head { display:flex; align-items:center; justify-content:space-between; gap:8px; }
            .cq-row-inline { display:flex; align-items:center; gap:8px; flex-wrap:nowrap; }
            .cq-error {
                display:none; padding:9px 12px; border-radius:8px; font-size:0.85rem;
                background:#fef2f2; border:1px solid #fecaca; color:#991b1b;
            }
            .cq-modal-footer {
                display:flex; align-items:center; justify-content:flex-end; gap:10px;
                padding:12px 20px; background:#fff; border-top:1px solid #e2e8f0;
            }
            .cq-preview-head { display:flex; align-items:center; justify-content:space-between; gap:8px; flex-wrap:wrap; }
            .cq-preview-status { font-size:0.76rem; color:#64748b; min-height:1.1em; }
            .cq-preview-status-warn { color:#b45309; }
            .cq-preview-status-ok { color:#15803d; }
            .cq-preview-box {
                border:1px solid #e2e8f0; border-radius:8px; padding:12px 14px; background:#f8fafc;
                font-size:0.9rem; line-height:1.5;
            }
            .cq-preview-table { border-collapse:collapse; margin:8px 0; font-size:0.84rem; background:#fff; }
            .cq-preview-table th, .cq-preview-table td { border:1px solid #cbd5e1; padding:5px 9px; text-align:left; }
            .cq-preview-table th { background:#f1f5f9; }
            .cq-preview-key {
                border-left:3px solid #d97706; background:#fffbeb; color:#78350f;
                padding:8px 10px; border-radius:4px; font-size:0.84rem; white-space:pre-wrap;
            }
            /* Visual Spreadsheet Data Table Builder */
            .cq-grid-scroll { overflow-x:auto; border:1px solid #cbd5e1; border-radius:7px; background:#fff; }
            .cq-grid-table { border-collapse:collapse; width:100%; min-width:300px; font-size:0.83rem; }
            .cq-grid-table th, .cq-grid-table td { border:1px solid #e2e8f0; padding:0; vertical-align:middle; }
            .cq-grid-table th { background:#f1f5f9; position:relative; }
            .cq-grid-hdr-wrap { display:flex; align-items:center; gap:2px; padding:2px 3px; }
            .cq-grid-hdr-in, .cq-grid-cell-in {
                width:100%; min-width:72px; border:0 !important; border-radius:0 !important;
                background:transparent !important; padding:5px 6px !important; font-size:0.82rem !important;
                box-shadow:none !important; outline:none;
            }
            .cq-grid-hdr-in { font-weight:700; color:#0f172a; }
            .cq-grid-cell-in:focus, .cq-grid-hdr-in:focus { background:#eff6ff !important; box-shadow:inset 0 0 0 2px #3b82f6 !important; }
            .cq-grid-del-btn {
                border:0; background:transparent; color:#94a3b8; cursor:pointer; font-size:0.72rem;
                padding:2px 4px; border-radius:3px; line-height:1; flex-shrink:0;
            }
            .cq-grid-del-btn:hover { background:#fee2e2; color:#b91c1c; }
            .cq-grid-del-col { width:26px; text-align:center; background:#f8fafc; }
            .cq-grid-corner { width:26px; background:#f1f5f9; }
            /* Visual Equation Builder Popover */
            .cq-eq-backdrop {
                position:fixed; inset:0; background:rgba(15,23,42,0.42); z-index:20;
                display:flex; align-items:center; justify-content:center; padding:16px;
            }
            .cq-eq-popover {
                width:min(540px, 95vw); background:#fff; border:1px solid #cbd5e1; border-radius:12px;
                box-shadow:0 20px 44px rgba(15,23,42,0.28); padding:16px;
                display:flex; flex-direction:column; gap:10px;
            }
            .cq-eq-mf-wrap {
                border:1px solid #93c5fd; border-radius:8px; padding:8px 10px; background:#fff;
            }
            .cq-eq-mf-wrap math-field { width:100%; font-size:1.25rem; border:0; outline:none; background:transparent; }
            .cq-eq-keypad { display:flex; flex-wrap:wrap; gap:5px; }
            .cq-eq-preview {
                border:1px solid #e2e8f0; border-radius:6px; padding:8px 10px; background:#f8fafc;
                font-size:1rem; min-height:36px; text-align:center;
            }
        `;
        document.head.appendChild(style);
    }

    function escapeHtml(text) {
        const div = document.createElement('div');
        div.textContent = text == null ? '' : String(text);
        return div.innerHTML;
    }

    function formatSafeHtmlLocal(text) {
        const raw = String(text || '').trim();
        if (!raw) return '';
        const escaped = escapeHtml(raw).replace(/\*\*([^*\n]+?)\*\*/g, '<strong>$1</strong>');
        return escaped
            .split(/\r?\n\s*\r?\n/)
            .map(p => p.trim())
            .filter(Boolean)
            .map(p => `<p>${p.replace(/\r?\n/g, '<br>')}</p>`)
            .join('');
    }

    function isInsideInlineMath(text, pos) {
        const src = String(text || '');
        const limit = Math.max(0, Math.min(src.length, typeof pos === 'number' ? pos : src.length));
        let inParen = false;
        let inBracket = false;
        for (let i = 0; i < limit; i += 1) {
            if (src[i] === '\\' && i + 1 < src.length) {
                const next = src[i + 1];
                if (next === '\\') { i += 1; continue; }
                if (next === '(' && !inBracket) { inParen = true; i += 1; continue; }
                if (next === ')' && inParen) { inParen = false; i += 1; continue; }
                if (next === '[' && !inParen) { inBracket = true; i += 1; continue; }
                if (next === ']' && inBracket) { inBracket = false; i += 1; continue; }
            }
        }
        return inParen || inBracket;
    }

    function findEnclosingInlineMath(text, pos) {
        const src = String(text || '');
        const target = Math.max(0, Math.min(src.length, typeof pos === 'number' ? pos : src.length));
        let openStart = -1;
        for (let i = 0; i < src.length; i += 1) {
            if (src[i] === '\\' && i + 1 < src.length) {
                const next = src[i + 1];
                if (next === '\\') { i += 1; continue; }
                if (next === '(' && openStart === -1) {
                    openStart = i;
                    i += 1;
                    continue;
                }
                if (next === ')' && openStart !== -1) {
                    const closeEnd = i + 2;
                    if (target >= openStart + 2 && target <= i) {
                        return { start: openStart, end: closeEnd, inner: src.slice(openStart + 2, i) };
                    }
                    openStart = -1;
                    i += 1;
                }
            }
        }
        return null;
    }

    function insertAtCursor(el, snippet, selectStartOffset = null, selectEndOffset = null) {
        if (!el) return '';
        const val = String(el.value || '');
        const start = typeof el.selectionStart === 'number' ? el.selectionStart : val.length;
        const end = typeof el.selectionEnd === 'number' ? el.selectionEnd : start;
        el.value = val.slice(0, start) + snippet + val.slice(end);
        if (typeof el.focus === 'function') el.focus();
        if (typeof el.setSelectionRange === 'function') {
            if (selectStartOffset !== null && selectEndOffset !== null) {
                el.setSelectionRange(start + selectStartOffset, start + selectEndOffset);
            } else {
                const caret = start + snippet.length;
                el.setSelectionRange(caret, caret);
            }
        }
        return el.value;
    }

    function insertMathSnippet(textarea, latexCore, opts = {}) {
        if (!textarea) return '';
        const val = String(textarea.value || '');
        const start = typeof textarea.selectionStart === 'number' ? textarea.selectionStart : val.length;
        const end = typeof textarea.selectionEnd === 'number' ? textarea.selectionEnd : start;
        const sel = val.slice(start, end);
        let body = String(latexCore || '');
        let token = opts.selectToken || null;
        if (opts.template === 'frac') {
            if (sel) {
                body = `\\frac{${sel}}{b}`;
                token = 'b';
            } else {
                body = '\\frac{a}{b}';
                token = 'a';
            }
        } else if (opts.template === 'sqrt') {
            if (sel) {
                body = `\\sqrt{${sel}}`;
                token = null;
            } else {
                body = '\\sqrt{x}';
                token = 'x';
            }
        }
        const inMath = isInsideInlineMath(val, start);
        const wrapped = inMath ? body : `\\(${body}\\)`;
        let sOff = null;
        let eOff = null;
        if (token) {
            const idx = wrapped.lastIndexOf(token);
            if (idx >= 0) {
                sOff = idx;
                eOff = idx + token.length;
            }
        }
        return insertAtCursor(textarea, wrapped, sOff, eOff);
    }

    function formatBoldSelection(textarea) {
        if (!textarea) return '';
        const val = String(textarea.value || '');
        const start = typeof textarea.selectionStart === 'number' ? textarea.selectionStart : val.length;
        const end = typeof textarea.selectionEnd === 'number' ? textarea.selectionEnd : start;
        const sel = val.slice(start, end);
        if (sel) {
            return insertAtCursor(textarea, `**${sel}**`);
        }
        return insertAtCursor(textarea, '**bold text**', 2, 11);
    }

    function splitCsvLine(line) {
        const cells = [];
        let cur = '';
        let inQuotes = false;
        for (let i = 0; i < line.length; i += 1) {
            const ch = line[i];
            if (ch === '"') {
                if (inQuotes && line[i + 1] === '"') {
                    cur += '"';
                    i += 1;
                } else {
                    inQuotes = !inQuotes;
                }
            } else if (ch === ',' && !inQuotes) {
                cells.push(cur.trim());
                cur = '';
            } else {
                cur += ch;
            }
        }
        cells.push(cur.trim());
        return cells;
    }

    function parsePastedGrid(rawText) {
        const text = String(rawText || '');
        if (!text.trim()) return [];
        const lines = text.split(/\r?\n/);
        while (lines.length && !lines[lines.length - 1].trim()) lines.pop();
        while (lines.length && !lines[0].trim()) lines.shift();
        if (!lines.length) return [];
        const useTabs = text.includes('\t');
        const rows = lines.map(line => (useTabs ? line.split('\t').map(c => c.trim()) : splitCsvLine(line)));
        const maxCols = rows.reduce((m, r) => Math.max(m, r.length), 0);
        return rows.map(r => {
            const copy = [...r];
            while (copy.length < maxCols) copy.push('');
            return copy;
        });
    }

    function parseStrictFiniteNumber(raw) {
        const s = String(raw == null ? '' : raw).trim().replace(/,/g, '');
        if (!s || !/^[-+]?(?:\d+(?:\.\d+)?|\.\d+)$/.test(s)) return null;
        const n = Number(s);
        return Number.isFinite(n) ? n : null;
    }

    function formatGridNumber(num) {
        if (!Number.isFinite(num)) return '';
        if (Math.abs(num - Math.round(num)) < 1e-9) return String(Math.round(num));
        return num.toFixed(4).replace(/\.?0+$/, '');
    }

    function computeAutoTotalsGrid(grid) {
        if (!grid || !Array.isArray(grid.headers) || !grid.headers.length) return null;
        const headers = grid.headers.map(h => String(h == null ? '' : h));
        let rows = (Array.isArray(grid.rows) ? grid.rows : []).map(r => {
            const copy = headers.map((_, i) => String(r?.[i] ?? ''));
            return copy;
        });
        if (headers.length > 1 && headers[headers.length - 1].trim().toLowerCase() === 'total') {
            headers.pop();
            rows = rows.map(r => r.slice(0, headers.length));
        }
        if (rows.length > 0 && String(rows[rows.length - 1][0] || '').trim().toLowerCase() === 'total') {
            rows.pop();
        }
        if (headers.length < 2 || !rows.length) {
            return { headers, rows };
        }
        const numericCols = [];
        for (let c = 1; c < headers.length; c += 1) {
            let sawNumber = false;
            let allNumeric = true;
            for (const r of rows) {
                const raw = String(r[c] || '').trim();
                if (!raw) continue;
                const parsed = parseStrictFiniteNumber(raw);
                if (parsed === null) { allNumeric = false; break; }
                sawNumber = true;
            }
            if (sawNumber && allNumeric) numericCols.push(c);
        }
        const colSet = new Set(numericCols);
        const newHeaders = [...headers, 'Total'];
        const colSums = headers.map(() => 0);
        let grandTotal = 0;
        const newRows = rows.map(r => {
            let rowSum = 0;
            let rowHasNum = false;
            for (let c = 1; c < headers.length; c += 1) {
                if (!colSet.has(c)) continue;
                const parsed = parseStrictFiniteNumber(r[c]);
                if (parsed !== null) {
                    rowSum += parsed;
                    colSums[c] += parsed;
                    rowHasNum = true;
                }
            }
            if (rowHasNum) grandTotal += rowSum;
            return [...r, rowHasNum ? formatGridNumber(rowSum) : ''];
        });
        const totalRow = headers.map((_, c) => {
            if (c === 0) return 'Total';
            return colSet.has(c) ? formatGridNumber(colSums[c]) : '';
        });
        totalRow.push(numericCols.length ? formatGridNumber(grandTotal) : '');
        newRows.push(totalRow);
        return { headers: newHeaders, rows: newRows };
    }

    const SYMBOL_LATEX_MAP = {
        p_hat: '\\hat{p}',
        phat: '\\hat{p}',
        x_bar: '\\bar{x}',
        xbar: '\\bar{x}',
        mu0: '\\mu_0',
        mu_0: '\\mu_0',
        mu: '\\mu',
        p0: 'p_0',
        p_0: 'p_0',
        sigma: '\\sigma',
        alpha: '\\alpha',
        z_star: 'z^*',
        zstar: 'z^*',
        t_star: 't^*',
        tstar: 't^*',
    };

    function tokenizeFormula(expr) {
        const tokens = [];
        const src = String(expr || '');
        let i = 0;
        while (i < src.length) {
            const ch = src[i];
            if (/\s/.test(ch)) { i += 1; continue; }
            if (ch === '*' && src[i + 1] === '*') { tokens.push({ type: 'op', val: '**' }); i += 2; continue; }
            if ('+-*/(),'.includes(ch)) { tokens.push({ type: ch === ',' ? 'comma' : (ch === '(' || ch === ')' ? ch : 'op'), val: ch }); i += 1; continue; }
            const numMatch = src.slice(i).match(/^(?:\d+(?:\.\d+)?|\.\d+)/);
            if (numMatch) { tokens.push({ type: 'num', val: numMatch[0] }); i += numMatch[0].length; continue; }
            const idMatch = src.slice(i).match(/^[A-Za-z_][A-Za-z0-9_]*/);
            if (idMatch) { tokens.push({ type: 'id', val: idMatch[0] }); i += idMatch[0].length; continue; }
            return null;
        }
        return tokens;
    }

    function parseFormulaAst(expr) {
        const tokens = tokenizeFormula(expr);
        if (!tokens || !tokens.length) return null;
        let pos = 0;
        const peek = () => tokens[pos];
        const next = () => tokens[pos++];

        function parseAdd() {
            let left = parseMul();
            if (!left) return null;
            while (peek()?.type === 'op' && (peek().val === '+' || peek().val === '-')) {
                const op = next().val;
                const right = parseMul();
                if (!right) return null;
                left = { type: 'bin', op, left, right };
            }
            return left;
        }
        function parseMul() {
            let left = parseUnary();
            if (!left) return null;
            while (peek()?.type === 'op' && (peek().val === '*' || peek().val === '/')) {
                const op = next().val;
                const right = parseUnary();
                if (!right) return null;
                left = { type: 'bin', op, left, right };
            }
            return left;
        }
        function parseUnary() {
            if (peek()?.type === 'op' && (peek().val === '+' || peek().val === '-')) {
                const op = next().val;
                const arg = parseUnary();
                return arg ? { type: 'unary', op, arg } : null;
            }
            return parsePow();
        }
        function parsePow() {
            const base = parsePrimary();
            if (!base) return null;
            if (peek()?.type === 'op' && peek().val === '**') {
                next();
                const exp = parseUnary();
                return exp ? { type: 'bin', op: '**', left: base, right: exp } : null;
            }
            return base;
        }
        function parsePrimary() {
            const tok = peek();
            if (!tok) return null;
            if (tok.type === 'num') { next(); return { type: 'num', val: tok.val }; }
            if (tok.type === 'id') {
                next();
                if (peek()?.type === '(') {
                    next();
                    const args = [];
                    if (peek()?.type !== ')') {
                        while (true) {
                            const arg = parseAdd();
                            if (!arg) return null;
                            args.push(arg);
                            if (peek()?.type === 'comma') { next(); continue; }
                            break;
                        }
                    }
                    if (peek()?.type !== ')') return null;
                    next();
                    return { type: 'call', name: tok.val, args };
                }
                return { type: 'id', val: tok.val };
            }
            if (tok.type === '(') {
                next();
                const inner = parseAdd();
                if (!inner || peek()?.type !== ')') return null;
                next();
                return { type: 'group', inner };
            }
            return null;
        }

        const ast = parseAdd();
        return ast && pos === tokens.length ? ast : null;
    }

    function padTexBrace(inner) {
        const s = String(inner || '');
        if (s.startsWith('{{') || s.endsWith('}}')) return `{ ${s} }`;
        return `{${s}}`;
    }

    function astToLatex(node, varSet, substituteVars) {
        if (!node) return '';
        if (node.type === 'num') return node.val;
        if (node.type === 'id') {
            if (substituteVars && varSet.has(node.val)) return `{{${node.val}}}`;
            return SYMBOL_LATEX_MAP[node.val] || node.val;
        }
        if (node.type === 'group') return `(${astToLatex(node.inner, varSet, substituteVars)})`;
        if (node.type === 'unary') {
            return `${node.op === '-' ? '-' : ''}${astToLatex(node.arg, varSet, substituteVars)}`;
        }
        if (node.type === 'call') {
            const args = node.args.map(a => {
                const raw = a.type === 'group' ? a.inner : a;
                return astToLatex(raw, varSet, substituteVars);
            });
            if (node.name === 'sqrt' && args.length === 1) return `\\sqrt${padTexBrace(args[0])}`;
            if (node.name === 'abs' && args.length === 1) return `\\left|${args[0]}\\right|`;
            if (node.name === 'pow' && args.length === 2) return `${padTexBrace(args[0])}^${padTexBrace(args[1])}`;
            return `\\text{${node.name}}(${args.join(', ')})`;
        }
        if (node.type === 'bin') {
            if (node.op === '/') {
                const ln = node.left.type === 'group' ? node.left.inner : node.left;
                const rn = node.right.type === 'group' ? node.right.inner : node.right;
                return `\\frac${padTexBrace(astToLatex(ln, varSet, substituteVars))}${padTexBrace(astToLatex(rn, varSet, substituteVars))}`;
            }
            if (node.op === '**') {
                const base = node.left.type === 'bin' ? `(${astToLatex(node.left, varSet, substituteVars)})` : astToLatex(node.left, varSet, substituteVars);
                const expNode = node.right.type === 'group' ? node.right.inner : node.right;
                return `${base}^${padTexBrace(astToLatex(expNode, varSet, substituteVars))}`;
            }
            if (node.op === '*') {
                return `${astToLatex(node.left, varSet, substituteVars)} \\cdot ${astToLatex(node.right, varSet, substituteVars)}`;
            }
            return `${astToLatex(node.left, varSet, substituteVars)} ${node.op} ${astToLatex(node.right, varSet, substituteVars)}`;
        }
        return '';
    }

    function unwrapOuterTemplateExpr(raw) {
        const s = String(raw || '').trim();
        const m = s.match(/^\{\{\s*([^{}]+?)\s*\}\}$/);
        return m ? m[1].trim() : s;
    }

    function formulaToLatex(expr) {
        const clean = unwrapOuterTemplateExpr(expr);
        const ast = parseFormulaAst(clean);
        if (!ast) return clean;
        const target = ast.type === 'call' && ast.name === 'round' && ast.args.length >= 1 ? ast.args[0] : ast;
        return astToLatex(target, new Set(), false);
    }

    function formulaToSubstitutedLatex(expr, varNames = []) {
        const clean = unwrapOuterTemplateExpr(expr);
        const ast = parseFormulaAst(clean);
        if (!ast) return clean;
        const target = ast.type === 'call' && ast.name === 'round' && ast.args.length >= 1 ? ast.args[0] : ast;
        return astToLatex(target, new Set((varNames || []).map(v => String(v || '').trim()).filter(Boolean)), true);
    }

    function extractFirstNumericAnswer(expectedStr) {
        const raw = String(expectedStr || '').trim();
        if (!raw) return '';
        const tplMatch = raw.match(/\{\{\s*([^{}]+?)\s*\}\}/);
        if (tplMatch) return `{{${tplMatch[1].trim()}}}`;
        return raw.split(',')[0].trim();
    }

    function draftNumericLines(expectedStr, tol, hint, varNames) {
        const first = extractFirstNumericAnswer(expectedStr);
        const cleanHint = String(hint || '').trim();
        const lines = [];
        if (first && first.includes('{{')) {
            const inner = unwrapOuterTemplateExpr(first);
            const sym = formulaToLatex(inner);
            const sub = formulaToSubstitutedLatex(inner, varNames);
            const roundExpr = /^round\s*\(/i.test(inner) ? inner : `round(${inner}, 4)`;
            lines.push(`**Formula:** \\(${sym}\\)`);
            lines.push(`**Substitute & Compute:** \\(${sub} \\approx {{${roundExpr}}}\\)`);
        } else if (first) {
            lines.push(`**Answer:** \\(${first}\\)`);
            lines.push('**Reasoning:** [Show the formula, substitution, or table value used.]');
        } else {
            lines.push('**Formula:** [Enter formula]');
            lines.push('**Substitute & Compute:** [Show steps and rounded answer]');
        }
        if (cleanHint) lines.push(`**Key Idea:** ${cleanHint}`);
        const tolStr = String(tol ?? '').trim();
        if (tolStr !== '' && Number(tolStr) > 0) {
            lines.push(`(Accepts answers within ±${tolStr}.)`);
        }
        return lines;
    }

    function autoDraftSolution(state) {
        const varNames = (state.variables || []).map(v => String(v?.name || '').trim()).filter(Boolean);
        const qType = state.question_type || 'numeric';

        if (qType === 'numeric') {
            return draftNumericLines(state.num_expected, state.num_tolerance, state.hint, varNames).join('\n\n');
        }

        if (qType === 'multiple_choice') {
            const opts = (state.mc_options || []).map(o => String(o || '').trim());
            const correctIdx = Number.isInteger(state.mc_correct_index) ? state.mc_correct_index : 0;
            const correctText = opts[correctIdx] || '[Select a correct option]';
            const distractors = opts.filter((o, idx) => idx !== correctIdx && o);
            const lines = [
                `**Correct Answer:** ${correctText}`,
                `**Why this is correct:** ${String(state.hint || '').trim() || '[Briefly explain why this choice matches the statistical concept.]'}`,
            ];
            if (distractors.length) {
                lines.push('**Why other choices are incorrect:**\n' + distractors.map(d => `- "${d}" — [Brief reason]`).join('\n'));
            }
            return lines.join('\n\n');
        }

        if (qType === 'multi_step') {
            const blocks = (state.steps || []).map((step, idx) => {
                const label = String(step.label || `Part ${idx + 1}`).trim();
                const lines = [`**Step ${idx + 1} — ${label}:**`];
                if (step.step_type === 'multiple_choice') {
                    const opts = (step.options || []).map(o => String(o || '').trim());
                    const correct = opts[Number(step.correct_index || 0)] || '[Correct option]';
                    lines.push(`Select **${correct}**.`);
                    if (String(step.hint || '').trim()) lines.push(`**Key Idea:** ${step.hint.trim()}`);
                } else if (step.step_type === 'short_text') {
                    const ans = String(step.expected_text || '').split(',')[0].trim() || '[Expected text]';
                    lines.push(`Expected response: **${ans}**.`);
                    if (String(step.hint || '').trim()) lines.push(`**Key Idea:** ${step.hint.trim()}`);
                } else {
                    lines.push(...draftNumericLines(step.expected_text, step.tolerance, step.hint, varNames));
                }
                return lines.join('\n');
            });
            return blocks.join('\n\n');
        }

        // free_response
        const lines = [];
        if (state.frq_grading_mode === 'rubric_keywords' && Array.isArray(state.frq_criteria) && state.frq_criteria.length) {
            lines.push('**Scoring Checklist:**');
            state.frq_criteria.forEach((c, idx) => {
                const lbl = String(c.label || `Criterion ${idx + 1}`).trim();
                const kws = String(c.keywords_text || '').split(',').map(s => s.trim()).filter(Boolean);
                const minM = Number(c.min_matches || 1);
                lines.push(`- **${lbl}:** Include at least ${minM} of: ${kws.length ? kws.join(', ') : '[add keywords]'}.`);
            });
        } else {
            lines.push('**Grading Notes:**');
            lines.push('- **Look for:** [Key formula, condition check, and contextual conclusion]');
            lines.push('- **Common mistakes:** [Typical misconception to deduct partial credit for]');
        }
        if (String(state.frq_exemplar || '').trim()) {
            lines.push(`**Model Response Reference:** See the Model Exemplar above.`);
        }
        if (String(state.hint || '').trim()) {
            lines.push(`**Guidance Note:** ${String(state.hint).trim()}`);
        }
        return lines.join('\n\n');
    }

    function renderKaTeXIfReady(el) {
        if (window.renderMathInElement) {
            window.renderMathInElement(el, {
                delimiters: [
                    { left: '$$', right: '$$', display: true },
                    { left: '\\[', right: '\\]', display: true },
                    { left: '\\(', right: '\\)', display: false },
                    { left: '$', right: '$', display: false },
                ],
                throwOnError: false,
            });
        }
    }

    function formatChartDataForTextarea(chartSpec) {
        if (!chartSpec || typeof chartSpec !== 'object') return '';
        if (chartSpec.chart_type === 'scatterplot' && Array.isArray(chartSpec.points)) {
            return chartSpec.points.map(p => (Array.isArray(p) ? `${p[0]}, ${p[1]}` : '')).filter(Boolean).join('\n');
        }
        if (Array.isArray(chartSpec.values)) {
            return chartSpec.values.join(', ');
        }
        return '';
    }

    function parseChartSpecFromState(state) {
        const ctype = String(state.chart_type || '').trim();
        if (!ctype) return null;
        const rawData = String(state.chart_data_text || '').trim();
        if (ctype === 'scatterplot') {
            const lines = rawData.split(/\r?\n/).map(l => l.trim()).filter(Boolean);
            const points = lines.map(line => {
                const parts = line.split(/[\t,\s]+/).filter(Boolean).map(Number);
                return parts.length >= 2 ? [parts[0], parts[1]] : [NaN, NaN];
            });
            return {
                chart_type: 'scatterplot',
                title: String(state.chart_title || '').trim(),
                x_label: String(state.chart_x_label || '').trim(),
                y_label: String(state.chart_y_label || '').trim(),
                points,
            };
        }
        const values = rawData.split(/[\s,;]+/).map(s => s.trim()).filter(Boolean).map(Number);
        return {
            chart_type: ctype,
            title: String(state.chart_title || '').trim(),
            x_label: String(state.chart_x_label || '').trim(),
            y_label: String(state.chart_y_label || '').trim(),
            values,
        };
    }

    async function compressImageFileToDataUrl(file) {
        if (!file || !/^image\/(png|jpeg|webp)$/i.test(file.type)) {
            throw new Error('Please choose a PNG, JPEG, or WebP image.');
        }
        const originalUrl = await new Promise((resolve, reject) => {
            const reader = new FileReader();
            reader.onload = () => resolve(String(reader.result || ''));
            reader.onerror = () => reject(new Error('Could not read image file.'));
            reader.readAsDataURL(file);
        });
        const img = await new Promise((resolve, reject) => {
            const el = new Image();
            el.onload = () => resolve(el);
            el.onerror = () => reject(new Error('Could not decode image.'));
            el.src = originalUrl;
        });
        const maxW = 1200;
        const scale = img.naturalWidth > maxW ? (maxW / img.naturalWidth) : 1;
        const canvas = document.createElement('canvas');
        canvas.width = Math.max(1, Math.round(img.naturalWidth * scale));
        canvas.height = Math.max(1, Math.round(img.naturalHeight * scale));
        const ctx = canvas.getContext('2d');
        ctx.drawImage(img, 0, 0, canvas.width, canvas.height);

        const targetMime = file.type === 'image/png' && file.size <= 350000 ? 'image/png' : 'image/jpeg';
        let compressed = canvas.toDataURL(targetMime, 0.82);
        const estBytes = url => Math.floor(((url.split(',')[1] || '').length) * 0.75);
        if (estBytes(compressed) > 450000 && targetMime !== 'image/jpeg') {
            compressed = canvas.toDataURL('image/jpeg', 0.82);
        }
        if (estBytes(compressed) > 450000) {
            compressed = canvas.toDataURL('image/jpeg', 0.68);
        }
        if (estBytes(compressed) > 450000) {
            throw new Error('Image is still over 450 KB after compression. Please crop or resize it first.');
        }
        return compressed;
    }

    const STEM_STARTERS = [
        {
            label: 'One-Sample Survey (Proportion)',
            text: 'A school district surveys a random sample of \\(n = 100\\) students and finds that \\(x = 58\\) support a later start time. [State what students should compute or conclude.]',
        },
        {
            label: 'One-Sample Mean',
            text: 'A random sample of \\(n = 36\\) commuter trips has a sample mean time of \\(\\bar{x} = 28.4\\) minutes and a standard deviation of \\(s = 6.2\\) minutes. [Ask students to construct a CI or test a claim.]',
        },
        {
            label: 'Experiment / Two-Group',
            text: 'Researchers randomly assign volunteers to two treatment groups: **Group A** and **Group B**. After four weeks, they measure [response variable]. [Ask about conditions, inference, or scope of inference.]',
        },
        {
            label: 'Two-Way Contingency Table',
            text: 'The table below summarizes responses from a random sample of [subjects] cross-classified by **[Variable 1]** and **[Variable 2]**. Use the table to answer the question below.',
        },
        {
            label: 'Linear Regression',
            text: 'A researcher records **[explanatory variable (x)]** and **[response variable (y)]** for a sample of \\(n = 15\\) observations. The least-squares regression line is \\(\\hat{y} = a + bx\\). [Ask students to interpret slope or predict.]',
        },
        {
            label: 'Multi-Part (a)–(c)',
            text: '[Write your scenario here.]\n\n**(a)** [First question part]\n**(b)** [Second question part]\n**(c)** [Third question part]',
        },
    ];

    const SOLUTION_FRAMES = [
        {
            label: 'Formula → Substitute → Answer',
            text: '**Formula:** \\(\\text{stat} = \\frac{a}{b}\\)\n\n**Substitute:** \\(= \\frac{\\text{value}}{\\text{value}}\\)\n\n**Answer:** \\(\\text{result}\\)',
        },
        {
            label: 'State / Plan / Do / Conclude',
            text: '**State:** Let \\(p\\) = [parameter in context]. \\(H_0\\): [null], \\(H_a\\): [alt], \\(\\alpha = 0.05\\).\n\n**Plan:** Name the procedure and check Random, 10%, and Large Counts / Normal.\n\n**Do:** Test statistic = [value], \\(\\text{p-value}\\) = [value].\n\n**Conclude:** Because the p-value is [less/greater] than \\(\\alpha\\), we [reject / fail to reject] \\(H_0\\).',
        },
        {
            label: 'CI Interpretation',
            text: 'We are **95% confident** that the true [parameter] of [population in context] is between **[lower]** and **[upper]** [units].',
        },
        {
            label: 'HT Conclusion',
            text: 'Because \\(\\text{p-value} = [p] < 0.05\\), we **reject \\(H_0\\)**. There is convincing statistical evidence that the true [parameter] of [population] [direction in context].',
        },
        {
            label: 'SOCS (Shape, Outliers, Center, Spread)',
            text: '- **Shape:** [Skewed left/right, symmetric, unimodal/bimodal]\n- **Outliers / Unusual Features:** [None or list values/gaps]\n- **Center:** [Median or mean with units]\n- **Spread:** [IQR, range, or SD with units]',
        },
        {
            label: 'Conditional Prob. & Independence',
            text: '\\(P(A \\mid B) = \\frac{P(A \\cap B)}{P(B)} = \\frac{a}{b}\\). Compare \\(P(A \\mid B)\\) to \\(P(A)\\): since they are [equal / not equal], events A and B are [independent / not independent].',
        },
    ];

    const TABLE_PRESETS = [
        {
            label: '2×2 Two-Way',
            grid: { headers: ['', 'Yes', 'No'], rows: [['Group A', '', ''], ['Group B', '', '']] },
        },
        {
            label: 'Two-Way + Totals',
            grid: {
                headers: ['', 'Yes', 'No', 'Total'],
                rows: [
                    ['Group A', '18', '12', '30'],
                    ['Group B', '10', '20', '30'],
                    ['Total', '28', '32', '60'],
                ],
            },
        },
        {
            label: 'Summary Stats',
            grid: { headers: ['Group', 'n', 'x̄', 's'], rows: [['Group 1', '', '', ''], ['Group 2', '', '', '']] },
        },
        {
            label: 'Frequency Table',
            grid: { headers: ['Value', 'Frequency'], rows: [['', ''], ['', ''], ['', '']] },
        },
        {
            label: 'X / Y Pairs',
            grid: { headers: ['X', 'Y'], rows: [['', ''], ['', ''], ['', '']] },
        },
        {
            label: 'Blank 3×3',
            grid: { headers: ['Column 1', 'Column 2', 'Column 3'], rows: [['', '', ''], ['', '', ''], ['', '', '']] },
        },
    ];

    function hydrateTableGrid(tableData) {
        if (!tableData || !Array.isArray(tableData.headers) || !tableData.headers.length) return null;
        const headers = tableData.headers.map(h => String(h == null ? '' : h));
        const rows = (Array.isArray(tableData.rows) ? tableData.rows : []).map(r =>
            headers.map((_, cIdx) => String(Array.isArray(r) ? (r[cIdx] ?? '') : ''))
        );
        return { headers, rows };
    }

    function serializeTableGrid(tableGrid) {
        if (!tableGrid || !Array.isArray(tableGrid.headers) || !tableGrid.headers.length) return null;
        const headers = tableGrid.headers.map(h => String(h == null ? '' : h).trim());
        const rows = (Array.isArray(tableGrid.rows) ? tableGrid.rows : [])
            .map(r => headers.map((_, cIdx) => String(r?.[cIdx] ?? '').trim()))
            .filter(r => r.some(cell => cell !== ''));
        if (!headers.some(h => h !== '') && !rows.length) return null;
        return { headers, rows };
    }

    function createBlankState(question) {
        const def = question?.definition || {};
        const qType = question?.question_type || 'numeric';
        const cs = def.chart_spec && typeof def.chart_spec === 'object' ? def.chart_spec : null;
        return {
            id: question?.id || null,
            title: question?.title || '',
            category: question?.category || 'Teacher Created',
            question_type: qType,
            prompt: def.prompt || '',
            solution: def.solution || '',
            hint: def.hint || '',
            variables: Array.isArray(def.variables) ? JSON.parse(JSON.stringify(def.variables)) : [],
            table_grid: hydrateTableGrid(def.table_data),
            image_data_url: def.image?.data_url || '',
            image_alt: def.image?.alt || '',
            chart_type: cs?.chart_type || '',
            chart_title: cs?.title || '',
            chart_x_label: cs?.x_label || '',
            chart_y_label: cs?.y_label || '',
            chart_data_text: formatChartDataForTextarea(cs),
            // Numeric
            num_expected: Array.isArray(def.expected) ? def.expected.join(', ') : (def.expected ?? ''),
            num_tolerance: def.tolerance !== undefined ? String(def.tolerance) : '0.005',
            num_input_label: def.input_label || 'Answer:',
            num_placeholder: def.placeholder || '',
            num_input_mode: def.input_mode || 'number',
            // Multiple choice
            mc_options: Array.isArray(def.options) && def.options.length >= 2 ? [...def.options] : ['', '', '', ''],
            mc_correct_index: Number.isInteger(def.correct_index) ? def.correct_index : 0,
            mc_shuffle: Boolean(def.shuffle_options),
            mc_input_label: def.input_label || 'Select the best answer:',
            // Multi-step
            steps: Array.isArray(def.steps) && def.steps.length
                ? JSON.parse(JSON.stringify(def.steps)).map(s => ({
                    ...s,
                    expected_text: Array.isArray(s.expected) ? s.expected.join(', ') : (s.expected ?? ''),
                    options: Array.isArray(s.options) && s.options.length >= 2 ? s.options : ['', '', ''],
                    correct_index: Number.isInteger(s.correct_index) ? s.correct_index : 0,
                    tolerance: s.tolerance !== undefined ? String(s.tolerance) : '0.005',
                }))
                : [{ label: '', step_type: 'numeric', expected_text: '', tolerance: '0.005', input_mode: 'number', placeholder: '', hint: '', options: ['', '', ''], correct_index: 0, shuffle_options: false }],
            // Free response
            frq_grading_mode: def.grading_mode || 'teacher_review',
            frq_exemplar: def.exemplar || '',
            frq_criteria: Array.isArray(def.rubric_criteria) && def.rubric_criteria.length
                ? def.rubric_criteria.map(c => ({
                    label: c.label || '',
                    keywords_text: Array.isArray(c.keywords) ? c.keywords.join(', ') : '',
                    min_matches: c.min_matches || 1,
                }))
                : [{ label: 'Key Concept', keywords_text: '', min_matches: 1 }],
        };
    }

    function buildPayloadFromState(state) {
        const def = {
            prompt: state.prompt,
            variables: state.variables.map(v => {
                if (v.kind === 'choice') {
                    return {
                        name: String(v.name || '').trim(),
                        kind: 'choice',
                        choices: String(Array.isArray(v.choices) ? v.choices.join(',') : (v.choices || ''))
                            .split(',').map(s => s.trim()).filter(Boolean).map(Number),
                    };
                }
                if (v.kind === 'float') {
                    return {
                        name: String(v.name || '').trim(),
                        kind: 'float',
                        min: Number(v.min),
                        max: Number(v.max),
                        decimals: Number(v.decimals ?? 2),
                    };
                }
                return {
                    name: String(v.name || '').trim(),
                    kind: 'int',
                    min: Number(v.min),
                    max: Number(v.max),
                    step: Number(v.step || 1),
                };
            }),
            table_data: serializeTableGrid(state.table_grid),
            solution: state.solution,
            hint: state.hint,
        };
        if (state.image_data_url) {
            def.image = {
                data_url: state.image_data_url,
                alt: String(state.image_alt || '').trim(),
            };
        }
        const chartSpec = parseChartSpecFromState(state);
        if (chartSpec) {
            def.chart_spec = chartSpec;
        }

        if (state.question_type === 'numeric') {
            def.expected = String(state.num_expected || '').trim();
            def.tolerance = state.num_tolerance === '' ? 0.005 : Number(state.num_tolerance);
            def.input_label = state.num_input_label || 'Answer:';
            def.placeholder = state.num_placeholder || '';
            def.input_mode = state.num_input_mode || 'number';
        } else if (state.question_type === 'multiple_choice') {
            const opts = state.mc_options.map(o => String(o || '').trim());
            def.options = opts;
            def.correct_index = state.mc_correct_index;
            def.shuffle_options = Boolean(state.mc_shuffle);
            def.input_label = state.mc_input_label || 'Select the best answer:';
        } else if (state.question_type === 'multi_step') {
            def.steps = state.steps.map(s => {
                if (s.step_type === 'multiple_choice') {
                    return {
                        label: s.label,
                        step_type: 'multiple_choice',
                        options: (s.options || []).map(o => String(o || '').trim()),
                        correct_index: Number(s.correct_index || 0),
                        shuffle_options: Boolean(s.shuffle_options),
                        hint: s.hint || '',
                    };
                }
                if (s.step_type === 'short_text') {
                    return {
                        label: s.label,
                        step_type: 'short_text',
                        expected: String(s.expected_text || '').trim(),
                        placeholder: s.placeholder || '',
                        hint: s.hint || '',
                    };
                }
                return {
                    label: s.label,
                    step_type: 'numeric',
                    expected: String(s.expected_text || '').trim(),
                    tolerance: s.tolerance === '' ? 0.005 : Number(s.tolerance),
                    input_mode: s.input_mode || 'number',
                    placeholder: s.placeholder || '',
                    hint: s.hint || '',
                };
            });
        } else if (state.question_type === 'free_response') {
            def.grading_mode = state.frq_grading_mode || 'teacher_review';
            def.exemplar = state.frq_exemplar || '';
            def.rubric_criteria = def.grading_mode === 'rubric_keywords'
                ? state.frq_criteria.map(c => ({
                    label: String(c.label || '').trim(),
                    keywords: String(c.keywords_text || '').split(',').map(s => s.trim()).filter(Boolean),
                    min_matches: Number(c.min_matches || 1),
                }))
                : [];
        }

        return {
            title: String(state.title || '').trim(),
            category: String(state.category || '').trim() || 'Teacher Created',
            question_type: state.question_type,
            definition: def,
        };
    }

    function ensureDialog() {
        injectStylesOnce();
        let dialog = document.getElementById('custom-question-editor-dialog');
        if (dialog) return dialog;
        dialog = document.createElement('dialog');
        dialog.id = 'custom-question-editor-dialog';
        dialog.setAttribute('aria-labelledby', 'cq-editor-title');
        dialog.innerHTML = `
            <div class="cq-modal-shell">
                <div class="cq-modal-header">
                    <h2 id="cq-editor-title">Create Custom Question</h2>
                    <button type="button" class="btn-secondary btn-sm" id="cq-close-btn">✕ Close</button>
                </div>
                <div class="cq-modal-body">
                    <div class="cq-col" id="cq-form-col"></div>
                    <div class="cq-col" id="cq-preview-col">
                        <div class="cq-preview-head">
                            <strong>Live Preview</strong>
                            <div style="display:flex;gap:6px;">
                                <button type="button" class="btn-secondary btn-sm" id="cq-roll-preview-btn">🎲 Roll Variables</button>
                                <button type="button" class="btn-secondary btn-sm" id="cq-refresh-preview-btn">↻ Preview</button>
                            </div>
                        </div>
                        <div id="cq-preview-status" class="cq-preview-status">Updates automatically as you type.</div>
                        <div id="cq-preview-output" class="cq-preview-box">
                            <p style="color:#64748b;margin:0;">Start typing your question to see a live preview, or click a template to begin quickly.</p>
                        </div>
                    </div>
                </div>
                <div class="cq-modal-footer">
                    <div id="cq-editor-error" class="cq-error" role="alert" style="margin-right:auto;"></div>
                    <button type="button" class="btn-secondary" id="cq-cancel-btn">Cancel</button>
                    <button type="button" class="btn-primary" id="cq-save-btn">Save Question</button>
                </div>
            </div>
        `;
        document.body.appendChild(dialog);
        return dialog;
    }

    const CustomQuestionEditor = {
        _helpers: {
            isInsideInlineMath,
            findEnclosingInlineMath,
            insertMathSnippet,
            formatBoldSelection,
            parsePastedGrid,
            computeAutoTotalsGrid,
            formulaToLatex,
            formulaToSubstitutedLatex,
            autoDraftSolution,
            hydrateTableGrid,
            serializeTableGrid,
        },
        open({ question = null, getAuthHeaders, onSaved } = {}) {
            const dialog = ensureDialog();
            const state = createBlankState(question);
            let previewSeed = Math.floor(100000000 + Math.random() * 899999999);
            let previewRequestSeq = 0;
            let localPreviewTimer = null;
            let serverPreviewTimer = null;
            let varChipContainers = [];

            const titleEl = dialog.querySelector('#cq-editor-title');
            const formCol = dialog.querySelector('#cq-form-col');
            const previewOut = dialog.querySelector('#cq-preview-output');
            const previewStatusEl = dialog.querySelector('#cq-preview-status');
            const errEl = dialog.querySelector('#cq-editor-error');
            const saveBtn = dialog.querySelector('#cq-save-btn');
            const rollBtn = dialog.querySelector('#cq-roll-preview-btn');
            const refreshBtn = dialog.querySelector('#cq-refresh-preview-btn');

            if (titleEl) titleEl.textContent = state.id ? 'Edit Custom Question' : 'Create Custom Question';
            if (saveBtn) saveBtn.textContent = state.id ? 'Save Changes' : 'Save Question';

            const showErr = msg => {
                errEl.textContent = msg || '';
                errEl.style.display = msg ? 'block' : 'none';
            };
            const setPreviewStatus = (msg, tone = '') => {
                if (!previewStatusEl) return;
                previewStatusEl.textContent = msg || '';
                previewStatusEl.className = 'cq-preview-status' + (tone ? ` cq-preview-status-${tone}` : '');
            };
            showErr('');

            const populateVarChips = (container, textarea, onAfterInsert) => {
                container.replaceChildren();
                state.variables
                    .map(v => String(v.name || '').trim())
                    .filter(Boolean)
                    .forEach(name => {
                        const b = document.createElement('button');
                        b.type = 'button';
                        b.className = 'cq-chip-btn cq-chip-var';
                        b.textContent = `{{${name}}}`;
                        b.title = `Insert dynamic variable {{${name}}}`;
                        b.addEventListener('click', () => {
                            insertAtCursor(textarea, `{{${name}}}`);
                            onAfterInsert(textarea.value);
                        });
                        container.appendChild(b);
                    });
            };

            const refreshAllVarChips = () => {
                varChipContainers.forEach(({ container, textarea, onAfterInsert }) => {
                    populateVarChips(container, textarea, onAfterInsert);
                });
            };

            const openEquationPopover = ({ initialLatex = '', onInsert }) => {
                const existing = dialog.querySelector('.cq-eq-backdrop');
                if (existing) existing.remove();

                const backdrop = document.createElement('div');
                backdrop.className = 'cq-eq-backdrop';
                backdrop.setAttribute('role', 'dialog');
                backdrop.setAttribute('aria-modal', 'true');
                backdrop.setAttribute('aria-label', 'Insert Math Equation');

                const pop = document.createElement('div');
                pop.className = 'cq-eq-popover';

                const head = document.createElement('div');
                head.style.cssText = 'display:flex;align-items:center;justify-content:space-between;gap:8px;';
                const hTitle = document.createElement('strong');
                hTitle.textContent = initialLatex ? 'Edit Equation' : 'Insert Equation';
                const closePopBtn = document.createElement('button');
                closePopBtn.type = 'button';
                closePopBtn.className = 'btn-secondary btn-sm';
                closePopBtn.textContent = '✕';
                head.append(hTitle, closePopBtn);

                const mfWrap = document.createElement('div');
                mfWrap.className = 'cq-eq-mf-wrap';
                const hasMathField = Boolean(window.customElements && typeof window.customElements.get === 'function' && window.customElements.get('math-field'));
                let inputEl;
                const previewDiv = document.createElement('div');
                previewDiv.className = 'cq-eq-preview';

                const updateEqPreview = () => {
                    const val = String(inputEl.value || '').trim();
                    if (!val) {
                        previewDiv.innerHTML = '<span style="color:#94a3b8;font-size:0.84rem;">Equation preview appears here</span>';
                        return;
                    }
                    previewDiv.textContent = `\\(${val}\\)`;
                    renderKaTeXIfReady(previewDiv);
                };

                if (hasMathField) {
                    inputEl = document.createElement('math-field');
                    inputEl.mathVirtualKeyboardPolicy = 'manual';
                    inputEl.value = initialLatex;
                    inputEl.setAttribute('aria-label', 'Visual equation editor');
                    inputEl.addEventListener('input', updateEqPreview);
                } else {
                    inputEl = document.createElement('input');
                    inputEl.type = 'text';
                    inputEl.style.cssText = 'width:100%;border:0;outline:none;font-family:ui-monospace,monospace;font-size:0.95rem;';
                    inputEl.placeholder = 'e.g. \\hat{p} = \\frac{x}{n}';
                    inputEl.value = initialLatex;
                    inputEl.addEventListener('input', updateEqPreview);
                }
                mfWrap.appendChild(inputEl);

                const keypad = document.createElement('div');
                keypad.className = 'cq-eq-keypad';
                const keys = [
                    ['a/b', '\\frac{#0}{#?}', '\\frac{a}{b}'],
                    ['√', '\\sqrt{#0}', '\\sqrt{x}'],
                    ['x²', '#0^{2}', 'x^{2}'],
                    ['xᵢ', '#0_{i}', 'x_{i}'],
                    ['p̂', '\\hat{p}', '\\hat{p}'],
                    ['x̄', '\\bar{x}', '\\bar{x}'],
                    ['μ', '\\mu', '\\mu'],
                    ['σ', '\\sigma', '\\sigma'],
                    ['s', 's', 's'],
                    ['χ²', '\\chi^2', '\\chi^2'],
                    ['H₀', 'H_0', 'H_0'],
                    ['Hₐ', 'H_a', 'H_a'],
                    ['α', '\\alpha', '\\alpha'],
                    ['±', '\\pm', '\\pm'],
                    ['≤', '\\le', '\\le'],
                    ['≥', '\\ge', '\\ge'],
                    ['≠', '\\ne', '\\ne'],
                    ['∩', '\\cap', '\\cap'],
                    ['|', '\\mid', '\\mid'],
                ];
                const insertKey = (mfSnip, plainSnip) => {
                    if (hasMathField && typeof inputEl.executeCommand === 'function') {
                        inputEl.executeCommand(['insert', mfSnip]);
                        inputEl.focus();
                    } else {
                        insertAtCursor(inputEl, plainSnip);
                    }
                    updateEqPreview();
                };
                keys.forEach(([lbl, mfSnip, plainSnip]) => {
                    const kb = document.createElement('button');
                    kb.type = 'button';
                    kb.className = 'cq-chip-btn';
                    kb.textContent = lbl;
                    kb.addEventListener('click', () => insertKey(mfSnip, plainSnip));
                    keypad.appendChild(kb);
                });
                state.variables
                    .map(v => String(v.name || '').trim())
                    .filter(Boolean)
                    .forEach(name => {
                        const vb = document.createElement('button');
                        vb.type = 'button';
                        vb.className = 'cq-chip-btn cq-chip-var';
                        vb.textContent = `{{${name}}}`;
                        vb.addEventListener('click', () => insertKey(`{{${name}}}`, `{{${name}}}`));
                        keypad.appendChild(vb);
                    });

                const hint = document.createElement('div');
                hint.className = 'cq-field-hint';
                hint.textContent = hasMathField
                    ? 'Click keypad buttons or type naturally (like / for fractions or ^ for exponents). Click Insert Equation when done.'
                    : 'Visual math keypad is loading; you can type or click buttons above to build your equation.';

                const actions = document.createElement('div');
                actions.style.cssText = 'display:flex;justify-content:flex-end;gap:8px;';
                const cancelBtn = document.createElement('button');
                cancelBtn.type = 'button';
                cancelBtn.className = 'btn-secondary btn-sm';
                cancelBtn.textContent = 'Cancel';
                const insertBtn = document.createElement('button');
                insertBtn.type = 'button';
                insertBtn.className = 'btn-primary btn-sm';
                insertBtn.textContent = initialLatex ? 'Update Equation' : 'Insert Equation';
                actions.append(cancelBtn, insertBtn);

                const closePop = () => {
                    dialog.removeEventListener('keydown', onEsc, true);
                    backdrop.remove();
                };
                const onEsc = e => {
                    if (e.key === 'Escape') {
                        e.stopPropagation();
                        e.preventDefault();
                        closePop();
                    }
                };
                closePopBtn.onclick = closePop;
                cancelBtn.onclick = closePop;
                backdrop.addEventListener('click', e => {
                    if (e.target === backdrop) closePop();
                });
                insertBtn.onclick = () => {
                    const latex = String(inputEl.value || '').trim();
                    closePop();
                    if (latex) onInsert(latex);
                };

                pop.append(head, mfWrap, keypad, previewDiv, hint, actions);
                backdrop.appendChild(pop);
                dialog.appendChild(backdrop);
                dialog.addEventListener('keydown', onEsc, true);
                updateEqPreview();
                setTimeout(() => { if (typeof inputEl.focus === 'function') inputEl.focus(); }, 0);
            };

            const buildRichToolbar = (textarea, onAfterChange, opts = {}) => {
                const bar = document.createElement('div');
                bar.className = 'cq-toolbar';

                const row1 = document.createElement('div');
                row1.className = 'cq-toolbar-row';

                const eqBtn = document.createElement('button');
                eqBtn.type = 'button';
                eqBtn.className = 'cq-chip-btn cq-chip-accent';
                eqBtn.textContent = 'ƒx Equation';
                eqBtn.title = 'Open visual equation builder (click inside an existing equation to edit it)';
                eqBtn.addEventListener('click', () => {
                    const pos = typeof textarea.selectionStart === 'number' ? textarea.selectionStart : textarea.value.length;
                    const enclosing = findEnclosingInlineMath(textarea.value, pos);
                    openEquationPopover({
                        initialLatex: enclosing ? enclosing.inner : '',
                        onInsert: latex => {
                            if (enclosing) {
                                const val = String(textarea.value || '');
                                const replacement = `\\(${latex}\\)`;
                                textarea.value = val.slice(0, enclosing.start) + replacement + val.slice(enclosing.end);
                                textarea.focus();
                                if (typeof textarea.setSelectionRange === 'function') {
                                    const caret = enclosing.start + replacement.length;
                                    textarea.setSelectionRange(caret, caret);
                                }
                            } else {
                                insertAtCursor(textarea, `\\(${latex}\\)`);
                            }
                            onAfterChange(textarea.value);
                        },
                    });
                });
                row1.appendChild(eqBtn);

                const boldBtn = document.createElement('button');
                boldBtn.type = 'button';
                boldBtn.className = 'cq-chip-btn';
                boldBtn.style.fontWeight = '700';
                boldBtn.textContent = 'B';
                boldBtn.title = 'Bold selected text';
                boldBtn.addEventListener('click', () => {
                    formatBoldSelection(textarea);
                    onAfterChange(textarea.value);
                });
                row1.appendChild(boldBtn);

                if (opts.allowMultiPart) {
                    const partsBtn = document.createElement('button');
                    partsBtn.type = 'button';
                    partsBtn.className = 'cq-chip-btn';
                    partsBtn.textContent = '(a)(b)';
                    partsBtn.title = 'Insert multi-part AP labels';
                    partsBtn.addEventListener('click', () => {
                        insertAtCursor(textarea, '\n\n**(a)** \n**(b)** \n**(c)** ');
                        onAfterChange(textarea.value);
                    });
                    row1.appendChild(partsBtn);
                }

                const symDefs = [
                    ['p̂', '\\hat{p}', {}],
                    ['x̄', '\\bar{x}', {}],
                    ['μ', '\\mu', {}],
                    ['σ', '\\sigma', {}],
                    ['H₀', 'H_0', {}],
                    ['Hₐ', 'H_a', {}],
                    ['α', '\\alpha', {}],
                    ['χ²', '\\chi^2', {}],
                    ['a/b', '', { template: 'frac' }],
                    ['√', '', { template: 'sqrt' }],
                    ['±', '\\pm', {}],
                    ['≤', '\\le', {}],
                    ['≥', '\\ge', {}],
                    ['≠', '\\ne', {}],
                ];
                symDefs.forEach(([lbl, latex, symOpts]) => {
                    const b = document.createElement('button');
                    b.type = 'button';
                    b.className = 'cq-chip-btn';
                    b.textContent = lbl;
                    b.title = `Insert ${lbl} (auto-wraps in math mode when needed)`;
                    b.addEventListener('click', () => {
                        insertMathSnippet(textarea, latex, symOpts);
                        onAfterChange(textarea.value);
                    });
                    row1.appendChild(b);
                });

                const varWrap = document.createElement('span');
                varWrap.style.cssText = 'display:inline-flex;flex-wrap:wrap;gap:4px;';
                populateVarChips(varWrap, textarea, onAfterChange);
                varChipContainers.push({ container: varWrap, textarea, onAfterInsert: onAfterChange });
                row1.appendChild(varWrap);
                bar.appendChild(row1);

                if (opts.showStemStarters || opts.showAutoDraft || opts.showSolutionFrames) {
                    const row2 = document.createElement('div');
                    row2.className = 'cq-toolbar-row';

                    if (opts.showStemStarters) {
                        const sel = document.createElement('select');
                        sel.className = 'cq-toolbar-select';
                        sel.setAttribute('aria-label', 'Insert prompt stem starter');
                        const defOpt = document.createElement('option');
                        defOpt.value = '';
                        defOpt.textContent = 'Insert stem starter…';
                        sel.appendChild(defOpt);
                        STEM_STARTERS.forEach((st, idx) => {
                            const o = document.createElement('option');
                            o.value = String(idx);
                            o.textContent = st.label;
                            sel.appendChild(o);
                        });
                        sel.addEventListener('change', () => {
                            if (sel.value === '') return;
                            const starter = STEM_STARTERS[Number(sel.value)];
                            sel.value = '';
                            if (!starter) return;
                            const sep = textarea.value.trim() ? '\n\n' : '';
                            insertAtCursor(textarea, sep + starter.text);
                            onAfterChange(textarea.value);
                        });
                        row2.appendChild(sel);
                    }

                    if (opts.showAutoDraft) {
                        const draftBtn = document.createElement('button');
                        draftBtn.type = 'button';
                        draftBtn.className = 'cq-chip-btn cq-chip-auto';
                        draftBtn.id = 'cq-auto-draft-sol-btn';
                        draftBtn.textContent = '✨ Auto-Draft Solution';
                        draftBtn.title = 'Deterministically generate an editable solution draft from your answer key (no AI)';
                        draftBtn.addEventListener('click', async () => {
                            if (String(textarea.value || '').trim()) {
                                const ok = typeof window.showConfirm === 'function'
                                    ? await window.showConfirm('Replace your current solution text with a fresh auto-draft built from the answer key?', {
                                        title: 'Auto-Draft Solution',
                                        confirmText: 'Replace Draft',
                                        cancelText: 'Keep Current',
                                    })
                                    : window.confirm('Replace your current solution text with a fresh auto-draft?');
                                if (!ok) return;
                            }
                            const drafted = autoDraftSolution(state);
                            textarea.value = drafted;
                            onAfterChange(drafted);
                            textarea.focus();
                        });
                        row2.appendChild(draftBtn);
                    }

                    if (opts.showSolutionFrames) {
                        const sel = document.createElement('select');
                        sel.className = 'cq-toolbar-select';
                        sel.setAttribute('aria-label', 'Insert AP Stats solution frame');
                        const defOpt = document.createElement('option');
                        defOpt.value = '';
                        defOpt.textContent = 'Insert solution frame…';
                        sel.appendChild(defOpt);
                        SOLUTION_FRAMES.forEach((fr, idx) => {
                            const o = document.createElement('option');
                            o.value = String(idx);
                            o.textContent = fr.label;
                            sel.appendChild(o);
                        });
                        sel.addEventListener('change', () => {
                            if (sel.value === '') return;
                            const frame = SOLUTION_FRAMES[Number(sel.value)];
                            sel.value = '';
                            if (!frame) return;
                            const sep = textarea.value.trim() ? '\n\n' : '';
                            insertAtCursor(textarea, sep + frame.text);
                            onAfterChange(textarea.value);
                        });
                        row2.appendChild(sel);
                    }

                    bar.appendChild(row2);
                }

                return bar;
            };

            const renderPreviewTableHtml = tableData => {
                if (!tableData || !Array.isArray(tableData.headers) || !tableData.headers.length) return '';
                const tbl = document.createElement('table');
                tbl.className = 'cq-preview-table';
                const thead = document.createElement('thead');
                const thRow = document.createElement('tr');
                tableData.headers.forEach(h => {
                    const th = document.createElement('th');
                    th.textContent = String(h ?? '');
                    thRow.appendChild(th);
                });
                thead.appendChild(thRow);
                tbl.appendChild(thead);
                const tbody = document.createElement('tbody');
                (tableData.rows || []).forEach(r => {
                    const tr = document.createElement('tr');
                    (r || []).forEach(c => {
                        const td = document.createElement('td');
                        td.textContent = String(c ?? '');
                        tr.appendChild(td);
                    });
                    tbody.appendChild(tr);
                });
                tbl.appendChild(tbody);
                return tbl;
            };

            const renderLocalPreview = () => {
                if (!state.prompt.trim() && !state.title.trim()) {
                    previewOut.innerHTML = '<p style="color:#64748b;margin:0;">Start typing your question to see a live preview, or click a template to begin quickly.</p>';
                    setPreviewStatus('Updates automatically as you type.');
                    return;
                }
                previewOut.replaceChildren();
                const titleH = document.createElement('div');
                titleH.style.cssText = 'font-weight:700;font-size:1rem;margin-bottom:8px;color:#0f172a;';
                titleH.textContent = state.title.trim() || 'Untitled Question';
                previewOut.appendChild(titleH);

                if (state.prompt.trim()) {
                    const pr = document.createElement('div');
                    pr.innerHTML = formatSafeHtmlLocal(state.prompt);
                    previewOut.appendChild(pr);
                }
                if (state.image_data_url) {
                    const img = document.createElement('img');
                    img.src = state.image_data_url;
                    img.alt = state.image_alt || 'Question image';
                    img.style.cssText = 'max-width:100%;height:auto;border-radius:6px;border:1px solid #cbd5e1;margin:8px 0;display:block;';
                    previewOut.appendChild(img);
                }
                if (state.chart_type) {
                    const badge = document.createElement('div');
                    badge.style.cssText = 'margin:8px 0;padding:6px 10px;border:1px dashed #94a3b8;border-radius:6px;background:#fff;font-size:0.8rem;color:#475569;';
                    badge.textContent = `📊 ${state.chart_type} chart (rendering SVG…)`;
                    previewOut.appendChild(badge);
                }
                const tblData = serializeTableGrid(state.table_grid);
                if (tblData) previewOut.appendChild(renderPreviewTableHtml(tblData));

                if (state.question_type === 'multiple_choice') {
                    const ul = document.createElement('ul');
                    ul.style.cssText = 'margin:8px 0 4px 18px;padding:0;font-size:0.86rem;';
                    state.mc_options.filter(o => String(o || '').trim()).forEach((o, idx) => {
                        const li = document.createElement('li');
                        li.textContent = idx === state.mc_correct_index ? `✓ ${o}` : o;
                        if (idx === state.mc_correct_index) li.style.fontWeight = '700';
                        ul.appendChild(li);
                    });
                    previewOut.appendChild(ul);
                } else if (state.question_type === 'multi_step') {
                    state.steps.forEach((s, idx) => {
                        const stDiv = document.createElement('div');
                        stDiv.style.cssText = 'background:#fff;border:1px solid #cbd5e1;border-radius:6px;padding:7px 10px;margin-top:8px;font-size:0.85rem;';
                        stDiv.innerHTML = `<strong>Step ${idx + 1}:</strong> ${escapeHtml(s.label || '')}`;
                        previewOut.appendChild(stDiv);
                    });
                } else if (state.question_type === 'free_response' && state.frq_exemplar.trim()) {
                    const kb = document.createElement('div');
                    kb.className = 'cq-preview-key';
                    kb.style.marginTop = '8px';
                    kb.textContent = `Model Response:\n${state.frq_exemplar}`;
                    previewOut.appendChild(kb);
                }
                if (state.solution.trim()) {
                    const sb = document.createElement('div');
                    sb.style.cssText = 'margin-top:10px;padding:8px 10px;border:1px solid #fde68a;background:#fefce8;border-radius:6px;font-size:0.84rem;';
                    sb.innerHTML = `<strong>Worked Solution:</strong><div style="margin-top:4px;">${formatSafeHtmlLocal(state.solution)}</div>`;
                    previewOut.appendChild(sb);
                }
                renderKaTeXIfReady(previewOut);
            };

            const runPreview = async (reroll = false, { silent = false } = {}) => {
                if (!silent) showErr('');
                if (reroll) previewSeed = Math.floor(100000000 + Math.random() * 899999999);
                const seq = ++previewRequestSeq;
                if (!silent) {
                    previewOut.innerHTML = '<p style="color:#64748b;margin:0;">Compiling preview…</p>';
                }
                setPreviewStatus('Updating preview…');
                try {
                    const payload = buildPayloadFromState(state);
                    const data = await CustomQuestionBank.previewDraft(
                        { ...payload, problem_seed: previewSeed, number_seed: previewSeed },
                        getAuthHeaders
                    );
                    if (seq !== previewRequestSeq) return;
                    previewOut.replaceChildren();
                    const titleH = document.createElement('div');
                    titleH.style.cssText = 'font-weight:700;font-size:1rem;margin-bottom:8px;color:#0f172a;';
                    titleH.textContent = data.title || payload.title || 'Preview';
                    previewOut.appendChild(titleH);

                    if (data.prompt) {
                        const pr = document.createElement('div');
                        pr.innerHTML = data.prompt;
                        previewOut.appendChild(pr);
                    }
                    if (data.table_data && Array.isArray(data.table_data.headers)) {
                        previewOut.appendChild(renderPreviewTableHtml(data.table_data));
                    }
                    if (Array.isArray(data.steps) && data.steps.length) {
                        data.steps.forEach(s => {
                            const stDiv = document.createElement('div');
                            stDiv.style.cssText = 'background:#fff;border:1px solid #cbd5e1;border-radius:6px;padding:8px 10px;margin-top:8px;';
                            stDiv.innerHTML = `<strong>Step ${s.step_num}:</strong> ${escapeHtml(s.label || '')}`;
                            if (Array.isArray(s.fields?.[0]?.options) && s.fields[0].options.length) {
                                const ul = document.createElement('ul');
                                ul.style.cssText = 'margin:4px 0 4px 18px;padding:0;font-size:0.84rem;';
                                s.fields[0].options.forEach(o => { const li = document.createElement('li'); li.textContent = o; ul.appendChild(li); });
                                stDiv.appendChild(ul);
                            }
                            if (Array.isArray(s.expected) && s.expected.length) {
                                const kb = document.createElement('div');
                                kb.className = 'cq-preview-key';
                                kb.style.marginTop = '6px';
                                kb.textContent = `Key: ${s.expected.join(' | ')}`;
                                stDiv.appendChild(kb);
                            }
                            previewOut.appendChild(stDiv);
                        });
                    } else if (data.expected_answer) {
                        const kb = document.createElement('div');
                        kb.className = 'cq-preview-key';
                        kb.style.marginTop = '8px';
                        kb.textContent = `Model Response / Key:\n${data.expected_answer}`;
                        previewOut.appendChild(kb);
                    }
                    if (data.solution) {
                        const sb = document.createElement('div');
                        sb.style.cssText = 'margin-top:10px;padding:8px 10px;border:1px solid #fde68a;background:#fefce8;border-radius:6px;font-size:0.84rem;';
                        sb.innerHTML = `<strong>Worked Solution:</strong><div style="margin-top:4px;">${data.solution}</div>`;
                        previewOut.appendChild(sb);
                    }
                    renderKaTeXIfReady(previewOut);
                    setPreviewStatus('Live preview synced ✓', 'ok');
                } catch (err) {
                    if (seq !== previewRequestSeq) return;
                    if (silent) {
                        renderLocalPreview();
                        setPreviewStatus(`Still editing — ${err.message || 'finish required fields to verify key.'}`, 'warn');
                    } else {
                        previewOut.innerHTML = `<p style="color:#b91c1c;margin:0;">${escapeHtml(err.message || 'Could not compile preview.')}</p>`;
                        setPreviewStatus(err.message || 'Preview error', 'warn');
                    }
                }
            };

            const scheduleLivePreview = () => {
                if (localPreviewTimer) clearTimeout(localPreviewTimer);
                if (serverPreviewTimer) clearTimeout(serverPreviewTimer);
                localPreviewTimer = setTimeout(renderLocalPreview, 150);
                serverPreviewTimer = setTimeout(() => {
                    if (state.prompt.trim()) runPreview(false, { silent: true });
                }, 500);
            };

            const applyImageFile = async file => {
                showErr('');
                try {
                    const dataUrl = await compressImageFileToDataUrl(file);
                    state.image_data_url = dataUrl;
                    renderForm();
                    scheduleLivePreview();
                } catch (err) {
                    showErr(err.message || 'Could not process image.');
                }
            };

            const renderTableBuilder = tblDetails => {
                const body = tblDetails.querySelector('.cq-details-body');
                const sum = tblDetails.querySelector('summary');
                if (!body) return;
                body.replaceChildren();
                const hasGrid = Boolean(state.table_grid && Array.isArray(state.table_grid.headers) && state.table_grid.headers.length);
                if (sum) {
                    sum.textContent = hasGrid
                        ? `Data Table (${state.table_grid.rows.length} row${state.table_grid.rows.length === 1 ? '' : 's'} × ${state.table_grid.headers.length} col${state.table_grid.headers.length === 1 ? '' : 's'})`
                        : 'Data Table (Optional — Interactive Grid)';
                }

                const presetWrap = document.createElement('div');
                presetWrap.className = 'cq-chip-row';
                const pLbl = document.createElement('span');
                pLbl.style.cssText = 'font-size:0.76rem;color:#475569;align-self:center;font-weight:600;';
                pLbl.textContent = 'Presets:';
                presetWrap.appendChild(pLbl);
                TABLE_PRESETS.forEach(preset => {
                    const b = document.createElement('button');
                    b.type = 'button';
                    b.className = 'cq-chip-btn';
                    b.textContent = preset.label;
                    b.addEventListener('click', () => {
                        state.table_grid = {
                            headers: [...preset.grid.headers],
                            rows: preset.grid.rows.map(r => [...r]),
                        };
                        tblDetails.open = true;
                        renderTableBuilder(tblDetails);
                        scheduleLivePreview();
                    });
                    presetWrap.appendChild(b);
                });
                body.appendChild(presetWrap);

                if (!hasGrid) {
                    const tip = document.createElement('div');
                    tip.className = 'cq-field-hint';
                    tip.textContent = 'Pick a preset above to open the spreadsheet editor. You can paste straight from Excel or Google Sheets.';
                    body.appendChild(tip);
                    return;
                }

                const grid = state.table_grid;
                const ctrlRow = document.createElement('div');
                ctrlRow.style.cssText = 'display:flex;flex-wrap:wrap;gap:6px;align-items:center;';
                const mkCtrl = (txt, dis, fn, extraClass = '') => {
                    const b = document.createElement('button');
                    b.type = 'button';
                    b.className = `cq-chip-btn ${extraClass}`.trim();
                    b.textContent = txt;
                    b.disabled = dis;
                    b.addEventListener('click', fn);
                    return b;
                };
                ctrlRow.append(
                    mkCtrl('+ Row', grid.rows.length >= 30, () => {
                        grid.rows.push(grid.headers.map(() => ''));
                        renderTableBuilder(tblDetails);
                        scheduleLivePreview();
                    }),
                    mkCtrl('+ Column', grid.headers.length >= 12, () => {
                        grid.headers.push(`Col ${grid.headers.length + 1}`);
                        grid.rows.forEach(r => r.push(''));
                        renderTableBuilder(tblDetails);
                        scheduleLivePreview();
                    }),
                    mkCtrl('Σ Auto-Totals', grid.headers.length < 2 || !grid.rows.length, () => {
                        const updated = computeAutoTotalsGrid(grid);
                        if (updated) {
                            state.table_grid = updated;
                            renderTableBuilder(tblDetails);
                            scheduleLivePreview();
                        }
                    }, 'cq-chip-auto'),
                    mkCtrl('Clear Table', false, () => {
                        state.table_grid = null;
                        renderTableBuilder(tblDetails);
                        scheduleLivePreview();
                    })
                );
                body.appendChild(ctrlRow);

                const tip = document.createElement('div');
                tip.className = 'cq-field-hint';
                tip.textContent = 'Tip: Paste from Excel/Google Sheets into any cell. Enter moves down; dynamic {{var}} works in cells.';
                body.appendChild(tip);

                const handlePasteIntoGrid = (event, targetRowIdx, targetColIdx, isHeader) => {
                    const raw = event?.clipboardData?.getData?.('text/plain');
                    if (!raw) return;
                    const parsed = parsePastedGrid(raw);
                    if (!parsed.length) return;
                    if (parsed.length === 1 && parsed[0].length <= 1) return;
                    event.preventDefault();

                    const pastedCols = parsed[0].length;
                    const neededCols = Math.min(12, targetColIdx + pastedCols);
                    while (grid.headers.length < neededCols) {
                        grid.headers.push(`Col ${grid.headers.length + 1}`);
                        grid.rows.forEach(r => r.push(''));
                    }
                    let startDataRow = targetRowIdx;
                    let dataSlice = parsed;
                    if (isHeader) {
                        for (let dc = 0; dc < pastedCols && targetColIdx + dc < 12; dc += 1) {
                            grid.headers[targetColIdx + dc] = parsed[0][dc];
                        }
                        dataSlice = parsed.slice(1);
                        startDataRow = 0;
                    }
                    const neededRows = Math.min(30, startDataRow + dataSlice.length);
                    while (grid.rows.length < neededRows) {
                        grid.rows.push(grid.headers.map(() => ''));
                    }
                    dataSlice.forEach((pRow, dr) => {
                        const rIdx = startDataRow + dr;
                        if (rIdx >= 30) return;
                        pRow.forEach((val, dc) => {
                            const cIdx = targetColIdx + dc;
                            if (cIdx >= 12) return;
                            grid.rows[rIdx][cIdx] = val;
                        });
                    });
                    renderTableBuilder(tblDetails);
                    scheduleLivePreview();
                };

                const scrollWrap = document.createElement('div');
                scrollWrap.className = 'cq-grid-scroll';
                const table = document.createElement('table');
                table.className = 'cq-grid-table';

                const thead = document.createElement('thead');
                const hRow = document.createElement('tr');
                grid.headers.forEach((hVal, cIdx) => {
                    const th = document.createElement('th');
                    const wrap = document.createElement('div');
                    wrap.className = 'cq-grid-hdr-wrap';
                    const inp = document.createElement('input');
                    inp.type = 'text';
                    inp.className = 'cq-grid-hdr-in';
                    inp.value = hVal;
                    inp.placeholder = cIdx === 0 ? '(Corner)' : `Col ${cIdx + 1}`;
                    inp.setAttribute('aria-label', `Header column ${cIdx + 1}`);
                    inp.addEventListener('input', () => {
                        grid.headers[cIdx] = inp.value;
                        scheduleLivePreview();
                    });
                    inp.addEventListener('paste', e => handlePasteIntoGrid(e, 0, cIdx, true));
                    const delCol = document.createElement('button');
                    delCol.type = 'button';
                    delCol.className = 'cq-grid-del-btn';
                    delCol.textContent = '✕';
                    delCol.title = 'Delete column';
                    delCol.disabled = grid.headers.length <= 1;
                    delCol.addEventListener('click', () => {
                        if (grid.headers.length <= 1) return;
                        grid.headers.splice(cIdx, 1);
                        grid.rows.forEach(r => r.splice(cIdx, 1));
                        renderTableBuilder(tblDetails);
                        scheduleLivePreview();
                    });
                    wrap.append(inp, delCol);
                    th.appendChild(wrap);
                    hRow.appendChild(th);
                });
                const cornerTh = document.createElement('th');
                cornerTh.className = 'cq-grid-corner';
                hRow.appendChild(cornerTh);
                thead.appendChild(hRow);
                table.appendChild(thead);

                const tbody = document.createElement('tbody');
                grid.rows.forEach((rowArr, rIdx) => {
                    const tr = document.createElement('tr');
                    grid.headers.forEach((_, cIdx) => {
                        const td = document.createElement('td');
                        const inp = document.createElement('input');
                        inp.type = 'text';
                        inp.className = 'cq-grid-cell-in';
                        inp.value = rowArr[cIdx] ?? '';
                        inp.dataset.r = String(rIdx);
                        inp.dataset.c = String(cIdx);
                        inp.setAttribute('aria-label', `Row ${rIdx + 1} column ${cIdx + 1}`);
                        inp.addEventListener('input', () => {
                            grid.rows[rIdx][cIdx] = inp.value;
                            scheduleLivePreview();
                        });
                        inp.addEventListener('keydown', e => {
                            if (e.key === 'Enter') {
                                e.preventDefault();
                                if (rIdx + 1 < grid.rows.length) {
                                    const nextIn = tbody.querySelector(`input[data-r="${rIdx + 1}"][data-c="${cIdx}"]`);
                                    if (nextIn) nextIn.focus();
                                } else if (grid.rows.length < 30) {
                                    grid.rows.push(grid.headers.map(() => ''));
                                    renderTableBuilder(tblDetails);
                                    const nextIn = tblDetails.querySelector(`input[data-r="${rIdx + 1}"][data-c="${cIdx}"]`);
                                    if (nextIn) nextIn.focus();
                                    scheduleLivePreview();
                                }
                            }
                        });
                        inp.addEventListener('paste', e => handlePasteIntoGrid(e, rIdx, cIdx, false));
                        td.appendChild(inp);
                        tr.appendChild(td);
                    });
                    const delTd = document.createElement('td');
                    delTd.className = 'cq-grid-del-col';
                    const delRow = document.createElement('button');
                    delRow.type = 'button';
                    delRow.className = 'cq-grid-del-btn';
                    delRow.textContent = '✕';
                    delRow.title = 'Delete row';
                    delRow.addEventListener('click', () => {
                        grid.rows.splice(rIdx, 1);
                        renderTableBuilder(tblDetails);
                        scheduleLivePreview();
                    });
                    delTd.appendChild(delRow);
                    tr.appendChild(delTd);
                    tbody.appendChild(tr);
                });
                table.appendChild(tbody);
                scrollWrap.appendChild(table);
                body.appendChild(scrollWrap);
            };

            const renderForm = () => {
                formCol.replaceChildren();
                varChipContainers = [];

                if (!state.id) {
                    const tplBar = document.createElement('div');
                    tplBar.className = 'cq-details';
                    tplBar.style.cssText = 'background:#eff6ff;border-color:#bfdbfe;';
                    const tplHead = document.createElement('div');
                    tplHead.style.cssText = 'font-size:0.8rem;font-weight:700;color:#1e40af;margin-bottom:6px;';
                    tplHead.textContent = 'Start from a Template (Optional):';
                    const tplRow = document.createElement('div');
                    tplRow.className = 'cq-chip-row';
                    STARTER_TEMPLATES.forEach(tpl => {
                        const btn = document.createElement('button');
                        btn.type = 'button';
                        btn.className = 'cq-chip-btn';
                        btn.style.cssText = 'background:#fff;border-color:#93c5fd;color:#1e3a8a;padding:4px 8px;';
                        btn.textContent = tpl.label;
                        btn.addEventListener('click', () => {
                            Object.assign(state, createBlankState({
                                title: tpl.title,
                                category: tpl.category,
                                question_type: tpl.question_type,
                                definition: JSON.parse(JSON.stringify(tpl.definition)),
                            }));
                            renderForm();
                            runPreview(false);
                        });
                        tplRow.appendChild(btn);
                    });
                    tplBar.append(tplHead, tplRow);
                    formCol.appendChild(tplBar);
                }

                const metaRow = document.createElement('div');
                metaRow.className = 'cq-grid-2';
                metaRow.innerHTML = `
                    <div class="cq-field">
                        <label for="cq-title-input">Question Title *</label>
                        <input id="cq-title-input" type="text" maxlength="180" placeholder="e.g. AP Unit 4 Quiz — Sampling Bias">
                    </div>
                    <div class="cq-field">
                        <label for="cq-category-input">Category</label>
                        <input id="cq-category-input" type="text" maxlength="80" list="cq-category-datalist" placeholder="Teacher Created">
                        <datalist id="cq-category-datalist">${CATEGORY_SUGGESTIONS.map(c => `<option value="${escapeHtml(c)}"></option>`).join('')}</datalist>
                    </div>
                `;
                formCol.appendChild(metaRow);
                const titleInput = metaRow.querySelector('#cq-title-input');
                titleInput.value = state.title;
                titleInput.addEventListener('input', () => { state.title = titleInput.value; scheduleLivePreview(); });
                const catInput = metaRow.querySelector('#cq-category-input');
                catInput.value = state.category;
                catInput.addEventListener('input', () => { state.category = catInput.value; });

                const typeField = document.createElement('div');
                typeField.className = 'cq-field';
                typeField.innerHTML = `
                    <label for="cq-type-select">Question Type</label>
                    <select id="cq-type-select">
                        <option value="numeric">Numeric / Formula Answer</option>
                        <option value="multiple_choice">Multiple Choice</option>
                        <option value="multi_step">Multi-Step (Mixed Numeric / MC / Short Text)</option>
                        <option value="free_response">Free Response (FRQ)</option>
                    </select>
                `;
                const typeSel = typeField.querySelector('#cq-type-select');
                typeSel.value = state.question_type;
                typeSel.addEventListener('change', () => {
                    state.question_type = typeSel.value;
                    renderForm();
                    scheduleLivePreview();
                });
                formCol.appendChild(typeField);

                // Smart Prompt Field + Visual Equation Builder
                const promptField = document.createElement('div');
                promptField.className = 'cq-field';
                const promptLbl = document.createElement('label');
                promptLbl.htmlFor = 'cq-prompt-input';
                promptLbl.textContent = 'Prompt *';
                const promptHint = document.createElement('div');
                promptHint.className = 'cq-field-hint';
                promptHint.textContent = 'Use ƒx Equation or click math buttons below — formulas auto-format with no LaTeX typing required.';
                const promptTa = document.createElement('textarea');
                promptTa.id = 'cq-prompt-input';
                promptTa.rows = 4;
                promptTa.placeholder = 'Write your problem prompt here, or choose a stem starter above…';
                promptTa.value = state.prompt;
                promptTa.addEventListener('input', () => { state.prompt = promptTa.value; scheduleLivePreview(); });
                const promptBar = buildRichToolbar(
                    promptTa,
                    val => { state.prompt = val; scheduleLivePreview(); },
                    { allowMultiPart: true, showStemStarters: true }
                );
                promptField.append(promptLbl, promptHint, promptBar, promptTa);
                formCol.appendChild(promptField);

                // Dynamic Variables (optional)
                const varDetails = document.createElement('details');
                varDetails.className = 'cq-details';
                varDetails.open = state.variables.length > 0;
                const varSum = document.createElement('summary');
                varSum.textContent = `Dynamic Number Variables (Optional) — ${state.variables.length}`;
                const varBody = document.createElement('div');
                varBody.className = 'cq-details-body';
                state.variables.forEach((v, idx) => {
                    const card = document.createElement('div');
                    card.className = 'cq-subcard';
                    const head = document.createElement('div');
                    head.className = 'cq-subcard-head';
                    head.innerHTML = `<strong style="font-size:0.82rem;">Variable ${idx + 1}</strong>`;
                    const delBtn = document.createElement('button');
                    delBtn.type = 'button';
                    delBtn.className = 'btn-secondary btn-sm';
                    delBtn.textContent = 'Remove';
                    delBtn.addEventListener('click', () => {
                        state.variables.splice(idx, 1);
                        renderForm();
                        scheduleLivePreview();
                    });
                    head.appendChild(delBtn);
                    card.appendChild(head);

                    const row = document.createElement('div');
                    row.className = 'cq-grid-3';
                    row.innerHTML = `
                        <div class="cq-field"><label>Name</label><input type="text" class="cq-v-name" placeholder="n"></div>
                        <div class="cq-field"><label>Type</label>
                            <select class="cq-v-kind">
                                <option value="int">Integer</option>
                                <option value="float">Decimal</option>
                                <option value="choice">Choice List</option>
                            </select>
                        </div>
                        <div class="cq-field cq-v-extra"></div>
                    `;
                    const nameIn = row.querySelector('.cq-v-name');
                    nameIn.value = v.name || '';
                    nameIn.addEventListener('input', () => {
                        v.name = nameIn.value;
                        refreshAllVarChips();
                        scheduleLivePreview();
                    });
                    const kindSel = row.querySelector('.cq-v-kind');
                    kindSel.value = v.kind || 'int';
                    kindSel.addEventListener('change', () => {
                        v.kind = kindSel.value;
                        if (v.kind === 'choice') v.choices = '10, 20, 30';
                        else if (v.kind === 'float') { v.min = 0.2; v.max = 0.8; v.decimals = 2; }
                        else { v.min = 10; v.max = 50; v.step = 1; }
                        renderForm();
                        scheduleLivePreview();
                    });
                    card.appendChild(row);

                    const paramsRow = document.createElement('div');
                    paramsRow.className = v.kind === 'choice' ? 'cq-field' : 'cq-grid-3';
                    if (v.kind === 'choice') {
                        paramsRow.innerHTML = `<label>Comma-separated numeric choices</label><input type="text" class="cq-v-choices" placeholder="20, 30, 50, 100">`;
                        const ci = paramsRow.querySelector('.cq-v-choices');
                        ci.value = Array.isArray(v.choices) ? v.choices.join(', ') : (v.choices || '');
                        ci.addEventListener('input', () => { v.choices = ci.value; scheduleLivePreview(); });
                    } else if (v.kind === 'float') {
                        paramsRow.innerHTML = `
                            <div class="cq-field"><label>Min</label><input type="number" step="any" class="cq-v-min"></div>
                            <div class="cq-field"><label>Max</label><input type="number" step="any" class="cq-v-max"></div>
                            <div class="cq-field"><label>Decimals</label><input type="number" min="0" max="6" class="cq-v-dec"></div>
                        `;
                        paramsRow.querySelector('.cq-v-min').value = v.min ?? 0.2;
                        paramsRow.querySelector('.cq-v-max').value = v.max ?? 0.8;
                        paramsRow.querySelector('.cq-v-dec').value = v.decimals ?? 2;
                        paramsRow.querySelector('.cq-v-min').addEventListener('input', e => { v.min = e.target.value; scheduleLivePreview(); });
                        paramsRow.querySelector('.cq-v-max').addEventListener('input', e => { v.max = e.target.value; scheduleLivePreview(); });
                        paramsRow.querySelector('.cq-v-dec').addEventListener('input', e => { v.decimals = e.target.value; scheduleLivePreview(); });
                    } else {
                        paramsRow.innerHTML = `
                            <div class="cq-field"><label>Min</label><input type="number" step="1" class="cq-v-min"></div>
                            <div class="cq-field"><label>Max</label><input type="number" step="1" class="cq-v-max"></div>
                            <div class="cq-field"><label>Step</label><input type="number" min="1" step="1" class="cq-v-step"></div>
                        `;
                        paramsRow.querySelector('.cq-v-min').value = v.min ?? 10;
                        paramsRow.querySelector('.cq-v-max').value = v.max ?? 50;
                        paramsRow.querySelector('.cq-v-step').value = v.step ?? 1;
                        paramsRow.querySelector('.cq-v-min').addEventListener('input', e => { v.min = e.target.value; scheduleLivePreview(); });
                        paramsRow.querySelector('.cq-v-max').addEventListener('input', e => { v.max = e.target.value; scheduleLivePreview(); });
                        paramsRow.querySelector('.cq-v-step').addEventListener('input', e => { v.step = e.target.value; scheduleLivePreview(); });
                    }
                    card.appendChild(paramsRow);
                    varBody.appendChild(card);
                });
                const addVarBtn = document.createElement('button');
                addVarBtn.type = 'button';
                addVarBtn.className = 'btn-secondary btn-sm';
                addVarBtn.textContent = '+ Add Variable';
                addVarBtn.disabled = state.variables.length >= 8;
                addVarBtn.addEventListener('click', () => {
                    state.variables.push({ name: `v${state.variables.length + 1}`, kind: 'int', min: 10, max: 50, step: 1 });
                    renderForm();
                    scheduleLivePreview();
                });
                varBody.appendChild(addVarBtn);
                varDetails.append(varSum, varBody);
                formCol.appendChild(varDetails);

                // Interactive Visual Spreadsheet Data Table Builder
                const tblDetails = document.createElement('details');
                tblDetails.className = 'cq-details';
                tblDetails.open = Boolean(state.table_grid && state.table_grid.headers?.length);
                tblDetails.innerHTML = '<summary>Data Table (Optional — Interactive Grid)</summary><div class="cq-details-body"></div>';
                renderTableBuilder(tblDetails);
                formCol.appendChild(tblDetails);

                // Optional Image (Upload or Ctrl+V Paste)
                const imgDetails = document.createElement('details');
                imgDetails.className = 'cq-details';
                imgDetails.open = Boolean(state.image_data_url);
                const imgSum = document.createElement('summary');
                imgSum.textContent = state.image_data_url ? 'Image Attachment (Attached ✓)' : 'Image Attachment (Optional — Upload or Paste)';
                const imgBody = document.createElement('div');
                imgBody.className = 'cq-details-body';

                const imgNote = document.createElement('div');
                imgNote.className = 'cq-field-hint';
                imgNote.textContent = 'Upload a PNG/JPEG/WebP image or press Ctrl+V anywhere in this editor to paste a screenshot. Images are auto-resized (max 1200px wide, ≤ 450 KB).';
                const imgControls = document.createElement('div');
                imgControls.style.cssText = 'display:flex;align-items:center;gap:8px;flex-wrap:wrap;';
                const imgFileIn = document.createElement('input');
                imgFileIn.type = 'file';
                imgFileIn.id = 'cq-image-file-input';
                imgFileIn.accept = 'image/png,image/jpeg,image/webp';
                imgFileIn.style.fontSize = '0.82rem';
                imgFileIn.addEventListener('change', () => {
                    const f = imgFileIn.files?.[0];
                    if (f) applyImageFile(f);
                });
                imgControls.appendChild(imgFileIn);
                if (state.image_data_url) {
                    const rmImgBtn = document.createElement('button');
                    rmImgBtn.type = 'button';
                    rmImgBtn.className = 'btn-secondary btn-sm';
                    rmImgBtn.textContent = 'Remove Image';
                    rmImgBtn.addEventListener('click', () => {
                        state.image_data_url = '';
                        state.image_alt = '';
                        renderForm();
                        scheduleLivePreview();
                    });
                    imgControls.appendChild(rmImgBtn);
                }
                imgBody.append(imgNote, imgControls);
                if (state.image_data_url) {
                    const thumb = document.createElement('img');
                    thumb.src = state.image_data_url;
                    thumb.alt = state.image_alt || 'Attached image preview';
                    thumb.style.cssText = 'max-width:100%;max-height:180px;object-fit:contain;border:1px solid #cbd5e1;border-radius:6px;background:#fff;padding:4px;';
                    imgBody.appendChild(thumb);
                }
                const altWrap = document.createElement('div');
                altWrap.className = 'cq-field';
                altWrap.innerHTML = `<label for="cq-image-alt-input">Alt Text (accessibility description)</label><input type="text" id="cq-image-alt-input" maxlength="200" placeholder="e.g. Histogram showing right-skewed commute times">`;
                const altIn = altWrap.querySelector('#cq-image-alt-input');
                altIn.value = state.image_alt;
                altIn.addEventListener('input', () => { state.image_alt = altIn.value; });
                imgBody.appendChild(altWrap);
                imgDetails.append(imgSum, imgBody);
                formCol.appendChild(imgDetails);

                // Optional Built-In Chart (SVG)
                const chartDetails = document.createElement('details');
                chartDetails.className = 'cq-details';
                chartDetails.open = Boolean(state.chart_type);
                const chartSum = document.createElement('summary');
                chartSum.textContent = state.chart_type
                    ? `Built-In Chart (SVG — ${state.chart_type})`
                    : 'Built-In Chart (Optional SVG — Boxplot / Histogram / Dotplot / Scatterplot)';
                const chartBody = document.createElement('div');
                chartBody.className = 'cq-details-body';
                chartBody.innerHTML = `
                    <div class="cq-grid-2">
                        <div class="cq-field">
                            <label for="cq-chart-type">Chart Type</label>
                            <select id="cq-chart-type">
                                <option value="">None</option>
                                <option value="boxplot">Boxplot</option>
                                <option value="histogram">Histogram</option>
                                <option value="dotplot">Dotplot</option>
                                <option value="scatterplot">Scatterplot</option>
                            </select>
                        </div>
                        <div class="cq-field">
                            <label for="cq-chart-title">Chart Title</label>
                            <input type="text" id="cq-chart-title" maxlength="120" placeholder="e.g. Quiz Score Distribution">
                        </div>
                    </div>
                    <div class="cq-grid-2">
                        <div class="cq-field">
                            <label for="cq-chart-xlabel">X-Axis Label</label>
                            <input type="text" id="cq-chart-xlabel" maxlength="80" placeholder="e.g. Score (points)">
                        </div>
                        <div class="cq-field">
                            <label for="cq-chart-ylabel">Y-Axis Label (Histogram / Scatter)</label>
                            <input type="text" id="cq-chart-ylabel" maxlength="80" placeholder="e.g. Frequency or Height">
                        </div>
                    </div>
                    <div class="cq-field">
                        <label id="cq-chart-data-lbl" for="cq-chart-data"></label>
                        <textarea id="cq-chart-data" rows="3"></textarea>
                    </div>
                `;
                const ctSel = chartBody.querySelector('#cq-chart-type');
                ctSel.value = state.chart_type;
                ctSel.addEventListener('change', () => {
                    state.chart_type = ctSel.value;
                    renderForm();
                    scheduleLivePreview();
                });
                const cTitle = chartBody.querySelector('#cq-chart-title');
                cTitle.value = state.chart_title;
                cTitle.addEventListener('input', () => { state.chart_title = cTitle.value; scheduleLivePreview(); });
                const cX = chartBody.querySelector('#cq-chart-xlabel');
                cX.value = state.chart_x_label;
                cX.addEventListener('input', () => { state.chart_x_label = cX.value; scheduleLivePreview(); });
                const cY = chartBody.querySelector('#cq-chart-ylabel');
                cY.value = state.chart_y_label;
                cY.addEventListener('input', () => { state.chart_y_label = cY.value; scheduleLivePreview(); });
                const dataLbl = chartBody.querySelector('#cq-chart-data-lbl');
                const dataTa = chartBody.querySelector('#cq-chart-data');
                if (state.chart_type === 'scatterplot') {
                    dataLbl.textContent = 'Points (one x, y pair per line, 3–100 points)';
                    dataTa.placeholder = '1, 52\n2, 58\n3, 65\n4, 71';
                } else {
                    dataLbl.textContent = 'Numeric Values (comma or space separated, 3–100 values)';
                    dataTa.placeholder = '62, 68, 71, 74, 77, 81, 83, 89';
                }
                dataTa.value = state.chart_data_text;
                dataTa.addEventListener('input', () => { state.chart_data_text = dataTa.value; scheduleLivePreview(); });
                chartDetails.append(chartSum, chartBody);
                formCol.appendChild(chartDetails);

                // Type-specific answer config
                const ansCard = document.createElement('div');
                ansCard.className = 'cq-subcard';
                const ansTitle = document.createElement('strong');
                ansTitle.style.fontSize = '0.9rem';
                ansTitle.textContent = 'Answer Key & Grading';
                ansCard.appendChild(ansTitle);

                if (state.question_type === 'numeric') {
                    ansCard.insertAdjacentHTML('beforeend', `
                        <div class="cq-grid-2">
                            <div class="cq-field"><label>Answer Label</label><input type="text" id="cq-num-label" placeholder="Answer:"></div>
                            <div class="cq-field"><label>Input Style</label>
                                <select id="cq-num-mode">
                                    <option value="number">Numeric</option>
                                    <option value="math">Math Expression Toolbar</option>
                                </select>
                            </div>
                        </div>
                        <div class="cq-grid-2">
                            <div class="cq-field"><label>Expected Answer(s) * (comma-separated, or {{formula}})</label><input type="text" id="cq-num-expected" placeholder="e.g. 0.42 or {{x / n}}"></div>
                            <div class="cq-field"><label>Tolerance</label><input type="number" step="any" min="0" id="cq-num-tol" placeholder="0.005"></div>
                        </div>
                        <div class="cq-field"><label>Hint (Optional)</label><input type="text" id="cq-general-hint" placeholder="Reminder shown when hints are enabled"></div>
                    `);
                    ansCard.querySelector('#cq-num-label').value = state.num_input_label;
                    ansCard.querySelector('#cq-num-mode').value = state.num_input_mode;
                    ansCard.querySelector('#cq-num-expected').value = state.num_expected;
                    ansCard.querySelector('#cq-num-tol').value = state.num_tolerance;
                    ansCard.querySelector('#cq-general-hint').value = state.hint;
                    ansCard.querySelector('#cq-num-label').addEventListener('input', e => { state.num_input_label = e.target.value; scheduleLivePreview(); });
                    ansCard.querySelector('#cq-num-mode').addEventListener('change', e => { state.num_input_mode = e.target.value; });
                    ansCard.querySelector('#cq-num-expected').addEventListener('input', e => { state.num_expected = e.target.value; scheduleLivePreview(); });
                    ansCard.querySelector('#cq-num-tol').addEventListener('input', e => { state.num_tolerance = e.target.value; scheduleLivePreview(); });
                    ansCard.querySelector('#cq-general-hint').addEventListener('input', e => { state.hint = e.target.value; });
                } else if (state.question_type === 'multiple_choice') {
                    const lblDiv = document.createElement('div');
                    lblDiv.className = 'cq-field';
                    lblDiv.innerHTML = `<label>Question Label</label><input type="text" id="cq-mc-label" placeholder="Select the best answer:">`;
                    const lblIn = lblDiv.querySelector('#cq-mc-label');
                    lblIn.value = state.mc_input_label;
                    lblIn.addEventListener('input', () => { state.mc_input_label = lblIn.value; scheduleLivePreview(); });
                    ansCard.appendChild(lblDiv);

                    state.mc_options.forEach((opt, idx) => {
                        const row = document.createElement('div');
                        row.className = 'cq-row-inline';
                        const radio = document.createElement('input');
                        radio.type = 'radio';
                        radio.name = 'cq-mc-correct';
                        radio.checked = state.mc_correct_index === idx;
                        radio.title = 'Mark as correct answer';
                        radio.addEventListener('change', () => { state.mc_correct_index = idx; scheduleLivePreview(); });
                        const input = document.createElement('input');
                        input.type = 'text';
                        input.value = opt;
                        input.placeholder = `Option ${idx + 1}`;
                        input.style.flex = '1';
                        input.addEventListener('input', () => { state.mc_options[idx] = input.value; scheduleLivePreview(); });
                        const rm = document.createElement('button');
                        rm.type = 'button';
                        rm.className = 'btn-secondary btn-sm';
                        rm.textContent = '✕';
                        rm.disabled = state.mc_options.length <= 2;
                        rm.addEventListener('click', () => {
                            state.mc_options.splice(idx, 1);
                            if (state.mc_correct_index >= state.mc_options.length) state.mc_correct_index = 0;
                            renderForm();
                            scheduleLivePreview();
                        });
                        row.append(radio, input, rm);
                        ansCard.appendChild(row);
                    });
                    const ctrlRow = document.createElement('div');
                    ctrlRow.style.cssText = 'display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap;';
                    const addOptBtn = document.createElement('button');
                    addOptBtn.type = 'button';
                    addOptBtn.className = 'btn-secondary btn-sm';
                    addOptBtn.textContent = '+ Add Option';
                    addOptBtn.disabled = state.mc_options.length >= 8;
                    addOptBtn.addEventListener('click', () => {
                        state.mc_options.push('');
                        renderForm();
                    });
                    const shufLbl = document.createElement('label');
                    shufLbl.style.cssText = 'display:inline-flex;align-items:center;gap:6px;font-size:0.84rem;color:#334155;';
                    const shufChk = document.createElement('input');
                    shufChk.type = 'checkbox';
                    shufChk.checked = state.mc_shuffle;
                    shufChk.addEventListener('change', () => { state.mc_shuffle = shufChk.checked; });
                    shufLbl.append(shufChk, document.createTextNode('Shuffle options'));
                    ctrlRow.append(addOptBtn, shufLbl);
                    ansCard.appendChild(ctrlRow);

                    const hintDiv = document.createElement('div');
                    hintDiv.className = 'cq-field';
                    hintDiv.innerHTML = `<label>Hint (Optional)</label><input type="text" id="cq-general-hint">`;
                    hintDiv.querySelector('#cq-general-hint').value = state.hint;
                    hintDiv.querySelector('#cq-general-hint').addEventListener('input', e => { state.hint = e.target.value; });
                    ansCard.appendChild(hintDiv);
                } else if (state.question_type === 'multi_step') {
                    state.steps.forEach((step, sIdx) => {
                        const sc = document.createElement('div');
                        sc.className = 'cq-subcard';
                        sc.style.background = '#f8fafc';
                        const head = document.createElement('div');
                        head.className = 'cq-subcard-head';
                        head.innerHTML = `<strong style="font-size:0.85rem;">Step ${sIdx + 1}</strong>`;
                        const btns = document.createElement('div');
                        btns.style.cssText = 'display:flex;gap:4px;';
                        const mkBtn = (txt, dis, fn) => {
                            const b = document.createElement('button');
                            b.type = 'button'; b.className = 'btn-secondary btn-sm'; b.textContent = txt; b.disabled = dis;
                            b.addEventListener('click', fn); return b;
                        };
                        btns.append(
                            mkBtn('↑', sIdx === 0, () => { [state.steps[sIdx - 1], state.steps[sIdx]] = [state.steps[sIdx], state.steps[sIdx - 1]]; renderForm(); scheduleLivePreview(); }),
                            mkBtn('↓', sIdx === state.steps.length - 1, () => { [state.steps[sIdx], state.steps[sIdx + 1]] = [state.steps[sIdx + 1], state.steps[sIdx]]; renderForm(); scheduleLivePreview(); }),
                            mkBtn('✕', state.steps.length <= 1, () => { state.steps.splice(sIdx, 1); renderForm(); scheduleLivePreview(); })
                        );
                        head.appendChild(btns);
                        sc.appendChild(head);

                        const top = document.createElement('div');
                        top.className = 'cq-grid-2';
                        top.innerHTML = `
                            <div class="cq-field"><label>Step Label *</label><input type="text" class="cq-st-label" placeholder="e.g. Find the standard error"></div>
                            <div class="cq-field"><label>Step Type</label>
                                <select class="cq-st-type">
                                    <option value="numeric">Numeric / Formula</option>
                                    <option value="multiple_choice">Multiple Choice</option>
                                    <option value="short_text">Short Text</option>
                                </select>
                            </div>
                        `;
                        top.querySelector('.cq-st-label').value = step.label || '';
                        top.querySelector('.cq-st-label').addEventListener('input', e => { step.label = e.target.value; scheduleLivePreview(); });
                        top.querySelector('.cq-st-type').value = step.step_type || 'numeric';
                        top.querySelector('.cq-st-type').addEventListener('change', e => {
                            step.step_type = e.target.value;
                            if (!Array.isArray(step.options) || step.options.length < 2) step.options = ['', '', ''];
                            renderForm();
                            scheduleLivePreview();
                        });
                        sc.appendChild(top);

                        if (step.step_type === 'multiple_choice') {
                            (step.options || []).forEach((opt, oIdx) => {
                                const r = document.createElement('div');
                                r.className = 'cq-row-inline';
                                const rad = document.createElement('input');
                                rad.type = 'radio'; rad.name = `cq-st-mc-${sIdx}`; rad.checked = Number(step.correct_index) === oIdx;
                                rad.addEventListener('change', () => { step.correct_index = oIdx; scheduleLivePreview(); });
                                const oi = document.createElement('input');
                                oi.type = 'text'; oi.value = opt; oi.placeholder = `Option ${oIdx + 1}`; oi.style.flex = '1';
                                oi.addEventListener('input', () => { step.options[oIdx] = oi.value; scheduleLivePreview(); });
                                const rm = document.createElement('button');
                                rm.type = 'button'; rm.className = 'btn-secondary btn-sm'; rm.textContent = '✕';
                                rm.disabled = step.options.length <= 2;
                                rm.addEventListener('click', () => {
                                    step.options.splice(oIdx, 1);
                                    if (step.correct_index >= step.options.length) step.correct_index = 0;
                                    renderForm();
                                    scheduleLivePreview();
                                });
                                r.append(rad, oi, rm);
                                sc.appendChild(r);
                            });
                            const ao = document.createElement('button');
                            ao.type = 'button'; ao.className = 'btn-secondary btn-sm'; ao.textContent = '+ Add Option';
                            ao.disabled = step.options.length >= 8;
                            ao.addEventListener('click', () => { step.options.push(''); renderForm(); });
                            sc.appendChild(ao);
                        } else if (step.step_type === 'short_text') {
                            const f = document.createElement('div');
                            f.className = 'cq-field';
                            f.innerHTML = `<label>Accepted Text Answers * (comma-separated, case-insensitive)</label><input type="text" class="cq-st-exp" placeholder="e.g. reject H0, reject">`;
                            f.querySelector('.cq-st-exp').value = step.expected_text || '';
                            f.querySelector('.cq-st-exp').addEventListener('input', e => { step.expected_text = e.target.value; scheduleLivePreview(); });
                            sc.appendChild(f);
                        } else {
                            const f = document.createElement('div');
                            f.className = 'cq-grid-3';
                            f.innerHTML = `
                                <div class="cq-field"><label>Expected * (comma / {{expr}})</label><input type="text" class="cq-st-exp" placeholder="{{x / n}}"></div>
                                <div class="cq-field"><label>Tolerance</label><input type="number" step="any" min="0" class="cq-st-tol"></div>
                                <div class="cq-field"><label>Input Style</label>
                                    <select class="cq-st-mode"><option value="number">Numeric</option><option value="math">Math Toolbar</option></select>
                                </div>
                            `;
                            f.querySelector('.cq-st-exp').value = step.expected_text || '';
                            f.querySelector('.cq-st-tol').value = step.tolerance ?? '0.005';
                            f.querySelector('.cq-st-mode').value = step.input_mode || 'number';
                            f.querySelector('.cq-st-exp').addEventListener('input', e => { step.expected_text = e.target.value; scheduleLivePreview(); });
                            f.querySelector('.cq-st-tol').addEventListener('input', e => { step.tolerance = e.target.value; scheduleLivePreview(); });
                            f.querySelector('.cq-st-mode').addEventListener('change', e => { step.input_mode = e.target.value; });
                            sc.appendChild(f);
                        }
                        const hf = document.createElement('div');
                        hf.className = 'cq-field';
                        hf.innerHTML = `<label>Step Hint (Optional)</label><input type="text" class="cq-st-hint">`;
                        hf.querySelector('.cq-st-hint').value = step.hint || '';
                        hf.querySelector('.cq-st-hint').addEventListener('input', e => { step.hint = e.target.value; });
                        sc.appendChild(hf);
                        ansCard.appendChild(sc);
                    });
                    const addStepBtn = document.createElement('button');
                    addStepBtn.type = 'button';
                    addStepBtn.className = 'btn-secondary btn-sm';
                    addStepBtn.textContent = '+ Add Step';
                    addStepBtn.disabled = state.steps.length >= 10;
                    addStepBtn.addEventListener('click', () => {
                        state.steps.push({ label: '', step_type: 'numeric', expected_text: '', tolerance: '0.005', input_mode: 'number', placeholder: '', hint: '', options: ['', '', ''], correct_index: 0, shuffle_options: false });
                        renderForm();
                    });
                    ansCard.appendChild(addStepBtn);
                } else {
                    // free_response
                    const gm = document.createElement('div');
                    gm.className = 'cq-field';
                    gm.innerHTML = `
                        <label>Grading Mode</label>
                        <select id="cq-frq-mode">
                            <option value="teacher_review">Teacher Review (Manual scoring in Live &amp; Results)</option>
                            <option value="rubric_keywords">Keyword / Value Rubric Auto-Check</option>
                        </select>
                    `;
                    gm.querySelector('#cq-frq-mode').value = state.frq_grading_mode;
                    gm.querySelector('#cq-frq-mode').addEventListener('change', e => {
                        state.frq_grading_mode = e.target.value;
                        renderForm();
                        scheduleLivePreview();
                    });
                    ansCard.appendChild(gm);

                    if (state.frq_grading_mode === 'rubric_keywords') {
                        state.frq_criteria.forEach((crit, cIdx) => {
                            const cc = document.createElement('div');
                            cc.className = 'cq-subcard';
                            cc.style.background = '#f8fafc';
                            cc.innerHTML = `
                                <div class="cq-subcard-head"><strong style="font-size:0.83rem;">Criterion ${cIdx + 1}</strong><button type="button" class="btn-secondary btn-sm cq-rm-crit">✕</button></div>
                                <div class="cq-grid-2">
                                    <div class="cq-field"><label>Label *</label><input type="text" class="cq-c-lbl" placeholder="e.g. Context &amp; Conclusion"></div>
                                    <div class="cq-field"><label>Min Matches Required</label><input type="number" min="1" max="12" class="cq-c-min"></div>
                                </div>
                                <div class="cq-field"><label>Keywords / Numbers (comma-separated)</label><input type="text" class="cq-c-kw" placeholder="e.g. reject, evidence, 0.02"></div>
                            `;
                            cc.querySelector('.cq-rm-crit').disabled = state.frq_criteria.length <= 1;
                            cc.querySelector('.cq-rm-crit').addEventListener('click', () => {
                                state.frq_criteria.splice(cIdx, 1); renderForm(); scheduleLivePreview();
                            });
                            cc.querySelector('.cq-c-lbl').value = crit.label || '';
                            cc.querySelector('.cq-c-min').value = crit.min_matches || 1;
                            cc.querySelector('.cq-c-kw').value = crit.keywords_text || '';
                            cc.querySelector('.cq-c-lbl').addEventListener('input', e => { crit.label = e.target.value; scheduleLivePreview(); });
                            cc.querySelector('.cq-c-min').addEventListener('input', e => { crit.min_matches = e.target.value; scheduleLivePreview(); });
                            cc.querySelector('.cq-c-kw').addEventListener('input', e => { crit.keywords_text = e.target.value; scheduleLivePreview(); });
                            ansCard.appendChild(cc);
                        });
                        const addCritBtn = document.createElement('button');
                        addCritBtn.type = 'button'; addCritBtn.className = 'btn-secondary btn-sm'; addCritBtn.textContent = '+ Add Rubric Criterion';
                        addCritBtn.disabled = state.frq_criteria.length >= 6;
                        addCritBtn.addEventListener('click', () => {
                            state.frq_criteria.push({ label: '', keywords_text: '', min_matches: 1 });
                            renderForm();
                        });
                        ansCard.appendChild(addCritBtn);
                    }

                    const ex = document.createElement('div');
                    ex.className = 'cq-field';
                    const exLbl = document.createElement('label');
                    exLbl.htmlFor = 'cq-frq-exemplar';
                    exLbl.textContent = 'Model Exemplar / Answer Key';
                    const exTa = document.createElement('textarea');
                    exTa.id = 'cq-frq-exemplar';
                    exTa.rows = 3;
                    exTa.placeholder = 'Provide a model AP-quality response for teacher grading and released student review…';
                    exTa.value = state.frq_exemplar;
                    exTa.addEventListener('input', () => { state.frq_exemplar = exTa.value; scheduleLivePreview(); });
                    const exBar = buildRichToolbar(
                        exTa,
                        val => { state.frq_exemplar = val; scheduleLivePreview(); },
                        { showSolutionFrames: true }
                    );
                    ex.append(exLbl, exBar, exTa);
                    ansCard.appendChild(ex);

                    const ht = document.createElement('div');
                    ht.className = 'cq-field';
                    ht.innerHTML = `<label>Student Guidance Hint (Komorebi, Optional)</label><input type="text" id="cq-general-hint" placeholder="e.g. State your parameter, show your work, and answer in context.">`;
                    ht.querySelector('#cq-general-hint').value = state.hint;
                    ht.querySelector('#cq-general-hint').addEventListener('input', e => { state.hint = e.target.value; });
                    ansCard.appendChild(ht);
                }

                formCol.appendChild(ansCard);

                // Worked Solution / Explanation (with zero-AI Auto-Draft + Frames + Equation Builder)
                const solTa = document.createElement('textarea');
                solTa.id = 'cq-sol-input';
                solTa.rows = 4;
                solTa.placeholder = state.question_type === 'free_response'
                    ? 'Optional grading notes, rubric tips, or common mistakes…'
                    : 'Click ✨ Auto-Draft Solution to generate a starter walkthrough, or write your explanation here…';
                solTa.value = state.solution;
                solTa.addEventListener('input', () => { state.solution = solTa.value; scheduleLivePreview(); });
                const solBar = buildRichToolbar(
                    solTa,
                    val => { state.solution = val; scheduleLivePreview(); },
                    { showAutoDraft: true, showSolutionFrames: true }
                );

                if (state.question_type === 'free_response') {
                    const solDetails = document.createElement('details');
                    solDetails.className = 'cq-details';
                    solDetails.open = Boolean(state.solution.trim());
                    const solSum = document.createElement('summary');
                    solSum.textContent = 'Additional Explanation / Scoring Notes (Optional)';
                    const solBody = document.createElement('div');
                    solBody.className = 'cq-details-body';
                    const note = document.createElement('div');
                    note.className = 'cq-field-hint';
                    note.textContent = 'Students already see the Model Exemplar above when results are released. Use this box for extra scoring notes or common mistakes.';
                    solBody.append(note, solBar, solTa);
                    solDetails.append(solSum, solBody);
                    formCol.appendChild(solDetails);
                } else {
                    const solField = document.createElement('div');
                    solField.className = 'cq-field';
                    const solLbl = document.createElement('label');
                    solLbl.htmlFor = 'cq-sol-input';
                    solLbl.textContent = 'Worked Solution / Explanation (Optional)';
                    const solHint = document.createElement('div');
                    solHint.className = 'cq-field-hint';
                    solHint.textContent = 'Shown to teachers and after release/completion. Uses the formula and answer key above when you click ✨ Auto-Draft Solution.';
                    solField.append(solLbl, solHint, solBar, solTa);
                    formCol.appendChild(solField);
                }

                if (rollBtn) rollBtn.style.display = state.variables.length ? 'inline-flex' : 'none';
            };

            const closeDialog = () => {
                if (localPreviewTimer) clearTimeout(localPreviewTimer);
                if (serverPreviewTimer) clearTimeout(serverPreviewTimer);
                const eqOv = dialog.querySelector('.cq-eq-backdrop');
                if (eqOv) eqOv.remove();
                if (typeof dialog.close === 'function' && dialog.open) dialog.close();
            };

            dialog.querySelector('#cq-close-btn').onclick = closeDialog;
            dialog.querySelector('#cq-cancel-btn').onclick = closeDialog;
            dialog.onpaste = event => {
                const items = event?.clipboardData?.items;
                if (!items) return;
                for (let i = 0; i < items.length; i += 1) {
                    const item = items[i];
                    if (item && item.kind === 'file' && /^image\/(png|jpeg|webp)$/i.test(item.type)) {
                        const file = item.getAsFile();
                        if (file) {
                            event.preventDefault();
                            applyImageFile(file);
                            break;
                        }
                    }
                }
            };
            refreshBtn.onclick = () => runPreview(false, { silent: false });
            rollBtn.onclick = () => runPreview(true, { silent: false });
            saveBtn.onclick = async () => {
                showErr('');
                saveBtn.disabled = true;
                const orig = saveBtn.textContent;
                saveBtn.textContent = 'Saving…';
                try {
                    const payload = buildPayloadFromState(state);
                    const saved = state.id
                        ? await CustomQuestionBank.update(state.id, payload, getAuthHeaders)
                        : await CustomQuestionBank.create(payload, getAuthHeaders);
                    closeDialog();
                    if (typeof onSaved === 'function') await onSaved(saved, !state.id);
                } catch (err) {
                    showErr(err.message || 'Could not save custom question.');
                } finally {
                    saveBtn.disabled = false;
                    saveBtn.textContent = orig;
                }
            };

            renderForm();
            if (typeof dialog.showModal === 'function') {
                if (!dialog.open) dialog.showModal();
            } else {
                dialog.setAttribute('open', 'open');
            }
            if (state.id) {
                runPreview(false, { silent: false });
            } else {
                renderLocalPreview();
            }
        },
    };

    window.CustomQuestionBank = CustomQuestionBank;
    window.CustomQuestionEditor = CustomQuestionEditor;
})();
