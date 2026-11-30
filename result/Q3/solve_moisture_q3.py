"""问题三：复用问题二产物，连续推进至全域含水率严格低于阈值。"""

import argparse
import json
import sys
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from openpyxl import load_workbook
from openpyxl.styles import Alignment, Font, PatternFill

FOLDER = Path(__file__).resolve().parent
sys.path.insert(0, str(FOLDER.parent / "Q2"))
import q2_model as q2

RESTART_SECOND = 10800
CONSTANT_SECOND = 14400
THRESHOLD = 0.15
TEMPLATE = q2.PROJECT_ROOT / "CUMCM2026Problems/A题/附件/附件3/result3.xlsx"
QUADRATURE_NODES, QUADRATURE_WEIGHTS = np.polynomial.legendre.leggauss(16)
QUADRATURE_NODES = (QUADRATURE_NODES[:, None] + 1) / 2
QUADRATURE_WEIGHTS = QUADRATURE_WEIGHTS / 2


def integrated_diffusivity(moisture, temperature):
    """沿节点间线性状态路径积分D，避免端点调和平均在低含水率外层失真。"""
    sample_c = moisture[:-1] + QUADRATURE_NODES * np.diff(moisture)
    sample_t = temperature[:-1] + QUADRATURE_NODES * np.diff(temperature)
    return QUADRATURE_WEIGHTS @ q2.moisture_diffusivity(sample_c, sample_t)


@dataclass
class Result:
    seconds: np.ndarray
    moisture: np.ndarray
    summary: dict


def load_restart(cells):
    """逐秒读取Q2产物；仅抽取60 s输出，末行线性插值恢复内部状态。"""
    workbook = load_workbook(q2.OUTPUT_FILE, read_only=True, data_only=True)
    fields = {}
    try:
        for name in ("温度", "水分浓度"):
            rows = list(workbook[name].values)
            radius = np.asarray(rows[0][1:], dtype=float) / 100
            data = np.asarray(rows[1:], dtype=float)
            if data.shape != (RESTART_SECOND, 22):
                raise ValueError(f"Q2的{name}表应包含1—10800 s、21个径向节点。")
            if not np.array_equal(data[:, 0], np.arange(1, RESTART_SECOND + 1)):
                raise ValueError("Q2时间列不完整。")
            if not np.allclose(radius, np.linspace(0, q2.RADIUS, 21)):
                raise ValueError("Q2空间列应为0—2 cm，每隔0.1 cm。")
            if not np.isfinite(data).all():
                raise ValueError("Q2产物包含缺失或非有限数值。")
            fields[name] = data[:, 1:]
    finally:
        workbook.close()
    internal_radius = np.linspace(0, q2.RADIUS, cells + 1)
    temperature = np.interp(internal_radius, radius, fields["温度"][-1])
    moisture = np.interp(internal_radius, radius, fields["水分浓度"][-1])
    return temperature, moisture, fields["水分浓度"][59::60].copy()


def plateau_means(environment):
    """仅用插值附件，计算9164—14400 s的梯形积分时间均值。"""
    mask = environment.time >= q2.PLATEAU_START_SECONDS
    seconds = environment.time[mask]
    duration = seconds[-1] - seconds[0]
    return tuple(float(np.trapezoid(values[mask], seconds) / duration)
                 for values in (environment.temperature, environment.moisture))


def boundary(second, environment, means):
    if second <= CONSTANT_SECOND:
        return (float(np.interp(second, environment.time, environment.temperature)),
                float(np.interp(second, environment.time, environment.moisture)))
    return means


class Stepper:
    """继承Q2有限体积框架；4 h后可使用对状态积分的扩散面系数。"""

    def __init__(self, cells):
        self.radius = np.linspace(0, q2.RADIUS, cells + 1)
        self.dr = q2.RADIUS / cells
        inner = np.maximum(0, self.radius - self.dr / 2)
        outer = np.minimum(q2.RADIUS, self.radius + self.dr / 2)
        self.weight = (outer**2 - inner**2) / 2
        self.face_radius = outer[:-1]
        self.max_iterations = 0

    def advance(self, temperature, moisture, dt, ambient, flux="harmonic"):
        guess_t, guess_c = temperature.copy(), moisture.copy()
        for iteration in range(1, 51):
            capacity = q2.density(guess_c) * q2.specific_heat(guess_c) * self.weight / dt
            conductivity = q2.thermal_conductivity(guess_c)
            new_t = self._solve(capacity, conductivity, q2.HEAT_TRANSFER_COEFFICIENT,
                                temperature, ambient[0])
            diffusivity = q2.moisture_diffusivity(guess_c, new_t)
            face_diffusivity = (integrated_diffusivity(guess_c, new_t)
                                if flux == "integral" else None)
            new_c = self._solve(self.weight / dt, diffusivity,
                                q2.MASS_TRANSFER_COEFFICIENT, moisture, ambient[1], face_diffusivity)
            if not np.isfinite(new_t).all() or not np.isfinite(new_c).all() or np.any(new_c <= 0):
                raise RuntimeError("出现非有限温湿度或非正含水率。")
            converged = (np.max(np.abs(new_t - guess_t)) <= 1e-8
                         and np.max(np.abs(new_c - guess_c)) <= 1e-10)
            guess_t, guess_c = new_t, new_c
            if converged:
                self.max_iterations = max(self.max_iterations, iteration)
                return new_t, new_c
        raise RuntimeError("Picard迭代50次未收敛，请减小步长。")

    def _solve(self, capacity, prop, exchange, previous, ambient, face_prop=None):
        if face_prop is None:
            face_prop = q2._harmonic_mean(prop[:-1], prop[1:])
        diagonals = q2._build_diagonals(capacity, face_prop, self.face_radius,
                                      exchange, q2.RADIUS, self.dr)
        rhs = capacity * previous
        rhs[-1] += exchange * q2.RADIUS * ambient
        return q2.solve_tridiagonal(*diagonals, rhs)


