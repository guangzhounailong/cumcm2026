"""独立空间/时间加密；不覆盖主结果工作簿。"""

import json

from solve_moisture_q3 import FOLDER, solve


def main():
    runs = {}
    cases = [("基准", 80, 0.5, 10), ("时间加密", 80, 0.25, 5),
             ("空间加密", 160, 0.5, 10)]
    for name, cells, dt, late_dt in cases:
        print(name, flush=True)
        result = solve(cells=cells, dt=dt, late_dt=late_dt)
        runs[name] = result.summary
        print(f"{name}：{result.summary['finish_hours']:.8f} h", flush=True)
    baseline = runs["基准"]["finish_seconds"]
    lines = ["# 问题三离散参数验证", "",
             "| 方案 | 径向分段数 | 3—4 h步长/s | 4 h后步长/s | 结束时间/h | 与基准差/s |",
             "| --- | ---: | ---: | ---: | ---: | ---: |"]
    for name, summary in runs.items():
        lines.append(f"| {name} | {summary['cells']} | {summary['dt_3_to_4h_seconds']} | "
                     f"{summary['dt_after_4h_seconds']} | {summary['finish_hours']:.8f} | "
                     f"{summary['finish_seconds'] - baseline:.4f} |")
    lines += ["", "这些对照仅衡量本次加密引起的终点变化，不能证明四位小数均准确。",
              "所有方案使用同一份Q2四位小数末态插值重启，因此未消除重启误差。",
              "未进行真实实验验证或边界参数敏感性分析。"]
    (FOLDER / "离散参数验证.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (FOLDER / "离散参数验证.json").write_text(
        json.dumps(runs, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
