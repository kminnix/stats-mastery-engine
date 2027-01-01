let supabaseClient = null;
let currentUser = null;
let currentSession = null;
let currentClasses = [];
let currentAssessments = [];
const teacherCache = {
    classId: null,
    roster: null,
    assessments: null,
    gradebook: null
};
const teacherRequests = { roster: null, assessments: null, gradebook: null };
const teacherRequestVersions = { roster: 0, assessments: 0, gradebook: 0 };
const pendingAssessmentChanges = new Map();
let assessSortField = 'created_at';
let assessSortAsc = false;
let activeView = 'gradebook';
const teacherViews = new Set([
    'gradebook', 'assessments', 'questions', 'roster', 'item-analysis',
    'class-settings', 'settings', 'reports'
]);
let customQuestionsList = [];
let showArchivedCustomQuestions = false;
let customQuestionsAvailable = true;
let teacherPreferences = {};
let teacherClassesRequestVersion = 0;
let showArchivedAssessments = false;
let assessmentBlocks = [];

const ASSESSABLE_SKILLS = Array.isArray(window.TOPIC_CATALOG)
    ? window.TOPIC_CATALOG.map(item => ({ ...item }))
    : [];
Object.entries(window.TARGETED_STEP_LABELS || {}).forEach(([parentId, labels]) => {
    const parent = ASSESSABLE_SKILLS.find(skill => skill.id === parentId);
    if (!parent) return;
    const baseTitle = parent.title.replace(/\s*\(Full\)\s*$/i, '').trim();
    labels.forEach((label, index) => ASSESSABLE_SKILLS.push({
        ...parent, id: `step__${parentId}__${index + 1}`, title: `${baseTitle} — Step ${index + 1}: ${label}`
    }));
});

function renderBuilderMath(container) {
    if (window.renderMathInElement && container) {
        window.renderMathInElement(container, {
            delimiters: [
                { left: '$$', right: '$$', display: true },
                { left: '\\(', right: '\\)', display: false }
            ],
            throwOnError: false
        });
    }
}

function renderBuilderCatalog() {
    const container = document.getElementById('builder-catalog-categories');
    if (!container) return;
    container.replaceChildren();

    const categories = new Map();
    ASSESSABLE_SKILLS.forEach(skill => {
        if (!categories.has(skill.topic)) categories.set(skill.topic, []);
        categories.get(skill.topic).push(skill);
    });

    categories.forEach((skills, categoryName) => {
        const category = document.createElement('details');
        category.className = 'builder-skill-category';
        category.open = true;
        category.dataset.searchText = categoryName.toLowerCase();

        const heading = document.createElement('summary');
        heading.textContent = categoryName;
        category.appendChild(heading);

        const rows = document.createElement('div');
        rows.className = 'builder-skill-rows';
        skills.forEach(skill => {
            const row = document.createElement('div');
            row.className = 'builder-skill-row';
            row.dataset.searchText = `${categoryName} ${skill.title}`.toLowerCase();

            const info = document.createElement('div');
            info.className = 'builder-skill-name';
            const title = document.createElement('div');
            title.textContent = skill.title;
            info.append(title);

            const addButton = document.createElement('button');
            addButton.type = 'button';
            addButton.className = 'btn-subtle';
            addButton.textContent = '+ Add Block';
            addButton.addEventListener('click', () => addSkillBlock(skill.id, skill.title));

            row.append(info, addButton);
            rows.appendChild(row);
        });
        category.appendChild(rows);
        container.appendChild(category);
    });
    filterBuilderCatalog();
}

function filterBuilderCatalog() {
    const query = document.getElementById('builder-skill-search')?.value.trim().toLowerCase() || '';
    document.querySelectorAll('#builder-catalog-categories .builder-skill-category').forEach(category => {
        let visibleRows = 0;
        const categoryMatches = query && category.dataset.searchText.includes(query);
        category.querySelectorAll('.builder-skill-row').forEach(row => {
            const matches = !query || categoryMatches || row.dataset.searchText.includes(query);
            row.style.display = matches ? '' : 'none';
            if (matches) visibleRows += 1;
        });
        category.style.display = visibleRows ? '' : 'none';
        if (query && visibleRows) category.open = true;
        if (!query) category.open = true;
    });
}

function addSkillBlock(skillId, title) {
    assessmentBlocks.push({
        id: `blk_${Date.now()}_${Math.random().toString(36).substr(2, 4)}`,
        topic: skillId,
        title: title,
        count: 1,
        mode: 'all_hints',
        guidance_mode: 'fading'
    });
    renderBlocksList();
}

function getTotalQuestionCount() {
    return assessmentBlocks.reduce((sum, block) => sum + block.count, 0);
}

function updateAssessmentQueueSummary() {
    const count = getTotalQuestionCount();
    const totalDisplay = document.getElementById('total-block-questions');
    const blockDisplay = document.getElementById('total-block-count');
    const queuePill = document.getElementById('queue-pill-count');
    if (totalDisplay) totalDisplay.textContent = String(count);
    if (blockDisplay) blockDisplay.textContent = String(assessmentBlocks.length);
    if (queuePill) queuePill.textContent = `${count} Questions (${assessmentBlocks.length} Blocks)`;
}

function getBlockPreview(block, startQuestion) {
    const endQuestion = startQuestion + block.count - 1;
    const questionRange = start => start === endQuestion
        ? `Q${start}`
        : `Q${start}-Q${endQuestion}`;
    if (block.mode === 'mastery') {
        return `Preview: Guided then unassisted check; repeats until mastered`;
    }
    if (block.mode === 'all_hints') {
        return `Preview: ${questionRange(startQuestion)} (Blueprint Guidance applies)`;
    }
    if (block.mode === 'no_hints') {
        return `Preview: ${questionRange(startQuestion)} (No Hints)`;
    }
    if (block.count === 1) return `Preview: Q${startQuestion} (Hints ON)`;
    return `Preview: Q${startQuestion} (Hints ON), ${questionRange(startQuestion + 1)} (Hints OFF)`;
}

function renderBlocksList() {
    const container = document.getElementById('builder-blocks-list');
    const totalDisplay = document.getElementById('total-block-questions');
    if (!container || !totalDisplay) return;
    container.replaceChildren();

    updateAssessmentQueueSummary();
    if (assessmentBlocks.length === 0) {
        const empty = document.createElement('div');
        empty.className = 'blocks-empty';
        empty.textContent = "👈 Click '+ Add Block' on any skill on the left to start building your assignment.";
        container.appendChild(empty);
        return;
    }

    let nextQuestion = 1;
    assessmentBlocks.forEach((block, index) => {
        const card = document.createElement('div');
        card.className = 'problem-block';
        card.dataset.blockId = block.id;

        const header = document.createElement('div');
        header.className = 'problem-block-header';
        const title = document.createElement('span');
        title.className = 'problem-block-title';
        title.textContent = block.title;
        const skill = ASSESSABLE_SKILLS.find(item => item.id === block.topic);
        const notation = document.createElement('span');
        notation.className = 'problem-block-notation';
        notation.textContent = skill ? `\\(${skill.notation}\\)` : '';

        const reorderControls = document.createElement('div');
        [
            { label: '▲', name: 'Move Up', direction: -1, disabled: index === 0 },
            { label: '▼', name: 'Move Down', direction: 1, disabled: index === assessmentBlocks.length - 1 }
        ].forEach(control => {
            const button = document.createElement('button');
            button.type = 'button';
            button.className = 'btn-subtle';
            button.textContent = control.label;
            button.title = control.name;
            button.setAttribute('aria-label', `${control.name} ${block.title}`);
            button.disabled = control.disabled;
            button.addEventListener('click', () => moveBlock(index, control.direction));
            reorderControls.appendChild(button);
        });
        const remove = document.createElement('button');
        remove.type = 'button';
        remove.className = 'btn-subtle';
        remove.textContent = '✕';
        remove.title = 'Delete block';
        remove.setAttribute('aria-label', `Delete ${block.title} block`);
        remove.addEventListener('click', () => removeBlock(block.id));
        reorderControls.appendChild(remove);
        header.append(title, notation, reorderControls);

        const controls = document.createElement('div');
        controls.className = 'problem-block-controls';
        const countLabel = document.createElement('label');
        countLabel.textContent = 'Questions: ';
        const countInput = document.createElement('input');
        countInput.id = `count-block-${block.id}`;
        countInput.type = 'number';
        countInput.min = '1';
        countInput.max = '50';
        countInput.value = String(block.count);
        countInput.addEventListener('input', () => updateBlockCount(block.id, countInput.value));
        countInput.addEventListener('change', () => {
            if (!Number.isInteger(parseInt(countInput.value, 10))) {
                countInput.value = String(block.count);
            }
        });
        countLabel.appendChild(countInput);

        const modeLabel = document.createElement('label');
        modeLabel.textContent = 'Mode: ';
        const modeSelect = document.createElement('select');
        [
            { value: 'no_hints', label: '📝 Test Mode (No Hints)' },
            { value: 'all_hints', label: '📘 Practice (Guidance permitted)' },
            { value: 'scaffold', label: '🎓 Scaffold (Hint ON -> Hint OFF; Retry on mistake)' },
            { value: 'mastery', label: '🎯 Mastery Loop (Must solve clean without hints)' }
        ].forEach(optionData => {
            const option = document.createElement('option');
            option.value = optionData.value;
            option.textContent = optionData.label;
            option.selected = block.mode === optionData.value;
            modeSelect.appendChild(option);
        });
        modeSelect.addEventListener('change', () => updateBlockMode(block.id, modeSelect.value));
        modeLabel.appendChild(modeSelect);
        controls.append(countLabel, modeLabel);

        const loopIndicator = document.createElement('div');
        loopIndicator.className = 'problem-block-preview';
        if (block.mode === 'scaffold') {
            loopIndicator.textContent = 'Adaptive: Miss unassisted → extra problem with Hint ON';
        } else if (block.mode === 'mastery') {
            loopIndicator.textContent = 'Adaptive: Repeats until answered correctly with Hint OFF';
        } else {
            loopIndicator.textContent = block.mode === 'all_hints'
                ? 'Practice: Blueprint Guidance controls hints'
                : 'Independent: Hints OFF for every question';
        }
        loopIndicator.textContent += ' Existing no-hints and unassisted phases override Blueprint Guidance.';

        const preview = document.createElement('div');
        preview.className = 'problem-block-preview';
        preview.dataset.previewFor = block.id;
        preview.textContent = getBlockPreview(block, nextQuestion);
        nextQuestion += block.count;

        card.append(header, controls, loopIndicator, preview);
        container.appendChild(card);
    });
    renderBuilderMath(container);
}

function updateBlockCount(blockId, value) {
    const block = assessmentBlocks.find(item => item.id === blockId);
    if (!block) return;
    const parsedCount = parseInt(value, 10);
    if (!Number.isInteger(parsedCount)) return;
    block.count = Math.min(50, Math.max(block.mode === 'scaffold' || block.mode === 'mastery' ? 2 : 1, parsedCount));
    const card = document.querySelector(`#builder-blocks-list [data-block-id="${blockId}"]`);
    const countInput = card?.querySelector('input[type="number"]');
    if (countInput && parsedCount !== block.count) countInput.value = String(block.count);
    updateAssessmentQueueSummary();
    let nextQuestion = 1;
    assessmentBlocks.forEach(item => {
        const preview = document.querySelector(`#builder-blocks-list [data-preview-for="${item.id}"]`);
        if (preview) preview.textContent = getBlockPreview(item, nextQuestion);
        nextQuestion += item.count;
    });
}

function updateBlockMode(blockId, mode) {
    const block = assessmentBlocks.find(item => item.id === blockId);
    if (!block || !['scaffold', 'mastery', 'all_hints', 'no_hints'].includes(mode)) return;
    if ((mode === 'scaffold' || mode === 'mastery') && block.count < 2) {
        block.count = 2;
    }
    block.mode = mode;
    const countInput = document.getElementById(`count-block-${blockId}`);
    if (countInput) countInput.value = String(block.count);
    renderBlocksList();
}

function moveBlock(index, direction) {
    const destination = index + direction;
    if (destination < 0 || destination >= assessmentBlocks.length) return;
    const [block] = assessmentBlocks.splice(index, 1);
    assessmentBlocks.splice(destination, 0, block);
    renderBlocksList();
}

function removeBlock(blockId) {
    assessmentBlocks = assessmentBlocks.filter(block => block.id !== blockId);
    renderBlocksList();
}

if (window.SUPABASE_URL && window.SUPABASE_KEY && window.supabase) {
    try {
        supabaseClient = window.supabase.createClient(window.SUPABASE_URL, window.SUPABASE_KEY);
    } catch (e) {
        console.error("Supabase init error:", e);
    }
}

function readTeacherPreferences(userId) {
    try {
        const value = JSON.parse(localStorage.getItem(`qederam_teacher_prefs_${userId}`) || '{}');
        return value && typeof value === 'object' && !Array.isArray(value) ? value : {};
    } catch (error) {
        console.warn('Could not read teacher preferences:', error);
        return {};
    }
}

function saveTeacherPreferences() {
    if (!currentUser) return;
    try {
        localStorage.setItem(`qederam_teacher_prefs_${currentUser.id}`, JSON.stringify(teacherPreferences));
    } catch (error) {
        console.warn('Could not save teacher preferences:', error);
    }
}

function teacherSessionId(session) {
    if (!session?.access_token) return null;
    try {
        const payload = session.access_token.split('.')[1].replace(/-/g, '+').replace(/_/g, '/');
        return JSON.parse(atob(payload.padEnd(Math.ceil(payload.length / 4) * 4, '='))).session_id || null;
    } catch (error) {
        console.warn('Could not identify teacher sign-in session:', error);
        return null;
    }
}

async function initTeacherAuth() {
    if (!supabaseClient) {
        window.location.replace('/');
        return;
    }
    const { data: { session } } = await supabaseClient.auth.getSession();
    supabaseClient.auth.onAuthStateChange((event, session) => {
        setTimeout(() => {
            handleSession(session, event).catch(error => {
                console.error("Could not verify teacher session:", error);
                window.location.replace('/practice');
            });
        }, 0);
    });
    await handleSession(session);
}

async function handleSession(session, event = '') {
    const previousUserId = currentUser?.id;
    const nextUserId = session?.user?.id;
    const changedUser = previousUserId !== nextUserId;
    const sessionId = teacherSessionId(session);
    const changedSession = Boolean(
        sessionId && teacherPreferences.session_id &&
        sessionId !== teacherPreferences.session_id
    );
    if (event === 'SIGNED_OUT' && currentUser) {
        delete teacherPreferences.active_view;
        saveTeacherPreferences();
    }
    if (changedUser) {
        teacherClassesRequestVersion += 1;
        teacherCache.classId = null;
        invalidateTeacherCache('roster', 'assessments', 'gradebook');
        currentAssessments = [];
    }
    currentSession = session;
    currentUser = session ? session.user : null;
    if (currentUser && (changedUser || changedSession)) {
        teacherPreferences = readTeacherPreferences(currentUser.id);
        if (
            (event === 'SIGNED_IN' && !previousUserId) ||
            (sessionId && teacherPreferences.session_id &&
                sessionId !== teacherPreferences.session_id)
        ) {
            delete teacherPreferences.active_view;
        }
        if (sessionId) teacherPreferences.session_id = sessionId;
        const urlParams = new URLSearchParams(window.location.search);
        const requestedView = urlParams.get('view');
        const requestedClassId = urlParams.get('class_id');
        if (requestedClassId) teacherPreferences.class_id = requestedClassId;
        activeView = teacherViews.has(requestedView)
            ? requestedView
            : (teacherViews.has(teacherPreferences.active_view) ? teacherPreferences.active_view : 'gradebook');
        saveTeacherPreferences();
    }
    if (currentUser && !changedUser && !changedSession) return;
    const authBtn = document.getElementById('auth-btn');
    const profilePill = document.getElementById('teacher-profile-pill');
    const statusEl = document.getElementById('teacher-profile-status');
    const content = document.getElementById('dashboard-content');
    const unauth = document.getElementById('unauth-view');

    if (currentUser) {
        const { data, error } = await supabaseClient
            .from('profiles')
            .select('role')
            .eq('id', currentUser.id)
            .single();
        if (currentUser?.id !== nextUserId) return;
        if (error || !data || data.role !== 'teacher') {
            window.showToast?.('🔒 Access Restricted: Teacher approval is required to view this area.', { type: 'error' });
            setTimeout(() => window.location.replace('/practice'), 900);
            return;
        }

        const name = currentUser.user_metadata?.full_name || currentUser.email;
        authBtn.innerText = "Sign Out";
        profilePill.style.display = "inline-flex";
        statusEl.innerText = `Signed in as ${name}`;
        content.style.display = "block";
        unauth.style.display = "none";
        refreshReportsBadge();
        await loadTeacherClasses();
    } else {
        content.style.display = "none";
        window.location.replace('/');
    }
}

function getAuthHeaders() {
    const headers = { 'Content-Type': 'application/json' };
    if (currentSession && currentSession.access_token) {
        headers['Authorization'] = `Bearer ${currentSession.access_token}`;
    }
    return headers;
}

function escapeHtml(value) {
    return String(value ?? '').replace(/[&<>"']/g, character => ({
        '&': '&amp;',
        '<': '&lt;',
        '>': '&gt;',
        '"': '&quot;',
        "'": '&#39;'
    })[character]);
}

async function handleAuthClick() {
    if (!supabaseClient) return;
    if (currentUser) {
        if (await window.showConfirm('Sign out of the teacher dashboard?', { title: 'Sign Out', confirmText: 'Sign Out' })) {
            const { error } = await supabaseClient.auth.signOut();
            if (error) {
                window.showToast?.(error.message || 'Could not sign out.', { type: 'error' });
                return;
            }
            if (currentUser) {
                delete teacherPreferences.active_view;
                saveTeacherPreferences();
            }
        }
    } else {
        const redirectTarget = window.location.hostname.includes('127.0.0.1') || window.location.hostname.includes('localhost')
            ? window.location.origin + '/teacher'
            : 'https://qederam.org/teacher';

        await supabaseClient.auth.signInWithOAuth({
            provider: 'google',
            options: { redirectTo: redirectTarget }
        });
    }
}

function switchView(viewName) {
    const viewElements = {
        gradebook: ['gradebook-view', 'nav-gradebook-btn'],
        assessments: ['assess-view', 'nav-assess-btn'],
        questions: ['questions-view', 'nav-questions-btn'],
        roster: ['roster-view', 'nav-roster-btn'],
        'item-analysis': ['item-analysis-view', 'nav-item-analysis-btn'],
        'class-settings': ['class-settings-view', 'nav-class-settings-btn'],
        settings: ['settings-view', 'nav-settings-btn'],
        reports: ['reports-view', 'nav-reports-btn']
    };
    if (!viewElements[viewName]) return;

    activeView = viewName;
    teacherPreferences.active_view = viewName;
    saveTeacherPreferences();
    Object.entries(viewElements).forEach(([name, [panelId, buttonId]]) => {
        document.getElementById(panelId).style.display = name === viewName ? 'block' : 'none';
        document.getElementById(buttonId).className = name === viewName ? 'view-nav-btn active' : 'view-nav-btn';
    });

    if (viewName === 'gradebook') loadGradebook(false);
    else if (viewName === 'assessments') loadAssessments(false);
    else if (viewName === 'questions') loadCustomQuestions();
    else if (viewName === 'roster') refreshRoster(false);
    else if (viewName === 'item-analysis') loadItemAnalysis();
    else if (viewName === 'class-settings') loadClassSettingsPanel();
    else if (viewName === 'reports') loadStudentReports();
    else loadClassSettings();
}

const REPORT_PRIORITY_LABELS = { critical: '🔴 Critical', important: '🟠 Important', suggestion: '🔵 Suggestion', trivial: '⚪ Trivial' };

async function refreshReportsBadge() {
    if (!currentUser) return;
    try {
        const res = await fetch('/api/teacher/feedback?status=pending_teacher', { headers: getAuthHeaders() });
        if (!res.ok) return;
        const { reports } = await res.json();
        const badge = document.getElementById('reports-badge');
        badge.textContent = reports.length;
        badge.style.display = reports.length ? 'inline-block' : 'none';
    } catch (error) { /* badge is best-effort */ }
}

