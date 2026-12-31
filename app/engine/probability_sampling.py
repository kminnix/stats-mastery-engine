import math
from .seeded_rng import make_module_rng
random = make_module_rng()

from scipy.stats import binom, geom, norm


def _format_number(value: float, digits: int = 4) -> str:
    return f"{value:.{digits}f}".rstrip("0").rstrip(".")


def _cap_first(text: str) -> str:
    return text[0].upper() + text[1:] if text else text


_DISCRETE_SCENARIOS = [
    ("warranty claims", "warranty claim", "one device"),
    ("items purchased", "item", "one checkout"),
    ("support tickets received", "support ticket", "one day"),
    ("absences reported", "absence", "one shift"),
    ("late arrivals recorded", "late arrival", "one morning"),
    ("equipment faults logged", "equipment fault", "one week"),
    ("library books borrowed", "library book", "one visit"),
    ("extra credit questions attempted", "extra credit question", "one quiz"),
]

_BINOMIAL_INSPECTOR_SCENARIOS = [
    ("checks {n} independently selected items", "defective", "meets quality standards", "defective items among those checked"),
    ("tests {n} independently selected circuit boards", "faulty", "passes inspection", "faulty circuit boards among those tested"),
    ("audits {n} independently selected shipping pallets", "damaged", "arrives undamaged", "damaged pallets among those audited"),
    ("samples {n} independently selected LED lamps", "defective", "functions properly", "defective LED lamps in the sample"),
    ("reviews {n} independently selected machined brackets", "out-of-tolerance", "is within tolerance", "out-of-tolerance brackets reviewed"),
    ("examines {n} independently selected sealed jars", "improperly sealed", "is properly sealed", "improperly sealed jars examined"),
]

_GEOMETRIC_INSPECTOR_SCENARIOS = [
    ("checks items", "defective", "meets quality standards", "defective item", "items checked"),
    ("tests circuit boards", "faulty", "passes inspection", "faulty circuit board", "circuit boards tested"),
    ("audits shipping pallets", "damaged", "arrives undamaged", "damaged pallet", "pallets audited"),
    ("samples LED lamps", "defective", "functions properly", "defective LED lamp", "LED lamps sampled"),
    ("reviews machined brackets", "out-of-tolerance", "is within tolerance", "out-of-tolerance bracket", "brackets reviewed"),
    ("examines sealed jars", "improperly sealed", "is properly sealed", "improperly sealed jar", "jars examined"),
]

_SAMPLING_MEAN_SCENARIOS = [
    ("assembly times for a bike frame", "minutes", "minutes²", (28, 52), (4, 9)),
    ("daily coffee sales at a campus kiosk", "dollars", "dollars²", (320, 480), (35, 70)),
    ("sodium levels per serving of soup", "mg", "mg²", (580, 760), (45, 90)),
    ("delivery times for local meal orders", "minutes", "minutes²", (26, 44), (5, 11)),
    ("battery charge durations for scooters", "hours", "hours²", (5.5, 9.5), (0.8, 1.8)),
    ("lengths of cut lumber planks", "inches", "inches²", (94, 98), (0.6, 1.5)),
]

_SAMPLING_PROP_SCENARIOS = [
    ("registered voters who support a transit bond", "support the bond"),
    ("college freshmen who commute from off campus", "commute from off campus"),
    ("smartphone owners who enable automatic backups", "enable automatic backups"),
    ("bakery customers who order a seasonal loaf", "order a seasonal loaf"),
    ("shipments that arrive within two business days", "arrive within two business days"),
    ("subscribers who renew an annual streaming plan", "renew annually"),
]


