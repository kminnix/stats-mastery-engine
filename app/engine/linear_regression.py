import math
from .seeded_rng import make_module_rng
random = make_module_rng()
from typing import Any, Dict, List, Optional, Sequence, Tuple

from scipy.stats import t
from .inference_conditions import procedure_name_component, violations_enabled
from .reading_difficulty import apply_reading_difficulty


def _sample_statistics(
    x_values: Sequence[float],
    y_values: Sequence[float],
) -> Tuple[float, float, float, float, float]:
    count = len(x_values)
    x_mean = sum(x_values) / count
    y_mean = sum(y_values) / count
    x_ss = sum((value - x_mean) ** 2 for value in x_values)
    y_ss = sum((value - y_mean) ** 2 for value in y_values)
    cross_product = sum(
        (x_value - x_mean) * (y_value - y_mean)
        for x_value, y_value in zip(x_values, y_values)
    )
    x_sd = math.sqrt(x_ss / (count - 1))
    y_sd = math.sqrt(y_ss / (count - 1))
    correlation = cross_product / math.sqrt(x_ss * y_ss)
    return x_mean, x_sd, y_mean, y_sd, correlation


def _population_regression_symbols(notation: str) -> Tuple[str, str, str, str]:
    if notation == "ab":
        return "β", "α", r"\beta", r"\alpha"
    if notation == "b0b1":
        return "β₁", "β₀", r"\beta_1", r"\beta_0"
    raise ValueError(f"Unknown LSRL notation style: {notation}")


def _solution_paragraphs(*paragraphs: str) -> str:
    return "".join(f"<p>{paragraph}</p>" for paragraph in paragraphs)


def _generate_slope_sample(
    n: int, trend: int
) -> Tuple[List[int], List[float], float, float]:
    x_values = sorted(random.sample(range(1, 13), n))
    target_slope = trend * random.uniform(0.8, 2.4)
    intercept = random.uniform(25.0, 55.0)
    y_values = [
        round(intercept + target_slope * x + random.uniform(-3.0, 3.0), 1)
        for x in x_values
    ]
    x_mean = sum(x_values) / n
    y_mean = sum(y_values) / n
    x_ss = sum((x - x_mean) ** 2 for x in x_values)
    cross_product = sum(
        (x - x_mean) * (y - y_mean)
        for x, y in zip(x_values, y_values)
    )
    slope = cross_product / x_ss
    fitted_intercept = y_mean - slope * x_mean
    residual_ss = sum(
        (y - fitted_intercept - slope * x) ** 2
        for x, y in zip(x_values, y_values)
    )
    standard_error = math.sqrt((residual_ss / (n - 2)) / x_ss)
    return x_values, y_values, slope, standard_error


def _slope_table(
    x_name: str, y_name: str, x_values: Sequence[float], y_values: Sequence[float]
) -> Dict[str, Any]:
    labels = {
        "weekly study time": "Weekly study time (hours)",
        "exam score": "Exam score (points)",
        "car weight": "Car weight (1,000 lb)",
        "fuel economy": "Fuel economy (mpg)",
        "temperature": "Temperature (°C)",
        "ice cream sales": "Ice cream sales (hundreds of dollars)",
        "work experience": "Work experience (years)",
        "salary": "Salary (thousands of dollars)",
        "vehicle mileage": "Vehicle mileage (1,000 miles)",
        "vehicle price": "Vehicle price (thousands of dollars)",
    }
    return {
        "headers": [labels[x_name], labels[y_name]],
        "rows": [[f"{x:g}", f"{y:.1f}"] for x, y in zip(x_values, y_values)],
    }


def _contextual_equation_options(
    explanatory: str, response: str
) -> Tuple[str, str, List[Dict[str, str]], List[Dict[str, str]]]:
    response_hat = f"ŷ_{response}"
    response_options = [
        {"value": response_hat, "label": response_hat},
        {"value": f"ŷ_{explanatory}", "label": f"ŷ_{explanatory}"},
        {"value": f"y_{response}", "label": f"y_{response} (observed, not predicted)"},
    ]
    explanatory_options = [
        {"value": explanatory, "label": explanatory},
        {"value": response, "label": response},
        {"value": "x", "label": "generic x (not a contextual variable)"},
    ]
    return response_hat, explanatory, response_options, explanatory_options


def generate_lsrl_equation_problem(notation: str = "ab", reading_difficulty: str = "standard") -> Dict[str, Any]:
    if notation not in {"ab", "b0b1"}:
        raise ValueError(f"Unknown LSRL notation style: {notation}")
    scenarios = [
        ("study time (hours)", "exam score (points)", 1, (3.0, 8.0), (1.0, 2.2), (68.0, 84.0), (6.0, 12.0)),
        ("car weight (1000 lb)", "fuel economy (mpg)", -1, (2.6, 4.2), (0.45, 0.9), (24.0, 36.0), (4.0, 7.5)),
        ("temperature (°C)", "ice cream sales (hundreds of dollars)", 1, (20.0, 30.0), (3.0, 6.0), (22.0, 48.0), (5.0, 11.0)),
        ("experience (years)", "salary (thousands of dollars)", 1, (4.0, 12.0), (2.0, 4.5), (58.0, 92.0), (8.0, 18.0)),
    ]
    x_name, y_name, direction, xm_rng, xs_rng, ym_rng, ys_rng = random.choice(scenarios)
    x_variable = x_name.split(" (")[0]
    y_variable = y_name.split(" (")[0]
    x_mean = round(random.uniform(*xm_rng), 2)
    x_sd = round(random.uniform(*xs_rng), 2)
    y_mean = round(random.uniform(*ym_rng), 2)
    y_sd = round(random.uniform(*ys_rng), 2)
    correlation = round(direction * random.uniform(0.5, 0.94), 3)
    slope = correlation * y_sd / x_sd
    intercept = y_mean - slope * x_mean
    _, _, population_slope_latex, population_intercept_latex = (
        _population_regression_symbols(notation)
    )
    response_hat, contextual_explanatory, response_options, explanatory_options = (
        _contextual_equation_options(x_variable, y_variable)
    )
    intercept_symbol, slope_symbol = ("a", "b") if notation == "ab" else ("b_0", "b_1")
    intercept_placeholder, slope_placeholder = ("a", "b") if notation == "ab" else ("b₀", "b₁")
    operator = "+" if slope >= 0 else "-"
    magnitude = abs(slope)
    prompt = (
        f"A study examines the relationship between {x_name} (x) and {y_name} (y). "
        f"Summary statistics are \\(\\bar{{x}}={x_mean:.2f}\\), "
        f"\\(s_x={x_sd:.2f}\\), \\(\\bar{{y}}={y_mean:.2f}\\), "
        f"\\(s_y={y_sd:.2f}\\), and \\(r={correlation:.3f}\\). Here, "
        f"find the least-squares regression equation for predicting {y_name} "
        f"from {x_name}, in the form "
        f"\\(\\widehat{{\\text{{{y_variable}}}}}={intercept_symbol}+{slope_symbol}"
        f"(\\text{{{x_variable}}})\\)."
    )
    if reading_difficulty == "advanced":
        prompt = (
            f"A study examines the relationship between {x_name} and {y_name}. "
            f"The sample mean and standard deviation of {x_name} are {x_mean:.2f} and {x_sd:.2f}; "
            f"those of {y_name} are {y_mean:.2f} and {y_sd:.2f}. "
            f"The correlation is {correlation:.3f}. Find the least-squares regression equation "
            f"for predicting {y_name} from {x_name}."
        )
    equation_step = {
        "step_num": 3,
        "label": f"Form the LSRL for predicting {y_name}:",
        "input_type": "cloze",
        "components": [
            {
                "id": "lsrl-response-variable",
                "type": "select",
                "options": response_options,
                "expected": [response_hat],
            },
            {
                "id": "lsrl-explanatory-variable",
                "type": "select",
                "options": explanatory_options,
                "expected": [contextual_explanatory],
            },
            {
                "id": "lsrl-intercept",
                "type": "number",
                "input_type": "number",
                "placeholder": intercept_placeholder,
                "expected": [intercept],
                "tolerance": 0.05,
            },
            {
                "id": "lsrl-slope-sign",
                "type": "select",
                "options": [
                    {"value": "+", "label": "+"},
                    {"value": "-", "label": "−"},
                ],
                "expected": [operator],
            },
            {
                "id": "lsrl-slope-magnitude",
                "type": "number",
                "input_type": "number",
                "placeholder": f"|{slope_placeholder}|",
                "expected": [magnitude],
                "tolerance": 0.01,
            },
        ],
        "parts": [
            {"component": "lsrl-response-variable"},
            f" = {intercept_symbol} + {slope_symbol}(",
            {"component": "lsrl-explanatory-variable"},
            ") = ",
            {"component": "lsrl-intercept"},
            " ",
            {"component": "lsrl-slope-sign"},
            " ",
            {"component": "lsrl-slope-magnitude"},
            f"({x_variable})",
        ],
        "hint": (
            f"Choose {response_hat} as the predicted response and {contextual_explanatory} "
            f"as the explanatory variable. Then write {intercept_symbol} + "
            f"{slope_symbol}({contextual_explanatory}) using the slope's sign and magnitude."
        ),
    }
    return {
        "type": "reg_lsrl",
        "title": "Least-Squares Regression Line (LSRL)",
        "prompt": prompt,
        "steps": [
            {
                "step_num": 1,
                "label": f"Slope ({slope_placeholder}):",
                "input_type": "math",
                "math_symbols": ["frac", "parens"],
                "placeholder": slope_placeholder,
                "expected": [slope],
                "tolerance": 0.01,
                "hint": rf"Use \({slope_symbol}=r\left(\frac{{s_y}}{{s_x}}\right)\), keeping the sign of \(r\).",
            },
            {
                "step_num": 2,
                "label": f"y-Intercept ({intercept_placeholder}):",
                "input_type": "math",
                "math_symbols": ["frac", "parens"],
                "placeholder": intercept_placeholder,
                "expected": [intercept],
                "tolerance": 0.05,
                "hint": rf"Use \({intercept_symbol}=\bar{{y}}-{slope_symbol}\bar{{x}}\) with the slope from Step 1.",
            },
            equation_step,
        ],
        "solution": _solution_paragraphs(
            rf"The population regression model has slope \({population_slope_latex}\) and "
            rf"intercept \({population_intercept_latex}\); the sample LSRL uses "
            rf"\({slope_symbol}\) and \({intercept_symbol}\) to estimate them.",
            rf"Slope \({slope_symbol}\): \({slope_symbol}=r\frac{{s_y}}{{s_x}}=({correlation:.3f})"
            rf"\frac{{{y_sd:.2f}}}{{{x_sd:.2f}}}={slope:.4f}\).",
            rf"Intercept \({intercept_symbol}\): \({intercept_symbol}=\bar{{y}}-{slope_symbol}\bar{{x}}={y_mean:.2f}"
            rf"-({slope:.4f})({x_mean:.2f})={intercept:.4f}\).",
            rf"Regression equation: \(\widehat{{\text{{{y_variable}}}}}={intercept_symbol}+{slope_symbol}"
            rf"(\text{{{x_variable}}})={intercept:.4f}"
            rf"{'+' if slope >= 0 else '-'}{magnitude:.4f}"
            rf"(\text{{{x_variable}}})\).",
        ),
    }