async function loadStudentReports() {
    const list = document.getElementById('reports-list');
    const filter = document.getElementById('reports-filter').value;
    list.innerHTML = '<p style="color: #94a3b8;">Loading…</p>';
    try {
        const res = await fetch(`/api/teacher/feedback?status=${encodeURIComponent(filter)}`, { headers: getAuthHeaders() });
        const result = await res.json();
        if (!res.ok) throw new Error(result.detail || 'Could not load reports.');
        if (!result.reports.length) {
            list.innerHTML = '<p style="color: #94a3b8;">No reports here.</p>';
        } else {
            list.innerHTML = result.reports.map(report => {
                const ctx = report.context || {};
                const frqReview = ctx.frq_review;
                const frqSections = frqReview?.sections || {};
                const pending = report.status === 'pending_teacher';
                const scoreStatus = { E: 'Full Credit', P: 'Partial Credit', I: 'Needs Revision' };
                return `<div style="border: 1px solid #e2e8f0; border-radius: 8px; padding: 12px; margin-bottom: 10px;" data-report-id="${escapeHtml(report.id)}">
                    <div style="display: flex; justify-content: space-between; gap: 8px; flex-wrap: wrap; color: #475569; font-size: 0.85rem;">
                        <strong>${REPORT_PRIORITY_LABELS[report.priority] || escapeHtml(report.priority)}</strong>
                        <span>${escapeHtml(new Date(report.created_at).toLocaleString())} · ${escapeHtml(report.status.replace('_', ' '))}</span>
                    </div>
                    <p style="margin: 8px 0; white-space: pre-wrap; color: #1e293b;">${escapeHtml(report.message)}</p>
                    <div style="color: #64748b; font-size: 0.82rem;">
                        Topic: ${escapeHtml(report.topic_id || '—')} · Mode: ${escapeHtml(ctx.mode || '—')} · Difficulty: ${escapeHtml(ctx.reading_difficulty || '—')} · Step: ${ctx.step_index == null ? '—' : escapeHtml(Number(ctx.step_index) + 1)}
                    </div>
                    ${ctx.problem_summary ? `<div style="margin-top: 6px; color: #64748b; font-size: 0.82rem;">Problem: ${escapeHtml(ctx.problem_summary)}</div>` : ''}
                    ${frqReview ? `<details style="margin-top: 8px;">
                        <summary style="cursor: pointer; font-weight: 600;">FRQ submission and grading</summary>
                        <div style="margin-top: 8px; color: #334155;">
                            <strong>${escapeHtml(frqReview.title || frqReview.topic || 'Free Response')}</strong>
                            <p style="white-space: pre-wrap;"><strong>Question:</strong> ${escapeHtml(frqReview.question || '')}</p>
                            <p><strong>Overall score:</strong> ${escapeHtml(scoreStatus[frqReview.score_code] || frqReview.score_code || '—')}${frqReview.score_override == null ? '' : ` · Teacher override: ${escapeHtml(frqReview.score_override)} / 4`}</p>
                            ${Object.entries(frqSections).map(([name, section]) => `<p><strong>${escapeHtml(name)} — ${escapeHtml(scoreStatus[section.score_code] || section.score_code || '—')}:</strong> ${escapeHtml(section.feedback || '')}</p>`).join('')}
                            <pre style="white-space: pre-wrap; overflow-wrap: anywhere; max-height: 360px; overflow: auto; padding: 10px; background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 6px;">${escapeHtml(frqReview.response || '')}</pre>
                        </div>
                    </details>` : ''}
                    <div id="report-shot-${escapeHtml(report.id)}" style="margin-top: 8px;">${report.has_screenshot ? `<button type="button" class="btn-secondary" onclick="showReportScreenshot('${escapeHtml(report.id)}')">🖼 View screenshot</button>` : ''}</div>
                    ${report.teacher_note ? `<div style="margin-top: 6px; color: #334155;"><em>Your note:</em> ${escapeHtml(report.teacher_note)}</div>` : ''}
                    ${pending && frqReview ? `<label style="display: block; margin-top: 10px; color: #334155; font-weight: 600;">Teacher Feedback to Student
                        <textarea id="frq-teacher-response-${escapeHtml(report.id)}" maxlength="2000" placeholder="Write constructive feedback for the student..." rows="4" style="display: block; width: 100%; box-sizing: border-box; margin-top: 4px; padding: 8px; border: 1px solid #cbd5e1; border-radius: 6px; font: inherit;"></textarea>
                    </label>
                    <label style="display: block; margin-top: 8px; color: #334155; font-weight: 600;">FRQ credit override (optional, 0–4 points)
                        <input id="frq-score-override-${escapeHtml(report.id)}" type="number" min="0" max="4" step="0.5" value="${frqReview.score_override == null ? '' : escapeHtml(frqReview.score_override)}" style="display: block; width: 140px; box-sizing: border-box; margin-top: 4px; padding: 6px 8px; border: 1px solid #cbd5e1; border-radius: 6px;">
                    </label>
                    <p style="margin: 4px 0; color: #64748b; font-size: 0.82rem;">Only a 4/4 override removes this question from test corrections.</p>
                    <div style="display: flex; gap: 8px; margin-top: 8px; flex-wrap: wrap;">
                        <button type="button" class="btn-primary" onclick="actOnReport('${escapeHtml(report.id)}', 'reply', this)">Send Feedback &amp; Mark Reviewed</button>
                        <button type="button" class="btn-secondary" onclick="actOnReport('${escapeHtml(report.id)}', 'escalate')">⬆ Escalate to Creator</button>
                    </div>` : pending ? `<textarea id="report-note-${escapeHtml(report.id)}" placeholder="Optional note (how you coached the student, or why it needs a fix)" rows="2" style="width: 100%; box-sizing: border-box; margin-top: 8px; padding: 8px; border: 1px solid #cbd5e1; border-radius: 6px;"></textarea>
                    <div style="display: flex; gap: 8px; margin-top: 8px; flex-wrap: wrap;">
                        <button type="button" class="btn-primary" onclick="actOnReport('${escapeHtml(report.id)}', 'resolve')">✔ Resolve</button>
                        <button type="button" class="btn-secondary" onclick="actOnReport('${escapeHtml(report.id)}', 'escalate')">⬆ Escalate to Creator</button>
                    </div>` : ''}
                </div>`;
            }).join('');
            if (window.renderMathInElement) {
                window.renderMathInElement(list, {
                    delimiters: [
                        { left: '$$', right: '$$', display: true },
                        { left: '\\[', right: '\\]', display: true },
                        { left: '\\(', right: '\\)', display: false },
                        { left: '$', right: '$', display: false }
                    ],
                    ignoredTags: ['script', 'noscript', 'style', 'textarea', 'pre', 'code'],
                    throwOnError: false
                });
            }
        }
        refreshReportsBadge();
    } catch (error) {
        list.textContent = error.message || 'Could not load reports.';
    }
}

async function showReportScreenshot(reportId) {
    const holder = document.getElementById(`report-shot-${reportId}`);
    try {
        const res = await fetch(`/api/teacher/feedback/${encodeURIComponent(reportId)}`, { headers: getAuthHeaders() });
        const detail = await res.json();
        if (!res.ok) throw new Error(detail.detail || 'Could not load screenshot.');
        holder.innerHTML = '';
        const img = document.createElement('img');
        img.src = detail.screenshot;
        img.alt = 'Student screenshot';
        img.style.cssText = 'max-width: 100%; border: 1px solid #cbd5e1; border-radius: 6px;';
        holder.appendChild(img);
    } catch (error) {
        holder.textContent = error.message;
    }
}

async function actOnReport(reportId, action, triggerButton = null) {
    if (action === 'escalate' && !(await window.showConfirm('Forward this report to the creator?', { title: 'Escalate Report', confirmText: 'Forward' }))) return;
    let payload;
    if (action === 'reply') {
        const teacherResponse = document.getElementById(`frq-teacher-response-${reportId}`)?.value.trim() || '';
        if (!teacherResponse) {
            window.showToast?.('Write constructive feedback for the student before marking this reviewed.', { type: 'warning' });
            return;
        }
        const scoreText = document.getElementById(`frq-score-override-${reportId}`)?.value.trim() || '';
        const scoreOverride = scoreText === '' ? null : Number(scoreText);
        if (scoreOverride !== null && (!Number.isFinite(scoreOverride) || scoreOverride < 0 || scoreOverride > 4)) {
            window.showToast?.('The FRQ credit override must be between 0 and 4 points.', { type: 'warning' });
            return;
        }
        payload = { teacher_response: teacherResponse, score_override: scoreOverride };
    } else {
        payload = { note: document.getElementById(`report-note-${reportId}`)?.value || '' };
    }
    if (triggerButton) triggerButton.disabled = true;
    try {
        const endpointAction = action === 'reply' ? 'reply' : action;
        const res = await fetch(`/api/teacher/feedback/${encodeURIComponent(reportId)}/${endpointAction}`, {
            method: 'POST',
            headers: getAuthHeaders(),
            body: JSON.stringify(payload)
        });
        const result = await res.json();
        if (!res.ok) throw new Error(result.detail || 'Action failed.');
        loadStudentReports();
    } catch (error) {
        if (triggerButton) triggerButton.disabled = false;
        window.showToast?.(error.message || 'Action failed.', { type: 'error' });
    }
}

async function loadItemAnalysis() {
    const classId = document.getElementById('class-select').value;
    const stepsContainer = document.getElementById('item-analysis-steps');
    const topicsBody = document.getElementById('item-analysis-topics');
    stepsContainer.className = 'item-analysis-step-cards';
    if (!classId) {
        stepsContainer.innerHTML = '<p class="item-analysis-message">Select a class to view item analysis.</p>';
        topicsBody.innerHTML = '<tr><td colspan="4" class="item-analysis-message">Select a class to view item analysis.</td></tr>';
        return;
    }

    stepsContainer.innerHTML = '<p class="item-analysis-message">Loading struggle steps...</p>';
    topicsBody.innerHTML = '<tr><td colspan="4" class="item-analysis-message">Loading topic performance...</td></tr>';
    try {
        const response = await fetch(
            `/api/teacher/classes/${encodeURIComponent(classId)}/item-analysis`,
            { headers: getAuthHeaders() }
        );
        const result = await response.json();
        if (!response.ok) throw new Error(result.detail || 'Could not load item analysis.');
        if (document.getElementById('class-select').value !== classId) return;
        renderItemAnalysis(result);
    } catch (error) {
        if (document.getElementById('class-select').value !== classId) return;
        const message = error.message || 'Could not load item analysis.';
        stepsContainer.textContent = message;
        stepsContainer.className = 'item-analysis-step-cards item-analysis-error';
        topicsBody.replaceChildren();
        const row = document.createElement('tr');
        const cell = document.createElement('td');
        cell.colSpan = 4;
        cell.className = 'item-analysis-message item-analysis-error';
        cell.textContent = message;
        row.appendChild(cell);
        topicsBody.appendChild(row);
    }
}

function formatTeacherTopicTitle(topicId, providedTitle) {
    const rawTopic = String(topicId || '').trim();
    const rawTitle = String(providedTitle || '').trim();
    if (rawTitle && rawTitle !== rawTopic) return rawTitle;
    if (!rawTopic) return rawTitle || 'Topic';
    if (rawTopic.startsWith('custom_')) {
        const match = customQuestionsList.find(q => `custom_${q.id}` === rawTopic);
        if (match?.title) return match.title;
    }
    const frqTitles = (typeof window !== 'undefined' && window.FRQ_TOPIC_TITLES && typeof window.FRQ_TOPIC_TITLES === 'object')
        ? window.FRQ_TOPIC_TITLES
        : {};
    const legacyTitles = {
        eda_graphs: 'Comparing Two Distributions (Graphs)',
        prob_venn_label: 'Labeling Venn Diagram Regions',
        prob_venn_union: 'General Addition & Complement Rules',
        study_design: 'Sampling Methods, Bias & Experimental Design (Full)',
        study_sampling: 'Identifying Sampling & Experimental Designs',
        study_scope: 'Scope of Inference (Generalization vs. Causation)',
        chi_two_way: 'Chi-Square Test of Independence / Homogeneity',
        ht_prop_hypo: 'Stating Hypotheses for Proportions',
        ht_mean_hypo: 'Stating Hypotheses for Means'
    };
    const directSkill = ASSESSABLE_SKILLS.find(item => item.id === rawTopic);
    if (directSkill?.title) return directSkill.title;
    if (frqTitles[rawTopic]) return frqTitles[rawTopic];
    if (legacyTitles[rawTopic]) return legacyTitles[rawTopic];
    const stepMatch = /^step__(.+)__(\d+)$/.exec(rawTopic);
    if (stepMatch) {
        const parentId = stepMatch[1];
        const stepIdx = Number(stepMatch[2]);
        const parentTitle = formatTeacherTopicTitle(parentId, '');
        const baseTitle = parentTitle.replace(/\s*\(Full\)\s*$/i, '').trim();
        const labels = (typeof window !== 'undefined' && window.TARGETED_STEP_LABELS?.[parentId]) || [];
        if (stepIdx >= 1 && stepIdx <= labels.length) {
            return `${baseTitle} — Step ${stepIdx}: ${labels[stepIdx - 1]}`;
        }
        return `${baseTitle} — Step ${stepIdx}`;
    }
    const frqMap = (typeof window !== 'undefined' && window.FRQ_TOPIC_MAP && typeof window.FRQ_TOPIC_MAP === 'object')
        ? window.FRQ_TOPIC_MAP
        : {};
    const baseFromFrq = Object.keys(frqMap).find(key => frqMap[key] === rawTopic);
    if (baseFromFrq) {
        const baseSkill = ASSESSABLE_SKILLS.find(item => item.id === baseFromFrq);
        if (baseSkill?.title) return `Full FRQ: ${baseSkill.title}`;
    }
    return rawTitle || rawTopic;
}

function renderItemAnalysis(data) {
    const stepsContainer = document.getElementById('item-analysis-steps');
    const topicsBody = document.getElementById('item-analysis-topics');
    stepsContainer.className = 'item-analysis-step-cards';
    stepsContainer.replaceChildren();
    topicsBody.replaceChildren();

    const missedSteps = Array.isArray(data.most_missed_steps) ? data.most_missed_steps.slice(0, 4) : [];
    if (!missedSteps.length) {
        const message = document.createElement('p');
        message.className = 'item-analysis-message';
        message.textContent = 'No missed steps recorded for this section yet.';
        stepsContainer.appendChild(message);
    } else {
        missedSteps.forEach(step => {
            const card = document.createElement('article');
            card.className = 'item-analysis-step-card';
            const title = document.createElement('h4');
            title.textContent = step.step_label || 'Unspecified step';
            const count = document.createElement('p');
            count.className = 'item-analysis-miss-count';
            count.textContent = `${Number(step.miss_count) || 0} ${Number(step.miss_count) === 1 ? 'miss' : 'misses'}`;
            const topic = document.createElement('p');
            topic.className = 'item-analysis-step-topic';
            topic.textContent = formatTeacherTopicTitle(step.topic, step.topic_title);
            const assign = document.createElement('button');
            assign.type = 'button';
            assign.className = 'btn-primary item-analysis-assign-btn';
            assign.textContent = 'Assign Targeted Practice';
            assign.addEventListener('click', () => {
                const classId = document.getElementById('class-select').value;
                const params = new URLSearchParams({
                    class_id: classId,
                    topic: step.step_topic || step.topic || '',
                    title: `Targeted Practice: ${step.step_label || 'Struggle Step'}`
                });
                window.location.href = `/teacher/assignments/new?${params.toString()}`;
            });
            card.append(title, count, topic, assign);
            stepsContainer.appendChild(card);
        });
    }

    const topics = Array.isArray(data.topics) ? data.topics : [];
    if (!topics.length) {
        const row = document.createElement('tr');
        const cell = document.createElement('td');
        cell.colSpan = 4;
        cell.className = 'item-analysis-message';
        cell.textContent = 'No assessed topics with submission details were found.';
        row.appendChild(cell);
        topicsBody.appendChild(row);
        return;
    }

    const heatClass = value => {
        if (value === null || value === undefined || !Number.isFinite(Number(value))) return 'heat-cell-none';
        const score = Number(value);
        return score < 65 ? 'heat-cell-low' : score < 85 ? 'heat-cell-mid' : 'heat-cell-high';
    };
    const formatPercent = value =>
        value === null || value === undefined || !Number.isFinite(Number(value))
            ? '—'
            : `${Number(value).toFixed(1)}%`;

    topics.forEach(topic => {
        const row = document.createElement('tr');
        const title = document.createElement('td');
        title.className = 'col-left';
        title.textContent = formatTeacherTopicTitle(topic.topic, topic.title);
        const attempts = document.createElement('td');
        attempts.textContent = String(topic.total_attempts ?? 0);
        const average = document.createElement('td');
        average.className = `item-analysis-heat-cell ${heatClass(topic.avg_score_pct)}`;
        average.textContent = formatPercent(topic.avg_score_pct);
        const firstTry = document.createElement('td');
        const firstTryPercent = topic.first_try_rate == null
            ? null
            : Number(topic.first_try_rate) * 100;
        firstTry.className = `item-analysis-heat-cell ${heatClass(firstTryPercent)}`;
        firstTry.textContent = formatPercent(firstTryPercent);
        row.append(title, attempts, average, firstTry);
        topicsBody.appendChild(row);
    });
}

function invalidateTeacherCache(...fields) {
    fields.forEach(field => {
        teacherCache[field] = null;
        teacherRequests[field] = null;
        teacherRequestVersions[field] += 1;
    });
}

async function fetchTeacherData(field, classId, url, force) {
    if (!force && teacherCache[field] !== null) return teacherCache[field];
    if (!force && teacherRequests[field]) return teacherRequests[field];

    const version = ++teacherRequestVersions[field];
    teacherCache[field] = null;
    const request = (async () => {
        try {
            const response = await fetch(url, { headers: getAuthHeaders() });
            if (!response.ok) throw new Error(`Could not load ${field} (${response.status}).`);
            let data = await response.json();
            if (teacherCache.classId !== classId || teacherRequestVersions[field] !== version) return null;
            if (field === 'assessments') {
                data = data.filter(item => !pendingAssessmentChanges.has(item.id));
            }
            teacherCache[field] = data;
            return data;
        } catch (error) {
            if (teacherCache.classId !== classId || teacherRequestVersions[field] !== version) return null;
            throw error;
        } finally {
            if (teacherRequestVersions[field] === version) teacherRequests[field] = null;
        }
    })();
    teacherRequests[field] = request;
    return request;
}

async function preloadAllSectionData(force = false) {
    if (!teacherCache.classId) return;
    await Promise.all([
        refreshRoster(force),
        loadAssessments(force),
        loadGradebook(force)
    ]);
}

let showArchivedClasses = false;

function getVisibleClasses() {
    return currentClasses.filter(cls => Boolean(cls.is_archived) === showArchivedClasses);
}

function syncClassFilterPills() {
    const activeBtn = document.getElementById('filter-active-classes-btn');
    const archivedBtn = document.getElementById('filter-archived-classes-btn');
    const countEl = document.getElementById('archived-classes-count');
    const labelEl = document.getElementById('class-select-label');
    const archivedCount = currentClasses.filter(cls => Boolean(cls.is_archived)).length;
    if (countEl) countEl.textContent = String(archivedCount);
    if (activeBtn) activeBtn.classList.toggle('active', !showArchivedClasses);
    if (archivedBtn) archivedBtn.classList.toggle('active', showArchivedClasses);
    if (labelEl) labelEl.textContent = showArchivedClasses ? 'Archived Course:' : 'Active Section:';
}

function populateClassSelect(preferredClassId = null) {
    const select = document.getElementById('class-select');
    const visible = getVisibleClasses();
    select.innerHTML = visible.length
        ? ''
        : `<option value="">${showArchivedClasses ? 'No archived courses' : 'Select a class...'}</option>`;

    visible.forEach(cls => {
        const opt = document.createElement('option');
        opt.value = cls.id;
        opt.innerText = cls.is_archived ? `${cls.name} (Archived)` : cls.name;
        select.appendChild(opt);
    });

    const targetId = preferredClassId ?? teacherPreferences.class_id ?? '';
    const savedClass = visible.find(cls => String(cls.id) === String(targetId));
    select.value = savedClass ? String(savedClass.id) : (visible.length ? String(visible[0].id) : '');
}

function setClassArchiveFilter(archived, preferredClassId = null) {
    showArchivedClasses = Boolean(archived);
    syncClassFilterPills();
    populateClassSelect(preferredClassId);
    onClassSelected();
}

async function loadTeacherClasses(preferredClassId = null) {
    if (!currentUser) return;
    const userId = currentUser.id;
    const requestVersion = ++teacherClassesRequestVersion;
    try {
        const res = await fetch(`/api/teacher/classes/${encodeURIComponent(userId)}?include_archived=true`, { headers: getAuthHeaders() });
        if (!res.ok) throw new Error(`Could not load classes (${res.status}).`);
        const classes = await res.json();
        if (currentUser?.id !== userId || requestVersion !== teacherClassesRequestVersion) return;
        if (!Array.isArray(classes)) throw new Error('Invalid class list received.');
        currentClasses = classes;
        syncClassFilterPills();
        populateClassSelect(preferredClassId);
        renderArchivedClassesList();
        onClassSelected();
        switchView(activeView);
    } catch (e) {
        if (currentUser?.id !== userId || requestVersion !== teacherClassesRequestVersion) return;
        console.error("Could not load classes:", e);
        document.getElementById('teacher-profile-status').textContent =
            'Could not load sections. Refresh the page to try again.';
    }
}

const pendingNotationSaves = new Set();
const pendingToolPolicySaves = new Set();

function onClassSelected() {
    const select = document.getElementById('class-select');
    const codeContainer = document.getElementById('active-code-container');
    const codeBadge = document.getElementById('active-code-badge');
    const archivedBanner = document.getElementById('archived-class-banner');
    const classId = select.value;
    if (!showArchivedClasses && classId) {
        teacherPreferences.class_id = classId;
        saveTeacherPreferences();
    }
    const notationSelect = document.getElementById('class-notation-select');
    const selectedClass = currentClasses.find(item => String(item.id) === String(classId));
    if (archivedBanner) {
        archivedBanner.style.display = selectedClass?.is_archived ? 'flex' : 'none';
    }
    notationSelect.disabled = !selectedClass || pendingNotationSaves.has(String(classId));
    notationSelect.value = selectedClass?.default_notation || 'ab';
    document.querySelectorAll('#class-settings-view input[type="checkbox"]').forEach(input => {
        input.disabled = !selectedClass || pendingToolPolicySaves.has(String(classId));
        input.checked = selectedClass?.tool_policy?.[input.dataset.tool] !== false;
    });
    document.getElementById('policy-mastery-passes').value = String(selectedClass?.tool_policy?.mastery_required_passes || 2);
    document.getElementById('policy-corrections-scope').value = selectedClass?.tool_policy?.corrections_scope || 'missed_steps';
    syncClassAssignmentDefaultsUI(selectedClass);
    syncClassAssessmentDefaultsUI(selectedClass);
    syncArchiveClassUI(selectedClass);

    if (teacherCache.classId !== classId) {
        teacherCache.classId = classId;
        invalidateTeacherCache('roster', 'assessments', 'gradebook');
        currentAssessments = [];
    }
    if (!classId) {
        codeContainer.style.display = 'none';
        if (activeView === 'gradebook') loadGradebook(false);
        else if (activeView === 'roster') refreshRoster(false);
        else if (activeView === 'assessments') loadAssessments(false);
        else if (activeView === 'item-analysis') loadItemAnalysis();
        else if (activeView === 'class-settings') loadClassSettingsPanel();
        else if (activeView === 'settings') loadClassSettings();
        return;
    }

    const activeCls = currentClasses.find(c => String(c.id) === String(classId));
    if (activeCls) {
        codeBadge.innerText = activeCls.join_code;
        codeContainer.style.display = activeCls.is_archived ? 'none' : 'inline-flex';
        if (activeView === 'class-settings') loadClassSettingsPanel();
        else if (activeView === 'settings') loadClassSettings();
        else if (activeView === 'item-analysis') loadItemAnalysis();
        preloadAllSectionData();
    }
}

