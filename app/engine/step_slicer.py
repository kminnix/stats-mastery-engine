"""Single-step drill registry and multi-step problem slicing utilities."""

from copy import deepcopy
import html
from .seeded_rng import make_module_rng
random = make_module_rng()
import re
from typing import Any, Dict, List, Optional, Union

from app.engine.catalog import TARGETED_STEP_LABELS
from app.engine.chi_square import generate_chi_problem
from app.engine.confidence_intervals import generate_ci_problem
from app.engine.foundations import generate_foundations_problem
from app.engine.hypothesis_testing import generate_ht_problem
from app.engine.input_types import tag_problem_input_types
from app.engine.linear_regression import generate_regression_problem
from app.engine.probability_sampling import generate_prob_sampling_problem
from app.engine.reading_difficulty import apply_reading_difficulty
from app.engine.study_design import generate_study_design_problem

SINGLE_STEP_TOPICS = {
    "eda_five_num": ("foundations", "eda_summary", "five_num"),
    "eda_iqr_fences": ("foundations", "eda_summary", "iqr"),
    "eda_mean_sd": ("foundations", "eda_summary", "mean_sd"),
    "rv_transform": ("foundations", "rv_transform_combine", "transform"),
    "rv_combine": ("foundations", "rv_transform_combine", "combine"),
    "prob_marginal_joint": ("foundations", "prob_twoway", "marginal"),
    "prob_conditional": ("foundations", "prob_twoway", "cond_prob"),
    "prob_discrete_rv_missing": ("prob_sampling", "prob_discrete_rv", 1),
    "prob_discrete_rv_mean": ("prob_sampling", "prob_discrete_rv", 2),
    "prob_discrete_rv_sd": ("prob_sampling", "prob_discrete_rv", 3),
    "prob_venn": ("foundations", "prob_venn", "venn_label"),
    "prob_venn_label": ("foundations", "prob_venn", "venn_label"),
    "prob_venn_union": ("foundations", "prob_venn", "venn_union"),
    "prob_addition_complement": ("foundations", "prob_venn", "venn_union"),
    "prob_venn_cond": ("foundations", "prob_venn", "venn_cond"),
    "study_sampling": ("study_design", "study_design", "study_sampling"),
    "study_scope": ("study_design", "study_design", "study_scope"),
    "study_design_type": ("study_design", "study_design", "study_sampling"),
    "study_scope_inference": ("study_design", "study_design", "study_scope"),
    "ci_prop_cond": ("ci", "prop_z", "cond"),
    "ci_prop_crit_se": ("ci", "prop_z", "crit_se"),
    "ci_prop_bounds": ("ci", "prop_z", "bounds"),
    "ci_prop_interp": ("ci", "prop_z", "interp"),
    "ci_mean_cond": ("ci", "mean_t", "cond"),
    "ci_mean_crit_se": ("ci", "mean_t", "crit_se"),
    "ci_mean_bounds": ("ci", "mean_t", "bounds"),
    "ci_mean_interp": ("ci", "mean_t", "interp"),
    "ht_prop_hypo": ("ht", "ht_prop_z", "hypo"),
    "ht_prop_cond": ("ht", "ht_prop_z", "cond"),
    "ht_prop_stat": ("ht", "ht_prop_z", "se_stat"),
    "ht_prop_pval": ("ht", "ht_prop_z", "pval"),
    "ht_prop_conc": ("ht", "ht_prop_z", "conc"),
    "ht_mean_hypo": ("ht", "ht_mean_t", "hypo"),
    "ht_mean_cond": ("ht", "ht_mean_t", "cond"),
    "ht_mean_stat": ("ht", "ht_mean_t", "se_stat"),
    "ht_mean_pval": ("ht", "ht_mean_t", "pval"),
    "ht_mean_conc": ("ht", "ht_mean_t", "conc"),
    "chi_step_hypo": ("chi", "chi_gof", "hypo"),
    "chi_step_cond": ("chi", "chi_gof", "cond"),
    "chi_step_df": ("chi", "chi_gof", "df"),
    "chi_step_stat_pval": ("chi", "chi_gof", "stat_pval"),
    "chi_step_conc": ("chi", "chi_gof", "conc"),
    "reg_step_slope_int": ("regression", "reg_lsrl", "slope_int"),
    "reg_step_equation": ("regression", "reg_lsrl", "equation"),
    "reg_step_pred_res": ("regression", "reg_pred_res", "pred_res"),
    "reg_step_slope_stat": ("regression", "reg_slope_test", "slope_stat"),
    "reg_step_slope_conc": ("regression", "reg_slope_test", "conc"),
}

