import ast
import math
from .seeded_rng import make_module_rng
random = make_module_rng()
import re
from typing import Any, Dict, List, Optional, Tuple

from scipy.stats import t as student_t

from .confidence_intervals import generate_ci_problem
from .hypothesis_testing import generate_ht_problem
from .inference_drills import PROCEDURE_NAMES, procedure_name_for_topic
from .inference_conditions import no_condition_violations
from .chi_square import generate_chi_problem
from .linear_regression import generate_regression_problem
from .foundations import generate_eda_graph_compare_problem, generate_eda_graph_single_problem
from .reading_difficulty import ADVANCED_OPENERS, apply_reading_difficulty
from .semantic_rubric import get_semantic_rubric_scorer, has_accept_null_misconception


FRQ_TOPICS = {
    "frq_eda_graphs": ("eda_graphs", "FRQ: Describing & Comparing Distributions (SOCS)"),
    "frq_study_design": ("study_design_frq", "FRQ: Study Design, Bias & Scope of Inference"),
    "frq_probability": ("probability_frq", "FRQ: Probability, Conditional Events & Independence"),
    "frq_ci_prop_1samp": ("prop_z", "Full FRQ: 1-Sample z-Interval for Proportion (p)"),
    "frq_ci_prop_2samp": ("prop_z_2samp", "Full FRQ: 2-Sample z-Interval for Proportions (p₁ - p₂)"),
    "frq_ci_mean_1samp": ("mean_t", "Full FRQ: 1-Sample t-Interval for Mean (μ)"),
    "frq_ci_mean_2samp": ("mean_t_2samp", "Full FRQ: 2-Sample t-Interval for Means (μ₁ - μ₂)"),
    "frq_ht_prop_1samp": ("ht_prop_z", "Full FRQ: 1-Sample z-Test for Proportion (p)"),
    "frq_ht_prop_2samp": ("ht_prop_z_2samp", "Full FRQ: 2-Sample z-Test for Proportions (p₁ - p₂)"),
    "frq_ht_mean_1samp": ("ht_mean_t", "Full FRQ: 1-Sample t-Test for Mean (μ)"),
    "frq_ht_mean_2samp": ("ht_mean_t_2samp", "Full FRQ: 2-Sample t-Test for Means (μ₁ - μ₂)"),
    "frq_ci_matched_pairs": ("matched_pairs_t", "Full FRQ: Matched Pairs t-Interval for Mean Difference (μ_diff)"),
    "frq_ht_matched_pairs": ("ht_matched_pairs_t", "Full FRQ: Matched Pairs t-Test for Mean Difference (μ_diff)"),
    "frq_chi_gof": ("chi_gof", "Full FRQ: Chi-Square Goodness-of-Fit Test"),
    "frq_chi_independence": ("chi_independence", "Full FRQ: Chi-Square Test for Independence"),
    "frq_chi_homogeneity": ("chi_homogeneity", "Full FRQ: Chi-Square Test for Homogeneity"),
    "frq_ci_slope": ("reg_slope_ci", "Full FRQ: Linear Regression t-Interval for Slope (β₁)"),
    "frq_ht_slope": ("reg_slope_test", "Full FRQ: Linear Regression t-Test for Slope (β₁)"),
}

PARAMETER_SYMBOLS = {
    "ci_prop_z": "p", "ht_prop_z": "p",
    "ci_prop_z_2samp": "p₁ - p₂", "ht_prop_z_2samp": "p₁ - p₂",
    "ci_mean_t": "μ", "ht_mean_t": "μ",
    "ci_mean_t_2samp": "μ₁ - μ₂", "ht_mean_t_2samp": "μ₁ - μ₂",
    "ci_matched_pairs_t": "μ_diff", "ht_matched_pairs_t": "μ_diff",
    "chi_gof": "distribution", "chi_independence": "association",
    "chi_homogeneity": "distribution",
    "reg_slope_ci": "β₁", "reg_slope_test": "β₁",
}


def _clean(text: Any) -> str:
    value = str(text or "").lower().replace("₀", "0").replace("₁", "1").replace("₂", "2").replace("ₐ", "a")
    value = value.replace("χ²", "chi2").replace("β₁", "beta1").replace("β", "beta")
    value = value.replace("μ", "mu").replace("−", "-").replace("–", "-").replace("≠", "!=")
    value = value.replace("≤", "<=").replace("≥", ">=").replace("α", "alpha")
    value = value.replace("p̂", "phat").replace("x̄", "xbar")
    return re.sub(r"\s+", " ", value).strip()


def _clean_lines(text: Any) -> str:
    return "\n".join(_clean(line) for line in str(text or "").splitlines())


def _normalize_context_text(text: Any) -> str:
    value = _clean(text)
    value = re.sub(r"<[^>]*>", " ", value)
    value = re.sub(r"(?<=\w)'s\b", "", value)
    value = re.sub(r"(?<=\w)&(?=\w)", "", value)
    tokens = re.findall(r"[a-z0-9]+", value)
    normalized = []
    for token in tokens:
        if token.endswith("ies") and len(token) > 4:
            token = token[:-3] + "y"
        elif token.endswith("s") and len(token) > 3 and not token.endswith(("ss", "us", "is")):
            token = token[:-1]
        normalized.append(token)
    return " ".join(normalized)


def _normalize_plan_text(text: str) -> str:
    value = _clean(text)
    value = re.sub(r"(?<=[a-z0-9])-(?=[a-z])", " ", value)
    value = re.sub(r"\bone\s+sample\b", "1 sample", value)
    value = re.sub(r"\btwo\s+sample\b", "2 sample", value)
    value = value.replace("×", "*").replace("·", "*")
    value = re.sub(r"(?<=\d),(?=\d{3}\b)", "", value).replace(",", "")
    value = value.replace("≤", "<=").replace("≥", ">=")
    value = re.sub(r"\s*(<=|>=|≤|≥|<|>)\s*", r" \1 ", value)
    value = re.sub(r"\s*\*\s*", " * ", value)
    value = re.sub(r"(?<=\d)%(?=[a-z])", "% ", value)
    return re.sub(r"\s+", " ", value).strip()


def _keywords(description: str) -> List[str]:
    ignored = {
        "a", "an", "the", "true", "population", "proportion", "mean", "difference",
        "in", "of", "for", "and", "who", "that", "is", "are", "with", "between",
        "group", "researcher", "study", "studies", "under", "null", "alternative",
        "hypothesis", "random", "sample", "samples", "observed", "count", "shown",
        "below", "test", "whether", "from", "each", "taken", "across", "single",
        "cross", "classified", "preferred",
    }
    return [
        word for word in _normalize_context_text(description).split()
        if len(word) >= 2 and word not in ignored
    ][:12]


def _matches_context(text: str, keywords: List[str]) -> bool:
    normalized_text = f" {_normalize_context_text(text)} "
    for keyword in keywords:
        normalized_keyword = _normalize_context_text(keyword)
        if normalized_keyword and f" {normalized_keyword} " in normalized_text:
            return True
    return False


def _semantic_context(text: str, data: Dict[str, Any], keywords: List[str]) -> bool:
    return get_semantic_rubric_scorer().score_semantic_context(
        text, data.get("parameter_description", ""), keywords
    )["passed"]


def _interprets_interval(text: str) -> bool:
    return bool(re.search(
        r"\b(?:captures?|contains?|includes?|estimates?)\b"
        r"|\b(?:lies|falls|is)\s+(?:between|within|inside)\b",
        text,
    ))


def _alternative_direction_ok(text: str, direction: str) -> bool:
    if direction in ("<", ">"):
        text = re.sub(
            r"\b(?:not|no)\s+(?:less|lower|fewer|greater|higher|more)\b", "", text
        )
    else:
        text = re.sub(r"\bnot\s+(?:different|differ(?:s)?)\b", "", text)
    patterns = {
        "<": r"(?<![<>=!])<(?![=])|\b(?:less|lower|fewer)\b",
        ">": r"(?<![<>=!])>(?![=])|\b(?:greater|higher|more)\b",
        "!=": r"!=|\b(?:different|differs?|not\s+equal)\b",
    }
    return bool(direction in patterns and re.search(patterns[direction], text))


def _rubric_diagnostics(
    results: Dict[str, Dict[str, str]], data: Dict[str, Any],
    setup: str, conclusion: str, do_results: Dict[str, Optional[float]],
    symbol: str, is_test: bool,
) -> None:
    scorer = get_semantic_rubric_scorer()
    description = data.get("parameter_description", "")
    if not str(data.get("frq_kind", "")).startswith("chi_"):
        state_text = re.split(r"\bh\s*0\b|\bplan\s*:|\n", setup, maxsplit=1)[0]
        sentences = re.split(r"(?<!\d)\.(?!\d)|;", state_text)
        definitions = [
            sentence for index, sentence in enumerate(sentences)
            if index == 0 or re.search(
                r"\b(?:let|parameter|represents?|denotes?|p|p1|mu|mu1|beta1)\b",
                sentence,
            )
        ]
        if any(scorer.analyze_parameter_attachment(
            definition, symbol, description
        )["sample_claim"] for definition in definitions):
            results["state"]["score_code"] = "P" if results["state"]["score_code"] != "I" else "I"
            results["state"]["feedback"] = "Define the population parameter, not a sample statistic."

    entered_p = do_results.get("p_value")
    decision = ("reject" if entered_p <= float(data["alpha"]) else "fail") if is_test and entered_p is not None else ""
    direction = str(data.get("direction") or "") if is_test and not str(data.get("frq_kind", "")).startswith("chi_") else ""
    analysis = scorer.analyze_conclusion_clauses(conclusion, decision, direction)
    if not analysis["passed"]:
        section = results["conclude"]
        if section["score_code"] == "E":
            section["score_code"] = "P"
        section["feedback"] = analysis["feedback"]
    for section in results.values():
        section["score_label"] = _score_label(section["score_code"])


def _extract_hypothesis_text(
    text: str,
    label_pattern: str,
    stop_label_pattern: str = "",
) -> Optional[str]:
    stop_pattern = (
        rf"(?<![a-z0-9_])(?:{stop_label_pattern})(?![a-z0-9_])|"
        if stop_label_pattern else ""
    )
    ending = (
        rf"(?={stop_pattern}\n[ \t]*\n|"
        r"\bplan[ \t]*:|\bconditions?[ \t]*:|\balpha[ \t]*=|"
        r"(?:^|\n)[ \t]*(?:plan(?:\s*[:.]|\b)|conditions?\s*:|"
        r"alpha\s*=|chi[\s-]*square\b|matched\s+pairs\b|"
        r"linear\s+regression\b|random\b)|\Z)"
    )
    match = re.search(
        rf"(?<![a-z0-9_])(?:{label_pattern})(?![a-z0-9_])[ \t]*(?::|=)?[ \t]*"
        rf"(.*?){ending}",
        text,
        re.DOTALL | re.IGNORECASE | re.MULTILINE,
    )
    return match.group(1).strip() if match else None


_NULL_LABEL = r"h[ \t]*[_-]?[ \t]*[0₀]|ho|null(?:[ \t]+hypothesis)?"
_ALTERNATIVE_LABEL = r"h[ \t]*[_-]?[ \t]*[aₐ1₁]|alt(?:ernative)?(?:[ \t]+hypothesis)?"


def _condition_numbers(topic: str, data: Dict[str, Any]) -> List[float]:
    numbers: List[float] = []
    sample_sizes = data.get("sample_sizes") or [
        value for value in (data.get("n"), data.get("n1"), data.get("n2")) if value is not None
    ]
    for size in sample_sizes:
        numbers.extend([float(size), float(size) * 10])
    if "prop" not in topic:
        return numbers
    if topic == "ci_prop_z":
        n, x = float(data["n"]), float(data["x"])
        numbers.extend([x, n - x])
    elif topic == "ci_prop_z_2samp":
        numbers.extend([
            float(data["x1"]), float(data["n1"]) - float(data["x1"]),
            float(data["x2"]), float(data["n2"]) - float(data["x2"]),
        ])
    elif topic == "ht_prop_z":
        n, p0 = float(data["n"]), float(data["p0"])
        numbers.extend([n * p0, n * (1 - p0)])
    elif topic == "ht_prop_z_2samp":
        pooled = float(data["pooled"])
        for key in ("n1", "n2"):
            n = float(data[key])
            numbers.extend([n * pooled, n * (1 - pooled)])
    return numbers


def _strip_true(description: str) -> str:
    return re.sub(r"^\s*the\s+true\s+", "", str(description), flags=re.IGNORECASE)


def _extended_exemplar(data: Dict[str, Any]) -> Dict[str, str]:
    kind = data["frq_kind"]
    procedure = data["procedure_name"]
    description = data["parameter_description"]
    sample_sizes = data.get("sample_sizes", [])

    if kind.startswith("chi_"):
        null = data["null_statement"]
        alternative = data["alternative_statement"]
        state = f"H₀: {null}. Hₐ: {alternative}."
        sample_parts = []
        population_sizes = data.get("population_sizes") or [data["population_size"]]
        for index, (size, population) in enumerate(zip(sample_sizes, population_sizes), 1):
            sample_label = f"n{index}" if len(sample_sizes) > 1 else "n"
            population_label = f"N{index}" if len(sample_sizes) > 1 else "N"
            sample_parts.append(
                f"{sample_label} = {size} ≤ 0.10{population_label} = {population * 0.1:g}"
            )
        expected = ", ".join(f"{value:.2f}" for value in data["expected_counts"])
        plan = (
            f"{procedure}. The sample design is random. The 10% checks are "
            f"{'; '.join(sample_parts)}. Expected counts: E_min = "
            f"{data['minimum_expected_count']:.2f} ≥ 5; all expected counts "
            f"({expected}) are at least 5."
        )
        do = (
            f"df = {data['df']}; χ² = {data['stat']:.4f}; "
            f"P-value = {data['p_val']:.5f}."
        )
        p_value, alpha = data["p_val"], data["alpha"]
        reject = p_value <= alpha
        comparison = "less than or equal to" if reject else "greater than"
        decision = "reject" if reject else "fail to reject"
        evidence = "convincing" if reject else "not convincing"
        conclude = (
            f"Since the P-value {p_value:.5f} is {comparison} α = {alpha:g}, "
            f"we {decision} H₀. There is {evidence} evidence that {alternative}."
        )
        return {"state": state, "plan": plan, "do": do, "conclude": conclude}

    is_matched = kind.startswith("matched_")
    parameter = "μ_diff" if is_matched else "β₁"
    if kind.endswith("_ci"):
        confidence = data["conf_level"]
        state = (
            f"Let {parameter} represent {description}. "
            f"The confidence level is {confidence:g}%."
        )
    else:
        direction = {"<": "<", ">": ">", "!=": "≠"}[data["direction"]]
        state = (
            f"Let {parameter} represent {description}. "
            f"H₀: {parameter} = 0; Hₐ: {parameter} {direction} 0."
        )

    size = int(sample_sizes[0])
    population = int(data["population_size"])
    ten_percent = f"n = {size} ≤ 0.10N = {population * 0.1:g}"
    if is_matched:
        model_condition = (
            "The paired differences show no strong skewness or outliers."
        )
        design = "The observations are matched pairs from a random sample."
        plan = (
            f"{procedure}. {design} For independence, {ten_percent}. "
            f"{model_condition}"
        )
    else:
        plan = (
            f"{procedure}. The sample is random. LINER: the relationship is linear; "
            f"for independence, {ten_percent}; residuals are normal; equal variance; "
            f"and the sample is random."
        )

    if kind.endswith("_ci"):
        lower, upper = data["ci_lower"], data["ci_upper"]
        do = f"df = {data['df']}; Interval bounds: L = {lower:.4f}, U = {upper:.4f}."
        conclude = (
            f"We are {data['conf_level']:g}% confident that the interval from "
            f"{lower:.4f} to {upper:.4f} captures the true {_strip_true(description)}."
        )
    else:
        do = (
            f"t = {data['stat']:.4f}; P-value = {data['p_val']:.5f}; "
            f"df = {data['df']}."
        )
        p_value, alpha = data["p_val"], data["alpha"]
        reject = p_value <= alpha
        comparison = "less than or equal to" if reject else "greater than"
        decision = "reject" if reject else "fail to reject"
        evidence = "convincing" if reject else "not convincing"
        conclude = (
            f"Since the P-value {p_value:.5f} is {comparison} α = {alpha:g}, "
            f"we {decision} H₀. There is {evidence} evidence that "
            f"{data['alternative_statement']}."
        )
    return {"state": state, "plan": plan, "do": do, "conclude": conclude}


