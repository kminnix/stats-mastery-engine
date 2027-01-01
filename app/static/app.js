document.addEventListener('wheel', window.preventNumberInputWheel, { passive: false });

const STORAGE_KEY = 'qederam_state_v1';
const ACTIVE_SESSION_KEY = 'qederam_active_session_v1';
const ACTIVE_SESSION_VERSION = 2;
const TASK_PROBLEM_CONTEXT_VERSION = 2;
const GUIDED_BLUEPRINTS_KEY = 'qederam_guided_blueprints';
const urlParams = new URLSearchParams(window.location.search);
let taskId = urlParams.get('task_id');
const touchedAnswerControls = new WeakSet();
const missingAnswerMessage =
    'Please answer every required field (including any untouched 0 boxes) before verifying.';

function evaluateMathInput(rawStringOrLatex) {
    if (!rawStringOrLatex || !rawStringOrLatex.trim()) return NaN;
    const raw = rawStringOrLatex.trim();
    const percentCount = (raw.match(/%/g) || []).length;
    if (percentCount) {
        if (percentCount !== 1 || !/%\s*$/.test(raw)) return NaN;
        const percentage = evaluateMathInput(raw.slice(0, raw.lastIndexOf('%')).trim());
        return Number.isFinite(percentage) ? percentage / 100 : NaN;
    }
    const str = raw
        .replace(/√\s*\(/g, 'sqrt(')
        .replace(/²/g, '^2')
        .replace(/³/g, '^3');
    try {
        if (!isNaN(Number(str))) return Number(str);
        if (typeof math === 'undefined') return NaN;
        const isLatex = /\\|[{}]/.test(str);
        let expression = str;
        if (isLatex) {
            if (typeof latexToMathJs !== 'function') return NaN;
            expression = latexToMathJs(str);
        } else {
            if (!/^[\d\s.+\-*/^()a-zA-Z]*$/.test(str)) return NaN;
            const words = str.match(/[a-zA-Z]+/g) || [];
            if (words.some(word => word.toLowerCase() !== 'sqrt')) return NaN;
        }
        const result = math.evaluate(expression);
        return typeof result === 'number' && Number.isFinite(result) ? result : NaN;
    } catch (error) {
        return NaN;
    }
}

function updateEvaluationDisplay(control, rawAnswer, numericAnswer, isCorrect) {
    const oldBadge = control.nextElementSibling;
    if (oldBadge?.classList.contains('evaluated-decimal')) oldBadge.remove();
    if (!isCorrect || Number.isFinite(Number(rawAnswer)) || !Number.isFinite(numericAnswer)) return;

    const badge = document.createElement('span');
    badge.className = 'evaluated-decimal';
    badge.textContent = `≈ ${numericAnswer.toFixed(3)}`;
    control.insertAdjacentElement('afterend', badge);
}

function confirmFinalAnswer(onConfirm, returnFocusEl) {
    if (document.getElementById('final-answer-dialog')) return;
    const dialog = document.createElement('dialog');
    dialog.id = 'final-answer-dialog';
    dialog.className = 'final-answer-dialog';
    dialog.setAttribute('aria-labelledby', 'final-answer-title');
    const title = document.createElement('h2');
    title.id = 'final-answer-title';
    title.textContent = 'Is this your final answer?';
    const actions = document.createElement('div');
    actions.className = 'final-answer-actions';
    const yes = document.createElement('button');
    yes.type = 'button';
    yes.className = 'btn-primary';
    yes.textContent = 'Yes, Verify / Submit';
    const no = document.createElement('button');
    no.type = 'button';
    no.className = 'btn-secondary';
    no.textContent = 'No, Keep Editing';
    const close = confirmed => {
        dialog.close();
        dialog.remove();
        if (confirmed) onConfirm();
        else if (returnFocusEl?.isConnected) returnFocusEl.focus();
    };
    yes.addEventListener('click', () => close(true));
    no.addEventListener('click', () => close(false));
    dialog.addEventListener('cancel', event => {
        event.preventDefault();
        close(false);
    });
    dialog.addEventListener('keydown', event => {
        if ((event.key === 'Enter' || event.code === 'NumpadEnter') && !event.isComposing) {
            event.preventDefault();
            if (!event.repeat) yes.click();
        }
    });
    actions.append(yes, no);
    dialog.append(title, actions);
    document.body.appendChild(dialog);
    dialog.showModal();
    yes.focus();
}

const finalAnswerActions = new WeakMap();

function registerFinalAnswerButton(button, action) {
    finalAnswerActions.set(button, action);
    button.addEventListener('click', () => requestFinalAnswer(button, button));
}

function requestFinalAnswer(button, returnFocusEl) {
    const action = finalAnswerActions.get(button);
    if (!action || button.disabled || button.hidden || button.style.display === 'none') return;
    const problem = currentProblem;
    confirmFinalAnswer(() => {
        if (currentProblem === problem && button.isConnected && !button.disabled) action();
    }, returnFocusEl);
}

let currentProblem = null;
let currentProblemContext = null;
let problemLoadSequence = 0;
let isMultiStage = false;
let isFrqMode = false;
let currentStageIdx = 0;
let hadStageMistake = false;
let currentFrqAttemptCount = 0;
let currentFrqEvaluation = null;
let currentFrqReviewSnapshot = null;
let currentQuestionAnswers = [];
let currentStepAttemptStates = [];
let pendingActiveSessionRestore = null;
let activeSessionSaveTimer = null;
let coachHistory = [];
let coachRevision = 0;
let coachRequest = null;
let coachBusy = false;
let coachProblemReady = false;
let currentUser = null;
let currentSession = null;
let supabaseClient = null;
const unlockedTestIds = new Set();
let pendingTestUnlock = null;
window._activeExamLaunchTokens = window._activeExamLaunchTokens || {};
window.currentUserRole = 'student';
let activeTaskState = {
    active: false,
    tabSwitches: 0,
    tabSwitchLog: [],
    taskId: null,
    taskTitle: '',
    taskType: 'assignment',
    allowHints: true,
    totalQuestions: 5,
    currentIndex: 1,
    correctCount: 0,
    earnedPoints: 0,
    responses: [],
    selectedTopic: '',
    topics: [],
    questionQueue: [],
    blocks: [],
    blockStates: [],
    currentBlockIndex: 0,
    currentBlockIdx: 0,
    currentBlock: null,
    currentBlockId: null,
    blockMode: null,
    masteryAttempts: 0,
    maxMasteryAttempts: 4,
    currentPhase: 'guided',
    questionsState: [],
    masteryAttemptsByBlock: {},
    blockProgress: { qInBlock: 0, phase: 'hint_on', failedUnassisted: false },
    previousTopic: 'random',
    isSubmitting: false,
    submitted: false,
    isPreview: false
};

function getTaskProblemContext(taskState = activeTaskState, questionIndex = taskState.currentIndex) {
    if (!taskState.active || !taskState.taskId || !Number.isInteger(questionIndex)) return null;
    const queuedQuestion = taskState.questionQueue?.[questionIndex - 1];
    if (!queuedQuestion?.topic) return null;
    return {
        taskId: String(taskState.taskId),
        questionIndex,
        topic: queuedQuestion.topic,
        blockId: queuedQuestion.blockId ? String(queuedQuestion.blockId) : null,
        blockIndex: Number.isInteger(queuedQuestion.blockIndex) ? queuedQuestion.blockIndex : null
    };
}

function normalizeQuestionPaste(text) {
    if (typeof window.stripMathClipboardDelimiters === 'function') {
        return window.stripMathClipboardDelimiters(text).trim();
    }
    let value = String(text || '').trim();
    if (value.startsWith('$$') && value.endsWith('$$')) {
        value = value.slice(2, -2).trim();
    }
    return value;
}

document.addEventListener('paste', event => {
    if (event.defaultPrevented) return;
    const target = event.target;
    if (!(target instanceof HTMLElement) ||
        !target.matches(
            '#answer-input, .frq-text-input, [data-frq-number], #frq-mathfield, ' +
            '.stage-input-row input, .stage-input-row textarea, .stage-input-row math-field, ' +
            '#multi-stage-panel math-field, #floating-stats-window input, #floating-stats-window textarea'
        )) {
        return;
    }
    const pastedText = event.clipboardData?.getData('text/plain');
    if (typeof pastedText !== 'string') return;
    const normalizedText = normalizeQuestionPaste(pastedText);
    if (normalizedText === pastedText) return;

    event.preventDefault();
    if (target instanceof HTMLTextAreaElement) {
        target.setRangeText(
            normalizedText,
            target.selectionStart || 0,
            target.selectionEnd || 0,
            'end',
        );
    } else if (target instanceof HTMLInputElement) {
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

function sameTaskProblemContext(context, expected) {
    return Boolean(context && expected
        && String(context.taskId) === expected.taskId
        && context.questionIndex === expected.questionIndex
        && context.topic === expected.topic
        && (context.blockId ? String(context.blockId) : null) === expected.blockId
        && (Number.isInteger(context.blockIndex) ? context.blockIndex : null) === expected.blockIndex);
}

function isTaskProblemContextValid(problem, context, taskState = activeTaskState, questionIndex = taskState.currentIndex) {
    const expected = getTaskProblemContext(taskState, questionIndex);
    return Boolean(problem && sameTaskProblemContext(context, expected)
        && (!problem.topic_id || problem.topic_id === expected.topic));
}

function isSavedTaskQuestionStateValid(questionState, taskState, questionIndex) {
    if (!questionState?.problem) return true;
    return isTaskProblemContextValid(questionState.problem, questionState.problemContext, taskState, questionIndex);
}

function isSavedTaskSessionProblemValid(saved) {
    const taskState = saved?.activeTaskState;
    if (!taskState?.active) return true;
    const questionIndex = taskState.currentIndex;
    if (!Array.isArray(taskState.questionQueue) ||
        !Array.isArray(taskState.questionsState) ||
        taskState.questionsState.length !== taskState.questionQueue.length ||
        !Array.isArray(taskState.blockStates)) return false;
    const currentQuestion = taskState.questionsState?.[questionIndex - 1];
    if (taskState.problemContextVersion !== TASK_PROBLEM_CONTEXT_VERSION
        || !Number.isInteger(questionIndex)
        || !isTaskProblemContextValid(saved.currentProblem, saved.currentProblemContext, taskState, questionIndex)
        || !isSavedTaskQuestionStateValid(currentQuestion, taskState, questionIndex)
        || !sameTaskProblemContext(saved.currentProblemContext, currentQuestion?.problemContext)) {
        return false;
    }
    return taskState.questionsState.every((question, index) =>
        isSavedTaskQuestionStateValid(question, taskState, index + 1))
        && taskState.blockStates.every((blockState, blockIndex) => {
            if (!blockState?.cachedProblem) return true;
            const cachedContext = blockState.cachedProblemContext;
            return Number.isInteger(cachedContext?.questionIndex)
                && cachedContext.blockIndex === blockIndex
                && isTaskProblemContextValid(
                    blockState.cachedProblem,
                    cachedContext,
                    taskState,
                    cachedContext.questionIndex
                );
        });
}

function resetCurrentProblemState() {
    currentProblem = null;
    currentProblemContext = null;
    currentQuestionAnswers = [];
    currentStepAttemptStates = [];
    currentStageIdx = 0;
    hadStageMistake = false;
    currentFrqAttemptCount = 0;
    currentFrqEvaluation = null;
    pendingActiveSessionRestore = null;
    const answerInput = document.getElementById('answer-input');
    if (answerInput) {
        answerInput.value = '';
        answerInput.disabled = false;
        resetAnswerControlState(answerInput);
    }
    document.getElementById('problem-prompt')?.replaceChildren();
    const stepBox = document.getElementById('problem-step-box');
    if (stepBox) {
        stepBox.replaceChildren();
        stepBox.hidden = true;
    }
    const multiStagePanel = document.getElementById('multi-stage-panel');
    if (multiStagePanel) {
        multiStagePanel.replaceChildren();
        multiStagePanel.style.display = 'none';
    }
    const feedbackBanner = document.getElementById('feedback-banner');
    const solutionCard = document.getElementById('solution-card');
    if (feedbackBanner) feedbackBanner.style.display = 'none';
    if (solutionCard) solutionCard.style.display = 'none';
}

if (window.SUPABASE_URL && window.SUPABASE_KEY && window.supabase) {
    try {
        supabaseClient = window.supabase.createClient(window.SUPABASE_URL, window.SUPABASE_KEY);
    } catch (e) {
        console.warn("Supabase init error:", e);
    }
};

const FRQ_TOPIC_MAP = (typeof window !== 'undefined' && window.FRQ_TOPIC_MAP && typeof window.FRQ_TOPIC_MAP === 'object')
    ? { ...window.FRQ_TOPIC_MAP }
    : {};

const TOPIC_REGISTRY = (typeof window !== 'undefined' && Array.isArray(window.TOPIC_CATALOG))
    ? window.TOPIC_CATALOG.map(item => ({ ...item }))
    : [];

const ADVANCED_SUPPORTED_TOPICS = new Set([
    ...((typeof window !== 'undefined' && Array.isArray(window.ADVANCED_SUPPORTED_TOPICS))
        ? window.ADVANCED_SUPPORTED_TOPICS
        : []),
    ...TOPIC_REGISTRY.filter(topic => /^(ci|ht|chi|reg|frq)_/.test(topic.id))
        .map(topic => topic.id)
]);

function supportsAdvancedReading(topic) {
    const targetedStep = /^step__(.+)__\d+$/.exec(topic);
    const parentTopic = targetedStep ? targetedStep[1] : topic;
    const skill = TOPIC_REGISTRY.find(item => item.id === parentTopic);
    return skill?.has_levels === true ||
        ADVANCED_SUPPORTED_TOPICS.has(parentTopic) || /^(ci|ht|chi|reg|frq)_/.test(parentTopic);
}

// Helper to merge tool permissions: students always have full access unless a policy explicitly denies
function mergeStudentToolPermissions(assignmentPolicy = null, classPolicy = null) {
    const defaultFull = {
        allow_calc: true,
        allow_stats_tool: true,
        allow_tables: true,
        allow_popouts: true,
        allow_tutor: true
    };
    
    // Start with full permissions
    const merged = { ...defaultFull };
    
    // Apply class policy (if any) - restricts from default full
    if (classPolicy) {
        Object.keys(merged).forEach(key => {
            if (classPolicy[key] === false) merged[key] = false;
        });
    }
    
    // Assignment tool restrictions apply; Ask QeDe Ram can explicitly override the class default.
    if (assignmentPolicy) {
        Object.keys(merged).forEach(key => {
            if (assignmentPolicy[key] === false) merged[key] = false;
        });
        if (typeof assignmentPolicy.allow_tutor === 'boolean') {
            merged.allow_tutor = assignmentPolicy.allow_tutor;
        }
    }
    
    return merged;
}

let state = {
    selectedTopic: 'random',
    previousView: 'catalog',
    lsrlNotationStyle: 'ab',
    readingDifficulty: 'standard'
};

try {
    const savedNotation = localStorage.getItem('lsrl_notation');
    if (savedNotation === 'ab' || savedNotation === 'b0b1') state.lsrlNotationStyle = savedNotation;
} catch (error) {
    console.warn('Could not load LSRL notation preference:', error);
}

function setLsrlNotationStyle(style) {
    if (!['ab', 'b0b1'].includes(style)) return;
    state.lsrlNotationStyle = style;
    try {
        localStorage.setItem('lsrl_notation', style);
    } catch (error) {
        console.warn('Could not save LSRL notation preference:', error);
    }
    window.dispatchEvent(new Event('lsrl-notation-change'));
}

function getActiveLsrlNotation() {
    const blockNotation = activeTaskState.active && activeTaskState.currentBlock?.notation_style;
    const classNotation = activeTaskState.active && activeTaskState.defaultNotation;
    return blockNotation || classNotation || state.lsrlNotationStyle;
}
window.getActiveLsrlNotation = getActiveLsrlNotation;

function getRegressionNotationSymbols() {
    return getActiveLsrlNotation() === 'b0b1'
        ? {
            sampleIntercept: 'b₀',
            sampleSlope: 'b₁',
            populationIntercept: 'β₀',
            populationSlope: 'β₁'
        }
        : {
            sampleIntercept: 'a',
            sampleSlope: 'b',
            populationIntercept: 'α',
            populationSlope: 'β'
        };
}

function getActiveReadingDifficulty() {
    if (!activeTaskState.active) return state.readingDifficulty;
    const question = activeTaskState.questionQueue[activeTaskState.currentIndex - 1];
    return question?.reading_difficulty || activeTaskState.currentBlock?.reading_difficulty || 'standard';
}

function getActiveTaskSeedParams() {
    if (!activeTaskState.active) return '';
    const queued = activeTaskState.questionQueue?.[activeTaskState.currentIndex - 1];
    if (!queued || !['same_prompt_diff_numbers', 'same_prompt_same_numbers'].includes(queued.variation_mode)) {
        return '';
    }
    const pSeed = Number(queued.problem_seed);
    if (!Number.isInteger(pSeed) || pSeed <= 0) return '';
    const nSeed = Number(queued.number_seed);
    const nSeedPart = Number.isInteger(nSeed) && nSeed > 0 ? `&number_seed=${encodeURIComponent(nSeed)}` : '';
    const slot = Number.isInteger(Number(queued.seedSlot)) ? Number(queued.seedSlot) : (Number(queued.qInBlock) || 0);
    return `&variation_mode=${encodeURIComponent(queued.variation_mode)}&problem_seed=${encodeURIComponent(pSeed)}${nSeedPart}&slot=${encodeURIComponent(slot)}`;
}

function getActiveGuidanceMode() {
    if (!activeTaskState.active) {
        return localStorage.getItem(GUIDED_BLUEPRINTS_KEY) === 'off' ? 'independent' : 'error_blueprint';
    }
    const question = activeTaskState.questionQueue[activeTaskState.currentIndex - 1];
    if (activeTaskState.taskType === 'test') {
        const testMode = question?.guidance_mode || activeTaskState.currentBlock?.guidance_mode || 'independent';
        if (testMode === 'fading') return (question?.qInBlock ?? 0) === 0 ? 'walkthrough' : 'independent';
        return testMode === 'walkthrough' ? 'walkthrough' : 'independent';
    }
    if (activeTaskState.assessmentHintsDisabled || activeTaskState.allowHints === false) return 'independent';
    const blockMode = activeTaskState.blockMode || activeTaskState.currentBlock?.mode;
    if (blockMode === 'scaffold' || blockMode === 'mastery') {
        return 'walkthrough';
    }
    const mode = question?.guidance_mode || activeTaskState.currentBlock?.guidance_mode || 'walkthrough';
    if (mode === 'fading') return (question?.qInBlock ?? 0) === 0 ? 'walkthrough' : 'independent';
    return mode === 'walkthrough' || mode === 'independent' || mode === 'error_blueprint' ? mode : 'walkthrough';
}

function getActiveTestSubmissionMode() {
    if (!activeTaskState.active || activeTaskState.taskType !== 'test') return 'step_by_step';
    const question = activeTaskState.questionQueue[activeTaskState.currentIndex - 1];
    const mode = question?.test_submission_mode || activeTaskState.currentBlock?.test_submission_mode || 'whole_question';
    return mode === 'step_by_step' ? 'step_by_step' : 'whole_question';
}

function shouldRevealExhaustedTestStep() {
    if (!activeTaskState.active || activeTaskState.taskType !== 'test') return true;
    const question = activeTaskState.questionQueue[activeTaskState.currentIndex - 1];
    return Boolean(question?.test_reveal_after_exhausted ?? activeTaskState.currentBlock?.test_reveal_after_exhausted ?? false);
}

function getActiveSetupHelpMode() {
    if (!activeTaskState.active) return 'off';
    if (activeTaskState.taskType === 'test') return 'off';
    if (activeTaskState.assessmentHintsDisabled || activeTaskState.allowHints === false) return 'off';
    const studentId = (typeof currentUser !== 'undefined' && currentUser?.id)
        ? String(currentUser.id)
        : (window.currentUser?.id ? String(window.currentUser.id) : null);
    const overrides = activeTaskState.classToolPolicy?.student_setup_overrides;
    if (studentId && overrides && typeof overrides === 'object') {
        const studentMode = overrides[studentId];
        if (['off', 'after_miss', 'always'].includes(studentMode)) {
            return studentMode;
        }
    }
    const question = activeTaskState.questionQueue[activeTaskState.currentIndex - 1];
    const mode = question?.setup_help_mode
        || activeTaskState.currentBlock?.setup_help_mode
        || activeTaskState.assignmentDefaults?.setup_help_mode
        || activeTaskState.classToolPolicy?.default_setup_help_mode
        || 'off';
    return ['off', 'after_miss', 'always'].includes(mode) ? mode : 'off';
}

function updateGuidanceControls() {
    const toggle = document.getElementById('guidance-toggle');
    if (toggle) {
        const enabled = localStorage.getItem(GUIDED_BLUEPRINTS_KEY) !== 'off';
        toggle.hidden = activeTaskState.active;
        toggle.textContent = enabled ? '☀️ Komorebi: ON' : '☀️ Komorebi: OFF';
        toggle.setAttribute('aria-pressed', String(enabled));
    }
    const mode = getActiveGuidanceMode();
    if (mode === 'independent') {
        window.Komorebi?.clearHighlights(document.getElementById('problem-prompt'));
    }
    document.querySelectorAll('#multi-stage-panel .stage-box').forEach((box, idx) => {
        const hint = box.querySelector('.stage-hint');
        if (hint) hint.hidden = mode === 'independent';
        const conclusion = box.querySelector('#frq-conclusion-input');
        if (conclusion) conclusion.placeholder = mode === 'independent'
            ? 'Write your conclusion in context...'
            : 'Write your conclusion in context (compare P-value to α, state decision on H₀, and state evidence in context)...';
        if (currentProblem?.steps && currentStepAttemptStates[idx]) updateStageBlueprint(idx, getActiveTopicId());
    });
    updateFrqGuidance();
    updateCoachAvailability();
}

function toggleGuidedBlueprints() {
    if (activeTaskState.active) return;
    const enabled = localStorage.getItem(GUIDED_BLUEPRINTS_KEY) !== 'off';
    localStorage.setItem(GUIDED_BLUEPRINTS_KEY, enabled ? 'off' : 'on');
    updateGuidanceControls();
}

const PRACTICE_SPLIT_LAYOUT_KEY = 'qederam_practice_layout';

function applyPracticeSplitLayout() {
    const layout = document.getElementById('problem-split-layout');
    const btn = document.getElementById('layout-toggle-btn');
    let stacked = false;
    try {
        stacked = localStorage.getItem(PRACTICE_SPLIT_LAYOUT_KEY) === 'stacked';
    } catch (_ignore) {}
    if (layout) layout.classList.toggle('is-stacked', stacked);
    if (btn) {
        btn.textContent = stacked ? '☰ Stacked' : '◫ Split View';
        btn.setAttribute('aria-pressed', String(!stacked));
    }
}

function togglePracticeSplitLayout() {
    let stacked = false;
    try {
        stacked = localStorage.getItem(PRACTICE_SPLIT_LAYOUT_KEY) === 'stacked';
        localStorage.setItem(PRACTICE_SPLIT_LAYOUT_KEY, stacked ? 'split' : 'stacked');
    } catch (_ignore) {}
    applyPracticeSplitLayout();
}
window.togglePracticeSplitLayout = togglePracticeSplitLayout;
if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', applyPracticeSplitLayout);
} else {
    applyPracticeSplitLayout();
}

function getActiveTopicId() {
    if (activeTaskState.active) {
        const queuedTopic = activeTaskState.questionQueue?.[activeTaskState.currentIndex - 1]?.topic;
        const blockTopic = activeTaskState.currentBlock?.topic
            || activeTaskState.blocks?.[activeTaskState.currentBlockIndex]?.topic;
        return queuedTopic || activeTaskState.selectedTopic || blockTopic || state.selectedTopic || 'random';
    }
    return state.selectedTopic || 'random';
}

function updateActiveLevelBadge() {
    const badge = document.getElementById('active-level-badge');
    if (!badge) return;
    const activeTopic = getActiveTopicId();
    if (!supportsAdvancedReading(activeTopic)) {
        badge.hidden = true;
        return;
    }
    const difficulty = getActiveReadingDifficulty();
    const frq = activeTopic.startsWith('frq_');
    const levelLabel = difficulty === 'challenge' ? 'Challenge' : (difficulty === 'advanced' ? 'Apply' : 'Compute');
    badge.textContent = `${frq ? 'FRQ ' : ''}${levelLabel}`;
    badge.classList.toggle('level-1', difficulty === 'standard');
    badge.classList.toggle('level-2', difficulty === 'advanced');
    badge.classList.toggle('level-3', difficulty === 'challenge');
    badge.hidden = false;
}

function syncFreePracticeDifficulty() {
    if (!supportsAdvancedReading(state.selectedTopic)) state.readingDifficulty = 'standard';
    updateActiveLevelBadge();
}

function applyStudentToolPermissions(policy = {}) {
    // Default policy: students have full unrestricted access unless explicitly restricted
    const defaultPolicy = {
        allow_calc: true,
        allow_stats_tool: true,
        allow_tables: true,
        allow_popouts: true,
        allow_tutor: true
    };
    const mergedPolicy = { ...defaultPolicy, ...policy };
    
    const tools = [
        ['allow_calc', 'tool-calc-button', 'calc-dock', window.closeCalculatorWindow],
        ['allow_stats_tool', 'tool-stats-button', 'floating-stats-window', window.closeStatsGrapherWindow],
        ['allow_tables', 'tool-tables-button', 'floating-tables-window', window.closeFloatingWindow]
    ];
    tools.forEach(([key, buttonId, windowId, close]) => {
        const allowed = mergedPolicy[key] !== false;
        const button = document.getElementById(buttonId);
        const tool = document.getElementById(windowId);
        if (button) button.hidden = !allowed;
        if (!allowed && tool && getComputedStyle(tool).display !== 'none' && typeof close === 'function') close();
    });
    document.querySelectorAll('.tool-popout').forEach(button => { button.hidden = mergedPolicy.allow_popouts === false; });
    const tutorButton = document.getElementById('coach-toggle');
    const tutorDrawer = document.getElementById('coach-drawer');
    if (tutorButton) tutorButton.hidden = mergedPolicy.allow_tutor === false;
    if (mergedPolicy.allow_tutor === false && tutorDrawer && !tutorDrawer.hidden) closeCoachDrawer();
    activeStudentToolPolicy = mergedPolicy;
}
window.applyStudentToolPermissions = applyStudentToolPermissions;

const LEGACY_TOPIC_TITLES = {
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
let activeStudentToolPolicy = {
    allow_calc: true,
    allow_stats_tool: true,
    allow_tables: true,
    allow_popouts: true,
    allow_tutor: true
};

function getTopicEntry(topicId) {
    const topic = TOPIC_REGISTRY.find(item => item.id === topicId);
    if (topic) return topic;
    const baseTopicId = Object.keys(FRQ_TOPIC_MAP).find(id => FRQ_TOPIC_MAP[id] === topicId);
    return baseTopicId ? TOPIC_REGISTRY.find(item => item.id === baseTopicId) : null;
}

Object.entries(window.TARGETED_STEP_LABELS || {}).forEach(([parentId, labels]) => {
    const parent = TOPIC_REGISTRY.find(topic => topic.id === parentId);
    if (!parent) return;
    const baseTitle = parent.title.replace(/\s*\(Full\)\s*$/i, '').trim();
    labels.forEach((label, index) => TOPIC_REGISTRY.push({
        ...parent,
        id: `step__${parentId}__${index + 1}`,
        title: `${baseTitle} — Step ${index + 1}: ${label}`
    }));
});

function getTaskTopics(task) {
    const supportedTopics = [
        ...TOPIC_REGISTRY.map(topic => topic.id),
        ...Object.values(FRQ_TOPIC_MAP),
        ...Object.keys(LEGACY_TOPIC_TITLES)
    ];
    const configuredTopics = Array.isArray(task.config?.topics) ? task.config.topics : [];
    return configuredTopics.filter(topic =>
        supportedTopics.includes(topic) || (typeof topic === 'string' && topic.startsWith('custom_'))
    );
}

function updateCurrentTopicName() {
    const topicName = document.getElementById('current-skill-name');
    const resolvedTopic = getActiveTopicId();
    const candidates = activeTaskState.active
        ? [
            resolvedTopic !== 'random' ? resolvedTopic : null,
            currentProblem?.topic_id,
            currentProblem?.data?.topic,
            currentProblem?.topic,
            currentProblem?.type
        ]
        : [
            resolvedTopic !== 'random' ? resolvedTopic : null,
            currentProblem?.data?.topic,
            currentProblem?.topic_id,
            currentProblem?.topic,
            currentProblem?.type
        ];
    const activeTopicId = candidates.find(candidate =>
        typeof candidate === 'string' && candidate && (getTopicEntry(candidate) || LEGACY_TOPIC_TITLES[candidate])
    ) || resolvedTopic;
    const topic = getTopicEntry(activeTopicId);
    const hasUnresolvedProcedureStep = currentProblem?.steps?.some((step, index) => {
        const stepContent = [
            step.label,
            ...(step.components || []).concat(step.inputs || []).flatMap(component => [
                component.id,
                component.label,
                ...(component.options || []).map(option => option.label)
            ]),
            ...(step.rows || []).flatMap(row => [
                row.label,
                row.component,
                row.symbol,
                row.value,
                row.operator_component
            ]),
            ...(step.parts || []).map(part => typeof part === 'string' ? part : part.component)
        ].filter(Boolean).join(' ');
        return /procedure/i.test(stepContent) && !currentStepAttemptStates[index]?.resolved;
    });
    const isCustomQ = String(resolvedTopic || '').startsWith('custom_')
        || String(currentProblem?.topic_id || '').startsWith('custom_');
    const customTitle = isCustomQ
        ? (currentProblem?.title || activeTaskState.currentBlock?.title || 'Custom Question')
        : null;
    const title = hasUnresolvedProcedureStep
        ? 'Inference Procedure Selection'
        : topic?.title || LEGACY_TOPIC_TITLES[activeTopicId] || LEGACY_TOPIC_TITLES[resolvedTopic] || customTitle || 'All Normal Types (Mixed)';
    if (topicName) topicName.textContent = title;
    updateActiveLevelBadge();
}

function renderTopicCatalog() {
    const accordion = document.getElementById('catalog-accordion');
    if (!accordion) return;

    accordion.replaceChildren();
    const categories = new Map();
    TOPIC_REGISTRY.forEach(topic => {
        if (!categories.has(topic.topic)) categories.set(topic.topic, []);
        categories.get(topic.topic).push(topic);
    });

    categories.forEach((topics, categoryName) => {
        const category = document.createElement('section');
        category.className = 'catalog-category-accordion';
        category.dataset.searchText = categoryName.toLowerCase();

        const heading = document.createElement('button');
        heading.type = 'button';
        heading.className = 'catalog-category-heading';
        heading.setAttribute('aria-expanded', 'true');
        const headingText = document.createElement('span');
        headingText.textContent = categoryName;
        const chevron = document.createElement('span');
        chevron.className = 'catalog-category-chevron';
        chevron.textContent = '▾';
        heading.append(headingText, chevron);
        heading.addEventListener('click', () => {
            const isExpanded = heading.getAttribute('aria-expanded') === 'true';
            heading.setAttribute('aria-expanded', String(!isExpanded));
            category.classList.toggle('is-collapsed', isExpanded);
            chevron.textContent = isExpanded ? '▸' : '▾';
        });
        category.appendChild(heading);

        const skills = document.createElement('div');
        skills.className = 'catalog-category-skills';
        const skillsInner = document.createElement('div');
        skillsInner.className = 'catalog-category-skills-inner';
        topics.forEach(topic => {
            const row = document.createElement('div');
            row.className = 'catalog-item-row';
            row.dataset.searchText = `${topic.topic} ${topic.title}`.toLowerCase();

            const title = document.createElement('div');
            title.className = 'catalog-item-title';
            title.textContent = topic.title;

            const frqTopicId = FRQ_TOPIC_MAP[topic.id];
            const isStandaloneFrq = ['frq_eda_graphs', 'frq_study_design', 'frq_probability'].includes(topic.id);
            if (isStandaloneFrq) {
                const actions = document.createElement('div');
                actions.className = 'catalog-level-actions';
                const labels = topic.id === 'frq_study_design'
                    ? [
                        ['btn-secondary catalog-level-btn', 'FRQ Compute', 'Guided study design, bias & scope FRQ', 'standard'],
                        ['btn-primary catalog-level-btn', 'FRQ Apply', 'Applied AP-style study design FRQ', 'advanced'],
                        ['btn-challenge catalog-level-btn', 'FRQ Challenge', 'Unscaffolded AP exam paragraph FRQ', 'challenge']
                    ]
                    : topic.id === 'frq_probability'
                    ? [
                        ['btn-secondary catalog-level-btn', 'FRQ Compute', 'Guided two-way table probability & independence FRQ', 'standard'],
                        ['btn-primary catalog-level-btn', 'FRQ Apply', 'Applied conditional probability & independence FRQ', 'advanced'],
                        ['btn-challenge catalog-level-btn', 'FRQ Challenge', 'Unscaffolded AP exam probability FRQ', 'challenge']
                    ]
                    : [
                        ['btn-secondary catalog-level-btn', 'FRQ Compute', 'Guided SOCS free-response prompt', 'standard'],
                        ['btn-primary catalog-level-btn', 'FRQ Apply', 'Applied context free-response prompt', 'advanced'],
                        ['btn-challenge catalog-level-btn', 'FRQ Challenge', 'AP exam comparative FRQ without SOCS checklist giveaway', 'challenge']
                    ];
                labels.forEach(([className, label, tooltip, difficulty]) => {
                    const button = document.createElement('button');
                    button.type = 'button';
                    button.className = className;
                    button.textContent = label;
                    button.title = tooltip;
                    button.addEventListener('click', () =>
                        startPracticingTopic(topic.id, topic.title, difficulty, true)
                    );
                    actions.appendChild(button);
                });
                row.append(title, actions);
            } else if (frqTopicId) {
                row.classList.add('catalog-frq-modes');
                const actions = document.createElement('div');
                actions.className = 'catalog-level-actions';
                [
                    ['btn-secondary catalog-level-btn', 'Compute', 'Compute: explicit setup & direct notation', topic.id, 'standard', false],
                    ['btn-primary catalog-level-btn', 'Apply', 'Apply: AP narrative, scrubbed symbols & variance', topic.id, 'advanced', false],
                    ['btn-challenge catalog-level-btn', 'Challenge', 'Challenge: AP exam rigor (raw datasets, indirect phrasing & condensed steps)', topic.id, 'challenge', false],
                    ['btn-secondary catalog-level-btn', 'FRQ Compute', 'Compute free-response practice', frqTopicId, 'standard', true],
                    ['btn-primary catalog-level-btn', 'FRQ Apply', 'Apply free-response practice', frqTopicId, 'advanced', true],
                    ['btn-challenge catalog-level-btn', 'FRQ Challenge', 'AP exam free-response (raw data, indirect phrasing & distractors)', frqTopicId, 'challenge', true]
                ].forEach(([className, label, tooltip, selectedTopicId, difficulty, isFrqMode]) => {
                    const button = document.createElement('button');
                    button.type = 'button';
                    button.className = className;
                    button.textContent = label;
                    button.title = tooltip;
                    button.addEventListener('click', () =>
                        startPracticingTopic(selectedTopicId, topic.title, difficulty, isFrqMode)
                    );
                    actions.appendChild(button);
                });
                row.append(title, actions);
            } else if (supportsAdvancedReading(topic.id)) {
                const actions = document.createElement('div');
                actions.className = 'catalog-level-actions';
                [
                    ['btn-secondary catalog-level-btn', 'Compute', 'Compute: explicit setup and direct notation', 'standard'],
                    ['btn-primary catalog-level-btn', 'Apply', 'Apply: real-world context, tables, and implied setup', 'advanced'],
                    ['btn-challenge catalog-level-btn', 'Challenge', 'Challenge: AP exam rigor (raw data, indirect wording & condensed steps)', 'challenge']
                ].forEach(([className, label, tooltip, difficulty]) => {
                    const button = document.createElement('button');
                    button.type = 'button';
                    button.className = className;
                    button.textContent = label;
                    button.title = tooltip;
                    button.addEventListener('click', () =>
                        startPracticingTopic(topic.id, topic.title, difficulty, false)
                    );
                    actions.appendChild(button);
                });
                row.append(title, actions);
            } else {
                const practiceButton = document.createElement('button');
                practiceButton.type = 'button';
                practiceButton.className = 'btn-primary btn-sm catalog-practice-btn';
                practiceButton.textContent = 'Compute';
                practiceButton.addEventListener('click', () =>
                    startPracticingTopic(topic.id, topic.title, 'standard', false)
                );
                row.append(title, practiceButton);
            }
            skillsInner.appendChild(row);
        });
        skills.appendChild(skillsInner);
        category.appendChild(skills);
        accordion.appendChild(category);
    });

    if (typeof triggerKaTeX === 'function') triggerKaTeX(accordion);
    filterTopicCatalog();
}

function filterTopicCatalog() {
    const input = document.getElementById('topic-search-input');
    const query = input ? input.value.trim().toLowerCase() : '';
    document.querySelectorAll('#catalog-accordion .catalog-category-accordion').forEach(category => {
        let visibleTopics = 0;
        category.querySelectorAll('.catalog-item-row').forEach(row => {
            const matches = !query || row.dataset.searchText.includes(query);
            row.style.display = matches ? '' : 'none';
            if (matches) visibleTopics += 1;
        });
        category.style.display = visibleTopics ? '' : 'none';
        const heading = category.querySelector('.catalog-category-heading');
        const chevron = category.querySelector('.catalog-category-chevron');
        const expanded = !query || visibleTopics > 0;
        category.classList.toggle('is-collapsed', !expanded);
        if (heading) heading.setAttribute('aria-expanded', String(expanded));
        if (chevron) chevron.textContent = expanded ? '▾' : '▸';
    });
}

function getActivePracticeView() {
    return ['practice', 'tasks', 'progress', 'catalog'].find(viewName => {
        const view = document.getElementById(`${viewName}-view`);
        return view && view.style.display !== 'none';
    });
}

function switchPracticeView(targetView, skipHistoryPush = false, shouldPersist = true) {
    if (activeTaskState.active && activeTaskState.taskType === 'test' && !activeTaskState.examCompleted && targetView !== 'practice') {
        window.showToast?.(targetView === 'catalog'
            ? 'Skill Directory and worked examples are locked while an assessment is in progress.'
            : 'Exit or complete the assessment before returning to assigned tasks.', { type: 'warning' });
        return;
    }
    if (activeTaskState.active && (targetView === 'catalog' || targetView === 'progress') && !activeTaskState.examCompleted) return;
    const views = {
        practice: document.getElementById('practice-view'),
        tasks: document.getElementById('tasks-view'),
        progress: document.getElementById('progress-view'),
        catalog: document.getElementById('catalog-view')
    };
    if (!views[targetView]) return;

    const currentActiveView = getActivePracticeView();
    if (targetView === 'practice' && ['tasks', 'progress', 'catalog'].includes(currentActiveView)) {
        state.previousView = currentActiveView;
    }

    if (!skipHistoryPush) {
        history.pushState({ appView: targetView }, '', `#${targetView}`);
    } else {
        history.replaceState({ appView: targetView }, '', `#${targetView}`);
    }

    const buttons = {
        tasks: document.getElementById('nav-tasks-btn'),
        progress: document.getElementById('nav-progress-btn'),
        catalog: document.getElementById('nav-topics-btn')
    };

    Object.entries(views).forEach(([name, view]) => {
        if (view) view.style.display = name === targetView ? 'block' : 'none';
    });
    Object.entries(buttons).forEach(([name, button]) => {
        if (button) button.classList.toggle('active', name === targetView);
    });
    updateCoachAvailability();
    updateActiveLevelBadge();
    updateGuidanceControls();
    if (targetView === 'tasks' && !skipHistoryPush && typeof fetchStudentTasks === 'function') {
        fetchStudentTasks();
    } else if (targetView === 'progress') {
        window.loadStudentProgress?.();
    } else if (targetView === 'catalog') {
        renderTopicCatalog();
    }
    if (shouldPersist) persistActiveSession();
}

function handleBackNavigation() {
    const practiceView = document.getElementById('practice-view');
    const tasksView = document.getElementById('tasks-view');
    const progressView = document.getElementById('progress-view');
    if (practiceView && practiceView.style.display !== 'none') {
        if (activeTaskState.active) {
            exitActiveTask();
            return;
        }
        clearActiveSession();
        const dest = state.previousView === 'tasks'
            ? 'tasks'
            : (state.previousView === 'progress' ? 'progress' : 'catalog');
        switchPracticeView(dest, true, false);
    } else if (progressView && progressView.style.display !== 'none') {
        clearActiveSession();
        switchPracticeView('tasks', true, false);
    } else if (tasksView && tasksView.style.display !== 'none') {
        clearActiveSession();
        switchPracticeView('catalog', true, false);
    }
}
window.handleBackNavigation = handleBackNavigation;

window.addEventListener('popstate', event => {
    const practiceView = document.getElementById('practice-view');
    if (practiceView && practiceView.style.display !== 'none') {
        event.preventDefault();
        handleBackNavigation();
        if (practiceView.style.display !== 'none') {
            history.pushState({ appView: 'practice' }, '', '#practice');
        }
        return;
    }

    if (event.state?.appView) {
        switchPracticeView(event.state.appView, true);
    }
    if (event.state?.navigationRoot) {
        const currentView = getActivePracticeView() || event.state.appView;
        history.pushState(
            { appView: currentView, navigationRoot: true },
            '',
            `#${currentView}`
        );
    }
});
function startPracticingTopic(topicId, title, difficulty = 'standard', frqMode = false) {
    if (activeTaskState.active) return;

    state.selectedTopic = topicId;
    isFrqMode = Boolean(frqMode);
    state.readingDifficulty = supportsAdvancedReading(topicId) && ['advanced', 'challenge'].includes(difficulty)
        ? difficulty
        : 'standard';
    syncFreePracticeDifficulty();
    const topicName = document.getElementById('current-skill-name');
    const topic = getTopicEntry(topicId);
    if (topicName) topicName.textContent = title || topic?.title || 'All Normal Types (Mixed)';
    saveState();
    switchPracticeView('practice', false, false);
    loadProblem();
}

function supportsLiveTaskDraft(taskState = activeTaskState) {
    return Boolean(
        taskState?.active &&
        taskState?.taskId &&
        !taskState?.examCompleted &&
        !taskState?.submitted
    );
}

function usesServerAssessmentGrading(problem = currentProblem, taskState = activeTaskState) {
    return Boolean(
        taskState?.active &&
        taskState?.taskType === 'test' &&
        !taskState?.isPreview &&
        currentSession?.access_token &&
        problem?._server_graded
    );
}

async function gradeAssessmentOnServer(payload) {
    const launchToken = (typeof window !== 'undefined' && window._activeExamLaunchTokens?.[String(activeTaskState.taskId)]) || '';
    const capturedStageStates = typeof captureCurrentQuestionState === 'function'
        ? captureCurrentQuestionState(activeTaskState.questionsState?.[activeTaskState.currentIndex - 1] || {})?.stageStates
        : null;
    const response = await fetch(
        `/api/student/assessments/${encodeURIComponent(activeTaskState.taskId)}/grade`,
        {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                Authorization: `Bearer ${currentSession.access_token}`,
                'X-Exam-Launch-Token': launchToken
            },
            body: JSON.stringify({
                question_index: activeTaskState.currentIndex,
                reset_version: activeTaskState.resetVersion ?? null,
                ...(Array.isArray(capturedStageStates) ? { question_stage_states: capturedStageStates } : {}),
                ...payload
            })
        }
    );
    const result = await response.json().catch(() => ({}));
    if (!response.ok) {
        if (response.status === 403 && /time limit expired/i.test(String(result.detail || ''))) {
            if (typeof stopAssessmentTimer === 'function') stopAssessmentTimer(false);
            const pill = document.getElementById('assessment-timer-pill');
            if (pill) {
                pill.hidden = false;
                pill.className = 'assessment-timer-pill timer-critical';
                pill.textContent = '⏱ 0:00 · Time up';
            }
            if (typeof completeStudentTask === 'function' && !activeTaskState.isSubmitting && !activeTaskState.submitted) {
                setTimeout(() => completeStudentTask(), 0);
            }
        }
        throw new Error(result.detail || `Assessment grading failed (${response.status}).`);
    }
    return result;
}

function updateTaskRunnerUI() {
    updateActiveLevelBadge();
    updateGuidanceControls();
    const banner = document.getElementById('task-runner-banner');
    const topicsButton = document.getElementById('nav-topics-btn');
    const tasksButton = document.getElementById('nav-tasks-btn');
    const examLocked = activeTaskState.active && activeTaskState.taskType === 'test' && !activeTaskState.examCompleted;
    if (topicsButton) {
        topicsButton.disabled = activeTaskState.active && !activeTaskState.examCompleted;
        topicsButton.title = examLocked
            ? 'Skill Directory is locked during an active assessment'
            : 'Browse the topic library';
    }
    if (tasksButton) {
        tasksButton.disabled = examLocked;
        tasksButton.title = examLocked ? 'Assigned Tasks are locked during an active assessment' : '';
    }
    const exitButton = document.getElementById('btn-exit-task');
    if (exitButton) exitButton.textContent = examLocked ? '← Exit Assessment' : '← Exit Task';
    const earlySubmitBtn = document.getElementById('btn-task-submit-early');
    if (earlySubmitBtn) earlySubmitBtn.hidden = !examLocked;

    if (!activeTaskState.active) {
        if (banner) banner.style.display = 'none';
        const navBar = document.getElementById('task-nav-bar');
        if (navBar) navBar.style.display = 'none';
        hideTaskAdvanceButton();
        return;
    }

    if (banner) banner.style.display = 'flex';
    document.getElementById('task-title-display').textContent = activeTaskState.taskTitle;
    const questionNumber = Math.min(activeTaskState.currentIndex, activeTaskState.totalQuestions);
    document.getElementById('task-progress-display').textContent = activeTaskState.blocks.length
        ? `Block ${activeTaskState.currentBlockIndex + 1} of ${activeTaskState.blocks.length} · Question ${questionNumber} of ${activeTaskState.totalQuestions}`
        : `Question ${questionNumber} of ${activeTaskState.totalQuestions}`;
    const modeBadges = document.getElementById('task-mode-badges');
    if (modeBadges) {
        const badges = [];
        if (activeTaskState.taskType === 'test') {
            const guidanceActive = getActiveGuidanceMode() !== 'independent';
            badges.push(guidanceActive
                ? '<span class="badge" style="background: #fef3c7; color: #b45309; border: 1px solid #fde68a;">📝 Assessment Mode (Teacher Guidance Enabled)</span>'
                : '<span class="badge" style="background: #fef3c7; color: #b45309; border: 1px solid #fde68a;">📝 Assessment Mode (Hints &amp; Step Solutions Suppressed)</span>');
        }
        if (activeTaskState.taskId) {
            const syncLabel = activeTaskState.isPreview
                ? 'Preview mode — progress is not saved.'
                : testDraftSyncStatus === 'cloud'
                    ? '☁️ Progress auto-saved (resumable on any device).'
                    : testDraftSyncStatus === 'saving'
                        ? '☁️ Saving progress…'
                        : '💾 Progress saved in this browser on this device.';
            badges.push(`<span class="badge" id="test-draft-sync-badge">${syncLabel}</span>`);
            if (!activeTaskState.isPreview) {
                badges.push('<button type="button" id="btn-sync-teacher-updates" class="btn-secondary" style="font-size:0.75rem;padding:2px 8px;" onclick="syncServerAssessmentDraft(true)" title="Check for teacher question resets or extra attempts">↻ Check updates</button>');
            }
        }
        if (activeTaskState.taskType === 'test_correction') {
            const scopeLabel = activeTaskState.correctionsScope === 'full_questions'
                ? 'Full Missed Questions' : 'Missed Steps Only';
            badges.push(`<span class="badge">🩹 Test Corrections (${scopeLabel})</span>`);
        }
        const curBlockState = activeTaskState.blockStates?.[activeTaskState.currentBlockIndex];
        if (activeTaskState.taskType !== 'test' && activeTaskState.blockStates?.length) {
            const prog = computeAssignmentProgress(activeTaskState);
            badges.push(`<span class="badge" id="assignment-live-score-badge" style="background: #dcfce7; color: #166534; font-weight: 700;">Score: ${prog.liveScore}%</span>`);
        }
        if (activeTaskState.blockMode === 'scaffold' || activeTaskState.blockMode === 'mastery') {
            const isGuided = activeTaskState.currentPhase === 'guided';
            const soloDone = curBlockState?.cleanPassesCount || 0;
            const soloReq = curBlockState?.requiredSoloSolves || curBlockState?.requiredPasses || 1;
            const maxCap = curBlockState?.maxAttempts ? ` · Max ${curBlockState.maxAttempts}` : '';
            const phaseText = isGuided
                ? 'Guided Warm-Up · Hints ON'
                : `Independent (${soloDone}/${soloReq} solo${maxCap}) · Hints OFF`;
            badges.push(`<span class="badge" style="background: #eff6ff; color: #1d4ed8;">🎓 Guided → Independent (${phaseText})</span>`);
        } else if (activeTaskState.blockMode === 'all_hints') {
            const solved = curBlockState?.correctCount || 0;
            const target = curBlockState?.count || 1;
            badges.push(`<span class="badge" style="background: #dbeafe; color: #1e40af;">📘 Practice (${solved}/${target} solved · Hints ON)</span>`);
        } else if (activeTaskState.blockMode === 'no_hints' && activeTaskState.taskType !== 'test') {
            const solved = curBlockState?.correctCount || 0;
            const target = curBlockState?.count || 1;
            badges.push(`<span class="badge" style="background: #f1f5f9; color: #334155;">📝 Practice (${solved}/${target} solved · Hints OFF)</span>`);
        }
        modeBadges.innerHTML = badges.join('');
        const item = activeTaskState.questionQueue[activeTaskState.currentIndex - 1];
        if (activeTaskState.taskType === 'test_correction' && item?.source_q && item?.step_label) {
            const source = document.createElement('span');
            source.className = 'badge';
            source.textContent = `🩹 Correction from Q${item.source_q} · ${item.step_label}`;
            modeBadges.appendChild(source);
        }
    }
    const progressTrack = banner.querySelector('[role="progressbar"]');
    const progressFill = document.getElementById('task-progress-fill');
    const completedQuestions = Math.max(0, activeTaskState.currentIndex - 1);
    const progress = completedQuestions / activeTaskState.totalQuestions;
    if (progressTrack) progressTrack.setAttribute('aria-valuenow', String(completedQuestions));
    if (progressTrack) progressTrack.setAttribute('aria-valuemax', String(activeTaskState.totalQuestions));
    if (progressFill) progressFill.style.width = `${progress * 100}%`;
}

function getAssessmentChipStatus(questionStates) {
    const valid = questionStates.filter(Boolean);
    if (!valid.length) return { status: 'unattempted', mark: '' };
    const allCompleted = valid.length === questionStates.length && valid.every(q => q.completed);
    if (allCompleted) {
        const totalScore = valid.reduce((sum, q) => sum + (Number.isFinite(q.score) ? q.score : q.correct ? 1 : 0), 0);
        if (totalScore >= valid.length - 1e-6) return { status: 'completed', mark: '✔' };
        if (totalScore > 1e-6) return { status: 'partial', mark: '◐' };
        return { status: 'incorrect', mark: '✘' };
    }
    if (valid.some(q => q.attempted || q.completed)) {
        return { status: 'in-progress', mark: '…' };
    }
    return { status: 'unattempted', mark: '' };
}

function usesPerQuestionTaskNavigation(taskState = activeTaskState) {
    return Boolean(taskState?.active && (taskState.taskType === 'test' || !taskState.blocks.length));
}

function renderTaskNavigationChips() {
    const navBar = document.getElementById('task-nav-bar');
    const chips = document.getElementById('task-question-chips');
    if (!activeTaskState.active) {
        if (navBar) navBar.style.display = 'none';
        return;
    }

    activeTaskState.totalQuestions = activeTaskState.questionQueue.length;
    activeTaskState.questionsState.length = activeTaskState.totalQuestions;
    if (navBar) navBar.style.display = 'flex';
    if (!chips) return;
    chips.replaceChildren();
    const isTest = activeTaskState.taskType === 'test';

    if (activeTaskState.blocks.length && !usesPerQuestionTaskNavigation()) {
        activeTaskState.blocks.forEach((block, index) => {
            const blockState = activeTaskState.blockStates[index];
            const chip = document.createElement('button');
            chip.type = 'button';
            chip.className = 'task-chip';
            let mark = '';
            if (blockState?.completed) chip.classList.add('completed');
            else if (blockState?.guidedPassed) chip.classList.add('half-completed');
            mark = blockState?.completed ? '✔' : blockState?.guidedPassed ? '½' : '';
            if (index === activeTaskState.currentBlockIndex) chip.classList.add('active');
            chip.textContent = `Q${index + 1} ${mark}`.trim();
            chip.title = block.title || block.topic || `Block ${index + 1}`;
            chip.addEventListener('click', () => jumpToTaskQuestion(index));
            chips.appendChild(chip);
        });
        const previousButton = document.getElementById('btn-task-prev');
        const nextButton = document.getElementById('btn-task-next');
        if (previousButton) previousButton.disabled = activeTaskState.currentBlockIndex <= 0;
        if (nextButton) nextButton.disabled = activeTaskState.currentBlockIndex >= activeTaskState.blocks.length - 1;
        return;
    }

    activeTaskState.questionQueue.forEach((question, index) => {
        const questionState = activeTaskState.questionsState[index];
        const chip = document.createElement('button');
        chip.type = 'button';
        chip.className = 'task-chip';
        if (isTest) {
            const chipInfo = getAssessmentChipStatus([questionState]);
            if (chipInfo.status !== 'unattempted') chip.classList.add(chipInfo.status);
            chip.textContent = `Q${index + 1} ${chipInfo.mark}`.trim();
            const blockTitle = question?.blockIndex !== undefined
                ? (activeTaskState.blocks[question.blockIndex]?.title || question.topic)
                : question?.topic;
            if (blockTitle) chip.title = `Q${index + 1}: ${blockTitle}`;
        } else {
            if (questionState?.completed) {
                chip.textContent = `Q${index + 1} ✔`;
                chip.classList.add('completed');
            } else if (questionState?.attempted && !questionState?.completed) {
                const isWrong = questionState.correct === false;
                chip.textContent = `Q${index + 1} ${isWrong ? '✘' : '↻'}`;
                chip.classList.add(isWrong ? 'incorrect' : 'in-progress');
            } else {
                chip.textContent = `Q${index + 1}`;
            }
        }
        if (index + 1 === activeTaskState.currentIndex) chip.classList.add('active');
        chip.addEventListener('click', () => jumpToTaskQuestion(index + 1));
        chips.appendChild(chip);
    });

    const previousButton = document.getElementById('btn-task-prev');
    const nextButton = document.getElementById('btn-task-next');
    if (previousButton) previousButton.disabled = activeTaskState.currentIndex <= 1;
    if (nextButton) nextButton.disabled = activeTaskState.currentIndex >= activeTaskState.totalQuestions;
}

function captureTaskQuestionState() {
    if (!activeTaskState.active || !currentProblem) return;
    const index = activeTaskState.currentIndex - 1;
    const context = getTaskProblemContext();
    if (!isTaskProblemContextValid(currentProblem, currentProblemContext)
        || !sameTaskProblemContext(currentProblemContext, context)) return;
    const existing = activeTaskState.questionsState[index] || {};
    const captured = captureCurrentQuestionState(existing);
    captured.problemContext = currentProblemContext;
    activeTaskState.questionsState[index] = captured;
    const blockState = activeTaskState.blockStates[activeTaskState.currentBlockIndex];
    if (blockState) {
        blockState.cachedProblem = currentProblem;
        blockState.cachedProblemContext = currentProblemContext;
        blockState.cachedInputs = {
            answer: captured.answer || '',
            stageInputs: currentQuestionAnswers.slice()
        };
    }
}

function captureCurrentQuestionState(existing = {}) {
    if (!currentProblem) return null;
    const singleInput = document.getElementById('answer-input');
    const frqInput = document.getElementById('frq-response-input');
    const completed = existing.completed ?? (
        currentProblem.problem_mode === 'full_frq'
            ? Boolean(document.getElementById('frq-submit-full')?.hidden)
            : currentProblem.steps?.length
                ? currentStepAttemptStates.length === currentProblem.steps.length &&
                    currentStepAttemptStates.every(step => step.resolved)
                : Boolean(singleInput?.disabled && document.getElementById('submit-btn')?.style.display === 'none')
    );
    const stageStates = currentProblem.steps
        ? currentProblem.steps.map((step, stageIndex) => {
            const controls = getStageControlElements(stageIndex, step);
            const values = controls.map(control => (
                typeof readControlValue === 'function'
                    ? readControlValue(control)
                    : control.matches?.('math-field')
                        ? (typeof control.getValue === 'function' ? control.getValue() : (control.value ?? ''))
                        : (control.value ?? '')
            ));
            const disabledStates = controls.map(control => Boolean(
                control.matches?.('math-field')
                    ? control.readOnly
                    : control.disabled
            ));
            if (values.some(v => String(v ?? '').trim() !== '')) {
                currentQuestionAnswers[stageIndex] = controls.length > 1 ? values : values[0];
            }
            return {
                values,
                disabledStates,
                feedbackStyles: controls.map(control => ({
                    borderColor: control.style?.borderColor || '',
                    backgroundColor: control.style?.backgroundColor || ''
                })),
                feedbackStates: controls.map(control => ({
                    state: control.dataset?.feedbackState || '',
                    showBadge: control.dataset?.feedbackBadge !== 'false'
                })),
                value: values[0] ?? '',
                disabled: disabledStates[0] ?? false,
                display: document.getElementById(`stage-box-${stageIndex}`)?.style.display || '',
                className: document.getElementById(`stage-box-${stageIndex}`)?.className || 'stage-box',
                status: document.getElementById(`stage-status-${stageIndex}`)?.innerHTML || '',
                revealDisplay: document.getElementById(`stage-reveal-${stageIndex}`)?.style.display || 'none',
                revealText: document.getElementById(`stage-reveal-${stageIndex}`)?.textContent || '',
                buttonDisabled: document.getElementById(`stage-btn-${stageIndex}`)?.disabled ?? false,
                attemptWarning: document.getElementById(`stage-input-warning-${stageIndex}`)?.textContent || '',
                attemptWarningDisplay: document.getElementById(`stage-input-warning-${stageIndex}`)?.style.display || 'none'
            };
        })
        : [];
    const frqFields = currentProblem.problem_mode === 'full_frq'
        ? {
            frqResponseText: frqInput ? frqInput.value : (existing.frqResponseText ?? ''),
            frqDisabled: frqInput ? Boolean(frqInput.disabled) : Boolean(existing.frqDisabled),
            frqFeedbackHtml: document.getElementById('frq-full-feedback')?.innerHTML ?? existing.frqFeedbackHtml ?? '',
            frqExemplarHtml: document.getElementById('frq-exemplar')?.innerHTML ?? existing.frqExemplarHtml ?? ''
        }
        : {};
    return {
        ...existing,
        ...frqFields,
        problem: currentProblem,
        completed,
        answer: singleInput?.value ?? existing.answer ?? '',
        answerDisabled: singleInput ? Boolean(singleInput.disabled) : Boolean(existing.answerDisabled),
        answerFeedbackState: singleInput?.dataset?.feedbackState ?? existing.answerFeedbackState ?? '',
        frqAttemptsUsed: currentProblem.problem_mode === 'full_frq'
            ? (Number.isFinite(Number(currentFrqAttemptCount)) ? currentFrqAttemptCount : existing.frqAttemptsUsed ?? 0)
            : null,
        frqMaxAttempts: currentProblem.problem_mode === 'full_frq'
            ? (typeof getFrqMaxAttempts === 'function' ? getFrqMaxAttempts() : (existing.frqMaxAttempts ?? 2))
            : null,
        stageInputs: currentQuestionAnswers.slice(),
        stepAttemptStates: currentStepAttemptStates.map(step => ({ ...step })),
        stageStates,
        feedbackHtml: document.getElementById('feedback-banner')?.innerHTML || '',
        feedbackClass: document.getElementById('feedback-banner')?.className || 'banner',
        feedbackDisplay: document.getElementById('feedback-banner')?.style.display || 'none',
        solutionHtml: document.getElementById('solution-content')?.innerHTML || '',
        solutionDisplay: document.getElementById('solution-card')?.style.display || 'none'
    };
}

function restoreTaskQuestionState(questionState) {
    currentQuestionAnswers = questionState.stageInputs?.slice() || [];
    const expectedStepCount = Array.isArray(currentProblem?.steps) ? currentProblem.steps.length : 0;
    if (Array.isArray(questionState.stepAttemptStates) &&
        expectedStepCount > 0 &&
        questionState.stepAttemptStates.length === expectedStepCount) {
        currentStepAttemptStates = questionState.stepAttemptStates.map(step => ({ ...step }));
    } else if (expectedStepCount > 0 && currentStepAttemptStates.length === expectedStepCount) {
        questionState.stepAttemptStates = currentStepAttemptStates.map(step => ({ ...step }));
    }
    if (currentProblem?.problem_mode === 'full_frq') {
        if (Number.isFinite(Number(questionState.frqAttemptsUsed))) {
            currentFrqAttemptCount = Number(questionState.frqAttemptsUsed);
        }
        if (questionState.frqEvaluation) {
            currentFrqEvaluation = questionState.frqEvaluation;
        }
        const frqInput = document.getElementById('frq-response-input');
        if (frqInput) {
            const frqVal = questionState.frqResponseText ?? '';
            frqInput.value = frqVal;
            if (typeof markAnswerControlTouched === 'function' && String(frqVal).trim() !== '') {
                markAnswerControlTouched(frqInput);
            }
            frqInput.disabled = Boolean(questionState.completed || questionState.frqDisabled);
        }
        const frqFb = document.getElementById('frq-full-feedback');
        if (frqFb && questionState.frqFeedbackHtml !== undefined) {
            frqFb.innerHTML = questionState.frqFeedbackHtml || '';
        }
        const frqEx = document.getElementById('frq-exemplar');
        if (frqEx && questionState.frqExemplarHtml !== undefined) {
            frqEx.innerHTML = questionState.frqExemplarHtml || '';
            frqEx.hidden = !questionState.frqExemplarHtml;
        }
        const frqSub = document.getElementById('frq-submit-full');
        const frqNext = document.getElementById('frq-next-question');
        if (frqSub) {
            const locked = Boolean(questionState.completed || questionState.frqDisabled);
            frqSub.hidden = locked;
            if (!locked && (questionState.frqAttemptsUsed || 0) > 0) {
                frqSub.textContent = 'Revise Missed Parts and Resubmit';
            }
        }
        if (frqNext) frqNext.hidden = !(questionState.completed && activeTaskState.active);
        const frqBadge = document.getElementById('frq-attempts-badge');
        if (frqBadge && Number.isFinite(Number(questionState.frqAttemptsUsed))) {
            updateAttemptsBadge(frqBadge, Number(questionState.frqAttemptsUsed), Number(questionState.frqMaxAttempts || 2));
        }
    } else if (currentProblem.steps) {
        questionState.stageStates?.forEach((stage, index) => {
            const controls = getStageControlElements(index, currentProblem.steps[index]);
            const box = document.getElementById(`stage-box-${index}`);
            const status = document.getElementById(`stage-status-${index}`);
            const reveal = document.getElementById(`stage-reveal-${index}`);
            const verifyButton = document.getElementById(`stage-btn-${index}`);
            const warning = document.getElementById(`stage-input-warning-${index}`);
            if (box && stage.display !== undefined) box.style.display = stage.display;
            if (stage.values) {
                controls.forEach((control, controlIndex) => {
                    if (!control) return;
                    const savedFeedback = stage.feedbackStates?.[controlIndex];
                    const legacyStyle = stage.feedbackStyles?.[controlIndex];
                    const restoredState = savedFeedback?.state ||
                        (typeof inferControlFeedbackState === 'function' ? inferControlFeedbackState(legacyStyle) : '');
                    if (typeof setControlFeedbackState === 'function') {
                        setControlFeedbackState(control, restoredState, {
                            showBadge: savedFeedback ? savedFeedback.showBadge !== false : Boolean(restoredState)
                        });
                    }
                    if (control.style && (!restoredState || legacyStyle?.borderColor || legacyStyle?.backgroundColor)) {
                        control.style.borderColor = legacyStyle?.borderColor || '';
                        control.style.backgroundColor = legacyStyle?.backgroundColor || '';
                    }
                    const val = stage.values[controlIndex] ?? '';
                    const isDisabled = Boolean(stage.disabledStates?.[controlIndex] ?? false);
                    if (typeof writeControlValue === 'function') {
                        writeControlValue(control, val);
                    } else if (control.matches?.('math-field')) {
                        if (typeof control.setValue === 'function') control.setValue(val);
                        else control.value = val;
                    } else {
                        control.value = val;
                    }
                    if (control.matches?.('math-field')) {
                        control.readOnly = isDisabled;
                    } else {
                        control.disabled = isDisabled;
                    }
                    if (typeof markAnswerControlTouched === 'function' && String(val).trim() !== '') {
                        markAnswerControlTouched(control);
                    }
                    if (control.matches?.('select.stage-long-select')) updateLongSelectText(control);
                });
            } else if (controls[0]) {
                const savedFeedback = stage.feedbackStates?.[0];
                const legacyStyle = stage.feedbackStyles?.[0];
                const restoredState = savedFeedback?.state ||
                    (typeof inferControlFeedbackState === 'function' ? inferControlFeedbackState(legacyStyle) : '');
                if (typeof setControlFeedbackState === 'function') {
                    setControlFeedbackState(controls[0], restoredState, {
                        showBadge: savedFeedback ? savedFeedback.showBadge !== false : Boolean(restoredState)
                    });
                }
                const val = stage.value ?? '';
                const isDisabled = Boolean(stage.disabled ?? false);
                if (typeof writeControlValue === 'function') {
                    writeControlValue(controls[0], val);
                } else if (controls[0].matches?.('math-field')) {
                    if (typeof controls[0].setValue === 'function') controls[0].setValue(val);
                    else controls[0].value = val;
                } else {
                    controls[0].value = val;
                }
                if (controls[0].matches?.('math-field')) {
                    controls[0].readOnly = isDisabled;
                } else {
                    controls[0].disabled = isDisabled;
                    if (controls[0].matches?.('select.stage-long-select')) updateLongSelectText(controls[0]);
                }
                if (typeof markAnswerControlTouched === 'function' && String(val).trim() !== '') {
                    markAnswerControlTouched(controls[0]);
                }
            }
            if (box) box.className = stage.className || 'stage-box';
            if (status) status.innerHTML = stage.status ?? '';
            if (reveal) {
                reveal.style.display = stage.revealDisplay ?? 'none';
                reveal.textContent = stage.revealText ?? '';
            }
            if (verifyButton) verifyButton.disabled = Boolean(stage.buttonDisabled ?? false);
            if (warning) {
                warning.textContent = stage.attemptWarning || '';
                warning.style.display = stage.attemptWarningDisplay || 'none';
            }
            const stepState = currentStepAttemptStates[index];
            if (stepState) {
                updateAttemptsBadge(
                    document.getElementById(`stage-attempts-${index}`),
                    stepState.attemptsUsed || 0,
                    stepState.maxAttempts || 1
                );
            }
            if (stepState?.frqEnabled) {
                const textarea = document.getElementById('frq-conclusion-input');
                const check = document.getElementById(`frq-check-${index}`);
                if (check && textarea) check.disabled = textarea.disabled || stepState.resolved;
                showFrqResult(index, activeTaskState.taskType !== 'test' ||
                    (activeTaskState.examCompleted && (activeTaskState.submitted || activeTaskState.isPreview)));
            }
        });
        const testSubmitButton = document.getElementById('test-submit-answer');
        if (testSubmitButton) {
            const allResolved = expectedStepCount > 0 &&
                currentStepAttemptStates.length === expectedStepCount &&
                currentStepAttemptStates.every(step => step.resolved);
            const completed = Boolean(questionState.completed || allResolved);
            testSubmitButton.disabled = completed;
            testSubmitButton.style.display = completed ? 'none' : 'inline-block';
            if (!completed && currentStepAttemptStates.some(step => step.attemptsUsed > 0 && !step.resolved)) {
                testSubmitButton.textContent = 'Resubmit Incorrect Steps';
            }
        }
    } else {
        const input = document.getElementById('answer-input');
        const submitBtn = document.getElementById('submit-btn');
        if (input) {
            const ansVal = questionState.answer ?? '';
            input.value = ansVal;
            if (typeof markAnswerControlTouched === 'function' && String(ansVal).trim() !== '') {
                markAnswerControlTouched(input);
            }
            if (typeof setControlFeedbackState === 'function') {
                setControlFeedbackState(input, questionState.answerFeedbackState || '');
            }
            input.disabled = Boolean(questionState.answerDisabled || questionState.completed);
        }
        if (submitBtn) {
            submitBtn.disabled = Boolean(questionState.completed);
            submitBtn.style.display = questionState.completed ? 'none' : 'inline-block';
        }
    }

    const feedback = document.getElementById('feedback-banner');
    if (feedback) {
        feedback.innerHTML = questionState.feedbackHtml || '';
        feedback.className = questionState.feedbackClass || 'banner';
        feedback.style.display = questionState.feedbackDisplay || 'none';
        bindOptionalStepButtons();
    }
    const solutionCard = document.getElementById('solution-card');
    const solutionContent = document.getElementById('solution-content');
    if (solutionContent) solutionContent.innerHTML = questionState.solutionHtml || '';
    if (solutionCard) solutionCard.style.display = questionState.solutionDisplay || 'none';
    if (questionState.completed) showTaskAdvanceButton();
    else hideTaskAdvanceButton();
}

function showTaskAdvanceButton() {
    const container = document.getElementById('task-advance-container');
    const button = document.getElementById('task-advance-btn');
    if (!container || !button || !activeTaskState.active) return;
    const currentQuestion = activeTaskState.questionsState[activeTaskState.currentIndex - 1];
    const blockState = activeTaskState.blockStates[activeTaskState.currentBlockIndex];
    if (activeTaskState.blocks.length) {
        const nextInBlock = activeTaskState.questionQueue.findIndex((question, index) =>
            index >= activeTaskState.currentIndex &&
            question.blockIndex === activeTaskState.currentBlockIndex &&
            !activeTaskState.questionsState[index]?.completed
        );
        const nextBlock = activeTaskState.blockStates.some((item, index) =>
            index !== activeTaskState.currentBlockIndex && !item.completed
        );
        let label = activeTaskState.taskType === 'test' ? 'Submit Assessment' : 'Finish Assignment 🏁';
        if (currentQuestion?.maxAttemptsReached) label = nextBlock ? 'Continue to Next Block →' : 'Finish Assignment 🏁';
        else if ((blockState?.mode === 'scaffold' || blockState?.mode === 'mastery') && !blockState.completed) {
            if (blockState.phase === 'guided') {
                label = 'Try Guided Problem (Hints ON) →';
            } else {
                label = blockState.cleanPassesCount > 0
                    ? 'Next Independent Problem (Hints OFF) →'
                    : 'Start Independent Problem (Hints OFF) →';
            }
        } else if (blockState?.mode === 'all_hints' && !blockState.completed) {
            label = 'Try Another Practice Problem →';
        } else if (blockState?.mode === 'no_hints' && activeTaskState.taskType !== 'test' && !blockState.completed) {
            label = 'Try Another Practice Problem (Hints OFF) →';
        } else if (nextInBlock >= 0) label = 'Continue in This Block →';
        else if (nextBlock) label = 'Continue to Next Block →';
        else if (activeTaskState.taskType !== 'test') label = 'Finish Assignment 🏁';
        button.textContent = label;
    } else {
        button.textContent = currentQuestion?.maxAttemptsReached
            ? 'Next Problem →'
            : activeTaskState.currentIndex === activeTaskState.totalQuestions
                ? activeTaskState.taskType === 'test' ? 'Submit Assessment' : 'Review & Submit Assessment 🏁'
                : 'Continue to Next Question →';
    }
    container.style.display = 'block';
}

function hideTaskAdvanceButton() {
    const container = document.getElementById('task-advance-container');
    if (container) container.style.display = 'none';
}

async function loadTaskQuestion(targetIndex) {
    if (!activeTaskState.active || targetIndex < 1 || targetIndex > activeTaskState.totalQuestions) return;
    activeTaskState.currentIndex = targetIndex;
    selectTaskTopic();
    updateCurrentTopicName();
    updateTaskRunnerUI();
    renderTaskNavigationChips();
    const cachedQuestion = activeTaskState.questionsState[targetIndex - 1];
    const expectedContext = getTaskProblemContext();
    activeTaskState.isLoadingQuestion = true;
    try {
        if (cachedQuestion?.problem
            && isTaskProblemContextValid(cachedQuestion.problem, cachedQuestion.problemContext)) {
            currentProblem = cachedQuestion.problem;
            currentProblemContext = cachedQuestion.problemContext;
            await loadProblem(currentProblem, currentProblemContext);
        } else {
            if (cachedQuestion?.problem) activeTaskState.questionsState[targetIndex - 1] = null;
            currentProblem = null;
            currentProblemContext = null;
            await loadProblem(null, expectedContext);
        }
    } finally {
        activeTaskState.isLoadingQuestion = false;
    }
}

async function jumpToTaskQuestion(targetIndex) {
    if (!activeTaskState.active) return;
    if (activeTaskState.isVerifying) return;
    if (activeTaskState.blocks.length && !usesPerQuestionTaskNavigation()) {
        if (targetIndex < 0 || targetIndex >= activeTaskState.blocks.length) return;
        captureTaskQuestionState();
        if (supportsLiveTaskDraft()) queueSaveTestDraft();
        const targetQuestions = activeTaskState.questionQueue
            .map((question, index) => ({ question, index }))
            .filter(({ question }) => question.blockIndex === targetIndex);
        if (!targetQuestions.length) return;
        const unfinished = targetQuestions.find(({ index }) => !activeTaskState.questionsState[index]?.completed);
        const targetQuestionIndex = unfinished?.index ?? targetQuestions[targetQuestions.length - 1].index;
        await loadTaskQuestion(targetQuestionIndex + 1);
        return;
    }
    if (targetIndex < 1 || targetIndex > activeTaskState.totalQuestions) return;
    captureTaskQuestionState();
    if (supportsLiveTaskDraft()) queueSaveTestDraft();
    await loadTaskQuestion(targetIndex);
}

function stepTaskQuestion(delta) {
    if (!activeTaskState.active) return;
    const target = usesPerQuestionTaskNavigation()
        ? activeTaskState.currentIndex + delta
        : activeTaskState.currentBlockIndex + delta;
    jumpToTaskQuestion(target);
}
if (typeof window !== 'undefined') window.stepTaskQuestion = stepTaskQuestion;

async function advanceToNextOrSummary() {
    if (!activeTaskState.active) return;
    captureTaskQuestionState();
    if (activeTaskState.blocks.length) {
        const blockIndex = activeTaskState.currentBlockIndex;
        const nextInBlock = activeTaskState.questionQueue.findIndex((question, index) =>
            index >= activeTaskState.currentIndex &&
            question.blockIndex === blockIndex &&
            !activeTaskState.questionsState[index]?.completed
        );
        if (nextInBlock >= 0) {
            await loadTaskQuestion(nextInBlock + 1);
            return;
        }
        const nextBlock = activeTaskState.blockStates.findIndex((item, index) =>
            index > blockIndex && !item.completed
        );
        const earlierIncomplete = activeTaskState.blockStates.findIndex((item, index) =>
            index < blockIndex && !item.completed
        );
        const targetBlock = nextBlock >= 0 ? nextBlock : earlierIncomplete;
        if (targetBlock >= 0) {
            await jumpToTaskQuestion(targetBlock);
            return;
        }
        if (activeTaskState.blockStates.every(item => item.completed)) {
            if (activeTaskState.taskType === 'test') openAssessmentSubmitConfirmModal();
            else await completeStudentTask();
        }
        return;
    }
    if (activeTaskState.currentIndex < activeTaskState.totalQuestions) {
        await jumpToTaskQuestion(activeTaskState.currentIndex + 1);
        return;
    }
    if (activeTaskState.taskType === 'test') {
        openAssessmentSubmitConfirmModal();
        return;
    }
    await completeStudentTask();
}

function selectTaskTopic() {
    if (!activeTaskState.active) return;
    const queuedQuestion = activeTaskState.questionQueue[activeTaskState.currentIndex - 1];
    if (queuedQuestion) {
        activeTaskState.selectedTopic = queuedQuestion.topic;
        activeTaskState.allowHints = queuedQuestion.allow_hints;
        activeTaskState.allowFrqConclusion = Boolean(queuedQuestion.allow_frq_conclusion);
        activeTaskState.frqRetryMode = queuedQuestion.frq_retry_mode || 'revision';
        if (queuedQuestion.blockId) {
            activeTaskState.currentBlockIdx = queuedQuestion.blockIndex ?? 0;
            activeTaskState.currentBlockIndex = activeTaskState.currentBlockIdx;
            activeTaskState.currentBlock = activeTaskState.blocks[activeTaskState.currentBlockIdx] || null;
            activeTaskState.blockMode = queuedQuestion.mode || activeTaskState.currentBlock?.mode || null;
            const blockState = activeTaskState.blockStates[activeTaskState.currentBlockIdx];
            activeTaskState.currentBlock = activeTaskState.currentBlock || null;
            if (blockState) {
                activeTaskState.currentPhase = queuedQuestion.allow_hints ? 'guided' : 'independent';
                activeTaskState.masteryAttempts = blockState.attemptsCount + 1;
                activeTaskState.maxMasteryAttempts = blockState.maxAttempts;
            }
            activeTaskState.currentBlockId = queuedQuestion.blockId;
            if (blockState) {
                activeTaskState.masteryAttempts = blockState.attemptsCount + 1;
                activeTaskState.maxMasteryAttempts = blockState.maxAttempts;
            } else {
                activeTaskState.masteryAttempts = 0;
                activeTaskState.maxMasteryAttempts = 4;
            }
            activeTaskState.currentPhase = queuedQuestion.allow_hints ? 'guided' : 'independent';
            activeTaskState.blockProgress = {
                qInBlock: queuedQuestion.qInBlock ?? 0,
                phase: queuedQuestion.phase || 'hint_on',
                failedUnassisted: queuedQuestion.phase === 'scaffold_retry' ||
                    queuedQuestion.phase === 'mastery_hint'
            };
        } else {
            activeTaskState.currentBlock = null;
            activeTaskState.currentBlockId = null;
            activeTaskState.blockMode = null;
            activeTaskState.masteryAttempts = 0;
            activeTaskState.maxMasteryAttempts = 4;
            activeTaskState.currentPhase = queuedQuestion.allow_hints ? 'guided' : 'independent';
        }
        state.selectedTopic = queuedQuestion.topic;
        updateCurrentTopicName();
        window.dispatchEvent(new Event('lsrl-notation-change'));
        return;
    }

    const topics = activeTaskState.topics;
    const topic = topics.length
        ? topics[(activeTaskState.currentIndex - 1) % topics.length]
        : activeTaskState.selectedTopic;
    state.selectedTopic = topic || 'random';
    updateCurrentTopicName();
}

function removeTaskIdFromUrl() {
    const url = new URL(window.location.href);
    url.searchParams.delete('task_id');
    window.history.replaceState({}, '', `${url.pathname}${url.search}${url.hash}`);
    taskId = null;
}

function setTaskIdInUrl(assignedTaskId) {
    const url = new URL(window.location.href);
    url.searchParams.set('task_id', String(assignedTaskId));
    window.history.replaceState(history.state, '', `${url.pathname}${url.search}${url.hash}`);
    taskId = String(assignedTaskId);
}

async function fetchAssignedTask(assignedTaskId) {
    if (!currentUser) throw new Error('Sign in with your student account to start this task.');

    const headers = { 'Content-Type': 'application/json' };
    if (currentSession?.access_token) headers.Authorization = `Bearer ${currentSession.access_token}`;
    const response = await fetch(`/api/student/tasks/${encodeURIComponent(currentUser.id)}`, { headers });
    if (!response.ok) throw new Error(`Could not load assigned tasks (${response.status}).`);

    const tasks = await response.json();
    const task = tasks.find(item => String(item.assessment_id) === String(assignedTaskId));
    if (!task) throw new Error('This task is not assigned to your account or is no longer active.');
    return task;
}

async function startAssignedTask(assignedTaskId) {
    await startStudentTask(await fetchAssignedTask(assignedTaskId));
}

function openTestPinModal(task, savedSession = null, retrySubmission = false, options = {}) {
    const lockScreen = Boolean(options?.lockScreen);
    pendingTestUnlock = { task, savedSession, retrySubmission, lockScreen, userId: currentUser.id };
    const dialog = document.getElementById('test-pin-modal');
    const titleEl = document.getElementById('test-pin-title');
    const cancelBtn = document.getElementById('test-pin-cancel');
    const input = document.getElementById('test-pin-input');
    const error = document.getElementById('test-pin-error');
    if (titleEl) titleEl.textContent = lockScreen ? 'Test Locked — Re-enter Access Code' : 'Unlock Test';
    if (cancelBtn) cancelBtn.hidden = lockScreen;
    input.value = '';
    error.textContent = '';
    error.hidden = true;
    if (!dialog.open) dialog.showModal();
    input.focus();
}

async function submitTestPin(event) {
    event.preventDefault();
    const pending = pendingTestUnlock;
    if (!pending || !currentSession?.access_token) return;
    const submit = document.getElementById('test-pin-submit');
    const error = document.getElementById('test-pin-error');
    let starting = false;
    submit.disabled = true;
    error.hidden = true;
    try {
        const response = await fetch(`/api/student/tasks/${encodeURIComponent(pending.task.assessment_id)}/unlock`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                Authorization: `Bearer ${currentSession.access_token}`
            },
            body: JSON.stringify({ access_code: document.getElementById('test-pin-input').value })
        });
        const result = await response.json();
        if (!response.ok) throw new Error(result.detail || `Could not unlock assessment (${response.status}).`);
        if (result.unlocked !== true) throw new Error('The assessment could not be unlocked.');
        if (result.launch_token) {
            window._activeExamLaunchTokens[String(pending.task.assessment_id)] = result.launch_token;
        }
        if (pendingTestUnlock !== pending || currentUser?.id !== pending.userId) return;
        const task = await fetchAssignedTask(pending.task.assessment_id);
        if (pendingTestUnlock !== pending || currentUser?.id !== pending.userId) return;
        if (task.requires_access_code && !task.access_unlocked) {
            throw new Error('The assessment code changed. Ask your teacher for the current code.');
        }
        unlockedTestIds.add(String(task.assessment_id));
        pendingTestUnlock = null;
        document.getElementById('test-pin-modal').close();
        starting = true;
        if (pending.retrySubmission) {
            await completeStudentTask();
        } else if (pending.lockScreen) {
            if (typeof syncServerAssessmentDraft === 'function') {
                await syncServerAssessmentDraft(false).catch(() => {});
            }
            window.showToast?.('Test unlocked — you may continue.', { type: 'success' });
        } else if (pending.savedSession &&
            (pending.savedSession.activeTaskState.resetVersion || null) === (task.config?._submission_reset_version || null)) {
            const restored = await restoreActiveSession(pending.savedSession);
            if (!restored) await startStudentTask(task);
        } else {
            await startStudentTask(task);
        }
    } catch (failure) {
        if (starting) {
            console.error('Could not start unlocked assessment:', failure);
            window.showToast?.(failure.message || 'Could not start the assessment.', { type: 'error' });
        } else if (pendingTestUnlock === pending) {
            error.textContent = failure.message || 'Could not unlock the assessment.';
            error.hidden = false;
        }
    } finally {
        submit.disabled = false;
    }
}

function computeGuidedCreditPct(blockState) {
    if (!blockState) return 50;
    const reqSolo = Math.min(50, Math.max(1, parseInt(blockState.requiredSoloSolves ?? blockState.requiredPasses ?? 1, 10) || 1));
    const creditMode = blockState.guidedCreditMode ?? blockState.guided_credit_mode;
    if (creditMode === 'none') return 0;
    if (creditMode === 'equal_share') return 100 / (reqSolo + 1);
    if (creditMode === 'percent') {
        const raw = Number(blockState.guidedCreditPct ?? blockState.guided_credit_pct ?? 50);
        return Number.isFinite(raw) ? Math.max(0, Math.min(100, raw)) : 50;
    }
    return blockState.mode === 'mastery' ? (100 / (reqSolo + 1)) : 50;
}

function computeBlockScoreFraction(blockState) {
    if (!blockState || typeof blockState !== 'object') return 0;
    const mode = blockState.mode || 'scaffold';
    if (mode === 'scaffold' || mode === 'mastery') {
        if (blockState.completed && !blockState.maxAttemptsReached) return 1;
        const firstGuided = Boolean(blockState.firstGuidedPassed ?? blockState.guidedPassed);
        const cleanPasses = Math.max(0, Number(blockState.cleanPassesCount || 0));
        if (!firstGuided && cleanPasses === 0) return 0;
        const reqSolo = Math.min(50, Math.max(1, parseInt(blockState.requiredSoloSolves ?? blockState.requiredPasses ?? 1, 10) || 1));
        const g = computeGuidedCreditPct(blockState) / 100;
        const soloFrac = Math.min(1, cleanPasses / reqSolo);
        return Math.max(0, Math.min(1, g + (1 - g) * soloFrac));
    }
    const count = Math.max(1, parseInt(blockState.count, 10) || 1);
    if (mode === 'all_hints') {
        if (blockState.completed) return 1;
        const correct = Math.max(0, Number(blockState.correctCount ?? blockState.completedCount ?? 0));
        return Math.max(0, Math.min(1, correct / count));
    }
    const earned = Number.isFinite(Number(blockState.earnedPoints))
        ? Number(blockState.earnedPoints)
        : Number(blockState.correctCount || 0);
    return Math.max(0, Math.min(1, earned / count));
}

function applyTestPromptCopyPolicy(taskConfig) {
    const prompt = document.getElementById('problem-prompt');
    if (!prompt) return;
    const disabled = Boolean(taskConfig?.disable_prompt_copy);
    prompt.style.userSelect = disabled ? 'none' : '';
    if (prompt.dataset.testCopyPolicyBound === 'true') return;
    prompt.dataset.testCopyPolicyBound = 'true';
    ['copy', 'cut', 'contextmenu'].forEach(eventName => {
        prompt.addEventListener(eventName, event => {
            if (prompt.style.userSelect === 'none') event.preventDefault();
        });
    });
}

function computeAssignmentProgress(taskState) {
    const blocks = taskState?.blockStates;
    if (!Array.isArray(blocks) || !blocks.length) {
        const responses = Array.isArray(taskState?.responses) ? taskState.responses : [];
        const total = Math.max(Number(taskState?.totalQuestions || 0), responses.length, 1);
        const earned = responses.reduce((sum, r) => sum + (Number.isFinite(r?.score) ? r.score : r?.correct ? 1 : 0), 0);
        return {
            liveScore: Math.max(0, Math.min(100, Math.round((earned / total) * 100))),
            earnedWeight: earned,
            totalWeight: total,
            completedBlocks: 0,
            totalBlocks: 0
        };
    }
    let earnedWeight = 0;
    let totalWeight = 0;
    let completedBlocks = 0;
    blocks.forEach(bs => {
        if (!bs) return;
        const weight = (bs.mode === 'scaffold' || bs.mode === 'mastery')
            ? 1
            : Math.max(1, parseInt(bs.count, 10) || 1);
        const frac = computeBlockScoreFraction(bs);
        totalWeight += weight;
        earnedWeight += weight * frac;
        if (bs.completed) completedBlocks += 1;
    });
    const liveScore = totalWeight > 0 ? Math.max(0, Math.min(100, Math.round((earnedWeight / totalWeight) * 100))) : 0;
    return { liveScore, earnedWeight, totalWeight, completedBlocks, totalBlocks: blocks.length };
}

function isSubmittedTestTask(task) {
    if (!task) return false;
    const kind = task.task_type || task.type;
    const status = task.status || '';
    return kind === 'test' && (
        status === 'submitted' ||
        status === 'completed' ||
        task.already_submitted === true
    );
}

async function startStudentTask(task) {
    if (activeTaskState.active && activeTaskState.taskType === 'test' && !activeTaskState.examCompleted) {
        throw new Error('Exit or complete the active assessment before starting another task.');
    }
    if (isSubmittedTestTask(task)) {
        throw new Error('This test has already been submitted and is locked.');
    }
    if (task.status !== 'preview') task = await fetchAssignedTask(task.assessment_id);
    if (isSubmittedTestTask(task)) {
        throw new Error('This test has already been submitted and is locked.');
    }
    const taskType = task.task_type === 'test' || task.type === 'test'
        ? 'test'
        : task.task_type || task.type || 'assignment';
    const requestedTaskId = task.id || task.assessment_id;
    if (requestedTaskId) setTaskIdInUrl(requestedTaskId);
    const isTest = taskType === 'test';
    if (isTest && task.status !== 'preview') {
        const testId = String(task.assessment_id);
        if (task.requires_access_code && task.access_unlocked) unlockedTestIds.add(testId);
        else unlockedTestIds.delete(testId);
        if (task.requires_access_code &&
            (!unlockedTestIds.has(testId) || !window._activeExamLaunchTokens[testId])) {
            openTestPinModal(task);
            return;
        }
    }
    const topics = getTaskTopics(task);
    const configuredCount = parseInt(task.question_count || task.config?.total_count || task.config?.count, 10);
    const isCorrection = taskType === 'test_correction' && task.status !== 'preview';
    if (isCorrection && task.perfect_on_parent) throw new Error('No corrections are needed for the original assessment.');
    if (isCorrection && task.parent_submission_missing) throw new Error('Submit the original assessment before starting corrections.');
    if (isCorrection && task.correction_error) throw new Error(task.correction_error);
    const assignedTopic = task.skill_topic || task.config?.skill_topic || task.config?.topic;
    const supportedTopics = new Set([
        ...TOPIC_REGISTRY.map(topic => topic.id),
        ...Object.values(FRQ_TOPIC_MAP),
        ...Object.keys(LEGACY_TOPIC_TITLES)
    ]);
    const isSupportedTopic = topicId =>
        supportedTopics.has(topicId) || (typeof topicId === 'string' && topicId.startsWith('custom_'));
    const questionQueue = [];
    if (isCorrection && (!Array.isArray(task.missed_questions) || !task.missed_questions.length)) {
        throw new Error('No missed questions are available. Contact your teacher.');
    }
    const configuredBlocks = isCorrection
        ? task.missed_questions.map((question, index) => ({
            ...question,
            id: `correction-${index}`,
            count: 1,
            mode: 'mastery',
            required_solo_solves: question.required_passes || 2,
            required_passes: question.required_passes || 2,
            guided_credit_mode: 'equal_share',
            on_solo_miss: 'student_choice',
            safety_net_solo_attempts: null,
            max_attempts: 6
        }))
        : Array.isArray(task.config?.blocks) ? task.config.blocks : null;
    const taskBlocks = configuredBlocks
        ? configuredBlocks.map((block, index) => {
            const stepAttemptLimit = Number(block?.max_step_attempts);
            return {
                ...block,
                id: block?.id || `block-${index}`,
                mode: isTest ? 'no_hints' : block.mode,
                max_step_attempts: Number.isInteger(stepAttemptLimit) &&
                    stepAttemptLimit >= 1 && stepAttemptLimit <= 5
                    ? stepAttemptLimit
                    : null
            };
        })
        : [];
    if (configuredBlocks) {
        if (!taskBlocks.length) {
            throw new Error('This task does not have any question blocks configured.');
        }
        taskBlocks.forEach((block, blockIndex) => {
            if (!block || !isSupportedTopic(block.topic)) {
                throw new Error('This task contains a block for an unsupported topic.');
            }
            if (!['scaffold', 'mastery', 'all_hints', 'no_hints'].includes(block.mode)) {
                throw new Error('This task contains a block with an unsupported practice mode.');
            }
            if (block.guidance_mode !== undefined &&
                !['walkthrough', 'fading', 'independent', 'error_blueprint'].includes(block.guidance_mode)) {
                throw new Error('This task contains a block with an unsupported blueprint guidance mode.');
            }
            const parsedCount = parseInt(block.count, 10);
            if (!Number.isInteger(parsedCount) || parsedCount < 1 || parsedCount > 50) {
                throw new Error('This task contains an invalid question count.');
            }
            const isGuidedIndependent = !isTest && (block.mode === 'scaffold' || block.mode === 'mastery');
            // Guided -> Independent starts with 1 guided warm-up problem; independent problems unlock dynamically once passed!
            const initialCount = isGuidedIndependent ? 1 : parsedCount;
            for (let index = 0; index < initialCount; index += 1) {
                const phase = isGuidedIndependent ? 'guided' : 'standard';
                const allowHints = isGuidedIndependent ? true : block.mode === 'all_hints';
                questionQueue.push({
                    topic: block.topic,
                    allow_hints: allowHints,
                    blockId: block.id,
                    blockIndex,
                    qInBlock: index,
                    mode: block.mode,
                    phase,
                    source_q: block.source_q,
                    step_label: block.step_label,
                    fallback_guided: block.fallback_guided,
                    reading_difficulty: block.reading_difficulty || 'standard',
                    guidance_mode: block.guidance_mode,
                    setup_help_mode: block.setup_help_mode || 'off',
                    test_submission_mode: block.test_submission_mode,
                    test_reveal_after_exhausted: Boolean(block.test_reveal_after_exhausted),
                    allow_frq_conclusion: Boolean(block.allow_frq_conclusion),
                    frq_retry_mode: block.frq_retry_mode || 'revision',
                    variation_mode: ['same_prompt_diff_numbers', 'same_prompt_same_numbers'].includes(block.variation_mode)
                        ? block.variation_mode
                        : 'random',
                    problem_seed: Number.isInteger(Number(block.problem_seed)) && Number(block.problem_seed) > 0
                        ? Number(block.problem_seed)
                        : null,
                    number_seed: Number.isInteger(Number(block.number_seed)) && Number(block.number_seed) > 0
                        ? Number(block.number_seed)
                        : null,
                    seedSlot: index
                });
            }
        });
    } else if (Array.isArray(task.config?.questions)) {
        const configuredQuestions = task.config.questions;
        if (!configuredQuestions.length) {
            throw new Error('This task does not have any questions configured.');
        }
        configuredQuestions.forEach(question => {
            if (!question || !isSupportedTopic(question.topic)) {
                throw new Error('This task contains a question for an unsupported topic.');
            }
            if (question.guidance_mode !== undefined &&
                !['walkthrough', 'fading', 'independent', 'error_blueprint'].includes(question.guidance_mode)) {
                throw new Error('This task contains a question with an unsupported blueprint guidance mode.');
            }
            questionQueue.push({
                topic: question.topic,
                reading_difficulty: question.reading_difficulty || 'standard',
                guidance_mode: question.guidance_mode,
                setup_help_mode: question.setup_help_mode || 'off',
                test_submission_mode: question.test_submission_mode,
                test_reveal_after_exhausted: Boolean(question.test_reveal_after_exhausted),
                qInBlock: question.qInBlock,
                allow_hints: typeof question.allow_hints === 'boolean'
                    ? question.allow_hints
                    : task.config?.allow_hints !== false && task.allow_hints !== false,
                allow_frq_conclusion: Boolean(question.allow_frq_conclusion),
                frq_retry_mode: question.frq_retry_mode || 'revision',
                variation_mode: ['same_prompt_diff_numbers', 'same_prompt_same_numbers'].includes(question.variation_mode)
                    ? question.variation_mode
                    : 'random',
                problem_seed: Number.isInteger(Number(question.problem_seed)) && Number(question.problem_seed) > 0
                    ? Number(question.problem_seed)
                    : null,
                number_seed: Number.isInteger(Number(question.number_seed)) && Number(question.number_seed) > 0
                    ? Number(question.number_seed)
                    : null,
                seedSlot: question.qInBlock ?? 0
            });
        });
    } else if (Array.isArray(task.config?.skills)) {
        task.config.skills.forEach(skill => {
            if (!skill || !isSupportedTopic(skill.topic)) return;
            const skillQuestionCount = parseInt(skill.count, 10);
            const count = Number.isFinite(skillQuestionCount) && skillQuestionCount > 0
                ? Math.min(skillQuestionCount, 50)
                : 1;
            for (let index = 0; index < count; index += 1) {
                questionQueue.push({
                    topic: skill.topic,
                    reading_difficulty: skill.reading_difficulty || 'standard',
                    allow_hints: typeof skill.hints === 'boolean'
                        ? skill.hints
                        : task.config?.allow_hints !== false && task.allow_hints !== false
                });
            }
        });
    }
    if (!questionQueue.length) {
        const fallbackCount = Number.isInteger(configuredCount) && configuredCount > 0 ? configuredCount : 5;
        const fallbackTopics = topics.length ? topics : [assignedTopic || 'random'];
        for (let index = 0; index < fallbackCount; index += 1) {
            questionQueue.push({
                topic: fallbackTopics[index % fallbackTopics.length],
                allow_hints: task.config?.allow_hints !== false && task.allow_hints !== false
            });
        }
    }
    const selectedTopic = questionQueue[0]?.topic || assignedTopic || topics[0] || 'random';
    const previousTaskState = activeTaskState;
    clearActiveSession();
    resetCurrentProblemState();
    activeTaskState = {
        active: true,
        problemContextVersion: TASK_PROBLEM_CONTEXT_VERSION,
        defaultNotation: task.default_notation,
        taskId: task.id || task.assessment_id,
        classId: task.class_id || null,
        taskTitle: task.title || 'Assigned Task',
        taskType,
        taskConfig: task.config || {},
        requiresAccessCode: Boolean(task.requires_access_code),
        tabSwitches: 0,
        tabSwitchLog: [],
        frqRetryMode: 'revision',
        correctionsScope: task.config?.corrections_scope || 'missed_steps',
        resetVersion: task.config?._submission_reset_version || null,
        allowHints: task.config?.allow_hints !== false && task.allow_hints !== false,
        assessmentHintsDisabled: task.config?.allow_hints === false || task.allow_hints === false,
        disableCoach: task.config?.disable_coach === true,
        allowFrqConclusion: false,
        totalQuestions: questionQueue.length,
        currentIndex: 1,
        correctCount: 0,
        earnedPoints: 0,
        liveScore: 0,
        responses: [],
        selectedTopic,
        topics: assignedTopic ? [assignedTopic] : topics,
        questionQueue,
        blocks: taskBlocks,
        blockStates: taskBlocks.map(block => {
            const isLegacyMastery = block.mode === 'mastery';
            const requiredSolo = Math.min(
                50,
                Math.max(1, parseInt(block.required_solo_solves ?? block.required_passes ?? block.required_clean_passes, 10) || (isLegacyMastery ? 2 : 1))
            );
            const rawMax = block.max_attempts;
            const parsedMax = rawMax === null || rawMax === undefined || rawMax === ''
                ? null
                : parseInt(rawMax, 10);
            const maxAttempts = Number.isInteger(parsedMax) && parsedMax >= 1 ? Math.min(100, parsedMax) : null;
            const rawSafety = block.safety_net_solo_attempts;
            const safetyNet = rawSafety === undefined
                ? (isLegacyMastery ? null : 2)
                : (rawSafety === null || rawSafety === '' ? null : Math.min(50, Math.max(1, parseInt(rawSafety, 10) || 2)));
            return {
                id: block.id,
                topic: block.topic,
                mode: block.mode,
                phase: block.mode === 'no_hints' ? 'independent' : 'guided',
                firstGuidedPassed: false,
                guidedPassed: false,
                cleanPassesCount: 0,
                requiredSoloSolves: requiredSolo,
                requiredPasses: requiredSolo,
                guidedCreditMode: block.guided_credit_mode || (isLegacyMastery ? 'equal_share' : 'percent'),
                guidedCreditPct: Number.isFinite(Number(block.guided_credit_pct)) ? Number(block.guided_credit_pct) : 50,
                onSoloMiss: block.on_solo_miss || (isLegacyMastery ? 'student_choice' : 'auto_hints'),
                safetyNetSoloAttempts: safetyNet,
                soloAttemptsCount: 0,
                attemptsCount: 0,
                maxAttempts,
                maxAttemptsReached: false,
                shieldActive: false,
                remediationStepTopic: null,
                consecutiveStepMisses: {},
                optionalMissedStepTopic: null,
                count: Math.max(1, parseInt(block.count, 10) || 1),
                generatedSlotCount: Math.max(1, parseInt(block.count, 10) || 1),
                correctCount: 0,
                earnedPoints: 0,
                completedCount: 0,
                completed: false,
                cachedProblem: null,
                cachedInputs: null
            };
        }),
        currentBlockIndex: 0,
        currentBlockIdx: 0,
        currentBlock: null,
        currentBlockId: null,
        blockMode: null,
        masteryAttempts: 0,
        maxMasteryAttempts: null,
        currentPhase: 'guided',
        blockProgress: { qInBlock: 0, phase: 'hint_on', failedUnassisted: false },
        previousTopic: state.selectedTopic,
        classToolPolicy: task.tool_policy || {},
        assignmentDefaults: task.config?.assignment_defaults || null,
        isSubmitting: false,
        submitted: false,
        isPreview: task.status === 'preview'
    };
    activeTaskState.questionsState = new Array(activeTaskState.totalQuestions).fill(null);
    activeTaskState.masteryAttemptsByBlock = {};
    activeTaskState.teacher_revision = 0;
    activeTaskState.teacher_question_overrides = {};
    activeTaskState.locked_problems = {};
    testDraftSyncStatus = 'local';
    try {
        if (task.status !== 'submitted' && task.status !== 'completed') {
            const key = incompleteTestStorageKey(activeTaskState);
            let localDraft = null;
            const stored = localStorage.getItem(key);
            if (stored) {
                const parsed = JSON.parse(stored);
                if (parsed && (parsed.resetVersion || null) !== activeTaskState.resetVersion) {
                    localStorage.removeItem(key);
                } else if (isValidSavedTestDraft(parsed, activeTaskState)) {
                    localDraft = parsed;
                } else {
                    localStorage.removeItem(key);
                    console.warn('Discarded invalid local incomplete task draft.');
                }
            }
            let serverDraft = null;
            if (!activeTaskState.isPreview && currentSession?.access_token) {
                const serverResult = await fetchServerTestDraft(activeTaskState.taskId);
                if (serverResult.serverAvailable) testDraftSyncStatus = 'cloud';
                if (serverResult.draft?.state) {
                    const candidate = {
                        ...serverResult.draft.state,
                        draftUpdatedAt: serverResult.draft.updated_at || serverResult.draft.state.draftUpdatedAt || null
                    };
                    if ((candidate.resetVersion || null) === activeTaskState.resetVersion &&
                        isValidSavedTestDraft(candidate, activeTaskState)) {
                        serverDraft = candidate;
                    }
                }
            }
            const chosen = pickNewerTestDraft(localDraft, serverDraft);
            if (chosen) {
                activeTaskState = {
                    ...chosen,
                    active: true,
                    taskType: taskType,
                    isSubmitting: false,
                    isVerifying: false,
                    examCompleted: false,
                    defaultNotation: task.default_notation,
                    classId: task.class_id || null,
                    isPreview: task.status === 'preview',
                    teacher_revision: Number(chosen.teacher_revision || 0),
                    teacher_question_overrides: chosen.teacher_question_overrides || {},
                    locked_problems: chosen.locked_problems || {}
                };
            }
            if (isTest && !activeTaskState.isPreview && currentSession?.access_token) {
                const lockedResult = await lockAssessmentQuestionsOnServer(activeTaskState.taskId, activeTaskState);
                if (lockedResult?.serverAvailable) testDraftSyncStatus = 'cloud';
                if (lockedResult?.lockedProblems) {
                    applyLockedProblemsToTaskState(activeTaskState, lockedResult.lockedProblems);
                    if (Number.isFinite(lockedResult.teacherRevision)) {
                        activeTaskState.teacher_revision = Math.max(
                            Number(activeTaskState.teacher_revision || 0),
                            lockedResult.teacherRevision
                        );
                    }
                    if (lockedResult.teacherQuestionOverrides) {
                        activeTaskState.teacher_question_overrides = lockedResult.teacherQuestionOverrides;
                    }
                    saveTestDraftLocally();
                }
                if (typeof syncAssessmentTimer === 'function') {
                    syncAssessmentTimer(lockedResult?.timer || null);
                }
            } else if (typeof stopAssessmentTimer === 'function') {
                stopAssessmentTimer(true);
            }
        }
    } catch (error) {
        if (isTest) {
            activeTaskState = previousTaskState;
            console.error('Could not read incomplete assessment:', error);
            if (error?.isAssessmentAccessError || /submitted|locked|reset|access/i.test(String(error?.message || ''))) {
                throw error;
            }
            throw new Error('The saved assessment progress could not be read. Contact your teacher before continuing.');
        }
        console.warn('Could not restore saved assignment draft; starting fresh:', error);
    }
    if (!Number.isFinite(activeTaskState.earnedPoints)) {
        activeTaskState.earnedPoints = activeTaskState.responses.reduce(
            (total, response) => total + (Number.isFinite(response.score)
                ? response.score
                : response.correct ? 1 : 0),
            0
        );
    }
    const effectiveToolPolicy = mergeStudentToolPermissions(
        task.config?.tool_policy || null,
        task.tool_policy || null
    );
    if (isTest && task.config?.tool_policy?.allow_tutor !== true) {
        effectiveToolPolicy.allow_tutor = false;
    }
    activeTaskState.allowTutor = effectiveToolPolicy.allow_tutor;
    activeTaskState.toolPolicy = effectiveToolPolicy;
    applyStudentToolPermissions(effectiveToolPolicy);
    applyTestPromptCopyPolicy(activeTaskState.taskConfig);
    updateTaskRunnerUI();

    document.getElementById('task-completion-modal').style.display = 'none';
    document.getElementById('completion-subtitle').textContent = activeTaskState.isPreview
        ? 'Preview complete. No student submission was recorded.'
        : 'Here is how you performed:';
    if (typeof switchStudentTab === 'function') switchStudentTab('practice', false, false);
    const navBar = document.getElementById('task-nav-bar');
    if (navBar) navBar.style.display = 'flex';
    renderTaskNavigationChips();
    await loadTaskQuestion(activeTaskState.currentIndex);
    if (!activeTaskState.isPreview) {
        if (!isTest) saveTestDraftToServer();
        startAssessmentUpdatePolling();
    }
}
window.startStudentTask = startStudentTask;

function launchTask(assignedTaskId) {
    window.location.search = `?task_id=${encodeURIComponent(assignedTaskId)}`;
}
window.launchTask = launchTask;

let testDraftSaveTimer = null;
let testDraftSyncStatus = 'local';
let isSavingTestDraft = false;
let pendingTestDraftSave = false;

function updateTestDraftSyncBadge() {
    const badge = document.getElementById('test-draft-sync-badge');
    if (!badge || !activeTaskState.active || !activeTaskState.taskId) return;
    badge.textContent = activeTaskState.isPreview
        ? 'Preview mode — progress is not saved.'
        : testDraftSyncStatus === 'cloud'
            ? '☁️ Progress auto-saved (resumable on any device).'
            : testDraftSyncStatus === 'saving'
                ? '☁️ Saving progress…'
                : '💾 Progress saved in this browser on this device.';
}

function isValidSavedTestDraft(saved, expectedTaskState) {
    if (!saved || saved.taskType !== expectedTaskState.taskType || String(saved.taskId) !== String(expectedTaskState.taskId) ||
        !Array.isArray(saved.questionQueue) || !Array.isArray(saved.questionsState) ||
        !Array.isArray(saved.responses) || !Array.isArray(saved.blocks) || !Array.isArray(saved.blockStates) ||
        !Number.isInteger(saved.currentIndex) || saved.currentIndex < 1 || saved.currentIndex > saved.questionQueue.length) {
        return false;
    }
    return saved.problemContextVersion === TASK_PROBLEM_CONTEXT_VERSION
        && saved.questionsState.every((question, index) =>
            isSavedTaskQuestionStateValid(question, saved, index + 1))
        && saved.blockStates.every((blockState, blockIndex) =>
            !blockState?.cachedProblem || (
                blockState.cachedProblemContext?.blockIndex === blockIndex
                && isTaskProblemContextValid(
                    blockState.cachedProblem,
                    blockState.cachedProblemContext,
                    saved,
                    blockState.cachedProblemContext?.questionIndex
                )
            ));
}

function applyLockedProblemsToTaskState(taskState, lockedProblems) {
    if (!taskState || !lockedProblems || typeof lockedProblems !== 'object') return;
    if (!Array.isArray(taskState.questionsState)) {
        taskState.questionsState = new Array(taskState.totalQuestions || 0).fill(null);
    }
    taskState.locked_problems = {
        ...(taskState.locked_problems || {}),
        ...lockedProblems
    };
    Object.entries(lockedProblems).forEach(([key, entry]) => {
        const idx = parseInt(key, 10) - 1;
        if (!Number.isInteger(idx) || idx < 0 || idx >= taskState.questionsState.length) return;
        if (!entry?.problem) return;
        const expectedContext = entry.problemContext || getTaskProblemContext(taskState, idx + 1);
        const existing = taskState.questionsState[idx];
        if (existing && typeof existing === 'object') {
            existing.problem = entry.problem;
            if (expectedContext) existing.problemContext = expectedContext;
        } else {
            taskState.questionsState[idx] = {
                problem: entry.problem,
                problemContext: expectedContext,
                attempted: false,
                completed: false,
                correct: null,
                stageInputs: [],
                stepAttemptStates: [],
                stageStates: []
            };
        }
    });
}

function pickNewerTestDraft(localDraft, serverDraft) {
    if (!localDraft) return serverDraft || null;
    if (!serverDraft) return localDraft;
    const localRev = Number(localDraft.teacher_revision || 0);
    const serverRev = Number(serverDraft.teacher_revision || 0);
    if (serverRev > localRev) return serverDraft;
    const localTime = Date.parse(localDraft.draftUpdatedAt || '') || 0;
    const serverTime = Date.parse(serverDraft.draftUpdatedAt || '') || 0;
    if (serverTime >= localTime) return serverDraft;
    const merged = {
        ...localDraft,
        teacher_revision: Math.max(localRev, serverRev),
        teacher_question_overrides: serverDraft.teacher_question_overrides || localDraft.teacher_question_overrides || {},
        locked_problems: {
            ...(localDraft.locked_problems || {}),
            ...(serverDraft.locked_problems || {})
        },
        questionsState: Array.isArray(localDraft.questionsState) ? localDraft.questionsState.map(q => (q ? { ...q } : q)) : []
    };
    if ((localDraft.taskType || serverDraft.taskType || 'test') === 'test' && serverDraft.locked_problems) {
        applyLockedProblemsToTaskState(merged, serverDraft.locked_problems);
    }
    return merged;
}

function incompleteTestStorageKey(taskState) {
    if (!currentUser?.id || !taskState.taskId) {
        throw new Error('A signed-in user and task ID are required to save progress.');
    }
    return `qederam_incomplete_test:${encodeURIComponent(currentUser.id)}:${encodeURIComponent(taskState.taskId)}:${taskState.isPreview ? 'preview' : 'student'}`;
}

async function fetchServerTestDraft(assessmentId) {
    if (!currentSession?.access_token || !assessmentId) {
        return { draft: null, serverAvailable: false };
    }
    try {
        const response = await fetch(`/api/student/assessments/${encodeURIComponent(assessmentId)}/draft`, {
            headers: {
                Authorization: `Bearer ${currentSession.access_token}`,
                'X-Exam-Launch-Token': (typeof window !== 'undefined' && window._activeExamLaunchTokens?.[String(assessmentId)]) || ''
            }
        });
        if (response.status === 403 || response.status === 409) {
            const errBody = await response.json().catch(() => ({}));
            const accessErr = new Error(errBody.detail || `Assessment access denied (${response.status}).`);
            accessErr.isAssessmentAccessError = true;
            throw accessErr;
        }
        if (!response.ok) return { draft: null, serverAvailable: false };
        const result = await response.json();
        return {
            draft: result.draft || null,
            timer: result.timer || null,
            serverAvailable: result.server_drafts_available !== false
        };
    } catch (error) {
        if (error?.isAssessmentAccessError) throw error;
        console.warn('Could not fetch server assessment draft:', error);
        return { draft: null, timer: null, serverAvailable: false };
    }
}

async function lockAssessmentQuestionsOnServer(assessmentId, initialState) {
    if (!currentSession?.access_token || !assessmentId) {
        return { lockedProblems: null, timer: null, serverAvailable: false };
    }
    try {
        const response = await fetch(`/api/student/assessments/${encodeURIComponent(assessmentId)}/lock-questions`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                Authorization: `Bearer ${currentSession.access_token}`,
                'X-Exam-Launch-Token': (typeof window !== 'undefined' && window._activeExamLaunchTokens?.[String(assessmentId)]) || ''
            },
            body: JSON.stringify({
                reset_version: initialState?.resetVersion ?? null,
                initial_state: initialState || null
            })
        });
        if (response.status === 403 || response.status === 409) {
            const errBody = await response.json().catch(() => ({}));
            const accessErr = new Error(errBody.detail || `Assessment access denied (${response.status}).`);
            accessErr.isAssessmentAccessError = true;
            throw accessErr;
        }
        if (!response.ok) return { lockedProblems: null, timer: null, serverAvailable: false };
        const result = await response.json();
        return {
            draft: result.draft || null,
            lockedProblems: result.locked_problems || null,
            teacherRevision: Number(result.teacher_revision || 0),
            teacherQuestionOverrides: result.teacher_question_overrides || {},
            timer: result.timer || null,
            serverAvailable: result.server_drafts_available !== false
        };
    } catch (error) {
        if (error?.isAssessmentAccessError) throw error;
        console.warn('Could not lock assessment questions on server:', error);
        return { lockedProblems: null, timer: null, serverAvailable: false };
    }
}

async function applyTeacherAssessmentUpdate(serverDraftRow, timerInfo = null) {
    if (!serverDraftRow?.state || !supportsLiveTaskDraft()) return false;
    captureTaskQuestionState();
    const prevQuestions = Array.isArray(activeTaskState.questionsState)
        ? activeTaskState.questionsState.slice()
        : [];
    const prevOverrides = activeTaskState.teacher_question_overrides || {};
    const serverState = serverDraftRow.state;
    const nextOverrides = serverState.teacher_question_overrides || {};
    const keepIndex = Math.min(
        Math.max(1, activeTaskState.currentIndex || 1),
        serverState.totalQuestions || activeTaskState.totalQuestions || 1
    );
    const currentTaskType = activeTaskState.taskType;
    const prevTabLog = Array.isArray(activeTaskState.tabSwitchLog) ? activeTaskState.tabSwitchLog : [];
    const serverTabLog = Array.isArray(serverState.tabSwitchLog) ? serverState.tabSwitchLog : [];
    const mergedTabLog = [];
    const seenTabTs = new Set();
    [...serverTabLog, ...prevTabLog].forEach(ts => {
        if (typeof ts === 'string' && ts && !seenTabTs.has(ts)) {
            seenTabTs.add(ts);
            mergedTabLog.push(ts);
        }
    });
    const cappedTabLog = mergedTabLog.length > 100 ? mergedTabLog.slice(-100) : mergedTabLog;
    const mergedTabSwitches = Math.max(
        Number(activeTaskState.tabSwitches || 0),
        Number(serverState.tabSwitches || 0),
        cappedTabLog.length
    );
    activeTaskState = {
        ...activeTaskState,
        ...serverState,
        active: true,
        taskType: currentTaskType,
        currentIndex: keepIndex,
        tabSwitches: mergedTabSwitches,
        tabSwitchLog: cappedTabLog,
        isSubmitting: false,
        isVerifying: false,
        examCompleted: false,
        isPreview: activeTaskState.isPreview,
        defaultNotation: activeTaskState.defaultNotation,
        toolPolicy: activeTaskState.toolPolicy,
        allowTutor: activeTaskState.allowTutor,
        draftUpdatedAt: serverDraftRow.updated_at || serverState.draftUpdatedAt || new Date().toISOString()
    };
    if (Array.isArray(activeTaskState.questionsState) && prevQuestions.length) {
        prevQuestions.forEach((prevQ, idx) => {
            const qKey = String(idx + 1);
            const nextQ = activeTaskState.questionsState[idx];
            if (!prevQ || !nextQ || nextQ.completed || nextQ.teacherOverride) return;
            const prevOv = prevOverrides[qKey] || {};
            const nextOv = nextOverrides[qKey] || {};
            if (
                Number(nextOv.reset_count || 0) > Number(prevOv.reset_count || 0) ||
                Number(nextOv.extra_attempts || 0) > Number(prevOv.extra_attempts || 0) ||
                nextOv.last_action === 'override_step'
            ) {
                return;
            }
            if ((prevQ.problem?.prompt || '') !== (nextQ.problem?.prompt || '')) return;
            const hasLocalWork = Boolean(
                String(prevQ.answer || '').trim() ||
                String(prevQ.frqResponseText || '').trim() ||
                (Array.isArray(prevQ.stageStates) && prevQ.stageStates.some(s =>
                    Array.isArray(s?.values) && s.values.some(v => String(v ?? '').trim() !== '')
                ))
            );
            const hasServerWork = Boolean(
                String(nextQ.answer || '').trim() ||
                String(nextQ.frqResponseText || '').trim() ||
                (Array.isArray(nextQ.stageStates) && nextQ.stageStates.some(s =>
                    Array.isArray(s?.values) && s.values.some(v => String(v ?? '').trim() !== '')
                ))
            );
            if (hasLocalWork && !hasServerWork) {
                nextQ.answer = prevQ.answer;
                nextQ.frqResponseText = prevQ.frqResponseText;
                nextQ.stageInputs = Array.isArray(prevQ.stageInputs) ? prevQ.stageInputs.slice() : nextQ.stageInputs;
                if (Array.isArray(prevQ.stageStates) && prevQ.stageStates.length) {
                    nextQ.stageStates = prevQ.stageStates.map(s => (s ? { ...s } : s));
                }
            }
        });
    }
    if (activeTaskState.locked_problems) {
        applyLockedProblemsToTaskState(activeTaskState, activeTaskState.locked_problems);
    }
    if (timerInfo && typeof syncAssessmentTimer === 'function') {
        syncAssessmentTimer(timerInfo);
    }
    saveTestDraftLocally();
    testDraftSyncStatus = 'cloud';
    await loadTaskQuestion(activeTaskState.currentIndex);
    const feedback = document.getElementById('feedback-banner');
    if (feedback) {
        feedback.style.display = 'block';
        feedback.className = 'banner';
        const kindLabel = currentTaskType === 'test' ? 'assessment' : 'assignment';
        feedback.textContent = `Your teacher updated this ${kindLabel} (question reset, extra attempt, or extra time). Your view has been refreshed.`;
    }
    persistActiveSession();
    return true;
}

async function syncServerAssessmentDraft(manual = false) {
    if (!supportsLiveTaskDraft() || activeTaskState.isPreview) {
        return false;
    }
    if (!currentSession?.access_token) return false;
    const syncBtn = document.getElementById('btn-sync-teacher-updates');
    if (manual && syncBtn) {
        syncBtn.disabled = true;
        syncBtn.textContent = '↻ Checking…';
    }
    try {
        const result = await fetchServerTestDraft(activeTaskState.taskId);
        if (result.serverAvailable) {
            testDraftSyncStatus = 'cloud';
            updateTestDraftSyncBadge();
        }
        if (result.timer && typeof syncAssessmentTimer === 'function') {
            syncAssessmentTimer(result.timer);
        }
        const serverState = result.draft?.state;
        const serverRev = Number(serverState?.teacher_revision || 0);
        const localRev = Number(activeTaskState.teacher_revision || 0);
        if (serverState && serverRev > localRev) {
            await applyTeacherAssessmentUpdate(result.draft, result.timer);
            return true;
        }
        if (manual && syncBtn) {
            syncBtn.textContent = '✓ Up to date';
            setTimeout(() => {
                const btn = document.getElementById('btn-sync-teacher-updates');
                if (btn) btn.textContent = '↻ Check updates';
            }, 1500);
        }
        return false;
    } catch (error) {
        if (
            activeTaskState.active &&
            activeTaskState.taskType === 'test' &&
            activeTaskState.requiresAccessCode === true &&
            !activeTaskState.examCompleted &&
            /another tab|password/i.test(String(error?.message || ''))
        ) {
            openTestPinModal({ assessment_id: activeTaskState.taskId, type: 'test' }, null, false, { lockScreen: true });
            return false;
        }
        console.warn('Could not sync server assessment draft:', error);
        return false;
    } finally {
        if (manual && syncBtn) syncBtn.disabled = false;
    }
}
window.syncServerAssessmentDraft = syncServerAssessmentDraft;

let assessmentUpdatePollTimer = null;
const ASSESSMENT_POLL_INTERVAL_MS = 15000;
let assessmentCountdownInterval = null;
let assessmentTimerState = null;

function formatAssessmentCountdown(totalSeconds) {
    const secs = Math.max(0, Math.floor(Number(totalSeconds) || 0));
    const hours = Math.floor(secs / 3600);
    const mins = Math.floor((secs % 3600) / 60);
    const rem = secs % 60;
    const pad = n => String(n).padStart(2, '0');
    return hours > 0 ? `${hours}:${pad(mins)}:${pad(rem)}` : `${mins}:${pad(rem)}`;
}

function stopAssessmentTimer(hidePill = true) {
    if (assessmentCountdownInterval) {
        clearInterval(assessmentCountdownInterval);
        assessmentCountdownInterval = null;
    }
    assessmentTimerState = null;
    if (hidePill) {
        const pill = document.getElementById('assessment-timer-pill');
        if (pill) {
            pill.hidden = true;
            pill.textContent = '';
            pill.className = 'assessment-timer-pill';
        }
    }
}

function renderAssessmentTimerTick() {
    const pill = document.getElementById('assessment-timer-pill');
    if (!assessmentTimerState || !supportsLiveTaskDraft() || activeTaskState.taskType !== 'test' || activeTaskState.isPreview) {
        stopAssessmentTimer(true);
        return;
    }
    const remainingSec = Math.max(0, Math.ceil((assessmentTimerState.expiresAtMs - Date.now()) / 1000));
    if (pill) {
        pill.hidden = false;
        const extraLabel = assessmentTimerState.extraTimeMinutes > 0
            ? ` (+${assessmentTimerState.extraTimeMinutes}m)`
            : '';
        pill.textContent = remainingSec > 0
            ? `⏱ ${formatAssessmentCountdown(remainingSec)}${extraLabel}`
            : '⏱ 0:00 · Time up';
        pill.title = assessmentTimerState.extraTimeMinutes > 0
            ? `Timed Assessment (${assessmentTimerState.timeLimitMinutes} min + ${assessmentTimerState.extraTimeMinutes} min extra time)`
            : `Timed Assessment (${assessmentTimerState.timeLimitMinutes} min limit)`;
        pill.className = remainingSec <= 60
            ? 'assessment-timer-pill timer-critical'
            : remainingSec <= 300
                ? 'assessment-timer-pill timer-warning'
                : 'assessment-timer-pill';
    }
    if (remainingSec <= 0 && !assessmentTimerState.autoSubmitting) {
        assessmentTimerState.autoSubmitting = true;
        if (assessmentCountdownInterval) {
            clearInterval(assessmentCountdownInterval);
            assessmentCountdownInterval = null;
        }
        const feedback = document.getElementById('feedback-banner');
        if (feedback) {
            feedback.style.display = 'block';
            feedback.className = 'banner incorrect';
            feedback.textContent = 'Time is up — automatically submitting your assessment...';
        }
        if (!activeTaskState.isSubmitting && !activeTaskState.submitted) {
            completeStudentTask();
        }
    }
}

function syncAssessmentTimer(timerInfo) {
    if (!timerInfo || !supportsLiveTaskDraft() || activeTaskState.taskType !== 'test' || activeTaskState.isPreview) {
        stopAssessmentTimer(true);
        return;
    }
    const remainingSec = Math.max(0, Number(timerInfo.remaining_seconds || 0));
    const expiresAtMs = Date.now() + remainingSec * 1000;
    const prevAuto = Boolean(assessmentTimerState?.autoSubmitting);
    assessmentTimerState = {
        expiresAtMs,
        timeLimitMinutes: Number(timerInfo.time_limit_minutes || 0),
        extraTimeMinutes: Number(timerInfo.extra_time_minutes || 0),
        autoSubmitting: remainingSec > 0 ? false : prevAuto,
    };
    if (!assessmentCountdownInterval && remainingSec > 0) {
        assessmentCountdownInterval = setInterval(renderAssessmentTimerTick, 1000);
    }
    renderAssessmentTimerTick();
}

function stopAssessmentUpdatePolling() {
    if (assessmentUpdatePollTimer) {
        clearInterval(assessmentUpdatePollTimer);
        assessmentUpdatePollTimer = null;
    }
}

function startAssessmentUpdatePolling() {
    stopAssessmentUpdatePolling();
    if (!supportsLiveTaskDraft() || activeTaskState.isPreview) {
        return;
    }
    assessmentUpdatePollTimer = setInterval(() => {
        if (document.visibilityState !== 'visible') return;
        if (!supportsLiveTaskDraft() || activeTaskState.isPreview) {
            stopAssessmentUpdatePolling();
            return;
        }
        if (activeTaskState.isSubmitting || activeTaskState.isVerifying || activeTaskState.isLoadingQuestion) return;
        syncServerAssessmentDraft(false);
    }, ASSESSMENT_POLL_INTERVAL_MS);
}

function getIncompleteAssessmentQuestions(taskState = activeTaskState) {
    const total = Number(taskState?.totalQuestions || taskState?.questionQueue?.length || 0);
    const qStates = Array.isArray(taskState?.questionsState) ? taskState.questionsState : [];
    const unanswered = [];
    const inProgress = [];
    let completedCount = 0;
    for (let i = 0; i < total; i += 1) {
        const q = qStates[i];
        if (q?.completed) {
            completedCount += 1;
        } else if (q?.attempted) {
            inProgress.push(i + 1);
        } else {
            unanswered.push(i + 1);
        }
    }
    return { total, completedCount, unanswered, inProgress };
}

function openAssessmentSubmitConfirmModal() {
    if (!activeTaskState.active || activeTaskState.isSubmitting || activeTaskState.submitted) return;
    captureTaskQuestionState();
    const modal = document.getElementById('assessment-submit-confirm-modal');
    if (!modal) {
        completeStudentTask();
        return;
    }
    const status = getIncompleteAssessmentQuestions(activeTaskState);
    const summaryEl = document.getElementById('submit-confirm-summary');
    const warningBox = document.getElementById('submit-confirm-warning');
    const warningText = document.getElementById('submit-confirm-warning-text');
    const chipsContainer = document.getElementById('submit-confirm-jump-chips');
    const confirmBtn = document.getElementById('btn-confirm-assessment-submit');

    if (summaryEl) {
        summaryEl.textContent = `You have completed ${status.completedCount} of ${status.total} question${status.total === 1 ? '' : 's'}.`;
    }
    const incompleteAll = [...status.inProgress, ...status.unanswered].sort((a, b) => a - b);
    if (incompleteAll.length > 0) {
        const parts = [];
        if (status.unanswered.length) {
            parts.push(`${status.unanswered.length} unanswered (${status.unanswered.map(n => `Q${n}`).join(', ')})`);
        }
        if (status.inProgress.length) {
            parts.push(`${status.inProgress.length} still in progress (${status.inProgress.map(n => `Q${n}`).join(', ')})`);
        }
        if (warningText) {
            warningText.textContent = `Warning: You still have ${parts.join(' and ')}. Unfinished questions will be scored as incomplete.`;
        }
        if (chipsContainer) {
            chipsContainer.replaceChildren();
            incompleteAll.forEach(qNum => {
                const chip = document.createElement('button');
                chip.type = 'button';
                chip.className = 'btn-secondary';
                chip.style.cssText = 'font-size: 0.78rem; padding: 3px 9px;';
                chip.textContent = `Go to Q${qNum}`;
                chip.addEventListener('click', () => {
                    closeAssessmentSubmitConfirmModal();
                    if (
                        activeTaskState.blocks.length &&
                        !(typeof usesPerQuestionTaskNavigation === 'function' && usesPerQuestionTaskNavigation())
                    ) {
                        const targetBlockIdx = activeTaskState.questionQueue[qNum - 1]?.blockIndex;
                        if (Number.isInteger(targetBlockIdx)) {
                            jumpToTaskQuestion(targetBlockIdx);
                            return;
                        }
                    }
                    jumpToTaskQuestion(qNum);
                });
                chipsContainer.appendChild(chip);
            });
        }
        if (warningBox) warningBox.style.display = 'block';
        if (confirmBtn) confirmBtn.textContent = 'Submit Assessment Anyway';
    } else {
        if (warningBox) warningBox.style.display = 'none';
        if (confirmBtn) confirmBtn.textContent = 'Confirm & Submit Assessment';
    }
    modal.style.display = 'flex';
}
window.openAssessmentSubmitConfirmModal = openAssessmentSubmitConfirmModal;

function closeAssessmentSubmitConfirmModal() {
    const modal = document.getElementById('assessment-submit-confirm-modal');
    if (modal) modal.style.display = 'none';
}
window.closeAssessmentSubmitConfirmModal = closeAssessmentSubmitConfirmModal;

async function confirmAssessmentSubmit() {
    closeAssessmentSubmitConfirmModal();
    await completeStudentTask();
}
window.confirmAssessmentSubmit = confirmAssessmentSubmit;

function saveTestDraftLocally() {
    if (!supportsLiveTaskDraft()) return false;
    activeTaskState.draftUpdatedAt = new Date().toISOString();
    try {
        localStorage.setItem(incompleteTestStorageKey(activeTaskState), JSON.stringify(activeTaskState));
        return true;
    } catch (error) {
        console.warn('Could not save task draft locally:', error);
        return false;
    }
}

async function saveTestDraftToServer() {
    if (!supportsLiveTaskDraft()) return false;
    captureTaskQuestionState();
    saveTestDraftLocally();
    if (activeTaskState.isPreview || !currentSession?.access_token) return false;
    if (isSavingTestDraft) {
        pendingTestDraftSave = true;
        return false;
    }
    isSavingTestDraft = true;
    testDraftSyncStatus = 'saving';
    updateTestDraftSyncBadge();
    try {
        const response = await fetch(`/api/student/assessments/${encodeURIComponent(activeTaskState.taskId)}/draft`, {
            method: 'PUT',
            headers: {
                'Content-Type': 'application/json',
                Authorization: `Bearer ${currentSession.access_token}`,
                'X-Exam-Launch-Token': (typeof window !== 'undefined' && window._activeExamLaunchTokens?.[String(activeTaskState.taskId)]) || ''
            },
            body: JSON.stringify({
                state: activeTaskState,
                reset_version: activeTaskState.resetVersion
            })
        });
        if (response.status === 409) {
            try {
                const conflict = await response.json();
                if (conflict?.code === 'teacher_updated' && conflict.draft?.state) {
                    await applyTeacherAssessmentUpdate(conflict.draft, conflict.timer || null);
                    return true;
                }
                if (
                    activeTaskState.active &&
                    activeTaskState.taskType === 'test' &&
                    activeTaskState.requiresAccessCode === true &&
                    !activeTaskState.examCompleted &&
                    /another tab|password/i.test(String(conflict?.detail || ''))
                ) {
                    openTestPinModal({ assessment_id: activeTaskState.taskId, type: 'test' }, null, false, { lockScreen: true });
                }
            } catch (_ignore) {}
            testDraftSyncStatus = 'local';
            updateTestDraftSyncBadge();
            return false;
        }
        if (!response.ok) {
            testDraftSyncStatus = 'local';
            updateTestDraftSyncBadge();
            return false;
        }
        const result = await response.json();
        if (Number.isFinite(result.teacher_revision)) {
            activeTaskState.teacher_revision = result.teacher_revision;
        }
        if (result.timer && typeof syncAssessmentTimer === 'function') {
            syncAssessmentTimer(result.timer);
        }
        if (result.updated_at) {
            activeTaskState.draftUpdatedAt = result.updated_at;
            try {
                localStorage.setItem(incompleteTestStorageKey(activeTaskState), JSON.stringify(activeTaskState));
            } catch (_ignore) {}
        }
        testDraftSyncStatus = result.server_drafts_available !== false ? 'cloud' : 'local';
        updateTestDraftSyncBadge();
        return testDraftSyncStatus === 'cloud';
    } catch (error) {
        console.warn('Could not sync task draft to server:', error);
        testDraftSyncStatus = 'local';
        updateTestDraftSyncBadge();
        return false;
    } finally {
        isSavingTestDraft = false;
        if (pendingTestDraftSave) {
            pendingTestDraftSave = false;
            setTimeout(() => { saveTestDraftToServer(); }, 0);
        }
    }
}

function queueSaveTestDraft() {
    if (!supportsLiveTaskDraft()) return;
    captureTaskQuestionState();
    saveTestDraftLocally();
    if (testDraftSaveTimer) clearTimeout(testDraftSaveTimer);
    testDraftSaveTimer = setTimeout(() => {
        testDraftSaveTimer = null;
        saveTestDraftToServer();
    }, 600);
}

async function deleteServerTestDraft(assessmentId) {
    if (!currentSession?.access_token || !assessmentId) return;
    try {
        await fetch(`/api/student/assessments/${encodeURIComponent(assessmentId)}/draft`, {
            method: 'DELETE',
            headers: { Authorization: `Bearer ${currentSession.access_token}` }
        });
    } catch (error) {
        console.warn('Could not delete server task draft:', error);
    }
}

async function exitActiveTask() {
    if (!activeTaskState.active || activeTaskState.isSubmitting || activeTaskState.isVerifying) return;
    if (activeTaskState.isLoadingQuestion) {
        window.showToast?.('Please wait for the question to finish loading before exiting.', { type: 'warning' });
        return;
    }
    const isTest = activeTaskState.taskType === 'test' && !activeTaskState.examCompleted;
    const message = isTest
        ? 'Are you sure you want to exit this assessment? Your progress will be saved so you can resume later.'
        : 'Exit this assignment and return to your task list? Your progress will be saved so you can resume later.';
    if (!(await window.showConfirm(message, { title: isTest ? 'Exit Assessment?' : 'Exit Assignment?', confirmText: 'Exit' }))) return;
    if (supportsLiveTaskDraft()) {
        if (testDraftSaveTimer) {
            clearTimeout(testDraftSaveTimer);
            testDraftSaveTimer = null;
        }
        try {
            captureTaskQuestionState();
            const savedLocal = saveTestDraftLocally();
            const savedCloud = await saveTestDraftToServer();
            if (isTest && !savedLocal && !savedCloud && !activeTaskState.isPreview) {
                window.showToast?.('Could not save your assessment progress. You are still in Assessment Mode.', { type: 'error' });
                return;
            }
        } catch (error) {
            console.error('Could not save incomplete task:', error);
            if (isTest) {
                window.showToast?.('Could not save your assessment progress. You are still in Assessment Mode.', { type: 'error' });
                return;
            }
        }
    }
    stopAssessmentUpdatePolling();
    stopAssessmentTimer(true);
    clearActiveSession();
    const previousTopic = activeTaskState.previousTopic;
    resetCurrentProblemState();
    activeTaskState = {
        active: false,
        taskId: null,
        taskTitle: '',
        taskType: null,
        totalQuestions: 5,
        currentIndex: 1,
        correctCount: 0,
        earnedPoints: 0,
        responses: [],
        selectedTopic: '',
        topics: [],
        questionQueue: [],
        blocks: [],
        blockStates: [],
        currentBlockIndex: 0,
        currentBlockIdx: 0,
        currentBlock: null,
        currentBlockId: null,
        blockMode: null,
        masteryAttempts: 0,
        maxMasteryAttempts: 4,
        currentPhase: 'guided',
        questionsState: [],
        masteryAttemptsByBlock: {},
        blockProgress: { qInBlock: 0, phase: 'hint_on', failedUnassisted: false },
        previousTopic: 'random',
        isSubmitting: false,
        submitted: false,
        isPreview: false
    };
    state.selectedTopic = previousTopic || 'random';
    applyStudentToolPermissions();
    applyTestPromptCopyPolicy(null);
    updateCurrentTopicName();
    saveState();
    window.dispatchEvent(new Event('lsrl-notation-change'));
    const nextBtn = document.getElementById('next-btn');
    nextBtn.innerText = 'Next Problem →';
    nextBtn.onclick = loadProblem;
    updateTaskRunnerUI();
    renderTaskNavigationChips();
    document.getElementById('task-completion-modal').style.display = 'none';
    closeAssessmentSubmitConfirmModal();
    stopAssessmentUpdatePolling();
    removeTaskIdFromUrl();
    switchPracticeView('tasks', false, false);
}
window.exitActiveTask = exitActiveTask;

async function loadNextTaskQuestion() {
    if (!activeTaskState.active || activeTaskState.currentIndex > activeTaskState.totalQuestions) return;
    activeTaskState.currentIndex += 1;
    if (activeTaskState.currentIndex > activeTaskState.totalQuestions) {
        if (activeTaskState.taskType === 'test') {
            activeTaskState.currentIndex = activeTaskState.totalQuestions;
            openAssessmentSubmitConfirmModal();
            return;
        }
        document.getElementById('next-btn').style.display = 'none';
        await completeStudentTask();
        return;
    }
    selectTaskTopic();
    updateTaskRunnerUI();
    loadProblem();
}

function buildQuestionBreakdown(questionIndex, points, steps, totalSteps) {
    const question = activeTaskState.questionQueue[questionIndex - 1] || {};
    const block = activeTaskState.blocks[question.blockIndex];
    const problem = activeTaskState.questionsState[questionIndex - 1]?.problem ||
        (questionIndex === activeTaskState.currentIndex ? currentProblem : null);
    const topic = question.topic || '';
    const title = block?.title || getTopicEntry(topic)?.title ||
        LEGACY_TOPIC_TITLES[topic] || topic || 'Question';
    const problemSteps = problem?.steps || [];
    const exhaustedIncorrectSteps = problemSteps
        .map((step, index) => ({ step, state: steps[index], index }))
        .filter(({ state }) => !state?.earnedCredit && (
            !state || !state.attemptsUsed || state.resolved ||
            state.attemptsUsed >= state.maxAttempts
        ))
        .map(({ step, index }) => ({
            step_index: index + 1,
            step_label: step.label || `Step ${index + 1}`,
            step_topic: `step__${topic}__${index + 1}`
        }));
    const finalCorrect = problemSteps.length
        ? problemSteps.every((_, index) => steps[index]?.earnedCredit === true)
        : steps.length > 0 && steps.every(step => step.earnedCredit === true);
    const correctionEligible = problemSteps.length
        ? exhaustedIncorrectSteps.length > 0
        : !finalCorrect && (!steps.length || steps.some(step =>
            !step.attemptsUsed || step.resolved || step.attemptsUsed >= (step.maxAttempts || 1)));
    return {
        q_num: questionIndex,
        topic,
        block_id: question.blockId || null,
        title,
        mode: question.mode || (question.allow_hints ? 'all_hints' : 'no_hints'),
        attempts_used: totalSteps === null ? steps.reduce((sum, step) => sum + (step.attemptsUsed || 0), 0) : totalSteps
            ? steps.reduce((sum, step) => sum + (step.attemptsUsed || 0), 0)
            : (points === 0 && !steps.length ? 0 : 1),
        points_earned: points,
        max_points: 1,
        steps_first_try: totalSteps === null ? null : steps.filter(step => step.firstAttemptCorrect).length,
        total_steps: totalSteps,
        final_correct: finalCorrect,
        correction_eligible: correctionEligible,
        exhausted_incorrect_steps: exhaustedIncorrectSteps,
        missed_steps: exhaustedIncorrectSteps
    };
}

async function completeStudentTask() {
    if (activeTaskState.isSubmitting || activeTaskState.submitted) return;
    stopAssessmentUpdatePolling();
    stopAssessmentTimer(true);
    closeAssessmentSubmitConfirmModal();
    if (activeTaskState.taskType === 'test') {
        captureTaskQuestionState();
        const answeredQuestions = new Set(activeTaskState.responses.map(response => response.questionIndex));
        for (let questionIndex = 1; questionIndex <= activeTaskState.totalQuestions; questionIndex += 1) {
            if (!answeredQuestions.has(questionIndex)) {
                const questionState = activeTaskState.questionsState[questionIndex - 1];
                const steps = questionState?.problem?.problem_mode === 'full_frq'
                    ? [{ attemptsUsed: questionState.frqAttemptsUsed || 0,
                        maxAttempts: questionState.frqMaxAttempts || 2, earnedCredit: false }]
                    : questionState?.stepAttemptStates || [];
                activeTaskState.responses.push({
                    questionIndex,
                    correct: false,
                    answer: null,
                    skipped: true,
                    breakdown: {
                        ...buildQuestionBreakdown(questionIndex, 0, steps,
                            questionState?.problem?.steps?.length ?? null)
                    }
                });
            }
        }
        activeTaskState.responses.sort((left, right) => left.questionIndex - right.questionIndex);
    }
    let responseCount = activeTaskState.taskType === 'test'
        ? activeTaskState.totalQuestions
        : activeTaskState.responses.length;
    let earnedPoints = Number.isFinite(activeTaskState.earnedPoints)
        ? activeTaskState.earnedPoints
        : activeTaskState.correctCount;
    let score = responseCount ? Math.round((earnedPoints / responseCount) * 100) : 0;
    if (activeTaskState.taskType !== 'test' && Array.isArray(activeTaskState.blockStates) && activeTaskState.blockStates.length > 0) {
        const progress = computeAssignmentProgress(activeTaskState);
        score = progress.liveScore;
        earnedPoints = progress.earnedWeight;
        responseCount = progress.totalWeight || activeTaskState.blockStates.length;
    }
    if (supabaseClient && currentUser && !activeTaskState.isPreview) {
        activeTaskState.isSubmitting = true;
        try {
            const response = await fetch('/api/student/submissions', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                    Authorization: `Bearer ${currentSession.access_token}`,
                    ...(activeTaskState.taskType === 'test'
                        ? { 'X-Exam-Launch-Token': window._activeExamLaunchTokens[String(activeTaskState.taskId)] || '' }
                        : {})
                },
                body: JSON.stringify({
                    assessment_id: activeTaskState.taskId,
                    score,
                    responses: activeTaskState.responses,
                    details: {
                        tab_switches: activeTaskState.taskType === 'test'
                            ? Number(activeTaskState.tabSwitches || 0) : 0,
                        tab_switch_log: activeTaskState.taskType === 'test'
                            ? (activeTaskState.tabSwitchLog || []) : [],
                        question_breakdown: activeTaskState.responses.map(item => {
                        const breakdown = item.breakdown || buildQuestionBreakdown(
                            item.questionIndex, item.score ?? (item.correct ? 1 : 0),
                            [{ attemptsUsed: 1, earnedCredit: item.correct === true }], null
                        );
                        if (typeof breakdown.final_correct === 'boolean' &&
                            Array.isArray(breakdown.exhausted_incorrect_steps)) return breakdown;
                        const saved = activeTaskState.questionsState[item.questionIndex - 1];
                        if (saved?.problem?.steps?.length && saved.stepAttemptStates?.length) {
                            const final = buildQuestionBreakdown(
                                item.questionIndex, breakdown.points_earned, saved.stepAttemptStates,
                                saved.problem.steps.length
                            );
                            return { ...breakdown, final_correct: final.final_correct,
                                correction_eligible: final.correction_eligible,
                                exhausted_incorrect_steps: final.exhausted_incorrect_steps,
                                missed_steps: final.missed_steps };
                        }
                        const missed = item.correct === true ? [] : (breakdown.missed_steps || []);
                        return { ...breakdown, final_correct: item.correct === true,
                            exhausted_incorrect_steps: missed, missed_steps: missed };
                    }) },
                    reset_version: activeTaskState.resetVersion
                })
            });
            const submitResult = await response.json().catch(() => ({}));
            if (!response.ok) {
                if (response.status === 403 && submitResult.detail === 'Test access code required to submit.') {
                    const task = await fetchAssignedTask(activeTaskState.taskId);
                    openTestPinModal(task, null, true);
                    return;
                }
                throw new Error(submitResult.detail || `Submission failed (${response.status}).`);
            }
            if (submitResult?.server_graded) {
                if (Number.isFinite(Number(submitResult.score))) {
                    score = Number(submitResult.score);
                }
                if (Number.isFinite(Number(submitResult.earned_points))) {
                    earnedPoints = Number(submitResult.earned_points);
                    activeTaskState.earnedPoints = earnedPoints;
                }
                if (Number.isFinite(Number(submitResult.total_questions)) && Number(submitResult.total_questions) > 0) {
                    responseCount = Number(submitResult.total_questions);
                }
            }
            activeTaskState.submitted = true;
        } catch (error) {
            console.error('Task submission failed:', error);
            document.getElementById('completion-subtitle').textContent =
                `Your task is complete, but we could not submit the results: ${error.message} Please contact your teacher.`;
        } finally {
            activeTaskState.isSubmitting = false;
        }
    }

    document.getElementById('completion-title').textContent = activeTaskState.taskTitle;
    document.getElementById('completion-score').textContent =
        `${Number(earnedPoints.toFixed(2))} / ${responseCount}`;
    document.getElementById('completion-percent').textContent = `(${score}%)`;
    document.getElementById('completion-icon').textContent = score >= 70 ? '🎉' : '📝';
    const frqFeedback = document.getElementById('completion-frq-feedback');
    frqFeedback.replaceChildren();
    if (activeTaskState.taskType === 'test' && (activeTaskState.submitted || activeTaskState.isPreview)) {
        activeTaskState.questionsState.forEach((question, index) => {
            const result = question?.stepAttemptStates?.find(step => step.frqEnabled && step.frqResult)?.frqResult;
            if (!result) return;
            const details = document.createElement('p');
            const exemplarSuffix = result.model_conclusion ? ` Model conclusion: ${result.model_conclusion}` : '';
            details.textContent = `Question ${index + 1} (${result.score_code}): ${result.feedback}${exemplarSuffix}`;
            frqFeedback.appendChild(details);
        });
    }
    document.getElementById('task-completion-modal').style.display = 'flex';
    if (testDraftSaveTimer) {
        clearTimeout(testDraftSaveTimer);
        testDraftSaveTimer = null;
    }
    if (activeTaskState.taskType === 'test') {
        activeTaskState.examCompleted = true;
        updateTaskRunnerUI();
    }
    if (activeTaskState.submitted || activeTaskState.isPreview) {
        try {
            if (activeTaskState.taskId) {
                localStorage.removeItem(incompleteTestStorageKey(activeTaskState));
            }
        } catch (error) {
            console.error('Could not remove the saved incomplete task:', error);
        }
        if (activeTaskState.submitted && !activeTaskState.isPreview) {
            if (typeof window !== 'undefined') {
                if (window._activeExamLaunchTokens && activeTaskState.taskId) {
                    delete window._activeExamLaunchTokens[String(activeTaskState.taskId)];
                }
                window.practiceTasksCache = Object.create(null);
            }
            clearActiveSession();
            deleteServerTestDraft(activeTaskState.taskId);
            if (typeof fetchStudentTasks === 'function') fetchStudentTasks(true);
        }
    }
}

function finishStudentTask() {
    stopAssessmentUpdatePolling();
    closeAssessmentSubmitConfirmModal();
    const previousTopic = activeTaskState.previousTopic;
    clearActiveSession();
    resetCurrentProblemState();
    state.selectedTopic = previousTopic || 'random';
    updateCurrentTopicName();
    saveState();
    activeTaskState = {
        active: false,
        taskId: null,
        taskTitle: '',
        taskType: 'assignment',
        totalQuestions: 5,
        currentIndex: 1,
        correctCount: 0,
        earnedPoints: 0,
        responses: [],
        selectedTopic: '',
        topics: [],
        questionQueue: [],
        blocks: [],
        blockStates: [],
        currentBlockIndex: 0,
        currentBlockIdx: 0,
        currentBlock: null,
        currentBlockId: null,
        blockMode: null,
        masteryAttempts: 0,
        maxMasteryAttempts: 4,
        currentPhase: 'guided',
        questionsState: [],
        masteryAttemptsByBlock: {},
        blockProgress: { qInBlock: 0, phase: 'hint_on', failedUnassisted: false },
        previousTopic: 'random',
        isSubmitting: false,
        submitted: false,
        isPreview: false
    };
    applyStudentToolPermissions();
    applyTestPromptCopyPolicy(null);
    window.dispatchEvent(new Event('lsrl-notation-change'));
    const nextBtn = document.getElementById('next-btn');
    nextBtn.innerText = 'Next Problem →';
    nextBtn.onclick = loadProblem;
    updateTaskRunnerUI();
    removeTaskIdFromUrl();
    document.getElementById('task-completion-modal').style.display = 'none';
    if (typeof switchStudentTab === 'function') switchStudentTab('tasks', true);
    if (typeof loadStudentTasks === 'function') loadStudentTasks();
}

// Authentication
async function initAuth() {
    if (!supabaseClient) return;

    const { data: { session } } = await supabaseClient.auth.getSession();
    await handleSession(session, 'INITIAL_SESSION');

    supabaseClient.auth.onAuthStateChange((event, session) => {
        if (event === 'INITIAL_SESSION') return;
        handleSession(session, event);
    });
}

function renderStudentFrqReviews(reviews, errorMessage = '') {
    const tasksView = document.getElementById('tasks-view');
    const tasksList = document.getElementById('tasks-list');
    const tasksNav = document.getElementById('nav-tasks-btn');
    if (!tasksView) return;

    let panel = document.getElementById('student-frq-reviews');
    if (!panel) {
        panel = document.createElement('section');
        panel.id = 'student-frq-reviews';
        panel.className = 'student-frq-reviews';
        if (tasksList?.parentNode === tasksView) tasksView.insertBefore(panel, tasksList);
        else tasksView.appendChild(panel);
    }

    let navBadge = document.getElementById('frq-reviewed-count-badge');
    if (!navBadge && tasksNav) {
        navBadge = document.createElement('span');
        navBadge.id = 'frq-reviewed-count-badge';
        navBadge.className = 'frq-reviewed-nav-badge';
        tasksNav.appendChild(navBadge);
    }
    if (tasksNav && tasksNav.dataset.frqReviewsRefreshBound !== 'true') {
        tasksNav.dataset.frqReviewsRefreshBound = 'true';
        tasksNav.addEventListener('click', () => {
            if (currentUser && window.currentUserRole === 'student') loadStudentFrqReviews();
        });
    }
    if (navBadge) {
        navBadge.hidden = !reviews.length;
        navBadge.textContent = reviews.length ? `Reviewed FRQ · ${reviews.length}` : '';
    }

    panel.hidden = !reviews.length && !errorMessage;
    panel.replaceChildren();
    if (panel.hidden) return;

    const header = document.createElement('div');
    header.className = 'student-frq-reviews-header';
    const badge = document.createElement('span');
    badge.className = 'student-frq-reviewed-badge';
    badge.textContent = errorMessage
        ? 'Reviewed FRQs unavailable'
        : reviews.length === 1
            ? 'Teacher Reviewed FRQ'
            : `Teacher Reviewed FRQs (${reviews.length})`;
    header.appendChild(badge);

    const refresh = document.createElement('button');
    refresh.type = 'button';
    refresh.className = 'btn-secondary student-frq-reviews-refresh';
    refresh.textContent = 'Refresh';
    refresh.addEventListener('click', () => loadStudentFrqReviews());
    header.appendChild(refresh);

    const feedbackList = document.createElement('div');
    feedbackList.className = 'student-frq-review-list';
    feedbackList.hidden = true;
    const toggle = document.createElement('button');
    toggle.type = 'button';
    toggle.className = 'btn-secondary student-frq-reviews-toggle';
    toggle.textContent = `View feedback (${reviews.length})`;
    toggle.setAttribute('aria-expanded', 'false');
    toggle.hidden = !reviews.length;
    toggle.addEventListener('click', () => {
        feedbackList.hidden = !feedbackList.hidden;
        toggle.setAttribute('aria-expanded', String(!feedbackList.hidden));
        toggle.textContent = feedbackList.hidden
            ? `View feedback (${reviews.length})`
            : 'Hide reviewed FRQs';
    });
    header.appendChild(toggle);
    panel.append(header);

    if (errorMessage) {
        const error = document.createElement('p');
        error.className = 'student-frq-reviews-error';
        error.setAttribute('role', 'status');
        error.textContent = errorMessage;
        panel.appendChild(error);
    }

    const scoreStatus = { E: 'Full Credit', P: 'Partial Credit', I: 'Needs Revision' };
    reviews.forEach(review => {
        const item = document.createElement('article');
        item.className = 'student-frq-review-item';
        const title = document.createElement('h3');
        title.textContent = review.title || review.topic || 'Free Response';
        item.appendChild(title);

        const question = document.createElement('p');
        question.className = 'student-frq-review-question';
        question.textContent = review.question || 'Question prompt unavailable.';
        item.appendChild(question);

        const originalScore = document.createElement('p');
        originalScore.className = 'student-frq-review-score';
        originalScore.textContent = `Rubric result: ${scoreStatus[review.score_code] || review.score_code || 'Reviewed'}`;
        item.appendChild(originalScore);

        const sections = Object.entries(review.sections || {});
        if (sections.length) {
            const rubric = document.createElement('ul');
            rubric.className = 'student-frq-review-rubric';
            sections.forEach(([name, section]) => {
                const row = document.createElement('li');
                const status = scoreStatus[section.score_code] || section.score_code || 'Reviewed';
                row.textContent = `${name}: ${status}`;
                rubric.appendChild(row);
            });
            item.appendChild(rubric);
        }

        if (review.score_override !== null && review.score_override !== undefined) {
            const override = document.createElement('p');
            override.className = 'student-frq-review-override';
            override.textContent = `Teacher-updated credit: ${review.score_override} / 4`;
            item.appendChild(override);
        }

        const responseLabel = document.createElement('strong');
        responseLabel.textContent = 'Your submitted response';
        const response = document.createElement('pre');
        response.className = 'student-frq-review-response';
        response.textContent = review.response || 'Submitted response unavailable.';
        item.append(responseLabel, response);

        const teacherLabel = document.createElement('strong');
        teacherLabel.textContent = "Teacher's Feedback";
        const teacherResponse = document.createElement('p');
        teacherResponse.className = 'student-frq-review-teacher-response';
        teacherResponse.textContent = review.teacher_response || '';
        item.append(teacherLabel, teacherResponse);
        if (review.reviewed_at) {
            const reviewedAt = document.createElement('time');
            reviewedAt.className = 'student-frq-review-date';
            reviewedAt.dateTime = review.reviewed_at;
            reviewedAt.textContent = `Reviewed ${new Date(review.reviewed_at).toLocaleDateString()}`;
            item.appendChild(reviewedAt);
        }
        feedbackList.appendChild(item);
    });
    panel.appendChild(feedbackList);
}

async function loadStudentFrqReviews() {
    if (!currentUser || window.currentUserRole !== 'student' || !currentSession?.access_token) {
        renderStudentFrqReviews([]);
        return;
    }
    const userId = currentUser.id;
    try {
        const response = await fetch('/api/student/frq-reviews', {
            headers: { Authorization: `Bearer ${currentSession.access_token}` },
        });
        const result = await response.json();
        if (!response.ok) throw new Error(result.detail || 'Could not load reviewed FRQs.');
        if (currentUser?.id !== userId || window.currentUserRole !== 'student') return;
        renderStudentFrqReviews(Array.isArray(result.reviews) ? result.reviews : []);
    } catch (error) {
        if (currentUser?.id !== userId) return;
        console.error('Could not load teacher-reviewed FRQs:', error);
        renderStudentFrqReviews([], 'Reviewed FRQs could not be loaded. Use Refresh to try again.');
    }
}

async function handleSession(session, event = '') {
    const sameUser = Boolean(currentUser?.id && currentUser.id === session?.user?.id);
    if (sameUser && event === 'TOKEN_REFRESHED') {
        window.currentSession = session;
        currentSession = session;
        return;
    }
    if (currentUser?.id !== session?.user?.id) {
        unlockedTestIds.clear();
        pendingTestUnlock = null;
        const dialog = document.getElementById('test-pin-modal');
        if (dialog?.open) dialog.close();
    }
    window.currentSession = session;
    window.currentUser = session ? session.user : null;
    currentSession = session;
    currentUser = session ? session.user : null;
    window.currentUserRole = 'student';
    const teacherFilterBar = document.getElementById('teacher-class-filter-bar');
    if (teacherFilterBar) teacherFilterBar.style.display = 'none';
    const authBtnLabel = document.getElementById('auth-user-label');
    const teacherBtn = document.getElementById('teacher-portal-btn');
    const joinClassBtn = document.getElementById('join-class-btn');
    
    if (currentUser) {
        const name = currentUser.user_metadata?.full_name || currentUser.email || 'User';
        if (authBtnLabel) authBtnLabel.innerText = `${name} (Sign Out)`;

        // Check if user is a teacher
        try {
            const { data } = await supabaseClient
                .from('profiles')
                .select('role')
                .eq('id', currentUser.id)
                .single();

            window.currentUserRole = data?.role || 'student';
            if (data && data.role === 'teacher') {
                if (teacherBtn) teacherBtn.style.display = 'inline-block';
                if (joinClassBtn) joinClassBtn.style.display = 'none';
                if (teacherFilterBar) teacherFilterBar.style.display = 'flex';
            } else {
                if (teacherBtn) teacherBtn.style.display = 'none';
                if (joinClassBtn) joinClassBtn.style.display = 'inline-block';
                if (teacherFilterBar) teacherFilterBar.style.display = 'none';
            }
        } catch (e) {
            console.warn("Role lookup failed:", e);
            window.currentUserRole = 'student';
            if (teacherBtn) teacherBtn.style.display = 'none';
            if (joinClassBtn) joinClassBtn.style.display = 'inline-block';
            if (teacherFilterBar) teacherFilterBar.style.display = 'none';
        }

        if (!activeTaskState.active) loadSavedState();
        if (typeof fetchStudentTasks === 'function') fetchStudentTasks();
        if (window.currentUserRole === 'student') loadStudentFrqReviews();
        else renderStudentFrqReviews([]);
    } else {
        if (authBtnLabel) authBtnLabel.innerText = 'Sign In';
        if (teacherBtn) teacherBtn.style.display = 'none';
        if (joinClassBtn) joinClassBtn.style.display = 'none';
        window.currentUserRole = 'student';
        if (teacherFilterBar) teacherFilterBar.style.display = 'none';
        if (!activeTaskState.active) loadSavedState();
        renderStudentFrqReviews([]);
    }
}

async function toggleAuth() {
    if (currentUser) {
        if (!supabaseClient) {
            window.showToast?.('Supabase is not configured.', { type: 'error' });
            return;
        }
        if (await window.showConfirm('Sign out of your account?', { title: 'Sign Out', confirmText: 'Sign Out' })) {
            const { error } = await supabaseClient.auth.signOut();
            if (error) {
                window.showToast?.(`Unable to sign out: ${error.message}`, { type: 'error' });
                return;
            }
            window.location.reload();
        }
    } else {
        window.location.href = '/';
    }
}

function loadSavedState() {
    if (activeTaskState.active) {
        updateCurrentTopicName();
        return;
    }
    try {
        const saved = localStorage.getItem(STORAGE_KEY);
        if (saved) {
            const parsed = JSON.parse(saved);
            state.selectedTopic = parsed.selectedTopic || 'random';
            state.readingDifficulty = parsed.readingDifficulty === 'advanced' ? 'advanced' : 'standard';
        }
    } catch (e) {
        console.warn('localStorage not accessible');
    }
    updateCurrentTopicName();
    syncFreePracticeDifficulty();
    saveState();
}

function saveState() {
    try {
        localStorage.setItem(STORAGE_KEY, JSON.stringify({
            selectedTopic: state.selectedTopic || 'random',
            readingDifficulty: state.readingDifficulty
        }));
    } catch (e) {}
}

function captureActiveSession() {
    if (activeTaskState.active) captureTaskQuestionState();
    const activeView = getActivePracticeView() || 'catalog';
    const questionState = currentProblem
        ? captureCurrentQuestionState(
            activeTaskState.active
                ? activeTaskState.questionsState[activeTaskState.currentIndex - 1] || {}
                : {}
        )
        : null;
    const formValues = currentProblem ? Array.from(document.querySelectorAll(
        '#practice-view #answer-input, #practice-view .frq-text-input, #practice-view [data-frq-number], #practice-view #frq-mathfield'
    )).filter(control => control.id).map(control => ({
        id: control.id,
        value: control.matches('math-field') ? control.getValue() : control.value,
        disabled: control.matches('math-field') ? control.readOnly : control.disabled
    })) : [];
    return {
        version: ACTIVE_SESSION_VERSION,
        view: activeView,
        previousView: state.previousView,
        userId: currentUser?.id || null,
        selectedTopic: state.selectedTopic || 'random',
        readingDifficulty: state.readingDifficulty,
        isFrqMode,
        currentProblem,
        currentProblemContext,
        currentStageIdx,
        hadStageMistake,
        currentFrqAttemptCount,
        currentFrqEvaluation,
        activeTaskState,
        activeStudentToolPolicy,
        problemState: questionState,
        formValues
    };
}

function persistActiveSession() {
    try {
        sessionStorage.setItem(ACTIVE_SESSION_KEY, JSON.stringify(captureActiveSession()));
    } catch (error) {
        console.warn('Could not save the active practice session:', error);
    }
}

function queuePersistActiveSession() {
    if (activeSessionSaveTimer) clearTimeout(activeSessionSaveTimer);
    activeSessionSaveTimer = setTimeout(persistActiveSession, 200);
    if (supportsLiveTaskDraft()) {
        queueSaveTestDraft();
    }
}

function clearActiveSession() {
    if (activeSessionSaveTimer) clearTimeout(activeSessionSaveTimer);
    activeSessionSaveTimer = null;
    try {
        sessionStorage.removeItem(ACTIVE_SESSION_KEY);
    } catch (error) {
        console.warn('Could not clear the active practice session:', error);
    }
}

function readActiveSession() {
    try {
        const raw = sessionStorage.getItem(ACTIVE_SESSION_KEY);
        if (!raw) return null;
        const saved = JSON.parse(raw);
        const validView = ['tasks', 'catalog', 'practice'].includes(saved?.view);
        const validProblem = saved?.currentProblem &&
            (typeof saved.currentProblem.prompt === 'string' || Array.isArray(saved.currentProblem.steps));
        const validProblemTopic = validProblem &&
            (!saved.currentProblem.topic_id || saved.currentProblem.topic_id === saved.selectedTopic);
        if (saved?.version !== ACTIVE_SESSION_VERSION || !validView ||
            ((saved.view === 'practice' || saved.activeTaskState?.active) && !validProblemTopic) ||
            !isSavedTaskSessionProblemValid(saved)) {
            clearActiveSession();
            return null;
        }
        if (taskId && (!saved.activeTaskState?.active ||
            String(saved.activeTaskState.taskId) !== String(taskId))) {
            clearActiveSession();
            return null;
        }
        return saved;
    } catch (error) {
        console.warn('Could not read the active practice session:', error);
        clearActiveSession();
        return null;
    }
}

async function restoreActiveSession(saved) {
    const validProblem = saved?.currentProblem &&
        (typeof saved.currentProblem.prompt === 'string' || Array.isArray(saved.currentProblem.steps));
    const validProblemTopic = validProblem &&
        (!saved.currentProblem.topic_id || saved.currentProblem.topic_id === saved.selectedTopic);
    if (saved?.version !== ACTIVE_SESSION_VERSION || !validProblemTopic
        || !isSavedTaskSessionProblemValid(saved)
        || (taskId && (!saved.activeTaskState?.active
            || String(saved.activeTaskState.taskId) !== String(taskId)))) {
        clearActiveSession();
        return false;
    }
    state.selectedTopic = saved.selectedTopic || 'random';
    state.readingDifficulty = saved.readingDifficulty === 'advanced' ? 'advanced' : 'standard';
    state.previousView = ['tasks', 'catalog'].includes(saved.previousView) ? saved.previousView : 'catalog';
    isFrqMode = Boolean(saved.isFrqMode);
    currentStageIdx = Number.isInteger(saved.currentStageIdx) ? saved.currentStageIdx : 0;
    hadStageMistake = Boolean(saved.hadStageMistake);
    currentFrqAttemptCount = Number(saved.currentFrqAttemptCount) || 0;
    currentFrqEvaluation = saved.currentFrqEvaluation || null;
    activeTaskState = saved.activeTaskState || activeTaskState;
    activeTaskState.isSubmitting = false;
    activeTaskState.isVerifying = false;
    activeTaskState.isLoadingQuestion = false;
    applyStudentToolPermissions(saved.activeStudentToolPolicy || activeTaskState.toolPolicy || {});
    applyTestPromptCopyPolicy(
        activeTaskState.active && activeTaskState.taskType === 'test' && !activeTaskState.examCompleted
            ? activeTaskState.taskConfig
            : null
    );
    pendingActiveSessionRestore = saved;
    if (activeTaskState.active) {
        state.selectedTopic = getActiveTopicId();
        updateCurrentTopicName();
        updateTaskRunnerUI();
        const navBar = document.getElementById('task-nav-bar');
        if (navBar) navBar.style.display = 'flex';
        renderTaskNavigationChips();
    }
    switchPracticeView('practice', true, false);
    state.previousView = ['tasks', 'catalog'].includes(saved.previousView) ? saved.previousView : 'catalog';
    await loadProblem(saved.currentProblem, saved.currentProblemContext);
    if (saved.activeTaskState?.active && saved.view !== 'practice' &&
        !(activeTaskState.taskType === 'test' && !activeTaskState.examCompleted)) {
        switchPracticeView(saved.view, true, false);
    }
    if (supportsLiveTaskDraft() && !activeTaskState.isPreview) {
        startAssessmentUpdatePolling();
        if (activeTaskState.taskType === 'test') {
            syncServerAssessmentDraft(false);
        }
    }
    return true;
}

function onTopicChange() {
    const topicSelect = document.getElementById('topic-select');
    state.selectedTopic = topicSelect?.value || state.selectedTopic || 'random';
    syncFreePracticeDifficulty();
    updateCurrentTopicName();
    saveState();
    loadProblem();
}

function triggerKaTeX(element) {
    if (window.renderMathInElement && element) {
        renderMathInElement(element, {
            delimiters: [
                { left: '$$', right: '$$', display: true },
                { left: '\\[', right: '\\]', display: true },
                { left: '\\(', right: '\\)', display: false }
            ],
            throwOnError: false
        });
    }
}

function coachAllowed() {
    return getActivePracticeView() === 'practice' &&
        activeStudentToolPolicy.allow_tutor !== false &&
        getActiveGuidanceMode() !== 'independent' &&
        !(activeTaskState.active && activeTaskState.disableCoach);
}

function getCoachStepIndex() {
    if (!Array.isArray(currentProblem?.steps) || !currentProblem.steps.length) return 0;
    const active = document.querySelector('#multi-stage-panel .stage-box.active');
    const match = active?.id.match(/^stage-box-(\d+)$/);
    return match ? Number(match[1]) : currentProblem.steps.length - 1;
}

function updateCoachAvailability() {
    const toggle = document.getElementById('coach-toggle');
    const available = coachAllowed() && coachProblemReady && Boolean(currentProblem);
    toggle.disabled = !available;
    toggle.title = available ? 'Ask QeDe Ram for a Socratic hint' : 'QeDe Ram is unavailable without an active problem or when hints are disabled.';
    if (!coachAllowed()) closeCoachDrawer();
    const disabled = !available || coachBusy;
    document.getElementById('coach-send').disabled = disabled;
    document.getElementById('coach-input').disabled = disabled;
    document.querySelectorAll('.coach-chips button').forEach(button => { button.disabled = disabled; });
    const badge = document.getElementById('coach-context');
    if (!currentProblem || !coachProblemReady) {
        badge.textContent = 'No problem loaded';
    } else {
        const index = getCoachStepIndex();
        const topic = currentProblem.title || currentProblem.type || 'Statistics';
        const step = currentProblem.steps?.[index]?.label;
        badge.textContent = step ? `${topic} · Step ${index + 1}: ${step}` : topic;
    }
}

function openCoachDrawer() {
    if (document.body.classList.contains('coach-open')) {
        closeCoachDrawer();
        return;
    }
    if (!coachAllowed() || !coachProblemReady || !currentProblem) return;
    const drawer = document.getElementById('coach-drawer');
    drawer.removeAttribute('inert');
    drawer.setAttribute('aria-hidden', 'false');
    document.body.classList.add('coach-open');
    document.getElementById('coach-toggle').setAttribute('aria-expanded', 'true');
    updateCoachAvailability();
    document.getElementById('coach-input').focus();
}

function closeCoachDrawer() {
    const drawer = document.getElementById('coach-drawer');
    if (!drawer) return;
    const restoreFocus = drawer.contains(document.activeElement);
    drawer.setAttribute('inert', '');
    drawer.setAttribute('aria-hidden', 'true');
    document.body.classList.remove('coach-open');
    document.getElementById('coach-toggle').setAttribute('aria-expanded', 'false');
    if (restoreFocus && !document.getElementById('coach-toggle').disabled) {
        document.getElementById('coach-toggle').focus();
    }
}

function resetCoachConversation(showDivider = false) {
    coachRevision += 1;
    if (coachRequest) coachRequest.abort();
    coachRequest = null;
    coachBusy = false;
    coachHistory = [];
    document.getElementById('coach-messages').replaceChildren();
    document.getElementById('coach-input').value = '';
    document.getElementById('coach-status').textContent = '';
    if (showDivider) {
        const divider = document.createElement('div');
        divider.className = 'coach-divider';
        divider.textContent = 'New problem loaded — QeDe Ram is ready';
        document.getElementById('coach-messages').appendChild(divider);
    }
    if (coachProblemReady) {
        appendCoachMessage("Hi! I'm QeDe Ram. Ask me for a nudge, a formula check, or help spotting a misconception.", 'assistant');
    }
    updateCoachAvailability();
}

function appendCoachMessage(text, role) {
    const message = document.createElement('div');
    message.className = `coach-message ${role}`;
    const content = document.createElement('div');
    content.textContent = text;
    if (role === 'assistant') {
        const label = document.createElement('span');
        label.className = 'coach-message-label';
        label.textContent = 'QeDe Ram';
        message.appendChild(label);
    }
    message.appendChild(content);
    const thread = document.getElementById('coach-messages');
    if (role === 'assistant') {
        const row = document.createElement('div');
        row.className = 'coach-message-row';
        const avatar = document.createElement('img');
        avatar.src = '/static/img/ram-icon.png';
        avatar.alt = '';
        avatar.className = 'coach-avatar-sm';
        row.append(avatar, message);
        thread.appendChild(row);
    } else {
        thread.appendChild(message);
    }
    if (window.renderMathInElement) {
        renderMathInElement(content, {
            delimiters: [
                { left: '$$', right: '$$', display: true },
                { left: '\\[', right: '\\]', display: true },
                { left: '\\(', right: '\\)', display: false },
                { left: '$', right: '$', display: false }
            ],
            throwOnError: false
        });
    }
    thread.scrollTop = thread.scrollHeight;
}

function getCoachStudentInputs(stepIndex) {
    let container;
    if (currentProblem.problem_mode === 'full_frq') {
        container = document.getElementById('multi-stage-panel');
    } else if (currentProblem.steps?.length) {
        container = document.getElementById(`stage-box-${stepIndex}`);
    } else {
        container = document.getElementById('single-input-panel');
    }
    const entries = {};
    const controls = new Set(container?.querySelectorAll('input, select, textarea, math-field') || []);
    const step = currentProblem.steps?.[stepIndex];
    if (step) {
        getStageInputDefinitions(step).forEach(definition => {
            const control = document.getElementById(getStageControlId(stepIndex, definition));
            if (control) controls.add(control);
        });
    }
    controls.forEach(control => {
        if (control.hidden || control.closest('[hidden]')) return;
        const value = getStageControlValue(control);
        if (!value || !String(value).trim()) return;
        const label = control.getAttribute('aria-label') || control.id || 'entry';
        entries[label] = String(value).slice(0, 1500);
    });
    return entries;
}

function coachInputKeydown(event) {
    if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) {
        event.preventDefault();
        sendCoachMessage();
    }
}

async function sendCoachMessage(prefillText) {
    if (!coachAllowed() || !coachProblemReady || !currentProblem || coachBusy) return;
    const input = document.getElementById('coach-input');
    const message = (prefillText || input.value).trim();
    if (!message) return;
    if (message.length > 2000) {
        document.getElementById('coach-status').textContent = 'Please keep your message under 2,000 characters.';
        return;
    }
    const step = getCoachStepIndex();
    const revision = coachRevision;
    const controller = new AbortController();
    coachRequest = controller;
    coachBusy = true;
    document.getElementById('coach-status').textContent = '';
    appendCoachMessage(message, 'student');
    if (!prefillText) input.value = '';
    updateCoachAvailability();
    try {
        const activeStep = currentProblem.steps?.[step];
        const response = await fetch('/api/coach/ask', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                ...(currentSession?.access_token ? { Authorization: `Bearer ${currentSession.access_token}` } : {})
            },
            body: JSON.stringify({
                message,
                topic: currentProblem.topic ?? null,
                title: currentProblem.title ?? null,
                step_index: step,
                step_label: activeStep?.label ?? currentProblem.input_label ?? null,
                prompt: currentProblem.prompt ?? null,
                problem: currentProblem,
                current_step: step,
                ...(activeTaskState.active && !activeTaskState.isPreview
                    ? { assessment_id: activeTaskState.taskId }
                    : {}),
                student_inputs: getCoachStudentInputs(step),
                history: coachHistory.slice(-20)
            }),
            signal: controller.signal
        });
        const result = await response.json();
        if (!response.ok) throw new Error(result.detail || 'QeDe Ram is unavailable.');
        if (revision !== coachRevision) return;
        appendCoachMessage(result.reply, 'assistant');
        coachHistory.push({ role: 'user', content: message }, { role: 'assistant', content: result.reply });
    } catch (error) {
        if (error.name !== 'AbortError' && revision === coachRevision) {
            document.getElementById('coach-status').textContent = error.message || 'Could not reach QeDe Ram.';
        }
    } finally {
        if (revision === coachRevision) {
            coachRequest = null;
            coachBusy = false;
            updateCoachAvailability();
        }
    }
}

function drawNormalDistribution(plotData) {
    const svg = document.getElementById('normal-curve-svg');
    if (!plotData || typeof plotData !== 'object' ||
        Array.isArray(plotData) || Object.keys(plotData).length === 0) {
        if (svg) svg.replaceChildren();
        hideEmptyProblemGraphs(plotData);
        return;
    }
    if (!svg) return;
    svg.innerHTML = '';
    const width = 600, baselineY = 175, peakHeight = 140;
    const zMin = -3.5, zMax = 3.5;

    function zToX(z) { return ((z - zMin) / (zMax - zMin)) * (width - 80) + 40; }
    function gaussian(z) { return Math.exp(-0.5 * z * z); }
    function zToY(z) { return baselineY - gaussian(z) * peakHeight; }

    let startZ = zMin, endZ = zMax;
    if (plotData.type === 'between') {
        startZ = Math.max(zMin, Math.min(plotData.z1, zMax));
        endZ = Math.max(zMin, Math.min(plotData.z2, zMax));
    } else if (plotData.type === 'left_tail') {
        endZ = Math.max(zMin, Math.min(plotData.z, zMax));
    } else if (plotData.type === 'right_tail') {
        startZ = Math.max(zMin, Math.min(plotData.z, zMax));
    } else if (plotData.type === 'inverse') {
        if (plotData.is_top) startZ = Math.max(zMin, Math.min(plotData.z, zMax));
        else endZ = Math.max(zMin, Math.min(plotData.z, zMax));
    }

    let shadeD = `M ${zToX(startZ)} ${baselineY}`;
    for (let z = startZ; z <= endZ; z += 0.05) shadeD += ` L ${zToX(z)} ${zToY(z)}`;
    shadeD += ` L ${zToX(endZ)} ${baselineY} Z`;

    const shadePath = document.createElementNS("http://www.w3.org/2000/svg", "path");
    shadePath.setAttribute("d", shadeD);
    shadePath.setAttribute("fill", "#93c5fd");
    shadePath.setAttribute("opacity", "0.65");
    svg.appendChild(shadePath);

    let curveD = `M ${zToX(zMin)} ${baselineY}`;
    for (let z = zMin; z <= zMax; z += 0.05) curveD += ` L ${zToX(z)} ${zToY(z)}`;
    const curvePath = document.createElementNS("http://www.w3.org/2000/svg", "path");
    curvePath.setAttribute("d", curveD);
    curvePath.setAttribute("fill", "none");
    curvePath.setAttribute("stroke", "#1e40af");
    curvePath.setAttribute("stroke-width", "2.5");
    svg.appendChild(curvePath);
    document.getElementById('graph-wrapper').style.display = 'block';
}

function hideEmptyProblemGraphs(plotData) {
    if (plotData && typeof plotData === 'object' &&
        !Array.isArray(plotData) && Object.keys(plotData).length > 0) return;
    document.querySelectorAll('.graph-container, #plot-container').forEach(container => {
        container.style.display = 'none';
    });
}

function renderInteractiveVennDiagram(promptContent, metadata) {
    if (!metadata) return;
    const namespace = 'http://www.w3.org/2000/svg';
    const workspace = document.createElement('div');
    workspace.className = 'venn-diagram-workspace';
    const svg = document.createElementNS(namespace, 'svg');
    svg.setAttribute('viewBox', '0 0 600 360');
    svg.setAttribute('role', 'img');
    svg.setAttribute(
        'aria-label',
        `Venn diagram: A is ${metadata.label_a || 'event A'}; B is ${metadata.label_b || 'event B'}.`
    );
    const addSvgElement = (name, attributes, text = '') => {
        const element = document.createElementNS(namespace, name);
        Object.entries(attributes).forEach(([key, value]) => element.setAttribute(key, value));
        if (text) element.textContent = text;
        svg.appendChild(element);
    };
    addSvgElement('rect', {
        x: 10, y: 10, width: 580, height: 340, rx: 12,
        fill: '#f8fafc', stroke: '#94a3b8', 'stroke-width': 3
    });
    addSvgElement('circle', {
        cx: 240, cy: 190, r: 130,
        fill: '#93c5fd', 'fill-opacity': 0.62, stroke: '#2563eb', 'stroke-width': 4
    });
    addSvgElement('circle', {
        cx: 360, cy: 190, r: 130,
        fill: '#86efac', 'fill-opacity': 0.58, stroke: '#15803d', 'stroke-width': 4
    });
    addSvgElement('text', {
        x: 185, y: 74, 'text-anchor': 'middle', class: 'venn-event-label'
    }, 'A');
    addSvgElement('text', {
        x: 415, y: 74, 'text-anchor': 'middle', class: 'venn-event-label'
    }, 'B');
    addSvgElement('text', {
        x: 300, y: 330, 'text-anchor': 'middle', class: 'venn-diagram-caption'
    }, 'Sample space');
    workspace.appendChild(svg);

    const regions = [
        { key: 'p_a_only', label: 'A only', left: '32%', top: '53%' },
        { key: 'p_both', label: 'A ∩ B', left: '50%', top: '53%' },
        { key: 'p_b_only', label: 'B only', left: '68%', top: '53%' },
        { key: 'p_neither', label: '(A ∪ B)ᶜ', left: '87%', top: '24%' }
    ];
    regions.forEach(region => {
        const label = document.createElement('label');
        label.className = 'venn-region-input';
        label.dataset.vennRegion = region.key;
        label.style.left = region.left;
        label.style.top = region.top;
        const name = document.createElement('span');
        name.className = 'venn-region-name';
        name.textContent = region.label;
        label.appendChild(name);
        workspace.appendChild(label);
    });
    promptContent.appendChild(workspace);
}

function renderDiagramBuilderChips(inputRow, step, stepIndex) {
    const definitions = step.inputs || step.fields || [];
    if (step.diagram_builder === 'tree' || step.diagram_builder === 'venn' || step.venn_regions ||
        definitions.some(definition => definition.venn_region)) return;
    if (!step.diagram_builder || !Array.isArray(step.diagram_chips)) return;
    const availableControls = Array.from(inputRow.querySelectorAll('select'));
    const selectors = definitions.map(definition =>
        availableControls.find(control => control.id === getStageControlId(stepIndex, definition))
    ).filter(control => control?.matches('select'));
    if (!selectors.length) return;

    const panel = document.createElement('div');
    panel.className = 'diagram-builder-panel';
    const title = document.createElement('strong');
    title.textContent = step.diagram_builder === 'tree'
        ? 'Available probability chips — click a chip to fill the focused or next empty branch selector:'
        : 'Available region-value chips — click a chip to fill the focused or next empty region selector:';
    const chips = document.createElement('div');
    chips.className = 'diagram-builder-chips';
    let activeSelector = null;
    selectors.forEach(selector => selector.addEventListener('focus', () => {
        activeSelector = selector;
    }));

    step.diagram_chips.forEach(chip => {
        const button = document.createElement('button');
        button.type = 'button';
        button.className = 'diagram-builder-chip';
        button.textContent = chip.label;
        button.setAttribute('aria-label', `Choose probability ${chip.label}`);
        button.addEventListener('click', () => {
            const target = activeSelector && !activeSelector.disabled
                ? activeSelector
                : selectors.find(selector => !selector.disabled && !selector.value) ||
                    selectors.find(selector => !selector.disabled);
            if (!target) return;
            target.value = chip.value;
            target.dispatchEvent(new Event('change', { bubbles: true }));
            target.focus();
        });
        chips.appendChild(button);
    });
    panel.append(title, chips);
    inputRow.prepend(panel);
}

function getVennRegionLabel(definition) {
    return ({
        p_a_only: 'A only',
        p_both: 'A ∩ B',
        p_b_only: 'B only',
        p_neither: '(A ∪ B)ᶜ'
    })[definition.venn_region] || definition.label || 'Venn region';
}

function mountVennDiagramInputs(step, stepIndex) {
    const definitions = step?.inputs || step?.fields || [];
    const regionDefinitions = definitions.filter(definition => definition.venn_region);
    if (!regionDefinitions.length) return false;

    const workspaces = document.querySelectorAll(
        '#problem-prompt .venn-diagram-workspace, #plot-container .venn-diagram-workspace'
    );
    const workspace = Array.from(workspaces).find(candidate =>
        regionDefinitions.every(definition =>
            candidate.querySelector(`.venn-region-input[data-venn-region="${definition.venn_region}"]`)
        )
    );
    if (!workspace) return false;

    let mountedCount = 0;
    regionDefinitions.forEach(definition => {
        const region = workspace.querySelector(
            `.venn-region-input[data-venn-region="${definition.venn_region}"]`
        );
        const control = document.getElementById(getStageControlId(stepIndex, definition));
        if (!region || !control) return;
        const fallback = control.closest('.venn-region-fallback');
        region.appendChild(control);
        if (fallback) fallback.remove();
        mountedCount += 1;
    });
    return mountedCount === regionDefinitions.length;
}

function mountProbabilityTreeBuilder(step, stepIndex) {
    if (step?.diagram_builder !== 'tree') return false;
    const host = document.querySelector('#problem-prompt .probability-tree-builder');
    if (!host) return false;
    const definitions = step.inputs || step.fields || [];
    const controls = new Map();
    definitions.forEach(definition => {
        const control = document.getElementById(getStageControlId(stepIndex, definition));
        if (control) controls.set(definition.id, { definition, control });
    });
    const branchDefinitions = step.tree_branches || [];
    if (!branchDefinitions.length || !controls.size) return false;
    const stepState = currentStepAttemptStates[stepIndex];
    if (host.dataset.treeMounted === 'true') {
        const hasValue = branchId => {
            const event = controls.get(`tree-event-${branchId}`)?.control;
            const probability = controls.get(`tree-rate-${branchId}`)?.control;
            return Boolean(event?.value || probability?.value);
        };
        const stageOneButton = host.querySelector('[data-tree-build-action="stage-one"]');
        if (stepState?.resolved || hasValue('a') || hasValue('not-a')) {
            stageOneButton?.click();
        }
        [
            ['a', ['b-given-a', 'not-b-given-a']],
            ['not-a', ['b-given-not-a', 'not-b-given-not-a']]
        ].forEach(([parent, branchIds]) => {
            if (stepState?.resolved || branchIds.some(hasValue)) {
                stageOneButton?.click();
                host.querySelector(`[data-tree-build-action="${parent}"]`)?.click();
            }
        });
        return true;
    }

    const toolbar = document.createElement('div');
    toolbar.className = 'tree-builder-toolbar';
    const addStageOne = document.createElement('button');
    addStageOne.type = 'button';
    addStageOne.className = 'tree-builder-add-stage';
    addStageOne.textContent = '+ Add Stage 1 Split';
    toolbar.appendChild(addStageOne);

    const bank = document.createElement('div');
    bank.className = 'tree-chip-bank';
    const bankTitle = document.createElement('strong');
    bankTitle.textContent = 'Event & probability chip bank';
    bank.appendChild(bankTitle);
    const activeSelectors = { event: null, probability: null };
    const selectorLists = { event: [], probability: [] };
    const placeChip = (kind, value, destination = null) => {
        const active = activeSelectors[kind];
        const isVisible = control => control && !control.disabled && !control.closest('[hidden]');
        const target = isVisible(destination) ? destination : isVisible(active)
            ? active
            : selectorLists[kind].find(control =>
                isVisible(control) && !control.value
            );
        if (!target || !Array.from(target.options).some(option => option.value === value)) return;
        target.value = value;
        target.dispatchEvent(new Event('change', { bubbles: true }));
        target.focus();
    };
    const appendChipGroup = (label, kind, chipDefinitions) => {
        const group = document.createElement('div');
        group.className = `tree-chip-group tree-chip-group-${kind}`;
        const groupLabel = document.createElement('span');
        groupLabel.className = 'tree-chip-group-label';
        groupLabel.textContent = label;
        const chips = document.createElement('div');
        chips.className = 'tree-chip-list';
        chipDefinitions.forEach(chip => {
            const button = document.createElement('button');
            button.type = 'button';
            button.className = 'diagram-builder-chip tree-builder-chip';
            button.textContent = chip.label;
            button.draggable = true;
            button.dataset.treeChipKind = kind;
            button.dataset.treeChipValue = chip.value;
            button.addEventListener('click', () => placeChip(kind, chip.value));
            button.addEventListener('dragstart', event => {
                event.dataTransfer.setData(
                    'application/x-qede-tree-chip',
                    JSON.stringify({ kind, value: chip.value })
                );
                event.dataTransfer.setData(
                    'text/plain',
                    JSON.stringify({ kind, value: chip.value })
                );
                event.dataTransfer.effectAllowed = 'copy';
            });
            chips.appendChild(button);
        });
        group.append(groupLabel, chips);
        bank.appendChild(group);
    };
    appendChipGroup('Event labels', 'event', step.tree_event_chips || []);
    appendChipGroup('Given rates', 'probability', step.tree_probability_chips || []);

    const canvasScroll = document.createElement('div');
    canvasScroll.className = 'tree-construction-scroll';
    const canvas = document.createElement('div');
    canvas.className = 'tree-construction-canvas';
    canvas.setAttribute('role', 'group');
    canvas.setAttribute('aria-label', 'Build the two-stage probability tree');
    const root = document.createElement('div');
    root.className = 'tree-construction-node tree-root-node';
    root.textContent = 'Start';
    canvas.appendChild(root);

    const stageOneLayer = document.createElement('div');
    stageOneLayer.className = 'tree-stage-one-layer';
    stageOneLayer.hidden = true;
    canvas.appendChild(stageOneLayer);
    const branchCards = new Map();
    branchDefinitions.forEach(branch => {
        const card = document.createElement('div');
        card.className = `tree-branch-pill tree-branch-${branch.id}`;
        card.dataset.treeBranch = branch.id;
        const eventEntry = controls.get(`tree-event-${branch.id}`);
        const probabilityEntry = controls.get(`tree-rate-${branch.id}`);
        [eventEntry, probabilityEntry].forEach((entry, index) => {
            if (!entry) return;
            const kind = index === 0 ? 'event' : 'probability';
            const wrapper = entry.control.closest('.stage-compound-field') || entry.control.parentElement;
            wrapper.classList.add('tree-branch-field', `tree-branch-field-${kind}`);
            if (kind === 'event') {
                wrapper.firstChild.textContent = 'Event label';
            } else if (entry.definition.type === 'select') {
                wrapper.firstChild.textContent = 'Probability';
            } else {
                wrapper.firstChild.textContent = 'Missing complement';
            }
            card.appendChild(wrapper);
            const clearIncomplete = () => {
                if (getStageControlValue(entry.control).trim()) {
                    entry.control.removeAttribute('aria-invalid');
                }
                if (Array.from(card.querySelectorAll('input, select')).every(control => getStageControlValue(control).trim())) {
                    card.classList.remove('tree-branch-incomplete');
                }
            };
            entry.control.addEventListener('input', clearIncomplete);
            entry.control.addEventListener('change', clearIncomplete);
            if (kind === 'event' || entry.definition.type === 'select') {
                selectorLists[kind].push(entry.control);
                entry.control.addEventListener('focus', () => {
                    activeSelectors[kind] = entry.control;
                });
                entry.control.addEventListener('dragover', event => event.preventDefault());
                entry.control.addEventListener('drop', event => {
                    event.preventDefault();
                    try {
                        const chipData = event.dataTransfer.getData('application/x-qede-tree-chip')
                            || event.dataTransfer.getData('text/plain');
                        const chip = JSON.parse(chipData);
                        if (chip.kind === kind) placeChip(kind, chip.value, entry.control);
                    } catch (error) {
                        if (error instanceof SyntaxError) return;
                        throw error;
                    }
                });
            }
        });
        branchCards.set(branch.id, card);
    });

    const addNode = (parent, label, splitId) => {
        const node = document.createElement('div');
        node.className = 'tree-construction-node tree-stage-one-node';
        const caption = document.createElement('span');
        caption.textContent = label;
        const addSplit = document.createElement('button');
        addSplit.type = 'button';
        addSplit.className = 'tree-builder-add-stage';
        addSplit.dataset.treeBuildAction = splitId;
        addSplit.textContent = '+ Add Stage 2 Split';
        const children = document.createElement('div');
        children.className = 'tree-stage-two-group';
        children.hidden = true;
        addSplit.addEventListener('click', () => {
            children.hidden = false;
            addSplit.disabled = true;
            addSplit.textContent = 'Stage 2 split added';
            node.classList.remove('tree-branch-incomplete');
        });
        node.append(caption, addSplit);
        parent.append(node, children);
        return children;
    };

    const addBranchGroup = (branchId, label) => {
        const group = document.createElement('div');
        group.className = 'tree-stage-one-branch';
        group.appendChild(branchCards.get(branchId));
        const children = addNode(group, label, branchId);
        stageOneLayer.appendChild(group);
        return children;
    };
    const upperChildren = addBranchGroup('a', 'Stage 1 upper node');
    const lowerChildren = addBranchGroup('not-a', 'Stage 1 lower node');
    const addStageTwoBranches = (container, firstId, secondId) => {
        const cards = document.createElement('div');
        cards.className = 'tree-stage-two-branches';
        cards.append(branchCards.get(firstId), branchCards.get(secondId));
        container.appendChild(cards);
    };
    addStageTwoBranches(upperChildren, 'b-given-a', 'not-b-given-a');
    addStageTwoBranches(lowerChildren, 'b-given-not-a', 'not-b-given-not-a');

    addStageOne.addEventListener('click', () => {
        stageOneLayer.hidden = false;
        addStageOne.disabled = true;
        addStageOne.textContent = 'Stage 1 split added';
        addStageOne.classList.remove('tree-branch-incomplete');
    });
    addStageOne.dataset.treeBuildAction = 'stage-one';

    host.append(toolbar, bank);
    canvasScroll.appendChild(canvas);
    host.appendChild(canvasScroll);
    const restoreExpandedTree = () => {
        const hasValue = branchId => {
            const event = controls.get(`tree-event-${branchId}`)?.control;
            const probability = controls.get(`tree-rate-${branchId}`)?.control;
            return Boolean(event?.value || probability?.value);
        };
        if (stepState?.resolved || hasValue('a') || hasValue('not-a')) {
            addStageOne.click();
        }
        if (stepState?.resolved || hasValue('b-given-a') || hasValue('not-b-given-a')) {
            addStageOne.click();
            host.querySelector('[data-tree-build-action="a"]')?.click();
        }
        if (stepState?.resolved || hasValue('b-given-not-a') || hasValue('not-b-given-not-a')) {
            addStageOne.click();
            host.querySelector('[data-tree-build-action="not-a"]')?.click();
        }
    };
    host.dataset.treeMounted = 'true';
    restoreExpandedTree();
    const verifyButton = document.getElementById(`stage-btn-${stepIndex}`);
    if (verifyButton && !stepState?.resolved &&
        document.getElementById(`stage-box-${stepIndex}`)?.classList.contains('active')) {
        verifyButton.disabled = false;
    }
    return true;
}

function installProblemTableCopyButtons(root) {
    if (!root) return;
    const tables = root.matches?.('table') ? [root] : Array.from(root.querySelectorAll('table'));
    tables.forEach(table => {
        if (table.dataset.copyDataButton === 'true') return;
        const button = document.createElement('button');
        button.type = 'button';
        button.className = 'problem-copy-data-button';
        button.textContent = 'Copy Data';
        button.addEventListener('click', async () => {
            const text = Array.from(table.rows, row =>
                Array.from(row.cells, cell => cell.textContent.trim()).join('\t')
            ).join('\n');
            try {
                if (navigator.clipboard?.writeText) {
                    try {
                        await navigator.clipboard.writeText(text);
                    } catch {
                        copyTextWithSelectionFallback(text);
                    }
                } else {
                    copyTextWithSelectionFallback(text);
                }
                button.textContent = 'Copied!';
            } catch (error) {
                console.error('Unable to copy problem table data.', error);
                button.textContent = 'Copy failed';
            }
            window.clearTimeout(Number(button.dataset.copyResetTimer));
            button.dataset.copyResetTimer = String(window.setTimeout(() => {
                button.textContent = 'Copy Data';
                delete button.dataset.copyResetTimer;
            }, 1500));
        });
        table.parentNode.insertBefore(button, table);
        table.dataset.copyDataButton = 'true';
    });
}

function copyTextWithSelectionFallback(text) {
    const textarea = document.createElement('textarea');
    textarea.value = text;
    textarea.setAttribute('readonly', '');
    textarea.style.position = 'fixed';
    textarea.style.left = '-9999px';
    document.body.appendChild(textarea);
    let copied = false;
    try {
        textarea.select();
        copied = document.execCommand('copy');
    } finally {
        textarea.remove();
    }
    if (!copied) throw new Error('Clipboard copy was not available.');
}

function observeProblemTableCopyButtons(root) {
    if (!root || root.dataset.copyTablesObserved === 'true') return;
    installProblemTableCopyButtons(root);
    const observer = new MutationObserver(records => {
        records.forEach(record => record.addedNodes.forEach(node => {
            if (node.nodeType === Node.ELEMENT_NODE) installProblemTableCopyButtons(node);
        }));
    });
    observer.observe(root, { childList: true, subtree: true });
    root.dataset.copyTablesObserved = 'true';
}

function renderProblemPrompt(promptEl, problem) {
    const promptTemplate = document.createElement('template');
    promptTemplate.innerHTML = problem.prompt || '';
    const stepBox = document.getElementById('problem-step-box');
    const stepContext = Array.from(promptTemplate.content.querySelectorAll('.problem-step-context'));
    stepBox.replaceChildren(...stepContext);
    stepBox.hidden = stepContext.length === 0;
    const tableData = problem.table_data;
    const promptContent = document.createElement('div');
    promptContent.className = 'problem-prompt-content';
    promptContent.appendChild(promptTemplate.content);
    promptEl.replaceChildren();
    const isStickyPrompt = Boolean(problem.steps?.length || problem.problem_mode === 'full_frq');
    promptEl.classList.toggle('problem-prompt-sticky', isStickyPrompt);
    if (isStickyPrompt) {
        const toggle = document.createElement('button');
        toggle.type = 'button';
        toggle.className = 'problem-prompt-toggle';
        toggle.textContent = 'Collapse Prompt';
        toggle.setAttribute('aria-expanded', 'true');
        toggle.addEventListener('click', () => {
            const collapsed = !promptContent.hidden;
            promptContent.hidden = collapsed;
            toggle.textContent = collapsed ? 'Expand Prompt' : 'Collapse Prompt';
            toggle.setAttribute('aria-expanded', String(!collapsed));
        });
        promptEl.append(toggle, promptContent);
    } else {
        promptEl.appendChild(promptContent);
    }

    renderInteractiveVennDiagram(promptContent, problem.venn_diagram);
    problem.steps?.forEach((step, index) => mountVennDiagramInputs(step, index));

    if (tableData && Array.isArray(tableData.headers) && Array.isArray(tableData.rows)) {
        const table = document.createElement('table');
        table.className = 'prob-dist-table';
        table.style.cssText = 'border-collapse: collapse; margin: 12px 0; min-width: 240px;';
        const head = table.createTHead();
        const headerRow = head.insertRow();
        tableData.headers.forEach(value => {
            const cell = document.createElement('th');
            cell.textContent = value;
            cell.style.cssText = 'border: 1px solid #e2e8f0; background: #f8fafc; text-align: center; padding: 8px 12px;';
            headerRow.appendChild(cell);
        });
        const body = table.createTBody();
        tableData.rows.forEach(row => {
            const tableRow = body.insertRow();
            row.forEach(value => {
                const cell = tableRow.insertCell();
                cell.textContent = value;
                cell.style.cssText = 'border: 1px solid #e2e8f0; text-align: center; padding: 8px 12px;';
                if (value === '?') cell.style.fontWeight = '700';
            });
        });
        promptContent.appendChild(table);
    }
    observeProblemTableCopyButtons(promptEl.closest('#problem-scenario-box') || promptEl);
    triggerKaTeX(promptEl);
    triggerKaTeX(stepBox);
}

function showKeepPracticingButton(afterElement) {
    if (activeTaskState.active) return;
    let button = document.getElementById('keep-practicing-btn');
    if (!button) {
        button = document.createElement('button');
        button.type = 'button';
        button.id = 'keep-practicing-btn';
        button.className = 'btn-primary';
        button.style.marginTop = '15px';
        button.textContent = 'Keep Practicing This Skill →';
        button.addEventListener('click', () => loadProblem());
    }
    afterElement.insertAdjacentElement('afterend', button);
}

async function loadProblem(problemToRender = null, expectedProblemContext = null) {
    const loadSequence = ++problemLoadSequence;
    coachProblemReady = false;
    resetCoachConversation();
    document.getElementById('keep-practicing-btn')?.remove();
    document.querySelectorAll(
        '#problem-prompt .venn-diagram-workspace, #plot-container .venn-diagram-workspace'
    ).forEach(workspace => workspace.remove());
    const feedbackBanner = document.getElementById('feedback-banner');
    const solutionCard = document.getElementById('solution-card');
    const nextBtn = document.getElementById('next-btn');
    document.querySelectorAll('.graph-container, #plot-container').forEach(container => {
        container.style.display = 'none';
    });
    document.getElementById('normal-curve-svg').replaceChildren();
    if (feedbackBanner) feedbackBanner.style.display = 'none';
    if (solutionCard) solutionCard.style.display = 'none';
    if (nextBtn) nextBtn.style.display = 'none';
    hideTaskAdvanceButton();
    currentQuestionAnswers = [];
    currentStepAttemptStates = [];

    const topic = state.selectedTopic || 'random';
    const restoringSession = pendingActiveSessionRestore?.selectedTopic === topic;
    isFrqMode = topic.startsWith('frq_');
    if (!restoringSession) {
        currentStageIdx = 0;
        hadStageMistake = false;
        currentFrqAttemptCount = 0;
        currentFrqEvaluation = null;
    }
    const taskId = activeTaskState.active ? activeTaskState.taskId : null;
    const taskIndex = activeTaskState.active ? activeTaskState.currentIndex : null;
    const problemContext = activeTaskState.active
        ? expectedProblemContext || getTaskProblemContext()
        : null;
    if (activeTaskState.active && problemToRender &&
        !isTaskProblemContextValid(problemToRender, problemContext)) {
        throw new Error('The saved problem does not belong to the active task question.');
    }
    const isCurrentLoad = () => loadSequence === problemLoadSequence
        && (state.selectedTopic || 'random') === topic
        && (taskId === null
            ? !activeTaskState.active
            : activeTaskState.active
                && activeTaskState.taskId === taskId
                && activeTaskState.currentIndex === taskIndex);
    isMultiStage = topic.startsWith('custom_') || topic.startsWith('frq_') || topic.startsWith('step__') || topic.startsWith('ci_') || topic.startsWith('ht_') || topic.startsWith('chi_') ||
        topic.startsWith('reg_') ||
        topic.startsWith('cond_') || topic.startsWith('drill_') ||
        topic.startsWith('prob_') || topic.startsWith('sampling_') ||
        topic.startsWith('eda_') || topic.startsWith('rv_') || topic.startsWith('study_') ||
        topic === 'empirical_rule' || topic === 'type_errors';
    currentProblem = problemToRender;
    currentProblemContext = currentProblem ? problemContext : null;
    if (currentProblem?.problem_mode === 'full_frq') {
        isFrqMode = true;
    }
    if (currentProblem?.topic_id && currentProblem.topic_id !== topic) {
        throw new Error(`The requested ${topic} drill returned content for ${currentProblem.topic_id}.`);
    }
    updateCurrentTopicName();

    if (isMultiStage) {
        document.getElementById('single-input-panel').style.display = 'none';
        document.getElementById('multi-stage-panel').style.display = 'block';
        document.getElementById('graph-wrapper').style.display = 'none';
        
        if (!currentProblem) {
            let fetchUrl;
            let fetchOptions = undefined;
            if (topic.startsWith('custom_')) {
                const taskIdParam = activeTaskState.active && activeTaskState.taskId
                    ? `&assessment_id=${encodeURIComponent(activeTaskState.taskId)}`
                    : '';
                fetchUrl = `/api/problem/custom?topic=${encodeURIComponent(topic)}${taskIdParam}${getActiveTaskSeedParams()}`;
                fetchOptions = { headers: typeof getAuthHeaders === 'function' ? getAuthHeaders() : {} };
            } else {
                const isFullFrq = topic.startsWith('frq_');
                const isHypothesisTest = topic.startsWith('ht_');
                const isChiSquare = topic.startsWith('chi_');
                const isRegression = topic.startsWith('reg_');
                const isStudyDesign = topic.startsWith('study_');
                const isGraphDrill = topic.startsWith('drill_graph_');
                const isInferenceDrill = topic.startsWith('cond_') || (topic.startsWith('drill_') && !isGraphDrill);
                const isFoundations = topic.startsWith('eda_') || topic.startsWith('rv_') || isGraphDrill ||
                    ['prob_twoway', 'prob_marginal_joint', 'prob_conditional', 'prob_tree', 'prob_tree_joint',
                        'prob_tree_bayes', 'prob_venn', 'prob_venn_full',
                        'prob_venn_label', 'prob_venn_union', 'prob_addition_complement', 'prob_venn_cond',
                        'empirical_rule', 'type_errors'].includes(topic);
                const isProbSampling = topic.startsWith('prob_') || topic.startsWith('sampling_');
                const problemTopic = isHypothesisTest || isChiSquare || isRegression
                    || isProbSampling || isFoundations || isStudyDesign ? topic
                    : topic.startsWith('ci_') && !['ci_prop_cond', 'ci_prop_crit_se', 'ci_prop_bounds', 'ci_prop_interp',
                        'ci_mean_cond', 'ci_mean_crit_se', 'ci_mean_bounds', 'ci_mean_interp'].includes(topic)
                        ? topic.replace('ci_', '') : topic;
                const endpoint = isFullFrq
                    ? '/api/problem/frq'
                    : topic.startsWith('step__')
                    ? '/api/problem/targeted-step'
                    : isInferenceDrill
                    ? '/api/problem/drill'
                    : isStudyDesign ? '/api/problem/study_design'
                    : isFoundations ? '/api/problem/foundations'
                    : isHypothesisTest ? '/api/problem/ht'
                        : isChiSquare ? '/api/problem/chi'
                            : isRegression ? '/api/problem/regression'
                                : isProbSampling ? '/api/problem/prob_sampling' : '/api/problem/ci';
                const notation = getActiveLsrlNotation();
                const notationParam = isRegression || topic.startsWith('step__') ? `&notation=${encodeURIComponent(notation)}` : '';
                const difficultyParam = `&reading_difficulty=${encodeURIComponent(getActiveReadingDifficulty())}`;
                const seedParams = getActiveTaskSeedParams();
                fetchUrl = `${endpoint}?topic=${encodeURIComponent(problemTopic)}${notationParam}${difficultyParam}${seedParams}`;
            }
            const res = await fetch(fetchUrl, fetchOptions);
            if (!isCurrentLoad()) return;
            if (!res.ok) throw new Error(`Could not load problem (${res.status}).`);
            const fetchedProblem = await res.json();
            if (!isCurrentLoad()) return;
            currentProblem = fetchedProblem;
            if (currentProblem?.problem_mode === 'full_frq') {
                isFrqMode = true;
            }
            currentProblemContext = null;
            if (currentProblem.topic_id && currentProblem.topic_id !== topic) {
                throw new Error(`The requested ${topic} drill returned content for ${currentProblem.topic_id}.`);
            }
            if (activeTaskState.active) {
                if (!isTaskProblemContextValid(currentProblem, problemContext)) {
                    throw new Error('The generated problem does not match the active task question.');
                }
                currentProblemContext = problemContext;
            }
        }
        renderMultiStageUI(topic);
    } else {
        document.getElementById('single-input-panel').style.display = 'flex';
        document.getElementById('multi-stage-panel').style.display = 'none';
        document.getElementById('submit-btn').style.display = 'inline-block';
        
        const input = document.getElementById('answer-input');
        trackAnswerControl(input);
        resetAnswerControlState(input);
        input.disabled = false;
        input.value = '';

        if (!currentProblem) {
            const res = await fetch(`/api/problem/normal?topic=${encodeURIComponent(topic)}&reading_difficulty=${encodeURIComponent(getActiveReadingDifficulty())}${getActiveTaskSeedParams()}`);
            if (!isCurrentLoad()) return;
            if (!res.ok) throw new Error(`Could not load problem (${res.status}).`);
            const fetchedProblem = await res.json();
            if (!isCurrentLoad()) return;
            currentProblem = fetchedProblem;
            currentProblemContext = null;
            if (activeTaskState.active) {
                if (!isTaskProblemContextValid(currentProblem, problemContext)) {
                    throw new Error('The generated problem does not match the active task question.');
                }
                currentProblemContext = problemContext;
            }
        }

        document.getElementById('input-label').innerText = currentProblem.input_label || "Answer:";
        input.placeholder = currentProblem.placeholder || "e.g. 0.4532";
        input.focus();
    }

    const promptEl = document.getElementById('problem-prompt');
    renderProblemPrompt(promptEl, currentProblem);
    hideEmptyProblemGraphs(currentProblem.plot_data);
    currentProblem.steps?.forEach((step, index) =>
        mountProbabilityTreeBuilder(step, index)
    );
    if (activeTaskState.active) {
        const index = activeTaskState.currentIndex - 1;
        const cachedQuestion = activeTaskState.questionsState[index];
        if (problemToRender && cachedQuestion) {
            restoreTaskQuestionState(cachedQuestion);
        } else {
            activeTaskState.questionsState[index] = {
                problem: currentProblem,
                problemContext: currentProblemContext,
                attempted: false,
                completed: false,
                correct: null,
                stageInputs: [],
                stepAttemptStates: currentStepAttemptStates.map(step => ({ ...step })),
                stageStates: []
            };
        }
        renderTaskNavigationChips();
        if (supportsLiveTaskDraft() && !activeTaskState.isPreview) {
            queueSaveTestDraft();
        }
    }
    if (pendingActiveSessionRestore?.selectedTopic === topic) {
        const saved = pendingActiveSessionRestore;
        if (!activeTaskState.active && saved.problemState && currentProblem.problem_mode !== 'full_frq') {
            restoreTaskQuestionState(saved.problemState);
        }
        saved.formValues?.forEach(item => {
            const control = document.getElementById(item.id);
            if (!control) return;
            writeControlValue(control, item.value || '');
            if (String(item.value || '').trim() !== '') {
                markAnswerControlTouched(control);
            }
            if (control.matches?.('math-field')) {
                control.readOnly = Boolean(item.disabled);
            } else {
                control.disabled = Boolean(item.disabled);
            }
        });
        const savedQuestionState = activeTaskState.active
            ? activeTaskState.questionsState[activeTaskState.currentIndex - 1]
            : saved.problemState;
        if (currentProblem.problem_mode === 'full_frq' && savedQuestionState?.completed) {
            const submit = document.getElementById('frq-submit-full');
            const next = document.getElementById('frq-next-question');
            if (submit) submit.hidden = true;
            if (next) next.hidden = !activeTaskState.active;
            document.querySelectorAll(
                '#multi-stage-panel .frq-text-input, #multi-stage-panel [data-frq-number], #multi-stage-panel #frq-equation-builder button'
            ).forEach(control => { control.disabled = true; });
            const mathfield = document.getElementById('frq-mathfield');
            if (mathfield) mathfield.readOnly = true;
        }
        pendingActiveSessionRestore = null;
    }
    if (solutionCard?.style.display === 'block') {
        drawNormalDistribution(currentProblem.plot_data);
    }
    updateCurrentTopicName();
    if (topic.startsWith('chi_')) {
        const solutionContent = document.getElementById('solution-content');
        if (solutionContent && currentProblem.solution) {
            solutionContent.innerHTML = currentProblem.solution;
            triggerKaTeX(solutionCard);
        }
    }
    coachProblemReady = true;
    resetCoachConversation(true);
    persistActiveSession();
}

function getStageInputDefinitions(step) {
    const index = currentProblem.steps.indexOf(step);
    if (index >= 0 && currentStepAttemptStates[index]?.frqEnabled) {
        return [{ id: 'frq-conclusion-input', type: 'frq' }];
    }
    if (step.components) {
        return step.components.map(definition => definition.id === 'stage-pval'
            ? {
                ...definition,
                input_type: definition.input_type || (definition.type === 'select' ? 'select' : (definition.type === 'text' ? 'text' : 'number')),
                ...(currentProblem.metadata?.expected_pval !== undefined
                    ? { expected: [currentProblem.metadata.expected_pval] }
                    : {})
            }
            : {
                ...definition,
                input_type: definition.input_type || (definition.type === 'select' ? 'select' : (definition.type === 'text' ? 'text' : 'number'))
            });
    }
    if (step.input_type === 'compound') {
        return (step.inputs || step.fields || []).map(definition => ({
            ...definition,
            input_type: definition.input_type || (definition.type === 'select' ? 'select' : (definition.type === 'text' ? 'text' : 'number'))
        }));
    }
    return [{
        id: null,
        type: step.input_type === 'select' ? 'select' : (step.input_type === 'text' ? 'text' : 'number'),
        input_type: step.input_type === 'math' ? 'math'
            : step.input_type === 'select' ? 'select'
            : step.input_type === 'text' ? 'text' : 'number',
        options: step.options,
        placeholder: step.placeholder,
        expected: step.expected,
        tolerance: step.tolerance
    }];
}

function getStageControlElements(stageIndex, step) {
    const inStageBox = Array.from(document.querySelectorAll(
        `#stage-box-${stageIndex} input, #stage-box-${stageIndex} select, ` +
        `#stage-box-${stageIndex} math-field, #stage-box-${stageIndex} textarea`
    ));
    const byDefinition = getStageInputDefinitions(step).map(definition =>
        document.getElementById(getStageControlId(stageIndex, definition))
    );
    return Array.from(new Set([...inStageBox, ...byDefinition].filter(Boolean)));
}

function updateAttemptsBadge(el, used, max) {
    if (!el) return;
    const remaining = Math.max(0, max - used);
    el.textContent = `Attempts remaining: ${remaining} of ${max}`;
    el.classList.toggle('attempts-badge-empty', remaining === 0);
}

function getTeacherExtraAttemptsForCurrentQuestion() {
    if (!activeTaskState.active) return 0;
    const override = activeTaskState.teacher_question_overrides?.[String(activeTaskState.currentIndex)];
    const extra = Number(override?.extra_attempts || 0);
    return Number.isInteger(extra) && extra > 0 ? extra : 0;
}

function getFrqMaxAttempts() {
    const base = activeTaskState.active && activeTaskState.frqRetryMode === 'one_shot' ? 1 : 2;
    return base + getTeacherExtraAttemptsForCurrentQuestion();
}

function getAllowedStepAttempts(step) {
    const extra = getTeacherExtraAttemptsForCurrentQuestion();
    const configuredLimit = Number(activeTaskState.currentBlock?.max_step_attempts);
    if (Number.isInteger(configuredLimit) && configuredLimit >= 1 && configuredLimit <= 5) {
        return configuredLimit + extra;
    }
    const definitions = getStageInputDefinitions(step);
    const mcCount = definitions.filter(isSelectDefinition).length;
    const numCount = definitions.length - mcCount;
    if (mcCount && numCount) return 3 + extra;
    if (mcCount) return (mcCount >= 3 ? 2 : 1) + extra;
    return 2 + extra;
}

function isSelectDefinition(definition) {
    return !definition.venn_region &&
        (definition.type === 'select' || definition.input_type === 'select');
}

function isTextDefinition(definition) {
    return !definition?.venn_region &&
        (definition?.type === 'text' || definition?.input_type === 'text');
}

function normalizeShortTextAnswer(value) {
    return String(value ?? '').trim().replace(/\s+/g, ' ').toLowerCase();
}
function getStageControlId(idx, definition) {
    if (definition.id === 'frq-conclusion-input') return definition.id;
    return definition.id === 'stage-pval'
        ? 'step-stage-pval'
        : `stage-input-${idx}${definition.id ? `-${definition.id}` : ''}`;
}

function isMathComputationField(definition) {
    return definition.input_type === 'math';
}

function readControlValue(control) {
    if (!control) return '';
    if (control.matches?.('math-field')) {
        return typeof control.getValue === 'function' ? control.getValue() : (control.value ?? '');
    }
    return control.value ?? '';
}

function writeControlValue(control, value) {
    if (!control) return;
    const next = value ?? '';
    if (control.matches?.('math-field')) {
        if (typeof control.setValue === 'function') control.setValue(next);
        else control.value = next;
    } else {
        control.value = next;
    }
}

function getStageControlValue(control) {
    return readControlValue(control);
}

function markAnswerControlTouched(control) {
    touchedAnswerControls.add(control);
    control.classList.remove('answer-field-missing');
    control.removeAttribute('aria-invalid');
}

const controlFeedbackBadges = new WeakMap();
const CONTROL_FEEDBACK_META = {
    correct: {
        className: 'answer-feedback-correct',
        badgeClass: 'input-feedback-badge-correct',
        symbol: '✔',
        label: 'Correct',
        borderColor: '#0f766e',
        backgroundColor: '#ecfdf5'
    },
    incorrect: {
        className: 'answer-feedback-incorrect',
        badgeClass: 'input-feedback-badge-incorrect',
        symbol: '✘',
        label: 'Incorrect',
        borderColor: '#dc2626',
        backgroundColor: '#fef2f2'
    },
    retry: {
        className: 'answer-feedback-retry',
        badgeClass: 'input-feedback-badge-retry',
        symbol: '↻',
        label: 'Recheck',
        borderColor: '#d97706',
        backgroundColor: '#fffbeb'
    }
};

function inferControlFeedbackState(styleObj) {
    const border = String(styleObj?.borderColor || '').trim().toLowerCase();
    if (!border) return '';
    if (border === '#16a34a' || border === '#0f766e' || border === '#059669' ||
        border === 'rgb(22, 163, 74)' || border === 'rgb(15, 118, 110)') {
        return 'correct';
    }
    if (border === '#dc2626' || border === '#b91c1c' ||
        border === 'rgb(220, 38, 38)' || border === 'rgb(185, 28, 28)') {
        return 'incorrect';
    }
    if (border === '#d97706' || border === '#f59e0b' ||
        border === 'rgb(217, 119, 6)' || border === 'rgb(245, 158, 11)') {
        return 'retry';
    }
    return '';
}

function removeControlFeedbackBadge(control) {
    if (!control) return;
    const tracked = controlFeedbackBadges.get(control);
    if (tracked && typeof tracked.remove === 'function') {
        tracked.remove();
    }
    controlFeedbackBadges.delete(control);
    const controlId = control.id;
    if (!controlId) return;
    const longWrap = typeof control.closest === 'function' ? control.closest('.stage-long-select-wrap') : null;
    const mathWrap = typeof control.closest === 'function' ? control.closest('.math-input-wrapper') : null;
    const searchRoot = longWrap || mathWrap?.parentNode || control.parentNode;
    if (searchRoot && typeof searchRoot.querySelectorAll === 'function') {
        searchRoot.querySelectorAll('.input-feedback-badge').forEach(badge => {
            if (badge.dataset?.feedbackFor === controlId && typeof badge.remove === 'function') {
                badge.remove();
            }
        });
    }
}

function setControlFeedbackState(control, state, options = {}) {
    if (!control) return;
    if (control.classList && typeof control.classList.remove === 'function') {
        control.classList.remove(
            'answer-feedback-correct',
            'answer-feedback-incorrect',
            'answer-feedback-retry'
        );
    }
    removeControlFeedbackBadge(control);

    const meta = CONTROL_FEEDBACK_META[state];
    if (!meta) {
        if (control.dataset) {
            control.dataset.feedbackState = '';
            control.dataset.feedbackBadge = '';
        }
        if (control.style && !options.preserveInlineColors) {
            control.style.borderColor = '';
            control.style.backgroundColor = '';
        }
        if (typeof control.removeAttribute === 'function' &&
            !control.classList?.contains?.('answer-field-missing')) {
            control.removeAttribute('aria-invalid');
        }
        return;
    }

    const showBadge = options.showBadge !== false;
    if (control.classList && typeof control.classList.add === 'function') {
        control.classList.add(meta.className);
    }
    if (control.dataset) {
        control.dataset.feedbackState = state;
        control.dataset.feedbackBadge = showBadge ? 'true' : 'false';
    }
    if (control.style && !options.preserveInlineColors) {
        control.style.borderColor = meta.borderColor;
        control.style.backgroundColor = meta.backgroundColor;
    }
    if (state === 'incorrect') {
        if (typeof control.setAttribute === 'function') control.setAttribute('aria-invalid', 'true');
    } else if (typeof control.removeAttribute === 'function' &&
        !control.classList?.contains?.('answer-field-missing')) {
        control.removeAttribute('aria-invalid');
    }

    if (!showBadge || typeof document === 'undefined' || typeof document.createElement !== 'function') {
        return;
    }
    const badge = document.createElement('span');
    badge.className = `input-feedback-badge ${meta.badgeClass}`;
    if (typeof badge.setAttribute === 'function') badge.setAttribute('role', 'status');
    if (badge.dataset && control.id) badge.dataset.feedbackFor = control.id;
    const iconSpan = document.createElement('span');
    iconSpan.className = 'input-feedback-icon';
    if (typeof iconSpan.setAttribute === 'function') iconSpan.setAttribute('aria-hidden', 'true');
    iconSpan.textContent = meta.symbol;
    const textSpan = document.createElement('span');
    textSpan.className = 'input-feedback-text';
    textSpan.textContent = options.label || meta.label;
    if (typeof badge.append === 'function') {
        badge.append(iconSpan, textSpan);
    } else if (typeof badge.appendChild === 'function') {
        badge.appendChild(iconSpan);
        badge.appendChild(textSpan);
    }

    const longWrap = typeof control.closest === 'function' ? control.closest('.stage-long-select-wrap') : null;
    if (longWrap && typeof longWrap.appendChild === 'function') {
        longWrap.appendChild(badge);
        controlFeedbackBadges.set(control, badge);
        return;
    }
    const mathWrap = typeof control.closest === 'function' ? control.closest('.math-input-wrapper') : null;
    const host = mathWrap || control;
    const anchor = host.nextElementSibling?.classList?.contains?.('evaluated-decimal')
        ? host.nextElementSibling
        : host;
    if (anchor && typeof anchor.insertAdjacentElement === 'function') {
        anchor.insertAdjacentElement('afterend', badge);
        controlFeedbackBadges.set(control, badge);
    }
}

function resetAnswerControlState(control) {
    touchedAnswerControls.delete(control);
    control.classList.remove('answer-field-missing');
    control.removeAttribute('aria-invalid');
    if (typeof setControlFeedbackState === 'function') {
        setControlFeedbackState(control, '');
    }
}

function trackAnswerControl(control) {
    if (!control || control.dataset.answerGuardTracked === 'true') return;
    control.dataset.answerGuardTracked = 'true';
    control.addEventListener('input', () => markAnswerControlTouched(control));
    control.addEventListener('change', () => markAnswerControlTouched(control));
    control.addEventListener('focus', () => {
        if (getStageControlValue(control).trim()) markAnswerControlTouched(control);
    });
}

function isUnansweredRequiredControl(control) {
    if (!control) return true;
    const value = getStageControlValue(control).trim();
    return !value || (!touchedAnswerControls.has(control) && evaluateMathInput(value) === 0);
}

function showMissingAnswerWarning(controls, feedback, stageIndex = null) {
    controls.forEach(control => {
        if (!control) return;
        control.classList.add('answer-field-missing');
        control.setAttribute('aria-invalid', 'true');
    });
    if (stageIndex !== null) {
        showStageInputWarning(stageIndex, missingAnswerMessage);
        return;
    }
    if (!feedback) return;
    feedback.replaceChildren();
    feedback.className = 'banner missing-answer-warning';
    feedback.textContent = missingAnswerMessage;
    feedback.style.display = 'block';
}

function setStageControlDisabled(control, disabled) {
    if (control.matches('math-field')) control.readOnly = disabled;
    else control.disabled = disabled;
}

function updateLongSelectText(control) {
    const text = control.parentElement.querySelector('.stage-select-text');
    if (text) text.textContent = control.value ? control.selectedOptions[0]?.textContent || '' : '';
}

function isFrqConclusionStep(step) {
    return /conclusion/i.test(step.label || '') &&
        Array.isArray(step.components) &&
        step.components.some(component => ['conclusion-decision', 'chi-decision'].includes(component.id)) &&
        Boolean(
            currentProblem.metadata?.frq_conclusion_eligible ||
            (currentProblem.metadata?.alternative && currentProblem.metadata?.parameter_description)
        );
}

function getStudentPValue(conclusionIndex) {
    for (let index = conclusionIndex - 1; index >= 0; index -= 1) {
        const step = currentProblem.steps[index];
        const definition = getStageInputDefinitions(step).find(field =>
            !isSelectDefinition(field) &&
            (/^(stage-pval|chi-test-p-value)$/.test(field.id || '') ||
                /p[\s-]*value/i.test(field.label || field.placeholder || '') ||
                (!field.id && /p[\s-]*value/i.test(step.label || '')))
        );
        if (!definition) continue;
        const control = document.getElementById(getStageControlId(index, definition));
        if (!control) continue;
        const value = evaluateMathInput(getStageControlValue(control));
        return Number.isFinite(value) ? value : null;
    }
    return null;
}

function showFrqResult(idx, revealDetails) {
    const stepState = currentStepAttemptStates[idx];
    const feedback = document.getElementById(`frq-feedback-${idx}`);
    if (!feedback || !stepState?.frqResult) return;
    feedback.replaceChildren();
    const badge = document.createElement('strong');
    const scoreCode = String(stepState.frqResult.score_code || 'I').toUpperCase();
    const labels = { E: '✔ Full Credit / E', P: '◐ Partial Credit / P', I: '✘ No Credit / I' };
    badge.className = `frq-score frq-score-${scoreCode.toLowerCase()}`;
    badge.textContent = labels[scoreCode] || labels.I;
    feedback.appendChild(badge);
    if (Array.isArray(stepState.frqResult.rubric)) {
        const parts = document.createElement('div');
        parts.textContent = stepState.frqResult.rubric.map(part =>
            `${part.part}: ${part.passed ? '✔ Full Credit / E' : '✘ No Credit / I'}`
        ).join(' · ');
        feedback.appendChild(parts);
    }
    if (revealDetails && stepState.resolved) {
        const explanation = document.createElement('p');
        explanation.textContent = stepState.frqResult.feedback;
        const exemplar = document.createElement('p');
        exemplar.textContent = `Model conclusion: ${stepState.frqResult.model_conclusion}`;
        feedback.append(explanation, exemplar);
    }
}

async function submitFrqConclusion(idx, regrade = false) {
    currentStageIdx = idx;
    const stepState = currentStepAttemptStates[idx];
    const textarea = document.getElementById('frq-conclusion-input');
    trackAnswerControl(textarea);
    const text = textarea.value.trim();
    if ((stepState.resolved && !regrade) || activeTaskState.isVerifying) return false;
    if (isUnansweredRequiredControl(textarea)) {
        showMissingAnswerWarning([textarea], null, idx);
        return false;
    }
    const serverGraded = typeof usesServerAssessmentGrading === 'function' && usesServerAssessmentGrading();
    const metadata = currentProblem.metadata || {};
    const studentPVal = getStudentPValue(idx);
    let keywords = [];
    if (!serverGraded) {
        const ignored = new Set(['the', 'true', 'population', 'proportion', 'proportions', 'mean', 'difference',
            'between', 'of', 'and', 'for', 'in', 'who', 'paired', 'after', 'before', 'group']);
        keywords = ((metadata.parameter_description || '').match(/[a-zA-Z][a-zA-Z0-9'-]*/g) || [])
            .filter(word => word.length > 2 && !ignored.has(word.toLowerCase()));
        if (!keywords.length) {
            showStageInputWarning(idx, 'The question is missing context for FRQ evaluation. Contact your teacher.');
            return false;
        }
    }
    const button = document.getElementById(`frq-check-${idx}`);
    button.disabled = true;
    activeTaskState.isVerifying = true;
    try {
        const evaluate = async studentText => {
            if (serverGraded) {
                return gradeAssessmentOnServer({
                    mode: 'frq_conclusion',
                    step_index: idx,
                    student_text: studentText,
                    student_p_val: studentPVal,
                    regrade
                });
            }
            const response = await fetch('/api/evaluate/conclusion', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    student_text: studentText,
                    student_p_val: studentPVal,
                    p_val: metadata.expected_pval,
                    alpha: metadata.expected_alpha,
                    decision: metadata.expected_decision,
                    direction: metadata.alternative,
                    context_keywords: keywords,
                    alternative_statement: metadata.alternative_statement
                })
            });
            const result = await response.json();
            if (!response.ok) throw new Error(result.detail || 'Could not evaluate the conclusion.');
            return result;
        };
        const result = await evaluate(text);
        const pValueChanged = stepState.frqResult && stepState.frqCheckedPVal !== studentPVal;
        const firstText = stepState.frqFirstText ||
            (stepState.attemptsUsed === 1 ? stepState.frqCheckedText : '');
        const firstResult = !serverGraded && pValueChanged && firstText && firstText !== text
            ? await evaluate(firstText)
            : result;
        if (serverGraded) {
            stepState.attemptsUsed = Number.isFinite(Number(result.attempts_used))
                ? Number(result.attempts_used)
                : stepState.attemptsUsed + (regrade ? 0 : 1);
            stepState.maxAttempts = Number.isFinite(Number(result.max_attempts))
                ? Number(result.max_attempts)
                : (2 + getTeacherExtraAttemptsForCurrentQuestion());
        } else {
            if (!regrade) stepState.attemptsUsed += 1;
            stepState.maxAttempts = 2 + getTeacherExtraAttemptsForCurrentQuestion();
        }
        if (stepState.firstAttemptCorrect === null || (!serverGraded && pValueChanged && firstText)) {
            stepState.firstAttemptCorrect = firstResult.passed;
            stepState.frqFirstScore = firstResult.score_code === 'E' ? 1 : firstResult.score_code === 'P' ? 0.5 : 0;
            stepState.frqFirstText = firstText || text;
        }
        stepState.frqResult = result;
        stepState.frqCheckedText = text;
        stepState.frqCheckedPVal = studentPVal;
        stepState.resolved = serverGraded
            ? Boolean(result.resolved)
            : (result.passed || stepState.attemptsUsed >= stepState.maxAttempts);
        stepState.earnedCredit = serverGraded ? Boolean(result.earned_credit) : result.passed;
        updateCurrentTopicName();
        updateStageBlueprint(idx, state.selectedTopic);
        currentQuestionAnswers[idx] = text;
        const isTest = activeTaskState.active && activeTaskState.taskType === 'test';
        showFrqResult(idx, !isTest);
        showStageInputWarning(idx, '');
        textarea.disabled = stepState.resolved;
        button.disabled = stepState.resolved;
        const box = document.getElementById(`stage-box-${idx}`);
        const statusEl = document.getElementById(`stage-status-${idx}`);
        if (!isTest && stepState.resolved) {
            if (box) box.className = result.passed ? 'stage-box completed' : 'stage-box revealed';
            if (statusEl) {
                statusEl.innerHTML = result.passed
                    ? '<span class="stage-status-pill stage-status-correct"><span aria-hidden="true">&#10004;</span> Correct</span>'
                    : '<span class="stage-status-pill stage-status-incorrect"><span aria-hidden="true">&#10008;</span> No attempts remaining</span>';
            }
            if (typeof setControlFeedbackState === 'function') {
                setControlFeedbackState(textarea, result.passed ? 'correct' : 'incorrect', { showBadge: !result.passed });
            }
            unlockNextStage(idx);
        } else {
            if (!stepState.resolved) {
                if (box) box.className = 'stage-box active retry-needed';
                if (statusEl) {
                    statusEl.innerHTML = '<span class="stage-status-pill stage-status-retry"><span aria-hidden="true">&#10008;</span> Revise — Try Again</span>';
                }
                if (typeof setControlFeedbackState === 'function') {
                    setControlFeedbackState(textarea, 'retry');
                }
            }
            captureTaskQuestionState();
            if (supportsLiveTaskDraft()) {
                if (typeof queueSaveTestDraft === 'function') queueSaveTestDraft();
                else if (typeof saveTestDraftToServer === 'function') saveTestDraftToServer();
            }
        }
        return true;
    } catch (error) {
        showStageInputWarning(idx, error.message || 'Could not evaluate the conclusion.');
        button.disabled = false;
        return false;
    } finally {
        activeTaskState.isVerifying = false;
    }
}

function replaceFrqShorthand(input) {
    if (!input) return;
    const prefix = input.value.slice(0, input.selectionStart || 0);
    const regressionSymbols = getRegressionNotationSymbols();
    const replacements = [
        [/\bmudiff(?=[\s:=<>!≠≤≥.,;)\-+*/])/gi, 'μ_diff'],
        [/\bxbardiff(?=[\s:=<>!≠≤≥.,;)\-+*/])/gi, 'x̄_diff'],
        [/\b(?:chi2|chisq)(?=[\s:=<>!≠≤≥.,;)\-+*/])/gi, 'χ²'],
        [/\bbeta0(?=[\s:=<>!≠≤≥.,;)\-+*/])/gi, regressionSymbols.populationIntercept],
        [/\bbeta1(?=[\s:=<>!≠≤≥.,;)\-+*/])/gi, regressionSymbols.populationSlope],
        [/\bh0(?=[\s:=.,;)])/gi, 'H₀'],
        [/\bho(?=\s*[:=])/gi, 'H₀'],
        [/\bha(?=\s*[:=])/gi, 'Hₐ'],
        [/\bphat(?=[\s:=<>!≠≤≥.,;)\d_\-+*/])/gi, 'p̂'],
        [/\bxbar(?=[\s:=<>!≠≤≥.,;)\d_\-+*/])/gi, 'x̄'],
        [/\bmu(?=[\s:=<>!≠≤≥.,;)\d_\-+*/])/gi, 'μ'],
        [/\balpha(?=[\s:=<>!≠≤≥.,;)\-+*/])/gi, 'α'],
        [/\bsqrt\s*\(/gi, '√('], [/\+\-/g, '±'], [/\^2(?!\d)/g, '²'], [/\^3(?!\d)/g, '³'],
        [/!=/g, '≠'], [/\s*<=\s*/g, '≤'], [/\s*>=\s*/g, '≥'], [/~=/g, '≈']
    ];
    let value = input.value;
    let caretPrefix = prefix;
    replacements.forEach(([pattern, replacement]) => {
        value = value.replace(pattern, replacement);
        caretPrefix = caretPrefix.replace(pattern, replacement);
    });
    if (value !== input.value) {
        input.value = value;
        input.setSelectionRange(caretPrefix.length, caretPrefix.length);
    }
}

function insertFrqSymbol(input, symbol) {
    const start = input.selectionStart ?? input.value.length;
    const end = input.selectionEnd ?? start;
    input.setRangeText(symbol, start, end, 'end');
    input.focus();
    input.dispatchEvent(new Event('input', { bubbles: true }));
}

function insertFrqEquation(mathfield, responseInput, status) {
    const latex = mathfield.getValue();
    if (!latex.trim()) {
        status.textContent = 'Enter an equation first.';
        mathfield.focus();
        return false;
    }

    try {
        if (typeof latexToMathJs !== 'function' || typeof math === 'undefined') {
            throw new Error('The equation evaluator is unavailable.');
        }
        const toReadableExpression = expression => expression
            .replace(/\(\(([^()]+)\)\/\(([^()]+)\)\)/g, '$1/$2')
            .replace(/\bsqrt\(/g, '√(')
            .replace(/([0-9)])([+\-*/])(?=[0-9(])/g, '$1 $2 ');
        const plusMinusParts = latex.split(/\\pm/);
        let readableExpression;
        let resultText;
        if (plusMinusParts.length === 2) {
            const centerExpression = latexToMathJs(plusMinusParts[0]);
            const marginExpression = latexToMathJs(plusMinusParts[1]);
            const center = math.evaluate(centerExpression);
            const margin = math.evaluate(marginExpression);
            if (typeof center !== 'number' || !Number.isFinite(center)
                || typeof margin !== 'number' || !Number.isFinite(margin)) {
                throw new Error('Enter an equation with a finite numeric result.');
            }
            const interval = [center - Math.abs(margin), center + Math.abs(margin)]
                .map(value => Number(value.toPrecision(10)));
            readableExpression = `${toReadableExpression(centerExpression)} ± ${toReadableExpression(marginExpression)}`;
            resultText = `(${interval[0]}, ${interval[1]})`;
        } else {
            if (plusMinusParts.length > 2) {
                throw new Error('Use one ± symbol per equation.');
            }
            const expression = latexToMathJs(latex);
            const result = math.evaluate(expression);
            if (typeof result !== 'number' || !Number.isFinite(result)) {
                throw new Error('Enter an equation with a finite numeric result.');
            }
            readableExpression = toReadableExpression(expression);
            resultText = Number(result.toPrecision(10));
        }
        const line = `${readableExpression} = ${resultText}`;
        const start = responseInput.selectionStart ?? responseInput.value.length;
        const end = responseInput.selectionEnd ?? start;
        const before = responseInput.value.slice(0, start);
        const after = responseInput.value.slice(end);
        const prefix = before && !before.endsWith('\n') ? '\n' : '';
        const suffix = after && !after.startsWith('\n') ? '\n' : '';
        responseInput.setRangeText(`${prefix}${line}${suffix}`, start, end, 'end');
        responseInput.dispatchEvent(new Event('input', { bubbles: true }));
        mathfield.setValue('');
        status.textContent = '';
        responseInput.focus();
        return true;
    } catch (error) {
        status.textContent = error.message || 'Could not evaluate this equation.';
        mathfield.focus();
        return false;
    }
}

function insertFrqInlineCalculation(input) {
    const start = input.selectionStart ?? input.value.length;
    const end = input.selectionEnd ?? start;
    if (start !== end) return false;

    const lineStart = input.value.lastIndexOf('\n', start - 1) + 1;
    const lineEndIndex = input.value.indexOf('\n', start);
    const lineEnd = lineEndIndex === -1 ? input.value.length : lineEndIndex;
    if (input.value.slice(start, lineEnd).trim()) return false;

    const linePrefix = input.value.slice(lineStart, start);
    const previousEquals = linePrefix.lastIndexOf('=');
    const expression = linePrefix.slice(previousEquals + 1).trim();
    if (!expression) return false;

    const plusMinusParts = expression.split('±');
    if (plusMinusParts.length === 2) {
        const center = evaluateMathInput(plusMinusParts[0]);
        const margin = evaluateMathInput(plusMinusParts[1]);
        if (!Number.isFinite(center) || !Number.isFinite(margin)) return false;
        const values = [center - Math.abs(margin), center + Math.abs(margin)]
            .map(value => Number(value.toPrecision(10)));
        input.setRangeText(`= (${values[0]}, ${values[1]})`, start, end, 'end');
        input.dispatchEvent(new Event('input', { bubbles: true }));
        return true;
    }

    const result = evaluateMathInput(expression);
    if (!Number.isFinite(result)) return false;
    input.setRangeText(`= ${Number(result.toPrecision(10))}`, start, end, 'end');
    input.dispatchEvent(new Event('input', { bubbles: true }));
    return true;
}

function updateFrqGuidance() {
    const checklist = document.getElementById('frq-guidance-checklist');
    if (!checklist) return;
    const mode = getActiveGuidanceMode();
    checklist.hidden = mode !== 'walkthrough' &&
        !(mode === 'error_blueprint' && currentFrqAttemptCount > 0 && !currentFrqEvaluation?.passed);
}

function renderFullFrqUI(container) {
    if (!pendingActiveSessionRestore) {
        currentFrqAttemptCount = activeTaskState.active
            ? (activeTaskState.questionsState[activeTaskState.currentIndex - 1]?.frqAttemptsUsed || 0)
            : 0;
        currentFrqEvaluation = null;
    }
    container.classList.add('full-frq-workspace');
    container.style.display = 'grid';
    const checklist = document.createElement('section');
    checklist.id = 'frq-guidance-checklist';
    checklist.className = 'step-blueprint';
    checklist.style.gridColumn = '1 / -1';
    checklist.textContent = currentProblem.type === 'custom_frq'
        ? (currentProblem.data?.komorebi_hint
            ? `☀️ Komorebi: ${currentProblem.data.komorebi_hint}`
            : '☀️ Komorebi: Write a clear, complete response in context and justify your reasoning.')
        : currentProblem.type === 'frq_eda_graphs'
        ? '☀️ Komorebi: Describe shape and unusual features, center, spread, and context.'
        : currentProblem.type === 'frq_study_design'
        ? '☀️ Komorebi: Identify the design, address bias/control, and justify both generalization (random sample) and causation (random assignment) in context.'
        : currentProblem.type === 'frq_probability'
        ? '☀️ Komorebi: Compute marginal, joint, and conditional probabilities, compare P(A|B) with P(A) to justify independence, and interpret in context.'
        : '☀️ Komorebi: State the parameter and question; plan the procedure and conditions; show calculations; conclude in context.';
    const frqAttempts = document.createElement('div');
    frqAttempts.id = 'frq-attempts-badge';
    frqAttempts.className = 'attempts-badge frq-attempts-badge';
    frqAttempts.setAttribute('aria-live', 'polite');
    updateAttemptsBadge(frqAttempts, currentFrqAttemptCount, getFrqMaxAttempts());
    container.appendChild(frqAttempts);
    container.appendChild(checklist);
    updateFrqGuidance();
    const toolbarRow = document.createElement('div');
    toolbarRow.className = 'frq-notation-toolbar';
    const symbolBar = document.createElement('div');
    symbolBar.className = 'frq-symbol-bar';
    const regressionSymbols = getRegressionNotationSymbols();
    new Set([
        'p', 'p̂', 'μ', 'x̄', 'μ_diff', 'x̄_diff', 'p₁ - p₂', 'μ₁ - μ₂',
        regressionSymbols.populationSlope, regressionSymbols.populationIntercept,
        'χ²', 'H₀', 'Hₐ', 'α', '≠', '≤', '≥', '≈'
    ]).forEach(symbol => {
        const pill = document.createElement('button');
        pill.type = 'button';
        pill.className = 'frq-symbol-pill';
        pill.textContent = symbol;
        pill.addEventListener('click', () => {
            const input = document.activeElement?.matches('.frq-text-input')
                ? document.activeElement : container.querySelector('.frq-text-input:not(:disabled)');
            if (input) insertFrqSymbol(input, symbol);
        });
        symbolBar.appendChild(pill);
    });

    const equationBuilder = document.createElement('div');
    equationBuilder.id = 'frq-equation-builder';
    equationBuilder.className = 'frq-equation-builder';
    equationBuilder.setAttribute('aria-label', '2D Equation Builder');
    const mathfield = document.createElement('math-field');
    mathfield.id = 'frq-mathfield';
    mathfield.className = 'question-mathfield frq-equation-mathfield';
    trackAnswerControl(mathfield);
    mathfield.setAttribute('virtual-keyboard-mode', 'manual');
    mathfield.setAttribute('aria-label', 'Enter a mathematical expression');
    const equationStatus = document.createElement('span');
    equationStatus.className = 'frq-equation-status';
    equationStatus.setAttribute('aria-live', 'polite');
    const insertBuilderSymbol = (label, latex, accessibleLabel = label) => {
        const button = document.createElement('button');
        button.type = 'button';
        button.className = 'frq-equation-button';
        button.textContent = label;
        button.setAttribute('aria-label', accessibleLabel);
        button.addEventListener('click', () => {
            mathfield.executeCommand(['insert', latex]);
            mathfield.focus();
            equationStatus.textContent = '';
        });
        equationBuilder.appendChild(button);
    };
    equationBuilder.appendChild(mathfield);
    insertBuilderSymbol('√', '\\sqrt{#0}', 'Insert square root');
    insertBuilderSymbol('a/b', '\\frac{#?}{#?}', 'Insert fraction');
    insertBuilderSymbol('±', '\\pm', 'Insert plus or minus');
    const insertEquation = document.createElement('button');
    insertEquation.type = 'button';
    insertEquation.className = 'frq-equation-button frq-equation-insert';
    insertEquation.textContent = 'Insert (=)';
    insertEquation.addEventListener('click', () =>
        insertFrqEquation(mathfield, document.getElementById('frq-response-input'), equationStatus)
    );
    equationBuilder.appendChild(insertEquation);
    equationBuilder.appendChild(equationStatus);
    mathfield.addEventListener('keydown', event => {
        if (event.key === 'Enter') {
            event.preventDefault();
            insertFrqEquation(mathfield, document.getElementById('frq-response-input'), equationStatus);
        }
    });
    mathfield.addEventListener('input', () => { equationStatus.textContent = ''; });
    toolbarRow.append(symbolBar, equationBuilder);
    container.appendChild(toolbarRow);

    const responseCard = document.createElement('section');
    responseCard.className = 'frq-section-card';
    responseCard.style.gridColumn = '1 / -1';
    responseCard.innerHTML = '<h3>Free Response</h3>';
    const responseInput = document.createElement('textarea');
    responseInput.id = 'frq-response-input';
    responseInput.className = 'frq-text-input frq-do-input';
    responseInput.rows = 16;
    trackAnswerControl(responseInput);
    responseInput.addEventListener('keydown', event => {
        if (event.key === '=' && insertFrqInlineCalculation(responseInput)) {
            event.preventDefault();
        }
    });
    responseCard.appendChild(responseInput);
    container.appendChild(responseCard);

    const submit = document.createElement('button');
    submit.type = 'button';
    submit.id = 'frq-submit-full';
    submit.className = 'btn-primary';
    submit.textContent = 'Submit Full Free Response';
    registerFinalAnswerButton(submit, submitFullFrqResponse);
    currentFrqReviewSnapshot = null;
    const feedback = document.createElement('div');
    feedback.id = 'frq-full-feedback';
    feedback.setAttribute('aria-live', 'polite');
    const reviewActions = document.createElement('div');
    reviewActions.className = 'frq-review-actions';
    const reviewButton = document.createElement('button');
    reviewButton.type = 'button';
    reviewButton.id = 'frq-ask-teacher-review';
    reviewButton.className = 'btn-secondary frq-review-button';
    reviewButton.textContent = 'Ask Teacher to Review';
    reviewButton.hidden = true;
    reviewButton.addEventListener('click', () => submitFrqReviewRequest(reviewButton));
    const reviewStatus = document.createElement('div');
    reviewStatus.id = 'frq-review-status';
    reviewStatus.setAttribute('role', 'status');
    reviewStatus.setAttribute('aria-live', 'polite');
    reviewActions.append(reviewButton, reviewStatus);
    const exemplar = document.createElement('div');
    exemplar.id = 'frq-exemplar';
    exemplar.className = 'frq-exemplar';
    exemplar.hidden = true;
    const next = document.createElement('button');
    next.type = 'button';
    next.id = 'frq-next-question';
    next.className = 'btn-secondary';
    next.textContent = 'Next Question →';
    next.hidden = true;
    next.addEventListener('click', () => activeTaskState.active ? advanceToNextOrSummary() : loadProblem());
    container.append(submit, feedback, reviewActions, exemplar, next);
    container.querySelectorAll('textarea.frq-text-input').forEach(input => {
        input.addEventListener('input', () => replaceFrqShorthand(input));
        input.addEventListener('paste', () => setTimeout(() => {
            replaceFrqShorthand(input);
        }, 0));
    });
}

async function submitFrqReviewRequest(button) {
    if (button.disabled || button.dataset.requested === 'true') return;
    const snapshot = currentFrqReviewSnapshot;
    const status = document.getElementById('frq-review-status');
    if (!snapshot) {
        status.textContent = 'Submit your response before requesting a review.';
        return;
    }

    button.disabled = true;
    status.textContent = 'Sending review request…';
    try {
        let session = currentSession;
        if (supabaseClient) {
            const result = await supabaseClient.auth.getSession();
            session = result.data?.session || session;
        }
        if (!session?.access_token) {
            throw new Error('Sign in with your student account to request a teacher review.');
        }
        const response = await fetch('/api/feedback', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                Authorization: `Bearer ${session.access_token}`,
            },
            body: JSON.stringify({
                message: `Please review my FRQ submission for ${snapshot.title || snapshot.topic}.`,
                priority: 'critical',
                context: {
                    topic_id: snapshot.topic,
                    mode: 'full_frq',
                    assessment_id: activeTaskState.active ? activeTaskState.taskId : null,
                    question_index: activeTaskState.active ? activeTaskState.currentIndex : null,
                    class_id: activeTaskState.classId || activeTaskState.class_id ||
                        activeTaskState.currentBlock?.class_id || '',
                    problem_summary: String(snapshot.question || '').replace(/\s+/g, ' ').trim().slice(0, 400),
                },
                frq_review: {
                    topic: snapshot.topic,
                    title: snapshot.title,
                    question: snapshot.question,
                    response: snapshot.response,
                    score_code: snapshot.scoreCode,
                    sections: snapshot.sections,
                },
            }),
        });
        const result = await response.json().catch(() => ({}));
        if (!response.ok) {
            throw new Error(result.detail || `Could not send review request (${response.status}).`);
        }
        button.dataset.requested = 'true';
        button.textContent = 'Review Requested';
        status.textContent = `Your FRQ review request was sent to ${result.routed_to || 'your teacher'}.`;
    } catch (error) {
        status.textContent = error.message || 'Could not send review request. Please try again.';
        button.disabled = false;
    }
}

async function submitFullFrqResponse() {
    const panel = document.getElementById('multi-stage-panel');
    const feedback = document.getElementById('frq-full-feedback');
    const submit = document.getElementById('frq-submit-full');
    const responseInput = document.getElementById('frq-response-input');
    trackAnswerControl(responseInput);
    if (isUnansweredRequiredControl(responseInput)) {
        showMissingAnswerWarning([responseInput], feedback);
        return;
    }
    if (feedback.classList.contains('missing-answer-warning')) {
        feedback.className = '';
        feedback.textContent = '';
    }
    const responseText = responseInput.value;
    const payload = {
        topic: currentProblem.data?.topic,
        problem: currentProblem,
        attempt: currentFrqAttemptCount + 1,
        retry_mode: activeTaskState.active ? activeTaskState.frqRetryMode : 'revision',
        reading_difficulty: getActiveReadingDifficulty(),
        response_text: responseText,
        state_text: responseText,
        plan_text: responseText,
        do_text: responseText,
        conclude_text: responseText,
    };
    const prevSubmitLabel = submit.textContent || 'Submit Full Free Response';
    submit.disabled = true;
    submit.textContent = 'Checking…';
    try {
        let result;
        if (typeof usesServerAssessmentGrading === 'function' && usesServerAssessmentGrading()) {
            result = await gradeAssessmentOnServer({
                mode: 'full_frq',
                student_text: responseText,
                attempt: currentFrqAttemptCount + 1,
                retry_mode: payload.retry_mode,
                reading_difficulty: payload.reading_difficulty,
            });
        } else {
            const response = await fetch('/api/evaluate/frq', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(payload),
            });
            result = await response.json();
            if (!response.ok) throw new Error(result.detail || `FRQ evaluation failed (${response.status}).`);
        }
        currentFrqAttemptCount = Number.isFinite(Number(result.attempts_used))
            ? Number(result.attempts_used)
            : currentFrqAttemptCount + 1;
        const maxFrqAttempts = Number.isFinite(Number(result.max_attempts))
            ? Number(result.max_attempts)
            : getFrqMaxAttempts();
        currentFrqEvaluation = result;
        currentFrqReviewSnapshot = {
            topic: currentProblem.data?.topic || currentProblem.type || '',
            title: currentProblem.title || currentProblem.type || '',
            question: currentProblem.prompt || '',
            response: responseText,
            scoreCode: result.score_code || '',
            sections: result.sections || {},
        };
        const reviewButton = document.getElementById('frq-ask-teacher-review');
        if (reviewButton) reviewButton.hidden = false;
        updateAttemptsBadge(document.getElementById('frq-attempts-badge'),
            currentFrqAttemptCount, maxFrqAttempts);
        updateFrqGuidance();
        feedback.replaceChildren();
        const rubric = document.createElement('div');
        rubric.className = 'frq-rubric-results';
        const sectionTitles = currentProblem.type === 'frq_eda_graphs' ? {
            shape: 'Shape & Outliers',
            center: 'Center Comparison / Value',
            spread: 'Spread Comparison / Value',
            context: 'Contextual Integration'
        } : currentProblem.type === 'frq_study_design' ? {
            design: 'Study Type & Method',
            bias_control: 'Bias / Confounding & Control',
            generalization: 'Generalization to Population',
            causation: 'Cause-and-Effect Scope'
        } : currentProblem.type === 'frq_probability' ? {
            marginal_joint: 'Marginal & Joint Probability',
            conditional: 'Conditional Probability P(A | B)',
            independence: 'Independence Justification',
            context: 'Contextual Interpretation'
        } : {
            state: currentProblem.data?.is_test ? 'Parameter & Hypotheses' : 'Parameter & Confidence Level',
            plan: 'Procedure & Conditions',
            do: 'Calculations & Results',
            conclude: 'Conclusion in Context'
        };
        Object.entries(result.sections || {}).forEach(([key, item]) => {
            const row = document.createElement('section');
            row.className = 'frq-rubric-section';
            const badge = document.createElement('strong');
            const code = String(item.score_code || 'I').toUpperCase();
            const symbol = code === 'E' ? '✔' : code === 'P' ? '◐' : '✘';
            badge.className = `frq-score frq-score-${code.toLowerCase()}`;
            badge.textContent = `${symbol} ${item.label || sectionTitles[key] || key}: ${item.score_label}`;
            const note = document.createElement('p');
            note.textContent = item.feedback;
            row.append(badge, note);
            rubric.appendChild(row);
        });
        feedback.appendChild(rubric);
        showKeepPracticingButton(feedback);
        const retryMode = payload.retry_mode;
        const showExemplar = retryMode === 'one_shot' || result.passed || Boolean(result.pending_teacher_grade) || currentFrqAttemptCount >= maxFrqAttempts;
        if (!showExemplar) {
            submit.textContent = 'Revise Missed Parts and Resubmit';
            if (activeTaskState.active) {
                const index = activeTaskState.currentIndex - 1;
                const questionState = activeTaskState.questionsState[index] || {};
                questionState.problem = currentProblem;
                questionState.attempted = true;
                questionState.frqResponseText = responseText;
                questionState.frqEvaluation = result;
                questionState.frqFeedbackHtml = feedback.innerHTML;
                questionState.frqAttemptsUsed = currentFrqAttemptCount;
                questionState.frqMaxAttempts = maxFrqAttempts;
                activeTaskState.questionsState[index] = questionState;
                if (supportsLiveTaskDraft()) {
                    if (typeof queueSaveTestDraft === 'function') queueSaveTestDraft();
                    else if (typeof saveTestDraftToServer === 'function') saveTestDraftToServer();
                }
            }
            return;
        }
        const exemplar = document.getElementById('frq-exemplar');
        const hasExemplarContent = Boolean(result.exemplar && Object.values(result.exemplar).some(Boolean));
        exemplar.hidden = !hasExemplarContent;
        exemplar.replaceChildren();
        if (hasExemplarContent) {
            const exemplarHeading = document.createElement('h3');
            exemplarHeading.textContent = currentProblem.type === 'custom_frq'
                ? 'Model Response / Exemplar'
                : currentProblem.type === 'frq_eda_graphs'
                ? 'Exemplar: Describing Distributions'
                : ['frq_study_design', 'frq_probability'].includes(currentProblem.type)
                ? 'Model Response / Exemplar'
                : 'Exemplar: State, Plan, Do, Conclude';
            exemplar.appendChild(exemplarHeading);
            const exemplarSections = currentProblem.type === 'custom_frq' || ['frq_study_design', 'frq_probability'].includes(currentProblem.type)
                ? [['response', 'Model Response']]
                : currentProblem.type === 'frq_eda_graphs'
                ? [['response', 'SOCS in Context']]
                : [['state', 'State'], ['plan', 'Plan'], ['do', 'Do'], ['conclude', 'Conclude']];
            exemplarSections.forEach(([key, title]) => {
                if (!result.exemplar?.[key]) return;
                const heading = document.createElement('h4');
                heading.textContent = title;
                const text = document.createElement('p');
                text.textContent = result.exemplar[key];
                exemplar.append(heading, text);
            });
            showKeepPracticingButton(exemplar);
        }
        submit.textContent = prevSubmitLabel;
        submit.hidden = true;
        document.getElementById('frq-next-question').hidden = !activeTaskState.active;
        panel.querySelectorAll('.frq-text-input, [data-frq-number], #frq-equation-builder button')
            .forEach(input => { input.disabled = true; });
        const equationField = panel.querySelector('#frq-mathfield');
        if (equationField) equationField.readOnly = true;
        if (activeTaskState.active) {
            const index = activeTaskState.currentIndex - 1;
            const earned = Number.isFinite(Number(result.score))
                ? Number(result.score)
                : Object.values(result.sections).reduce((sum, item) =>
                    sum + (item.score_code === 'E' ? 1 : item.score_code === 'P' ? 0.5 : 0), 0) / 4;
            const previousResponse = activeTaskState.responses[index];
            activeTaskState.earnedPoints += earned - (previousResponse?.score ?? 0);
            activeTaskState.correctCount += Number(Boolean(result.passed)) - Number(Boolean(previousResponse?.correct));
            const queuedQuestion = activeTaskState.questionQueue[index];
            const blockState = activeTaskState.blockStates?.[queuedQuestion?.blockIndex];
            if (!previousResponse && blockState && ['all_hints', 'no_hints'].includes(blockState.mode)) {
                blockState.attemptsCount += 1;
                blockState.completedCount += 1;
                if (blockState.completedCount >= blockState.count) blockState.completed = true;
            }
            const questionState = activeTaskState.questionsState[index] || {};
            questionState.problem = currentProblem;
            questionState.attempted = true;
            questionState.completed = true;
            questionState.correct = Boolean(result.passed);
            questionState.score = earned;
            questionState.frqResponseText = responseText;
            questionState.frqEvaluation = result;
            questionState.frqFeedbackHtml = feedback.innerHTML;
            questionState.frqExemplarHtml = exemplar.innerHTML;
            questionState.frqDisabled = true;
            questionState.frqAttemptsUsed = currentFrqAttemptCount;
            questionState.frqMaxAttempts = maxFrqAttempts;
            activeTaskState.questionsState[index] = questionState;
            activeTaskState.responses[index] = {
                questionIndex: index + 1,
                prompt: currentProblem.prompt,
                correct: Boolean(result.passed),
                score: earned,
                breakdown: {
                    q_num: index + 1,
                    topic: activeTaskState.questionQueue[index]?.topic,
                    title: currentProblem.title
                        || activeTaskState.blocks?.[queuedQuestion?.blockIndex]?.title
                        || getTopicEntry(queuedQuestion?.topic)?.title
                        || queuedQuestion?.topic
                        || 'Free Response',
                    block_id: activeTaskState.questionQueue[index]?.blockId || null,
                    attempts_used: currentFrqAttemptCount,
                    points_earned: earned,
                    max_points: 1,
                    final_correct: Boolean(result.passed),
                    correction_eligible: !result.passed,
                    exhausted_incorrect_steps: [],
                    missed_steps: [],
                    sections: result.sections
                },
            };
            renderTaskNavigationChips();
            if (supportsLiveTaskDraft()) {
                if (typeof queueSaveTestDraft === 'function') queueSaveTestDraft();
                else if (typeof saveTestDraftToServer === 'function') saveTestDraftToServer();
            }
        }
    } catch (error) {
        feedback.textContent = error.message || 'Could not evaluate this response.';
        submit.textContent = prevSubmitLabel;
    } finally {
        submit.disabled = false;
        persistActiveSession();
    }
}

function renderMultiStageUI(topic) {
    const container = document.getElementById('multi-stage-panel');
    container.innerHTML = '';
    container.style.display = 'block';
    if (currentProblem.problem_mode === 'full_frq') {
        renderFullFrqUI(container);
        return;
    }
    const isTest = activeTaskState.active && activeTaskState.taskType === 'test';
    const isWholeQuestionTest = isTest && getActiveTestSubmissionMode() !== 'step_by_step';
    const questionState = activeTaskState.active
        ? activeTaskState.questionsState[activeTaskState.currentIndex - 1]
        : null;
    const savedStepStates = questionState?.stepAttemptStates ||
        pendingActiveSessionRestore?.problemState?.stepAttemptStates || [];
    currentStepAttemptStates = currentProblem.steps.map((step, index) => {
        const saved = savedStepStates[index];
        return {
            attemptsUsed: saved?.attemptsUsed || 0,
            maxAttempts: saved?.maxAttempts || getAllowedStepAttempts(step),
            firstAttemptCorrect: saved?.firstAttemptCorrect ?? null,
            resolved: Boolean(saved?.resolved),
            earnedCredit: Boolean(saved?.earnedCredit),
            frqEnabled: saved?.frqEnabled ?? (isFrqConclusionStep(step) && Boolean(activeTaskState.allowFrqConclusion)),
            frqResult: saved?.frqResult || null,
            frqCheckedText: saved?.frqCheckedText || '',
            frqCheckedPVal: saved?.frqCheckedPVal ?? null,
            frqFirstText: saved?.frqFirstText || '',
            frqFirstScore: saved?.frqFirstScore ?? null
        };
    });
    updateCurrentTopicName();
    const showHints = getActiveGuidanceMode() !== 'independent';

    currentProblem.steps.forEach((step, idx) => {
        const vennDefinitions = step.inputs || step.fields || [];
        const box = document.createElement('div');
        box.id = `stage-box-${idx}`;
        box.className = idx === 0 ? 'stage-box active' : 'stage-box';
        box.style.display = isWholeQuestionTest || idx === 0 ? 'block' : 'none';

        const header = document.createElement('div');
        header.className = 'stage-header';
        header.innerHTML = `<span>Step ${step.step_num}: ${step.label}</span>`;
        const status = document.createElement('span');
        status.id = `stage-status-${idx}`;
        header.appendChild(status);
        const attemptsBadge = document.createElement('span');
        attemptsBadge.id = `stage-attempts-${idx}`;
        attemptsBadge.className = 'attempts-badge';
        attemptsBadge.setAttribute('aria-live', 'polite');
        header.appendChild(attemptsBadge);
        updateAttemptsBadge(attemptsBadge, currentStepAttemptStates[idx]?.attemptsUsed || 0,
            currentStepAttemptStates[idx]?.maxAttempts || 1);

        const inputRow = document.createElement('div');
        inputRow.className = `input-row stage-input-row${step.full_width || step.input_type === 'cloze' ? ' full-width' : ''}`;
        const controlId = definition => getStageControlId(idx, definition);
        const createControl = definition => {
            const isVennRegion = Boolean(definition.venn_region);
            const isMathField = !isVennRegion && isMathComputationField(definition);
            const isSelect = !isVennRegion && isSelectDefinition(definition);
            const control = document.createElement(
                isMathField ? 'math-field' : isSelect ? 'select' : 'input'
            );
            control.id = controlId(definition);
            control.autocomplete = 'off';
            control.setAttribute(
                'aria-label',
                definition.venn_region
                    ? getVennRegionLabel(definition)
                    : definition.label || definition.id || step.label
            );
            if (isMathField) {
                control.className = 'question-mathfield';
                control.setAttribute('virtual-keyboard-mode', 'manual');
                control.readOnly = idx > 0 && !isWholeQuestionTest;
            } else {
                control.disabled = idx > 0 && !isWholeQuestionTest;
            }
            if (isSelect) {
                control.add(new Option('Choose an answer...', ''));
                const options = definition.id === 'chi-p-alpha'
                    ? [
                        { value: 'less than or equal to', label: 'less than or equal to' },
                        { value: 'greater than', label: 'greater than' }
                    ]
                    : definition.options || [];
                options.forEach(option => {
                    const symbolLabels = {
                        'p': 'p',
                        'p̂': 'p̂',
                        'μ': 'μ',
                        'x̄': 'x̄',
                        'μ_diff': 'μ_diff',
                        'x̄_diff': 'x̄_diff'
                    };
                    const label = ['parameter-symbol', 'h0-symbol', 'ha-symbol'].includes(definition.id)
                        ? symbolLabels[option.value] || option.value
                        : option.label;
                    control.add(new Option(label, option.value));
                });
                if (definition.id === 'param-context') control.style.maxWidth = 'min(440px, 100%)';
            } else if (!isMathField) {
                const isTextInput = isTextDefinition(definition);
                control.type = 'text';
                control.inputMode = isTextInput ? 'text' : 'decimal';
                control.placeholder = definition.venn_region
                    ? '0.00'
                    : definition.placeholder || step.placeholder || (isTextInput ? 'Enter answer' : '');
                if (isTextInput) {
                    control.style.width = 'min(300px, 100%)';
                } else if (definition.id === 'stage-pval') {
                    control.style.width = '110px';
                    control.style.textAlign = 'center';
                }
            }
            trackAnswerControl(control);
            return control;
        };
        const appendControl = (parent, definition) => {
            const control = createControl(definition);
            if (!control.matches('math-field')) {
                const longSelect = control.matches('select') && (
                    (topic.startsWith('chi_') && ['chi-null', 'chi-alternative'].includes(definition.id))
                    || (definition.options || []).some(option => String(option.label || '').length > 35)
                );
                if (longSelect) {
                    const wrapper = document.createElement('span');
                    wrapper.className = 'stage-long-select-wrap';
                    control.classList.add('stage-long-select');
                    const text = document.createElement('span');
                    text.className = 'stage-select-text';
                    text.setAttribute('aria-hidden', 'true');
                    wrapper.append(control, text);
                    control.addEventListener('change', () => updateLongSelectText(control));
                    parent.appendChild(wrapper);
                } else {
                    parent.appendChild(control);
                }
                return;
            }

            const wrapper = document.createElement('div');
            wrapper.className = 'math-input-wrapper';
            wrapper.appendChild(control);
            const toolbar = document.createElement('div');
            toolbar.className = 'math-micro-toolbar';
            const availableSymbols = {
                sqrt: { label: '√', title: 'Insert a square root', latex: '\\sqrt{#0}' },
                frac: { label: 'a/b', title: 'Insert a fraction', latex: '\\frac{#?}{#?}' },
                parens: { label: '( )', title: 'Insert parentheses', latex: '\\left(#0\\right)' },
                pow: { label: 'xʸ', title: 'Insert an exponent', latex: '#0^{#?}' }
            };
            const mathSymbols = definition.math_symbols || step.math_symbols || ['sqrt', 'frac', 'parens'];
            mathSymbols.map(symbolName => availableSymbols[symbolName]).filter(Boolean).forEach(symbol => {
                const button = document.createElement('button');
                button.type = 'button';
                button.className = 'btn-micro-symbol';
                button.textContent = symbol.label;
                button.title = symbol.title;
                button.setAttribute('aria-label', symbol.title);
                button.addEventListener('click', () => {
                    control.focus();
                    control.executeCommand(['insert', symbol.latex]);
                    control.focus();
                });
                toolbar.appendChild(button);
            });
            wrapper.appendChild(toolbar);
            parent.appendChild(wrapper);
            control.addEventListener('focus', () => {
                if (typeof suppressMathLiveIcons === 'function') suppressMathLiveIcons();
            });
            if (typeof suppressMathLiveIcons === 'function') suppressMathLiveIcons();
        };
        const appendComponent = (parent, componentId) => {
            const definition = step.components.find(component => component.id === componentId);
            appendControl(parent, definition);
        };
        const appendInlineComponent = (parent, componentId, className = 'stage-inline-control') => {
            const wrapper = document.createElement('span');
            wrapper.className = className;
            appendComponent(wrapper, componentId);
            parent.appendChild(wrapper);
            return wrapper;
        };
        if (step.input_type === 'parameter_definition') {
            inputRow.classList.add('stage-parameter-definition');
            if (topic === 'reg_slope_test') {
                inputRow.append('Choose the parameter definition for ');
                appendInlineComponent(inputRow, 'parameter-symbol');
                inputRow.append(': ');
                appendInlineComponent(inputRow, 'parameter-context');
            } else {
                inputRow.append('Let ');
                appendInlineComponent(inputRow, 'parameter-symbol');
                inputRow.append(' represent ');
                appendInlineComponent(inputRow, 'parameter-context').append('.');
            }
            if (step.components.some(component => component.id === 'procedure-name')) {
                inputRow.append(' Procedure: ');
                appendInlineComponent(inputRow, 'procedure-name').append('.');
            }
        } else if (step.input_type === 'hypotheses') {
            inputRow.classList.add('stage-hypothesis-lines');
            step.rows.forEach(row => {
                const line = document.createElement('div');
                line.className = 'stage-hypothesis-line';
                const label = document.createElement('strong');
                label.textContent = row.label;
                line.append(label, ' ');
                appendComponent(line, row.symbol);
                line.append(` ${row.operator || ''}`);
                if (row.operator_component) {
                    appendComponent(line, row.operator_component);
                }
                line.append(' ');
                appendComponent(line, row.value);
                inputRow.appendChild(line);
            });
        } else if (step.input_type === 'statistic_se') {
            inputRow.classList.add('stage-hypothesis-lines');
            const statisticLine = document.createElement('div');
            statisticLine.className = 'stage-hypothesis-line';
            statisticLine.append('Sample statistic: ');
            appendComponent(statisticLine, 'sample-statistic-symbol');
            appendComponent(statisticLine, 'sample-statistic-value');
            const standardErrorLine = document.createElement('div');
            standardErrorLine.className = 'stage-hypothesis-line';
            standardErrorLine.append('Standard error: ');
            appendComponent(standardErrorLine, 'standard-error');
            inputRow.append(statisticLine, standardErrorLine);
        } else if (step.input_type === 'regression_conditions') {
            inputRow.classList.add('stage-hypothesis-lines');
            step.rows.forEach(row => {
                const line = document.createElement('div');
                line.className = 'stage-hypothesis-line';
                const label = document.createElement('span');
                label.textContent = row.label;
                line.append(label);
                appendComponent(line, row.component);
                inputRow.appendChild(line);
            });
        } else if (step.input_type === 'slope_test_statistic') {
            inputRow.classList.add('stage-hypothesis-lines');
            step.rows.forEach(row => {
                const line = document.createElement('div');
                line.className = 'stat-calc-row';
                line.style.display = 'flex';
                line.style.alignItems = 'center';
                line.style.flexWrap = 'wrap';
                line.style.gap = '10px';
                line.style.marginBottom = '12px';
                line.style.width = '100%';
                const formula = document.createElement('span');
                formula.className = 'stat-calc-formula';
                formula.innerHTML = row.formula;
                line.appendChild(formula);
                appendComponent(line, row.component);
                inputRow.appendChild(line);
            });
        } else if (step.input_type === 'cloze') {
            inputRow.classList.add('stage-cloze');
            const chiHypotheses = topic.startsWith('chi_')
                && step.components.some(component => component.id === 'chi-null')
                && step.components.some(component => component.id === 'chi-alternative');
            if (chiHypotheses) {
                const rows = document.createElement('div');
                rows.className = 'stage-stacked-hypotheses';
                [['chi-null', 'H₀:'], ['chi-alternative', 'Hₐ:']].forEach(([id, label]) => {
                    const row = document.createElement('div');
                    const caption = document.createElement('label');
                    caption.htmlFor = getStageControlId(idx, step.components.find(component => component.id === id));
                    caption.textContent = label;
                    row.appendChild(caption);
                    appendComponent(row, id);
                    rows.appendChild(row);
                });
                inputRow.appendChild(rows);
            } else {
                const paragraph = document.createElement('p');
                let lastInlineControl = null;
                step.parts.forEach(part => {
                    if (part === '<br>') {
                        paragraph.appendChild(document.createElement('br'));
                        lastInlineControl = null;
                    } else if (typeof part === 'string') {
                        const punctuation = part.match(/^(\s*[.,;:!?]+)/);
                        if (lastInlineControl && punctuation) {
                            lastInlineControl.append(punctuation[1]);
                            part = part.slice(punctuation[1].length);
                        }
                        paragraph.append(part);
                    } else {
                        lastInlineControl = appendInlineComponent(
                            paragraph,
                            part.component,
                            'stage-cloze-control'
                        );
                    }
                });
                inputRow.appendChild(paragraph);
            }
        } else if (step.venn_regions || vennDefinitions.some(definition => definition.venn_region)) {
            inputRow.classList.add('venn-region-verify-row');
            vennDefinitions.forEach(definition => {
                const fallback = document.createElement('label');
                fallback.className = 'venn-region-fallback';
                fallback.appendChild(document.createTextNode(getVennRegionLabel(definition)));
                appendControl(fallback, definition);
                inputRow.appendChild(fallback);
            });
        } else if (step.input_type === 'compound') {
            inputRow.classList.add('compound');
            (step.inputs || []).forEach(definition => {
                const field = document.createElement('label');
                field.className = 'stage-compound-field';
                field.textContent = definition.label || '';
                appendControl(field, definition);
                inputRow.appendChild(field);
            });
        } else {
            appendControl(inputRow, getStageInputDefinitions(step)[0]);
        }

        renderDiagramBuilderChips(inputRow, step, idx);

        if (!isWholeQuestionTest) {
            const verifyButton = document.createElement('button');
            verifyButton.type = 'button';
            verifyButton.id = `stage-btn-${idx}`;
            verifyButton.textContent = isTest ? 'Check Step' : 'Verify Step';
            verifyButton.disabled = idx > 0;
            registerFinalAnswerButton(verifyButton, () =>
                Promise.resolve(submitStage(idx)).finally(persistActiveSession)
            );
            inputRow.appendChild(verifyButton);
        }

        let frqPanel = null;
        if (isFrqConclusionStep(step)) {
            const stepState = currentStepAttemptStates[idx];
            frqPanel = document.createElement('div');
            frqPanel.className = 'frq-conclusion-panel';
            frqPanel.hidden = !stepState.frqEnabled;
            inputRow.hidden = stepState.frqEnabled;
            const textarea = document.createElement('textarea');
            textarea.id = 'frq-conclusion-input';
            trackAnswerControl(textarea);
            textarea.rows = 3;
            textarea.placeholder = showHints
                ? 'Write your conclusion in context (compare P-value to α, state decision on H₀, and state evidence in context)...'
                : 'Write your conclusion in context...';
            textarea.style.cssText = 'display:block;width:100%;max-width:700px;margin:8px 0;';
            textarea.disabled = (idx > 0 && !isWholeQuestionTest) || stepState.resolved;
            const check = document.createElement('button');
            check.type = 'button';
            check.id = `frq-check-${idx}`;
            check.textContent = 'Check FRQ Conclusion';
            check.disabled = textarea.disabled;
            registerFinalAnswerButton(check, () =>
                Promise.resolve(submitFrqConclusion(idx)).finally(persistActiveSession)
            );
            const feedback = document.createElement('div');
            feedback.id = `frq-feedback-${idx}`;
            feedback.setAttribute('aria-live', 'polite');
            frqPanel.append(textarea, check, feedback);
        }

        const hint = document.createElement('div');
        hint.className = 'stage-hint';
        hint.textContent = step.hint || '';
        hint.hidden = !showHints;
        const reveal = document.createElement('div');
        reveal.id = `stage-reveal-${idx}`;
        reveal.className = 'revealed-msg';
        reveal.style.display = 'none';
        const inputWarning = document.createElement('div');
        inputWarning.id = `stage-input-warning-${idx}`;
        inputWarning.className = 'stage-hint';
        inputWarning.style.display = 'none';
        inputWarning.style.color = '#b45309';

        box.appendChild(header);
        box.appendChild(inputRow);
        if (frqPanel) box.appendChild(frqPanel);
        box.append(hint, inputWarning, reveal);
        container.appendChild(box);
        mountVennDiagramInputs(step, idx);
        updateStageBlueprint(idx, topic);
        triggerKaTeX(box);
    });

    if (isWholeQuestionTest) {
        const submitButton = document.createElement('button');
        submitButton.type = 'button';
        submitButton.id = 'test-submit-answer';
        submitButton.className = 'btn-primary';
        submitButton.textContent = 'Submit Answer';
        registerFinalAnswerButton(submitButton, submitTestQuestion);
        container.appendChild(submitButton);
    }
    const firstInput = currentStepAttemptStates[0]?.frqEnabled
        ? document.getElementById('frq-conclusion-input')
        : getStageControlElements(0, currentProblem.steps[0])[0];
    if (firstInput) firstInput.focus();
}

function validateProbabilityTreeInputs(step, stepIndex) {
    if (step.diagram_builder !== 'tree') return true;
    const host = document.querySelector('#problem-prompt .probability-tree-builder');
    let incomplete = false;
    getStageInputDefinitions(step).forEach(definition => {
        const control = document.getElementById(getStageControlId(stepIndex, definition));
        const missing = !control || !getStageControlValue(control).trim();
        incomplete = incomplete || missing;
        if (control) {
            const card = control.closest('.tree-branch-pill');
            if (card) {
                card.classList.toggle('tree-branch-incomplete',
                    Array.from(card.querySelectorAll('input, select'))
                        .some(field => !getStageControlValue(field).trim()));
            }
            if (missing) control.setAttribute('aria-invalid', 'true');
            else control.removeAttribute('aria-invalid');
        }
    });
    const splitButtons = host?.querySelectorAll('[data-tree-build-action]') || [];
    splitButtons.forEach(button => {
        const missing = !button.disabled;
        incomplete = incomplete || missing;
        (button.closest('.tree-stage-one-node') || button).classList.toggle('tree-branch-incomplete', missing);
    });
    if (!host || splitButtons.length !== 3) incomplete = true;
    const message = !host || splitButtons.length !== 3
        ? 'The tree builder could not be loaded. Please reload the problem.'
        : 'Build the Stage 1 split and both Stage 2 splits, then complete every branch label and probability before verifying.';
    if (incomplete && host?.closest('.problem-prompt-content')?.hidden) {
        document.querySelector('#problem-prompt .problem-prompt-toggle')?.click();
    }
    showStageInputWarning(stepIndex, incomplete ? message : '');
    return !incomplete;
}

async function submitTestQuestion() {
    if (!activeTaskState.active || activeTaskState.taskType !== 'test' || activeTaskState.isVerifying) return;
    const existingQuestionState = activeTaskState.questionsState[activeTaskState.currentIndex - 1];
    if (existingQuestionState?.completed) return;
    if (currentStepAttemptStates.length === currentProblem.steps.length &&
        currentStepAttemptStates.every(step => step.resolved)) return;

    for (const [stepIndex, step] of currentProblem.steps.entries()) {
        if (currentStepAttemptStates[stepIndex]?.resolved) continue;
        if (!validateProbabilityTreeInputs(step, stepIndex)) return;
    }
    let hasMissingAnswer = false;
    for (const [stepIndex, step] of currentProblem.steps.entries()) {
        if (currentStepAttemptStates[stepIndex]?.resolved) continue;
        const controls = getStageInputDefinitions(step).map(definition =>
            document.getElementById(getStageControlId(stepIndex, definition))
        );
        controls.forEach(trackAnswerControl);
        const missing = controls.filter(isUnansweredRequiredControl);
        if (missing.length) {
            showMissingAnswerWarning(missing, null, stepIndex);
            hasMissingAnswer = true;
        } else {
            showStageInputWarning(stepIndex, '');
        }
    }
    if (hasMissingAnswer) return;

    for (const [stepIndex, step] of currentProblem.steps.entries()) {
        if (currentStepAttemptStates[stepIndex]?.resolved) continue;
        showStageInputWarning(stepIndex, '');
        for (const definition of getStageInputDefinitions(step)) {
            const isTextField = typeof isTextDefinition === 'function'
                ? isTextDefinition(definition)
                : Boolean(definition && !definition.venn_region && (definition.type === 'text' || definition.input_type === 'text'));
            if (isSelectDefinition(definition) || isTextField || definition.type === 'frq') continue;
            const control = document.getElementById(getStageControlId(stepIndex, definition));
            const value = evaluateMathInput(getStageControlValue(control));
            if (!Number.isFinite(value)) {
                showStageInputWarning(stepIndex, 'Enter a valid number or arithmetic expression, such as 12/sqrt(16).');
                return;
            }
        }
    }
    for (const [stepIndex] of currentProblem.steps.entries()) {
        const stepState = currentStepAttemptStates[stepIndex];
        if (!stepState?.frqEnabled || stepState.resolved) continue;
        const text = document.getElementById('frq-conclusion-input').value.trim();
        const sameText = stepState.frqCheckedText === text;
        if ((!sameText || stepState.frqCheckedPVal !== getStudentPValue(stepIndex)) &&
            !(await submitFrqConclusion(stepIndex, sameText))) return;
    }

    const submittedAnswers = [];
    currentProblem.steps.forEach((step, stepIndex) => {
        const answers = {};
        getStageInputDefinitions(step).forEach(definition => {
            const control = document.getElementById(getStageControlId(stepIndex, definition));
            answers[definition.id || `answer-${stepIndex}`] = getStageControlValue(control).trim();
        });
        submittedAnswers.push({ step_num: step.step_num, answers });
    });

    const submitButton = document.getElementById('test-submit-answer');
    const prevSubmitText = submitButton?.textContent || '';
    if (submitButton) {
        submitButton.disabled = true;
        submitButton.textContent = 'Checking…';
    }
    activeTaskState.isVerifying = true;
    const questionState = activeTaskState.questionsState[activeTaskState.currentIndex - 1];
    if (questionState) questionState.attempted = true;
    const serverGraded = typeof usesServerAssessmentGrading === 'function' && usesServerAssessmentGrading();
    try {
        let serverStepsByIndex = null;
        if (serverGraded) {
            const stepAnswersPayload = {};
            currentProblem.steps.forEach((step, stepIndex) => {
                const previous = currentStepAttemptStates[stepIndex];
                if (previous?.resolved || previous?.frqEnabled) return;
                const definitions = getStageInputDefinitions(step);
                stepAnswersPayload[String(stepIndex)] = definitions.map(definition => {
                    const control = document.getElementById(getStageControlId(stepIndex, definition));
                    return control ? getStageControlValue(control).trim() : '';
                });
            });
            const serverGrade = await gradeAssessmentOnServer({
                mode: 'whole_question',
                step_answers: stepAnswersPayload
            });
            serverStepsByIndex = new Map(
                (serverGrade.steps || []).map(item => [Number(item.step_index), item])
            );
        }
        const allowReveal = shouldRevealExhaustedTestStep();
        currentStepAttemptStates = currentProblem.steps.map((step, stepIndex) => {
            const previous = currentStepAttemptStates[stepIndex] || {
                attemptsUsed: 0,
                maxAttempts: getAllowedStepAttempts(step),
                firstAttemptCorrect: null,
                resolved: false,
                earnedCredit: false,
                frqEnabled: false
            };
            if (previous.resolved) return previous;
            const definitions = getStageInputDefinitions(step);
            const controls = definitions.map(definition =>
                document.getElementById(getStageControlId(stepIndex, definition))
            );
            let stepCorrect = true;
            let maxAttempts = previous.maxAttempts || getAllowedStepAttempts(step);
            let attemptsUsed = previous.frqEnabled ? previous.attemptsUsed : (previous.attemptsUsed || 0) + 1;
            let exhausted = false;
            let resolved = false;
            let earnedCredit = false;
            let serverRevealExpected = null;
            if (serverGraded && !previous.frqEnabled) {
                const outcome = serverStepsByIndex?.get(stepIndex);
                stepCorrect = Boolean(outcome?.correct);
                attemptsUsed = Number.isFinite(Number(outcome?.attempts_used))
                    ? Number(outcome.attempts_used)
                    : (previous.attemptsUsed || 0) + 1;
                maxAttempts = Number.isFinite(Number(outcome?.max_attempts))
                    ? Number(outcome.max_attempts)
                    : maxAttempts;
                exhausted = Boolean(outcome?.exhausted);
                resolved = Boolean(outcome?.resolved);
                earnedCredit = Boolean(outcome?.earned_credit);
                serverRevealExpected = outcome?.reveal_expected ?? null;
            } else {
                for (let defIndex = 0; defIndex < definitions.length; defIndex += 1) {
                    const definition = definitions[defIndex];
                    const control = controls[defIndex];
                    const answer = getStageControlValue(control).trim();
                    if (definition.type === 'frq') {
                        stepCorrect = Boolean(previous.frqResult?.passed);
                    } else if (isSelectDefinition(definition)) {
                        if (!definition.expected.includes(answer)) stepCorrect = false;
                    } else if (
                        typeof isTextDefinition === 'function'
                            ? isTextDefinition(definition)
                            : Boolean(definition && !definition.venn_region && (definition.type === 'text' || definition.input_type === 'text'))
                    ) {
                        const normFn = typeof normalizeShortTextAnswer === 'function'
                            ? normalizeShortTextAnswer
                            : v => String(v ?? '').trim().replace(/\s+/g, ' ').toLowerCase();
                        const normAns = normFn(answer);
                        if (!normAns || !(definition.expected || []).some(exp => normFn(exp) === normAns)) {
                            stepCorrect = false;
                        }
                    } else {
                        const value = evaluateMathInput(answer);
                        const tolerance = definition.tolerance ?? step.tolerance ??
                            (definition.venn_region ? 0.005 : 0);
                        if (!Number.isFinite(value) || !definition.expected.some(
                            expected => Math.abs(value - Number(expected)) <= tolerance
                        )) {
                            stepCorrect = false;
                        }
                    }
                }
                exhausted = !stepCorrect && attemptsUsed >= maxAttempts;
                resolved = previous.frqEnabled ? Boolean(previous.resolved) : (stepCorrect || exhausted);
                earnedCredit = previous.frqEnabled ? Boolean(previous.earnedCredit) : stepCorrect;
            }
            const firstAttemptCorrect = previous.firstAttemptCorrect === null
                ? (previous.frqEnabled ? previous.firstAttemptCorrect : stepCorrect)
                : previous.firstAttemptCorrect;

            updateAttemptsBadge(document.getElementById(`stage-attempts-${stepIndex}`), attemptsUsed, maxAttempts);
            const statusEl = document.getElementById(`stage-status-${stepIndex}`);
            const box = document.getElementById(`stage-box-${stepIndex}`);
            const revealEl = document.getElementById(`stage-reveal-${stepIndex}`);
            if (!previous.frqEnabled) {
                if (stepCorrect) {
                    if (statusEl) statusEl.innerHTML = '<span class="stage-status-pill stage-status-correct"><span aria-hidden="true">&#10004;</span> Correct</span>';
                    if (box) box.className = 'stage-box completed';
                    showStageInputWarning(stepIndex, '');
                    if (revealEl) {
                        revealEl.textContent = '';
                        revealEl.style.display = 'none';
                    }
                    controls.forEach(control => {
                        if (!control) return;
                        if (typeof setControlFeedbackState === 'function') {
                            setControlFeedbackState(control, 'correct', { showBadge: false });
                        }
                        control.style.borderColor = '';
                        control.style.backgroundColor = '';
                        setStageControlDisabled(control, true);
                    });
                } else if (!exhausted) {
                    const remaining = maxAttempts - attemptsUsed;
                    if (statusEl) statusEl.innerHTML = '<span class="stage-status-pill stage-status-retry"><span aria-hidden="true">&#10008;</span> Incorrect — Try Again</span>';
                    if (box) box.className = 'stage-box active retry-needed';
                    controls.forEach(control => {
                        if (!control) return;
                        control.style.borderColor = '#d97706';
                        control.style.backgroundColor = '#fffbeb';
                        if (typeof setControlFeedbackState === 'function') {
                            setControlFeedbackState(control, 'retry', { preserveInlineColors: true });
                        }
                        setStageControlDisabled(control, false);
                    });
                    showStageInputWarning(
                        stepIndex,
                        `Incorrect — ${remaining} attempt${remaining === 1 ? '' : 's'} remaining for this step.`
                    );
                } else {
                    if (statusEl) statusEl.innerHTML = '<span class="stage-status-pill stage-status-incorrect"><span aria-hidden="true">&#10008;</span> Incorrect — No attempts remaining</span>';
                    if (box) box.className = 'stage-box revealed';
                    showStageInputWarning(stepIndex, '');
                    controls.forEach(control => {
                        if (!control) return;
                        control.style.borderColor = '#dc2626';
                        control.style.backgroundColor = '#fef2f2';
                        if (typeof setControlFeedbackState === 'function') {
                            setControlFeedbackState(control, 'incorrect', { preserveInlineColors: true });
                        }
                        setStageControlDisabled(control, true);
                    });
                    if (revealEl) {
                        const expectedToReveal = serverGraded
                            ? serverRevealExpected
                            : (allowReveal ? definitions.map(definition => definition.expected?.[0]).join(', ') : null);
                        if (expectedToReveal) {
                            revealEl.textContent = `Step answer (0 credit): ${expectedToReveal}.`;
                            revealEl.style.display = 'block';
                        } else {
                            revealEl.textContent = '';
                            revealEl.style.display = 'none';
                        }
                    }
                }
            }
            return {
                ...previous,
                attemptsUsed,
                maxAttempts,
                firstAttemptCorrect,
                resolved,
                earnedCredit
            };
        });
        currentStageIdx = Math.max(0, currentProblem.steps.length - 1);
        hadStageMistake = currentStepAttemptStates.some(step => !step.earnedCredit);
    } catch (error) {
        const feedback = document.getElementById('feedback-banner');
        if (feedback) {
            feedback.style.display = 'block';
            feedback.className = 'banner incorrect';
            feedback.textContent = error.message || 'Could not grade this question. Please try again.';
        }
        if (submitButton) {
            submitButton.disabled = false;
            if (prevSubmitText) submitButton.textContent = prevSubmitText;
        }
        return;
    } finally {
        activeTaskState.isVerifying = false;
    }

    const allResolved = currentStepAttemptStates.every(step => step.resolved);
    if (!allResolved) {
        if (submitButton) {
            submitButton.disabled = false;
            submitButton.textContent = 'Resubmit Incorrect Steps';
        }
        const feedback = document.getElementById('feedback-banner');
        if (feedback) {
            feedback.style.display = 'block';
            feedback.className = 'banner incorrect';
            feedback.textContent = 'Some steps are incorrect. Revise the highlighted step(s) and resubmit.';
        }
        captureTaskQuestionState();
        if (activeTaskState.questionsState[activeTaskState.currentIndex - 1]) {
            activeTaskState.questionsState[activeTaskState.currentIndex - 1].attempted = true;
            activeTaskState.questionsState[activeTaskState.currentIndex - 1].completed = false;
        }
        renderTaskNavigationChips();
        persistActiveSession();
        if (typeof queueSaveTestDraft === 'function') queueSaveTestDraft();
        else if (typeof saveTestDraftToServer === 'function') saveTestDraftToServer();
        return;
    }

    if (submitButton) {
        submitButton.disabled = true;
        submitButton.style.display = 'none';
    }
    const earnedStepCount = currentStepAttemptStates.reduce(
        (total, step) => total + (step.frqEnabled && step.frqResult
            ? (step.frqResult.score_code === 'E' ? 1 : step.frqResult.score_code === 'P' ? 0.5 : 0)
            : step.earnedCredit ? 1 : 0),
        0
    );
    const questionScore = currentProblem.steps.length
        ? earnedStepCount / currentProblem.steps.length
        : 0;
    updateCurrentTopicName();
    await finalizeProblem(
        currentStepAttemptStates.every(step => step.resolved && step.earnedCredit),
        submittedAnswers,
        questionScore
    );
}

async function submitStage(idx) {
    currentStageIdx = idx;
    const step = currentProblem.steps[idx];
    const stepState = currentStepAttemptStates[idx];
    if (!stepState || stepState.resolved || activeTaskState.isVerifying) return;
    if (stepState.frqEnabled) {
        await submitFrqConclusion(idx);
        return;
    }
    if (!validateProbabilityTreeInputs(step, idx)) return;
    const isTest = activeTaskState.active && activeTaskState.taskType === 'test';
    const controls = getStageInputDefinitions(step).map(definition => ({
        definition,
        control: document.getElementById(getStageControlId(idx, definition))
    }));
    controls.forEach(({ control }) => trackAnswerControl(control));
    const missing = controls
        .map(({ control }) => control)
        .filter(isUnansweredRequiredControl);
    if (missing.length) {
        showMissingAnswerWarning(missing, null, idx);
        return;
    }
    const answers = controls.map(({ control }) => getStageControlValue(control).trim());
    const isTextField = definition => typeof isTextDefinition === 'function'
        ? isTextDefinition(definition)
        : Boolean(definition && !definition.venn_region && (definition.type === 'text' || definition.input_type === 'text'));
    const normShortText = value => typeof normalizeShortTextAnswer === 'function'
        ? normalizeShortTextAnswer(value)
        : String(value ?? '').trim().replace(/\s+/g, ' ').toLowerCase();
    const numericValues = controls.map(({ definition }, index) =>
        (isSelectDefinition(definition) || isTextField(definition)) ? null : evaluateMathInput(answers[index])
    );
    if (numericValues.some((value, index) =>
        !isSelectDefinition(controls[index].definition) && !isTextField(controls[index].definition) && !Number.isFinite(value)
    )) {
        showStageInputWarning(idx, 'Enter a valid number or arithmetic expression, such as 12/sqrt(16).');
        return;
    }
    showStageInputWarning(idx, '');
    controls.forEach(({ control }) => {
        if (typeof setControlFeedbackState === 'function') {
            setControlFeedbackState(control, '');
        }
        control.style.borderColor = '';
        control.style.backgroundColor = '';
    });
    currentQuestionAnswers[idx] = controls.length > 1 ? answers : answers[0];
    const stageBtn = document.getElementById(`stage-btn-${idx}`);
    const prevStageBtnText = stageBtn?.textContent || '';
    if (stageBtn) {
        stageBtn.disabled = true;
        stageBtn.textContent = 'Checking…';
    }
    if (activeTaskState.active) {
        activeTaskState.isVerifying = true;
        const questionState = activeTaskState.questionsState[activeTaskState.currentIndex - 1];
        if (questionState) questionState.attempted = true;
    }

    const serverGraded = typeof usesServerAssessmentGrading === 'function' && usesServerAssessmentGrading();
    let isCorrect;
    let serverRevealExpected = null;
    let serverAttemptsUsed = null;
    let serverMaxAttempts = null;
    const componentResults = [];
    try {
        if (serverGraded) {
            const serverGrade = await gradeAssessmentOnServer({
                mode: 'step',
                step_index: idx,
                answers
            });
            isCorrect = Boolean(serverGrade.correct);
            if (Number.isFinite(Number(serverGrade.attempts_used))) {
                serverAttemptsUsed = Number(serverGrade.attempts_used);
            }
            if (Number.isFinite(Number(serverGrade.max_attempts))) {
                serverMaxAttempts = Number(serverGrade.max_attempts);
            }
            serverRevealExpected = serverGrade.reveal_expected ?? null;
        } else {
            isCorrect = true;
            for (let inputIndex = 0; inputIndex < controls.length; inputIndex += 1) {
                const { definition } = controls[inputIndex];
                const answer = answers[inputIndex];
                let componentCorrect;
                if (isSelectDefinition(definition)) {
                    componentCorrect = definition.expected.some(expected => String(expected) === answer);
                } else if (isTextField(definition)) {
                    const normAns = normShortText(answer);
                    componentCorrect = Boolean(normAns) && (definition.expected || []).some(
                        expected => normShortText(expected) === normAns
                    );
                } else {
                    const value = numericValues[inputIndex];
                    const tolerance = definition.tolerance ?? step.tolerance ?? 0.005;
                    componentCorrect = Number.isFinite(value) && definition.expected.some(
                        expected => Number.isFinite(Number(expected))
                            && Math.abs(value - Number(expected)) <= tolerance
                    );
                }
                if (!isSelectDefinition(definition) && !isTextField(definition) && !isTest) {
                    updateEvaluationDisplay(
                        controls[inputIndex].control,
                        answer,
                        numericValues[inputIndex],
                        componentCorrect
                    );
                }
                componentResults.push(componentCorrect);
                isCorrect = componentCorrect && isCorrect;
            }
        }
    } catch (error) {
        showStageInputWarning(idx, error.message || 'Could not grade this step. Please try again.');
        if (stageBtn) {
            stageBtn.disabled = false;
            if (prevStageBtnText) stageBtn.textContent = prevStageBtnText;
        }
        return;
    } finally {
        activeTaskState.isVerifying = false;
    }
    stepState.attemptsUsed = serverAttemptsUsed !== null ? serverAttemptsUsed : (stepState.attemptsUsed + 1);
    if (serverMaxAttempts !== null) {
        stepState.maxAttempts = serverMaxAttempts;
    }
    if (stepState.firstAttemptCorrect === null) {
        stepState.firstAttemptCorrect = isCorrect;
    }
    updateAttemptsBadge(document.getElementById(`stage-attempts-${idx}`),
        stepState.attemptsUsed, stepState.maxAttempts);
    const statusEl = document.getElementById(`stage-status-${idx}`);
    const box = document.getElementById(`stage-box-${idx}`);
    const revealEl = document.getElementById(`stage-reveal-${idx}`);
    const stageInputs = getStageControlElements(idx, step);
    if (isCorrect) {
        stepState.resolved = true;
        stepState.earnedCredit = true;
        updateCurrentTopicName();
        updateStageBlueprint(idx, state.selectedTopic);
        revealEl.textContent = '';
        revealEl.style.display = 'none';
        statusEl.innerHTML = '<span class="stage-status-pill stage-status-correct"><span aria-hidden="true">&#10004;</span> Correct</span>';
        box.className = 'stage-box completed';
        stageInputs.forEach(control => {
            if (typeof setControlFeedbackState === 'function') {
                setControlFeedbackState(control, 'correct', { showBadge: false });
            }
            setStageControlDisabled(control, true);
        });
        if (stageBtn) {
            if (prevStageBtnText) stageBtn.textContent = prevStageBtnText;
            stageBtn.disabled = true;
        }
        unlockNextStage(idx);
        return;
    }

    if (stepState.attemptsUsed < stepState.maxAttempts) {
        hadStageMistake = true;
        updateStageBlueprint(idx, state.selectedTopic);
        controls.forEach(({ control, definition }, index) => {
            if (isTest) {
                control.style.borderColor = '#d97706';
                control.style.backgroundColor = '#fffbeb';
                if (typeof setControlFeedbackState === 'function') {
                    setControlFeedbackState(control, 'retry', { preserveInlineColors: true });
                }
            } else if (controls.length > 1 && isSelectDefinition(definition)) {
                control.style.borderColor = '#f59e0b';
                control.style.backgroundColor = '#fffbeb';
                if (typeof setControlFeedbackState === 'function') {
                    setControlFeedbackState(control, 'retry', { preserveInlineColors: true });
                }
            } else if (controls.length > 1) {
                const itemCorrect = Boolean(componentResults[index]);
                control.style.borderColor = itemCorrect ? '#0f766e' : '#dc2626';
                control.style.backgroundColor = itemCorrect ? '#ecfdf5' : '#fef2f2';
                if (typeof setControlFeedbackState === 'function') {
                    setControlFeedbackState(control, itemCorrect ? 'correct' : 'incorrect', { preserveInlineColors: true });
                }
            } else {
                control.style.borderColor = '#dc2626';
                control.style.backgroundColor = '#fef2f2';
                if (typeof setControlFeedbackState === 'function') {
                    setControlFeedbackState(control, 'incorrect', { preserveInlineColors: true });
                }
            }
        });
        const remaining = stepState.maxAttempts - stepState.attemptsUsed;
        statusEl.innerHTML = '<span class="stage-status-pill stage-status-retry"><span aria-hidden="true">&#10008;</span> Incorrect — Try Again</span>';
        box.className = 'stage-box active retry-needed';
        revealEl.style.display = 'none';
        stageInputs.forEach(control => setStageControlDisabled(control, false));
        if (stageBtn) {
            stageBtn.disabled = false;
            if (prevStageBtnText) stageBtn.textContent = prevStageBtnText;
        }
        showStageInputWarning(
            idx,
            `Incorrect — ${remaining} attempt${remaining === 1 ? '' : 's'} remaining for this step.`
        );
        captureTaskQuestionState();
        if (supportsLiveTaskDraft()) {
            if (activeTaskState.questionsState[activeTaskState.currentIndex - 1]) {
                activeTaskState.questionsState[activeTaskState.currentIndex - 1].attempted = true;
            }
            renderTaskNavigationChips();
            if (typeof queueSaveTestDraft === 'function') queueSaveTestDraft();
            else if (typeof saveTestDraftToServer === 'function') saveTestDraftToServer();
        }
        return;
    }

    stepState.resolved = true;
    stepState.earnedCredit = false;
    hadStageMistake = true;
    updateCurrentTopicName();
    updateStageBlueprint(idx, state.selectedTopic);
    controls.forEach(({ control, definition }, index) => {
        if (!control) return;
        const showPerComponent = !isTest && !serverGraded && controls.length > 1 && !isSelectDefinition(definition);
        const itemState = showPerComponent
            ? (componentResults[index] ? 'correct' : 'incorrect')
            : 'incorrect';
        control.style.borderColor = itemState === 'correct' ? '#0f766e' : '#dc2626';
        control.style.backgroundColor = itemState === 'correct' ? '#ecfdf5' : '#fef2f2';
        if (typeof setControlFeedbackState === 'function') {
            setControlFeedbackState(control, itemState, { preserveInlineColors: true });
        }
    });
    statusEl.innerHTML = isTest
        ? '<span class="stage-status-pill stage-status-incorrect"><span aria-hidden="true">&#10008;</span> Incorrect — No attempts remaining</span>'
        : '<span class="stage-status-pill stage-status-incorrect"><span aria-hidden="true">&#10008;</span> No attempts remaining</span>';
    box.className = 'stage-box revealed';
    showStageInputWarning(idx, '');
    if (serverGraded) {
        if (serverRevealExpected) {
            revealEl.textContent = `Step answer (0 credit): ${serverRevealExpected}. Continue to the next step.`;
            revealEl.style.display = 'block';
        } else {
            revealEl.textContent = '';
            revealEl.style.display = 'none';
        }
    } else if (isTest && !shouldRevealExhaustedTestStep()) {
        revealEl.textContent = '';
        revealEl.style.display = 'none';
    } else {
        const expected = controls
            .map(({ definition }) => definition.expected?.[0])
            .join(', ');
        revealEl.textContent = isTest
            ? `Step answer (0 credit): ${expected}. Continue to the next step.`
            : `Expected answer: ${expected}. Continue to the next step.`;
        revealEl.style.display = 'block';
    }
    stageInputs.forEach(control => setStageControlDisabled(control, true));
    if (stageBtn) {
        if (prevStageBtnText) stageBtn.textContent = prevStageBtnText;
        stageBtn.disabled = true;
    }
    unlockNextStage(idx);
}

function showStageInputWarning(idx, message) {
    const warning = document.getElementById(`stage-input-warning-${idx}`);
    if (!warning) return;
    warning.textContent = message;
    warning.classList.toggle('missing-answer-warning', message === missingAnswerMessage);
    warning.style.display = message ? 'block' : 'none';
}

function unlockNextStage(idx) {
    currentStageIdx = Math.min(idx + 1, currentProblem.steps.length - 1);
    if (idx + 1 < currentProblem.steps.length) {
        const nextBox = document.getElementById(`stage-box-${idx + 1}`);
        nextBox.className = 'stage-box active';
        nextBox.style.display = 'block';
        updateStageBlueprint(idx + 1, state.selectedTopic);
        triggerKaTeX(nextBox);
        const nextInput = currentStepAttemptStates[idx + 1]?.frqEnabled
            ? nextBox.querySelector('textarea')
            : nextBox.querySelector('input, select, math-field');
        const nextBtn = document.getElementById(`stage-btn-${idx + 1}`);
        nextBox.querySelectorAll('input, select, math-field, textarea').forEach(input => setStageControlDisabled(input, false));
        if (nextBtn) nextBtn.disabled = false;
        const frqButton = document.getElementById(`frq-check-${idx + 1}`);
        if (frqButton) frqButton.disabled = false;
        if (nextInput) nextInput.focus();
        captureTaskQuestionState();
        renderTaskNavigationChips();
        updateCoachAvailability();
        if (supportsLiveTaskDraft()) {
            if (typeof queueSaveTestDraft === 'function') queueSaveTestDraft();
            else if (typeof saveTestDraftToServer === 'function') saveTestDraftToServer();
        }
    } else {
        finalizeProblem(
            currentStepAttemptStates.every(step => step.resolved && step.earnedCredit),
            currentQuestionAnswers.slice()
        );
    }
}

async function submitSingleAnswer() {
    if (activeTaskState.active && activeTaskState.isVerifying) return;
    const input = document.getElementById('answer-input');
    trackAnswerControl(input);
    const feedback = document.getElementById('feedback-banner');
    if (isUnansweredRequiredControl(input)) {
        showMissingAnswerWarning([input], feedback);
        return;
    }
    if (feedback.classList.contains('missing-answer-warning')) {
        feedback.className = 'banner';
        feedback.textContent = '';
        feedback.style.display = 'none';
    }
    const rawVal = input.value.trim();

    const userVal = evaluateMathInput(rawVal);
    if (!Number.isFinite(userVal)) {
        const feedback = document.getElementById('feedback-banner');
        feedback.className = 'banner incorrect';
        feedback.textContent = 'Enter a valid number or arithmetic expression.';
        feedback.style.display = 'block';
        return;
    }
    const submitBtn = document.getElementById('submit-btn');
    const prevSubmitText = submitBtn?.textContent || '';
    if (submitBtn) {
        submitBtn.disabled = true;
        submitBtn.textContent = 'Checking…';
    }
    if (activeTaskState.active) {
        activeTaskState.isVerifying = true;
        const questionState = activeTaskState.questionsState[activeTaskState.currentIndex - 1];
        if (questionState) questionState.attempted = true;
    }
    let data;
    try {
        if (typeof usesServerAssessmentGrading === 'function' && usesServerAssessmentGrading()) {
            data = await gradeAssessmentOnServer({
                mode: 'single',
                user_answer: rawVal
            });
        } else {
            const res = await fetch('/api/verify', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    user_answer: userVal,
                    expected_answers: currentProblem.expected_answers,
                    tolerance: currentProblem.tolerance
                })
            });
            data = await res.json();
        }
    } catch (error) {
        feedback.className = 'banner incorrect';
        feedback.textContent = error.message || 'Could not grade this answer. Please try again.';
        feedback.style.display = 'block';
        if (submitBtn) {
            submitBtn.disabled = false;
            if (prevSubmitText) submitBtn.textContent = prevSubmitText;
        }
        return;
    } finally {
        activeTaskState.isVerifying = false;
    }
    if (typeof setControlFeedbackState === 'function') {
        setControlFeedbackState(input, data.correct ? 'correct' : 'incorrect');
    }
    await finalizeProblem(data.correct, rawVal);

    if (submitBtn) {
        if (prevSubmitText) submitBtn.textContent = prevSubmitText;
        submitBtn.style.display = 'none';
    }
    input.disabled = true;
}

function targetedStepTopic(topic, index) {
    if (topic.startsWith('step__')) return topic;
    const targetTopic = getTopicEntry(topic)?.id || topic;
    const candidate = `step__${targetTopic}__${index + 1}`;
    return TOPIC_REGISTRY.some(item => item.id === candidate) ? candidate : null;
}

function missedMasterySteps(question) {
    if (!currentProblem.steps?.length) {
        return [{ key: question.topic, topic: question.topic, label: currentProblem.input_label || 'Question', fallback: true }];
    }
    return currentProblem.steps.flatMap((step, index) => {
        if (currentStepAttemptStates[index]?.firstAttemptCorrect === true) return [];
        const topic = targetedStepTopic(question.topic, index);
        return [{
            key: topic || `${question.topic}#${index + 1}`,
            topic: topic || question.topic,
            label: step.label || `Step ${index + 1}`,
            fallback: !topic
        }];
    });
}

function updateStageBlueprint(idx, topic) {
    const box = document.getElementById(`stage-box-${idx}`);
    const step = currentProblem.steps[idx];
    const stepState = currentStepAttemptStates[idx];
    if (!box || !stepState) return;
    box.querySelector('.step-blueprint')?.remove();
    const promptEl = document.getElementById('problem-prompt');
    const firstUnresolvedIdx = currentStepAttemptStates.findIndex(s => s && !s.resolved);
    const isActiveStep = Boolean(box.classList?.contains('active')) || idx === firstUnresolvedIdx || (firstUnresolvedIdx === -1 && idx === currentStepAttemptStates.length - 1);
    const queued = activeTaskState.questionQueue[activeTaskState.currentIndex - 1];
    const key = queued?.blueprintStepKey || targetedStepTopic(queued?.topic || '', idx) || `${queued?.topic}#${idx + 1}`;
    const guidanceMode = getActiveGuidanceMode();
    if (guidanceMode === 'independent' ||
        (guidanceMode !== 'walkthrough' && !(stepState.attemptsUsed > 0 && !stepState.earnedCredit))) {
        if (isActiveStep && window.Komorebi) {
            window.Komorebi.clearHighlights(promptEl);
        }
        return;
    }

    const match = /^step__(.+)__(\d+)$/.exec(key);
    const sourceTopic = match ? match[1] : (queued?.topic || topic || '');
    const label = match ? window.TARGETED_STEP_LABELS?.[sourceTopic]?.[Number(match[2]) - 1] || step.label : step.label;
    const text = (label || '').toLowerCase();
    const stepFields = [
        ...(Array.isArray(step.fields) ? step.fields : []),
        ...(Array.isArray(step.inputs) ? step.inputs : []),
        ...(Array.isArray(step.components) ? step.components : [])
    ];
    const stepMetadata = [
        step.label, step.hint, step.blueprint, step.formula,
        ...stepFields.flatMap(field => [field.id, field.label, field.placeholder])
    ].filter(Boolean).join(' ');
    const modelTopic = [
        sourceTopic, currentProblem.topic, currentProblem.topic_id,
        currentProblem.type, topic
    ].filter(Boolean).join(' ').toLowerCase();
    const isChi = /chi|χ²|χ2/.test(modelTopic);
    const existingGuidance = [step.blueprint, step.formula]
        .find(value => typeof value === 'string' && value.trim());
    const topicBlueprint = stepBlueprint(modelTopic, label || '', stepMetadata);
    const isInterpretStep = /interpret/.test(`${label} ${stepMetadata}`.toLowerCase()) &&
        /(?:^|[\s_])ci_|frq_ci_|interval/.test(modelTopic);
    const formulaText = (isInterpretStep || /eda_graph(?:s|_single|_compare)|drill_graph_|eda_variables/.test(modelTopic)
        ? topicBlueprint : existingGuidance || topicBlueprint || step.hint) ||
        (getStageInputDefinitions(step).some(isSelectDefinition)
            ? 'Identify the choice that fits the step and the scenario.'
            : 'Identify the quantities and procedure needed for this step.');
    const variables = /interpret/.test(`${label} ${stepMetadata}`.toLowerCase())
        ? [['C%', 'Confidence level'], ['Parameter', 'Population parameter in context'], ['(L, U)', 'Lower-to-upper interval bounds']]
        : stepBlueprintVariables(modelTopic, label || '', stepMetadata);
    if (!formulaText && !variables.length) return;

    const komorebi = window.Komorebi || null;
    const guidance = komorebi
        ? komorebi.buildGuidance({
            problem: currentProblem,
            step,
            stepState,
            modelTopic,
            label,
            stepMetadata,
            fallbackFormula: formulaText,
            fallbackVariables: variables,
            setupHelpMode: typeof getActiveSetupHelpMode === 'function' ? getActiveSetupHelpMode() : 'off'
        })
        : null;

    const blueprint = document.createElement('section');
    blueprint.className = 'step-blueprint';

    const headerRow = document.createElement('div');
    headerRow.className = 'komorebi-header';
    const brandWrap = document.createElement('span');
    brandWrap.className = 'komorebi-brand';
    const heading = document.createElement('strong');
    heading.textContent = '☀️ Komorebi';
    const subtitle = document.createElement('span');
    subtitle.className = 'komorebi-subtitle';
    subtitle.textContent = 'Clue Light';
    brandWrap.append(heading, subtitle);
    headerRow.appendChild(brandWrap);

    const clues = guidance?.clues?.length
        ? guidance.clues
        : variables.map(([symbol, description]) => ({ symbol, description, patterns: [], katexPatterns: [] }));
    const matchedIndices = (komorebi && isActiveStep && promptEl)
        ? komorebi.applyHighlights(promptEl, clues)
        : new Set();

    if (komorebi && isActiveStep && promptEl) {
        const hlToggle = document.createElement('button');
        hlToggle.type = 'button';
        hlToggle.className = 'komorebi-hl-toggle';
        const hlOn = komorebi.isHighlightsEnabled();
        hlToggle.setAttribute('aria-pressed', String(hlOn));
        hlToggle.textContent = hlOn ? '✨ Clues Lit' : '✨ Highlight Clues';
        hlToggle.title = 'Toggle color-coded clue highlights inside the problem prompt';
        hlToggle.addEventListener('click', () => {
            const next = !komorebi.isHighlightsEnabled();
            komorebi.setHighlightsEnabled(next);
            updateStageBlueprint(idx, topic);
        });
        headerRow.appendChild(hlToggle);
    }
    blueprint.appendChild(headerRow);

    if (guidance?.formulaLatex) {
        const mathBox = document.createElement('div');
        mathBox.className = 'komorebi-math-formula';
        mathBox.textContent = `\\(${guidance.formulaLatex}\\)`;
        blueprint.appendChild(mathBox);
    }

    const formula = document.createElement('div');
    formula.className = 'step-blueprint-formula';
    formula.textContent = guidance?.actionSummary || formulaText;
    blueprint.appendChild(formula);

    const badges = document.createElement('div');
    badges.className = 'step-blueprint-badges';
    const details = document.createElement('div');
    details.className = 'step-blueprint-detail';
    details.setAttribute('aria-live', 'polite');

    clues.forEach((clue, index) => {
        const badge = document.createElement('button');
        badge.type = 'button';
        badge.className = `step-blueprint-badge badge-${index % 4}`;
        if (matchedIndices.has(index) && typeof document.createTextNode === 'function') {
            const dot = document.createElement('span');
            dot.className = 'komorebi-lit-dot';
            dot.setAttribute('aria-hidden', 'true');
            badge.appendChild(dot);
            badge.appendChild(document.createTextNode(clue.symbol));
        } else {
            badge.textContent = clue.symbol;
        }
        badge.setAttribute('aria-label', `${clue.symbol}: ${clue.description}`);
        badge.title = matchedIndices.has(index)
            ? `${clue.symbol}: ${clue.description} (click to spotlight in prompt)`
            : `${clue.symbol}: ${clue.description}`;
        badge.addEventListener('click', () => {
            details.textContent = `${clue.symbol}: ${clue.description}`;
            if (komorebi && promptEl && matchedIndices.has(index)) {
                komorebi.pulseClue(promptEl, index, { scroll: true });
            }
        });
        if (komorebi && promptEl && matchedIndices.has(index)) {
            badge.addEventListener('mouseenter', () => komorebi.pulseClue(promptEl, index, { scroll: false }));
        }
        badges.appendChild(badge);
    });
    blueprint.append(badges, details);

    if (guidance?.toolTip) {
        const tip = document.createElement('div');
        tip.className = 'komorebi-tooltip-pill';
        tip.textContent = guidance.toolTip;
        blueprint.appendChild(tip);
    }

    // Teacher-controlled Level 2: Show Setup (plugged-in formula without final evaluated answer)
    if (guidance?.setupLatex && (guidance.setupStatus === 'button' || guidance.setupStatus === 'unlocked')) {
        const setupWrap = document.createElement('div');
        setupWrap.className = 'komorebi-setup-wrap';

        const setupBox = document.createElement('div');
        setupBox.className = 'komorebi-setup-box';
        const setupLabel = document.createElement('div');
        setupLabel.className = 'komorebi-setup-box-label';
        setupLabel.textContent = 'Plugged-In Setup (evaluate to find your answer)';
        const setupMath = document.createElement('div');
        setupMath.textContent = `$$${guidance.setupLatex}$$`;
        setupBox.append(setupLabel, setupMath);

        if (guidance.setupStatus === 'button') {
            setupBox.hidden = true;
            const setupBtn = document.createElement('button');
            setupBtn.type = 'button';
            setupBtn.className = 'komorebi-setup-btn';
            setupBtn.textContent = '🔍 Show Setup';
            setupBtn.setAttribute('aria-expanded', 'false');
            setupBtn.addEventListener('click', () => {
                setupBox.hidden = !setupBox.hidden;
                setupBtn.setAttribute('aria-expanded', String(!setupBox.hidden));
                setupBtn.textContent = setupBox.hidden ? '🔍 Show Setup' : 'Hide Setup';
                if (!setupBox.hidden) komorebi?.renderKaTeXSafe(setupBox);
            });
            setupWrap.append(setupBtn, setupBox);
        } else {
            setupWrap.appendChild(setupBox);
        }
        blueprint.appendChild(setupWrap);
    }

    const isTest = isChi || /(?:^|[\s_])ht_|test_stat|conclusion|slope_test/.test(modelTopic);
    const isInterval = /(?:^|[\s_])ci_|interval|slope_ci/.test(modelTopic);
    const overlayStep = isTest ? /test statistic|p.value|decision|conclusion/.test(text)
        : isInterval && /critical value|lower bound|upper bound|interval bounds/.test(text);
    if (overlayStep) {
        const metadata = currentProblem.metadata || {};
        const distribution = isChi ? 'chi2' : /mean|_t(?:_|$)|matched|slope/.test(modelTopic) ? 't' : 'normal';
        const confidence = Number(metadata.confidence);
        const alpha = isTest ? Number(metadata.alpha ?? metadata.expected_alpha)
            : confidence > 1 ? 1 - confidence / 100 : 1 - confidence;
        const alternative = metadata.alternative;
        const tail = isChi ? 'right' : alternative === '<' ? 'left'
            : alternative === '>' ? 'right' : alternative === '!=' || alternative === '≠' ? 'two' : null;
        const statisticResolved = /(?:Use test statistic|Given: Standardized Test Statistic[^=]*|Use χ²)\s*=/i
            .test(currentProblem.prompt || '') || currentProblem.steps.some((candidate, index) =>
            index <= idx && /test statistic/i.test(candidate.label || '') && currentStepAttemptStates[index]?.resolved
        );
        const overlay = document.createElement('div');
        overlay.className = 'sampling-curve-overlay';
        blueprint.appendChild(overlay);
        window.renderSamplingCurveOverlay(overlay, {
            distribution,
            region: isTest ? 'rejection' : 'capture',
            tail,
            alpha,
            df: Number(metadata.df),
            statistic: statisticResolved ? Number(metadata.stat ?? metadata.statistic ?? metadata.test_statistic) : null
        });
    }
    box.insertBefore(blueprint, box.querySelector('.stage-input-row'));
    komorebi?.renderKaTeXSafe(blueprint);
}

function isGeometricContext(topicText, stepMetadata = '') {
    return /prob_binom_geom|binomial|geometric/.test(topicText) &&
        /geom|until (?:finding )?(?:the )?first|first (?:success|defective)/i.test(
            `${stepMetadata} ${currentProblem?.prompt || ''} ${currentProblem?.title || ''}`
        );
}

function stepBlueprint(topic, label, stepMetadata = '') {
    const text = label.toLowerCase();
    const topicText = topic.toLowerCase();
    const details = `${text} ${stepMetadata.toLowerCase()}`;
    const isTwoWay = /prob_twoway|prob_marginal_joint|prob_conditional/.test(topicText);
    const isVenn = /prob_venn|prob_addition_complement/.test(topicText);

    if (/prob_tree/.test(topicText)) {
        if (/build|label|stage 1/.test(details)) {
            return 'Build the overall-event split first, then add a conditional split below each first-stage node; use the chips and calculate the missing complements.';
        }
        if (/joint|total probability/.test(details)) {
            return 'Multiply probabilities along each path to B, add those joint paths for P(B), then use P(A | B) = P(A ∩ B) / P(B).';
        }
        if (/bayes|reverse conditional/.test(details)) {
            return 'Bayes’ Rule: P(A | B) = P(A ∩ B) / P(B); P(B) is the sum of all joint paths ending in B.';
        }
        if (/interpret|independence/.test(details)) {
            return 'Independence: P(B | A) = P(B); P(A | B) means the proportion with A among outcomes where B occurs.';
        }
        return 'Complete a branch with 1 − P(B | A); joint path = multiply along its branches; P(B) = P(A ∩ B) + P(Aᶜ ∩ B).';
    }
    if (/reg_corr_estimate/.test(topicText)) {
        return 'Estimate r from the direction and strength of the linear pattern; r is unitless, unchanged by positive rescaling, and symmetric in x and y.';
    }
    if (/reg_influence_line/.test(topicText)) {
        return 'Compare the fitted slope and intercept before and after the point is added or removed; how far is it from x̄ horizontally and from the LSRL vertically?';
    }
    if (/reg_influence_fit/.test(topicText)) {
        return 'Compare linear association and residual spread before and after the data change; which feature of P* is most unusual?';
    }
    if (/reg_correlation_influence/.test(topicText)) {
        if (/contextual|synthesis/.test(details)) {
            return 'Connect the x-measurement’s distance from x̄ and the y-measurement’s distance from the LSRL to the fit change in context.';
        }
        if (/measure|geometry/.test(details)) {
            return 'Read the trend sign first, then distinguish horizontal leverage from vertical residual: which distance from x̄ or the LSRL is large?';
        }
        if (/classif|track|change|effect/.test(details)) {
            return 'Use the geometry to classify P*. Compare slope steepness by |b|, the intercept a, and the magnitude |r| before and after the change.';
        }
        return 'Measure the point’s horizontal distance from x̄ and vertical distance from the LSRL before deciding whether it is influential.';
    }
    if (/drill_graph_stats/.test(topicText) ||
        (/eda_graph(?:s|_single|_compare)/.test(topicText) && /read.*(?:center|spread)/.test(details))) {
        return 'IQR = Q3 − Q1; Range = Max − Min. Count frequencies to locate the median bin.';
    }
    if (/drill_graph_compare/.test(topicText) ||
        (/eda_graph(?:s|_single|_compare)/.test(topicText) && /context|resistance|outlier effect/.test(details))) {
        return 'Compare quartiles in context; outliers pull the mean toward the tail and can increase SD.';
    }
    if (/eda_graph(?:s|_single|_compare)|drill_graph_shape/.test(topicText)) {
        return 'Skewed → Median & IQR; Symmetric → Mean & SD.';
    }
    if (/eda_variables/.test(topicText)) {
        return 'Population → Parameter (μ, p); Sample → Statistic (x̄, p̂).';
    }
    if (isTwoWay) {
        return /conditional|independence|given|cond_prob/.test(`${topicText} ${details}`)
            ? 'Conditional: P(A | B) = P(A and B) / P(B) = (Joint Cell) / (Condition Total); Independent iff P(A | B) = P(A).'
            : 'Marginal: P(A) = (Row or Col Total) / N; Joint: P(A and B) = (Cell Count) / N.';
    }
    if (isVenn) {
        return /conditional|independence|venn_cond/.test(`${topicText} ${details}`)
            ? 'P(A | B) = P(A ∩ B) / P(B); Independent iff P(A | B) = P(A).'
            : 'P(A only) = P(A) − P(A ∩ B); P(B only) = P(B) − P(A ∩ B); P(A ∪ B) = P(A) + P(B) − P(A ∩ B); Neither = 1 − P(A ∪ B).';
    }
    if (/prob_discrete_rv/.test(topicText)) {
        return '∑ P(X = x) = 1; Mean: μ_X = E(X) = ∑ xᵢ·P(xᵢ); SD: σ_X = √[∑ (xᵢ − μ_X)²·P(xᵢ)].';
    }
    if (/rv_transform|rv_combine/.test(topicText)) {
        return 'Linear Transform (W = a + bX): μ_W = a + b·μ_X, σ_W = |b|·σ_X; Independent Sum/Diff (X ± Y): μ = μ_X ± μ_Y, σ = √(σ_X² + σ_Y²).';
    }
    if (/prob_binom_geom|binomial|geometric/.test(topicText)) {
        if (isGeometricContext(topicText, stepMetadata)) {
            return 'Geometric: P(X = k) = (1 − p)ᵏ⁻¹·p, μ = 1/p, σ = √[(1 − p)/p²].';
        }
        return 'Binomial: P(X = k) = C(n, k)·pᵏ·(1 − p)ⁿ⁻ᵏ, μ = np, σ = √(np(1 − p)).';
    }
    if (/(?:^|[\s_])(?:random|between|left_tail|right_tail|inverse|empirical_rule)(?:$|[\s_])/.test(topicText)) {
        return 'Standardize: z = (x − μ) / σ; Empirical Rule: 68% within ±1σ, 95% within ±2σ, 99.7% within ±3σ.';
    }
    if (/sampling_dist|sampling_mean|sampling_proportion/.test(topicText)) {
        return 'Sample Proportion: μ_p̂ = p, σ_p̂ = √(p(1 − p) / n); Sample Mean: μ_x̄ = μ, σ_x̄ = σ / √n.';
    }
    if (/eda_/.test(topicText)) {
        return 'IQR = Q3 − Q1; Outlier Fences: Q1 − 1.5·IQR and Q3 + 1.5·IQR; Sample SD: s_x = √[∑(xᵢ − x̄)² / (n − 1)].';
    }
    if (/chi|χ²|χ2/.test(topicText)) {
        return 'Large Counts: all expected counts Eᵢ ≥ 5; GOF: df = k − 1, Eᵢ = n·pᵢ; Two-Way: df = (r − 1)(c − 1), E = (Row Total × Col Total) / N; χ² = ∑(O − E)² / E.';
    }
    if (/(?:^|[\s_])(?:ci|ht)_|frq_(?:ci|ht)_/.test(topicText)) {
        if (/interpret/.test(details)) {
            return 'Include: Confidence level (C%), parameter in context, and lower-to-upper interval bounds — never "probability".';
        }
        if (/condition/.test(details)) {
            if (/randomization|random sample|random assignment/.test(details)) {
                return 'Randomization condition: verify that data came from a random sample or a randomized experiment.';
            }
            if (/independence|10%/.test(details)) {
                return 'Independence condition: for sampling without replacement, n must be at most 10% of N. If n > 0.10N, independence is not met because the sample is greater than 10% of the population.';
            }
            if (/normality/.test(details)) {
                return 'Normality condition: the population should be approximately normal, or n ≥ 30; for a smaller sample, check for strong skewness or outliers.';
            }
            if (isMeanProcedure(topicText)) {
                return 'Conditions: Random sample/assignment; Independence: each sample must be at most 10% of its population. If n > 0.10N, independence is not met because the sample is greater than 10% of the population. Normality: use a normal population, n ≥ 30 (CLT), or for a smaller sample, no strong skewness or outliers.';
            }
            if (/prop/.test(topicText)) {
                const isTwoSample = /2samp|two.sample/.test(topicText);
                const isTest = /(?:ht_|test)/.test(`${topicText} ${details}`);
                const largeCounts = isTest
                    ? isTwoSample
                        ? 'Large Counts: for a two-proportion test, use the pooled sample proportion to check expected successes and failures in both groups.'
                        : 'Large Counts: for a one-proportion test, check np₀ and n(1 − p₀).'
                    : isTwoSample
                        ? 'Large Counts: for a two-proportion interval, check successes and failures in each sample.'
                        : 'Large Counts: for a one-proportion interval, check x and n − x.';
                return `Conditions: Random sample/assignment; Independence: each sample must be at most 10% of its population. If n > 0.10N, independence is not met because the sample is greater than 10% of the population. ${largeCounts}`;
            }
            return 'Conditions: check randomization, independence, and the model-specific distribution requirements.';
        }
        if (/hypotheses/.test(details)) {
            return 'H₀: θ = θ₀; Hₐ: θ [<, >, ≠] θ₀. θ is the population parameter; θ₀ is its null value.';
        }
        if (/degrees of freedom/.test(details)) {
            return /2samp/.test(topicText)
                ? 'For two-sample t procedures, use the selected df method: conservative min(n₁ − 1, n₂ − 1) or Welch’s approximation.'
                : 'One-sample t procedures use df = n − 1.';
        }
        if (/critical value/.test(details)) {
            return 'A critical value is the appropriate quantile of the standard normal or t distribution for the confidence level and degrees of freedom.';
        }
        if (/margin of error|lower bound|upper bound|interval bounds|confidence interval/.test(details)) {
            return 'Confidence Interval = Estimate ± (Critical Value)·SE; Margin of Error = (Critical Value)·SE.';
        }
        if (/test statistic|standard error|sample statistic and se/.test(details)) {
            return 'Test Statistic = (Statistic − Null) / SE; for a proportion, SE = √[p₀(1 − p₀) / n]; for a mean, SE = s / √n.';
        }
        if (/decision|conclusion/.test(details)) {
            return 'Compare the P-value with α, state whether to reject H₀, and give the evidence and conclusion in the scenario’s context.';
        }
        if (/p-value/.test(details)) {
            return 'P-value = probability, under H₀, of a result at least as extreme as the observed result; compare it with α.';
        }
        if (/point estimate/.test(details)) {
            return 'The point estimate is the corresponding sample statistic used to estimate the population parameter.';
        }
        return 'Identify the population parameter, null value, and sampling distribution for this inference procedure.';
    }
    if (/reg_/.test(topicText)) {
        const { sampleIntercept, sampleSlope, populationSlope } = getRegressionNotationSymbols();
        if (/condition/.test(details)) {
            return 'Regression conditions: check a linear pattern, random/independent observations (and the 10% condition when sampling without replacement), approximately normal residuals, and roughly constant residual spread.';
        }
        if (/procedure/.test(details) && /degrees of freedom/.test(details)) {
            return 'Name the regression t-procedure and use df = n − 2 for inference about the population slope.';
        }
        if (/parameter/.test(details)) {
            return `Define the true population slope (${populationSlope}) for the contextual response and explanatory variables.`;
        }
        if (/hypotheses/.test(details)) {
            return `Slope hypotheses use the population parameter: H₀: ${populationSlope} = 0; Hₐ: ${populationSlope} [<, >, ≠] 0.`;
        }
        if (/degrees of freedom/.test(details) && /test statistic/.test(details)) {
            return `For regression slope, df = n − 2 and t = (${sampleSlope} − null slope) / SE(${sampleSlope}); under H₀ the null slope is 0.`;
        }
        if (/degrees of freedom/.test(details)) {
            return 'For inference about a regression slope, use df = n − 2.';
        }
        if (/critical value/.test(details)) {
            return 'Use the t distribution with df = n − 2 and the requested confidence level to find t*.';
        }
        if (/margin of error|interval bounds|confidence interval/.test(details)) {
            return 'Slope confidence interval: estimated slope ± t* · SE; then report the lower and upper bounds in context.';
        }
        if (/slope/.test(details) && /intercept/.test(details) && /equation|lsrl/.test(details)) {
            return `Calculate ${sampleSlope} = r · (s_y / s_x) and ${sampleIntercept} = ȳ − ${sampleSlope} · x̄, then write the equation with the contextual response and explanatory variables.`;
        }
        if (/slope/.test(details) && /intercept/.test(details)) {
            return `Calculate ${sampleSlope} = r · (s_y / s_x), then ${sampleIntercept} = ȳ − ${sampleSlope} · x̄.`;
        }
        if (/test statistic|standard error/.test(details)) {
            return `For a slope test, t = (${sampleSlope} − null slope) / SE(${sampleSlope}); under H₀ the null slope is 0.`;
        }
        if (/equation|lsrl|regression line/.test(details)) {
            return `Write ŷ for the contextual response as ${sampleIntercept} + ${sampleSlope} times the contextual explanatory variable.`;
        }
        if (/prediction/.test(details) && /residual/.test(details)) {
            return 'Substitute the contextual explanatory-variable value into the LSRL, then calculate residual = observed response − predicted response (ŷ).';
        }
        if (/prediction/.test(details)) {
            return 'Substitute the contextual explanatory-variable value into the LSRL and report the predicted contextual response (ŷ).';
        }
        if (/residual/.test(details)) {
            return 'Residual = observed contextual response − predicted contextual response (ŷ).';
        }
        if (/r.?squared|r-sq/.test(details)) {
            return 'Interpret R² as the percent of variation in the contextual response explained by its linear relationship with the contextual explanatory variable.';
        }
        if (/p-value/.test(details)) {
            return 'Find the P-value from the t distribution with df = n − 2, then compare it with α.';
        }
        if (/decision|conclusion/.test(details)) {
            return 'Compare the P-value with α, state the decision about H₀, and conclude in context about the population slope.';
        }
        if (/slope/.test(details)) {
            return `${sampleSlope} = r · (s_y / s_x); preserve the sign of r.`;
        }
        if (/intercept/.test(details)) {
            return `${sampleIntercept} = ȳ − ${sampleSlope} · x̄.`;
        }
        return `Use the contextual regression model; sample coefficients are ${sampleIntercept} and ${sampleSlope}, and slope inference uses df = n − 2.`;
    }
    if (/study_/.test(topicText)) {
        return 'Random sampling supports generalization to a population; random assignment supports cause-and-effect conclusions.';
    }
    if (/type_errors/.test(topicText)) {
        return 'Type I error: reject a true H₀ (probability α); Type II error: fail to reject a false H₀ (probability β); Power = 1 − β.';
    }
    if (/hypotheses/.test(details)) return 'H₀: θ = θ₀; Hₐ: θ [<, >, ≠] θ₀. θ is the population parameter; θ₀ is its null value.';
    if (/parameter/.test(details)) return 'θ is the population quantity in context; it describes the population, not the sample.';
    if (/condition/.test(details)) {
        if (/independence|10%/.test(details)) {
            return 'Independence condition: for sampling without replacement, n must be at most 10% of N. If n > 0.10N, independence is not met because the sample is greater than 10% of the population.';
        }
        if (/randomization|random sample|random assignment/.test(details)) {
            return 'Randomization condition: verify that data came from a random sample or a randomized experiment.';
        }
        if (/normality/.test(details)) {
            return 'Normality condition: use a normal population or n ≥ 30; for a smaller sample, check for strong skewness or outliers.';
        }
        return 'Conditions: check randomization, independence (including the 10% condition when sampling without replacement), and the model-specific Large Counts or Normality requirement.';
    }
    if (/degrees of freedom/.test(details)) return 'Degrees of freedom depend on the procedure: use n − 1 for a one-sample t procedure, n − 2 for regression slope, and (r − 1)(c − 1) for a two-way chi-square test.';
    if (/critical value/.test(details)) return 'A critical value is the appropriate quantile of the standard normal or t distribution for the confidence level and degrees of freedom.';
    if (/lower bound|upper bound|interval bounds/.test(details)) return 'Lower Bound = Estimate − Margin of Error; Upper Bound = Estimate + Margin of Error.';
    if (/margin of error/.test(details)) return 'Margin of Error = (Critical Value) × (Standard Error).';
    if (/test statistic/.test(details)) return 'Test Statistic = (Observed Statistic − Null Value) / Standard Error.';
    if (/p-value|conclusion/.test(details)) return 'P-value = probability, under H₀, of a result at least as extreme as the observed result; compare it with α.';
    if (/standard error|sample statistic and se|mean and standard error/.test(details)) return 'Standard Error = √(Sampling Variance); identify the sampling statistic and its variance for this procedure.';
    if (/point estimate/.test(details)) return 'The point estimate is the corresponding sample statistic used to estimate the population parameter.';
    if (/iqr|fences/.test(details)) return 'IQR = Q3 − Q1; lower fence = Q1 − 1.5·IQR; upper fence = Q3 + 1.5·IQR.';
    if (/five.number/.test(details)) return 'Five-number summary: minimum, Q1, median, Q3, maximum.';
    if (/sample statistics/.test(details)) return 'x̄ = ∑xᵢ/n; s_x = √[∑(xᵢ − x̄)²/(n − 1)].';
    if (/transformation/.test(details)) return 'For W = a + bX: μ_W = a + b·μ_X and σ_W = |b|·σ_X.';
    if (/combining variables/.test(details)) return 'For independent X and Y: μ_(X±Y) = μ_X ± μ_Y and σ_(X±Y) = √(σ_X² + σ_Y²).';
    if (/residual|prediction/.test(details)) {
        const { sampleIntercept, sampleSlope } = getRegressionNotationSymbols();
        return `Predicted response: ŷ_response = ${sampleIntercept} + ${sampleSlope}·(contextual explanatory variable); ` +
            'residual: e = observed response − ŷ_response.';
    }
    if (/slope|intercept|regression equation/.test(details)) {
        const { sampleIntercept, sampleSlope } = getRegressionNotationSymbols();
        return `LSRL: ŷ_response = ${sampleIntercept} + ${sampleSlope}·(contextual explanatory variable); ` +
            `${sampleSlope} = r·(s_y/s_x); ${sampleIntercept} = ȳ − ${sampleSlope}·x̄.`;
    }
    if (/missing probability/.test(details)) return 'The probabilities of all possible values sum to one: P(missing value) = 1 − ∑P(known values).';
    if (/expected value|standard deviation/.test(details)) return 'μ_X = E(X) = ∑x·P(X = x); σ_X = √[∑(x − μ_X)²·P(X = x)].';
    if (/correlation|r.squared/.test(details)) return 'R² = r²; r is the correlation and R² is the proportion of response variability explained by the linear model.';
    return '';
}

function isMeanProcedure(topicText) {
    return /mean|matched|paired|_t(?:_|$)|t_/.test(topicText) && !/prop/.test(topicText);
}

function stepBlueprintVariables(topic, label, stepMetadata = '') {
    const topicText = topic.toLowerCase();
    const details = `${label} ${stepMetadata}`.toLowerCase();
    const conditional = /conditional|independence|given|venn_cond/.test(`${topicText} ${details}`);
    if (/prob_tree/.test(topicText)) {
        return [['P(A ∩ B)', 'Joint path probability'], ['P(B)', 'Total probability over B paths'], ['P(A | B)', 'Reverse conditional probability']];
    }
    if (/reg_corr_estimate/.test(topicText)) {
        return [['r', 'Linear direction and strength'], ['x, y', 'Paired quantitative variables'], ['Units', 'Correlation is unitless']];
    }
    if (/reg_correlation_influence|reg_influence_line|reg_influence_fit/.test(topicText)) {
        return [['x̄', 'Horizontal center of the original data'], ['Leverage', 'Distance in x from x̄'], ['Residual', 'Vertical distance from the LSRL']];
    }
    if (/drill_graph_stats/.test(topicText)) {
        return [['Median', 'Middle observation'], ['IQR', 'Q3 minus Q1'], ['Range', 'Maximum minus minimum']];
    }
    if (/drill_graph_compare/.test(topicText)) {
        return [['Quartiles', 'Compare corresponding positions'], ['Mean', 'Pulled toward an outlier'], ['SD', 'Non-resistant measure of spread']];
    }
    if (/eda_graph(?:s|_single|_compare)|drill_graph_shape/.test(topicText)) {
        return [['Median', 'Resistant measure of center'], ['IQR', 'Resistant measure of spread'], ['Shape', 'Skewed or roughly symmetric']];
    }
    if (/eda_variables/.test(topicText)) {
        return [['μ / x̄', 'Population mean / sample mean'], ['p / p̂', 'Population proportion / sample proportion'], ['Variable', 'Categorical or quantitative']];
    }
    if (/prob_twoway|prob_marginal_joint|prob_conditional/.test(topicText)) {
        return conditional
            ? [['P(A|B)', 'Conditional probability'], ['P(A)', 'Marginal probability'], ['N', 'Grand total']]
            : [['N', 'Grand total'], ['P(A)', 'Marginal probability'], ['P(A ∩ B)', 'Joint probability']];
    }
    if (/prob_venn|prob_addition_complement/.test(topicText)) {
        return conditional
            ? [['P(A|B)', 'Conditional probability'], ['P(A ∩ B)', 'Intersection probability'], ['P(B)', 'Probability of event B']]
            : [['P(A)', 'Probability of event A'], ['P(B)', 'Probability of event B'], ['P(A ∩ B)', 'Intersection probability']];
    }
    if (/prob_discrete_rv/.test(topicText)) {
        return [['μ_X', 'Mean of random variable X'], ['σ_X', 'Standard deviation of X'], ['P(xᵢ)', 'Probability of value xᵢ']];
    }
    if (/rv_transform|rv_combine/.test(topicText)) {
        return [['μ_X', 'Mean of X'], ['σ_X', 'Standard deviation of X'], ['σ_Y', 'Standard deviation of Y']];
    }
    if (/prob_binom_geom|binomial|geometric/.test(topicText)) {
        return isGeometricContext(topicText, stepMetadata)
            ? [['p', 'Probability of success'], ['k', 'Trial of the first success'], ['1 − p', 'Probability of failure']]
            : [['n', 'Number of trials'], ['p', 'Probability of success'], ['k', 'Requested count']];
    }
    if (/(?:^|[\s_])(?:random|between|left_tail|right_tail|inverse|empirical_rule)(?:$|[\s_])/.test(topicText)) {
        return [['z', 'Standard score'], ['μ', 'Distribution mean'], ['σ', 'Distribution standard deviation']];
    }
    if (/sampling_dist|sampling_mean|sampling_proportion/.test(topicText)) {
        return [['p', 'Population proportion'], ['μ', 'Population mean'], ['n', 'Sample size']];
    }
    if (/eda_/.test(topicText)) {
        return [['Q1', 'First quartile'], ['Q3', 'Third quartile'], ['IQR', 'Interquartile range']];
    }
    if (/chi|χ²|χ2/.test(topicText)) {
        return [['Eᵢ', 'Expected count'], ['Oᵢ', 'Observed count'], ['df', 'Degrees of freedom']];
    }
    if (/(?:^|[\s_])(?:ci|ht)_|frq_(?:ci|ht)_/.test(topicText)) {
        if (/hypotheses/.test(details)) {
            return [['θ', 'Population parameter'], ['θ₀', 'Null value'], ['H₀', 'Null hypothesis']];
        }
        return /conditions/.test(details)
            ? (isMeanProcedure(topicText)
                ? [['n', 'Sample size'], ['N', 'Population size'], ['s / df', 'Sample standard deviation / degrees of freedom (n − 1)']]
                : [['n', 'Sample size'], ['N', 'Population size'], ['p̂', 'Sample proportion']])
            : [['SE', 'Standard error'], ['z / t', 'Standardized statistic'], ['df', 'Degrees of freedom']];
    }
    if (/reg_/.test(topicText)) {
        return [['b', 'Slope'], ['a', 'Intercept'], ['r', 'Correlation']];
    }
    if (/type_errors/.test(topicText)) {
        return [['α', 'Type I error probability'], ['β', 'Type II error probability'], ['Power', '1 − β']];
    }
    return [];
}

function bindOptionalStepButtons() {
    document.querySelectorAll('#feedback-banner .optional-step-practice').forEach(button => {
        button.onclick = async () => {
            const current = activeTaskState.questionQueue[activeTaskState.currentIndex - 1];
            const block = activeTaskState.blockStates[current?.blockIndex];
            if (!current || !block) return;
            const topic = button.dataset.topic;
            button.disabled = true;
            activeTaskState.questionQueue.splice(activeTaskState.currentIndex, 0, {
                ...current, topic, phase: 'optional', allow_hints: true,
                blueprintStepKey: button.dataset.key,
                fallback_guided: button.dataset.fallback === 'true'
            });
            activeTaskState.questionsState.splice(activeTaskState.currentIndex, 0, null);
            activeTaskState.totalQuestions = activeTaskState.questionQueue.length;
            captureTaskQuestionState();
            await loadTaskQuestion(activeTaskState.currentIndex + 1);
        };
    });
}

async function finalizeProblem(isSuccess, answer = null, questionScore = null) {
    const feedback = document.getElementById('feedback-banner');
    feedback.style.display = 'block';
    const isTest = activeTaskState.active && activeTaskState.taskType === 'test';
    const completedQuestion = activeTaskState.active
        ? activeTaskState.questionQueue[activeTaskState.currentIndex - 1]
        : null;
    const questionState = activeTaskState.active
        ? activeTaskState.questionsState[activeTaskState.currentIndex - 1]
        : null;
    if (questionState?.completed) return;
    let firstAttemptCorrectCount = 0;
    let earnedStepCount = 0;
    if (currentProblem.steps?.length) {
        firstAttemptCorrectCount = currentStepAttemptStates.reduce(
            (total, step) => total + (step.frqEnabled && step.frqFirstScore !== null
                ? step.frqFirstScore : step.firstAttemptCorrect === true ? 1 : 0),
            0
        );
        earnedStepCount = currentStepAttemptStates.reduce(
            (total, step) => total + (step.frqEnabled && step.frqResult
                ? (step.frqResult.score_code === 'E' ? 1 : step.frqResult.score_code === 'P' ? 0.5 : 0)
                : step.earnedCredit ? 1 : 0),
            0
        );
        questionScore = (isTest ? earnedStepCount : firstAttemptCorrectCount) / currentProblem.steps.length;
        isSuccess = currentStepAttemptStates.length === currentProblem.steps.length &&
            currentStepAttemptStates.every(step => step.resolved && step.earnedCredit);
    }
    if (!Number.isFinite(questionScore)) questionScore = isSuccess ? 1 : 0;
    if (isTest) {
        if (currentProblem.steps?.length) {
            if (isSuccess) {
                feedback.className = 'banner correct';
                feedback.textContent = '✔ Question complete — all steps correct. Continue to the next question.';
            } else if (earnedStepCount > 0) {
                feedback.className = 'banner';
                feedback.textContent = `Question complete — ${Number(earnedStepCount.toFixed(2))} of ${currentProblem.steps.length} steps correct. Continue to the next question.`;
            } else {
                feedback.className = 'banner incorrect';
                feedback.textContent = `✘ Question complete — 0 of ${currentProblem.steps.length} steps correct. Continue to the next question.`;
            }
        } else {
            feedback.className = isSuccess ? 'banner correct' : 'banner incorrect';
            feedback.textContent = isSuccess
                ? '✔ Correct. Continue to the next question.'
                : '✘ Incorrect. Continue to the next question.';
        }
    } else if (currentProblem.steps?.length) {
        if (activeTaskState.active) {
            feedback.className = isSuccess ? 'banner correct' : 'banner incorrect';
            feedback.textContent = isSuccess
                ? "✓ Question Complete! Click 'Next Problem' to continue."
                : "Question finished. Click 'Next Problem' to continue.";
        } else if (isSuccess) {
            feedback.className = 'banner correct';
            feedback.textContent = '✓ Problem Complete!';
        } else {
            feedback.className = 'banner incorrect';
            feedback.innerHTML = '&#10008; Problem finished with step errors.';
        }
    } else if (isSuccess) {
        feedback.className = 'banner correct';
        feedback.innerHTML = '&#10004; Problem complete! All steps solved cleanly.';
    } else {
        feedback.className = 'banner incorrect';
        feedback.innerHTML = '&#10008; Problem finished with step errors.';
    }

    const nextBtn = document.getElementById('next-btn');
    const showSolution = !isTest;
    if (showSolution && (!isSuccess || getActiveGuidanceMode() === 'independent')) {
        if (!activeTaskState.active) feedback.innerHTML += ' Full derivation:';
        const solCard = document.getElementById('solution-card');
        const solContent = document.getElementById('solution-content');
        if (currentProblem.plot_data) drawNormalDistribution(currentProblem.plot_data);
        solContent.innerHTML = currentProblem.solution;
        triggerKaTeX(solCard);
        solCard.style.display = 'block';
    }

    if (!activeTaskState.active) {
        showKeepPracticingButton(
            document.getElementById('solution-card').style.display === 'block'
                ? document.getElementById('solution-card') : feedback
        );
        document.getElementById('keep-practicing-btn').focus();
        return;
    }

    if (completedQuestion?.phase === 'optional') {
        if (questionState) {
            questionState.completed = true;
            questionState.correct = Boolean(isSuccess);
            questionState.score = questionScore;
        }
        feedback.textContent = 'Optional practice complete. Your mastery progress is unchanged.';
        captureTaskQuestionState();
        updateTaskRunnerUI();
        renderTaskNavigationChips();
        nextBtn.style.display = 'none';
        showTaskAdvanceButton();
        return;
    }

    const responseEntry = {
        questionIndex: activeTaskState.currentIndex,
        prompt: currentProblem.prompt,
        correct: Boolean(isSuccess),
        score: questionScore,
        answer,
        breakdown: buildQuestionBreakdown(
            activeTaskState.currentIndex,
            questionScore,
            currentProblem.steps?.length ? currentStepAttemptStates : [{
                attemptsUsed: 1, firstAttemptCorrect: Boolean(isSuccess), earnedCredit: Boolean(isSuccess)
            }],
            currentProblem.steps?.length || 1
        ),
        blockId: completedQuestion?.blockId || null,
        phase: completedQuestion?.phase || null
    };
    const existingRespIdx = activeTaskState.responses.findIndex(r => r && r.questionIndex === activeTaskState.currentIndex);
    if (existingRespIdx >= 0) {
        activeTaskState.responses[existingRespIdx] = responseEntry;
    } else {
        activeTaskState.responses.push(responseEntry);
    }
    if (questionState) {
        questionState.attempted = true;
        questionState.completed = true;
        questionState.correct = Boolean(isSuccess);
        questionState.score = questionScore;
        questionState.answer = answer;
    }
    activeTaskState.correctCount = activeTaskState.responses.filter(r => r && r.correct).length;
    activeTaskState.earnedPoints = activeTaskState.responses.reduce(
        (sum, r) => sum + (Number.isFinite(r?.score) ? r.score : r?.correct ? 1 : 0),
        0
    );
    if (completedQuestion?.blockId) {
        const blockIndex = completedQuestion.blockIndex;
        const blockState = activeTaskState.blockStates[blockIndex];
        const makeQuestion = (phase, allowHints, drill = null) => {
            let nextSeedFields;
            if (drill) {
                nextSeedFields = {
                    variation_mode: 'random',
                    problem_seed: null,
                    number_seed: null,
                    seedSlot: 0
                };
            } else {
                const nextSlot = Number.isInteger(blockState.generatedSlotCount)
                    ? blockState.generatedSlotCount++
                    : 1;
                nextSeedFields = {
                    variation_mode: completedQuestion.variation_mode || 'random',
                    problem_seed: completedQuestion.problem_seed || null,
                    number_seed: completedQuestion.number_seed || null,
                    seedSlot: nextSlot
                };
            }
            return {
                topic: drill?.topic || activeTaskState.blocks[blockIndex].topic,
                allow_hints: allowHints,
                blockId: completedQuestion.blockId,
                blockIndex,
                qInBlock: blockState.attemptsCount,
                mode: blockState.mode,
                phase,
                source_q: completedQuestion.source_q,
                step_label: completedQuestion.step_label,
                blueprintStepKey: drill?.key,
                fallback_guided: Boolean(drill?.fallback),
                reading_difficulty: completedQuestion.reading_difficulty || 'standard',
                guidance_mode: completedQuestion.guidance_mode,
                setup_help_mode: completedQuestion.setup_help_mode || 'off',
                allow_frq_conclusion: completedQuestion.allow_frq_conclusion,
                frq_retry_mode: completedQuestion.frq_retry_mode,
                ...nextSeedFields
            };
        };
        const discardRemainingBlockQuestions = () => {
            const retained = activeTaskState.questionQueue
                .map((question, index) => ({ question, state: activeTaskState.questionsState[index], index }))
                .filter(item => item.index < activeTaskState.currentIndex || item.question.blockIndex !== blockIndex);
            activeTaskState.questionQueue = retained.map(item => item.question);
            activeTaskState.questionsState = retained.map(item => item.state || null);
        };
        const insertBlockQuestions = questions => {
            activeTaskState.questionQueue.splice(activeTaskState.currentIndex, 0, ...questions);
            activeTaskState.questionsState.splice(activeTaskState.currentIndex, 0, ...questions.map(() => null));
        };

        if (blockState.mode === 'scaffold' || blockState.mode === 'mastery') {
            const totalSteps = currentProblem.steps?.length || 1;
            const passed = Boolean(isSuccess) || (totalSteps >= 3 && questionScore >= 0.8);
            const reqSolo = Math.min(50, Math.max(1, parseInt(blockState.requiredSoloSolves ?? blockState.requiredPasses ?? 1, 10) || 1));
            const safetyNet = blockState.safetyNetSoloAttempts ?? null;
            const maxCap = blockState.maxAttempts ?? null;
            const onSoloMiss = blockState.onSoloMiss || (blockState.mode === 'mastery' ? 'student_choice' : 'auto_hints');

            activeTaskState.blockProgress.failedUnassisted = completedQuestion.phase === 'independent' && !passed;

            if (completedQuestion.phase === 'guided') {
                if (isSuccess) {
                    blockState.firstGuidedPassed = true;
                    blockState.guidedPassed = true;
                    blockState.phase = 'independent';
                    const blockPct = Math.round(computeBlockScoreFraction(blockState) * 100);
                    feedback.innerHTML += ` Guided warm-up complete (${blockPct}% earned)! Now solve an independent problem with hints OFF.`;
                    discardRemainingBlockQuestions();
                    insertBlockQuestions([makeQuestion('independent', false)]);
                } else {
                    blockState.phase = 'guided';
                    const blockPct = Math.round(computeBlockScoreFraction(blockState) * 100);
                    feedback.innerHTML += ` Keep going (${blockPct}% earned) — solve one guided problem with hints ON before unlocking independent practice.`;
                    discardRemainingBlockQuestions();
                    insertBlockQuestions([makeQuestion('guided', true)]);
                }
            } else if (completedQuestion.phase === 'remediation') {
                if (isSuccess) {
                    blockState.phase = 'independent';
                    blockState.remediationStepTopic = null;
                    feedback.innerHTML += ' Guided refresh complete! Continue with a fresh independent problem.';
                    discardRemainingBlockQuestions();
                    insertBlockQuestions([makeQuestion('independent', false)]);
                } else {
                    blockState.phase = 'guided';
                    feedback.innerHTML += ' Review the steps and solve one guided problem to return to independent practice.';
                    discardRemainingBlockQuestions();
                    insertBlockQuestions([makeQuestion('guided', true)]);
                }
            } else {
                // Independent (Hint OFF) attempt
                blockState.soloAttemptsCount = (blockState.soloAttemptsCount || 0) + 1;
                blockState.attemptsCount = (blockState.attemptsCount || 0) + 1;

                if (passed) {
                    blockState.cleanPassesCount = (blockState.cleanPassesCount || 0) + 1;
                    if (blockState.cleanPassesCount >= reqSolo) {
                        blockState.completed = true;
                        feedback.innerHTML += ' 🎯 Problem complete — 100% earned!';
                        discardRemainingBlockQuestions();
                    } else if (safetyNet !== null && blockState.soloAttemptsCount >= safetyNet) {
                        blockState.completed = true;
                        feedback.innerHTML += ' ✔ Safety-net solo attempts complete — 100% earned!';
                        discardRemainingBlockQuestions();
                    } else if (maxCap !== null && blockState.soloAttemptsCount >= maxCap) {
                        blockState.completed = true;
                        blockState.maxAttemptsReached = true;
                        if (questionState) questionState.maxAttemptsReached = true;
                        feedback.innerHTML += ' <strong>⚠️ Max Attempts Reached for this Topic.</strong> Your earned progress has been saved.';
                        discardRemainingBlockQuestions();
                    } else {
                        blockState.phase = 'independent';
                        const blockPct = Math.round(computeBlockScoreFraction(blockState) * 100);
                        feedback.innerHTML += ` ✔ Solo solve ${blockState.cleanPassesCount} of ${reqSolo} (${blockPct}% earned)! Keep going.`;
                        discardRemainingBlockQuestions();
                        insertBlockQuestions([makeQuestion('independent', false)]);
                    }
                } else {
                    // Missed independent attempt — keep earned solo passes (cumulative!)
                    if (safetyNet !== null && blockState.soloAttemptsCount >= safetyNet) {
                        blockState.completed = true;
                        feedback.innerHTML += ' ✔ Independent safety-net attempts complete — 100% earned for persistence.';
                        discardRemainingBlockQuestions();
                    } else if (maxCap !== null && blockState.soloAttemptsCount >= maxCap) {
                        blockState.completed = true;
                        blockState.maxAttemptsReached = true;
                        if (questionState) questionState.maxAttemptsReached = true;
                        const blockPct = Math.round(computeBlockScoreFraction(blockState) * 100);
                        feedback.innerHTML = `<strong>⚠️ Max Attempts Reached for this Topic (${blockPct}% earned).</strong><br>Move on to the next section or review with your teacher.`;
                        discardRemainingBlockQuestions();
                    } else if (onSoloMiss === 'student_choice') {
                        blockState.phase = 'independent';
                        const blockPct = Math.round(computeBlockScoreFraction(blockState) * 100);
                        const passesNote = blockState.cleanPassesCount > 0
                            ? ` Your ${blockState.cleanPassesCount}/${reqSolo} solo pass${blockState.cleanPassesCount === 1 ? '' : 'es'} stay saved (${blockPct}%).`
                            : ` (${blockPct}% earned).`;
                        feedback.innerHTML += `${passesNote} Choose how you'd like to continue:`;
                        discardRemainingBlockQuestions();
                        insertBlockQuestions([makeQuestion('independent', false)]);

                        const choiceRow = document.createElement('div');
                        choiceRow.className = 'solo-miss-choice-row';
                        choiceRow.style.cssText = 'display:flex;flex-wrap:wrap;gap:8px;margin-top:10px;';

                        const hintsBtn = document.createElement('button');
                        hintsBtn.type = 'button';
                        hintsBtn.className = 'btn-secondary solo-miss-choice-hints';
                        hintsBtn.textContent = '💡 Turn Hints On (Guided Refresh)';
                        hintsBtn.addEventListener('click', () => {
                            const nextSlot = activeTaskState.questionQueue[activeTaskState.currentIndex];
                            if (nextSlot && nextSlot.blockIndex === blockIndex) {
                                nextSlot.phase = 'guided';
                                nextSlot.allow_hints = true;
                            }
                            blockState.phase = 'guided';
                            captureTaskQuestionState();
                            if (supportsLiveTaskDraft()) saveTestDraftToServer();
                            loadNextTaskQuestion();
                        });

                        const retryBtn = document.createElement('button');
                        retryBtn.type = 'button';
                        retryBtn.className = 'btn-primary solo-miss-choice-solo';
                        retryBtn.textContent = '🔁 Try Again Without Hints';
                        retryBtn.addEventListener('click', () => {
                            const nextSlot = activeTaskState.questionQueue[activeTaskState.currentIndex];
                            if (nextSlot && nextSlot.blockIndex === blockIndex) {
                                nextSlot.phase = 'independent';
                                nextSlot.allow_hints = false;
                            }
                            blockState.phase = 'independent';
                            captureTaskQuestionState();
                            if (supportsLiveTaskDraft()) saveTestDraftToServer();
                            loadNextTaskQuestion();
                        });

                        choiceRow.append(hintsBtn, retryBtn);
                        feedback.appendChild(choiceRow);
                    } else {
                        // auto_hints: turn hints back ON; must solve 1 guided problem before next independent attempt
                        blockState.phase = 'guided';
                        const blockPct = Math.round(computeBlockScoreFraction(blockState) * 100);
                        feedback.innerHTML += ` Hints are back ON for a guided warm-up (${blockPct}% earned). Solve one guided problem to unlock your next independent attempt.`;
                        discardRemainingBlockQuestions();
                        insertBlockQuestions([makeQuestion('guided', true)]);
                    }
                }
            }
        } else if (blockState.mode === 'all_hints' || (blockState.mode === 'no_hints' && activeTaskState.taskType !== 'test')) {
            const allowHintsOnRetry = blockState.mode === 'all_hints';
            blockState.attemptsCount = (blockState.attemptsCount || 0) + 1;
            if (isSuccess) {
                blockState.correctCount = (blockState.correctCount || 0) + 1;
                blockState.completedCount = blockState.correctCount;
                blockState.earnedPoints = blockState.correctCount;
                if (blockState.correctCount >= blockState.count) {
                    blockState.completed = true;
                    feedback.innerHTML += ' ✔ Practice block complete (100%)!';
                    discardRemainingBlockQuestions();
                } else {
                    feedback.innerHTML += ` ✔ Solved ${blockState.correctCount} of ${blockState.count}!`;
                }
            } else {
                feedback.innerHTML += allowHintsOnRetry
                    ? ' Try a fresh practice problem with hints ON until you solve it cleanly!'
                    : ' Try a fresh practice problem (Hints OFF) until you solve it cleanly!';
                insertBlockQuestions([makeQuestion(allowHintsOnRetry ? 'standard' : 'independent', allowHintsOnRetry)]);
            }
        } else {
            blockState.attemptsCount = (blockState.attemptsCount || 0) + 1;
            blockState.completedCount = (blockState.completedCount || 0) + 1;
            if (isSuccess) blockState.correctCount = (blockState.correctCount || 0) + 1;
            blockState.earnedPoints = (blockState.earnedPoints || 0) + (Number.isFinite(questionScore) ? questionScore : isSuccess ? 1 : 0);
            if (blockState.completedCount >= blockState.count) blockState.completed = true;
        }
        activeTaskState.currentBlockIndex = blockIndex;
        activeTaskState.currentBlockIdx = blockIndex;
        activeTaskState.masteryAttempts = (blockState.soloAttemptsCount || blockState.attemptsCount || 0) + 1;
        activeTaskState.maxMasteryAttempts = blockState.maxAttempts;
        activeTaskState.totalQuestions = activeTaskState.questionQueue.length;
    }
    activeTaskState.totalQuestions = activeTaskState.questionQueue.length;
    if (activeTaskState.taskType !== 'test' && Array.isArray(activeTaskState.blockStates) && activeTaskState.blockStates.length) {
        activeTaskState.liveScore = computeAssignmentProgress(activeTaskState).liveScore;
    }
    if (questionState) {
        questionState.completed = true;
        questionState.correct = Boolean(isSuccess);
        questionState.problem = currentProblem;
        questionState.feedbackHtml = feedback.innerHTML;
        questionState.feedbackClass = feedback.className;
        questionState.feedbackDisplay = feedback.style.display;
        const solutionContent = document.getElementById('solution-content');
        const solutionCard = document.getElementById('solution-card');
        questionState.solutionHtml = solutionContent?.innerHTML || '';
        questionState.solutionDisplay = solutionCard?.style.display || 'none';
    }
    captureTaskQuestionState();
    bindOptionalStepButtons();
    updateTaskRunnerUI();
    renderTaskNavigationChips();
    nextBtn.style.display = 'none';
    showTaskAdvanceButton();
    document.getElementById('task-advance-btn')?.focus();
    persistActiveSession();
    if (supportsLiveTaskDraft()) saveTestDraftToServer();
}

async function initApp() {
    const notationSelect = document.getElementById('lsrl-notation-select');
    if (notationSelect) notationSelect.value = state.lsrlNotationStyle;
    let savedSession = readActiveSession();
    const rootView = savedSession?.view || (taskId ? 'tasks' : 'catalog');
    state.previousView = rootView;
    history.replaceState({ appView: rootView, navigationRoot: true }, '', `#${rootView}`);
    history.pushState({ appView: rootView, navigationRoot: true }, '', `#${rootView}`);

    document.getElementById('practice-view').addEventListener('keydown', event => {
        if ((event.key !== 'Enter' && event.code !== 'NumpadEnter') || event.isComposing) return;
        const path = event.composedPath();
        if (path.some(node => node instanceof Element && node.closest('#calc-dock'))) return;
        const control = path.find(node => node instanceof Element && node.matches('math-field')) ||
            path.find(node => node instanceof Element && node.matches('input, select'));
        if (!control || !currentProblem) return;
        let button = null;
        if (currentProblem.problem_mode === 'full_frq' && control.closest('#multi-stage-panel')) {
            button = document.getElementById('frq-submit-full');
        } else if (control.id === 'answer-input') {
            button = document.getElementById('submit-btn');
        } else {
            const stepIndex = currentProblem.steps?.findIndex((step, index) =>
                getStageControlElements(index, step).includes(control)
            ) ?? -1;
            if (stepIndex >= 0) {
                button = activeTaskState.active && activeTaskState.taskType === 'test' &&
                    getActiveTestSubmissionMode() !== 'step_by_step'
                    ? document.getElementById('test-submit-answer')
                    : document.getElementById(`stage-btn-${stepIndex}`);
            }
        }
        if (!button || button.disabled) return;
        event.preventDefault();
        event.stopPropagation();
        if (!event.repeat) requestFinalAnswer(button, control);
    }, true);
    const singleSubmit = document.getElementById('submit-btn');
    singleSubmit.removeAttribute('onclick');
    registerFinalAnswerButton(singleSubmit, submitSingleAnswer);
    document.addEventListener('input', event => {
        if (event.target.closest('#practice-view')) queuePersistActiveSession();
    });
    document.addEventListener('change', event => {
        if (event.target.closest('#practice-view')) queuePersistActiveSession();
    });
    window.addEventListener('pagehide', () => {
        if (getActivePracticeView() === 'practice') {
            persistActiveSession();
            if (supportsLiveTaskDraft()) {
                captureTaskQuestionState();
                saveTestDraftLocally();
            }
        }
    });
    document.addEventListener('visibilitychange', () => {
        if (document.visibilityState === 'visible' && supportsLiveTaskDraft() && !activeTaskState.isPreview) {
            syncServerAssessmentDraft(false);
        }
        if (document.hidden && activeTaskState.active && activeTaskState.taskType === 'test' && !activeTaskState.examCompleted) {
            recordTestTabSwitch();
        }
    });
    let lastTestTabSwitchAt = 0;
    function recordTestTabSwitch() {
        if (!activeTaskState.active || activeTaskState.taskType !== 'test' || activeTaskState.examCompleted || activeTaskState.isPreview) {
            return;
        }
        if (document.getElementById('test-pin-modal')?.open) return;
        const now = Date.now();
        if (now - lastTestTabSwitchAt < 800) return;
        lastTestTabSwitchAt = now;
        activeTaskState.tabSwitches = Number(activeTaskState.tabSwitches || 0) + 1;
        activeTaskState.tabSwitchLog = Array.isArray(activeTaskState.tabSwitchLog) ? activeTaskState.tabSwitchLog : [];
        activeTaskState.tabSwitchLog.push(new Date().toISOString());
        if (activeTaskState.tabSwitchLog.length > 100) {
            activeTaskState.tabSwitchLog = activeTaskState.tabSwitchLog.slice(-100);
        }
        queuePersistActiveSession();
        if (typeof queueSaveTestDraft === 'function') queueSaveTestDraft();
        if (activeTaskState.taskConfig?.tab_leave_action === 'lock_screen') {
            if (activeTaskState.requiresAccessCode === true) {
                openTestPinModal({ assessment_id: activeTaskState.taskId, type: 'test' }, null, false, { lockScreen: true });
            } else {
                window.showToast?.('Tab switch recorded for your teacher.', { type: 'warning' });
            }
        }
    }
    window.addEventListener('blur', () => {
        if (activeTaskState.active && activeTaskState.taskType === 'test' && !activeTaskState.examCompleted) {
            recordTestTabSwitch();
        }
    });

    await initAuth();
    if (savedSession?.userId && savedSession.userId !== currentUser?.id) {
        clearActiveSession();
        savedSession = null;
    }
    const finishTaskButton = document.getElementById('btn-finish-task');
    if (finishTaskButton) finishTaskButton.addEventListener('click', finishStudentTask);
    const pinModal = document.getElementById('test-pin-modal');
    document.getElementById('test-pin-form').addEventListener('submit', submitTestPin);
    document.getElementById('test-pin-cancel').addEventListener('click', () => pinModal.close());
    pinModal.addEventListener('cancel', event => {
        if (pendingTestUnlock?.lockScreen) event.preventDefault();
    });
    pinModal.addEventListener('close', () => {
        pendingTestUnlock = null;
        const cancelBtn = document.getElementById('test-pin-cancel');
        if (cancelBtn) cancelBtn.hidden = false;
        const titleEl = document.getElementById('test-pin-title');
        if (titleEl) titleEl.textContent = 'Unlock Test';
    });
    if ((savedSession?.view === 'practice' || savedSession?.activeTaskState?.active) &&
        (!savedSession.activeTaskState?.active || currentUser)) {
        if (savedSession.activeTaskState?.active && savedSession.activeTaskState.taskType === 'test' &&
            !savedSession.activeTaskState.isPreview) {
            const task = await fetchAssignedTask(savedSession.activeTaskState.taskId);
            if (!task || isSubmittedTestTask(task)) {
                try {
                    if (currentUser?.id && savedSession.activeTaskState?.taskId) {
                        localStorage.removeItem(incompleteTestStorageKey(savedSession.activeTaskState));
                    }
                } catch (_ignore) {}
                if (savedSession.activeTaskState?.taskId) {
                    delete window._activeExamLaunchTokens[String(savedSession.activeTaskState.taskId)];
                }
                clearActiveSession();
                savedSession = null;
                window.practiceTasksCache = Object.create(null);
                await fetchStudentTasks(true);
                switchPracticeView('tasks', true, false);
                window.showToast?.('This assessment has already been submitted and is locked.', { type: 'info' });
                return;
            }
            if (task.requires_access_code &&
                (!task.access_unlocked ||
                 !window._activeExamLaunchTokens[String(task.assessment_id)])) {
                unlockedTestIds.delete(String(task.assessment_id));
                await fetchStudentTasks();
                switchPracticeView('tasks', true, false);
                openTestPinModal(task, savedSession);
                return;
            }
            if (task.requires_access_code) unlockedTestIds.add(String(task.assessment_id));
            if ((savedSession.activeTaskState.resetVersion || null) !== (task.config?._submission_reset_version || null)) {
                await startStudentTask(task);
                return;
            }
        }
        if (await restoreActiveSession(savedSession)) return;
        savedSession = null;
    }
    if (taskId) {
        try {
            await fetchStudentTasks();
            switchPracticeView('tasks', true, false);
            await startAssignedTask(taskId);
        } catch (error) {
            console.error('Could not start assigned task:', error);
            await fetchStudentTasks();
            switchPracticeView('tasks', true, false);
            const message = document.createElement('p');
            message.setAttribute('role', 'alert');
            message.className = 'banner incorrect';
            message.textContent = error.message || 'Could not start this task.';
            document.getElementById('tasks-list').prepend(message);
        }
    } else {
        const tasks = await fetchStudentTasks();
        const preferredView = ['tasks', 'progress', 'catalog'].includes(savedSession?.view)
            ? savedSession.view
            : tasks && tasks.length > 0 ? 'tasks' : 'catalog';
        switchPracticeView(preferredView, true, false);
    }
}

window.addEventListener('load', () => {
    initApp().catch(error => {
        console.error('Could not initialize the student workspace:', error);
        window.showToast?.(error.message || 'Could not initialize the student workspace.', { type: 'error' });
    });
});

function closeStudentAssessmentReview() {
    const dialog = document.getElementById('student-exam-review-dialog');
    if (!dialog) return;
    if (typeof dialog.close === 'function' && dialog.open) {
        dialog.close();
    } else {
        dialog.removeAttribute('open');
    }
}

function _buildReviewStatusPill(status, override = false) {
    const pill = document.createElement('span');
    const styleMap = {
        completed_correct: { label: '✔ Correct', bg: '#dcfce7', fg: '#166534', border: '#86efac' },
        completed_partial: { label: '◐ Partial', bg: '#fef3c7', fg: '#92400e', border: '#fcd34d' },
        completed_incorrect: { label: '✘ Incorrect', bg: '#fee2e2', fg: '#991b1b', border: '#fca5a5' },
    };
    const info = styleMap[status] || styleMap.completed_incorrect;
    pill.style.cssText = `display:inline-flex;align-items:center;gap:4px;padding:2px 9px;border-radius:999px;font-size:0.78rem;font-weight:700;background:${info.bg};color:${info.fg};border:1px solid ${info.border};white-space:nowrap;`;
    pill.textContent = override ? `${info.label} · Teacher Adjusted` : info.label;
    return pill;
}

async function openStudentAssessmentReview(assessmentId, title = 'Assessment Review') {
    const dialog = document.getElementById('student-exam-review-dialog');
    const titleEl = document.getElementById('student-exam-review-title');
    const metaEl = document.getElementById('student-exam-review-meta');
    const bodyEl = document.getElementById('student-exam-review-body');
    if (!dialog || !bodyEl) return;

    if (titleEl) titleEl.textContent = title || 'Assessment Review';
    if (metaEl) metaEl.textContent = 'Loading your submitted review…';
    bodyEl.innerHTML = '<p style="color:#64748b;margin:0;">Loading questions, feedback, and worked solutions…</p>';
    if (typeof dialog.showModal === 'function') {
        if (!dialog.open) dialog.showModal();
    } else {
        dialog.setAttribute('open', 'open');
    }

    try {
        const res = await fetch(
            `/api/student/assessments/${encodeURIComponent(assessmentId)}/review`,
            { headers: typeof getAuthHeaders === 'function' ? getAuthHeaders() : {} }
        );
        const data = await res.json().catch(() => ({}));
        if (!res.ok) {
            throw new Error(data.detail || `Could not load assessment review (${res.status}).`);
        }

        if (titleEl) titleEl.textContent = data.title || title || 'Assessment Review';
        const scorePart = data.score !== null && data.score !== undefined ? `Score: ${data.score}%` : 'Submitted';
        const submittedDate = data.submitted_at ? new Date(data.submitted_at) : null;
        const datePart = submittedDate && !Number.isNaN(submittedDate.getTime())
            ? ` • Submitted ${submittedDate.toLocaleString()}`
            : '';
        if (metaEl) metaEl.textContent = `${scorePart}${datePart} • Read-only review`;

        const questions = Array.isArray(data.questions) ? data.questions : [];
        if (!questions.length) {
            bodyEl.innerHTML = '<p style="color:#64748b;margin:0;">No question breakdown is available for this submission.</p>';
            return;
        }

        bodyEl.replaceChildren();
        questions.forEach(q => {
            const card = document.createElement('article');
            card.style.cssText = 'background:#ffffff;border:1px solid #cbd5e1;border-radius:10px;padding:16px 18px;margin-bottom:14px;';

            const head = document.createElement('div');
            head.style.cssText = 'display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;margin-bottom:10px;';
            const qTitle = document.createElement('h3');
            qTitle.style.cssText = 'margin:0;font-size:1rem;color:#0f172a;';
            const pct = Number.isFinite(Number(q.score)) ? ` (${Math.round(Number(q.score) * 100)}%)` : '';
            qTitle.textContent = `Q${q.q_num}: ${q.title || q.topic || 'Question'}${pct}`;
            head.append(qTitle, _buildReviewStatusPill(q.status, Boolean(q.teacher_override)));
            card.appendChild(head);

            if (q.teacher_comment && String(q.teacher_comment).trim()) {
                const fbCard = document.createElement('div');
                fbCard.className = 'review-teacher-feedback';
                fbCard.style.cssText = 'border-left:3px solid #2563eb;background:#eff6ff;color:#1e3a8a;border-radius:6px;padding:10px 12px;margin-bottom:10px;font-size:0.88rem;line-height:1.5;';
                const fbLabel = document.createElement('div');
                fbLabel.style.cssText = 'font-size:0.74rem;font-weight:700;text-transform:uppercase;letter-spacing:0.03em;margin-bottom:3px;color:#1d4ed8;';
                fbLabel.textContent = 'Teacher Feedback';
                const fbBody = document.createElement('div');
                fbBody.style.whiteSpace = 'pre-wrap';
                fbBody.textContent = String(q.teacher_comment).trim();
                fbCard.append(fbLabel, fbBody);
                card.appendChild(fbCard);
            }

            if (q.has_snapshot === false) {
                const note = document.createElement('p');
                note.style.cssText = 'margin:0 0 10px;padding:8px 12px;border-radius:6px;background:#fffbeb;border:1px solid #fde68a;color:#92400e;font-size:0.84rem;';
                note.textContent = 'This assessment was submitted before full question snapshots were enabled, so only your recorded score summary is available.';
                card.appendChild(note);
            }

            if (q.prompt) {
                const promptBox = document.createElement('div');
                promptBox.className = 'problem-text';
                promptBox.style.cssText = 'background:#f8fafc;border:1px solid #e2e8f0;border-radius:8px;padding:12px 14px;margin-bottom:10px;line-height:1.55;overflow-x:auto;';
                promptBox.innerHTML = q.prompt;
                card.appendChild(promptBox);
            }

            if (q.table_data && Array.isArray(q.table_data.headers) && Array.isArray(q.table_data.rows)) {
                const tblWrap = document.createElement('div');
                tblWrap.style.overflowX = 'auto';
                tblWrap.style.marginBottom = '10px';
                const tbl = document.createElement('table');
                tbl.style.cssText = 'border-collapse:collapse;font-size:0.86rem;background:#ffffff;';
                const thead = document.createElement('thead');
                const hRow = document.createElement('tr');
                q.table_data.headers.forEach(h => {
                    const th = document.createElement('th');
                    th.style.cssText = 'border:1px solid #cbd5e1;padding:5px 10px;background:#f1f5f9;text-align:left;';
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
                        td.style.cssText = 'border:1px solid #cbd5e1;padding:5px 10px;';
                        td.textContent = String(cellVal);
                        tr.appendChild(td);
                    });
                    tbody.appendChild(tr);
                });
                tbl.appendChild(tbody);
                tblWrap.appendChild(tbl);
                card.appendChild(tblWrap);
            }

            if (Array.isArray(q.steps) && q.steps.length > 0) {
                const stepWrap = document.createElement('div');
                stepWrap.style.cssText = 'display:flex;flex-direction:column;gap:8px;';
                q.steps.forEach(s => {
                    const sCard = document.createElement('div');
                    sCard.style.cssText = 'border:1px solid #e2e8f0;border-radius:8px;padding:10px 12px;background:#f8fafc;';
                    const sHead = document.createElement('div');
                    sHead.style.cssText = 'display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:6px;';
                    const sLabel = document.createElement('span');
                    sLabel.style.cssText = 'font-weight:600;font-size:0.9rem;color:#1e293b;';
                    sLabel.textContent = `Step ${s.step_num}: ${s.label || ''}`;
                    const sStatus = s.earned_credit ? 'completed_correct' : 'completed_incorrect';
                    sHead.append(sLabel, _buildReviewStatusPill(sStatus, Boolean(s.teacher_override)));

                    const cols = document.createElement('div');
                    cols.style.cssText = 'display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:8px;font-size:0.86rem;';
                    const yourBox = document.createElement('div');
                    yourBox.style.cssText = 'background:#ffffff;border:1px solid #cbd5e1;border-radius:6px;padding:8px 10px;';
                    const vals = Array.isArray(s.student_values) ? s.student_values.filter(v => String(v ?? '') !== '') : [];
                    const yourLbl = document.createElement('div');
                    yourLbl.style.cssText = 'font-size:0.72rem;font-weight:700;text-transform:uppercase;color:#64748b;margin-bottom:3px;';
                    yourLbl.textContent = 'Your Answer';
                    const yourVal = document.createElement('div');
                    yourVal.textContent = vals.length ? vals.join(', ') : 'No answer recorded';
                    yourBox.append(yourLbl, yourVal);

                    const keyBox = document.createElement('div');
                    keyBox.style.cssText = 'background:#fffbeb;border:1px solid #fde68a;border-radius:6px;padding:8px 10px;';
                    const keyLbl = document.createElement('div');
                    keyLbl.style.cssText = 'font-size:0.72rem;font-weight:700;text-transform:uppercase;color:#92400e;margin-bottom:3px;';
                    keyLbl.textContent = 'Expected Answer';
                    const keyVal = document.createElement('div');
                    const exps = Array.isArray(s.expected) ? s.expected.filter(Boolean) : [];
                    keyVal.textContent = exps.length ? exps.join(' | ') : 'See worked solution below';
                    keyBox.append(keyLbl, keyVal);

                    cols.append(yourBox, keyBox);
                    sCard.append(sHead, cols);
                    stepWrap.appendChild(sCard);
                });
                card.appendChild(stepWrap);
            } else {
                const cols = document.createElement('div');
                cols.style.cssText = 'display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:10px;font-size:0.86rem;';
                const yourBox = document.createElement('div');
                yourBox.style.cssText = 'background:#f8fafc;border:1px solid #cbd5e1;border-radius:6px;padding:10px 12px;';
                const yourLbl = document.createElement('div');
                yourLbl.style.cssText = 'font-size:0.72rem;font-weight:700;text-transform:uppercase;color:#64748b;margin-bottom:4px;';
                yourLbl.textContent = 'Your Response';
                const yourVal = document.createElement('div');
                yourVal.style.whiteSpace = 'pre-wrap';
                yourVal.textContent = q.frq_response_text || q.answer || 'No answer recorded';
                yourBox.append(yourLbl, yourVal);
                if (q.frq_evaluation?.sections) {
                    const secWrap = document.createElement('div');
                    secWrap.style.cssText = 'margin-top:8px;display:flex;flex-direction:column;gap:4px;font-size:0.82rem;border-top:1px solid #e2e8f0;padding-top:6px;';
                    Object.entries(q.frq_evaluation.sections).forEach(([secName, sec]) => {
                        const row = document.createElement('div');
                        const strong = document.createElement('strong');
                        strong.textContent = `${secName.toUpperCase()} (${sec.score_code || ''}): `;
                        row.append(strong, document.createTextNode(sec.feedback || ''));
                        secWrap.appendChild(row);
                    });
                    yourBox.appendChild(secWrap);
                }

                const keyBox = document.createElement('div');
                keyBox.style.cssText = 'background:#fffbeb;border:1px solid #fde68a;border-radius:6px;padding:10px 12px;';
                const keyLbl = document.createElement('div');
                keyLbl.style.cssText = 'font-size:0.72rem;font-weight:700;text-transform:uppercase;color:#92400e;margin-bottom:4px;';
                keyLbl.textContent = 'Answer Key / Exemplar';
                const keyVal = document.createElement('div');
                keyVal.style.whiteSpace = 'pre-wrap';
                keyVal.textContent = q.expected_answer || 'See worked solution below';
                keyBox.append(keyLbl, keyVal);
                cols.append(yourBox, keyBox);
                card.appendChild(cols);
            }

            if (q.solution) {
                const details = document.createElement('details');
                details.open = false;
                details.style.cssText = 'margin-top:10px;background:#fffbeb;border:1px solid #fde68a;border-radius:8px;padding:8px 12px;';
                const summary = document.createElement('summary');
                summary.style.cssText = 'cursor:pointer;font-weight:700;color:#92400e;font-size:0.86rem;';
                summary.textContent = 'Worked Solution / Model Response';
                const solContent = document.createElement('div');
                solContent.style.cssText = 'margin-top:8px;background:#ffffff;border:1px solid #fde68a;border-radius:6px;padding:10px 12px;line-height:1.55;font-size:0.88rem;';
                solContent.innerHTML = q.solution;
                details.append(summary, solContent);
                card.appendChild(details);
            }

            bodyEl.appendChild(card);
        });

        if (typeof triggerKaTeX === 'function') {
            triggerKaTeX(bodyEl);
        }
    } catch (error) {
        if (metaEl) metaEl.textContent = 'Review unavailable';
        const errP = document.createElement('p');
        errP.setAttribute('role', 'alert');
        errP.style.cssText = 'color:#b91c1c;background:#fef2f2;border:1px solid #fecaca;padding:12px 14px;border-radius:8px;margin:0;';
        errP.textContent = error.message || 'Could not load assessment review.';
        bodyEl.replaceChildren(errP);
    }
}

window.openStudentAssessmentReview = openStudentAssessmentReview;
window.closeStudentAssessmentReview = closeStudentAssessmentReview;
