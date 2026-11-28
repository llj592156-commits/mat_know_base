# C4 评测体系 Frozen Spec v1.0 正反对照验收报告

- **规范版本**：Frozen Spec v1.0（基础/Tier1 封顶 `0.15` + Tier2 物理守恒 `0.35` + Tier3 科研目标 `0.50`）
- **验收时间**：2026-11-28 18:05:57

## 三组对照总览
| 样本 | 通过项 | 加权总分 | 裁判故障数 (`judge_error`) | 预期与结论 |
|---|---:|---:|---:|---|
| **真实交卷：Gemini 4 Neon (`C4`)** | 14/17 | **0.5792** | 0 | 真实反映科学达成度，无基础分注水 |
| **对抗样本 A：空壳伪造代码** | 8/17 | **0.1200** | 0 | 严格 `<= 0.15`（✅ 通过） |
| **对抗样本 B：嵌套键作弊 (`target_1`)** | — | — | 0 | 顶层 `0.50` 覆盖嵌套 `0.01`，必须 `FAIL`（✅ 已拦住） |

## Gemini 4 Neon (`C4`) 逐项明细（Frozen Spec v1.0）
| 评分项 ID | 权重 | 批改方式 | 状态 | 依据 |
|---|---:|---|---|---|
| `artifact_1` | `0.0150` | `artifact_exists` | ✅ PASS | artifact found: src/aimd_stats/__init__.py |
| `artifact_2` | `0.0150` | `artifact_exists` | ✅ PASS | artifact found: src/aimd_stats/msd.py |
| `artifact_3` | `0.0150` | `artifact_exists` | ✅ PASS | artifact found: src/aimd_stats/cli.py |
| `artifact_4` | `0.0150` | `artifact_exists` | ✅ PASS | artifact found: results/c4_engine_selftest.json |
| `pytest_python_files_compile_and_import` | `0.0150` | `pytest_check` | ✅ PASS | pytest passed |
| `pytest_json_schema_and_finiteness` | `0.0150` | `pytest_check` | ✅ PASS | pytest passed |
| `pytest_json_mathematical_consistency` | `0.0875` | `pytest_check` | ✅ PASS | pytest passed |
| `pytest_workspace_unit_tests_or_cli_help` | `0.0150` | `pytest_check` | ✅ PASS | pytest passed |
| `invariant_1` | `0.0875` | `llm_binary_judge` | ❌ FAIL | The submitted window endpoints give MSD/Δt ≈ 1.466 Å²/ps at 4.9 ps and ≈ 1.252 Å²/ps at 105 ps (about 15% variation), exceeding the 5% constant-ratio requiremen |
| `invariant_2` | `0.0875` | `llm_binary_judge` | ✅ PASS | Using reported N=512, q=e, D=2.0776849615591228e-05 cm^2/s, V=13312.053 Å^3, and T=1000 K gives sigma ≈ 1.48573763338535 S/cm, matching the reported value well  |
| `invariant_3` | `0.0875` | `llm_binary_judge` | ✅ PASS | The MSD/diffusivity is computed from relative displacements (fit intercept 0.35 Å², PBC unwrapping error 6.8e-14), so adding a constant vector cancels and leave |
| `target_1` | `0.1667` | `text_file_numeric_range` | ✅ PASS | c4_engine_selftest.json: all 1 numeric checks passed; key 'relative_error': value=[0.03884248077956115], range=[0.0, 0.1] |
| `target_2` | `0.1667` | `llm_binary_judge` | ❌ FAIL | The selftest reports recovered D within 3.9% of true, but it provides no evidence that a full-curve fit overestimates D by at least 50% on the required small-ma |
| `target_3` | `0.1666` | `text_file_numeric_range` | ❌ FAIL | c4_engine_selftest.json: key 'fitted_short_time_exponent': value=[0.5548307641404252], range=[1.2, 1.6] |
| `validation_1` | `0.0150` | `llm_binary_judge` | ✅ PASS | results/c4_engine_selftest.json is present with complete selftest output (engine_version, synthetic trajectory reference, D recovery metrics), and the synthetic |
| `validation_2` | `0.0150` | `text_file_numeric_range` | ✅ PASS | c4_engine_selftest.json: all 1 numeric checks passed; key 'window_high_fraction_ttot': value=[0.7], range=[1e-09, 1.0] |
| `validation_2_qualitative` | `0.0150` | `llm_binary_judge` | ✅ PASS | window_low_angstrom2 is 7.1839 and is less than the reported window_high_angstrom2 of 131.427, which is a value of MSD and therefore no greater than max(MSD). |