for _topic, _labels in TARGETED_STEP_LABELS.items():
    if _topic.startswith("ci_"):
        _engine, _parent = "ci", _topic[3:]
    elif _topic.startswith("ht_"):
        _engine, _parent = "ht", _topic
    elif _topic.startswith("chi_"):
        _engine, _parent = "chi", _topic
    elif _topic.startswith("reg_"):
        _engine, _parent = "regression", _topic
    elif _topic in ("eda_summary", "rv_transform_combine", "prob_twoway"):
        _engine, _parent = "foundations", _topic
    else:
        _engine, _parent = "prob_sampling", _topic
    for _index in range(1, len(_labels) + 1):
        SINGLE_STEP_TOPICS[f"step__{_topic}__{_index}"] = (_engine, _parent, _index)


def _combine_drill_steps(steps: List[Dict[str, Any]], label: str) -> Dict[str, Any]:
    fields = []
    for index, step in enumerate(steps):
        source = step.get("inputs") or step.get("components")
        standalone = source is None
        if source is None:
            source = [step]
        for field in source:
            item = deepcopy(field)
            item["id"] = f"drill-{index}-{item.get('id', 'value')}"
            labels = {
                "sample-statistic-symbol": "Sample statistic symbol",
                "sample-statistic-value": "Sample statistic value",
                "standard-error": "Standard error",
            }
            item["label"] = (step["label"] if standalone else
                             item.get("label") or labels.get(field.get("id")) or
                             item.get("placeholder") or field.get("id", "Value").replace("-", " "))
            item.setdefault("type", "select" if item.get("input_type") == "select" else "number")
            fields.append(item)
    return {
        "step_num": 1, "label": label, "input_type": "compound", "inputs": fields,
        "hint": " ".join(step.get("hint", "") for step in steps),
    }


def _before(text: str, marker: str) -> str:
    if marker not in text:
        raise ValueError(f"Expected prompt marker not found: {marker}")
    return text.split(marker, 1)[0].strip()


