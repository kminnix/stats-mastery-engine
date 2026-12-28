import math
from .seeded_rng import make_module_rng
random = make_module_rng()
from typing import Any, Dict, Sequence

from scipy.stats import chi2
from .inference_conditions import violations_enabled
from .reading_difficulty import apply_reading_difficulty


def _decision_step(
    p_value: float, alpha: float, conclusion: str, null_conclusion: str = ""
) -> Dict[str, Any]:
    reject = p_value <= alpha
    decision = "reject" if reject else "fail to reject"
    comparison = "less than or equal to" if reject else "greater than"
    evidence = "is convincing" if reject else "is not convincing"
    step = {
        "step_num": 4,
        "label": "Decision & Conclusion:",
        "input_type": "cloze",
        "components": [
            {
                "id": "chi-p-value",
                "type": "number",
                "input_type": "number",
                "placeholder": "P-value",
                "expected": [p_value],
                "tolerance": 0.001,
            },
            {
                "id": "chi-p-alpha",
                "type": "select",
                "options": [
                    {
                        "value": "less than or equal to",
                        "label": "less than or equal to",
                    },
                    {"value": "greater than", "label": "greater than"},
                ],
                "expected": [comparison],
            },
            {
                "id": "chi-alpha",
                "type": "number",
                "input_type": "number",
                "placeholder": "α",
                "expected": [alpha],
                "tolerance": 0.00001,
            },
            {
                "id": "chi-decision",
                "type": "select",
                "options": [
                    {"value": "reject", "label": "reject H₀"},
                    {"value": "fail to reject", "label": "fail to reject H₀"},
                ],
                "expected": [decision],
            },
            {
                "id": "chi-conclusion",
                "type": "select",
                "options": [
                    {"value": "is convincing", "label": "is convincing"},
                    {"value": "is not convincing", "label": "is not convincing"},
                ],
                "expected": [evidence],
            },
        ],
        "parts": [
            "Because the P-value ( ",
            {"component": "chi-p-value"},
            " ) is ",
            {"component": "chi-p-alpha"},
            " α = ",
            {"component": "chi-alpha"},
            ", we ",
            {"component": "chi-decision"},
            ". There ",
            {"component": "chi-conclusion"},
            " statistical evidence that ",
            conclusion,
            ".",
        ],
        "hint": r"Compare the \(P\)-value with \(\alpha\). If \(P \le \alpha\), reject \(H_0\); if \(P > \alpha\), fail to reject \(H_0\).",
    }
    if null_conclusion:
        step["components"].append({
            "id": "chi-conclusion-context",
            "type": "select",
            "options": [
                {"value": null_conclusion, "label": null_conclusion},
                {"value": conclusion, "label": conclusion},
            ],
            "expected": [conclusion],
        })
        step["parts"][-2] = {"component": "chi-conclusion-context"}
    return step


def _count_table(labels: Sequence[str], observed: Sequence[int], expected: Sequence[float]) -> str:
    rows = [
        rf"\text{{{label}}} & {count} & {value:.2f} & "
        rf"\frac{{({count} - {value:.2f})^2}}{{{value:.2f}}} = "
        rf"{(count - value) ** 2 / value:.4f}"
        for label, count, value in zip(labels, observed, expected)
    ]
    joined_rows = r" \\ ".join(rows)
    return (
        rf"\[\begin{{array}}{{l|c|c|c}} \text{{Category}} & O_i & E_i "
        rf"& \frac{{(O_i - E_i)^2}}{{E_i}} \\ \hline {joined_rows} \end{{array}}\]"
    )


def _hypotheses_step(null: str, alternative: str, distractor: str) -> Dict[str, Any]:
    options = [{"value": value, "label": value} for value in (null, alternative, distractor)]
    return {
        "step_num": 1,
        "label": "State Hypotheses:",
        "input_type": "cloze",
        "components": [
            {"id": "chi-null", "type": "select", "options": options, "expected": [null]},
            {"id": "chi-alternative", "type": "select", "options": options, "expected": [alternative]},
        ],
        "parts": [r"\(H_0\): ", {"component": "chi-null"}, r"; \(H_a\): ",
                  {"component": "chi-alternative"}, "."],
        "hint": r"\(H_0\) states the claimed distribution, independence, or identical distributions. \(H_a\) states a departure from that null.",
    }


