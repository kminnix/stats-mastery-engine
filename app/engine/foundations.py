import math
from .seeded_rng import make_module_rng
random = make_module_rng()
from statistics import mean, median, stdev
from typing import Any, Dict, Optional

MEAN_LESS = "less than the median (skewed left or low outlier)"
MEAN_GREATER = "greater than the median (skewed right or high outlier)"
MEAN_EQUAL = "roughly equal to the median"
MEAN_EFFECT_CHOICES = [MEAN_LESS, MEAN_GREATER, MEAN_EQUAL]


def _field(field_id: str, label: str, value: float,
           tolerance: float = 0.005) -> Dict[str, Any]:
    return {
        "id": field_id, "label": label, "type": "number", "input_type": "number",
        "expected": [value], "tolerance": tolerance,
    }


def _step(number: int, label: str, fields: list[Dict[str, Any]], hint: str) -> Dict[str, Any]:
    return {"step_num": number, "label": label, "input_type": "compound", "inputs": fields, "hint": hint}


def _select_component(
    field_id: str, label: str, choices: list[str], expected: str,
) -> Dict[str, Any]:
    return {
        "id": field_id,
        "type": "select",
        "label": label,
        "options": [{"value": choice, "label": choice} for choice in choices],
        "expected": [expected],
    }


_EDA_GRAPH_SCENARIOS = [
    ("commute time", "minutes", "Morning", "Afternoon",
     "A regional employer is reviewing arrival schedules to reduce traffic congestion.", 15, 78, "right"),
    ("delivery time", "hours", "Express", "Standard",
     "A regional carrier is reviewing its shipping services before the holiday season.", 12, 74, "right"),
    ("customer satisfaction score", "points", "New customers", "Repeat customers",
     "A company is reviewing feedback following a customer-service update.", 40, 98, "left"),
    ("quiz score", "points", "Section A", "Section B",
     "An instructor is comparing assessment performance across two lecture sections.", 42, 99, "left"),
    ("waiting time", "minutes", "Weekday", "Weekend",
     "A clinic manager is auditing patient check-in wait times.", 10, 72, "right"),
    ("battery life", "hours", "Model A", "Model B",
     "An electronics lab is testing continuous video playback duration for two tablets.", 12, 70, "left"),
    ("daily study time", "minutes", "Midterm week", "Regular week",
     "An academic advisor is comparing student study logs across two weeks.", 20, 96, "right"),
    ("order processing time", "minutes", "Online", "Phone",
     "A fulfillment team is comparing turnaround times across order channels.", 12, 74, "right"),
]