def _exemplar(topic: str, data: Dict[str, Any], procedure: str) -> Dict[str, str]:
    if data.get("frq_kind"):
        return _extended_exemplar(data)
    parameter = PARAMETER_SYMBOLS[topic]
    context = data.get("parameter_description", "the population parameter in the scenario")
    is_test = topic.startswith("ht_")
    sample_sizes = data.get("sample_sizes") or []
    checks = _condition_numbers(topic, data)
    random_text = "The samples were randomly selected or randomly assigned."
    if (data.get("metadata") or {}).get("conditions_violation") == "ten_percent":
        independence = (
            "The independence condition is not met because the sample size is greater "
            "than 10% of the population. "
        )
    else:
        independence = "For independence, each sample is at most 10% of its population: "
        independence += "; ".join(
            f"10 × {int(n)} = {int(10 * n)}" for n in sample_sizes
        ) + "."
    if "prop" in topic:
        condition_text = "The success/failure or expected-count checks are " + ", ".join(
            f"{value:g}" for value in checks[len(sample_sizes) * 2:]
        ) + "; each is at least 10."
    else:
        condition_text = "The population is assumed approximately normal, or the sample size supports the CLT: " + ", ".join(
            f"n = {int(n)}" for n in sample_sizes
        ) + "."
    if is_test:
        null_value = data["p0"] if "prop" in topic and topic == "ht_prop_z" else (
            data["mu0"] if topic == "ht_mean_t" else 0
        )
        alt = {"<": "<", ">": ">", "!=": "≠"}[data["direction"]]
        state = (
            f"Let {parameter} represent {context}. "
            f"H₀: {parameter} = {null_value:g}; Hₐ: {parameter} {alt} {null_value:g}."
        )
        plan = f"{procedure}. {random_text} {independence} {condition_text}"
        do = (
            f"{data['stat_name']} = {data['stat']:.4f}; P-value = {data['p_val']:.5f}; "
            + (f"df = {data['df']}." if data.get("df") is not None else "Use the standard normal model.")
        )
        reject = data["p_val"] <= data["alpha"]
        decision = "reject H₀" if reject else "fail to reject H₀"
        evidence = "convincing" if reject else "not convincing"
        conclude = (
            f"Since the P-value {data['p_val']:.5f} is {'less than or equal to' if reject else 'greater than'} "
            f"α = {data['alpha']:g}, we {decision}. There is {evidence} evidence that {context} "
            f"{ {'<': 'is less than', '>': 'is greater than', '!=': 'differs from'}[data['direction']] } "
            f"{null_value:g}."
        )
    else:
        confidence = data["conf_level"]
        state = (
            f"Let {parameter} represent {context}. The parameter of interest is {parameter}, "
            f"with a {confidence}% confidence level."
        )
        plan = f"{procedure}. {random_text} {independence} {condition_text}"
        do = (
            f"Interval bounds: L = {data['ci_lower']:.4f}, U = {data['ci_upper']:.4f}"
            + (f"; df = {data['df']}." if data.get("df") is not None else ".")
        )
        conclude = (
            f"We are {confidence}% confident that the interval from {data['ci_lower']:.4f} "
            f"to {data['ci_upper']:.4f} captures the true {_strip_true(context)}."
        )
    return {"state": state, "plan": plan, "do": do, "conclude": conclude}


def generate_frq_problem(topic: str, reading_difficulty: str = "standard") -> Dict[str, Any]:
    if topic not in FRQ_TOPICS:
        raise ValueError(f"Unknown full FRQ topic: {topic}")
    source_topic, title = FRQ_TOPICS[topic]
    base_difficulty = "advanced" if reading_difficulty == "challenge" else reading_difficulty
    if source_topic == "eda_graphs":
        if reading_difficulty == "challenge":
            problem = generate_eda_graph_compare_problem(
                "advanced", graph_types=["boxplot", "dotplot", "stemplot"]
            )
            frq_suffix = (
                "<p>Write a complete statistical paragraph comparing the two distributions in context.</p>"
            )
        else:
            generator = (
                generate_eda_graph_single_problem if random.random() < 0.4
                else generate_eda_graph_compare_problem
            )
            problem = generator(base_difficulty, graph_types=["boxplot", "dotplot", "stemplot"])
            frq_suffix = (
                "<p>Write a paragraph describing each distribution's shape and unusual features. "
                "Mention outliers and any visible gaps. Use the median and IQR or range with units, "
                "and compare groups when applicable.</p>"
            )
        data = dict(problem["metadata"])
        data["topic"] = source_topic
        data["frq_kind"] = "eda_graphs"
        result = {
            "type": topic, "title": title, "problem_mode": "full_frq",
            "prompt": problem["prompt"] + frq_suffix,
            "data": data,
            "exemplar": {"response": _eda_graphs_exemplar(data)},
        }
        if reading_difficulty == "challenge":
            result["reading_difficulty"] = "challenge"
        return result
    if source_topic == "study_design_frq":
        return _generate_study_design_frq(topic, title, reading_difficulty)
    if source_topic == "probability_frq":
        return _generate_probability_frq(topic, title, reading_difficulty)
    with no_condition_violations():
        if source_topic.startswith("chi_"):
            problem = generate_chi_problem(source_topic)
            analysis_topic = source_topic
        elif source_topic.startswith("reg_slope"):
            problem = generate_regression_problem(
                source_topic, "b0b1", base_difficulty, apply_reading=False
            )
            analysis_topic = source_topic
        else:
            gen_diff = "challenge" if reading_difficulty == "challenge" else "standard"
            problem = (
                generate_ht_problem(source_topic, gen_diff, apply_reading=False)
                if source_topic.startswith("ht_")
                else generate_ci_problem(source_topic, gen_diff, apply_reading=False)
            )
            analysis_topic = source_topic if source_topic.startswith("ht_") else f"ci_{source_topic}"
    data = dict(problem.get("metadata") or {})
    data["topic"] = analysis_topic
    data["procedure_name"] = procedure_name_for_topic(analysis_topic)
    data["parameter_symbol"] = PARAMETER_SYMBOLS[analysis_topic]
    data["parameter_description"] = (
        problem.get("parameter_description")
        or data.get("parameter_description")
        or {
            "ci_prop_z": "the true population proportion of surveyed individuals who responded favorably",
            "ci_prop_z_2samp": "the difference in true population proportions for Group 1 minus Group 2",
            "ci_mean_t": "the true population mean of the measured variable",
            "ci_mean_t_2samp": "the difference in true population means for Group 1 minus Group 2",
            "ci_matched_pairs_t": "the true mean paired difference in the measured outcome",
            "ht_matched_pairs_t": "the true mean paired difference in the measured outcome",
            "reg_slope_ci": "the true slope of the population regression line",
            "reg_slope_test": "the true slope of the population regression line",
        }.get(analysis_topic, "the population parameter in the scenario")
    )
    context_keywords = problem.get("context_keywords") or data.get("context_keywords")
    if analysis_topic.startswith("chi_"):
        context_keywords = list(context_keywords or _keywords(data["parameter_description"]))
        context_keywords.extend(_keywords(problem.get("prompt", "")))
        context_keywords.extend(_keywords(data.get("null_statement", "")))
        context_keywords.extend(_keywords(data.get("alternative_statement", "")))
        if analysis_topic in ("chi_gof", "chi_homogeneity"):
            context_keywords.extend(["category", "distribution"])
        data["context_keywords"] = list(dict.fromkeys(context_keywords))
    else:
        data["context_keywords"] = (
            list(context_keywords) if context_keywords
            else _keywords(data["parameter_description"])
        )
    data["sample_sizes"] = data.get("sample_sizes") or [
        value for value in (data.get("n"), data.get("n1"), data.get("n2")) if value is not None
    ]
    if analysis_topic.startswith("chi_"):
        data["frq_kind"] = analysis_topic
        data["parameter_symbol"] = PARAMETER_SYMBOLS[analysis_topic]
        data["stat"] = data["statistic"]
        data["p_val"] = data["p_value"]
        data["is_test"] = True
    elif analysis_topic == "ci_matched_pairs_t":
        data.update(
            frq_kind="matched_ci",
            parameter_symbol=PARAMETER_SYMBOLS[analysis_topic],
            conf_level=data["confidence"],
            ci_lower=data["lower"],
            ci_upper=data["upper"],
            is_test=False,
        )
    elif analysis_topic == "ht_matched_pairs_t":
        data.update(
            frq_kind="matched_ht",
            parameter_symbol=PARAMETER_SYMBOLS[analysis_topic],
            stat=data["test_statistic"],
            stat_name="t",
            p_val=data["p_value"],
            direction=data["alternative"],
            alpha=data["alpha"],
            is_test=True,
        )
    elif analysis_topic == "reg_slope_ci":
        data.update(
            frq_kind="slope_ci",
            parameter_symbol=PARAMETER_SYMBOLS[analysis_topic],
            conf_level=data["confidence"],
            ci_lower=data["lower"],
            ci_upper=data["upper"],
            is_test=False,
        )
    elif analysis_topic == "reg_slope_test":
        data.update(
            frq_kind="slope_ht",
            parameter_symbol=PARAMETER_SYMBOLS[analysis_topic],
            stat=data["stat"],
            stat_name="t",
            p_val=data["p_val"],
            direction=data["direction"],
            alpha=data["alpha"],
            is_test=True,
        )
    elif analysis_topic == "ci_prop_z":
        data.update(n=data["sample_sizes"][0], phat=data["point"])
    elif analysis_topic == "ci_prop_z_2samp":
        data.update(n1=data["sample_sizes"][0], n2=data["sample_sizes"][1])
    elif analysis_topic == "ci_mean_t":
        data.update(n=data["sample_sizes"][0], xbar=data["point"])
    elif analysis_topic == "ci_mean_t_2samp":
        data.update(n1=data["sample_sizes"][0], n2=data["sample_sizes"][1])
    is_test = analysis_topic.startswith("ht_")
    if "frq_kind" not in data:
        data["is_test"] = is_test
        if is_test:
            data["stat"] = data["test_statistic"]
            data["stat_name"] = "z" if analysis_topic.startswith("ht_prop") else "t"
            data["p_val"] = data["p_value"]
            data["direction"] = data["alternative"]
            data["conf_level"] = None
            data["ci_lower"] = None
            data["ci_upper"] = None
        else:
            data["stat"] = None
            data["stat_name"] = None
            data["p_val"] = None
            data["direction"] = None
            data["alpha"] = (100 - data["confidence"]) / 100
            data["conf_level"] = data["confidence"]
            data["ci_lower"] = data["lower"]
            data["ci_upper"] = data["upper"]
    exemplar = _exemplar(analysis_topic, data, data["procedure_name"])
    apply_reading_difficulty(problem, reading_difficulty)
    prompt = re.sub(
        r"<p>\s*Assume the samples or pairs were randomly selected.*?</p>",
        "",
        problem["prompt"],
        flags=re.IGNORECASE | re.DOTALL,
    )
    return {
        "type": topic,
        "title": title,
        "problem_mode": "full_frq",
        "prompt": prompt,
        **({"table_data": problem["table_data"]} if "table_data" in problem else {}),
        "data": data,
        "procedure_options": list(PROCEDURE_NAMES.values()),
        "exemplar": exemplar,
        "solution": "".join(
            f"<h4>{label}</h4><p>{exemplar[key]}</p>"
            for key, label in (("state", "State"), ("plan", "Plan"), ("do", "Do"), ("conclude", "Conclude"))
        ),
    }


def _number_list(value: Any) -> List[float]:
    if isinstance(value, (int, float)) and math.isfinite(float(value)):
        return [float(value)]
    if not isinstance(value, str):
        return []
    found: List[float] = []
    for match in re.finditer(r"(?<![\w.])[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?", value.replace(",", "")):
        try:
            found.append(float(match.group(0)))
        except ValueError:
            continue
    return found


def _number_near_pattern(
    text: str,
    target: float,
    marker_pattern: str,
    window: int = 120,
    tolerance: float = 0.005,
) -> bool:
    number_pattern = re.compile(rf"(?<![\w.])({_NUMBER_PATTERN})(?![\w.])")
    for match in number_pattern.finditer(text):
        if abs(float(match.group(1)) - target) > tolerance:
            continue
        context = text[max(0, match.start() - window):match.end() + window]
        if re.search(marker_pattern, context):
            return True
    return False


def _contains_number(text: str, target: float, tolerance: float = 0.005) -> bool:
    return any(abs(value - target) <= tolerance for value in _number_list(text))


def _is_ci_mean_t_procedure(text: str) -> bool:
    normalized = _normalize_plan_text(text)
    interval = re.search(r"\bt\s+interval\b", normalized)
    if not interval:
        return False
    if re.search(r"\b1\s+sample\b", normalized):
        return True
    nearby_text = normalized[
        max(0, interval.start() - 40):interval.end() + 60
    ]
    return bool(re.search(r"\b(?:population\s+)?mean\b", nearby_text))


