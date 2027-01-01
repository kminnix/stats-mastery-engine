"""Canonical single source of truth for the QEDeram topic catalog and metadata.

Injected into frontend templates (/practice, /teacher, /teacher/assignments/new)
so student practice, teacher dashboard, and the assessment builder never drift.
"""

import re
from typing import Any, Dict, List, Optional

FRQ_TOPIC_MAP: Dict[str, str] = {
    "ci_prop_z": "frq_ci_prop_1samp",
    "ci_prop_z_2samp": "frq_ci_prop_2samp",
    "ci_mean_t": "frq_ci_mean_1samp",
    "ci_mean_t_2samp": "frq_ci_mean_2samp",
    "ci_matched_pairs_t": "frq_ci_matched_pairs",
    "ht_prop_z": "frq_ht_prop_1samp",
    "ht_prop_z_2samp": "frq_ht_prop_2samp",
    "ht_mean_t": "frq_ht_mean_1samp",
    "ht_mean_t_2samp": "frq_ht_mean_2samp",
    "ht_matched_pairs_t": "frq_ht_matched_pairs",
    "chi_gof": "frq_chi_gof",
    "chi_independence": "frq_chi_independence",
    "chi_homogeneity": "frq_chi_homogeneity",
    "reg_slope_ci": "frq_ci_slope",
    "reg_slope_test": "frq_ht_slope",
}