function getActiveClass() {
    const classId = document.getElementById('class-select').value;
    return currentClasses.find(item => String(item.id) === String(classId));
}

async function updateClassNotation() {
    const activeClass = getActiveClass();
    if (!activeClass) return;
    const select = document.getElementById('class-notation-select');
    const previous = activeClass.default_notation || 'ab';
    pendingNotationSaves.add(String(activeClass.id));
    select.disabled = true;
    try {
        const response = await fetch(`/api/teacher/classes/${encodeURIComponent(activeClass.id)}/settings`, {
            method: 'PATCH',
            headers: getAuthHeaders(),
            body: JSON.stringify({ default_notation: select.value })
        });
        const result = await response.json();
        if (!response.ok) throw new Error(result.detail || 'Could not save class notation.');
        activeClass.default_notation = result.default_notation;
        if (getActiveClass()?.id === activeClass.id) {
            select.value = result.default_notation;
            const statusEl = document.getElementById('class-settings-status');
            if (statusEl) {
                statusEl.style.display = 'flex';
                setTimeout(() => { statusEl.style.display = 'none'; }, 2500);
            }
        }
    } catch (error) {
        if (getActiveClass()?.id === activeClass.id) select.value = previous;
        window.showToast?.(error.message || 'Could not save class notation.', { type: 'error' });
    } finally {
        pendingNotationSaves.delete(String(activeClass.id));
        const currentClass = getActiveClass();
        select.disabled = !currentClass || pendingNotationSaves.has(String(currentClass.id));
    }
}

async function updateClassToolPolicy(changed) {
    const activeClass = getActiveClass();
    if (!activeClass) return;
    const controls = [...document.querySelectorAll('#class-settings-view input[type="checkbox"]')];
    const previous = activeClass.tool_policy || {};
    const policy = { ...previous, ...Object.fromEntries(controls.map(input => [input.dataset.tool, input.checked])) };
    pendingToolPolicySaves.add(String(activeClass.id));
    controls.forEach(input => { input.disabled = true; });
    try {
        const response = await fetch(`/api/teacher/classes/${encodeURIComponent(activeClass.id)}/settings`, {
            method: 'PATCH', headers: getAuthHeaders(), body: JSON.stringify({ tool_policy: policy })
        });
        const result = await response.json();
        if (!response.ok) throw new Error(result.detail || 'Could not save tool permissions.');
        activeClass.tool_policy = result.tool_policy;
        if (getActiveClass()?.id === activeClass.id) {
            controls.forEach(input => { input.checked = result.tool_policy?.[input.dataset.tool] !== false; });
            const statusEl = document.getElementById('class-settings-status');
            if (statusEl) {
                statusEl.style.display = 'flex';
                setTimeout(() => { statusEl.style.display = 'none'; }, 2500);
            }
        }
    } catch (error) {
        if (getActiveClass()?.id === activeClass.id) changed.checked = previous[changed.dataset.tool] !== false;
        window.showToast?.(error.message || 'Could not save tool permissions.', { type: 'error' });
    } finally {
        pendingToolPolicySaves.delete(String(activeClass.id));
        const currentClass = getActiveClass();
        controls.forEach(input => {
            input.disabled = !currentClass || pendingToolPolicySaves.has(String(currentClass.id));
        });
    }
}

function syncClassAssessmentDefaultsUI(activeClass) {
    const subMode = document.getElementById('policy-test-submission-mode');
    const reveal = document.getElementById('policy-test-reveal-exhausted');
    const disabled = !activeClass || pendingToolPolicySaves.has(String(activeClass.id));
    if (subMode) {
        subMode.disabled = disabled;
        subMode.value = activeClass?.tool_policy?.default_test_submission_mode || 'whole_question';
    }
    if (reveal) {
        reveal.disabled = disabled;
        reveal.value = activeClass?.tool_policy?.default_test_reveal_after_exhausted ? 'true' : 'false';
    }
}

async function updateClassAssessmentDefaults() {
    const activeClass = getActiveClass();
    if (!activeClass) return;
    const id = String(activeClass.id);
    if (pendingToolPolicySaves.has(id)) return;
    const previous = activeClass.tool_policy || {};
    const policy = {
        ...previous,
        default_test_guidance_mode: 'independent',
        default_test_submission_mode: document.getElementById('policy-test-submission-mode').value,
        default_test_reveal_after_exhausted: document.getElementById('policy-test-reveal-exhausted').value === 'true'
    };
    pendingToolPolicySaves.add(id);
    syncClassAssessmentDefaultsUI(activeClass);
    try {
        const response = await fetch(`/api/teacher/classes/${encodeURIComponent(id)}/settings`, {
            method: 'PATCH', headers: getAuthHeaders(), body: JSON.stringify({ tool_policy: policy })
        });
        const result = await response.json();
        if (!response.ok) throw new Error(result.detail || 'Could not save assessment defaults.');
        activeClass.tool_policy = result.tool_policy;
        if (getActiveClass()?.id === activeClass.id) {
            const statusEl = document.getElementById('class-settings-status');
            if (statusEl) {
                statusEl.style.display = 'flex';
                setTimeout(() => { statusEl.style.display = 'none'; }, 2500);
            }
        }
    } catch (error) {
        window.showToast?.(error.message || 'Could not save assessment defaults.', { type: 'error' });
    } finally {
        pendingToolPolicySaves.delete(id);
        syncClassAssessmentDefaultsUI(getActiveClass());
    }
}

function autoGuidanceForPresetMode(mode) {
    return mode === 'no_hints' ? 'independent' : 'walkthrough';
}

const RECOMMENDED_ASSIGNMENT_PRESETS = {
    guided_practice: {
        label: '📘 Guided Practice',
        description: 'Students pass 1 guided warm-up (Hints ON) for partial credit, then prove it solo (Hints OFF) with an effort safety net.',
        mode: 'scaffold',
        guidance_mode: 'walkthrough',
        setup_help_mode: 'off',
        required_solo_solves: 1,
        guided_credit_mode: 'percent',
        guided_credit_pct: 50,
        on_solo_miss: 'auto_hints',
        safety_net_solo_attempts: 2,
        max_attempts: null
    },
    mastery: {
        label: '🎯 Mastery',
        description: 'Students pass 1 guided warm-up (Hints ON), then earn cumulative solo solves (Hints OFF). On a miss, they choose Hints On or Retry Solo.',
        mode: 'scaffold',
        guidance_mode: 'walkthrough',
        setup_help_mode: 'off',
        required_solo_solves: 2,
        guided_credit_mode: 'equal_share',
        guided_credit_pct: 33,
        on_solo_miss: 'student_choice',
        safety_net_solo_attempts: null,
        max_attempts: null
    },
    practice: {
        label: '✏️ Practice (Hints ON)',
        description: 'Students work persistently with hints ON until they solve each problem cleanly for 100% credit.',
        mode: 'all_hints',
        guidance_mode: 'walkthrough',
        setup_help_mode: 'off',
        required_solo_solves: 1,
        guided_credit_mode: 'percent',
        guided_credit_pct: 50,
        on_solo_miss: 'auto_hints',
        safety_net_solo_attempts: null,
        max_attempts: null
    },
    practice_no_hints: {
        label: '📝 Practice (No Hints)',
        description: 'Students work persistently with hints OFF until they solve each problem cleanly for 100% credit.',
        mode: 'no_hints',
        guidance_mode: 'independent',
        setup_help_mode: 'off',
        required_solo_solves: 1,
        guided_credit_mode: 'percent',
        guided_credit_pct: 50,
        on_solo_miss: 'auto_hints',
        safety_net_solo_attempts: null,
        max_attempts: null
    }
};

let editingPresetKey = 'guided_practice';

function getResolvedClassPresets(activeClass) {
    const tp = activeClass?.tool_policy || {};
    const saved = (tp.assignment_presets && typeof tp.assignment_presets === 'object') ? tp.assignment_presets : {};
    const out = {};
    Object.entries(RECOMMENDED_ASSIGNMENT_PRESETS).forEach(([key, rec]) => {
        const merged = { ...rec, ...(saved[key] || {}) };
        merged.guidance_mode = autoGuidanceForPresetMode(merged.mode);
        merged.setup_help_mode = ['off', 'after_miss', 'always'].includes(merged.setup_help_mode)
            ? merged.setup_help_mode
            : (['off', 'after_miss', 'always'].includes(tp.default_setup_help_mode) ? tp.default_setup_help_mode : 'off');
        out[key] = merged;
    });
    // Backwards compatibility if teacher saved top-level defaults before assignment_presets existed
    if (!saved.guided_practice && tp.default_assignment_mode === 'scaffold') {
        out.guided_practice = {
            ...out.guided_practice,
            guidance_mode: 'walkthrough',
            required_solo_solves: tp.default_guided_required_solo ?? out.guided_practice.required_solo_solves,
            guided_credit_mode: tp.default_guided_credit_mode || out.guided_practice.guided_credit_mode,
            guided_credit_pct: tp.default_guided_credit_pct ?? out.guided_practice.guided_credit_pct,
            on_solo_miss: tp.default_guided_on_solo_miss || out.guided_practice.on_solo_miss,
            safety_net_solo_attempts: tp.default_guided_safety_net === undefined ? out.guided_practice.safety_net_solo_attempts : tp.default_guided_safety_net,
            max_attempts: tp.default_guided_max_attempts === undefined ? out.guided_practice.max_attempts : tp.default_guided_max_attempts
        };
    }
    return out;
}

function getClassDefaultPresetKey(activeClass) {
    const key = activeClass?.tool_policy?.default_assignment_preset;
    return RECOMMENDED_ASSIGNMENT_PRESETS[key] ? key : 'guided_practice';
}

function selectPresetToEdit(presetKey) {
    if (!RECOMMENDED_ASSIGNMENT_PRESETS[presetKey]) return;
    editingPresetKey = presetKey;
    syncClassAssignmentDefaultsUI(getActiveClass());
}

function syncClassAssignmentDefaultsUI(activeClass) {
    const modeEl = document.getElementById('policy-assignment-mode');
    const setupEl = document.getElementById('policy-setup-help-mode');
    const setupWrap = document.getElementById('policy-setup-help-wrap');
    const soloEl = document.getElementById('policy-guided-solo-count');
    const creditModeEl = document.getElementById('policy-guided-credit-mode');
    const creditPctEl = document.getElementById('policy-guided-credit-pct');
    const onMissEl = document.getElementById('policy-guided-on-miss');
    const safetyEl = document.getElementById('policy-guided-safety-net');
    const maxEl = document.getElementById('policy-guided-max-attempts');
    const guidedWrap = document.getElementById('policy-guided-options');
    const titleEl = document.getElementById('preset-editor-title');
    const summaryEl = document.getElementById('preset-editor-summary');
    const defaultBtn = document.getElementById('preset-set-default-btn');

    const disabled = !activeClass || pendingToolPolicySaves.has(String(activeClass.id));
    const presets = getResolvedClassPresets(activeClass);
    const defaultKey = getClassDefaultPresetKey(activeClass);
    const current = presets[editingPresetKey] || presets.guided_practice;
    const rec = RECOMMENDED_ASSIGNMENT_PRESETS[editingPresetKey] || RECOMMENDED_ASSIGNMENT_PRESETS.guided_practice;
    const normMode = current.mode === 'mastery' ? 'scaffold' : (current.mode || 'scaffold');
    const creditMode = current.guided_credit_mode || 'percent';

    Object.entries(RECOMMENDED_ASSIGNMENT_PRESETS).forEach(([key, meta]) => {
        const tab = document.getElementById(`preset-tab-${key}`);
        if (!tab) return;
        tab.disabled = disabled;
        tab.classList.toggle('active', key === editingPresetKey);
        tab.textContent = `${meta.label}${key === defaultKey ? ' ★' : ''}`;
    });

    if (titleEl) {
        titleEl.textContent = `${rec.label} Preset${editingPresetKey === defaultKey ? ' (Class Default)' : ''}`;
    }
    if (summaryEl) summaryEl.textContent = rec.description;
    if (defaultBtn) {
        const isDefault = editingPresetKey === defaultKey;
        defaultBtn.disabled = disabled || isDefault;
        defaultBtn.textContent = isDefault ? '★ Active Class Default' : '★ Set as Class Default';
    }

    if (modeEl) { modeEl.disabled = disabled; modeEl.value = normMode; }
    if (setupEl) {
        setupEl.disabled = disabled || normMode === 'no_hints';
        setupEl.value = normMode === 'no_hints' ? 'off' : (current.setup_help_mode || 'off');
    }
    if (setupWrap) {
        setupWrap.style.opacity = normMode === 'no_hints' ? '0.55' : '1';
    }
    if (soloEl) { soloEl.disabled = disabled; soloEl.value = String(current.required_solo_solves ?? 1); }
    if (creditModeEl) { creditModeEl.disabled = disabled; creditModeEl.value = creditMode; }
    if (creditPctEl) {
        creditPctEl.disabled = disabled || creditMode !== 'percent';
        creditPctEl.style.display = creditMode === 'percent' ? 'block' : 'none';
        creditPctEl.value = String(current.guided_credit_pct ?? 50);
    }
    if (onMissEl) { onMissEl.disabled = disabled; onMissEl.value = current.on_solo_miss || 'auto_hints'; }
    if (safetyEl) {
        safetyEl.disabled = disabled;
        const safetyVal = current.safety_net_solo_attempts;
        safetyEl.value = safetyVal === null || safetyVal === undefined ? '' : String(safetyVal);
    }
    if (maxEl) {
        maxEl.disabled = disabled;
        maxEl.value = current.max_attempts ? String(current.max_attempts) : '';
    }
    if (guidedWrap) {
        guidedWrap.style.display = normMode === 'scaffold' ? 'grid' : 'none';
    }
}

async function saveAssignmentPresetsPolicy(activeClass, presets, defaultPresetKey) {
    const id = String(activeClass.id);
    if (pendingToolPolicySaves.has(id)) return;
    const previous = activeClass.tool_policy || {};
    const def = presets[defaultPresetKey] || presets.guided_practice;
    const cleanPresets = {};
    Object.keys(RECOMMENDED_ASSIGNMENT_PRESETS).forEach(key => {
        const p = presets[key];
        cleanPresets[key] = {
            mode: p.mode,
            guidance_mode: autoGuidanceForPresetMode(p.mode),
            setup_help_mode: p.mode === 'no_hints' ? 'off' : (p.setup_help_mode || 'off'),
            required_solo_solves: p.required_solo_solves,
            guided_credit_mode: p.guided_credit_mode,
            guided_credit_pct: p.guided_credit_pct,
            on_solo_miss: p.on_solo_miss,
            safety_net_solo_attempts: p.safety_net_solo_attempts,
            max_attempts: p.max_attempts
        };
    });

    const policy = {
        ...previous,
        default_assignment_preset: defaultPresetKey,
        default_assignment_mode: def.mode,
        default_assignment_guidance_mode: autoGuidanceForPresetMode(def.mode),
        default_setup_help_mode: def.mode === 'no_hints' ? 'off' : (def.setup_help_mode || 'off'),
        default_guided_required_solo: def.required_solo_solves,
        default_guided_credit_mode: def.guided_credit_mode,
        default_guided_credit_pct: def.guided_credit_pct,
        default_guided_on_solo_miss: def.on_solo_miss,
        default_guided_safety_net: def.safety_net_solo_attempts,
        default_guided_max_attempts: def.max_attempts,
        assignment_presets: cleanPresets
    };
    pendingToolPolicySaves.add(id);
    syncClassAssignmentDefaultsUI(activeClass);
    try {
        const response = await fetch(`/api/teacher/classes/${encodeURIComponent(id)}/settings`, {
            method: 'PATCH', headers: getAuthHeaders(), body: JSON.stringify({ tool_policy: policy })
        });
        const result = await response.json();
        if (!response.ok) throw new Error(result.detail || 'Could not save assignment preset.');
        activeClass.tool_policy = result.tool_policy;
        if (getActiveClass()?.id === activeClass.id) {
            const statusEl = document.getElementById('class-settings-status');
            if (statusEl) {
                statusEl.style.display = 'flex';
                setTimeout(() => { statusEl.style.display = 'none'; }, 2500);
            }
        }
    } catch (error) {
        window.showToast?.(error.message || 'Could not save assignment preset.', { type: 'error' });
    } finally {
        pendingToolPolicySaves.delete(id);
        syncClassAssignmentDefaultsUI(getActiveClass());
    }
}

async function setSelectedPresetAsDefault() {
    const activeClass = getActiveClass();
    if (!activeClass) return;
    const presets = getResolvedClassPresets(activeClass);
    await saveAssignmentPresetsPolicy(activeClass, presets, editingPresetKey);
}

async function resetSelectedPresetToRecommended() {
    const activeClass = getActiveClass();
    if (!activeClass) return;
    const presets = getResolvedClassPresets(activeClass);
    presets[editingPresetKey] = { ...RECOMMENDED_ASSIGNMENT_PRESETS[editingPresetKey] };
    await saveAssignmentPresetsPolicy(activeClass, presets, getClassDefaultPresetKey(activeClass));
}

async function updateClassAssignmentDefaults() {
    const activeClass = getActiveClass();
    if (!activeClass) return;
    const presets = getResolvedClassPresets(activeClass);
    const mode = document.getElementById('policy-assignment-mode')?.value || 'scaffold';
    const setupHelpMode = mode === 'no_hints'
        ? 'off'
        : (document.getElementById('policy-setup-help-mode')?.value || 'off');
    const creditMode = document.getElementById('policy-guided-credit-mode')?.value || 'percent';
    const rawPct = parseInt(document.getElementById('policy-guided-credit-pct')?.value, 10);
    const creditPct = Number.isInteger(rawPct) ? Math.min(100, Math.max(0, rawPct)) : 50;
    const rawSafety = (document.getElementById('policy-guided-safety-net')?.value || '').trim();
    const parsedSafety = rawSafety === '' ? null : parseInt(rawSafety, 10);
    const safetyNet = Number.isInteger(parsedSafety) && parsedSafety >= 1 ? Math.min(50, parsedSafety) : null;
    const rawMax = (document.getElementById('policy-guided-max-attempts')?.value || '').trim();
    const parsedMax = rawMax === '' ? null : parseInt(rawMax, 10);
    const maxAttempts = Number.isInteger(parsedMax) && parsedMax >= 1 ? Math.min(100, parsedMax) : null;
    const rawSolo = parseInt(document.getElementById('policy-guided-solo-count')?.value, 10);
    const soloCount = Number.isInteger(rawSolo) ? Math.min(50, Math.max(1, rawSolo)) : 1;

    presets[editingPresetKey] = {
        ...presets[editingPresetKey],
        mode,
        guidance_mode: autoGuidanceForPresetMode(mode),
        setup_help_mode: setupHelpMode,
        required_solo_solves: soloCount,
        guided_credit_mode: creditMode,
        guided_credit_pct: creditPct,
        on_solo_miss: document.getElementById('policy-guided-on-miss')?.value || 'auto_hints',
        safety_net_solo_attempts: safetyNet,
        max_attempts: maxAttempts
    };
    await saveAssignmentPresetsPolicy(activeClass, presets, getClassDefaultPresetKey(activeClass));
}

function showSettingsFeedback(message, isError = false) {
    const feedback = document.getElementById('settings-feedback');
    feedback.textContent = message;
    feedback.style.color = isError ? '#b91c1c' : '#475569';
    feedback.style.display = 'block';
}

function loadClassSettingsPanel() {
    const activeClass = getActiveClass();
    const notationSelect = document.getElementById('class-notation-select');
    const statusEl = document.getElementById('class-settings-status');

    if (!activeClass) {
        notationSelect.disabled = true;
        document.querySelectorAll('#class-settings-view input[type="checkbox"]').forEach(input => {
            input.disabled = true;
            input.checked = true;
        });
        syncClassAssignmentDefaultsUI(null);
        syncClassAssessmentDefaultsUI(null);
        if (statusEl) statusEl.style.display = 'none';
        return;
    }

    notationSelect.disabled = pendingNotationSaves.has(String(activeClass.id));
    notationSelect.value = activeClass.default_notation || 'ab';

    document.querySelectorAll('#class-settings-view input[type="checkbox"]').forEach(input => {
        input.disabled = pendingToolPolicySaves.has(String(activeClass.id));
        input.checked = activeClass.tool_policy?.[input.dataset.tool] !== false;
    });
    syncClassAssignmentDefaultsUI(activeClass);
    syncClassAssessmentDefaultsUI(activeClass);

    if (statusEl) statusEl.style.display = 'none';
}

function syncArchiveClassUI(activeClass) {
    const section = document.getElementById('archive-class-section');
    const heading = document.getElementById('archive-class-heading');
    const desc = document.getElementById('archive-class-description');
    const btn = document.getElementById('archive-class-btn');
    if (!section || !heading || !desc || !btn) return;
    const isArchived = Boolean(activeClass?.is_archived);
    if (isArchived) {
        section.style.borderColor = '#93c5fd';
        section.style.background = '#eff6ff';
        heading.style.color = '#1e3a8a';
        heading.textContent = '♻️ Unarchive Course';
        desc.style.color = '#1e40af';
        desc.textContent = 'Restore this course back into your active working classes. Students will see its active assignments again and can join using its code.';
        btn.style.borderColor = '#2563eb';
        btn.style.color = '#1d4ed8';
        btn.textContent = '♻️ Unarchive Course';
    } else {
        section.style.borderColor = '#fcd34d';
        section.style.background = '#fffbeb';
        heading.style.color = '#92400e';
        heading.textContent = '📦 Archive Course';
        desc.style.color = '#78350f';
        desc.textContent = 'Archive this course to remove it from your active working classes and student task lists. All gradebooks, rosters, and assignments remain saved so you can view or unarchive it later.';
        btn.style.borderColor = '#d97706';
        btn.style.color = '#92400e';
        btn.textContent = '📦 Archive Course';
    }
    btn.disabled = !activeClass;
}

