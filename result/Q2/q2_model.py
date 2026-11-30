"""问题二：一维径向非线性热湿耦合模型的公共求解模块。

药材被视为半径固定的长圆柱，只考虑径向传热传质。温度和干基含水率
分别满足扩散型方程，但材料物性同时依赖温度和含水率，因此每个时间步
用 Picard 迭代进行耦合求解。
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import numpy as np
from openpyxl import load_workbook
from openpyxl.styles import Alignment, Font, PatternFill


PROJECT_ROOT = Path(__file__).resolve().parents[2]
ENVIRONMENT_FILE = PROJECT_ROOT / "result/pre/附件1_每秒分段线性插值.xlsx"
TEMPLATE_FILE = PROJECT_ROOT / "CUMCM2026Problems/A题/附件/附件3/result2.xlsx"
OUTPUT_FILE = Path(__file__).resolve().parent / "result2.xlsx"

RADIUS = 0.02
OUTPUT_SECONDS = 10_800
OUTPUT_RADIAL_POINTS = 21
FINAL_CELLS = 80
FINAL_DT = 0.5

INITIAL_TEMPERATURE = 28.0
INITIAL_MOISTURE = 2.55
# 附录3未重新给出表面对流系数，故沿用附录2；这是本模型的显式假设。
HEAT_TRANSFER_COEFFICIENT = 25.0
MASS_TRANSFER_COEFFICIENT = 8e-7

# 根据插值数据识别出的近似恒温起点。它只用于解释阶段，不会触发换方程或重置状态。
PLATEAU_START_SECONDS = 9_164


@dataclass(frozen=True)
class Environment:
    time: np.ndarray
    temperature: np.ndarray
    moisture: np.ndarray


@dataclass(frozen=True)
class Solution:
    time: np.ndarray
    radius: np.ndarray
    temperature: np.ndarray
    moisture: np.ndarray
    max_picard_iterations: int


def density(moisture):
    """湿物料密度 rho(C)，单位 kg/m^3。"""
    return 650.0 + 128.0 * moisture


def specific_heat(moisture):
    """比热容 cp(C)，单位 J/(kg·K)。"""
    return 1450.0 + 2736.0 * moisture / (moisture + 1.0)


def thermal_conductivity(moisture):
    """导热系数 k(C)，单位 W/(m·K)。"""
    return 0.21 + 0.38 * moisture / (moisture + 1.0)


def moisture_diffusivity(moisture, temperature_celsius):
    """有效水分扩散系数 D(C,T)，单位 m^2/s。"""
    temperature_kelvin = temperature_celsius + 273.15
    return (
        2.4e-3
        * np.exp(-0.45 / moisture)
        * np.exp(-3850.0 / temperature_kelvin)
    )


def load_environment(output_seconds=OUTPUT_SECONDS):
    """读取插值文件中 0—output_seconds 秒的烘房温度和水分浓度。"""
    workbook = load_workbook(ENVIRONMENT_FILE, read_only=True, data_only=True)
    try:
        sheet = workbook["每秒环境数据"]
        data = np.asarray(
            list(
                sheet.iter_rows(
                    min_row=2,
                    max_row=output_seconds + 2,
                    min_col=1,
                    max_col=3,
                    values_only=True,
                )
            ),
            dtype=float,
        )
    finally:
        workbook.close()

    expected_time = np.arange(output_seconds + 1, dtype=float)
    if data.shape != (output_seconds + 1, 3):
        raise ValueError(f"插值文件必须完整包含0—{output_seconds}秒的数据。")
    if not np.array_equal(data[:, 0], expected_time):
        raise ValueError("插值文件的时间列必须从0秒开始、每秒递增1秒。")
    if not np.isfinite(data).all():
        raise ValueError("插值后的环境数据包含空值或非有限数值。")
    if np.any(data[:, 2] <= 0):
        raise ValueError("环境水分浓度必须为正数。")
    return Environment(data[:, 0], data[:, 1], data[:, 2])


def _harmonic_mean(left, right):
    return 2.0 * left * right / (left + right)


def solve_tridiagonal(lower, diagonal, upper, rhs):
    """用 Thomas 追赶法求解三对角线性方程组。"""
    pivots = diagonal.copy()
    work = rhs.copy()
    for i in range(1, len(pivots)):
        if abs(pivots[i - 1]) < np.finfo(float).eps:
            raise np.linalg.LinAlgError("三对角矩阵出现零主元。")
        multiplier = lower[i - 1] / pivots[i - 1]
        pivots[i] -= multiplier * upper[i - 1]
        work[i] -= multiplier * work[i - 1]
    if abs(pivots[-1]) < np.finfo(float).eps:
        raise np.linalg.LinAlgError("三对角矩阵出现零主元。")

    result = np.empty_like(work)
    result[-1] = work[-1] / pivots[-1]
    for i in range(len(work) - 2, -1, -1):
        result[i] = (work[i] - upper[i] * result[i + 1]) / pivots[i]
    return result


def _build_diagonals(capacity, face_property, face_radius, boundary_exchange, radius, dr):
    conductance = face_radius * face_property / dr
    inward = np.zeros_like(capacity)
    outward = np.zeros_like(capacity)
    inward[1:] = conductance
    outward[:-1] = conductance

    lower = -inward[1:]
    diagonal = capacity + inward + outward
    diagonal[-1] += boundary_exchange * radius
    upper = -outward[:-1]
    return lower, diagonal, upper


def solve_coupled(
    environment,
    output_seconds=OUTPUT_SECONDS,
    cells=FINAL_CELLS,
    dt=FINAL_DT,
    temperature_tolerance=1e-8,
    moisture_tolerance=1e-10,
    max_iterations=50,
    observer=None,
):
    """求解耦合模型并返回每1秒、每0.1 cm处的温度和干基含水率。"""
    if cells <= 0 or cells % (OUTPUT_RADIAL_POINTS - 1) != 0:
        raise ValueError("径向分段数必须是20的正整数倍。")
    time_stride = round(1.0 / dt)
    if dt <= 0 or not np.isclose(time_stride * dt, 1.0):
        raise ValueError("时间步长必须为正数且能整除1秒。")
    step_count = round(output_seconds / dt)
    if not np.isclose(step_count * dt, output_seconds):
        raise ValueError("时间步长必须能整除总计算时间。")
    if len(environment.time) < output_seconds + 1:
        raise ValueError("环境数据长度不足。")

    dr = RADIUS / cells
    internal_radius = np.arange(cells + 1, dtype=float) * dr
    inner = np.maximum(0.0, internal_radius - dr / 2.0)
    outer = np.minimum(RADIUS, internal_radius + dr / 2.0)
    volume_weight = (outer**2 - inner**2) / 2.0
    face_radius = outer[:-1]

    internal_time = np.arange(step_count + 1, dtype=float) * dt
    environment_temperature = np.interp(
        internal_time, environment.time, environment.temperature
    )
    environment_moisture = np.interp(
        internal_time, environment.time, environment.moisture
    )

    output_time = np.arange(output_seconds + 1)
    output_radius = np.linspace(0.0, RADIUS, OUTPUT_RADIAL_POINTS)
    output_indices = np.arange(OUTPUT_RADIAL_POINTS) * (
        cells // (OUTPUT_RADIAL_POINTS - 1)
    )
    output_temperature = np.empty((output_seconds + 1, OUTPUT_RADIAL_POINTS))
    output_moisture = np.empty_like(output_temperature)

    current_temperature = np.full(cells + 1, INITIAL_TEMPERATURE)
    current_moisture = np.full(cells + 1, INITIAL_MOISTURE)
    output_temperature[0] = current_temperature[output_indices]
    output_moisture[0] = current_moisture[output_indices]
    max_iterations_used = 0

    for step in range(step_count):
        guess_temperature = current_temperature.copy()
        guess_moisture = current_moisture.copy()

        for iteration in range(1, max_iterations + 1):
            rho_cp = density(guess_moisture) * specific_heat(guess_moisture)
            heat_capacity = rho_cp * volume_weight / dt
            conductivity = thermal_conductivity(guess_moisture)
            face_conductivity = _harmonic_mean(
                conductivity[:-1], conductivity[1:]
            )
            lower, diagonal, upper = _build_diagonals(
                heat_capacity,
                face_conductivity,
                face_radius,
                HEAT_TRANSFER_COEFFICIENT,
                RADIUS,
                dr,
            )
            rhs = heat_capacity * current_temperature
            rhs[-1] += (
                HEAT_TRANSFER_COEFFICIENT
                * RADIUS
                * environment_temperature[step + 1]
            )
            new_temperature = solve_tridiagonal(lower, diagonal, upper, rhs)

            diffusivity = moisture_diffusivity(guess_moisture, new_temperature)
            face_diffusivity = _harmonic_mean(diffusivity[:-1], diffusivity[1:])
            moisture_capacity = volume_weight / dt
            lower, diagonal, upper = _build_diagonals(
                moisture_capacity,
                face_diffusivity,
                face_radius,
                MASS_TRANSFER_COEFFICIENT,
                RADIUS,
                dr,
            )
            rhs = moisture_capacity * current_moisture
            rhs[-1] += (
                MASS_TRANSFER_COEFFICIENT
                * RADIUS
                * environment_moisture[step + 1]
            )
            new_moisture = solve_tridiagonal(lower, diagonal, upper, rhs)

            if not np.isfinite(new_temperature).all():
                raise RuntimeError(f"第{internal_time[step + 1]:g}秒出现无效温度。")
            if not np.isfinite(new_moisture).all() or np.any(new_moisture <= 0):
                raise RuntimeError(f"第{internal_time[step + 1]:g}秒出现无效含水率。")

            temperature_error = np.max(np.abs(new_temperature - guess_temperature))
            moisture_error = np.max(np.abs(new_moisture - guess_moisture))
            guess_temperature = new_temperature
            guess_moisture = new_moisture
            if (
                temperature_error <= temperature_tolerance
                and moisture_error <= moisture_tolerance
            ):
                current_temperature = new_temperature
                current_moisture = new_moisture
                max_iterations_used = max(max_iterations_used, iteration)
                break
        else:
            raise RuntimeError(
                f"第{internal_time[step + 1]:g}秒 Picard 迭代未在"
                f"{max_iterations}次内收敛。"
            )

        if observer is not None:
            observer(internal_time[step + 1], current_temperature, current_moisture,
                     volume_weight, (environment_temperature[step + 1],
                                     environment_moisture[step + 1]))
        if (step + 1) % time_stride == 0:
            output_index = (step + 1) // time_stride
            output_temperature[output_index] = current_temperature[output_indices]
            output_moisture[output_index] = current_moisture[output_indices]

    return Solution(
        output_time,
        output_radius,
        output_temperature,
        output_moisture,
        max_iterations_used,
    )


def write_result_sheet(
    sheet_name: Literal["温度", "水分浓度"], time, radius, values
):
    """只更新 result2.xlsx 中指定的一个工作表。"""
    source = OUTPUT_FILE if OUTPUT_FILE.exists() else TEMPLATE_FILE
    workbook = load_workbook(source)
    if workbook.sheetnames != ["温度", "水分浓度"]:
        raise ValueError("result2.xlsx必须且只能包含“温度”和“水分浓度”工作表。")

    sheet = workbook[sheet_name]
    sheet.delete_rows(1, sheet.max_row)
    sheet.append(
        ["时间\\到药材中心的距离（cm）"]
        + [round(float(value * 100.0), 1) for value in radius]
    )
    for second, row in zip(time[1:], values[1:]):
        sheet.append([int(second)] + [round(float(value), 4) for value in row])

    sheet.freeze_panes = "B2"
    sheet.auto_filter.ref = sheet.dimensions
    sheet.column_dimensions["A"].width = 30
    sheet.row_dimensions[1].height = 24
    for cell in sheet[1]:
        cell.font = Font(name="Arial", bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="24476A")
        cell.alignment = Alignment(horizontal="center", vertical="center")
    for cell in sheet["A"][1:]:
        cell.number_format = "0"
    for column in sheet.iter_cols(min_col=2):
        sheet.column_dimensions[column[0].column_letter].width = 12
        column[0].number_format = "0.0"
        for cell in column[1:]:
            cell.number_format = "0.0000"

    workbook.save(OUTPUT_FILE)
    return OUTPUT_FILE


def print_selected_table(title, solution, values):
    """打印题目指定时刻和五个代表性径向位置的结果。"""
    radial_indices = [0, 5, 10, 15, 20]
    selected_seconds = [1800, 3600, 5400, 7200, 9000, 10800]
    print(title)
    print(
        "时间/s"
        + "".join(
            f"{solution.radius[index] * 100:>12.1f} cm"
            for index in radial_indices
        )
    )
    for second in selected_seconds:
        print(
            f"{second:>6}"
            + "".join(f"{values[second, index]:>15.4f}" for index in radial_indices)
        )


def print_stage_definition():
    """说明由附件1识别的阶段分界，不参与状态重置。"""
    print(
        f"阶段标记：0—{PLATEAU_START_SECONDS} s为动态升温/预热平衡段，"
        f"{PLATEAU_START_SECONDS}—{OUTPUT_SECONDS} s为近似恒温干燥段；"
        "两阶段连续计算，不重置温度和含水率。"
    )
