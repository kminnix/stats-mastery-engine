from .seeded_rng import enter_prompt_phase, make_module_rng
random = make_module_rng()
import re
from decimal import Decimal
from typing import Any, Dict


_MEAN_TYPES = {
    "mean_t", "mean_t_2samp", "matched_pairs_t",
    "ht_mean_t", "ht_mean_t_2samp", "ht_matched_pairs_t",
}
_SMALL_NUMBERS = {
    1: "one", 2: "two", 3: "three", 4: "four", 5: "five",
    6: "six", 7: "seven", 8: "eight", 9: "nine", 10: "ten",
    11: "eleven", 12: "twelve", 13: "thirteen", 14: "fourteen",
    15: "fifteen", 16: "sixteen", 17: "seventeen",
    18: "eighteen", 19: "nineteen",
}
ADVANCED_OPENERS = (
    "A prior-quarter pilot recorded 18 observations from a separate group.",
    "A regional benchmark covered 24 districts, rather than the sample described here.",
    "An earlier survey wave drew 31 responses from a separate group.",
    "A planning estimate was prepared before data collection and refers to a broader population.",
    "A nearby site reported measurements under a different protocol.",
    "A regional planning file includes figures from a separate collection period.",
    "An earlier protocol review summarized results from another study.",
)


def _scrub_explicit_measurement_labels(prompt: str, scrub_x_counts: bool = True) -> str:
    number = r"[-+]?(?:(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?|\.\d+)"
    open_math, close_math = r"(?:\\\(\s*)?", r"(?:\s*\\\))?"

    def significance(match: re.Match) -> str:
        percent = format((Decimal(match.group("value").replace(",", "")) * 100).normalize(), "f")
        prefix = match.group("at")
        if prefix:
            return f"{prefix}the {percent}% significance level"
        if re.search(r"\bsignificance level\s+(?:is|of)\s*$", prompt[:match.start()], re.IGNORECASE):
            return f"{percent}%"
        return f"a {percent}% significance level"

    prompt = re.sub(
        rf"(?P<at>\b[Aa]t\s+)?{open_math}(?:\\alpha|α)\s*=\s*"
        rf"(?P<value>{number}){close_math}",
        significance,
        prompt,
    )

    group_stats = re.compile(
        rf"\\\(\s*n_([12])\s*=\s*(?P<n>{number})\s*,\s*"
        rf"\\bar\{{x\}}_\1\s*=\s*(?P<mean>{number})\s*,\s*"
        rf"s_\1(?P<variance>\^2)?\s*=\s*(?P<spread>{number})\s*\\\)"
    )
    prompt = group_stats.sub(
        lambda match: (
            f"a sample of {match.group('n')} observations with a mean of "
            f"{match.group('mean')} and a sample "
            f"{'variance' if match.group('variance') else 'standard deviation'} "
            f"of {match.group('spread')}"
        ),
        prompt,
    )
    prompt = re.sub(
        r"\bIndependent ((?:random |convenience |self-selected )?samples) have a sample of",
        r"Independent \1 include a sample of",
        prompt,
    )

    pair_pattern = re.compile(
        rf"(?<![A-Za-z0-9_]){open_math}x(?:\s*_\s*(?:\{{\s*[12]\s*\}}|[12])|[₁₂])"
        rf"\s*=\s*(?P<x>{number}){close_math}\s+of\s+"
        rf"{open_math}n(?:\s*_\s*(?:\{{\s*[12]\s*\}}|[12])|[₁₂])\s*=\s*"
        rf"(?P<n>{number}){close_math}"
    )
    prompt = pair_pattern.sub(
        lambda match: f"{match.group('x')} out of {match.group('n')}", prompt
    )

    mean_pattern = re.compile(
        rf"(?<![A-Za-z0-9_]){open_math}"
        rf"(?:\\bar\s*\{{\s*[xyd]\s*\}}|[xyd]̄|[xyd]bar)"
        rf"(?P<sub>(?:\s*_\s*(?:\{{\s*(?:[12]|d|x|y)\s*\}}|[12dxy]"
        rf"|\{{\s*\\text\s*\{{\s*diff\s*\}}\s*\}})|[₁₂]))?"
        rf"\s*=\s*(?P<value>{number}){close_math}"
    )

    def replace_mean(match: re.Match) -> str:
        prefix = re.sub(r"<[^>]*>", "", prompt[:match.start()])[-120:].lower()
        value = match.group("value")
        if re.search(r"(?:mean|average)\b[^.;]{0,100}\b(?:of|is|was)\s*$", prefix):
            return value
        if re.search(r"(?:mean|average)\s*$", prefix):
            return f"of {value}"
        return f"a sample mean of {value}"

    prompt = mean_pattern.sub(replace_mean, prompt)

    standard_deviation_pattern = re.compile(
        rf"(?<![A-Za-z0-9_]){open_math}s"
        rf"(?:\s*_\s*(?:\{{\s*(?:[12]|d|x|y)\s*\}}|[12dxy])|[₁₂])?"
        rf"(?P<variance>\s*\^2)?\s*=\s*(?P<value>{number}){close_math}"
    )

    def replace_standard_deviation(match: re.Match) -> str:
        prefix = re.sub(r"<[^>]*>", "", prompt[:match.start()])[-60:].lower()
        value = match.group("value")
        if match.group("variance"):
            if re.search(r"variance\s+(?:of|is)\s*$", prefix):
                return value
            if re.search(r"variance\s*$", prefix):
                return f"of {value}"
            return f"a sample variance of {value}"
        if re.search(r"(?:standard deviation|sd)\s+(?:of|is)\s*$", prefix):
            return value
        if re.search(r"(?:standard deviation|sd)\s*$", prefix):
            return f"of {value}"
        return f"a sample standard deviation of {value}"

    prompt = standard_deviation_pattern.sub(replace_standard_deviation, prompt)

    population_size_pattern = re.compile(
        rf"(?<![A-Za-z0-9_]){open_math}N\s*=\s*"
        r"(?P<value>\d+(?:,\d{3})*(?:\.\d+)?)(?:\s*\\\))?"
    )

    def replace_population_size(match: re.Match) -> str:
        value = Decimal(match.group("value").replace(",", ""))
        if value == value.to_integral_value():
            return f"{int(value):,}"
        return str(value)

    prompt = population_size_pattern.sub(replace_population_size, prompt)

    population_mean_pattern = re.compile(
        rf"(?<![A-Za-z0-9_]){open_math}(?:\\mu|μ|mu)\s*=\s*"
        rf"(?P<value>{number}){close_math}",
        flags=re.IGNORECASE,
    )
    prompt = population_mean_pattern.sub(lambda match: match.group("value"), prompt)

    null_value_pattern = re.compile(
        rf"(?<![A-Za-z0-9_:]){open_math}"
        rf"(?P<symbol>p(?:_{{?0}}?|₀)|(?:\\mu|μ|mu)(?:_{{?0}}?|₀))"
        rf"\s*=\s*(?P<value>{number}){close_math}"
    )

    def replace_null_value(match: re.Match) -> str:
        quantity = "proportion" if match.group("symbol").startswith("p") else "mean"
        prefix = prompt[:match.start()]
        if re.search(rf"\b{quantity}\b[^.;]{{0,100}}\b(?:is|of)\s*$", prefix, re.IGNORECASE):
            return match.group("value")
        return f"the hypothesized population {quantity} of {match.group('value')}"

    prompt = null_value_pattern.sub(replace_null_value, prompt)
    prompt = re.sub(
        rf"(?P<prefix>\bproportion\b[^.;]*?\bis\s+){open_math}p\s*=\s*"
        rf"(?P<value>{number}){close_math}",
        lambda match: match.group("prefix") + match.group("value"),
        prompt,
        flags=re.IGNORECASE,
    )
    prompt = re.sub(
        rf"(?<![A-Za-z0-9_:]){open_math}r\s*=\s*(?P<value>{number}){close_math}",
        lambda match: f"a correlation of {match.group('value')}",
        prompt,
    )

    if scrub_x_counts:
        count_pattern = re.compile(
            rf"(?<![A-Za-z0-9_]){open_math}"
            rf"(?:n|x)(?:\s*_\s*(?:\{{\s*[12]\s*\}}|[12])|[₁₂])?"
            rf"\s*=\s*(?P<value>{number}){close_math}"
        )
        prompt = count_pattern.sub(lambda match: match.group("value"), prompt)
    else:
        sample_size_pattern = re.compile(
            rf"(?<![A-Za-z0-9_]){open_math}"
            rf"n(?:\s*_\s*(?:\{{\s*[12]\s*\}}|[12])|[₁₂])?"
            rf"\s*=\s*(?P<value>{number}){close_math}"
        )
        prompt = sample_size_pattern.sub(lambda match: match.group("value"), prompt)
        prompt = re.sub(
            rf"(?<![A-Za-z0-9_]){open_math}x\s*=\s*(?P<value>{number}){close_math}",
            lambda match: f"a predictor value of {match.group('value')}",
            prompt,
        )

    prompt = re.sub(
        r"\b(first sample|second)\s+has\s+(\d+)(?=,)",
        r"\1 has \2 observations",
        prompt,
    )
    prompt = re.sub(
        r"(For \d+ pairs), a sample mean of ([^,]+) and a sample variance of",
        r"\1, the mean difference is \2 and the sample variance is",
        prompt,
    )

    return prompt