_TOPIC_PROCEDURE_PATTERNS: Dict[str, List[str]] = {
    "ci_prop_z": [
        r"\b1\s+(?:sample|prop(?:ortion)?)\s+z\s+interval(?:\s+for\s+(?:a\s+|the\s+)?(?:population\s+)?(?:proportion|p))?\b",
        r"\b(?:one\s+)?proportion\s+z\s+interval\b",
        r"\bz\s+interval\s+for\s+(?:a\s+|the\s+)?(?:population\s+)?(?:proportion|p)\b",
    ],
    "ht_prop_z": [
        r"\b1\s+(?:sample|prop(?:ortion)?)\s+z\s+test(?:\s+for\s+(?:a\s+|the\s+)?(?:population\s+)?(?:proportion|p))?\b",
        r"\b(?:one\s+)?proportion\s+z\s+test\b",
        r"\bz\s+test\s+for\s+(?:a\s+|the\s+)?(?:population\s+)?(?:proportion|p)\b",
    ],
    "ci_prop_z_2samp": [
        r"\b2\s+(?:sample|prop(?:ortion)?)\s+z\s+interval(?:\s+for\s+(?:a\s+|the\s+)?(?:difference\s+(?:in|of|between)\s+)?(?:(?:two|2)\s+)?(?:population\s+)?(?:proportions?|p\s*1\s*[-]?\s*p\s*2))?\b",
        r"\btwo\s+proportion\s+z\s+interval\b",
        r"\bz\s+interval\s+for\s+(?:a\s+|the\s+)?difference\s+(?:in|of|between)\s+(?:(?:two|2)\s+)?(?:population\s+)?proportions?\b",
    ],
    "ht_prop_z_2samp": [
        r"\b2\s+(?:sample|prop(?:ortion)?)\s+z\s+test(?:\s+for\s+(?:a\s+|the\s+)?(?:difference\s+(?:in|of|between)\s+)?(?:(?:two|2)\s+)?(?:population\s+)?(?:proportions?|p\s*1\s*[-]?\s*p\s*2))?\b",
        r"\btwo\s+proportion\s+z\s+test\b",
        r"\bz\s+test\s+for\s+(?:a\s+|the\s+)?difference\s+(?:in|of|between)\s+(?:(?:two|2)\s+)?(?:population\s+)?proportions?\b",
    ],
    "ci_mean_t": [
        r"\b1\s+sample\s+t\s+interval(?:\s+for\s+(?:a\s+|the\s+)?(?:population\s+)?(?:mean|mu))?\b",
        r"\bt\s+interval\s+for\s+(?:a\s+|the\s+)?(?:population\s+)?(?:mean|mu)\b",
    ],
    "ht_mean_t": [
        r"\b1\s+sample\s+t\s+test(?:\s+for\s+(?:a\s+|the\s+)?(?:population\s+)?(?:mean|mu))?\b",
        r"\bt\s+test\s+for\s+(?:a\s+|the\s+)?(?:population\s+)?(?:mean|mu)\b",
    ],
    "ci_mean_t_2samp": [
        r"\b2\s+sample\s+t\s+interval(?:\s+for\s+(?:a\s+|the\s+)?(?:difference\s+(?:in|of|between)\s+)?(?:(?:two|2)\s+)?(?:population\s+)?(?:means?|mu\s*1\s*[-]?\s*mu\s*2))?\b",
        r"\bt\s+interval\s+for\s+(?:a\s+|the\s+)?difference\s+(?:in|of|between)\s+(?:(?:two|2)\s+)?(?:population\s+)?means?\b",
    ],
    "ht_mean_t_2samp": [
        r"\b2\s+sample\s+t\s+test(?:\s+for\s+(?:a\s+|the\s+)?(?:difference\s+(?:in|of|between)\s+)?(?:(?:two|2)\s+)?(?:population\s+)?(?:means?|mu\s*1\s*[-]?\s*mu\s*2))?\b",
        r"\bt\s+test\s+for\s+(?:a\s+|the\s+)?difference\s+(?:in|of|between)\s+(?:(?:two|2)\s+)?(?:population\s+)?means?\b",
    ],
}


def _matches_topic_procedure(text: str, topic: str) -> bool:
    normalized = _normalize_plan_text(text)
    if not normalized:
        return False
    # Reject 2-sample matches when topic is 1-sample and vice-versa.
    is_two_sample = topic.endswith("_2samp")
    patterns = _TOPIC_PROCEDURE_PATTERNS.get(topic, [])
    for pat in patterns:
        for match in re.finditer(pat, normalized):
            prefix = normalized[max(0, match.start() - 15):match.start()]
            if not is_two_sample and re.search(r"\b(?:2|two)\s+(?:sample|prop(?:ortion)?)\s*$", prefix):
                continue
            if not is_two_sample and re.search(r"\bdifference\s+(?:in|of|between)\b", normalized[match.start():match.end() + 30]):
                continue
            return True
    return False


def _procedure_name_matches(
    procedure: str,
    plan: str,
    expected_procedure: str,
    topic: str,
) -> bool:
    expected = _normalize_plan_text(expected_procedure)
    normalized_plan = _normalize_plan_text(plan)
    if (
        _normalize_plan_text(procedure) == expected
        or expected in normalized_plan
    ):
        return True
    if _matches_topic_procedure(procedure, topic) or _matches_topic_procedure(plan, topic):
        return True
    return topic == "ci_mean_t" and (
        _is_ci_mean_t_procedure(procedure)
        or _is_ci_mean_t_procedure(plan)
    )


def _mentions_parameter(text: str, parameter: str) -> bool:
    if parameter == "p":
        return bool(
            re.search(r"\bp\b(?!\s*[- ]?\s*value)", text)
            or re.search(r"\b(?:true|population)\s+(?:population\s+)?proportion\b", text)
        )
    if parameter == "mu":
        return bool(
            re.search(r"\bmu\b", text)
            or re.search(r"\b(?:true|population)\s+(?:population\s+)?mean\b", text)
        )
    if parameter == "mu_diff":
        return bool(
            re.search(r"\bmu[_ ]?d(?:iff)?\b", text)
            or re.search(
                r"\b(?:mean|average)\s+(?:paired\s+)?difference\b"
                r"|\bpaired\s+(?:mean\s+)?difference\b"
                r"|\bmatched\s+pairs?\s+difference\b",
                text,
            )
        )
    if parameter == "beta1":
        return bool(
            re.search(r"\bbeta\s*1?\b", text)
            or re.search(
                r"\b(?:population\s+)?regression\s+slope\b"
                r"|\bslope\s+of\s+(?:the\s+)?(?:population\s+)?regression\s+line\b"
                r"|\bpopulation\s+regression\s+line\b",
                text,
            )
        )
    if parameter in ("p1 - p2", "mu1 - mu2"):
        quantity = "proportions" if parameter.startswith("p") else "means"
        defined_difference = re.search(
            rf"\b(?:true\s+)?difference\s+(?:in|between)\s+"
            rf"(?:the\s+)?(?:(?:true|population)\s+)?(?:population\s+)?{quantity}\b",
            text,
        )
        return bool(defined_difference) or parameter.replace(" ", "") in text.replace(" ", "")
    return parameter.replace(" ", "") in text.replace(" ", "")


def _parse_number(value: Any) -> Optional[float]:
    if isinstance(value, (int, float)) and math.isfinite(float(value)):
        return float(value)
    if not isinstance(value, str):
        return None
    try:
        tree = ast.parse(value.strip().replace(",", ""), mode="eval")
    except (SyntaxError, ValueError):
        values = _number_list(value)
        return values[-1] if values else None

    def evaluate(node: ast.AST) -> float:
        if isinstance(node, ast.Expression):
            return evaluate(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return float(node.value)
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
            operand = evaluate(node.operand)
            return operand if isinstance(node.op, ast.UAdd) else -operand
        if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Pow)):
            left, right = evaluate(node.left), evaluate(node.right)
            operations = {
                ast.Add: lambda: left + right, ast.Sub: lambda: left - right,
                ast.Mult: lambda: left * right, ast.Div: lambda: left / right,
                ast.Pow: lambda: left ** right,
            }
            return operations[type(node.op)]()
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "sqrt"
            and len(node.args) == 1
            and not node.keywords
        ):
            return math.sqrt(evaluate(node.args[0]))
        raise ValueError("Unsupported numeric expression")
    try:
        result = evaluate(tree)
        return result if math.isfinite(result) else None
    except (ValueError, ZeroDivisionError, OverflowError):
        return None


_NUMBER_PATTERN = r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?"


def _normalize_do_text(text: str) -> str:
    value = _clean_lines(text)
    value = re.sub(r"χ\s*\^\s*2\b", "chi2", value)
    value = re.sub(r"\bchi\s*[- ]?(?:square|squared)\b", "chi2", value)
    value = re.sub(r"√\s*\(", "sqrt(", value)
    value = value.replace("²", "**2").replace("³", "**3")
    return value.replace("±", "+/-")


def _extract_labeled_number(
    text: str,
    label_pattern: str,
    stop_label_pattern: str = "",
    clause_only: bool = False,
) -> Optional[float]:
    separator = r"(?:=|≈|~|:|\bis\b)"
    p_value = r"p[ \t]*[- ]?[ \t]*value|pval"
    pattern = re.compile(
        rf"\b(?P<label>{label_pattern})(?:[ \t]*{separator}[ \t]*|"
        rf"[ \t]+(?={_NUMBER_PATTERN}))",
        re.IGNORECASE,
    )
    result = None
    for match in pattern.finditer(text):
        if not re.search(separator, match.group(0)[len(match.group("label")):]) and not re.fullmatch(
            p_value, match.group("label"), re.IGNORECASE
        ):
            continue
        expression = text[match.end():]
        if clause_only:
            expression = re.split(r"[;\n]|\.(?:\s|$)", expression, maxsplit=1)[0]
        stop = (
            rf"|\b(?:{stop_label_pattern})[ \t]*{separator}"
            rf"|(?=\b(?:{stop_label_pattern})\b)\b(?:{p_value})[ \t]+"
            rf"(?={_NUMBER_PATTERN})"
            if stop_label_pattern else ""
        )
        boundary = re.search(rf"\n[ \t]*\n{stop}", expression, re.IGNORECASE)
        if boundary:
            expression = expression[:boundary.start()]
        expression = re.sub(r"(?:\^|\*\*)[ \t]*[-+]?\d+|[²³]", "", expression)
        expression = re.sub(rf"(?<![\w.]){_NUMBER_PATTERN}[ \t]*%", "", expression)
        values = _number_list(expression)
        if values:
            result = values[-1]
    return result


def _parse_interval_bounds(text: str) -> Tuple[Optional[float], Optional[float]]:
    text = _normalize_do_text(text)
    lower = _extract_labeled_number(text, "L", r"U|df", clause_only=True)
    upper = _extract_labeled_number(text, "U", "df", clause_only=True)
    if lower is not None and upper is not None:
        return lower, upper

    pair_pattern = re.compile(
        rf"[\(\[]\s*({_NUMBER_PATTERN})\s*,\s*({_NUMBER_PATTERN})\s*[\)\]]"
    )
    pairs = list(pair_pattern.finditer(text))
    if pairs:
        return float(pairs[-1].group(1)), float(pairs[-1].group(2))

    plus_minus_pattern = re.compile(
        rf"({_NUMBER_PATTERN})\s*\+/\-\s*({_NUMBER_PATTERN})(?!\s*[A-Za-z0-9.+*/^√(\-])"
    )
    plus_minus = list(plus_minus_pattern.finditer(text))
    if plus_minus:
        center = float(plus_minus[-1].group(1))
        margin = abs(float(plus_minus[-1].group(2)))
        return center - margin, center + margin

    inequality_pattern = re.compile(
        rf"(?<![\w.])({_NUMBER_PATTERN})\s*(?:<=|<)\s*"
        rf"[a-zA-Z_][\w₀₁₂ₐ]*\s*(?:<=|<)\s*({_NUMBER_PATTERN})(?![\w.])"
    )
    inequalities = list(inequality_pattern.finditer(text))
    if inequalities:
        return float(inequalities[-1].group(1)), float(inequalities[-1].group(2))

    range_pattern = re.compile(
        rf"(?<![\w.])(?:from\s+)?({_NUMBER_PATTERN})\s+to\s+({_NUMBER_PATTERN})(?![\w.])",
        re.IGNORECASE,
    )
    ranges = list(range_pattern.finditer(text))
    if ranges:
        return float(ranges[-1].group(1)), float(ranges[-1].group(2))

    between_pattern = re.compile(
        rf"\bbetween\s+({_NUMBER_PATTERN})\s+and\s+({_NUMBER_PATTERN})(?![\w.])",
        re.IGNORECASE,
    )
    between = list(between_pattern.finditer(text))
    if between:
        return float(between[-1].group(1)), float(between[-1].group(2))
    return None, None


def _parse_conclusion_p_value(text: str) -> Optional[float]:
    match = re.search(
        rf"\b(?:p\s*[- ]?\s*value|pval)\s*(?:=|≈|~|:|\bis\b)?\s*({_NUMBER_PATTERN})",
        text,
        re.IGNORECASE,
    )
    return float(match.group(1)) if match else _extract_labeled_number(text, "p")


def _has_statistical_attempt(
    text: str, data: Dict[str, Any], context_words: List[str]
) -> bool:
    normalized = _clean(text)
    null_reference = r"(?:h\s*0|ho|the\s+null(?:\s+hypothesis)?|null(?:\s+hypothesis)?)"
    decision = bool(re.search(
        rf"\b(?:reject(?:ed|ing)?|fail(?:ed|ing)?\s+to\s+reject|"
        rf"do\s+not\s+reject|don't\s+reject|cannot\s+reject|can't\s+reject)\b"
        rf".{{0,50}}\b{null_reference}\b"
        rf"|\b{null_reference}\b.{{0,50}}\b(?:reject(?:ed|ing)?|"
        rf"fail(?:ed|ing)?\s+to\s+reject|do\s+not\s+reject|don't\s+reject|"
        rf"cannot\s+reject|can't\s+reject)\b",
        normalized,
    ))
    p_value = _parse_conclusion_p_value(normalized)
    try:
        alpha = float(data["alpha"])
    except (KeyError, TypeError, ValueError, OverflowError):
        alpha = None
    comparison = bool(
        p_value is not None
        and alpha is not None
        and _contains_number(normalized, alpha, 0.005)
        and re.search(
            r"(?:p\s*[- ]?\s*value|pval)[^.!?;\n]{0,80}"
            r"(?:<=|>=|<|>|less than|greater than|below|above|at most|exceeds)"
            r"[^.!?;\n]*\b(?:alpha)\b"
            r"|\balpha\b[^.!?;\n]{0,80}"
            r"(?:<=|>=|<|>|less than|greater than|below|above|at most|exceeds)"
            r"[^.!?;\n]*(?:p\s*[- ]?\s*value|pval)",
            normalized,
        )
    )
    context_or_evidence = _matches_context(normalized, context_words) or bool(re.search(
        r"\b(?:evidence|statistically significant|significant evidence|"
        r"convincing evidence|results? (?:support|suggest|indicate)|"
        r"data (?:support|suggest|indicate))\b",
        normalized,
    ))
    return (decision or comparison) and context_or_evidence


def _has_statistical_signal(text: str) -> bool:
    return bool(re.search(
        r"\b(?:h\s*0|ho|null|parameter|confidence|interval|sample|"
        r"proportion|mean|p\s*[- ]?\s*value|pval|alpha|statistic|"
        r"hypothesis|significant|evidence|random|standard error)\b",
        _clean(text),
    ))


def _has_interval_attempt(text: str, context_words: List[str]) -> bool:
    normalized = _clean(text)
    has_bounds = all(bound is not None for bound in _parse_interval_bounds(normalized))
    interprets = bool(re.search(r"\bconfiden(?:t|ce)\b", normalized)) and _interprets_interval(normalized)
    context = _matches_context(normalized, context_words) or bool(re.search(
        r"\b(?:true|population)\b", normalized
    ))
    return has_bounds and interprets and context


def _gate_partial_credit(
    results: Dict[str, Dict[str, str]], has_attempt: bool, submitted_text: str,
    is_test: bool = True,
) -> None:
    if has_attempt:
        return
    force_needs_revision = not _has_statistical_signal(submitted_text)
    for section in results.values():
        if section["score_code"] == "P" or (
            force_needs_revision and section["score_code"] == "E"
        ):
            section["score_code"] = "I"
            section["score_label"] = "Needs Revision"
            section["feedback"] = (
                "Show a statistical decision about H₀ or a numeric P-value-versus-α comparison, "
                "then connect it to the scenario or statistical evidence."
                if is_test else
                "Show the interval bounds and interpret them with the confidence level "
                "and the population parameter in context."
            )