function renderArchivedClassesList() {
    const container = document.getElementById('archived-classes-list');
    if (!container) return;
    const archived = currentClasses.filter(cls => Boolean(cls.is_archived));
    container.replaceChildren();
    if (!archived.length) {
        const empty = document.createElement('p');
        empty.style.cssText = 'margin: 0; color: #94a3b8; font-size: 0.9rem;';
        empty.textContent = 'No archived courses.';
        container.appendChild(empty);
        return;
    }
    archived.forEach(cls => {
        const row = document.createElement('div');
        row.style.cssText = 'display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap; padding: 10px 12px; border: 1px solid #e2e8f0; border-radius: 8px; background: #fff;';

        const info = document.createElement('div');
        const title = document.createElement('strong');
        title.style.color = '#1e293b';
        title.textContent = cls.name || 'Archived Course';
        info.appendChild(title);
        if (cls.archived_at) {
            const meta = document.createElement('div');
            meta.style.cssText = 'font-size: 0.78rem; color: #64748b;';
            const d = new Date(cls.archived_at);
            meta.textContent = Number.isNaN(d.getTime()) ? 'Archived' : `Archived ${d.toLocaleDateString()}`;
            info.appendChild(meta);
        }

        const actions = document.createElement('div');
        actions.style.cssText = 'display: flex; gap: 6px; flex-wrap: wrap;';

        const viewBtn = document.createElement('button');
        viewBtn.type = 'button';
        viewBtn.className = 'btn-secondary btn-sm';
        viewBtn.textContent = '👁 View';
        viewBtn.addEventListener('click', () => viewArchivedClass(cls.id));

        const restoreBtn = document.createElement('button');
        restoreBtn.type = 'button';
        restoreBtn.className = 'btn-primary btn-sm';
        restoreBtn.textContent = '♻️ Unarchive';
        restoreBtn.addEventListener('click', () => restoreActiveClass(cls.id));

        actions.append(viewBtn, restoreBtn);
        row.append(info, actions);
        container.appendChild(row);
    });
}

function viewArchivedClass(classId) {
    setClassArchiveFilter(true, classId);
    switchView('gradebook');
}

function loadClassSettings() {
    const activeClass = getActiveClass();
    const nameInput = document.getElementById('settings-class-name');
    const feedback = document.getElementById('settings-feedback');
    nameInput.value = activeClass?.name || '';
    nameInput.disabled = !activeClass;
    document.querySelectorAll('#settings-view button').forEach(button => {
        if (button.closest('#archived-classes-list')) return;
        button.disabled = !activeClass;
    });
    document.getElementById('policy-mastery-passes').disabled = !activeClass || pendingToolPolicySaves.has(String(activeClass.id));
    document.getElementById('policy-corrections-scope').disabled = !activeClass || pendingToolPolicySaves.has(String(activeClass.id));
    syncArchiveClassUI(activeClass);
    renderArchivedClassesList();
    if (feedback) feedback.style.display = 'none';
    if (!activeClass) showSettingsFeedback('Select a class to manage its settings.', true);
}

async function saveClassSettings() {
    const activeClass = getActiveClass();
    if (!activeClass) return showSettingsFeedback('Select a class first.', true);
    const id = String(activeClass.id);
    if (pendingToolPolicySaves.has(id)) return;
    const policy = {
        ...activeClass.tool_policy,
        mastery_required_passes: Number(document.getElementById('policy-mastery-passes').value),
        corrections_scope: document.getElementById('policy-corrections-scope').value
    };
    pendingToolPolicySaves.add(id);
    document.querySelectorAll('#class-settings-view input[type="checkbox"]').forEach(input => { input.disabled = true; });
    document.getElementById('policy-mastery-passes').disabled = true;
    document.getElementById('policy-corrections-scope').disabled = true;
    try {
        const response = await fetch(`/api/teacher/classes/${encodeURIComponent(id)}/settings`, {
            method: 'PATCH', headers: getAuthHeaders(), body: JSON.stringify({ tool_policy: policy })
        });
        const result = await response.json();
        if (!response.ok) throw new Error(result.detail || 'Could not save mastery policy.');
        activeClass.tool_policy = result.tool_policy;
        if (getActiveClass()?.id === activeClass.id) showSettingsFeedback('Mastery and corrections policy saved.');
    } catch (error) {
        if (getActiveClass()?.id === activeClass.id) {
            document.getElementById('policy-mastery-passes').value = String(activeClass.tool_policy?.mastery_required_passes || 2);
            document.getElementById('policy-corrections-scope').value = activeClass.tool_policy?.corrections_scope || 'missed_steps';
            showSettingsFeedback(error.message || 'Could not save mastery policy.', true);
        }
    } finally {
        pendingToolPolicySaves.delete(id);
        const currentClass = getActiveClass();
        const disabled = !currentClass || pendingToolPolicySaves.has(String(currentClass.id));
        document.querySelectorAll('#class-settings-view input[type="checkbox"]').forEach(input => { input.disabled = disabled; });
        document.getElementById('policy-mastery-passes').disabled = disabled;
        document.getElementById('policy-corrections-scope').disabled = disabled;
    }
}

async function renameActiveClass() {
    const activeClass = getActiveClass();
    const name = document.getElementById('settings-class-name').value.trim();
    if (!activeClass) return showSettingsFeedback('Select a class first.', true);
    if (!name) return showSettingsFeedback('Enter a section name.', true);

    try {
        const response = await fetch(`/api/teacher/classes/${encodeURIComponent(activeClass.id)}`, {
            method: 'PATCH',
            headers: getAuthHeaders(),
            body: JSON.stringify({ name })
        });
        const result = await response.json();
        if (!response.ok) throw new Error(result.detail || 'Could not rename this section.');
        activeClass.name = result.name;
        const option = Array.from(document.getElementById('class-select').options)
            .find(item => item.value === String(activeClass.id));
        if (option) option.textContent = activeClass.is_archived ? `${result.name} (Archived)` : result.name;
        renderArchivedClassesList();
        showSettingsFeedback('Section name updated.');
    } catch (error) {
        showSettingsFeedback(error.message || 'Could not rename this section.', true);
    }
}

async function regenerateActiveJoinCode() {
    const activeClass = getActiveClass();
    if (!activeClass) return showSettingsFeedback('Select a class first.', true);
    if (!(await window.showConfirm('Regenerate this section’s student join code? The old code will stop working.', { title: 'Regenerate Join Code?', confirmText: 'Regenerate', danger: true }))) return;

    try {
        const response = await fetch(`/api/teacher/classes/${encodeURIComponent(activeClass.id)}/join-code`, {
            method: 'POST',
            headers: getAuthHeaders()
        });
        const result = await response.json();
        if (!response.ok) throw new Error(result.detail || 'Could not regenerate the join code.');
        activeClass.join_code = result.join_code;
        document.getElementById('active-code-badge').textContent = result.join_code;
        showSettingsFeedback('Student join code regenerated.');
    } catch (error) {
        showSettingsFeedback(error.message || 'Could not regenerate the join code.', true);
    }
}

async function toggleArchiveActiveClass() {
    const activeClass = getActiveClass();
    if (!activeClass) return showSettingsFeedback('Select a class first.', true);
    if (activeClass.is_archived) return restoreActiveClass(activeClass.id);
    return archiveActiveClass(activeClass.id);
}

async function archiveActiveClass(targetClassId = null) {
    const targetClass = targetClassId
        ? currentClasses.find(c => String(c.id) === String(targetClassId))
        : getActiveClass();
    if (!targetClass) return showSettingsFeedback('Select a class first.', true);
    const confirmed = await window.showConfirm(
        `Archive "${targetClass.name}"? It will be removed from your active working classes and student task lists, while keeping all gradebooks, rosters, and assignments accessible in Archived Classes.`,
        { title: 'Archive Course?', confirmText: 'Archive Course' }
    );
    if (!confirmed) return;

    try {
        const response = await fetch(`/api/teacher/classes/${encodeURIComponent(targetClass.id)}/archive`, {
            method: 'PATCH',
            headers: getAuthHeaders()
        });
        const result = await response.json().catch(() => ({}));
        if (!response.ok) throw new Error(result.detail || 'Could not archive this course.');
        showArchivedClasses = false;
        window.showToast?.(`Archived "${targetClass.name}". You can view or unarchive it anytime under Archived Classes.`, { type: 'success' });
        await loadTeacherClasses();
        switchView('gradebook');
    } catch (error) {
        showSettingsFeedback(error.message || 'Could not archive this course.', true);
        window.showToast?.(error.message || 'Could not archive this course.', { type: 'error' });
    }
}

async function restoreActiveClass(targetClassId = null) {
    const targetClass = targetClassId
        ? currentClasses.find(c => String(c.id) === String(targetClassId))
        : getActiveClass();
    if (!targetClass) return showSettingsFeedback('Select a class first.', true);
    const confirmed = await window.showConfirm(
        `Unarchive "${targetClass.name}" and return it to your active working classes?`,
        { title: 'Unarchive Course?', confirmText: 'Unarchive Course' }
    );
    if (!confirmed) return;

    try {
        const response = await fetch(`/api/teacher/classes/${encodeURIComponent(targetClass.id)}/restore`, {
            method: 'PATCH',
            headers: getAuthHeaders()
        });
        const result = await response.json().catch(() => ({}));
        if (!response.ok) throw new Error(result.detail || 'Could not unarchive this course.');
        showArchivedClasses = false;
        window.showToast?.(`Unarchived "${targetClass.name}".`, { type: 'success' });
        await loadTeacherClasses(targetClass.id);
        switchView('gradebook');
    } catch (error) {
        showSettingsFeedback(error.message || 'Could not unarchive this course.', true);
        window.showToast?.(error.message || 'Could not unarchive this course.', { type: 'error' });
    }
}

async function refreshRoster(force = true) {
    const classId = document.getElementById('class-select').value;
    const tbody = document.getElementById('roster-tbody');
    if (!classId) {
        tbody.innerHTML = `<tr><td colspan="4" style="color: #94a3b8; padding: 24px;">Select a class to view the roster.</td></tr>`;
        return;
    }
    if (!force && teacherCache.roster !== null) {
        renderRoster(teacherCache.roster, classId);
        return;
    }
    try {
        if (force || teacherCache.roster === null) {
            tbody.innerHTML = `<tr><td colspan="5" style="color: #94a3b8; padding: 24px;">Loading roster...</td></tr>`;
        }
        const students = await fetchTeacherData(
            'roster', classId, `/api/teacher/roster/${encodeURIComponent(classId)}`, force
        );
        if (students === null || teacherCache.classId !== classId || teacherCache.roster !== students) return;
        renderRoster(students, classId);
    } catch (error) {
        if (teacherCache.classId !== classId) return;
        tbody.innerHTML = `<tr><td colspan="5" style="color: #ef4444; padding: 24px;">${escapeHtml(error.message || 'Failed to fetch roster.')}</td></tr>`;
    }
}

function renderRoster(students, classId) {
    const tbody = document.getElementById('roster-tbody');
    if (students.length === 0) {
        tbody.innerHTML = `<tr><td colspan="5" style="color: #94a3b8; padding: 24px;">No students enrolled yet. Share the join code with your class!</td></tr>`;
        return;
    }
    const activeClass = currentClasses.find(cls => String(cls.id) === String(classId)) || getActiveClass();
    const overrides = (activeClass?.tool_policy?.student_setup_overrides && typeof activeClass.tool_policy.student_setup_overrides === 'object')
        ? activeClass.tool_policy.student_setup_overrides
        : {};
    tbody.replaceChildren();
    students.forEach(st => {
        const tr = document.createElement('tr');
        const nameCell = document.createElement('td');
        nameCell.className = 'col-left';
        const name = document.createElement('strong');
        name.textContent = st.name || 'Student';
        nameCell.appendChild(name);
        const emailCell = document.createElement('td');
        emailCell.textContent = st.email || '';
        const joinedCell = document.createElement('td');
        joinedCell.textContent = st.joined_at && st.joined_at !== 'Enrolled'
            ? new Date(st.joined_at).toLocaleDateString()
            : 'Enrolled';
        const setupCell = document.createElement('td');
        const setupSelect = document.createElement('select');
        setupSelect.className = 'roster-setup-select';
        setupSelect.style.cssText = 'padding: 5px 8px; border: 1px solid #cbd5e1; border-radius: 6px; font-size: 0.82rem; background: #fff;';
        setupSelect.setAttribute('aria-label', `Komorebi Show Setup for ${st.name || 'Student'}`);
        [
            ['', 'Use Assignment Default'],
            ['after_miss', '☀️ After 1st Miss'],
            ['always', '☀️ Always Available'],
            ['off', 'Always Off']
        ].forEach(([val, lbl]) => setupSelect.add(new Option(lbl, val)));
        setupSelect.value = overrides[String(st.id)] || '';
        setupSelect.addEventListener('change', () =>
            updateStudentSetupOverride(classId, st.id, st.name || 'Student', setupSelect.value, setupSelect)
        );
        setupCell.appendChild(setupSelect);

        const actionsCell = document.createElement('td');
        const removeButton = document.createElement('button');
        removeButton.type = 'button';
        removeButton.className = 'btn-danger-subtle btn-sm';
        removeButton.textContent = 'Remove';
        removeButton.addEventListener('click', () =>
            removeStudentFromClass(classId, st.id, st.name || 'Student')
        );
        actionsCell.appendChild(removeButton);
        tr.append(nameCell, emailCell, joinedCell, setupCell, actionsCell);
        tbody.appendChild(tr);
    });
}

async function updateStudentSetupOverride(classId, studentId, studentName, value, selectEl) {
    const activeClass = currentClasses.find(cls => String(cls.id) === String(classId)) || getActiveClass();
    if (!activeClass) return;
    const id = String(activeClass.id);
    const previous = activeClass.tool_policy || {};
    const nextOverrides = { ...(previous.student_setup_overrides || {}) };
    if (['off', 'after_miss', 'always'].includes(value)) {
        nextOverrides[String(studentId)] = value;
    } else {
        delete nextOverrides[String(studentId)];
    }
    const policy = {
        ...previous,
        student_setup_overrides: nextOverrides
    };
    if (selectEl) selectEl.disabled = true;
    try {
        const response = await fetch(`/api/teacher/classes/${encodeURIComponent(id)}/settings`, {
            method: 'PATCH',
            headers: getAuthHeaders(),
            body: JSON.stringify({ tool_policy: policy })
        });
        const result = await response.json().catch(() => ({}));
        if (!response.ok) throw new Error(result.detail || 'Could not update student Show Setup setting.');
        activeClass.tool_policy = result.tool_policy;
        const labelMap = {
            '': 'Use Assignment Default',
            after_miss: 'After 1st Miss',
            always: 'Always Available',
            off: 'Always Off'
        };
        window.showToast?.(`Saved Komorebi Show Setup for ${studentName}: ${labelMap[value] || 'Default'}`, { type: 'success' });
    } catch (error) {
        if (selectEl) selectEl.value = (previous.student_setup_overrides || {})[String(studentId)] || '';
        window.showToast?.(error.message || 'Could not update student setting.', { type: 'error' });
    } finally {
        if (selectEl) selectEl.disabled = false;
    }
}

async function removeStudentFromClass(classId, studentId, studentName) {
    if (!(await window.showConfirm(`Remove ${studentName} from this class section?`, { title: 'Remove Student?', confirmText: 'Remove', danger: true }))) return;
    try {
        const response = await fetch(
            `/api/teacher/classes/${encodeURIComponent(classId)}/students/${encodeURIComponent(studentId)}`,
            { method: 'DELETE', headers: getAuthHeaders() }
        );
        const result = await response.json().catch(() => ({}));
        if (!response.ok) throw new Error(result.detail || 'Could not remove this student.');
        if (teacherCache.classId === classId) {
            invalidateTeacherCache('roster', 'gradebook');
            await Promise.all([refreshRoster(false), loadGradebook(false)]);
        }
    } catch (error) {
        window.showToast?.(error.message || 'Could not remove this student.', { type: 'error' });
    }
}

function sortAssessmentsArray(assessments) {
    return [...assessments].sort((a, b) => {
        let comparison;
        if (assessSortField === 'due_date') {
            const aMissing = !a.due_date;
            const bMissing = !b.due_date;
            if (aMissing || bMissing) return aMissing === bMissing ? 0 : (aMissing ? 1 : -1);
            comparison = new Date(a.due_date).getTime() - new Date(b.due_date).getTime();
        } else if (assessSortField === 'title') {
            comparison = String(a.title || '').localeCompare(String(b.title || ''));
        } else if (assessSortField === 'type') {
            comparison = String(a.type || '').localeCompare(String(b.type || ''));
        } else {
            comparison = new Date(a.created_at).getTime() - new Date(b.created_at).getTime();
        }
        return assessSortAsc ? comparison : -comparison;
    });
}

function handleAssessSort(field) {
    if (assessSortField === field) {
        assessSortAsc = !assessSortAsc;
    } else {
        assessSortField = field;
        assessSortAsc = true;
    }
    ['title', 'type', 'due_date'].forEach(sortField => {
        const indicator = document.getElementById(`sort-indicator-${sortField}`);
        if (indicator) {
            indicator.textContent = assessSortField === sortField
                ? (assessSortAsc ? '▲' : '▼')
                : '↕';
        }
    });
    renderAssessmentsList();
}

async function loadAssessments(force = true) {
    const classId = document.getElementById('class-select').value;
    const tbody = document.getElementById('assess-tbody');
    if (!classId) {
        currentAssessments = [];
        tbody.innerHTML = `<tr><td colspan="5" style="color: #94a3b8; padding: 24px;">Select a class to view assessments.</td></tr>`;
        return;
    }
    if (!force && teacherCache.assessments !== null) {
        currentAssessments = teacherCache.assessments.filter(item =>
            Boolean(item.is_active) !== showArchivedAssessments
        );
        renderAssessmentsList();
        return;
    }

    try {
        if (force || teacherCache.assessments === null) {
            tbody.innerHTML = `<tr><td colspan="5" style="color: #94a3b8; padding: 24px;">Loading assessments...</td></tr>`;
        }
        const assessments = await fetchTeacherData(
            'assessments', classId,
            `/api/teacher/assessments/${encodeURIComponent(classId)}?include_archived=true`,
            force
        );
        if (assessments === null || teacherCache.classId !== classId || teacherCache.assessments !== assessments) return;
        currentAssessments = assessments.filter(item =>
            Boolean(item.is_active) !== showArchivedAssessments
        );
        currentAssessments = sortAssessmentsArray(currentAssessments);
        renderAssessmentsList();
    } catch (e) {
        if (teacherCache.classId !== classId) return;
        tbody.innerHTML = `<tr><td colspan="5" style="color: #ef4444; padding: 24px;">Failed to load assessments.</td></tr>`;
    }
}

function renderAssessmentsList() {
    const tbody = document.getElementById('assess-tbody');
    currentAssessments = sortAssessmentsArray(currentAssessments);
    tbody.replaceChildren();

    if (currentAssessments.length === 0) {
        const message = showArchivedAssessments
            ? 'No archived assignments or tests.'
            : 'No active assignments or tests created yet.';
        tbody.innerHTML = `<tr><td colspan="5" style="color: #94a3b8; padding: 24px;">${message}</td></tr>`;
        return;
    }

    const makeIconButton = (icon, tooltip, onClick, extraClass = '') => {
        const button = document.createElement('button');
        button.type = 'button';
        button.className = `icon-action-btn${extraClass ? ` ${extraClass}` : ''}`;
        button.textContent = icon;
        button.title = tooltip;
        button.dataset.tooltip = tooltip;
        button.setAttribute('aria-label', tooltip);
        button.addEventListener('click', onClick);
        return button;
    };

    currentAssessments.forEach(item => {
        const tr = document.createElement('tr');
        const title = String(item.title || '');
        const itemType = String(item.type || 'assignment');
        const count = item.assessment_submissions?.[0]?.count || 0;
        const dueCell = item.due_date
            ? escapeHtml(new Date(item.due_date).toLocaleDateString())
            : '<span style="color: #94a3b8;">—</span>';
        tr.innerHTML = `
            <td class="col-left"><span class="title-cell-wrap"><strong>${escapeHtml(title)}</strong></span></td>
            <td style="font-size: 0.85rem;">${dueCell}</td>
            <td style="font-size: 0.85rem; color: #475569;">${count} completed</td>
            <td class="results-cell"></td>
            <td class="actions-cell"></td>
        `;

        const titleCell = tr.querySelector('.title-cell-wrap');
        if (itemType === 'test' && item.config?.access_code) {
            const pinBadge = document.createElement('span');
            pinBadge.className = 'assess-meta-pill';
            pinBadge.textContent = '🔒 PIN';
            titleCell.appendChild(pinBadge);
        }
        if (itemType === 'test' && item.config?.time_limit_minutes) {
            const timeBadge = document.createElement('span');
            timeBadge.className = 'assess-meta-pill';
            timeBadge.textContent = `⏱ ${item.config.time_limit_minutes}m`;
            titleCell.appendChild(timeBadge);
        }
        if (itemType === 'test' && item.config?.results_release_mode === 'full_review') {
            const releaseBadge = document.createElement('span');
            releaseBadge.className = 'assess-meta-pill';
            releaseBadge.style.cssText = 'background:#dcfce7;color:#166534;border:1px solid #86efac;';
            releaseBadge.textContent = '📋 Review Released';
            titleCell.appendChild(releaseBadge);
        }
        if (itemType === 'test_correction') {
            const corrBadge = document.createElement('span');
            corrBadge.className = 'assess-meta-pill';
            corrBadge.textContent = 'Corrections';
            titleCell.appendChild(corrBadge);
        }

        const liveUrl = `/teacher/assessments/${encodeURIComponent(item.id)}/live?title=${encodeURIComponent(title)}&type=${encodeURIComponent(itemType)}`;
        const liveLink = document.createElement('a');
        liveLink.href = liveUrl;
        liveLink.target = '_blank';
        liveLink.rel = 'noopener noreferrer';
        liveLink.className = 'btn-primary btn-sm';
        liveLink.style.cssText = 'text-decoration: none; display: inline-flex; align-items: center; gap: 4px; white-space: nowrap;';
        liveLink.textContent = 'Live & Results ↗';
        liveLink.title = 'Open Live & Results in a full-page tab (in-progress students, remote help preview, overrides, and submitted results)';
        tr.querySelector('.results-cell').appendChild(liveLink);

        const actionsGroup = document.createElement('div');
        actionsGroup.className = 'assess-actions-group';
        actionsGroup.appendChild(makeIconButton('✎', 'Edit assignment', () => editAssessment(item.id)));
        actionsGroup.appendChild(makeIconButton('📋', 'Duplicate', () => duplicateAssessment(item.id)));
        if (!showArchivedAssessments && itemType === 'test') {
            actionsGroup.appendChild(makeIconButton('🩹', 'Create test corrections', () => createTestCorrections(item.id, title)));
        }
        actionsGroup.appendChild(makeIconButton('🖨', 'Print worksheet / answer key', () => {
            window.open(`/teacher/assessments/${encodeURIComponent(item.id)}/print`, '_blank', 'noopener,noreferrer');
        }));
        if (!showArchivedAssessments) {
            actionsGroup.appendChild(makeIconButton('🗑', 'Move to Trash', () => archiveAssessment(item.id, title), 'is-danger'));
        } else {
            actionsGroup.appendChild(makeIconButton('♻', 'Restore', () => restoreAssessment(item.id, title)));
        }
        tr.querySelector('.actions-cell').appendChild(actionsGroup);
        tbody.appendChild(tr);
    });
}

