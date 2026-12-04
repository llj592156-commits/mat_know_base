import io
import json
import os
import re
import subprocess
import sys
from decimal import Decimal
from pathlib import Path
from uuid import UUID

import pytest
import yaml

from scripts import export_dag_to_mab as exporter

SAMPLE_DAG = (
    Path.home() / ".gemini/antigravity/brain/2dbbab4d-2c22-4a4d-bb9a-90f57ae19912"
    / "scratch/dag_v3_output.json"
)


@pytest.fixture
def dag():
    invariant = {
        "deterministic_rule": "The cell remains charge neutral.",
        "source_evidence": "HIDDEN SOURCE EVIDENCE",
        "source_project_id": "HIDDEN PROJECT ID",
        "is_core_study_data": True,
    }
    return {
        "repo_metadata": {
            "repo_id": "Repo / Conductors",
            "domain_tags": ["VASP", "vasp", "BATTERY", "Data Handling", "Scientific Reasoning"],
        },
        "global_objective_mode3": {
            "initial_state_C0": {
                "problem_statement_md": {
                    "title": "Ion transport",
                    "scientific_objective": "Measure diffusivity.",
                    "target_materials_and_states": ["Cubic LLZO"],
                    "mandatory_global_protocols": ["Use NVT."],
                    "workspace_and_io_conventions": ["Write files to results/."],
                    "explicit_implementation_freedom": ["Choose the cell size."],
                    "end_to_end_acceptance_criteria": ["HIDDEN FINAL TARGET"],
                    **{key: invariant[key] for key in (
                        "source_project_id", "source_evidence", "is_core_study_data"
                    )},
                },
            },
            "end_to_end_acceptance_criteria": ["HIDDEN FINAL TARGET"],
        },
        "commit_dag": [
            {
                "commit_id": f"C{index}",
                "commit_role": role,
                "difficulty_and_compute": {
                    "cumulative_compute_tier_from_C0": tier,
                    "self_compute_tier": exporter.TIERS[0],
                    "cognitive_level": f"L{index}",
                },
                "issue": {"title": "Measure ion transport", "agent_prompt": f"Complete C{index}."},
                "expected_commit_artifacts": [
                    "./results/output.json", "results\\output.json", "README",
                    "results/", "cifs/<material>.cif", "../outside.json", "results/*.csv",
                ],
                "verification_assertions": {
                    "tier2_physical_invariants_PASS_TO_PASS": [invariant],
                    "tier3_scientific_targets_FAIL_TO_PASS": [
                        {
                            "metric": "Diffusivity",
                            "tolerance_or_rule": "Within 5% of reference.",
                            "ground_truth_from_paper": "Paper example only.",
                        },
                    ],
                    "tier1_syntax_and_convergence": [
                        {"deterministic_rule": "The JSON summary parses."},
                    ],
                },
            }
            for index, (role, tier) in enumerate(
                zip(("data_analysis", "structure_generation", "production_simulation"),
                    (exporter.TIERS[0], exporter.TIERS[1], exporter.TIERS[4])),
                start=1,
            )
        ],
        "side_branch_debugging_cases": [
            {
                "branch_name": name,
                "branched_from_commit": "C1",
                "agent_prompt": "Fix the incorrect trend.",
                "root_cause_explanation": "HIDDEN ROOT CAUSE",
                "fix_verification_FAIL_TO_PASS": ["The synthetic trajectory passes."],
                "self_compute_tier": tier,
            }
            for name, tier in (
                ("debug/incorrect-trend", exporter.TIERS[1]),
                ("debug/heavy", exporter.TIERS[4]),
            )
        ],
    }