def generate_discrete_rv_problem(reading_difficulty: str = "standard"):
    is_contextual = reading_difficulty in ("advanced", "challenge")
    measure, singular, setting = random.choice(_DISCRETE_SCENARIOS)
    outcome_count = random.choice([4, 5])
    if reading_difficulty == "challenge":
        outcome_style = random.choice(["stepped", "arbitrary"])
        if outcome_style == "stepped":
            start = random.choice([0, 1, 2, 5])
            step = random.choice([2, 3, 5, 10])
            outcomes = [start + i * step for i in range(outcome_count)]
        else:
            outcomes = sorted(random.sample(range(1, 25), outcome_count))
    else:
        outcomes = list(range(outcome_count))

    cut_points = sorted(random.sample(range(1, 100), outcome_count - 1))
    probability_units = [
        point - previous
        for point, previous in zip(cut_points + [100], [0] + cut_points)
    ]
    probabilities = [units / 100 for units in probability_units]
    missing_index = random.randrange(outcome_count)
    missing_probability = probabilities[missing_index]
    mean = sum(x * probability for x, probability in zip(outcomes, probabilities))
    variance = sum(
        (x - mean) ** 2 * probability
        for x, probability in zip(outcomes, probabilities)
    )
    standard_deviation = math.sqrt(variance)

    known_probability_sum = sum(
        probability for index, probability in enumerate(probabilities)
        if index != missing_index
    )
    expanded_mean = " + ".join(
        f"{outcome}({probability:.3f})"
        for index, (outcome, probability) in enumerate(zip(outcomes, probabilities))
        if index != missing_index
    )
    expanded_mean += f" + {outcomes[missing_index]}({missing_probability:.3f})"
    expanded_variance = " + ".join(
        f"({outcome} - {mean:.4f})^2({probability:.3f})"
        for outcome, probability in zip(outcomes, probabilities)
    )
    if is_contextual:
        plural = singular + "s"
        observed_value = outcomes[missing_index]
        observed_count = singular if observed_value == 1 else plural
        if reading_difficulty == "challenge":
            prompt = (
                f"A discrete distribution models {measure} recorded for {setting}, "
                "using the non-consecutive outcome values shown in the table. One probability "
                "is missing. Determine the missing probability, then compute the expected "
                f"number of {plural} and the standard deviation for {setting}."
            )
        else:
            prompt = (
                f"The number of {measure} for {setting} follows the distribution in "
                "the table. One probability is missing. Find the missing probability, "
                f"the average number of {plural} for {setting}, and the standard "
                f"deviation in that number."
            )
        headers = [measure.capitalize(), "Probability"]
        missing_label = (
            f"Probability of {observed_value} {observed_count} for {setting}:"
        )
        mean_label = f"Mean {plural} for {setting}:"
        sd_label = f"Standard deviation in {plural} for {setting}:"
    else:
        prompt = (
            "The table gives the probability distribution of a discrete random "
            "variable \\(X\\). One probability is missing. Find the missing "
            "probability, then calculate \\(E(X)\\) and \\(\\sigma_X\\)."
        )
        headers = ["x", "P(X = x)"]
        missing_label = f"Missing probability \\(P(X={outcomes[missing_index]})\\):"
        mean_label = "Expected value \\(\\mu_X=E(X)\\):"
        sd_label = "Standard deviation \\(\\sigma_X\\):"

    return {
        "type": "prob_discrete_rv",
        "title": "Discrete Random Variable: Mean and Standard Deviation",
        "prompt": prompt,
        "table_data": {
            "headers": headers,
            "rows": [
                [
                    str(outcome),
                    "?" if index == missing_index else f"{probability:.3f}",
                ]
                for index, (outcome, probability) in enumerate(
                    zip(outcomes, probabilities)
                )
            ],
        },
        "steps": [
            {
                "step_num": 1,
                "label": missing_label,
                "input_type": "number",
                "placeholder": "e.g. 0.25",
                "expected": [missing_probability],
                "tolerance": 0.002,
                "hint": "All probabilities in a discrete distribution must sum to 1.",
            },
            {
                "step_num": 2,
                "label": mean_label,
                "input_type": "number",
                "placeholder": "e.g. 1.75",
                "expected": [mean],
                "tolerance": 0.005,
                "hint": "Multiply each value of x by its probability, then add.",
            },
            {
                "step_num": 3,
                "label": sd_label,
                "input_type": "math",
                "math_symbols": ["sqrt", "pow", "parens"],
                "placeholder": "e.g. 1.12",
                "expected": [standard_deviation],
                "tolerance": 0.005,
                "hint": "Use the square root of the probability-weighted variance.",
            },
        ],
        "solution": (
            "<p><strong>Step 1: Find the missing probability</strong></p>"
            f"$$\\sum P(X=x)=1,\\quad P(X={outcomes[missing_index]})"
            f"=1-({_format_number(known_probability_sum)})"
            f"=\\mathbf{{{missing_probability:.3f}}}$$"
            "<p><strong>Step 2: Calculate the expected value</strong></p>"
            f"$$\\mu_X=E(X)=\\sum x_iP(x_i)={expanded_mean}"
            f"=\\mathbf{{{mean:.4f}}}$$"
            "<p><strong>Step 3: Calculate the standard deviation</strong></p>"
            f"$$\\sigma_X=\\sqrt{{\\sum (x_i-\\mu_X)^2P(x_i)}}"
            f"=\\sqrt{{{expanded_variance}}}"
            f"=\\mathbf{{{standard_deviation:.4f}}}$$"
        ),
    }