def _standalone_prompt(
    problem: Dict[str, Any], selector: str, context: List[str],
    reading_difficulty: str = "standard",
) -> str:
    kind, prompt = problem["type"], problem["prompt"]
    metadata = problem.get("metadata") or {}
    steps = problem["steps"]
    question = ""
    base = ""
    if kind == "eda_summary":
        base = _before(prompt, " Find the five-number summary")
        if reading_difficulty == "challenge":
            questions = {
                "five_num": "Find the five-number summary.",
                "iqr": "Calculate the interquartile range and the lower and upper outlier boundaries.",
                "mean_sd": "Calculate the sample mean and sample standard deviation.",
            }
        else:
            questions = {
                "five_num": "Find the five-number summary (Min, Q1, Median, Q3, Max).",
                "iqr": "Calculate the interquartile range (IQR) and the lower and upper outlier fences.",
                "mean_sd": "Calculate the sample mean (x̄) and sample standard deviation (s_x).",
            }
        question = questions[selector]
    elif kind == "rv_transform_combine":
        if prompt.startswith("A courier charges "):
            if selector == "transform":
                base = _before(prompt, ". A second independently selected parcel") + "."
                question = "Find the mean and standard deviation of the first parcel's delivery charge."
            else:
                base = _before(
                    prompt,
                    " Determine the mean and standard deviation of the first parcel's delivery charge,",
                )
                combination = (
                    "the total combined weight of the two shipments"
                    if "total combined weight" in prompt
                    else "the difference between the two shipment weights"
                )
                question = f"Find the mean and standard deviation of {combination}."
        else:
            description, remainder = prompt.split(". They are independent, with ", 1)
            parameters, definitions = remainder.split(". Define the transformed quantity ", 1)
            transform, combination = definitions.split(" and ", 1)
            combination = _before(combination, ". Find their means")
            if selector == "transform":
                x_parameters = _before(parameters, r", \(\mu_Y")
                base = description.replace("Let X and Y represent ", "Let X represent one of the ") + "."
                base += f" Its parameters are {x_parameters}. Define {transform}."
                question = "Find the mean and standard deviation of W."
            else:
                base = f"{description}. They are independent, with {parameters}. Define {combination}."
                question = "Find the mean and standard deviation of the combined variable."
    elif kind == "prob_twoway":
        if reading_difficulty in ("advanced", "challenge"):
            base = _before(prompt, " Find the probability that")
            headers = problem["table_data"]["headers"]
            row_name = problem["table_data"]["rows"][0][0]
            column_name = headers[1]
            if headers[0].startswith("Year"):
                person = "student"
                a_description = f"is a {row_name} student"
                b_description = f"commutes by {column_name}"
                independence_description = (
                    f"being a {row_name} student and commuting by {column_name}"
                )
            else:
                person = "customer"
                a_description = f"is a {row_name.lower()}"
                b_description = {
                    "Online": "shops online",
                    "In store": "shops in a store",
                    "Phone": "places an order by phone",
                }[column_name]
                independence_description = (
                    f"being a {row_name.lower()} and "
                    f"{'shopping online' if column_name == 'Online' else 'shopping in a store' if column_name == 'In store' else 'placing an order by phone'}"
                )
            if selector == "marginal":
                question = (
                    f"Find the probability that a randomly selected {person} "
                    f"{a_description}, and the probability that the {person} "
                    f"{a_description} and {b_description}."
                )
            else:
                question = (
                    f"Find the probability that a randomly selected {person} "
                    f"{a_description} given that the {person} {b_description}, "
                    f"and determine whether {independence_description} are independent."
                )
        else:
            base = _before(prompt, " Let A be")
            question = (
                "Find P(A) and P(A and B)."
                if selector == "marginal"
                else "Find P(A | B) and determine whether A and B are independent."
            )
    elif kind == "prob_venn":
        base = prompt
        question = {
            "venn_label": "Label A only, the overlap, B only, and neither in the Venn diagram.",
            "venn_union": "Find the requested union or intersection probability, then find the complement/neither and A-only probabilities.",
            "venn_cond": "Find P(A | B), then determine whether A and B are mutually exclusive and whether they are independent.",
        }[selector]
    elif kind == "study_design":
        base = _before(prompt, " Use the described selection and assignment procedures")
        question = {
            "study_sampling": (
                "Identify the sampling method or experimental design feature described."
            ),
            "study_scope": (
                "Determine whether the study supports generalization to a population, "
                "cause-and-effect conclusions, both, or neither."
            ),
        }[selector]
    elif kind in {"prop_z", "prop_z_2samp", "mean_t", "mean_t_2samp", "matched_pairs_t"}:
        base = _before(prompt, " Construct a")
        if selector == "cond":
            base += " " + prompt.split("<p>", 1)[1].split("</p>", 1)[0].strip()
            question = "Verify whether the conditions for inference are met."
        elif selector == "crit_se":
            base += f" The confidence level is {metadata['confidence']}%."
            if kind == "mean_t_2samp":
                base += r" Use conservative degrees of freedom \(df=\min(n_1-1,n_2-1)\)."
            question = "Find the critical value and standard error."
        elif selector == "bounds":
            base += f" The confidence level is {metadata['confidence']}%."
            question = "Calculate the margin of error and confidence interval bounds."
        elif selector == "interp":
            targets = {
                "prop_z": "the true population proportion of individuals responding favorably",
                "prop_z_2samp": "the difference in population proportions for group 1 minus group 2",
                "mean_t": "the true population mean",
                "mean_t_2samp": "the difference in population means for group 1 minus group 2",
                "matched_pairs_t": "the population mean paired difference",
            }
            base += f" The parameter is {targets[kind]}."
            question = "Interpret the confidence interval in context."
        else:
            question = "Find the critical value."
    elif kind.startswith("ht_"):
        base = _before(prompt, "<p>").replace("Test whether ", "The research question is whether ")
        if base.startswith("Compare mean "):
            base = base.replace("Compare mean ", "The study compares mean ", 1)
        if base.startswith("Measure "):
            base = base.replace("Measure ", "The study measures ", 1)
        if selector == "cond":
            base += " " + prompt.split("<p>", 1)[1].split("</p>", 1)[0].strip()
            question = "Verify whether the conditions for inference are met."
        elif selector == "hypo":
            question = "State the null and alternative hypotheses."
        else:
            hypotheses = next(step for step in steps if step["input_type"] == "hypotheses")
            fields = {field["id"]: field["expected"][0] for field in hypotheses["components"]}
            direction = "≠" if fields["ha-direction"] == "!=" else fields["ha-direction"]
            base += f" Use H₀: {fields['h0-symbol']} = {fields['h0-value']:g}; Hₐ: {fields['ha-symbol']} {direction} {fields['ha-value']:g}."
            question = {
                "se_stat": "Calculate the standard error and test statistic.",
                "pval": "Find the P-value and interpret it in context.",
                "conc": "State your statistical decision and conclusion in context.",
            }[selector]
    elif kind.startswith("chi"):
        scenario, table = prompt.split("<br><br>", 1)
        scenario = scenario.replace(", test whether ", ", the research question is whether ")
        base = f"{scenario}<br><br>{table}"
        if selector == "conc":
            calc = next(step for step in steps if step["label"] == "Test Statistic & P-value:")
            statistic = next(field["expected"][0] for field in calc["inputs"] if field["id"] == "chi-statistic")
            context.insert(0, f"Use χ² = {statistic:.12g}.")
        question = {
            "hypo": "State the null and alternative hypotheses.",
            "cond": "Check the conditions and calculate the minimum expected count.",
            "df": "Calculate the chi-square degrees of freedom.",
            "stat_pval": "Calculate the chi-square test statistic and P-value.",
            "conc": "State your statistical decision and conclusion in context.",
        }[selector]
    elif kind == "reg_lsrl":
        base = _before(prompt, " Here, find")
        question = ("Calculate the slope and y-intercept." if selector == "slope_int"
                    else "Write the least-squares regression equation.")
    elif kind == "reg_pred_res":
        base = _before(prompt, ", calculate the predicted response")
        base += "."
        question = {
            "pred_res": "Calculate the predicted value and residual.",
            "pred": "Calculate the predicted value.",
            "res": "Calculate the residual.",
        }[selector]
    elif kind == "reg_slope_test":
        if selector == "conc":
            scenario = _before(prompt, ". The residual plot") + "."
            claim = _before(prompt.split("Test whether ", 1)[1], r" at \(\alpha=")
            base = f"{scenario} The research question is whether {claim} at α = {metadata['expected_alpha']:g}."
        else:
            base = prompt.replace("Test whether ", "The research question is whether ")
        question = ("State the slope hypotheses and calculate the test statistic and degrees of freedom."
                    if selector == "slope_stat"
                    else "State your statistical decision and conclusion in context.")
    elif kind == "reg_slope_ci":
        base = _before(prompt, " Construct a")
        level_match = re.search(r"Construct a (\d+)% confidence interval", prompt)
        if not level_match:
            raise ValueError("Slope confidence level missing from prompt")
        base += f" The confidence level is {level_match.group(1)}%."
        context.append(f"Use t* = {steps[1]['expected'][0]:.12g}.")
        question = "Calculate and interpret the confidence interval for the population slope."
    else:
        raise ValueError(f"Unsupported standalone prompt: {kind}, {selector}")
    return base + "".join(
        f'<div class="problem-step-context">{text}</div>'
        for text in [*context, question] if text
    )