def _parse_do_results(
    topic: str,
    data: Dict[str, Any],
    do_text: str,
    legacy_values: Dict[str, Any],
) -> Dict[str, Optional[float]]:
    do_text = _normalize_do_text(do_text)
    if do_text.strip():
        if topic.startswith("ht_") or topic.startswith("chi_") or topic == "reg_slope_test":
            stat_name = re.escape(str(data["stat_name"]))
            stat_pattern = rf"{stat_name}|test[ \t]*[- ]?stat(?:istic)?|{stat_name}[ \t]*[- ]?stat(?:istic)?"
            p_stop = rf"{stat_pattern}|df|degrees?[ \t]+of[ \t]+freedom|alpha"
            df_stop = rf"{stat_pattern}|p\s*[- ]?\s*value|pval|p|alpha"
            result = {
                "stat": _extract_labeled_number(
                    do_text, stat_pattern, r"p\s*[- ]?\s*value|pval|p|df|degrees?[ \t]+of[ \t]+freedom"
                ),
                "p_value": _extract_labeled_number(
                    do_text, r"p\s*[- ]?\s*value|pval", p_stop
                ),
                "df": _extract_labeled_number(
                    do_text, r"df|degrees?[ \t]+of[ \t]+freedom", df_stop
                ),
            }
            if result["p_value"] is None:
                result["p_value"] = _extract_labeled_number(
                    do_text, "p", p_stop
                )
            return result
        lower, upper = _parse_interval_bounds(do_text)
        df_match = re.search(r"\bdf\b[^\n]*", do_text)
        df_clause = re.split(r";|\.(?:\s|$)", df_match.group(0))[0] if df_match else ""
        return {
            "lower": lower,
            "upper": upper,
            "df": _extract_labeled_number(df_clause, "df"),
        }

    if topic.startswith("ht_"):
        return {
            key: _parse_number(legacy_values.get(key))
            for key in ("stat", "p_value", "df")
        }
    return {
        key: _parse_number(legacy_values.get(key))
        for key in ("lower", "upper", "df")
    }


def _grade(score_parts: List[bool]) -> str:
    passed = sum(score_parts)
    if passed == len(score_parts):
        return "E"
    if passed:
        return "P"
    return "I"


def _feedback(code: str, good: str, needs_work: str, incorrect: str) -> str:
    return good if code == "E" else needs_work if code == "P" else incorrect


def _score_label(code: str) -> str:
    return {"E": "Full Credit", "P": "Partial Credit", "I": "Needs Revision"}[code]


def _frq_section_result(label: str, code: str, feedback: str) -> Dict[str, str]:
    return {
        "label": label,
        "score_code": code,
        "score_label": _score_label(code),
        "feedback": feedback,
    }


def _study_design_frq_scenarios() -> List[Dict[str, Any]]:
    return [
        {
            "id": "srs_nonresponse",
            "study_type": "observational",
            "prompt": (
                "A school district wants to estimate the proportion of high school students who work part-time jobs. "
                "Using the complete enrollment roster, researchers select a simple random sample of 200 students and email "
                "a survey link. Only 74 students reply, and seniors respond at a much lower rate than freshmen."
            ),
            "method_keywords": ["simple random", "srs", "random sample", "random-number", "enrollment roster"],
            "bias_keywords": ["nonresponse", "response rate", "did not respond", "no response", "bias", "unrepresentative"],
            "can_generalize": False,
            "can_cause": False,
            "context_keywords": ["student", "part-time", "job", "district", "senior", "freshmen", "survey"],
            "exemplar": (
                "This is an observational study that attempted a simple random sample (SRS) from the enrollment roster. "
                "However, severe nonresponse bias is a major concern because only 74 of 200 students replied and seniors "
                "responded at a much lower rate; students who work long hours may be less likely to answer, skewing the estimate. "
                "Because of this high, differential nonresponse, the results cannot reliably be generalized to all high school students in the district. "
                "In addition, because there was no random assignment to treatments, the study cannot establish a cause-and-effect relationship."
            ),
        },
        {
            "id": "stratified_obs",
            "study_type": "observational",
            "prompt": (
                "A university wants to compare average weekly sleep hours among undergraduates. The registrar splits the "
                "complete student list into four class years (freshman, sophomore, junior, senior), then randomly selects "
                "40 students from each class year to complete a sleep diary."
            ),
            "method_keywords": ["stratified", "strata", "class year", "within each", "random sample"],
            "bias_keywords": ["representation", "every class", "all class", "variability", "reduce", "self-report", "diary"],
            "can_generalize": True,
            "can_cause": False,
            "context_keywords": ["sleep", "undergraduate", "student", "university", "class year", "hours"],
            "exemplar": (
                "This is an observational study using a stratified random sample with class year as the strata. "
                "Stratifying ensures representation from every class year and helps reduce sampling variability compared to an SRS "
                "(though self-reported sleep diaries could still introduce minor response bias). "
                "Because students were randomly selected from the complete undergraduate list, results can be generalized to all undergraduates at the university. "
                "Because there was no random assignment to sleep schedules or treatments, cause-and-effect conclusions cannot be drawn."
            ),
        },
        {
            "id": "voluntary_obs",
            "study_type": "observational",
            "prompt": (
                "A city transit agency posts an optional online poll on its homepage asking riders whether bus routes are reliable. "
                "Over one week, 480 riders choose to submit responses, with most complaining about late evening buses."
            ),
            "method_keywords": ["voluntary", "self-select", "open poll", "optional", "choose to submit", "convenience"],
            "bias_keywords": ["voluntary response", "strong opinion", "bias", "dissatisfied", "undercoverage", "not random"],
            "can_generalize": False,
            "can_cause": False,
            "context_keywords": ["transit", "bus", "rider", "route", "reliable", "poll", "city"],
            "exemplar": (
                "This is an observational study using a voluntary response sample. "
                "It suffers from voluntary response bias because riders with strong negative opinions—especially frustrated commuters—are "
                "much more likely to opt in, overestimating unreliability; it also excludes riders who do not visit the website. "
                "Because the sample was not randomly selected, the results cannot be generalized to all city bus riders. "
                "And because there was no random assignment of treatments, this study cannot establish cause-and-effect."
            ),
        },
        {
            "id": "crd_volunteers_exp",
            "study_type": "experiment",
            "prompt": (
                "A sports lab recruits 60 adult volunteer runners from a local running club to test a new stretching routine. "
                "Using a random-number generator, researchers assign 30 runners to the new routine and 30 to the standard routine, "
                "then measure sprint times after four weeks. Runners are aware of which routine they perform."
            ),
            "method_keywords": ["completely randomized", "random assignment", "randomly assign", "control group", "two treatments"],
            "bias_keywords": ["confounding", "balance", "blind", "placebo", "volunteer", "expectation", "control"],
            "can_generalize": False,
            "can_cause": True,
            "context_keywords": ["runner", "stretch", "routine", "sprint", "volunteer", "club", "time"],
            "exemplar": (
                "This is a completely randomized experiment because researchers randomly assigned 60 volunteers to two treatments "
                "(new stretching routine vs. standard routine). Random assignment helps balance confounding variables across groups, "
                "though lack of blinding could introduce expectation effects since runners know their routine. "
                "Because the runners were volunteers rather than a random sample, the results cannot be generalized to all adult runners. "
                "However, because treatments were randomly assigned, the experiment can establish a cause-and-effect relationship for runners like those in the study."
            ),
        },
        {
            "id": "block_rand_sample_exp",
            "study_type": "experiment",
            "prompt": (
                "An agricultural agency selects a random sample of 80 tomato plots from a large regional farm network. "
                "Because soil moisture varies sharply across fields, researchers first group the plots into dry-soil and wet-soil "
                "blocks. Within each block, half the plots are randomly assigned a new drip fertilizer and half receive standard fertilizer."
            ),
            "method_keywords": ["randomized block", "block", "random assignment", "randomly assigned", "random sample"],
            "bias_keywords": ["soil moisture", "variability", "confounding", "block", "control", "balance", "precision"],
            "can_generalize": True,
            "can_cause": True,
            "context_keywords": ["tomato", "plot", "soil", "moisture", "fertilizer", "farm", "drip"],
            "exemplar": (
                "This is a randomized block experiment conducted on a random sample of tomato plots. "
                "Blocking by soil moisture (dry vs. wet) controls for a major source of variability in yield, reducing unexplained variation "
                "and making it easier to detect a fertilizer effect; random assignment within blocks balances other confounders. "
                "Because the 80 plots were randomly selected from the regional farm network, results can be generalized to that network. "
                "Because fertilizers were randomly assigned within blocks, the study can also establish a cause-and-effect relationship."
            ),
        },
        {
            "id": "cluster_obs",
            "study_type": "observational",
            "prompt": (
                "A state education office studies library usage across all 90 elementary schools in a region. "
                "Researchers randomly choose 9 schools from the complete list of schools and survey every student in those 9 schools."
            ),
            "method_keywords": ["cluster", "intact group", "every student", "all students in", "random sample"],
            "bias_keywords": ["cluster", "similarity", "homogeneous", "variability", "school", "nonresponse", "represent"],
            "can_generalize": True,
            "can_cause": False,
            "context_keywords": ["library", "school", "elementary", "student", "state", "region"],
            "exemplar": (
                "This is an observational study using a cluster random sample, where schools are the intact clusters. "
                "Randomly choosing clusters from a complete list is practical, though cluster sampling can have higher sampling variability "
                "if students within the same school share similar library habits. "
                "Because the 9 schools were selected at random from all 90 schools, the findings can be generalized to students across the region. "
                "Because there was no random assignment to treatments, no cause-and-effect claim can be supported."
            ),
        },
    ]


def _generate_study_design_frq(topic: str, title: str, reading_difficulty: str) -> Dict[str, Any]:
    scenario = dict(random.choice(_study_design_frq_scenarios()))
    if reading_difficulty == "challenge":
        suffix = (
            "<p>Write a complete statistical paragraph evaluating the study design, potential bias or "
            "experimental control, and scope of inference (both generalization and causation) in context.</p>"
        )
    else:
        suffix = (
            "<p>(a) Identify the study type (observational study or experiment) and the sampling or "
            "experimental design method used.<br>"
            "(b) Explain one key source of bias or one way the design controls variability/confounding in context.<br>"
            "(c) State whether the results can be generalized to the population and justify why.<br>"
            "(d) State whether a cause-and-effect conclusion can be established and justify why.</p>"
        )
    data = {
        "topic": "study_design_frq",
        "frq_kind": "study_design_frq",
        "scenario_id": scenario["id"],
        "study_type": scenario["study_type"],
        "method_keywords": scenario["method_keywords"],
        "bias_keywords": scenario["bias_keywords"],
        "can_generalize": scenario["can_generalize"],
        "can_cause": scenario["can_cause"],
        "context_keywords": scenario["context_keywords"],
        "exemplar_text": scenario["exemplar"],
    }
    result: Dict[str, Any] = {
        "type": topic,
        "title": title,
        "problem_mode": "full_frq",
        "prompt": f"<p>{scenario['prompt']}</p>{suffix}",
        "data": data,
        "exemplar": {"response": scenario["exemplar"]},
    }
    if reading_difficulty == "challenge":
        result["reading_difficulty"] = "challenge"
    return result


def _generate_probability_frq(topic: str, title: str, reading_difficulty: str) -> Dict[str, Any]:
    contexts = [
        ("Commuter Mode & Arrival", "Bus", "Car", "On Time", "Late", "commuters", "arriving on time", "taking the bus"),
        ("Streaming Plan & Renewal", "Ad-Free", "Basic", "Renewed", "Canceled", "subscribers", "renewing", "having the Ad-Free plan"),
        ("Study Group & Exam Outcome", "Joined Group", "Studied Alone", "Passed", "Did Not Pass", "students", "passing the exam", "joining a study group"),
        ("Coffee Preference & Order", "Iced", "Hot", "Dark Roast", "Light Roast", "customers", "ordering dark roast", "ordering an iced drink"),
    ]
    ctx_title, row1, row2, col1, col2, units, event_a_desc, event_b_desc = random.choice(contexts)
    is_independent = random.choice([True, False])
    if is_independent:
        c1 = random.randint(12, 28)
        c2 = random.randint(12, 28)
        s1 = random.randint(2, 4)
        s2 = random.randint(2, 4)
        a, b, c, d = s1 * c1, s1 * c2, s2 * c1, s2 * c2
    else:
        while True:
            b_total = random.randint(60, 110)
            nb_total = random.randint(60, 110)
            p1 = random.uniform(0.55, 0.82)
            p2 = random.uniform(0.20, 0.45)
            if random.choice([True, False]):
                p1, p2 = p2, p1
            a = max(5, round(b_total * p1))
            b = b_total - a
            c = max(5, round(nb_total * p2))
            d = nb_total - c
            tot = a + b + c + d
            if abs((a / b_total) - ((a + c) / tot)) >= 0.12:
                break

    row1_tot = a + b
    row2_tot = c + d
    col1_tot = a + c
    col2_tot = b + d
    total = row1_tot + row2_tot
    p_a = col1_tot / total
    p_b = row1_tot / total
    p_a_and_b = a / total
    p_a_given_b = a / row1_tot

    table_html = (
        '<table class="data-table" style="margin:10px 0;border-collapse:collapse;font-size:0.9rem;">'
        f"<thead><tr><th>{ctx_title}</th><th>{col1} (A)</th><th>{col2}</th><th>Total</th></tr></thead>"
        "<tbody>"
        f"<tr><td><strong>{row1} (B)</strong></td><td>{a}</td><td>{b}</td><td><strong>{row1_tot}</strong></td></tr>"
        f"<tr><td><strong>{row2}</strong></td><td>{c}</td><td>{d}</td><td><strong>{row2_tot}</strong></td></tr>"
        f"<tr><td><strong>Total</strong></td><td><strong>{col1_tot}</strong></td><td><strong>{col2_tot}</strong></td><td><strong>{total}</strong></td></tr>"
        "</tbody></table>"
    )
    intro = (
        f"<p>A random sample of {total} {units} was cross-classified as shown in the table below. "
        f"Let event <strong>A</strong> be {event_a_desc} and event <strong>B</strong> be {event_b_desc}.</p>"
        f"{table_html}"
    )
    if reading_difficulty == "challenge":
        suffix = (
            "<p>Find \\(P(A)\\), \\(P(A \\cap B)\\), and \\(P(A \\mid B)\\) (rounded to three or four decimals), "
            "justify statistically whether events A and B are independent, and interpret \\(P(A \\mid B)\\) in context.</p>"
        )
    else:
        suffix = (
            "<p>(a) Compute \\(P(A)\\) and \\(P(A \\cap B)\\).<br>"
            "(b) Compute \\(P(A \\mid B)\\).<br>"
            "(c) Are events A and B independent? Justify your answer using probabilities from (a) and (b).<br>"
            "(d) Interpret \\(P(A \\mid B)\\) in the context of this study.</p>"
        )

    indep_word = "are independent" if is_independent else "are not independent"
    cmp_sym = "=" if is_independent else "≠"
    exemplar = (
        f"P(A) = {col1_tot}/{total} = {p_a:.4f} and P(A ∩ B) = {a}/{total} = {p_a_and_b:.4f}. "
        f"P(A | B) = {a}/{row1_tot} = {p_a_given_b:.4f}. "
        f"Since P(A | B) = {p_a_given_b:.4f} {cmp_sym} {p_a:.4f} = P(A), events A and B {indep_word}. "
        f"In context, among {units} {event_b_desc}, about {p_a_given_b * 100:.1f}% are {event_a_desc}."
    )
    context_keywords = [
        w.lower()
        for w in [units, row1, row2, col1, col2, *event_a_desc.split(), *event_b_desc.split()]
        if len(w) >= 3
    ]
    data = {
        "topic": "probability_frq",
        "frq_kind": "probability_frq",
        "total": total,
        "row1_tot": row1_tot,
        "col1_tot": col1_tot,
        "joint_ab": a,
        "p_a": round(p_a, 6),
        "p_b": round(p_b, 6),
        "p_a_and_b": round(p_a_and_b, 6),
        "p_a_given_b": round(p_a_given_b, 6),
        "is_independent": is_independent,
        "context_keywords": list(dict.fromkeys(context_keywords)),
        "exemplar_text": exemplar,
    }
    result: Dict[str, Any] = {
        "type": topic,
        "title": title,
        "problem_mode": "full_frq",
        "prompt": intro + suffix,
        "data": data,
        "exemplar": {"response": exemplar},
    }
    if reading_difficulty == "challenge":
        result["reading_difficulty"] = "challenge"
    return result