TOPIC_CATALOG: List[Dict[str, Any]] = [
    {"id": "eda_graph_single", "title": "Describing a Single Distribution (Graphs)", "topic": "Exploring One-Variable Data", "notation": "Median, IQR"},
    {"id": "eda_graph_compare", "title": "Comparing Two Distributions (Graphs)", "topic": "Exploring One-Variable Data", "notation": "Median, IQR"},
    {"id": "drill_graph_shape", "title": "Distribution Shape, Outliers & Summary Choice", "topic": "Exploring One-Variable Data", "notation": "Shape, Median, IQR"},
    {"id": "drill_graph_stats", "title": "Reading Median, IQR & Range from Graphs", "topic": "Exploring One-Variable Data", "notation": "Median, IQR, Range"},
    {"id": "drill_graph_compare", "title": "Comparing Graphs & Outlier Impact in Context", "topic": "Exploring One-Variable Data", "notation": "Quartiles, Mean, SD"},
    {"id": "eda_variables", "title": "Variable Types & Parameter vs. Statistic", "topic": "Exploring One-Variable Data", "notation": r"\mu, \bar{x}, p, \hat{p}"},
    {"id": "eda_summary", "title": "1-Variable Summary Stats, IQR & Outliers (Full)", "topic": "Exploring One-Variable Data", "notation": r"Q_1, Q_3, IQR"},
    {"id": "eda_five_num", "title": "Five-Number Summary", "topic": "Exploring One-Variable Data", "notation": r"Q_1, Q_3"},
    {"id": "eda_iqr_fences", "title": "IQR & Outlier Boundaries", "topic": "Exploring One-Variable Data", "notation": "IQR"},
    {"id": "eda_mean_sd", "title": "Sample Mean & Standard Deviation", "topic": "Exploring One-Variable Data", "notation": r"\bar{x}, s"},
    {"id": "frq_eda_graphs", "title": "FRQ: Describing & Comparing Distributions (SOCS)", "topic": "Exploring One-Variable Data", "notation": "Shape, Center, Spread, Outliers"},
    {"id": "prob_venn", "title": "Labeling Venn Diagram Regions", "topic": "Probability & Random Variables", "notation": "A only, A ∩ B, B only, Neither"},
    {"id": "prob_addition_complement", "title": "General Addition & Complement Rules", "topic": "Probability & Random Variables", "notation": r"P(A \cup B), P(A^c)"},
    {"id": "prob_twoway", "title": "Two-Way Tables & Conditional Probability (Full)", "topic": "Probability & Random Variables", "notation": r"P(A \mid B)"},
    {"id": "prob_marginal_joint", "title": "Marginal & Joint Probabilities", "topic": "Probability & Random Variables", "notation": r"P(A), P(A \cap B)"},
    {"id": "prob_conditional", "title": "Conditional Probability & Independence Check", "topic": "Probability & Random Variables", "notation": r"P(A \mid B)"},
    {"id": "prob_tree", "title": "Tree Diagrams & Conditional Probability", "topic": "Probability & Random Variables", "notation": r"P(A \cap B), P(A \mid B)", "has_levels": True},
    {"id": "prob_tree_joint", "title": "Tree Diagram: Joint Paths & Total Probability", "topic": "Probability & Random Variables", "notation": r"P(A \cap B), P(B)", "has_levels": True},
    {"id": "prob_tree_bayes", "title": "Tree Diagram: Bayes’ Rule", "topic": "Probability & Random Variables", "notation": r"P(A \mid B)", "has_levels": True},
    {"id": "prob_discrete_rv", "title": "Discrete Random Variables (E(X) & SD)", "topic": "Probability & Random Variables", "notation": r"E(X), \sigma_X"},
    {"id": "rv_transform_combine", "title": "Transforming & Combining Random Variables (Full)", "topic": "Probability & Random Variables", "notation": r"\mu, \sigma"},
    {"id": "rv_transform", "title": "Linear Transformation (a + bX)", "topic": "Probability & Random Variables", "notation": "a + bX"},
    {"id": "rv_combine", "title": "Combining Independent Random Variables (X ± Y)", "topic": "Probability & Random Variables", "notation": r"X \pm Y"},
    {"id": "prob_binom_geom", "title": "Binomial & Geometric Distributions", "topic": "Probability & Random Variables", "notation": "Binom(n, p), Geom(p)"},
    {"id": "prob_venn_full", "title": "General Probability, Venn Diagrams & Conditional Rules (Full)", "topic": "Probability & Random Variables", "notation": r"P(A \cup B), P(A \mid B)"},
    {"id": "prob_venn_cond", "title": "Conditional Probability & Independence (Venn)", "topic": "Probability & Random Variables", "notation": r"P(A \mid B)"},
    {"id": "prob_discrete_rv_missing", "title": "Discrete-RV Missing Probability", "topic": "Probability & Random Variables", "notation": "P(X = x)"},
    {"id": "prob_discrete_rv_mean", "title": "Discrete-RV Expected Value", "topic": "Probability & Random Variables", "notation": "E(X)"},
    {"id": "prob_discrete_rv_sd", "title": "Discrete-RV Standard Deviation", "topic": "Probability & Random Variables", "notation": r"\sigma_X"},
    {"id": "frq_probability", "title": "FRQ: Probability, Conditional Events & Independence", "topic": "Probability & Random Variables", "notation": r"P(A \mid B), \text{Independence}"},
    {"id": "random", "title": "All Normal Types (Mixed)", "topic": "Normal Distributions", "notation": r"\mathcal{N}(\mu, \sigma)"},
    {"id": "between", "title": "Between Bounds P(a < X < b)", "topic": "Normal Distributions", "notation": "P(a < X < b)"},
    {"id": "left_tail", "title": "Left Tail Cumulative Area", "topic": "Normal Distributions", "notation": "P(X < b)"},
    {"id": "right_tail", "title": "Right Tail Cumulative Area", "topic": "Normal Distributions", "notation": "P(X > a)"},
    {"id": "inverse", "title": "Inverse Cutoffs & Percentiles", "topic": "Normal Distributions", "notation": r"x = \mu + z\sigma"},
    {"id": "empirical_rule", "title": "Empirical Rule (68-95-99.7) & z-Score Standing", "topic": "Normal Distributions", "notation": "68-95-99.7"},
    {"id": "study_design_full", "title": "Sampling Methods, Bias & Experimental Design (Full)", "topic": "Sampling, Experiments & Sampling Distributions", "notation": "Sampling, Random Assignment"},
    {"id": "study_design_type", "title": "Identifying Sampling & Experimental Designs", "topic": "Sampling, Experiments & Sampling Distributions", "notation": "Sampling, Design"},
    {"id": "study_scope_inference", "title": "Scope of Inference (Generalization vs. Causation)", "topic": "Sampling, Experiments & Sampling Distributions", "notation": "Inference"},
    {"id": "frq_study_design", "title": "FRQ: Study Design, Bias & Scope of Inference", "topic": "Sampling, Experiments & Sampling Distributions", "notation": "Sampling, Assignment, Scope"},
    {"id": "sampling_dist", "title": "Sampling Distributions for x̄ and p̂", "topic": "Sampling, Experiments & Sampling Distributions", "notation": r"\bar{x}, \hat{p}"},
    {"id": "drill_proc_ci_prop", "title": "Naming the Procedure (Intervals for p)", "topic": "Confidence Intervals for Proportions (p)", "notation": "z-Interval"},
    {"id": "cond_check_prop", "title": "Checking Conditions for Proportions", "topic": "Confidence Intervals for Proportions (p)", "notation": "Random, 10%, Large Counts"},
    {"id": "drill_se_prop", "title": "Standard Error for Proportions", "topic": "Confidence Intervals for Proportions (p)", "notation": r"SE = \sqrt{\hat{p}(1-\hat{p})/n}"},
    {"id": "ci_prop_z", "title": "1-Sample z-Interval for Proportion", "topic": "Confidence Intervals for Proportions (p)", "notation": "p"},
    {"id": "ci_prop_z_2samp", "title": "2-Sample z-Interval for Proportions", "topic": "Confidence Intervals for Proportions (p)", "notation": "p_1 - p_2"},
    {"id": "ci_prop_cond", "title": "Checking Conditions for Proportion Intervals", "topic": "Confidence Intervals for Proportions (p)", "notation": "Conditions"},
    {"id": "ci_prop_crit_se", "title": "Critical Value (z*) & Standard Error for p", "topic": "Confidence Intervals for Proportions (p)", "notation": "z^*, SE"},
    {"id": "ci_prop_bounds", "title": "Margin of Error & Interval Bounds for p", "topic": "Confidence Intervals for Proportions (p)", "notation": "E, L, U"},
    {"id": "ci_prop_interp", "title": "Interpreting a Proportion Confidence Interval", "topic": "Confidence Intervals for Proportions (p)", "notation": "p"},
    {"id": "drill_proc_ht_prop", "title": "Naming the Procedure (Tests for p)", "topic": "Significance Tests for Proportions (p)", "notation": "z-Test"},
    {"id": "drill_hypo_prop", "title": "Stating Hypotheses for Proportions", "topic": "Significance Tests for Proportions (p)", "notation": "H_0, H_a"},
    {"id": "drill_stat_prop", "title": "Test Statistic & SE for Proportions", "topic": "Significance Tests for Proportions (p)", "notation": "SE_0, z"},
    {"id": "drill_conclusion_prop", "title": "P-Value & Conclusion for Proportions", "topic": "Significance Tests for Proportions (p)", "notation": r"p\text{-value vs. }\alpha"},
    {"id": "ht_prop_z", "title": "1-Sample z-Test for Proportion", "topic": "Significance Tests for Proportions (p)", "notation": "H_0: p = p_0"},
    {"id": "ht_prop_z_2samp", "title": "2-Sample z-Test for Proportions", "topic": "Significance Tests for Proportions (p)", "notation": "H_0: p_1 = p_2"},
    {"id": "ht_prop_cond", "title": "Checking Conditions for Proportion Tests", "topic": "Significance Tests for Proportions (p)", "notation": "Conditions"},
    {"id": "ht_prop_stat", "title": "Standard Error (SE₀) & z-Statistic for p", "topic": "Significance Tests for Proportions (p)", "notation": "SE_0, z"},
    {"id": "ht_prop_pval", "title": "P-Value & Interpretation for Proportions", "topic": "Significance Tests for Proportions (p)", "notation": "P"},
    {"id": "ht_prop_conc", "title": "Decision & Contextual Conclusion for p", "topic": "Significance Tests for Proportions (p)", "notation": r"P, \alpha"},
    {"id": "type_errors", "title": "Type I & Type II Errors and Statistical Power", "topic": "Significance Tests for Proportions (p)", "notation": r"\alpha, \beta, \text{Power}"},
    {"id": "drill_proc_ci_mean", "title": "Naming the Procedure (Intervals for μ)", "topic": "Confidence Intervals for Means (μ)", "notation": "t-Interval"},
    {"id": "cond_check_mean", "title": "Checking Conditions for Means", "topic": "Confidence Intervals for Means (μ)", "notation": "Random, 10%, Normality"},
    {"id": "drill_se_mean", "title": "Standard Error & Critical Value (t*) for Means", "topic": "Confidence Intervals for Means (μ)", "notation": r"SE = s/\sqrt{n}, t^*"},
    {"id": "ci_mean_t", "title": "1-Sample t-Interval for Mean", "topic": "Confidence Intervals for Means (μ)", "notation": r"\mu"},
    {"id": "ci_mean_t_2samp", "title": "2-Sample t-Interval for Means", "topic": "Confidence Intervals for Means (μ)", "notation": r"\mu_1 - \mu_2"},
    {"id": "drill_proc_matched_pairs", "title": "Naming the Procedure (Matched Pairs)", "topic": "Confidence Intervals for Means (μ)", "notation": "Matched Pairs t"},
    {"id": "ci_matched_pairs_t", "title": "Matched Pairs t-Interval for Mean Difference", "topic": "Confidence Intervals for Means (μ)", "notation": r"\mu_{\text{diff}}"},
    {"id": "ci_mean_cond", "title": "Checking Conditions for Mean Intervals", "topic": "Confidence Intervals for Means (μ)", "notation": "Conditions"},
    {"id": "ci_mean_crit_se", "title": "Degrees of Freedom, t* & SE for μ", "topic": "Confidence Intervals for Means (μ)", "notation": "df, t^*, SE"},
    {"id": "ci_mean_bounds", "title": "Margin of Error & Interval Bounds for μ", "topic": "Confidence Intervals for Means (μ)", "notation": "E, L, U"},
    {"id": "ci_mean_interp", "title": "Interpreting a Mean Confidence Interval", "topic": "Confidence Intervals for Means (μ)", "notation": r"\mu"},
    {"id": "drill_proc_ht_mean", "title": "Naming the Procedure (Tests for μ)", "topic": "Significance Tests for Means (μ)", "notation": "t-Test"},
    {"id": "drill_hypo_mean", "title": "Stating Hypotheses for Means", "topic": "Significance Tests for Means (μ)", "notation": "H_0, H_a"},
    {"id": "drill_stat_mean", "title": "Test Statistic & SE for Means", "topic": "Significance Tests for Means (μ)", "notation": "SE_0, t"},
    {"id": "drill_conclusion_mean", "title": "P-Value & Conclusion for Means", "topic": "Significance Tests for Means (μ)", "notation": r"p\text{-value vs. }\alpha"},
    {"id": "ht_mean_t", "title": "1-Sample t-Test for Mean", "topic": "Significance Tests for Means (μ)", "notation": r"H_0: \mu = \mu_0"},
    {"id": "ht_mean_t_2samp", "title": "2-Sample t-Test for Means", "topic": "Significance Tests for Means (μ)", "notation": r"H_0: \mu_1 = \mu_2"},
    {"id": "ht_matched_pairs_t", "title": "Matched Pairs t-Test", "topic": "Significance Tests for Means (μ)", "notation": r"H_0: \mu_{\text{diff}} = 0"},
    {"id": "ht_mean_cond", "title": "Checking Conditions for Mean Tests", "topic": "Significance Tests for Means (μ)", "notation": "Conditions"},
    {"id": "ht_mean_stat", "title": "Standard Error & t-Statistic for μ", "topic": "Significance Tests for Means (μ)", "notation": "SE, t"},
    {"id": "ht_mean_pval", "title": "P-Value & Interpretation for Means", "topic": "Significance Tests for Means (μ)", "notation": "P"},
    {"id": "ht_mean_conc", "title": "Decision & Contextual Conclusion for μ", "topic": "Significance Tests for Means (μ)", "notation": r"P, \alpha"},
    {"id": "drill_proc_chi_square", "title": "Naming the Procedure (Chi-Square)", "topic": "Chi-Square Tests (χ²)", "notation": "Chi-Square Tests"},
    {"id": "chi_gof", "title": "Chi-Square Goodness-of-Fit Test", "topic": "Chi-Square Tests (χ²)", "notation": "df = k - 1"},
    {"id": "chi_independence", "title": "Chi-Square Test for Independence", "topic": "Chi-Square Tests (χ²)", "notation": "df = (r-1)(c-1)"},
    {"id": "chi_homogeneity", "title": "Chi-Square Test for Homogeneity", "topic": "Chi-Square Tests (χ²)", "notation": "df = (r-1)(c-1)"},
    {"id": "chi_step_hypo", "title": "Stating Chi-Square Hypotheses", "topic": "Chi-Square Tests (χ²)", "notation": "H_0, H_a"},
    {"id": "chi_step_cond", "title": "Chi-Square Conditions & Minimum Expected Count", "topic": "Chi-Square Tests (χ²)", "notation": "E_{min}"},
    {"id": "chi_step_df", "title": "Chi-Square Degrees of Freedom (df)", "topic": "Chi-Square Tests (χ²)", "notation": "df"},
    {"id": "chi_step_stat_pval", "title": "χ² Test Statistic & P-Value", "topic": "Chi-Square Tests (χ²)", "notation": r"\chi^2, P"},
    {"id": "chi_step_conc", "title": "Chi-Square Decision & Conclusion", "topic": "Chi-Square Tests (χ²)", "notation": r"P, \alpha"},
    {"id": "reg_lsrl", "title": "Least-Squares Regression Line (LSRL)", "topic": "Linear Regression Analysis", "notation": r"\hat{y} = b_0 + b_1x"},
    {"id": "reg_pred_res", "title": "Predictions & Residual Analysis", "topic": "Linear Regression Analysis", "notation": r"e = y - \hat{y}"},
    {"id": "reg_comp_output", "title": "Reading Regression Computer Output", "topic": "Linear Regression Analysis", "notation": "Coef, SE Coef, T, P"},
    {"id": "reg_raw_data", "title": "Regression from Raw Data Table", "topic": "Linear Regression Analysis", "notation": "Data Table → LSRL"},
    {"id": "reg_slope_ci", "title": "Confidence Interval for Population Regression Slope", "topic": "Linear Regression Analysis", "notation": r"b \pm t^*SE_b"},
    {"id": "drill_proc_slope", "title": "Naming the Procedure (Regression Slope)", "topic": "Linear Regression Analysis", "notation": "Regression t"},
    {"id": "reg_slope_test", "title": "Significance Test for Population Regression Slope", "topic": "Linear Regression Analysis", "notation": r"H_0: \beta = 0"},
    {"id": "reg_correlation_influence", "title": "Correlation r, Leverage & Influential Points", "topic": "Linear Regression Analysis", "notation": "r, b, s", "has_levels": True},
    {"id": "reg_corr_estimate", "title": "Correlation r: Estimation & Properties", "topic": "Linear Regression Analysis", "notation": "r", "has_levels": True},
    {"id": "reg_influence_line", "title": "Outlier Impact on Slope (b) & y-Intercept (a)", "topic": "Linear Regression Analysis", "notation": "b, a", "has_levels": True},
    {"id": "reg_influence_fit", "title": "Outlier Impact on Correlation (r) & Residual SD (s)", "topic": "Linear Regression Analysis", "notation": "|r|, s", "has_levels": True},
    {"id": "reg_step_slope_int", "title": "Calculating Sample Slope & Intercept", "topic": "Linear Regression Analysis", "notation": "a, b"},
    {"id": "reg_step_equation", "title": "Writing the LSRL Equation", "topic": "Linear Regression Analysis", "notation": r"\hat{y} = a + bx"},
    {"id": "reg_step_pred_res", "title": "Calculating Predicted Value & Residual", "topic": "Linear Regression Analysis", "notation": r"\hat{y}, e"},
    {"id": "reg_step_slope_stat", "title": "Slope Hypotheses & t-Statistic", "topic": "Linear Regression Analysis", "notation": "H_0, t"},
    {"id": "reg_step_slope_conc", "title": "Slope CI Bounds & Test Conclusion", "topic": "Linear Regression Analysis", "notation": r"P, \alpha"},
    {"id": "drill_proc_mixed", "title": "Capstone: Choose the Inference Procedure (All 15 Families)", "topic": "AP / MTH 245 Capstone & Mixed Review", "notation": r"z, t, \chi^2, \beta_1"},
]