def _format_given_number(value: Any) -> str:
    if isinstance(value, float):
        return f"{round(value, 4):.4f}".rstrip("0").rstrip(".")
    return str(value)


def _latex_symbol(value: Any) -> str:
    symbols = {
        "p": "p",
        "p̂": r"\hat{p}",
        "p̂₁ - p̂₂": r"\hat{p}_1-\hat{p}_2",
        "μ": r"\mu",
        "μ₁ - μ₂": r"\mu_1-\mu_2",
        "μ_diff": r"\mu_{\mathrm{diff}}",
        "x̄": r"\bar{x}",
        "x̄_diff": r"\bar{x}_{\mathrm{diff}}",
        "β₁": r"\beta_1",
        "b₁": "b_1",
    }
    return symbols.get(str(value), str(value))


def _latex_text(value: str) -> str:
    escaped = value.replace("\\", r"\textbackslash{}")
    for character, replacement in (
        ("&", r"\&"),
        ("%", r"\%"),
        ("_", r"\_"),
        ("#", r"\#"),
        ("$", r"\$"),
        ("{", r"\{"),
        ("}", r"\}"),
    ):
        escaped = escaped.replace(character, replacement)
    return rf"\text{{{escaped}}}"


def _escape_math_html(value: str) -> str:
    return value.replace("&", "&amp;").replace("<", "&lt;")