def _contains_prob_value(raw_text: str, target: float, tol: float = 0.006) -> bool:
    for m in re.finditer(r"(\d+(?:\.\d+)?)\s*/\s*(\d+(?:\.\d+)?)", raw_text):
        num, den = float(m.group(1)), float(m.group(2))
        if den > 0 and abs((num / den) - target) <= tol:
            return True
    for m in re.finditer(r"(\d+(?:\.\d+)?)\s*%", raw_text):
        if abs((float(m.group(1)) / 100.0) - target) <= tol:
            return True
    for m in re.finditer(r"(?<![\w/.])(?:\d+\.\d+|\.\d+|\d+)(?![\w/.%])", raw_text):
        try:
            val = float(m.group(0))
        except ValueError:
            continue
        if abs(val - target) <= tol:
            return True
    return False


def _evaluate_study_design_frq(payload: Dict[str, Any], data: Dict[str, Any]) -> Dict[str, Any]:
    raw_text = str(payload.get("response_text") or "")
    text = _clean(raw_text)
    if not text:
        raise ValueError("Enter a response before submitting.")

    study_type = str(data.get("study_type") or "observational")
    has_type = (
        bool(re.search(r"\bobservational\b", text))
        if study_type == "observational"
        else bool(re.search(r"\bexperiment(?:al)?\b", text))
    )
    has_method = any(_clean(kw) in text for kw in (data.get("method_keywords") or []))
    if has_type and has_method:
        design_code, design_fb = "E", "Correctly identified both the study type and sampling/assignment method."
    elif has_type or has_method:
        design_code, design_fb = "P", "Identify both the study type (observational study vs. experiment) and the specific design method."
    else:
        design_code, design_fb = "I", "State whether this is an observational study or an experiment and name the sampling/assignment design."

    has_bias_kw = any(_clean(kw) in text for kw in (data.get("bias_keywords") or []))
    has_ctx = any(_clean(kw) in text for kw in (data.get("context_keywords") or []))
    if has_bias_kw and has_ctx:
        bias_code, bias_fb = "E", "Clearly addressed bias/control in the context of the study."
    elif has_bias_kw:
        bias_code, bias_fb = "P", "Tie your bias or experimental-control point directly to the scenario context."
    else:
        bias_code, bias_fb = "I", "Explain the main source of bias or how randomization/blocking controls variability."

    can_gen = bool(data.get("can_generalize"))
    neg_gen = bool(re.search(
        r"\b(?:cannot|can't|not(?:\s+\w+){0,2}|no|unlikely\s+to|fail(?:s)?\s+to|unable\s+to)\s+(?:\w+\s+){0,3}(?:generaliz|extend)"
        r"|\b(?:generaliz\w*|extend\w*)\b(?:\s+\w+){0,3}\s+(?:cannot|can't|not|unable|inappropriate|unreliable|invalid)\b",
        text,
    ))
    pos_gen = bool(re.search(r"\b(?:can|able\s+to|valid(?:ly)?|support(?:s)?|appropriate\s+to)\s+(?:\w+\s+){0,2}(?:generaliz|extend)", text)) and not neg_gen
    gen_decision_ok = (pos_gen and not neg_gen) if can_gen else neg_gen
    gen_reason = bool(re.search(r"\brandom\s+samp|\brandomly\s+(?:select|chos)|\bnonresponse|\bvoluntary|\bvolunteer|\bnot\s+(?:a\s+)?random|\bstratified|\bcluster", text))
    if gen_decision_ok and gen_reason:
        gen_code, gen_fb = "E", "Correct generalization conclusion supported by the sampling method."
    elif gen_decision_ok:
        gen_code, gen_fb = "P", "Justify your generalization statement using random sampling (or lack thereof / nonresponse)."
    else:
        gen_code, gen_fb = "I", "State correctly whether results generalize to the population and justify with the sampling method."

    can_cause = bool(data.get("can_cause"))
    neg_cause = bool(re.search(
        r"\b(?:cannot|can't|not(?:\s+\w+){0,2}|no|unable\s+to|does\s+not\s+allow|insufficient\s+to)\s+(?:be\s+)?(?:establish|show|prove|conclude|claim|support)?\s*(?:\w+\s+){0,2}(?:caus|cause[- ]and[- ]effect)"
        r"|\bcause[- ]and[- ]effect\b(?:\s+\w+){0,3}\s+(?:cannot|can't|unable|insufficient|may\s+not|should\s+not|is\s+not|are\s+not)\b"
        r"|\bno\s+cause[- ]and[- ]effect\b",
        text,
    ))
    pos_cause = bool(re.search(r"\b(?:can|able\s+to|allow(?:s)?|establish(?:es)?|support(?:s)?)\s+(?:\w+\s+){0,2}(?:caus|cause[- ]and[- ]effect)", text)) and not neg_cause
    cause_decision_ok = (pos_cause and not neg_cause) if can_cause else neg_cause
    cause_reason = bool(re.search(r"\brandom\s+assign|\brandomly\s+assign|\bno\s+random\s+assign|\bobservational|\bconfound|\bexperiment", text))
    if cause_decision_ok and cause_reason:
        cause_code, cause_fb = "E", "Correct cause-and-effect conclusion tied to random assignment."
    elif cause_decision_ok:
        cause_code, cause_fb = "P", "Justify your causation conclusion using whether treatments were randomly assigned."
    else:
        cause_code, cause_fb = "I", "State correctly whether cause-and-effect can be established and justify with random assignment."

    sections = {
        "design": _frq_section_result("Study Type & Method", design_code, design_fb),
        "bias_control": _frq_section_result("Bias / Confounding & Control", bias_code, bias_fb),
        "generalization": _frq_section_result("Generalization to Population", gen_code, gen_fb),
        "causation": _frq_section_result("Cause-and-Effect Scope", cause_code, cause_fb),
    }
    pts_map = {"E": 1.0, "P": 0.5, "I": 0.0}
    score = round(sum(pts_map[s["score_code"]] for s in sections.values()) / 4.0, 4)
    score_code = "E" if score >= 0.875 else ("P" if score >= 0.5 else "I")
    return {
        "sections": sections,
        "score": score,
        "score_code": score_code,
        "score_label": _score_label(score_code),
        "passed": score >= 0.75,
        "exemplar": {"response": data.get("exemplar_text", "")},
    }


def _evaluate_probability_frq(payload: Dict[str, Any], data: Dict[str, Any]) -> Dict[str, Any]:
    raw_text = str(payload.get("response_text") or "")
    text = _clean(raw_text)
    if not text:
        raise ValueError("Enter a response before submitting.")

    p_a = float(data["p_a"])
    p_a_and_b = float(data["p_a_and_b"])
    p_a_given_b = float(data["p_a_given_b"])
    is_indep = bool(data["is_independent"])

    has_pa = _contains_prob_value(raw_text, p_a)
    has_joint = _contains_prob_value(raw_text, p_a_and_b)
    if has_pa and has_joint:
        mj_code, mj_fb = "E", "Both P(A) and P(A ∩ B) are correct."
    elif has_pa or has_joint:
        mj_code, mj_fb = "P", "One of P(A) or P(A ∩ B) is missing or inaccurate; check both numerators over the grand total."
    else:
        mj_code, mj_fb = "I", "Compute both P(A) = (row/col total) / N and P(A ∩ B) = cell count / N."

    has_cond = _contains_prob_value(raw_text, p_a_given_b)
    mentions_row_denom = str(data.get("row1_tot", "")) in raw_text or "/" in raw_text
    if has_cond:
        cond_code, cond_fb = "E", "Correct conditional probability P(A | B)."
    elif mentions_row_denom and re.search(r"p\s*\(\s*a\s*\|\s*b\s*\)|given", text):
        cond_code, cond_fb = "P", "Check the division for P(A | B) = P(A ∩ B) / P(B)."
    else:
        cond_code, cond_fb = "I", "Compute P(A | B) using only row B as the denominator."

    says_not_indep = bool(re.search(
        r"\b(?:not|no|neither|fail(?:s)?\s+to\s+be)\s+(?:\w+\s+)?independent\b|\bdependent\b|\bassociated\b|\brelated\b|\bnot\s+equal\b|!=|≠",
        text,
    ))
    says_indep = bool(re.search(r"\bindependent\b", text)) and not bool(re.search(
        r"\b(?:not|no|neither|fail(?:s)?\s+to\s+be)\s+(?:\w+\s+)?independent\b",
        text,
    ))
    indep_conclusion_ok = says_indep if is_indep else says_not_indep
    has_comparison = (has_cond and has_pa) or bool(
        re.search(r"p\s*\(\s*a\s*\|\s*b\s*\).{0,25}(?:=|!=|≠|not equal|different|equal|same).{0,25}p\s*\(\s*a\s*\)", text)
    ) or bool(
        re.search(r"p\s*\(\s*a\s*[∩&n]\s*b\s*\).{0,25}(?:=|!=|≠|not equal|equal).{0,25}p\s*\(\s*a\s*\)", text)
    )
    if indep_conclusion_ok and has_comparison:
        ind_code, ind_fb = "E", "Correct independence conclusion justified with a valid probability comparison."
    elif indep_conclusion_ok:
        ind_code, ind_fb = "P", "Explicitly compare P(A | B) with P(A) (or P(A ∩ B) with P(A)·P(B)) numerically."
    else:
        ind_code, ind_fb = "I", "State whether A and B are independent and justify by comparing P(A | B) and P(A)."

    has_ctx = any(_clean(kw) in text for kw in (data.get("context_keywords") or []))
    has_cond_lang = bool(re.search(r"\b(?:given|among|if|of\s+those|knowing|who)\b", text))
    if has_ctx and has_cond_lang and (has_cond or re.search(r"%|chance|probability|likely", text)):
        ctx_code, ctx_fb = "E", "Clear contextual interpretation of the conditional probability."
    elif has_ctx or has_cond_lang:
        ctx_code, ctx_fb = "P", "Interpret P(A | B) in context by conditioning on group B ('among ...')."
    else:
        ctx_code, ctx_fb = "I", "Interpret P(A | B) as a probability of event A among individuals in event B."

    sections = {
        "marginal_joint": _frq_section_result("Marginal & Joint Probability", mj_code, mj_fb),
        "conditional": _frq_section_result("Conditional Probability P(A | B)", cond_code, cond_fb),
        "independence": _frq_section_result("Independence Justification", ind_code, ind_fb),
        "context": _frq_section_result("Contextual Interpretation", ctx_code, ctx_fb),
    }
    pts_map = {"E": 1.0, "P": 0.5, "I": 0.0}
    score = round(sum(pts_map[s["score_code"]] for s in sections.values()) / 4.0, 4)
    score_code = "E" if score >= 0.875 else ("P" if score >= 0.5 else "I")
    return {
        "sections": sections,
        "score": score,
        "score_code": score_code,
        "score_label": _score_label(score_code),
        "passed": score >= 0.75,
        "exemplar": {"response": data.get("exemplar_text", "")},
    }


def _eda_graphs_exemplar(data: Dict[str, Any]) -> str:
    descriptions = []
    for group in data["groups"]:
        unusual = (
            f"an isolated outlier at {group['outliers'][0]:g} {data['unit']}"
            if group["outliers"] else "no outliers"
        )
        descriptions.append(
            f"{group['name']} {data['variable']} is {group['shape'].lower()} with {unusual}. "
            f"{group['name']} has a median of {group['median']:g} {data['unit']} "
            f"and an IQR of {group['iqr']:g} {data['unit']}."
        )
    if len(data["groups"]) == 2:
        first, second = data["groups"]
        for key, label in (("median", "median"), ("iqr", "IQR")):
            if first[key] == second[key]:
                descriptions.append(f"The groups have the same {label}.")
            else:
                higher = first if first[key] > second[key] else second
                descriptions.append(f"{higher['name']} has the higher {label}.")
    return " ".join(descriptions)


def _evaluate_eda_graphs_frq(payload: Dict[str, Any], data: Dict[str, Any]) -> Dict[str, Any]:
    groups = data["groups"]
    if not isinstance(groups, list) or len(groups) not in (1, 2):
        raise ValueError("EDA graph data must describe one or two groups.")
    text = _clean(payload.get("response_text", ""))
    names = [str(group["name"]).lower() for group in groups]
    sentences = re.split(r"(?<!\d)[.!?]|\.(?!\d)|\n", text)

    def segments(group_name: str) -> List[str]:
        result = []
        for sentence in sentences:
            occurrences = sorted(
                (match.start(), match.end(), name)
                for name in names
                for match in re.finditer(rf"\b{re.escape(name)}\b", sentence)
            )
            for index, (start, end, name) in enumerate(occurrences):
                if name == group_name:
                    stop = occurrences[index + 1][0] if index + 1 < len(occurrences) else len(sentence)
                    previous_end = occurrences[index - 1][1] if index else 0
                    prefix = sentence[max(previous_end, start - 40):start]
                    if not re.search(
                        r"\b(?:median|mean|average|iqr|interquartile range|range|sd|standard deviation)"
                        r"\s+(?:of|for)\s+(?:the\s+)?$", prefix,
                    ):
                        prefix = ""
                    result.append(prefix + sentence[start:stop])
        return result

    all_measure_markers = re.compile(
        r"\b(?:median|mean|average|iqr|interquartile range|range|sd|standard deviation)\b"
    )

    def mentions_measure(group: Dict[str, Any], measures: Tuple[Tuple[str, str], ...]) -> bool:
        for segment in segments(str(group["name"]).lower()):
            markers = list(all_measure_markers.finditer(segment))
            for key, marker in measures:
                for number in re.finditer(r"(?<![\w.])\d+(?:\.\d+)?(?![\w.])", segment):
                    if abs(float(number.group()) - float(group[key])) > 0.02 or not markers:
                        continue
                    nearest = min(markers, key=lambda match: abs(match.start() - number.start()))
                    if re.fullmatch(marker, nearest.group()) and abs(nearest.start() - number.start()) <= 45:
                        return True
        return False

    def comparison_is_consistent(measures: Tuple[Tuple[str, str], ...]) -> bool:
        if len(groups) == 1:
            return True
        if not re.search(
            r"\b(?:higher|lower|larger|smaller|greater|more|less|than|compared|versus|vs|whereas|while|respectively|same)\b",
            text,
        ):
            return False
        for index, group in enumerate(groups):
            other = groups[1 - index]
            for segment in segments(str(group["name"]).lower()):
                markers = list(all_measure_markers.finditer(segment))
                for comparison in re.finditer(r"\b(?:higher|larger|greater|more|lower|smaller|less|same)\b", segment):
                    if not markers:
                        continue
                    nearest = min(markers, key=lambda match: abs(match.start() - comparison.start()))
                    if abs(nearest.start() - comparison.start()) > 45:
                        continue
                    for key, marker in measures:
                        if not re.fullmatch(marker, nearest.group()):
                            continue
                        word = comparison.group()
                        if word in ("higher", "larger", "greater", "more") and group[key] <= other[key]:
                            return False
                        if word in ("lower", "smaller", "less") and group[key] >= other[key]:
                            return False
                        if word == "same" and group[key] != other[key]:
                            return False
        return True

    shape_checks = []
    unusual_checks = []
    for group in groups:
        group_segments = segments(str(group["name"]).lower())
        shape_pattern = {
            "Skewed right": r"\b(?:right[- ]skew(?:ed)?|skew(?:ed)? (?:to the )?right)\b",
            "Skewed left": r"\b(?:left[- ]skew(?:ed)?|skew(?:ed)? (?:to the )?left)\b",
            "Roughly symmetric": r"\b(?:roughly |approximately |fairly )?symmetric(?:al)?\b",
        }[group["shape"]]
        shape_checks.append(any(
            re.search(shape_pattern, segment)
            and not re.search(r"\b(?:not|isn't|is not)\s+(?:roughly |approximately )?" + shape_pattern, segment)
            for segment in group_segments
        ))
        if group["outliers"]:
            unusual_checks.append(any(
                re.search(r"\b(?:outlier|unusual|isolated|extreme)\b", segment)
                and not re.search(r"\b(?:no|without|no apparent)\s+(?:\w+\s+)?outliers?\b", segment)
                and any(_contains_number(segment, float(value)) for value in group["outliers"])
                for segment in group_segments
            ))
            unusual_checks.append(any(
                re.search(r"\b(?:gap|isolated|separated)\b", segment)
                for segment in group_segments
            ))
        else:
            unusual_checks.append(any(
                re.search(r"\b(?:no|without|no apparent)\s+(?:\w+\s+)?outliers?\b", segment)
                for segment in group_segments
            ))

    center_measures = (("median", r"median"), ("mean", r"(?:mean|average)"))
    spread_measures = (("iqr", r"(?:iqr|interquartile range)"),
                       ("range", r"range"), ("sd", r"(?:sd|standard deviation)"))
    center_checks = [mentions_measure(group, center_measures) for group in groups]
    spread_checks = [mentions_measure(group, spread_measures) for group in groups]
    units = bool(re.search(rf"\b{re.escape(str(data['unit']).lower())}\b", text))
    variable = _normalize_context_text(data["variable"]).split()
    context_checks = [
        all(re.search(rf"\b{re.escape(name)}\b", text) for name in names),
        all(re.search(rf"\b{re.escape(word)}s?\b", _normalize_context_text(text)) for word in variable),
        units,
    ]
    checks = {
        "shape": shape_checks + unusual_checks,
        "center": center_checks + [units, comparison_is_consistent(center_measures)],
        "spread": spread_checks + [comparison_is_consistent(spread_measures)],
        "context": context_checks,
    }
    feedback = {
        "shape": "Identify each group's shape and outliers, give any outlier value, and describe a visible gap or isolation.",
        "center": "Give the correct median or mean for each group with units and compare the groups when applicable.",
        "spread": "Give the correct IQR, range, or standard deviation for each group and compare them when applicable.",
        "context": "Name the variable, units, and each group in your interpretation.",
    }
    results = {}
    for key, parts in checks.items():
        if (key == "center" and not any(center_checks)) or (key == "spread" and not any(spread_checks)):
            code = "I"
        else:
            code = _grade(parts)
        results[key] = {
            "score_code": code, "score_label": _score_label(code),
            "feedback": "Complete." if code == "E" else feedback[key],
        }
    passed = all(item["score_code"] == "E" for item in results.values())
    attempt = max(1, int(payload.get("attempt", 1)))
    reveal = payload.get("retry_mode") == "one_shot" or passed or attempt >= 2
    return {
        "score_code": _grade([item["score_code"] == "E" for item in results.values()]),
        "passed": passed, "sections": results,
        "exemplar": {"response": _eda_graphs_exemplar(data)} if reveal else {},
        "model_conclusion": _eda_graphs_exemplar(data) if reveal else "",
    }