def generate_binomial_geom_problem(reading_difficulty: str = "standard"):
    distribution = random.choice(["binomial", "geometric"])
    p = random.choice([0.2, 0.25, 0.3, 0.4, 0.5, 0.6, 0.7])
    pass_rate = round(1.0 - p, 4)
    is_challenge = reading_difficulty == "challenge"
    is_contextual = reading_difficulty in ("advanced", "challenge")

    if distribution == "binomial":
        n = random.randint(8, 20)
        mean = n * p
        standard_deviation = math.sqrt(n * p * (1 - p))
        if is_challenge:
            outcome = random.choice(["strictly_fewer", "strictly_more", "between_inclusive"])
            if outcome == "between_inclusive":
                k1 = random.randint(1, max(1, n - 4))
                k2 = random.randint(k1 + 1, min(n - 1, k1 + 5))
                event = f"{k1}\\leq X\\leq {k2}"
                event_prose = f"between {k1} and {k2} (inclusive)"
                probability_value = binom.cdf(k2, n, p) - binom.cdf(k1 - 1, n, p)
                probability_work = f"P({k1}\\leq X\\leq {k2})=P(X\\leq {k2})-P(X\\leq {k1-1})"
                probability_call = f"\\operatorname{{binom}}.cdf({k2},{n},{p})-\\operatorname{{binom}}.cdf({k1-1},{n},{p})"
            elif outcome == "strictly_fewer":
                k = random.randint(2, n - 1)
                event = f"X<{k}"
                event_prose = f"strictly fewer than {k}"
                probability_value = binom.cdf(k - 1, n, p)
                probability_work = f"P(X<{k})=P(X\\leq {k-1})"
                probability_call = f"\\operatorname{{binom}}.cdf({k-1},{n},{p})"
            else:
                k = random.randint(1, n - 2)
                event = f"X>{k}"
                event_prose = f"strictly more than {k}"
                probability_value = binom.sf(k, n, p)
                probability_work = f"P(X>{k})=1-P(X\\leq {k})"
                probability_call = f"\\operatorname{{binom}}.sf({k},{n},{p})"
        else:
            outcome = random.choice(["exact", "at_most", "at_least"])
            k = random.randint(1, n - 1)
            if outcome == "exact":
                event = f"X={k}"
                probability_work = (
                    f"P(X={k})=\\binom{{{n}}}{{{k}}}({p})^{{{k}}}"
                    f"(1-{p})^{{{n-k}}}"
                )
            elif outcome == "at_most":
                event = f"X\\leq {k}"
                probability_work = f"P(X\\leq {k})=\\sum_{{x=0}}^{{{k}}}P(X=x)"
            else:
                event = f"X\\geq {k}"
                probability_work = f"P(X\\geq {k})=1-P(X\\leq {k-1})"
            probability_value = (
                binom.pmf(k, n, p) if outcome == "exact"
                else binom.cdf(k, n, p) if outcome == "at_most"
                else binom.sf(k - 1, n, p)
            )
            probability_call = (
                f"\\operatorname{{binom}}.pmf({k},{n},{p})"
                if outcome == "exact"
                else f"\\operatorname{{binom}}.cdf({k},{n},{p})"
                if outcome == "at_most"
                else f"\\operatorname{{binom}}.sf({k-1},{n},{p})"
            )
        distribution_details = (
            f"\\(X\\sim\\operatorname{{Bin}}({n},{p})\\), "
            f"where \\(n={n}\\) and \\(p={p}\\)."
        )
        event_description = f"the number of successes in {n} independent trials"
        distribution_name = "Binomial"
    else:
        mean = 1 / p
        standard_deviation = math.sqrt((1 - p) / (p ** 2))
        if is_challenge:
            outcome = random.choice(["strictly_after", "strictly_before"])
            if outcome == "strictly_after":
                k = random.randint(2, 8)
                event = f"X>{k}"
                event_prose = f"strictly more than {k}"
                probability_value = geom.sf(k, p)
                probability_work = f"P(X>{k})=(1-p)^{{{k}}}"
                probability_call = f"\\operatorname{{geom}}.sf({k},{p})"
            else:
                k = random.randint(3, 8)
                event = f"X<{k}"
                event_prose = f"strictly fewer than {k}"
                probability_value = geom.cdf(k - 1, p)
                probability_work = f"P(X<{k})=P(X\\leq {k-1})=1-(1-p)^{{{k-1}}}"
                probability_call = f"\\operatorname{{geom}}.cdf({k-1},{p})"
        else:
            outcome = random.choice(["exact", "at_most", "at_least"])
            k = random.randint(2, 8)
            if outcome == "exact":
                event = f"X={k}"
                probability_work = f"P(X={k})=(1-p)^{{{k-1}}}p"
            elif outcome == "at_most":
                event = f"X\\leq {k}"
                probability_work = f"P(X\\leq {k})=1-(1-p)^{{{k}}}"
            else:
                event = f"X\\geq {k}"
                probability_work = f"P(X\\geq {k})=(1-p)^{{{k-1}}}"
            probability_value = (
                geom.pmf(k, p) if outcome == "exact"
                else geom.cdf(k, p) if outcome == "at_most"
                else geom.sf(k - 1, p)
            )
            probability_call = (
                f"\\operatorname{{geom}}.pmf({k},{p})"
                if outcome == "exact"
                else f"\\operatorname{{geom}}.cdf({k},{p})"
                if outcome == "at_most"
                else f"\\operatorname{{geom}}.sf({k-1},{p})"
            )
        distribution_details = f"\\(X\\sim\\operatorname{{Geom}}({p})\\), where \\(p={p}\\)."
        event_description = "the number of trials until the first success"
        distribution_name = "Geometric"

    if is_contextual:
        if distribution == "binomial":
            action_tpl, fail_adj, pass_phrase, x_desc = random.choice(_BINOMIAL_INSPECTOR_SCENARIOS)
            action = action_tpl.format(n=n)
            if is_challenge:
                prompt = (
                    f"A quality inspector {action}. Independently, each unit {pass_phrase} "
                    f"with probability {pass_rate:g}. Let X be the number of {x_desc}. "
                    f"Find the mean and standard deviation of X, then determine the probability "
                    f"that X is {event_prose}. Round to four decimal places."
                )
            else:
                prompt = (
                    f"A quality inspector {action}. Each item has probability {p:g} of being {fail_adj}. "
                    f"Let X be the number of {x_desc}. Find the mean and standard deviation of X, "
                    f"then calculate \\(P({event})\\). Round to four decimal places."
                )
        else:
            action, fail_adj, pass_phrase, first_desc, count_desc = random.choice(_GEOMETRIC_INSPECTOR_SCENARIOS)
            if is_challenge:
                prompt = (
                    f"A quality inspector {action} independently until finding the first {first_desc}. "
                    f"Each unit {pass_phrase} with probability {pass_rate:g}. Let X be the number of "
                    f"{count_desc}, including the first {first_desc}. Find the mean and standard "
                    f"deviation of X, then determine the probability that X is {event_prose}. "
                    "Round to four decimal places."
                )
            else:
                prompt = (
                    f"A quality inspector {action} independently until finding the first {first_desc}. "
                    f"Each item has probability {p:g} of being {fail_adj}. Let X be the number of "
                    f"{count_desc}, including the first {first_desc}. Find the mean and standard "
                    f"deviation of X, then calculate \\(P({event})\\). Round to four decimal places."
                )
    else:
        prompt = (
            f"{distribution_details} Let X be {event_description}. "
            f"Find the mean and standard deviation, then calculate "
            f"\\(P({event})\\). Round to four decimal places."
        )

    step2_label = "Requested probability:" if is_challenge else f"Probability \\(P({event})\\):"

    return {
        "type": "prob_binom_geom",
        "title": "Probability Distribution" if is_contextual else f"{distribution_name} Distribution",
        "prompt": prompt,
        "steps": [
            {
                "step_num": 1,
                "label": "Mean and standard deviation:",
                "input_type": "compound",
                "inputs": [
                    {
                        "id": "distribution-mean",
                        "type": "number",
                        "input_type": "number",
                        "label": "Mean",
                        "placeholder": "Mean",
                        "expected": [mean],
                        "tolerance": 0.01,
                    },
                    {
                        "id": "distribution-sd",
                        "type": "number",
                        "input_type": "math",
                        "math_symbols": ["sqrt", "parens"],
                        "label": "Standard deviation",
                        "placeholder": "Standard deviation",
                        "expected": [standard_deviation],
                        "tolerance": 0.01,
                    },
                ],
                "hint": (
                    "Use \\(\\mu=np\\) and \\(\\sigma=\\sqrt{np(1-p)}\\)."
                    if distribution == "binomial"
                    else "Use the Geometric formulas \\(\\mu=\\frac{1}{p}\\) and \\(\\sigma=\\sqrt{\\frac{1-p}{p^2}}\\)."
                ),
            },
            {
                "step_num": 2,
                "label": step2_label,
                "input_type": "math",
                "math_symbols": ["frac", "pow", "parens"],
                "placeholder": "e.g. 0.1234",
                "expected": [round(probability_value, 4)],
                "tolerance": 0.005,
                "hint": (
                    "Carefully translate strict inequalities (<, >) and inclusive intervals before using binompdf/binomcdf."
                    if distribution == "binomial"
                    else "Use \\(P(X=k)=(1-p)^{k-1}p\\), \\(P(X\\leq k)=1-(1-p)^k\\), and \\(P(X>k)=(1-p)^k\\)."
                ),
            },
        ],
        "solution": (
            "<p><strong>Step 1: Mean and standard deviation</strong></p>"
            + (
                f"<p>Success (target event) probability is \\(p = 1 - {pass_rate:g} = {p:g}\\).</p>"
                if is_challenge else ""
            )
            + (
                f"$$\\mu=np=({n})({p})={mean:.4f},\\quad "
                f"\\sigma=\\sqrt{{np(1-p)}}="
                f"\\sqrt{{({n})({p})(1-{p})}}={standard_deviation:.4f}$$"
                if distribution == "binomial"
                else f"$$\\mu=\\frac{{1}}{{p}}=\\frac{{1}}{{{p}}}={mean:.4f},\\quad "
                f"\\sigma=\\sqrt{{\\frac{{1-p}}{{p^2}}}}="
                f"\\sqrt{{\\frac{{1-{p}}}{{{p}^2}}}}={standard_deviation:.4f}$$"
            )
            + "<p><strong>Step 2: Calculate the requested probability</strong></p>"
            + f"$${probability_work}={probability_call}"
            f"\\approx\\mathbf{{{probability_value:.4f}}}$$"
        ),
    }