def generate_prediction_residual_problem(notation: str = "ab", reading_difficulty: str = "standard") -> Dict[str, Any]:
    intercept_symbol, slope_symbol = _notation_symbols(notation)
    scenarios = [
        ("study time (hours)", "exam score (points)", (50.0, 66.0), (2.2, 4.8), (2, 8), (1.5, 6.0), True),
        ("car weight (1000 lb)", "fuel economy (mpg)", (44.0, 56.0), (-5.5, -3.0), (2.2, 5.0), (1.2, 4.5), False),
        ("temperature (°C)", "ice cream sales (hundreds of dollars)", (2.0, 10.0), (0.6, 1.5), (18, 34), (1.0, 4.5), True),
        ("experience (years)", "salary (thousands of dollars)", (42.0, 60.0), (1.8, 4.2), (2, 15), (2.0, 7.5), True),
    ]
    x_name, y_name, intercept_rng, slope_rng, x_rng, resid_rng, x_is_int = random.choice(scenarios)
    x_variable = x_name.split(" (")[0]
    y_variable = y_name.split(" (")[0]
    response_hat, contextual_explanatory, response_options, explanatory_options = (
        _contextual_equation_options(x_variable, y_variable)
    )
    slope = round(random.uniform(*slope_rng), 2)
    intercept = round(random.uniform(*intercept_rng), 2)
    x_observed = random.randint(int(x_rng[0]), int(x_rng[1])) if x_is_int else round(random.uniform(*x_rng), 1)
    y_hat_observed = intercept + slope * x_observed
    residual = round(random.choice([-1, 1]) * random.uniform(*resid_rng), 2)
    y_observed = round(y_hat_observed + residual, 2)
    residual = round(y_observed - y_hat_observed, 2)
    direction_answer = "overestimated" if residual < 0 else "underestimated"
    prompt = (
        f"The least-squares regression line for predicting {y_name} from {x_name} is "
        f"\\(\\widehat{{\\text{{{y_variable}}}}}={intercept_symbol}+{slope_symbol}"
        f"(\\text{{{x_variable}}})={intercept:.2f}"
        f"{'+' if slope >= 0 else '-'}{abs(slope):.2f}"
        f"(\\text{{{x_variable}}})\\). "
        + (
            f"For an observation with {x_name} of {x_observed} and {y_name} of {y_observed:.2f}, "
            if reading_difficulty == "advanced"
            else (
                f"For the observed pair \\((\\text{{{x_variable}}}_{{obs}}, "
                f"\\text{{{y_variable}}}_{{obs}})=({x_observed}, {y_observed:.2f})\\), "
            )
        )
        + "calculate the predicted response and residual, then determine whether "
        "the model overestimated or underestimated the actual value."
    )
    return {
        "type": "reg_pred_res",
        "title": "Predictions & Residual Analysis",
        "prompt": prompt,
        "steps": [
            {
                "step_num": 1,
                "label": f"Predict {y_name} when {x_name} = {x_observed}:",
                "input_type": "cloze",
                "components": [
                    {
                        "id": "prediction-response-variable",
                        "type": "select",
                        "options": response_options,
                        "expected": [response_hat],
                    },
                    {
                        "id": "prediction-explanatory-variable",
                        "type": "select",
                        "options": explanatory_options,
                        "expected": [contextual_explanatory],
                    },
                    {
                        "id": "predicted-response-value",
                        "type": "number",
                        "input_type": "math",
                        "math_symbols": ["frac", "parens"],
                        "placeholder": response_hat,
                        "expected": [y_hat_observed],
                        "tolerance": 0.05,
                    },
                ],
                "parts": [
                    "Predict ",
                    {"component": "prediction-response-variable"},
                    " when ",
                    {"component": "prediction-explanatory-variable"},
                    f" = {x_observed}: ",
                    {"component": "predicted-response-value"},
                ],
                "hint": (
                    f"Use {contextual_explanatory} = {x_observed} in the given line and "
                    f"report the prediction as {response_hat}."
                ),
            },
            {
                "step_num": 2,
                "label": f"Residual for the Observed {y_name}:",
                "input_type": "math",
                "math_symbols": ["frac", "parens"],
                "placeholder": f"e = {y_variable} − {response_hat}",
                "expected": [residual],
                "tolerance": 0.05,
                "hint": (
                    f"Use the observed {y_name} minus the predicted {y_name}: "
                    f"e = {y_observed:.2f} − {response_hat}."
                ),
            },
            {
                "step_num": 3,
                "label": "Interpret the Residual:",
                "input_type": "cloze",
                "components": [
                    {
                        "id": "prediction-model-outcome",
                        "type": "select",
                        "options": [
                            {"value": "overestimated", "label": "overestimated"},
                            {"value": "underestimated", "label": "underestimated"},
                        ],
                        "expected": [direction_answer],
                    }
                ],
                "parts": [
                    "The model ",
                    {"component": "prediction-model-outcome"},
                    " the actual value.",
                ],
                "hint": "A negative residual means the model overestimated; a positive residual means it underestimated.",
            },
        ],
        "solution": _solution_paragraphs(
            rf"For \(\text{{{x_variable}}}_{{obs}}={x_observed}\), "
            rf"\(\widehat{{\text{{{y_variable}}}}}_{{obs}}={intercept:.2f}"
            rf"{'+' if slope >= 0 else '-'}{abs(slope):.2f}({x_observed})"
            rf"={y_hat_observed:.2f}\).",
            rf"The residual is \(e=y_{{\text{{{y_variable}}},obs}}-"
            rf"\widehat{{\text{{{y_variable}}}}}_{{obs}}="
            rf"{y_observed:.2f}-{y_hat_observed:.2f}={residual:.2f}\), "
            f"so the model {direction_answer} the response.",
        ),
    }


def generate_computer_output_problem(notation: str = "ab") -> Dict[str, Any]:
    intercept_symbol, slope_symbol = _notation_symbols(notation)
    intercept_placeholder, slope_placeholder = ("a", "b") if notation == "ab" else ("b₀", "b₁")
    scenarios = [
        ("weekly practice hours", "quiz score", "points", 1, (45.0, 68.0)),
        ("vehicle age (years)", "resale value", "thousands of dollars", -1, (28.0, 46.0)),
        ("daily temperature (°C)", "ice cream sales", "hundreds of dollars", 1, (6.0, 22.0)),
        ("work experience (years)", "annual salary", "thousands of dollars", 1, (38.0, 62.0)),
    ]
    explanatory, response, response_units, direction, intercept_range = random.choice(scenarios)
    response_hat, contextual_explanatory, response_options, explanatory_options = (
        _contextual_equation_options(explanatory, response)
    )
    n = random.randint(12, 35)
    df = n - 2
    slope = round(direction * random.uniform(0.7, 3.8), 3)
    slope_se = round(random.uniform(0.14, 0.55), 3)
    intercept = round(random.uniform(*intercept_range), 3)
    intercept_se = round(random.uniform(2.0, 7.0), 3)
    slope_t = slope / slope_se
    intercept_t = intercept / intercept_se
    slope_p = float(2 * t.sf(abs(slope_t), df))
    intercept_p = float(2 * t.sf(abs(intercept_t), df))
    r_squared = slope_t**2 / (slope_t**2 + df)
    r_squared_percent = 100 * r_squared
    residual_standard_error = random.uniform(2.0, 12.0)
    slope_sign = "+" if slope >= 0 else "−"
    slope_magnitude = abs(slope)
    table = (
        '<table class="regression-output-table">'
        "<thead><tr><th>Predictor</th><th>Coef</th><th>SE Coef</th><th>T</th><th>P</th></tr></thead>"
        "<tbody>"
        f"<tr><td>Constant</td><td>{intercept:.3f}</td><td>{intercept_se:.3f}</td>"
        f"<td>{intercept_t:.3f}</td><td>{intercept_p:.4f}</td></tr>"
        f"<tr><td>{explanatory}</td><td>{slope:.3f}</td><td>{slope_se:.3f}</td>"
        f"<td>{slope_t:.3f}</td><td>{slope_p:.4f}</td></tr>"
        "</tbody></table>"
        f"<p><strong>S =</strong> {residual_standard_error:.3f}"
        f"&nbsp;&nbsp; <strong>R-Sq =</strong> {r_squared_percent:.1f}%</p>"
    )
    interpretation = f"the linear relationship between {explanatory} and {response}"
    return {
        "type": "reg_comp_output",
        "title": "Reading Regression Computer Output",
        "prompt": (
            f"A statistical software package analyzed the relationship between "
            f"{explanatory} and {response} ({response_units}) using {n} observations. "
            f"Use the output to answer the questions below.<br><br>{table}"
        ),
        "steps": [
            {
                "step_num": 1,
                "label": "Identify the Intercept and Slope:",
                "input_type": "cloze",
                "components": [
                    {
                        "id": "computer-output-intercept",
                        "type": "number",
                        "input_type": "number",
                        "placeholder": intercept_placeholder,
                        "expected": [intercept],
                        "tolerance": 0.001,
                    },
                    {
                        "id": "computer-output-slope",
                        "type": "number",
                        "input_type": "number",
                        "placeholder": slope_placeholder,
                        "expected": [slope],
                        "tolerance": 0.001,
                    },
                ],
                "parts": [
                    rf"\({intercept_symbol}=\)",
                    {"component": "computer-output-intercept"},
                    "<br>",
                    rf"\({slope_symbol}=\)",
                    {"component": "computer-output-slope"},
                ],
                "hint": "Read the Coef column: Constant is the intercept and the explanatory-variable row is the slope.",
            },
            {
                "step_num": 2,
                "label": "State the Least-Squares Regression Equation:",
                "input_type": "cloze",
                "components": [
                    {
                        "id": "computer-output-equation-response",
                        "type": "select",
                        "options": response_options,
                        "expected": [response_hat],
                    },
                    {
                        "id": "computer-output-equation-explanatory",
                        "type": "select",
                        "options": explanatory_options,
                        "expected": [contextual_explanatory],
                    },
                    {
                        "id": "computer-output-equation-intercept",
                        "type": "number",
                        "input_type": "number",
                        "placeholder": intercept_placeholder,
                        "expected": [intercept],
                        "tolerance": 0.001,
                    },
                    {
                        "id": "computer-output-equation-slope",
                        "type": "number",
                        "input_type": "number",
                        "placeholder": slope_placeholder,
                        "expected": [slope_magnitude],
                        "tolerance": 0.001,
                    },
                ],
                "parts": [
                    {"component": "computer-output-equation-response"},
                    f" = {intercept_symbol} + {slope_symbol}(",
                    {"component": "computer-output-equation-explanatory"},
                    ") = ",
                    {"component": "computer-output-equation-intercept"},
                    f" {slope_sign} ",
                    {"component": "computer-output-equation-slope"},
                    f"({contextual_explanatory})",
                ],
                "hint": (
                    f"Choose {response_hat} for the predicted response and "
                    f"{contextual_explanatory} for the explanatory variable. Then write "
                    f"{intercept_symbol} + {slope_symbol}({contextual_explanatory}), "
                    "preserving the coefficient's sign."
                ),
            },
            {
                "step_num": 3,
                "label": "Test Statistic for the Slope:",
                "input_type": "math",
                "math_symbols": ["sqrt", "frac", "parens"],
                "placeholder": "t",
                "expected": [slope_t],
                "tolerance": 0.02,
                "hint": rf"Divide the slope coefficient by its standard error: \(t={slope_symbol}/SE_{{{slope_symbol}}}\).",
            },
            {
                "step_num": 4,
                "label": "Interpret R-Sq:",
                "input_type": "cloze",
                "components": [
                    {
                        "id": "computer-output-r-squared",
                        "type": "number",
                        "input_type": "number",
                        "placeholder": "R² (%)",
                        "expected": [r_squared_percent],
                        "tolerance": 0.15,
                    },
                    {
                        "id": "computer-output-r-squared-context",
                        "type": "select",
                        "options": [
                            {"value": interpretation, "label": interpretation},
                            {
                                "value": f"the linear relationship between {response} and itself",
                                "label": f"the linear relationship between {response} and itself",
                            },
                            {
                                "value": f"the linear relationship between {explanatory} and itself",
                                "label": f"the linear relationship between {explanatory} and itself",
                            },
                        ],
                        "expected": [interpretation],
                    },
                ],
                "parts": [
                    "About ",
                    {"component": "computer-output-r-squared"},
                    "% of the variation in ",
                    response,
                    " is explained by ",
                    {"component": "computer-output-r-squared-context"},
                    ".",
                ],
                "hint": "R-Sq is the percent of variation in the response explained by its linear model with the explanatory variable.",
            },
        ],
        "solution": _solution_paragraphs(
            rf"The Constant coefficient gives \({intercept_symbol}={intercept:.3f}\), while the "
            rf"{explanatory} coefficient gives \({slope_symbol}={slope:.3f}\).",
            rf"The regression equation is \(\widehat{{\text{{{response}}}}}="
            rf"{intercept:.3f}{slope_sign}{slope_magnitude:.3f}"
            rf"(\text{{{contextual_explanatory}}})\). "
            rf"The slope test statistic is \(t={slope:.3f}/{slope_se:.3f}={slope_t:.3f}\) with \(df={df}\).",
            f"About {r_squared_percent:.1f}% of the variation in {response} is explained by "
            f"the linear relationship between {explanatory} and {response}.",
        ),
    }