def locate_finish(stepper, temperature, moisture, second, dt, environment, means, tolerance, flux="harmonic"):
    """从同一左端状态重新求解半区间，返回已达标上界及时间区间。"""
    low, high = 0.0, dt
    end_t, end_c = stepper.advance(temperature, moisture, high,
                                  boundary(second + high, environment, means), flux=flux)
    if np.max(moisture) < THRESHOLD or np.max(end_c) >= THRESHOLD:
        raise ValueError("终点定位需要未达标左端和已达标右端。")
    while high - low > tolerance:
        middle = (low + high) / 2
        mid_t, mid_c = stepper.advance(temperature, moisture, middle,
                                      boundary(second + middle, environment, means), flux=flux)
        if np.max(mid_c) < THRESHOLD:
            high, end_t, end_c = middle, mid_t, mid_c
        else:
            low = middle
    return second + high, end_t, end_c, [second + low, second + high]


def solve(cells=80, dt=0.5, late_dt=10.0, event_tolerance=0.01, max_hours=240, progress=True, flux="integral", restart=None, observer=None):
    if cells <= 0 or cells % 20:
        raise ValueError("cells必须为20的正整数倍。")
    if not all(np.isfinite(v) and v > 0 for v in (dt, late_dt, event_tolerance, max_hours)):
        raise ValueError("步长、终点容差、最大时长必须是有限正数。")
    if event_tolerance >= min(dt, late_dt) or max_hours <= 4:
        raise ValueError("终点容差应小于步长，最大时长应大于4 h。")
    if flux not in ("harmonic", "integral"):
        raise ValueError("flux应为harmonic或integral。")
    start = time.perf_counter()
    environment = q2.load_environment(CONSTANT_SECOND)
    means = plateau_means(environment)
    temperature, moisture, history = load_restart(cells) if restart is None else restart
    temperature, moisture = temperature.copy(), moisture.copy()
    if temperature.shape != (cells + 1,) or moisture.shape != (cells + 1,):
        raise ValueError("重启状态必须匹配内部网格。")
    stepper = Stepper(cells)
    indices = np.arange(21) * (cells // 20)
    seconds = list(np.arange(60, RESTART_SECOND + 1, 60, dtype=float))
    rows = list(history)
    second, next_output = float(RESTART_SECOND), RESTART_SECOND + 60
    next_progress = 6 * 3600
    # 以下达标时刻是逐步线性插值诊断；最终全域终点另行重算定位。
    radial_crossings = np.full(21, np.nan)
    average_crossing = None
    max_radial_increase = 0.0
    max_temporal_increase = 0.0
    temporal_increase_location = None
    bracket = None
    while second < max_hours * 3600:
        nominal_dt = dt if second < CONSTANT_SECOND else late_dt
        stop = min(next_output, max_hours * 3600)
        if second < CONSTANT_SECOND:
            stop = min(stop, CONSTANT_SECOND)
        step_dt = min(nominal_dt, stop - second)
        active_flux = "harmonic" if second < CONSTANT_SECOND else flux
        new_t, new_c = stepper.advance(temperature, moisture, step_dt,
                                       boundary(second + step_dt, environment, means), flux=active_flux)
        new_second = second + step_dt
        if np.max(new_c) < THRESHOLD:
            new_second, new_t, new_c, bracket = locate_finish(
                stepper, temperature, moisture, second, step_dt, environment, means, event_tolerance, active_flux)
        max_radial_increase = max(max_radial_increase, float(np.max(np.diff(new_c))))
        increase = float(np.max(new_c - moisture))
        if increase > max_temporal_increase:
            max_temporal_increase = increase
            temporal_increase_location = {
                "second": new_second,
                "radius_cm": float(stepper.radius[np.argmax(new_c - moisture)] * 100),
            }
        old_values, new_values = moisture[indices], new_c[indices]
        crossed = np.isnan(radial_crossings) & (old_values >= THRESHOLD) & (new_values < THRESHOLD)
        radial_crossings[crossed] = second + (new_second - second) * (
            old_values[crossed] - THRESHOLD) / (old_values[crossed] - new_values[crossed])
        old_mean = float(np.dot(moisture, stepper.weight) / np.sum(stepper.weight))
        new_mean = float(np.dot(new_c, stepper.weight) / np.sum(stepper.weight))
        if average_crossing is None and old_mean >= THRESHOLD > new_mean:
            average_crossing = second + (new_second - second) * (old_mean - THRESHOLD) / (old_mean - new_mean)
        if observer is not None:
            observer(new_second, new_t, new_c, stepper.weight,
                     boundary(new_second, environment, means))
        second, temperature, moisture = new_second, new_t, new_c
        if second == next_output or bracket is not None:
            seconds.append(second)
            rows.append(moisture[indices].copy())
            next_output += 60
        if progress and second >= next_progress:
            print(f"已推进至 {second / 3600:.2f} h，最大含水率 {np.max(moisture):.6f}", flush=True)
            next_progress += 6 * 3600
        if bracket is not None:
            break
    if bracket is None:
        raise RuntimeError(f"在{max_hours:g} h内未达标；不将时间上限当作烘干时间。")
    summary = {
        "finish_seconds": second, "finish_hours": second / 3600,
        "event_bracket_seconds": bracket, "max_final_moisture": float(np.max(moisture)),
        "wettest_radius_cm": float(stepper.radius[np.argmax(moisture)] * 100),
        "plateau_interval_seconds": [q2.PLATEAU_START_SECONDS, CONSTANT_SECOND],
        "ambient_temperature_mean": means[0], "ambient_moisture_mean": means[1],
        "cells": cells, "dt_3_to_4h_seconds": dt, "dt_after_4h_seconds": late_dt,
        "diffusion_face_scheme_after_4h": flux,
        "event_tolerance_seconds": event_tolerance, "max_picard_iterations": stepper.max_iterations,
        "maximum_outward_moisture_increase": max_radial_increase,
        "maximum_temporal_moisture_increase": max_temporal_increase,
        "maximum_temporal_increase_location": temporal_increase_location,
        "radial_crossing_seconds_approx": radial_crossings.tolist(),
        "average_crossing_seconds_approx": average_crossing,
        "final_surface_diffusivity": float(q2.moisture_diffusivity(moisture[-1], temperature[-1])),
        "final_center_diffusivity": float(q2.moisture_diffusivity(moisture[0], temperature[0])),
        "elapsed_seconds": time.perf_counter() - start,
        "restart_note": ("0—3h复用Q2；3h的21点四位小数温湿度线性插值至内部网格，未恢复Q2原始高精度末态。"
                         if restart is None else "调用方提供的内部末态；来源由检验记录说明。"),
        "error_note": "终点括区宽度仅为事件定位误差，不包括离散误差、Q2重启误差及模型误差。",
    }
    return Result(np.asarray(seconds), np.asarray(rows), summary)


def write_outputs(result):
    """遵循现有项目的openpyxl导出方式，保留题目模板单工作表结构。"""
    workbook = load_workbook(TEMPLATE)
    sheet = workbook.active
    sheet.delete_rows(1, sheet.max_row)
    sheet.append(["时间\\到药材中心的距离（cm）"] + [round(i / 10, 1) for i in range(21)])
    for second, row in zip(result.seconds, result.moisture):
        sheet.append([round(float(second), 4)] + [round(float(value), 4) for value in row])
    sheet.freeze_panes = "B2"
    sheet.auto_filter.ref = sheet.dimensions
    sheet.column_dimensions["A"].width = 30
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
    workbook.save(FOLDER / "result3.xlsx")
    with (FOLDER / "求解摘要.json").open("w", encoding="utf-8") as file:
        json.dump(result.summary, file, ensure_ascii=False, indent=2, allow_nan=False)
    lines = ["# 问题三 表5", "", "| 时间/h | 0 cm | 0.5 cm | 1.0 cm | 1.5 cm | 2.0 cm |",
             "| ---: | ---: | ---: | ---: | ---: | ---: |"]
    selected = [i for i, t in enumerate(result.seconds) if t % 21600 == 0]
    if len(result.seconds) - 1 not in selected:
        selected.append(len(result.seconds) - 1)
    for i in selected:
        label = f"{result.seconds[i] / 3600:.4f}"
        if i == len(result.seconds) - 1:
            label += "（结束）"
        lines.append("| " + label + " | " + " | ".join(
            f"{v:.4f}" for v in result.moisture[i, ::5]) + " |")
    lines += ["", "含水率单位：kg/kg。末行采用已达标时间上界；未舍入最大值严格小于0.15，",
              "显示为0.1500是四位小数舍入结果。事件定位精度不代表总误差。"]
    (FOLDER / "表5_药材烘干过程.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cells", type=int, default=80)
    parser.add_argument("--dt", type=float, default=0.5)
    parser.add_argument("--late-dt", type=float, default=10.0)
    parser.add_argument("--flux", choices=("harmonic", "integral"), default="integral")
    args = parser.parse_args()
    result = solve(cells=args.cells, dt=args.dt, late_dt=args.late_dt, flux=args.flux)
    write_outputs(result)
    print(f"烘干时间：{result.summary['finish_hours']:.4f} h", flush=True)
    print(f"已保存：{FOLDER / 'result3.xlsx'}")


if __name__ == "__main__":
    main()