VALID_READING_DIFFICULTIES = ("standard", "advanced", "challenge")

CHALLENGE_OPENERS = (
    "A prior-quarter pilot recorded 18 observations from a separate group (mean 52.4).",
    "A regional benchmark covered 24 districts with a baseline rate of 41%, separate from the study below.",
    "An earlier survey wave drew 31 responses from a different cohort before the policy changed.",
    "A planning report from last year listed a target index of 15.0 for a broader population.",
    "A nearby site reported 28 measurements under a different protocol.",
    "A regional planning file includes summary figures from a separate 2023 collection period.",
)


def normalize_reading_difficulty(value: Any) -> str:
    if value in VALID_READING_DIFFICULTIES:
        return str(value)
    return "standard"


def generate_raw_sample(
    target_mean: float,
    target_sd: float,
    n: int,
    decimals: int = 1,
    min_value: float | None = None,
) -> tuple[list[float], float, float]:
    """Generates a clean rounded raw mini-dataset and returns (values, exact_xbar, exact_s)."""
    if n < 4:
        raise ValueError("Sample size must be at least 4")
    # Build centered, bounded pseudo-normal offsets so there are no unintended extreme outliers
    for _ in range(40):
        raw = [max(-2.1, min(2.1, random.gauss(0.0, 1.0))) for _ in range(n)]
        mean_raw = sum(raw) / n
        centered = [v - mean_raw for v in raw]
        var_raw = sum(v * v for v in centered) / (n - 1)
        if var_raw <= 1e-6:
            continue
        sd_raw = var_raw ** 0.5
        values = [round(target_mean + target_sd * (v / sd_raw), decimals) for v in centered]
        if min_value is not None and min(values) < min_value:
            shift = min_value - min(values)
            values = [round(v + shift, decimals) for v in values]
        actual_mean = sum(values) / n
        actual_var = sum((v - actual_mean) ** 2 for v in values) / (n - 1)
        if actual_var > 1e-6:
            return values, actual_mean, actual_var ** 0.5
    # Deterministic fallback if random attempts fail
    step = target_sd / max(1.0, (n / 3.0))
    half = (n - 1) / 2.0
    values = [round(target_mean + (i - half) * step, decimals) for i in range(n)]
    actual_mean = sum(values) / n
    actual_sd = (sum((v - actual_mean) ** 2 for v in values) / (n - 1)) ** 0.5
    return values, actual_mean, actual_sd