def _raw_data_values(
    *,
    sign: int = 1,
    x_start: float = 1.0,
    x_step: float = 1.0,
    y_mean_range: Tuple[float, float] = (35.0, 85.0),
    y_scale_range: Tuple[float, float] = (5.0, 16.0),
) -> Tuple[List[float], List[float], float]:
    count = random.randint(5, 7)
    x_values = [round(x_start + index * x_step, 4) for index in range(count)]
    x_mean = sum(x_values) / count
    centered_x = [value - x_mean for value in x_values]
    norm_x = math.sqrt(sum(value**2 for value in centered_x))

    while True:
        noise = [random.uniform(-1.0, 1.0) for _ in x_values]
        noise_mean = sum(noise) / count
        centered_noise = [value - noise_mean for value in noise]
        projection = sum(
            x_value * noise_value
            for x_value, noise_value in zip(centered_x, centered_noise)
        ) / (norm_x**2)
        orthogonal_noise = [
            noise_value - projection * x_value
            for x_value, noise_value in zip(centered_noise, centered_x)
        ]
        norm_noise = math.sqrt(sum(value**2 for value in orthogonal_noise))
        if norm_noise > 1e-8:
            break

    target_r = random.uniform(0.76, 0.92)
    resolved_sign = sign if sign in (-1, 1) else random.choice([-1, 1])
    y_mean = random.uniform(*y_mean_range)
    y_scale = random.uniform(*y_scale_range)
    y_values = [
        y_mean
        + y_scale
        * (
            resolved_sign * target_r * x_component / norm_x
            + math.sqrt(1 - target_r**2) * noise_component / norm_noise
        )
        for x_component, noise_component in zip(centered_x, orthogonal_noise)
    ]
    return x_values, y_values, y_mean


def generate_raw_data_regression_problem(notation: str = "ab", reading_difficulty: str = "standard") -> Dict[str, Any]:
    intercept_symbol, slope_symbol = _notation_symbols(notation)
    intercept_placeholder, slope_placeholder = ("a", "b") if notation == "ab" else ("b₀", "b₁")
    scenarios = [
        ("weekly practice hours", "quiz score (points)", 1, 1.0, 1.0, (68.0, 84.0), (6.0, 12.0)),
        ("car weight (1000 lb)", "fuel economy (mpg)", -1, 2.2, 0.4, (24.0, 34.0), (3.5, 6.5)),
        ("daily temperature (°C)", "ice cream sales (hundreds of dollars)", 1, 18.0, 3.0, (12.0, 26.0), (3.0, 7.0)),
        ("years of experience", "salary (thousands of dollars)", 1, 1.0, 2.0, (55.0, 80.0), (8.0, 16.0)),
    ]
    x_name, y_name, sign, x_start, x_step, y_mean_range, y_scale_range = random.choice(scenarios)
    x_variable = x_name.split(" (")[0]
    y_variable = y_name.split(" (")[0]
    response_hat, contextual_explanatory, response_options, explanatory_options = (
        _contextual_equation_options(x_variable, y_variable)
    )
    x_values, y_values, _ = _raw_data_values(
        sign=sign,
        x_start=x_start,
        x_step=x_step,
        y_mean_range=y_mean_range,
        y_scale_range=y_scale_range,
    )
    y_values = [round(value, 2) for value in y_values]
    x_mean, x_sd, y_mean, y_sd, correlation = _sample_statistics(x_values, y_values)
    slope = correlation * y_sd / x_sd
    intercept = y_mean - slope * x_mean
    # Select one observed point for both the prediction and residual.
    observed_index = random.randrange(len(x_values))
    x_obs = x_values[observed_index]
    y_obs = y_values[observed_index]
    predicted_obs = intercept + slope * x_obs
    residual = y_obs - predicted_obs
    data_table = (
        '<table class="regression-data-table"><thead><tr>'
        f"<th>{x_name}</th><th>{y_name}</th></tr></thead><tbody>"
        + "".join(
            f"<tr><td>{x_value:g}</td><td>{y_value:.2f}</td></tr>"
            for x_value, y_value in zip(x_values, y_values)
        )
        + "</tbody></table>"
    )
    steps = [
        {
            "step_num": 1,
            "label": "Correlation Coefficient (r) and R²:",
            "input_type": "cloze",
            "components": [
                {
                    "id": "raw-correlation",
                    "type": "number",
                    "input_type": "number",
                    "placeholder": "r",
                    "expected": [correlation],
                    "tolerance": 0.02,
                },
                {
                    "id": "raw-r-squared",
                    "type": "number",
                    "input_type": "number",
                    "placeholder": "R²",
                    "expected": [
                        correlation**2,
                        100 * correlation**2,
                        round(100 * correlation**2, 1),
                        round(100 * correlation**2),
                    ],
                    "tolerance": 0.02,
                },
            ],
            "parts": [
                r"\(r=\)",
                {"component": "raw-correlation"},
                "<br>",
                r"\(R^2=\)",
                {"component": "raw-r-squared"},
                " (as a decimal or percent)",
            ],
            "hint": r"Calculate \(r\) from the data, then square it to find \(R^2\).",
        },
        {
            "step_num": 2,
            "label": "LSRL Slope, y-Intercept, and Contextual Equation:",
            "input_type": "cloze",
            "components": [
                {
                    "id": "raw-slope",
                    "type": "number",
                    "input_type": "math",
                    "math_symbols": ["frac", "parens"],
                    "placeholder": slope_placeholder,
                    "expected": [slope],
                    "tolerance": 0.02,
                },
                {
                    "id": "raw-intercept",
                    "type": "number",
                    "input_type": "math",
                    "math_symbols": ["frac", "parens"],
                    "placeholder": intercept_placeholder,
                    "expected": [intercept],
                    "tolerance": 0.05,
                },
                {
                    "id": "raw-equation-response-variable",
                    "type": "select",
                    "options": response_options,
                    "expected": [response_hat],
                },
                {
                    "id": "raw-equation-explanatory-variable",
                    "type": "select",
                    "options": explanatory_options,
                    "expected": [contextual_explanatory],
                },
            ],
            "parts": [
                rf"\({slope_symbol}=\)",
                {"component": "raw-slope"},
                "<br>",
                rf"\({intercept_symbol}=\)",
                {"component": "raw-intercept"},
                "<br>LSRL: ",
                {"component": "raw-equation-response-variable"},
                f" = {intercept:.4f} {'+' if slope >= 0 else '-'}{abs(slope):.4f}(",
                {"component": "raw-equation-explanatory-variable"},
                ")",
            ],
            "hint": (
                rf"Calculate \({slope_symbol}=r\frac{{s_y}}{{s_x}}\), then "
                rf"\({intercept_symbol}=\bar{{y}}-{slope_symbol}\bar{{x}}\). "
                f"Choose {response_hat} and {contextual_explanatory} for the contextual LSRL."
            ),
        },
        {
            "step_num": 3,
            "label": f"Prediction and Residual for {y_name} using {x_name}:",
            "input_type": "cloze",
            "components": [
                {
                    "id": "raw-prediction-response-variable",
                    "type": "select",
                    "options": response_options,
                    "expected": [response_hat],
                },
                {
                    "id": "raw-prediction-explanatory-variable",
                    "type": "select",
                    "options": explanatory_options,
                    "expected": [contextual_explanatory],
                },
                {
                    "id": "raw-prediction",
                    "type": "number",
                    "input_type": "math",
                    "math_symbols": ["frac", "parens"],
                    "placeholder": response_hat,
                    "expected": [predicted_obs],
                    "tolerance": 0.05,
                },
                {
                    "id": "raw-residual",
                    "type": "number",
                    "input_type": "math",
                    "math_symbols": ["frac", "parens"],
                    "placeholder": f"e = {y_variable} − {response_hat}",
                    "expected": [residual],
                    "tolerance": 0.05,
                },
            ],
            "parts": [
                "Using ",
                {"component": "raw-prediction-explanatory-variable"},
                f" = {x_obs:g}, predict ",
                {"component": "raw-prediction-response-variable"},
                " = ",
                {"component": "raw-prediction"},
                "<br>",
                f"Residual for {y_name}: e = {y_obs:.2f} − ",
                {"component": "raw-residual"},
            ],
            "hint": (
                f"Use the fitted line for {y_name} from {x_name}, then calculate "
                f"e = observed {y_name} − predicted {y_name}."
            ),
        },
    ]
    return {
        "type": "reg_raw_data",
        "title": "Regression from Raw Data Table",
        "prompt": (
            f"Use the data on {x_name} and {y_name} to analyze the linear relationship."
            f"<br><br>{data_table}<br><br>Calculate the correlation and regression line. "
            f"Then predict {y_name} when {x_name} is {x_obs:g} and find its residual. "
            rf"Use \(\widehat{{\text{{{y_variable}}}}}={intercept_symbol}+{slope_symbol}"
            rf"(\text{{{x_variable}}})\), where "
            rf"\({intercept_symbol}\) is the intercept and \({slope_symbol}\) is the slope."
        ),
        "steps": steps,
        "solution": _solution_paragraphs(
            rf"From the data, \(\bar{{x}}={x_mean:.3f}\), \(s_x={x_sd:.3f}\), "
            rf"\(\bar{{y}}={y_mean:.3f}\), \(s_y={y_sd:.3f}\), and \(r={correlation:.4f}\).",
            rf"The slope is \({slope_symbol}=r\frac{{s_y}}{{s_x}}={slope:.4f}\), and the "
            rf"intercept is \({intercept_symbol}=\bar{{y}}-{slope_symbol}\bar{{x}}={intercept:.4f}\).",
            rf"The fitted line is \(\widehat{{\text{{{y_variable}}}}}={intercept_symbol}+"
            rf"{slope_symbol}(\text{{{x_variable}}})\). At {x_name} = {x_obs:g}, "
            rf"\(\widehat{{\text{{{y_variable}}}}}={predicted_obs:.2f}\). "
            rf"For the identified {y_name}, \(e={y_obs:.2f}"
            rf"-{predicted_obs:.2f}={residual:.2f}\).",
        ),
    }