def _extended_do_results(
    kind: str,
    data: Dict[str, Any],
    do_text: str,
    legacy_values: Dict[str, Any],
) -> Dict[str, Optional[float]]:
    normalized = _normalize_do_text(do_text)
    if kind.endswith("_ci"):
        lower, upper = _parse_interval_bounds(normalized)
        return {
            "lower": lower if lower is not None else _parse_number(legacy_values.get("lower")),
            "upper": upper if upper is not None else _parse_number(legacy_values.get("upper")),
            "df": _extract_labeled_number(normalized, "df", r"l|u")
            if normalized else _parse_number(legacy_values.get("df")),
        }
    if kind.startswith("chi_"):
        statistic_label = r"\bchi2\b|chi\s*[- ]?square(?:d)?(?:\s+statistic)?|test\s+statistic"
    else:
        statistic_label = r"\bt\b|test\s+statistic"
    p_value_label = r"p\s*[- ]?\s*value|pval|\bp\b"
    other_result_label = r"df|chi2|t|z|p\s*[- ]?\s*value|pval|\bp\b"
    return {
        "stat": _extract_labeled_number(
            normalized, statistic_label, other_result_label
        ) if normalized else _parse_number(legacy_values.get("stat")),
        "p_value": _extract_labeled_number(
            normalized, p_value_label, r"df|chi2|t|z|alpha"
        ) if normalized else _parse_number(legacy_values.get("p_value")),
        "df": _extract_labeled_number(
            normalized, "df", r"chi2|t|z|p\s*[- ]?\s*value|pval|\bp\b"
        )
        if normalized else _parse_number(legacy_values.get("df")),
    }


def _has_number_near_marker(
    text: str,
    number: float,
    marker: str,
    tolerance: float = 0.06,
) -> bool:
    return _number_near_pattern(text, number, marker, tolerance=tolerance)


_INDEPENDENCE_MARKER = (
    r"(?:10\s*%|10\s*percent|0\.10?(?![\d])|10\s+times|ten\s+times|10\s*\*|\*\s*10\b|<=)"
)


def _ten_percent_ok(
    text: str,
    sample_sizes: List[float],
    population_sizes: List[float],
) -> bool:
    if not sample_sizes or len(sample_sizes) != len(population_sizes):
        return False
    if not re.search(_INDEPENDENCE_MARKER, text):
        return False
    return all(
        (
            _contains_number(text, sample_size)
            or _contains_number(text, sample_size * 10)
        )
        and (
            _contains_number(text, population_size)
            or _contains_number(text, population_size * 0.1)
        )
        for sample_size, population_size in zip(sample_sizes, population_sizes)
    )


def _evaluate_extended_frq(
    payload: Dict[str, Any],
    sections: Dict[str, Any],
    data: Dict[str, Any],
) -> Dict[str, Any]:
    kind = data["frq_kind"]
    response_text = payload.get("response_text")
    if isinstance(response_text, str):
        state = plan = do_text = conclude = _clean(response_text)
    else:
        state = _clean(sections.get("state_text", sections.get("state", "")))
        plan_value = sections.get("plan") if isinstance(sections.get("plan"), dict) else {}
        plan = _clean(plan_value.get("text", sections.get("plan_text", "")))
        do_text = _clean(sections.get("do_text", payload.get("do_text", "")))
        conclude = _clean(sections.get("conclude_text", sections.get("conclude", "")))
    plan_value = sections.get("plan") if isinstance(sections.get("plan"), dict) else {}
    if isinstance(response_text, str) and kind.endswith("_ci"):
        conclude = _ci_conclusion_slice(conclude)
    procedure = _clean(
        plan_value.get("procedure_name", sections.get("procedure_name", ""))
    )
    do_value = sections.get("do") if isinstance(sections.get("do"), dict) else {}
    combined_setup = f"{state}\n{plan}"
    normalized_plan = _normalize_plan_text(combined_setup)
    is_chi = kind.startswith("chi_")
    is_test = kind.endswith("_ht") or is_chi
    context_words = list(data.get("context_keywords") or _keywords(
        data.get("parameter_description", "")
    ))
    if is_chi:
        problem_value = payload.get("problem")
        problem_prompt = (
            problem_value.get("prompt", "")
            if isinstance(problem_value, dict) else ""
        )
        if isinstance(problem_prompt, str):
            for opener in ADVANCED_OPENERS:
                if problem_prompt.startswith(opener):
                    problem_prompt = problem_prompt[len(opener):].lstrip()
                    break
            problem_prompt = re.sub(
                r"\s+The (?:sampling frame contains|respective source populations contain) "
                r".*? eligible units\.",
                "",
                problem_prompt,
                flags=re.IGNORECASE,
            )
        context_words.extend(_keywords(problem_prompt))
        context_words.extend(_keywords(data.get("null_statement", "")))
        context_words.extend(_keywords(data.get("alternative_statement", "")))
        if kind in ("chi_gof", "chi_homogeneity"):
            context_words.extend(["category", "distribution"])
    context_ok = (
        _matches_context(combined_setup, context_words)
        or _semantic_context(state, data, context_words)
        or _semantic_context(plan, data, context_words)
    )

    if is_chi:
        hypothesis_source = (
            _clean_lines(response_text)
            if isinstance(response_text, str)
            else f"{_clean_lines(sections.get('state_text', sections.get('state', '')))}\n\n"
                 f"{_clean_lines(plan_value.get('text', sections.get('plan_text', '')))}"
        )
        null_text = _clean(_extract_hypothesis_text(
            hypothesis_source, _NULL_LABEL, _ALTERNATIVE_LABEL
        ))
        alternative_text = _clean(_extract_hypothesis_text(
            hypothesis_source, _ALTERNATIVE_LABEL
        ))
        if kind == "chi_gof":
            assignments = re.findall(
                rf"\bp(?:_[a-z0-9]+|[0-9]+)\s*=\s*({_NUMBER_PATTERN})",
                null_text,
            )
            listed_proportions = (
                "=" in null_text
                and sum(
                    _contains_number(null_text, float(value), 0.0005)
                    for value in (data.get("null_proportions") or [])
                ) >= 2
            )
            explicit_proportions = (
                sum(0 <= float(value) <= 1 for value in assignments) >= 2
                or listed_proportions
            )
            null_semantics = any(
                phrase in null_text
                for phrase in (
                    "match", "follow", "same as", "specified distribution",
                    "claimed distribution", "hypothesized distribution", "proportions are",
                )
            ) or bool(re.search(
                r"\bdistribution\b.{0,80}\b(?:is|are)\b",
                null_text,
            ))
            null_semantics = (
                explicit_proportions
                or (null_semantics and any(
                    term in null_text for term in ("proportion", "distribution")
                ))
            ) and not bool(re.search(
                r"\b(?:not|does not|doesn't)\s+(?:match|follow|conform)\b",
                null_text,
            ))
            alternative_semantics = any(
                phrase in alternative_text
                for phrase in (
                    "differ", "different", "at least one", "does not match",
                    "not match", "does not follow", "not follow",
                )
            )
        elif kind == "chi_independence":
            null_semantics = (
                "no association" in null_text
                or "no relationship" in null_text
                or "not associated" in null_text
                or ("independent" in null_text and "not independent" not in null_text)
            )
            alternative_semantics = (
                "not independent" in alternative_text
                or bool(re.search(r"\bdependent\b", alternative_text))
                or (
                    bool(re.search(r"\bassociated\b", alternative_text))
                    and "not associated" not in alternative_text
                )
                or (
                    "association" in alternative_text
                    and "no association" not in alternative_text
                )
                or (
                    "relationship" in alternative_text
                    and "no relationship" not in alternative_text
                )
            )
        else:
            null_semantics = (
                "same distribution" in null_text
                or "same across" in null_text
                or "distributions are the same" in null_text
                or "identical distribution" in null_text
            )
            alternative_semantics = (
                "differ" in alternative_text
                or "different" in alternative_text
                or "not the same" in alternative_text
                or "not identical" in alternative_text
            )
        state_code = _grade([
            bool(null_text) and null_semantics,
            bool(alternative_text) and alternative_semantics,
            context_ok,
        ])
        state_feedback = _feedback(
            state_code,
            "Both contextual hypotheses match the selected Chi-Square procedure.",
            "Revise the null/alternative statements or identify the variables and populations in context.",
            "State contextual null and alternative hypotheses for this Chi-Square procedure.",
        )
    else:
        parameter = _clean(data["parameter_symbol"])
        parameter_ok = context_ok and (
            _mentions_parameter(combined_setup, parameter)
            or get_semantic_rubric_scorer().analyze_parameter_attachment(
                state, parameter, data.get("parameter_description", "")
            )["passed"]
        )
        if kind.endswith("_ci"):
            confidence = float(data["conf_level"])
            confidence_ok = (
                _contains_number(combined_setup, confidence, 0.01)
                or _contains_number(combined_setup, confidence / 100, 0.0001)
            )
            state_code = _grade([parameter_ok, confidence_ok])
            state_feedback = _feedback(
                state_code,
                "The population parameter and confidence level are stated in context.",
                "Include the population parameter in context and the requested confidence level.",
                "Define the population parameter and state the confidence level.",
            )
        else:
            h0 = re.search(
                r"\bh0\b(.*?)(?=\bha\b|[;\n]|$)", combined_setup, re.DOTALL
            )
            ha = re.search(
                r"\bha\b(.*?)(?=\.\s+[a-z]|[;\n]|$)", combined_setup, re.DOTALL
            )
            null_value = float(data.get("null_value", 0))
            equality_ok = bool(
                h0
                and re.search(r"(?<![<>!])=(?!=)|\bis\b", h0.group(1))
                and _contains_number(h0.group(1), null_value, 0.0005)
            )
            direction = str(data["direction"])
            alternative_ok = bool(
                ha
                and _alternative_direction_ok(ha.group(1), direction)
                and _contains_number(ha.group(1), null_value, 0.0005)
            )
            state_code = _grade([parameter_ok, equality_ok, alternative_ok])
            state_feedback = _feedback(
                state_code,
                "The population parameter and both hypotheses are stated in context.",
                "Revise the population parameter or the null and alternative hypotheses.",
                "Define the population parameter and state both hypotheses.",
            )

    procedure_ok = _procedure_name_matches(
        procedure, combined_setup, data["procedure_name"], data.get("topic", "")
    )
    sample_sizes = [float(value) for value in data.get("sample_sizes", [])]
    population_sizes = data.get("population_sizes") or (
        [data["population_size"]] if data.get("population_size") is not None else []
    )
    population_sizes = [float(value) for value in population_sizes]
    random_ok = bool(
        re.search(r"\b(?:random|randomly|srs)\b", normalized_plan)
    ) and (
        "sample" in normalized_plan or "assignment" in normalized_plan
    )
    ten_percent_ok = _ten_percent_ok(
        normalized_plan, sample_sizes, population_sizes
    )

    if is_chi:
        expected_counts = [float(value) for value in data["expected_counts"]]
        minimum_expected = float(data["minimum_expected_count"])
        expected_marker = bool(
            re.search(r"(?:e[_ ]?min|minimum expected|expected counts?)", normalized_plan)
        )
        at_least_five = bool(
            re.search(r"(?:>=|at least)\s*5|at least five", normalized_plan)
        )
        minimum_present = _contains_number(normalized_plan, minimum_expected, 0.06)
        all_expected_present = all(
            _contains_number(normalized_plan, value, 0.06)
            for value in expected_counts
        )
        large_counts_ok = (
            expected_marker and at_least_five
            and (minimum_present or all_expected_present)
        )
        plan_code = _grade([
            procedure_ok, random_ok, ten_percent_ok, large_counts_ok
        ])
        plan_feedback = _feedback(
            plan_code,
            "The exact procedure, sampling design, 10% condition, and all expected-count checks are addressed.",
            "Add the exact procedure and numerical checks for randomization, independence, and all expected counts ≥ 5.",
            "Name the Chi-Square procedure and check randomization, the 10% condition, and expected counts ≥ 5.",
        )
    elif kind.startswith("matched_"):
        paired_design_ok = bool(
            re.search(r"\b(?:matched pairs?|paired differences?|same subjects|same units)\b", normalized_plan)
        )
        if sample_sizes and sample_sizes[0] >= 30:
            normality_ok = _contains_number(normalized_plan, sample_sizes[0]) and bool(
                re.search(r">=\s*30\b|\bclt\b|central limit|no strong skew|approximately normal", normalized_plan)
            )
        else:
            normality_ok = (
                ("no strong skew" in normalized_plan and "outlier" in normalized_plan)
                or ("approximately normal" in normalized_plan and "difference" in normalized_plan)
            )
        plan_code = _grade([
            procedure_ok, random_ok, paired_design_ok, ten_percent_ok, normality_ok
        ])
        plan_feedback = _feedback(
            plan_code,
            "The matched-pairs procedure and paired-difference conditions are supported.",
            "Add the exact matched-pairs procedure, paired/random design, 10% check, or difference normality/CLT evidence.",
            "Identify the matched-pairs design and check randomization, independence, and the distribution of differences.",
        )
        if plan_code != "E":
            gaps = [
                label for ok, label in (
                    (procedure_ok, "the exact procedure name"),
                    (random_ok, "Random sample/assignment"),
                    (paired_design_ok, "the matched-pairs design"),
                    (ten_percent_ok, "10% independence with n and N (e.g. n ≤ 0.10N)"),
                    (normality_ok, "Normality of the differences (n ≥ 30, or no strong skewness/outliers)"),
                ) if not ok
            ]
            if gaps:
                plan_feedback += " Missing or incomplete: " + "; ".join(gaps) + "."
    else:
        linear_ok = "linear" in normalized_plan or "no curved" in normalized_plan
        residual_normal_ok = (
            "residual" in normalized_plan
            and any(word in normalized_plan for word in ("normal", "normality"))
        )
        equal_variance_ok = (
            "equal variance" in normalized_plan
            or "constant spread" in normalized_plan
            or "roughly constant" in normalized_plan
        )
        independent_marker = (
            "independence" in normalized_plan or "independent" in normalized_plan
        )
        plan_code = _grade([
            procedure_ok, random_ok, independent_marker, ten_percent_ok,
            linear_ok, residual_normal_ok, equal_variance_ok,
        ])
        plan_feedback = _feedback(
            plan_code,
            "The slope procedure and all LINER conditions are addressed.",
            "Revise the slope procedure or check linearity, independence/10%, normal residuals, equal variance, and randomization.",
            "Name the slope procedure and address every LINER condition with the 10% check.",
        )

    raw_do_text = response_text if isinstance(response_text, str) else sections.get(
        "do_text", payload.get("do_text", "")
    )
    do_results = _extended_do_results(kind, data, str(raw_do_text or ""), do_value)
    do_checks = []
    if kind.endswith("_ci"):
        for key in ("lower", "upper"):
            actual = do_results[key]
            expected = float(data[f"ci_{key}"])
            do_checks.append(actual is not None and abs(actual - expected) <= 0.01)
    else:
        actual_stat = do_results["stat"]
        actual_p = do_results["p_value"]
        do_checks.extend([
            actual_stat is not None and abs(actual_stat - float(data["stat"])) <= 0.05,
            actual_p is not None and abs(actual_p - float(data["p_val"])) <= 0.005,
        ])
    actual_df = do_results["df"]
    do_checks.append(
        actual_df is not None and abs(actual_df - float(data["df"])) <= 0.02
    )
    do_code = _grade(do_checks)
    do_feedback = _feedback(
        do_code,
        "Your degrees of freedom and calculated results are within the accepted tolerances.",
        "Review the degrees of freedom, statistic/P-value, or interval bounds and rounding.",
        "Show the requested degrees of freedom and correct test results or interval bounds.",
    )

    if kind.endswith("_ci"):
        conclusion_lower, conclusion_upper = _parse_interval_bounds(conclude)
        bounds_match = (
            conclusion_lower is not None and conclusion_upper is not None
            and do_results["lower"] is not None and do_results["upper"] is not None
            and abs(conclusion_lower - do_results["lower"]) <= 0.01
            and abs(conclusion_upper - do_results["upper"]) <= 0.01
        )
        bounds_match = bounds_match or (
            conclusion_lower is not None and conclusion_upper is not None
            and abs(conclusion_lower - float(data["ci_lower"])) <= 0.01
            and abs(conclusion_upper - float(data["ci_upper"])) <= 0.01
        )
        confidence = float(data["conf_level"])
        confidence_ok = (
            _contains_number(conclude, confidence, 0.01)
            and bool(re.search(r"\bconfident\b|\bconfidence\b", conclude))
        )
        captures = _interprets_interval(conclude)
        attachment = get_semantic_rubric_scorer().analyze_parameter_attachment(
            conclude, data["parameter_symbol"], data.get("parameter_description", "")
        )
        true_parameter = attachment["passed"] and (
            _matches_context(conclude, context_words) or _semantic_context(conclude, data, context_words)
        )
        conclude_code = _grade([
            bounds_match, confidence_ok, captures, true_parameter
        ])
        conclude_feedback = _feedback(
            conclude_code,
            "The confidence interpretation matches the interval and population parameter.",
            "Revise the confidence level, bounds, or contextual interpretation.",
            "Interpret the interval with the correct bounds and true population parameter.",
        )
    else:
        entered_p = do_results["p_value"]
        alpha = float(data["alpha"])
        expected_reject = entered_p is not None and entered_p <= alpha
        null_reference = r"(?:h\s*[_-]?\s*0|ho|the\s+null|null)"
        says_reject = bool(
            re.search(rf"\breject(?:\s+{null_reference})?\b", conclude)
        )
        says_fail = bool(re.search(
            r"(?:fail(?:ed)?\s+to\s+reject|do\s+not\s+reject|don't\s+reject|cannot\s+reject|can't\s+reject)",
            conclude,
        ))
        decision_ok = (says_reject and not says_fail) if expected_reject else says_fail
        comparison_terms = (
            ("less than", "smaller than", "below", "<", "at most")
            if expected_reject
            else ("greater than", "larger than", "above", ">", "exceeds")
        )
        comparison_ok = (
            any(term in conclude for term in comparison_terms)
            and bool(re.search(r"\balpha\b", conclude))
            and bool(re.search(r"\b(?:p\s*[- ]?\s*value|pval|p)\b", conclude))
        )
        conclusion_p = _parse_conclusion_p_value(conclude)
        p_in_text = (
            entered_p is not None and conclusion_p is not None
            and abs(conclusion_p - entered_p) <= 0.01
        )
        alpha_in_text = _contains_number(conclude, alpha, 0.005)
        evidence_ok = get_semantic_rubric_scorer().analyze_conclusion_clauses(
            conclude, "reject" if expected_reject else "fail", ""
        )["evidence_ok"]
        if kind == "chi_independence":
            context_claim_ok = (
                "not independent" in conclude
                or bool(re.search(r"\bdependent\b", conclude))
                or (
                    bool(re.search(r"\bassociated\b", conclude))
                    and "not associated" not in conclude
                )
                or (
                    "association" in conclude
                    and "no association" not in conclude
                )
                or (
                    "relationship" in conclude
                    and "no relationship" not in conclude
                )
            )
        elif kind == "chi_homogeneity":
            context_claim_ok = any(
                word in conclude
                for word in (
                    "differ", "different", "not the same", "not identical",
                )
            )
        elif kind == "chi_gof":
            context_claim_ok = any(
                word in conclude
                for word in (
                    "differ", "different", "at least one", "not match",
                    "does not match", "not follow",
                )
            )
        else:
            context_claim_ok = get_semantic_rubric_scorer().analyze_conclusion_clauses(
                conclude, "", str(data["direction"])
            )["direction_ok"]
        context_conclude_ok = (
            (_matches_context(conclude, context_words) or _semantic_context(conclude, data, context_words))
            and context_claim_ok
        )
        fatal = (
            bool(re.search(r"\b(?:prove|proves|proved|proven)\b", conclude))
            or has_accept_null_misconception(conclude)
        )
        conclude_code = _grade([
            entered_p is not None, decision_ok, comparison_ok, evidence_ok,
            context_conclude_ok, alpha_in_text, p_in_text, not fatal,
        ])
        conclude_feedback = _feedback(
            conclude_code,
            "Your decision, P-value comparison, and conclusion are consistent and contextual.",
            "Revise the decision, comparison, evidence wording, or context to agree with your P-value and α.",
            "State a decision based on your P-value and α with an appropriate contextual conclusion.",
        )

    results = {
        "state": {"score_code": state_code, "score_label": _score_label(state_code), "feedback": state_feedback},
        "plan": {"score_code": plan_code, "score_label": _score_label(plan_code), "feedback": plan_feedback},
        "do": {"score_code": do_code, "score_label": _score_label(do_code), "feedback": do_feedback},
        "conclude": {"score_code": conclude_code, "score_label": _score_label(conclude_code), "feedback": conclude_feedback},
    }
    _rubric_diagnostics(
        results, data, combined_setup, conclude, do_results, data["parameter_symbol"], is_test
    )
    submitted_text = "\n".join((state, plan, do_text, conclude, procedure))
    _gate_partial_credit(
        results,
        _has_statistical_attempt(submitted_text, data, context_words)
        if is_test else _has_interval_attempt(submitted_text, context_words),
        submitted_text, is_test,
    )
    overall = _grade([item["score_code"] == "E" for item in results.values()])
    try:
        attempt = max(1, int(payload.get("attempt", 1)))
    except (TypeError, ValueError, OverflowError):
        attempt = 1
    reveal_exemplar = payload.get("retry_mode") == "one_shot" or all(
        item["score_code"] == "E" for item in results.values()
    ) or attempt >= 2
    exemplar = (
        _exemplar(data["topic"], data, data["procedure_name"])
        if reveal_exemplar else {}
    )
    return {
        "score_code": overall,
        "passed": all(item["score_code"] == "E" for item in results.values()),
        "sections": results,
        "exemplar": exemplar,
        "model_conclusion": exemplar.get("conclude", ""),
    }