def _choose_chi_violations() -> list[str]:
    if not violations_enabled():
        return []
    if random.random() >= 0.48:
        return []
    kinds = ["random", "ten_percent", "expected_counts"]
    first = random.choice(kinds)
    violations = [first]
    if random.random() < 0.15:
        violations.append(random.choice([k for k in kinds if k != first]))
    return violations


def _chi_met_component(component_id: str, is_met: bool) -> Dict[str, Any]:
    return {
        "id": component_id,
        "type": "select",
        "options": [
            {"value": "Met", "label": "Met"},
            {"value": "Not met", "label": "Not met"},
        ],
        "expected": ["Met" if is_met else "Not met"],
    }


def _conditions_step(
    minimum: float, formula: str, violations: Sequence[str] = ()
) -> Dict[str, Any]:
    failed_random = "random" in violations
    failed_ten_percent = "ten_percent" in violations
    failed_counts = "expected_counts" in violations or minimum < 5

    active: list[str] = []
    if failed_random:
        active.append("random")
    if failed_ten_percent:
        active.append("ten_percent")
    if failed_counts:
        active.append("expected_counts")

    met = "Met — all three conditions (Random, 10%, all expected counts E ≥ 5) are satisfied"
    not_met_random = "Not met — Random condition fails (not a random sample or random assignment)"
    not_met_ten_pct = "Not met — 10% Independence condition fails (n > 0.10N)"
    not_met_counts = "Not met — Large Counts fails (at least one expected count E < 5)"
    not_met_multi = "Not met — multiple conditions fail"

    options = [met, not_met_random, not_met_ten_pct, not_met_counts, not_met_multi]
    if len(active) >= 2:
        expected_verdict = not_met_multi
    elif failed_random:
        expected_verdict = not_met_random
    elif failed_ten_percent:
        expected_verdict = not_met_ten_pct
    elif failed_counts:
        expected_verdict = not_met_counts
    else:
        expected_verdict = met

    random.shuffle(options)
    return {
        "step_num": 2,
        "label": "Check Conditions:",
        "input_type": "cloze",
        "components": [
            _chi_met_component("chi-cond-random", not failed_random),
            _chi_met_component("chi-cond-ten-percent", not failed_ten_percent),
            _chi_met_component("chi-cond-counts", not failed_counts),
            {"id": "chi-min-expected", "type": "number", "input_type": "number", "placeholder": "Smallest E",
             "expected": [minimum], "tolerance": 0.05},
            {"id": "chi-conditions", "type": "select",
             "options": [{"value": value, "label": value} for value in options],
             "expected": [expected_verdict]},
        ],
        "parts": [
            "Random: ", {"component": "chi-cond-random"},
            " · 10% Rule: ", {"component": "chi-cond-ten-percent"},
            r" · Large Counts (\(E \ge 5\)): ", {"component": "chi-cond-counts"}, "<br>",
            r"Smallest expected count \(E_{\min}\): ", {"component": "chi-min-expected"}, "<br>",
            "Overall Verdict: ", {"component": "chi-conditions"},
        ],
        "hint": rf"Check randomization, \(n \le 0.10N\), and calculate every expected count using {formula} to verify whether \(E_{{\min}} \ge 5\).",
    }


def _calculation_steps(
    df: int, statistic: float, p_value: float, df_formula: str,
) -> list[Dict[str, Any]]:
    return [
        {
            "step_num": 3,
            "label": "Degrees of Freedom (df):",
            "input_type": "number",
            "placeholder": "df",
            "expected": [df],
            "tolerance": 0.01,
            "hint": rf"Use {df_formula}.",
        },
        {
            "step_num": 4,
            "label": "Test Statistic & P-value:",
            "input_type": "compound",
            "inputs": [
                {"id": "chi-statistic", "label": "χ²", "type": "number", "input_type": "math",
                 "math_symbols": ["sqrt", "frac", "parens"], "expected": [statistic], "tolerance": 0.05},
                {"id": "chi-test-p-value", "label": "P-value", "type": "number", "input_type": "number",
                 "expected": [p_value], "tolerance": 0.001},
            ],
            "hint": r"Sum \(\chi^2=\sum (O-E)^2/E\), then find the right-tail area \(P(\chi^2_{df}\geq\chi^2_{\mathrm{obs}})\).",
        },
    ]


