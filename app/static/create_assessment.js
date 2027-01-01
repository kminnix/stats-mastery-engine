let supabaseClient = null;
let currentUser = null;
let currentSession = null;
let currentClasses = [];
let currentAssessments = [];
let assessmentBlocks = [];
const editId = new URLSearchParams(window.location.search).get('edit_id');
let editingAssessment = null;
function chooseSubmissionAction() {
    const dialog = document.getElementById('submission-choice-dialog');
    return new Promise(resolve => {
        const finish = choice => {
            dialog.close();
            resolve(choice);
        };
        document.getElementById('keep-submissions-btn').onclick = () => finish('keep');
        document.getElementById('reset-submissions-btn').onclick = async () => {
            if (await window.showConfirm(
                'Permanently delete all existing submissions and scores? Students must restart.',
                { title: 'Reset Student Submissions?', confirmText: 'Delete & Reset', danger: true }
            )) finish('reset');
        };
        document.getElementById('cancel-submissions-btn').onclick = () => finish(null);
        dialog.oncancel = event => { event.preventDefault(); finish(null); };
        dialog.showModal();
        document.getElementById('keep-submissions-btn').focus();
    });
}
function setAssessmentToolPolicy(policy) {
    document.querySelectorAll('#assessment-tool-policy input').forEach(input => {
        const isTestDefault = input.dataset.tool === 'allow_tutor' &&
            document.getElementById('assessment-type').value === 'test' &&
            policy?.allow_tutor === undefined;
        input.checked = isTestDefault ? false : policy?.[input.dataset.tool] !== false;
    });
}
function setPolicyFromSelectedClass() {
    const selected = currentClasses.find(item => String(item.id) === document.getElementById('class-select').value);
    const policy = { ...(selected?.tool_policy || {}) };
    if (document.getElementById('assessment-type').value === 'test') policy.allow_tutor = false;
    setAssessmentToolPolicy(policy);
    document.getElementById('corrections-scope-select').value = selected?.tool_policy?.corrections_scope || 'missed_steps';
}
function setTutorPermissionDefault() {
    const selected = currentClasses.find(item => String(item.id) === document.getElementById('class-select').value);
    const tutorPermission = document.querySelector('#assessment-tool-policy input[data-tool="allow_tutor"]');
    if (tutorPermission) {
        tutorPermission.checked = document.getElementById('assessment-type').value === 'test'
            ? false
            : selected?.tool_policy?.allow_tutor !== false;
    }
}

function updateCorrectionFields() {
    const isTest = document.getElementById('assessment-type').value === 'test';
    const isCorrection = document.getElementById('assessment-type').value === 'test_correction';
    document.getElementById('test-access-code-field').style.display = isTest ? 'block' : 'none';
    document.getElementById('test-security-fields').style.display = isTest ? 'block' : 'none';
    document.getElementById('test-time-limit-field').style.display = isTest ? 'block' : 'none';
    for (const id of ['parent-test-field', 'corrections-scope-field', 'correction-policy-field']) {
        document.getElementById(id).style.display = isCorrection ? 'block' : 'none';
    }
    document.getElementById('recovery-pct-field').style.display =
        isCorrection && document.getElementById('correction-policy-select').value === 'partial_recovery' ? 'block' : 'none';
}

function defaultMasteryPasses() {
    const selected = currentClasses.find(item => String(item.id) === document.getElementById('class-select').value);
    return Math.min(4, Math.max(1, Number(selected?.tool_policy?.mastery_required_passes) || 2));
}

function importParentExam() {
    const parentId = document.getElementById('parent-exam-select').value;
    const parent = currentAssessments.find(item => String(item.id) === parentId);
    const banner = document.getElementById('corrections-import-banner');
    if (!parent || document.getElementById('assessment-type').value !== 'test_correction') {
        banner.hidden = true;
        return;
    }
    const blocks = Array.isArray(parent.config?.blocks) && parent.config.blocks.length
        ? parent.config.blocks
        : (parent.config?.questions || []).map(question => ({ ...question, count: 1 }));
    if (!blocks.length) {
        banner.hidden = true;
        showBuilderError('The selected exam has no configured questions to import.');
        return;
    }
    const passes = defaultMasteryPasses();
    assessmentBlocks = blocks.map((block, index) => {
        const rawMode = normalizeBlockVariationMode(block.variation_mode);
        const corrMode = rawMode === 'same_prompt_same_numbers' ? 'same_prompt_diff_numbers' : rawMode;
        return {
            ...block,
            source_block_id: block.source_block_id || block.id,
            id: `correction_${Date.now()}_${index}`,
            count: Number(block.count) || 1,
            mode: 'mastery',
            required_passes: passes,
            required_clean_passes: passes,
            recovery_mode: 'second_chance',
            max_attempts: 6,
            variation_mode: corrMode,
            problem_seed: corrMode === 'random' ? null : (block.problem_seed ?? null),
            number_seed: null
        };
    });
    clearBuilderError();
    banner.textContent = `🩹 Imported ${assessmentBlocks.length} blocks from ${parent.title} in Mastery Mode (1 Guided + ${passes} Unassisted w/ Second Chance).`;
    banner.hidden = false;
    renderBlocksList();
}

const FRQ_TOPIC_MAP = (window.FRQ_TOPIC_MAP && typeof window.FRQ_TOPIC_MAP === 'object')
    ? { ...window.FRQ_TOPIC_MAP }
    : {};

const ASSESSABLE_SKILLS = Array.isArray(window.TOPIC_CATALOG)
    ? window.TOPIC_CATALOG.map(item => ({ ...item }))
    : [];

const ADVANCED_SUPPORTED_TOPICS = new Set([
    ...(Array.isArray(window.ADVANCED_SUPPORTED_TOPICS) ? window.ADVANCED_SUPPORTED_TOPICS : []),
    ...ASSESSABLE_SKILLS.filter(skill => /^(ci|ht|chi|reg|frq)_/.test(skill.id))
        .map(skill => skill.id)
]);

function supportsAdvancedReading(topicId) {
    const targetedStep = /^step__(.+)__\d+$/.exec(topicId);
    const parentTopic = targetedStep ? targetedStep[1] : topicId;
    const skill = ASSESSABLE_SKILLS.find(item => item.id === parentTopic);
    return skill?.has_levels === true ||
        ADVANCED_SUPPORTED_TOPICS.has(parentTopic) ||
        /^(ci|ht|chi|reg|frq)_/.test(parentTopic);
}

Object.entries(window.TARGETED_STEP_LABELS || {}).forEach(([parentId, labels]) => {
    const parent = ASSESSABLE_SKILLS.find(skill => skill.id === parentId);
    if (!parent) return;
    const baseTitle = parent.title.replace(/\s*\(Full\)\s*$/i, '').trim();
    labels.forEach((label, index) => ASSESSABLE_SKILLS.push({
        ...parent, id: `step__${parentId}__${index + 1}`, title: `${baseTitle} — Step ${index + 1}: ${label}`
    }));
});

function showBuilderError(message) {
    const element = document.getElementById('builder-error');
    element.textContent = message;
    element.style.display = 'block';
}

function clearBuilderError() {
    const element = document.getElementById('builder-error');
    element.textContent = '';
    element.style.display = 'none';
}

function getAuthHeaders() {
    const headers = { 'Content-Type': 'application/json' };
    if (currentSession?.access_token) headers.Authorization = `Bearer ${currentSession.access_token}`;
    return headers;
}

function triggerKaTeX(element) {
    if (window.renderMathInElement && element) {
        window.renderMathInElement(element, {
            delimiters: [
                { left: '$$', right: '$$', display: true },
                { left: '\\(', right: '\\)', display: false }
            ],
            throwOnError: false
        });
    }
}

let customQuestionsBank = [];

function isCustomQuestionTopic(topicId) {
    return typeof topicId === 'string' && topicId.startsWith('custom_');
}

async function loadCustomQuestionsBank() {
    if (!window.CustomQuestionBank || !currentSession?.access_token) return;
    try {
        const data = await window.CustomQuestionBank.list(getAuthHeaders, false);
        customQuestionsBank = Array.isArray(data?.questions) ? data.questions : [];
    } catch (error) {
        console.warn('Could not load custom questions bank:', error);
        customQuestionsBank = [];
    }
    renderCatalog();
    renderBlocksList();
}

function renderCatalog() {
    const container = document.getElementById('builder-catalog-categories');
    container.replaceChildren();

    const customCat = document.createElement('details');
    customCat.className = 'builder-skill-category';
    customCat.open = true;
    customCat.dataset.searchText = 'my custom questions teacher created';
    customCat.dataset.alwaysShowEmpty = 'true';
    const customHeading = document.createElement('summary');
    customHeading.textContent = `✏️ My Custom Questions (${customQuestionsBank.length})`;
    customCat.appendChild(customHeading);
    const customRows = document.createElement('div');
    customRows.className = 'builder-skill-rows';
    const customTopBar = document.createElement('div');
    customTopBar.style.cssText = 'display:flex;justify-content:flex-end;margin-bottom:6px;';
    const newCustomBtn = document.createElement('button');
    newCustomBtn.type = 'button';
    newCustomBtn.className = 'btn-primary btn-sm';
    newCustomBtn.textContent = '+ New Custom Question';
    newCustomBtn.addEventListener('click', () => {
        window.CustomQuestionEditor?.open({
            getAuthHeaders,
            onSaved: async () => {
                await loadCustomQuestionsBank();
                window.showToast?.('Custom question saved to your bank.', { type: 'success' });
            }
        });
    });
    customTopBar.appendChild(newCustomBtn);
    customRows.appendChild(customTopBar);
    if (!customQuestionsBank.length) {
        const emptyMsg = document.createElement('p');
        emptyMsg.style.cssText = 'margin:6px 4px;font-size:0.84rem;color:#64748b;';
        emptyMsg.textContent = 'No custom questions yet. Click "+ New Custom Question" to create your first question.';
        customRows.appendChild(emptyMsg);
    } else {
        customQuestionsBank.forEach(q => {
            const topicId = `custom_${q.id}`;
            const hasVars = Boolean(window.CustomQuestionBank?.hasDynamicVariables(q));
            const typeLabel = window.CustomQuestionBank?.typeLabel(q.question_type) || q.question_type || 'Custom';
            const badgeClass = window.CustomQuestionBank?.typeBadgeClass(q.question_type) || 'cq-badge-numeric';
            const row = document.createElement('div');
            row.className = 'builder-skill-row';
            row.dataset.searchText = `my custom questions ${q.category || ''} ${q.title || ''} ${q.question_type || ''} ${typeLabel}`.toLowerCase();
            const info = document.createElement('div');
            info.className = 'builder-skill-info';
            const titleBtn = document.createElement('button');
            titleBtn.type = 'button';
            titleBtn.className = 'skill-preview-trigger';
            titleBtn.textContent = q.title || 'Custom Question';
            titleBtn.title = 'Click to preview and test this custom question';
            titleBtn.addEventListener('click', () => openSkillPreviewModal(topicId));
            const metaWrap = document.createElement('div');
            metaWrap.style.cssText = 'display:flex;flex-wrap:wrap;gap:6px;margin-top:4px;align-items:center;';
            const typeBadge = document.createElement('span');
            typeBadge.className = `cq-badge ${badgeClass}`;
            typeBadge.textContent = typeLabel;
            metaWrap.appendChild(typeBadge);
            if (hasVars) {
                const dynBadge = document.createElement('span');
                dynBadge.className = 'math-pill';
                dynBadge.style.marginTop = '0';
                dynBadge.textContent = '🎲 Dynamic';
                metaWrap.appendChild(dynBadge);
            }
            if (q.category) {
                const catSpan = document.createElement('span');
                catSpan.style.cssText = 'font-size:0.75rem;color:#64748b;font-weight:500;';
                catSpan.textContent = q.category;
                metaWrap.appendChild(catSpan);
            }
            info.append(titleBtn, metaWrap);
            const actions = document.createElement('div');
            actions.className = 'catalog-level-actions';
            const editBtn = document.createElement('button');
            editBtn.type = 'button';
            editBtn.className = 'btn-secondary btn-sm';
            editBtn.textContent = '✎';
            editBtn.title = 'Edit custom question';
            editBtn.addEventListener('click', () => {
                window.CustomQuestionEditor?.open({
                    question: q,
                    getAuthHeaders,
                    onSaved: async () => {
                        await loadCustomQuestionsBank();
                        window.showToast?.('Custom question updated.', { type: 'success' });
                    }
                });
            });
            const addBtn = document.createElement('button');
            addBtn.type = 'button';
            addBtn.className = 'btn-primary btn-sm';
            addBtn.textContent = '+ Add';
            addBtn.addEventListener('click', () =>
                addSkillBlock(topicId, q.title || 'Custom Question', 'standard', q.question_type === 'free_response', {
                    custom_question_type: q.question_type,
                    has_variables: hasVars
                })
            );
            actions.append(editBtn, addBtn);
            row.append(info, actions);
            customRows.appendChild(row);
        });
    }
    customCat.appendChild(customRows);
    container.appendChild(customCat);

    const categories = new Map();
    ASSESSABLE_SKILLS.forEach(skill => {
        if (!categories.has(skill.topic)) categories.set(skill.topic, []);
        categories.get(skill.topic).push(skill);
    });
    categories.forEach((skills, topic) => {
        const category = document.createElement('details');
        category.className = 'builder-skill-category';
        category.open = true;
        category.dataset.searchText = topic.toLowerCase();
        const heading = document.createElement('summary');
        heading.textContent = topic;
        category.appendChild(heading);
        const rows = document.createElement('div');
        rows.className = 'builder-skill-rows';
        skills.forEach(skill => {
            const row = document.createElement('div');
            row.className = 'builder-skill-row';
            row.dataset.searchText = `${topic} ${skill.title}`.toLowerCase();
            const info = document.createElement('div');
            info.className = 'builder-skill-info';
            const title = document.createElement('button');
            title.type = 'button';
            title.className = 'skill-preview-trigger';
            title.textContent = skill.title;
            title.title = 'Click to preview sample questions (Compute, Apply, Challenge & FRQ)';
            title.addEventListener('click', () => openSkillPreviewModal(skill.id));
            info.append(title);
            const actions = document.createElement('div');
            actions.className = 'catalog-level-actions';
            const addButton = (label, className, difficulty, topicId = skill.id, isFrq = false, tooltip = '') => {
                const button = document.createElement('button');
                button.type = 'button';
                button.className = className;
                button.textContent = label;
                if (tooltip) button.title = tooltip;
                button.addEventListener('click', () =>
                    addSkillBlock(topicId, skill.title, difficulty, isFrq)
                );
                actions.appendChild(button);
            };
            const frqTopicId = FRQ_TOPIC_MAP[skill.id];
            const isStandaloneFrq = ['frq_eda_graphs', 'frq_study_design', 'frq_probability'].includes(skill.id);
            if (isStandaloneFrq) {
                if (skill.id === 'frq_study_design') {
                    addButton('+ FRQ Compute', 'btn-secondary btn-sm', 'standard', skill.id, true, 'Guided study design, bias & scope of inference FRQ');
                    addButton('+ FRQ Apply', 'btn-primary btn-sm', 'advanced', skill.id, true, 'Applied AP-style study design FRQ');
                    addButton('+ FRQ Challenge', 'btn-challenge btn-sm', 'challenge', skill.id, true, 'Unscaffolded AP exam paragraph FRQ');
                } else if (skill.id === 'frq_probability') {
                    addButton('+ FRQ Compute', 'btn-secondary btn-sm', 'standard', skill.id, true, 'Guided two-way table probability & independence FRQ');
                    addButton('+ FRQ Apply', 'btn-primary btn-sm', 'advanced', skill.id, true, 'Applied probability & conditional independence FRQ');
                    addButton('+ FRQ Challenge', 'btn-challenge btn-sm', 'challenge', skill.id, true, 'Unscaffolded AP exam probability FRQ');
                } else {
                    addButton('+ FRQ Compute', 'btn-secondary btn-sm', 'standard', skill.id, true, 'Direct notation & guided SOCS FRQ prompt');
                    addButton('+ FRQ Apply', 'btn-primary btn-sm', 'advanced', skill.id, true, 'Real-world context & applied FRQ prompt');
                    addButton('+ FRQ Challenge', 'btn-challenge btn-sm', 'challenge', skill.id, true, 'AP exam comparative FRQ without SOCS checklist giveaway');
                }
            } else if (frqTopicId) {
                row.classList.add('catalog-frq-modes');
                addButton('+ Compute', 'btn-secondary btn-sm', 'standard', skill.id, false, 'Compute: explicit setup & direct notation');
                addButton('+ Apply', 'btn-primary btn-sm', 'advanced', skill.id, false, 'Apply: real-world narrative, scrubbed symbols & variance');
                addButton('+ Challenge', 'btn-challenge btn-sm', 'challenge', skill.id, false, 'Challenge: AP rigor (raw datasets, indirect phrasing, condensed steps)');
                addButton('+ FRQ Compute', 'btn-secondary btn-sm', 'standard', frqTopicId, true, 'Free-response (Compute level)');
                addButton('+ FRQ Apply', 'btn-primary btn-sm', 'advanced', frqTopicId, true, 'Free-response (Apply level)');
                addButton('+ FRQ Challenge', 'btn-challenge btn-sm', 'challenge', frqTopicId, true, 'Free-response (AP rigor: raw data / indirect phrasing / distractors)');
            } else if (supportsAdvancedReading(skill.id)) {
                addButton('+ Compute', 'btn-secondary btn-sm', 'standard', skill.id, false, 'Compute: explicit setup & direct notation');
                addButton('+ Apply', 'btn-primary btn-sm', 'advanced', skill.id, false, 'Apply: real-world context, tables & implied setup');
                addButton('+ Challenge', 'btn-challenge btn-sm', 'challenge', skill.id, false, 'Challenge: AP rigor (raw data, indirect wording, condensed steps)');
            } else {
                addButton('+ Compute', 'btn-primary btn-sm', 'standard', skill.id, false, 'Compute practice');
            }
            row.append(info, actions);
            rows.appendChild(row);
        });
        category.appendChild(rows);
        container.appendChild(category);
    });
    filterBuilderCatalog();
}