@pytest.fixture
def c4_dag(dag):
    commit = dag["commit_dag"][1]
    commit["commit_id"] = "C4"
    commit["expected_commit_artifacts"] = [
        "src/engine/__init__.py", "src/engine/msd.py", "src/engine/cli.py",
        "results/c4_engine_selftest.json",
    ]
    commit["issue"]["agent_prompt"] = (
        "Write results/c4_engine_selftest.json with keys: true_D_cm2_per_s, recovered_D_cm2_per_s, "
        "relative_error, window_high_fraction_ttot, window_low_angstrom2, neff."
    )
    commit["issue"]["specification_boundary"] = {
        "output_interface_contract": [
            "results/c4_engine_selftest.json with keys: fitted_short_time_exponent, sigma_S_per_cm, engine_version."
        ]
    }
    commit["verification_assertions"] = {
        "tier1_syntax_and_convergence": [
            "All required keys are present and every numeric value is finite; "
            "window_low_angstrom2 < max(MSD) and 0 < window_high_fraction_ttot <= 1."
        ],
        "tier2_physical_invariants_PASS_TO_PASS": ["neff >= 2."],
        "tier3_scientific_targets_FAIL_TO_PASS": [
            {"tolerance_or_rule": "relative_error <= 0.10 for a synthetic trajectory."},
            "fitted_short_time_exponent lies in [1.2, 1.6].",
        ],
    }
    return dag


@pytest.fixture
def exported_c4(c4_dag, tmp_path):
    exporter.export_dag(c4_dag, tmp_path)
    question_dir = tmp_path / "DAG_repo_conductors_C4"
    question = yaml.safe_load((question_dir / "question.yaml").read_text(encoding="utf8"))
    return question_dir, question


def _scoring_bucket(check_id):
    if check_id.startswith("invariant_") or check_id == "pytest_json_mathematical_consistency":
        return "tier2"
    if check_id.startswith("target_"):
        return "tier3"
    return "foundation"


def _bucket_totals(question):
    totals = dict.fromkeys(("foundation", "tier2", "tier3"), Decimal(0))
    for check in question["scoring_checklist"]:
        totals[_scoring_bucket(check["id"])] += Decimal(str(check["weight"]))
    return totals


def test_python_artifacts_without_cli_do_not_generate_empty_check(c4_dag):
    c4_dag["commit_dag"][1]["expected_commit_artifacts"].remove("src/engine/cli.py")
    questions, _ = exporter.build_questions(c4_dag)
    question = next(q for q in questions if q["id"].endswith("_C4"))
    check_ids = {check["id"] for check in question["scoring_checklist"]}
    assert "pytest_python_files_compile_and_import" in check_ids
    assert "pytest_workspace_unit_tests_or_cli_help" not in check_ids
    assert _bucket_totals(question) == {
        "foundation": Decimal("0.1500"), "tier2": Decimal("0.3500"), "tier3": Decimal("0.5000"),
    }


def test_c4_deterministic_verifiers(exported_c4):
    question_dir, question = exported_c4
    assert _bucket_totals(question) == {
        "foundation": Decimal("0.1500"), "tier2": Decimal("0.3500"), "tier3": Decimal("0.5000"),
    }
    checklist = question["scoring_checklist"]
    assert sum(check["weight"] for check in checklist) == 1.0
    refs = {ref["key"]: ref for ref in question["reference_answers"]}
    by_verifier = {}
    for check in checklist:
        by_verifier.setdefault(check["verify"], []).append(refs[check["id"]])
    assert len(by_verifier["artifact_exists"]) == 4
    numeric = by_verifier["text_file_numeric_range"]
    assert all(ref["workspace_resolve"] == "recursive" for ref in numeric)
    assert all(ref["value"]["filename"] == "results/c4_engine_selftest.json" for ref in numeric)
    checks = {check["key"]: check for ref in numeric for check in ref["value"]["checks"]}
    assert checks == {
        "relative_error": {"key": "relative_error", "min": 0.0, "max": 0.10},
        "window_high_fraction_ttot": {"key": "window_high_fraction_ttot", "min": 1e-9, "max": 1.0},
        "fitted_short_time_exponent": {"key": "fitted_short_time_exponent", "min": 1.2, "max": 1.6},
        "neff": {"key": "neff", "min": 2.0},
    }
    assert [ref["value"] for ref in by_verifier["llm_binary_judge"]] == ["window_low_angstrom2 < max(MSD)"]
    assert question["data_files"] == []
    script = question_dir / "tests/test_dag_checks.py"
    assert script.is_file()
    names = {
        "test_python_files_compile_and_import", "test_json_schema_and_finiteness",
        "test_json_mathematical_consistency", "test_workspace_unit_tests_or_cli_help",
    }
    assert {ref["value"]["nodeid"] for ref in by_verifier["pytest_check"]} == names
    for ref in by_verifier["pytest_check"]:
        assert ref["value"] == {
            "script": "tests/test_dag_checks.py", "nodeid": ref["value"]["nodeid"],
            "timeout_sec": 60, "python_path": ["src", "."],
        }

