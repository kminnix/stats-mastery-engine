"""Combined quantitative Data tab: frequency tables, X/Y detection, import, and saved-state migration."""
import json
import shutil
import statistics
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
GRAPHER = ROOT / "app" / "static" / "stats_grapher.js"
TEMPLATE = ROOT / "app" / "templates" / "stats_workspace.html"

HARNESS = r"""
const fs = require('fs');
const fields = {};
const field = id => fields[id] || (fields[id] = { value: '', hidden: false, textContent: '' });
['stats-var-x-1var', 'stats-var-x-2var'].forEach(id => { field(id).value = 'X'; });
field('stats-var-y-2var').value = 'Y';
const store = {};
global.localStorage = { getItem: key => store[key] ?? null, setItem: (key, value) => { store[key] = String(value); } };
global.window = { dockManager: { register() {} }, innerWidth: 800, innerHeight: 600 };
global.document = { getElementById: field, addEventListener() {}, createElement: () => ({}), createElementNS: () => ({}) };
console.error = () => {};
const anchor = "    document.addEventListener('DOMContentLoaded', () => {";
const source = fs.readFileSync(process.argv[process.argv.length - 2], 'utf8');
if (!source.includes(anchor)) throw new Error('anchor missing');
eval(source.replace(anchor, `
    window.t = { state, summary, parseQuantRows, numericImportPlan, inferenceData, quantMode, hydrateStatsState, store, fields };
${anchor}`));
const t = window.t;
const out = {};
const scenario = JSON.parse(process.argv[process.argv.length - 1]);
"""