def _summarize_eda_group(
    name: str,
    values: list[int],
    shape: str,
    bin_width: Optional[int] = None,
    bin_origin: Optional[int] = None,
) -> Dict[str, Any]:
    ordered = sorted(int(v) for v in values)
    middle = len(ordered) // 2
    q1 = median(ordered[:middle])
    q3 = median(ordered[middle + 1:])
    med = median(ordered)
    iqr = q3 - q1
    rng = ordered[-1] - ordered[0]
    mu = round(mean(ordered), 2)
    sd = round(stdev(ordered), 2)
    lower = q1 - 1.5 * iqr
    upper = q3 + 1.5 * iqr
    outliers = [value for value in ordered if value < lower or value > upper]
    non_outliers = [value for value in ordered if lower <= value <= upper]
    low, high = non_outliers[0], non_outliers[-1]
    summary: Dict[str, Any] = {
        "name": name,
        "values": ordered,
        "shape": shape,
        "q1": q1,
        "q3": q3,
        "median": med,
        "iqr": iqr,
        "range": rng,
        "mean": mu,
        "sd": sd,
        "outliers": outliers,
        "low": low,
        "high": high,
    }
    if bin_width is not None and bin_origin is not None:
        med_bin_low = bin_origin + ((int(med) - bin_origin) // bin_width) * bin_width
        min_bin_low = bin_origin + ((ordered[0] - bin_origin) // bin_width) * bin_width
        max_bin_low = bin_origin + ((ordered[-1] - bin_origin) // bin_width) * bin_width
        summary["bin_width"] = bin_width
        summary["bin_origin"] = bin_origin
        summary["median_bin_low"] = med_bin_low
        summary["min_bin_low"] = min_bin_low
        summary["max_bin_low"] = max_bin_low
        summary["max_bin_upper"] = max_bin_low + bin_width
        summary["max_possible_range"] = (max_bin_low + bin_width) - min_bin_low
    return summary


def _eda_group_valid(group: Dict[str, Any], min_gap: int) -> bool:
    values = group["values"]
    if len(values) < 15 or len(values) % 2 == 0 or group["iqr"] < 2 or group["sd"] <= 0:
        return False
    shape = group["shape"]
    if shape == "Roughly symmetric":
        if group["outliers"]:
            return False
        if abs(group["mean"] - group["median"]) > max(0.55, 0.14 * group["sd"]):
            return False
        if abs((group["q3"] - group["median"]) - (group["median"] - group["q1"])) > max(1, 0.25 * group["iqr"]):
            return False
        if abs((group["high"] - group["q3"]) - (group["q1"] - group["low"])) > max(2, 0.35 * group["iqr"]):
            return False
        return True
    if len(group["outliers"]) != 1:
        return False
    outlier = group["outliers"][0]
    if shape == "Skewed right":
        return (
            outlier > group["high"]
            and (outlier - group["high"]) >= min_gap
            and group["mean"] > group["median"] + max(0.45, 0.18 * group["sd"])
            and (group["high"] - group["median"]) > (group["median"] - group["low"])
            and stdev(values[:-1]) < stdev(values)
        )
    if shape == "Skewed left":
        return (
            outlier < group["low"]
            and (group["low"] - outlier) >= min_gap
            and group["mean"] < group["median"] - max(0.45, 0.18 * group["sd"])
            and (group["median"] - group["low"]) > (group["high"] - group["median"])
            and stdev(values[1:]) < stdev(values)
        )
    return False


def _mirror_values(values: list[int], pivot: int) -> list[int]:
    return sorted(pivot - value for value in values)


def _build_dotplot_pair(low_bound: int, high_bound: int, skew_dir: str) -> tuple[list[int], list[int]]:
    sym_templates = [
        [1, 2, 3, 5, 3, 2, 1],          # n=17
        [1, 1, 3, 5, 3, 1, 1],          # n=15
        [1, 2, 4, 5, 4, 2, 1],          # n=19
        [1, 2, 3, 4, 4, 3, 2, 1, 1],    # n=21 (slight natural jitter)
        [1, 1, 2, 4, 5, 4, 2, 1, 1],    # n=21
    ]
    skew_templates = [
        ([2, 4, 4, 3, 2, 1, 0, 1], 5),          # n=17+1=18? wait keep odd total: sum=17 -> +1 outlier = 18; use even main!
        ([2, 4, 4, 3, 2, 1], 4),                # main=16, +1=17
        ([1, 4, 4, 3, 2, 1, 1], 4),             # main=16, +1=17
        ([2, 4, 5, 3, 2, 1, 1], 5),             # main=18, +1=19
        ([1, 3, 4, 3, 2, 1], 4),                # main=14, +1=15
        ([2, 5, 4, 3, 2, 2], 5),                # main=18, +1=19
        ([2, 4, 5, 4, 2, 2, 1], 5),             # main=20, +1=21
    ]
    valid_skew_templates = [item for item in skew_templates if sum(item[0]) % 2 == 0]
    for _ in range(40):
        sym_counts = list(random.choice(sym_templates))
        skew_counts, base_gap = random.choice(valid_skew_templates)
        skew_counts = list(skew_counts)

        # Build right-skewed main cluster with realistic spacing (1 or 2 unit spread)
        skew_origin = random.randint(low_bound, max(low_bound, min(low_bound + 18, high_bound - 24)))
        skew_vals: list[int] = []
        for offset, count in enumerate(skew_counts):
            skew_vals.extend([skew_origin + offset] * count)
        # Stretch the upper tail slightly for natural skewness
        skew_vals[-1] += random.choice([1, 2])
        if len(skew_vals) >= 4:
            skew_vals[-2] += random.choice([0, 1])
        skew_vals.sort()
        mid = len(skew_vals) // 2
        q1_est = median(skew_vals[:mid])
        q3_est = median(skew_vals[mid:])
        iqr_est = max(2, q3_est - q1_est)
        gap = max(base_gap, int(math.ceil(q3_est + 1.5 * iqr_est)) - skew_vals[-1] + random.choice([1, 2]))
        gap = max(4, min(gap, 8))
        outlier = max(skew_vals[-1] + gap, int(math.floor(q3_est + 1.5 * iqr_est)) + 2)
        skew_vals.append(outlier)

        # Build unimodal mound-shaped symmetric cluster shifted above the skewed cluster
        sym_step = random.choice([1, 2])
        sym_span = (len(sym_counts) - 1) * sym_step
        sym_origin = skew_origin + random.randint(5, 8)
        sym_vals: list[int] = []
        for offset, count in enumerate(sym_counts):
            sym_vals.extend([sym_origin + offset * sym_step] * count)
        if sym_vals[-1] > high_bound + 6 or skew_vals[-1] > high_bound + 6:
            shift = max(sym_vals[-1], skew_vals[-1]) - high_bound
            skew_vals = [v - shift for v in skew_vals]
            sym_vals = [v - shift for v in sym_vals]

        if skew_dir == "left":
            pivot = max(skew_vals[-1], sym_vals[-1]) + low_bound
            if pivot < 2 * low_bound + 10:
                pivot = high_bound + low_bound
            skew_vals = _mirror_values(skew_vals, pivot)
            sym_vals = _mirror_values(sym_vals, pivot)

        if min(skew_vals[0], sym_vals[0]) < 1:
            bump = 1 - min(skew_vals[0], sym_vals[0])
            skew_vals = [v + bump for v in skew_vals]
            sym_vals = [v + bump for v in sym_vals]

        g_skew = _summarize_eda_group("A", skew_vals, "Skewed left" if skew_dir == "left" else "Skewed right")
        g_sym = _summarize_eda_group("B", sym_vals, "Roughly symmetric")
        dominates = (
            all(g_sym[k] > g_skew[k] for k in ("q1", "median", "q3"))
            or all(g_skew[k] > g_sym[k] for k in ("q1", "median", "q3"))
        )
        if _eda_group_valid(g_skew, min_gap=3) and _eda_group_valid(g_sym, min_gap=3) and dominates and abs(g_sym["iqr"] - g_skew["iqr"]) >= 1.5:
            return skew_vals, sym_vals

    # Guaranteed realistic mounded fallback (never flat uniform)
    skew_vals = [18, 18, 19, 19, 19, 19, 20, 20, 20, 20, 21, 21, 21, 22, 22, 24, 30]
    sym_vals = [22, 23, 23, 24, 24, 24, 25, 25, 25, 25, 25, 26, 26, 26, 27, 27, 28]
    if skew_dir == "left":
        skew_vals = _mirror_values(skew_vals, 100)
        sym_vals = _mirror_values(sym_vals, 100)
    return skew_vals, sym_vals


def _sample_stem_leaves(stem: int, count: int, low_digit: int = 0, high_digit: int = 9) -> list[int]:
    digits = sorted(random.randint(low_digit, high_digit) for _ in range(count))
    return [stem * 10 + d for d in digits]


def _build_stemplot_pair(low_bound: int, high_bound: int, skew_dir: str) -> tuple[list[int], list[int]]:
    min_stem = max(1, low_bound // 10)
    max_stem = min(9, high_bound // 10)
    if max_stem - min_stem < 5:
        min_stem, max_stem = 2, 8

    # Profiles across 5–6 stems with <= 6 leaves per stem (clear mound / skew + empty gap stem)
    sym_profiles = [
        [2, 3, 5, 3, 2],       # n=15, 5 stems
        [1, 4, 5, 4, 1],       # n=15, 5 stems
        [2, 4, 5, 4, 2],       # n=17, 5 stems
        [1, 3, 5, 5, 3, 2],    # n=19, 6 stems
    ]
    skew_profiles = [
        [5, 5, 3, 1],          # main=14 + 1 outlier = 15, + empty gap stem -> 6 stems
        [4, 5, 3, 2],          # main=14 + 1 outlier = 15
        [5, 5, 4, 2],          # main=16 + 1 outlier = 17
        [4, 6, 4, 2],          # main=16 + 1 outlier = 17
        [5, 6, 4, 2, 1],       # main=18 + 1 outlier = 19 -> 7 stems with gap
    ]

    for _ in range(60):
        base_stem = random.randint(min_stem, max(min_stem, max_stem - 5))
        s_prof = random.choice(skew_profiles)
        skew_vals: list[int] = []
        for idx, cnt in enumerate(s_prof):
            if idx == 0:
                skew_vals.extend(_sample_stem_leaves(base_stem + idx, cnt, 1, 9))
            elif idx == len(s_prof) - 1:
                skew_vals.extend(_sample_stem_leaves(base_stem + idx, cnt, 0, 5))
            else:
                skew_vals.extend(_sample_stem_leaves(base_stem + idx, cnt, 0, 9))
        skew_vals.sort()
        mid = len(skew_vals) // 2
        q1_est = median(skew_vals[:mid])
        q3_est = median(skew_vals[mid:])
        iqr_est = max(6, q3_est - q1_est)
        fence = q3_est + 1.5 * iqr_est
        # Leave at least one completely empty gap stem before the outlier
        outlier_stem = max(base_stem + len(s_prof) + 1, int(fence // 10))
        if outlier_stem > 9:
            continue
        min_leaf = max(2, int(math.ceil(fence - outlier_stem * 10)) + 1) if outlier_stem == int(fence // 10) else 2
        if min_leaf > 9:
            outlier_stem += 1
            if outlier_stem > 9:
                continue
            outlier_leaf = random.randint(1, 6)
        else:
            outlier_leaf = random.randint(min_leaf, 9)
        outlier_val = outlier_stem * 10 + outlier_leaf
        if outlier_val <= fence + 2 or outlier_val - skew_vals[-1] < 12:
            continue
        skew_vals.append(outlier_val)

        # Build symmetric mound across 5–6 stems shifted above skewed median
        sym_prof = random.choice(sym_profiles)
        sym_start = min(9 - len(sym_prof) + 1, base_stem + random.choice([1, 2]))
        if sym_start < 1 or sym_start + len(sym_prof) - 1 > 9:
            continue
        sym_vals: list[int] = []
        center_idx = len(sym_prof) // 2
        for idx, cnt in enumerate(sym_prof):
            if idx == 0:
                sym_vals.extend(_sample_stem_leaves(sym_start + idx, cnt, 4, 9))
            elif idx == len(sym_prof) - 1:
                sym_vals.extend(_sample_stem_leaves(sym_start + idx, cnt, 0, 5))
            elif idx == center_idx:
                sym_vals.extend(_sample_stem_leaves(sym_start + idx, cnt, 2, 7))
            else:
                sym_vals.extend(_sample_stem_leaves(sym_start + idx, cnt, 1, 8))
        sym_vals.sort()

        if skew_dir == "left":
            pivot = 109
            skew_vals = _mirror_values(skew_vals, pivot)
            sym_vals = _mirror_values(sym_vals, pivot)
            if min(skew_vals[0], sym_vals[0]) < 10 or max(skew_vals[-1], sym_vals[-1]) > 99:
                continue

        g_skew = _summarize_eda_group("A", skew_vals, "Skewed left" if skew_dir == "left" else "Skewed right")
        g_sym = _summarize_eda_group("B", sym_vals, "Roughly symmetric")
        dominates = (
            all(g_sym[k] > g_skew[k] for k in ("q1", "median", "q3"))
            or all(g_skew[k] > g_sym[k] for k in ("q1", "median", "q3"))
        )
        skew_stems = {v // 10 for v in skew_vals}
        sym_stems = {v // 10 for v in sym_vals}
        max_skew_leaf_count = max(sum(1 for v in skew_vals if v // 10 == s) for s in skew_stems)
        max_sym_leaf_count = max(sum(1 for v in sym_vals if v // 10 == s) for s in sym_stems)
        if (
            len(skew_stems) >= 4
            and len(sym_stems) >= 4
            and max_skew_leaf_count <= 6
            and max_sym_leaf_count <= 6
            and _eda_group_valid(g_skew, min_gap=10)
            and _eda_group_valid(g_sym, min_gap=10)
            and dominates
            and abs(g_sym["iqr"] - g_skew["iqr"]) >= 4
        ):
            return skew_vals, sym_vals

    # Guaranteed multi-stem fallback (5–6 stems, <= 5 leaves per stem, empty gap stem)
    skew_vals = [21, 22, 24, 25, 27, 30, 31, 33, 35, 38, 41, 44, 46, 52, 74]
    sym_vals = [36, 38, 41, 44, 46, 48, 51, 53, 55, 57, 59, 62, 64, 66, 68, 71, 73]
    if skew_dir == "left":
        skew_vals = _mirror_values(skew_vals, 105)
        sym_vals = _mirror_values(sym_vals, 105)
    return skew_vals, sym_vals


def _values_from_five_num(low: int, q1: int, med: int, q3: int, high: int, outlier: Optional[int] = None) -> list[int]:
    """Build an n=19 (odd) dataset whose exact five-number summary + optional outlier match the inputs."""
    # Half size = 9; median of lower 9 is index 4 (5th element) = q1; median of upper 9 is index 4 = q3.
    def interp(a: int, b: int, k: int) -> list[int]:
        return [int(round(a + (b - a) * (i + 1) / (k + 1))) for i in range(k)]

    if outlier is not None and outlier > high:
        # Upper 9: 4 values in [med..q3], q3, 3 values in [q3..high] ending at high, plus outlier
        lower_half = [low] + interp(low, q1, 3) + [q1] + interp(q1, med, 4)
        upper_half = interp(med, q3, 4) + [q3] + interp(q3, high, 2) + [high, outlier]
    elif outlier is not None and outlier < low:
        lower_half = [outlier, low] + interp(low, q1, 2) + [q1] + interp(q1, med, 4)
        upper_half = interp(med, q3, 4) + [q3] + interp(q3, high, 3) + [high]
    else:
        lower_half = [low] + interp(low, q1, 3) + [q1] + interp(q1, med, 4)
        upper_half = interp(med, q3, 4) + [q3] + interp(q3, high, 3) + [high]
    return sorted(lower_half + [med] + upper_half)


def _build_boxplot_pair(low_bound: int, high_bound: int, skew_dir: str) -> tuple[list[int], list[int]]:
    even_low = low_bound + (low_bound % 2)
    even_high = high_bound - (high_bound % 2)
    for _ in range(50):
        # Right-skewed five-number summary on clean even-integer gridlines
        base = random.randrange(even_low, max(even_low + 2, min(even_low + 16, even_high - 36)), 2)
        left_w = random.choice([4, 6])
        left_b = random.choice([2, 4])
        right_b = left_b + random.choice([4, 6])
        right_w = left_w + random.choice([4, 6, 8])
        low = base
        q1 = low + left_w
        med = q1 + left_b
        q3 = med + right_b
        iqr = q3 - q1
        high = q3 + right_w
        if high > q3 + 1.5 * iqr - 2:
            high = int(q3 + 1.5 * iqr) - 2
            high -= high % 2
        if high - q3 <= q1 - low:
            continue
        fence = q3 + 1.5 * iqr
        outlier = int(math.ceil(fence / 2.0) * 2) + random.choice([4, 6])
        if outlier - high < 6:
            outlier = high + 6
            outlier += outlier % 2
        skew_vals = _values_from_five_num(low, q1, med, q3, high, outlier)

        # Symmetric five-number summary shifted clearly above skewed group with distinct IQR
        sym_half_iqr = random.choice([h for h in (4, 6, 8, 10) if abs(2 * h - iqr) >= 4])
        sym_whisker = random.choice([6, 8, 10])
        sym_med = med + random.choice([10, 12, 14])
        sym_q1 = sym_med - sym_half_iqr
        sym_q3 = sym_med + sym_half_iqr
        sym_low = sym_q1 - sym_whisker
        sym_high = sym_q3 + sym_whisker
        sym_vals = _values_from_five_num(sym_low, sym_q1, sym_med, sym_q3, sym_high)

        if skew_dir == "left":
            pivot = max(skew_vals[-1], sym_vals[-1]) + even_low
            pivot += pivot % 2
            skew_vals = _mirror_values(skew_vals, pivot)
            sym_vals = _mirror_values(sym_vals, pivot)

        g_skew = _summarize_eda_group("A", skew_vals, "Skewed left" if skew_dir == "left" else "Skewed right")
        g_sym = _summarize_eda_group("B", sym_vals, "Roughly symmetric")
        dominates = (
            all(g_sym[k] > g_skew[k] for k in ("q1", "median", "q3"))
            or all(g_skew[k] > g_sym[k] for k in ("q1", "median", "q3"))
        )
        if _eda_group_valid(g_skew, min_gap=6) and _eda_group_valid(g_sym, min_gap=6) and dominates and abs(g_sym["iqr"] - g_skew["iqr"]) >= 4:
            return skew_vals, sym_vals

    skew_vals = _values_from_five_num(16, 20, 24, 30, 42, 50)
    sym_vals = _values_from_five_num(22, 30, 38, 46, 54)
    if skew_dir == "left":
        skew_vals = _mirror_values(skew_vals, 96)
        sym_vals = _mirror_values(sym_vals, 96)
    return skew_vals, sym_vals


def _populate_bin(bin_low: int, bin_width: int, count: int, position: str = "spread") -> list[int]:
    if count <= 0:
        return []
    if position == "high":
        return [bin_low + bin_width - 1 - (i % 2) for i in range(count)]
    if position == "low":
        return [bin_low + (i % 2) for i in range(count)]
    if count == 1:
        return [bin_low + bin_width // 2]
    return [bin_low + int(round((bin_width - 1) * i / max(1, count - 1))) for i in range(count)]


def _build_histogram_pair(low_bound: int, high_bound: int, skew_dir: str) -> tuple[list[int], list[int], int, int]:
    bin_width = 5
    origin = (low_bound // bin_width) * bin_width
    max_origin = max(origin, ((high_bound - 45) // bin_width) * bin_width)
    origin_choices = list(range(origin, max_origin + 1, bin_width)) or [origin]
    # Realistic unimodal bell-curve bin counts across tight (5-bin) and wider (7- to 9-bin) shapes (odd n)
    sym_profiles = [
        [2, 6, 9, 6, 2],                 # n=25, narrow bell (IQR ~ 6)
        [1, 5, 9, 5, 1],                 # n=21, narrow bell (IQR ~ 5.5)
        [2, 4, 5, 7, 5, 4, 2],           # n=29, wider bell (IQR ~ 13)
        [2, 4, 6, 7, 6, 4, 2],           # n=31, wider bell (IQR ~ 13)
        [1, 2, 4, 5, 7, 5, 4, 2, 1],     # n=31, broad bell (IQR ~ 14)
        [2, 3, 5, 6, 7, 6, 5, 3, 2],     # n=39, broad bell (IQR ~ 15)
    ]
    # Realistic skewed profiles with clear left/right peak, tapering tail, 2 empty gap bins, and isolated outlier
    skew_profiles = [
        [7, 10, 5, 3, 1, 0, 0, 1],       # n=27, 8 bins
        [6, 9, 6, 3, 2, 0, 0, 0, 1],     # n=27, 9 bins
        [5, 9, 7, 4, 2, 1, 0, 0, 1],     # n=29, 9 bins
        [6, 10, 7, 4, 2, 1, 0, 0, 1],    # n=31, 9 bins
        [7, 11, 6, 3, 1, 0, 0, 1],       # n=29, 8 bins
        [8, 10, 6, 3, 1, 0, 0, 0, 1],    # n=29, 9 bins
    ]

    for _ in range(50):
        base_origin = random.choice(origin_choices)
        s_prof = random.choice(skew_profiles)
        skew_vals: list[int] = []
        for idx, count in enumerate(s_prof):
            pos = "high" if idx == len(s_prof) - 1 else "spread"
            skew_vals.extend(_populate_bin(base_origin + idx * bin_width, bin_width, count, pos))
        skew_vals.sort()

        sym_prof = random.choice(sym_profiles)
        sym_shift_bins = random.choice([2, 3])
        sym_vals: list[int] = []
        for idx, count in enumerate(sym_prof):
            sym_vals.extend(_populate_bin(base_origin + (idx + sym_shift_bins) * bin_width, bin_width, count, "spread"))
        sym_vals.sort()

        if skew_dir == "left":
            max_edge = base_origin + max(len(s_prof), len(sym_prof) + sym_shift_bins) * bin_width
            pivot = max_edge + base_origin - 1
            skew_vals = _mirror_values(skew_vals, pivot)
            sym_vals = _mirror_values(sym_vals, pivot)
            min_edge = (min(skew_vals[0], sym_vals[0]) // bin_width) * bin_width
        else:
            min_edge = base_origin

        g_skew = _summarize_eda_group("A", skew_vals, "Skewed left" if skew_dir == "left" else "Skewed right", bin_width, min_edge)
        g_sym = _summarize_eda_group("B", sym_vals, "Roughly symmetric", bin_width, min_edge)
        dominates = (
            all(g_sym[k] > g_skew[k] for k in ("q1", "median", "q3"))
            or all(g_skew[k] > g_sym[k] for k in ("q1", "median", "q3"))
        )
        if (
            _eda_group_valid(g_skew, min_gap=bin_width)
            and _eda_group_valid(g_sym, min_gap=bin_width)
            and dominates
            and g_skew["median_bin_low"] != g_sym["median_bin_low"]
            and abs(g_sym["iqr"] - g_skew["iqr"]) >= 3
        ):
            return skew_vals, sym_vals, bin_width, min_edge

    # Guaranteed realistic multi-unit histogram fallback
    base_origin = origin
    s_prof = [5, 9, 7, 4, 2, 1, 0, 0, 1]
    sym_prof = [2, 4, 5, 7, 5, 4, 2]
    skew_vals = [v for i, c in enumerate(s_prof) for v in _populate_bin(base_origin + i * 5, 5, c, "high" if i == len(s_prof) - 1 else "spread")]
    sym_vals = [v for i, c in enumerate(sym_prof) for v in _populate_bin(base_origin + (i + 2) * 5, 5, c, "spread")]
    if skew_dir == "left":
        pivot = (base_origin + 9 * 5) + base_origin - 1
        skew_vals = _mirror_values(skew_vals, pivot)
        sym_vals = _mirror_values(sym_vals, pivot)
        base_origin = (min(skew_vals[0], sym_vals[0]) // 5) * 5
    return sorted(skew_vals), sorted(sym_vals), 5, base_origin


def _eda_graph_visual(groups: list[Dict[str, Any]], graph_type: str, unit: str) -> str:
    if graph_type == "stemplot":
        stems = [value // 10 for group in groups for value in group["values"]]
        min_stem, max_stem = min(stems), max(stems)
        key_value = groups[-1]["values"][0]
        if len(groups) == 1:
            rows = []
            for stem in range(min_stem, max_stem + 1):
                leaves = " ".join(str(value % 10) for value in groups[0]["values"] if value // 10 == stem)
                rows.append(
                    f'<tr>'
                    f'<th scope="row" style="text-align: right; padding: 2px 10px 2px 4px; border-right: 2px solid #334155;">{stem}</th>'
                    f'<td style="text-align: left; padding: 2px 4px 2px 10px; letter-spacing: 0.08em;">{leaves}</td>'
                    f'</tr>'
                )
            return (
                '<figure><figcaption>Stem-and-leaf plot</figcaption>'
                '<table style="border-collapse: collapse; font-family: monospace; font-size: 0.95rem;">'
                f'<thead><tr><th style="text-align: right; padding: 2px 10px 4px 4px; border-right: 2px solid #334155; border-bottom: 1px solid #94a3b8;">Stem</th>'
                f'<th style="text-align: left; padding: 2px 4px 4px 10px; border-bottom: 1px solid #94a3b8;">{groups[0]["name"]}</th></tr></thead>'
                f'<tbody>{"".join(rows)}</tbody></table>'
                f'<p>Key: {key_value // 10} | {key_value % 10} = {key_value} {unit}; '
                'each leaf is one observation.</p></figure>'
            )
        rows = []
        for stem in range(min_stem, max_stem + 1):
            left_leaves = " ".join(reversed([str(value % 10) for value in groups[0]["values"] if value // 10 == stem]))
            right_leaves = " ".join(str(value % 10) for value in groups[1]["values"] if value // 10 == stem)
            rows.append(
                f'<tr>'
                f'<td style="text-align: right; padding: 2px 10px 2px 4px; letter-spacing: 0.08em;">{left_leaves}</td>'
                f'<th scope="row" style="text-align: center; padding: 2px 10px; border-left: 2px solid #334155; border-right: 2px solid #334155;">{stem}</th>'
                f'<td style="text-align: left; padding: 2px 4px 2px 10px; letter-spacing: 0.08em;">{right_leaves}</td>'
                f'</tr>'
            )
        return (
            '<figure><figcaption>Back-to-back stem-and-leaf plot</figcaption>'
            '<table style="border-collapse: collapse; font-family: monospace; font-size: 0.95rem;">'
            f'<thead><tr><th style="text-align: right; padding: 2px 10px 4px 4px; border-bottom: 1px solid #94a3b8;">{groups[0]["name"]}</th>'
            f'<th style="text-align: center; padding: 2px 10px 4px; border-left: 2px solid #334155; border-right: 2px solid #334155; border-bottom: 1px solid #94a3b8;">Stem</th>'
            f'<th style="text-align: left; padding: 2px 4px 4px 10px; border-bottom: 1px solid #94a3b8;">{groups[1]["name"]}</th></tr></thead>'
            f'<tbody>{"".join(rows)}</tbody></table>'
            f'<p>Key: {key_value // 10} | {key_value % 10} = {key_value} {unit}; '
            'each leaf is one observation. Left leaves are read outward from the stem.</p></figure>'
        )

    if graph_type == "histogram":
        bin_width = int(groups[0].get("bin_width") or 5)
        bin_origin = int(groups[0].get("bin_origin") or ((min(g["values"][0] for g in groups) // bin_width) * bin_width))
        min_bin = min(g["min_bin_low"] for g in groups)
        max_bin_upper = max(g["max_bin_upper"] for g in groups)
        bin_starts = list(range(min_bin, max_bin_upper, bin_width))
        all_counts = [
            sum(1 for v in g["values"] if b <= v < b + bin_width)
            for g in groups for b in bin_starts
        ]
        max_freq = max(all_counts) if all_counts else 1
        y_top = max(6, int(math.ceil(max_freq / 2.0) * 2))
        y_step = 2 if y_top <= 12 else 5

        left_pad, right_edge = 128, 728
        plot_width = right_edge - left_pad
        panel_h = 175
        bar_area_h = 108
        height = 24 + panel_h * len(groups)
        bin_px = plot_width / max(1, len(bin_starts))

        parts = [
            f'<figure style="max-width: 780px;"><svg viewBox="0 0 760 {height}" role="img" '
            f'aria-label="histogram of {unit} by group" '
            'style="display:block;width:100%;height:auto;font-family:system-ui,sans-serif;">',
        ]
        for index, group in enumerate(groups):
            top_y = 26 + panel_h * index
            baseline = top_y + bar_area_h + 18
            parts.append(f'<text x="8" y="{top_y + 6}" font-size="13" font-weight="600" fill="#1e293b">{group["name"]}</text>')
            # Horizontal frequency gridlines + y-axis labels
            for freq_tick in range(0, y_top + 1, y_step):
                y = baseline - (freq_tick / y_top) * bar_area_h
                parts.append(f'<line x1="{left_pad}" y1="{y:.1f}" x2="{right_edge}" y2="{y:.1f}" stroke="#e2e8f0" stroke-width="1"/>')
                parts.append(f'<text x="{left_pad - 8}" y="{y + 4:.1f}" text-anchor="end" font-size="10" fill="#475569">{freq_tick}</text>')
            parts.append(f'<text x="{left_pad - 36}" y="{baseline - bar_area_h / 2:.1f}" text-anchor="middle" font-size="10" fill="#475569" transform="rotate(-90 {left_pad - 36} {baseline - bar_area_h / 2:.1f})">Freq</text>')
            # Bars
            for b_idx, b_start in enumerate(bin_starts):
                freq = sum(1 for v in group["values"] if b_start <= v < b_start + bin_width)
                x = left_pad + b_idx * bin_px
                bar_h = (freq / y_top) * bar_area_h
                if freq > 0:
                    parts.append(
                        f'<rect x="{x:.1f}" y="{baseline - bar_h:.1f}" width="{bin_px:.1f}" height="{bar_h:.1f}" '
                        'fill="#93c5fd" stroke="#1d4ed8" stroke-width="1.2"/>'
                    )
                    parts.append(
                        f'<text x="{x + bin_px / 2:.1f}" y="{baseline - bar_h - 4:.1f}" text-anchor="middle" '
                        f'font-size="10" font-weight="600" fill="#1e3a8a">{freq}</text>'
                    )
            # Axes and bin boundary ticks
            parts.append(f'<line x1="{left_pad}" y1="{baseline - bar_area_h}" x2="{left_pad}" y2="{baseline}" stroke="#334155" stroke-width="1.2"/>')
            parts.append(f'<line x1="{left_pad}" y1="{baseline}" x2="{right_edge}" y2="{baseline}" stroke="#334155" stroke-width="1.2"/>')
            for edge_idx in range(len(bin_starts) + 1):
                edge_val = min_bin + edge_idx * bin_width
                x = left_pad + edge_idx * bin_px
                parts.append(f'<line x1="{x:.1f}" y1="{baseline}" x2="{x:.1f}" y2="{baseline + 5}" stroke="#334155"/>')
                parts.append(f'<text x="{x:.1f}" y="{baseline + 18}" text-anchor="middle" font-size="11" fill="#334155">{edge_val}</text>')
        parts.append(
            f'</svg><figcaption>{unit} (bin width {bin_width}). Each bin includes its lower bound and excludes its upper bound '
            '(for example, '
            f'{min_bin}–&lt;{min_bin + bin_width}); bar labels give frequency.</figcaption></figure>'
        )
        return "".join(parts)

    minimum = min(group["values"][0] for group in groups)
    maximum = max(group["values"][-1] for group in groups)
    if graph_type == "boxplot":
        axis_min = (minimum - 2) - ((minimum - 2) % 2)
        axis_max = (maximum + 2) + ((maximum + 2) % 2)
        grid_step = 2
        span = axis_max - axis_min
        label_step = 2 if span <= 28 else 4 if span <= 56 else 6
    else:
        axis_min = minimum - 1
        axis_max = maximum + 1
        grid_step = 1
        span = axis_max - axis_min
        label_step = 1 if span <= 22 else 2

    left_pad, right_edge = 128, 728
    scale = (right_edge - left_pad) / max(1, (axis_max - axis_min))

    def x_position(value: float) -> float:
        return left_pad + scale * (value - axis_min)

    if graph_type == "dotplot":
        max_stack = max(
            group["values"].count(v) for group in groups for v in set(group["values"])
        )
        panel_h = max(115, 56 + max_stack * 11)
    else:
        panel_h = 115
    height = 30 + panel_h * len(groups)
    parts = [
        f'<figure style="max-width: 780px;"><svg viewBox="0 0 760 {height}" role="img" '
        f'aria-label="{graph_type} of {unit} by group" '
        'style="display:block;width:100%;height:auto;font-family:system-ui,sans-serif;">',
    ]
    for index, group in enumerate(groups):
        top_y = 18 + panel_h * index
        baseline = top_y + panel_h - 32
        parts.append(f'<text x="8" y="{baseline - 34}" font-size="13" font-weight="600" fill="#1e293b">{group["name"]}</text>')
        if graph_type == "boxplot":
            # Subtle vertical gridlines aligned to grid_step so quartiles/whiskers/outliers are exact and readable
            first_tick = axis_min
            for tick in range(first_tick, axis_max + 1, grid_step):
                x = x_position(tick)
                is_major = (tick - first_tick) % label_step == 0
                parts.append(
                    f'<line x1="{x:.1f}" y1="{top_y + 6}" x2="{x:.1f}" y2="{baseline}" '
                    f'stroke="{"#cbd5e1" if is_major else "#eef2f7"}" stroke-width="1"/>'
                )
            y = baseline - 36
            low, q1, med, q3, high = (x_position(group[key]) for key in ("low", "q1", "median", "q3", "high"))
            parts.extend([
                f'<line x1="{low:.1f}" y1="{y}" x2="{high:.1f}" y2="{y}" stroke="#334155" stroke-width="2"/>',
                f'<line x1="{low:.1f}" y1="{y - 10}" x2="{low:.1f}" y2="{y + 10}" stroke="#334155" stroke-width="2"/>',
                f'<line x1="{high:.1f}" y1="{y - 10}" x2="{high:.1f}" y2="{y + 10}" stroke="#334155" stroke-width="2"/>',
                f'<rect x="{q1:.1f}" y="{y - 14}" width="{max(2.0, q3 - q1):.1f}" height="28" fill="#bfdbfe" stroke="#1d4ed8" stroke-width="1.5"/>',
                f'<line x1="{med:.1f}" y1="{y - 14}" x2="{med:.1f}" y2="{y + 14}" stroke="#b91c1c" stroke-width="3"/>',
            ])
            for value in group["outliers"]:
                parts.append(f'<circle cx="{x_position(value):.1f}" cy="{y}" r="5" fill="white" stroke="#b91c1c" stroke-width="2"/>')
        else:
            for value in sorted(set(group["values"])):
                for level in range(group["values"].count(value)):
                    parts.append(f'<circle cx="{x_position(value):.1f}" cy="{baseline - 7 - level * 10}" r="4" fill="#2563eb"/>')
        parts.append(f'<line x1="{left_pad}" y1="{baseline}" x2="{right_edge}" y2="{baseline}" stroke="#334155" stroke-width="1.2"/>')
        tick_start = axis_min if graph_type == "boxplot" else minimum
        tick_end = axis_max if graph_type == "boxplot" else maximum
        for tick in range(tick_start, tick_end + 1, grid_step):
            x = x_position(tick)
            show_label = ((tick - tick_start) % label_step == 0)
            tick_len = 5 if show_label else 3
            parts.append(f'<line x1="{x:.1f}" y1="{baseline}" x2="{x:.1f}" y2="{baseline + tick_len}" stroke="#334155"/>')
            if show_label:
                parts.append(f'<text x="{x:.1f}" y="{baseline + 18}" text-anchor="middle" font-size="11" fill="#334155">{tick}</text>')
    description = {
        "boxplot": "Boxes span Q1 to Q3; lines mark medians, whiskers reach non-outliers, and circles mark outliers. Gridlines are spaced every 2 units.",
        "dotplot": "Each dot represents one observation; repeated values are stacked.",
    }[graph_type]
    parts.append(f'</svg><figcaption>{unit}. {description}</figcaption></figure>')
    return "".join(parts)


def _generate_eda_graph_problem(
    reading_difficulty: str, compare: bool, graph_types: Optional[list[str]] = None,
) -> Dict[str, Any]:
    scenario = random.choice(_EDA_GRAPH_SCENARIOS)
    variable, unit, first_name, second_name, applied_context, low_bound, high_bound, default_skew = scenario
    graph_type = random.choice(
        graph_types if graph_types is not None else ["boxplot", "histogram", "dotplot", "stemplot"]
    )
    skew_dir = default_skew
    bin_width: Optional[int] = None
    bin_origin: Optional[int] = None
    if graph_type == "dotplot":
        skew_vals, sym_vals = _build_dotplot_pair(low_bound, high_bound, skew_dir)
    elif graph_type == "stemplot":
        skew_vals, sym_vals = _build_stemplot_pair(low_bound, high_bound, skew_dir)
    elif graph_type == "boxplot":
        skew_vals, sym_vals = _build_boxplot_pair(low_bound, high_bound, skew_dir)
    else:
        skew_vals, sym_vals, bin_width, bin_origin = _build_histogram_pair(low_bound, high_bound, skew_dir)

    skew_label = "Skewed left" if skew_dir == "left" else "Skewed right"
    skew_group = _summarize_eda_group(first_name, skew_vals, skew_label, bin_width, bin_origin)
    sym_group = _summarize_eda_group(second_name, sym_vals, "Roughly symmetric", bin_width, bin_origin)
    groups = [skew_group, sym_group]
    if compare:
        # Randomize which group appears first so students cannot assume the top group always has the outlier
        if random.random() < 0.5:
            groups = [
                {**sym_group, "name": first_name},
                {**skew_group, "name": second_name},
            ]
    else:
        groups = [random.choice(groups)]

    visual = _eda_graph_visual(groups, graph_type, unit)
    first = groups[0]
    shape_choices = ["Skewed right", "Skewed left", "Roughly symmetric"]
    shape_components = [
        _select_component(f"eda-graph-shape-{index}", f"{group['name']} shape", shape_choices, group["shape"])
        for index, group in enumerate(groups)
    ]
    shape_parts = []
    for index, group in enumerate(groups):
        shape_parts.extend([f"{group['name']} is ", {"component": f"eda-graph-shape-{index}"}, ". "])
    if compare:
        outlier_group = next((g for g in groups if g["outliers"]), first)
        shape_components.append(_select_component(
            "eda-graph-unusual", "Group with an isolated outlier",
            [first["name"], groups[1]["name"], "Neither group"], outlier_group["name"],
        ))
        shape_parts.extend(["An isolated outlier appears in ", {"component": "eda-graph-unusual"}, ". "])
    else:
        shape_components.append(_select_component(
            "eda-graph-unusual", "Visible unusual feature",
            ["An isolated outlier and gap", "No visible outlier or gap"],
            "An isolated outlier and gap" if first["outliers"] else "No visible outlier or gap",
        ))
        shape_parts.extend(["The plot shows ", {"component": "eda-graph-unusual"}, ". "])
    shape_components.append(_select_component(
        "eda-graph-summary-measures", "Best common center and spread",
        ["Median & IQR", "Mean & Standard Deviation"],
        "Median & IQR" if any(group["outliers"] or group["shape"] != "Roughly symmetric" for group in groups)
        else "Mean & Standard Deviation",
    ))
    shape_parts.extend(["An appropriate center-and-spread pair is ", {"component": "eda-graph-summary-measures"}, "."])
    steps = [{
        "step_num": 1, "label": "Shape, Outliers and Summary Choice:", "input_type": "cloze",
        "components": shape_components, "parts": shape_parts,
        "hint": "Look for a longer tail or isolated observations. Median and IQR resist the effects of outliers.",
    }]
    if compare:
        second = groups[1]
        choices = [first["name"], second["name"], "About the same"]
        def larger(key: str) -> str:
            return first["name"] if first[key] > second[key] else second["name"] if second[key] > first[key] else "About the same"

        if graph_type == "histogram":
            steps.append(_step(2, "Read and Compare Center and Spread:", [
                _field("eda-graph-median-0", f"{first['name']} median bin lower bound ({unit})", first["median_bin_low"]),
                _field("eda-graph-median-1", f"{second['name']} median bin lower bound ({unit})", second["median_bin_low"]),
                _select_component("eda-graph-iqr-comparison", "Larger IQR", choices, larger("iqr")),
            ], "Add the bar frequencies to locate each group's median bin lower bound, and compare the middle-50% spread (IQR) of the two groups."))
        else:
            steps.append(_step(2, "Read and Compare Center and Spread:", [
                _field("eda-graph-median-0", f"{first['name']} median ({unit})", first["median"]),
                _field("eda-graph-median-1", f"{second['name']} median ({unit})", second["median"]),
                _select_component("eda-graph-iqr-comparison", "Larger IQR", choices, larger("iqr")),
            ], "Read the medians and quartiles from the plot; compare Q3 minus Q1 for the two groups."))
        higher_quartiles = (
            first["name"] if all(first[key] > second[key] for key in ("q1", "median", "q3"))
            else second["name"]
        )
        outlier_group = next((g for g in groups if g["outliers"]), first)
        mean_effect = MEAN_LESS if outlier_group["shape"] == "Skewed left" else MEAN_GREATER
        steps.append({
            "step_num": 3, "label": "Context and Outlier Effect:", "input_type": "cloze",
            "components": [
                _select_component("eda-graph-higher-quartiles", "Higher quartiles and median", choices, higher_quartiles),
                _select_component("eda-graph-mean-effect", "Effect on mean",
                                  MEAN_EFFECT_CHOICES, mean_effect),
                _select_component("eda-graph-sd-effect", "SD after removing the outlier",
                                  ["decreases", "increases", "stays the same"], "decreases"),
            ],
            "parts": [f"For {variable} in {unit}, Q1, the median, and Q3 are all higher for ",
                      {"component": "eda-graph-higher-quartiles"}, f". In {outlier_group['name']}, the mean is ",
                      {"component": "eda-graph-mean-effect"}, "; removing that outlier makes the standard deviation ",
                      {"component": "eda-graph-sd-effect"}, "."],
            "hint": "Compare the quartiles in context and consider how the outlier affects non-resistant measures.",
        })
    else:
        if graph_type == "histogram":
            fields = [
                _field("eda-graph-n", "Total sample size n", len(first["values"])),
                _field("eda-graph-median-bin", f"Median bin lower bound ({unit})", first["median_bin_low"]),
                _field("eda-graph-range", f"Maximum possible range ({unit})", first["max_possible_range"]),
            ]
            stats_hint = (
                "Add the bar frequencies for n, locate the bin containing the middle observation, "
                "and subtract the lowest occupied bin's lower bound from the highest occupied bin's upper bound."
            )
        else:
            fields = [
                _field("eda-graph-median", f"Median ({unit})", first["median"]),
                _field("eda-graph-iqr", f"IQR ({unit})", first["iqr"]),
                _field("eda-graph-range", f"Range ({unit})", first["range"]),
            ]
            stats_hint = "Read the median and quartiles from the plot; include any outlier when finding the range."
        steps.append(_step(2, "Read Center and Spread from the Plot:", fields, stats_hint))
        mean_effect = {
            "Skewed right": MEAN_GREATER,
            "Skewed left": MEAN_LESS,
            "Roughly symmetric": MEAN_EQUAL,
        }[first["shape"]]
        steps.append({
            "step_num": 3, "label": "Interpret Shape and Resistance in Context:", "input_type": "cloze",
            "components": [
                _select_component("eda-graph-mean-effect", "Mean relative to median",
                                  MEAN_EFFECT_CHOICES, mean_effect),
                _select_component("eda-graph-sd-effect", "SD if the outlier is removed",
                                  ["a decrease", "an increase", "no change", "not applicable: no outlier"],
                                  "a decrease" if first["outliers"] else "not applicable: no outlier"),
            ],
            "parts": [f"For {first['name']} {variable} in {unit}, the mean is ",
                      {"component": "eda-graph-mean-effect"},
                      "; considering removal of an isolated outlier, the change in standard deviation is ",
                      {"component": "eda-graph-sd-effect"}, "."],
            "hint": "Consider the direction of the tail and how an isolated value affects the mean and standard deviation.",
        })
    context = f"{applied_context} " if reading_difficulty == "advanced" else ""
    names = " and ".join(group["name"] for group in groups)
    quartile_rule = (
        "Each histogram bar spans a fixed interval; use the bar frequencies to locate the median bin. "
        if graph_type == "histogram"
        else "All observations are whole numbers. For quartiles, exclude the overall median before finding the median of each half. "
    )
    prompt = (
        f"{context}The {graph_type} shows {variable} in {unit} for {names}. "
        f"{quartile_rule}"
        "Use the plot to describe shape, center, spread, and unusual features."
        f"{visual}"
    )
    solution = "".join(
        f"<p>{group['name']} {variable}: {group['shape'].lower()}, median {group['median']:g} {unit}, "
        f"IQR {group['iqr']:g} {unit}, range {group['range']:g} {unit}; "
        + (f"outlier at {group['outliers'][0]} {unit}." if group["outliers"] else "no outliers.")
        + "</p>" for group in groups
    )
    for group in groups:
        if group["outliers"]:
            if group["shape"] == "Skewed right":
                reason = "Because the distribution is skewed right (or has a high outlier), the mean is greater than the median"
            else:
                reason = "Because the distribution is skewed left (or has a low outlier), the mean is less than the median"
            solution += (
                f"<p>For {group['name']}: {reason}; "
                "removing the outlier decreases the standard deviation.</p>"
            )
        else:
            solution += (
                f"<p>For {group['name']}, the mean is roughly equal to the median; "
                "there is no outlier to remove.</p>"
            )
    if compare:
        solution += f"<p>{higher_quartiles} has higher Q1, median, and Q3.</p>"
    elif graph_type == "histogram":
        solution += (
            f"<p>The sample size is {len(first['values'])}, the median bin starts at "
            f"{first['median_bin_low']:g} {unit}, and the maximum possible range is "
            f"{first['max_possible_range']:g} {unit}.</p>"
        )
    return {
        "type": "eda_graph_compare" if compare else "eda_graph_single",
        "title": "Comparing Two Distributions (Graphs)" if compare else "Describing a Single Distribution (Graphs)",
        "prompt": prompt, "steps": steps, "solution": solution,
        "metadata": {"variable": variable, "unit": unit, "groups": groups, "graph_type": graph_type},
    }


def generate_eda_graph_single_problem(
    reading_difficulty: str = "standard", graph_types: Optional[list[str]] = None,
) -> Dict[str, Any]:
    return _generate_eda_graph_problem(reading_difficulty, compare=False, graph_types=graph_types)


def generate_eda_graph_compare_problem(
    reading_difficulty: str = "standard", graph_types: Optional[list[str]] = None,
) -> Dict[str, Any]:
    return _generate_eda_graph_problem(reading_difficulty, compare=True, graph_types=graph_types)


def generate_eda_graphs_problem(reading_difficulty: str = "standard") -> Dict[str, Any]:
    return generate_eda_graph_compare_problem(reading_difficulty)


def _generate_graph_drill(topic: str, reading_difficulty: str) -> Dict[str, Any]:
    if topic == "drill_graph_shape":
        problem = _generate_eda_graph_problem(reading_difficulty, compare=random.random() >= 0.5)
        index, title = 0, "Drill: Distribution Shape, Outliers & Summary Choice"
    elif topic == "drill_graph_stats":
        problem = _generate_eda_graph_problem(
            reading_difficulty, compare=False, graph_types=["boxplot", "dotplot", "stemplot"]
        )
        index, title = 1, "Drill: Reading Median, IQR & Range from Graphs"
    elif topic == "drill_graph_compare":
        problem = generate_eda_graph_compare_problem(reading_difficulty)
        index, title = 2, "Drill: Comparing Graphs & Outlier Impact in Context"
    else:
        raise ValueError(f"Unknown graph drill: {topic}")
    step = problem["steps"][index]
    problem.update(type=topic, title=title, steps=[{**step, "step_num": 1}])
    return problem


def generate_eda_variables_problem(reading_difficulty: str = "standard") -> Dict[str, Any]:
    studies = [
        {
            "individual": "undergraduate student",
            "individual_plural": "undergraduate students",
            "population": "all 12,000 undergraduates at Pine Valley University",
            "sample": "a random sample of 240 undergraduates",
            "sample_scope_label": "the 240 sampled undergraduates",
            "scope_distractor": "all 12,000 undergraduates at Pine Valley University",
            "categorical": "uses the campus shuttle at least once a week",
            "quantitative": "weekly hours of paid work",
            "quantitative_type": "Quantitative – Continuous",
            "reports": [
                {"variable": "categorical", "label": "proportion using the campus shuttle", "value": "42%", "symbol": "p̂", "kind": "Statistic", "scope": "the 240 sampled undergraduates"},
                {"variable": "quantitative", "label": "mean weekly paid-work time", "value": "12.6 hours", "symbol": "x̄", "kind": "Statistic", "scope": "the 240 sampled undergraduates"},
                {"variable": "quantitative", "label": "standard deviation of weekly paid-work time", "value": "8.4 hours", "symbol": "s", "kind": "Statistic", "scope": "the 240 sampled undergraduates"},
            ],
        },
        {
            "individual": "city bus",
            "individual_plural": "city buses",
            "population": "all 500 buses in the city's fleet",
            "sample": "all 500 buses in the city's fleet",
            "sample_scope_label": "a sample of buses from the city's fleet",
            "scope_distractor": "a sample of buses from the city's fleet",
            "categorical": "has an electric drivetrain",
            "quantitative": "number of unscheduled maintenance calls in the past year",
            "quantitative_type": "Quantitative – Discrete",
            "reports": [
                {"variable": "categorical", "label": "proportion of buses with electric drivetrains", "value": "31%", "symbol": "p", "kind": "Parameter", "scope": "all 500 buses in the fleet"},
                {"variable": "quantitative", "label": "mean annual unscheduled maintenance calls per bus", "value": "2.3 calls", "symbol": "μ", "kind": "Parameter", "scope": "all 500 buses in the fleet"},
                {"variable": "quantitative", "label": "standard deviation of annual unscheduled maintenance calls", "value": "1.6 calls", "symbol": "σ", "kind": "Parameter", "scope": "all 500 buses in the fleet"},
            ],
        },
    ]
    study = random.choice(studies)
    report = random.choice(study["reports"])
    sample_scope = study["sample"] != study["population"]
    population_scope = study["population"]
    sample_scope_label = study["sample_scope_label"]
    expected_scope = sample_scope_label if sample_scope else population_scope
    scope_choices = [expected_scope, study["scope_distractor"]]
    if reading_difficulty == "advanced":
        if sample_scope:
            prompt = (
                f"To guide student-services planning, researchers randomly select 240 undergraduates "
                f"from {study['population']}. Each selected {study['individual']} reports whether the "
                f"student {study['categorical']} and their {study['quantitative']}. "
            )
        else:
            prompt = (
                f"For a fleet-renewal and maintenance-planning report, the city reviews the complete "
                f"operational records for {study['population']}. Each {study['individual']} is classified "
                f"by whether it {study['categorical']}, and the records include the "
                f"{study['quantitative']}. "
            )
    elif sample_scope:
        prompt = (
            f"The target population is {study['population']}; the data cover "
            f"{study['sample']}, not the entire population. For each {study['individual']}, "
            f"the first variable records whether the student {study['categorical']}, and "
            f"the second records the student's {study['quantitative']}. "
        )
    else:
        prompt = (
            f"The target population is {study['population']}; the data cover the entire population. "
            f"For each {study['individual']}, the first variable records whether the bus "
            f"{study['categorical']}, and the second records the {study['quantitative']}. "
        )
    prompt += (
        f"The reported {report['label']} is {report['value']} "
        f"for {report['scope']}."
    )
    variable_type_choices = [
        "Categorical",
        "Quantitative – Discrete",
        "Quantitative – Continuous",
    ]
    symbol_choices = ["μ", "x̄", "p", "p̂", "σ", "s"]
    return {
        "type": "eda_variables",
        "title": "Variable Types & Parameter vs. Statistic",
        "prompt": prompt,
        "steps": [
            {
                "step_num": 1,
                "label": "Identify the Individuals and Classify the Variables:",
                "input_type": "cloze",
                "components": [
                    _select_component(
                        "eda-variable-individuals",
                        "Individuals",
                        [study["individual"], study["population"], study["categorical"]],
                        study["individual"],
                    ),
                    _select_component(
                        "eda-variable-categorical-type",
                        "Categorical variable type",
                        variable_type_choices,
                        "Categorical",
                    ),
                    _select_component(
                        "eda-variable-quantitative-type",
                        "Quantitative variable type",
                        variable_type_choices,
                        study["quantitative_type"],
                    ),
                ],
                "parts": [
                    "The individuals are each ",
                    {"component": "eda-variable-individuals"},
                    f". The variable indicating whether each individual {study['categorical']} is ",
                    {"component": "eda-variable-categorical-type"},
                    ", and the other variable is ",
                    {"component": "eda-variable-quantitative-type"},
                    ".",
                ],
                "hint": "Individuals are the objects described by each row of data. Categories name groups; counts are discrete and measurements are continuous.",
            },
            {
                "step_num": 2,
                "label": "Distinguish a Parameter from a Statistic and Choose Its Symbol:",
                "input_type": "cloze",
                "components": [
                    _select_component(
                        "eda-variable-parameter-statistic",
                        "Parameter or Statistic",
                        ["Parameter", "Statistic"],
                        report["kind"],
                    ),
                    _select_component(
                        "eda-variable-summary-symbol",
                        "Symbol for the reported summary",
                        symbol_choices,
                        report["symbol"],
                    ),
                ],
                "parts": [
                    f"The reported value {report['value']} is a ",
                    {"component": "eda-variable-parameter-statistic"},
                    " and is represented by ",
                    {"component": "eda-variable-summary-symbol"},
                    ".",
                ],
                "hint": "A parameter summarizes the entire population; a statistic is calculated from a sample. Match the symbol to a proportion, mean, or standard deviation.",
            },
            {
                "step_num": 3,
                "label": "Interpret the Summary in Context:",
                "input_type": "cloze",
                "components": [
                    _select_component(
                        "eda-variable-context-scope",
                        "Group described by the value",
                        scope_choices,
                        expected_scope,
                    ),
                    _select_component(
                        "eda-variable-context-measure",
                        "Measured variable summarized",
                        [
                            report["label"],
                            study["categorical"],
                            study["quantitative"],
                        ],
                        report["label"],
                    ),
                ],
                "parts": [
                    f"In context, {report['value']} summarizes ",
                    {"component": "eda-variable-context-scope"},
                    " with respect to ",
                    {"component": "eda-variable-context-measure"},
                    ".",
                ],
                "hint": "Name the exact study group the reported value describes and the variable whose summary was reported.",
            },
        ],
        "solution": (
            f"<p>The individuals are {study['individual_plural']}. "
            f"The categorical variable is whether the individual {study['categorical']}; "
            f"the quantitative variable is {study['quantitative']} "
            f"({study['quantitative_type'].lower()}).</p>"
            f"<p>The reported {report['label']} of {report['value']} is a {report['kind'].lower()}, "
            f"so its symbol is \\({report['symbol']}\\), and it describes {report['scope']}.</p>"
        ),
    }


def generate_eda_summary_problem(reading_difficulty: str = "standard") -> Dict[str, Any]:
    if reading_difficulty in ("advanced", "challenge"):
        is_challenge = reading_difficulty == "challenge"
        n = random.randint(12, 16) if is_challenge else random.randint(10, 14)
        k_distinct = random.choice([4, 5])
        include_outlier = random.random() < (0.65 if is_challenge else 0.5)
        if include_outlier:
            core = sorted(random.sample(range(2, 10), k_distinct - 1))
            outlier_val = max(core) + random.randint(12, 22)
            distinct_values = core + [outlier_val]
            frequencies = [1] * len(distinct_values)
            # Keep outlier frequency at 1 so it stays a true outlier
            for _ in range(n - len(distinct_values)):
                frequencies[random.randrange(len(core))] += 1
        else:
            distinct_values = sorted(random.sample(range(2, 13), k_distinct))
            frequencies = [1] * len(distinct_values)
            for _ in range(n - len(distinct_values)):
                frequencies[random.randrange(len(frequencies))] += 1
        values = [
            value
            for value, frequency in zip(distinct_values, frequencies)
            for _ in range(frequency)
        ]
        rows = "".join(
            f'<tr><td style="border: 1px solid #cbd5e1; padding: 6px 12px; text-align: center;">{value}</td>'
            f'<td style="border: 1px solid #cbd5e1; padding: 6px 12px; text-align: center;">{frequency}</td></tr>'
            for value, frequency in zip(distinct_values, frequencies)
        )
        data_prompt = (
            f"The frequency table below summarizes the number of support tickets resolved "
            f"per shift across {n} shifts."
            '<table style="border-collapse: collapse; margin: 12px 0;">'
            '<caption>Frequency Table</caption><thead><tr>'
            '<th scope="col" style="border: 1px solid #cbd5e1; padding: 6px 12px;">Value</th>'
            '<th scope="col" style="border: 1px solid #cbd5e1; padding: 6px 12px;">Frequency</th>'
            f"</tr></thead><tbody>{rows}</tbody></table>"
        )
    else:
        n = random.choice([8, 9])
        decimal = random.choice([True, False])
        center = random.randint(25, 45)
        if decimal:
            ordinary = [center + offset / 10 for offset in random.sample(range(-30, 31), n - 1)]
        else:
            ordinary = [center + offset for offset in random.choices(range(-3, 4), k=n - 1)]
        outlier = center + random.choice([-20, 20])
        values = ordinary + [outlier]
        random.shuffle(values)
        display = ", ".join(f"{value:g}" for value in values)
        data_prompt = f"The following {n} study sessions had durations in minutes: {display}."
    ordered = sorted(values)
    middle = n // 2
    q1 = median(ordered[:middle])
    q3 = median(ordered[(n + 1) // 2:])
    med = median(ordered)
    iqr = q3 - q1
    lower, upper = q1 - 1.5 * iqr, q3 + 1.5 * iqr
    outliers = [value for value in ordered if value < lower or value > upper]
    avg, sd = mean(values), stdev(values)
    sorted_display = ", ".join(f"{value:g}" for value in ordered)
    outlier_display = ", ".join(f"{value:g}" for value in outliers) or "None"
    prompt_instruction = (
        "Find the five-number summary, interquartile range, outlier boundaries, "
        "number of outliers, sample mean, and sample standard deviation."
        if reading_difficulty == "challenge"
        else "Find the five-number summary (Min, Q1, Median, Q3, Max), interquartile range (IQR), "
        "1.5 × IQR outlier boundaries, number of outliers, mean, and sample standard deviation."
    )
    return {
        "type": "eda_summary",
        "title": "1-Variable Summary Stats, IQR & Outliers",
        "prompt": f"{data_prompt} {prompt_instruction}",
        "steps": [
            _step(1, "Five-Number Summary:", [
                _field("eda-min", "Minimum", ordered[0]),
                _field("eda-q1", "Q1", q1),
                _field("eda-median", "Median", med),
                _field("eda-q3", "Q3", q3),
                _field("eda-max", "Maximum", ordered[-1]),
            ], r"Sort the data. Find the median and the medians of the lower and upper halves; exclude the overall median when \(n\) is odd."),
            _step(2, "IQR and Outlier Fences:", [
                _field("eda-iqr", "IQR", iqr),
                _field("eda-lower", "Lower fence", lower),
                _field("eda-upper", "Upper fence", upper),
            ], r"Use \(IQR=Q_3-Q_1\) and fences \(Q_1-1.5(IQR)\), \(Q_3+1.5(IQR)\)."),
            _step(3, "Outliers and Sample Statistics:", [
                _field("eda-outliers", "Number of outliers", len(outliers), tolerance=0),
                _field("eda-mean", "Sample mean x̄", avg),
                _field("eda-sd", "Sample standard deviation sₓ", sd),
            ], r"Count values strictly outside the fences. Use \(\bar{x}=\sum x_i/n\) and \(s_x=\sqrt{\sum(x_i-\bar{x})^2/(n-1)}\)."),
        ],
        "solution": (
            f"<p>Sorted data: {sorted_display}.</p>"
            f"<p>Excluding the overall median from the halves when needed gives "
            f"\\(Q_1={q1:g}\\), median \\({med:g}\\), and \\(Q_3={q3:g}\\); "
            f"minimum \\({ordered[0]:g}\\), maximum \\({ordered[-1]:g}\\).</p>"
            f"<p>\\(IQR={q3:g}-{q1:g}={iqr:g}\\). "
            f"Fences: \\({q1:g}-1.5({iqr:g})={lower:g}\\) and "
            f"\\({q3:g}+1.5({iqr:g})={upper:g}\\). "
            f"Values outside the fences: {outlier_display} ({len(outliers)} total).</p>"
            f"<p>\\(\\bar{{x}}=\\sum x_i/{n}={avg:.4f}\\); "
            f"\\(s_x=\\sqrt{{\\sum(x_i-\\bar{{x}})^2/({n}-1)}}={sd:.4f}\\).</p>"
        ),
    }


def generate_rv_transform_combine_problem(
    reading_difficulty: str = "standard",
) -> Dict[str, Any]:
    context = (
        ("weights of two independently selected shipments", "kilograms")
        if reading_difficulty == "advanced"
        else random.choice([
            ("completion times for two independent tasks", "minutes"),
            ("weights of two independently selected shipments", "kilograms"),
            ("scores on two independent assessments", "points"),
        ])
    )
    mu_x, mu_y = random.randint(12, 35), random.randint(5, 11)
    sd_x, sd_y = random.randint(2, 6), random.randint(1, 5)
    a = random.randint(5, 15)
    b = random.randint(1, 3) if reading_difficulty == "advanced" else random.choice([-3, -2, -1, 2, 3])
    plus = random.choice([True, False])
    symbol = "+" if plus else "-"
    result_name = "T" if plus else "D"
    transformed_mean = a + b * mu_x
    transformed_sd = abs(b) * sd_x
    combined_mean = mu_x + mu_y if plus else mu_x - mu_y
    combined_sd = math.sqrt(sd_x ** 2 + sd_y ** 2)
    if reading_difficulty == "advanced":
        combination = (
            "the total combined weight of the two shipments"
            if plus
            else "the difference between the two shipment weights"
        )
        prompt = (
            f"A courier charges a fixed handling fee of ${a} plus ${b} per kilogram for a parcel. "
            f"Its weight has a mean of {mu_x} kilograms and a standard deviation of {sd_x} kilograms. "
            f"A second independently selected parcel has a mean weight of {mu_y} kilograms "
            f"and a standard deviation of {sd_y} kilograms. Determine the mean and standard "
            f"deviation of the first parcel's delivery charge, and of {combination}."
        )
    else:
        prompt = (
            f"Let X and Y represent {context[0]}, measured in {context[1]}. "
            f"They are independent, with \\(\\mu_X={mu_x}\\), \\(\\sigma_X={sd_x}\\), "
            f"\\(\\mu_Y={mu_y}\\), and \\(\\sigma_Y={sd_y}\\). "
            f"Define the transformed quantity \\(W={a}+({b})X\\) and "
            f"\\({result_name}=X{symbol}Y\\). Find their means and standard deviations."
        )
    advanced = reading_difficulty == "advanced"
    comb_name = (
        ("total combined weight" if plus else "weight difference") if advanced else result_name
    )
    return {
        "type": "rv_transform_combine",
        "title": "Transforming & Combining Random Variables",
        "prompt": prompt,
        "steps": [
            _step(1, "Linear Transformation W:" if not advanced else "Delivery Charge (Linear Transformation):", [
                _field("rv-w-mean", "Mean of the delivery charge" if advanced else "Mean μW", transformed_mean),
                _field("rv-w-sd", "Standard deviation of the delivery charge" if advanced else "Standard deviation σW", transformed_sd),
            ], r"Use \(\mu_W=a+b\mu_X\) and \(\sigma_W=|b|\sigma_X\); adding a constant does not change standard deviation."),
            _step(2, f"Combination {result_name}:" if not advanced else f"Combined Weight ({comb_name}):", [
                _field("rv-comb-mean", f"Mean of the {comb_name}" if advanced else f"Mean μ{result_name}", combined_mean),
                _field("rv-comb-sd", f"Standard deviation of the {comb_name}" if advanced else f"Standard deviation σ{result_name}", combined_sd),
            ], r"For independent variables, add variances for both sums and differences: \(\sigma_{X\pm Y}=\sqrt{\sigma_X^2+\sigma_Y^2}\)."),
        ],
        "solution": (
            f"<p>\\(\\mu_W={a}+({b})({mu_x})={transformed_mean}\\), "
            f"\\(\\sigma_W=|{b}|({sd_x})={transformed_sd}\\).</p>"
            f"<p>\\(\\mu_{{{result_name}}}={mu_x}{symbol}{mu_y}={combined_mean}\\). "
            f"Since X and Y are independent, "
            f"\\(\\sigma_{{{result_name}}}=\\sqrt{{{sd_x}^2+{sd_y}^2}}={combined_sd:.4f}\\).</p>"
        ),
    }


def generate_twoway_prob_problem(
    reading_difficulty: str = "standard",
) -> Dict[str, Any]:
    contexts = [
        ("students", ["First year", "Other years"], ["Bus", "Car", "Walk"], "Year", "Commute"),
        ("customers", ["Member", "Nonmember"], ["Online", "In store", "Phone"], "Membership", "Purchase"),
    ]
    population, row_names, all_columns, row_title, col_title = random.choice(contexts)
    column_names = all_columns[:random.choice([2, 3])]
    row_factors = [random.randint(2, 5), random.randint(2, 5)]
    column_factors = [random.randint(3, 8) for _ in column_names]
    counts = [[row_factor * factor for factor in column_factors] for row_factor in row_factors]
    if random.choice([True, False]):
        counts[0][0] += 1
        counts[0][1] -= 1
        counts[1][0] -= 1
        counts[1][1] += 1
    row_totals = [sum(row) for row in counts]
    col_totals = [sum(row[col] for row in counts) for col in range(len(column_names))]
    total = sum(row_totals)
    joint = counts[0][0]
    p_a, p_joint, p_cond = row_totals[0] / total, joint / total, joint / col_totals[0]
    independent = joint * total == row_totals[0] * col_totals[0]
    a_label = row_names[0] if reading_difficulty == "advanced" else "A"
    b_label = column_names[0] if reading_difficulty == "advanced" else "B"
    independent_text = f"Independent — P({a_label} | {b_label}) = P({a_label})"
    dependent_text = f"Not independent — P({a_label} | {b_label}) ≠ P({a_label})"
    answer = independent_text if independent else dependent_text
    relation = "=" if independent else r"\ne"
    if reading_difficulty == "advanced":
        if population == "students":
            person = "student"
            a_description = f"is a {row_names[0]} student"
            b_description = f"commutes by {column_names[0]}"
            independence_description = (
                f"being a {row_names[0]} student and commuting by {column_names[0]}"
            )
        else:
            person = "customer"
            a_description = f"is a {row_names[0].lower()}"
            purchase_description = {
                "Online": "shops online",
                "In store": "shops in a store",
                "Phone": "places an order by phone",
            }[column_names[0]]
            b_description = purchase_description
            independence_description = (
                f"being a {row_names[0].lower()} and "
                + {
                    "Online": "shopping online",
                    "In store": "shopping in a store",
                    "Phone": "placing an order by phone",
                }[column_names[0]]
            )
        prompt = (
            f"A survey of {population} produced the table below. Choose one {person} at random. "
            f"Find the probability that the {person} {a_description}, and the probability "
            f"that the {person} {a_description} and {b_description}. Find the probability "
            f"that the {person} {a_description} given that the {person} {b_description}. "
            f"Also determine whether "
            f"{independence_description} are independent."
        )
    else:
        prompt = (
            f"A survey of {population} produced the table below. Choose one person at random. "
            f"Let A be {row_names[0]} and B be {column_names[0]}. "
            "Find P(A) and P(A and B), find P(A | B), and decide whether A and B are independent."
        )
    return {
        "type": "prob_twoway",
        "title": "Two-Way Tables, Conditional Probability & Independence",
        "prompt": prompt,
        "table_data": {
            "headers": [f"{row_title} / {col_title}", *column_names, "Total"],
            "rows": [
                [row_names[i], *counts[i], row_totals[i]] for i in range(2)
            ] + [["Total", *col_totals, total]],
        },
        "steps": [
            _step(1, "Marginal and Joint Probabilities:", [
                _field(
                    "two-p-a",
                    f"P({a_label})" if reading_difficulty != "advanced" else f"P({row_names[0]})",
                    p_a,
                ),
                _field(
                    "two-p-joint",
                    f"P({a_label} and {b_label})" if reading_difficulty != "advanced"
                    else f"P({row_names[0]} and {column_names[0]})",
                    p_joint,
                ),
            ], (
                f"Divide the {a_label} row total and the joint cell count by the grand total."
                if reading_difficulty == "advanced"
                else r"Divide the A row total and the A-and-B cell count by the grand total \(N\)."
            )),
            _step(2, "Conditional Probability:", [
                _field("two-p-conditional", f"P({a_label} | {b_label})", p_cond),
            ], (
                f"Divide the joint count by the total for {b_label}."
                if reading_difficulty == "advanced"
                else r"Restrict the denominator to B: \(P(A\mid B)=P(A\cap B)/P(B)\)."
            )),
            {
                "step_num": 3, "label": "Independence:", "input_type": "select",
                "options": [{"value": text, "label": text} for text in [independent_text, dependent_text]],
                "expected": [answer],
                "hint": (
                    f"Compare P({a_label} | {b_label}) with P({a_label}) using exact fractions."
                    if reading_difficulty == "advanced"
                    else r"Compare \(P(A\mid B)\) with \(P(A)\) using exact fractions."
                ),
            },
        ],
        "solution": (
            (
                f"<p>\\(P({row_names[0]})={row_totals[0]}/{total}={p_a:.4f}\\) and "
                f"\\(P({row_names[0]}\\text{{ and }}{column_names[0]})="
                f"{joint}/{total}={p_joint:.4f}\\).</p>"
                f"<p>\\(P({row_names[0]}\\mid {column_names[0]})="
                f"{joint}/{col_totals[0]}={p_cond:.4f}\\).</p>"
                if reading_difficulty == "advanced"
                else f"<p>\\(P(A)={row_totals[0]}/{total}={p_a:.4f}\\) and "
                f"\\(P(A\\cap B)={joint}/{total}={p_joint:.4f}\\).</p>"
                f"<p>\\(P(A\\mid B)={joint}/{col_totals[0]}={p_cond:.4f}\\).</p>"
            )
            + f"<p>Compare the exact fractions: \\({joint}\\cdot {total}"
            f"{relation}{row_totals[0]}\\cdot {col_totals[0]}\\). "
            f"{answer}.</p>"
        ),
    }


def generate_venn_prob_problem(
    reading_difficulty: str = "standard",
) -> Dict[str, Any]:
    scenarios = [
        {
            "population": "college students",
            "unit": "student",
            "setting": "At a college",
            "event_a": "works at least 20 hours per week",
            "event_b": "takes an online course",
            "event_a_plural": "work at least 20 hours per week",
            "event_b_plural": "take an online course",
            "event_a_label": "working at least 20 hours per week",
            "event_b_label": "taking an online course",
        },
        {
            "population": "local households",
            "unit": "household",
            "setting": "In a community survey",
            "event_a": "has a pet",
            "event_b": "subscribes to a streaming service",
            "event_a_plural": "have a pet",
            "event_b_plural": "subscribe to a streaming service",
            "event_a_label": "having a pet",
            "event_b_label": "subscribing to a streaming service",
        },
        {
            "population": "clinic patients",
            "unit": "patient",
            "setting": "At a community health clinic",
            "event_a": "uses a fitness tracker",
            "event_b": "meets weekly exercise goals",
            "event_a_plural": "use a fitness tracker",
            "event_b_plural": "meet weekly exercise goals",
            "event_a_label": "using a fitness tracker",
            "event_b_label": "meeting weekly exercise goals",
        },
        {
            "population": "library members",
            "unit": "library member",
            "setting": "At a public library",
            "event_a": "borrows fiction books",
            "event_b": "attends a library program",
            "event_a_plural": "borrow fiction books",
            "event_b_plural": "attend a library program",
            "event_a_label": "borrowing fiction books",
            "event_b_label": "attending a library program",
        },
    ]
    scenario = random.choice(scenarios)
    population = scenario["population"]
    unit = scenario["unit"]
    event_a = scenario["event_a"]
    event_b = scenario["event_b"]
    p_a, p_b, p_intersection = random.choice([
        (0.40, 0.35, 0.15),
        (0.50, 0.40, 0.20),
        (0.30, 0.40, 0.00),
        (0.70, 0.50, 0.40),
    ])
    p_union = p_a + p_b - p_intersection
    p_neither = 1 - p_union
    p_a_only = p_a - p_intersection
    p_b_only = p_b - p_intersection
    p_conditional = p_intersection / p_b
    given_intersection = random.choice([True, False])

    given_probability = p_intersection if given_intersection else p_union
    given_label = "P(A ∩ B)" if given_intersection else "P(A ∪ B)"
    if reading_difficulty == "advanced":
        if given_intersection:
            narratives = [
                (
                    f"{scenario['setting']}, a survey found that {p_a:.0%} of {population} "
                    f"{scenario['event_a_plural']}, {p_b:.0%} "
                    f"{scenario['event_b_plural']}, and {p_intersection:.0%} do both."
                ),
                (
                    f"A recent survey of {population} found that {p_a:.0%} of "
                    f"respondents {scenario['event_a_plural']} and {p_b:.0%} of "
                    f"respondents {scenario['event_b_plural']}; the two characteristics "
                    f"occurred together for {p_intersection:.0%}."
                ),
                (
                    f"Survey results for {population}: {p_a:.0%} "
                    f"{scenario['event_a_plural']}, {p_b:.0%} "
                    f"{scenario['event_b_plural']}, and {p_intersection:.0%} "
                    "have both characteristics."
                ),
            ]
        else:
            narratives = [
                (
                    f"{scenario['setting']}, {p_a:.0%} of {population} "
                    f"{scenario['event_a_plural']}, {p_b:.0%} "
                    f"{scenario['event_b_plural']}, and {p_union:.0%} either "
                    f"{scenario['event_a_plural']} or {scenario['event_b_plural']} "
                    "(or both)."
                ),
                (
                    f"A survey of {population} found that {p_a:.0%} of respondents "
                    f"{scenario['event_a_plural']} and {p_b:.0%} of respondents "
                    f"{scenario['event_b_plural']}. Altogether, {p_union:.0%} have "
                    "at least one of these characteristics."
                ),
                (
                    f"Among {population}, {p_a:.0%} "
                    f"{scenario['event_a_plural']} and {p_b:.0%} "
                    f"{scenario['event_b_plural']}; {p_union:.0%} have one or both."
                ),
            ]
        prompt = (
            f"{random.choice(narratives)} A {unit} is selected at random. "
            f"Label the four regions of the Venn diagram below, where A represents "
            f"{scenario['event_a_label']} and B represents "
            f"{scenario['event_b_label']}, then answer the questions."
        )
    else:
        prompt = (
            f"A {unit} is selected at random from {population}. Let A mean the "
            f"{unit} {event_a}, and let B mean the {unit} {event_b}. "
            f"Given P(A) = {p_a:.2f}, P(B) = {p_b:.2f}, and {given_label} = "
            f"{given_probability:.2f}, use the Venn diagram below to answer the questions."
        )

    if given_intersection:
        step1_label = "Union Probability P(A ∪ B):"
        step1_hint = r"Use the addition rule: \(P(A\cup B)=P(A)+P(B)-P(A\cap B)\)."
        step1_answer = p_union
        step1_solution = (
            f"\\(P(A\\cup B)={p_a:.2f}+{p_b:.2f}-{p_intersection:.2f}="
            f"{p_union:.2f}\\)."
        )
    else:
        step1_label = "Intersection Probability P(A ∩ B):"
        step1_hint = r"Rearrange the addition rule: \(P(A\cap B)=P(A)+P(B)-P(A\cup B)\)."
        step1_answer = p_intersection
        step1_solution = (
            f"\\(P(A\\cap B)={p_a:.2f}+{p_b:.2f}-{p_union:.2f}="
            f"{p_intersection:.2f}\\)."
        )

    independence_choices = [
        "Not mutually exclusive (P(A ∩ B) > 0) and NOT independent (P(A | B) ≠ P(A))",
        "Not mutually exclusive (P(A ∩ B) > 0), but INDEPENDENT (P(A | B) = P(A))",
        "Mutually exclusive (P(A ∩ B) = 0) and NOT independent",
        "Mutually exclusive (P(A ∩ B) = 0) and INDEPENDENT",
    ]
    if p_intersection == 0:
        independence_answer = independence_choices[2]
    elif math.isclose(p_intersection, p_a * p_b):
        independence_answer = independence_choices[1]
    else:
        independence_answer = independence_choices[0]
    random.shuffle(independence_choices)

    region_inputs = [
        ("venn-both", "A ∩ B", p_intersection, "p_both"),
        ("venn-a-only", "A only", p_a_only, "p_a_only"),
        ("venn-b-only", "B only", p_b_only, "p_b_only"),
        ("venn-neither", "(A ∪ B)ᶜ", p_neither, "p_neither"),
    ]
    region_values = [f"{expected:.2f}" for _, _, expected, _ in region_inputs]
    unique_region_values = list(dict.fromkeys(region_values))
    region_options = [
        {"value": value, "label": value}
        for value in unique_region_values
    ]
    region_chips = [
        {"value": value, "label": value}
        for value in region_values
    ]
    random.shuffle(region_chips)
    region_fields = []
    for (field_id, label, expected, region), value in zip(region_inputs, region_values):
        field = {
            "id": field_id,
            "label": label,
            "type": "select",
            "input_type": "select",
            "options": region_options,
            "expected": [value],
        }
        field["venn_region"] = region
        region_fields.append(field)

    return {
        "type": "prob_venn",
        "title": "General Probability, Venn Diagrams & Conditional Rules",
        "prompt": prompt,
        "venn_diagram": {
            "p_a_only": p_a_only,
            "p_both": p_intersection,
            "p_b_only": p_b_only,
            "p_neither": p_neither,
            "label_a": event_a,
            "label_b": event_b,
        },
        "steps": [
            {
                "step_num": 1,
                "label": "Label the Venn Diagram Regions:",
                "input_type": "compound",
                "venn_regions": True,
                "diagram_builder": "venn",
                "diagram_chips": region_chips,
                "inputs": region_fields,
                "hint": (
                    "Use the supplied event totals and overlap or union information to find the "
                    "four disjoint regions. What must their probabilities add up to?"
                ),
            },
            {
                "step_num": 2,
                "label": step1_label,
                "input_type": "number",
                "placeholder": "Probability",
                "expected": [step1_answer],
                "tolerance": 0.005,
                "hint": step1_hint,
            },
            _step(3, "Complement / Neither Probability:", [
                _field("venn-neither", "P(Aᶜ ∩ Bᶜ)", p_neither),
                _field("venn-a-only", "P(A ∩ Bᶜ)", p_a_only),
            ], r"Use \(P(A^c\cap B^c)=1-P(A\cup B)\) and \(P(A\cap B^c)=P(A)-P(A\cap B)\)."),
            {
                "step_num": 4,
                "label": "Conditional Probability P(A | B):",
                "input_type": "math",
                "math_symbols": ["frac"],
                "placeholder": "P(A | B)",
                "expected": [p_conditional],
                "tolerance": 0.005,
                "hint": r"Restrict the denominator to event B: \(P(A\mid B)=P(A\cap B)/P(B)\).",
            },
            {
                "step_num": 5,
                "label": "Mutually Exclusive & Independence Check:",
                "input_type": "select",
                "options": [
                    {"value": choice, "label": choice}
                    for choice in independence_choices
                ],
                "expected": [independence_answer],
                "hint": (
                    "Mutual exclusivity depends on whether the intersection is zero. "
                    "Independence requires P(A ∩ B) = P(A)P(B)."
                ),
            },
        ],
        "solution": (
            f"<p><strong>Step 1 — Regions:</strong> "
            f"A only = {p_a_only:.2f}, overlap = {p_intersection:.2f}, "
            f"B only = {p_b_only:.2f}, neither = {p_neither:.2f}.</p>"
            f"<p><strong>Step 2 — Addition rule:</strong> {step1_solution}</p>"
            f"<p><strong>Step 3 — Complements:</strong> "
            f"\\(P(A^c\\cap B^c)=1-{p_union:.2f}={p_neither:.2f}\\), and "
            f"\\(P(A\\cap B^c)={p_a:.2f}-{p_intersection:.2f}={p_a_only:.2f}\\).</p>"
            f"<p><strong>Step 4 — Conditional probability:</strong> "
            f"\\(P(A\\mid B)={p_intersection:.2f}/{p_b:.2f}={p_conditional:.4f}\\).</p>"
            f"<p><strong>Step 5 — Relationship:</strong> {independence_answer}. "
            f"Here \\(P(A)P(B)={p_a:.2f}({p_b:.2f})={p_a * p_b:.2f}\\) and "
            f"\\(P(A\\cap B)={p_intersection:.2f}\\).</p>"
        ),
    }


def generate_empirical_rule_problem(
    reading_difficulty: str = "standard",
) -> Dict[str, Any]:
    if reading_difficulty == "advanced":
        mu = random.choice([58, 60, 64, 70])
        sigma = random.choice([4, 6, 8, 10])
    else:
        mu = random.choice([50, 60, 70, 80])
        sigma = random.choice([5, 10, 15])
    z_score = random.choice([-3, -2, -1, 0, 1, 2, 3])
    observation = mu + z_score * sigma
    empirical_cases = [
        (f"between {mu - sigma} and {mu + sigma}", 0.68, "within one standard deviation"),
        (f"between {mu - 2 * sigma} and {mu + 2 * sigma}", 0.95, "within two standard deviations"),
        (f"between {mu - 3 * sigma} and {mu + 3 * sigma}", 0.997, "within three standard deviations"),
        (f"above {mu + sigma}", 0.16, "above one standard deviation"),
        (f"below {mu - sigma}", 0.16, "below one standard deviation"),
        (f"above {mu + 2 * sigma}", 0.025, "above two standard deviations"),
        (f"below {mu - 2 * sigma}", 0.025, "below two standard deviations"),
        (f"below {mu + sigma}", 0.84, "below one standard deviation above the mean"),
    ]
    interval_question, proportion, interval_description = random.choice(empirical_cases)
    unusual = abs(z_score) > 2
    standing_choices = [
        "Unusual — more than 2 standard deviations from the mean (|z| > 2)",
        "Not unusual — within 2 standard deviations of the mean (|z| ≤ 2)",
    ]
    standing_answer = standing_choices[0] if unusual else standing_choices[1]
    random.shuffle(standing_choices)
    if reading_difficulty == "advanced":
        prompt = (
            "Resting heart rates for adult runners are approximately Normally "
            f"distributed with a mean of {mu} bpm and a standard deviation of "
            f"{sigma} bpm. One runner has a resting heart rate of {observation} bpm. "
            f"Use the Empirical Rule to find the proportion of adult runners whose "
            f"resting heart rates are {interval_question}."
        )
    else:
        prompt = (
            f"Let X represent an adult runner's resting heart rate, where "
            f"\\(X \\sim N(\\mu, \\sigma)\\), with \\(\\mu={mu}\\) bpm and "
            f"\\(\\sigma={sigma}\\) bpm. One observed value is "
            f"\\(x={observation}\\). "
            f"Use the Empirical Rule to find the proportion of observations "
            f"{interval_question}."
        )

    return {
        "type": "empirical_rule",
        "title": "Empirical Rule (68-95-99.7) & z-Score Standing",
        "prompt": prompt,
        "steps": [
            {
                "step_num": 1,
                "label": "Standardize x to a z-Score:",
                "input_type": "math",
                "math_symbols": ["frac"],
                "placeholder": "z",
                "expected": [z_score],
                "tolerance": 0.02,
                "hint": r"Use \(z=(x-\mu)/\sigma\).",
            },
            {
                "step_num": 2,
                "label": "Empirical Rule Proportion:",
                "input_type": "number",
                "placeholder": "Proportion",
                "expected": [proportion],
                "tolerance": 0.005,
                "hint": (
                    "Use the 68-95-99.7 rule: about 68%, 95%, and 99.7% fall within "
                    "1, 2, and 3 standard deviations of the mean."
                ),
            },
            {
                "step_num": 3,
                "label": "Unusualness / Relative Standing:",
                "input_type": "select",
                "options": [
                    {"value": choice, "label": choice} for choice in standing_choices
                ],
                "expected": [standing_answer],
                "hint": "An observation is unusual by this rule when its z-score is more than 2 standard deviations from zero.",
            },
        ],
        "solution": (
            f"<p><strong>Step 1 — Standardize:</strong> "
            f"\\(z=\\frac{{x-\\mu}}{{\\sigma}}=\\frac{{{observation}-{mu}}}{{{sigma}}}="
            f"{z_score}\\).</p>"
            f"<p><strong>Step 2 — Empirical Rule:</strong> The requested region is "
            f"{interval_description}, so its approximate proportion is "
            f"\\({proportion:g}\\).</p>"
            f"<p><strong>Step 3 — Relative standing:</strong> "
            f"\\(|z|={abs(z_score)}\\) is {'greater than' if unusual else 'not greater than'} 2. "
            f"{standing_answer}.</p>"
        ),
    }


def generate_type_errors_problem(
    reading_difficulty: str = "standard",
) -> Dict[str, Any]:
    scenarios = [
        {
            "setting": "A regional water agency",
            "unit": "wells",
            "outcome": "exceeding a drinking-water safety limit",
            "threshold": 0.02,
            "action": "issue a boil-water advisory",
        },
        {
            "setting": "A manufacturer",
            "unit": "devices",
            "outcome": "having a serious defect",
            "threshold": 0.03,
            "action": "halt production and recall the current batch",
        },
        {
            "setting": "A medical-device safety board",
            "unit": "patients",
            "outcome": "experiencing a serious adverse event",
            "threshold": 0.05,
            "action": "pause the rollout and investigate",
        },
    ]
    scenario = random.choice(scenarios)
    threshold = scenario["threshold"]
    threshold_pct = f"{threshold:.0%}"
    type_i = (
        f"Type I error: Reject a true H₀ and {scenario['action']} when the true "
        f"proportion is {threshold_pct}."
    )
    type_ii = (
        f"Type II error: Fail to reject a false H₀ and do not {scenario['action']} "
        f"when the true proportion is greater than {threshold_pct}."
    )
    wrong_type_i = (
        f"Type I error: Fail to reject a false H₀ when the true proportion is "
        f"greater than {threshold_pct}."
    )
    wrong_type_ii = (
        f"Type II error: Reject a true H₀ and {scenario['action']} when the true "
        f"proportion is {threshold_pct}."
    )
    error_choices = [type_i, type_ii, wrong_type_i, wrong_type_ii]
    step1_choices = list(error_choices)
    step2_choices = list(error_choices)
    random.shuffle(step1_choices)
    random.shuffle(step2_choices)

    power_choices = [
        "Holding the effect size and α fixed, increasing n generally increases Power (1 − β). Increasing α also generally increases Power, but raises the Type I error risk.",
        "Holding the effect size fixed, increasing n generally decreases Power (1 − β). Increasing α also decreases Power and raises the Type II error risk.",
        "Power is the probability of a Type I error (α), so changing n does not affect Power.",
        "Holding n fixed, lowering α generally increases Power and decreases the Type II error probability β.",
    ]
    power_answer = power_choices[0]
    random.shuffle(power_choices)
    prompt = (
        f"{scenario['setting']} tests whether the true proportion \\(p\\) of {scenario['unit']} "
        f"{scenario['outcome']} is greater than {threshold_pct}. The hypotheses are "
        f"\\(H_0:p={threshold:.2f}\\) versus \\(H_a:p>{threshold:.2f}\\). "
        f"If the evidence supports \\(H_a\\), the decision is to {scenario['action']}."
    )
    if reading_difficulty == "advanced":
        prompt += (
            " Decision-makers want to balance the cost of an unnecessary response "
            "against the risk of overlooking a real increase."
        )

    return {
        "type": "type_errors",
        "title": "Type I & Type II Errors and Statistical Power",
        "prompt": prompt,
        "steps": [
            {
                "step_num": 1,
                "label": "Identify a Type I Error in Context:",
                "input_type": "select",
                "options": [{"value": choice, "label": choice} for choice in step1_choices],
                "expected": [type_i],
                "hint": "A Type I error rejects a true null hypothesis: it is a false alarm.",
            },
            {
                "step_num": 2,
                "label": "Identify a Type II Error in Context:",
                "input_type": "select",
                "options": [{"value": choice, "label": choice} for choice in step2_choices],
                "expected": [type_ii],
                "hint": "A Type II error fails to reject a false null hypothesis: the real increase is missed.",
            },
            {
                "step_num": 3,
                "label": "Consequence & Power Relationship:",
                "input_type": "select",
                "options": [{"value": choice, "label": choice} for choice in power_choices],
                "expected": [power_answer],
                "hint": r"Power is \(1-\beta\). Increasing sample size or α generally increases power, with a higher α also increasing Type I risk.",
            },
        ],
        "solution": (
            f"<p><strong>Step 1 — Type I:</strong> {type_i} The agency acts even though "
            f"the null benchmark is true.</p>"
            f"<p><strong>Step 2 — Type II:</strong> {type_ii} The true increase is missed, "
            f"so the decision-maker does not respond.</p>"
            f"<p><strong>Step 3 — Power:</strong> {power_answer} "
            r"Power is \(1-\beta\), the probability of rejecting a false null hypothesis.</p>"
        ),
    }


def _probability_tree_svg(
    p_a: float,
    p_b_given_a: float,
    p_b_given_not_a: float,
) -> str:
    rates = {
        "p_a": p_a,
        "p_not_a": 1 - p_a,
        "p_b_given_a": p_b_given_a,
        "p_not_b_given_a": 1 - p_b_given_a,
        "p_b_given_not_a": p_b_given_not_a,
        "p_not_b_given_not_a": 1 - p_b_given_not_a,
    }

    def value(slot: str) -> str:
        return f"{rates[slot]:.2f}"

    return (
        '<figure class="probability-tree-figure" style="max-width:760px;margin:12px auto;">'
        '<figcaption>Reference probability tree</figcaption>'
        '<div class="probability-tree-workspace">'
        '<svg class="probability-tree-svg" viewBox="0 0 760 360" role="img" '
        'aria-label="Two-stage tree with event A branches followed by conditional event B branches" '
        'style="display:block;width:100%;height:auto;font-family:system-ui,sans-serif;">'
        '<circle cx="60" cy="180" r="5" fill="#334155"/>'
        '<line x1="65" y1="180" x2="220" y2="75" stroke="#64748b" stroke-width="2"/>'
        '<line x1="65" y1="180" x2="220" y2="285" stroke="#64748b" stroke-width="2"/>'
        '<text x="80" y="128" text-anchor="middle" font-size="13">'
        '<tspan dy="-10">A · P(A) = </tspan>'
        f'<tspan data-tree-value="p_a">{value("p_a")}</tspan></text>'
        '<text x="80" y="232" text-anchor="middle" font-size="13">'
        '<tspan dy="18">Aᶜ · P(Aᶜ) = </tspan>'
        f'<tspan data-tree-value="p_not_a">{value("p_not_a")}</tspan></text>'
        '<circle cx="220" cy="75" r="4" fill="#334155"/>'
        '<circle cx="220" cy="285" r="4" fill="#334155"/>'
        '<line x1="224" y1="75" x2="475" y2="20" stroke="#2563eb" stroke-width="2"/>'
        '<line x1="224" y1="75" x2="475" y2="130" stroke="#64748b" stroke-width="2"/>'
        '<line x1="224" y1="285" x2="475" y2="230" stroke="#2563eb" stroke-width="2"/>'
        '<line x1="224" y1="285" x2="475" y2="340" stroke="#64748b" stroke-width="2"/>'
        '<text x="300" y="40" text-anchor="middle" font-size="12">'
        '<tspan dy="-10">B · P(B | A) = </tspan>'
        f'<tspan data-tree-value="p_b_given_a">{value("p_b_given_a")}</tspan></text>'
        '<text x="260" y="97" text-anchor="middle" font-size="12">'
        '<tspan dy="18">Bᶜ · P(Bᶜ | A) = </tspan>'
        f'<tspan data-tree-value="p_not_b_given_a">{value("p_not_b_given_a")}</tspan></text>'
        '<text x="270" y="262" text-anchor="middle" font-size="12">'
        '<tspan dy="-10">B · P(B | Aᶜ) = </tspan>'
        f'<tspan data-tree-value="p_b_given_not_a">{value("p_b_given_not_a")}</tspan></text>'
        '<text x="270" y="315" text-anchor="middle" font-size="12">'
        '<tspan dy="18">Bᶜ · P(Bᶜ | Aᶜ) = </tspan>'
        f'<tspan data-tree-value="p_not_b_given_not_a">{value("p_not_b_given_not_a")}</tspan></text>'
        '<line x1="475" y1="20" x2="535" y2="20" stroke="#94a3b8"/>'
        '<line x1="475" y1="130" x2="535" y2="130" stroke="#94a3b8"/>'
        '<line x1="475" y1="230" x2="535" y2="230" stroke="#94a3b8"/>'
        '<line x1="475" y1="340" x2="535" y2="340" stroke="#94a3b8"/>'
        '<text x="545" y="25" font-size="13">A ∩ B</text>'
        '<text x="545" y="135" font-size="13">A ∩ Bᶜ</text>'
        '<text x="545" y="235" font-size="13">Aᶜ ∩ B</text>'
        '<text x="545" y="345" font-size="13">Aᶜ ∩ Bᶜ</text>'
        '</svg></div></figure>'
    )


def _probability_tree_builder_placeholder() -> str:
    return (
        '<section class="probability-tree-builder" '
        'aria-label="Interactive probability tree builder"></section>'
    )


def generate_prob_tree_problem(
    reading_difficulty: str = "standard", drill: str = "",
) -> Dict[str, Any]:
    if reading_difficulty not in ("standard", "advanced"):
        raise ValueError(f"Unknown reading difficulty: {reading_difficulty}")
    p_a, p_b_given_a, p_b_given_not_a = random.choice([
        (0.20, 0.80, 0.10),
        (0.30, 0.70, 0.20),
        (0.15, 0.90, 0.25),
        (0.25, 0.60, 0.15),
        (0.25, 0.60, 0.60),
    ])
    p_not_a = round(1 - p_a, 4)
    p_not_b_given_a = round(1 - p_b_given_a, 4)
    p_not_b_given_not_a = round(1 - p_b_given_not_a, 4)
    joint_a_b = round(p_a * p_b_given_a, 4)
    joint_not_a_b = round(p_not_a * p_b_given_not_a, 4)
    p_b = round(joint_a_b + joint_not_a_b, 4)
    p_a_given_b = round(joint_a_b / p_b, 4)
    independent = math.isclose(p_b_given_a, p_b, abs_tol=1e-12)
    if reading_difficulty == "advanced":
        scenario = random.choice([
            {
                "population": "patients screened for a condition",
                "event_a": "Has the condition",
                "event_not_a": "Does not have the condition",
                "event_b": "Positive test",
                "event_not_b": "Negative test",
                "base_rate": "condition prevalence",
                "rate_given_a": "positive-test rate among patients with the condition",
                "rate_given_not_a": "positive-test rate among patients without the condition",
                "group_a": "patients with the condition",
                "group_not_a": "patients without the condition",
                "stage_two_event": "positive test",
                "interpretation": "Among patients with a positive test, the proportion who have the condition.",
                "reverse": "Among patients with the condition, the proportion who receive a positive test.",
                "joint": "The proportion of all patients who have the condition and receive a positive test.",
            },
            {
                "population": "manufactured components inspected by a quality system",
                "event_a": "Defective",
                "event_not_a": "Not defective",
                "event_b": "Flagged by the inspection",
                "event_not_b": "Not flagged by the inspection",
                "base_rate": "defect rate",
                "rate_given_a": "flag rate among defective components",
                "rate_given_not_a": "flag rate among nondefective components",
                "group_a": "defective components",
                "group_not_a": "nondefective components",
                "stage_two_event": "inspection flag",
                "interpretation": "Among flagged components, the proportion that are defective.",
                "reverse": "Among defective components, the proportion that are flagged.",
                "joint": "The proportion of all components that are defective and flagged.",
            },
            {
                "population": "incoming email messages screened by a filter",
                "event_a": "Spam",
                "event_not_a": "Legitimate",
                "event_b": "Flagged by the filter",
                "event_not_b": "Not flagged by the filter",
                "base_rate": "spam prevalence",
                "rate_given_a": "flag rate among spam messages",
                "rate_given_not_a": "flag rate among legitimate messages",
                "group_a": "spam messages",
                "group_not_a": "legitimate messages",
                "stage_two_event": "filter flag",
                "interpretation": "Among flagged messages, the proportion that are spam.",
                "reverse": "Among spam messages, the proportion that are flagged.",
                "joint": "The proportion of all messages that are spam and flagged.",
            },
        ])
        prompt_intro = (
            f"In a group of {scenario['population']}, the {scenario['base_rate']} is "
            f"{p_a:.0%}. The rate of a {scenario['stage_two_event']} is "
            f"{p_b_given_a:.0%} among {scenario['group_a']} and "
            f"{p_b_given_not_a:.0%} among {scenario['group_not_a']}."
        )
        if not drill:
            prompt_intro += (
                " Use the event and rate chips to build and label the tree; do not assume which "
                "event belongs at Stage 1."
            )
    else:
        scenario = {
            "population": "trials",
            "event_a": "is in Event A",
            "event_not_a": "is not in Event A",
            "event_b": "is in Event B",
            "event_not_b": "is not in Event B",
            "interpretation": "Among outcomes where B occurs, the proportion that also satisfy A.",
            "reverse": "Among outcomes where A occurs, the proportion that also satisfy B.",
            "joint": "The proportion of all outcomes that satisfy both A and B.",
        }
        prompt_intro = (
            f"Consider events A and B. Given P(A) = {p_a:.2f}, "
            f"P(B | A) = {p_b_given_a:.2f}, and "
            f"P(B | Aᶜ) = {p_b_given_not_a:.2f}."
        )
    if reading_difficulty == "advanced":
        if "email" in scenario["population"]:
            prompt_intro += (
                " A filter's hit rate among spam messages is not the fraction of flagged "
                "messages that are spam: prevalence and false positives affect the flagged group. "
                "Bayes' Rule reverses the conditioning from test accuracy P(Flag | Spam) to "
                "predictive value P(Spam | Flag)."
            )
        else:
            prompt_intro += (
                " The rate of a positive result among units with the condition is not the same "
                "as the proportion with the condition among positive results; the overall rate "
                "and false positives change that group. Bayes' Rule reverses the conditioning."
            )
    if reading_difficulty == "standard":
        probability_labels = {
            "p_a": f"P(A) = {p_a:.2f}",
            "p_b_given_a": f"P(B | A) = {p_b_given_a:.2f}",
            "p_b_given_not_a": f"P(B | Aᶜ) = {p_b_given_not_a:.2f}",
        }
        event_labels = {
            "a": "Event A",
            "not_a": "Not Event A",
            "b": "Event B",
            "not_b": "Not Event B",
        }
        if not drill:
            prompt_intro += (
                " Use A for the event label placed on the upper Stage 1 branch and B for "
                "the Stage 2 event label placed on the upper branch under A."
            )
    else:
        probability_labels = {
            "p_a": f"{p_a:.0%} {scenario['base_rate']}",
            "p_b_given_a": f"{p_b_given_a:.0%} {scenario['rate_given_a']}",
            "p_b_given_not_a": f"{p_b_given_not_a:.0%} {scenario['rate_given_not_a']}",
        }
        event_labels = {
            "a": scenario["event_a"],
            "not_a": scenario["event_not_a"],
            "b": scenario["event_b"],
            "not_b": scenario["event_not_b"],
        }
        if not drill:
            prompt_intro += (
                " After building the tree, use A for the event on the upper Stage 1 branch "
                "and B for the event on the upper Stage 2 branch beneath it."
            )
    prompt = f"{prompt_intro}{_probability_tree_builder_placeholder() if not drill else _probability_tree_svg(p_a, p_b_given_a, p_b_given_not_a)}"
    event_options = [
        {"value": value, "label": value}
        for value in dict.fromkeys(event_labels.values())
    ]
    probability_chips = [
        {"value": key, "label": label}
        for key, label in probability_labels.items()
    ]
    random.shuffle(probability_chips)

    def tree_event_field(branch: str, event_key: str) -> Dict[str, Any]:
        return {
            "id": f"tree-event-{branch}",
            "label": f"Event label on {branch.replace('-', ' ')} branch",
            "type": "select",
            "input_type": "select",
            "options": event_options,
            "expected": [event_labels[event_key]],
            "tree_branch": branch,
            "tree_part": "event",
        }

    def tree_rate_field(branch: str, rate_key: str) -> Dict[str, Any]:
        return {
            "id": f"tree-rate-{branch}",
            "label": f"Probability on {branch.replace('-', ' ')} branch",
            "type": "select",
            "input_type": "select",
            "options": probability_chips,
            "expected": [rate_key],
            "tree_branch": branch,
            "tree_part": "probability",
        }

    def tree_complement_field(branch: str, label: str, value: float) -> Dict[str, Any]:
        field = _field(f"tree-rate-{branch}", label, value)
        field.update({
            "tree_branch": branch,
            "tree_part": "probability",
            "placeholder": "Enter complement",
        })
        return field

    tree_mapping_fields = [
        tree_event_field("a", "a"),
        tree_rate_field("a", "p_a"),
        tree_event_field("not-a", "not_a"),
        tree_complement_field("not-a", "Missing complement on not-A branch", p_not_a),
        tree_event_field("b-given-a", "b"),
        tree_rate_field("b-given-a", "p_b_given_a"),
        tree_event_field("not-b-given-a", "not_b"),
        tree_complement_field(
            "not-b-given-a", "Missing complement on B-complement given A branch",
            p_not_b_given_a
        ),
        tree_event_field("b-given-not-a", "b"),
        tree_rate_field("b-given-not-a", "p_b_given_not_a"),
        tree_event_field("not-b-given-not-a", "not_b"),
        tree_complement_field(
            "not-b-given-not-a", "Missing complement on not-B given not-A branch",
            p_not_b_given_not_a,
        ),
    ]
    tree_branches = [
        {"id": "a", "stage": 1, "parent": "root"},
        {"id": "not-a", "stage": 1, "parent": "root"},
        {"id": "b-given-a", "stage": 2, "parent": "a"},
        {"id": "not-b-given-a", "stage": 2, "parent": "a"},
        {"id": "b-given-not-a", "stage": 2, "parent": "not-a"},
        {"id": "not-b-given-not-a", "stage": 2, "parent": "not-a"},
    ]
    joint_fields = [
        _field("tree-a-and-b", "P(A ∩ B)", joint_a_b),
        _field("tree-not-a-and-b", "P(Aᶜ ∩ B)", joint_not_a_b),
        _field("tree-p-b", "P(B)", p_b),
        _field("tree-a-given-b", "P(A | B)", p_a_given_b),
    ]
    steps = [
        {
            "step_num": 1,
            "label": "Build and Label the Probability Tree:",
            "input_type": "compound",
            "diagram_builder": "tree",
            "tree_branches": tree_branches,
            "tree_event_chips": [
                {"value": value, "label": value}
                for value in dict.fromkeys(event_labels.values())
            ],
            "tree_probability_chips": probability_chips,
            "inputs": tree_mapping_fields,
            "hint": "Build the first split, then each conditional split. Which chips label the events, which given rate belongs on each branch, and what complement is missing on each paired branch?",
        },
        {
            "step_num": 2,
            "label": "Joint Paths, Total Probability & Bayes' Rule:",
            "input_type": "compound",
            "inputs": joint_fields,
            "hint": "Multiply the branch probabilities along each path ending in B, add those joint paths for P(B), then use the joint path and total to find P(A | B).",
        },
        {
            "step_num": 3,
            "label": "Contextual Interpretation & Independence:",
            "input_type": "compound",
            "inputs": [
                _select_component(
                    "tree-independent", "Relationship between A and B",
                    ["Independent", "Dependent"],
                    "Independent" if independent else "Dependent",
                ),
                _select_component(
                    "tree-interpretation", "Meaning of P(A | B)",
                    [
                        scenario["interpretation"],
                        scenario["reverse"],
                        scenario["joint"],
                    ],
                    scenario["interpretation"],
                ),
            ],
            "hint": "For independence, compare the conditional rate of B in the A group with B's overall rate. For P(A | B), which event defines the restricted group?",
        },
    ]
    if drill == "prob_tree_joint":
        steps = [{
            "step_num": 1,
            "label": "Joint Paths & Total Probability:",
            "input_type": "compound",
            "inputs": joint_fields[:3],
            "hint": "Complete the missing branch, multiply along each path ending in B, then add those paths.",
        }]
    elif drill == "prob_tree_bayes":
        steps = [{
            "step_num": 1,
            "label": "Reverse Conditional Probability:",
            "input_type": "number",
            "id": "tree-a-given-b",
            "placeholder": "P(A | B)",
            "expected": [p_a_given_b],
            "tolerance": 0.005,
            "hint": "Use Bayes' Rule: divide the joint path probability P(A ∩ B) by the total probability P(B).",
        }]
    titles = {
        "prob_tree": "Tree Diagrams & Conditional Probability",
        "prob_tree_joint": "Tree Diagram: Joint Paths & Total Probability",
        "prob_tree_bayes": "Tree Diagram: Bayes' Rule",
    }
    return {
        "type": drill or "prob_tree",
        "title": titles[drill or "prob_tree"],
        "prompt": prompt,
        "steps": steps,
        "solution": (
            f"<p>Complete each branch with its complement, then multiply along "
            f"each path to B: P(A ∩ B) = {joint_a_b:.4f} and "
            f"P(Aᶜ ∩ B) = {joint_not_a_b:.4f}.</p>"
            f"<p>P(B) is the sum of those paths, {p_b:.4f}; Bayes' Rule gives "
            f"P(A | B) = P(A ∩ B) / P(B) = {p_a_given_b:.4f}. "
            f"The events are {'independent' if independent else 'dependent'}.</p>"
        ),
    }


def generate_foundations_problem(
    topic: str, reading_difficulty: str = "standard"
) -> Dict[str, Any]:
    if reading_difficulty not in ("standard", "advanced", "challenge"):
        raise ValueError(f"Unknown reading difficulty: {reading_difficulty}")
    base_difficulty = "advanced" if reading_difficulty == "challenge" else reading_difficulty
    generators = {
        "eda_graphs": lambda: generate_eda_graph_compare_problem(base_difficulty),
        "eda_graph_single": lambda: generate_eda_graph_single_problem(base_difficulty),
        "eda_graph_compare": lambda: generate_eda_graph_compare_problem(base_difficulty),
        "drill_graph_shape": lambda: _generate_graph_drill("drill_graph_shape", base_difficulty),
        "drill_graph_stats": lambda: _generate_graph_drill("drill_graph_stats", base_difficulty),
        "drill_graph_compare": lambda: _generate_graph_drill("drill_graph_compare", base_difficulty),
        "eda_variables": lambda: generate_eda_variables_problem(base_difficulty),
        "eda_summary": lambda: generate_eda_summary_problem(reading_difficulty),
        "rv_transform_combine": lambda: generate_rv_transform_combine_problem(base_difficulty),
        "prob_twoway": lambda: generate_twoway_prob_problem(base_difficulty),
        "prob_tree": lambda: generate_prob_tree_problem(base_difficulty),
        "prob_tree_joint": lambda: generate_prob_tree_problem(base_difficulty, "prob_tree_joint"),
        "prob_tree_bayes": lambda: generate_prob_tree_problem(base_difficulty, "prob_tree_bayes"),
        "prob_venn": lambda: generate_venn_prob_problem(base_difficulty),
        "empirical_rule": lambda: generate_empirical_rule_problem(base_difficulty),
        "type_errors": lambda: generate_type_errors_problem(base_difficulty),
    }
    if topic not in generators:
        raise ValueError(f"Unknown foundations topic: {topic}")
    return generators[topic]()
