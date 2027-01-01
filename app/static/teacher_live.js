const ASSESSMENT_ID = window.ASSESSMENT_ID;
const SUPABASE_URL = window.SUPABASE_URL;
const SUPABASE_KEY = window.SUPABASE_KEY;

let supabaseClient = null;
let currentSession = null;
let currentTitle = '';
let currentItemType = 'assignment';
let cachedDrafts = [];
let cachedSubmissions = [];
let serverDraftsAvailable = true;
let focusedStudentId = new URLSearchParams(window.location.search).get('student_id') || null;
let expandedStudentId = focusedStudentId;
let expandedSubmittedIds = new Set(focusedStudentId ? [String(focusedStudentId)] : []);
let openPreviewKeys = new Set();
let autoRefreshTimer = null;
let currentTimeLimitMinutes = null;
let currentResultsReleaseMode = 'hidden';
let gradeByQuestionMode = false;
let gbqQuestionNum = null;
let gbqStudentId = null;
let gbqOnlyUngraded = false;
const AUTO_REFRESH_MS = 15000;

function updateFocusedStudentBanner() {
    const banner = document.getElementById('focused-student-banner');
    const text = document.getElementById('focused-student-text');
    if (!banner || !text) return;
    if (!focusedStudentId) {
        banner.style.display = 'none';
        return;
    }
    const match = cachedDrafts.find(d => String(d.student_id) === String(focusedStudentId))
        || cachedSubmissions.find(s => String(s.student_id) === String(focusedStudentId));
    const name = match?.student_name || 'selected student';
    text.textContent = `Viewing live progress for ${name} (opened from Gradebook).`;
    banner.style.display = 'flex';
}

function clearFocusedStudent() {
    focusedStudentId = null;
    const url = new URL(window.location.href);
    url.searchParams.delete('student_id');
    window.history.replaceState({}, '', url.toString());
    updateFocusedStudentBanner();
    renderInProgressTable();
    renderSubmittedTable();
}

function formatRemainingClock(totalSeconds) {
    const secs = Math.max(0, Math.floor(Number(totalSeconds) || 0));
    const hours = Math.floor(secs / 3600);
    const mins = Math.floor((secs % 3600) / 60);
    const rem = secs % 60;
    const pad = n => String(n).padStart(2, '0');
    return hours > 0 ? `${hours}:${pad(mins)}:${pad(rem)}` : `${mins}:${pad(rem)}`;
}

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

