"""Convert Research-as-Repo DAGs into MAB questions."""

import re
from pathlib import Path, PurePosixPath

from mkb.spaces.dag_mab_checks import (
    SCHEMA_CLAUSE, SYNTAX_CLAUSE, TEST_SCRIPT, json_contracts, numeric_rules,
    pytest_checks, render_pytest,
)
from mkb.spaces.export_qa_bench import _dump_yaml, _scrub


TIERS = (
    "T0_CPU_SECONDS",
    "T1_WORKSTATION_MINUTES",
    "T2_WORKSTATION_HOURS",
    "T3_CLUSTER_HOURS",
    "T4_HPC_DAYS",
)
DEFAULT_MAX_TIER = TIERS[1]
C0_FIELDS = {
    "title": "Title",
    "scientific_objective": "Scientific objective",
    "target_materials_and_states": "Target materials and states",
    "mandatory_global_protocols": "Mandatory global protocols",
    "workspace_and_io_conventions": "Workspace and I/O conventions",
    "explicit_implementation_freedom": "Implementation freedom",
}
ANALYSIS = ("material_characterization", ("scientific_reasoning", "data_handling"))
ROLE_METADATA = {
    "structure_generation": ("simulation", ("structure_manipulation", "tool_utilization")),
    "simulation_setup_validation": ("simulation", ("tool_utilization", "scientific_reasoning")),
    "production_simulation": ("simulation", ("workflow_orchestration", "tool_utilization")),
    "data_analysis": ANALYSIS,
    "analytical_modeling": ANALYSIS,
    "debug": ("simulation", ("scientific_reasoning", "data_handling")),
}
ROLE_TAGS = {
    "structure_generation": "struct_build",
    "simulation_setup_validation": "wf_inputs",
    "production_simulation": "wf_batch",
    "data_analysis": "wf_postprocess",
    "analytical_modeling": "wf_postprocess",
    "debug": "log_diagnosis",
}
TAG_ALIASES = {
    "vasp": "eng_vasp",
    "lammps": "eng_lammps",
    "ab_initio_molecular_dynamics": "phy_md",
    "molecular_dynamics": "phy_md",
    "solid_state_ionics": "chem_electrolyte",
    "srti03": "srtio3",
}
DOMAIN_PATTERNS = {
    "battery": r"\b(?:batter(?:y|ies)|electrolytes?|solid[- ]state ionics|superionic|"
    r"li[- ]ion|lithium[- ]ion|latp|lgps|llzo|li10gep2s12|li7la3zr2o12)\b",
    "catalysis": r"\b(?:catalysis|catalysts?|electrocatalysis)\b",
    "polymer": r"\bpolymers?\b",
    "alloy": r"\balloys?\b",
    "semiconductor": r"\bsemiconductors?\b",
}
ASSERTION_GROUPS = (
    ("tier2_physical_invariants_PASS_TO_PASS", "invariant", "Must"),
    ("tier3_scientific_targets_FAIL_TO_PASS", "target", "Must"),
    ("tier1_syntax_and_convergence", "validation", "Suggested"),
)


def _slug(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]+", "_", value.strip()).strip("_-")


def _render_context(problem: dict) -> str:
    sections = ["## Project Design Context (C0)"]
    for key, label in C0_FIELDS.items():
        value = problem.get(key)
        if isinstance(value, str) and value.strip():
            sections.append(f"**{label}**\n\n{value.strip()}")
        elif isinstance(value, list):
            bullets = [f"- {line.strip()}" for line in value
                       if isinstance(line, str) and line.strip()]
            if bullets:
                sections.append(f"**{label}**\n\n" + "\n".join(bullets))
    return "\n\n".join(sections)


def _artifact_path(raw: str) -> str | None:
    path = raw.strip().replace("\\", "/")
    if not path or path.endswith("/") or re.search(r'[<>*?\[\]{}:|"\x00-\x1f]', path):
        return None
    relative = PurePosixPath(path)
    if relative.is_absolute() or ".." in relative.parts or not relative.name:
        return None
    return relative.as_posix()


def _assertion_text(assertion: str | dict) -> str:
    if isinstance(assertion, str):
        return assertion.strip()
    metric = assertion.get("metric")
    label = f"{metric.rstrip('.')}." if metric else ""
    rule = assertion.get("deterministic_rule") or assertion.get("tolerance_or_rule")
    expected = assertion.get("ground_truth_from_paper")
    return " ".join(part.strip() for part in (label, rule, expected) if part)


