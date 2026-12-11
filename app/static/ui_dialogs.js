(() => {
    const STYLE_ID = 'qederam-ui-dialogs-style';
    const TOAST_CONTAINER_ID = 'qederam-toast-container';
    const DIALOG_ID = 'qederam-modal-dialog';

    function ensureStyles() {
        if (document.getElementById(STYLE_ID)) return;
        const style = document.createElement('style');
        style.id = STYLE_ID;
        style.textContent = `
            #${TOAST_CONTAINER_ID} {
                position: fixed;
                right: 18px;
                bottom: 18px;
                z-index: 10050;
                display: flex;
                flex-direction: column;
                gap: 8px;
                max-width: min(420px, calc(100vw - 36px));
                pointer-events: none;
            }
            .qd-toast {
                pointer-events: auto;
                display: flex;
                align-items: flex-start;
                justify-content: space-between;
                gap: 10px;
                padding: 12px 14px;
                border-radius: 10px;
                font-family: system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
                font-size: 0.9rem;
                line-height: 1.4;
                box-shadow: 0 10px 25px rgba(15, 23, 42, 0.18);
                border: 1px solid #cbd5e1;
                background: #ffffff;
                color: #0f172a;
                animation: qdToastIn 0.18s ease-out;
            }
            .qd-toast-info { background: #eff6ff; border-color: #93c5fd; color: #1e3a8a; }
            .qd-toast-success { background: #f0fdf4; border-color: #86efac; color: #166534; }
            .qd-toast-warning { background: #fffbeb; border-color: #fcd34d; color: #92400e; }
            .qd-toast-error { background: #fef2f2; border-color: #fca5a5; color: #991b1b; }
            .qd-toast-body { flex: 1; white-space: pre-line; }
            .qd-toast-close {
                border: none;
                background: transparent;
                color: inherit;
                opacity: 0.7;
                font-size: 1.1rem;
                line-height: 1;
                cursor: pointer;
                padding: 0 2px;
            }
            .qd-toast-close:hover { opacity: 1; }
            @keyframes qdToastIn {
                from { opacity: 0; transform: translateY(8px); }
                to { opacity: 1; transform: translateY(0); }
            }
            dialog#${DIALOG_ID} {
                border: none;
                border-radius: 12px;
                padding: 0;
                max-width: min(460px, calc(100vw - 32px));
                width: 100%;
                box-shadow: 0 20px 45px rgba(15, 23, 42, 0.28);
                font-family: system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
                color: #0f172a;
            }
            dialog#${DIALOG_ID}::backdrop {
                background: rgba(15, 23, 42, 0.55);
            }
            .qd-dialog-form {
                padding: 22px 24px 20px;
                display: flex;
                flex-direction: column;
                gap: 12px;
            }
            .qd-dialog-title {
                margin: 0;
                font-size: 1.08rem;
                font-weight: 700;
                color: #0f172a;
            }
            .qd-dialog-message {
                margin: 0;
                font-size: 0.93rem;
                line-height: 1.48;
                color: #334155;
                white-space: pre-line;
            }
            .qd-dialog-input {
                width: 100%;
                box-sizing: border-box;
                padding: 9px 12px;
                border: 1px solid #cbd5e1;
                border-radius: 8px;
                font-size: 0.95rem;
                color: #0f172a;
                background: #ffffff;
            }
            .qd-dialog-input:focus {
                outline: 2px solid #2563eb;
                outline-offset: 1px;
                border-color: #2563eb;
            }
            .qd-dialog-actions {
                display: flex;
                justify-content: flex-end;
                gap: 8px;
                margin-top: 6px;
            }
            .qd-dialog-btn {
                padding: 8px 15px;
                border-radius: 8px;
                font-size: 0.88rem;
                font-weight: 600;
                cursor: pointer;
                border: 1px solid transparent;
            }
            .qd-dialog-btn-cancel {
                background: #f1f5f9;
                color: #334155;
                border-color: #cbd5e1;
            }
            .qd-dialog-btn-cancel:hover { background: #e2e8f0; }
            .qd-dialog-btn-primary {
                background: #1e4d3b;
                color: #ffffff;
            }
            .qd-dialog-btn-primary:hover { background: #163a2c; }
            .qd-dialog-btn-danger {
                background: #dc2626;
                color: #ffffff;
            }
            .qd-dialog-btn-danger:hover { background: #b91c1c; }
        `;
        document.head.appendChild(style);
    }

    function ensureToastContainer() {
        ensureStyles();
        let container = document.getElementById(TOAST_CONTAINER_ID);
        if (!container) {
            container = document.createElement('div');
            container.id = TOAST_CONTAINER_ID;
            document.body.appendChild(container);
        }
        return container;
    }

    function showToast(message, options = {}) {
        const text = String(message ?? '').trim();
        if (!text) return;
        const type = ['info', 'success', 'warning', 'error'].includes(options.type) ? options.type : 'info';
        const duration = Number.isFinite(options.duration) ? options.duration : (type === 'error' ? 6000 : 4200);
        const container = ensureToastContainer();

        const toast = document.createElement('div');
        toast.className = `qd-toast qd-toast-${type}`;
        toast.setAttribute('role', type === 'error' || type === 'warning' ? 'alert' : 'status');

        const body = document.createElement('div');
        body.className = 'qd-toast-body';
        body.textContent = text;

        const closeBtn = document.createElement('button');
        closeBtn.type = 'button';
        closeBtn.className = 'qd-toast-close';
        closeBtn.setAttribute('aria-label', 'Dismiss notification');
        closeBtn.textContent = '×';

        let dismissTimer = null;
        const remove = () => {
            if (dismissTimer) clearTimeout(dismissTimer);
            toast.remove();
        };
        closeBtn.addEventListener('click', remove);
        toast.append(body, closeBtn);
        container.appendChild(toast);

        if (duration > 0) {
            dismissTimer = setTimeout(remove, duration);
        }
    }

    let dialogQueue = Promise.resolve();

    function openDialog(config) {
        const run = () => new Promise(resolve => {
            ensureStyles();
            let dialog = document.getElementById(DIALOG_ID);
            if (!dialog) {
                dialog = document.createElement('dialog');
                dialog.id = DIALOG_ID;
                document.body.appendChild(dialog);
            }
            if (dialog.open) dialog.close();
            dialog.replaceChildren();

            const form = document.createElement('form');
            form.method = 'dialog';
            form.className = 'qd-dialog-form';

            const titleEl = document.createElement('h3');
            titleEl.className = 'qd-dialog-title';
            titleEl.textContent = config.title || (config.mode === 'prompt' ? 'Enter Value' : 'Confirm');
            form.appendChild(titleEl);

            const msgEl = document.createElement('p');
            msgEl.className = 'qd-dialog-message';
            msgEl.textContent = String(config.message ?? '');
            form.appendChild(msgEl);

            let inputEl = null;
            if (config.mode === 'prompt') {
                inputEl = document.createElement('input');
                inputEl.className = 'qd-dialog-input';
                inputEl.type = config.inputType || 'text';
                inputEl.value = config.defaultValue == null ? '' : String(config.defaultValue);
                if (config.placeholder) inputEl.placeholder = config.placeholder;
                inputEl.autocomplete = 'off';
                form.appendChild(inputEl);
            }

            const actions = document.createElement('div');
            actions.className = 'qd-dialog-actions';

            const cancelBtn = document.createElement('button');
            cancelBtn.type = 'button';
            cancelBtn.className = 'qd-dialog-btn qd-dialog-btn-cancel';
            cancelBtn.textContent = config.cancelText || 'Cancel';

            const confirmBtn = document.createElement('button');
            confirmBtn.type = 'submit';
            confirmBtn.className = `qd-dialog-btn ${config.danger ? 'qd-dialog-btn-danger' : 'qd-dialog-btn-primary'}`;
            confirmBtn.textContent = config.confirmText || 'Confirm';

            actions.append(cancelBtn, confirmBtn);
            form.appendChild(actions);
            dialog.appendChild(form);

            let settled = false;
            const finish = value => {
                if (settled) return;
                settled = true;
                dialog.oncancel = null;
                dialog.onclick = null;
                if (dialog.open) dialog.close();
                resolve(value);
            };

            cancelBtn.addEventListener('click', () => finish(config.mode === 'prompt' ? null : false));
            form.addEventListener('submit', event => {
                event.preventDefault();
                finish(config.mode === 'prompt' ? inputEl.value : true);
            });
            dialog.oncancel = event => {
                event.preventDefault();
                finish(config.mode === 'prompt' ? null : false);
            };
            dialog.onclick = event => {
                if (event.target === dialog) {
                    finish(config.mode === 'prompt' ? null : false);
                }
            };

            if (typeof dialog.showModal === 'function') {
                dialog.showModal();
            } else {
                dialog.setAttribute('open', '');
            }
            if (inputEl) {
                inputEl.focus();
                inputEl.select();
            } else if (config.danger) {
                cancelBtn.focus();
            } else {
                confirmBtn.focus();
            }
        });

        dialogQueue = dialogQueue.then(run, run);
        return dialogQueue;
    }

    function showConfirm(message, options = {}) {
        return openDialog({
            mode: 'confirm',
            message,
            title: options.title || 'Confirm',
            confirmText: options.confirmText || 'Confirm',
            cancelText: options.cancelText || 'Cancel',
            danger: Boolean(options.danger),
        });
    }

    function showPrompt(message, defaultValue = '', options = {}) {
        return openDialog({
            mode: 'prompt',
            message,
            defaultValue,
            title: options.title || 'Enter Value',
            confirmText: options.confirmText || 'Continue',
            cancelText: options.cancelText || 'Cancel',
            placeholder: options.placeholder || '',
            inputType: options.inputType || 'text',
        });
    }

    window.QederamUI = { showToast, showConfirm, showPrompt };
    window.showToast = showToast;
    window.showConfirm = showConfirm;
    window.showPrompt = showPrompt;
})();