def generate_slope_confidence_interval(
    notation: str = "ab", reading_difficulty: str = "standard"
) -> Dict[str, Any]:
    _, slope_symbol = _notation_symbols(notation)
    population_slope_symbol, _, population_slope_latex, _ = (
        _population_regression_symbols(notation)
    )
    contexts = [
        ("weekly study time and exam score", "points per additional study hour", 1),
        ("car weight and fuel economy", "mpg per additional 1000 lb", -1),
        ("temperature and ice cream sales", "hundreds of dollars per °C", 1),
        ("work experience and salary", "thousands of dollars per additional year", 1),
    ]
    context, slope_units, trend = random.choice(contexts)
    observed_pairs = None
    if reading_difficulty == "advanced":
        n = random.randint(6, 8)
        x_values, y_values, slope, standard_error = _generate_slope_sample(n, trend)
        observed_pairs = list(zip(x_values, y_values))
    else:
        n = random.choice([15, 20, 25, 30])
        slope = round(trend * random.uniform(0.2, 4.0), 3)
        standard_error = round(random.uniform(0.15, 1.5), 3)
    population_size = n * 20
    df = n - 2
    confidence_level = random.choice([0.90, 0.95, 0.99])
    alpha = 1 - confidence_level
    critical_t = float(t.ppf(1 - alpha / 2, df))
    margin_of_error = critical_t * standard_error
    lower = slope - margin_of_error
    upper = slope + margin_of_error
    if reading_difficulty == "advanced":
        prompt = (
            f"A random sample of {n} observations from a population of {population_size:,} "
            f"is used to study {context}. The data are shown in the table. "
            f"Construct a {100 * confidence_level:g}% confidence interval "
            f"for the population slope \\({population_slope_latex}\\)."
        )
    else:
        prompt = (
            f"A random sample of \\(n={n}\\) observations is drawn from a population "
            f"of \\(N={population_size}\\) to study {context}. The scatterplot is "
            "approximately linear, residuals are approximately normal, and their spread "
            f"is roughly constant. The estimated slope is "
            f"\\({slope_symbol}={slope:.3f}\\) {slope_units}, with "
            f"standard error \\(SE_{{{slope_symbol}}}={standard_error:.3f}\\). Construct a "
            f"{100 * confidence_level:g}% confidence interval for the population slope "
            f"\\({population_slope_latex}\\)."
        )
    procedure_component = procedure_name_component("reg_slope_ci")
    procedure_step = {
        "step_num": 1,
        "label": "Procedure and Degrees of Freedom:",
        "input_type": "cloze",
        "components": [
            procedure_component,
            {
                "id": "slope-df",
                "type": "number",
                "input_type": "number",
                "placeholder": "df",
                "expected": [df],
                "tolerance": 0.01,
            },
        ],
        "parts": [
            "Procedure: ", {"component": "procedure-name"},
            ". Degrees of freedom (df): ", {"component": "slope-df"},
        ],
        "hint": r"Name the interval for a population regression slope, then use \(df=n-2\).",
    }
    return {
        "type": "reg_slope_ci",
        "title": f"Confidence Interval for Slope ({population_slope_symbol})",
        "prompt": prompt,
        **(
            {"table_data": _slope_table(*context.split(" and "), x_values, y_values)}
            if observed_pairs is not None else {}
        ),
        "steps": [
            procedure_step,
            {
                "step_num": 2,
                "label": "Critical Value (t*):",
                "input_type": "number",
                "placeholder": "t*",
                "expected": [critical_t],
                "tolerance": 0.02,
                "hint": rf"Use \(t^*=t_{{1-(1-C)/2,{df}}}\) for \(C={confidence_level:.2f}\).",
            },
            {
                "step_num": 3,
                "label": "Margin of Error:",
                "input_type": "math",
                "math_symbols": ["sqrt", "frac", "parens"],
                "placeholder": "MOE",
                "expected": [margin_of_error],
                "tolerance": 0.02,
                "hint": rf"Calculate \(MOE=t^*SE_{{{slope_symbol}}}\).",
            },
            {
                "step_num": 4,
                "label": "Report the Interval Bounds (L, U):",
                "input_type": "cloze",
                "components": [
                    {
                        "id": "slope-ci-lower",
                        "type": "number",
                        "input_type": "number",
                        "placeholder": "L",
                        "expected": [lower],
                        "tolerance": 0.02,
                    },
                    {
                        "id": "slope-ci-upper",
                        "type": "number",
                        "input_type": "number",
                        "placeholder": "U",
                        "expected": [upper],
                        "tolerance": 0.02,
                    },
                ],
                "parts": [
                    r"\((L, U) = \left( \text{lower}, \text{upper} \right)\)",
                    "<br>",
                    "Enter the interval bounds: [",
                    {"component": "slope-ci-lower"},
                    ", ",
                    {"component": "slope-ci-upper"},
                    "]",
                ],
                "hint": rf"Calculate \(L={slope_symbol}-MOE\) and \(U={slope_symbol}+MOE\), then report \((L,U)\).",
            },
        ],
        "solution": _solution_paragraphs(
            rf"The interval estimates the population slope \({population_slope_latex}\) "
            rf"relating {context}.",
            rf"Degrees of freedom: \(df=n-2={n}-2={df}\). The critical value is "
            rf"\(t^*={critical_t:.3f}\).",
            rf"The margin of error is \(MOE=t^*SE_{{{slope_symbol}}}="
            rf"({critical_t:.3f})({standard_error:.3f})={margin_of_error:.3f}\).",
            rf"The confidence interval is \((L,U)=("
            rf"{slope:.3f}-{margin_of_error:.3f}, "
            rf"{slope:.3f}+{margin_of_error:.3f})="
            rf"({lower:.3f}, {upper:.3f})\).",
        ),
        "metadata": {
            "n": n,
            "sample_sizes": [n],
            "population_size": population_size,
            "degrees_freedom": df,
            "df": df,
            "slope": slope,
            "standard_error": standard_error,
            "confidence": 100 * confidence_level,
            "lower": lower,
            "upper": upper,
            "parameter_description": (
                f"the true population slope ({population_slope_symbol}) of the regression line relating {context}"
            ),
            "context_keywords": context.replace(" and ", " ").split(),
            **(
                {"observed_pairs": list(zip(x_values, y_values))}
                if observed_pairs is not None
                else {}
            ),
        },
    }


