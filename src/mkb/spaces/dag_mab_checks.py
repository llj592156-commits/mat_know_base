"""Translate explicit DAG artifact contracts into deterministic MAB checks."""

import math
import re
from pathlib import Path
from pprint import pformat
from textwrap import indent

TEST_SCRIPT = "tests/test_dag_checks.py"
RUNTIME = Path(__file__).resolve().with_name("dag_mab_runtime.py")
IDENTIFIER = r"[A-Za-z_][A-Za-z_0-9]*"
NUMBER = r"[+-]?(?:\d+(?:\.\d+)?|\.\d+)(?:[eE][+-]?\d+)?"
OP = r"<=|>=|<|>"
KEY_LIST = rf"{IDENTIFIER}(?:(?:\s*,\s*(?:and\s+)?|\s+and\s+){IDENTIFIER})*"
KEY_MARKER = r"(?:with\s+(?:the\s+)?(?:required\s+)?keys?\s*[:=]?\s*|keys?\s*:\s*)"
MATH_KEYS = {
    "window_low_angstrom2", "neff", "relative_error", "sigma_tmsd_S_per_cm", "sigma_S_per_cm",
}
SCHEMA_CLAUSE = re.compile(
    r"(?:all (?:the )?required keys are present|every numeric value is finite|"
    r"the JSON summary parses|(?:all )?numeric values are finite|finite values|"
    r"writes (?:its |the )?JSON with (?:all )?(?:the )?required keys|"
    r"(?:the )?JSON (?:file |artifact )?(?:is valid|parses|contains (?:all )?(?:the )?required keys))\.?$",
    re.I,
)
SYNTAX_CLAUSE = re.compile(
    r"(?:all |the )?(?:declared )?(?:Python (?:files|modules)|modules) "
    r"(?:compile(?: successfully)?|import(?: successfully)?|compile and import(?: successfully)?)\.?$",
    re.I,
)


def json_contracts(paths, entry, prompt):
    issue = entry.get("issue") or {}
    boundary = issue.get("specification_boundary") or {}
    lines = [prompt]
    for source in (entry, issue, boundary):
        contract = source.get("output_interface_contract")
        if isinstance(contract, str):
            lines.append(contract)
        elif isinstance(contract, list):
            lines.extend(line for line in contract if isinstance(line, str))

    artifacts = {}
    for path in paths:
        if not path.lower().endswith(".json"):
            continue
        top, records = {}, {}
        filename = re.escape(path)
        for line in lines:
            line = line.replace("`", "")
            for mention in re.finditer(rf"(?<![\w/])(?:{filename}|{re.escape(Path(path).name)})\b", line):
                tail = line[mention.end():]
                record_keys = re.match(rf"\s*(?:\(\s*|with\s+one\s+)?(?:entry\s+)?per material\s*:\s*({KEY_LIST})", tail, re.I)
                explicit = re.match(rf"\s*[(:]?\s*{KEY_MARKER}({KEY_LIST})", tail, re.I)
                tuple_keys = re.match(rf"\s*\(\s*({KEY_LIST})(?=\s*[,)])", tail)
                if record_keys:
                    records.update(dict.fromkeys(re.findall(IDENTIFIER, record_keys[1])))
                elif explicit:
                    keys = re.findall(IDENTIFIER, explicit[1])
                    if re.match(r"\s+per material\b", tail[explicit.end():], re.I):
                        records.update(dict.fromkeys(key for key in keys if key not in top))
                    else:
                        top.update(dict.fromkeys(keys))
                elif tuple_keys:
                    top.update(dict.fromkeys(re.findall(IDENTIFIER, tuple_keys[1])))
                    per_material = re.match(rf",\s*per-material\s+({IDENTIFIER})\s*\)", tail[tuple_keys.end():], re.I)
                    if per_material:
                        records[per_material[1]] = None
        artifacts[path] = (tuple(top), tuple(key for key in records if key not in top))
    return artifacts


