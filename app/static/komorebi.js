/* Komorebi (Clue Light) — Color-coded in-problem clue highlighter, KaTeX step guide,
   and teacher-controlled Show Setup scaffolding for QEDeram.org. */
(function (global) {
    'use strict';

    const HIGHLIGHT_PREF_KEY = 'qederam_komorebi_highlights';

    function isHighlightsEnabled() {
        try {
            return global.localStorage?.getItem(HIGHLIGHT_PREF_KEY) !== 'off';
        } catch (_ignore) {
            return true;
        }
    }

    function setHighlightsEnabled(enabled) {
        try {
            global.localStorage?.setItem(HIGHLIGHT_PREF_KEY, enabled ? 'on' : 'off');
        } catch (_ignore) {}
    }

    function escapeRegex(str) {
        return String(str).replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    }

    function fmtNum(val, decimals = 4) {
        const n = Number(val);
        if (!Number.isFinite(n)) return null;
        if (Number.isInteger(n)) return String(n);
        return String(Number(n.toFixed(decimals)));
    }

    function numberVariants(val) {
        const n = Number(val);
        if (!Number.isFinite(n)) return [];
        const out = new Set();
        const plain = fmtNum(n, 4);
        if (plain) out.add(plain);
        if (Math.abs(n) < 1 && n > 0) {
            const pct = fmtNum(n * 100, 2);
            if (pct) {
                out.add(`${pct}%`);
                out.add(`${pct} percent`);
            }
            const fixed2 = n.toFixed(2);
            out.add(fixed2);
            if (fixed2.startsWith('0.')) out.add(fixed2.slice(1));
        }
        return Array.from(out);
    }

    function buildNumberRegexes(val, prefixPattern = '') {
        return numberVariants(val).map(tok => {
            const escaped = escapeRegex(tok);
            const hasPct = tok.endsWith('%');
            const boundaryEnd = hasPct ? '' : '(?!\\d)';
            if (prefixPattern) {
                return new RegExp(`(?:${prefixPattern})\\s*${escaped}${boundaryEnd}`, 'i');
            }
            return new RegExp(`(?<!\\d)${escaped}${boundaryEnd}`, 'i');
        });
    }

    function clearHighlights(promptEl) {
        if (!promptEl) return;
        // Unwrap <mark class="komorebi-hl">
        const marks = promptEl.querySelectorAll('mark.komorebi-hl');
        marks.forEach(mark => {
            const parent = mark.parentNode;
            if (!parent) return;
            while (mark.firstChild) parent.insertBefore(mark.firstChild, mark);
            parent.removeChild(mark);
            parent.normalize();
        });
        // Strip classes from .katex spans and table cells
        promptEl.querySelectorAll('.komorebi-hl, .komorebi-hl-cell, .komorebi-pulse').forEach(el => {
            el.classList.remove(
                'komorebi-hl', 'komorebi-hl-cell', 'komorebi-pulse',
                'komorebi-hl-0', 'komorebi-hl-1', 'komorebi-hl-2', 'komorebi-hl-3'
            );
            el.removeAttribute('data-clue-idx');
            if (el.dataset.komorebiOrigTitle !== undefined) {
                if (el.dataset.komorebiOrigTitle) el.setAttribute('title', el.dataset.komorebiOrigTitle);
                else el.removeAttribute('title');
                delete el.dataset.komorebiOrigTitle;
            }
        });
    }

    function applyTagToElement(el, colorIdx, clue, isCell = false) {
        if (!el || el.hasAttribute('data-clue-idx')) return false;
        el.classList.add(isCell ? 'komorebi-hl-cell' : 'komorebi-hl', `komorebi-hl-${colorIdx % 4}`);
        el.setAttribute('data-clue-idx', String(colorIdx));
        el.dataset.komorebiOrigTitle = el.getAttribute('title') || '';
        el.setAttribute('title', `${clue.symbol}: ${clue.description}`);
        return true;
    }

    function highlightTextNodes(promptEl, regexList, colorIdx, clue, maxHits = 2) {
        if (!regexList || !regexList.length) return 0;
        let hits = 0;
        const walker = document.createTreeWalker(
            promptEl,
            NodeFilter.SHOW_TEXT,
            {
                acceptNode(node) {
                    if (!node.nodeValue || !node.nodeValue.trim()) return NodeFilter.FILTER_REJECT;
                    const p = node.parentElement;
                    if (!p) return NodeFilter.FILTER_REJECT;
                    if (p.closest('.katex, mark.komorebi-hl, script, style, svg, button, input, select')) {
                        return NodeFilter.FILTER_REJECT;
                    }
                    return NodeFilter.FILTER_ACCEPT;
                }
            }
        );
        const nodes = [];
        let n;
        while ((n = walker.nextNode())) nodes.push(n);

        for (const textNode of nodes) {
            if (hits >= maxHits) break;
            const text = textNode.nodeValue;
            for (const rx of regexList) {
                if (hits >= maxHits) break;
                const match = rx.exec(text);
                if (!match || !match[0]) continue;
                const start = match.index;
                const end = start + match[0].length;
                const before = text.slice(0, start);
                const matched = text.slice(start, end);
                const after = text.slice(end);
                const frag = document.createDocumentFragment();
                if (before) frag.appendChild(document.createTextNode(before));
                const mark = document.createElement('mark');
                mark.className = `komorebi-hl komorebi-hl-${colorIdx % 4}`;
                mark.setAttribute('data-clue-idx', String(colorIdx));
                mark.title = `${clue.symbol}: ${clue.description}`;
                mark.textContent = matched;
                frag.appendChild(mark);
                if (after) frag.appendChild(document.createTextNode(after));
                textNode.parentNode.replaceChild(frag, textNode);
                hits += 1;
                break;
            }
        }
        return hits;
    }

    function highlightKatexNodes(promptEl, katexRegexes, colorIdx, clue, maxHits = 2) {
        if (!katexRegexes || !katexRegexes.length) return 0;
        let hits = 0;
        const katexEls = promptEl.querySelectorAll('.katex');
        for (const el of katexEls) {
            if (hits >= maxHits) break;
            if (el.hasAttribute('data-clue-idx')) continue;
            const ann = el.querySelector('annotation');
            const raw = `${ann ? ann.textContent : ''} ${el.textContent || ''}`;
            if (katexRegexes.some(rx => rx.test(raw))) {
                if (applyTagToElement(el, colorIdx, clue, false)) hits += 1;
            }
        }
        return hits;
    }

    function highlightTableCells(promptEl, tableMatchers, colorIdx, clue) {
        if (!tableMatchers || !tableMatchers.length) return 0;
        const tables = promptEl.querySelectorAll('table');
        if (!tables.length) return 0;
        let hits = 0;
        tables.forEach(table => {
            const rows = Array.from(table.querySelectorAll('tr'));
            const headers = rows[0] ? Array.from(rows[0].querySelectorAll('th, td')).map(c => (c.textContent || '').trim().toLowerCase()) : [];
            tableMatchers.forEach(matcher => {
                if (matcher.type === 'minitab_col') {
                    const colIdx = headers.findIndex(h => matcher.colRx.test(h));
                    if (colIdx < 0) return;
                    rows.slice(1).forEach(row => {
                        const cells = Array.from(row.querySelectorAll('th, td'));
                        const firstText = (cells[0]?.textContent || '').trim().toLowerCase();
                        const rowMatches = matcher.rowRx ? matcher.rowRx.test(firstText) : !/^constant|intercept/i.test(firstText);
                        if (rowMatches && cells[colIdx]) {
                            if (applyTagToElement(cells[colIdx], colorIdx, clue, true)) hits += 1;
                        }
                    });
                } else if (matcher.type === 'row_label') {
                    rows.forEach(row => {
                        const cells = Array.from(row.querySelectorAll('th, td'));
                        if (cells.length && matcher.rowRx.test((cells[0].textContent || '').trim().toLowerCase())) {
                            cells.forEach(c => {
                                if (applyTagToElement(c, colorIdx, clue, true)) hits += 1;
                            });
                        }
                    });
                } else if (matcher.type === 'cell_text') {
                    rows.forEach(row => {
                        row.querySelectorAll('th, td').forEach(cell => {
                            if (matcher.textRx.test((cell.textContent || '').trim())) {
                                if (applyTagToElement(cell, colorIdx, clue, true)) hits += 1;
                            }
                        });
                    });
                }
            });
        });
        return hits;
    }

    function applyHighlights(promptEl, clues) {
        const matchedIndices = new Set();
        if (!promptEl) return matchedIndices;
        clearHighlights(promptEl);
        if (!isHighlightsEnabled() || !Array.isArray(clues) || !clues.length) return matchedIndices;

        clues.forEach((clue, idx) => {
            let hits = 0;
            if (clue.tableMatchers?.length) {
                hits += highlightTableCells(promptEl, clue.tableMatchers, idx, clue);
            }
            if (clue.katexPatterns?.length) {
                hits += highlightKatexNodes(promptEl, clue.katexPatterns, idx, clue, clue.maxHits || 2);
            }
            if (clue.patterns?.length && (hits === 0 || clue.matchBoth)) {
                hits += highlightTextNodes(promptEl, clue.patterns, idx, clue, clue.maxHits || 2);
            }
            if (hits > 0) matchedIndices.add(idx);
        });
        return matchedIndices;
    }

    function pulseClue(promptEl, clueIndex, options = {}) {
        if (!promptEl) return;
        const shouldScroll = Boolean(options && options.scroll === true);
        const targets = promptEl.querySelectorAll(`[data-clue-idx="${clueIndex}"]`);
        if (!targets.length) return;
        targets.forEach(el => {
            el.classList.remove('komorebi-pulse');
            void el.offsetWidth;
            el.classList.add('komorebi-pulse');
        });
        if (!shouldScroll) return;
        const first = targets[0];
        if (first && typeof first.scrollIntoView === 'function') {
            const rect = first.getBoundingClientRect();
            const stemPane = first.closest('.problem-stem-pane');
            if (stemPane) {
                const paneRect = stemPane.getBoundingClientRect();
                const insidePane = rect.top >= paneRect.top + 8 && rect.bottom <= paneRect.bottom - 8;
                const paneVisible = paneRect.top < window.innerHeight - 60 && paneRect.bottom > 60;
                if (!insidePane || !paneVisible) {
                    first.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
                }
            } else if (rect.top < 80 || rect.bottom > window.innerHeight - 80) {
                first.scrollIntoView({ behavior: 'smooth', block: 'center' });
            }
        }
    }

    function extractPromptNumbers(promptText) {
        const plain = String(promptText || '').replace(/<[^>]+>/g, ' ');
        const getMatch = (rx) => {
            const m = rx.exec(plain);
            return m ? m[1] : null;
        };
        return {
            plain,
            n: getMatch(/(?:\bn\s*=\s*|sample of\s+|survey of\s+|selected\s+|tosses?\s+|trials?\s+)(\d{1,5})\b/i),
            x: getMatch(/(?:\bx\s*=\s*)(\d{1,5})\b/i),
            conf: getMatch(/\b(80|85|90|92|95|96|98|99)%/i),
            alpha: getMatch(/(?:\\alpha|α|alpha|significance level(?:\s+of)?)\s*(?:=\s*)?(0?\.\d+|\d+%)/i)
        };
    }

    function buildCluesForStep(problem, step, modelTopic, label, stepMetadata, fallbackVariables) {
        const meta = problem?.metadata || {};
        const promptRaw = problem?.prompt || '';
        const parsed = extractPromptNumbers(promptRaw);
        const details = `${label || ''} ${stepMetadata || ''}`.toLowerCase();
        const isTest = /(?:^|[\s_])ht_|test_stat|slope_test|chi/.test(modelTopic);
        const isCI = /(?:^|[\s_])ci_|interval|slope_ci/.test(modelTopic);
        const isReg = /reg_/.test(modelTopic);
        const isChi = /chi|χ²|χ2/.test(modelTopic);
        const isProp = /prop/.test(modelTopic);
        const isMean = /mean|_t(?:_|$)|matched/.test(modelTopic);
        const isTwoSample = /2samp|two.sample/.test(modelTopic);
        const clues = [];

        const sampleN = meta.n ?? (Array.isArray(meta.sample_sizes) && meta.sample_sizes.length === 1 ? meta.sample_sizes[0] : null) ?? parsed.n;
        const n1 = Array.isArray(meta.sample_sizes) && meta.sample_sizes.length >= 2 ? meta.sample_sizes[0] : meta.n1;
        const n2 = Array.isArray(meta.sample_sizes) && meta.sample_sizes.length >= 2 ? meta.sample_sizes[1] : meta.n2;

        // 1. Conditions step: highlight randomization, sample/population sizes, shape/counts
        if (/condition/.test(details)) {
            clues.push({
                symbol: 'Random',
                description: 'Look for "random sample", "randomly assigned", or a bias clue (e.g., volunteers).',
                patterns: [
                    /\b(?:simple random sample|random sample|randomly selected|randomly assigned|random assignment|randomization|volunteers?|convenience sample|self-selected|non-?random)\b/i
                ]
            });
            const sizePatterns = [
                /\b(?:population of|total of|out of all|from a school of|among all|contains?)\s+[\d,]+/i
            ];
            if (sampleN) sizePatterns.push(...buildNumberRegexes(sampleN, 'n\\s*=|sample of|of'));
            if (n1) sizePatterns.push(...buildNumberRegexes(n1));
            if (n2) sizePatterns.push(...buildNumberRegexes(n2));
            clues.push({
                symbol: '10% / n',
                description: 'Compare sample size n to population size N (need n ≤ 10% of N).',
                katexPatterns: sampleN ? [new RegExp(`n\\s*=\\s*${escapeRegex(String(sampleN))}`)] : [/n_?[12]?\s*=\s*\d+/],
                patterns: sizePatterns,
                matchBoth: true
            });
            clues.push({
                symbol: isProp ? 'Large Counts' : 'Normality',
                description: isProp
                    ? 'Check expected successes and failures are all at least 10.'
                    : 'Check normal population, n ≥ 30 (CLT), or no strong skewness/outliers.',
                katexPatterns: meta.x != null ? [new RegExp(`x\\s*=\\s*${escapeRegex(String(meta.x))}`)] : [],
                patterns: [
                    /\b(?:approximately normal|normally distributed|bell-shaped|strongly skewed|skewed|outliers?|no strong skewness|symmetric)\b/i,
                    ...(meta.x != null ? buildNumberRegexes(meta.x) : [])
                ]
            });
            return clues;
        }

        // 2. Hypotheses step: highlight direction words + claimed null value
        if (/hypotheses/.test(details)) {
            clues.push({
                symbol: 'Direction (Hₐ)',
                description: 'Key comparison phrase that sets <, >, or ≠ in Hₐ.',
                patterns: [
                    /\b(?:greater than|more than|higher than|larger than|exceeds?|above|increased?|longer than|less than|fewer than|lower than|smaller than|below|decreased?|shorter than|differs? from|different from|not equal to|changed?|any difference)\b/i
                ]
            });
            if (meta.null_value !== undefined && meta.null_value !== null) {
                clues.push({
                    symbol: isProp ? 'p₀ (Null)' : isReg ? 'β₁ = 0' : 'μ₀ (Null)',
                    description: `Claimed null value (${meta.null_value}) used in H₀ and Hₐ.`,
                    katexPatterns: [new RegExp(`(?:p_?0|\\\\mu_?0|μ_?0)\\s*=\\s*${escapeRegex(String(meta.null_value))}`)],
                    patterns: buildNumberRegexes(meta.null_value)
                });
            }
            if (meta.alpha || meta.expected_alpha || parsed.alpha) {
                const aVal = meta.alpha ?? meta.expected_alpha ?? parsed.alpha;
                clues.push({
                    symbol: 'α',
                    description: 'Significance level for the test.',
                    katexPatterns: [/\\alpha\s*=|α\s*=/],
                    patterns: buildNumberRegexes(aVal)
                });
            }
            return clues;
        }

        // 3. Regression / Minitab output table steps
        if (isReg) {
            if (/slope|test statistic|standard error|margin of error|interval|bounds|equation|lsrl/.test(details)) {
                clues.push({
                    symbol: 'Slope (b)',
                    description: 'Read the explanatory variable row under Coef (or compute b = r · s_y / s_x).',
                    katexPatterns: [/\br\s*=\s*-?[\d.]+/],
                    patterns: [/\br\s*=\s*-?[\d.]+/i, /correlation[^.\d-]*-?0?\.\d+/i],
                    tableMatchers: [{ type: 'minitab_col', colRx: /^coef/i }]
                });
                clues.push({
                    symbol: /test|interval|margin|standard error/.test(details) ? 'SE(b)' : 'Intercept (a)',
                    description: /test|interval|margin|standard error/.test(details)
                        ? 'Read SE Coef on the explanatory variable row.'
                        : 'Read the Constant row under Coef (or compute a = ȳ − b·x̄).',
                    katexPatterns: [/s_y\s*=|s_x\s*=|\\bar\{y\}|\\bar\{x\}/],
                    tableMatchers: /test|interval|margin|standard error/.test(details)
                        ? [{ type: 'minitab_col', colRx: /se\s*coef/i }]
                        : [{ type: 'minitab_col', colRx: /^coef/i, rowRx: /constant|intercept/i }]
                });
            }
            if (/degrees of freedom|critical value|p-value/.test(details)) {
                if (sampleN) {
                    clues.push({
                        symbol: 'n (df = n − 2)',
                        description: `Sample size n = ${sampleN}; regression slope uses df = n − 2.`,
                        katexPatterns: [new RegExp(`n\\s*=\\s*${escapeRegex(String(sampleN))}`)],
                        patterns: buildNumberRegexes(sampleN)
                    });
                }
            }
            if (/r.?squared|r-sq/.test(details)) {
                clues.push({
                    symbol: 'R²',
                    description: 'Percent of variation in y explained by the linear relationship with x.',
                    patterns: [/R-?Sq\s*=?\s*[\d.]+%?/i],
                    tableMatchers: [{ type: 'cell_text', textRx: /R-?Sq|R²/i }]
                });
            }
            if (clues.length) return clues;
        }

        // 4. Confidence Interval / Hypothesis Test numeric steps
        if (isCI || isTest) {
            if (/critical value|degrees of freedom/.test(details)) {
                const conf = meta.confidence ?? parsed.conf;
                if (conf) {
                    clues.push({
                        symbol: 'C%',
                        description: `Confidence level (${conf}%) determines the tail area (1 − C)/2.`,
                        patterns: [new RegExp(`\\b${escapeRegex(String(conf))}%`, 'i')]
                    });
                }
                if (sampleN) {
                    clues.push({
                        symbol: 'n',
                        description: `Sample size n = ${sampleN} (for 1-sample t, df = n − 1).`,
                        katexPatterns: [new RegExp(`n\\s*=\\s*${escapeRegex(String(sampleN))}`)],
                        patterns: buildNumberRegexes(sampleN)
                    });
                } else if (n1 && n2) {
                    clues.push({
                        symbol: 'n₁, n₂',
                        description: `Sample sizes (${n1} and ${n2}) determine degrees of freedom.`,
                        katexPatterns: [/n_?1\s*=|n_?2\s*=/],
                        patterns: [...buildNumberRegexes(n1), ...buildNumberRegexes(n2)]
                    });
                }
                if (clues.length) return clues;
            }

            if (/p-value|decision|conclusion/.test(details)) {
                const aVal = meta.alpha ?? meta.expected_alpha ?? parsed.alpha;
                if (aVal) {
                    clues.push({
                        symbol: 'α',
                        description: `Compare P-value against α = ${aVal}.`,
                        katexPatterns: [/\\alpha\s*=|α\s*=/],
                        patterns: buildNumberRegexes(aVal)
                    });
                }
                clues.push({
                    symbol: 'Tail (Hₐ)',
                    description: 'Determines left tail (<), right tail (>), or two-tailed (≠, multiply by 2).',
                    patterns: [
                        /\b(?:greater than|more than|higher than|exceeds?|less than|fewer than|lower than|differs? from|different from|not equal)\b/i
                    ]
                });
                return clues;
            }

            if (/interpret/.test(details)) {
                const conf = meta.confidence ?? parsed.conf;
                if (conf) {
                    clues.push({
                        symbol: 'C%',
                        description: `Start with "We are ${conf}% confident that..." (never "probability").`,
                        patterns: [new RegExp(`\\b${escapeRegex(String(conf))}%`, 'i')]
                    });
                }
                if (meta.parameter_description) {
                    const phrase = String(meta.parameter_description).split(/\s+/).slice(0, 6).join(' ');
                    clues.push({
                        symbol: 'Parameter',
                        description: 'State the true population parameter in context.',
                        patterns: [new RegExp(escapeRegex(phrase), 'i')]
                    });
                }
                clues.push({
                    symbol: '(L, U)',
                    description: 'Include the interval lower and upper bounds with units.',
                    patterns: []
                });
                return clues;
            }

            // Point estimate / SE / MOE / Test Stat / Bounds
            if (isProp && !isTwoSample) {
                if (meta.x !== undefined && meta.x !== null) {
                    clues.push({
                        symbol: 'x',
                        description: `Number of successes in the sample (${meta.x}).`,
                        katexPatterns: [new RegExp(`x\\s*=\\s*${escapeRegex(String(meta.x))}`)],
                        patterns: buildNumberRegexes(meta.x)
                    });
                }
                if (sampleN) {
                    clues.push({
                        symbol: 'n',
                        description: `Sample size (${sampleN}).`,
                        katexPatterns: [new RegExp(`n\\s*=\\s*${escapeRegex(String(sampleN))}`)],
                        patterns: buildNumberRegexes(sampleN)
                    });
                }
                if (isTest && meta.null_value !== undefined && meta.null_value !== null) {
                    clues.push({
                        symbol: 'p₀',
                        description: `Null proportion (${meta.null_value}) — use p₀ in the test SE formula!`,
                        katexPatterns: [new RegExp(`p_?0\\s*=\\s*${escapeRegex(String(meta.null_value))}`)],
                        patterns: buildNumberRegexes(meta.null_value)
                    });
                } else if (meta.confidence) {
                    clues.push({
                        symbol: 'C%',
                        description: `Confidence level (${meta.confidence}%) sets z*.`,
                        patterns: [new RegExp(`\\b${escapeRegex(String(meta.confidence))}%`, 'i')]
                    });
                }
                if (clues.length) return clues;
            }

            if (isMean && !isTwoSample) {
                const meanVal = meta.xbar ?? meta.d_bar ?? meta.point;
                const sdVal = meta.s ?? meta.s_d;
                if (meanVal !== undefined && meanVal !== null) {
                    clues.push({
                        symbol: /matched/.test(modelTopic) ? 'd̄' : 'x̄',
                        description: `Sample mean (${meanVal}).`,
                        katexPatterns: [new RegExp(`(?:\\\\bar\\{[xd]\\}|[xd]̄)\\s*=\\s*${escapeRegex(String(meanVal))}`)],
                        patterns: buildNumberRegexes(meanVal)
                    });
                }
                if (sdVal !== undefined && sdVal !== null) {
                    clues.push({
                        symbol: /matched/.test(modelTopic) ? 's_d' : 's',
                        description: `Sample standard deviation (${sdVal}).`,
                        katexPatterns: [new RegExp(`s(?:_d)?\\s*=\\s*${escapeRegex(String(sdVal))}`)],
                        patterns: buildNumberRegexes(sdVal)
                    });
                }
                if (sampleN) {
                    clues.push({
                        symbol: 'n',
                        description: `Sample size (${sampleN}).`,
                        katexPatterns: [new RegExp(`n\\s*=\\s*${escapeRegex(String(sampleN))}`)],
                        patterns: buildNumberRegexes(sampleN)
                    });
                }
                if (isTest && meta.null_value !== undefined && meta.null_value !== null) {
                    clues.push({
                        symbol: 'μ₀',
                        description: `Claimed null mean (${meta.null_value}).`,
                        katexPatterns: [new RegExp(`(?:\\\\mu_?0|μ_?0)\\s*=\\s*${escapeRegex(String(meta.null_value))}`)],
                        patterns: buildNumberRegexes(meta.null_value)
                    });
                }
                if (clues.length) return clues;
            }
        }

        // 5. Chi-Square
        if (isChi) {
            clues.push({
                symbol: 'O (Observed)',
                description: 'Observed counts in each cell/category of the table.',
                tableMatchers: [{ type: 'row_label', rowRx: /observed|count/i }]
            });
            if (sampleN) {
                clues.push({
                    symbol: 'N',
                    description: `Grand total sample size (${sampleN}).`,
                    katexPatterns: [new RegExp(`[nN]\\s*=\\s*${escapeRegex(String(sampleN))}`)],
                    patterns: buildNumberRegexes(sampleN)
                });
            }
            if (meta.alpha) {
                clues.push({
                    symbol: 'α',
                    description: `Significance level (${meta.alpha}).`,
                    katexPatterns: [/\\alpha\s*=|α\s*=/],
                    patterns: buildNumberRegexes(meta.alpha)
                });
            }
            return clues;
        }

        // 6. Binomial / Geometric / Normal / Sampling Dist
        if (/prob_binom_geom|binomial|geometric/.test(modelTopic)) {
            clues.push({
                symbol: 'n (Trials)',
                description: 'Fixed number of independent trials.',
                katexPatterns: [/n\s*=\s*\d+/],
                patterns: [/\b(?:of|selects?|chooses?|inspects?|flips?|rolls?|tests?|trials?)\s+\d{1,4}\b/i]
            });
            clues.push({
                symbol: 'p (Prob)',
                description: 'Probability of success on a single trial (enter as a decimal).',
                katexPatterns: [/p\s*=\s*0?\.\d+/],
                patterns: [/\b\d+(?:\.\d+)?%/i, /\b0\.\d+\b/]
            });
            clues.push({
                symbol: 'k (Target)',
                description: 'Target number of successes and inequality ("at least", "at most", "exactly").',
                patterns: [/\b(?:at least|at most|no more than|no fewer than|more than|fewer than|exactly|first)\s+\d+\b/i]
            });
            return clues;
        }

        if (/(?:^|[\s_])(?:random|between|left_tail|right_tail|inverse|empirical_rule|z_score|normal)/.test(modelTopic) || /sampling_dist|sampling_mean|sampling_proportion/.test(modelTopic)) {
            clues.push({
                symbol: 'μ (Mean)',
                description: 'Center (mean) of the distribution.',
                katexPatterns: [/\\mu\s*=|μ\s*=/],
                patterns: [/mean(?:\s+of)?\s+(?:[\d.]+)/i]
            });
            clues.push({
                symbol: 'σ (SD)',
                description: 'Spread (standard deviation) of the distribution.',
                katexPatterns: [/\\sigma\s*=|σ\s*=/],
                patterns: [/standard deviation(?:\s+of)?\s+(?:[\d.]+)/i]
            });
            if (sampleN) {
                clues.push({
                    symbol: 'n',
                    description: `Sample size (${sampleN}) scales the standard error.`,
                    katexPatterns: [new RegExp(`n\\s*=\\s*${escapeRegex(String(sampleN))}`)],
                    patterns: buildNumberRegexes(sampleN)
                });
            }
            return clues;
        }

        // Fallback: preserve existing symbol/description chips cleanly
        return (fallbackVariables || []).map(([symbol, description]) => ({
            symbol,
            description,
            patterns: [],
            katexPatterns: []
        }));
    }

    function buildFormulaAndToolTip(modelTopic, label, stepMetadata, fallbackFormula) {
        const details = `${label || ''} ${stepMetadata || ''}`.toLowerCase();
        const isTest = /(?:^|[\s_])ht_|test_stat|slope_test/.test(modelTopic);
        const isCI = /(?:^|[\s_])ci_|interval|slope_ci/.test(modelTopic);
        const isProp = /prop/.test(modelTopic);
        const isMean = /mean|_t(?:_|$)|matched/.test(modelTopic);
        const isTwoSample = /2samp|two.sample/.test(modelTopic);
        const isChi = /chi|χ²|χ2/.test(modelTopic);
        const isReg = /reg_/.test(modelTopic);

        let formulaLatex = null;
        let actionSummary = null;
        let toolTip = null;

        if (/condition/.test(details)) {
            actionSummary = 'Check each condition using the highlighted clues in the scenario.';
            return { formulaLatex, actionSummary, toolTip };
        }
        if (/hypotheses/.test(details)) {
            formulaLatex = isProp
                ? (isTwoSample ? 'H_0: p_1 - p_2 = 0, \\quad H_a: p_1 - p_2 \\; [<, >, \\neq] \\; 0' : 'H_0: p = p_0, \\quad H_a: p \\; [<, >, \\neq] \\; p_0')
                : isReg
                    ? 'H_0: \\beta_1 = 0, \\quad H_a: \\beta_1 \\; [<, >, \\neq] \\; 0'
                    : (isTwoSample ? 'H_0: \\mu_1 - \\mu_2 = 0, \\quad H_a: \\mu_1 - \\mu_2 \\; [<, >, \\neq] \\; 0' : 'H_0: \\mu = \\mu_0, \\quad H_a: \\mu \\; [<, >, \\neq] \\; \\mu_0');
            actionSummary = 'Use the highlighted direction phrase to pick the inequality in Hₐ, and use the population parameter (never a sample statistic).';
            return { formulaLatex, actionSummary, toolTip };
        }
        if (/interpret/.test(details) && isCI) {
            actionSummary = 'Include (1) confidence level C%, (2) the population parameter in context, and (3) your (L, U) interval bounds — never say "probability".';
            return { formulaLatex, actionSummary, toolTip };
        }
        if (/critical value/.test(details)) {
            formulaLatex = isProp
                ? 'z^* \\text{ for } C\\% \\text{ confidence } \\Big(\\text{tail area } = \\frac{1 - C}{2}\\Big)'
                : 't^* \\text{ for } C\\% \\text{ confidence with } df';
            actionSummary = 'Find the critical multiplier for the highlighted confidence level.';
            toolTip = isProp
                ? '📋 Formulas & Tables → z* row (or 📊 Stats & Plots → Inverse Normal)'
                : '📋 Formulas & Tables → t-Table (or 📊 Stats & Plots → Normal / t)';
            return { formulaLatex, actionSummary, toolTip };
        }
        if (/margin of error/.test(details) && isCI) {
            if (isProp && !isTwoSample) {
                formulaLatex = 'E = z^* \\cdot \\sqrt{\\frac{\\hat{p}(1 - \\hat{p})}{n}}';
            } else if (isProp && isTwoSample) {
                formulaLatex = 'E = z^* \\cdot \\sqrt{\\frac{\\hat{p}_1(1-\\hat{p}_1)}{n_1} + \\frac{\\hat{p}_2(1-\\hat{p}_2)}{n_2}}';
            } else if (isMean && !isTwoSample) {
                formulaLatex = 'E = t^* \\cdot \\frac{s}{\\sqrt{n}}';
            } else if (isMean && isTwoSample) {
                formulaLatex = 'E = t^* \\cdot \\sqrt{\\frac{s_1^2}{n_1} + \\frac{s_2^2}{n_2}}';
            } else {
                formulaLatex = 'E = (\\text{Critical Value}) \\cdot SE';
            }
            actionSummary = 'Multiply your critical value by the standard error using the highlighted sample values.';
            toolTip = '🖩 You can type arithmetic expressions directly into the answer box or use the Calculator.';
            return { formulaLatex, actionSummary, toolTip };
        }
        if (/lower bound|upper bound|interval bounds/.test(details) && isCI) {
            formulaLatex = 'L = \\text{Estimate} - E, \\qquad U = \\text{Estimate} + E';
            actionSummary = 'Subtract the Margin of Error from the point estimate for L, and add it for U.';
            return { formulaLatex, actionSummary, toolTip };
        }
        if (/test statistic|standard error/.test(details) && isTest) {
            if (isProp && !isTwoSample) {
                formulaLatex = 'z = \\frac{\\hat{p} - p_0}{\\sqrt{\\frac{p_0(1 - p_0)}{n}}}';
                actionSummary = 'Compute sample proportion p̂ = x/n, then divide (p̂ − p₀) by the null standard error (using p₀!).';
            } else if (isMean && !isTwoSample) {
                formulaLatex = 't = \\frac{\\bar{x} - \\mu_0}{s / \\sqrt{n}}';
                actionSummary = 'Divide the difference between sample mean and null mean by SE = s / √n.';
            } else if (isReg) {
                formulaLatex = 't = \\frac{b - 0}{SE(b)}';
                actionSummary = 'Divide the highlighted Slope Coef by its SE Coef from the regression output table.';
            } else {
                formulaLatex = '\\text{Test Statistic} = \\frac{\\text{Observed Statistic} - \\text{Null Value}}{SE}';
                actionSummary = 'Standardize the observed difference by dividing by the standard error.';
            }
            toolTip = '🖩 Use the Calculator (or enter the expression directly).';
            return { formulaLatex, actionSummary, toolTip };
        }
        if (/p-value/.test(details)) {
            formulaLatex = 'P\\text{-value} = P(\\text{result at least as extreme as observed} \\mid H_0)';
            actionSummary = 'Find the tail area beyond your test statistic in the direction of Hₐ (double it for ≠).';
            toolTip = isChi
                ? '📊 Open Stats & Plots → Chi-Square (right tail area)'
                : '📊 Open Stats & Plots → Normal / t Curve to shade the tail area';
            return { formulaLatex, actionSummary, toolTip };
        }
        if (/decision|conclusion/.test(details)) {
            formulaLatex = 'P\\text{-value} \\le \\alpha \\;\\Rightarrow\\; \\text{Reject } H_0 \\qquad | \\qquad P\\text{-value} > \\alpha \\;\\Rightarrow\\; \\text{Fail to Reject } H_0';
            actionSummary = 'Compare your P-value to the highlighted α level, then state evidence for Hₐ in context.';
            return { formulaLatex, actionSummary, toolTip };
        }
        if (isChi) {
            formulaLatex = '\\chi^2 = \\sum \\frac{(O - E)^2}{E}, \\qquad E = \\frac{\\text{Row Total} \\times \\text{Col Total}}{N}';
            actionSummary = 'Compare each observed count O to its expected count E.';
            toolTip = '📊 Open Stats & Plots → Chi-Square for P-values';
            return { formulaLatex, actionSummary, toolTip };
        }
        if (/prob_binom_geom|binomial|geometric/.test(modelTopic)) {
            const isGeom = /geom|first/i.test(`${modelTopic} ${details}`);
            formulaLatex = isGeom
                ? 'P(X = k) = (1 - p)^{k-1} p, \\quad \\mu = \\frac{1}{p}'
                : 'P(X = k) = \\binom{n}{k} p^k (1 - p)^{n-k}, \\quad \\mu = np, \\; \\sigma = \\sqrt{np(1-p)}';
            actionSummary = isGeom
                ? 'Identify single-trial probability p and trial k of the first success.'
                : 'Identify trials n, success probability p, and target count k from the highlighted clues.';
            toolTip = isGeom
                ? '📊 Open Stats & Plots → Geometric calculator'
                : '📊 Open Stats & Plots → Binomial calculator';
            return { formulaLatex, actionSummary, toolTip };
        }
        if (/(?:^|[\s_])(?:random|between|left_tail|right_tail|inverse|z_score|normal)/.test(modelTopic)) {
            formulaLatex = 'z = \\frac{x - \\mu}{\\sigma}';
            actionSummary = 'Standardize the highlighted value using the mean μ and standard deviation σ.';
            toolTip = '📊 Open Stats & Plots → Normal / t Curve';
            return { formulaLatex, actionSummary, toolTip };
        }

        return {
            formulaLatex: null,
            actionSummary: fallbackFormula || 'Use the highlighted clues in the scenario to complete this step.',
            toolTip: null
        };
    }

    function buildStepSetupLatex(problem, step, modelTopic, label, stepMetadata) {
        const meta = problem?.metadata || {};
        const details = `${label || ''} ${stepMetadata || ''}`.toLowerCase();
        const isTest = /(?:^|[\s_])ht_|test_stat|slope_test/.test(modelTopic);
        const isCI = /(?:^|[\s_])ci_|interval|slope_ci/.test(modelTopic);
        const isProp = /prop/.test(modelTopic);
        const isMean = /mean|_t(?:_|$)|matched/.test(modelTopic);
        const isTwoSample = /2samp|two.sample/.test(modelTopic);
        const sampleN = meta.n ?? (Array.isArray(meta.sample_sizes) && meta.sample_sizes.length === 1 ? meta.sample_sizes[0] : null);

        if (/point estimate/.test(details) && isProp && !isTwoSample && meta.x != null && sampleN) {
            return `\\hat{p} = \\frac{${meta.x}}{${sampleN}}`;
        }
        if (/degrees of freedom/.test(details) && sampleN) {
            const sub = /reg_/.test(modelTopic) ? 2 : 1;
            return `df = ${sampleN} - ${sub}`;
        }
        if (/critical value/.test(details) && meta.confidence) {
            const c = Number(meta.confidence);
            const cDec = c > 1 ? c / 100 : c;
            const tail = fmtNum((1 - cDec) / 2, 4);
            return isProp
                ? `\\text{One-tail area} = \\frac{1 - ${fmtNum(cDec, 2)}}{2} = ${tail} \\;\\Rightarrow\\; \\text{invNorm}(${fmtNum(1 - Number(tail), 4)})`
                : `df = ${meta.df ?? (sampleN ? sampleN - 1 : 'n-1')}, \\quad \\text{One-tail area} = ${tail}`;
        }
        if (/margin of error/.test(details) && isCI) {
            if (isProp && !isTwoSample && meta.phat != null && sampleN && meta.critical != null) {
                const q = fmtNum(1 - Number(meta.phat), 4);
                return `E = (${meta.critical}) \\cdot \\sqrt{\\frac{(${meta.phat})(${q})}{${sampleN}}}`;
            }
            if (isMean && !isTwoSample && meta.s != null && sampleN && meta.critical != null) {
                return `E = (${meta.critical}) \\cdot \\frac{${meta.s}}{\\sqrt{${sampleN}}}`;
            }
        }
        if (/lower bound/.test(details) && isCI && meta.point != null && meta.margin != null) {
            return `L = ${fmtNum(meta.point, 4)} - ${fmtNum(meta.margin, 4)}`;
        }
        if (/upper bound/.test(details) && isCI && meta.point != null && meta.margin != null) {
            return `U = ${fmtNum(meta.point, 4)} + ${fmtNum(meta.margin, 4)}`;
        }
        if (/test statistic|standard error/.test(details) && isTest) {
            if (isProp && !isTwoSample && meta.null_value != null && sampleN) {
                const p0 = Number(meta.null_value);
                const q0 = fmtNum(1 - p0, 4);
                const statPart = meta.sample_statistic != null ? fmtNum(meta.sample_statistic, 4) : '\\hat{p}';
                return `SE = \\sqrt{\\frac{(${p0})(${q0})}{${sampleN}}}, \\qquad z = \\frac{${statPart} - ${p0}}{SE}`;
            }
            if (isMean && !isTwoSample && meta.null_value != null && sampleN && meta.sample_statistic != null && meta.standard_error != null) {
                return `t = \\frac{${fmtNum(meta.sample_statistic, 4)} - ${meta.null_value}}{${fmtNum(meta.standard_error, 4)}}`;
            }
        }
        if (/p-value/.test(details) && isTest && meta.stat != null && meta.alternative) {
            const sym = isProp ? 'Z' : 'T';
            const op = meta.alternative === '<' ? '\\le' : meta.alternative === '>' ? '\\ge' : '\\ge';
            const val = meta.alternative === '!=' ? `|${fmtNum(meta.stat, 3)}|` : fmtNum(meta.stat, 3);
            return meta.alternative === '!='
                ? `P\\text{-value} = 2 \\cdot P(${sym} \\ge ${val})`
                : `P\\text{-value} = P(${sym} ${op} ${val})`;
        }
        if (/decision|conclusion/.test(details) && isTest && meta.alpha != null) {
            return `\\text{Compare your } P\\text{-value against } \\alpha = ${meta.alpha}`;
        }
        return null;
    }

    function renderKaTeXSafe(el) {
        if (global.renderMathInElement && el) {
            try {
                global.renderMathInElement(el, {
                    delimiters: [
                        { left: '$$', right: '$$', display: true },
                        { left: '\\(', right: '\\)', display: false }
                    ],
                    throwOnError: false
                });
            } catch (_ignore) {}
        }
    }

    function buildGuidance(opts) {
        const {
            problem,
            step,
            stepState,
            modelTopic,
            label,
            stepMetadata,
            fallbackFormula,
            fallbackVariables,
            setupHelpMode = 'off'
        } = opts || {};

        const clues = buildCluesForStep(problem, step, modelTopic || '', label || '', stepMetadata || '', fallbackVariables || []);
        const { formulaLatex, actionSummary, toolTip } = buildFormulaAndToolTip(
            modelTopic || '',
            label || '',
            stepMetadata || '',
            fallbackFormula || ''
        );
        const setupLatex = buildStepSetupLatex(problem, step, modelTopic || '', label || '', stepMetadata || '');
        const missedOnce = Boolean(stepState && stepState.attemptsUsed > 0 && !stepState.earnedCredit);
        let setupStatus = 'hidden';
        if (setupLatex) {
            if (setupHelpMode === 'always') setupStatus = 'button';
            else if (setupHelpMode === 'after_miss' && missedOnce) setupStatus = 'unlocked';
        }

        return {
            clues,
            formulaLatex,
            actionSummary,
            toolTip,
            setupLatex,
            setupStatus
        };
    }

    global.Komorebi = {
        isHighlightsEnabled,
        setHighlightsEnabled,
        clearHighlights,
        applyHighlights,
        pulseClue,
        buildGuidance,
        renderKaTeXSafe
    };
})(window);