def generate_slope_significance_test(
    notation: str = "ab", reading_difficulty: str = "standard"
) -> Dict[str, Any]:
    _, slope_symbol = _notation_symbols(notation)
    population_slope_symbol, population_intercept_symbol, population_slope_latex, _ = (
        _population_regression_symbols(notation)
    )
    sample_slope_symbol = "b" if notation == "ab" else "b₁"
    contexts = {
        ">": [
            ("work experience", "salary", "thousands of dollars per additional year"),
            ("weekly study time", "exam score", "points per additional study hour"),
        ],
        "<": [
            ("vehicle mileage", "vehicle price", "dollars per 1000 additional miles"),
            ("car weight", "fuel economy", "mpg per additional 1000 lb"),
        ],
        "!=": [
            ("temperature", "ice cream sales", "hundreds of dollars per °C"),
            ("weekly study time", "exam score", "points per additional study hour"),
        ],
    }
    direction = random.choice([">", "<", "!="])
    alternative_symbol = {"!=": r"\ne"}.get(direction, direction)
    explanatory, response, slope_units = random.choice(contexts[direction])
    context = f"{explanatory} and {response}"
    parameter_context = (
        f"The true slope of the population regression line relating {explanatory} to "
        f"{response} ({population_slope_symbol})"
    )
    sample_slope_context = (
        f"The sample slope ({sample_slope_symbol}) relating {explanatory} to {response}"
    )
    parameter_context_options = [
        {"value": parameter_context, "label": parameter_context},
        {
            "value": sample_slope_context,
            "label": sample_slope_context,
        },
        {
            "value": f"The sample mean of {explanatory} (x̄)",
            "label": f"The sample mean of {explanatory} (x̄)",
        },
        {
            "value": f"The sample proportion of subjects with {response} (p̂)",
            "label": f"The sample proportion of subjects with {response} (p̂)",
        },
        {
            "value": f"The true y-intercept ({population_intercept_symbol}) when {explanatory} is zero",
            "label": f"The true y-intercept ({population_intercept_symbol}) when {explanatory} is zero",
        },
    ]
    hypothesis_symbol_options = [
        {"value": population_slope_symbol, "label": population_slope_symbol},
        {"value": sample_slope_symbol, "label": sample_slope_symbol},
        {"value": "x̄", "label": "x̄"},
        {"value": "p̂", "label": "p̂"},
        {"value": population_intercept_symbol, "label": population_intercept_symbol},
    ]
    claim_by_direction = {
        ">": f"the true slope relating {explanatory} to {response} is positive",
        "<": f"the true slope relating {explanatory} to {response} is negative",
        "!=": f"the true slope relating {explanatory} to {response} differs from 0",
    }
    expected_claim = claim_by_direction[direction]
    claim_options = [
        {"value": claim, "label": claim}
        for claim in (
            claim_by_direction[">"],
            claim_by_direction["<"],
            claim_by_direction["!="],
        )
    ]
    observed_pairs = None
    alpha = random.choice([0.01, 0.05, 0.10])
    if reading_difficulty == "advanced":
        n = random.randint(6, 8)
        trend = 1 if direction == ">" else -1 if direction == "<" else random.choice([-1, 1])
        x_values, y_values, slope, standard_error = _generate_slope_sample(n, trend)
        observed_pairs = list(zip(x_values, y_values))
        df = n - 2
    else:
        n = random.choice([15, 20, 25, 30])
        df = n - 2
        standard_error = round(random.uniform(0.20, 1.25), 3)
        tail = alpha / 2.0 if direction == "!=" else alpha
        crit = float(t.ppf(1.0 - tail, df))
        if random.random() < 0.5:
            mag = random.uniform(crit + 0.18, max(crit + 0.6, min(crit + 1.45, 3.6)))
            target_t = -mag if direction == "<" else mag if direction == ">" else random.choice([-1.0, 1.0]) * mag
        else:
            mag = random.uniform(0.15, max(0.35, crit - 0.18))
            if direction == "<":
                target_t = -mag if random.random() < 0.8 else random.uniform(0.1, 1.2)
            elif direction == ">":
                target_t = mag if random.random() < 0.8 else -random.uniform(0.1, 1.2)
            else:
                target_t = random.choice([-1.0, 1.0]) * mag
        slope = round(target_t * standard_error, 3)
        if abs(slope) < 0.05:
            slope = 0.05 if target_t >= 0 else -0.05
    test_statistic = slope / standard_error
    if direction == ">":
        p_value = float(t.sf(test_statistic, df))
    elif direction == "<":
        p_value = float(t.cdf(test_statistic, df))
    else:
        p_value = float(2 * t.sf(abs(test_statistic), df))
    reject = p_value <= alpha
    expected_pval_op = "≤" if reject else ">"
    expected_decision = "reject H₀" if reject else "fail to reject H₀"
    expected_evidence = "is convincing" if reject else "is not convincing"
    expected_assumption = "H₀ is true"
    liner_violations: List[str] = []
    if violations_enabled() and random.random() < 0.50:
        liner_pool = ["independent", "normal", "equal_variance", "random"]
        if observed_pairs is None:
            liner_pool.append("linear")
        first_v = random.choice(liner_pool)
        liner_violations.append(first_v)
        if random.random() < 0.15:
            liner_violations.append(random.choice([v for v in liner_pool if v != first_v]))

    if "independent" in liner_violations:
        population_size = max(n + 3, int(n * random.uniform(2.5, 7.5)))
    else:
        population_size = n * 20

    linear_clause = (
        "shows a clear curved U-shaped pattern"
        if "linear" in liner_violations
        else "shows no curved pattern"
    )
    normal_clause = (
        "a dotplot of the residuals shows strong skewness with an extreme outlier"
        if "normal" in liner_violations
        else "the residuals are approximately normal"
    )
    spread_clause = (
        "the spread of the residuals fans out noticeably as the predictor increases"
        if "equal_variance" in liner_violations
        else "their spread is roughly constant"
    )
    research_question = (
        f"Test whether increased {explanatory} leads to higher {response}"
        if direction == ">"
        else f"Test whether higher {explanatory} is associated with lower {response}"
        if direction == "<"
        else f"Test whether there is a linear relationship between {explanatory} and {response}"
    )
    if reading_difficulty in ("advanced", "challenge"):
        sample_intro = (
            f"A convenience sample of {n} volunteers from a population of {population_size:,}"
            if "random" in liner_violations
            else f"A random sample of {n} observations from a population of {population_size:,}"
        )
        prompt = (
            f"{sample_intro} is used to study {context}. The data are shown in the table. "
            f"Diagnostic checks of the residual plot indicate it {linear_clause}, "
            f"{normal_clause}, and {spread_clause}. "
            f"{research_question} at \\(\\alpha={alpha:g}\\)."
        )
    else:
        sample_intro = (
            f"A convenience sample of \\(n={n}\\) volunteers from a population of \\(N={population_size}\\)"
            if "random" in liner_violations
            else f"A random sample of \\(n={n}\\) observations from a population of \\(N={population_size}\\)"
        )
        prompt = (
            f"{sample_intro} is used to study {context}. The residual plot "
            f"{linear_clause}, {normal_clause}, and {spread_clause}. "
            f"{research_question} at \\(\\alpha={alpha:g}\\). The estimated slope is "
            f"\\({slope_symbol}={slope:.3f}\\) {slope_units}, with standard error "
            f"\\(SE_{{{slope_symbol}}}={standard_error:.3f}\\)."
        )
    step_metadata = {
        "expected_pval": p_value,
        "expected_alpha": alpha,
        "expected_pval_op": expected_pval_op,
        "expected_decision": expected_decision,
        "expected_evidence": expected_evidence,
        "expected_claim": expected_claim,
        "alternative": direction,
        "direction": direction,
        "n": n,
        "sample_sizes": [n],
        "population_size": population_size,
        "df": df,
        "stat": test_statistic,
        "test_statistic": test_statistic,
        "stat_name": "t",
        "p_value": p_value,
        "p_val": p_value,
        "alpha": alpha,
        "null_value": 0,
        "conditions_violation": liner_violations[0] if liner_violations else None,
        "conditions_violations": list(liner_violations),
        "parameter_description": (
            f"the true population slope ({population_slope_symbol}) of the regression line relating {explanatory} to {response}"
        ),
        "context_keywords": [explanatory, response],
        **(
            {"slope": slope, "standard_error": standard_error}
            if observed_pairs is not None
            else {}
        ),
        **(
            {"observed_pairs": list(zip(x_values, y_values))}
            if observed_pairs is not None
            else {}
        ),
        "alternative_statement": (
            f"the true population slope ({population_slope_symbol}) relating {explanatory} to {response} "
            + {">": "is greater than 0", "<": "is less than 0", "!=": "differs from 0"}[direction]
        ),
    }
    procedure_component = procedure_name_component("reg_slope_test")
    return {
        "type": "reg_slope_test",
        "title": f"Significance Test for Slope ({population_slope_symbol})",
        "prompt": prompt,
        **(
            {"table_data": _slope_table(explanatory, response, x_values, y_values)}
            if observed_pairs is not None else {}
        ),
        "steps": [
            {
                "step_num": 1,
                "label": "Define the Parameter:",
                "input_type": "parameter_definition",
                "components": [
                    {
                        "id": "parameter-symbol",
                        "type": "select",
                        "options": hypothesis_symbol_options,
                        "expected": [population_slope_symbol],
                    },
                    {
                        "id": "parameter-context",
                        "type": "select",
                        "options": parameter_context_options,
                        "expected": [parameter_context],
                    },
                    procedure_component,
                ],
                "hint": (
                    f"Choose the population slope parameter {population_slope_symbol}, "
                    "not a sample statistic such as b, x̄, or p̂."
                ),
            },
            {
                "step_num": 2,
                "label": "Formulate the Hypotheses:",
                "input_type": "hypotheses",
                "components": [
                    {
                        "id": "slope-test-h0-symbol",
                        "type": "select",
                        "options": hypothesis_symbol_options,
                        "expected": [population_slope_symbol],
                    },
                    {
                        "id": "slope-test-ha-symbol",
                        "type": "select",
                        "options": hypothesis_symbol_options,
                        "expected": [population_slope_symbol],
                    },
                    {
                        "id": "slope-test-ha-direction",
                        "type": "select",
                        "options": [
                            {"value": ">", "label": ">"},
                            {"value": "<", "label": "<"},
                            {"value": "!=", "label": "≠"},
                        ],
                        "expected": [direction],
                    },
                    {
                        "id": "slope-test-h0-value",
                        "type": "number",
                        "input_type": "number",
                        "placeholder": "0",
                        "expected": [0],
                        "tolerance": 0.00001,
                    },
                    {
                        "id": "slope-test-ha-value",
                        "type": "number",
                        "input_type": "number",
                        "placeholder": "0",
                        "expected": [0],
                        "tolerance": 0.00001,
                    },
                ],
                "rows": [
                    {
                        "label": "H₀:",
                        "symbol": "slope-test-h0-symbol",
                        "operator": "=",
                        "value": "slope-test-h0-value",
                    },
                    {
                        "label": "Hₐ:",
                        "symbol": "slope-test-ha-symbol",
                        "operator_component": "slope-test-ha-direction",
                        "value": "slope-test-ha-value",
                    },
                ],
                "hint": (
                    rf"The null is \(H_0:{population_slope_latex}=0\); use the research "
                    rf"direction \(H_a:{population_slope_latex}{alternative_symbol}0\)."
                ),
            },
            {
                "step_num": 3,
                "label": "Check Conditions (LINER):",
                "input_type": "regression_conditions",
                "components": [
                    {
                        "id": "slope-condition-linear",
                        "type": "select",
                        "options": [
                            {"value": "Met", "label": "Met"},
                            {"value": "Not met", "label": "Not met"},
                        ],
                        "expected": ["Not met" if "linear" in liner_violations else "Met"],
                    },
                    {
                        "id": "slope-condition-independent",
                        "type": "select",
                        "options": [
                            {"value": "Met", "label": "Met"},
                            {"value": "Not met", "label": "Not met"},
                        ],
                        "expected": ["Not met" if "independent" in liner_violations else "Met"],
                    },
                    {
                        "id": "slope-condition-normal",
                        "type": "select",
                        "options": [
                            {"value": "Met", "label": "Met"},
                            {"value": "Not met", "label": "Not met"},
                        ],
                        "expected": ["Not met" if "normal" in liner_violations else "Met"],
                    },
                    {
                        "id": "slope-condition-equal-variance",
                        "type": "select",
                        "options": [
                            {"value": "Met", "label": "Met"},
                            {"value": "Not met", "label": "Not met"},
                        ],
                        "expected": ["Not met" if "equal_variance" in liner_violations else "Met"],
                    },
                    {
                        "id": "slope-condition-random",
                        "type": "select",
                        "options": [
                            {"value": "Met", "label": "Met"},
                            {"value": "Not met", "label": "Not met"},
                        ],
                        "expected": ["Not met" if "random" in liner_violations else "Met"],
                    },
                ],
                "rows": [
                    {"label": "Linear relationship", "component": "slope-condition-linear"},
                    {"label": "Independent observations (10% check: n ≤ 0.10N)", "component": "slope-condition-independent"},
                    {"label": "Normal residuals", "component": "slope-condition-normal"},
                    {"label": "Equal variance", "component": "slope-condition-equal-variance"},
                    {"label": "Random sample", "component": "slope-condition-random"},
                ],
                "hint": "Use the prompt’s sample design, population size (n ≤ 0.10N), and residual diagnostics to evaluate each LINER condition.",
            },
            {
                "step_num": 4,
                "label": "Degrees of Freedom and Test Statistic:",
                "input_type": "slope_test_statistic",
                "components": [
                    {
                        "id": "slope-test-df",
                        "type": "number",
                        "input_type": "number",
                        "placeholder": "df",
                        "expected": [df],
                        "tolerance": 0.01,
                    },
                    {
                        "id": "slope-test-statistic",
                        "type": "number",
                        "input_type": "math",
                        "math_symbols": ["sqrt", "frac", "parens"],
                        "placeholder": "t",
                        "expected": [test_statistic],
                        "tolerance": 0.02,
                    },
                ],
                "rows": [
                    {"formula": r"\(df=n-2=\)", "component": "slope-test-df"},
                    {
                        "formula": rf"\(t=\frac{{{slope_symbol}}}{{SE_{{{slope_symbol}}}}}=\)",
                        "component": "slope-test-statistic",
                    },
                ],
                "hint": rf"Calculate \(df=n-2\) and \(t=\frac{{{slope_symbol}}}{{SE_{{{slope_symbol}}}}}\).",
            },
            {
                "step_num": 5,
                "label": "P-Value Calculation & Interpretation:",
                "input_type": "cloze",
                "components": [
                    {
                        "id": "stage-pval",
                        "type": "number",
                        "input_type": "number",
                        "placeholder": "P-value",
                        "expected": [p_value],
                        "tolerance": 0.005,
                    },
                    {
                        "id": "slope-test-assumption",
                        "type": "select",
                        "options": [
                            {"value": "H₀ is true", "label": "H₀ is true"},
                            {
                                "value": "there is no linear relationship",
                                "label": "there is no linear relationship",
                            },
                        ],
                        "expected": [expected_assumption],
                    },
                ],
                "parts": [
                    "Assuming that ",
                    {"component": "slope-test-assumption"},
                    ", the probability of obtaining an estimated slope ",
                    (
                        "as large or larger than observed"
                        if direction == ">"
                        else "as small or smaller than observed"
                        if direction == "<"
                        else "as extreme or more extreme than observed"
                    ),
                    " purely by chance is approximately ",
                    {"component": "stage-pval"},
                    ".",
                ],
                "hint": (
                    rf"Use the {('upper' if direction == '>' else 'lower' if direction == '<' else 'two-sided')} tail area under the \(t_{{{df}}}\) distribution."
                ),
            },
            {
                "step_num": 6,
                "label": "AP-Style Conclusion:",
                "input_type": "cloze",
                "components": [
                    {
                        "id": "decision-p-value",
                        "type": "number",
                        "input_type": "number",
                        "placeholder": "P-value",
                        "expected": [p_value],
                        "tolerance": 0.005,
                    },
                    {
                        "id": "decision-alpha",
                        "type": "number",
                        "input_type": "number",
                        "placeholder": "α",
                        "expected": [alpha],
                        "tolerance": 0.00001,
                    },
                    {
                        "id": "p-val-op",
                        "type": "select",
                        "options": [
                            {"value": "≤", "label": "less than or equal to"},
                            {"value": ">", "label": "greater than"},
                        ],
                        "expected": [expected_pval_op],
                    },
                    {
                        "id": "conclusion-decision",
                        "type": "select",
                        "options": [
                            {"value": "reject H₀", "label": "reject H₀"},
                            {
                                "value": "fail to reject H₀",
                                "label": "fail to reject H₀",
                            },
                        ],
                        "expected": [expected_decision],
                    },
                    {
                        "id": "conclusion-evidence",
                        "type": "select",
                        "options": [
                            {"value": "is convincing", "label": "is convincing"},
                            {
                                "value": "is not convincing",
                                "label": "is not convincing",
                            },
                        ],
                        "expected": [expected_evidence],
                    },
                    {
                        "id": "slope-test-claim",
                        "type": "select",
                        "options": claim_options,
                        "expected": [expected_claim],
                    },
                ],
                "parts": [
                    "Because the P-value ( ",
                    {"component": "decision-p-value"},
                    " ) is ",
                    {"component": "p-val-op"},
                    " α = ",
                    {"component": "decision-alpha"},
                    ", we ",
                    {"component": "conclusion-decision"},
                    ". There ",
                    {"component": "conclusion-evidence"},
                    " statistical evidence that ",
                    {"component": "slope-test-claim"},
                    ".",
                ],
                "metadata": step_metadata,
                "hint": r"Compare the P-value with \(\alpha\), then state the evidence and conclusion in context.",
            },
        ],
        "solution": _solution_paragraphs(
            rf"Let \({population_slope_latex}\) be the true population slope relating "
            rf"{explanatory} to {response}. "
            rf"State \(H_0:{population_slope_latex}=0\) and "
            rf"\(H_a:{population_slope_latex}{alternative_symbol}0\). "
            + (
                rf"The regression conditions are met, and \(df=n-2={n}-2={df}\)."
                if not liner_violations
                else rf"LINER condition check fails ({', '.join(liner_violations)}); "
                rf"the remaining steps show the calculations with \(df=n-2={n}-2={df}\)."
            ),
            rf"The test statistic is \(t=\frac{{{slope_symbol}}}{{SE_{{{slope_symbol}}}}}="
            rf"\frac{{{slope:.3f}}}{{{standard_error:.3f}}}={test_statistic:.3f}\). "
            + (
                rf"The P-value is \(P(T_{{{df}}}\ge {test_statistic:.3f})={p_value:.4g}\)."
                if direction == ">"
                else rf"The P-value is \(P(T_{{{df}}}\le {test_statistic:.3f})={p_value:.4g}\)."
                if direction == "<"
                else rf"The P-value is \(2P(T_{{{df}}}\ge|{test_statistic:.3f}|)={p_value:.4g}\)."
            ),
            "Because the P-value is "
            + ("at most" if reject else "greater than")
            + rf" \(\alpha={alpha:g}\), "
            + expected_decision
            + f". There {expected_evidence} statistical evidence that {expected_claim}.",
        ),
        "metadata": step_metadata,
    }