function filterBuilderCatalog() {
    const query = document.getElementById('builder-skill-search').value.trim().toLowerCase();
    document.querySelectorAll('.builder-skill-category').forEach(category => {
        const categoryMatches = query && category.dataset.searchText.includes(query);
        let visible = 0;
        category.querySelectorAll('.builder-skill-row').forEach(row => {
            const matches = !query || categoryMatches || row.dataset.searchText.includes(query);
            row.style.display = matches ? '' : 'none';
            if (matches) visible += 1;
        });
        const keepEmpty = !query && category.dataset.alwaysShowEmpty === 'true';
        category.style.display = (visible || keepEmpty) ? '' : 'none';
        if (query && visible) category.open = true;
        if (!query) category.open = true;
    });
}

const expandedBlockIds = new Set();

const CREDIT_LIMIT_WARNING_STORAGE_KEY = 'qederam_hide_credit_limit_warning';

const RECOMMENDED_ASSIGNMENT_PRESETS = {
    guided_practice: {
        label: '📘 Guided Practice',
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

function autoGuidanceForMode(mode, isTest = false) {
    if (isTest || mode === 'no_hints') return 'independent';
    return 'walkthrough';
}

let activePresetKey = 'guided_practice';
let activeAssignmentDefaults = { ...RECOMMENDED_ASSIGNMENT_PRESETS.guided_practice };

function maybeShowCreditLimitWarning(kind = 'max_step_attempts') {
    try {
        if (window.localStorage?.getItem(CREDIT_LIMIT_WARNING_STORAGE_KEY) === 'true') return;
    } catch (_ignore) {}
    const dialog = document.getElementById('credit-limit-warning-dialog');
    if (!dialog || dialog.open) return;
    const titleEl = document.getElementById('credit-limit-warning-title');
    const bodyEl = document.getElementById('credit-limit-warning-body');
    const dontShowEl = document.getElementById('credit-limit-warning-dont-show');
    const okBtn = document.getElementById('credit-limit-warning-ok');

    if (kind === 'max_attempts') {
        if (titleEl) titleEl.textContent = '⚠️ Students May Not Be Able to Earn Full Credit';
        if (bodyEl) {
            bodyEl.textContent = 'Setting a Hard Max Solo Attempts cap stops students once they reach that limit — even if they have not yet earned 100%. Leave this field blank if you want students to keep trying until they reach full credit.';
        }
    } else {
        if (titleEl) titleEl.textContent = '⚠️ Students May Not Be Able to Earn Full Credit';
        if (bodyEl) {
            bodyEl.textContent = 'Setting a custom Max Tries/Step limit locks a step once a student runs out of tries, preventing them from earning full credit on that step (and on Guided → Independent solo solves). Leave blank for Auto behavior.';
        }
    }
    if (dontShowEl) dontShowEl.checked = false;

    const closeAndSavePref = () => {
        if (dontShowEl?.checked) {
            try {
                window.localStorage?.setItem(CREDIT_LIMIT_WARNING_STORAGE_KEY, 'true');
            } catch (_ignore) {}
        }
        if (dialog.open) dialog.close();
    };
    if (okBtn) okBtn.onclick = closeAndSavePref;
    dialog.oncancel = event => {
        event.preventDefault();
        closeAndSavePref();
    };
    dialog.showModal();
    okBtn?.focus();
}

function selectedClassToolPolicy() {
    const selected = currentClasses.find(item => String(item.id) === document.getElementById('class-select').value);
    return selected?.tool_policy || {};
}

function normalizeAssignmentDefaults(raw = {}) {
    const isLegacyMastery = raw.mode === 'mastery';
    const normMode = isLegacyMastery ? 'scaffold' : (['all_hints', 'scaffold', 'no_hints'].includes(raw.mode) ? raw.mode : 'scaffold');
    const parsedSolo = parseInt(raw.required_solo_solves ?? raw.required_passes ?? raw.required_clean_passes, 10);
    const required_solo_solves = Number.isInteger(parsedSolo) && parsedSolo >= 1
        ? Math.min(50, parsedSolo)
        : (isLegacyMastery ? 2 : 1);
    const guided_credit_mode = ['percent', 'equal_share', 'none'].includes(raw.guided_credit_mode)
        ? raw.guided_credit_mode
        : (isLegacyMastery ? 'equal_share' : 'percent');
    const guided_credit_pct = Number.isFinite(Number(raw.guided_credit_pct))
        ? Math.min(100, Math.max(0, Number(raw.guided_credit_pct)))
        : (isLegacyMastery ? 33 : 50);
    const on_solo_miss = ['auto_hints', 'student_choice'].includes(raw.on_solo_miss)
        ? raw.on_solo_miss
        : (isLegacyMastery ? 'student_choice' : 'auto_hints');
    let safety_net_solo_attempts;
    if (raw.safety_net_solo_attempts === null || raw.safety_net_solo_attempts === '' || raw.safety_net_solo_attempts === 'none') {
        safety_net_solo_attempts = null;
    } else if (raw.safety_net_solo_attempts === undefined) {
        safety_net_solo_attempts = isLegacyMastery ? null : 2;
    } else {
        const parsedSafety = parseInt(raw.safety_net_solo_attempts, 10);
        safety_net_solo_attempts = Number.isInteger(parsedSafety) && parsedSafety >= 1 ? Math.min(50, parsedSafety) : null;
    }
    let max_attempts = null;
    if (raw.max_attempts !== null && raw.max_attempts !== undefined && String(raw.max_attempts).trim() !== '') {
        const parsedMax = parseInt(raw.max_attempts, 10);
        if (Number.isInteger(parsedMax) && parsedMax >= 1) max_attempts = Math.min(100, parsedMax);
    }
    const guidance_mode = autoGuidanceForMode(normMode, false);
    const setup_help_mode = normMode === 'no_hints'
        ? 'off'
        : (['off', 'after_miss', 'always'].includes(raw.setup_help_mode) ? raw.setup_help_mode : 'off');
    return {
        mode: normMode,
        guidance_mode,
        setup_help_mode,
        required_solo_solves,
        guided_credit_mode,
        guided_credit_pct,
        on_solo_miss,
        safety_net_solo_attempts,
        max_attempts
    };
}

function getResolvedClassPresets() {
    const tp = selectedClassToolPolicy();
    const saved = (tp.assignment_presets && typeof tp.assignment_presets === 'object') ? tp.assignment_presets : {};
    const out = {};
    Object.entries(RECOMMENDED_ASSIGNMENT_PRESETS).forEach(([key, rec]) => {
        out[key] = normalizeAssignmentDefaults({ ...rec, ...(saved[key] || {}) });
    });
    if (!saved.guided_practice && tp.default_assignment_mode === 'scaffold') {
        out.guided_practice = normalizeAssignmentDefaults({
            ...out.guided_practice,
            setup_help_mode: tp.default_setup_help_mode || out.guided_practice.setup_help_mode,
            required_solo_solves: tp.default_guided_required_solo ?? out.guided_practice.required_solo_solves,
            guided_credit_mode: tp.default_guided_credit_mode || out.guided_practice.guided_credit_mode,
            guided_credit_pct: tp.default_guided_credit_pct ?? out.guided_practice.guided_credit_pct,
            on_solo_miss: tp.default_guided_on_solo_miss || out.guided_practice.on_solo_miss,
            safety_net_solo_attempts: tp.default_guided_safety_net === undefined ? out.guided_practice.safety_net_solo_attempts : tp.default_guided_safety_net,
            max_attempts: tp.default_guided_max_attempts === undefined ? out.guided_practice.max_attempts : tp.default_guided_max_attempts
        });
    }
    return out;
}

function getClassDefaultPresetKey() {
    const key = selectedClassToolPolicy().default_assignment_preset;
    return RECOMMENDED_ASSIGNMENT_PRESETS[key] ? key : 'guided_practice';
}

function getClassAssignmentDefaults() {
    const presets = getResolvedClassPresets();
    const defaultKey = getClassDefaultPresetKey();
    return presets[defaultKey] || presets.guided_practice;
}

function updateEditPresetsLink() {
    const link = document.getElementById('edit-presets-link');
    if (!link) return;
    const classId = document.getElementById('class-select')?.value;
    link.href = classId
        ? `/teacher?view=class-settings&class_id=${encodeURIComponent(classId)}`
        : '/teacher?view=class-settings';
}

function getAssignmentDefaultsFromUI() {
    return normalizeAssignmentDefaults(activeAssignmentDefaults);
}

function findMatchingPresetKey(defaults, presets) {
    const target = normalizeAssignmentDefaults(defaults);
    const keys = Object.keys(RECOMMENDED_ASSIGNMENT_PRESETS);
    for (const key of keys) {
        const candidate = normalizeAssignmentDefaults(presets[key]);
        if (candidate.mode !== target.mode || candidate.setup_help_mode !== target.setup_help_mode) continue;
        if (target.mode !== 'scaffold') return key;
        if (
            candidate.required_solo_solves === target.required_solo_solves &&
            candidate.guided_credit_mode === target.guided_credit_mode &&
            (target.guided_credit_mode !== 'percent' || candidate.guided_credit_pct === target.guided_credit_pct) &&
            candidate.on_solo_miss === target.on_solo_miss &&
            candidate.safety_net_solo_attempts === target.safety_net_solo_attempts &&
            candidate.max_attempts === target.max_attempts
        ) {
            return key;
        }
    }
    return null;
}

function setAssignmentDefaultsUI(defaults, presetKey = undefined) {
    const presets = getResolvedClassPresets();
    const resolved = normalizeAssignmentDefaults(defaults || getClassAssignmentDefaults());
    activeAssignmentDefaults = resolved;
    activePresetKey = presetKey !== undefined
        ? presetKey
        : findMatchingPresetKey(resolved, presets);
    syncAssignmentDefaultsVisibility();
}

function syncAssignmentDefaultsVisibility() {
    const isTest = document.getElementById('assessment-type')?.value === 'test';
    const panel = document.getElementById('assignment-progression-defaults');
    if (panel) panel.style.display = isTest ? 'none' : '';
    updateEditPresetsLink();

    const defaultKey = getClassDefaultPresetKey();
    Object.entries(RECOMMENDED_ASSIGNMENT_PRESETS).forEach(([key, meta]) => {
        const btn = document.getElementById(`preset-btn-${key}`);
        if (!btn) return;
        btn.classList.toggle('active', key === activePresetKey);
        btn.textContent = `${meta.label}${key === defaultKey ? ' ★' : ''}`;
    });

    const summaryEl = document.getElementById('active-preset-summary');
    if (summaryEl) {
        const eff = getAssignmentDefaultsFromUI();
        const ruleSummary = eff.mode === 'scaffold'
            ? summarizeBlockProgression({ ...eff, count: 1 }, false)
            : eff.mode === 'all_hints'
                ? 'Practice (Hints ON until solved for 100%)'
                : 'Practice (No Hints until solved for 100%)';
        const labelPrefix = activePresetKey && RECOMMENDED_ASSIGNMENT_PRESETS[activePresetKey]
            ? `Active preset (${RECOMMENDED_ASSIGNMENT_PRESETS[activePresetKey].label}):`
            : 'Active assignment defaults:';
        summaryEl.textContent = `${labelPrefix} ${ruleSummary}. Click ⚙ Customize on any block to override individual questions.`;
    }
}

function applyBuilderPreset(presetName) {
    const presets = getResolvedClassPresets();
    const key = RECOMMENDED_ASSIGNMENT_PRESETS[presetName] ? presetName : 'guided_practice';
    setAssignmentDefaultsUI(presets[key], key);
    applyDefaultBlockMode();
}
window.applyBuilderPreset = applyBuilderPreset;

function defaultBlockMode() {
    if (document.getElementById('assessment-type').value === 'test') return 'no_hints';
    return getAssignmentDefaultsFromUI().mode;
}

function defaultGuidanceMode() {
    const isTest = document.getElementById('assessment-type').value === 'test';
    return autoGuidanceForMode(defaultBlockMode(), isTest);
}

function defaultTestSubmissionMode() {
    return selectedClassToolPolicy().default_test_submission_mode || 'whole_question';
}

function defaultTestRevealAfterExhausted() {
    return Boolean(selectedClassToolPolicy().default_test_reveal_after_exhausted);
}

function resolveEffectiveBlock(block) {
    const isTest = document.getElementById('assessment-type')?.value === 'test';
    const defaults = isTest
        ? {
            mode: 'no_hints',
            guidance_mode: defaultGuidanceMode(),
            setup_help_mode: 'off',
            required_solo_solves: 1,
            guided_credit_mode: 'percent',
            guided_credit_pct: 50,
            on_solo_miss: 'auto_hints',
            safety_net_solo_attempts: null,
            max_attempts: null
        }
        : getAssignmentDefaultsFromUI();
    if (!block.is_custom) {
        return {
            ...block,
            mode: defaults.mode,
            guidance_mode: defaults.guidance_mode,
            setup_help_mode: isTest || defaults.mode === 'no_hints' ? 'off' : (defaults.setup_help_mode || 'off'),
            required_solo_solves: defaults.required_solo_solves,
            required_passes: defaults.required_solo_solves,
            required_clean_passes: defaults.required_solo_solves,
            guided_credit_mode: defaults.guided_credit_mode,
            guided_credit_pct: defaults.guided_credit_pct,
            on_solo_miss: defaults.on_solo_miss,
            safety_net_solo_attempts: defaults.safety_net_solo_attempts,
            max_attempts: defaults.max_attempts,
            test_submission_mode: block.testSubmissionModeIsDefault === false
                ? block.test_submission_mode
                : defaultTestSubmissionMode(),
            test_reveal_after_exhausted: block.testRevealIsDefault === false
                ? Boolean(block.test_reveal_after_exhausted)
                : defaultTestRevealAfterExhausted()
        };
    }
    const normMode = block.mode === 'mastery' ? 'scaffold' : (block.mode || defaults.mode);
    const solo = Math.min(50, Math.max(1, parseInt(block.required_solo_solves ?? block.required_passes ?? block.required_clean_passes, 10) || defaults.required_solo_solves));
    const setupHelp = isTest || normMode === 'no_hints'
        ? 'off'
        : (['off', 'after_miss', 'always'].includes(block.setup_help_mode) ? block.setup_help_mode : (defaults.setup_help_mode || 'off'));
    return {
        ...block,
        mode: normMode,
        guidance_mode: autoGuidanceForMode(normMode, isTest),
        setup_help_mode: setupHelp,
        required_solo_solves: solo,
        required_passes: solo,
        required_clean_passes: solo,
        guided_credit_mode: block.guided_credit_mode || (block.mode === 'mastery' ? 'equal_share' : defaults.guided_credit_mode),
        guided_credit_pct: Number.isFinite(Number(block.guided_credit_pct)) ? Number(block.guided_credit_pct) : defaults.guided_credit_pct,
        on_solo_miss: block.on_solo_miss || (block.mode === 'mastery' ? 'student_choice' : defaults.on_solo_miss),
        safety_net_solo_attempts: block.safety_net_solo_attempts === undefined
            ? (block.mode === 'mastery' ? null : defaults.safety_net_solo_attempts)
            : block.safety_net_solo_attempts,
        max_attempts: block.max_attempts === undefined ? defaults.max_attempts : block.max_attempts
    };
}

function summarizeBlockProgression(effective, isTest) {
    if (isTest) {
        const checkText = effective.test_submission_mode === 'step_by_step' ? 'Step-by-Step' : 'Whole Question';
        const revealText = effective.test_reveal_after_exhausted ? 'Reveal after tries' : 'Strict';
        return `${effective.count} Q · ${checkText} · ${revealText}`;
    }
    if (effective.mode === 'all_hints') {
        return `Practice (Hints ON) · Solve ${effective.count} to reach 100%`;
    }
    if (effective.mode === 'no_hints') {
        return `Practice (No Hints) · Solve ${effective.count} to reach 100%`;
    }
    const solo = effective.required_solo_solves || 1;
    const creditText = effective.guided_credit_mode === 'none'
        ? '0% guided'
        : effective.guided_credit_mode === 'equal_share'
            ? `1/${solo + 1} guided`
            : `${effective.guided_credit_pct ?? 50}% guided`;
    const missText = effective.on_solo_miss === 'student_choice' ? 'Student choice on miss' : 'Auto-hints on miss';
    const safetyText = effective.safety_net_solo_attempts
        ? `Safety net ${effective.safety_net_solo_attempts}`
        : 'Must solve solo';
    const capText = effective.max_attempts ? `Max ${effective.max_attempts} solo` : 'Unlimited tries';
    return `Guided → ${solo} Solo · ${creditText} · ${missText} · ${safetyText} · ${capText}`;
}

function applyDefaultBlockMode() {
    syncAssignmentDefaultsVisibility();
    const isTest = document.getElementById('assessment-type').value === 'test';
    const defaults = isTest ? null : getAssignmentDefaultsFromUI();
    const guidanceDefault = defaultGuidanceMode();
    const subModeDefault = defaultTestSubmissionMode();
    const revealDefault = defaultTestRevealAfterExhausted();
    assessmentBlocks.forEach(block => {
        if (!block.is_custom) {
            if (isTest) {
                block.mode = 'no_hints';
                block.guidance_mode = guidanceDefault;
                block.setup_help_mode = 'off';
            } else {
                block.mode = defaults.mode;
                block.guidance_mode = defaults.guidance_mode;
                block.setup_help_mode = defaults.setup_help_mode || 'off';
                block.required_solo_solves = defaults.required_solo_solves;
                block.required_passes = defaults.required_solo_solves;
                block.required_clean_passes = defaults.required_solo_solves;
                block.guided_credit_mode = defaults.guided_credit_mode;
                block.guided_credit_pct = defaults.guided_credit_pct;
                block.on_solo_miss = defaults.on_solo_miss;
                block.safety_net_solo_attempts = defaults.safety_net_solo_attempts;
                block.max_attempts = defaults.max_attempts;
            }
        }
        if (block.testSubmissionModeIsDefault !== false) {
            block.test_submission_mode = subModeDefault;
        }
        if (block.testRevealIsDefault !== false) {
            block.test_reveal_after_exhausted = revealDefault;
        }
    });
    renderBlocksList();
}

function markBlockCustomized(block) {
    if (block.is_custom) return;
    const eff = resolveEffectiveBlock(block);
    Object.assign(block, {
        mode: eff.mode,
        guidance_mode: eff.guidance_mode,
        setup_help_mode: eff.setup_help_mode || 'off',
        required_solo_solves: eff.required_solo_solves,
        required_passes: eff.required_solo_solves,
        required_clean_passes: eff.required_solo_solves,
        guided_credit_mode: eff.guided_credit_mode,
        guided_credit_pct: eff.guided_credit_pct,
        on_solo_miss: eff.on_solo_miss,
        safety_net_solo_attempts: eff.safety_net_solo_attempts,
        max_attempts: eff.max_attempts,
        is_custom: true,
        modeIsDefault: false,
        guidanceIsDefault: false
    });
}

function generateClientProblemSeed() {
    return Math.floor(Math.random() * 900000000) + 100000000;
}

function normalizeBlockVariationMode(mode) {
    return ['same_prompt_diff_numbers', 'same_prompt_same_numbers'].includes(mode)
        ? mode
        : 'random';
}

function addSkillBlock(skillId, title, difficulty = 'standard', isFrq = false, variationOptions = {}) {
    const isTest = document.getElementById('assessment-type').value === 'test';
    const defaults = isTest ? null : getAssignmentDefaultsFromUI();
    const vMode = normalizeBlockVariationMode(variationOptions?.variation_mode);
    const rawPromptSeed = Number(variationOptions?.problem_seed);
    const rawNumberSeed = Number(variationOptions?.number_seed);
    const pSeed = vMode === 'random'
        ? null
        : (Number.isInteger(rawPromptSeed) && rawPromptSeed > 0 ? rawPromptSeed : generateClientProblemSeed());
    const nSeed = vMode === 'same_prompt_same_numbers'
        ? (Number.isInteger(rawNumberSeed) && rawNumberSeed > 0 ? rawNumberSeed : pSeed)
        : null;
    assessmentBlocks.push({
        id: `blk_${Date.now()}_${Math.random().toString(36).substr(2, 4)}`,
        topic: skillId,
        title,
        count: 1,
        is_custom: false,
        mode: isTest ? 'no_hints' : defaults.mode,
        modeIsDefault: true,
        guidance_mode: defaultGuidanceMode(),
        guidanceIsDefault: true,
        setup_help_mode: defaults ? (defaults.setup_help_mode || 'off') : 'off',
        test_submission_mode: defaultTestSubmissionMode(),
        testSubmissionModeIsDefault: true,
        test_reveal_after_exhausted: defaultTestRevealAfterExhausted(),
        testRevealIsDefault: true,
        reading_difficulty: supportsAdvancedReading(skillId) && ['advanced', 'challenge'].includes(difficulty)
            ? difficulty
            : 'standard',
        variation_mode: vMode,
        problem_seed: pSeed,
        number_seed: nSeed,
        ...(isCustomQuestionTopic(skillId) ? {
            custom_question_type: variationOptions?.custom_question_type || null,
            has_variables: variationOptions?.has_variables ?? null
        } : {}),
        ...(isFrq ? { frq_retry_mode: 'revision' } : {}),
        required_solo_solves: defaults ? defaults.required_solo_solves : 1,
        required_passes: defaults ? defaults.required_solo_solves : defaultMasteryPasses(),
        required_clean_passes: defaults ? defaults.required_solo_solves : defaultMasteryPasses(),
        guided_credit_mode: defaults ? defaults.guided_credit_mode : 'percent',
        guided_credit_pct: defaults ? defaults.guided_credit_pct : 50,
        on_solo_miss: defaults ? defaults.on_solo_miss : 'auto_hints',
        safety_net_solo_attempts: defaults ? defaults.safety_net_solo_attempts : 2,
        max_attempts: defaults ? defaults.max_attempts : null,
        max_step_attempts: null,
        allow_frq_conclusion: false
    });
    renderBlocksList();
}

function getTotalQuestionCount() {
    const isTest = document.getElementById('assessment-type')?.value === 'test';
    return assessmentBlocks.reduce((total, block) => {
        const eff = resolveEffectiveBlock(block);
        if (!isTest && eff.mode === 'scaffold') return total + 1;
        return total + (parseInt(block.count, 10) || 1);
    }, 0);
}

function renderBlocksList() {
    const container = document.getElementById('builder-blocks-list');
    container.replaceChildren();
    document.getElementById('total-block-questions').textContent = String(getTotalQuestionCount());
    document.getElementById('total-block-count').textContent = String(assessmentBlocks.length);

    if (!assessmentBlocks.length) {
        const empty = document.createElement('div');
        empty.className = 'blocks-empty';
        empty.textContent = '👈 Choose a problem style on the left to start building your assignment.';
        container.appendChild(empty);
        return;
    }

    const isTest = document.getElementById('assessment-type').value === 'test';

    assessmentBlocks.forEach((block, index) => {
        const eff = resolveEffectiveBlock(block);
        const isExpanded = expandedBlockIds.has(block.id);

        const card = document.createElement('article');
        card.className = 'problem-block';

        const header = document.createElement('div');
        header.className = 'problem-block-header';

        const isCustomQ = isCustomQuestionTopic(block.topic);
        const bankQ = isCustomQ ? customQuestionsBank.find(q => `custom_${q.id}` === block.topic) : null;
        const customType = isCustomQ ? (block.custom_question_type || bankQ?.question_type || null) : null;
        const hasCustomVars = isCustomQ
            ? (block.has_variables !== undefined && block.has_variables !== null
                ? Boolean(block.has_variables)
                : (bankQ ? Boolean(window.CustomQuestionBank?.hasDynamicVariables(bankQ)) : true))
            : true;
        const isBlockFrq = String(block.topic || '').startsWith('frq_') || customType === 'free_response';

        const title = document.createElement('button');
        title.type = 'button';
        title.className = 'problem-block-title block-preview-trigger';
        title.textContent = block.title;
        title.title = 'Click to preview this question type and its variants';
        title.addEventListener('click', () => openSkillPreviewModal(block.topic, {
            difficulty: block.reading_difficulty || 'standard',
            isFrq: isBlockFrq,
            notation: block.notation_style || '',
            blockId: block.id
        }));

        const skill = ASSESSABLE_SKILLS.find(item =>
            item.id === (block.topic === 'eda_graphs' ? 'eda_graph_compare' : block.topic));

        const levelBadge = document.createElement('span');
        if (isCustomQ) {
            const cLabel = window.CustomQuestionBank?.typeLabel(customType) || 'Question';
            const cClass = window.CustomQuestionBank?.typeBadgeClass(customType) || 'cq-badge-numeric';
            levelBadge.className = `cq-badge ${cClass}`;
            levelBadge.textContent = `Custom · ${cLabel}`;
        } else if (supportsAdvancedReading(block.topic)) {
            const diff = block.reading_difficulty === 'challenge'
                ? 'challenge'
                : (block.reading_difficulty === 'advanced' ? 'advanced' : 'standard');
            const levelClass = diff === 'challenge' ? ' level-3' : (diff === 'advanced' ? ' level-2' : ' level-1');
            const levelName = diff === 'challenge' ? 'Challenge' : (diff === 'advanced' ? 'Apply' : 'Compute');
            levelBadge.className = `level-pill${levelClass}`;
            const frq = block.topic.startsWith('frq_') ? 'FRQ ' : '';
            levelBadge.textContent = `${frq}${levelName}`;
        }

        const notation = skill ? document.createElement('span') : null;
        if (notation) {
            notation.className = 'math-pill';
            notation.textContent = `\\(${skill.notation}\\)`;
        }

        const modeBadge = document.createElement('span');
        const modeLabels = {
            scaffold: ['mode-badge-scaffold', 'Guided → Independent'],
            no_hints: ['mode-badge-test', isTest ? 'Assessment' : 'Practice (No Hints)'],
            all_hints: ['', 'Practice (Hints ON)']
        };
        const [modeClass, modeText] = modeLabels[eff.mode] || modeLabels.scaffold;
        modeBadge.className = `mode-badge ${block.is_custom ? 'mode-badge-custom' : modeClass}`;
        modeBadge.textContent = block.is_custom ? `Custom · ${modeText}` : modeText;

        const actions = document.createElement('div');
        actions.className = 'block-actions';

        const customizeBtn = document.createElement('button');
        customizeBtn.type = 'button';
        customizeBtn.className = `btn-subtle block-customize-btn${isExpanded ? ' is-open' : ''}${block.is_custom ? ' is-custom' : ''}`;
        customizeBtn.textContent = isExpanded ? '⚙ Done' : '⚙ Customize';
        customizeBtn.title = 'Customize mode, progression, or step settings just for this problem block';
        customizeBtn.setAttribute('aria-expanded', String(isExpanded));
        customizeBtn.addEventListener('click', () => {
            if (expandedBlockIds.has(block.id)) expandedBlockIds.delete(block.id);
            else expandedBlockIds.add(block.id);
            renderBlocksList();
        });
        actions.appendChild(customizeBtn);

        [
            { label: '▲', title: 'Move Up', direction: -1, disabled: index === 0 },
            { label: '▼', title: 'Move Down', direction: 1, disabled: index === assessmentBlocks.length - 1 }
        ].forEach(control => {
            const button = document.createElement('button');
            button.type = 'button';
            button.className = 'btn-subtle';
            button.textContent = control.label;
            button.title = control.title;
            button.disabled = control.disabled;
            button.addEventListener('click', () => moveBlock(index, control.direction));
            actions.appendChild(button);
        });

        const duplicate = document.createElement('button');
        duplicate.type = 'button';
        duplicate.className = 'btn-subtle';
        duplicate.textContent = '📋';
        duplicate.title = 'Duplicate Block';
        duplicate.addEventListener('click', () => duplicateBlock(block.id));
        actions.appendChild(duplicate);

        const remove = document.createElement('button');
        remove.type = 'button';
        remove.className = 'btn-subtle';
        remove.textContent = '✕';
        remove.title = 'Remove block';
        remove.addEventListener('click', () => removeBlock(block.id));
        actions.appendChild(remove);

        header.append(title);
        if (isCustomQ || supportsAdvancedReading(block.topic)) header.appendChild(levelBadge);
        if (notation) header.appendChild(notation);
        header.append(modeBadge, actions);

        // Compact 1-line summary row (always clean & scannable!)
        const summaryRow = document.createElement('div');
        summaryRow.className = 'block-summary-row';
        if (isTest || eff.mode !== 'scaffold') {
            const quickCountLabel = document.createElement('label');
            quickCountLabel.style.cssText = 'display:inline-flex;align-items:center;gap:5px;font-weight:600;color:#334155;';
            quickCountLabel.textContent = 'Questions: ';
            const quickCount = document.createElement('input');
            quickCount.id = `count-block-${block.id}`;
            quickCount.type = 'number';
            quickCount.min = '1';
            quickCount.max = '50';
            quickCount.value = String(block.count);
            quickCount.style.cssText = 'width:54px;text-align:center;padding:3px 6px;border:1px solid #cbd5e1;border-radius:5px;';
            quickCount.addEventListener('input', () => updateBlockCount(block.id, quickCount.value));
            quickCountLabel.appendChild(quickCount);
            summaryRow.appendChild(quickCountLabel);
        }
        const summaryPill = document.createElement('span');
        summaryPill.className = 'block-summary-pill';
        summaryPill.textContent = summarizeBlockProgression(eff, isTest);
        summaryRow.appendChild(summaryPill);

        if (!isTest && eff.mode !== 'no_hints' && eff.setup_help_mode && eff.setup_help_mode !== 'off') {
            const setupPill = document.createElement('span');
            setupPill.className = 'block-summary-pill';
            setupPill.textContent = eff.setup_help_mode === 'always'
                ? '☀️ Show Setup: Always'
                : '☀️ Show Setup: After 1st Miss';
            summaryRow.appendChild(setupPill);
        }

        if (block.allow_frq_conclusion) {
            const frqPill = document.createElement('span');
            frqPill.className = 'block-summary-pill';
            frqPill.textContent = '✍️ Guided FRQ Conclusion';
            summaryRow.appendChild(frqPill);
        }

        const blockVarMode = normalizeBlockVariationMode(block.variation_mode);
        if (blockVarMode === 'same_prompt_diff_numbers' || blockVarMode === 'same_prompt_same_numbers') {
            const varPill = document.createElement('span');
            varPill.className = 'block-summary-pill';
            varPill.textContent = blockVarMode === 'same_prompt_same_numbers'
                ? '📌 Same Prompt & Numbers'
                : '🎯 Same Prompt · Diff Numbers';
            summaryRow.appendChild(varPill);
        }

        card.append(header, summaryRow);

        // Collapsible per-problem Customize drawer
        if (isExpanded) {
            const drawer = document.createElement('div');
            drawer.className = 'block-custom-drawer';

            const drawerHeader = document.createElement('div');
            drawerHeader.className = 'block-custom-drawer-header';
            const statusText = document.createElement('span');
            statusText.innerHTML = block.is_custom
                ? '<strong>Custom settings active</strong> — this block overrides assignment defaults.'
                : 'Inheriting <strong>Assignment Defaults</strong>. Change any setting below to customize just this block.';
            drawerHeader.appendChild(statusText);

            if (block.is_custom) {
                const resetBtn = document.createElement('button');
                resetBtn.type = 'button';
                resetBtn.className = 'btn-subtle';
                resetBtn.style.fontSize = '0.78rem';
                resetBtn.textContent = '↺ Reset to Assignment Defaults';
                resetBtn.addEventListener('click', () => {
                    block.is_custom = false;
                    block.modeIsDefault = true;
                    block.guidanceIsDefault = true;
                    applyDefaultBlockMode();
                });
                drawerHeader.appendChild(resetBtn);
            }
            drawer.appendChild(drawerHeader);

            const controls = document.createElement('div');
            controls.className = 'problem-block-controls';

            if (!isTest) {
                const modeLabel = document.createElement('label');
                modeLabel.textContent = 'Mode: ';
                const mode = document.createElement('select');
                mode.id = `mode-block-${block.id}`;
                [
                    ['scaffold', '🎓 Guided → Independent'],
                    ['all_hints', '✏️ Practice (Hints ON until solved)'],
                    ['no_hints', '📝 Practice (No Hints until solved)']
                ].forEach(([value, label]) => {
                    const option = document.createElement('option');
                    option.value = value;
                    option.textContent = label;
                    option.selected = eff.mode === value;
                    mode.appendChild(option);
                });
                mode.addEventListener('change', () => updateBlockMode(block.id, mode.value));
                modeLabel.appendChild(mode);
                controls.appendChild(modeLabel);

                if (eff.mode !== 'no_hints') {
                    const setupLabel = document.createElement('label');
                    setupLabel.textContent = '☀️ Show Setup: ';
                    setupLabel.title = 'Plugged-in formula scaffolding inside Komorebi (never shown on Hints-OFF or Assessments)';
                    const setupSelect = document.createElement('select');
                    setupSelect.id = `setup-help-${block.id}`;
                    [
                        ['off', 'Off'],
                        ['after_miss', 'After 1st Miss'],
                        ['always', 'Always Available']
                    ].forEach(([val, txt]) => setupSelect.add(new Option(txt, val)));
                    setupSelect.value = eff.setup_help_mode || 'off';
                    setupSelect.addEventListener('change', () => {
                        markBlockCustomized(block);
                        block.setup_help_mode = setupSelect.value;
                        renderBlocksList();
                    });
                    setupLabel.appendChild(setupSelect);
                    controls.appendChild(setupLabel);
                }
            }

            const stepAttemptsLabel = document.createElement('label');
            stepAttemptsLabel.textContent = 'Max Tries/Step: ';
            const stepAttemptsInput = document.createElement('input');
            stepAttemptsInput.type = 'number';
            stepAttemptsInput.id = `max-step-attempts-${block.id}`;
            stepAttemptsInput.min = '1';
            stepAttemptsInput.max = '5';
            stepAttemptsInput.step = '1';
            stepAttemptsInput.value = String(block.max_step_attempts || '');
            stepAttemptsInput.placeholder = 'Auto';
            stepAttemptsInput.addEventListener('input', () =>
                updateBlockStepAttempts(block.id, stepAttemptsInput.value)
            );
            stepAttemptsInput.addEventListener('change', () => {
                updateBlockStepAttempts(block.id, stepAttemptsInput.value);
                if (String(stepAttemptsInput.value || '').trim() !== '') {
                    maybeShowCreditLimitWarning('max_step_attempts');
                }
            });
            stepAttemptsLabel.appendChild(stepAttemptsInput);
            controls.appendChild(stepAttemptsLabel);

            if (isTest) {
                const checkModeLabel = document.createElement('label');
                checkModeLabel.textContent = 'Check Mode: ';
                const checkMode = document.createElement('select');
                checkMode.id = `test-sub-mode-${block.id}`;
                checkMode.add(new Option('Whole Question', 'whole_question'));
                checkMode.add(new Option('Step-by-Step', 'step_by_step'));
                checkMode.value = eff.test_submission_mode || defaultTestSubmissionMode();
                checkMode.addEventListener('change', () => {
                    block.test_submission_mode = checkMode.value;
                    block.testSubmissionModeIsDefault = false;
                    renderBlocksList();
                });
                checkModeLabel.appendChild(checkMode);

                const revealLabel = document.createElement('label');
                revealLabel.textContent = 'After Tries Exhausted: ';
                const revealSelect = document.createElement('select');
                revealSelect.id = `test-reveal-exhausted-${block.id}`;
                revealSelect.add(new Option('Strict (No Reveal)', 'false'));
                revealSelect.add(new Option('Reveal Step Answer', 'true'));
                revealSelect.value = (eff.test_reveal_after_exhausted ?? defaultTestRevealAfterExhausted()) ? 'true' : 'false';
                revealSelect.addEventListener('change', () => {
                    block.test_reveal_after_exhausted = revealSelect.value === 'true';
                    block.testRevealIsDefault = false;
                    renderBlocksList();
                });
                revealLabel.appendChild(revealSelect);
                controls.append(checkModeLabel, revealLabel);
            }

            if (isBlockFrq) {
                const retryLabel = document.createElement('label');
                retryLabel.textContent = 'FRQ Grading Policy: ';
                const retry = document.createElement('select');
                retry.add(new Option('🔄 Revision Loop (Revise Missed Parts)', 'revision'));
                retry.add(new Option('📝 One-Shot Exam Mode', 'one_shot'));
                retry.value = block.frq_retry_mode || 'revision';
                retry.addEventListener('change', () => { block.frq_retry_mode = retry.value; });
                retryLabel.appendChild(retry);
                controls.appendChild(retryLabel);
            }
            if (block.topic.startsWith('ht_') || block.topic === 'reg_slope_test' ||
                block.topic.startsWith('chi_') || block.topic.startsWith('drill_conclusion_')) {
                const frqLabel = document.createElement('label');
                const frq = document.createElement('input');
                frq.type = 'checkbox';
                frq.checked = Boolean(block.allow_frq_conclusion);
                frq.addEventListener('change', () => {
                    block.allow_frq_conclusion = frq.checked;
                    renderBlocksList();
                });
                frqLabel.append(frq, ' ✍️ Guided FRQ Conclusion (Free-Response)');
                controls.appendChild(frqLabel);
            }
            if (block.topic.startsWith('reg_')) {
                const notationLabel = document.createElement('label');
                notationLabel.textContent = 'LSRL Notation: ';
                const notation = document.createElement('select');
                [
                    ['', 'Use class default'],
                    ['ab', 'ŷ = a + bx (AP standard)'],
                    ['b0b1', 'ŷ = b₀ + b₁x (Collegiate standard)']
                ].forEach(([value, label]) => {
                    notation.add(new Option(label, value));
                });
                notation.value = block.notation_style || '';
                notation.addEventListener('change', () => { block.notation_style = notation.value; });
                notationLabel.appendChild(notation);
                controls.appendChild(notationLabel);
            }

            if (!isCustomQ || hasCustomVars) {
                const varLabel = document.createElement('label');
                varLabel.textContent = 'Student Variation: ';
                const varSelect = document.createElement('select');
                varSelect.id = `variation-mode-${block.id}`;
                [
                    ['random', '🎲 Different Prompt & Numbers (Default)'],
                    ['same_prompt_diff_numbers', '🎯 Same Prompt, Different Numbers'],
                    ['same_prompt_same_numbers', '📌 Same Prompt & Same Numbers']
                ].forEach(([value, label]) => {
                    varSelect.add(new Option(label, value));
                });
                varSelect.value = normalizeBlockVariationMode(block.variation_mode);
                varSelect.addEventListener('change', () => {
                    const nextMode = normalizeBlockVariationMode(varSelect.value);
                    block.variation_mode = nextMode;
                    if (nextMode !== 'random' && !block.problem_seed) {
                        block.problem_seed = generateClientProblemSeed();
                    }
                    if (nextMode === 'same_prompt_same_numbers' && !block.number_seed) {
                        block.number_seed = block.problem_seed;
                    }
                    if (nextMode === 'random') {
                        block.problem_seed = null;
                        block.number_seed = null;
                    }
                    renderBlocksList();
                });
                varLabel.appendChild(varSelect);
                controls.appendChild(varLabel);
                if (normalizeBlockVariationMode(block.variation_mode) !== 'random') {
                    const pickPromptBtn = document.createElement('button');
                    pickPromptBtn.type = 'button';
                    pickPromptBtn.className = 'btn-subtle';
                    pickPromptBtn.textContent = '👁 Pick / View Prompt';
                    pickPromptBtn.addEventListener('click', () => openSkillPreviewModal(block.topic, {
                        difficulty: block.reading_difficulty || 'standard',
                        isFrq: isBlockFrq,
                        notation: block.notation_style || '',
                        blockId: block.id
                    }));
                    controls.appendChild(pickPromptBtn);
                }
            }

            drawer.appendChild(controls);

            // Guided -> Independent progression controls inside drawer
            if (!isTest && eff.mode === 'scaffold') {
                const guidedRow = document.createElement('div');
                guidedRow.className = 'problem-block-controls';

                const soloLabel = document.createElement('label');
                soloLabel.textContent = 'Solo Solves (X): ';
                const soloInput = document.createElement('input');
                soloInput.type = 'number';
                soloInput.id = `required-passes-${block.id}`;
                soloInput.min = '1';
                soloInput.max = '50';
                soloInput.step = '1';
                soloInput.value = String(eff.required_solo_solves || 1);
                soloInput.addEventListener('change', () => {
                    markBlockCustomized(block);
                    updateBlockCleanPasses(block.id, soloInput.value);
                    renderBlocksList();
                });
                soloLabel.appendChild(soloInput);

                const creditLabel = document.createElement('label');
                creditLabel.textContent = 'Guided Credit: ';
                const creditSelect = document.createElement('select');
                [
                    ['percent', 'Custom %'],
                    ['equal_share', 'Equal Share (1/(X+1))'],
                    ['none', '0% (Solo only)']
                ].forEach(([val, txt]) => creditSelect.add(new Option(txt, val)));
                creditSelect.value = eff.guided_credit_mode || 'percent';
                creditSelect.addEventListener('change', () => {
                    markBlockCustomized(block);
                    block.guided_credit_mode = creditSelect.value;
                    renderBlocksList();
                });
                creditLabel.appendChild(creditSelect);
                if ((eff.guided_credit_mode || 'percent') === 'percent') {
                    const pctInput = document.createElement('input');
                    pctInput.type = 'number';
                    pctInput.min = '0';
                    pctInput.max = '100';
                    pctInput.step = '5';
                    pctInput.value = String(eff.guided_credit_pct ?? 50);
                    pctInput.addEventListener('change', () => {
                        markBlockCustomized(block);
                        const parsed = parseInt(pctInput.value, 10);
                        block.guided_credit_pct = Number.isInteger(parsed) ? Math.min(100, Math.max(0, parsed)) : 50;
                        renderBlocksList();
                    });
                    creditLabel.appendChild(pctInput);
                }

                const missLabel = document.createElement('label');
                missLabel.textContent = 'On Solo Miss: ';
                const missSelect = document.createElement('select');
                missSelect.add(new Option('Auto-Hints ON', 'auto_hints'));
                missSelect.add(new Option('Student Chooses', 'student_choice'));
                missSelect.value = eff.on_solo_miss || 'auto_hints';
                missSelect.addEventListener('change', () => {
                    markBlockCustomized(block);
                    block.on_solo_miss = missSelect.value;
                    renderBlocksList();
                });
                missLabel.appendChild(missSelect);

                const safetyLabel = document.createElement('label');
                safetyLabel.textContent = 'Safety Net: ';
                const safetyInput = document.createElement('input');
                safetyInput.type = 'number';
                safetyInput.className = 'wide-num';
                safetyInput.id = `safety-net-${block.id}`;
                safetyInput.min = '1';
                safetyInput.max = '50';
                safetyInput.step = '1';
                safetyInput.placeholder = 'Off (must solve)';
                safetyInput.title = 'Leave blank to require X solo solves, or enter how many solo attempts grant 100%';
                safetyInput.value = eff.safety_net_solo_attempts === null || eff.safety_net_solo_attempts === undefined
                    ? ''
                    : String(eff.safety_net_solo_attempts);
                safetyInput.addEventListener('change', () => {
                    markBlockCustomized(block);
                    updateBlockSafetyNet(block.id, safetyInput.value);
                    renderBlocksList();
                });
                safetyLabel.appendChild(safetyInput);

                const maxLabel = document.createElement('label');
                maxLabel.textContent = 'Max Solo Attempts: ';
                const maxInput = document.createElement('input');
                maxInput.type = 'number';
                maxInput.className = 'wide-num';
                maxInput.id = `max-attempts-${block.id}`;
                maxInput.min = '1';
                maxInput.max = '100';
                maxInput.step = '1';
                maxInput.placeholder = 'Unlimited';
                maxInput.value = eff.max_attempts ? String(eff.max_attempts) : '';
                maxInput.addEventListener('change', () => {
                    markBlockCustomized(block);
                    updateBlockMaxAttempts(block.id, maxInput.value);
                    renderBlocksList();
                    if (String(maxInput.value || '').trim() !== '') {
                        maybeShowCreditLimitWarning('max_attempts');
                    }
                });
                maxLabel.appendChild(maxInput);

                guidedRow.append(soloLabel, creditLabel, missLabel, safetyLabel, maxLabel);
                drawer.appendChild(guidedRow);
            }

            card.appendChild(drawer);
        }

        container.appendChild(card);
    });
    triggerKaTeX(container);
}

function updateBlockCleanPasses(blockId, value) {
    const block = assessmentBlocks.find(item => item.id === blockId);
    const parsed = parseInt(value, 10);
    if (block && Number.isInteger(parsed)) {
        const clamped = Math.min(50, Math.max(1, parsed));
        block.required_solo_solves = clamped;
        block.required_clean_passes = clamped;
        block.required_passes = clamped;
    }
}

function updateBlockSafetyNet(blockId, value) {
    const block = assessmentBlocks.find(item => item.id === blockId);
    if (!block) return;
    if (!String(value ?? '').trim()) {
        block.safety_net_solo_attempts = null;
        return;
    }
    const parsed = parseInt(value, 10);
    if (Number.isInteger(parsed)) {
        block.safety_net_solo_attempts = Math.min(50, Math.max(1, parsed));
    }
}

function updateBlockMaxAttempts(blockId, value) {
    const block = assessmentBlocks.find(item => item.id === blockId);
    if (!block) return;
    if (!String(value ?? '').trim()) {
        block.max_attempts = null;
        return;
    }
    const parsed = parseInt(value, 10);
    if (Number.isInteger(parsed)) {
        block.max_attempts = Math.min(100, Math.max(1, parsed));
    }
}

function updateBlockStepAttempts(blockId, value) {
    const block = assessmentBlocks.find(item => item.id === blockId);
    if (!block) return;
    if (!value.trim()) {
        block.max_step_attempts = null;
        return;
    }
    const parsed = Number(value);
    if (!Number.isInteger(parsed)) return;
    block.max_step_attempts = Math.min(5, Math.max(1, parsed));
    const blockInput = document.getElementById(`max-step-attempts-${blockId}`);
    if (blockInput && parsed !== block.max_step_attempts) {
        blockInput.value = String(block.max_step_attempts);
    }
}

function updateBlockCount(blockId, value) {
    const block = assessmentBlocks.find(item => item.id === blockId);
    const parsed = parseInt(value, 10);
    if (!block || !Number.isInteger(parsed)) return;
    block.count = Math.min(50, Math.max(1, parsed));
    const input = document.getElementById(`count-block-${blockId}`);
    if (input && parsed !== block.count) input.value = String(block.count);
    updateBlockTotals();
}

function updateBlockMode(blockId, newMode) {
    const block = assessmentBlocks.find(item => item.id === blockId);
    if (!block || !['no_hints', 'all_hints', 'scaffold', 'mastery'].includes(newMode)) return;
    markBlockCustomized(block);
    block.mode = newMode === 'mastery' ? 'scaffold' : newMode;
    block.guidance_mode = autoGuidanceForMode(block.mode, false);
    block.modeIsDefault = false;
    renderBlocksList();
}

function updateBlockTotals() {
    document.getElementById('total-block-questions').textContent = String(getTotalQuestionCount());
    document.getElementById('total-block-count').textContent = String(assessmentBlocks.length);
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

function duplicateBlock(blockId) {
    const index = assessmentBlocks.findIndex(block => block.id === blockId);
    if (index === -1) return;
    const target = assessmentBlocks[index];
    const duplicate = {
        ...target,
        id: `blk_${Date.now()}_${Math.random().toString(36).substr(2, 4)}`
    };
    assessmentBlocks.splice(index + 1, 0, duplicate);
    renderBlocksList();
}

async function handleSession(session) {
    currentSession = session;
    currentUser = session?.user || null;
    if (!currentUser) {
        window.location.replace('/');
        return;
    }

    const { data, error } = await supabaseClient
        .from('profiles')
        .select('role')
        .eq('id', currentUser.id)
        .single();
    if (error || !data || data.role !== 'teacher') {
        window.showToast?.('🔒 Access Restricted: Teacher approval is required to view this area.', { type: 'error' });
        setTimeout(() => window.location.replace('/practice'), 900);
        return;
    }

    await loadTeacherClasses();
    await loadCustomQuestionsBank();
}

async function loadTeacherClasses() {
    const select = document.getElementById('class-select');
    select.replaceChildren(new Option('Loading classes...', ''));
    const response = await fetch(`/api/teacher/classes/${encodeURIComponent(currentUser.id)}`, {
        headers: getAuthHeaders()
    });
    if (!response.ok) throw new Error(`Could not load teacher classes (${response.status}).`);
    currentClasses = await response.json();
    select.replaceChildren(new Option('Select a class...', ''));
    currentClasses.forEach(item => select.add(new Option(item.name, item.id)));
    const requestedClass = new URLSearchParams(window.location.search).get('class_id');
    if (requestedClass && currentClasses.some(item => String(item.id) === requestedClass)) {
        select.value = requestedClass;
    } else if (currentClasses.length === 1) {
        select.value = currentClasses[0].id;
    }
    setPolicyFromSelectedClass();
    setAssignmentDefaultsUI(getClassAssignmentDefaults(), getClassDefaultPresetKey());
    if (!currentClasses.length) showBuilderError('Create a class from the teacher dashboard before publishing an assessment.');
    else if (select.value) await loadClassAssessments();
}

async function loadClassAssessments() {
    const classId = document.getElementById('class-select').value;
    if (!classId) return;
    const response = await fetch(`/api/teacher/assessments/${encodeURIComponent(classId)}?include_archived=true`, {
        headers: getAuthHeaders()
    });
    if (!response.ok) throw new Error(`Could not load class assessments (${response.status}).`);
    currentAssessments = await response.json();
    const parentSelect = document.getElementById('parent-exam-select');
    parentSelect.replaceChildren(new Option('Select a test...', ''));
    currentAssessments.filter(item => item.type === 'test').forEach(item => {
        parentSelect.add(new Option(`${item.title}${item.is_active === false ? ' (archived)' : ''}`, item.id));
    });
}

async function publishAssessment() {
    clearBuilderError();
    if (editId && !editingAssessment) return showBuilderError('The assessment could not be loaded for editing.');
    const classId = document.getElementById('class-select').value;
    const title = document.getElementById('assessment-title').value.trim();
    const type = document.getElementById('assessment-type').value;
    if (!classId) return showBuilderError('Select a class before publishing.');
    if (!title) return showBuilderError('Enter a title before publishing.');
    if (assessmentBlocks.length === 0) {
        return showBuilderError('Add at least one problem block before publishing.');
    }
    const parentId = type === 'test_correction'
        ? document.getElementById('parent-exam-select').value
        : null;
    if (type === 'test_correction' && !parentId) {
        return showBuilderError('Select the exam these corrections are for.');
    }
    const recoveryInput = document.getElementById('recovery-pct');
    const correctionPolicy = document.getElementById('correction-policy-select').value;
    let recoveryPct = Number(recoveryInput.value);
    if (!recoveryInput.value.trim() || !Number.isFinite(recoveryPct) || recoveryPct < 0 || recoveryPct > 100) {
        if (type === 'test_correction' && correctionPolicy === 'partial_recovery') {
            return showBuilderError('Enter a recovery percentage from 0 to 100.');
        }
        recoveryPct = 50;
    }
    let timeLimitMinutes = null;
    if (type === 'test') {
        const rawLimit = (document.getElementById('test-time-limit').value || '').trim();
        if (rawLimit !== '') {
            const parsedLimit = Number(rawLimit);
            if (!Number.isInteger(parsedLimit) || parsedLimit < 1 || parsedLimit > 480) {
                return showBuilderError('Time limit must be a whole number of minutes between 1 and 480 (or left blank for untimed).');
            }
            timeLimitMinutes = parsedLimit;
        }
    }
    const assignmentDefaults = type === 'test' ? null : getAssignmentDefaultsFromUI();
    const config = {
        ...(editingAssessment?.config || {}),
        access_code: type === 'test' ? document.getElementById('test-access-code').value.trim() || null : null,
        ...(type === 'test' ? {
            tab_leave_action: document.getElementById('test-tab-leave-action').value || 'log_only',
            disable_prompt_copy: document.getElementById('test-disable-prompt-copy').checked,
            results_release_mode: document.getElementById('test-results-release-mode')?.value === 'full_review' ? 'full_review' : 'hidden'
        } : {}),
        time_limit_minutes: type === 'test' ? timeLimitMinutes : null,
        ...(assignmentDefaults ? { assignment_defaults: assignmentDefaults } : {}),
        ...(type === 'test_correction' ? {
            corrections_scope: document.getElementById('corrections-scope-select').value,
            correction_policy: correctionPolicy,
            recovery_pct: recoveryPct
        } : {}),
        tool_policy: Object.fromEntries([...document.querySelectorAll('#assessment-tool-policy input')]
            .map(input => [input.dataset.tool, input.checked])),
        blocks: assessmentBlocks.map(block => {
            const eff = resolveEffectiveBlock(block);
            const {
                modeIsDefault, guidanceIsDefault, testSubmissionModeIsDefault, testRevealIsDefault,
                ...cleanBlock
            } = block;
            const parsedMax = eff.max_attempts === null || eff.max_attempts === undefined || eff.max_attempts === ''
                ? null
                : parseInt(eff.max_attempts, 10);
            const safeMaxAttempts = Number.isInteger(parsedMax) && parsedMax >= 1 ? Math.min(100, parsedMax) : null;
            const solo = Math.min(50, Math.max(1, parseInt(eff.required_solo_solves ?? eff.required_passes, 10) || 1));
            const vMode = normalizeBlockVariationMode(block.variation_mode);
            const rawPSeed = Number(block.problem_seed);
            const pSeed = vMode === 'random'
                ? null
                : (Number.isInteger(rawPSeed) && rawPSeed > 0 ? rawPSeed : generateClientProblemSeed());
            const rawNSeed = Number(block.number_seed);
            const nSeed = vMode === 'same_prompt_same_numbers'
                ? (Number.isInteger(rawNSeed) && rawNSeed > 0 ? rawNSeed : pSeed)
                : null;
            return {
                ...cleanBlock,
                id: block.id,
                topic: block.topic,
                title: block.title,
                count: eff.mode === 'scaffold' && type !== 'test' ? 1 : (parseInt(block.count, 10) || 1),
                mode: eff.mode,
                is_custom: Boolean(block.is_custom),
                reading_difficulty: block.reading_difficulty || 'standard',
                variation_mode: vMode,
                problem_seed: pSeed,
                number_seed: nSeed,
                guidance_mode: eff.guidance_mode || defaultGuidanceMode(),
                setup_help_mode: type === 'test' || eff.mode === 'no_hints' ? 'off' : (eff.setup_help_mode || 'off'),
                ...(type === 'test' ? {
                    test_submission_mode: eff.test_submission_mode || defaultTestSubmissionMode(),
                    test_reveal_after_exhausted: Boolean(eff.test_reveal_after_exhausted ?? defaultTestRevealAfterExhausted())
                } : {
                    required_solo_solves: solo,
                    required_passes: solo,
                    required_clean_passes: solo,
                    guided_credit_mode: eff.guided_credit_mode || 'percent',
                    guided_credit_pct: Number.isFinite(Number(eff.guided_credit_pct)) ? Math.min(100, Math.max(0, Number(eff.guided_credit_pct))) : 50,
                    on_solo_miss: eff.on_solo_miss || 'auto_hints',
                    safety_net_solo_attempts: eff.safety_net_solo_attempts === null || eff.safety_net_solo_attempts === undefined
                        ? null
                        : Math.min(50, Math.max(1, parseInt(eff.safety_net_solo_attempts, 10) || 2)),
                    max_attempts: safeMaxAttempts
                }),
                ...(block.topic.startsWith('reg_') && block.notation_style ? { notation_style: block.notation_style } : {}),
                max_step_attempts: Number.isInteger(block.max_step_attempts) &&
                    block.max_step_attempts >= 1 && block.max_step_attempts <= 5
                    ? block.max_step_attempts
                    : null
            };
        }),
        total_count: getTotalQuestionCount()
    };
    config.questions = config.blocks.flatMap(block =>
        Array.from({ length: block.count }, (_unused, index) => ({
            topic: block.topic,
            reading_difficulty: block.reading_difficulty,
            variation_mode: block.variation_mode,
            problem_seed: block.problem_seed,
            number_seed: block.number_seed,
            guidance_mode: block.guidance_mode,
            setup_help_mode: block.setup_help_mode || 'off',
            ...(type === 'test' ? {
                test_submission_mode: block.test_submission_mode,
                test_reveal_after_exhausted: block.test_reveal_after_exhausted
            } : {}),
            qInBlock: index,
            allow_hints: type === 'test_correction' || (type !== 'test' &&
                (block.mode === 'all_hints' || (['scaffold', 'mastery'].includes(block.mode) && index === 0))),
            allow_frq_conclusion: Boolean(block.allow_frq_conclusion),
            frq_retry_mode: block.frq_retry_mode || (block.topic.startsWith('frq_') || block.custom_question_type === 'free_response' ? 'revision' : null)
        }))
    );
    const publishButton = document.getElementById('publish-assessment-btn');
    publishButton.disabled = true;
    try {
        let submissionAction = null;
        if (editId && editingAssessment.submission_count > 0) {
            submissionAction = await chooseSubmissionAction();
            if (!submissionAction) return;
        }
        const payload = {
                class_id: classId,
                title,
                type,
                parent_assessment_id: parentId,
                config,
                allow_hints: type === 'test_correction' || config.blocks.some(block => block.mode !== 'no_hints'),
                due_date: document.getElementById('assessment-due-date').value || null
        };
        config.allow_hints = payload.allow_hints;
        const send = () => fetch(editId
            ? `/api/teacher/assessments/${encodeURIComponent(editId)}`
            : '/api/teacher/assessments/create', {
            method: editId ? 'PUT' : 'POST',
            headers: getAuthHeaders(),
            body: JSON.stringify({ ...payload, submission_action: submissionAction })
        });
        let response = await send();
        if (editId && response.status === 409 && !submissionAction) {
            submissionAction = await chooseSubmissionAction();
            if (!submissionAction) return;
            response = await send();
        }
        if (!response.ok) {
            const result = await response.json().catch(() => ({}));
            throw new Error(result.detail || `Assessment could not be published (${response.status}).`);
        }
        window.showToast?.(editId ? 'Assessment changes saved.' : 'Assessment published to your class.', { type: 'success' });
        setTimeout(() => { window.location.href = '/teacher'; }, 600);
    } catch (error) {
        showBuilderError(error.message || 'Assessment could not be published.');
    } finally {
        publishButton.disabled = false;
    }
}

document.getElementById('builder-skill-search').addEventListener('input', filterBuilderCatalog);
document.getElementById('class-select').addEventListener('change', () => {
    clearBuilderError();
    setPolicyFromSelectedClass();
    setAssignmentDefaultsUI(getClassAssignmentDefaults(), getClassDefaultPresetKey());
    applyDefaultBlockMode();
    if (document.getElementById('assessment-type').value === 'test_correction') {
        assessmentBlocks = [];
        document.getElementById('corrections-import-banner').hidden = true;
        renderBlocksList();
    }
    loadClassAssessments().catch(error => showBuilderError(error.message));
});
document.getElementById('assessment-type').addEventListener('change', () => {
    applyDefaultBlockMode();
    setTutorPermissionDefault();
    updateCorrectionFields();
    importParentExam();
});
document.getElementById('correction-policy-select').addEventListener('change', updateCorrectionFields);
document.getElementById('parent-exam-select').addEventListener('change', importParentExam);

async function initializeBuilder() {
    renderCatalog();
    syncAssignmentDefaultsVisibility();
    renderBlocksList();
    if (!window.SUPABASE_URL || !window.SUPABASE_KEY || !window.supabase) {
        window.location.replace('/');
        return;
    }
    supabaseClient = window.supabase.createClient(window.SUPABASE_URL, window.SUPABASE_KEY);
    const { data, error } = await supabaseClient.auth.getSession();
    if (error) throw error;
    await handleSession(data.session);
    supabaseClient.auth.onAuthStateChange((_event, session) => {
        if (session?.user?.id === currentUser?.id) {
            currentSession = session;
            return;
        }
        handleSession(session).catch(error => {
            console.error('Could not initialize assignment builder session:', error);
            showBuilderError(error.message || 'Could not load teacher session.');
        });
    });

    const urlParams = new URLSearchParams(window.location.search);
    const cloneId = urlParams.get('clone_from');
    const sourceId = editId || cloneId;
    if (editId) {
        document.getElementById('builder-heading').textContent = 'Edit Assignment / Assessment';
        document.getElementById('publish-assessment-btn').textContent = '💾 Save Changes';
    }
    if (sourceId) {
        const response = await fetch(
            `/api/teacher/assessments/${encodeURIComponent(sourceId)}/details`,
            { headers: getAuthHeaders() }
        );
        if (!response.ok) {
            const result = await response.json().catch(() => ({}));
            throw new Error(result.detail || `Could not load assessment to duplicate (${response.status}).`);
        }
        const assessment = await response.json();
        if (editId) editingAssessment = assessment;
        document.getElementById('assessment-title').value = editId ? assessment.title : `${assessment.title} (Copy)`;
        if (editId) document.getElementById('assessment-due-date').value = (assessment.due_date || '').slice(0, 10);
        document.getElementById('assessment-type').value = assessment.type;
        document.getElementById('test-access-code').value = assessment.config?.access_code || '';
        document.getElementById('test-time-limit').value = assessment.config?.time_limit_minutes ?? '';
        document.getElementById('test-tab-leave-action').value = assessment.config?.tab_leave_action || 'log_only';
        const releaseSel = document.getElementById('test-results-release-mode');
        if (releaseSel) {
            releaseSel.value = assessment.config?.results_release_mode === 'full_review' ? 'full_review' : 'hidden';
        }
        document.getElementById('test-disable-prompt-copy').checked = assessment.config?.disable_prompt_copy === true;
        document.getElementById('correction-policy-select').value = assessment.config?.correction_policy || 'separate';
        document.getElementById('recovery-pct').value = assessment.config?.recovery_pct ?? 50;
        updateCorrectionFields();
        assessmentBlocks = Array.isArray(assessment.config?.blocks)
            ? assessment.config.blocks.map(block => {
                const isLegacyMastery = block.mode === 'mastery';
                return {
                    ...block,
                    mode: isLegacyMastery ? 'scaffold' : block.mode,
                    is_custom: block.is_custom !== undefined ? Boolean(block.is_custom) : !assessment.config?.assignment_defaults,
                    required_solo_solves: block.required_solo_solves ?? block.required_passes ?? block.required_clean_passes ?? (isLegacyMastery ? 2 : 1),
                    guided_credit_mode: block.guided_credit_mode || (isLegacyMastery ? 'equal_share' : 'percent'),
                    guided_credit_pct: block.guided_credit_pct ?? (isLegacyMastery ? 33 : 50),
                    on_solo_miss: block.on_solo_miss || (isLegacyMastery ? 'student_choice' : 'auto_hints'),
                    safety_net_solo_attempts: block.safety_net_solo_attempts !== undefined
                        ? block.safety_net_solo_attempts
                        : (isLegacyMastery ? null : 2),
                    max_attempts: block.max_attempts === undefined ? null : block.max_attempts,
                    variation_mode: normalizeBlockVariationMode(block.variation_mode),
                    problem_seed: block.problem_seed ?? null,
                    number_seed: block.number_seed ?? null,
                    modeIsDefault: false,
                    guidanceIsDefault: false,
                    testSubmissionModeIsDefault: false,
                    testRevealIsDefault: false
                };
            })
            : [];
        const classSelect = document.getElementById('class-select');
        if (currentClasses.some(item => String(item.id) === String(assessment.class_id))) {
            classSelect.value = String(assessment.class_id);
            await loadClassAssessments();
            if (assessment.parent_assessment_id) {
                document.getElementById('parent-exam-select').value = assessment.parent_assessment_id;
            }
            const classToolPolicy = currentClasses.find(item => String(item.id) === classSelect.value)?.tool_policy || {};
            const assessmentToolPolicy = assessment.config?.tool_policy;
            const restoredToolPolicy = assessmentToolPolicy
                ? { ...assessmentToolPolicy }
                : { ...classToolPolicy };
            if (assessment.type === 'test' && assessmentToolPolicy?.allow_tutor === undefined) {
                restoredToolPolicy.allow_tutor = false;
            }
            setAssessmentToolPolicy(restoredToolPolicy);
            document.getElementById('corrections-scope-select').value =
                assessment.config?.corrections_scope || currentClasses.find(item => String(item.id) === classSelect.value)?.tool_policy?.corrections_scope || 'missed_steps';
        }
        if (assessment.config?.assignment_defaults) {
            setAssignmentDefaultsUI(assessment.config.assignment_defaults);
        } else {
            setAssignmentDefaultsUI(getClassAssignmentDefaults(), getClassDefaultPresetKey());
        }
        renderBlocksList();
        if (assessment.type === 'test_correction' && assessment.parent_assessment_id && !assessmentBlocks.length) {
            importParentExam();
        }
    } else if (urlParams.get('type') === 'test_correction') {
        document.getElementById('assessment-type').value = 'test_correction';
        updateCorrectionFields();
        document.getElementById('assessment-title').value = urlParams.get('title') || '';
        if (urlParams.get('parent_assessment_id')) {
            document.getElementById('parent-exam-select').value = urlParams.get('parent_assessment_id');
            importParentExam();
        }
    } else if (urlParams.has('topic')) {
        const topicId = urlParams.get('topic');
        const skill = ASSESSABLE_SKILLS.find(item =>
            item.id === (topicId === 'eda_graphs' ? 'eda_graph_compare' : topicId));
        if (!skill) {
            showBuilderError('The requested targeted practice topic is unavailable.');
        } else {
            document.getElementById('assessment-type').value = 'assignment';
            updateCorrectionFields();
            document.getElementById('assessment-title').value =
                urlParams.get('title') || `Targeted Practice: ${skill.title}`;
            assessmentBlocks = [];
            addSkillBlock(skill.id, skill.title);
        }
    }
}

let activePreviewState = {
    skill: null,
    variants: [],
    activeVariant: null,
    showAnswerKey: false,
    notation: 'ab',
    requestVersion: 0,
    lastData: null,
    editingBlockId: null,
    variationMode: 'random',
    promptSeed: null,
    numberSeed: null
};

function resolveBaseSkillForPreview(topicId) {
    const raw = topicId === 'eda_graphs' ? 'eda_graph_compare' : String(topicId || '');
    if (isCustomQuestionTopic(raw)) {
        const bankQ = customQuestionsBank.find(q => `custom_${q.id}` === raw);
        const block = assessmentBlocks.find(b => b.topic === raw);
        if (!bankQ && !block) return null;
        const customType = bankQ?.question_type || block?.custom_question_type || 'numeric';
        const hasVars = bankQ
            ? Boolean(window.CustomQuestionBank?.hasDynamicVariables(bankQ))
            : Boolean(block?.has_variables);
        return {
            id: raw,
            title: bankQ?.title || block?.title || 'Custom Question',
            topic: bankQ?.category || 'My Custom Questions',
            notation: '',
            isCustomQuestion: true,
            custom_question_type: customType,
            has_variables: hasVars
        };
    }
    const direct = ASSESSABLE_SKILLS.find(item => item.id === raw);
    if (direct) return direct;
    const baseFromFrq = Object.keys(FRQ_TOPIC_MAP).find(key => FRQ_TOPIC_MAP[key] === raw);
    if (baseFromFrq) {
        return ASSESSABLE_SKILLS.find(item => item.id === baseFromFrq) || null;
    }
    return null;
}

function getSkillPreviewVariants(skill) {
    if (!skill) return [];
    if (skill.isCustomQuestion) {
        return [{
            key: 'custom',
            label: window.CustomQuestionBank?.typeLabel(skill.custom_question_type) || 'Custom',
            topicId: skill.id,
            difficulty: 'standard',
            isFrq: skill.custom_question_type === 'free_response'
        }];
    }
    const frqTopicId = FRQ_TOPIC_MAP[skill.id];
    if (['frq_eda_graphs', 'frq_study_design', 'frq_probability'].includes(skill.id)) {
        return [
            { key: 'frq_standard', label: 'FRQ Compute', topicId: skill.id, difficulty: 'standard', isFrq: true },
            { key: 'frq_advanced', label: 'FRQ Apply', topicId: skill.id, difficulty: 'advanced', isFrq: true },
            { key: 'frq_challenge', label: 'FRQ Challenge', topicId: skill.id, difficulty: 'challenge', isFrq: true }
        ];
    }
    if (frqTopicId) {
        return [
            { key: 'standard', label: 'Compute', topicId: skill.id, difficulty: 'standard', isFrq: false },
            { key: 'advanced', label: 'Apply', topicId: skill.id, difficulty: 'advanced', isFrq: false },
            { key: 'challenge', label: 'Challenge', topicId: skill.id, difficulty: 'challenge', isFrq: false },
            { key: 'frq_standard', label: 'FRQ Compute', topicId: frqTopicId, difficulty: 'standard', isFrq: true },
            { key: 'frq_advanced', label: 'FRQ Apply', topicId: frqTopicId, difficulty: 'advanced', isFrq: true },
            { key: 'frq_challenge', label: 'FRQ Challenge', topicId: frqTopicId, difficulty: 'challenge', isFrq: true }
        ];
    }
    if (supportsAdvancedReading(skill.id)) {
        return [
            { key: 'standard', label: 'Compute', topicId: skill.id, difficulty: 'standard', isFrq: false },
            { key: 'advanced', label: 'Apply', topicId: skill.id, difficulty: 'advanced', isFrq: false },
            { key: 'challenge', label: 'Challenge', topicId: skill.id, difficulty: 'challenge', isFrq: false }
        ];
    }
    return [
        { key: 'standard', label: 'Compute', topicId: skill.id, difficulty: 'standard', isFrq: false }
    ];
}

function getPreviewNotation(overrideNotation = '') {
    if (overrideNotation === 'ab' || overrideNotation === 'b0b1') return overrideNotation;
    const selectedClass = currentClasses.find(item => String(item.id) === document.getElementById('class-select')?.value);
    return selectedClass?.default_notation === 'b0b1' ? 'b0b1' : 'ab';
}

function renderPreviewTabs() {
    const tabBar = document.getElementById('question-preview-tabs');
    if (!tabBar) return;
    tabBar.replaceChildren();
    activePreviewState.variants.forEach(variant => {
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.role = 'tab';
        const isActive = activePreviewState.activeVariant?.key === variant.key;
        btn.className = `qprev-tab${isActive ? ' active' : ''}`;
        btn.setAttribute('aria-selected', String(isActive));
        btn.textContent = variant.label;
        btn.addEventListener('click', () => {
            if (activePreviewState.activeVariant?.key === variant.key) return;
            activePreviewState.activeVariant = variant;
            renderPreviewTabs();
            loadSkillPreviewSample();
        });
        tabBar.appendChild(btn);
    });
}

function buildPreviewVennSvg(metadata) {
    const meta = metadata || {};
    const ns = 'http://www.w3.org/2000/svg';
    const svg = document.createElementNS(ns, 'svg');
    svg.setAttribute('viewBox', '0 0 600 320');
    svg.style.cssText = 'display:block;width:min(100%,460px);height:auto;margin:10px auto 0;';
    const add = (tag, attrs, text = '') => {
        const el = document.createElementNS(ns, tag);
        Object.entries(attrs).forEach(([k, v]) => el.setAttribute(k, String(v)));
        if (text) el.textContent = text;
        svg.appendChild(el);
        return el;
    };
    add('rect', { x: 10, y: 10, width: 580, height: 300, rx: 12, fill: '#f8fafc', stroke: '#94a3b8', 'stroke-width': 2.5 });
    add('circle', { cx: 240, cy: 165, r: 112, fill: '#93c5fd', 'fill-opacity': 0.55, stroke: '#2563eb', 'stroke-width': 3 });
    add('circle', { cx: 360, cy: 165, r: 112, fill: '#86efac', 'fill-opacity': 0.5, stroke: '#15803d', 'stroke-width': 3 });
    add('text', { x: 185, y: 66, 'text-anchor': 'middle', 'font-size': 24, 'font-weight': 800, fill: '#0f172a' }, 'A');
    add('text', { x: 415, y: 66, 'text-anchor': 'middle', 'font-size': 24, 'font-weight': 800, fill: '#0f172a' }, 'B');
    const valStyle = { 'text-anchor': 'middle', 'font-size': 20, 'font-weight': 800, fill: '#0f172a' };
    add('text', { x: 185, y: 170, 'data-venn-value': 'p_a_only', ...valStyle });
    add('text', { x: 300, y: 170, 'data-venn-value': 'p_both', ...valStyle });
    add('text', { x: 415, y: 170, 'data-venn-value': 'p_b_only', ...valStyle });
    add('text', { x: 520, y: 54, 'data-venn-value': 'p_neither', ...valStyle });
    const caption = `A: ${meta.label_a || 'Event A'}   |   B: ${meta.label_b || 'Event B'}`;
    add('text', { x: 300, y: 294, 'text-anchor': 'middle', 'font-size': 13, fill: '#475569' }, caption);
    return svg;
}

function buildPreviewNormalSvg(plotData) {
    if (!plotData || typeof plotData !== 'object' || !plotData.type) return null;
    const ns = 'http://www.w3.org/2000/svg';
    const svg = document.createElementNS(ns, 'svg');
    svg.setAttribute('viewBox', '0 0 420 155');
    svg.style.cssText = 'display:block;width:min(100%,420px);height:auto;margin:10px auto 0;';
    const zMin = -3.5, zMax = 3.5, padX = 24, baseY = 128, peakH = 98;
    const zToX = z => padX + ((z - zMin) / (zMax - zMin)) * (420 - padX * 2);
    const zToY = z => baseY - peakH * Math.exp(-0.5 * z * z);
    let startZ = zMin, endZ = zMax;
    if (plotData.type === 'between') {
        startZ = Math.max(zMin, Math.min(Number(plotData.z1 ?? zMin), zMax));
        endZ = Math.max(zMin, Math.min(Number(plotData.z2 ?? zMax), zMax));
    } else if (plotData.type === 'left') {
        endZ = Math.max(zMin, Math.min(Number(plotData.z ?? zMax), zMax));
    } else if (plotData.type === 'right') {
        startZ = Math.max(zMin, Math.min(Number(plotData.z ?? zMin), zMax));
    } else if (plotData.type === 'inverse') {
        if (plotData.is_top) startZ = Math.max(zMin, Math.min(Number(plotData.z ?? 0), zMax));
        else endZ = Math.max(zMin, Math.min(Number(plotData.z ?? 0), zMax));
    }
    const add = (tag, attrs) => {
        const el = document.createElementNS(ns, tag);
        Object.entries(attrs).forEach(([k, v]) => el.setAttribute(k, String(v)));
        svg.appendChild(el);
    };
    add('line', { x1: padX, y1: baseY, x2: 420 - padX, y2: baseY, stroke: '#94a3b8', 'stroke-width': 1.5 });
    if (endZ > startZ) {
        let d = `M ${zToX(startZ)} ${baseY}`;
        for (let z = startZ; z <= endZ; z += 0.08) d += ` L ${zToX(z)} ${zToY(z)}`;
        d += ` L ${zToX(endZ)} ${baseY} Z`;
        add('path', { d, fill: '#93c5fd', opacity: 0.65 });
    }
    let curve = `M ${zToX(zMin)} ${baseY}`;
    for (let z = zMin; z <= zMax; z += 0.08) curve += ` L ${zToX(z)} ${zToY(z)}`;
    add('path', { d: curve, fill: 'none', stroke: '#1e40af', 'stroke-width': 2.5 });
    return svg;
}

function isPreviewSelectDefinition(definition) {
    return Boolean(definition && (definition.type === 'select' || definition.input_type === 'select'));
}

function getPreviewStepDefinitions(problem, step, fallbackStepMeta = null) {
    if (step && Array.isArray(step.components) && step.components.length) {
        return step.components.map(definition => definition.id === 'stage-pval'
            ? {
                ...definition,
                input_type: definition.input_type || (definition.type === 'select' ? 'select' : 'number'),
                ...(problem?.metadata?.expected_pval !== undefined
                    ? { expected: [problem.metadata.expected_pval] }
                    : {})
            }
            : {
                ...definition,
                input_type: definition.input_type || (definition.type === 'select' ? 'select' : 'number')
            });
    }
    if (step && (step.input_type === 'compound' || step.venn_regions)) {
        const items = step.inputs || step.fields || [];
        if (Array.isArray(items) && items.length) {
            return items.map(definition => ({
                ...definition,
                input_type: definition.input_type || (definition.type === 'select' ? 'select' : 'number')
            }));
        }
    }
    if (step && (step.expected !== undefined || step.input_type || step.options || step.placeholder)) {
        const inputType = step.input_type === 'math'
            ? 'math'
            : (step.input_type === 'select' ? 'select' : (step.input_type === 'text' ? 'text' : 'number'));
        return [{
            id: step.id || null,
            type: inputType === 'select' ? 'select' : (inputType === 'text' ? 'text' : 'number'),
            input_type: inputType,
            options: step.options,
            placeholder: step.placeholder,
            label: step.input_label || '',
            expected: step.expected,
            tolerance: step.tolerance
        }];
    }
    if (fallbackStepMeta && Array.isArray(fallbackStepMeta.fields) && fallbackStepMeta.fields.length) {
        return fallbackStepMeta.fields.map(field => ({
            ...field,
            input_type: field.input_type || (field.type === 'select' ? 'select' : (field.type === 'text' ? 'text' : 'number'))
        }));
    }
    return [];
}

function getPreviewVennRegionLabel(definition) {
    const map = {
        p_a_only: 'A only',
        p_both: 'A ∩ B',
        p_b_only: 'B only',
        p_neither: '(A ∪ B)ᶜ'
    };
    const key = definition?.venn_region;
    return map[key] || definition?.label || definition?.placeholder || key || 'Value';
}

function replacePreviewFrqShorthand(input) {
    if (!input) return;
    const raw = String(input.value || '');
    const isB0B1 = (typeof activePreviewState !== 'undefined' && activePreviewState?.notation === 'b0b1');
    const popIntercept = isB0B1 ? 'b₀' : 'β₀';
    const popSlope = isB0B1 ? 'b₁' : 'β₁';
    const replacements = [
        [/\bmudiff(?=[\s:=<>!≠≤≥.,;)\-+*/])/gi, 'μ_diff'],
        [/\bxbardiff(?=[\s:=<>!≠≤≥.,;)\-+*/])/gi, 'x̄_diff'],
        [/\b(?:chi2|chisq)(?=[\s:=<>!≠≤≥.,;)\-+*/])/gi, 'χ²'],
        [/\bbeta0(?=[\s:=<>!≠≤≥.,;)\-+*/])/gi, popIntercept],
        [/\bbeta1(?=[\s:=<>!≠≤≥.,;)\-+*/])/gi, popSlope],
        [/\bh0(?=[\s:=.,;)])/gi, 'H₀'],
        [/\bho(?=\s*[:=])/gi, 'H₀'],
        [/\bha(?=\s*[:=])/gi, 'Hₐ'],
        [/\bphat(?=[\s:=<>!≠≤≥.,;)\d_\-+*/])/gi, 'p̂'],
        [/\bxbar(?=[\s:=<>!≠≤≥.,;)\d_\-+*/])/gi, 'x̄'],
        [/\bmu(?=[\s:=<>!≠≤≥.,;)\d_\-+*/])/gi, 'μ'],
        [/\balpha(?=[\s:=<>!≠≤≥.,;)\-+*/])/gi, 'α'],
        [/\bsqrt\s*\(/gi, '√('],
        [/\+\-/g, '±'],
        [/\^2(?!\d)/g, '²'],
        [/\^3(?!\d)/g, '³'],
        [/!=/g, '≠'],
        [/\s*<=\s*/g, '≤'],
        [/\s*>=\s*/g, '≥'],
        [/~=/g, '≈']
    ];
    let value = raw;
    let caretPrefix = raw.slice(0, input.selectionStart || 0);
    replacements.forEach(([pattern, replacement]) => {
        value = value.replace(pattern, replacement);
        caretPrefix = caretPrefix.replace(pattern, replacement);
    });
    if (value !== raw) {
        input.value = value;
        if (typeof input.setSelectionRange === 'function') {
            input.setSelectionRange(caretPrefix.length, caretPrefix.length);
        }
    }
}

