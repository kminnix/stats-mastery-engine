/* Student Progress & Mastery View for /practice (XSS-safe DOM rendering). */
(function () {
    let inFlight = false;

    function statusMeta(status) {
        if (status === 'mastered') {
            return { label: '✔ Mastered', bg: '#dcfce7', fg: '#166534', border: '#86efac', bar: '#16a34a' };
        }
        if (status === 'developing') {
            return { label: '◐ Developing', bg: '#fef3c7', fg: '#92400e', border: '#fcd34d', bar: '#d97706' };
        }
        return { label: '▲ Needs Practice', bg: '#fee2e2', fg: '#991b1b', border: '#fca5a5', bar: '#dc2626' };
    }

    function launchPracticeTopic(topicId, title) {
        if (typeof startPracticingTopic !== 'function') return;
        startPracticingTopic(topicId, title, 'standard', String(topicId || '').startsWith('frq_'));
    }

    function createKpiCard(label, value, accentColor = '#0f172a') {
        const card = document.createElement('div');
        card.style.cssText = 'flex:1;min-width:150px;background:#f8fafc;border:1px solid #e2e8f0;border-radius:10px;padding:14px 16px;';
        const val = document.createElement('div');
        val.style.cssText = `font-size:1.55rem;font-weight:800;color:${accentColor};line-height:1.2;`;
        val.textContent = String(value);
        const cap = document.createElement('div');
        cap.style.cssText = 'font-size:0.8rem;font-weight:600;color:#64748b;margin-top:4px;text-transform:uppercase;letter-spacing:0.03em;';
        cap.textContent = label;
        card.append(val, cap);
        return card;
    }

    function createStatusChip(status, pct) {
        const meta = statusMeta(status);
        const chip = document.createElement('span');
        chip.style.cssText = `display:inline-flex;align-items:center;gap:4px;padding:2px 9px;border-radius:999px;font-size:0.76rem;font-weight:700;background:${meta.bg};color:${meta.fg};border:1px solid ${meta.border};white-space:nowrap;`;
        chip.textContent = pct !== undefined ? `${meta.label} (${pct}%)` : meta.label;
        return chip;
    }

    function renderProgress(data, container) {
        container.replaceChildren();
        const summary = data?.summary || {};
        const units = Array.isArray(data?.units) ? data.units : [];
        const missed = Array.isArray(data?.missed_skills) ? data.missed_skills : [];
        const subs = Array.isArray(data?.recent_submissions) ? data.recent_submissions : [];

        // 1. Summary KPIs
        const kpiRow = document.createElement('div');
        kpiRow.style.cssText = 'display:flex;flex-wrap:wrap;gap:12px;margin-bottom:22px;';
        kpiRow.append(
            createKpiCard('Submitted Tasks', summary.submitted_count ?? 0, '#0f172a'),
            createKpiCard('Average Score', summary.average_score != null ? `${summary.average_score}%` : '—', '#1d4ed8'),
            createKpiCard('Topics Practiced', summary.topics_practiced ?? 0, '#334155'),
            createKpiCard('Mastered (≥80%)', summary.mastered_topics_count ?? 0, '#166534')
        );
        container.appendChild(kpiRow);

        if (!subs.length && !units.length) {
            const empty = document.createElement('p');
            empty.style.cssText = 'color:#64748b;background:#f8fafc;border:1px solid #e2e8f0;border-radius:10px;padding:18px;margin:0;';
            empty.textContent = 'Complete an assignment or assessment to see your unit-by-unit mastery and personalized practice recommendations here.';
            container.appendChild(empty);
            return;
        }

        // 2. Practice Missed Skills
        if (missed.length > 0) {
            const sec = document.createElement('section');
            sec.style.marginBottom = '24px';
            const h = document.createElement('h3');
            h.style.cssText = 'margin:0 0 10px;font-size:1.05rem;color:#0f172a;';
            h.textContent = '🎯 Practice Missed Skills';
            const grid = document.createElement('div');
            grid.style.cssText = 'display:grid;grid-template-columns:repeat(auto-fill,minmax(260px,1fr));gap:10px;';
            missed.forEach(skill => {
                const card = document.createElement('div');
                card.style.cssText = 'border:1px solid #e2e8f0;border-radius:10px;padding:12px 14px;background:#fff;display:flex;flex-direction:column;gap:8px;';
                const title = document.createElement('div');
                title.style.cssText = 'font-weight:700;font-size:0.9rem;color:#1e293b;';
                title.textContent = skill.title || skill.topic_id;
                const metaRow = document.createElement('div');
                metaRow.style.cssText = 'display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;';
                const unitLbl = document.createElement('span');
                unitLbl.style.cssText = 'font-size:0.78rem;color:#64748b;';
                unitLbl.textContent = skill.unit || '';
                metaRow.append(unitLbl, createStatusChip(skill.status, skill.accuracy_pct));
                const btn = document.createElement('button');
                btn.type = 'button';
                btn.className = 'btn-primary btn-sm';
                btn.style.alignSelf = 'flex-start';
                btn.textContent = 'Practice Now →';
                btn.addEventListener('click', () => launchPracticeTopic(skill.topic_id, skill.title));
                card.append(title, metaRow, btn);
                grid.appendChild(card);
            });
            sec.append(h, grid);
            container.appendChild(sec);
        }

        // 3. Unit-by-Unit Mastery
        if (units.length > 0) {
            const sec = document.createElement('section');
            sec.style.marginBottom = '24px';
            const h = document.createElement('h3');
            h.style.cssText = 'margin:0 0 10px;font-size:1.05rem;color:#0f172a;';
            h.textContent = '📊 Unit-by-Unit Mastery';
            sec.appendChild(h);

            units.forEach((unit, idx) => {
                const det = document.createElement('details');
                det.open = idx < 2;
                det.style.cssText = 'border:1px solid #cbd5e1;border-radius:10px;padding:10px 14px;margin-bottom:10px;background:#fff;';
                const sum = document.createElement('summary');
                sum.style.cssText = 'cursor:pointer;display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;font-weight:700;color:#0f172a;font-size:0.94rem;';
                const nameSpan = document.createElement('span');
                nameSpan.textContent = unit.unit;
                const rightWrap = document.createElement('span');
                rightWrap.style.cssText = 'display:inline-flex;align-items:center;gap:10px;';
                const barTrack = document.createElement('span');
                barTrack.style.cssText = 'display:inline-block;width:110px;height:8px;background:#e2e8f0;border-radius:999px;overflow:hidden;';
                const barFill = document.createElement('span');
                const barColor = unit.mastery_pct >= 80 ? '#16a34a' : unit.mastery_pct >= 60 ? '#d97706' : '#dc2626';
                barFill.style.cssText = `display:block;height:100%;width:${Math.max(0, Math.min(100, unit.mastery_pct))}%;background:${barColor};border-radius:999px;`;
                barTrack.appendChild(barFill);
                const pctTxt = document.createElement('span');
                pctTxt.style.cssText = 'font-size:0.84rem;color:#334155;min-width:44px;text-align:right;';
                pctTxt.textContent = `${unit.mastery_pct}%`;
                rightWrap.append(barTrack, pctTxt);
                sum.append(nameSpan, rightWrap);
                det.appendChild(sum);

                const list = document.createElement('div');
                list.style.cssText = 'margin-top:10px;display:flex;flex-direction:column;gap:8px;border-top:1px solid #e2e8f0;padding-top:10px;';
                (unit.topics || []).forEach(t => {
                    const row = document.createElement('div');
                    row.style.cssText = 'display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap;padding:6px 8px;border-radius:8px;background:#f8fafc;';
                    const left = document.createElement('div');
                    left.style.cssText = 'display:flex;flex-direction:column;gap:2px;';
                    const tName = document.createElement('strong');
                    tName.style.cssText = 'font-size:0.88rem;color:#1e293b;';
                    tName.textContent = t.title || t.topic_id;
                    const tMeta = document.createElement('span');
                    tMeta.style.cssText = 'font-size:0.78rem;color:#64748b;';
                    tMeta.textContent = `${t.attempts} question${t.attempts === 1 ? '' : 's'} graded`;
                    left.append(tName, tMeta);

                    const right = document.createElement('div');
                    right.style.cssText = 'display:inline-flex;align-items:center;gap:8px;flex-wrap:wrap;';
                    right.appendChild(createStatusChip(t.status, t.accuracy_pct));
                    if (t.practiceable) {
                        const pBtn = document.createElement('button');
                        pBtn.type = 'button';
                        pBtn.className = 'btn-secondary btn-sm';
                        pBtn.textContent = 'Practice';
                        pBtn.addEventListener('click', () => launchPracticeTopic(t.topic_id, t.title));
                        right.appendChild(pBtn);
                    }
                    row.append(left, right);
                    list.appendChild(row);
                });
                det.appendChild(list);
                sec.appendChild(det);
            });
            container.appendChild(sec);
        }

        // 4. Past Submitted Scores
        if (subs.length > 0) {
            const sec = document.createElement('section');
            const h = document.createElement('h3');
            h.style.cssText = 'margin:0 0 10px;font-size:1.05rem;color:#0f172a;';
            h.textContent = '🗂 Past Submitted Scores';
            const wrap = document.createElement('div');
            wrap.style.overflowX = 'auto';
            const table = document.createElement('table');
            table.style.cssText = 'width:100%;border-collapse:collapse;font-size:0.88rem;';
            const thead = document.createElement('thead');
            const hr = document.createElement('tr');
            hr.style.cssText = 'background:#f8fafc;border-bottom:1px solid #cbd5e1;color:#475569;text-align:left;';
            ['Task', 'Class', 'Type', 'Score', 'Submitted', 'Actions'].forEach(col => {
                const th = document.createElement('th');
                th.style.padding = '8px 10px';
                th.textContent = col;
                hr.appendChild(th);
            });
            thead.appendChild(hr);
            table.appendChild(thead);
            const tbody = document.createElement('tbody');
            subs.forEach(sub => {
                const tr = document.createElement('tr');
                tr.style.borderBottom = '1px solid #e2e8f0';

                const tdTitle = document.createElement('td');
                tdTitle.style.cssText = 'padding:9px 10px;font-weight:600;color:#0f172a;';
                tdTitle.textContent = sub.title || 'Assessment';
                if (sub.has_teacher_comments) {
                    const fbBadge = document.createElement('span');
                    fbBadge.style.cssText = 'margin-left:8px;padding:2px 7px;border-radius:999px;font-size:0.72rem;font-weight:700;background:#eff6ff;color:#1d4ed8;border:1px solid #bfdbfe;';
                    fbBadge.textContent = '💬 Feedback';
                    tdTitle.appendChild(fbBadge);
                }

                const tdCls = document.createElement('td');
                tdCls.style.cssText = 'padding:9px 10px;color:#475569;';
                tdCls.textContent = sub.class_name || 'Class';

                const tdType = document.createElement('td');
                tdType.style.padding = '9px 10px';
                const typeBadge = document.createElement('span');
                const typeKey = sub.type === 'test' ? 'test' : sub.type === 'test_correction' ? 'correction' : 'assignment';
                typeBadge.className = `task-badge task-badge-${typeKey}`;
                typeBadge.style.marginLeft = '0';
                typeBadge.textContent = sub.type === 'test' ? 'Assessment' : sub.type === 'test_correction' ? 'Corrections' : 'Assignment';
                tdType.appendChild(typeBadge);

                const tdScore = document.createElement('td');
                tdScore.style.cssText = 'padding:9px 10px;font-weight:700;';
                tdScore.textContent = sub.score != null ? `${sub.score}%` : '—';

                const tdDate = document.createElement('td');
                tdDate.style.cssText = 'padding:9px 10px;color:#64748b;white-space:nowrap;';
                const d = sub.submitted_at ? new Date(sub.submitted_at) : null;
                tdDate.textContent = d && !Number.isNaN(d.getTime()) ? d.toLocaleDateString() : '—';

                const tdAct = document.createElement('td');
                tdAct.style.padding = '9px 10px';
                if (sub.results_released && typeof openStudentAssessmentReview === 'function') {
                    const rBtn = document.createElement('button');
                    rBtn.type = 'button';
                    rBtn.className = 'btn-secondary btn-sm';
                    rBtn.textContent = '📋 Review Results';
                    rBtn.addEventListener('click', () => openStudentAssessmentReview(sub.assessment_id, sub.title));
                    tdAct.appendChild(rBtn);
                } else {
                    const mute = document.createElement('span');
                    mute.style.cssText = 'font-size:0.78rem;color:#94a3b8;';
                    mute.textContent = '—';
                    tdAct.appendChild(mute);
                }

                tr.append(tdTitle, tdCls, tdType, tdScore, tdDate, tdAct);
                tbody.appendChild(tr);
            });
            table.appendChild(tbody);
            wrap.appendChild(table);
            sec.append(h, wrap);
            container.appendChild(sec);
        }
    }

    async function loadStudentProgress() {
        const container = document.getElementById('student-progress-content');
        if (!container || inFlight) return;
        const headers = typeof getAuthHeaders === 'function' ? getAuthHeaders() : {};
        if (!headers.Authorization || headers.Authorization === 'Bearer ') {
            container.replaceChildren();
            const p = document.createElement('p');
            p.style.cssText = 'color:#64748b;margin:0;';
            p.textContent = 'Sign in to track your unit mastery, past submitted scores, and recommended practice skills.';
            container.appendChild(p);
            return;
        }
        inFlight = true;
        container.replaceChildren();
        const loading = document.createElement('p');
        loading.style.cssText = 'color:#64748b;margin:0;';
        loading.textContent = 'Loading your mastery report…';
        container.appendChild(loading);
        try {
            const res = await fetch('/api/student/progress', { headers });
            const data = await res.json().catch(() => ({}));
            if (!res.ok) throw new Error(data.detail || `Could not load progress (${res.status}).`);
            renderProgress(data, container);
        } catch (err) {
            container.replaceChildren();
            const errP = document.createElement('p');
            errP.style.cssText = 'color:#b91c1c;margin:0;';
            errP.textContent = err.message || 'Could not load your progress.';
            container.appendChild(errP);
        } finally {
            inFlight = false;
        }
    }

    window.loadStudentProgress = loadStudentProgress;
})();