def _notation_symbols(notation: str) -> Tuple[str, str]:
    if notation == "ab":
        return "a", "b"
    if notation == "b0b1":
        return "b_0", "b_1"
    raise ValueError(f"Unknown LSRL notation style: {notation}")


def _regression_summary(
    pairs: Sequence[Tuple[float, float]],
) -> Dict[str, float]:
    x_values = [pair[0] for pair in pairs]
    y_values = [pair[1] for pair in pairs]
    x_mean, x_sd, y_mean, y_sd, correlation = _sample_statistics(x_values, y_values)
    slope = correlation * y_sd / x_sd
    intercept = y_mean - slope * x_mean
    residual_sum_squares = sum(
        (y - (intercept + slope * x)) ** 2 for x, y in pairs
    )
    residual_sd = math.sqrt(residual_sum_squares / (len(pairs) - 2))
    return {
        "x_mean": x_mean,
        "correlation": correlation,
        "slope": slope,
        "intercept": intercept,
        "residual_sd": residual_sd,
    }


def _change_direction(before: float, after: float, tolerance: float = 0.001) -> str:
    if math.isclose(before, after, rel_tol=tolerance, abs_tol=tolerance):
        return "is nearly unchanged"
    return "increases" if after > before else "decreases"


def _change_slope_steepness(before: float, after: float, tolerance: float = 0.001) -> str:
    if math.isclose(abs(before), abs(after), rel_tol=tolerance, abs_tol=tolerance):
        return "is nearly unchanged"
    return "becomes steeper" if abs(after) > abs(before) else "becomes flatter"


def _influence_scatter_svg(
    pairs: Sequence[Tuple[float, float]],
    candidate: Optional[Tuple[float, float]] = None,
    x_label: str = "x",
    y_label: str = "y",
    show_line: Optional[bool] = None,
) -> str:
    width, height = 720, 390
    left, right, top, bottom = 72, 24, 28, 62
    displayed_points = [*pairs, *([candidate] if candidate is not None else [])]
    x_min = 0.0
    x_max = float(max(12, math.ceil((max(point[0] for point in displayed_points) + 1) / 4) * 4))
    y_min = 0.0
    y_max = float(max(42, math.ceil((max(point[1] for point in displayed_points) + 3) / 10) * 10))

    def point_position(x_value: float, y_value: float) -> Tuple[float, float]:
        px = left + (x_value - x_min) / (x_max - x_min) * (width - left - right)
        py = top + (y_max - y_value) / (y_max - y_min) * (height - top - bottom)
        return px, py

    base_fit = _regression_summary(pairs)
    draw_line = (candidate is not None) if show_line is None else show_line
    caption = (
        "Scatterplot of the main data set and candidate point P*"
        if candidate is not None
        else "Scatterplot of paired observations"
    )
    trend_desc = (
        "near-zero"
        if abs(base_fit["correlation"]) < 0.18
        else ("negative" if base_fit["slope"] < 0 else "positive")
    )
    aria_desc = (
        f"Scatterplot with a {trend_desc} linear data cloud and candidate point P star; "
        if candidate is not None
        else f"Scatterplot showing a {trend_desc} association across paired points; "
    )
    parts = [
        f'<figure style="max-width:{width}px;margin:12px auto;">',
        f"<figcaption>{caption}</figcaption>",
        f'<svg viewBox="0 0 {width} {height}" role="img" '
        f'aria-label="{aria_desc}horizontal axis {x_label}, vertical axis {y_label}" '
        'style="display:block;width:100%;height:auto;font-family:system-ui,sans-serif;">',
    ]
    x_tick_step = 4 if x_max > 12 else 3
    for tick in range(0, int(x_max) + 1, x_tick_step):
        px, _ = point_position(tick, y_min)
        parts.extend([
            f'<line x1="{px:.1f}" y1="{top}" x2="{px:.1f}" y2="{height-bottom}" stroke="#e2e8f0"/>',
            f'<text x="{px:.1f}" y="{height-bottom+20}" text-anchor="middle" font-size="12">{tick:g}</text>',
        ])
    y_tick_step = 10 if y_max <= 60 else 20
    for tick in range(0, int(y_max) + 1, y_tick_step):
        _, py = point_position(x_min, tick)
        parts.extend([
            f'<line x1="{left}" y1="{py:.1f}" x2="{width-right}" y2="{py:.1f}" stroke="#e2e8f0"/>',
            f'<text x="{left-12}" y="{py+4:.1f}" text-anchor="end" font-size="12">{tick:g}</text>',
        ])
    parts.extend([
        f'<line x1="{left}" y1="{height-bottom}" x2="{width-right}" y2="{height-bottom}" stroke="#334155" stroke-width="1.5"/>',
        f'<line x1="{left}" y1="{top}" x2="{left}" y2="{height-bottom}" stroke="#334155" stroke-width="1.5"/>',
        f'<text x="{(left+width-right)/2:.1f}" y="{height-12}" text-anchor="middle" font-size="13">{x_label}</text>',
        f'<text x="18" y="{(top+height-bottom)/2:.1f}" text-anchor="middle" font-size="13" '
        f'transform="rotate(-90 18 {(top+height-bottom)/2:.1f})">{y_label}</text>',
    ])
    if draw_line:
        # Clip the dashed regression line to [x_min, x_max] x [y_min, y_max] so it never pokes through axes.
        slope_val = base_fit["slope"]
        intercept_val = base_fit["intercept"]
        xs = [x_min, x_max]
        if abs(slope_val) > 1e-9:
            for y_edge in (y_min, y_max):
                x_cross = (y_edge - intercept_val) / slope_val
                if x_min <= x_cross <= x_max:
                    xs.append(x_cross)
        in_box = sorted(
            {
                (xv, intercept_val + slope_val * xv)
                for xv in xs
                if y_min - 1e-6 <= intercept_val + slope_val * xv <= y_max + 1e-6
            },
            key=lambda pt: pt[0],
        )
        if len(in_box) >= 2:
            line_start = point_position(*in_box[0])
            line_end = point_position(*in_box[-1])
            parts.append(
                f'<line x1="{line_start[0]:.1f}" y1="{line_start[1]:.1f}" '
                f'x2="{line_end[0]:.1f}" y2="{line_end[1]:.1f}" '
                'stroke="#94a3b8" stroke-width="2" stroke-dasharray="6 5"/>'
            )
    for x_value, y_value in pairs:
        px, py = point_position(x_value, y_value)
        parts.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="5" fill="#2563eb"/>')
    if candidate is not None:
        px, py = point_position(*candidate)
        label_x = px - 24 if px > width - right - 38 else px + 11
        label_y = py + 18 if py < top + 24 else py - 10
        parts.extend([
            f'<circle cx="{px:.1f}" cy="{py:.1f}" r="7" fill="#f59e0b" stroke="#92400e" stroke-width="2"/>',
            f'<text x="{label_x:.1f}" y="{label_y:.1f}" font-size="14" font-weight="700">P*</text>',
        ])
    parts.append("</svg></figure>")
    return "".join(parts)


