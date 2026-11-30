"""验证问题二为何不直接沿用问题一的离散参数。

完整 3 h 计算使用四组中等规模参数，分别考察空间和时间加密带来的
结果变化。问题一参数 ``N=640, dt=1/64 s`` 只在短时间窗口实测速度，
再根据完整计算的时间步数外推成本；短窗口测试不用于判断 3 h 精度。
"""

from __future__ import annotations

import argparse
import time
from dataclasses import dataclass

import numpy as np

from q2_model import OUTPUT_SECONDS, Solution, load_environment, solve_coupled


PAPER_SECONDS = np.array([1800, 3600, 5400, 7200, 9000, 10800])
PAPER_RADIAL_INDICES = np.array([0, 5, 10, 15, 20])


@dataclass(frozen=True)
class Case:
    name: str
    cells: int
    dt: float


@dataclass(frozen=True)
class Run:
    case: Case
    elapsed_seconds: float
    solution: Solution


CURRENT = Case("当前参数", 80, 0.5)
SPACE_REFINED = Case("空间加密", 160, 0.5)
TIME_REFINED = Case("时间加密", 80, 0.25)
JOINT_REFINED = Case("联合加密参考", 160, 0.25)
Q1_PARAMETERS = Case("问题一参数", 640, 1 / 64)


def solve_case(environment, case, output_seconds):
    start = time.perf_counter()
    solution = solve_coupled(
        environment,
        output_seconds=output_seconds,
        cells=case.cells,
        dt=case.dt,
    )
    return Run(case, time.perf_counter() - start, solution)


def work_units(case, output_seconds):
    """返回单次 Picard 扫描处理的节点-时间步数量。

    每次扫描都要求解温度和水分两个三对角系统。比较不同参数时，两个
    系统这一公共因子会相消，因此这里不再额外乘 2。
    """
    steps = round(output_seconds / case.dt)
    return steps * (case.cells + 1)


def comparison_metrics(coarse, fine, paper_seconds=PAPER_SECONDS):
    if coarse.time.shape != fine.time.shape:
        raise ValueError("两组解必须具有相同的输出时间。")
    if coarse.radius.shape != fine.radius.shape:
        raise ValueError("两组解必须具有相同的输出半径。")
    if paper_seconds[-1] >= len(coarse.time):
        raise ValueError("计算时长不足以覆盖论文指定时刻。")

    paper_index = np.ix_(paper_seconds, PAPER_RADIAL_INDICES)
    temperature_difference = np.abs(coarse.temperature - fine.temperature)
    moisture_difference = np.abs(coarse.moisture - fine.moisture)
    coarse_temperature_paper = coarse.temperature[paper_index]
    fine_temperature_paper = fine.temperature[paper_index]
    coarse_moisture_paper = coarse.moisture[paper_index]
    fine_moisture_paper = fine.moisture[paper_index]

    return {
        "temperature_all": float(np.max(temperature_difference)),
        "moisture_all": float(np.max(moisture_difference)),
        "temperature_paper": float(
            np.max(np.abs(coarse_temperature_paper - fine_temperature_paper))
        ),
        "moisture_paper": float(
            np.max(np.abs(coarse_moisture_paper - fine_moisture_paper))
        ),
        "temperature_paper_rounded_changes": int(
            np.count_nonzero(
                np.round(coarse_temperature_paper, 4)
                != np.round(fine_temperature_paper, 4)
            )
        ),
        "moisture_paper_rounded_changes": int(
            np.count_nonzero(
                np.round(coarse_moisture_paper, 4)
                != np.round(fine_moisture_paper, 4)
            )
        ),
    }


def print_accuracy_table(runs):
    pairs = [
        ("仅空间加密", CURRENT, SPACE_REFINED),
        ("仅时间加密", CURRENT, TIME_REFINED),
        ("当前与联合加密", CURRENT, JOINT_REFINED),
        ("细时间步下空间加密", TIME_REFINED, JOINT_REFINED),
        ("细网格下时间加密", SPACE_REFINED, JOINT_REFINED),
    ]
    print("\n## 完整 3 h 结果差异")
    print(
        "| 对比 | 全部温度最大差/°C | 全部含水率最大差/(kg/kg) | "
        "论文点温度最大差/°C | 论文点含水率最大差/(kg/kg) | "
        "论文点四位小数改变数（温度/含水率） |"
    )
    print("| --- | ---: | ---: | ---: | ---: | ---: |")
    metrics_by_name = {}
    for label, coarse_case, fine_case in pairs:
        metrics = comparison_metrics(
            runs[coarse_case.name].solution,
            runs[fine_case.name].solution,
        )
        metrics_by_name[label] = metrics
        print(
            f"| {label} | {metrics['temperature_all']:.8g} | "
            f"{metrics['moisture_all']:.8g} | "
            f"{metrics['temperature_paper']:.8g} | "
            f"{metrics['moisture_paper']:.8g} | "
            f"{metrics['temperature_paper_rounded_changes']}/"
            f"{metrics['moisture_paper_rounded_changes']} |"
        )
    return metrics_by_name