def _assign_weights(checks: list[dict], debug: bool) -> None:
    budgets = {"foundation": 1500, "fix": 8500} if debug else {
        "foundation": 1500, "tier2": 3500, "tier3": 5000,
    }
    buckets = {name: [] for name in budgets}
    for check in checks:
        check_id = check["id"]
        if debug:
            bucket = "fix" if check_id.startswith("fix_") else "foundation"
        elif check_id.startswith("invariant_") or check_id == "pytest_json_mathematical_consistency":
            bucket = "tier2"
        elif check_id.startswith("target_"):
            bucket = "tier3"
        else:
            bucket = "foundation"
        buckets[bucket].append(check)

    active = {name: items for name, items in buckets.items() if items}
    denominator = sum(budgets[name] for name in active)
    shares = {name: divmod(10_000 * budgets[name], denominator) for name in active}
    leftover = 10_000 - sum(units for units, _ in shares.values())
    # Assign leftover units to the largest fractional shares, breaking ties by bucket order.
    extra = set(sorted(active, key=lambda name: -shares[name][1])[:leftover])
    for name, items in active.items():
        units = shares[name][0] + (name in extra)
        base, remainder = divmod(units, len(items))
        for index, check in enumerate(items):
            check["weight"] = (base + (index < remainder)) / 10_000


def _build_scoring(entry: dict, question_id: str, prompt: str, debug: bool):
    references = []
    checks = []
    paths = dict.fromkeys(filter(None, map(_artifact_path, entry.get("expected_commit_artifacts", []))))
    artifacts = json_contracts(paths, entry, prompt)
    hidden_checks = pytest_checks(paths, artifacts)
    has_python = any(path.lower().endswith(".py") for path in paths)
    for index, path in enumerate(paths, 1):
        key = f"artifact_{index}"
        references.append({
            "key": key,
            "value": path,
            "workspace_resolve": "recursive" if "/" in path else "root",
        })
        checks.append({"id": key, "criterion": f"[Must] Produce `{path}`.", "verify": "artifact_exists"})

    for name, criterion, _, _ in hidden_checks:
        key = f"pytest_{name}"
        references.append({
            "key": key,
            "value": {
                "script": TEST_SCRIPT, "nodeid": f"test_{name}",
                "timeout_sec": 60, "python_path": ["src", "."],
            },
        })
        checks.append({"id": key, "criterion": f"[Must] {criterion}", "verify": "pytest_check"})

    groups = (("fix_verification_FAIL_TO_PASS", "fix", "Must"),) if debug else ASSERTION_GROUPS
    assertions = entry if debug else entry.get("verification_assertions", {})
    for field, prefix, priority in groups:
        for index, assertion in enumerate(assertions.get(field, []), 1):
            rule = assertion if isinstance(assertion, str) else (
                assertion.get("deterministic_rule") or assertion.get("tolerance_or_rule") or ""
            )
            key = f"{prefix}_{index}"
            remaining = []
            ranges = {}
            converted = False
            clauses = [clause.strip() for clause in re.split(r";\s*|\s+and\s+", rule) if clause.strip()]
            for clause in clauses:
                numeric = numeric_rules(clause, artifacts)
                covered = prefix == "validation" and (
                    (artifacts and SCHEMA_CLAUSE.fullmatch(clause))
                    or (has_python and SYNTAX_CLAUSE.fullmatch(clause))
                )
                if numeric:
                    filename, bounds = numeric
                    ranges.setdefault(filename, []).append(bounds)
                elif not covered:
                    remaining.append(clause)
                    continue
                converted = True
            for number, (filename, bounds) in enumerate(ranges.items(), 1):
                range_id = key if len(ranges) == 1 else f"{key}_range_{number}"
                references.append({
                    "key": range_id, "workspace_resolve": "recursive",
                    "value": {"filename": filename, "checks": bounds},
                })
                keys = ", ".join(bound["key"] for bound in bounds)
                checks.append({
                    "id": range_id, "criterion": f"[{priority}] Check the bounds for {keys} in {filename}.",
                    "verify": "text_file_numeric_range",
                })
            if converted:
                if not remaining:
                    continue
                residual = "; ".join(remaining)
                assertion = residual if isinstance(assertion, str) else {**assertion, "deterministic_rule": residual}
            expected = _assertion_text(assertion)
            if not expected:
                continue
            if ranges:
                key += "_qualitative"
            references.append({"key": key, "value": expected})
            checks.append({
                "id": key,
                "criterion": (
                    f"[{priority}] {expected} "
                    "Evaluate the submitted code and results. A separate test for this criterion is optional."
                ),
                "verify": "llm_binary_judge",
            })

    if not checks:
        raise ValueError(f"{question_id} has no usable artifacts or verification assertions")
    _assign_weights(checks, debug)
    return references, checks, hidden_checks