ADVANCED_SUPPORTED_TOPICS: List[str] = [
    "eda_graphs", "eda_graph_single", "eda_graph_compare", "drill_graph_shape", "drill_graph_stats",
    "drill_graph_compare", "eda_variables", "eda_summary", "eda_five_num", "eda_iqr_fences", "eda_mean_sd",
    "prob_twoway", "prob_conditional", "prob_marginal_joint", "prob_discrete_rv", "prob_discrete_rv_missing",
    "prob_discrete_rv_mean", "prob_discrete_rv_sd", "empirical_rule",
    "prob_venn", "prob_venn_full", "prob_venn_cond", "type_errors",
    "study_design", "study_sampling", "study_scope", "study_design_full", "study_design_type", "study_scope_inference",
    "rv_transform_combine", "rv_transform", "rv_combine",
    "prob_binom_geom", "sampling_dist", "prob_tree", "prob_tree_joint", "prob_tree_bayes",
    "reg_correlation_influence", "reg_corr_estimate", "reg_influence_line", "reg_influence_fit",
    "random", "between", "left_tail", "right_tail", "inverse", "drill_proc_mixed",
]

TARGETED_STEP_LABELS: Dict[str, List[str]] = {
    "eda_summary": ["Five-number summary", "IQR and outlier boundaries", "Outliers and sample statistics"],
    "rv_transform_combine": ["Linear transformation", "Combining variables"],
    "prob_twoway": ["Marginal and joint probabilities", "Conditional probability", "Independence"],
    "ci_prop_z": ["Conditions", "Point estimate", "Critical value", "Margin of error", "Lower bound", "Upper bound"],
    "ci_prop_z_2samp": ["Conditions", "Point estimate", "Critical value", "Margin of error", "Lower bound", "Upper bound"],
    "ci_mean_t": ["Conditions", "Point estimate", "Critical value", "Margin of error", "Lower bound", "Upper bound"],
    "ci_mean_t_2samp": ["Conditions", "Point estimate", "Degrees of freedom", "Critical value", "Margin of error", "Lower bound", "Upper bound"],
    "ci_matched_pairs_t": ["Conditions", "Point estimate", "Critical value", "Margin of error", "Lower bound", "Upper bound"],
    "ht_prop_z": ["Parameter", "Hypotheses", "Conditions", "Sample statistic and SE", "Test statistic", "P-value", "Conclusion"],
    "ht_prop_z_2samp": ["Parameter", "Hypotheses", "Conditions", "Sample statistic and SE", "Test statistic", "P-value", "Conclusion"],
    "ht_mean_t": ["Parameter", "Hypotheses", "Conditions", "Sample statistic and SE", "Test statistic", "P-value", "Conclusion"],
    "ht_mean_t_2samp": ["Parameter", "Hypotheses", "Conditions", "Sample statistic and SE", "Test statistic", "P-value", "Conclusion"],
    "ht_matched_pairs_t": ["Parameter", "Hypotheses", "Conditions", "Sample statistic and SE", "Test statistic", "P-value", "Conclusion"],
    "chi_gof": ["Hypotheses", "Conditions", "Degrees of freedom", "Test statistic and P-value", "Conclusion"],
    "chi_independence": ["Hypotheses", "Conditions", "Degrees of freedom", "Test statistic and P-value", "Conclusion"],
    "chi_homogeneity": ["Hypotheses", "Conditions", "Degrees of freedom", "Test statistic and P-value", "Conclusion"],
    "reg_lsrl": ["Slope", "Intercept", "Regression equation"],
    "reg_pred_res": ["Prediction", "Residual", "Residual interpretation"],
    "reg_comp_output": ["Intercept and slope", "Regression equation", "Slope test statistic", "R-squared interpretation"],
    "reg_raw_data": ["Correlation and R-squared", "Slope and intercept", "Prediction and residual"],
    "reg_slope_ci": ["Degrees of freedom", "Critical value", "Margin of error", "Interval bounds"],
    "reg_slope_test": ["Parameter", "Hypotheses", "Conditions", "Test statistic", "P-value", "Conclusion"],
    "prob_discrete_rv": ["Missing probability", "Expected value", "Standard deviation"],
    "prob_binom_geom": ["Mean and standard deviation", "Probability"],
    "sampling_dist": ["Conditions", "Mean and standard error", "Probability"],
}