function editAssessment(assessmentId) {
    window.location.href = '/teacher/assignments/new?edit_id=' + encodeURIComponent(assessmentId);
}

function duplicateAssessment(assessmentId) {
    invalidateTeacherCache('assessments');
    window.location.href = '/teacher/assignments/new?clone_from=' + assessmentId;
}

function setTaskArchiveFilter(showArchived) {
    showArchivedAssessments = Boolean(showArchived);
    document.getElementById('filter-active-tasks-btn')?.classList.toggle('active', !showArchivedAssessments);
    document.getElementById('filter-archived-tasks-btn')?.classList.toggle('active', showArchivedAssessments);
    loadAssessments(false);
}

async function changeAssessmentArchiveState(assessmentId, makeActive) {
    const classId = teacherCache.classId;
    const item = currentAssessments.find(assessment => assessment.id === assessmentId);
    if (!item || pendingAssessmentChanges.has(assessmentId)) return;
    pendingAssessmentChanges.set(assessmentId, classId);
    currentAssessments = currentAssessments.filter(assessment => assessment.id !== assessmentId);
    if (teacherCache.assessments !== null) {
        teacherCache.assessments = teacherCache.assessments.filter(assessment => assessment.id !== assessmentId);
    }
    teacherRequests.assessments = null;
    teacherRequestVersions.assessments += 1;
    invalidateTeacherCache('gradebook');
    renderAssessmentsList();

    const action = makeActive ? 'restore' : 'archive';
    let updatedItem = item;
    let failure = null;
    let reloadAssessments = false;
    try {
        const response = await fetch(
            `/api/teacher/assessments/${encodeURIComponent(assessmentId)}/${action}`,
            { method: 'PATCH', headers: getAuthHeaders() }
        );
        if (!response.ok) {
            let detail;
            try {
                const result = await response.json();
                detail = typeof result.detail === 'string' ? result.detail : null;
            } catch (error) {
                console.warn(`Could not read ${action} error response:`, error);
            }
            throw new Error(detail || `Could not ${action} this assessment (${response.status}).`);
        }
        updatedItem = { ...item, is_active: makeActive };
    } catch (error) {
        failure = error;
    } finally {
        pendingAssessmentChanges.delete(assessmentId);
        if (teacherCache.classId === classId) {
            teacherRequests.assessments = null;
            teacherRequestVersions.assessments += 1;
            if (teacherCache.assessments !== null) {
                teacherCache.assessments = [
                    ...teacherCache.assessments.filter(assessment => assessment.id !== assessmentId),
                    updatedItem
                ];
                currentAssessments = teacherCache.assessments.filter(assessment =>
                    Boolean(assessment.is_active) !== showArchivedAssessments
                );
                renderAssessmentsList();
            } else {
                currentAssessments = currentAssessments.filter(assessment => assessment.id !== assessmentId);
                if (Boolean(updatedItem.is_active) !== showArchivedAssessments) currentAssessments.push(updatedItem);
                renderAssessmentsList();
                reloadAssessments = activeView === 'assessments';
            }
            invalidateTeacherCache('gradebook');
            if (activeView === 'gradebook') loadGradebook(false);
        }
    }
    if (failure) window.showToast?.(failure.message || `Could not ${action} this assessment.`, { type: 'error' });
    if (reloadAssessments) loadAssessments(false);
}

async function archiveAssessment(assessmentId, title) {
    if (!(await window.showConfirm(`Archive "${title}"? Students will no longer be able to access it.`, { title: 'Archive Task?', confirmText: 'Archive', danger: true }))) return;
    return changeAssessmentArchiveState(assessmentId, false);
}

async function restoreAssessment(assessmentId, title) {
    if (!(await window.showConfirm(`Restore "${title}" to active assignments?`, { title: 'Restore Task?', confirmText: 'Restore' }))) return;
    return changeAssessmentArchiveState(assessmentId, true);
}

async function exportGradebookCSV() {
    const classId = document.getElementById('class-select').value;
    if (!classId) {
        window.showToast?.('Select a class before exporting the gradebook.', { type: 'warning' });
        return;
    }
    try {
        const response = await fetch(
            `/api/teacher/gradebook/${encodeURIComponent(classId)}/export-csv`,
            { headers: getAuthHeaders() }
        );
        if (!response.ok) throw new Error(`Could not export gradebook (${response.status}).`);
        const downloadUrl = URL.createObjectURL(await response.blob());
        const link = document.createElement('a');
        link.href = downloadUrl;
        link.download = `gradebook_${classId}.csv`;
        document.body.appendChild(link);
        link.click();
        link.remove();
        URL.revokeObjectURL(downloadUrl);
    } catch (error) {
        window.showToast?.(error.message || 'Could not export gradebook.', { type: 'error' });
    }
}

let canvasExportState = null;

function chooseCanvasTemplate() {
    if (!document.getElementById('class-select').value) {
        window.showToast?.('Select a class before exporting the gradebook.', { type: 'warning' });
        return;
    }
    document.getElementById('canvas-template-file').click();
}

function renderCanvasMatches(container, items, candidates, suggestions, description) {
    container.replaceChildren();
    items.forEach(item => {
        const label = document.createElement('label');
        label.style.cssText = 'display: grid; gap: 4px; margin: 8px 0;';
        const text = document.createElement('span');
        text.textContent = description(item);
        const select = document.createElement('select');
        select.dataset.itemId = item.id;
        select.required = true;
        select.add(new Option('Select a Canvas match...', ''));
        candidates.forEach(candidate => {
            const caption = candidate.header
                ? `${candidate.header} — ${candidate.points_possible || 'unknown'} points`
                : `${candidate.name} — ID ${candidate.canvas_id}, login ${candidate.sis_login_id || '(none)'}, ${candidate.section || 'no section'}`;
            select.add(new Option(caption, String(candidate.index)));
        });
        if (suggestions[item.id] !== undefined) select.value = String(suggestions[item.id]);
        label.append(text, select);
        container.appendChild(label);
    });
}

async function previewCanvasTemplate(event) {
    const file = event.target.files[0];
    event.target.value = '';
    if (!file) return;
    const classId = document.getElementById('class-select').value;
    try {
        if (file.size > 5000000) throw new Error('The Canvas CSV must be no larger than 5 MB.');
        const canvasCsv = await file.text();
        const response = await fetch(`/api/teacher/gradebook/${encodeURIComponent(classId)}/canvas-preview`, {
            method: 'POST', headers: getAuthHeaders(), body: JSON.stringify({ canvas_csv: canvasCsv })
        });
        const result = await response.json();
        if (!response.ok) throw new Error(result.detail || 'Could not read the Canvas CSV.');
        if (document.getElementById('class-select').value !== classId) throw new Error('The selected class changed. Choose the Canvas CSV again.');
        canvasExportState = { classId, canvasCsv };
        renderCanvasMatches(document.getElementById('canvas-student-matches'), result.students, result.canvas_students,
            result.student_suggestions, item => `${item.name} (${item.email || 'no email'})`);
        renderCanvasMatches(document.getElementById('canvas-assignment-matches'), result.assessments, result.canvas_assignments,
            result.assignment_suggestions, item => item.title);
        const recoveryWarning = document.getElementById('canvas-recovery-warning');
        recoveryWarning.hidden = !result.assessments.some(item => item.counts_towards_average === false);
        document.getElementById('canvas-recovery-confirm').checked = false;
        document.getElementById('canvas-export-error').textContent = '';
        document.getElementById('canvas-export-dialog').showModal();
    } catch (error) {
        window.showToast?.(error.message || 'Could not read the Canvas CSV.', { type: 'error' });
    }
}

async function exportCanvasCSV() {
    const state = canvasExportState;
    const errorNode = document.getElementById('canvas-export-error');
    if (!state || document.getElementById('class-select').value !== state.classId) {
        errorNode.textContent = 'The selected class changed. Close this dialog and choose the Canvas CSV again.';
        return;
    }
    if (!document.getElementById('canvas-recovery-warning').hidden && !document.getElementById('canvas-recovery-confirm').checked) {
        errorNode.textContent = 'Confirm that recovery-only assignments are excluded from the Canvas final grade.';
        return;
    }
    const collect = id => Object.fromEntries([...document.querySelectorAll(`#${id} select`)]
        .filter(select => select.value !== '')
        .map(select => [select.dataset.itemId, Number(select.value)]));
    const button = document.getElementById('canvas-export-submit');
    button.disabled = true;
    errorNode.textContent = '';
    try {
        const response = await fetch(`/api/teacher/gradebook/${encodeURIComponent(state.classId)}/export-canvas`, {
            method: 'POST',
            headers: getAuthHeaders(),
            body: JSON.stringify({
                canvas_csv: state.canvasCsv,
                student_matches: collect('canvas-student-matches'),
                assignment_matches: collect('canvas-assignment-matches')
            })
        });
        if (!response.ok) {
            const result = await response.json();
            throw new Error(result.detail || 'Could not export the Canvas gradebook.');
        }
        const url = URL.createObjectURL(await response.blob());
        const link = document.createElement('a');
        link.href = url;
        link.download = `canvas_gradebook_${state.classId}.csv`;
        document.body.appendChild(link);
        link.click();
        link.remove();
        URL.revokeObjectURL(url);
        document.getElementById('canvas-export-dialog').close();
    } catch (error) {
        errorNode.textContent = error.message || 'Could not export the Canvas gradebook.';
    } finally {
        button.disabled = false;
    }
}

function closeCanvasExport() {
    canvasExportState = null;
    document.getElementById('canvas-export-dialog').close();
}

async function loadGradebook(force = true) {
    const classId = document.getElementById('class-select').value;
    const thead = document.getElementById('gradebook-thead');
    const tbody = document.getElementById('gradebook-tbody');
    const tfoot = document.getElementById('gradebook-tfoot');
    if (!classId) {
        thead.innerHTML = '<tr><th>Student Name</th></tr>';
        tbody.innerHTML = '<tr><td style="color: #94a3b8; padding: 24px;">Select a class to view the gradebook.</td></tr>';
        if (tfoot) tfoot.innerHTML = '';
        return;
    }
    if (!force && teacherCache.gradebook !== null) {
        renderGradebook(teacherCache.gradebook);
        return;
    }

    try {
        if (force || teacherCache.gradebook === null) {
            thead.innerHTML = '';
            tbody.innerHTML = '<tr><td style="color: #94a3b8; padding: 24px;">Loading gradebook...</td></tr>';
            if (tfoot) tfoot.innerHTML = '';
        }
        const gradebook = await fetchTeacherData(
            'gradebook', classId, `/api/teacher/gradebook/${encodeURIComponent(classId)}`, force
        );
        if (gradebook === null || teacherCache.classId !== classId || teacherCache.gradebook !== gradebook) return;
        renderGradebook(gradebook);
    } catch (error) {
        if (teacherCache.classId !== classId) return;
        console.error('Failed to load gradebook:', error);
        thead.innerHTML = '<tr><th class="col-left">Student Name</th></tr>';
        tbody.innerHTML = '';
        const row = document.createElement('tr');
        const cell = document.createElement('td');
        cell.colSpan = 1;
        cell.style.cssText = 'color: #ef4444; padding: 24px;';
        cell.textContent = error.message || 'Failed to load gradebook.';
        row.appendChild(cell);
        tbody.appendChild(row);
    }
}

function renderGradebook(gradebook) {
        const thead = document.getElementById('gradebook-thead');
        const tbody = document.getElementById('gradebook-tbody');
        const tfoot = document.getElementById('gradebook-tfoot');
        thead.replaceChildren();
        tbody.replaceChildren();
        if (tfoot) tfoot.replaceChildren();
        const students = gradebook.students || [];
        const assessments = gradebook.assessments || [];
        const grades = gradebook.grades || {};

        if (assessments.length === 0) {
            thead.innerHTML = '<tr><th class="col-left">Student Name</th></tr>';
            if (students.length === 0) {
                tbody.innerHTML = '<tr><td style="color: #94a3b8; padding: 24px;">No students are enrolled in this class yet.</td></tr>';
            } else {
                tbody.innerHTML = `<tr><td style="color: #94a3b8; padding: 24px;">${students.length} student${students.length === 1 ? '' : 's'} enrolled, but no assignments or tests have been created.</td></tr>`;
            }
            return;
        }

        thead.replaceChildren();
        const headerRow = document.createElement('tr');
        const studentHeader = document.createElement('th');
        studentHeader.className = 'col-left';
        studentHeader.textContent = 'Student Name';
        headerRow.appendChild(studentHeader);
        assessments.forEach(assessment => {
            const header = document.createElement('th');
            const title = document.createElement('div');
            title.textContent = assessment.title || 'Untitled Assessment';
            header.append(title);
            if (assessment.counts_towards_average === false) {
                const note = document.createElement('span');
                note.className = 'gradebook-header-sub';
                note.textContent = 'Excluded from avg';
                note.title = 'Recovery only · excluded from overall average';
                header.appendChild(note);
            }
            headerRow.appendChild(header);
        });
        const averageHeader = document.createElement('th');
        averageHeader.textContent = 'Overall Student Average';
        headerRow.appendChild(averageHeader);
        thead.appendChild(headerRow);

        tbody.replaceChildren();
        if (students.length === 0) {
            const emptyRow = document.createElement('tr');
            const emptyCell = document.createElement('td');
            emptyCell.colSpan = assessments.length + 2;
            emptyCell.style.cssText = 'color: #94a3b8; padding: 24px;';
            emptyCell.textContent = 'No students are enrolled in this class yet.';
            emptyRow.appendChild(emptyCell);
            tbody.appendChild(emptyRow);
            return;
        }

        const nameCounts = new Map();
        students.forEach(student => {
            const key = String(student.name || 'Student').trim().toLowerCase();
            nameCounts.set(key, (nameCounts.get(key) || 0) + 1);
        });

        const classTotals = assessments.map(() => ({ sum: 0, count: 0 }));
        students.forEach(student => {
            const row = document.createElement('tr');
            const nameCell = document.createElement('td');
            nameCell.className = 'col-left';
            const displayName = student.name || 'Student';
            nameCell.textContent = displayName;
            if (student.email) nameCell.title = student.email;
            const nameKey = String(displayName).trim().toLowerCase();
            if ((nameCounts.get(nameKey) || 0) > 1 && student.email) {
                const emailNote = document.createElement('span');
                emailNote.className = 'gradebook-student-email';
                emailNote.textContent = student.email;
                nameCell.appendChild(emailNote);
            }
            row.appendChild(nameCell);

            const studentScores = [];
            assessments.forEach((assessment, index) => {
                const cell = document.createElement('td');
                const grade = grades[student.id]?.[assessment.id];
                const score = grade?.score;
                const isInProgress = Boolean(grade?.in_progress || grade?.status === 'in_progress');
                const liveUrl = `/teacher/assessments/${encodeURIComponent(assessment.id)}/live?student_id=${encodeURIComponent(student.id)}`;

                if (score !== null && score !== undefined && Number.isFinite(Number(score))) {
                    const numericScore = Number(score);
                    const formattedScore = Number.isInteger(numericScore)
                        ? String(numericScore)
                        : String(Number(numericScore.toFixed(1)));
                    if (assessment.counts_towards_average !== false) studentScores.push(numericScore);
                    classTotals[index].sum += numericScore;
                    classTotals[index].count += 1;

                    const btn = document.createElement('button');
                    btn.type = 'button';
                    btn.className = `gradebook-score-btn ${isInProgress ? 'is-inprogress' : 'is-completed'}`;
                    btn.textContent = isInProgress
                        ? `${formattedScore}%`
                        : `${formattedScore}%${grade?.auto_exempt ? ' (Exempt)' : ''}`;
                    const details = [];
                    if (isInProgress) {
                        details.push('In progress');
                        if (Number.isFinite(Number(grade?.total_blocks)) && Number(grade.total_blocks) > 0) {
                            details.push(`${grade.completed_blocks || 0}/${grade.total_blocks} blocks complete`);
                        }
                        details.push('Click to view live progress & help remotely');
                    } else {
                        details.push('Completed');
                        if (grade?.original_score !== undefined) {
                            details.push(`Original score: ${grade.original_score}%; adjusted by corrections`);
                        }
                        details.push('Click to inspect submission & live view');
                    }
                    btn.title = details.join(' · ');
                    btn.setAttribute('aria-label', `${formattedScore}% (${isInProgress ? 'In progress' : 'Completed'})`);
                    btn.addEventListener('click', () => window.open(liveUrl, '_blank', 'noopener'));
                    cell.appendChild(btn);
                } else if (isInProgress) {
                    const btn = document.createElement('button');
                    btn.type = 'button';
                    btn.className = 'gradebook-score-btn is-inprogress';
                    btn.textContent = '…';
                    btn.setAttribute('aria-label', 'In progress — view live progress');
                    btn.title = 'Student is currently working — click to view live progress';
                    btn.addEventListener('click', () => window.open(liveUrl, '_blank', 'noopener'));
                    cell.appendChild(btn);
                } else {
                    const missing = document.createElement('span');
                    missing.style.color = '#cbd5e1';
                    missing.textContent = '—';
                    cell.appendChild(missing);
                }
                row.appendChild(cell);
            });

            const averageCell = document.createElement('td');
            if (studentScores.length) {
                const average = Math.round(studentScores.reduce((total, score) => total + score, 0) / studentScores.length);
                const averageBadge = document.createElement('span');
                averageBadge.className = 'badge-streak';
                averageBadge.textContent = `${average}%`;
                averageCell.appendChild(averageBadge);
            } else {
                averageCell.textContent = '—';
                averageCell.style.color = '#cbd5e1';
            }
            row.appendChild(averageCell);
            tbody.appendChild(row);
        });

        const footerRow = document.createElement('tr');
        footerRow.style.cssText = 'font-weight: 700; background-color: #f1f5f9; border-top: 2px solid #cbd5e1;';
        const footerLabel = document.createElement('th');
        footerLabel.className = 'col-left';
        footerLabel.textContent = 'Class Average';
        footerRow.appendChild(footerLabel);
        classTotals.forEach(total => {
            const cell = document.createElement('td');
            if (total.count) {
                const averageBadge = document.createElement('span');
                averageBadge.className = 'badge-streak';
                averageBadge.textContent = `${Math.round(total.sum / total.count)}%`;
                cell.appendChild(averageBadge);
            } else {
                cell.textContent = '—';
                cell.style.color = '#cbd5e1';
            }
            footerRow.appendChild(cell);
        });
        footerRow.appendChild(document.createElement('td'));
        if (tfoot) tfoot.appendChild(footerRow);
}

let activeResultsModalContext = null;
let activeExpandedLiveStudentId = null;
let activeOpenLivePreviewKeys = new Set();
let activeExpandedSubmittedStudentIds = new Set();
let activeOpenSubmittedPreviewKeys = new Set();

function formatLiveQuestionStatus(status) {
    const map = {
        completed_correct: { label: 'Completed ✔', bg: '#dcfce7', fg: '#166534' },
        completed_partial: { label: 'Partial ◐', bg: '#fef3c7', fg: '#92400e' },
        completed_incorrect: { label: 'Incorrect ✘', bg: '#fee2e2', fg: '#991b1b' },
        in_progress: { label: 'In Progress …', bg: '#dbeafe', fg: '#1e40af' },
        locked_unattempted: { label: 'Locked (Not Started)', bg: '#f1f5f9', fg: '#475569' },
        not_opened: { label: 'Not Opened', bg: '#f8fafc', fg: '#64748b' },
    };
    return map[status] || map.not_opened;
}

function setLiveManageStatus(message, isError = false) {
    const banner = document.getElementById('live-manage-status');
    if (!banner) return;
    if (!message) {
        banner.style.display = 'none';
        banner.textContent = '';
        return;
    }
    banner.style.display = 'block';
    banner.style.background = isError ? '#fef2f2' : '#f0fdf4';
    banner.style.borderColor = isError ? '#fecaca' : '#bbf7d0';
    banner.style.color = isError ? '#991b1b' : '#166534';
    banner.textContent = message;
}

function createGradeConfirmPill({ text, title, variant = 'pending', disabled = false, onClick }) {
    const palette = {
        correct: { bg: '#dcfce7', fg: '#166534', border: '#86efac' },
        incorrect: { bg: '#fee2e2', fg: '#991b1b', border: '#fca5a5' },
        pending: { bg: '#f1f5f9', fg: '#334155', border: '#cbd5e1' },
    }[variant] || { bg: '#f1f5f9', fg: '#334155', border: '#cbd5e1' };
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.textContent = text;
    if (title) btn.title = title;
    btn.disabled = disabled;
    btn.style.cssText = `display:inline-flex;align-items:center;gap:4px;padding:3px 9px;border-radius:999px;font-size:0.75rem;font-weight:700;border:1px solid ${palette.border};background:${palette.bg};color:${palette.fg};cursor:pointer;`;
    if (onClick) btn.addEventListener('click', onClick);
    return btn;
}