def _strip_df_giveaways(steps: list[Dict[str, Any]]) -> None:
    for step in steps:
        label = step.get("label")
        if isinstance(label, str):
            step["label"] = re.sub(r"\s*\(df\s*=\s*\d+\)", "", label)
        hint = step.get("hint")
        if isinstance(hint, str):
            cleaned = re.sub(r"\bdf\s*=\s*n\s*-\s*1\s*=\s*\d+", "df = n - 1", hint)
            cleaned = re.sub(r"\bwith\s+df\s*=\s*\d+\b", "with the appropriate degrees of freedom", cleaned)
            cleaned = re.sub(r"\bdf\s*=\s*\d+\b", "the appropriate df", cleaned)
            step["hint"] = cleaned


def _condense_challenge_steps(problem: Dict[str, Any]) -> None:
    steps = problem.get("steps")
    if not isinstance(steps, list) or len(steps) < 4:
        return
    problem_type = str(problem.get("type", ""))
    if problem_type not in ("prop_z", "mean_t", "prop_z_2samp", "mean_t_2samp", "matched_pairs_t"):
        return

    condensed: list[Dict[str, Any]] = []
    idx = 0
    while idx < len(steps):
        step = steps[idx]
        label = str(step.get("label", ""))
        # Remove standalone Point Estimate micro-step on Challenge tier
        if label.startswith("Point Estimate") and step.get("input_type") == "number":
            idx += 1
            continue
        # Combine Lower Bound (L) + Upper Bound (U) into a single compound interval step
        if (
            label.startswith("Lower Bound")
            and idx + 1 < len(steps)
            and str(steps[idx + 1].get("label", "")).startswith("Upper Bound")
        ):
            lower_step = step
            upper_step = steps[idx + 1]
            condensed.append({
                "step_num": 1,
                "label": "Confidence Interval (L, U):",
                "input_type": "compound",
                "inputs": [
                    {
                        "id": "ci-lower",
                        "label": "Lower Bound (L)",
                        "type": "number",
                        "input_type": "number",
                        "placeholder": lower_step.get("placeholder", "L"),
                        "expected": lower_step.get("expected", []),
                        "tolerance": lower_step.get("tolerance", 0.05),
                    },
                    {
                        "id": "ci-upper",
                        "label": "Upper Bound (U)",
                        "type": "number",
                        "input_type": "number",
                        "placeholder": upper_step.get("placeholder", "U"),
                        "expected": upper_step.get("expected", []),
                        "tolerance": upper_step.get("tolerance", 0.05),
                    },
                ],
                "hint": "Compute the point estimate and margin of error, then report (Point Estimate - E, Point Estimate + E).",
            })
            idx += 2
            continue
        condensed.append(step)
        idx += 1

    for step_index, item in enumerate(condensed, 1):
        item["step_num"] = step_index
    problem["steps"] = condensed


