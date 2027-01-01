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
                width: min(1240px, 96vw);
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
            .cq-modal-shell { display:flex; flex-direction:column; max-height:92vh; }
            .cq-modal-header {
                display:flex; align-items:center; justify-content:space-between; gap:12px;
                padding:14px 20px; background:#fff; border-bottom:1px solid #e2e8f0;
            }
            .cq-modal-header h2 { margin:0; font-size:1.15rem; color:#0f172a; }
            .cq-modal-body {
                display:grid; grid-template-columns: minmax(0, 1.2fr) minmax(0, 0.95fr);
                gap:16px; padding:16px 20px; overflow-y:auto; flex:1;
            }
            @media (max-width: 960px) {
                .cq-modal-body { grid-template-columns: 1fr; }
            }
            .cq-col {
                display:flex; flex-direction:column; gap:12px; min-width:0;
                background:#fff; border:1px solid #e2e8f0; border-radius:10px; padding:14px 16px;
            }
            .cq-field { display:flex; flex-direction:column; gap:4px; }
            .cq-field label { font-size:0.84rem; font-weight:600; color:#334155; }
            .cq-field input[type="text"], .cq-field input[type="number"], .cq-field select, .cq-field textarea {
                width:100%; box-sizing:border-box; padding:7px 10px; border:1px solid #cbd5e1;
                border-radius:6px; font:inherit; font-size:0.88rem; color:#0f172a; background:#fff;
            }
            .cq-field textarea { resize:vertical; min-height:70px; line-height:1.45; }
            .cq-grid-2 { display:grid; grid-template-columns:1fr 1fr; gap:10px; }
            .cq-grid-3 { display:grid; grid-template-columns:1.2fr 1fr 1fr; gap:8px; }
            @media (max-width: 640px) { .cq-grid-2, .cq-grid-3 { grid-template-columns:1fr; } }
            .cq-chip-row { display:flex; flex-wrap:wrap; gap:5px; }
            .cq-chip-btn {
                padding:3px 7px; font-size:0.75rem; border:1px solid #cbd5e1; border-radius:5px;
                background:#f8fafc; color:#334155; cursor:pointer; font-family:ui-monospace,monospace;
            }
            .cq-chip-btn:hover { background:#e2e8f0; }
            .cq-chip-var { background:#eff6ff; border-color:#93c5fd; color:#1d4ed8; }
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
        `;
        document.head.appendChild(style);
    }

    function escapeHtml(text) {
        const div = document.createElement('div');
        div.textContent = text == null ? '' : String(text);
        return div.innerHTML;
    }

    function insertAtCursor(el, snippet) {
        if (!el) return;
        const val = String(el.value || '');
        const start = typeof el.selectionStart === 'number' ? el.selectionStart : val.length;
        const end = typeof el.selectionEnd === 'number' ? el.selectionEnd : start;
        el.value = val.slice(0, start) + snippet + val.slice(end);
        el.focus();
        if (typeof el.setSelectionRange === 'function') {
            el.setSelectionRange(start + snippet.length, start + snippet.length);
        }
    }

    function parseTableTextarea(headersRaw, rowsRaw) {
        const headers = String(headersRaw || '').split(/[\t,]/).map(s => s.trim()).filter(Boolean);
        const lines = String(rowsRaw || '').split(/\r?\n/).map(l => l.trim()).filter(Boolean);
        if (!headers.length && !lines.length) return null;
        const rows = lines.map(line => line.split(/[\t,]/).map(c => c.trim()));
        return { headers, rows };
    }

    function formatTableForTextarea(tableData) {
        if (!tableData || !Array.isArray(tableData.headers)) return { headers: '', rows: '' };
        return {
            headers: tableData.headers.join(', '),
            rows: Array.isArray(tableData.rows) ? tableData.rows.map(r => (Array.isArray(r) ? r.join(', ') : String(r))).join('\n') : '',
        };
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

    function createBlankState(question) {
        const def = question?.definition || {};
        const qType = question?.question_type || 'numeric';
        const tbl = formatTableForTextarea(def.table_data);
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
            table_headers: tbl.headers,
            table_rows: tbl.rows,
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
            table_data: parseTableTextarea(state.table_headers, state.table_rows),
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
                        <div id="cq-preview-output" class="cq-preview-box">
                            <p style="color:#64748b;margin:0;">Fill in your question and click Preview to test rendering, formulas, and answer key.</p>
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
        open({ question = null, getAuthHeaders, onSaved } = {}) {
            const dialog = ensureDialog();
            const state = createBlankState(question);
            let previewSeed = Math.floor(100000000 + Math.random() * 899999999);

            const titleEl = dialog.querySelector('#cq-editor-title');
            const formCol = dialog.querySelector('#cq-form-col');
            const previewOut = dialog.querySelector('#cq-preview-output');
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
            showErr('');

            const renderVarChips = targetRow => {
                targetRow.replaceChildren();
                const promptTa = formCol.querySelector('#cq-prompt-input');
                [
                    ['\\( \\)', '\\(x\\)'],
                    ['p̂', '\\hat{p}'],
                    ['μ', '\\mu'],
                    ['x̄', '\\bar{x}'],
                    ['H₀', 'H_0'],
                    ['Hₐ', 'H_a'],
                    ['α', '\\alpha'],
                    ['a/b', '\\frac{a}{b}'],
                    ['√', '\\sqrt{}'],
                ].forEach(([lbl, snip]) => {
                    const b = document.createElement('button');
                    b.type = 'button';
                    b.className = 'cq-chip-btn';
                    b.textContent = lbl;
                    b.addEventListener('click', () => {
                        insertAtCursor(promptTa, snip);
                        state.prompt = promptTa.value;
                    });
                    targetRow.appendChild(b);
                });
                state.variables.filter(v => String(v.name || '').trim()).forEach(v => {
                    const b = document.createElement('button');
                    b.type = 'button';
                    b.className = 'cq-chip-btn cq-chip-var';
                    b.textContent = `{{${v.name}}}`;
                    b.addEventListener('click', () => {
                        insertAtCursor(promptTa, `{{${v.name}}}`);
                        state.prompt = promptTa.value;
                    });
                    targetRow.appendChild(b);
                });
            };

            const applyImageFile = async file => {
                showErr('');
                try {
                    const dataUrl = await compressImageFileToDataUrl(file);
                    state.image_data_url = dataUrl;
                    renderForm();
                    runPreview(false);
                } catch (err) {
                    showErr(err.message || 'Could not process image.');
                }
            };

            const renderForm = () => {
                formCol.replaceChildren();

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
                        btn.style.cssText = 'font-family:inherit;background:#fff;border-color:#93c5fd;color:#1e3a8a;padding:4px 8px;';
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
                titleInput.addEventListener('input', () => { state.title = titleInput.value; });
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
                });
                formCol.appendChild(typeField);

                const promptField = document.createElement('div');
                promptField.className = 'cq-field';
                const promptLbl = document.createElement('label');
                promptLbl.htmlFor = 'cq-prompt-input';
                promptLbl.textContent = 'Prompt * (Supports LaTeX \\(...\\) and optional {{var}} / {{formula}})';
                const chipRow = document.createElement('div');
                chipRow.className = 'cq-chip-row';
                const promptTa = document.createElement('textarea');
                promptTa.id = 'cq-prompt-input';
                promptTa.rows = 4;
                promptTa.placeholder = 'Write your problem prompt here…';
                promptTa.value = state.prompt;
                promptTa.addEventListener('input', () => { state.prompt = promptTa.value; });
                promptField.append(promptLbl, chipRow, promptTa);
                formCol.appendChild(promptField);
                renderVarChips(chipRow);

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
                        renderVarChips(chipRow);
                    });
                    const kindSel = row.querySelector('.cq-v-kind');
                    kindSel.value = v.kind || 'int';
                    kindSel.addEventListener('change', () => {
                        v.kind = kindSel.value;
                        if (v.kind === 'choice') v.choices = '10, 20, 30';
                        else if (v.kind === 'float') { v.min = 0.2; v.max = 0.8; v.decimals = 2; }
                        else { v.min = 10; v.max = 50; v.step = 1; }
                        renderForm();
                    });
                    card.appendChild(row);

                    const paramsRow = document.createElement('div');
                    paramsRow.className = v.kind === 'choice' ? 'cq-field' : 'cq-grid-3';
                    if (v.kind === 'choice') {
                        paramsRow.innerHTML = `<label>Comma-separated numeric choices</label><input type="text" class="cq-v-choices" placeholder="20, 30, 50, 100">`;
                        const ci = paramsRow.querySelector('.cq-v-choices');
                        ci.value = Array.isArray(v.choices) ? v.choices.join(', ') : (v.choices || '');
                        ci.addEventListener('input', () => { v.choices = ci.value; });
                    } else if (v.kind === 'float') {
                        paramsRow.innerHTML = `
                            <div class="cq-field"><label>Min</label><input type="number" step="any" class="cq-v-min"></div>
                            <div class="cq-field"><label>Max</label><input type="number" step="any" class="cq-v-max"></div>
                            <div class="cq-field"><label>Decimals</label><input type="number" min="0" max="6" class="cq-v-dec"></div>
                        `;
                        paramsRow.querySelector('.cq-v-min').value = v.min ?? 0.2;
                        paramsRow.querySelector('.cq-v-max').value = v.max ?? 0.8;
                        paramsRow.querySelector('.cq-v-dec').value = v.decimals ?? 2;
                        paramsRow.querySelector('.cq-v-min').addEventListener('input', e => { v.min = e.target.value; });
                        paramsRow.querySelector('.cq-v-max').addEventListener('input', e => { v.max = e.target.value; });
                        paramsRow.querySelector('.cq-v-dec').addEventListener('input', e => { v.decimals = e.target.value; });
                    } else {
                        paramsRow.innerHTML = `
                            <div class="cq-field"><label>Min</label><input type="number" step="1" class="cq-v-min"></div>
                            <div class="cq-field"><label>Max</label><input type="number" step="1" class="cq-v-max"></div>
                            <div class="cq-field"><label>Step</label><input type="number" min="1" step="1" class="cq-v-step"></div>
                        `;
                        paramsRow.querySelector('.cq-v-min').value = v.min ?? 10;
                        paramsRow.querySelector('.cq-v-max').value = v.max ?? 50;
                        paramsRow.querySelector('.cq-v-step').value = v.step ?? 1;
                        paramsRow.querySelector('.cq-v-min').addEventListener('input', e => { v.min = e.target.value; });
                        paramsRow.querySelector('.cq-v-max').addEventListener('input', e => { v.max = e.target.value; });
                        paramsRow.querySelector('.cq-v-step').addEventListener('input', e => { v.step = e.target.value; });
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
                });
                varBody.appendChild(addVarBtn);
                varDetails.append(varSum, varBody);
                formCol.appendChild(varDetails);

                // Optional Data Table
                const tblDetails = document.createElement('details');
                tblDetails.className = 'cq-details';
                tblDetails.open = Boolean(state.table_headers || state.table_rows);
                tblDetails.innerHTML = `
                    <summary>Data Table (Optional)</summary>
                    <div class="cq-details-body">
                        <div class="cq-field">
                            <label>Column Headers (comma or tab separated)</label>
                            <input type="text" id="cq-tbl-headers" placeholder="Group, Yes, No">
                        </div>
                        <div class="cq-field">
                            <label>Rows (one row per line, comma or tab separated)</label>
                            <textarea id="cq-tbl-rows" rows="3" placeholder="Treatment A, 35, 15&#10;Control, 22, 28"></textarea>
                        </div>
                    </div>
                `;
                const thIn = tblDetails.querySelector('#cq-tbl-headers');
                thIn.value = state.table_headers;
                thIn.addEventListener('input', () => { state.table_headers = thIn.value; });
                const trIn = tblDetails.querySelector('#cq-tbl-rows');
                trIn.value = state.table_rows;
                trIn.addEventListener('input', () => { state.table_rows = trIn.value; });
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
                imgNote.style.cssText = 'font-size:0.78rem;color:#475569;';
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
                        runPreview(false);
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
                });
                const cTitle = chartBody.querySelector('#cq-chart-title');
                cTitle.value = state.chart_title;
                cTitle.addEventListener('input', () => { state.chart_title = cTitle.value; });
                const cX = chartBody.querySelector('#cq-chart-xlabel');
                cX.value = state.chart_x_label;
                cX.addEventListener('input', () => { state.chart_x_label = cX.value; });
                const cY = chartBody.querySelector('#cq-chart-ylabel');
                cY.value = state.chart_y_label;
                cY.addEventListener('input', () => { state.chart_y_label = cY.value; });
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
                dataTa.addEventListener('input', () => { state.chart_data_text = dataTa.value; });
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
                    ansCard.querySelector('#cq-num-label').addEventListener('input', e => { state.num_input_label = e.target.value; });
                    ansCard.querySelector('#cq-num-mode').addEventListener('change', e => { state.num_input_mode = e.target.value; });
                    ansCard.querySelector('#cq-num-expected').addEventListener('input', e => { state.num_expected = e.target.value; });
                    ansCard.querySelector('#cq-num-tol').addEventListener('input', e => { state.num_tolerance = e.target.value; });
                    ansCard.querySelector('#cq-general-hint').addEventListener('input', e => { state.hint = e.target.value; });
                } else if (state.question_type === 'multiple_choice') {
                    const lblDiv = document.createElement('div');
                    lblDiv.className = 'cq-field';
                    lblDiv.innerHTML = `<label>Question Label</label><input type="text" id="cq-mc-label" placeholder="Select the best answer:">`;
                    const lblIn = lblDiv.querySelector('#cq-mc-label');
                    lblIn.value = state.mc_input_label;
                    lblIn.addEventListener('input', () => { state.mc_input_label = lblIn.value; });
                    ansCard.appendChild(lblDiv);

                    state.mc_options.forEach((opt, idx) => {
                        const row = document.createElement('div');
                        row.className = 'cq-row-inline';
                        const radio = document.createElement('input');
                        radio.type = 'radio';
                        radio.name = 'cq-mc-correct';
                        radio.checked = state.mc_correct_index === idx;
                        radio.title = 'Mark as correct answer';
                        radio.addEventListener('change', () => { state.mc_correct_index = idx; });
                        const input = document.createElement('input');
                        input.type = 'text';
                        input.value = opt;
                        input.placeholder = `Option ${idx + 1}`;
                        input.style.flex = '1';
                        input.addEventListener('input', () => { state.mc_options[idx] = input.value; });
                        const rm = document.createElement('button');
                        rm.type = 'button';
                        rm.className = 'btn-secondary btn-sm';
                        rm.textContent = '✕';
                        rm.disabled = state.mc_options.length <= 2;
                        rm.addEventListener('click', () => {
                            state.mc_options.splice(idx, 1);
                            if (state.mc_correct_index >= state.mc_options.length) state.mc_correct_index = 0;
                            renderForm();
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
                            mkBtn('↑', sIdx === 0, () => { [state.steps[sIdx - 1], state.steps[sIdx]] = [state.steps[sIdx], state.steps[sIdx - 1]]; renderForm(); }),
                            mkBtn('↓', sIdx === state.steps.length - 1, () => { [state.steps[sIdx], state.steps[sIdx + 1]] = [state.steps[sIdx + 1], state.steps[sIdx]]; renderForm(); }),
                            mkBtn('✕', state.steps.length <= 1, () => { state.steps.splice(sIdx, 1); renderForm(); })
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
                        top.querySelector('.cq-st-label').addEventListener('input', e => { step.label = e.target.value; });
                        top.querySelector('.cq-st-type').value = step.step_type || 'numeric';
                        top.querySelector('.cq-st-type').addEventListener('change', e => {
                            step.step_type = e.target.value;
                            if (!Array.isArray(step.options) || step.options.length < 2) step.options = ['', '', ''];
                            renderForm();
                        });
                        sc.appendChild(top);

                        if (step.step_type === 'multiple_choice') {
                            (step.options || []).forEach((opt, oIdx) => {
                                const r = document.createElement('div');
                                r.className = 'cq-row-inline';
                                const rad = document.createElement('input');
                                rad.type = 'radio'; rad.name = `cq-st-mc-${sIdx}`; rad.checked = Number(step.correct_index) === oIdx;
                                rad.addEventListener('change', () => { step.correct_index = oIdx; });
                                const oi = document.createElement('input');
                                oi.type = 'text'; oi.value = opt; oi.placeholder = `Option ${oIdx + 1}`; oi.style.flex = '1';
                                oi.addEventListener('input', () => { step.options[oIdx] = oi.value; });
                                const rm = document.createElement('button');
                                rm.type = 'button'; rm.className = 'btn-secondary btn-sm'; rm.textContent = '✕';
                                rm.disabled = step.options.length <= 2;
                                rm.addEventListener('click', () => {
                                    step.options.splice(oIdx, 1);
                                    if (step.correct_index >= step.options.length) step.correct_index = 0;
                                    renderForm();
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
                            f.querySelector('.cq-st-exp').addEventListener('input', e => { step.expected_text = e.target.value; });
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
                            f.querySelector('.cq-st-exp').addEventListener('input', e => { step.expected_text = e.target.value; });
                            f.querySelector('.cq-st-tol').addEventListener('input', e => { step.tolerance = e.target.value; });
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
                                state.frq_criteria.splice(cIdx, 1); renderForm();
                            });
                            cc.querySelector('.cq-c-lbl').value = crit.label || '';
                            cc.querySelector('.cq-c-min').value = crit.min_matches || 1;
                            cc.querySelector('.cq-c-kw').value = crit.keywords_text || '';
                            cc.querySelector('.cq-c-lbl').addEventListener('input', e => { crit.label = e.target.value; });
                            cc.querySelector('.cq-c-min').addEventListener('input', e => { crit.min_matches = e.target.value; });
                            cc.querySelector('.cq-c-kw').addEventListener('input', e => { crit.keywords_text = e.target.value; });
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
                    ex.innerHTML = `<label>Model Exemplar / Answer Key</label><textarea id="cq-frq-exemplar" rows="3" placeholder="Provide a model AP-quality response for teacher grading and released student review…"></textarea>`;
                    ex.querySelector('#cq-frq-exemplar').value = state.frq_exemplar;
                    ex.querySelector('#cq-frq-exemplar').addEventListener('input', e => { state.frq_exemplar = e.target.value; });
                    ansCard.appendChild(ex);

                    const ht = document.createElement('div');
                    ht.className = 'cq-field';
                    ht.innerHTML = `<label>Student Guidance Hint (Komorebi, Optional)</label><input type="text" id="cq-general-hint" placeholder="e.g. State your parameter, show your work, and answer in context.">`;
                    ht.querySelector('#cq-general-hint').value = state.hint;
                    ht.querySelector('#cq-general-hint').addEventListener('input', e => { state.hint = e.target.value; });
                    ansCard.appendChild(ht);
                }

                formCol.appendChild(ansCard);

                const solField = document.createElement('div');
                solField.className = 'cq-field';
                solField.innerHTML = `<label for="cq-sol-input">Worked Solution / Explanation (Optional)</label><textarea id="cq-sol-input" rows="3" placeholder="Shown to teachers and after release/completion…"></textarea>`;
                const solTa = solField.querySelector('#cq-sol-input');
                solTa.value = state.solution;
                solTa.addEventListener('input', () => { state.solution = solTa.value; });
                formCol.appendChild(solField);

                if (rollBtn) rollBtn.style.display = state.variables.length ? 'inline-flex' : 'none';
            };

            const runPreview = async (reroll = false) => {
                showErr('');
                if (reroll) previewSeed = Math.floor(100000000 + Math.random() * 899999999);
                previewOut.innerHTML = '<p style="color:#64748b;margin:0;">Compiling preview…</p>';
                try {
                    const payload = buildPayloadFromState(state);
                    const data = await CustomQuestionBank.previewDraft(
                        { ...payload, problem_seed: previewSeed, number_seed: previewSeed },
                        getAuthHeaders
                    );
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
                        const tbl = document.createElement('table');
                        tbl.className = 'cq-preview-table';
                        const thRow = document.createElement('tr');
                        data.table_data.headers.forEach(h => {
                            const th = document.createElement('th'); th.textContent = String(h); thRow.appendChild(th);
                        });
                        const thead = document.createElement('thead'); thead.appendChild(thRow); tbl.appendChild(thead);
                        const tbody = document.createElement('tbody');
                        (data.table_data.rows || []).forEach(r => {
                            const tr = document.createElement('tr');
                            (r || []).forEach(c => { const td = document.createElement('td'); td.textContent = String(c); tr.appendChild(td); });
                            tbody.appendChild(tr);
                        });
                        tbl.appendChild(tbody);
                        previewOut.appendChild(tbl);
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
                } catch (err) {
                    previewOut.innerHTML = `<p style="color:#b91c1c;margin:0;">${escapeHtml(err.message || 'Could not compile preview.')}</p>`;
                }
            };

            const closeDialog = () => {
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
            refreshBtn.onclick = () => runPreview(false);
            rollBtn.onclick = () => runPreview(true);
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
            if (state.id) runPreview(false);
        },
    };

    window.CustomQuestionBank = CustomQuestionBank;
    window.CustomQuestionEditor = CustomQuestionEditor;
})();