def _apply_bound(bounds, operator, number):
    number = float(number)
    if not math.isfinite(number):
        return
    side = "min" if operator.startswith(">") else "max"
    if operator == ">":
        number = 1e-9 if number == 0 else math.nextafter(number, math.inf)
    elif operator == "<":
        number = math.nextafter(number, -math.inf)
    if math.isfinite(number):
        combine = max if side == "min" else min
        bounds[side] = combine(bounds.get(side, number), number)


def numeric_rules(clause, artifacts):
    """Recognize direct scalar bounds and leave ambiguous artifact mappings to the judge."""
    clause = clause.translate(str.maketrans({"≤": "<=", "≥": ">=", "−": "-", "`": None}))
    if re.search(r"\bor\b", clause, re.I):
        return None
    direct = re.match(
        rf"^(?:(?:{NUMBER})\s*(?:{OP})\s*)?(?P<key>{IDENTIFIER})"
        rf"(?=\s*(?:{OP}|(?:lies\s+)?in\s*\[))",
        clause, re.I,
    )
    if not direct:
        return None
    key = direct["key"]
    candidates = [path for path, (keys, _) in artifacts.items() if key in keys]
    mentioned = [path for path in candidates if path in clause or Path(path).name in clause]
    candidates = mentioned or candidates
    if len(candidates) != 1:
        return None

    escaped_key = re.escape(key)
    bounds = {}
    interval = re.match(rf"{escaped_key}\s+(?:lies\s+)?in\s*\[\s*({NUMBER})\s*,\s*({NUMBER})\s*\]", clause, re.I)
    if interval:
        _apply_bound(bounds, ">=", interval[1])
        _apply_bound(bounds, "<=", interval[2])
    else:
        before = re.match(rf"({NUMBER})\s*({OP})\s*{escaped_key}\b", clause)
        after = re.match(
            rf"\s*({OP})\s*({NUMBER})(?![\w+*/^\-]|\.\d)",
            clause[direct.end():],
        )
        if not after:
            return None
        if before:
            _apply_bound(bounds, before[2].translate(str.maketrans("<>", "><")), before[1])
        _apply_bound(bounds, after[1], after[2])
    if key == "relative_error" and "max" in bounds:
        bounds.setdefault("min", 0.0)
    if not bounds or bounds.get("min", -math.inf) > bounds.get("max", math.inf):
        return None
    return candidates[0], {"key": key, **bounds}


def pytest_checks(paths, artifacts):
    python_files = tuple(path for path in paths if path.lower().endswith(".py"))
    cli_files = tuple(path for path in python_files if Path(path).name == "cli.py")
    math_files = tuple(path for path, (keys, records) in artifacts.items() if MATH_KEYS.intersection((*keys, *records)))
    checks = []
    if python_files:
        checks.append(("python_files_compile_and_import", "Declared Python files compile and source modules import.",
                       python_files, True))
    if artifacts:
        checks.append(("json_schema_and_finiteness", "Declared JSON objects contain their required keys and finite values.",
                       artifacts, False))
    if math_files:
        checks.append(("json_mathematical_consistency", "Reported JSON values satisfy applicable mathematical identities.",
                       math_files, False))
    if cli_files or python_files:
        checks.append(("workspace_unit_tests_or_cli_help", "Declared CLI modules load and any submitted workspace tests pass.",
                       cli_files, True))
    return checks


def render_pytest(checks):
    wrappers = []
    for name, _, argument, monkeypatch in checks:
        fixture = "monkeypatch" if monkeypatch else ""
        extra = ", monkeypatch" if monkeypatch else ""
        runtime_name = "python_files" if name == "python_files_compile_and_import" else name
        formatted = pformat(argument, width=75, sort_dicts=False)
        if "\n" in formatted:
            call = f"check_{runtime_name}(\n{indent(formatted + extra, '    ')}\n)"
        else:
            call = f"check_{runtime_name}({formatted}{extra})"
        wrappers.append(f"def test_{name}({fixture}):\n{indent(call, '    ')}")
    return RUNTIME.read_text(encoding="utf-8").rstrip() + "\n\n\n" + "\n\n\n".join(wrappers) + "\n"
