"""第一问：径向有限体积、后向欧拉和Picard迭代计算干基含水率。

固定半径，忽略端面，采用题设浓度差有效传质边界。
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


def load_environment_moisture():
    """读取已生成的每秒插值数据中0—1800秒的环境水分浓度。"""
    source = Path(__file__).resolve().parent.parent / "pre/附件1_每秒分段线性插值.xlsx"
    workbook = load_workbook(source, read_only=True, data_only=True)
    try:
        sheet = workbook["每秒环境数据"]
        data = np.asarray(
            list(
                sheet.iter_rows(
                    min_row=2,
                    max_row=OUTPUT_SECONDS + 2,
                    max_col=3,
                    values_only=True,
                )
            ),
            dtype=float,
        )
    finally:
        workbook.close()
    if not np.array_equal(data[:, 0], np.arange(OUTPUT_SECONDS + 1)):
        raise ValueError("插值数据必须按顺序包含0—1800秒，每秒一行。")
    if not np.isfinite(data[:, 2]).all() or np.any(data[:, 2] <= 0):
        raise ValueError("插值后的环境水分浓度必须为有限正数。")
    return data[:, 2]


def solve_tridiagonal(lower, diagonal, upper, rhs):
    """用Thomas追赶法求解三对角线性方程组。"""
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

    solution = np.empty_like(work)
    solution[-1] = work[-1] / pivots[-1]
    for i in range(len(work) - 2, -1, -1):
        solution[i] = (work[i] - upper[i] * solution[i + 1]) / pivots[i]
    return solution


def solve_moisture(environment_moisture, cells=FINAL_CELLS, dt=FINAL_DT, observer=None):
    """返回每1秒、每0.1 cm处的干基含水率。"""
    if cells % (OUTPUT_RADIAL_POINTS - 1) != 0:
        raise ValueError("径向分段数必须是20的整数倍，才能精确输出每0.1 cm的结果。")
    time_stride = round(1 / dt)
    if not np.isclose(time_stride * dt, 1.0):
        raise ValueError("时间步长必须能整除1秒。")

    radius = 0.02
    dr = radius / cells
    transfer = 8e-7
    tolerance, max_iterations = 1e-10, 100
    internal_radius = np.arange(cells + 1) * dr
    internal_time = np.arange(round(OUTPUT_SECONDS / dt) + 1) * dt
    environment_time = np.arange(len(environment_moisture))
    # 已有文件每1秒给出一个边界值；这里只为1/64秒内部推进取值，不重算或改写插值文件。
    environment_moisture = np.interp(
        internal_time, environment_time, environment_moisture
    )

    inner = np.maximum(0.0, internal_radius - dr / 2)
    outer = np.minimum(radius, internal_radius + dr / 2)
    weight = (outer**2 - inner**2) / 2
    exchange = radius * transfer / weight[-1]

    def build_diagonals(concentration):
        diffusion = 7e-9 * np.exp(-0.89 / concentration)
        face_diffusion = 2 * diffusion[:-1] * diffusion[1:] / (
            diffusion[:-1] + diffusion[1:]
        )
        conductance = outer[:-1] * face_diffusion / dr
        inward = np.zeros(len(internal_radius))
        outward = np.zeros(len(internal_radius))
        inward[1:] = conductance / weight[1:]
        outward[:-1] = conductance / weight[:-1]
        lower = -dt * inward[1:]
        diagonal = 1 + dt * (inward + outward)
        diagonal[-1] += dt * exchange
        upper = -dt * outward[:-1]
        return lower, diagonal, upper

    output_time = np.arange(OUTPUT_SECONDS + 1)
    output_radius = np.linspace(0.0, radius, OUTPUT_RADIAL_POINTS)
    output_indices = np.arange(OUTPUT_RADIAL_POINTS) * (
        cells // (OUTPUT_RADIAL_POINTS - 1)
    )
    result = np.empty((OUTPUT_SECONDS + 1, OUTPUT_RADIAL_POINTS))
    current = np.full(cells + 1, 2.55)
    result[0] = current[output_indices]

    for n in range(len(internal_time) - 1):
        rhs = current.copy()
        rhs[-1] += dt * exchange * environment_moisture[n + 1]
        guess = current.copy()
        for _ in range(max_iterations):
            lower, diagonal, upper = build_diagonals(guess)
            value = solve_tridiagonal(lower, diagonal, upper, rhs)
            if not np.isfinite(value).all() or np.any(value <= 0):
                raise RuntimeError(f"第{internal_time[n + 1]:g}秒出现无效含水率。")
            if np.max(np.abs(value - guess)) <= tolerance:
                lower, diagonal, upper = build_diagonals(value)
                residual_vector = diagonal * value - rhs
                residual_vector[1:] += lower * value[:-1]
                residual_vector[:-1] += upper * value[1:]
                if np.max(np.abs(residual_vector)) <= tolerance:
                    current = value
                    break
            guess = value
        else:
            raise RuntimeError(f"第{internal_time[n + 1]:g}秒Picard迭代未收敛。")

        if observer is not None:
            observer(internal_time[n + 1], current, weight, environment_moisture[n + 1])
        if (n + 1) % time_stride == 0:
            result[(n + 1) // time_stride] = current[output_indices]

    return output_time, output_radius, result


def save_moisture(time, radius, moisture):
    """将1—1800秒含水率写入模板化result1.xlsx的“水分浓度”工作表。"""
    folder = Path(__file__).resolve().parent
    output = folder / "result1.xlsx"
    template = folder.parent.parent / "CUMCM2026Problems/A题/附件/附件3/result1.xlsx"
    workbook = load_workbook(output if output.exists() else template)
    if workbook.sheetnames != ["温度", "水分浓度"]:
        raise ValueError("result1.xlsx必须且只能包含“温度”和“水分浓度”工作表。")

    sheet = workbook["水分浓度"]
    sheet.delete_rows(1, sheet.max_row)
    sheet.append(["时间\\到药材中心的距离"] + [round(float(r * 100), 1) for r in radius])
    for second, values in zip(time[1:], moisture[1:]):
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
    time, radius, moisture = solve_moisture(load_environment_moisture())
    indices = [0, 5, 10, 15, 20]
    print("干基含水率（kg/kg）；列为距轴线的径向距离")
    print("时间/s" + "".join(f"{radius[i] * 100:>12.1f} cm" for i in indices))
    for second in [100, 300, 600, 900, 1200, 1500, 1800]:
        print(f"{second:>6}" + "".join(f"{moisture[second, i]:>15.4f}" for i in indices))
    output = save_moisture(time, radius, moisture)
    print(
        f"计算完成：内部{FINAL_CELLS}段、时间步长{FINAL_DT:g}秒；"
        f"输出{OUTPUT_SECONDS}个时刻 × {OUTPUT_RADIAL_POINTS}个径向节点。"
    )
    print(f"已保存：{output}")


if __name__ == "__main__":
    main()
