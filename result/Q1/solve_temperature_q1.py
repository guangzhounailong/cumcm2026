"""第一问：一维径向传热，有限体积法与隐式时间推进。

假设物性和半径不变，忽略轴向传热、蒸发吸热及内部热源。
内部采用细网格计算，只按题目要求输出每 1 s、每 0.1 cm 的结果。
"""

from pathlib import Path

import numpy as np
from openpyxl import load_workbook
from openpyxl.styles import Alignment, Font, PatternFill


FINAL_CELLS = 640
FINAL_DT = 1 / 64
OUTPUT_SECONDS = 1800
OUTPUT_RADIAL_POINTS = 21


def load_environment_temperature():
    """读取已生成的每秒插值数据中0—1800秒的环境温度。"""
    source = Path(__file__).resolve().parent.parent / "pre/附件1_每秒分段线性插值.xlsx"
    workbook = load_workbook(source, read_only=True, data_only=True)
    try:
        sheet = workbook["每秒环境数据"]
        data = np.asarray(
            list(
                sheet.iter_rows(
                    min_row=2,
                    max_row=OUTPUT_SECONDS + 2,
                    max_col=2,
                    values_only=True,
                )
            ),
            dtype=float,
        )
    finally:
        workbook.close()
    if not np.array_equal(data[:, 0], np.arange(OUTPUT_SECONDS + 1)):
        raise ValueError("插值数据必须按顺序包含0—1800秒，每秒一行。")
    if not np.isfinite(data[:, 1]).all():
        raise ValueError("插值后的环境温度包含空值或非有限数值。")
    return data[:, 1]


def factor_tridiagonal(lower, diagonal, upper):
    """对固定三对角矩阵进行一次LU分解。"""
    multipliers = lower.copy()
    pivots = diagonal.copy()
    for i in range(1, len(pivots)):
        multipliers[i - 1] /= pivots[i - 1]
        pivots[i] -= multipliers[i - 1] * upper[i - 1]
    if np.any(np.abs(pivots) < np.finfo(float).eps):
        raise np.linalg.LinAlgError("三对角矩阵出现零主元。")
    return multipliers, pivots, upper.copy()


def solve_factored_tridiagonal(factors, rhs):
    """利用已分解的三对角矩阵求解一个右端项。"""
    multipliers, pivots, upper = factors
    work = rhs.copy()
    for i in range(1, len(work)):
        work[i] -= multipliers[i - 1] * work[i - 1]
    solution = np.empty_like(work)
    solution[-1] = work[-1] / pivots[-1]
    for i in range(len(work) - 2, -1, -1):
        solution[i] = (work[i] - upper[i] * solution[i + 1]) / pivots[i]
    return solution


def solve_temperature(environment_temperature, cells=FINAL_CELLS, dt=FINAL_DT, observer=None):
    """返回每1秒、每0.1 cm处的温度结果。"""
    if cells % (OUTPUT_RADIAL_POINTS - 1) != 0:
        raise ValueError("径向分段数必须是20的整数倍，才能精确输出每0.1 cm的结果。")
    time_stride = round(1 / dt)
    if not np.isclose(time_stride * dt, 1.0):
        raise ValueError("时间步长必须能整除1秒。")

    radius = 0.02
    density, specific_heat = 820.0, 2600.0
    conductivity, convection = 0.36, 25.0
    dr = radius / cells
    internal_radius = np.arange(cells + 1) * dr
    internal_time = np.arange(round(OUTPUT_SECONDS / dt) + 1) * dt
    environment_time = np.arange(len(environment_temperature))
    # 已有文件每1秒给出一个边界值；这里只为1/64秒内部推进取值，不重算或改写插值文件。
    environment_temperature = np.interp(
        internal_time, environment_time, environment_temperature
    )

    inner = np.maximum(0.0, internal_radius - dr / 2)
    outer = np.minimum(radius, internal_radius + dr / 2)
    weight = (outer**2 - inner**2) / 2
    capacity = density * specific_heat * weight / dt
    inward = conductivity * inner / dr
    outward = conductivity * outer / dr
    surface_exchange = convection * radius

    lower = -inward[1:]
    diagonal = capacity + inward + outward
    diagonal[-1] = capacity[-1] + inward[-1] + surface_exchange
    upper = -outward[:-1]
    factors = factor_tridiagonal(lower, diagonal, upper)

    output_time = np.arange(OUTPUT_SECONDS + 1)
    output_radius = np.linspace(0.0, radius, OUTPUT_RADIAL_POINTS)
    output_indices = np.arange(OUTPUT_RADIAL_POINTS) * (
        cells // (OUTPUT_RADIAL_POINTS - 1)
    )
    result = np.empty((OUTPUT_SECONDS + 1, OUTPUT_RADIAL_POINTS))
    current = np.full(cells + 1, 28.0)
    result[0] = current[output_indices]

    for n in range(len(internal_time) - 1):
        rhs = capacity * current
        rhs[-1] += surface_exchange * environment_temperature[n + 1]
        current = solve_factored_tridiagonal(factors, rhs)
        if observer is not None:
            observer(internal_time[n + 1], current, weight, environment_temperature[n + 1])
        if (n + 1) % time_stride == 0:
            result[(n + 1) // time_stride] = current[output_indices]

    return output_time, output_radius, result


def save_temperature(time, radius, temperature):
    """将1—1800秒温度写入模板化result1.xlsx的“温度”工作表。"""
    folder = Path(__file__).resolve().parent
    output = folder / "result1.xlsx"
    template = folder.parent.parent / "CUMCM2026Problems/A题/附件/附件3/result1.xlsx"
    workbook = load_workbook(output if output.exists() else template)
    if workbook.sheetnames != ["温度", "水分浓度"]:
        raise ValueError("result1.xlsx必须且只能包含“温度”和“水分浓度”工作表。")

    sheet = workbook["温度"]
    sheet.delete_rows(1, sheet.max_row)
    sheet.append(["时间\\到药材中心的距离"] + [round(float(r * 100), 1) for r in radius])
    for second, values in zip(time[1:], temperature[1:]):
        sheet.append([int(second)] + [round(float(value), 4) for value in values])

    sheet.freeze_panes = "B2"
    sheet.auto_filter.ref = sheet.dimensions
    sheet.column_dimensions["A"].width = 26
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
    workbook.save(output)
    return output


def main():
    time, radius, temperature = solve_temperature(load_environment_temperature())
    indices = [0, 5, 10, 15, 20]
    print("药材温度（°C）；列为距轴线的径向距离")
    print("时间/s" + "".join(f"{radius[i] * 100:>12.1f} cm" for i in indices))
    for second in [100, 300, 600, 900, 1200, 1500, 1800]:
        print(f"{second:>6}" + "".join(f"{temperature[second, i]:>15.4f}" for i in indices))
    output = save_temperature(time, radius, temperature)
    print(
        f"计算完成：内部{FINAL_CELLS}段、时间步长{FINAL_DT:g}秒；"
        f"输出{OUTPUT_SECONDS}个时刻 × {OUTPUT_RADIAL_POINTS}个径向节点。"
    )
    print(f"已保存：{output}")


if __name__ == "__main__":
    main()
