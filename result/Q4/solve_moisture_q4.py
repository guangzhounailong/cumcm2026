"""问题四主入口：全程重算四组、导出表6/结果模板及阶段机制分析。"""

import argparse
import csv
import json
import re
from pathlib import Path

import numpy as np
from openpyxl import load_workbook
from openpyxl.styles import Alignment, Font, PatternFill

from q4_model import FOLDER, GROUPS, SWITCH, load_inputs, physical_samples, q2, solve


def write_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
                    encoding="utf-8")


def write_csv(path, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def read_analysis_data(output):
    path = output / "分析数据.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def write_report_section(output, section, text):
    """主求解和加密验证各自更新报告的一节，保留其他已完成内容。"""
    path = output / "分析报告.md"
    report = path.read_text(encoding="utf-8") if path.exists() else "# 问题四分析报告\n"
    start, end = f"<!-- {section}:start -->", f"<!-- {section}:end -->"
    block = start + "\n" + text.strip() + "\n" + end
    pattern = re.escape(start) + r".*?" + re.escape(end)
    if start in report:
        report = re.sub(pattern, lambda _: block, report, flags=re.S)
    else:
        report = report.rstrip() + "\n\n" + block + "\n"
    path.write_text(report, encoding="utf-8")


def at_time(result, second, key):
    if second < result.seconds[0] or second > result.seconds[-1]:
        raise ValueError("诊断插值禁止越过已计算区间。")
    return float(np.interp(second, result.seconds, [d[key] for d in result.diagnostics]))


def stage_statistics(result):
    end = result.seconds[-1]
    means = np.array([d["C_mean"] for d in result.diagnostics])
    edges = [0.0, min(SWITCH, end)]
    names = ["环境变化段"]
    note = "阶段边界/统计基于60s诊断及终点；非整采样时刻线性插值。"
    if end > SWITCH:
        late = result.seconds >= SWITCH
        if np.any(np.diff(means[late]) > 1e-9):
            edges.append(end)
            names.append("恒定环境段（非单调，未强行二分）")
        else:
            target = (at_time(result, SWITCH, "C_mean") + means[-1]) / 2
            mid = float(np.interp(target, means[late][::-1], result.seconds[late][::-1]))
            edges.extend([mid, end])
            names.extend(["恒定环境前半失水段", "恒定环境后半失水段"])
    rows = []
    for name, left, right in zip(names, edges[:-1], edges[1:]):
        if right <= left:
            continue
        drop = at_time(result, left, "C_mean") - at_time(result, right, "C_mean")
        sample_times = np.r_[left, result.seconds[(result.seconds > left) & (result.seconds < right)], right]
        rows.append({
            "group": result.summary["group"], "stage": name,
            "start_h": left / 3600, "end_h": right / 3600, "duration_h": (right - left) / 3600,
            "mean_moisture_drop": drop, "mean_q_kg_per_kg_h": drop / ((right - left) / 3600),
            "max_center_surface_gap_sampled": max(at_time(result, s, "C_center_surface_gap") for s in sample_times),
            "radius_drop_cm": at_time(result, left, "radius_cm") - at_time(result, right, "radius_cm"),
            "max_temperature_lag_C_sampled": max(at_time(result, s, "temperature_lag_C") for s in sample_times),
        })
    return rows, note


def write_main_outputs(result, output):
    template = q2.PROJECT_ROOT / "CUMCM2026Problems/A题/附件/附件3/result4.xlsx"
    book = load_workbook(template)
    if len(book.worksheets) != 1:
        raise ValueError("问题四模板应只有一个工作表。")
    sheet = book.active
    sheet.delete_rows(1, sheet.max_row)
    sheet.append(["时间\\到药材中心的距离（cm）"] + [round(i / 10, 1) for i in range(21)] + ["药材表面"])
    for second, c, diagnostic in zip(result.seconds[1:], result.moisture[1:], result.diagnostics[1:]):
        samples = physical_samples(c, diagnostic["radius_cm"] / 100)
        sheet.append([round(float(second), 4)] + [None if v is None else round(v, 4) for v in samples])
    sheet.freeze_panes = "B2"
    sheet.auto_filter.ref = sheet.dimensions
    sheet.column_dimensions["A"].width = 32
    sheet.row_dimensions[1].height = 26
    for cell in sheet[1]:
        cell.font = Font(name="Arial", bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="24476A")
        cell.alignment = Alignment(horizontal="center")
    for column in sheet.iter_cols(min_col=2):
        sheet.column_dimensions[column[0].column_letter].width = 12
        for cell in column[1:]:
            cell.number_format = "0.0000"
    for cell in sheet["A"][1:]:
        cell.number_format = "0.####"
    book.save(output / "result4.xlsx")
    book.close()
    lines = ["# 问题四 表6", "", "| 时间/h | 0 cm | 0.5 cm | 1.0 cm | 1.5 cm | 2.0 cm | 药材表面 |",
             "| ---: | ---: | ---: | ---: | ---: | ---: | ---: |"]
    chosen = [i for i, s in enumerate(result.seconds) if s > 0 and s % 21600 == 0]
    if len(result.seconds) - 1 not in chosen:
        chosen.append(len(result.seconds) - 1)
    for i in chosen:
        label = f"{result.seconds[i] / 3600:.4f}" + ("（结束）" if i == len(result.seconds) - 1 else "")
        samples = physical_samples(result.moisture[i], result.diagnostics[i]["radius_cm"] / 100, 0.5)
        lines.append("| " + label + " | " + " | ".join("—" if v is None else f"{v:.4f}" for v in samples) + " |")
    lines += ["", "含水率单位kg/kg；空白/破折号表示位置已在药材外部，不是零含水率。",
              "表面列为当时R(t)处的值；具体半径见过程诊断.csv中D组。Excel从60s开始，并补实际终点。",
              "严格达标使用未舍入值；显示0.1500不表示未达标。事件括区不是总误差界。"]
    write_report_section(output, "table6", "\n".join(lines))


def factorial_effects(hours):
    a, b, c, d = (hours[g] for g in "ABCD")
    return {"shrink_appendix3_h": b - a, "shrink_appendix4_h": d - c,
            "properties_fixed_h": c - a, "properties_shrink_h": d - b,
            "interaction_h": d - c - b + a, "total_D_minus_A_h": d - a}


def write_analysis(results, output):
    data = read_analysis_data(output)
    data["summaries"] = {g: r.summary for g, r in results.items()}
    data["stages"] = {g: stage_statistics(r)[0] for g, r in results.items()}
    for key in ("effects", "same_time", "same_mean_moisture"):
        data.pop(key, None)
    # 新一次求解后旧加密结果不能继续作为本次结果的验证。
    data.pop("validation", None)
    write_csv(output / "过程诊断.csv", [dict(group=g, **row)
                                      for g, r in results.items() for row in r.diagnostics])
    lines = ["# 四组因素对照与阶段机制分析", "",
             "所有组从0秒重算，使用相同环境、边界近似、积分面通量及守恒框架。",
             "A/B为附录3，C/D为附录4；A/C固定半径，B/D按附件2收缩。", "",
             "| 组别 | 结束时间/h | 最终半径/cm | 全程最大相对水量残差 |",
             "| --- | ---: | ---: | ---: |"]
    for g, r in results.items():
        s = r.summary
        lines.append(f"| {g} | {s['finish_hours']:.6f} | {s['final_radius_cm']:.4f} | {s['max_mass_residual_relative']:.3e} |")
    if set(results) == set(GROUPS):
        effects = factorial_effects({g: r.summary["finish_hours"] for g, r in results.items()})
        data["effects"] = effects
        lines += ["", "## 因素效应", "", "负值表示缩短时长；物性效应是整套公式变化，不单指D。", "",
                  "| 效应 | 时间差/h |", "| --- | ---: |"]
        labels = ["附录3下收缩效应 B−A", "附录4下收缩效应 D−C", "固定半径物性效应 C−A",
                  "收缩条件物性效应 D−B", "交互效应 D−C−B+A", "总差异 D−A"]
        lines.extend(f"| {label} | {value:.6f} |" for label, value in zip(labels, effects.values()))
        aligned = []
        common_end = min(r.seconds[-1] for r in results.values())
        for second in sorted(set([SWITCH, *np.arange(21600, common_end, 21600), common_end])):
            if second > common_end:
                continue
            for g, r in results.items():
                aligned.append({"group": g, "time_h": second / 3600,
                                **{k: at_time(r, second, k) for k in
                                   ("C_max", "C_mean", "C_center_surface_gap", "q_kg_per_kg_s")}})
        data["same_time"] = aligned
        equal = []
        for level in (2.0, 1.0, 0.5, 0.2):
            for g, r in results.items():
                means = np.array([d["C_mean"] for d in r.diagnostics])
                if np.any(np.diff(means) > 1e-9) or not means[-1] <= level <= means[0]:
                    continue  # 不对非单调轨迹反插值，不外推缺失等级。
                second = float(np.interp(level, means[::-1], r.seconds[::-1]))
                equal.append({"group": g, "target_C_mean": level, "time_h": second / 3600,
                              **{k: at_time(r, second, k) for k in
                                 ("C_max", "C_center_surface_gap", "q_kg_per_kg_s", "radius_cm")}})
        data["same_mean_moisture"] = equal
    lines += ["", "## 阶段分析", "", "后4h以剩余平均失水量一半分段，不预设恒速期。",
              "边界及统计基于60s诊断线性插值；极值是采样极值。各组阶段边界不同。", "",
              "| 组 | 阶段 | 起点/h | 终点/h | 时长/h | 平均失水量 | 平均排水速率/(kg/kg/h) | 最大内外差 |",
              "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |"]
    for r in results.values():
        rows, _ = stage_statistics(r)
        for row in rows:
            lines.append(f"| {row['group']} | {row['stage']} | {row['start_h']:.4f} | {row['end_h']:.4f} | "
                         f"{row['duration_h']:.4f} | {row['mean_moisture_drop']:.6f} | "
                         f"{row['mean_q_kg_per_kg_h']:.6f} | {row['max_center_surface_gap_sampled']:.6f} |")
    lines += ["", "## 解释边界", "",
              "内部迁移系数包含D/R²；表面单位干物质排水速率为2hm(Cs−Ceq)/R。",
              "不能仅凭交换面积变小推断排水减慢，也不能将四组差异直接作为真实因果证据。",
              "过程诊断CSV保存梯度、温度滞后、排水速率和内外D；同含水率对照仅对单调且覆盖该等级的轨迹输出。",
              "因素效应需结合离散参数验证判断；未做真实实验验证、环境敏感性或机制贡献率分解。"]
    write_json(output / "分析数据.json", data)
    if "D" not in results:
        write_report_section(output, "table6", "## 表6\n\n本次未计算D组；已有result4.xlsx属于此前运行。")
    write_report_section(output, "analysis", "\n".join(lines))
    write_report_section(output, "validation", "## 离散参数验证\n\n本次求解后尚未运行加密验证。")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--group", choices=["all", *GROUPS], default="all")
    parser.add_argument("--cells", type=int, default=80)
    parser.add_argument("--dt", type=float, default=1.0)
    parser.add_argument("--late-dt", type=float, default=10.0)
    parser.add_argument("--max-hours", type=float, default=240)
    parser.add_argument("--output", type=Path, default=FOLDER)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    inputs, results = load_inputs(), {}
    for group in GROUPS if args.group == "all" else [args.group]:
        result = solve(group, args.cells, args.dt, args.late_dt, args.max_hours, inputs=inputs)
        results[group] = result
        if group == "D":
            write_main_outputs(result, args.output)
        print(f"{group}组结束时间：{result.summary['finish_hours']:.6f} h", flush=True)
    write_analysis(results, args.output)


if __name__ == "__main__":
    main()