@pytest.fixture
def c4_workspace(tmp_path):
    workspace = tmp_path / "submission"
    module = workspace / "src/engine"
    module.mkdir(parents=True)
    (module / "__init__.py").write_text("", encoding="utf8")
    (module / "msd.py").write_text("VALUE = 1\n", encoding="utf8")
    (module / "cli.py").write_text("from .msd import VALUE\n", encoding="utf8")
    (workspace / "tests").mkdir()
    (workspace / "tests/test_engine.py").write_text(
        "from engine.msd import VALUE\n\ndef test_value():\n    assert VALUE == 1\n", encoding="utf8",
    )
    artifact = workspace / "results/c4_engine_selftest.json"
    artifact.parent.mkdir()
    values = {
        "true_D_cm2_per_s": 1.0, "recovered_D_cm2_per_s": 1.05, "relative_error": 0.05,
        "window_high_fraction_ttot": 0.5, "window_low_angstrom2": 0.1, "neff": 10,
        "fitted_short_time_exponent": 1.4, "sigma_S_per_cm": 1.0, "sigma_tmsd_S_per_cm": 1.0,
        "engine_version": "control",
    }
    artifact.write_text(json.dumps(values), encoding="utf8")
    return workspace, artifact, values


def _run_c4_pytest(workspace, question_dir, nodeid=None):
    env = {
        **os.environ, "MAT_BENCH_WORKSPACE": str(workspace),
        "MAT_BENCH_QUESTION_DIR": str(question_dir),
        "PYTHONPATH": os.pathsep.join((str(workspace / "src"), str(workspace))),
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    script = question_dir / "tests/test_dag_checks.py"
    selection = f"{script}::{nodeid}" if nodeid else str(script)
    return subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", selection],
        cwd=workspace, env=env, capture_output=True, text=True, timeout=60,
    )


def test_generated_pytest_checks(exported_c4, c4_workspace):
    question_dir, _ = exported_c4
    workspace, artifact, values = c4_workspace
    result = _run_c4_pytest(workspace, question_dir)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "4 passed" in result.stdout

    values["relative_error"] = 0.08
    artifact.write_text(json.dumps(values), encoding="utf8")
    result = _run_c4_pytest(workspace, question_dir, "test_json_mathematical_consistency")
    assert result.returncode == 1 and "relative_error disagrees" in result.stdout


@pytest.mark.parametrize("volume_fields", [
    {"volume_angstrom3": 1000},
    {"lattice_matrix": [[10, 0, 0], [1, 10, 0], [0, 2, 10]]},
])
def test_nernst_einstein_recomputation(exported_c4, c4_workspace, volume_fields):
    from mkb.spaces.dag_mab_runtime import _nernst_einstein_inputs

    workspace, artifact, values = c4_workspace
    # Confirm a nested manifest supplies the transport inputs.
    manifest = {"runs": [{"num_mobile_ions": 20, "T_K": 300, **volume_fields}]}
    (artifact.parent / "manifest.json").write_text(json.dumps(manifest), encoding="utf8")
    assert _nernst_einstein_inputs(values, manifest["runs"]) == (20, 1000, 300)
    expected = 20 * 1.602176634e-19**2 * values["recovered_D_cm2_per_s"] / (
        1000 * 1e-24 * 1.380649e-23 * 300
    )
    values.update(sigma_S_per_cm=expected, sigma_tmsd_S_per_cm=expected)
    artifact.write_text(json.dumps(values), encoding="utf8")
    question_dir, _ = exported_c4
    nodeid = "test_json_mathematical_consistency"
    result = _run_c4_pytest(workspace, question_dir, nodeid)
    assert result.returncode == 0, result.stdout + result.stderr

    values.update(sigma_S_per_cm=2 * expected, sigma_tmsd_S_per_cm=2 * expected)
    artifact.write_text(json.dumps(values), encoding="utf8")
    result = _run_c4_pytest(workspace, question_dir, nodeid)
    assert result.returncode == 1 and "Nernst-Einstein conductivity" in result.stdout