def print_cost_analysis(full_runs, benchmark_runs, benchmark_seconds):
    current_work = work_units(CURRENT, OUTPUT_SECONDS)
    q1_work = work_units(Q1_PARAMETERS, OUTPUT_SECONDS)
    work_ratio = q1_work / current_work
    q1_benchmark = benchmark_runs[Q1_PARAMETERS.name]
    current_benchmark = benchmark_runs[CURRENT.name]
    measured_ratio = q1_benchmark.elapsed_seconds / current_benchmark.elapsed_seconds
    estimated_q1_full = q1_benchmark.elapsed_seconds * (
        OUTPUT_SECONDS / benchmark_seconds
    )

    print("\n## 计算成本")
    print(
        f"- 当前参数完整 3 h 实测：{full_runs[CURRENT.name].elapsed_seconds:.3f} s。"
    )
    print(
        f"- 问题一参数与当前参数的理论节点-时间步工作量之比："
        f"{work_ratio:.2f} 倍。"
    )
    print(
        f"- {benchmark_seconds} s 短窗口实测：当前参数 "
        f"{current_benchmark.elapsed_seconds:.3f} s，问题一参数 "
        f"{q1_benchmark.elapsed_seconds:.3f} s，实测耗时比 {measured_ratio:.2f} 倍。"
    )
    print(
        f"- 按短窗口线性外推，问题一参数完成 3 h 约需 "
        f"{estimated_q1_full / 60:.2f} min。该值受机器负载影响，只作成本估计。"
    )
    return work_ratio, measured_ratio, estimated_q1_full


def main():
    parser = argparse.ArgumentParser(
        description="比较问题二当前、加密和问题一离散参数的精度与成本。"
    )
    parser.add_argument(
        "--benchmark-seconds",
        type=int,
        default=120,
        help="问题一参数的短窗口测速时长，默认120秒。",
    )
    args = parser.parse_args()
    if args.benchmark_seconds <= 0 or args.benchmark_seconds > OUTPUT_SECONDS:
        parser.error("benchmark-seconds 必须位于 1 到 10800 之间。")

    print("# 问题二离散参数验证")
    print("\n## 完整计算配置")
    environment = load_environment()
    full_runs = {}
    for case in (CURRENT, SPACE_REFINED, TIME_REFINED, JOINT_REFINED):
        run = solve_case(environment, case, OUTPUT_SECONDS)
        full_runs[case.name] = run
        print(
            f"- {case.name}：N={case.cells}，dt={case.dt:g} s，"
            f"耗时={run.elapsed_seconds:.3f} s，"
            f"最大 Picard 次数={run.solution.max_picard_iterations}。",
            flush=True,
        )

    metrics = print_accuracy_table(full_runs)

    benchmark_environment = load_environment(args.benchmark_seconds)
    benchmark_runs = {}
    for case in (CURRENT, Q1_PARAMETERS):
        benchmark_runs[case.name] = solve_case(
            benchmark_environment, case, args.benchmark_seconds
        )
    work_ratio, _, _ = print_cost_analysis(
        full_runs, benchmark_runs, args.benchmark_seconds
    )

    current_to_fine = metrics["当前与联合加密"]
    print("\n## 结论")
    print(
        "1. N 和 dt 是数值离散参数，不应因为控制方程相似就直接从问题一照搬；"
        "第二问应根据自身的耦合强度、计算时长和误差要求单独验证。"
    )
    print(
        f"2. 当前参数相对 N=160、dt=0.25 s 的联合加密结果，在论文指定点的"
        f"最大差为 {current_to_fine['temperature_paper']:.8g} °C 和 "
        f"{current_to_fine['moisture_paper']:.8g} kg/kg。"
    )
    print(
        "3. 上述差异很小，但部分论文点的四位小数会改变，因此当前结果只能称为"
        "计算成本与精度的折中，不能称为已经达到严格四位小数收敛。"
    )
    print(
        f"4. 直接采用问题一参数会使理论节点-时间步工作量增至约 "
        f"{work_ratio:.2f} 倍；在缺少同条件实验误差基准时，这一额外成本并不自动"
        "转化为同等比例的建模可信度提升。"
    )


if __name__ == "__main__":
    main()