def _ci_conclusion_slice(text: str) -> str:
    """Isolate the interval interpretation from a unified response so setup text cannot affect it."""
    starts = [
        match.start() for match in re.finditer(
            r"\bwe\s+are\b|\bi\s+am\b|\d+(?:\.\d+)?\s*%\s*confiden", text
        )
    ]
    return text[starts[-1]:] if starts else text


def _welch_two_sample_t_reference(topic: str, data: Dict[str, Any]) -> Optional[Dict[str, float]]:
    """Compute Welch-Satterthwaite df and matching P-value or CI bounds for 2-sample t problems."""
    if topic not in ("ht_mean_t_2samp", "ci_mean_t_2samp"):
        return None
    try:
        n1 = float(data["n1"])
        n2 = float(data["n2"])
        s1 = float(data["s1"])
        s2 = float(data["s2"])
    except (KeyError, TypeError, ValueError):
        return None
    if n1 <= 1 or n2 <= 1 or s1 < 0 or s2 < 0:
        return None
    v1 = (s1 ** 2) / n1
    v2 = (s2 ** 2) / n2
    denom = (v1 ** 2) / (n1 - 1.0) + (v2 ** 2) / (n2 - 1.0)
    if denom <= 0:
        return None
    df_welch = ((v1 + v2) ** 2) / denom
    if topic == "ht_mean_t_2samp":
        try:
            stat = float(data["stat"])
            direction = str(data.get("direction", "!="))
        except (KeyError, TypeError, ValueError):
            return None
        if direction == "<":
            p_welch = float(student_t.cdf(stat, df_welch))
        elif direction == ">":
            p_welch = float(student_t.sf(stat, df_welch))
        else:
            p_welch = float(2.0 * student_t.sf(abs(stat), df_welch))
        return {"df": df_welch, "p_val": p_welch}
    try:
        xbar1 = float(data["xbar1"])
        xbar2 = float(data["xbar2"])
        conf = float(data["conf_level"]) / 100.0
    except (KeyError, TypeError, ValueError):
        return None
    se = math.sqrt(v1 + v2)
    t_crit = float(student_t.ppf((1.0 + conf) / 2.0, df_welch))
    diff = xbar1 - xbar2
    return {
        "df": df_welch,
        "ci_lower": diff - t_crit * se,
        "ci_upper": diff + t_crit * se,
    }


def _two_sample_hypothesis_matches(clause: str, topic: str, operator_kind: str) -> bool:
    """Return True if clause expresses μ1 = μ2 (or p1 = p2) with the given operator ('=', '<', '>', '!=')."""
    if topic == "ht_mean_t_2samp":
        sym1, sym2 = r"mu\s*_?\s*1", r"mu\s*_?\s*2"
    elif topic == "ht_prop_z_2samp":
        sym1, sym2 = r"p\s*_?\s*1", r"p\s*_?\s*2"
    else:
        return False
    op_map = {
        "=": r"(?<![<>!])=(?!=)|\bis\s+equal\s+to\b|\bequals\b",
        "<": r"(?<![<>=!])<(?![=])|\bless\s+than\b|\blower\s+than\b",
        ">": r"(?<![<>=!])>(?![=])|\bgreater\s+than\b|\bhigher\s+than\b",
        "!=": r"!=|\bnot\s+equal(?:\s+to)?\b|\bdiffers?\s+from\b|\bdifferent\s+from\b",
    }
    op_pat = op_map.get(operator_kind)
    if not op_pat:
        return False
    return bool(re.search(rf"\b{sym1}\s*(?:{op_pat})\s*{sym2}\b", clause))


