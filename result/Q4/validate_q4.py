"""从初态独立加密四组空间/时间，不覆盖主结果。"""

import argparse
from q4_model import FOLDER, GROUPS, load_inputs, provenance, solve
from solve_moisture_q4 import factorial_effects, read_analysis_data, write_json, write_report_section


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--group", choices=["all", *GROUPS], default="all")
    args = parser.parse_args()
    inputs, runs = load_inputs(), {}
    data = read_analysis_data(FOLDER)
    for group in GROUPS if args.group == "all" else [args.group]:
        baseline = data.get("summaries", {}).get(group)
        expected = {"cells": 80, "nominal_early_dt_s": 1.0, "late_dt_s": 10.0,
                    "group": group, **provenance(inputs)}
        if baseline is None or any(baseline.get(k) != v for k, v in expected.items()):
            baseline = solve(group, inputs=inputs).summary
        runs[group] = {"基准": baseline}
        for label, cells, dt, late_dt in [("时间加密", 80, 0.5, 5), ("空间加密", 160, 1, 10)]:
            print(f"{group} {label}", flush=True)
            runs[group][label] = solve(group, cells, dt, late_dt, inputs=inputs).summary
        data["validation"] = runs
        write_json(FOLDER / "分析数据.json", data)
    lines = ["# 问题四离散参数验证", "", "| 组 | 方案 | 结束时间/h | 相对基准差/s | 最大水量残差 |",
             "| --- | --- | ---: | ---: | ---: |"]
    for group, cases in runs.items():
        base = cases["基准"]["finish_seconds"]
        for label, s in cases.items():
            lines.append(f"| {group} | {label} | {s['finish_hours']:.8f} | "
                         f"{s['finish_seconds'] - base:.6f} | {s['max_mass_residual_relative']:.3e} |")
    if set(runs) == set(GROUPS):
        lines += ["", "| 方案 | B−A/h | D−C/h | C−A/h | D−B/h | 交互/h | D−A/h |",
                  "| --- | ---: | ---: | ---: | ---: | ---: | ---: |"]
        for label in ("基准", "时间加密", "空间加密"):
            effects = factorial_effects({g: runs[g][label]["finish_hours"] for g in GROUPS})
            lines.append("| " + label + " | " + " | ".join(f"{v:.8f}" for v in effects.values()) + " |")
    lines += ["", "基准80段、前4h 1s/后期10s；时间加密0.5s/5s；空间加密160段。",
              "加密差异是数值敏感性，不是严格误差上界；事件括区0.01s不代表总精度。",
              "未进行实验验证、环境参数敏感性或未辨识收缩运动的验证。"]
    write_report_section(FOLDER, "validation", "\n".join(lines))


if __name__ == "__main__":
    main()