function clearPreviewControlFeedback(host, control) {
    if (control?.classList) {
        control.classList.remove('is-correct', 'is-incorrect', 'is-missing');
    }
    if (control?.removeAttribute) {
        control.removeAttribute('aria-invalid');
    }
    if (host?.querySelectorAll) {
        host.querySelectorAll('.qprev-field-badge, .qprev-eval-readout').forEach(el => el.remove());
    }
}

function applyPreviewControlFeedback(host, control, isCorrect, evaluated, isMissing = false) {
    clearPreviewControlFeedback(host, control);
    if (!control) return;
    if (isMissing) {
        control.classList?.add('is-missing');
        control.setAttribute?.('aria-invalid', 'true');
        return;
    }
    control.classList?.add(isCorrect ? 'is-correct' : 'is-incorrect');
    if (!isCorrect) control.setAttribute?.('aria-invalid', 'true');
    if (!host) return;
    if (evaluated !== null && evaluated !== undefined && evaluated !== '' && Number.isFinite(Number(evaluated))) {
        const readout = document.createElement('span');
        readout.className = 'qprev-eval-readout';
        readout.textContent = `≈ ${evaluated}`;
        host.appendChild(readout);
    }
    const badge = document.createElement('span');
    badge.className = `qprev-field-badge ${isCorrect ? 'is-correct' : 'is-incorrect'}`;
    badge.textContent = isCorrect ? '✔ Correct' : '✘ Incorrect';
    host.appendChild(badge);
}