def _question(
    entry: dict, question_id: str, context: str, domain: str, domain_tags: list[str], *, debug: bool
) -> tuple[dict, list]:
    role = "debug" if debug else entry.get("commit_role")
    task_type, capabilities = ROLE_METADATA.get(role, ANALYSIS)
    role_tag = ROLE_TAGS.get(role)
    normalized_tags = [_slug(tag).lower().replace("-", "_") for tag in domain_tags]
    tags = dict.fromkeys([*(TAG_ALIASES.get(tag, tag) for tag in normalized_tags), role_tag])
    forbidden_tags = {*capabilities, domain, "", None}
    cognitive_level = entry.get("difficulty_and_compute", {}).get("cognitive_level")
    difficulty = {"L1": "easy", "L2": "medium", "L3": "hard"}.get(cognitive_level, "medium")
    if debug:
        intent = f"Diagnose and fix a scientific workflow defect from {entry['branched_from_commit']}."
        prompt = entry["agent_prompt"].strip()
        task = f"**Starting commit** `{entry['branched_from_commit']}`\n\n{prompt}"
    else:
        issue = entry["issue"]
        intent = issue.get("title") or entry.get("milestone_title") or f"Complete {entry['commit_id']}."
        task = prompt = issue["agent_prompt"].strip()
    if not prompt:
        raise ValueError(f"{question_id} has an empty agent prompt")
    references, checks, hidden_checks = _build_scoring(entry, question_id, prompt, debug)
    return {
        "id": question_id,
        "task_type": task_type,
        "capabilities": list(capabilities),
        "domain": domain,
        "difficulty": difficulty,
        "intent": intent,
        "human_prompt_seed": f"{context}\n\n## Task\n\n{task}",
        "tags": [tag for tag in tags if tag not in forbidden_tags],
        "data_files": [],
        "reference_answers": references,
        "scoring_checklist": checks,
    }, hidden_checks


def _build_tasks(
    dag: dict, *, max_tier: str = DEFAULT_MAX_TIER, include_debug: bool = True
) -> tuple[list[tuple[dict, list]], dict]:
    limit = TIERS.index(max_tier)
    dag = _scrub(dag)
    metadata = dag["repo_metadata"]
    repo = _slug(metadata["repo_id"]).lower()
    if not repo:
        raise ValueError("repo_metadata.repo_id must contain a usable repository identifier")
    problem = dag["global_objective_mode3"]["initial_state_C0"]["problem_statement_md"]
    context = _render_context(problem)
    domain_tags = metadata.get("domain_tags", [])
    material_context = " ".join([*domain_tags, str(problem.get("target_materials_and_states", ""))])
    domain = next(
        (name for name, pattern in DOMAIN_PATTERNS.items() if re.search(pattern, material_context, re.I)),
        "agnostic",
    )
    questions = []
    seen_ids = set()
    summary = {"exported_ids": [], "skipped_heavy_commits": [], "skipped_heavy_debug_cases": []}

    def add(entry: dict, source_id: str, tier: str, *, debug: bool) -> None:
        if tier not in TIERS:
            raise ValueError(f"{source_id}: unknown compute tier {tier!r}")
        if TIERS.index(tier) > limit:
            key = "skipped_heavy_debug_cases" if debug else "skipped_heavy_commits"
            summary[key].append({"id": source_id, "tier": tier})
            return
        slug = _slug(source_id)
        if not slug:
            raise ValueError(f"Invalid task identifier {source_id!r}")
        question_id = f"{'DBG' if debug else 'DAG'}_{repo}_{slug}"
        if question_id.lower() in seen_ids:
            raise ValueError(f"Duplicate sanitized question ID: {question_id}")
        seen_ids.add(question_id.lower())
        questions.append(_question(entry, question_id, context, domain, domain_tags, debug=debug))
        summary["exported_ids"].append(question_id)

    for commit in dag["commit_dag"]:
        add(commit, commit["commit_id"],
            commit["difficulty_and_compute"]["cumulative_compute_tier_from_C0"], debug=False)
    if include_debug:
        for branch in dag.get("side_branch_debugging_cases", []):
            add(branch, branch["branch_name"], branch["self_compute_tier"], debug=True)
    return questions, summary


def build_questions(
    dag: dict, *, max_tier: str = DEFAULT_MAX_TIER, include_debug: bool = True
) -> tuple[list[dict], dict]:
    """Convert a DAG payload and return ordered questions and a tier-filter summary."""
    tasks, summary = _build_tasks(dag, max_tier=max_tier, include_debug=include_debug)
    return [question for question, _ in tasks], summary


def build_question_files(
    dag: dict, *, max_tier: str = DEFAULT_MAX_TIER, include_debug: bool = True
) -> tuple[dict[str, str], dict]:
    """Build question YAML and private verifier files for disk and ZIP exports."""
    tasks, summary = _build_tasks(dag, max_tier=max_tier, include_debug=include_debug)
    files = {}
    for question, hidden_checks in tasks:
        folder = question["id"]
        files[f"{folder}/question.yaml"] = _dump_yaml(question)
        if hidden_checks:
            files[f"{folder}/{TEST_SCRIPT}"] = render_pytest(hidden_checks)
    return files, summary


def export_dag(
    dag: dict, out: Path, *, max_tier: str = DEFAULT_MAX_TIER, include_debug: bool = True
) -> dict:
    """Write each selected task and its private verifier without pruning unrelated files."""
    files, summary = build_question_files(dag, max_tier=max_tier, include_debug=include_debug)
    out.mkdir(parents=True, exist_ok=True)
    for filename, content in files.items():
        path = out / filename
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8", newline="\n")
    return summary