TOPIC_BY_ID: Dict[str, Dict[str, Any]] = {item["id"]: item for item in TOPIC_CATALOG}
TOPIC_TITLE_BY_ID: Dict[str, str] = {item["id"]: item["title"] for item in TOPIC_CATALOG}

FRQ_TOPIC_TITLES: Dict[str, str] = {
    "frq_eda_graphs": "FRQ: Describing & Comparing Distributions (SOCS)",
    "frq_study_design": "FRQ: Study Design, Bias & Scope of Inference",
    "frq_probability": "FRQ: Probability, Conditional Events & Independence",
    "frq_ci_prop_1samp": "Full FRQ: 1-Sample z-Interval for Proportion (p)",
    "frq_ci_prop_2samp": "Full FRQ: 2-Sample z-Interval for Proportions (p₁ - p₂)",
    "frq_ci_mean_1samp": "Full FRQ: 1-Sample t-Interval for Mean (μ)",
    "frq_ci_mean_2samp": "Full FRQ: 2-Sample t-Interval for Means (μ₁ - μ₂)",
    "frq_ht_prop_1samp": "Full FRQ: 1-Sample z-Test for Proportion (p)",
    "frq_ht_prop_2samp": "Full FRQ: 2-Sample z-Test for Proportions (p₁ - p₂)",
    "frq_ht_mean_1samp": "Full FRQ: 1-Sample t-Test for Mean (μ)",
    "frq_ht_mean_2samp": "Full FRQ: 2-Sample t-Test for Means (μ₁ - μ₂)",
    "frq_ci_matched_pairs": "Full FRQ: Matched Pairs t-Interval for Mean Difference (μ_diff)",
    "frq_ht_matched_pairs": "Full FRQ: Matched Pairs t-Test for Mean Difference (μ_diff)",
    "frq_chi_gof": "Full FRQ: Chi-Square Goodness-of-Fit Test",
    "frq_chi_independence": "Full FRQ: Chi-Square Test for Independence",
    "frq_chi_homogeneity": "Full FRQ: Chi-Square Test for Homogeneity",
    "frq_ci_slope": "Full FRQ: Linear Regression t-Interval for Slope (β₁)",
    "frq_ht_slope": "Full FRQ: Linear Regression t-Test for Slope (β₁)",
}