function setPreviewStepStatus(card, statusPill, state, text) {
    if (card?.classList) {
        card.classList.remove('is-correct', 'is-incorrect');
        if (state === 'correct') card.classList.add('is-correct');
        else if (state === 'incorrect') card.classList.add('is-incorrect');
    }
    if (!statusPill) return;
    statusPill.classList?.remove('is-correct', 'is-incorrect');
    if (!text) {
        statusPill.textContent = '';
        statusPill.hidden = true;
        return;
    }
    if (state === 'correct') statusPill.classList?.add('is-correct');
    else if (state === 'incorrect') statusPill.classList?.add('is-incorrect');
    statusPill.textContent = text;
    statusPill.hidden = false;
}

function syncPreviewAnswerKeyVisibility() {
    const show = Boolean(activePreviewState.showAnswerKey);
    const keyBtn = document.getElementById('question-preview-key-btn');
    if (keyBtn) {
        keyBtn.setAttribute?.('aria-pressed', String(show));
        keyBtn.textContent = show ? '🙈 Hide Answer Key' : '🔑 Show Answer Key';
    }
    const body = document.getElementById('question-preview-body');
    if (!body) return;
    if (typeof body.querySelectorAll === 'function') {
        body.querySelectorAll('[data-qprev-answer-key="true"]').forEach(el => {
            el.hidden = !show;
        });
    }
    if (show && typeof triggerKaTeX === 'function') {
        triggerKaTeX(body);
    }
}