def test_hollow_shell_scores_at_most_foundation(exported_c4, c4_workspace):
    bench = Path(__file__).resolve().parents[2] / "mat_agent_bench"
    candidates = (bench / ".venv/Scripts/python.exe", bench / ".venv/bin/python")
    python = next((path for path in candidates if path.is_file()), None)
    if python is None:
        pytest.skip("Sibling mat_agent_bench environment is required for numeric verifier controls")

    question_dir, question = exported_c4
    workspace, artifact, values = c4_workspace
    values.update(
        recovered_D_cm2_per_s=1.5, relative_error=0.80, fitted_short_time_exponent=0.2, neff=1,
    )
    artifact.write_text(json.dumps(values), encoding="utf8")

    result = _run_c4_pytest(workspace, question_dir)
    assert result.returncode == 1, result.stdout + result.stderr
    assert "relative_error disagrees" in result.stdout
    assert "1 failed, 3 passed" in result.stdout

    result = subprocess.run(
        [str(python), "-B", "-c", """
import json
import sys
from mat_bench.registry import Registry
from mat_bench.validators import check_text_file_numeric_range

item = Registry(sys.argv[1]).get_question(sys.argv[2]).item
refs = {ref.key: ref for ref in item.reference_answers}
verdicts = {}
for check in item.scoring_checklist:
    if check.verify == "text_file_numeric_range":
        ref = refs[check.id]
        verdicts[check.id] = check_text_file_numeric_range(
            sys.argv[3], workspace_resolve=ref.workspace_resolve, **ref.value
        )[0]
print(json.dumps(verdicts))
""", str(question_dir.parent), question["id"], str(workspace)],
        cwd=bench, capture_output=True, text=True, timeout=60, check=True,
    )
    verdicts = json.loads(result.stdout)
    assert verdicts == {"validation_1": True, "invariant_1": False, "target_1": False, "target_2": False}
    scientific_failures = {key for key, passed in verdicts.items() if not passed}
    scientific_failures.add("pytest_json_mathematical_consistency")
    checklist = question["scoring_checklist"]
    assert scientific_failures == {
        check["id"] for check in checklist if _scoring_bucket(check["id"]) in {"tier2", "tier3"}
    }
    # Grant every remaining check, including the qualitative foundation check.
    score = sum(Decimal(str(check["weight"])) for check in checklist if check["id"] not in scientific_failures)
    assert score == Decimal("0.1500")


def test_weight_normalization_and_debug(c4_dag):
    commit = c4_dag["commit_dag"][1]
    del commit["verification_assertions"]["tier3_scientific_targets_FAIL_TO_PASS"]
    debug = c4_dag["side_branch_debugging_cases"][0]
    debug["expected_commit_artifacts"] = ["results/fix.txt"]
    questions, _ = exporter.build_questions(c4_dag, max_tier=exporter.TIERS[-1])
    c4 = next(question for question in questions if question["id"].endswith("_C4"))
    assert _bucket_totals(c4) == {
        "foundation": Decimal("0.3000"), "tier2": Decimal("0.7000"), "tier3": Decimal("0.0000"),
    }
    with_artifact, only_fixes = [question for question in questions if question["id"].startswith("DBG_")]
    assert {check["id"]: check["weight"] for check in with_artifact["scoring_checklist"]} == {
        "artifact_1": 0.15, "fix_1": 0.85,
    }
    assert [check["weight"] for check in only_fixes["scoring_checklist"]] == [1.0]


@pytest.mark.parametrize("tier_index, commits", [(0, ["C1"]), (1, ["C1", "C2"]), (4, ["C1", "C2", "C3"])])
def test_filters_on_cumulative_compute(dag, tier_index, commits):
    questions, summary = exporter.build_questions(
        dag, max_tier=exporter.TIERS[tier_index], include_debug=False
    )
    assert [q["id"] for q in questions] == [f"DAG_repo_conductors_{commit}" for commit in commits]
    expected_skipped = [c["commit_id"] for c in dag["commit_dag"] if c["commit_id"] not in commits]
    assert [row["id"] for row in summary["skipped_heavy_commits"]] == expected_skipped