def _influence_case(reading_difficulty: str) -> Dict[str, Any]:
    case = random.choice(("influential", "non_influential", "vertical"))
    negative_slope = random.choice((False, True))
    if case == "non_influential":
        base_pairs = [
            (2.0, 10.0), (3.0, 17.0), (4.0, 12.0),
            (5.0, 22.0), (6.0, 18.0),
        ]
    else:
        base_pairs = [
            (2.0, 11.0), (3.0, 9.0), (4.0, 13.0), (5.0, 15.0),
            (6.0, 17.0), (7.0, 17.0), (8.0, 23.0),
        ]
    pairs = [(x_value, 40.0 - y_value if negative_slope else y_value)
             for x_value, y_value in base_pairs]
    base = _regression_summary(pairs)
    if case == "influential":
        candidate_y = 20.0
        candidate = (15.0, 40.0 - candidate_y if negative_slope else candidate_y)
        classification = "High-leverage influential point"
        explanation = (
            "P* is far from the original x̄ and well off the original LSRL, so its horizontal "
            "leverage and vertical residual both affect the fit."
        )
    elif case == "vertical":
        candidate_y = 40.0
        candidate = (
            base["x_mean"],
            40.0 - candidate_y if negative_slope else candidate_y,
        )
        classification = "Vertical outlier near x̄"
        explanation = (
            "P* is near the original x̄ but far from the LSRL, so it changes the vertical center "
            "without adding horizontal leverage to the slope."
        )
    else:
        candidate_x = 14.0
        candidate = (
            candidate_x,
            base["intercept"] + base["slope"] * candidate_x,
        )
        classification = "High-leverage non-influential point"
        explanation = (
            "P* is far from the original x̄ but lies on the original LSRL, extending the linear "
            "pattern without pulling the fitted line."
        )
    combined = _regression_summary([*pairs, candidate])
    change_action = (
        "added" if reading_difficulty != "advanced" or case == "non_influential"
        else "removed"
    )
    before = base if change_action == "added" else combined
    after = combined if change_action == "added" else base
    effects = {
        "correlation": _change_direction(abs(before["correlation"]), abs(after["correlation"])),
        "slope": _change_slope_steepness(before["slope"], after["slope"]),
        "slope_numeric": _change_direction(before["slope"], after["slope"]),
        "residual_sd": _change_direction(before["residual_sd"], after["residual_sd"]),
        "intercept": _change_direction(before["intercept"], after["intercept"]),
    }
    x_label, y_label = "x", "y"
    if reading_difficulty == "advanced":
        if case == "non_influential":
            x_label, y_label = "Facility capacity (units)", "Daily throughput (units)"
            setting = "A newly opened high-capacity facility is added to an observational study."
            unit = "facility"
        elif case == "vertical":
            x_label, y_label = "Operating setting (units)", "Sensor response (units)"
            setting = "A sensor glitch at a typical operating setting is removed from a quality-control sample."
            unit = "reading"
        else:
            x_label, y_label = "Operating setting (units)", "Sensor response (units)"
            setting = "A miscalibrated sensor run at an extreme operating setting is removed from a quality-control sample."
            unit = "reading"
        action_word = "adding" if change_action == "added" else "removing"
        frame = (
            f"{setting} The blue points are the unaffected observations; amber P* is the "
            f"{unit} at ({candidate[0]:.1f}, {candidate[1]:.1f}) in the displayed units. "
            f"Compare the regression fit before and after {action_word} P*."
        )
    else:
        action_word = "adding"
        frame = (
            f"The blue points are the reference (x, y) data. Candidate P* at "
            f"({candidate[0]:.1f}, {candidate[1]:.1f}) is being considered for addition."
        )
    diagram = _influence_scatter_svg(pairs, candidate, x_label, y_label)
    direction = (
        "Negative linear trend (b < 0)"
        if base["slope"] < 0 else "Positive linear trend (b > 0)"
    )
    direction_options = [
        "Positive linear trend (b > 0)",
        "Negative linear trend (b < 0)",
    ]
    leverage_options = [
        "Far from x̄ — high horizontal leverage",
        "Near x̄ — low horizontal leverage",
    ]
    residual_options = [
        "Large vertical residual off the line",
        "Small vertical residual near the line",
    ]
    classification_options = [
        "High-leverage influential point",
        "High-leverage non-influential point",
        "Vertical outlier near x̄",
    ]
    slope_options = ["becomes steeper", "becomes flatter", "is nearly unchanged"]
    intercept_options = ["increases", "decreases", "is nearly unchanged"]
    correlation_options = ["increases", "decreases"]
    if case == "influential":
        expected_leverage = leverage_options[0]
        expected_residual = residual_options[0]
    elif case == "vertical":
        expected_leverage = leverage_options[1]
        expected_residual = residual_options[0]
    else:
        expected_leverage = leverage_options[0]
        expected_residual = residual_options[1]
    context_x = x_label.split(" (")[0].lower()
    context_y = y_label.split(" (")[0].lower()
    if case == "influential":
        geometry_takeaway = (
            "Extreme x-position and a large residual let P* pull the fitted line."
        )
        context_takeaway = (
            f"The {context_x} is extreme and the {context_y} is off trend, so P* can pull "
            "the fitted relationship."
        )
    elif case == "vertical":
        geometry_takeaway = (
            "A typical x-position limits leverage, while the large residual changes vertical fit."
        )
        context_takeaway = (
            f"The {context_x} is typical but the {context_y} is far from trend, so the observation "
            "mainly affects vertical fit."
        )
    else:
        geometry_takeaway = (
            "Extreme x-position extends the range, but a small residual keeps P* on the trend."
        )
        context_takeaway = (
            f"The new observation has an extreme {context_x} but follows the {context_y} trend, "
            "so it extends the pattern without pulling the line."
        )
    context_options = [
        context_takeaway,
        f"The {context_x} is typical and the {context_y} is far from trend, so horizontal leverage "
        "is the main reason the line moves.",
        f"The {context_x} is extreme and the {context_y} follows the trend, so the point has a large "
        "vertical residual.",
    ]
    return {
        "pairs": pairs,
        "candidate": candidate,
        "case": case,
        "negative_slope": negative_slope,
        "classification": classification,
        "explanation": explanation,
        "frame": frame,
        "diagram": diagram,
        "x_label": x_label,
        "y_label": y_label,
        "direction": direction,
        "direction_options": direction_options,
        "leverage_options": leverage_options,
        "expected_leverage": expected_leverage,
        "residual_options": residual_options,
        "expected_residual": expected_residual,
        "classification_options": classification_options,
        "slope_options": slope_options,
        "intercept_options": intercept_options,
        "correlation_options": correlation_options,
        "context_takeaway": context_takeaway,
        "geometry_takeaway": geometry_takeaway,
        "context_options": context_options,
        "effects": effects,
        "change_action": change_action,
        "action_word": action_word,
        "base": base,
        "combined": combined,
        "before": before,
        "after": after,
    }