function resetPreviewInputs() {
    const body = document.getElementById('question-preview-body');
    if (!body || typeof body.querySelectorAll !== 'function') return;
    body.querySelectorAll('.qprev-control').forEach(el => {
        el.value = '';
        el.classList?.remove('is-correct', 'is-incorrect', 'is-missing');
        el.removeAttribute?.('aria-invalid');
    });
    body.querySelectorAll('.qprev-frq-textarea').forEach(el => {
        el.value = '';
        el.classList?.remove('is-missing');
        el.removeAttribute?.('aria-invalid');
    });
    body.querySelectorAll('.qprev-select-text').forEach(el => {
        el.textContent = '';
    });
    body.querySelectorAll('[data-venn-value]').forEach(el => {
        el.textContent = '';
    });
    body.querySelectorAll('.qprev-step-card').forEach(el => {
        el.classList?.remove('is-correct', 'is-incorrect');
    });
    body.querySelectorAll('.qprev-status-pill').forEach(el => {
        el.textContent = '';
        el.classList?.remove('is-correct', 'is-incorrect');
        el.hidden = true;
    });
    body.querySelectorAll('.qprev-field-badge, .qprev-eval-readout').forEach(el => el.remove());
    body.querySelectorAll('.qprev-step-warning').forEach(el => {
        el.textContent = '';
        el.hidden = true;
    });
    body.querySelectorAll('.qprev-frq-rubric').forEach(el => {
        if (typeof el.replaceChildren === 'function') el.replaceChildren();
        else el.innerHTML = '';
    });
}