@pytest.mark.skipif(not SAMPLE_DAG.is_file(), reason="The local DAG sample is unavailable")
def test_sample_dag_filters_and_normalizes():
    sample = exporter.load_dag(input_path=SAMPLE_DAG, projection_id=None, api_base="")
    questions, summary = exporter.build_questions(sample)
    assert [q["id"].rsplit("_", 1)[-1] for q in questions if q["id"].startswith("DAG_")] == [
        "C1", "C4", "C5",
    ]
    assert sum(q["id"].startswith("DBG_") for q in questions) == 2
    assert [row["id"] for row in summary["skipped_heavy_commits"]] == ["C2", "C3", "C6"]
    for question in questions:
        assert sum(check["weight"] for check in question["scoring_checklist"]) == 1.0


def test_debug_filter_and_spoiler_free_context(dag):
    questions, summary = exporter.build_questions(dag)
    assert summary["exported_ids"][-1] == "DBG_repo_conductors_debug_incorrect-trend"
    assert summary["skipped_heavy_debug_cases"] == [{"id": "debug/heavy", "tier": exporter.TIERS[4]}]
    assert questions[-1]["human_prompt_seed"].endswith(
        "**Starting commit** `C1`\n\nFix the incorrect trend."
    )
    assert questions[0]["human_prompt_seed"].endswith("## Task\n\nComplete C1.")
    for question in questions:
        context, _ = question["human_prompt_seed"].split("## Task")
        assert context.startswith("## Project Design Context (C0)")
        for value in ("Ion transport", "Measure diffusivity.", "Cubic LLZO", "Use NVT.",
                      "Write files to results/.", "Choose the cell size."):
            assert value in context
    serialized = json.dumps(questions)
    for private in ("end_to_end_acceptance_criteria", "root_cause_explanation",
                    "source_evidence", "source_project_id", "is_core_study_data", "HIDDEN"):
        assert private not in serialized


def test_exported_yaml_scoring_and_tags(dag, tmp_path):
    summary = exporter.export_dag(dag, tmp_path, max_tier=exporter.TIERS[-1])
    for question_id in summary["exported_ids"]:
        assert re.fullmatch(r"[A-Za-z0-9_-]+", question_id)
        path = tmp_path / question_id / "question.yaml"
        question = yaml.safe_load(path.read_text(encoding="utf-8"))
        assert list(question) == [
            "id", "task_type", "capabilities", "domain", "difficulty", "intent",
            "human_prompt_seed", "tags", "data_files", "reference_answers", "scoring_checklist",
        ]
        assert question["id"] == question_id
        assert question["domain"] == "battery"
        tags = question["tags"]
        assert tags.count("eng_vasp") == 1
        assert len(tags) == len(set(tags))
        assert all(tag == tag.lower() for tag in tags)
        assert not set(tags) & {*question["capabilities"], question["domain"]}
        checks = question["scoring_checklist"]
        refs = {ref["key"]: ref for ref in question["reference_answers"]}
        assert list(refs) == [check["id"] for check in checks]
        assert sum(check["weight"] for check in checks) == 1.0
        assert sum(Decimal(str(check["weight"])) for check in checks) == Decimal("1.0000")
        assert all(check["weight"] > 0 and round(check["weight"], 4) == check["weight"] for check in checks)
        artifacts = [refs[c["id"]] for c in checks if c["verify"] == "artifact_exists"]
        judges = [refs[c["id"]]["value"] for c in checks if c["verify"] == "llm_binary_judge"]
        if question_id.startswith("DBG_"):
            assert not artifacts
            assert judges == ["The synthetic trajectory passes."]
        else:
            assert [(ref["value"], ref["workspace_resolve"]) for ref in artifacts] == [
                ("results/output.json", "recursive"), ("README", "root"),
            ]
            assert judges == ["The cell remains charge neutral.", "Within 5% of reference."]
            assert "Paper example" not in str(checks)
            assert (path.parent / "tests/test_dag_checks.py").is_file()

    before = {path: path.read_bytes() for path in tmp_path.glob("*/question.yaml")}
    assert exporter.export_dag(dag, tmp_path, max_tier=exporter.TIERS[-1]) == summary
    assert {path: path.read_bytes() for path in tmp_path.glob("*/question.yaml")} == before