def _given_expression(label: str, field_id: str, kind: str) -> str:
    if kind == "prob_discrete_rv":
        outcome = re.search(r"(?:probability of\s+|X\s*=\s*)(\d+)", label, re.IGNORECASE)
        if outcome:
            return f"P(X = {outcome.group(1)})"
        if re.search(r"expected value|mean", label, re.IGNORECASE):
            return "E(X)"
        if re.search(r"standard deviation", label, re.IGNORECASE):
            return r"\sigma_X"

    math_label = re.search(r"\\\((.*?)\\\)", label)
    if math_label:
        return math_label.group(1).strip()

    normalized_id = field_id.lower().replace("_", "-")
    normalized_label = label.lower()
    if "p-value" in normalized_label or normalized_id in {"stage-pval", "p-value"}:
        return "P"
    if "standard error" in normalized_label or normalized_id in {"standard-error", "se"}:
        return r"SE_0" if kind.startswith("ht_") else "SE"
    if "test statistic" in normalized_label or "test-statistic" in normalized_id:
        if re.search(r"\bz\b", normalized_label):
            return "z"
        if re.search(r"\bt\b", normalized_label):
            return "t"
    if normalized_label in {"lower fence", "lower outlier boundary"}:
        return _latex_text("Lower outlier boundary")
    if normalized_label in {"upper fence", "upper outlier boundary"}:
        return _latex_text("Upper outlier boundary")
    if normalized_label in {"q1", "q₁"}:
        return "Q_1"
    if normalized_label in {"q3", "q₃"}:
        return "Q_3"
    if normalized_label == "iqr":
        return _latex_text("IQR")
    if normalized_label in {"critical value", "critical value (t*)"}:
        return r"t^*"
    if normalized_label in {"degrees of freedom", "degrees of freedom (df)"}:
        return "df"

    readable_label = label or field_id
    readable_label = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", readable_label)
    readable_label = re.sub(r"[-_]+", " ", readable_label).strip().rstrip(":")
    titled = readable_label.title() or "Value"
    titled = re.sub(r"\b(Iqr|Se|Moe|Lsrl|Sd)\b", lambda m: m.group(1).upper(), titled)
    return _latex_text(titled)


def _format_sliced_given(earlier: Dict[str, Any], kind: str) -> Optional[str]:
    input_type = earlier.get("input_type")
    components = {
        component.get("id"): component
        for component in earlier.get("components", [])
        if component.get("id")
    }
    if input_type == "hypotheses":
        values = {
            component_id: component["expected"][0]
            for component_id, component in components.items()
            if isinstance(component.get("expected"), list) and component["expected"]
        }
        equations = []
        for row in earlier.get("rows", []):
            symbol = values.get(row.get("symbol"))
            value = values.get(row.get("value"))
            if symbol is None or value is None:
                continue
            operator = row.get("operator")
            if row.get("operator_component"):
                operator = values.get(row["operator_component"])
            operator = {"!=": r"\neq", "≠": r"\neq"}.get(str(operator), operator or "=")
            hypothesis = "H_0" if "₀" in row.get("label", "") else "H_a"
            equations.append(
                f"{hypothesis}: {_latex_symbol(symbol)} {operator} {_format_given_number(value)}"
            )
        if equations:
            formula = _escape_math_html(r",\; ".join(equations))
            return "Given: \\(" + formula + "\\)."

    if input_type == "statistic_se":
        values = {
            component_id: component["expected"][0]
            for component_id, component in components.items()
            if isinstance(component.get("expected"), list) and component["expected"]
        }
        symbol = values.get("sample-statistic-symbol")
        statistic = values.get("sample-statistic-value")
        standard_error = values.get("standard-error")
        if symbol is not None and statistic is not None and standard_error is not None:
            se_symbol = r"SE_0" if kind.startswith("ht_") else "SE"
            formula = (
                f"{_latex_symbol(symbol)} = {_format_given_number(statistic)},\\;"
                f"{se_symbol} = {_format_given_number(standard_error)}"
            )
            return (
                "Given: \\("
                f"{_escape_math_html(formula)}"
                "\\)."
            )

    fields = earlier.get("inputs") or earlier.get("components") or [earlier]
    expressions = []
    for field in fields:
        expected = field.get("expected")
        if not isinstance(expected, list) or not expected:
            continue
        value = expected[0]
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            continue
        label = str(field.get("label") or (earlier.get("label") if field is earlier else "") or "")
        field_id = str(field.get("id") or "")
        expression = _given_expression(label, field_id, kind)
        expressions.append(f"{expression} = {_format_given_number(value)}")
    if expressions:
        formula = _escape_math_html(r",\; ".join(expressions))
        return "Given: \\(" + formula + "\\)."
    return None