function insertTextAtCursor(input, text) {
    if (!input) return;
    const current = String(input.value || '');
    const start = typeof input.selectionStart === 'number' ? input.selectionStart : current.length;
    const end = typeof input.selectionEnd === 'number' ? input.selectionEnd : start;
    input.value = current.slice(0, start) + text + current.slice(end);
    const nextPos = start + text.length;
    input.focus?.();
    if (typeof input.setSelectionRange === 'function') {
        input.setSelectionRange(nextPos, nextPos);
    }
}

function getPreviewSelectOptions(definition) {
    if (definition?.id === 'chi-p-alpha') {
        return [
            { value: 'less than or equal to', label: 'less than or equal to' },
            { value: 'greater than', label: 'greater than' }
        ];
    }
    return Array.isArray(definition?.options) ? definition.options : [];
}

function createPreviewFieldControl(definition, step, topicId, onEnterCheck, vennSvg) {
    const host = document.createElement('span');
    host.className = 'qprev-control-host';
    const topic = String(topicId || '');
    const isSelect = isPreviewSelectDefinition(definition);
    const isText = !isSelect && (definition?.input_type === 'text' || definition?.type === 'text' || step?.input_type === 'text');
    const isMath = !isSelect && !isText && (definition?.input_type === 'math' || step?.input_type === 'math');

    let control;
    if (isSelect) {
        control = document.createElement('select');
        control.className = 'qprev-control';
        control.dataset.previewSelect = 'true';
        const defaultOpt = document.createElement('option');
        defaultOpt.value = '';
        defaultOpt.textContent = 'Choose an answer...';
        control.appendChild(defaultOpt);

        const options = getPreviewSelectOptions(definition);
        const symbolLabels = {
            p: 'p',
            'p̂': 'p̂',
            μ: 'μ',
            'x̄': 'x̄',
            'μ_diff': 'μ_diff',
            'x̄_diff': 'x̄_diff'
        };
        options.forEach(opt => {
            const val = typeof opt === 'object' && opt !== null ? String(opt.value ?? '') : String(opt);
            const rawLabel = typeof opt === 'object' && opt !== null ? String(opt.label ?? val) : String(opt);
            const label = ['parameter-symbol', 'h0-symbol', 'ha-symbol'].includes(definition?.id)
                ? (symbolLabels[val] || rawLabel)
                : rawLabel;
            const optionEl = document.createElement('option');
            optionEl.value = val;
            optionEl.textContent = label;
            control.appendChild(optionEl);
        });
        if (definition?.id === 'param-context' || definition?.id === 'parameter-context') {
            control.style.maxWidth = 'min(440px, 100%)';
        }
        const longSelect = (topic.startsWith('chi_') && ['chi-null', 'chi-alternative'].includes(definition?.id))
            || options.some(opt => {
                const lbl = typeof opt === 'object' && opt !== null ? (opt.label ?? opt.value) : opt;
                return String(lbl || '').length > 35;
            });
        if (longSelect) {
            const wrap = document.createElement('span');
            wrap.className = 'qprev-select-wrap';
            const caption = document.createElement('span');
            caption.className = 'qprev-select-text';
            caption.setAttribute?.('aria-hidden', 'true');
            const syncCaption = () => {
                if (!control.value) {
                    caption.textContent = '';
                    return;
                }
                const match = Array.isArray(control.children)
                    ? control.children.find(child => child.value === control.value)
                    : null;
                caption.textContent = control.selectedOptions?.[0]?.textContent || match?.textContent || '';
            };
            control.addEventListener('change', syncCaption);
            wrap.append(control, caption);
            host.appendChild(wrap);
        } else {
            host.appendChild(control);
        }
        control.addEventListener('change', () => clearPreviewControlFeedback(host, control));
    } else {
        control = document.createElement('input');
        control.type = 'text';
        control.className = 'qprev-control';
        control.inputMode = (isMath || isText) ? 'text' : 'decimal';
        control.placeholder = definition?.venn_region
            ? '0.00'
            : (definition?.placeholder || step?.placeholder || 'Enter answer');
        if (definition?.id === 'stage-pval' || definition?.venn_region) {
            control.style.width = '110px';
            control.style.textAlign = 'center';
        } else if (isText) {
            control.style.width = 'min(280px, 100%)';
        } else if (isMath) {
            control.style.width = 'min(260px, 100%)';
        } else {
            control.style.width = 'min(180px, 100%)';
        }
        host.appendChild(control);
        if (isMath) {
            const tools = document.createElement('span');
            tools.className = 'qprev-math-tools';
            [
                { label: '√(', title: 'Insert square root', insert: 'sqrt(' },
                { label: '/', title: 'Insert division', insert: '/' },
                { label: '^2', title: 'Insert square', insert: '^2' }
            ].forEach(spec => {
                const btn = document.createElement('button');
                btn.type = 'button';
                btn.className = 'qprev-math-btn';
                btn.textContent = spec.label;
                btn.title = spec.title;
                btn.addEventListener('click', () => {
                    insertTextAtCursor(control, spec.insert);
                    clearPreviewControlFeedback(host, control);
                });
                tools.appendChild(btn);
            });
            host.appendChild(tools);
        }
        const onInput = () => {
            clearPreviewControlFeedback(host, control);
            if (definition?.venn_region && vennSvg && typeof vennSvg.querySelector === 'function') {
                const target = vennSvg.querySelector(`[data-venn-value="${definition.venn_region}"]`);
                if (target) target.textContent = String(control.value || '').trim();
            }
        };
        control.addEventListener('input', onInput);
        control.addEventListener('keydown', event => {
            if (event.key === 'Enter' && typeof onEnterCheck === 'function') {
                event.preventDefault();
                onEnterCheck();
            }
        });
        if (definition?.venn_region) {
            control.dataset.vennRegion = definition.venn_region;
        }
    }

    return { host, control, definition };
}