def generate_chi_square_gof() -> Dict[str, Any]:
    scenarios = [
        (
            "M&M color breakdown",
            ["Blue", "Brown", "Green", "Orange", "Red", "Yellow"],
            [0.13, 0.14, 0.13, 0.20, 0.24, 0.16],
            "M&M's",
        ),
        (
            "store customer visits by weekday",
            ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"],
            [0.16, 0.18, 0.18, 0.19, 0.29],
            "store customer visits",
        ),
        (
            "genetic phenotype ratios",
            ["Phenotype A", "Phenotype B", "Phenotype C", "Phenotype D"],
            [0.25, 0.25, 0.25, 0.25],
            "offspring phenotypes",
        ),
    ]
    scenario, categories, proportions, sample_description = random.choice(scenarios)
    violations = _choose_chi_violations()
    if "expected_counts" in violations:
        min_p = min(proportions)
        low_n = max(12, int(math.ceil(2.2 / min_p)))
        high_n = max(low_n + 2, int(math.floor(4.6 / min_p)))
        n = random.randint(low_n, high_n)
    else:
        n = random.randint(100, 300)
    if "ten_percent" in violations:
        population_size = max(n + 5, int(n * random.uniform(2.5, 7.5)))
    else:
        population_size = n * 20
    sampling_weights = list(proportions)
    if random.random() < 0.55:
        donor_candidates = [i for i, p in enumerate(sampling_weights) if p >= 0.16]
        donor = random.choice(donor_candidates)
        recipient = random.choice([i for i in range(len(sampling_weights)) if i != donor])
        delta = random.uniform(0.05, min(0.085, sampling_weights[donor] - 0.05))
        sampling_weights[donor] -= delta
        sampling_weights[recipient] += delta
    observed = [0] * len(categories)
    for selected_category in random.choices(range(len(categories)), weights=sampling_weights, k=n):
        observed[selected_category] += 1

    expected = [n * proportion for proportion in proportions]
    df = len(categories) - 1
    chi2_stat = sum(
        (observed_count - expected_count) ** 2 / expected_count
        for observed_count, expected_count in zip(observed, expected)
    )
    p_value = float(chi2.sf(chi2_stat, df))
    alpha = random.choice([0.01, 0.05, 0.10])
    components = [
        (observed_count - expected_count) ** 2 / expected_count
        for observed_count, expected_count in zip(observed, expected)
    ]
    null_distribution = ", ".join(
        f"{category}: {proportion:.2f}"
        for category, proportion in zip(categories, proportions)
    )
    observed_table = (
        r"\[\begin{array}{l|c} "
        r"\text{Category} & O_i \\ \hline "
        + r" \\ ".join(
            rf"\text{{{category}}} & {count}"
            for category, count in zip(categories, observed)
        )
        + r" \end{array}\]"
    )
    sample_phrase = (
        random.choice((
            f"In a convenience sample of \\(n={n}\\)",
            f"In a voluntary-response sample of \\(n={n}\\)",
        ))
        if "random" in violations
        else f"In a random sample of \\(n={n}\\)"
    )
    prompt = (
        f"A researcher studies the {scenario}. Under the null hypothesis, the population "
        f"proportions are {null_distribution}. {sample_phrase} "
        f"from a population of \\(N={population_size}\\) "
        f"{sample_description}, the observed counts are shown below. At "
        f"\\(\\alpha={alpha:g}\\), test whether the observed category distribution differs "
        f"from the hypothesized distribution.<br><br>{observed_table}"
    )
    null = f"the category proportions for {sample_description} match the claimed distribution"
    alternative = f"at least one category proportion for {sample_description} differs from the claimed distribution"
    distractor = f"the observed counts for {sample_description} exactly equal their expected counts"
    min_exp = min(expected)
    cond_cmp = r"\geq 5" if min_exp >= 5 else r"< 5"
    cond_summary = (
        "All conditions are met."
        if not violations
        else f"Condition check fails ({', '.join(violations)}); calculations are shown for reference."
    )
    solution = (
        "<p><strong>Goodness-of-fit test</strong></p>"
        f"<p>\\(H_0\\): {null}. \\(H_a\\): {alternative}.</p>"
        f"<p>{'The sample is random.' if 'random' not in violations else 'The sample is not a random sample.'} "
        f"Using \\(E_i=np_i\\), "
        f"\\(E_{{\\min}}={n}({min(proportions):g})={min_exp:.2f}{cond_cmp}\\). "
        f"{cond_summary}</p>"
        f"<p>Degrees of freedom: \\(df=k-1={len(categories)}-1={df}\\).</p>"
        f"<p>Expected counts are \\(({', '.join(f'{value:.2f}' for value in expected)})\\). "
        f"The test statistic is "
        f"\\(\\chi^2=\\sum (O_i-E_i)^2/E_i={chi2_stat:.4f}\\), and "
        f"\\(P(\\chi^2_{{{df}}}\\geq {chi2_stat:.4f})={p_value:.4g}\\).</p>"
        f"<br><br>{_count_table(categories, observed, expected)}<br><br>"
        f"<p>Since the P-value {('≤' if p_value <= alpha else '>')} "
        f"\\(\\alpha={alpha:g}\\), {('reject' if p_value <= alpha else 'fail to reject')} "
        f"\\(H_0\\). There is "
        f"{'convincing' if p_value <= alpha else 'not convincing'} statistical evidence that the "
        "distribution of categories differs from the hypothesized distribution.</p>"
    )
    decision = _decision_step(p_value, alpha, alternative, null)
    decision["step_num"] = 5
    steps = [
        _hypotheses_step(null, alternative, distractor),
        _conditions_step(min_exp, r"\(E_i=np_i\)", violations),
        *_calculation_steps(df, chi2_stat, p_value, r"\(df=k-1\)"),
        decision,
    ]
    if p_value <= alpha:
        largest_index = max(range(len(components)), key=components.__getitem__)
        largest_contributor = categories[largest_index]
        direction = (
            "observed more than expected"
            if observed[largest_index] > expected[largest_index]
            else "observed fewer than expected"
        )
        steps.append(
            {
                "step_num": 6,
                "label": "Follow-Up Analysis (Largest Discrepancy):",
                "input_type": "cloze",
                "components": [
                    {
                        "id": "largest-contributor-category",
                        "type": "select",
                        "options": [
                            {"value": category, "label": category}
                            for category in categories
                        ],
                        "expected": [largest_contributor],
                    },
                    {
                        "id": "largest-contributor-direction",
                        "type": "select",
                        "options": [
                            {
                                "value": "observed more than expected",
                                "label": "observed more than expected",
                            },
                            {
                                "value": "observed fewer than expected",
                                "label": "observed fewer than expected",
                            },
                        ],
                        "expected": [direction],
                    },
                ],
                "parts": [
                    "The category contributing most to ",
                    r"\(\chi^2\)",
                    " is ",
                    {"component": "largest-contributor-category"},
                    "; it was ",
                    {"component": "largest-contributor-direction"},
                    ".",
                ],
                "hint": r"Compare \((O_i-E_i)^2/E_i\) across categories, then compare \(O_i\) with \(E_i\) for the largest contributor.",
            }
        )
        solution += (
            f"<p>The largest contribution is for {largest_contributor}: "
            f"\\((O-E)^2/E={components[largest_index]:.4f}\\); "
            f"the category had {direction}.</p>"
        )

    return {
        "type": "chi_gof",
        "title": "Chi-Square Goodness-of-Fit Test",
        "prompt": prompt,
        "steps": steps,
        "metadata": {
            "expected_pval": p_value, "expected_alpha": alpha,
            "expected_decision": "reject H0" if p_value <= alpha else "fail to reject H0",
            "alternative": "different", "parameter_description": sample_description,
            "alternative_statement": alternative,
            "null_statement": null,
            "sample_sizes": [n], "n": n, "population_size": population_size,
            "df": df, "statistic": chi2_stat, "p_value": p_value, "alpha": alpha,
            "expected_counts": expected,
            "minimum_expected_count": min_exp,
            "row_count": len(categories), "column_count": 1,
            "conditions_violation": violations[0] if violations else None,
            "conditions_violations": list(violations),
        },
        "solution": solution,
    }