def generate_sampling_dist_problem(reading_difficulty: str = "standard"):
    distribution = random.choice(["mean", "proportion"])
    is_challenge = reading_difficulty == "challenge"
    is_contextual = reading_difficulty in ("advanced", "challenge")
    prob_tolerance = 0.005

    if distribution == "mean":
        subject, unit, sq_unit, mu_range, sigma_range = random.choice(_SAMPLING_MEAN_SCENARIOS)
        n = random.choice([20, 30, 35, 40, 50, 64])
        population_normal = random.choice([True, False])
        mu = round(random.uniform(*mu_range), 1)
        sigma = round(random.uniform(*sigma_range), 1)
        variance = round(sigma ** 2, 2)
        sampling_mean = mu
        standard_error = sigma / math.sqrt(n)
        condition_label = "CLT / Normal Population Condition:"
        condition_met = n >= 30 or population_normal
        condition_hint = (
            "The sampling distribution is approximately normal when the population "
            "is normal or the sample size is at least 30."
        )
        parameter_work = f"\\mu_{{\\bar{{x}}}}=\\mu={mu}"
        error_work = (
            f"\\sigma_{{\\bar{{x}}}}=\\frac{{\\sigma}}{{\\sqrt{{n}}}}"
            f"=\\frac{{{sigma}}}{{\\sqrt{{{n}}}}}={standard_error:.4f}"
        )

        if is_challenge:
            delta_z = random.choice([0.8, 1.0, 1.2, 1.4, 1.6])
            delta = round(delta_z * standard_error, 2)
            z_score = delta / standard_error
            event = f"|\\bar{{x}}-{mu}|>{delta}"
            probability = 2.0 * norm.sf(z_score)
            expected_probs = [round(probability, 4)]
            distribution_context = (
                "A plot of the population measurements is roughly symmetric, with no extreme values. "
                if population_normal and n < 30
                else "A plot of the population measurements is strongly skewed. "
                if not population_normal and n < 30
                else ""
            )
            prompt = (
                f"{_cap_first(subject)} have mean {mu} {unit} and population variance {variance} {sq_unit}. "
                f"Consider random samples of size {n}. {distribution_context}"
                f"Find the mean and standard error of \\(\\bar{{x}}\\), then estimate the probability "
                f"that the sample mean differs from the population mean by more than {delta} {unit}."
            )
            z_work = (
                f"z=\\pm\\frac{{{delta}}}{{{sigma}/\\sqrt{{{n}}}}}=\\pm{z_score:.4f}"
            )
            prob_work = (
                f"$$P({event})=2\\cdot P(Z>{z_score:.4f})\\approx\\mathbf{{{probability:.4f}}}$$"
            )
        else:
            z_target = random.choice([-1.5, -1.2, -0.8, 0.7, 1.1, 1.6])
            cutoff = round(sampling_mean + z_target * standard_error, 2)
            z_score = (cutoff - sampling_mean) / standard_error
            is_right_tail = random.choice([True, False])
            event = f"\\bar{{x}} {'>' if is_right_tail else '<'} {cutoff}"
            probability = (
                norm.sf(z_score) if is_right_tail else norm.cdf(z_score)
            )
            expected_probs = [round(probability, 4)]
            z_work = (
                f"z=\\frac{{{cutoff}-{mu}}}{{{sigma}/\\sqrt{{{n}}}}}"
                f"={z_score:.4f}"
            )
            prob_work = (
                f"$$P({event})=P(Z>{z_score:.4f})"
                f"=1-\\Phi({z_score:.4f})\\approx\\mathbf{{{probability:.4f}}}$$"
                if is_right_tail
                else f"$$P({event})=P(Z<{z_score:.4f})"
                f"=\\Phi({z_score:.4f})\\approx\\mathbf{{{probability:.4f}}}$$"
            )
            if is_contextual:
                distribution_context = (
                    "A plot of the population measurements is roughly symmetric, with no "
                    "extreme values. "
                    if population_normal and n < 30
                    else "A plot of the population measurements is strongly skewed. "
                    if not population_normal and n < 30
                    else ""
                )
                prompt = (
                    f"{_cap_first(subject)} have mean {mu} {unit} and standard deviation "
                    f"{sigma} {unit}. Consider samples of size {n}. "
                    f"{distribution_context}Find the mean and standard error of "
                    f"\\(\\bar{{x}}\\), then estimate \\(P({event})\\) from its sampling distribution."
                )
            else:
                prompt = (
                    f"A population has mean \\(\\mu={mu}\\) and standard deviation "
                    f"\\(\\sigma={sigma}\\). Consider samples of size \\(n={n}\\). "
                    f"Find the mean and standard error of \\(\\bar{{x}}\\), then estimate "
                    f"\\(P({event})\\) using a normal model."
                )
        distribution_type = "sampling_mean"
    else:
        subject, action_phrase = random.choice(_SAMPLING_PROP_SCENARIOS)
        n = random.choice([40, 60, 100, 120, 150, 200])
        p = random.choice([0.1, 0.15, 0.2, 0.25, 0.3, 0.4, 0.5, 0.6, 0.7, 0.75, 0.8, 0.85, 0.9])
        sampling_mean = p
        standard_error = math.sqrt(p * (1 - p) / n)
        z_target = random.choice([-1.5, -1.2, -0.8, 0.7, 1.1, 1.6])
        is_right_tail = random.choice([True, False])
        successes = n * p
        failures = n * (1 - p)
        condition_met = successes >= 10 and failures >= 10
        condition_label = "Large Counts Condition:"
        condition_hint = (
            "Check that both the expected number of successes np and failures "
            "n(1-p) are at least 10."
        )
        parameter_work = f"\\mu_{{\\hat{{p}}}}=p={p}"
        error_work = (
            f"\\sigma_{{\\hat{{p}}}}=\\sqrt{{\\frac{{p(1-p)}}{{n}}}}"
            f"=\\sqrt{{\\frac{{{p}(1-{p})}}{{{n}}}}}={standard_error:.4f}"
        )

        if is_challenge:
            raw_m = round((p + z_target * standard_error) * n)
            m = max(1, min(n - 1, raw_m))
            if abs(m - n * p) < 1:
                m = max(1, min(n - 1, m + (2 if z_target >= 0 else -2)))
            phat_exact = m / n
            phat_rounded = round(phat_exact, 3)
            z_score = (phat_exact - p) / standard_error
            z_rounded_phat = (phat_rounded - p) / standard_error
            probability = norm.sf(z_score) if is_right_tail else norm.cdf(z_score)
            prob_rounded_phat = norm.sf(z_rounded_phat) if is_right_tail else norm.cdf(z_rounded_phat)
            expected_probs = [round(probability, 4)]
            if round(prob_rounded_phat, 4) != round(probability, 4):
                expected_probs.append(round(prob_rounded_phat, 4))
            prob_tolerance = max(0.005, round(abs(probability - prob_rounded_phat) + 0.002, 4))
            cmp_word = "more than" if is_right_tail else "fewer than"
            event = f"\\hat{{p}} {'>' if is_right_tail else '<'} {m}/{n}"
            z_work = (
                f"\\hat{{p}}=\\frac{{{m}}}{{{n}}}={phat_exact:.4f},\\quad "
                f"z=\\frac{{{phat_exact:.4f}-{p}}}{{\\sqrt{{{p}(1-{p})/{n}}}}}={z_score:.4f}"
            )
            prob_work = (
                f"$$P({event})=P(Z>{z_score:.4f})"
                f"=1-\\Phi({z_score:.4f})\\approx\\mathbf{{{probability:.4f}}}$$"
                if is_right_tail
                else f"$$P({event})=P(Z<{z_score:.4f})"
                f"=\\Phi({z_score:.4f})\\approx\\mathbf{{{probability:.4f}}}$$"
            )
            prompt = (
                f"Suppose the true proportion of {subject} is {p:g}, and a random sample of "
                f"size {n} is selected. Find the mean and standard error of \\(\\hat{{p}}\\), "
                f"then estimate the probability that {cmp_word} {m} of the {n} sampled individuals "
                f"{action_phrase}."
            )
        else:
            cutoff = round(sampling_mean + z_target * standard_error, 3)
            z_score = (cutoff - sampling_mean) / standard_error
            event = f"\\hat{{p}} {'>' if is_right_tail else '<'} {cutoff}"
            probability = (
                norm.sf(z_score) if is_right_tail else norm.cdf(z_score)
            )
            expected_probs = [round(probability, 4)]
            z_work = (
                f"z=\\frac{{{cutoff}-{p}}}"
                f"{{\\sqrt{{{p}(1-{p})/{n}}}}}={z_score:.4f}"
            )
            prob_work = (
                f"$$P({event})=P(Z>{z_score:.4f})"
                f"=1-\\Phi({z_score:.4f})\\approx\\mathbf{{{probability:.4f}}}$$"
                if is_right_tail
                else f"$$P({event})=P(Z<{z_score:.4f})"
                f"=\\Phi({z_score:.4f})\\approx\\mathbf{{{probability:.4f}}}$$"
            )
            if is_contextual:
                prompt = (
                    f"Suppose the true proportion of {subject} is {p:g}, and samples have size "
                    f"{n}. Find the mean and standard error of \\(\\hat{{p}}\\), "
                    f"then estimate \\(P({event})\\) from its sampling distribution."
                )
            else:
                prompt = (
                    f"A population proportion is \\(p={p}\\), and samples have size "
                    f"\\(n={n}\\). Find the mean and standard error of \\(\\hat{{p}}\\), "
                    f"then estimate \\(P({event})\\) using a normal model."
                )
        distribution_type = "sampling_proportion"

    return {
        "type": distribution_type,
        "title": "Sampling Distribution",
        "prompt": prompt,
        "steps": [
            {
                "step_num": 1,
                "label": condition_label,
                "input_type": "select",
                "options": [
                    {"value": "Met", "label": "Met"},
                    {"value": "Not met", "label": "Not met"},
                ],
                "expected": ["Met" if condition_met else "Not met"],
                "hint": condition_hint,
            },
            {
                "step_num": 2,
                "label": "Mean and standard error:",
                "input_type": "compound",
                "inputs": [
                    {
                        "id": "sampling-mean",
                        "type": "number",
                        "input_type": "number",
                        "label": "Sampling-distribution mean",
                        "placeholder": "Mean",
                        "expected": [sampling_mean],
                        "tolerance": 0.005,
                    },
                    {
                        "id": "sampling-standard-error",
                        "type": "number",
                        "input_type": "math",
                        "math_symbols": ["sqrt", "frac", "parens"],
                        "label": "Standard error",
                        "placeholder": "Standard error",
                        "expected": [standard_error],
                        "tolerance": 0.005,
                    },
                ],
                "hint": "Use the appropriate sampling-distribution mean and standard-error formulas.",
            },
            {
                "step_num": 3,
                "label": f"Probability \\(P({event})\\):",
                "input_type": "number",
                "placeholder": "e.g. 0.1234",
                "expected": expected_probs,
                "tolerance": prob_tolerance,
                "hint": "Standardize the cutoff to a z-score, then use a normal table or normalcdf.",
            },
        ],
        "solution": (
            "<p><strong>Step 1: Check the normality condition</strong></p>"
            + (
                (
                    f"<p>\\(n={n}\\geq30\\), so the Central Limit Theorem condition "
                    f"is met{' (the population is also normal)' if population_normal else ''}.</p>"
                    if condition_met
                    else f"<p>\\(n={n}<30\\) and the population is not normal, "
                    "so neither condition is met; the normal-model estimate may "
                    "not be reliable.</p>"
                )
                if distribution == "mean"
                else (
                    f"<p>\\(np={n}({p})={successes:g}\\geq10\\) and "
                    f"\\(n(1-p)={n}(1-{p})={failures:g}\\geq10\\), "
                    "so Large Counts is met.</p>"
                    if condition_met
                    else f"<p>\\(np={n}({p})={successes:g}\\) and "
                    f"\\(n(1-p)={n}(1-{p})={failures:g}\\); "
                    "at least one count is below 10, so Large Counts is not met "
                    "and the normal-model estimate may not be reliable.</p>"
                )
            )
            + "<p><strong>Step 2: Find the mean and standard error</strong></p>"
            + (
                f"<p>Standard deviation: \\(\\sigma = \\sqrt{{{variance}}} \\approx {sigma}\\).</p>"
                if distribution == "mean" and is_challenge else ""
            )
            + f"$${parameter_work},\\quad {error_work}$$"
            + "<p><strong>Step 3: Standardize and find the probability</strong></p>"
            + f"$${z_work}$$"
            + prob_work
            + f"<p><em>Using a z-table may differ slightly from normalcdf; "
            f"the accepted tolerance is {prob_tolerance}.</em></p>"
        ),
    }


def generate_prob_sampling_problem(
    topic: str, reading_difficulty: str = "standard"
):
    generators = {
        "prob_discrete_rv": lambda: generate_discrete_rv_problem(reading_difficulty),
        "prob_binom_geom": lambda: generate_binomial_geom_problem(reading_difficulty),
        "sampling_dist": lambda: generate_sampling_dist_problem(reading_difficulty),
    }
    if topic not in generators:
        raise ValueError(f"Unknown probability and sampling topic: {topic}")
    return generators[topic]()