def _join_english_list(items: list[str]) -> str:
    if not items:
        return ""
    if len(items) == 1:
        return items[0]
    if len(items) == 2:
        return f"{items[0]} and {items[1]}"
    return f"{', '.join(items[:-1])}, and {items[-1]}"


def apply_reading_difficulty(
    problem: Dict[str, Any], reading_difficulty: str = "standard"
) -> Dict[str, Any]:
    if reading_difficulty not in VALID_READING_DIFFICULTIES:
        raise ValueError(f"Unknown reading difficulty: {reading_difficulty}")
    if reading_difficulty == "standard":
        return problem
    enter_prompt_phase("reading_difficulty")

    is_challenge = reading_difficulty == "challenge"
    prompt = problem["prompt"]
    marker = '<div class="problem-step-context">'
    step_context = ""
    if marker in prompt:
        prompt, step_context = prompt.split(marker, 1)
        step_context = marker + step_context
    prompt = re.sub(
        r"Assume the samples or pairs were randomly selected.*?"
        r"corresponding sample size\.\s*",
        "",
        prompt,
        flags=re.IGNORECASE | re.DOTALL,
    )
    prompt = re.sub(
        r"Assume the groups are independent when applicable and each sampled population "
        r"is at least ten times the corresponding sample size\.\s*",
        "",
        prompt,
        flags=re.IGNORECASE | re.DOTALL,
    )
    prompt = re.sub(
        r"Assume each relevant population(?:, or the population of paired differences,)? "
        r"is approximately normal\.\s*",
        "",
        prompt,
        flags=re.IGNORECASE,
    )
    prompt = re.sub(r"<p>\s*</p>", "", prompt, flags=re.IGNORECASE)
    prompt = re.sub(
        r"\b(?:The sample|The sampling design) is random\.\s*",
        "",
        prompt,
        flags=re.IGNORECASE,
    )

    problem_type = str(problem.get("type", ""))
    if problem_type == "chi_gof":
        prompt = re.sub(
            r"A researcher studies the ([^.]+)\. Under the null hypothesis, "
            r"the population proportions are (.*?)\.(?= In a (?:random|convenience|voluntary-response) sample)",
            r"Historically, \1 followed this distribution: \2.",
            prompt,
        )
    if problem_type.startswith("chi_"):
        prompt = re.sub(
            r"Population sizes for the groups are "
            r"(?P<sizes>\\\(N_\d+=\d+\\\)(?:, \\\(N_\d+=\d+\\\))*)\.",
            lambda match: "The respective group populations contain "
            + _join_english_list([
                f"{int(size):,}"
                for size in re.findall(r"N_\d+=(\d+)", match.group("sizes"))
            ])
            + " individuals.",
            prompt,
        )
    metadata = problem.get("metadata") or {}
    sample_sizes = metadata.get("sample_sizes") or [
        value for value in (metadata.get("n"), metadata.get("n1"), metadata.get("n2"))
        if value is not None
    ]
    if problem_type.startswith(("prop_z", "mean_t", "ht_", "chi_", "reg_slope")) and sample_sizes:
        population_size = metadata.get("population_size")
        has_frame_count = re.search(
            r"\b(?:sampling frame|source populations?|group populations?)\b[^.!?]*\d",
            prompt,
            flags=re.IGNORECASE,
        )
        has_population_count = (
            population_size is not None
            and re.search(r"\bpopulation\b[^.!?]*\d", prompt, flags=re.IGNORECASE)
        )
        if not has_frame_count and not has_population_count:
            provided_population_sizes = metadata.get("population_sizes")
            if (
                isinstance(provided_population_sizes, list)
                and len(provided_population_sizes) == len(sample_sizes)
            ):
                population_sizes = [int(size) for size in provided_population_sizes]
            elif population_size is not None and len(sample_sizes) == 1:
                population_sizes = [int(population_size)]
            else:
                population_sizes = [int(size) * 20 for size in sample_sizes]
            formatted_population_sizes = _join_english_list([
                f"{size:,}" for size in population_sizes
            ])
            if len(population_sizes) == 1:
                prompt += (
                    f" The sampling frame contains {population_sizes[0]:,} eligible units."
                )
            else:
                prompt += (
                    f" The respective source populations contain "
                    f"{formatted_population_sizes} eligible units."
                )

    already_states_normality = re.search(
        r"skew|outlier|no extreme|roughly symmetric|approximately normal",
        prompt, flags=re.IGNORECASE,
    )
    if (
        problem_type in _MEAN_TYPES and sample_sizes and min(sample_sizes) < 30
        and not already_states_normality
    ):
        if "matched_pairs" in problem_type:
            prompt += (
                " A plot of the paired differences is roughly symmetric, with no extreme values."
            )
        elif "2samp" in problem_type:
            prompt += (
                " Within each group, the measured values are roughly symmetric and show no "
                "extreme outliers."
            )
        else:
            prompt += (
                " A plot of the measured values is roughly symmetric, with no extreme outliers."
            )

    if problem.get("type") in _MEAN_TYPES and not metadata.get("raw_data"):
        def variance(match: re.Match) -> str:
            squared = Decimal(match.group("value")) ** 2
            return f"s{match.group('sub') or ''}^2{match.group('space')}={match.group('after')}{squared}"

        prompt, replacements = re.subn(
            r"(?<![a-zA-Z0-9_])s(?P<sub>_1|_2|_d)?(?P<space>\s*)="
            r"(?P<after>\s*)(?P<value>\d+(?:\.\d+)?)",
            variance,
            prompt,
        )
        if replacements:
            prompt = prompt.replace("sample standard deviation", "sample variance")
            prompt = re.sub(
                r"(\\\(s(?:_1|_2|_d)?\s*\^2\s*=\s*\d+(?:\.\d+)?\\\))"
                r" ([^.;<>]+)(?=[.;])",
                r"\1 (\2)<sup>2</sup>",
                prompt,
            )
            if problem["type"] == "ht_mean_t_2samp":
                prompt = re.sub(
                    r", in ([a-zA-Z ]+)\.",
                    r"; the means are in \1 and the variances are in squared \1.",
                    prompt,
                    count=1,
                )
            prompt = (
                "The reported sample spread values are variances in squared units, "
                "rather than standard deviations. " + prompt
            )

    prompt = _scrub_explicit_measurement_labels(
        prompt, scrub_x_counts=not str(problem.get("type", "")).startswith("reg_")
    )

    def spell_sample_size(match: re.Match) -> str:
        size = int(match.group(2))
        return match.group(1) + _SMALL_NUMBERS.get(size, match.group(2))

    prompt = re.sub(
        r"(\brandom sample of )(\d+)\b", spell_sample_size, prompt,
        flags=re.IGNORECASE,
    )
    if problem_type != "eda_summary":
        if is_challenge and random.random() < 0.78:
            prompt = random.choice(CHALLENGE_OPENERS) + " " + prompt
        elif not is_challenge and random.random() < 0.4:
            prompt = random.choice(ADVANCED_OPENERS) + " " + prompt
    problem["prompt"] = prompt + step_context

    if is_challenge:
        if isinstance(problem.get("steps"), list):
            _strip_df_giveaways(problem["steps"])
            _condense_challenge_steps(problem)
        problem["reading_difficulty"] = "challenge"

    return problem