async function confirmAndOverrideGrade({
    assessmentId,
    studentId,
    studentName,
    qNum,
    stepIndex = null,
    earnedCredit,
    questionScore = null,
    isSubmission = false,
    buttonEl = null,
    onSuccess = null
}) {
    const isFrqScore = questionScore !== null && stepIndex === null;
    const targetLabel = stepIndex !== null ? `Step ${stepIndex} of Q${qNum}` : `Q${qNum}`;
    const outcomeLabel = isFrqScore
        ? `${Math.round(Number(questionScore) * 4)}/4 (${Math.round(Number(questionScore) * 100)}%)`
        : (earnedCredit ? 'Correct (Full Credit)' : 'Incorrect (No Credit)');
    const confirmed = await window.showConfirm(
        `Change ${targetLabel} for ${studentName || 'this student'} to ${outcomeLabel}?\n\n` +
        `Are you sure you want to save this grade change?`,
        {
            title: 'Save Grade Change?',
            confirmText: 'Save Change',
            danger: !isFrqScore && !earnedCredit
        }
    );
    if (!confirmed) return false;

    const origText = buttonEl ? buttonEl.textContent : '';
    if (buttonEl) {
        buttonEl.disabled = true;
        buttonEl.textContent = 'Saving…';
    }
    setLiveManageStatus('');
    const endpoint = isSubmission
        ? `/api/teacher/assessments/${encodeURIComponent(assessmentId)}/students/${encodeURIComponent(studentId)}/submission-override`
        : `/api/teacher/assessments/${encodeURIComponent(assessmentId)}/students/${encodeURIComponent(studentId)}/override-step`;
    try {
        const payload = {
            question_index: qNum,
            earned_credit: Boolean(earnedCredit),
            ...(stepIndex !== null ? { step_index: stepIndex } : {}),
            ...(questionScore !== null ? { question_score: Number(questionScore) } : {})
        };
        const res = await fetch(endpoint, {
            method: 'POST',
            headers: getAuthHeaders(),
            body: JSON.stringify(payload)
        });
        const result = await res.json().catch(() => ({}));
        if (!res.ok) throw new Error(result.detail || `Could not save grade override (${res.status}).`);
        if (isSubmission) {
            activeExpandedSubmittedStudentIds.add(String(studentId));
            invalidateTeacherCache('gradebook', 'assessments');
            if (activeView === 'gradebook') loadGradebook(false);
            await viewAssessmentResults(
                assessmentId,
                activeResultsModalContext?.title || '',
                activeResultsModalContext?.itemType || 'assignment',
                activeExpandedLiveStudentId
            );
            setLiveManageStatus(`Saved post-submission grade change on ${targetLabel} for ${studentName}. New score: ${result.score ?? '—'}%.`);
        } else {
            activeExpandedLiveStudentId = studentId;
            await loadInProgressAssessmentDrafts(assessmentId, studentId, activeResultsModalContext?.itemType);
            setLiveManageStatus(`Saved grade change on ${targetLabel} for ${studentName}.`);
        }
        if (typeof onSuccess === 'function') await onSuccess(result);
        return true;
    } catch (error) {
        setLiveManageStatus(error.message || 'Could not save grade change.', true);
        if (buttonEl) {
            buttonEl.disabled = false;
            buttonEl.textContent = origText;
        }
        return false;
    }
}

function appendQuestionOverrideControls(container, q, assessmentId, studentId, studentName, isSubmission, onSuccess = null) {
    if (Array.isArray(q.steps) && q.steps.length > 0) {
        q.steps.forEach(s => {
            const variant = s.earned_credit ? 'correct' : s.resolved ? 'incorrect' : 'pending';
            const symbol = s.earned_credit ? '✔' : s.resolved ? '✘' : '·';
            const overrideMark = s.teacher_override ? ' ✎' : '';
            const attText = s.max_attempts ? ` ${s.attempts_used}/${s.max_attempts}` : '';
            const pill = createGradeConfirmPill({
                text: `S${s.step_num}:${attText} ${symbol}${overrideMark}`.replace(/\s+/g, ' '),
                title: `Click to change Step ${s.step_num} to ${s.earned_credit ? 'Incorrect (✘)' : 'Correct (✔)'}`,
                variant,
                onClick: () => confirmAndOverrideGrade({
                    assessmentId,
                    studentId,
                    studentName,
                    qNum: q.q_num,
                    stepIndex: s.step_num,
                    earnedCredit: !s.earned_credit,
                    isSubmission,
                    buttonEl: pill,
                    onSuccess
                })
            });
            container.appendChild(pill);
        });
        return;
    }
    const isCorrect = q.status === 'completed_correct' || q.correct === true || (Number(q.score) >= 1 - 1e-6 && q.completed !== false);
    const variant = isCorrect ? 'correct' : (q.attempted || isSubmission || q.completed) ? 'incorrect' : 'pending';
    const overrideMark = q.teacher_override ? ' ✎' : '';
    const togglePill = createGradeConfirmPill({
        text: isCorrect ? `✔ Correct${overrideMark}` : `✘ Mark ✔${overrideMark}`,
        title: isCorrect ? `Click to mark Q${q.q_num} Incorrect` : `Click to mark Q${q.q_num} Correct`,
        variant,
        onClick: () => confirmAndOverrideGrade({
            assessmentId,
            studentId,
            studentName,
            qNum: q.q_num,
            earnedCredit: !isCorrect,
            isSubmission,
            buttonEl: togglePill,
            onSuccess
        })
    });
    container.appendChild(togglePill);
}

async function loadInProgressAssessmentDrafts(assessmentId, expandedStudentId = null, itemType = null) {
    const section = document.getElementById('results-live-section');
    const tbody = document.getElementById('results-live-tbody');
    const countEl = document.getElementById('results-in-progress-count');
    if (!section || !tbody) return;
    tbody.innerHTML = '<tr><td colspan="4" style="color: #94a3b8; padding: 16px;">Loading live sessions...</td></tr>';

    try {
        const res = await fetch(
            `/api/teacher/assessments/${encodeURIComponent(assessmentId)}/in-progress`,
            { headers: getAuthHeaders() }
        );
        if (!res.ok) {
            let detail = `Could not load in-progress students (${res.status}).`;
            try {
                const errBody = await res.json();
                if (errBody?.detail) detail = errBody.detail;
            } catch (_ignore) {}
            throw new Error(detail);
        }
        const data = await res.json();
        const drafts = Array.isArray(data.drafts) ? data.drafts : [];
        const effectiveType = itemType || data.task_type || activeResultsModalContext?.itemType || 'assignment';
        if (countEl) countEl.textContent = String(drafts.length);
        const prevOpenLiveKeys = new Set(activeOpenLivePreviewKeys);
        activeOpenLivePreviewKeys.clear();
        tbody.replaceChildren();

        if (data.server_drafts_available === false) {
            tbody.innerHTML = '<tr><td colspan="4" style="color: #92400e; background: #fffbeb; padding: 14px; text-align: left;">Server live drafts are not enabled in this database yet. Apply the <code>assessment_drafts</code> Supabase migrations to enable live student progress, question previews, and overrides.</td></tr>';
            return;
        }
        if (drafts.length === 0) {
            tbody.innerHTML = '<tr><td colspan="4" style="color: #94a3b8; padding: 16px;">No students currently in progress.</td></tr>';
            return;
        }

        drafts.forEach(draft => {
            const row = document.createElement('tr');
            const updatedDate = draft.updated_at ? new Date(draft.updated_at) : null;
            const updatedText = updatedDate && !Number.isNaN(updatedDate.getTime())
                ? updatedDate.toLocaleString()
                : '—';
            const currentQNum = Number.isInteger(draft.current_index) && draft.current_index >= 1
                ? draft.current_index
                : 1;
            const currentPill = draft.total_questions > 0
                ? ` <span style="background:#e0f2fe;color:#0369a1;padding:2px 7px;border-radius:999px;font-size:0.75rem;font-weight:700;margin-left:6px;white-space:nowrap;">On Q${currentQNum}</span>`
                : '';
            const tabCount = Number(draft.tab_switches || 0);
            const tabTitle = formatTabSwitchLog(draft.tab_switch_log);
            const tabSwitchPill = effectiveType === 'test' && tabCount > 0
                ? ` <span title="${escapeHtml(tabTitle ? `Tab switches at: ${tabTitle}` : `${tabCount} tab switch(es)`)}" style="background:#fef3c7;color:#92400e;padding:2px 7px;border-radius:999px;font-size:0.75rem;font-weight:700;margin-left:6px;white-space:nowrap;">⚠️ ${tabCount} tab switch${tabCount === 1 ? '' : 'es'}</span>`
                : '';
            row.innerHTML = `
                <td class="col-left"><strong>${escapeHtml(draft.student_name || 'Unknown Student')}</strong></td>
                <td>${draft.completed_count} / ${draft.total_questions} completed${currentPill}${tabSwitchPill}</td>
                <td>${escapeHtml(updatedText)}</td>
                <td class="live-actions-cell" style="white-space: nowrap;"></td>
            `;

            const drawer = document.createElement('tr');
            const initiallyOpen = expandedStudentId && String(expandedStudentId) === String(draft.student_id);
            drawer.hidden = !initiallyOpen;
            const cell = document.createElement('td');
            cell.colSpan = 4;
            cell.className = 'col-left';
            cell.style.background = '#f8fafc';
            cell.style.padding = '12px 14px';

            const qTable = document.createElement('table');
            qTable.style.width = '100%';
            qTable.style.borderCollapse = 'collapse';
            qTable.style.fontSize = '0.85rem';
            qTable.innerHTML = `
                <thead>
                    <tr style="border-bottom: 1px solid #cbd5e1; color: #475569;">
                        <th style="text-align: left; padding: 6px 8px;">Question</th>
                        <th style="text-align: left; padding: 6px 8px;">Status</th>
                        <th style="text-align: left; padding: 6px 8px;">Steps (click ✔/✘ to grade)</th>
                        <th style="text-align: right; padding: 6px 8px;">Teacher Actions</th>
                    </tr>
                </thead>
                <tbody></tbody>
            `;
            const qBody = qTable.querySelector('tbody');
            const previewTriggers = new Map();
            (draft.questions || []).forEach(q => {
                const qRow = document.createElement('tr');
                qRow.style.borderBottom = '1px solid #e2e8f0';
                if (q.is_current) {
                    qRow.style.background = '#eff6ff';
                }
                const stInfo = formatLiveQuestionStatus(q.status);
                const extraTags = [];
                if (q.is_current) extraTags.push('<span style="background:#dbeafe;color:#1d4ed8;padding:1px 6px;border-radius:999px;font-size:0.74rem;font-weight:700;margin-left:5px;">Current</span>');
                if (q.extra_attempts > 0) extraTags.push(`<span style="background:#e0f2fe;color:#0369a1;padding:1px 6px;border-radius:999px;font-size:0.75rem;margin-left:4px;">+${q.extra_attempts} extra</span>`);
                if (q.reset_count > 0) extraTags.push(`<span style="background:#fef3c7;color:#92400e;padding:1px 6px;border-radius:999px;font-size:0.75rem;margin-left:4px;">Reset ×${q.reset_count}</span>`);
                if (q.teacher_override) extraTags.push('<span style="background:#ede9fe;color:#5b21b6;padding:1px 6px;border-radius:999px;font-size:0.74rem;margin-left:4px;">✎ Graded</span>');

                qRow.innerHTML = `
                    <td style="padding: 7px 8px;"><strong>Q${q.q_num}</strong>: ${escapeHtml(q.title || q.topic || 'Question')}${extraTags.join('')}</td>
                    <td style="padding: 7px 8px;"><span style="background:${stInfo.bg};color:${stInfo.fg};padding:2px 8px;border-radius:999px;font-weight:600;font-size:0.76rem;white-space:nowrap;">${escapeHtml(stInfo.label)}</span></td>
                    <td class="q-steps-cell" style="padding: 7px 8px;"></td>
                    <td class="q-action-cell" style="padding: 7px 8px; text-align: right; white-space: nowrap;"></td>
                `;

                const stepsWrap = document.createElement('div');
                stepsWrap.style.cssText = 'display: flex; flex-wrap: wrap; align-items: center; gap: 5px;';
                appendQuestionOverrideControls(
                    stepsWrap,
                    q,
                    assessmentId,
                    draft.student_id,
                    draft.student_name || 'Student',
                    false
                );
                qRow.querySelector('.q-steps-cell').appendChild(stepsWrap);

                const previewRow = document.createElement('tr');
                previewRow.hidden = true;
                const previewCell = document.createElement('td');
                previewCell.colSpan = 4;
                previewCell.style.padding = '10px 12px';
                previewCell.style.background = '#ffffff';
                previewCell.style.borderBottom = '1px solid #cbd5e1';
                previewRow.appendChild(previewCell);

                const actionCell = qRow.querySelector('.q-action-cell');
                const viewBtn = document.createElement('button');
                viewBtn.type = 'button';
                viewBtn.className = 'btn-secondary btn-sm';
                viewBtn.textContent = '👁 View & Key';
                viewBtn.title = `Preview Q${q.q_num} prompt, student work, and teacher answer key side-by-side`;
                viewBtn.setAttribute('aria-expanded', 'false');
                const openPreview = (forceOpen = false) => toggleStudentQuestionPreview(
                    assessmentId,
                    draft.student_id,
                    q.q_num,
                    previewRow,
                    previewCell,
                    viewBtn,
                    {
                        source: 'draft',
                        studentName: draft.student_name || 'Student',
                        forceOpen
                    }
                );
                viewBtn.addEventListener('click', () => openPreview(false));
                previewTriggers.set(q.q_num, { openPreview, previewRow });

                const extraBtn = document.createElement('button');
                extraBtn.type = 'button';
                extraBtn.className = 'btn-secondary btn-sm';
                extraBtn.style.marginLeft = '6px';
                extraBtn.textContent = '+1 Attempt';
                extraBtn.title = `Grant +1 extra attempt on Q${q.q_num} without changing the question or losing earned step credit`;
                extraBtn.addEventListener('click', () => grantStudentExtraAttempt(assessmentId, draft.student_id, draft.student_name, q.q_num, extraBtn));

                const resetBtn = document.createElement('button');
                resetBtn.type = 'button';
                resetBtn.className = 'btn-danger-subtle btn-sm';
                resetBtn.style.marginLeft = '6px';
                resetBtn.textContent = '↺ Reset Question';
                resetBtn.title = effectiveType === 'test'
                    ? `Clear Q${q.q_num} and assign a fresh locked replacement problem`
                    : `Clear Q${q.q_num} and assign a fresh replacement problem`;
                resetBtn.addEventListener('click', () => resetStudentAssessmentQuestion(assessmentId, draft.student_id, draft.student_name, q.q_num, resetBtn));

                actionCell.append(viewBtn, extraBtn, resetBtn);
                qBody.appendChild(qRow);
                qBody.appendChild(previewRow);

                if (initiallyOpen && prevOpenLiveKeys.has(`${draft.student_id}:${q.q_num}`)) {
                    openPreview(true);
                }
            });
            cell.appendChild(qTable);
            drawer.appendChild(cell);

            const actionsCell = row.querySelector('.live-actions-cell');
            const toggle = document.createElement('button');
            toggle.type = 'button';
            toggle.className = 'btn-secondary btn-sm';
            toggle.textContent = initiallyOpen ? 'Hide Questions ▴' : 'Manage Questions ▾';
            toggle.setAttribute('aria-expanded', String(Boolean(initiallyOpen)));
            toggle.addEventListener('click', () => {
                drawer.hidden = !drawer.hidden;
                activeExpandedLiveStudentId = drawer.hidden ? null : draft.student_id;
                toggle.setAttribute('aria-expanded', String(!drawer.hidden));
                toggle.textContent = drawer.hidden ? 'Manage Questions ▾' : 'Hide Questions ▴';
            });

            if (previewTriggers.has(currentQNum)) {
                const quickViewBtn = document.createElement('button');
                quickViewBtn.type = 'button';
                quickViewBtn.className = 'btn-primary btn-sm';
                quickViewBtn.style.marginRight = '6px';
                quickViewBtn.textContent = `👁 View Q${currentQNum}`;
                quickViewBtn.title = `Jump straight to ${draft.student_name}'s active Q${currentQNum} to help remotely`;
                quickViewBtn.addEventListener('click', () => {
                    if (drawer.hidden) {
                        drawer.hidden = false;
                        activeExpandedLiveStudentId = draft.student_id;
                        toggle.setAttribute('aria-expanded', 'true');
                        toggle.textContent = 'Hide Questions ▴';
                    }
                    const target = previewTriggers.get(currentQNum);
                    if (target && target.previewRow.hidden) {
                        target.openPreview(true);
                    }
                });
                actionsCell.appendChild(quickViewBtn);
            }

            if (effectiveType === 'test') {
                const regenBtn = document.createElement('button');
                regenBtn.type = 'button';
                regenBtn.className = 'btn-secondary btn-sm';
                regenBtn.style.marginRight = '6px';
                regenBtn.textContent = '🎲 New Numbers';
                regenBtn.title = `Rotate fresh numbers for unanswered questions for ${draft.student_name}`;
                regenBtn.addEventListener('click', () => regenerateStudentUnanswered(
                    assessmentId, draft.student_id, draft.student_name, activeResultsModalContext?.title || '', regenBtn
                ));
                actionsCell.appendChild(regenBtn);

                const resetBtn = document.createElement('button');
                resetBtn.type = 'button';
                resetBtn.className = 'btn-danger-subtle btn-sm';
                resetBtn.style.marginRight = '6px';
                resetBtn.textContent = '🔄 Reset Attempt';
                resetBtn.title = `Reset ${draft.student_name}'s entire test attempt`;
                resetBtn.addEventListener('click', () => resetStudentTestAttempt(
                    assessmentId, draft.student_id, draft.student_name, activeResultsModalContext?.title || '', resetBtn
                ));
                actionsCell.appendChild(resetBtn);
            }

            actionsCell.appendChild(toggle);
            tbody.appendChild(row);
            tbody.appendChild(drawer);
        });
    } catch (error) {
        console.error('Failed to load in-progress drafts:', error);
        tbody.innerHTML = `<tr><td colspan="4" style="color: #ef4444; padding: 16px;">${escapeHtml(error.message || 'Failed to load live sessions.')}</td></tr>`;
    }
}