async function checkPreviewStep(stepIndex, card, statusPill, warningEl, checkBtn, fieldEntries) {
    const problem = activePreviewState.lastData?.problem;
    if (!problem || !fieldEntries.length) return;
    if (warningEl) {
        warningEl.textContent = '';
        warningEl.hidden = true;
    }
    const missing = fieldEntries.filter(entry => !String(entry.control.value || '').trim());
    if (missing.length) {
        missing.forEach(entry => applyPreviewControlFeedback(entry.host, entry.control, false, null, true));
        if (warningEl) {
            warningEl.textContent = 'Fill in every highlighted field before checking.';
            warningEl.hidden = false;
        }
        return;
    }
    const prevLabel = checkBtn?.textContent || 'Check Step';
    if (checkBtn) {
        checkBtn.disabled = true;
        checkBtn.textContent = 'Checking…';
    }
    try {
        const response = await fetch('/api/teacher/check-preview', {
            method: 'POST',
            headers: { ...getAuthHeaders(), 'Content-Type': 'application/json' },
            body: JSON.stringify({
                mode: 'step',
                problem,
                step_index: stepIndex,
                answers: fieldEntries.map(entry => String(entry.control.value || '').trim()),
                reading_difficulty: activePreviewState.activeVariant?.difficulty || 'standard'
            })
        });
        const result = await response.json().catch(() => ({}));
        if (!response.ok) throw new Error(result.detail || `Could not check step (${response.status}).`);
        if (result.invalid_expression) {
            const invalidIdx = Number.isInteger(result.invalid_index) ? result.invalid_index : 0;
            const entry = fieldEntries[invalidIdx];
            if (entry) applyPreviewControlFeedback(entry.host, entry.control, false, null, false);
            if (warningEl) {
                warningEl.textContent = result.detail || 'Enter a valid number or arithmetic expression.';
                warningEl.hidden = false;
            }
            setPreviewStepStatus(card, statusPill, 'incorrect', '✘ Check Expression');
            return;
        }
        const results = Array.isArray(result.field_results) ? result.field_results : [];
        results.forEach(item => {
            const entry = fieldEntries[item.index];
            if (!entry) return;
            applyPreviewControlFeedback(entry.host, entry.control, Boolean(item.correct), item.evaluated, false);
        });
        setPreviewStepStatus(
            card,
            statusPill,
            result.correct ? 'correct' : 'incorrect',
            result.correct ? '✔ Correct' : '✘ Try Again'
        );
    } catch (error) {
        if (warningEl) {
            warningEl.textContent = error.message || 'Could not check step.';
            warningEl.hidden = false;
        }
    } finally {
        if (checkBtn) {
            checkBtn.disabled = false;
            checkBtn.textContent = prevLabel;
        }
    }
}

async function checkPreviewSingleAnswer(card, statusPill, warningEl, checkBtn, entry) {
    const problem = activePreviewState.lastData?.problem;
    if (!problem || !entry) return;
    if (warningEl) {
        warningEl.textContent = '';
        warningEl.hidden = true;
    }
    const raw = String(entry.control.value || '').trim();
    if (!raw) {
        applyPreviewControlFeedback(entry.host, entry.control, false, null, true);
        if (warningEl) {
            warningEl.textContent = 'Enter an answer before checking.';
            warningEl.hidden = false;
        }
        return;
    }
    const prevLabel = checkBtn?.textContent || 'Check Answer';
    if (checkBtn) {
        checkBtn.disabled = true;
        checkBtn.textContent = 'Checking…';
    }
    try {
        const response = await fetch('/api/teacher/check-preview', {
            method: 'POST',
            headers: { ...getAuthHeaders(), 'Content-Type': 'application/json' },
            body: JSON.stringify({
                mode: 'single',
                problem,
                user_answer: raw,
                reading_difficulty: activePreviewState.activeVariant?.difficulty || 'standard'
            })
        });
        const result = await response.json().catch(() => ({}));
        if (!response.ok) throw new Error(result.detail || `Could not check answer (${response.status}).`);
        if (result.invalid_expression) {
            applyPreviewControlFeedback(entry.host, entry.control, false, null, false);
            if (warningEl) {
                warningEl.textContent = result.detail || 'Enter a valid number or arithmetic expression.';
                warningEl.hidden = false;
            }
            setPreviewStepStatus(card, statusPill, 'incorrect', '✘ Check Expression');
            return;
        }
        const showEval = result.evaluated !== null && result.evaluated !== undefined
            && Number(raw) !== Number(result.evaluated);
        applyPreviewControlFeedback(entry.host, entry.control, Boolean(result.correct), showEval ? result.evaluated : null, false);
        setPreviewStepStatus(
            card,
            statusPill,
            result.correct ? 'correct' : 'incorrect',
            result.correct ? '✔ Correct' : '✘ Try Again'
        );
    } catch (error) {
        if (warningEl) {
            warningEl.textContent = error.message || 'Could not check answer.';
            warningEl.hidden = false;
        }
    } finally {
        if (checkBtn) {
            checkBtn.disabled = false;
            checkBtn.textContent = prevLabel;
        }
    }
}

async function checkPreviewFullFrq(card, statusPill, warningEl, checkBtn, textarea, rubricContainer) {
    const problem = activePreviewState.lastData?.problem;
    if (!problem || !textarea) return;
    if (warningEl) {
        warningEl.textContent = '';
        warningEl.hidden = true;
    }
    const text = String(textarea.value || '').trim();
    if (!text) {
        textarea.classList?.add('is-missing');
        textarea.setAttribute?.('aria-invalid', 'true');
        if (warningEl) {
            warningEl.textContent = 'Enter a sample free-response answer before grading.';
            warningEl.hidden = false;
        }
        return;
    }
    const prevLabel = checkBtn?.textContent || 'Grade Free Response';
    if (checkBtn) {
        checkBtn.disabled = true;
        checkBtn.textContent = 'Grading…';
    }
    try {
        const response = await fetch('/api/teacher/check-preview', {
            method: 'POST',
            headers: { ...getAuthHeaders(), 'Content-Type': 'application/json' },
            body: JSON.stringify({
                mode: 'full_frq',
                problem,
                response_text: textarea.value,
                reading_difficulty: activePreviewState.activeVariant?.difficulty || 'standard'
            })
        });
        const result = await response.json().catch(() => ({}));
        if (!response.ok) throw new Error(result.detail || `Could not grade FRQ (${response.status}).`);
        const frqResult = result.frq_result || {};
        if (rubricContainer) {
            if (typeof rubricContainer.replaceChildren === 'function') rubricContainer.replaceChildren();
            const frqType = activePreviewState.lastData?.topic || problem.type;
            const sectionTitles = frqType === 'frq_eda_graphs' ? {
                shape: 'Shape & Outliers',
                center: 'Center Comparison / Value',
                spread: 'Spread Comparison / Value',
                context: 'Contextual Integration'
            } : frqType === 'frq_study_design' ? {
                design: 'Study Type & Method',
                bias_control: 'Bias / Confounding & Control',
                generalization: 'Generalization to Population',
                causation: 'Cause-and-Effect Scope'
            } : frqType === 'frq_probability' ? {
                marginal_joint: 'Marginal & Joint Probability',
                conditional: 'Conditional Probability P(A | B)',
                independence: 'Independence Justification',
                context: 'Contextual Interpretation'
            } : {
                state: problem.data?.is_test ? 'Parameter & Hypotheses' : 'Parameter & Confidence Level',
                plan: 'Procedure & Conditions',
                do: 'Calculations & Results',
                conclude: 'Conclusion in Context'
            };
            Object.entries(frqResult.sections || {}).forEach(([key, item]) => {
                const row = document.createElement('section');
                row.className = 'qprev-frq-section';
                const badge = document.createElement('strong');
                const code = String(item?.score_code || 'I').toUpperCase();
                const symbol = code === 'E' ? '✔' : (code === 'P' ? '◐' : '✘');
                badge.className = `frq-score frq-score-${code.toLowerCase()}`;
                badge.textContent = `${symbol} ${item?.label || sectionTitles[key] || key}: ${item?.score_label || code}`;
                const note = document.createElement('p');
                note.textContent = String(item?.feedback || '');
                row.append(badge, note);
                rubricContainer.appendChild(row);
            });
        }
        const scoreCode = String(frqResult.score_code || (result.correct ? 'E' : 'P')).toUpperCase();
        setPreviewStepStatus(
            card,
            statusPill,
            result.correct || frqResult.pending_teacher_grade ? 'correct' : 'incorrect',
            frqResult.pending_teacher_grade
                ? '✔ Recorded (Teacher Review)'
                : (result.correct ? `✔ Score: ${scoreCode}` : `✘ Score: ${scoreCode}`)
        );
    } catch (error) {
        if (warningEl) {
            warningEl.textContent = error.message || 'Could not grade response.';
            warningEl.hidden = false;
        }
    } finally {
        if (checkBtn) {
            checkBtn.disabled = false;
            checkBtn.textContent = prevLabel;
        }
    }
}

function buildPreviewAnswerKeyBox(text) {
    const keyBox = document.createElement('div');
    keyBox.className = 'qprev-key-box';
    keyBox.setAttribute?.('data-qprev-answer-key', 'true');
    if (keyBox.dataset) keyBox.dataset.qprevAnswerKey = 'true';
    keyBox.textContent = text;
    keyBox.hidden = !activePreviewState.showAnswerKey;
    return keyBox;
}

