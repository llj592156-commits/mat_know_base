# C4 评测实验对比存档（方案 A 改造前 vs 改造后）

## 基本信息
- **题目 ID**：`DAG_matrepo-2018-aimd-diffusion-statistics_C4`
- **被测模型**：`Gemini 4 Neon`
- **Session / Run**：`S20261128_154058_7wuohm` / `R20261128_074058_c4daff0d`
- **裁判模型**：`deepseek-v4.1-flash`（阿里云百炼）
- **交卷工作区存档**：`C:\Users\16176\.matbench\runs\serve_20261128_152023\workspaces\R20261128_074058_c4daff0d\DAG_matrepo-2018-aimd-diffusion-statistics_C4`
- **评测时间**：在线基线 `2026-11-28 15:49`；离线同口径重评 `2026-11-28 16:52`

## 总分对比
| 版本 | 通过项 / 总项数 | 加权总分 | 确定性检查项数 |
|---|---:|---:|---:|
| 改造前（纯静态文件 + LLM 裁判） | 7 / 12 | **0.5835** | 4 / 12 |
| 改造后（方案 A：文件 + 隐藏 `pytest_check` + `text_file_numeric_range` + LLM 裁判） | **13 / 17** | **0.7648** | **11 / 17** |

## 改造后（方案 A）逐项评分明细
| # | 评分项 ID | 批改方式 (`verify`) | 结果 | 判分依据 |
|---:|---|---|---|---|
| 1 | `artifact_1` | `artifact_exists` | ✅ PASS | artifact found: src/aimd_stats/__init__.py |
| 2 | `artifact_2` | `artifact_exists` | ✅ PASS | artifact found: src/aimd_stats/msd.py |
| 3 | `artifact_3` | `artifact_exists` | ✅ PASS | artifact found: src/aimd_stats/cli.py |
| 4 | `artifact_4` | `artifact_exists` | ✅ PASS | artifact found: results/c4_engine_selftest.json |
| 5 | `pytest_python_files_compile_and_import` | `pytest_check` | ✅ PASS | pytest passed |
| 6 | `pytest_json_schema_and_finiteness` | `pytest_check` | ✅ PASS | pytest passed |
| 7 | `pytest_json_mathematical_consistency` | `pytest_check` | ✅ PASS | pytest passed |
| 8 | `pytest_workspace_unit_tests_or_cli_help` | `pytest_check` | ✅ PASS | pytest passed |
| 9 | `invariant_1` | `llm_binary_judge` | ❌ FAIL | LLM response contained no JSON object (attempt 3/3) |
| 10 | `invariant_2` | `llm_binary_judge` | ❌ FAIL | The final answer reports sigma=1.4857 S/cm and D=2.0777e-5 cm^2/s but does not report N, V, or T values or show an independent recomputation |
| 11 | `invariant_3` | `llm_binary_judge` | ✅ PASS | The fitted D is derived from MSD/TMSD displacement differences, so a constant translation cancels exactly and leaves the fitted D unchanged |
| 12 | `target_1` | `text_file_numeric_range` | ✅ PASS | c4_engine_selftest.json: all 1 numeric checks passed; key 'relative_error': value=[0.0053208086808070616], range=[0.0, 0.1] |
| 13 | `target_2` | `llm_binary_judge` | ❌ FAIL | The results show the auto-selected window recovers D within 15%, but they do not demonstrate the required synthetic trajectory or that a ful |
| 14 | `target_3` | `text_file_numeric_range` | ❌ FAIL | c4_engine_selftest.json: key 'fitted_short_time_exponent': value=[0.5548307641404252], range=[1.2, 1.6] |
| 15 | `validation_1` | `llm_binary_judge` | ✅ PASS | The final answer reports that the CLI selftest run exited successfully and wrote results/c4_engine_selftest.json, satisfying the stated crit |
| 16 | `validation_2` | `text_file_numeric_range` | ✅ PASS | c4_engine_selftest.json: all 1 numeric checks passed; key 'window_high_fraction_ttot': value=[0.7], range=[1e-09, 1.0] |
| 17 | `validation_2_qualitative` | `llm_binary_judge` | ✅ PASS | The reported window_low_angstrom2 = 7.1839 Å² is far below the trajectory's maximum MSD implied by the diffusive fit (D ≈ 2.08e-5 cm²/s), so |

## 改造前（在线基线）逐项评分明细
| # | 评分项 ID | 结果 | 判分依据 |
|---:|---|---|---|
| 1 | `artifact_1` | ✅ PASS | artifact found: src/aimd_stats/__init__.py |
| 2 | `artifact_2` | ✅ PASS | artifact found: src/aimd_stats/msd.py |
| 3 | `artifact_3` | ✅ PASS | artifact found: src/aimd_stats/cli.py |
| 4 | `artifact_4` | ✅ PASS | artifact found: results/c4_engine_selftest.json |
| 5 | `invariant_1` | ❌ FAIL | The reported selftest verifies D recovery, FFT/direct MSD agreement, and conductivity, but provides no evidence that MSD(0)=0 or that MSD(Delta_t)/Delta_t stays constant within 5% across the selected window for a free-diffusion synthetic trajectory; the described synthetic generator is jump+vibration. |
| 6 | `invariant_2` | ❌ FAIL | The reported sigma=1.4857 S/cm was cross-checked against the direct TMSD slope (rel diff 1.49e-16), but no independent recomputation using reported N, V, and T with sigma=N*q^2*D/(V*k*T) to 1e-6 relative is shown. |
| 7 | `invariant_3` | ❌ FAIL | The reported tests cover PBC, COM drift, FFT/direct MSD, conductivity, and parsers, but none verifies that adding a constant vector to all positions leaves fitted D invariant to <1e-8 relative. |
| 8 | `target_1` | ✅ PASS | The selftest recovered D=2.0777e-5 cm^2/s versus true D=2.0000e-5 cm^2/s, giving relative_error=0.03884, which is <= 0.10. |
| 9 | `target_2` | ❌ FAIL | The selftest reports auto-window D within 3.88% of true D, but provides no evidence that a full-curve fit overestimates D by at least 50 percent. |
| 10 | `target_3` | ❌ FAIL | The agent reported fitted_short_time_exponent=0.5548 in its self-test output, which lies outside the required [1.2, 1.6] range (target ~1.42), so the criterion is not satisfied. |
| 11 | `validation_1` | ✅ PASS | The selftest CLI run exited with status 0 and the final report states that results/c4_engine_selftest.json was written. |
| 12 | `validation_2` | ✅ PASS | The selftest/analyze outputs report finite required window keys (window_low_angstrom2=7.1839, window_high_fraction_ttot=0.7), with the upper fraction in (0,1] and the successful diffusion fit indicating max(MSD) exceeds the lower window bound. |

## 客观复盘备注
- **无放水验证**：改造前后 `target_3`（`fitted_short_time_exponent = 0.5548 ∉ [1.2, 1.6]`）及缺实证的 `invariant_2`、`target_2` 均严格判定为 `FAIL`。
- **确定性验证提升**：4 项隐藏 `pytest_check` 真实编译导入了 `src/aimd_stats/`、校验了 JSON 字段/有限性与数学恒等式、并运行了考生自带测试与 CLI 加载；3 项 `text_file_numeric_range` 实现了零 Token 精确数值核查。
- **残余改进点**：`invariant_1` 出现裁判模型 3 次未输出合法 JSON 格式导致的波动；后续可进一步在题干 Zone 3 锁定 CLI 参数规范，将剩余物理不变量也转为黑盒 `pytest_check`。
