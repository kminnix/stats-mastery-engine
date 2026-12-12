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

function selectedClassToolPolicy() {
    const selected = currentClasses.find(item => String(item.id) === document.getElementById('class-select').value);
    return selected?.tool_policy || {};
}

function defaultBlockMode() {
    return document.getElementById('assessment-type').value === 'test' ? 'no_hints' : 'all_hints';
}

function defaultGuidanceMode() {
    if (document.getElementById('assessment-type').value === 'test') {
        return selectedClassToolPolicy().default_test_guidance_mode || 'independent';
    }
    return 'fading';
}

function defaultTestSubmissionMode() {
    return selectedClassToolPolicy().default_test_submission_mode || 'whole_question';
}

function defaultTestRevealAfterExhausted() {
    return Boolean(selectedClassToolPolicy().default_test_reveal_after_exhausted);
}

function applyDefaultBlockMode() {
    const defaultMode = defaultBlockMode();
    const previousDefault = defaultMode === 'no_hints' ? 'all_hints' : 'no_hints';
    const guidanceDefault = defaultGuidanceMode();
    const subModeDefault = defaultTestSubmissionMode();
    const revealDefault = defaultTestRevealAfterExhausted();
    assessmentBlocks.forEach(block => {
        if (block.mode === previousDefault && block.modeIsDefault !== false) {
            block.mode = defaultMode;
        }
        if (block.guidanceIsDefault !== false) {
            block.guidance_mode = guidanceDefault;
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

function addSkillBlock(skillId, title, difficulty = 'standard', isFrq = false) {
    assessmentBlocks.push({
        id: `blk_${Date.now()}_${Math.random().toString(36).substr(2, 4)}`,
        topic: skillId,
        title,
        count: 1,
        mode: defaultBlockMode(),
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
        required_passes: defaultMasteryPasses(),
        required_clean_passes: defaultMasteryPasses(),
        max_step_attempts: null,
        allow_frq_conclusion: false
    });
    renderBlocksList();
}

function getTotalQuestionCount() {
    return assessmentBlocks.reduce((total, block) => total + block.count, 0);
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

    assessmentBlocks.forEach((block, index) => {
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
            scaffold: ['mode-badge-scaffold', 'Scaffolded'],
            mastery: ['mode-badge-mastery', 'Mastery'],
            no_hints: ['mode-badge-test', 'Assessment'],
            all_hints: ['', 'Guided']
        };
        const [modeClass, modeText] = modeLabels[block.mode] || modeLabels.no_hints;
        modeBadge.className = `mode-badge ${modeClass}`;
        modeBadge.textContent = modeText;
        const actions = document.createElement('div');
        actions.className = 'block-actions';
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

        const controls = document.createElement('div');
        controls.className = 'problem-block-controls';
        const countLabel = document.createElement('label');
        countLabel.textContent = 'Questions: ';
        const count = document.createElement('input');
        count.id = `count-block-${block.id}`;
        count.type = 'number';
        count.min = '1';
        count.max = '50';
        count.value = String(block.count);
        count.addEventListener('input', () => updateBlockCount(block.id, count.value));
        countLabel.appendChild(count);

        const modeLabel = document.createElement('label');
        modeLabel.textContent = 'Mode: ';
        const mode = document.createElement('select');
        mode.id = `mode-block-${block.id}`;
        [
            ['no_hints', '📝 Assessment Mode (No Hints)'],
            ['all_hints', '📘 Practice (Guidance permitted)'],
            ['scaffold', '🎓 Scaffold (1st Hint ON, 2nd Hint OFF; Retry on mistake)'],
            ['mastery', '🎯 Mastery Loop (Must solve clean with Hint OFF)']
        ].forEach(([value, label]) => {
            const option = document.createElement('option');
            option.value = value;
            option.textContent = label;
            option.selected = block.mode === value;
            mode.appendChild(option);
        });
        mode.addEventListener('change', () => updateBlockMode(block.id, mode.value));
        modeLabel.appendChild(mode);
        const guidanceLabel = document.createElement('label');
        guidanceLabel.textContent = 'Blueprint Guidance: ';
        const guidance = document.createElement('select');
        [
            ['walkthrough', 'Guided Walkthrough'],
            ['fading', 'Scaffolded Fading'],
            ['independent', 'Independent / Mastery']
        ].forEach(([value, label]) => guidance.add(new Option(label, value)));
        guidance.value = block.guidance_mode || defaultGuidanceMode();
        guidance.addEventListener('change', () => {
            block.guidance_mode = guidance.value;
            block.guidanceIsDefault = false;
        });
        guidanceLabel.appendChild(guidance);
        guidanceLabel.title = 'Controls whether students see Blueprint Guidance on this block (Assessments default to your Class Settings choice).';
        const stepAttemptsLabel = document.createElement('label');
        stepAttemptsLabel.textContent = 'Max Tries/Step: ';
        const stepAttemptsInput = document.createElement('input');
        stepAttemptsInput.type = 'number';
        stepAttemptsInput.id = `max-step-attempts-${block.id}`;
        stepAttemptsInput.min = '1';
        stepAttemptsInput.max = '5';
        stepAttemptsInput.step = '1';
        stepAttemptsInput.value = String(block.max_step_attempts || '');
        stepAttemptsInput.placeholder = 'Auto (2 typed / 1 MC)';
        stepAttemptsInput.addEventListener('input', () =>
            updateBlockStepAttempts(block.id, stepAttemptsInput.value)
        );
        stepAttemptsLabel.appendChild(stepAttemptsInput);
        controls.append(countLabel, modeLabel, guidanceLabel, stepAttemptsLabel);
        if (document.getElementById('assessment-type').value === 'test') {
            const checkModeLabel = document.createElement('label');
            checkModeLabel.textContent = 'Check Mode: ';
            const checkMode = document.createElement('select');
            checkMode.id = `test-sub-mode-${block.id}`;
            checkMode.add(new Option('Whole Question', 'whole_question'));
            checkMode.add(new Option('Step-by-Step', 'step_by_step'));
            checkMode.value = block.test_submission_mode || defaultTestSubmissionMode();
            checkMode.addEventListener('change', () => {
                block.test_submission_mode = checkMode.value;
                block.testSubmissionModeIsDefault = false;
            });
            checkModeLabel.appendChild(checkMode);
            checkModeLabel.title = 'Whole Question checks all steps together and lets students retry incorrect steps; Step-by-Step checks one step at a time.';

            const revealLabel = document.createElement('label');
            revealLabel.textContent = 'After Tries Exhausted: ';
            const revealSelect = document.createElement('select');
            revealSelect.id = `test-reveal-exhausted-${block.id}`;
            revealSelect.add(new Option('Strict (No Reveal)', 'false'));
            revealSelect.add(new Option('Reveal Step Answer', 'true'));
            revealSelect.value = (block.test_reveal_after_exhausted ?? defaultTestRevealAfterExhausted()) ? 'true' : 'false';
            revealSelect.addEventListener('change', () => {
                block.test_reveal_after_exhausted = revealSelect.value === 'true';
                block.testRevealIsDefault = false;
            });
            revealLabel.appendChild(revealSelect);
            revealLabel.title = 'Optional: reveal a step answer only after all attempts are used (0 credit) so students can continue multi-step calculations.';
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
            frq.addEventListener('change', () => { block.allow_frq_conclusion = frq.checked; });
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

        const adaptive = document.createElement('div');
        adaptive.className = 'loop-indicator';
        adaptive.textContent = block.mode === 'scaffold'
            ? 'Adaptive: Miss unassisted → extra problem with Hint ON'
            : block.mode === 'mastery'
                ? 'Adaptive: Repeats until answered correctly with Hint OFF'
                : block.mode === 'all_hints'
                    ? 'Practice: Blueprint Guidance controls hints'
                    : 'Independent: Hints OFF for every question';
        adaptive.textContent += ' Existing no-hints and unassisted phases override Blueprint Guidance.';
        const masteryLimit = document.createElement('div');
        masteryLimit.id = `mastery-limit-wrap-${block.id}`;
        masteryLimit.style.cssText = `display: ${block.mode === 'mastery' ? 'flex' : 'none'}; align-items: center; gap: 6px; font-size: 0.85rem; color: #475569; margin-top: 6px;`;
        const limitLabel = document.createElement('span');
        limitLabel.textContent = 'Max Attempts per Student:';
        const limitInput = document.createElement('input');
        limitInput.type = 'number';
        limitInput.id = `max-attempts-${block.id}`;
        limitInput.min = '2';
        limitInput.max = '15';
        limitInput.value = String(block.max_attempts || 4);
        limitInput.style.cssText = 'width: 50px; text-align: center; padding: 3px 6px; border: 1px solid #cbd5e1; border-radius: 4px;';
        limitInput.addEventListener('input', () => updateBlockMaxAttempts(block.id, limitInput.value));
        const limitHelp = document.createElement('span');
        limitHelp.style.cssText = 'font-size: 0.75rem; color: #64748b;';
        limitHelp.textContent = '(Prevents endless looping)';
        masteryLimit.append(limitLabel, limitInput, limitHelp);
        const thresholdWrap = document.createElement('div');
        thresholdWrap.id = `mastery-threshold-wrap-${block.id}`;
        thresholdWrap.style.cssText = `display: ${block.mode === 'mastery' ? 'flex' : 'none'}; align-items: center; gap: 6px; font-size: 0.85rem; color: #475569; margin-top: 6px;`;
        const thresholdLabel = document.createElement('span');
        thresholdLabel.textContent = 'Required Unassisted Passes:';
        const thresholdInput = document.createElement('input');
        thresholdInput.type = 'number';
        thresholdInput.id = `required-passes-${block.id}`;
        thresholdInput.min = '1';
        thresholdInput.max = '5';
        thresholdInput.value = String(block.required_passes || block.required_clean_passes || defaultMasteryPasses());
        thresholdInput.style.cssText = 'width: 50px; text-align: center; padding: 3px 6px; border: 1px solid #cbd5e1; border-radius: 4px;';
        thresholdInput.addEventListener('input', () => updateBlockCleanPasses(block.id, thresholdInput.value));
        const thresholdHelp = document.createElement('span');
        thresholdHelp.style.cssText = 'font-size: 0.75rem; color: #64748b;';
        thresholdHelp.textContent = '(Unhinted correct answers needed to master)';
        thresholdWrap.append(thresholdLabel, thresholdInput, thresholdHelp);
        card.append(header, controls, adaptive, masteryLimit, thresholdWrap);
        container.appendChild(card);
    });
    triggerKaTeX(container);
}

function updateBlockCleanPasses(blockId, value) {
    const block = assessmentBlocks.find(item => item.id === blockId);
    const parsed = parseInt(value, 10);
    if (block && Number.isInteger(parsed)) {
        block.required_clean_passes = Math.min(5, Math.max(1, parsed));
        block.required_passes = block.required_clean_passes;
        const input = document.getElementById(`required-passes-${blockId}`);
        if (input && parsed !== block.required_clean_passes) input.value = String(block.required_clean_passes);
    }
}

function updateBlockMaxAttempts(blockId, value) {
    const block = assessmentBlocks.find(item => item.id === blockId);
    const parsed = parseInt(value, 10);
    if (block && Number.isInteger(parsed)) {
        block.max_attempts = Math.min(15, Math.max(2, parsed));
        const input = document.getElementById(`max-attempts-${blockId}`);
        if (input && parsed !== block.max_attempts) input.value = String(block.max_attempts);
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
    block.count = Math.min(50, Math.max(block.mode === 'scaffold' || block.mode === 'mastery' ? 2 : 1, parsed));
    const input = document.getElementById(`count-block-${blockId}`);
    if (input && parsed !== block.count) input.value = String(block.count);
    updateBlockTotals();
}

function updateBlockMode(blockId, newMode) {
    const block = assessmentBlocks.find(item => item.id === blockId);
    if (!block || !['no_hints', 'all_hints', 'scaffold', 'mastery'].includes(newMode)) return;
    block.mode = newMode;
    block.modeIsDefault = false;
    if ((newMode === 'scaffold' || newMode === 'mastery') && block.count < 2) block.count = 2;
    if (newMode === 'mastery' && !block.max_attempts) block.max_attempts = 4;
    if (newMode === 'mastery' && !block.required_clean_passes) block.required_clean_passes = defaultMasteryPasses();
    const countInput = document.getElementById(`count-block-${blockId}`);
    if (countInput) countInput.value = String(block.count);
    const masteryLimit = document.getElementById(`mastery-limit-wrap-${blockId}`);
    if (masteryLimit) masteryLimit.style.display = newMode === 'mastery' ? 'flex' : 'none';
    const thresholdWrap = document.getElementById(`mastery-threshold-wrap-${blockId}`);
    if (thresholdWrap) thresholdWrap.style.display = newMode === 'mastery' ? 'flex' : 'none';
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
    const config = {
        ...(editingAssessment?.config || {}),
        access_code: type === 'test' ? document.getElementById('test-access-code').value.trim() || null : null,
        time_limit_minutes: type === 'test' ? timeLimitMinutes : null,
        ...(type === 'test_correction' ? {
            corrections_scope: document.getElementById('corrections-scope-select').value,
            correction_policy: correctionPolicy,
            recovery_pct: recoveryPct
        } : {}),
        tool_policy: Object.fromEntries([...document.querySelectorAll('#assessment-tool-policy input')]
            .map(input => [input.dataset.tool, input.checked])),
        blocks: assessmentBlocks.map(block => {
            const {
                modeIsDefault, guidanceIsDefault, testSubmissionModeIsDefault, testRevealIsDefault,
                ...cleanBlock
            } = block;
            return {
                ...cleanBlock,
                id: block.id,
                topic: block.topic,
                title: block.title,
                count: parseInt(block.count, 10) || 1,
                mode: block.mode,
                reading_difficulty: block.reading_difficulty || 'standard',
                guidance_mode: block.guidance_mode || defaultGuidanceMode(),
                ...(type === 'test' ? {
                    test_submission_mode: block.test_submission_mode || defaultTestSubmissionMode(),
                    test_reveal_after_exhausted: Boolean(block.test_reveal_after_exhausted ?? defaultTestRevealAfterExhausted())
                } : {}),
                ...(block.topic.startsWith('reg_') && block.notation_style ? { notation_style: block.notation_style } : {}),
                max_attempts: parseInt(block.max_attempts, 10) || 4,
                required_passes: parseInt(block.required_passes || block.required_clean_passes, 10) || defaultMasteryPasses(),
                required_clean_passes: parseInt(block.required_passes || block.required_clean_passes, 10) || defaultMasteryPasses(),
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
                allow_hints: type === 'test_correction' || assessmentBlocks.some(block => block.mode !== 'no_hints'),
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
        updateCorrectionFields();
        assessmentBlocks = Array.isArray(assessment.config?.blocks)
            ? assessment.config.blocks.map(block => ({
                ...block,
                modeIsDefault: false,
                guidanceIsDefault: false,
                testSubmissionModeIsDefault: false,
                testRevealIsDefault: false
            }))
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