async function toggleStudentQuestionPreview(assessmentId, studentId, qNum, previewRow, previewCell, buttonEl, options = {}) {
    const source = options.source || 'draft';
    const isSubmission = source === 'submission';
    const studentName = options.studentName || 'Student';
    const keySet = isSubmission ? activeOpenSubmittedPreviewKeys : activeOpenLivePreviewKeys;
    const key = `${studentId}:${qNum}`;
    const defaultBtnLabel = isSubmission ? '👁 View & Grade' : '👁 View & Key';

    if (!previewRow.hidden && !options.forceOpen) {
        previewRow.hidden = true;
        keySet.delete(key);
        buttonEl.textContent = defaultBtnLabel;
        buttonEl.setAttribute('aria-expanded', 'false');
        return;
    }
    previewRow.hidden = false;
    keySet.add(key);
    buttonEl.textContent = 'Hide';
    buttonEl.setAttribute('aria-expanded', 'true');
    previewCell.innerHTML = '<span style="color: #64748b; font-size: 0.84rem;">Loading question preview…</span>';
    try {
        const res = await fetch(
            `/api/teacher/assessments/${encodeURIComponent(assessmentId)}/students/${encodeURIComponent(studentId)}/questions/${encodeURIComponent(qNum)}?source=${encodeURIComponent(source)}`,
            { headers: getAuthHeaders() }
        );
        const data = await res.json().catch(() => ({}));
        if (!res.ok) throw new Error(data.detail || `Could not load Q${qNum} preview (${res.status}).`);

        const container = document.createElement('div');
        container.style.cssText = 'border: 1px solid #e2e8f0; border-radius: 8px; padding: 12px 14px; background: #f8fafc; font-size: 0.86rem; color: #1e293b;';

        const heading = document.createElement('div');
        heading.style.cssText = 'font-weight: 700; margin-bottom: 8px; color: #0f172a; display: flex; align-items: center; justify-content: space-between; gap: 8px; flex-wrap: wrap;';
        const titleWrap = document.createElement('div');
        titleWrap.style.cssText = 'display: flex; align-items: center; gap: 8px; flex-wrap: wrap;';
        const prefix = isSubmission ? 'Submitted' : (data.task_type === 'test' ? 'Locked' : 'Live');
        const titleSpan = document.createElement('span');
        titleSpan.textContent = `${prefix} Q${data.q_num}: ${data.title || data.topic || 'Question'}`;
        titleWrap.appendChild(titleSpan);
        if (data.is_current && !isSubmission) {
            const curBadge = document.createElement('span');
            curBadge.style.cssText = 'background:#dbeafe;color:#1d4ed8;padding:2px 8px;border-radius:999px;font-size:0.74rem;font-weight:700;';
            curBadge.textContent = 'Student is viewing this now';
            titleWrap.appendChild(curBadge);
        }
        if (data.teacher_override) {
            const ovBadge = document.createElement('span');
            ovBadge.style.cssText = 'background:#ede9fe;color:#5b21b6;padding:2px 8px;border-radius:999px;font-size:0.74rem;font-weight:700;';
            ovBadge.textContent = '✎ Teacher Graded';
            titleWrap.appendChild(ovBadge);
        }
        heading.appendChild(titleWrap);

        const controlsWrap = document.createElement('div');
        controlsWrap.style.cssText = 'display: inline-flex; align-items: center; gap: 6px; flex-wrap: wrap;';

        const keyToggleBtn = document.createElement('button');
        keyToggleBtn.type = 'button';
        keyToggleBtn.className = 'btn-secondary btn-sm';
        keyToggleBtn.textContent = '🙈 Hide Answer Key';
        keyToggleBtn.setAttribute('aria-pressed', 'true');
        controlsWrap.appendChild(keyToggleBtn);

        const markCorrectBtn = createGradeConfirmPill({
            text: '✔ Mark Q Full Credit',
            title: `Mark all of Q${data.q_num} correct (100%)`,
            variant: 'correct',
            onClick: () => confirmAndOverrideGrade({
                assessmentId, studentId, studentName, qNum, earnedCredit: true, isSubmission, buttonEl: markCorrectBtn
            })
        });
        const markWrongBtn = createGradeConfirmPill({
            text: '✘ Mark Q Incorrect',
            title: `Mark Q${data.q_num} incorrect (0%)`,
            variant: 'incorrect',
            onClick: () => confirmAndOverrideGrade({
                assessmentId, studentId, studentName, qNum, earnedCredit: false, isSubmission, buttonEl: markWrongBtn
            })
        });
        controlsWrap.append(markCorrectBtn, markWrongBtn);

        if (data.problem_mode === 'full_frq') {
            const frqSel = document.createElement('select');
            frqSel.style.cssText = 'padding: 3px 6px; font-size: 0.78rem; border: 1px solid #cbd5e1; border-radius: 6px; background: #fff;';
            [4, 3, 2, 1, 0].forEach(pts => {
                const opt = document.createElement('option');
                opt.value = String(pts / 4);
                opt.textContent = `${pts}/4 (${Math.round((pts / 4) * 100)}%)`;
                if (Math.round(Number(data.score ?? 0) * 4) === pts) opt.selected = true;
                frqSel.appendChild(opt);
            });
            const saveFrqBtn = createGradeConfirmPill({
                text: 'Save FRQ Score',
                variant: 'pending',
                onClick: () => {
                    const frac = Number(frqSel.value);
                    return confirmAndOverrideGrade({
                        assessmentId,
                        studentId,
                        studentName,
                        qNum,
                        earnedCredit: frac >= 1 - 1e-6,
                        questionScore: frac,
                        isSubmission,
                        buttonEl: saveFrqBtn
                    });
                }
            });
            controlsWrap.append(frqSel, saveFrqBtn);
        }
        heading.appendChild(controlsWrap);
        container.appendChild(heading);

        if (isSubmission && data.has_snapshot === false) {
            const note = document.createElement('div');
            note.style.cssText = 'background:#fffbeb;border:1px solid #fde68a;color:#92400e;border-radius:6px;padding:7px 10px;margin-bottom:10px;font-size:0.81rem;';
            note.textContent = 'Submitted before full question snapshots were enabled — exact prompt text is unavailable, but you can still override question/step credit below.';
            container.appendChild(note);
        }

        if (data.prompt) {
            const promptBox = document.createElement('div');
            promptBox.className = 'problem-text';
            promptBox.style.cssText = 'background: #ffffff; border: 1px solid #e2e8f0; border-radius: 6px; padding: 10px 12px; margin-bottom: 10px; overflow-x: auto; line-height: 1.5;';
            promptBox.innerHTML = data.prompt;
            container.appendChild(promptBox);
        }

        if (data.table_data && Array.isArray(data.table_data.headers) && Array.isArray(data.table_data.rows)) {
            const tbl = document.createElement('table');
            tbl.style.cssText = 'border-collapse: collapse; margin: 0 0 10px; font-size: 0.82rem; background: #ffffff;';
            const thead = document.createElement('thead');
            const hRow = document.createElement('tr');
            data.table_data.headers.forEach(h => {
                const th = document.createElement('th');
                th.style.cssText = 'border: 1px solid #cbd5e1; padding: 4px 8px; background: #f1f5f9; text-align: left;';
                th.textContent = String(h);
                hRow.appendChild(th);
            });
            thead.appendChild(hRow);
            tbl.appendChild(thead);
            const tb = document.createElement('tbody');
            data.table_data.rows.forEach(r => {
                const tr = document.createElement('tr');
                (Array.isArray(r) ? r : [r]).forEach(cellVal => {
                    const td = document.createElement('td');
                    td.style.cssText = 'border: 1px solid #cbd5e1; padding: 4px 8px;';
                    td.textContent = String(cellVal);
                    tr.appendChild(td);
                });
                tb.appendChild(tr);
            });
            tbl.appendChild(tb);
            container.appendChild(tbl);
        }

        const keyCols = [];
        const gridCss = 'display: grid; grid-template-columns: repeat(auto-fit, minmax(230px, 1fr)); gap: 8px; margin-top: 4px;';
        const studentColCss = 'background: #f8fafc; border: 1px solid #cbd5e1; border-radius: 6px; padding: 7px 10px;';
        const keyColCss = 'background: #fffbeb; border: 1px solid #fde68a; border-radius: 6px; padding: 7px 10px;';

        if (Array.isArray(data.steps) && data.steps.length) {
            const stepList = document.createElement('div');
            stepList.style.cssText = 'display: flex; flex-direction: column; gap: 7px;';
            data.steps.forEach(s => {
                const card = document.createElement('div');
                card.style.cssText = 'background: #ffffff; border: 1px solid #e2e8f0; border-radius: 6px; padding: 8px 10px;';

                const cardHead = document.createElement('div');
                cardHead.style.cssText = 'display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 8px; margin-bottom: 5px;';
                const leftTitle = document.createElement('span');
                leftTitle.innerHTML = `<strong>Step ${s.step_num}:</strong> ${escapeHtml(s.label || '')}`;
                const rightControls = document.createElement('span');
                rightControls.style.cssText = 'display: inline-flex; align-items: center; gap: 6px;';
                const attTxt = document.createElement('span');
                attTxt.style.cssText = 'color: #64748b; font-size: 0.76rem;';
                attTxt.textContent = s.max_attempts ? `Attempts: ${s.attempts_used}/${s.max_attempts}` : '';
                const toggleBtn = createGradeConfirmPill({
                    text: s.earned_credit
                        ? `✔ Correct${s.teacher_override ? ' ✎' : ''} (Click to mark ✘)`
                        : s.resolved
                            ? `✘ Incorrect${s.teacher_override ? ' ✎' : ''} (Click to mark ✔)`
                            : '· Pending (Mark ✔)',
                    variant: s.earned_credit ? 'correct' : s.resolved ? 'incorrect' : 'pending',
                    onClick: () => confirmAndOverrideGrade({
                        assessmentId,
                        studentId,
                        studentName,
                        qNum,
                        stepIndex: s.step_num,
                        earnedCredit: !s.earned_credit,
                        isSubmission,
                        buttonEl: toggleBtn
                    })
                });
                rightControls.append(attTxt, toggleBtn);
                cardHead.append(leftTitle, rightControls);
                card.appendChild(cardHead);

                const grid = document.createElement('div');
                grid.style.cssText = gridCss;
                const studentCol = document.createElement('div');
                studentCol.style.cssText = studentColCss;
                const enteredList = Array.isArray(s.student_values)
                    ? s.student_values.filter(v => String(v ?? '') !== '')
                    : [];
                studentCol.innerHTML = `<div style="font-size:0.71rem;font-weight:700;text-transform:uppercase;color:#64748b;margin-bottom:3px;">Student Work</div><div style="font-size:0.83rem;word-break:break-word;">${
                    enteredList.length ? escapeHtml(enteredList.join(', ')) : '<em>No answer entered yet</em>'
                }</div>`;

                const keyCol = document.createElement('div');
                keyCol.style.cssText = keyColCss;
                const expectedList = Array.isArray(s.expected) ? s.expected.filter(Boolean) : [];
                keyCol.innerHTML = `<div style="font-size:0.71rem;font-weight:700;text-transform:uppercase;color:#92400e;margin-bottom:3px;">Teacher Answer Key</div><div style="font-size:0.83rem;word-break:break-word;">${
                    expectedList.length ? `<code>${escapeHtml(expectedList.join(' | '))}</code>` : '<em>See worked solution below</em>'
                }</div>`;
                keyCols.push(keyCol);
                grid.append(studentCol, keyCol);
                card.appendChild(grid);
                stepList.appendChild(card);
            });
            container.appendChild(stepList);
        } else {
            const grid = document.createElement('div');
            grid.style.cssText = gridCss;

            const studentCol = document.createElement('div');
            studentCol.style.cssText = studentColCss;
            const studentText = data.frq_response_text || data.answer || '';
            studentCol.innerHTML = `<div style="font-size:0.71rem;font-weight:700;text-transform:uppercase;color:#64748b;margin-bottom:3px;">Student Work</div><div style="font-size:0.83rem;white-space:pre-wrap;word-break:break-word;">${
                studentText ? escapeHtml(studentText) : '<em>No answer entered yet</em>'
            }</div>`;
            if (data.frq_evaluation?.sections) {
                const secWrap = document.createElement('div');
                secWrap.style.cssText = 'margin-top: 8px; display: flex; flex-direction: column; gap: 4px; font-size: 0.78rem;';
                Object.entries(data.frq_evaluation.sections).forEach(([secName, sec]) => {
                    const item = document.createElement('div');
                    item.innerHTML = `<strong>${escapeHtml(secName.toUpperCase())} (${escapeHtml(sec.score_code || '')}):</strong> ${escapeHtml(sec.feedback || '')}`;
                    secWrap.appendChild(item);
                });
                studentCol.appendChild(secWrap);
            }

            const keyCol = document.createElement('div');
            keyCol.style.cssText = keyColCss;
            keyCol.innerHTML = `<div style="font-size:0.71rem;font-weight:700;text-transform:uppercase;color:#92400e;margin-bottom:3px;">Teacher Answer Key</div><div style="font-size:0.83rem;white-space:pre-wrap;word-break:break-word;">${
                data.expected_answer ? escapeHtml(String(data.expected_answer)) : '<em>No separate answer key</em>'
            }</div>`;
            keyCols.push(keyCol);
            grid.append(studentCol, keyCol);
            container.appendChild(grid);
        }

        let keyVisible = true;
        keyToggleBtn.addEventListener('click', () => {
            keyVisible = !keyVisible;
            keyToggleBtn.setAttribute('aria-pressed', String(keyVisible));
            keyToggleBtn.textContent = keyVisible ? '🙈 Hide Answer Key' : '🔑 Show Answer Key';
            keyCols.forEach(col => { col.style.display = keyVisible ? 'block' : 'none'; });
        });

        if (data.solution) {
            const solDetails = document.createElement('details');
            solDetails.style.cssText = 'margin-top: 10px; background: #fffbeb; border: 1px solid #fde68a; border-radius: 6px; padding: 8px 10px;';
            const solSummary = document.createElement('summary');
            solSummary.style.cssText = 'cursor: pointer; font-weight: 700; color: #92400e; font-size: 0.83rem;';
            solSummary.textContent = '🔑 Teacher Answer Key & Worked Solution (click to expand)';
            const solBox = document.createElement('div');
            solBox.style.cssText = 'margin-top: 8px; font-size: 0.83rem; background: #ffffff; border: 1px solid #fde68a; border-radius: 5px; padding: 8px 10px; line-height: 1.5;';
            solBox.innerHTML = data.solution;
            solDetails.append(solSummary, solBox);
            container.appendChild(solDetails);
        }

        previewCell.replaceChildren(container);
        if (window.renderMathInElement) {
            renderMathInElement(container, {
                delimiters: [
                    { left: '$$', right: '$$', display: true },
                    { left: '\\[', right: '\\]', display: true },
                    { left: '\\(', right: '\\)', display: false },
                    { left: '$', right: '$', display: false }
                ],
                throwOnError: false
            });
        }
    } catch (error) {
        previewCell.innerHTML = `<span style="color: #dc2626; font-size: 0.84rem;">${escapeHtml(error.message || 'Could not load question preview.')}</span>`;
    }
}

function formatTabSwitchLog(log) {
    if (!Array.isArray(log) || !log.length) return '';
    return log.map(ts => {
        const d = new Date(ts);
        return Number.isNaN(d.getTime())
            ? String(ts)
            : d.toLocaleTimeString([], { hour: 'numeric', minute: '2-digit', second: '2-digit' });
    }).join(', ');
}

async function resetStudentTestAttempt(assessmentId, studentId, studentName, title, buttonEl) {
    const confirmed = await window.showConfirm(
        `Reset the submitted test attempt for ${studentName}?`,
        { title: 'Reset Student Attempt?', confirmText: 'Reset Attempt', danger: true }
    );
    if (!confirmed) return;
    buttonEl.disabled = true;
    try {
        const res = await fetch(
            `/api/teacher/assessments/${encodeURIComponent(assessmentId)}/students/${encodeURIComponent(studentId)}/reset`,
            { method: 'POST', headers: getAuthHeaders() }
        );
        const result = await res.json().catch(() => ({}));
        if (!res.ok) throw new Error(result.detail || `Could not reset attempt (${res.status}).`);
        setLiveManageStatus(`${studentName}'s test attempt was reset.`);
        if (activeResultsModalContext?.assessmentId === assessmentId) {
            viewAssessmentResults(assessmentId, title, 'test');
        }
    } catch (error) {
        setLiveManageStatus(error.message || 'Could not reset student attempt.', true);
    } finally {
        buttonEl.disabled = false;
    }
}

async function regenerateStudentUnanswered(assessmentId, studentId, studentName, title, buttonEl) {
    const confirmed = await window.showConfirm(
        `Rotate fresh numbers for unanswered questions for ${studentName}? Already-answered items will be preserved.`,
        { title: 'Regenerate Unanswered Questions?', confirmText: 'New Numbers' }
    );
    if (!confirmed) return;
    buttonEl.disabled = true;
    try {
        const res = await fetch(
            `/api/teacher/assessments/${encodeURIComponent(assessmentId)}/students/${encodeURIComponent(studentId)}/regenerate-unanswered`,
            { method: 'POST', headers: getAuthHeaders() }
        );
        const result = await res.json().catch(() => ({}));
        if (!res.ok) throw new Error(result.detail || `Could not regenerate questions (${res.status}).`);
        const count = Number(result.regenerated_count || 0);
        setLiveManageStatus(
            count > 0
                ? `Rotated fresh numbers for ${count} unanswered question${count === 1 ? '' : 's'} for ${studentName}.`
                : `${studentName}'s unanswered questions will use fresh numbers.`
        );
        if (activeResultsModalContext?.assessmentId === assessmentId) {
            viewAssessmentResults(assessmentId, title, 'test');
        }
    } catch (error) {
        setLiveManageStatus(error.message || 'Could not regenerate unanswered questions.', true);
    } finally {
        buttonEl.disabled = false;
    }
}

async function reopenStudentSubmission(assessmentId, studentId, studentName, title, buttonEl) {
    const confirmed = await window.showConfirm(
        `Reopen "${title || 'this assessment'}" for ${studentName}?\n\n` +
        `This removes ${studentName}'s current submission and score so they can retake it. No other students are affected.`,
        { title: 'Reopen Student Attempt?', confirmText: 'Reopen Attempt', danger: true }
    );
    if (!confirmed) return;
    const origText = buttonEl.textContent;
    buttonEl.disabled = true;
    buttonEl.textContent = 'Reopening…';
    setLiveManageStatus('');
    try {
        const res = await fetch(
            `/api/teacher/assessments/${encodeURIComponent(assessmentId)}/students/${encodeURIComponent(studentId)}/reopen`,
            { method: 'POST', headers: getAuthHeaders() }
        );
        const result = await res.json().catch(() => ({}));
        if (!res.ok) throw new Error(result.detail || `Could not reopen submission (${res.status}).`);
        invalidateTeacherCache('assessments', 'gradebook');
        await viewAssessmentResults(
            assessmentId,
            activeResultsModalContext?.title || title,
            activeResultsModalContext?.itemType || 'test'
        );
        setLiveManageStatus(`Reopened "${title || 'task'}" for ${studentName}. They can now start it again from Assigned Tasks.`);
    } catch (error) {
        setLiveManageStatus(error.message || 'Could not reopen submission.', true);
        buttonEl.disabled = false;
        buttonEl.textContent = origText;
    }
}

async function resetStudentAssessmentQuestion(assessmentId, studentId, studentName, qNum, buttonEl) {
    const isTest = activeResultsModalContext?.itemType === 'test';
    const confirmed = await window.showConfirm(
        `Reset Q${qNum} for ${studentName}?\n\n` +
        `This clears their answers on Q${qNum} and assigns a brand-new${isTest ? ' locked' : ''} replacement question. All other questions stay intact.`,
        { title: `Reset Q${qNum}?`, confirmText: 'Reset Question', danger: true }
    );
    if (!confirmed) return;
    const origText = buttonEl.textContent;
    buttonEl.disabled = true;
    buttonEl.textContent = 'Resetting…';
    setLiveManageStatus('');
    try {
        const res = await fetch(
            `/api/teacher/assessments/${encodeURIComponent(assessmentId)}/students/${encodeURIComponent(studentId)}/reset-question`,
            {
                method: 'POST',
                headers: getAuthHeaders(),
                body: JSON.stringify({ question_index: qNum })
            }
        );
        const result = await res.json().catch(() => ({}));
        if (!res.ok) throw new Error(result.detail || `Could not reset Q${qNum} (${res.status}).`);
        setLiveManageStatus(`Reset Q${qNum} for ${studentName} with a fresh problem. Their view will refresh automatically within ~15s (or immediately via "Check updates").`);
        activeExpandedLiveStudentId = studentId;
        await loadInProgressAssessmentDrafts(assessmentId, studentId, activeResultsModalContext?.itemType);
    } catch (error) {
        setLiveManageStatus(error.message || `Could not reset Q${qNum}.`, true);
        buttonEl.disabled = false;
        buttonEl.textContent = origText;
    }
}

async function grantStudentExtraAttempt(assessmentId, studentId, studentName, qNum, buttonEl) {
    const confirmed = await window.showConfirm(
        `Grant +1 extra attempt on Q${qNum} for ${studentName}?\n\n` +
        `The question stays the same and any already-correct steps keep their credit.`,
        { title: `Grant +1 Attempt (Q${qNum})`, confirmText: 'Grant +1 Attempt' }
    );
    if (!confirmed) return;
    const origText = buttonEl.textContent;
    buttonEl.disabled = true;
    buttonEl.textContent = 'Saving…';
    setLiveManageStatus('');
    try {
        const res = await fetch(
            `/api/teacher/assessments/${encodeURIComponent(assessmentId)}/students/${encodeURIComponent(studentId)}/extra-attempt`,
            {
                method: 'POST',
                headers: getAuthHeaders(),
                body: JSON.stringify({ question_index: qNum, extra_attempts: 1 })
            }
        );
        const result = await res.json().catch(() => ({}));
        if (!res.ok) throw new Error(result.detail || `Could not grant extra attempt (${res.status}).`);
        setLiveManageStatus(`Granted +1 extra attempt on Q${qNum} for ${studentName}. Their view will refresh automatically within ~15s (or immediately via "Check updates").`);
        activeExpandedLiveStudentId = studentId;
        await loadInProgressAssessmentDrafts(assessmentId, studentId, activeResultsModalContext?.itemType);
    } catch (error) {
        setLiveManageStatus(error.message || 'Could not grant extra attempt.', true);
        buttonEl.disabled = false;
        buttonEl.textContent = origText;
    }
}

function refreshResultsModal() {
    if (!activeResultsModalContext) return;
    viewAssessmentResults(
        activeResultsModalContext.assessmentId,
        activeResultsModalContext.title,
        activeResultsModalContext.itemType,
        activeExpandedLiveStudentId
    );
}