def slice_problem_to_step(
    problem_dict: Dict[str, Any], step_selector: Union[str, int],
    context_summary: str = "", reading_difficulty: str = "standard",
) -> Dict[str, Any]:
    problem = deepcopy(problem_dict)
    steps = problem["steps"]
    kind = problem["type"]
    metadata = problem.get("metadata") or {}
    context = []
    if context_summary:
        context.append(context_summary)
    def find(label: str) -> Dict[str, Any]:
        return next(step for step in steps if label.lower() in step["label"].lower())

    if isinstance(step_selector, int):
        if step_selector < 1 or step_selector > len(steps):
            raise ValueError(f"Step number out of range: {step_selector}")
        selected = steps[step_selector - 1]
        is_challenge = reading_difficulty == "challenge"
        if kind == "eda_summary" and " Find the five-number summary" in problem["prompt"]:
            base = _before(problem["prompt"], " Find the five-number summary")
            if is_challenge:
                step_prompts = {
                    1: "Find the five-number summary.",
                    2: "Calculate the interquartile range and the lower and upper outlier boundaries.",
                    3: "Determine the number of outliers, sample mean, and sample standard deviation.",
                }
            else:
                step_prompts = {
                    1: "Find the five-number summary (Min, Q1, Median, Q3, Max).",
                    2: "Calculate the interquartile range (IQR) and the lower and upper outlier boundaries.",
                    3: "Determine the number of outliers, sample mean (x̄), and sample standard deviation (s_x).",
                }
            problem["prompt"] = f"{base} {step_prompts.get(step_selector, '')}".strip()
        for earlier in steps[:step_selector - 1]:
            if kind == "eda_summary":
                # On Challenge, students compute quartiles/fences themselves from the data table.
                if is_challenge:
                    continue
                # For Step 3 (outliers + mean/SD), don't dump the entire five-number summary spoiler.
                if step_selector == 3 and earlier.get("label") == "Five-Number Summary:":
                    continue
            given = _format_sliced_given(earlier, kind)
            if given:
                context.append(given)
        context.append(f"Solve only this step: {html.escape(str(selected.get('label', '')))}")
    elif step_selector == "cond":
        selected = find("Check Conditions")
        if kind != "matched_pairs_t":
            selected["components"] = [
                item for item in selected.get("components", [])
                if item.get("id") != "procedure-name"
            ]
        parts = selected.get("parts", [])
        condition_start = next(
            (index for index, part in enumerate(parts) if part in ("Conditions: ", "Random: ")),
            None,
        )
        if condition_start is not None and kind != "matched_pairs_t":
            selected["parts"] = parts[condition_start:]
    elif step_selector == "hypo":
        selected = find("Hypotheses")
    elif step_selector == "five_num":
        selected = steps[0]
    elif step_selector == "iqr":
        selected = steps[1]
        if reading_difficulty != "challenge":
            q1, q3 = steps[0]["inputs"][1]["expected"][0], steps[0]["inputs"][3]["expected"][0]
            context.append(f"Use Q1 = {q1:g} and Q3 = {q3:g}.")
    elif step_selector == "mean_sd":
        selected = deepcopy(steps[2])
        selected["inputs"] = selected["inputs"][1:]
        selected["label"] = "Sample Mean and Standard Deviation:"
        selected["hint"] = r"Use \(\bar{x}=\sum x_i/n\) and \(s_x=\sqrt{\sum(x_i-\bar{x})^2/(n-1)}\)."
    elif step_selector in ("transform", "marginal"):
        selected = steps[0]
    elif step_selector == "combine":
        selected = steps[1]
    elif step_selector == "cond_prob":
        selected = _combine_drill_steps(steps[1:3], "Conditional Probability and Independence:")
    elif step_selector == "venn_label":
        selected = deepcopy(steps[0])
        selected["label"] = "Label the Venn Diagram Regions:"
        selected["venn_regions"] = True
    elif step_selector == "venn_union":
        selected = _combine_drill_steps(steps[1:3], "Addition and Complement Rules:")
    elif step_selector == "venn_cond":
        selected = _combine_drill_steps(steps[3:5], "Conditional Probability and Independence:")
    elif step_selector == "study_sampling":
        selected = steps[0]
    elif step_selector == "study_scope":
        selected = steps[2]
    elif step_selector == "crit_se":
        critical = deepcopy(find("Critical Value"))
        critical["label"] = re.sub(r"\s*\(df\s*=\s*\d+\)", "", critical["label"])
        critical["hint"] = "Use the confidence level and appropriate degrees of freedom to find the critical value."
        fields = [critical, {"label": "Standard Error (SE)", "input_type": "math",
                             "math_symbols": ["sqrt", "frac", "parens"],
                             "expected": [metadata["se"]], "tolerance": 0.005}]
        if "df" in metadata:
            fields.insert(0, {"label": "Degrees of Freedom (df)", "input_type": "number",
                              "expected": [metadata["df"]], "tolerance": 0.01})
        selected = _combine_drill_steps(fields, "Critical Value and Standard Error:")
    elif step_selector == "crit":
        selected = find("Critical Value")
    elif step_selector == "bounds":
        selected = _combine_drill_steps([find("Margin of Error"), find("Lower Bound"), find("Upper Bound")],
                                        "Margin of Error and Interval Bounds:")
        context.append(f"Use point estimate = {metadata['point']:.6g}, critical value = {metadata['critical']:.6g}, and SE = {metadata['se']:.8g}.")
    elif step_selector == "interp":
        level = metadata["confidence"]
        targets = {
            "prop_z": "the true population proportion of individuals responding favorably",
            "prop_z_2samp": "the difference in population proportions for group 1 minus group 2",
            "mean_t": "the true population mean",
            "mean_t_2samp": "the difference in population means for group 1 minus group 2",
            "matched_pairs_t": "the population mean paired difference",
        }
        correct = f"We are {level}% confident the interval contains {targets[kind]}."
        selected = {"step_num": 1, "label": "Interpret the Confidence Interval:", "input_type": "select",
                    "options": [{"value": value, "label": value} for value in [
                        correct, f"There is a {level}% probability the fixed population parameter is in this computed interval.",
                        f"{level}% of individual observations lie in this interval."]],
                    "expected": [correct],
                    "hint": "Interpret confidence as the reliability of the method for capturing the fixed population parameter."}
        context.append(f"The {level}% confidence interval is ({metadata['lower']}, {metadata['upper']}).")
    elif step_selector == "se_stat":
        selected = _combine_drill_steps([find("Sample Statistic & Standard Error"), find("Standardized Test Statistic")],
                                        "Standard Error and Test Statistic:")
    elif step_selector == "pval":
        selected = find("P-Value")
        context.append(f"Use test statistic = {metadata['test_statistic']:.6f}" +
                       (f" and df = {metadata['degrees_freedom']}" if metadata.get("degrees_freedom") is not None else "") + ".")
    elif step_selector == "df":
        selected = find("Degrees of Freedom")
    elif step_selector == "stat_pval":
        selected = find("Test Statistic & P-value")
        context.append(f"Use df = {find('Degrees of Freedom')['expected'][0]}.")
    elif step_selector == "conc":
        selected = find("Conclusion")
        if kind.startswith("ht_") or kind == "reg_slope_test":
            context.append(f"Use P-value = {metadata['expected_pval']:.12g}.")
        elif kind.startswith("chi"):
            p_field = next(field for field in find("Test Statistic & P-value")["inputs"] if field["id"] == "chi-test-p-value")
            context.append(f"Use P-value = {p_field['expected'][0]:.12g}.")
    elif step_selector == "slope_int":
        selected = _combine_drill_steps(steps[:2], "Slope and y-Intercept:")
    elif step_selector in ("equation", "lsrl_eq"):
        selected = steps[2]
        context.append(f"Use intercept = {steps[1]['expected'][0]:.6f} and slope = {steps[0]['expected'][0]:.6f}.")
    elif step_selector == "pred_res":
        selected = _combine_drill_steps(steps[:2], "Predicted Value and Residual:")
    elif step_selector == "pred":
        selected = steps[0]
    elif step_selector == "res":
        selected = steps[1]
        context.append(f"Use predicted value = {steps[0]['expected'][0]:.6g}.")
    elif step_selector == "slope_stat":
        hypotheses = find("Hypotheses")
        statistic = find("Degrees of Freedom and Test Statistic")
        parts = []
        for row in hypotheses["rows"]:
            parts.extend([row["label"] + " ", {"component": row["symbol"]},
                          " " + row.get("operator", "")])
            if row.get("operator_component"):
                parts.append({"component": row["operator_component"]})
            parts.extend([" ", {"component": row["value"]}, "<br>"])
        for row in statistic["rows"]:
            parts.extend([row["formula"], {"component": row["component"]}, "<br>"])
        selected = {
            "step_num": 1, "label": "Slope Hypotheses and Test Statistic:",
            "input_type": "cloze", "components": hypotheses["components"] + statistic["components"],
            "parts": parts, "hint": hypotheses["hint"] + " " + statistic["hint"],
        }
    elif step_selector == "slope_interval":
        selected = steps[-1]
        level_match = re.search(r"Construct a (\d+)% confidence interval", problem["prompt"])
        if not level_match:
            raise ValueError("Slope confidence level missing from prompt")
        correct = f"We are {level_match.group(1)}% confident the interval contains the true population slope for this relationship."
        incorrect = f"{level_match.group(1)}% of individual observations lie within this interval."
        selected["components"].append({
            "id": "slope-ci-interpretation", "type": "select",
            "options": [{"value": value, "label": value} for value in (correct, incorrect)],
            "expected": [correct],
        })
        selected["parts"].extend([". Interpretation: ", {"component": "slope-ci-interpretation"}])
        selected["label"] = "Slope Interval Bounds and Interpretation:"
    else:
        raise ValueError(f"Unknown step selector: {step_selector}")
    selected["step_num"] = 1
    if isinstance(step_selector, str):
        problem["prompt"] = _standalone_prompt(
            problem, step_selector, context, reading_difficulty
        )
    else:
        problem["prompt"] += "".join(f'<div class="problem-step-context">{text}</div>' for text in context)
    problem["steps"] = [selected]
    if isinstance(problem.get("title"), str):
        problem["title"] = re.sub(r"^Step Drill:\s*", "", problem["title"], flags=re.IGNORECASE)
    return problem


