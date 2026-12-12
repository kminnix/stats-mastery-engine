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
    assessmentBlocks = blocks.map((block, index) => ({
        ...block,
        source_block_id: block.source_block_id || block.id,
        id: `correction_${Date.now()}_${index}`,
        count: Number(block.count) || 1,
        mode: 'mastery',
        required_passes: passes,
        required_clean_passes: passes,
        recovery_mode: 'second_chance',
        max_attempts: 6
    }));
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
    labels.forEach((label, index) => ASSESSABLE_SKILLS.push({
        ...parent, id: `step__${parentId}__${index + 1}`, title: `${parent.title}: ${label}`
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

function renderCatalog() {
    const container = document.getElementById('builder-catalog-categories');
    container.replaceChildren();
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
            const title = document.createElement('div');
            title.textContent = skill.title;
            info.append(title);
            const actions = document.createElement('div');
            actions.className = 'catalog-level-actions';
            const addButton = (label, className, difficulty, topicId = skill.id, isFrq = false) => {
                const button = document.createElement('button');
                button.type = 'button';
                button.className = className;
                button.textContent = label;
                button.addEventListener('click', () =>
                    addSkillBlock(topicId, skill.title, difficulty, isFrq)
                );
                actions.appendChild(button);
            };
            const frqTopicId = FRQ_TOPIC_MAP[skill.id];
            if (skill.id === 'frq_eda_graphs') {
                addButton('+ FRQ Compute', 'btn-secondary btn-sm', 'standard', skill.id, true);
                addButton('+ FRQ Apply', 'btn-primary btn-sm', 'advanced', skill.id, true);
            } else if (frqTopicId) {
                row.classList.add('catalog-frq-modes');
                addButton('+ Compute', 'btn-secondary btn-sm', 'standard');
                addButton('+ Apply', 'btn-primary btn-sm', 'advanced');
                addButton('+ FRQ Compute', 'btn-secondary btn-sm', 'standard', frqTopicId, true);
                addButton('+ FRQ Apply', 'btn-primary btn-sm', 'advanced', frqTopicId, true);
            } else if (supportsAdvancedReading(skill.id)) {
                addButton('+ Compute', 'btn-secondary btn-sm', 'standard');
                addButton('+ Apply', 'btn-primary btn-sm', 'advanced');
            } else {
                addButton('+ Compute', 'btn-primary btn-sm', 'standard');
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
        category.style.display = visible ? '' : 'none';
        if (query && visible) category.open = true;
        if (!query) category.open = true;
    });
}

const expandedBlockIds = new Set();

function selectedClassToolPolicy() {
    const selected = currentClasses.find(item => String(item.id) === document.getElementById('class-select').value);
    return selected?.tool_policy || {};
}

function getClassAssignmentDefaults() {
    const tp = selectedClassToolPolicy();
    const rawMode = tp.default_assignment_mode || 'scaffold';
    const isLegacyMastery = rawMode === 'mastery';
    return {
        mode: isLegacyMastery ? 'scaffold' : (['all_hints', 'scaffold', 'no_hints'].includes(rawMode) ? rawMode : 'scaffold'),
        guidance_mode: tp.default_assignment_guidance_mode || 'fading',
        required_solo_solves: Math.min(5, Math.max(1, parseInt(tp.default_guided_required_solo, 10) || (isLegacyMastery ? 2 : 1))),
        guided_credit_mode: tp.default_guided_credit_mode || (isLegacyMastery ? 'equal_share' : 'percent'),
        guided_credit_pct: Number.isFinite(Number(tp.default_guided_credit_pct)) ? Math.min(100, Math.max(0, Number(tp.default_guided_credit_pct))) : 50,
        on_solo_miss: tp.default_guided_on_solo_miss || (isLegacyMastery ? 'student_choice' : 'auto_hints'),
        safety_net_solo_attempts: tp.default_guided_safety_net === undefined ? (isLegacyMastery ? null : 2) : tp.default_guided_safety_net,
        max_attempts: tp.default_guided_max_attempts ? Math.min(25, Math.max(1, parseInt(tp.default_guided_max_attempts, 10))) : null
    };
}

function getAssignmentDefaultsFromUI() {
    const mode = document.getElementById('default-block-mode')?.value || 'scaffold';
    const guidance_mode = document.getElementById('default-hint-style')?.value || 'fading';
    const required_solo_solves = Math.min(5, Math.max(1, parseInt(document.getElementById('default-solo-solves')?.value, 10) || 1));
    const guided_credit_mode = document.getElementById('default-guided-credit-mode')?.value || 'percent';
    const rawPct = parseInt(document.getElementById('default-guided-credit-pct')?.value, 10);
    const guided_credit_pct = Number.isInteger(rawPct) ? Math.min(100, Math.max(0, rawPct)) : 50;
    const on_solo_miss = document.getElementById('default-on-solo-miss')?.value || 'auto_hints';
    const rawSafety = document.getElementById('default-safety-net')?.value || '2';
    const safety_net_solo_attempts = rawSafety === 'none' ? null : Math.min(10, Math.max(1, parseInt(rawSafety, 10) || 2));
    const rawMax = (document.getElementById('default-max-attempts')?.value || '').trim();
    const parsedMax = rawMax === '' ? null : parseInt(rawMax, 10);
    const max_attempts = Number.isInteger(parsedMax) && parsedMax >= 1 ? Math.min(25, parsedMax) : null;
    return {
        mode,
        guidance_mode,
        required_solo_solves,
        guided_credit_mode,
        guided_credit_pct,
        on_solo_miss,
        safety_net_solo_attempts,
        max_attempts
    };
}

function setAssignmentDefaultsUI(defaults) {
    const d = defaults || getClassAssignmentDefaults();
    const normMode = d.mode === 'mastery' ? 'scaffold' : (d.mode || 'scaffold');
    const setVal = (id, val) => { const el = document.getElementById(id); if (el) el.value = val; };
    setVal('default-block-mode', normMode);
    setVal('default-hint-style', d.guidance_mode || 'fading');
    setVal('default-solo-solves', String(d.required_solo_solves ?? d.required_passes ?? 1));
    setVal('default-guided-credit-mode', d.guided_credit_mode || 'percent');
    setVal('default-guided-credit-pct', String(d.guided_credit_pct ?? 50));
    setVal('default-on-solo-miss', d.on_solo_miss || 'auto_hints');
    const safetyVal = d.safety_net_solo_attempts === undefined ? 2 : d.safety_net_solo_attempts;
    setVal('default-safety-net', safetyVal === null ? 'none' : String(safetyVal));
    setVal('default-max-attempts', d.max_attempts ? String(d.max_attempts) : '');
    syncAssignmentDefaultsVisibility();
}

function syncAssignmentDefaultsVisibility() {
    const isTest = document.getElementById('assessment-type')?.value === 'test';
    const panel = document.getElementById('assignment-progression-defaults');
    if (panel) panel.style.display = isTest ? 'none' : '';
    const mode = document.getElementById('default-block-mode')?.value || 'scaffold';
    document.querySelectorAll('#assignment-progression-defaults .guided-default-only').forEach(el => {
        el.style.display = mode === 'scaffold' ? '' : 'none';
    });
    const creditMode = document.getElementById('default-guided-credit-mode')?.value || 'percent';
    const pctEl = document.getElementById('default-guided-credit-pct');
    if (pctEl) pctEl.style.display = creditMode === 'percent' ? '' : 'none';
}

function applyBuilderPreset(presetName) {
    if (presetName === 'mastery') {
        setAssignmentDefaultsUI({
            mode: 'scaffold',
            guidance_mode: 'fading',
            required_solo_solves: 2,
            guided_credit_mode: 'equal_share',
            guided_credit_pct: 33,
            on_solo_miss: 'student_choice',
            safety_net_solo_attempts: null,
            max_attempts: null
        });
    } else if (presetName === 'practice') {
        setAssignmentDefaultsUI({
            ...getAssignmentDefaultsFromUI(),
            mode: 'all_hints'
        });
    } else {
        setAssignmentDefaultsUI({
            mode: 'scaffold',
            guidance_mode: 'fading',
            required_solo_solves: 1,
            guided_credit_mode: 'percent',
            guided_credit_pct: 50,
            on_solo_miss: 'auto_hints',
            safety_net_solo_attempts: 2,
            max_attempts: null
        });
    }
    applyDefaultBlockMode();
}
window.applyBuilderPreset = applyBuilderPreset;

function defaultBlockMode() {
    if (document.getElementById('assessment-type').value === 'test') return 'no_hints';
    return getAssignmentDefaultsFromUI().mode;
}

function defaultGuidanceMode() {
    if (document.getElementById('assessment-type').value === 'test') {
        return selectedClassToolPolicy().default_test_guidance_mode || 'independent';
    }
    return getAssignmentDefaultsFromUI().guidance_mode || 'fading';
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
    const solo = Math.min(5, Math.max(1, parseInt(block.required_solo_solves ?? block.required_passes ?? block.required_clean_passes, 10) || defaults.required_solo_solves));
    return {
        ...block,
        mode: normMode,
        guidance_mode: block.guidance_mode || defaults.guidance_mode,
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
        return `Assessment Mode (No Hints) · ${effective.count} Q`;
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
            } else {
                block.mode = defaults.mode;
                block.guidance_mode = defaults.guidance_mode;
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

function addSkillBlock(skillId, title, difficulty = 'standard', isFrq = false) {
    const isTest = document.getElementById('assessment-type').value === 'test';
    const defaults = isTest ? null : getAssignmentDefaultsFromUI();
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
        test_submission_mode: defaultTestSubmissionMode(),
        testSubmissionModeIsDefault: true,
        test_reveal_after_exhausted: defaultTestRevealAfterExhausted(),
        testRevealIsDefault: true,
        reading_difficulty: supportsAdvancedReading(skillId) && difficulty === 'advanced'
            ? 'advanced'
            : 'standard',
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

        const title = document.createElement('span');
        title.className = 'problem-block-title';
        title.textContent = block.title;

        const skill = ASSESSABLE_SKILLS.find(item =>
            item.id === (block.topic === 'eda_graphs' ? 'eda_graph_compare' : block.topic));

        const levelBadge = document.createElement('span');
        if (supportsAdvancedReading(block.topic)) {
            levelBadge.className = `level-pill${block.reading_difficulty === 'advanced' ? ' level-2' : ''}`;
            const frq = block.topic.startsWith('frq_') ? 'FRQ ' : '';
            levelBadge.textContent = `(${frq}${block.reading_difficulty === 'advanced' ? 'Apply' : 'Compute'})`;
        }

        const notation = document.createElement('span');
        notation.className = 'math-pill';
        notation.textContent = skill ? `\\(${skill.notation}\\)` : '';

        const modeBadge = document.createElement('span');
        const modeLabels = {
            scaffold: ['mode-badge-scaffold', 'Guided → Independent'],
            no_hints: ['mode-badge-test', 'Assessment'],
            all_hints: ['', 'Practice']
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
        if (supportsAdvancedReading(block.topic)) header.appendChild(levelBadge);
        header.append(notation, modeBadge, actions);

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

        if (block.allow_frq_conclusion) {
            const frqPill = document.createElement('span');
            frqPill.className = 'block-summary-pill';
            frqPill.textContent = '✍️ Guided FRQ Conclusion';
            summaryRow.appendChild(frqPill);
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
                    ['all_hints', '📘 Practice (Hints ON until solved)'],
                    ['no_hints', '📝 Assessment Mode (No Hints)']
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
            }

            const guidanceLabel = document.createElement('label');
            guidanceLabel.textContent = 'Hint Style: ';
            const guidance = document.createElement('select');
            [
                ['fading', 'Scaffolded Fading'],
                ['walkthrough', 'Guided Walkthrough'],
                ['independent', 'Independent / Minimal']
            ].forEach(([value, label]) => guidance.add(new Option(label, value)));
            guidance.value = eff.guidance_mode || defaultGuidanceMode();
            guidance.addEventListener('change', () => {
                markBlockCustomized(block);
                block.guidance_mode = guidance.value;
                block.guidanceIsDefault = false;
                renderBlocksList();
            });
            guidanceLabel.appendChild(guidance);
            controls.appendChild(guidanceLabel);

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

            if (block.topic.startsWith('frq_')) {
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

            drawer.appendChild(controls);

            // Guided -> Independent progression controls inside drawer
            if (!isTest && eff.mode === 'scaffold') {
                const guidedRow = document.createElement('div');
                guidedRow.className = 'problem-block-controls';

                const soloLabel = document.createElement('label');
                soloLabel.textContent = 'Solo Solves (X): ';
                const soloSelect = document.createElement('select');
                soloSelect.id = `required-passes-${block.id}`;
                for (let n = 1; n <= 5; n += 1) soloSelect.add(new Option(`${n} Solo`, String(n)));
                soloSelect.value = String(eff.required_solo_solves || 1);
                soloSelect.addEventListener('change', () => {
                    markBlockCustomized(block);
                    updateBlockCleanPasses(block.id, soloSelect.value);
                    renderBlocksList();
                });
                soloLabel.appendChild(soloSelect);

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
                const safetySelect = document.createElement('select');
                [
                    ['2', 'After 2 solo → 100%'],
                    ['3', 'After 3 solo → 100%'],
                    ['4', 'After 4 solo → 100%'],
                    ['none', 'Off (Must solve X solo)']
                ].forEach(([val, txt]) => safetySelect.add(new Option(txt, val)));
                safetySelect.value = eff.safety_net_solo_attempts === null ? 'none' : String(eff.safety_net_solo_attempts ?? 2);
                safetySelect.addEventListener('change', () => {
                    markBlockCustomized(block);
                    block.safety_net_solo_attempts = safetySelect.value === 'none' ? null : parseInt(safetySelect.value, 10);
                    renderBlocksList();
                });
                safetyLabel.appendChild(safetySelect);

                const maxLabel = document.createElement('label');
                maxLabel.textContent = 'Max Solo Attempts: ';
                const maxInput = document.createElement('input');
                maxInput.type = 'number';
                maxInput.id = `max-attempts-${block.id}`;
                maxInput.min = '1';
                maxInput.max = '25';
                maxInput.placeholder = 'Unlimited';
                maxInput.value = eff.max_attempts ? String(eff.max_attempts) : '';
                maxInput.addEventListener('change', () => {
                    markBlockCustomized(block);
                    updateBlockMaxAttempts(block.id, maxInput.value);
                    renderBlocksList();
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
        const clamped = Math.min(5, Math.max(1, parsed));
        block.required_solo_solves = clamped;
        block.required_clean_passes = clamped;
        block.required_passes = clamped;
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
        block.max_attempts = Math.min(25, Math.max(1, parsed));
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
    setAssignmentDefaultsUI(getClassAssignmentDefaults());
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
            const safeMaxAttempts = Number.isInteger(parsedMax) && parsedMax >= 1 ? Math.min(25, parsedMax) : null;
            const solo = Math.min(5, Math.max(1, parseInt(eff.required_solo_solves ?? eff.required_passes, 10) || 1));
            return {
                ...cleanBlock,
                id: block.id,
                topic: block.topic,
                title: block.title,
                count: eff.mode === 'scaffold' && type !== 'test' ? 1 : (parseInt(block.count, 10) || 1),
                mode: eff.mode,
                is_custom: Boolean(block.is_custom),
                reading_difficulty: block.reading_difficulty || 'standard',
                guidance_mode: eff.guidance_mode || defaultGuidanceMode(),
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
                        : Math.min(10, Math.max(1, parseInt(eff.safety_net_solo_attempts, 10) || 2)),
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
            guidance_mode: block.guidance_mode,
            ...(type === 'test' ? {
                test_submission_mode: block.test_submission_mode,
                test_reveal_after_exhausted: block.test_reveal_after_exhausted
            } : {}),
            qInBlock: index,
            allow_hints: type === 'test_correction' || (type !== 'test' &&
                (block.mode === 'all_hints' || (['scaffold', 'mastery'].includes(block.mode) && index === 0))),
            allow_frq_conclusion: Boolean(block.allow_frq_conclusion),
            frq_retry_mode: block.frq_retry_mode || (block.topic.startsWith('frq_') ? 'revision' : null)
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
    setAssignmentDefaultsUI(getClassAssignmentDefaults());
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
[
    'default-block-mode',
    'default-hint-style',
    'default-solo-solves',
    'default-guided-credit-mode',
    'default-guided-credit-pct',
    'default-on-solo-miss',
    'default-safety-net',
    'default-max-attempts'
].forEach(id => {
    const el = document.getElementById(id);
    if (el) el.addEventListener('change', () => applyDefaultBlockMode());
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
        document.getElementById('correction-policy-select').value = assessment.config?.correction_policy || 'separate';
        document.getElementById('recovery-pct').value = assessment.config?.recovery_pct ?? 50;
        if (assessment.config?.assignment_defaults) {
            setAssignmentDefaultsUI(assessment.config.assignment_defaults);
        } else {
            syncAssignmentDefaultsVisibility();
        }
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

window.addEventListener('load', () => {
    initializeBuilder().catch(error => {
        console.error('Could not initialize assignment builder:', error);
        showBuilderError(error.message || 'Could not load the assignment builder.');
    });
});