def _matrix_latex(
    title: str,
    row_labels: Sequence[str],
    column_labels: Sequence[str],
    values: Sequence[Sequence[float]],
    formatter: str,
) -> str:
    column_spec = "c|" + "r" * len(column_labels)
    header = r"\text{" + title + r"} & " + " & ".join(
        rf"\text{{{label}}}" for label in column_labels
    )
    rows = [
        rf"\text{{{row_label}}} & "
        + " & ".join(format(value, formatter) for value in row)
        for row_label, row in zip(row_labels, values)
    ]
    joined_rows = r" \\ ".join(rows)
    return rf"\[\begin{{array}}{{{column_spec}}} {header} \\ \hline {joined_rows} \end{{array}}\]"


def _generate_chi_square_two_way(kind: str) -> Dict[str, Any]:
    if kind == "chi_independence":
        scenarios = [
            ("students", "grade level", "preferred study spot",
             ["Grade 9", "Grade 10", "Grade 11"], ["Library", "Home", "Cafe"],
             [[0.55, 0.30, 0.15], [0.35, 0.40, 0.25], [0.25, 0.30, 0.45]]),
            ("adults", "age bracket", "commuting mode",
             ["Age 18-34", "Age 35-54"], ["Car", "Transit", "Walk"],
             [[0.45, 0.40, 0.15], [0.65, 0.25, 0.10]]),
            ("college students", "major", "housing type",
             ["Science", "Arts"], ["On campus", "Off campus", "Family"],
             [[0.50, 0.30, 0.20], [0.30, 0.45, 0.25]]),
        ]
    else:
        scenarios = [
            ("patients", "treatment group", "recovery outcome",
             ["Control", "Treatment"], ["No improvement", "Improved", "Recovered"],
             [[0.55, 0.30, 0.15], [0.30, 0.35, 0.35]]),
            ("customers", "store", "satisfaction rating",
             ["Store A", "Store B"], ["Low", "Medium", "High"],
             [[0.30, 0.40, 0.30], [0.15, 0.35, 0.50]]),
            ("students", "class section", "course outcome",
             ["Morning", "Evening"], ["Pass", "Fail"],
             [[0.75, 0.25], [0.60, 0.40]]),
        ]
    population, row_variable, response, row_labels, column_labels, row_probabilities = random.choice(scenarios)
    row_count = len(row_labels)
    col_count = len(column_labels)
    shared_probs = [
        sum(row_probabilities[r][c] for r in range(row_count)) / row_count
        for c in range(col_count)
    ]
    if random.random() < 0.38:
        effective_probs = [list(shared_probs) for _ in range(row_count)]
    else:
        blend = random.uniform(0.70, 0.95)
        effective_probs = [
            [
                shared_probs[c] + blend * (row_probabilities[r][c] - shared_probs[c])
                for c in range(col_count)
            ]
            for r in range(row_count)
        ]
    violations = _choose_chi_violations()
    want_small_expected = "expected_counts" in violations
    if want_small_expected:
        found_small = False
        for _ in range(120):
            if kind == "chi_independence":
                n = random.randint(28, 56)
                cells = [(r, c) for r in range(row_count) for c in range(col_count)]
                weights = [effective_probs[r][c] / row_count for r, c in cells]
                draws = random.choices(cells, weights=weights, k=n)
                observed = [[draws.count((r, c)) for c in range(col_count)]
                            for r in range(row_count)]
            else:
                row_totals = [random.randint(10, 24) for _ in row_labels]
                observed = []
                for probabilities, row_total in zip(effective_probs, row_totals):
                    draws = random.choices(range(col_count), weights=probabilities, k=row_total)
                    observed.append([draws.count(column) for column in range(col_count)])
            row_totals = [sum(row) for row in observed]
            column_totals = [sum(row[c] for row in observed) for c in range(col_count)]
            grand_total = sum(row_totals)
            if grand_total <= 0 or any(rt == 0 for rt in row_totals) or any(ct == 0 for ct in column_totals):
                continue
            exp_vals = [row * col / grand_total for row in row_totals for col in column_totals]
            min_e = min(exp_vals)
            if 1.2 <= min_e <= 4.75:
                found_small = True
                break
        if not found_small:
            violations = [v for v in violations if v != "expected_counts"]
            want_small_expected = False

    if not want_small_expected:
        while True:
            if kind == "chi_independence":
                n = random.randint(150, 260)
                cells = [(r, c) for r in range(row_count) for c in range(col_count)]
                weights = [effective_probs[r][c] / row_count for r, c in cells]
                draws = random.choices(cells, weights=weights, k=n)
                observed = [[draws.count((r, c)) for c in range(col_count)]
                            for r in range(row_count)]
            else:
                row_totals = [random.randint(55, 130) for _ in row_labels]
                observed = []
                for probabilities, row_total in zip(effective_probs, row_totals):
                    draws = random.choices(range(col_count), weights=probabilities, k=row_total)
                    observed.append([draws.count(column) for column in range(col_count)])
            row_totals = [sum(row) for row in observed]
            column_totals = [sum(row[c] for row in observed) for c in range(col_count)]
            grand_total = sum(row_totals)
            if all(row * col / grand_total >= 5 for row in row_totals for col in column_totals):
                break
    independence = kind == "chi_independence"
    if "ten_percent" in violations:
        if independence:
            population_sizes = [max(grand_total + 4, int(grand_total * random.uniform(2.5, 7.5)))]
        else:
            population_sizes = [max(total + 4, int(total * random.uniform(2.5, 7.5))) for total in row_totals]
    else:
        population_sizes = (
            [grand_total * 20] if independence else [total * 20 for total in row_totals]
        )
    if independence:
        title = "Chi-Square Test for Independence"
        if "random" in violations:
            sampling = random.choice((
                f"A convenience sample of {population} who volunteered online is cross-classified by {row_variable} and {response}.",
                f"Voluntary responses from {population} who opted into a posted survey are cross-classified by {row_variable} and {response}.",
            ))
        else:
            sampling = f"A single random sample of {population} is cross-classified by {row_variable} and {response}."
        null = f"{row_variable} and {response} are independent in the population of {population}"
        alternative = f"{row_variable} and {response} are associated (not independent) in the population of {population}"
        distractor = f"every category of {row_variable} and {response} has the same population proportion"
    else:
        title = "Chi-Square Test for Homogeneity"
        if "random" in violations:
            sampling = random.choice((
                f"Self-selected volunteers of {population} from each {row_variable} group opted into the study.",
                f"Convenience groups of {population} who happened to attend each {row_variable} session were recorded.",
            ))
        else:
            sampling = f"Independent random samples of {population} are taken from each {row_variable} group."
        null = f"the distribution of {response} is the same across the {row_variable} populations"
        alternative = f"the distribution of {response} differs across the {row_variable} populations"
        distractor = f"every {response} category is equally likely within each {row_variable} group"
    row_totals = [sum(row) for row in observed]
    column_totals = [
        sum(observed[row][column] for row in range(row_count))
        for column in range(len(column_labels))
    ]
    grand_total = sum(row_totals)
    expected = [
        [
            row_totals[row] * column_totals[column] / grand_total
            for column in range(len(column_labels))
        ]
        for row in range(row_count)
    ]
    min_row, min_column = min(
        ((row, column) for row in range(row_count) for column in range(len(column_labels))),
        key=lambda cell: expected[cell[0]][cell[1]],
    )
    min_expected_val = expected[min_row][min_column]
    components = [
        [
            (observed[row][column] - expected[row][column]) ** 2 / expected[row][column]
            for column in range(len(column_labels))
        ]
        for row in range(row_count)
    ]
    chi2_stat = sum(sum(row) for row in components)
    df = (row_count - 1) * (len(column_labels) - 1)
    p_value = float(chi2.sf(chi2_stat, df))
    alpha = random.choice([0.01, 0.05, 0.10])

    observed_table = _matrix_latex(
        "Observed counts",
        row_labels,
        column_labels,
        observed,
        "d",
    )
    if independence:
        sampling += f" The population contains \\(N={population_sizes[0]}\\) individuals."
    else:
        sampling += " Population sizes for the groups are " + ", ".join(
            f"\\(N_{index + 1}={size}\\)" for index, size in enumerate(population_sizes)
        ) + "."
    prompt = (
        f"{sampling} The observed counts are shown below. At \\(\\alpha={alpha:g}\\), "
        f"test whether {alternative}.<br><br>{observed_table}"
    )
    expected_table = _matrix_latex(
        "Expected counts",
        row_labels,
        column_labels,
        expected,
        ".2f",
    )
    component_table = _matrix_latex(
        "Chi-square contributions",
        row_labels,
        column_labels,
        components,
        ".4f",
    )
    observed_with_totals = [
        f"{label} = {total}" for label, total in zip(row_labels, row_totals)
    ]
    cond_cmp = r"\geq 5" if min_expected_val >= 5 else r"< 5"
    cond_summary = (
        "All conditions are met."
        if not violations
        else f"Condition check fails ({', '.join(violations)}); calculations are shown for reference."
    )
    solution = (
        f"<p><strong>{title}</strong></p>"
        f"<p>H₀: {null}. Hₐ: {alternative}.</p>"
        f"<p>Row totals are {', '.join(observed_with_totals)}; column totals are "
        f"{', '.join(f'{label} = {total}' for label, total in zip(column_labels, column_totals))}; "
        f"the grand total is \\({grand_total}\\). Degrees of freedom: "
        f"\\(df=(r-1)(c-1)=({row_count}-1)({len(column_labels)}-1)={df}\\).</p>"
        f"<p>{'The sampling design is random.' if 'random' not in violations else 'The sampling design is not random.'} "
        f"Using \\(E_{{ij}}=R_iC_j/N\\), "
        f"the smallest expected count is for ({row_labels[min_row]}, {column_labels[min_column]}): "
        f"\\(E_{{\\min}}=\\frac{{{row_totals[min_row]}\\cdot {column_totals[min_column]}}}"
        f"{{{grand_total}}}={min_expected_val:.2f}{cond_cmp}\\). "
        f"{cond_summary}</p>"
        f"<br><br>{expected_table}<br><br>{component_table}<br><br>"
        f"<p>The test statistic is \\(\\chi^2=\\sum (O-E)^2/E={chi2_stat:.4f}\\); "
        f"\\(P(\\chi^2_{{{df}}}\\geq {chi2_stat:.4f})={p_value:.4g}\\).</p>"
        f"<p>Since the P-value {('≤' if p_value <= alpha else '>')} "
        f"\\(\\alpha={alpha:g}\\), {('reject' if p_value <= alpha else 'fail to reject')} "
        f"\\(H_0\\). There is "
        f"{'convincing' if p_value <= alpha else 'not convincing'} statistical evidence that "
        f"{alternative}.</p>"
    )
    decision = _decision_step(p_value, alpha, alternative, null)
    decision["step_num"] = 5
    return {
        "type": kind,
        "topic": kind,
        "title": title,
        "prompt": prompt,
        "steps": [
            _hypotheses_step(null, alternative, distractor),
            _conditions_step(min_expected_val, r"\(E_{ij}=R_iC_j/N\)", violations),
            *_calculation_steps(df, chi2_stat, p_value, r"\(df=(r-1)(c-1)\)"),
            decision,
        ],
        "metadata": {
            "expected_pval": p_value, "expected_alpha": alpha,
            "expected_decision": "reject H0" if p_value <= alpha else "fail to reject H0",
            "alternative": "different", "parameter_description": f"{row_variable} {response} {population}",
            "alternative_statement": alternative + " (the distribution differs from the null hypothesis)",
            "null_statement": null,
            "sample_sizes": [grand_total] if independence else row_totals,
            "population_sizes": population_sizes,
            "n": grand_total if independence else None,
            "population_size": population_sizes[0] if independence else None,
            "df": df, "statistic": chi2_stat, "p_value": p_value, "alpha": alpha,
            "expected_counts": [value for row in expected for value in row],
            "minimum_expected_count": min_expected_val,
            "row_count": row_count, "column_count": len(column_labels),
            "conditions_violation": violations[0] if violations else None,
            "conditions_violations": list(violations),
        },
        "solution": f"{observed_table}{solution}",
    }


def generate_chi_square_independence() -> Dict[str, Any]:
    return _generate_chi_square_two_way("chi_independence")


def generate_chi_square_homogeneity() -> Dict[str, Any]:
    return _generate_chi_square_two_way("chi_homogeneity")


def generate_chi_square_two_way() -> Dict[str, Any]:
    problem = random.choice([generate_chi_square_independence, generate_chi_square_homogeneity])()
    problem["type"] = "chi_two_way"
    problem["topic"] = "chi_two_way"
    return problem


def generate_chi_problem(
    topic: str = "random", reading_difficulty: str = "standard"
) -> Dict[str, Any]:
    if topic == "chi_gof":
        problem = generate_chi_square_gof()
    elif topic == "chi_two_way":
        problem = generate_chi_square_two_way()
    elif topic == "chi_independence":
        problem = generate_chi_square_independence()
    elif topic == "chi_homogeneity":
        problem = generate_chi_square_homogeneity()
    elif topic == "random":
        problem = random.choice(
            [generate_chi_square_gof, generate_chi_square_two_way]
        )()
    else:
        raise ValueError(f"Unknown chi-square topic: {topic}")
    return apply_reading_difficulty(problem, reading_difficulty)