function showAuthError(message) {
    const banner = document.getElementById('auth-banner');
    if (!banner) return;
    banner.style.display = 'block';
    banner.textContent = message;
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

function updateAutoRefreshIndicator() {
    const label = document.getElementById('live-auto-refresh-label');
    const toggle = document.getElementById('live-auto-refresh-toggle');
    if (!label || !toggle) return;
    if (!toggle.checked) {
        label.textContent = 'Auto-refresh (off)';
    } else if (gradeByQuestionMode) {
        label.textContent = 'Auto-refresh (paused — grading)';
    } else if (openPreviewKeys.size > 0) {
        label.textContent = 'Auto-refresh (paused — preview open)';
    } else {
        label.textContent = 'Auto-refresh (15s)';
    }
}

function updateHeaderMeta(title, itemType, timeLimitMinutes = currentTimeLimitMinutes, resultsReleaseMode = currentResultsReleaseMode) {
    if (title) currentTitle = title;
    if (itemType) currentItemType = itemType;
    if (timeLimitMinutes !== undefined) currentTimeLimitMinutes = timeLimitMinutes;
    if (resultsReleaseMode === 'full_review' || resultsReleaseMode === 'hidden') {
        currentResultsReleaseMode = resultsReleaseMode;
    }
    const displayTitle = currentTitle || 'Live & Results';
    document.title = `${displayTitle} — Live & Results`;
    const titleEl = document.getElementById('live-page-title');
    if (titleEl) titleEl.textContent = `${displayTitle} — Live & Results`;

    const badge = document.getElementById('live-type-badge');
    if (badge) {
        badge.style.display = 'inline-flex';
        if (currentItemType === 'test') {
            badge.className = 'badge-type badge-type-test';
            badge.textContent = currentTimeLimitMinutes
                ? `Assessment · ⏱ ${currentTimeLimitMinutes} min limit`
                : 'Assessment';
        } else if (currentItemType === 'test_correction') {
            badge.className = 'badge-type badge-type-correction';
            badge.textContent = 'Test Corrections';
        } else {
            badge.className = 'badge-type badge-type-assignment';
            badge.textContent = 'Assignment';
        }
    }

    const releaseBtn = document.getElementById('live-release-results-btn');
    if (releaseBtn) {
        if (currentItemType === 'test') {
            releaseBtn.style.display = 'inline-flex';
            const released = currentResultsReleaseMode === 'full_review';
            releaseBtn.textContent = released ? '📋 Hide Student Review' : '📋 Release Results for Review';
            releaseBtn.title = released
                ? 'Students can review submitted questions, grades, and answer keys. Click to hide review.'
                : 'Allow students who submitted to review their questions, grades, and answer keys.';
            releaseBtn.style.background = released ? '#dcfce7' : '';
            releaseBtn.style.color = released ? '#166534' : '';
            releaseBtn.style.borderColor = released ? '#86efac' : '';
        } else {
            releaseBtn.style.display = 'none';
        }
    }

    const heading = document.getElementById('results-live-heading');
    const subtitle = document.getElementById('results-live-subtitle');
    if (heading) {
        heading.textContent = currentItemType === 'test'
            ? 'In-Progress Students (Locked Questions & Live Overrides)'
            : 'In-Progress Students (Live Feed & Remote Help)';
    }
    if (subtitle) {
        subtitle.textContent = currentItemType === 'test'
            ? 'Questions lock automatically once a student starts. Click "👁 View Q#" to inspect their screen, reset a question, or grant an extra attempt.'
            : 'Watch students\' live progress and current question as they work. Click "👁 View Q#" to see their exact prompt, entered answers, and teacher answer key for remote help.';
    }
}

async function toggleResultsRelease() {
    const nextMode = currentResultsReleaseMode === 'full_review' ? 'hidden' : 'full_review';
    const releasing = nextMode === 'full_review';
    const confirmed = await window.showConfirm(
        releasing
            ? `Release "${currentTitle || 'this assessment'}" for student review?\n\nStudents who have submitted will be able to view their score, questions, step results, and worked solutions/answer keys.`
            : `Hide student review for "${currentTitle || 'this assessment'}"?\n\nStudents who have submitted will no longer see the Review Results button until you release it again.`,
        {
            title: releasing ? 'Release Results for Review?' : 'Hide Student Review?',
            confirmText: releasing ? 'Release Review' : 'Hide Review',
            danger: !releasing
        }
    );
    if (!confirmed) return;
    const btn = document.getElementById('live-release-results-btn');
    if (btn) btn.disabled = true;
    setLiveManageStatus('');
    try {
        const res = await fetch(
            `/api/teacher/assessments/${encodeURIComponent(ASSESSMENT_ID)}/results-release`,
            {
                method: 'PATCH',
                headers: getAuthHeaders(),
                body: JSON.stringify({ results_release_mode: nextMode })
            }
        );
        const result = await res.json().catch(() => ({}));
        if (!res.ok) throw new Error(result.detail || `Could not update review visibility (${res.status}).`);
        updateHeaderMeta(currentTitle, currentItemType, currentTimeLimitMinutes, result.results_release_mode || nextMode);
        setLiveManageStatus(
            nextMode === 'full_review'
                ? 'Student exam review is now released. Submitted students can review their results and worked solutions.'
                : 'Student exam review is now hidden.'
        );
    } catch (error) {
        setLiveManageStatus(error.message || 'Could not update review visibility.', true);
    } finally {
        if (btn) btn.disabled = false;
    }
}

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

function getStudentFilterQuery() {
    return (document.getElementById('live-student-filter')?.value || '').trim().toLowerCase();
}

function createGradeConfirmPill({
    text,
    title,
    variant = 'neutral',
    disabled = false,
    onClick
}) {
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = `step-grade-pill step-grade-${variant}`;
    btn.textContent = text;
    if (title) btn.title = title;
    btn.disabled = disabled;
    if (onClick) btn.addEventListener('click', onClick);
    return btn;
}

async function confirmAndOverrideGrade({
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
        ? `/api/teacher/assessments/${encodeURIComponent(ASSESSMENT_ID)}/students/${encodeURIComponent(studentId)}/submission-override`
        : `/api/teacher/assessments/${encodeURIComponent(ASSESSMENT_ID)}/students/${encodeURIComponent(studentId)}/override-step`;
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
            expandedSubmittedIds.add(String(studentId));
            await loadSubmitted();
            setLiveManageStatus(`Saved post-submission grade change on ${targetLabel} for ${studentName}. New score: ${result.score ?? '—'}%.`);
        } else {
            expandedStudentId = studentId;
            await loadInProgress();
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

function appendQuestionOverrideControls(container, q, studentId, studentName, isSubmission, onSuccess = null) {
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

function renderInProgressTable() {
    const tbody = document.getElementById('results-live-tbody');
    const countEl = document.getElementById('results-in-progress-count');
    if (!tbody) return;
    if (countEl) countEl.textContent = String(cachedDrafts.length);
    const prevOpenDraftPreviews = new Set(
        Array.from(openPreviewKeys).filter(k => k.startsWith('draft:'))
    );
    Array.from(openPreviewKeys).forEach(k => {
        if (k.startsWith('draft:')) openPreviewKeys.delete(k);
    });
    updateAutoRefreshIndicator();
    tbody.replaceChildren();

    if (!serverDraftsAvailable) {
        tbody.innerHTML = '<tr><td colspan="4" style="color: #92400e; background: #fffbeb; padding: 14px; text-align: left;">Server live drafts are not enabled in this database yet. Apply the <code>assessment_drafts</code> Supabase migrations to enable live student progress, question previews, and overrides.</td></tr>';
        return;
    }
    updateFocusedStudentBanner();
    const query = getStudentFilterQuery();
    let filtered = focusedStudentId
        ? cachedDrafts.filter(d => String(d.student_id) === String(focusedStudentId))
        : cachedDrafts;
    if (query) {
        filtered = filtered.filter(d => String(d.student_name || '').toLowerCase().includes(query));
    }

    if (filtered.length === 0) {
        tbody.innerHTML = `<tr><td colspan="4" style="color: #94a3b8; padding: 20px;">${query || focusedStudentId ? 'No in-progress session for this student.' : 'No students currently in progress.'}</td></tr>`;
        return;
    }

    filtered.forEach(draft => {
        const row = document.createElement('tr');
        const updatedDate = draft.updated_at ? new Date(draft.updated_at) : null;
        const updatedText = updatedDate && !Number.isNaN(updatedDate.getTime())
            ? updatedDate.toLocaleString()
            : '—';
        const currentQNum = Number.isInteger(draft.current_index) && draft.current_index >= 1
            ? draft.current_index
            : 1;
        const totalQ = Number(draft.total_questions || 0);
        const completedQ = Number(draft.completed_count || 0);
        const hasLiveScore = currentItemType !== 'test' && Number.isFinite(Number(draft.live_score));
        const pct = hasLiveScore
            ? Math.min(100, Math.max(0, Math.round(Number(draft.live_score))))
            : (totalQ > 0 ? Math.min(100, Math.round((completedQ / totalQ) * 100)) : 0);
        const liveScorePill = hasLiveScore
            ? `<span style="background:#dcfce7;color:#166534;padding:2px 8px;border-radius:999px;font-size:0.76rem;font-weight:700;margin-left:8px;white-space:nowrap;">Live: ${pct}%</span>`
            : '';
        const blockCountText = Number(draft.total_blocks || 0) > 0
            ? `${draft.completed_blocks || 0} / ${draft.total_blocks} blocks`
            : `${completedQ} / ${totalQ} completed`;
        const currentPill = totalQ > 0
            ? `<span style="background:#e0f2fe;color:#0369a1;padding:2px 8px;border-radius:999px;font-size:0.76rem;font-weight:700;margin-left:8px;white-space:nowrap;">On Q${currentQNum}</span>`
            : '';
        const tabCount = Number(draft.tab_switches || 0);
        const tabTitle = formatTabSwitchLog(draft.tab_switch_log);
        const tabSwitchPill = currentItemType === 'test' && tabCount > 0
            ? `<span title="${escapeHtml(tabTitle ? `Tab switches at: ${tabTitle}` : `${tabCount} tab switch(es)`)}" style="background:#fef3c7;color:#92400e;padding:2px 8px;border-radius:999px;font-size:0.76rem;font-weight:700;margin-left:6px;white-space:nowrap;">⚠️ ${tabCount} tab switch${tabCount === 1 ? '' : 'es'}</span>`
            : '';
        let timerPill = '';
        if (draft.timer) {
            const t = draft.timer;
            const rem = Number(t.remaining_seconds || 0);
            const bg = t.expired ? '#fee2e2' : rem <= 300 ? '#fef3c7' : '#f1f5f9';
            const fg = t.expired ? '#991b1b' : rem <= 300 ? '#92400e' : '#334155';
            const extraTag = t.extra_time_minutes > 0 ? ` (+${t.extra_time_minutes}m)` : '';
            const label = t.expired ? `⏱ Time up${extraTag}` : `⏱ ${formatRemainingClock(rem)} left${extraTag}`;
            timerPill = `<span style="background:${bg};color:${fg};padding:2px 8px;border-radius:999px;font-size:0.76rem;font-weight:700;margin-left:6px;white-space:nowrap;">${escapeHtml(label)}</span>`;
        }

        row.innerHTML = `
            <td class="col-left"><strong>${escapeHtml(draft.student_name || 'Unknown Student')}</strong></td>
            <td>
                <span class="progress-track-inline" aria-hidden="true"><span class="progress-fill-inline" style="width:${pct}%;"></span></span>
                <span>${escapeHtml(blockCountText)}</span>${liveScorePill}${currentPill}${tabSwitchPill}${timerPill}
            </td>
            <td>${escapeHtml(updatedText)}</td>
            <td class="live-actions-cell"><div class="live-actions-group"></div></td>
        `;

        const drawer = document.createElement('tr');
        const initiallyOpen = expandedStudentId && String(expandedStudentId) === String(draft.student_id);
        drawer.hidden = !initiallyOpen;
        const cell = document.createElement('td');
        cell.colSpan = 4;
        cell.className = 'col-left';
        cell.style.background = '#f8fafc';
        cell.style.padding = '12px 16px';

        if (Array.isArray(draft.block_summaries) && draft.block_summaries.length > 0 && currentItemType !== 'test') {
            const strip = document.createElement('div');
            strip.style.cssText = 'display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 10px;';
            draft.block_summaries.forEach(b => {
                const chip = document.createElement('span');
                const bg = b.completed ? '#dcfce7' : (b.score_pct > 0 ? '#eff6ff' : '#f1f5f9');
                const fg = b.completed ? '#166534' : (b.score_pct > 0 ? '#1d4ed8' : '#475569');
                chip.style.cssText = `display:inline-flex;align-items:center;gap:6px;padding:4px 10px;border-radius:999px;font-size:0.78rem;font-weight:600;background:${bg};color:${fg};border:1px solid rgba(15,23,42,0.08);`;
                let detail = `${b.score_pct}%`;
                if (b.mode === 'scaffold' || b.mode === 'mastery') {
                    const guidedTag = b.first_guided_passed ? 'Guided ✔' : 'Guided …';
                    detail = `${guidedTag} · Solo ${b.clean_passes}/${b.required_solo} · ${b.score_pct}%`;
                } else if (b.mode === 'all_hints') {
                    detail = `${b.correct_count}/${b.count} solved · ${b.score_pct}%`;
                }
                chip.textContent = `Block ${b.index}: ${b.title} (${detail})`;
                strip.appendChild(chip);
            });
            cell.appendChild(strip);
        }

        const qTableWrap = document.createElement('div');
        qTableWrap.className = 'live-nested-table-wrap';
        const qTable = document.createElement('table');
        qTable.style.width = '100%';
        qTable.style.borderCollapse = 'collapse';
        qTable.style.fontSize = '0.86rem';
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
            if (q.is_current) qRow.style.background = '#eff6ff';
            const stInfo = formatLiveQuestionStatus(q.status);
            const extraTags = [];
            if (q.is_current) extraTags.push('<span style="background:#dbeafe;color:#1d4ed8;padding:1px 7px;border-radius:999px;font-size:0.74rem;font-weight:700;margin-left:6px;">Current</span>');
            if (q.extra_attempts > 0) extraTags.push(`<span style="background:#e0f2fe;color:#0369a1;padding:1px 6px;border-radius:999px;font-size:0.75rem;margin-left:4px;">+${q.extra_attempts} extra</span>`);
            if (q.reset_count > 0) extraTags.push(`<span style="background:#fef3c7;color:#92400e;padding:1px 6px;border-radius:999px;font-size:0.75rem;margin-left:4px;">Reset ×${q.reset_count}</span>`);
            if (q.teacher_override) extraTags.push('<span style="background:#ede9fe;color:#5b21b6;padding:1px 6px;border-radius:999px;font-size:0.74rem;margin-left:4px;">✎ Graded</span>');

            qRow.innerHTML = `
                <td style="padding: 8px;"><strong>Q${q.q_num}</strong>: ${escapeHtml(q.title || q.topic || 'Question')}${extraTags.join('')}</td>
                <td style="padding: 8px;"><span style="background:${stInfo.bg};color:${stInfo.fg};padding:2px 8px;border-radius:999px;font-weight:600;font-size:0.76rem;white-space:nowrap;">${escapeHtml(stInfo.label)}</span></td>
                <td class="q-steps-cell" style="padding: 8px;"></td>
                <td class="q-action-cell" style="padding: 8px; text-align: right;"><div class="q-actions-group"></div></td>
            `;

            const stepsCell = qRow.querySelector('.q-steps-cell');
            const stepsWrap = document.createElement('div');
            stepsWrap.className = 'step-pills-row';
            appendQuestionOverrideControls(stepsWrap, q, draft.student_id, draft.student_name || 'Student', false);
            stepsCell.appendChild(stepsWrap);

            const previewRow = document.createElement('tr');
            previewRow.hidden = true;
            const previewCell = document.createElement('td');
            previewCell.colSpan = 4;
            previewCell.style.padding = '12px 14px';
            previewCell.style.background = '#ffffff';
            previewCell.style.borderBottom = '1px solid #cbd5e1';
            previewRow.appendChild(previewCell);

            const actionCell = qRow.querySelector('.q-actions-group');
            const viewBtn = document.createElement('button');
            viewBtn.type = 'button';
            viewBtn.className = 'btn-secondary btn-sm';
            viewBtn.textContent = '👁 View & Key';
            viewBtn.title = `Preview Q${q.q_num} prompt, student work, and teacher answer key side-by-side`;
            viewBtn.setAttribute('aria-expanded', 'false');
            const openPreview = (forceOpen = false) => toggleStudentQuestionPreview(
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
            extraBtn.textContent = '+1 Attempt';
            extraBtn.title = `Grant +1 extra attempt on Q${q.q_num} without changing the question or losing earned credit`;
            extraBtn.addEventListener('click', () => grantStudentExtraAttempt(draft.student_id, draft.student_name, q.q_num, extraBtn));

            const resetBtn = document.createElement('button');
            resetBtn.type = 'button';
            resetBtn.className = 'btn-danger-subtle btn-sm';
            resetBtn.textContent = '↺ Reset Question';
            resetBtn.title = currentItemType === 'test'
                ? `Clear Q${q.q_num} and assign a fresh locked replacement problem`
                : `Clear Q${q.q_num} and assign a fresh replacement problem`;
            resetBtn.addEventListener('click', () => resetStudentAssessmentQuestion(draft.student_id, draft.student_name, q.q_num, resetBtn));

            actionCell.append(viewBtn, extraBtn, resetBtn);
            qBody.appendChild(qRow);
            qBody.appendChild(previewRow);

            if (initiallyOpen && prevOpenDraftPreviews.has(`draft:${draft.student_id}:${q.q_num}`)) {
                openPreview(true);
            }
        });
        qTableWrap.appendChild(qTable);
        cell.appendChild(qTableWrap);
        drawer.appendChild(cell);

        const actionsCell = row.querySelector('.live-actions-group');
        const toggle = document.createElement('button');
        toggle.type = 'button';
        toggle.className = 'btn-secondary btn-sm';
        toggle.textContent = initiallyOpen ? 'Hide Questions ▴' : 'Manage Questions ▾';
        toggle.setAttribute('aria-expanded', String(Boolean(initiallyOpen)));
        toggle.addEventListener('click', () => {
            drawer.hidden = !drawer.hidden;
            expandedStudentId = drawer.hidden ? null : draft.student_id;
            toggle.setAttribute('aria-expanded', String(!drawer.hidden));
            toggle.textContent = drawer.hidden ? 'Manage Questions ▾' : 'Hide Questions ▴';
        });

        if (previewTriggers.has(currentQNum)) {
            const quickViewBtn = document.createElement('button');
            quickViewBtn.type = 'button';
            quickViewBtn.className = 'btn-primary btn-sm';
            quickViewBtn.textContent = `👁 View Q${currentQNum}`;
            quickViewBtn.title = `Jump straight to ${draft.student_name}'s active Q${currentQNum} to help remotely`;
            quickViewBtn.addEventListener('click', () => {
                if (drawer.hidden) {
                    drawer.hidden = false;
                    expandedStudentId = draft.student_id;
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

        if (currentItemType === 'test' && (currentTimeLimitMinutes || draft.timer)) {
            const extraTimeBtn = document.createElement('button');
            extraTimeBtn.type = 'button';
            extraTimeBtn.className = 'btn-secondary btn-sm';
            extraTimeBtn.textContent = '⏱ +Time';
            extraTimeBtn.title = `Grant additional minutes to ${draft.student_name} (e.g., IEP/504 accommodation)`;
            extraTimeBtn.addEventListener('click', () => grantStudentExtraTime(draft.student_id, draft.student_name, extraTimeBtn));
            actionsCell.appendChild(extraTimeBtn);
        }

        if (currentItemType === 'test') {
            const regenBtn = document.createElement('button');
            regenBtn.type = 'button';
            regenBtn.className = 'btn-secondary btn-sm';
            regenBtn.textContent = '🎲 New Numbers';
            regenBtn.title = `Rotate fresh numbers for unanswered questions for ${draft.student_name}`;
            regenBtn.addEventListener('click', () => regenerateStudentUnanswered(draft.student_id, draft.student_name, regenBtn));
            actionsCell.appendChild(regenBtn);

            const resetBtn = document.createElement('button');
            resetBtn.type = 'button';
            resetBtn.className = 'btn-danger-subtle btn-sm';
            resetBtn.textContent = '🔄 Reset Attempt';
            resetBtn.title = `Reset ${draft.student_name}'s entire test attempt`;
            resetBtn.addEventListener('click', () => resetStudentTestAttempt(draft.student_id, draft.student_name, resetBtn));
            actionsCell.appendChild(resetBtn);
        }

        actionsCell.appendChild(toggle);
        tbody.appendChild(row);
        tbody.appendChild(drawer);
    });
}

function renderSubmittedTable() {
    const tbody = document.getElementById('results-tbody');
    if (!tbody) return;
    const scoredSubmissions = cachedSubmissions.filter(s =>
        s.score !== null && s.score !== undefined && Number.isFinite(Number(s.score))
    );
    const average = scoredSubmissions.length
        ? Math.round(scoredSubmissions.reduce((sum, s) => sum + Number(s.score), 0) / scoredSubmissions.length)
        : null;
    document.getElementById('results-average-score').textContent = average === null ? '—' : `${average}%`;
    document.getElementById('results-submission-count').textContent = String(cachedSubmissions.length);

    let firstPendingTarget = null;
    const totalNeedsGrading = cachedSubmissions.reduce((sum, s) => {
        const qs = Array.isArray(s.questions) ? s.questions : [];
        const pendingQs = qs.filter(q => q.pending_teacher_grade);
        if (!firstPendingTarget && pendingQs.length > 0 && s.student_id) {
            firstPendingTarget = { qNum: pendingQs[0].q_num, studentId: s.student_id };
        }
        const count = Number.isFinite(Number(s.needs_grading_count))
            ? Number(s.needs_grading_count)
            : pendingQs.length;
        return sum + count;
    }, 0);
    const needsPill = document.getElementById('results-needs-grading-pill');
    const needsCountEl = document.getElementById('results-needs-grading-count');
    if (needsCountEl) needsCountEl.textContent = String(totalNeedsGrading);
    if (needsPill) {
        needsPill.style.display = totalNeedsGrading > 0 ? 'inline-flex' : 'none';
        needsPill.style.cursor = totalNeedsGrading > 0 ? 'pointer' : 'default';
        needsPill.title = totalNeedsGrading > 0 ? 'Click to jump to the first ungraded FRQ in Grade by Question mode' : '';
        needsPill.onclick = () => {
            if (firstPendingTarget) {
                openGradeByQuestion(firstPendingTarget.qNum, firstPendingTarget.studentId, true);
            }
        };
    }

    const prevOpenSubPreviews = new Set(
        Array.from(openPreviewKeys).filter(k => k.startsWith('submission:'))
    );
    Array.from(openPreviewKeys).forEach(k => {
        if (k.startsWith('submission:')) openPreviewKeys.delete(k);
    });
    updateAutoRefreshIndicator();
    tbody.replaceChildren();
    updateFocusedStudentBanner();
    const query = getStudentFilterQuery();
    let filtered = focusedStudentId
        ? cachedSubmissions.filter(s => String(s.student_id) === String(focusedStudentId))
        : cachedSubmissions;
    if (query) {
        filtered = filtered.filter(s => String(s.student_name || '').toLowerCase().includes(query));
    }

    if (filtered.length === 0) {
        tbody.innerHTML = `<tr><td colspan="4" style="color: #94a3b8; padding: 20px;">${query || focusedStudentId ? 'No submitted result for this student.' : 'No submissions yet.'}</td></tr>`;
        return;
    }

    filtered.forEach(submission => {
        const row = document.createElement('tr');
        const submittedDate = submission.submitted_at ? new Date(submission.submitted_at) : null;
        const dateText = submittedDate && !Number.isNaN(submittedDate.getTime())
            ? submittedDate.toLocaleString()
            : '—';
        const scoreText = submission.score === null || submission.score === undefined
            ? '—'
            : `${submission.score}%`;
        row.innerHTML = `
            <td class="col-left"><strong>${escapeHtml(submission.student_name || 'Unknown Student')}</strong></td>
            <td><span class="badge-status">${escapeHtml(submission.status || 'submitted')}</span></td>
            <td><strong>${escapeHtml(scoreText)}</strong></td>
            <td>${escapeHtml(dateText)}</td>
        `;
        const subQs = Array.isArray(submission.questions) ? submission.questions : [];
        const pendingQs = subQs.filter(q => q.pending_teacher_grade);
        const rowNeeds = Number.isFinite(Number(submission.needs_grading_count))
            ? Number(submission.needs_grading_count)
            : pendingQs.length;
        if (rowNeeds > 0 && submission.student_id) {
            const chip = document.createElement('button');
            chip.type = 'button';
            chip.className = 'badge-needs-grading badge-needs-grading-btn';
            chip.style.marginLeft = '8px';
            chip.style.fontSize = '0.74rem';
            chip.textContent = `📝 ${rowNeeds} to grade`;
            chip.title = `Open Grade by Question for ${submission.student_name || 'this student'}`;
            const targetQ = pendingQs.length ? pendingQs[0].q_num : (subQs[0]?.q_num || 1);
            chip.addEventListener('click', () => openGradeByQuestion(targetQ, submission.student_id, true));
            row.children[0].appendChild(chip);
        }

        const sid = String(submission.student_id || '');
        const drawer = document.createElement('tr');
        const autoOpen = Boolean(
            (focusedStudentId && sid === String(focusedStudentId)) ||
            (sid && expandedSubmittedIds.has(sid))
        );
        if (autoOpen && sid) expandedSubmittedIds.add(sid);
        drawer.hidden = !autoOpen;
        const cell = document.createElement('td');
        cell.colSpan = 4;
        cell.className = 'col-left';
        cell.style.background = '#f8fafc';
        cell.style.padding = '12px 18px';

        if (currentItemType === 'test') {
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
            const qTableWrap = document.createElement('div');
            qTableWrap.className = 'live-nested-table-wrap';
            const qTable = document.createElement('table');
            qTable.style.width = '100%';
            qTable.style.borderCollapse = 'collapse';
            qTable.style.fontSize = '0.86rem';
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
                    <td style="padding: 8px;"><strong>Q${q.q_num}</strong>: ${escapeHtml(q.title || q.topic || 'Question')}${overrideBadge}</td>
                    <td style="padding: 8px;"><span style="background:${stInfo.bg};color:${stInfo.fg};padding:2px 8px;border-radius:999px;font-weight:600;font-size:0.76rem;white-space:nowrap;">${escapeHtml(scoreLabel)}</span></td>
                    <td class="q-steps-cell" style="padding: 8px;"></td>
                    <td class="q-action-cell" style="padding: 8px; text-align: right;"><div class="q-actions-group"></div></td>
                `;

                const stepsWrap = document.createElement('div');
                stepsWrap.className = 'step-pills-row';
                appendQuestionOverrideControls(
                    stepsWrap, q, submission.student_id, submission.student_name || 'Student', true
                );
                qRow.querySelector('.q-steps-cell').appendChild(stepsWrap);

                const previewRow = document.createElement('tr');
                previewRow.hidden = true;
                const previewCell = document.createElement('td');
                previewCell.colSpan = 4;
                previewCell.style.padding = '12px 14px';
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
                qRow.querySelector('.q-actions-group').appendChild(viewBtn);

                qBody.appendChild(qRow);
                qBody.appendChild(previewRow);

                if (autoOpen && prevOpenSubPreviews.has(`submission:${submission.student_id}:${q.q_num}`)) {
                    openSubPreview(true);
                }
            });
            qTableWrap.appendChild(qTable);
            cell.appendChild(qTableWrap);
        } else {
            const fallbackNote = document.createElement('p');
            fallbackNote.style.margin = '0';
            fallbackNote.textContent = 'Detailed question breakdown is not available for this submission.';
            cell.appendChild(fallbackNote);
        }
        drawer.appendChild(cell);

        const toggle = document.createElement('button');
        toggle.type = 'button';
        toggle.className = 'btn-secondary btn-sm';
        toggle.style.marginLeft = '10px';
        toggle.textContent = autoOpen ? 'Hide Breakdown ▴' : 'View Breakdown ▾';
        toggle.setAttribute('aria-expanded', String(autoOpen));
        toggle.addEventListener('click', () => {
            drawer.hidden = !drawer.hidden;
            if (sid) {
                if (drawer.hidden) expandedSubmittedIds.delete(sid);
                else expandedSubmittedIds.add(sid);
            }
            toggle.setAttribute('aria-expanded', String(!drawer.hidden));
            toggle.textContent = drawer.hidden ? 'View Breakdown ▾' : 'Hide Breakdown ▴';
        });
        row.children[2].append(toggle);

        if (submission.student_id) {
            const reopenBtn = document.createElement('button');
            reopenBtn.type = 'button';
            reopenBtn.className = 'btn-danger-subtle btn-sm';
            reopenBtn.style.marginLeft = '6px';
            reopenBtn.textContent = '↺ Reopen';
            reopenBtn.title = `Remove ${submission.student_name || 'this student'}'s submission so they can retake without affecting other students`;
            reopenBtn.addEventListener('click', () => reopenStudentSubmission(
                submission.student_id,
                submission.student_name || 'this student',
                reopenBtn
            ));
            row.children[2].append(reopenBtn);
            if (currentItemType === 'test') {
                const resetBtn = document.createElement('button');
                resetBtn.type = 'button';
                resetBtn.className = 'btn-danger-subtle btn-sm';
                resetBtn.style.marginLeft = '6px';
                resetBtn.textContent = '🔄 Reset Attempt';
                resetBtn.addEventListener('click', () => resetStudentTestAttempt(
                    submission.student_id,
                    submission.student_name || 'this student',
                    resetBtn
                ));
                row.children[2].append(resetBtn);
            }
        }
        tbody.appendChild(row);
        tbody.appendChild(drawer);
    });
}

async function toggleStudentQuestionPreview(studentId, qNum, previewRow, previewCell, buttonEl, options = {}) {
    const source = options.source || 'draft';
    const isSubmission = source === 'submission';
    const studentName = options.studentName || 'Student';
    const key = `${source}:${studentId}:${qNum}`;
    const defaultBtnLabel = isSubmission ? '👁 View & Grade' : '👁 View & Key';

    if (!previewRow.hidden && !options.forceOpen) {
        previewRow.hidden = true;
        openPreviewKeys.delete(key);
        updateAutoRefreshIndicator();
        buttonEl.textContent = defaultBtnLabel;
        buttonEl.setAttribute('aria-expanded', 'false');
        return;
    }
    previewRow.hidden = false;
    openPreviewKeys.add(key);
    updateAutoRefreshIndicator();
    buttonEl.textContent = 'Hide';
    buttonEl.setAttribute('aria-expanded', 'true');
    previewCell.innerHTML = '<span style="color: #64748b; font-size: 0.86rem;">Loading question preview…</span>';
    try {
        const res = await fetch(
            `/api/teacher/assessments/${encodeURIComponent(ASSESSMENT_ID)}/students/${encodeURIComponent(studentId)}/questions/${encodeURIComponent(qNum)}?source=${encodeURIComponent(source)}`,
            { headers: getAuthHeaders() }
        );
        const data = await res.json().catch(() => ({}));
        if (!res.ok) throw new Error(data.detail || `Could not load Q${qNum} preview (${res.status}).`);

        const container = document.createElement('div');
        container.style.cssText = 'border: 1px solid #e2e8f0; border-radius: 8px; padding: 14px 16px; background: #f8fafc; font-size: 0.88rem; color: #1e293b;';

        const heading = document.createElement('div');
        heading.style.cssText = 'font-weight: 700; margin-bottom: 10px; color: #0f172a; display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap;';
        const titleWrap = document.createElement('div');
        titleWrap.style.cssText = 'display: flex; align-items: center; gap: 8px; flex-wrap: wrap;';
        const prefix = isSubmission ? 'Submitted' : (data.task_type === 'test' ? 'Locked' : 'Live');
        const titleSpan = document.createElement('span');
        titleSpan.textContent = `${prefix} Q${data.q_num}: ${data.title || data.topic || 'Question'}`;
        titleWrap.appendChild(titleSpan);
        if (data.is_current && !isSubmission) {
            const curBadge = document.createElement('span');
            curBadge.style.cssText = 'background:#dbeafe;color:#1d4ed8;padding:2px 8px;border-radius:999px;font-size:0.75rem;font-weight:700;';
            curBadge.textContent = 'Student is viewing this now';
            titleWrap.appendChild(curBadge);
        }
        if (data.teacher_override) {
            const ovBadge = document.createElement('span');
            ovBadge.style.cssText = 'background:#ede9fe;color:#5b21b6;padding:2px 8px;border-radius:999px;font-size:0.75rem;font-weight:700;';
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
                studentId, studentName, qNum, earnedCredit: true, isSubmission, buttonEl: markCorrectBtn
            })
        });
        const markWrongBtn = createGradeConfirmPill({
            text: '✘ Mark Q Incorrect',
            title: `Mark Q${data.q_num} incorrect (0%)`,
            variant: 'incorrect',
            onClick: () => confirmAndOverrideGrade({
                studentId, studentName, qNum, earnedCredit: false, isSubmission, buttonEl: markWrongBtn
            })
        });
        controlsWrap.append(markCorrectBtn, markWrongBtn);

        if (data.problem_mode === 'full_frq') {
            const frqSel = document.createElement('select');
            frqSel.className = 'frq-score-select';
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
            note.style.cssText = 'background:#fffbeb;border:1px solid #fde68a;color:#92400e;border-radius:6px;padding:8px 12px;margin-bottom:10px;font-size:0.82rem;';
            note.textContent = 'Submitted before full question snapshots were enabled — exact prompt text is unavailable, but you can still override question/step credit below.';
            container.appendChild(note);
        }

        if (data.prompt) {
            const promptBox = document.createElement('div');
            promptBox.className = 'problem-text';
            promptBox.style.cssText = 'background: #ffffff; border: 1px solid #e2e8f0; border-radius: 6px; padding: 12px 14px; margin-bottom: 10px; overflow-x: auto; line-height: 1.55;';
            promptBox.innerHTML = data.prompt;
            container.appendChild(promptBox);
        }

        if (data.table_data && Array.isArray(data.table_data.headers) && Array.isArray(data.table_data.rows)) {
            const tbl = document.createElement('table');
            tbl.style.cssText = 'border-collapse: collapse; margin: 0 0 10px; font-size: 0.84rem; background: #ffffff;';
            const thead = document.createElement('thead');
            const hRow = document.createElement('tr');
            data.table_data.headers.forEach(h => {
                const th = document.createElement('th');
                th.style.cssText = 'border: 1px solid #cbd5e1; padding: 5px 10px; background: #f1f5f9; text-align: left;';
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
                    td.style.cssText = 'border: 1px solid #cbd5e1; padding: 5px 10px;';
                    td.textContent = String(cellVal);
                    tr.appendChild(td);
                });
                tb.appendChild(tr);
            });
            tbl.appendChild(tb);
            container.appendChild(tbl);
        }

        const keyCols = [];
        if (Array.isArray(data.steps) && data.steps.length) {
            const stepList = document.createElement('div');
            stepList.style.cssText = 'display: flex; flex-direction: column; gap: 8px;';
            data.steps.forEach(s => {
                const card = document.createElement('div');
                card.style.cssText = 'background: #ffffff; border: 1px solid #e2e8f0; border-radius: 6px; padding: 9px 12px;';

                const cardHead = document.createElement('div');
                cardHead.style.cssText = 'display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 8px; margin-bottom: 6px;';
                const leftTitle = document.createElement('span');
                leftTitle.innerHTML = `<strong>Step ${s.step_num}:</strong> ${escapeHtml(s.label || '')}`;
                const rightControls = document.createElement('span');
                rightControls.style.cssText = 'display: inline-flex; align-items: center; gap: 8px;';
                const attTxt = document.createElement('span');
                attTxt.style.cssText = 'color: #64748b; font-size: 0.78rem;';
                attTxt.textContent = s.max_attempts ? `Attempts: ${s.attempts_used}/${s.max_attempts}` : '';
                const toggleBtn = createGradeConfirmPill({
                    text: s.earned_credit
                        ? `✔ Correct${s.teacher_override ? ' ✎' : ''} (Click to mark ✘)`
                        : s.resolved
                            ? `✘ Incorrect${s.teacher_override ? ' ✎' : ''} (Click to mark ✔)`
                            : '· Pending (Mark ✔)',
                    variant: s.earned_credit ? 'correct' : s.resolved ? 'incorrect' : 'pending',
                    onClick: () => confirmAndOverrideGrade({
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
                grid.className = 'preview-compare-grid';
                const studentCol = document.createElement('div');
                studentCol.className = 'preview-student-col';
                const enteredList = Array.isArray(s.student_values)
                    ? s.student_values.filter(v => String(v ?? '') !== '')
                    : [];
                studentCol.innerHTML = `<div class="preview-col-label">Student Work</div><div class="preview-col-val">${
                    enteredList.length ? escapeHtml(enteredList.join(', ')) : '<em>No answer entered yet</em>'
                }</div>`;

                const keyCol = document.createElement('div');
                keyCol.className = 'preview-key-col';
                const expectedList = Array.isArray(s.expected) ? s.expected.filter(Boolean) : [];
                keyCol.innerHTML = `<div class="preview-col-label">Teacher Answer Key</div><div class="preview-col-val">${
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
            grid.className = 'preview-compare-grid';

            const studentCol = document.createElement('div');
            studentCol.className = 'preview-student-col';
            const studentText = data.frq_response_text || data.answer || '';
            studentCol.innerHTML = `<div class="preview-col-label">Student Work</div><div class="preview-col-val" style="white-space: pre-wrap;">${
                studentText ? escapeHtml(studentText) : '<em>No answer entered yet</em>'
            }</div>`;
            if (data.frq_evaluation?.sections) {
                const secWrap = document.createElement('div');
                secWrap.style.cssText = 'margin-top: 8px; display: flex; flex-direction: column; gap: 4px; font-size: 0.8rem;';
                Object.entries(data.frq_evaluation.sections).forEach(([secName, sec]) => {
                    const item = document.createElement('div');
                    item.innerHTML = `<strong>${escapeHtml(secName.toUpperCase())} (${escapeHtml(sec.score_code || '')}):</strong> ${escapeHtml(sec.feedback || '')}`;
                    secWrap.appendChild(item);
                });
                studentCol.appendChild(secWrap);
            }

            const keyCol = document.createElement('div');
            keyCol.className = 'preview-key-col';
            keyCol.innerHTML = `<div class="preview-col-label">Teacher Answer Key</div><div class="preview-col-val" style="white-space: pre-wrap;">${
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
            keyCols.forEach(col => { col.hidden = !keyVisible; });
        });

        if (data.solution) {
            const solDetails = document.createElement('details');
            solDetails.style.cssText = 'margin-top: 10px; background: #fffbeb; border: 1px solid #fde68a; border-radius: 6px; padding: 8px 12px;';
            const solSummary = document.createElement('summary');
            solSummary.style.cssText = 'cursor: pointer; font-weight: 700; color: #92400e; font-size: 0.84rem;';
            solSummary.textContent = '🔑 Teacher Answer Key & Worked Solution (click to expand)';
            const solBox = document.createElement('div');
            solBox.style.cssText = 'margin-top: 8px; font-size: 0.84rem; background: #ffffff; border: 1px solid #fde68a; border-radius: 5px; padding: 10px 12px; line-height: 1.55;';
            solBox.innerHTML = data.solution;
            solDetails.append(solSummary, solBox);
            container.appendChild(solDetails);
        }

        previewCell.replaceChildren(container);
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
    } catch (error) {
        previewCell.innerHTML = `<span style="color: #dc2626; font-size: 0.86rem;">${escapeHtml(error.message || 'Could not load question preview.')}</span>`;
    }
}

async function grantStudentExtraAttempt(studentId, studentName, qNum, buttonEl) {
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
            `/api/teacher/assessments/${encodeURIComponent(ASSESSMENT_ID)}/students/${encodeURIComponent(studentId)}/extra-attempt`,
            {
                method: 'POST',
                headers: getAuthHeaders(),
                body: JSON.stringify({ question_index: qNum, extra_attempts: 1 })
            }
        );
        const result = await res.json().catch(() => ({}));
        if (!res.ok) throw new Error(result.detail || `Could not grant extra attempt (${res.status}).`);
        setLiveManageStatus(`Granted +1 extra attempt on Q${qNum} for ${studentName}. Their view will refresh automatically within ~15s (or immediately via "Check updates").`);
        expandedStudentId = studentId;
        await loadInProgress();
    } catch (error) {
        setLiveManageStatus(error.message || 'Could not grant extra attempt.', true);
        buttonEl.disabled = false;
        buttonEl.textContent = origText;
    }
}

async function resetStudentAssessmentQuestion(studentId, studentName, qNum, buttonEl) {
    const isTest = currentItemType === 'test';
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
            `/api/teacher/assessments/${encodeURIComponent(ASSESSMENT_ID)}/students/${encodeURIComponent(studentId)}/reset-question`,
            {
                method: 'POST',
                headers: getAuthHeaders(),
                body: JSON.stringify({ question_index: qNum })
            }
        );
        const result = await res.json().catch(() => ({}));
        if (!res.ok) throw new Error(result.detail || `Could not reset Q${qNum} (${res.status}).`);
        setLiveManageStatus(`Reset Q${qNum} for ${studentName} with a fresh problem. Their view will refresh automatically within ~15s (or immediately via "Check updates").`);
        expandedStudentId = studentId;
        await loadInProgress();
    } catch (error) {
        setLiveManageStatus(error.message || `Could not reset Q${qNum}.`, true);
        buttonEl.disabled = false;
        buttonEl.textContent = origText;
    }
}

async function reopenStudentSubmission(studentId, studentName, buttonEl) {
    const confirmed = await window.showConfirm(
        `Reopen "${currentTitle || 'this task'}" for ${studentName}?\n\n` +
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
            `/api/teacher/assessments/${encodeURIComponent(ASSESSMENT_ID)}/students/${encodeURIComponent(studentId)}/reopen`,
            { method: 'POST', headers: getAuthHeaders() }
        );
        const result = await res.json().catch(() => ({}));
        if (!res.ok) throw new Error(result.detail || `Could not reopen submission (${res.status}).`);
        await refreshAll(true);
        setLiveManageStatus(`Reopened "${currentTitle || 'task'}" for ${studentName}. They can now start it again from Assigned Tasks.`);
    } catch (error) {
        setLiveManageStatus(error.message || 'Could not reopen submission.', true);
        buttonEl.disabled = false;
        buttonEl.textContent = origText;
    }
}

async function grantStudentExtraTime(studentId, studentName, buttonEl) {
    const raw = await window.showPrompt(
        `How many extra minutes would you like to add for ${studentName}? (1–240)`,
        '15',
        { title: 'Grant Extra Time', confirmText: 'Add Time', inputType: 'number', placeholder: '15' }
    );
    if (raw === null) return;
    const minutes = parseInt(String(raw).trim(), 10);
    if (!Number.isInteger(minutes) || minutes < 1 || minutes > 240) {
        setLiveManageStatus('Enter a whole number of minutes between 1 and 240.', true);
        return;
    }
    const origText = buttonEl.textContent;
    buttonEl.disabled = true;
    buttonEl.textContent = 'Saving…';
    setLiveManageStatus('');
    try {
        const res = await fetch(
            `/api/teacher/assessments/${encodeURIComponent(ASSESSMENT_ID)}/students/${encodeURIComponent(studentId)}/extra-time`,
            {
                method: 'POST',
                headers: getAuthHeaders(),
                body: JSON.stringify({ minutes })
            }
        );
        const result = await res.json().catch(() => ({}));
        if (!res.ok) throw new Error(result.detail || `Could not grant extra time (${res.status}).`);
        setLiveManageStatus(`Added +${minutes} minute${minutes === 1 ? '' : 's'} for ${studentName}. Their countdown will update automatically within ~15s.`);
        await loadInProgress();
    } catch (error) {
        setLiveManageStatus(error.message || 'Could not grant extra time.', true);
        buttonEl.disabled = false;
        buttonEl.textContent = origText;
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

async function resetStudentTestAttempt(studentId, studentName, buttonEl) {
    const confirmed = await window.showConfirm(
        `Reset the test attempt for ${studentName}? This clears their submission, draft, and unlocked session.`,
        { title: 'Reset Student Attempt?', confirmText: 'Reset Attempt', danger: true }
    );
    if (!confirmed) return;
    const origText = buttonEl.textContent;
    buttonEl.disabled = true;
    buttonEl.textContent = 'Resetting…';
    setLiveManageStatus('');
    try {
        const res = await fetch(
            `/api/teacher/assessments/${encodeURIComponent(ASSESSMENT_ID)}/students/${encodeURIComponent(studentId)}/reset`,
            { method: 'POST', headers: getAuthHeaders() }
        );
        const result = await res.json().catch(() => ({}));
        if (!res.ok) throw new Error(result.detail || `Could not reset attempt (${res.status}).`);
        setLiveManageStatus(`${studentName}'s test attempt was reset.`);
        await refreshAll(true);
    } catch (error) {
        setLiveManageStatus(error.message || 'Could not reset student attempt.', true);
        buttonEl.disabled = false;
        buttonEl.textContent = origText;
    }
}

async function regenerateStudentUnanswered(studentId, studentName, buttonEl) {
    const confirmed = await window.showConfirm(
        `Rotate fresh numbers for unanswered questions for ${studentName}? Already-answered items will be preserved.`,
        { title: 'Regenerate Unanswered Questions?', confirmText: 'New Numbers' }
    );
    if (!confirmed) return;
    const origText = buttonEl.textContent;
    buttonEl.disabled = true;
    buttonEl.textContent = 'Updating…';
    setLiveManageStatus('');
    try {
        const res = await fetch(
            `/api/teacher/assessments/${encodeURIComponent(ASSESSMENT_ID)}/students/${encodeURIComponent(studentId)}/regenerate-unanswered`,
            { method: 'POST', headers: getAuthHeaders() }
        );
        const result = await res.json().catch(() => ({}));
        if (!res.ok) throw new Error(result.detail || `Could not regenerate questions (${res.status}).`);
        const count = Number(result.regenerated_count || 0);
        setLiveManageStatus(
            count > 0
                ? `Rotated fresh numbers for ${count} unanswered question${count === 1 ? '' : 's'} for ${studentName}.`
                : `${studentName}'s unanswered questions were marked for regeneration.`
        );
        await refreshAll(true);
    } catch (error) {
        setLiveManageStatus(error.message || 'Could not regenerate unanswered questions.', true);
        buttonEl.disabled = false;
        buttonEl.textContent = origText;
    }
}

async function loadInProgress() {
    const res = await fetch(
        `/api/teacher/assessments/${encodeURIComponent(ASSESSMENT_ID)}/in-progress`,
        { headers: getAuthHeaders() }
    );
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.detail || `Could not load in-progress students (${res.status}).`);
    serverDraftsAvailable = data.server_drafts_available !== false;
    cachedDrafts = Array.isArray(data.drafts) ? data.drafts : [];
    updateHeaderMeta(
        data.assessment_title || currentTitle,
        data.task_type || currentItemType,
        data.time_limit_minutes ?? null,
        data.results_release_mode || currentResultsReleaseMode
    );
    renderInProgressTable();
}

async function loadSubmitted() {
    const res = await fetch(
        `/api/teacher/assessments/${encodeURIComponent(ASSESSMENT_ID)}/results`,
        { headers: getAuthHeaders() }
    );
    const data = await res.json().catch(() => []);
    if (!res.ok) throw new Error(data.detail || `Could not load submitted results (${res.status}).`);
    cachedSubmissions = Array.isArray(data) ? data : [];
    renderSubmittedTable();
}

let gbqSelectedScoreFrac = null;

function getGbqQuestionList() {
    const map = new Map();
    cachedSubmissions.forEach(sub => {
        (Array.isArray(sub.questions) ? sub.questions : []).forEach(q => {
            const qNum = Number(q.q_num);
            if (!Number.isInteger(qNum) || qNum < 1) return;
            if (!map.has(qNum)) {
                map.set(qNum, {
                    q_num: qNum,
                    title: q.title || q.topic || `Question ${qNum}`,
                    pendingCount: 0,
                    totalCount: 0,
                });
            }
            const entry = map.get(qNum);
            entry.totalCount += 1;
            if (q.pending_teacher_grade) entry.pendingCount += 1;
        });
    });
    return Array.from(map.values()).sort((a, b) => a.q_num - b.q_num);
}

function getGbqStudentsForQuestion(qNum) {
    const list = [];
    cachedSubmissions.forEach(sub => {
        const qs = Array.isArray(sub.questions) ? sub.questions : [];
        const q = qs.find(item => Number(item.q_num) === Number(qNum));
        if (!q) return;
        if (gbqOnlyUngraded && !q.pending_teacher_grade) return;
        list.push({
            student_id: sub.student_id,
            student_name: sub.student_name || 'Student',
            score: q.score,
            pending: Boolean(q.pending_teacher_grade),
            teacher_override: Boolean(q.teacher_override),
        });
    });
    return list.sort((a, b) => a.student_name.localeCompare(b.student_name));
}

function toggleGradeByQuestionMode() {
    gradeByQuestionMode = !gradeByQuestionMode;
    const panel = document.getElementById('grade-by-question-panel');
    const liveSec = document.getElementById('results-live-section');
    const subSec = document.getElementById('results-submitted-section');
    const btn = document.getElementById('live-grade-by-q-btn');
    if (panel) panel.style.display = gradeByQuestionMode ? 'block' : 'none';
    if (liveSec) liveSec.style.display = gradeByQuestionMode ? 'none' : '';
    if (subSec) subSec.style.display = gradeByQuestionMode ? 'none' : '';
    if (btn) {
        btn.textContent = gradeByQuestionMode ? '← Back to Live Table' : '⚡ Grade by Question';
    }
    updateAutoRefreshIndicator();
    if (gradeByQuestionMode) {
        renderGradeByQuestionControls();
        loadGradeByQuestionItem();
    }
}

function openGradeByQuestion(qNum = null, studentId = null, onlyUngraded = false) {
    gbqQuestionNum = qNum != null ? Number(qNum) : gbqQuestionNum;
    gbqStudentId = studentId != null ? String(studentId) : gbqStudentId;
    gbqOnlyUngraded = Boolean(onlyUngraded);
    const onlyChk = document.getElementById('gbq-only-ungraded');
    if (onlyChk) onlyChk.checked = gbqOnlyUngraded;
    if (!gradeByQuestionMode) {
        gradeByQuestionMode = true;
        const panel = document.getElementById('grade-by-question-panel');
        const liveSec = document.getElementById('results-live-section');
        const subSec = document.getElementById('results-submitted-section');
        const btn = document.getElementById('live-grade-by-q-btn');
        if (panel) panel.style.display = 'block';
        if (liveSec) liveSec.style.display = 'none';
        if (subSec) subSec.style.display = 'none';
        if (btn) btn.textContent = '← Back to Live Table';
        updateAutoRefreshIndicator();
    }
    renderGradeByQuestionControls();
    loadGradeByQuestionItem();
}

function renderGradeByQuestionControls() {
    const qSel = document.getElementById('gbq-question-select');
    const sSel = document.getElementById('gbq-student-select');
    const progLbl = document.getElementById('gbq-progress-label');
    const prevBtn = document.getElementById('gbq-prev-btn');
    const nextBtn = document.getElementById('gbq-next-btn');
    if (!qSel || !sSel) return;

    const qList = getGbqQuestionList();
    qSel.replaceChildren();
    if (!qList.length) {
        qSel.add(new Option('No submitted questions yet', ''));
        sSel.replaceChildren();
        sSel.add(new Option('—', ''));
        if (progLbl) progLbl.textContent = '';
        if (prevBtn) prevBtn.disabled = true;
        if (nextBtn) nextBtn.disabled = true;
        return;
    }

    if (!qList.some(q => q.q_num === gbqQuestionNum)) {
        const firstPending = qList.find(q => q.pendingCount > 0);
        gbqQuestionNum = (firstPending || qList[0]).q_num;
    }
    qList.forEach(q => {
        const suffix = q.pendingCount > 0 ? ` (${q.pendingCount} ungraded)` : '';
        qSel.add(new Option(`Q${q.q_num}: ${q.title}${suffix}`, String(q.q_num)));
    });
    qSel.value = String(gbqQuestionNum);

    const students = getGbqStudentsForQuestion(gbqQuestionNum);
    sSel.replaceChildren();
    if (!students.length) {
        sSel.add(new Option(gbqOnlyUngraded ? 'All students graded' : 'No submissions', ''));
        gbqStudentId = null;
        if (progLbl) progLbl.textContent = gbqOnlyUngraded ? '0 ungraded' : '0 students';
        if (prevBtn) prevBtn.disabled = true;
        if (nextBtn) nextBtn.disabled = true;
        return;
    }

    if (!students.some(s => String(s.student_id) === String(gbqStudentId))) {
        gbqStudentId = String(students[0].student_id);
    }
    students.forEach(s => {
        const pct = Number.isFinite(Number(s.score)) ? `${Math.round(Number(s.score) * 100)}%` : '—';
        const flag = s.pending ? ' [Needs grading]' : ` (${pct})`;
        sSel.add(new Option(`${s.student_name}${flag}`, String(s.student_id)));
    });
    sSel.value = String(gbqStudentId);

    const idx = students.findIndex(s => String(s.student_id) === String(gbqStudentId));
    if (progLbl) progLbl.textContent = `${idx + 1} of ${students.length}`;
    if (prevBtn) prevBtn.disabled = idx <= 0;
    if (nextBtn) nextBtn.disabled = idx < 0 || idx >= students.length - 1;
}

async function loadGradeByQuestionItem() {
    const workspace = document.getElementById('gbq-workspace');
    if (!workspace) return;
    if (!gbqQuestionNum || !gbqStudentId) {
        workspace.innerHTML = gbqOnlyUngraded
            ? '<p style="color:#166534;background:#f0fdf4;border:1px solid #bbf7d0;border-radius:8px;padding:14px;margin:0;">All caught up — no ungraded submissions remain for this question.</p>'
            : '<p style="color:#64748b;margin:0;">No submitted responses to grade yet.</p>';
        return;
    }
    workspace.innerHTML = '<p style="color:#64748b;margin:0;">Loading response…</p>';
    try {
        const res = await fetch(
            `/api/teacher/assessments/${encodeURIComponent(ASSESSMENT_ID)}/students/${encodeURIComponent(gbqStudentId)}/questions/${encodeURIComponent(gbqQuestionNum)}?source=submission`,
            { headers: getAuthHeaders() }
        );
        const data = await res.json().catch(() => ({}));
        if (!res.ok) throw new Error(data.detail || `Could not load Q${gbqQuestionNum} (${res.status}).`);

        const students = getGbqStudentsForQuestion(gbqQuestionNum);
        const studentMeta = students.find(s => String(s.student_id) === String(gbqStudentId));
        const studentName = studentMeta?.student_name || 'Student';
        const curScore = Number.isFinite(Number(data.score)) ? Number(data.score) : 0;
        gbqSelectedScoreFrac = Math.max(0, Math.min(1, curScore));

        const wrap = document.createElement('div');
        const head = document.createElement('div');
        head.style.cssText = 'display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;margin-bottom:10px;';
        const titleEl = document.createElement('div');
        titleEl.style.cssText = 'font-weight:700;font-size:1rem;color:#0f172a;';
        titleEl.textContent = `${studentName} — Q${data.q_num}: ${data.title || data.topic || 'Question'}`;
        const statusPill = document.createElement('span');
        statusPill.className = data.pending_teacher_grade ? 'badge-needs-grading' : 'badge-status';
        statusPill.textContent = data.pending_teacher_grade
            ? 'Needs Teacher Grade'
            : `Recorded: ${Math.round(gbqSelectedScoreFrac * 100)}%`;
        head.append(titleEl, statusPill);
        wrap.appendChild(head);

        if (data.prompt) {
            const pBox = document.createElement('div');
            pBox.className = 'problem-text';
            pBox.style.cssText = 'background:#f8fafc;border:1px solid #e2e8f0;border-radius:8px;padding:12px 14px;margin-bottom:10px;line-height:1.55;overflow-x:auto;';
            pBox.innerHTML = data.prompt;
            wrap.appendChild(pBox);
        }

        if (data.table_data && Array.isArray(data.table_data.headers) && Array.isArray(data.table_data.rows)) {
            const tbl = document.createElement('table');
            tbl.style.cssText = 'border-collapse:collapse;margin:0 0 10px;font-size:0.84rem;background:#ffffff;';
            const thead = document.createElement('thead');
            const hRow = document.createElement('tr');
            data.table_data.headers.forEach(h => {
                const th = document.createElement('th');
                th.style.cssText = 'border:1px solid #cbd5e1;padding:5px 10px;background:#f1f5f9;text-align:left;';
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
                    td.style.cssText = 'border:1px solid #cbd5e1;padding:5px 10px;';
                    td.textContent = String(cellVal);
                    tr.appendChild(td);
                });
                tb.appendChild(tr);
            });
            tbl.appendChild(tb);
            wrap.appendChild(tbl);
        }

        const grid = document.createElement('div');
        grid.className = 'preview-compare-grid';
        const stuCol = document.createElement('div');
        stuCol.className = 'preview-student-col';
        let studentWorkText = '';
        if (data.frq_response_text || data.answer) {
            studentWorkText = String(data.frq_response_text || data.answer);
        } else if (Array.isArray(data.steps) && data.steps.length) {
            studentWorkText = data.steps.map(s => {
                const vals = Array.isArray(s.student_values) ? s.student_values.filter(v => String(v ?? '') !== '') : [];
                return `Step ${s.step_num} (${s.label || ''}): ${vals.length ? vals.join(', ') : 'No answer'}`;
            }).join('\n');
        }
        stuCol.innerHTML = `<div class="preview-col-label">Student Work</div><div class="preview-col-val" style="white-space:pre-wrap;">${
            studentWorkText ? escapeHtml(studentWorkText) : '<em>No answer entered</em>'
        }</div>`;
        if (data.frq_evaluation?.sections) {
            const secWrap = document.createElement('div');
            secWrap.style.cssText = 'margin-top:8px;display:flex;flex-direction:column;gap:4px;font-size:0.8rem;';
            Object.entries(data.frq_evaluation.sections).forEach(([secName, sec]) => {
                const item = document.createElement('div');
                item.innerHTML = `<strong>${escapeHtml(secName.toUpperCase())} (${escapeHtml(sec.score_code || '')}):</strong> ${escapeHtml(sec.feedback || '')}`;
                secWrap.appendChild(item);
            });
            stuCol.appendChild(secWrap);
        }

        const keyCol = document.createElement('div');
        keyCol.className = 'preview-key-col';
        let keyText = '';
        if (data.expected_answer) {
            keyText = String(data.expected_answer);
        } else if (Array.isArray(data.steps) && data.steps.length) {
            keyText = data.steps.map(s => {
                const exp = Array.isArray(s.expected) ? s.expected.filter(Boolean) : [];
                return `Step ${s.step_num}: ${exp.length ? exp.join(' | ') : 'See worked solution'}`;
            }).join('\n');
        }
        keyCol.innerHTML = `<div class="preview-col-label">Teacher Answer Key</div><div class="preview-col-val" style="white-space:pre-wrap;">${
            keyText ? escapeHtml(keyText) : '<em>See worked solution below</em>'
        }</div>`;
        grid.append(stuCol, keyCol);
        wrap.appendChild(grid);

        if (data.solution) {
            const solDetails = document.createElement('details');
            solDetails.style.cssText = 'margin-top:10px;background:#fffbeb;border:1px solid #fde68a;border-radius:6px;padding:8px 12px;';
            const solSummary = document.createElement('summary');
            solSummary.style.cssText = 'cursor:pointer;font-weight:700;color:#92400e;font-size:0.84rem;';
            solSummary.textContent = '🔑 Teacher Answer Key & Worked Solution (click to expand)';
            const solBox = document.createElement('div');
            solBox.style.cssText = 'margin-top:8px;font-size:0.84rem;background:#ffffff;border:1px solid #fde68a;border-radius:5px;padding:10px 12px;line-height:1.55;';
            solBox.innerHTML = data.solution;
            solDetails.append(solSummary, solBox);
            wrap.appendChild(solDetails);
        }

        // Quick 0-4 / % scoring + teacher comment bar
        const scoreBar = document.createElement('div');
        scoreBar.className = 'gbq-score-bar';
        const scoreLabel = document.createElement('span');
        scoreLabel.style.cssText = 'font-weight:700;font-size:0.84rem;color:#334155;margin-right:4px;';
        scoreLabel.textContent = 'Score:';
        scoreBar.appendChild(scoreLabel);

        const pctInput = document.createElement('input');
        pctInput.type = 'number';
        pctInput.id = 'gbq-custom-pct';
        pctInput.min = '0';
        pctInput.max = '100';
        pctInput.step = '1';
        pctInput.value = String(Math.round(gbqSelectedScoreFrac * 100));
        pctInput.style.cssText = 'width:70px;padding:5px 8px;border:1px solid #cbd5e1;border-radius:6px;font-size:0.84rem;';
        pctInput.setAttribute('aria-label', 'Custom percentage score');

        const quickButtons = [];
        const syncActiveButtons = frac => {
            quickButtons.forEach(({ btn, val }) => {
                btn.classList.toggle('is-active', Math.abs(val - frac) < 0.005);
            });
        };

        [0, 1, 2, 3, 4].forEach(pts => {
            const frac = pts / 4;
            const qb = document.createElement('button');
            qb.type = 'button';
            qb.className = 'gbq-quick-btn';
            qb.textContent = `${pts}/4 (${Math.round(frac * 100)}%)`;
            qb.addEventListener('click', () => {
                gbqSelectedScoreFrac = frac;
                pctInput.value = String(Math.round(frac * 100));
                syncActiveButtons(frac);
            });
            quickButtons.push({ btn: qb, val: frac });
            scoreBar.appendChild(qb);
        });
        syncActiveButtons(gbqSelectedScoreFrac);

        const pctWrap = document.createElement('label');
        pctWrap.style.cssText = 'display:inline-flex;align-items:center;gap:4px;font-size:0.82rem;color:#475569;margin-left:6px;';
        pctInput.addEventListener('input', () => {
            const parsed = Number(pctInput.value);
            if (Number.isFinite(parsed)) {
                gbqSelectedScoreFrac = Math.max(0, Math.min(100, parsed)) / 100;
                syncActiveButtons(gbqSelectedScoreFrac);
            }
        });
        pctWrap.append(pctInput, document.createTextNode('%'));
        scoreBar.appendChild(pctWrap);
        wrap.appendChild(scoreBar);

        const commentWrap = document.createElement('div');
        commentWrap.style.cssText = 'margin-top:10px;display:flex;flex-direction:column;gap:5px;';
        const commentLbl = document.createElement('label');
        commentLbl.htmlFor = 'gbq-comment-input';
        commentLbl.style.cssText = 'font-size:0.84rem;font-weight:600;color:#334155;';
        commentLbl.textContent = 'Teacher Comment (Optional — visible to students when review is released)';
        const commentTa = document.createElement('textarea');
        commentTa.id = 'gbq-comment-input';
        commentTa.rows = 3;
        commentTa.maxLength = 2000;
        commentTa.placeholder = 'Optional feedback explaining credit earned or next steps…';
        commentTa.value = data.teacher_comment || '';
        commentTa.style.cssText = 'width:100%;box-sizing:border-box;padding:8px 10px;border:1px solid #cbd5e1;border-radius:6px;font:inherit;font-size:0.86rem;resize:vertical;';
        commentWrap.append(commentLbl, commentTa);
        wrap.appendChild(commentWrap);

        const actionsRow = document.createElement('div');
        actionsRow.style.cssText = 'margin-top:12px;display:flex;flex-wrap:wrap;gap:8px;align-items:center;';
        const saveBtn = document.createElement('button');
        saveBtn.type = 'button';
        saveBtn.className = 'btn-secondary';
        saveBtn.textContent = '💾 Save Score';
        saveBtn.addEventListener('click', () => saveGradeByQuestionScore(false, saveBtn));
        const saveNextBtn = document.createElement('button');
        saveNextBtn.type = 'button';
        saveNextBtn.className = 'btn-primary';
        saveNextBtn.textContent = '💾 Save & Next →';
        saveNextBtn.addEventListener('click', () => saveGradeByQuestionScore(true, saveNextBtn));
        actionsRow.append(saveBtn, saveNextBtn);
        wrap.appendChild(actionsRow);

        workspace.replaceChildren(wrap);
        if (window.renderMathInElement) {
            window.renderMathInElement(wrap, {
                delimiters: [
                    { left: '$$', right: '$$', display: true },
                    { left: '\\[', right: '\\]', display: true },
                    { left: '\\(', right: '\\)', display: false },
                    { left: '$', right: '$', display: false }
                ],
                throwOnError: false
            });
        }
    } catch (err) {
        workspace.innerHTML = `<p style="color:#dc2626;margin:0;">${escapeHtml(err.message || 'Could not load student response.')}</p>`;
    }
}

async function saveGradeByQuestionScore(advanceNext, buttonEl) {
    if (!gbqQuestionNum || !gbqStudentId) return;
    const prevStudents = getGbqStudentsForQuestion(gbqQuestionNum);
    const prevIdx = prevStudents.findIndex(s => String(s.student_id) === String(gbqStudentId));
    const curStudentName = prevStudents[prevIdx]?.student_name || 'Student';
    const pctInput = document.getElementById('gbq-custom-pct');
    const parsedPct = pctInput ? Number(pctInput.value) : (gbqSelectedScoreFrac * 100);
    if (!Number.isFinite(parsedPct) || parsedPct < 0 || parsedPct > 100) {
        setLiveManageStatus('Enter a score between 0% and 100%.', true);
        return;
    }
    const frac = Math.round(parsedPct * 10000) / 1000000;
    const comment = (document.getElementById('gbq-comment-input')?.value || '').trim();
    const origText = buttonEl ? buttonEl.textContent : '';
    if (buttonEl) {
        buttonEl.disabled = true;
        buttonEl.textContent = 'Saving…';
    }
    setLiveManageStatus('');
    try {
        const res = await fetch(
            `/api/teacher/assessments/${encodeURIComponent(ASSESSMENT_ID)}/students/${encodeURIComponent(gbqStudentId)}/submission-override`,
            {
                method: 'POST',
                headers: getAuthHeaders(),
                body: JSON.stringify({
                    question_index: gbqQuestionNum,
                    earned_credit: frac >= 1 - 1e-6,
                    question_score: frac,
                    teacher_comment: comment,
                }),
            }
        );
        const result = await res.json().catch(() => ({}));
        if (!res.ok) throw new Error(result.detail || `Could not save score (${res.status}).`);
        await loadSubmitted();
        setLiveManageStatus(`Saved Q${gbqQuestionNum} score (${Math.round(frac * 100)}%) for ${curStudentName}. Updated assessment score: ${result.score ?? '—'}%.`);

        const nextStudents = getGbqStudentsForQuestion(gbqQuestionNum);
        if (advanceNext) {
            if (!nextStudents.length) {
                gbqStudentId = null;
            } else if (gbqOnlyUngraded) {
                gbqStudentId = String(nextStudents[Math.min(Math.max(0, prevIdx), nextStudents.length - 1)].student_id);
            } else if (prevIdx >= 0 && prevIdx + 1 < nextStudents.length) {
                gbqStudentId = String(nextStudents[prevIdx + 1].student_id);
            }
        }
        renderGradeByQuestionControls();
        await loadGradeByQuestionItem();
    } catch (err) {
        setLiveManageStatus(err.message || 'Could not save score.', true);
    } finally {
        if (buttonEl) {
            buttonEl.disabled = false;
            buttonEl.textContent = origText;
        }
    }
}

async function refreshAll(manual = false) {
    if (!currentSession?.access_token) return;
    if (!manual && (openPreviewKeys.size > 0 || gradeByQuestionMode)) return;
    try {
        await Promise.all([loadInProgress(), loadSubmitted()]);
        const updatedEl = document.getElementById('live-last-updated');
        if (updatedEl) updatedEl.textContent = `Updated ${new Date().toLocaleTimeString()}`;
        if (gradeByQuestionMode) {
            renderGradeByQuestionControls();
            await loadGradeByQuestionItem();
        }
    } catch (error) {
        setLiveManageStatus(error.message || 'Could not refresh live data.', true);
    }
}

function startAutoRefresh() {
    if (autoRefreshTimer) clearInterval(autoRefreshTimer);
    autoRefreshTimer = setInterval(() => {
        const toggle = document.getElementById('live-auto-refresh-toggle');
        if (!toggle?.checked) return;
        if (document.visibilityState !== 'visible') return;
        if (openPreviewKeys.size > 0 || gradeByQuestionMode) return;
        refreshAll(false);
    }, AUTO_REFRESH_MS);
}

async function initLivePage() {
    const params = new URLSearchParams(window.location.search);
    updateHeaderMeta(params.get('title') || '', params.get('type') || 'assignment');
    const printLink = document.getElementById('live-print-link');
    if (printLink) {
        printLink.href = `/teacher/assessments/${encodeURIComponent(ASSESSMENT_ID)}/print`;
    }

    document.getElementById('live-student-filter')?.addEventListener('input', () => {
        renderInProgressTable();
        renderSubmittedTable();
    });
    document.getElementById('live-auto-refresh-toggle')?.addEventListener('change', updateAutoRefreshIndicator);

    document.getElementById('gbq-question-select')?.addEventListener('change', e => {
        gbqQuestionNum = Number(e.target.value) || null;
        gbqStudentId = null;
        renderGradeByQuestionControls();
        loadGradeByQuestionItem();
    });
    document.getElementById('gbq-only-ungraded')?.addEventListener('change', e => {
        gbqOnlyUngraded = Boolean(e.target.checked);
        renderGradeByQuestionControls();
        loadGradeByQuestionItem();
    });
    document.getElementById('gbq-student-select')?.addEventListener('change', e => {
        gbqStudentId = e.target.value || null;
        renderGradeByQuestionControls();
        loadGradeByQuestionItem();
    });
    document.getElementById('gbq-prev-btn')?.addEventListener('click', () => {
        const students = getGbqStudentsForQuestion(gbqQuestionNum);
        const idx = students.findIndex(s => String(s.student_id) === String(gbqStudentId));
        if (idx > 0) {
            gbqStudentId = String(students[idx - 1].student_id);
            renderGradeByQuestionControls();
            loadGradeByQuestionItem();
        }
    });
    document.getElementById('gbq-next-btn')?.addEventListener('click', () => {
        const students = getGbqStudentsForQuestion(gbqQuestionNum);
        const idx = students.findIndex(s => String(s.student_id) === String(gbqStudentId));
        if (idx >= 0 && idx + 1 < students.length) {
            gbqStudentId = String(students[idx + 1].student_id);
            renderGradeByQuestionControls();
            loadGradeByQuestionItem();
        }
    });

    if (!window.supabase || !SUPABASE_URL || !SUPABASE_KEY) {
        showAuthError('Supabase configuration is missing.');
        return;
    }
    supabaseClient = window.supabase.createClient(SUPABASE_URL, SUPABASE_KEY);
    const { data, error } = await supabaseClient.auth.getSession();
    if (error || !data?.session) {
        const next = encodeURIComponent(window.location.pathname + window.location.search);
        window.location.href = `/login?next=${next}`;
        return;
    }
    currentSession = data.session;
    supabaseClient.auth.onAuthStateChange((_event, session) => {
        currentSession = session;
    });

    await refreshAll(true);
    startAutoRefresh();
}

window.addEventListener('load', () => {
    initLivePage().catch(error => {
        console.error('Could not initialize Live & Results page:', error);
        showAuthError(error.message || 'Could not load Live & Results.');
    });
});