def evaluate_full_frq(payload: Dict[str, Any], use_ai_grading: bool = False) -> Dict[str, Any]:
    del use_ai_grading
    problem = payload.get("problem") if isinstance(payload.get("problem"), dict) else {}
    data = problem.get("data") if isinstance(problem.get("data"), dict) else payload.get("data", {})
    if not isinstance(data, dict):
        data = {}
    topic = data.get("topic") or payload.get("topic")
    if topic == "eda_graphs" and data.get("frq_kind") == "eda_graphs":
        return _evaluate_eda_graphs_frq(payload, data)
    if topic == "study_design_frq" and data.get("frq_kind") == "study_design_frq":
        return _evaluate_study_design_frq(payload, data)
    if topic == "probability_frq" and data.get("frq_kind") == "probability_frq":
        return _evaluate_probability_frq(payload, data)
    if topic not in PARAMETER_SYMBOLS:
        raise ValueError("A supported FRQ problem payload is required.")
    sections = payload.get("sections") if isinstance(payload.get("sections"), dict) else payload
    if data.get("frq_kind"):
        return _evaluate_extended_frq(payload, sections, data)
    response_text = payload.get("response_text")
    has_unified_response = isinstance(response_text, str)
    if has_unified_response:
        state = plan = do_text = conclude = _clean(response_text)
        setup_lines = _clean_lines(response_text)
    else:
        raw_state = sections.get("state_text", sections.get("state", ""))
        plan_value = sections.get("plan") if isinstance(sections.get("plan"), dict) else {}
        raw_plan = plan_value.get("text", sections.get("plan_text", ""))
        state = _clean(raw_state)
        plan = _clean(raw_plan)
        do_text = _clean(sections.get("do_text", payload.get("do_text", "")))
        conclude = _clean(sections.get("conclude_text", sections.get("conclude", "")))
        setup_lines = f"{_clean_lines(raw_state)}\n{_clean_lines(raw_plan)}"

    if has_unified_response and not topic.startswith("ht_"):
        conclude = _ci_conclusion_slice(conclude)

    plan_value = sections.get("plan") if isinstance(sections.get("plan"), dict) else {}
    procedure = _clean(
        plan_value.get("procedure_name", sections.get("procedure_name", ""))
    )
    do_value = sections.get("do") if isinstance(sections.get("do"), dict) else {}
    combined_setup_text = f"{state}\n{plan}"
    parameter = _clean(PARAMETER_SYMBOLS[topic])
    context_words = data.get("context_keywords") or _keywords(data.get("parameter_description", ""))
    context_ok = (
        (any(_clean(word) in combined_setup_text for word in context_words)
         or _semantic_context(state, data, context_words)
         or _semantic_context(plan, data, context_words))
        and (
            _mentions_parameter(combined_setup_text, parameter)
            or get_semantic_rubric_scorer().analyze_parameter_attachment(
                state, parameter, data.get("parameter_description", "")
            )["passed"]
        )
    )
    if topic.startswith("ht_"):
        null_lbl = r"\b(?:h\s*_?\s*0|ho)\b"
        alt_lbl = r"\b(?:h\s*_?\s*a|h\s*_?\s*1)\b"
        h0 = re.search(
            rf"{null_lbl}(.*?)(?={alt_lbl}|[;\n]|$)", setup_lines, re.DOTALL
        )
        ha = re.search(
            rf"{alt_lbl}(.*?)(?=\.\s+[a-z]|[;\n]|$)", setup_lines, re.DOTALL
        )
        expected_null = float(data.get("null_value", data.get("p0", data.get("mu0", 0))))
        equality_ok = bool(
            h0
            and (
                (
                    re.search(r"(?<![<>!])=(?!=)|\bis\b", h0.group(1))
                    and _contains_number(h0.group(1), expected_null, 0.0005)
                )
                or (
                    abs(expected_null) < 1e-9
                    and _two_sample_hypothesis_matches(h0.group(1), topic, "=")
                )
            )
        )
        direction = str(data.get("direction", ""))
        alt_ok = bool(
            ha
            and (
                (
                    _alternative_direction_ok(ha.group(1), direction)
                    and _contains_number(ha.group(1), expected_null, 0.0005)
                )
                or (
                    abs(expected_null) < 1e-9
                    and _two_sample_hypothesis_matches(ha.group(1), topic, direction)
                )
            )
        )
        state_code = _grade([context_ok, equality_ok, alt_ok])
        state_feedback = _feedback(state_code, "Parameter and hypotheses are stated in context.",
                                   "Define the population parameter in context and check both hypotheses.",
                                   "State the population parameter and the null and alternative hypotheses.")
    else:
        confidence = float(data["conf_level"])
        confidence_ok = (
            _contains_number(combined_setup_text, confidence, 0.01)
            or _contains_number(combined_setup_text, confidence / 100, 0.0001)
        )
        state_code = _grade([context_ok, confidence_ok])
        state_feedback = _feedback(state_code, "Parameter and confidence level are stated in context.",
                                   "Include the population parameter and the requested confidence level.",
                                   "Define the population parameter in context and state the confidence level.")

    normalized_plan = _normalize_plan_text(combined_setup_text)
    procedure_ok = _procedure_name_matches(
        procedure, combined_setup_text, data["procedure_name"], topic
    )
    sample_sizes = data.get("sample_sizes") or [
        value for value in (data.get("n"), data.get("n1"), data.get("n2"))
        if value is not None
    ]
    context_in_response = any(
        _clean(word) in normalized_plan for word in context_words
    ) or _semantic_context(normalized_plan, data, context_words)
    random_marker = r"\b(?:random|randomly|srs)\b"
    random_evidence = context_in_response or any(
        _contains_number(normalized_plan, float(size))
        or _contains_number(normalized_plan, float(size) * 10)
        for size in sample_sizes
    )
    random_ok = bool(re.search(random_marker, normalized_plan)) and random_evidence
    independence_marker = _INDEPENDENCE_MARKER
    independence_ok = bool(sample_sizes) and all(
        _number_near_pattern(normalized_plan, float(size), independence_marker, window=60)
        or _number_near_pattern(normalized_plan, float(size) * 10, independence_marker, window=60)
        for size in sample_sizes
    )
    if topic == "ci_mean_t" and data.get("population_size") is None:
        reasonable_assumption = bool(re.search(
            r"\b(?:safe|reasonable)\s+to\s+assume\b", normalized_plan
        ))
        population_lower_bound = bool(sample_sizes) and all(
            _number_near_pattern(
                normalized_plan, float(size) * 10, r"\bat least\b", window=40
            )
            for size in sample_sizes
        )
        population_assumption_evidence = (
            reasonable_assumption or population_lower_bound
        ) and all(
            _contains_number(normalized_plan, float(size))
            and _contains_number(normalized_plan, float(size) * 10)
            for size in sample_sizes
        )
        independence_ok = independence_ok or population_assumption_evidence
    expected_numbers = _condition_numbers(topic, data)
    sample_numbers_ok = bool(sample_sizes) and all(
        _contains_number(normalized_plan, float(size))
        or _contains_number(normalized_plan, float(size) * 10)
        for size in sample_sizes
    )
    if "prop" in topic:
        count_numbers = expected_numbers[len(sample_sizes) * 2:]
        count_marker = r"(?:large counts?|at least\s+10|(?:>=|>)\s*10)"
        counts_ok = bool(count_numbers) and all(
            _contains_number(normalized_plan, number, 1.5)
            and _number_near_pattern(
                normalized_plan, number, count_marker, tolerance=1.5
            )
            for number in count_numbers
        )
        numeric_conditions_ok = sample_numbers_ok and bool(count_numbers) and all(
            _contains_number(normalized_plan, number, 1.5)
            for number in count_numbers
        )
        model_ok = counts_ok
    else:
        numeric_conditions_ok = sample_numbers_ok
        large_sample = bool(sample_sizes) and all(float(size) >= 30 for size in sample_sizes)
        model_ok = any(
            word in normalized_plan
            for word in ("normal", "clt", "central limit", "approximately bell")
        ) or bool(re.search(r"no (?:strong )?(?:skew\w*|outliers?)", normalized_plan)) or (
            large_sample and bool(re.search(r"\bn\d?\s*>=\s*30\b|>=\s*30\b", normalized_plan))
        )
    checks_claimed = random_ok and independence_ok and model_ok
    plan_code = _grade([procedure_ok, checks_claimed, numeric_conditions_ok])
    plan_feedback = _feedback(plan_code, "Procedure and conditions are identified with numerical checks.",
                              "Correct procedure; add the problem's numerical evidence to each condition check.",
                              "Name the exact procedure and address randomization, independence, and the model condition.")
    if plan_code == "P" and not procedure_ok:
        plan_feedback = "Revise the procedure name or conditions;"
    if plan_code != "E":
        model_name = "Large Counts (success/failure counts ≥ 10)" if "prop" in topic else "Normality (CLT n ≥ 30, or no strong skewness/outliers)"
        gaps = [
            label for ok, label in (
                (procedure_ok, "the exact procedure name"),
                (random_ok, "Random sample/assignment"),
                (independence_ok, "10% independence with the sample sizes (e.g. n ≤ 0.10N or 10n ≤ N)"),
                (model_ok, model_name),
                (numeric_conditions_ok, "the problem's numbers in each check"),
            ) if not ok
        ]
        if gaps:
            plan_feedback += " Missing or incomplete: " + "; ".join(gaps) + "."

    raw_do_text = response_text if has_unified_response else sections.get(
        "do_text", payload.get("do_text", "")
    )
    do_results = _parse_do_results(topic, data, str(raw_do_text or ""), do_value)
    welch_ref = _welch_two_sample_t_reference(topic, data)
    uses_welch_df = bool(
        welch_ref is not None
        and do_results["df"] is not None
        and abs(do_results["df"] - welch_ref["df"]) <= max(0.5, 0.02 * welch_ref["df"])
    )
    do_checks: List[bool] = []
    if topic.startswith("ht_"):
        stat_actual = do_results["stat"]
        do_checks.append(stat_actual is not None and abs(stat_actual - float(data["stat"])) <= 0.005)
        p_actual = do_results["p_value"]
        p_ok = p_actual is not None and abs(p_actual - float(data["p_val"])) <= 0.002
        if not p_ok and p_actual is not None and welch_ref is not None:
            if uses_welch_df or do_results["df"] is None:
                p_ok = abs(p_actual - welch_ref["p_val"]) <= 0.002
        do_checks.append(p_ok)
    else:
        lower_actual, upper_actual = do_results["lower"], do_results["upper"]
        lower_ok = lower_actual is not None and abs(lower_actual - float(data["ci_lower"])) <= 0.005
        upper_ok = upper_actual is not None and abs(upper_actual - float(data["ci_upper"])) <= 0.005
        if (not (lower_ok and upper_ok)) and welch_ref is not None and (uses_welch_df or do_results["df"] is None):
            if (
                lower_actual is not None and upper_actual is not None
                and abs(lower_actual - welch_ref["ci_lower"]) <= 0.005
                and abs(upper_actual - welch_ref["ci_upper"]) <= 0.005
            ):
                lower_ok = upper_ok = True
        do_checks.extend([lower_ok, upper_ok])
    if data.get("df") is not None and do_results["df"] is not None:
        df_ok = abs(do_results["df"] - float(data["df"])) <= 0.02 or uses_welch_df
        do_checks.append(df_ok)
    do_code = _grade(do_checks)
    do_feedback = _feedback(do_code, "Your calculations are within the accepted tolerances.",
                            "Review your final results and rounding, then check the formula setup.",
                            "Show your work and include the requested final statistic and probability or interval bounds.")

    if topic.startswith("ht_"):
        entered_p = do_results["p_value"]
        alpha = float(data["alpha"])
        expected_reject = entered_p <= alpha if entered_p is not None else False
        says_reject = bool(re.search(r"\breject(?:\s+h0|\s+the\s+null|\s+null)?\b", conclude))
        says_fail = bool(re.search(r"(?:fail(?:ed)?\s+to\s+reject|do\s+not\s+reject|don't\s+reject|cannot\s+reject|can't\s+reject)", conclude))
        decision_ok = (says_reject and not says_fail) if expected_reject else says_fail
        comparison_term = any(term in conclude for term in (
            ("less than", "smaller than", "below", "<", "at most") if expected_reject
            else ("greater than", "larger than", "above", ">", "exceeds")
        ))
        comparison_ok = comparison_term and ("alpha" in conclude) and any(
            term in conclude for term in ("p-value", "pvalue", "p value")
        )
        alpha_in_text = _contains_number(conclude, alpha, 0.005)
        conclusion_p = _parse_conclusion_p_value(conclude)
        p_in_text = (
            entered_p is not None and conclusion_p is not None
            and abs(conclusion_p - entered_p) <= 0.01
        )
        evidence_ok = get_semantic_rubric_scorer().analyze_conclusion_clauses(
            conclude, "reject" if expected_reject else "fail", ""
        )["evidence_ok"]
        direction = str(data["direction"])
        direction_ok = any(term in conclude for term in {
            "<": ("less than", "lower than", "below"),
            ">": ("greater than", "higher than", "above"),
            "!=": ("different", "differs", "not equal"),
        }[direction])
        semantic_direction = get_semantic_rubric_scorer().analyze_conclusion_clauses(
            conclude, "", direction
        )["direction_ok"]
        context_conclude_ok = (
            any(_clean(word) in conclude for word in context_words)
            or _semantic_context(conclude, data, context_words)
        ) and (direction_ok or semantic_direction)
        fatal = (
            bool(re.search(r"\b(?:prove|proves|proved|proven)\b", conclude))
            or has_accept_null_misconception(conclude)
        )
        conclude_checks = [entered_p is not None, decision_ok, comparison_ok, evidence_ok,
                           context_conclude_ok, alpha_in_text, p_in_text, not fatal]
        conclude_code = _grade(conclude_checks)
        conclude_feedback = _feedback(conclude_code, "Decision, comparison, evidence, and context are consistent with your work.",
                                      "Revise the decision, comparison, evidence wording, or context to agree with your entered P-value.",
                                      "State a decision based on your entered P-value and α, with evidence phrased in context.")
    else:
        entered_lower, entered_upper = do_results["lower"], do_results["upper"]
        conclusion_lower, conclusion_upper = _parse_interval_bounds(conclude)
        confidence = float(data["conf_level"])
        bounds_match = (
            entered_lower is not None and entered_upper is not None
            and conclusion_lower is not None and conclusion_upper is not None
            and abs(conclusion_lower - entered_lower) <= 0.01
            and abs(conclusion_upper - entered_upper) <= 0.01
        )
        bounds_match = bounds_match or (
            conclusion_lower is not None and conclusion_upper is not None
            and abs(conclusion_lower - float(data["ci_lower"])) <= 0.01
            and abs(conclusion_upper - float(data["ci_upper"])) <= 0.01
        )
        confidence_ok = _contains_number(conclude, confidence, 0.01)
        confidence_word_ok = bool(re.search(r"\bconfident\b|\bconfidence\b", conclude))
        captures = _interprets_interval(conclude)
        attachment = get_semantic_rubric_scorer().analyze_parameter_attachment(
            conclude, parameter, data.get("parameter_description", "")
        )
        true_parameter = attachment["passed"] and (
            any(_clean(word) in conclude for word in context_words)
            or _semantic_context(conclude, data, context_words)
        )
        sample_statistic_claim = bool(
            re.search(
                r"\b(?:captures?|contains?|includes?)\b.{0,50}"
                r"\b(?:sample\s+(?:proportion|mean)|phat|xbar)\b",
                conclude,
            )
            or re.search(
                r"\b(?:sample\s+(?:proportion|mean)|phat|xbar)\b.{0,50}"
                r"\b(?:is|falls|lies)\b.{0,30}\b(?:in|inside|within)\b.{0,20}\binterval\b",
                conclude,
            )
        )
        probability_misconception = bool(
            re.search(r"\b(?:probability|chance)\b", conclude)
            and "interval" in conclude
            and (
                re.search(r"\b(?:captures?|contains?|includes?)\b", conclude)
                or re.search(
                    r"\b(?:true|population|parameter|p|mu|phat|xbar)\b.{0,50}"
                    r"\b(?:is|lies|falls)\s+(?:in|inside|within)\b",
                    conclude,
                )
            )
        )
        conclude_code = _grade(
            [bounds_match, confidence_ok, confidence_word_ok, captures, true_parameter]
        )
        if sample_statistic_claim or probability_misconception:
            conclude_code = "P"
        if sample_statistic_claim:
            conclude_feedback = (
                "Confidence intervals estimate the population parameter, not the sample statistic."
            )
        elif probability_misconception:
            conclude_feedback = (
                "Use confidence language: a confidence interval does not give the probability "
                "that the fixed population parameter is in this interval."
            )
        else:
            conclude_feedback = _feedback(
                conclude_code,
                "Your interpretation matches the interval and parameter context.",
                "Revise the confidence wording, carried-through bounds, or contextual interpretation.",
                "Interpret the interval using your entered bounds and the true population parameter.",
            )

    results = {
        "state": {"score_code": state_code, "score_label": _score_label(state_code), "feedback": state_feedback},
        "plan": {"score_code": plan_code, "score_label": _score_label(plan_code), "feedback": plan_feedback},
        "do": {"score_code": do_code, "score_label": _score_label(do_code), "feedback": do_feedback},
        "conclude": {"score_code": conclude_code, "score_label": _score_label(conclude_code), "feedback": conclude_feedback},
    }
    _rubric_diagnostics(
        results, data, combined_setup_text, conclude, do_results, parameter, topic.startswith("ht_")
    )
    submitted_text = "\n".join((state, plan, do_text, conclude, procedure))
    is_test = topic.startswith("ht_")
    _gate_partial_credit(
        results,
        _has_statistical_attempt(submitted_text, data, context_words)
        if is_test else _has_interval_attempt(submitted_text, context_words),
        submitted_text, is_test,
    )
    overall = _grade([item["score_code"] == "E" for item in results.values()])
    try:
        attempt = max(1, int(payload.get("attempt", 1)))
    except (TypeError, ValueError, OverflowError):
        attempt = 1
    reveal_exemplar = payload.get("retry_mode") == "one_shot" or all(
        item["score_code"] == "E" for item in results.values()
    ) or attempt >= 2
    exemplar = _exemplar(topic, data, data["procedure_name"]) if reveal_exemplar else {}
    return {
        "score_code": overall,
        "passed": all(item["score_code"] == "E" for item in results.values()),
        "sections": results,
        "exemplar": exemplar,
        "model_conclusion": exemplar.get("conclude", ""),
    }