def generate_single_step(
    topic: str, notation: str = "ab", reading_difficulty: str = "standard"
) -> Dict[str, Any]:
    engine, parent, selector = SINGLE_STEP_TOPICS[topic]
    parent_families = {
        "ci_prop_": ["prop_z", "prop_z_2samp"],
        "ci_mean_": ["mean_t", "mean_t_2samp", "matched_pairs_t"],
        "ht_prop_": ["ht_prop_z", "ht_prop_z_2samp"],
        "ht_mean_": ["ht_mean_t", "ht_mean_t_2samp", "ht_matched_pairs_t"],
        "chi_step_": ["chi_gof", "chi_independence", "chi_homogeneity"],
    }
    for prefix, parents in parent_families.items():
        if topic.startswith(prefix):
            parent = random.choice(parents)
            break
    generators = {
        "foundations": lambda: generate_foundations_problem(parent, reading_difficulty),
        "study_design": lambda: generate_study_design_problem(parent, reading_difficulty),
        "ci": lambda: generate_ci_problem(parent),
        "ht": lambda: generate_ht_problem(parent),
        "chi": lambda: generate_chi_problem(parent),
        "regression": lambda: generate_regression_problem(
            parent, notation, reading_difficulty, apply_reading=False
        ),
        "prob_sampling": lambda: generate_prob_sampling_problem(parent, reading_difficulty),
    }
    if topic == "reg_step_slope_conc":
        parent = random.choice(["reg_slope_ci", "reg_slope_test"])
        selector = "slope_interval" if parent == "reg_slope_ci" else "conc"
    result = slice_problem_to_step(
        generators[engine](), selector, reading_difficulty=reading_difficulty
    )
    result["topic_id"] = topic
    return tag_problem_input_types(apply_reading_difficulty(result, reading_difficulty))