def run_node(body: str, scenario: dict | None = None) -> dict:
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js is required to exercise stats_grapher.js")
    script = HARNESS + body + "\nprocess.stdout.write(JSON.stringify(out));"
    result = subprocess.run(
        [node, "-e", script, "--", str(GRAPHER), json.dumps(scenario or {})],
        capture_output=True, text=True, check=False,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def exclusive_quartiles(values):
    ordered = sorted(values)
    n = len(ordered)
    return statistics.median(ordered[: n // 2]), statistics.median(ordered[(n + 1) // 2:])


def test_template_has_single_quantitative_tab_with_freq_column():
    html = TEMPLATE.read_text(encoding="utf-8")
    assert 'data-mode="data"' in html
    assert 'data-mode="one"' not in html and 'data-mode="two"' not in html
    assert "1-Variable Data" not in html and "2-Variable &amp; Regression" not in html
    assert 'id="stats-freq-heading"' in html
    # Ids kept so saved names and plot labels keep working.
    for element_id in ("stats-var-x-1var", "stats-var-x-2var", "stats-var-y-2var", "stats-y-heading"):
        assert f'id="{element_id}"' in html


@pytest.mark.parametrize("values,freqs", [
    ([2, 5, 6, 11, 12], [3, 3, 2, 2, 4]),
    ([1.5, 2.5, 4], [1, 0, 6]),       # zero frequency is allowed
    ([7], [5]),                        # single value repeated
])
def test_frequency_rows_expand_to_weighted_one_variable_stats(values, freqs):
    rows = [[str(v), "", str(f)] for v, f in zip(values, freqs)] + [["", "", ""]]
    out = run_node("""
const parsed = t.parseQuantRows(scenario.rows);
const s = t.summary(parsed.values);
Object.assign(out, { kind: parsed.kind, weighted: parsed.weighted, n: s.n, mean: s.mean, sd: s.sd,
    q1: s.q1, med: s.median, q3: s.q3, min: s.min, max: s.max });
""", {"rows": rows})
    expanded = [v for v, f in zip(values, freqs) for _ in range(f)]
    assert out["kind"] == "one" and out["weighted"] is True
    assert out["n"] == len(expanded) == sum(freqs)
    assert out["mean"] == pytest.approx(statistics.mean(expanded))
    if len(expanded) > 1:
        assert out["sd"] == pytest.approx(statistics.stdev(expanded))
        q1, q3 = exclusive_quartiles(expanded)
        assert (out["q1"], out["q3"]) == (pytest.approx(q1), pytest.approx(q3))
    assert out["med"] == pytest.approx(statistics.median(expanded))
    assert (out["min"], out["max"]) == (min(expanded), max(expanded))


@pytest.mark.parametrize("rows,message", [
    ([["2", "", "1.5"]], "whole number"),
    ([["2", "", "-1"]], "whole number"),
    ([["2", "", "3"], ["5", "", ""]], "whole number"),   # Freq must be filled for every row
    ([["", "", "3"]], "finite X"),
    ([["2", "", "0"], ["4", "", "0"]], "add up to 0"),
    ([["2", "", "100001"]], "100,000"),
    ([["1", "2", "3"]], "Clear the Freq column"),        # Freq + Y is ambiguous
    ([["1", "abc", ""]], "finite X and Y"),
])
def test_invalid_frequency_or_pair_rows_report_errors(rows, message):
    out = run_node("out.result = t.parseQuantRows(scenario.rows);", {"rows": rows})
    assert message in out["result"]["error"]


def test_y_column_switches_to_regression_and_blank_y_stays_one_variable():
    out = run_node("""
out.one = t.parseQuantRows([['1', '', ''], ['2', '', ''], ['', '', '']]);
out.two = t.parseQuantRows([['1', '2', ''], ['2', '4', ''], ['', '', '']]);
out.empty = t.parseQuantRows([['', '', ''], ['', '', '']]);
t.state.rows.data = [['1', '', ''], ['2', '5', '']];
out.mode = t.quantMode();
""")
    assert out["one"]["kind"] == "one" and out["one"]["values"] == [1, 2] and not out["one"]["weighted"]
    assert out["two"]["kind"] == "two" and out["two"]["pairs"] == [[1, 2], [2, 4]]
    assert out["empty"]["empty"] is True
    assert out["mode"] == "two"


def test_import_plan_detects_value_frequency_table():
    table = {"headers": ["Value", "Frequency"],
             "rows": [["2", "3"], ["5", "3"], ["6", "2"], ["11", "2"], ["12", "4"]]}
    out = run_node("out.plan = t.numericImportPlan(scenario.table);", {"table": table})
    plan = out["plan"]
    assert plan["weighted"] is True and plan["xName"] == "Value" and plan["yName"] == ""
    assert plan["rows"] == [["2", "", "3"], ["5", "", "3"], ["6", "", "2"], ["11", "", "2"], ["12", "", "4"]]


def test_import_plan_handles_horizontal_and_relative_frequency_tables():
    horizontal = {"headers": [], "rows": [["Goals", "0", "1", "2"], ["Frequency", "4", "6", "1"]]}
    with_relative = {"headers": ["Pets", "Count", "Relative frequency"],
                     "rows": [["0", "5", "0.25"], ["1", "10", "0.5"], ["2", "5", "0.25"]]}
    out = run_node("""
out.horizontal = t.numericImportPlan(scenario.horizontal);
out.relative = t.numericImportPlan(scenario.relative);
""", {"horizontal": horizontal, "relative": with_relative})
    assert out["horizontal"]["rows"] == [["0", "", "4"], ["1", "", "6"], ["2", "", "1"]]
    assert out["horizontal"]["xName"] == "Goals"
    assert out["relative"]["weighted"] is True
    assert out["relative"]["rows"] == [["0", "", "5"], ["1", "", "10"], ["2", "", "5"]]


def test_import_plan_two_numeric_columns_go_to_x_y_and_ids_are_skipped():
    bivariate = {"headers": ["Hours", "Score"], "rows": [["1", "60"], ["2", "70"], ["3", "85"]]}
    with_ids = {"headers": ["Student", "Score"], "rows": [["1", "60"], ["2", "70"], ["3", "85"]]}
    decimal_counts = {"headers": ["Value", "Frequency"], "rows": [["1", "0.5"], ["2", "1.5"]]}
    out = run_node("""
out.bivariate = t.numericImportPlan(scenario.bivariate);
out.ids = t.numericImportPlan(scenario.ids);
out.decimal = t.numericImportPlan(scenario.decimal);
""", {"bivariate": bivariate, "ids": with_ids, "decimal": decimal_counts})
    assert out["bivariate"]["rows"][0] == ["1", "60", ""]
    assert (out["bivariate"]["xName"], out["bivariate"]["yName"]) == ("Hours", "Score")
    assert out["ids"]["rows"] == [["60", "", ""], ["70", "", ""], ["85", "", ""]]
    # Non-integer "frequencies" are not treated as counts.
    assert out["decimal"]["weighted"] is False


def test_one_sample_inference_from_data_uses_frequencies():
    out = run_node("""
t.state.rows.data = [['10', '', '2'], ['20', '', '3'], ['', '', '']];
out.one = t.inferenceData('one', false);
t.state.rows.data = [['1', '3', ''], ['2', '5', ''], ['4', '', '']];
out.two = t.inferenceData('two', false);
t.state.rows.data = [['1', '3', ''], ['2', '5', '']];
out.paired = t.inferenceData('two', true);
""")
    assert out["one"] == [[10, 10, 20, 20, 20]]
    assert out["two"] == [[1, 2, 4], [3, 5]]
    assert out["paired"] == [[1, 3], [2, 5]]


def test_legacy_saved_state_migrates_to_combined_table():
    legacy = {
        "rows": {"one": [["4"], ["8"], [""]], "two": [["1", "2"], ["3", "4"], ["", ""]]},
        "categories": {"orientation": "response-rows", "view": "one", "rows": ["Yes"], "columns": ["A"],
                       "counts": [[""]]},
        "mode": "two", "plot": {"one": "boxplot", "two": "residual", "categorical": "mosaic"},
        "stems": "single", "notation": "ab",
        "names": {"stats-var-x-1var": "Len", "stats-var-x-2var": "Hours", "stats-var-y-2var": "Score"},
    }
    out = run_node("""
t.store['qederam_stats_state'] = JSON.stringify(scenario.legacy);
t.hydrateStatsState();
Object.assign(out, { rows: t.state.rows.data, mode: t.state.mode, plot: t.state.plot,
    x1: t.fields['stats-var-x-1var'].value, x2: t.fields['stats-var-x-2var'].value,
    error: t.fields['stats-storage-error']?.textContent || '' });
""", {"legacy": legacy})
    assert out["rows"] == [["1", "2", ""], ["3", "4", ""], ["", "", ""]]
    assert out["mode"] == "two"
    assert out["plot"]["two"] == "residual" and out["plot"]["one"] == "boxplot"
    assert out["x1"] == out["x2"] == "Hours"
    assert out["error"] == ""