def generate_reg_correlation_influence_problem(
    reading_difficulty: str = "standard", drill: str = "",
) -> Dict[str, Any]:
    case = _influence_case(reading_difficulty)
    prompt = f"{case['frame']}{case['diagram']}"
    if drill == "reg_influence_line":
        steps = [{
            "step_num": 1,
            "label": "Outlier Impact on Slope (b) & y-Intercept (a):",
            "input_type": "compound",
            "inputs": [
                {
                    "id": "influence-slope", "type": "select", "label": "Effect on slope b",
                    "options": [{"value": option, "label": option} for option in case["slope_options"]],
                    "expected": [case["effects"]["slope"]],
                },
                {
                    "id": "influence-intercept", "type": "select", "label": "Effect on intercept a",
                    "options": [{"value": option, "label": option} for option in case["intercept_options"]],
                    "expected": [case["effects"]["intercept"]],
                },
            ],
            "hint": f"Compare slope steepness by |b| and compare a separately. What changes after {case['action_word']} P*?",
        }]
        title = "Outlier Impact on Slope (b) & y-Intercept (a)"
    elif drill == "reg_influence_fit":
        steps = [{
            "step_num": 1,
            "label": "Outlier Impact on Correlation (r) & Residual SD (s):",
            "input_type": "compound",
            "inputs": [
                {
                    "id": "influence-r", "type": "select", "label": "Effect on |r|",
                    "options": [{"value": option, "label": option} for option in case["correlation_options"]],
                    "expected": [case["effects"]["correlation"]],
                },
                {
                    "id": "influence-residual-sd", "type": "select",
                    "label": "Effect on residual SD s",
                    "options": [{"value": option, "label": option} for option in case["intercept_options"]],
                    "expected": [case["effects"]["residual_sd"]],
                },
            ],
            "hint": f"Compare the point's horizontal position and vertical residual. How does the fit measure change after {case['action_word']} P*?",
        }]
        title = "Outlier Impact on Correlation (r) & Residual SD (s)"
    else:
        steps = [
            {
                "step_num": 1,
                "label": "Measure Horizontal Leverage & Vertical Residual:",
                "input_type": "compound",
                "inputs": [
                    {
                        "id": "influence-direction",
                        "type": "select",
                        "label": "Direction of main trend",
                        "options": [
                            {"value": value, "label": value}
                            for value in case["direction_options"]
                        ],
                        "expected": [case["direction"]],
                    },
                    {
                        "id": "influence-leverage",
                        "type": "select",
                        "label": "Horizontal distance from x̄ (Leverage)",
                        "options": [
                            {"value": value, "label": value}
                            for value in case["leverage_options"]
                        ],
                        "expected": [case["expected_leverage"]],
                    },
                    {
                        "id": "influence-residual",
                        "type": "select",
                        "label": "Vertical distance from the LSRL (Residual)",
                        "options": [
                            {"value": value, "label": value}
                            for value in case["residual_options"]
                        ],
                        "expected": [case["expected_residual"]],
                    },
                ],
                "hint": "First read the sign of the blue cloud's slope. Then compare P*'s horizontal distance from x̄ with its vertical distance from the LSRL.",
            },
            {
                "step_num": 2,
                "label": f"Classify P* & Track Changes After {case['action_word'].title()} It:",
                "input_type": "compound",
                "inputs": [
                    {
                        "id": "influence-classification", "type": "select",
                        "label": "Classification of P*",
                        "options": [{"value": option, "label": option} for option in case["classification_options"]],
                        "expected": [case["classification"]],
                    },
                    {
                        "id": "influence-slope", "type": "select",
                        "label": "Effect on slope b",
                        "options": [{"value": option, "label": option} for option in case["slope_options"]],
                        "expected": [case["effects"]["slope"]],
                    },
                    {
                        "id": "influence-intercept", "type": "select",
                        "label": "Effect on y-intercept a",
                        "options": [{"value": option, "label": option} for option in case["intercept_options"]],
                        "expected": [case["effects"]["intercept"]],
                    },
                    {
                        "id": "influence-r", "type": "select",
                        "label": "Effect on |r|",
                        "options": [{"value": option, "label": option} for option in case["correlation_options"]],
                        "expected": [case["effects"]["correlation"]],
                    },
                ],
                "hint": "Use the geometry you recorded first to classify P*. Compare slope steepness, the intercept, and the magnitude of correlation before and after the change.",
            },
            {
                "step_num": 3,
                "label": "Contextual Synthesis:",
                "input_type": "compound",
                "inputs": [
                    {
                        "id": "influence-geometry-takeaway",
                        "type": "select",
                        "label": "Why this geometry matters",
                        "options": [
                            {"value": case["geometry_takeaway"], "label": case["geometry_takeaway"]},
                            {"value": "A point's vertical residual alone creates horizontal leverage.", "label": "A point's vertical residual alone creates horizontal leverage."},
                            {"value": "A point on the fitted line always changes the slope substantially.", "label": "A point on the fitted line always changes the slope substantially."},
                        ],
                        "expected": [case["geometry_takeaway"]],
                    },
                    {
                        "id": "influence-context-takeaway",
                        "type": "select",
                        "label": "Meaning for the real-world variables",
                        "options": [
                            {"value": value, "label": value}
                            for value in case["context_options"]
                        ],
                        "expected": [case["context_takeaway"]],
                    },
                ],
                "hint": "Connect the point's position relative to x̄ and the LSRL to what its x- and y-measurements mean in this scenario.",
            },
        ]
        title = "Correlation r, Leverage & Influential Points"
    return {
        "type": drill or "reg_correlation_influence",
        "title": title,
        "prompt": prompt,
        "steps": steps,
        "metadata": {
            "case": case["case"],
            "x_mean": case["base"]["x_mean"],
            "base_correlation": case["base"]["correlation"],
            "base_slope": case["base"]["slope"],
            "base_intercept": case["base"]["intercept"],
            "base_residual_sd": case["base"]["residual_sd"],
            "slope_direction": case["direction"],
            "negative_slope": case["negative_slope"],
            "before_correlation": case["before"]["correlation"],
            "after_correlation": case["after"]["correlation"],
            "before_slope": case["before"]["slope"],
            "after_slope": case["after"]["slope"],
            "before_intercept": case["before"]["intercept"],
            "after_intercept": case["after"]["intercept"],
            "change_action": case["change_action"],
        },
        "solution": (
            f"<p>Before the change, r is approximately {case['before']['correlation']:.3f}. "
            f"P* is a {case['classification'].lower()}.</p>"
            f"<p>After {case['action_word']} P*, |r| {case['effects']['correlation']}, slope b "
            f"{case['effects']['slope']}, residual SD s {case['effects']['residual_sd']}, "
            f"and intercept a {case['effects']['intercept']}.</p>"
            f"<p>{case['explanation']}</p>"
        ),
    }


def _generate_correlation_cloud(target_r: float, count: int = 14) -> List[Tuple[float, float]]:
    """Generates a readable positive-quadrant scatterplot whose exact sample r is close to target_r."""
    xs = [round(1.0 + i * (10.0 / (count - 1)) + random.uniform(-0.25, 0.25), 2) for i in range(count)]
    x_mean = sum(xs) / count
    cx = [x - x_mean for x in xs]
    norm_x = math.sqrt(sum(v * v for v in cx))

    for _ in range(40):
        noise = [random.uniform(-1.0, 1.0) for _ in range(count)]
        n_mean = sum(noise) / count
        cn = [v - n_mean for v in noise]
        proj = sum(a * b for a, b in zip(cx, cn)) / (norm_x * norm_x)
        orth = [b - proj * a for a, b in zip(cx, cn)]
        norm_o = math.sqrt(sum(v * v for v in orth))
        if norm_o < 1e-6:
            continue
        y_center = 24.0
        y_spread = 32.0
        ys = [
            round(y_center + y_spread * (target_r * (a / norm_x) + math.sqrt(max(0.0, 1.0 - target_r * target_r)) * (b / norm_o)), 1)
            for a, b in zip(cx, orth)
        ]
        if min(ys) >= 4.0 and max(ys) <= 44.0:
            pairs = list(zip(xs, ys))
            actual_r = _regression_summary(pairs)["correlation"]
            if abs(actual_r - target_r) <= 0.04:
                return pairs

    # Deterministic fallback with guaranteed exact correlation match
    ys = [round(24.0 + 1.4 * target_r * (x - x_mean), 1) for x in xs]
    return list(zip(xs, ys))


def generate_reg_corr_estimate_problem(reading_difficulty: str = "standard") -> Dict[str, Any]:
    options = [-0.8, -0.4, 0.0, 0.4, 0.7, 0.9]
    target_r = random.choice(options)
    pairs = _generate_correlation_cloud(target_r, count=random.randint(12, 16))
    fit = _regression_summary(pairs)
    estimate = min(options, key=lambda value: abs(value - fit["correlation"]))
    if reading_difficulty == "advanced":
        if estimate < -0.15:
            frame = (
                "A sample of vehicles has paired weight (1000 lb) and fuel economy (mpg). "
                "Use the scatterplot to estimate the linear correlation."
            )
            x_label, y_label = "Vehicle weight (1000 lb)", "Fuel economy (mpg)"
        elif estimate > 0.15:
            frame = (
                "A sample of students has paired weekly study hours and quiz scores (points). "
                "Use the scatterplot to estimate the linear correlation."
            )
            x_label, y_label = "Study hours per week", "Quiz score (points)"
        else:
            frame = (
                "A sample of students has paired shoe sizes and quiz scores (points). "
                "Use the scatterplot to estimate the linear correlation."
            )
            x_label, y_label = "Shoe size", "Quiz score (points)"
    else:
        frame = "Use the coordinate scatterplot to estimate r and identify a property of correlation."
        x_label, y_label = "x", "y"
    plot = _influence_scatter_svg(pairs, x_label=x_label, y_label=y_label, show_line=False)
    strength_phrase = {
        -0.8: "strong negative linear association",
        -0.4: "weak-to-moderate negative linear association",
        0.0: "near-zero linear association (no clear linear trend)",
        0.4: "weak-to-moderate positive linear association",
        0.7: "moderate-to-strong positive linear association",
        0.9: "very strong positive linear association",
    }.get(estimate, "linear association")
    return {
        "type": "reg_corr_estimate",
        "title": "Correlation r: Estimation & Properties",
        "prompt": f"{frame}{plot}",
        "steps": [{
            "step_num": 1,
            "label": "Estimate r & Identify Its Properties:",
            "input_type": "compound",
            "inputs": [
                {
                    "id": "correlation-estimate", "type": "select",
                    "label": "Best estimate of r",
                    "options": [
                        {"value": f"{value:+.1f}", "label": f"{value:+.1f}"}
                        for value in options
                    ],
                    "expected": [f"{estimate:+.1f}"],
                },
                {
                    "id": "correlation-property", "type": "select",
                    "label": "Which statement about r is correct?",
                    "options": [
                        {"value": "r is unitless and is unchanged by positive linear rescaling or swapping x and y.", "label": "r is unitless and is unchanged by positive linear rescaling or swapping x and y."},
                        {"value": "r has the units of y and changes whenever either variable is converted to another unit.", "label": "r has the units of y and changes whenever either variable is converted to another unit."},
                        {"value": "r measures any curved relationship and changes when x and y are swapped.", "label": "r measures any curved relationship and changes when x and y are swapped."},
                    ],
                    "expected": ["r is unitless and is unchanged by positive linear rescaling or swapping x and y."],
                },
            ],
            "hint": "Use direction and closeness to a straight-line pattern to estimate r; correlation is unitless and symmetric in x and y.",
        }],
        "metadata": {"correlation": fit["correlation"]},
        "solution": (
            f"<p>The scatterplot shows a {strength_phrase} (actual r ≈ {fit['correlation']:+.2f}), "
            f"so the closest listed estimate is r ≈ {estimate:+.1f}. Correlation is unitless, unchanged by "
            "positive linear changes of scale, and symmetric when x and y are exchanged.</p>"
        ),
    }


def generate_regression_problem(
    topic: str,
    notation: str = "ab",
    reading_difficulty: str = "standard",
    apply_reading: bool = True,
) -> Dict[str, Any]:
    if reading_difficulty not in ("standard", "advanced", "challenge"):
        raise ValueError(f"Unknown reading difficulty: {reading_difficulty}")
    base_difficulty = "advanced" if reading_difficulty == "challenge" else reading_difficulty
    generators = {
        "reg_lsrl": generate_lsrl_equation_problem,
        "reg_pred_res": generate_prediction_residual_problem,
        "reg_predict_residual": generate_prediction_residual_problem,
        "reg_comp_output": generate_computer_output_problem,
        "reg_raw_data": generate_raw_data_regression_problem,
        "reg_slope_ci": generate_slope_confidence_interval,
        "reg_slope_test": generate_slope_significance_test,
        "reg_correlation_influence": generate_reg_correlation_influence_problem,
        "reg_outlier_leverage": generate_reg_correlation_influence_problem,
        "reg_influence_line": lambda reading_difficulty="standard": generate_reg_correlation_influence_problem(
            reading_difficulty, "reg_influence_line"
        ),
        "reg_influence_fit": lambda reading_difficulty="standard": generate_reg_correlation_influence_problem(
            reading_difficulty, "reg_influence_fit"
        ),
        "reg_corr_estimate": generate_reg_corr_estimate_problem,
    }
    generator = generators.get(topic)
    if generator is None:
        raise ValueError(f"Unknown linear-regression topic: {topic}")
    if topic in (
        "reg_correlation_influence", "reg_outlier_leverage", "reg_corr_estimate",
        "reg_influence_line", "reg_influence_fit",
    ):
        problem = generator(reading_difficulty=base_difficulty)
    elif topic in ("reg_lsrl", "reg_pred_res", "reg_predict_residual", "reg_raw_data", "reg_slope_ci", "reg_slope_test"):
        problem = generator(notation, reading_difficulty=base_difficulty)
    else:
        problem = generator(notation)
    return apply_reading_difficulty(problem, reading_difficulty) if apply_reading else problem
