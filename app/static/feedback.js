/* In-app Feedback / Report Issue widget. Self-contained: injects its own button, modal and styles. */
(function () {
    'use strict';

    const MAX_IMAGE_BYTES = 1500000;
    const IMAGE_TYPES = ['image/png', 'image/jpeg', 'image/webp'];
    const PRIORITIES = [
        ['critical', 'Critical — broken question / grading bug'],
        ['important', 'Important — confusing hint / explanation'],
        ['suggestion', 'Suggestion — feature idea'],
        ['trivial', 'Trivial — typo / cosmetic']
    ];

    let sbClient = null;
    let screenshotData = null;
    let lastFocus = null;

    function getClient() {
        if (sbClient) return sbClient;
        if (window.supabase && window.SUPABASE_URL && window.SUPABASE_KEY) {
            try { sbClient = window.supabase.createClient(window.SUPABASE_URL, window.SUPABASE_KEY); } catch (e) { sbClient = null; }
        }
        return sbClient;
    }

    async function getSession() {
        const client = getClient();
        if (!client) return null;
        try {
            const { data } = await client.auth.getSession();
            return data?.session || null;
        } catch (e) {
            return null;
        }
    }

    function safe(fn, fallback) {
        try { const value = fn(); return value === undefined ? fallback : value; } catch (e) { return fallback; }
    }

    function summarize(text, limit) {
        const clean = String(text || '').replace(/\s+/g, ' ').trim();
        return clean.length > limit ? clean.slice(0, limit) + '…' : clean;
    }

    function gatherContext() {
        // app.js declares these with let/const at top level, so they are reachable by bare name from other classic scripts.
        const problem = safe(() => currentProblem, null);
        const appState = safe(() => state, null);
        const stepStates = safe(() => currentStepAttemptStates, []);
        const task = safe(() => activeTaskState, null);
        const prompt = problem && (problem.question || problem.prompt || problem.scenario || problem.problem_text || problem.text || '');
        const topicId = (problem && (problem.topic_id || problem.topic || problem.data?.topic)) || appState?.selectedTopic || '';
        const firstOpen = Array.isArray(stepStates) ? stepStates.findIndex(step => !step.resolved) : -1;
        const seed = problem && (problem.seed ?? problem.data?.seed ?? problem.problem_seed);
        return {
            role: window.currentUserRole || safe(() => (window.__teacherPage ? 'teacher' : 'guest'), 'guest'),
            route: window.location.pathname + window.location.search,
            url: window.location.href.slice(0, 300),
            topic_id: topicId,
            mode: problem?.problem_mode || appState?.mode || '',
            reading_difficulty: safe(() => getActiveReadingDifficulty(), '') || problem?.reading_difficulty || '',
            step_index: firstOpen >= 0 ? firstOpen : (Array.isArray(stepStates) && stepStates.length ? stepStates.length - 1 : null),
            question_index: task?.active ? task.currentIndex : null,
            class_id: task?.classId || task?.class_id || task?.currentBlock?.class_id || '',
            problem_summary: summarize(prompt, 400),
            problem_seed: seed ?? '',
            static_version: window.STATIC_VERSION || document.documentElement.dataset.staticVersion || '',
            user_agent: navigator.userAgent.slice(0, 160)
        };
    }

    function injectStyles() {
        if (document.getElementById('feedback-widget-styles')) return;
        const style = document.createElement('style');
        style.id = 'feedback-widget-styles';
        style.textContent = `
        #feedback-overlay { position: fixed; inset: 0; z-index: 10000; display: none; align-items: center; justify-content: center;
            background: rgba(15,23,42,.55); padding: 16px; }
        #feedback-overlay.open { display: flex; }
        #feedback-modal { background: #fff; color: #1e293b; width: min(520px, 100%); max-height: 92vh; overflow-y: auto; border-radius: 12px;
            padding: 20px; font: 0.92rem system-ui, sans-serif; box-shadow: 0 20px 50px rgba(15,23,42,.35); }
        #feedback-modal h2 { margin: 0 0 4px; font-size: 1.15rem; }
        #feedback-modal p.fb-sub { margin: 0 0 12px; color: #64748b; }
        #feedback-modal label { display: block; margin: 10px 0 4px; font-weight: 600; color: #334155; }
        #feedback-modal textarea, #feedback-modal select, #feedback-modal input[type=text], #feedback-modal input[type=email] {
            width: 100%; box-sizing: border-box; padding: 8px 10px; border: 1px solid #cbd5e1; border-radius: 6px; font: inherit; }
        #feedback-modal textarea { min-height: 110px; resize: vertical; }
        #feedback-paste-zone { border: 2px dashed #cbd5e1; border-radius: 8px; padding: 10px; color: #64748b; text-align: center; }
        #feedback-paste-zone:focus { outline: 2px solid #2563eb; border-color: #2563eb; }
        #feedback-thumb-wrap { display: none; margin-top: 8px; align-items: center; gap: 10px; }
        #feedback-thumb-wrap img { max-width: 140px; max-height: 100px; border: 1px solid #cbd5e1; border-radius: 6px; }
        .fb-actions { display: flex; justify-content: flex-end; gap: 8px; margin-top: 16px; }
        .fb-actions button { padding: 8px 16px; border-radius: 6px; font: 600 0.9rem system-ui, sans-serif; cursor: pointer; border: 1px solid #cbd5e1; background: #fff; }
        .fb-actions button.fb-primary { background: #2563eb; border-color: #2563eb; color: #fff; }
        .fb-actions button:disabled { opacity: .6; cursor: wait; }
        #feedback-status { margin-top: 10px; min-height: 1.2em; }
        #feedback-status.error { color: #b91c1c; }
        #feedback-status.ok { color: #15803d; }
        .fb-honey { position: absolute; left: -10000px; width: 1px; height: 1px; overflow: hidden; }
        `;
        document.head.appendChild(style);
    }

    function buildUi() {
        const triggers = Array.from(document.querySelectorAll('[data-feedback-trigger]'));
        if (triggers.length > 0) {
            triggers.forEach(trigger => {
                trigger.setAttribute('aria-haspopup', 'dialog');
                trigger.addEventListener('click', openFeedback);
            });
        } else {
            const footer = document.createElement('footer');
            footer.className = 'app-slim-footer';
            footer.style.cssText = 'display:flex;justify-content:flex-end;align-items:center;padding:12px 20px;margin-top:24px;border-top:1px solid #e2e8f0;font:0.82rem system-ui,sans-serif;color:#64748b;';
            const btn = document.createElement('button');
            btn.id = 'feedback-open-btn';
            btn.type = 'button';
            btn.className = 'footer-feedback-link';
            btn.textContent = '💬 Send Feedback / Report Issue';
            btn.setAttribute('aria-haspopup', 'dialog');
            btn.style.cssText = 'background:none;border:none;color:#475569;font:600 0.82rem system-ui,sans-serif;cursor:pointer;padding:4px 8px;border-radius:6px;';
            btn.addEventListener('click', openFeedback);
            footer.appendChild(btn);
            document.body.appendChild(footer);
        }

        const overlay = document.createElement('div');
        overlay.id = 'feedback-overlay';
        overlay.innerHTML = `
        <div id="feedback-modal" role="dialog" aria-modal="true" aria-labelledby="feedback-title">
            <h2 id="feedback-title">Feedback / Report Issue</h2>
            <p class="fb-sub" id="feedback-routing-note">Tell us what went wrong or what would help. Page details are attached automatically.</p>
            <form id="feedback-form" novalidate>
                <label for="feedback-priority">Priority</label>
                <select id="feedback-priority">${PRIORITIES.map(([value, label]) => `<option value="${value}"${value === 'important' ? ' selected' : ''}>${label}</option>`).join('')}</select>
                <label for="feedback-message">What happened?</label>
                <textarea id="feedback-message" maxlength="4000" placeholder="Describe the problem or idea…" required></textarea>
                <label for="feedback-paste-zone">Screenshot (optional)</label>
                <div id="feedback-paste-zone" tabindex="0" role="button" aria-label="Paste an image with Ctrl+V or choose a file">
                    Click here and press <strong>Ctrl+V</strong> to paste an image, or
                    <input type="file" id="feedback-file" accept="image/png,image/jpeg,image/webp" style="margin-top:6px;">
                </div>
                <div id="feedback-thumb-wrap">
                    <img id="feedback-thumb" alt="Screenshot preview">
                    <button type="button" id="feedback-remove-img">Remove</button>
                </div>
                <div id="feedback-guest-fields" style="display:none;">
                    <label for="feedback-name">Name (optional)</label>
                    <input type="text" id="feedback-name" maxlength="120" autocomplete="name">
                    <label for="feedback-email">Email (optional, only if you want a reply)</label>
                    <input type="email" id="feedback-email" maxlength="200" autocomplete="email">
                </div>
                <div class="fb-honey" aria-hidden="true">
                    <label for="feedback-website">Website</label>
                    <input type="text" id="feedback-website" tabindex="-1" autocomplete="off">
                </div>
                <div id="feedback-status" role="status" aria-live="polite"></div>
                <div class="fb-actions">
                    <button type="button" id="feedback-cancel">Cancel</button>
                    <button type="submit" id="feedback-submit" class="fb-primary">Send</button>
                </div>
            </form>
        </div>`;
        document.body.appendChild(overlay);

        overlay.addEventListener('mousedown', event => { if (event.target === overlay) closeFeedback(); });
        overlay.addEventListener('keydown', event => {
            if (event.key === 'Escape') { event.stopPropagation(); closeFeedback(); }
        });
        // Stop page-level shortcuts (e.g. the problem-answer Enter handler) from seeing keystrokes typed here.
        ['keydown', 'keyup', 'keypress'].forEach(type => overlay.addEventListener(type, event => event.stopPropagation()));
        document.getElementById('feedback-cancel').addEventListener('click', closeFeedback);
        document.getElementById('feedback-form').addEventListener('submit', submitFeedback);
        document.getElementById('feedback-file').addEventListener('change', event => {
            const file = event.target.files && event.target.files[0];
            if (file) attachImage(file);
            event.target.value = '';
        });
        document.getElementById('feedback-remove-img').addEventListener('click', () => setScreenshot(null));
        overlay.addEventListener('paste', event => {
            const items = event.clipboardData ? Array.from(event.clipboardData.items) : [];
            const imageItem = items.find(item => item.kind === 'file' && item.type.startsWith('image/'));
            if (!imageItem) return;
            event.preventDefault();
            const file = imageItem.getAsFile();
            if (file) attachImage(file);
        });
    }

    function setStatus(message, kind) {
        const el = document.getElementById('feedback-status');
        el.textContent = message || '';
        el.className = kind || '';
    }

    function setScreenshot(dataUrl) {
        screenshotData = dataUrl;
        const wrap = document.getElementById('feedback-thumb-wrap');
        wrap.style.display = dataUrl ? 'flex' : 'none';
        document.getElementById('feedback-thumb').src = dataUrl || '';
    }

    function attachImage(file) {
        if (!IMAGE_TYPES.includes(file.type)) {
            setStatus('Screenshot must be a PNG, JPG, or WebP image.', 'error');
            return;
        }
        if (file.size > MAX_IMAGE_BYTES) {
            setStatus('Screenshot is too large (max 1.5 MB). Try cropping it.', 'error');
            return;
        }
        const reader = new FileReader();
        reader.onload = () => { setScreenshot(reader.result); setStatus('', ''); };
        reader.onerror = () => setStatus('Could not read that image.', 'error');
        reader.readAsDataURL(file);
    }

    async function openFeedback() {
        lastFocus = document.activeElement;
        setStatus('', '');
        document.getElementById('feedback-overlay').classList.add('open');
        const session = await getSession();
        document.getElementById('feedback-guest-fields').style.display = session ? 'none' : 'block';
        document.getElementById('feedback-message').focus();
    }

    function closeFeedback() {
        document.getElementById('feedback-overlay').classList.remove('open');
        if (lastFocus && typeof lastFocus.focus === 'function') lastFocus.focus();
    }

    async function submitFeedback(event) {
        event.preventDefault();
        const message = document.getElementById('feedback-message').value.trim();
        if (message.length < 3) {
            setStatus('Please describe the issue or idea first.', 'error');
            return;
        }
        const submit = document.getElementById('feedback-submit');
        submit.disabled = true;
        setStatus('Sending…', '');
        try {
            const session = await getSession();
            const headers = { 'Content-Type': 'application/json' };
            if (session?.access_token) headers.Authorization = `Bearer ${session.access_token}`;
            const response = await fetch('/api/feedback', {
                method: 'POST',
                headers,
                body: JSON.stringify({
                    message,
                    priority: document.getElementById('feedback-priority').value,
                    screenshot: screenshotData,
                    contact_name: document.getElementById('feedback-name').value,
                    contact_email: document.getElementById('feedback-email').value,
                    website: document.getElementById('feedback-website').value,
                    context: gatherContext()
                })
            });
            const result = await response.json().catch(() => ({}));
            if (!response.ok) throw new Error(typeof result.detail === 'string' ? result.detail : 'Could not send feedback.');
            document.getElementById('feedback-message').value = '';
            setScreenshot(null);
            setStatus(`Thanks! Your report was sent to ${result.routed_to || 'the team'}.`, 'ok');
            setTimeout(() => { if (document.getElementById('feedback-overlay').classList.contains('open')) closeFeedback(); }, 1800);
        } catch (error) {
            setStatus(error.message || 'Could not send feedback.', 'error');
        } finally {
            submit.disabled = false;
        }
    }

    function init() {
        injectStyles();
        buildUi();
        window.openFeedbackModal = openFeedback;
    }

    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
    else init();
})();