LEGACY_TOPIC_TITLES: Dict[str, str] = {
    "eda_graphs": "Comparing Two Distributions (Graphs)",
    "prob_venn_label": "Labeling Venn Diagram Regions",
    "prob_venn_union": "General Addition & Complement Rules",
    "study_design": "Sampling Methods, Bias & Experimental Design (Full)",
    "study_sampling": "Identifying Sampling & Experimental Designs",
    "study_scope": "Scope of Inference (Generalization vs. Causation)",
    "chi_two_way": "Chi-Square Test of Independence / Homogeneity",
    "ht_prop_hypo": "Stating Hypotheses for Proportions",
    "ht_mean_hypo": "Stating Hypotheses for Means",
}


def resolve_topic_title(topic_id: str) -> Optional[str]:
    """Resolves a catalog, FRQ, legacy, or targeted-step topic code into a human-readable title.

    Returns None for unrecognized codes so synthetic/custom titles are preserved.
    """
    if not isinstance(topic_id, str) or not topic_id:
        return None
    direct = (
        TOPIC_TITLE_BY_ID.get(topic_id)
        or FRQ_TOPIC_TITLES.get(topic_id)
        or LEGACY_TOPIC_TITLES.get(topic_id)
    )
    if direct:
        return direct
    match = re.match(r"^step__(.+)__(\d+)$", topic_id)
    if match:
        parent_id, raw_index = match.group(1), int(match.group(2))
        parent_title = (
            TOPIC_TITLE_BY_ID.get(parent_id)
            or FRQ_TOPIC_TITLES.get(parent_id)
            or LEGACY_TOPIC_TITLES.get(parent_id)
        )
        if parent_title:
            base_title = re.sub(r"\s*\(Full\)\s*$", "", parent_title, flags=re.IGNORECASE).strip()
            labels = TARGETED_STEP_LABELS.get(parent_id) or []
            if 1 <= raw_index <= len(labels):
                return f"{base_title} — Step {raw_index}: {labels[raw_index - 1]}"
            return f"{base_title} — Step {raw_index}"
    return None


def get_topic_catalog() -> List[Dict[str, Any]]:
    """Returns a fresh shallow copy of the canonical topic catalog."""
    return [dict(item) for item in TOPIC_CATALOG]