async function viewAssessmentResults(assessmentId, title, itemType = 'assignment', expandedStudentId = null) {
    const isSameAssessment = activeResultsModalContext?.assessmentId === assessmentId;
    if (!isSameAssessment) {
        activeExpandedLiveStudentId = expandedStudentId;
        activeOpenLivePreviewKeys.clear();
        activeExpandedSubmittedStudentIds.clear();
        activeOpenSubmittedPreviewKeys.clear();
    } else if (expandedStudentId) {
        activeExpandedLiveStudentId = expandedStudentId;
    }
    activeResultsModalContext = { assessmentId, title, itemType };
    const modal = document.getElementById('results-modal');
    const tbody = document.getElementById('results-tbody');
    const liveSection = document.getElementById('results-live-section');
    const liveBadge = document.getElementById('results-in-progress-badge');
    const liveHeading = document.getElementById('results-live-heading');
    const liveSubtitle = document.getElementById('results-live-subtitle');
    document.getElementById('results-modal-title').textContent = title
        ? `${title} — Live & Results`
        : 'Live & Results';
    document.getElementById('results-average-score').textContent = '—';
    document.getElementById('results-submission-count').textContent = '0';
    const inProgressCount = document.getElementById('results-in-progress-count');
    if (inProgressCount) inProgressCount.textContent = '0';
    setLiveManageStatus('');
    if (liveSection) liveSection.style.display = 'block';
    if (liveBadge) liveBadge.style.display = 'inline-flex';
    if (liveHeading) {
        liveHeading.textContent = itemType === 'test'
            ? 'In-Progress Students (Locked Questions & Live Overrides)'
            : 'In-Progress Students (Live Feed & Remote Help)';
    }
    if (liveSubtitle) {
        liveSubtitle.textContent = itemType === 'test'
            ? 'Questions lock automatically once a student starts. Click "👁 View & Key" to inspect their screen, click ✔/✘ step pills to grade, reset a question, or grant an extra attempt.'
            : 'Watch students\' live progress and current question as they work. Click "👁 View & Key" to see their exact prompt, entered answers, and teacher answer key side-by-side.';
    }
    tbody.innerHTML = '<tr><td colspan="4" style="color: #94a3b8; padding: 24px;">Loading results...</td></tr>';
    modal.style.display = 'flex';

    loadInProgressAssessmentDrafts(assessmentId, activeExpandedLiveStudentId, itemType);

    try {
        const res = await fetch(
            `/api/teacher/assessments/${encodeURIComponent(assessmentId)}/results`,
            { headers: getAuthHeaders() }
        );
        if (!res.ok) throw new Error(`Could not load assessment results (${res.status}).`);
        const submissions = await res.json();
        const scoredSubmissions = submissions.filter(submission =>
            submission.score !== null && submission.score !== undefined && Number.isFinite(Number(submission.score))
        );
        const average = scoredSubmissions.length
            ? Math.round(scoredSubmissions.reduce((total, submission) => total + Number(submission.score), 0) / scoredSubmissions.length)
            : null;

        document.getElementById('results-average-score').textContent = average === null ? '—' : `${average}%`;
        document.getElementById('results-submission-count').textContent = String(submissions.length);
        tbody.replaceChildren();
        if (submissions.length === 0) {
            tbody.innerHTML = '<tr><td colspan="4" style="color: #94a3b8; padding: 24px;">No submissions yet.</td></tr>';
            return;
        }

        const prevOpenSubKeys = new Set(activeOpenSubmittedPreviewKeys);
        activeOpenSubmittedPreviewKeys.clear();

        submissions.forEach(submission => {
            const row = document.createElement('tr');
            const submittedDate = submission.submitted_at
                ? new Date(submission.submitted_at)
                : null;
            const dateText = submittedDate && !Number.isNaN(submittedDate.getTime())
                ? submittedDate.toLocaleString()
                : '—';
            const scoreText = submission.score === null || submission.score === undefined
                ? '—'
                : `${submission.score}%`;
            row.innerHTML = `
                <td class="col-left">${escapeHtml(submission.student_name || 'Unknown Student')}</td>
                <td><span class="badge-status">${escapeHtml(submission.status || 'submitted')}</span></td>
                <td>${escapeHtml(scoreText)}</td>
                <td>${escapeHtml(dateText)}</td>
            `;
            const sid = String(submission.student_id || '');
            const drawerOpen = Boolean(sid && activeExpandedSubmittedStudentIds.has(sid));
            const drawer = document.createElement('tr');
            drawer.hidden = !drawerOpen;
            const cell = document.createElement('td');
            cell.colSpan = 4;
            cell.className = 'col-left';
            cell.style.background = '#f8fafc';
            cell.style.padding = '12px 14px';

            if (itemType === 'test') {
                const tabCount = Number(submission.details?.tab_switches || 0);
                const tabLog = Array.isArray(submission.details?.tab_switch_log)
                    ? submission.details.tab_switch_log
                    : [];
                const formattedLog = formatTabSwitchLog(tabLog);
                const tabInfo = document.createElement('p');
                tabInfo.style.cssText = 'margin: 0 0 10px; font-size: 0.84rem; color: #475569;';
                tabInfo.textContent = `Tab switches: ${tabCount}${formattedLog ? ` — ${formattedLog}` : ''}`;
                cell.appendChild(tabInfo);
            }

            const questions = Array.isArray(submission.questions) && submission.questions.length
                ? submission.questions
                : [];
            if (questions.length > 0) {
                const qTable = document.createElement('table');
                qTable.style.width = '100%';
                qTable.style.borderCollapse = 'collapse';
                qTable.style.fontSize = '0.85rem';
                qTable.innerHTML = `
                    <thead>
                        <tr style="border-bottom: 1px solid #cbd5e1; color: #475569;">
                            <th style="text-align: left; padding: 6px 8px;">Question</th>
                            <th style="text-align: left; padding: 6px 8px;">Score</th>
                            <th style="text-align: left; padding: 6px 8px;">Steps (click ✔/✘ to grade)</th>
                            <th style="text-align: right; padding: 6px 8px;">Review</th>
                        </tr>
                    </thead>
                    <tbody></tbody>
                `;
                const qBody = qTable.querySelector('tbody');
                questions.forEach(q => {
                    const qRow = document.createElement('tr');
                    qRow.style.borderBottom = '1px solid #e2e8f0';
                    const stInfo = formatLiveQuestionStatus(q.status);
                    const scoreLabel = Number.isFinite(Number(q.score))
                        ? `${Math.round(Number(q.score) * 100)}%`
                        : (q.points_earned != null && q.max_points != null ? `${q.points_earned}/${q.max_points}` : stInfo.label);
                    const overrideBadge = q.teacher_override
                        ? '<span style="background:#ede9fe;color:#5b21b6;padding:1px 6px;border-radius:999px;font-size:0.74rem;margin-left:5px;">✎ Overridden</span>'
                        : '';
                    qRow.innerHTML = `
                        <td style="padding: 7px 8px;"><strong>Q${q.q_num}</strong>: ${escapeHtml(q.title || q.topic || 'Question')}${overrideBadge}</td>
                        <td style="padding: 7px 8px;"><span style="background:${stInfo.bg};color:${stInfo.fg};padding:2px 8px;border-radius:999px;font-weight:600;font-size:0.75rem;white-space:nowrap;">${escapeHtml(scoreLabel)}</span></td>
                        <td class="q-steps-cell" style="padding: 7px 8px;"></td>
                        <td class="q-action-cell" style="padding: 7px 8px; text-align: right; white-space: nowrap;"></td>
                    `;

                    const stepsWrap = document.createElement('div');
                    stepsWrap.style.cssText = 'display: flex; flex-wrap: wrap; align-items: center; gap: 5px;';
                    appendQuestionOverrideControls(
                        stepsWrap,
                        q,
                        assessmentId,
                        submission.student_id,
                        submission.student_name || 'Student',
                        true
                    );
                    qRow.querySelector('.q-steps-cell').appendChild(stepsWrap);

                    const previewRow = document.createElement('tr');
                    previewRow.hidden = true;
                    const previewCell = document.createElement('td');
                    previewCell.colSpan = 4;
                    previewCell.style.padding = '10px 12px';
                    previewCell.style.background = '#ffffff';
                    previewCell.style.borderBottom = '1px solid #cbd5e1';
                    previewRow.appendChild(previewCell);

                    const viewBtn = document.createElement('button');
                    viewBtn.type = 'button';
                    viewBtn.className = 'btn-secondary btn-sm';
                    viewBtn.textContent = '👁 View & Grade';
                    viewBtn.title = `View Q${q.q_num} prompt, student work, and teacher answer key side-by-side`;
                    viewBtn.setAttribute('aria-expanded', 'false');
                    const openSubPreview = (forceOpen = false) => toggleStudentQuestionPreview(
                        assessmentId,
                        submission.student_id,
                        q.q_num,
                        previewRow,
                        previewCell,
                        viewBtn,
                        {
                            source: 'submission',
                            studentName: submission.student_name || 'Student',
                            forceOpen
                        }
                    );
                    viewBtn.addEventListener('click', () => openSubPreview(false));
                    qRow.querySelector('.q-action-cell').appendChild(viewBtn);

                    qBody.appendChild(qRow);
                    qBody.appendChild(previewRow);

                    if (drawerOpen && prevOpenSubKeys.has(`${sid}:${q.q_num}`)) {
                        openSubPreview(true);
                    }
                });
                cell.appendChild(qTable);
            } else {
                const breakdown = submission.details?.question_breakdown;
                if (!Array.isArray(breakdown) || breakdown.length === 0) {
                    const emptyNote = document.createElement('p');
                    emptyNote.style.margin = '0';
                    emptyNote.textContent = 'Detailed question breakdown is not available for this submission.';
                    cell.appendChild(emptyNote);
                } else {
                    const list = document.createElement('ul');
                    breakdown.forEach(question => {
                        const item = document.createElement('li');
                        const firstTry = question.steps_first_try == null || question.total_steps == null
                            ? '—' : `${question.steps_first_try}/${question.total_steps}`;
                        item.textContent = `Q${question.q_num}: ${question.title || question.topic || 'Question'} — ${question.mode || '—'} — ${question.points_earned ?? '—'}/${question.max_points ?? '—'} points — ${firstTry} first-try steps — ${question.attempts_used ?? '—'} attempts`;
                        list.appendChild(item);
                    });
                    cell.appendChild(list);
                }
            }
            drawer.appendChild(cell);
            const toggle = document.createElement('button');
            toggle.type = 'button';
            toggle.className = 'btn-secondary btn-sm';
            toggle.textContent = drawerOpen ? 'Hide Breakdown ▴' : 'View Breakdown ▾';
            toggle.setAttribute('aria-expanded', String(drawerOpen));
            toggle.addEventListener('click', () => {
                drawer.hidden = !drawer.hidden;
                if (sid) {
                    if (drawer.hidden) activeExpandedSubmittedStudentIds.delete(sid);
                    else activeExpandedSubmittedStudentIds.add(sid);
                }
                toggle.setAttribute('aria-expanded', String(!drawer.hidden));
                toggle.textContent = drawer.hidden ? 'View Breakdown ▾' : 'Hide Breakdown ▴';
            });
            row.children[2].append(' ', toggle);
            if (submission.student_id) {
                const reopenBtn = document.createElement('button');
                reopenBtn.type = 'button';
                reopenBtn.className = 'btn-danger-subtle btn-sm';
                reopenBtn.style.marginLeft = '6px';
                reopenBtn.textContent = '↺ Reopen';
                reopenBtn.title = `Remove ${submission.student_name || 'this student'}'s submission so they can retake without affecting other students`;
                reopenBtn.addEventListener('click', () => reopenStudentSubmission(
                    assessmentId,
                    submission.student_id,
                    submission.student_name || 'this student',
                    title,
                    reopenBtn
                ));
                row.children[2].append(' ', reopenBtn);
                if (itemType === 'test') {
                    const resetBtn = document.createElement('button');
                    resetBtn.type = 'button';
                    resetBtn.className = 'btn-danger-subtle btn-sm';
                    resetBtn.style.marginLeft = '6px';
                    resetBtn.textContent = '🔄 Reset Student Attempt';
                    resetBtn.addEventListener('click', () => resetStudentTestAttempt(
                        assessmentId, submission.student_id,
                        submission.student_name || 'this student', title, resetBtn
                    ));
                    row.children[2].append(' ', resetBtn);
                }
            }
            tbody.appendChild(row);
            tbody.appendChild(drawer);
        });
    } catch (error) {
        console.error('Failed to load assessment results:', error);
        tbody.innerHTML = `<tr><td colspan="4" style="color: #ef4444; padding: 24px;">${escapeHtml(error.message || 'Failed to load results.')}</td></tr>`;
    }
}

function closeResultsModal() {
    activeExpandedLiveStudentId = null;
    activeOpenLivePreviewKeys.clear();
    activeExpandedSubmittedStudentIds.clear();
    activeOpenSubmittedPreviewKeys.clear();
    document.getElementById('results-modal').style.display = 'none';
}

function createTestCorrections(assessmentId, title) {
    const query = new URLSearchParams({
        type: 'test_correction', parent_assessment_id: assessmentId,
        class_id: document.getElementById('class-select').value,
        title: `${title} — Test Corrections`
    });
    window.location.href = `/teacher/assignments/new?${query}`;
}

async function promptCreateClass() {
    if (!currentUser) return;
    const name = await window.showPrompt(
        'Enter course section name (e.g., MTH 245 - Period 2):',
        '',
        { title: 'Create New Class Section', confirmText: 'Create Class', placeholder: 'MTH 245 - Period 2' }
    );
    if (!name || !name.trim()) return;

    try {
        const res = await fetch('/api/classes/create', {
            method: 'POST',
            headers: getAuthHeaders(),
            body: JSON.stringify({ teacher_id: currentUser.id, name: name.trim() })
        });
        if (res.ok) {
            const created = await res.json().catch(() => null);
            showArchivedClasses = false;
            window.showToast?.(`Created "${name.trim()}".`, { type: 'success' });
            await loadTeacherClasses(created?.id || null);
        } else {
            window.showToast?.('Error creating section.', { type: 'error' });
        }
    } catch (e) {
        console.error(e);
        window.showToast?.('Error creating section.', { type: 'error' });
    }
}

function setCustomQuestionsArchiveFilter(archived) {
    showArchivedCustomQuestions = Boolean(archived);
    const activeBtn = document.getElementById('filter-active-questions-btn');
    const archBtn = document.getElementById('filter-archived-questions-btn');
    if (activeBtn) activeBtn.className = showArchivedCustomQuestions ? 'btn-pill' : 'btn-pill active';
    if (archBtn) archBtn.className = showArchivedCustomQuestions ? 'btn-pill active' : 'btn-pill';
    loadCustomQuestions();
}

function updateCustomQuestionCategoryOptions() {
    const select = document.getElementById('custom-questions-category-filter');
    if (!select) return;
    const prev = select.value;
    const categories = Array.from(new Set(
        customQuestionsList.map(q => String(q.category || '').trim()).filter(Boolean)
    )).sort((a, b) => a.localeCompare(b));
    select.replaceChildren(new Option('All Categories', ''));
    categories.forEach(cat => select.add(new Option(cat, cat)));
    if (categories.includes(prev)) select.value = prev;
}

async function loadCustomQuestions() {
    const tbody = document.getElementById('custom-questions-tbody');
    const banner = document.getElementById('custom-questions-unavailable-banner');
    if (!tbody || !currentUser || !window.CustomQuestionBank) return;
    tbody.innerHTML = '<tr><td colspan="5" style="color: #94a3b8; padding: 24px;">Loading custom questions...</td></tr>';
    try {
        const data = await window.CustomQuestionBank.list(getAuthHeaders, showArchivedCustomQuestions);
        customQuestionsAvailable = data?.custom_questions_available !== false;
        if (banner) banner.style.display = customQuestionsAvailable ? 'none' : 'block';
        const allQuestions = Array.isArray(data?.questions) ? data.questions : [];
        customQuestionsList = showArchivedCustomQuestions
            ? allQuestions.filter(q => q.is_archived)
            : allQuestions.filter(q => !q.is_archived);
        updateCustomQuestionCategoryOptions();
        renderCustomQuestionsTable();
    } catch (error) {
        console.error('Could not load custom questions:', error);
        tbody.innerHTML = `<tr><td colspan="5" style="color: #ef4444; padding: 24px;">${escapeHtml(error.message || 'Could not load custom questions.')}</td></tr>`;
    }
}

function renderCustomQuestionsTable() {
    const tbody = document.getElementById('custom-questions-tbody');
    if (!tbody) return;
    const searchVal = (document.getElementById('custom-questions-search')?.value || '').trim().toLowerCase();
    const typeVal = document.getElementById('custom-questions-type-filter')?.value || '';
    const catVal = document.getElementById('custom-questions-category-filter')?.value || '';

    const filtered = customQuestionsList.filter(q => {
        if (typeVal && q.question_type !== typeVal) return false;
        if (catVal && String(q.category || '') !== catVal) return false;
        if (searchVal) {
            const hay = `${q.title || ''} ${q.category || ''} ${q.question_type || ''}`.toLowerCase();
            if (!hay.includes(searchVal)) return false;
        }
        return true;
    });

    if (!filtered.length) {
        const msg = !customQuestionsAvailable
            ? 'Apply the custom_questions migration to start creating questions.'
            : (showArchivedCustomQuestions ? 'No archived custom questions.' : 'No custom questions found. Click "+ Create Custom Question" to add one.');
        tbody.innerHTML = `<tr><td colspan="5" style="color: #94a3b8; padding: 24px;">${escapeHtml(msg)}</td></tr>`;
        return;
    }

    tbody.replaceChildren();
    filtered.forEach(q => {
        const tr = document.createElement('tr');
        const tdTitle = document.createElement('td');
        tdTitle.className = 'col-left';
        const titleBtn = document.createElement('button');
        titleBtn.type = 'button';
        titleBtn.style.cssText = 'background:none;border:none;padding:0;font:inherit;font-weight:700;color:#1e293b;cursor:pointer;text-align:left;';
        titleBtn.textContent = q.title || 'Untitled Question';
        titleBtn.title = 'Click to edit or preview';
        titleBtn.addEventListener('click', () => editCustomQuestion(q.id));
        tdTitle.appendChild(titleBtn);
        if (window.CustomQuestionBank?.hasDynamicVariables(q)) {
            const dyn = document.createElement('span');
            dyn.style.cssText = 'margin-left:8px;font-size:0.74rem;padding:2px 7px;border-radius:999px;background:#eff6ff;color:#1d4ed8;font-weight:600;';
            dyn.textContent = '🎲 Dynamic';
            tdTitle.appendChild(dyn);
        }

        const tdCat = document.createElement('td');
        tdCat.textContent = q.category || 'Teacher Created';

        const tdType = document.createElement('td');
        const badge = document.createElement('span');
        badge.className = `cq-badge ${window.CustomQuestionBank?.typeBadgeClass(q.question_type) || 'cq-badge-numeric'}`;
        badge.textContent = window.CustomQuestionBank?.typeLabel(q.question_type) || q.question_type || 'Custom';
        tdType.appendChild(badge);

        const tdUpdated = document.createElement('td');
        tdUpdated.style.cssText = 'color:#64748b;font-size:0.86rem;white-space:nowrap;';
        tdUpdated.textContent = q.updated_at ? new Date(q.updated_at).toLocaleDateString() : '—';

        const tdAct = document.createElement('td');
        const actGroup = document.createElement('div');
        actGroup.className = 'assess-actions-group';
        const mkAction = (icon, tip, cls, handler) => {
            const btn = document.createElement('button');
            btn.type = 'button';
            btn.className = `icon-action-btn${cls ? ` ${cls}` : ''}`;
            btn.textContent = icon;
            btn.setAttribute('aria-label', tip);
            btn.setAttribute('data-tooltip', tip);
            btn.addEventListener('click', handler);
            return btn;
        };
        actGroup.append(
            mkAction('✎', 'Edit & Preview', '', () => editCustomQuestion(q.id)),
            mkAction('📋', 'Duplicate Question', '', () => duplicateCustomQuestion(q.id)),
            mkAction(q.is_archived ? '♻️' : '📦', q.is_archived ? 'Restore Question' : 'Archive Question', '', () => toggleArchiveCustomQuestion(q.id, !q.is_archived)),
            mkAction('🗑', 'Delete Permanently', 'is-danger', () => deleteCustomQuestion(q.id))
        );
        tdAct.appendChild(actGroup);

        tr.append(tdTitle, tdCat, tdType, tdUpdated, tdAct);
        tbody.appendChild(tr);
    });
}

function openNewCustomQuestion() {
    if (!window.CustomQuestionEditor) return;
    window.CustomQuestionEditor.open({
        question: null,
        getAuthHeaders,
        onSaved: async () => {
            window.showToast?.('Custom question created.', { type: 'success' });
            await loadCustomQuestions();
        }
    });
}

function editCustomQuestion(questionId) {
    if (!window.CustomQuestionEditor) return;
    const question = customQuestionsList.find(q => String(q.id) === String(questionId));
    if (!question) return;
    window.CustomQuestionEditor.open({
        question,
        getAuthHeaders,
        onSaved: async () => {
            window.showToast?.('Custom question updated.', { type: 'success' });
            await loadCustomQuestions();
        }
    });
}

async function duplicateCustomQuestion(questionId) {
    try {
        await window.CustomQuestionBank.duplicate(questionId, getAuthHeaders);
        window.showToast?.('Question duplicated.', { type: 'success' });
        await loadCustomQuestions();
    } catch (error) {
        window.showToast?.(error.message || 'Could not duplicate question.', { type: 'error' });
    }
}

async function toggleArchiveCustomQuestion(questionId, archiveFlag) {
    try {
        await window.CustomQuestionBank.setArchived(questionId, archiveFlag, getAuthHeaders);
        window.showToast?.(archiveFlag ? 'Question archived.' : 'Question restored.', { type: 'success' });
        await loadCustomQuestions();
    } catch (error) {
        window.showToast?.(error.message || 'Could not update question.', { type: 'error' });
    }
}

async function deleteCustomQuestion(questionId) {
    const question = customQuestionsList.find(q => String(q.id) === String(questionId));
    const title = question?.title || 'this custom question';
    const confirmed = await window.showConfirm(
        `Permanently delete "${title}"? Existing submitted grades remain saved, but future attempts using this question will fail.`,
        { title: 'Delete Custom Question?', confirmText: 'Delete', danger: true }
    );
    if (!confirmed) return;
    try {
        await window.CustomQuestionBank.remove(questionId, getAuthHeaders);
        window.showToast?.('Question deleted.', { type: 'success' });
        await loadCustomQuestions();
    } catch (error) {
        window.showToast?.(error.message || 'Could not delete question.', { type: 'error' });
    }
}

async function exportCustomQuestionsJSON() {
    if (!customQuestionsList.length) {
        window.showToast?.('No custom questions to export.', { type: 'info' });
        return;
    }
    const payload = {
        format: 'qederam-custom-questions-v1',
        exported_at: new Date().toISOString(),
        questions: customQuestionsList.map(q => ({
            title: q.title,
            category: q.category || 'Teacher Created',
            question_type: q.question_type,
            definition: q.definition || {},
        })),
    };
    const blob = new Blob([JSON.stringify(payload, null, 2)], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `custom-questions-${new Date().toISOString().slice(0, 10)}.json`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
    window.showToast?.(`Exported ${payload.questions.length} question(s).`, { type: 'success' });
}

function triggerImportCustomQuestionsJSON() {
    const input = document.getElementById('custom-questions-import-file');
    if (!input) return;
    input.value = '';
    input.click();
}

async function importCustomQuestionsJSON(event) {
    const file = event?.target?.files?.[0];
    if (!file || !window.CustomQuestionBank) return;
    try {
        const raw = await file.text();
        const parsed = JSON.parse(raw);
        const questions = Array.isArray(parsed) ? parsed : (Array.isArray(parsed?.questions) ? parsed.questions : null);
        if (!questions || !questions.length) {
            throw new Error('JSON file must contain a non-empty "questions" array.');
        }
        if (questions.length > 50) {
            throw new Error('Please import at most 50 questions per file.');
        }
        const result = await window.CustomQuestionBank.importQuestions(questions, getAuthHeaders);
        window.showToast?.(`Imported ${result.imported_count || questions.length} question(s).`, { type: 'success' });
        await loadCustomQuestions();
    } catch (err) {
        window.showToast?.(err.message || 'Could not import questions JSON.', { type: 'error' });
    } finally {
        if (event?.target) event.target.value = '';
    }
}

function wireCustomQuestionFilters() {
    document.getElementById('custom-questions-search')?.addEventListener('input', renderCustomQuestionsTable);
    document.getElementById('custom-questions-type-filter')?.addEventListener('change', renderCustomQuestionsTable);
    document.getElementById('custom-questions-category-filter')?.addEventListener('change', renderCustomQuestionsTable);
}

wireCustomQuestionFilters();

if (document.readyState === 'complete') {
    initTeacherAuth();
} else {
    document.addEventListener('DOMContentLoaded', initTeacherAuth, { once: true });
}
window.addEventListener('pageshow', event => {
    if (event.persisted && currentUser) {
        invalidateTeacherCache('roster', 'assessments', 'gradebook');
        teacherPreferences = readTeacherPreferences(currentUser.id);
        activeView = teacherViews.has(teacherPreferences.active_view)
            ? teacherPreferences.active_view : 'gradebook';
        loadTeacherClasses();
    }
});