function renderSkillPreviewPayload(data) {
    const body = document.getElementById('question-preview-body');
    if (!body) return;
    body.replaceChildren();
    if (!data) {
        const empty = document.createElement('p');
        empty.className = 'qprev-status';
        empty.textContent = 'No preview available.';
        body.appendChild(empty);
        return;
    }

    const layout = document.createElement('div');
    layout.className = 'qprev-layout';
    const promptCol = document.createElement('div');
    promptCol.className = 'qprev-col-prompt';
    const stepsCol = document.createElement('div');
    stepsCol.className = 'qprev-col-steps';

    const promptCard = document.createElement('div');
    promptCard.className = 'qprev-prompt-card';
    promptCard.innerHTML = data.prompt || '<em>No prompt text returned.</em>';

    let vennSvg = null;
    if (data.venn_diagram) {
        vennSvg = buildPreviewVennSvg(data.venn_diagram);
        promptCard.appendChild(vennSvg);
    }
    if (data.table_data && Array.isArray(data.table_data.headers) && Array.isArray(data.table_data.rows)) {
        const table = document.createElement('table');
        table.className = 'qprev-table';
        const thead = document.createElement('thead');
        const hRow = document.createElement('tr');
        data.table_data.headers.forEach(h => {
            const th = document.createElement('th');
            th.textContent = String(h);
            hRow.appendChild(th);
        });
        thead.appendChild(hRow);
        table.appendChild(thead);
        const tbody = document.createElement('tbody');
        data.table_data.rows.forEach(r => {
            const tr = document.createElement('tr');
            (Array.isArray(r) ? r : [r]).forEach(val => {
                const td = document.createElement('td');
                td.textContent = String(val);
                tr.appendChild(td);
            });
            tbody.appendChild(tr);
        });
        table.appendChild(tbody);
        promptCard.appendChild(table);
    }
    const normalSvg = buildPreviewNormalSvg(data.plot_data);
    if (normalSvg && !promptCard.querySelector?.('svg')) {
        promptCard.appendChild(normalSvg);
    }
    promptCol.appendChild(promptCard);

    const problem = data.problem && typeof data.problem === 'object' ? data.problem : null;
    const topicId = String(data.topic || problem?.data?.topic || problem?.type || '');
    const rawSteps = Array.isArray(problem?.steps) && problem.steps.length
        ? problem.steps
        : (Array.isArray(data.steps) ? data.steps : []);

    if (rawSteps.length) {
        rawSteps.forEach((step, stepIdx) => {
            const meta = (Array.isArray(data.steps) ? data.steps[stepIdx] : null) || step || {};
            const card = document.createElement('div');
            card.className = 'qprev-step-card';
            const header = document.createElement('div');
            header.className = 'qprev-step-header';
            const head = document.createElement('div');
            head.className = 'qprev-step-head';
            head.textContent = `Step ${meta.step_num || step.step_num || stepIdx + 1}: ${meta.label || step.label || ''}`;
            const statusPill = document.createElement('span');
            statusPill.className = 'qprev-status-pill';
            statusPill.hidden = true;
            header.append(head, statusPill);
            card.appendChild(header);

            const definitions = getPreviewStepDefinitions(problem, step, meta);
            const entriesByIndex = new Map();
            const entriesById = new Map();
            let triggerCheck = null;
            const onEnterCheck = () => {
                if (typeof triggerCheck === 'function') triggerCheck();
            };
            definitions.forEach((def, defIdx) => {
                const entry = createPreviewFieldControl(def, step, topicId, onEnterCheck, vennSvg);
                entriesByIndex.set(defIdx, entry);
                if (def.id) entriesById.set(def.id, entry);
            });
            const orderedEntries = definitions.map((_, defIdx) => entriesByIndex.get(defIdx));
            const appendComponent = (parent, componentId) => {
                const entry = entriesById.get(componentId);
                if (entry) parent.appendChild(entry.host);
                return entry || null;
            };

            if (orderedEntries.length) {
                const inputsWrap = document.createElement('div');
                inputsWrap.className = 'qprev-step-inputs';
                const components = Array.isArray(step.components) ? step.components : [];
                const hasVennRegions = Boolean(step.venn_regions)
                    || definitions.some(def => Boolean(def.venn_region));

                if (step.input_type === 'parameter_definition' && components.length) {
                    const line = document.createElement('p');
                    line.className = 'qprev-cloze-text';
                    if (topicId === 'reg_slope_test') {
                        line.append('Choose the parameter definition for ');
                        appendComponent(line, 'parameter-symbol');
                        line.append(': ');
                        appendComponent(line, 'parameter-context');
                    } else {
                        line.append('Let ');
                        appendComponent(line, 'parameter-symbol');
                        line.append(' represent ');
                        appendComponent(line, 'parameter-context');
                        line.append('.');
                    }
                    if (components.some(c => c.id === 'procedure-name')) {
                        line.append(' Procedure: ');
                        appendComponent(line, 'procedure-name');
                        line.append('.');
                    }
                    inputsWrap.appendChild(line);
                } else if (step.input_type === 'hypotheses' && Array.isArray(step.rows)) {
                    step.rows.forEach(row => {
                        const line = document.createElement('div');
                        line.className = 'qprev-line-row';
                        const label = document.createElement('strong');
                        label.textContent = row.label || '';
                        line.append(label, ' ');
                        appendComponent(line, row.symbol);
                        if (row.operator) line.append(` ${row.operator}`);
                        if (row.operator_component) appendComponent(line, row.operator_component);
                        line.append(' ');
                        appendComponent(line, row.value);
                        inputsWrap.appendChild(line);
                    });
                } else if (step.input_type === 'statistic_se' && components.length) {
                    const statLine = document.createElement('div');
                    statLine.className = 'qprev-line-row';
                    statLine.append('Sample statistic: ');
                    appendComponent(statLine, 'sample-statistic-symbol');
                    appendComponent(statLine, 'sample-statistic-value');
                    const seLine = document.createElement('div');
                    seLine.className = 'qprev-line-row';
                    seLine.append('Standard error: ');
                    appendComponent(seLine, 'standard-error');
                    inputsWrap.append(statLine, seLine);
                } else if (step.input_type === 'regression_conditions' && Array.isArray(step.rows)) {
                    step.rows.forEach(row => {
                        const line = document.createElement('div');
                        line.className = 'qprev-line-row';
                        const span = document.createElement('span');
                        span.textContent = row.label || '';
                        line.appendChild(span);
                        appendComponent(line, row.component);
                        inputsWrap.appendChild(line);
                    });
                } else if (step.input_type === 'slope_test_statistic' && Array.isArray(step.rows)) {
                    step.rows.forEach(row => {
                        const line = document.createElement('div');
                        line.className = 'qprev-line-row';
                        const formula = document.createElement('span');
                        formula.innerHTML = row.formula || '';
                        line.appendChild(formula);
                        appendComponent(line, row.component);
                        inputsWrap.appendChild(line);
                    });
                } else if (step.input_type === 'cloze' && components.length) {
                    const chiHypotheses = topicId.startsWith('chi_')
                        && components.some(c => c.id === 'chi-null')
                        && components.some(c => c.id === 'chi-alternative');
                    if (chiHypotheses) {
                        [['chi-null', 'H₀:'], ['chi-alternative', 'Hₐ:']].forEach(([id, label]) => {
                            const line = document.createElement('div');
                            line.className = 'qprev-line-row';
                            const caption = document.createElement('strong');
                            caption.textContent = label;
                            line.appendChild(caption);
                            appendComponent(line, id);
                            inputsWrap.appendChild(line);
                        });
                    } else {
                        const paragraph = document.createElement('p');
                        paragraph.className = 'qprev-cloze-text';
                        let lastInline = null;
                        (step.parts || []).forEach(part => {
                            if (part === '<br>') {
                                paragraph.appendChild(document.createElement('br'));
                                lastInline = null;
                            } else if (typeof part === 'string') {
                                const punct = part.match(/^(\s*[.,;:!?]+)/);
                                if (lastInline && punct) {
                                    lastInline.append(punct[1]);
                                    part = part.slice(punct[1].length);
                                }
                                if (part) paragraph.append(part);
                            } else if (part && part.component) {
                                const slot = document.createElement('span');
                                slot.className = 'qprev-cloze-control';
                                appendComponent(slot, part.component);
                                paragraph.appendChild(slot);
                                lastInline = slot;
                            }
                        });
                        inputsWrap.appendChild(paragraph);
                    }
                } else if (hasVennRegions) {
                    const grid = document.createElement('div');
                    grid.className = 'qprev-compound-grid';
                    orderedEntries.forEach(entry => {
                        const field = document.createElement('label');
                        field.className = 'qprev-compound-field';
                        const lbl = document.createElement('span');
                        lbl.textContent = getPreviewVennRegionLabel(entry.definition);
                        field.append(lbl, entry.host);
                        grid.appendChild(field);
                    });
                    inputsWrap.appendChild(grid);
                } else if (step.input_type === 'compound' || orderedEntries.length > 1) {
                    const grid = document.createElement('div');
                    grid.className = 'qprev-compound-grid';
                    orderedEntries.forEach(entry => {
                        const field = document.createElement('label');
                        field.className = 'qprev-compound-field';
                        const lblText = entry.definition.label || entry.definition.placeholder || entry.definition.id || 'Response';
                        const lbl = document.createElement('span');
                        lbl.textContent = lblText;
                        field.append(lbl, entry.host);
                        grid.appendChild(field);
                    });
                    inputsWrap.appendChild(grid);
                } else {
                    inputsWrap.appendChild(orderedEntries[0].host);
                }

                card.appendChild(inputsWrap);

                if (problem) {
                    const actions = document.createElement('div');
                    actions.className = 'qprev-step-actions';
                    const checkBtn = document.createElement('button');
                    checkBtn.type = 'button';
                    checkBtn.className = 'qprev-check-btn';
                    checkBtn.textContent = 'Check Step';
                    const warningEl = document.createElement('span');
                    warningEl.className = 'qprev-step-warning';
                    warningEl.hidden = true;
                    triggerCheck = () => checkPreviewStep(stepIdx, card, statusPill, warningEl, checkBtn, orderedEntries);
                    checkBtn.addEventListener('click', triggerCheck);
                    actions.append(checkBtn, warningEl);
                    card.appendChild(actions);
                }
            }

            if (Array.isArray(meta.expected) && meta.expected.length) {
                card.appendChild(buildPreviewAnswerKeyBox(`Answer Key: ${meta.expected.join(' | ')}`));
            }
            stepsCol.appendChild(card);
        });
    } else if (data.problem_mode === 'full_frq') {
        const card = document.createElement('div');
        card.className = 'qprev-step-card';
        const header = document.createElement('div');
        header.className = 'qprev-step-header';
        const head = document.createElement('div');
        head.className = 'qprev-step-head';
        head.textContent = 'Full Free-Response Prompt';
        const statusPill = document.createElement('span');
        statusPill.className = 'qprev-status-pill';
        statusPill.hidden = true;
        header.append(head, statusPill);

        const desc = document.createElement('p');
        desc.className = 'qprev-options-note';
        const isCustomFrqPreview = problem?.type === 'custom_frq' || topicId.startsWith('custom_');
        desc.textContent = isCustomFrqPreview
            ? (problem?.data?.komorebi_hint
                ? problem.data.komorebi_hint
                : (problem?.data?.grading_mode === 'rubric_keywords'
                    ? 'Enter a sample response to test your keyword/value rubric.'
                    : 'Teacher-review FRQ. Enter a sample response to record it or compare with the answer key.'))
            : topicId === 'frq_eda_graphs'
            ? 'Enter a SOCS distribution response in context to test rubric grading.'
            : topicId === 'frq_study_design'
            ? 'Enter a study design, bias/control, and scope-of-inference response to test rubric grading.'
            : topicId === 'frq_probability'
            ? 'Enter marginal, joint, conditional probabilities, independence justification, and context to test rubric grading.'
            : 'Enter a State, Plan, Do, Conclude response to test the AP E/P/I rubric.';

        const isB0B1 = activePreviewState.notation === 'b0b1';
        const symbolBar = document.createElement('div');
        symbolBar.className = 'qprev-frq-symbol-bar';
        const textarea = document.createElement('textarea');
        textarea.className = 'qprev-frq-textarea';
        textarea.placeholder = isCustomFrqPreview
            ? 'Write a sample response here...'
            : topicId === 'frq_eda_graphs'
            ? 'Describe shape, unusual features, center, and spread in context...'
            : topicId === 'frq_study_design'
            ? 'Identify study type/method, bias/control, generalization, and causation...'
            : topicId === 'frq_probability'
            ? 'Compute P(A), P(A ∩ B), P(A | B), justify independence, and interpret in context...'
            : 'State:\nPlan:\nDo:\nConclude:';
        textarea.addEventListener('input', () => {
            replacePreviewFrqShorthand(textarea);
            textarea.classList?.remove('is-missing');
            textarea.removeAttribute?.('aria-invalid');
        });
        [
            'p', 'p̂', 'μ', 'x̄', 'μ_diff', 'x̄_diff', 'p₁ - p₂', 'μ₁ - μ₂',
            isB0B1 ? 'b₁' : 'β₁', isB0B1 ? 'b₀' : 'β₀',
            'χ²', 'H₀', 'Hₐ', 'α', '≠', '≤', '≥', '≈'
        ].forEach(symbol => {
            const pill = document.createElement('button');
            pill.type = 'button';
            pill.className = 'qprev-symbol-pill';
            pill.textContent = symbol;
            pill.addEventListener('click', () => {
                insertTextAtCursor(textarea, symbol);
                textarea.classList?.remove('is-missing');
            });
            symbolBar.appendChild(pill);
        });

        const actions = document.createElement('div');
        actions.className = 'qprev-step-actions';
        const checkBtn = document.createElement('button');
        checkBtn.type = 'button';
        checkBtn.className = 'qprev-check-btn';
        checkBtn.textContent = 'Grade Free Response';
        const warningEl = document.createElement('span');
        warningEl.className = 'qprev-step-warning';
        warningEl.hidden = true;
        const rubricContainer = document.createElement('div');
        rubricContainer.className = 'qprev-frq-rubric';
        if (problem) {
            checkBtn.addEventListener('click', () =>
                checkPreviewFullFrq(card, statusPill, warningEl, checkBtn, textarea, rubricContainer)
            );
        } else {
            checkBtn.disabled = true;
        }
        actions.append(checkBtn, warningEl);
        card.append(header, desc, symbolBar, textarea, actions, rubricContainer);
        stepsCol.appendChild(card);
    } else {
        const card = document.createElement('div');
        card.className = 'qprev-step-card';
        const header = document.createElement('div');
        header.className = 'qprev-step-header';
        const head = document.createElement('div');
        head.className = 'qprev-step-head';
        head.textContent = data.input_label || 'Single numeric response';
        const statusPill = document.createElement('span');
        statusPill.className = 'qprev-status-pill';
        statusPill.hidden = true;
        header.append(head, statusPill);
        card.appendChild(header);

        let triggerCheck = null;
        const entry = createPreviewFieldControl(
            {
                id: 'preview-single-answer',
                type: 'number',
                input_type: problem?.input_type === 'math' ? 'math' : 'number',
                placeholder: data.input_label || problem?.placeholder || 'Enter answer'
            },
            problem || {},
            topicId,
            () => { if (typeof triggerCheck === 'function') triggerCheck(); },
            vennSvg
        );
        const inputsWrap = document.createElement('div');
        inputsWrap.className = 'qprev-step-inputs';
        inputsWrap.appendChild(entry.host);
        card.appendChild(inputsWrap);

        if (problem) {
            const actions = document.createElement('div');
            actions.className = 'qprev-step-actions';
            const checkBtn = document.createElement('button');
            checkBtn.type = 'button';
            checkBtn.className = 'qprev-check-btn';
            checkBtn.textContent = 'Check Answer';
            const warningEl = document.createElement('span');
            warningEl.className = 'qprev-step-warning';
            warningEl.hidden = true;
            triggerCheck = () => checkPreviewSingleAnswer(card, statusPill, warningEl, checkBtn, entry);
            checkBtn.addEventListener('click', triggerCheck);
            actions.append(checkBtn, warningEl);
            card.appendChild(actions);
        }

        if (data.expected_answer) {
            card.appendChild(buildPreviewAnswerKeyBox(`Answer Key: ${data.expected_answer}`));
        }
        stepsCol.appendChild(card);
    }

    if (data.exemplar || data.solution) {
        const solCard = document.createElement('div');
        solCard.className = 'qprev-solution-card';
        solCard.setAttribute?.('data-qprev-answer-key', 'true');
        if (solCard.dataset) solCard.dataset.qprevAnswerKey = 'true';
        solCard.hidden = !activePreviewState.showAnswerKey;
        const h4 = document.createElement('h4');
        h4.textContent = data.exemplar ? '🔑 Sample Exemplar Response' : '🔑 Worked Solution';
        solCard.appendChild(h4);
        if (data.exemplar && typeof data.exemplar === 'object') {
            const order = (problem?.type === 'custom_frq' || topicId.startsWith('custom_') || ['frq_study_design', 'frq_probability'].includes(topicId))
                ? [['response', 'Model Response']]
                : topicId === 'frq_eda_graphs'
                ? [['response', 'SOCS in Context']]
                : [['state', 'State'], ['plan', 'Plan'], ['do', 'Do'], ['conclude', 'Conclude']];
            order.forEach(([k, label]) => {
                if (!data.exemplar[k]) return;
                const p = document.createElement('p');
                p.style.margin = '4px 0';
                const strong = document.createElement('strong');
                strong.textContent = `${label}: `;
                p.append(strong, document.createTextNode(String(data.exemplar[k])));
                solCard.appendChild(p);
            });
        } else if (data.solution) {
            const solBody = document.createElement('div');
            solBody.innerHTML = data.solution;
            solCard.appendChild(solBody);
        }
        stepsCol.appendChild(solCard);
    }

    layout.append(promptCol, stepsCol);
    body.appendChild(layout);

    if (typeof triggerKaTeX === 'function') triggerKaTeX(body);
}

async function loadSkillPreviewSample({ keepPrompt = false, useInitialSeed = false } = {}) {
    const variant = activePreviewState.activeVariant;
    const body = document.getElementById('question-preview-body');
    if (!variant || !body) return;
    const version = ++activePreviewState.requestVersion;
    body.innerHTML = keepPrompt
        ? '<p class="qprev-status">Generating new numbers for this prompt…</p>'
        : '<p class="qprev-status">Generating sample question…</p>';
    const addBtn = document.getElementById('question-preview-add-btn');
    if (addBtn) {
        addBtn.textContent = activePreviewState.editingBlockId
            ? `✓ Apply (${variant.label})`
            : `+ Add ${variant.label}`;
    }
    try {
        const params = new URLSearchParams({
            topic: variant.topicId,
            reading_difficulty: variant.difficulty,
            notation: activePreviewState.notation || 'ab'
        });
        if (useInitialSeed && activePreviewState.promptSeed) {
            params.set('variation_mode', 'same_prompt_same_numbers');
            params.set('problem_seed', String(activePreviewState.promptSeed));
            params.set('number_seed', String(activePreviewState.numberSeed || activePreviewState.promptSeed));
        } else if (keepPrompt && activePreviewState.promptSeed) {
            params.set('variation_mode', 'same_prompt_diff_numbers');
            params.set('problem_seed', String(activePreviewState.promptSeed));
        }
        const response = await fetch(`/api/teacher/preview-problem?${params.toString()}`, {
            headers: getAuthHeaders()
        });
        const result = await response.json().catch(() => ({}));
        if (version !== activePreviewState.requestVersion) return;
        if (!response.ok) throw new Error(result.detail || `Could not load preview (${response.status}).`);
        activePreviewState.lastData = result;
        if (Number.isInteger(Number(result.problem_seed)) && Number(result.problem_seed) > 0) {
            activePreviewState.promptSeed = Number(result.problem_seed);
        }
        if (Number.isInteger(Number(result.number_seed)) && Number(result.number_seed) > 0) {
            activePreviewState.numberSeed = Number(result.number_seed);
        } else if (activePreviewState.promptSeed) {
            activePreviewState.numberSeed = activePreviewState.promptSeed;
        }
        renderSkillPreviewPayload(result);
    } catch (error) {
        if (version !== activePreviewState.requestVersion) return;
        body.innerHTML = '';
        const err = document.createElement('p');
        err.className = 'qprev-status is-error';
        err.textContent = error.message || 'Could not generate sample question.';
        body.appendChild(err);
    }
}

function openSkillPreviewModal(topicId, options = {}) {
    const dialog = document.getElementById('question-preview-dialog');
    const skill = resolveBaseSkillForPreview(topicId);
    if (!dialog || !skill) return;

    const variants = getSkillPreviewVariants(skill);
    if (!variants.length) return;

    const existingBlock = options.blockId
        ? assessmentBlocks.find(item => item.id === options.blockId) || null
        : null;

    const wantFrq = Boolean(options.isFrq);
    const wantDiff = options.difficulty === 'challenge'
        ? 'challenge'
        : (options.difficulty === 'advanced' ? 'advanced' : 'standard');
    const initialVariant = variants.find(v => v.isFrq === wantFrq && v.difficulty === wantDiff)
        || variants.find(v => v.topicId === topicId)
        || variants[0];

    const initialMode = normalizeBlockVariationMode(existingBlock?.variation_mode || options.variation_mode);
    const parsedPromptSeed = Number(existingBlock?.problem_seed ?? options.problem_seed);
    const parsedNumberSeed = Number(existingBlock?.number_seed ?? options.number_seed);
    const initialPromptSeed = Number.isInteger(parsedPromptSeed) && parsedPromptSeed > 0 ? parsedPromptSeed : null;
    const initialNumberSeed = Number.isInteger(parsedNumberSeed) && parsedNumberSeed > 0 ? parsedNumberSeed : initialPromptSeed;

    activePreviewState = {
        skill,
        variants,
        activeVariant: initialVariant,
        showAnswerKey: false,
        notation: getPreviewNotation(options.notation),
        requestVersion: activePreviewState.requestVersion,
        lastData: null,
        editingBlockId: existingBlock ? existingBlock.id : null,
        variationMode: initialMode,
        promptSeed: initialPromptSeed,
        numberSeed: initialNumberSeed
    };

    const titleEl = document.getElementById('question-preview-title');
    const catEl = document.getElementById('question-preview-category');
    const notEl = document.getElementById('question-preview-notation');
    const keyBtn = document.getElementById('question-preview-key-btn');
    const resetBtn = document.getElementById('question-preview-reset-btn');
    const renumberBtn = document.getElementById('question-preview-renumber-btn');
    const variationSelect = document.getElementById('question-preview-variation-select');
    if (titleEl) titleEl.textContent = skill.title;
    if (catEl) catEl.textContent = skill.topic || '';
    if (notEl) {
        notEl.textContent = skill.notation ? `\\(${skill.notation}\\)` : '';
        notEl.style.display = skill.notation ? 'inline-block' : 'none';
        triggerKaTeX(notEl);
    }
    if (keyBtn) {
        keyBtn.setAttribute('aria-pressed', 'false');
        keyBtn.textContent = '🔑 Show Answer Key';
    }
    const hideStaticCustomControls = Boolean(skill.isCustomQuestion && !skill.has_variables);
    if (variationSelect) {
        variationSelect.style.display = hideStaticCustomControls ? 'none' : '';
        variationSelect.value = hideStaticCustomControls ? 'random' : initialMode;
        variationSelect.onchange = () => {
            activePreviewState.variationMode = normalizeBlockVariationMode(variationSelect.value);
        };
    }
    renderPreviewTabs();

    const closeBtn = document.getElementById('question-preview-close-btn');
    const resampleBtn = document.getElementById('question-preview-resample-btn');
    const addBtn = document.getElementById('question-preview-add-btn');
    if (resampleBtn) resampleBtn.style.display = hideStaticCustomControls ? 'none' : '';
    if (renumberBtn) renumberBtn.style.display = hideStaticCustomControls ? 'none' : '';
    if (closeBtn) closeBtn.onclick = () => dialog.close();
    if (resampleBtn) resampleBtn.onclick = () => loadSkillPreviewSample();
    if (renumberBtn) renumberBtn.onclick = () => loadSkillPreviewSample({ keepPrompt: true });
    if (resetBtn) resetBtn.onclick = () => resetPreviewInputs();
    if (keyBtn) {
        keyBtn.onclick = () => {
            activePreviewState.showAnswerKey = !activePreviewState.showAnswerKey;
            syncPreviewAnswerKeyVisibility();
        };
    }
    if (addBtn) {
        addBtn.onclick = () => {
            const v = activePreviewState.activeVariant;
            if (!v || !activePreviewState.skill) return;
            const vMode = hideStaticCustomControls
                ? 'random'
                : normalizeBlockVariationMode(variationSelect?.value || activePreviewState.variationMode);
            const pSeed = vMode === 'random' ? null : (activePreviewState.promptSeed || generateClientProblemSeed());
            const nSeed = vMode === 'same_prompt_same_numbers' ? (activePreviewState.numberSeed || pSeed) : null;
            if (activePreviewState.editingBlockId) {
                const targetBlock = assessmentBlocks.find(item => item.id === activePreviewState.editingBlockId);
                if (targetBlock) {
                    targetBlock.topic = v.topicId;
                    targetBlock.reading_difficulty = v.difficulty;
                    targetBlock.variation_mode = vMode;
                    targetBlock.problem_seed = pSeed;
                    targetBlock.number_seed = nSeed;
                    if (activePreviewState.skill.isCustomQuestion) {
                        targetBlock.custom_question_type = activePreviewState.skill.custom_question_type;
                        targetBlock.has_variables = activePreviewState.skill.has_variables;
                    }
                    if (v.isFrq && !targetBlock.frq_retry_mode) {
                        targetBlock.frq_retry_mode = 'revision';
                    }
                    renderBlocksList();
                    window.showToast?.('Updated question block.', { type: 'success' });
                }
                dialog.close();
                return;
            }
            addSkillBlock(v.topicId, activePreviewState.skill.title, v.difficulty, v.isFrq, {
                variation_mode: vMode,
                problem_seed: pSeed,
                number_seed: nSeed,
                ...(activePreviewState.skill.isCustomQuestion ? {
                    custom_question_type: activePreviewState.skill.custom_question_type,
                    has_variables: activePreviewState.skill.has_variables
                } : {})
            });
            window.showToast?.(`Added ${activePreviewState.skill.title} (${v.label}) to assignment.`, { type: 'success' });
            dialog.close();
        };
    }
    dialog.onclick = event => {
        if (event.target === dialog) dialog.close();
    };
    if (!dialog.open) dialog.showModal();
    loadSkillPreviewSample({ useInitialSeed: Boolean(initialPromptSeed && initialMode !== 'random') });
}

window.addEventListener('load', () => {
    initializeBuilder().catch(error => {
        console.error('Could not initialize assignment builder:', error);
        showBuilderError(error.message || 'Could not load the assignment builder.');
    });
});