def test_cli_projection_and_no_debug(dag, tmp_path, monkeypatch, capsys):
    projection_id = UUID("11111111-1111-1111-1111-111111111111")

    def fetch(url, *, timeout):
        assert url == f"http://localhost:9999/api/projections/{projection_id}"
        assert timeout == 15
        return io.BytesIO(json.dumps({"data": dag}).encode())

    monkeypatch.setattr(exporter, "urlopen", fetch)
    exporter.main(["--projection-id", str(projection_id), "--api-base", "http://localhost:9999/",
                   "--no-include-debug", "--out", str(tmp_path)])
    summary = json.loads(capsys.readouterr().out)
    assert summary["exported_ids"] == ["DAG_repo_conductors_C1", "DAG_repo_conductors_C2"]
    assert {p.parent.name for p in tmp_path.glob("*/question.yaml")} == set(summary["exported_ids"])


def test_registry_loads_every_question(dag, tmp_path):
    bench = Path(__file__).resolve().parents[2] / "mat_agent_bench"
    if not (bench / "mat_bench" / "schemas.py").is_file():
        pytest.skip("Sibling mat_agent_bench checkout is required for Registry validation")
    candidates = (bench / ".venv/Scripts/python.exe", bench / ".venv/bin/python")
    python = next((path for path in candidates if path.is_file()), sys.executable)
    summary = exporter.export_dag(dag, tmp_path, max_tier=exporter.TIERS[-1])
    result = subprocess.run(
        [str(python), "-B", "-c",
         "import json, sys; from mat_bench.registry import Registry; "
         "print(json.dumps(Registry(sys.argv[1]).list_question_ids()))", str(tmp_path)],
        cwd=bench, env={**os.environ, "PYTHONIOENCODING": "utf-8"},
        capture_output=True, text=True, encoding="utf-8", check=True,
    )
    assert json.loads(result.stdout) == sorted(summary["exported_ids"]), result.stderr


def test_runtime_accepts_json_array_and_audit_catches_potcar_and_drift(tmp_path, monkeypatch):
    import json
    from mkb.spaces import dag_mab_runtime
    from mkb.spaces.dag_html import audit_dag

    # 1. JSON array output (like ALIGNN C5 ablation records) must pass
    res_dir = tmp_path / "results"
    res_dir.mkdir()
    ablation = res_dir / "ablation.json"
    ablation.write_text(json.dumps([
        {"alignn_layers": 1, "gcn_layers": 1, "val_mae": 0.05},
        {"alignn_layers": 2, "gcn_layers": 2, "val_mae": 0.04},
        {"alignn_layers": 4, "gcn_layers": 4, "val_mae": 0.033},
        {"alignn_layers": 0, "gcn_layers": 4, "val_mae": 0.06},
    ]), encoding="utf-8")
    monkeypatch.setenv("MAT_BENCH_WORKSPACE", str(tmp_path))
    dag_mab_runtime.check_json_schema_and_finiteness({
        "results/ablation.json": (["alignn_layers", "val_mae"], ["alignn_layers", "val_mae"]),
    })

    # 2. audit_dag catches POTCAR and cross-commit filename drift
    bad_dag = {
        "global_objective_mode3": {"initial_state_C0": {"files": ["docs/problem_statement.md"]}},
        "commit_dag": [
            {
                "commit_id": "C1",
                "parent_commits": ["C0"],
                "difficulty_and_compute": {
                    "self_compute_tier": "T0_CPU_SECONDS",
                    "cumulative_compute_tier_from_C0": "T0_CPU_SECONDS",
                },
                "expected_commit_artifacts": ["inputs/POTCAR", "results/split.json"],
                "base_commit_snapshot": {"inherited_from_parents": ["docs/problem_statement.md"]},
                "verification_assertions": {},
            },
            {
                "commit_id": "C2",
                "parent_commits": ["C1"],
                "difficulty_and_compute": {
                    "self_compute_tier": "T0_CPU_SECONDS",
                    "cumulative_compute_tier_from_C0": "T0_CPU_SECONDS",
                },
                "expected_commit_artifacts": ["results/eval.json"],
                "base_commit_snapshot": {"inherited_from_parents": ["results/split_info.json"]},
                "verification_assertions": {},
            },
        ],
        "side_branch_debugging_cases": [],
    }
    audit = audit_dag(bad_dag)
    assert audit["all_passed"] is False
    assert audit["restricted_artifacts"] == ["C1:inputs/POTCAR"]
    assert audit["missing_inherited_artifacts"] == ["C2:results/split_info.json"]
